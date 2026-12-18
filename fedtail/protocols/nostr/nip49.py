"""NIP-49: a secret key under a password — "ncryptsec1…", the form Nostr clients take a
key back in. Stage N7: the key's backup that travels with sync (core/syncing.py
nostr_backup_*): sealed here with the password, so neither the sync store nor anyone
holding the sync key can read the Nostr key without it.

scrypt (the standard library's hashlib, N = 2^log_n, r 8, p 1) makes the key of the
password (NFKC) and a random salt; XChaCha20-Poly1305 (pure Python: HChaCha20 and
Poly1305 here, ChaCha20 of nip44.py) seals the 32 bytes, the key-security byte as the
associated data. Laid out: version 2, log_n, salt (16), nonce (24), the byte, the sealed
key and its tag (48)."""

import hashlib
import hmac
import os
import struct
import unicodedata

from . import bech32, nip44

HRP = "ncryptsec"
VERSION = 2
LOG_N = 16  # 64 MiB and a fraction of a second: NIP-49's own example
UNKNOWN = 2  # the key-security byte: how the key was handled before is not known


class BadPassword(ValueError):
    """The password doesn't open it (or it was changed)."""


def _stretch(password, salt, log_n):
    pw = unicodedata.normalize("NFKC", str(password)).encode("utf-8")
    return hashlib.scrypt(pw, salt=salt, n=1 << log_n, r=8, p=1, dklen=32,
                          maxmem=256 * (1 << log_n) * 8 + (1 << 20))


def hchacha20(key, nonce16):
    st = [0x61707865, 0x3320646E, 0x79622D32, 0x6B206574, *struct.unpack("<8I", key),
          *struct.unpack("<4I", nonce16)]
    x = nip44.permute(st)
    return struct.pack("<8I", *x[0:4], *x[12:16])


def poly1305(key, msg):
    r = int.from_bytes(key[:16], "little") & 0x0FFFFFFC0FFFFFFC0FFFFFFC0FFFFFFF
    s = int.from_bytes(key[16:], "little")
    p, acc = (1 << 130) - 5, 0
    for i in range(0, len(msg), 16):
        n = int.from_bytes(msg[i:i + 16] + b"\x01", "little")
        acc = (acc + n) * r % p
    return ((acc + s) & ((1 << 128) - 1)).to_bytes(16, "little")


def _pad16(b):
    return b + b"\0" * (-len(b) % 16)


def _tag(otk, aad, ct):
    return poly1305(otk, _pad16(aad) + _pad16(ct) + struct.pack("<QQ", len(aad), len(ct)))


def xchacha20poly1305_seal(key, nonce24, plain, aad):
    sub, n12 = hchacha20(key, nonce24[:16]), b"\0\0\0\0" + nonce24[16:]
    otk = nip44.chacha20_py(sub, n12, b"\0" * 32, 0)
    ct = nip44.chacha20_py(sub, n12, plain, 1)
    return ct + _tag(otk, aad, ct)


def xchacha20poly1305_open(key, nonce24, sealed, aad):
    sub, n12 = hchacha20(key, nonce24[:16]), b"\0\0\0\0" + nonce24[16:]
    ct, tag = sealed[:-16], sealed[-16:]
    otk = nip44.chacha20_py(sub, n12, b"\0" * 32, 0)
    if not hmac.compare_digest(_tag(otk, aad, ct), tag):
        raise BadPassword("the password doesn't open it")
    return nip44.chacha20_py(sub, n12, ct, 1)


def encrypt(secret_hex, password, log_n=LOG_N, security=UNKNOWN):
    """A secret key (hex) under a password → "ncryptsec1…"."""
    sk = bytes.fromhex(secret_hex)
    if len(sk) != 32:
        raise ValueError("not a secret key")
    salt, nonce = os.urandom(16), os.urandom(24)
    aad = bytes([security])
    sealed = xchacha20poly1305_seal(_stretch(password, salt, log_n), nonce, sk, aad)
    return bech32.encode(HRP, bytes([VERSION, log_n]) + salt + nonce + aad + sealed)


def decrypt(text, password):
    """ "ncryptsec1…" and its password → the secret key (hex). ValueError: not one;
    BadPassword: the password is wrong."""
    hrp, data = bech32.decode(str(text or "").strip().lower())
    if hrp != HRP or len(data) != 91 or data[0] != VERSION or not 1 <= data[1] <= 22:
        raise ValueError("not an ncryptsec")
    log_n, salt, nonce, aad, sealed = data[1], data[2:18], data[18:42], data[42:43], data[43:]
    return xchacha20poly1305_open(_stretch(password, salt, log_n), nonce, sealed,
                                  aad).hex()
