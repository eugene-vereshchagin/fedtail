"""The server's live stream (poll.stream): something new → poll now, not in 90 s.

The stream only wakes the poller; what arrives is still fetched by the poll, so
nothing is lost when the stream drops (a laptop asleep, a proxy cutting long
connections) — it reconnects, and meanwhile polling goes on as before.

A minimal WebSocket client (RFC 6455) on the standard library: GoToSocial streams
over WebSocket only, Mastodon over both; no extra dependency for one feature.
The token goes in the Authorization header of the handshake — never into the URL,
never into the log.
"""

import base64
import hashlib
import json
import logging
import os
import socket
import ssl
import struct
import threading
import time
from urllib.parse import urlsplit

from ...core import remote

log = logging.getLogger(__name__)

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"  # RFC 6455 §1.3
WAKE_ON = {"update", "notification", "status.update", "conversation", "announcement"}
# events that say a post changed in place (its id in the payload), not something new
CHANGES = {"emoji_reaction"}
IDLE_PING = 60  # no frame for this long: ping; twice in a row: reconnect
BACKOFF = (5, 15, 30, 60, 120, 300)


def changed_post(payload):
    """The post an event about a change names (status_id in its JSON payload), or ""."""
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            return ""
    sid = payload.get("status_id") if isinstance(payload, dict) else None
    return str(sid) if isinstance(sid, (str, int)) and str(sid) else ""


def told_post(payload):
    """(id, created_at) of the post an "update" brings whole in its payload — of the
    boost, when it is one: the id a home timeline lists it by. None: not one."""
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            return None
    if not isinstance(payload, dict):
        return None
    sid, created = payload.get("id"), payload.get("created_at")
    if not isinstance(sid, (str, int)) or not str(sid) or not isinstance(created, str):
        return None
    return str(sid), created


HANDSHAKE_S = 15  # seconds for the whole answer to the upgrade
FRAME_MOST = 16 * 1024 * 1024  # bytes of one message, whole or in pieces


class StreamError(Exception):
    pass


def _ssl_context():
    import os
    bundle = os.environ.get("REQUESTS_CA_BUNDLE") or os.environ.get("SSL_CERT_FILE")
    if bundle and os.path.isfile(bundle):  # the same roots requests is given
        return ssl.create_default_context(cafile=bundle)
    try:
        import certifi  # requests brings it; the same roots as every other request
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def same_site(url, server):
    """The stream the server announces is its own: the same host, one under it
    (streaming.example.org for example.org) or a sibling (example.org's streaming and
    social hosts). Anything else gets no token."""
    a = (urlsplit(url if "://" in url else "x://" + url).hostname or "").lower()
    b = (urlsplit(server).hostname or "").lower()
    if not a or not b:
        return False
    if a == b or a.endswith("." + b):
        return True
    pa, pb = a.split(".", 1)[-1], b.split(".", 1)[-1]
    return pa == pb and "." in pa


def proxy_for(scheme, host):
    """The proxy the rest of fedtail goes through for this host (requests honours
    HTTPS_PROXY / ALL_PROXY / NO_PROXY, and on Windows the system's setting): the
    stream must not go around it straight from this IP. None: no proxy."""
    import urllib.request
    try:
        if urllib.request.proxy_bypass(host):
            return None
    except OSError:
        pass
    found = urllib.request.getproxies()
    return found.get("https" if scheme == "wss" else "http") or found.get("all") or None


def _tunnel(proxy, host, port, timeout=HANDSHAKE_S):
    """A connection to host:port through an HTTP proxy (CONNECT), made in timeout. A SOCKS proxy the
    standard library can't speak: no stream then (polling goes on, through it)."""
    from urllib.parse import unquote
    p = urlsplit(proxy if "://" in proxy else "http://" + proxy)
    if p.scheme not in ("http", "https"):
        raise StreamError(f"{p.scheme} proxy: the stream can't go through it")
    end = time.monotonic() + timeout
    raw = socket.create_connection((p.hostname, p.port or (443 if p.scheme == "https"
                                                           else 80)), timeout=timeout)
    try:
        if p.scheme == "https":
            raw = _ssl_context().wrap_socket(raw, server_hostname=p.hostname)
        lines = [f"CONNECT {host}:{port} HTTP/1.1", f"Host: {host}:{port}"]
        if p.username is not None:
            cred = f"{unquote(p.username)}:{unquote(p.password or '')}".encode()
            lines.append("Proxy-Authorization: Basic " + base64.b64encode(cred).decode())
        raw.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            left = end - time.monotonic()
            if left <= 0:
                raise StreamError("proxy: too slow")
            raw.settimeout(left)
            chunk = raw.recv(4096)
            if not chunk or len(head) > 16384:
                raise StreamError("proxy: no answer to CONNECT")
            head += chunk
        status = head.split(b"\r\n", 1)[0].decode("latin-1")
        if " 200 " not in status + " ":
            raise StreamError(f"proxy refused: {status[:60]}")
        raw.settimeout(HANDSHAKE_S)
    except BaseException:
        raw.close()
        raise
    return raw


class WebSocket:
    most = None  # bytes of one message at most (None: FRAME_MOST)

    def __init__(self, url, headers, timeout=IDLE_PING, most=None, public=False):
        """public: an address a stranger gave — never one of this machine or its network
        (core.remote's rule)."""
        self.most = most
        u = urlsplit(url)
        if u.scheme not in ("ws", "wss"):
            raise StreamError(f"not a websocket url: {u.scheme}")
        port = u.port or (443 if u.scheme == "wss" else 80)
        proxy = proxy_for(u.scheme, u.hostname)
        raw = remote.connect_public(u.hostname or "", port, 15, bool(proxy)) if public else None
        if raw is None:
            raw = _tunnel(proxy, u.hostname, port) if proxy else \
                socket.create_connection((u.hostname, port), timeout=15)
        if u.scheme == "wss":
            raw = _ssl_context().wrap_socket(raw, server_hostname=u.hostname)
        self.sock = raw
        self.buf = b""
        self._send_lock = threading.Lock()
        try:
            self._handshake(u, headers, timeout)
        except BaseException:
            raw.close()
            raise

    def _handshake(self, u, headers, timeout):
        key = base64.b64encode(os.urandom(16)).decode()
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        host = u.hostname + (f":{u.port}" if u.port else "")
        lines = [f"GET {path} HTTP/1.1", f"Host: {host}", "Upgrade: websocket",
                 "Connection: Upgrade", f"Sec-WebSocket-Key: {key}",
                 "Sec-WebSocket-Version: 13"]
        lines += [f"{k}: {v}" for k, v in headers.items()]
        self.sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        head = self._read_until(b"\r\n\r\n").decode("latin-1")
        status = head.split("\r\n", 1)[0]
        if " 101 " not in status + " ":
            raise StreamError(f"handshake refused: {status[:80]}")
        want = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        got = {k.strip().lower(): v.strip() for k, _s, v in
               (line.partition(":") for line in head.split("\r\n")[1:]) if k}
        if got.get("sec-websocket-accept") != want:
            # Some servers' front proxies (a CDN before mastodon.social's streaming) answer
            # with an accept of their own. The 101 says the upgrade happened; if the stream
            # isn't really one, the first frame fails and the poll carries on as before.
            log.info("stream handshake: Sec-WebSocket-Accept %r, expected %r (server %s) — "
                     "going on", got.get("sec-websocket-accept"), want,
                     got.get("server") or got.get("via") or "?")
        self.sock.settimeout(timeout)

    def _read_until(self, end):
        until = time.monotonic() + HANDSHAKE_S  # all of it: not so long for every byte
        while end not in self.buf:
            left = until - time.monotonic()
            if left <= 0:
                raise StreamError("handshake too slow")
            self.sock.settimeout(left)
            chunk = self.sock.recv(4096)
            if not chunk:
                raise StreamError("closed during handshake")
            self.buf += chunk
            if len(self.buf) > 65536:
                raise StreamError("handshake too long")
        head, _s, self.buf = self.buf.partition(end)
        return head

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise StreamError("closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    @staticmethod
    def _framed(opcode, payload=b""):
        """A client frame: always masked (RFC 6455 §5.3)."""
        mask = os.urandom(4)
        n = len(payload)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack("!H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack("!Q", n)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        return head + mask + body

    def send(self, opcode, payload=b""):
        data = self._framed(opcode, payload)
        with self._send_lock:
            self.sock.sendall(data)

    def frame(self):
        """(opcode, payload) of the next whole message; pings answered on the way."""
        parts, first, size = [], None, 0
        while True:
            b0, b1 = self._read(2)  # a timeout here: just quiet, the caller pings
            try:
                opcode, data, fin = self._rest(b0, b1)
            except TimeoutError:  # in the middle of a frame: the connection is gone
                raise StreamError("stalled mid-frame") from None
            if opcode == 0x9:  # ping
                if len(data) > 125:  # RFC 6455 §5.5
                    raise StreamError("ping too big")
                self.send(0xA, data)
                continue
            if opcode in (0xA, 0x8):  # pong, close
                return opcode, data
            if first is None:
                first = opcode
            parts.append(data)
            size += len(data) + 64  # (an empty piece takes room too)
            if size > (self.most or FRAME_MOST) + 64:
                raise StreamError("message too big")
            if fin:
                return first, b"".join(parts)

    def _rest(self, b0, b1):
        fin, opcode = b0 & 0x80, b0 & 0x0F
        n = b1 & 0x7F
        if n == 126:
            n = struct.unpack("!H", self._read(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", self._read(8))[0]
        if n > (self.most or FRAME_MOST):
            raise StreamError("frame too big")
        mask = self._read(4) if b1 & 0x80 else None
        data = self._read(n)
        if mask:
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        return opcode, data, fin

    def close(self):
        """Closed politely when nothing is being sent; never waiting for the other side:
        one that reads nothing would hold it for as long as its buffers are full."""
        if self._send_lock.acquire(timeout=0.2):
            try:
                self.sock.settimeout(1)
                self.sock.sendall(self._framed(0x8, struct.pack("!H", 1000)))
            except (OSError, ValueError):
                pass
            finally:
                self._send_lock.release()
        try:
            self.sock.shutdown(socket.SHUT_RDWR)  # wakes a thread still sending or reading
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


class Stream(threading.Thread):
    """Keeps a stream open while running; on_event(name) for each event that arrives."""

    def __init__(self, base, token, on_event, streams=("user",), user_agent="fedtail",
                 on_change=None, on_post=None):
        """base: the streaming server (wss://host); streams: the first goes in the url
        (?stream=user, what every server understands), the rest are subscribed to.
        on_change(status_id): a post changed in place, said by the event itself (an emoji
        reaction: GtS++'s, Fedibird's emoji_reaction) — the poll would never notice.
        on_post(id, created_at): a post the home timeline got, said before on_event."""
        super().__init__(name="fedtail-stream", daemon=True)
        self.url = base.rstrip("/") + f"/api/v1/streaming?stream={streams[0]}"
        self.token, self.on_event, self.on_change = token, on_event, on_change
        self.on_post = on_post
        self.streams = streams
        self.user_agent = user_agent
        self.stop_event = threading.Event()
        self.ws = None
        self.connected = threading.Event()
        self.failures = 0
        # for the federation status: since when open, how often it dropped, why last
        self.opened_at = None    # time.time() of the last successful open
        self.last_event_at = None
        self.drops = 0
        self.last_error = ""

    def stop(self):
        self.stop_event.set()
        ws = self.ws
        if ws is not None:
            ws.close()

    def run(self):
        host = urlsplit(self.url).hostname
        while not self.stop_event.is_set():
            try:
                self._session()
            except (OSError, StreamError, ValueError) as e:
                if self.stop_event.is_set():
                    return
                self.failures += 1
                self.drops += 1
                self.last_error = f"{e.__class__.__name__}: {str(e)[:80]}"
                log.info("stream %s: %s (%s), again in %d s", host, e.__class__.__name__,
                         str(e)[:120], BACKOFF[min(self.failures, len(BACKOFF)) - 1])
            finally:
                self.connected.clear()
                if self.ws is not None:
                    self.ws.close()
                    self.ws = None
            self.stop_event.wait(BACKOFF[min(max(self.failures, 1), len(BACKOFF)) - 1])

    def _session(self):
        # GoToSocial reads the token from Sec-WebSocket-Protocol, Mastodon from either
        self.ws = WebSocket(self.url, {"Authorization": f"Bearer {self.token}",
                                       "Sec-WebSocket-Protocol": self.token,
                                       "User-Agent": self.user_agent})
        for name in self.streams[1:]:  # the first is in the url already
            self.ws.send(0x1, json.dumps({"type": "subscribe", "stream": name}).encode())
        self.connected.set()
        self.failures = 0
        self.opened_at = time.time()
        log.info("stream %s: open (%s)", urlsplit(self.url).hostname, ", ".join(self.streams))
        idle = 0
        while not self.stop_event.is_set():
            try:
                opcode, data = self.ws.frame()
            except TimeoutError:
                idle += 1
                if idle >= 2:
                    raise StreamError("no answer to ping") from None
                self.ws.send(0x9, b"fedtail")
                continue
            idle = 0
            if opcode == 0x8:
                raise StreamError("closed by the server")
            if opcode != 0x1:
                continue
            try:
                msg = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                continue
            event = msg.get("event") if isinstance(msg, dict) else None
            if event:
                self.last_event_at = time.time()
                if event == "update" and self.on_post is not None:
                    told = told_post(msg.get("payload"))
                    if told:
                        self.on_post(*told)
                self.on_event(event)
                if event in CHANGES and self.on_change is not None:
                    sid = changed_post(msg.get("payload"))
                    if sid:
                        self.on_change(sid)
