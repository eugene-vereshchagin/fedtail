"""The picture cache every window shares (frontends/common/images.py), with a stand-in
toolkit (decode: the bytes as they are) and a stand-in network: memory and disk cache,
one download per address, the second and later tries of a picture a server was slow
on, previews asked again when their original comes, prefetching, videos to disk,
saving originals, and the disk kept within its size."""

import hashlib
import os
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import requests

from fedtail.core import remote
from fedtail.frontends.common import images


class Answer:
    def __init__(self, data=b"", status=200, kind="image/png", length=None, chunks=None,
                 headers=None):
        self.data, self.status = data, status
        self.status_code = status
        self.headers = {"Content-Type": kind, **(headers or {})}
        if length is not None:
            self.headers["Content-Length"] = str(length)
        self.chunks = chunks

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        if self.status >= 400:
            e = requests.HTTPError(f"{self.status}")
            e.response = types.SimpleNamespace(status_code=self.status)
            raise e

    def iter_content(self, _n):
        if self.chunks is not None:
            yield from self.chunks
        elif self.data:
            yield self.data


class Bridge:
    """Hands a worker's result back at once (the test's thread is the 'main loop')."""

    def call(self, fut, ok=None, fail=None):
        try:
            res = fut.result(timeout=10)
        except Exception as e:  # noqa: BLE001
            if fail:
                fail(str(e))
            return
        if ok:
            ok(res)


class Cache(images.Cache):
    def __init__(self, core, net):
        self.net = net  # url -> Answer | Exception | callable(url) -> either
        self.opened = []
        self.timers = []
        super().__init__(core, Bridge())

    def decode(self, data, max_side, fmt=None):
        return None if data.startswith(b"bad") else ("pic", data, max_side)

    @staticmethod
    def _readable(data):  # the test's bytes stand for pictures (imagesniff: its own test)
        if data.startswith(b"cut"):
            return None, "cut short"
        return "png", ""

    def size(self, picture):
        return (10, 10)

    def to_screen(self, picture):
        return ("screen",) + picture[1:]

    def later(self, ms, fn):
        self.timers.append((ms, fn))

    def _open(self, url, timeout):
        self.opened.append((url, timeout))
        a = self.net.get(url, requests.ConnectionError("nowhere"))
        if callable(a) and not isinstance(a, Answer):
            a = a(url)
        if isinstance(a, BaseException):
            raise a
        self._heed(url, a)  # (as the real one, of every answer on the way)
        return a


def file_of(cache, url):
    return cache.cache_dir / hashlib.sha1(url.encode()).hexdigest()


class ImagesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        (tmp / "cache").mkdir()
        self.core = types.SimpleNamespace(
            paths=types.SimpleNamespace(cache_dir=tmp / "cache"),
            cfg={"ui": {"image_cache_mb": 1, "image_disk_mb": 1000, "video_disk_mb": 1000}},
            own_hosts=lambda: ())
        self.net = {}
        self.c = Cache(self.core, self.net)
        self.addCleanup(self.close)

    def close(self):
        self.c.shutdown()
        for pool in (self.c.pre_pool, self.c.video_pool):
            pool.shutdown(wait=True)
        self.c.big_pool.shutdown(wait=True)
        self.c.pool.shutdown(wait=True)

    def get(self, url, **kw):
        got, failed = [], []
        self.c.get(url, got.append, failed=lambda: failed.append(url), **kw)
        return got, failed

    # ---- getting a picture ---------------------------------------------------------------
    def test_an_owner_keeps_the_callbacks_the_cache_doesnt(self):
        """A card thrown away is not kept alive by a picture that failed and is waited
        for (gave_up) — the cache holds its callbacks weakly once it names an owner."""
        import gc
        import weakref

        class Card:  # a widget: it has a __dict__, as Qt's and GTK's do
            def __init__(self):
                self.got = []

            def show(self, pic):
                self.got.append(pic)
        alive = Card()
        self.net["https://a/ok.png"] = Answer(b"PNG")
        self.c.get("https://a/ok.png", alive.show, owner=alive)
        self.assertEqual(len(alive.got), 1)  # while it lives: as before
        gone = Card()
        url = "https://a/broken.png"  # not on the net: fails, then waited for
        failed = []
        self.c.get(url, gone.show, failed=lambda: failed.append(1), owner=gone)
        self.c.get(url, gone.show, owner=gone)  # just failed: kept to try again later
        self.assertTrue(self.c.gave_up.get(url) or self.c.waiting or self.c.timers)
        ref = weakref.ref(gone)
        del gone
        gc.collect()
        self.assertIsNone(ref())  # not held by the cache
        for _side, cb, _f in self.c.gave_up.get(url, ()):
            cb(("late",))  # the picture comes after all: nobody to hand it to, no error

    def test_gone_from_my_server_the_authors_copy(self):
        """12.11: my server's cache of other servers' pictures emptied — 404 on a lane of
        day-old posts, asked again and again until it said 429. Gone is no network
        trouble (not asked again later); the author's server's copy is asked once."""
        mine, theirs = "https://my.example/f/a.png", "https://their.example/a.png"
        self.net[mine] = Answer(status=404)
        self.net[theirs] = Answer(b"PNGtheirs")
        got, failed = self.get(mine, elsewhere=theirs)
        self.assertEqual(len(got), 1)  # from their server
        self.assertEqual(failed, [])
        self.assertEqual(self.c.why[mine][0], "gone")
        lost = "https://my.example/f/b.png"
        self.net[lost] = Answer(status=410)
        got, failed = self.get(lost)  # no copy elsewhere: failed, and left alone
        self.assertEqual((got, failed), ([], [lost]))
        self.assertFalse(self.c.timers)  # gone: never asked again later

    def test_my_server_unreachable_the_authors_copy(self):
        """A proxy that answers every other time, a server unreachable: the original
        stayed on it, the author's copy never asked (a tester, 01.12). No answer for an
        original — the author's server at once; no streak of "gone" counted."""
        mine, theirs = "https://my.example/f/o.png", "https://their.example/o.png"
        self.net[mine] = requests.ConnectTimeout("blocked")
        self.net[theirs] = Answer(b"PNGtheirs")
        got, failed = self.get(mine, elsewhere=theirs, big=True)
        self.assertEqual(len(got), 1)
        self.assertEqual(failed, [])
        self.assertNotIn("my.example", self.c.gone_streak)
        # no copy elsewhere: failed as before
        lost = "https://my.example/f/p.png"
        self.net[lost] = requests.ConnectTimeout("blocked")
        got, failed = self.get(lost, big=True)
        self.assertEqual((got, failed), ([], [lost]))

    def test_a_server_that_lost_many_is_asked_after_their_authors(self):
        """12.11: 80 gone pictures a minute asked of my server, and it said 429. Three
        gone in a row: for a while the authors' copies are asked first, mine only if
        theirs fail."""
        for i in range(3):
            self.net[f"https://my.example/g{i}.png"] = Answer(status=404)
            self.net[f"https://their.example/g{i}.png"] = Answer(b"PNG")
            self.get(f"https://my.example/g{i}.png", elsewhere=f"https://their.example/g{i}.png")
        self.net["https://my.example/n.png"] = Answer(b"PNGmine")
        self.net["https://their.example/n.png"] = Answer(b"PNGtheirs")
        self.c.opened.clear()
        got, _f = self.get("https://my.example/n.png", elsewhere="https://their.example/n.png")
        self.assertEqual(len(got), 1)
        self.assertEqual([u for u, _t in self.c.opened], ["https://their.example/n.png"])
        self.net["https://their.example/m.png"] = Answer(status=404)  # theirs gone: mine
        self.net["https://my.example/m.png"] = Answer(b"PNGm")
        got, _f = self.get("https://my.example/m.png", elsewhere="https://their.example/m.png")
        self.assertEqual(len(got), 1)

    def test_downloaded_once_then_from_memory_and_disk(self):
        self.net["https://a/1.png"] = Answer(b"PNG1")
        got, failed = self.get("https://a/1.png")
        self.assertEqual(got, [("screen", b"PNG1", images.FEED_SIDE)])
        self.assertEqual(failed, [])
        self.assertEqual(file_of(self.c, "https://a/1.png").read_bytes(), b"PNG1")
        self.assertEqual(self.c.local("https://a/1.png"), str(file_of(self.c, "https://a/1.png")))
        self.assertIsNone(self.c.local(""))
        self.assertIsNone(self.c.local("https://a/none"))
        got2, _f = self.get("https://a/1.png")
        self.assertEqual(got2, got)  # from memory: no second request
        self.assertEqual(len(self.c.opened), 1)
        got3, _f = self.get("https://a/1.png", max_side=400)  # another size: from disk
        self.assertEqual(got3, [("screen", b"PNG1", 400)])
        self.assertEqual(len(self.c.opened), 1)
        counts = self.c.counts()
        self.assertEqual((counts["done"], counts["from_disk"]), (2, 1))
        self.assertEqual(self.c.counts()["done"], 0)  # counted since the last time

    def test_no_address(self):
        got, failed = self.get("")
        self.assertEqual((got, failed), ([], [""]))
        self.c.get("", lambda _p: None)  # nobody to tell: nothing happens

    def test_a_broken_file_on_disk_is_fetched_again(self):
        url = "https://a/2.png"
        file_of(self.c, url).write_bytes(b"bad old")
        self.net[url] = Answer(b"PNG2")
        got, _f = self.get(url)
        self.assertEqual(got[0][1], b"PNG2")

    def test_a_stub_is_no_format(self):
        """30 B of "image/webp" is a server's stub: not blamed on a missing plugin."""
        url = "https://a/4.webp"
        self.net[url] = Answer(b"bad" + b"x" * 27, kind="image/webp")  # 30 B, unreadable
        with self.assertLogs("fedtail.frontends.common.images", "WARNING") as logs:
            self.get(url)
        self.assertIn("stub", logs.output[0])
        self.assertNotIn(self.c.FORMAT_HINT, logs.output[0])

    def test_a_format_that_cant_be_shown(self):
        url = "https://a/3.avif"
        self.net[url] = Answer(b"bad avif", kind="image/avif")
        got, failed = self.get(url)
        self.assertEqual((got, failed), ([], [url]))
        self.assertEqual(self.c.why[url], ("format", "image/avif"))
        self.assertFalse(file_of(self.c, url).exists())  # not kept
        self.assertEqual(self.c.timers, [])  # no point asking again
        # failed just now: not asked again, the card is told at once
        got, failed = self.get(url)
        self.assertEqual(failed, [url])
        self.assertEqual(len(self.c.opened), 1)
        self.net[url] = Answer(b"PNG", kind="image/png")
        got, _f = self.get(url, retry=True)  # asked for again on purpose
        self.assertTrue(got)

    def test_a_clip_called_a_picture_is_not_read(self):
        """30.10: an attachment its server called a picture was a 36 MB mp4 — read whole
        (and refused at the limit) to be told "can't show this format". The answer's
        type says it: not a byte read, the card told at once."""
        url = "https://a/clip"
        read = []

        class Clip(Answer):
            def iter_content(self, n):
                read.append(n)
                yield b"\0" * 10
        self.net[url] = Clip(b"", kind="video/mp4")
        got, failed = self.get(url)
        self.assertEqual((got, failed), ([], [url]))
        self.assertEqual(self.c.why[url], ("format", "video/mp4"))
        self.assertEqual(read, [])
        self.assertFalse(file_of(self.c, url).exists())

    def test_network_failure_second_try_then_later_tries(self):
        url = "https://a/4.png"
        self.net[url] = Answer(status=503)
        got, failed = self.get(url)
        self.assertEqual((got, failed), ([], []))  # still waiting: a second try is due
        (ms, again), = self.c.timers
        self.assertEqual(ms, self.c.SECOND_TRY_AFTER)
        self.assertEqual(self.c.why[url], ("network", "HTTP 503"))
        self.c.timers.clear()
        again()  # the patient try fails too: the card is told; a later try is planned
        self.assertEqual(failed, [url])
        self.assertEqual(self.c.opened[-1][1], (6, 60))  # with patience
        (ms, later), = self.c.timers
        self.assertEqual(ms, self.c.LATER_TRIES[0] * 1000)
        self.c.timers.clear()
        self.net[url] = Answer(b"PNG4")
        later()  # it came: the card that gave up gets it after all
        self.assertEqual(got, [("screen", b"PNG4", images.FEED_SIDE)])
        self.assertNotIn(url, self.c.broken)
        self.c._again(url)  # nobody waits any more: nothing

    def test_one_server_is_asked_a_few_pictures_at_a_time(self):
        # 27.10: every worker on one small server at once — the pool full, timeouts
        import threading
        sem = self.c._host_slot("a")
        self.assertIs(sem, self.c._host_slot("a"))
        self.assertIsNot(sem, self.c._host_slot("b"))
        taken = [sem.acquire(blocking=False) for _ in range(self.c.HOST_MAX + 1)]
        self.assertEqual(taken, [True] * self.c.HOST_MAX + [False])
        for _ in range(self.c.HOST_MAX):
            sem.release()
        self.assertIsInstance(sem, type(threading.BoundedSemaphore()))

    def test_later_tries_end(self):
        url = "https://a/5.png"
        self.c.tries[url] = len(self.c.LATER_TRIES) + 3
        self.c._try_later(url)
        self.assertEqual(self.c.timers, [])
        for i in range(2001):
            self.c.tries[f"u{i}"] = 1
        before = len(self.c.tries)
        self.c._try_later(url + "?x")
        self.assertEqual(len(self.c.tries), before)  # the oldest went for the new one
        self.assertIn(url + "?x", self.c.tries)

    def test_a_server_that_says_too_many_is_left_alone_a_while(self):
        """HTTP 429 for a picture: nothing more asked of that server until its window is
        over (Retry-After); another server's pictures still come."""
        e = requests.HTTPError("429")
        e.response = types.SimpleNamespace(status_code=429, headers={"Retry-After": "30"})
        self.net["https://busy/1.png"] = e
        self.net["https://busy/2.png"] = Answer(b"PNG")
        self.net["https://calm/1.png"] = Answer(b"PNG")
        self.get("https://busy/1.png")
        self.assertEqual(self.c.why["https://busy/1.png"], ("network", "HTTP 429"))
        before = len(self.c.opened)
        self.get("https://busy/2.png")
        self.assertEqual(len(self.c.opened), before)  # not asked at all
        self.assertEqual(self.c.why["https://busy/2.png"], ("network", "HTTP 429"))
        self.get("https://calm/1.png")
        self.assertEqual(self.c.opened[-1][0], "https://calm/1.png")
        self.assertEqual(images._retry_after({"Retry-After": "x"}), 60.0)
        self.assertEqual(images._retry_after({"Retry-After": "99999"}), 900.0)

    def test_when_the_server_counts_anew(self):
        """GoToSocial says it as a date, with no Retry-After: a minute was guessed."""
        from datetime import UTC, datetime, timedelta
        at = (datetime.now(UTC) + timedelta(seconds=200)).isoformat().replace("+00:00", "Z")
        for said, want in ((at, 200), (str(int(time.time()) + 200), 200), ("200", 200),
                           ("soon", 60), ("", 60), ("9" * 400, 900), ("nan", 60),
                           ("-5", 60), ("2001-01-01T00:00:00Z", 60)):
            self.assertAlmostEqual(images._retry_after({"X-RateLimit-Reset": said}), want,
                                   delta=2, msg=said[:30])
        self.assertEqual(images._retry_after({"Retry-After": "30", "X-RateLimit-Reset": at}), 30)
        self.assertEqual(images._retry_after({"Retry-After": "nan"}), 60)
        self.assertEqual(images._retry_after({  # our clock is wrong: by the server's own
            "X-RateLimit-Reset": "2020-01-01T00:02:00Z",
            "Date": "Wed, 01 Jan 2020 00:00:00 GMT"}), 120)

    def test_odd_counts_break_nothing(self):
        for limit, left in (("9" * 400, "1"), ("0", "0"), ("-1", "5"), ("x", "1"),
                            ("300", "1e9"), ("9" * 5000, "1")):
            self.c._heed("https://odd/1", Answer(headers={
                "X-RateLimit-Limit": limit, "X-RateLimit-Remaining": left}))
        self.assertEqual(self.c.host_quiet("https://odd/1"), 0)

    def test_each_server_on_the_way_is_counted_as_its_own(self):
        """Files handed out by a redirect: the first server's count was not seen, and the
        storage's 429 shut the first server."""
        class Hop(Answer):
            is_redirect = False

            def close(self):
                pass
        first = Hop(status=302, headers={"Location": "https://s3.test/1", "X-RateLimit-Limit":
                                         "300", "X-RateLimit-Remaining": "9"})
        first.is_redirect = True
        last = Hop(status=429, headers={"Retry-After": "50"})
        session = mock.Mock()
        session.get.side_effect = [first, last]
        self.c.core.own_hosts = lambda: ()
        with mock.patch.object(images.remote, "pinned", return_value=session), \
                mock.patch.object(images.remote, "check"):
            images.Cache._open(self.c, "https://my.test/1", 5)
        self.assertGreater(self.c.host_quiet("https://s3.test/2"), 45)
        self.assertGreater(self.c.host_quiet("https://my.test/1"), 45)  # this very file
        self.assertEqual(self.c.host_quiet("https://my.test/2"), 0)
        self.assertTrue(self.c._ahead_waits("https://my.test/2"))

    def test_a_video_whose_copy_is_on_its_way_waits_too(self):
        """A click starts the stream and the copy at once: refused both, the player got
        the copy's own future, which waited for nothing."""
        url, go, on = "https://a/both.mp4", threading.Event(), threading.Event()

        def slow(_u):
            on.set()
            go.wait(10)
            return Answer(status=429, headers={"Retry-After": "100"})
        self.net[url] = slow
        timers = []
        with mock.patch.object(images.threading, "Timer",
                               side_effect=lambda s, fn, args: timers.append((s, fn, args))
                               or mock.Mock()):
            self.c.prefetch_video([url])
            on.wait(10)
            fut = self.c.video_fetch(url)
            self.assertIs(self.c.video_fetch(url), fut)
            go.set()
            end = time.monotonic() + 10
            while not timers and time.monotonic() < end:
                time.sleep(0.01)
        self.assertEqual(len(timers), 1)
        self.assertFalse(fut.done())

    def test_fetching_ahead_leaves_some_for_what_is_looked_at(self):
        """The previews of a night's posts took all 300 files a server gives out in 5
        minutes, and no video opened (the author, 26.12)."""
        def left(n, data=b"PNG"):
            return Answer(data, headers={"X-RateLimit-Limit": "300", "X-RateLimit-Reset": "200",
                                         "X-RateLimit-Remaining": str(n)})
        asked = lambda: [u for u, _t in self.c.opened]  # noqa: E731
        with mock.patch.object(images, "fetch_picture",
                               side_effect=lambda _d, u, op, _r: op(u, 1) and None):
            for i, n in enumerate((200, 101, 100, 99)):
                self.net[f"https://a/{i}.png"] = left(n)
                self.c._prefetch_one(f"https://a/{i}.png")
            self.net["https://b/1.png"] = Answer(b"PNG")
            self.c._prefetch_one("https://b/1.png")  # another server: as before
        self.assertEqual(asked(), ["https://a/0.png", "https://a/1.png", "https://a/2.png",
                                   "https://b/1.png"])
        self.net["https://a/v.mp4"] = left(50)
        self.assertIsNone(self.c._fetch_video("https://a/v.mp4", ahead=True))
        self.assertNotIn("https://a/v.mp4", asked())
        self.assertFalse(self.c.video_disk_first("https://a/v.mp4"))
        self.assertTrue(self.c.video_fetch("https://a/v.mp4").result(timeout=10))  # watched
        self.get("https://a/seen.png")  # …and what is on the screen
        self.assertIn("https://a/seen.png", asked())
        self.c._short_hosts["a"] = 0  # counted anew
        self.assertFalse(self.c._ahead_waits("https://a/4.png"))

    def test_a_watched_video_waits_for_a_server_that_says_too_many(self):
        from fedtail.i18n import _
        url = "https://a/w.mp4"
        self.net[url] = Answer(status=429, headers={"X-RateLimit-Reset": "100"})
        timers = []
        with mock.patch.object(images.threading, "Timer",
                               side_effect=lambda s, fn, args: timers.append((s, fn, args))
                               or mock.Mock()):
            fut = self.c.video_fetch(url)
            end = time.monotonic() + 10
            while not timers and time.monotonic() < end:
                time.sleep(0.01)
            self.assertAlmostEqual(timers[0][0], 100, delta=2)
            self.assertFalse(fut.done())
            self.assertIs(self.c.video_fetch(url), fut)  # a second click: the same wait
            self.assertTrue(self.c.video_disk_first(url))  # no stream to be refused
            self.assertNotEqual(self.c.fetching_words(url), _("video_fetching"))
            asked = len(self.c.opened)
            self.assertIsNone(self.c._fetch_video("https://a/other.mp4"))
            self.assertEqual(len(self.c.opened), asked)  # nothing asked meanwhile
            self.net[url] = Answer(b"V", kind="video/mp4")
            self.c._busy_hosts.clear()
            _s, fn, args = timers[0]
            fn(*args)
            self.assertEqual(Path(fut.result(timeout=10)).read_bytes(), b"V")
            self.assertEqual(self.c.fetching_words(url), _("video_fetching"))
            # refused for ever: said to have failed in the end
            self.net["https://c/w.mp4"] = Answer(status=429)
            fut = self.c.video_fetch("https://c/w.mp4")
            for i in range(1, 1 + self.c.VIDEO_WAITS):
                while len(timers) <= i and time.monotonic() < end:
                    time.sleep(0.01)
                self.c._busy_hosts.clear()
                timers[i][1](*timers[i][2])
            self.assertIsNone(fut.result(timeout=10))
        self.assertEqual(len(timers), 1 + self.c.VIDEO_WAITS)

    def test_refused_and_connection_errors(self):
        self.net["https://a/6.png"] = remote.Refused("private address")
        self.net["https://a/7.png"] = requests.ConnectTimeout("slow")
        self.get("https://a/6.png")
        self.assertIn("refused", self.c.why["https://a/6.png"][1])
        self.get("https://a/7.png")
        self.assertEqual(self.c.why["https://a/7.png"], ("network", "ConnectTimeout"))

    def test_originals_go_to_their_own_workers_and_bring_back_their_previews(self):
        prev, orig = "https://a/p.png", "https://a/o.png"
        self.net[prev] = Answer(b"bad preview")  # a format the toolkit can't read
        got, failed = self.get(prev, original=orig)
        self.assertEqual(failed, [prev])
        self.net[prev] = Answer(b"PNGp")
        self.net[orig] = Answer(b"PNGo")
        big, _f = self.get(orig, big=True)
        self.assertEqual(big, [("screen", b"PNGo", images.FEED_SIDE)])
        self.assertIn((orig, images.FEED_SIDE), self.c.big)
        self.assertEqual(got, [("screen", b"PNGp", images.FEED_SIDE)])  # asked again
        self.assertEqual(self.c.opened[-1][1], (6, 12))
        self.assertTrue(any(t == (6, 120) for _u, t in self.c.opened))  # an original waits

    def test_a_request_with_no_answer_is_asked_again(self):
        url = "https://a/8.png"
        key = (url, images.FEED_SIDE)
        self.c.waiting[key] = [(lambda _p: None, None)]
        self.c.asked[key] = time.monotonic() - self.c.STUCK_AFTER - 1
        self.net[url] = Answer(b"PNG8")
        got, _f = self.get(url)
        self.assertTrue(got)
        self.c.waiting[key] = [(lambda _p: None, None)]
        self.c.asked[key] = time.monotonic()
        got, _f = self.get(url + "")  # in memory now
        self.assertTrue(got)

    def test_waiting_for_one_already_asked(self):
        url = "https://a/9.png"
        key = (url, images.FEED_SIDE)
        self.c.waiting[key] = [(lambda _p: None, None)]
        self.c.asked[key] = time.monotonic()
        got, _f = self.get(url)
        self.assertEqual(got, [])
        self.assertEqual(len(self.c.waiting[key]), 2)  # joined the queue, no new request

    def test_handlers_that_fail(self):
        url = "https://a/h.png"
        self.net[url] = Answer(b"PNGh")
        key = (url, images.FEED_SIDE)

        def gone(_p):
            raise RuntimeError("widget deleted")

        def bug(_p):
            raise ValueError("bug")
        seen = []
        self.c.waiting[key] = [(gone, None), (bug, None), (seen.append, None)]
        with self.assertLogs("fedtail.frontends.common.images", "ERROR"):
            self.c._ready(key, ("pic", b"x", 1))
        self.assertEqual(len(seen), 1)  # the others still got theirs
        url2 = "https://a/f.png"
        key2 = (url2, images.FEED_SIDE)

        def fail_gone():
            raise RuntimeError

        def fail_bug():
            raise ValueError
        self.c.waiting[key2] = [(None, fail_gone), (None, fail_bug)]
        with self.assertLogs("fedtail.frontends.common.images", "ERROR"):
            self.c._failed(key2)
        self.c._ready(key2, None)  # nothing came: as a failure

    def test_slow_window_and_memory_budget(self):
        self.c.mem_budget = 10 * 10 * 4 * 2  # two pictures
        for i in range(4):
            self.c._remember((f"u{i}", 1), ("p",))
        self.assertEqual(len(self.c.mem), 2)
        clock = iter([0.0, 1.0] + [1.0] * 10)
        with mock.patch.object(images.time, "monotonic", lambda: next(clock)):
            self.c._ready(("https://a/s", 1), ("pic", b"s", 1))

    def test_the_newest_waits_least_but_nobody_starves(self):
        now = time.monotonic()
        self.c._stacks[False][:] = [("https://a/old", 1, now - 60), ("https://a/new", 1, now)]
        self.net["https://a/old"] = Answer(b"PNGold")
        key, img = self.c._next(False)
        self.assertEqual(key[0], "https://a/old")  # starving: goes first
        self.c._stacks[False][:] = [("https://a/x", 1, now), ("https://a/y", 1, now)]
        key, img = self.c._next(False)
        self.assertEqual((key[0], img), ("https://a/y", None))  # newest; it failed

    def test_two_workers_one_download(self):
        url = "https://a/same.png"
        gate = threading.Event()

        def slow(_u):
            gate.wait(5)
            return Answer(b"PNGs")
        self.net[url] = slow
        out = []
        t = threading.Thread(target=lambda: out.append(self.c._download(url, 100)))
        t.start()
        for _ in range(200):
            if url in self.c._fetching:
                break
            time.sleep(0.005)
        t2 = threading.Thread(target=lambda: out.append(self.c._download(url, 50)))
        t2.start()
        time.sleep(0.05)
        gate.set()
        t.join()
        t2.join()
        self.assertEqual(sorted(x[2] for x in out), [50, 100])
        self.assertEqual(len(self.c.opened), 1)  # the second used the first one's file
        # the first one failed: so does the one that waited for it
        url2 = "https://a/fails.png"
        ev = threading.Event()
        ev.set()
        self.c._fetching[url2] = ev
        with self.assertRaises(requests.ConnectionError):
            self.c._download(url2, 50)

    def test_a_cached_file_that_cant_be_touched(self):
        url = "https://a/t.png"
        file_of(self.c, url).write_bytes(b"PNGt")
        with mock.patch.object(images.os, "utime", side_effect=OSError):
            self.assertEqual(self.c._download(url, 10)[1], b"PNGt")

    def test_closed_and_bookkeeping_limits(self):
        for i in range(4001):
            self.c.big.add((f"b{i}", 1))
        for i in range(2001):
            self.c.related[f"o{i}"] = {"p"}
        for i in range(501):
            self.c.gave_up[f"g{i}"] = []
        self.net["https://a/z.png"] = Answer(b"PNGz")
        self.get("https://a/z.png", big=True, original="https://a/zo.png")
        self.assertLessEqual(len(self.c.big), 2)
        self.assertLessEqual(len(self.c.related), 2001)
        for _ in range(10):
            self.c._give_up("https://a/w", 1, None, None)
        self.assertEqual(len(self.c.gave_up["https://a/w"]), 8)
        self.c.closed = True
        self.c._ask(("https://a/late", 1))  # a timer after the window went: nothing
        self.assertNotIn(("https://a/late", 1), self.c.asked)

    # ---- ahead of time, videos, saving --------------------------------------------------
    def test_a_picture_cut_short_is_neither_decoded_nor_kept(self):
        url = "https://a/half.jpeg"
        self.net[url] = Answer(b"cut jpeg", kind="image/jpeg")
        got, _failed = self.get(url)
        self.assertEqual(got, [])
        self.assertEqual(self.c.why[url], ("network", "cut short"))
        self.assertTrue(self.c.timers)  # asked again later, as after any network trouble
        self.assertFalse(file_of(self.c, url).exists())
        self.net["https://a/half2.jpeg"] = Answer(b"cut too", kind="image/jpeg")
        self.c.prefetch(["https://a/half2.jpeg"])
        self.c.pre_pool.shutdown(wait=True)
        self.assertFalse(file_of(self.c, "https://a/half2.jpeg").exists())

    def test_a_body_shorter_than_its_length_is_refused(self):
        from fedtail.core import remote
        with self.assertRaises(requests.exceptions.ChunkedEncodingError):
            remote.read(Answer(b"12345", length=10), 1000)
        self.assertEqual(remote.read(Answer(b"12345", length=5), 1000), b"12345")

    def test_prefetch(self):
        self.net["https://a/pre.png"] = Answer(b"PNGpre")
        self.net["https://a/page"] = Answer(b"<html>", kind="text/html")
        self.net["https://a/empty.png"] = Answer(b"")
        self.net["https://a/err.png"] = Answer(status=404)
        file_of(self.c, "https://a/have.png").write_bytes(b"x")
        urls = ["https://a/pre.png", "https://a/page", "https://a/empty.png",
                "https://a/err.png", "https://a/have.png", "", "https://a/pre.png"]
        self.c.prefetch(urls)
        self.c.pre_pool.shutdown(wait=True)
        self.assertEqual(file_of(self.c, "https://a/pre.png").read_bytes(), b"PNGpre")
        for u in ("https://a/page", "https://a/empty.png", "https://a/err.png"):
            self.assertFalse(file_of(self.c, u).exists(), u)
        self.assertEqual(sum(1 for u, _t in self.c.opened if u == "https://a/pre.png"), 1)
        self.c._pre_seen.clear()
        self.c._pre_seen.update((str(i), None) for i in range(20001))
        self.c.prefetch([])
        self.assertEqual(len(self.c._pre_seen), 10001)
        self.assertNotIn("0", self.c._pre_seen)
        self.assertIn("20000", self.c._pre_seen)

    def test_videos(self):
        url = "https://a/v/clip.MP4"
        self.net[url] = Answer(chunks=[b"vid", b"eo"], kind="video/mp4")
        self.assertIsNone(self.c.video_local(url))
        self.c.prefetch_video([url, url, ""])
        self.c.video_pool.shutdown(wait=True)
        local = self.c.video_local(url)
        self.assertTrue(local.endswith(".mp4"))
        self.assertEqual(Path(local).read_bytes(), b"video")
        self.c._fetch_video(url)  # there already: nothing
        self.assertEqual(sum(1 for u, _t in self.c.opened if u == url), 1)
        with mock.patch.object(images.os, "utime", side_effect=OSError):
            self.assertEqual(self.c.video_local(url), local)
        self.assertTrue(str(self.c._video_path("https://a/x.weird")).endswith(".bin"))

    def test_videos_too_big_or_failing_leave_nothing(self):
        """Over media.video_max_mb (said by the server, or found while it comes), or an
        error: nothing kept, no half a file."""
        mb = 1 << 20
        for url, ans, most in (
                ("https://a/big1.mp4", Answer(length=images.VIDEO_MAX + 1), None),
                ("https://a/big2.mp4", Answer(chunks=[b"x" * mb] * 3), 2),  # the reader's own
                ("https://a/big3.mp4", Answer(length=5 * mb), 4),
                ("https://a/err.mp4", Answer(status=500), None)):
            self.net[url] = ans
            if most:
                self.core.cfg["ui"]["video_max_mb"] = most
            else:
                self.core.cfg["ui"].pop("video_max_mb", None)
            self.c._fetch_video(url)
            self.assertIsNone(self.c.video_local(url), url)
            self.assertEqual(list(self.c.video_dir.glob("*.part")), [])
        self.core.cfg["ui"]["video_max_mb"] = 4  # within it: kept
        self.net["https://a/fits.mp4"] = Answer(chunks=[b"x" * mb] * 3)
        self.c._fetch_video("https://a/fits.mp4")
        self.assertIsNotNone(self.c.video_local("https://a/fits.mp4"))

    def test_the_watched_video_is_fetched_now_and_again(self):
        """video_fetch (the players, when the server's stream doesn't open): a Future of
        the path, fetched now — not behind the queue of ones fetched ahead — and again
        after a try that failed (a failed one stayed "seen": never asked again, 23.11)."""
        import threading
        url = "https://a/w.mp4"
        self.net[url] = Answer(status=500)
        self.assertIsNone(self.c.video_fetch(url).result(timeout=10))  # failed…
        self.net[url] = Answer(chunks=[b"wat", b"ch"], kind="video/mp4")
        got = self.c.video_fetch(url).result(timeout=10)  # …asked again
        self.assertEqual(Path(got).read_bytes(), b"watch")
        self.assertIs(self.c.video_fetch(url), self.c._video_futs[url])  # there: kept
        # the ahead-fetching queue busy: the watched one doesn't wait behind it
        hold = threading.Event()
        self.c.video_pool.submit(hold.wait, 10)
        later = "https://a/later.mp4"
        self.net[later] = Answer(b"L", kind="video/mp4")
        self.c.prefetch_video([later])
        self.assertFalse(self.c._video_futs[later].running())  # queued
        self.assertEqual(Path(self.c.video_fetch(later).result(timeout=10)).read_bytes(), b"L")
        hold.set()
        self.core.cfg["ui"]["video_disk_mb"] = 0
        self.assertIsNone(self.c.video_fetch("https://a/off.mp4"))
        self.assertIsNone(self.c.video_fetch(""))

    def test_a_video_through_a_proxy_is_fetched_to_disk_first(self):
        """ui.video_via (a tester, 01.12: the players don't go through a SOCKS proxy and
        waited for a blocked server): "auto" — the disk copy first only with a proxy in
        use; "disk" — always; "server" — never; no disk for videos — never."""
        from unittest import mock
        ui = self.core.cfg["ui"]
        with mock.patch("urllib.request.getproxies", return_value={}):
            self.assertFalse(self.c.video_disk_first())
            ui["video_via"] = "disk"
            self.assertTrue(self.c.video_disk_first())
        with mock.patch("urllib.request.getproxies",
                        return_value={"https": "socks5h://127.0.0.1:9050"}):
            ui["video_via"] = "auto"
            self.assertTrue(self.c.video_disk_first())
            ui["video_via"] = "server"
            self.assertFalse(self.c.video_disk_first())
            ui["video_via"], ui["video_disk_mb"] = "auto", 0
            self.assertFalse(self.c.video_disk_first())

    def test_every_tenth_video_prunes(self):
        self.c._videos_written = 9
        self.net["https://a/t.mp4"] = Answer(b"v")
        with mock.patch.object(self.c, "prune_videos") as prune:
            self.c._fetch_video("https://a/t.mp4")
        prune.assert_called_once()
        self.core.cfg["ui"]["video_disk_mb"] = 0
        self.c.prefetch_video(["https://a/off.mp4"])  # videos to disk are off
        self.assertNotIn("https://a/off.mp4", self.c._video_seen)

    def test_save(self):
        folder = Path(self._tmp.name) / "saved"
        cached = "https://a/c/cat.png"
        file_of(self.c, cached).write_bytes(b"CAT")
        path = self.c.save(cached, folder).result(timeout=10)
        self.assertEqual(path.read_bytes(), b"CAT")
        self.net["https://a/d/dog"] = Answer(chunks=[b"DO", b"G"], kind="image/jpeg")
        path = self.c.save("https://a/d/dog", folder).result(timeout=10)
        self.assertEqual(path.read_bytes(), b"DOG")
        self.assertEqual(path.suffix, ".jpg")
        self.net["https://a/huge.bin"] = Answer(chunks=[b"x"] * 3, kind="video/mp4")
        with mock.patch.object(images, "SAVE_MAX", 2):
            with self.assertRaises(remote.Refused):
                self.c.save("https://a/huge.bin", folder).result(timeout=10)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), sorted(
            [path.name, "cat.png"]))  # no half file left

    # ---- the disk within its size -----------------------------------------------------
    def test_prune_keeps_what_was_used_last(self):
        d = self.c.cache_dir
        names = [hashlib.sha1(str(i).encode()).hexdigest() for i in range(10)]
        for i, n in enumerate(names):
            (d / n).write_bytes(b"x" * 1000)
            os.utime(d / n, (1000 + i, 1000 + i))
        (d / "not-ours.txt").write_bytes(b"x" * 100000)
        self.core.cfg["ui"]["image_disk_mb"] = 0
        self.assertEqual(self.c.prune_disk(), 0)  # no limit
        with mock.patch.object(images.Cache, "_prune", wraps=self.c._prune):
            gone = self.c._prune(d, 5000, lambda p: len(p.name) == 40, "test")
        self.assertEqual(gone, 6)  # down to 80 % of the limit, the oldest first
        self.assertEqual(sorted(p.name for p in d.iterdir() if len(p.name) == 40),
                         sorted(names[6:]))
        self.assertTrue((d / "not-ours.txt").exists())
        self.assertEqual(self.c._prune(d, 10**9, lambda p: True, "test"), 0)
        self.assertEqual(self.c._prune(d / "missing", 10, lambda p: True, "test"), 0)

    def test_prune_survives_files_going_away(self):
        d = self.c.cache_dir
        a = d / ("a" * 40)
        a.write_bytes(b"x" * 100)
        real_stat, real_unlink = Path.stat, Path.unlink

        def stat(p, *args, **kw):
            if p.name == "b" * 40 and not kw:  # there for is_file, gone a moment later
                raise OSError("gone")
            return real_stat(p, *args, **kw)
        (d / ("b" * 40)).write_bytes(b"x")
        with mock.patch.object(Path, "stat", stat), \
                mock.patch.object(Path, "unlink", side_effect=OSError("busy")):
            self.assertEqual(self.c._prune(d, 10, lambda p: len(p.name) == 40, "t"), 0)
        self.assertTrue(a.exists())
        del real_unlink

    def test_every_few_hundred_writes_prune(self):
        self.c._since_prune = 299
        with mock.patch.object(self.c.big_pool, "submit") as submit:
            self.c._count_write()
        submit.assert_called_once()
        self.assertEqual(self.c._since_prune, 0)

    def test_where_and_short(self):
        self.assertEqual(images._short("x" * 10), "x" * 10)
        self.assertTrue(images._short("x" * 100).startswith("…"))
        self.assertTrue(images._where("https://h.test/a?sig=1").startswith("h.test/"))
        self.assertTrue(images._where("nonsense").startswith("?/"))

    def test_the_toolkit_must_give_its_four_things(self):
        base = images.Cache.__new__(images.Cache)
        for name, args in (("decode", (b"", 1)), ("size", (None,)), ("later", (1, None))):
            with self.assertRaises(NotImplementedError):
                getattr(base, name)(*args)
        self.assertEqual(base.to_screen("p"), "p")

    def test_open_goes_through_remote(self):
        plain = images.Cache.__new__(images.Cache)
        plain.http = object()
        plain.core = self.core
        with mock.patch.object(images.remote, "open_url", return_value="R") as op:
            self.assertEqual(plain._open("https://x/1", 5), "R")
        self.assertEqual(op.call_args[1]["schemes"], images.MEDIA_SCHEMES)


if __name__ == "__main__":
    unittest.main()
