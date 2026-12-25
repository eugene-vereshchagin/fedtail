"""My lists on Nostr (stage N5, NIP-51), as the core knows them from Mastodon: mutes
(kind 10000: people, and words, hashtags and threads as one filter and muted threads),
bookmarks (10003; bookmark sets 30003 as Pleroma's folders), pinned notes (10001),
followed hashtags (interests, 10015) and follow sets (30000) as lists — each a replaceable
event of mine, its entries tags, public, or private: the same tags as JSON in its content,
encrypted to myself (NIP-44; NIP-04's old way read). Mastodon keeps all three to the
owner alone, so fedtail writes new entries privately (``nostr.private_lists``; false —
public tags, as most clients write them); reading takes both.

A mixin of NostrApi (api.py): it uses its _ask, _publish, signer, the relays."""

import functools
import json
import logging
import re
import time
from typing import TYPE_CHECKING, Any

from ..mastodon.api import ApiError
from . import events
from . import signer as signer_mod

log = logging.getLogger(__name__)

MUTES, BOOKMARKS, FOLLOW_SET = 10000, 10003, events.FOLLOW_SET
PINS, INTERESTS, BOOKMARK_SET = 10001, 10015, 30003
WORDS_FILTER = "nostr-mutes"  # the one filter my mute list's words and tags make
SETS_TTL = 300  # my lists asked again after so long


def in_turn(change):
    """A change of a replaceable event of mine (a list, the follow list): read, changed,
    published — one at a time. Two at once were built on the same version, and the second
    published took the first one's change back."""
    @functools.wraps(change)
    def alone(self, *a, **k):
        with self._turn():
            return change(self, *a, **k)
    return alone


class SetsMixin:
    """NIP-51's lists of mine: see the module's words."""

    if TYPE_CHECKING:  # NostrApi's own (api.py): the relays, the signer, the cache
        def __getattr__(self, name: str) -> Any: ...

    # ---- reading and writing one list ------------------------------------------------
    def _set_cache(self):
        cache = self.__dict__.get("_sets_cache")
        if cache is None:
            cache = self.__dict__["_sets_cache"] = {}
        return cache

    def _private(self, ev):
        """The private tags of a list of mine ([] none; None — there, but not read: no
        signer, or it can't)."""
        content = (ev or {}).get("content") or ""
        if not content:
            return []
        s = self.signer()
        if s is None:
            return None
        try:
            text = s.nip04_decrypt(self.me_key, content) if "?iv=" in content else \
                s.nip44_decrypt(self.me_key, content)
            tags = json.loads(text)
        except (signer_mod.SignerError, ValueError, TypeError, RecursionError) as e:
            log.info("nostr: a private list not read: %s", e)
            return None
        return [list(map(str, t)) for t in tags if isinstance(t, list) and t] \
            if isinstance(tags, list) else None

    def _my_sets(self, kind, fresh=False, strict=False):
        """{d: (the newest event, its private tags)} of my lists of this kind ("" the d
        of a plain replaceable one: mutes, bookmarks). strict — to be changed: asked
        afresh, every relay waited for, one at least answering in full (else 503), and a
        newer version seen here before (_keep_mine) wins over the relays' older one: a
        list rebuilt from a partial answer would drop what was in it, everywhere."""
        if not self.me_key:
            return {}
        cache = self._set_cache()
        got = cache.get(kind)
        if got is not None and not fresh and not strict and time.time() - got[0] < SETS_TTL:
            return got[1]
        extra = [{"kinds": [events.DELETION], "authors": [self.me_key], "#k": [str(kind)],
                  "limit": 200}] if kind >= 30000 else []  # a list deleted elsewhere
        if strict:
            evs = self._ask_mine(kind, extra)
        else:
            relays = list(dict.fromkeys(self._relays_for([self.me_key])
                                        + self._write_relays()))
            evs = self._ask([{"kinds": [kind], "authors": [self.me_key], "limit": 200},
                             *extra], relays)
        newest = {}
        for e in evs:
            d = events.tag_value(e, "d") or "" if kind >= 30000 else ""
            if e["kind"] == kind and e["pubkey"] == self.me_key and (d not in newest or
                                      e["created_at"] > newest[d]["created_at"]):
                newest[d] = e
        if strict:
            with self._lock:
                tombs = {k.split(":", 1)[1]: v["created_at"] for k, v in self._kept_all().items()
                         if k.startswith(f"{kind}:") and v.get("tomb")
                         and v.get("pubkey") == self.me_key}
                keys = [k for k in self._kept_all() if k.startswith(f"{kind}:")]
            for key in keys:
                d = key.split(":", 1)[1]
                kept = self._kept_mine(kind, d)
                if kept and (d not in newest
                             or kept["created_at"] > newest[d]["created_at"]):
                    newest[d] = kept
            for d, at in tombs.items():  # deleted here: a relay's older copy isn't it
                if d in newest and newest[d]["created_at"] <= at:
                    del newest[d]
        out = {d: (e, self._private(e)) for d, e in newest.items() if not self._gone(e)}
        cache[kind] = (time.time(), out)
        return out

    def _set_entries(self, kind, d="", strict=False):
        """(public tags without the d/title ones, private tags or None, the event);
        strict: to be changed (_my_sets)."""
        ev, priv = self._my_sets(kind, strict=strict).get(d, (None, []))
        public = [t for t in (ev or {}).get("tags") or () if t and t[0] not in ("d", "title")]
        return public, priv, ev

    def _write_set(self, kind, d, public, private, ev, head=()):
        """My list published anew: its public tags, its private ones encrypted to me."""
        s = self.signer()
        content = ""
        if private:
            if s is None:
                self._publish({})  # says how to write
            try:
                content = s.nip44_encrypt(self.me_key, json.dumps(private))
            except signer_mod.SignerError as e:
                raise ApiError(502, f"Nostr: {e}") from None
        tags = ([["d", d]] if kind >= 30000 else []) + list(head) + public
        signed = self._publish({"kind": kind, "content": content, "tags": tags},
                               after=(ev or {}).get("created_at", 0))
        got = self._set_cache().get(kind)
        if got is not None:
            got[1][d] = (signed, list(private))
        return signed

    def _entries_of(self, kind, d=""):
        """Every entry (tag) of my list: its public and private parts."""
        public, priv, _ev = self._set_entries(kind, d)
        return public + (priv or [])

    @in_turn
    def _toggle(self, kind, d, tag, on, head=None, shown=False):
        """One entry (a tag) into my list or out of it — out of both parts; in, to the
        private part (nostr.private_lists) or the public one (shown: always — pins are
        for others to see)."""
        public, priv, ev = self._set_entries(kind, d, strict=True)
        if priv is None:
            raise ApiError(503, "Nostr: your list's private part couldn't be read — "
                                "nothing changed, so nothing of it is lost")
        key = tag[:2]
        public = [t for t in public if t[:2] != key]
        priv = [t for t in priv if t[:2] != key]
        if on:
            (priv if self.cfg.get("private_lists", True) and not shown else public).append(tag)
        if head is None:
            title = events.tag_value(ev, "title") if ev else None
            head = [["title", title]] if title else []
        return self._write_set(kind, d, public, priv, ev, head)

    def _people_in(self, kind, d=""):
        public, priv, _ev = self._set_entries(kind, d)
        return list(dict.fromkeys(t[1] for t in public + (priv or [])
                                  if len(t) > 1 and t[0] == "p" and events._HEX.match(t[1])))

    # ---- mutes (10000) ---------------------------------------------------------------
    def _muted_on_relays(self):
        if not self.me_key:
            return set()
        try:
            return set(self._people_in(MUTES))
        except ApiError as e:
            log.info("nostr: my mute list: %s", e)
            return set()

    def _mute_published(self, pk, on):
        """A mute put in my list (NIP-51) as well: my other clients hide them too."""
        if not self.me_key or self.signer() is None:
            return
        try:
            self._toggle(MUTES, "", ["p", pk], on, head=[])
        except ApiError as e:  # kept here all the same
            log.warning("nostr: the mute list not published: %s", e)

    # ---- bookmarks (10003) -----------------------------------------------------------
    def _bookmark_refs(self, folder=None):
        """My bookmarks (or one folder's: a bookmark set), newest first:
        [("e", id) | ("a", address)]."""
        if folder and str(folder) not in self._my_sets(BOOKMARK_SET):
            raise ApiError(404, "Nostr: no such folder")
        public, priv, _ev = self._set_entries(BOOKMARK_SET, str(folder)) if folder else \
            self._set_entries(BOOKMARKS)
        out = [(t[0], t[1]) for t in public + (priv or [])
               if len(t) > 1 and t[0] in ("e", "a")]
        return list(dict.fromkeys(reversed(out)))

    def _bookmarked_ids(self):
        if not self.me_key or self.signer() is None:
            return set()
        try:
            return {r for k, r in self._bookmark_refs() if k == "e"}
        except ApiError:
            return set()

    def bookmark(self, sid, on=True, folder=None):
        """A post into my bookmarks (NIP-51, kind 10003) or out → the post; folder: into
        that bookmark set (30003) too — out of every folder when it goes."""
        ev = self._target(sid)
        addr = events.address(ev)
        tag = ["a", addr, self._hint(ev)] if addr else ["e", ev["id"], self._hint(ev)]
        self._toggle(BOOKMARKS, "", tag, on, head=[])
        if addr:  # an older way: by its id too
            self._toggle(BOOKMARKS, "", ["e", ev["id"]], False, head=[])
        folders = self._my_sets(BOOKMARK_SET)
        if folder and on:
            if str(folder) not in folders:
                raise ApiError(404, "Nostr: no such folder")
            title = events.tag_value(folders[str(folder)][0], "title")
            self._toggle(BOOKMARK_SET, str(folder), tag, True,
                         head=[["title", title]] if title else [])
        elif not on:
            for d, (fev, _p) in list(folders.items()):
                if tag[:2] in [t[:2] for t in self._entries_of(BOOKMARK_SET, d)]:
                    title = events.tag_value(fev, "title")
                    self._toggle(BOOKMARK_SET, d, tag, False,
                                 head=[["title", title]] if title else [])
        st = self.status(ev["id"])
        out = dict(st, bookmarked=bool(on))
        if folder and on:
            pl = out.get("pleroma")
            out["pleroma"] = dict(pl if isinstance(pl, dict) else {},
                                  bookmark_folder=str(folder))
        return out

    def bookmarks(self, limit=40, max_id=None, min_id=None, folder=None):
        """My bookmarked posts (a folder's: a bookmark set's), the last bookmarked first;
        max_id: the page after it."""
        refs = self._bookmark_refs(folder)
        if max_id:
            at = next((i for i, (_k, r) in enumerate(refs) if r == str(max_id)), None)
            refs = refs[at + 1:] if at is not None else []
        if min_id:
            return []
        refs = refs[:limit]
        found = self._events_by_id([r for k, r in refs if k == "e"])
        evs = []
        for k, r in refs:
            if k == "e" and r in found:
                evs.append(found[r])
            elif k == "a":
                kind, _s, rest = r.partition(":")
                author, _s, d = rest.partition(":")
                got = self._addressed(int(kind), author, d) if \
                    events.number(kind, 65535) is not None and \
                    events._HEX.match(author) else None
                if got is not None:
                    evs.append(got)
        inside = {"pleroma": {"bookmark_folder": str(folder)}} if folder else {}
        sts = {s["id"]: dict(s, bookmarked=True, **inside) for s in self._statuses(evs)}
        order = [e["id"] for e in evs]
        return [sts[i] for i in order if i in sts]

    # ---- follow sets (30000) as lists ------------------------------------------------
    def lists(self):
        """My follow sets (NIP-51) as Mastodon's lists: [{id (its d), title}]."""
        out = []
        for d, (ev, _p) in sorted(self._my_sets(FOLLOW_SET).items(),
                                  key=lambda kv: kv[1][0]["created_at"]):
            title = events.tag_value(ev, "title") or events.tag_value(ev, "name") or d
            out.append({"id": d, "title": title, "replies_policy": "list",
                        "exclusive": False})
        return out

    def _list_or_404(self, list_id):
        d = str(list_id)
        if d not in self._my_sets(FOLLOW_SET):
            raise ApiError(404, "Nostr: no such list")
        return d

    def list_accounts(self, list_id):
        keys = self._people_in(FOLLOW_SET, self._list_or_404(list_id))
        profiles = self._profiles_of(keys) if keys else {}
        return [events.account(p, profiles.get(p) or {}) for p in keys]

    def create_list(self, title, exclusive=False, replies_policy=None):
        title = str(title or "").strip() or "list"
        now = int(time.time())
        slug = re.sub(r"[^\w]+", "-", title.lower()).strip("-")[:40]
        d = f"{slug}-{now:x}" if slug else f"{now:x}"
        self._write_set(FOLLOW_SET, d, [], [], None, [["title", title]])
        return {"id": d, "title": title, "replies_policy": "list", "exclusive": False}

    @in_turn
    def update_list(self, list_id, title, exclusive=False, replies_policy=None):
        d = self._list_or_404(list_id)
        public, priv, ev = self._set_entries(FOLLOW_SET, d, strict=True)
        if priv is None:
            raise ApiError(503, "Nostr: the list's private part couldn't be read")
        title = str(title or "").strip() or d
        self._write_set(FOLLOW_SET, d, public, priv, ev, [["title", title]])
        return {"id": d, "title": title, "replies_policy": "list", "exclusive": False}

    @in_turn
    def delete_list(self, list_id):
        d = self._list_or_404(list_id)
        ev = self._my_sets(FOLLOW_SET)[d][0]
        addr = f"{FOLLOW_SET}:{self.me_key}:{d}"
        sent = self._publish({"kind": events.DELETION, "content": "", "tags": [
            ["e", ev["id"]], ["a", addr], ["k", str(FOLLOW_SET)]]},
            after=ev["created_at"])  # newer than its last version, whenever that was
        with self._lock:
            self._deleted_at[addr] = sent["created_at"]
        self._my_sets(FOLLOW_SET).pop(d, None)
        return {}

    def list_add(self, list_id, acc_id):
        pk = self._pubkey(acc_id)
        if not pk:
            raise ApiError(404, "Nostr: not a public key")
        self._toggle(FOLLOW_SET, self._list_or_404(list_id), ["p", pk], True)
        return {}

    def list_remove(self, list_id, acc_id):
        pk = self._pubkey(acc_id)
        if not pk:
            raise ApiError(404, "Nostr: not a public key")
        self._toggle(FOLLOW_SET, self._list_or_404(list_id), ["p", pk], False)
        return {}

    def list_timeline(self, list_id, limit=40, max_id=None, min_id=None):
        """The posts of the people in a list (their own relays asked: outbox)."""
        keys = self._people_in(FOLLOW_SET, self._list_or_404(list_id))
        if not keys:
            return []
        return self._window({"kinds": list(events.POSTS), "authors": keys[:1000]},
                            self._relays_for(keys), limit, max_id, min_id,
                            deletions_of=keys[:1000])

    # ---- pinned notes (10001): public, shown on my profile -----------------------------
    def pinned(self, acc_id):
        """Someone's pinned notes (NIP-51 kind 10001), in their order."""
        pk = self._pubkey(acc_id)
        if not pk:
            return []
        if pk == self.me_key:
            ids = [t[1] for t in self._entries_of(PINS) if len(t) > 1 and t[0] == "e"]
        else:
            got = self._ask([{"kinds": [PINS], "authors": [pk], "limit": 2}],
                            self._relays_for([pk]))
            newest = max(got, key=lambda e: e["created_at"]) if got else None
            ids = [t[1] for t in (newest or {}).get("tags") or ()
                   if len(t) > 1 and t[0] == "e" and events._HEX.match(t[1])]
        found = self._events_by_id(ids[:50])
        sts = {s["id"]: dict(s, pinned=True) for s in
               self._statuses([found[i] for i in ids if i in found])}
        return [sts[i] for i in ids if i in sts]

    def pin(self, sid, on=True):
        """A note of mine pinned to my profile (kind 10001, public) or unpinned."""
        ev = self._target(sid)
        if ev["pubkey"] != self.me_key:
            raise ApiError(422, "Nostr: only your own notes are pinned")
        self._toggle(PINS, "", ["e", ev["id"], self._hint(ev)], on, head=[], shown=True)
        return dict(self.status(ev["id"]), pinned=bool(on))

    # ---- followed hashtags (interests, 10015) ----------------------------------------
    def _interests(self):
        if not self.me_key:
            return []
        try:
            return list(dict.fromkeys(t[1].lower() for t in self._entries_of(INTERESTS)
                                      if len(t) > 1 and t[0] == "t" and t[1]))
        except ApiError:
            return []

    def followed_tags(self):
        return [{"name": t, "url": "nostr:t/" + t, "following": True, "history": []}
                for t in self._interests()]

    def follow_tag(self, name, on=True):
        """A hashtag followed (NIP-51 interests, kind 10015): its notes come into Home."""
        t = str(name or "").lstrip("#").strip().lower()
        if not t:
            raise ApiError(422, "Nostr: which hashtag?")
        self._toggle(INTERESTS, "", ["t", t], on, head=[])
        return {"name": t, "url": "nostr:t/" + t, "following": bool(on), "history": []}

    # ---- my mute list's words, hashtags, threads: one filter, muted threads ------------
    def _mute_words(self):
        """(words, hashtags, thread roots) of my mute list (NIP-51 kind 10000)."""
        if not self.me_key or self.signer() is None and not self._my_sets(MUTES):
            return [], [], set()
        try:
            tags = self._entries_of(MUTES)
        except ApiError:
            return [], [], set()
        words = list(dict.fromkeys(t[1] for t in tags if len(t) > 1 and t[0] == "word"
                                   and t[1].strip()))
        hashtags = list(dict.fromkeys(t[1].lower() for t in tags
                                      if len(t) > 1 and t[0] == "t" and t[1]))
        threads = {t[1] for t in tags if len(t) > 1 and t[0] == "e"}
        return words, hashtags, threads

    def _words_filter(self, words=None, hashtags=None):
        if words is None:
            words, hashtags, _t = self._mute_words()
        if not words and not hashtags:
            return None
        return {"id": WORDS_FILTER, "title": "Nostr", "filter_action": "hide",
                "context": ["home", "public", "thread", "notifications", "account"],
                "expires_at": None, "statuses": [],
                "keywords": [{"id": w, "keyword": w, "whole_word": True} for w in words] +
                            [{"id": "#" + t, "keyword": "#" + t, "whole_word": True}
                             for t in hashtags or ()]}

    def filters(self):
        """My mute list's words and hashtags as one filter that hides (Mastodon's v2)."""
        f = self._words_filter()
        return [f] if f else []

    def create_filter(self, title, keywords, action="hide", contexts=(), expires_in=None):
        """Words (and #hashtags) into my mute list: on Nostr a filter hides, for good,
        everywhere — the one filter there is; asked for anything else, refused."""
        _hide_only(action, contexts, expires_in)
        for w in keywords or ():
            w = str(w).strip()
            if w:
                self._toggle(MUTES, "", ["t", w[1:].lower()] if w.startswith("#")
                             else ["word", w.lower()], True, head=[])
        return self._words_filter() or {"id": WORDS_FILTER, "keywords": []}

    def update_filter(self, filter_id, title=None, action=None, contexts=None,
                      expires_in=None, add=(), remove=()):
        if str(filter_id) != WORDS_FILTER:
            raise ApiError(404, "Nostr: no such filter")
        _hide_only(action, contexts, expires_in)
        for kid in remove or ():
            k = str(kid)
            self._toggle(MUTES, "", ["t", k[1:]] if k.startswith("#") else ["word", k],
                         False, head=[])
        return self.create_filter(title, add, "hide")

    def delete_filter(self, filter_id):
        if str(filter_id) != WORDS_FILTER:
            raise ApiError(404, "Nostr: no such filter")
        words, hashtags, _t = self._mute_words()
        return self.update_filter(WORDS_FILTER, remove=words + ["#" + t for t in hashtags])

    def mute_conversation(self, sid, on=True):
        """A thread muted in my mute list too (its root's e tag): my other clients
        quiet it as well."""
        ev = self._target(sid)
        root = events.thread_refs(ev)[0] or ev["id"]
        self._toggle(MUTES, "", ["e", root], on, head=[])
        return dict(self.status(ev["id"]), muted=bool(on))

    def _filtered(self, statuses):
        """Statuses matching my mute list's words or hashtags marked as filtered (the
        core hides them as a server's "hide" filter)."""
        words, hashtags, _t = self._mute_words()
        f = self._words_filter(words, hashtags)
        if f is None:
            return
        pats = [(w, re.compile(r"(?<!\w)" + re.escape(w) + r"(?!\w)", re.I)) for w in words]
        for st in statuses:
            t = st.get("reblog") or st
            from ...model.text import html_to_text
            text = html_to_text(t.get("content") or "") + " " + (t.get("spoiler_text") or "")
            hit = [w for w, p in pats if p.search(text)] + \
                ["#" + x["name"].lower() for x in t.get("tags") or ()
                 if x["name"].lower() in hashtags]
            if hit:
                t["filtered"] = [{"filter": f, "keyword_matches": hit}]

    # ---- bookmark sets (30003) as Pleroma's bookmark folders -------------------------
    def bookmark_folders(self):
        return [{"id": d, "name": events.tag_value(ev, "title") or d, "emoji": None}
                for d, (ev, _p) in sorted(self._my_sets(BOOKMARK_SET).items(),
                                          key=lambda kv: kv[1][0]["created_at"])]

    def create_bookmark_folder(self, name, emoji=""):
        name = str(name or "").strip() or "bookmarks"
        now = int(time.time())
        slug = re.sub(r"[^\w]+", "-", name.lower()).strip("-")[:40]
        d = f"{slug}-{now:x}" if slug else f"{now:x}"
        self._write_set(BOOKMARK_SET, d, [], [], None, [["title", name]])
        return {"id": d, "name": name, "emoji": None}

    @in_turn
    def delete_bookmark_folder(self, fid):
        d = str(fid)
        got = self._my_sets(BOOKMARK_SET).get(d)
        if got is None:
            raise ApiError(404, "Nostr: no such folder")
        addr = f"{BOOKMARK_SET}:{self.me_key}:{d}"
        sent = self._publish({"kind": events.DELETION, "content": "", "tags": [
            ["e", got[0]["id"]], ["a", addr], ["k", str(BOOKMARK_SET)]]},
            after=got[0]["created_at"])
        with self._lock:
            self._deleted_at[addr] = sent["created_at"]
        self._my_sets(BOOKMARK_SET).pop(d, None)
        return {}


ALL_CONTEXTS = {"home", "notifications", "public", "thread", "account"}


def _hide_only(action, contexts, expires_in):
    """Nostr's mute list hides, everywhere, for good: a warning, some places only or an
    end are refused, not dropped without a word."""
    if action not in (None, "", "hide"):
        raise ApiError(422, "Nostr: a filter there only hides — choose Hide")
    if contexts and not ALL_CONTEXTS <= set(contexts):
        raise ApiError(422, "Nostr: a filter there works everywhere — choose every place")
    if expires_in:
        raise ApiError(422, "Nostr: a filter there is for good — no end")

