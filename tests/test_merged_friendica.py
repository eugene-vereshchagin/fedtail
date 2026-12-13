"""All accounts in one window, one of them on Friendica: the dislike belongs to that
account's posts only (Capabilities per account), goes to its server, and the origin and
caps of a post are the ones of the account it came by (core/merged.py)."""

import unittest

from fedtail.core import auth, config, paths
from fedtail.core.app import Core
from fedtail.core.merged import MergedCore
from fedtail.core.view import View

from . import fakes
from .fakes import BOB, ME, FakeApi, FakeFriendicaApi, status
from .test_core import TmpDir
from .test_friendica import friendica_status

T = 10


class MergedFriendicaTest(TmpDir):
    def setUp(self):
        super().setUp()
        FakeApi.world = self.home = fakes.World()
        self.work = fakes.World()
        self.work.me = dict(ME, id="W", acct="w", username="w")
        FakeApi.worlds = {"https://work.example": self.work}
        self.addCleanup(setattr, FakeApi, "worlds", {})
        cfg, _ = config.validate({"feed": {"first_run_mark_read": False,
                                           "complete_threads": False}})
        cores = []
        for name, server, api in (("home", "https://example.test", FakeApi),
                                  ("work", "https://work.example", FakeFriendicaApi)):
            p = paths.resolve(name, config=str(self.tmp / f"{name}.toml"),
                              data=str(self.tmp / name))
            auth.save(p.auth_file, {"server": server, "token": "tok"})
            core = Core(cfg, p, api_class=api)
            core._origin_json = lambda url: None
            self.addCleanup(core.shutdown)
            cores.append(core)
        self.p, self.w = cores
        self.m = MergedCore(self.p, {"work": self.w})
        self.home.add(status("010", BOB, minute=10, text="home post"), home=True)
        self.work.add(friendica_status("500", BOB, minute=11, text="friendica post"),
                      home=True)
        for core in cores:
            core.connect().result(timeout=T)
            core.poll_once()

    def test_dislike_is_offered_for_the_friendica_account_only(self):
        view = View(self.m)
        self.assertEqual(self.w.caps.software, "friendica")
        self.assertTrue(view.can_dislike(view.by_id("work~500")))
        self.assertFalse(view.can_dislike(view.by_id("010")))

    def test_dislike_goes_to_the_friendica_server_with_its_id(self):
        st = self.m.store.get_status("work~500")
        got = self.m.dislike(st).result(timeout=T)
        self.assertEqual(self.work.dislike_calls, [("500", True)])
        self.assertTrue(got["friendica"]["disliked"])
        self.assertEqual(got["id"], "work~500")
        self.assertTrue(self.w.store.get_status("500")["friendica"]["disliked"])
        self.m.undislike(self.m.store.get_status("work~500")).result(timeout=T)
        self.assertEqual(self.work.dislike_calls[-1], ("500", False))
        self.assertEqual(self.home.dislike_calls, [])

    def test_the_post_limit_is_the_accounts_own(self):
        view = View(self.m)
        self.assertEqual(view.post_limit("work"), 100000)
        self.assertEqual(view.post_limit(None, "work~500"), 100000)
        self.assertEqual(view.post_limit(), self.p.caps.max_characters)


if __name__ == "__main__":
    unittest.main()
