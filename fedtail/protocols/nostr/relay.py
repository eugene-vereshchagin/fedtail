"""Relays (NIP-01): one WebSocket each, kept open while used, a question asked of
several at once and the answers gathered.

``Pool.query(filters, relays)`` sends a REQ to every relay named, takes the events until
each says EOSE (or the time is up), closes the subscription and gives the events back —
each one once, checked (its id, and its signature unless switched off), a deleted or
expired one left out by the caller. It blocks: the core runs its protocols in worker
threads (docs/en/dev/protocols.md). The connection reads in a thread of its own; a relay
silent for IDLE_S is closed, and opened again at the next question. No token, no key goes
to a relay: reading needs neither (NIP-42's authentication comes with stage N5).

NIP-11: ``info(url)`` — what a relay says of itself (its name, software, limits)."""

import itertools
import json
import logging
import threading
import time

from ..mastodon.stream import StreamError, WebSocket
from . import events

log = logging.getLogger(__name__)

IDLE_S = 300          # a relay asked nothing for this long: its connection closed
CONNECT_FAIL_S = 120  # a relay that couldn't be reached: not tried again for this long
MAX_EVENTS = 5000     # one question's answer at most (a relay that pours)
USER_AGENT = "fedtail"


class Relay:
    """One relay's connection: open on demand, a reader thread dispatching what comes
    to the subscriptions waiting for it."""

    def __init__(self, url, opener=None):
        self.url = url
        self._open = opener or (lambda u: WebSocket(u, {"User-Agent": USER_AGENT}, timeout=30))
        self.ws = None
        self.lock = threading.Lock()
        self.subs = {}  # sub id -> callback(message list)
        self.used = time.monotonic()
        self.failed_at = None
        self.notices = []

    def _ensure(self):
        with self.lock:
            if self.ws is not None:
                return self.ws
            if self.failed_at is not None and time.monotonic() - self.failed_at < CONNECT_FAIL_S:
                raise StreamError("recently unreachable")
            try:
                self.ws = self._open(self.url)
            except Exception as e:  # noqa: BLE001 — no answer, refused, TLS: said, skipped
                self.failed_at = time.monotonic()
                log.info("relay %s: %s: %s", self.url, type(e).__name__, e)
                raise StreamError(str(e)) from None
            self.failed_at = None
            threading.Thread(target=self._read, args=(self.ws,), daemon=True,
                             name="fedtail-relay").start()
            return self.ws

    def send(self, msg):
        ws = self._ensure()
        self.used = time.monotonic()
        try:
            ws.send(0x1, json.dumps(msg, separators=(",", ":")).encode())
        except OSError as e:
            self._drop(ws)
            raise StreamError(str(e)) from None

    def _read(self, ws):
        while True:
            try:
                op, data = ws.frame()
            except TimeoutError:
                if time.monotonic() - self.used > IDLE_S and not self.subs:
                    break
                try:
                    ws.send(0x9, b"")
                except OSError:
                    break
                continue
            except (StreamError, OSError, ValueError):
                break
            if op == 0x8:
                break
            if op != 0x1:
                continue
            try:
                msg = json.loads(data.decode("utf-8", "replace"))
            except ValueError:
                continue
            if not isinstance(msg, list) or not msg:
                continue
            if msg[0] == "NOTICE":
                self.notices = (self.notices + [str(msg[1:2])[:200]])[-5:]
                log.debug("relay %s notice: %s", self.url, str(msg[1:2])[:200])
                continue
            if len(msg) > 1:
                cb = self.subs.get(msg[1])
                if cb is not None:
                    cb(msg)
        self._drop(ws)

    def _drop(self, ws):
        with self.lock:
            if self.ws is ws:
                self.ws = None
        try:
            ws.close()
        except Exception:  # noqa: BLE001
            pass
        for cb in list(self.subs.values()):
            cb(["CLOSED", "", "connection lost"])

    def close(self):
        ws = self.ws
        if ws is not None:
            self._drop(ws)


class Pool:
    """The relays one client asks; checked events remembered by id (their signature
    checked once)."""

    def __init__(self, opener=None, verify=True, timeout=8.0):
        self.opener = opener
        self.verify = verify
        self.timeout = timeout
        self.relays = {}
        self.lock = threading.Lock()
        self._ids = itertools.count(1)
        self._checked = {}  # event id -> True (valid) / False
        self.asked = 0  # questions asked (for the log, the tests)

    def relay(self, url):
        with self.lock:
            r = self.relays.get(url)
            if r is None:
                r = self.relays[url] = Relay(url, self.opener)
            return r

    def ok(self, ev):
        """Is this event what it says (checked once, then remembered)."""
        eid = ev.get("id") if isinstance(ev, dict) else None
        if not isinstance(eid, str):
            return False
        got = self._checked.get(eid)
        if got is None:
            got = events.valid(ev, self.verify)
            if len(self._checked) > 50000:
                self._checked.clear()
            self._checked[eid] = got
            if not got:
                log.info("nostr: an event that isn't what it says, dropped (%s…)", eid[:12])
        return got

    def query(self, filters, relays, timeout=None, limit=MAX_EVENTS):
        """[event] — what the relays answer to these filters, each event once, checked.
        Relays that can't be reached are skipped; none answering is no error (an empty
        answer), every one failing to connect is (StreamError)."""
        relays = [u for u in dict.fromkeys(relays) if u]
        if not relays or not filters:
            return []
        self.asked += 1
        timeout = self.timeout if timeout is None else timeout
        sub = f"ft{next(self._ids)}"
        got, lock = {}, threading.Lock()
        pending = set()
        done = threading.Event()

        def on(url):
            def cb(msg):
                kind = msg[0]
                if kind == "EVENT" and len(msg) > 2 and isinstance(msg[2], dict):
                    ev = msg[2]
                    with lock:
                        if len(got) < limit and ev.get("id") not in got:
                            got[ev.get("id")] = (ev, url)
                    return
                if kind in ("EOSE", "CLOSED"):
                    with lock:
                        pending.discard(url)
                        if not pending:
                            done.set()
            return cb

        used, failed = [], []
        over = threading.Event()
        with lock:
            pending.update(relays)

        def ask(url):  # each relay in a thread of its own: one slow to connect holds none
            r = self.relay(url)
            r.subs[sub] = on(url)
            try:
                r.send(["REQ", sub, *filters])
                with lock:
                    late = over.is_set()
                    if not late:
                        used.append(r)
                if late:  # connected after the answer was taken: closed at once
                    r.subs.pop(sub, None)
                    r.send(["CLOSE", sub])
            except StreamError:
                r.subs.pop(sub, None)
                with lock:
                    failed.append(url)
                    pending.discard(url)
                    if not pending:
                        done.set()
        asking = [threading.Thread(target=ask, args=(u,), daemon=True,
                                   name="fedtail-relay-ask") for u in relays]
        for t in asking:
            t.start()
        done.wait(timeout)
        for t in asking:  # (a connection still being made: its own timeout ends it)
            t.join(0.01)
        if len(failed) == len(relays):
            raise StreamError("no relay could be reached")
        with lock:
            over.set()
            used = list(used)
        for r in used:
            r.subs.pop(sub, None)
            try:
                r.send(["CLOSE", sub])
            except StreamError:
                pass
        with lock:
            items = list(got.values())
        out = []
        for ev, url in items:
            if self.ok(ev):
                ev = dict(ev)
                ev["_relay"] = url
                out.append(ev)
        return out

    def close(self):
        for r in list(self.relays.values()):
            r.close()


def info(url, session=None, timeout=10):
    """NIP-11: what a relay says of itself ({} if nothing)."""
    import requests
    http = "https://" + url[6:] if url.startswith("wss://") else "http://" + url[5:]
    try:
        r = (session or requests).get(http, headers={"Accept": "application/nostr+json",
                                                     "User-Agent": USER_AGENT},
                                      timeout=timeout)
        got = r.json() if r.ok else {}
    except Exception as e:  # noqa: BLE001 — a relay without it
        log.debug("relay info %s: %s", url, e)
        return {}
    return got if isinstance(got, dict) else {}
