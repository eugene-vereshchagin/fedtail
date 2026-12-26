"""The core as the frontends see it: fedtail.model in, fedtail.model out.

A thin layer over Core (or MergedCore — all accounts in one window): every method
here takes and returns model objects (Post, Share, Account, ThreadItem…), and the
server's JSON never leaves the core. Frontends use this and nothing else of the core
that carries posts or accounts (docs/en/dev/protocols.md, stage 2); a test checks that the
frontends moved to it read no protocol fields.

Methods written out below have model-shaped signatures of their own. Any other method
of the core goes through as it is, its arguments and its answer converted on the way:
a Post, a Share, an Account, a Relationship going in becomes what the core takes, and
what comes back — statuses, accounts, relationships, notifications, thread nodes,
inside lists, tuples and dicts, now or in a future — comes back as the model. Shapes
the model has no type for yet (lists, tags, server info) pass as they are.

Lane entries are converted once per change of the lane (Core.lane_entries caches the
raw list; this caches what it made of that very list), so scrolling and badge counts
cost nothing extra.
"""

from __future__ import annotations

import hashlib
import os
import threading
import weakref
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import fields, replace

from ..model import (
    Account,
    Activity,
    Feature,
    Post,
    Probe,
    Redraft,
    Relationship,
    RosterGroup,
    RosterItem,
    Scheduled,
    Share,
    Silenced,
    ThreadItem,
    Translation,
    real,
)
from . import links
from .proto import (
    adapter,  # the protocol's: server objects → the model (core/proto.py)
)
from .proto import raw as srv  # …and its objects read by what a thing is (stage 7);

# (not "raw": that is what this module calls a server's object in a dozen places)


def _then(fut, fn):
    """A future of fn(what fut gives)."""
    out = Future()

    def done(f):
        if f.cancelled():
            out.cancel()
        elif f.exception() is not None:
            out.set_exception(f.exception())
        else:
            try:
                out.set_result(fn(f.result()))
            except Exception as e:  # noqa: BLE001 — handed to the caller
                out.set_exception(e)
    fut.add_done_callback(done)
    return out


# Core attributes the frontends may use as they are: nothing in them is a server's JSON
PASS = {
    "caps", "cfg", "lanes", "lane_by_name", "lane_title", "lane_tip", "lane_icon", "lanes_saved",
    "lane_notes",
    "set_active_lane", "set_state", "own_hosts", "language_hidden", "on_screen",
    "filter_hidden_unread", "tag_followed",
    "get_state", "poll_once", "poll_now", "refresh_by_hand", "hand_refreshes",
    "open_at", "card_buttons",
    # lanes by what their rules do, never by their names: plain lists of lane names
    "private_lanes", "thread_lanes", "lanes_fed_by", "lane_rank", "lane_chosen", "lane_marked",
    "lane_for_event",
    "start_polling", "shutdown", "connect",
    "logged_in", "begin_login", "finish_login", "NO_CODE", "login_needs_browser",
    "login_address_typed",
    "bg", "paths", "posts_only",
    "load_older", "older_ahead", "auth", "activity_unread", "activity_unread_now", "events_lane",
    "mark_activity_seen", "answer_follow",
    "sync_key", "sync_key_link", "sync_join", "sync_now", "sync_status",
    # the lanes between devices (sync.lane_rules): sent by hand, turned on, who has it
    "push_lane_rules", "sync_lane_rules_on", "sync_devices",
    "update_out",  # a plain version string: a newer fedtail out (core/updates.py)
    "update_status", "check_updates_now",  # plain dicts: About's "Updates" row
    "backup_start", "backup_status", "backup_run",  # plain dicts / a future of one (core/backup.py)
    "pause_polling",  # the phone's app out of sight
    "poll_state",  # plain {"busy", "ok_at", "failing"}: "updating…", "updated at 14:32"
    # the phone's tiles: plain lane names (sync.tiles carries them)
    "pinned_tiles", "set_pinned_tiles",
    # plain data for a page of its own (fedstatus.py), no server objects in it: someone
    # waiting for a list (name, url) was taken for a hashtag and the page fell over
    "federation_status",
    # the lanes of tags, plain {"any", "all", "none", "name", "saved"}: a "name" in them
    # must not be taken for a server's list
    "tag_groups",
}
# what never goes through: the server's own data, unconverted
BLOCKED = {"store", "api", "events", "_core"}
RAW_KEEP = 4000  # accounts remembered as the core had them, to hand back unchanged

MEDIA_MAX = 20 * 1024 * 1024  # one picture fetched for a frontend (as Qt's previews)


class View:
    """Model-only face of a Core: see the module's words. BLOCKED attributes are
    refused, so a frontend can't reach the server's data by accident."""

    def __init__(self, core):
        self._core = core
        self._cache = {}   # lane -> (the raw list it was made from, converted)
        self._lock = threading.Lock()
        self._media = None  # pictures' own workers, made when first needed
        self._pk_last = None     # (people, its key) as last asked: the words of a person
        self._roster_convs = {}  # the roster's private talks as last made
        self._raw_accounts = OrderedDict()  # (profile, id) -> the core's account dict
        self._raw_activity = OrderedDict()  # (profile, id) -> the core's activity entry
        # one Post per stored post (memory.md step 1, the model's side): id(Stored) ->
        # (a weak ref to it, the people words it was made with, the Post); a post every
        # lane shows is one object, made once, gone with the stored one
        self._posts = {}

    def __getattr__(self, name):
        if name in PASS:
            return getattr(self._core, name)
        if name in BLOCKED or name.startswith("__"):
            raise AttributeError(f"View has no {name!r} (the server's data stays inside)")
        attr = getattr(self._core, name)
        if not callable(attr):
            return self._out(attr)

        def call(*args, **kw):
            res = attr(*[self._in(a) for a in args], **{k: self._in(v) for k, v in kw.items()})
            return _then(res, self._out) if isinstance(res, Future) else self._out(res)
        call.__name__ = name
        return call

    # ---- converting both ways ------------------------------------------------------
    def _in(self, x):
        """Model objects in what's handed to the core become what the core takes."""
        if isinstance(x, (Post, Share)):
            return self._raw(x)
        if isinstance(x, Account):
            return self._acc_raw(x)
        if isinstance(x, Activity):
            return self._raw_activity.get((x.ref.profile, x.id)) or {"id": x.id}
        if isinstance(x, Relationship):
            return _rel_raw(x)
        if isinstance(x, list):
            posts = [v for v in x if isinstance(v, (Post, Share))]
            if len(posts) > 1:  # a lane's posts: one query, not one each (a GUI freeze
                # of 342 ms in get_status, 29.10: parents, my replies, short ids — each)
                got = self._core.store.get_statuses({v.id for v in posts})
                return [got.get(v.id) or self._raw(v) if isinstance(v, (Post, Share))
                        else self._in(v) for v in x]
            return [self._in(v) for v in x]
        if isinstance(x, tuple):
            return tuple(self._in(v) for v in x)
        return x

    def _out(self, x):
        """What the core gives, with every status, account, relationship, notification
        and thread node in it made the model."""
        if isinstance(x, dict):
            kind = _shape(x)
            if kind == "status":
                return self.entry(x)
            if kind == "account":
                return self.acc(x)
            if kind == "relationship":
                return adapter.relationship(x)
            if kind == "activity":
                return self._activity_of(x)
            if kind == "tag":
                return adapter.tag(x)
            if kind == "list":
                return adapter.user_list(x, self.profile)
            return {k: self._out(v) for k, v in x.items()}
        if isinstance(x, list):
            return [self._out(v) for v in x]
        if isinstance(x, tuple):
            return tuple(self._out(v) for v in x)
        if type(x).__name__ == "Node" and hasattr(x, "status"):  # core.threads.Node
            return ThreadItem(real(self.entry(x.status)), x.depth, x.number, x.answers,
                              x.answers_id)
        return x

    def model_of(self, x):
        """What a core call gave (a future's result), made the model — for answers of
        calls made on the core elsewhere (the window's fetchers of people lists)."""
        return self._out(x)

    def raw_account(self, a):
        """The core's account for an Account — for core calls not behind the View yet."""
        return self._acc_raw(a)

    def _acc_raw(self, a):
        """The core's account for a model one: as it came, else rebuilt from it."""
        got = self._raw_accounts.get((a.ref.profile, a.id))
        if got is not None:
            return got
        return adapter.account_out(a)

    def _activity_of(self, raw):
        """A notification (or a stored activity entry) → Activity; its order is the
        one the core keeps (activity marks "seen up to" by it)."""
        raw = dict(raw)
        acc = raw.get("account")
        if isinstance(acc, dict) and acc.get("_notice") is not None:
            # a server's notice, kept with the account in the store
            key = "moderation_warning" if raw.get("type") == "moderation_warning" else "event"
            raw.setdefault(key, acc["_notice"])
        a = adapter.activity(raw, self._prof(acc if isinstance(acc, dict) else raw))
        if raw.get("sort"):
            a = replace(a, sort=raw["sort"])
        ref = (a.ref.profile, a.id)
        self._raw_activity[ref] = raw
        self._raw_activity.move_to_end(ref)
        while len(self._raw_activity) > RAW_KEEP:
            self._raw_activity.popitem(last=False)
        if isinstance(acc, dict) and acc.get("id"):
            self._remember(acc)
        return a

    def _remember(self, raw):
        key = (self._prof(raw), str(raw.get("id")))
        self._raw_accounts[key] = raw
        self._raw_accounts.move_to_end(key)
        while len(self._raw_accounts) > RAW_KEEP:
            self._raw_accounts.popitem(last=False)

    # ---- converting ----------------------------------------------------------------
    @property
    def profile(self):
        paths = getattr(self._core, "paths", None)
        return getattr(paths, "profile", "") or ""

    def _prof(self, raw):
        return (raw.get("_profile") if isinstance(raw, dict) else None) or self.profile

    def _aliases(self):
        """My names for people — only while feed.aliases is on (switched off: their own
        names again, mine kept for when it's back)."""
        cfg = getattr(self._core, "cfg", None) or {}
        if not (cfg.get("feed") or {}).get("aliases"):
            return {}
        get = getattr(self._core, "people_aliases", None)
        return get() if get is not None else {}

    def _colors(self):
        """My colours for people's names — only while people.nick_colors is on."""
        cfg = getattr(self._core, "cfg", None) or {}
        if not (cfg.get("feed") or {}).get("nick_colors"):
            return {}
        get = getattr(self._core, "people_colors", None)
        return get() if get is not None else {}

    def _people(self):
        """(my names, my colours) for people — {} each when off."""
        return self._aliases(), self._colors()

    @staticmethod
    def _named(acc, people):
        """An account dict with my own name for them (people.aliases) in place of theirs,
        and my colour for it (people.nick_colors)."""
        aliases, colors = people if isinstance(people, tuple) else (people, {})
        if not isinstance(acc, dict):
            return acc
        key = str(acc.get("id"))
        if key in aliases:
            acc = dict(acc, display_name=aliases[key])
        if key in colors:
            acc = dict(acc, _fedtail_color=colors[key])
        return acc

    def entry(self, raw, people=None):
        """A stored status → Post or Share (the names I gave people put in; a post in a
        language I don't read translated, with feed.translate_auto). The same stored
        post with the same names gives the same object (made once)."""
        auto = getattr(self._core, "auto_translation", None)
        if auto is not None and isinstance(raw, dict):
            raw = auto(raw) or raw
        filled = getattr(self._core, "emoji_filled", None)  # bare emoji: the author's server's
        if filled is not None and isinstance(raw, dict):
            raw = filled(raw) or raw
        mediated = getattr(self._core, "media_filled", None)  # a video the server wouldn't take
        if mediated is not None and isinstance(raw, dict):
            raw = mediated(raw) or raw
        sized = getattr(self._core, "thread_sized", None)  # the Thread button's number
        if sized is not None and isinstance(raw, dict):
            raw = sized(raw) or raw
        people = self._people() if people is None else people
        shared = getattr(raw, "_text_hash", None) is not None  # a Stored: the store's own
        if shared:
            # (a post's origin is learned later: its copy is made anew then)
            key = (self._people_key(people), getattr(self._core, "software_gen", 0),
                   self._dislike_count())
            hit = self._posts.get(id(raw))
            if hit is not None and hit[0]() is raw and hit[1] == key:
                return hit[2]
            post = self._entry(raw, people)
            rid = id(raw)
            self._posts[rid] = (weakref.ref(
                raw, lambda _r, rid=rid: self._posts.pop(rid, None)),  # type: ignore[misc]
                                key, post)
            return post
        return self._entry(raw, people)

    def _people_key(self, people):
        """The names and colours as one comparable value — worked out once for a lane
        (the same `people` handed for each of its posts), not once a post."""
        last = self._pk_last
        if last is not None and last[0] is people:
            return last[1]
        aliases, colors = people
        key = (tuple(sorted(aliases.items())) if aliases else (),
               tuple(sorted(colors.items())) if colors else ())
        self._pk_last = (people, key)
        return key

    def _entry(self, raw, people):
        if (people[0] or people[1]) and isinstance(raw, dict):
            raw = dict(raw, account=self._named(raw.get("account"), people))
            inner = srv.boosted(raw)
            if isinstance(inner, dict):
                raw = srv.with_boosted(raw, dict(
                    inner, account=self._named(inner.get("account"), people)))
        post = adapter.post(raw, self._prof(raw),
                            software=getattr(self._core, "origin_word", None))
        inner = real(post)
        if inner.dislikes and not self._dislike_count():  # servers.dislike_count: not said
            inner = replace(inner, dislikes=0)
            post = replace(post, post=inner) if post is not real(post) else inner
        return post

    def _dislike_count(self):
        return bool((self.cfg.get("servers") or {}).get("dislike_count", True))

    def can_dislike(self, post):
        """May this post be disliked: my account on Friendica, the post from software
        that has dislikes (core/dislikes.py decides, for every interface)."""
        from .dislikes import can_dislike
        pick = getattr(self._core, "caps_for", None)
        caps = pick(None, real(post).id) if pick is not None else self._core.caps
        return can_dislike(caps, real(post).origin, self.cfg)

    def acc(self, raw):
        if not isinstance(raw, dict):
            return None
        self._remember(raw)
        people = self._people()
        return adapter.account(self._named(raw, people) if people[0] or people[1] else raw,
                               self._prof(raw))

    def raw(self, x):
        """The core's own status for a model object or an id — for core methods not
        behind the View yet (docs/en/dev/protocols.md, stage 2). Frontends hand it on and never
        look inside."""
        return self._raw(x)

    def _raw(self, x):
        """The core's status for a model object or an id: from the store, else made up
        from the model (enough for the core's actions: the id and my flags)."""
        sid = x if isinstance(x, str) else x.id
        got = self._core.store.get_status(sid)
        if got is not None:
            return got
        if isinstance(x, str):
            return {"id": x}
        p = real(x)
        return adapter.post_out(p)

    # ---- me ------------------------------------------------------------------------
    @property
    def me(self) -> Account | None:
        me = self._core.me
        return adapter.account(me, self.profile) if me else None

    # ---- lanes ---------------------------------------------------------------------
    def entries(self, lane):
        """[(item id, Post | Share)] oldest → newest, as Core.lane_entries."""
        raw = self._core.lane_entries(lane)
        # what fills the cards from elsewhere (emoji, a video's frame, a thread's size):
        # come since, they are made anew though the lane stands as it was
        fill = getattr(self._core, "fill_gen", 0)
        with self._lock:
            hit = self._cache.get(lane)
            if hit and hit[0] is raw and hit[2] == fill:
                return hit[1]
        people = self._people()  # asked once for the lane, not once a post
        out = [(item, self.entry(st, people)) for item, st in raw]
        with self._lock:
            self._cache[lane] = (raw, out, fill)
        return out

    def unread(self, entries):
        """The ids of the unread among entries (a Share counts by its own id)."""
        return self._core.unread_ids([
            (None, adapter.boost_out(e.id, e.post.id) if isinstance(e, Share)
             else {"id": e.id}) for e in self._only(entries)])

    @staticmethod
    def _only(entries):
        return [e[1] if isinstance(e, tuple) else e for e in entries]

    def unread_count(self, lane):
        return self._core.unread_count(lane)

    def tag_muted(self, name):
        return self._core.tag_muted(name)

    def mute_tag(self, name, on=True):
        return self._core.mute_tag(name, on)

    def mark_read(self, ids, later=False):
        """These read. `later`: written in the core's read thread — for what a window
        marks as it scrolls past, from its drawing thread, which must not wait for the
        store (a round's clean-up held it 0.9 s under a reader, 10.11); the cards hear
        "read_changed" as ever, the marks keep their order (one thread). Without it —
        at once, as the web page and the phone want (a count asked right after)."""
        ids = [i if isinstance(i, str) else i.id for i in ids]
        if not ids:
            return
        core = self._core
        reads = getattr(core, "reads", None)
        if not later or reads is None:
            core.mark_read(ids)
            return
        try:
            reads.submit(core.mark_read, ids)
        except RuntimeError:  # shut down: written here, as before
            core.mark_read(ids)

    def unread_count_now(self, lane):
        """The lane's count without the work (core.unread_count_now)."""
        now = getattr(self._core, "unread_count_now", None)
        return now(lane) if now is not None else self._core.unread_count(lane)

    def mark_lane_read(self, lane):
        """Every post of the lane read — and its events seen, if it takes any."""
        ids = sorted(self.unread(self.entries(lane)))
        # and those the filters hide, counted all the same (feed.count_filtered): the
        # lane's number would never go otherwise
        ids += self.filter_hidden_unread(lane)
        self.mark_read(ids)
        if getattr(self.lane_by_name.get(lane), "events", False):
            self._core.mark_activity_seen()
        return ids

    def parents(self, entries):
        """{entry id: the Post it answers | "missing" | None (not known yet)}, in two
        queries for the lot."""
        es = self._only(entries)
        got = self._core.parents_for([adapter.reply_out(e.id, real(e).reply_to)
                                      for e in es])
        return {k: v if v is None or v == "missing" else real(self.entry(v))
                for k, v in got.items()}

    def parent(self, entry):
        """The Post this one answers, "missing", or None (not known yet / no reply)."""
        return self.parents([entry]).get(entry.id)

    def read_ids(self, ids):
        """Which of these post ids are read."""
        ids = list(ids)
        return self._core.store.read_set(ids) if ids else set()

    def via(self, entry):
        """All accounts in one window: "@me@there" of the account of mine that got this
        post (and acts on it); "" for the main one."""
        tag = entry.ref.profile
        others = getattr(self._core, "others", None)
        return self._core.via(tag) if others and tag in others else ""

    def conversations(self, entries, unread):
        """One group per conversation among lane entries, as the lanes' conversation
        view shows them: [{"key", "top": Post | Share, "members": [ids], "unread": n,
        "last": Post, "total": n}], the newest conversation last. total: the whole
        thread's comments, as its last check found (a followed one; 0 otherwise) — more
        than the members when it was followed late."""
        from .threads import conversations
        raw = [(item, self._raw(e)) for item, e in entries]
        out = []
        for g in conversations(raw, self._core.store.get_status, unread):
            out.append({"key": g["key"], "top": self.entry(g["top"]),
                        "members": [m["id"] for m in g["members"]],
                        "unread": g["unread"], "last": real(self.entry(g["last"])),
                        "total": self._core.store.sub_size(g["key"])})
        return out

    def short_ids(self, entries):
        """{post id: '#a3f' alias} (a Share: of the post inside)."""
        return self._core.short_ids([{"id": real(e).id} for e in self._only(entries)])

    def by_id(self, post_id):
        """A stored post by its id (a boost's id gives the post inside), or None."""
        st = self._core.store.get_status(post_id)
        return real(self.entry(st)) if st else None

    def origin_host(self, post):
        """The post's own server, when it is another one and can be asked about the post
        without my token (public, from elsewhere); "" otherwise."""
        from urllib.parse import urlparse

        from .proto import counters
        url = counters.origin_api_url(self._raw(real(post)),
                                      (self._core.auth or {}).get("server", ""))
        return (urlparse(url).hostname or "") if url else ""

    def stored(self, post_id):
        """A stored entry as it is (a Post, or a Share for a boost's id), or None."""
        st = self._core.store.get_status(post_id)
        return self.entry(st) if st else None

    def by_alias(self, alias):
        st = self._core.by_alias(alias)
        return real(self.entry(st)) if st else None

    def target(self, alias, number=0):
        """#a3f → that post; #a3f/2 → comment /2 of its thread. Future: Post or None."""
        return _then(self._core.target(alias, number),
                     lambda st: real(self.entry(st)) if st else None)

    def thread(self, post_id):
        """Future: [ThreadItem] in reading order, the root first."""
        def made(nodes):
            return [ThreadItem(real(self.entry(n.status)), n.depth, n.number, n.answers,
                               n.answers_id) for n in nodes]
        return _then(self._core.thread(post_id), made)

    def thread_since_visit(self, posts):
        """threads.highlight_new: the ids of a thread's posts (root first) that came since
        it was last open here (Core.thread_since_visit); this opening remembered."""
        return self._core.thread_since_visit([e.id for e in self._only(posts)])

    def thread_lit(self, posts):
        """The comments of a thread lit as new as it is drawn now: unread, or come since
        it was last open (threads.highlight_new; off — none). One rule for every
        interface; each keeps what it lit for the visit."""
        posts = self._only(posts)
        if not posts or not (self._core.cfg.get("feed") or {}).get("highlight_new", True):
            return set()
        return (set(self.unread(posts)) | self.thread_since_visit(posts)) - {posts[0].id}

    def thread_focus(self, sid, items, at="post"):
        """The post a thread opened at `sid` stands on (common/links.py THREAD_AT): the
        post itself, or with at = "first_unread" its first unread comment in reading
        order (none unread — the post). items: [ThreadItem], as thread() gives them."""
        if at == "first_unread" and items:
            unread = self.unread([i.post for i in items[1:]])
            first = next((i.post.id for i in items[1:] if i.post.id in unread), None)
            if first:
                return first
        return sid

    def thread_next_unread(self, items, after=None, new=None):
        """"To the next new one" in an open thread (NOTES/15: a branched thread's news
        sought by eye): (the id of the first unread comment after `after` in reading
        order — none after it, the first before —, how many unread in all), or (None, 0).
        items: [ThreadItem], as thread() gives them; after: the post the reader stands on
        (the card on top of the screen) — or several (that one and the one the last press
        went to: at the thread's end the screen can't bring it on top), the latest counts.
        new: the ids that were new when the thread opened, for a window that marks the
        whole thread read as it opens (read.mark_read); None — the unread ones now.
        Decided here for every interface."""
        if not self.cfg["feed"].get("next_new", True):  # threads.next_new off: no button
            return None, 0
        posts = [i.post for i in items[1:]] if items else []
        unread = self.unread(posts) if new is None else set(new)
        order = [p.id for p in posts if p.id in unread]
        if not order:
            return None, 0
        ids = [p.id for p in posts]
        marks = [after] if isinstance(after, str) or after is None else list(after)
        at = max((ids.index(a) for a in marks if a in ids), default=-1)
        later = [i for i in order if ids.index(i) > at]
        return (later or order)[0], len(order)

    def in_app_html(self, html):
        """HTML (a bio, a profile field) with fediverse links pointing into fedtail."""
        return links.in_app(html)

    def in_app(self, post):
        """The post's HTML with mentions, tags and fediverse links pointing into fedtail
        (fedtail:account/…, fedtail:tag/…, fedtail:resolve/…)."""
        p = real(post)
        return links.in_app(p.text, mentions={u: m.id for m in p.mentions
                                              for u in (m.url, m.uri) if u}, tags=p.tags,
                             author=p.author.id if p.author else None)

    # ---- people --------------------------------------------------------------------
    def account(self, acc_id):
        """Future: the Account for a profile — their pronouns (GtS++) as the first line
        of its table (feed.profile_pronouns)."""
        return _then(self._core.account(acc_id), lambda r: self.with_pronouns(self.acc(r)))

    def with_pronouns(self, acc):
        """The account with its pronouns as the first line of its table, in my language
        (feed.profile_pronouns); as it was where none are said."""
        from ..i18n import _, current_language
        from ..model import Field, pronouns_for
        if acc is None or not (self.cfg.get("feed") or {}).get("profile_pronouns", True):
            return acc
        words = pronouns_for(acc, current_language())
        if not words:
            return acc
        from html import escape
        return replace(acc, fields=(Field(_("pronouns"), escape(words)), *acc.fields))

    @staticmethod
    def next_page(page, before=None):
        """Where the server's next page (older) starts after this one: its last entry's
        own id, in the server's order — not the last of a list sorted by time, nor the
        boosted post's id. Posts fetched from their author's server stand among the
        server's pages with ids as new as the fetch (GoToSocial's ULIDs), and from such
        a one the pages went round in a circle (08.11). An empty page: before stays."""
        page = list(page or ())
        return page[-1].id if page else before

    def account_posts(self, acc_id, max_id=None, show="all"):
        """A page of someone's posts as entries; show: "all", "posts" (no replies),
        "media" (core.PROFILE_SHOWS)."""
        return _then(self._core.account_statuses(acc_id, max_id=max_id, show=show),
                     lambda page: [self.entry(st) for st in page or ()])

    def _with_home(self, acc_id, rel):
        """The server's Relationship, plus what only this program knows: taken out of
        Home by hand (feed.home_hide), their posts' replies followed (watch_replies)."""
        hidden = getattr(self._core, "hidden_home", None)
        if rel is None or hidden is None:
            return rel
        from dataclasses import replace
        watched = getattr(self._core, "reply_watched", None)
        return replace(rel, hidden_home=str(acc_id) in hidden(),
                       watched_replies=bool(watched and str(acc_id) in watched()))

    def relationship(self, acc_id):
        return _then(self._core.relationship(acc_id),
                     lambda r: self._with_home(acc_id, adapter.relationship(r)))

    def relation_known(self, acc_id):
        """The Relationship asked for lately, or None — for menus that open at once."""
        rel = self._core.relation_known(acc_id)
        return self._with_home(acc_id, adapter.relationship(rel)) if rel is not None \
            else None

    def scheduled(self):
        """Future: [Scheduled] — my posts waiting on the server for their time."""
        def made(items):
            return [Scheduled(str(s.get("id") or ""), adapter.when(s.get("scheduled_at")),
                              str((s.get("params") or {}).get("text") or ""))
                    for s in items or () if isinstance(s, dict)]
        return _then(self._core.scheduled(), made)

    def translate(self, post):
        """Future: a Translation of the post (the server's translator)."""
        def made(tr):
            tr = tr if isinstance(tr, dict) else {}
            return Translation(str(tr.get("content") or ""),
                               str(tr.get("detected_source_language") or ""),
                               str(tr.get("provider") or ""))
        return _then(self._core.translate(self._raw(real(post))), made)

    def translate_profile(self, acc):
        """Future: a Translation of a profile's bio and fields, one piece of HTML (the
        fields as "name: value" lines under it) — by a translator of my own only
        (core.translate_html: no server translates a profile)."""
        from html import escape
        parts = [acc.note or ""]
        parts += [f"<p><b>{escape(f.name)}</b>: {f.value}</p>" for f in acc.fields or ()]

        def made(tr):
            tr = tr if isinstance(tr, dict) else {}
            return Translation(str(tr.get("content") or ""),
                               str(tr.get("detected_source_language") or ""),
                               str(tr.get("provider") or ""))
        return _then(self._core.translate_html("".join(parts)), made)

    def history(self, post):
        """Future: [Post] — the versions of an edited post, oldest first."""
        def made(versions):
            return [real(adapter.post(dict(v, id=v.get("id") or f"{real(post).id}~v{i}"),
                                      self.profile))
                    for i, v in enumerate(versions or ()) if isinstance(v, dict)]
        return _then(self._core.history(self._raw(real(post))), made)

    @property
    def auth_handle(self):
        """The handle I logged in as (from the login itself: known before connecting)."""
        return (self._core.auth or {}).get("acct", "")  # ours: auth.json's own key

    def filtered(self):
        """Future: {"policy": {key: "accept"|"filter"|"drop"}, "pending": n, "requests":
        [HeldBack]}, or None — the server holds nothing back (GoToSocial, old Mastodon)."""
        def made(got):
            if got is None:
                return None
            return dict(got, requests=[adapter.held_back(r, self.profile)
                                       for r in got.get("requests") or ()])
        return _then(self._core.filtered(), made)

    def my_profile(self):
        """Future: MyProfile — my account with the bio and fields as typed."""
        return _then(self._core.my_profile(), lambda r: adapter.my_profile(r, self.profile))

    def update_profile(self, **changes):
        """name, bio, fields [(name, value)], locked, bot, discoverable, avatar / header
        (a file path). Future: my Account as it is now."""
        return _then(self._core.update_profile(**{adapter.PROFILE_KEYS[k]: v
                                                  for k, v in changes.items()}), self.acc)

    def create_list(self, title, exclusive=False, add=None, replies_policy=None):
        """Future: the UserList made (add: someone to put in it at once)."""
        return _then(self._core.create_list(title, exclusive, add=add,
                                             replies_policy=replies_policy),
                     lambda x: adapter.user_list(x, self.profile))

    def follow(self, acc_id, on=True):
        return _then(self._core.follow(acc_id, on), adapter.relationship)

    def follow_anew(self, acc_id):
        """"Yes" to the event ask_first. Future: the Relationship."""
        return _then(self._core.follow_anew(acc_id), adapter.relationship)

    def find_user(self, handle):
        return _then(self._core.find_user(handle), self.acc)

    def resolve(self, url):
        """Future: the Post or Account behind a web address, or None."""
        def made(found):
            if not found:
                return None
            kind, what = found
            return real(self.entry(what)) if kind == "status" else self.acc(what)
        return _then(self._core.resolve(url), made)

    # ---- acting on posts -----------------------------------------------------------
    def _post_back(self, st):
        return real(self.entry(st)) if isinstance(st, dict) and st.get("id") else None

    def like(self, post):
        """Like or unlike (a toggle). Future: the post as it is now."""
        return _then(self._core.favourite(self._raw(real(post))), self._post_back)

    def dislike(self, post):
        """Dislike (Friendica; can_dislike says where). Future: the post as it is now."""
        return _then(self._core.dislike(self._raw(real(post))), self._post_back)

    def undislike(self, post):
        """Take a dislike back. Future: the post as it is now."""
        return _then(self._core.undislike(self._raw(real(post))), self._post_back)

    def event_answer(self, post, answer):
        """My answer to an event: "going", "maybe", "declined", "none" (taken back).
        Future: the post as it is now (its .event)."""
        return _then(self._core.event_answer(self._raw(real(post)), answer), self._post_back)

    def delivery_report(self, post):
        """Future: where a post of mine went (GtS++) — {servers, delivered, pending,
        failed, skipped, enabled, hosts: [{host, delivered, pending, failed, skipped,
        error}]}."""
        return self._core.delivery_report(self._raw(real(post)))

    def friend_requests(self):
        """Future: friend requests waiting — [(id, Account, message)]."""
        return _then(self._core.friend_requests(), lambda got: [
            (str(x.get("id")), adapter.account(x.get("account"), self.profile),
             str(x.get("message") or "")) for x in got or () if isinstance(x, dict)])

    def create_bookmark_folder(self, name):
        """Future: a new bookmark folder's id."""
        return self._core.create_bookmark_folder(name)

    def answer_friend_request(self, rid, accept):
        return self._core.answer_friend_request(rid, accept)

    def share(self, post):
        """Boost or unboost (a toggle). Future: the post as it is now."""
        return _then(self._core.boost(self._raw(real(post))), self._post_back)

    def bookmark(self, post, on=None, folder=None):
        """Into the bookmarks or out; folder: into that bookmark folder."""
        if folder:
            return _then(self._core.bookmark(self._raw(real(post)), on, folder),
                         self._post_back)
        return _then(self._core.bookmark(self._raw(real(post)), on), self._post_back)

    def vote(self, post, choices):
        """Vote in the post's poll (option indexes). Future: the post with the counts."""
        return _then(self._core.vote(self._raw(real(post)), list(choices)), self._post_back)

    def delete(self, post):
        return self._core.delete(self._raw(real(post)))

    def subscribe(self, post):
        return self._core.subscribe(self._raw(real(post)))

    def unsubscribe(self, post):
        return self._core.unsubscribe(self._raw(real(post)))

    def subscribed(self, post):
        """Is the thread this post is in followed (Point-style)? Not a future."""
        return bool(self._core.subscribed(self._raw(real(post))))

    def thread_quiet(self, post):
        """Is the thread this post is in muted (here, or on the server too)?"""
        quiet = getattr(self._core, "thread_quiet", None)
        return bool(quiet and quiet(self._raw(real(post))))

    def mute_thread(self, post, on=True):
        """Mute (or unmute) the post's thread: on the server when it can, here always.
        Future: the post as it is now."""
        return _then(self._core.mute_thread(self._raw(real(post)), on), self._post_back)

    # ---- activity and follow requests (lanes that are not posts) -------------------
    def activity(self, limit=300):
        """[Activity] newest first: what the lane Activity takes (all of it, its chips
        aside); without that lane — every event fedtail has."""
        return [self._activity_of(n) for n in self._core.activity_entries(limit)]

    def lane_events(self, lane, limit=200):
        """[Activity] newest first: the events a lane of rules shows among its posts."""
        events = getattr(self._core, "lane_events", None)
        return [self._activity_of(n) for n in events(lane, limit)] if events else []

    def activity_seen(self):
        """The sort key up to which activity is seen (Activity.sort above it: new)."""
        return self._core.activity_seen_mark()

    def follow_requests(self):
        """[Account] asking to follow me (as of the last poll)."""
        return [self.acc(a) for a in getattr(self._core, "follow_requests", None) or ()]

    # ---- pictures --------------------------------------------------------------------
    def media_bytes(self, url, elsewhere=""):
        """Future: a picture's bytes, from the shared disk cache (the Qt window's too) or
        downloaded — without the token, public addresses only (core.remote), at most
        MEDIA_MAX. A frontend that draws pictures itself (the terminal) uses this."""
        with self._lock:
            if self._media is None:
                self._media = ThreadPoolExecutor(max_workers=3,
                                                 thread_name_prefix="fedtail-media")
        return self._media.submit(self._fetch_or_elsewhere, url, elsewhere)

    def _fetch_or_elsewhere(self, url, elsewhere):
        """url; gone from my server (404, 410: its cache of other servers' pictures
        emptied) — the same picture on its author's server (remote_url), once."""
        import requests
        try:
            return self._fetch_media(url)
        except requests.HTTPError as e:
            code = getattr(e.response, "status_code", None)
            if code in (404, 410) and elsewhere and elsewhere != url:
                return self._fetch_media(elsewhere)
            raise

    TEXT_MAX = 1024 * 1024  # a text attachment read here: at most this, then "…"

    def attachment_text(self, url):
        """Future: a text file attached to a post (model.text.is_text_attachment), read
        to show in fedtail — without the token, public addresses only (core.remote), at
        most TEXT_MAX bytes (more: cut, "…" at the end); UTF-8, what isn't — replaced."""
        with self._lock:
            if self._media is None:
                self._media = ThreadPoolExecutor(max_workers=3,
                                                 thread_name_prefix="fedtail-media")
        return self._media.submit(self._fetch_text, url)

    def _fetch_text(self, url):
        import requests

        from ..version import USER_AGENT
        from . import remote
        session = requests.Session()  # (fresh: remote.open_url's Adapter)
        session.headers["User-Agent"] = USER_AGENT
        with remote.open_url(session, url, timeout=(6, 30), schemes=("https", "http"),
                             own_hosts=self._core._own_origins()) as r:
            r.raise_for_status()
            data = bytearray()  # (remote.read refuses a long one: this one is cut)
            for chunk in r.iter_content(1 << 16):
                data += chunk
                if len(data) > self.TEXT_MAX:
                    break
        cut = len(data) > self.TEXT_MAX
        text = data[:self.TEXT_MAX].decode("utf-8", errors="replace")
        return text + ("\n…" if cut else "")

    def _fetch_media(self, url):
        import requests

        from ..version import USER_AGENT
        from . import remote
        cache = self._core.paths.cache_dir
        path = cache / hashlib.sha1(url.encode()).hexdigest()
        if path.exists():
            try:
                os.utime(path)  # used now: the cache cleanup keeps it
            except OSError:
                pass
            return path.read_bytes()
        session = requests.Session()  # (fresh: remote.open_url's Adapter)
        session.headers["User-Agent"] = USER_AGENT
        with remote.open_url(session, url, timeout=(6, 30), schemes=("https", "http"),
                             own_hosts=self._core._own_origins()) as r:
            r.raise_for_status()
            kind = (r.headers.get("Content-Type") or "").split(";")[0].strip()
            data = remote.read(r, MEDIA_MAX)
        # never an error page or half a picture in the shared cache — and not by
        # "image/" alone: pictures kept on S3 and the like come as octet-stream (the
        # bytes tell, as for the windows and the web page: common/images.fetch_picture)
        from . import imagesniff
        if not kind.startswith(("text/", "video/", "audio/")) and \
                imagesniff.readable(data)[0] is not None:
            try:
                from . import diskcache
                diskcache.write(path, data)
            except OSError:
                pass
        return data

    def filters(self):
        """Future: [WordFilter] — my filters on the server."""
        return _then(self._core.filters(), lambda got: [adapter.word_filter(f) for f in got or ()])

    def silenced_people(self):
        """Future: Silenced — whom I muted and blocked, the servers I blocked."""
        def conv(got):
            got = got or {}
            return Silenced(tuple(self.acc(a) for a in got.get("muted") or ()),
                            tuple(self.acc(a) for a in got.get("blocked") or ()),
                            tuple(got.get("domains") or ()))
        return _then(self._core.silenced_people(), conv)

    def announcements(self):
        """Future: [Announcement] not dismissed yet, oldest first."""
        return _then(self._core.announcements(),
                     lambda got: [adapter.announcement(a) for a in got or ()])

    def trends(self):
        """Future: {"statuses": [Post], "tags": [Tag], "links": [Card]} — what's talked
        about on my server; a trending link is a link preview (Card), as the server
        gives it."""
        def model(got):
            got = got or {}
            return {"statuses": [self.entry(x) for x in got.get("statuses") or ()],
                    "tags": [adapter.tag(x) for x in got.get("tags") or ()],
                    "links": [c for c in (adapter.card(x) for x in got.get("links") or ())
                              if c is not None]}
        return _then(self._core.trends(), model)

    def server_info(self):
        """Future: my server about itself (ServerInfo)."""
        return _then(self._core.server_info(), lambda r: adapter.server_info(r, self.profile))

    def roster(self):
        """[RosterGroup] — the lanes, grouped as the sidebar groups them, each with its
        unread count and newest post: what a messenger-style roster shows (docs/
        docs/en/dev/layouts.md). Cheap: lane entries are cached by the core; asked again whenever
        what's new or read changes."""
        from .lanes import grouped
        c = self._core
        out = []
        for group, names in grouped(c.lanes, c.cfg["lanes"].get("section_order") or ()):
            if not names:
                continue
            items = []
            for name in names:
                lane = c.lane_by_name.get(name)
                last, total = None, 0
                if getattr(lane, "events", False) and not getattr(lane, "source", None):
                    unread = total = c.unread_count(name)  # a lane of events only
                elif getattr(lane, "lazy", False):
                    unread = 0  # a browsed lane: nothing is "unread" in it
                else:
                    entries = c.lane_entries(name)
                    unread, total = c.unread_count(name), len(entries)
                    if entries:
                        last = real(self.entry(entries[-1][1]))
                title = c.lane_title(name)  # the built-in ones: by word
                items.append(RosterItem("lane", name, title, unread, total, last))
            out.append(RosterGroup(group, tuple(items)))
        # threads I follow and private talks, each a "contact" of its own (as people
        # are in a messenger): the freshest first, ui.roster_threads of each
        keep = int(c.cfg["ui"].get("roster_threads", 15) or 0)
        # the lanes for them by their rules (core: thread_lanes, private_lanes), not names
        talk_lane = next(iter(getattr(c, "private_lanes", list)()), None)
        for group, lane, kind in (
                ("threads", next(iter(getattr(c, "thread_lanes", list)()), None), "thread"),
                ("talks", talk_lane, "talk")):
            if not keep or lane not in c.lane_by_name:
                continue
            # the same entries, nothing read since: the same conversations (grouping
            # them reads every post's parent from the store — too slow to redo per event)
            raw = c.lane_entries(lane)
            key = (lane, id(raw), len(raw), getattr(c.store, "read_version", None),
                   getattr(c.store, "status_version", None))  # (a parent come to the store)
            cache = self._roster_convs
            if cache.get(lane, (None,))[0] != key:
                entries = self.entries(lane)
                cache[lane] = (key, list(reversed(self.conversations(
                    entries, self.unread(entries)))))
            convs = cache[lane][1][:keep]
            me = self.me
            titles = [_conv_title(g["top"], kind, me) for g in convs]
            if kind == "talk":  # two talks with the same people: told apart by how they begin
                from collections import Counter

                from ..model.text import snippet
                twice = {t for t, n in Counter(titles).items() if n > 1}
                titles = [f"{t}: {snippet(real(g['top']), 30)}" if t in twice else t
                          for t, g in zip(titles, convs, strict=True)]
            made = tuple(RosterItem(kind, g["key"], t, g["unread"], len(g["members"]),
                                    g["last"], tuple(g["members"]))
                         for t, g in zip(titles, convs, strict=True))
            out.append(RosterGroup(group, made))
        # people I follow who follow me back: a double click — our private talk, or a
        # private message to them (asked of the server once a day: refresh_mutuals)
        people = self.mutuals()
        if people:
            from ..model.text import norm_handle
            talks = {}
            convs_seen = self._roster_convs
            for g in reversed(convs_seen.get(talk_lane, (None, []))[1]):
                top = real(g["top"])
                mine = norm_handle(self.me.handle) if self.me else ""
                hs = {norm_handle(top.author.handle)} | {norm_handle(m.handle)
                                                          for m in top.mentions}
                hs.discard(mine)
                if len(hs) == 1:
                    talks[hs.pop()] = g  # the newest talk with just them wins
            items = []
            for a in people:
                g = talks.get(norm_handle(a.handle))
                items.append(RosterItem(
                    "person", a.id, a.name or a.username or a.handle,
                    g["unread"] if g else 0, len(g["members"]) if g else 0,
                    g["last"] if g else None, tuple(g["members"]) if g else (),
                    who=a, talk=g["key"] if g else ""))
            out.append(RosterGroup("people", tuple(items)))
        return out

    def mutuals(self):
        """[Account] — whom I follow and who follows me back, as last asked."""
        got = getattr(self._core, "mutuals", None)  # merged accounts: none
        return [adapter.account(a, self.profile) for a in (got() if got else ())]

    def refresh_mutuals(self, force=False):
        """Future: how many mutuals there are now (asked once a day unless force)."""
        return _then(self._core.refresh_mutuals(force), lambda got: len(got or []))

    @property
    def lists(self):
        """[UserList] of mine, in the sidebar's order."""
        return [adapter.user_list(x, self.profile) for x in self._core.lists or ()]

    def lists_for(self, acc_id):
        """[UserList]: those this person may be put into — in a window of several
        accounts only the lists of the one that knows them by this id."""
        return [adapter.user_list(x, self.profile) for x in self._core.lists_for(acc_id)]

    @property
    def antennas(self):
        """[UserList]: my antennas (GtS++), which come among the lists."""
        return [adapter.user_list(x, self.profile) for x in self._core.lists or ()
                if srv.is_antenna(x)]

    @property
    def circles(self):
        """[UserList]: whom a post may go to as a circle — my server's own circles
        (GtS++), else my lists (Friendica's circles are its lists; antennas aren't)."""
        own = getattr(self._core, "circles", None)
        if own or self.supports("circles"):
            return [adapter.user_list(x, self.profile) for x in own or ()]
        have = self._core.lists
        if not have:  # a start, the server not asked yet: as last heard
            have = (getattr(self._core, "kept_lists", lambda: None)() or ((), {}))[0]
        return [adapter.user_list(x, self.profile) for x in have or ()
                if not srv.is_antenna(x)]

    @property
    def bookmark_folders(self):
        """[(id, name)] of my bookmark folders (Pleroma, Akkoma, GtS++), as last asked."""
        return [(str(x.get("id")), str(x.get("name") or ""))
                for x in getattr(self._core, "bookmark_folders", None) or ()]

    def probe_server(self):
        """Future: a Probe — my server asked what it can do (takes a few seconds)."""
        return _then(self._core.probe_server(), _probe)

    def last_probe(self):
        """The last Probe, or None: never asked."""
        got = self._core.last_probe()
        return _probe(got) if got else None

    # ---- writing -------------------------------------------------------------------
    def default_visibility(self):
        return adapter.visibility_in(self._core.default_visibility())

    def reply_visibility(self, parent):
        raw = self._raw(real(parent)) if parent is not None else None
        return adapter.visibility_in(self._core.reply_visibility(raw))

    def post_accounts(self, reply_to=None):
        """([(key, "@name@server")], the key to start with): whom the editor may post as
        (all accounts in one window); ([], "") — just this one."""
        pick = getattr(self._core, "post_accounts", None)
        if pick is None:
            return [], ""
        rid = None if reply_to is None else reply_to if isinstance(reply_to, str) \
            else real(reply_to).id
        return pick(rid)

    def post_limit(self, account=None, reply_to=None):
        """How many characters a post may be — the server's it goes to: account as the
        editor's "From" gives it ("" the main one, a tag another; None — the account
        the post replied to got it from, the main one for a new post)."""
        pick = getattr(self._core, "caps_for", None)
        rid = None if reply_to is None else reply_to if isinstance(reply_to, str) \
            else real(reply_to).id
        caps = pick(account, rid) if pick is not None else self.caps
        return int(getattr(caps, "max_characters", 500) or 500)

    def post(self, text, visibility, reply_to=None, warning="", language=None, quote=None,
             **kw):
        """A new post or a reply (reply_to, quote: a Post or its id). Future: the Post
        made, or a Scheduled one (scheduled_at given)."""
        def pid(x):
            return None if x is None else x if isinstance(x, str) else real(x).id
        fut = self._core.post(text, adapter.visibility_out(visibility), pid(reply_to), warning,
                              language=language, quote=pid(quote), **kw)

        def made(st):
            if isinstance(st, dict) and st.get("scheduled"):
                return Scheduled(st.get("id") or "", adapter.when(st.get("scheduled_at")))
            return real(self.entry(st)) if isinstance(st, dict) else st
        return _then(fut, made)

    def source(self, post):
        """Future: (text, warning) — what I typed for my post, to edit it."""
        return _then(self._core.source(self._raw(real(post))),
                     lambda d: ((d or {}).get("text") or "",
                                srv.warning(d or {})))

    def edit(self, post, text, warning="", **kw):
        """My post corrected. Future: the Post as it is now."""
        return _then(self._core.edit(self._raw(real(post)), text, warning, **kw),
                     self._post_back)

    def redraft(self, post):
        """Delete my post; Future: a Redraft — what it was made of, for a new draft."""
        def made(d):
            return Redraft(text=d.get("text") or "", warning=d.get("cw") or "",
                           visibility=adapter.visibility_in(d.get("visibility") or ""),
                           language=d.get("language") or "",
                           reply_to=d.get("reply_to"), media=int(d.get("media") or 0),
                           kept=d.get("kept") or "")
        return _then(self._core.redraft(self._raw(real(post))), made)

    # ---- events --------------------------------------------------------------------
    def on(self, name, fn):
        """Subscribe to a core event; payloads that carry server objects come as model
        ones: status_updated → Post, me_updated → Account, requests_updated →
        [Account]. Ids and lane maps pass as they are."""
        self._core.events.on(name, lambda n, p: fn(n, self.event_payload(n, p)))

    def event_payload(self, name, payload):
        """An event's payload as the model (see on()); anything else as it is."""
        if name == "status_updated" and isinstance(payload, dict) and payload.get("id"):
            return self._post_back(payload)
        if name == "me_updated" and isinstance(payload, dict):
            return adapter.account(payload, self.profile)
        if name == "requests_updated":
            return [self.acc(a) for a in payload or ()]
        return payload


def is_entry(x):
    return isinstance(x, (Post, Share))


def _shape(d):
    """What a dict from the core is, by its keys — the protocol's to tell (its adapter)."""
    return adapter.shape(d)



def _conv_title(top, kind, me):
    """A thread's name in the roster: who began it and how; a private talk's: who is in
    it, but me."""
    from ..model.text import norm_handle, snippet
    top = real(top)
    who = top.author.name or top.author.username or top.author.handle
    if kind == "talk":
        mine = norm_handle(me.handle) if me else ""
        people = [top.author] if norm_handle(top.author.handle) != mine else []
        names = [p.name or p.username for p in people] + \
            [m.username or m.handle for m in top.mentions if norm_handle(m.handle) != mine]
        if not names:  # nobody but me: a note to myself
            from ..i18n import _
            return _("talk_self")
        return ", ".join(dict.fromkeys(n for n in names if n))
    return f"{who}: {snippet(top, 40)}"


def _probe(d):
    from datetime import UTC, datetime
    t = d.get("checked")
    return Probe(datetime.fromtimestamp(t, UTC) if isinstance(t, (int, float)) else None,
                 d.get("software") or "", d.get("version") or "",
                 tuple(Feature(str(k), str(s), str(x or "")) for k, s, x in d.get("items") or ()))


_REL_KEYS = {"showing_shares": "showing_reblogs"}


def _rel_raw(rel):
    """A Relationship as the core's dict (what it reads back: following, note…)."""
    out = {_REL_KEYS.get(f.name, f.name): getattr(rel, f.name) for f in fields(rel)}
    if rel.languages is not None:
        out["languages"] = list(rel.languages)
    return out
