"""Nostr's lanes that live somewhere, not with someone (stage N5): a relay's own feed, a
set of relays (NIP-51, kind 30002), a community (NIP-72) and a group (NIP-29). The core
knows such a lane from Friendica: a "channel" — the source ``channel:<name>``, served as
a list's timeline (``list_timeline("channel:<name>")``) — so they come with no screen of
their own:

* ``channel:relay:wss://…`` — what a relay carries, newest first;
* ``channel:relays:<d>`` — what the relays of my relay set ``d`` carry;
* ``channel:community:<34550:pubkey:d | naddr1…>`` — a community's posts its moderators
  approved (kind 4550; ``nostr.community_unapproved`` — the others too);
* ``channel:group:<wss://relay>'<id>`` — a group's messages and threads on its relay.

A mixin of NostrApi (api.py)."""

import logging
from typing import TYPE_CHECKING, Any

from ..mastodon.api import ApiError
from . import bech32, events

log = logging.getLogger(__name__)

RELAY_SET, COMMUNITY, APPROVAL = 30002, 34550, 4550
PREFIX = "channel:"


def community_address(text):
    """"34550:<pubkey>:<d>" from that or an naddr; None."""
    t = str(text or "").strip()
    if t.startswith(("naddr1", "nostr:naddr1")):
        try:
            ref = bech32.parse(t)
        except ValueError:
            return None
        if ref["type"] == "address" and ref["kind"] == COMMUNITY:
            return f"{COMMUNITY}:{ref['author']}:{ref['d']}"
        return None
    kind, _s, rest = t.partition(":")
    author, _s, d = rest.partition(":")
    return t if kind == str(COMMUNITY) and events._HEX.match(author) and d else None


class ChannelsMixin:
    """See the module's words."""

    if TYPE_CHECKING:  # NostrApi's own (api.py)
        def __getattr__(self, name: str) -> Any: ...

    def list_timeline(self, list_id, limit=40, max_id=None, min_id=None):
        name = str(list_id)
        if not name.startswith(PREFIX):
            return super().list_timeline(list_id, limit, max_id, min_id)  # type: ignore
        kind, _s, arg = name[len(PREFIX):].partition(":")
        page = (limit, max_id, min_id)
        if kind == "relay":
            relay = events.norm_relay(arg)
            if not relay:
                raise ApiError(404, "Nostr: not a relay's address")
            return self._window({"kinds": list(events.OWN)}, [relay], *page)
        if kind == "relays":
            return self._window({"kinds": list(events.OWN)}, self._relay_set(arg), *page)
        if kind == "community":
            return self._community(arg, *page)
        if kind == "group":
            return self._group(arg, *page)
        raise ApiError(404, f"Nostr: no such channel: {kind}")

    def _relay_set(self, d):
        """The relays of my relay set d (NIP-51, kind 30002: public and private)."""
        got = self._my_sets(RELAY_SET).get(str(d))
        if got is None:
            raise ApiError(404, "Nostr: no relay set of that name")
        ev, priv = got
        relays = [events.norm_relay(t[1]) for t in list(ev.get("tags") or ()) + (priv or [])
                  if len(t) > 1 and t[0] == "relay"]
        relays = [r for r in dict.fromkeys(relays) if r]
        if not relays:
            raise ApiError(404, "Nostr: that relay set has no relay")
        return relays

    def relay_sets(self):
        """[{id (its d), title, relays}] — my relay sets, for a lane of each."""
        out = []
        for d in sorted(self._my_sets(RELAY_SET)):
            ev = self._my_sets(RELAY_SET)[d][0]
            try:
                relays = self._relay_set(d)
            except ApiError:
                relays = []
            out.append({"id": d, "title": events.tag_value(ev, "title") or d,
                        "relays": relays})
        return out

    def _community(self, arg, limit, max_id, min_id):
        """A community's posts (NIP-72: kind 1111 or 1 naming its address), those its
        moderators approved (kind 4550) unless nostr.community_unapproved."""
        addr = community_address(arg)
        if addr is None:
            raise ApiError(404, "Nostr: not a community's address")
        _k, owner, d = addr.split(":", 2)
        relays = self._relays_for([owner])
        defs = self._ask([{"kinds": [COMMUNITY], "authors": [owner], "#d": [d],
                           "limit": 3}], relays)
        if not defs:
            raise ApiError(404, "Nostr: no such community on the relays asked")
        ev = max(defs, key=lambda e: e["created_at"])
        relays = list(dict.fromkeys(
            [r for r in (events.norm_relay(t[1]) for t in events.tags_of(ev, "relay")
                         if len(t) > 1) if r] + relays))
        mods = {owner} | {t[1] for t in events.tags_of(ev, "p")
                          if len(t) > 3 and t[3] == "moderator" and events._HEX.match(t[1])}
        flt = {"kinds": [events.NOTE, events.COMMENT], "#a": [addr]}
        keep = None
        if not self.cfg.get("community_unapproved", False):
            approvals = self._ask([{"kinds": [APPROVAL], "authors": sorted(mods),
                                    "#a": [addr], "limit": 1000}], relays)
            approved = {t[1] for a in approvals for t in events.tags_of(a, "e")
                        if len(t) > 1}
            approved |= {a_ev.get("id") for a in approvals
                         for a_ev in [_inner(a)] if a_ev}

            def keep(s):
                return s["id"] in approved or s["account"]["id"] in mods
        got = self._window(flt, relays, limit, max_id, min_id, keep)
        return got

    def _group(self, arg, limit, max_id, min_id):
        """A group's messages and threads (NIP-29: ``h`` its id) on its relay."""
        relay, _s, gid = str(arg).rpartition("'")
        relay = events.norm_relay(relay)
        if not relay or not gid:
            raise ApiError(404, "Nostr: a group is <wss://relay>'<id>")
        return self._window({"kinds": [events.GROUP_CHAT, events.GROUP_THREAD, events.NOTE,
                                       events.COMMENT], "#h": [gid]}, [relay],
                            limit, max_id, min_id)


def _inner(approval):
    """The post an approval carries in its content (NIP-72), as JSON; None."""
    import json
    try:
        ev = json.loads(approval.get("content") or "")
    except ValueError:
        return None
    return ev if isinstance(ev, dict) and isinstance(ev.get("id"), str) else None
