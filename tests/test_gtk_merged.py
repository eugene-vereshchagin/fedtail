"""The GTK window on all accounts in one window (core/merged.py): the other account's
posts in Home with its mark, a like goes to its server, the dislike is offered for the
Friendica account's posts only."""

import os
import tempfile
import unittest
from pathlib import Path

from fedtail import i18n
from fedtail.core import auth, config, paths
from fedtail.core.app import Core
from fedtail.core.merged import MergedCore
from fedtail.core.view import View

from . import fakes
from .fakes import BOB, ME, FakeApi, FakeFriendicaApi, status
from .test_friendica import friendica_status
from .test_gtk_smoke import HAVE_GTK, _walk, pump

if HAVE_GTK:
    from fedtail.frontends.gtk.gi_setup import Gtk


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkMergedTest(unittest.TestCase):
    def setUp(self):
        from fedtail.frontends.gtk import theme as themes
        from fedtail.frontends.gtk.bridge import Bridge
        from fedtail.frontends.gtk.window import MainWindow
        i18n.setup("ru")
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        tmp = Path(self._tmp.name)
        os.environ["XDG_CONFIG_HOME"] = str(tmp / "xdg")
        FakeApi.world = self.home = fakes.World()
        self.home.add(status("010", BOB, minute=10, text="home post"), home=True)
        self.work = fakes.World()
        self.work.me = dict(ME, id="W", acct="w", username="w")
        self.work.add(friendica_status("700", BOB, minute=50, text="work post"), home=True)
        FakeApi.worlds = {"https://work.example": self.work}
        self.addCleanup(setattr, FakeApi, "worlds", {})
        cfg, _ = config.validate({"feed": {"first_run_mark_read": False},
                                  "ui": {"start_lane": "home", "arts_mode": False,
                                         "frontend": "gtk", "adwaita": "off"}})
        cores = []
        for name, server, api in (("home", "https://example.test", FakeApi),
                                  ("work", "https://work.example", FakeFriendicaApi)):
            p = paths.resolve(name, config=str(tmp / f"{name}.toml"), data=str(tmp / name))
            auth.save(p.auth_file, {"server": server, "token": "tok"})
            core = Core(cfg, p, api_class=api)
            core._origin_json = lambda url: None
            cores.append(core)
        self.p, self.w = cores
        self.core = MergedCore(self.p, {"work": self.w})
        self.view = View(self.core)
        self.bridge = Bridge(self.view)
        self.errors = []
        self.win = MainWindow(None, self.core, self.view, self.bridge, themes.apply(cfg))
        self.bridge.on_error = self.errors.append
        self.win.present()
        self.win.start()
        self.assertTrue(pump(lambda: self.p.me is not None and self.w.me is not None, 5))
        self.p.poll_once()
        self.w.poll_once()
        self.win.select_lane("home")
        pump(lambda: self._cards().keys() >= {"010", "work~700"}, 5)

    def tearDown(self):
        self.assertEqual(self.errors, [], "a handler failed")
        self.win.quitting = True
        self.win.close()
        self.win.destroy()
        pump(timeout=0.1)
        for core in (self.p, self.w):
            core.shutdown()
        self._tmp.cleanup()

    def _cards(self):
        lane = self.win.lane_views.get("home")
        return {c.post.id: c for c in lane.rows.values()} if lane else {}

    def _texts(self, card):
        return [w.get_label() for w in _walk(card) if isinstance(w, Gtk.Label)]

    def test_both_accounts_in_home_the_other_marked(self):
        cards = self._cards()
        self.assertTrue(any("@w@work.example" in (t or "") for t in self._texts(cards["work~700"])))
        self.assertFalse(any("work.example" in (t or "") for t in self._texts(cards["010"])))

    def test_a_like_goes_to_the_account_that_got_the_post(self):
        self.win.on_link("fedtail:fav/work~700")
        self.assertTrue(pump(lambda: self.work.statuses["700"].get("favourited"), 5))
        self.assertFalse(self.home.statuses["010"].get("favourited"))

    def test_dislike_only_for_the_friendica_account(self):
        view = self.view
        self.assertTrue(view.can_dislike(view.by_id("work~700")))
        self.assertFalse(view.can_dislike(view.by_id("010")))
        self.win.on_link("fedtail:dislike/work~700")
        self.assertTrue(pump(lambda: self.work.dislike_calls == [("700", True)], 5))
        self.assertEqual(self.home.dislike_calls, [])


if __name__ == "__main__":
    unittest.main()
