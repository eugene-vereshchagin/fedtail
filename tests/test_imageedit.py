"""common/imageedit: a picture edited before it is sent (a tester, 102) — one rule,
the same picture from every interface's edit."""

import tempfile
import unittest
from pathlib import Path

try:
    from PIL import Image
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False

from fedtail.frontends.common import imageedit


class NormalTest(unittest.TestCase):
    def test_anything_odd_dropped(self):
        e = imageedit.normal({"rotate": 95, "brightness": 99, "contrast": "x",
                              "marks": [{"kind": "rect", "points": [[0, 0]]},       # one point
                                        {"kind": "bomb", "points": [[0, 0], [1, 1]]},
                                        {"kind": "text", "points": [[0, 0]], "text": " "},
                                        {"kind": "line", "points": [[0, 0], [1, 1]],
                                         "color": "red; drop", "width": 9}],
                              "crop": [0.9, 0.9, 0.1, 0.1]})
        self.assertEqual(e["rotate"], 90)
        self.assertEqual(e["brightness"], imageedit.LIMIT)
        self.assertEqual(e["contrast"], 1.0)
        self.assertEqual([m["kind"] for m in e["marks"]], ["line"])
        self.assertEqual(e["marks"][0]["color"], "#e02020")
        self.assertEqual(e["marks"][0]["width"], 0.05)
        self.assertEqual(e["crop"], [0.1, 0.1, 0.9, 0.9])  # turned the right way

    def test_the_switch(self):
        self.assertFalse(imageedit.enabled({"post": {"picture_editor": False}}))
        self.assertEqual(imageedit.enabled({}), imageedit.available())

    def test_empty(self):
        self.assertTrue(imageedit.is_empty({}))
        self.assertTrue(imageedit.is_empty({"crop": [0, 0, 1, 1], "brightness": 1}))
        self.assertFalse(imageedit.is_empty({"rotate": 180}))
        self.assertTrue(imageedit.is_empty("nonsense"))


@unittest.skipUnless(HAVE_PIL, "Pillow is not installed")
class ApplyTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.pic = self.dir / "photo.jpg"
        Image.new("RGB", (400, 200), (100, 100, 100)).save(self.pic, "JPEG")

    def test_nothing_done_the_file_itself(self):
        self.assertEqual(imageedit.apply(self.pic, {}, self.dir), str(self.pic))

    def test_turn_crop_light(self):
        out = imageedit.apply(self.pic, {"rotate": 90, "crop": [0, 0, 1, 0.5],
                                         "brightness": 2}, self.dir / "out")
        self.assertNotEqual(out, str(self.pic))
        with Image.open(out) as im:
            self.assertEqual(im.size, (200, 200))  # 200×400 turned, its upper half
            self.assertGreater(im.convert("L").getpixel((100, 100)), 150)  # lighter
        self.assertEqual(Image.open(self.pic).size, (400, 200))  # mine untouched

    def test_marks_drawn(self):
        out = imageedit.apply(self.pic, {"marks": [
            {"kind": "rect", "points": [[.1, .1], [.9, .9]], "color": "#ff0000",
             "width": 0.02},
            {"kind": "arrow", "points": [[.2, .5], [.8, .5]], "color": "#00ff00"},
            {"kind": "pen", "points": [[.1, .9], [.2, .8], [.3, .9]]},
            {"kind": "ellipse", "points": [[.3, .3], [.7, .7]]},
            {"kind": "text", "points": [[.4, .2]], "text": "вот", "color": "#ffffff"}]},
            self.dir)
        with Image.open(out) as im:
            r, g, b = im.convert("RGB").getpixel((40, 100))  # the rectangle's left side
            self.assertGreater(r, 180)
            self.assertLess(g, 90)
            r, g, b = im.convert("RGB").getpixel((200, 100))  # the arrow
            self.assertGreater(g, 180)

    def test_a_png_stays_png_with_its_transparency(self):
        png = self.dir / "shot.png"
        Image.new("RGBA", (100, 100), (0, 0, 0, 0)).save(png)
        out = imageedit.apply(png, {"crop": [0, 0, .5, .5]}, self.dir)
        with Image.open(out) as im:
            self.assertEqual(im.format, "PNG")
            self.assertEqual(im.getpixel((5, 5))[3], 0)

    def test_preview(self):
        data = imageedit.preview(self.pic, {"rotate": 90}, max_side=100)
        self.assertTrue(data.startswith(b"\x89PNG"))
        self.assertIsNone(imageedit.preview(self.dir / "none.jpg", {}))


if __name__ == "__main__":
    unittest.main()
