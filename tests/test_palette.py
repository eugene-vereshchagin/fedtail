"""frontends/palette.py: theme colours without a toolkit — and the same as Qt's."""

import unittest

from fedtail.frontends import palette, themefile
from fedtail.frontends.palette import Color, Desktop

try:
    from PySide6.QtGui import QColor, QGuiApplication, QPalette
    HAVE_QT = True
except ImportError:
    HAVE_QT = False

LIGHT = Desktop(base=Color.parse("#ffffff"), window=Color.parse("#eff0f1"),
                text=Color.parse("#232629"), highlight=Color.parse("#3daee9"),
                link=Color.parse("#2980b9"))
DARK = Desktop(base=Color.parse("#1b1e20"), window=Color.parse("#202326"),
               text=Color.parse("#fcfcfc"), highlight=Color.parse("#3daee9"),
               link=Color.parse("#1d99f3"))


class ColorTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(Color.parse("#abc"), Color(0xaa, 0xbb, 0xcc))
        self.assertEqual(Color.parse("#11223380"), Color(0x11, 0x22, 0x33, 0x80))
        self.assertEqual(Color.parse("rgba(1, 2, 3, 0.5)").a, 128)
        self.assertEqual(Color.parse("rgba(1,2,3,200)").a, 200)
        self.assertEqual(Color.parse("rgb(9,8,7)"), Color(9, 8, 7))
        with self.assertRaises(ValueError):
            Color.parse("red")

    def test_css(self):
        self.assertEqual(Color(255, 0, 16).css(), "#ff0010")
        self.assertTrue(Color(1, 2, 3, 128).css().startswith("rgba(1,2,3,0.5"))

    def test_lighter_darker(self):
        grey = Color(100, 100, 100)
        self.assertEqual(grey.lighter(150), Color(150, 150, 150))
        self.assertEqual(grey.darker(200), Color(50, 50, 50))
        # past the top: saturation goes instead
        self.assertEqual(Color(255, 0, 0).lighter(150).r, 255)
        self.assertGreater(Color(255, 0, 0).lighter(150).g, 0)
        self.assertEqual(Color(10, 20, 30).lightness(), 20)
        self.assertEqual(Color(165, 77, 202).lightness(), 140)  # .5 goes up, as in Qt

    def test_readable_and_mix(self):
        self.assertEqual(palette.readable_on(Color(255, 255, 255)).name(), "#111111")
        self.assertEqual(palette.readable_on(Color(0, 0, 0)).name(), "#ffffff")
        self.assertEqual(palette.mix(Color(0, 0, 0), Color(200, 100, 50), 0.5),
                         Color(100, 50, 25))


class ResolveTest(unittest.TestCase):
    def test_every_builtin_theme_resolves(self):
        for name in sorted(p.stem for p in themefile.BUILTIN_DIR.glob("*.toml")):
            data, _w = themefile.load(name)
            for desk in (LIGHT, DARK):
                c = palette.resolve(data["colors"], desk)
                self.assertEqual(set(c), set(data["colors"]), name)
                self.assertTrue(all(isinstance(v, Color) for v in c.values()), name)

    def test_fresh_comment_tint_shows_in_every_theme(self):
        """26.11: Point's colour of the unread is its plain border's grey — a thread's new
        comments, tinted a sixth of it on white, could not be told apart. Every built-in
        theme's tint differs from its card by enough to see; Point's is its accent."""
        for name in sorted(p.stem for p in themefile.BUILTIN_DIR.glob("*.toml")):
            data, _w = themefile.load(name)
            for desk in (LIGHT, DARK):
                c = palette.resolve(data["colors"], desk)
                tint, card = palette.fresh(c), c["card"]
                t = tint.a / 255
                seen = max(abs(round(getattr(tint, ch) * t + getattr(card, ch) * (1 - t))
                               - getattr(card, ch)) for ch in "rgb")
                self.assertGreaterEqual(seen, 10, name)
        point = palette.resolve(themefile.load("point")[0]["colors"], LIGHT)
        self.assertEqual(palette.fresh(point).name(), point["accent"].name())
        own = dict(point, card_fresh=Color(1, 2, 3, 40))
        self.assertEqual(palette.fresh(own), Color(1, 2, 3, 40))

    def test_field_frame_is_plain_in_every_theme(self):
        """29.11, Point on KDE: every field white on a white card, framed 2.75:1 (and
        2:1 smeared at 125 %) — they all read as switched off. A field's frame stands
        3:1 (WCAG 1.4.11) apart from the field and every surface a field is put on, in
        every built-in theme, on a light desktop and a dark one; a field off has a
        background of its own."""
        for name in sorted(p.stem for p in themefile.BUILTIN_DIR.glob("*.toml")):
            data, _w = themefile.load(name)
            for desk in (LIGHT, DARK):
                c = palette.resolve(data["colors"], desk)
                for ground in palette.FIELD_GROUNDS:
                    if ground in c:
                        self.assertGreaterEqual(
                            palette.contrast(c["field_border"], c[ground]),
                            palette.FIELD_FRAME, f"{name}: the frame on {ground}")
                        self.assertGreaterEqual(
                            palette.contrast(c["field_focus"], c[ground]),
                            palette.FIELD_FRAME, f"{name}: the focused frame on {ground}")
                off = palette.field_off(c)
                self.assertGreaterEqual(
                    max(abs(off.r - c["field"].r), abs(off.g - c["field"].g),
                        abs(off.b - c["field"].b)), 12, f"{name}: a field off looks on")
        # a theme that names its frame keeps it, however pale
        own = palette.resolve({"view": "#ffffff", "text": "#000000", "field": "auto",
                               "field_border": "#eeeeee"}, LIGHT)
        self.assertEqual(own["field_border"].name(), "#eeeeee")

    def test_frame_px(self):
        """A frame of one pixel at 125 % falls between two device pixels, half as dark:
        two there; one at whole scales."""
        self.assertEqual([palette.frame_px(s) for s in (1, 2, 3, 1.0, None, "x")],
                         [1, 1, 1, 1, 1, 1])
        self.assertEqual([palette.frame_px(s) for s in (1.25, 1.5, 1.75, 2.5)], [2] * 4)

    def test_contrast(self):
        self.assertAlmostEqual(palette.contrast(Color(0, 0, 0), Color(255, 255, 255)), 21)
        self.assertAlmostEqual(palette.contrast(Color(9, 9, 9), Color(9, 9, 9)), 1)

    def test_follows_and_tints(self):
        c = palette.resolve({"text": "#010203", "sidebar_text": "auto", "view": "#000000",
                             "accent": "#ffffff", "header": "auto", "header_end": "auto"},
                            LIGHT)
        self.assertEqual(c["sidebar_text"], Color(1, 2, 3))
        self.assertEqual(c["header"], palette.mix(c["view"], c["accent"], 0.16))
        self.assertEqual(c["header_end"], c["header"])

    def test_chosen_lane_shows_in_the_dark(self):
        """The selected row stands out of the sidebar: KDE's Breeze dark and Adwaita
        dark (the GTK system theme) — before, the two came out nearly one colour."""
        adw = Desktop(base=Color.parse("#1d1d20"), window=Color.parse("#222226"),
                      text=Color.parse("#ffffff"), highlight=Color.parse("#3584e4"),
                      link=Color.parse("#78aeed"))
        for d in (DARK, adw, LIGHT):
            c = palette.auto_colors(d)
            self.assertGreaterEqual(abs(c["selected"].lightness() - c["sidebar"].lightness()),
                                    10, d)

    def test_words(self):
        self.assertEqual(palette.word({"lowercase": True, "t": "== {text} =="}, "t", "Home"),
                         "== home ==")


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class SameAsQtTest(unittest.TestCase):
    """palette.py copies QColor's arithmetic (both windows draw a theme from it, and
    themes were made by looking at Qt): lightness, lighter, darker agree with QColor."""

    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def test_arithmetic(self):
        import random
        rnd = random.Random(7)
        for _ in range(400):
            c = Color(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256))
            q = QColor(c.r, c.g, c.b)
            self.assertEqual(c.lightness(), q.lightness(), c)
            for f in (104, 112, 115, 130, 135, 145, 150, 170, 108):
                for ours, theirs in ((c.lighter(f), q.lighter(f)), (c.darker(f), q.darker(f))):
                    diff = max(abs(ours.r - theirs.red()), abs(ours.g - theirs.green()),
                               abs(ours.b - theirs.blue()))
                    self.assertLessEqual(diff, 2, f"{c} {f}: {ours.css()} vs {theirs.name()}")

    def test_qt_theme_takes_every_builtin(self):
        from fedtail.frontends.qt.theme import Theme
        pal = QPalette()
        for name in sorted(p.stem for p in themefile.BUILTIN_DIR.glob("*.toml")):
            data, _w = themefile.load(name)
            c = Theme(data, pal).c
            self.assertEqual(set(c), set(data["colors"]), name)


if __name__ == "__main__":
    unittest.main()
