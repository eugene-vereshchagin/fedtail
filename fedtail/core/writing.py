"""Writing: a post, a reply, a chain of them, an edit (and its history), a redraft; its
visibility, the accounts it may go from, what the editor completes (tags, people,
emoji, a link's quote); drafts; my profile."""

import functools
import logging
import re
import threading
import time
from typing import Any

import requests

from .model import interaction_policy, looks_sent, narrower, real, send_key
from .proto import Error as ApiError  # the protocol's error answer (core/proto.py)
from .proto import ServerError, raw
from .state import CoreState

log = logging.getLogger("fedtail.core.app")  # the Core's log: one name for all its parts
_DRAFTS = threading.RLock()  # a draft moved, looked at and dropped: never half-way through
#                             an editor's autosave (its thread is another)


def _homeless(data, *more):
    """A draft without "from" (send_begins): it is where it belongs now. more: other marks
    that go — "line", the input line's own (common/split.LINE): no more its to write."""
    return {k: v for k, v in data.items() if k != "from" and k not in more}


def _answers(key):
    """Is this the draft of an answer, a quote or a call into a thread?"""
    return str(key or "").startswith(("reply:", "quote:", "invite:"))


def _same_words(a, b):
    """Two drafts of the same words: whoever kept them wrote the rest its own way (a
    page trims the text, a phone names no pictures)."""
    def words(d):
        return (str(d.get("text") or "").strip(), str(d.get("cw") or "").strip(),
                d.get("poll") or None)
    return bool(a) and words(a) == words(b)


def told_later(post):
    """What post refuses at once (a circle of another account, no such feature) is the
    future's error, as the server's refusal is: an editor hears of both in one place."""
    @functools.wraps(post)
    def wrapped(self, *a, **kw):
        try:
            return post(self, *a, **kw)
        except Exception as e:
            from .social import NotSupported
            if not isinstance(e, (ValueError, NotSupported)):
                raise  # a mistake of ours: loud
            why = e

            def refused():
                raise why
            fut = getattr(self, "primary", self).bg.submit(refused)
            fut.settled = fut
            return fut
    return wrapped


class MaybeSent(Exception):
    """The server didn't answer a send in time, and couldn't say whether the post was
    made: it may be out, or not. Retrying blindly may post it twice."""
    maybe_sent = True

    def __init__(self, cause):
        from ..i18n import _
        status = getattr(cause, "status", None)
        super().__init__(_("post_maybe_sent",
                           err=f"HTTP {status}" if status else cause.__class__.__name__))


# what a proxy in front of the server says when it gave up waiting for it: the server may
# well have made the post meanwhile (502 after 45 s, 20.12) — as a timeout, not a "no"
GATEWAY_GAVE_UP = (502, 504, 524)


def answer_lost(e):
    """Did a send's answer get lost on the way (so the post may be out), rather than the
    server saying no?"""
    if isinstance(e, (requests.Timeout, requests.ConnectionError)):
        return True
    return isinstance(e, ServerError) and getattr(e, "status", None) in GATEWAY_GAVE_UP


def _post_print(media, sensitive, poll, extra):
    """What besides its words makes a post the one it is, for its Idempotency-Key: its
    files (path, size, words), sensitive, poll, quote, language; its title, the circle it
    goes to, the event it is (the same words to another circle are another post)."""
    import os
    files = []
    for m in media or ():
        try:
            size = os.path.getsize(m[0])
        except OSError:
            size = -1
        files.append((str(m[0]), size) + tuple(str(x) for x in m[1:]))
    out = (files, bool(sensitive), poll, extra.get("quoted_status_id"), extra.get("language"))
    more = tuple((k, extra[k]) for k in ("title", "circle", "event") if extra.get(k))
    return repr(out + more)


def _mentions_of(st, me):
    """@user@server of whom a post I made names, me aside."""
    mine = str((me or {}).get("id") or "")
    return [raw.handle(m) for m in st.get("mentions") or []
            if raw.handle(m) and str(m.get("id") or "") != mine]


def _named(text, accts):
    """`text` with those of `accts` it doesn't name yet put before it."""
    def names(a):  # @bob@server, or @bob as typed (the server took it so)
        user = re.escape(a.split("@")[0])
        return re.search(rf"(?<![\w@])@{user}(@{re.escape(a.split('@', 1)[1])})?(?![\w@-])(?!\.\w)"
                         if "@" in a else rf"(?<![\w@])@{user}(?![\w@-])(?!\.\w)", text, re.I)
    lead = [f"@{a}" for a in accts if not names(a)]
    return " ".join(lead + [text]) if lead else text


class WritingMixin(CoreState):
    """A part of Core (core/app.py): see the module's words."""

    def prepare_completion(self):
        """Everything the editor's completion needs (#tags, @names, :emoji:), warmed in
        the background — once a run: the counts then keep themselves up to date. Every
        editor of every interface asks as it opens, and the suggestions ask themselves,
        so none can forget (GTK's and the terminal's never had any: 20.11)."""
        if self._completion_warm:
            return
        self._completion_warm = True
        self.prepare_tags()
        self.prepare_people()
        if self.cfg["post"].get("complete_emoji", True):
            self.prepare_emoji()

    def prepare_tags(self):
        """Warm up what tag_suggestions() needs, in the background: the tags of the
        stored posts and the tags you follow."""
        self.bg.submit(self.store.tag_counts)
        if self._followed_tag_names is None:
            self._followed_tag_names = set()

            def followed():
                try:
                    self._followed_tag_names = {t["name"] for t in self.api.followed_tags()
                                                if t.get("name")}
                except Exception as e:  # noqa: BLE001 — only suggestions are missing then
                    log.info("followed tags: %s", e)
            self.bg.submit(followed)

    def prepare_people(self):
        self.bg.submit(self.store.people_counts)

    def prepare_emoji(self):
        """The server's own emoji, once a run, for emoji_suggestions()."""
        if self._emoji is not None or not self.api:
            return
        self._emoji = []

        def job():
            try:
                self._emoji = [e for e in self.api.custom_emojis()
                               if e.get("shortcode") and e.get("visible_in_picker", True)]
            except Exception as e:  # noqa: BLE001 — only suggestions are missing then
                log.info("custom emoji: %s", e)
        self.bg.submit(job)

    def emoji_all(self):
        """Future: every emoji of my server the picker shows ([emoji dict], by category
        and shortcode) — fetched now if not yet (prepare_emoji fetches in the
        background: a picker opened first must not be empty)."""
        def job():
            have = self._emoji
            if not have and self.api:
                try:
                    have = [e for e in self.api.custom_emojis()
                            if e.get("shortcode") and e.get("visible_in_picker", True)]
                except Exception as e:  # noqa: BLE001 — said by the caller
                    log.info("custom emoji: %s", e)
                    raise
                self._emoji = have
            return sorted(have or (), key=lambda e: (str(e.get("category") or ""),
                                                      e["shortcode"].casefold()))
        return self.submit(job)

    def emoji_suggestions(self, prefix, limit=8):
        """The server's emoji whose shortcode has prefix (no ":"): starting with it
        first, then containing it. [(shortcode, emoji dict)]."""
        self.prepare_completion()
        p = prefix.casefold()
        if not p:
            return []
        every = self._emoji or []
        starts = [e for e in every if e["shortcode"].casefold().startswith(p)]
        within = [e for e in every if p in e["shortcode"].casefold() and e not in starts]
        best = sorted(starts, key=lambda e: e["shortcode"].casefold()) + \
            sorted(within, key=lambda e: e["shortcode"].casefold())
        return [(e["shortcode"], e) for e in best[:limit]]

    def emoji_standard(self, words=""):
        """The picker's "Standard" tab: every Unicode emoji (core/emojis.picker), or those
        `words` find, the best first; [] with post.emoji_standard off."""
        from . import emojis
        if not self.cfg["post"].get("emoji_standard", True):
            return []
        return emojis.picker(words)

    def emoji_standard_suggestions(self, prefix, limit=8):
        """The standard emoji for `:smi` as one types: [(the emoji, ":smile: label")]."""
        from . import emojis
        if not self.cfg["post"].get("emoji_standard", True) or len(prefix) < 2:
            return []
        return emojis.suggestions(prefix, limit)

    def mention_suggestions(self, prefix, limit=8):
        """People whose address or name starts with prefix (no "@"), the most seen
        first: [(acct, display name)]. Never yourself."""
        self.prepare_completion()
        p = prefix.casefold()
        if not p:
            return []
        me = raw.handle(self.me).casefold()
        found = []
        for key, (acct, name, n) in (self.store.people_counts(compute=False) or {}).items():
            if key == me:
                continue
            words = [key, key.split("@")[0]] + [w.casefold() for w in (name or "").split()]
            if any(w.startswith(p) for w in words):
                found.append((-n, acct.casefold(), acct, name))
        found.sort()
        return [(acct, name) for _n, _k, acct, name in found[:limit]]

    def tag_suggestions(self, prefix, limit=8):
        """Tags starting with prefix (no "#"): the ones you follow first, then the
        most used in the posts fedtail has seen."""
        self.prepare_completion()
        p = prefix.casefold()
        if not p:
            return []
        followed = self._followed_tag_names or set()
        counts = self.store.tag_counts(compute=False) or {}
        score = {}
        for key, (name, n) in counts.items():
            if key.startswith(p):
                score[key] = [name, n]
        for name in followed:
            if name.casefold().startswith(p):
                score.setdefault(name.casefold(), [name, 0])[1] += 1_000_000
        best = sorted(score.values(), key=lambda x: (-x[1], x[0].casefold()))
        return [name for name, _n in best[:limit]]

    _LAST_LINK = re.compile(r"\s*(https?://\S+)\s*$")

    def _link_quote(self, text):
        """post.link_quote: the text ends with a post's address → (the text without it,
        the post's id here) when its author lets it be quoted; else (text, None)."""
        m = self._LAST_LINK.search(text or "")
        if not m:
            return text, None
        try:
            got = self.api.search(m.group(1), kind="statuses", resolve=True, limit=1)
        except Exception as e:  # noqa: BLE001 — the link stays a link
            log.debug("link quote: %s", e)
            return text, None
        st = (got.get("statuses") or [None])[0] if isinstance(got, dict) else None
        policy = ((st or {}).get("quote_approval") or {}).get("current_user")
        if not st or policy not in ("automatic", "manual"):
            return text, None
        self.store.put_statuses([st])
        rest = text[:m.start()].rstrip()
        log.info("link quote: %s quoted", st["id"])
        return (rest or text), st["id"]

    def my_profile(self):
        """My account as the editor needs it (bio and fields as typed)."""
        return self.call_api("verify_credentials")

    def update_profile(self, **changes):
        def job():
            me = self.api.update_credentials(**changes)
            self.me = me
            self.emit("me_updated", me)
            return me
        return self.submit(job)

    def default_visibility(self):
        """post.default_visibility; "server" — what's set on the server's web side."""
        v = self.cfg["post"]["default_visibility"]
        if v == "server":
            v = self.server_prefs.get("posting:default:visibility")
            if v not in ("public", "unlisted", "private", "direct"):
                # not heard yet: the narrower guess. Heard, and it has no such setting:
                # its own default
                v = "public" if self.server_prefs else "private"
        return v

    def reply_visibility(self, parent):
        default = self.default_visibility()
        if parent is None:
            return default
        pv = real(parent).get("visibility", "public")
        if self.cfg["post"]["reply_never_wider"]:
            return narrower(pv, default)
        return default

    def post_accounts(self, reply_to=None):
        """The editor's "From": one account here — nothing to choose (core/merged.py has
        the window with all of them)."""
        return [], ""

    def media_refused(self, paths):
        """The attachments my server says it won't take (its supported_mime_types), as
        words to show, or "" — all fine, the server doesn't say, or post.check_media_types
        is off. Asked before anything is uploaded: no wait for a 422."""
        if not self.cfg["post"].get("check_media_types", True):
            return ""
        from pathlib import Path

        from ..i18n import _
        from ..protocols.base import media_taken
        types = list(getattr(self.caps, "media_types", None) or [])
        bad = [Path(str(p)).name for p in paths if not media_taken(p, types)]
        if not bad:
            return ""
        return _("filetype_refused", names=", ".join(bad), kinds=self._media_kinds(types))

    @staticmethod
    def _media_kinds(types):
        """A server's MIME types in short words: "pictures, video, sound, .pdf"."""
        from ..i18n import _
        from ..protocols.base import MEDIA_TYPES
        words, rest = [], []
        for key, major in (("filetype_image", "image/"), ("filetype_video", "video/"),
                           ("filetype_audio", "audio/")):
            if any(str(t).lower().startswith(major) for t in types):
                words.append(_(key))
        by_type = {}
        for ext, kind in MEDIA_TYPES.items():
            by_type.setdefault(kind, ext)
        for t in types:
            t = str(t).lower()
            if not t.startswith(("image/", "video/", "audio/")):
                ext = by_type.get(t) or t
                if ext not in rest:
                    rest.append(ext)
        return ", ".join(words + rest[:12])

    def _media_taken(self, media):
        refused = self.media_refused([m[0] for m in media])
        if refused:
            raise ValueError(refused)

    @told_later
    def post(self, text, visibility, reply_to=None, spoiler="", media=(), draft_key=None,
             language=None, sensitive=False, poll=None, quote=None, scheduled_at=None,
             account=None, title="", circle=None, event=None, rest_to=None):
        """media: [(path, description)], [(path, description, (x, y) focus point)] or
        [(path, description, focus or None, cover picture's path)].
        language: ISO 639 code, None — post.language,
        "" — none (the server's default). The draft is dropped once the post is out,
        even if the window that sent it is gone by then; while it goes the draft waits under
        a name of its own (send_begins), so another editor may begin under draft_key. rest_to: who
        keeps the parts of a chain that didn't go out, rest_to(id of the last one that did,
        the draft) — None: this core. The future is done once the
        post is made and stored — its bookkeeping (read marks, lanes, threads) goes on
        after; `.settled` is the future of all of it.
        title: the post's title (Friendica, GtS++: capability "title"); circle: the id of
        a circle the post goes to instead of `visibility` ("circle_visibility": Friendica's
        circles are its lists, GtS++'s its own) — a server without them says
        NotSupported. event: a calendar event of mine instead of a post (capability
        "make_events": Nostr's NIP-52) — {"start", "end"} as event_times() reads them,
        "location"; the title its name, the text its description."""
        from .social import NotSupported
        if event is not None:
            if not self.caps.has("make_events"):
                raise NotSupported("make_events")
            event = dict(event_times(event.get("start"), event.get("end")),
                         location=str(event.get("location") or "").strip())
            if not str(title or "").strip():
                from ..i18n import _
                raise ValueError(_("event_no_title"))
            scheduled_at = None
            if event["location"] and not self.caps.has("event_place"):
                text = f"📍 {event['location']}\n\n{text}".strip()  # said in words there
        if poll and not self.caps.has("polls"):
            raise NotSupported("polls")
        if title and not self.caps.has("title") and event is None:
            raise NotSupported("title")
        if circle:
            if not self.caps.has("circle_visibility"):
                raise NotSupported("circle_visibility")
            visibility = "private"  # the client puts the circle in its place
        lang = self.cfg["post"]["language"] if language is None else language
        from . import rss
        if rss.is_rss(str(reply_to or "")) or rss.is_rss(str(quote or "")):
            from ..i18n import _
            raise ValueError(_("rss_local_only"))
        from .model import chain_parts
        parts = chain_parts(text) if self.cfg["post"].get("chain", True) and \
            not scheduled_at and event is None else [text]
        if len(parts) > 1:
            text, rest = parts[0], parts[1:]
        else:
            rest = []

        def job():
            nonlocal text
            self._media_taken(media)
            ids = [(self.api.upload_media(m[0], m[1], m[2] if len(m) > 2 else None,
                                          thumbnail=m[3]) if len(m) > 3 and m[3] else
                    self.api.upload_media(m[0], m[1], m[2] if len(m) > 2 else None))["id"]
                   for m in media]
            extra = {"language": lang} if lang else {}
            if title:
                extra["title"] = title
            if circle:
                extra["circle"] = str(circle)
            if event is not None:
                extra["event"] = event
            if sensitive and ids:
                extra["sensitive"] = True
            if poll and not ids:  # a server takes either pictures or a poll
                extra["poll"] = poll
            if not quote and self.cfg["post"].get("link_quote"):  # a post's link at the end
                text, found = self._link_quote(text)
                if found:
                    extra["quoted_status_id"] = found
            if quote:
                extra["quoted_status_id"] = quote
            if self.cfg["post"].get("quote_policy"):
                extra["quote_policy"] = self.cfg["post"]["quote_policy"]
            policy = interaction_policy(self.cfg["post"])
            if policy and self.caps.software in ("gotosocial", "gtspp"):
                extra["interaction_policy"] = policy
            if scheduled_at:
                # with its key and the send's patience, as a post going out now: an
                # answer lost made a second one waiting on the server at the retry
                extra["scheduled_at"] = scheduled_at
                wait = max(10, int(self.cfg["post"].get("send_timeout", 90)))
                key = self._send_key(text, reply_to, visibility, spoiler,
                                     _post_print(media, sensitive, poll, extra))
                try:
                    st = self.api.post_status(self._lines_kept(text), visibility, reply_to,
                                              spoiler, ids,
                                              self.markdown, idempotency_key=key,
                                              timeout=(10, wait), **extra)
                except (requests.Timeout, requests.ConnectionError, ServerError) as e:
                    if not answer_lost(e):
                        raise
                    raise MaybeSent(e) from e  # sent again, the key gives the same one
                self._note_send_key(f"scheduled:{(st or {}).get('id')}", key)
                self.send_ends(flight)
                log.info("scheduled for %s", scheduled_at)
                return dict(st or {}, scheduled=True)
            started = time.time()
            wait = max(10, int(self.cfg["post"].get("send_timeout", 90)))
            key = self._send_key(text, reply_to, visibility, spoiler,
                                 _post_print(media, sensitive, poll, extra))
            try:
                st = self.api.post_status(
                    self._lines_kept(text), visibility, reply_to, spoiler, ids, self.markdown,
                    idempotency_key=key, timeout=(10, wait), **extra)
            except (requests.Timeout, requests.ConnectionError, ServerError) as e:
                if not answer_lost(e):
                    raise
                # the request may well have got there and the post been made, only the
                # answer was lost: look before saying "not sent" (a retry = a double)
                st = self._find_sent(text, reply_to, started, key, len(ids or ()), spoiler)
                if st is None:
                    raise MaybeSent(e) from e
                log.info("send: no answer (%s), but the post is there: %s",
                         f"HTTP {e.status}" if isinstance(e, ServerError)
                         else e.__class__.__name__, st.get("id"))
            log.debug("posted %s", st.get("id"))
            self._note_send_key(st.get("id"), key)
            chain, prev = [st], st
            # a chain to a few (direct, followers only): each part names whom the first
            # did — a part naming nobody reached no one (21.11)
            who = _mentions_of(st, self.me) if visibility in ("direct", "private") else []
            more = {"language": lang} if lang else {}
            for k in ("interaction_policy", "quote_policy", "circle"):
                if k in extra:
                    more[k] = extra[k]
            for i, part in enumerate(rest):  # the rest of a chain: each answering the last
                part = _named(part, who)
                # the key it would have as a post of its own: the rest sent from the draft
                # after an answer lost is the same post to the server, not a second one
                pkey = self._send_key(part, prev["id"], visibility, spoiler,
                                      _post_print((), False, None, more))
                begun = time.time()
                try:
                    try:
                        prev = self.api.post_status(self._lines_kept(part), visibility,
                                                    prev["id"], spoiler,
                                                    [], self.markdown, idempotency_key=pkey,
                                                    timeout=(10, wait), **more)
                    except (requests.Timeout, requests.ConnectionError, ServerError) as e:
                        if not answer_lost(e):
                            raise
                        found = self._find_sent(part, prev["id"], begun, pkey, 0, spoiler)
                        if found is None:
                            raise MaybeSent(e) from e
                        prev = found
                    chain.append(prev)
                    try:
                        self._note_send_key(prev.get("id"), pkey)
                    except Exception:  # the part is out whatever the store says
                        log.exception("noting a part's key failed")
                except Exception as e:  # noqa: BLE001 — whatever it was
                    # the first part is out: a part that failed ends the chain there, and
                    # says so — the send isn't a failure (again = the parts out twice)
                    log.warning("chain: part %d of %d failed: %s", i + 2, len(rest) + 1,
                                e.__class__.__name__)
                    said = f"{len(chain)} / {len(rest) + 1}: {e}"
                    from ..i18n import _
                    try:  # the parts not sent: a draft, answering the last one that is out
                        left = {"text": "\n---\n".join([part] + rest[i + 1:]), "cw": spoiler,
                                "visibility": f"circle:{circle}" if circle else visibility,
                                "language": lang}  # ("" too: none chosen is a choice)
                        if rest_to is not None:
                            rest_to(prev["id"], left)
                        else:
                            self.save_draft(self.draft_key(prev["id"]), left, keep=True)
                        said += "\n" + _("chain_rest_kept")
                    except Exception:
                        log.exception("keeping the rest of a chain failed")
                    self.emit("error", said)
                    break
            if rest:
                log.info("chain: %d posts", len(chain))
            # the post is out; nothing below may turn that into a reported failure
            made = dict(st, chain=len(chain)) if rest else st
            try:
                self.sound_moment("sent")
                self.send_ends(flight)
                self.store.put_statuses(chain)
            except Exception:
                log.exception("storing the post sent failed")
            # the window hears now: what follows (read marks, the lanes counted anew on
            # their events) took 3 s and more, the editor standing open all the while
            # over a post already in the lanes and boosted (16.11)
            if not out.done():
                out.set_result(made)
            try:
                # mine are read; the post answered too (reading.replied_is_read)
                answered = [reply_to] if reply_to and self.cfg["read"].get(
                    "replied_is_read", True) else []
                self.mark_read([x["id"] for x in chain] + answered)
                if self._carry_my_direct(chain):  # the dialogue: mine at once
                    self.emit("lanes_updated", {n: [] for n in self.private_lanes()})
                self._auto_subscribe([st])
                q = extra.get("quoted_status_id")
                if q:  # threads.auto = "quotes": the thread of the post I quoted
                    self._follow_for("quotes", self.store.get_status(str(q)) or {"id": q})
                if reply_to:
                    # "you replied" under the post answered: the lanes it is in look again
                    # now (it changed no lane's list of posts, so nothing else tells them)
                    self.emit("parents")
                    # and a thread open on it takes my answer in: stored already, the
                    # next round doesn't count it new
                    self._answers_in_open_threads(
                        [(x["id"], raw.reply_to(x)) for x in chain])
            except Exception:
                log.exception("bookkeeping after post failed")
            self.poll_now()
            return made

        def run():
            try:
                res = job()
            except BaseException as e:
                self.send_ends(flight, e)
                if not out.done():
                    out.set_exception(e)
                raise
            if not out.done():
                out.set_result(res)
            return res
        from concurrent.futures import Future
        out = Future()  # the post made (or the error) — before its bookkeeping
        flight = self.send_begins(draft_key)
        # …and once that is done too (tests, the CLI); in a pool of its own (Core.sends)
        out.settled = self.sends.submit(run)
        if out.settled.cancelled():  # shut down
            self.send_ends(flight, out)
            out.cancel()
        return out

    # Mastodon keeps a key for an hour; a post deleted meanwhile burns its key: sent
    # again (a redraft, the same words), it would answer with the deleted one, or 404
    KEY_HOURS = 1

    def _keys(self, name):
        now = time.time()
        return {k: v for k, v in (self.store.kv_get(name, {}) or {}).items()
                if now - float(v[-1] if isinstance(v, list) else v) < self.KEY_HOURS * 3600}

    def _send_key(self, *what):
        import hashlib
        key = send_key(self.me and self.me["id"], *what)
        burnt = self._keys("send_keys_burnt")
        while key in burnt:  # the same, made anew: a key of its own (the same each try)
            key = "fedtail-" + hashlib.sha256(key.encode()).hexdigest()[:40]
        return key

    def _note_send_key(self, sid, key):
        if sid:
            kept = self._keys("send_keys")
            kept[str(sid)] = [key, time.time()]
            self.store.kv_set("send_keys", kept)

    def _burn_send_key(self, sid):
        """My post `sid` deleted: the key it was sent with is spent."""
        kept = self._keys("send_keys")
        got = kept.pop(str(sid), None)
        if got:
            burnt = self._keys("send_keys_burnt")
            burnt[got[0]] = time.time()
            self.store.kv_set("send_keys_burnt", burnt)
            self.store.kv_set("send_keys", kept)

    def _find_sent(self, text, reply_to, since, key=None, media=0, cw=""):
        """My post with this text (and this parent) made since then — or None, also when
        the server can't say right now either. One sent before under another key (a like
        post a minute ago) isn't it."""
        if not self.me:
            return None
        try:
            mine = self.api.account_statuses(self.me["id"], limit=10) or []
        except (requests.RequestException, ApiError) as e:
            log.warning("send: can't check whether the post got there: %s",
                        e.__class__.__name__)
            return None
        others = {sid for sid, v in self._keys("send_keys").items() if v[0] != key}
        return next((st for st in mine if str(st.get("id")) not in others and
                     looks_sent(st, text, reply_to, since, media=media, cw=cw)), None)

    def _lines_kept(self, text):
        """The text as it goes to my server: where Markdown takes a single line break for
        a space (Akkoma, Pleroma: "one\\ntwo" came out as "one two", the lab of 26.12),
        with breaks it keeps. GoToSocial keeps them as they are."""
        if not self.markdown or self.caps.software not in ("akkoma", "pleroma"):
            return text
        from .model import hard_breaks
        kept = hard_breaks(text)
        return kept if len(kept) <= self.caps.max_characters else text

    def edit(self, status, text, spoiler="", draft_key=None, media=None):
        """Change my post's text and warning; its pictures stay. media: {media id:
        (description, (x, y) focus or None)} — their words and focus point anew."""
        s = real(status)

        def job():
            ids = [m["id"] for m in raw.media(s)]
            attrs = [dict({"id": mid, "description": desc or ""},
                          **({"focus": f"{float(focus[0]):.2f},{float(focus[1]):.2f}"}
                             if focus else {}))
                     for mid, (desc, focus) in (media or {}).items() if mid in ids]
            # as it was: see edit_status
            keep: dict[str, Any] = {"sensitive": bool(s.get("sensitive"))}
            if s.get("poll"):
                keep["poll"] = s["poll"]
            if attrs:
                keep["media_attributes"] = attrs
            st = self.api.edit_status(s["id"], self._lines_kept(text), spoiler, ids,
                                      self.markdown, **keep)
            self.store.put_statuses([st])
            if draft_key:
                self.delete_draft(draft_key)
            self.emit("status_updated", st)
            return st
        return self.sends.submit(job)  # out at once, as a post (Core.sends)

    def source(self, status):
        """What I typed for this post; the shown text if the server can't say."""
        s = real(status)

        def job():
            try:
                return self.api.status_source(s["id"])
            except ApiError:
                from .model import html_to_text
                return raw.source(html_to_text(s.get("content", "")), raw.warning(s))
        return self.submit(job)

    def history(self, status):
        return self.call_api("status_history", real(status)["id"])

    def _update(self, st):
        self.store.put_statuses([st])
        self.emit("status_updated", st)
        return st

    @staticmethod
    def _on_server(s):
        """A post that lives only here (an RSS feed's item, core/rss.py): no server to
        like, boost or answer it on — said so, not asked."""
        from . import rss
        if rss.is_rss(s):
            from ..i18n import _
            raise ValueError(_("rss_local_only"))

    def _act_on(self, s, call):
        """call(id) on my server for the post s. "Not found" for another server's post:
        mine has forgotten it (GoToSocial drops old remote posts, 25.11: a bot's posts of
        a week ago — every like and boost a 404, the buttons looked dead), so it is fetched
        again by its address and asked once more under the id it has now. The answer
        keeps the id the lanes know it by."""
        from urllib.parse import urlsplit
        try:
            return call(s["id"])
        except ApiError as e:
            uri = s.get("uri") or ""
            if e.status not in (404, 410) or not uri.startswith("https://") or \
                    (urlsplit(uri).hostname or "").lower() in self._own_hosts():
                raise
            try:
                found = self.api.search(uri, kind="statuses", resolve=True, limit=1)
            except ApiError:
                raise e from None
            fresh = next((x for x in (found or {}).get("statuses") or ()
                          if x.get("uri") == uri and x.get("id") != s["id"]), None)
            if fresh is None:
                raise
            log.info("post %s: gone from my server, fetched again as %s", s["id"],
                     fresh["id"])
            got = call(fresh["id"])
        inner = raw.boosted(got) if isinstance(got, dict) else None
        if isinstance(inner, dict) and inner.get("id") == fresh["id"]:
            return raw.with_boosted(got, dict(inner, id=s["id"]))
        return dict(got, id=s["id"]) if isinstance(got, dict) and \
            got.get("id") == fresh["id"] else got

    def _chosen(self, visibility):
        """Who sees a post, in a draft's words: a server with circles gives the circle's
        id where others have "public"."""
        if visibility in ("public", "unlisted", "private", "direct") or \
                not self.caps.has("circle_visibility"):
            return visibility
        return f"circle:{visibility}"

    def redraft(self, status):
        """Delete my post and give back what it was made of, for a new draft: its text as
        I typed it (the source, not the server's HTML), CW, who sees it, language, what it
        answers. Pictures don't come back (servers drop them with the post). The words are
        kept first: "kept" — the draft's name, for take_draft."""
        s = real(status)

        def job():
            src = {}
            try:
                src = self.api.status_source(s["id"]) or {}
            except ApiError as e:
                log.info("redraft %s: no source (%s), the text from the card", s["id"], e)
            from .model import html_to_text
            was = {"text": src.get("text") or html_to_text(s.get("content") or ""),
                   "cw": raw.warning(src) if raw.says_warning(src) else raw.warning(s),
                   "visibility": self._chosen(s.get("visibility") or "private"),
                   "language": s.get("language") or "", "poll": raw.poll_again(s)}
            # ("from": opened from Drafts it answers its post, was the deletion's answer lost)
            kept = self.set_aside(data=dict(was, media=[],
                                            **{"from": self.draft_key(raw.reply_to(s))}))
            try:
                self.api.delete_status(s["id"])
            except ApiError as e:  # refused: the post stands (no answer — who knows: kept)
                if kept and not answer_lost(e) and getattr(e, "status", None) not in (404, 410):
                    self.delete_draft(kept)
                raise
            self._burn_send_key(s["id"])
            self.store.delete_status(s["id"])
            self.emit("status_deleted", s["id"])
            return dict(was, reply_to=raw.reply_to(s), media=len(raw.media(s)), kept=kept)
        return self.submit(job)

    @staticmethod
    def draft_key(reply_to_id=None, quote_id=None):
        if quote_id:
            return f"quote:{quote_id}"
        return f"reply:{reply_to_id}" if reply_to_id else "new"

    def get_draft(self, key):
        return self.store.get_draft(key)

    def save_draft(self, key, data, keep=False):
        """Keep a draft — with post.drafts_autosave, or always when `keep` (the editor
        gone while it sends in the background: a failure must not lose the text)."""
        if keep or self.cfg["post"]["drafts_autosave"]:
            with _DRAFTS:
                home = self._homes.get(key) or (self.store.get_draft(key) or {}).get("from") \
                    if key.startswith("new:") and "from" not in data else None
                self.store.save_draft(key, dict(data, **{"from": home}) if home else data)
            if self.sync:
                self.sync.record_draft(key)

    def drafts(self):
        """[(key, data, updated)] — every kept draft, the newest first (post.drafts_place);
        those of posts on their way aside: they aren't waiting for anybody."""
        return [d for d in self.store.list_drafts() if d[0] not in self._flying]

    def drafts_shown(self):
        """Is "Drafts" offered in the menus: post.drafts_place — and, with it off, while
        something is set aside there: it could be reached nowhere else."""
        return bool(self.cfg["post"].get("drafts_place", True)) or any(
            k.startswith("new:") for k, _d, _u in self.drafts())

    def send_begins(self, key):
        """A post with this draft starts on its way: the draft moves under a name of its
        own, so what is begun under key meanwhile is neither taken for it nor dropped with
        it; "from" — the key it had. (A program killed on the way finds it at the next
        start: drafts_home.) → what send_ends takes."""
        with _DRAFTS:
            data = self.store.get_draft(key) if key else None
            if not data:
                return key, None, None
            at = self._free_name()
            self._flying = self._flying | {at}
            # (one more editor's, free_draft: the answer it is, not the name it had)
            home = data.get("from") or self._homes.get(key)
            self.store.save_draft(at, dict(data, **{"from": home if _answers(home) else key}))
            self.store.delete_draft(key)
            if self.sync:
                self.sync.draft_moved(key, at)
        return key, at, data

    def send_ends(self, flight, err=None):
        """The post is out: its draft goes, here and on my other devices. err — it failed:
        the draft waits in Drafts under its own name, told as err.draft_key; only the
        editor that sent it, still open, takes it back (take_back): another may be open
        under the key, its words nowhere but on the screen yet."""
        key, at, data = flight
        if not key:
            return
        with _DRAFTS:
            if at:
                self._flying = self._flying - {at}
                if err is None:
                    self.store.delete_draft(at)
                    if self.sync:
                        self.sync.draft_done(at)
                    if _same_words(self.store.get_draft(key), data):
                        self.store.delete_draft(key)  # an autosave a moment late: the same
                elif isinstance(err, BaseException):
                    err.draft_key = at
            if self.sync:
                self.sync.record_draft(key)
                if at and err is not None:
                    self.sync.record_draft(at)

    def take_back(self, at, key=None, rival=False):
        """A failed post's draft (at: err.draft_key) back under its editor's key (None: the
        one it was sent from) — unless something else stands there, or rival: another
        editor is open under it; its own name is its key then. → the key it is under."""
        with _DRAFTS:
            data = self.store.get_draft(at)
            key = key or (data or {}).get("from") or "new"
            if data is None:
                return key
            there = self.store.get_draft(key)
            if rival or there and not _same_words(there, data):
                return at  # (its "from" stays: opened from Drafts, an answer is one still)
            if self.sync:
                self.sync.draft_moved(at, key)
            self.save_draft(key, _homeless(data), keep=True)
            self.delete_draft(at)
        return key

    def drafts_home(self):
        """At a start: a post being sent when the program was killed (or one that failed,
        its editor gone) has its draft where it was — an answer under its post — unless
        something else is there."""
        with _DRAFTS:
            for at, data, _u in self.store.list_drafts():
                key = data.get("from") if isinstance(data, dict) else None
                if key and at not in self._flying and not self.store.get_draft(key):
                    if self.sync:
                        self.sync.draft_moved(at, key)
                    self.save_draft(key, _homeless(data), keep=True)
                    self.delete_draft(at)  # (my other devices hear of both)

    def delete_draft(self, key):
        """A draft sent or emptied: gone here, and on my other devices (sync.drafts)."""
        with _DRAFTS:
            self.store.delete_draft(key)
        if self.sync:
            self.sync.record_draft(key)

    @staticmethod
    def shelvable(key):
        """Can the editor of this draft set it aside for a clean one ("New draft")? Only a
        new post's: a reply's, a quote's, a correction's draft belongs to its post."""
        return key == "new"

    def drafts_waiting(self, key="new"):
        """How many kept drafts wait besides the one of this editor (key): the editor's
        "Drafts (N)" says it and opens them — set aside with "New draft", they were
        nowhere to be found but the ≡ menu (18.11). 0 where Drafts isn't offered."""
        if not self.drafts_shown():
            return 0
        return len([k for k, data, _u in self.drafts()
                    if k != key and isinstance(data, dict) and
                    (str(data.get("text") or "").strip() or data.get("cw")
                     or data.get("media") or data.get("poll"))])

    def shelve_draft(self, key="new", data=None):
        """"New draft": the new post's draft set aside under a name of its own
        ("new:<time>", in Drafts), so the editor starts clean. data: what the editor
        holds now — kept whatever post.drafts_autosave says. → the new key, or None when
        there was nothing to keep: the editor isn't cleared then."""
        if not self.shelvable(key):
            return None
        with _DRAFTS:
            if data is not None:
                self.save_draft(key, data, keep=True)
            new = self.set_aside(key)
            if data is not None and new is None:  # nothing in it: no empty draft either
                self.delete_draft(key)
            return new

    def keep_aside(self, key, data):
        """The words of an editor that is gone, or whose place is taken → the key they are
        under. Told twice (the answer was lost: the page asks again), kept once: under
        their own key or in Drafts already, for the same readers, they stay there. A
        correction goes under its post's key while that is free: it opens as one."""
        def same(there):
            seen = {(d or {}).get("visibility") or "" for d in (there, data)} - {""}
            return _same_words(there, data) and len(seen) < 2
        with _DRAFTS:
            there = self.store.get_draft(key)
            at = key if same(there) else None
            if at is None and there is None and key.startswith("edit:"):
                self.save_draft(key, data, keep=True)
                return key
            for k, d, _at in () if at else self.drafts():
                if k.startswith("new:") and same(d) and \
                        (d.get("from") or "new") == (key if _answers(key) else "new"):
                    at, there = k, d
                    break
            if at is None:
                return self.set_aside(key, data)
            if data.get("visibility") and not there.get("visibility"):  # picked since
                self.save_draft(at, dict(there, visibility=data["visibility"]), keep=True)
            return at

    def set_aside(self, key="new", data=None):
        """Room for other words under this key (any: a reply's too): the draft there goes
        to Drafts as a new post's, "new:<time>" — nothing typed is written over. data:
        words not kept under a key yet (the input line's). → the new key, or None when
        there was nothing to keep."""
        with _DRAFTS:
            kept = data is None
            if kept:
                data = self.store.get_draft(key)
            if not data or not (str(data.get("text") or "").strip() or data.get("cw")
                                or data.get("media") or data.get("poll")):
                return None
            new = self._free_name()
            home = data.get("from") or key  # an answer is opened as one (draft_home)
            if kept and self.sync:  # (before the save: a round may come in between)
                self.sync.draft_moved(key, new)
            self.save_draft(new, dict(_homeless(data, "line"),
                                      **({"from": home} if _answers(home) else {})), keep=True)
            if kept:
                self.delete_draft(key)
        return new

    def free_draft(self, key="new"):
        """A name for the draft of one more editor under key, another open there; an
        answer's still opens under its post (draft_home)."""
        at = self._free_name()
        if _answers(key):
            self._homes = dict(self._homes, **{at: key})
        return at

    def _free_name(self):
        """A name for a draft set aside: "new:<time>", never one taken already."""
        at = int(time.time() * 1000)
        while self.store.get_draft(f"new:{at:x}"):  # two in one millisecond
            at += 1
        return f"new:{at:x}"

    def take_draft(self, kept, key="new"):
        """A draft set aside (kept) for the editor about to open under key; what stood
        there is set aside in its place. The interface's step, once no editor open writes
        under key. → key; None — no such draft any more."""
        with _DRAFTS:
            data = self.store.get_draft(kept) if kept else None
            if data is None:
                return None
            if kept != key:
                self.set_aside(key)
                if self.sync:
                    self.sync.draft_moved(kept, key)
                self.save_draft(key, _homeless(data, "line"), keep=True)
                self.delete_draft(kept)
        return key

    def scheduled_to_draft(self, sid):
        """post.scheduled_to_draft: a post waiting on the server back into a draft, all of
        it, and off the schedule — in that order. → a future of {"kept": the draft, "key":
        the editor it is for (take_draft), "text", "thread": the post it answers or quotes,
        or None}; {"media": n} — it has pictures, which can't come back from the server:
        nothing touched; None — no such post."""
        def job():
            st = next((s for s in self.api.scheduled() or ()
                       if str(s.get("id")) == str(sid)), None)
            if st is None:
                return None
            data, reply_to, quote, pictures = raw.scheduled(st)
            if pictures:
                return {"media": pictures}
            data["visibility"] = self._chosen(data["visibility"] or self.default_visibility())
            kept = self.set_aside(data=dict(data, media=[],
                                            **{"from": self.draft_key(reply_to, quote)}))
            try:
                self.api.cancel_scheduled(sid)
            except Exception as e:
                if getattr(e, "status", None) == 404:  # out already, or taken off elsewhere
                    from ..i18n import _
                    raise ValueError(_("scheduled_gone")) from None
                # the answer may be lost, not the request: the draft goes only when the post
                # is seen on the schedule still (it will go out: not a second one of it)
                if any(str(s.get("id")) == str(sid) for s in self.api.scheduled() or ()):
                    if kept:
                        self.delete_draft(kept)
                    raise
            self._burn_send_key(f"scheduled:{sid}")
            return {"kept": kept, "key": self.draft_key(reply_to, quote),
                    "text": data["text"], "thread": quote or reply_to}
        return self.submit(job)

    def draft_home(self, key):
        """Where a draft opens (Drafts → Open): "new", or an answer's or a quote's own key
        — one that failed to go waits under a name of its own, but answers its post."""
        if not key.startswith("new:"):
            return key
        home = str((self.store.get_draft(key) or {}).get("from") or "new")
        return home if _answers(home) else "new"

    def unshelve_draft(self, key):
        """A set-aside draft (Drafts → Open) back into its editor (draft_home), and what
        that held is set aside in its place."""
        home = self.draft_home(key)
        return key if home == key else self.take_draft(key, home)


def event_times(start, end=None):
    """What a person typed for an event's start and end → {"start", "end", "all_day",
    "tz"}: "2026-12-24" — a day's event (the dates as they are, the end inclusive);
    "2026-12-24 19:00" — a timed one (unix times, the reader's clock; "tz" its IANA name
    when the system says it). An end may be a time alone ("21:00": that day). ValueError
    (words for the person) when it isn't either, or ends before it starts."""
    from datetime import datetime

    from ..i18n import _

    def day(t):
        try:
            return datetime.strptime(t, "%Y-%m-%d").date()
        except ValueError:
            return None

    def moment(t, base=None):
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%d.%m.%Y %H:%M"):
            try:
                return datetime.strptime(t, fmt).astimezone()
            except ValueError:
                pass
        if base is not None:
            try:
                hm = datetime.strptime(t, "%H:%M")
                return base.replace(hour=hm.hour, minute=hm.minute)
            except ValueError:
                pass
        return None
    s, e = str(start or "").strip(), str(end or "").strip()
    d = day(s)
    if d is not None:
        de = day(e) if e else d
        if de is None or de < d:
            raise ValueError(_("event_bad_end"))
        return {"start": d.isoformat(), "end": de.isoformat(), "all_day": True, "tz": None}
    m = moment(s)
    if m is None:
        raise ValueError(_("event_bad_start"))
    me = moment(e, m) if e else None
    if e and (me is None or me < m):
        raise ValueError(_("event_bad_end"))
    return {"start": int(m.timestamp()), "end": int(me.timestamp()) if me else None,
            "all_day": False, "tz": _local_zone()}


def _local_zone():
    """The system's IANA time zone ("Asia/Tbilisi"), or None."""
    import os
    tz = os.environ.get("TZ", "").lstrip(":")
    if "/" in tz and not tz.startswith("/"):
        return tz
    try:
        path = os.path.realpath("/etc/localtime")
    except OSError:
        return None
    return path.split("zoneinfo/", 1)[1] if "zoneinfo/" in path else None

