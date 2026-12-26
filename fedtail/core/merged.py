"""All accounts in one window: several Cores behind the face of one.

The window talks to a MergedCore exactly as to a Core. The main profile's posts
keep their ids; the other accounts' posts, accounts and lists get theirs prefixed
with the profile name ("work~01ABC"), so one id still says everything — which
account received the post, and so which account a reply, a like or a boost goes
from. Their posts also carry "_via" (the account's @handle) for the card to show.

Lanes of the same name are merged (Home of both accounts is one Home); lists of
the other accounts come as lanes of their own. Activity, follow requests, the
command line and new (not reply) posts belong to the main account.
"""

import logging
import threading
from concurrent.futures import Future

from . import lanes as lanes_module
from .events import Events
from .model import real
from .proto import raw
from .threads import Node
from .writing import told_later

log = logging.getLogger(__name__)

SEP = "~"


def full_handle(core):
    """"@name@server" of a core's own account ("" before it has connected)."""
    me = getattr(core, "me", None)
    if not me:
        return ""
    acct = raw.handle(me) or me.get("username") or ""
    if "@" not in acct:
        from urllib.parse import urlsplit
        server = (getattr(core, "auth", None) or {}).get("server") or me.get("url") or ""
        host = urlsplit(server if "//" in server else "https://" + server).hostname
        if host:
            acct += "@" + host
    return "@" + acct


class MergedCore:
    def __init__(self, primary, others):
        """others: {profile name: Core}, in the order they should be listed."""
        self.primary = primary
        self.others = dict(others)
        self.events = Events()
        self.store = _Store(self)
        self._lists_timer = None
        self._lists_lock = threading.Lock()
        primary.events.on("*", self._from_primary)
        from . import presets
        for core in self.others.values():
            core.follow_lanes_of(primary.cfg)  # the window's lanes exist on every account
        presets.use(primary.cfg)  # (each Core's start set the words at work: the main one's)
        for tag, core in self.others.items():
            core.events.on("*", lambda n, p, t=tag: self._from_other(t, n, p))

    LISTS_BURST = 0.05  # seconds: the lists_changed of all accounts within it are one

    def _from_primary(self, name, payload):
        if name == "lists_changed":
            self._lists_burst()
        else:
            self.events.emit(name, payload)

    def _lists_burst(self):
        """Every account's Core says lists_changed on its own (at start, on a list's
        edit); the window redraws its sidebar and every lane per event, so N accounts
        meant N full redraws. One event after the burst, with the lists of all."""
        with self._lists_lock:
            if self._lists_timer is not None:
                return
            t = self._lists_timer = threading.Timer(self.LISTS_BURST, self._lists_flush)
            t.daemon = True
            t.start()

    def _lists_flush(self):
        with self._lists_lock:
            self._lists_timer = None
        self.events.emit("lists_changed", self.lists)

    # anything not merged is the main account's
    def __getattr__(self, name):
        return getattr(self.primary, name)

    # ---- ids --------------------------------------------------------------------
    def via(self, tag):
        """An account of this window as "@name@server" — whole: the same name on two
        servers must not look like one account (23.10)."""
        return full_handle(self.others[tag]) or tag

    def handle(self, tag):
        """The same for the main account too (tag None or "")."""
        return full_handle(self.primary) if not tag else self.via(tag)

    def post_accounts(self, reply_to=None):
        """[(key, "@name@server")] the editor offers under "From": "" — the main
        account, a tag — another; and the one it starts with (the account that got the
        post replied to, the main one for a new post)."""
        out = [("", self.handle(None))] + [(t, self.via(t)) for t in self.others]
        first = ""
        if reply_to is not None:
            _core, tag, _sid = self.split(reply_to["id"] if isinstance(reply_to, dict)
                                          else reply_to)
            first = tag or ""
        return out, first

    def lighten(self):
        """Every account's lanes let go (Core.lighten)."""
        return sum(core.lighten() for core in [self.primary, *self.others.values()])

    def caps_for(self, account=None, reply_to=None):
        """The capabilities of the server a post goes to: account — the editor's "From"
        ("" the main one, a tag another); None — the account that got reply_to (the main
        one for a new post). Its limits, not the main account's (08.11)."""
        if account is None:
            core = self.split(reply_to)[0] if reply_to else self.primary
        else:
            core = self.others.get(account) if account else self.primary
        return (core or self.primary).caps

    def split(self, x):
        """A (possibly prefixed) id → (core, tag or None, the id on that core)."""
        if isinstance(x, str) and SEP in x:
            tag, _s, rest = x.partition(SEP)
            if tag in self.others:
                return self.others[tag], tag, rest
        return self.primary, None, x

    def _p(self, tag, x):
        return f"{tag}{SEP}{x}" if tag and x else x

    def wrap(self, tag, st):
        """Another account's status in this window's terms (ids prefixed)."""
        if not tag or not isinstance(st, dict):
            return st
        s = dict(st)
        s["id"] = self._p(tag, st.get("id"))
        for k in raw.ID_FIELDS:
            if s.get(k):
                s[k] = self._p(tag, s[k])
        if isinstance(s.get("account"), dict):
            s["account"] = dict(s["account"], id=self._p(tag, s["account"].get("id")))
        if s.get("mentions"):
            s["mentions"] = [dict(m, id=self._p(tag, m.get("id"))) for m in s["mentions"]]
        if isinstance(raw.boosted(s), dict):
            s = raw.with_boosted(s, self.wrap(tag, raw.boosted(s)))
        s["_via"] = self.via(tag)
        s["_profile"] = tag
        return s

    def own(self, status):
        """(core, tag, the status as that core knows it) for a status in window terms."""
        core, tag, sid = self.split(status["id"] if isinstance(status, dict) else status)
        if tag is None:
            return core, None, status
        got = core.store.get_status(sid)
        return core, tag, got if got is not None else self._unwrap(tag, status)

    def _unwrap(self, tag, st):
        if not isinstance(st, dict):
            return st
        s = {k: v for k, v in st.items() if k not in ("_via", "_profile")}
        cut = len(tag) + len(SEP)
        for k in ("id", *raw.ID_FIELDS):
            if isinstance(s.get(k), str) and s[k].startswith(tag + SEP):
                s[k] = s[k][cut:]
        if isinstance(s.get("account"), dict):
            a = s["account"].get("id", "")
            s["account"] = dict(s["account"], id=a[cut:] if a.startswith(tag + SEP) else a)
        if isinstance(raw.boosted(s), dict):
            s = raw.with_boosted(s, self._unwrap(tag, raw.boosted(s)))
        return s

    def _then(self, fut, fn):
        """A future whose result is fn(result of fut)."""
        out = Future()

        def done(f):
            if f.exception() is not None:
                out.set_exception(f.exception())
            else:
                try:
                    out.set_result(fn(f.result()))
                except Exception as e:  # noqa: BLE001 — handed to the caller
                    out.set_exception(e)
        fut.add_done_callback(done)
        return out

    def _wrapped(self, tag, fut):
        return fut if tag is None else self._then(fut, lambda r: self.wrap(tag, r))

    # ---- events from the other accounts -------------------------------------------
    def _from_other(self, tag, name, payload):
        if name == "lanes_updated":
            self.events.emit(name, {self._lane_name(tag, k): [self._p(tag, i) for i in v]
                                    for k, v in payload.items()})
        elif name in ("status_updated",):
            self.events.emit(name, self.wrap(tag, payload))
        elif name == "status_deleted":
            self.events.emit(name, self._p(tag, payload))
        elif name == "read_changed":
            self.events.emit(name, [self._p(tag, i) for i in payload])
        elif name == "arrived":
            self.events.emit(name, [(self._p(tag, a), self._p(tag, b)) for a, b in payload])
        elif name == "thread_grew":
            self.events.emit(name, self._p(tag, payload))
        elif name == "notify":
            items = [(self._lane_name(tag, lane), self.wrap(tag, x)) for lane, x in payload
                     if not (isinstance(x, dict) and "type" in x)]  # their events: theirs
            if items:
                self.events.emit(name, items)
        elif name == "lists_changed":
            self._lists_burst()
        elif name in ("parents", "subs_changed", "sound", "poll_state"):
            self.events.emit(name, payload)
        elif name == "ready":
            self._lists_burst()
            self.events.emit("lanes_updated", {lane.name: [] for lane in self.lanes})
        elif name == "ask_first":
            self.events.emit(name, {**payload, "id": self._p(tag, payload["id"])})
        elif name == "error":
            self.events.emit(name, f"{self.via(tag)}: {payload}")
        # ready, me_updated, requests and activity of the others stay theirs

    @staticmethod
    def _lane_name(tag, name):
        if lanes_module.is_list(name):
            return lanes_module.LIST_PREFIX + tag + SEP + name[len(lanes_module.LIST_PREFIX):]
        return name

    def _own_lane(self, name):
        """A merged lane name → [(core, tag, its name there)]."""
        if lanes_module.is_list(name):
            core, tag, lid = self.split(name[len(lanes_module.LIST_PREFIX):])
            return [(core, tag, lanes_module.LIST_PREFIX + lid)]
        out = [(self.primary, None, name)]
        out += [(c, t, name) for t, c in self.others.items() if name in c.lane_by_name]
        return out

    # ---- followed hashtags: every account's -----------------------------------------
    def _cores(self):
        return [self.primary, *self.others.values()]

    def followed_tags(self):
        """The hashtags any account of this window follows, each once (the main
        account's first): not the main account's alone (10.11). One account failing
        leaves the others' tags; the main one failing fails the list."""
        futs = [core.followed_tags() for core in self._cores()]
        out = Future()

        def done(_f):
            if out.done() or not all(f.done() for f in futs):
                return
            tags, seen = [], set()
            for i, f in enumerate(futs):
                if f.exception() is not None:
                    if i == 0:
                        out.set_exception(f.exception())
                        return
                    log.info("followed tags of another account: %s", f.exception())
                    continue
                for t in f.result() or ():
                    key = _tag_name(t).lower()
                    if key and key not in seen:
                        seen.add(key)
                        tags.append(t)
            out.set_result(tags)
        for f in futs:
            f.add_done_callback(done)
        return out

    def tag_followed(self, name):
        """Does any account follow it; None while none knows yet."""
        said = [core.tag_followed(name) for core in self._cores()]
        return True if any(said) else (None if all(s is None for s in said) else False)

    def follow_tag(self, name, on=True):
        """Follow from the main account; stop following on every account that does —
        the list shows them all as one, so "unfollow" takes it out of all of them."""
        if on:
            return self.primary.follow_tag(name, True)
        for core in self.others.values():
            if core.tag_followed(name):
                core.follow_tag(name, False)
        return self.primary.follow_tag(name, False)

    def tag_info(self, name):
        """The main account's view of the tag, followed if any account follows it."""
        def fix(t):
            if isinstance(t, dict) and t.get("following") is False and \
                    any(c.tag_followed(name) for c in self.others.values()):
                return dict(t, following=True)
            return t
        return self._then(self.primary.tag_info(name), fix)

    # ---- lanes --------------------------------------------------------------------
    @property
    def lists(self):
        out = list(self.primary.lists)
        for tag, core in self.others.items():
            out += [dict(x, id=self._p(tag, x["id"]), title=f"{x['title']} · {self.via(tag)}")
                    for x in core.lists]
        return out

    @property
    def lanes(self):
        out = list(self.primary.lanes)
        for tag, core in self.others.items():
            for lane in core.lanes:
                if lanes_module.is_list(lane.name):
                    out.append(_renamed(lane, self._lane_name(tag, lane.name)))
        return out

    @property
    def lane_by_name(self):
        return {lane.name: lane for lane in self.lanes}

    def lane_title(self, name):
        if lanes_module.is_list(name):
            lid = name[len(lanes_module.LIST_PREFIX):]
            return next((x["title"] for x in self.lists if x["id"] == lid), "?")
        return self.primary.lane_title(name)  # a lane of rules' own title, a tag lane's

    def lane_entries(self, name):
        parts = self._own_lane(name)
        out, seen = [], set()
        for core, tag, own in parts:
            if own not in core.lane_by_name:
                continue
            for item, st in core.lane_entries(own):
                uri = real(st).get("uri") or real(st).get("id")
                if uri in seen:  # the same post through two accounts: the first one
                    continue
                seen.add(uri)
                out.append((self._p(tag, item), self.wrap(tag, st)))
        if len(parts) > 1 and any(t for _c, t, _n in parts):
            by_time = getattr(self.primary.lane_by_name.get(name), "by_status_time", False)
            out.sort(key=lambda e: (real(e[1]) if by_time else e[1]).get("created_at", ""))
        return out

    def lanes_saved(self, cfg):
        """The lane editor wrote the main profile's lanes: it takes them, and so does
        every other account of the window."""
        got = self.primary.lanes_saved(cfg)
        for core in self.others.values():
            core.follow_lanes_of(self.primary.cfg)
        return got

    def lane_notes(self):
        """The rules are the same for every account, what is known differs: each one's
        notes, another account's with its name."""
        out = list(self.primary.lane_notes())
        for tag, core in self.others.items():
            out += [f"{self.via(tag)}: {w}" for w in core.lane_notes() if w not in out]
        return out

    def lane_icon(self, name):
        return None if lanes_module.is_list(name) else self.primary.lane_icon(name)

    def lane_tip(self, name):
        return "" if lanes_module.is_list(name) else self.primary.lane_tip(name)

    def lane_events(self, name, limit=200, which=None):
        """The events a lane of rules shows: the main account's (Activity is its)."""
        return self.primary.lane_events(name, limit, which)

    def unread_ids(self, entries):
        groups = {}
        for item, st in entries:
            core, tag, sid = self.split(st["id"])
            # the whole of it as its account's core has it: a boost's post id too (only
            # the top id unprefixed, a boost stayed unread after its post was read)
            own = self._unwrap(tag, st) if tag else dict(st, id=sid)  # the main: as it is
            groups.setdefault(tag, (core, []))[1].append((item, own))
        out = set()
        for tag, (core, own) in groups.items():
            out |= {self._p(tag, i) for i in core.unread_ids(own)}
        return out

    def unread_count(self, name):
        """A lane of a card a thread ("Commented posts") counts threads, a lane of events
        only its events not seen — as each account's own core does; any other lane — its
        unread posts."""
        lane = self.lane_by_name.get(name)
        if getattr(lane, "events", False) and not getattr(lane, "source", None):
            return self.primary.unread_count(name)  # events are the main account's
        if getattr(lane, "view", "") == "threads":
            return sum(core.unread_count(own) for core, _t, own in self._own_lane(name)
                       if own in core.lane_by_name)
        return len(self.unread_ids(self.lane_entries(name))) + \
            len(self.filter_hidden_unread(name))

    def unread_count_now(self, name):
        """Every account's share, as unread_count (the single core's quick count knows
        its own lanes only; a merged lane sums several)."""
        return self.unread_count(name)

    def filter_hidden_unread(self, name):
        """Every account's unread posts the lane's filters keep out of sight (ids in this
        window's terms; Core.filter_hidden_unread)."""
        return [self._p(tag, i) for core, tag, own in self._own_lane(name)
                if own in core.lane_by_name for i in core.filter_hidden_unread(own)]

    def fresh_count(self, name):
        """"Of them new": every account's share of the lane's last update."""
        return sum(core.fresh_count(own) for core, _t, own in self._own_lane(name)
                   if own in core.lane_by_name)

    def calm(self, name):
        parts = self._own_lane(name)
        return parts[0][0].calm(parts[0][2]) if parts else 0

    def set_calm(self, name, minutes):
        for core, _t, own in self._own_lane(name):
            core.set_calm(own, minutes)

    def set_slow(self, minutes):
        """Slow mode for every account of the window: one pace for all."""
        for core in [self.primary, *self.others.values()]:
            core.set_slow(minutes)

    def mark_read(self, status_ids):
        groups = {}
        for x in status_ids:
            core, tag, sid = self.split(x)
            groups.setdefault(tag, (core, []))[1].append(sid)
        for _tag, (core, ids) in groups.items():
            core.mark_read(ids)

    def on_screen(self, ids):
        """The posts on screen, each to its own account's core (counts.py)."""
        groups = {}
        for x in ids or ():
            core, tag, sid = self.split(x)
            groups.setdefault(tag, (core, []))[1].append(sid)
        for _tag, (core, own) in groups.items():
            core.on_screen(own)

    def thread_sized(self, st):
        """The Thread button's number (threadsize.py), from the account that has it."""
        if not isinstance(st, dict):
            return None
        inner = raw.boosted(st) if isinstance(raw.boosted(st), dict) else st
        core, tag, sid = self.split(str(inner.get("id") or ""))
        if tag is None:
            return self.primary.thread_sized(st)
        n = core.thread_size({"id": sid})
        if n is None:
            return None
        from .threadsize import KEY
        if inner is not st:
            return dict(st, reblog=dict(inner, **{KEY: n}))
        return dict(st, **{KEY: n})

    def set_active_lane(self, name):
        for core, _tag, own in self._own_lane(name) if name else []:
            core.set_active_lane(own)
        if not name:
            for core in [self.primary, *self.others.values()]:
                core.set_active_lane(None)

    def set_active_lanes(self, names):
        per = {id(c): (c, []) for c in [self.primary, *self.others.values()]}
        for name in names or ():
            for core, _tag, own in self._own_lane(name):
                per[id(core)][1].append(own)
        for core, own in per.values():
            core.set_active_lanes(own)

    def load_older(self, name):
        futs = [core.load_older(own) for core, _t, own in self._own_lane(name)
                if own in core.lane_by_name]
        return self._then(futs[0], lambda n: n) if len(futs) == 1 else \
            self.primary.bg.submit(lambda: sum(f.result() for f in futs))  # (not their pool)

    # ---- what cards need ----------------------------------------------------------
    def _by_core(self, statuses):
        groups = {}
        for st in statuses:
            core, tag, own = self.own(st)
            groups.setdefault(tag, (core, []))[1].append(own)
        return groups

    def parents_for(self, statuses):
        out = {}
        for tag, (core, own) in self._by_core(statuses).items():
            for k, v in core.parents_for(own).items():
                out[self._p(tag, k)] = self.wrap(tag, v) if isinstance(v, dict) else v
        return out

    def parent_of(self, status):
        core, tag, own = self.own(status)
        p = core.parent_of(own)
        return self.wrap(tag, p) if isinstance(p, dict) else p

    def ensure_parents(self, statuses):
        for _tag, (core, own) in self._by_core(statuses).items():
            core.ensure_parents(own)

    def my_replies(self, statuses):
        out = {}
        for tag, (core, own) in self._by_core(statuses).items():
            for k, v in core.my_replies(own).items():
                out[self._p(tag, k)] = [self.wrap(tag, x) for x in v]
        return out

    def check_my_replies(self, statuses):
        for _tag, (core, own) in self._by_core(statuses).items():
            core.check_my_replies(own)

    def short_ids(self, statuses):
        # #abc names posts of the main account only (the command line is its)
        return self.primary.short_ids([s for s in statuses if self.split(s["id"])[1] is None])

    # ---- actions on a post go from the account that received it ---------------------
    def _act(self, method, status, *a, **kw):
        core, tag, own = self.own(status)
        return self._wrapped(tag, getattr(core, method)(own, *a, **kw))

    def favourite(self, status):
        return self._act("favourite", status)

    def dislike(self, status):
        return self._act("dislike", status)

    def undislike(self, status):
        return self._act("undislike", status)

    def boost(self, status, *a, **kw):
        return self._act("boost", status, *a, **kw)

    def event_answer(self, status, answer):
        return self._act("event_answer", status, answer)

    def zap_amounts(self, status):
        """Asked of the account that has the post: its zaps, its switch."""
        core, _tag, own = self.own(status)
        return core.zap_amounts(own)

    def zap_account(self, acc_id, sats):
        return self._acc("zap_account", acc_id, sats)

    def delivery_report(self, status):
        """Asked of the account that has the post (a report, not a post: not wrapped)."""
        core, _tag, own = self.own(status)
        return core.delivery_report(own)

    def bookmark(self, status, on=None, folder=None):
        if folder:
            return self._act("bookmark", status, on, folder)
        return self._act("bookmark", status, on)

    def vote(self, status, choices):
        return self._act("vote", status, choices)

    def refresh_poll(self, status):
        return self._act("refresh_poll", status)

    def react(self, status, name, on=True):
        return self._act("react", status, name, on)

    def edit(self, status, *a, **kw):
        return self._act("edit", status, *a, **kw)

    def delete(self, status):
        core, _tag, own = self.own(status)
        return core.delete(own)

    def report(self, status, *a, **kw):
        """To the moderators of the server of the account that has the post."""
        core, _tag, own = self.own(status)
        return core.report(own, *a, **kw)

    def source(self, status):
        core, _tag, own = self.own(status)
        return core.source(own)

    def history(self, status):
        core, tag, own = self.own(status)
        return self._then(core.history(own), lambda v: [self.wrap(tag, x) for x in v or []])

    def subscribed(self, status):
        core, _tag, own = self.own(status)
        return core.subscribed(own)

    def subscribe(self, status):
        core, _tag, own = self.own(status)
        return core.subscribe(own)

    def thread_since_visit(self, ids):
        """A thread is one account's: its root's core says (ids prefixed back)."""
        if not ids:
            return set()
        core, tag, _own = self.split(ids[0])
        own = [x[2] for x in map(self.split, ids) if x[1] == tag]
        return {self._p(tag, i) for i in core.thread_since_visit(own)}

    def thread_quiet(self, status):
        core, _tag, own = self.own(status)
        return core.thread_quiet(own)

    def unsubscribe(self, status):
        core, _tag, own = self.own(status)
        return core.unsubscribe(own)

    def reply_visibility(self, status):
        if status is None:
            return self.primary.reply_visibility(None)
        core, _tag, own = self.own(status)
        return core.reply_visibility(own)

    @told_later
    def post(self, text, visibility, reply_to=None, *a, account=None, **kw):
        """account: "" — the main one, a tag — another (the editor's "From"); None — the
        account that got the post replied to (the main one for a new post). From another
        account than that, the post replied to (and a quote) is looked up on its server
        first; the draft, kept by this window's main account, goes once it's out."""
        core, tag, rid = self.split(reply_to) if reply_to else (self.primary, None, None)
        same = account is None or (account or None) == tag
        if same and kw.get("quote"):
            _its, owner, qid = self.split(kw["quote"])
            if owner == tag:
                kw = dict(kw, quote=qid)
            else:  # another account's post quoted: looked up on this one's server
                same = False
                account = tag or ""
        if same and tag is None:
            kw = self._own_circle(kw, None)
            return core.post(text, visibility, rid, *a, **kw)
        new_tag = tag if same else account or None
        kw = self._own_circle(kw, new_tag)
        target = self.primary if new_tag is None else self.others[new_tag]
        draft = kw.pop("draft_key", None)

        def rest_to(sid, left):  # the parts not sent, in this window's terms
            vis = str(left.get("visibility") or "")
            if vis.startswith("circle:"):
                left = dict(left, visibility="circle:" + str(self._p(new_tag, vis[7:])))
            self.primary.save_draft(self.primary.draft_key(self._p(new_tag, sid)), left,
                                    keep=True)
        kw["rest_to"] = rest_to
        if same:
            fut = target.post(text, visibility, rid, *a, **kw)
            flight = self.primary.send_begins(draft)
            fut.add_done_callback(lambda f: self.primary.send_ends(
                flight, f if f.cancelled() else f.exception()))
            return self._wrapped(tag, fut)
        quote = kw.pop("quote", None)
        flight = self.primary.send_begins(draft)

        def job():
            try:
                there = self._lookup(reply_to, target, self.handle(new_tag)) \
                    if reply_to else None
                q = self._lookup(quote, target, self.handle(new_tag)) if quote else None
                st = target.post(text, visibility, there["id"] if there else None, *a,
                                 quote=q["id"] if q else None, **kw).result()
            except BaseException as e:
                self.primary.send_ends(flight, e)
                raise
            self.primary.send_ends(flight)
            return self.wrap(new_tag, st)
        return self.primary.bg.submit(job)

    @told_later
    def redraft(self, status):
        """Another account's post: refused with words, nothing touched — the editor would
        send it anew from the main one."""
        _core, tag, own = self.own(status)
        if tag is not None:
            from ..i18n import _
            raise ValueError(_("redraft_other_account", acct=self.handle(tag)))
        return self.primary.redraft(own)

    def _own_circle(self, kw, tag):
        """kw with the circle's id as its own server knows it; ValueError when it is
        another account's: the same number there is another circle, other people."""
        if not kw.get("circle"):
            return kw
        _core, owner, cid = self.split(str(kw["circle"]))
        if owner != tag:
            from ..i18n import _
            raise ValueError(_("circle_other_account", acct=self.handle(owner)))
        return dict(kw, circle=cid)

    def _lookup(self, status, target, who):
        """The post (an id or a dict in window terms) as target's server has it: by its
        ActivityPub id, then by its web address (GoToSocial and kin find a post by one
        and not the other). LookupError, said plainly, when neither finds it."""
        from ..i18n import _
        from .model import real
        if not isinstance(status, dict):
            core, tag, sid = self.split(status)
            got = core.store.get_status(sid)
            status = self.wrap(tag, got) if got is not None else {"id": status}
        _core, _mine, own = self.own(status)
        if _core is target and isinstance(own, dict) and own.get("id"):
            return own
        post = real(own) if isinstance(own, dict) else {}
        ways = list(dict.fromkeys(x for x in (post.get("uri"), post.get("url")) if x))
        for q in ways:
            try:
                found = target.api.search(q, kind="statuses", resolve=True, limit=5)
            except Exception as e:  # noqa: BLE001 — the next way, or "not found"
                log.info("as %s: %s: %s", who, q, e)
                continue
            st = next(iter((found or {}).get("statuses") or []), None)
            if st is not None:
                target.store.put_statuses([st])
                return st
        raise LookupError(_("act_as_none", acct=who))

    def hide_post(self, status):
        core, _tag, own = self.own(status)
        return core.hide_post(own)

    def unhide_post(self, status):
        core, _tag, own = self.own(status)
        return core.unhide_post(own)

    def thread(self, sid):
        core, tag, own = self.split(sid)
        if tag is None:
            return core.thread(own)
        return self._then(core.thread(own), lambda nodes: [
            Node(self.wrap(tag, n.status), n.depth, n.number, n.answers,
                 self._p(tag, n.answers_id)) for n in nodes])

    # ---- the same post from another account (ui.act_as) ------------------------------
    def act_accounts(self, status):
        """[(tag, "@acct")]: the accounts that could act on this post besides the one that
        received it (tag None is this window's own account)."""
        _core, mine, _own = self.own(status)
        out = [] if mine is None else [(None, self.handle(None))]
        return out + [(t, self.via(t)) for t in self.others if t != mine]

    def act_as(self, status, tag, action):
        """Like ("fav"), boost ("boost") or find for a reply ("find") the post from
        another account: it is looked up on that account's server by its address, and
        the action goes from there. The result is the post in this window's terms."""
        from .model import real
        target = self.primary if tag is None else self.others[tag]
        who = self.handle(tag)

        def job():
            st = self._lookup(status, target, who)
            if action == "fav" and not raw.liked(real(st)):
                st = target.favourite(st).result()
            elif action == "boost" and not raw.shared(real(st)):
                st = target.boost(st).result()
            return self.wrap(tag, st)
        return self.primary.bg.submit(job)

    # ---- people of another account: through that account ---------------------------
    def _acc(self, method, acc_id, *a, **kw):
        core, tag, own = self.split(acc_id)
        fut = getattr(core, method)(own, *a, **kw)
        if tag is None:
            return fut
        return self._then(fut, lambda r: self._wrap_any(tag, r))

    def _wrap_any(self, tag, r):
        if isinstance(r, list):
            return [self.wrap(tag, x) if isinstance(x, dict) and "content" in x else x
                    for x in r]
        if raw.is_account(r):
            return dict(r, id=self._p(tag, r["id"]))
        return r

    # ---- 0.11 (core/social.py): each on the account the post or person came by ------
    def _people(self, tag, got):
        """({accounts, relations, …}, next) of another account, ids prefixed."""
        res, nxt = got
        if tag is None:
            return got
        res = dict(res, accounts=[dict(a, id=self._p(tag, a["id"])) for a in res["accounts"]],
                   relations={self._p(tag, k): v for k, v in res["relations"].items()})
        return res, nxt

    def who_reacted(self, status, kind, max_id=None):
        core, tag, own = self.own(status)
        return self._then(core.who_reacted(own, kind, max_id), lambda r: self._people(tag, r))

    def who_reacted_from_origin(self, status, kind, have_ids=(), limit=40):
        core, tag, own = self.own(status)
        have = [self.split(i)[2] for i in have_ids]
        return self._then(core.who_reacted_from_origin(own, kind, have, limit),
                          lambda r: self._people(tag, r))

    def mute_thread(self, status, on=True):
        return self._act("mute_thread", status, on)

    def quotes_of(self, status, max_id=None):
        core, tag, own = self.own(status)
        return self._then(core.quotes_of(own, max_id),
                          lambda r: ([self.wrap(tag, s) for s in r[0]], r[1]))

    def revoke_quote(self, my_status, quoting):
        core, tag, mine = self.own(my_status)
        _c, _t, theirs = self.own(quoting)
        return self._wrapped(tag, core.revoke_quote(mine, theirs))

    def remove_follower(self, acc_id):
        return self._acc("remove_follower", acc_id)

    def endorse(self, acc_id, on=True):
        return self._acc("endorse", acc_id, on)

    def familiar(self, acc_id):
        core, tag, own = self.split(acc_id)
        return self._then(core.familiar(own),
                          lambda r: [dict(a, id=self._p(tag, a["id"])) for a in r])

    def account(self, acc_id):
        return self._acc("account", acc_id)

    def relationship(self, acc_id):
        return self._acc("relationship", acc_id)

    def follow(self, acc_id, on=True):
        return self._acc("follow", acc_id, on)

    def follow_anew(self, acc_id):
        return self._acc("follow_anew", acc_id)

    def mute(self, acc_id, on=True, **kw):
        return self._acc("mute", acc_id, on, **kw)

    def block(self, acc_id, on=True):
        return self._acc("block", acc_id, on)

    # a profile's buttons on someone I follow: through the account that follows them
    # (they went to the main one with the prefixed id, and its server said 404)
    def follow_options(self, acc_id, reblogs=None, languages=None):
        return self._acc("follow_options", acc_id, reblogs, languages)

    def notify_posts(self, acc_id, on=True):
        return self._acc("notify_posts", acc_id, on)

    def set_note(self, acc_id, text, old=""):
        return self._acc("set_note", acc_id, text, old)

    def hide_from_home(self, acc_id, on=True):
        return self._acc("hide_from_home", acc_id, on)

    def watch_replies(self, acc_id, on=True):
        return self._acc("watch_replies", acc_id, on)

    def collections_of(self, acc_id):
        return self._acc("collections_of", acc_id)

    def in_collections(self, acc_id):
        return self._acc("in_collections", acc_id)

    def pinned(self, acc_id):
        return self._acc("pinned", acc_id)

    def relation_known(self, acc_id):
        core, _tag, own = self.split(acc_id)
        return core.relation_known(own)

    def followed_since(self, acc_id, rel=None):
        core, _tag, own = self.split(acc_id)
        return core.followed_since(own, rel)

    def _every(self, method):
        """A set of account ids every account keeps (hidden_home, reply_watched), in
        this window's terms."""
        out = set(getattr(self.primary, method)())
        for tag, core in self.others.items():
            out |= {self._p(tag, x) for x in getattr(core, method)()}
        return out

    def hidden_home(self):
        return self._every("hidden_home")

    def reply_watched(self):
        return self._every("reply_watched")

    def featured(self, acc_id):
        core, tag, own = self.split(acc_id)
        return self._then(core.featured(own), lambda r: r if tag is None else dict(
            r, people=[dict(a, id=self._p(tag, a["id"])) for a in r.get("people") or ()]))

    def people(self, acc_id, which, max_id=None):
        core, tag, own = self.split(acc_id)
        _c, _t, mid = self.split(max_id) if max_id else (None, None, max_id)
        return self._then(core.people(own, which, mid), lambda r: self._people(tag, r))

    def account_statuses(self, acc_id, max_id=None, show="all"):
        core, tag, own = self.split(acc_id)
        _c, _t, mid = self.split(max_id) if max_id else (None, None, None)
        return self._then(core.account_statuses(own, mid, show=show),
                          lambda page: [self.wrap(tag, s) for s in page])

    def followed_among(self, accounts):
        if not accounts:
            return self.primary.followed_among([])
        core, tag, _x = self.split(accounts[0]["id"])
        own = [dict(a, id=self.split(a["id"])[2]) for a in accounts]
        return self._then(core.followed_among(own), lambda r: [
            dict(a, id=self._p(tag, a["id"])) for a in r])

    def lists_of(self, acc_id):
        core, tag, own = self.split(acc_id)
        return {self._p(tag, x) for x in core.lists_of(own)}

    @told_later
    def set_in_list(self, list_id, acc_id, on):
        core, tag, lid = self.split(list_id)
        _theirs, owner, who = self.split(acc_id)
        if owner != tag:  # the same number on the list's server is another person
            from ..i18n import _
            raise ValueError(_("list_other_account", acct=self.handle(tag)))
        return core.set_in_list(lid, who, on)

    def circles_of(self, acc_id):
        """Circles are the main account's here: None for someone another account knows."""
        core, tag, own = self.split(acc_id)
        if tag:
            return core.submit(lambda: None)
        return core.circles_of(own)

    def antenna_words(self, list_id, words=None):
        core, _tag, lid = self.split(list_id)
        return core.antenna_words(lid, words)

    def lists_for(self, acc_id):
        """The lists of the account that knows this person by this id."""
        tag = self.split(acc_id)[1]
        return [x for x in self.lists if self.split(x["id"])[1] == tag]

    def create_list(self, title, exclusive=False, add=None, replies_policy=None):
        """A new list — on the account of the person it is made for (add)."""
        core, tag, own = self.split(add)
        return self._then(
            core.create_list(title, exclusive, add=own, replies_policy=replies_policy),
            lambda x: dict(x, id=self._p(tag, x["id"])))

    def update_list(self, list_id, title, exclusive, replies_policy=None):
        core, tag, lid = self.split(list_id)
        if tag:  # `lists` shows whose it is after the name: no part of the name
            title = title.removesuffix(f" · {self.via(tag)}")
        return core.update_list(lid, title, exclusive, replies_policy=replies_policy)

    def delete_list(self, list_id):
        core, _tag, lid = self.split(list_id)
        return core.delete_list(lid)

    def move_list(self, list_id, step):
        core, _tag, lid = self.split(list_id)
        return core.move_list(lid, step)

    def list_people(self, list_id):
        core, tag, lid = self.split(list_id)
        return self._then(core.list_people(lid), lambda r: self._people(tag, r))

    # ---- the whole family ------------------------------------------------------
    def connect(self):
        for tag, core in self.others.items():
            if core.logged_in:
                # each one polls once it's connected; one that can't stays quiet
                core.connect().add_done_callback(
                    lambda f, c=core, t=tag: c.start_polling() if f.exception() is None
                    else log.warning("merge: %s didn't connect: %s", t, f.exception()))
        return self.primary.connect()

    def start_polling(self):
        self.primary.start_polling()  # the others start when they've connected

    def stream_allowed(self, on):
        for core in [self.primary, *self.others.values()]:
            core.stream_allowed(on)

    def poll_now(self):
        for core in [self.primary, *self.others.values()]:
            core.poll_now()

    hand_refreshes = 0

    def refresh_by_hand(self):
        """Refresh in the merged window: every account's round, and the held new posts
        (feed.on_new = "hold") let in."""
        self.hand_refreshes += 1
        for core in self.others.values():
            core.refresh_by_hand()
        return self.primary.refresh_by_hand()  # how it went: the main account's round

    def shutdown(self):
        for core in [*self.others.values(), self.primary]:
            core.shutdown()

    def poll_state(self):
        """The lanes' freshness over every account: busy while any of them is starting
        or in a round (the curtain's opossum swings), failing as the worst of them, and
        ok_at the oldest last good round of those that had one — the window is as fresh
        as its stalest account. One not logged in, or that can't say, is left out."""
        states = []
        for tag, core in [(None, self.primary), *self.others.items()]:
            if tag is not None and not core.logged_in:
                continue  # never connects: says nothing of the window's freshness
            try:
                st = core.poll_state()
            except Exception:  # noqa: BLE001 — a core that doesn't say
                continue
            if isinstance(st, dict):
                states.append(st)
        oks = [st["ok_at"] for st in states if isinstance(st.get("ok_at"), (int, float))]
        return {"busy": any(st.get("busy") for st in states),
                "ok_at": min(oks) if oks else None,
                "failing": max([int(st.get("failing") or 0) for st in states] or [0])}

    def pause_polling(self, on=True):
        """A phone's app out of sight: every account's rounds stop, and come back."""
        for core in [self.primary, *self.others.values()]:
            core.pause_polling(on)

    def poll_once(self):
        """One round of every connected account, here and now (a phone's round in the
        background, the poller paused); one that fails doesn't stop the rest."""
        for tag, core in self.others.items():
            if core.logged_in and core.me is not None:
                try:
                    core.poll_once()
                except Exception as e:  # noqa: BLE001 — the others still get their round
                    log.warning("merge: %s's round failed: %s", tag, e)
        return self.primary.poll_once()


class _Store:
    """The bits of the store the window reads, routed by id."""

    def __init__(self, merged):
        self.m = merged

    def get_status(self, sid):
        core, tag, own = self.m.split(sid)
        return self.m.wrap(tag, core.store.get_status(own))

    def read_set(self, ids):
        out = set()
        groups = {}
        for x in ids:
            core, tag, own = self.m.split(x)
            groups.setdefault(tag, (core, []))[1].append(own)
        for tag, (core, own) in groups.items():
            out |= {self.m._p(tag, i) for i in core.store.read_set(own)}
        return out

    def __getattr__(self, name):
        return getattr(self.m.primary.store, name)


def _renamed(lane, name):
    from dataclasses import replace
    return replace(lane, name=name)


def _tag_name(t):
    """A followed hashtag's name, from the model's Tag or the server's dict."""
    name = t.get("name") if isinstance(t, dict) else getattr(t, "name", "")
    return str(name or "").lstrip("#")
