"""Connections to servers kept fresh: none reused after it sat idle too long.

requests keeps a connection open after an answer and sends the next request on it. A
router, a NAT, a provider or the server's front proxy may drop an idle connection
without a word (no FIN, no RST): the socket still looks alive, the request is written
into it, and the answer is waited for until the timeout — 90 s for a post, 30 s for a
thread, while the same request on a new connection takes 0.1 s (a tester's log, 02.12:
"Sending…" hung to the timeout, a second click sent it at once).

So (net.idle_seconds) a connection idle longer than that is closed and a new one made
for the request, as urllib3 does with one it sees dropped; and TCP keepalive probes go
on the open ones from that age — a mapping in the router stays, a peer gone is found.
0 — the connections are reused as long as the system holds them (requests' own way).

Every session of fedtail's goes through `fresh` (or `Adapter`): the API, the pictures,
other people's servers (core/remote.py), sync.
"""

import socket
import time

import requests

IDLE_SECONDS = 30  # net.idle_seconds: set by configure()


def configure(cfg):
    """net.idle_seconds from the config: the sessions made from now on, and the
    connections of the ones made already, as they are taken from their pools."""
    global IDLE_SECONDS
    try:
        IDLE_SECONDS = max(0, int(((cfg or {}).get("net") or {}).get("idle_seconds", 30)))
    except (TypeError, ValueError):
        IDLE_SECONDS = 30


def socket_options():
    """urllib3's own (TCP_NODELAY) and keepalive probes from IDLE_SECONDS on, where
    the system lets them be set (Linux, Windows 10, macOS; others: SO_KEEPALIVE alone,
    the system's ages)."""
    from urllib3.connection import HTTPConnection
    opts = list(HTTPConnection.default_socket_options)
    if IDLE_SECONDS <= 0:
        return opts
    want = [(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)]
    idle = max(1, IDLE_SECONDS)
    for name, value in (("TCP_KEEPIDLE", idle), ("TCP_KEEPALIVE", idle),  # (macOS's)
                        ("TCP_KEEPINTVL", 10), ("TCP_KEEPCNT", 3)):
        if hasattr(socket, name):
            want.append((socket.IPPROTO_TCP, getattr(socket, name), value))
    # only what this system takes: one refused would fail every connection made with it
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        return opts
    with probe:
        for opt in want:
            try:
                probe.setsockopt(*opt)
                opts.append(opt)
            except OSError:
                pass
    return opts


_FRESH = {}  # a pool class → its fresh subclass


def fresh_pool(cls):
    """cls (an urllib3 connection pool class), its connections not reused after
    IDLE_SECONDS idle: closed as they are taken, connected anew by the request."""
    if getattr(cls, "_ft_fresh", False):
        return cls
    if cls not in _FRESH:
        def _get_conn(self, timeout=None):
            conn = cls._get_conn(self, timeout)
            since = getattr(conn, "_ft_idle_since", None)
            if (since is not None and IDLE_SECONDS > 0
                    and time.monotonic() - since > IDLE_SECONDS):
                conn.close()  # (as urllib3 does with one it sees dropped)
            return conn

        def _put_conn(self, conn):
            if conn is not None:
                try:
                    conn._ft_idle_since = time.monotonic()
                except AttributeError:
                    pass
            return cls._put_conn(self, conn)

        _FRESH[cls] = type("Fresh" + cls.__name__, (cls,), {
            "_ft_fresh": True, "_get_conn": _get_conn, "_put_conn": _put_conn})
    return _FRESH[cls]


def freshen(manager):
    """An urllib3 pool manager (a proxy's too) whose pools are fresh ones."""
    by = getattr(manager, "pool_classes_by_scheme", None)
    if by:
        manager.pool_classes_by_scheme = {k: fresh_pool(v) for k, v in by.items()}
    return manager


class Adapter(requests.adapters.HTTPAdapter):
    """requests' adapter whose connections are kept fresh (see the module's words),
    straight and through a proxy (net.proxy: http or socks)."""

    def init_poolmanager(self, *args, **kw):
        kw.setdefault("socket_options", socket_options())
        super().init_poolmanager(*args, **kw)
        freshen(self.poolmanager)

    def proxy_manager_for(self, proxy, **kw):
        new = proxy not in self.proxy_manager
        if new:
            kw.setdefault("socket_options", socket_options())
        manager = super().proxy_manager_for(proxy, **kw)
        if new:
            freshen(manager)
        return manager


def fresh(session=None):
    """session (a new one if None) with fresh connections: an Adapter mounted for
    https and http, its pool size kept — unless one of ours is there already (core/
    remote.Adapter is one). Anything that only looks like a session is left as it is."""
    if session is None:
        session = requests.Session()
    if not isinstance(session, requests.Session):
        return session
    for scheme in ("https://", "http://"):
        got = session.get_adapter(scheme)
        if not isinstance(got, Adapter):
            session.mount(scheme, Adapter(
                pool_connections=getattr(got, "_pool_connections", 10),
                pool_maxsize=getattr(got, "_pool_maxsize", requests.adapters.DEFAULT_POOLSIZE),
                max_retries=getattr(got, "max_retries", 0)))
    return session
