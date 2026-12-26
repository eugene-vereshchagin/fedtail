"""Who signs a Nostr account's events (stage N2): its own key, kept in the system's
keyring (keystore.py) — or a remote signer, NIP-46 ("bunker"), which holds the key
itself and is asked over relays to sign, the talk encrypted (NIP-44). fedtail keeps of a
remote signer only its address and a key of its own for talking to it (not the
account's), in the profile's data folder (``nostr_signer.json``, mode 0600; left out of
the bug report and of sync).

A signer: ``pubkey`` (the account's, hex) and ``sign(event)`` → the event with its
pubkey, id and sig (the event given: kind, content, tags, created_at); and for direct
messages (stage N4) ``nip44_encrypt(peer, text)``, ``nip44_decrypt(peer, payload)``,
``nip04_decrypt(peer, payload)`` — the account's key with another's public one."""

import json
import logging
import os
import secrets
import threading
import time
from urllib.parse import parse_qs, urlsplit

from . import bech32, events, keystore, nip04, nip44, schnorr

log = logging.getLogger(__name__)

FILE = "nostr_signer.json"
NIP46 = 24133
CONNECT_TIMEOUT_S = 120  # a person may have to allow fedtail in the signer's app
SIGN_TIMEOUT_S = 60


class SignerError(Exception):
    """The signer refused or said nothing (its words, for the person)."""


class SignerAway(SignerError):
    """The signer can't be reached now (no answer, its relays down, the keyring locked):
    what it was asked may come out otherwise later — not a refusal."""


def _account(pubkey):
    return "nostr:" + pubkey


def secret_of(text):
    """An nsec1… (or a secret key in hex after "nsec:") → the secret in hex, or None."""
    w = (text or "").strip()
    if w.lower().startswith("nsec1"):
        try:
            hrp, data = bech32.decode(w)
        except ValueError:
            raise ValueError("nsec") from None
        if hrp != "nsec" or len(data) != 32:
            raise ValueError("nsec")
        d = int.from_bytes(data, "big")
        if not 0 < d < schnorr.N:
            raise ValueError("nsec")
        return data.hex()
    return None


def pubkey_of(secret_hex):
    return schnorr.pubkey_of(bytes.fromhex(secret_hex)).hex()


def _sign_with(secret_hex, ev):
    ev = {"pubkey": pubkey_of(secret_hex), "created_at": int(ev.get("created_at") or
                                                            time.time()),
          "kind": int(ev["kind"]), "tags": [list(map(str, t)) for t in ev.get("tags") or ()],
          "content": str(ev.get("content") or "")}
    ev["id"] = events.event_id(ev)
    ev["sig"] = schnorr.sign(bytes.fromhex(secret_hex), bytes.fromhex(ev["id"]),
                             secrets.token_bytes(32)).hex()
    return ev


class LocalSigner:
    """The account's own key, read from the keyring when an event is signed."""

    kind = "key"

    def __init__(self, pubkey, where=None):
        self.pubkey, self.where = pubkey, where

    @staticmethod
    def keep(secret_hex, where=None):
        """The key put into the keyring (keystore.NoKeyring if there is none) → signer.
        where: the profile's data folder (nostr.keyring = "file")."""
        pk = pubkey_of(secret_hex)
        keystore.put(_account(pk), secret_hex, where)
        log.info("nostr: the key of %s… kept (%s)", pk[:12],
                 getattr(keystore.backend(), "name", "?"))
        return LocalSigner(pk, where)

    def available(self):
        return keystore.get(_account(self.pubkey), self.where) is not None

    def _secret(self):
        sk = keystore.get(_account(self.pubkey), self.where)
        if not sk:
            raise SignerAway("the key isn't in the keyring")
        return sk

    def sign(self, ev):
        return _sign_with(self._secret(), ev)

    def nip44_encrypt(self, peer, text):
        return nip44.encrypt(text, nip44.conversation_key(self._secret(), peer))

    def nip44_decrypt(self, peer, payload):
        try:
            return nip44.decrypt(payload, nip44.conversation_key(self._secret(), peer))
        except ValueError as e:
            raise SignerError(f"not for this key ({e})") from None

    def nip04_encrypt(self, peer, text):
        return nip04.encrypt(text, self._secret(), peer)

    def nip04_decrypt(self, peer, payload):
        try:
            return nip04.decrypt(payload, self._secret(), peer)
        except ValueError as e:
            raise SignerError(f"not for this key ({e})") from None

    def forget(self):
        keystore.drop(_account(self.pubkey), self.where)


def parse_bunker(text):
    """bunker://<signer's pubkey>?relay=wss://…&secret=… → (pubkey, [relays], secret)."""
    u = urlsplit((text or "").strip())
    if u.scheme != "bunker" or not events._HEX.match((u.netloc or "").lower()):
        raise ValueError("bunker")
    q = parse_qs(u.query)
    relays = [r for r in (events.norm_relay(x) for x in q.get("relay", [])) if r]
    if not relays:
        raise ValueError("bunker: no relay")
    return u.netloc.lower(), relays, (q.get("secret") or [""])[0]


class BunkerSigner:
    """A remote signer (NIP-46): requests kind 24133 to its key on its relays, NIP-44
    encrypted with a key of fedtail's own; answers awaited on the same relays."""

    kind = "bunker"

    def __init__(self, pool, remote, relays, client_secret=None, pubkey=None):
        self.pool, self.remote, self.relays = pool, remote, list(relays)
        pool.mine.update(self.relays)  # the reader's own word (relay.Pool.own)
        self.client_secret = client_secret or secrets.token_hex(32)
        self.client_pubkey = pubkey_of(self.client_secret)
        self.pubkey = pubkey
        self._ckey = nip44.conversation_key(self.client_secret, remote)
        self.on_auth_url = None  # (url) → None: the signer asks the person to allow

    def available(self):
        return True

    def to_file(self):
        return {"kind": "bunker", "remote": self.remote, "relays": self.relays,
                "client_secret": self.client_secret, "pubkey": self.pubkey}

    def _call(self, method, params, timeout):
        rid = secrets.token_hex(8)
        body = json.dumps({"id": rid, "method": method, "params": params})
        req = _sign_with(self.client_secret, {
            "kind": NIP46, "content": nip44.encrypt(body, self._ckey),
            "tags": [["p", self.remote]]})
        got, came = {}, threading.Event()
        told = set()

        def on_event(ev):
            if ev.get("pubkey") != self.remote or ev.get("kind") != NIP46:
                return
            try:
                msg = json.loads(nip44.decrypt(ev["content"], self._ckey))
            except (ValueError, TypeError):
                return
            if msg.get("id") != rid:
                return
            if msg.get("result") == "auth_url" and msg.get("error"):
                url = str(msg["error"])
                if url not in told:  # allow it there; the answer comes after
                    told.add(url)
                    log.info("nostr signer: asks to be allowed at its page")
                    if self.on_auth_url:
                        self.on_auth_url(url)
                return
            got.update(msg)
            came.set()
        watch = self.pool.watch([{"kinds": [NIP46], "#p": [self.client_pubkey],
                                  "since": int(time.time()) - 10}], self.relays, on_event)
        watch.start()
        try:
            time.sleep(0.3)  # the subscription made before the request goes
            sent = self.pool.publish(req, self.relays)
            if not any(ok for ok, _w in sent.values()):
                raise SignerAway("the signer's relays took no request: " + "; ".join(
                    f"{u}: {w}" for u, (_ok, w) in sent.items()))
            if not came.wait(timeout):
                raise SignerAway("the signer didn't answer" + (
                    f" (allow fedtail at {next(iter(told))})" if told else ""))
        finally:
            watch.stop()
        if got.get("error"):
            raise SignerError(f"the signer refused: {str(got['error'])[:200]}")
        return got.get("result")

    def connect(self, secret=""):
        """Introduce fedtail to the signer (its secret from the bunker:// address), and
        learn whose key it holds."""
        params = [self.remote] + ([secret] if secret else [])
        res = self._call("connect", params, CONNECT_TIMEOUT_S)
        if secret and res not in ("ack", secret):
            raise SignerError("the signer answered something else to connect")
        pk = self._call("get_public_key", [], SIGN_TIMEOUT_S)
        if not isinstance(pk, str) or not events._HEX.match(pk):
            raise SignerError("the signer gave no public key")
        self.pubkey = pk
        return pk

    def sign(self, ev):
        unsigned = {"kind": int(ev["kind"]), "content": str(ev.get("content") or ""),
                    "tags": [list(map(str, t)) for t in ev.get("tags") or ()],
                    "created_at": int(ev.get("created_at") or time.time())}
        res = self._call("sign_event", [json.dumps(unsigned)], SIGN_TIMEOUT_S)
        try:
            signed = json.loads(res) if isinstance(res, str) else res
        except ValueError:
            raise SignerError("the signer gave no event") from None
        if not isinstance(signed, dict) or signed.get("pubkey") != self.pubkey or \
                not events.valid(signed, True) or signed.get("kind") != unsigned["kind"] or \
                signed.get("content") != unsigned["content"]:
            raise SignerError("the signer gave a wrong event")
        return signed

    def _crypt(self, method, peer, text):
        res = self._call(method, [peer, text], SIGN_TIMEOUT_S)
        if not isinstance(res, str):
            raise SignerError(f"the signer gave nothing to {method}")
        return res

    def nip44_encrypt(self, peer, text):
        return self._crypt("nip44_encrypt", peer, text)

    def nip44_decrypt(self, peer, payload):
        return self._crypt("nip44_decrypt", peer, payload)

    def nip04_encrypt(self, peer, text):
        return self._crypt("nip04_encrypt", peer, text)

    def nip04_decrypt(self, peer, payload):
        return self._crypt("nip04_decrypt", peer, payload)

    def forget(self):
        pass


def save(data_dir, signer):
    """The remote signer's address and fedtail's key for it, mode 0600."""
    path = os.path.join(data_dir, FILE)
    os.makedirs(data_dir, exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(signer.to_file(), f)
    os.replace(tmp, path)


def load(data_dir, pool, pubkey):
    """The account's signer: the remote one kept here, else its key in the keyring (or
    None — reading only)."""
    if data_dir:
        try:
            with open(os.path.join(data_dir, FILE), encoding="utf-8") as f:
                got = json.load(f)
        except (OSError, ValueError):
            got = None
        if isinstance(got, dict) and got.get("kind") == "bunker" and \
                got.get("pubkey") == pubkey:
            try:
                return BunkerSigner(pool, got["remote"], got["relays"], got["client_secret"],
                                    pubkey)
            except (KeyError, ValueError, TypeError):
                log.warning("nostr: %s can't be read", FILE)
    if pubkey and keystore.get(_account(pubkey), data_dir):
        return LocalSigner(pubkey, data_dir)
    return None
