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
import socket
import threading
import time
from urllib.parse import urljoin, urlsplit

from ..mastodon.stream import StreamError, WebSocket, _ssl_context, _tunnel, proxy_for
from . import events

log = logging.getLogger(__name__)

IDLE_S = 300          # a relay asked nothing for this long: its connection closed
CONNECT_FAIL_S = 120  # a relay that couldn't be reached: not tried again for this long
INFO_MOST = 256 * 1024  # bytes of a relay's words of itself (NIP-11)
MAX_EVENTS = 5000     # one question's answer at most (a relay that pours)
AUTH_KIND = 22242     # NIP-42: signing in to a relay
GRACE_MIN_S = 1.5     # once one relay has answered, the others waited for so much more
#                       (or as long again as it took): one silent relay holds no question
#                       until the timeout (8 s a question, 22 s a first Home, 17.12)
RELAYS_MOST = 200     # connections remembered: past that the longest unused is let go
FRAME_MOST = 4 * 1024 * 1024  # bytes of one message: relays themselves take events far smaller
USER_AGENT = "fedtail"


class Relay:
    """One relay's connection: open on demand, a reader thread dispatching what comes
    to the subscriptions waiting for it."""

    def __init__(self, url, opener=None, public=lambda: False):
        """public: → is it a stranger's word (a hint in a post): public addresses only."""
        self.url = url
        self._open = opener or (lambda u: WebSocket(u, {"User-Agent": USER_AGENT}, timeout=30,
                                                    most=FRAME_MOST, public=public()))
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

    def hang_up(self, sub):
        """A subscription is over: its CLOSE goes if the connection is open — asked and
        done, neither a connection being made nor a relay that reads nothing is waited for."""
        self.subs.pop(sub, None)
        ws = self.ws
        if ws is None:
            return

        def go():
            try:
                ws.send(0x1, json.dumps(["CLOSE", sub], separators=(",", ":")).encode())
            except OSError:
                self._drop(ws)
        threading.Thread(target=go, daemon=True, name="fedtail-relay-close").start()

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
            except (ValueError, RecursionError):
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
            if len(msg) > 1 and isinstance(msg[1], str):
                cb = self.subs.get(msg[1])
                if cb is not None:
                    try:
                        cb(msg)
                    except Exception:  # noqa: BLE001 — a frame can't end the reading
                        log.exception("relay %s: a frame not taken", self.url)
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


CLAIMS = 3  # signatures looked at for one event of one relay: an honest one gives one
BAD_MOST = 20  # badly signed events of one relay in one answer: the rest isn't looked at
#                (each check costs a millisecond or two; an honest relay has none)
ANSWER_MOST = 32 * 1024 * 1024  # bytes, about, one relay's answer may take (events.weight)
WATCHED = 5000  # ids a watch remembers: an event given again isn't told again


def _asked(filters):
    """How many events these filters ask for at most; None: they don't say."""
    n = 0
    for f in filters:
        most = f.get("limit", len(f["ids"]) if "ids" in f else None)
        if most is None:
            return None
        n += most
    return n


class Pool:
    """The relays one client asks; checked events remembered by id and signature (the
    signature checked once)."""

    def __init__(self, opener=None, verify=True, timeout=8.0):
        self.opener = opener
        self.verify = verify
        self.timeout = timeout
        self.relays = {}
        self.lock = threading.Lock()
        self._ids = itertools.count(1)
        self._checked = {}  # (event id, signature) -> True (valid) / False
        self.asked = 0  # questions asked (for the log, the tests)
        # NIP-42: signs an unsigned event (kind 22242) as my account; None — I never
        # sign in to a relay (no key, or nostr.relay_auth off)
        self.authenticator = None
        self.me = lambda: None  # → whose account it is (a public key): too_far
        # → is this relay the reader's own choice: one that isn't may only be at a public
        # address. None: all are (a pool nobody else's words reach)
        self.own = None
        self.mine = set()  # relays the reader gave besides the settings: a signer's, a wallet's

    def relay(self, url):
        with self.lock:
            r = self.relays.get(url)
            if r is None:
                if len(self.relays) >= RELAYS_MOST:  # strangers' posts name any number
                    idle = [x for x in self.relays.values() if not x.subs]
                    for old in sorted(idle, key=lambda x: x.used)[:RELAYS_MOST // 10]:
                        self.relays.pop(old.url, None)
                        threading.Thread(target=old.close, daemon=True,
                                         name="fedtail-relay-close").start()
                r = self.relays[url] = Relay(url, self.opener, lambda: self.own is not None
                                             and url not in self.mine and not self.own(url))
            r.used = time.monotonic()
            return r

    def too_far(self, ev):
        """Dated ahead of any honest clock (events.ahead) — unless it is a list of mine:
        made on a device with a wrong clock, it is still the one to build on."""
        return events.ahead(ev) and not (events.kept_kind(ev["kind"])
                                         and ev["pubkey"] == self.me())

    def ok(self, ev):
        """Is this event what it says. The hash is made every time — an id is only a claim,
        anyone's words can come under it; the signature (slow) is checked once."""
        if not events.id_ok(ev):
            return False
        eid = ev["id"]
        key = (eid, ev["sig"])  # (the id is the hash of all the rest, the author too)
        got = self._checked.get(key)
        if got is None:
            got = events.valid(ev, self.verify)
            if len(self._checked) > 50000:
                self._checked.clear()
            self._checked[key] = got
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
              patient=False, raw=None):
        """[event] — what the relays answer to these filters, each event once, checked.
        Relays that can't be reached are skipped; none answering is no error (an empty
        answer), every one failing to connect is (StreamError). answered: a list the
        relays that said all they hold (EOSE) are put in; patient: every relay waited for
        (up to the timeout), not only a short while after the first one's answer — what
        a replaceable event of mine is built anew on must not miss the newest version.
        raw: a dict told what each relay sent, {relay: (how many events, the oldest's
        date)} — those dropped here as badly signed or of the future too."""
        relays = [u for u in dict.fromkeys(relays) if u]
        if not relays or not filters:
            return []
        self.asked += 1
        timeout = self.timeout if timeout is None else timeout
        sub = f"ft{next(self._ids)}"
        got, lock = {}, threading.Lock()  # {relay: {(id, signature): event}}: each its own
        size = {}  # {relay: characters}
        most = _asked(filters)
        most = limit if most is None else min(limit, most)  # ids; each may be claimed thrice
        limit = min(limit, most * CLAIMS)
        claims = {}  # {relay: {id: signatures given for it}}: a flood of bad ones is cut
        pending = set()
        done = threading.Event()
        first = []  # when the first relay said EOSE
        retried = set()

        def count(url, ev):
            if raw is not None and not over.is_set():
                n, oldest = raw.get(url, (0, ev["created_at"]))
                raw[url] = (n + 1, min(oldest, ev["created_at"]))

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
                    if not events.id_ok(ev):  # it would hide the real one under its id
                        log.info("nostr: an event that isn't what it says, dropped (%s)", url)
                        return
                    if not events.matches(ev, filters):
                        log.info("nostr: an event nobody asked for, dropped (%s)", url)
                        return
                    if self.too_far(ev):
                        log.info("nostr: an event of the future, dropped (%s)", url)
                        with lock:
                            count(url, ev)
                        return
                    ev = events.bare(ev)
                    key = (ev["id"], ev["sig"])  # (one badly signed hides none either)
                    with lock:
                        mine = got.setdefault(url, {})
                        n = claims.setdefault(url, {})
                        big = size.get(url, 0) + events.weight(ev)
                        if len(mine) < limit and key not in mine and big <= ANSWER_MOST \
                                and n.get(key[0], 0) < CLAIMS \
                                and (key[0] in n or len(n) < most):
                            mine[key] = ev
                            size[url] = big
                            n[key[0]] = n.get(key[0], 0) + 1
                            count(url, ev)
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
                    r.hang_up(sub)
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
            r.hang_up(sub)
        with lock:
            items = [(ev, url) for url in relays for ev in got.get(url, {}).values()]
        out, seen, bad = [], set(), {}
        for ev, url in items:
            if ev["id"] in seen or bad.get(url, 0) >= BAD_MOST:
                continue
            if not self.ok(ev):
                bad[url] = bad.get(url, 0) + 1
            else:
                seen.add(ev["id"])
                out.append(dict(ev, _relay=url))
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
        self.lost = {}    # url -> since when nothing was heard from it (unix time)
        self.caught = set()  # relays that said all they held (EOSE): lost from then on only
        self.asking = set()  # relays being connected to, a thread each
        self.bad = {}     # url -> badly signed events it gave: past BAD_MOST, not looked at
        self.told = {}    # {event id: True}, the last WATCHED told (on_event)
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
                if self.bad.get(url, 0) >= BAD_MOST or not events.well_formed(ev) or \
                        not events.matches(ev, self.filters) or self.pool.too_far(ev):
                    return
                ev = events.bare(ev)
                with self.lock:
                    if ev["id"] in self.told:
                        return
                if self.pool.ok(ev):
                    with self.lock:
                        if ev["id"] in self.told:  # (another relay gave it meanwhile)
                            return
                        self.told[ev["id"]] = True
                        if len(self.told) > WATCHED:
                            self.told.pop(next(iter(self.told)))
                    try:
                        self.on_event(dict(ev, _relay=url))
                    except Exception:  # noqa: BLE001 — the listener's trouble, not the relay's
                        log.exception("nostr watch: on_event")
                else:
                    self.bad[url] = self.bad.get(url, 0) + 1
            elif msg[0] == "EOSE":
                with self.lock:
                    self.caught.add(url)
                    self.lost.pop(url, None)
            elif msg[0] == "CLOSED":
                with self.lock:
                    if self.pool._wants_auth(msg, 2):
                        self.auth.add(url)
                    r = self.active.pop(url, None)
                    if r is not None:
                        r.subs.pop(self.sub, None)
                        if url in self.caught:  # (else what was missed still is)
                            self.caught.discard(url)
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
        self.bad.pop(url, None)
        r.subs[self.sub] = self._cb(url)
        with self.lock:  # before it is asked: a relay may close it at once
            self.active[url] = r
        try:
            r.send(["REQ", self.sub, *filters])
        except StreamError:
            r.subs.pop(self.sub, None)
            with self.lock:
                self.active.pop(url, None)
        if self.done.is_set():  # stopped while it was being connected to
            r.hang_up(self.sub)

    def _ask(self, url):
        try:
            self._subscribe(url)
        finally:
            with self.lock:
                self.asking.discard(url)

    def _run(self):
        while not self.done.is_set():
            with self.lock:
                want = [u for u in self.relays
                        if u not in self.active and u not in self.asking]
                self.asking.update(want)
            for url in want:  # each in a thread of its own: a slow one holds no other
                threading.Thread(target=self._ask, args=(url,), daemon=True,
                                 name="fedtail-watch-ask").start()
            self.done.wait(self.RETRY_S)

    def stop(self):
        self.done.set()
        with self.lock:
            active, self.active = dict(self.active), {}
        for r in active.values():
            r.hang_up(self.sub)


def info(url, timeout=10):
    """NIP-11: what a relay says of itself ({} if nothing, or no end of it). Read from the
    socket itself: every byte that comes counts, the headers' and the chunks' own too, and
    timeout is for all of it — an HTTP library waits and gathers on where it finds no end.
    A redirect is followed within the relay's own host."""
    end = time.monotonic() + timeout
    try:
        u = urlsplit(url)
        u = u._replace(scheme="https" if u.scheme == "wss" else "http")
        for _n in range(4):
            status, said, body = _http_get(u, end)
            if status not in ("301", "302", "307", "308"):
                break
            to = urlsplit(urljoin(u.geturl(), said.get("location", "")))
            if to.hostname != u.hostname or to.scheme not in ("http", "https") or \
                    (u.scheme, to.scheme) == ("https", "http"):
                raise StreamError("sent elsewhere")
            u = to
        got = json.loads(body) if status == "200" and body else {}
    except Exception as e:  # noqa: BLE001 — a relay without it
        log.debug("relay info %s: %s", url, e)
        return {}
    return got if isinstance(got, dict) else {}


def _connect(host, port, end):
    """A connection made before `end`, whatever number of addresses the name has."""
    last = None
    there = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for i, (family, kind, proto, _name, at) in enumerate(there):
        left = end - time.monotonic()
        if left <= 0:
            break
        s = socket.socket(family, kind, proto)
        try:
            s.settimeout(left / (len(there) - i))
            s.connect(at)
            return s
        except OSError as e:
            s.close()
            last = e
    raise last or TimeoutError("not connected in time")


def _http_get(u, end):
    """GET of an http(s) address, over before `end` → (status, headers, body)."""
    secure = u.scheme == "https"
    port, socks = u.port or (443 if secure else 80), []

    def cut():
        for s in socks:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
    timer = threading.Timer(max(0.0, end - time.monotonic()), cut)
    timer.daemon = True
    timer.start()
    try:
        proxy = proxy_for("wss" if secure else "ws", u.hostname)
        s = _tunnel(proxy, u.hostname, port, max(0.1, end - time.monotonic())) if proxy \
            else _connect(u.hostname, port, end)
        socks.append(s)
        s.settimeout(max(0.1, end - time.monotonic()))
        if secure:
            s = _ssl_context().wrap_socket(s, server_hostname=u.hostname)
            socks[:] = [s]
        host = f"[{u.hostname}]" if ":" in u.hostname else u.hostname
        host += f":{u.port}" if u.port else ""
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        s.sendall((f"GET {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n"
                   f"Accept: application/nostr+json\r\nAccept-Encoding: identity\r\n"
                   f"User-Agent: {USER_AGENT}\r\n\r\n").encode())
        data = bytearray()
        while (got := _http_answer(data)) is None:
            left = end - time.monotonic()
            if left <= 0 or len(data) > INFO_MOST:
                raise StreamError("no end of it")
            s.settimeout(left)
            chunk = s.recv(16384)
            if not chunk:
                return _http_answer(data, ended=True) or ("", {}, b"")
            data += chunk
        return got
    finally:
        timer.cancel()
        for x in socks:
            x.close()


def _http_answer(data, ended=False):
    """An HTTP/1.1 answer once it is whole → (status, headers, body); None — more is to
    come, or it ended before its end."""
    body = bytes(data)
    while True:
        head, found, body = body.partition(b"\r\n\r\n")
        if not found:
            return None
        lines = head.decode("latin-1").split("\r\n")
        status = (lines[0].split(" ") + [""])[1]
        if not status.startswith("1"):  # (1xx: the answer itself comes after)
            break
    said = {k.strip().lower(): v.strip() for k, _s, v in (x.partition(":") for x in lines[1:])}
    if status != "200":
        return status, said, b""
    if said.get("transfer-encoding", "").lower() == "chunked":
        out, at = b"", 0
        while True:
            line = body.find(b"\r\n", at)
            if line < 0:
                return None
            size = int(body[at:line].split(b";")[0], 16)
            if size <= 0:
                return status, said, out
            if len(body) < line + 2 + size + 2:
                return None
            out += body[line + 2:line + 2 + size]
            at = line + 2 + size + 2
    if said.get("content-length", "").isdigit():
        size = int(said["content-length"])
        return (status, said, body[:size]) if len(body) >= size else None
    return (status, said, body) if ended else None
