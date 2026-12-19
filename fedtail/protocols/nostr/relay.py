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
AUTH_KIND = 22242     # NIP-42: signing in to a relay
GRACE_MIN_S = 1.5     # once one relay has answered, the others waited for so much more
#                       (or as long again as it took): one silent relay holds no question
#                       until the timeout (8 s a question, 22 s a first Home, 17.12)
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
        self.challenge = None  # NIP-42: what the relay asked to be signed, if it did
        self.authed = False
        self.auth_lock = threading.Lock()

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
            if msg[0] == "AUTH" and len(msg) > 1 and isinstance(msg[1], str):
                self.challenge, self.authed = msg[1][:256], False  # signed when it says so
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
                self.challenge, self.authed = None, False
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
        # NIP-42: signs an unsigned event (kind 22242) as my account; None — I never
        # sign in to a relay (no key, or nostr.relay_auth off)
        self.authenticator = None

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

    def authenticate(self, r, timeout=None):
        """Sign in to a relay that asked (NIP-42: kind 22242 naming it and its
        challenge) → did it take it. Only when it refused something for want of it."""
        sign = self.authenticator
        if sign is None:
            return False
        timeout = self.timeout if timeout is None else timeout
        with r.auth_lock:
            if r.authed:
                return True
            end = time.monotonic() + min(2.0, timeout)
            while r.challenge is None and time.monotonic() < end:
                time.sleep(0.05)  # (the challenge may come a moment after the refusal)
            if r.challenge is None:
                return False
            try:
                ev = sign({"kind": AUTH_KIND, "content": "", "created_at": int(time.time()),
                           "tags": [["relay", r.url], ["challenge", r.challenge]]})
            except Exception as e:  # noqa: BLE001 — a signer that refused: not signed in
                log.info("relay %s: not signed in: %s", r.url, e)
                return False
            came, said = threading.Event(), []

            def cb(msg):
                if msg[0] == "OK" and len(msg) > 2:
                    said.append(bool(msg[2]))
                    came.set()
                elif msg[0] == "CLOSED":
                    came.set()
            r.subs[ev["id"]] = cb
            try:
                r.send(["AUTH", ev])
                came.wait(timeout)
            except StreamError:
                return False
            finally:
                r.subs.pop(ev["id"], None)
            r.authed = bool(said and said[0])
            log.info("relay %s: signed in (NIP-42): %s", r.url, r.authed)
            return r.authed

    @staticmethod
    def _wants_auth(msg, at):
        return len(msg) > at and str(msg[at]).startswith("auth-required")

    def query(self, filters, relays, timeout=None, limit=MAX_EVENTS, answered=None,
              patient=False):
        """[event] — what the relays answer to these filters, each event once, checked.
        Relays that can't be reached are skipped; none answering is no error (an empty
        answer), every one failing to connect is (StreamError). answered: a list the
        relays that said all they hold (EOSE) are put in; patient: every relay waited for
        (up to the timeout), not only a short while after the first one's answer — what
        a replaceable event of mine is built anew on must not miss the newest version."""
        relays = [u for u in dict.fromkeys(relays) if u]
        if not relays or not filters:
            return []
        self.asked += 1
        timeout = self.timeout if timeout is None else timeout
        sub = f"ft{next(self._ids)}"
        got, lock = {}, threading.Lock()
        pending = set()
        done = threading.Event()
        first = []  # when the first relay said EOSE
        retried = set()

        def again(url):  # NIP-42: signed in, the question asked once more
            r = self.relay(url)
            if self.authenticate(r) and not over.is_set():
                r.subs[sub] = on(url)
                try:
                    r.send(["REQ", sub, *filters])
                    return
                except StreamError:
                    pass
            with lock:
                pending.discard(url)
                if not pending:
                    done.set()

        def on(url):
            def cb(msg):
                kind = msg[0]
                if kind == "CLOSED" and self._wants_auth(msg, 2) and url not in retried \
                        and self.authenticator is not None:
                    retried.add(url)
                    threading.Thread(target=again, args=(url,), daemon=True,
                                     name="fedtail-relay-auth").start()
                    return
                if kind == "EVENT" and len(msg) > 2 and isinstance(msg[2], dict):
                    ev = msg[2]
                    with lock:
                        if len(got) < limit and ev.get("id") not in got:
                            got[ev.get("id")] = (ev, url)
                    return
                if kind in ("EOSE", "CLOSED"):
                    with lock:
                        if kind == "EOSE" and answered is not None and not over.is_set():
                            answered.append(url)
                        if kind == "EOSE" and not first and not patient:
                            first.append(time.monotonic())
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
        start = time.monotonic()
        for t in asking:
            t.start()
        end = start + timeout
        while not done.is_set():
            with lock:
                if first:
                    end = min(end, first[0] + max(GRACE_MIN_S, first[0] - start))
            left = end - time.monotonic()
            if left <= 0:
                break
            done.wait(min(left, 0.1))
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

    def publish(self, ev, relays, timeout=None):
        """Send a signed event to these relays → {url: (accepted, the relay's words)}.
        Waits for each one's OK (NIP-01) — after the first acceptance only GRACE_MIN_S
        more, or the timeout; a relay that said nothing is (False, "no answer")."""
        relays = [u for u in dict.fromkeys(relays) if u]
        timeout = self.timeout if timeout is None else timeout
        said, lock, done = {}, threading.Lock(), threading.Event()
        first = []
        retried = set()

        def again(url):  # NIP-42: signed in, the event sent once more
            r = self.relay(url)
            if self.authenticate(r):
                try:
                    r.send(["EVENT", ev])
                    return
                except StreamError:
                    pass
            with lock:
                said.setdefault(url, (False, "auth-required: not signed in"))
                if len(said) == len(relays):
                    done.set()

        def on(url):
            def cb(msg):
                if msg[0] == "OK" and len(msg) > 2 and not msg[2] and \
                        self._wants_auth(msg, 3) and url not in retried and \
                        self.authenticator is not None:
                    retried.add(url)
                    threading.Thread(target=again, args=(url,), daemon=True,
                                     name="fedtail-relay-auth").start()
                    return
                if msg[0] == "OK" and len(msg) > 2:
                    with lock:
                        said[url] = (bool(msg[2]), str(msg[3] if len(msg) > 3 else "")[:200])
                        if msg[2] and not first:
                            first.append(time.monotonic())
                        if len(said) == len(relays):
                            done.set()
                elif msg[0] == "CLOSED":
                    with lock:
                        said.setdefault(url, (False, "connection lost"))
                        if len(said) == len(relays):
                            done.set()
            return cb

        def send(url):
            r = self.relay(url)
            r.subs[ev["id"]] = on(url)
            try:
                r.send(["EVENT", ev])
            except StreamError as e:
                with lock:
                    said[url] = (False, str(e)[:200])
                    if len(said) == len(relays):
                        done.set()
        start = time.monotonic()
        for u in relays:
            threading.Thread(target=send, args=(u,), daemon=True,
                             name="fedtail-relay-publish").start()
        end = start + timeout
        while not done.is_set():
            with lock:
                if first:
                    end = min(end, first[0] + GRACE_MIN_S)
            left = end - time.monotonic()
            if left <= 0:
                break
            done.wait(min(left, 0.1))
        for u in relays:
            self.relay(u).subs.pop(ev["id"], None)
        with lock:
            return {u: said.get(u, (False, "no answer")) for u in relays}

    def watch(self, filters, relays, on_event):
        """A subscription kept open (Watch, not started yet)."""
        return Watch(self, filters, relays, on_event)

    def close(self):
        for r in list(self.relays.values()):
            r.close()


class Watch:
    """A subscription kept open on several relays (the live stream): every new event
    that comes, checked, goes to on_event(event); a relay that drops or closes it is
    subscribed again after RETRY_S, asking from a minute before it was lost."""

    RETRY_S = 60

    def __init__(self, pool, filters, relays, on_event):
        self.pool, self.filters, self.on_event = pool, filters, on_event
        self.relays = [u for u in dict.fromkeys(relays) if u]
        self.sub = f"ftw{next(pool._ids)}"
        self.active = {}  # url -> Relay subscribed
        self.lost = {}    # url -> when its subscription ended (unix time)
        self.auth = set()  # relays that closed it for want of signing in (NIP-42)
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.thread = None

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True, name="fedtail-watch")
        self.thread.start()
        return self

    def _cb(self, url):
        def cb(msg):
            if msg[0] == "EVENT" and len(msg) > 2 and isinstance(msg[2], dict):
                ev = msg[2]
                if self.pool.ok(ev):
                    try:
                        self.on_event(dict(ev, _relay=url))
                    except Exception:  # noqa: BLE001 — the listener's trouble, not the relay's
                        log.exception("nostr watch: on_event")
            elif msg[0] == "CLOSED":
                with self.lock:
                    if self.pool._wants_auth(msg, 2):
                        self.auth.add(url)
                    r = self.active.pop(url, None)
                    if r is not None:
                        r.subs.pop(self.sub, None)
                        self.lost[url] = time.time()
        return cb

    def _subscribe(self, url):
        r = self.pool.relay(url)
        filters = [dict(f) for f in self.filters]
        since = self.lost.get(url)
        if since is not None:  # what came while it was away
            for f in filters:
                if "since" in f:
                    f["since"] = max(f["since"], int(since) - 60)
        if url in self.auth and self.pool.authenticate(r):  # NIP-42: signed in first
            self.auth.discard(url)
        r.subs[self.sub] = self._cb(url)
        try:
            r.send(["REQ", self.sub, *filters])
        except StreamError:
            r.subs.pop(self.sub, None)
            return
        with self.lock:
            self.active[url] = r

    def _run(self):
        while not self.done.is_set():
            with self.lock:
                want = [u for u in self.relays if u not in self.active]
            for url in want:
                if self.done.is_set():
                    break
                self._subscribe(url)
            self.done.wait(self.RETRY_S)

    def stop(self):
        self.done.set()
        with self.lock:
            active, self.active = dict(self.active), {}
        for r in active.values():
            r.subs.pop(self.sub, None)
            try:
                r.send(["CLOSE", self.sub])
            except StreamError:
                pass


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
