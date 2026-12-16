"""Protocols fedtail speaks. Each one lives in its own package here and turns its
server's objects into fedtail.model; nothing outside this folder reads a server's JSON
(docs/en/dev/protocols.md). ``mastodon`` — the Mastodon client API, which GoToSocial,
Akkoma, Pleroma and Mastodon itself all serve; ``friendica`` — that API with Friendica's
additions on top; ``gtspp`` — GtS++, GoToSocial's fork: that API with its own extensions."""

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
    raise KeyError(f"no protocol {name!r}")


def name_for(software):
    """The protocol a server running this software is spoken to in (its name)."""
    sw = (software or "").lower()
    return sw if sw in ("friendica", "gtspp") else DEFAULT
