"""The Qt window on a Friendica account: the dislike button next to the favourite (and not
on a Mastodon one), the software's word in a card's head, a post's title, the editor's
title field and its circles."""

import os
import tempfile
import time
import unittest
from pathlib import Path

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
from .fakes import BOB, FakeApi, FakeFriendicaApi  # noqa: E402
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
