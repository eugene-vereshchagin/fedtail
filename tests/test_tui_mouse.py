"""tui.mouse: what the terminal is asked to tell of the mouse (the terminal and tv).

A tester's urxvt and xterm scrolled and did things of their own as the mouse moved over
fedtail (100, 0.25). "clicks" asks for clicks and the wheel and not for the moves; "off"
leaves the mouse to the terminal."""

import unittest

from fedtail.frontends import tui


class _Driver:
    def __init__(self, mouse=True):
        self._mouse = mouse
        self.out = []

    def _enable_mouse_support(self):
        if self._mouse:
            self.out.append("\x1b[?1000h\x1b[?1003h\x1b[?1015h\x1b[?1006h")

    def write(self, text):
        self.out.append(text)

    def flush(self):
        pass


class _App:
    driver_class = _Driver

    def __init__(self):
        self.ran = None

    def run(self, mouse=True):  # as Textual's App.run
        self.ran = mouse


class MouseTest(unittest.TestCase):
    def test_the_mode_read(self):
        self.assertEqual(tui.mouse_mode({}), "all")
        self.assertEqual(tui.mouse_mode({"tui": {"mouse": "clicks"}}), "clicks")
        self.assertEqual(tui.mouse_mode({"tui": {"mouse": "nonsense"}}), "all")

    def test_clicks_only_turns_the_moves_off_after_textual_turns_them_on(self):
        d = tui.clicks_only(_Driver)()
        d._enable_mouse_support()
        self.assertIn("1003h", d.out[0])  # Textual's own, then
        self.assertEqual(d.out[-1], tui.CLICKS_ONLY)  # moves off, drags on
        self.assertIn("\x1b[?1003l", tui.CLICKS_ONLY)
        quiet = tui.clicks_only(_Driver)(mouse=False)
        quiet._enable_mouse_support()
        self.assertEqual(quiet.out, [])

    def test_run_app(self):
        for mode, mouse, clicks in (("all", True, False), ("clicks", True, True),
                                    ("off", False, False)):
            app = _App()
            tui.run_app(app, {"tui": {"mouse": mode}})
            self.assertIs(app.ran, mouse, mode)
            self.assertEqual(app.driver_class.__name__.startswith("ClicksOnly"), clicks,
                             mode)

    def test_with_textuals_own_driver(self):
        try:
            from textual.drivers.linux_driver import LinuxDriver
        except ImportError:
            self.skipTest("no Textual")
        cls = tui.clicks_only(LinuxDriver)
        self.assertTrue(issubclass(cls, LinuxDriver))
        self.assertIn("_enable_mouse_support", vars(cls))
        self.assertTrue(hasattr(LinuxDriver, "_enable_mouse_support"))  # the hook is there


if __name__ == "__main__":
    unittest.main()
