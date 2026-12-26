"""The connection to someone else's server goes to the address that was checked
(core/remote.py Adapter): no DNS rebinding a post's picture into the home network."""

import http.server
import socket
import threading
import unittest
from unittest import mock

import requests

from fedtail.core import remote


class _Seen(http.server.BaseHTTPRequestHandler):
    hosts = []

    def do_GET(self):  # noqa: N802 — http.server's name
        _Seen.hosts.append(self.headers.get("Host"))
        body = b"picture"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_a):
        pass


class _Base(unittest.TestCase):
    def setUp(self):
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Seen)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.port = self.srv.server_address[1]
        _Seen.hosts = []
        self.real = socket.getaddrinfo

    def answers(self, *addrs):
        """getaddrinfo for pics.example: these addresses, one per lookup, the last kept."""
        left = list(addrs)

        def fake(host, port, *a, **k):
            if host != "pics.example":
                return self.real(host, port, *a, **k)
            addr = left.pop(0) if len(left) > 1 else left[0]
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (addr, port))]
        return mock.patch("socket.getaddrinfo", fake)

    def answers_for(self, name, *addrs):
        left = list(addrs)

        def fake(host, port, *a, **k):
            if host != name:
                return self.real(host, port, *a, **k)
            addr = left.pop(0) if len(left) > 1 else left[0]
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (addr, port))]
        return mock.patch("socket.getaddrinfo", fake)


class PinnedTest(_Base):
    def test_rebinding_after_the_check_is_refused(self):
        """The check hears a public address, the connection a moment later 127.0.0.1:
        refused at the connection — the name is resolved once, there."""
        with self.answers("93.184.216.34", "127.0.0.1"), \
                self.assertRaises(requests.RequestException) as e:
            remote.open_url(requests.Session(), f"http://pics.example:{self.port}/a.png",
                            timeout=5, schemes=("http",))
        self.assertIn("not a public address", str(e.exception))
        self.assertEqual(_Seen.hosts, [])  # nothing reached the machine

    def test_the_checked_address_is_the_one_connected_to(self):
        """A name checked public (here: this machine, let through) is connected to at
        that address, the name kept for the Host header (and a certificate)."""
        with self.answers("127.0.0.1"), mock.patch.object(remote, "_public_ip",
                                                           lambda _a: True):
            s = requests.Session()
            with remote.open_url(s, f"http://pics.example:{self.port}/a.png", timeout=5,
                                 schemes=("http",)) as r:
                self.assertEqual(remote.read(r, 1024), b"picture")
            self.assertIsInstance(s.get_adapter("https://x"), remote.Adapter)  # kept on it
        self.assertEqual(_Seen.hosts, [f"pics.example:{self.port}"])

    def test_own_hosts_and_literals(self):
        own = {("home.lan", 443)}
        with self.answers_for("home.lan", "10.0.0.5"):  # the user's: private, but pinned
            self.assertEqual(remote._addresses("home.lan", 443, own), ["10.0.0.5"])
            with self.assertRaises(remote.Refused):  # the same name, another port
                remote._addresses("home.lan", 22, own)
        with self.assertRaises(remote.Refused):
            remote._addresses("127.0.0.1", 80, set())
        with self.assertRaises(remote.Refused):
            remote._addresses("[::1]", 80, set())
        self.assertEqual(remote._addresses("93.184.216.34", 80, set()), ["93.184.216.34"])
        with self.assertRaises(remote.Refused):
            remote._addresses("router.local", 80, set())
        self.assertIs(remote.pinned(requests), remote.pinned(requests))  # the module: ours


class _Redirecting:
    """A session of its own (open_url uses it as it is): says what each get was given."""

    def __init__(self, *locations):
        self.locations, self.got, self.own_during = list(locations), [], []

    def get(self, url, **kw):
        self.got.append(url)
        self.own_during.append(set(getattr(remote._LOCAL, "own", ())))
        loc = self.locations.pop(0) if self.locations else None
        return mock.MagicMock(is_redirect=bool(loc), headers={"Location": loc} if loc else {},
                              status_code=302 if loc else 200)


class FailClosedTest(_Base):
    def refusing(self, name):
        def fake(host, port, *a, **k):
            if host == name:
                raise socket.gaierror("SERVFAIL")
            return self.real(host, port, *a, **k)
        return mock.patch("socket.getaddrinfo", fake)

    def test_a_name_that_does_not_resolve_is_refused_before_any_get(self):
        s = _Redirecting()
        with self.refusing("pics.example"), self.assertRaises(remote.Refused) as e:
            remote.open_url(s, "https://pics.example/a.png", timeout=5)
        self.assertIn("does not resolve", str(e.exception))
        self.assertEqual(s.got, [])
        with self.refusing("pics.example"), self.assertRaises(remote.Refused):
            remote.check("https://pics.example/")
        with self.refusing("pics.example"), self.assertRaises(remote.Refused):
            remote._addresses("pics.example", 443, set())

    def test_the_connection_never_falls_back_to_the_system_resolver(self):
        """The check hears a public address, the connection's lookup fails (an attacker's
        resolver: SERVFAIL, SERVFAIL, then 127.0.0.1 for urllib3): refused, no connect."""
        left = ["93.184.216.34", OSError("SERVFAIL"), "127.0.0.1"]

        def fake(host, port, *a, **k):
            if host != "pics.example":
                return self.real(host, port, *a, **k)
            got = left.pop(0)
            if isinstance(got, Exception):
                raise got
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (got, port))]
        with mock.patch("socket.getaddrinfo", fake), \
                self.assertRaises(requests.RequestException):
            remote.open_url(requests.Session(), f"http://pics.example:{self.port}/a.png",
                            timeout=5, schemes=("http",))
        self.assertEqual(_Seen.hosts, [])
        self.assertEqual(left, ["127.0.0.1"])  # never asked a third time


class ThroughAProxyTest(unittest.TestCase):
    """The proxy resolves the names, but an address here is refused, however written."""

    HERE = ("127.1", "2130706433", "0x7f000001", "localhost.", "192.168.1.1", "127.0.0.1.")

    def test_a_relay(self):
        for host in self.HERE:
            with self.subTest(host), self.assertRaises(remote.Refused):
                remote.connect_public(host, 80, 1, proxied=True)
        self.assertIsNone(remote.connect_public("relay.example", 443, 1, proxied=True))

    def test_a_page(self):
        s = remote.pinned(requests.Session())
        with mock.patch.dict("os.environ", {"https_proxy": "http://127.0.0.1:1",
                                            "http_proxy": "http://127.0.0.1:1",
                                            "no_proxy": "", "NO_PROXY": ""}):
            for host in self.HERE:
                with self.subTest(host), self.assertRaises(remote.Refused):
                    s.get(f"https://{host}/", timeout=2)
            with self.assertRaises(requests.exceptions.ProxyError):  # a name: asked of it
                s.get("https://site.example/", timeout=2)

    def test_old_local_addresses(self):
        self.assertFalse(remote._public_ip("fec0::1"))


class OwnServerTest(_Base):
    HOME = "home.example"

    def test_the_own_server_is_one_requests_not_the_sessions(self):
        s = _Redirecting()
        with self.answers_for(self.HOME, "10.0.0.5"):
            remote.open_url(s, f"https://{self.HOME}/a", timeout=5,
                            own_hosts={(self.HOME, 443)})
            self.assertEqual(s.own_during[0], {(self.HOME, 443)})
            self.assertEqual(set(getattr(remote._LOCAL, "own", ())), set())  # taken back
            with self.assertRaises(remote.Refused):  # the next one: no exemption any more
                remote.open_url(s, f"https://{self.HOME}/a", timeout=5)
        self.assertEqual(len(s.got), 1)
        self.assertEqual(s.own_during[0] & {("x", 1)}, set())

    def test_the_adapter_keeps_nothing_of_it(self):
        s = requests.Session()
        remote.pinned(s)
        self.assertFalse(hasattr(s.get_adapter("https://x"), "own"))
        self.assertFalse(hasattr(remote.pinned(requests).get_adapter("https://x"), "own"))

    def test_a_redirect_to_the_same_host_on_another_port_is_refused(self):
        s = _Redirecting(f"https://{self.HOME}:9/x")
        with self.answers_for(self.HOME, "10.0.0.5"), self.assertRaises(remote.Refused):
            remote.open_url(s, f"https://{self.HOME}/a", timeout=5,
                            own_hosts={self.HOME})  # a bare name: the scheme's port
        self.assertEqual(s.got, [f"https://{self.HOME}/a"])  # the :9 never asked
        s = _Redirecting("https://other.example:8443/x")  # a public URL to my host, wrong port
        with self.answers_for(self.HOME, "10.0.0.5"), self.assertRaises(remote.Refused):
            remote.open_url(s, f"https://{self.HOME}:8443/a", timeout=5,
                            own_hosts={(self.HOME, 8443)})

    def test_a_public_url_redirecting_to_my_other_port_is_refused(self):
        s = _Redirecting(f"https://{self.HOME}:9/x")
        with self.answers_for("pics.example", "93.184.216.34"), \
                self.assertRaises(remote.Refused):
            remote.open_url(s, "https://pics.example/a", timeout=5,
                            own_hosts={(self.HOME, 443)})
        with self.answers_for(self.HOME, "10.0.0.5"):
            self.assertEqual(remote.open_url(s, f"https://{self.HOME}/m", timeout=5,
                                             own_hosts={(self.HOME, 443)}).status_code, 200)

    def test_a_redirect_to_my_own_port_on_a_private_address_still_loads(self):
        s = _Redirecting(f"https://{self.HOME}/media/a.png")
        left = {"pics.example": "93.184.216.34", self.HOME: "10.0.0.5"}

        def fake(host, port, *a, **k):
            if host not in left:
                return self.real(host, port, *a, **k)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (left[host], port))]
        with mock.patch("socket.getaddrinfo", fake):
            r = remote.open_url(s, "https://pics.example/a", timeout=5,
                                own_hosts={(self.HOME, 443)})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(s.got, ["https://pics.example/a", f"https://{self.HOME}/media/a.png"])

    def test_a_home_instance_on_a_private_address_loads_its_pictures_pinned(self):
        """The own server's name resolves to a private address (here this machine): the
        picture comes, from the address resolved once there — and only on its port."""
        lookups = []

        def fake(host, port, *a, **k):
            if host != self.HOME:
                return self.real(host, port, *a, **k)
            lookups.append(port)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]
        url = f"http://{self.HOME}:{self.port}/media/a.png"
        with mock.patch("socket.getaddrinfo", fake):
            with remote.open_url(requests.Session(), url, timeout=5, schemes=("http",),
                                 own_hosts={(self.HOME, self.port)}) as r:
                self.assertEqual(remote.read(r, 1024), b"picture")
            self.assertEqual(lookups, [self.port])  # one lookup: the connection's
            with self.assertRaises(remote.Refused):
                remote.open_url(requests.Session(), url, timeout=5, schemes=("http",),
                                own_hosts={(self.HOME, self.port + 1)})
        self.assertEqual(_Seen.hosts, [f"{self.HOME}:{self.port}"])


if __name__ == "__main__":
    unittest.main()
