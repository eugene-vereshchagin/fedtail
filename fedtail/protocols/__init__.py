"""Protocols fedtail speaks. Each one lives in its own package here and turns its
server's objects into fedtail.model; nothing outside this folder reads a server's JSON
(docs/en/dev/protocols.md). ``mastodon`` — the Mastodon client API, which GoToSocial,
Akkoma, Pleroma and Mastodon itself all serve; ``friendica`` — that API with Friendica's
additions on top; ``gtspp`` — GtS++, GoToSocial's fork: that API with its own
extensions; ``nostr`` — no server: relays asked by fedtail itself, their events given to
the core in the same shape."""

DEFAULT = "mastodon"


def get(name=DEFAULT):
    """A protocol by name (fedtail.protocols.base.Protocol)."""
    if name == "mastodon":
        from .mastodon import protocol
        return protocol()
    if name == "friendica":
        from .friendica import protocol
        return protocol()
    if name == "gtspp":
        from .gtspp import protocol
        return protocol()
    if name == "nostr":
        from .nostr import protocol
        return protocol()
    raise KeyError(f"no protocol {name!r}")


def name_for(software):
    """The protocol a server running this software is spoken to in (its name)."""
    sw = (software or "").lower()
    return sw if sw in ("friendica", "gtspp") else DEFAULT


def at(server):
    """The protocol an account's address names: "nostr:…" is Nostr's, an http(s)
    address a server's (DEFAULT; the software it runs picks its own at connect)."""
    return "nostr" if str(server or "").strip().lower().startswith("nostr:") else DEFAULT


def for_login(text):
    """The protocol what a person typed at login is for: Nostr's own words (npub1…,
    nprofile1…, nostr:…, a relay's wss://), else DEFAULT."""
    from .nostr.api import wants
    return "nostr" if wants(text) else DEFAULT
