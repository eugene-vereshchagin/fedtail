"""Nostr's lanes that live somewhere, not with someone (stage N5): a relay's own feed, a
set of relays (NIP-51, kind 30002), a community (NIP-72) and a group (NIP-29). The core
knows such a lane from Friendica: a "channel" — the source ``channel:<name>``, served as
a list's timeline (``list_timeline("channel:<name>")``) — so they come with no screen of
their own:

* ``channel:relay:wss://…`` — what a relay carries, newest first;
* ``channel:relays:<d>`` — what the relays of my relay set ``d`` carry;
* ``channel:community:<34550:pubkey:d | naddr1…>`` — a community's posts its moderators
  approved (kind 4550; ``nostr.community_unapproved`` — the others too);
* ``channel:group:<wss://relay>'<id>`` — a group's messages and threads on its relay;
* ``channel:chat:<id>`` — a public chat's messages (NIP-28, kind 42 under its kind 40).

The places I belong to — my communities (NIP-51 kind 10004), groups (10009) and public
chats (10005) — come as lists too (their id the channel's name, the title marked 🏘 👥 💬),
so each has its lane, and as circles: the editor's "who sees it" posts into one
(post_status's circle). Joining: a list made with a place's address for its title
(create_list); leaving: the list deleted. Replies keep their place: a comment (NIP-22,
kind 1111) under anything but a note, a group's tag (``h``) and relay, a chat's root.

A mixin of NostrApi (api.py)."""

import json
import logging
import re
from typing import TYPE_CHECKING, Any

from ..mastodon.api import ApiError
from . import bech32, events

log = logging.getLogger(__name__)

RELAY_SET, COMMUNITY, APPROVAL = 30002, 34550, 4550
COMMUNITIES, CHATS, GROUPS = 10004, 10005, 10009  # NIP-51: the places I belong to
GROUP_META = 39000  # NIP-29: a group's name, by its relay
PREFIX = "channel:"
MARK = {"community": "🏘 ", "group": "👥 ", "chat": "💬 "}


def group_ref(text):
    """(relay, id) of "wss://host'id", "host'id" (NIP-29's own way of naming a group);
    None."""
    relay, _s, gid = str(text or "").strip().rpartition("'")
    if not relay or not gid or not re.match(r"^[a-zA-Z0-9_-]{1,128}$", gid):
        return None
    if not relay.startswith(("wss://", "ws://")):
        relay = "wss://" + relay
    relay = events.norm_relay(relay)
    return (relay, gid) if relay else None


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
        if kind == "chat":
            return self._chat(arg, *page)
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
        flt = [{"kinds": [events.NOTE, events.COMMENT], "#a": [addr]},
               {"kinds": [events.COMMENT], "#A": [addr]}]  # NIP-22's scope too
        keep = None
        if not self.cfg.get("community_unapproved", False):
            approvals = self._ask([{"kinds": [APPROVAL], "authors": sorted(mods),
                                    "#a": [addr], "limit": 1000}], relays)
            approved = {t[1] for a in approvals for t in events.tags_of(a, "e")
                        if len(t) > 1}
            approved |= {a_ev.get("id") for a in approvals
                         for a_ev in [_inner(a)] if a_ev}

            def keep(s):  # mine too: not lost from sight while it waits for approval
                return s["id"] in approved or s["account"]["id"] in mods | {self.me_key}
        got = self._window(flt, relays, limit, max_id, min_id, keep)
        return got

    def _group(self, arg, limit, max_id, min_id):
        """A group's messages and threads (NIP-29: ``h`` its id) on its relay."""
        ref = group_ref(arg)
        if ref is None:
            raise ApiError(404, "Nostr: a group is <wss://relay>'<id>")
        relay, gid = ref
        return self._window({"kinds": [events.GROUP_CHAT, events.GROUP_THREAD, events.NOTE,
                                       events.COMMENT], "#h": [gid]}, [relay],
                            limit, max_id, min_id)

    def _chat_of(self, cid):
        """A public chat's kind 40 (NIP-28) with its relay hint; ApiError 404."""
        cid = str(cid or "").strip()
        if cid.startswith(("note1", "nevent1", "nostr:")):
            try:
                ref = bech32.parse(cid)
            except ValueError:
                ref = {}
            cid = ref.get("id") or ""
        ev = self._event(cid) if events._HEX.match(cid) else None
        if ev is None or ev["kind"] != events.CHAT_CREATE:
            raise ApiError(404, "Nostr: no such public chat")
        return ev

    def _chat_relays(self, ev):
        return list(dict.fromkeys(
            [r for r in (ev.get("_relay"), *self._relays_for([ev["pubkey"]])) if r]))

    def _chat(self, cid, limit, max_id, min_id):
        """A public chat's messages (NIP-28: kind 42 with its kind 40 the root)."""
        ev = self._chat_of(cid)
        return self._window({"kinds": [events.CHAT_MSG], "#e": [ev["id"]]},
                            self._chat_relays(ev), limit, max_id, min_id)

    # ---- the places I belong to: lists to read, circles to post into ---------------
    def _place_cache(self):
        cache = self.__dict__.get("_places_cache")
        if cache is None:
            cache = self.__dict__["_places_cache"] = {}
        return cache

    def _places(self):
        """[{id (the channel's name), title, kind, arg}] — my communities, groups, chats."""
        if not self.me_key:
            return []
        out = []
        tags = self._entries_of(COMMUNITIES)
        addrs = [a for a in dict.fromkeys(community_address(t[1]) for t in tags
                                          if len(t) > 1 and t[0] == "a") if a]
        names = self._names_of_communities(addrs)
        out += [{"kind": "community", "arg": a, "title": names.get(a) or a.split(":", 2)[2]}
                for a in addrs]
        for t in self._entries_of(GROUPS):
            if len(t) > 2 and t[0] == "group":
                ref = group_ref(f"{t[2]}'{t[1]}")
                if ref:
                    out.append({"kind": "group", "arg": f"{ref[0]}'{ref[1]}",
                                "title": (t[3] if len(t) > 3 and t[3] else ref[1])})
        cids = [t[1] for t in self._entries_of(CHATS)
                if len(t) > 1 and t[0] == "e" and events._HEX.match(t[1])]
        chat_names = self._names_of_chats(cids)
        out += [{"kind": "chat", "arg": c, "title": chat_names.get(c) or c[:12] + "…"}
                for c in dict.fromkeys(cids)]
        for p in out:
            p["id"] = f"{PREFIX}{p['kind']}:{p['arg']}"
            p["title"] = MARK[p["kind"]] + str(p["title"])[:100]
        return out

    def _entries_of(self, kind):
        public, priv, _ev = self._set_entries(kind)
        return public + (priv or [])

    def _names_of_communities(self, addrs):
        if not addrs:
            return {}
        owners = sorted({a.split(":")[1] for a in addrs})
        got = self._ask([{"kinds": [COMMUNITY], "authors": owners,
                          "#d": sorted({a.split(":", 2)[2] for a in addrs}), "limit": 200}],
                        self._relays_for(owners))
        out = {}
        for ev in sorted(got, key=lambda e: e["created_at"]):
            out[events.address(ev) or f"{COMMUNITY}:{ev['pubkey']}:"
                f"{events.tag_value(ev, 'd')}"] = events.tag_value(ev, "name") or None
        return out

    def _names_of_chats(self, cids):
        if not cids:
            return {}
        got = self._ask([{"ids": list(cids), "kinds": [events.CHAT_CREATE]},
                         {"kinds": [events.CHAT_META], "#e": list(cids), "limit": 200}])
        made = {e["id"]: e for e in got if e["kind"] == events.CHAT_CREATE}
        out = {}
        for ev in sorted(got, key=lambda e: e["created_at"]):
            cid = ev["id"] if ev["kind"] == events.CHAT_CREATE else events.tag_value(ev, "e")
            if cid not in made or ev["pubkey"] != made[cid]["pubkey"]:
                continue  # a chat is renamed by its maker only
            try:
                name = (json.loads(ev.get("content") or "") or {}).get("name")
            except (ValueError, AttributeError):
                name = None
            if name:
                out[cid] = str(name)
        return out

    def lists(self):
        """My follow sets, then the places I belong to (each a lane)."""
        return super().lists() + [  # type: ignore[misc]
            {"id": p["id"], "title": p["title"], "replies_policy": "list", "exclusive": False}
            for p in self._places()]

    def circles(self):
        """The places I can post into, as the editor's circles: [{id, title}]."""
        return [{"id": p["id"], "title": p["title"]} for p in self._places()]

    def list_accounts(self, list_id):
        if str(list_id).startswith(PREFIX):
            return []  # a place has no members' list of mine
        return super().list_accounts(list_id)  # type: ignore[misc]

    def update_list(self, list_id, title, exclusive=False, replies_policy=None):
        if str(list_id).startswith(PREFIX):
            raise ApiError(422, "Nostr: a community, group or chat is named by its owner")
        return super().update_list(list_id, title, exclusive, replies_policy)  # type: ignore

    def create_list(self, title, exclusive=False, replies_policy=None):
        """A list made — or, its title a place's address (a community's naddr or
        34550:…, a group's host'id, a public chat's nevent), that place joined."""
        place = self._place_named(title)
        if place is None:
            return super().create_list(title, exclusive, replies_policy)  # type: ignore
        kind, arg = place
        if kind == "community":
            self._toggle(COMMUNITIES, "", ["a", arg], True, head=[])
        elif kind == "group":
            relay, gid = arg.rsplit("'", 1)
            self._toggle(GROUPS, "", ["group", gid, relay], True, head=[])
        else:
            self._toggle(CHATS, "", ["e", arg, (self._chat_of(arg).get("_relay") or "")],
                         True, head=[])
        got = next((p for p in self._places() if p["kind"] == kind and p["arg"] == arg),
                   {"id": f"{PREFIX}{kind}:{arg}", "title": MARK[kind] + arg})
        return {"id": got["id"], "title": got["title"], "replies_policy": "list",
                "exclusive": False}

    def _place_named(self, text):
        """("community" | "group" | "chat", its arg) for a place's address; None."""
        t = str(text or "").strip()
        if t.startswith(PREFIX):
            kind, _s, arg = t[len(PREFIX):].partition(":")
            t = arg if kind in MARK else t
        addr = community_address(t)
        if addr:
            return "community", addr
        ref = group_ref(t)
        if ref and not t.startswith(("naddr1", "nevent1", "note1")):
            return "group", f"{ref[0]}'{ref[1]}"
        if re.match(r"^(nostr:)?(nevent1|note1)", t) or events._HEX.match(t):
            try:
                return "chat", self._chat_of(t)["id"]
            except ApiError:
                return None
        return None

    def delete_list(self, list_id):
        """A list deleted — a place's: left (out of my communities / groups / chats)."""
        name = str(list_id)
        if not name.startswith(PREFIX):
            return super().delete_list(list_id)  # type: ignore[misc]
        kind, _s, arg = name[len(PREFIX):].partition(":")
        if kind == "community":
            self._toggle(COMMUNITIES, "", ["a", arg], False, head=[])
        elif kind == "group":
            relay, gid = arg.rsplit("'", 1)
            public, priv, ev = self._set_entries(GROUPS)
            keep = [t for t in public if not (t[:2] == ["group", gid])]
            keep_priv = [t for t in priv or [] if not (t[:2] == ["group", gid])]
            if priv is None:
                raise ApiError(503, "Nostr: your groups' private part couldn't be read")
            self._write_set(GROUPS, "", keep, keep_priv, ev)
        elif kind == "chat":
            self._toggle(CHATS, "", ["e", arg], False, head=[])
        else:
            raise ApiError(404, "Nostr: not a place of mine")
        return {}

    # ---- posting into a place, and answers that keep theirs ---------------------------
    def _place_post(self, circle, text, tags, title):
        """(kind, tags, relays — None: my own and the people's) for a post into a place."""
        kind, _s, arg = str(circle).removeprefix(PREFIX).partition(":")
        if kind == "community":
            addr = community_address(arg)
            if addr is None:
                raise ApiError(404, "Nostr: not a community's address")
            owner = addr.split(":")[1]
            relays = self._community_relays(addr)
            hint = relays[0] if relays else ""
            return events.COMMENT, tags + [
                ["A", addr, hint], ["a", addr, hint], ["K", str(COMMUNITY)],
                ["k", str(COMMUNITY)], ["P", owner, hint], ["p", owner, hint]], relays
        if kind == "group":
            ref = group_ref(arg)
            if ref is None:
                raise ApiError(404, "Nostr: a group is <wss://relay>'<id>")
            head = [["h", ref[1]]] + ([["title", title]] if title else [])
            return (events.GROUP_THREAD if title else events.GROUP_CHAT), head + tags, \
                [ref[0]]
        if kind == "chat":
            ev = self._chat_of(arg)
            relays = self._chat_relays(ev)
            return events.CHAT_MSG, [["e", ev["id"], relays[0] if relays else "",
                                      "root"]] + tags, relays
        raise ApiError(404, "Nostr: not a place to post into")

    def _community_relays(self, addr):
        owner, d = addr.split(":")[1], addr.split(":", 2)[2]
        relays = self._relays_for([owner])
        defs = self._ask([{"kinds": [COMMUNITY], "authors": [owner], "#d": [d],
                           "limit": 3}], relays)
        if defs:
            ev = max(defs, key=lambda e: e["created_at"])
            relays = [r for r in (events.norm_relay(t[1]) for t in events.tags_of(ev, "relay")
                                  if len(t) > 1) if r] + relays
        return list(dict.fromkeys(relays))

    def _answer_tags(self, parent):
        """(kind, tags, relays or None) of an answer to `parent`: a note's NIP-10 (kind 1);
        a chat's (NIP-28, kind 42); a group's message quoted (kind 9, its h and relay);
        anything else a comment (NIP-22, kind 1111: the thread's root in capitals, what it
        answers in small letters) — in a group, with its h and only on its relay."""
        hint = self._hint(parent)
        pk = parent["pubkey"]
        group = events.tag_value(parent, "h")
        group_relays = [parent["_relay"]] if group and parent.get("_relay") else None
        if parent["kind"] == events.NOTE and not group:
            return None  # api.post_status's own NIP-10 way
        if parent["kind"] == events.CHAT_MSG:
            root = next((t for t in events.tags_of(parent, "e")
                         if len(t) > 3 and t[3] == "root"), None)
            if root is None:
                raise ApiError(422, "Nostr: that chat message names no chat")
            return events.CHAT_MSG, [["e", root[1], root[2] if len(root) > 2 else "",
                                      "root"], ["e", parent["id"], hint, "reply"],
                                     ["p", pk, hint]], None
        if parent["kind"] == events.GROUP_CHAT and group:
            return events.GROUP_CHAT, [["h", group], ["q", parent["id"], hint, pk],
                                       ["p", pk]], group_relays
        if parent["kind"] == events.COMMENT:
            root = [list(t) for t in parent.get("tags") or ()
                    if t and t[0] in ("E", "A", "I", "K", "P")]
        else:
            addr = events.address(parent)
            root = ([["A", addr, hint]] if addr else []) + \
                [["E", parent["id"], hint, pk], ["K", str(parent["kind"])], ["P", pk, hint]]
        tags = root + ([["a", events.address(parent), hint]] if events.address(parent)
                       else []) + \
            [["e", parent["id"], hint, pk], ["k", str(parent["kind"])], ["p", pk, hint]]
        if group:
            tags.insert(0, ["h", group])
        return events.COMMENT, tags, group_relays


def _inner(approval):
    """The post an approval carries in its content (NIP-72), as JSON; None."""
    import json
    try:
        ev = json.loads(approval.get("content") or "")
    except ValueError:
        return None
    return ev if isinstance(ev, dict) and isinstance(ev.get("id"), str) else None
