"""NIP-04, the old direct messages (kind 4): AES-256-CBC with the ECDH x as the key,
"<base64>?iv=<base64>". Read only — fedtail writes NIP-17 (dm.py) — and in pure Python,
the standard library only, as nip44.py: AES (FIPS-197) is small enough to carry.
NIP-04 shows who talks to whom and when; it is read so that old talks aren't lost."""

import base64
import os

from .nip44 import shared_x


class Nip04Error(ValueError):
    pass


def _xtime(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1


def _mul(a, b):
    out = 0
    while b:
        if b & 1:
            out ^= a
        a, b = _xtime(a), b >> 1
    return out


def _sbox():
    inv = [0] * 256
    for i in range(1, 256):
        inv[i] = next(j for j in range(1, 256) if _mul(i, j) == 1) if i else 0
    box = []
    for i in range(256):
        x = inv[i]
        y = x
        for _ in range(4):
            x = ((x << 1) | (x >> 7)) & 0xFF
            y ^= x
        box.append(y ^ 0x63)
    return box


SBOX = _sbox()
INV_SBOX = [0] * 256
for _i, _v in enumerate(SBOX):
    INV_SBOX[_v] = _i


def _expand(key):
    """AES-256's key schedule: 15 round keys of 16 bytes."""
    w = [list(key[i:i + 4]) for i in range(0, 32, 4)]
    rcon = 1
    for i in range(8, 60):
        t = list(w[i - 1])
        if i % 8 == 0:
            t = [SBOX[b] for b in t[1:] + t[:1]]
            t[0] ^= rcon
            rcon = _xtime(rcon)
        elif i % 8 == 4:
            t = [SBOX[b] for b in t]
        w.append([a ^ b for a, b in zip(w[i - 8], t, strict=True)])
    return [sum(w[r * 4:r * 4 + 4], []) for r in range(15)]


def _add(s, k):
    return [a ^ b for a, b in zip(s, k, strict=True)]


def _shift(s, inverse=False):
    out = [0] * 16
    for c in range(4):
        for r in range(4):
            src = (c + r) % 4 if not inverse else (c - r) % 4
            out[c * 4 + r] = s[src * 4 + r]
    return out


def _mix(s, m):
    out = []
    for c in range(4):
        col = s[c * 4:c * 4 + 4]
        for r in range(4):
            out.append(_mul(m[r][0], col[0]) ^ _mul(m[r][1], col[1]) ^
                       _mul(m[r][2], col[2]) ^ _mul(m[r][3], col[3]))
    return out


_MIX = [[2, 3, 1, 1], [1, 2, 3, 1], [1, 1, 2, 3], [3, 1, 1, 2]]
_UNMIX = [[14, 11, 13, 9], [9, 14, 11, 13], [13, 9, 14, 11], [11, 13, 9, 14]]


def encrypt_block(block, keys):
    s = _add(list(block), keys[0])
    for r in range(1, 15):
        s = _shift([SBOX[b] for b in s])
        if r < 14:
            s = _mix(s, _MIX)
        s = _add(s, keys[r])
    return bytes(s)


def decrypt_block(block, keys):
    s = _add(list(block), keys[14])
    for r in range(13, -1, -1):
        s = [INV_SBOX[b] for b in _shift(s, inverse=True)]
        s = _add(s, keys[r])
        if r > 0:
            s = _mix(s, _UNMIX)
    return bytes(s)


def cbc_decrypt(data, key, iv):
    if len(data) % 16 or not data:
        raise Nip04Error("not whole blocks")
    keys, prev, out = _expand(key), iv, b""
    for i in range(0, len(data), 16):
        block = data[i:i + 16]
        out += bytes(a ^ b for a, b in zip(decrypt_block(block, keys), prev, strict=True))
        prev = block
    pad = out[-1]
    if not 1 <= pad <= 16 or out[-pad:] != bytes([pad]) * pad:
        raise Nip04Error("bad padding")
    return out[:-pad]


def cbc_encrypt(data, key, iv):
    pad = 16 - len(data) % 16
    data += bytes([pad]) * pad
    keys, prev, out = _expand(key), iv, b""
    for i in range(0, len(data), 16):
        prev = encrypt_block(bytes(a ^ b for a, b in zip(data[i:i + 16], prev,
                                                          strict=True)), keys)
        out += prev
    return out


def decrypt(payload, secret_hex, pubkey_hex):
    """A kind 4's content → its text (ValueError when it isn't one, or not to me)."""
    body, sep, iv = str(payload or "").partition("?iv=")
    if not sep:
        raise Nip04Error("no iv")
    try:
        data, ivb = base64.b64decode(body, validate=True), base64.b64decode(iv, validate=True)
    except ValueError:
        raise Nip04Error("not base64") from None
    if len(ivb) != 16:
        raise Nip04Error("bad iv")
    text = cbc_decrypt(data, shared_x(secret_hex, pubkey_hex), ivb)
    try:
        return text.decode("utf-8")
    except UnicodeDecodeError:
        raise Nip04Error("not text") from None


def encrypt(text, secret_hex, pubkey_hex, iv=None):
    """The other way (the tests' — fedtail sends no kind 4)."""
    iv = os.urandom(16) if iv is None else iv
    ct = cbc_encrypt(str(text).encode("utf-8"), shared_x(secret_hex, pubkey_hex), iv)
    return base64.b64encode(ct).decode() + "?iv=" + base64.b64encode(iv).decode()
