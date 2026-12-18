"""My lists on Nostr (stage N5, NIP-51), as the core knows them from Mastodon: mutes
(kind 10000), bookmarks (10003) and follow sets (30000) as lists — each a replaceable
event of mine, its entries tags, public, or private: the same tags as JSON in its content,
encrypted to myself (NIP-44; NIP-04's old way read). Mastodon keeps all three to the
owner alone, so fedtail writes new entries privately (``nostr.private_lists``; false —
public tags, as most clients write them); reading takes both.

A mixin of NostrApi (api.py): it uses its _ask, _publish, signer, the relays."""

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
SETS_TTL = 300  # my lists asked again after so long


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
        except (signer_mod.SignerError, ValueError, TypeError) as e:
            log.info("nostr: a private list not read: %s", e)
            return None
        return [list(map(str, t)) for t in tags if isinstance(t, list) and t] \
            if isinstance(tags, list) else None

    def _my_sets(self, kind, fresh=False):
        """{d: (the newest event, its private tags)} of my lists of this kind ("" the d
        of a plain replaceable one: mutes, bookmarks)."""
        if not self.me_key:
            return {}
        cache = self._set_cache()
        got = cache.get(kind)
        if got is not None and not fresh and time.time() - got[0] < SETS_TTL:
            return got[1]
        relays = list(dict.fromkeys(self._relays_for([self.me_key]) + self._write_relays()))
        flt = [{"kinds": [kind], "authors": [self.me_key], "limit": 200}]
        if kind >= 30000:  # a list deleted elsewhere: its deletion (by address) read too
            flt.append({"kinds": [events.DELETION], "authors": [self.me_key],
                        "#k": [str(kind)], "limit": 200})
        evs = self._ask(flt, relays)
        newest = {}
        for e in evs:
            d = events.tag_value(e, "d") or "" if kind >= 30000 else ""
            if e["kind"] == kind and (d not in newest or
                                      e["created_at"] > newest[d]["created_at"]):
                newest[d] = e
        out = {d: (e, self._private(e)) for d, e in newest.items() if not self._gone(e)}
        cache[kind] = (time.time(), out)
        return out

    def _set_entries(self, kind, d=""):
        """(public tags without the d/title ones, private tags or None, the event)."""
        ev, priv = self._my_sets(kind).get(d, (None, []))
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

    def _toggle(self, kind, d, tag, on, head=None):
        """One entry (a tag) into my list or out of it — out of both parts; in, to the
        private part (nostr.private_lists) or the public one."""
        public, priv, ev = self._set_entries(kind, d)
        if priv is None:
            raise ApiError(503, "Nostr: your list's private part couldn't be read — "
                                "nothing changed, so nothing of it is lost")
        key = tag[:2]
        public = [t for t in public if t[:2] != key]
        priv = [t for t in priv if t[:2] != key]
        if on:
            (priv if self.cfg.get("private_lists", True) else public).append(tag)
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
    def _bookmark_refs(self):
        """My bookmarks, newest first: [("e", id) | ("a", address)]."""
        public, priv, _ev = self._set_entries(BOOKMARKS)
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
        """A post into my bookmarks (NIP-51, kind 10003) or out → the post."""
        ev = self._target(sid)
        addr = events.address(ev)
        tag = ["a", addr, self._hint(ev)] if addr else ["e", ev["id"], self._hint(ev)]
        self._toggle(BOOKMARKS, "", tag, on, head=[])
        if addr:  # an older way: by its id too
            self._toggle(BOOKMARKS, "", ["e", ev["id"]], False, head=[])
        st = self.status(ev["id"])
        return dict(st, bookmarked=bool(on))

    def bookmarks(self, limit=40, max_id=None, min_id=None, folder=None):
        """My bookmarked posts, the last bookmarked first; max_id: the page after it."""
        refs = self._bookmark_refs()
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
                got = self._addressed(int(kind), author, d) if kind.isdigit() and \
                    events._HEX.match(author) else None
                if got is not None:
                    evs.append(got)
        sts = {s["id"]: dict(s, bookmarked=True) for s in self._statuses(evs)}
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

    def update_list(self, list_id, title, exclusive=False, replies_policy=None):
        d = self._list_or_404(list_id)
        public, priv, ev = self._set_entries(FOLLOW_SET, d)
        if priv is None:
            raise ApiError(503, "Nostr: the list's private part couldn't be read")
        title = str(title or "").strip() or d
        self._write_set(FOLLOW_SET, d, public, priv, ev, [["title", title]])
        return {"id": d, "title": title, "replies_policy": "list", "exclusive": False}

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
