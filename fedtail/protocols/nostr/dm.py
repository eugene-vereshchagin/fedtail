"""Direct messages on Nostr (stage N4): NIP-17's gift wraps, and NIP-04 read.

A message is a *rumor* — a kind 14 event never signed (so it proves nothing if it leaks),
its ``p`` tags who it is for. It is *sealed* (kind 13): encrypted with NIP-44 to one
receiver by the sender's key and signed by the sender — the only signature, inside. The
seal is *wrapped* (kind 1059): encrypted again, by a throwaway key, to the same receiver,
whose ``p`` is the wrap's only tag. Relays see a stranger's event to someone, at a time
up to two days off (both times are made up): not who wrote, not when, not what. One wrap
goes to each receiver and one to the sender (so the sender's other devices have it), to
each one's relays for messages (kind 10050).

The sender's key does its two parts through the signer (``nip44_encrypt``, ``sign``,
``nip44_decrypt``), so a remote signer (NIP-46) does them, and the key never comes here."""

import json
import secrets
import time

from . import events, nip44, schnorr
from .signer import SignerAway, SignerError, _sign_with

SEAL, CHAT, GIFT_WRAP, DM_RELAYS, LEGACY = 13, 14, 1059, 10050, 4
BLUR_S = 2 * 86400  # how far back a seal's and a wrap's times are made up


class DmError(ValueError):
    """A wrap that isn't one for me, or whose seal and rumor don't agree."""
    away = False  # the signer couldn't be asked: try again later (DmLater)


class DmLater(DmError):
    """Not opened now — the signer is away (SignerAway); the message isn't given up."""
    away = True


def _past(now):
    return int(now) - secrets.randbelow(BLUR_S)


def _throwaway():
    while True:
        k = secrets.token_bytes(32)
        if 0 < int.from_bytes(k, "big") < schnorr.N:
            return k.hex()


def rumor(sender, text, receivers, reply_to=None, now=None):
    """The message itself: kind 14, with an id and no signature."""
    tags = [["p", pk] for pk in dict.fromkeys(receivers)]
    if reply_to:
        tags.append(["e", reply_to, "", "reply"])
    ev = {"pubkey": sender, "created_at": int(now if now is not None else time.time()),
          "kind": CHAT, "tags": tags, "content": str(text or "")}
    ev["id"] = events.event_id(ev)
    return ev


def seal(rum, receiver, signer, now=None):
    """The rumor encrypted to one receiver by my key, signed by me (kind 13)."""
    now = time.time() if now is None else now
    return signer.sign({"kind": SEAL, "tags": [], "created_at": _past(now),
                        "content": signer.nip44_encrypt(receiver, json.dumps(rum))})


def wrap(sealed, receiver, now=None):
    """The seal encrypted again by a throwaway key, to the receiver (kind 1059)."""
    now = time.time() if now is None else now
    key = _throwaway()
    content = nip44.encrypt(json.dumps(sealed), nip44.conversation_key(key, receiver))
    return _sign_with(key, {"kind": GIFT_WRAP, "tags": [["p", receiver]],
                            "created_at": _past(now), "content": content})


def gift_wraps(sender, signer, text, receivers, reply_to=None, now=None):
    """(the rumor, [(whom, the wrap)]) — one wrap to each receiver and one to me."""
    rum = rumor(sender, text, receivers, reply_to, now)
    out = []
    for pk in list(dict.fromkeys(receivers)) + [sender]:
        out.append((pk, wrap(seal(rum, pk, signer, now), pk, now)))
    return rum, out


def readable(rum):
    """Has a message the fields of an event (it has no signature), of the right types and
    in their ranges? What a stranger wrapped is checked by nobody else, and one kept
    unreadable would shut every talk."""
    return isinstance(rum, dict) and events.well_formed(
        dict(rum, sig="0" * 128, id="0" * 64)) and events.sayable(rum)


def unwrap(wrapped, signer, check_sig=True):
    """A wrap for me → the rumor inside (with its seal's author checked: the rumor says
    the same pubkey the seal is signed by). DmError when it isn't so."""
    if wrapped.get("kind") != GIFT_WRAP:
        raise DmError("not a gift wrap")
    try:
        sealed = json.loads(signer.nip44_decrypt(wrapped["pubkey"], wrapped["content"]))
        if not isinstance(sealed, dict) or sealed.get("kind") != SEAL or \
                not events.valid(sealed, check_sig):
            raise DmError("not a seal")
        rum = json.loads(signer.nip44_decrypt(sealed["pubkey"], sealed["content"]))
    except SignerAway as e:
        raise DmLater(f"can't open now: {e}") from None
    except (ValueError, TypeError, RecursionError, SignerError) as e:
        raise DmError(f"can't open: {e}") from None
    if not isinstance(rum, dict) or rum.get("pubkey") != sealed["pubkey"]:
        raise DmError("the rumor's author isn't the seal's")
    if rum.get("kind") != CHAT or not readable(rum):
        raise DmError("not a message")
    want = events.event_id(rum)
    if rum.get("id") not in (None, want):
        raise DmError("the rumor's id isn't its hash")
    # its own fields only (the rest is a stranger's, of any size and depth); a date of the
    # future is now: it would stand above every talk for ever
    return dict(kept(rum), id=want)


def kept(rum, now=None):
    """A message as it is kept: the fields it has, dated no later than now."""
    now = int(time.time() if now is None else now)
    return dict({k: rum[k] for k in ("id", "pubkey", "kind", "tags", "content") if k in rum},
                created_at=min(rum["created_at"], now))


def legacy(ev, me, signer):
    """A NIP-04 message (kind 4), to me or by me → a rumor-like message (its text open,
    its ``p`` the other one)."""
    if ev.get("kind") != LEGACY:
        raise DmError("not a kind 4")
    other = ev["pubkey"] if ev["pubkey"] != me else events.tag_value(ev, "p")
    if not other or not events._HEX.match(other):
        raise DmError("whom is it with?")
    try:
        text = signer.nip04_decrypt(other, ev["content"])
    except SignerAway as e:
        raise DmLater(f"can't open now: {e}") from None
    except (ValueError, TypeError, RecursionError, SignerError) as e:
        raise DmError(f"can't open: {e}") from None
    return {"id": ev["id"], "pubkey": ev["pubkey"], "created_at": ev["created_at"],
            "kind": LEGACY, "tags": [t for t in ev.get("tags") or () if t[:1] == ["p"]] or
            [["p", other]], "content": text}


def people(rum):
    """Everyone in the talk: the author and each ``p``."""
    return sorted({rum["pubkey"]} | {t[1] for t in rum.get("tags") or ()
                                     if len(t) > 1 and t[0] == "p" and events._HEX.match(t[1])})


def relays_of(ev):
    """A kind 10050's relays for messages."""
    return [r for r in (events.norm_relay(t[1]) for t in events.tags_of(ev, "relay")
                        if len(t) > 1) if r]
