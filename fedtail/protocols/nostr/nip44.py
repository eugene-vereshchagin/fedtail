"""NIP-44 v2: what two keys say to each other, encrypted — here the talk with a remote
signer (NIP-46). A conversation key from ECDH on secp256k1 (the shared point's x) through
HKDF-SHA256 (salt "nip44-v2"); per message a random 32-byte nonce, ChaCha20 (RFC 8439,
counter 0) over the padded text, HMAC-SHA256 over nonce and ciphertext; base64 of
version 2 ‖ nonce ‖ ciphertext ‖ mac. Pure Python (the messages are small): no library
needed; ``cryptography``'s ChaCha20 is used when it is there."""

import base64
import hashlib
import hmac
import math
import os
import struct

from . import schnorr

VERSION = 2


class Nip44Error(ValueError):
    pass


def shared_x(secret_hex, pubkey_hex):
    """ECDH: the x of my secret times their point, 32 bytes (NIP-04 uses it as it is)."""
    d = int(secret_hex, 16)
    if not 0 < d < schnorr.N:
        raise Nip44Error("bad secret key")
    pt = schnorr.lift_x(int(pubkey_hex, 16))
    if pt is None:
        raise Nip44Error("bad public key")
    x, _y = schnorr._affine(schnorr._mul((pt[0], pt[1], 1), d))
    return x.to_bytes(32, "big")


def conversation_key(secret_hex, pubkey_hex):
    """The key two people share: my secret, their x-only public key."""
    return hmac.new(b"nip44-v2", shared_x(secret_hex, pubkey_hex), hashlib.sha256).digest()


def _expand(prk, info, length):
    out, block, i = b"", b"", 1
    while len(out) < length:
        block = hmac.new(prk, block + info + bytes([i]), hashlib.sha256).digest()
        out += block
        i += 1
    return out[:length]


def _keys(ckey, nonce):
    k = _expand(ckey, nonce, 76)
    return k[:32], k[32:44], k[44:]


def padded_len(n):
    if n <= 32:
        return 32
    power = 1 << (math.floor(math.log2(n - 1)) + 1)
    chunk = 32 if power <= 256 else power // 8
    return chunk * ((n - 1) // chunk + 1)


def _pad(text):
    raw = text.encode("utf-8")
    if not 1 <= len(raw) <= 65535:
        raise Nip44Error("a message of 1 to 65535 bytes")
    return struct.pack(">H", len(raw)) + raw + b"\0" * (padded_len(len(raw)) - len(raw))


def _unpad(padded):
    n = struct.unpack(">H", padded[:2])[0]
    raw = padded[2:2 + n]
    if n == 0 or len(raw) != n or len(padded) != 2 + padded_len(n):
        raise Nip44Error("bad padding")
    return raw.decode("utf-8")


# ---- ChaCha20 (RFC 8439) -----------------------------------------------------------------
def _rotl(v, c):
    return ((v << c) & 0xFFFFFFFF) | (v >> (32 - c))


def _block(key_words, counter, nonce_words):
    st = [0x61707865, 0x3320646E, 0x79622D32, 0x6B206574, *key_words, counter, *nonce_words]
    x = permute(st)
    return struct.pack("<16I", *((x[i] + st[i]) & 0xFFFFFFFF for i in range(16)))


def permute(st):
    """ChaCha's 20 rounds over a state of 16 words (the block before its final sum; also
    HChaCha20's core, nip49.py)."""
    x = list(st)

    def qr(a, b, c, d):
        x[a] = (x[a] + x[b]) & 0xFFFFFFFF
        x[d] = _rotl(x[d] ^ x[a], 16)
        x[c] = (x[c] + x[d]) & 0xFFFFFFFF
        x[b] = _rotl(x[b] ^ x[c], 12)
        x[a] = (x[a] + x[b]) & 0xFFFFFFFF
        x[d] = _rotl(x[d] ^ x[a], 8)
        x[c] = (x[c] + x[d]) & 0xFFFFFFFF
        x[b] = _rotl(x[b] ^ x[c], 7)
    for _ in range(10):
        qr(0, 4, 8, 12)
        qr(1, 5, 9, 13)
        qr(2, 6, 10, 14)
        qr(3, 7, 11, 15)
        qr(0, 5, 10, 15)
        qr(1, 6, 11, 12)
        qr(2, 7, 8, 13)
        qr(3, 4, 9, 14)
    return x


def chacha20_py(key, nonce, data, counter=0):
    kw = struct.unpack("<8I", key)
    nw = struct.unpack("<3I", nonce)
    out = bytearray()
    for i in range(0, len(data), 64):
        ks = _block(kw, counter + i // 64, nw)
        out += bytes(a ^ b for a, b in zip(data[i:i + 64], ks, strict=False))
    return bytes(out)


def chacha20(key, nonce, data):
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
    except ImportError:
        return chacha20_py(key, nonce, data)
    enc = Cipher(algorithms.ChaCha20(key, b"\0\0\0\0" + nonce), mode=None).encryptor()
    return enc.update(data) + enc.finalize()


# ---- the messages ------------------------------------------------------------------------
def encrypt(text, ckey, nonce=None):
    nonce = os.urandom(32) if nonce is None else nonce
    ck, cn, hk = _keys(ckey, nonce)
    ct = chacha20(ck, cn, _pad(text))
    mac = hmac.new(hk, nonce + ct, hashlib.sha256).digest()
    return base64.b64encode(bytes([VERSION]) + nonce + ct + mac).decode()


def decrypt(payload, ckey):
    if not payload or payload[0] == "#":
        raise Nip44Error("unknown encryption version")
    try:
        raw = base64.b64decode(payload, validate=True)
    except ValueError:
        raise Nip44Error("not base64") from None
    if len(raw) < 99 or raw[0] != VERSION:
        raise Nip44Error("unknown encryption version or too short")
    nonce, ct, mac = raw[1:33], raw[33:-32], raw[-32:]
    ck, cn, hk = _keys(ckey, nonce)
    if not hmac.compare_digest(mac, hmac.new(hk, nonce + ct, hashlib.sha256).digest()):
        raise Nip44Error("bad mac")
    return _unpad(chacha20(ck, cn, ct))
