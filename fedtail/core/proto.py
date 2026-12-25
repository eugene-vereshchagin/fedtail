"""The protocol this core speaks — its one door into fedtail/protocols/ (docs/en/dev/
protocols.md, stage 3). Nothing else in the core imports a protocol's modules: the
client, its error, the model adapter, the probe, the counters, the addresses of other
servers' pages all come through here, from the registry (protocols.get). The model's
adapter and the raw readers are Mastodon's: every protocol gives the core that dialect —
a server serves it, the Nostr client (protocols/nostr) builds it from relays' events. What
differs per account (its client, what it can do, how its login goes) is asked by the
account's address: client_at, of, login_address."""

from .. import protocols
from ..protocols.base import AskFirst, Capabilities, RateLimited, ServerError  # noqa: F401 — the core's

PROTO = protocols.get()
Error = PROTO.error          # what the client raises for an error answer
adapter = PROTO.adapter      # the server's objects → fedtail.model
probe = PROTO.probe          # "what can the server do"
counters = PROTO.counters    # a post's honest counts from its own server
urls = PROTO.urls            # other servers' public pages
address = PROTO.address      # what a person typed → the server's URL
raw = PROTO.raw              # the server's objects read by what a thing is (stage 7)


def client_for(software):
    """The client class for a server running this software (Friendica's has its own
    routes on top of the Mastodon ones)."""
    return protocols.get(protocols.name_for(software)).client


def client_at(server):
    """The client class for an account at this address ("nostr:…" — Nostr's; a server's
    address — Mastodon's, Friendica's own picked later by client_for)."""
    return protocols.get(protocols.at(server)).client


def of(api):
    """The protocol a client speaks (its ``proto``; Mastodon's for one that doesn't say)."""
    return protocols.get(getattr(api, "proto", None) or protocols.DEFAULT)


def login_address(text):
    """What was typed at login → (the account's address, the settings it brings
    {(section, key): value}): a server's URL; for Nostr "nostr:npub1…" and the relays
    it names (nostr.relays). ValueError when it is no address."""
    if protocols.for_login(text) == "nostr":
        from ..protocols.nostr import api as nostr
        where, relays = nostr.parse_login(text)
        return where, ({("nostr", "relays"): relays} if relays else {})
    return address(text), {}


def login_needs_browser(text):
    """A login with this typed text goes through a page and a code (not Nostr's)."""
    return protocols.for_login(text) != "nostr"


def login_is_address(text):
    """Is this an account's address to log in with — Nostr's words, or a server's
    (a dot in it, a scheme, @me@host) — not a bare name?"""
    t = str(text or "").strip()
    if protocols.for_login(t) == "nostr":
        return True
    if "." not in t and "://" not in t:
        return False
    try:
        address(t)
    except ValueError:
        return False
    return True


def login_shown(text):
    """What was typed at login, safe to show and log: a secret key (nsec1…), a
    remote signer's secret (bunker://…?secret=) and a seed phrase cut out."""
    import re
    t = re.sub(r"(?i)nsec1[0-9a-z]+", "nsec1…", str(text or "").strip())
    t = re.sub(r"(?i)(secret=)[^&\s]+", r"\1…", t)
    plain = [w for w in re.split(r"[\s,;]+", t) if w.isascii() and w.isalpha()]
    if len(plain) >= 9:  # a seed phrase (NIP-06) — or one a word short or long: none shown
        return "…"
    return t
