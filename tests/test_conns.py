"""core/conns.py: a connection idle too long isn't reused (a dropped one hung a post 90 s)."""

import socket
import threading
import time
import unittest

import requests

from fedtail.core import conns, remote


class _OnceServer:
    """A server that answers one request on each connection, keeps the connection open
    and never answers on it again — as a connection dropped silently on the way looks
    from this side: written into, no answer, no FIN."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self.held, self.accepted = [], 0
        self.stop = False
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while not self.stop:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            self.accepted += 1
            self.held.append(c)
            data = b""
            while b"\r\n\r\n" not in data:
                got = c.recv(4096)
                if not got:
                    break
                data += got
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n"
                      b"Connection: keep-alive\r\n\r\nok")

    def close(self):
        self.stop = True
        for c in self.held:
            c.close()
        self.sock.close()


class FreshTest(unittest.TestCase):
    def setUp(self):
        self.was = conns.IDLE_SECONDS
        self.server = _OnceServer()
        self.url = f"http://127.0.0.1:{self.server.port}/"

    def tearDown(self):
        conns.IDLE_SECONDS = self.was
        self.server.close()

    def test_an_idle_connection_is_not_reused(self):
        conns.IDLE_SECONDS = 1
        s = conns.fresh()
        self.assertEqual(s.get(self.url, timeout=3).text, "ok")
        time.sleep(1.3)  # idle past net.idle_seconds
        t = time.monotonic()
        self.assertEqual(s.get(self.url, timeout=3).text, "ok")  # a new connection
        self.assertLess(time.monotonic() - t, 2)
        self.assertEqual(self.server.accepted, 2)

    def test_reused_as_requests_does_when_switched_off(self):
        # the failure itself, as it was: the second request waits for its timeout
        conns.IDLE_SECONDS = 0
        s = conns.fresh()
        self.assertEqual(s.get(self.url, timeout=1).text, "ok")
        time.sleep(0.2)
        with self.assertRaises(requests.exceptions.ReadTimeout):
            s.get(self.url, timeout=1)

    def test_a_connection_used_just_now_is_kept(self):
        conns.IDLE_SECONDS = 30
        s = conns.fresh()
        s.get(self.url, timeout=3)
        with self.assertRaises(requests.exceptions.ReadTimeout):  # (the same, kept)
            s.get(self.url, timeout=1)
        self.assertEqual(self.server.accepted, 1)

    def test_others_servers_and_pictures_alike(self):
        # remote.Adapter (pictures, other people's servers) keeps its pinned pools fresh
        conns.IDLE_SECONDS = 1
        s = remote.pinned(requests.Session())
        self.addCleanup(setattr, remote._LOCAL, "own", ())
        remote._LOCAL.own = {("127.0.0.1", self.server.port)}  # (what open_url sets)
        s.get(self.url, timeout=3)
        time.sleep(1.3)
        self.assertEqual(s.get(self.url, timeout=3).text, "ok")
        self.assertEqual(self.server.accepted, 2)


class WiringTest(unittest.TestCase):
    def setUp(self):
        self.was = conns.IDLE_SECONDS

    def tearDown(self):
        conns.IDLE_SECONDS = self.was

    def test_keepalive_probes_from_the_idle_age(self):
        conns.IDLE_SECONDS = 30
        opts = conns.socket_options()
        self.assertIn((socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1), opts)
        if hasattr(socket, "TCP_KEEPIDLE"):
            self.assertIn((socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 30), opts)
        conns.IDLE_SECONDS = 0
        self.assertNotIn((socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1), conns.socket_options())

    def test_the_config_sets_it(self):
        conns.configure({"net": {"idle_seconds": 45}})
        self.assertEqual(conns.IDLE_SECONDS, 45)
        conns.configure({"net": {"idle_seconds": "nonsense"}})
        self.assertEqual(conns.IDLE_SECONDS, 30)

    def test_the_api_and_sync_sessions_are_fresh(self):
        from fedtail.protocols.mastodon.api import Api
        api = Api("https://example.org")
        self.assertIsInstance(api.s.get_adapter("https://example.org/"), conns.Adapter)
        mine = requests.Session()
        self.assertIs(Api("https://example.org", session=mine).s, mine)
        self.assertIsInstance(mine.get_adapter("https://x/"), conns.Adapter)

    def test_a_proxys_pools_are_fresh(self):
        a = conns.Adapter()
        m = a.proxy_manager_for("http://127.0.0.1:3128")
        for cls in m.pool_classes_by_scheme.values():
            self.assertTrue(getattr(cls, "_ft_fresh", False))

    def test_a_session_not_ours_left_alone(self):
        fake = object()
        self.assertIs(conns.fresh(fake), fake)


if __name__ == "__main__":
    unittest.main()
