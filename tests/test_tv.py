"""The Turbo Vision-like interface (--ui tv), driven headless by Textual's pilot with
real keys and clicks: the windows, the menu bar, the windows' keys, a thread as a window,
the themes. Skipped when Textual isn't installed (CI installs it)."""

import unittest

try:
    import textual  # noqa: F401
    HAVE_TEXTUAL = True
except ImportError:
    HAVE_TEXTUAL = False

from fedtail import i18n

from . import test_cli
from .fakes import BOB, ME, status
from .test_core import TmpDir


class LettersTest(unittest.TestCase):
    """A menu's letters, without Textual's app."""

    @unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
    def test_every_item_gets_a_letter_of_its_own(self):
        from fedtail.frontends.tv.app import unique_letters
        from fedtail.frontends.tv.chrome import hot, hot_key
        got = unique_letters([("Next lane", 1), ("New", 2), "-", ("&Open", 3), ("Nn", 4)])
        self.assertEqual([hot_key(it[0]) for it in got if it != "-"], ["n", "e", "o", ""])
        self.assertEqual(hot("&File"), ("File", 0))
        self.assertEqual(hot("Pl&aces"), ("Places", 2))


@unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
class TvTest(TmpDir, unittest.IsolatedAsyncioTestCase):
    make = test_cli.CliTest.make

    def setUp(self):
        TmpDir.setUp(self)
        i18n.setup("en")

    async def wait(self, pilot, cond, timeout=10):
        import asyncio
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while loop.time() < end:
            await pilot.pause(0.05)
            if cond():
                return True
        self.fail("condition not reached")

    def world(self, **over):
        core, w = self.make(feed={"first_run_mark_read": False}, **over)
        mine = w.add(status("001", ME, minute=1, text="my post", vis="public"), home=True)
        w.add(status("002", BOB, mine["id"], "ME", minute=2, text="a reply to me"),
              home=True, mention=True)
        w.add(status("003", BOB, minute=3, text="something else", vis="public"), home=True)
        core.poll_once()
        return core, w

    async def started(self, app, pilot):
        from fedtail.frontends.tui.app import PostItem
        await self.wait(pilot, lambda: app.lane == "home" and any(
            isinstance(i, PostItem) for i in app.query_one("#posts").children))

    async def test_the_windows_the_menu_and_the_keys(self):
        from textual.widgets import ListView

        from fedtail.frontends.tv.app import TvApp
        from fedtail.frontends.tv.chrome import DropMenu, MenuBar, TvWindow
        core, _w = self.world()
        app = TvApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.started(app, pilot)
            self.assertEqual(app.theme, "turbo")  # tv.theme's default
            wins = {w.number: w for w in app.query(TvWindow)}
            self.assertEqual(sorted(wins), [1, 2])
            self.assertEqual(wins[1].title, "Lanes")
            await self.wait(pilot, lambda: wins[2].title == "Home")  # the lane open in it
            # Alt+1 — the lanes' window, F6 — the next one
            await pilot.press("alt+1")
            self.assertTrue(app.query_one("#lanes", ListView).has_focus)
            self.assertTrue(wins[1].has_focus_within)
            await pilot.press("f6")
            self.assertTrue(wins[2].has_focus_within)
            # F10 drops the first menu, → the next one, Esc closes it
            await pilot.press("f10")
            await self.wait(pilot, lambda: isinstance(app.screen, DropMenu))
            self.assertIn("Quit", app.screen.labels())
            await pilot.press("right")
            await self.wait(pilot, lambda: isinstance(app.screen, DropMenu)
                            and "All read" in app.screen.labels())
            await pilot.press("escape")
            await self.wait(pilot, lambda: not isinstance(app.screen, DropMenu))
            self.assertEqual(app.query_one(MenuBar).lit, -1)
            # a click on "Lane" in the bar, then its letter: All read
            bar = app.query_one(MenuBar)
            x, _w = bar.spans()[1]
            await pilot.click(MenuBar, offset=(x + 1, 0))
            await self.wait(pilot, lambda: isinstance(app.screen, DropMenu))
            await pilot.press("a")
            await self.wait(pilot, lambda: not isinstance(app.screen, DropMenu))
            await self.wait(pilot, lambda: not core.unread_ids(
                [(None, {"id": i}) for i in ("001", "002", "003")]))

    async def test_a_thread_opens_as_a_window_and_closes(self):
        from fedtail.frontends.tui.app import ThreadScreen
        from fedtail.frontends.tv.app import TvApp
        from fedtail.frontends.tv.chrome import MenuBar, TitleBar, TvWindow
        core, _w = self.world()
        app = TvApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.started(app, pilot)
            app.query_one("#posts").focus()
            await pilot.press("enter")
            await self.wait(pilot, lambda: isinstance(app.screen, ThreadScreen))
            win = app.screen.query_one(TvWindow)
            self.assertEqual((win.title, win.number, win.closable), ("Thread", 3, True))
            self.assertTrue(app.screen.query(MenuBar))  # the menu bar over it too
            self.assertTrue(app.screen.query("#posts"))  # the thread's own list, inside
            # [■] closes it
            await pilot.click(TitleBar, offset=(3, 0))
            await self.wait(pilot, lambda: not isinstance(app.screen, ThreadScreen))

    async def test_the_look_parts_can_be_left_out(self):
        """tv.shadows / desk / frames off: no Shade, no ░ Pattern, no TitleBar, the lane's
        title in its own line; on, the window's title bar names the lane and the line
        doesn't repeat it. The menu bar is always there."""
        await self.look(True)
        await self.look(False)

    async def look(self, on):
        from textual.widgets import Footer, Static

        from fedtail.frontends.tui.app import ThreadScreen
        from fedtail.frontends.tv.app import TvApp
        from fedtail.frontends.tv.chrome import MenuBar, Pattern, Shade, TitleBar, TvWindow
        core, _w = self.world(tv={"shadows": on, "desk": on, "frames": on},
                              tui={"key_hints": on})
        app = TvApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.started(app, pilot)
            await self.wait(pilot, lambda: app.query(TvWindow).first().number)
            line = str(app.query_one("#title", Static).render())
            for kind in (Shade, Pattern, TitleBar):
                self.assertEqual(len(app.screen.query(kind)) > 0, on, kind)
            self.assertEqual(bool(app.screen.query(".tv-bare")), not on)
            self.assertEqual("Home" in line, not on, line)
            self.assertEqual(len(app.screen.query(MenuBar)), 1)
            self.assertEqual(len(app.screen.query(Footer)), 1 if on else 0)
            app.query_one("#posts").focus()
            await pilot.press("enter")
            await self.wait(pilot, lambda: isinstance(app.screen, ThreadScreen))
            await pilot.pause(0.1)
            for kind in (Shade, Pattern, TitleBar):
                self.assertEqual(len(app.screen.query(kind)) > 0, on, kind)
            self.assertEqual(len(app.screen.query(MenuBar)), 1)

    async def test_a_dialog_keeps_its_frame_without_the_frames(self):
        from fedtail.frontends.tui.screens import ConfirmScreen
        from fedtail.frontends.tv.app import TvApp
        from fedtail.frontends.tv.chrome import Shade, TvButton
        core, _w = self.world()
        core.cfg["tv"].update({"frames": False, "shadows": False})
        app = TvApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.started(app, pilot)
            app.push_screen(ConfirmScreen("sure?", "really?"))
            await self.wait(pilot, lambda: isinstance(app.screen, ConfirmScreen))
            await pilot.pause(0.1)
            self.assertTrue(app.screen.query(".tv-dialog-box"))  # its double border stays
            self.assertEqual(len(app.screen.query(Shade)), 0)
            self.assertEqual(len(app.screen.query(TvButton)), 2)

    async def test_zoom_and_the_themes(self):
        from fedtail.frontends.tv.app import TvApp
        from fedtail.frontends.tv.chrome import Slot
        core, _w = self.world()
        core.cfg["tv"]["theme"] = "amiga"
        app = TvApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.started(app, pilot)
            self.assertEqual(app.theme, "amiga")
            app.query_one("#posts").focus()
            await pilot.press("f5")  # the lane's window over the whole desk
            slots = list(app.query(Slot))
            self.assertEqual([s.display for s in slots], [False, True])
            await pilot.press("f5")
            self.assertEqual([s.display for s in slots], [True, True])
            await app.run_action("tv_theme('turbo')")
            self.assertEqual(app.theme, "turbo")

    async def test_the_terminal_knows_the_themes_too(self):
        """tui.theme = "amiga": the plain terminal interface takes fedtail's own themes."""
        from fedtail.frontends.tui.app import FedtailApp
        core, _w = self.world()
        core.cfg["tui"]["theme"] = "amiga"
        app = FedtailApp(core)
        async with app.run_test(size=(100, 30)) as pilot:
            await self.started(app, pilot)
            self.assertEqual(app.theme, "amiga")

    async def test_a_thread_opens_beside_the_lane(self):
        """tv.beside: a thread is a third window at the right, the lane's window giving it
        room; a click on the lane under it, or Alt+2, closes it."""
        from fedtail.frontends.tui.app import ThreadScreen
        from fedtail.frontends.tv.app import TvApp
        from fedtail.frontends.tv.chrome import Slot
        core, _w = self.world()
        app = TvApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.started(app, pilot)
            main = app.screen
            lane_wide = main.query_one("#w-lane-slot").size.width
            app.query_one("#posts").focus()
            await pilot.press("enter")
            await self.wait(pilot, lambda: isinstance(app.screen, ThreadScreen))
            await pilot.pause(0.2)
            slot = app.screen.query_one(Slot)
            self.assertEqual(slot.region.right, 119)  # docked right, one desk column kept
            self.assertTrue(main.has_class("tv-beside"))
            lane = main.query_one("#w-lane-slot")
            self.assertLess(lane.size.width, lane_wide)
            self.assertLessEqual(lane.region.right, slot.region.x)  # side by side
            await pilot.click(offset=(lane.region.x + 5, 10))  # the lane, under it
            await self.wait(pilot, lambda: app.screen is main)
            await self.wait(pilot, lambda: not main.has_class("tv-beside"))
            await pilot.press("enter")
            await self.wait(pilot, lambda: isinstance(app.screen, ThreadScreen))
            await pilot.press("alt+2")
            await self.wait(pilot, lambda: app.screen is main)
            await self.wait(pilot, lambda: app.query_one("#posts").has_focus)

    async def test_beside_zero_covers_the_desk(self):
        from fedtail.frontends.tui.app import ThreadScreen
        from fedtail.frontends.tv.app import TvApp
        from fedtail.frontends.tv.chrome import Slot
        core, _w = self.world()
        core.cfg["tv"]["beside"] = 0
        app = TvApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.started(app, pilot)
            app.query_one("#posts").focus()
            await pilot.press("enter")
            await self.wait(pilot, lambda: isinstance(app.screen, ThreadScreen))
            await pilot.pause(0.2)
            self.assertEqual(app.screen.query_one(Slot).region.x, 0)
            self.assertFalse(app.screen_stack[0].has_class("tv-beside"))

    async def test_the_dialogs_buttons_do_what_their_keys_do(self):
        from fedtail.frontends.tui.screens import AskScreen, ConfirmScreen
        from fedtail.frontends.tv.app import TvApp
        from fedtail.frontends.tv.chrome import TvButton
        core, _w = self.world()
        app = TvApp(core)
        got = []
        async with app.run_test(size=(120, 40)) as pilot:
            await self.started(app, pilot)
            app.push_screen(ConfirmScreen("Delete?", "Gone for good."), got.append)
            await self.wait(pilot, lambda: isinstance(app.screen, ConfirmScreen))
            labels = [b.label.strip() for b in app.screen.query(TvButton)]
            self.assertEqual(len(labels), 2)
            await pilot.click(TvButton)  # the first: yes
            await self.wait(pilot, lambda: got == [True])
            app.push_screen(ConfirmScreen("Delete?", "Gone."), got.append)
            await self.wait(pilot, lambda: isinstance(app.screen, ConfirmScreen))
            await pilot.press("n")  # the key still answers
            await self.wait(pilot, lambda: got == [True, False])
            app.push_screen(AskScreen("A note", "What:", "a friend"), got.append)
            await self.wait(pilot, lambda: isinstance(app.screen, AskScreen))
            await pilot.click(TvButton)  # OK: the line as typed
            await self.wait(pilot, lambda: got[-1] == "a friend")
            # the box is as tall as it holds: its buttons inside the frame
            app.push_screen(ConfirmScreen("Delete?", "Gone."), got.append)
            await self.wait(pilot, lambda: isinstance(app.screen, ConfirmScreen))
            await pilot.pause(0.2)
            box = app.screen.query_one(".tv-dialog-box")
            button = app.screen.query(TvButton).first()
            self.assertLess(button.region.bottom, box.region.bottom)

    async def test_the_terminal_starts_once(self):
        """TvApp's on_mount called FedtailApp's itself, and Textual called it again:
        every core event was heard twice, the running copy listened twice (30.11)."""
        from unittest import mock

        from fedtail.frontends.tv.app import TvApp
        core, _w = self.world()
        app = TvApp(core)
        instance = mock.Mock()
        app._instance = instance
        with mock.patch.object(app.core, "on", wraps=app.core.on) as on:  # the View
            async with app.run_test(size=(120, 40)) as pilot:
                await self.started(app, pilot)
                instance.listen.assert_called_once()
                heard = [c.args[0] for c in on.call_args_list]
                self.assertEqual(heard.count("lanes_updated"), 1)

    async def test_a_window_beside_keeps_off_the_menu_and_status_lines(self):
        from fedtail.frontends.tui.app import ProfileScreen
        from fedtail.frontends.tv.app import TvApp
        from fedtail.frontends.tv.chrome import MenuBar, Slot
        core, _w = self.world()
        app = TvApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.started(app, pilot)
            app.query_one("#posts").focus()
            await pilot.press("p")
            await self.wait(pilot, lambda: isinstance(app.screen, ProfileScreen))
            await pilot.pause(0.2)
            slot = app.screen.query_one(Slot)
            bar = app.screen.query_one(MenuBar)
            self.assertEqual(slot.region.y, bar.region.bottom)  # right under the menu bar
            self.assertLessEqual(slot.region.bottom, 39)  # the status line's row is free
            title = app.screen.query_one("#title")
            self.assertEqual(title.region.y, slot.region.y + 1)  # under its window's top

    async def test_file_write_is_a_new_post(self):
        """File → Write opened the editor as a reply to the post under the cursor (its
        author's handle in it): it ran the key w's action. It is ≡'s "Write" now; the
        reply is Post → Reply in the editor (30.11)."""
        from fedtail.frontends.tui.screens import ComposeScreen
        from fedtail.frontends.tv.app import TvApp
        from fedtail.frontends.tv.chrome import DropMenu, MenuBar
        core, _w = self.world()
        app = TvApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.started(app, pilot)
            app.query_one("#posts").focus()
            await pilot.press("j")  # a post under the cursor
            bar = app.query_one(MenuBar)
            await pilot.click(MenuBar, offset=(bar.spans()[0][0] + 1, 0))  # File
            await self.wait(pilot, lambda: isinstance(app.screen, DropMenu))
            await pilot.press("enter")  # its first item: Write
            await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
            self.assertIsNone(app.screen.reply_to)
            self.assertEqual(app.screen.query_one("#c-text").text, "")
            await pilot.press("escape")
            await self.wait(pilot, lambda: not isinstance(app.screen, ComposeScreen))
            while len(app.screen_stack) > 1:  # "discard?" asked: no draft is kept anyway
                await pilot.press("escape")
                await pilot.pause(0.1)
            app.query_one("#posts").focus()
            await pilot.click(MenuBar, offset=(bar.spans()[2][0] + 1, 0))  # Post
            await self.wait(pilot, lambda: isinstance(app.screen, DropMenu))
            label = "Reply in the editor"
            self.assertIn(label, app.screen.labels())
            from fedtail.frontends.tv.chrome import DropItem
            lv = app.screen.query_one("ListView")
            lv.index = next(i for i, r in enumerate(lv.children)
                            if isinstance(r, DropItem) and label in r.label.replace("&", ""))
            await pilot.press("enter")
            await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
            self.assertIsNotNone(app.screen.reply_to)
