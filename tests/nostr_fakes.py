"""In-memory Nostr relays for the tests: signed events kept per relay, NIP-01 filters
answered as a relay would (newest first, limit), every question noted."""

import threading

from fedtail.protocols.nostr import events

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
        self.lock = threading.Lock()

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

    def query(self, filters, relays, timeout=None, limit=5000):
        with self.lock:
            self.asked.append((list(relays), [dict(f) for f in filters]))
            seen, out = set(), []
            for f in filters:
                got = []
                for r in relays:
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
        return [dict(ev, _relay=r) for ev, r in out if self.ok(ev)]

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
