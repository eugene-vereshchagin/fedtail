"""In-memory Nostr relays for the tests: signed events kept per relay, NIP-01 filters
answered as a relay would (newest first, limit), every question noted."""

import json
import threading

from fedtail.protocols.nostr import events
from fedtail.protocols.nostr.api import NostrApi

NostrApi.web_background = False  # no real site asked behind a test's back (NIP-05, zaps)

T0 = 1_780_000_000  # a fixed "now" around which the tests' events are made


def secret(n):
    """A test key's secret (hex): n as 32 bytes."""
    return f"{n:064x}"


def pubkey(n):
    from fedtail.protocols.nostr import schnorr
    return schnorr.pubkey_of(bytes.fromhex(secret(n))).hex()


def matches(ev, f):
    if "ids" in f and ev["id"] not in f["ids"]:
        return False
    if "authors" in f and ev["pubkey"] not in f["authors"]:
        return False
    if "kinds" in f and ev["kind"] not in f["kinds"]:
        return False
    if "since" in f and ev["created_at"] < f["since"]:
        return False
    if "until" in f and ev["created_at"] > f["until"]:
        return False
    if "search" in f:  # NIP-50, as a relay that can: every word in the text
        text = ev["content"].lower()
        if not all(w in text for w in f["search"].lower().split()):
            return False
    for k, want in f.items():
        if k.startswith("#") and not any(t and t[0] == k[1:] and len(t) > 1 and t[1] in want
                                         for t in ev["tags"]):
            return False
    return True


class FakePool:
    """relay.Pool's face: query(filters, relays), ok(ev), verify, timeout."""

    def __init__(self, verify=True):
        self.verify = verify
        self.timeout = 1.0
        self.on = {}        # relay url -> [event]
        self.asked = []     # (relays, filters) of every question
        self.watches = []   # FakeWatch of every live subscription
        self.published = []  # every event sent to it
        self.on_publish = []  # hooks: (event) → None
        self.lock = threading.Lock()
        self.mine = set()
        self.silent = set()  # relays connected but saying nothing (no EOSE in time)

    def put(self, ev, *relays):
        relays = relays or ("wss://relay.test",)
        with self.lock:
            for r in relays:
                self.on.setdefault(r, []).append(ev)
        return ev

    def note(self, n, text, at, tags=(), kind=events.NOTE, relays=()):
        return self.put(events.make(secret(n), kind, text, tags, created_at=at), *relays)

    def ok(self, ev):
        return events.valid(ev, self.verify)

    def query(self, filters, relays, timeout=None, limit=5000, answered=None, patient=False,
              raw=None):
        with self.lock:
            self.asked.append((list(relays), [dict(f) for f in filters]))
            seen, out = set(), []
            if answered is not None:
                answered.extend(r for r in relays if r not in self.silent)
            for f in filters:
                got = []
                for r in relays:
                    if r in self.silent:
                        continue
                    for ev in self.on.get(r, ()):
                        if ev["id"] not in seen and matches(ev, f):
                            got.append((ev, r))
                got.sort(key=lambda x: x[0]["created_at"], reverse=True)
                if "limit" in f:
                    got = got[:f["limit"]]
                for ev, r in got:
                    if ev["id"] not in seen:
                        seen.add(ev["id"])
                        out.append((ev, r))
        if raw is not None:
            for ev, r in out:
                n, at = raw.get(r, (0, ev["created_at"]))
                raw[r] = (n + 1, min(at, ev["created_at"]))
        return [dict(ev, _relay=r) for ev, r in out if self.ok(ev)]

    def publish(self, ev, relays, timeout=None):
        """An event sent: kept on every relay named (the signature checked, as a relay
        does), each one says OK; on_publish hooks (a fake signer) see it."""
        ok = self.ok(ev)
        if ok:
            self.put({k: v for k, v in ev.items() if not k.startswith("_")}, *relays)
            self.published.append(ev)
            for w in list(self.watches):
                if any(r in w.relays for r in relays):
                    w.deliver(ev)
            for hook in list(self.on_publish):
                hook(ev)
        return {r: (ok, "" if ok else "invalid: bad signature") for r in relays}

    def watch(self, filters, relays, on_event):
        """A kept-open subscription: deliver(ev) hands it what a relay would send."""
        w = FakeWatch(self, filters, relays, on_event)
        self.watches.append(w)
        return w

    def close(self):
        pass


class FakeWatch:
    def __init__(self, pool, filters, relays, on_event):
        self.pool, self.filters, self.relays, self.on_event = pool, filters, relays, on_event
        self.started = self.stopped = False

    def start(self):
        self.started = True
        return self

    def stop(self):
        self.stopped = True

    def deliver(self, ev):
        if self.started and not self.stopped and any(matches(ev, f) for f in self.filters):
            self.on_event(dict(ev, _relay=self.relays[0]))



class MemKeys:
    """keystore's face for the tests: keys kept in memory (keystore.use(MemKeys()))."""

    name = "memory"

    def __init__(self):
        self.keys = {}

    def usable(self):
        return True

    def put(self, account, secret):
        self.keys[account] = secret

    def get(self, account):
        return self.keys.get(account)

    def drop(self, account):
        self.keys.pop(account, None)


class FakeBunker:
    """A remote signer (NIP-46) holding a user's key, on a FakePool: it answers connect,
    get_public_key and sign_event the way nsec.app or Amber does."""

    def __init__(self, pool, user, remote, secret="s3cret"):
        import json as _json

        from fedtail.protocols.nostr import nip44
        self.pool, self.user, self.remote, self.secret = pool, user, remote, secret
        self.calls = []
        self._json, self._nip44 = _json, nip44
        pool.on_publish.append(self.on_publish)

    @property
    def url(self):
        return f"bunker://{pubkey(self.remote)}?relay=wss://relay.test&secret={self.secret}"

    def on_publish(self, ev):
        if ev["kind"] != 24133 or ["p", pubkey(self.remote)] not in ev["tags"]:
            return
        ck = self._nip44.conversation_key(secret(self.remote), ev["pubkey"])
        msg = self._json.loads(self._nip44.decrypt(ev["content"], ck))
        self.calls.append(msg["method"])
        if msg["method"] == "connect":
            res, err = ("ack", None) if msg["params"][1:] == [self.secret] else \
                (None, "bad secret")
        elif msg["method"] == "get_public_key":
            res, err = pubkey(self.user), None
        elif msg["method"] in ("nip44_encrypt", "nip44_decrypt"):
            peer, text = msg["params"]
            uk = self._nip44.conversation_key(secret(self.user), peer)
            res = (self._nip44.encrypt if msg["method"] == "nip44_encrypt"
                   else self._nip44.decrypt)(text, uk)
            err = None
        elif msg["method"] in ("nip04_encrypt", "nip04_decrypt"):
            from fedtail.protocols.nostr import nip04
            peer, text = msg["params"]
            res = (nip04.encrypt if msg["method"] == "nip04_encrypt"
                   else nip04.decrypt)(text, secret(self.user), peer)
            err = None
        elif msg["method"] == "sign_event":
            ue = self._json.loads(msg["params"][0])
            res = self._json.dumps(events.make(secret(self.user), ue["kind"], ue["content"],
                                               ue["tags"], created_at=ue["created_at"]))
            err = None
        else:
            res, err = None, "unknown method"
        body = {"id": msg["id"], "result": res}
        if err:
            body["error"] = err
        answer = events.make(secret(self.remote), 24133,
                             self._nip44.encrypt(self._json.dumps(body), ck),
                             [["p", ev["pubkey"]]])
        self.pool.put(answer)
        for w in list(self.pool.watches):
            w.deliver(answer)


class _Resp:
    def __init__(self, status, body=None, text=""):
        self.status_code = status
        self.ok = 200 <= status < 300
        self._body = body
        self.text = text or (json.dumps(body) if body is not None else "")
        self.content = self.text.encode()
        self.headers = {}

    def json(self):
        return self._body


class FakeMediaHttp:
    """Media servers for the tests (protocols/nostr/media.py): blossom.test speaks
    Blossom, nip96.test NIP-96 only, anything else is down. calls: (method, url, headers)."""

    def __init__(self):
        self.calls = []

    def put(self, url, data=None, headers=None, timeout=None):
        self.calls.append(("PUT", url, dict(headers or {})))
        if url.startswith("https://blossom.test/"):
            import hashlib
            x = hashlib.sha256(data).hexdigest()
            ext = {"image/png": ".png"}.get((headers or {}).get("Content-Type"), "")
            return _Resp(200, {"url": f"https://blossom.test/{x}{ext}", "sha256": x,
                               "size": len(data), "type": headers.get("Content-Type")})
        if url.startswith("https://nip96.test/"):
            return _Resp(404, text="Not Found")
        raise ConnectionError(url)

    def get(self, url, params=None, headers=None, timeout=None, **_kw):
        self.calls.append(("GET", url, dict(headers or {})))
        if url == "https://nip96.test/.well-known/nostr/nip96.json":
            return _Resp(200, {"api_url": "https://nip96.test/api/upload"})
        if url.startswith(("https://blossom.test/", "https://nip96.test/")):
            return _Resp(404, text="Not Found")
        raise ConnectionError(url)

    def post(self, url, data=None, files=None, headers=None, timeout=None, **_kw):
        self.calls.append(("POST", url, dict(headers or {})))
        if url == "https://nip96.test/api/upload":
            return _Resp(200, {"status": "success", "nip94_event": {"tags": [
                ["url", "https://cdn.nip96.test/file.png"], ["m", "image/png"],
                ["ox", "00" * 32], ["dim", "1x1"]]}})
        raise ConnectionError(url)
