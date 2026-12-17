"""Nostr (docs/en/dev/protocols.md, "Nostr"): no server in between — fedtail asks the
relays itself over WebSocket (relay.py), checks every event (events.py, schnorr.py) and
builds the lanes; NIP-19 names are bech32.py's. The client (api.py) gives the core what a
Mastodon server would, so the lanes, threads, read marks and short ids work as they do
for every other account; the same adapter turns it into fedtail.model.

Stage N1: reading, without a key. Writing (a key in the system's keyring, or a remote
signer) is stage N2."""

PROTO = "nostr"
SOFTWARE = "nostr"


def protocol():
    """This protocol for the core (fedtail.protocols.base.Protocol)."""
    from dataclasses import replace

    from ..mastodon import protocol as mastodon_protocol
    from . import api
    return replace(mastodon_protocol(), name=PROTO, client=api.NostrApi,
                   capabilities=api.capabilities, stream=None, address=api.address)
