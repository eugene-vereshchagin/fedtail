"""GTK editor: the emoji picker and "New draft" (set a draft aside), and Drafts → Open
into an editor that is open already."""

import unittest

from fedtail import i18n

from .test_gtk_smoke import HAVE_GTK, _GtkBase, pump


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkEmojiDraftsTest(_GtkBase):
    def _picked(self, dlg, flow_box):
        """Click the first button of the first FlowBox in a picker tab."""
        flow = flow_box.get_first_child()
        while flow is not None and not hasattr(flow, "get_child_at_index"):
            flow = flow.get_next_sibling()
        flow.get_child_at_index(0).get_child().emit("clicked")

    def test_standard_emoji_goes_in_at_the_cursor(self):
        dlg = self.win.compose()
        dlg.buffer.set_text("ab")
        dlg.buffer.place_cursor(dlg.buffer.get_iter_at_offset(1))
        pick = dlg.emoji_pop
        pick._shown()
        self.assertIsNotNone(pick.standard)
        pick.search.set_text("smile")
        pick.refresh()
        self._picked(dlg, pick.standard)
        text = dlg._text()
        self.assertTrue(text.startswith("a") and text.endswith("b") and len(text) > 2, text)

    def test_server_emoji_as_codes(self):
        self.world.emoji.append({"shortcode": "blobcat", "url": "", "static_url": "",
                                 "category": "cats", "visible_in_picker": True})
        dlg = self.win.compose()
        pick = dlg.emoji_pop
        pick._shown()
        self.assertTrue(pump(lambda: pick.items, 3))
        self._picked(dlg, pick.server)
        self.assertEqual(dlg._text(), ":blobcat: ")
        pick.search.set_text("zzzz")
        pick.refresh()
        self.assertIsNone(pick.server.get_first_child().get_next_sibling())

    def test_an_emoji_has_room_in_its_cell(self):
        """19.11: the picker cut the emoji at the sides — a button clips what sticks out
        and a server's picture took its own 64 px. Square cells, nothing clipped, the
        picture at its pixel size; the emoji settings from the picker."""
        from unittest import mock

        from fedtail.frontends.gtk import emoji
        from fedtail.frontends.gtk.gi_setup import Gtk
        self.world.emoji.append({"shortcode": "blobcat", "url": "https://e.test/b.png",
                                 "static_url": "https://e.test/b.png", "category": "cats",
                                 "visible_in_picker": True})
        dlg = self.win.compose()
        pick = dlg.emoji_pop
        pick._shown()
        self.assertTrue(pump(lambda: pick.items, 3))
        for box in (pick.standard, pick.server):
            flow = box.get_first_child()
            while not hasattr(flow, "get_child_at_index"):
                flow = flow.get_next_sibling()
            self.assertTrue(flow.get_homogeneous())
            b = flow.get_child_at_index(0).get_child()
            self.assertEqual(b.get_overflow(), Gtk.Overflow.VISIBLE)
            self.assertEqual(b.get_size_request(), (emoji.CELL, emoji.CELL))
        pic = b.get_child()
        self.assertIsInstance(pic, Gtk.Image)
        self.assertEqual(pic.get_pixel_size(), emoji.PIC)
        scroll = pick.server.get_parent()
        while not isinstance(scroll, Gtk.ScrolledWindow):
            scroll = scroll.get_parent()
        self.assertEqual(scroll.get_policy()[0], Gtk.PolicyType.NEVER)  # never sideways
        with mock.patch.object(self.win, "open_settings") as opened:
            pick.settings_btn.emit("clicked")
        opened.assert_called_once_with("emoji")

    def test_standard_off_leaves_the_server_tab(self):
        self.core.cfg["post"]["emoji_standard"] = False
        dlg = self.win.compose()
        self.assertIsNone(dlg.emoji_pop.standard)
        self.assertEqual(dlg.emoji_pop.tabs.get_n_pages(), 1)

    def test_new_draft_sets_aside_and_clears(self):
        self.core.cfg["post"]["drafts_place"] = True
        dlg = self.win.compose()
        self.assertTrue(dlg.shelve_btn.get_visible())
        dlg.buffer.set_text("first thought")
        dlg.cw.set_text("cw")
        dlg.shelve()
        self.assertEqual(dlg._text(), "")
        self.assertEqual(dlg.cw.get_text(), "")
        self.assertFalse(self.view.get_draft("new"))
        kept = [k for k, d, _u in self.view.drafts() if k.startswith("new:")]
        self.assertEqual(len(kept), 1)
        self.assertTrue(dlg.hint.get_label())
        # 18.11: "Drafts (1)" right here, where they were nowhere to be found
        self.assertTrue(dlg.drafts_btn.get_visible())
        self.assertIn(i18n._("drafts_waiting", n=1), dlg.drafts_btn.get_label())
        self.assertEqual(dlg.more_label.get_label(), "⋯ 1")  # said on the ⋯ button
        pump(timeout=0.2)
        self.assertFalse(self.view.get_draft("new"))  # nothing empty saved

    def test_new_draft_only_for_a_new_post(self):
        self.core.cfg["post"]["drafts_place"] = True
        dlg = self.win.compose(reply_to=self.view.by_id("011"))
        self.assertFalse(dlg.shelve_btn.get_visible())

    def test_open_from_drafts_replaces_an_open_editor(self):
        dlg = self.win.compose()
        dlg.buffer.set_text("typed now")
        self.core.store.save_draft("new", {"text": "from drafts", "cw": "", "media": []})
        again = self.win.compose(text="from drafts", draft=True)
        self.assertIs(again, dlg)
        self.assertEqual(dlg._text(), "from drafts")
        pump(timeout=0.2)
        dlg.save_draft()
        self.assertEqual(self.view.get_draft("new")["text"], "from drafts")

    def aside(self):
        return [d["text"] for k, d, _u in self.core.drafts() if k.startswith("new:")]

    def redraft(self):
        from fedtail.model import Redraft
        self.win.redrafted(Redraft(text="deleted", warning="", visibility="unlisted",
                                   language="", reply_to=None, media=0))

    def test_a_redraft_and_a_private_message_spare_the_draft(self):
        who = self.win.view.me
        self.core.save_draft("new", {"text": "unfinished", "poll": {"options": ["a", "b"]}},
                             keep=True)
        self.redraft()
        c = self.win.composer
        self.assertEqual((c._text(), c.visibility()), ("deleted", "unlisted"))
        self.assertFalse(c.poll_btn.get_active())
        self.assertEqual(self.aside(), ["unfinished"])
        c.buffer.set_text("deleted, mended")
        self.win.write_to(who)
        c = self.win.composer
        self.assertEqual((c._text(), c.visibility()), (f"@{who.handle} ", "direct"))
        self.assertEqual(sorted(self.aside()), ["deleted, mended", "unfinished"])

    def test_editors_in_windows_of_their_own(self):
        """Another one open under the same draft, in its own window: it makes room too."""
        self.win.cfg["ui"]["compose"] = "window"
        self.addCleanup(self.win.cfg["ui"].update, {"compose": "inline"})
        first = self.win.compose()
        first.buffer.set_text("typed first")
        self.win.write_to(self.win.view.me)
        self.assertTrue(first.closed)
        self.assertEqual(self.aside(), ["typed first"])
        for c in list(self.win.composers):
            c.close()

    def test_closed_while_it_goes(self):
        from concurrent.futures import Future
        from unittest import mock
        dlg, answer = self.win.compose(), Future()
        dlg.buffer.set_text("going out")
        with mock.patch.object(self.core, "post", lambda *a, **k: answer):
            dlg.send()
        self.core.delete_draft("new")  # (the core's own post() takes it along)
        dlg.close()
        self.assertIsNone(self.core.get_draft("new"))  # not written there again
        answer.set_exception(OSError("down"))
        pump(timeout=0.2)

    def test_no_autosave_asks_before_words_go(self):
        self.win.cfg["post"]["drafts_autosave"] = False
        self.addCleanup(self.win.cfg["post"].update, {"drafts_autosave": True})
        asked = []
        self.win.confirm = lambda _t, _q, go: asked.append(go)
        dlg = self.win.compose()
        dlg.buffer.set_text("dear words")
        dlg.ask_close()
        self.assertFalse(dlg.closed)
        self.assertEqual(len(asked), 1)
        dlg.close()  # not by the reader's hand (another editor opens): kept
        self.assertEqual(self.core.get_draft("new")["text"], "dear words")

    def test_new_draft_with_autosave_off(self):
        self.win.cfg["post"].update(drafts_autosave=False, drafts_place=True)
        self.addCleanup(self.win.cfg["post"].update, {"drafts_autosave": True})
        dlg = self.win.compose()
        dlg.buffer.set_text("dear words")
        dlg.shelve()
        self.assertEqual((dlg._text(), self.aside()), ("", ["dear words"]))


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkLineDraftsTest(_GtkBase):
    """The split layout's input line."""
    UI = {"layout": "split"}
    aside = GtkEmojiDraftsTest.aside

    def test_a_redraft_is_not_lost(self):
        """The line had nowhere to put it: the post was deleted, its words gone."""
        GtkEmojiDraftsTest.redraft(self)
        self.assertEqual(self.win.composer._text(), "deleted")

    def test_the_line_s_words_spared(self):
        dock = self.win.dock
        dock._set_text("a new post, half")
        dock.write_to(self.win.view.me)
        self.assertEqual(self.aside(), ["a new post, half"])
        dock._set_text(dock._text() + "psst")
        dock.start_with("@someone ")
        self.assertEqual((len(self.aside()), dock._text()), (2, "@someone "))

    def test_a_draft_opened_takes_the_line_s_words_out(self):
        """They stayed in the line and in Drafts: sent from the line, a copy was left."""
        dock = self.win.dock
        dock._set_text("words of the line")
        dock.keep_draft()
        self.win.make_room("reply:nobody")  # another post's editor: not the line's matter
        self.assertEqual(dock._text(), "words of the line")
        self.win.make_room("new")
        self.assertEqual((dock._text(), self.aside()), ("", ["words of the line"]))

    def test_the_line_s_answer_goes_on_in_a_quoting_one(self):
        dock, post = self.win.dock, self.view.by_id("011")
        dock.set_target(post)
        dock._set_text("my long answer")
        dock.keep_draft()
        panel = self.win.quote_reply(post, "a piece")
        self.assertIn("my long answer", panel._text())
        self.assertIn("a piece", panel._text())
        self.assertNotIn("my long answer", dock._text())
        # typed while the one before is on its way: that is the reader's, not the core's
        dock.set_target(None, fresh=True, restore=False)
        dock._sending, dock._on_way = True, "first"
        self.addCleanup(setattr, dock, "_sending", False)
        dock._set_text("first")
        self.assertFalse(dock.holds("new"))
        dock._set_text("second words")
        self.win.make_room("new")
        self.assertEqual((dock._text(), self.aside()), ("", ["second words"]))

    def test_erased_and_typed_again_is_kept(self):
        core = self.win.view
        core.save_draft("new", {"text": "the only copy"}, keep=True)
        panel = self.win.compose_panel()
        self.assertEqual(panel._text(), "the only copy")
        for words in ("", "the only copy"):
            panel.buffer.set_text(words)
            panel.save_draft(keep=True)
        self.assertEqual(core.get_draft("new")["text"], "the only copy")

    def test_a_draft_opened_is_not_written_anew(self):
        core = self.win.view
        core.save_draft("new", {"text": "mine", "mark": 1}, keep=True)
        editor = self.win.compose_panel()
        editor.save_draft()
        editor.save_draft(keep=True)
        self.assertEqual(core.get_draft("new"), {"text": "mine", "mark": 1})

    def test_a_command_that_failed_stays_in_the_line(self):
        from concurrent.futures import Future
        from unittest import mock

        from fedtail.frontends.common import commands
        dock, said, opened = self.win.dock, [], []
        self.win.status = lambda text, *a, **k: said.append(text)
        self.win.open_thread = opened.append
        there = mock.patch.object(type(self.core), "by_alias", lambda *_a: "010")
        there.start()  # (with no such post the line's words are a post: the test below)
        self.addCleanup(there.stop)
        for result in (OSError("down"), commands.Failed("no such post"), ("thread", "010")):
            fut = Future()
            dock._set_text("#a3f a long answer")
            with mock.patch.object(commands.Commands, "run", return_value=(fut, "")):
                dock.send()
            self.assertEqual(dock._text(), "#a3f a long answer")  # not before the answer
            said.clear()
            if isinstance(result, Exception):
                fut.set_exception(result)
            else:
                fut.set_result(result)
            if isinstance(result, tuple):
                self.assertTrue(pump(lambda: opened == ["010"], 3))
                self.assertNotIn("long answer", dock._text())
            else:
                self.assertTrue(pump(lambda: said, 3))
                self.assertEqual(dock._text(), "#a3f a long answer")

    def test_words_from_a_hashtag_go_as_the_line_says(self):
        dock = self.win.dock
        dock.set_visibility("direct")
        dock._set_text("#cats a secret")
        self.assertIsNone(dock.command())
        dock.send()
        self.assertTrue(pump(lambda: self.world.posted, 3))
        self.assertIn("direct", self.world.posted[-1])

    def test_the_editor_s_draft_keeps_who_sees_it(self):
        self.core.save_draft("new", {"text": "secret", "visibility": "direct"}, keep=True)
        self.win.dock.set_visibility("public")
        panel = self.win.dock.to_editor()
        self.assertEqual(panel.buffer.props.text, "secret")
        self.assertEqual(panel._snapshot()["visibility"], "direct")

    def test_a_circle_of_another_account_is_said(self):
        """Refused before it went: the editor is the reader's again."""
        from unittest import mock
        panel, said = self.win.compose_panel(), []
        panel.buffer.set_text("PRECIOUS")
        with mock.patch.object(type(self.core), "_find_sent", return_value=None), \
                mock.patch("fedtail.core.model.chain_parts", side_effect=ValueError("circle")), \
                mock.patch.object(type(panel), "_say", lambda _s, t, *a: said.append(t)):
            panel.send()
            self.assertTrue(pump(lambda: not panel.on_way, 3))
        self.assertTrue(panel.send_btn.get_sensitive())
        self.assertTrue(panel.text.get_editable())
        self.assertEqual(panel.buffer.props.text, "PRECIOUS")

    def test_new_draft_while_it_goes(self):
        import threading
        from unittest import mock

        from fedtail.core.proto import Error

        from .fakes import FakeApi
        go = threading.Event()
        self.addCleanup(go.set)

        def slow(*_a, **_k):
            go.wait(5)
            raise Error(422, "no")
        panel = self.win.compose_panel()
        panel.buffer.set_text("PRECIOUS")
        with mock.patch.object(FakeApi, "post_status", slow):
            panel.send()
            panel.shelve()
            go.set()
            self.assertTrue(pump(lambda: not panel.on_way, 3))
        panel.close()
        self.assertEqual([d["text"] for _k, d, _u in self.core.drafts()], ["PRECIOUS"])

if __name__ == "__main__":
    unittest.main()
