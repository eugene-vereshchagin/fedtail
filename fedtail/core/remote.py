"""GET from someone else's server: an ActivityPub object, nodeinfo, a picture.

Addresses come from other people's posts and servers, so each one is checked
before a connection is made, and again after every redirect (redirects are
followed here, by hand, never by requests):

* the scheme is one the caller allows (https for JSON; media may be http);
* the host resolves only to public addresses — not this computer, not the home
  network, not link-local (a cloud's metadata service), not multicast or reserved.
  The user's own server — its host *and port*, for the one request that says so —
  is exempt (some run it at home, on a private address); it is still resolved and
  pinned, only the public-address rule is lifted. The same host on another port is not
  the own server: a redirect there is Refused;
* a name that does not resolve is a refusal too, never "the system will try": every
  lookup that fails closes the door (fail-closed);
* the body is read up to a limit and no further: a picture that never ends, a
  gigabyte "JSON", stop there;
* the connection goes to the very address that was checked (Adapter): a name that
  answers a public address to the check and 127.0.0.1 a moment later (DNS rebinding)
  meets a connection made already — the name is resolved once, when it connects.

No token is ever attached here: callers pass no Authorization and none is added.
"""

import ipaddress
import logging
import re
import socket
import threading
import time
from urllib.parse import urljoin, urlsplit

import requests

from . import conns

log = logging.getLogger(__name__)

JSON_MAX = 2 * 1024 * 1024
MAX_REDIRECTS = 3


class Refused(requests.RequestException):
    """Not fetched: the address or the answer breaks the rules above. A
    RequestException, so callers that give up on a dead server give up on it too."""


def _public_ip(text):
    ip = ipaddress.ip_address(text.split("%", 1)[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                or ip.is_reserved or ip.is_unspecified or getattr(ip, "is_site_local", False)
                or ip in ipaddress.ip_network("100.64.0.0/10"))  # carrier NAT, Tailscale


def cleartext_ok(server):
    """May a secret go to this address — a token, a password, an invite code: https
    always; http only to a machine here or at home — localhost, a loopback or private
    address, a .local/.lan/.home.arpa name. The host as the URL parser reads it, so
    "http://localhost.evil.example" is not localhost."""
    import ipaddress
    from urllib.parse import urlsplit
    server = (server or "").strip()
    if not server.lower().startswith("http://"):
        return True  # https://, or no scheme: Api makes it https
    host = (urlsplit(server).hostname or "").rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".lan", ".home.arpa",
                                             ".internal")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


_LOCAL = threading.local()  # .own: the own server of the request this thread is making


def _default_port(scheme):
    return 80 if scheme == "http" else 443


def _own_set(own_hosts, scheme):
    """own_hosts as a set of (host, port): an entry is a hostname (then the scheme's
    default port) or a (host, port) pair — the user's own server is a place, not a name."""
    out = set()
    for e in own_hosts or ():
        host, port = (e, None) if isinstance(e, str) else e
        out.add((host.rstrip(".").lower(), port or _default_port(scheme)))
    return frozenset(out)


def _is_own(host, port, own):
    """Is (host, port) the user's own server (own: pairs; a bare hostname stands for
    either default port)."""
    return any((e == host and port in (80, 443)) if isinstance(e, str)
               else (e[0] == host and e[1] == port) for e in own)


def _literal(host):
    """Is host an IP address written out (those are checked even through a proxy)?"""
    try:
        ipaddress.ip_address(host.strip("[]").split("%", 1)[0])
        return True
    except ValueError:
        pass
    try:
        socket.inet_aton(host)  # 127.1, 2130706433, 0x7f000001: addresses to a resolver
        return True
    except (OSError, UnicodeError):
        return False


def _via_proxy(url):
    """Will requests send url through a proxy (net.proxy or the environment's)? Then a
    name only the proxy knows (a lab, .onion behind Tor) is not checked by local DNS:
    the proxy resolves it, and the connection goes to the proxy, not to that address."""
    try:
        return bool(requests.utils.get_environ_proxies(url))
    except Exception:  # noqa: BLE001 — a broken environment: check as without one
        return False


def check(url, schemes=("https",), own_hosts=()):
    """Raise Refused unless url may be fetched. own_hosts: the user's own server
    (hostnames, or (host, port) pairs), exempt from the public-address rule — only on
    its own port. A name that does not resolve is Refused."""
    try:
        u = urlsplit(url)
        host = (u.hostname or "").rstrip(".").lower()
        u.port  # noqa: B018 — raises ValueError for a port that isn't one
    except (ValueError, AttributeError):
        raise Refused("not an address") from None
    if u.scheme not in schemes:
        raise Refused(f"scheme {u.scheme or '-'}")
    if not host or u.username is not None or u.password is not None:
        raise Refused("no host, or a login in the address")
    if _is_own(host, u.port or _default_port(u.scheme), _own_set(own_hosts, u.scheme)):
        return  # the connection resolves and pins it all the same
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise Refused(f"local name {host}")
    if _via_proxy(url) and not _literal(host):
        return  # a name: the proxy resolves it and connects, as the user chose (see Adapter)
    try:
        addrs = {a[4][0] for a in socket.getaddrinfo(host, u.port or _default_port(u.scheme),
                                                     type=socket.SOCK_STREAM)}
    except (OSError, UnicodeError):
        raise Refused(f"{host}: does not resolve") from None  # fail-closed
    if not addrs or not all(_public_ip(a) for a in addrs):
        raise Refused(f"{host}: not a public address")


def _addresses(host, port, own):
    """The addresses a connection to host may go to: all of them public (or host:port
    the user's own server, any address) — else Refused, and a name that does not resolve
    is Refused too: never None, never "the system resolves it itself". Resolved here,
    once: what is checked is what is connected to."""
    host = (host or "").rstrip(".").lower()
    try:
        literal = ipaddress.ip_address(host.strip("[]").split("%", 1)[0])
    except ValueError:
        literal = None
    mine = _is_own(host.strip("[]"), port, own)
    if literal is not None:
        if not mine and not _public_ip(str(literal)):
            raise Refused(f"{host}: not a public address")
        return [str(literal)]
    if not mine and (host == "localhost" or host.endswith((".localhost", ".local",
                                                           ".internal"))):
        raise Refused(f"local name {host}")
    try:
        addrs = list(dict.fromkeys(a[4][0] for a in socket.getaddrinfo(
            host, port, type=socket.SOCK_STREAM)))
    except (OSError, UnicodeError):
        raise Refused(f"{host}: does not resolve") from None
    if not addrs or not (mine or all(_public_ip(a) for a in addrs)):
        raise Refused(f"{host}: not a public address")
    return addrs


def connect_public(host, port, timeout, proxied=False):
    """A connection to a stranger's machine that isn't fetched by requests (a Nostr relay
    another person's post names): to a public address only, the very one checked, else
    Refused. proxied: only the check, None back — the proxy resolves the names itself."""
    host = (host or "").rstrip(".").lower()
    if proxied:
        if _literal(host) or host == "localhost" or host.endswith((".localhost", ".local",
                                                                   ".internal")):
            _addresses(host, port, frozenset())
        return None
    last = None
    for addr in _addresses(host, port, frozenset()):
        try:
            return socket.create_connection((addr, port), timeout=timeout)
        except OSError as e:
            last = e
    raise last or Refused(f"{host}: no address")


def _pinned(base):
    """A urllib3 connection class that connects to the addresses _addresses checked —
    the certificate and the Host header still the name's. The own server is the one of
    the request this thread is making (_LOCAL, set by open_url), not the adapter's."""
    class Pinned(base):  # type: ignore[valid-type,misc]  # (a class made per base)
        def _new_conn(self):
            addrs = _addresses(self._dns_host, self.port, getattr(_LOCAL, "own", ()))
            name, last = self._dns_host, None
            try:
                for addr in addrs:  # as create_connection would: each in turn
                    self._dns_host = addr
                    try:
                        return super()._new_conn()
                    except Exception as e:  # noqa: BLE001 — the next address, or this
                        last = e
                raise last  # type: ignore[misc]  # (addrs is never empty: one failed)
            finally:
                self._dns_host = name
    return Pinned


class Adapter(conns.Adapter):
    """requests' adapter for other people's servers: every connection to an address
    checked when it is made (see the module's words). The user's own server is no part of
    it: open_url names it per request. Through a proxy (net.proxy) the proxy resolves, as the
    user chose. Its connections kept fresh as all of fedtail's (core/conns.py)."""

    def send(self, request, *args, **kw):
        # through a proxy the connection is to the proxy: the address asked for is
        # checked here, a redirect's too (direct ones: _pinned, as they connect)
        if _via_proxy(request.url):
            check(request.url, ("https", "http"), getattr(_LOCAL, "own", ()))
        return super().send(request, *args, **kw)

    def init_poolmanager(self, *args, **kw):
        from urllib3.connection import HTTPConnection, HTTPSConnection
        from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
        super().init_poolmanager(*args, **kw)
        http = type("PinnedPool", (HTTPConnectionPool,),
                    {"ConnectionCls": _pinned(HTTPConnection)})
        https = type("PinnedTLSPool", (HTTPSConnectionPool,),
                     {"ConnectionCls": _pinned(HTTPSConnection)})
        self.poolmanager.pool_classes_by_scheme = {"http": conns.fresh_pool(http),
                                                   "https": conns.fresh_pool(https)}


_SHARED = None


def pinned(session):
    """session with Adapter on it (mounted once; its own pool size kept), or a shared
    one of ours for the requests module itself (or None): the pool is shared, the own
    server never is (open_url hands it to one request).
    Anything else that only looks like a session (a transport of its own: a test's,
    another library's) is used as it is — it does its own connecting."""
    global _SHARED
    if session is None or session is requests:
        if _SHARED is None:
            _SHARED = requests.Session()
        session = _SHARED
    elif not isinstance(session, requests.Session):
        return session
    for scheme in ("https://", "http://"):
        got = session.get_adapter(scheme)
        if not isinstance(got, Adapter):
            size = getattr(got, "_pool_maxsize", requests.adapters.DEFAULT_POOLSIZE)
            got = Adapter(pool_connections=getattr(got, "_pool_connections", 10),
                          pool_maxsize=size)
            session.mount(scheme, got)
    return session


def open_url(session, url, *, timeout, schemes=("https",), own_hosts=(), headers=None,
             seen=None):
    """A streamed response for url, its redirects followed by hand and each checked —
    and connected to the address checked (pinned). The caller closes it (with ... as r:).
    own_hosts (hostnames, or (host, port) pairs) lift the public-address rule for this
    one request, on that port only: a redirect to the same host elsewhere is Refused.
    seen(url, response): told of every answer on the way, the redirects' too."""
    from . import health
    session = pinned(session)
    for _ in range(MAX_REDIRECTS + 1):
        u = urlsplit(url)
        t = time.monotonic()
        try:
            check(url, schemes, own_hosts)
            before = getattr(_LOCAL, "own", ())
            _LOCAL.own = _own_set(own_hosts, u.scheme)  # this get only, this thread only
            try:
                r = session.get(url, timeout=timeout, headers=headers, stream=True,
                                allow_redirects=False)
            finally:
                _LOCAL.own = before
        except requests.RequestException as e:  # Refused too: what keeps failing, where
            health.REC.note(u.hostname, "GET", u.path, health.outcome_of(e), kind="remote")
            raise
        if not getattr(r, "is_redirect", False):
            health.REC.note(u.hostname, "GET", u.path, getattr(r, "status_code", 200),
                            time.monotonic() - t, kind="remote")
        if seen is not None:
            seen(url, r)
        if r.is_redirect and r.headers.get("Location"):
            r.close()
            url = urljoin(url, r.headers["Location"])
            continue
        return r
    raise Refused("too many redirects")


def read(r, limit):
    """The body, at most limit bytes: more than that is refused, not cut."""
    size = r.headers.get("Content-Length")
    if size and size.isdigit() and int(size) > limit:
        raise Refused(f"{size} B, more than {limit}")
    out = bytearray()
    for chunk in r.iter_content(1 << 16):
        out += chunk
        if len(out) > limit:
            raise Refused(f"more than {limit} B")
    # a connection let go before the end: what came is not the file (urllib3 says so
    # itself mostly; not always — a proxy that closes quietly, an old urllib3)
    if size and size.isdigit() and not r.headers.get("Content-Encoding") and \
            len(out) < int(size):
        raise requests.exceptions.ChunkedEncodingError(
            f"cut short: {len(out)} of {size} B")
    return bytes(out)


def get_json(url, *, headers=None, timeout=8, own_hosts=(), session=requests):
    """Parsed JSON from someone else's server, or None (not 200, not JSON, refused).
    Only the host goes into the log: whole addresses may carry signatures."""
    host = urlsplit(str(url)).hostname or "?"
    try:
        with open_url(session, url, timeout=timeout, headers=headers,
                      own_hosts=own_hosts) as r:
            if r.status_code != 200:
                return None
            body = read(r, JSON_MAX)
    except Refused as e:
        log.warning("remote %s: refused (%s)", host, e)
        return None
    try:
        import json
        return json.loads(body)
    except ValueError:
        return None


# a server's name as people type it: example.org, https://example.org/about, @x@example.org
_HOST = re.compile(r"^(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}(?::\d{1,5})?$")


def server_host(text):
    """example.org out of what was typed, or "" (not a server's name)."""
    t = (text or "").strip().lower()
    if "://" in t:
        t = urlsplit(t).netloc
    t = t.rsplit("@", 1)[-1].split("/")[0].strip(".")
    return t if _HOST.match(t) else ""
