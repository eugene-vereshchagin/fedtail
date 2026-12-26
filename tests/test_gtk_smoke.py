"""Drive the GTK window against the fake API. Skipped without PyGObject + GTK 4 or
without a display (CI runs it under xvfb-run)."""

import os
import tempfile
import time
import unittest
from pathlib import Path

try:
    from fedtail.frontends.gtk.gi_setup import GLib, Gtk
    HAVE_GTK = Gtk.init_check() if hasattr(Gtk, "init_check") else True
    from gi.repository import Gdk
    HAVE_GTK = HAVE_GTK and Gdk.Display.get_default() is not None
except ImportError:
    HAVE_GTK = False

from fedtail import i18n  # noqa: E402
from fedtail.core import auth, config, paths  # noqa: E402
from fedtail.core.app import Core  # noqa: E402
from fedtail.model import real  # noqa: E402

from . import fakes  # noqa: E402
from .fakes import BOB, ME, NEWS, FakeApi, status  # noqa: E402


def _done(value):
    """A future already done (a fake core call)."""
    from concurrent.futures import Future
    f = Future()
    f.set_result(value)
    return f



def _place_btn(pw, key, act):
    """A row's button on a common place by its row key and action."""
    return next(b for r in pw.page.rows if r.key == key for b in r.buttons if b.act[1] == act)

def _children(widget):
    """A widget's own children, in order."""
    out, c = [], widget.get_first_child()
    while c is not None:
        out.append(c)
        c = c.get_next_sibling()
    return out


def pump(until=None, timeout=3.0):
    """Run the main loop until until() is true (or a while, when None)."""
    ctx = GLib.MainContext.default()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        while ctx.pending():
            ctx.iteration(False)
        if until is not None and until():
            return True
        time.sleep(0.01)
    return until is None


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class _GtkBase(unittest.TestCase):
    UI = {}  # more of [ui] for a test class of its own (the split layout)
    API = FakeApi  # the server's fake (a Friendica one in tests/test_gtk_friendica.py)
    START = True  # False: the window made and shown, start() left to the test

    def setUp(self):
        from fedtail.core.view import View
        from fedtail.frontends.gtk import theme as themes
        from fedtail.frontends.gtk.bridge import Bridge
        from fedtail.frontends.gtk.window import MainWindow
        i18n.setup("ru")
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        tmp = Path(self._tmp.name)
        os.environ["XDG_CONFIG_HOME"] = str(tmp / "xdg")
        FakeApi.world = w = fakes.World()
        mine = w.add(status("010", ME, minute=10, text="мой пост"), home=True)
        w.add(status("011", BOB, minute=11, text="<p>привет <b>жирно</b> &amp; "
                                                  "<a href=\"https://e.test/\">ссылка</a></p>"),
              home=True)
        w.add(status("012", NEWS, minute=12, text="новости"), home=True)
        reply = status("013", BOB, mine["id"], "ME", minute=13, text="коммент")
        reply["spoiler_text"] = "осторожно"
        w.add(reply, home=True, mention=True)
        self.world = w
        self.extra_posts(w)
        cfg, _ = config.validate({"feed": {"first_run_mark_read": False},
                                  "ui": {"start_lane": "home", "arts_mode": False,
                                         "frontend": "gtk", "adwaita": "off",
                                         "command_line": True, **self.UI}})
        p = paths.resolve("t", config=str(tmp / "c.toml"), data=str(tmp / "d"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        self.core = Core(cfg, p, api_class=self.API)
        self.core._origin_json = lambda url: None
        self.view = View(self.core)
        self.bridge = Bridge(self.view)
        self.errors = []
        self.theme = themes.apply(cfg)
        self.win = MainWindow(None, self.core, self.view, self.bridge, self.theme)
        self.bridge.on_error = self.errors.append  # the window's own goes: catch them
        self.win.present()
        if not self.START:
            return
        self.win.start()
        self.assertTrue(pump(lambda: self.win.lane_rows, 5), "never connected")
        self.core.poll_once()
        pump(lambda: self._lane("home") and self._lane("home").rows, 5)

    def extra_posts(self, world):
        """More posts of a test class's own, before the core starts."""

    def tearDown(self):
        self.assertEqual(self.errors, [], "a handler failed")
        self.win.quitting = True
        self.win.close()  # as a user would: the lanes stop their queued work
        self.win.destroy()
        pump(timeout=0.1)
        self.core.shutdown()
        self._tmp.cleanup()

    def _lane(self, name):
        return self.win.lane_views.get(name)

    def _need_active(self):
        """Seen means on screen in the active window: on a desktop where another
        window has the focus (or the screen is locked, at night) it never is."""
        if not pump(lambda: self.win.is_active(), 2):
            self.skipTest("the window isn't active (another one has the focus)")


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkFirstFrameTest(_GtkBase):
    START = False

    def test_the_curtain_swings_from_the_first_frame(self):
        """As Qt's: the window opens on the curtain with its opossum swinging, nothing
        connected; first_paint runs the start (and so the tray's asking) only once a
        frame is out; the start lane lifts the curtain; after the first round the swing
        runs out."""
        from unittest import mock

        from fedtail.frontends.gtk import tray
        from fedtail.frontends.gtk.window import first_paint
        self.assertIsNone(self.core.me)
        self.assertTrue(self.win.curtain_shown())
        self.assertTrue(self.win._swing_on)
        self.core.start_polling = lambda: None  # the first round by hand, below
        made = []
        painted = []
        with mock.patch.object(tray, "make", lambda win, done: made.append(painted[:])):
            first_paint(self.win, lambda: (painted.append(self.win._swing_on),
                                           self.win.start()))
            self.assertEqual((painted, made), ([], []))  # not before a frame
            self.assertTrue(pump(lambda: made, 5))
        self.assertEqual(painted, [True])  # the opossum swung before the start began
        self.assertEqual(made, [[True]])  # the tray asked for after the first frame
        self.assertTrue(pump(lambda: not self.win.curtain_shown(), 5))  # home lifts it
        self.win.close_all()
        self.assertTrue(self.win._swing_on)  # still starting: the first round not in
        self.core.poll_once()
        self.assertTrue(pump(lambda: not self.win._swing_on, 5))
        self.win.select_lane("home")  # a click on a lane still lifts the curtain
        self.assertFalse(self.win.curtain_shown())

    def test_the_tray_comes_without_waiting(self):
        """tray.make asks the bus and hands the tray over later (or None): the window's
        start never stands on it."""
        from unittest import mock

        from fedtail.frontends.gtk import tray
        got = []
        tray.make(self.win, got.append)
        self.assertTrue(pump(lambda: got, 5))
        self.assertTrue(got[0] is None or isinstance(got[0], tray.Tray))
        if got[0] is not None:
            got[0].close()
        # handed to the window: kept, and one coming after the window went is let go
        fake = mock.Mock()
        self.win._tray_made(fake)
        self.assertIs(self.win.tray, fake)
        late = mock.Mock()
        self.win._tray_made(late)
        late.close.assert_called_once()
        self.win.tray = None


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkSmokeTest(_GtkBase):

    def test_quote_as_a_link_where_quoting_is_not(self):
        """A server without quotes (GoToSocial, 23.11): the quote tool over a public post
        says "Quote as a link" and opens a new post with the post's address, the cursor
        on the line below it for my words."""
        self.world.add(status("040", BOB, minute=40, vis="public", text="новость"),
                       home=True)
        self.core.poll_once()
        lane = self._lane("home")
        self.assertTrue(pump(lambda: "040" in lane.rows, 5))
        card = lane.rows["040"]
        card._show_tools(True)  # the mouse comes onto it
        tool = next(b for b in _walk(card.own_tools) if getattr(b, "tool", "") == "quote")
        self.assertEqual(tool._ft_tip, i18n._("quote_link"))  # its tooltip
        tool.emit("clicked")
        self.assertTrue(pump(lambda: self.win.composer is not None, 5))
        c = self.win.composer
        buf = c.buffer
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        self.assertEqual(text, "https://example.test/s/040\n\n")
        at = buf.get_iter_at_mark(buf.get_insert()).get_offset()
        self.assertEqual(at, len(text))  # my words go under the address
        self.assertIsNone(c.reply_to)
        buf.set_text("")
        c.close()

    def test_a_boosted_comment_counts_its_whole_thread(self):
        """A boost of a comment deep in a thread: its Thread button said the comment's
        own direct replies — none (23.11); once on screen, the whole thread's comments
        (021 022 023), the card redrawn in place."""
        w = self.world
        for sid, up, minute in (("020", None, 20), ("021", "020", 21), ("022", "021", 22),
                                ("023", "020", 23)):
            w.add(status(sid, BOB, up, "B" if up else None, minute=minute, vis="public"))
        w.add(dict(status("030", BOB, minute=30, vis="public"), reblog=w.statuses["022"]),
              home=True)
        self.core.poll_once()
        lane = self._lane("home")
        self.assertTrue(pump(lambda: "030" in lane.rows, 5))

        def thread_label():  # (a glyph before the word where the picture can't be loaded)
            word = i18n._("thread")
            return next((t[t.index(word):] for x in _walk(lane.rows["030"])
                         if isinstance(x, Gtk.Label) and
                         word in (t := x.get_label() or "")), None)
        self.view.on_screen(["030"])  # what the lane says of a card in sight
        self.assertTrue(pump(lambda: thread_label() == i18n._("thread") + " · 3", 5),
                        thread_label())

    def test_lanes_and_cards(self):
        self.assertIn("home", self.win.lane_rows)
        lane = self._lane("home")
        # (built in batches between frames: a busy machine may not have them all yet)
        self.assertTrue(pump(lambda: len(lane.rows) >= 3, 5), len(lane.rows))
        texts = [c.post.text for c in lane.rows.values()]
        self.assertTrue(any("привет" in t for t in texts))
        # the reply's warning hides its text; "show" / "hide" by it, as Qt's
        reply = next(c for c in lane.rows.values() if c.post.warning)
        from fedtail.core import config as config_mod
        # open or not as ui.expand_cw / ui.arts_mode say, the pictures with it
        was = config_mod.expand_cw(self.core.cfg)
        self.assertEqual(reply.cw_open, was)
        self.assertEqual(reply.cw_btn.get_label(), i18n._("cw_hide" if was else "cw_show"))
        reply.cw_btn.emit("clicked")
        self.assertEqual(reply.cw_inner.get_visible(), not was)
        self.assertEqual(reply.cw_btn.get_label(), i18n._("cw_show" if was else "cw_hide"))

    def test_seen_posts_get_read(self):
        """The window is active and every post fits: all are seen, so all are read."""
        self._need_active()
        lane = self._lane("home")
        self.assertTrue(pump(lambda: not any(c.unread for c in lane.rows.values()), 5))
        self.assertFalse(self.view.unread([c.entry for c in lane.rows.values()]))

    def test_a_card_scrolled_over_whole_is_read(self):
        """A card the screen went over whole between two ticks is read, as in Qt and on
        the web page (a quick scroll through pictures left them unread, 10.11); a jump
        of more than a screen counts nothing."""
        import time as _time
        from types import SimpleNamespace
        lane = self._lane("home")
        strip, adj = lane.strip, lane.adj
        val = {"v": 0.0}
        try:
            lane.adj = SimpleNamespace(get_value=lambda: val["v"], get_page_size=lambda: 300.0)
            lane.strip = SimpleNamespace(ys={"a": 320.0, "b": 2000.0},
                                         h={"a": (0, 200.0), "b": (0, 200.0)})
            lane.unread = {"a", "b"}
            lane._touched_at = _time.monotonic()
            lane._last_value = 0.0
            val["v"] = 250.0  # the screen 0–300 went to 250–550: "a" (320–520) passed whole
            lane._sweep()
            self.assertEqual(lane._swept, {"a"})
            val["v"] = 1900.0  # a jump: nothing
            lane._sweep()
            self.assertEqual(lane._swept, {"a"})
        finally:
            lane.strip, lane.adj = strip, adj
            lane._swept = set()

    def test_all_read_clears_badge(self):
        lane = self._lane("home")
        lane.mark_all_read()
        pump(timeout=0.3)
        self.assertFalse(any(c.unread for c in lane.rows.values()))
        self.win.update_badges()
        self.assertFalse(self.win.lane_rows["home"].badge.get_visible())

    def test_main_menu_and_a_narrow_window(self):
        for name in ("write", "refresh", "profile", "settings", "log", "about", "quit"):
            self.assertIsNotNone(self.win.lookup_action(name), name)
        lane = self._lane("home")
        self.win.set_default_size(560, 500)  # ui.max_width is wider: the column narrows
        self.assertTrue(pump(lambda: 0 < self.win.get_width() <= 600, 3),
                        f"the window stays {self.win.get_width()} px wide")
        pump(timeout=0.3)
        self.assertLessEqual(lane.list.get_width(), lane.get_width())
        self.assertLessEqual(lane.get_width(), self.win.get_width())

    def test_report_a_bug_on_github(self):
        """As Qt's: the scrubbed draft, then GitHub's new-issue page."""
        from fedtail.frontends.gtk.issue import IssueWindow
        self.assertIsNotNone(self.win.lookup_action("issue"))
        w = IssueWindow(self.win)
        self.assertIn(i18n._("issue_system"), w.body())
        w.text.get_buffer().set_text("сломалось на https://example.test/@mira/1")
        opened = []
        self.win.open_url = opened.append
        w.go()
        self.assertTrue(opened[0].startswith("https://github.com/"))
        self.assertNotIn("example.test", opened[0])

    def test_the_settings_have_two_levels(self):
        """As Qt's: "Main · Advanced" at the top; Main has the Presets and the basic options,
        Advanced the rest; the search goes through both; ui.settings_advanced opens it."""
        from fedtail.frontends.gtk.settings import SettingsWindow
        f = self.core.paths.config_file
        f.write_text(config.example_text("en"), "utf-8")
        w = SettingsWindow(self.win)
        w.present()
        pump(timeout=0.2)
        self.assertEqual(list(w.level_buttons), ["main", "advanced"])
        self.assertTrue(w.level_buttons["main"].get_active())
        self.assertEqual((w.level, w.current), ("main", "presets"))
        self.assertIn("lanes.preset", w.controls)
        # the looks: a card of the Presets page, its title saying what it is
        self.assertEqual(list(w.look_buttons), ["full", "standard", "minimal"])
        self.assertTrue(w.look_label.get_text())
        w.choose("appearance")
        self.assertEqual(w.look_buttons, {})  # on the Presets page only
        self.assertIn("appearance.theme", w.controls)
        self.assertNotIn("appearance.corners", w.controls)
        w.level_buttons["advanced"].emit("clicked")
        self.assertEqual((w.level, w.current), ("advanced", "appearance"))
        self.assertIn("appearance.corners", w.controls)
        w.choose("shown")
        self.assertIn("card.post_buttons", w.controls)
        w.search.set_text("corners")
        w._redraw()
        self.assertIn("appearance.corners", w.controls)
        w.search.set_text("")
        w.choose("presets")
        self.assertEqual(w.level, "main")
        w.close()
        self.win.cfg["ui"]["settings_advanced"] = True
        self.addCleanup(self.win.cfg["ui"].update, {"settings_advanced": False})
        w = SettingsWindow(self.win)
        self.assertEqual((w.level, w.current), ("advanced", "shown"))
        w.close()

    def test_settings_window_writes_one_line(self):
        """The settings window as Qt's: a switch goes into config.toml at once, that line
        only; the search finds over every chapter."""
        from fedtail.frontends.common import settings
        from fedtail.frontends.gtk.settings import SettingsWindow
        self.assertIsNotNone(self.win.lookup_action("settings"))
        f = self.core.paths.config_file
        f.write_text(config.example_text("ru"), "utf-8")
        w = SettingsWindow(self.win)
        w.present()
        w.set_level("advanced")
        w.choose("lane_sets")
        pump(timeout=0.2)
        o = settings.option(w.chapters, "lanes.unsorted")
        before = f.read_text("utf-8")
        self.assertFalse(w.controls[o.name].get_sensitive())  # locked (ui.settings_edit)
        self.assertTrue(w._unlock(o))  # a double click on its card
        w.controls[o.name].set_active(not o.value)
        pump(timeout=0.1)
        self.assertEqual(f.read_text("utf-8"), before)  # held till its Save
        w.cards[o.name][1][0].emit("clicked")
        self.assertTrue(pump(lambda: f.read_text("utf-8") != before))
        after = f.read_text("utf-8")
        self.assertEqual(sum(a != b for a, b in zip(before.splitlines(), after.splitlines(),
                                                    strict=True)), 1)
        self.assertTrue(w.restart.get_visible())
        # Cancel: nothing written, the control as it was and locked again
        o = settings.option(w.chapters, "lanes.unsorted")
        now = f.read_text("utf-8")
        w._unlock(o)
        w.controls[o.name].set_active(not o.value)
        w.cards[o.name][1][1].emit("clicked")
        pump(timeout=0.2)
        self.assertEqual(f.read_text("utf-8"), now)
        self.assertEqual(w.controls[o.name].get_active(), bool(o.value))
        self.assertFalse(w.controls[o.name].get_sensitive())
        w.search.set_text("шрифт")  # (the entry waits a moment before it searches)
        self.assertTrue(pump(lambda: "lanes.unsorted" not in w.controls))
        self.assertIn("appearance.font_size", w.controls)
        w.close()

    def test_the_settings_offer_the_looks(self):
        """As Qt's: "Look: Full · Minimal" over the settings; a click writes the look's
        keys into config.toml, Restart shows, a card from those keys has no buttons."""
        from fedtail.frontends.common import settings
        from fedtail.frontends.gtk.settings import SettingsWindow
        f = self.core.paths.config_file
        f.write_text(config.example_text("en"), "utf-8")
        w = SettingsWindow(self.win)
        w.present()
        pump(timeout=0.2)
        self.assertEqual(list(w.look_buttons), ["full", "standard", "minimal"])
        self.assertTrue(w.look_buttons["minimal"].get_tooltip_text())
        self.assertTrue(w.look_buttons["full"].get_active())
        w.look_buttons["minimal"].emit("clicked")
        self.assertEqual(settings.look_now(w.view), "minimal")
        self.assertTrue(w.look_buttons["minimal"].get_active())
        self.assertFalse(w.look_buttons["full"].get_active())
        self.assertTrue(w.restart.get_visible())
        self.assertIn(i18n._("settings_after_restart"), w.status.get_text())
        cfg = config.load(f)[0]
        self.assertEqual(cfg["ui"]["post_buttons"], [])
        self.assertEqual(cfg["post"]["editor_parts"], ["visibility"])
        from fedtail.frontends.gtk.card import Card
        from fedtail.protocols.mastodon import adapter
        ui = self.win.cfg["ui"]
        was = dict(ui)
        self.addCleanup(lambda: (ui.clear(), ui.update(was)))
        ui.update(cfg["ui"])  # what the next start reads
        card = Card(self.win.ctx, "b", adapter.post(status("098", BOB, minute=2, vis="public")))
        self.assertIsNone(card.actions.get_first_child())  # no buttons under the post
        w.look_buttons["full"].emit("clicked")
        self.assertEqual(settings.look_now(w.view), "full")
        w.close()

    def test_the_inline_panel_is_dragged_by_its_title(self):
        """As Qt's (a tester, 01.12): dragged by its title the panel stands where put,
        the next one too; a double click — the middle again."""
        self.win.compose()
        self.assertTrue(pump(lambda: self.win.composer is not None, 5))
        c = self.win.composer
        pump(timeout=0.3)
        middle = (c.get_margin_start(), c.get_margin_top())
        c._drag_begin()
        c._drag_to(-5000, -5000, keep=True)
        self.assertEqual((c.get_margin_start(), c.get_margin_top()), (0, 0))
        self.assertEqual(self.view.get_state("compose_at"), [0.0, 0.0])
        c.close()
        self.win.compose()
        self.assertTrue(pump(lambda: self.win.composer is not None
                             and self.win.composer is not c, 5))
        d = self.win.composer
        pump(timeout=0.3)
        self.assertEqual((d.get_margin_start(), d.get_margin_top()), (0, 0))
        d._centre()
        self.assertEqual((d.get_margin_start(), d.get_margin_top()), middle)
        d.close()

    def test_the_wheel_doesnt_change_a_number_scrolled_over(self):
        """As Qt's (a tester, 01.12): over a number not clicked into, the wheel scrolls
        the page, the number stays."""
        from fedtail.frontends.gtk.settings import SettingsWindow
        self.core.paths.config_file.write_text(config.example_text("en"), "utf-8")
        w = SettingsWindow(self.win)
        w.present()
        w.choose("appearance")  # (the first page, Presets, has no number)
        pump(timeout=0.2)
        spin = next(c for c in w.controls.values() if isinstance(c, Gtk.SpinButton))
        was = spin.get_value()
        ctls = [c for c in list(spin.observe_controllers())
                if isinstance(c, Gtk.EventControllerScroll)
                and c.get_propagation_phase() == Gtk.PropagationPhase.CAPTURE]
        w.set_focus(None)  # not clicked into
        self.assertTrue(ctls)
        self.assertTrue(ctls[-1].emit("scroll", 0.0, 1.0))  # taken: not the number's
        self.assertEqual(spin.get_value(), was)
        w.close()

    def test_the_new_options_are_written_in_by_a_button(self):
        """As Qt's: "Add the new options (N)" while the file lacks some (01.12)."""
        from fedtail.frontends.gtk.settings import SettingsWindow
        f = self.core.paths.config_file
        text = config.example_text("en")
        f.write_text(text.replace("\nnet_quiet_minutes = 15\n", "\n", 1), "utf-8")
        w = SettingsWindow(self.win)
        self.assertTrue(w.update_btn.get_visible())
        self.assertEqual(w.update_btn.get_label(), i18n._("settings_update", n=1))
        w._bring_up_to_date()
        self.assertIn("net_quiet_minutes = 15", f.read_text("utf-8"))
        self.assertFalse(w.update_btn.get_visible())
        w.close()

    def test_the_config_edited_outside_is_put_to_work_by_a_restart(self):
        """As Qt's (a tester, 01.12): ≡ has "Restart — apply the config", and the settings
        window offers Restart once it sees the file changed outside."""
        import time

        from fedtail.frontends.gtk.settings import SettingsWindow
        self.assertIsNotNone(self.win.lookup_action("restart"))
        f = self.core.paths.config_file
        f.write_text(config.example_text("en"), "utf-8")
        w = SettingsWindow(self.win)
        self.assertFalse(w.restart.get_visible())
        time.sleep(0.01)
        f.write_text(f.read_text("utf-8") + "\n# by hand\n", "utf-8")
        self.assertTrue(w._fresh())
        self.assertTrue(w.restart.get_visible())
        w.close()

    def test_later_has_the_themes_clock(self):
        """"⏰ Later": an emoji font's glyph, taller than the row (a tester, 01.12): the
        theme's clock, or the word alone."""
        dlg = self.win.compose()
        btn = dlg.later_btn
        words = [btn.get_label() or ""]
        child = btn.get_child()
        while child is not None:
            if isinstance(child, Gtk.Label):
                words.append(child.get_label())
            child = child.get_first_child() if not isinstance(child, Gtk.Label) and \
                child.get_first_child() is not None else child.get_next_sibling()
        self.assertFalse(any("⏰" in x for x in words), words)
        self.assertTrue(any(i18n._("schedule") in x for x in words), words)
        dlg.close()

    def test_square_corners_and_relief(self):
        """ui.corners = "square": no corner rounded (ours and the desktop's); ui.relief:
        buttons raised, fields sunk (a tester's wish, 01.12)."""
        import re

        from fedtail.core import config
        from fedtail.frontends.gtk import theme as themes
        captured = []
        real = themes._load_css
        themes._load_css = lambda prov, css: (captured.append(css), real(prov, css))
        try:
            themes.apply(config.validate({"ui": {"corners": "square", "relief": True}})[0])
            css = captured[-1]
            self.assertEqual(re.findall(r"radius:\s*[1-9][\d.]*px", css), [])
            self.assertIn("* { border-radius: 0; }", css)
            self.assertIn("button { border: 2px outset", css)
            self.assertIn("entry, spinbutton, dropdown > button { border: 2px inset", css)
            themes.apply(config.validate({})[0])
            self.assertNotIn("outset", captured[-1])
            self.assertRegex(captured[-1], r"radius:\s*[1-9]")
        finally:
            themes._load_css = real
            themes.apply(config.validate({})[0])

    def test_what_qt_has_gtk_has(self):
        """The details docs/src/parity.toml once listed GTK without: menu tooltips,
        the profile's tooltip, the face that opens a profile and tells a screen reader,
        the columns' tab named so, the commands' help in a window."""
        model = self.win.menu.model()
        hints = {}

        def walk(m):
            for i in range(m.get_n_items()):
                label = m.get_item_attribute_value(i, "label", None)
                tip_v = m.get_item_attribute_value(i, "tooltip", None)
                if label is not None and tip_v is not None:
                    hints[label.get_string()] = tip_v.get_string()
                for link in ("section", "submenu"):
                    sub = m.get_item_link(i, link)
                    if sub is not None:
                        walk(sub)
        walk(model)
        for key, tipkey in (("whats_this", "whats_this_tip"), ("try_theme", "try_theme_tip"),
                            ("accounts_merge", "accounts_merge_tip")):
            self.assertEqual(hints.get(i18n._(key)), i18n._(tipkey), key)
        self.assertEqual(self.win.profile_label._ft_tip, i18n._("footer_profile_tip"))
        lane = self._lane("home")
        self.assertTrue(pump(lambda: any(True for _ in lane.cards()), 3)
                        if hasattr(lane, "cards") else True)
        self.win.set_columns(True)
        label = self.win.tabs.get_tab_label(self.win.stack)
        self.assertEqual(label.get_label(), i18n._("columns"))
        self.win.set_columns(False)
        self.assertEqual(self.win.tabs.get_tab_label(self.win.stack).get_label(),
                         i18n._("gtk_lanes"))
        from fedtail.frontends.gtk import dialogs
        w = dialogs.info(self.win, i18n._("cmd_help_title"), i18n._("cmd_help"))
        self.assertEqual(w.get_title(), i18n._("cmd_help_title"))
        w.close()
        if self.win.cmdline is not None:
            self.win.cmdline.entry.set_text("?")
            self.win.cmdline.run()
            pump(timeout=0.2)

    def test_the_menu_and_what_it_opens(self):
        """≡ as Qt's: its items made, and each window or tab they open comes up
        without an error (on the fake server)."""
        menu = self.win.menu
        model = menu.model()
        labels = []

        def walk(m):
            for i in range(m.get_n_items()):
                label = m.get_item_attribute_value(i, "label", None)
                if label is not None:
                    labels.append(label.get_string())
                for link in ("section", "submenu"):
                    sub = m.get_item_link(i, link)
                    if sub is not None:
                        walk(sub)
        walk(model)
        for key in ("tender_menu", "accounts", "try_theme", "debug_menu", "help_title",
                    "about", "debug_report", "issue_menu", "silence_muted"):
            self.assertTrue(any(i18n._(key) in x for x in labels), key)
        errors = []
        self.win.error = lambda e: errors.append(str(e))
        self.win.bridge.on_error = errors.append
        # "Test a notification" shows one — to this test, not to the desk it runs at
        # (it went to the developer's own desktop, by the session bus found by itself)
        shown = []
        self.win.notifier.show = shown.append
        for name in ("filters", "muted", "scheduled", "server", "federation", "help",
                     "test_notify", "stacks", "census", "trim", "whats_this"):
            self.win.activate_action("win." + name, None)
            pump(timeout=0.3)
        self.assertTrue(self.win.hints_on)
        self.win.activate_action("win.whats_this", None)
        self.assertFalse(self.win.hints_on)
        self.win.open_search("bob")
        pump(lambda: "search" in self.win.extra_tabs, 3)
        self.win.open_tag("linux")
        pump(timeout=0.3)
        self.assertIn("tag:linux", self.win.extra_tabs)
        self.assertEqual(errors, [])
        self.assertEqual(len(shown), 1)  # the test note, made and handed on
        for w in list(Gtk.Window.list_toplevels()):
            if w is not self.win:
                w.close()

    def test_columns_and_full_width(self):
        lane = self._lane("home")
        self.win.columns_btn.set_active(True)
        pump(timeout=0.3)
        self.assertIsNotNone(self.win.columns)
        self.assertIn("home", self.win.columns.frames)
        self.assertIs(lane.get_parent(), self.win.columns.frames["home"])
        self.assertTrue(self.win.lane_on_screen("home"))
        self.win.columns_btn.set_active(False)
        pump(timeout=0.3)
        self.assertIsNone(self.win.columns)
        self.assertIs(lane.get_parent(), self.win.stack)
        self.win.wide_btn.set_active(not self.win.wide_btn.get_active())
        pump(timeout=0.2)
        self.assertEqual(bool(self.core.cfg["ui"]["max_width"]),
                         not self.win.wide_btn.get_active())

    def test_a_section_folds(self):
        from fedtail.frontends.gtk.window import SectionRow
        heads = [r for r in _walk(self.win.sidebar) if isinstance(r, SectionRow)]
        if not heads:
            self.skipTest("no sections in this sidebar")
        head = heads[0]
        self.win._row_activated(self.win.sidebar, head)
        self.assertTrue(all(not self.win.lane_rows[n].get_visible() for n in head.names))
        self.win._row_activated(self.win.sidebar, head)
        self.assertTrue(all(self.win.lane_rows[n].get_visible() for n in head.names))

    def test_filters_and_the_funnel(self):
        """The header's choices (common/lane.py): posts only, the media funnel."""
        lane = self._lane("home")
        pump(lambda: lane.positioned and not lane._pending(), 5)
        everything = len(lane.rows)
        lane._filter_buttons["posts"].set_active(True)  # no replies
        pump(lambda: lane.positioned and not lane._pending(), 5)
        self.assertLess(len(lane.rows), everything)
        self.assertFalse(any(c.post.reply_to for c in lane.rows.values()))
        lane._filter_buttons["all"].set_active(True)
        pump(lambda: len(lane.rows) == everything, 5)
        lane.media_checks["text"].set_active(False)  # posts with pictures only: none here
        pump(lambda: not lane.rows, 5)
        self.assertFalse(lane.rows)
        self.assertTrue(lane.info.get_text())
        lane.media_checks["text"].set_active(True)
        pump(lambda: len(lane.rows) == everything, 5)
        self.assertEqual(len(lane.rows), everything)

    def test_new_post_joins_at_the_bottom(self):
        lane = self._lane("home")
        # the lane done building first (in a busy run it may still be): what's on screen
        pump(lambda: lane.positioned and not lane._pending() and len(lane.order) ==
             len(lane.keys), 5)
        before = list(lane.order)
        self.world.add(status("020", BOB, minute=20, text="новое"), home=True)
        self.core.poll_once()
        pump(lambda: len(lane.order) == len(before) + 1, 5)
        self.assertEqual(lane.order[:len(before)], before)
        self.assertEqual(lane.rows[lane.order[-1]].post.id, "020")

    def test_a_late_post_comes_last_and_says_so(self):
        """27.11, as Qt's: a post the server delivered late (older than the newest one
        here) goes to the lane's end, not back among what was read, and its card says it
        came late (feed.late_at_end)."""
        from fedtail.frontends.gtk.textblock import TextBlock
        lane = self._lane("home")
        pump(lambda: lane.positioned and not lane._pending(), 5)
        self.world.add(status("020", BOB, minute=20, text="новое"), home=True)
        self.core.poll_once()
        self.core.poll_once()
        self.world.add(status("015", BOB, minute=15, text="опоздал"), home=True)
        self.core._late_checked["home"] -= 3600  # feed.late_minutes later
        self.core.poll_once()
        pump(lambda: lane.order and lane.order[-1] == "015", 5)
        self.assertEqual(lane.order[-2:], ["020", "015"])
        card = lane.rows["015"]
        text = " ".join(w.get_label() if isinstance(w, Gtk.Label) else w.layout.get_text()
                        for w in _walk(card) if isinstance(w, (Gtk.Label, TextBlock)))
        self.assertIn(i18n._("late_mark", when="").strip(" ,"), text)

    def test_a_big_thread_builds_only_near_the_screen(self):
        """12.11, as Qt's: a thread of more than THREAD_WINDOWED posts builds the cards
        near the screen only; the focus is built where the tab opens; "open every
        warning" reaches the cards built later; scrolling builds more, the post on top
        of the screen staying where it is."""
        from fedtail.frontends.gtk.card import Card
        from fedtail.frontends.gtk.threadwindow import THREAD_WINDOWED, Slot
        prev = "8000"
        self.world.add(status(prev, BOB, minute=1, text="корень"), home=True)
        for i in range(1, THREAD_WINDOWED + 30):
            st = status(f"8{i:03d}", NEWS, prev, "B", minute=1 + i % 50,
                        text="ответ " * 40 + str(i))
            if i % 7 == 0:
                st["spoiler_text"] = "осторожно"
            self.world.add(st)
            prev = st["id"]
        self.win.open_thread("8000")
        self.assertTrue(pump(lambda: getattr(self.win.threads.get("8000"), "posts", None), 5))
        page = self.win.threads["8000"]
        window = page.window
        self.assertIsNotNone(window)
        pump(timeout=0.5)
        built = window.cards()
        self.assertTrue(built)
        self.assertLess(len(built), len(window.slots))  # not all of them
        self.assertIsNotNone(window.slot_of("8000").card)  # the focus: where it opened
        page.head.cw_all.emit("clicked")  # every warning open — the cards not built too
        adj = page.get_vadjustment()
        adj.set_value(adj.get_upper() - adj.get_page_size())  # to the end
        pump(timeout=0.5)
        far = window.slots[-1]
        self.assertIsNotNone(far.card)
        warned = [s.card for s in window.slots[-15:] if s.card is not None
                  and getattr(s.card, "cw_inner", None) is not None]
        self.assertTrue(warned and all(c.cw_open for c in warned))
        self.assertIsNone(window.slot_of("8000").card)  # far behind: let go
        # up a bit: the slots above built, the one on top of the screen where it was
        pump(timeout=0.3)
        top = adj.get_value()
        first = next(s for s in window.slots if window._y(s) >= top)
        offset = window._y(first) - top
        adj.set_value(adj.get_value() - adj.get_page_size() * 0.5)
        pump(timeout=0.5)
        adj.set_value(adj.get_value() + adj.get_page_size() * 0.5)
        pump(timeout=0.5)
        self.assertAlmostEqual(window._y(first) - adj.get_value(), offset, delta=3)
        self.assertTrue(all(isinstance(c, Card) for c in _cards(self.win)))
        self.assertTrue(all(isinstance(s, Slot) for s in window.slots))
        self.win.close_thread("8000")

    def test_middle_button_closes_a_tab(self):
        """26.11, as Qt's: the middle button on a thread's tab closes it (only the
        messenger layout's chips knew it); a pinned tab stays."""
        self.world.add(status("7100", BOB, minute=1, text="корень"), home=True)
        self.core.poll_once()
        self.win.open_thread("7100")
        self.assertTrue(pump(lambda: "7100" in self.win.threads, 5))
        page = self.win.threads["7100"]
        tab = self.win.tabs.get_tab_label(page)
        middle = [c for c in list(tab.observe_controllers())
                  if isinstance(c, Gtk.GestureClick) and c.get_button() == 2]
        self.assertEqual(len(middle), 1)
        n = self.win.tabs.get_n_pages()
        page._ft_pinned = True
        middle[0].emit("released", 1, 5.0, 5.0)
        pump(timeout=0.2)
        self.assertEqual(self.win.tabs.get_n_pages(), n)
        page._ft_pinned = False
        middle[0].emit("released", 1, 5.0, 5.0)
        self.assertTrue(pump(lambda: self.win.tabs.get_n_pages() == n - 1, 2))

    def test_thread_to_the_next_new_one(self):
        """NOTES/15, as Qt's: "↓ To the next new one (N)" in the thread's head goes to
        the comments new as it opened (it marks them read at once), one after another."""
        self.world.add(status("7000", BOB, minute=1, text="корень"), home=True)
        for i, parent in ((1, "7000"), (2, "7000"), (3, "7001"), (4, "7000")):
            self.world.add(status(f"700{i}", NEWS, parent, "B", minute=1 + i,
                                  text="ответ " * 30 + str(i)))
        self.core.poll_once()
        self.core.mark_read(["7001", "7004"])  # 7002, 7003 new
        self.win.open_thread("7000")
        self.assertTrue(pump(lambda: getattr(self.win.threads.get("7000"), "items", None), 5))
        page = self.win.threads["7000"]
        self.assertTrue(page.head.next_new.get_visible())
        new = [it.post.id for it in page.items if it.post.id in ("7002", "7003")]
        page.head.next_new.emit("clicked")
        self.assertEqual(page.went, new[0])
        pump(timeout=0.3)
        page.head.next_new.emit("clicked")
        self.assertEqual(page.went, new[1])
        self.win.close_thread("7000")

    def test_thread_opens_in_a_tab(self):
        lane = self._lane("home")
        reply = next(c for c in lane.rows.values() if c.post.id == "013")
        self.win.open_thread(reply.post)
        self.assertTrue(pump(lambda: self.win.tabs.get_n_pages() == 2 and
                             any(True for _ in _cards(self.win)), 5))
        # the header, as Qt's: what it is, Subscribe
        head = self.win.threads["013"].head
        self.assertTrue(pump(lambda: head.root is not None, 3))
        self.assertIn(i18n._("thread_info", n=1).split()[0], head.info.get_text())
        # a warning in the thread: every one of them opened at once (and closed)
        self.assertTrue(head.cw_all.get_visible())
        from fedtail.frontends.gtk.card import Card
        warned = [c for c in _walk(self.win.threads["013"]) if isinstance(c, Card)
                  and getattr(c, "cw_inner", None) is not None]
        self.assertTrue(warned)
        head.cw_all.emit("clicked")
        self.assertTrue(all(c.cw_open for c in warned))
        head.cw_all.emit("clicked")
        self.assertFalse(any(c.cw_open for c in warned))
        was = bool(self.view.subscribed(head.root))
        head.sub.set_active(not was)
        self.assertTrue(pump(lambda: bool(self.view.subscribed(head.root)) != was, 3))
        self.win.close_thread("013")
        self.assertEqual(self.win.tabs.get_n_pages(), 1)

    def test_links(self):
        opened = []
        self.win.open_url = opened.append
        self.win.on_link("https://e.test/x")
        self.assertEqual(opened, ["https://e.test/x"])
        self.win.on_link("fedtail:account/B")  # a profile: a tab with the posts
        self.assertTrue(pump(lambda: "B" in self.win.accounts and
                             any(isinstance(w, Gtk.Button) and
                                 w.get_label() in (i18n._("follow"), i18n._("unfollow"))
                                 for w in _walk(self.win.accounts["B"])), 5))
        self.win._close_current_tab()
        self.assertNotIn("B", self.win.accounts)
        self.win.on_link("fedtail:thread/011")
        self.assertTrue(pump(lambda: "011" in self.win.threads, 5))
        self.win.on_link("fedtail:copyhandle/bob%40social.example")
        self.assertIn("@bob@social.example", self.win.status_line.get_text())

    def test_post_text_is_one_layout_with_links(self):
        from fedtail.frontends.gtk.textblock import TextBlock, links_of
        shown, links = links_of('при&amp;вет <a href="https://e.test/?a=1&amp;b=2">ссылка</a>!',
                                "#123456")
        self.assertNotIn("<a", shown)
        self.assertEqual(len(links), 1)
        start, end, url = links[0]
        self.assertEqual(url, "https://e.test/?a=1&b=2")
        text = "при&вет ссылка!".encode()
        self.assertEqual(text[start:end].decode(), "ссылка")
        lane = self._lane("home")
        card = next(c for c in lane.rows.values() if c.post.id == "011")
        body = next(w for w in _walk(card) if isinstance(w, TextBlock))
        self.assertIn("привет", body.text())
        pump(lambda: body.get_width() > 0, 3)
        followed = []
        body.on_link = followed.append
        start, end, url = body.links[0]
        idx = (start + end) // 2
        rect = body.layout.index_to_pos(idx)
        from fedtail.frontends.gtk.gi_setup import Pango
        x, y = rect.x / Pango.SCALE + 1, rect.y / Pango.SCALE + 1
        self.assertEqual(body.link_at(x, y), "https://e.test/")
        self.assertIsNone(body.link_at(0, 0))  # "привет": no link

    def test_line_spacing_in_a_post(self):
        """appearance.line_spacing: the post's one layout spaced by it; names not."""
        from fedtail.frontends.gtk.textblock import TextBlock
        self.assertEqual(TextBlock("a b c").layout.get_line_spacing(), 0)  # the font's own
        self.assertAlmostEqual(TextBlock("a b c", line_spacing=150).layout.get_line_spacing(),
                               1.5)
        self.assertEqual(TextBlock("name", one_line=True, line_spacing=150)
                         .layout.get_line_spacing(), 0)
        ui = self.win.ctx.cfg["ui"]
        ui["line_spacing"] = 130
        try:
            lane = self._lane("home")
            card = next(c for c in lane.rows.values() if c.post.id == "011")
            body = card._body(card.post)
        finally:
            ui["line_spacing"] = 100
        self.assertAlmostEqual(body.layout.get_line_spacing(), 1.3, places=3)

    def test_like_updates_the_card(self):
        lane = self._lane("home")
        card = next(c for c in lane.rows.values() if c.post.id == "011")
        # ☆ by the word, or the desktop icon theme's star (the system theme: "desktop")
        self.assertTrue("☆" in "".join(b.get_text() or "" for b in _walk(card.actions)
                                       if isinstance(b, Gtk.Label))
                        or any(isinstance(w, Gtk.Image) for w in _walk(card.actions)))
        self.win.on_link("fedtail:fav/011")
        self.assertTrue(pump(lambda: card.post.mine.liked, 5))
        self.assertTrue(any("ft-active" in b.get_css_classes() for b in _walk(card.actions)
                            if isinstance(b, Gtk.Button)))

    def test_post_menu_from_the_shared_list(self):
        lane = self._lane("home")
        card = next(c for c in lane.rows.values() if c.post.id == "011")
        card._fill_menu(card.more)
        labels = [b.get_label() for b in _walk(card.more.get_popover())
                  if isinstance(b, Gtk.Button)]
        self.assertNotIn(i18n._("open_browser"), labels)  # over the post now (hover_tools)
        self.assertIn(i18n._("block_acct", acct="bob@social.example"), labels)
        self.assertNotIn(i18n._("delete"), labels)  # not mine

    def test_delete_asks_first(self):
        asked = []
        self.win.confirm = lambda title, text, then: asked.append(then)
        self.win.on_link("fedtail:delete/010")
        self.assertEqual(len(asked), 1)
        self.assertNotIn("010", self.world.deleted if hasattr(self.world, "deleted") else [])
        asked[0]()  # yes
        self.assertTrue(pump(lambda: self.view.by_id("010") is None or
                             getattr(self.world, "deleted", None), 5))

    def test_what_the_post_menu_opens(self):
        """The ⋯ items that open a window or a tab — a post's versions, a complaint,
        who liked it, the quotes of my post — and "read up to here": as in Qt, no
        "not here yet"."""
        said = []
        self.win.status = lambda text, *a: said.append(text)
        before = set(Gtk.Window.list_toplevels())
        self.win.on_link("fedtail:history/011")
        self.win.on_link("fedtail:report/011")
        pump(timeout=0.5)
        new = [w for w in Gtk.Window.list_toplevels() if w not in before]
        self.assertGreaterEqual(len(new), 2)
        self.win.on_link("fedtail:favourited_by/011")
        self.win.on_link("fedtail:quotes/010")
        pump(timeout=0.5)
        self.assertIn("favourited_by:011", self.win.extra_tabs)
        self.assertIn("quotes:010", self.win.extra_tabs)
        self.win.on_link("fedtail:readupto/012")
        pump(timeout=0.3)
        self.assertNotIn(i18n._("gtk_not_yet"), said)
        for w in new:
            w.close()

    def test_vote_in_a_poll(self):
        """A poll not voted in: options and Vote, as in Qt; voted — the results."""
        st = status("020", BOB, minute=20, text="опрос", vis="public")
        st["poll"] = {"id": "P2", "expired": False, "multiple": False, "voted": False,
                      "own_votes": [], "votes_count": 3, "voters_count": 3,
                      "expires_at": "2099-01-01T12:00:00Z",
                      "options": [{"title": "да", "votes_count": 2},
                                  {"title": "нет", "votes_count": 1}]}
        self.world.add(st, home=True)
        self.core.poll_once()
        lane = self._lane("home")
        self.assertTrue(pump(lambda: any(c.post.id == "020" for c in lane.rows.values()), 5))
        card = next(c for c in lane.rows.values() if c.post.id == "020")
        checks = [w for w in _walk(card) if isinstance(w, Gtk.CheckButton)]
        vote = next(w for w in _walk(card) if isinstance(w, Gtk.Button) and
                    w.get_label() == i18n._("poll_vote"))
        self.assertEqual([c.get_label() for c in checks], ["да", "нет"])
        self.assertFalse(vote.get_sensitive())
        checks[1].set_active(True)
        self.assertTrue(vote.get_sensitive())
        vote.emit("clicked")
        self.assertTrue(pump(lambda: not any(isinstance(w, Gtk.CheckButton)
                                             for w in _walk(card)), 5))
        # "refresh": fresh counts from the server
        self.world.statuses["020"]["poll"]["options"][0]["votes_count"] = 40
        self.world.statuses["020"]["poll"]["votes_count"] = 42
        foot = next(w for w in _walk(card) if isinstance(w, Gtk.Label)
                    and i18n._("poll_refresh") in (w.get_text() or ""))
        foot.emit("activate-link", "fedtail:poll-refresh")

        def texts():
            return " ".join(w.get_text() for w in _walk(card) if isinstance(w, Gtk.Label))
        self.assertTrue(pump(lambda: "95%" in texts(), 5), texts())

    def test_profile_buttons_as_in_qt(self):
        """A profile's buttons come from common/profile.py (as Qt offers them) and do
        their thing: mute, a note, whom they follow."""
        from fedtail.frontends.common import profile as prof
        self.win.open_account("B")
        page = self.win.accounts.get("B")
        self.assertIsNotNone(page)

        def labels():
            return [b.get_label() for b in _walk(page) if isinstance(b, Gtk.Button)]
        self.assertTrue(pump(lambda: i18n._("mute") in labels(), 5))
        for key in ("block", "note_edit", "copy_handle"):
            self.assertIn(i18n._(key), labels())
        mute = next(b for b in _walk(page) if isinstance(b, Gtk.Button)
                    and b.get_label() == i18n._("mute"))
        mute.emit("clicked")  # how long first, and posts only or not
        ask = self.win._asking
        self.assertEqual([k for k, _r in ask.radios][:2], [0, 3600])
        ask.radios[2][1].set_active(True)  # a day
        ask.tick.set_active(True)
        ask.ok.emit("clicked")
        self.assertTrue(pump(lambda: i18n._("unmute") in labels(), 5))
        self.assertEqual(self.world.mute_terms["B"], {"duration": 86400, "notifications": False})
        asked = []
        self.win.ask_text = lambda title, q, then, text="", allow_empty=False: \
            asked.append(then)
        note = next(b for b in _walk(page) if isinstance(b, Gtk.Button)
                    and b.get_label() == i18n._("note_edit"))
        note.emit("clicked")
        self.assertEqual(len(asked), 1)
        self.assertEqual(prof.parse_langs("ru; en  de"), ["ru", "en", "de"])
        # "Private message": the editor with "@them ", direct (29.11: no way to it here)
        from fedtail.frontends.gtk.compose import VISIBILITIES
        msg = next(b for b in _walk(page) if isinstance(b, Gtk.Button)
                   and b.get_label() == i18n._("write_private"))
        msg.emit("clicked")
        self.assertTrue(pump(lambda: self.win.composer is not None, 5))
        c = self.win.composer
        self.assertEqual(VISIBILITIES[c.vis.get_selected()], "direct")
        self.assertTrue(c._text().startswith("@bob@"), c._text())
        c.close()

    def test_esc_closes_every_lane_behind_a_curtain(self):
        """As Qt (ui.esc = "curtain"): Esc — no lane on screen, what comes waits,
        counted; Enter — the last lane again."""
        from gi.repository import Gdk
        self.assertTrue(self.win._key(None, Gdk.KEY_Escape, 0, 0))
        self.assertTrue(self.win.curtain_shown())
        self.assertIsNone(self.win.sidebar.get_selected_row())
        # a poll round on: the curtain's opossum swings; over: it stands still
        from unittest import mock
        with mock.patch.object(type(self.core), "poll_state", create=True,
                               return_value={"busy": True}):
            self.win._curtain_swing()
            self.assertTrue(self.win._swing_on)
            self.assertGreater(len(self.win._swing_frames()), 10)
        with mock.patch.object(type(self.core), "poll_state", create=True,
                               return_value={"busy": False}):  # (the window may poll now)
            self.win._curtain_swing()
        # the swing runs out first, then stands still (as Qt's)
        self.assertTrue(pump(lambda: not self.win._swing_on, 5))
        self.world.add(status("030", BOB, minute=30, text="пока шторка"), home=True)
        self.core.poll_once()
        self.assertTrue(pump(lambda: self.win.view.lane_title("home") in
                             self.win.curtain_info.get_text(), 5),
                        self.win.curtain_info.get_text())
        self.win.set_focus(None)  # (not the Enter of a field: the command line's)
        self.assertTrue(self.win._key(None, Gdk.KEY_Return, 0, 0))
        self.assertFalse(self.win.curtain_shown())
        self.assertEqual(self.win._current_lane(), "home")

    def test_tiles_on_the_curtain(self):
        """window.tiles, as Qt: the curtain's tiles by the sidebar's sections, the lanes'
        list stepped aside while it is up; a tile opens its lane, the list is back."""
        from gi.repository import Gdk, Gtk
        self.win.cfg["ui"]["tiles"] = "lanes"
        self.assertTrue(self.win._key(None, Gdk.KEY_Escape, 0, 0))
        self.assertTrue(self.win.curtain_shown())
        self.assertFalse(self.win.side_scroll.get_visible())
        tiles = []
        stack = [self.win.curtain_tiles]
        while stack:
            w = stack.pop()
            if isinstance(w, Gtk.Button) and w.has_css_class("ft-lane-tile"):
                tiles.append(w)
            c = w.get_first_child()
            while c is not None:
                stack.append(c)
                c = c.get_next_sibling()
        home = next(b for b in tiles
                    if b.get_child().get_text().split("\n")[-1] == self.win.lane_title("home"))
        home.emit("clicked")
        self.assertTrue(pump(lambda: not self.win.curtain_shown(), 3))
        self.assertTrue(self.win.side_scroll.get_visible())
        self.assertEqual(self.win._current_lane(), "home")

    def test_the_status_line_says_what_qt_says(self):
        """Connecting, the server down (again in 20 s), a link not opened, deleted."""
        self.assertTrue(self.win._hello.startswith("@"))
        self.win._connect_failed("HTTP 502: Bad Gateway")
        self.assertIn(i18n._("server_down", err="HTTP 502: Bad Gateway"),
                      self.win.status_line.get_text())
        self.win.open_url("file:///etc/passwd")
        self.assertEqual(self.win.status_line.get_text(), i18n._("link_refused"))
        self.win.on_event("status_deleted", "999")
        self.assertEqual(self.win.status_line.get_text(), i18n._("deleted"))

    def test_translate_and_read_whole(self):
        """⋯ → Translate puts the server's translation in the text's place (the original
        a click away); 📄 the whole text opens a page — as in Qt."""
        from fedtail.model import Translation
        lane = self._lane("home")
        card = next(c for c in lane.rows.values() if c.post.id == "011")
        self.view.translate = lambda p: _done(Translation("<p>hello</p>", "ru", "test"))
        from dataclasses import replace
        self.core.caps = replace(self.core.caps, translation=False)
        card.translate()  # a server that can't: said, as in Qt
        self.assertIn(i18n._("translate_none"), self.win.status_line.get_text())
        self.core.caps = replace(self.core.caps, translation=True)
        card.translate()
        self.assertTrue(pump(lambda: getattr(card, "showing_translation", False), 3))
        card.translate()
        self.assertFalse(card.showing_translation)
        self.view.long_form = lambda st: _done({"name": "Статья", "start": "", "end": "",
                                                "location": "", "summary": "",
                                                "content": "<p>всё</p>",
                                                "url": "https://e.test/a"})
        pw = self.win.read_whole(card.post)  # the common place, as in Qt
        self.assertTrue(pump(lambda: pw.page is not None and any(
            r.kind == "heading" and r.title == "Статья" for r in pw.page.rows), 3))
        pw.window.close()

    def test_add_to_list(self):
        """"Add to list" from a post's ⋯ and a profile, as in Qt: someone not followed —
        the ticks dead under "follow first", Follow right there."""
        lane = self._lane("home")
        card = next(c for c in lane.rows.values() if c.post.id == "011")
        card._fill_menu(card.more)
        labels = [b.get_label() for b in _walk(card.more.get_popover())
                  if isinstance(b, Gtk.Button)]
        self.assertIn(i18n._("add_to_list"), labels)
        pop = self.win.lists_popover(card.post.author, card.more)
        self.assertTrue(pump(lambda: any(
            isinstance(w, Gtk.Label) and w.get_text() == i18n._("list_follow_first")
            for w in _walk(pop)), 3))
        pop.popdown()

    def test_collections_in_a_place_window(self):
        """Collections (Mastodon 4.6): the shared place in a window of its own — made
        from its form, someone put in from "Add to collection", as the web page does."""
        pw = self.win.open_place("collections")
        self.assertTrue(pump(lambda: "name" in pw.fields, 3))
        pw.fields["name"][1].set_text("Друзья")
        pw.press(pw.places.page("collections").submit)
        self.assertTrue(pump(lambda: len(self.world.collections) == 1, 3))
        cid = next(iter(self.world.collections))
        put = self.win.open_place("collect", "B")
        self.assertTrue(pump(lambda: put.rows.get_first_child() is not None and
                             any(isinstance(w, Gtk.Button) for w in _walk(put.rows)), 3))
        toggle = next(w for w in _walk(put.rows) if isinstance(w, Gtk.Button))
        toggle.emit("clicked")
        self.assertTrue(pump(lambda: self.world.collections[cid]["members"], 3))
        pw.window.close()
        put.window.close()

    def test_a_places_button_keeps_the_page_where_it_was(self):
        """≡ → Lanes, ↓ on a lane mid-page: the page drawn again stays where it was (GTK
        handed the focus on and the viewport ran after it, 10.11), as Qt's."""
        pw = self.win.open_place("lanes")
        pw.window.set_default_size(640, 300)
        self.assertTrue(pump(lambda: pw.page is not None, 3))
        pump(timeout=0.4)
        scroll = pw.rows.get_ancestor(Gtk.ScrolledWindow)
        adj = scroll.get_vadjustment()
        adj.set_value((adj.get_upper() - adj.get_page_size()) / 2)
        pump(timeout=0.2)
        before = adj.get_value()

        def on_screen(b):
            ok, r = b.compute_bounds(scroll)
            return ok and 0 < r.get_y() < scroll.get_height() - 20
        b = next(w for w in _walk(pw.rows) if isinstance(w, Gtk.Button)
                 and w.get_label() == "↓" and on_screen(w))
        b.grab_focus()
        page0 = pw.page
        b.emit("clicked")
        self.assertTrue(pump(lambda: pw.page is not page0, 3))
        pump(timeout=0.4)
        self.assertLess(abs(adj.get_value() - before), adj.get_page_size())
        pw.window.close()

    def test_place_and_settings_scrollbars_beside_the_buttons(self):
        """A place (≡ → Lanes) and the settings: the scrollbar takes a strip of its own,
        as in Qt — not GTK's overlay one drawn over "Take", "Edit…" at the right edge;
        the content ends left of the scrollbar."""
        from gi.repository import Graphene

        from fedtail.frontends.gtk.settings import SettingsWindow
        pw = self.win.open_place("lanes")
        self.assertTrue(pump(lambda: any(isinstance(w, Gtk.Button)
                                         for w in _walk(pw.rows)), 3))
        sw = Gtk.ScrolledWindow
        scroll = pw.rows.get_ancestor(sw)
        self.assertFalse(scroll.get_overlay_scrolling())
        s = SettingsWindow(self.win)
        s.present()
        pump(timeout=0.3)
        # the chapters and the page (a drop-down's own popup list is GTK's business)
        for w in (s.list.get_ancestor(sw), s.scroll):
            self.assertFalse(w.get_overlay_scrolling())
        # the rows' right edge stops where the vertical scrollbar begins
        pw.window.set_default_size(640, 200)
        pump(timeout=0.3)
        bar = scroll.get_vscrollbar()
        if bar.get_mapped() and bar.get_width() > 0:
            ok, pt = pw.rows.compute_point(scroll, Graphene.Point().init(
                pw.rows.get_width(), 0))
            self.assertTrue(ok)
            self.assertLessEqual(pt.x, bar.get_allocation().x + 0.5)
        s.close()
        pw.window.close()

    def test_a_lists_menu_in_the_sidebar(self):
        """A right click on a list: who's in it, up/down, rename, exclusive, delete —
        as in Qt; on another lane: a new list."""
        from fedtail.frontends.gtk import lists
        row = next((r for n, r in self.win.lane_rows.items() if not n.startswith("list:")))
        pop = lists.lane_menu(self.win, row)
        if self.win.cfg["lists"]["enabled"]:
            labels = [b.get_label() for b in _walk(pop) if isinstance(b, Gtk.Button)]
            self.assertIn(i18n._("list_new"), labels)
            pop.popdown()
        made = []
        self.win.call(self.view.create_list("Друзья"), made.append)
        self.assertTrue(pump(lambda: made and f"list:{made[0].id}" in self.win.lane_rows, 5))
        row = self.win.lane_rows[f"list:{made[0].id}"]
        pop = lists.lane_menu(self.win, row)
        labels = [b.get_label() for b in _walk(pop) if isinstance(b, Gtk.Button)]
        for key in ("list_people", "list_rename", "list_delete"):
            self.assertIn(i18n._(key), labels)
        pop.popdown()
        page = lists.open_list_people(self.win, made[0])
        self.assertIsNotNone(page)

    def test_announcements(self):
        """The server's announcements as Qt's strip: shown, "Got it" sends it away."""
        from fedtail.model import Announcement
        bar = self.win.announce_bar
        bar.got([Announcement(id="A1", html="<p>Обновление сервера в полночь</p>")])
        self.assertTrue(bar.get_visible())
        self.assertIn("Обновление", bar.body.get_text())
        bar.dismiss()
        self.assertFalse(bar.get_visible())

    def test_about_says_what_qt_says(self):
        before = set(Gtk.Window.list_toplevels())
        self.win.about()
        pump(timeout=0.3)
        new = [w for w in Gtk.Window.list_toplevels() if w not in before]
        self.assertEqual(len(new), 1)
        # the cards (gtk/about.py), as Qt's: every label's words, made_by_long among them
        words = []

        def walk(w):
            if isinstance(w, Gtk.Label):
                words.append(w.get_label())
            child = w.get_first_child()
            while child is not None:
                walk(child)
                child = child.get_next_sibling()
        walk(new[0])
        self.assertIn(i18n._("made_by_long"), words)
        new[0].close()

    def test_about_checks_for_updates_now(self):
        """About's "Updates" row: "Check now" asks the website at once, the row says
        the answer and offers the release's page (as Qt's, as the common place's)."""
        from unittest import mock
        self.core._own_hosts = lambda: {"social.real-server.org"}  # not made up
        dlg = self.win.about()
        self.assertEqual(dlg._update_words.get_text(), i18n._("about_upd_never"))
        with mock.patch("fedtail.core.remote.get_json", lambda *a, **k: {"version": "9.0.0"}):
            dlg._update_check.emit("clicked")
            self.assertTrue(pump(lambda: "9.0.0" in dlg._update_words.get_text(), 5))
        self.assertTrue(dlg._update_check.get_sensitive())
        dlg.close()

    def test_edit_my_profile(self):
        """My profile's Edit as in Qt: loaded, only what changed goes to the server."""
        ed = self.win.edit_profile()
        self.assertTrue(pump(lambda: ed.loaded is not None, 5))
        self.assertEqual(ed.changes(), {})
        ed.name.set_text("Новое имя")
        self.assertEqual(ed.changes(), {"name": "Новое имя"})
        ed.dlg.close()

    def test_find_in_the_lane(self):
        """Ctrl+F as in Qt: the words, "1 of 1", the card brought and marked."""
        bar = self.win.find_bar
        bar.open()
        self.assertTrue(bar.get_visible())
        bar.entry.set_text("коммент")
        bar.search(jump=True)
        lv = self.win.current_lane_view()
        self.assertIsNotNone(lv, "no lane in front")
        self.assertEqual(len(bar.hits), 1)
        self.assertTrue(pump(lambda: bar._marked is not None, 3))
        self.assertTrue(bar._marked.has_css_class("ft-found"))
        self.assertEqual(bar.count.get_text(), i18n._("find_count", i=1, n=1))
        bar.entry.set_text("нет такого слова")
        bar.search(jump=True)
        self.assertEqual(bar.count.get_text(), i18n._("find_none"))
        bar.close_bar()
        self.assertFalse(bar.get_visible())

    def test_find_deeper_and_in_every_lane(self):
        """As Qt: "Deeper" looks through everything stored for the lane; "In every
        lane" — everything stored, lane by lane, and goes to the lane of the match."""
        bar = self.win.find_bar
        bar.open()
        bar.entry.set_text("коммент")
        bar.search(jump=True)
        self.assertTrue(bar.deeper.get_visible())
        bar.deeper.emit("clicked")
        self.assertTrue(pump(lambda: bar.deeper.get_sensitive(), 3))
        bar.everywhere.set_active(True)
        self.assertTrue(pump(lambda: bar.all_hits, 5))
        self.assertFalse(bar.deeper.get_visible())
        lanes = {h["lane"] for h in bar.all_hits}
        self.assertIn("home", lanes)
        self.assertTrue(pump(lambda: bar._marked is not None, 3))
        bar.everywhere.set_active(False)  # (remembered: off again for the next tests)
        bar.close_bar()

    def test_a_reply_opens_with_the_cursor_after_the_author(self):
        """13.12, the author: in a reply the cursor stood after every nick — the editor
        put it at the end once shown, past the copy (post.reply_mentions = "cc")."""
        from unittest import mock
        post = self.view.by_id("011")
        with mock.patch("fedtail.frontends.common.compose.reply_prefix",
                        lambda _v, _p: ("@bob@social.example ", "\n\n@georgia_news")):
            dlg = self.win.compose(reply_to=post)
        pump(lambda: False, 0.3)  # its idle callbacks: the cursor put once it is shown
        buf = dlg.buffer
        at = buf.get_iter_at_mark(buf.get_insert()).get_offset()
        self.assertEqual(at, len("@bob@social.example "))
        dlg.discard()

    def test_reply_in_the_editor(self):
        from fedtail.frontends.gtk.compose import ComposeWindow
        post = self.view.by_id("011")
        dlg = self.win.compose(reply_to=post)
        self.assertIsInstance(dlg, ComposeWindow)
        self.assertTrue(dlg._text().startswith("@bob@social.example"))
        dlg.buffer.insert_at_cursor("ответ из GTK")
        before = len(self.world.posted)
        dlg.send()
        self.assertTrue(pump(lambda: len(self.world.posted) > before, 5))
        text, _vis, reply_to, _md = self.world.posted[-1]
        self.assertEqual(reply_to, "011")
        self.assertTrue(text.endswith("ответ из GTK"))
        self.assertFalse(self.view.get_draft(dlg.key))
        # "you replied" under the post answered, at once (not at the next poll)
        card = next(c for c in self._lane("home").rows.values() if c.post.id == "011")
        self.assertTrue(pump(lambda: bool(card.mine_ids), 5))

    def test_the_editor_leaves_out_its_parts_and_the_counter_follows_its_mode(self):
        """post.editor_parts = []: no 📎 ☺ 📊 ⚠, no who-sees-it or language in the rows,
        no title strip, no ⋯, no tips — the text and Send stay. post.char_counter: "near"
        shows the count from 80 % of the limit, "off" never, but a text over the limit is
        told on a line of its own, and Send is not taken away."""
        post = self.win.cfg["post"]
        was = post["editor_parts"], post["char_counter"]

        def restore():
            post["editor_parts"], post["char_counter"] = was
        self.addCleanup(restore)
        full = self.win.compose()
        self.assertIsNotNone(full.vis.get_parent())
        self.assertIsNotNone(full.more_btn.get_parent())
        self.assertIsNotNone(full.size_btn.get_root())
        full.close()
        post["editor_parts"] = []
        dlg = self.win.compose()
        for w in (dlg.attach_btn, dlg.emoji_btn, dlg.poll_btn, dlg.cw_btn, dlg.vis, dlg.lang,
                  dlg.more_btn):
            self.assertIsNone(w.get_parent(), w)  # in no bar and no row
        self.assertIsNone(dlg.size_btn.get_root())  # the title strip is not in the window
        if dlg.format_bar is None:
            self.assertIsNone(dlg.tool_bar)
        self.assertTrue(dlg.text.get_visible())
        self.assertTrue(dlg.send_btn.get_visible())
        dlg._say("a tip")
        self.assertFalse(dlg.hint.get_visible())
        dlg._say("a warning", True)
        self.assertTrue(dlg.hint.get_visible())
        dlg._say("")
        limit = self.view.post_limit(None, None)
        post["char_counter"] = "near"
        dlg.buffer.set_text("x" * (limit // 10))
        self.assertFalse(dlg.counter.get_visible())
        dlg.buffer.set_text("x" * (limit * 85 // 100))
        self.assertTrue(dlg.counter.get_visible())
        post["char_counter"] = "off"
        dlg.buffer.set_text("x" * (limit * 85 // 100))
        self.assertFalse(dlg.counter.get_visible())
        self.assertFalse(dlg.over.get_visible())
        dlg.buffer.set_text("x" * (limit * 110 // 100))
        self.assertFalse(dlg.counter.get_visible())
        self.assertTrue(dlg.over.get_visible())
        self.assertIn(str(limit), dlg.over.get_text())
        self.assertTrue(dlg.send_btn.get_sensitive())
        dlg.close()

    def test_the_editor_is_a_panel_in_the_window(self):
        """As Qt's: over the window's middle, following its size; language, Later,
        Preview, Discard; one editor at a time."""
        dlg = self.win.compose()
        self.assertIs(dlg.get_parent(), self.win.overlay)
        pump(lambda: dlg.get_width() > 0, 3)
        self.assertLessEqual(dlg.get_width(), self.win.overlay.get_width())
        self.assertEqual(dlg.language(), self.core.cfg["post"].get("language") or "")
        dlg._set_language("ka")
        self.assertEqual(dlg.language(), "ka")
        dlg.buffer.set_text("**жирно** и _нет_")
        prev = dlg.preview()
        self.assertTrue(prev.get_visible())
        prev.close()
        later = dlg.ask_schedule()
        later.close()
        other = self.win.compose()  # the first one goes, its text kept — and back
        self.assertTrue(dlg.closed)
        self.assertIsNone(dlg.get_parent())
        self.assertEqual(other._text(), "**жирно** и _нет_")
        asked = []
        self.win.confirm = lambda _t, _x, then: asked.append(then)
        other.discard()
        asked[0]()
        self.assertTrue(other.closed)
        self.assertFalse(self.view.get_draft(other.key))

    def test_the_formatting_buttons(self):
        """post.format_bar: as Qt's — Markdown around the selection, off again, one undo."""
        self.core.cfg["account"]["markdown"] = "on"
        self.addCleanup(self.core.cfg["account"].__setitem__, "markdown", "auto")
        self.core.cfg["post"]["format_bar"] = "left"
        self.addCleanup(self.core.cfg["post"].__setitem__, "format_bar", "left")
        dlg = self.win.compose()
        self.assertIsNotNone(dlg.format_bar)
        from gi.repository import Gtk as G
        self.assertEqual(dlg.format_bar.get_orientation(), G.Orientation.VERTICAL)
        self.assertIsNotNone(dlg.format_bar.holder.get_next_sibling())  # the first: the text after
        dlg.buffer.set_text("say hi 😀 now")
        b = dlg.buffer
        b.select_range(b.get_iter_at_offset(4), b.get_iter_at_offset(8))
        dlg.format_bar.buttons["bold"].emit("clicked")
        self.assertEqual(dlg._text(), "say **hi 😀** now")
        s, e = b.get_selection_bounds()
        self.assertEqual((s.get_offset(), e.get_offset()), (6, 10))
        dlg.format_bar.buttons["bold"].emit("clicked")
        self.assertEqual(dlg._text(), "say hi 😀 now")
        dlg.format_bar.buttons["list"].emit("clicked")
        self.assertTrue(dlg._text().startswith("- say"))
        dlg.close()
        self.core.cfg["post"]["format_bar"] = "bottom"  # a row under the text
        dlg = self.win.compose()
        self.assertEqual(dlg.format_bar.get_orientation(), G.Orientation.HORIZONTAL)
        self.assertIsNone(dlg.format_bar.get_next_sibling())  # the last one: below
        dlg.close()
        self.core.cfg["post"]["format_bar"] = "off"
        dlg = self.win.compose()
        self.assertIsNone(dlg.format_bar)
        dlg.close()

    def test_the_editor_is_laid_out_by_one_idea(self):
        """As Qt's: the bar by the text is what goes INTO the post (marks, a line, then a
        file, an emoji, a poll, a warning); the strip under it is the attachments' alone;
        the bottom row is how the post GOES, the rare things in "⋯". A column that doesn't
        fit the text's height gives the insert group a column of its own on the other
        side, and takes it back when there is room."""
        from gi.repository import Gtk as G
        self.core.cfg["account"]["markdown"] = "on"
        self.addCleanup(self.core.cfg["account"].__setitem__, "markdown", "auto")
        self.addCleanup(self.core.cfg["post"].__setitem__, "format_bar", "left")
        png = self._png()

        def under(widget, ancestor):
            while widget is not None and widget is not ancestor:
                widget = widget.get_parent()
            return widget is ancestor

        self.core.cfg["post"]["format_bar"] = "top"
        dlg = self.win.compose()
        pump(timeout=0.3)
        bar = dlg.tool_bar
        inserts = (dlg.attach_btn, dlg.emoji_btn, dlg.poll_btn, dlg.cw_btn)
        self.assertIs(bar, dlg.format_bar)
        for b in inserts:
            self.assertIs(b.get_parent(), bar)
        self.assertIsInstance(dlg.poll_btn, G.ToggleButton)
        self.assertIsInstance(dlg.cw_btn, G.ToggleButton)
        # one row, after the marks, all of one size
        last = dlg.format_bar.buttons["list"]
        for b in inserts:
            here, there = b.compute_bounds(bar)[1], last.compute_bounds(bar)[1]
            self.assertGreater(here.get_x(), there.get_x())
            self.assertEqual(here.get_y(), there.get_y())
        self.assertEqual({(round(b.compute_bounds(bar)[1].get_width()),
                           round(b.compute_bounds(bar)[1].get_height()))
                          for b in list(bar.buttons.values()) + list(inserts)}, {(30, 30)})
        self.assertTrue(bar.line.get_visible())
        # the strip: only with something attached
        self.assertFalse(dlg.media_box.get_visible())
        dlg.add_paths([str(png)])
        self.assertTrue(dlg.media_box.get_visible())
        for b in (dlg.pics_btn, dlg.sensitive_btn):
            self.assertTrue(under(b, dlg.media_box))
        self.assertTrue(dlg.sensitive_btn.get_visible())
        self.assertFalse(dlg.attach_btn.get_visible() and under(dlg.attach_btn, dlg.media_box))
        dlg._remove_media(dlg.media[0], dlg.media_rows.get_first_child())
        self.assertFalse(dlg.media_box.get_visible())
        # how it goes: the left half, the right half, the rare things behind "⋯"
        self.assertIs(dlg.vis.get_parent().get_parent(), dlg.lang.get_parent().get_parent())
        self.assertIs(dlg.vis.get_parent().get_parent(),
                      dlg.later_btn.get_parent().get_parent())
        self.assertIs(dlg.more_btn.get_parent(), dlg.send_btn.get_parent())
        self.assertIsNot(dlg.vis.get_parent().get_parent(), dlg.send_btn.get_parent())
        self.assertEqual(dlg.more_btn._ft_tip, i18n._("compose_more_tip"))
        self.assertEqual(dlg.more_label.get_label(), "⋯")
        menu = dlg.more_menu.get_child()
        self.assertEqual([w for w in _walk(menu) if isinstance(w, G.Button)],
                         [dlg.shelve_btn, dlg.drafts_btn, dlg.discard_btn, dlg.close_btn])
        self.assertTrue(dlg.discard_btn.get_visible())
        self.assertIn("Esc", dlg.close_btn.get_label())
        self.assertFalse(under(dlg.close_btn, dlg.vis.get_parent().get_parent()))
        self.assertEqual(dlg.preview_btn.get_label(), "👁")  # words in its tooltip
        dlg.close()
        # no marks: the insert buttons still stand, in a row over the text
        self.core.cfg["post"]["format_bar"] = "off"
        dlg = self.win.compose()
        pump(timeout=0.3)
        self.assertIsNone(dlg.format_bar)
        inserts = (dlg.attach_btn, dlg.emoji_btn, dlg.poll_btn, dlg.cw_btn)
        self.assertEqual({b.compute_bounds(dlg.tool_bar)[1].get_y() for b in inserts}, {0.0})
        self.assertIs(dlg.attach_btn.get_parent(), dlg.tool_bar)
        self.assertIs(dlg.tool_bar.get_next_sibling(), dlg.sides.get_last_child())
        self.assertEqual(dlg.tool_bar.get_orientation(), G.Orientation.HORIZONTAL)
        dlg.close()

        # a column at the side: one while it fits, two when the text's height is short
        self.core.cfg["post"]["format_bar"] = "left"
        self.win.set_default_size(1100, 900)
        pump(timeout=0.3)
        dlg = self.win.compose()
        pump(timeout=0.5)
        inserts = (dlg.attach_btn, dlg.emoji_btn, dlg.poll_btn, dlg.cw_btn)
        self.assertIs(dlg.tool_bar.holder, dlg.sides.get_first_child())
        for b in inserts:
            self.assertIs(b.get_parent(), dlg.tool_bar)
        self.assertFalse(dlg.side_bar.holder.get_visible())
        from unittest import mock

        from fedtail.frontends.gtk import markup
        room = dlg.sides.get_height()
        self.assertGreaterEqual(room, markup.needs(dlg.tool_bar))
        # (the window grows with a poll or a strip here, no window manager to stop it:
        # the text's row is told it is low)
        with mock.patch.object(dlg.sides, "get_height", return_value=200):
            dlg.poll_btn.set_active(True)
            dlg._balance()
            for b in inserts:
                self.assertIs(b.get_parent(), dlg.side_bar)
            self.assertTrue(dlg.side_bar.holder.get_visible())
            self.assertFalse(dlg.tool_bar.line.get_visible())
            self.assertIs(dlg.side_bar.holder, dlg.sides.get_last_child())  # the other side
            self.assertIs(dlg.side_bar.holder.get_prev_sibling(), dlg.sides.get_first_child()
                          .get_next_sibling())  # (the text between the two columns)
            self.assertEqual(len(dlg.format_bar.buttons), 7)
            for b in dlg.format_bar.buttons.values():
                self.assertIs(b.get_parent(), dlg.tool_bar)
            # the tick sees it too, with no call of ours
            dlg._balance()
            self.assertTrue(dlg.side_bar.holder.get_visible())
        # room again: they are back
        dlg.poll_btn.set_active(False)
        with mock.patch.object(dlg.sides, "get_height", return_value=room):
            dlg._balance()
        for b in inserts:
            self.assertIs(b.get_parent(), dlg.tool_bar)
        self.assertFalse(dlg.side_bar.holder.get_visible())
        self.assertTrue(dlg.tool_bar.line.get_visible())
        dlg.close()

    def test_editor_keeps_a_draft(self):
        dlg = self.win.compose()
        dlg.buffer.set_text("недописанное")
        dlg.close()
        pump(timeout=0.2)
        self.assertEqual(self.view.get_draft(dlg.key)["text"], "недописанное")
        again = self.win.compose()
        self.assertEqual(again._text(), "недописанное")
        again.buffer.set_text("")
        again.close()
        pump(timeout=0.2)
        self.assertFalse(self.view.get_draft(again.key))

    def test_pictures_dropped_and_pasted(self):
        """As Qt's: files and pictures dropped on the editor or pasted with Ctrl+V become
        attachments (a picture without a file kept as PNG in the profile's folder); a
        drop on the window starts a post with them; text on the clipboard stays text."""
        import struct
        import zlib

        from gi.repository import Gio

        from fedtail.frontends.gtk import dropin
        png = Path(self._tmp.name) / "drop.png"

        def chunk(k, d):
            return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
        png.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(
            ">IIBBBBB", 2, 1, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(
                b"\x00" + b"\x10\x20\x30" * 2)) + chunk(b"IEND", b""))
        texture = Gdk.Texture.new_from_filename(str(png))
        note = Path(self._tmp.name) / "note.txt"
        note.write_text("x")
        files = Gdk.FileList.new_from_list([Gio.File.new_for_path(str(png)),
                                            Gio.File.new_for_path(str(note))])
        data = self.view.paths.data_dir
        self.assertEqual(dropin.paths_of(files, data), [str(png)])  # media only
        pasted = dropin.paths_of(texture, data)
        self.assertEqual(len(pasted), 1)
        self.assertTrue(Path(pasted[0]).is_file())
        self.assertEqual(Path(pasted[0]).parent, Path(data) / "attachments")

        dlg = self.win.compose()
        dlg.add_paths([str(png), str(png)])  # each once
        self.assertEqual([m[0] for m in dlg.media], [str(png)])
        # Ctrl+V: a picture on the clipboard goes in as an attachment
        clip = dlg.get_clipboard()
        clip.set_content(Gdk.ContentProvider.new_for_value(texture))
        self.assertEqual(dropin.wants_paste(clip), "picture")
        self.assertTrue(dlg._paste_key(None, Gdk.KEY_v, 0, Gdk.ModifierType.CONTROL_MASK))
        self.assertTrue(pump(lambda: len(dlg.media) == 2, 3))
        # files copied in a file manager
        clip.set_content(Gdk.ContentProvider.new_for_value(
            Gdk.FileList.new_from_list([Gio.File.new_for_path(str(png))])))
        self.assertEqual(dropin.wants_paste(clip), "files")
        # text: not ours, the text field pastes it
        clip.set("просто текст")
        self.assertIsNone(dropin.wants_paste(clip))
        self.assertFalse(dlg._paste_key(None, Gdk.KEY_v, 0, Gdk.ModifierType.CONTROL_MASK))
        dlg.buffer.set_text("")
        dlg.close()
        # dropped on the window: a new post with the picture
        self.win._dropped([str(png)])
        c = self.win.composer
        self.assertIsNotNone(c)
        self.assertFalse(c.closed)
        # (the first editor's two pictures came back with its draft: the drop adds none)
        self.assertEqual([m[0] for m in c.media].count(str(png)), 1)
        for item in list(c.media):
            c._remove_media(item, c.media_rows.get_first_child())
        c.close()

    def test_a_drafts_poll_can_be_taken_off_where_there_is_none(self):
        """A draft with a poll and a server that has none (Friendica): the button to undo
        it is there — hidden, the post could only be refused, over and over."""
        from unittest import mock
        self.core.save_draft("new", {"text": "x", "poll": {
            "options": ["a", "b"], "expires_in": 3600, "multiple": False}})
        with mock.patch("fedtail.frontends.common.compose.poll_offered", return_value=False):
            dlg = self.win.compose()
            self.assertTrue(dlg.poll_btn.get_visible())
            self.assertTrue(dlg.poll_btn.get_active())
            dlg.poll_btn.set_active(False)
            self.assertFalse(dlg.poll_data())
            self.core.delete_draft("new")
            self.assertFalse(self.win.compose().poll_btn.get_visible())

    def test_editor_pictures_and_poll(self):
        import struct
        import zlib
        png = Path(self._tmp.name) / "p.png"
        raw = b"\x00" + b"\x10\x20\x30" * 4

        def chunk(k, d):
            return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
        png.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(
            ">IIBBBBB", 4, 1, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) +
            chunk(b"IEND", b""))
        dlg = self.win.compose()
        dlg._add_media(str(png))
        self.assertFalse(dlg.poll_btn.get_sensitive())  # pictures or a poll, not both
        self.assertTrue(dlg.sensitive_btn.get_visible())
        # the focus point and the description, in a window of their own (as Qt's)
        fd = dlg._focus_dialog(dlg.media[0])
        fd._clicked(0, 0)  # the top left corner
        self.assertEqual(fd.focus, [-1.0, 1.0])
        fd.text.get_buffer().set_text("полоска")
        fd._ok()
        self.assertEqual(dlg._media_list(), [[str(png), "полоска", [-1.0, 1.0]]])
        dlg.media[0][1].set_text("")
        # #tags all small: screen readers spell them as one word — said
        dlg.buffer.set_text("#georgianews")
        self.assertTrue(pump(lambda: dlg.camel.get_visible(), 2))
        asked = []
        dlg._ask_alt = lambda n, *_a: asked.append(n)
        dlg.buffer.set_text("с картинкой")
        dlg.send()
        self.assertEqual(asked, [1])  # no description: asked first
        dlg._remove_media(dlg.media[0], dlg.media_rows.get_first_child())
        self.assertTrue(dlg.poll_btn.get_sensitive())
        dlg.poll_btn.set_active(True)
        self.assertFalse(dlg.attach_btn.get_sensitive())
        dlg.poll_options[0].set_text("да")
        self.assertIsNone(dlg.poll_data())  # one option is no poll
        dlg.poll_options[1].set_text("нет")
        self.assertEqual(dlg.poll_data()["options"], ["да", "нет"])
        dlg.close()
        pump(timeout=0.2)
        back = self.win.compose()
        self.assertTrue(back.poll_btn.get_active())  # the draft kept the poll
        self.assertEqual(back.poll_options[1].get_text(), "нет")
        back.close()

    def test_a_picture_edited_before_it_goes(self):
        """"Edit the picture…" (a tester, 102), as Qt's: crop, turn, marks — the
        attachment becomes the edited copy (common/imageedit makes it), the reader's
        file untouched."""
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")
        pic = Path(self._tmp.name) / "photo.jpg"
        Image.new("RGB", (400, 200), (90, 90, 90)).save(pic, "JPEG")
        dlg = self.win.compose()
        dlg._add_media(str(pic))
        fd = dlg._focus_dialog(dlg.media[0])
        self.assertTrue(fd.edit_btn.get_visible())
        ed = fd.edit_picture()
        pump(timeout=0.1)
        self.assertIsNotNone(ed.pic.get_paintable())
        self.assertEqual(ed.size, (760, 380))  # 2:1, as wide as the view
        ed.set_tool("rect")
        ed._press(0.1, 0.1)
        ed._move(0.5, 0.5)
        ed.layer.queue_draw()
        pump(timeout=0.1)  # the mark being dragged drawn over
        ed._release(0.6, 0.6)
        self.assertEqual([m["kind"] for m in ed.marks], ["rect"])
        ed._turn()  # 200×400 now; the mark turned with it
        self.assertEqual(ed.marks[0]["points"], [[0.9, 0.1], [0.4, 0.6]])
        ed.set_tool("crop")
        ed._press(0.0, 0.0)
        ed._release(1.0, 0.5)
        self.assertEqual(ed.crop, [0.0, 0.0, 1.0, 0.5])
        ed.bright.set_value(150)
        ed.undo()  # the crop undone…
        self.assertIsNone(ed.crop)
        ed.set_crop([0, 0, 1, 0.5])  # …and made again
        pump(timeout=0.1)  # the crop's shade drawn
        ed.set_color("#2060e0")
        ed.set_tool("pen")
        ed._press(0.2, 0.2)
        ed._move(0.3, 0.25)
        ed._release(0.4, 0.3)
        self.assertEqual(ed.marks[-1]["color"], "#2060e0")
        ed.undo()  # the pencil's stroke gone
        self.assertEqual(len(ed.marks), 1)
        self.assertEqual(ed.edit()["brightness"], 1.5)
        ed.accept()
        pump(timeout=0.1)
        self.assertNotEqual(fd.path, str(pic))
        self.assertIsNone(fd.focus)  # set anew: the crop moved what it pointed at
        fd._ok()
        got = dlg.media[0][0]
        self.assertEqual(got, fd.path)
        with Image.open(got) as im:
            self.assertEqual(im.size, (200, 200))
        with Image.open(pic) as im:
            self.assertEqual(im.size, (400, 200))  # mine untouched
        self.assertEqual(dlg._media_list()[0][0], got)  # the copy is what goes
        self.assertIn("-edited-", dlg._media_names[id(dlg.media[0])].get_text())
        # Cancel: nothing done, the picture as it was
        fd2 = dlg._focus_dialog(dlg.media[0])
        ed2 = fd2.edit_picture()
        ed2.set_tool("rect")
        ed2._press(0.1, 0.1)
        ed2._release(0.5, 0.5)
        ed2.reject()
        self.assertEqual(fd2.path, got)
        fd2.dlg.close()
        dlg._remove_media(dlg.media[0], dlg.media_rows.get_first_child())
        dlg.close()

    def test_the_picture_editor_is_where_it_can_be_seen(self):
        """"Edit the picture…" by the attached picture (post.picture_edit_button) and in
        the row's right-click menu, as Qt's: found without the description's window."""
        from fedtail.frontends.common import imageedit
        from fedtail.i18n import _
        if not imageedit.available():
            self.skipTest("Pillow is not installed")
        from PIL import Image
        pic = Path(self._tmp.name) / "photo2.jpg"
        Image.new("RGB", (400, 200), (90, 90, 90)).save(pic, "JPEG")
        dlg = self.win.compose()
        dlg._add_media(str(pic))
        item = dlg.media[0]
        btn = dlg._edit_btns[id(item)]
        self.assertTrue(btn.get_visible())
        self.assertEqual(btn.get_label(), "✎ " + _("img_edit"))
        ed = dlg.edit_picture()
        pump(timeout=0.1)
        self.assertEqual(ed.path, str(pic))
        ed.set_crop([0, 0, 1, 0.5])
        ed.accept()
        pump(timeout=0.1)
        self.assertNotEqual(item[0], str(pic))
        self.assertEqual(dlg._media_list()[0][0], item[0])
        dlg._row_menu(item, dlg.media_rows.get_first_child())
        self.assertTrue(dlg.row_edit_item is not None)
        dlg.row_menu.popdown()
        dlg._remove_media(item, dlg.media_rows.get_first_child())
        # post.picture_edit_button off: no button
        dlg.cfg["post"]["picture_edit_button"] = False
        self.addCleanup(dlg.cfg["post"].__setitem__, "picture_edit_button", True)
        dlg._add_media(str(pic))
        self.assertNotIn(id(dlg.media[0]), dlg._edit_btns)
        dlg.close()

    def test_one_posts_pictures(self):
        """"Pictures:" — a preset or one's own for this post, the settings untouched
        (a tester, 100), as Qt's: what the button says, its menu, the draft keeps it, the
        sending asks fit_media for it."""
        from unittest import mock

        from fedtail.frontends.gtk import dialogs
        dlg = self.win.compose()
        self.assertEqual(dlg.pics_btn.get_label(),
                         i18n._("pics_choice", name=i18n._("pics_as_set")))
        self.assertEqual(dlg.pics_btn._ft_tip, i18n._("pics_tip"))
        dlg.set_pictures("light")
        self.assertEqual(dlg.pics_btn.get_label(),
                         i18n._("pics_choice", name=i18n._("pics_light")))
        # the menu: the presets, this one marked, and one's own at the bottom
        items = _children(dlg._pics_menu().get_child())
        marked = [c.get_label() for c in items
                  if isinstance(c, Gtk.CheckButton) and c.get_active()]
        self.assertEqual(marked, [i18n._("pics_light")])
        self.assertEqual(items[-1].get_label(), i18n._("pics_own"))
        items[0].set_active(True)  # "as set"
        self.assertEqual(dlg.pictures, "")

        def answer(text):
            return lambda _p, _t, _q, then, **_k: then(text)
        with mock.patch.object(dialogs, "ask_text", answer("jpeg 70  480")):
            dlg._pics_own()
        self.assertEqual(dlg.pictures, "jpeg 70 480")
        with mock.patch.object(dialogs, "ask_text", answer("gif 5")):
            dlg._pics_own()
        self.assertEqual(dlg.pictures, "jpeg 70 480")  # not understood: as it was
        self.assertIn("gif 5", dlg.hint.get_label())
        dlg.buffer.set_text("с картинкой")
        dlg.save_draft()
        self.assertEqual(self.view.get_draft(dlg.key)["pictures"], "jpeg 70 480")
        dlg.close()
        pump(timeout=0.2)
        again = self.win.compose()  # the draft back: the choice too
        self.assertEqual(again.pictures, "jpeg 70 480")
        self.assertIn("jpeg 70 480", again.pics_btn.get_label())
        seen = {}

        def fit(media, cfg, caps, folder, images=None, pictures=""):
            seen["pictures"] = pictures
            return media
        with mock.patch("fedtail.frontends.common.compose.fit_media", fit):
            again.send()
        self.assertTrue(pump(lambda: again.sent, 10))
        self.assertEqual(seen["pictures"], "jpeg 70 480")
        self.assertEqual(self.view.cfg["post"]["photo_format"], "webp")  # untouched

    def test_notifications(self):
        shown = []
        n = self.win.notifier
        n.show = shown.append
        n.cfg = dict(n.cfg, enabled=True, when_focused=True)
        n.notify([("mentions", self.core.store.get_status("013"))])
        self.assertEqual(len(shown), 1)
        self.assertEqual(shown[0].lane, "mentions")
        n.opened("thread:013")  # a click: the thread
        self.assertTrue(pump(lambda: "013" in self.win.threads, 5))

    def _events(self, lane):
        """The event rows a lane has on screen (gtk/lane.py EventRow), top to bottom."""
        from fedtail.frontends.gtk.lane import EventRow
        return [lane.rows[k] for k in lane.order if isinstance(lane.rows[k], EventRow)]

    def _open_lane(self, name):
        self.assertIn(name, self.win.lane_rows)
        self.win.select_lane(name)
        lane = self.win.lane_views[name]
        self.assertTrue(pump(lambda: lane.positioned, 5))
        return lane

    def _some_activity(self):
        mine = self.core.store.get_status("010")
        self.world.act("x1", "favourite", BOB, mine, minute=1)
        self.world.act("x2", "favourite", NEWS, mine, minute=2)
        self.world.act("x3", "follow", NEWS, minute=3)
        self.core.poll_once()  # the first fetch: history
        self.world.act("x4", "reblog", BOB, mine, minute=4)
        self.core.poll_once()
        pump(timeout=0.3)

    def test_activity_lane(self):
        """Activity is a lane like any other (LaneView, its rows from LaneModel): the
        likes listed, two of one post in one row, × at the row's end, seen on screen
        counts down, Clear asks and clears."""
        from fedtail.frontends.gtk.lane import LaneView
        self._some_activity()
        lane = self._open_lane("activity")
        self.assertIsInstance(lane, LaneView)
        self.assertTrue(pump(lambda: len(self._events(lane)) == 3, 5))  # likes: one row
        kinds = sorted(r.kind for r in self._events(lane))
        self.assertEqual(kinds, ["favourite", "follow", "reblog"])
        like = next(r for r in self._events(lane) if r.kind == "favourite")
        words = " ".join(w.get_text() for w in _walk(like) if isinstance(w, Gtk.Label))
        self.assertIn("«", words)  # the post it is about, a line of its own
        self.assertIn(i18n._("act_favourite"), words)
        # × at the row's right end, whatever the words' length
        pump(timeout=0.3)
        for r in self._events(lane):
            x = next(b for b in _walk(r) if isinstance(b, Gtk.Button) and b.get_label() == "×")
            ok, bounds = x.compute_bounds(r)
            self.assertTrue(ok)
            self.assertGreater(bounds.get_x() + bounds.get_width(), r.get_width() - 40)
        # on screen in an active window: seen, here and in the core
        if pump(lambda: self.win.is_active(), 2):
            self.assertTrue(pump(lambda: self.core.unread_count("activity") == 0, 5))
            self.assertTrue(pump(lambda: not any(r.unread for r in self._events(lane)), 5))
        # Clear: asked first, then gone here and on the server
        self.assertIsNotNone(lane.clear_btn)
        self.assertTrue(lane.clear_btn.get_visible())
        asked = []
        self.win.confirm = lambda _t, _x, then: asked.append(then)
        lane.clear_btn.emit("clicked")
        self.assertEqual(len(asked), 1)
        asked[0]()
        self.assertTrue(pump(lambda: not self.world.activity and not self._events(lane), 5))
        self.assertIsNone(self._lane("home").clear_btn)  # a lane of posts has none

    def test_events_unread_until_all_read(self):
        """Not seen yet: an event row looks unread as a post does; "mark all read" marks
        the lane's events seen too."""
        self._some_activity()
        self.win.view.mark_activity_seen = lambda upto=None: None  # nothing seen by scrolling
        lane = self._open_lane("activity")
        self.assertTrue(pump(lambda: len(self._events(lane)) == 3, 5))
        # the first fetch is history (seen); what came after it is new
        boost = next(r for r in self._events(lane) if r.kind == "reblog")
        self.assertTrue(boost.unread)
        self.assertTrue(boost.has_css_class("ft-unread"))
        self.assertGreater(self.core.unread_count("activity"), 0)
        del self.win.view.mark_activity_seen
        lane.mark_all_read()
        self.assertTrue(pump(lambda: self.core.unread_count("activity") == 0, 5))
        self.assertTrue(pump(lambda: not any(r.unread for r in self._events(lane)), 5))

    def test_event_hidden_by_its_cross(self):
        self._some_activity()
        lane = self._open_lane("activity")
        self.assertTrue(pump(lambda: len(self._events(lane)) == 3, 5))
        follow = next(r for r in self._events(lane) if r.kind == "follow")
        x = next(b for b in _walk(follow) if isinstance(b, Gtk.Button) and b.get_label() == "×")
        x.emit("clicked")
        self.assertTrue(pump(lambda: sorted(r.kind for r in self._events(lane)) ==
                             ["favourite", "reblog"], 5))

    def test_follow_request_answered_by_its_button(self):
        """A follow request is an event: in Activity (no Requests lane shown) with its
        two buttons; ✔ lets them in and the row goes."""
        self.world.requests.append(BOB)
        self.core.poll_once()
        pump(timeout=0.3)
        lane = self._open_lane("activity")
        self.assertTrue(pump(lambda: any(r.kind == "follow_request"
                                         for r in self._events(lane)), 5))
        row = next(r for r in self._events(lane) if r.kind == "follow_request")
        ok = [b for b in _walk(row) if isinstance(b, Gtk.Button) and
              b.get_label() == i18n._("ok_interaction")]
        self.assertEqual(len(ok), 1)
        ok[0].emit("clicked")
        self.assertTrue(pump(lambda: not self.world.requests and
                             not any(r.kind == "follow_request" for r in self._events(lane)),
                             5))

    def test_activity_chips_filter(self):
        """Activity's quick filters are its rule's switches, as any lane's: "follows"
        shows only the follows."""
        self._some_activity()
        lane = self._open_lane("activity")
        self.assertTrue(pump(lambda: len(self._events(lane)) == 3, 5))
        follows = next(k for k, w in lane.lm.chips if w == "@actf_follows")
        self.assertIn(follows, lane._filter_buttons)
        lane._filter_buttons[follows].set_active(True)
        self.assertTrue(pump(lambda: [r.kind for r in self._events(lane)] == ["follow"], 5))
        lane._filter_buttons["all"].set_active(True)
        self.assertTrue(pump(lambda: len(self._events(lane)) == 3, 5))

    def test_a_text_file_attached(self):
        """12.11: "📄 notes.txt" in the card; read in a window of its own, as Qt's."""
        from concurrent.futures import Future
        from unittest import mock

        from fedtail.frontends.gtk.card import Card
        from fedtail.protocols.mastodon import adapter
        st = status("097", BOB, minute=2)
        st["media_attachments"] = [{"id": "F1", "type": "unknown", "url": "https://files.test/notes.txt",
                 "preview_url": None, "description": None, "meta": {}}]
        card = Card(self.win.ctx, "t", adapter.post(st))
        marks = [w.get_label() for w in _walk(card) if isinstance(w, Gtk.Label)]
        self.assertTrue(any("📄 notes.txt" in m and "textfile" in m for m in marks), marks)
        fut = Future()
        fut.set_result("строка файла")
        with mock.patch.object(type(self.view), "attachment_text", return_value=fut):
            win = self.win.show_text_file("https://files.test/notes.txt")
        buf = win.text_view.get_buffer()
        self.assertTrue(pump(lambda: buf.get_text(buf.get_start_iter(), buf.get_end_iter(),
                                                  False) == "строка файла", 3))
        self.assertEqual(win.get_title(), "notes.txt")
        win.close()

    def test_the_core_asks_first(self):
        """A Nostr account with no follow list: asked, and begun on "yes" only."""
        from unittest import mock
        ask = {"what": "follow_list", "id": "7", "who": "@bob", "title": "T", "text": "Q",
               "yes": "Begin"}
        with mock.patch.object(self.win, "confirm") as confirm, \
                mock.patch.object(self.win, "call"), \
                mock.patch.object(type(self.win.view), "follow_anew") as begun:
            self.win.on_event("ask_first", ask)
            self.assertEqual(confirm.call_args[0][:2], ("T", "Q"))
            begun.assert_not_called()
            confirm.call_args[0][2]()
            begun.assert_called_once()

    def test_a_video_my_server_wouldnt_take_is_a_video_tile(self):
        """feed.media_from_origin: an attachment given as "unknown" (too big for my
        server) with the picture from its author's — a video tile, not a file line."""
        from unittest import mock

        from fedtail.frontends.gtk.card import Card
        from tests import test_origin_media as om
        self.win.ctx.cfg["feed"]["media_from_origin"] = True

        def card(doc, i):
            st = om.post(om.PT_URI + i, om.unknown(om.PT_FILE), i)
            with mock.patch.object(self.core, "_origin_json", lambda url: doc), \
                    mock.patch.object(self.core.bg, "submit", lambda f, *a: f(*a)), \
                    mock.patch.object(self.core, "_origin_api_json", lambda url: None):
                entry = self.view.entry(st)
            self.assertEqual([m.kind for m in entry.media], ["video"])
            return Card(self.win.ctx, i, entry), entry
        c, entry = card(om.PEERTUBE, "81")
        self.assertTrue(entry.media[0].preview)
        marks = [w.get_label() or "" for w in _walk(c) if isinstance(w, Gtk.Label)]
        self.assertFalse(any("📄" in m for m in marks), marks)
        self.assertTrue([w for w in _walk(c.media_box)
                         if isinstance(w, (Gtk.Picture, Gtk.Image, Gtk.Button))])
        c, entry = card({"type": "Note"}, "82")  # no picture anywhere: still a video
        self.assertEqual(entry.media[0].preview, "")
        marks = [w.get_label() or "" for w in _walk(c) if isinstance(w, Gtk.Label)]
        self.assertFalse(any("📄" in m for m in marks), marks)
        self.assertTrue(any("▶" in m for m in marks + [
            w.get_label() or "" for w in _walk(c) if isinstance(w, Gtk.Button)]), marks)

    def test_settings_qt_honoured_and_gtk_ignored(self):
        """feed.collapse_tags, post.cw_field, post.focus_point: GTK did as Qt does only
        with their defaults (21.11)."""
        from fedtail.frontends.gtk.card import Card
        from fedtail.protocols.mastodon import adapter
        tags = " ".join(f'<a href="https://x.test/tags/t{i}">#t{i}</a>' for i in range(8))
        card = Card(self.win.ctx, "g", adapter.post(status("094", BOB, minute=2,
                                                           text=f"<p>a</p><p>{tags}</p>")))
        self.assertIn("+5", card.body_block.layout.get_text())  # "… +5"
        self.win.cfg["post"]["cw_field"] = True
        self.addCleanup(self.win.cfg["post"].__setitem__, "cw_field", False)
        dlg = self.win.compose()
        self.assertTrue(dlg.cw.get_visible())
        dlg.close()
        self.win.cfg["post"]["focus_point"] = False
        self.addCleanup(self.win.cfg["post"].__setitem__, "focus_point", True)
        dlg = self.win.compose()
        dlg.add_paths([str(self._png())])
        self.assertFalse([w for w in _walk(dlg.media_rows) if isinstance(w, Gtk.Button)
                          and w.get_label() == "◎"])
        dlg.media.clear()
        dlg.close()

    def _png(self):
        import struct
        import zlib
        from pathlib import Path

        def chunk(k, d):
            return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
        path = Path(self._tmp.name) / "p.png"
        path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(
            ">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(
                b"\x00\x10\x20\x30")) + chunk(b"IEND", b""))
        return path

    def test_a_long_post_folds(self):
        """feed.fold_chars (12.11): its beginning and "Show all", as Qt's."""
        from fedtail.frontends.gtk.card import Card
        from fedtail.protocols.mastodon import adapter
        long_text = "<p>" + "слово " * 60 + "</p><p>" + "дальше " * 400 + "</p>"
        card = Card(self.win.ctx, "f", adapter.post(status("096", BOB, minute=2, text=long_text)))
        kids = list(_walk(card.text_box))
        more = [w for w in kids if isinstance(w, Gtk.Button)]
        self.assertEqual(len(more), 1)
        self.assertNotIn("дальше", card.body_block.layout.get_text())
        more[0].emit("clicked")
        self.assertIn("дальше", card.body_block.layout.get_text())
        self.assertFalse([w for w in _walk(card.text_box) if isinstance(w, Gtk.Button)])

    def test_the_char_count(self):
        """card.char_count (12.11): "N симв." first in the row under the post, before
        Reply; off by default."""
        from fedtail.frontends.gtk.card import Card
        from fedtail.protocols.mastodon import adapter
        st = status("095", BOB, minute=2, text="пять!")
        card = Card(self.win.ctx, "c", adapter.post(st))
        first = card.actions.get_first_child()
        self.assertNotIsInstance(first, Gtk.Label)  # off: the Reply button first
        self.win.cfg["ui"]["char_count"] = True
        self.addCleanup(self.win.cfg["ui"].__setitem__, "char_count", False)
        card = Card(self.win.ctx, "c", adapter.post(st))
        first = card.actions.get_first_child()
        self.assertIsInstance(first, Gtk.Label)
        self.assertEqual(first.get_label(), i18n._("char_count", n=5))

    def test_the_buttons_its_lane_names(self):
        """A lane's own `buttons` (24.11): those under its cards, in its order; none
        named — the usual row (common/actions.button_words)."""
        from fedtail.frontends.gtk.card import Card
        from fedtail.protocols.mastodon import adapter
        st = status("093", BOB, minute=2, vis="public")

        def row(**kw):
            card = Card(self.win.ctx, "b", adapter.post(st), **kw)
            return [getattr(w, "_ft_tip", "").split("\n")[0] for w in _walk(card.actions)
                    if isinstance(w, Gtk.Button)]
        words = [i18n._(k) for k in ("reply", "fav", "boost", "thread", "bookmark")]
        self.assertEqual([t for t in row() if t in words], words)
        self.assertEqual([t for t in row(buttons=("thread", "like")) if t in words],
                         [i18n._("thread"), i18n._("fav")])
        self.assertEqual([t for t in row(buttons=()) if t in words], [])

    def test_no_post_buttons_no_more_but_the_menu_stays(self):
        """ui.post_buttons = []: no row under the post, no ⋯; the right click still opens
        the post's menu (a popover at the click); ui.post_counts off: no numbers."""
        from fedtail.frontends.gtk.card import Card
        from fedtail.protocols.mastodon import adapter
        st = status("093", BOB, minute=2, vis="public")
        st["favourites_count"] = 4
        ui = self.win.cfg["ui"]
        was = ui["post_buttons"], ui["post_counts"], ui["bookmark_button"]

        def restore():
            ui["post_buttons"], ui["post_counts"], ui["bookmark_button"] = was
        self.addCleanup(restore)

        def labels(card):
            return [w.get_label() for w in _walk(card.actions) if isinstance(w, Gtk.Label)]
        card = Card(self.win.ctx, "b", adapter.post(st))
        self.assertIsNotNone(card.more)
        self.assertTrue(any("4" in t for t in labels(card)))
        ui["post_counts"] = False
        self.assertFalse(any("4" in t for t in labels(Card(self.win.ctx, "b",
                                                           adapter.post(st)))))
        ui["post_buttons"], ui["bookmark_button"] = [], False
        card = Card(self.win.ctx, "b", adapter.post(st))
        self.assertIsNone(card.more)
        self.assertIsNone(card.actions.get_first_child())
        self.assertFalse(card.bar.get_visible())  # no strip under the post
        holder = Gtk.Window()
        self.addCleanup(holder.destroy)
        holder.set_child(card)
        holder.present()
        card._menu_at(5, 5)  # the right click: a popover on the card itself
        self.assertTrue(pump(lambda: any(isinstance(w, Gtk.Popover) and w.get_mapped()
                                         for w in _walk(card)), 3))

    def test_post_parts_and_the_visibility_mark(self):
        """ui.post_parts = []: the card's head has no picture, handle, time, unread mark,
        #abc or "→ account"; ui.visibility_mark "private" hides the mark of who sees a
        public post and keeps it on a followers-only one."""
        from fedtail.frontends.common import actions
        from fedtail.frontends.gtk.card import Card
        from fedtail.protocols.mastodon import adapter
        ui = self.win.cfg["ui"]
        was = ui["post_parts"], ui["visibility_mark"]

        def restore():
            ui["post_parts"], ui["visibility_mark"] = was
        self.addCleanup(restore)

        def card(vis="public"):
            st = status("094", BOB, minute=2, vis=vis)
            return Card(self.win.ctx, "b", adapter.post(st), unread=True, short_id="abc",
                        via="@mira@example.test")

        def head(c):
            return [w.get_label() for w in _walk(c.head) if isinstance(w, Gtk.Label)]
        c = card()
        self.assertIsNotNone(c.dot)
        self.assertTrue(any("abc" in t for t in head(c)))
        self.assertTrue(any("@mira@example.test" in t for t in head(c)))
        self.assertTrue(any("@" + BOB["acct"] in t for t in head(c)))
        ui["post_parts"] = []
        c = card()
        text = " ".join(head(c))
        self.assertIsNone(c.dot)
        self.assertIsNone(getattr(c, "face", None))
        self.assertNotIn("abc", text)
        self.assertNotIn("mira@example.test", text)
        self.assertNotIn("@" + BOB["acct"], text)
        ui["post_parts"] = list(config.POST_PARTS)

        def sees(c, vis):  # the mark of who sees it: its word in a tip of the head
            word = actions.vis_word(vis)
            return any(word in getattr(w, "_ft_tip", "") for w in _walk(c.head))
        self.assertTrue(sees(card("public"), "public"))
        ui["visibility_mark"] = "private"
        self.assertFalse(sees(card("public"), "public"))
        self.assertTrue(sees(card("private"), "private"))
        ui["visibility_mark"] = "off"
        self.assertFalse(sees(card("private"), "private"))

    def test_the_command_line_hidden_comes_on_ctrl_l(self):
        """ui.command_line = false (the default, 12.11): the line is there, hidden; Ctrl+L
        shows it — as Qt (GTK had none at all, so Ctrl+L did nothing)."""
        from fedtail.frontends.gtk.window import MainWindow
        self.core.cfg["ui"]["command_line"] = False
        self.addCleanup(self.core.cfg["ui"].__setitem__, "command_line", True)
        win = MainWindow(None, self.core, self.view, self.bridge, self.theme)
        self.addCleanup(win.destroy)
        self.assertIsNotNone(win.cmdline)
        self.assertFalse(win.cmdline.get_visible())
        win.open_cmdline()  # Ctrl+L
        self.assertTrue(win.cmdline.get_visible())

    def test_command_line(self):
        bar = self.win.cmdline
        self.assertIsNotNone(bar)
        alias = self.view.short_ids([self.view.by_id("011")])["011"]
        bar.entry.set_text(f"#{alias} согласен")
        self.assertIn(alias, bar.hint.get_text())  # says what Enter will do
        before = len(self.world.posted)
        bar.run()
        self.assertTrue(pump(lambda: len(self.world.posted) > before, 5))
        self.assertEqual(self.world.posted[-1][2], "011")
        self.assertTrue(pump(lambda: bar.entry.get_text() == "", 2))
        self.win.cfg["ui"]["code_click"] = "line"  # (the default opens the thread)
        self.addCleanup(self.win.cfg["ui"].__setitem__, "code_click", "thread")
        self.win.on_link(f"fedtail:alias/{alias}")
        self.assertEqual(bar.entry.get_text(), f"#{alias} ")

    def test_a_tag_clicked_gives_its_menu(self):
        """As Qt (08.11): a click on a #tag (feed.tag_click = "menu") — the tag's menu by
        the pointer in the post's text; by the author, everywhere… as it stands now."""
        import time
        import weakref

        from fedtail.frontends.gtk import textblock
        lane = self._lane("home")
        card = next(c for c in lane.rows.values() if c.post.id == "011")
        block = card.body_block
        textblock._last_click = (weakref.ref(block), 4, 4, time.monotonic())
        self.win.on_link("fedtail:tag/cats%20by%3AB")
        pop = getattr(block, "_tag_pop", None)
        self.assertIsNotNone(pop)
        labels = [w.get_label() for w in _walk(pop) if isinstance(w, Gtk.Button)]
        self.assertEqual(labels[:2], [i18n._("tag_by_author", tag="cats"),
                                      i18n._("tag_everywhere_n", tag="cats")])
        self.assertIn(i18n._("tag_mute_n", tag="cats"), labels)
        pop.popdown()
        # closed, it is let go: right clicks don't pile popovers up on the block
        self.assertTrue(pump(lambda: pop.get_parent() is None, 2))

    def test_select_text_and_quote_it_in_a_reply(self):
        """As Qt: text selected in a post — right click: Quote in reply, Copy; the
        quote goes into the reply already open, where its cursor is."""
        lane = self._lane("home")
        card = next(c for c in lane.rows.values() if c.post.id == "011")
        block = card.body_block
        n = len("привет".encode())
        block.select(0, n)
        self.assertEqual(block.selected(), "привет")
        pop = card._selection_menu(block.selected(), 0, 0)
        labels = [w.get_label() for w in _walk(pop) if isinstance(w, Gtk.Button)]
        self.assertEqual(labels, [i18n._("quote_in_reply"), i18n._("copy")])
        quote = next(w for w in _walk(pop) if isinstance(w, Gtk.Button)
                     and w.get_label() == i18n._("quote_in_reply"))
        quote.emit("clicked")
        dlg = self.win.composer
        self.assertIsNotNone(dlg)
        self.assertIn("> привет", dlg._text())
        block.select(n + 1, n + 1 + len("жирно".encode()))
        again = self.win.quote_reply(card.entry, block.selected())
        self.assertIs(again, dlg)  # the same reply, the second quote in it
        self.assertIn("> жирно", dlg._text())
        dlg.close()

    def test_server_emoji_drawn_as_pictures(self):
        """:blob: in a post and in its author's name: a place for the picture, the picture
        drawn when it comes (Pango has no picture in a line: TextBlock's shapes); copied,
        it says :blob:; feed.custom_emoji off — the code stays text. As Qt's, the page's."""
        from fedtail.frontends.gtk.card import Card
        from fedtail.frontends.gtk.gi_setup import Gdk, GLib, Gtk
        from fedtail.frontends.gtk.textblock import TextBlock
        from fedtail.protocols.mastodon import adapter
        blob = [{"shortcode": "blob", "url": "https://x.example/blob.png",
                 "static_url": "https://x.example/blob.png"}]
        st = status("095", dict(BOB, display_name="Bob :blob:", emojis=blob), minute=3,
                    text="hello :blob: world")
        st["emojis"] = blob
        asked = []
        tex = Gdk.MemoryTexture.new(2, 2, Gdk.MemoryFormat.R8G8B8A8,
                                    GLib.Bytes.new(bytes(16)), 8)
        real_get = self.win.ctx.images.get

        def get(url, cb, *a, **k):
            asked.append(url)
            cb(tex)
        self.win.ctx.images.get = get
        try:
            card = Card(self.win.ctx, "e", adapter.post(st))
        finally:
            self.win.ctx.images.get = real_get
        blocks = [w for w in _walk(card) if isinstance(w, TextBlock)]
        body = next(b for b in blocks if "hello" in b.text())
        self.assertEqual(body.text(), "hello :blob: world")  # what is copied: the code
        self.assertEqual(len(body.pictures), 1)
        self.assertIs(body.pictures[0][3], tex)  # the picture came: drawn in its place
        self.assertTrue(any(b.one_line and b.pictures for b in blocks), "the name's emoji")
        self.assertIn("https://x.example/blob.png", asked)
        body.select(0, len(b"hello ") + 3)
        self.assertEqual(body.selected(), "hello :blob:")
        cfg = self.win.ctx.cfg["feed"]
        cfg["custom_emoji"] = False
        try:
            card = Card(self.win.ctx, "e2", adapter.post(st))
            plain = [w for w in _walk(card) if isinstance(w, TextBlock) and "hello" in w.text()]
            self.assertEqual(plain[0].pictures, [])
            self.assertIn(":blob:", plain[0].text())
        finally:
            cfg["custom_emoji"] = True
        # feed.emoji off: not one, in the text nor in the name (the name kept them, 23.11)
        cfg["emoji"] = False
        try:
            card = Card(self.win.ctx, "e3", adapter.post(st))
            shown = " ".join([w.text() for w in _walk(card) if isinstance(w, TextBlock)] +
                             [w.get_text() for w in _walk(card) if isinstance(w, Gtk.Label)])
            self.assertIn("hello", shown)
            self.assertIn("Bob", shown)
            self.assertNotIn(":blob:", shown)
        finally:
            cfg["emoji"] = True

    def test_quotes(self):
        """As Qt's: the quoted post framed inside; one that quotes too — a line inside the
        frame, a link to its thread (no card in a card); a pending one says so; off — as
        the server sent it."""
        from fedtail.frontends.gtk.card import Card
        from fedtail.protocols.mastodon import adapter
        inner = status("093", NEWS, minute=1, text="исходная новость")
        st = status("094", BOB, minute=2, text="смотрите")
        st["content"] += '<p class="quote-inline">RE: <a href="x">x</a></p>'
        st["quote"] = {"state": "accepted", "quoted_status": inner}

        from fedtail.frontends.gtk.textblock import TextBlock

        def texts(card):  # the labels' markup (their links too) and the bodies' text
            return " ".join(w.get_label() if isinstance(w, Gtk.Label) else w.layout.get_text()
                            for w in _walk(card) if isinstance(w, (Gtk.Label, TextBlock)))
        card = Card(self.win.ctx, "q", adapter.post(st))
        self.assertIn("исходная новость", texts(card))
        self.assertNotIn("RE:", texts(card))
        self.assertNotIn("цитирует пост", texts(card))
        inner["quote"] = {"state": "accepted", "quoted_status_id": "090"}  # Mastodon's shape
        card = Card(self.win.ctx, "q", adapter.post(st))
        self.assertIn("цитирует пост", texts(card))
        self.assertIn("fedtail:thread/090", texts(card))
        st["quote"] = {"state": "pending", "quoted_status_id": "093"}
        card = Card(self.win.ctx, "q", adapter.post(st))
        self.assertIn("одобрения", texts(card))
        self.assertNotIn("цитирует пост", texts(card))
        cfg = self.win.ctx.cfg["feed"]
        cfg["quotes"] = "off"
        try:
            st["quote"] = {"state": "accepted", "quoted_status": inner}
            card = Card(self.win.ctx, "q", adapter.post(st))
            self.assertIn("RE:", texts(card))
            self.assertNotIn("исходная новость", texts(card))
            self.assertNotIn("цитирует пост", texts(card))
        finally:
            cfg["quotes"] = "card"

    def test_which_account_of_mine_got_it(self):
        """All accounts in one window: "→ @account" on the card, in its own colour."""
        from fedtail.frontends.common.lane import account_color
        from fedtail.frontends.gtk.card import Card
        card = Card(self.win.ctx, "x", self.view.by_id("011"), via="@w")
        labels = [w.get_text() for w in _walk(card) if isinstance(w, Gtk.Label)]
        self.assertTrue(any("→ @w" in t for t in labels), labels)
        self.assertRegex(account_color("@w"), r"^#[0-9a-f]{6}$")
        self.assertEqual(account_color("@w"), account_color("@W"))

    def test_the_card_under_the_mouse_is_lit(self):
        """As Qt's: every card lit under the mouse (.ft-lit, ui.additional_highlight); its
        tools (ui.hover_tools) at the top right, seen only then — someone's: open, copy…;
        my own one's ✎ ✕ too — and out of the ⋯ menu (08.11); [] — none, the menu whole."""
        from fedtail.frontends.gtk.card import Card
        mine = Card(self.win.ctx, "m", self.view.by_id("010"))
        theirs = Card(self.win.ctx, "t", self.view.by_id("011"))
        self.assertTrue(mine.has_css_class("ft-lit") and theirs.has_css_class("ft-lit"))
        self.assertFalse(mine.own_tools.get_visible())
        theirs._show_tools(True)
        tools = [b.tool for b in _walk(theirs.own_tools) if isinstance(b, Gtk.Button)]
        self.assertEqual(tools[:2], ["open", "copy_link"])
        self.assertNotIn("delete", tools)
        mine._show_tools(True)
        self.assertTrue(mine.own_tools.get_visible())
        self.assertIn("delete", [b.tool for b in _walk(mine.own_tools)
                                 if isinstance(b, Gtk.Button)])
        mine._show_tools(False)
        self.assertFalse(mine.own_tools.get_visible())
        theirs._fill_menu(theirs.more)
        words = [w.get_label() for w in _walk(theirs.more.get_popover())
                 if isinstance(w, Gtk.Button)]
        self.assertNotIn(i18n._("open_browser"), words)
        cfg = self.win.ctx.cfg["ui"]
        cfg["additional_highlight"], was = False, cfg["hover_tools"]
        cfg["hover_tools"] = []
        try:
            off = Card(self.win.ctx, "o", self.view.by_id("010"))
        finally:
            cfg["additional_highlight"], cfg["hover_tools"] = True, was
        self.assertFalse(off.has_css_class("ft-lit"))
        self.assertIsNone(off.own_tools)
        off._fill_menu(off.more)
        words = [w.get_label() for w in _walk(off.more.get_popover())
                 if isinstance(w, Gtk.Button)]
        self.assertIn(i18n._("open_browser"), words)  # no tools: the menu whole

    def test_the_tools_alike_in_every_theme(self):
        """As Qt (08.11): in every built-in theme the tools over a post seen at its top
        right, over neither the #abc, nor the name, nor the face."""
        from pathlib import Path
        names = sorted(f.stem for f in (Path(__file__).resolve().parent.parent /
                                        "fedtail" / "data" / "themes").glob("*.toml"))
        self.win.set_default_size(1100, 800)
        # the software's word (ui.origin_mark) widens the head, and the tools stand left
        # of the #abc: the lane here is narrow, so the geometry is checked without it
        self.win.ctx.cfg["ui"]["origin_mark"] = False
        for name in names:
            self.win.try_theme(name)
            pump(timeout=0.3)
            lane = self._lane("home")
            card = next(c for c in lane.rows.values() if c.post.id == "011")
            card._show_tools(True)
            pump(timeout=0.2)
            tools = card.own_tools
            self.assertTrue(tools.get_visible(), name)
            ok, box = tools.compute_bounds(card)
            self.assertTrue(ok, name)
            width = card.get_width()
            self.assertLessEqual(box.get_x() + box.get_width(), width + 1, name)
            # who wrote it — the face, the name, the @address as far as its text goes
            for w in [card.face, *card.who]:
                if w is None or not w.get_mapped():
                    continue
                ok, at = w.compute_bounds(card)
                text = w.get_layout().get_pixel_size()[0] if isinstance(w, Gtk.Label) \
                    else at.get_width()
                self.assertLess(at.get_x() + min(text, at.get_width()), box.get_x(),
                                f"{name}: the tools over who wrote it")
            sid = getattr(card, "sid_label", None)
            if sid is not None and sid.get_mapped():
                ok, code = sid.compute_bounds(card)
                self.assertFalse(ok and box.intersection(code)[0], f"{name}: over #abc")
            card._show_tools(False)
        self.win.try_theme("system")

    def test_fields_framed_plainly_in_every_theme(self):
        """As Qt (29.11): a field to type in — an entry, a spin button, a drop-down —
        in the theme's field colour, framed in its field_border (3:1 apart from what it
        stands on: test_palette), field_focus while typed in, field_off switched off;
        two pixels of frame at a fractional scale."""
        from fedtail.frontends import palette, themefile
        from fedtail.frontends.gtk import theme as gtheme
        for name in sorted(themefile.available()):
            data, _w = themefile.load(name)
            t = gtheme.Theme(data, gtheme.desktop())
            c = {k: v.css() for k, v in t.c.items()}
            css = t.css()
            self.assertIn(f"entry, spinbutton, dropdown > button {{ background: {c['field']};",
                          css, name)
            self.assertIn(f"border: 1px solid {c['field_border']}; }}", css, name)
            self.assertIn(f"border-color: {c['field_focus']}; }}", css, name)
            self.assertIn(f"background: {c['field_off']}; color: {c['muted']};", css, name)
            t.frame_px = 2
            self.assertIn(f"border: 2px solid {c['field_border']}; }}", t.css(), name)
            # 29.11: a button, a chosen tab — the theme's, not the desktop's (a dark
            # Adwaita drew Point's chosen "Filters" tab white on white)
            self.assertIn(f"button {{ background: {c['button']}; color: {c['text']};", css)
            self.assertIn(f"button:checked {{ background: {c['accent']}; "
                          f"color: {c['on_accent']};", css, name)
            self.assertGreater(palette.contrast(t.c["on_accent"], t.c["accent"]), 2.4, name)
            self.assertGreater(palette.contrast(t.c["text"], t.c["button"]), 4.5, name)

    def test_the_tools_in_a_theme_tried(self):
        """As Qt (08.11): a theme tried from the menu — chat (psi), compact (juick) — the
        lanes drawn anew, each card with its tools over the corner, the menu without them."""
        for name in ("psi", "juick"):
            self.win.try_theme(name)
            pump(timeout=0.3)
            lane = self._lane("home")
            card = next(c for c in lane.rows.values() if c.post.id == "011")
            self.assertIsNotNone(card.own_tools, name)
            card._show_tools(True)
            tools = [b.tool for b in _walk(card.own_tools) if isinstance(b, Gtk.Button)]
            self.assertEqual(tools[:2], ["open", "copy_link"], name)
            self.assertTrue(card.own_tools.get_visible(), name)
            card._fill_menu(card.more)
            words = [w.get_label() for w in _walk(card.more.get_popover())
                     if isinstance(w, Gtk.Button)]
            self.assertNotIn(i18n._("open_browser"), words, name)
        self.win.try_theme("system")

    def test_messenger_themes_head_the_card_as_a_chat(self):
        """shape.card_header = "chat" (qip, mra, icq): "Name (time)" in one line, as Qt's —
        not the name, the @address and the time apart (the night of 23.10)."""

        from fedtail.frontends.gtk.card import Card
        theme = self.win.ctx.theme
        was = theme.shape, theme.words
        try:
            theme.shape = dict(was[0], card_header="chat")
            theme.words = dict(was[1], chat="{name} ({when})")
            card = Card(self.win.ctx, "x", self.view.by_id("011"))
        finally:
            theme.shape, theme.words = was
        labels = [w.get_text() for w in _walk(card) if isinstance(w, Gtk.Label)]
        post = self.view.by_id("011")
        self.assertTrue(any(t.startswith(post.author.name or post.author.handle) and "(" in t
                            for t in labels), labels)
        self.assertFalse(any(t == "@" + post.author.handle for t in labels), labels)

    def test_a_pictures_menu_saves_it(self):
        from fedtail.model import Media
        card = next(iter(self._lane("home").rows.values()))
        m = Media(card.post.ref, "image", url="https://e.test/a.png")
        asked = []
        self.win.images.save = lambda url, where: (asked.append(url), _done("/x/a.png"))[1]
        pop = card._media_menu(card, m)
        buttons = [w for w in _walk(pop) if isinstance(w, Gtk.Button)]
        self.assertEqual([b.get_label() for b in buttons][:3],
                         [i18n._("save_image"), i18n._("open_browser"), i18n._("copy_link")])
        # then the image searches (media.image_search, core/lookup.py), past a line
        self.assertEqual(buttons[3].get_label(), i18n._("image_search_in", name="Google Lens"))
        self.assertTrue([w for w in _walk(pop) if isinstance(w, Gtk.Separator)])
        opened = []
        card.ctx.open_url = opened.append
        buttons[3].emit("clicked")
        self.assertTrue(opened[0].startswith("https://lens.google.com/uploadbyurl?url=https%3A"))
        pop = card._media_menu(card, m)
        buttons = [w for w in _walk(pop) if isinstance(w, Gtk.Button)]
        buttons[0].emit("clicked")
        self.assertTrue(pump(lambda: asked, 2))
        self.assertEqual(asked, ["https://e.test/a.png"])

    def test_every_widget_measures_sanely(self):
        """No widget of a card says its least height is more than its natural one at
        the width it has (GTK 4.18 warned so of the Card, 7 500 lines a bench)."""
        from fedtail.frontends.gtk.card import Card
        from fedtail.frontends.gtk.measure import report
        lane = self._lane("home")
        pump(lambda: lane.positioned and not lane._pending(), 5)
        bad = report([c for c in lane.rows.values() if c.get_mapped()], stop=Card)
        self.assertEqual(bad, [], f"GTK {Gtk.get_major_version()}."
                                  f"{Gtk.get_minor_version()}.{Gtk.get_micro_version()}")
        from fedtail.frontends.gtk.measure import boxes_418
        for size in ((1000, 700), (640, 480)):  # the whole window, wide and narrow
            self.win.set_default_size(*size)
            pump(timeout=0.4)
            self.assertEqual(boxes_418(self.win), [], f"at {size}")
        # and the tabs: a profile, a thread
        self.win.open_account("B")
        pump(lambda: "B" in self.win.accounts, 3)
        pump(timeout=0.6)
        self.assertEqual(boxes_418(self.win), [], "a profile")
        self.win.open_thread("013")
        pump(timeout=0.6)
        self.assertEqual(boxes_418(self.win), [], "a thread")
        self.win.open_search("bob")
        pump(timeout=0.6)
        self.assertEqual(boxes_418(self.win), [], "the search: people")

    def test_my_answer_shows_in_the_open_thread(self):
        """As Qt: the thread open takes my answer in at once (the core's "arrived")."""
        self.win.open_thread("013")
        self.assertTrue(pump(lambda: getattr(self.win.threads.get("013"), "posts", None), 5))
        before = {p.id for p in self.win.threads["013"].posts}
        mine = self.core.post("me too", "private", reply_to="013").result(timeout=5)
        self.assertTrue(pump(lambda: mine["id"] in {
            p.id for p in getattr(self.win.threads.get("013"), "posts", None) or ()}, 5),
            f"the thread still shows {before}")

    def test_a_profile_pages_back_then_from_their_server(self):
        """As Qt: the posts page by page; my server out of older ones — "▼ older —
        from their server" for someone from elsewhere."""
        self.win.open_account("B")
        self.assertTrue(pump(lambda: getattr(self.win.accounts.get("B"), "posts_part",
                                             None) is not None, 5))
        part = self.win.accounts["B"].posts_part
        self.assertTrue(pump(lambda: part.cards, 5))
        self.assertTrue(all(real(c.entry).author.id == "B" or c.entry is not None
                            for c in part.cards))
        for _i in range(5):  # to the end of what my server has
            if part.older_origin:
                break
            pump(lambda: part.more_btn.get_sensitive(), 3)
            part.more_btn.emit("clicked")
            pump(timeout=0.3)
        self.assertTrue(part.older_origin)
        self.assertEqual(part.more_btn.get_label(),
                         i18n._("older_from_origin", host=part.host))

    def test_their_name_on_their_profile_is_no_link(self):
        """As Qt (08.11): their own name on their own profile — plain, not a link back."""
        from fedtail.frontends.gtk.card import Card
        there = Card(self.win.ctx, "p", self.view.by_id("011"), profile_of="B")
        elsewhere = Card(self.win.ctx, "h", self.view.by_id("011"))
        marks = lambda c: " ".join(w.get_label() or "" for w in _walk(c)  # noqa: E731
                                   if isinstance(w, Gtk.Label))
        self.assertNotIn("fedtail:account/B", marks(there))
        self.assertIn("fedtail:account/B", marks(elsewhere))

    def test_profile_pages_by_the_servers_cursor(self):
        """As Qt: the next page after the last post my server gave, not after the last by
        time — a post fetched from their server is old by date, new by id (08.11)."""
        import dataclasses
        import types
        from concurrent.futures import Future
        self.win.open_account("B")
        self.assertTrue(pump(lambda: getattr(self.win.accounts.get("B"), "posts_part",
                                             None) is not None, 5))
        part = self.win.accounts["B"].posts_part
        self.assertTrue(pump(lambda: part.first_page, 5))
        last, old = part.first_page[-1].id, part.first_page[-1]
        far = dataclasses.replace(old, ref=dataclasses.replace(old.ref, id="zzz"), sort="0")
        part.items = sorted(part.items + [far], key=lambda e: e.sort, reverse=True)
        asked = []

        def account_posts(_acc, max_id, show="all"):
            asked.append(max_id)
            fut = Future()
            fut.set_result([])
            return fut
        part.view = types.SimpleNamespace(account_posts=account_posts,
                                          next_page=part.view.next_page)
        part.more()
        self.assertEqual(asked, [last])

    def test_choose_answers_only_on_ok(self):
        from fedtail.frontends.gtk.dialogs import choose
        got = []
        w = choose(self.win, "t", "q", [("a", "A"), ("b", "B")], lambda *a: got.append(a))
        self.assertIsNone(w.tick)
        w.radios[1][1].set_active(True)
        w.ok.emit("clicked")
        self.assertEqual(got, [("b", False)])
        w = choose(self.win, "t", "q", [("a", "A")], lambda *a: got.append(a), check="x")
        w.close()  # closed: no answer
        self.assertEqual(len(got), 1)

    def test_profile_posts_replies_media(self):
        """Above someone's posts, as in Qt: posts (no replies to others), all, media."""
        self.world.add(status("014", BOB, "gone", "X", minute=14, text="чужой разговор"))
        pic = self.world.statuses["013"]
        pic["media_attachments"] = [{"id": "m", "type": "image", "url": "https://e.test/a.png"}]
        self.win.open_account("B")
        self.assertTrue(pump(lambda: getattr(self.win.accounts.get("B"), "posts_part",
                                             None) is not None, 5))
        part = self.win.accounts["B"].posts_part
        self.assertEqual(part.show, "posts")
        ids = lambda: sorted(real(c.entry).id for c in part.cards)  # noqa: E731
        self.assertTrue(pump(lambda: ids() == ["011"], 5), ids())
        part.show_buttons["all"].set_active(True)
        self.assertTrue(pump(lambda: ids() == ["011", "013", "014"], 5), ids())
        part.show_buttons["media"].set_active(True)
        self.assertTrue(pump(lambda: ids() == ["013"], 5), ids())
        self.assertFalse(part.show_buttons["all"].get_active())

    def test_spelling_in_the_editor(self):
        """As in Qt: the error wave under a misspelled word, the fix and "Add to
        dictionary" in the text's menu (core/spell.py, with a made-up dictionary)."""
        from unittest import mock

        from fedtail.core import spell

        from .test_spell import FakeBackend
        spell._checkers.clear()
        with mock.patch.object(spell, "_backend", FakeBackend()):
            c = self.win.compose_panel()
            c._set_language("en")
            sp = c.spell
            sp.repick()
            self.assertIsNotNone(sp.checker)
            c.buffer.set_text("Helo wrold")
            self.assertTrue(pump(lambda: sp.marked() == [(0, 4), (5, 10)], 3))
            menu = sp.menu_for(7)
            self.assertEqual(menu.get_n_items(), 2)  # the fixes, then "Add"
            fixes = menu.get_item_link(0, "section")
            self.assertEqual(fixes.get_item_attribute_value(0, "label", None).get_string(), "world")
            sp.replace("world")
            self.assertEqual(sp.text(), "Helo world")
            self.assertTrue(pump(lambda: sp.marked() == [(0, 4)], 3))
            menu = sp.menu_for(2)
            fixes = menu.get_item_link(0, "section")
            self.assertEqual(fixes.get_item_attribute_value(0, "label", None).get_string(),
                             i18n._("spell_none"))
            sp.add("Helo")
            self.assertEqual(sp.marked(), [])
            self.assertIsNone(sp.menu_for(2))  # a good word: the menu as it was
            c.close()
            self.assertEqual(sp._timer, 0)
        spell._checkers.clear()

    def test_another_servers_lane(self):
        """≡ → Another server's lane…: as in Qt — a tab of its posts, fetched into
        mine; more by the server's own cursor; a closed one says so."""
        far = [dict(status(f"8{i:02d}", BOB, minute=i, vis="public", text=f"far {i}"),
                    uri=f"https://far.example/s/{i}", id=f"f{i}") for i in range(20)]
        for s in far:  # what my server gets when it looks them up
            self.world.remote[s["uri"]] = dict(s, id="L" + s["id"])
        asked = []

        def origin(url):
            asked.append(url)
            if "closed.example" in url:
                return None  # 401 to strangers
            return far if "max_id" not in url else []
        self.core._origin_get = origin
        page = self.win.open_remote_lane("far.example")
        self.assertTrue(pump(lambda: page.remote_more.get_parent() is not None, 5))
        self.assertIs(self.win.open_remote_lane("far.example"), page)  # one tab a server
        page.remote_more.emit("clicked")
        self.assertTrue(pump(lambda: any("max_id=f19" in u for u in asked), 5))
        self.assertTrue(pump(lambda: page.remote_more.get_parent() is None, 5))  # no more
        closed = self.win.open_remote_lane("closed.example")
        self.assertTrue(pump(lambda: closed.remote_info.get_text()
                             == i18n._("remote_public_closed", host="closed.example"), 5))

    def test_rest_of_the_api(self):
        """0.20, as in Qt: a filter edited, a cover for a video, an edited post's
        descriptions, a report by the server's rules, the profile's newer switches and
        tag suggestions, the posts sharing a link, the server's terms, blocks and
        translator."""
        from fedtail.frontends.common import server, timed
        from fedtail.frontends.gtk import postinfo

        # a filter edited: the window's answer, then saved
        made = self.core.add_filter("шум", ["крипта", "nft"]).result()
        pw = self.win.open_place("silence", tab="filters")  # the common place, as in Qt
        self.assertTrue(pump(lambda: pw.page is not None and pw.page.rows, 5))
        pw.press(_place_btn(pw, made["id"], "filter_edit"))  # its own form
        self.assertTrue(pump(lambda: pw.page.name == "filter", 5))
        self.assertEqual(pw.fields["words"][1].get_text(), "крипта, nft")
        pw.fields["words"][1].set_text("nft, web3")
        drop, values = pw.fields["action"][1]
        drop.set_selected(values.index("hide"))
        pw.press(pw.page.submit)
        self.assertTrue(pump(lambda: self.world.filters[made["id"]]["filter_action"] == "hide",
                             5))
        self.assertEqual(sorted(k["keyword"] for k in self.world.filters[made["id"]]["keywords"]),
                         ["nft", "web3"])
        self.assertEqual(timed.filter_changes("", "a, b", "warn", [], timed.KEEP),
                         {"title": None, "words": ["a", "b"], "action": "warn",
                          "contexts": ["home"], "expires_in": None})
        pw.window.close()

        # a video gets a cover; it goes with it to the server (the 4th part)
        c = self.win.compose_panel()
        c.add_paths(["/tmp/clip.mp4"])
        c.pick_cover("/tmp/clip.mp4", "/tmp/cover.jpg")
        self.assertEqual(c._media_list(), [["/tmp/clip.mp4", "", None, "/tmp/cover.jpg"]])
        c.covers.clear()
        c.media.clear()

        # my post edited: its picture's description changed, the picture stays
        mine = self.world.add(status("121", ME, text="с картинкой"), home=True)
        mine["media_attachments"] = [{"id": "m7", "type": "image", "description": "старое",
                                      "url": "https://example.test/m7.png"}]
        self.core.store.put_statuses([mine])
        ed = self.win.compose_panel(edit=self.view.by_id("121"))
        self.assertTrue(pump(lambda: ed._text() == "с картинкой", 5))
        self.assertEqual(len(ed.remote), 1)
        self.assertEqual(ed.media_changes(), {})
        ed.remote[0][1].set_text("новое")
        self.assertEqual(ed.media_changes(), {"m7": ("новое", None)})
        ed.send()
        self.assertTrue(pump(lambda: self.world.statuses["121"]["media_attachments"][0]
                             .get("description") == "новое", 5))

        # a report by the server's rules: they come when "breaks the rules" is picked
        rep = postinfo.report(self.win, self.view.by_id("011"))
        rep.kind.set_selected(2)  # violation
        self.assertTrue(pump(lambda: rep.rule_ticks, 5))
        rep.send(None)  # no rule ticked: not sent
        self.assertEqual(self.world.reports, [])
        rep.rule_ticks[0][1].set_active(True)
        rep.send(None)
        self.assertTrue(pump(lambda: self.world.reports, 5))
        self.assertEqual(self.world.reports[-1][4:], ("violation", ["1"]))

        # the profile's newer switches, sent only when changed; tags to put forward
        prof = self.win.edit_profile()
        self.assertTrue(pump(lambda: prof.loaded is not None and prof.suggest_buttons, 5))
        self.assertEqual(prof.changes(), {})
        prof.hide_collections.set_active(True)
        prof.attribution.set_text("blog.example, news.example")
        self.assertEqual(prof.changes(), {"hide_collections": True,
                                          "attribution_domains": ["blog.example",
                                                                  "news.example"]})
        prof.suggest_buttons[0].emit("clicked")
        self.assertTrue(pump(lambda: "fedi" in self.world.my_tags, 5))
        prof.save()
        self.assertTrue(pump(lambda: self.world.profile_updates, 5))
        self.assertTrue(self.world.profile_updates[-1]["hide_collections"])

        # who else shared a link: a tab of their posts; none — said so
        self.world.statuses["011"]["card"] = {"url": "https://news.example/a"}
        page = self.win.open_link_posts("https://news.example/a")
        self.assertTrue(pump(lambda: page.link_more.get_parent() is not None, 5))
        empty = self.win.open_link_posts("https://nothing.example/")
        self.assertTrue(pump(lambda: empty.link_info.get_text() == i18n._("link_posts_none"),
                             5))

        # the server about itself: terms, whom it cut off, its translator
        info = self.view.server_info().result()
        page = server.server_more_html(info, lambda h: h)
        for words in (i18n._("server_terms"), "bad.example", i18n._("server_block_suspend"),
                      i18n._("server_translates", langs="en → ru, de; ru → en")):
            self.assertIn(words, page)

    def test_timed_filters_hidden_posts_and_list_replies(self):
        from fedtail.frontends.gtk import lists
        from fedtail.protocols.mastodon import adapter
        pw = self.win.open_place("silence", tab="filters")  # the common place, as in Qt
        self.assertTrue(pump(lambda: "words" in pw.fields, 5))
        pw.fields["words"][1].set_text("спойлер")
        drop, values = pw.fields["expires"][1]
        drop.set_selected(values.index("86400"))  # a day
        pw.press(pw.page.submit)
        self.assertTrue(pump(lambda: self.world.filters, 5))
        made = next(iter(self.world.filters.values()))
        self.assertEqual(made["expires_in"], 86400)
        when = adapter.word_filter(made).expires.astimezone().strftime("%d.%m.%Y %H:%M")

        def rows():
            return [r.title + " " + r.line for r in (pw.page.rows if pw.page else ())]
        self.assertTrue(pump(lambda: any(i18n._("filter_until", until=when) in t
                                         for t in rows()), 5), rows())
        # hide this post: in the ⋯ menu (common/actions.py), asked once
        from fedtail.frontends.common import actions
        card = self._lane("home").rows["011"]
        self.assertIn("fedtail:hidepost/011",
                      [i.url for i in actions.menu(card.entry, card._actx())])
        self.win.confirm = lambda title, text, then, yes="": then()
        self.win.on_link("fedtail:hidepost/011")
        self.assertTrue(pump(lambda: "011" in self.core.hidden_posts, 5))
        pw.load()
        self.assertTrue(pump(lambda: any(i18n._("posts_n", n=1) in t for t in rows()), 5),
                        rows())
        pw.window.close()
        # whose replies a list shows: three radio buttons in the list's menu
        made = []
        self.win.call(self.view.create_list("Друзья"), made.append)
        self.assertTrue(pump(lambda: made and f"list:{made[0].id}" in self.win.lane_rows, 5))
        pop = lists.lane_menu(self.win, self.win.lane_rows[f"list:{made[0].id}"])
        radios = [b for b in _walk(pop) if isinstance(b, Gtk.CheckButton)
                  and b.get_label() in dict(self._policies()).values()]
        self.assertEqual(len(radios), 3)
        self.assertTrue(radios[0].get_active())  # "list", the server's default
        radios[2].set_active(True)
        self.assertTrue(pump(lambda: self.world.lists[made[0].id]["replies_policy"] == "none",
                             5))
        pop.popdown()

    @staticmethod
    def _policies():
        from fedtail.frontends.common import timed
        return timed.replies_policies()

    def test_a_group_of_tags(self):
        """Several tags typed into the search: their tab, as Qt's; "＋ to lanes" puts it
        in the sidebar, and its right-click menu takes it out."""
        from fedtail.core import taggroups
        from fedtail.frontends.gtk import lists
        spec = taggroups.parse("#linux #georgia")
        page = self.win.open_search("#linux #georgia")
        self.assertIsNotNone(page)
        save = next(w for w in _walk(page) if isinstance(w, Gtk.Button)
                    and w.get_label() == i18n._("tags_save"))
        save.emit("clicked")
        name = taggroups.lane_name(spec)
        self.assertTrue(pump(lambda: name in self.win.lane_rows, 5))
        pop = lists.lane_menu(self.win, self.win.lane_rows[name])
        drop = next(w for w in _walk(pop) if isinstance(w, Gtk.Button)
                    and w.get_label() == i18n._("tags_drop"))
        drop.emit("clicked")
        self.assertTrue(pump(lambda: name not in self.win.lane_rows, 5))

    def test_tag_tab_follows_and_features(self):
        from fedtail.frontends.gtk.people import TagRow
        page = self.win.open_tag("linux")

        def row():
            return next((w for w in _walk(page) if isinstance(w, TagRow)), None)
        self.assertTrue(pump(lambda: row() is not None, 3))
        r = row()
        self.assertEqual(r.follow.get_label(), i18n._("tag_follow"))
        r.follow.emit("clicked")
        self.assertTrue(pump(lambda: "linux" in self.world.followed_tags, 3))
        self.assertTrue(pump(lambda: r.follow.get_label() == i18n._("tag_unfollow"), 3))
        self.assertIsNotNone(r.feature)
        self.assertTrue(pump(lambda: r.feature.get_sensitive(), 3))
        r.feature.emit("clicked")
        self.assertTrue(pump(lambda: "linux" in self.world.my_tags, 3))
        self.assertTrue(pump(lambda: r.feature.get_label() == i18n._("tag_unfeature"), 3))


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkPanelsTest(_GtkBase):
    """What comes over the window: the pictures' viewer, the help; and the pictures in a
    card, the desktop notification, ≡ → Quit."""

    def _post_with_pictures(self, n):
        from fedtail.protocols.mastodon import adapter

        def offline(*_a, **_k):
            raise OSError("no network in the tests")
        self.win.images.http.get = offline
        raw = status("090", BOB, minute=30, text="картинки")
        raw["media_attachments"] = [
            {"id": f"m{i}", "type": "image", "url": f"https://e.test/{i}.png",
             "preview_url": f"https://e.test/{i}s.png", "description": f"картинка {i}",
             "meta": {"original": {"width": 800, "height": 400}}} for i in range(n)]
        return adapter.post(raw, "t")

    def test_pictures_keep_their_shape(self):
        from fedtail.frontends.gtk.card import Card
        one = Card(self.win.ctx, "090", self._post_with_pictures(1))
        grid = one.media_box
        cell = grid.get_child_at(0, 0)
        w, h = cell.w, cell.h  # the box it asks for (fit_box): narrower with the window
        # one alone: as tall as ui.image_height allows within the lane, its shape kept
        self.assertGreater(h, 300)
        self.assertEqual(w, 2 * h)
        V = Gtk.Orientation.VERTICAL
        self.assertEqual(cell.measure(V, w // 2)[1], h // 2)  # half as wide: half as tall
        self.assertLess(cell.measure(Gtk.Orientation.HORIZONTAL, -1)[0], 200)
        four = Card(self.win.ctx, "091", self._post_with_pictures(4))
        self.assertIsNotNone(four.media_box.get_child_at(2, 0))  # three in a row
        self.assertIsNotNone(four.media_box.get_child_at(0, 1))
        self.assertEqual(four.media_box.get_child_at(0, 0).h, 115)

    def test_a_link_card_with_its_picture(self):
        """feed.link_cards = "full": the page's picture over its words, as Qt's — GTK
        drew the words alone (21.11); "text": the words alone."""
        from gi.repository import Gdk, GdkPixbuf

        from fedtail.frontends.gtk import card as cards
        from fedtail.protocols.mastodon import adapter
        pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 40, 20)
        asked = []
        self.win.ctx.images.get = lambda url, cb, **_k: (asked.append(url),
                                                         cb(Gdk.Texture.new_for_pixbuf(pb)))
        raw = status("097", BOB, minute=32, text="ссылка")
        raw["card"] = {"url": "https://e.test/page", "title": "Страница",
                       "image": "https://e.test/page.png", "type": "link"}
        c = cards.Card(self.win.ctx, "097", adapter.post(raw, "t"))
        pics = [w for w in _walk(c) if isinstance(w, Gtk.Picture) and w.get_visible()]
        self.assertEqual(asked.count("https://e.test/page.png"), 1)
        self.assertTrue(pics)
        self.win.ctx.cfg["feed"]["link_cards"] = "text"
        try:
            c = cards.Card(self.win.ctx, "098", adapter.post(dict(raw, id="098"), "t"))
            self.assertEqual(asked.count("https://e.test/page.png"), 1)  # not asked again
        finally:
            self.win.ctx.cfg["feed"]["link_cards"] = "full"

    def test_a_bot_says_so(self):
        """A bot's card: "@news [бот]", as Qt's — GTK said nothing (21.11)."""
        from fedtail.frontends.gtk import card as cards
        from fedtail.protocols.mastodon import adapter
        c = cards.Card(self.win.ctx, "099", adapter.post(status("099", NEWS, minute=33,
                                                                text="новости"), "t"))
        labels = [w.get_label() or "" for w in _walk(c) if isinstance(w, Gtk.Label)]
        self.assertTrue(any(f"[{i18n._('bot')}]" in t for t in labels), labels)

    def test_squares_cut_around_the_focus(self):
        """ui.media_grid = "square": a picture cut around the author's focus point, as
        Qt's — GTK cut around the centre (21.11)."""
        from gi.repository import Gdk, GdkPixbuf

        from fedtail.frontends.gtk.card import _around_focus
        pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 200, 100)
        pb.fill(0xff0000ff)  # red
        pb.new_subpixbuf(100, 0, 100, 100).fill(0x0000ffff)  # the right half blue
        tex = Gdk.Texture.new_for_pixbuf(pb)

        def colour(t):
            data = t.save_to_png_bytes().get_data()
            loader = GdkPixbuf.PixbufLoader.new_with_type("png")
            loader.write(data)
            loader.close()
            px = loader.get_pixbuf().get_pixels()
            return tuple(px[:3])
        right = _around_focus(tex, (1.0, 0.0))
        self.assertEqual((right.get_width(), right.get_height()), (100, 100))
        self.assertEqual(colour(right), (0, 0, 255))
        self.assertEqual(colour(_around_focus(tex, (-1.0, 0.0))), (255, 0, 0))

    def test_a_gif_loops_in_its_card(self):
        """ui.gifv = "play": a gif loops, silent, in its card while it is on screen —
        GTK showed a still frame whatever it said (21.11); "click": the still and a tip."""
        from fedtail.frontends.gtk import card as cards
        from fedtail.frontends.gtk import player
        from fedtail.protocols.mastodon import adapter
        if not player.available():
            self.skipTest("no media backend (GStreamer) here")
        self.win.images.http.get = lambda *_a, **_k: (_ for _ in ()).throw(OSError("off"))
        raw = status("095", BOB, minute=31, text="гифка")
        raw["media_attachments"] = [{"id": "g1", "type": "gifv", "url": "https://e.test/g.mp4",
                                     "preview_url": "https://e.test/g.png",
                                     "meta": {"original": {"width": 400, "height": 300}}}]

        def pictures(c):
            return [w for w in _walk(c.media_box) if isinstance(w, Gtk.Picture)]
        c = cards.Card(self.win.ctx, "095", adapter.post(raw, "t"))
        holder = Gtk.Window(child=c)
        holder.present()
        self.assertTrue(pump(lambda: any(isinstance(p.get_paintable(), Gtk.MediaFile)
                                         for p in pictures(c)), 3))
        holder.close()
        pump(timeout=0.2)
        self.assertEqual(cards._looping, set())  # off screen: stopped
        self.win.ctx.cfg["ui"]["gifv"] = "click"
        try:
            c = cards.Card(self.win.ctx, "096", adapter.post(dict(raw, id="096"), "t"))
            holder = Gtk.Window(child=c)
            holder.present()
            pump(timeout=0.5)
            self.assertFalse(any(isinstance(p.get_paintable(), Gtk.MediaFile)
                                 for p in pictures(c)))
            holder.close()
        finally:
            self.win.ctx.cfg["ui"]["gifv"] = "play"

    def test_the_player_over_the_window(self):
        """A video: the player over the window, its keys as Qt's (no media backend
        here: it is built and driven all the same); without one — the browser."""
        from fedtail.frontends.gtk import player
        from fedtail.model import Media
        ref = self.view.by_id("011").ref
        vids = [Media(ref, "video", url="https://e.test/a.mp4"),
                Media(ref, "gifv", url="https://e.test/b.mp4")]
        opened = []
        self.win.open_url = opened.append
        if not player.available():
            self.assertIsNone(self.win.play_media(vids, 0))
            self.assertEqual(opened, ["https://e.test/a.mp4"])
        p = player.VideoPlayer(self.win, vids, 0)
        self.assertIs(self.win.player, p)
        self.assertTrue(p.next_btn.get_visible())
        self.assertTrue(p.pause_btn.get_visible())  # as Qt's: ⏸ in the bar
        self.assertEqual(p.keys.get_text(), i18n._("player_keys_many"))
        p.toggle_pause()
        self.assertEqual(p.pause_btn.get_label(), "⏸" if p.stream.get_playing() else "▶")
        p.go(1)  # the gifv: a silent loop
        self.assertTrue(p.stream.get_loop())
        self.assertTrue(p.stream.get_muted())
        self.assertFalse(p.pause_btn.get_visible())  # a gif: no pause, no sound
        self.assertEqual(p.keys.get_text(), i18n._("gif_keys_many"))
        p.toggle_mute()
        self.assertFalse(p.stream.get_muted())
        p.open_outside()
        self.assertEqual(opened[-1], "https://e.test/b.mp4")
        from gi.repository import Gdk
        self.assertTrue(p._key(None, Gdk.KEY_Escape, 0, 0))
        self.assertIsNone(self.win.player)

    def test_a_stream_that_doesnt_open_plays_from_disk(self):
        """As Qt's (23.11): the server's stream fails (a slow server) — "fetching it
        whole" said, the copy on disk played once it's there; it didn't come — the
        error said. (No media backend here: the stream's error is given by hand.)"""
        from concurrent.futures import Future
        from unittest import mock

        from fedtail.frontends.gtk import player
        from fedtail.frontends.gtk.gi_setup import GLib
        from fedtail.model import Media
        ref = self.view.by_id("011").ref
        url = "https://e.test/slow.mp4"
        p = player.VideoPlayer(self.win, [Media(ref, "video", url=url)], 0)
        self.addCleanup(lambda: self.win.player is not None and p.close())
        images = self.win.images
        fut = Future()
        with mock.patch.object(images, "video_fetch", return_value=fut) as fetch:
            p._failed(GLib.Error("Could not open file"))
            fetch.assert_called_once_with(url)
        self.assertEqual(p.caption.get_text(), i18n._("video_fetching"))
        path = images._video_path(url)
        path.write_bytes(b"\0" * 16)
        self.addCleanup(path.unlink, missing_ok=True)
        fut.set_result(str(path))
        self.assertTrue(pump(lambda: p.stream.get_file() is not None and
                             p.stream.get_file().get_path() == str(path), 3))
        # from disk now: its own error is said, nothing waited for again
        p._failed(GLib.Error("broken"))
        self.assertEqual(p.caption.get_text(), i18n._("player_failed", err="broken"))

    def test_through_a_proxy_the_video_is_fetched_first(self):
        """ui.video_via = "disk" (and "auto" with a proxy): the player doesn't open the
        server's stream (GStreamer and SOCKS, 01.12) — "fetching it whole" said, played
        from disk once there."""
        from concurrent.futures import Future
        from unittest import mock

        from fedtail.frontends.gtk import player
        from fedtail.model import Media
        ref = self.view.by_id("011").ref
        url = "https://e.test/proxied.mp4"
        images = self.win.images
        self.core.cfg["ui"]["video_via"] = "disk"
        self.addCleanup(self.core.cfg["ui"].update, {"video_via": "auto"})
        fut = Future()
        with mock.patch.object(images, "video_fetch", return_value=fut) as fetch:
            p = player.VideoPlayer(self.win, [Media(ref, "video", url=url)], 0)
            self.addCleanup(lambda: self.win.player is not None and p.close())
            fetch.assert_called_once_with(url)
        self.assertEqual(p.caption.get_text(), i18n._("video_fetching"))
        path = images._video_path(url)
        path.write_bytes(b"\0" * 16)
        self.addCleanup(path.unlink, missing_ok=True)
        fut.set_result(str(path))
        self.assertTrue(pump(lambda: getattr(p, "stream", None) is not None and
                             p.stream.get_file() is not None and
                             p.stream.get_file().get_path() == str(path), 3))

    def test_a_gif_that_comes_late_takes_no_place_out_of_sight(self):
        """Its file waited for (a busy server), its card gone meanwhile: it took one of the
        three places for good, and three such stopped every gif."""
        from concurrent.futures import Future
        from unittest import mock

        from fedtail.frontends.gtk import card as cards
        from fedtail.frontends.gtk import player
        from fedtail.protocols.mastodon import adapter
        if not player.available():
            self.skipTest("no media backend (GStreamer) here")
        images, fut = self.win.images, Future()
        images.http.get = lambda *_a, **_k: (_ for _ in ()).throw(OSError("off"))
        raw = status("097", BOB, minute=31, text="гифка")
        raw["media_attachments"] = [{"id": "g2", "type": "gifv", "url": "https://e.test/h.mp4",
                                     "preview_url": "https://e.test/h.png",
                                     "meta": {"original": {"width": 400, "height": 300}}}]
        with mock.patch.object(images, "video_disk_first", return_value=True), \
                mock.patch.object(images, "video_fetch", return_value=fut) as fetch:
            holder = Gtk.Window(child=cards.Card(self.win.ctx, "097", adapter.post(raw, "t")))
            holder.present()
            self.assertTrue(pump(lambda: fetch.called, 3))
            holder.close()
            pump(timeout=0.2)
            with mock.patch.object(images, "video_local", return_value=__file__):
                fut.set_result(__file__)
                pump(timeout=0.3)
        self.assertEqual(cards._looping, set())

    def test_the_video_before_stops_while_the_next_one_is_waited_for(self):
        from concurrent.futures import Future
        from unittest import mock

        from fedtail.frontends.gtk import player
        from fedtail.model import Media
        ref, images, fut = self.view.by_id("011").ref, self.win.images, Future()
        with mock.patch.object(images, "prefetch_video"), \
                mock.patch.object(images, "video_fetch", return_value=fut):
            p = player.VideoPlayer(self.win, [Media(ref, "video", url=f"https://e.test/n{i}.mp4")
                                              for i in range(2)], 0)
            self.addCleanup(lambda: self.win.player is not None and p.close())
            first = p.stream
            with mock.patch.object(images, "video_disk_first", return_value=True):
                p.i = 1
                p.load()
                self.assertFalse(first.get_playing())
                self.assertIsNone(p.stream)
                p.load()  # gone on and back: one wait, not two
            with mock.patch.object(p, "load") as load:
                fut.set_result(__file__)
                pump(timeout=0.3)
            load.assert_called_once()

    def test_viewer_over_the_window(self):
        from fedtail.frontends.gtk import viewer
        media = list(self._post_with_pictures(3).media)
        v = viewer.show(self.win, media, 1)
        self.assertIs(v.get_parent(), self.win.overlay)
        self.assertIn("2 / 3", v.caption.get_text())
        v.go(1)
        self.assertEqual(v.i, 2)
        v.go(1)
        self.assertEqual(v.i, 0)
        v._set_actual(True)
        self.assertTrue(v.actual)
        # Esc with the keys elsewhere (the card clicked to open it): the viewer goes, the
        # tabs and lanes under it stay
        pages = self.win.tabs.get_current_page()
        from gi.repository import Gdk as _Gdk
        self.assertTrue(self.win._key(None, _Gdk.KEY_Escape, 0, 0))
        self.assertTrue(v.closed)
        self.assertEqual(self.win.tabs.get_current_page(), pages)
        self.assertFalse(self.win.curtain_shown())
        v = viewer.show(self.win, media, 1)
        v.close()
        self.assertIsNone(v.get_parent())
        self.assertIsNone(self.win.viewer)
        self.win.cfg["ui"]["image_viewer"] = "browser"
        opened = []
        self.win.open_url = opened.append
        self.assertIsNone(viewer.show(self.win, media, 0))
        self.assertEqual(opened, ["https://e.test/0.png"])

    def test_help_is_a_panel_in_the_window(self):
        before = set(Gtk.Window.list_toplevels())
        panel = self.win.open_help()
        pump(timeout=0.3)
        self.assertIs(panel.get_parent(), self.win.overlay)
        self.assertEqual(set(Gtk.Window.list_toplevels()), before)  # no window of its own
        self.assertEqual(panel.current, "index")
        self.assertTrue(panel.blocks)
        from fedtail.frontends import helpdocs
        other = next(p.name for p in helpdocs.pages() if p.name != "index")
        panel.show_page(other)
        self.assertEqual(panel.current, other)
        panel.back()
        self.assertEqual(panel.current, "index")
        panel.search.set_text("тема")
        panel._filter("тема")
        self.assertTrue(panel.found.get_visible())
        panel.close()
        self.assertFalse(panel.get_visible())
        self.assertIs(self.win.open_help(), panel)  # the same one, back where it was
        self.assertTrue(panel.get_visible())

    def test_notification_goes_out(self):
        from fedtail.frontends import notifytext
        sent = []

        class App:
            def send_notification(self, _id, n):
                sent.append(n)
        n = self.win.notifier
        n.app, n.backend = App(), "gio"
        n.show(notifytext.Note("t", "b", "home"))
        self.assertEqual(len(sent), 1)

    def _open(self, sid, n=1):
        from fedtail.frontends.gtk.window import _cards
        self.win.open_thread(sid)
        page = self.win.threads[sid]
        self.assertTrue(pump(lambda: len(list(_cards(page))) >= n, 5))
        return page

    def test_a_thread_grows_behind_another_tab(self):
        """An answer came to a thread open behind: the reader stays where they are, the
        pin stays, the answer is in it — and is read when looked at."""
        from fedtail.frontends.gtk.window import _cards
        page = self._open("010", 2)
        page._ft_pinned = True
        self.win.tabs.set_current_page(0)
        pump(timeout=0.2)
        w = self.world
        w.add(status("090", BOB, "010", "ME", minute=30, text="ещё ответ"))
        self.win.on_event("thread_grew", "010")
        self.assertTrue(pump(lambda: len(list(_cards(page))) == 3, 5))
        self.assertIs(self.win.threads["010"], page)
        self.assertTrue(page._ft_pinned)
        self.assertEqual(self.win.tabs.get_current_page(), 0)
        self.assertIn("090", page.unseen)
        self.win.tabs.set_current_page(self.win.tabs.page_num(page))
        self.assertTrue(pump(lambda: not page.unseen, 3))
        page._ft_pinned = False

    def test_a_post_changes_and_goes_in_every_tab(self):
        import dataclasses

        from fedtail.frontends.gtk.window import _cards_within
        self.win.open_account(BOB["id"])
        prof = self.win.accounts[BOB["id"]]

        def card(page):
            return next((c for c in _cards_within(page) if c.entry.id == "011"
                         and c.get_mapped()), None)
        self.assertTrue(pump(lambda: card(prof), 5))
        there = card(prof)
        self.assertFalse(there.entry.mine.liked)
        thread = self._open("011")
        post = dataclasses.replace(there.entry, mine=dataclasses.replace(
            there.entry.mine, liked=True))
        self.win.on_event("status_updated", post)
        self.assertTrue(pump(lambda: card(thread), 3))
        self.assertTrue(there.entry.mine.liked and card(thread).entry.mine.liked)
        self.win.on_event("status_deleted", "011")
        self.assertIsNone(card(thread))
        self.win.tabs.set_current_page(self.win.tabs.page_num(prof))
        pump(timeout=0.3)
        self.assertIsNone(card(prof))

    def test_ctrl_w_closes_any_tab(self):
        self.win.search_for("linux") if hasattr(self.win, "search_for") else \
            self.win.open_tag("linux")
        self.assertTrue(self.win.extra_tabs)
        self.win._close_current_tab()
        self.assertFalse(self.win.extra_tabs)

    def test_connects_again_while_hidden(self):
        """The server didn't answer at the start, the window is in the tray: the next try
        never came."""
        from unittest import mock

        from fedtail.frontends.gtk import window as mod
        self.win.set_visible(False)
        tries = []
        with mock.patch.object(mod.GLib, "timeout_add_seconds",
                               lambda _s, fn: tries.append(fn)), \
                mock.patch.object(self.win, "_connect") as again:
            self.win._connect_failed(OSError("down"))
            tries[-1]()
        again.assert_called_once()
        self.win.present()

    def test_ctrl_q_and_another_account_quit_with_a_tray(self):
        """They hid the window in the tray: two fedtails ran after a change of account."""
        from unittest import mock

        from fedtail.core import profiles
        self.win.tray = mock.Mock()
        self.win.cfg["ui"]["close_to_tray"] = True
        self.win.close()
        self.assertFalse(self.win.quitting or self.win.get_visible())  # ✕: to the tray
        with mock.patch.object(profiles, "launch"), \
                mock.patch.object(self.win, "quit_app") as quit_app:
            self.win.switch_profile("other")
            self.assertTrue(pump(lambda: quit_app.called, 2))

    def test_quit_quits(self):
        # ≡ → Quit: the menu's action (run once the menu has gone), as a click on it does
        self.assertTrue(self.win.activate_action("win.quit", None))
        pump(timeout=0.3)
        self.assertTrue(self.win.quitting)
        self.assertFalse(self.win.get_visible())


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkSplitTest(_GtkBase):
    """ui.layout = "split": the roster window, the lanes in tabs, the input line."""
    UI = {"layout": "split"}

    def test_last_tab_closed_the_window_goes(self):
        """The last tab closed: the messages window hides, the roster stays (as Qt's);
        opening something from the roster brings it back."""
        win = self.win
        win.present()
        pump(lambda: "home" in win.lane_tabs, 5)
        for name in list(win.lane_tabs):
            win.close_lane_tab(name)
        for key in list(getattr(win, "extra_tabs", {})):
            win.close_extra(key)
        for root in list(win.threads):
            win.close_thread(root)
        self.assertTrue(pump(lambda: not win.get_visible(), 3))
        self.assertTrue(win.roster.get_visible())
        win.roster.open("home")
        self.assertTrue(pump(lambda: win.get_visible() and "home" in win.lane_tabs, 3))

    def test_the_line_starts_with_a_drafts_language(self):
        """The window couldn't be made while a draft of the line had a language."""
        from fedtail.frontends.common import compose as crules
        from fedtail.frontends.common import split as rules
        from fedtail.frontends.gtk.split import InputDock
        key = crules.draft_key(self.win.view, None)
        rules.line_keep(self.win.view, None, True, "words", "", "public", "en")
        dock = InputDock(self.win)
        self.assertEqual((dock._text(), dock.language()), ("words", "en"))
        self.win.view.delete_draft(key)

    def test_the_roster_closes_to_the_tray(self):
        from unittest import mock
        self.win.tray = mock.Mock()
        self.win.cfg["ui"]["close_to_tray"] = True
        self.win.roster.close()
        self.assertFalse(self.win.quitting)
        self.assertFalse(self.win.roster.get_visible() or self.win.get_visible())
        self.win.tray = None
        with mock.patch.object(self.win, "quit_app") as quit_app:
            self.win.roster.close()
        quit_app.assert_called_once()

    def test_menus_made_ahead_open_on_one_click(self):
        """≡ in the roster: its popover made ahead (as after start), so one click opens it
        — built on the click, the release after a long build closed it again."""
        btns = list(self.win.menu.buttons)
        self.assertGreaterEqual(len(btns), 2)  # the roster's ≡ and its accounts at least
        for b, make in btns:
            make(b)
            self.assertIsNotNone(b.get_popover())
        b = self.win.roster.menu_btn
        b.popup()
        self.assertTrue(pump(lambda: b.get_popover().get_mapped(), 3))
        b.popdown()

    def test_a_contact_card_on_hover(self):
        """As QIP (and Qt's split layout): who this is, beside the face."""
        from dataclasses import replace

        from fedtail.frontends.gtk import contact
        from fedtail.model import Relationship
        bob = replace(self.view.by_id("011").author, posts=12, followers=3, following=4,
                      note="<p>пишу про роутеры</p>")
        self.view.relation_known = lambda _id: Relationship(following=True,
                                                            followed_by=True)
        words = [t for t, _css in contact.lines(self.view, bob, self.win.theme.date)]
        self.assertEqual(words[0], "@" + bob.handle)
        self.assertIn(i18n._("faces_mutual"), words)
        self.assertIn("пишу про роутеры", words)
        self.assertIn(i18n._("card_counts", posts=12, followers=3, following=4), words)
        box = contact.card(self.win, bob)
        self.assertTrue(any(isinstance(w, Gtk.Label) and w.get_text() == "пишу про роутеры"
                            for w in _walk(box)))
        state = contact.hover(self.win, self.win.dock.face, lambda: bob)
        self.assertIsNone(state["pop"])

    def test_roster_tabs_and_the_input_line(self):
        win = self.win
        self.assertIsNotNone(win.roster)
        self.assertTrue(win.roster.get_visible())
        self.assertFalse(win.stack.get_visible())
        pump(lambda: win.roster.rows, 5)
        self.assertIn("home", win.roster.rows)
        self.assertIn("home", win.lane_tabs)  # the start lane: a tab of its own
        lane = win.lane_tabs["home"]
        self.assertTrue(win.lane_on_screen("home"))
        win.roster.open("to_me")  # a lane of the set (fedtail's: "To me", not "replies")
        pump(timeout=0.3)
        self.assertIn("to_me", win.lane_tabs)
        self.assertTrue(win.lane_on_screen("to_me"))
        win.close_lane_tab("to_me")
        self.assertNotIn("to_me", win.lane_tabs)
        # the input line: a new post over a lane; a reply when the card's button says so
        win.tabs.set_current_page(win.tabs.page_num(lane))
        pump(timeout=0.2)
        dock = win.dock
        self.assertIsNone(dock.target)
        post = self.view.by_id("011")
        win.compose(reply_to=post)  # the card's Reply: into the input line, not a window
        self.assertEqual(dock.target.id, "011")
        self.assertTrue(dock._text().startswith("@bob"))
        dock.buffer.insert_at_cursor("ответ снизу")
        before = len(self.world.posted)
        dock.send()
        self.assertTrue(pump(lambda: len(self.world.posted) > before, 5))
        self.assertEqual(self.world.posted[-1][2], "011")
        # a command goes to the command line, a post doesn't
        dock._set_text(f"#{win.view.short_ids([win.view.by_id('011')])['011']} привет")
        self.assertIsNotNone(dock.command())
        dock._set_text("#zz9 привет")  # no such post: words with a hashtag
        self.assertIsNone(dock.command())
        dock._set_text("@bob привет")
        self.assertIsNone(dock.command())
        # a private talk: its tab, written to privately
        bob = post.author
        win.write_to(bob)
        pump(timeout=0.3)
        self.assertIn("talk:" + bob.id, win.extra_tabs)
        self.assertEqual(dock.visibility, "direct")
        # the author bar follows what's read
        win.tabs.set_current_page(win.tabs.page_num(lane))
        pump(timeout=0.3)
        win._follow_author(lane)
        if win.author_bar is not None:
            self.assertTrue(win.author_bar.who is None or win.author_bar.who.id)
        # another theme: the lanes' tabs drawn anew, in their places
        win.try_theme("psi")
        pump(timeout=0.3)
        self.assertIn("home", win.lane_tabs)
        self.assertIsNot(win.lane_tabs["home"], lane)
        self.assertTrue(win.lane_on_screen("home"))
        lane = win.lane_tabs["home"]
        # the tabs: in rows of chips, one a page (the lanes' stack none)
        rows = win.tab_rows
        self.assertIsNotNone(rows)
        rows.sync()
        self.assertEqual(set(rows.chips), set(rows.pages()))
        self.assertNotIn(win.stack, rows.chips)
        self.assertFalse(win.tabs.get_show_tabs())
        n = len(rows.chips)
        rows.close(win.extra_tabs["talk:" + bob.id])
        pump(timeout=0.3)
        self.assertEqual(len(rows.chips), n - 1)
        # the roster's look and folds
        win.roster.set_look("compact", True)
        win.roster.toggle("standard")
        win.roster.toggle("standard")
        # closing the messages window keeps the roster
        win.close()
        pump(timeout=0.2)
        self.assertFalse(win.get_visible())
        self.assertTrue(win.roster.get_visible())


    def test_input_line_formatting_buttons(self):
        """The input line has the Compose window's B I S… buttons (post.format_bar) once
        the server takes Markdown — and their keys: Ctrl+K formats, not the search."""
        from fedtail.frontends.gtk.gi_setup import Gdk
        dock = self.win.dock
        self.assertIsNotNone(dock.format_bar)
        self.core.cfg["account"]["markdown"] = "off"
        dock.dress()
        self.assertFalse(dock.format_bar.get_visible())  # the marks would come out bare
        self.core.cfg["account"]["markdown"] = "on"
        dock.dress()
        self.assertTrue(dock.format_bar.get_visible())
        self.assertEqual(dock.format_bar.place, "left")
        dock._set_text("hi")
        dock.buffer.select_range(dock.buffer.get_start_iter(), dock.buffer.get_end_iter())
        ctrl = Gdk.ModifierType.CONTROL_MASK
        self.assertTrue(dock._key(None, Gdk.KEY_b, 0, ctrl))
        self.assertEqual(dock._text(), "**hi**")
        dock.format_bar.buttons["italic"].emit("clicked")
        self.assertEqual(dock._text(), "***hi***")
        dock._set_text("")

    def test_the_input_line_reaches_the_rest_of_the_editor(self):
        """⋯ on the input line (common/split.line_more, Qt's list too): the emoji picker,
        "Sensitive" and the spelling here; a poll, "Later", the drafts, the preview and
        the full editor itself — opened with what the line holds. The line had none of
        it, nor a way to the editor (24.11)."""
        from fedtail.frontends.gtk.compose import ComposeWindow
        from fedtail.frontends.gtk.emoji import EmojiPicker
        dock = self.win.dock
        self.assertTrue(dock.spell.on)  # spelling, as the editor's (post.spellcheck)
        self.assertEqual(dock.language(), "")
        dock._set_language("en")
        self.assertEqual(dock.language(), "en")  # …in the post's language
        keys = [it.key for it in dock.more()]
        for key in ("emoji", "poll", "schedule", "drafts", "preview", "editor"):
            self.assertIn(key, keys)
        dock._fill_more(dock.more_btn)  # the menu as it is drawn
        labels = [b.get_label() for b in _children(dock.more_btn.get_popover().get_child())
                  if isinstance(b, Gtk.Button)]
        self.assertIn(i18n._("poll_add"), labels)
        self.assertIn(i18n._("dock_editor"), labels)
        dock.do_more("emoji")
        self.assertIsInstance(dock.emoji_pop, EmojiPicker)
        dock.emoji_pop.popdown()
        dock._emoji_picked("🦊")
        self.assertEqual(dock._text(), "🦊")
        dock._set_text("to the editor")
        dock.cw_btn.set_active(True)
        dock.cw.set_text("careful")
        dock.set_visibility("public")
        next(b for b in _children(dock.more_btn.get_popover().get_child())
             if isinstance(b, Gtk.Button) and b.get_label() == i18n._("poll_add")
             ).emit("clicked")
        editor = dock.editor
        self.assertIsInstance(editor, ComposeWindow)
        self.assertEqual(editor.buffer.props.text, "to the editor")
        self.assertEqual(editor.cw.get_text(), "careful")
        self.assertTrue(editor.poll_btn.get_active())  # the tool asked for, at once
        self.assertEqual(dock._text(), "")  # the words are there now
        editor.close()
        # files attached: "Sensitive" is a switch here; no poll beside pictures
        dock.media = [("/nowhere/a.png", "")]
        keys = [it.key for it in dock.more()]
        self.assertIn("sensitive", keys)
        self.assertNotIn("poll", keys)
        dock.do_more("sensitive")
        self.assertTrue(dock.sensitive)
        dock.media, dock.sensitive = [], False

    def test_words_typed_while_a_post_is_on_its_way_stay(self):
        """Enter in the input line on a slow server, the next message begun: the first
        one's answer cleared the line with the new words in it (24.11). And Enter again
        meanwhile sends nothing twice."""
        from concurrent.futures import Future
        dock = self.win.dock
        held, asked = Future(), []
        real_post = self.win.view.post

        def slow(text, *a, **kw):
            asked.append(text)
            return held
        self.win.view.post = slow
        self.addCleanup(setattr, self.win.view, "post", real_post)
        dock.set_target(None, fresh=True, restore=False)
        dock._set_text("the first one")
        dock.send()
        self.assertEqual(asked, ["the first one"])
        dock._set_text("and the next, being written")
        dock.send()  # Enter again while the first is on its way: waits
        self.assertEqual(len(asked), 1)
        held.set_result(None)
        pump(timeout=0.3)
        self.assertEqual(dock._text(), "and the next, being written")
        dock._set_text("")
        dock.keep_draft()

    def test_a_thread_closed_before_its_answer_reads_nothing(self):
        """A thread opened on a slow server and its tab closed: the answer drew cards
        into the page that was gone and marked the thread's posts read — unseen."""
        from concurrent.futures import Future
        self.world.add(status("9100", BOB, minute=40, vis="public", text="a thread"), home=True)
        self.world.add(status("9101", BOB, "9100", "B", minute=41, vis="public"))
        self.core.poll_once()
        view = self.win.view
        real_thread, held = view.thread, Future()
        got = real_thread("9100").result()
        view.thread = lambda root: held
        self.addCleanup(setattr, view, "thread", real_thread)
        marked = []
        real_mark = view.mark_read
        view.mark_read = lambda ids, *a, **kw: marked.append(list(ids))
        self.addCleanup(setattr, view, "mark_read", real_mark)
        self.win.open_thread("9100")
        pump(timeout=0.1)
        self.win.close_thread("9100")
        held.set_result(got)
        pump(timeout=0.3)
        self.assertEqual(marked, [])
        self.assertNotIn("9100", self.win.threads)

    def test_a_threads_new_comments_stay_lit(self):
        """25.11: the comments new as a thread opened are read at once — they stay lit
        (the card's "ft-fresh") till the thread closes; threads.highlight_new off — not."""
        self.world.add(status("9200", BOB, minute=40, vis="public", text="a thread"), home=True)
        for i in (1, 2):
            self.world.add(status(f"920{i}", BOB, "9200", "B", minute=40 + i, vis="public"))
        self.core.poll_once()
        self.win.view.mark_read(["9200", "9201"])

        def lit():
            self.win.open_thread("9200")
            self.assertTrue(pump(lambda: "9200" in self.win.threads and
                                 getattr(self.win.threads["9200"], "new", None) is not None, 5))
            page = self.win.threads["9200"]
            pump(timeout=0.2)
            cards = [w for w in _walk(page) if "ft-card" in w.get_css_classes()]
            got = {c.post.id for c in cards if "ft-fresh" in c.get_css_classes()}
            self.win.close_thread("9200")
            return got
        self.assertEqual(lit(), {"9202"})
        self.assertIn(".ft-card.ft-fresh", self.win.theme.css())
        self.win.cfg["feed"]["highlight_new"] = False
        self.addCleanup(self.win.cfg["feed"].__setitem__, "highlight_new", True)
        self.world.add(status("9203", BOB, "9200", "B", minute=49, vis="public"))
        self.assertEqual(lit(), set())

    def test_a_thread_opened_again_is_opened_anew(self):
        """04.12: opened again while its tab is open — read again, lit what is new now,
        "you came from here" over the post it is opened from now; one tab, in its place,
        found from any post of the thread. threads.reopen_anew off: only brought forward."""
        self.world.add(status("9300", BOB, minute=40, vis="public", text="a thread"), home=True)
        for i in (1, 2):
            self.world.add(status(f"930{i}", BOB, "9300", "B", minute=40 + i, vis="public"))
        self.core.poll_once()
        self.win.view.mark_read(["9300", "9301"])

        def shown(sid, n):
            self.assertTrue(pump(lambda: sid in self.win.threads and
                                 len(getattr(self.win.threads[sid], "items", ())) == n, 5))
            page = self.win.threads[sid]
            pump(timeout=0.2)
            cards = [w for w in _walk(page) if "ft-card" in w.get_css_classes()]
            return page, ({c.post.id for c in cards if "ft-fresh" in c.get_css_classes()},
                          {c.post.id for c in cards if "ft-focus" in c.get_css_classes()})
        self.win.open_thread("9300")
        first, (lit, _focus) = shown("9300", 3)
        self.assertEqual(lit, {"9302"})
        place = self.win.tabs.page_num(first)
        self.win.view.mark_read(["9302"])
        self.world.add(status("9303", BOB, "9300", "B", minute=49, vis="public"))
        self.win.open_thread("9301")  # from another comment of the same thread
        page, (lit, focus) = shown("9301", 4)
        self.assertEqual(list(self.win.threads), ["9301"])  # one tab
        self.assertEqual(self.win.tabs.page_num(page), place)
        self.assertEqual(lit, {"9303"})
        self.assertEqual(focus, {"9301"})
        self.win.cfg["feed"]["reopen_anew"] = False
        self.addCleanup(self.win.cfg["feed"].__setitem__, "reopen_anew", True)
        self.win.open_thread("9300")
        pump(timeout=0.3)
        self.assertIs(self.win.threads.get("9301"), page)  # the same, as it was left

    def test_the_input_line_asks_what_the_editor_asks(self):
        """Send from the line with a file that has no words (post.alt_reminder), or in
        another language than marked (post.lang_check): the editor's questions — the
        line hands the post to the full editor, which asks; nothing goes from the line.
        post.cw_field: the warning's field shown from the start (the line read none of
        these settings, the editor did: 24.11)."""
        from fedtail.frontends.common import split as rules
        from fedtail.frontends.gtk.compose import ComposeWindow
        cfg = self.core.cfg
        self.assertEqual(rules.line_before_send(cfg, "words", [("/a.png", "")], None), "alt")
        self.assertEqual(rules.line_before_send(cfg, "words", [("/a.png", "a cat")], None), "")
        self.assertEqual(rules.line_before_send(cfg, "words", [], None), "")
        cfg["post"]["alt_reminder"] = False
        self.assertEqual(rules.line_before_send(cfg, "words", [("/a.png", "")], None), "")
        cfg["post"]["alt_reminder"] = True
        dock = self.win.dock
        sent = len(self.world.posted)
        dock._set_text("with a picture")
        dock.media = [("/nowhere/a.png", "")]
        dock.editor = None
        dock.send()
        pump(timeout=0.3)
        self.assertIsInstance(dock.editor, ComposeWindow)
        self.assertEqual(len(self.world.posted), sent)
        self.assertEqual(dock._text(), "")
        dock.editor.close()
        # post.drafts_autosave: the line's words are kept (a moment after the last key)
        # and found again; gone once the line is empty
        from fedtail.frontends.common import compose as crules
        key = crules.draft_key(self.win.view, dock.target)
        self.win.view.delete_draft(key)
        dock._prefill = ""
        dock._set_text("words to keep")
        self.assertTrue(dock._keeper)  # typing winds it
        dock.keep_draft()
        self.assertEqual(self.win.view.get_draft(key)["text"], "words to keep")
        dock._set_text("")
        dock._restore_draft(dock.target)  # (a restart)
        self.assertEqual(dock._text(), "words to keep")
        dock._set_text("")
        dock.keep_draft()
        self.assertIsNone(self.win.view.get_draft(key))
        self.assertFalse(rules.line_warning_shown(cfg))
        cfg["post"]["cw_field"] = True
        self.addCleanup(cfg["post"].__setitem__, "cw_field", False)
        self.assertTrue(rules.line_warning_shown(cfg))


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkPicturesTest(_GtkBase):
    """The theme's own set in the split layout: its pictures on the buttons, the
    messengers' too (psi: PNGs — drawn even where gdk-pixbuf reads no SVG)."""
    UI = {"layout": "split", "theme": "psi"}

    def test_theme_pictures_on_the_buttons(self):
        from fedtail.frontends.gtk import icons
        win = self.win
        self.assertEqual(icons.how(win.theme), "own")
        self.assertTrue(icons.wanted(win.theme))
        self.assertIsInstance(win.dock.send_btn.get_child(), Gtk.Box)  # picture + "Send"
        self.assertIsInstance(win.dock.cw_btn.get_child(), Gtk.Image)
        win.dock.set_visibility("followers")  # its picture is "private"'s
        self.assertIsInstance(win.dock.vis_btn.get_child(), Gtk.Box)  # picture + ▾
        lane = win.lane_tabs["home"]
        card = next(iter(lane.rows.values()))
        pictures = [w for w in _walk(card.actions) if isinstance(w, Gtk.Image)]
        self.assertTrue(pictures)  # Reply, Favourite… with their pictures
        self.assertIsNotNone(icons.nobody(win.theme, 36))
        win.try_theme("terminal")  # no pictures: the words come back
        self.assertEqual(icons.how(win.theme), "words")
        self.assertEqual(win.dock.send_btn.get_label(), i18n._("dock_send"))
        self.assertIsNone(icons.image("menu", win.theme))
        win.try_theme("system")  # the desktop's, by freedesktop names
        self.assertEqual(icons.how(win.theme), "desktop")


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkInlineTest(_GtkBase):
    """feed.inline_images: a post laid out as its author wrote it (common/postlayout)."""

    def test_the_authors_layout_text_and_pictures_in_order(self):
        pics = [{"id": f"m{i}", "type": "image", "url": f"https://example.test/p{i}.png",
                 "preview_url": f"https://example.test/p{i}_s.png",
                 "description": f"picture {i}",
                 "meta": {"small": {"width": 400, "height": 300}}} for i in (1, 2, 3)]
        for i in range(100, 140):
            if i == 120:
                st = status("120", BOB, minute=20, text="inline")
                st["media_attachments"] = pics
                self.world.add(st, home=True)
            else:
                self.world.add(status(str(i), BOB, minute=i - 80 if i < 120 else i - 100,
                                      text=f"<p>filler {i} " + "words " * 30 + "</p>"),
                               home=True)
        layout = {"v": 1, "edited": "", "blocks": [
            {"kind": "text", "html": "<p>first part</p>"},
            {"kind": "image", "src": "https://example.test/p1.png", "alt": "alt one",
             "link": "", "media_id": "m1"},
            {"kind": "text", "html": "<p>middle part</p>"},
            {"kind": "image", "src": "https://example.test/p2.png", "alt": "", "link": "",
             "media_id": "m2"},
            {"kind": "text", "html": "<p>last part</p>"}]}
        self.core.poll_once()
        lv = self._lane("home")
        self.assertTrue(pump(lambda: "120" in lv.rows, 5))
        shown = []
        card = lv.rows["120"]
        card.ctx.show_images = lambda media, i=0: shown.append((list(media), i))

        def kinds(card):
            out, child = [], card.text_box.get_first_child()
            while child is not None:
                out.append("image" if isinstance(child, Gtk.Grid) else "text")
                child = child.get_next_sibling()
            return out
        self.assertEqual(kinds(card), ["text"])  # before: the text, the grid beside it
        self.assertTrue(card.media_slot.get_visible())

        # the reader's place: a card well below the inline one
        order = sorted(lv.strip.ys, key=lv.strip.ys.get)
        key = order[order.index("120") + 3]
        lv.adj.set_value(lv.strip.ys[key] + lv._offset() - 5)
        pump(timeout=0.3)
        anchor = lv._reading_anchor()
        at = lv.strip.ys[anchor[0]] - lv._top()

        self.core.store.set_inline("120", layout)
        self.core.emit("status_updated", self.core.store.get_status("120"))
        pump(timeout=0.5)
        anchor2 = lv._reading_anchor()
        self.assertEqual(anchor[0], anchor2[0])
        self.assertAlmostEqual(lv.strip.ys[anchor2[0]] - lv._top(), at, delta=4)

        self.assertIs(card, lv.rows.get("120"))  # built above the screen: redrawn in place
        self.assertEqual(kinds(card), ["text", "image", "text", "image", "text"])
        texts = [b.text() for b in card.body_blocks]
        self.assertEqual(len(texts), 3)
        self.assertIn("first part", texts[0])
        self.assertIn("last part", texts[2])
        grids = [c for c in _walk(card.text_box) if isinstance(c, Gtk.Grid)]
        self.assertEqual(len(grids), 2)

        def click(widget):
            for ctl in widget.observe_controllers():
                if isinstance(ctl, Gtk.GestureClick) and ctl.get_button() in (0, 1):
                    ctl.emit("released", 1, 0.0, 0.0)
                    return
            self.fail("nothing to click")

        def over(grid):
            return grid.get_first_child().get_first_child() if False else next(
                w for w in _walk(grid) if isinstance(w, Gtk.Overlay))
        click(over(grids[1]))
        self.assertEqual([m.url for m in shown[0][0]],
                         ["https://example.test/p1.png", "https://example.test/p2.png",
                          "https://example.test/p3.png"])
        self.assertEqual(shown[0][1], 1)
        loose = next(g for g in _walk(card.media_slot) if isinstance(g, Gtk.Grid))
        click(over(loose))
        self.assertEqual(shown[1][1], 2)
        self.assertEqual(len(shown[1][0]), 3)
        pics_alt = [w for w in _walk(grids[0]) if isinstance(w, Gtk.Picture)]
        self.assertEqual(pics_alt[0].get_alternative_text(), "alt one")


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkAgentTest(_GtkBase):
    """The split layout in a Mail.ru Agent theme: a face column beside the posts."""
    UI = {"layout": "split", "theme": "mra"}

    def test_agent_face(self):
        win = self.win
        self.assertIsNone(win.author_bar)
        face = win.agent_face
        self.assertIsNotNone(face)
        self.assertTrue(face.get_visible())
        pump(lambda: "home" in win.lane_tabs, 5)
        lane = win.lane_tabs["home"]
        win.tabs.set_current_page(win.tabs.page_num(lane))
        pump(lambda: getattr(lane, "positioned", True), 5)
        win._follow_author(lane)
        self.assertIsNotNone(face.who)  # someone's face, never an empty frame
        bob = self.view.by_id("011").author
        win.write_to(bob)  # a talk: whom I talk to
        pump(timeout=0.3)
        win._follow_author()
        self.assertEqual(face.who.id, bob.id)
        self.assertTrue(face.name.get_text())


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkWindowSwitchesTest(_GtkBase):
    """The window's own switches GTK took none of (21.11): ui.sidebar_footer,
    ui.sidebar_width, ui.whats_this, ui.app_icon / ui.themed_icon."""
    UI = {"sidebar_footer": False, "sidebar_width": 330, "whats_this": True,
          "app_icon": "bubble", "themed_icon": True}

    def test_they_are_taken(self):
        from fedtail.frontends.gtk import gi_setup
        self.assertFalse(self.win.footer.get_visible())
        self.assertTrue(self.win.hints_on)
        self.assertTrue(gi_setup.HINTS["on"])
        pump(timeout=0.3)
        bar = self.win.footer.get_ancestor(Gtk.Paned)
        self.assertEqual(bar.get_position(), 330)
        bar.set_position(360)  # dragged: kept for the next start, the config the same
        self.assertTrue(pump(lambda: (self.view.get_state("sidebar_width") or {})
                             .get("width") == 360, 3))
        icon = self.win.app_icon()
        self.assertTrue(icon.endswith(f"icon-{self.theme.id}.svg"), icon)
        self.assertIn("<svg", Path(icon).read_text("utf-8"))
        gi_setup.HINTS["on"] = False


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkBarsOffTest(_GtkBase):
    """ui.status_bar = "off", ui.tab_bar = "off", ui.tab_close = false."""
    UI = {"status_bar": "off", "tab_bar": "off", "tab_close": False}

    def test_the_status_bar_shows_an_error_only(self):
        win = self.win
        self.assertFalse(win.statusbar.get_visible())
        win.status(i18n._("sent"))
        self.assertFalse(win.statusbar.get_visible())
        win.status(i18n._("error", err="boom"), seconds=1)
        self.assertTrue(win.statusbar.get_visible())
        self.assertIn("boom", win.status_line.get_text())
        win.status("")
        self.assertFalse(win.statusbar.get_visible())

    def test_no_tab_bar_and_no_cross(self):
        win = self.win
        win.open_thread("010")
        pump(lambda: win.threads, 3)
        self.assertGreater(win.tabs.get_n_pages(), 1)
        win._tab_switched()
        self.assertFalse(win.tabs.get_show_tabs())
        page = win.tabs.get_nth_page(1)
        tab = win.tabs.get_tab_label(page)
        buttons = []
        child = tab.get_first_child()
        while child is not None:
            if isinstance(child, Gtk.Button):
                buttons.append(child)
            child = child.get_next_sibling()
        self.assertEqual(len(buttons), 1)
        self.assertFalse(buttons[0].get_visible())


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkStatusMessagesTest(_GtkBase):
    UI = {"status_bar": "messages"}

    def test_the_bar_comes_with_a_message_and_goes(self):
        win = self.win
        win.status("")  # (the start's own messages)
        self.assertFalse(win.statusbar.get_visible())
        win.status(i18n._("sent"), seconds=1)
        self.assertTrue(win.statusbar.get_visible())
        self.assertTrue(pump(lambda: not win.statusbar.get_visible(), 3))
        self.assertEqual(win.status_line.get_text(), "")


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkNoToolsTest(_GtkBase):
    """ui.lane_tools = [] and ui.sidebar_parts = []: a lane's header keeps its title and
    no tool (the strip of tools not there at all, no pill, no note, no "Earlier"), the
    sidebar no face, Write, search, ↔, ❯ or numbers — the ≡ stays."""
    UI = {"lane_tools": [], "sidebar_parts": []}

    def test_the_lanes_tools_are_gone(self):
        lane = self._lane("home")
        self.assertIsNotNone(lane.title.get_parent())
        self.assertFalse(lane.tools_row.get_visible())
        for w in (lane.to_new, lane.pill, lane.info, lane.older):
            self.assertTrue(w.get_parent() is None or not w.get_visible(), w)
        lane._pill(3)
        self.assertFalse(lane.pill.get_visible())
        lane._older_set(True)
        self.assertFalse(lane.older.get_visible())
        self.assertTrue(lane._older_want)  # older_ahead still has its end

    def test_the_sidebars_parts_are_gone(self):
        win = self.win
        for w in (win.write_btn, win.search, win.wide_btn, win.columns_btn, win.me_face,
                  win.me_name.get_parent()):  # the picture, and the box of the names
            self.assertFalse(w.get_visible(), w)
        self.assertTrue(win.menu_btn.get_visible())  # the ≡ never goes
        win.update_badges()
        self.assertFalse(any(r.badge.get_visible() for r in win.lane_rows.values()))
        self.assertTrue(win.lane_rows["home"].name)


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class AdwaitaMissingTest(unittest.TestCase):
    def test_said_not_a_trace(self):
        """ui.adwaita = "on" without libadwaita: a line that says what to install, not a
        Python traceback (21.11)."""
        import contextlib
        import io
        from types import SimpleNamespace as NS
        from unittest import mock

        from fedtail.frontends import gtk as front
        from fedtail.frontends.gtk import gi_setup
        core = NS(cfg={"ui": {"adwaita": "on", "accessibility": "off"}})
        err = io.StringIO()
        with mock.patch.object(gi_setup, "load_adwaita", side_effect=ImportError("Adw")), \
                contextlib.redirect_stderr(err):
            self.assertEqual(front.run(core, None, []), 3)
        self.assertIn("libadwaita", err.getvalue())
        self.assertIn("ui.adwaita", err.getvalue())


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkBigLaneTest(unittest.TestCase):
    """Thousands of posts in a lane: only a window of them is built, in batches, so the
    main loop never stops for long (the first try froze the desktop for good: 5.6 s for
    1500 posts). The bound is loose: under Xvfb GTK paints in software, a frame of new
    cards there takes a few tenths of a second that a real desktop doesn't."""

    N = 2000
    STEP_MAX = 1.0  # s: the longest a single turn of the main loop may take

    def setUp(self):
        from fedtail.core.view import View
        from fedtail.frontends.gtk import theme as themes
        from fedtail.frontends.gtk.bridge import Bridge
        from fedtail.frontends.gtk.window import MainWindow
        from fedtail.protocols.mastodon import adapter
        i18n.setup("ru")
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        tmp = Path(self._tmp.name)
        FakeApi.world = fakes.World()
        cfg, _ = config.validate({"feed": {"first_run_mark_read": False},
                                  "ui": {"start_lane": "home", "adwaita": "off"}})
        p = paths.resolve("t", config=str(tmp / "c.toml"), data=str(tmp / "d"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        self.core = Core(cfg, p, api_class=FakeApi)
        self.view = View(self.core)
        self.big = [(f"{i:05d}", adapter.post(
            status(f"{i:05d}", BOB, minute=i % 59, text="<p>пост " + "текст " * 30 + "</p>"),
            "t")) for i in range(self.N)]
        self.view.entries = lambda lane: self.big if lane == "home" else []
        self.view.unread = lambda entries: set()  # all read: the lane opens at its end
        self.win = MainWindow(None, self.core, self.view, Bridge(self.view), themes.apply(cfg))
        self.win.set_default_size(900, 600)
        self.win.present()
        self.worst = 0.0
        self.win.start()
        self.loop(lambda: self.lane() is not None and self.lane().positioned, 10)

    def tearDown(self):
        self.win.close()  # as a user would: the lanes stop their queued work
        self.win.destroy()
        pump(timeout=0.1)
        self.core.shutdown()
        self._tmp.cleanup()

    def lane(self):
        return self.win.lane_views.get("home")

    def loop(self, until, timeout=5.0):
        """pump(), keeping the longest single step of the main loop."""
        ctx = GLib.MainContext.default()
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            while ctx.pending():
                t = time.monotonic()
                ctx.iteration(False)
                self.worst = max(self.worst, time.monotonic() - t)
            if until():
                return True
            time.sleep(0.005)
        return False

    def test_only_a_window_is_built_and_the_loop_keeps_going(self):
        """Only the cards within a screen of the screen exist, each at its place on
        the strip (common/strip.py), as in the Qt window."""
        lv = self.lane()
        self.loop(lambda: not lv._pending(), 5)
        page = lv.adj.get_page_size()
        self.assertLess(len(lv.rows), 60)  # of 2000
        self.assertEqual(lv.order[-1], self.big[-1][0])  # opened at the newest end
        top = lv._top()
        for k in lv.order:  # every card that exists is near the screen
            y = lv.strip.ys[k]
            self.assertLess(abs(y - top), page * 3 + lv.strip.height(k), k)
        self.assertGreater(lv.list.total, page * 50)  # the body: every place
        self.assertLess(self.worst, self.STEP_MAX, "the main loop stopped for too long")

    def test_new_posts_take_it_to_the_newest_end(self):
        """feed.on_new = "jump_to_newest": scrolled up, new posts come — the lane goes
        to them, as Qt's (GTK stood where it was: 21.11)."""
        from fedtail.protocols.mastodon import adapter
        lv = self.lane()
        self.loop(lambda: not lv._pending(), 5)
        lv.adj.set_value(max(0, lv.adj.get_value() - lv.adj.get_page_size() * 6))
        self.loop(lambda: not lv._pending(), 5)
        self.assertNotIn(self.big[-1][0], lv.order)  # far from the end now
        self.view.cfg["feed"]["on_new"] = "jump_to_newest"
        self.big.append(("99999", adapter.post(status("99999", BOB, minute=58,
                                                      text="<p>новый</p>"), "t")))
        lv.refresh()
        self.assertTrue(self.loop(lambda: "99999" in lv.order and not lv._pending(), 5))
        pump(timeout=0.3)
        self.assertGreaterEqual(lv.adj.get_value() + lv.adj.get_page_size(),
                                lv.adj.get_upper() - 2)  # at the newest end

    def test_scrolling_up_grows_without_a_jump(self):
        """Scrolled up past what's built: the cards there come, the far ones go, and
        the post on top of the screen stays where it is while the places above it
        settle (their heights measured)."""
        lv = self.lane()
        self.loop(lambda: not lv._pending(), 5)
        far = set(lv.order)
        lv.adj.set_value(max(0, lv.adj.get_value() - lv.adj.get_page_size() * 6))
        self.assertTrue(self.loop(lambda: not lv._pending() and lv.order
                                  and not set(lv.order) & far, 5))
        pump(timeout=0.3)
        top = lv._first_visible()
        offset = lv.strip.ys[top] - lv._top()
        lv.adj.set_value(lv.adj.get_value() - lv.adj.get_page_size() * 0.5)  # a bit more
        self.loop(lambda: not lv._pending(), 5)
        lv.adj.set_value(lv.adj.get_value() + lv.adj.get_page_size() * 0.5)  # and back
        self.loop(lambda: not lv._pending(), 5)
        pump(timeout=0.3)
        # the post at the top is where it was on screen: what was measured above held it
        self.assertAlmostEqual(lv.strip.ys[top] - lv._top(), offset, delta=2)
        self.assertGreater(lv.adj.get_value(), 0)
        self.assertLess(self.worst, self.STEP_MAX)

    def test_the_place_holds_by_a_card_beginning_on_screen(self):
        """12.11, as Qt's: the card the reading place holds by begins on the screen —
        not the one above it showing only its end, whose height still changes."""
        lv = self.lane()
        self.loop(lambda: not lv._pending(), 5)
        top = lv._top()
        k = next(k for k in lv.order if lv.strip.ys[k] > top + 20)
        lv.adj.set_value(lv.adj.get_value() + (lv.strip.ys[k] - top) - 15)  # k's end shows
        self.loop(lambda: not lv._pending(), 5)
        key, off = lv._reading_anchor()
        self.assertGreaterEqual(off, 0)
        self.assertNotEqual(key, lv._first_visible())  # not the one cut by the top


def _walk(widget):
    """widget and everything inside it — a post's menu's submenus (Author ▸, Thread ▸,
    More ▸) too: their lines as buttons of their own words."""
    if widget is None:
        return
    yield widget
    sub = getattr(widget, "submenu", None)
    if sub is not None:
        for it in sub.data:
            if it.kind != "separator":
                yield Gtk.Button(label=it.label)
    child = widget.get_first_child()
    while child is not None:
        yield from _walk(child)
        child = child.get_next_sibling()


def _cards(win):
    from fedtail.frontends.gtk.window import _cards as cards
    for page in win.threads.values():
        yield from cards(page)


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class TitlebarTest(unittest.TestCase):
    def test_desktop_frame_outside_gnome(self):
        from unittest import mock

        from fedtail.frontends.gtk import gi_setup
        from fedtail.frontends.gtk.window import own_titlebar
        cfg = {"ui": {"gtk_headerbar": "auto"}}
        with mock.patch.object(gi_setup, "Adw", None):
            for desk, own in (("KDE", False), ("XFCE", False), ("X-Cinnamon", False),
                              ("GNOME", True), ("ubuntu:GNOME", True), ("", False)):
                with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desk}):
                    self.assertEqual(own_titlebar(cfg), own, desk)
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "KDE"}):
                self.assertTrue(own_titlebar({"ui": {"gtk_headerbar": "on"}}))
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME"}):
            self.assertFalse(own_titlebar({"ui": {"gtk_headerbar": "off"}}))


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkImagesTest(unittest.TestCase):
    """common/images.py with GTK's pictures: read small, to disk, from disk."""

    def test_a_picture_comes_small_and_is_kept_on_disk(self):
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf

        from fedtail.frontends.gtk import images

        pix = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 300, 200)
        pix.fill(0x336699FF)
        ok, data = pix.save_to_bufferv("png", [], [])
        self.assertTrue(ok)
        tex = images.decode(bytes(data), 100)
        self.assertEqual((tex.get_width(), tex.get_height()), (100, 67))
        self.assertIsNone(images.decode(b"not a picture", 100))

        class Resp:
            headers = {"Content-Type": "image/png"}
            is_redirect = False

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

            def raise_for_status(self):
                pass

            def iter_content(self, _size):
                yield bytes(data)

            def close(self):
                pass

        class Bridge:
            def call(self, future, ok=None, fail=None):
                future.add_done_callback(lambda f: GLib.idle_add(
                    lambda: (ok(f.result()) if ok else None) and False))
                return future

        with tempfile.TemporaryDirectory() as tmp:
            core = type("C", (), {"cfg": {"ui": {}}, "own_hosts": lambda self: set(),
                                  "paths": type("P", (), {"cache_dir": Path(tmp)})()})()
            imgs = images.Images(core, Bridge())
            imgs.http.get = lambda url, timeout, **_kw: Resp()
            from unittest import mock
            self.enterContext(mock.patch("fedtail.core.remote.check"))  # (made-up name: no DNS)
            got = []
            try:
                imgs.get("https://media.example/a.png", got.append, max_side=50)
                self.assertTrue(pump(lambda: got, 5))
                self.assertEqual(got[0].get_width(), 50)
                self.assertTrue(imgs.local("https://media.example/a.png"))  # on disk now
                # one picture asked at two sizes at once: downloaded once (the night of
                # 22.10: twice, both to a 120 s timeout)
                import threading
                calls, out = [], []

                def slow_get(url, timeout, **_kw):
                    calls.append(url)
                    time.sleep(0.3)
                    return Resp()
                imgs.http.get = slow_get
                b = "https://media.example/b.png"
                ts = [threading.Thread(target=lambda side=side: out.append(
                    imgs._download(b, side))) for side in (40, 80)]
                for t in ts:
                    t.start()
                for t in ts:
                    t.join(5)
                self.assertEqual(len(calls), 1)
                self.assertEqual(sorted(x.get_width() for x in out), [40, 80])
            finally:
                imgs.shutdown()


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkThemeTest(unittest.TestCase):
    def test_every_theme_makes_css_gtk_takes(self):
        from fedtail.frontends import themefile
        from fedtail.frontends.gtk import theme as themes
        for p in sorted(themefile.BUILTIN_DIR.glob("*.toml")):
            data, _w = themefile.load(p.stem)
            theme = themes.Theme(data, themes.desktop())
            css = theme.css("Sans", 1.1)
            prov = Gtk.CssProvider()
            errors = []
            prov.connect("parsing-error",
                         lambda _p, _s, e, errors=errors: errors.append(e.message))
            themes._load_css(prov, css)
            self.assertEqual(errors, [], p.stem)
            # the curtain's tiles: the theme's glossy buttons where it has them
            tile = css.split(".ft-lane-tile {")[1].split("}")[0]
            glossy = theme.c["button_end"].css() != theme.c["button"].css()
            self.assertEqual("shade(" not in tile, glossy, p.stem)

    def test_font_size_and_the_fixed_width_font(self):
        """ui.font_size and ui.mono_font (ui.fonts = "custom"): GTK took neither, Qt
        both (21.11). The CSS says them, and GTK takes it."""
        from fedtail.core import config
        from fedtail.frontends.gtk import theme as themes
        cfg, _w = config.validate({"ui": {"font_size": 14, "fonts": "custom",
                                          "font": "Sans", "mono_font": "Courier"}})
        captured = {}
        real = themes._load_css
        themes._load_css = lambda prov, css: (captured.setdefault("css", css), real(prov, css))
        try:
            themes.apply(cfg)
        finally:
            themes._load_css = real
        css = captured["css"]
        self.assertIn("font-size: 14pt", css.split(".ft-sidebar")[0])
        self.assertIn('"Courier", monospace', css.split(".ft-mono {")[1].split("}")[0])
        prov = Gtk.CssProvider()
        errors = []
        prov.connect("parsing-error", lambda _p, _s, e: errors.append(e.message))
        real(prov, css)
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
