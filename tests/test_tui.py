"""The terminal interface itself, driven headless by Textual's pilot. Skipped when
Textual isn't installed (CI installs it)."""

import unittest
from unittest import mock

try:
    import textual  # noqa: F401
    HAVE_TEXTUAL = True
except ImportError:
    HAVE_TEXTUAL = False

from fedtail import i18n
from fedtail.core import config

from . import fakes, test_cli, test_cov_tui_host
from .fakes import BOB, ME, status
from .test_core import TmpDir


def _outcome(future, timeout=5):
    """What a future came to, in words (a test's failure message)."""
    try:
        got = future.result(timeout=timeout)
        return f"{len(got[0]) if isinstance(got, tuple) and got else got!r} nodes"
    except Exception as e:  # noqa: BLE001 — said, not raised
        return f"{type(e).__name__}: {e}"


@unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
class TuiTest(TmpDir, unittest.IsolatedAsyncioTestCase):
    make = test_cli.CliTest.make

    def setUp(self):
        TmpDir.setUp(self)
        i18n.setup("en")

    async def wait(self, pilot, cond, timeout=10, why=None):
        """Until cond() holds; why(): what to say when it doesn't (where it stalled)."""
        import asyncio
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while loop.time() < end:
            await pilot.pause(0.05)
            if cond():
                return True
        from tests import tui_stall
        self.fail("condition not reached" + (f": {why()}" if why else "") + "\n"
                  + tui_stall.report(pilot.app))

    async def test_a_slow_server_is_tried_again(self):
        """The server not answering at the start: the windows say it and connect again
        in 20 s; the terminal only said it (23.11)."""
        from concurrent.futures import Future
        from unittest import mock

        from fedtail.frontends.tui.app import FedtailApp, LaneItem
        core, _w = self.make()
        core.me = None
        real = core.connect
        slow = Future()
        slow.set_exception(TimeoutError("Read timed out"))
        app = FedtailApp(core)
        core.cfg["net"]["retry_seconds"] = 0.2  # server.retry_seconds: the wait is the config's
        with mock.patch.object(core, "connect", side_effect=[slow, real()]) as conn:
            async with app.run_test(size=(120, 40)) as pilot:
                await self.wait(pilot, lambda: conn.call_count == 2)
                await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                                   for i in app.query_one("#lanes").children))

    def with_a_post(self):
        core, w = self.make()
        w.add(fakes.status("010", fakes.BOB, minute=1, text="a post"), home=True)
        core.connect().result(10)
        core.poll_once()
        return core

    async def test_keys_over_other_screens(self):
        """r, n, ":" on a place and b, n on a picture looked for the command line or the
        list there, found none, and the terminal closed."""
        from fedtail.frontends.tui.app import FedtailApp, PictureScreen
        from fedtail.frontends.tui.screens import ComposeScreen, PlaceScreen
        from fedtail.model import Media, Ref
        app = FedtailApp(self.with_a_post())
        async with app.run_test(size=(110, 40)) as pilot:
            await self.wait(pilot, lambda: app.lane and app.query("#posts > PostItem"))
            entry = app.query("#posts > PostItem").first().entry
            app.push_screen(PlaceScreen("server"))
            await pilot.pause(0.2)
            place = app.screen
            await pilot.press("colon", "x")
            self.assertIs(app.screen, place)
            await pilot.press("n")
            await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
            app.pop_screen()
            await pilot.pause(0.1)
            app.post_reply(entry)
            await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
            self.assertEqual(app.screen.reply_to.id, entry.id)
            app.pop_screen()
            app.pop_screen()
            pic = Media(ref=Ref("file", "", "m1"), kind="image", url="https://e.test/a.png")
            app.push_screen(PictureScreen([pic]))
            await pilot.pause(0.1)
            await pilot.press("b", "m", "u", "x", "colon")
            await pilot.pause(0.1)
            self.assertIsInstance(app.screen, PictureScreen)
            app.pop_screen()
            app.push_screen(PlaceScreen("server"))
            await pilot.pause(0.1)
            self.assertFalse(app.check_action("all_read", ()))
            self.assertFalse(app.check_action("command", ()))
            self.assertTrue(app.check_action("reply", ()))  # it has a list
            app.pop_screen()
            await pilot.pause(0.1)
            self.assertTrue(app.check_action("all_read", ()))
            self.assertTrue(app.is_running)

    async def test_answers_after_esc(self):
        """What was asked is answered after its screen was closed: nothing to draw on."""
        from concurrent.futures import Future

        from fedtail.frontends.tui.app import FedtailApp, ThreadScreen
        from fedtail.frontends.tui.screens import EmojiScreen
        app = FedtailApp(self.with_a_post())
        said = []
        async with app.run_test(size=(110, 40)) as pilot:
            await self.wait(pilot, lambda: app.lane and app.query("#posts > PostItem"))
            app.notify = lambda m, **_k: said.append(str(m))
            sid = app.query("#posts > PostItem").first().entry.id
            for end in (lambda f: f.set_result("done"),
                        lambda f: f.set_exception(OSError("gone"))):
                fut = Future()
                app.push_screen(ThreadScreen(sid))
                await self.wait(pilot, lambda: app.screen.query("#cmd"))
                with mock.patch.object(app.cmds, "run", lambda _l, f=fut: (f, None)):
                    field = app.screen.query_one("#cmd")
                    field.value = "#1 hi"
                    await app.run_line(field, app.screen)
                app.pop_screen()
                await pilot.pause(0.2)
                end(fut)
                await pilot.pause(0.2)
            self.assertIn("done", said)
            self.assertTrue([x for x in said if "gone" in x])
            for end in (lambda f, r: f.set_result(r), lambda f, _r: f.set_exception(OSError())):
                fut, emo = Future(), Future()
                with mock.patch.object(type(app.host.view), "attachment_text",
                                       lambda _s, _u, f=fut: f, create=True), \
                        mock.patch.object(type(app.core), "emoji_all",
                                          lambda _s, f=emo: f, create=True):
                    app.host.show_text_file("https://e.test/a.txt")
                    await pilot.pause(0.1)
                    app.pop_screen()
                    app.push_screen(EmojiScreen())
                    await pilot.pause(0.1)
                    app.pop_screen()
                    await pilot.pause(0.2)
                    end(fut, "words")
                    end(emo, [])
                    await pilot.pause(0.2)
            self.assertTrue(app.is_running)

    async def test_no_connection_for_older_posts(self):
        from concurrent.futures import Future

        from fedtail.frontends.tui.app import FedtailApp
        app = FedtailApp(self.with_a_post())
        async with app.run_test(size=(110, 40)) as pilot:
            await self.wait(pilot, lambda: app.lane and app.query("#posts > PostItem"))
            fut, said = Future(), []
            fut.set_exception(ConnectionError("down"))
            app.show_error = said.append
            with mock.patch.object(type(app.core), "load_older", lambda _s, _l: fut,
                                   create=True), \
                    mock.patch.object(type(app.core), "older_ahead", lambda _s, _l: fut,
                                      create=True):
                await app.action_older()
                await app._older_ahead()
                await app.action_older()
            self.assertEqual(len(said), 2)
            self.assertTrue(app.is_running)

    async def test_an_edit_takes_no_files_and_brackets_are_words(self):
        from fedtail.frontends.tui.app import FedtailApp
        from fedtail.frontends.tui.more import PreviewScreen
        from fedtail.frontends.tui.screens import ComposeScreen, MenuScreen
        app = FedtailApp(self.with_a_post())
        async with app.run_test(size=(110, 40)) as pilot:
            await self.wait(pilot, lambda: app.lane and app.query("#posts > PostItem"))
            entry = app.query("#posts > PostItem").first().entry
            app.push_screen(ComposeScreen(edit=entry, text="words", warning="",
                                          visibility="public"))
            await self.wait(pilot, lambda: app.screen.query("#c-text"))
            ed = app.screen
            ed.attach_files([__file__])
            self.assertEqual(ed.media, [])
            ed.action_extras()
            await self.wait(pilot, lambda: isinstance(app.screen, MenuScreen))
            values = [i[1] for i in app.screen.items if isinstance(i, tuple)]
            self.assertFalse({"attach", "poll", "when"} & {v for v in values
                                                          if isinstance(v, str)})
            app.pop_screen()
            app.pop_screen()
            app.push_screen(ComposeScreen())
            await self.wait(pilot, lambda: app.screen.query("#c-text"))
            app.screen.media = [("a.png", "see [1] and [/b]")]
            app.screen.show_extras()
            app.push_screen(PreviewScreen("see [1] and [/b]", "", False, 1, 0))
            app.notify("a [/b] and [1]")
            await pilot.pause(0.3)
            self.assertTrue(app.is_running)

    async def test_a_screen_closed_while_it_is_built(self):
        """Esc as the editor opened: its on_mount looked for its text box, gone with the
        closing screen, and the whole terminal fell over (30.11); now the closing waits
        for the building to end."""
        import asyncio

        from fedtail.frontends.tui.app import FedtailApp
        from fedtail.frontends.tui.screens import ComposeScreen
        core, _w = self.make()
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.3)
            for _ in range(5):
                app.push_screen(ComposeScreen())
                await asyncio.sleep(0)  # not built yet
                app.pop_screen()
                await pilot.pause(0.05)
            await self.wait(pilot, lambda: len(app.screen_stack) == 1)
        self.assertIsNone(app._exception)

    async def _layout_item(self, how, then):
        """A lane with one post laid out (feed.inline_images) under tui.pictures = how:
        then(pilot, its PostItem)."""
        from concurrent.futures import Future
        from io import BytesIO
        from unittest import mock

        from PIL import Image
        from textual.widgets import ListView

        from fedtail.frontends.tui.app import FedtailApp

        from .test_cov_tui_model import laid_out
        buf = BytesIO()
        Image.new("RGB", (8, 8), (200, 30, 30)).save(buf, "PNG")

        def bytes_of(*_a, **_k):
            f = Future()
            f.set_result(buf.getvalue())
            return f
        core, w = self.make(tui={"pictures": how}, feed={"first_run_mark_read": False})
        w.add(laid_out(status("030", BOB, minute=30, text="before after", vis="public")),
              home=True)
        core.poll_once()
        app = FedtailApp(core)
        with mock.patch("fedtail.core.view.View.media_bytes", side_effect=bytes_of):
            async with app.run_test(size=(120, 40)) as pilot:
                await self.wait(pilot, lambda: app.lane == "home" and
                                len(app.query_one("#posts").children) >= 1)
                await then(pilot, app.query_one("#posts", ListView).children[0])

    async def test_a_layout_puts_the_picture_where_the_author_did(self):
        """A post with a layout (feed.inline_images): the text in order, the picture drawn
        in the place of its line."""
        async def then(pilot, item):
            # the row asked anew: the lane drawn again meanwhile put a new one in its place,
            # and the old one never got its picture (Textual 8, a loaded machine, 14.12)
            row = lambda: pilot.app.query_one("#posts").children[0]  # noqa: E731
            await self.wait(pilot, lambda: row().inline)
            item = row()
            plain = item.composed().plain
            self.assertNotIn("[picture 1", plain)  # drawn instead of its line
            lines = plain.split("\n")
            self.assertGreater(lines.index("after") - lines.index("before"), 2)
        await self._layout_item("blocks", then)

    async def test_a_layout_with_pictures_off_leaves_their_lines(self):
        async def then(pilot, item):
            await pilot.pause(0.3)
            self.assertIn("[picture 1: a lake]", item.composed().plain)
            self.assertEqual(item.inline, {})
        await self._layout_item("off", then)

    async def test_a_lane_is_read_as_it_opens(self):
        """read.mark_read = "on_open": the windows, the page and the phone read a lane as
        it opens; the terminal read only while scrolling (21.11)."""
        from fedtail.frontends.tui.app import FedtailApp, LaneItem
        core, w = self.make(read={"mark_read": "on_open"},
                            feed={"first_run_mark_read": False})
        for i in range(3):
            w.add(status(f"01{i}", BOB, minute=10 + i, text=f"post {i}", vis="public"),
                  home=True)
        core.poll_once()  # there when the lane opens
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))
            ids = [(None, {"id": f"01{i}"}) for i in range(3)]
            await self.wait(pilot, lambda: app.lane == "home" and not core.unread_ids(ids))

    async def test_new_posts_take_the_cursor_to_them(self):
        """feed.on_new = "jump_to_newest": the terminal goes to the newest end when new
        posts come, as the windows (it stood: 21.11)."""
        from textual.widgets import ListView

        from fedtail.frontends.tui.app import FedtailApp
        core, w = self.make(feed={"on_new": "jump_to_newest", "first_run_mark_read": False,
                                  "order": "oldest_first"})
        for i in range(3):
            w.add(status(f"02{i}", BOB, minute=20 + i, text=f"old {i}", vis="public"),
                  home=True)
        core.poll_once()
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.wait(pilot, lambda: app.lane == "home" and
                            len(app.query_one("#posts").children) >= 3)
            posts = app.query_one("#posts", ListView)
            posts.index = 0
            await pilot.pause(0.2)
            w.add(status("029", BOB, minute=29, text="the newest", vis="public"), home=True)
            core.poll_once()
            await self.wait(pilot, lambda: getattr(posts.highlighted_child, "key", None)
                            == "029")

    async def test_home_end_and_pages_move_the_cursor(self):
        """End took the view to the lane's end and left the cursor where it was: the next
        j went on from the old post (a tester, 01.12). Home, End, PgUp and PgDn move it."""
        from fedtail.frontends.tui.app import FedtailApp, PostList
        core, w = self.make(feed={"first_run_mark_read": False, "order": "oldest_first",
                                  "page_size": 40})
        for i in range(30):
            w.add(status(f"1{i:02}", BOB, minute=i, text=f"post {i}", vis="public"),
                  home=True)
        core.poll_once()
        app = FedtailApp(core)
        async with app.run_test(size=(120, 30)) as pilot:
            await self.wait(pilot, lambda: app.lane == "home" and
                            len(app.query_one("#posts").children) >= 30)
            await pilot.pause(0.3)
            posts = app.query_one("#posts", PostList)
            posts.focus()
            posts.index = 0
            enabled = [i for i, x in enumerate(posts.children) if not x.disabled]
            await pilot.press("end")
            await pilot.pause(0.1)
            self.assertEqual(posts.index, enabled[-1])
            self.assertEqual(posts.scroll_y, posts.max_scroll_y)
            # tui.cursor = "bar": a bar at its side, the words not made bold in one colour
            lit = posts.highlighted_child.styles
            self.assertFalse(lit.text_style.bold)
            self.assertEqual(lit.border_left[0], "tall")
            await pilot.press("home")
            await pilot.pause(0.1)
            self.assertEqual(posts.index, enabled[0])
            await pilot.press("pagedown")
            await pilot.pause(0.1)
            down = posts.index
            self.assertGreater(down, enabled[1])  # more than one post
            self.assertFalse(posts.children[down].disabled)
            await pilot.press("pageup")
            await pilot.pause(0.1)
            self.assertLess(posts.index, down)

    async def test_lanes_posts_keys_and_commands(self):
        from textual.widgets import Input, ListView

        from fedtail.frontends.tui.app import FedtailApp, LaneItem, PostItem, ThreadScreen
        core, w = self.make(read={"mark_read": "on_scroll"})
        mine = w.add(status("001", ME, minute=1, text="my post", vis="public"), home=True)
        w.add(status("002", BOB, mine["id"], "ME", minute=2, text="a reply to me"),
              home=True, mention=True)
        w.add(status("003", BOB, minute=3, text="something else", vis="public"), home=True)
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))
            await self.wait(pilot, lambda: app.lane is not None and
                            len(app.query_one("#posts").children) >= 2)
            posts = app.query_one("#posts", ListView)
            # posts, and "new below" where reading stood (Textual 8 draws it by the time
            # this looks; 2.x a moment later)
            from fedtail.frontends.common.lane import SEPARATOR
            self.assertTrue(all(isinstance(i, PostItem) or getattr(i, "key", None) == SEPARATOR
                                for i in posts.children))
            # j / k move, and reading on the way marks read (read.mark_read = on_scroll);
            # the lane settled first ("new below" may come a moment later: 1 of 4 runs)
            await pilot.pause(0.5)
            posts.focus()
            posts.index = 0
            await pilot.press("j")  # the next post — over "new below", if it stands between
            await pilot.pause(0.1)
            # counted after the move: "new below" may have come in meanwhile (2.x)
            kids = list(posts.children)
            second = next(i for i, x in enumerate(kids) if i > 0 and isinstance(x, PostItem))
            self.assertEqual(posts.index, second)
            seen = posts.highlighted_child.entry.id
            self.assertNotIn(seen, core.unread_ids([(None, {"id": seen})]))
            await pilot.press("k")
            await pilot.pause(0.1)
            self.assertEqual(posts.index, 0)

            # f likes the post under the cursor
            await pilot.press("f")
            target = posts.highlighted_child.entry.id
            await self.wait(pilot, lambda: w.statuses[target].get("favourited"))

            # r puts "#alias " in the command line; Enter sends the reply
            await pilot.press("r")
            cmd = app.query_one("#cmd", Input)
            self.assertTrue(cmd.has_focus)
            self.assertTrue(cmd.value.startswith("#"))
            before = len(w.posted)
            await pilot.press(*"thanks")
            await pilot.press("enter")
            await self.wait(pilot, lambda: len(w.posted) == before + 1)
            self.assertIn("thanks", w.posted[-1][0])
            self.assertEqual(w.posted[-1][2], target)

            # Enter on a post: its thread; Esc: back
            posts.focus()
            await pilot.press("enter")
            await self.wait(pilot, lambda: isinstance(app.screen, ThreadScreen))
            await self.wait(pilot, lambda: len(app.screen.query_one("#posts").children) >= 1)
            await pilot.press("escape")
            await self.wait(pilot, lambda: not isinstance(app.screen, ThreadScreen))

            # p: the author's profile, with their posts; F follows
            from fedtail.frontends.tui.app import ProfileScreen
            posts.focus()
            posts.index = [getattr(i, "entry", None) and i.entry.id
                           for i in posts.children].index("003")
            await pilot.press("p")
            await self.wait(pilot, lambda: isinstance(app.screen, ProfileScreen))
            await self.wait(pilot, lambda: len(app.screen.query_one("#posts").children) >= 1)
            await pilot.press("F")
            await self.wait(pilot, lambda: "B" in w.following)
            await pilot.press("escape")
            await self.wait(pilot, lambda: not isinstance(app.screen, ProfileScreen))

            # another lane from the list
            names = app._lane_names()  # the lanes, the section headings left out
            self.assertIn("replies", names)
            await app.select_lane("replies")
            await self.wait(pilot, lambda: any("a reply to me" in i.entry.text
                                               for i in app.query_one("#posts").children))

            # x: the whole lane read
            await pilot.press("x")
            await self.wait(pilot, lambda: core.unread_count("replies") == 0)

            # a bad command says so, a plain line is a post
            cmd.focus()
            cmd.value = "#zzz9 hi"
            await pilot.press("enter")
            await pilot.pause(0.2)
            self.assertEqual(cmd.value, "#zzz9 hi")  # not sent, kept for fixing
            cmd.value = "hello from the terminal"
            before = len(w.posted)
            await pilot.press("enter")
            await self.wait(pilot, lambda: len(w.posted) == before + 1)
            await pilot.press("escape")
            await pilot.press("q")

    async def test_the_command_line_by_ui_command_line(self):
        """ui.command_line off (the default): no line; ":" shows and focuses it, Esc hides
        it, Enter on a command hides it too. On: it is always there."""
        from textual.widgets import Input

        from fedtail.frontends.tui.app import FedtailApp
        for always in (False, True):
            core, w = self.make()
            core.cfg["ui"]["command_line"] = always
            w.add(status("001", BOB, minute=1, text="open", vis="public"), home=True)
            app = FedtailApp(core)
            async with app.run_test(size=(120, 40)) as pilot:
                core.poll_once()
                await pilot.pause(0.3)
                cmd = app.query_one("#cmd", Input)
                self.assertEqual(cmd.display, always)
                if always:
                    await pilot.press("q")
                    continue
                await pilot.press("colon")
                self.assertTrue(cmd.display)
                self.assertTrue(cmd.has_focus)
                await pilot.press("escape")
                self.assertFalse(cmd.display)
                await pilot.press("colon")
                await pilot.press("enter")  # nothing typed: done
                await pilot.pause(0.3)
                self.assertFalse(cmd.display)
                await pilot.press("q")

    async def test_the_lanes_info_line_and_the_numbers_by_the_options(self):
        """ui.lane_tools without "info": the line over the lane is not drawn (the title
        of tv's window stays); ui.sidebar_parts without "counts": no numbers by the
        lanes. With both there, the line says the title and the numbers show."""
        from textual.widgets import Static

        from fedtail.frontends.tui.app import FedtailApp, LaneItem
        for tools, parts in ((["info"], ["counts"]), ([], [])):
            core, w = self.make(read={"mark_read": "manual"},
                                feed={"first_run_mark_read": False})
            core.cfg["ui"]["lane_tools"] = tools
            core.cfg["ui"]["sidebar_parts"] = parts
            for i in range(2):
                w.add(status(f"02{i}", BOB, minute=10 + i, text=f"post {i}", vis="public"),
                      home=True)
            core.poll_once()
            app = FedtailApp(core)
            async with app.run_test(size=(120, 40)) as pilot:
                await self.wait(pilot, lambda app=app: app.lane == "home" and any(
                    isinstance(i, LaneItem) and i.lane == "home"
                    for i in app.query_one("#lanes").children))
                await pilot.pause(0.5)
                title = app.query_one("#title", Static)
                home = next(i for i in app.query_one("#lanes").children
                            if isinstance(i, LaneItem) and i.lane == "home")
                digits = any(c.isdigit() for c in home.label.render().plain)
                self.assertEqual(title.display, bool(tools))
                self.assertEqual(digits, bool(parts))
                await pilot.press("q")

    async def test_the_editor_leaves_out_its_parts_and_the_counter_follows_its_mode(self):
        """post.editor_parts = []: no title line, no ☺ / drafts buttons, no who-sees-it or
        language (they stay in the page as hidden holders of the value), no tips; the text
        stays. post.char_counter: "near" shows the count from 80 % of the limit, "off"
        never, but a text over the limit is told in the same place."""
        from textual.widgets import Button, Input, Select, Static

        from fedtail.frontends.tui.app import FedtailApp
        from fedtail.frontends.tui.screens import ComposeScreen, PostText
        core, _w = self.make()
        core.cfg["post"]["editor_parts"] = []
        core.cfg["post"]["char_counter"] = "near"
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.wait(pilot, lambda: app.lane == "home")
            await pilot.press("w")
            await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
            scr = app.screen
            self.assertEqual(len(scr.query("#c-title")), 0)
            self.assertEqual(len(scr.query("#c-emoji")), 0)
            self.assertEqual(len(scr.query("#c-drafts")), 0)
            self.assertFalse(scr.query_one("#c-vis", Select).display)
            self.assertFalse(scr.query_one("#c-lang", Input).display)
            self.assertTrue(scr.query_one("#c-text", PostText).display)
            limit = int(getattr(core.caps, "max_characters", 500) or 500)
            text = scr.query_one("#c-text", PostText)
            count = scr.query_one("#c-count", Static)
            text.load_text("x" * (limit // 10))
            scr.show_count()
            self.assertEqual(str(count.render()).strip(), "")
            text.load_text("x" * (limit * 85 // 100))
            scr.show_count()
            self.assertIn(f"/ {limit}", str(count.render()))
            core.cfg["post"]["char_counter"] = "off"
            scr.show_count()
            self.assertEqual(str(count.render()).strip(), "")
            text.load_text("x" * (limit * 110 // 100))
            scr.show_count()
            self.assertNotIn(f"/ {limit}", str(count.render()))
            self.assertIn(str(limit), str(count.render()))  # told, in words
            self.assertTrue(all(isinstance(b, Button) for b in scr.query("#c-pics")))
            await pilot.press("escape")
            core.cfg["post"]["editor_parts"] = list(config.EDITOR_PARTS)
            core.cfg["post"]["char_counter"] = "always"
            await self.wait(pilot, lambda: not isinstance(app.screen, ComposeScreen))
            await pilot.press("w")
            await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
            scr = app.screen
            self.assertEqual(len(scr.query("#c-title")), 1)
            self.assertEqual(len(scr.query("#c-emoji")), 1)
            self.assertTrue(scr.query_one("#c-vis", Select).display)
            self.assertTrue(scr.query_one("#c-lang", Input).display)
            await pilot.press("escape")
            await pilot.press("q")

    async def test_private_thread_frames_none(self):
        """The thread screen marks a private message as the lanes do (a frame), and none
        in a thread of private messages only (model.only_private)."""
        from textual.widgets import ListView

        from fedtail.frontends.tui.app import FedtailApp, ThreadScreen
        core, w = self.make()
        core.cfg["ui"]["direct_highlight"] = "frame"
        w.add(status("001", BOB, minute=1, text="open", vis="public"), home=True)
        w.add(status("002", ME, "001", "B", minute=2, text="dm", vis="direct"))
        w.add(status("010", BOB, minute=10, text="psst", vis="direct"), mention=True)
        w.add(status("011", ME, "010", "B", minute=11, text="ok", vis="direct"))
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            for sid, framed in (("002", ["002"]), ("011", [])):
                screen = ThreadScreen(sid)
                app.push_screen(screen)
                # this very screen, its two posts in (a slow runner: 12.11)
                await self.wait(pilot, lambda s=screen: app.screen is s and
                                len(s.query_one("#posts", ListView).children) == 2,
                                timeout=30)
                items = app.screen.query_one("#posts", ListView).children
                self.assertEqual([i.key for i in items if i.has_class("dm-frame")], framed)
                app.pop_screen()
                await pilot.pause(0.1)
            await pilot.press("q")

    async def test_a_thread_loaded_twice_at_once_is_drawn_once(self):
        """A thread loaded again while its first load was still being drawn (a post
        changed, a reply came: load() again) — the two fills went in turns over their
        awaits, both cleared, both added: every post twice (CI, 25.11)."""
        import asyncio

        from textual.widgets import ListView

        from fedtail.frontends.tui.app import FedtailApp, ThreadScreen
        core, w = self.make()
        w.add(status("001", BOB, minute=1, text="open", vis="public"), home=True)
        w.add(status("002", ME, "001", "B", minute=2, text="reply"))
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            screen = ThreadScreen("002")
            app.push_screen(screen)
            # once on CI (13.12) the thread never came in 30 s: the message says where
            # it stood — the screen on top, what it holds, what the core's thread says
            await self.wait(pilot, lambda: app.screen is screen and
                            len(screen.query_one("#posts", ListView).children) == 2,
                            timeout=30, why=lambda: (
                                f"screen {app.screen!r}, attached {screen.is_attached}, "
                                f"rows {len(screen.query('#posts ListItem'))}, "
                                f"nodes {getattr(screen, 'nodes', None)!r}, "
                                f"core.thread: {_outcome(core.thread('002'))}, "
                                f"said: {[n.message for n in app._notifications]}"))
            nodes = list(screen.nodes)
            await asyncio.gather(screen.fill(nodes), screen.fill(nodes))
            await pilot.pause(0.1)
            self.assertEqual(
                [i.key for i in screen.query_one("#posts", ListView).children],
                ["001", "002"])
            await pilot.press("q")

    async def test_a_threads_new_comments_stay_lit(self):
        """25.11: the comments new as a thread opened stay lit (the row's "fresh") while
        it is open, read or not; threads.highlight_new off — not."""
        from textual.widgets import ListView

        from fedtail.frontends.tui.app import FedtailApp, ThreadScreen
        core, w = self.make()
        w.add(status("710", BOB, minute=1, text="root", vis="public"), home=True)
        for i in (1, 2):
            w.add(status(f"71{i}", BOB, "710", "B", minute=1 + i, text=f"c{i}"))
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            core.mark_read(["710", "711"])
            screen = ThreadScreen("710")
            app.push_screen(screen)
            await self.wait(pilot, lambda: app.screen is screen and
                            len(screen.query_one("#posts", ListView).children) == 3,
                            timeout=30)
            lit = lambda: {c.key for c in screen.query_one("#posts", ListView).children  # noqa: E731
                           if c.has_class("fresh")}
            self.assertEqual(lit(), {"712"})
            core.mark_read(["712"])
            await screen.fill(app.core.thread("710").result())
            await pilot.pause()
            self.assertEqual(lit(), {"712"})  # read since: lit till the thread closes
            core.cfg["feed"]["highlight_new"] = False
            await screen.fill(app.core.thread("710").result())
            await pilot.pause()
            self.assertEqual(lit(), set())

    async def test_key_hints_off_no_footer_anywhere(self):
        """tui.key_hints = false: no Footer on the lane, a thread or the editor (and so no
        palette hint); on, each has one. The ≡ menu key stays bound."""
        await self.footers(True)
        await self.footers(False)

    async def footers(self, hints):
        from textual.widgets import Footer

        from fedtail.frontends.tui.app import FedtailApp, ThreadScreen
        from fedtail.frontends.tui.screens import ComposeScreen
        core, w = self.make(tui={"key_hints": hints})
        w.add(status("700", BOB, minute=1, text="root", vis="public"), home=True)
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            await self.wait(pilot, lambda: app.lane == "home")
            self.assertEqual(len(app.screen.query(Footer)), 1 if hints else 0)
            self.assertTrue(any(b.action == "main_menu" for bs in
                                app._bindings.key_to_bindings.values() for b in bs))
            thread = ThreadScreen("700")
            app.push_screen(thread)
            await self.wait(pilot, lambda: app.screen is thread)
            await pilot.pause(0.1)
            self.assertEqual(len(thread.query(Footer)), 1 if hints else 0)
            await pilot.press("escape")
            await self.wait(pilot, lambda: not isinstance(app.screen, ThreadScreen))
            await pilot.press("w")
            await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
            self.assertEqual(len(app.screen.query(Footer)), 1 if hints else 0)

    async def test_thread_keys(self):
        """] / [ the next / previous top comment, - folds the branch and shows it again —
        pressed, as in Qt (common/postkeys); the terminal had no - (23.11)."""
        from textual.widgets import ListView

        from fedtail.frontends.tui.app import FedtailApp, ThreadScreen
        core, w = self.make()
        w.add(status("700", BOB, minute=1, text="root", vis="public"), home=True)
        for i, parent in ((1, "700"), (2, "700"), (3, "701"), (4, "700")):
            w.add(status(f"70{i}", BOB, parent, "B", minute=1 + i, text=f"c{i}"))
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            screen = ThreadScreen("700")
            app.push_screen(screen)
            await self.wait(pilot, lambda: app.screen is screen and
                            len(screen.query_one("#posts", ListView).children) == 5,
                            timeout=30)
            lv = screen.query_one("#posts", ListView)
            lv.index = 0
            at = lambda: lv.children[lv.index].key  # noqa: E731
            await pilot.press("right_square_bracket")
            self.assertEqual(at(), "701")
            await pilot.press("right_square_bracket")
            self.assertEqual(at(), "702")  # 703 (under 701) stepped over
            await pilot.press("left_square_bracket")
            self.assertEqual(at(), "701")
            deep = next(i for i in lv.children if i.key == "703")
            await pilot.press("minus")
            self.assertFalse(deep.display)
            await pilot.press("j")
            self.assertEqual(at(), "702")  # the folded one stepped over
            await pilot.press("k", "minus")
            self.assertTrue(deep.display)
            # folded, the thread drawn anew (it grew): the branch stays folded, the new
            # reply in it; N into the branch shows it again (it unfolded all, 24.11)
            await pilot.press("minus")
            w.add(status("705", BOB, "701", "B", minute=9, text="c5"))
            await screen.fill(app.core.thread("700").result(30))
            await pilot.pause()
            shown = {i.key: i.display for i in lv.children}
            self.assertEqual((shown["703"], shown["705"], shown["702"]),
                             (False, False, True))
            self.assertEqual(at(), "701")
            screen.new = {"705"}
            await pilot.press("N")
            await pilot.pause()
            self.assertEqual(at(), "705")
            self.assertTrue(all(i.display for i in lv.children))
            # threads.remember_folded: the branch folded is folded in the thread opened
            # again; off (the default) the thread opens whole
            async def again():
                # read first, as on screen: an unread comment inside the folded branch
                # would open the thread at it, the branch shown (a slow runner, 24.11)
                now = app.screen
                await self.wait(pilot, lambda: not app.core.unread([n.post for n in now.nodes]),
                                timeout=30)
                await pilot.press("q")
                s = ThreadScreen("700")
                app.push_screen(s)
                await self.wait(pilot, lambda: app.screen is s and
                                len(s.query_one("#posts", ListView).children) == 6,
                                timeout=30)
                return s.query_one("#posts", ListView)

            async def on_701(lv):
                # the cursor there for sure, twice in a row: a late redraw of the thread
                # put it back on the root (a slow runner, 24.11)
                seen = []

                def there():
                    if getattr(lv.highlighted_child, "key", None) != "701":
                        lv.index = 1
                        seen.clear()
                        return False
                    seen.append(1)
                    return len(seen) >= 3
                await self.wait(pilot, there, timeout=30)
            await on_701(lv)
            await pilot.press("minus")
            lv = await again()
            self.assertTrue(all(i.display for i in lv.children))
            core.cfg["feed"]["remember_folded"] = True
            await on_701(lv)
            await pilot.press("minus")
            lv = await again()
            # folded once drawn: the rows come a moment before their folding (Windows' CI)
            await self.wait(pilot, lambda: [i.key for i in lv.children if not i.display]
                            == ["703", "705"], timeout=30)
            await pilot.press("q")

    async def test_thread_to_the_next_new_one(self):
        """NOTES/15, as the windows': N goes to the next comment new as the thread
        opened (the screen reads it whole at once), after the cursor."""
        from textual.widgets import ListView

        from fedtail.frontends.tui.app import FedtailApp, ThreadScreen
        core, w = self.make()
        w.add(status("700", BOB, minute=1, text="root", vis="public"), home=True)
        for i, parent in ((1, "700"), (2, "700"), (3, "701"), (4, "700")):
            w.add(status(f"70{i}", BOB, parent, "B", minute=1 + i, text=f"c{i}"))
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            core.mark_read(["701", "704"])  # 702, 703 new
            screen = ThreadScreen("700")
            app.push_screen(screen)
            await self.wait(pilot, lambda: app.screen is screen and
                            len(screen.query_one("#posts", ListView).children) == 5,
                            timeout=30)
            lv = screen.query_one("#posts", ListView)
            order = [i.key for i in lv.children]
            new = [k for k in order if k in ("702", "703")]
            lv.index = 0
            await pilot.pause(0.1)
            await pilot.press("N")
            await self.wait(pilot, lambda: lv.highlighted_child.key == new[0])
            await pilot.press("N")
            await self.wait(pilot, lambda: lv.highlighted_child.key == new[1])
            app.pop_screen()
            await pilot.press("q")

    async def test_a_lane_chosen_while_connecting_stays(self):
        """CI 18.11: a lane chosen once the sidebar is there, before connecting is done —
        the curtain (ui.start_lane = "none") drawn after it cleared it: Home stood empty."""
        from textual.widgets import ListView

        from fedtail.frontends.tui.app import FedtailApp, PostItem
        core, w = self.make(ui={"start_lane": "none"})
        w.add(status("001", BOB, minute=1, text="first", vis="public"), home=True)
        core.connect().result(timeout=10)
        core.poll_once()
        from unittest import mock
        real = FedtailApp.connected

        async def connected(self, me):  # the lane chosen in the middle of it
            await self.fill_lanes()
            await self.select_lane("home")
            await real(self, me)
        # no polling: its news would draw the lane again over the curtain and hide it
        with mock.patch.object(FedtailApp, "connected", connected), \
                mock.patch.object(core, "start_polling", lambda: None):
            app = FedtailApp(core)
            async with app.run_test(size=(120, 40)) as pilot:
                await self.wait(pilot, lambda: app.lane == "home" and any(
                    isinstance(x, PostItem)
                    for x in app.query_one("#posts", ListView).children), timeout=30)
                await pilot.pause(0.3)
                self.assertTrue(any(isinstance(x, PostItem)
                                    for x in app.query_one("#posts", ListView).children))
                await pilot.press("q")

    async def test_new_posts_while_another_screen_is_on_top(self):
        """A poll lands while a thread is open (or the composer, after sending): the
        lanes live on the main screen, and the update must find them there."""
        from textual.widgets import ListView

        from fedtail.frontends.tui.app import FedtailApp, LaneItem, ThreadScreen
        core, w = self.make()
        w.add(status("001", BOB, minute=1, text="first", vis="public"), home=True)
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            await self.wait(pilot, lambda: app.lane is not None and
                            len(app.query_one("#posts").children) >= 1)
            main = app.screen
            posts = app.query_one("#posts", ListView)
            posts.focus()
            posts.index = 0
            await pilot.pause(0.1)
            await pilot.press("enter")
            await self.wait(pilot, lambda: isinstance(app.screen, ThreadScreen))
            # a new lane appears (a fresh list) and the open lane gets a post
            w.add(status("002", BOB, minute=2, text="second", vis="public"), home=True)
            before = len(main.query_one("#posts", ListView).children)
            await pilot.pause(0.1)
            core.poll_once()
            await self.wait(pilot, lambda: len(main.query_one("#posts", ListView).children)
                            > before)
            self.assertTrue(any(isinstance(i, LaneItem)
                                for i in main.query_one("#lanes", ListView).children))
            await pilot.press("escape")
            await pilot.press("q")

    async def test_lane_keys_profile_activity_requests(self):
        """[ / ] and digits switch lanes, h / j / l walk the lane list; the profile's
        header stays on screen; Activity and Requests have rows; v opens pictures."""
        from textual.widgets import ListView, Static

        from fedtail.frontends.tui.app import (
            EventItem,
            FedtailApp,
            PictureScreen,
            ProfileScreen,
        )
        core, w = self.make(lanes={"enabled": ["home", "replies", "activity", "requests"]})
        mine = w.add(status("001", ME, minute=1, text="my post", vis="public"), home=True)
        shy = dict(fakes.acct("L", "shy@social.example"), locked=True,
                   created_at="2020-05-01T10:00:00.000Z")
        pic = status("003", shy, minute=3, text="look", vis="public")
        pic["media_attachments"] = [{"id": "m1", "type": "image",
                                     "url": "https://example.test/m1.png",
                                     "preview_url": "https://example.test/m1s.png"}]
        pic["pinned"] = True
        w.add(pic, home=True)
        w.featured["L"] = {"tags": [{"name": "cats", "statuses_count": 7}]}
        w.familiar["L"] = [BOB]
        w.act("a0", "follow", BOB, minute=1)  # history: the first fetch is seen
        app = FedtailApp(core)

        def no_network(url, elsewhere=""):  # the pictures: not fetched from example.test
            from concurrent.futures import Future
            f = Future()
            f.set_exception(OSError("no network in tests"))
            return f
        app.core.media_bytes = no_network

        def software(host):  # what their server runs: asked for the profile's own host
            from concurrent.futures import Future
            f = Future()
            f.set_result("GoToSocial 0.17" if host == "example.test" else "")
            return f
        app.core.server_software = software
        asked = []

        def from_origin(acc, cursor, have, resolve=False):  # their own server's posts
            from concurrent.futures import Future
            asked.append((acc.handle, cursor))
            f = Future()
            f.set_result(([], None))  # (nothing further back there either)
            return f
        app.core.older_from_origin = from_origin
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            w.act("a1", "favourite", BOB, st=mine, minute=5)
            w.requests.append(fakes.acct("Q", "quinn@example.org"))
            core.poll_once()
            await self.wait(pilot, lambda: app.lane is not None)
            # the first rounds drawn before a key comes (under a loaded machine a key
            # pressed mid-redraw went to the lane being replaced)
            await self.wait(pilot, lambda: not getattr(app, "_redraw_pending", False))
            await pilot.pause(0.3)
            names = app._lane_names()
            first = app.lane
            await pilot.press("right_square_bracket")
            await self.wait(pilot, lambda: app.lane == names[(names.index(first) + 1)
                                                              % len(names)])
            await pilot.press("1")
            await self.wait(pilot, lambda: app.lane == names[0])
            await pilot.press("h")
            lanes = app.query_one("#lanes", ListView)
            self.assertTrue(lanes.has_focus)
            before = lanes.index
            await pilot.press("j")
            await pilot.pause(0.1)
            self.assertEqual(lanes.index, before + 1)
            while not hasattr(lanes.highlighted_child, "lane"):  # a section's heading
                await pilot.press("j")
                await pilot.pause(0.05)
            target = lanes.highlighted_child.lane
            await pilot.press("l")
            await self.wait(pilot, lambda: app.lane == target)

            await app.select_lane("activity")  # a lane like any other, its rows events
            await self.wait(pilot, lambda: any(isinstance(i, EventItem)
                                               for i in app.query_one("#posts").children))
            await app.select_lane("requests")
            await self.wait(pilot, lambda: any(isinstance(i, EventItem) and i.parts.answers
                                               for i in app.query_one("#posts").children))
            posts = app.query_one("#posts", ListView)
            posts.focus()
            posts.index = 0
            await pilot.press("a")  # the request's "approve"
            await self.wait(pilot, lambda: not w.requests)

            await app.select_lane("home")
            await self.wait(pilot, lambda: len(app.query_one("#posts").children) >= 2)
            posts = app.query_one("#posts", ListView)
            posts.focus()
            posts.index = [getattr(i, "entry", None) and i.entry.id
                           for i in posts.children].index("003")
            await pilot.press("p")
            await self.wait(pilot, lambda: isinstance(app.screen, ProfileScreen))
            await self.wait(pilot, lambda: len(app.screen.query_one("#posts").children) >= 1)
            await pilot.pause(0.2)
            title = app.screen.query_one("#title", Static)
            self.assertEqual(title.region.y, 0)  # the header is still at the top
            self.assertGreater(title.region.height, 0)
            # the line about the person, the windows' and the page's (common/profile
            # .meta): locked, here since, what their server runs — the terminal said
            # only the counts (24.11)
            await self.wait(pilot, lambda: getattr(app.screen, "software", ""))
            about = str(app.screen.query_one("#about", Static).render())
            self.assertIn(i18n._("acc_locked"), about)
            self.assertIn("01.05.2020", about)
            self.assertIn("GoToSocial 0.17", about)
            # and what else a profile says there: whom of mine follows them, the tags
            # they put forward; their pinned post on top, marked, once
            await self.wait(pilot, lambda: "#cats" in str(
                app.screen.query_one("#about", Static).render()))
            about = str(app.screen.query_one("#about", Static).render())
            self.assertIn("@bob@social.example", about)
            rows = app.screen.query_one("#posts").children
            await self.wait(pilot, lambda: app.screen.pinned)
            await pilot.pause(0.2)
            rows = list(app.screen.query_one("#posts").children)
            self.assertEqual([r.entry.id for r in rows].count("003"), 1)
            self.assertEqual(rows[0].entry.id, "003")
            self.assertIn(i18n._("pinned"), str(rows[0].query_one(Static).render()))
            # M — more: my server has no older page, so their own server is asked
            # (feed.remote_profiles), once; then there is nothing further back
            await pilot.press("M")
            await self.wait(pilot, lambda: app.screen._older == "end")
            self.assertEqual(asked, [("shy@social.example", None)])
            await pilot.press("M")
            await pilot.pause(0.2)
            self.assertEqual(len(asked), 1)
            await pilot.press("escape")
            await self.wait(pilot, lambda: not isinstance(app.screen, ProfileScreen))
            await pilot.press("v")
            await self.wait(pilot, lambda: isinstance(app.screen, PictureScreen))
            await pilot.press("escape")
            await pilot.press("q")

    async def test_login_screen_without_token(self):
        from fedtail.core import auth
        from fedtail.frontends.tui.app import FedtailApp, LoginScreen
        core, _w = self.make()
        auth.forget(core.paths.auth_file)
        core.auth = None
        app = FedtailApp(core)
        async with app.run_test(size=(100, 30)) as pilot:
            await self.wait(pilot, lambda: isinstance(app.screen, LoginScreen))
            await pilot.press("escape")


    async def test_a_post_deleted_by_command_goes_from_the_screen(self):
        """D #id twice: the post deleted, and its row gone (it stayed till a redraw)."""
        from textual.widgets import Input

        from fedtail.frontends.tui.app import FedtailApp, LaneItem, PostItem
        core, w = self.make()
        w.add(status("001", ME, minute=1, vis="public", text="oops"), home=True)
        w.add(status("002", BOB, minute=2, vis="public"), home=True)
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))

            def shown():
                return {getattr(getattr(i, "entry", None), "id", None)
                        for i in app.query_one("#posts").children if isinstance(i, PostItem)}
            await self.wait(pilot, lambda: "001" in shown())
            alias = core.short_ids([core.store.get_status("001")])["001"]
            cmd = app.query_one("#cmd", Input)
            for _ in range(2):  # asked first, then done
                cmd.focus()
                cmd.value = f"D #{alias}"
                await pilot.press("enter")
                await pilot.pause(0.2)
            await self.wait(pilot, lambda: "001" not in w.statuses)
            await self.wait(pilot, lambda: "001" not in shown())

    async def test_the_terminals_title_says_the_unread_number(self):
        """The windows put the unread number on the tray icon, the page into its tab;
        the terminal showed it nowhere (23.11): its window's title says "(N) FedTail" for
        the lanes window.icon_count chose, written by the terminal's own escape."""
        from fedtail.frontends.tui.app import FedtailApp, LaneItem
        core, w = self.make()
        core.cfg["ui"]["icon_count"] = ["all"]  # (the default counts the personal lanes)
        for i in range(1, 4):
            w.add(status(f"00{i}", BOB, minute=i, vis="public"), home=True)
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            wrote = []
            write = app._driver.write
            app._driver.write = lambda data: (wrote.append(data), write(data))[1]
            core.poll_once()
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))
            from fedtail.frontends.common import sidebar

            def total():  # counted anew each look: the lanes are still being counted
                names = [i.lane for i in app.query_one("#lanes").children
                         if isinstance(i, LaneItem)]
                return sidebar.icon_total(app.core, core.cfg, sidebar.counts(app.core, names))
            await self.wait(pilot, lambda: total() > 0 and
                            app.window_title == f"({total()}) FedTail")
            # said to the terminal by its escape (anew: a busy start may have said it
            # before the writes were watched)
            title, app.window_title = app.window_title, None
            app.update_lane_counts()
            self.assertIn(f"\x1b]2;{title}\x07", wrote)
            core.cfg["ui"]["icon_count"] = []  # nothing chosen: no number
            app.update_lane_counts()
            self.assertEqual(app.window_title, "FedTail")

    async def test_the_keys_are_the_configs(self):
        """[keys] and tui.keys: reply on a key of one's own, the command line on another
        — pressed, not called; the letters written in the screens no longer do it."""
        from textual.widgets import Input, ListView

        from fedtail.frontends.tui.app import FedtailApp, LaneItem, PostItem
        core, w = self.make()
        core.cfg["keys"]["reply"] = "a"
        core.cfg["tui"]["keys"] = ["command = g"]
        w.add(status("001", BOB, minute=1, vis="public", text="hello"), home=True)
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))
            await self.wait(pilot, lambda: any(isinstance(i, PostItem)
                                               for i in app.query_one("#posts").children))
            posts = app.query_one("#posts", ListView)
            cmd = app.query_one("#cmd", Input)
            posts.focus()
            posts.index = next(i for i, x in enumerate(posts.children)
                               if isinstance(x, PostItem))
            await pilot.pause(0.2)
            await pilot.press("r")  # the letter written in the screen: no longer reply
            await pilot.pause(0.1)
            self.assertFalse(cmd.has_focus)
            await pilot.press("a")
            await self.wait(pilot, lambda: cmd.has_focus)
            self.assertTrue(cmd.value.startswith("#"))
            cmd.value = ""
            posts.focus()
            await pilot.pause(0.1)
            await pilot.press("g")
            await self.wait(pilot, lambda: cmd.has_focus)

    async def test_up_and_down_walk_the_lines_run_before(self):
        """↑ ↓ in the command line, the windows' (Qt and GTK alone had it, 23.11): typed
        and run by the keys, as a person does."""
        from textual.widgets import Input

        from fedtail.frontends.tui.app import FedtailApp, LaneItem, PostItem
        core, w = self.make()
        w.add(status("001", BOB, minute=1, vis="public"), home=True)
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))
            # the lane filled first: filled later, it took the focus mid-line and "1"
            # switched lanes (CI 26.11, Python 3.13 twice running)
            await self.wait(pilot, lambda: any(isinstance(i, PostItem)
                                               for i in app.query_one("#posts").children))
            await pilot.pause(0.2)
            cmd = app.query_one("#cmd", Input)
            for line in ("#zzz1 one", "#zzz2 two"):
                cmd.focus()
                cmd.value = ""
                await pilot.press(*line.replace(" ", "\x00").split("\x00")[0], "space",
                                  *line.split(" ")[1])
                await pilot.press("enter")
                # the line taken and its answer come: typing on before it, the answer
                # cleared the next line mid-word (a slow runner, 24.11)
                await self.wait(pilot, lambda ln=line: app.cmd_history.lines[-1:] == [ln]
                                and not cmd.disabled)
                cmd.value = ""
            cmd.focus()
            await pilot.press("up")
            self.assertEqual(cmd.value, "#zzz2 two")
            await pilot.press("up")
            self.assertEqual(cmd.value, "#zzz1 one")
            await pilot.press("down")
            self.assertEqual(cmd.value, "#zzz2 two")
            await pilot.press("down")
            self.assertEqual(cmd.value, "")  # past the last: an empty line again

    async def test_the_editor_keeps_its_draft_while_typing(self):
        """post.drafts_autosave: what is typed is kept a moment after the last key, not
        only on Esc — an SSH dropped lost it (21.11)."""
        from fedtail.frontends.tui.app import FedtailApp, LaneItem
        from fedtail.frontends.tui.screens import ComposeScreen
        core, w = self.make()
        w.add(status("001", BOB, minute=1, vis="public"), home=True)
        core.cfg["post"]["autosave_ms"] = 100
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))
            app.query_one("#posts").focus()
            await pilot.press("w")
            await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
            key = app.screen.key
            await pilot.press(*"half a thought")
            await self.wait(pilot, lambda: (core.get_draft(key) or {}).get(
                "text", "").endswith("half a thought"))

    async def test_files_pasted_as_paths_are_attached(self):
        """A file dropped on a terminal comes as a paste of its path: the editor attaches
        it (Qt and GTK take a pasted or dropped file; here it went into the text, 23.11).
        Words pasted stay words. The paste comes as the terminal sends it — an event."""
        from textual import events
        from textual.widgets import TextArea

        from fedtail.frontends.common.compose import pasted_files
        from fedtail.frontends.tui.app import FedtailApp, LaneItem
        from fedtail.frontends.tui.screens import ComposeScreen
        one, two = self.tmp / "кот 1.png", self.tmp / "b.png"
        for f in (one, two):
            f.write_bytes(b"png")
        # a file manager's "copy": a URI (file:///C:/… on Windows, 24.11's CI)
        self.assertEqual(pasted_files(f"'{one}'\n{two.as_uri()}\n"), [str(one), str(two)])
        self.assertEqual(pasted_files(str(one).replace(" ", "\\ ")), [str(one)])
        for words in ("just words", "/no/such/file.png", f"{one} and more", "b.png", ""):
            self.assertEqual(pasted_files(words), [], words)
        core, w = self.make()
        w.add(status("001", BOB, minute=1, vis="public"), home=True)
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))
            app.query_one("#posts").focus()
            await pilot.press("w")
            await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
            editor = app.screen
            text = editor.query_one("#c-text", TextArea)
            text.focus()
            await pilot.pause(0.1)
            before = text.text  # (a reply: its "@bob " is there)
            app.post_message(events.Paste("pasted words"))  # as the terminal's driver does
            await self.wait(pilot, lambda: text.text.endswith("pasted words"))
            await pilot.pause(0.2)
            self.assertEqual(text.text, before + "pasted words")  # once
            self.assertEqual(editor.media, [])
            app.post_message(events.Paste(f"{one}\n{two}\n"))
            await self.wait(pilot, lambda: len(editor.media) == 2)
            self.assertEqual([m[0] for m in editor.media], [str(one), str(two)])
            self.assertEqual(text.text, before + "pasted words")  # the paths: not text

    async def test_the_editor_follows_its_switches(self):
        """post.cw_field, post.preview, post.schedule: the terminal's editor showed the
        warning's field, Ctrl+R and "Schedule" whatever they said (21.11). Driven by keys."""
        from textual.widgets import Input

        from fedtail.frontends.tui.app import FedtailApp, LaneItem
        from fedtail.frontends.tui.screens import ComposeScreen, MenuScreen
        core, w = self.make(post={"cw_field": False, "preview": False, "schedule": False})
        w.add(status("001", BOB, minute=1, vis="public"), home=True)
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))
            app.query_one("#posts").focus()
            await pilot.press("w")
            await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
            ed = app.screen
            self.assertFalse(ed.query_one("#c-cw", Input).display)  # behind Ctrl+O
            await pilot.press("ctrl+r")  # no preview
            await pilot.pause(0.2)
            self.assertIs(app.screen, ed)
            await pilot.press("ctrl+o")
            await self.wait(pilot, lambda: isinstance(app.screen, MenuScreen))
            words = [x[1] for x in app.screen.items if isinstance(x, tuple)]
            self.assertNotIn("when", words)  # no "Schedule"
            self.assertIn("cw", words)
            app.screen.dismiss("cw")  # "⚠ Warning": the field comes
            await self.wait(pilot, lambda: ed.query_one("#c-cw", Input).display)

    async def test_quote_as_a_link_where_quoting_is_not(self):
        """A server without quotes (GoToSocial, 23.11): . → "Quote as a link" — the
        editor with the post's address, the cursor on the line below it."""
        from textual.widgets import TextArea

        from fedtail.frontends.tui.app import FedtailApp, LaneItem, PostItem
        from fedtail.frontends.tui.screens import ComposeScreen, MenuScreen
        core, w = self.make()
        w.add(status("001", BOB, minute=1, vis="public"), home=True)
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))
            # the post there before "." (CI 26.11: pressed on an empty list, no menu)
            await self.wait(pilot, lambda: any(isinstance(i, PostItem)
                                               for i in app.query_one("#posts").children))
            await pilot.pause(0.2)
            app.query_one("#posts").focus()
            await pilot.press("full_stop")
            await self.wait(pilot, lambda: isinstance(app.screen, MenuScreen))
            it = next(x[1] for x in app.screen.items
                      if isinstance(x, tuple) and x[0] == i18n._("quote_link"))
            app.screen.dismiss(it)
            await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
            ta = app.screen.query_one(TextArea)
            # the link is put in once the editor is mounted: not always by the time it's on top
            await self.wait(pilot, lambda: ta.text == "https://example.test/s/001\n\n")
            self.assertEqual(ta.text, "https://example.test/s/001\n\n")
            self.assertEqual(ta.cursor_location, (2, 0))

    async def test_tab_completes_a_tag_in_the_editor(self):
        """Typed by keys as a person types: "#geo", the line under the text offers
        #georgia, Tab puts it in. The terminal's editor completed nothing (20.11); with
        nothing offered Tab still moves on."""
        from textual.widgets import Static, TextArea

        from fedtail.frontends.tui.app import FedtailApp, LaneItem
        from fedtail.frontends.tui.screens import ComposeScreen
        core, w = self.make()
        st = status("001", BOB, minute=1, text="#georgia", vis="public")
        st["tags"] = [{"name": "georgia"}]
        w.add(st, home=True)
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))
            self.assertIsNone(core.store.tag_counts(compute=False))
            app.query_one("#posts").focus()
            await pilot.press("w")  # the editor (n is the one-line command line)
            await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
            # opening the editor got ready what tags complete from
            await self.wait(pilot, lambda: core.store.tag_counts(compute=False))
            await pilot.press(*"hi #geo")
            line = app.screen.query_one("#c-suggest", Static)
            await self.wait(pilot, lambda: line.display)
            self.assertIn("#georgia", str(line.render()))
            ta = app.screen.query_one("#c-text", TextArea)
            await pilot.press("tab")
            self.assertTrue(ta.text.endswith("hi #georgia "), ta.text)
            self.assertFalse(line.display)
            await pilot.press("tab")  # nothing offered: the focus moves on, no tab typed
            self.assertTrue(ta.text.endswith("hi #georgia "), ta.text)
            self.assertIsNot(app.focused, ta)

if __name__ == "__main__":
    unittest.main()



@unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
class MarkupTest(unittest.IsolatedAsyncioTestCase):
    async def test_words_are_shown_not_read_as_markup(self):
        """A post's words in a dialog (deleting it: "Sure? «…»") are text, not Textual
        markup: "[/b]" broke the dialog, "[@click=app.quit]" was an action."""
        from textual.app import App
        from textual.widgets import Static

        from fedtail.frontends.tui.screens import ConfirmScreen

        text = "a [/b] and [@click=app.quit]quit[/] [b]x"
        app = App()
        async with app.run_test() as pilot:
            app.push_screen(ConfirmScreen("[/i] title", text))
            await pilot.pause(0.1)
            shown = str(app.screen.query_one("#q-text", Static).render())
            self.assertIn("[/b]", shown)
            self.assertIn("[@click=app.quit]", shown)
            await pilot.press("n")
            await pilot.pause(0.05)
            self.assertTrue(app.is_running)


@unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
class TuiLongLaneTest(TmpDir, unittest.IsolatedAsyncioTestCase):
    """A lane of hundreds of posts: only a window of rows is built around where reading
    starts (all of them were, "from the start of time", 29.10); what scrolled over the
    screen is read, as in the windows — not only the post under the cursor."""
    make = test_cli.CliTest.make

    def setUp(self):
        TmpDir.setUp(self)
        i18n.setup("en")

    async def test_a_window_and_read_by_the_screen(self):
        import asyncio

        from textual.widgets import ListView

        from fedtail.frontends.tui.app import FedtailApp
        from fedtail.protocols.mastodon import adapter
        core, w = self.make(read={"mark_read": "on_scroll"},
                            feed={"order": "oldest_first", "first_run_mark_read": False})
        app = FedtailApp(core)
        big = [(f"{i:04d}", adapter.post(status(f"{i:04d}", BOB, minute=i % 59,
                                                vis="public", text=f"post number {i}"),
                                         "t")) for i in range(300)]
        app.core.entries = lambda lane: big if lane == "home" else []
        async with app.run_test(size=(120, 40)) as pilot:
            loop = asyncio.get_running_loop()
            end = loop.time() + 15
            while loop.time() < end and not app.lane:
                await pilot.pause(0.05)
            await app.select_lane("home")
            await pilot.pause(0.3)
            posts = app.query_one("#posts", ListView)
            n = len(app._rows)
            self.assertGreater(n, 250)
            self.assertLess(len(posts.children), 80)  # a window, not the lane
            # the wheel: what passes over the screen is read, the cursor where it was
            ids = [(None, {"id": f"{i:04d}"}) for i in range(300)]
            unread = len(core.unread_ids(ids))
            posts.scroll_to(y=posts.max_scroll_y // 2, animate=False)
            end, after = loop.time() + 15, unread
            while loop.time() < end and after >= unread:  # (0.8 s wasn't enough for a CI)
                await pilot.pause(0.1)
                after = len(core.unread_ids(ids))
            self.assertLess(after, unread)
            # read through by the wheel, a few lines at a time: everything passed is read
            posts.scroll_to(y=0, animate=False)
            await pilot.pause(0.5)
            built = [it.entry.id for it in posts.children if hasattr(it, "entry")]
            while posts.scroll_y < posts.max_scroll_y:
                posts.scroll_to(y=posts.scroll_y + 5, animate=False)
                await pilot.pause(0.02)
            await pilot.pause(0.8)
            left = core.unread_ids([(None, {"id": i}) for i in built])
            self.assertEqual(sorted(left), [], "passed by the wheel, still unread")
            # the window grows as the cursor comes to its end
            posts.focus()
            before = len(posts.children)
            posts.index = len(posts.children) - 1
            await pilot.pause(0.3)
            self.assertGreaterEqual(len(posts.children), before)


@unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
class TuiCurtainTest(test_cov_tui_host.Base):
    async def test_the_curtain_and_where_a_lane_opens(self):
        """ui.start_lane = "none": the terminal opens on the curtain, as the windows do
        (it opened the lane of last time); Enter opens that lane — on the first new post
        under the card the reader stood at last, wherever that was (LaneModel.stood)."""
        from textual.widgets import ListView, Static

        from fedtail.frontends.tui.app import CURTAIN, FedtailApp
        core, w = self.make(ui={"start_lane": "none"}, feed={"page_size": 20})
        for i in range(1, 8):
            w.add(status(f"00{i}", BOB, minute=i, text=f"post {i}", vis="public"), home=True)
        core.set_state("lane", "home")
        core.set_state("stood.home", "003")  # read up to here in the window
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            # the curtain's row with its words in (a slow runner: the row first, then
            # what's in it)
            await self.wait(pilot, lambda: any(getattr(i, "key", None) == CURTAIN
                                               and i.query(Static)
                                               for i in app.query_one("#posts").children),
                            what="the curtain")
            self.assertIsNone(app.lane)
            row = next(i for i in app.query_one("#posts").children
                       if getattr(i, "key", None) == CURTAIN)
            shown = str(row.query_one(Static).render())
            self.assertIn("Lanes closed", shown)
            app.query_one("#posts", ListView).focus()
            await pilot.press("enter")
            await self.wait(pilot, lambda: app.lane == "home", what="the lane")
            lv = app.query_one("#posts", ListView)
            # new posts under the place stood at: the first of them (13.11)
            await self.wait(pilot, lambda: getattr(lv.highlighted_child, "key", None)
                            == "004", what="the first new under the place stood at")
            # pictures come in above it: it stays on screen where it stood (they pushed
            # it down and away, the lane showing older posts, 29.10)
            from rich.text import Text

            from fedtail.frontends.tui.app import PostItem
            card = lv.highlighted_child
            for it in [c for c in lv.children if isinstance(c, PostItem)][:2]:
                app._picture_in(PostItem.set_picture, it, Text(("▀" * 10 + "\n") * 30))
            await pilot.pause(0.5)
            view = lv.content_region
            self.assertGreaterEqual(card.region.y, view.y)
            self.assertLessEqual(card.region.y + card.region.height, view.y + view.height)
            await pilot.press("q")


@unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
class TuiFriendicaTest(TmpDir, unittest.IsolatedAsyncioTestCase):
    """Friendica in the terminal: the 👎 (z) where the core says it may be, the software's
    word in the card's head, a post's title, the editor's title field and circles."""

    def setUp(self):
        TmpDir.setUp(self)
        i18n.setup("en")

    wait = TuiTest.wait

    def make(self, api_class=fakes.FakeFriendicaApi, **over):
        from fedtail.core import auth, paths
        from fedtail.core.app import Core
        fakes.FakeApi.world = fakes.World()
        user = {"feed": {"first_run_mark_read": False},
                "ui": {"language": "en", "start_lane": "last"},
                "lanes": {"enabled": fakes.CLASSIC_LANES}}
        for k, v in over.items():
            user.setdefault(k, {}).update(v)
        cfg, _ = config.validate(user)
        p = paths.resolve("t", config=str(self.tmp / "c.toml"), data=str(self.tmp / "d"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        core = Core(cfg, p, api_class=api_class)
        core._origin_json = lambda url: None
        self.addCleanup(core.shutdown)
        return core, fakes.FakeApi.world

    def friendica_post(self, w, title="A heading", dislikes=2):
        from .test_friendica import friendica_status
        w.add(friendica_status("001", BOB, title=title, dislikes=dislikes, minute=1,
                               vis="public", text="body text"), home=True)

    async def test_the_card_says_where_it_comes_from_and_its_title(self):
        from fedtail.frontends.tui.app import render
        from fedtail.frontends.tui.model import show_post
        core, w = self.make()
        self.friendica_post(w)
        from fedtail.core.view import View
        core = View(core)
        core.connect().result()
        core.poll_once()
        from fedtail.frontends.common.lane import CardSpec
        entry = core.entries("home")[0][1]
        spec = CardSpec(key="001", entry=entry)
        show = lambda: render(show_post(core, entry, spec=spec)).plain  # noqa: E731
        text = show()
        self.assertIn("Friendica", text)
        self.assertIn("A heading", text.split("\n")[1])  # the first line of the body
        self.assertIn("👎 2", text)
        core.cfg["ui"]["origin_mark"] = False
        self.assertNotIn("Friendica", show())

    async def test_the_dislike_key_toggles_and_a_mastodon_account_has_none(self):
        from fedtail.frontends.tui.app import FedtailApp, LaneItem
        core, w = self.make()
        self.friendica_post(w)
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))
            app.query_one("#posts").focus()
            await self.wait(pilot, lambda: app.current() is not None)
            await pilot.press("z")
            await self.wait(pilot, lambda: w.dislike_calls == [("001", True)])
            await pilot.press("z")
            await self.wait(pilot, lambda: w.dislike_calls[-1] == ("001", False))
        core2, w2 = self.make(api_class=fakes.FakeApi)
        w2.add(status("001", BOB, minute=1, vis="public"), home=True)
        app = FedtailApp(core2)
        async with app.run_test(size=(120, 40)) as pilot:
            core2.poll_once()
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))
            app.query_one("#posts").focus()
            await self.wait(pilot, lambda: app.current() is not None)
            await pilot.press("z")
            await pilot.pause(0.3)
            self.assertEqual(w2.dislike_calls, [])

    async def test_a_draft_to_a_circle_comes_back_to_it(self):
        from textual.widgets import Select

        from fedtail.frontends.tui.app import FedtailApp, LaneItem
        from fedtail.frontends.tui.screens import ComposeScreen
        core, w = self.make()
        w.lists = {"7": {"id": "7", "title": "Friends", "exclusive": False, "members": set()}}
        self.friendica_post(w)
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))
            for circle, want in (("circle:7", "circle:7"), ("circle:9", "direct")):
                core.save_draft("reply:001", {"text": "x", "visibility": circle}, keep=True)
                app.query_one("#posts").focus()
                await pilot.press("w")
                await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
                self.assertEqual(app.screen.query_one("#c-vis", Select).value, want)
                await pilot.press("escape")
                await self.wait(pilot, lambda: not isinstance(app.screen, ComposeScreen))

    async def test_the_editor_sends_a_title_and_a_circle(self):
        from textual.widgets import Input, Select, TextArea

        from fedtail.frontends.tui.app import FedtailApp, LaneItem
        from fedtail.frontends.tui.screens import ComposeScreen
        core, w = self.make()
        w.lists = {"7": {"id": "7", "title": "Friends", "exclusive": False, "members": set()}}
        self.friendica_post(w)
        app = FedtailApp(core)
        async with app.run_test(size=(120, 40)) as pilot:
            core.poll_once()
            await self.wait(pilot, lambda: any(isinstance(i, LaneItem)
                                               for i in app.query_one("#lanes").children))
            app.query_one("#posts").focus()
            await pilot.press("w")
            await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
            ed = app.screen
            ed.query_one("#c-post-title", Input).value = "My title"
            ed.query_one("#c-text", TextArea).text = "hello"
            vis = ed.query_one("#c-vis", Select)
            self.assertIn("Circle: Friends", [str(label) for label, _v in vis._options])
            vis.value = "circle:7"
            ed.action_send()
            await self.wait(pilot, lambda: w.friendica_posts)
            self.assertEqual(w.friendica_posts[-1], ("My title", "7"))
            await self.wait(pilot, lambda: app.screen is not ed)  # the editor closed
