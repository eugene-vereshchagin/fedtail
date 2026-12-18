"""NIP-19 names: npub, nsec, note — a key or an event id in bech32 — and nprofile,
nevent, naddr — the same with hints (relays, the author, the kind) in TLV. NIP-21's
``nostr:`` before any of them. Pure Python (BIP-173's reference, cut down)."""

import re

CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
_GEN = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)

# a NIP-19 name somewhere in a text or an address (nostr:npub1…, https://…/note1…)
FOUND = re.compile(r"\b(?:nostr:)?((?:npub|note|nprofile|nevent|naddr)1[" + CHARSET + r"]{6,})",
                   re.I)
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _polymod(values):
    chk = 1
    for v in values:
        top = chk >> 25
        chk = (chk & 0x1FFFFFF) << 5 ^ v
        for i in range(5):
            chk ^= _GEN[i] if (top >> i) & 1 else 0
    return chk


def _hrp_expand(hrp):
    return [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp]


def _convert(data, frombits, tobits, pad=True):
    acc, bits, out = 0, 0, []
    maxv = (1 << tobits) - 1
    for value in data:
        if value < 0 or value >> frombits:
            raise ValueError("bech32: bad data")
        acc = (acc << frombits) | value
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            out.append((acc >> bits) & maxv)
    if pad:
        if bits:
            out.append((acc << (tobits - bits)) & maxv)
    elif bits >= frombits or ((acc << (tobits - bits)) & maxv):
        raise ValueError("bech32: bad padding")
    return out


def encode(hrp, data):
    """bytes → hrp1…"""
    five = _convert(data, 8, 5)
    poly = _polymod(_hrp_expand(hrp) + five + [0] * 6) ^ 1
    check = [(poly >> 5 * (5 - i)) & 31 for i in range(6)]
    return hrp + "1" + "".join(CHARSET[d] for d in five + check)


def decode(text):
    """hrp1… → (hrp, bytes); ValueError if it isn't one. No length limit: an nevent
    with relays is longer than BIP-173's 90."""
    s = (text or "").strip()
    if s.lower().startswith("nostr:"):
        s = s[6:]
    if s.lower() != s and s.upper() != s:
        raise ValueError("bech32: mixed case")
    s = s.lower()
    pos = s.rfind("1")
    if pos < 1 or pos + 7 > len(s):
        raise ValueError("bech32: no separator")
    hrp, rest = s[:pos], s[pos + 1:]
    try:
        data = [CHARSET.index(c) for c in rest]
    except ValueError:
        raise ValueError("bech32: bad character") from None
    if _polymod(_hrp_expand(hrp) + data) != 1:
        raise ValueError("bech32: bad checksum")
    return hrp, bytes(_convert(data[:-6], 5, 8, pad=False))


def _tlv(data):
    out, i = {}, 0
    while i + 2 <= len(data):
        t, n = data[i], data[i + 1]
        out.setdefault(t, []).append(data[i + 2:i + 2 + n])
        i += 2 + n
    return out


def _tlv_out(items):
    b = bytearray()
    for t, v in items:
        if len(v) > 255:
            continue
        b += bytes([t, len(v)]) + v
    return bytes(b)


def npub(hexkey):
    return encode("npub", bytes.fromhex(hexkey))


def note(hexid):
    return encode("note", bytes.fromhex(hexid))


def nevent(hexid, relays=(), author=None, kind=None):
    items = [(0, bytes.fromhex(hexid))] + [(1, r.encode()) for r in relays[:3]]
    if author:
        items.append((2, bytes.fromhex(author)))
    if kind is not None:
        items.append((3, int(kind).to_bytes(4, "big")))
    return encode("nevent", _tlv_out(items))


def naddr(kind, author, d, relays=()):
    """An addressable event's name (NIP-19): its kind, author and d tag."""
    items = [(0, str(d).encode())] + [(1, r.encode()) for r in relays[:3]] + \
        [(2, bytes.fromhex(author)), (3, int(kind).to_bytes(4, "big"))]
    return encode("naddr", _tlv_out(items))


def nprofile(hexkey, relays=()):
    return encode("nprofile", _tlv_out([(0, bytes.fromhex(hexkey))] +
                                       [(1, r.encode()) for r in relays[:3]]))


def parse(text):
    """A NIP-19 name (with or without nostr:) → {"type": "pubkey"|"event"|"address",
    "id" / "pubkey", "relays", "author", "kind", "d"}; ValueError if it isn't one.
    nsec is refused: a secret key never travels this way into fedtail."""
    hrp, data = decode(text)
    if hrp == "npub" and len(data) == 32:
        return {"type": "pubkey", "pubkey": data.hex(), "relays": []}
    if hrp == "note" and len(data) == 32:
        return {"type": "event", "id": data.hex(), "relays": [], "author": None,
                "kind": None}
    if hrp in ("nprofile", "nevent", "naddr"):
        t = _tlv(data)
        relays = [r.decode("utf-8", "replace") for r in t.get(1, [])
                  if r.startswith((b"wss://", b"ws://"))]
        first = (t.get(0) or [b""])[0]
        author = (t.get(2) or [b""])[0]
        kind = (t.get(3) or [b""])[0]
        kind = int.from_bytes(kind, "big") if len(kind) == 4 else None
        if hrp == "nprofile" and len(first) == 32:
            return {"type": "pubkey", "pubkey": first.hex(), "relays": relays}
        if hrp == "nevent" and len(first) == 32:
            return {"type": "event", "id": first.hex(), "relays": relays,
                    "author": author.hex() if len(author) == 32 else None, "kind": kind}
        if hrp == "naddr" and len(author) == 32 and kind is not None:
            return {"type": "address", "d": first.decode("utf-8", "replace"),
                    "author": author.hex(), "kind": kind, "relays": relays}
    raise ValueError(f"not a nostr name: {hrp}")


def find(text):
    """The first NIP-19 name in a text or an address, parsed; None."""
    for m in FOUND.finditer(text or ""):
        try:
            return parse(m.group(1))
        except ValueError:
            continue
    return None
