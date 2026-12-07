"""The terminal editor: the emoji picker and "New draft" (set a draft aside)."""

from __future__ import annotations

import unittest

from fedtail import i18n

from .test_cov_tui_host import HAVE_TEXTUAL, Base


@unittest.skipUnless(HAVE_TEXTUAL, "Textual is not installed")
class TuiEmojiDraftsTest(Base):
    async def open_editor(self, pilot, app):
        from fedtail.frontends.tui.screens import ComposeScreen
        await self.started(pilot, app)
        await pilot.press("w")
        await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
        return app.screen

    async def test_picker_standard_and_search(self):
        from textual.widgets import Button, Input, TextArea

        from fedtail.frontends.tui.screens import EmojiScreen
        core, w = self.make()
        app = self.app_of(core)
        async with app.run_test(size=(120, 40)) as pilot:
            editor = await self.open_editor(pilot, app)
            editor.query_one("#c-emoji", Button).press()
            await self.wait(pilot, lambda: isinstance(app.screen, EmojiScreen))
            pick = app.screen
            await self.wait(pilot, lambda: pick.values["e-standard"])
            n = len(pick.values["e-standard"])
            self.assertGreater(n, 1000)  # every group, titles among them
            pick.query_one("#e-search", Input).value = "smile"
            await self.wait(pilot, lambda: len(pick.values["e-standard"]) < n)
            self.assertEqual(pick.values["e-standard"][0], "\U0001F604")
            await pilot.press("enter")
            await self.wait(pilot, lambda: app.screen is editor)
            self.assertEqual(editor.query_one("#c-text", TextArea).text,
                             "\U0001F604")

    async def test_picker_server_tab(self):
        from textual.widgets import TextArea

        from fedtail.frontends.tui.screens import EmojiScreen
        core, w = self.make()
        w.emoji = [{"shortcode": "blobcat", "category": "blobs", "url": "x"}]
        app = self.app_of(core)
        async with app.run_test(size=(120, 40)) as pilot:
            editor = await self.open_editor(pilot, app)
            await pilot.press("ctrl+e")
            await self.wait(pilot, lambda: isinstance(app.screen, EmojiScreen))
            pick = app.screen
            await pilot.press("ctrl+right")
            await self.wait(pilot, lambda: ":blobcat: " in pick.values["e-server"])
            await pilot.press("enter")
            await self.wait(pilot, lambda: app.screen is editor)
            self.assertEqual(editor.query_one("#c-text", TextArea).text, ":blobcat: ")

    async def test_picker_opens_the_emoji_settings(self):
        """19.11: the emoji's options were nowhere to be found — the picker has them."""
        from fedtail.frontends.tui.screens import EmojiScreen, PlaceScreen
        core, _w = self.make()
        app = self.app_of(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.open_editor(pilot, app)
            await pilot.press("ctrl+e")
            await self.wait(pilot, lambda: isinstance(app.screen, EmojiScreen))
            app.screen.query_one("#e-settings").press()
            await self.wait(pilot, lambda: isinstance(app.screen, PlaceScreen))
            self.assertEqual((app.screen.name_, app.screen.arg), ("settings", "emoji"))
            # the place mounts its choices a moment more: left before they are in, the
            # app's end met a Select half mounted (NoMatches: SelectOverlay, 07.12)
            await pilot.pause(0.3)

    async def test_picker_server_empty_and_standard_off(self):
        from fedtail.frontends.tui.screens import EmojiScreen
        core, w = self.make()
        core.cfg["post"]["emoji_standard"] = False
        app = self.app_of(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.open_editor(pilot, app)
            await pilot.press("ctrl+e")
            await self.wait(pilot, lambda: isinstance(app.screen, EmojiScreen))
            pick = app.screen
            self.assertNotIn("e-standard", pick.values)
            await self.wait(pilot, lambda: pick.server_items == [])
            box = pick.query_one("#e-server-list")
            self.assertIn(i18n._("emoji_server_none"), str(box.get_option_at_index(0).prompt))

    async def test_new_draft_sets_the_text_aside(self):
        from textual.widgets import Button, Static, TextArea
        core, w = self.make()
        app = self.app_of(core)
        async with app.run_test(size=(120, 40)) as pilot:
            editor = await self.open_editor(pilot, app)
            await pilot.press(*"first thought")
            editor.query_one("#c-shelve", Button).press()
            await self.wait(pilot, lambda: editor.query_one("#c-text", TextArea).text == "")
            self.assertIn(i18n._("draft_shelved"),
                          str(editor.query_one("#c-hint", Static).render()))
            drafts = core.drafts()
            self.assertEqual(len(drafts), 1)
            self.assertTrue(drafts[0][0].startswith("new:"))
            # 18.11: "Drafts (1)" right here, where they were nowhere to be found
            shown = editor.query_one("#c-drafts", Button)
            self.assertTrue(shown.display)
            self.assertIn(i18n._("drafts_waiting", n=1), str(shown.label))
            self.assertEqual(drafts[0][1]["text"], "first thought")
            self.assertIsNone(core.get_draft("new"))
            await pilot.press("escape")  # empty and untouched: nothing kept under "new"
            await self.wait(pilot, lambda: app.screen is not editor)
            self.assertIsNone(core.get_draft("new"))

    async def test_no_shelve_button_when_off_or_for_a_reply(self):
        core, w = self.make()
        core.cfg["post"]["drafts_place"] = False
        app = self.app_of(core)
        async with app.run_test(size=(120, 40)) as pilot:
            editor = await self.open_editor(pilot, app)
            self.assertEqual(len(editor.query("#c-shelve")), 0)
            self.assertEqual(len(editor.query("#c-emoji")), 1)

    async def test_drafts_open_brings_the_set_aside_one(self):
        from textual.widgets import TextArea
        core, w = self.make()
        core.store.save_draft("new:1a", {"text": "aside", "cw": "", "media": []})
        app = self.app_of(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.started(pilot, app)
            from fedtail.frontends.tui.screens import ComposeScreen
            out = app.core.unshelve_draft("new:1a")
            app.host.compose(text="aside") if out == "new" else self.fail(out)
            await self.wait(pilot, lambda: isinstance(app.screen, ComposeScreen))
            self.assertEqual(app.screen.query_one("#c-text", TextArea).text, "aside")
            self.assertEqual(app.screen.key, "new")


if __name__ == "__main__":
    unittest.main()

    async def test_one_posts_pictures(self):
        """"Pictures:" — a preset or one's own for this post, the settings untouched
        (a tester, 100), as the windows' editor has it: the button and Ctrl+O say it, a
        line not understood is refused, the draft keeps it, the sending asks fit_media."""
        from unittest import mock

        from textual.widgets import Button

        from fedtail.frontends.tui.screens import AskScreen, ComposeScreen, MenuScreen
        core, w = self.make()
        app = self.app_of(core)
        _ = i18n._
        async with app.run_test(size=(120, 40)) as pilot:
            editor = await self.open_editor(pilot, app)
            btn = editor.query_one("#c-pics", Button)
            self.assertEqual(str(btn.label), _("pics_choice", name=_("pics_as_set")))
            # by keys: Ctrl+O → "Pictures: as set" → the third, "crushed"
            await pilot.press("ctrl+o")
            await self.wait(pilot, lambda: isinstance(app.screen, MenuScreen))
            self.assertIn("🖼 " + _("pics_choice", name=_("pics_as_set")),
                          app.screen.labels())
            app.screen.dismiss("pics")
            await self.wait(pilot, lambda: isinstance(app.screen, MenuScreen) and
                            any(_("pics_light") in x for x in app.screen.labels()))
            await pilot.press("down", "down", "enter")
            await self.wait(pilot, lambda: app.screen is editor)
            self.assertEqual(editor.pictures, "light")
            self.assertEqual(str(btn.label), _("pics_choice", name=_("pics_light")))
            # one's own, from the button: understood — this post's
            btn.press()
            await self.wait(pilot, lambda: isinstance(app.screen, MenuScreen))
            app.screen.dismiss("own")
            await self.wait(pilot, lambda: isinstance(app.screen, AskScreen))
            app.screen.query_one("#ask").value = "jpeg 70  480"
            await pilot.press("enter")
            await self.wait(pilot, lambda: app.screen is editor)
            self.assertEqual(editor.pictures, "jpeg 70 480")
            self.assertEqual(str(btn.label), _("pics_choice", name="jpeg 70 480"))
            # not understood: said, the choice as it was
            btn.press()
            await self.wait(pilot, lambda: isinstance(app.screen, MenuScreen))
            app.screen.dismiss("own")
            await self.wait(pilot, lambda: isinstance(app.screen, AskScreen))
            app.screen.query_one("#ask").value = "gif 5"
            await pilot.press("enter")
            await self.wait(pilot, lambda: app.screen is editor)
            self.assertEqual(editor.pictures, "jpeg 70 480")
            self.assertTrue(any("gif 5" in n for n in self.notes), self.notes)
            # the draft keeps it; the editor opened again brings it back
            await pilot.press(*"with a picture")
            await pilot.press("escape")
            await self.wait(pilot, lambda: not isinstance(app.screen, ComposeScreen))
            self.assertEqual(core.get_draft("new")["pictures"], "jpeg 70 480")
            again = await self.open_editor(pilot, app)
            self.assertEqual(again.pictures, "jpeg 70 480")
            self.assertEqual(str(again.query_one("#c-pics", Button).label),
                             _("pics_choice", name="jpeg 70 480"))
            seen = {}

            def fit(media, cfg, caps, folder, images=None, pictures=""):
                seen["pictures"] = pictures
                return media
            before = len(w.posted)
            with mock.patch("fedtail.frontends.common.compose.fit_media", fit):
                await pilot.press("ctrl+s")
                await self.wait(pilot, lambda: len(w.posted) == before + 1, what="sent")
            self.assertEqual(seen["pictures"], "jpeg 70 480")
            self.assertEqual(core.cfg["post"]["photo_format"], "webp")  # untouched
