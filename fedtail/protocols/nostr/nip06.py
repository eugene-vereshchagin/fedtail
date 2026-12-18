"""NIP-06: a Nostr key from a seed phrase (BIP-39 words, BIP-32's path m/44'/1237'/0'/0/0).

What a person who began in another client may have instead of an nsec1…: twelve or
twenty-four words. The words' checksum is checked against BIP-39's English list
(fedtail/data/nostr/bip39-english.txt), so a typo is refused, not taken for another,
empty account. The phrase is never kept: the key it gives goes where an nsec1… goes."""

import hashlib
import hmac
import unicodedata
from functools import lru_cache
from importlib import resources

from . import schnorr

PATH = (44 | 1 << 31, 1237 | 1 << 31, 0 | 1 << 31, 0, 0)  # m/44'/1237'/<account>'/0/0
LENGTHS = (12, 15, 18, 21, 24)


@lru_cache(maxsize=1)
def wordlist():
    text = resources.files("fedtail").joinpath("data/nostr/bip39-english.txt").read_text(
        encoding="utf-8")
    words = text.split()
    if len(words) != 2048:
        raise ValueError("the BIP-39 word list is broken")
    return words


def looks_like(words):
    """Could these words be a seed phrase (12–24 of BIP-39's lowercase words)?"""
    return len(words) in LENGTHS and all(w.isascii() and w.isalpha() for w in words)


def check(words):
    """ValueError unless the words are BIP-39's and their checksum holds."""
    words = [w.lower() for w in words]
    if len(words) not in LENGTHS:
        raise ValueError("length")
    index = {w: i for i, w in enumerate(wordlist())}
    try:
        bits = "".join(format(index[w], "011b") for w in words)
    except KeyError:
        raise ValueError("word") from None
    cs = len(bits) // 33
    entropy = int(bits[:-cs], 2).to_bytes((len(bits) - cs) // 8, "big")
    want = format(hashlib.sha256(entropy).digest()[0], "08b")[:cs]
    if bits[-cs:] != want:
        raise ValueError("checksum")


def secret_from(phrase, passphrase="", account=0):
    """The secret key (32 bytes) of a seed phrase: BIP-39's seed, BIP-32's path
    m/44'/1237'/<account>'/0/0. ValueError if the phrase isn't a valid one."""
    words = phrase.split()
    check(words)
    norm = unicodedata.normalize("NFKD", " ".join(w.lower() for w in words)).encode()
    salt = unicodedata.normalize("NFKD", "mnemonic" + passphrase).encode()
    seed = hashlib.pbkdf2_hmac("sha512", norm, salt, 2048)
    i = hmac.new(b"Bitcoin seed", seed, hashlib.sha512).digest()
    k, chain = int.from_bytes(i[:32], "big"), i[32:]
    path = PATH[:2] + ((account | 1 << 31),) + PATH[3:]
    for index in path:
        if index >= 1 << 31:
            data = b"\0" + k.to_bytes(32, "big")
        else:
            data = _compressed(k)
        i = hmac.new(chain, data + index.to_bytes(4, "big"), hashlib.sha512).digest()
        step = int.from_bytes(i[:32], "big")
        if step >= schnorr.N:
            raise ValueError("derivation")  # one in 2^127: the next index, BIP-32 says
        k, chain = (step + k) % schnorr.N, i[32:]
        if k == 0:
            raise ValueError("derivation")
    return k.to_bytes(32, "big")


def _compressed(k):
    x, y = schnorr._affine(schnorr._mul((schnorr.G[0], schnorr.G[1], 1), k))
    return bytes([2 + (y & 1)]) + x.to_bytes(32, "big")
