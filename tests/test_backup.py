"""The backup of the account's lists (core/backup.py): Mastodon's own CSV formats, every
page read, a folder made whole or not at all, old ones taken away only if its own, the
poll's "due", the command line's --backup and the menus' item."""

import csv
import io
import json
import unittest
from pathlib import Path
from unittest import mock

from fedtail.__main__ import main
from fedtail.core import auth, backup, config, paths
from fedtail.core.app import Core as RealCore
from fedtail.core.proto import RateLimited
from fedtail.frontends.common import backup as words

from .fakes import FakeApi, World
from .test_core import TmpDir


def person(n, host="remote.example"):
    return {"id": str(n), "acct": f"p{n}@{host}" if host else f"p{n}"}


class BackupApi(FakeApi):
    """A server with long lists: get_page serves them 3 at a time by max_id (the Link
    header's cursor), as Mastodon does; the rest is canned."""
    PAGE = 3
    data: dict = {}
    asked: list = []
    fail_on = ""      # a path whose request fails with 404 (a feature the server lacks)
    limited = 0       # this many "slow down" answers first

    def export_page(self, kind, cursor=None, owner=None):
        path = {"following": "/api/v1/accounts/ME/following",
                "followers": "/api/v1/accounts/ME/followers", "mutes": "/api/v1/mutes",
                "blocks": "/api/v1/blocks", "domain_blocks": "/api/v1/domain_blocks",
                "bookmarks": "/api/v1/bookmarks", "followed_tags": "/api/v1/followed_tags",
                "list_members": f"/api/v1/lists/{owner}/accounts"}[kind]
        BackupApi.asked.append((path, {"max_id": cursor, "limit": 80}))
        if BackupApi.fail_on and BackupApi.fail_on in path:
            from fedtail.core.proto import Error
            raise Error(404, "no such thing")
        if BackupApi.limited:
            BackupApi.limited -= 1
            raise RateLimited("slow down", 0)
        items = BackupApi.data.get(path, [])
        start = int(cursor or 0)
        page = items[start:start + self.PAGE]
        more = start + self.PAGE < len(items)
        return page, (str(start + self.PAGE) if more else None)

    def lists(self):
        return [{"id": "L1", "title": "Friends"}, {"id": "L2", "title": "Empty"}]

    def filters(self):
        return [{"id": "1", "title": "spoilers", "keywords": [{"keyword": "x"}]}]

    def relationships(self, ids):
        return [{"id": i, "showing_reblogs": i != "1", "notifying": i == "2",
                 "languages": ["en", "ru"] if i == "3" else None,
                 "muting_notifications": i != "11"} for i in ids]


def rows(text):
    return list(csv.reader(io.StringIO(text)))


class BackupTest(TmpDir):
    def make(self, **backup_cfg):
        user = {"feed": {"first_run_mark_read": False}, "ui": {"language": "en"},
                "backup": {"dir": str(self.tmp / "out"), "pause_ms": 0, **backup_cfg}}
        cfg, _ = config.validate(user)
        p = paths.resolve("me", config=str(self.tmp / "c.toml"), data=str(self.tmp / "d"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        FakeApi.world = World()
        BackupApi.asked, BackupApi.fail_on, BackupApi.limited = [], "", 0
        BackupApi.data = {
            "/api/v1/accounts/ME/following": [person(i) for i in range(1, 8)],
            "/api/v1/accounts/ME/followers": [person(i, "") for i in range(20, 24)],
            "/api/v1/mutes": [person(10), person(11)],
            "/api/v1/blocks": [person(30)],
            "/api/v1/domain_blocks": ["bad.example", "worse.example"],
            "/api/v1/bookmarks": [{"id": "5", "uri": "https://a.example/users/a/statuses/5"},
                                  {"id": "6", "uri": "https://b.example/users/b/statuses/6",
                                   "url": "https://b.example/@b/6"}],
            "/api/v1/lists/L1/accounts": [person(40), person(41)],
            "/api/v1/lists/L2/accounts": [],
            "/api/v1/followed_tags": [{"name": "linux"}, {"name": "python"}],
        }
        core = RealCore(cfg, p, api_class=BackupApi)
        self.addCleanup(core.shutdown)
        core.connect().result()
        return core

    def read(self, got, name):
        return (Path(got["path"]) / name).read_text("utf-8")

    def test_formats_are_mastodons_own(self):
        got = self.make().backup_run()
        self.assertTrue(got["ok"], got)
        following = rows(self.read(got, "following_accounts.csv"))
        self.assertEqual(following[0], ["Account address", "Show boosts",
                                        "Notify on new posts", "Languages"])
        self.assertEqual(following[1], ["p1@remote.example", "false", "false", ""])
        self.assertEqual(following[2], ["p2@remote.example", "true", "true", ""])
        self.assertEqual(following[3], ["p3@remote.example", "true", "false", "en, ru"])
        self.assertEqual(len(following), 8)  # every page: 3 + 3 + 1, and the header
        self.assertEqual(rows(self.read(got, "mutes_accounts.csv")),
                         [["Account address", "Hide notifications"],
                          ["p10@remote.example", "true"], ["p11@remote.example", "false"]])
        self.assertEqual(rows(self.read(got, "blocked_accounts.csv")),
                         [["p30@remote.example"]])  # one column, no header
        # my own server's people get its address, as Mastodon's export writes them
        self.assertEqual(rows(self.read(got, "followers_accounts.csv"))[0], ["p20@example.test"])
        self.assertEqual(rows(self.read(got, "domain_blocks.csv")),
                         [["bad.example"], ["worse.example"]])
        self.assertEqual(rows(self.read(got, "bookmarks.csv")),
                         [["https://a.example/users/a/statuses/5"],
                          ["https://b.example/users/b/statuses/6"]])  # the post's URI
        self.assertEqual(rows(self.read(got, "lists.csv")),
                         [["Friends", "p40@remote.example"], ["Friends", "p41@remote.example"],
                          ["Empty"]])
        self.assertEqual([t["name"] for t in json.loads(self.read(got, "followed_tags.json"))],
                         ["linux", "python"])
        self.assertEqual(json.loads(self.read(got, "filters.json"))[0]["title"], "spoilers")
        manifest = json.loads(self.read(got, "backup.json"))
        self.assertEqual(manifest["files"]["following_accounts.csv"], 7)
        self.assertEqual(manifest["account"], "mira@example.test")
        self.assertEqual(got["entries"], sum(got["files"].values()))

    def test_pages_are_asked_by_the_cursor(self):
        self.make().backup_run()
        pages = [p for path, p in BackupApi.asked if path.endswith("/following")]
        self.assertEqual([p.get("max_id") for p in pages], [None, "3", "6"])
        self.assertTrue(all(p["limit"] == 80 for p in pages))

    def test_the_folder_is_whole_or_not_there(self):
        core = self.make()
        got = core.backup_run()
        out = self.tmp / "out"
        self.assertEqual([p.name for p in out.iterdir()], [Path(got["path"]).name])
        self.assertRegex(Path(got["path"]).name, r"^mira@example\.test_\d{4}-\d\d-\d\d_\d{6}$")
        BackupApi.asked.clear()
        BackupApi.limited = 0
        with mock.patch.object(backup.Run, "bookmarks", side_effect=OSError("disk full")):
            bad = core.backup_run()
        self.assertFalse(bad["ok"])
        self.assertIn("disk full", bad["error"])
        self.assertEqual(len(list(out.iterdir())), 1)  # no .part, no half of a folder

    def test_a_feature_the_server_lacks_is_left_out(self):
        core = self.make()
        BackupApi.fail_on = "/bookmarks"
        got = core.backup_run()
        self.assertTrue(got["ok"])
        self.assertEqual(list(got["skipped"]), ["bookmarks.csv"])
        self.assertFalse((Path(got["path"]) / "bookmarks.csv").exists())
        self.assertIn("bookmarks.csv", words.message(got))

    def test_the_rate_limit_is_waited_out(self):
        core = self.make()
        BackupApi.limited = 2
        with mock.patch.object(backup, "RATE_FLOOR", 0.0):
            got = core.backup_run()
        self.assertTrue(got["ok"], got)
        self.assertEqual(len(rows(self.read(got, "following_accounts.csv"))), 8)

    def test_keeps_the_newest_and_only_its_own(self):
        core = self.make(keep=2)
        out = self.tmp / "out"
        out.mkdir()
        mine = "mira@example.test_{}"
        for stamp in ("2020-01-01_000001", "2020-01-02_000001", "2020-01-03_000001"):
            d = out / mine.format(stamp)
            d.mkdir()
            (d / backup.MANIFEST).write_text("{}")
        other = out / "bob@other.test_2020-01-01_000001"  # another account's: not touched
        other.mkdir()
        (other / backup.MANIFEST).write_text("{}")
        bare = out / mine.format("2020-01-00_000001")  # no manifest: not ours, not touched
        bare.mkdir()
        (out / "notes").mkdir()
        got = core.backup_run()
        names = sorted(p.name for p in out.iterdir())
        self.assertNotIn(mine.format("2020-01-01_000001"), names)
        self.assertNotIn(mine.format("2020-01-02_000001"), names)  # the 3 older of 4 → keep 2
        self.assertIn(mine.format("2020-01-03_000001"), names)
        self.assertIn(Path(got["path"]).name, names)
        for kept in (other.name, bare.name, "notes"):
            self.assertIn(kept, names)
        self.assertEqual(len(got["pruned"]), 2)

    def test_keep_zero_keeps_everything(self):
        core = self.make(keep=0)
        for _ in range(3):
            core.backup_run()
        self.assertEqual(len(list((self.tmp / "out").iterdir())), 3)

    def test_default_folder_is_in_the_profile(self):
        core = self.make(dir="")
        self.assertEqual(core.backup_dir(), core.paths.data_dir / "backups")

    def test_due_by_days(self):
        core = self.make(days=0)
        self.assertFalse(core.backup_due())  # 0: by hand only
        core = self.make(days=3)
        self.assertTrue(core.backup_due())  # never made
        core.backup_run()
        self.assertFalse(core.backup_due())
        core.store.kv_set("backup.at", __import__("time").time() - 4 * 86400)
        self.assertTrue(core.backup_due())
        self.assertEqual(core.backup_status()["path"], str(core.store.kv_get("backup.path")))

    def test_one_that_failed_waits(self):
        """A folder that can't be written: every round read all the lists again."""
        import time
        core = self.make(days=3)
        BackupApi.asked = []
        with mock.patch.object(backup, "writable", side_effect=OSError("read-only")):
            self.assertFalse(core.backup_run()["ok"])
            self.assertEqual(BackupApi.asked, [])  # known before anything is asked
            self.assertFalse(core.backup_due())
            for times, hours in ((1, 1), (2, 2), (3, 4), (9, 24)):
                for ago, due in ((hours - 0.1, False), (hours + 0.1, True)):
                    core.store.kv_set("backup.failed",
                                      {"at": time.time() - ago * 3600, "times": times})
                    self.assertEqual(core.backup_due(), due, (times, ago))
        self.assertTrue(core.backup_run()["ok"])  # by hand: at once
        self.assertIsNone(core.store.kv_get("backup.failed"))

    def test_a_run_going_on_says_so(self):
        core = self.make()
        core._backup_running = True
        got = core.backup_run()
        self.assertTrue(got["busy"])
        self.assertFalse(core.backup_due())
        self.assertEqual(words.message(got), "A backup of the lists is going on already.")

    def test_in_the_background_for_the_menus(self):
        got = self.make().backup_start().result(timeout=30)
        self.assertTrue(got["ok"])
        text = words.message(got)
        self.assertIn(got["path"], text)
        self.assertIn("9 files", text)

    def test_the_token_stays_out_of_the_folder(self):
        got = self.make().backup_run()
        for f in Path(got["path"]).iterdir():
            self.assertNotIn("tok", f.read_text("utf-8").replace("token", ""), f.name)

    def test_command_line(self):
        self.make()  # the profile with its login, the lists on the fake server
        out = self.tmp / "cli"
        argv = ["--config", str(self.tmp / "c.toml"), "--data", str(self.tmp / "d"),
                "--backup", str(out)]
        with mock.patch("fedtail.core.app.Core",
                        lambda cfg, where, **kw: RealCore(cfg, where,
                                                                  api_class=BackupApi, **kw)), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as shown:
            code = main(argv)
        self.assertEqual(code, 0, shown.getvalue())
        self.assertEqual(len(list(out.iterdir())), 1)
        self.assertIn("following_accounts.csv", shown.getvalue())


if __name__ == "__main__":
    unittest.main()
