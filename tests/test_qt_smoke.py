"""Drive the real Qt window against the fake API, offscreen.

Skipped when PySide6 is not installed (CI installs it).
"""

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QTextCursor
    from PySide6.QtWidgets import QApplication
    HAVE_QT = True
except ImportError:
    HAVE_QT = False

from fedtail import i18n  # noqa: E402
from fedtail.core import auth, config, paths  # noqa: E402
from fedtail.core.app import Core  # noqa: E402
from fedtail.protocols.mastodon import adapter  # noqa: E402

from . import fakes  # noqa: E402
from .fakes import BOB, ME, NEWS, FakeApi, status  # noqa: E402

E = adapter.post  # a server's status → what the cards are given (fedtail.model)


def gone(w):
    """Closed, or already deleted by Qt after closing (that's fine too)."""
    try:
        return not w.isVisible()
    except RuntimeError:
        return True


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")

def every_action(menu):
    """A menu's actions, its submenus' too (Author ▸, Thread ▸, More ▸)."""
    for a in menu.actions():
        yield a
        if a.menu() is not None:
            yield from every_action(a.menu())

# tests whose Activity lane takes the follow requests itself: no lane of theirs
NO_REQUESTS_LANE = {"test_an_answered_follow_request_redraws_the_lane_once"}


class QtSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from fedtail.frontends.qt import theme as themes
        from fedtail.frontends.qt.bridge import Bridge
        from fedtail.frontends.qt.window import MainWindow

        i18n.setup("ru")
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        tmp = Path(self._tmp.name)
        FakeApi.world = w = fakes.World()
        mine = w.add(status("010", ME, minute=10, text="мой пост"), home=True)
        w.add(status("011", BOB, minute=11, text="привет"), home=True)
        w.add(status("012", NEWS, minute=12, text="новости"), home=True)
        pic = status("013", BOB, mine["id"], "ME", minute=13, text="коммент")
        pic["media_attachments"] = [{"type": "image", "url": "https://example.test/a.png",
                                     "preview_url": "https://example.test/a_s.png",
                                     "meta": {"small": {"width": 400, "height": 300}}}]
        pic["spoiler_text"] = "осторожно"
        w.add(pic, home=True, mention=True)
        # a reply to someone else whose post is gone; it mentions me, so Home takes it
        # (strangers' talk without me stays out of Home: the config's [lanes.sets])
        talk = status("014", BOB, "gone", "X", minute=14, text="чужой разговор")
        talk["mentions"] = [{"id": "ME", "acct": "mira"}]
        w.add(talk, home=True)
        self.world = w

        cfg, _ = config.validate({"feed": {"first_run_mark_read": False},
                                  "ui": {"start_lane": "last", "arts_mode": False},
                                  # the lanes these tests were written against (0.20)
                                  "lanes": {"enabled": [n for n in fakes.CLASSIC_LANES
                                                if n != "requests" or
                                                self._testMethodName not in NO_REQUESTS_LANE]}})
        p = paths.resolve("t", config=str(tmp / "c.toml"), data=str(tmp / "d"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        self.core = Core(cfg, p, api_class=FakeApi)
        self.core._origin_json = lambda url: None  # tests never reach other servers
        self.bridge = Bridge(self.core)
        self.theme = themes.apply(self.app, cfg)
        self.win = MainWindow(self.core, self.bridge, self.theme)
        self.win.images.get = lambda url, cb, *a, **k: None  # no network in tests
        self.win.show()

    def test_the_login_window_says_how_nostr_goes(self):
        # an npub or a relay typed: one button "Log in to Nostr", no browser, no code
        from fedtail.frontends.qt.login import LoginDialog
        dlg = LoginDialog(self.win)
        self.addCleanup(dlg.deleteLater)
        dlg.show()
        self.assertEqual(dlg.b1.text(), i18n._("login_step1"))
        self.assertFalse(dlg.code.isHidden())
        dlg.server.setText("npub180cvv07tjdrrgpa0j7j7tmnyl2yr6yr7l8j4s3evf6u64th6gkwsyjh6w6 "
                           "wss://relay.example")
        self.assertEqual(dlg.b1.text(), i18n._("login_nostr_go"))
        self.assertTrue(dlg.code.isHidden() and dlg.b2.isHidden() and dlg.hint.isHidden())
        dlg.server.setText("social.example")
        self.assertEqual(dlg.b1.text(), i18n._("login_step1"))
        self.assertFalse(dlg.code.isHidden())
        dlg.close()

    def tearDown(self):
        self.win.quitting = True
        self.win.tray = None
        self.win.hide()
        self.win.deleteLater()
        self.core.shutdown()
        self.pump(0.1)
        self._tmp.cleanup()

    def _window_with(self, **ui):
        """A second window made with more of [ui] (the bars are decided at its making)."""
        from fedtail.frontends.qt.bridge import Bridge
        from fedtail.frontends.qt.window import MainWindow
        self.win.hide()
        was = {k: self.core.cfg["ui"].get(k) for k in ui}
        self.core.cfg["ui"].update(ui)
        self.addCleanup(self.core.cfg["ui"].update, was)
        win = MainWindow(self.core, Bridge(self.core), self.theme)
        win.images.get = lambda url, cb, *a, **k: None
        win.tray = None
        win.show()

        def done():
            win.quitting = True
            win.hide()
            win.deleteLater()
        self.addCleanup(done)
        return win

    def test_the_core_asks_first(self):
        """A Nostr account with no follow list: asked, and begun on "yes" only."""
        from unittest import mock

        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QMessageBox
        ask = {"what": "follow_list", "id": "7", "who": "@bob", "title": "T",
               "text": "<b>Q</b>", "yes": "Begin"}
        win, seen = self._window_with(), []
        for yes in (False, True):
            def pressed(box, yes=yes):
                seen.append((box.text(), box.textFormat()))
                (box.buttons()[0] if yes else box.defaultButton()).click()
            with mock.patch.object(QMessageBox, "exec", pressed), \
                    mock.patch.object(type(win.ctx.view), "follow_anew") as begun, \
                    mock.patch.object(win.bridge, "call"):
                win.on_event("ask_first", ask)
            self.assertEqual(begun.call_count, int(yes))
        self.assertEqual(seen[0], ("<b>Q</b>", Qt.TextFormat.PlainText))

    def test_status_bar_modes(self):
        """ui.status_bar: "off" — the bar never, a message neither, an error all the
        same (it has no other place) for its time; "messages" — hidden, a message brings
        it and its end takes it away; "on" — always there."""
        win = self._window_with(status_bar="off")
        bar = win.statusBar()
        self.assertTrue(bar.isHidden())
        bar.showMessage(i18n._("sent"), 4000)
        self.assertTrue(bar.isHidden())
        bar.showMessage(i18n._("error", err="boom"), 4000)
        self.assertFalse(bar.isHidden())
        self.assertIn("boom", bar.currentMessage())
        bar.clearMessage()
        self.assertTrue(bar.isHidden())
        win = self._window_with(status_bar="messages")
        bar = win.statusBar()
        self.assertTrue(bar.isHidden())
        bar.showMessage(i18n._("sent"), 4000)
        self.assertFalse(bar.isHidden())
        bar.clearMessage()  # (what the timeout does)
        self.assertTrue(bar.isHidden())
        bar.showMessage(i18n._("sent"), 50)
        self.pump(0.3)
        self.assertTrue(bar.isHidden())
        win = self._window_with(status_bar="on")
        self.assertFalse(win.statusBar().isHidden())
        win.statusBar().showMessage(i18n._("sent"), 50)
        self.pump(0.3)
        self.assertFalse(win.statusBar().isHidden())

    def test_tab_bar_off_and_tab_close_off(self):
        """ui.tab_bar = "off": two tabs and the bar stays hidden (auto shows it);
        ui.tab_close = false: no × on a tab."""
        from PySide6.QtWidgets import QWidget
        win = self._window_with(tab_bar="auto", tab_close=False)
        win.tabs.addTab(QWidget(), "a")
        self.assertFalse(win.tabs.tabBar().isHidden())
        self.assertFalse(win.tabs.tabsClosable())
        win = self._window_with(tab_bar="off", tab_close=True)
        win.tabs.addTab(QWidget(), "a")
        win.tabs.addTab(QWidget(), "b")
        self.assertTrue(win.tabs.tabBar().isHidden())
        self.assertTrue(win.tabs.tabsClosable())

    def test_tab_bar_off_in_the_split_layout(self):
        """ui.tab_bar = "off" in the messenger layout: the conversations' bar goes too;
        ui.tab_close = false leaves their chips without a ×."""
        win = self._window_with(layout="split", tab_bar="off", tab_close=False)
        self.assertTrue(win.msg_tabs.isHidden())
        roster = win.roster
        i = win.msg_tabs.addTab("x")
        win.msg_tabs.setTabData(i, ("lane", "home"))
        self.assertTrue(win.msg_tabs.chips[i].close_btn.isHidden())
        win.msg_tabs.removeTab(i)
        roster.close()
        roster.deleteLater()

    def test_a_places_button_keeps_the_page_where_it_was(self):
        """≡ → Lanes, ↓ on a lane mid-page: the page drawn again stays where it was, the
        focus on that lane's ↓ — the focus handed on to the last button scrolled it to
        the end (10.11)."""
        from PySide6.QtWidgets import QPushButton, QScrollArea
        dlg = self.win.open_place("lanes")
        dlg.resize(640, 300)
        self.pump(until=lambda: dlg.page is not None)
        sc = dlg.findChild(QScrollArea)
        bar = sc.verticalScrollBar()
        # laid out (a slow runner took longer than a fixed pause, 18.11): taller than the
        # window, then mid-page, then a ↓ there on the screen
        self.pump(until=lambda: bar.maximum() > 0, timeout=15)
        bar.setValue(bar.maximum() // 2)

        def on_screen(b):
            y = b.mapTo(sc.viewport(), b.rect().center()).y()
            return 0 < y < sc.viewport().height()

        def down():
            return next((b for b in sc.widget().findChildren(QPushButton)
                         if b.text() == "↓" and b.isVisible() and on_screen(b)), None)
        self.pump(until=lambda: down() is not None, timeout=15)
        before = bar.value()
        b = down()
        dlg.activateWindow()
        b.setFocus()
        page0 = dlg.page
        b.click()
        self.pump(until=lambda: dlg.page is not page0)
        self.pump(0.3)
        self.assertLess(abs(bar.value() - before), sc.viewport().height())
        focused = self.app.focusWidget()
        self.assertIsInstance(focused, QPushButton)
        self.assertEqual(focused.text(), "↓")
        dlg.close()

    def test_about_checks_for_updates_now(self):
        """About's "Updates" row: "Check now" asks the website at once, the row says
        the answer and offers the release's page (as GTK's, as the common place's)."""
        from unittest import mock

        from fedtail.frontends.qt.about import AboutDialog
        self.core._own_hosts = lambda: {"social.real-server.org"}  # not made up
        dlg = AboutDialog(self.win)
        self.assertEqual(dlg.update_words.text(), i18n._("about_upd_never"))
        self.assertTrue(dlg.release.isHidden())
        with mock.patch("fedtail.core.remote.get_json", lambda *a, **k: {"version": "9.0.0"}):
            dlg.check.click()
            self.pump(until=lambda: "9.0.0" in dlg.update_words.text())
        self.assertFalse(dlg.release.isHidden())
        self.assertTrue(dlg.check.isEnabled())
        dlg.reject()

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

    def on_page(self, dlg, name, tab=None, rows=None):
        """Wait for a common place to show page `name` (its tab; that many rows)."""
        self.pump(until=lambda: dlg.page is not None and dlg.page.name == name
                  and (tab is None or dlg.page.tab == tab)
                  and (rows is None or len(dlg.page.rows) == rows))
        return dlg.page

    @staticmethod
    def place_btn(dlg, key, act):
        """A row's button on a common place by its row key and action."""
        return next(b for r in dlg.page.rows if r.key == key for b in r.buttons
                    if b.act[1] == act)

    def bridge_wait(self, fut):
        self.pump(until=fut.done)
        return fut.result()

    def test_the_boosters_name_in_the_lines_colour(self):
        """27.11: the booster's name was black on a dark theme — its link said
        "color:inherit", which Qt's rich text doesn't know. Drawn, its letters are the
        line's grey: no pixel of the name darker than the theme's muted colour by far."""
        from PySide6.QtGui import QColor, QImage
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow
        w = self.world
        w.add(status("050", BOB, minute=50, vis="public", text="пост"))
        w.add(dict(status("051", NEWS, minute=51, vis="public"), reblog=w.statuses["050"]))
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        theme = self.win.ctx.theme
        row = PostRow(CardSpec(key="051", entry=E(w.statuses["051"])), self.win.ctx)
        line = next(x for x in row.findChildren(QLabel) if x.objectName() == "boost")
        self.assertNotIn("inherit", line.text())
        self.assertIn(theme.css("muted"), line.text().split("</a>")[0])
        link = line.text()[line.text().index("<a "):line.text().index("</a>") + 4]
        line.setText(link)  # the name alone, drawn as the line draws it
        line.setStyleSheet("QLabel { background: white; }")
        line.adjustSize()
        img = QImage(line.size(), QImage.Format.Format_RGB32)
        img.fill(QColor("white"))
        line.render(img)
        muted = QColor(theme.css("muted"))
        darkest = min((QColor(img.pixel(x, y)).lightness(), (x, y))
                      for x in range(img.width()) for y in range(img.height()))
        self.assertGreaterEqual(darkest[0], muted.lightness() - 40, darkest)
        row.deleteLater()
        self.pump(0.1)

    def test_a_late_post_says_so(self):
        """27.11: a post put at the lane's end because it came late (feed.late_at_end)
        says so on its card, the tip why; the others say nothing of it."""
        from datetime import UTC, datetime

        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow
        st = self.world.add(status("052", BOB, minute=52, vis="public", text="опоздал"))
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        came = datetime(2026, 11, 27, 11, 12, tzinfo=UTC)
        row = PostRow(CardSpec(key="052", entry=E(st), extra={"late": came}), self.win.ctx)
        said = [x for x in row.findChildren(QLabel)
                if x.toolTip() == i18n._("late_mark_tip")]
        self.assertEqual(len(said), 1)
        self.assertIn(self.win.ctx.theme.date(came), said[0].text())
        plain = PostRow(CardSpec(key="052", entry=E(st)), self.win.ctx)
        self.assertFalse([x for x in plain.findChildren(QLabel)
                          if x.toolTip() == i18n._("late_mark_tip")])
        row.deleteLater()
        plain.deleteLater()
        self.pump(0.1)

    def test_a_boosted_comment_counts_its_whole_thread(self):
        """A boost of a comment deep in a thread: its Thread button said the comment's
        own direct replies — none (23.11); once on screen, the whole thread's comments."""
        from PySide6.QtWidgets import QToolButton
        w = self.world
        for sid, up, minute in (("020", None, 20), ("021", "020", 21), ("022", "021", 22),
                                ("023", "020", 23)):
            w.add(status(sid, BOB, up, "B" if up else None, minute=minute, vis="public"))
        w.add(dict(status("030", BOB, minute=30, vis="public"), reblog=w.statuses["022"]),
              home=True)
        self.win.resize(1000, 2400)  # every card on screen at once
        self.win.start()
        self.pump(until=lambda: self.core.me is not None and "home" in self.win.lane_widgets)
        self.core.poll_once()
        lane = self.win.lane_widgets["home"]
        self.pump(until=lambda: "030" in lane.view.rows)
        self.pump(0.5)

        def thread_button():
            return next((b.text() for b in lane.view.rows["030"].findChildren(QToolButton)
                         if b.text().startswith(i18n._("thread"))), None)
        # its own direct replies: none — the number is the thread's (021 022 023)
        lane.view._window_active = lambda: True  # read: the window in front (offscreen)
        lane.view._emit_seen()  # 030 on screen (the window is tall)
        self.pump(until=lambda: thread_button() == i18n._("thread") + " · 3", timeout=10)

    def test_quote_as_a_link_where_quoting_is_not(self):
        """A server without quotes (GoToSocial, 23.11): ⋯ → "Quote as a link" opens a new
        post with the post's address, the cursor on the line below it for my words."""
        from fedtail.frontends.qt.card import CardSpec, PostRow
        from fedtail.frontends.qt.compose import Compose
        st = self.world.add(status("040", BOB, minute=40, vis="public", text="новость"))
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        from PySide6.QtWidgets import QToolButton
        row = PostRow(CardSpec(key="040", entry=E(st)), self.win.ctx)
        row._own_tools()  # the tools over the post, as the mouse comes onto it
        tool = next(b for b in row.findChildren(QToolButton) if b.property("tool") == "quote")
        self.assertEqual(tool.accessibleName(), i18n._("quote_link"))  # no real quote here
        self.core.store.put_statuses([st])  # (a card's post is in the store)
        tool.click()  # as the hand picks it
        self.pump(until=lambda: any(c.isVisible() for c in self.win.findChildren(Compose)))
        ed = next(c for c in self.win.findChildren(Compose) if c.isVisible())
        self.assertEqual(ed.text.toPlainText(), "https://example.test/s/040\n\n")
        self.assertIsNone(ed.reply_to)  # a post of my own, not a reply
        self.assertEqual(ed.text.textCursor().position(), len(ed.text.toPlainText()))
        ed.text.textCursor().insertText("вот это да")
        ed.reject()

    def test_hover_tools_come_once(self):
        """27.11 (Windows: the stack overflowed, twice in a morning; Linux: 1.5 s frozen):
        the mouse onto a post made its tools anew and showed them under the cursor; Qt
        said "the mouse came in" again along the whole chain (the tools before, under the
        mouse, gone) — the post made them anew, showed them… without end. Once per entry
        now; out and in again — anew."""
        from PySide6.QtCore import QEvent, QPoint, QPointF
        from PySide6.QtGui import QCursor, QEnterEvent
        from PySide6.QtWidgets import QApplication, QToolButton, QWidget

        from fedtail.frontends.qt.card import CardSpec, PostRow
        st = self.world.add(status("041", BOB, minute=41, vis="public", text="наведи"))
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        top = QWidget()
        self.addCleanup(top.close)
        top.resize(600, 300)
        row = PostRow(CardSpec(key="041", entry=E(st)), self.win.ctx)
        row.setParent(top)
        row.setGeometry(0, 0, 600, 300)
        QCursor.setPos(QPoint(5000, 5000))  # the mouse away as it comes up
        top.show()
        self.pump(0.2)
        made = []
        real = row._own_tools

        def counted():
            made.append(1)
            if len(made) > 20:
                raise RecursionError("the tools made without end")
            real()
        row._own_tools = counted
        host = row.card if row.card is not None else row
        QCursor.setPos(host.mapToGlobal(QPoint(host.width() - 20, 12)))  # where they come

        def enter():
            at = QPointF(host.width() - 20, 12)
            QApplication.sendEvent(row, QEnterEvent(at, at, QPointF(row.mapToGlobal(at))))
            self.pump(0.1)
        enter()
        self.assertEqual(len(made), 1)
        self.assertTrue(row.own_tools.isVisible())
        self.assertTrue(row.own_tools.findChildren(QToolButton))
        enter()  # still over it: nothing anew
        self.assertEqual(len(made), 1)
        QApplication.sendEvent(row, QEvent(QEvent.Type.Leave))
        self.assertFalse(row.own_tools.isVisible())
        enter()  # in again: made anew (the thread followed meanwhile, say)
        self.assertEqual(len(made), 2)
        QCursor.setPos(QPoint(5000, 5000))
        top.close()
        self.pump(0.1)

    def test_editor_with_two_accounts_opens(self):
        """All accounts in one window: the editor's "From" counted against the server's
        limit before the counter was made — Send and Reply did nothing (issue #3)."""
        from unittest import mock

        from fedtail.frontends.qt.compose import Compose
        view = self.win.ctx.view
        accounts = ([("", "@me@example.test"), ("w", "@me@other.test")], "w")
        with mock.patch.object(view, "post_accounts", return_value=accounts, create=True):
            dlg = Compose(self.win)
        self.assertEqual(dlg.from_box.currentData(), "w")
        self.assertIn("@me@other.test", dlg.windowTitle())
        self.assertTrue(dlg.counter.text().endswith(f"/ {view.post_limit('w', None)}"))
        dlg.from_box.setCurrentIndex(0)
        self.assertIn("@me@example.test", dlg.windowTitle())
        dlg.reject()

    def test_the_editors_buttons_wrap_in_a_narrow_window(self):
        """A screen turned upright: the row under the text squeezed its buttons side by
        side, cut and running into each other (a tester, 01.12). They wrap now, each
        as wide as its words."""
        from PySide6.QtWidgets import QAbstractButton, QComboBox

        from fedtail.frontends.qt.compose import Compose
        dlg = Compose(self.win)
        dlg.resize(460, 640)
        dlg.show()
        self.pump(0.2)
        # the bar: how it goes (left half) and send (right half), wrapped as one
        bar = dlg.vis.parentWidget().parentWidget()
        shown = [w for w in bar.findChildren(QAbstractButton) + bar.findChildren(QComboBox)
                 if w.isVisibleTo(dlg)]
        self.assertGreater(len(shown), 3)
        for w in shown:
            self.assertGreaterEqual(w.width(), w.sizeHint().width(), w.text()
                                    if hasattr(w, "text") else w.currentText())
        tops = {w.mapTo(dlg, w.rect().topLeft()).y() for w in shown}
        self.assertGreater(len(tops), 1)  # more than one row
        dlg.reject()

    def test_one_posts_pictures(self):
        """"Pictures:" — a preset or one's own for this post, the settings untouched
        (a tester, 100): what the button says, the draft keeps it, the sending asks
        fit_media for it."""
        from unittest import mock

        from fedtail.frontends.qt.compose import Compose
        from fedtail.i18n import _
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        dlg = Compose(self.win)
        self.assertEqual(dlg.pics_btn.text(), _("pics_choice", name=_("pics_as_set")))
        dlg.set_pictures("light")
        self.assertEqual(dlg.pics_btn.text(), _("pics_choice", name=_("pics_light")))
        with mock.patch("PySide6.QtWidgets.QInputDialog.getText",
                        return_value=("jpeg 70  480", True)):
            dlg._pics_own()
        self.assertEqual(dlg.pictures, "jpeg 70 480")
        with mock.patch("PySide6.QtWidgets.QInputDialog.getText",
                        return_value=("gif 5", True)):
            dlg._pics_own()
        self.assertEqual(dlg.pictures, "jpeg 70 480")  # not understood: as it was
        self.assertIn("gif 5", dlg.hint.text())
        dlg.text.setPlainText("с картинкой")
        dlg.save_draft()
        self.assertEqual(self.core.get_draft(dlg.key)["pictures"], "jpeg 70 480")
        again = Compose(self.win)  # the draft back: the choice too
        self.assertEqual(again.pictures, "jpeg 70 480")
        seen = {}

        def fit(media, cfg, caps, folder, images=None, pictures=""):
            seen["pictures"] = pictures
            return media
        with mock.patch("fedtail.frontends.common.compose.fit_media", fit):
            again.send()
        self.pump(until=lambda: again.sent, timeout=10)  # (gone before the store closes)
        self.assertEqual(seen["pictures"], "jpeg 70 480")
        self.assertEqual(self.core.cfg["post"]["photo_format"], "webp")  # untouched
        dlg.reject()
        # post.picture_choice off: no chooser
        self.core.cfg["post"]["picture_choice"] = False
        self.addCleanup(self.core.cfg["post"].__setitem__, "picture_choice", True)
        off = Compose(self.win)
        off.show()
        self.pump(0.1)
        self.assertFalse(off.pics_btn.isVisible())
        off.reject()

    def test_a_picture_edited_before_it_goes(self):
        """"Edit the picture…" (a tester, 102): crop, turn, marks — the attachment becomes
        the edited copy (common/imageedit makes it), the reader's file untouched."""
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")
        import tempfile
        from pathlib import Path

        from PySide6.QtCore import Qt

        from fedtail.frontends.qt.compose import Compose
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        pic = tmp / "photo.jpg"
        Image.new("RGB", (400, 200), (90, 90, 90)).save(pic, "JPEG")
        dlg = Compose(self.win)
        dlg.add_paths([str(pic)])
        it = dlg.media.item(0)
        focus = dlg.edit_description(it)
        self.assertTrue(focus.edit_btn.isVisible() or not focus.isVisible())
        ed = focus.edit_picture()
        self.pump(0.1)
        self.assertFalse(ed.canvas.pixmap().isNull())
        ed.set_tool("rect")
        ed._press(0.1, 0.1)
        ed._move(0.5, 0.5)
        ed._release(0.6, 0.6)
        self.assertEqual([m["kind"] for m in ed.marks], ["rect"])
        ed._turn()  # 200×400 now; the mark turned with it
        ed.set_tool("crop")
        ed._press(0.0, 0.0)
        ed._release(1.0, 0.5)
        ed.bright.setValue(150)
        ed.undo()  # the crop undone…
        self.assertIsNone(ed.crop)
        ed.set_crop([0, 0, 1, 0.5])  # …and made again
        ed.accept()
        self.pump(0.1)
        self.assertNotEqual(focus.path, str(pic))
        focus.accept()
        self.pump(0.1)
        got = it.data(Qt.ItemDataRole.UserRole)
        self.assertEqual(got, focus.path)
        with Image.open(got) as im:
            self.assertEqual(im.size, (200, 200))
        with Image.open(pic) as im:
            self.assertEqual(im.size, (400, 200))  # mine untouched
        self.assertEqual(dlg._media_list()[0][0], got)  # the copy is what goes
        # post.picture_editor off: no "Edit the picture…"
        self.core.cfg["post"]["picture_editor"] = False
        self.addCleanup(self.core.cfg["post"].__setitem__, "picture_editor", True)
        self.assertFalse(hasattr(dlg.edit_description(it), "edit_btn"))
        dlg.reject()

    def test_the_picture_editor_is_where_it_can_be_seen(self):
        """"Edit the picture…" by the attached picture (post.picture_edit_button), and in
        the thumbnail's right-click menu: found without a double click."""
        from fedtail.frontends.common import imageedit
        from fedtail.i18n import _
        if not imageedit.available():
            self.skipTest("Pillow is not installed")
        import tempfile
        from pathlib import Path

        from PIL import Image
        from PySide6.QtCore import Qt

        from fedtail.frontends.qt.compose import Compose
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        pic = tmp / "photo.jpg"
        Image.new("RGB", (400, 200), (90, 90, 90)).save(pic, "JPEG")
        dlg = Compose(self.win)
        dlg.show()
        self.assertFalse(dlg.edit_pic_btn.isVisible())  # nothing attached
        dlg.add_paths([str(pic)])
        self.pump(0.1)
        self.assertTrue(dlg.edit_pic_btn.isVisible())
        it = dlg.media.item(0)
        self.assertEqual([a.text() for a in dlg._thumb_menu(it).actions()],
                         [_("alt_title") + "…", _("img_edit")])
        ed = dlg.edit_pic_btn.click() or dlg.picture_editor  # the first when none chosen
        self.pump(0.1)
        self.assertEqual(ed.path, str(pic))
        ed.set_crop([0, 0, 1, 0.5])
        ed.accept()
        self.pump(0.1)
        self.assertNotEqual(it.data(Qt.ItemDataRole.UserRole), str(pic))
        self.assertEqual(dlg._media_list()[0][0], it.data(Qt.ItemDataRole.UserRole))
        # post.picture_edit_button off: no button, the menu all the same
        self.core.cfg["post"]["picture_edit_button"] = False
        self.addCleanup(self.core.cfg["post"].__setitem__, "picture_edit_button", True)
        dlg._media_or_poll()
        self.assertFalse(dlg.edit_pic_btn.isVisible())
        self.assertEqual(len(dlg._thumb_menu(it).actions()), 2)
        dlg.reject()

    def test_later_stands_in_its_row(self):
        """"⏰ Later": the glyph came from an emoji font, taller than the row's, and the
        button stood out of it (a tester's screenshot, 01.12). The theme's clock now."""
        from fedtail.frontends.qt.compose import Compose
        dlg = Compose(self.win)
        dlg.show()
        self.pump(0.1)
        self.assertNotIn("⏰", dlg.later_btn.text())
        self.assertEqual(dlg.later_btn.sizeHint().height(),
                         dlg.more_btn.sizeHint().height())
        # with the theme's own pictures (CI draws fedtail's, here may have none): the same
        dlg.reject()
        # a small font (CI's line is 14 px) and a 16 px clock: still the row's height
        from PySide6.QtGui import QFont, QIcon, QPixmap
        from PySide6.QtWidgets import QApplication
        was = QApplication.font()
        small = QFont(was)
        small.setPixelSize(11)
        QApplication.setFont(small)
        try:
            dlg = Compose(self.win)
            pm = QPixmap(16, 16)
            pm.fill()
            dlg.later_btn.setIcon(QIcon(pm))
            self.assertLess(dlg.later_btn.fontMetrics().height(), 16)
            self.assertEqual(dlg.later_btn.sizeHint().height(),
                             dlg.more_btn.sizeHint().height())
        finally:
            QApplication.setFont(was)
        dlg.reject()

    def test_the_editor_is_laid_out_by_one_idea(self):
        """The bar by the text is what goes INTO the post (marks, then a line, then a
        file, an emoji, a poll, a warning); the strip under it is the attachments' and
        theirs alone; the bottom row is how the post GOES, the rare things in "⋯". A
        column that doesn't fit the text's height gives the insert group a column of its
        own on the other side."""
        from fedtail.frontends.common import imageedit
        if not imageedit.available():
            self.skipTest("no Pillow")
        from PIL import Image
        from PySide6.QtCore import QPoint, QRect
        from PySide6.QtWidgets import QFrame, QToolButton

        from fedtail.frontends.qt.compose import Compose
        self.core.cfg["account"]["markdown"] = "on"
        self.core.cfg["post"]["format_bar"] = "top"
        pic = Path(self._tmp.name) / "p.png"
        Image.new("RGB", (64, 48), "red").save(pic)
        dlg = Compose(self.win)
        dlg.show()
        self.pump(0.1)
        bar = dlg.tool_bar
        inserts = (dlg.attach_btn, dlg.emoji_btn, dlg.poll_btn, dlg.cw_btn)
        for b in inserts:
            self.assertIs(b.parentWidget(), bar)
            self.assertGreater(b.x(), dlg.format_bar.buttons["list"].x())
            self.assertEqual(b.y(), dlg.format_bar.buttons["list"].y())  # one row
        self.assertIs(bar, dlg.format_bar)
        self.assertTrue(dlg.poll_btn.isCheckable() and dlg.cw_btn.isCheckable())
        self.assertTrue(bar.findChild(QFrame, "barLine"))
        # the attachments' strip: only with something attached
        self.assertTrue(dlg.media_box.isHidden())
        dlg.add_paths([str(pic)])
        self.pump(0.1)
        self.assertFalse(dlg.media_box.isHidden())
        for b in (dlg.pics_btn, dlg.sensitive_btn, dlg.detach_btn):
            self.assertTrue(dlg.media_box.isAncestorOf(b))
        # how it goes: the left half, the right half, the rare things behind "⋯"
        self.assertIs(dlg.vis.parentWidget(), dlg.lang.parentWidget())
        self.assertIs(dlg.vis.parentWidget(), dlg.later_btn.parentWidget())
        self.assertIs(dlg.more_btn.parentWidget(), dlg.send_btn.parentWidget())
        self.assertIsNot(dlg.vis.parentWidget(), dlg.send_btn.parentWidget())
        acts = [a for a in dlg.more_menu.actions() if not a.isSeparator()]
        self.assertEqual(acts, [dlg.shelve_btn, dlg.drafts_btn, dlg.discard_btn,
                                dlg.close_act])
        dlg.sent = True
        dlg.reject()
        # no marks: the insert buttons still stand in a row of their own
        self.core.cfg["post"]["format_bar"] = "off"
        dlg = Compose(self.win)
        dlg.show()
        self.pump(0.1)
        self.assertIsNone(dlg.format_bar)
        inserts = (dlg.attach_btn, dlg.emoji_btn, dlg.poll_btn, dlg.cw_btn)
        self.assertEqual(len({b.y() for b in inserts}), 1)
        self.assertIs(dlg.attach_btn.parentWidget(), dlg.tool_bar)
        dlg.reject()

        # a column at the side, in the inline panel (720 x 500): one column while it fits
        self.core.cfg["post"]["format_bar"] = "left"
        self.win.cfg["ui"]["compose"] = "inline"
        self.addCleanup(self.win.cfg["ui"].__setitem__, "compose", "window")
        self.win.resize(1100, 700)
        dlg = Compose(self.win)
        dlg.show()
        dlg.resize(720, 640)  # (the font's height decides at 540: room to spare here)
        self.pump(0.3)
        inserts = (dlg.attach_btn, dlg.emoji_btn, dlg.poll_btn, dlg.cw_btn)

        def clear():
            boxes = [w for w in dlg.findChildren(QToolButton)
                     if w.isVisibleTo(dlg) and w.objectName() == "tool"
                     and dlg.tool_bar.isAncestorOf(w) or w in inserts]
            for i, a in enumerate(boxes):
                for b in boxes[i + 1:]:
                    ga = QRect(a.mapTo(dlg, QPoint(0, 0)), a.size())
                    gb = QRect(b.mapTo(dlg, QPoint(0, 0)), b.size())
                    self.assertFalse(ga.intersects(gb), (a.toolTip(), b.toolTip()))
            return len(boxes)
        for b in inserts:
            self.assertIs(b.parentWidget(), dlg.tool_bar)
        self.assertLess(dlg.tool_bar.geometry().right(), dlg.text.geometry().left())
        self.assertTrue(dlg.side_bar.isHidden())
        self.assertGreaterEqual(clear(), 11)
        # an attachment's strip takes the height: the insert group moves to the other side
        dlg.add_paths([str(pic)])
        self.pump(0.3)
        for b in inserts:
            self.assertIs(b.parentWidget(), dlg.side_bar)
            self.assertGreater(b.mapTo(dlg, QPoint(0, 0)).x(), dlg.text.geometry().right())
        self.assertLess(dlg.format_bar.geometry().right(), dlg.text.geometry().left())
        self.assertGreaterEqual(clear(), 11)
        # taken off: they are back
        dlg.media.item(0).setSelected(True)
        dlg.detach()
        dlg.resize(720, 640)
        self.pump(0.3)
        for b in inserts:
            self.assertIs(b.parentWidget(), dlg.tool_bar)
        self.assertTrue(dlg.side_bar.isHidden())
        self.assertGreaterEqual(clear(), 11)
        dlg.sent = True
        dlg._leave()

    def test_send_pressed_twice_sends_once(self):
        """Ctrl+Enter again while the first is still on its way: the button was dead
        but the shortcut called send() all the same — two posts (24.11)."""
        from concurrent.futures import Future
        from unittest import mock

        from fedtail.frontends.qt.compose import Compose
        dlg = Compose(self.win)
        dlg.text.setPlainText("once")
        held, asked = Future(), []
        with mock.patch.object(self.core, "post", side_effect=lambda *a, **k: (
                asked.append(a), held)[1]):
            dlg.send(alt_checked=True, lang_checked=True)
            dlg.send(alt_checked=True, lang_checked=True)
        self.assertEqual(len(asked), 1)
        held.cancel()
        dlg.sent = True
        dlg._leave()

    def test_whole_flow(self):
        from PySide6.QtWidgets import QPushButton

        from fedtail.frontends.qt.compose import Compose
        from fedtail.frontends.qt.feed import LaneWidget, ThreadWidget

        self.win.start()
        self.pump(until=lambda: self.core.me is not None and "home" in self.win.lane_widgets)
        self.core.poll_once()
        lane = self.win.lane_widgets["home"]
        posts = lambda v: [r for r in v.rows.values() if r.status_id is not None]
        self.pump(until=lambda: len(posts(lane.view)) == 4)  # bot is not in "home"
        self.assertIn("__sep__", lane.view.rows)  # "new below" after my own (read) post
        badge = self.win.lane_items["home"].badge
        self.assertTrue(badge.isVisible() or badge.text())  # unread badge
        self.assertEqual(badge.text(), "3")
        from PySide6.QtWidgets import QToolButton
        buttons = lane.view.rows["011"].findChildren(QToolButton)
        self.assertGreaterEqual(len(buttons), 4)  # reply, fav, thread, open (+ boost if public)
        self.assertTrue(any(b.text().startswith("Ответить") for b in buttons))
        from PySide6.QtWidgets import QLabel
        card = lane.view.rows["011"]
        self.assertFalse([la for la in card.findChildren(QLabel)
                          if la.toolTip() == i18n._("char_count_tip")])  # off by default
        self.core.cfg["ui"]["char_count"] = True  # card.char_count: before Reply
        self.addCleanup(self.core.cfg["ui"].__setitem__, "char_count", False)
        row = card._actions(card.spec.entry)
        first = row.layout().itemAt(0).widget()
        self.assertEqual(first.toolTip(), i18n._("char_count_tip"))
        self.assertRegex(first.text(), r"^\d+ ")
        row.deleteLater()

        # reply context strip gets filled in once parents arrive
        self.pump(until=lambda: self.core.parent_of(self.core.store.get_status("014")) == "missing")
        self.win.select_lane("bots")
        bots = self.win.lane_widgets["bots"]
        self.assertIsInstance(bots, LaneWidget)
        self.assertEqual(len(bots.view.rows), 1)

        self.win.select_lane("replies")
        self.assertEqual(len(self.win.lane_widgets["replies"].view.rows), 1)
        self.win.select_lane("requests")

        # thread opens as a tab, as a tree
        self.win.on_link("fedtail:thread/013")
        tab = self.win.tabs.currentWidget()
        self.assertIsInstance(tab, ThreadWidget)
        self.pump(until=lambda: len(tab.view.rows) == 2)
        self.assertEqual(tab.view.rows["013"].spec.depth, 1)

        # fav updates the card everywhere
        self.win.on_link("fedtail:fav/011")
        self.pump(until=lambda: self.core.store.get_status("011")["favourited"])

        # mark all read
        lane.mark_all_read()
        self.pump(until=lambda: self.core.unread_count("home") == 0)

        # reply with a draft that survives closing the window
        # (the dialogs are really shown: a hidden QDialog closes differently,
        #  which is how "Sending…" got stuck on screen once)
        dlg = Compose(self.win, self.core.store.get_status("013"))
        dlg.show()
        self.assertTrue(dlg.text.toPlainText().startswith("@bob@social.example"))
        self.assertEqual(dlg.vis.currentData(), "followers")
        dlg.text.setPlainText("@bob@social.example ага")
        dlg.close()  # the window's X
        self.assertFalse(dlg.isVisible())
        self.assertEqual(self.core.get_draft("reply:013")["text"], "@bob@social.example ага")
        dlg = Compose(self.win, self.core.store.get_status("013"))
        dlg.show()
        self.assertEqual(dlg.text.toPlainText(), "@bob@social.example ага")
        dlg.send()
        self.pump(until=lambda: self.world.posted)
        self.pump(until=lambda: gone(dlg))
        self.pump(until=lambda: self.core.get_draft("reply:013") is None)
        self.assertEqual(self.world.posted[-1][2], "013")

        # reply with quotes, sentence by sentence: the second goes into the open reply
        st013 = self.core.store.get_status("013")
        self.win.quote_reply(st013, "Первое.", False)
        dlg = self.win.open_composes[-1]
        self.assertTrue(dlg.text.toPlainText().endswith("\n> Первое.\n\n"))
        dlg.text.insertPlainText("да")
        self.win.quote_reply(st013, "Второе.", False)
        self.assertIs(self.win.open_composes[-1], dlg)  # no second reply
        self.assertTrue(dlg.text.toPlainText().endswith("> Первое.\n\nда\n\n> Второе.\n\n"))
        dlg.reject()

        # a new post: the dialog closes and the post opens as a thread
        dlg = Compose(self.win)
        dlg.show()
        dlg.text.setPlainText("новый пост")
        self.assertEqual(dlg.lang.currentData(), "")  # post.language = "": as in settings
        self.assertEqual([dlg.lang.itemData(i) for i in range(dlg.lang.count())],
                         ["", "ru", "en", "ka", "uk", "\x00other"])  # "Another…" last
        dlg.set_language("ka")
        dlg.send()
        self.pump(until=lambda: gone(dlg))
        self.assertEqual(self.world.posted[-1][:3], ("новый пост", "private", None))
        self.assertEqual(self.world.languages[-1], "ka")

        # the formatting buttons (post.format_bar): Markdown around the selection, off again
        self.core.cfg["account"]["markdown"] = "on"  # the server understands it
        self.core.cfg["post"]["format_bar"] = "left"
        dlg = Compose(self.win)
        dlg.show()
        self.assertIsNotNone(dlg.format_bar)
        self.pump(0.1)
        # a column at the left of the text
        self.assertLess(dlg.format_bar.geometry().right(), dlg.text.geometry().left())
        self.assertGreater(dlg.format_bar.buttons["list"].y(),
                           dlg.format_bar.buttons["bold"].y())
        dlg.text.setPlainText("say hi 😀 now")
        c = dlg.text.textCursor()
        c.setPosition(4)
        c.setPosition(9, QTextCursor.MoveMode.KeepAnchor)  # "hi 😀": 😀 is two in Qt
        dlg.text.setTextCursor(c)
        dlg.format_bar.buttons["bold"].click()
        self.assertEqual(dlg.text.toPlainText(), "say **hi 😀** now")
        self.assertEqual(dlg.text.textCursor().selectedText(), "hi 😀")
        dlg.format_bar.buttons["bold"].click()
        self.assertEqual(dlg.text.toPlainText(), "say hi 😀 now")
        dlg.text.undo()
        self.assertEqual(dlg.text.toPlainText(), "say **hi 😀** now")  # one step of undo
        dlg.format_bar.buttons["quote"].click()
        self.assertTrue(dlg.text.toPlainText().startswith("> say"))
        dlg.reject()
        self.core.cfg["post"]["format_bar"] = "bottom"  # a row under the text
        dlg = Compose(self.win)
        dlg.show()
        self.pump(0.1)
        self.assertGreater(dlg.format_bar.geometry().top(), dlg.text.geometry().bottom())
        self.assertEqual(dlg.format_bar.buttons["list"].y(),
                         dlg.format_bar.buttons["bold"].y())
        dlg.reject()
        self.core.cfg["post"]["format_bar"] = "off"
        dlg = Compose(self.win)
        self.assertIsNone(dlg.format_bar)
        dlg.reject()
        self.core.cfg["post"]["format_bar"] = "left"
        self.core.cfg["account"]["markdown"] = "off"  # a server without Markdown: none
        dlg = Compose(self.win)
        self.assertIsNone(dlg.format_bar)
        dlg.reject()
        self.core.cfg["account"]["markdown"] = "auto"

        # a poll: choices, how long, one or several
        dlg = Compose(self.win)
        dlg.show()
        dlg.text.setPlainText("что выбрать?")
        dlg.poll_btn.setChecked(True)
        self.assertTrue(dlg.poll_box.isVisible())
        self.assertFalse(dlg.attach_btn.isEnabled())  # pictures or a poll
        dlg.poll_options[0].setText("GoToSocial")
        dlg.poll_options[1].setText("Mastodon")
        dlg.poll_multiple.setChecked(True)
        dlg.send()
        self.pump(until=lambda: gone(dlg))
        self.assertEqual(self.world.extras[-1]["poll"],
                         {"options": ["GoToSocial", "Mastodon"], "expires_in": 86400,
                          "multiple": True})

        # a quote: the quoted post shown above, its id sent; who may quote mine from config
        self.core.cfg["post"]["quote_policy"] = "followers"
        dlg = Compose(self.win, quote=self.core.store.get_status("011"))
        dlg.show()
        self.assertEqual(dlg.key, "quote:011")
        dlg.text.setPlainText("вот это")
        dlg.send()
        self.pump(until=lambda: gone(dlg))
        self.assertEqual(self.world.extras[-1]["quote"], "011")
        self.assertEqual(self.world.extras[-1]["quote_policy"], "followers")
        self.core.cfg["post"]["quote_policy"] = ""

        # later: the server keeps it; the list shows it and can cancel it
        dlg = Compose(self.win)
        dlg.show()
        dlg.text.setPlainText("утром")
        dlg.ask_schedule().accept()
        self.pump(until=lambda: gone(dlg))
        self.assertEqual(self.world.scheduled[-1]["params"]["text"], "утром")
        self.assertTrue(self.world.scheduled[-1]["scheduled_at"].endswith("Z"))
        sched, lst = self.win.show_scheduled()
        self.pump(until=lambda: lst.count() and "утром" in lst.item(0).text())
        lst.setCurrentRow(0)
        next(b for b in sched.findChildren(QPushButton)).click()
        self.pump(until=lambda: not self.world.scheduled)
        sched.close()

        # @names and #tags complete: the people seen in the lanes, then the server's
        dlg = Compose(self.win)
        dlg.show()
        self.core.store.people_counts()
        dlg.text.setPlainText("привет @bo")
        cur = dlg.text.textCursor()
        cur.movePosition(cur.MoveOperation.End)
        dlg.text.setTextCursor(cur)
        dlg._suggest_tags()
        offered = dlg._tag_model.stringList()
        self.assertTrue(any(x.startswith("@bob@social.example") for x in offered), offered)
        dlg._put_tag(offered[0])
        self.assertEqual(dlg.text.toPlainText(), "привет @bob@social.example ")
        self.core.cfg["post"]["complete_mentions"] = False
        dlg.text.setPlainText("@bo")
        dlg.text.moveCursor(cur.MoveOperation.End)
        dlg._suggest_tags()
        self.assertFalse(dlg.tag_completer.popup().isVisible())
        self.core.cfg["post"]["complete_mentions"] = True
        self.core._emoji = [{"shortcode": "blobcat"}, {"shortcode": "catjam"}]
        dlg.text.setPlainText("ну :cat")
        dlg.text.moveCursor(cur.MoveOperation.End)
        dlg._suggest_tags()
        got = dlg._tag_model.stringList()
        self.assertEqual(got[:2], [":catjam:", ":blobcat:"])  # the server's first
        self.assertIn("🐱 :cat:", got)  # then the standard ones (post.emoji_standard)
        dlg._put_tag(":catjam:")
        self.assertEqual(dlg.text.toPlainText(), "ну :catjam: ")
        dlg.text.setPlainText("в 12:30")
        dlg.text.moveCursor(cur.MoveOperation.End)
        self.assertEqual(dlg._token_at_cursor(), (None, None))
        dlg.reject()

        # the content warning field hides until asked for
        dlg = Compose(self.win)
        dlg.show()
        self.assertFalse(dlg.cw.isVisible())
        dlg.cw_btn.setChecked(True)
        self.assertTrue(dlg.cw.isVisible())
        dlg.reject()

        # dropped / pasted pictures become attachments, once each, within the limit
        from PySide6.QtCore import QMimeData, QUrl
        from PySide6.QtGui import QColor, QImage

        from fedtail.frontends.qt.compose import media_paths, save_image
        img = QImage(40, 30, QImage.Format.Format_RGB32)
        img.fill(QColor("#2a86c4"))
        saved = save_image(self.core, img)
        self.assertTrue(saved and saved.endswith(".png"))
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(saved), QUrl.fromLocalFile("/tmp/notes.txt")])
        self.assertEqual([str(Path(p)) for p in media_paths(mime)], [str(Path(saved))])
        dlg = Compose(self.win, attach=[saved])
        dlg.show()
        self.assertEqual(dlg.media.count(), 1)
        self.assertTrue(dlg._take(mime))
        self.assertEqual(dlg.media.count(), 1)  # the same file isn't added twice
        raw = QMimeData()
        raw.setImageData(img)
        self.assertTrue(dlg._take(raw))
        self.assertEqual(dlg.media.count(), 2)
        dlg.reject()
        self.core.delete_draft(dlg.key)
        self.pump(0.1)

        # Esc closes too
        dlg = Compose(self.win)
        dlg.show()
        dlg.reject()
        self.assertFalse(dlg.isVisible())

        # Esc: first the find bar, then every lane closes behind the curtain; nothing
        # is marked read meanwhile; a click on a lane (or Enter) opens it again
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtWidgets import QApplication

        def key(k):
            for t in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                QApplication.sendEvent(self.win, QKeyEvent(t, k, Qt.KeyboardModifier.NoModifier))

        def esc():
            key(Qt.Key.Key_Escape)
        self.win.select_lane("home")
        self.win.find_bar.open()
        esc()
        self.assertFalse(self.win.find_bar.isVisible())
        self.assertFalse(self.win.curtain_shown())
        esc()
        self.pump(0.1)
        self.assertTrue(self.win.curtain_shown())
        self.assertTrue(self.win.isVisible())
        self.assertIsNone(self.core._active_lane)
        self.assertFalse(self.win.lane_widgets["home"].view.isVisible())  # nothing "seen"
        key(Qt.Key.Key_Return)
        self.pump(0.1)
        self.assertFalse(self.win.curtain_shown())
        esc()
        self.win.select_lane("replies")
        self.pump(0.1)
        self.assertFalse(self.win.curtain_shown())
        self.assertEqual(self.win.current_lane(), "replies")
        self.win.cfg["ui"]["esc"] = "tray"  # the old way, by a flag
        esc()
        self.pump(0.1)
        self.assertTrue(not self.win.isVisible() or self.win.isMinimized())
        self.win.cfg["ui"]["esc"] = "curtain"
        self.win.showNormal()
        self.pump(0.1)
        self.win.select_lane("home")

        # a picture that won't load: the preview is tried, then the card says so
        from PySide6.QtGui import QImage

        from fedtail.frontends.qt.images import Images
        imgs = Images(self.core, self.win.bridge)
        good = QImage(8, 8, QImage.Format.Format_RGB32)

        def fake_download(url, _side, _patient=False, _big=False):
            if "broken" in url:
                raise OSError("timeout")
            return good
        imgs._download = fake_download
        got, failed = [], []
        imgs.get("https://x/broken.png", got.append, failed=lambda: failed.append(1))
        imgs.get("https://x/ok.png", got.append, failed=lambda: failed.append(1))
        self.pump(until=lambda: failed and got)
        self.assertEqual((len(got), len(failed)), (1, 1))
        # asked again right away: no new download, it fails at once
        calls = []
        imgs._download = lambda url, side, patient=False, big=False: calls.append(url) or good
        imgs.get("https://x/broken.png", got.append, failed=lambda: failed.append(1))
        self.assertEqual((calls, len(failed)), ([], 2))
        imgs.broken["https://x/broken.png"] -= Images.RETRY_AFTER + 1  # time passed
        imgs.get("https://x/broken.png", got.append, failed=lambda: failed.append(1))
        # it comes: to this card, and to the two that had given up on it
        self.pump(until=lambda: len(got) == 4)
        self.assertNotIn("https://x/broken.png", imgs.broken)

        # a network failure gets a second, patient try before it counts as broken
        imgs.SECOND_TRY_AFTER = 50
        tries = []

        def slow_server(url, _side, patient=False, _big=False):
            tries.append(patient)
            if not patient:
                imgs.why[url] = ("network", "ReadTimeout")
                raise OSError("timeout")
            return good
        imgs._download = slow_server
        late = []
        imgs.get("https://x/slow.png", late.append, failed=lambda: late.append(None))
        self.pump(until=lambda: late)
        self.assertEqual(tries, [False, True])
        self.assertIsNotNone(late[0])

        # a preview that gave up is asked again once its original comes (the viewer)
        ready = {"now": False}

        def fetching(url, _side, patient=False, _big=False):
            if "prev" in url and not ready["now"]:
                imgs.why[url] = ("format", "?")  # not a network error: no second try
                raise OSError("not yet")
            return good
        imgs._download = fetching
        shown, gave_up = [], []
        imgs.get("https://x/prev.png", shown.append, failed=lambda: gave_up.append(1),
                 original="https://x/full.png")
        self.pump(until=lambda: gave_up)
        ready["now"] = True
        imgs.get("https://x/full.png", lambda pm: None, 4000)
        self.pump(until=lambda: shown)

        # the memory cache keeps to its budget in bytes, dropping the oldest first
        from PySide6.QtGui import QPixmap
        imgs.mem_budget = 3 * 100 * 100 * 4
        for i in range(5):
            pm = QPixmap(100, 100)
            imgs._remember((f"u{i}", 1200), pm)
        self.assertEqual(list(k for k, _s in imgs.mem), ["u2", "u3", "u4"])
        self.assertLessEqual(imgs.mem_bytes, imgs.mem_budget)

        # saving takes the original from the cache, never overwrites
        import hashlib
        url = "https://x/cat.png"
        (imgs.cache_dir / hashlib.sha1(url.encode()).hexdigest()).write_bytes(b"PNGDATA")
        folder = Path(self._tmp.name) / "saved"
        first = self.bridge_wait(imgs.save(url, folder))
        second = self.bridge_wait(imgs.save(url, folder))
        self.assertEqual((first.name, second.name), ("cat.png", "cat-1.png"))
        self.assertEqual(first.read_bytes(), b"PNGDATA")

        # lists: a block under the lanes, a lane each, ticks in a post's menu
        from PySide6.QtWidgets import QMenu
        self.bridge_wait(self.core.create_list("Друзья", add="B"))
        self.pump(until=lambda: any(n.startswith("list:") for n in self.win.lane_items))
        name = next(n for n in self.win.lane_items if n.startswith("list:"))
        self.win.select_lane(name)
        self.pump(0.2)
        self.assertEqual(self.win.lane_widgets[name].header.title.text().strip("= "),
                         "Друзья")
        menu = QMenu()
        self.win.fill_list_menu(menu, adapter.account({"id": "B"}))
        ticks = [a for a in menu.actions() if a.isCheckable()]
        self.assertEqual([(a.text(), a.isChecked()) for a in ticks], [("Друзья", True)])
        # someone not followed: the ticks are dead, a "click" sends nothing
        import time as _time

        from fedtail.frontends.qt.window import list_open
        self.assertFalse(list_open(None, set()))  # not known yet: dead too
        self.assertTrue(list_open(None, {"l1"}))  # already inside: may be taken out
        self.core._relations["STRANGER"] = (_time.monotonic(), {"following": False})
        menu = QMenu()
        self.win.fill_list_menu(menu, adapter.account({"id": "STRANGER"}))
        ticks = [a for a in menu.actions() if a.isCheckable()]
        self.assertTrue(ticks and not any(a.isEnabled() for a in ticks))
        sent = []
        real_set = self.core.set_in_list
        self.core.set_in_list = lambda *a: sent.append(a) or real_set(*a)
        ticks[0].setChecked(True)
        self.pump(0.1)
        self.core.set_in_list = real_set
        self.assertEqual(sent, [])
        self.bridge_wait(self.core.delete_list(name[len("list:"):]))
        self.pump(until=lambda: name not in self.win.lane_items)
        self.win.select_lane("home")

        # activity: favourites of one post gather in one row — Activity is a lane like
        # any other (a lane of rules taking events), drawn by the same LaneWidget
        from fedtail.frontends.qt.card import EventRow
        from fedtail.frontends.qt.feed import LaneWidget
        mine = self.core.store.get_status("012") or {"id": "012"}
        self.world.act("x1", "favourite", fakes.BOB, mine, minute=1)
        self.world.act("x2", "favourite", fakes.NEWS, mine, minute=2)
        self.world.act("x3", "follow", fakes.NEWS, minute=3)
        self.core.poll_once()  # first fetch of activity: history
        self.world.act("x4", "reblog", fakes.BOB, mine, minute=4)
        self.core.poll_once()
        self.pump(0.2)
        self.assertEqual(self.core.activity_unread(), 1)
        self.win.select_lane("activity")
        aw = self.win.lane_widgets["activity"]
        self.assertIsInstance(aw, LaneWidget)
        self.pump(until=lambda: any(isinstance(r, EventRow) for r in aw.view.rows.values()))
        # feed.order = "oldest_first" here too: the newest comes last, below
        kinds = [aw.view.rows[k].card.property("kind") for k in aw.view.order
                 if isinstance(aw.view.rows.get(k), EventRow)]
        self.assertEqual(kinds, ["favourite", "follow", "reblog"])
        two = next(aw.view.rows[k] for k in aw.view.order
                   if isinstance(aw.view.rows.get(k), EventRow) and
                   aw.view.rows[k].card.property("kind") == "favourite")
        self.assertEqual(len(two.spec.extra["event"]), 2)  # two likes, one row
        # the words take the height they need (a plain QLabel lost its last line deep in
        # the layouts), the × is as wide as the theme's padding needs
        from PySide6.QtWidgets import QLabel, QPushButton

        from fedtail.frontends.qt.card import WrapLabel
        for lab in two.card.findChildren(QLabel):
            self.assertIsInstance(lab, WrapLabel)
        x = next(b for b in two.card.findChildren(QPushButton) if b.text() == "×")
        self.assertGreaterEqual(x.width(), x.sizeHint().width())
        # seen is what is on screen, as for posts: the window in the background — not
        # yet; the reader looking at it — the rows on screen count, the events seen
        aw.view._window_active = lambda: False
        aw.view._touched_at = 0.0
        aw.view._emit_seen()
        self.assertEqual(self.core.activity_unread(), 1)
        aw.view._window_active = lambda: True
        aw.view._emit_seen()
        self.pump(until=lambda: self.core.activity_unread() == 0)
        del aw.view._window_active
        self.win.select_lane("home")

        # diagnostics: Qt messages into the log, widget counts in the stats line
        from PySide6.QtCore import qInstallMessageHandler

        from fedtail import diag
        from fedtail.frontends.qt import diagnostics
        dog, beat = diagnostics.install(self.app, self.win, self.core.cfg)
        snap = diag.stats()
        self.assertGreater(snap["qt.widgets"], 10)
        self.assertIn("core.statuses", snap)
        dog.stop()
        beat.stop()
        qInstallMessageHandler(None)

        # someone's profile inside the app: info card, follow; a click on the name
        # in their own tab goes back up to it; hashtags open a tab of their own
        from fedtail.frontends.qt.feed import AccountWidget, TagWidget
        self.win.on_link("fedtail:account/B")
        prof = self.win.tabs.currentWidget()
        self.assertIsInstance(prof, AccountWidget)
        self.pump(until=lambda: prof.acc is not None and prof._info_layout.count())
        from PySide6.QtWidgets import QPushButton as _Btn
        follow = next(b for b in prof.info.findChildren(_Btn)  # the button itself
                      if b.text() == i18n._("follow"))
        follow.click()
        self.pump(until=lambda: prof.relation.following)
        self.win.on_link("fedtail:account/B")  # same tab: no new one
        self.assertIs(self.win.tabs.currentWidget(), prof)
        # a narrow window: the buttons wrap onto more lines, none is squeezed
        from PySide6.QtWidgets import QPushButton
        self.win.resize(700, 700)

        def fit():
            shown = [b for b in prof.info.findChildren(QPushButton) if b.isVisible()]
            return shown and all(b.mapTo(prof.info, b.rect().topRight()).x() <=
                                 prof.info.width() for b in shown)
        try:
            self.pump(until=fit, timeout=10)  # a slow machine relays them out a moment later
        except AssertionError:
            pass  # what is wrong — said below, button by button
        btns = [b for b in prof.info.findChildren(QPushButton) if b.isVisible()]
        every = prof.info.findChildren(QPushButton)
        self.assertTrue(btns, f"no button shown of {len(every)}; window {self.win.width()}")
        for b in btns:
            right = b.mapTo(prof.info, b.rect().topRight()).x()
            said = (f"{b.text()!r}: w {b.width()} hint {b.sizeHint().width()} right {right}"
                    f" card {prof.info.width()} window {self.win.width()}")
            self.assertGreaterEqual(b.width(), b.sizeHint().width(), said)
            self.assertLessEqual(right, prof.info.width(), said)  # and none sticks out
        self.win.on_link("fedtail:tagall/linux")  # the tag's menu: "#linux everywhere"
        tag_tab = self.win.tabs.currentWidget()
        self.assertIsInstance(tag_tab, TagWidget)
        # muted in one click, and shown again (into the filter of muted hashtags)
        self.assertEqual(tag_tab.mute_btn.text(), i18n._("tag_mute_btn"))
        tag_tab.mute_btn.click()
        self.pump(until=lambda: self.core.tag_muted("linux"))
        self.pump(until=lambda: tag_tab.mute_btn.text() == i18n._("tag_unmute_btn"))
        tag_tab.mute_btn.click()
        self.pump(until=lambda: not self.core.tag_muted("linux"))
        self.win.close_tab(self.win.tabs.currentIndex())
        self.win.close_tab(self.win.tabs.indexOf(prof))

        # search: people with a Follow button, tags; followers lists from a profile
        from fedtail.frontends.qt.feed import AccountRow, PeopleWidget, SearchWidget, TagRow
        self.win.open_search("bob")
        search = self.win.tabs.currentWidget()
        self.assertIsInstance(search, SearchWidget)
        self.pump(until=lambda: search.box.findChildren(AccountRow))
        row = search.box.findChildren(AccountRow)[0]
        was = row.relation.following
        # the button only: bob unfollowed would take his posts out of Home
        # (feed.forget_unfollowed), and the flow below reads them there
        self.core.cfg["feed"]["forget_unfollowed"] = False
        row._toggle()
        self.pump(until=lambda: row.relation.following != was)
        self.core.cfg["feed"]["forget_unfollowed"] = True
        search.run("#lin")
        self.pump(until=lambda: search.box.findChildren(TagRow))
        self.win.open_people(adapter.account({"id": "ME", "acct": "mira"}), "followers")
        self.assertIsInstance(self.win.tabs.currentWidget(), PeopleWidget)
        self.win.close_tab(self.win.tabs.currentIndex())
        self.win.close_tab(self.win.tabs.indexOf(search))

        # the sidebar in sections; Alt+N counts lanes, not headers; browse lanes
        self.assertEqual(self.win.lane_order[:4], ["federated", "home", "local", "bots"])
        self.assertIn("federated", self.win.lane_order)
        self.win.select_lane("federated")
        self.pump(0.2)
        self.assertEqual(self.core._active_lane, "federated")
        self.win.select_lane("home")

        if os.name != "nt":  # the fake notify-send is a shell script
            # notifications go out through notify-send (a fake one here that records its
            # arguments), and stay quiet only about the lane that's on screen
            import stat
            rec = Path(self._tmp.name) / "notify-args"
            fake = Path(self._tmp.name) / "notify-send"
            fake.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" >> {rec}\n")
            fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
            n = self.win.notifier
            n.notify_send, n.backend = str(fake), "desktop"
            reply = self.core.store.get_status("013")
            n.notify([("replies", reply)])
            self.pump(until=lambda: rec.exists() and "--wait" in rec.read_text("utf-8"))
            args = rec.read_text("utf-8").splitlines()
            self.assertIn("--app-name=FedTail", args)
            self.assertTrue(any(a.startswith("--action=open=") for a in args))
            rec.unlink()
            self.win.select_lane("replies")
            self.pump(0.1)
            self.win.isActiveWindow = lambda: True  # the reader is looking at that lane
            n.notify([("replies", reply)])
            n.notify([("mentions", reply)])
            self.pump(until=lambda: rec.exists())
            self.pump(0.3)
            text = rec.read_text("utf-8")
            self.assertEqual(text.count("--wait"), 1)  # only the mention
            del self.win.isActiveWindow
            self.win.select_lane("home")

        # silence: a filter added in the dialog, a mute from a post's menu, a post folded
        # by a "warn" filter
        from fedtail.frontends.qt.card import CardSpec, PostRow
        dlg = self.win.open_place("silence", tab="filters")  # the common place
        self.on_page(dlg, "silence", "filters", rows=0)
        dlg.fields["words"][1].setText("крипта, nft")
        dlg.press(dlg.page.submit)
        self.on_page(dlg, "silence", "filters", rows=1)
        dlg.press(self.place_btn(dlg, dlg.page.rows[0].key, "filter_delete"))
        self.on_page(dlg, "silence", "filters", rows=0)
        from fedtail.frontends.qt.dialogs import Choose
        self.win.on_link("fedtail:mute/013")  # how long first
        ask = next(w for w in self.win.findChildren(Choose) if w.isVisible())
        ask.radios[1].setChecked(True)  # an hour
        ask.tick.setChecked(True)       # posts only
        ask.accept()
        self.pump(until=lambda: "B" in self.core.muted)
        self.assertEqual(self.world.mute_terms["B"], {"duration": 3600, "notifications": False})
        dlg.go("silence", tab="muted")
        self.on_page(dlg, "silence", "muted", rows=1)
        dlg.press(self.place_btn(dlg, "B", "unmute"))
        self.pump(until=lambda: "B" not in self.core.muted)
        dlg.close()
        folded = dict(self.core.store.get_status("013"),
                      filtered=[{"filter": {"title": "шум", "filter_action": "warn"}}])
        row = PostRow(CardSpec(key="x", entry=E(folded)), self.win.ctx)
        self.assertFalse(row.cw_open)

        # editing my post: the editor fetches what I typed, sends the change, the card
        # gets "edited" with the versions behind it
        mine = self.world.add(status("120", ME, text="очепятка"), home=True)
        self.core.store.put_statuses([mine])
        dlg = Compose(self.win, edit=mine)
        dlg.show()
        self.pump(until=lambda: dlg.text.toPlainText() == "очепятка")
        self.assertFalse(dlg.vis.isEnabled())
        dlg.add_paths(["/tmp/pasted.png"])  # a paste, a drop: an edit sends no new picture
        self.assertEqual(dlg.media.count(), 0)
        self.assertEqual(dlg.hint.text(), i18n._("edit_media_kept"))
        dlg.text.setPlainText("опечатка")
        dlg.send()
        self.pump(until=lambda: "опечатка" in self.core.store.get_status("120")["content"])
        self.pump(until=lambda: gone(dlg))
        edited = self.core.store.get_status("120")
        self.assertTrue(edited.get("edited_at"))
        self.win.show_history(edited)
        self.pump(0.3)

        # Debug → Federation status: my server, what keeps failing, live while open
        self.win.federation_status()
        fed = self.win._fed_dlg
        from PySide6.QtWidgets import QTextBrowser
        view = fed.findChild(QTextBrowser)
        self.pump(until=lambda: "Моя нода" in view.toPlainText())
        self.win.federation_status()  # asked again: the same window, in front
        self.assertIs(self.win._fed_dlg, fed)
        fed.close()

        # someone else's file or share address never reaches the desktop (on Windows
        # file://host/share alone hands the login's hash to that host)
        from fedtail.frontends.qt import opener
        self.assertFalse(opener.open_link("file://attacker.example/share/x.png"))
        self.win.open_url("file:///etc/passwd")
        self.assertEqual(self.win.statusBar().currentMessage(), i18n._("link_refused"))
        # the server not answering: said (common/connecting, as every interface), and
        # connected again in 20 s
        from unittest import mock
        with mock.patch("fedtail.frontends.qt.window.QTimer.singleShot") as later:
            self.win._connect_failed("ReadTimeout: Read timed out")
        self.assertIn("Read timed out", self.win.statusBar().currentMessage())
        self.assertEqual(later.call_args[0][0], 20_000)

        # conversations view: one card per thread, the line about the rest
        self.win.select_lane("replies")
        lane = self.win.lane_widgets["replies"]
        self.pump(0.2)
        lane.set_view("conversations")
        self.pump(0.2)
        keys = [k for k in lane.view.order if not k.startswith("__")]
        self.assertTrue(keys and all(k.startswith("conv:") for k in keys))
        self.assertTrue(self.core.choice("conversations.replies"))
        lane.set_view("feed")
        self.pump(0.2)
        self.assertFalse(any(k.startswith("conv:") for k in lane.view.order))
        self.win.select_lane("home")

        # the command line, Point-style
        bar = self.win.cmdline
        alias = self.core.short_ids([self.core.store.get_status("013")])["013"]
        before = len(self.world.posted)
        bar.edit.setText(f"#{alias} согласен")
        self.assertIn(alias, bar.hint.text())  # says what Enter will do
        bar.run()
        self.pump(until=lambda: len(self.world.posted) > before)
        text, _vis, reply_to, _md = self.world.posted[-1]
        self.assertEqual(reply_to, "013")
        self.assertTrue(text.startswith("@") and text.endswith("согласен"))
        bar.edit.setText(f"S #{alias}")
        bar.run()
        self.pump(until=lambda: self.core.subscribed(self.core.store.get_status("013")))
        bar.edit.setText("@bob")
        bar.run()
        self.pump(until=lambda: isinstance(self.win.tabs.currentWidget(), AccountWidget))
        self.win.close_tab(self.win.tabs.currentIndex())
        n = len(self.world.posted)
        bar.edit.setText("просто мысль вслух")
        bar.run()
        self.pump(until=lambda: len(self.world.posted) > n)
        self.assertEqual(self.world.posted[-1][:3], ("просто мысль вслух", "private", None))
        bar.edit.clear()

        # my profile: a tab with an edit button; the editor sends only what changed
        from fedtail.frontends.qt.profile import ProfileDialog
        self.win.open_my_profile()
        mine = self.win.tabs.currentWidget()
        self.assertTrue(mine.mine)
        dlg = ProfileDialog(self.win)
        dlg.show()
        self.pump(until=lambda: dlg.save_btn.isEnabled())
        self.assertEqual(dlg.bio.toPlainText(), "о себе")
        self.assertEqual(dlg.field_edits[0][1].text(), "x.org")
        self.assertEqual(dlg.changes(), {})
        dlg.name.setText("Мира Новый")
        dlg.locked.setChecked(True)
        self.assertEqual(dlg.changes(), {"name": "Мира Новый", "locked": True})
        dlg.save()
        self.pump(until=lambda: self.world.profile_updates and gone(dlg))
        self.pump(until=lambda: "Мира Новый" in self.win.account_name.text())
        self.win.close_tab(self.win.tabs.currentIndex())

        # a thread can be followed from its header
        self.win.on_link("fedtail:thread/013")
        thread = self.win.tabs.currentWidget()
        self.pump(until=lambda: thread.sub_btn.isEnabled())
        was = thread.sub_btn.isChecked()
        thread.sub_btn.click()
        self.pump(until=lambda: thread.sub_btn.isEnabled() and
                  thread.sub_btn.isChecked() != was)
        self.assertEqual(self.win.ctx.view.subscribed(thread.root), not was)
        self.win.close_tab(self.win.tabs.currentIndex())

        # Ctrl+F finds posts in the lane on screen and marks the one it stands on
        self.win.select_lane("home")
        self.pump(0.2)
        from fedtail.model.text import snippet
        view = self.win.current_view()
        self.assertIs(view, self.win.lane_widgets["home"].view)
        key = next(k for k in view.order if view.rows[k].status_id)
        word = snippet(view.rows[key].spec.post).split()[0]
        bar = self.win.find_bar
        bar.open()
        bar.edit.setText(word.upper())
        bar.search(jump=True)
        self.assertIn(key, bar.hits)
        self.assertEqual(view.rows[bar.hits[bar.pos]].card.property("found"), "true")
        bar.edit.setText("нет-такого-слова-нигде")
        bar.search(jump=True)
        self.assertEqual(bar.hits, [])
        # in every lane: from another lane, a match is found and shown in its own lane
        bar.everywhere.setChecked(True)
        bar.edit.setText(word)
        bar.search(jump=False)
        self.pump(until=lambda: bar.all_hits)
        at, hit = 0, bar.all_hits[0]
        away = next(n for n in self.win.lane_items if n != hit["lane"] and
                    getattr(self.core.lane_by_name.get(n), "source", None))
        self.win.select_lane(away)
        self.pump(0.1)
        bar.all_pos = -1
        bar.step(1)  # Ctrl+F again / ↓
        self.pump(0.2)
        self.assertIs(self.win.current_view(), self.win.lane_widgets[hit["lane"]].view)
        self.assertIn(self.win.lane_title(hit["lane"]), bar.count.text())
        key = bar._key_in_view(bar.all_hits[at])
        self.assertEqual(bar.view.rows[key].card.property("found"), "true")
        bar.edit.hasFocus = lambda: True  # offscreen: the window may not be active
        before = bar.all_pos
        bar.open()  # Ctrl+F once more in the bar: the next match
        self.assertEqual(bar.all_pos, (before + 1) % len(bar.all_hits))
        del bar.edit.hasFocus
        bar.everywhere.setChecked(False)
        bar.close_bar()
        self.assertFalse(bar.isVisible())

        # "posts only" hides replies, and remembers it
        self.win.select_lane("home")
        people = self.win.lane_widgets["home"]
        people.set_filter("posts")
        self.pump(0.1)
        shown = lambda: [s.entry.id for s in people.view.model if s.entry is not None]  # noqa: E731
        self.assertNotIn("013", shown())  # (in the lane or not; built — only near the screen)
        self.assertTrue(self.core.posts_only("home"))
        people.set_filter("all")
        self.pump(0.1)
        self.assertIn("013", shown())

        # pictures open over the main window, fitted to it
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QMouseEvent, QPixmap

        from fedtail.frontends.qt.viewer import ImageOverlay
        pic = [adapter.media(m) for m in self.core.store.get_status("013")["media_attachments"]]
        self.win.show_images(pic, 0)
        ov = self.win.findChild(ImageOverlay)
        self.assertIsNotNone(ov)
        self.assertEqual(ov.geometry(), self.win.rect())
        ov._loaded(0, QPixmap(3000, 2000))
        r = ov.image_rect()  # a huge picture is fitted into the window
        self.assertLessEqual(r.width(), self.win.width())
        self.assertLessEqual(r.height(), self.win.height())
        ov._loaded(0, QPixmap(200, 100))
        self.assertEqual(ov.image_rect().width(), 400)  # small ones grow, up to 2x
        ov.toggle_actual()
        self.assertEqual(ov.image_rect().width(), 200)
        at = ov.image_rect().center()  # a double click: back to the window's size, open still
        for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
                     QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseButtonRelease):
            QApplication.sendEvent(ov, QMouseEvent(
                kind, QPointF(at), QPointF(at), Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
        self.assertFalse(ov.actual or ov._click.isActive())
        ov.toggle_actual()
        # the original won't show (a format Qt can't read): the viewer says so, and the
        # small copy stays on screen instead of "loading…" forever
        ov._small(0, QPixmap(40, 30))
        self.assertFalse(ov.preview)  # the original was already there: no downgrade
        ov.pm = None
        ov._small(0, QPixmap(40, 30))
        self.assertTrue(ov.preview)
        self.win.images.why[ov.url()] = ("format", "image/avif")
        ov._failed(0)
        self.assertIn("image/avif", ov.problem)
        ov.pm = None
        ov.update()
        self.pump(0.05)  # paints the explanation instead of "loading…"
        # the half-transparent Save button in the corner saves the picture on screen
        saved = []
        self.win.ctx.save_image, keep = saved.append, self.win.ctx.save_image
        try:
            self.assertIsNotNone(ov.btn_save)
            self.assertGreater(ov.buttons.x(), self.win.width() // 2)  # top right
            ov.btn_save.click()
        finally:
            self.win.ctx.save_image = keep
        self.assertEqual(saved, [pic[0]])
        ov.close_viewer()
        self.assertFalse(ov.isVisible())

    def test_merged_window(self):
        """All accounts in one window: the other account's posts in Home, marked."""
        from PySide6.QtWidgets import QLabel

        from fedtail.core.merged import MergedCore
        from fedtail.frontends.qt.bridge import Bridge
        from fedtail.frontends.qt.window import MainWindow
        work = fakes.World()
        work.me = dict(ME, id="W", acct="w", username="w")
        work.add(status("700", BOB, minute=50, text="через work"), home=True)
        FakeApi.worlds = {"https://work.example": work}
        self.addCleanup(setattr, FakeApi, "worlds", {})
        tmp = Path(self._tmp.name)
        p = paths.resolve("work", config=str(tmp / "w.toml"), data=str(tmp / "w"))
        auth.save(p.auth_file, {"server": "https://work.example", "token": "tok"})
        other = Core(self.core.cfg, p, api_class=FakeApi)
        merged = MergedCore(self.core, {"work": other})
        self.win.quitting = True
        self.win.hide()
        win = MainWindow(merged, Bridge(merged), self.theme)
        win.images.get = lambda url, cb, *a, **k: None
        self.addCleanup(lambda: (setattr(win, "quitting", True), win.hide(), other.shutdown()))
        win.show()
        win.start()
        self.pump(until=lambda: self.core.me is not None and other.me is not None)
        self.core.poll_once()
        other.poll_once()
        win.select_lane("home")
        lane = win.lane_widgets["home"]
        self.pump(until=lambda: "work~700" in lane.view.rows and "011" in lane.view.rows)
        marks = [w.text() for w in lane.view.rows["work~700"].findChildren(QLabel)
                 if w.objectName() == "via"]
        self.assertEqual(marks, ["→ @w@work.example"])  # whole: names repeat on servers
        self.assertEqual([w for w in lane.view.rows["011"].findChildren(QLabel)
                          if w.objectName() == "via"], [])  # mine: no mark
        win.on_link("fedtail:fav/work~700")  # acts through work
        self.pump(until=lambda: work.statuses["700"].get("favourited"))
        menu = win.accounts_menu()
        merge = next(a for a in menu.actions() if a.text() == "Все аккаунты в одном окне")
        self.assertTrue(merge.isChecked())

    def test_single_picture_preview_first_then_original(self):
        from PySide6.QtGui import QPixmap

        from fedtail.frontends.qt.card import CardSpec, PostRow
        asked = []

        def fake_get(url, cb, *a, **k):
            asked.append(url)
            cb(QPixmap(40, 30))
        self.win.images.get = fake_get
        st = status("091", BOB, minute=1)
        st["media_attachments"] = [{"type": "image", "url": "https://x/big.jpg",
                                    "preview_url": "https://x/small.jpg",
                                    "meta": {"original": {"width": 4000, "height": 3000}}}]
        bigs = []
        self.win.images.get = lambda url, cb, *a, **k: (bigs.append(k.get("big", False)),
                                                        fake_get(url, cb))
        PostRow(CardSpec(key="091", entry=E(st)), self.win.ctx)
        pictures = [u for u in asked if u and "/x/" in u]  # (the avatar has no address)
        self.assertEqual(pictures, ["https://x/small.jpg", "https://x/big.jpg"])
        # the original goes to its own workers, the preview doesn't
        flags = [b for u, b in zip(asked, bigs, strict=True) if u and "/x/" in u]
        self.assertEqual(flags, [False, True])

    def test_originals_dont_wait_behind_stuck_previews(self):
        """Every preview worker stuck on a slow server: an original still comes, and it
        comes already shrunk to the feed size by the decoder."""
        import threading

        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtGui import QImage

        from fedtail.frontends.qt import images as imgmod
        photo = QImage(3000, 2000, QImage.Format.Format_RGB32)
        photo.fill(0x336699)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        photo.save(buf, "JPG")
        data = bytes(buf.data())
        small = imgmod.decode(data, 600)
        self.assertEqual((small.width(), small.height()), (600, 400))

        release = threading.Event()

        class Resp:
            content = data
            headers = {"Content-Type": "image/jpeg"}
            is_redirect = False

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

            def raise_for_status(self):
                pass

            def iter_content(self, _size):
                yield data

            def close(self):
                pass

        def fake_http(url, timeout, **_kw):
            if "slow" in url:
                release.wait(10)
            return Resp()
        self.core.paths.cache_dir.mkdir(parents=True, exist_ok=True)
        im = imgmod.Images(self.core, self.bridge)
        im.http.get = fake_http
        from unittest import mock
        self.enterContext(mock.patch("fedtail.core.remote.check"))  # (made-up names: no DNS)
        try:
            for i in range(im.FEED_WORKERS + 2):
                im.get(f"https://slow.example/p{i}.jpg", lambda pm: None)
            got = []
            im.get("https://fast.example/original.jpg", got.append, big=True)
            self.pump(until=lambda: got, timeout=5)
            self.assertLessEqual(max(got[0].width(), got[0].height()), imgmod.FEED_SIDE)
            self.assertTrue(im.waiting)  # the previews are still stuck meanwhile
            c = im.counts()  # the stats line: what happened, where it waits
            self.assertEqual((c["done"], c["originals"]), (1, 1))
            self.assertGreaterEqual(c["queued"], 1)
            self.assertEqual(im.counts()["done"], 0)  # since the last stats line
        finally:
            release.set()
            im.shutdown()

    def test_video_called_a_picture(self):
        """A server that calls an mp4 an "image": a video with a ▶, not a broken picture."""
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow, _true_kind
        clip = {"type": "image", "url": "https://x.example/media/clip.mp4?x=1",
                "preview_url": None, "meta": {"original": {"width": 320, "height": 480}}}
        self.assertEqual(_true_kind(adapter.media(clip)).kind, "video")
        self.assertEqual(_true_kind(adapter.media(dict(clip, url="https://x/a.png"))).kind,
                         "image")
        st = status("090", BOB, minute=1)
        st["media_attachments"] = [clip]
        row = PostRow(CardSpec(key="090", entry=E(st)), self.win.ctx)
        texts = [w.text() for w in row.findChildren(QLabel)]
        self.assertTrue(any(t.startswith("▶") for t in texts), texts)

    def test_a_video_my_server_wouldnt_take_is_a_video_tile(self):
        """feed.media_from_origin: an attachment my server gave as "unknown" (too big), its
        picture from the author's server — a tile with the picture (and ▶ on a click),
        not a file line; with no picture: the stand-in, still a video."""
        from unittest import mock

        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow
        from tests import test_origin_media as om
        self.win.ctx.cfg["feed"]["media_from_origin"] = True

        def card(doc, i):
            st = om.post(om.PT_URI + i, om.unknown(om.PT_FILE), i)
            with mock.patch.object(self.core, "_origin_json", lambda url: doc), \
                    mock.patch.object(self.core.bg, "submit", lambda f, *a: f(*a)), \
                    mock.patch.object(self.core, "_origin_api_json", lambda url: None):
                entry = self.win.ctx.view.entry(st)
            self.assertEqual([m.kind for m in entry.media], ["video"])
            return PostRow(CardSpec(key=i, entry=entry), self.win.ctx), entry
        row, entry = card(om.PEERTUBE, "71")
        self.assertTrue(entry.media[0].preview)
        names = [w.accessibleName() for w in row.findChildren(QLabel)]
        self.assertIn(i18n._("media_video"), names)  # a tile of its own…
        self.assertFalse(any("📄" in w.text() for w in row.findChildren(QLabel)))  # …no file
        row, entry = card({"type": "Note"}, "72")
        self.assertEqual(entry.media[0].preview, "")
        texts = [w.text() for w in row.findChildren(QLabel)]
        self.assertTrue(any(t.startswith("▶") for t in texts), texts)

    def test_a_cards_thread_links_follow_its_lane(self):
        """NOTES/15: "Commented posts" (open_at = "first_unread") — the Qt card's
        "N new comments" line and its time opened the thread at its first post; the
        other interfaces' cards went to the first new comment. And "🔔 N new in the
        thread" always to the first new one."""
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow
        st = status("098", BOB, minute=1)
        last = E(status("099", BOB, "098", "B", minute=2))
        conv = {"members": [E(st), last], "unread": 1, "last": last, "total": 2}

        def links(open_at, **extra):
            row = PostRow(CardSpec(key="098", entry=E(st), open_at=open_at,
                                   extra=dict({"conversation": conv}, **extra)),
                          self.win.ctx)
            return " ".join(w.text() for w in row.findChildren(QLabel))
        new = links("first_unread")
        self.assertIn("fedtail:threadnew/099", new)  # "2 comments · 1 new"
        self.assertIn("fedtail:threadnew/098", new)  # the time
        self.assertNotIn("fedtail:thread/09", new)
        self.assertNotIn("fedtail:threadnew/", links("post"))
        self.assertIn("fedtail:threadnew/098", links("post", thread_news=2))

    def test_the_buttons_its_lane_names(self):
        """A lane's own `buttons` (24.11): those under its cards, in its order — and
        what it took off the row in the ⋯ menu; none named — the usual row."""
        from PySide6.QtWidgets import QMenu, QToolButton

        from fedtail.frontends.qt.card import CardSpec, PostRow
        st = status("096", BOB, minute=1, vis="public")
        words = [i18n._(k) for k in ("reply", "fav", "boost", "thread", "bookmark")]

        def row(**kw):
            r = PostRow(CardSpec(key="096", entry=E(st), **kw), self.win.ctx)
            return r, [b.toolTip() for b in r.findChildren(QToolButton)
                       if b.toolTip() in words]
        self.assertEqual(row()[1], words)
        r, got = row(buttons=("thread", "like"))
        self.assertEqual(got, [i18n._("thread"), i18n._("fav")])
        menu = QMenu()
        r._fill_more(menu, r.spec.entry)
        labels = [a.text() for a in menu.actions()]
        self.assertIn(i18n._("reply"), labels)
        self.assertNotIn(i18n._("fav"), labels)
        self.assertEqual(row(buttons=())[1], [])

    def test_no_post_buttons_no_more_but_the_menu_stays(self):
        """ui.post_buttons = []: no row under the post (no strip), no ⋯ — a right click on
        the card still opens the post's menu; ui.post_counts off: no numbers."""
        from PySide6.QtWidgets import QToolButton

        from fedtail.frontends.qt.card import CardSpec, PostRow
        st = status("096", BOB, minute=1, vis="public")
        st["favourites_count"] = 4
        ui = self.win.cfg["ui"]
        was = ui["post_buttons"], ui["post_counts"], ui["bookmark_button"]

        def restore():
            ui["post_buttons"], ui["post_counts"], ui["bookmark_button"] = was
        self.addCleanup(restore)

        def row():
            return PostRow(CardSpec(key="096", entry=E(st)), self.win.ctx)
        self.assertTrue(any(b.text().endswith("4") for b in row().findChildren(QToolButton)))
        ui["post_counts"] = False
        self.assertFalse(any(b.text().endswith("4")
                             for b in row().findChildren(QToolButton)))
        ui["post_counts"] = True
        ui["post_buttons"], ui["bookmark_button"] = ["reply"], False  # no ⋯, one button
        r = row()
        self.assertEqual([b.toolTip() for b in r.findChildren(QToolButton)],
                         [i18n._("reply")])
        ui["post_buttons"] = []
        r = row()
        self.assertEqual(r.findChildren(QToolButton), [])
        self.assertTrue(r.actions_box.isHidden())  # nothing left: no strip
        menu = r.ensure_menu()
        self.assertIsNotNone(menu)  # the right click's menu
        self.assertTrue(menu.actions())

    def test_post_parts_and_the_visibility_mark(self):
        """ui.post_parts = []: the card's head has no picture, handle, time, unread mark,
        #abc or "→ account"; ui.visibility_mark "private" hides the mark of who sees a
        public post, and keeps it on a followers-only one; "off" hides both."""
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt import card as card_module
        from fedtail.frontends.qt.card import CardSpec, PostRow
        ui = self.win.cfg["ui"]
        was = ui["post_parts"], ui["visibility_mark"]

        def restore():
            ui["post_parts"], ui["visibility_mark"] = was
        self.addCleanup(restore)

        def row(vis="public"):
            st = status("097", BOB, minute=1, vis=vis, text="hello")
            return PostRow(CardSpec(key="097", entry=E(st), unread=True,
                                    extra={"short_id": "abc", "via": "@mira@example.test"}),
                           self.win.ctx)

        def seen(r, vis):
            tip = i18n._("vis_" + card_module.VIS_KEY.get(vis, vis))
            return any(x.toolTip() == tip for x in r.findChildren(QLabel))
        r = row()
        on = {x.objectName() for x in r.findChildren(QLabel)}
        self.assertTrue({"shortId", "via"} <= on)
        self.assertIsNotNone(r.mark)
        self.assertTrue(any("@" + BOB["acct"] in x.text() for x in r.findChildren(QLabel)))
        self.assertTrue(seen(r, "public"))
        ui["post_parts"] = []
        r = row()
        off = {x.objectName() for x in r.findChildren(QLabel)}
        self.assertFalse(off & {"shortId", "via", "dot", "star"})
        self.assertIsNone(r.mark)
        self.assertFalse(r.findChildren(card_module.ClickLabel))
        self.assertFalse(any("@" + BOB["acct"] in x.text() for x in r.findChildren(QLabel)))
        ui["post_parts"] = list(config.POST_PARTS)
        ui["visibility_mark"] = "private"
        self.assertFalse(seen(row("public"), "public"))
        self.assertTrue(seen(row("private"), "private"))
        ui["visibility_mark"] = "off"
        self.assertFalse(seen(row("private"), "private"))

    def test_lane_tools_and_sidebar_parts_left_out(self):
        """ui.lane_tools = []: a lane's header keeps its title and none of the tools (no
        note, "N new", filters, "To new", mark all, funnel, refresh, "Earlier"), and a
        later "show it" changes nothing; ui.sidebar_parts = []: no face, name, Write,
        search, ↔, ❯ and no numbers by the lanes — the ≡ stays."""
        from PySide6.QtWidgets import QPushButton, QToolButton

        from fedtail.frontends.qt.feed import LaneWidget
        from fedtail.frontends.qt.window import LaneItem
        ui = self.win.cfg["ui"]
        was = ui["lane_tools"], ui["sidebar_parts"]

        def restore():
            ui["lane_tools"], ui["sidebar_parts"] = was
        self.addCleanup(restore)
        full = LaneWidget(self.win, "home")
        self.assertIs(full.btn_first.parentWidget(), full.header)
        self.assertIs(full.btn_all.parentWidget(), full.header)
        ui["lane_tools"] = []
        lane = LaneWidget(self.win, "home")
        self.assertFalse(lane.header.title.isHidden())
        # a tool left out is not in the header's row at all, and hidden (it keeps the
        # header as its parent only so that a stray show() can't make a window of it)
        row = [lane.header.h.itemAt(i).widget() for i in range(lane.header.h.count())]
        for w in (lane.btn_first, lane.btn_all, lane.media_filter.btn, lane.pill,
                  lane.filter_seg):
            if w is not None:
                self.assertNotIn(w, row)
                self.assertTrue(w.isHidden(), w)
        self.assertEqual(lane.header._words, {})  # no button in the header to reword
        self.assertTrue(lane.header.info.isHidden())
        lane.update_strip()
        lane.header._apply(0)  # the resize's "room enough" pass
        self.assertTrue(lane.header.info.isHidden())
        lane._apply_filter("all")
        self.assertTrue(lane.btn_older.isHidden())
        self.assertTrue(lane.pill.isHidden())
        ui["sidebar_parts"] = []
        side = self.win._build_sidebar()
        for w in (self.win.account_avatar, self.win.account_name, self.win.account_sub,
                  self.win.wide_btn, self.win.columns_btn, self.win.search_box):
            # in no layout of the column, and hidden (a child only so no window is made)
            self.assertEqual(side.layout().indexOf(w), -1, w)
            self.assertTrue(w.isHidden(), w)
        compose = side.findChild(QPushButton, "compose")
        self.assertTrue(compose is None or compose.isHidden())
        menu = [b for b in side.findChildren(QToolButton) if b.toolTip() == i18n._("menu")]
        self.assertEqual(len(menu), 1)
        self.assertFalse(menu[0].isHidden())  # the ≡ never goes
        item = next(iter(self.win.lane_items.values()))
        item.set_count(5)
        self.assertTrue(item.badge.isHidden())
        ui["sidebar_parts"] = list(config.SIDEBAR_PARTS)
        item = LaneItem("home", self.win.theme, 1, cfg=self.win.cfg)
        item.set_count(5)
        self.assertFalse(item.badge.isHidden())

    def test_the_editor_leaves_out_its_parts_and_the_counter_follows_its_mode(self):
        """post.editor_parts = []: no 📎 ☺ 📊 ⚠, no who-sees-it or language in the rows,
        no title strip, no ⋯, no tips — the text and Send stay. post.char_counter: "near"
        shows the count from 80 % of the limit, "off" never, but a text over the limit is
        told on a line of its own, and Send is not taken away."""
        from PySide6.QtWidgets import QToolButton

        from fedtail.frontends.qt.compose import Compose
        post = self.win.cfg["post"]
        was = post["editor_parts"], post["char_counter"]

        def restore():
            post["editor_parts"], post["char_counter"] = was
        self.addCleanup(restore)
        full = Compose(self.win)
        self.assertEqual(len(full.inserts), 4)
        self.assertFalse(full.more_btn.isHidden())
        self.assertFalse(full.vis.isHidden())
        full.reject()
        post["editor_parts"] = []
        dlg = Compose(self.win)
        dlg.show()
        self.pump(0.1)
        self.assertEqual(dlg.inserts, [])
        for w in (dlg.attach_btn, dlg.emoji_btn, dlg.poll_btn, dlg.cw_btn, dlg.vis, dlg.lang,
                  dlg.more_btn, dlg.size_btn):
            self.assertFalse(w.isVisibleTo(dlg), w)
        # the title strip is in no layout of the panel (a hidden child only)
        self.assertEqual(dlg.layout().indexOf(dlg.size_btn.parentWidget()), -1)
        if dlg.format_bar is None:  # no marks and nothing put in: no bar by the text at all
            self.assertIsNone(dlg.tool_bar)
        else:
            self.assertNotIn(dlg.attach_btn, dlg.tool_bar.findChildren(QToolButton))
        self.assertTrue(dlg.text.isVisibleTo(dlg))
        self.assertTrue(dlg.send_btn.isVisibleTo(dlg))
        dlg.hint.setText("a tip")
        self.assertFalse(dlg.hint.isVisibleTo(dlg))
        dlg.hint.setText("a warning", True)
        self.assertTrue(dlg.hint.isVisibleTo(dlg))
        dlg.hint.setText("")
        limit = self.win.ctx.view.post_limit(None, None)
        post["char_counter"] = "near"
        dlg.text.setPlainText("x" * (limit // 10))
        self.assertFalse(dlg.counter.isVisibleTo(dlg.text))
        dlg.text.setPlainText("x" * (limit * 85 // 100))
        self.assertTrue(dlg.counter.isVisibleTo(dlg.text))
        post["char_counter"] = "off"
        dlg.text.setPlainText("x" * (limit * 85 // 100))
        self.assertFalse(dlg.counter.isVisibleTo(dlg.text))
        self.assertFalse(dlg.over.isVisibleTo(dlg))
        dlg.text.setPlainText("x" * (limit * 110 // 100))
        self.assertFalse(dlg.counter.isVisibleTo(dlg.text))
        self.assertTrue(dlg.over.isVisibleTo(dlg))
        self.assertIn(str(limit), dlg.over.text())
        self.assertTrue(dlg.send_btn.isEnabled())
        dlg.reject()

    def test_a_text_file_attached(self):

        """12.11: a file attached — "📄 notes.txt" in the card; its link reads it in a
        window of its own (the words from the core, without the token)."""
        from concurrent.futures import Future
        from unittest import mock

        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow
        st = status("097", BOB, minute=1)
        st["media_attachments"] = [{"id": "F1", "type": "unknown", "url": "https://files.test/notes.txt",
                 "preview_url": None, "description": None, "meta": {}}]
        row = PostRow(CardSpec(key="097", entry=E(st)), self.win.ctx)
        labels = [w.text() for w in row.findChildren(QLabel)]
        self.assertTrue(any("📄 notes.txt" in t and "fedtail:textfile/" in t for t in labels),
                        labels)
        fut = Future()
        fut.set_result("строка файла")
        with mock.patch.object(type(self.win.ctx.view), "attachment_text", return_value=fut):
            self.win.on_link("fedtail:textfile/https%3A%2F%2Ffiles.test%2Fnotes.txt")
            from fedtail.frontends.qt.dialogs import TextFile
            self.pump(until=lambda: any(isinstance(w, TextFile) and w.isVisible()
                                        for w in self.app.topLevelWidgets()))
            dlg = [w for w in self.app.topLevelWidgets() if isinstance(w, TextFile)][-1]
            self.pump(until=lambda: dlg.text.toPlainText() == "строка файла")
            self.assertEqual(dlg.windowTitle(), "notes.txt")
            dlg.close()

    def test_a_long_post_folds(self):
        """feed.fold_chars (12.11): a long post in a lane — its beginning and "Show all";
        the press puts the whole text in; in a thread it's whole from the start."""
        from PySide6.QtWidgets import QLabel, QPushButton

        from fedtail.frontends.qt.card import CardSpec, PostRow
        long_text = "<p>" + "слово " * 60 + "</p><p>" + "дальше " * 400 + "</p>"
        st = status("096", BOB, minute=1, text=long_text)
        row = PostRow(CardSpec(key="096", entry=E(st)), self.win.ctx)
        more = [b for b in row.findChildren(QPushButton) if b.text().startswith("Показать")]
        self.assertEqual(len(more), 1)
        texts = lambda: " ".join(w.text() for w in row.findChildren(QLabel, "postText"))
        self.assertNotIn("дальше", texts())
        more[0].click()
        self.pump(until=lambda: "дальше" in texts())
        thread = PostRow(CardSpec(key="096", entry=E(st), in_thread=True), self.win.ctx)
        self.assertFalse([b for b in thread.findChildren(QPushButton)
                          if b.text().startswith("Показать")])

    def test_line_spacing_in_a_post(self):
        """appearance.line_spacing (28.11, a tester's wish): a post's text taller by it,
        the folded one's whole text too."""
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow
        st = status("097", BOB, minute=1, text="<p>" + "слово " * 80 + "</p>")
        ui = self.win.ctx.cfg["ui"]

        def height(percent):
            ui["line_spacing"] = percent
            row = PostRow(CardSpec(key="097", entry=E(st)), self.win.ctx)
            lab = row.findChildren(QLabel, "postText")[0]
            return lab.heightForWidth(300), lab.text()
        try:
            plain, html = height(100)
            roomy, spaced_html = height(150)
        finally:
            ui["line_spacing"] = 100
        self.assertNotIn("line-height", html)
        self.assertIn("line-height:150%", spaced_html)
        self.assertGreater(roomy, plain * 1.3)

    def test_link_card(self):
        """A post with a link gets the page's card; feed.link_cards turns it down or off."""
        from PySide6.QtWidgets import QFrame, QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow
        st = status("091", BOB, minute=1)
        st["card"] = {"url": "https://www.news.example/a", "title": "Заголовок статьи",
                      "description": "Описание", "image": "https://news.example/a.png"}
        cards = lambda row: row.findChildren(QFrame, "linkCard")
        texts = lambda row: [w.text() for w in row.findChildren(QLabel)]
        row = PostRow(CardSpec(key="091", entry=E(st)), self.win.ctx)
        self.assertEqual(len(cards(row)), 1)
        self.assertIn("news.example", texts(row))
        self.assertTrue(any("Описание" in t for t in texts(row)))
        self.win.ctx.cfg["feed"]["link_cards"] = "text"
        row = PostRow(CardSpec(key="091", entry=E(st)), self.win.ctx)
        self.assertFalse(row.findChildren(QLabel, "linkCardImage"))
        self.assertFalse(any("Описание" in t for t in texts(row)))
        self.win.ctx.cfg["feed"]["link_cards"] = "off"
        self.assertEqual(cards(PostRow(CardSpec(key="091", entry=E(st)), self.win.ctx)), [])
        self.win.ctx.cfg["feed"]["link_cards"] = "full"

    def test_quotes(self):
        """A quote post: the quoted one framed inside; a pending one says so; off as sent."""
        from PySide6.QtWidgets import QFrame, QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow
        inner = status("093", NEWS, minute=1, text="исходная новость")
        st = status("094", BOB, minute=2, text="смотрите")
        st["content"] += '<p class="quote-inline">RE: <a href="x">x</a></p>'
        st["quote"] = {"state": "accepted", "quoted_status": inner}
        texts = lambda row: " ".join(w.text() for w in row.findChildren(QLabel))
        row = PostRow(CardSpec(key="094", entry=E(st)), self.win.ctx)
        self.assertEqual(len(row.findChildren(QFrame, "quoteBox")), 1)
        self.assertIn("исходная новость", texts(row))
        self.assertNotIn("RE:", texts(row))
        # the quoted post quotes too (Mastodon: an id only): a line inside the frame, no card
        inner["quote"] = {"state": "accepted", "quoted_status_id": "090"}
        row = PostRow(CardSpec(key="094", entry=E(st)), self.win.ctx)
        self.assertEqual(len(row.findChildren(QFrame, "quoteBox")), 1)
        self.assertIn("цитирует пост", texts(row))
        self.assertIn("fedtail:thread/090", texts(row))
        del inner["quote"]
        st["quote"] = {"state": "pending", "quoted_status_id": "093"}
        row = PostRow(CardSpec(key="094", entry=E(st)), self.win.ctx)
        self.assertFalse(row.findChildren(QFrame, "quoteBox"))
        self.assertIn("одобрения", texts(row))
        self.win.ctx.cfg["feed"]["quotes"] = "off"
        st["quote"] = {"state": "accepted", "quoted_status": inner}
        row = PostRow(CardSpec(key="094", entry=E(st)), self.win.ctx)
        self.assertIn("RE:", texts(row))
        self.assertNotIn("исходная новость", texts(row))
        self.win.ctx.cfg["feed"]["quotes"] = "card"

    def test_translate(self):
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow
        st = status("096", BOB, minute=1, text="გამარჯობა")
        st["language"] = "ka"
        asked = []
        self.win.ctx.translate = lambda p, done: (asked.append(p.id), done(
            {"html": "<p>привет</p>", "lang": "ka", "provider": "DeepL.com"}))
        row = PostRow(CardSpec(key="096", entry=E(st)), self.win.ctx)
        text = lambda: " ".join(w.text() for w in row.findChildren(QLabel))
        row._translate()
        self.assertEqual(asked, ["096"])
        self.assertIn("привет", text())
        self.assertIn("DeepL", text())
        row._translate()  # back to the original, without asking again
        self.assertIn("გამარჯობა", text())
        self.assertEqual(asked, ["096"])

    def test_post_keys(self):
        """j / k walk the posts, f likes the one under the cursor."""
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtWidgets import QApplication
        self.win.start()
        self.pump(until=lambda: self.core.me is not None and "home" in self.win.lane_widgets)
        self.core.poll_once()
        self.win.select_lane("home")
        view = self.win.lane_widgets["home"].view
        self.pump(until=lambda: "011" in view.rows)

        def key(k):
            QApplication.sendEvent(view, QKeyEvent(QKeyEvent.Type.KeyPress, k,
                                                   Qt.KeyboardModifier.NoModifier))
        key(Qt.Key.Key_J)
        first = view.cursor_key
        self.assertIsNotNone(first)
        key(Qt.Key.Key_J)
        self.assertNotEqual(view.cursor_key, first)
        key(Qt.Key.Key_K)
        self.assertEqual(view.cursor_key, first)
        self.assertEqual(view.rows[first].card.property("keyed"), True)
        sid = view.rows[first].spec.entry.id
        key(Qt.Key.Key_F)
        self.pump(until=lambda: self.world.statuses[sid].get("favourited"))
        self.win.cfg["ui"]["post_keys"] = False
        key(Qt.Key.Key_J)
        self.assertEqual(view.cursor_key, first)
        self.win.cfg["ui"]["post_keys"] = True

    def test_report(self):
        from PySide6.QtWidgets import QCheckBox, QComboBox, QPlainTextEdit, QPushButton
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        dlg = self.win.report(self.core.store.get_status("011"))
        self.assertEqual(dlg.quote.textFormat(), Qt.TextFormat.PlainText)
        dlg.findChild(QPlainTextEdit).setPlainText("реклама")
        combo = dlg.findChild(QComboBox)
        combo.setCurrentIndex(combo.findData("spam"))
        self.assertTrue(dlg.findChild(QCheckBox).isChecked())  # Bob is from elsewhere
        send = next(b for b in dlg.findChildren(QPushButton) if b.objectName() == "primary")
        send.click()
        self.pump(until=lambda: self.world.reports)
        self.assertEqual(self.world.reports[-1], ("B", ["011"], "реклама", True, "spam"))

    def test_federated_opened_days_later_shows_today(self):
        """Federated kept from ten days ago, where the reader stood then: opened again,
        it showed that post with today's right under it (29.11). Now it waits for the
        server ("loading…"), and what lies past the hole is gone."""
        from datetime import UTC, datetime, timedelta
        from unittest import mock

        from fedtail.core.app import STOOD
        w = self.world

        def add(i, when):
            st = status(str(i), BOB)
            st["created_at"] = when.strftime("%Y-%m-%dT%H:%M:%S.000Z")
            w.local.append(w.add(st))
        old = datetime.now(UTC) - timedelta(days=10)
        for i in range(100, 130):
            add(i, old + timedelta(minutes=i))
        # Federated of the fake server: its local posts (Home's are dated 2099)
        with mock.patch.object(FakeApi, "federated", lambda api, limit=40, max_id=None,
                               min_id=None: fakes._page(api.w.local, limit, max_id, min_id)):
            self.core.cfg["lanes"]["browse_keep"] = 20
            self.win.start()
            self.pump(until=lambda: self.core.me is not None)
            self.win.select_lane("federated")
            self.pump(until=lambda: len(self.core.store.items("federated", 100)) == 20,
                      timeout=30)
            self.win.select_lane("home")
            self.core.set_state(STOOD + "federated", "120")  # stood there then
            # a long lane drawn then ("Older"): browse_keep alone keeps the stale part
            self.core.cfg["feed"]["render_limit"] = 20
            self.core._limits["federated"] = 400
            now = datetime.now(UTC) - timedelta(minutes=30)
            for i in range(200, 260):
                add(i, now + timedelta(seconds=i))
            self.win.select_lane("federated")
            lane = self.win.lane_widgets["federated"]
            # a loaded runner (CI's Debian, 29.11) took longer than the default 5 s
            self.pump(until=lambda: not self.core.lane_waiting("federated"), timeout=30)
            self.pump(until=lambda: any(k.startswith("2") for k in lane.view.rows),
                      timeout=30)
            shown = set(lane.view.rows)
        self.assertFalse({str(i) for i in range(100, 130)} & shown, sorted(shown))
        self.assertFalse({str(i) for i in range(100, 130)} &
                         {i for i, _s in self.core.store.items("federated", 100)})

    def test_private_message_from_a_profile(self):
        """A profile's "✉ Private message": the Compose window with "@them ", direct
        (29.11: ten minutes in front of a profile, no way to write to them found)."""
        from PySide6.QtWidgets import QPushButton

        from fedtail.frontends.qt.compose import Compose
        from fedtail.frontends.qt.feed import AccountWidget
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.win.on_link("fedtail:account/B")
        tab = self.win.tabs.currentWidget()
        self.assertIsInstance(tab, AccountWidget)

        def button():
            return next((b for b in tab.findChildren(QPushButton)
                         if b.text() == i18n._("write_private")), None)
        self.pump(until=lambda: button() is not None)
        button().click()

        def dialog():
            return next((c for c in self.win.findChildren(Compose) if c.isVisible()), None)
        self.pump(until=lambda: dialog() is not None)
        dlg = dialog()
        self.assertEqual(dlg.vis.currentData(), "direct")
        self.assertTrue(dlg.text.toPlainText().startswith("@bob@"), dlg.text.toPlainText())
        dlg.close()

    def test_profile_posts_replies_media(self):
        """Above someone's posts: posts (no replies to others), all, media — as other
        clients; switching reads them again from the top."""
        from fedtail.frontends.qt.feed import AccountWidget
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.win.on_link("fedtail:account/B")
        tab = self.win.tabs.currentWidget()
        self.assertIsInstance(tab, AccountWidget)
        self.assertEqual(tab.show, "posts")
        self.assertEqual(tab.show_buttons["posts"].toolTip(), i18n._("profile_show_tip"))
        shown = lambda: sorted(k for k in tab.view.rows if not k.startswith("pin:"))  # noqa: E731
        self.pump(until=lambda: shown() == ["011"])
        tab.show_buttons["all"].click()
        self.pump(until=lambda: shown() == ["011", "013", "014"])
        tab.show_buttons["media"].click()
        self.pump(until=lambda: shown() == ["013"])
        self.assertTrue(tab.show_buttons["media"].isChecked())
        self.assertFalse(tab.show_buttons["all"].isChecked())
        tab.show = "posts"  # posts from their own server get the same rule here
        self.assertFalse(tab._keeps(adapter.post(self.world.statuses["014"])))
        self.assertTrue(tab._keeps(adapter.post(self.world.statuses["011"])))

    def test_timed_filters_hidden_posts_and_list_replies(self):
        from PySide6.QtWidgets import QLabel, QMenu, QMessageBox
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        dlg = self.win.open_place("silence", tab="filters")
        self.on_page(dlg, "silence", "filters", rows=0)
        dlg.fields["words"][1].setText("спойлер")
        span = dlg.fields["expires"][1]
        self.assertTrue(any(w.text() == i18n._("filter_for_q")  # the question under it
                            for w in dlg.findChildren(QLabel)))
        span.setCurrentIndex(span.findData("86400"))  # a day
        dlg.press(dlg.page.submit)
        self.on_page(dlg, "silence", "filters", rows=1)
        self.assertEqual(next(iter(self.world.filters.values()))["expires_in"], 86400)
        made = adapter.word_filter(next(iter(self.world.filters.values())))
        self.assertIn(i18n._("filter_until", until=made.expires.astimezone().strftime(
            "%d.%m.%Y %H:%M")), dlg.page.rows[0].line)
        # hide this post: in the ⋯ menu, asked once, a filter of single posts
        from fedtail.frontends.common import actions
        self.core.poll_once()
        entry = self.win.ctx.view.by_id("011")
        urls = [i.url for i in actions.menu(entry, actions.Ctx(
            cfg=self.core.cfg, me_id="ME", supports=self.core.supports))]
        self.assertIn("fedtail:hidepost/011", urls)
        keep = QMessageBox.question
        QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.Yes
        try:
            self.win.on_link("fedtail:hidepost/011")
            self.pump(until=lambda: "011" in self.core.hidden_posts)
        finally:
            QMessageBox.question = keep
        dlg.load()
        self.on_page(dlg, "silence", "filters", rows=2)
        texts = [r.title + " " + r.line for r in dlg.page.rows]
        self.assertTrue(any(i18n._("posts_n", n=1) in t for t in texts), texts)
        dlg.close()
        # whose replies a list shows
        self.world.lists["L1"] = {"title": "Друзья", "exclusive": False, "members": set(),
                                  "replies_policy": "list"}
        x = adapter.user_list({"id": "L1", "title": "Друзья", "replies_policy": "list"})
        m = QMenu(self.win)
        sub = self.win._replies_menu(m, x)
        acts = sub.actions()
        self.assertEqual([a.isChecked() for a in acts], [True, False, False])
        acts[2].trigger()
        self.pump(until=lambda: self.world.lists["L1"]["replies_policy"] == "none")

    def test_spelling_in_the_editor(self):
        """A word with a mistake gets the red wave; a right click offers the fix and "Add to
        dictionary" (core/spell.py, with a made-up dictionary)."""
        from unittest import mock

        from PySide6.QtGui import QTextCharFormat, QTextCursor

        from fedtail.core import spell
        from fedtail.frontends.qt.compose import Compose

        from .test_spell import FakeBackend
        spell._checkers.clear()
        with mock.patch.object(spell, "_backend", FakeBackend()):
            self.win.start()
            self.pump(until=lambda: self.core.me is not None)
            c = Compose(self.win)
            c.set_language("en")
            c.text.setPlainText("Helo wrold")
            self.pump(0.05)
            sp = c.spell
            self.assertIsNotNone(sp.checker)
            wave = QTextCharFormat.UnderlineStyle.SpellCheckUnderline

            def marked():
                block = c.text.document().firstBlock()
                return sorted({(r.start, r.start + r.length) for r in block.layout().formats()
                               if r.format.underlineStyle() == wave})
            self.assertEqual(marked(), [(0, 4), (5, 10)])

            def at(offset):
                cur = QTextCursor(c.text.document())
                cur.setPosition(offset)
                return c.text.cursorRect(cur).center()
            acts = sp.actions_for(at(7))
            self.assertEqual([label for label, _f in acts],
                             ["world", i18n._("spell_add")])
            acts[0][1]()  # the fix
            self.assertEqual(c.text.toPlainText(), "Helo world")
            self.pump(0.05)
            self.assertEqual(marked(), [(0, 4)])
            acts = sp.actions_for(at(2))
            self.assertEqual(acts[0][0], i18n._("spell_none"))
            self.assertIsNone(acts[0][1])
            acts[-1][1]()  # "Helo": into my own dictionary
            self.pump(0.05)
            self.assertEqual(marked(), [])
            self.assertEqual(sp.actions_for(at(2)), [])
            from PySide6.QtWidgets import QMenu
            m = QMenu()
            self.assertEqual(sp.fill(m, at(2)), [])  # a good word: the menu as it was
            c._leave() if hasattr(c, "_leave") else c.reject()
        spell._checkers.clear()

    def test_another_servers_lane(self):
        """≡ → Another server's lane…: its posts in a tab, fetched into mine; more by
        the server's own cursor; a closed one says so."""
        from fedtail.frontends.qt.social import RemoteLaneWidget
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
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
        tab = self.win.open_remote_lane("far.example")
        self.assertIsInstance(tab, RemoteLaneWidget)
        self.pump(until=lambda: len(tab.items) == 20)
        self.assertTrue(all(e.id.startswith("L") for e in tab.items))  # mine to act on
        self.assertIs(self.win.open_remote_lane("far.example"), tab)  # one tab a server
        tab.more()
        self.pump(until=lambda: any("max_id=f19" in u for u in asked))
        self.pump(until=lambda: tab.btn_more.text() == i18n._("no_older"))
        closed = self.win.open_remote_lane("closed.example")
        self.pump(until=lambda: closed.header.info.text()
                  == i18n._("remote_public_closed", host="closed.example"))
        self.assertEqual(closed.header.info.text(),
                         i18n._("remote_public_closed", host="closed.example"))

    def test_rest_of_the_api(self):
        """0.20: a filter edited, a cover for a video, an edited post's descriptions, a
        report by the server's rules, the profile's newer switches and tag suggestions,
        the posts sharing a link, the server's terms, blocks and translator."""
        from PySide6.QtCore import Qt

        from fedtail.frontends.qt.compose import Compose
        from fedtail.frontends.qt.profile import ProfileDialog
        from fedtail.frontends.qt.social import LinkPostsWidget, server_html
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()

        # a filter edited: words, hide, where, for good — the window's answer, then saved
        made = self.core.add_filter("шум", ["крипта", "nft"]).result()
        dlg = self.win.open_place("silence", tab="filters")
        self.on_page(dlg, "silence", "filters", rows=1)
        dlg.press(self.place_btn(dlg, made["id"], "filter_edit"))  # its own form
        self.on_page(dlg, "filter")
        self.assertEqual(dlg.fields["words"][1].text(), "крипта, nft")
        self.assertEqual(dlg.fields["expires"][1].currentData(), "")  # the end it has
        dlg.fields["words"][1].setText("nft, web3")
        action = dlg.fields["action"][1]
        action.setCurrentIndex(action.findData("hide"))
        dlg.press(dlg.page.submit)
        self.pump(until=lambda: self.world.filters[made["id"]]["filter_action"] == "hide")
        self.assertEqual(sorted(k["keyword"] for k in self.world.filters[made["id"]]["keywords"]),
                         ["nft", "web3"])
        self.on_page(dlg, "silence", "filters")  # back to the list
        dlg.close()

        # a video gets a cover; the cover goes with it to the server (the 4th part)
        c = Compose(self.win)
        c.add_paths(["/tmp/clip.mp4"])
        self.assertFalse(c.cover_btn.isHidden())
        c.pick_cover("/tmp/cover.jpg")
        self.assertEqual(c._media_list(), [["/tmp/clip.mp4", "", None, "/tmp/cover.jpg"]])
        self.assertIn(i18n._("media_cover_set", name="cover.jpg"), c.media.item(0).text())
        c._leave()

        # my post edited: its picture's description changed, the picture stays
        mine = self.world.add(status("121", ME, text="с картинкой"), home=True)
        mine["media_attachments"] = [{"id": "m7", "type": "image", "description": "старое",
                                      "url": "https://example.test/m7.png"}]
        self.core.store.put_statuses([mine])
        c = Compose(self.win, edit=mine)
        c.show()
        self.pump(until=lambda: c.text.toPlainText() == "с картинкой")
        self.assertEqual(c.media.count(), 1)
        self.assertEqual(c.media_changes(), {})
        c.media.item(0).setData(Qt.ItemDataRole.UserRole + 1, "новое")
        self.assertEqual(c.media_changes(), {"m7": ("новое", None)})
        c.send()
        self.pump(until=lambda: self.world.statuses["121"]["media_attachments"][0]
                  .get("description") == "новое")

        # a report by the server's rules: they come when "breaks the rules" is picked
        rep = self.win.report(self.core.store.get_status("011"))
        rep.kind.setCurrentIndex(rep.kind.findData("violation"))
        self.pump(until=lambda: rep.rule_ticks)
        rep.send()  # no rule ticked: not sent
        self.assertEqual(self.world.reports, [])
        rep.rule_ticks[0][1].setChecked(True)
        rep.send()
        self.pump(until=lambda: self.world.reports)
        self.assertEqual(self.world.reports[-1][4:], ("violation", ["1"]))

        # the profile's newer switches, sent only when changed; tags to put forward
        prof = ProfileDialog(self.win)
        prof.show()
        self.pump(until=lambda: prof.save_btn.isEnabled() and prof.suggest_buttons)
        self.assertEqual(prof.changes(), {})
        prof.hide_collections.setChecked(True)
        prof.attribution.setText("blog.example, news.example")
        self.assertEqual(prof.changes(), {"hide_collections": True,
                                          "attribution_domains": ["blog.example",
                                                                  "news.example"]})
        prof.suggest_buttons[0].click()
        self.pump(until=lambda: "fedi" in self.world.my_tags)
        prof.save()
        self.pump(until=lambda: self.world.profile_updates)
        self.assertTrue(self.world.profile_updates[-1]["hide_collections"])

        # who else shared a link: a tab of their posts
        self.world.statuses["011"]["card"] = {"url": "https://news.example/a"}
        self.win.open_link_posts("https://news.example/a")
        tab = self.win.tabs.currentWidget()
        self.assertIsInstance(tab, LinkPostsWidget)
        self.pump(until=lambda: [e.id for e in tab.items] == ["011"])
        self.win.open_link_posts("https://nothing.example/")
        empty = self.win.tabs.currentWidget()
        self.pump(until=lambda: empty.header.info.text() == i18n._("link_posts_none"))

        # the server about itself: terms, whom it cut off, its translator
        page = server_html(self.win, self.win.ctx.view.server_info().result())
        for words in (i18n._("server_terms"), "bad.example", i18n._("server_block_suspend"),
                      i18n._("server_translates", langs="en → ru, de; ru → en")):
            self.assertIn(words, page)
        # the dialogs closed and gone before the next test: left to the interpreter's
        # exit they went in the wrong order (CI, 3.12: a crash after the last test)
        for w in (dlg, c, rep, prof):
            try:
                w.close()
                w.deleteLater()
            except RuntimeError:  # gone already (sent: it closed itself)
                pass
        self.pump(0.1)

    def test_pinned_on_profile(self):
        from fedtail.frontends.qt.feed import AccountWidget
        self.world.statuses["011"]["pinned"] = True
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.win.on_link("fedtail:account/B")
        tab = self.win.tabs.currentWidget()
        self.assertIsInstance(tab, AccountWidget)
        self.pump(until=lambda: "pin:011" in tab.view.rows)
        self.assertEqual(tab.view.order[0], "pin:011")
        self.assertNotIn("011", tab.view.rows)  # not twice

    def test_their_name_on_their_profile_is_no_link(self):
        """08.11: on someone's profile their name on their own posts was a link back to
        the same profile — doing nothing; now plain (and the face no hand), elsewhere a
        link as before."""
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.feed import AccountWidget
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.on_link("fedtail:account/B")
        tab = self.win.tabs.currentWidget()
        self.assertIsInstance(tab, AccountWidget)
        self.pump(until=lambda: any(k.endswith("011") for k in tab.view.rows))
        row = next(r for k, r in tab.view.rows.items() if k.endswith("011"))
        texts = " ".join(lab.text() for lab in row.findChildren(QLabel))
        self.assertNotIn("fedtail:account/B", texts)
        self.win.select_lane("home")
        home = self.win.lane_widgets["home"].view
        self.pump(until=lambda: "011" in home.rows)
        texts = " ".join(lab.text() for lab in home.rows["011"].findChildren(QLabel))
        self.assertIn("fedtail:account/B", texts)

    def test_profile_pages_by_the_servers_cursor(self):
        """The next page starts after the last post my server gave, not after the last
        by time: a post fetched from the author's server is old by date and new by id
        (GoToSocial's ULIDs), and from it the pages went round in a circle (08.11)."""
        import dataclasses
        from concurrent.futures import Future

        from fedtail.frontends.qt.feed import AccountWidget
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.win.on_link("fedtail:account/B")
        tab = self.win.tabs.currentWidget()
        self.assertIsInstance(tab, AccountWidget)
        self.pump(until=lambda: tab._first_page is not None)
        page = tab._first_page
        self.assertTrue(page)
        last = page[-1].id
        old = page[-1]  # as one fetched from their server: older, its id the newest
        far = dataclasses.replace(old, ref=dataclasses.replace(old.ref, id="zzz"), sort="0")
        tab.items = sorted(tab.items + [far], key=lambda e: e.sort, reverse=True)
        asked = []

        def fetch(max_id):
            asked.append(max_id)
            fut = Future()
            fut.set_result([])
            return fut
        tab.fetch = fetch
        tab.more()
        self.assertEqual(asked, [last])

    def test_a_tag_clicked_gives_its_menu(self):
        """08.11: a click on a #tag (feed.tag_click = "menu", the default) — the tag's
        menu by the mouse: by the author, everywhere, followed, into the lanes, muted."""
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.win.on_link("fedtail:tag/cats%20by%3AB")
        menu = getattr(self.win, "_tag_menu", None)
        self.assertIsNotNone(menu)
        words = [a.text() for a in menu.actions()]
        self.assertEqual(words[:2], [i18n._("tag_by_author", tag="cats"),
                                     i18n._("tag_everywhere_n", tag="cats")])
        self.assertIn(i18n._("tag_mute_n", tag="cats"), words)
        menu.close()

    def test_a_pictures_menu_searches_for_it(self):
        """A right click on a picture: save, open, copy, then the image searches
        (media.image_search, core/lookup.py) — a search opens in the browser."""
        from unittest import mock

        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QLabel, QMenu

        from fedtail.frontends.qt.card import CardSpec, PostRow
        from fedtail.model import Media
        row = PostRow(CardSpec(key="091", entry=E(status("091", BOB, minute=1))),
                      self.win.ctx)
        m = Media(row.spec.post.ref, "image", url="https://e.test/a.png")
        shown = []

        class Kept(QMenu):  # shown, not run: exec would wait for a click
            def exec(self, *_a):
                shown.append(self)
        lab = QLabel()  # the menu's parent: kept, or the menu goes with it
        with mock.patch("fedtail.frontends.qt.card.QMenu", Kept):
            row._media_menu(lab, m, QPoint(0, 0))
        words = [a.text() for a in shown[0].actions() if not a.isSeparator()]
        self.assertEqual(words[1:3], [i18n._("open_browser"), i18n._("copy_link")])
        self.assertEqual(words[3:], [i18n._("image_search_in", name=n)
                                     for n in ("Google Lens", "Yandex", "TinEye", "Bing")])
        opened = []
        with mock.patch.object(self.win.ctx, "open_url", opened.append):
            next(a for a in shown[0].actions() if a.text() == words[4]).trigger()
        self.assertTrue(opened[0].startswith("https://yandex.ru/images/search?"))

    def test_collections_in_a_place_window(self):
        """Collections (Mastodon 4.6): the shared place in a window of its own (qt/place.py)
        — made from its form, someone put in from "Add to collection"."""
        from PySide6.QtWidgets import QPushButton
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        dlg = self.win.open_place("collections")
        self.pump(until=lambda: "name" in dlg.fields)
        dlg.fields["name"][1].setText("Друзья")
        dlg.press(dlg.page.submit)
        self.pump(until=lambda: len(self.world.collections) == 1)
        cid = next(iter(self.world.collections))
        put = self.win.open_place("collect", "B")
        self.pump(until=lambda: put.page is not None and put.page.rows)
        self.pump(0.2)
        toggle = next(b for b in put.findChildren(QPushButton)
                      if b.text() == i18n._("collect"))
        toggle.click()
        self.pump(until=lambda: self.world.collections[cid]["members"])
        self.assertTrue(self.world.collections[cid]["members"])
        dlg.close()
        put.close()

    def test_featured_on_profile(self):
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.feed import AccountWidget
        self.world.featured["B"] = {"tags": [{"name": "fediverse", "statuses_count": "12"}],
                                    "people": [fakes.NEWS]}
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.win.on_link("fedtail:account/B")
        tab = self.win.tabs.currentWidget()
        self.assertIsInstance(tab, AccountWidget)
        rows = lambda: [w.text() for w in tab.info.findChildren(QLabel)
                        if w.objectName() == "featured"]
        self.pump(until=lambda: len(rows()) == 2)
        self.assertIn("fedtail:tag/fediverse", rows()[0])
        self.assertIn("(12)", rows()[0])
        self.assertIn("fedtail:account/N", rows()[1])

    def test_media_grid_square_around_focus(self):
        from PySide6.QtGui import QColor, QPixmap

        from fedtail.frontends.qt import card as card_module
        from fedtail.frontends.qt.card import CardSpec, PostRow
        self.assertEqual(card_module._focus(adapter.media({"meta": {"focus": {"x": 2,
                                                                              "y": "-0.5"}}})),
                         (1.0, -0.5))
        self.assertEqual(card_module._focus(adapter.media({})), (0.0, 0.0))
        # a 300×150 picture into 150×150: focus at the right edge → the right half
        self.assertEqual(card_module._crop_rect(300, 150, 150, 150, (1.0, 0.0)), (150, 0))
        self.assertEqual(card_module._crop_rect(300, 150, 150, 150, (0.0, 0.0)), (75, 0))
        self.assertEqual(card_module._crop_rect(150, 300, 150, 150, (0.0, 1.0)), (0, 0))  # top
        pm = QPixmap(300, 150)
        pm.fill(QColor("red"))
        self.assertEqual(card_module._fit(pm, 150, 150, 0, (0.0, 0.0)).size().width(), 150)
        st = status("096", BOB, minute=1)
        st["media_attachments"] = [
            {"type": "image", "url": f"https://x.example/{i}.png",
             "preview_url": f"https://x.example/{i}_s.png",
             "meta": {"small": {"width": 400, "height": 100}, "focus": {"x": 0.5, "y": 0}}}
            for i in range(2)]
        sizes = lambda: [w.size().toTuple() for w in row.findChildren(card_module.ClickLabel)
                         if w.objectName() == "media"]
        row = PostRow(CardSpec(key="096", entry=E(st)), self.win.ctx)
        self.assertNotEqual(sizes()[0], (150, 150))  # natural: its own shape
        self.core.cfg["ui"]["media_grid"] = "square"
        row = PostRow(CardSpec(key="096", entry=E(st)), self.win.ctx)
        self.assertEqual(sizes(), [(150, 150), (150, 150)])
        self.core.cfg["ui"]["media_grid"] = "natural"

    def test_alt_text_caption_and_reminder(self):
        from PySide6.QtGui import QColor, QPixmap
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow
        from fedtail.frontends.qt.compose import Compose
        st = status("097", BOB, minute=1)
        st["media_attachments"] = [{"type": "image", "url": "https://x.example/a.png",
                                    "preview_url": "https://x.example/a_s.png",
                                    "description": "кот на окне"}]
        caps = lambda r: [w for w in r.findChildren(QLabel) if w.objectName() == "altCaption"]
        self.assertEqual(caps(PostRow(CardSpec(key="097", entry=E(st)), self.win.ctx)), [])
        self.core.cfg["ui"]["alt_text"] = "caption"
        row = PostRow(CardSpec(key="097", entry=E(st)), self.win.ctx)
        self.assertIn("кот на окне", caps(row)[0].text())
        media = [w for w in row.findChildren(QLabel)
                    if w.objectName() == "media" and w.isVisibleTo(row)]
        self.assertEqual(media[0].accessibleDescription(), "кот на окне")
        self.core.cfg["ui"]["alt_text"] = "tooltip"

        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        pic = Path(self._tmp.name) / "p.png"
        pm = QPixmap(8, 8)
        pm.fill(QColor("blue"))
        pm.save(str(pic))
        dlg = Compose(self.win)
        dlg.show()
        dlg.text.setPlainText("смотрите")
        dlg._add_media(str(pic))
        before = len(self.world.posted)
        dlg.send()
        self.assertTrue(dlg.alt_box.isVisible())
        self.assertEqual(len(self.world.posted), before)  # asked first
        anyway = next(b for b in dlg.alt_box.buttons() if b.text() == i18n._("alt_send_anyway"))
        anyway.click()
        self.pump(until=lambda: len(self.world.posted) == before + 1)

        # describe it, with a focus point: both go with the upload
        from fedtail.frontends.qt import focus as focus_module
        self.assertEqual(focus_module.to_focus(0, 0, 100, 50), (-1.0, 1.0))
        self.assertEqual(focus_module.to_focus(75, 25, 100, 50), (0.5, 0.0))
        self.assertEqual(focus_module.from_focus((0.5, 0.0), 100, 50), (75.0, 25.0))
        dlg = Compose(self.win)
        dlg.show()
        dlg.text.setPlainText("ещё")
        dlg._add_media(str(pic))
        dlg.send()
        describe = next(b for b in dlg.alt_box.buttons() if b.text() == i18n._("alt_describe"))
        describe.click()
        fd = dlg.focus_dialog
        fd._clicked(fd.src.width() * 0.75, fd.src.height() * 0.5)
        fd.text.setPlainText("синий квадрат")
        fd.accept()
        self.assertEqual(dlg._media_list()[0][1:], ["синий квадрат", [0.5, 0.0]])
        dlg.send()
        self.pump(until=lambda: self.world.uploads and
                  self.world.uploads[-1][1:] == ("синий квадрат", [0.5, 0.0]))

    def test_number_keys_and_pinned_tabs(self):
        from PySide6.QtGui import QShortcut

        from fedtail.frontends.qt.window import MainWindow
        keys = lambda win: {sc.key().toString() for sc in win.findChildren(QShortcut)}  # noqa: E731
        self.assertIn("Alt+1", keys(self.win))
        self.assertNotIn("Ctrl+1", keys(self.win))  # ui.number_keys = "alt": as before
        self.core.cfg["ui"].update(number_keys="both", pin_tabs=True)
        other = MainWindow(self.core, self.bridge, self.theme)
        other.images.get = lambda url, cb, *a, **k: None
        self.addCleanup(other.deleteLater)
        self.assertTrue({"Alt+1", "Ctrl+9"} <= keys(other))
        other.quitting = True
        other.tray = None
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.win.open_thread("010")
        self.pump(until=lambda: self.win.tabs.count() > 1)
        i = self.win.tabs.count() - 1
        page = self.win.tabs.widget(i)
        self.win.pin_tab(page, True)
        self.assertTrue(self.win.tabs.tabText(i).startswith("📌"))
        self.win.close_tab(i)
        self.assertIs(self.win.tabs.widget(i), page)  # pinned: it stays
        self.win.pin_tab(page, False)
        self.win.close_tab(i)
        self.pump(0.05)
        self.assertNotEqual(self.win.tabs.widget(i), page)

    def test_a_big_thread_builds_only_near_the_screen(self):
        """12.11: a thread of hundreds of posts held all its cards and their pictures
        while the tab was open (~300 MB). More than THREAD_WINDOWED posts: windowed as a
        lane; the focus moved and "open every warning" reach the cards not built yet."""
        from fedtail.frontends.qt.feed import THREAD_WINDOWED, ThreadWidget
        root = self.world.add(status("9000", BOB, minute=1, text="корень"), home=True)
        prev = root["id"]
        for i in range(1, THREAD_WINDOWED + 30):
            st = status(f"9{i:03d}", NEWS, prev, "B", minute=1 + i % 50,
                        text="ответ " * 40 + str(i))
            if i % 7 == 0:
                st["spoiler_text"] = "осторожно"
            self.world.add(st)
            prev = st["id"]
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.win.open_thread("9000")
        tabs = lambda: [self.win.tabs.widget(i) for i in range(self.win.tabs.count())]  # noqa: E731
        self.pump(until=lambda: any(isinstance(w, ThreadWidget) and w.loaded
                                    for w in tabs()), timeout=15)
        tab = next(w for w in tabs() if isinstance(w, ThreadWidget))
        self.win.tabs.setCurrentWidget(tab)
        view = tab.view
        self.pump(0.5)
        self.assertTrue(view.windowed)
        self.assertGreater(len(view.model), THREAD_WINDOWED)
        self.assertLess(len(view.rows), len(view.model))  # not all of them built
        far = view.model[-1].key
        self.assertNotIn(far, view.rows)
        tab._all_cw()  # every warning open — the ones not built too
        tab.focus_on(far)
        self.pump(0.3)
        self.assertIn(far, view.rows)
        self.assertTrue(view.rows[far].spec.focus)
        self.assertFalse(view._spec("9000").focus)
        hidden = next(s.key for s in view.model if s.post.warning and s.key not in view.rows)
        view.scroll_to(hidden, "top")
        self.pump(0.3)
        self.assertTrue(getattr(view.rows[hidden], "cw_open", True))

    def test_thread_to_the_next_new_one(self):
        """NOTES/15: "↓ To the next new one (N)" in a thread's head — the unread comment
        after the card on top; none new — no button."""
        from fedtail.frontends.qt.feed import ThreadWidget
        self.world.add(status("8000", BOB, minute=1, text="корень"), home=True)
        for i, parent in ((1, "8000"), (2, "8000"), (3, "8001"), (4, "8000")):
            self.world.add(status(f"800{i}", NEWS, parent, "B", minute=1 + i,
                                  text="ответ " * 30 + str(i)))
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.mark_read(["8001", "8004"])  # 8002, 8003 new
        self.win.open_thread("8000")
        tabs = lambda: [self.win.tabs.widget(i) for i in range(self.win.tabs.count())]  # noqa: E731
        self.pump(until=lambda: any(isinstance(w, ThreadWidget) and w.loaded
                                    for w in tabs()), timeout=15)
        tab = next(w for w in tabs() if isinstance(w, ThreadWidget))
        self.win.tabs.setCurrentWidget(tab)
        self.pump(0.3)
        order = [i.post.id for i in tab.items]
        new = [x for x in order if x in ("8002", "8003")]
        self.assertFalse(tab.next_btn.isHidden())
        tab.next_new()
        self.assertEqual(tab.focus_id, new[0])
        tab.next_new()
        self.assertEqual(tab.focus_id, new[1])
        self.core.mark_read(["8002", "8003"])
        tab._next_count()
        self.assertTrue(tab.next_btn.isHidden())

    def test_a_slow_servers_video_plays_from_disk(self):
        """23.11: a server slow to answer — the player's own stream gave up in some 5 s
        ("Could not open file"), the second or third try played (from disk by then).
        Now it says it's fetching the video and plays the copy on disk once it's there.
        A real player, a real file, a real socket that waits 8 s before it answers."""
        import shutil
        import socket
        import threading
        from pathlib import Path

        from fedtail.frontends.qt import player
        if not player.available():
            self.skipTest("no QtMultimedia here")
        from PySide6.QtMultimedia import QMediaPlayer

        from fedtail.frontends.qt.player import VideoOverlay
        from fedtail.model import Media, Ref
        if shutil.which("ffmpeg") is None:
            self.skipTest("no ffmpeg to make a video")
        import subprocess
        video = Path(self._tmp.name) / "v.mp4"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                        "testsrc=size=160x120:rate=25", "-t", "2", "-pix_fmt", "yuv420p",
                        str(video)], check=True, timeout=60)
        body = video.read_bytes()
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(8)
        port = srv.getsockname()[1]
        asked = []

        def serve():
            while True:
                try:
                    c, _a = srv.accept()
                except OSError:
                    return
                threading.Thread(target=answer, args=(c,), daemon=True).start()

        def answer(c):
            c.recv(65536)
            asked.append(time.monotonic())
            time.sleep(8)  # slow: longer than the player waits
            try:
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: video/mp4\r\nContent-Length: "
                          + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body)
            except OSError:
                pass
            c.close()
        threading.Thread(target=serve, daemon=True).start()
        self.addCleanup(srv.close)
        own = self.core._own_hosts
        self.core._own_hosts = lambda: {*own(), "127.0.0.1"}  # media of my own server
        self.core._own_origins = lambda: {("127.0.0.1", port)}  # ... on its port
        self.addCleanup(setattr, self.core, "_own_hosts", own)
        self.addCleanup(delattr, self.core, "_own_origins")
        url = f"http://127.0.0.1:{port}/v.mp4"
        m = Media(Ref("mastodon", "t", "m1"), kind="video", url=url)
        overlay = VideoOverlay(self.win, self.win.ctx, m)
        self.addCleanup(overlay.close_player)
        # the stream gives up — said, and fetched whole
        self.assertTrue(self.pump(until=lambda: overlay.problem.text() ==
                                  i18n._("video_fetching"), timeout=20))
        self.assertTrue(self.pump(until=lambda: overlay.player.source().isLocalFile() and
                                  overlay.player.playbackState() ==
                                  QMediaPlayer.PlaybackState.PlayingState, timeout=30))
        self.assertTrue(overlay.problem.isHidden())
        self.assertEqual(overlay.player.error(), QMediaPlayer.Error.NoError)

    def test_through_a_proxy_the_video_is_fetched_first(self):
        """ui.video_via = "disk" (and "auto" with a proxy): the overlay doesn't open the
        server's stream — FFmpeg can't go through a SOCKS proxy and waited for a blocked
        server (a tester, 01.12): "fetching it whole", then played from disk."""
        from concurrent.futures import Future
        from unittest import mock

        from fedtail.frontends.qt import player
        if not player.available():
            self.skipTest("no QtMultimedia here")
        from fedtail.frontends.qt.player import VideoOverlay
        from fedtail.model import Media, Ref
        url = "https://e.test/proxied.mp4"
        self.core.cfg["ui"]["video_via"] = "disk"
        self.addCleanup(self.core.cfg["ui"].update, {"video_via": "auto"})
        images = self.win.images
        fut = Future()
        with mock.patch.object(images, "video_fetch", return_value=fut) as fetch:
            overlay = VideoOverlay(self.win, self.win.ctx,
                                   Media(Ref("mastodon", "t", "m2"), kind="video", url=url))
            self.addCleanup(overlay.close_player)
            fetch.assert_called_once_with(url)
        self.assertEqual(overlay.problem.text(), i18n._("video_fetching"))
        self.assertTrue(overlay.player.source().isEmpty())  # the server's: never opened
        path = images._video_path(url)
        path.write_bytes(b"\0" * 16)
        self.addCleanup(path.unlink, missing_ok=True)
        fut.set_result(str(path))
        self.assertTrue(self.pump(until=lambda: overlay.player.source().isLocalFile(),
                                  timeout=5))

    def test_a_busy_server_s_video_says_till_when(self):
        """HTTP 429: "can't play it" though it would in some minutes (26.12)."""
        from concurrent.futures import Future
        from unittest import mock

        from fedtail.frontends.qt import player
        if not player.available():
            self.skipTest("no QtMultimedia here")
        from fedtail.model import Media, Ref
        images, url = self.win.images, "https://busy.test/v.mp4"
        self.addCleanup(images._busy_hosts.clear)
        fut = Future()
        with mock.patch.object(images, "video_fetch", return_value=fut), \
                mock.patch.object(images, "prefetch_video"), \
                mock.patch.object(player.VideoOverlay, "_error"):
            overlay = player.VideoOverlay(self.win, self.win.ctx, Media(
                Ref("mastodon", "t", "m3"), kind="video", url=url))
            self.addCleanup(overlay.close_player)
            self.assertTrue(overlay._wait_for_disk("429"))
            self.assertEqual(overlay.problem.text(), i18n._("video_fetching"))
            images._busy_hosts["busy.test"] = time.monotonic() + 100  # it has answered
            self.assertTrue(self.pump(until=lambda: overlay.problem.text()
                                      == images.fetching_words(url), timeout=5))
            self.assertNotEqual(overlay.problem.text(), i18n._("video_fetching"))

    def test_a_sound_that_comes_late_is_not_played_out_of_sight(self):
        from concurrent.futures import Future
        from unittest import mock

        from fedtail.frontends.qt import player
        if not player.available():
            self.skipTest("no QtMultimedia here")
        from fedtail.model import Media, Ref
        images = self.win.images
        for n, path in enumerate((__file__, None)):
            fut = Future()
            with mock.patch.object(images, "video_fetch", return_value=fut), \
                    mock.patch.object(images, "prefetch_video"), \
                    mock.patch.object(player, "source", return_value=None):
                bar = player.AudioBar(Media(Ref("mastodon", "t", f"s{n}"), kind="audio",
                                            url="https://e.test/s.mp3"))
                self.addCleanup(bar.deleteLater)
                bar.toggle()
                self.assertEqual(bar.time.text(), i18n._("video_fetching"))
                with mock.patch.object(bar, "player") as p:
                    fut.set_result(path)
                    self.assertTrue(self.pump(until=lambda b=bar: b.time.text()
                                              != i18n._("video_fetching"), timeout=5))
                    self.assertEqual(bar.player is None, not path)  # ▶ asks once more
                p.play.assert_not_called()  # never shown: as in a lane left meanwhile
                self.assertEqual(p.setSource.called, bool(path))

    def test_a_threads_new_comments_stay_lit(self):
        """25.11: a thread's comments new as it opened are read on screen at once, and
        their mark of the new went before one looked — they stay lit (the card's
        "fresh", a tinted background) till the thread closes; threads.highlight_new off —
        only the mark."""
        from fedtail.frontends.qt.feed import ThreadWidget
        self.world.add(status("8100", BOB, minute=1, text="корень"), home=True)
        for i in (1, 2):
            self.world.add(status(f"810{i}", NEWS, "8100", "B", minute=1 + i,
                                  text=f"ответ {i}"))
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.mark_read(["8100", "8101"])  # read before: the post and one comment
        tabs = lambda: [self.win.tabs.widget(i) for i in range(self.win.tabs.count())]  # noqa: E731

        def opened():
            self.win.open_thread("8100")
            self.pump(until=lambda: any(isinstance(w, ThreadWidget) and w.loaded
                                        for w in tabs()), timeout=15)
            tab = next(w for w in tabs() if isinstance(w, ThreadWidget))
            self.win.tabs.setCurrentWidget(tab)
            self.pump(0.3)
            return tab
        tab = opened()
        self.assertEqual(tab.fresh, {"8102"})
        lit = lambda: {s.entry.id for s in tab.view.model if s.extra.get("fresh")}  # noqa: E731
        self.assertEqual(lit(), {"8102"})
        card = tab.view.rows["8102"].card
        self.assertEqual(card.property("fresh"), "true")
        self.assertEqual(tab.view.rows["8101"].card.property("fresh"), "false")
        self.assertIn("rgba(", self.win.theme._fresh_css())
        # read since (on screen, or by hand) and drawn anew: still lit
        self.core.mark_read(["8102"])
        tab._loaded(tab.items)
        self.assertFalse(tab.core.unread([n.post for n in tab.items]))
        self.assertEqual(lit(), {"8102"})
        # a comment that comes while it is open is lit too
        self.world.add(status("8103", NEWS, "8100", "B", minute=9, text="ещё"))
        tab.reload()
        self.pump(until=lambda: len(tab.items) == 4, timeout=15)
        self.assertEqual(lit(), {"8102", "8103"})
        # threads.highlight_new off: only the mark of the new
        self.core.cfg["feed"]["highlight_new"] = False
        self.addCleanup(self.core.cfg["feed"].__setitem__, "highlight_new", True)
        tab.fresh = set()
        tab._loaded(tab.items)
        self.assertEqual(lit(), set())

    def test_a_thread_opened_again_is_opened_anew(self):
        """04.12: a thread opened five times showed five times the lights and the "you
        came from here" of the first opening, and nothing new. threads.reopen_anew: read
        again, lit what is new now, standing on the post it is opened from now; off —
        only brought forward."""
        from fedtail.frontends.qt.feed import ThreadWidget
        self.world.add(status("8200", BOB, minute=1, text="корень"), home=True)
        for i in (1, 2):
            self.world.add(status(f"820{i}", NEWS, "8200", "B", minute=1 + i,
                                  text=f"ответ {i}"))
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.mark_read(["8200", "8201"])
        threads = lambda: [w for w in (self.win.tabs.widget(i)  # noqa: E731
                                       for i in range(self.win.tabs.count()))
                           if isinstance(w, ThreadWidget)]
        self.win.open_thread("8200")
        self.pump(until=lambda: threads() and threads()[0].loaded, timeout=15)
        tab = threads()[0]
        lit = lambda: {s.entry.id for s in tab.view.model if s.extra.get("fresh")}  # noqa: E731
        focus = lambda: {s.key for s in tab.view.model if s.focus}  # noqa: E731
        self.assertEqual(lit(), {"8202"})
        # read meanwhile; a new comment came; opened again from comment 8201
        self.core.mark_read(["8202"])
        self.world.add(status("8203", NEWS, "8200", "B", minute=9, text="ещё"))
        self.win.open_thread("8201")
        self.assertEqual(focus(), {"8201"})  # at once
        self.pump(until=lambda: len(tab.items) == 4, timeout=15)
        self.assertEqual(threads(), [tab])  # the same tab
        self.assertEqual(lit(), {"8203"})  # what is new now, not 8202 read since
        self.assertEqual(focus(), {"8201"})
        self.assertIs(self.win.tabs.currentWidget(), tab)
        # at = first_unread: it stands on the new one once read anew
        self.world.add(status("8204", NEWS, "8200", "B", minute=10, text="и ещё"))
        self.core.mark_read(["8203"])
        self.win.open_thread("8200", at="first_unread")
        self.pump(until=lambda: len(tab.items) == 5, timeout=15)
        self.assertEqual(focus(), {"8204"})
        self.assertEqual(lit(), {"8204"})
        # off: only brought forward, as it was left
        self.core.cfg["feed"]["reopen_anew"] = False
        self.addCleanup(self.core.cfg["feed"].__setitem__, "reopen_anew", True)
        self.world.add(status("8205", NEWS, "8200", "B", minute=11, text="и ещё раз"))
        self.win.open_thread("8201")
        self.pump(0.5)
        self.assertEqual(len(tab.items), 5)  # not read again
        self.assertEqual(lit(), {"8204"})

    def test_thread_keys(self):
        """] / [ the next / previous top comment, - folds the branch and shows it again
        (common/postkeys: one rule with GTK, the terminal and the page) — by key presses."""
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtWidgets import QApplication

        from fedtail.frontends.qt.feed import ThreadWidget
        self.world.add(status("8000", BOB, minute=1, text="корень"), home=True)
        for i, parent in ((1, "8000"), (2, "8000"), (3, "8001"), (4, "8000")):
            self.world.add(status(f"800{i}", NEWS, parent, "B", minute=1 + i,
                                  text=f"ответ {i}"))
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.win.open_thread("8000")
        tabs = lambda: [self.win.tabs.widget(i) for i in range(self.win.tabs.count())]  # noqa: E731
        self.pump(until=lambda: any(isinstance(w, ThreadWidget) and w.loaded
                                    for w in tabs()), timeout=15)
        tab = next(w for w in tabs() if isinstance(w, ThreadWidget))
        self.win.tabs.setCurrentWidget(tab)
        self.pump(0.3)
        view = tab.view

        def key(k):
            QApplication.sendEvent(view, QKeyEvent(QKeyEvent.Type.KeyPress, k,
                                                   Qt.KeyboardModifier.NoModifier))

        def at():
            return view._spec(view.cursor_key).entry.id
        key(Qt.Key.Key_BracketRight)
        key(Qt.Key.Key_BracketRight)
        self.assertEqual(at(), "8001")
        key(Qt.Key.Key_BracketRight)
        self.assertEqual(at(), "8002")  # 8003 (under 8001) stepped over
        key(Qt.Key.Key_BracketLeft)
        self.assertEqual(at(), "8001")
        deep = next(s.key for s in view.model if s.entry is not None and s.entry.id == "8003")
        key(Qt.Key.Key_Minus)
        self.assertIn(deep, view._hidden)
        key(Qt.Key.Key_Minus)
        self.assertNotIn(deep, view._hidden)
        # folded, the thread grows: the new reply is under the fold too, not alone below
        # its head; "to the next new one" into the branch shows it again (24.11)
        key(Qt.Key.Key_Minus)
        self.world.add(status("8005", NEWS, "8001", "B", minute=9, text="ответ 5"))
        tab.reload(quiet=True)
        self.pump(until=lambda: "8005" in tab.statuses, timeout=15)
        late = next(s.key for s in view.model if s.entry is not None and s.entry.id == "8005")
        self.assertIn(late, view._hidden)
        self.assertIn(deep, view._hidden)
        tab.focus_on("8005")  # what the head's "↓ N new" does with the post the core names
        self.assertNotIn(late, view._hidden)
        self.assertNotIn(deep, view._hidden)
        # threads.remember_folded: off — the thread opened again is whole; on — the branch
        # folded by the key is folded in the thread opened anew
        def again():
            self.win.tabs.removeTab(self.win.tabs.indexOf(self.win.tabs.currentWidget()))
            self.pump(0.2)
            self.win.open_thread("8000")
            self.pump(until=lambda: any(isinstance(w, ThreadWidget) and w.loaded
                                        for w in tabs()), timeout=15)
            new = next(w for w in tabs() if isinstance(w, ThreadWidget) and w.loaded)
            self.win.tabs.setCurrentWidget(new)
            self.pump(0.3)
            return new
        view.put_cursor(deep)
        key(Qt.Key.Key_Minus)
        self.assertIn(deep, view._hidden)
        tab = again()
        view = tab.view
        self.assertEqual(view._hidden, set())
        self.core.cfg["feed"]["remember_folded"] = True
        view.put_cursor(deep)
        key(Qt.Key.Key_Minus)
        tab = again()
        view = tab.view
        self.assertEqual(view._hidden, {deep, late})
        view.put_cursor(next(s.key for s in view.model if s.entry is not None
                             and s.entry.id == "8001"))
        key(Qt.Key.Key_Minus)  # shown again: forgotten
        tab = again()
        view = tab.view
        self.assertEqual(view._hidden, set())
        self.core.cfg["feed"]["remember_folded"] = False
        # the keys are the config's ([keys]): another's own letter does it, the old doesn't
        self.core.cfg["keys"]["next_comment"] = "n"
        view.put_cursor(next(s.key for s in view.model
                             if s.entry is not None and s.entry.id == "8001"))
        key(Qt.Key.Key_BracketRight)
        self.assertEqual(at(), "8001")
        key(Qt.Key.Key_N)
        self.assertEqual(at(), "8002")

    def test_the_windows_shortcuts_are_the_configs(self):
        """[keys]: a shortcut is made for what the config says, none for "" — they were
        written into the window."""
        from PySide6.QtWidgets import QWidget

        from fedtail.frontends.qt.keys import bind
        w = QWidget()
        hit = []
        cfg = {"keys": {"new_post": "Ctrl+J Alt+N", "refresh": "", "send": "Ctrl+Enter"}}
        made = bind(w, cfg, "new_post", lambda: hit.append(1))
        self.assertEqual([sc.key().toString() for sc in made], ["Ctrl+J", "Alt+N"])
        self.assertEqual(bind(w, cfg, "refresh", lambda: None), [])
        self.assertEqual([sc.key().toString() for sc in bind(w, cfg, "send", lambda: None)],
                         ["Ctrl+Return", "Ctrl+Enter"])  # the keypad's Enter too
        made[0].activated.emit()
        self.assertEqual(hit, [1])
        w.deleteLater()

    def test_thread_says_how_fetching_goes(self):
        from fedtail.frontends.qt.feed import ThreadWidget
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.cfg["feed"]["thread_progress"] = True
        self.win.open_thread("010")
        self.pump(until=lambda: any(isinstance(w, ThreadWidget) and w.loaded
                                    for w in self.win.extra_tabs()))
        tw = next(w for w in self.win.extra_tabs() if isinstance(w, ThreadWidget))
        self.core._thread_step(tw.root.id, "fetching", 2, 5)
        self.pump(until=lambda: "2" in tw.header.info.text() and "5" in tw.header.info.text())
        self.assertIn(tw.info_text, tw.header.info.text())

    def test_my_answer_shows_in_the_open_thread(self):
        """The thread open takes my answer in at once: the post says "arrived" itself — a
        round never counts my stored post new (30.10)."""
        from unittest import mock

        from fedtail.frontends.qt.feed import ThreadWidget
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.win.open_thread("010")
        self.pump(until=lambda: any(isinstance(w, ThreadWidget) and w.loaded
                                    for w in self.win.extra_tabs()))
        tw = next(w for w in self.win.extra_tabs() if isinstance(w, ThreadWidget))
        with mock.patch.object(self.core, "poll_now"):  # no round to bring it
            mine = self.core.post("me too", "private", reply_to="010").result(timeout=5)
            self.pump(until=lambda: mine["id"] in tw.statuses)
        self.assertIn(mine["id"], tw.statuses)

    def test_language_checked_and_sent_in_the_background(self):
        from fedtail.frontends.qt.compose import Compose
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.cfg["post"].update(lang_check=True, send_in_background=True)
        dlg = Compose(self.win)
        dlg.show()
        dlg.set_language("en")
        dlg.text.setPlainText("გამარჯობა მეგობრებო, დღეს თბილისში ძალიან ლამაზი ამინდია "
                              "და ქალაქი სავსეა")
        before = len(self.world.posted)
        dlg.send()
        self.assertTrue(dlg.lang_box.isVisible())
        self.assertEqual(len(self.world.posted), before)  # asked first
        switch = next(b for b in dlg.lang_box.buttons() if "(ka)" in b.text())
        switch.click()
        self.assertEqual(dlg._language(), "ka")
        self.assertTrue(dlg.isHidden())  # out of the way at once
        self.pump(until=lambda: dlg.sent)
        self.assertEqual(len(self.world.posted), before + 1)
        self.assertEqual(self.world.languages[-1], "ka")

    def test_sensitive_media_covered(self):
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow
        st = status("095", BOB, minute=1)
        st["sensitive"] = True
        st["media_attachments"] = [{"type": "image", "url": "https://x.example/a.png",
                                    "preview_url": "https://x.example/a_s.png",
                                    "meta": {"small": {"width": 400, "height": 300}}}]
        asked = []
        self.win.images.get = lambda url, cb, *a, **k: asked.append(url)
        row = PostRow(CardSpec(key="095", entry=E(st)), self.win.ctx)
        covers = [w for w in row.findChildren(QLabel) if w.text().startswith("⚠")]
        self.assertEqual(len(covers), 1)
        self.assertNotIn("https://x.example/a_s.png", asked)  # not even downloaded
        covers[0].clicked.emit()
        self.assertIn("https://x.example/a_s.png", asked)
        self.win.ctx.cfg["feed"]["sensitive_media"] = "show"
        asked.clear()
        PostRow(CardSpec(key="095", entry=E(st)), self.win.ctx)
        self.assertIn("https://x.example/a_s.png", asked)
        self.win.ctx.cfg["feed"]["sensitive_media"] = "hide"

    def test_arts_mode(self):
        """ui.arts_mode: no CW folding, no covers, server filters don't fold, no report."""
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow
        from fedtail.i18n import _
        st = status("096", BOB, minute=1, text="как есть")
        st["sensitive"] = True
        st["spoiler_text"] = "осторожно"
        st["filtered"] = [{"filter": {"title": "шум", "filter_action": "warn"}}]
        st["media_attachments"] = [{"type": "image", "url": "https://x.example/b.png",
                                    "preview_url": "https://x.example/b_s.png",
                                    "meta": {"small": {"width": 400, "height": 300}}}]
        bare = dict(st, spoiler_text="", filtered=[])
        cfg = self.win.ctx.cfg
        cfg["ui"]["expand_cw"] = False

        def menu_texts(row):
            from PySide6.QtWidgets import QMenu
            row.ensure_menu()  # filled when it opens
            return [a.text() for m in row.findChildren(QMenu) for a in m.actions()]

        asked = []
        self.win.images.get = lambda url, cb, *a, **k: asked.append(url)
        try:
            row = PostRow(CardSpec(key="096", entry=E(st)), self.win.ctx)
            self.assertFalse(row.cw_open)  # off: folded as usual
            self.assertIn(_("report"), menu_texts(row))
            cfg["ui"]["arts_mode"] = True
            row = PostRow(CardSpec(key="096", entry=E(st)), self.win.ctx)
            self.assertTrue(row.cw_open)  # neither the CW nor the filter folds it
            self.assertNotIn(_("report"), menu_texts(row))
            row = PostRow(CardSpec(key="097", entry=E(bare)), self.win.ctx)
            covers = [w for w in row.findChildren(QLabel) if w.text().startswith("⚠")]
            self.assertEqual(covers, [])
            self.assertIn("https://x.example/b_s.png", asked)  # shown straight away
        finally:
            cfg["ui"]["arts_mode"] = False
            cfg["ui"]["expand_cw"] = True

    def test_cw_card_makes_no_window_of_its_own(self):
        """A post under a CW: its folded part is shown or hidden while the card is being
        built — it must have its parent by then, or Qt makes a native window for it."""
        from PySide6.QtWidgets import QWidget

        from fedtail.frontends.qt.card import CardSpec, PostRow
        st = status("098", BOB, minute=1, text="под катом")
        st["spoiler_text"] = "осторожно"
        orphans = []
        real_set = QWidget.setVisible

        def watch(w, on):
            if on and w.parent() is None:
                orphans.append(w)
            real_set(w, on)
        QWidget.setVisible = watch
        try:
            for open_ in (True, False):
                self.win.ctx.cfg["ui"]["expand_cw"] = open_
                PostRow(CardSpec(key="098", entry=E(st)), self.win.ctx)
        finally:
            QWidget.setVisible = real_set
            self.win.ctx.cfg["ui"]["expand_cw"] = True
        self.assertEqual(orphans, [])

    def test_custom_emoji(self):
        """:blobcat: in a post and a name: a picture once it's downloaded."""
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow
        st = status("092", BOB, minute=1, text="привет :blobcat:")
        st["emojis"] = [{"shortcode": "blobcat", "url": "https://s.example/b.png"}]
        st["account"] = dict(st["account"], display_name="Bob :blobcat:",
                             emojis=st["emojis"])
        asked = []
        self.win.images.get = lambda url, cb, *a, **k: asked.append((url, cb))
        self.win.images.local = lambda url: None
        row = PostRow(CardSpec(key="092", entry=E(st)), self.win.ctx)
        html = lambda: " ".join(w.text() for w in row.findChildren(QLabel))
        self.assertIn(":blobcat:", html())
        self.assertTrue(asked)
        self.win.images.local = lambda url: "/tmp/b.png"  # it came
        for url, cb in asked:
            if (url or "").endswith("b.png"):  # the emoji, not the avatar
                cb(None)
        self.assertIn("<img", html())
        self.assertNotIn(">привет :blobcat:", html())
        self.win.ctx.cfg["feed"]["custom_emoji"] = False
        row = PostRow(CardSpec(key="092", entry=E(st)), self.win.ctx)
        self.assertNotIn("<img", " ".join(w.text() for w in row.findChildren(QLabel)))
        self.win.ctx.cfg["feed"]["custom_emoji"] = True

    def test_emoji_on_their_way_keep_the_cards_height(self):
        """Custom emoji not downloaded yet hold their place (a transparent picture of
        their size): the card is as tall before they come as after — ":long_code:" as
        words took two lines more, and the lane jumped as the pictures came (18.12).
        One that won't come is its :code: again."""
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import CardSpec, PostRow
        codes = " ".join(f":blobcat_heart_eyes_party_{i}:" for i in range(6))
        st = status("093", BOB, minute=1, text="привет " + codes)
        st["emojis"] = [{"shortcode": f"blobcat_heart_eyes_party_{i}",
                         "url": f"https://s.example/e{i}.png"} for i in range(6)]
        asked = []
        self.win.images.get = lambda url, cb, *a, **k: asked.append((url, cb, k))
        self.win.images.local = lambda url: None
        row = PostRow(CardSpec(key="093", entry=E(st)), self.win.ctx)
        row.resize(360, 400)
        text = lambda: " ".join(w.text() for w in row.findChildren(QLabel))
        before = row.heightForWidth(360)
        self.assertNotIn(">привет :blobcat", text())  # placeholders, not the words
        from fedtail.frontends.common.images import blank_png
        self.assertTrue(blank_png().startswith(b"\x89PNG"))
        self.win.images.local = lambda url: self.win.images.blank()  # they came
        for url, cb, _k in asked:
            if "/e" in (url or ""):
                cb(None)
        self.assertEqual(row.heightForWidth(360), before)
        # one that fails: its code as words again
        self.win.images.local = lambda url: None
        asked.clear()
        row = PostRow(CardSpec(key="093", entry=E(st)), self.win.ctx)
        for url, _cb, k in asked:
            if url.endswith("e0.png"):
                k["failed"]()
        self.assertIn(":blobcat_heart_eyes_party_0:", text().replace('title=":blob', ""))

    def test_unread_only(self):
        """Unread: what was unread on opening stays while you read it; leaving thins it."""
        self.win.start()
        self.pump(until=lambda: self.core.me is not None and "home" in self.win.lane_widgets)
        self.core.poll_once()
        self.core.mark_read(["011"])
        self.win.select_lane("home")
        lane = self.win.lane_widgets["home"]
        self.pump(until=lambda: "014" in lane.view.rows)
        posts = lambda: sorted(k for k in lane.view.rows if not k.startswith("__"))
        lane.set_filter("unread")
        self.pump(0.2)
        self.assertNotIn("011", posts())  # read already: not here
        self.assertIn("014", posts())
        self.assertFalse(lane.btn_older.isVisible())
        self.core.mark_read(["014"])  # read while looking at it: stays, greyed
        self.pump(0.1)
        self.assertIn("014", posts())
        self.win.select_lane("replies")  # leave and come back: it's gone
        self.pump(0.1)
        self.win.select_lane("home")
        self.pump(until=lambda: "014" not in lane.view.rows)
        self.assertEqual(self.core.choice("unread_only.home"), True)  # kept for this run
        self.assertIsNone(self.core.get_state("unread_only.home"))  # not past it

    def test_compose_inline_panel(self):
        """The post window lives inside the main one (the keyboard layout stays)."""
        from fedtail.frontends.qt.compose import Compose
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        first = Compose(self.win)
        first.show()
        self.assertFalse(first.isWindow())  # a panel, not a window of its own
        self.assertTrue(self.win.isAncestorOf(first))
        self.assertTrue(self.win.rect().contains(first.geometry()))
        first.text.setPlainText("черновик")
        second = Compose(self.win, self.core.store.get_status("011"))
        second.show()
        self.assertTrue(gone(first))  # one at a time…
        self.assertEqual(self.core.get_draft(first.key)["text"], "черновик")  # …kept
        second.reject()
        self.assertTrue(gone(second))
        self.win.cfg["ui"]["compose"] = "window"
        third = Compose(self.win)
        third.show()
        self.assertTrue(third.isWindow())  # the old way, when asked for
        third.reject()

    def test_the_inline_panel_is_dragged_by_its_title(self):
        """Pinned in the middle the panel hid the lane one read while writing (a tester,
        01.12): dragged by its title it stands where put, the next one too; a double
        click — the middle again."""
        from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication

        from fedtail.frontends.qt.compose import Compose
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.win.resize(1200, 900)
        self.pump(0.1)
        p = Compose(self.win)
        p.show()
        self.pump(0.1)
        middle = p.pos()
        head = p._grips[1]

        def mouse(kind, at, button=Qt.MouseButton.LeftButton):
            g = QPointF(head.mapToGlobal(QPoint(5, 5)) + at)
            QApplication.sendEvent(head, QMouseEvent(kind, QPointF(5, 5), g, button,
                                                     button, Qt.KeyboardModifier.NoModifier))
        mouse(QEvent.Type.MouseButtonPress, QPoint())
        mouse(QEvent.Type.MouseMove, QPoint(-2000, -2000))
        mouse(QEvent.Type.MouseButtonRelease, QPoint(-2000, -2000))
        self.assertEqual((p.x(), p.y()), (10, 10))  # the top left, within the window
        self.assertEqual(self.core.get_state("compose_at"), [0.0, 0.0])
        p.reject()
        q = Compose(self.win)
        q.show()
        self.pump(0.1)
        self.assertEqual((q.x(), q.y()), (10, 10))  # the next one where the last was put
        head = q._grips[1]
        mouse(QEvent.Type.MouseButtonDblClick, QPoint())
        self.assertEqual(q.pos(), middle)
        q.reject()

    def test_start_lane(self):
        self.win.cfg["ui"]["start_lane"] = "none"  # the default: nothing opens by itself
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.pump(until=self.win.curtain_shown)
        self.assertNotIn("home", self.win.lane_widgets)  # not even built, nothing read
        self.win.cfg["ui"]["start_lane"] = "replies"
        self.win._open_start_lane()
        self.assertFalse(self.win.curtain_shown())
        self.assertIn("replies", self.win.lane_widgets)

    def test_the_curtain_swings_from_the_first_frame(self):
        """The window opens on the curtain with its opossum swinging — made and shown,
        nothing connected yet; first_paint runs the start only once a frame is out;
        the lanes come and lift it; after the first round the swing runs out."""
        from fedtail.frontends.qt.window import first_paint
        self.assertIsNone(self.core.me)  # nothing asked of the server yet
        self.assertTrue(self.win.curtain_shown())
        self.assertTrue(self.win._swinging)
        self.assertEqual(self.win._swing.state(), self.win._swing.MovieState.Running)
        started = []
        first_paint(self.win.curtain, lambda: started.append(self.win._swinging))
        self.assertEqual(started, [])  # not before a frame
        self.win.curtain.repaint()
        self.pump(until=lambda: started)
        self.assertEqual(started, [True])  # the opossum swung before the start began
        self.win.cfg["ui"]["start_lane"] = "home"
        self.core.start_polling = lambda: None  # the first round by hand, below
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.pump(until=lambda: not self.win.curtain_shown())  # the start lane lifts it
        self.win.close_all()
        self.assertTrue(self.win._swinging)  # still starting: the first round not in
        self.core.poll_once()
        self.pump(until=lambda: getattr(self.win, "_swing_ending", False) or
                  not self.win._swinging)
        self.win._swing_frame(self.win._swing.frameCount() - 1)
        self.assertFalse(self.win._swinging)
        # a click on a lane still lifts the curtain
        self.win.select_lane("home")
        self.pump(0.05)
        self.assertFalse(self.win.curtain_shown())

    def test_tiles_on_the_curtain(self):
        """window.tiles: the curtain has the lanes as tiles under the opossum, section by
        section as the sidebar (common/sidebar.overview); the lanes' list steps aside
        while it is up; a tile opens its lane and the list is back (31.10)."""
        from PySide6.QtWidgets import QToolButton
        self.win.cfg["ui"]["tiles"] = "lanes"
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.pump(until=lambda: "home" in self.win.lane_items)
        self.win.close_all()
        self.assertTrue(self.win.curtain_shown())
        self.assertFalse(self.win.lanes.isVisible())
        tiles = self.win.curtain_tiles.findChildren(QToolButton, "laneTile")
        self.assertTrue(tiles)
        home = next(b for b in tiles if b.text().split("\n")[-1] == self.win.lane_title("home"))
        home.click()
        self.pump(0.05)
        self.assertFalse(self.win.curtain_shown())
        self.assertTrue(self.win.lanes.isVisible())
        self.assertEqual(self.win.lane_now, "home")
        self.win.cfg["ui"]["tiles"] = "none"  # the curtain as it was
        self.win.close_all()
        self.assertTrue(self.win.lanes.isVisible())
        self.assertFalse(self.win.curtain_tiles.isVisible())

    def test_tabs_and_the_curtain(self):
        """A tab already open, called from under the curtain, comes out of it (my own
        profile from my name); Enter in the sidebar search opens the search, not the last
        lane; a sidebar rebuild (lists refreshed) leaves the tab in front where it is."""
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent

        from fedtail.frontends.qt.feed import AccountWidget, SearchWidget
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.pump(until=lambda: "home" in self.win.lane_items)
        me = self.core.me["id"]
        self.win.open_account(me)
        prof = self.win.tabs.currentWidget()
        self.assertIsInstance(prof, AccountWidget)
        self.win.close_all()  # Esc: the curtain
        self.assertTrue(self.win.curtain_shown())
        # a poll round on: the curtain's opossum swings (a QMovie); over: it stands still
        from unittest import mock
        with mock.patch.object(type(self.core), "poll_state", return_value={"busy": True}):
            self.win._curtain_swing()
            self.assertTrue(self.win._swinging)
            self.assertTrue(self.win._swing.isValid())
            self.assertEqual(self.win._swing.state(), self.win._swing.MovieState.Running)
        # over (said outright: the window's own polling may be in a round right now): the
        # swing runs to its last frame first (where the sticker stands still), then stops
        with mock.patch.object(type(self.core), "poll_state", return_value={"busy": False}):
            self.win._curtain_swing()
            self.assertTrue(self.win._swinging)
            self.assertTrue(self.win._swing_ending)
            self.win._swing_frame(self.win._swing.frameCount() - 1)
        self.assertFalse(self.win._swinging)
        self.assertEqual(self.win._swing.state(), self.win._swing.MovieState.NotRunning)
        self.assertFalse(self.win.curtain_icon.pixmap().isNull())
        self.win.open_account(me)  # a click on my name
        self.assertFalse(self.win.curtain_shown())
        self.assertIs(self.win.tabs.currentWidget(), prof)
        # Enter in the sidebar search, from the curtain
        self.win.close_all()
        box = self.win.search_box
        box.setFocus()
        box.setText("linux")
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            self.app.sendEvent(box, QKeyEvent(kind, Qt.Key.Key_Return,
                                              Qt.KeyboardModifier.NoModifier))
        # the search tab comes in a moment (0.05 s was too short on Windows' CI)
        self.pump(until=lambda: isinstance(self.win.tabs.currentWidget(), SearchWidget))
        self.assertFalse(self.win.curtain_shown())
        # the sidebar built again behind the search tab: the search stays in front
        self.win._rebuild_sidebar()
        self.pump(0.05)
        self.assertIsInstance(self.win.tabs.currentWidget(), SearchWidget)

    def test_remote_post_menu_whole_text_and_tildes(self):
        """A post from another server: "Read it whole" in ⋯, the dialog from what its
        server gave; "From another account" when the window has one; ~~x~~ struck."""
        from PySide6.QtWidgets import QLabel, QMenu

        from fedtail.frontends.qt.card import CardSpec, PostRow
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        st = status("098", BOB, minute=30, text="свой ~~плагин~~ тропу")
        st["uri"] = "https://social.example/statuses/98"
        self.win.ctx.act_as = lambda s: [("work", "@w")]
        self.win.ctx.do_act_as = lambda s, t, a: done.append((t, a))
        done = []
        row = PostRow(CardSpec(key="098", entry=E(st)), self.win.ctx)
        row.ensure_menu()
        texts = [a.text() for m in row.findChildren(QMenu) for a in m.actions()]
        self.assertIn("Читать целиком (с сервера автора)", texts)
        self.assertIn("От другого аккаунта", texts)
        sub = next(m for m in row.findChildren(QMenu) if m.title() == "От другого аккаунта")
        next(a for a in sub.actions() if a.text() == "★ Лайк от @w").trigger()
        self.assertEqual(done, [("work", "fav")])
        self.assertTrue(any("<s>плагин</s>" in w.text() for w in row.findChildren(QLabel)))
        self.win.cfg["feed"]["text_markup"] = False
        plain = PostRow(CardSpec(key="098", entry=E(st)), self.win.ctx)
        self.assertFalse(any("<s>" in w.text() for w in plain.findChildren(QLabel)))
        from concurrent.futures import Future
        event = {"type": "Event", "name": "Встреча", "summary": "",
                 "content": "<p>приходите</p>", "url": "https://e.example/1",
                 "start": "2026-11-01T18:00:00Z", "end": "", "location": "Библиотека"}

        def answer(got):
            f = Future()
            f.set_result(got)
            return f
        self.win.ctx.view.long_form = lambda _p: answer(event)
        self.core.store.put_statuses([st])  # a card's post is a stored one
        dlg = self.win.read_whole(st)  # the common place, the same as every window's
        self.pump(until=lambda: dlg.page is not None
                  and any(r.kind == "heading" for r in dlg.page.rows))
        self.assertEqual(next(r.title for r in dlg.page.rows if r.kind == "heading"), "Встреча")
        self.assertTrue(any(r.line == "Библиотека" for r in dlg.page.rows))
        dlg.close()
        self.win.ctx.view.long_form = lambda _p: answer(None)  # nothing: the page says so
        dlg = self.win.read_whole(st)
        self.pump(until=lambda: dlg.page is not None and dlg.page.name == "long_form")
        self.assertEqual(dlg.page.rows, [])
        dlg.close()

    def test_a_broken_card_leaves_no_hole(self):
        """A card that fails to build is said in its place; the cards after it are
        built as ever (one exception stopped the loop: holes in the lane, 29.10)."""
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt import feedview
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        real = feedview.row_class

        def picky(spec):
            cls = real(spec)
            if getattr(spec, "key", "") == "011":
                def boom(*_a, **_k):
                    raise ValueError("odd post")
                return boom
            return cls
        feedview.row_class = picky
        try:
            self.win.select_lane("home")
            lane = self.win.lane_widgets["home"]
            lane.refresh()
            view = lane.view
            self.pump(until=lambda: "011" in view.rows and not view._pending)
            self.assertIsInstance(view.rows["011"], QLabel)
            self.assertIn(i18n._("card_broken", err="ValueError"), view.rows["011"].text())
            others = [k for k in view.keys() if k != "011"]
            self.assertTrue(others and all(k in view.rows for k in others[:3]))
        finally:
            feedview.row_class = real

    def test_columns_side_by_side(self):
        """❯: the lanes in columns, the same widgets moved over; a lane clicked on the
        left comes as one more column; ✕ takes it away; back to one lane where I was."""
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.pump(until=lambda: "home" in self.win.lane_items)
        self.win.select_lane("home")
        people = self.win.lane_widgets["home"]
        self.win.columns_btn.setChecked(True)
        cols = self.win.columns
        self.assertIsNotNone(cols)
        self.assertEqual(cols.names(), ["home", "replies", "activity"])
        self.assertIs(self.win.lane_widgets["home"], people)  # moved, not built anew
        self.assertTrue(self.win.lane_on_screen("replies"))
        self.assertEqual(self.core._active_lanes, {"home", "replies", "activity"})
        self.win.select_lane("mentions")
        self.assertEqual(cols.names()[-1], "mentions")
        self.assertEqual(cols.focused, "mentions")
        self.assertEqual(self.win.current_lane(), "mentions")
        self.assertEqual(self.core.get_state("columns")[-1], "mentions")
        cols.move("mentions", -1)
        self.assertEqual(cols.names()[-2], "mentions")
        self.win.close_column("replies")
        self.assertNotIn("replies", cols.names())
        self.assertFalse(self.win.lane_on_screen("replies"))
        self.win.columns_btn.setChecked(False)
        self.pump(0.05)
        self.assertIsNone(self.win.columns)
        self.assertEqual(self.win.current_lane(), "mentions")
        self.assertIs(self.win.stack.currentWidget(), self.win.lane_widgets["mentions"])
        self.assertEqual(self.core._active_lanes, set())
        # the next time: as left
        self.win.set_columns(True)
        self.assertEqual(self.win.columns.names(), ["home", "mentions", "activity"])

    def test_disk_cache_keeps_to_its_size(self):
        """Over ui.image_disk_mb the pictures used longest ago go; other files stay."""
        import hashlib

        from fedtail.frontends.qt.images import Images
        imgs = Images(self.core, self.win.bridge)
        self.core.cfg["ui"]["image_disk_mb"] = 1
        old = time.time() - 3600
        for i in range(6):  # 6 × 300 KB: over a megabyte
            p = imgs.cache_dir / hashlib.sha1(f"u{i}".encode()).hexdigest()
            p.write_bytes(b"x" * 300_000)
            os.utime(p, (old + i, old + i))
        other = imgs.cache_dir / "notify-icon.png"
        other.write_bytes(b"x" * 400_000)
        gone = imgs.prune_disk()
        self.assertGreaterEqual(gone, 3)
        left = sorted(p.name for p in imgs.cache_dir.iterdir() if len(p.name) == 40)
        newest = hashlib.sha1(b"u5").hexdigest()
        self.assertIn(newest, left)  # the newest stays
        self.assertNotIn(hashlib.sha1(b"u0").hexdigest(), left)  # the oldest goes
        self.assertTrue(other.exists())  # not ours: never touched

    def test_a_failed_picture_comes_later_without_a_restart(self):
        """The server answered 5xx twice: the picture is asked again by itself later,
        and the card that gave up on it gets it when it comes."""
        from PySide6.QtGui import QImage

        from fedtail.frontends.qt.images import Images
        imgs = Images(self.core, self.win.bridge)
        url, side = "https://media.example/small/1.jpeg", 400
        key = (url, side)
        got, gave_up = [], []
        asked = []
        imgs._ask = lambda k: asked.append(k)  # no network: we play the server
        imgs.why[url] = ("network", "HTTP 503")
        imgs.waiting[key] = [(got.append, lambda: gave_up.append(1))]
        imgs.patient.add(key)  # the quick second try is spent already
        imgs._failed(key)
        self.assertEqual(gave_up, [1])  # the card shows "no picture" for now
        self.assertEqual(imgs.tries[url], 1)  # and a later try is planned
        imgs._again(url)  # the timer fires
        self.assertEqual(asked, [key])
        img = QImage(4, 4, QImage.Format.Format_RGB32)
        img.fill(0)
        imgs._ready(key, img)
        self.assertEqual(len(got), 1)  # the card that gave up has its picture
        self.assertNotIn(url, imgs.tries)
        # nobody waits any more: a timer firing late asks nothing
        imgs._again(url)
        self.assertEqual(asked, [key])

    def test_download_in_pieces_no_half_files(self):
        """Saving a video not in the cache: written a piece at a time under its own name;
        a download cut off halfway leaves nothing behind."""
        from fedtail.frontends.qt.images import Images
        imgs = Images(self.core, self.win.bridge)
        folder = Path(self._tmp.name) / "dl"
        from unittest import mock
        self.enterContext(mock.patch("fedtail.core.remote.check"))  # (made-up name: no DNS)

        class Resp:
            is_redirect = False

            def __init__(self, chunks, fail=False):
                self.chunks, self.fail = chunks, fail
                self.headers = {"Content-Type": "video/mp4"}

            def close(self):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

            def raise_for_status(self):
                pass

            def iter_content(self, _size):
                yield from self.chunks
                if self.fail:
                    raise OSError("connection reset")

        class Http:
            def __init__(self, resp):
                self.resp, self.kw = resp, None

            def get(self, url, **kw):
                self.kw = kw
                return self.resp

        imgs.http = Http(Resp([b"ab", b"cd", b"ef"]))
        path = self.bridge_wait(imgs.save("https://x/clip.mp4", folder))
        self.assertEqual(path.read_bytes(), b"abcdef")
        self.assertTrue(imgs.http.kw.get("stream"))
        imgs.http = Http(Resp([b"half"], fail=True))
        fut = imgs.save("https://x/other.mp4", folder)
        self.pump(until=fut.done)
        with self.assertRaises(OSError):
            fut.result()
        self.assertEqual(sorted(f.name for f in folder.iterdir()), [path.name])

    def test_activity_rows_say_when_and_approve(self):
        """A row in Likes & boosts says when; one waiting for my approval has the two
        buttons, and ✔ answers the server's request."""
        from PySide6.QtWidgets import QLabel, QPushButton

        from fedtail.i18n import _
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        mine = self.world.add(status("190", ME, minute=1, vis="public"), home=True)
        reply = dict(status("191", BOB, minute=2, vis="public"), in_reply_to_id="190")
        self.world.act("q1", "favourite", NEWS, mine, minute=1)
        self.world.act("q2", "pending.reply", BOB, reply, minute=2)
        self.world.interactions = [{"id": "rq", "type": "reply", "account": BOB,
                                    "status": mine, "reply": reply}]
        self.core.poll_once()
        self.win.select_lane("activity")
        w = self.win.lane_widgets["activity"]
        self.pump(until=lambda: w.clear_btn is not None and w.view.rows)
        self.pump(0.2)
        when = self.theme.date("2099-10-14T11:01:00.000Z")
        self.assertTrue(any(when in lab.text() for lab in w.findChildren(QLabel)))
        # the server says it can't clear: the button goes at once
        self.assertFalse(w.clear_btn.isHidden())
        self.core._learn("dismiss", False)
        self.pump(until=lambda: w.clear_btn.isHidden())
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)  # old rows
        ok = [b for b in w.findChildren(QPushButton) if b.text() == _("ok_interaction")
              and b.isVisible()]
        self.assertEqual(len(ok), 1)
        ok[0].click()
        self.pump(until=lambda: self.world.answered == [("rq", True)])

    def test_activity_shown_again_stands_on_the_new_event(self):
        """Activity left scrolled up among old events (the author answered follow requests
        there, dated when they came) and shown again with a new event under them: it
        stands on the new one, not where it was left (13.12, the third time)."""
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        for i in range(40):
            mine = self.world.add(status(f"7{i:02d}", ME, minute=1, vis="public"), home=True)
            self.world.act(f"q{i:02d}", "favourite", NEWS, mine, minute=1 + i % 50)
        self.core.poll_once()
        self.win.select_lane("activity")
        w = self.win.lane_widgets["activity"]
        view = w.view
        self.pump(until=lambda: len(view.rows) > 5)
        self.pump(1.0)
        self.core.mark_activity_seen()
        sb = view.verticalScrollBar()
        self.assertGreater(sb.maximum(), 0)
        sb.setValue(sb.maximum() // 3)  # up among the old ones
        self.pump(0.3)
        self.win.select_lane("home")
        self.pump(0.3)
        late = self.world.add(status("790", ME, minute=2, vis="public"), home=True)
        self.world.act("qnew", "reblog", BOB, late, minute=59)
        self.core.poll_once()
        self.pump(0.3)
        self.win.select_lane("activity")
        self.pump(1.5)
        self.assertEqual(len(view.unread_keys()), 1)
        key = view.unread_keys()[0]
        self.assertIn(key, view.rows, (sb.value(), sb.maximum()))  # built: it is in sight
        top = view._top(view.rows[key]) - sb.value()
        self.assertTrue(-20 < top < view.viewport().height(), (top, sb.value(), sb.maximum()))

    def test_an_activity_rows_names_ask_for_their_emoji(self):
        """:blobcat: in a name in Activity: its picture asked for and put in, as on a card
        (it stood as :code:, 30.10)."""
        from unittest import mock
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        mine = self.world.add(status("192", ME, minute=1, vis="public"), home=True)
        cat = dict(NEWS, id="CAT", acct="cat@x.example", display_name="Cat :blob:",
                   emojis=[{"shortcode": "blob", "url": "https://x.example/blob.png",
                            "static_url": "https://x.example/blob.png"}])
        self.world.act("q3", "favourite", cat, mine, minute=3)
        asked = []
        real_get = self.win.ctx.images.get
        with mock.patch.object(self.win.ctx.images, "get",
                               lambda url, *a, **k: (asked.append(url), real_get(url, *a, **k))):
            self.core.poll_once()
            self.win.select_lane("activity")
            self.pump(until=lambda: "https://x.example/blob.png" in asked, timeout=5)
        self.assertIn("https://x.example/blob.png", asked)

    def _inline_world(self):
        """Home with a post whose three pictures sit two between paragraphs and one loose;
        its layout (feed.inline_images) not known yet, many cards on both sides."""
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
                                      text=f"filler {i} " + "words " * 30), home=True)
        self.layout = {"v": 1, "edited": "", "blocks": [
            {"kind": "text", "html": "<p>first part</p>"},
            {"kind": "image", "src": "https://example.test/p1.png", "alt": "alt one",
             "link": "", "media_id": "m1"},
            {"kind": "text", "html": "<p>middle part</p>"},
            {"kind": "image", "src": "https://example.test/p2.png", "alt": "", "link": "",
             "media_id": "m2"},
            {"kind": "text", "html": "<p>last part</p>"}]}

    def test_a_post_with_its_authors_layout_draws_text_and_pictures_in_order(self):
        """feed.inline_images: the card is the blocks in order, the grid keeps the loose
        picture, a click on a picture opens the viewer at its place among all, and a layout
        that comes later (status_updated) does not move the reader."""
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import PostRow
        self.win.start()
        self.pump(until=lambda: self.core.me is not None and "home" in self.win.lane_widgets)
        self._inline_world()
        self.core.poll_once()
        self.win.select_lane("home")
        view = self.win.lane_widgets["home"].view
        self.pump(until=lambda: "120" in view.rows, timeout=5)

        def parts(row):
            """(y, kind, widget) of the text labels and the pictures of a card, top down."""
            out = [(w.mapTo(row, w.rect().topLeft()).y(), "text", w)
                   for w in row.findChildren(QLabel)
                   if w.objectName() == "postText" and w.isVisibleTo(row)]
            out += [(w.mapTo(row, w.rect().topLeft()).y(), "image", w)
                    for w in row.findChildren(QLabel)
                    if w.objectName() == "media" and w.isVisibleTo(row)]
            return sorted(out, key=lambda t: t[0])
        row = view.rows["120"]
        self.assertEqual([k for _y, k, _w in parts(row)],
                         ["text", "image", "image", "image"])  # before: text, then the grid

        # a post well below the inline one is the reader's place
        keys = view.keys()
        key = keys[keys.index("120") + 8]
        sb = view.verticalScrollBar()
        sb.setValue(view._ys[key] - 5)
        self.pump(0.3)
        before = view._anchor()
        self.assertIsNotNone(before)
        shown = []
        self.win.ctx.show_images = lambda media, i: shown.append((list(media), i))
        self.core.store.set_inline("120", self.layout)
        self.core.emit("status_updated", self.core.store.get_status("120"))
        self.pump(0.5)
        after = view._anchor()
        self.assertEqual(before[0], after[0])  # the same card on top of the screen
        self.assertLess(abs(before[1] - after[1]), 4, (before, after))  # and where it was

        sb.setValue(view._ys["120"])  # look at the inline card
        self.pump(0.3)
        row = view.rows["120"]
        got = parts(row)
        self.assertIsInstance(row, PostRow)
        self.assertEqual([k for _y, k, _w in got],
                         ["text", "image", "text", "image", "text", "image"])
        texts = [w.text() for _y, k, w in got if k == "text"]
        self.assertTrue(texts[0].count("first part") and texts[1].count("middle part")
                        and texts[2].count("last part"))
        pics = [w for _y, k, w in got if k == "image"]
        self.assertIn("alt one", pics[0].toolTip())
        self.assertEqual(pics[0].accessibleDescription(), "alt one")
        pics[1].clicked.emit()  # the second block picture
        self.assertEqual(len(shown), 1)
        urls = [m.url for m in shown[0][0]]
        self.assertEqual(urls, ["https://example.test/p1.png", "https://example.test/p2.png",
                                "https://example.test/p3.png"])  # all three, reading order
        self.assertEqual(shown[0][1], 1)
        pics[2].clicked.emit()  # the loose one, in the grid, last
        self.assertEqual(shown[1][1], 2)
        self.assertEqual(len(shown[1][0]), 3)

    def test_new_pill_agrees_with_the_store(self):
        self.win.start()
        self.pump(until=lambda: self.core.me is not None and "home" in self.win.lane_widgets)
        self.core.poll_once()
        lane = self.win.lane_widgets["home"]
        self.win.select_lane("home")
        self.pump(until=lambda: lane.pill.text() and not lane.pill.isHidden())
        # read by a road that sends no event (another client, an old bug): the pill
        # follows the store the next time it's drawn
        self.core.store.mark_read([r.status_id for r in lane.view.rows.values()
                                   if r.status_id])
        lane.update_strip()
        self.assertTrue(lane.pill.isHidden())
        # someone goes into a list: Home drops them at once, the badge and pill agree
        self.world.add(status("040", BOB, minute=40), home=True)
        self.core.poll_once()
        self.pump(until=lambda: "040" in lane.view.rows)
        self.bridge_wait(self.core.create_list("Друзья", add="B"))
        self.pump(until=lambda: "040" not in lane.view.rows)
        self.assertEqual(self.win.lane_items["home"].count, len(lane.view.unread_keys()))

    def test_a_follow_request_opens_the_profile_here(self):
        """The person asking to follow: their @name opens their profile in fedtail,
        not in the browser (as GTK's) — the request a row of events, in any lane that
        takes them (Requests here: its lane is shown); its ✔ answers it."""
        from PySide6.QtWidgets import QLabel, QPushButton

        from fedtail.frontends.qt.card import EventRow
        from fedtail.i18n import _
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.world.requests.append(BOB)
        self.core.poll_once()
        self.win.select_lane("requests")
        w = self.win.lane_widgets["requests"]
        self.pump(until=lambda: any(isinstance(r, EventRow) for r in w.view.rows.values()))
        row = next(r for r in w.view.rows.values() if isinstance(r, EventRow))
        from fedtail.frontends.qt.feed import AccountWidget
        label = next(x for x in row.findChildren(QLabel) if "fedtail:account/" in x.text())
        self.assertFalse(label.openExternalLinks())
        label.linkActivated.emit(f"fedtail:account/{BOB['id']}")
        self.assertIsInstance(self.win.tabs.currentWidget(), AccountWidget)
        self.win.select_lane("requests")
        yes = next(b for b in row.findChildren(QPushButton) if b.text() == _("ok_interaction"))
        yes.click()
        self.pump(until=lambda: not self.core.follow_requests)

    def test_an_answered_follow_request_redraws_the_lane_once(self):
        """The author's 07.12 log: one accepted request made Activity draw itself seven
        times in 1.7 s (requests_updated, activity_updated, lanes_updated, the stream's
        notification, the next round's repeat) and the rows jumped. A burst draws it at
        most twice (the first at once, one for the rest), the card the reader looks at
        stays where it was."""
        from fedtail.frontends.qt.feed import LaneWidget
        from fedtail.i18n import _
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        for i in range(30):
            n = self.world.act(f"f{i:02d}", "favourite", NEWS,
                               status(f"3{i:02d}", ME, minute=i % 50, vis="public"))
            n["created_at"] = f"2026-12-01T10:{i:02d}:00.000Z"
        self.world.requests.append(BOB)
        self.core.poll_once()
        for i in range(25):  # newer ones below it, so the request is in the middle
            self.world.act(f"g{i:02d}", "favourite", NEWS,
                           status(f"4{i:02d}", ME, minute=i, vis="public"), minute=i)
        self.core.poll_once()
        self.pump(0.2)
        self.win.select_lane("activity")
        w = self.win.lane_widgets["activity"]
        self.pump(until=lambda: len(w.view.keys()) > 3)
        self.pump(0.5)

        keys = list(w.view.order)
        req = "event:follow_request:B"
        self.assertIn(req, keys)
        # the reader looks at the request, not at the lane's start
        w.view.scroll_to(req, "top")
        w.view.verticalScrollBar().setValue(w.view.verticalScrollBar().value() - 40)
        self.pump(0.5)
        draws = []
        orig = LaneWidget._refresh
        LaneWidget._refresh = lambda s: (draws.append(s.name), orig(s))[1]
        try:
            below = "event:g00"  # the row after the request: where the screen shows it
            held = w.view._ys[below] - w.view.verticalScrollBar().value()
            row = w.view.rows[req]
            from PySide6.QtWidgets import QPushButton
            yes = next(b for b in row.findChildren(QPushButton)
                       if b.text() == _("ok_interaction"))
            yes.click()
            self.world.act("g99", "follow", BOB, minute=58)  # BOB follows now
            self.core.poll_once()
            self.pump(until=lambda: not self.core.follow_requests)
            self.pump(1.0)
            self.core.poll_once()
            self.pump(1.0)
            held_after = w.view._ys[below] - w.view.verticalScrollBar().value()
        finally:
            LaneWidget._refresh = orig
        self.assertLessEqual(len([d for d in draws if d == "activity"]), 2, draws)
        self.assertNotIn(req, w.view.keys())
        # the request's row goes: the row after it stays where the reader sees it
        self.assertLessEqual(abs(held_after - held), 4, (held, held_after))

    def test_settings_open_again_after_closing(self):
        """27.10: the settings window closed (and deleted with it), opened again — a
        crash on the Python side's handle to the deleted one."""
        from PySide6.QtCore import QCoreApplication, QEvent
        self.win.open_settings()
        first = self.win._settings
        first.close()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.pump(0.1)
        self.win.open_settings()
        self.assertIsNot(self.win._settings, first)
        self.assertTrue(self.win._settings.isVisible())
        self.win._settings.close()

    def test_what_to_sync_opens_the_settings_window(self):
        """≡ → Sync → "What to sync…": the settings window at its Sync chapter, not the
        settings drawn as the place's form (28.10: a mess of fields)."""
        from fedtail.frontends.common.places import Out
        from fedtail.frontends.qt.place import PlaceDialog
        pw = PlaceDialog(self.win, "sync")
        pw.answered(None, Out(open={"page": "settings", "tab": "sync"}), None)
        self.pump(0.1)
        dlg = self.win._settings
        self.assertTrue(dlg.isVisible())
        self.assertEqual(dlg.current, "sync")
        self.assertEqual(pw.name, "sync")  # the place stays where it was
        dlg.close()
        pw.close()

    def test_tray_icon_goes_at_exit_and_can_be_off(self):
        """The tray icon is dropped before fedtail leaves (Windows kept a dead one per
        restart), dropping it twice is harmless, and ui.tray = false makes none."""
        from fedtail.frontends.qt.window import MainWindow
        self.win.drop_tray()
        self.assertIsNone(self.win.tray)
        self.win.drop_tray()
        self.core.cfg["ui"]["tray"] = False
        other = MainWindow(self.core, self.bridge, self.theme)
        try:
            self.assertIsNone(other.tray)
        finally:
            other.quitting = True
            other.close()

    def test_submenus_outlive_the_code_that_made_them(self):
        """A submenu made by addMenu(title) was Python's and went with its local name, so
        ≡ → Debugging (and People, a list's "whose replies") opened empty or not at all."""
        import gc

        import shiboken6
        from PySide6.QtWidgets import QMenu
        top = self.win._app_menu()
        gc.collect()
        subs = [a.menu() for a in top.actions() if a.menu() is not None]
        self.assertIn(i18n._("debug_menu"), [a.text() for a in top.actions()])
        for sub in subs:
            self.assertTrue(shiboken6.isValid(sub))
            self.assertTrue(sub.actions(), sub.title())
        x = adapter.user_list({"id": "L1", "title": "Друзья", "replies_policy": "list"})
        m = QMenu(self.win)
        self.win._replies_menu(m, x)  # as _lane_menu calls it: the result dropped
        gc.collect()
        self.assertEqual(len(m.actions()[-1].menu().actions()), 3)
        top.deleteLater()
        m.deleteLater()

    def test_back_up_my_lists_is_in_the_menu(self):
        """≡ → "Back up my lists…" (core/backup.py): the item is there, with its tip."""
        top = self.win._app_menu()
        item = next(a for a in top.actions() if a.text() == i18n._("backup_menu") + " …")
        self.assertEqual(item.toolTip(), i18n._("backup_menu_tip"))
        top.deleteLater()

    def test_report_a_bug_on_github(self):
        """≡ → "Report a bug on GitHub…": the draft to read, scrubbed of the server;
        "Open GitHub" opens the new-issue page and nothing else leaves."""
        from fedtail.frontends.qt.issue import IssueDialog
        dbg = next(a.menu() for a in self.win._app_menu().actions()
                   if a.text() == i18n._("debug_menu"))  # with the rest of debugging
        self.assertIn(i18n._("issue_menu"), [a.text() for a in dbg.actions()])
        self.assertEqual(dbg.actions()[0].text(), i18n._("debug_report"))
        dlg = IssueDialog(self.win)
        self.assertIn(i18n._("issue_system"), dlg.text.toPlainText())
        dlg.text.setPlainText("сломалось на https://example.test/@mira/1")
        from unittest import mock

        from PySide6.QtWidgets import QApplication
        opened = []
        with mock.patch("fedtail.frontends.qt.opener.open_link",
                        lambda u: opened.append(u) or True):
            dlg.go()
        self.assertTrue(opened[0].startswith("https://github.com/"))
        self.assertNotIn("example.test", opened[0])
        self.assertIn("сломалось", QApplication.clipboard().text())  # the whole text
        dlg = IssueDialog(self.win)  # no browser came: said, the address copied
        with mock.patch("fedtail.frontends.qt.opener.open_link", lambda u: False):
            dlg.go()
        self.assertEqual(dlg.note.text(), i18n._("issue_not_opened"))
        self.assertTrue(QApplication.clipboard().text().startswith("https://github.com/"))

    def test_a_setting_changes_only_after_a_double_click_and_save(self):
        """ui.settings_edit = "double_click" (a tester, 01.12): an option's control is
        locked till its card is double-clicked; what it's set to is written by its Save,
        Cancel takes it back; "direct" — as before, at once."""
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication

        from fedtail.frontends.common import settings
        from fedtail.frontends.qt.settings import SettingsDialog
        f = self.core.paths.config_file
        f.write_text(config.example_text("en"), "utf-8")
        before = f.read_text("utf-8")
        dlg = SettingsDialog(self.win)
        dlg.show()
        dlg.set_level("advanced")
        dlg.choose("lane_sets")
        self.pump(0.2)
        o = settings.option(dlg.chapters, "lanes.unsorted")
        box = dlg.controls[o.name]
        self.assertFalse(box.isEnabled())  # locked
        card = box.parentWidget()
        QApplication.sendEvent(card, QMouseEvent(
            QEvent.Type.MouseButtonDblClick, QPointF(5, 5), QPointF(5, 5),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier))
        self.assertTrue(box.isEnabled())
        ok, no = dlg.cards[o.name][1]
        self.assertTrue(ok.isVisibleTo(dlg) and no.isVisibleTo(dlg))
        box.setChecked(not o.value)
        self.pump(0.1)
        self.assertEqual(f.read_text("utf-8"), before)  # held, not written
        no.click()  # Cancel: as it was
        self.pump(0.1)
        self.assertEqual(f.read_text("utf-8"), before)
        box = dlg.controls[o.name]
        self.assertFalse(box.isEnabled())
        self.assertEqual(box.isChecked(), bool(o.value))
        dlg._unlock(o)
        box.setChecked(not o.value)
        box.setChecked(bool(o.value))  # …and back: Save writes nothing
        self.assertEqual(dlg.pending, {})
        box.setChecked(not o.value)
        dlg.cards[o.name][1][0].click()  # Save
        self.pump(until=lambda: f.read_text("utf-8") != before)
        self.assertFalse(dlg.controls[o.name].isEnabled())  # locked again
        dlg.close()
        self.win.cfg["ui"]["settings_edit"] = "direct"
        self.addCleanup(self.win.cfg["ui"].update, {"settings_edit": "double_click"})
        dlg = SettingsDialog(self.win)
        dlg.set_level("advanced")
        dlg.choose("lane_sets")
        self.assertTrue(dlg.controls[o.name].isEnabled())  # at once, as before
        dlg.close()

    def test_a_reply_opens_with_the_cursor_after_the_author(self):
        """13.12, the author: in a reply the cursor stood after every nick — the editor
        put it at the end once shown, past the copy (post.reply_mentions = "cc"). It
        stands after the author, the others below it."""
        from unittest import mock

        from fedtail.frontends.qt.compose import Compose
        with mock.patch("fedtail.frontends.common.compose.reply_prefix",
                        lambda _v, _p: ("@bob@social.example ", "\n\n@georgia_news")):
            dlg = Compose(self.win, reply_to="011")
        dlg.show()
        self.pump(0.2)
        self.assertEqual(dlg.text.toPlainText(), "@bob@social.example \n\n@georgia_news")
        self.assertEqual(dlg.text.textCursor().position(), len("@bob@social.example "))
        dlg.text.insertPlainText("ответ")
        self.assertTrue(dlg.text.toPlainText().startswith("@bob@social.example ответ"))
        dlg.close()

    def test_the_settings_offer_the_looks(self):
        """"Look: Full · Minimal" over the settings: a click writes the look's keys into
        config.toml (read at the start: Restart shows); a card built from those keys then
        has no buttons; one key changed after makes it "custom"."""
        from PySide6.QtWidgets import QToolButton

        from fedtail.frontends.common import settings
        from fedtail.frontends.qt.card import CardSpec, PostRow
        from fedtail.frontends.qt.settings import SettingsDialog
        f = self.core.paths.config_file
        f.write_text(config.example_text("en"), "utf-8")
        dlg = SettingsDialog(self.win)
        dlg.show()
        self.pump(0.2)
        self.assertEqual(list(dlg.look_buttons), ["full", "standard", "minimal"])
        self.assertTrue(dlg.look_buttons["minimal"].toolTip())
        self.assertTrue(dlg.look_buttons["full"].isChecked())
        dlg.look_buttons["minimal"].click()
        self.assertEqual(settings.look_now(dlg.view), "minimal")
        self.assertTrue(dlg.look_buttons["minimal"].isChecked())
        self.assertFalse(dlg.look_buttons["full"].isChecked())
        self.assertTrue(dlg.restart.isVisibleTo(dlg))
        self.assertIn(i18n._("settings_after_restart"), dlg.status.text())
        cfg = config.load(f)[0]
        self.assertEqual(cfg["ui"]["post_buttons"], [])
        ui = self.win.cfg["ui"]
        was = dict(ui)
        self.addCleanup(lambda: (ui.clear(), ui.update(was)))
        ui.update(cfg["ui"])  # what the next start reads
        st = status("097", BOB, minute=1, vis="public")
        r = PostRow(CardSpec(key="097", entry=E(st)), self.win.ctx)
        self.assertEqual(r.findChildren(QToolButton), [])
        dlg.look_buttons["full"].click()
        self.assertEqual(settings.look_now(dlg.view), "full")
        dlg.close()

    def test_the_wheel_doesnt_change_a_setting_scrolled_over(self):
        """Scrolling the settings over a list changed what was under the pointer — three
        times unnoticed for a tester (01.12). The wheel turns a list or a number only
        once it was clicked into."""
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtWidgets import QApplication, QComboBox, QSpinBox

        from fedtail.frontends.qt.settings import SettingsDialog
        self.core.paths.config_file.write_text(config.example_text("en"), "utf-8")
        dlg = SettingsDialog(self.win)
        dlg.show()
        self.pump(0.2)
        before = self.core.paths.config_file.read_text("utf-8")

        def wheel(w):
            e = QWheelEvent(QPointF(5, 5), QPointF(w.mapToGlobal(QPoint(5, 5))), QPoint(),
                            QPoint(0, -120), Qt.MouseButton.NoButton,
                            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase,
                            False)
            QApplication.sendEvent(w, e)
        dlg.choose("appearance")  # (the first page, Presets, has no number)
        self.pump(0.1)
        for kind in (QComboBox, QSpinBox):
            w = next(c for c in dlg.controls.values() if isinstance(c, kind))
            was = w.currentIndex() if kind is QComboBox else w.value()
            self.assertEqual(w.focusPolicy(), Qt.FocusPolicy.StrongFocus)
            wheel(w)
            self.pump(0.05)
            self.assertEqual(w.currentIndex() if kind is QComboBox else w.value(), was)
        self.assertEqual(self.core.paths.config_file.read_text("utf-8"), before)
        dlg.close()

    def test_the_new_options_are_written_in_by_a_button(self):
        """--update-config without a terminal (a tester, 01.12): "Add the new options
        (N)" while the file lacks some; a click writes them in, the values stay."""
        from fedtail.frontends.qt.settings import SettingsDialog
        f = self.core.paths.config_file
        text = config.example_text("en")
        f.write_text(text.replace("\nnet_quiet_minutes = 15\n", "\n", 1), "utf-8")
        dlg = SettingsDialog(self.win)
        self.assertTrue(dlg.update_btn.isVisibleTo(dlg))
        self.assertEqual(dlg.update_btn.text(), i18n._("settings_update", n=1))
        dlg.update_btn.click()
        self.assertIn("net_quiet_minutes = 15", f.read_text("utf-8"))
        self.assertFalse(dlg.update_btn.isVisibleTo(dlg))
        self.assertIn(f.name, dlg.status.text())
        dlg.close()

    def test_the_config_edited_outside_is_put_to_work_by_a_restart(self):
        """The config edited in a text editor: no way to apply it but the terminal (a
        tester, 01.12). The settings window offers Restart once it sees the file changed,
        and ≡ has "Restart — apply the config"."""
        import time

        from fedtail.frontends.qt.settings import SettingsDialog
        f = self.core.paths.config_file
        f.write_text(config.example_text("en"), "utf-8")
        menu = {a.text(): a for a in self.win._app_menu().actions()}
        self.assertIn(i18n._("restart_apply"), menu)
        dlg = SettingsDialog(self.win)
        self.assertFalse(dlg.restart.isVisibleTo(dlg))
        time.sleep(0.01)
        f.write_text(f.read_text("utf-8") + "\n# by hand\n", "utf-8")
        self.assertTrue(dlg._fresh())
        self.assertTrue(dlg.restart.isVisibleTo(dlg))
        dlg.close()

    def test_the_settings_have_two_levels(self):
        """"Main · Advanced" at the top: Main lists the Presets and the basic options only;
        Advanced has the own lane sets (with the button to the lane editor), what is on the
        screen and the rare ones; the search finds in both and marks the advanced;
        ui.settings_advanced is the level it opens at."""
        from fedtail.frontends.qt.settings import SettingsDialog
        f = self.core.paths.config_file
        f.write_text(config.example_text("en"), "utf-8")
        dlg = SettingsDialog(self.win)
        dlg.show()
        self.pump(0.2)
        self.assertEqual(list(dlg.level_buttons), ["main", "advanced"])
        self.assertTrue(dlg.level_buttons["main"].isChecked())
        self.assertEqual(dlg.level, "main")
        self.assertEqual(dlg.current, "presets")
        self.assertIn("lanes.preset", dlg.controls)  # "Lanes as in:"
        # the looks: a card of the Presets page, its title saying what it is
        self.assertEqual(list(dlg.look_buttons), ["full", "standard", "minimal"])
        self.assertTrue(dlg.look_label.text())
        dlg.choose("appearance")
        self.pump(0.1)
        self.assertEqual(dlg.look_buttons, {})  # on the Presets page only
        self.assertIn("appearance.theme", dlg.controls)
        self.assertNotIn("appearance.corners", dlg.controls)  # advanced
        dlg.level_buttons["advanced"].click()  # the same chapter, its rare options
        self.pump(0.1)
        self.assertEqual((dlg.level, dlg.current), ("advanced", "appearance"))
        self.assertIn("appearance.corners", dlg.controls)
        self.assertNotIn("appearance.theme", dlg.controls)
        dlg.choose("lane_sets")
        self.pump(0.1)
        from PySide6.QtWidgets import QPushButton
        self.assertTrue(any(b.text() == i18n._("settings_edit_lanes")
                            for b in dlg.scroll.widget().findChildren(QPushButton)))
        dlg.choose("shown")
        self.pump(0.1)
        self.assertIn("card.post_buttons", dlg.controls)
        dlg.search.setText("corners")
        dlg._searched()
        self.assertIn("appearance.corners", dlg.controls)
        dlg.search.setText("")
        dlg._searched()
        dlg.choose("presets")
        self.assertEqual(dlg.level, "main")
        dlg.choose("lane_sets")  # a chapter named from outside brings its level up
        self.assertEqual(dlg.level, "advanced")
        dlg.choose("presets")
        self.assertEqual(dlg.level, "main")
        dlg.close()
        self.win.cfg["ui"]["settings_advanced"] = True
        self.addCleanup(self.win.cfg["ui"].update, {"settings_advanced": False})
        dlg = SettingsDialog(self.win)
        self.assertEqual((dlg.level, dlg.current), ("advanced", "shown"))
        dlg.close()

    def test_settings_window_writes_one_line(self):
        """≡ → Settings: the chapters of config.toml; a tick goes into the file at once,
        that line only, and Restart turns up; the search finds over every chapter."""
        from fedtail.frontends.common import settings
        from fedtail.frontends.qt.settings import SettingsDialog
        f = self.core.paths.config_file
        f.write_text(config.example_text("ru"), "utf-8")
        self.assertIn(i18n._("settings"), [a.text() for a in self.win._app_menu().actions()])
        dlg = SettingsDialog(self.win)
        dlg.show()
        self.pump(0.1)
        self.assertEqual(dlg.list.count(), len(dlg.shown()))
        dlg.set_level("advanced")
        dlg.choose("lane_sets")
        o = settings.option(dlg.chapters, "lanes.unsorted")
        before = f.read_text("utf-8")
        dlg._unlock(o)  # a double click on its card (ui.settings_edit)
        dlg.controls[o.name].setChecked(not o.value)
        dlg._commit(o)  # its Save
        self.pump(until=lambda: f.read_text("utf-8") != before)
        after = f.read_text("utf-8")
        self.assertEqual(len(before.splitlines()), len(after.splitlines()))
        self.assertEqual(sum(a != b for a, b in zip(before.splitlines(), after.splitlines(),
                                                    strict=True)), 1)
        self.assertTrue(dlg.restart.isVisibleTo(dlg))
        self.pump(0.1)  # drawn again: the card has Default now
        self.assertTrue(settings.option(dlg.chapters, o.name).changed)
        dlg.search.setText("шрифт")
        dlg._searched()
        self.assertIn("appearance.font_size", dlg.controls)
        self.assertNotIn("lanes.unsorted", dlg.controls)
        dlg.close()

    def test_menu_keeps_only_what_is_not_on_screen(self):
        _ = i18n._
        texts = [a.text().split("\t")[0] for a in self.win._app_menu().actions()]
        for gone in ("write", "refresh", "search_title", "my_profile", "edit_profile",
                     "relogin"):
            self.assertNotIn(_(gone), texts)
        self.assertIn(_("about"), texts)
        self.assertNotIn(_("silence_title") + "…", texts)  # in the tender submenu now
        tender = next(a.menu() for a in self.win._app_menu().actions()
                      if a.text() == _("tender_menu"))
        sub = [a.text() for a in tender.actions()]
        for key in ("silence_filters", "silence_muted", "silence_blocked", "tender_domains"):
            self.assertIn(_(key) + "…", sub)
        # full width is a button next to ≡ and ❯ now, of their size
        self.assertTrue(self.win.wide_btn.isCheckable())
        self.assertEqual(self.win.wide_btn.size(), self.win.columns_btn.size())
        acc = [a.text() for a in self.win.accounts_menu().actions()]
        for here in ("my_profile", "server_info", "relogin", "logout"):
            self.assertIn(_(here) + ("…" if here == "server_info" else ""), acc)
        self.assertNotIn(_("server_info") + "…", texts)

    def test_profile_in_the_status_bar_and_sidebar_width(self):
        self.assertTrue(self.win.profile_label.text().startswith("t"))  # this profile
        bar = self.win.statusBar()
        bar.showMessage("сообщение")  # over the left of the bar: the name steps aside
        self.assertTrue(self.win.profile_label.isHidden())
        bar.clearMessage()
        self.assertFalse(self.win.profile_label.isHidden())
        self.assertEqual(self.win._sidebar_width(), self.core.cfg["ui"]["sidebar_width"])
        self.core.set_state("sidebar_width", {"cfg": self.core.cfg["ui"]["sidebar_width"],
                                              "width": 400})
        self.assertEqual(self.win._sidebar_width(), 400)  # dragged: kept
        self.core.set_state("sidebar_width", {"cfg": 999, "width": 400})
        self.assertEqual(self.win._sidebar_width(), self.core.cfg["ui"]["sidebar_width"])

    def test_log_in_anew_cancelled_keeps_the_token(self):
        from PySide6.QtWidgets import QMessageBox
        before = dict(self.win.core.auth)
        keep = QMessageBox.question
        QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.No
        try:
            self.win.relogin()
        finally:
            QMessageBox.question = keep
        self.assertEqual(self.win.core.auth, before)
        self.assertTrue(self.win.core.paths.auth_file.exists())

    def test_accounts_menu_switches_profiles(self):
        from fedtail.core import profiles
        fake = [{"name": "default", "acct": "mira", "display_name": "", "logged_in": True,
                 "server": "https://example.test"},
                {"name": "t", "acct": "me", "display_name": "", "logged_in": True,
                 "server": "https://example.test"},
                {"name": "work", "acct": "", "display_name": "", "logged_in": False,
                 "server": ""}]
        launched, quit_ = [], []
        keep = profiles.listing, profiles.launch, self.win.quit
        profiles.listing, profiles.launch = lambda: fake, launched.append
        self.win.quit = lambda: quit_.append(1)
        try:
            m = self.win.accounts_menu()
            acts = [a for a in m.actions() if a.text()]
            self.assertEqual(acts[0].text(), "@mira@example.test")
            current = acts[1]  # this window's profile is "t"
            self.assertTrue(current.isChecked() and not current.isEnabled())
            self.assertIn("work", acts[2].text())
            acts[2].trigger()
            self.pump(until=lambda: quit_)  # closes 300 ms after (a slow CI: not in 0.5 s)
            self.assertEqual((launched, quit_), (["work"], [1]))
        finally:
            profiles.listing, profiles.launch, self.win.quit = keep

    def test_short_id_goes_to_the_command_line(self):
        bar = self.win.cmdline
        self.assertTrue(bar.hint.isHidden())  # nothing typed: the line takes the width
        self.win.on_link("fedtail:alias/isf")
        self.assertEqual(bar.edit.text(), "#isf ")
        bar.edit.setText("#abc/2 привет")
        self.win.on_link("fedtail:alias/k9")
        self.assertEqual(bar.edit.text(), "#k9 привет")  # the number replaced, text kept
        bar.edit.setText("просто текст")
        self.win.on_link("fedtail:alias/k9")
        self.assertEqual(bar.edit.text(), "#k9 просто текст")
        self.assertEqual(bar.edit.cursorPosition(), len(bar.edit.text()))

    def test_a_drafts_poll_can_be_taken_off_where_there_is_none(self):
        """A draft with a poll and a server that has none (Friendica): the button to undo
        it is there — hidden, the post could only be refused, over and over."""
        from unittest import mock

        from fedtail.frontends.qt.compose import Compose
        self.core.save_draft("new", {"text": "x", "poll": {
            "options": ["a", "b"], "expires_in": 3600, "multiple": False}})
        with mock.patch("fedtail.frontends.common.compose.poll_offered", return_value=False):
            dlg = Compose(self.win)
            self.assertFalse(dlg.poll_btn.isHidden())
            self.assertTrue(dlg.poll_btn.isChecked())
            dlg.poll_btn.setChecked(False)
            self.assertFalse(dlg.poll_data())
            self.core.delete_draft("new")
            self.assertTrue(Compose(self.win).poll_btn.isHidden())

    def test_poll_vote_on_the_card(self):
        from PySide6.QtWidgets import QProgressBar, QPushButton, QRadioButton
        st = self.world.add(status("030", BOB, minute=30, text="чай или кофе?"), home=True)
        st["poll"] = {"id": "P1", "expired": False, "multiple": False, "voted": False,
                      "own_votes": [], "votes_count": 3, "voters_count": 3,
                      "expires_at": "2099-01-01T00:00:00Z",
                      "options": [{"title": "чай", "votes_count": 2},
                                  {"title": "кофе", "votes_count": 1}]}
        self.win.start()
        self.pump(until=lambda: self.core.me is not None and "home" in self.win.lane_widgets)
        self.core.poll_once()
        lane = self.win.lane_widgets["home"]
        self.pump(until=lambda: "030" in lane.view.rows)
        row = lane.view.rows["030"]
        radios = row.findChildren(QRadioButton)
        self.assertEqual([r.text() for r in radios], ["чай", "кофе"])
        self.assertEqual(row.findChildren(QProgressBar), [])  # no results before voting
        vote = next(b for b in row.findChildren(QPushButton) if b.text() == "Голосовать")
        self.assertFalse(vote.isEnabled())
        radios[1].setChecked(True)
        self.assertTrue(vote.isEnabled())
        vote.click()
        self.pump(until=lambda: lane.view.rows["030"].findChildren(QProgressBar))
        bars = lane.view.rows["030"].findChildren(QProgressBar)
        self.assertEqual([b.value() for b in bars], [50, 50])
        self.assertEqual([b.property("mine") for b in bars], ["false", "true"])
        self.assertEqual(self.world.statuses["030"]["poll"]["own_votes"], [1])

    def test_sidebar_sections_fold(self):
        self.win.start()
        self.pump(until=lambda: self.core.me is not None and "home" in self.win.lane_widgets)
        self.core.poll_once()
        self.pump(until=lambda: self.win.lane_items["replies"].count == 1)
        rows = {self.win.lanes.item(i).data(0x0100): self.win.lanes.item(i)
                for i in range(self.win.lanes.count())}
        head = self.win.group_heads["personal"]
        self.win.fold_group("personal")
        self.assertTrue(rows["replies"].isHidden())
        self.assertFalse(rows["home"].isHidden())
        self.assertEqual((head.arrow.text(), head.badge.text()), ("▸", "1"))
        self.assertFalse(head.badge.isHidden())
        # the count fits in its row: the row's height was taken while it was hidden
        hrow = next(self.win.lanes.item(i) for i in range(self.win.lanes.count())
                    if self.win.lanes.itemWidget(self.win.lanes.item(i)) is head)
        m = head.layout_.contentsMargins()
        self.assertGreaterEqual(hrow.sizeHint().height(),
                                head.badge.sizeHint().height() + m.top() + m.bottom())
        # a row taken too short anyway (a desktop's style or DPI, #4 and #5: the plate
        # cut at the bottom) grows itself to what the plate needs once it is there
        from PySide6.QtCore import QSize
        hrow.setSizeHint(QSize(hrow.sizeHint().width(), 12))
        self.pump(until=lambda: head.badge.geometry().bottom() < head.height())
        self.assertGreaterEqual(head.height(), head.needed_height())
        self.assertTrue(head.rect().contains(head.badge.geometry()))
        # kept across a rebuild (lists change) and a restart
        self.win._rebuild_sidebar()
        row = next(self.win.lanes.item(i) for i in range(self.win.lanes.count())
                   if self.win.lanes.item(i).data(0x0100) == "replies")
        self.assertTrue(row.isHidden())
        self.assertEqual(self.core.get_state("folded_groups"), ["personal"])
        self.win.fold_group("personal")
        self.assertFalse(row.isHidden())
        self.assertTrue(self.win.group_heads["personal"].badge.isHidden())

    def test_count_on_the_icon(self):
        from PySide6.QtGui import QIcon

        from fedtail.frontends.qt import badge
        self.assertEqual([badge.text(n) for n in (0, 7, 100)], ["", "7", "99+"])
        base = QIcon(self.win.windowIcon())
        self.assertIs(badge.icon_with_count(base, 0), base)
        drawn = badge.icon_with_count(base, 5).pixmap(64, 64).toImage()
        plain = base.pixmap(64, 64).toImage()
        self.assertNotEqual(drawn, plain)  # the badge is painted in
        self.win.start()
        self.pump(until=lambda: self.core.me is not None and "home" in self.win.lane_widgets)
        self.core.poll_once()
        # the comment on my post counts (comments is in ui.icon_count), Home doesn't
        self.pump(until=lambda: getattr(self.win, "_tray_count", 0) == 1)
        sent = []
        self.win.launcher = type("L", (), {"set": lambda _s, n: sent.append(n)})()
        self.win.update_badges()
        self.assertEqual(sent, [1])

    def test_a_suggestion_put_in_by_the_keyboard(self):
        """The list of @names and #tags: ↓ chooses, Enter (or Tab) puts it in — it took
        a click before; Esc closes it, the text as typed."""
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtWidgets import QApplication

        from fedtail.frontends.qt.compose import Compose
        dlg = Compose(self.win)
        dlg.show()
        self.core.store.people_counts()

        def key(k):
            QApplication.sendEvent(dlg.text, QKeyEvent(QKeyEvent.Type.KeyPress, k,
                                                       Qt.KeyboardModifier.NoModifier))

        def typed(text):
            dlg.text.setPlainText(text)
            cur = dlg.text.textCursor()
            cur.movePosition(cur.MoveOperation.End)
            dlg.text.setTextCursor(cur)
            dlg._suggest_tags()
        typed("и @bo")
        # (the popup comes with the next turn of the loop on some platforms — Windows)
        end = time.time() + 2
        while not dlg.tag_completer.popup().isVisible() and time.time() < end:
            self.app.processEvents()
            time.sleep(0.01)
        if not dlg.tag_completer.popup().isVisible():
            dlg.close()
            self.skipTest("the platform shows no popup over an inactive window here")
        key(Qt.Key.Key_Return)
        self.assertTrue(dlg.text.toPlainText().startswith("и @bob@social.example"),
                        dlg.text.toPlainText())
        self.assertFalse(dlg.tag_completer.popup().isVisible())
        typed("и @bo")
        key(Qt.Key.Key_Tab)
        self.assertTrue(dlg.text.toPlainText().startswith("и @bob@social.example"))
        typed("и @bo")
        key(Qt.Key.Key_Escape)
        self.assertFalse(dlg.tag_completer.popup().isVisible())
        self.assertEqual(dlg.text.toPlainText(), "и @bo")
        dlg.close()

    def test_open_every_cw_in_a_thread(self):
        """A thread with warnings: its header opens (and closes) every one at once."""
        from fedtail.frontends.qt.feed import ThreadWidget
        a = status("060", BOB, minute=40, text="корень")
        a["spoiler_text"] = "осторожно"
        b = status("061", NEWS, "060", "B", minute=41, text="ответ")
        b["spoiler_text"] = "тоже"
        self.world.add(a, home=True)
        self.world.add(b, home=True)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None and "home" in self.win.lane_widgets)
        self.core.poll_once()
        self.win.on_link("fedtail:thread/060")
        tab = self.win.tabs.currentWidget()
        self.assertIsInstance(tab, ThreadWidget)
        self.pump(until=lambda: tab.loaded and len(tab.view.rows) == 2)
        self.assertTrue(tab.cw_btn.isVisibleTo(tab))
        rows = list(tab.view.rows.values())
        tab.cw_btn.click()
        self.assertTrue(all(r.cw_open for r in rows))
        self.assertEqual(tab.cw_btn.text(), "Закрыть все CW")
        tab.cw_btn.click()
        self.assertFalse(any(r.cw_open for r in rows))

    def test_open_thread_grows_and_says_why_replies_come(self):
        from PySide6.QtCore import Qt

        from fedtail.frontends.qt.feed import ThreadWidget

        self.world.following.add("B")
        self.win.start()
        self.pump(until=lambda: self.core.me is not None and "home" in self.win.lane_widgets)
        self.core.poll_once()
        self.win.on_link("fedtail:thread/011")
        tab = self.win.tabs.currentWidget()
        self.assertIsInstance(tab, ThreadWidget)
        self.pump(until=lambda: tab.loaded and len(tab.view.rows) == 1)
        # not subscribed, but Bob is followed: the header says why his replies come
        self.pump(until=lambda: "@bob" in tab.header.info.text())
        # a long title and note give way ("…", whole text in the tooltip): no wider window
        before = self.win.minimumSizeHint().width(), self.win.width()
        tab.header.info.setText("очень длинное пояснение " * 20)
        tab.header.title.setText("очень длинный заголовок " * 20)
        self.pump(0.1)
        self.assertEqual((self.win.minimumSizeHint().width(), self.win.width()), before)
        self.assertIn("пояснение", tab.header.info.toolTip())

        # a reply arrives by the poll: the open thread takes it in by itself
        self.world.add(status("015", NEWS, "011", "B", minute=15), home=True)
        self.core.poll_once()
        self.pump(until=lambda: "015" in tab.view.rows)

        # one that only F5 can find (not in any lane): F5 reloads the thread on screen
        self.world.statuses["016"] = status("016", NEWS, "015", "N", minute=16)
        try:
            from PySide6.QtTest import QTest
        except ImportError:  # Debian has no QtTest
            self.win.refresh()
        else:
            self.win.activateWindow()
            self.pump(0.3)
            print("F5 test: active window is ours:", self.app.activeWindow() is self.win,
                  file=__import__("sys").stderr)
            QTest.keyClick(self.win.tabs.currentWidget(), Qt.Key.Key_F5)
        self.pump(until=lambda: "016" in tab.view.rows)

        # subscribed: the explanation goes away
        self.win.bridge.call(self.win.ctx.view.subscribe(tab.root))
        self.pump(until=lambda: "@bob" not in tab.header.info.text())

    def test_lane_opens_where_reading_stopped(self):
        """All read → stand at the newest; some unread → at the first unread.
        Long posts make Qt lay out in several passes: the position must survive that."""
        long_text = "длинный пост " * 120
        for i in range(60):
            self.world.local.append(status(f"5{i:02d}", BOB, minute=i % 60, text=long_text))
            self.world.add(status(f"6{i:02d}", NEWS, minute=i % 60, text=long_text), home=True)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        local = [st["id"] for _, st in self.core.lane_entries("local")]
        self.core.mark_read(local)
        bots = [st["id"] for _, st in self.core.lane_entries("bots")]
        self.core.mark_read(bots[:-20])  # 20 newest stay unread

        self.win.select_lane("local")
        self.core.poll_once()  # Local is browsed: fetched while it is open
        view = self.win.lane_widgets["local"].view
        self.pump(2.5)
        sb = view.verticalScrollBar()
        self.assertGreater(sb.maximum(), 0)
        self.assertEqual(sb.value(), sb.maximum())

        self.win.select_lane("bots")
        view = self.win.lane_widgets["bots"].view
        self.pump(1.0)  # well before reading kicks in
        first_unread = view.rows[view.unread_keys()[0]]
        top = view._top(first_unread) - view.verticalScrollBar().value()
        self.assertTrue(-20 < top < 90, top)  # just under the "new below" divider
        lane = self.win.lane_widgets["bots"]
        self.assertTrue("__sep__" in view.rows, f"separator={lane.separator} "
                      f"positioned={lane.positioned} unread={len(view.unread_keys())} "
                      f"rows={len(view.rows)} active={self.win.isActiveWindow()}")

    def test_big_lane_builds_cards_around_the_reading_place(self):
        """A lane of hundreds: only the cards near the screen exist (docs/en/dev/
        memory.md, step 5); scrolling up builds those coming near without moving the
        post on top; going to a post far away builds it there; "all read" covers the
        cards never built too."""
        for i in range(60):
            self.world.add(status(f"8{i:03d}", NEWS, minute=i % 60,
                                  text="длинный пост " * (60 + i % 30) + str(i)), home=True)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        bots = [st["id"] for _, st in self.core.lane_entries("bots")]
        self.assertGreaterEqual(len(bots), 40)
        self.core.mark_read(bots[:-5])  # the newest 5 unread
        self.win.select_lane("bots")
        lane = self.win.lane_widgets["bots"]
        view = lane.view
        self.pump(1.5)
        self.assertLess(len(view.rows), len(view.model) // 2)  # far from all built
        first = view.unread_keys()[0]
        self.assertIn(first, view.rows)  # the reading place is
        self.assertEqual(len(view.unread_keys()), 5)
        sb = view.verticalScrollBar()
        vh = view.viewport().height()
        for k, row in view.rows.items():  # every card built stands near the screen
            self.assertLess(abs(view._top(row) - sb.value()), (1 + 2 * view.AHEAD) * vh + 50, k)

        # up a screen: the cards above are built, and the post on top stays put
        view._touched()
        sb.setValue(max(0, sb.value() - vh))
        self.pump(0.5)
        top_key, y = view._anchor()
        self.assertIn(top_key, view.rows)
        sb.setValue(max(0, sb.value() - vh // 2))
        view._touched()
        self.pump(0.5)
        top_key, y = view._anchor()
        self.pump(0.5)  # their heights measured, the places moved: the top one held
        self.assertLessEqual(abs(view._top(view.rows[top_key]) - sb.value() - y), 2)

        # 12.11: the card above the screen (its end showing) grows — built late, its
        # picture come: what the screen shows stays where it was, the growth goes up
        # (held by that card's top, the screen's posts went down and came by again)
        sb.setValue(min(sb.maximum(), sb.value() + vh // 3))
        view._touched()
        self.pump(0.5)
        key, off = view._anchor()
        self.assertGreaterEqual(off, 0)  # one beginning on the screen holds the place
        above = view.order[view.order.index(key) - 1]
        before = view._top(view.rows[key]) - sb.value()
        w, h = view._h[above]
        view.rows[above].setMinimumHeight(h + 300)  # taller now
        view._remeasure(view.rows[above])
        self.pump(0.3)
        self.assertLessEqual(abs(view._top(view.rows[key]) - sb.value() - before), 2)

        # far away: its card is built there
        oldest = view.model[0].key
        view.scroll_to(oldest, "top")
        self.assertIn(oldest, view.rows)

        # "all read" is about the whole lane, built or not
        lane.mark_all_read()
        self.pump(0.2)
        self.assertEqual(self.core.unread_ids(self.core.lane_entries("bots")), set())

    def test_a_focused_card_let_go_doesnt_move_the_screen(self):
        """12.11: a post's text clicked (the focus in it), then the lane scrolled: that
        card let go, Qt handed the focus to the next card and the scroll area scrolled
        to it — the screen jumped a card or two ahead, again and again (no move of the
        lane's own in the log). The focus goes to the lane first."""
        from PySide6.QtWidgets import QApplication, QLabel
        for i in range(80):
            self.world.add(status(f"6{i:03d}", NEWS, minute=i % 60,
                                  text="текст поста " * 60 + str(i)), home=True)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("bots")
        view = self.win.lane_widgets["bots"].view
        self.pump(0.5)
        self.win.activateWindow()
        sb = view.verticalScrollBar()
        sb.setValue(sb.maximum() // 2)
        self.pump(0.3)
        key = next(k for k, r in view.rows.items()
                   if 0 <= view._top(r) - sb.value() < view.viewport().height())
        label = next(w for w in view.rows[key].findChildren(QLabel) if w.text())
        label.setFocus()
        self.pump(0.1)
        focused = QApplication.focusWidget()
        for _ in range(40):  # up, step by step, till that card is let go far below
            view._touched()
            was = sb.value()
            sb.setValue(was - 120)
            self.pump(0.01)
            self.assertLess(abs((was - sb.value()) - 120), view.viewport().height() / 3,
                            f"focus {type(QApplication.focusWidget()).__name__}, "
                            f"was on {type(focused).__name__}")
        self.assertNotIn(key, view.rows)  # it went

    def test_a_card_let_go_twice_is_no_error(self):
        """12.11: hiding a card moved the scroll, the _realize from it let the same cards
        go first, and the outer one's _let_go found none — KeyError, the lane stuck."""
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("home")
        view = self.win.lane_widgets["home"].view
        self.pump(0.5)
        key = next(iter(view.rows))
        view._let_go(key)
        view._let_go(key)  # gone already: nothing to do
        self.assertNotIn(key, view.rows)

    def test_scrolling_up_from_the_end_moves_by_the_step(self):
        """12.11 (two videos at 100 fps): a lane jumped to its end and scrolled up — the
        posts on screen jumped a card's height now and then, the same ones came by twice
        and three times. A wheel step never moves what the screen shows by more than a
        third of it besides the step (a card's height off: a few pixels, now and then)."""
        import random
        rnd = random.Random(7)
        self.core.cfg["feed"]["order"] = "oldest_first"
        for i in range(300):
            st = status(f"7{i:03d}", NEWS, minute=i % 60,
                        text="строка " * rnd.choice((5, 40, 120, 300)) + str(i))
            if i % 3:  # a lane of pictures, of their own shapes (the video's)
                w, h = rnd.choice(((400, 600), (600, 400), (500, 500), (300, 700)))
                st["media_attachments"] = [{
                    "id": f"m{i}", "type": "image", "url": f"https://example.test/{i}.png",
                    "preview_url": f"https://example.test/{i}_s.png",
                    "meta": {"small": {"width": w, "height": h},
                             "original": {"width": w, "height": h}}}]
            self.world.add(st, home=True)
        # pictures come a moment after they're asked for, as from the disk or the net
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QColor, QPixmap

        def get(url, cb, *a, **k):
            def come():
                pm = QPixmap(600, 400)
                pm.fill(QColor("gray"))
                try:
                    cb(pm)
                except RuntimeError:
                    pass
            QTimer.singleShot(rnd.choice((5, 30, 120)), come)
        self.win.images.get = get
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.core.mark_read([st["id"] for _, st in self.core.lane_entries("bots")])
        self.win.select_lane("bots")
        view = self.win.lane_widgets["bots"].view
        self.pump(1.0)
        sb = view.verticalScrollBar()
        from PySide6.QtCore import QPoint, QPointF
        from PySide6.QtGui import QWheelEvent
        vh = view.viewport().height()
        worst = []

        def wheel_up():  # the mouse's wheel, one notch, as Qt delivers it
            pos = QPointF(view.viewport().width() / 2, vh / 2)
            ev = QWheelEvent(pos, view.viewport().mapToGlobal(pos), QPoint(0, 0),
                             QPoint(0, 120), Qt.MouseButton.NoButton,
                             Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase,
                             False)
            QApplication.sendEvent(view.viewport(), ev)

        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        for start in ("end", "middle"):  # jumped to the end; the scroll bar dragged far
            if start == "end":
                view.scroll_to_end(True)
            else:
                sb.setValue(sb.maximum() // 2)
            self.pump(0.5)
            for _step in range(200):
                if sb.value() <= 0:
                    break
                shown = lambda: {k: r.mapTo(view.viewport(), QPoint(0, 0)).y()  # noqa: E731
                                 for k, r in view.rows.items() if r.isVisible()}
                before = {k: y for k, y in shown().items() if 0 <= y < vh}
                was = sb.value()
                wheel_up()
                self.pump(0.01)
                step = was - sb.value()
                after = shown()  # where the cards are drawn, not where they should be
                moved = [after[k] - y for k, y in before.items() if k in after]
                if moved and abs(moved[0] - 75) > vh / 3:  # a jump the eye sees
                    worst.append((start, _step, moved[0], step))
        self.assertEqual(worst, [])

    def test_middle_button_closes_a_tab(self):
        """26.11 (Windows): the middle button on a tab closed nothing — only the
        messenger layout's chips knew it. A press and release on the thread's tab closes
        it; on the lanes' own tab — nothing."""
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication

        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.pump(0.5)
        self.win.show()
        self.win.open_thread("013")
        self.pump(0.4)
        bar = self.win.tabs.tabBar()
        n = self.win.tabs.count()
        self.assertGreater(n, 1)

        def middle(i):
            at = QPointF(bar.tabRect(i).center())
            for kind in (QMouseEvent.Type.MouseButtonPress, QMouseEvent.Type.MouseButtonRelease):
                QApplication.sendEvent(bar, QMouseEvent(
                    kind, at, bar.mapToGlobal(at), Qt.MouseButton.MiddleButton,
                    Qt.MouseButton.MiddleButton if kind == QMouseEvent.Type.MouseButtonPress
                    else Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
            self.pump(0.1)
        middle(n - 1)
        self.assertEqual(self.win.tabs.count(), n - 1)
        middle(0)  # the lanes stay
        self.assertEqual(self.win.tabs.count(), n - 1)

    def test_tabs_opened_and_closed_leave_no_widgets(self):
        """A day of opening threads and profiles and closing them: the widgets go with
        the tab (a leak here is a few hundred widgets per tab, pictures and all)."""
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QApplication

        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.pump(0.5)

        def settle():
            for _ in range(5):
                QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                self.pump(0.05)

        def round_trip():
            for open_it in (lambda: self.win.open_thread("013"),
                            lambda: self.win.open_account(BOB["id"])):
                open_it()
                self.pump(0.4)
                self.win.close_tab(self.win.tabs.currentIndex())
            settle()

        round_trip()  # the first time builds what stays (caches, styles)
        base = len(QApplication.allWidgets())
        for _ in range(6):
            round_trip()
        grown = len(QApplication.allWidgets()) - base
        self.assertLess(grown, 40, f"{grown} widgets left behind by 12 closed tabs")
        self.assertEqual(self.win.tabs.count(), 1)

    def test_widget_counts_come_from_the_gui_thread(self):
        """The stats thread reads the window's numbers from a snapshot the GUI thread
        took: Qt widgets must never be walked from another thread."""
        from fedtail import diag
        provider = diag._state["providers"].get("qt")
        if provider is None:
            self.skipTest("diagnostics not installed in this window")
        got = {}
        t = __import__("threading").Thread(target=lambda: got.update(provider()))
        t.start()
        t.join(5)
        self.assertIn("widgets", got)

    def test_short_rows_dont_build_and_let_go_for_ever(self):
        """Rows of a line each (an Activity of follows and likes): once the screen stands
        still, no card is built or let go any more — building near an edge and letting
        far ones go once undid each other every few hundred ms, and the window froze for
        good (28.10)."""
        for i in range(120):
            self.world.add(status(f"8{i:03d}", NEWS, minute=i % 60, text=f"p{i}"), home=True)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("bots")
        view = self.win.lane_widgets["bots"].view
        self.pump(1.0)
        sb = view.verticalScrollBar()
        sb.setValue(sb.maximum() // 2)
        view._touched()
        self.pump(1.5)  # built near the screen, laid out, settled
        calls = []
        real_go = view._let_go
        view._let_go = lambda k: (calls.append(k), real_go(k))[1]
        built = dict(view.rows)
        self.pump(2.0)
        del view._let_go
        self.assertEqual(calls, [], "cards keep coming and going while nobody moves")
        self.assertEqual(set(view.rows), set(built))

    def test_no_player_says_why_once(self):
        """A Qt without QtMultimedia (Windows with PySide6-Essentials alone): videos go to
        the browser, and the window says once what would bring the player."""
        from unittest import mock

        from fedtail.frontends.qt import player
        from fedtail.model import Media, Ref
        opened, said = [], []
        m = Media(Ref("m", "", "v"), kind="video", url="https://x/v.mp4")
        with mock.patch.object(player, "available", lambda: False), \
                mock.patch.object(self.win, "open_url", opened.append), \
                mock.patch.object(self.win.statusBar(), "showMessage",
                                  lambda text, _ms=0: said.append(text)):
            self.win.play_video(m)
            self.win.play_video(m)
        self.assertEqual(opened, ["https://x/v.mp4"] * 2)
        self.assertEqual(len(said), 1)
        self.assertIn("QtMultimedia", said[0])

    def test_cards_far_behind_are_let_go(self):
        """Reading a long lane from the oldest to the newest: the cards gone far behind
        go, so a few hundred read posts don't stay built; reading on, the post on top
        stays put."""
        for i in range(80):
            self.world.add(status(f"7{i:03d}", NEWS, minute=i % 60,
                                  text="пост " * (40 + i % 20) + str(i)), home=True)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("bots")
        view = self.win.lane_widgets["bots"].view
        self.pump(1.0)
        view.scroll_to(view.model[0].key, "top")
        self.pump(0.3)
        sb = view.verticalScrollBar()
        most = 0
        for _ in range(80):  # down, a screen at a time, as a reader would
            view._touched()
            sb.setValue(sb.value() + view.viewport().height())
            self.pump(0.05)
            most = max(most, len(view.rows))
            if sb.value() >= sb.maximum():
                break
        self.pump(0.3)
        self.assertIn(view.model[-1].key, view.rows)  # read to the end
        self.assertLess(most, 40)  # never all 80 built: three screens of them at most
        self.assertNotIn(view.model[0].key, view.rows)  # the first ones went
        top, y = view._anchor()
        self.pump(0.5)
        self.assertLessEqual(abs(view._top(view.rows[top]) - sb.value() - y), 2)

    def test_media_filter_off_doesnt_build_everything(self):
        """A big lane filtered to the few posts with pictures, then the filter off: the
        hundreds back are not all built at once (it froze for seconds), only around the
        post on screen."""
        pic = [{"id": "m", "type": "image", "url": "https://x/p.png",
                "preview_url": "https://x/p.png", "meta": {}}]
        for i in range(80):
            st = status(f"6{i:03d}", NEWS, minute=i % 60, text=f"пост {i}")
            if i in (41, 77):  # the first and the last have pictures: the old window
                st["media_attachments"] = pic  # then spans the whole lane
            self.world.add(st, home=True)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("bots")
        lane = self.win.lane_widgets["bots"]
        self.pump(1.0)
        for kind in ("text", "gifv", "video", "audio"):
            lane.media_filter.actions[kind].setChecked(False)  # pictures only
        self.pump(0.3)
        self.assertLessEqual(len(lane.view.model), 2)
        lane.media_filter.reset()
        self.pump(0.3)
        self.assertGreaterEqual(len(lane.view.model), 40)  # a page of the lane is back
        self.assertLess(len(lane.view.rows), len(lane.view.model))  # but not all built

    def test_posts_scrolled_past_count_as_read(self):
        """read.mark_read = on_scroll: a post that was on screen and that the reader went
        on past is read, even if it was never all on screen while the feed stood still —
        and in a window without focus too, as long as the reader scrolls it by hand."""
        for i in range(40):
            self.world.add(status(f"7{i:02d}", NEWS, minute=i % 60,
                                  text="пост " * 40 + str(i)), home=True)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("bots")
        view = self.win.lane_widgets["bots"].view
        self.pump(until=lambda: len(view.unread_keys()) > 10)
        self.pump(2.0)  # the opening position settles
        view._drop_target()
        seen = []
        view.seen.connect(seen.extend)
        sb = view.verticalScrollBar()
        keys = [k for k in view.unread_keys()  # built (near the screen), shorter than it
                if k in view.rows and view.rows[k].height() < view.viewport().height()]
        row = view.rows[keys[len(keys) // 2]]
        top = view._top(row)
        view._touched()
        sb.setValue(top + 10)  # its head already gone above: never all on screen
        view._emit_seen()
        self.assertNotIn(row.status_id, seen)
        sb.setValue(top + row.height() + 5)  # and on past it
        view._emit_seen()
        self.assertIn(row.status_id, seen)

        # a post that never was on screen (far below: not even built) stays unread
        far_key = view.unread_keys()[-1]
        far_id = view.model[view.keys().index(far_key)].entry.id
        self.assertGreater(view._ys[far_key], sb.value() + view.viewport().height())
        self.assertNotIn(far_id, seen)

        # without focus and without the reader's hand: nothing counts
        view._touched_at = 0.0
        view._window_active = lambda: False
        seen.clear()
        sb.setValue(view._ys[far_key] - 5)  # its card built there
        far = view.rows[far_key]
        sb.setValue(view._top(far) - 5)  # (its place exact now it's measured)
        view._emit_seen()
        self.assertEqual(seen, [])
        view._touched()  # the wheel over the window: it's being read
        view._emit_seen()
        self.assertIn(far.status_id, seen)

    def test_a_quick_scroll_reads_what_it_went_over(self):
        """Scrolled down by the wheel, a screen at most a step, without stopping: every
        card the screen went over whole is read — no need to dwell on each."""
        for i in range(40):
            self.world.add(status(f"8{i:02d}", NEWS, minute=i % 60,
                                  text="пост " * 30 + str(i)), home=True)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("bots")
        view = self.win.lane_widgets["bots"].view
        self.pump(until=lambda: len(view.unread_keys()) > 10)
        self.pump(2.0)
        view._drop_target()
        seen = []
        view.seen.connect(seen.extend)
        sb = view.verticalScrollBar()
        start = sb.value()
        unread = set(view.unread_keys())  # those on screen already may be read by now
        step = view.viewport().height() // 2
        for _i in range(4):  # four wheel turns, no tick in between
            view._touched()
            sb.setValue(sb.value() + step)
        view._emit_seen()
        went_over = [view.rows[k].status_id for k in view.order
                     if k in unread and start <= view._top(view.rows[k])
                     and view._top(view.rows[k]) + view.rows[k].height() <= sb.value()]
        self.assertTrue(went_over)
        self.assertLessEqual(set(went_over), set(seen))

    def test_hidden_lane_lets_its_cards_go(self):
        """ui.unload_hidden_minutes: a lane long out of sight drops its cards and draws
        them anew when opened; the lane in front never does."""
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("home")
        people = self.win.lane_widgets["home"]
        self.pump(until=lambda: len(people.view.rows) > 1)
        people._unload()  # in front: kept
        self.assertTrue(people.view.rows)
        self.win.select_lane("bots")
        self.pump(0.2)
        self.assertTrue(people._unload_timer.isActive())
        people._unload()
        self.assertEqual(people.view.rows, {})
        self.core.poll_once()  # updates while unloaded: still nothing drawn while hidden
        self.pump(0.2)
        self.assertEqual(people.view.rows, {})
        self.win.select_lane("home")
        self.pump(until=lambda: len(people.view.rows) > 1)
        self.assertFalse(people._unload_timer.isActive())

    def test_social_tabs_and_dialogs(self):
        """0.11: who liked (tab), quotes, trends, suggestions, about the server, the
        post menu entries, a boost shown inside a boost card; nothing falls over."""
        from PySide6.QtWidgets import QMenu

        from fedtail.frontends.qt.card import CardSpec, PostRow
        from fedtail.frontends.qt.social import (
            AccountsWidget,
            QuotesWidget,
            ServerInfoDialog,
        )
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        st = self.core.store.get_status("011")
        self.world.reactions["011"] = {"favourited_by": [NEWS], "reblogged_by": []}
        st = dict(st, favourites_count=1)
        self.core.store.put_statuses([st])
        row = PostRow(CardSpec(key="011", entry=E(st), unread=True), self.win.ctx)
        self.assertIsNone(row._menu)  # nothing built until it opens
        row.ensure_menu()
        texts = [a.text() for m in row.findChildren(QMenu) for a in m.actions()]
        from fedtail.i18n import _
        self.assertIn(_("who_favourited_by_n", n=1), texts)
        self.assertIn(_("mark_one_read"), texts)
        # call someone into the thread: a reply to 011 that is only "@" so far, with a
        # draft of its own (the ordinary reply's draft is left alone)
        self.assertIn(_("invite"), texts)
        from fedtail.frontends.qt.compose import Compose
        self.win.on_link("fedtail:invite/011")
        self.pump(0.1)
        call = next(c for c in self.win.findChildren(Compose) if c.isVisible())
        self.assertTrue(call.invite)
        self.assertEqual(call.text.toPlainText(), "@")
        self.assertEqual(call.key, "invite:011")
        self.assertEqual(call.reply_to.id, "011")
        call.reject()
        self.pump(0.1)
        self.win.ctx.cfg["post"]["invite"] = False  # off: not in the menu
        row = PostRow(CardSpec(key="011b", entry=E(st)), self.win.ctx)
        row.ensure_menu()
        self.assertNotIn(_("invite"), [a.text() for a in every_action(row._menu)])
        self.win.ctx.cfg["post"]["invite"] = True
        # @user@server of the author into the clipboard: the ⋯ menu, the profile
        from PySide6.QtGui import QGuiApplication
        handle = next(a for a in every_action(row._menu) if a.text().startswith(
            _("copy_handle_of", acct="")))
        handle.trigger()
        from fedtail.core.model import full_handle
        self.assertEqual(QGuiApplication.clipboard().text(),
                         full_handle(st["account"]["acct"], "https://example.test"))
        self.win.copy_handle("mira")
        self.assertEqual(QGuiApplication.clipboard().text(), "@mira@example.test")
        self.win.on_link("fedtail:favourited_by/011")
        tab = self.win.tabs.currentWidget()
        self.assertIsInstance(tab, AccountsWidget)
        self.pump(until=lambda: tab.count == 1)
        # and seen: the rows came into a header that was empty when first laid out —
        # its layout never activated, it stayed hidden ("shown: 6" over nothing, 04.12)
        from fedtail.frontends.qt.social import AccountRow
        self.win.show()
        self.win.tabs.setCurrentWidget(tab)
        self.pump(until=lambda: all(r.isVisible() and r.height() > 20
                                    for r in tab.findChildren(AccountRow)))
        self.win.on_link("fedtail:readone/011")
        self.assertNotIn("011", self.core.unread_ids([(None, st)]))
        # quotes of my post, trends, suggestions, the server
        mine = self.core.store.get_status("010")
        self.world.quotes["010"] = []
        self.win.open_quotes(mine)
        self.assertIsInstance(self.win.tabs.currentWidget(), QuotesWidget)
        self.world.trends = {"statuses": [], "tags": [{"name": "linux", "history": []}],
                             "links": []}
        trends = self.win.open_trends()  # the common place
        self.pump(until=lambda: trends.page is not None and any(
            "linux" in (r.title or "") + str(getattr(r.data, "name", ""))
            for r in trends.page.rows))
        trends.close()
        self.world.suggested = [NEWS]
        self.win.open_suggestions()
        sugg = self.win.tabs.currentWidget()
        self.pump(until=lambda: sugg.count == 1)
        dlg = ServerInfoDialog(self.win, self.win.ctx.view.server_info().result())
        dlg.show()
        self.assertEqual(dlg.probe_table.topLevelItemCount(), 0)  # never asked yet
        dlg.probe_btn.click()  # asked in the background: the dialog keeps working
        self.pump(until=lambda: dlg.probe_table.topLevelItemCount() > 20)
        self.assertTrue(dlg.probe_btn.isEnabled())
        from PySide6.QtGui import QGuiApplication
        dlg.copy_btn.click()  # the answers as a table, for a bug report
        got = QGuiApplication.clipboard().text()
        self.assertIn("|---|---|", got)
        self.assertGreater(got.count("\n| "), 20)
        dlg.probe_table.topLevelItem(0).setSelected(True)
        self.assertEqual(dlg.probe_text(selected=True).count("\n| "), 2)  # head + the row
        dlg.close()
        again = ServerInfoDialog(self.win, self.win.ctx.view.server_info().result())
        self.assertGreater(again.probe_table.topLevelItemCount(), 20)  # kept from last time
        again.close()
        # a boost of the post shows the like/boost made on the post
        boost = {"id": "rb9", "account": ME, "reblog": st, "created_at": st["created_at"],
                 "content": "", "media_attachments": []}
        view = self.win.lane_widgets.get("home")
        if view is not None:
            view = view.view
            view.set_specs([CardSpec(key="rb9", entry=E(boost))])
            self.win.on_event("status_updated", dict(st, reblogged=True))
            self.assertTrue(view.model[0].entry.post.mine.shared)

    def test_set_specs_cards_going_meanwhile(self):
        """A card made anew in set_specs moved the scroll bar, and _realize let cards go
        mid-loop: "dictionary changed size during iteration" (the log of 07.11)."""
        import dataclasses
        self.win.start()
        self.pump(until=lambda: self.core.me is not None and "home" in self.win.lane_widgets)
        self.core.poll_once()
        view = self.win.lane_widgets["home"].view
        self.pump(until=lambda: len(view.rows) >= 3)
        keys = list(view.rows)
        first = view.rows[keys[0]]
        real = first.update_spec

        def update_spec(spec):  # as the scroll bar's move would: others let go
            real(spec)
            for k in keys[1:]:
                if k in view.rows:
                    view._let_go(k)
        first.update_spec = update_spec
        view.set_specs([dataclasses.replace(s) for s in view.model], keep_position=True)
        self.assertIs(view.rows.get(keys[0]), first)

    def test_split_input_line_buttons(self):
        """The split layout's input line: its visibility button has its picture from the
        start (followers-only is "private"'s — it had none until another was picked),
        and the Compose window's B I S… buttons (post.format_bar) once the server takes
        Markdown, with their keys: Ctrl+K formats there, not the window's search."""
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent

        from fedtail.frontends.qt.bridge import Bridge
        from fedtail.frontends.qt.window import MainWindow
        self.win.quitting = True
        self.win.hide()
        self.core.cfg["ui"]["layout"] = "split"
        self.addCleanup(self.core.cfg["ui"].__setitem__, "layout", "single")
        self.core.cfg["account"]["markdown"] = "off"
        self.addCleanup(self.core.cfg["account"].__setitem__, "markdown", "auto")
        win = MainWindow(self.core, Bridge(self.core), self.theme)
        win.images.get = lambda url, cb, *a, **k: None
        win.tray = None
        try:
            dock = win.dock
            win.show()
            # the picture asked by its name: "private" alone has one here (a theme may
            # have none at all — Qt from apt, no icon theme)
            from unittest import mock

            from PySide6.QtGui import QIcon, QPixmap

            from fedtail.frontends.qt import icons
            pm = QPixmap(16, 16)
            pm.fill()
            with mock.patch.object(icons, "icon", lambda name, *_a, **_k:
                                   QIcon(pm) if name == "private" else QIcon()):
                dock.set_visibility("followers")
                self.assertFalse(dock.vis_btn.icon().isNull())
            self.assertTrue(dock.format_bar.isHidden())  # marks would come out bare
            self.core.cfg["account"]["markdown"] = "on"
            dock.dress()
            self.assertFalse(dock.format_bar.isHidden())
            dock.text.setPlainText("hi")
            dock.text.selectAll()
            ctrl = Qt.KeyboardModifier.ControlModifier
            over = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_K, ctrl)
            over.ignore()
            QApplication.sendEvent(dock.text, over)
            self.assertTrue(over.isAccepted())  # the text's key, not the window's
            QApplication.sendEvent(dock.text, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_B,
                                                        ctrl))
            self.assertEqual(dock.text.toPlainText(), "**hi**")
            dock.format_bar.buttons["italic"].click()
            self.assertEqual(dock.text.toPlainText(), "***hi***")
            # ⋯: the rest of the editor, from the line (24.11: the line had no emoji, no
            # poll, no "Later", no drafts, no way to the full editor at all) — its menu
            # opened as a person does, and each kind of item done
            from fedtail.frontends.qt.compose import Compose
            from fedtail.frontends.qt.emoji import EmojiPicker
            self.assertIsNotNone(dock.spell.highlighter)  # spelling, as the window's
            dock.more_btn.menu().aboutToShow.emit()
            labels = [a.text() for a in dock.more_btn.menu().actions()]
            for word in ("emoji_pick", "poll_add", "schedule", "drafts_title", "preview",
                         "dock_editor"):
                self.assertIn(i18n._(word), labels)
            by = {a.text(): a for a in dock.more_btn.menu().actions()}
            by[i18n._("emoji_pick")].trigger()
            self.assertIsInstance(dock.emoji_picker, EmojiPicker)
            dock._put_emoji("🦊")
            self.assertIn("🦊", dock.text.toPlainText())  # where the cursor was
            dock.emoji_picker.close()
            dock.text.setPlainText("to the editor")
            dock.cw_btn.setChecked(True)
            dock.cw.setText("careful")
            dock.set_visibility("public")
            dock.more_btn.menu().aboutToShow.emit()
            by = {a.text(): a for a in dock.more_btn.menu().actions()}
            by[i18n._("poll_add")].trigger()
            editor = dock.editor
            self.assertIsInstance(editor, Compose)
            self.assertEqual(editor.text.toPlainText(), "to the editor")
            self.assertEqual(editor.cw.text(), "careful")
            self.assertEqual(editor.vis.currentData(), "public")
            self.assertTrue(editor.poll_btn.isChecked())  # the tool asked for, at once
            self.assertEqual(dock.text.toPlainText(), "")  # the words are there now
            editor.sent = True  # (closed without its "discard?" — nothing to keep here)
            editor._leave()
            # files attached: "Sensitive" is a switch here, their words — in the editor
            import tempfile
            folder = tempfile.mkdtemp()
            self.addCleanup(__import__("shutil").rmtree, folder, True)
            pic = Path(folder) / "line.png"
            pm.save(str(pic), "PNG")
            dock.add_paths([str(pic)])
            keys_now = [it.key for it in dock.more()]
            self.assertIn("sensitive", keys_now)
            self.assertIn("alt", keys_now)
            self.assertNotIn("poll", keys_now)  # a poll or pictures
            dock.do_more("sensitive")
            self.assertTrue(dock.sensitive)
            # Send with a file that has no words: post.alt_reminder asks — the line has
            # no room to, so the post goes to the full editor at the file's words;
            # nothing is sent from here
            sent = len(self.world.posted)
            dock.text.setPlainText("with a picture")
            dock.editor = None
            dock.send()
            self.assertIsInstance(dock.editor, Compose)
            self.assertEqual(dock.editor.media.count(), 1)
            self.assertEqual(len(self.world.posted), sent)
            focus = getattr(dock.editor, "focus_dialog", None)
            if focus is not None:
                focus.reject()
            dock.editor.sent = True
            dock.editor._leave()
            self.assertEqual(dock.media, [])
            # post.drafts_autosave: the line's words are kept (a moment after the last
            # key) and found again; gone once the line is empty
            from fedtail.frontends.common import compose as crules
            from fedtail.frontends.common import split as line_rules
            key = crules.draft_key(self.core, dock.target)
            self.core.delete_draft(key)
            dock.text.setPlainText("words to keep")
            self.assertTrue(dock._keeper.isActive())  # typing winds it
            dock.keep_draft()
            self.assertEqual(self.core.get_draft(key)["text"], "words to keep")
            dock.text.blockSignals(True)
            dock.text.clear()
            dock.text.blockSignals(False)
            dock._restore_draft(dock.target)  # (a restart)
            self.assertEqual(dock.text.toPlainText(), "words to keep")
            dock.text.clear()
            dock.keep_draft()
            self.assertIsNone(self.core.get_draft(key))
            # the words go on to another post (Reply pressed there): their draft goes
            # with them, none is left behind for the first one
            posts = [E(st) for st in list(self.world.statuses.values())[:2]]
            dock.set_target(posts[0], fresh=True, restore=False)
            dock.text.setPlainText(dock.text.toPlainText() + " moving words")
            dock.keep_draft()
            first = crules.draft_key(self.core, posts[0])
            self.assertIsNotNone(self.core.get_draft(first))
            dock.set_target(posts[1])
            self.assertIsNone(self.core.get_draft(first))
            dock.keep_draft()
            self.assertIn("moving words",
                          self.core.get_draft(crules.draft_key(self.core, posts[1]))["text"])
            dock.text.clear()
            dock.keep_draft()
            dock._keeper.stop()
            # post.cw_field: the warning's field from the start, and after a send
            self.assertFalse(line_rules.line_warning_shown(self.core.cfg))
            self.core.cfg["post"]["cw_field"] = True
            self.addCleanup(self.core.cfg["post"].__setitem__, "cw_field", False)
            self.assertTrue(line_rules.line_warning_shown(self.core.cfg))
        finally:
            win.quitting = True
            win.roster.close()
            win.hide()
            win.deleteLater()
            win.roster.deleteLater()

    def test_someone_s_words_in_a_tooltip_are_no_html(self):
        from types import SimpleNamespace
        from unittest import mock

        from fedtail.frontends.qt import roster
        bad = '<img src="//host/share/x.png">'
        row = SimpleNamespace(title=bad, _ft_pinned=False)
        with mock.patch.object(self.win.tabs, "indexOf", return_value=0), \
                mock.patch.object(self.win.tabs, "setTabText"), \
                mock.patch.object(self.win.tabs, "setTabToolTip") as tip:
            self.win.retitle(row)
        said = [tip.call_args[0][1]]
        with mock.patch.object(roster.rules, "lines", return_value=("x", bad, "")), \
                mock.patch.object(roster.rules, "tip", return_value=bad):
            for cls in vars(roster).values():
                if isinstance(cls, type) and "_tip" in vars(cls):
                    seen = mock.Mock()
                    cls._tip(seen, None)
                    said.append(seen.setToolTip.call_args[0][0])
                    seen = mock.MagicMock(faces=False)
                    with mock.patch.object(roster.rules, "face_url", return_value=""):
                        cls.update_item(seen, mock.Mock(unread=0, title="t"))
                    said.append(seen.line.setToolTip.call_args[0][0])
        self.assertEqual(len(said), 3)
        for x in said:
            self.assertIn("&lt;img", x)

    def test_split_layout_roster(self):
        """ui.layout = "split": the lanes in a roster window of their own, the main window
        is the messages window — no sidebar; the roster says what's new and opens it."""
        from fedtail.frontends.qt.bridge import Bridge
        from fedtail.frontends.qt.window import MainWindow
        self.win.quitting = True
        self.win.hide()
        self.core.cfg["ui"]["layout"] = "split"
        self.addCleanup(self.core.cfg["ui"].__setitem__, "layout", "single")
        win = MainWindow(self.core, Bridge(self.core), self.theme)
        win.images.get = lambda url, cb, *a, **k: None
        win.tray = None
        roster = win.roster

        def done():
            self.core.set_state("roster_look", {})  # the look tried here: not for others
            win.quitting = True
            roster.close()
            win.hide()
            win.deleteLater()
            roster.deleteLater()
        try:
            self._split_roster(win, roster)
        finally:
            done()  # before tearDown shuts the core down

    def _split_roster(self, win, roster):
        win.show()
        self.assertTrue(roster.isVisible())  # comes with the window
        self.assertTrue(win.split.widget(0).isHidden())  # no sidebar here
        win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.pump(0.2)
        roster.refresh()  # at once (an error in it shows here, not as a timeout)
        self.assertIn("home", roster.rows, sorted(roster.rows))  # in the first batch
        while roster._queue:  # the rest, a batch a tick
            roster._build_some()
        everything = sum(len(g.items) for g in win.ctx.view.roster())
        self.assertEqual(len(roster.rows), everything)
        home = roster.rows["home"]
        self.assertTrue(home.item.unread, home.item)
        self.assertTrue(home.badge.isVisibleTo(roster))
        self.assertIn(":", home.line.text())  # who wrote last: how it begins
        self.assertIn("@", roster.me_handle.text())
        roster.open("replies")
        self.pump(until=lambda: "replies" in win.lane_widgets)
        self.assertIs(win.stack.currentWidget(), win.lane_widgets["replies"])
        # a group folds; a search finds through folded groups
        group = next(g for g, h in roster.heads.items()
                     if any(roster.list.item(i).data(0x0101) == g and
                            roster.list.item(i).data(0x0100) == "home"
                            for i in range(roster.list.count())))
        roster.toggle(group)
        hidden = [roster.list.item(i).isHidden() for i in range(roster.list.count())
                  if roster.list.item(i).data(0x0100) == "home"]
        self.assertEqual(hidden, [True])
        roster.search.setText(home.item.title[:3])
        hidden = [roster.list.item(i).isHidden() for i in range(roster.list.count())
                  if roster.list.item(i).data(0x0100) == "home"]
        self.assertEqual(hidden, [False])
        roster.search.clear()
        roster.toggle(group)
        # a thread item opens its thread in a tab
        from fedtail.frontends.qt.feed import ThreadWidget
        roster.open("thread/011")
        self.pump(until=lambda: isinstance(win.tabs.currentWidget(), ThreadWidget))
        # the input line under the tabs answers the thread's newest post
        thread = win.tabs.currentWidget()
        self.pump(until=lambda: win.dock.target is not None)
        self.assertIn(win.dock.target.id, {p.id for p in thread.posts})
        about = win.dock.about.text()  # where it goes and who sees it, in words
        self.assertIn(win.dock.target.author.username, about)
        self.assertIn(i18n._("dock_seen_by", who="").split("{")[0].strip(" :"), about)
        # whom I answer: their face by the input line (not mine); in a thread the bar
        # over the posts stays away — it is for lanes
        self.assertEqual(win.dock.face.isVisibleTo(win),
                         win.dock.target.author.id != self.core.me["id"])
        win.author_bar.update_bar()
        self.assertFalse(win.author_bar.isVisibleTo(win))  # a thread: by the input line
        win.select_lane("home")
        self.assertIsNone(win.dock.target)  # a lane: a new post
        # the input line completes @names and #tags as the Compose window does
        self.core.store.people_counts()
        win.dock.text.setPlainText("привет @bo")
        win.dock.text.moveCursor(QTextCursor.MoveOperation.End)
        win.dock.completion.suggest()
        offered = win.dock.completion.model.stringList()
        self.assertTrue(any(x.startswith("@bob@social.example") for x in offered), offered)
        win.dock.completion.put(offered[0])
        self.assertEqual(win.dock.text.toPlainText(), "привет @bob@social.example ")
        win.dock.text.clear()
        self.pump(0.3)
        win.author_bar.update_bar()  # whose post is on top: over the lane, with buttons
        if win.author_bar.who is not None:
            self.assertTrue(win.author_bar.name.text())
        win.tabs.setCurrentWidget(thread)
        # another theme tried: the sidebar stays away, the tab out of sight waits
        win.try_theme("psi")
        self.assertTrue(win.split.widget(0).isHidden())
        win.try_theme("system")
        # the compact roster: a line an item
        roster.set_look("compact", True)
        self.assertFalse(roster.rows["home"].line.isVisibleTo(roster))
        roster.set_look("only_new", True)
        roster.set_look("only_new", False)
        # a reply goes into the input line, not a window of its own
        win.compose(thread.posts[0])
        self.assertEqual(win.dock.target.id, thread.posts[0].id)
        win.dock.text.clear()
        # a private talk with one person: a tab of its own, the input line to them
        from fedtail.frontends.common.split import talk_with
        from fedtail.frontends.qt.dock import TalkWidget
        who = thread.posts[0].author
        win.write_to(who)
        self.assertIsInstance(win.tabs.currentWidget(), TalkWidget)
        self.assertEqual(win.dock.visibility, "direct")
        self.assertIn("@" + who.handle, win.dock.text.toPlainText())
        from PySide6.QtCore import QPoint

        from fedtail.frontends.qt.dock import card_for  # who it is, as a card on hover
        card = card_for(win)
        card.soon(who, QPoint(100, 100))
        card._show_now()
        self.assertIn(who.handle, card.lines.text())
        card.away()
        win._on_event("read_changed", [])  # a talk's tab takes read marks too
        talk = win.tabs.currentWidget()
        talk.add_sent(thread.posts[0])  # mine just sent: in the talk at once
        self.assertIn(thread.posts[0].id, [sp.key for sp in talk.view.model])
        win.write_to(who)  # again: the same tab
        self.assertEqual(sum(isinstance(w, TalkWidget) for w in win.extra_tabs()), 1)
        self.assertEqual(talk_with(win.ctx.view, [], who.handle), [])
        win.dock.text.clear()
        win.tabs.setCurrentWidget(thread)
        # many tabs never widen the window: they go into more rows
        width = win.minimumSizeHint().width()
        for sid in ("010", "011"):
            win.open_thread(sid)
        win.msg_tabs.sync()
        self.assertLessEqual(win.minimumSizeHint().width(), width + 2)
        # every lane and thread opened has a tab above; a command in the input line
        win.msg_tabs.sync()
        kinds = {win.msg_tabs.tabData(i)[0] for i in range(win.msg_tabs.count())}
        self.assertEqual(kinds, {"lane", "w"})
        win.dock.text.setPlainText("?")
        self.assertEqual(win.dock.command(), "?")
        win.dock.text.setPlainText("@bob привет")
        self.assertIsNone(win.dock.command())  # "@…" stays a post here
        win.dock.text.clear()
        # closing the last tab closes the messages window; the roster stays
        win.close_tab(win.tabs.indexOf(thread))
        self.assertTrue(win.isVisible())
        while win.msg_tabs.count():
            win.msg_tabs.close_current()
        self.assertFalse(win.isVisible())
        self.assertTrue(roster.isVisible())
        # Enter on an item opens it (a single click only selects)
        for i in range(roster.list.count()):
            if roster.list.item(i).data(0x0100) == "home":
                roster.list.setCurrentRow(i)
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        roster.eventFilter(roster.list, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return,
                                                  Qt.KeyboardModifier.NoModifier))
        self.assertTrue(win.isVisible())
        self.assertIs(win.stack.currentWidget(), win.lane_widgets["home"])
        # help from the roster's menu, the messages window hidden: the window comes
        win.hide()
        win.open_help()
        self.assertTrue(win.isVisible() and win.help_panel.isVisible())
        win.help_panel.hide()
        # closing the messages window leaves the roster, as in a messenger; with
        # ui.split_tabs = "close" its tabs go with it
        win.open_thread("011")
        self.pump(until=lambda: win.extra_tabs())
        win.cfg["ui"]["split_tabs"] = "close"
        self.addCleanup(win.cfg["ui"].__setitem__, "split_tabs", "keep")
        win.close()
        self.assertFalse(win.isVisible())
        self.assertTrue(roster.isVisible())
        self.assertEqual((win.extra_tabs(), win.msg_tabs.count()), ([], 0))

    def test_message_tabs_keep_the_one_in_front(self):
        """The split layout's own tabs speak QTabBar's words: closing one before the tab
        in front keeps that one in front; closing the one in front brings a neighbour."""
        from types import SimpleNamespace

        from fedtail.frontends.qt.dock import MessageTabs
        shown = []
        win = SimpleNamespace(theme=SimpleNamespace(shape={"tab_rows": "wrap"}),
                              tabs=SimpleNamespace(setCurrentWidget=shown.append),
                              select_lane=shown.append)
        bar = MessageTabs(win)
        bar._timer.stop()  # no window to agree with here
        for name in ("a", "b", "c"):
            bar.setTabData(bar.addTab(name), ("lane", name))
        bar.setCurrentIndex(2)
        self.assertEqual(shown[-1], "c")
        bar.removeTab(0)
        self.assertEqual((bar.count(), bar.currentIndex(), bar.tabText(1)), (2, 1, "c"))
        bar.removeTab(1)  # the one in front: its neighbour comes
        self.assertEqual((bar.currentIndex(), shown[-1]), (0, "b"))
        bar.setTabText(0, "b" * 400)  # a long title is cut, never widens the bar
        self.assertLessEqual(bar.chips[0].label.width(), 230)
        bar.removeTab(0)
        self.assertEqual((bar.count(), bar.currentIndex()), (0, -1))
        bar.deleteLater()

    def test_square_corners_and_relief(self):
        """ui.corners = "square": no corner rounded, the theme's or the fixed ones;
        ui.relief: buttons raised, fields sunk (a tester's wish, 01.12)."""
        import re

        from fedtail.frontends.qt import theme as themes
        try:
            plain = themes.apply(self.app, config.validate({})[0]).stylesheet(10, "x")
            self.assertRegex(plain, r"radius:\s*[1-9]")
            self.assertNotIn("outset", plain)
            t = themes.apply(self.app, config.validate(
                {"ui": {"corners": "square", "relief": True}})[0])
            css = t.stylesheet(10, "x")
            self.assertEqual(re.findall(r"radius:\s*[1-9][\d.]*px", css), [])
            self.assertIn("QPushButton#tool", css.split("outset")[0].rsplit("}", 1)[-1])
            self.assertIn("border-style: inset", css)
        finally:
            themes.apply(self.app, config.validate({})[0])

    def test_theme_gradients_where_qt_paints_them(self):
        """colors.*_end: a gradient; the posts' diagonal on the scroll area itself (on
        its viewport it lost to the flat rule); no _end — flat, as before."""
        from fedtail.frontends.qt import theme as themes
        try:
            t = themes.apply(self.app, config.validate({"ui": {"theme": "qip-modern"}})[0])
            css = t.stylesheet(10, "x")
            self.assertIn("QScrollArea#feed { background: qlineargradient", css)
            self.assertIn("qlineargradient", t._bg("header"))
            flat = themes.apply(self.app, config.validate({})[0])
            self.assertNotIn("gradient", flat._bg("window"))
            self.assertNotIn("QScrollArea#feed { background: qlineargradient",
                             flat.stylesheet(10, "x"))
            # the curtain's tiles: the retro themes' glossy buttons, a card elsewhere
            retro = themes.apply(self.app, config.validate({"ui": {"theme": "qip-retro"}})[0])
            tile = retro.stylesheet(10, "x").split("QToolButton#laneTile, ")[1]
            self.assertIn(retro._bg("button"), tile.split("}")[0])
            self.assertNotIn(retro._bg("button"),
                             flat.stylesheet(10, "x").split("QToolButton#laneTile, ")[1]
                             .split("}")[0])
        finally:
            themes.apply(self.app, config.validate({})[0])

    def test_flow_rows_justified(self):
        """Tabs in rows, as in the Agent: a full row stretched to the edge, the last
        one as wide as its tabs."""
        from PySide6.QtCore import QRect
        from PySide6.QtWidgets import QPushButton, QWidget

        from fedtail.frontends.qt.flow import FlowLayout
        box = QWidget()
        lay = FlowLayout(box, spacing=0, justify=True)
        buttons = []
        for _i in range(5):
            b = QPushButton("x")
            b.setMinimumSize(100, 20)
            b.setMaximumSize(400, 20)
            lay.addWidget(b)
            buttons.append(b)
        lay.setGeometry(QRect(0, 0, 250, 100))
        self.assertEqual(lay.heightForWidth(250), 60)  # three rows: 2 + 2 + 1
        self.assertEqual(buttons[1].geometry().right() + 1, 250)  # a full row: to the edge
        self.assertEqual(buttons[4].geometry().width(), 100)  # the last: as it is
        box.deleteLater()

    def test_theme_pictures(self):
        """The theme decides where the pictures come from (ui.icons may override): the
        desktop's, its own set, none; the messengers' only in the split layout or with
        "additional"."""
        from fedtail.frontends.qt import icons
        from fedtail.frontends.qt import theme as themes

        def t(**ui):
            return themes.apply(self.app, config.validate({"ui": ui})[0])
        try:
            system = t()
            self.assertEqual(icons.how(system), "desktop")
            self.assertFalse(icons.wanted(system))  # the single window: no messengers'
            self.assertEqual(icons.how(t(theme="terminal")), "words")
            self.assertTrue(icons.icon("menu", t(theme="terminal")).isNull())
            psi = t(layout="split", theme="psi")
            self.assertEqual(icons.how(psi), "own")
            self.assertTrue(icons.wanted(psi))
            self.assertFalse(icons.icon("profile", psi).isNull())  # Psi+'s own PNG
            self.assertIsNotNone(icons.nobody(psi, 64))
            single = t(theme="psi")
            self.assertFalse(icons.icon("reply", single).isNull())  # standard: everywhere
            self.assertTrue(icons.icon("send", single).isNull())  # a messenger's: split
            self.assertFalse(icons.icon("send", t(theme="psi", icons="additional")).isNull())
            self.assertEqual(icons.how(t(theme="psi", icons="words")), "words")
            if icons.QSvgRenderer is not None:  # SVGs, in the theme's colours
                own = t(icons="additional", theme="mra-green")
                for name in ("send", "status", "reply", "star_full", "boost", "nobody",
                             "menu", "wide", "columns", "home"):
                    self.assertFalse(icons.icon(name, own).isNull(), name)
                self.assertTrue(icons.icon("no-such-picture", own).isNull())
        finally:
            themes.apply(self.app, config.validate({})[0])

    def test_terminal_theme(self):
        from fedtail.frontends.qt import theme as themes
        cfg, _ = config.validate({"ui": {"theme": "terminal"}})
        t = themes.apply(self.app, cfg)
        self.assertEqual(t.bg, "#000000")

    def test_theme_font_beats_the_desktops_class_fonts(self):
        """A platform theme (KDE) gives labels, lists, buttons, the status bar fonts of
        their own; a theme's font goes on them too — bnw's monospace came out sans on
        KDE everywhere but the inputs."""
        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication

        from fedtail.frontends.qt import theme as themes
        sans = QFont("Sans Serif", 13)
        try:
            for c in themes.CLASS_FONTS:  # as the desktop's theme would
                QApplication.setFont(sans, c)
            themes._desktop = None
            themes.apply(self.app, config.validate({"ui": {"theme": "bnw"}})[0])
            desktops = themes._desktop[2]["QLabel"]  # what the desktop had (Windows may
            # keep its own whatever was set above: compared with that, not with 13)
            app_font = QApplication.font()
            for c in ("QLabel", "QStatusBar", "QAbstractItemView", "QPushButton"):
                self.assertEqual(QApplication.font(c).families()[:1],
                                 app_font.families()[:1], c)
            # back to the desktop's: its own class fonts come back with it
            themes.apply(self.app, config.validate({"ui": {"fonts": "system"}})[0])
            self.assertEqual(QApplication.font("QLabel").families()[:1],
                             desktops.families()[:1])
        finally:
            for c in themes.CLASS_FONTS:
                QApplication.setFont(QApplication.font(), c)
            themes._desktop = None
            themes.apply(self.app, config.validate({})[0])

    def test_emoji_come_in_colour_under_the_stylesheet(self):
        """18.11: the emoji picker's buttons showed boxes and black-and-white faces — the
        stylesheet leaves a widget one family of its font's list, the emoji fonts after
        it lost; they go as substitutions of every family the window uses."""
        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication, QPushButton

        from fedtail.frontends.qt import theme as themes
        themes.apply(self.app, config.validate({"ui": {"theme": "point"}})[0])
        b = QPushButton("😀")
        b.setObjectName("tool")
        b.ensurePolished()  # the stylesheet applied
        for name in (b.font().family(), QApplication.font("QLabel").family()):
            subs = [x.lower() for x in QFont.substitutes(name)]
            self.assertIn("noto color emoji", subs, name)
        themes.apply(self.app, config.validate({})[0])  # again: no second copy
        again = [x.lower() for x in QFont.substitutes(name)]
        self.assertEqual(again.count("noto color emoji"), 1)

    def test_fields_look_on_in_every_theme(self):
        """29.11, Point on KDE: the settings' fields white on white cards, framed 2.75:1,
        the spin boxes in Breeze's own 1.35:1 — every one read as switched off. In every
        built-in theme each kind of field, on the dialog's ground and on a card, is
        painted the theme's field colour with a frame 3:1 apart from what is around it;
        switched off, field_off. Then the real settings window and the sidebar."""
        from PySide6.QtWidgets import (
            QComboBox,
            QDateTimeEdit,
            QDialog,
            QFrame,
            QLineEdit,
            QPlainTextEdit,
            QSpinBox,
            QTextEdit,
            QVBoxLayout,
        )

        from fedtail.frontends import themefile
        from fedtail.frontends.qt import theme as themes

        from .fieldcheck import field_problems, fields
        problems = []
        try:
            for name in sorted(themefile.available()):
                t = themes.apply(self.app, config.validate({"ui": {"theme": name}})[0])
                d = QDialog()
                lay = QVBoxLayout(d)
                card = QFrame()
                card.setObjectName("setCard")  # the settings' card
                card.setStyleSheet(f"QFrame#setCard {{ background: {t.css('card')}; }}")
                inner = QVBoxLayout(card)
                lay.addWidget(card)
                for box in (lay, inner):
                    for on in (True, False):
                        combo = QComboBox()
                        combo.addItems(["last", "hours"])
                        for w in (QLineEdit("abc"), QPlainTextEdit(), QTextEdit(), combo,
                                  QSpinBox(), QDateTimeEdit()):
                            w.setEnabled(on)
                            w.setFixedSize(220, 36)
                            box.addWidget(w)
                d.show()
                self.pump(0.05)
                self.assertEqual(len(fields(d)), 24, name)
                problems += [f"{name}: {p}" for p in field_problems(d, t.c)]
                d.close()
                d.deleteLater()
            t = themes.apply(self.app, config.validate({"ui": {"theme": "point"}})[0])
            self.win.theme = t
            self.win.open_settings()
            self.pump(0.3)
            from fedtail.frontends.qt.settings import SettingsDialog
            dlg = next(w for w in self.app.topLevelWidgets()
                       if isinstance(w, SettingsDialog) and w.isVisible())
            dlg.choose("appearance")  # the Presets page has the one field
            self.pump(0.2)
            self.assertGreater(len(fields(dlg)), 2)
            problems += [f"point, settings: {p}" for p in field_problems(dlg, t.c)]
            problems += [f"point, window: {p}" for p in field_problems(self.win, t.c)]
            dlg.close()
        finally:
            themes.apply(self.app, self.core.cfg)
        self.assertEqual(problems, [], "\n".join(problems))

    def test_field_frame_widens_at_a_fractional_scale(self):
        from fedtail.frontends.qt import theme as themes
        try:
            t = themes.apply(self.app, config.validate({"ui": {"theme": "point"}})[0])
            frame = t.css("field_border")
            self.assertIn(f"border: 1px solid {frame}", t.stylesheet(10, "monospace"))
            t.frame_px = 2  # 125 %: one pixel would fall between two
            self.assertIn(f"border: 2px solid {frame}", t.stylesheet(10, "monospace"))
        finally:
            themes.apply(self.app, self.core.cfg)

    def test_paper_brings_its_font_and_ui_font_wins(self):
        from fedtail.frontends.qt import theme as themes
        try:
            cfg, _ = config.validate({"ui": {"theme": "paper"}})
            themes.apply(self.app, cfg)
            self.assertEqual(self.app.font().families()[0], "PT Serif")  # not installed: its own
            cfg, _ = config.validate({"ui": {"theme": "paper", "fonts": "custom",
                                             "font": "No Such, IBM Plex Sans"}})
            themes.apply(self.app, cfg)  # one that comes with fedtail, by name
            self.assertEqual(self.app.font().families()[0], "IBM Plex Sans")
            cfg, _ = config.validate({"ui": {"theme": "paper", "fonts": "system"}})
            themes.apply(self.app, cfg)  # the desktop's, whatever the theme says
            self.assertNotIn(self.app.font().families()[0], ("PT Serif", "IBM Plex Sans"))
            for name in ("terminal", "nord", "pink", "solarized", "contrast", "point"):
                cfg, _ = config.validate({"ui": {"theme": name}})
                themes.apply(self.app, cfg)  # each theme's own font, there without installing
                want = {"terminal": "IBM Plex Mono", "nord": "IBM Plex Sans",
                        "pink": "Comfortaa", "solarized": "Source Sans 3",
                        "contrast": "PT Sans", "point": "Open Sans"}[name]
                self.assertEqual(self.app.font().families()[0], want, name)
        finally:
            themes.apply(self.app, self.core.cfg)


    def test_try_theme_and_no_emoji(self):
        """≡ → Try a theme: the window restyled at once, the cards rebuilt where they
        are, the config untouched; feed.emoji = false: no emoji, no reactions."""
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QLabel
        self.world.statuses["011"]["content"] = "<p>привет 🔥 :blob:</p>"
        self.world.statuses["011"]["emojis"] = [{"shortcode": "blob", "url": "https://e/b.png"}]
        self.win.start()
        self.pump(until=lambda: self.core.me is not None and "home" in self.win.lane_widgets)
        self.core.poll_once()
        lane = self.win.lane_widgets["home"]
        self.pump(until=lambda: "011" in lane.view.rows)
        before = lane.view.rows["011"]
        self.win.try_theme("terminal")
        self.assertEqual(self.win.theme.id, "terminal")
        self.assertEqual(self.win.cfg["ui"]["theme"], "system")  # the config stays
        self.assertIsNot(lane.view.rows["011"], before)  # rebuilt in place
        self.assertIs(lane.view.rows["011"].theme, self.win.theme)
        self.assertIn("home", self.win.lane_items)  # the sidebar built anew
        self.assertEqual(self.win.lanes.currentItem().data(Qt.ItemDataRole.UserRole), "home")
        self.win.try_theme("system")
        self.cfg_emoji_off()
        texts = " ".join(x.text() for x in lane.view.rows["011"].findChildren(QLabel))
        self.assertIn("привет", texts)
        self.assertNotIn("🔥", texts)
        self.assertNotIn(":blob:", texts)

    def test_theme_to_a_file_and_back(self):
        """≡ → Try a theme → Save the theme to a file / Add a theme from a file: the zip
        with its manual out, a renamed one in, asked before one of the same name goes."""
        import os
        import zipfile
        from unittest import mock

        from PySide6.QtWidgets import QFileDialog, QMessageBox

        from fedtail.frontends import themefile
        tmp = Path(self._tmp.name)
        old = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = str(tmp / "xdg")
        self.addCleanup(lambda: os.environ.__setitem__("XDG_CONFIG_HOME", old) if old
                        else os.environ.pop("XDG_CONFIG_HOME", None))
        menu = self.win._try_theme_menu(self.win)
        words = [a.text() for a in menu.actions()]
        self.assertIn(i18n._("theme_add"), words)
        self.assertIn(i18n._("theme_save"), words)
        out = tmp / "out.zip"
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(str(out), "")):
            self.win.theme_to_file()
        with zipfile.ZipFile(out) as z:
            self.assertIn(f"{self.win.theme.id}.toml", z.namelist())
            self.assertIn("README.en.md", z.namelist())
        mine = tmp / "mine.zip"
        with zipfile.ZipFile(mine, "w") as z:
            z.writestr("mine.toml", 'name = "Mine"\ninherit = "night"\n')
        with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(str(mine), "")):
            self.win.theme_from_file()
            self.assertIn("mine", self.win.statusBar().currentMessage())
            self.assertIn("mine", themefile.available())
            asked = []
            with mock.patch.object(QMessageBox, "question", lambda *a: asked.append(a) or
                                   QMessageBox.StandardButton.No):
                self.win.theme_from_file()  # there: asked, and "no" leaves it
            self.assertEqual(len(asked), 1)

    def test_messenger_themes_write_posts_as_chat(self):
        """The QIP / Agent / Psi themes: "Name (time)" over each post, mine and the
        others' in their own colours; a theme's own brackets stay text."""
        from PySide6.QtWidgets import QLabel
        self.win.start()
        self.pump(until=lambda: self.core.me is not None and "home" in self.win.lane_widgets)
        self.core.poll_once()
        lane = self.win.lane_widgets["home"]
        # at its start place first: a theme tried before would carry the lane's first
        # jump there with it (no "parents" redraw to wait through since parents_first)
        self.pump(until=lambda: "011" in lane.view.rows and "010" in lane.view.rows
                  and lane.positioned)
        try:
            for name in ("qip-retro", "qip-modern", "mra", "mra-blue", "mra-green",
                         "mra-violet", "psi"):
                held = lane.view._reading_anchor()
                self.win.try_theme(name)
                self.assertEqual(self.win.theme.id, name)
                # the reading place where it was, the restyle's nested layout or not
                v = lane.view
                self.assertEqual(v.verticalScrollBar().value(),
                                 max(0, v._ys[held[0]] - held[1]), name)
                # the cards off the screen are built a few at a time, between the window's
                # other work (FeedView._realize): the one above the reading place comes next
                self.pump(until=lambda: "010" in lane.view.rows and "011" in lane.view.rows)
                them = [w for w in lane.view.rows["011"].findChildren(QLabel)
                        if w.objectName() == "chatName"]
                mine = [w for w in lane.view.rows["010"].findChildren(QLabel)
                        if w.objectName() == "chatName"]
                self.assertTrue(them and mine, name)
                self.assertIn(self.win.theme.css("chat_them"), them[0].text(), name)
                self.assertIn(self.win.theme.css("chat_me"), mine[0].text(), name)
            self.assertIn("&lt;", them[0].text())  # psi's "<nick>": brackets, not a tag
        finally:
            self.win.try_theme("system")

    def cfg_emoji_off(self):
        self.win.cfg["feed"]["emoji"] = False
        lane = self.win.lane_widgets["home"]
        lane.view.rebuild_rows()

    def test_announcements_banner(self):
        self.world.announcements = [
            {"id": "a1", "content": "<p>Обновление в полночь</p>", "read": False,
             "published_at": "2099-10-14T09:00:00.000Z"},
            {"id": "a2", "content": "<p>Новые правила</p>", "read": False,
             "published_at": "2099-10-14T10:00:00.000Z"},
            {"id": "a0", "content": "<p>старое</p>", "read": True}]
        self.win.start()
        bar = self.win.announce_bar
        self.pump(until=lambda: bar.isVisible())
        self.assertIn("полночь", bar.body.text())
        self.assertIn("ещё 1", bar.head.text())
        bar.ok.click()
        self.assertIn("правила", bar.body.text())
        self.pump(until=lambda: self.world.announcements[0]["read"])
        bar.ok.click()
        self.assertFalse(bar.isVisible())
        self.core.cfg["ui"]["announcements"] = "off"
        self.assertEqual(self.bridge_wait(self.core.announcements()), [])

    def test_time_slider_goes_where_clicked(self):
        from PySide6.QtCore import QPoint, Qt
        try:
            from PySide6.QtTest import QTest
        except ImportError:  # Debian's python3-pyside6.qttest isn't there
            self.skipTest("no PySide6.QtTest")

        from fedtail.frontends.qt.player import SeekSlider
        sl = SeekSlider()
        sl.resize(400, 24)
        sl.setRange(0, 100000)
        sl.show()
        got = []
        sl.seek.connect(got.append)
        QTest.mouseClick(sl, Qt.MouseButton.LeftButton, pos=QPoint(380, 12))
        self.assertGreater(got[0], 85000)  # near the end, not one page step on
        QTest.mouseClick(sl, Qt.MouseButton.LeftButton, pos=QPoint(20, 12))
        self.assertLess(got[-1], 15000)
        sl.close()

    def test_seeks_are_spaced(self):
        """27.11: clicks along the time slider, each a seek at once — Qt's FFmpeg backend
        took one while its audio thread still tore down the one before, and the window
        hung for good. The first goes at once, the rest within player.SEEK_GAP_MS as one,
        to the last place; ← → count from where it is going."""
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication

        from fedtail.frontends.qt import player

        class Fake:
            def __init__(self):
                self.at, self.went = 0, []

            def setPosition(self, ms):  # noqa: N802
                self.at = ms
                self.went.append(ms)

            def position(self):
                return self.at

        fake = Fake()
        sl = player.SeekSlider()
        sl.resize(400, 24)
        sl.setRange(0, 100000)
        seeker = player.Seeker(fake, sl)
        sl.seek.connect(seeker.to)
        sl.show()

        def click(x):
            at = QPointF(x, 12)
            for kind in (QMouseEvent.Type.MouseButtonPress, QMouseEvent.Type.MouseButtonRelease):
                QApplication.sendEvent(sl, QMouseEvent(
                    kind, at, sl.mapToGlobal(at), Qt.MouseButton.LeftButton,
                    Qt.MouseButton.LeftButton if kind == QMouseEvent.Type.MouseButtonPress
                    else Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
        for x in (40, 120, 200, 280, 360):
            click(x)
        self.assertEqual(len(fake.went), 1)  # the first, at once
        self.assertLess(fake.went[0], 15000)
        self.pump(player.SEEK_GAP_MS / 1000 + 0.3)
        self.assertEqual(len(fake.went), 2)  # the rest as one, to the last place
        self.assertGreater(fake.went[1], 85000)
        self.pump(player.SEEK_GAP_MS / 1000 + 0.1)
        seeker.by(-5000)  # at once again: the gap is over
        seeker.by(-5000)
        self.assertEqual(fake.went[2], fake.went[1] - 5000)
        self.pump(player.SEEK_GAP_MS / 1000 + 0.3)
        self.assertEqual(fake.went[3:], [fake.went[1] - 10000])
        sl.close()

    def test_video_decoding_choice(self):
        import os

        from fedtail.frontends.qt import player
        old = os.environ.pop(player.HW_ENV, None)
        try:
            player.choose_decoding("hardware")
            self.assertNotIn(player.HW_ENV, os.environ)
            player.choose_decoding("software")
            self.assertEqual(os.environ[player.HW_ENV], "none")
            os.environ[player.HW_ENV] = "vaapi"  # set by hand: left alone
            player.choose_decoding("software")
            self.assertEqual(os.environ[player.HW_ENV], "vaapi")
        finally:
            os.environ.pop(player.HW_ENV, None)
            if old is not None:
                os.environ[player.HW_ENV] = old

    def test_no_encoders_looked_for(self):
        # fedtail never encodes video: Qt's FFmpeg looked for hardware encoders as the
        # first player was made all the same — 1.4 s of a frozen window (a tester, NVIDIA)
        import os

        from fedtail.frontends.qt import player
        old = os.environ.pop(player.ENC_ENV, None)
        try:
            for how in ("hardware", "software"):
                os.environ.pop(player.ENC_ENV, None)
                player.choose_decoding(how)
                self.assertEqual(os.environ[player.ENC_ENV], "none")
            os.environ[player.ENC_ENV] = "vaapi"  # set by hand: left alone
            player.choose_decoding("hardware")
            self.assertEqual(os.environ[player.ENC_ENV], "vaapi")
        finally:
            os.environ.pop(player.ENC_ENV, None)
            if old is not None:
                os.environ[player.ENC_ENV] = old

    def test_status_messages_stay_message_percent_longer(self):
        """ui.message_percent: every showMessage's time, scaled in one place."""
        self.core.cfg["ui"]["message_percent"] = 300
        bar = self.win.statusBar()
        bar.showMessage("hello", 100)
        self.pump(0.2)
        self.assertEqual(bar.currentMessage(), "hello")  # 100 ms × 3: still there
        self.pump(until=lambda: bar.currentMessage() == "", timeout=2)
        self.assertEqual(bar.currentMessage(), "")
        self.core.cfg["ui"]["message_percent"] = 100

    def test_a_notification_names_the_desktop_entry(self):
        """notify-send's desktop-entry hint is the entry's own name (desktop_id): "fedtail"
        named no entry, so the desktop knew neither the icon nor the settings' group."""
        from unittest import mock

        from fedtail.desktop import desktop_id
        from fedtail.frontends.qt.notify import Notifier
        n = Notifier(self.win)
        n.notify_send = "/usr/bin/notify-send"
        seen = []

        def run(argv, **_kw):
            seen.append(argv)
            return mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch("subprocess.run", run):
            n._desktop(mock.Mock(title="t", body="b", thread=None))
        hint = next(a for a in seen[0] if a.startswith("--hint=string:desktop-entry:"))
        self.assertEqual(hint.rsplit(":", 1)[1], desktop_id(self.core.paths.profile))

    def test_filtered_notifications_dialog(self):
        self.world.policy = {"for_not_following": "accept", "for_not_followers": "accept",
                             "for_new_accounts": "filter", "for_private_mentions": "filter",
                             "for_limited_accounts": "filter"}
        self.world.held = [{"id": "r1", "account": BOB, "notifications_count": "3",
                            "last_status": {"id": "s1", "account": BOB,
                                            "content": "<p>здравствуйте</p>"}}]
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        dlg = self.win.show_filtered()  # the common place
        self.on_page(dlg, "filtered", rows=1)
        self.assertIn("здравствуйте", dlg.page.rows[0].line)
        combo = dlg.fields["for_new_accounts"][1]
        self.assertEqual(combo.currentData(), "filter")
        drop = dlg.fields["for_not_following"][1]
        drop.setCurrentIndex(drop.findData("drop"))
        dlg.press(dlg.page.submit)
        self.pump(until=lambda: self.world.policy["for_not_following"] == "drop")
        self.on_page(dlg, "filtered", rows=1)
        dlg.press(self.place_btn(dlg, "r1", "yes"))
        self.pump(until=lambda: self.world.answered == [("r1", True)])
        self.on_page(dlg, "filtered", rows=0)
        dlg.close()
        self.world.policy = None  # a server that holds nothing back: no form to change
        dlg = self.win.show_filtered()
        self.pump(until=lambda: dlg.page is not None and dlg.page.submit is None
                  and dlg.page.name == "filtered" and dlg.page.hint)
        dlg.close()

    def test_help_panel(self):
        """≡ → Help: a panel inside the window with the contents, links into the deep
        dive, Back and Forward, search; closed and asked again — where it was left."""
        from fedtail.frontends.qt.help import NAME_ROLE
        _ = i18n._
        texts = [a.text() for a in self.win._app_menu().actions()]
        self.assertIn(_("help_title"), texts)
        self.assertIn(_("whats_this"), texts)
        panel = self.win.open_help()
        self.pump(0.05)
        self.assertFalse(panel.isWindow())  # a panel, as the compose one
        self.assertTrue(self.win.isAncestorOf(panel))
        self.assertTrue(self.win.rect().contains(panel.geometry()))
        self.assertEqual(panel.current, "index")
        self.assertIn("Справка fedtail", panel.view.toPlainText())
        names = [panel.toc.item(i).data(NAME_ROLE) for i in range(panel.toc.count())]
        self.assertIn("reading", names)
        self.assertIn("ref/features", names)
        self.assertIn(None, names)  # the "In detail" heading over the deep dive
        panel.follow("reading.md#треды")
        self.assertEqual(panel.current, "reading")
        panel.follow("ref/features.md#ленты")  # light reading → the deep dive
        self.assertEqual(panel.current, "ref/features")
        self.assertIn("Режим arts", panel.view.toPlainText())
        panel.back()
        self.assertEqual(panel.current, "reading")
        panel.forward()
        self.assertEqual(panel.current, "ref/features")
        opened = []
        self.win.open_url = opened.append
        panel.follow("/CHANGELOG.md")  # not in the help: GitHub, in the browser
        self.assertTrue(opened and opened[0].endswith("/CHANGELOG.md"))
        self.assertEqual(panel.current, "ref/features")
        panel.search.setText("шторка")
        found = [panel.toc.item(i).data(NAME_ROLE) for i in range(panel.toc.count())]
        self.assertIn("reading", found)
        self.assertNotIn("look", found)
        panel.search.clear()
        self.assertEqual(panel.toc.count(), len(names))
        panel.reject()
        self.assertFalse(panel.isVisible())
        again = self.win.open_help()
        self.assertIs(again, panel)
        self.assertEqual(again.current, "ref/features")  # where it was left
        self.win.open_help("keys")
        self.assertEqual(panel.current, "keys")
        # below the help: what the app itself knows — my server, what it can do, the
        # federation — on the same right side, Back and Forward as for pages
        from fedtail.frontends.qt.social import FederationWidget, ProbeWidget
        names = [panel.toc.item(i).data(NAME_ROLE) for i in range(panel.toc.count())]
        self.assertTrue({"app:server", "app:probe", "app:federation"} <= set(names))
        self.assertTrue(panel.show_page("app:probe"))
        self.assertIsInstance(panel.pages.currentWidget(), ProbeWidget)
        panel.show_page("app:federation")
        self.assertIsInstance(panel.pages.currentWidget(), FederationWidget)
        panel.back()
        self.assertEqual(panel.current, "app:probe")
        panel.show_page("app:server")
        server = panel.pages.currentWidget()
        self.pump(until=lambda: server.toPlainText() != i18n._("loading"))
        self.assertFalse(panel.show_page("app:nope"))
        panel.show_page("keys")
        self.assertIs(panel.pages.currentWidget(), panel.view)
        # the comparison matrix: scrolled into a table, its header row stays on top
        self.win.open_help("ref/comparison")
        self.pump(0.05)
        self.assertTrue(panel.sticky.tables)
        self.assertTrue(panel.sticky.isHidden())  # at the top: the real header is seen
        box, h = panel.sticky._header(panel.sticky.tables[0])
        self.assertGreater(h, 0)
        panel.view.verticalScrollBar().setValue(int(box.top() + 3 * h))
        self.pump(0.05)
        self.assertFalse(panel.sticky.isHidden())
        self.assertEqual(panel.sticky.y(), 0)
        panel.view.verticalScrollBar().setValue(0)
        self.assertTrue(panel.sticky.isHidden())
        panel.reject()

    def test_whats_this(self):
        """≡ → What's this?: the longer hint instead of the tooltip, found by the tooltip
        itself; off — the usual tooltip; ui.whats_this — on from the start."""
        from PySide6.QtCore import QEvent, QPoint, Qt
        from PySide6.QtGui import QHelpEvent
        from PySide6.QtWidgets import QPushButton

        from fedtail.frontends import helpdocs
        from fedtail.frontends.qt.hints import HintMode
        _ = i18n._
        hints = self.win.hints
        self.assertFalse(hints.on)  # off by default
        b = QPushButton("↩", self.win)
        b.setToolTip(_("reply"))
        other = QPushButton("x", self.win)
        other.setToolTip("ничего такого")

        def ask(w):
            return QHelpEvent(QEvent.Type.ToolTip, QPoint(1, 1), w.mapToGlobal(QPoint(1, 1)))
        self.assertFalse(hints.eventFilter(b, ask(b)))
        hints.set_on(True)
        self.assertIsNotNone(hints.badge)
        self.assertTrue(hints.eventFilter(b, ask(b)))
        popup = hints.popup
        self.assertTrue(popup.isVisible())
        self.assertIs(popup.target, b)
        self.assertIn(helpdocs.hints("ru")["reply"]["text"][:20], popup.label.text())
        self.assertFalse(popup.geometry().contains(b.mapToGlobal(QPoint(1, 1))))  # not under
        self.assertTrue(popup.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        shown = popup.geometry()
        for _i in range(50):  # Qt asking again and again changes nothing (that loop froze)
            self.assertTrue(hints.eventFilter(b, ask(b)))
        self.assertEqual(popup.geometry(), shown)
        hints.eventFilter(b, QEvent(QEvent.Type.Leave))
        self.assertFalse(popup.isVisible())
        self.assertEqual(hints.hint_text(b), helpdocs.hints("ru")["reply"]["text"])
        self.assertFalse(hints.eventFilter(other, ask(other)))  # nothing more to say
        hints.eventFilter(b, ask(b))
        hints.eventFilter(self.win, QEvent(QEvent.Type.WindowDeactivate))
        self.assertFalse(popup.isVisible())
        hints.set_on(False)
        self.assertIsNone(hints.badge)
        self.assertFalse(hints.eventFilter(b, ask(b)))
        whats = next(a for a in self.win._app_menu().actions() if a.text() == _("whats_this"))
        whats.setChecked(True)
        self.assertTrue(hints.on)
        whats.setChecked(False)
        self.assertFalse(hints.on)
        start = HintMode(self.win, on=True)
        self.assertTrue(start.on)
        start.set_on(False)

    def test_hint_never_under_the_cursor(self):
        from PySide6.QtCore import QPoint, QRect, QSize

        from fedtail.frontends.qt.hints import place
        area = QRect(0, 0, 1920, 1080)
        size = QSize(420, 160)
        for x in (0, 5, 700, 1500, 1910):
            for y in (0, 5, 500, 950, 1075):
                cursor = QPoint(x, y)
                r = place(cursor, size, area)
                self.assertFalse(r.contains(cursor), (x, y))
                self.assertTrue(area.contains(r), (x, y))


if __name__ == "__main__":
    unittest.main()
