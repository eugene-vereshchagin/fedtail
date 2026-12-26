"""The Qt window on a Friendica account: the dislike button next to the favourite (and not
on a Mastodon one), the software's word in a card's head, a post's title, the editor's
title field and its circles."""

import os
import tempfile
import time
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication, QLabel, QToolButton
    HAVE_QT = True
except ImportError:
    HAVE_QT = False

from fedtail import i18n  # noqa: E402
from fedtail.core import auth, config, paths  # noqa: E402
from fedtail.core.app import Core  # noqa: E402

from . import fakes  # noqa: E402
from .fakes import BOB, FakeApi, FakeFriendicaApi, status  # noqa: E402
from .test_friendica import friendica_status  # noqa: E402


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class QtFriendicaTest(unittest.TestCase):
    api = FakeFriendicaApi

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from fedtail.frontends.qt import theme as themes
        from fedtail.frontends.qt.bridge import Bridge
        from fedtail.frontends.qt.window import MainWindow
        i18n.setup("en")
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        tmp = Path(self._tmp.name)
        FakeApi.world = self.world = fakes.World()
        self.world.add(friendica_status("100", BOB, dislikes=2, title="A title", minute=1,
                                        text="hello"), home=True)
        self.world.lists["7"] = {"id": "7", "title": "Friends", "exclusive": False,
                                 "members": set()}
        cfg, _ = config.validate({"feed": {"first_run_mark_read": False},
                                  "lanes": {"enabled": fakes.CLASSIC_LANES}})
        p = paths.resolve("t", config=str(tmp / "c.toml"), data=str(tmp / "d"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        self.core = Core(cfg, p, api_class=self.api)
        self.core._origin_json = lambda url: None
        self.bridge = Bridge(self.core)
        self.theme = themes.apply(self.app, cfg)
        self.win = MainWindow(self.core, self.bridge, self.theme)
        self.win.images.get = lambda url, cb, *a, **k: None
        self.win.show()
        self.core.connect().result() if not getattr(self.core, "me", None) else None
        self.core.poll_once()
        self.pump(0.2)

    def tearDown(self):
        self.win.quitting = True
        self.win.tray = None
        self.win.hide()
        self.win.deleteLater()
        self.core.shutdown()
        self.pump(0.1)
        self._tmp.cleanup()

    def pump(self, seconds=0.0, until=None, timeout=5.0):
        end = time.time() + (timeout if until else seconds)
        while time.time() < end:
            self.app.processEvents()
            if until and until():
                return True
            time.sleep(0.01)
        if until:
            self.fail("condition not reached")
        return True

    def row(self):
        from fedtail.frontends.qt.card import CardSpec, PostRow
        post = self.win.ctx.view.by_id("100")
        return PostRow(CardSpec(key="100", entry=post), self.win.ctx)

    def buttons(self, row):
        return {b.toolTip().split("\n")[0]: b for b in row.findChildren(QToolButton)}

    def test_dislike_button_toggles(self):
        row = self.row()
        down = self.buttons(row)[i18n._("dislike")]
        self.assertIn("2", down.text())
        down.click()
        self.pump(until=lambda: self.world.dislike_calls)
        self.assertEqual(self.world.dislike_calls, [("100", True)])
        self.pump(until=lambda: self.win.ctx.view.by_id("100").disliked)
        post = self.win.ctx.view.by_id("100")
        self.assertEqual(post.dislikes, 3)
        again = self.buttons(self.row())[i18n._("disliked")]
        self.assertEqual(again.property("active"), "true")

    def test_origin_title_and_no_dislike_on_a_post_that_cannot(self):
        row = self.row()
        texts = [x.text() for x in row.findChildren(QLabel)]
        self.assertTrue(any("Friendica" in t for t in texts), texts)
        tip = [x.toolTip() for x in row.findChildren(QLabel) if "Friendica" in x.text()][0]
        self.assertIn("From a Friendica server", tip)
        self.assertTrue(any(t == "<b>A title</b>" for t in texts), texts)
        cfg = self.core.cfg
        cfg["ui"]["origin_mark"] = False
        self.addCleanup(cfg["ui"].update, {"origin_mark": True})
        self.assertFalse(any("Friendica" in x.text() for x in self.row().findChildren(QLabel)))

    def test_editor_title_and_circles(self):
        from fedtail.frontends.qt.compose import Compose
        dlg = Compose(self.win)
        self.assertFalse(dlg.title.isHidden())
        labels = [dlg.vis.itemText(i) for i in range(dlg.vis.count())]
        dlg.vis.setCurrentIndex(labels.index("Circle: Friends"))
        dlg.title.setText("Hi")
        dlg.text.setPlainText("body")
        dlg.send()
        self.pump(until=lambda: self.world.friendica_posts)
        self.assertEqual(self.world.friendica_posts[-1], ("Hi", "7"))
        self.pump(0.5)  # the draft goes after the post

    def test_a_drafts_title(self):
        """The title is kept with the draft, and goes away with it: the next post had it."""
        from fedtail.frontends.qt.compose import Compose
        dlg = Compose(self.win)
        dlg.title.setText("Mine")
        dlg.text.setPlainText("body")
        dlg.save_draft()
        again = Compose(self.win)
        self.assertEqual(again.title.text(), "Mine")
        again.shelve()
        self.assertEqual(again.title.text(), "")
        self.assertIn("Mine", [d.get("title") for _k, d, _u in self.core.store.list_drafts()])

    def test_a_draft_to_a_circle_comes_back_to_it(self):
        if self.api is not FakeFriendicaApi:
            self.skipTest("no circles there")
        from fedtail.frontends.qt.compose import Compose
        self.core.save_draft("new", {"text": "for friends", "visibility": "circle:7"}, keep=True)
        dlg = Compose(self.win)
        self.assertEqual(dlg.vis.currentData(), "circle:7")
        dlg.send()
        self.pump(until=lambda: self.world.friendica_posts)
        self.assertEqual(self.world.friendica_posts[-1], ("", "7"))
        self.pump(0.5)
        self.core.save_draft("new", {"text": "for others", "visibility": "circle:9"}, keep=True)
        self.assertEqual(Compose(self.win).vis.currentData(), "direct")  # no such circle now

    def test_the_line_goes_no_wider_than_the_post_answered(self):
        from fedtail.frontends.qt.dock import InputDock
        self.world.add(status("101", BOB, minute=2, text="secret", vis="direct"),
                       home=True)
        self.core.poll_once()
        self.pump(0.2)
        dock = InputDock(self.win)
        self.addCleanup(dock.deleteLater)
        self.addCleanup(dock._keeper.stop)  # (its timer outlives the test's core)
        dock.set_visibility("public")
        dock.text.setPlainText("typed already")
        dock.set_target(self.win.ctx.view.by_id("101"))
        self.assertEqual(dock.text.toPlainText(), "typed already")
        self.assertEqual(dock.visibility, "direct")

    def aside(self):
        return [d["text"] for k, d, _u in self.core.drafts() if k.startswith("new:")]

    def editor(self):
        """The one editor on screen."""
        up = [c for c in self.win.open_composes if c.isVisible()]
        self.assertEqual(len(up), 1)
        return up[0]

    def test_a_redraft_and_a_private_message_spare_the_draft(self):
        from fedtail.model import Redraft
        who = self.win.ctx.view.by_id("100").author
        self.core.save_draft("new", {"text": "unfinished", "poll": {"options": ["a", "b"]}},
                             keep=True)
        self.win._redrafted(Redraft(text="deleted", warning="", visibility="unlisted",
                                    language="", reply_to=None, media=0))
        dlg = self.editor()
        self.assertEqual((dlg.text.toPlainText(), dlg.vis.currentData()),
                         ("deleted", "unlisted"))
        self.assertFalse(dlg.poll_btn.isChecked())  # the other draft's
        self.assertEqual(self.aside(), ["unfinished"])
        dlg.text.setPlainText("deleted, mended")  # open, not saved yet
        self.win.write_to(who)
        dlg = self.editor()
        self.assertEqual((dlg.text.toPlainText(), dlg.vis.currentData()),
                         (f"@{who.handle} ", "direct"))
        self.assertEqual(sorted(self.aside()), ["deleted, mended", "unfinished"])
        self.win.compose(text="@someone ")
        self.assertEqual(self.editor().text.toPlainText(), "@someone ")

    def test_begun_while_another_is_on_its_way(self):
        import threading
        from unittest import mock

        from .fakes import FakeApi
        real, go = FakeApi.post_status, threading.Event()
        self.addCleanup(go.set)

        def slow(api, *a, **k):
            go.wait(5)
            return real(api, *a, **k)
        self.win.compose_window()
        first = self.editor()
        first.text.setPlainText("going out")
        with mock.patch.object(FakeApi, "post_status", slow):
            first.send()
            first.reject()
            self.win.write_to(self.win.ctx.view.by_id("100").author)
            second = self.editor()
            self.assertIsNot(second, first)
            second.text.setPlainText("precious")
            second.reject()
            go.set()
            self.assertTrue(self.pump(until=lambda: first.sent) or first.sent)
        self.assertEqual([d["text"] for _k, d, _u in self.core.drafts()], ["precious"])

    def failing(self):
        """post_status that waits for go and refuses → (the patch, go)."""
        import threading
        from unittest import mock

        from fedtail.core.proto import Error

        from .fakes import FakeApi
        go = threading.Event()
        self.addCleanup(go.set)

        def slow(_api, *_a, **_k):
            go.wait(5)
            raise Error(422, "no")
        return mock.patch.object(FakeApi, "post_status", slow), go

    def test_a_failed_one_and_the_one_begun_meanwhile(self):
        from unittest import mock

        from PySide6.QtWidgets import QMessageBox
        patch, go = self.failing()
        self.win.compose_window()
        a = self.editor()
        a.text.setPlainText("A failed")
        with patch, mock.patch.object(QMessageBox, "warning") as said:
            a.send()
            self.assertTrue(a.text.isReadOnly())
            a.reject()
            self.win.compose_window()
            b = next(c for c in self.win.open_composes if c is not a)
            b.text.setPlainText("B rival")
            b.save_draft()
            go.set()
            self.pump(until=lambda: said.called)
        self.assertTrue(a.isVisible())
        self.assertNotEqual(a.key, b.key)
        self.assertEqual(self.core.get_draft(a.key)["text"], "A failed")
        self.assertEqual(self.core.get_draft(b.key)["text"], "B rival")
        self.assertEqual([c for k in (a.key, b.key) for c in self.win.editors(k)], [a, b])
        a.text.setPlainText("")
        a.reject()

    def test_the_line_s_failed_words_wait_in_drafts(self):
        from unittest import mock

        from fedtail.frontends.qt.dock import InputDock
        dock = InputDock(self.win)
        self.addCleanup(dock.deleteLater)
        self.addCleanup(dock._keeper.stop)
        patch, go = self.failing()
        dock.text.setPlainText("IMPORTANT")
        with patch, mock.patch.object(self.win, "error") as said:
            dock.send()
            dock.write_to(self.win.ctx.view.by_id("100").author)
            go.set()
            self.pump(until=lambda: said.called)
        dock.text.setPlainText(dock.text.toPlainText() + "psst")
        dock.keep_draft()
        self.assertEqual(self.aside(), ["IMPORTANT"])
        self.assertIn("psst", self.core.get_draft("new")["text"])

    def test_new_draft_and_drafts_while_it_goes(self):
        """"New draft" and Drafts → Open leave the editor being sent alone."""
        from unittest import mock

        from PySide6.QtWidgets import QMessageBox
        patch, go = self.failing()
        self.win.compose_window()
        a = self.editor()
        a.text.setPlainText("PRECIOUS")
        with patch, mock.patch.object(QMessageBox, "warning") as said:
            a.send()
            a.shelve()
            self.core.save_draft("new", {"text": "waiting"}, keep=True)
            self.win.compose_window(text="waiting", draft=True)
            b = next(c for c in self.win.open_composes if c is not a and c.isVisible())
            self.assertEqual(b.text.toPlainText(), "waiting")
            go.set()
            self.pump(until=lambda: said.called)
        self.assertEqual(a.text.toPlainText(), "PRECIOUS")
        b.reject()
        a.reject()
        self.assertEqual(sorted(d["text"] for _k, d, _u in self.core.drafts()),
                         ["PRECIOUS", "waiting"])

    def test_two_windows_write_two_drafts(self):
        self.core.cfg["ui"]["compose"] = "window"
        self.win.compose_window()
        a = self.editor()
        a.text.setPlainText("aaa")
        a.save_draft()
        self.win.compose_window()
        b = next(c for c in self.win.open_composes if c is not a)
        self.assertEqual(b.text.toPlainText(), "")
        b.text.setPlainText("bbb")
        a.reject()
        b.reject()
        self.assertEqual(sorted(d["text"] for _k, d, _u in self.core.drafts()),
                         ["aaa", "bbb"])

    def test_new_draft_with_autosave_off(self):
        from fedtail.frontends.qt.compose import Compose
        self.core.cfg["post"].update(drafts_autosave=False, drafts_place=True)
        self.addCleanup(self.core.cfg["post"].update, {"drafts_autosave": True})
        dlg = Compose(self.win)
        dlg.text.setPlainText("dear words")
        dlg.shelve()
        self.assertEqual((dlg.text.toPlainText(), self.aside()), ("", ["dear words"]))

    def test_a_draft_opened_takes_the_line_s_words_out(self):
        """They stayed in the line and in Drafts: sent from the line, a copy was left."""
        from fedtail.frontends.qt.dock import InputDock
        dock = InputDock(self.win)
        self.addCleanup(dock.deleteLater)
        self.addCleanup(dock._keeper.stop)
        dock.text.setPlainText("words of the line")
        dock.keep_draft()
        with mock.patch.object(self.win, "dock", dock):
            self.win.make_room("reply:nobody")
            self.assertEqual(dock.text.toPlainText(), "words of the line")
            self.win.make_room("new")
        self.assertEqual((dock.text.toPlainText(), self.aside()), ("", ["words of the line"]))

    def test_the_line_s_answer_goes_on_in_a_quoting_one(self):
        from fedtail.frontends.qt.dock import InputDock
        dock, post = InputDock(self.win), self.win.ctx.view.by_id("100")
        self.addCleanup(dock.deleteLater)
        self.addCleanup(dock._keeper.stop)
        with mock.patch.object(self.win, "dock", dock):
            dock.set_target(post)
            dock.text.setPlainText("my long answer")
            dock.keep_draft()
            self.win.quote_reply(post, "a piece")
            dlg = self.editor()
            self.assertIn("my long answer", dlg.text.toPlainText())
            self.assertIn("a piece", dlg.text.toPlainText())
            self.assertNotIn("my long answer", dock.text.toPlainText())
            dock.set_target(None, fresh=True, restore=False)
            dock._sending, dock._on_way = True, "first"
            dock.text.setPlainText("second words")
            self.win.make_room("new")
            dock._sending = False
        self.assertEqual((dock.text.toPlainText(), self.aside()), ("", ["second words"]))

    def test_erased_and_typed_again_is_kept(self):
        core = self.win.core
        core.save_draft("new", {"text": "the only copy"}, keep=True)
        self.win.compose()
        dlg = self.editor()
        self.assertEqual(dlg.text.toPlainText(), "the only copy")
        for words in ("", "the only copy"):
            dlg.text.setPlainText(words)
            dlg.save_draft(keep=True)
        self.assertEqual(core.get_draft("new")["text"], "the only copy")

    def test_a_draft_opened_is_not_written_anew(self):
        core = self.win.core
        core.save_draft("new", {"text": "mine", "mark": 1}, keep=True)
        self.win.compose()
        editor = self.editor()
        editor.save_draft()
        editor.save_draft(keep=True)
        self.assertEqual(core.get_draft("new"), {"text": "mine", "mark": 1})

    def test_the_line_and_the_full_editor(self):
        from fedtail.frontends.qt.dock import InputDock
        dock = InputDock(self.win)
        self.addCleanup(dock.deleteLater)
        self.addCleanup(dock._keeper.stop)
        self.core.save_draft("new", {"text": "secret", "visibility": "direct"}, keep=True)
        dock.set_visibility("public")
        dlg = dock.to_editor()
        self.assertEqual((dlg.text.toPlainText(), dlg.vis.currentData()),
                         ("secret", "direct"))
        dlg.reject()
        self.core.delete_draft("new")
        dock.text.setPlainText("typed in the line")
        dock.keep_draft()
        dock.to_editor().reject()  # Esc at once
        self.assertEqual([d["text"] for _k, d, _u in self.core.drafts()],
                         ["typed in the line"])
        self.core.delete_draft("new")
        dock.set_visibility("direct")
        dock.text.setPlainText("#cats a secret")
        self.assertIsNone(dock.command())
        dock.send()
        self.pump(until=lambda: self.world.posted)
        self.assertIn("direct", self.world.posted[-1])

    def test_words_taken_to_another_post_leave_no_copy(self):
        from fedtail.frontends.qt.dock import InputDock
        self.world.add(status("101", BOB, minute=2, text="another"), home=True)
        self.core.poll_once()
        dock = InputDock(self.win)
        self.addCleanup(dock.deleteLater)
        self.addCleanup(dock._keeper.stop)
        dock.reply_to(self.win.ctx.view.by_id("100"))
        dock.text.setPlainText(dock.text.toPlainText() + "words")
        dock.keep_draft()
        dock.reply_to(self.win.ctx.view.by_id("101"))
        dock.keep_draft()
        self.assertEqual([k for k, _d, _u in self.core.drafts()], ["reply:101"])

    def test_a_refusal_before_it_went_frees_the_editor(self):
        from unittest import mock

        from PySide6.QtWidgets import QMessageBox

        from fedtail.frontends.qt.dock import InputDock
        dock = InputDock(self.win)
        self.addCleanup(dock.deleteLater)
        self.addCleanup(dock._keeper.stop)
        self.win.compose_window()
        a = self.editor()
        a.text.setPlainText("PRECIOUS")
        dock.text.setPlainText("the line's")
        with mock.patch("fedtail.core.model.chain_parts", side_effect=ValueError("circle")), \
                mock.patch.object(QMessageBox, "warning") as said, \
                mock.patch.object(self.win, "error") as line:
            a.send()
            dock.send()
            self.pump(until=lambda: said.called and line.called)
        self.assertFalse(a.on_way or a.text.isReadOnly() or dock._sending)
        self.assertTrue(a.send_btn.isEnabled() and dock.send_btn.isEnabled())
        a.reject()

    def test_a_draft_taken_back_spares_the_open_editor(self):
        """Drafts, Scheduled → the editor: one open under the same key keeps its words,
        whatever drafts_autosave says."""
        self.core.cfg["post"]["drafts_autosave"] = False
        self.addCleanup(self.core.cfg["post"].update, {"drafts_autosave": True})
        from fedtail.frontends.qt.compose import Compose
        parent = self.win.ctx.view.by_id("100")
        for key, reply in (("new", None), ("reply:100", parent)):
            Compose(self.win, reply_to=reply).show()
            self.editor().text.setPlainText("only in the editor " + key)
            kept = self.core.set_aside(data={"text": "taken back " + key})
            self.win.make_room(key)
            self.win.ctx.view.take_draft(kept, key)
            self.assertIn("only in the editor " + key, self.aside())
            self.assertEqual(self.core.get_draft(key)["text"], "taken back " + key)
        self.win.compose_window(text="taken back new", draft=True)
        self.editor().text.setPlainText("typed over")
        self.win.compose_window(text="taken back new", draft=True)  # shown again
        self.assertIn("typed over", self.aside())

    def test_the_line_s_words_spared(self):
        from fedtail.frontends.qt.dock import InputDock
        who = self.win.ctx.view.by_id("100").author
        dock = InputDock(self.win)
        self.addCleanup(dock.deleteLater)
        self.addCleanup(dock._keeper.stop)  # (its timer outlives the test's core)
        dock.text.setPlainText("a new post, half")
        dock.write_to(who)
        self.assertEqual(self.aside(), ["a new post, half"])
        dock.text.setPlainText(dock.text.toPlainText() + "psst")
        dock.start_with("@someone ")
        self.assertEqual(len(self.aside()), 2)
        self.assertEqual(dock.text.toPlainText(), "@someone ")

    def test_closed_while_sending_a_failure_brings_it_back(self):
        from unittest import mock

        from PySide6.QtWidgets import QMessageBox

        from fedtail.frontends.qt.compose import Compose
        self.core.cfg["post"]["drafts_autosave"] = False
        self.addCleanup(self.core.cfg["post"].update, {"drafts_autosave": True})
        dlg = Compose(self.win)
        dlg.show()
        dlg.text.setPlainText("dear words")
        answer = Future()
        with mock.patch.object(type(dlg.core), "post", lambda *_a, **_k: answer), \
                mock.patch.object(QMessageBox, "warning") as said:
            dlg.send()
            self.assertEqual(self.core.get_draft("new")["text"], "dear words")
            dlg.reject()
            self.pump(0.1)
            self.assertFalse(dlg.isVisible())
            answer.set_exception(OSError("down"))
            self.pump(until=lambda: said.called)
        self.assertTrue(dlg.isVisible())
        self.assertEqual(dlg.text.toPlainText(), "dear words")

    def test_the_line_sends_a_circle_s_draft_to_the_circle(self):
        if self.api is not FakeFriendicaApi:
            self.skipTest("no circles there")
        from fedtail.frontends.qt.dock import InputDock
        dock = InputDock(self.win)
        self.addCleanup(dock.deleteLater)
        self.addCleanup(dock._keeper.stop)  # (its timer outlives the test's core)
        dock.set_visibility("circle:7")  # (a draft of GTK's line: it offers the circles)
        self.assertIn("Friends", dock.vis_btn.toolTip())
        dock.text.setPlainText("to friends")
        dock.send()
        self.pump(until=lambda: self.world.friendica_posts)
        self.assertEqual(self.world.friendica_posts[-1], ("", "7"))
        self.pump(0.5)


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class QtMastodonTest(QtFriendicaTest):
    api = FakeApi

    def test_dislike_button_toggles(self):
        self.assertNotIn(i18n._("dislike"), self.buttons(self.row()))

    def test_origin_title_and_no_dislike_on_a_post_that_cannot(self):
        texts = [x.text() for x in self.row().findChildren(QLabel)]
        # the post itself is from Friendica: the word and the title stay, the button is gone
        self.assertTrue(any("Friendica" in t for t in texts))
        self.assertNotIn(i18n._("dislike"), self.buttons(self.row()))

    def test_editor_title_and_circles(self):
        from fedtail.frontends.qt.compose import Compose
        dlg = Compose(self.win)
        self.addCleanup(dlg.close)
        self.assertTrue(dlg.title.isHidden())
        self.assertFalse(any(dlg.vis.itemText(i).startswith("Circle")
                             for i in range(dlg.vis.count())))
