"""Everything that comes from outside, spoilt at random: a parser may refuse it, in its own
words — never fall with an error nobody waits for, never let through what it is there to
keep out. The seeds are fixed: a failure comes again by the same number."""
import copy
import io
import json
import random
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

from fedtail.core import rss
from fedtail.core.sync import crypto
from fedtail.frontends import richtext, themepack
from fedtail.protocols.mastodon import adapter, stream
from fedtail.protocols.nostr import events

from . import test_web
from .test_core import BOB, status
from .test_sync import need_crypto

JUNK = (None, True, -1, 0, 2 ** 70, 10 ** 400, -10 ** 400, 1.5, float("inf"),
        "", "x", "\x00", "\ud800", "\u202e", "9" * 400,
        [], [None], [[]], {}, {"id": None}, {"url": 5}, "javascript:alert(1)", "2026-99-99T")


def spoilt(rnd, obj, times=3):
    """A copy of a JSON value with a few of its parts, at any depth, made junk or gone."""
    obj = copy.deepcopy(obj)
    places = []

    def walk(x):
        for k in (list(x) if isinstance(x, dict) else range(len(x))):
            places.append((x, k))
            if isinstance(x[k], (dict, list)):
                walk(x[k])
    walk(obj)
    for x, k in rnd.sample(places, min(times, len(places))):
        if isinstance(x, dict) and rnd.random() < 0.3:
            x.pop(k, None)
        else:
            x[k] = copy.deepcopy(rnd.choice(JUNK))
    return obj


def bitten(rnd, data):
    """Bytes with some changed, cut out, doubled, or the end lost."""
    b = bytearray(data)
    for _ in range(rnd.randint(1, 6)):
        i = rnd.randrange(len(b) + 1)
        what = rnd.randrange(4)
        if what == 0 and i < len(b):
            b[i] = rnd.randrange(256)
        elif what == 1:
            del b[i:i + rnd.randrange(20)]
        elif what == 2:
            b[i:i] = b[i:i + rnd.randrange(40)]
        elif rnd.random() < 0.2:
            del b[i:]
    return bytes(b)


POST = dict(
    status("10", BOB, text='<p>hi <a href="https://e.test/x" class="mention">@a</a></p>'),
    media_attachments=[{"id": "m", "type": "image", "url": "https://e.test/a.png",
                        "preview_url": "https://e.test/s.png", "description": "d",
                        "meta": {"original": {"width": 10, "height": 20},
                                 "focus": {"x": 0.1, "y": 0.2}, "duration": 3.5}}],
    poll={"id": "p", "expires_at": "2026-12-26T10:00:00Z", "expired": False, "multiple": False,
          "votes_count": 3, "voted": True, "own_votes": [0],
          "options": [{"title": "a", "votes_count": 1}, {"title": "b", "votes_count": None}]},
    card={"url": "https://e.test", "title": "t", "description": "d", "image": None},
    emojis=[{"shortcode": "a", "url": "https://e.test/e.png", "static_url": ""}],
    emoji_reactions=[{"name": "👍", "count": 2, "me": False}],
    tags=[{"name": "x", "url": "https://e.test/t"}], edited_at=None, language="en",
    mentions=[{"id": "1", "acct": "a", "username": "a", "url": "https://e.test/@a"}],
    filtered=[{"filter": {"title": "f", "filter_action": "warn"}, "keyword_matches": ["x"]}],
    quote={"state": "accepted", "quoted_status": status("9", BOB)})


class ParsersTest(unittest.TestCase):
    def each(self, times, fn):
        for seed in range(times):
            try:
                fn(random.Random(seed))
            except Exception as e:
                raise AssertionError(f"seed {seed}: {type(e).__name__}: {e}") from e

    def test_posts_people_and_notifications(self):
        boost = dict(status("11", BOB), reblog=POST)
        note = {"id": "5", "type": "favourite", "created_at": "2026-12-26T10:00:00Z",
                "account": dict(BOB), "status": POST}

        def one(rnd):
            for good, read in ((POST, adapter.post), (boost, adapter.post),
                               (dict(BOB), adapter.account), (note, adapter.activity)):
                read(spoilt(rnd, good))
        self.each(700, one)

    def test_every_junk_in_every_place(self):
        """Not at random: each value of JUNK put in place of each part of a post."""
        def places(x, at=()):
            for k in (list(x) if isinstance(x, dict) else range(len(x))):
                yield (*at, k)
                if isinstance(x[k], (dict, list)):
                    yield from places(x[k], (*at, k))
        for at in list(places(POST)):
            for junk in JUNK:
                bad = copy.deepcopy(POST)
                x = bad
                for k in at[:-1]:
                    x = x[k]
                x[at[-1]] = copy.deepcopy(junk)
                try:
                    adapter.post(bad)
                except Exception as e:
                    raise AssertionError(f"{at} = {str(junk)[:30]!r}: {e!r}") from e

    def test_marked_up_text(self):
        bits = ["<", ">", "</", "<p>", "<a href=", '"', "'", "javascript:", "JaVaScRiPt:", "&#106;",
                "<script>", "</script>", "<img src=x onerror=alert(1)>", " onclick=",
                "<svg/onload=",
                "<style>", "<!--", "-->", "<![CDATA[", "&lt;", "&", ";", "\x00", "\n", "text", "=",
                '<a href="https://e.test">', "</a>", "data:text/html,", "\u202e", "`", "<iframe"]

        def one(rnd):
            text = "".join(rnd.choice(bits) for _ in range(rnd.randint(1, 40)))
            for markup in (False, True):
                out = richtext.clean(text, markup=markup)
                tags = test_web_tags(out)
                for name, attrs in tags:
                    self.assertNotIn(name, ("script", "style", "iframe", "svg", "object"), text)
                    for k, v in attrs:
                        self.assertFalse(k.startswith("on"), (text, out))
                        if k in ("href", "src"):
                            self.assertNotIn("".join((v or "").split()).lower()[:11],
                                             ("javascript:",), (text, out))
        self.each(2500, one)

    def test_feeds(self):
        feed = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>
            <link>https://e.test/</link><item><title>A &amp; B</title><link>https://e.test/1</link>
            <pubDate>Sat, 26 Dec 2026 10:00:00 GMT</pubDate><guid>1</guid>
            <description>&lt;p&gt;hi&lt;/p&gt;</description></item></channel></rss>"""
        self.assertEqual(len(rss.parse(feed, "https://e.test/feed")), 1)
        self.each(1500, lambda rnd: rss.parse(bitten(rnd, feed), "https://e.test/feed"))

    def test_the_streams_frames(self):
        good = (b"\x81\x05hello" + b"\x89\x02hi" + b"\x01\x03abc" + b"\x80\x03def" +
                b"\x81\x7e\x00\x80" + b"x" * 128 + b"\x88\x00")

        class Sock:
            def __init__(self, data):
                self.data = io.BytesIO(data)

            def recv(self, n):
                return self.data.read(n)  # b"" at the end: closed

            def sendall(self, _data):
                pass

        def one(rnd):
            ws = stream.WebSocket.__new__(stream.WebSocket)
            ws.sock, ws.buf, ws._send_lock = Sock(bitten(rnd, good)), b"", threading.Lock()
            with self.assertRaises(stream.StreamError):  # its end, at the latest
                while True:
                    _opcode, data = ws.frame()
                    self.assertLessEqual(len(data), len(good) * 8)
        self.each(1500, one)

    def test_the_streams_events(self):
        update = json.dumps(POST)

        def one(rnd):
            for payload in (bitten(rnd, update.encode()).decode("utf-8", "replace"),
                            spoilt(rnd, POST, 40), rnd.choice(JUNK)):
                told = stream.told_post(payload)
                self.assertTrue(told is None or all(isinstance(x, str) for x in told))
                self.assertIsInstance(stream.changed_post(payload), str)
        self.each(300, one)

    def test_nostr_events(self):
        ev = events.make("01" * 32, 1, "hello", [["e", "ab" * 32, "", "root"], ["p", "cd" * 32]])
        self.assertTrue(events.valid(ev))

        def one(rnd):
            bad = spoilt(rnd, ev, 2)
            if events.valid(bad):  # nothing it signs was changed then
                self.assertEqual({k: bad.get(k) for k in ("id", "pubkey", "content", "tags")},
                                 {k: ev[k] for k in ("id", "pubkey", "content", "tags")})
        self.each(400, one)

    def test_a_themes_zip(self):
        theme = (Path(themepack.__file__).parent.parent / "data/themes").glob("*.toml")
        body = next(iter(sorted(theme))).read_bytes()
        good = io.BytesIO()
        with zipfile.ZipFile(good, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("mine.toml", body)
            z.writestr("mine/pic.png", b"\x89PNG\r\n\x1a\n")
            z.writestr("../out.toml", "x")
        with tempfile.TemporaryDirectory() as d:
            pack, target = Path(d) / "in.zip", Path(d) / "a/themes"

            def one(rnd):
                pack.write_bytes(bitten(rnd, good.getvalue()))
                try:
                    themepack.unpack(pack, replace=True, target=target)
                except themepack.PackError:
                    pass
            self.each(300, one)
            outside = [p for p in Path(d).rglob("*") if p.is_file() and p != pack
                       and target not in p.parents]
            self.assertEqual(outside, [])


def test_web_tags(markup):
    """[(tag, attributes)] as a browser's parser sees them."""
    from html.parser import HTMLParser
    got = []

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            got.append((tag, attrs))
    P(convert_charrefs=True).feed(markup)
    return got


test_web_tags.__test__ = False  # (a helper: no test runner's)


@need_crypto
class SealedTest(unittest.TestCase):
    """What a sync server hands back is only ever what a device of mine sealed."""

    def spoil_each(self, blob, open_):
        for i in range(len(blob)):  # every byte of it is watched over
            bad = bytearray(blob)
            bad[i] ^= 1
            with self.assertRaises(crypto.BadBlob, msg=f"byte {i}"):
                open_(bytes(bad))
        for n in range(len(blob)):  # …and its length
            with self.assertRaises(crypto.BadBlob, msg=f"cut at {n}"):
                open_(blob[:n])
        with self.assertRaises(crypto.BadBlob):
            open_(blob + b"\0")

    def test_a_blob(self):
        key = crypto.new_key()
        blob = crypto.seal(key, [{"read": ["1"]}])
        self.spoil_each(blob, lambda b: crypto.unseal(key, b))
        with self.assertRaises(crypto.BadBlob):
            crypto.unseal(crypto.new_key(), blob)

    def test_a_picture(self):
        key = crypto.new_key()
        blob = crypto.seal_media(key, b"picture")
        self.assertEqual(crypto.unseal_media(key, blob), b"picture")
        self.spoil_each(blob, lambda b: crypto.unseal_media(key, b))
        with self.assertRaises(crypto.BadBlob):  # a journal's blob is no picture
            crypto.unseal_media(key, crypto.seal(key, {}))
        with self.assertRaises(crypto.BadBlob):  # …and a picture no journal's blob
            crypto.unseal(key, blob)

    def test_the_key_under_a_password(self):
        key, word = crypto.new_key(), "a long password"
        fast = {**crypto.SCRYPT, "n": 2}  # (the stretching isn't what is tried here)
        with mock.patch.object(crypto, "SCRYPT", fast), \
                mock.patch.object(crypto, "_SCRYPT_OLD", fast):
            blob = crypto.escrow_seal(key, word)
            self.assertEqual(crypto.escrow_open(blob, word), key)
            self.spoil_each(blob, lambda b: crypto.escrow_open(b, word))
            for wrong in ("", None, "a long passwore", word + " ", "0" * 10):
                with self.assertRaises(crypto.BadBlob):
                    crypto.escrow_open(blob, wrong)

    def test_no_nonce_twice(self):
        """AES-GCM with a nonce used twice under one key gives both texts away."""
        key = crypto.new_key()
        n = len(crypto.MAGIC) + 8
        seen = [crypto.seal(key, {"same": 1})[n:n + 12] for _ in range(2000)]
        seen += [crypto.seal_media(key, b"same")[n:n + 12] for _ in range(2000)]
        self.assertEqual(len(set(seen)), len(seen))


class ForeignPageTest(test_web.WebTest):
    """Another site's page in the same browser against the web interface."""

    def ask(self, path, headers, data=None):
        req = urllib.request.Request(self.base + path, headers=headers, data=data)
        try:
            with urllib.request.build_opener(test_web.NoRedirect).open(req, timeout=10) as r:
                return r.status, r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.headers

    def test_nothing_without_the_pass_whatever_the_host(self):
        """DNS rebinding: a site's name turned to 127.0.0.1 brings its page here as "the same
        origin" — with no cookie of ours, which the browser keeps to our own name."""
        for host in ("evil.test", "localhost", "127.0.0.1", "evil.test:80"):
            for path in ("/", "/api/lanes", "/api/lane?name=home", "/app.js",
                         "/pic?u=https://e.test/"):
                code, _h = self.ask(path, {"Host": host})
                self.assertEqual(code, 403, (host, path))
            code, _h = self.ask("/api/post", {"Host": host, "X-Fedtail": "1",
                                              "Origin": f"http://{host}"}, b"{}")
            self.assertEqual(code, 403, host)

    def test_another_origin_gets_no_leave(self):
        """With the pass even: a form of another site can't send X-Fedtail, a script asks for
        leave first (CORS) and gets none — no answer names an origin as allowed."""
        cookie = self.ask(self.srv.web.login_link(self.base)[len(self.base):],
                          {})[1]["Set-Cookie"].split(";")[0]
        mine = {"Cookie": cookie, "Origin": "https://evil.test"}
        code, h = self.ask("/api/lanes", mine)
        self.assertEqual(code, 200)
        self.assertFalse([k for k in h if k.lower().startswith("access-control-")])
        code, h = self.ask("/api/post", dict(mine, **{"Content-Type": "text/plain"}),
                           b'{"text": "not mine"}')
        self.assertEqual(code, 403)
        req = urllib.request.Request(self.base + "/api/post", method="OPTIONS", headers=dict(
            mine, **{"Access-Control-Request-Headers": "x-fedtail",
                     "Access-Control-Request-Method": "POST"}))
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=10)
        self.assertGreaterEqual(e.exception.code, 400)
        self.assertFalse([k for k in e.exception.headers
                          if k.lower().startswith("access-control-")])
        self.assertNotIn("not mine", [s["content"] for s in self.w.statuses.values()])


# (WebTest's own tests aren't run a second time here)
for _name in [n for n in dir(test_web.WebTest) if n.startswith("test_")]:
    setattr(ForeignPageTest, _name, None)

if __name__ == "__main__":
    unittest.main()
