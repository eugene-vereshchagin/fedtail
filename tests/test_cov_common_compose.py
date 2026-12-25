"""The rules of writing a post (frontends/common/compose.py) beyond tests/test_common.py:
draft names, what an editor starts with, "when to send", a chain's counter, what's
completed as it's typed, the command line's #alias, a picture made to fit the server,
and the languages' names."""

import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from fedtail.frontends.common import compose


class View:
    def __init__(self, draft=None, me=None, **cfg):
        self.draft = draft
        self.me = me
        self.cfg = {"post": cfg}

    def get_draft(self, key):
        return self.draft

    def reply_visibility(self, _post):
        return "nonsense"  # not a visibility: the editor falls back on its default

    def draft_key(self, reply_id, quote_id):
        return f"core:{reply_id}:{quote_id}"

    def tag_suggestions(self, word):
        return [word + "ia"]

    def mention_suggestions(self, word):
        return [(word + "@x.test", "Name"), (word + "2@x.test", "")]

    def emoji_suggestions(self, word):
        return [(word + "_cat", None)]

    def emoji_standard_suggestions(self, _word, _limit=8):
        return []


class ComposeTest(unittest.TestCase):
    def test_draft_keys(self):
        v = View()
        post = types.SimpleNamespace(id="7", warning="")
        self.assertEqual(compose.draft_key(v, edit=post), "edit:7")
        self.assertEqual(compose.draft_key(v, reply_to=post, invite=True), "invite:7")
        self.assertEqual(compose.draft_key(v, quote=post), "core:None:7")

    def test_start_with_text_and_a_bad_visibility(self):
        s = compose.start(View(), "k", start_text="#a3f ")
        self.assertEqual(s.text, "#a3f ")
        self.assertEqual(s.visibility, compose.DEFAULT_VIS)
        d = compose.start(View(draft={"text": "x", "visibility": "private"}), "k")
        self.assertEqual(d.visibility, "followers")  # an old draft's word
        self.assertIsNone(d.language)

    def test_a_circle_s_draft_stays_with_the_circle(self):
        """A draft to a circle never comes back wider: the circle while it is there, else
        the narrowest, and said so."""
        v = View(draft={"text": "x", "visibility": "circle:7"})
        v.supports = lambda cap: cap == "circle_visibility"
        v.circles = [types.SimpleNamespace(ref=types.SimpleNamespace(id="7"), title="Friends")]
        s = compose.start(v, "k")
        self.assertEqual((s.visibility, s.hint), ("circle:7", "draft_restored"))
        v.circles = []
        s = compose.start(v, "k")
        self.assertEqual((s.visibility, s.hint, s.restored),
                         ("direct", "draft_circle_gone", True))
        v.supports = lambda cap: False  # another server, without circles
        self.assertEqual(compose.start(v, "k").visibility, "direct")

    def test_the_line_s_draft_to_a_circle(self):
        from fedtail.frontends.common import split
        v = View(draft={"text": "x", "visibility": "circle:7", split.LINE: True})
        v.supports = lambda cap: cap == "circle_visibility"
        v.circles = [types.SimpleNamespace(ref=types.SimpleNamespace(id="7"), title="Friends")]
        self.assertEqual(split.line_draft(v, None)["visibility"], "circle:7")
        v.circles = []
        self.assertEqual(split.line_draft(v, None)["visibility"], "direct")

    def test_words_taken_to_another_post_go_no_wider_than_it(self):
        """The input line: words typed, then "Reply" on a private post — never wider than
        the post answered (post.reply_never_wider)."""
        from fedtail.frontends.common import split
        post = lambda vis: types.SimpleNamespace(visibility=vis)  # noqa: E731
        v = View(reply_never_wider=True)
        for now, parent, want in (("public", "direct", "direct"),
                                  ("public", "followers", "followers"),
                                  ("followers", "public", "followers"),
                                  ("public", "public", "public"),
                                  ("circle:7", "followers", "circle:7"),
                                  ("circle:7", "direct", "direct"),
                                  ("public", "strange", "followers")):
            self.assertEqual(split.kept_visibility(v, post(parent), now), want, (now, parent))
        self.assertEqual(split.kept_visibility(v, None, "direct"), "direct")
        v = View(reply_never_wider=False)
        self.assertEqual(split.kept_visibility(v, post("direct"), "public"), "public")

    def test_a_reply_s_warning_copied_or_not(self):
        """post.reply_warning: the post's CW carried into the reply ("copy", as
        Mastodon) or not ("none": a talk stayed under its first post's topic)."""
        post = types.SimpleNamespace(id="7", warning="fedtail", author=None, mentions=())
        with mock.patch.object(compose, "reply_prefix", lambda *_a: ("@bob ", "")):
            self.assertEqual(compose.start(View(), "k", reply_to=post).cw, "fedtail")
            self.assertEqual(compose.start(View(reply_warning="none"), "k",
                                           reply_to=post).cw, "")

    def test_when_utc(self):
        self.assertIsNone(compose.when_utc("  "))
        self.assertEqual(compose.when_utc("2030-01-01T12:00:00+04:00"),
                         "2030-01-01T08:00:00.000Z")
        self.assertTrue(compose.when_utc("2030-01-01 12:00").endswith(".000Z"))
        with self.assertRaisesRegex(ValueError, "tomorrow"):
            compose.when_utc("tomorrow")

    def test_a_chain_counts_its_longest_part(self):
        cfg = {"post": {"chain": True, "camelcase_hint": False}}
        text = "a" * 10 + "\n\n---\n\n" + "b" * 30
        c = compose.count(text, "cw", 20, cfg)
        if c.parts > 1:
            self.assertEqual(c.n, 32)
            self.assertTrue(c.over)
        self.assertEqual(compose.count("x", "", 5, cfg).parts, 1)

    def test_tokens_and_suggestions(self):
        self.assertEqual(compose.token_at_end("say :a"), (None, None))  # too short
        self.assertEqual(compose.token_at_end("say :ca"), (":", "ca"))
        v = View()
        self.assertEqual(compose.suggestions(v, "#", "georg"), [("#georgia", "#georgia")])
        self.assertEqual(compose.suggestions(v, "@", "bo")[0],
                         ("@bo@x.test", "@bo@x.test — Name"))
        self.assertEqual(compose.suggestions(v, ":", "ca"), [(":ca_cat:", ":ca_cat:")])
        off = View(complete_tags=False, complete_mentions=False, complete_emoji=False)
        for sigil in "#@:":
            self.assertEqual(compose.suggestions(off, sigil, "x"), [])
        self.assertFalse(compose.worth_offering([("#tag", "#tag")], "TAG"))
        self.assertTrue(compose.worth_offering([("#tags", "#tags")], "tag"))

    def test_polls_and_languages(self):
        self.assertIsNone(compose.poll_data(False, ["a", "b"], 60, False))
        self.assertIsNone(compose.poll_data(True, ["a", " "], 60, False))
        self.assertEqual(compose.poll_data(True, [" a ", "b"], 60, 1),
                         {"options": ["a", "b"], "expires_in": 60, "multiple": True})
        cfg = {"post": {"languages": ["ru", "en"], "language": "ka"}}
        self.assertEqual(compose.languages(cfg, ["eo", "ru"]), ["ru", "en", "ka", "eo"])
        self.assertEqual(compose.languages({"post": {}}), [])

    def test_put_alias(self):
        self.assertEqual(compose.put_alias("hello", "a3f"), "#a3f hello")
        self.assertEqual(compose.put_alias("#b12/3 hi", "a3f"), "#a3f hi")

    def test_language_label(self):
        self.assertEqual(compose.language_label("ka"), "ქართული (ka)")
        self.assertEqual(compose.language_label("xx"), "Xx (xx)")
        self.assertEqual(compose.language_label("ru", lambda c: "russe"), "Russe (ru)")


class Pictures:
    """The toolkit's pictures for fit_for_server: a picture is (w, h, alpha); its file
    as big as w * h * quality / 1000 bytes."""

    def __init__(self, size=(4000, 3000), alpha=False, loads=True, saves=True, webp=True):
        self._size, self._alpha, self.loads, self.saves = size, alpha, loads, saves
        self.webp = webp
        self.saved = []

    def can(self, kind):
        return kind != "webp" or self.webp

    def size(self, path):
        return self._size

    def load(self, path):
        return (*self._size, self._alpha) if self.loads else None

    def dims(self, img):
        return img[0], img[1]

    def scaled(self, img, w, h):
        return (w, h, img[2])

    def alpha(self, img):
        return img[2]

    def save(self, img, out, kind, quality):
        self.saved.append((kind, quality, img[0], img[1]))
        if not self.saves:
            return False
        Path(out).write_bytes(b"x" * (img[0] * img[1] * quality // 1000))
        return True


class FitTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.pic = self.dir / "photo.jpg"
        self.pic.write_bytes(b"x" * 200_000)

    def caps(self, b=0, px=0, types_=("image/jpeg", "image/png", "image/webp")):
        return types.SimpleNamespace(image_bytes=b, image_pixels=px, media_types=types_)

    def fit(self, caps, imgs, path=None, **kw):
        return compose.fit_for_server(str(path or self.pic), caps, self.dir, imgs, **kw)

    def test_left_as_it_is(self):
        self.assertEqual(self.fit(self.caps(), Pictures()), str(self.pic))  # says nothing
        gif = self.dir / "a.GIF"
        gif.write_bytes(b"g")
        self.assertEqual(self.fit(self.caps(1, 1), Pictures(), gif), str(gif))
        self.assertEqual(self.fit(self.caps(10**9, 10**9), Pictures()), str(self.pic))
        no_size = Pictures()
        no_size.size = lambda p: None
        self.assertEqual(self.fit(self.caps(1, 1), no_size), str(self.pic))
        self.assertEqual(self.fit(self.caps(1), Pictures(loads=False)), str(self.pic))
        self.assertEqual(self.fit(self.caps(1), Pictures(saves=False)), str(self.pic))

    def test_too_many_pixels(self):
        imgs = Pictures()
        out = self.fit(self.caps(px=1_000_000), imgs)
        self.assertRegex(out, r"upload-photo-[0-9a-f]{6}\.jpg$")
        _k, _q, w, h = imgs.saved[0]
        self.assertLessEqual(w * h, 1_000_000)

    def test_too_heavy_jpeg_loses_quality(self):
        imgs = Pictures(size=(1000, 1000))
        self.fit(self.caps(b=70_000), imgs)
        self.assertEqual([q for _k, q, _w, _h in imgs.saved], [90, 75, 60])
        imgs = Pictures(size=(1000, 1000))
        self.fit(self.caps(b=1), imgs)  # never fits: stops at the lowest quality
        self.assertEqual([q for _k, q, _w, _h in imgs.saved], [90, 75, 60, 45, 30])

    def test_too_heavy_png_gets_smaller(self):
        imgs = Pictures(size=(1000, 1000), alpha=True)
        out = self.fit(self.caps(b=50_000), imgs)
        self.assertTrue(out.endswith(".png"))
        self.assertTrue(all(k == "png" for k, *_r in imgs.saved))
        self.assertLess(imgs.saved[-1][2], 1000)


    # ---- lighter by its kind: post.photo_*, post.png_* (25.11) -----------------------
    def test_a_photo_made_webp_and_smaller(self):
        imgs = Pictures(size=(4000, 3000))
        out = self.fit(self.caps(), imgs, fmt="webp", quality=80, max_side=2560)
        self.assertTrue(out.endswith(".webp"))
        self.assertEqual(imgs.saved, [("webp", 80, 2560, 1920)])

    def test_made_anew_though_it_fits(self):
        """The format asked: made anew even when nothing is too big — that is what
        leaves the EXIF home."""
        imgs = Pictures(size=(800, 600))
        out = self.fit(self.caps(), imgs, fmt="jpeg", quality=80, max_side=2560)
        self.assertTrue(out.endswith(".jpg"))
        self.assertEqual(imgs.saved, [("jpeg", 80, 800, 600)])
        imgs = Pictures(size=(800, 600))  # nothing asked, nothing too big: as it is
        self.assertEqual(self.fit(self.caps(), imgs, fmt="", max_side=2560), str(self.pic))
        self.assertEqual(imgs.saved, [])

    def test_webp_only_where_it_is_taken_and_written(self):
        imgs = Pictures()
        out = self.fit(self.caps(types_=["image/jpeg", "image/png"]), imgs, fmt="webp",
                       quality=80)
        self.assertTrue(out.endswith(".jpg"))  # the server doesn't say WebP
        self.assertEqual(imgs.saved[0][:2], ("jpeg", 80))
        imgs = Pictures(webp=False)  # the toolkit can't write it (GTK without the loader)
        self.assertTrue(self.fit(self.caps(), imgs, fmt="webp").endswith(".jpg"))
        imgs = Pictures()
        self.assertTrue(self.fit(self.caps(types_=["image/*"]), imgs,
                                 fmt="webp").endswith(".webp"))

    def test_transparency_never_as_jpeg(self):
        imgs = Pictures(size=(800, 600), alpha=True)
        self.assertTrue(self.fit(self.caps(), imgs, fmt="jpeg").endswith(".png"))
        imgs = Pictures(size=(800, 600), alpha=True)  # WebP keeps it
        self.assertTrue(self.fit(self.caps(), imgs, fmt="webp").endswith(".webp"))

    def test_two_files_of_one_name_two_copies(self):
        other = self.dir / "sub"
        other.mkdir()
        (other / "photo.jpg").write_bytes(b"x")
        one = self.fit(self.caps(), Pictures(), fmt="jpeg")
        two = self.fit(self.caps(), Pictures(), other / "photo.jpg", fmt="jpeg")
        self.assertNotEqual(one, two)

    def test_each_kind_by_its_own_settings(self):
        cfg = {"post": {"resize_images": True,
                        "photo_format": "webp", "photo_quality": 70, "photo_max_side": 1000,
                        "png_format": "png", "png_quality": 80, "png_max_side": 0}}
        png, gif, video = self.dir / "shot.PNG", self.dir / "a.gif", self.dir / "v.mp4"
        for p in (png, gif, video):
            p.write_bytes(b"x")
        imgs = Pictures(size=(4000, 3000))
        media = [(str(self.pic), "alt"), (str(png), ""), (str(gif), ""), (str(video), "")]
        out = compose.fit_media(media, cfg, self.caps(), self.dir, imgs)
        self.assertTrue(out[0][0].endswith(".webp"))
        self.assertEqual(out[0][1], "alt")  # the description goes with it
        self.assertTrue(out[1][0].endswith(".png"))
        self.assertEqual(out[2:], media[2:])  # an animation, a video: as they are
        self.assertEqual(imgs.saved, [("webp", 70, 1000, 750), ("png", 80, 4000, 3000)])
        # every switch off: nothing touched, the toolkit not even asked
        off = {"post": {"resize_images": False, "photo_format": "", "photo_max_side": 0,
                        "png_format": "", "png_max_side": 0}}
        self.assertEqual(compose.fit_media(media, off, self.caps(1, 1), self.dir, None),
                         media)



class PanelPlaceTest(unittest.TestCase):
    """The inline editor's place: dragged anywhere, kept as shares of the room around it
    (a tester, 01.12: pinned in the middle it hid the lane)."""

    class State:
        def __init__(self):
            self.s = {}

        def get_state(self, k, default=None):
            return self.s.get(k, default)

        def set_state(self, k, v):
            self.s[k] = v

    def test_the_middle_then_where_it_was_put_and_back(self):
        v = self.State()
        self.assertEqual(compose.panel_xy(v, 1000, 800, 600, 400), (200, 200))  # middle
        self.assertEqual(compose.panel_moved(v, 400, -50, 1000, 800, 600, 400), (400, 0))
        self.assertEqual(v.s[compose.PANEL_AT], [1.0, 0.0])  # the top right corner
        # the window resized: the same corner
        self.assertEqual(compose.panel_xy(v, 1400, 900, 600, 400), (800, 0))
        self.assertEqual(compose.panel_moved(None, 5000, 5000, 1000, 800, 600, 400),
                         (400, 400))  # clamped, and not kept without a view
        self.assertEqual(v.s[compose.PANEL_AT], [1.0, 0.0])
        compose.panel_centred(v)
        self.assertEqual(compose.panel_xy(v, 1000, 800, 600, 400), (200, 200))
        v.s[compose.PANEL_AT] = "nonsense"  # whatever was kept: the middle
        self.assertEqual(compose.panel_xy(v, 1000, 800, 600, 400), (200, 200))

if __name__ == "__main__":
    unittest.main()
