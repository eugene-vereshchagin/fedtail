"""The terminal editor: the emoji picker and "New draft" (set a draft aside)."""

from __future__ import annotations

import unittest
from unittest import mock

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

    async def test_a_redraw_after_the_screens_are_gone(self):
        """A post went out as the app was closing: the redraw queued came when there was no
        screen any more, and the program ended with an error."""
        from unittest import mock
        core, _w = self.make()
        app = self.app_of(core)
        async with app.run_test(size=(120, 40)) as pilot:
            await self.wait(pilot, lambda: app.lane)
            with mock.patch.dict(app._screen_stacks, {app._current_mode: []}):
                await app.refresh_posts()

    async def test_no_shelve_button_when_off_or_for_a_reply(self):
        core, w = self.make()
        core.cfg["post"]["drafts_place"] = False
        app = self.app_of(core)
        async with app.run_test(size=(120, 40)) as pilot:
            editor = await self.open_editor(pilot, app)
            self.assertEqual(len(editor.query("#c-shelve")), 0)
            self.assertEqual(len(editor.query("#c-emoji")), 1)

    async def test_left_while_it_goes(self):
        """Esc before the server answered: no copy of a post that is out stays a draft;
        one that failed waits in Drafts."""
        import threading
        from unittest import mock

        from fedtail.core.proto import Error

        from .fakes import FakeApi
        core, w = self.make()
        app, real = self.app_of(core), FakeApi.post_status
        async with app.run_test(size=(120, 40)) as pilot:
            for fails in (False, True):
                editor, go = await self.open_editor(pilot, app), threading.Event()

                def slow(api, *a, _go=go, _fails=fails, **k):
                    _go.wait(5)
                    if _fails:
                        raise Error(422, "no")
                    return real(api, *a, **k)
                editor.query_one("#c-text").text = f"words {fails}"
                with mock.patch.object(FakeApi, "post_status", slow):
                    editor.action_send()
                    editor.action_leave()
                    await self.wait(pilot, lambda e=editor: app.screen is not e)
                    go.set()
                    await self.wait(pilot, lambda: not core._flying)
                self.assertEqual([d["text"] for _k, d, _u in core.drafts()],
                                 ["words True"] if fails else [])

    async def test_a_failed_one_is_its_editor_s_again(self):
        from unittest import mock

        from fedtail.core.proto import Error

        from .fakes import FakeApi
        core, w = self.make()
        app = self.app_of(core)
        async with app.run_test(size=(120, 40)) as pilot:
            editor = await self.open_editor(pilot, app)
            field = editor.query_one("#c-text")
            field.text = "refused once"
            with mock.patch.object(FakeApi, "post_status", side_effect=Error(422, "no")):
                editor.action_send()
                self.assertTrue(field.read_only)
                await self.wait(pilot, lambda: not editor.sending)
            self.assertFalse(field.read_only)
            self.assertEqual([k for k, _d, _u in core.drafts()], ["new"])  # not a copy aside
            editor.action_send()
            await self.wait(pilot, lambda: w.posted and not core._flying)
        self.assertEqual(core.drafts(), [])

    async def test_no_autosave_asks_before_words_go(self):
        from fedtail.frontends.tui.screens import ConfirmScreen
        core, w = self.make()
        core.cfg["post"].update(drafts_autosave=False)
        app = self.app_of(core)
        async with app.run_test(size=(120, 40)) as pilot:
            editor = await self.open_editor(pilot, app)
            editor.query_one("#c-text").text = "dear words"
            editor.action_leave()
            await self.wait(pilot, lambda: isinstance(app.screen, ConfirmScreen))
            app.screen.dismiss(False)
            await self.wait(pilot, lambda: app.screen is editor)
            self.assertEqual(editor.query_one("#c-text").text, "dear words")
            editor.shelve()
            self.assertEqual([d["text"] for _k, d, _u in core.drafts()], ["dear words"])

    async def test_a_draft_not_touched_is_left_as_it_is(self):
        core, w = self.make()
        core.cfg["post"].update(drafts_autosave=False)
        core.save_draft("new", {"text": "the only copy"}, keep=True)
        app = self.app_of(core)
        async with app.run_test(size=(120, 40)) as pilot:
            editor = await self.open_editor(pilot, app)
            self.assertEqual(editor.query_one("#c-text").text, "the only copy")
            editor.action_leave()
            await self.wait(pilot, lambda: app.screen is not editor)
            self.assertEqual(len(app.screen_stack), 1)  # nothing asked
        self.assertEqual(core.get_draft("new")["text"], "the only copy")

    async def test_erased_and_typed_again_is_kept(self):
        core, w = self.make()
        for between in ("", "other words"):
            core.save_draft("new", {"text": "the only copy"}, keep=True)
            app = self.app_of(core)
            async with app.run_test(size=(120, 40)) as pilot:
                editor = await self.open_editor(pilot, app)
                ta = editor.query_one("#c-text")
                ta.text = between
                editor._autosave_now()
                ta.text = "the only copy"
                editor.action_leave()
                await self.wait(pilot, lambda a=app, e=editor: a.screen is not e)
            self.assertEqual((core.get_draft("new") or {}).get("text"), "the only copy")

    async def test_a_draft_opened_is_not_written_anew(self):
        core, w = self.make()
        core.save_draft("new", {"text": "mine", "mark": 1}, keep=True)
        app = self.app_of(core)
        with mock.patch.object(core, "save_draft", wraps=core.save_draft) as saved:
            async with app.run_test(size=(120, 40)) as pilot:
                editor = await self.open_editor(pilot, app)
                editor._autosave_now()
                editor.action_leave()
                await self.wait(pilot, lambda: app.screen is not editor)
            saved.assert_not_called()
        self.assertEqual(core.get_draft("new"), {"text": "mine", "mark": 1})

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
