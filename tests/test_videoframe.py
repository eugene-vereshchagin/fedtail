"""A still frame taken from a video that has no picture anywhere, and the file's size
(core/videoframe.py, the core's side in origin_media.py, the stand-in's words)."""

import hashlib
import io
import os
import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock

from fedtail import i18n
from fedtail.core import videoframe
from fedtail.core.view import View
from fedtail.frontends.common import cardparts
from fedtail.protocols.mastodon import adapter

from .test_origin_media import MA_FILE, MA_URI, OriginFixture, post, unknown


def jpeg_bytes():
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (8, 4), (200, 30, 30)).save(out, "JPEG")
    return out.getvalue()


class FrameTest(OriginFixture):
    """The author's server knows nothing of the video: a frame is taken from it."""

    def make(self, rules=(), grabber=True):
        core, w = super().make(rules)
        self.docs.clear()
        self.api_docs.clear()
        self.grabbed, self.headed = [], []

        def grab(url, out):
            self.grabbed.append(url)
            with open(out, "wb") as f:
                f.write(jpeg_bytes())
            return True
        core.frame_grabber = grab if grabber else None
        self.enterContext(mock.patch.object(core.frames, "submit", lambda f, *a: f(*a)))

        def head(url, own_hosts=()):
            self.headed.append(url)
            return 12_345_678
        self.enterContext(mock.patch.object(videoframe, "head_size", head))
        return core, w

    def cached(self, core, url):
        name = hashlib.sha1(videoframe.frame_key(url).encode()).hexdigest()
        return core.paths.cache_dir / name

    def test_the_frame_lands_in_the_shared_cache_and_is_the_preview(self):
        core, _w = self.make()
        st = post(MA_URI, unknown(MA_FILE))
        core.media_filled(st)
        self.assertEqual(self.grabbed, [MA_FILE])
        self.assertTrue(self.cached(core, MA_FILE).exists())
        out = core.media_filled(st)
        att = out["media_attachments"][0]
        self.assertEqual(att["preview_url"], videoframe.frame_key(MA_FILE))
        (m,) = View(core).entry(st).media
        self.assertEqual(m.kind, "video")
        self.assertEqual(m.preview, videoframe.frame_key(MA_FILE))  # the adapter keeps it
        self.assertEqual(m.bytes, 12_345_678)
        self.assertEqual(self.grabbed, [MA_FILE])  # once
        self.assertTrue(any(n == "lanes_updated" for n, _p in self.events))

    def test_the_switch_off_no_grab_but_the_size(self):
        core, _w = self.make()
        core.cfg["feed"]["frame_from_video"] = False
        core.media_filled(post(MA_URI, unknown(MA_FILE)))
        self.assertEqual(self.grabbed, [])
        self.assertEqual(self.headed, [MA_FILE])

    def test_no_grabber_the_stand_in_with_the_size(self):
        core, _w = self.make(grabber=False)
        st = post(MA_URI, unknown(MA_FILE))
        core.media_filled(st)
        (m,) = View(core).entry(st).media
        self.assertEqual((m.preview, m.bytes), ("", 12_345_678))
        i18n.setup("en")
        self.assertEqual(cardparts.stand_in_words(core.cfg, m),
                         "▶ video · 12 MB\nclick to play")

    def test_never_to_a_private_network_nor_to_my_own_server(self):
        core, _w = self.make()
        for i, url in enumerate(("https://10.0.0.5/v.mp4", "https://192.168.1.2/v.mp4",
                                 "https://example.test/v.mp4", "https://127.0.0.1/v.mp4")):
            uri = f"https://remote.example/users/x/statuses/{i}"
            core.media_filled(post(uri, unknown(url), str(i + 1)))
        self.assertEqual((self.grabbed, self.headed), ([], []))

    def test_a_frame_gone_from_the_cache_is_taken_again(self):
        core, _w = self.make()
        st = post(MA_URI, unknown(MA_FILE))
        core.media_filled(st)
        self.cached(core, MA_FILE).unlink()
        core.media_filled(st)
        self.assertEqual(self.grabbed, [MA_FILE, MA_FILE])
        self.assertTrue(self.cached(core, MA_FILE).exists())

    def test_a_failure_is_not_tried_again_within_a_day(self):
        core, _w = self.make()
        core.frame_grabber = lambda url, out: self.grabbed.append(url) or False
        st = post(MA_URI, unknown(MA_FILE))
        core.media_filled(st)
        core.media_filled(st)
        self.assertEqual(self.grabbed, [MA_FILE])
        out = core.media_filled(st)
        self.assertIsNone(out["media_attachments"][0]["preview_url"])
        core._origin_media["got"][MA_URI]["items"][MA_FILE]["frame_failed"] -= 2 * 86400
        core.media_filled(st)
        self.assertEqual(self.grabbed, [MA_FILE, MA_FILE])

    def test_a_picture_the_author_gave_is_left_alone(self):
        core, _w = self.make()
        from .test_origin_media import MA_PIC, MASTODON_API
        self.api_docs["https://remote.example/api/v1/statuses/117744881357396786"] = \
            MASTODON_API
        core.media_filled(post(MA_URI, unknown(MA_FILE)))
        self.assertEqual(self.grabbed, [])
        self.assertEqual(
            core.media_filled(post(MA_URI, unknown(MA_FILE)))
            ["media_attachments"][0]["preview_url"], MA_PIC)


class GrabberTest(unittest.TestCase):
    def test_no_ffmpeg_no_grabber(self):
        with mock.patch("shutil.which", return_value=None):
            self.assertIsNone(videoframe.ffmpeg_grabber())

    def test_the_command_line(self):
        calls = []

        def run(argv, **kw):
            calls.append((argv, kw))
            if "-ss" in argv and argv[argv.index("-ss") + 1] == "0":  # the second try
                with open(argv[-1], "wb") as f:
                    f.write(b"jpeg")
            return SimpleNamespace(returncode=0)
        import tempfile
        with tempfile.TemporaryDirectory() as d, \
                mock.patch("shutil.which", return_value="/usr/bin/ffmpeg"), \
                mock.patch.object(subprocess, "run", run):
            grab = videoframe.ffmpeg_grabber()
            out = os.path.join(d, "x")
            self.assertTrue(grab("https://v.example/a.mp4", out))
            with open(out, "rb") as f:
                self.assertEqual(f.read(), b"jpeg")
            self.assertEqual(os.listdir(d), ["x"])  # no part file left
        self.assertEqual(len(calls), 2)  # nothing at 1 s: again at 0
        argv, kw = calls[0]
        self.assertEqual(argv[0], "/usr/bin/ffmpeg")
        self.assertEqual(argv[argv.index("-protocol_whitelist") + 1], "https,tls,tcp")
        self.assertEqual(argv[argv.index("-i") + 1], "https://v.example/a.mp4")
        self.assertIn("-nostdin", argv)
        self.assertNotIn("shell", kw)
        self.assertLessEqual(kw["timeout"], 30)

    def test_a_grab_that_fails_is_false_and_leaves_nothing(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d, \
                mock.patch("shutil.which", return_value="/usr/bin/ffmpeg"), \
                mock.patch.object(subprocess, "run",
                                  side_effect=subprocess.TimeoutExpired("ffmpeg", 25)):
            self.assertFalse(videoframe.ffmpeg_grabber()("https://v.example/a.mp4",
                                                        os.path.join(d, "x")))
            self.assertEqual(os.listdir(d), [])

    def test_the_frames_name(self):
        self.assertEqual(videoframe.frame_key("https://a.example/v.mp4"),
                         "https://a.example/v.mp4#fedtail-frame")

    def test_which_addresses_may_go_to_a_grabber(self):
        self.assertFalse(videoframe.check_url("http://a.example/v.mp4"))
        self.assertFalse(videoframe.check_url("https://localhost/v.mp4"))
        self.assertFalse(videoframe.check_url("https://10.1.2.3/v.mp4"))
        self.assertFalse(videoframe.check_url("https://own.example/v.mp4", {"own.example"}))
        self.assertTrue(videoframe.check_url("https://8.8.8.8/v.mp4"))


class WordsTest(unittest.TestCase):
    def tearDown(self):
        i18n.setup("en")

    def test_the_stand_in_in_both_languages(self):
        cfg = {"ui": {"video_player": "internal"}}
        m = SimpleNamespace(kind="video", bytes=12_345_678)
        bare = SimpleNamespace(kind="video", bytes=0)
        i18n.setup("en")
        self.assertEqual(cardparts.stand_in_words(cfg, m), "▶ video · 12 MB\nclick to play")
        self.assertEqual(cardparts.stand_in_words(cfg, bare), "▶ video\nclick to play")
        i18n.setup("ru")
        self.assertEqual(cardparts.stand_in_words(cfg, m), "▶ видео · 12 МБ\nклик — смотреть")
        self.assertEqual(cardparts.stand_in_words(cfg, bare), "▶ видео\nклик — смотреть")

    def test_sizes(self):
        i18n.setup("en")
        self.assertEqual(cardparts.size_words(0), "")
        self.assertEqual(cardparts.size_words(300), "1 KB")
        self.assertEqual(cardparts.size_words(350_000), "342 KB")
        self.assertEqual(cardparts.size_words(3_500_000), "3.3 MB")
        self.assertEqual(cardparts.size_words(3 << 30), "3.0 GB")

    def test_the_adapter_maps_the_size(self):
        m = adapter.media({"id": "1", "type": "video", "url": "https://a.example/v.mp4",
                           "_fedtail_bytes": 4096})
        self.assertEqual(m.bytes, 4096)
        self.assertEqual(adapter.media({"id": "1", "type": "video"}).bytes, 0)
        framed = adapter.media({"id": "1", "type": "video", "url": "https://a.example/v.mp4",
                                "preview_url": "https://a.example/v.mp4#fedtail-frame"})
        self.assertEqual(framed.preview, "https://a.example/v.mp4#fedtail-frame")


if __name__ == "__main__":
    unittest.main()
