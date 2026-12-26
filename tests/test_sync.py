"""Sync between an account's devices (core/sync) and the fedtail-sync server."""

import io
import os
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

from fedtail.core import auth, config, paths
from fedtail.core.app import Core
from fedtail.core.sync import backends, crypto, engine
from fedtail.frontends import cli

from . import fakes
from .fakes import BOB, FakeApi, status
from .test_core import TmpDir

try:
    import cryptography  # noqa: F401
    HAVE_CRYPTO = True
except ImportError:
    HAVE_CRYPTO = False
need_crypto = unittest.skipUnless(HAVE_CRYPTO, "needs the cryptography package")


def server_file():
    """fedtail_sync.py of the fedtail-sync repository (a project of its own): where
    $FEDTAIL_SYNCSERVER says, else a checkout of it inside this one (CI puts it there) or
    beside it; None — not here (the tests against the real server are skipped)."""
    import os
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    for p in (os.environ.get("FEDTAIL_SYNCSERVER"), root / "fedtail-syncserver",
              root.parent / "fedtail-syncserver"):
        if p and (Path(p) / "fedtail_sync.py").exists():
            return Path(p) / "fedtail_sync.py"
    return None


def load_server():
    """The server's file as a module (outside fedtail's package)."""
    import importlib.util
    path = server_file()
    spec = importlib.util.spec_from_file_location("fedtail_sync", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@need_crypto
class CryptoTest(unittest.TestCase):
    def test_sealed_opens_only_with_its_key(self):
        key, other = crypto.new_key(), crypto.new_key()
        blob = crypto.seal(key, {"ops": [{"r": ["1", "2"]}]})
        self.assertEqual(crypto.unseal(key, blob), {"ops": [{"r": ["1", "2"]}]})
        self.assertEqual(crypto.blob_key_id(blob), crypto.key_id(key))
        self.assertNotIn(b'"r"', blob)  # nothing readable inside
        with self.assertRaises(crypto.BadBlob):
            crypto.unseal(other, blob)
        broken = blob[:-1] + bytes([blob[-1] ^ 1])
        with self.assertRaises(crypto.BadBlob):
            crypto.unseal(key, broken)
        with self.assertRaises(crypto.BadBlob):
            crypto.blob_key_id(b"hello")

    def test_key_text_survives_a_person(self):
        key = crypto.new_key()
        text = crypto.key_text(key)
        self.assertEqual(crypto.key_from_text(text), key)
        self.assertEqual(crypto.key_from_text(" " + text.lower().replace("-", " ") + "\n"), key)
        with self.assertRaises(ValueError):
            crypto.key_from_text("not a key")
        with self.assertRaises(ValueError):
            crypto.key_from_text(text[:-4])


class Devices(TmpDir):
    """Two devices of one account (same fake server), meeting in a folder."""

    def device(self, name, world, **sync):
        FakeApi.world = world
        user = {"feed": {"first_run_mark_read": False}, "ui": {"language": "en"},
                "sync": {"folder": str(self.tmp / "meet"), **sync}}
        cfg, _ = config.validate(user)
        p = paths.resolve(name, config=str(self.tmp / f"{name}.toml"),
                          data=str(self.tmp / name))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        core = Core(cfg, p, api_class=FakeApi)
        core._origin_json = lambda url: None
        core.events_seen = []
        core.events.on("*", lambda name, payload: core.events_seen.append((name, payload)))
        self.addCleanup(core.shutdown)
        core.connect().result()
        return core

    def setUp(self):
        super().setUp()
        from fedtail import i18n
        was = i18n.current_language()
        i18n.setup("en")  # the texts checked below are the English ones
        self.addCleanup(i18n.setup, was)
        (self.tmp / "meet").mkdir()
        self.world = fakes.World()
        self.desk = self.device("desk", self.world)
        self.phone = self.device("phone", self.world)


@need_crypto
class FolderSyncTest(Devices):
    def test_read_marks_travel(self):
        self.desk.mark_read(["101", "102"])
        self.assertEqual(self.desk.sync_now(), (1, 0))
        self.assertIsNotNone(self.phone.sync_join(self.desk.sync_key()))
        self.assertEqual(self.phone.sync_now(), (0, 2))
        self.assertEqual(self.phone.store.read_set(["101", "102", "103"]), {"101", "102"})
        self.assertIn(("read_changed", ["101", "102"]),
                      [(n, sorted(p)) for n, p in self.phone.events_seen if n == "read_changed"])
        # and back
        self.phone.mark_read(["103"])
        self.phone.sync_now()
        self.desk.sync_now()
        self.assertEqual(self.desk.store.read_set(["103"]), {"103"})

    def test_an_old_journal_put_back_undoes_nothing(self):
        """Whoever keeps the folder can hand the same blobs out again, or yesterday's in
        place of today's: sealed by our key all of them, so the seal says nothing. What
        was done since stays done, nothing is done twice."""
        import shutil
        meet, old = self.tmp / "meet", self.tmp / "old"
        self.desk.mark_read(["1"])
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        shutil.copytree(meet, old)
        self.desk.mark_read(["2"])
        self.desk.sync_now()
        self.phone.sync_now()
        self.phone.mark_read(["3"])
        self.phone.sync_now()
        self.desk.sync_now()
        shutil.rmtree(meet)
        shutil.copytree(old, meet)
        for core in (self.desk, self.phone, self.desk, self.phone):
            before = len([1 for n, _p in core.events_seen if n == "read_changed"])
            core.sync_now()
            self.assertEqual(core.store.read_set(["1", "2", "3"]), {"1", "2", "3"})
            self.assertEqual(len([1 for n, _p in core.events_seen if n == "read_changed"]),
                             before)

    def test_own_marks_dont_come_back_and_automatic_ones_stay_home(self):
        self.desk.store.mark_read(["900"])  # fedtail's own (first run, older history)
        self.desk.mark_read(["901"])
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.assertEqual(self.phone.store.read_set(["900", "901"]), {"901"})
        self.assertEqual(self.desk.sync_now(), (0, 0))  # its own journal isn't news to it

    def test_a_device_without_the_key_waits_for_it(self):
        self.desk.mark_read(["1"])
        self.desk.sync_now()
        self.assertIsNone(self.phone.sync_now())  # someone's journal is there: no new key
        self.assertIn("≡ → Sync", self.phone.sync_status()["last"]["error"])
        self.assertTrue(any(n == "error" for n, _ in self.phone.events_seen))
        self.assertIsNone(self.phone.sync_key())

    def test_another_key_is_told_not_merged(self):
        self.desk.mark_read(["1"])
        self.desk.sync_now()
        self.phone.sync_join(crypto.key_text(crypto.new_key()))  # the wrong one
        self.assertEqual(self.phone.sync_now(), (0, 0))
        self.assertEqual(self.phone.store.read_set(["1"]), set())
        self.assertIn("≡ → Sync", self.phone.sync_status()["last"]["error"])
        self.assertTrue(self.phone.sync_status()["key"])

    def test_thread_states_newest_wins(self):
        root = self.world.add(status("500", fakes.ME, minute=1))
        self.world.add(status("501", BOB, reply_to="500", reply_acc="ME", minute=2))
        self.desk.subscribe(root).result()
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.assertTrue(self.phone.subscribed(root))
        self.phone.unsubscribe(root).result()  # left there later
        self.phone.sync_now()
        self.desk.sync_now()
        self.assertFalse(self.desk.subscribed(root))
        # a stale "sub" from long ago changes nothing
        self.assertFalse(self.desk.store.sync_newer("t:500", 1, "zz", "sub"))

    def test_the_thread_sends_by_itself_and_at_exit(self):
        import time
        self.desk.mark_read(["5"])
        self.desk.sync.start()
        deadline = time.monotonic() + 5
        while self.desk.store.sync_pending_count() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(self.desk.store.sync_pending_count(), 0)
        self.desk.mark_read(["6"])
        self.desk.sync.stop()  # its last round sends what came just now
        self.assertEqual(self.desk.store.sync_pending_count(), 0)

    def test_the_phone_back_in_sight_syncs_at_once(self):
        """25.11: the app out of sight and back: the poller resumed at once, sync waited
        its minute — the desktop's reading showed late."""
        from unittest import mock
        with mock.patch.object(self.phone.sync, "wake") as wake, \
                mock.patch.object(self.phone, "poll_now"):
            self.phone.pause_polling(True)
            wake.assert_not_called()
            self.phone.pause_polling(False)
            wake.assert_called_once_with()

    def test_the_phone_put_away_sends_what_was_read_at_once(self):
        """25.11: read on the phone, the phone put away at once — frozen before the
        debounce was over, its marks stayed on it, and the office's desktop showed the
        posts unread again. Going out of sight sends them right then."""
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.phone.mark_read(["42"])
        self.assertTrue(self.phone.store.sync_pending_count())
        self.phone.pause_polling(True)
        self.phone.bg.submit(lambda: None).result()
        deadline = time.monotonic() + 5
        while self.phone.store.sync_pending_count() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.phone.store.sync_pending_count(), 0)
        self.desk.sync_now()
        self.assertEqual(self.desk.store.read_set(["42"]), {"42"})

    def test_nothing_recorded_when_not_wanted(self):
        core = self.device("quiet", self.world, read=False)
        core.mark_read(["7"])
        self.assertEqual(core.store.sync_pending_count(), 0)

    def test_list_order_and_saved_tag_lanes_travel(self):
        for core in (self.desk, self.phone):  # the same account: the same lists
            core._apply_lists([{"id": "L1", "title": "one", "exclusive": False},
                               {"id": "L2", "title": "two", "exclusive": False},
                               {"id": "L3", "title": "three", "exclusive": False}], {})
        self.desk.move_list("L3", -1)
        self.desk.move_list("L3", -1)
        self.desk.save_tag_group({"any": ["tbilisi", "georgia"]}, "Georgia").result()
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.events_seen.clear()
        self.phone.sync_now()
        self.assertEqual([x["id"] for x in self.phone.lists], ["L3", "L1", "L2"])
        self.assertEqual([g["name"] for g in self.phone.tag_groups if g["saved"]], ["Georgia"])
        self.assertTrue(any(n == "lists_changed" for n, _ in self.phone.events_seen))
        # moved on the phone later: the desk follows; nothing comes back as an echo
        self.phone.move_list("L2", -1)
        self.phone.sync_now()
        self.desk.sync_now()
        self.assertEqual([x["id"] for x in self.desk.lists], ["L3", "L2", "L1"])
        self.assertEqual(self.desk.store.sync_pending_count(), 0)
        # an old order from long ago changes nothing; a strange shape is not taken
        self.assertFalse(self.desk.store.sync_newer("k:list_order", 1, "zz", "[]"))
        self.assertEqual(self.desk.sync.apply(
            {"d": "zz", "ops": [{"k": "list_order", "v": "L1", "at": 2 ** 50}]}), 0)
        self.assertEqual([x["id"] for x in self.desk.lists], ["L3", "L2", "L1"])

    def test_lanes_stay_home_when_not_wanted(self):
        core = self.device("quiet", self.world, lanes=False)
        core._apply_lists([{"id": "L1", "title": "a", "exclusive": False},
                           {"id": "L2", "title": "b", "exclusive": False}], {})
        core.move_list("L2", -1)
        self.assertEqual(core.store.sync_pending_count(), 0)

    def test_drafts_travel_without_their_pictures_and_go_when_sent(self):
        self.desk.save_draft("reply:77", {"text": "half a thought", "cw": "", "media":
                                          [["/home/me/cat.jpg", "a cat"]],
                                          "visibility": "public"})
        self.desk.save_draft("reply:77", {"text": "a whole thought", "cw": "", "media":
                                          [["/home/me/cat.jpg", "a cat"]],
                                          "visibility": "public"})
        self.desk.save_draft("new", {"text": "", "cw": "", "media": [["/x.png", ""]]})
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.store.save_draft("reply:77", {"text": "old", "media": [["/sd/dog.jpg", ""]]})
        self.phone.sync_now()
        got = self.phone.get_draft("reply:77")
        self.assertEqual(got["text"], "a whole thought")  # the last version only
        self.assertEqual(got["media"], [["/sd/dog.jpg", ""]])  # its own pictures stay
        self.assertIsNone(self.phone.get_draft("new"))  # pictures only: nothing to carry
        self.assertTrue(any(n == "drafts_changed" for n, _ in self.phone.events_seen))
        self.phone.delete_draft("reply:77")  # sent from the phone
        self.phone.sync_now()
        self.desk.sync_now()
        self.assertIsNone(self.desk.get_draft("reply:77"))

    def test_a_drafts_pictures_travel_once_and_go_when_sent(self):
        cat = self.tmp / "cat.png"
        cat.write_bytes(b"\x89PNG picture of a cat" * 50)
        huge = self.tmp / "huge.jpg"
        huge.write_bytes(b"x" * (backends.FOLDER_MEDIA_KB * 1024 + 1))
        draft = {"text": "look", "cw": "", "visibility": "public",
                 "media": [[str(cat), "a cat", [0.1, -0.2]], [str(huge), "too big"],
                           [str(self.tmp / "gone.png"), ""]]}
        self.desk.save_draft("new", draft)
        self.desk.sync_now()
        self.desk.save_draft("new", {**draft, "text": "look at it"})  # saved again
        self.desk.sync_now()
        store = self.tmp / "meet" / "media"
        self.assertEqual(len(list(store.iterdir())), 1)  # the cat, once; sealed
        # sealed: none of the picture's words (not "cat": three bytes turn up by chance in
        # a kilobyte of ciphertext now and then — CI, 08.12)
        self.assertNotIn(b"picture of a cat", next(store.iterdir()).read_bytes())
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        got = self.phone.get_draft("new")
        self.assertEqual(got["text"], "look at it")
        (path, desc, focus), = got["media"]  # the one that could travel
        self.assertEqual((desc, focus), ("a cat", [0.1, -0.2]))
        self.assertEqual(Path(path).read_bytes(), cat.read_bytes())
        self.assertEqual(Path(path).parent, engine.media_dir(self.phone.paths))
        # sent from the phone: gone everywhere, its picture off the store and the phone
        self.phone.delete_draft("new")
        self.phone.sync_now()
        self.assertEqual(list(store.iterdir()), [])
        self.assertFalse(Path(path).exists())
        self.desk.sync_now()
        self.assertIsNone(self.desk.get_draft("new"))
        self.assertTrue(cat.exists())  # the desk's own file is never touched

    def test_a_picture_the_store_lost_is_done_without(self):
        cat = self.tmp / "cat.png"
        cat.write_bytes(b"picture")
        self.desk.save_draft("new", {"text": "x", "media": [[str(cat), ""]]})
        self.desk.sync_now()
        for f in (self.tmp / "meet" / "media").iterdir():
            f.unlink()  # dropped by the store (it keeps the least used)
        self.phone.sync_join(self.desk.sync_key())
        self.phone.store.save_draft("new", {"text": "old", "media": [["/sd/dog.jpg", ""]]})
        self.phone.sync_now()
        got = self.phone.get_draft("new")
        self.assertEqual(got["text"], "x")
        self.assertEqual(got["media"], [["/sd/dog.jpg", ""]])  # nothing fetched: its own

    def test_a_device_joining_later_gets_the_state(self):
        """What was arranged and read before the other device came goes to it too — not
        only what changes after (28.10: lists in another order, read posts unread)."""
        self.desk.store.kv_set("list_order", ["L2", "L1"])
        self.desk.mark_read(["101"])
        self.desk.store.put_items("home", [("101", status("101", BOB), ""),
                                           ("102", status("102", BOB), ""),
                                           ("103", status("103", BOB), "")])
        # read by hand before sync was there: no op recorded, but the user's
        self.desk.store.mark_read(["102"], shared=True)
        self.desk.store.mark_read(["103"])  # fedtail's own (the first run): stays home
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.assertEqual(self.phone.store.kv_get("list_order"), ["L2", "L1"])
        self.assertEqual(self.phone.store.read_set(["101", "102", "103"]), {"101", "102"})
        sent = self.desk.store.sync_pending_count()
        self.desk.sync_now()  # once per key, not every round
        self.assertEqual(self.desk.store.sync_pending_count(), sent)

    def test_a_new_device_doesnt_read_the_old_ones_lanes(self):
        """A phone's first run marks everything it fetched read; its snapshot (and its
        packed journal) carries the user's marks only — or the desktop's unread lanes
        went read the moment the phone joined (31.10)."""
        posts = [(i, status(i, BOB), "") for i in ("201", "202", "203")]
        self.desk.store.put_items("home", posts)
        self.desk.sync_now()
        self.phone.store.put_items("home", posts)
        self.phone.store.mark_read(["201", "202", "203"])  # the phone's first run
        self.phone.mark_read(["203"])                       # read there by hand
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.desk.sync_now()
        self.assertEqual(self.desk.store.read_set(["201", "202", "203"]), {"203"})
        self.assertEqual(self.phone.sync.state_ops()[-1:], [{"r": ["203"]}])  # packed so too
        # what came from the desk travels on in the phone's own snapshot
        self.desk.mark_read(["201"])
        self.desk.sync_now()
        self.phone.sync_now()
        self.assertEqual(sorted(self.phone.store.recent_read(10)), ["201", "203"])

    def test_a_copied_profile_is_a_device_of_its_own(self):
        """state.db copied to another computer carries the device id: there it gets one
        of its own, or the two would skip each other's journal as their own."""
        from unittest import mock
        self.desk.mark_read(["101"])
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.store.kv_set("sync.device", self.desk.sync.device)  # as if copied
        self.phone.store.kv_set("sync.device_at", self.desk.store.kv_get("sync.device_at"))
        with mock.patch("platform.node", lambda: "another-computer"):
            again = engine.Sync(self.phone)
        self.assertNotEqual(again.device, self.desk.sync.device)
        self.phone.sync = again
        self.phone.sync_now()
        self.assertEqual(self.phone.store.read_set(["101"]), {"101"})
        self.assertEqual(engine.Sync(self.desk).device, self.desk.sync.device)  # at home: kept
        # an id of an older fedtail (no place recorded): made anew once, then kept
        self.desk.store.kv_set("sync.device_at", None)
        fresh = engine.Sync(self.desk).device
        self.assertNotEqual(fresh, self.desk.sync.device)
        self.assertEqual(engine.Sync(self.desk).device, fresh)

    def test_events_seen_here_are_seen_there(self):
        for core in (self.desk, self.phone):
            core.store.activity_put([
                {"id": f"n{i}", "type": "favourite", "account": BOB,
                 "created_at": f"2099-10-14T10:0{i}:00.000Z", "status": None}
                for i in range(1, 4)])
        self.desk.mark_activity_seen()
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.assertNotEqual(self.phone.activity_seen_mark(), self.desk.activity_seen_mark())
        self.phone.sync_now()
        self.assertEqual(self.phone.activity_seen_mark(), self.desk.activity_seen_mark())
        self.assertIn("activity_seen", [n for n, _p in self.phone.events_seen])
        # never back: an older mark from elsewhere changes nothing
        self.phone.sync.apply({"d": "x", "ops": [{"as": "0"}]})
        self.assertEqual(self.phone.activity_seen_mark(), self.desk.activity_seen_mark())

    def test_dismissed_activity_goes_everywhere(self):
        for core in (self.desk, self.phone):
            core.store.activity_put([
                {"id": "n1", "type": "favourite", "created_at": "2026-10-01T10:00:00Z",
                 "account": {"id": "9", "acct": "bob"}},
                {"id": "n2", "type": "favourite", "created_at": "2026-10-01T11:00:00Z",
                 "account": {"id": "9", "acct": "bob"}}])
        self.desk.dismiss_activity("n1").result()
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.events_seen.clear()
        self.phone.sync_now()
        left = [e["id"] for e in self.phone.activity_entries()
                if e.get("type") != "fedtail.device"]  # its own "joined sync" aside
        self.assertEqual(left, ["n2"])
        self.assertIn("n1", self.phone.store.kv_get("activity_hidden"))
        self.assertTrue(any(n == "activity_updated" for n, _ in self.phone.events_seen))

    def test_pinned_tiles_travel(self):
        self.desk.set_pinned_tiles(["home", "mentions", "list:L1"])
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.assertEqual(self.phone.pinned_tiles(), ["home", "mentions", "list:L1"])
        self.assertIn(("tiles_changed", ["home", "mentions", "list:L1"]),
                      self.phone.events_seen)

    def test_each_switch_keeps_its_thing_home(self):
        core = self.device("quiet", self.world, drafts=False, activity=False, tiles=False)
        core.save_draft("new", {"text": "x"})
        core.set_pinned_tiles(["home"])
        core.sync._flush_drafts()
        self.assertEqual(core.store.sync_pending_count(), 0)

    def test_a_journal_is_packed_and_a_late_device_gets_the_same(self):
        """Each device packs its own journal once it outgrows a snapshot of it: the old
        files go, a device that comes later reads the snapshot — the same state, and a
        value another device set keeps its time and its device."""
        from unittest import mock
        root = self.world.add(status("500", fakes.ME, minute=1))
        self.desk.subscribe(root).result()
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.phone.unsubscribe(root).result()  # the phone's, later: newer than the desk's
        self.phone.sync_now()
        self.desk.store.put_items("home", [(f"{i}", status(f"{i}", BOB), "")
                                           for i in range(30)])
        for i in range(30):  # a long life of reading on the desk: many small rounds
            self.desk.mark_read([f"{i}"])
            self.desk.sync_now()
        self.desk.store.kv_set("list_order", ["L2", "L1"])
        self.desk.sync.record_setting("list_order")
        self.desk.sync_now()
        mine = self.tmp / "meet" / self.desk.sync.device
        self.assertGreater(len(list(mine.iterdir())), 30)
        with mock.patch.object(engine, "COMPACT_BYTES", 1):
            self.desk.sync_now()
        files = sorted(mine.iterdir())
        self.assertEqual(len(files), 1)  # 30-odd files → one snapshot
        self.assertLess(int(self.desk.store.kv_get("sync.mine_bytes")), 4096)
        with mock.patch.object(engine, "COMPACT_BYTES", 1):
            self.desk.sync_now()  # nothing new to pack: the snapshot stays as it is
        self.assertEqual(sorted(mine.iterdir()), files)
        late = self.device("late", self.world)
        late.sync_join(self.desk.sync_key())
        late.sync_now()
        self.assertEqual(late.store.read_set([str(i) for i in range(30)]),
                         {str(i) for i in range(30)})
        self.assertEqual(late.store.kv_get("list_order"), ["L2", "L1"])
        self.assertFalse(late.subscribed(root))  # the phone's leaving, not the desk's sub
        self.assertEqual(late.store.sync_lww_rows()[-1][2], self.phone.sync.device)
        # the phone, which read the old files already, takes the snapshot as nothing new
        self.phone.sync_now()
        self.assertFalse(self.phone.subscribed(root))

    def test_a_packed_journal_keeps_the_read_marks_of_older_posts(self):
        """25.11: a snapshot carried only the read marks of the newest 5000 posts the
        packing device kept (a week of reading): a device that came after the packing
        saw hundreds of posts unread, read long ago elsewhere. Now every mark goes —
        a post the packing device no longer keeps too."""
        from unittest import mock
        self.desk.store.put_items("home", [(f"{i}", status(f"{i}", BOB, minute=i), "")
                                           for i in range(1, 30)])
        self.desk.sync_now()
        for i in range(1, 30):
            self.desk.mark_read([f"{i}"])
            self.desk.sync_now()
        self.desk.store.mark_read(["gone"], shared=True)  # from another device, not kept
        mine = self.tmp / "meet" / self.desk.sync.device
        self.assertGreater(len(list(mine.iterdir())), 20)
        with mock.patch.object(engine, "COMPACT_BYTES", 1), \
                mock.patch.object(engine.Sync, "SNAPSHOT_READ", 1000):
            self.desk.sync_now()
        self.assertEqual(len(list(mine.iterdir())), 1)
        late = self.device("late", self.world)
        late.sync_join(self.desk.sync_key())
        late.sync_now()
        ids = [str(i) for i in range(1, 30)] + ["gone"]
        self.assertEqual(late.store.read_set(ids), set(ids))

    def test_a_device_sends_what_it_knows_again_after_the_update(self):
        """The marks the old snapshots lost come back: a device whose snapshot went out
        from an older fedtail (no version in its mark) sends its own once more — what
        it has only from a device that packed them away too."""
        self.desk.sync_now()
        mark = self.desk.store.kv_get("sync.snapshot")
        self.desk.store.mark_read(["7"], shared=True)  # got from a device, packed away since
        self.desk.store.kv_set("sync.snapshot", mark.rsplit(" v", 1)[0])  # 0.24.0's
        self.desk.sync_now()
        self.assertEqual(self.desk.store.kv_get("sync.snapshot"), mark)
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.assertEqual(self.phone.store.read_set(["7"]), {"7"})

    def test_settings_of_before_the_sync_end_up_the_same(self):
        """Two devices, each with its own order of lists from before sync was turned on:
        they took each other's and stayed apart for ever."""
        self.desk.store.kv_set("list_order", ["L1", "L2"])
        self.phone.store.kv_set("list_order", ["L2", "L1"])
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        for _ in range(2):
            self.phone.sync_now()
            self.desk.sync_now()
        won = max((self.desk, ["L1", "L2"]), (self.phone, ["L2", "L1"]),
                  key=lambda x: x[0].sync.device)[1]
        self.assertEqual(self.desk.store.kv_get("list_order"), won)
        self.assertEqual(self.phone.store.kv_get("list_order"), won)

    def test_settings_swapped_by_an_older_fedtail_come_together(self):
        """…and those it had set apart already: each holds the other's, stamped 0."""
        import json
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        for one, other, order in ((self.desk, self.phone, ["L1"]),
                                  (self.phone, self.desk, ["L2"])):
            one.store.kv_set("list_order", order)
            one.store.sync_newer("k:list_order", 0, other.sync.device, json.dumps(order))
            mark = one.store.kv_get("sync.snapshot")
            one.store.kv_set("sync.snapshot", mark.rsplit(" v", 1)[0] + " v2")
        for _ in range(2):
            self.phone.sync_now()
            self.desk.sync_now()
        self.assertEqual(self.desk.store.kv_get("list_order"),
                         self.phone.store.kv_get("list_order"))

    def test_a_packed_journal_keeps_the_settings_and_the_password(self):
        """What was set before sync was on, and the key under a password, went with the
        old files when the journal was packed: a new device got neither."""
        from unittest import mock
        self.desk.store.kv_set("list_order", ["L2", "L1"])
        self.desk.sync_now()
        self.desk.sync_put_escrow("correct horse battery")
        for i in range(30):
            self.desk.mark_read([f"{i}"])
            self.desk.sync_now()
        mine = self.tmp / "meet" / self.desk.sync.device
        for _ in range(2):  # packed twice: kept each time
            with mock.patch.object(engine, "COMPACT_BYTES", 1), \
                    mock.patch.object(engine, "COMPACT_GAIN", 0):
                self.desk.sync_now()
        self.assertEqual(len(list(mine.iterdir())), 2)  # the snapshot, the key
        late = self.device("late", self.world)
        self.assertEqual(late.sync_take_escrow("correct horse battery"),
                         self.desk.sync_status()["key"])
        late.sync_now()
        self.assertEqual(late.store.kv_get("list_order"), ["L2", "L1"])

    def test_another_device_s_password_is_not_put_back(self):
        """The phone's password came after the desk's: the desk, packing, lets its own go."""
        from unittest import mock
        self.desk.sync_now()
        self.desk.sync_put_escrow("correct horse battery")
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.phone.sync_put_escrow("another horse battery")
        self.phone.sync_now()
        self.desk.sync_now()
        with mock.patch.object(engine, "COMPACT_BYTES", 1), \
                mock.patch.object(engine, "COMPACT_GAIN", 0):
            self.desk.mark_read(["1"])
            self.desk.sync_now()
        mine = self.tmp / "meet" / self.desk.sync.device
        self.assertFalse([f for f in mine.iterdir() if crypto.is_escrow(f.read_bytes())])

    def test_a_snapshot_that_did_not_go_in_goes_the_next_time(self):
        """A full journal: this device's blobs are let go of to make room, and the network
        fails before the snapshot is in. It must go in later, whatever its size."""
        store = self.memory_store()
        self.snapshot_goes_in(store, ["full", "full", "net"], {"1", "2", "3"})

    def test_the_silent_device_s_marks_are_put_back(self):
        """Room was made by a silent device's blobs, and the network failed then: what it
        said was in no journal any more."""
        store = self.memory_store()
        self.snapshot_goes_in(store, ["full", "net"], {"1", "2", "3", "77"}, silent=True)

    @staticmethod
    def memory_store():
        class Store:  # a server's numbers, in memory
            where = "somewhere"

            def __init__(self):
                self.blobs, self.n, self.fail = [], 0, []

            def push(self, blob, device):
                if self.fail:
                    raise backends.BackendError(self.fail.pop(0), "no")
                self.n += 1
                self.blobs.append((self.n, device, blob))
                return self.n

            def pull(self, cursor, device):
                return [b for n, d, b in self.blobs if n > (cursor or 0) and d != device], \
                    self.n, False

            def scan(self, after):
                return [b for b in self.blobs if b[0] > after], self.n, False

            def can_compact(self):
                return True

            def compact(self, device, before):
                was = len(self.blobs)
                self.blobs = [b for b in self.blobs if b[1] != device or b[0] >= before]
                return was - len(self.blobs)

            def media_kb(self):
                return 0

        return Store()

    def snapshot_goes_in(self, store, fail, want, silent=False):
        from unittest import mock
        key = crypto.new_key()
        if silent:
            store.push(crypto.seal(key, {"v": 1, "d": "c" * 16, "at": 1000,
                                         "ops": [{"r": ["77"]}]}), "c" * 16)
        crypto.save_key(engine.key_path(self.desk.paths), key)
        with mock.patch.object(self.desk.sync, "backend", lambda key=None: store):
            self.desk.mark_read(["1", "2"])
            self.desk.sync_now()
            self.desk.mark_read(["3"])
            store.fail = list(fail)  # the batch, then the snapshot
            self.desk.sync_now()
            self.assertFalse([b for b in store.blobs if b[1] != self.desk.sync.device])
            self.desk.sync_now()
            n = len(store.blobs)
            self.desk.sync_now()
            self.assertEqual(len(store.blobs), n)  # once
        read = {i for _n, _d, b in store.blobs for op in crypto.unseal(key, b)["ops"]
                for i in op.get("r") or ()}
        self.assertEqual(read, want)

    def test_a_thread_followed_elsewhere_is_followed_when_the_server_answers(self):
        """The server of the account was out when another device's "follow" came: the
        thread was never followed here."""
        import requests
        root = self.world.add(status("500", fakes.ME, minute=1))
        gone = self.world.add(status("501", fakes.ME, minute=2))
        self.desk.subscribe(root).result()
        self.desk.subscribe(gone).result()
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        from unittest import mock
        with mock.patch.object(self.phone.api, "context",
                               side_effect=requests.ConnectionError("out")):
            self.phone.sync_now()
            self.assertFalse(self.phone.subscribed(root))
            self.phone.sync_now()  # still out: not given up
        self.phone.unsubscribe(gone).result()  # meanwhile, here: the newer word
        self.phone.sync_now()
        self.assertTrue(self.phone.subscribed(root))
        self.assertFalse(self.phone.subscribed(gone))
        self.assertFalse(self.phone.store.kv_get("sync.threads_todo"))

    def test_a_thread_gone_from_the_server_is_not_asked_for_ever(self):
        from unittest import mock

        from fedtail.core.proto import Error
        root = self.world.add(status("500", fakes.ME, minute=1))
        self.desk.subscribe(root).result()
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        with mock.patch.object(self.phone.api, "context", side_effect=Error(404, "gone")):
            self.phone.sync_now()
        self.assertFalse(self.phone.store.kv_get("sync.threads_todo"))

    def test_a_picture_taken_out_of_a_draft_goes_everywhere(self):
        """The picture was taken out on the desk, the words stayed: the phone kept its copy
        and would have posted it."""
        cat, dog = self.tmp / "cat.png", self.tmp / "dog.png"
        cat.write_bytes(b"picture of a cat")
        dog.write_bytes(b"picture of a dog")
        self.desk.save_draft("new", {"text": "look", "media": [[str(cat), ""], [str(dog), ""]]})
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        copies = [Path(m[0]) for m in self.phone.get_draft("new")["media"]]
        self.assertEqual(len(copies), 2)
        self.desk.save_draft("new", {"text": "look", "media": [[str(dog), ""]]})
        self.desk.sync_now()
        self.phone.sync_now()
        self.assertEqual([f.exists() for f in copies], [False, True])
        self.desk.save_draft("new", {"text": "look", "media": []})
        self.desk.sync_now()
        self.assertEqual(list((self.tmp / "meet" / "media").iterdir()), [])
        self.phone.sync_now()
        got = self.phone.get_draft("new")
        self.assertEqual((got["text"], got["media"]), ("look", []))
        self.assertFalse(copies[1].exists())
        self.assertTrue(cat.exists() and dog.exists())

    def test_a_picture_not_fetched_is_not_taken_for_one_taken_out(self):
        """The phone could not fetch the picture and changed the words: the picture stays
        in the store and with a third device that has it."""
        from unittest import mock
        cat = self.tmp / "cat.png"
        cat.write_bytes(b"picture of a cat")
        self.desk.save_draft("new", {"text": "look", "media": [[str(cat), ""]]})
        self.desk.sync_now()
        third = self.device("third", self.world)
        for d in (self.phone, third):
            d.sync_join(self.desk.sync_key())
        third.sync_now()
        with mock.patch.object(backends.FolderBackend, "media_get",
                               side_effect=backends.BackendError("net", "out")):
            self.phone.sync_now()
        self.phone.save_draft("new", {"text": "look here", "media": []})
        self.phone.sync_now()
        third.sync_now()
        got = third.get_draft("new")
        self.assertEqual(got["text"], "look here")
        self.assertEqual(len(got["media"]), 1)
        self.assertTrue(Path(got["media"][0][0]).exists())
        self.assertEqual(len(list((self.tmp / "meet" / "media").iterdir())), 1)

    def test_a_file_that_came_late_into_the_folder_is_read(self):
        """Syncthing brings files in any order: the second came after the third and was
        never read."""
        b = backends.FolderBackend(self.tmp / "meet")
        d, me = "aaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbb"
        for i in range(1, 5):
            b.push(f"blob{i}".encode(), d)
        folder = self.tmp / "meet" / d
        late = {n: folder / f"{n:012d}.fts" for n in (1, 3)}
        for f in late.values():
            f.rename(f.with_suffix(".away"))
        got, cur, _more = b.pull(None, me)
        self.assertEqual(got, [b"blob2", b"blob4"])
        import json
        cur = json.loads(json.dumps(cur))  # as the profile keeps it
        for n, f in late.items():
            f.with_suffix(".away").rename(f)
            got, cur, _more = b.pull(cur, me)
            self.assertEqual(got, [f"blob{n}".encode()])
        self.assertEqual(b.pull(cur, me)[0], [])
        # numbers gone for good (a journal packed) are waited for only so long
        for _ in range(3):
            b.push(b"x", d)
        b.compact(d, 7)
        _got, cur, _more = b.pull(cur, me)
        self.assertTrue(cur["gaps"][d])
        with unittest.mock.patch.object(backends, "GAP_DAYS", 0):
            _got, cur, _more = b.pull(cur, me)
        self.assertFalse(cur.get("gaps"))

    # ---- found by the audit of the repairs above (26.12) ---------------------------
    def three(self, *files):
        """The desk with a draft of these pictures (its own files), the phone and a third
        device joined, the third with the draft already. → (the third, the files)."""
        made = []
        for name, size in files:
            f = self.tmp / name
            f.write_bytes(name.encode() + b"x" * size)
            made.append(f)
        self.desk.save_draft("new", {"text": "x", "media": [[str(f), ""] for f in made]})
        self.desk.sync_now()
        third = self.device("third", self.world)
        for d in (self.phone, third):
            d.sync_join(self.desk.sync_key())
        third.sync_now()
        return third, made

    @staticmethod
    def pictures(core, key="new"):
        return [m[0] for m in core.get_draft(key)["media"]]

    def reword(self, core, text):
        core.save_draft("new", dict(core.get_draft("new"), text=text))
        core.sync_now()

    def test_a_picture_only_some_devices_have_stays_with_them(self):
        """One picture fetched, one not: the words changed there take neither from the
        others — nor does the next device's version."""
        third, files = self.three(("a.png", 9), ("b.png", 9))
        real, asked = backends.FolderBackend.media_get, []

        def once(tree, name):
            asked.append(name)
            if len(asked) > 1:
                raise backends.BackendError("net", "out")
            return real(tree, name)
        with unittest.mock.patch.object(backends.FolderBackend, "media_get", once):
            self.phone.sync_now()
        self.assertEqual(len(self.pictures(self.phone)), 1)
        self.reword(self.phone, "y")
        self.desk.sync_now()
        third.sync_now()
        self.assertEqual(self.pictures(self.desk), [str(f) for f in files])  # its own files
        self.assertEqual(len(self.pictures(third)), 2)
        self.reword(third, "z")
        self.assertEqual(len(list((self.tmp / "meet" / "media").iterdir())), 2)
        self.phone.sync_now()  # and the phone gets at last what it missed
        self.assertEqual(len(self.pictures(self.phone)), 2)

    def test_a_picture_too_big_to_travel_stays_where_it_is(self):
        with unittest.mock.patch.object(backends, "FOLDER_MEDIA_KB", 1):
            _third, files = self.three(("a.png", 9), ("big.mp4", 3000))
            self.phone.sync_now()
            self.reword(self.phone, "y")
            self.desk.sync_now()
            self.assertEqual(self.pictures(self.desk), [str(f) for f in files])
            # taken out on the phone, the small one goes from the desk's draft too
            self.phone.save_draft("new", {"text": "y", "media": []})
            self.phone.sync_now()
            self.desk.sync_now()
        self.assertEqual(self.pictures(self.desk), [str(files[1])])
        self.assertTrue(files[0].exists())  # the file itself is the user's

    def test_two_devices_that_got_no_picture_take_it_from_nobody(self):
        third, _files = self.three(("cat.png", 9))
        p2 = self.device("p2", self.world)
        p2.sync_join(self.desk.sync_key())
        with unittest.mock.patch.object(backends.FolderBackend, "media_get",
                                        side_effect=backends.BackendError("net", "out")):
            self.phone.sync_now()
            p2.sync_now()
            self.reword(self.phone, "y")
            p2.sync_now()
            self.reword(p2, "z")
        third.sync_now()
        self.assertEqual(third.get_draft("new")["text"], "z")
        self.assertEqual(len(self.pictures(third)), 1)
        self.assertEqual(len(list((self.tmp / "meet" / "media").iterdir())), 1)

    def test_a_version_of_an_older_fedtail_takes_no_picture(self):
        """It says nothing of the pictures it left out."""
        third, _files = self.three(("cat.png", 9))
        third.sync.apply({"d": "0" * 16, "ops": [
            {"dr": "new", "at": engine.now_ms() + 9, "v": {"text": "old", "cw": ""}}]})
        self.assertEqual(third.get_draft("new")["text"], "old")
        self.assertEqual(len(self.pictures(third)), 1)

    def test_a_device_away_learns_of_a_picture_taken_out_before(self):
        """The draft was sent, another begun under the same key: only the last is in the
        packed journal, and the old picture mustn't end up in it."""
        third, files = self.three(("cat.png", 9))
        self.desk.delete_draft("new")
        self.desk.sync_now()
        self.desk.save_draft("new", {"text": "another", "media": []})
        self.desk.sync_now()
        last = self.desk.store.sync_pending() or [
            v for k, _at, _d, v in self.desk.store.sync_lww_rows() if k == "d:new"]
        import json
        third.sync.apply({"d": self.desk.sync.device, "ops": [
            {"dr": "new", "at": engine.now_ms() + 9, "v": json.loads(last[0])}]})
        self.assertEqual(self.pictures(third), [])
        # put in again by hand, it travels again
        self.desk.save_draft("new", {"text": "another", "media": [[str(files[0]), ""]]})
        self.desk.sync_now()
        self.phone.sync_now()
        self.assertEqual(len(self.pictures(self.phone)), 1)

    def test_a_draft_set_aside_keeps_its_picture(self):
        """"New draft" on a device that has the picture as a copy: the draft's old key goes,
        the new one comes, in one round — the copy was wiped between."""
        third, _files = self.three(("cat.png", 9))
        key = third.shelve_draft("new", third.get_draft("new"))
        third.sync_now()
        self.assertTrue(all(Path(f).exists() for f in self.pictures(third, key)))
        self.phone.sync_now()
        self.assertEqual(len(self.pictures(self.phone, key)), 1)

    def test_a_picture_s_name_is_no_path(self):
        """A bad batch names a "picture" outside its folder: nothing there is touched."""
        self.desk.sync_now()
        s = self.desk.sync
        engine.media_dir(s.paths).mkdir(exist_ok=True)
        at = engine.now_ms()
        bad = ["../auth", "/x", "*", "", None, 5, ["a"], "a" * 32 + "\n"]
        for refs in ([{"ref": b, "ext": ".png"} for b in bad], [1, None, {}], 5, "x", {}):
            for v in ({"text": "x", "media_refs": refs, "media_out": bad},
                      {"text": "x", "media_refs": [], "media_out": refs},
                      {"text": "x", "media_out": {"../auth": at, "a" * 32: "x", "": None}},
                      None):
                at += 1
                s.apply({"d": "e" * 16, "ops": [{"dr": "new", "at": at, "v": v}]})
        self.desk.store.kv_set("sync.draft_media", {"new": ["../auth", "/x"]})  # kept before
        s.apply({"d": "e" * 16, "ops": [{"dr": "new", "at": at + 1, "v": None}]})
        self.assertTrue(s.paths.auth_file.exists())

    def test_a_name_from_another_device_reaches_no_store(self):
        self.desk.sync_now()
        key = crypto.load_key(engine.key_path(self.desk.paths))
        blob = crypto.seal(key, {"v": 1, "d": "e" * 16, "ops": [{"dr": "new", "at": 5, "v": {
            "text": "x", "media_refs": [{"ref": "../auth", "ext": ".png"}]}}]})
        backends.FolderBackend(self.tmp / "meet").push(blob, "e" * 16)
        self.assertEqual(self.desk.sync_now()[1], 1)
        self.assertEqual(self.desk.get_draft("new"), {"text": "x", "media": []})

    def test_a_picture_put_in_later_is_not_the_one_taken_out(self):
        """The desk posted a logo; the phone began another post with it, the desk one of
        words alone, a moment later: the phone's logo stays."""
        _third, files = self.three(("logo.png", 9))
        self.phone.sync_now()
        self.desk.delete_draft("new")
        self.desk.sync_now()
        self.phone.sync_now()
        again = self.tmp / "again.png"
        again.write_bytes(files[0].read_bytes())
        time.sleep(0.01)
        self.phone.save_draft("new", {"text": "phone", "media": [[str(again), ""]]})
        time.sleep(0.01)
        self.desk.save_draft("new", {"text": "desk, later", "media": []})
        self.phone.sync_now()
        self.desk.sync_now()
        self.phone.sync_now()
        self.assertEqual(self.phone.get_draft("new")["text"], "desk, later")
        self.assertEqual(self.pictures(self.phone), [str(again)])

    def test_pictures_taken_out_are_not_said_for_ever(self):
        s = self.desk.sync
        now = engine.now_ms()
        kept = s._pics_set("new", {}, {f"{i:032x}": now - i for i in range(300)} |
                           {"f" * 32: now - 40 * 86_400_000}, [])
        self.assertEqual(len(kept), s.PICS_OUT)
        self.assertIn("0" * 32, kept)  # the latest
        self.assertNotIn("f" * 32, kept)
        self.assertEqual(s._pics_set("new", {}, {"f" * 32: now - 40 * 86_400_000}, []), {})

    def test_a_draft_of_before_the_update_loses_its_picture_everywhere(self):
        """Synced by an older fedtail, which kept no note of the pictures: the note is made
        at the first start, for one's own files and for copies."""
        _third, files = self.three(("a.png", 9), ("b.png", 9))
        self.phone.sync_now()
        for c in (self.desk, self.phone):
            c.store.kv_set("sync.draft_pics", None)
            c.sync = engine.Sync(c)
        self.desk.save_draft("new", {"text": "x", "media": [[str(files[1]), ""]]})
        self.desk.sync_now()
        self.phone.sync_now()
        self.assertEqual(len(self.pictures(self.phone)), 1)
        self.phone.save_draft("new", {"text": "x", "media": []})
        self.phone.sync_now()
        self.desk.sync_now()
        self.assertEqual(self.pictures(self.desk), [])

    def no_pictures(self):
        return unittest.mock.patch.object(backends.FolderBackend, "media_get",
                                          side_effect=backends.BackendError("net", "out"))

    def test_a_picture_that_did_not_come_goes_with_its_draft(self):
        """"New draft", and a post that failed and came back, on a device that couldn't
        fetch the picture: the others still have it, a new device gets it."""
        self.three(("cat.png", 9))
        with self.no_pictures():
            self.phone.sync_now()
            key = self.phone.shelve_draft("new", self.phone.get_draft("new"))
            self.phone.sync_now()
        self.desk.sync_now()
        self.assertEqual(len(self.pictures(self.desk, key)), 1)
        with self.no_pictures():
            flight = self.phone.send_begins(key)
            self.phone.sync_now()
            err = RuntimeError("no")
            self.phone.send_ends(flight, err)
            self.phone.sync_now()
            self.assertEqual(self.phone.take_back(err.draft_key, key), key)
            self.phone.sync_now()
        self.desk.sync_now()
        self.assertEqual(len(self.pictures(self.desk, key)), 1)
        self.assertIsNone(self.desk.get_draft(err.draft_key))
        late = self.device("late", self.world)
        late.sync_join(self.desk.sync_key())
        late.sync_now()
        self.assertEqual(len(self.pictures(late, key)), 1)

    def test_the_picture_stays_when_a_round_comes_while_the_post_goes(self):
        """The words changed, "Send" at once, a round, a refusal: the old key, gone, took
        off the store the picture this device never had."""
        self.three(("cat.png", 9))
        store = self.tmp / "meet" / "media"
        with self.no_pictures():
            self.phone.sync_now()
            self.phone.save_draft("new", dict(self.phone.get_draft("new"), text="y"))
            flight = self.phone.send_begins("new")
            self.phone.sync_now()
            err = RuntimeError("no")
            self.phone.send_ends(flight, err)
            self.phone.sync_now()
            # opened from Drafts, not from its editor
            self.assertEqual(self.phone.take_draft(err.draft_key), "new")
            self.phone.sync_now()
        self.desk.sync_now()
        self.assertEqual(len(self.pictures(self.desk)), 1)
        self.assertEqual(len(list(store.iterdir())), 1)
        with self.no_pictures():  # and out at last: nothing of it stays on the store
            flight = self.phone.send_begins("new")
            self.phone.sync_now()
            self.phone.send_ends(flight)
            self.phone.sync_now()
        self.assertEqual(list(store.iterdir()), [])
        self.desk.sync_now()
        self.assertIsNone(self.desk.get_draft("new"))

    def test_a_draft_of_a_picture_too_big_wipes_no_words(self):
        """An old post's picture is remembered as taken out: that alone sent a version with
        no words over the ones being written on the phone."""
        _third, _files = self.three(("cat.png", 9))
        self.phone.sync_now()
        self.desk.delete_draft("new")
        self.desk.sync_now()
        self.phone.sync_now()
        self.phone.save_draft("new", {"text": "long words", "media": []})
        time.sleep(0.01)
        big = self.tmp / "big.mp4"
        big.write_bytes(b"x" * 3000)
        with unittest.mock.patch.object(backends, "FOLDER_MEDIA_KB", 1):
            self.desk.save_draft("new", {"text": "", "media": [[str(big), ""]]})
            for c in (self.phone, self.desk, self.phone):
                c.sync_now()
        self.assertEqual(self.phone.get_draft("new")["text"], "long words")

    def test_a_picture_not_sent_this_time_is_not_taken_out(self):
        third, files = self.three(("a.png", 9), ("b.png", 9))
        files[0].unlink()  # moved away meanwhile; the draft still names it
        self.reword(self.desk, "y")
        with unittest.mock.patch.object(backends.FolderBackend, "media_kb", return_value=0):
            self.reword(self.desk, "z")
        third.sync_now()
        self.assertEqual(third.get_draft("new")["text"], "z")
        self.assertEqual(len(self.pictures(third)), 2)

    def escrows(self):
        return [f for f in (self.tmp / "meet").glob("*/*.fts")
                if crypto.is_escrow(f.read_bytes())]

    def pack(self, *cores):
        for c in cores:
            with unittest.mock.patch.object(engine, "COMPACT_BYTES", 1), \
                    unittest.mock.patch.object(engine, "COMPACT_GAIN", 0):
                c.mark_read([str(time.monotonic_ns())])
                c.sync_now()

    def test_two_senders_at_once_lose_nothing(self):
        """The password set while a round sends, `fedtail sync now` beside the window: both
        saw one last number, and one file took the other's place."""
        root, me = self.tmp / "meet", "a" * 16
        one, two = backends.FolderBackend(root), backends.FolderBackend(root)
        self.assertEqual(one.push(b"first", me), 1)
        with unittest.mock.patch.object(two, "_numbers", return_value=[]):
            self.assertEqual(two.push(b"second", me), 2)
        with unittest.mock.patch.object(backends.os, "link", side_effect=PermissionError(1)), \
                unittest.mock.patch.object(two, "_numbers", return_value=[]):  # FAT, a share
            self.assertEqual(two.push(b"third", me), 3)
        self.assertEqual(one.pull(None, "b" * 16)[0], [b"first", b"second", b"third"])
        self.assertEqual(len(list((root / me).iterdir())), 3)  # nothing half-written left

    def test_a_picture_goes_to_the_new_place_and_back_to_one_that_dropped_it(self):
        pic = self.tmp / "cat.png"
        pic.write_bytes(b"cat" * 9)
        draft = {"text": "x", "media": [[str(pic), ""]]}
        self.desk.save_draft("new", draft)
        self.desk.sync_now()
        media = self.tmp / "meet" / "media"
        (name,) = [f.name for f in media.iterdir()]
        (media / name).unlink()  # a server short of room does so
        self.desk.save_draft("new", {**draft, "text": "xy"})
        self.desk.sync_now()
        self.assertEqual(list(media.iterdir()), [])  # not asked at every word…
        day = engine.now_ms() + 86_400_001
        with unittest.mock.patch.object(engine, "now_ms", return_value=day):
            self.desk.save_draft("new", {**draft, "text": "xyz"})
            self.desk.sync_now()
        self.assertEqual([f.name for f in media.iterdir()], [name])  # …but a day later
        (self.tmp / "other").mkdir()
        self.desk.cfg["sync"]["folder"] = str(self.tmp / "other")
        self.desk.save_draft("new", {**draft, "text": "elsewhere"})
        self.desk.sync_now()
        self.assertEqual([f.name for f in (self.tmp / "other" / "media").iterdir()], [name])

    def test_a_draft_gone_just_before_the_program_was_killed(self):
        """The post is out, its draft deleted, no round came: the other device kept the
        draft of a post that is out."""
        self.desk.save_draft("new", {"text": "words", "media": []})
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.assertTrue(self.phone.get_draft("new"))
        self.desk.delete_draft("new")
        self.desk.sync = engine.Sync(self.desk)  # started again
        self.desk.sync_now()
        self.phone.sync_now()
        self.assertIsNone(self.phone.get_draft("new"))
        self.assertIsNone(self.desk.store.kv_get("sync.drafts_dirty"))

    def test_a_folder_that_can_t_be_written_is_said(self):
        self.desk.sync_now()
        for what in ("write_bytes", "mkdir"):
            with self.subTest(what=what):
                self.desk.mark_read([what])
                with unittest.mock.patch.object(Path, what, side_effect=OSError(
                        28, "No space left on device")):
                    self.assertIsNone(self.desk.sync_now())
                self.assertIn("No space left", self.desk.sync_status()["last"]["error"])
                self.assertEqual(self.desk.store.sync_pending_count(), 1)
                self.assertEqual(self.desk.sync_now()[0], 1)
                self.assertFalse(self.desk.sync_status()["last"]["error"])

    def test_a_picture_put_in_again_after_the_other_took_it_out(self):
        pic = self.tmp / "cat.png"
        pic.write_bytes(b"cat" * 9)
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        for text, who, other, media in (("a", self.phone, self.desk, [[str(pic), ""]]),
                                        ("a", self.desk, self.phone, []),
                                        ("b", self.phone, self.desk, [[str(pic), ""]])):
            time.sleep(0.005)
            who.save_draft("new", {"text": text, "media": media})
            who.sync_now()
            other.sync_now()
        self.assertEqual(len(self.pictures(self.desk)), 1)

    def test_a_draft_is_saved_while_the_store_is_busy(self):
        """Saved as one types, in the window's thread: never waiting for the store."""
        busy, go = threading.Event(), threading.Event()

        def hold():
            with self.desk.store.lock:
                busy.set()
                go.wait(10)
        t = threading.Thread(target=hold)
        t.start()
        busy.wait(5)
        try:
            began = time.monotonic()
            self.desk.sync.record_draft("new")
            self.desk.sync.draft_moved("new", "new:1")
            self.assertLess(time.monotonic() - began, 2)
        finally:
            go.set()
            t.join()

    def test_one_bad_draft_stops_nothing(self):
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.desk.save_draft("bad", {"text": "x", "media": []})
        self.desk.save_draft("good", {"text": "y", "media": []})
        self.desk.save_draft("nul", {"text": "z", "media": [["/a\0b.png", ""]]})
        real = engine.Sync._draft_out

        def out(s, backend, key, dkey, *a):
            if dkey == "bad":
                raise RuntimeError("odd")
            return real(s, backend, key, dkey, *a)
        with unittest.mock.patch.object(engine.Sync, "_draft_out", out):
            for i in range(engine.Sync.DRAFT_TRIES):
                self.assertIn("bad", self.desk.sync._drafts)
                self.desk.mark_read([str(i)])
                with self.assertLogs("fedtail.core.sync.engine", "ERROR"):
                    self.assertTrue(self.desk.sync_now())
        self.assertEqual(self.desk.sync._drafts, {})  # let go of
        self.phone.sync_now()
        self.assertEqual(self.phone.get_draft("good")["text"], "y")
        self.assertEqual(self.phone.get_draft("nul")["text"], "z")
        self.assertEqual(self.phone.store.read_set(["0", "2"]), {"0", "2"})

    def test_two_processes_of_one_profile_are_no_new_store(self):
        """The window got a number, `fedtail sync now` the next one and said so first."""
        self.desk.mark_read(["1"])
        self.desk.sync_now()
        s = self.desk.sync
        mine, other = s.backend(), s.backend()
        real = mine.push

        def push(blob, device):
            n = real(blob, device)
            s._send(other, blob)
            return n
        mine.push = push
        self.assertEqual(s._send(mine, b"x"), s.store.kv_get("sync.mine_last")[2] - 1)
        self.assertFalse(s.store.kv_get("sync.snapshot_due"))
        s._send(other, b"y")
        self.assertFalse(s.store.kv_get("sync.snapshot_due"))

    def test_a_new_store_gets_the_password_when_the_network_is_back(self):
        import shutil
        self.desk.sync_now()
        self.desk.sync_put_escrow("correct horse battery")
        self.desk.sync_now()
        for f in (self.tmp / "meet").iterdir():
            shutil.rmtree(f)
        real, n = backends.LocalTree._write, []

        def write(tree, *a):
            n.append(1)
            if len(n) == 3:  # the batch, the snapshot — and out
                raise backends.BackendError("net", "out")
            return real(tree, *a)
        self.desk.mark_read(["1"])
        with unittest.mock.patch.object(backends.LocalTree, "_write", write):
            self.assertTrue(self.desk.sync_now())  # the round goes on past it
        self.assertEqual(self.escrows(), [])
        self.desk.sync_now()
        self.assertEqual(len(self.escrows()), 1)
        self.assertFalse(self.desk.store.kv_get("sync.anew"))

    def test_a_picture_that_never_goes_stops_nothing(self):
        """Into a store begun anew: the others' news come all the same, the password and
        the other picture are there, and it is not tried for ever."""
        import shutil
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.desk.sync_put_escrow("correct horse battery")
        media = []
        for n in "ab":
            (self.tmp / f"{n}.png").write_bytes(n.encode() * 50)
            media.append([str(self.tmp / f"{n}.png"), ""])
        self.desk.save_draft("new", {"text": "x", "media": media})
        self.desk.sync_now()
        self.phone.sync_now()
        for f in (self.tmp / "meet").iterdir():
            shutil.rmtree(f)
        key = crypto.load_key(engine.key_path(self.desk.paths))
        bad = crypto.media_name(key, b"a" * 50)
        real, puts = backends.FolderBackend.media_put, []

        def put(b, name, blob):
            puts.append(name)
            if name == bad:
                raise backends.BackendError("net", "timed out")
            return real(b, name, blob)
        for i in range(engine.Sync.ANEW_TRIES + 2):
            self.desk.mark_read([f"5{i}"])
            self.phone.mark_read([f"7{i}"])
            self.phone.sync_now()
            with unittest.mock.patch.object(backends.FolderBackend, "media_put", put):
                self.assertTrue(self.desk.sync_now())
        self.assertEqual(self.desk.store.read_set(["70", "71"]), {"70", "71"})
        self.assertEqual(puts.count(bad), engine.Sync.ANEW_TRIES)
        self.assertEqual(len(puts) - puts.count(bad), 1)
        self.assertEqual(len(self.escrows()), 1)

    def test_the_pictures_wait_for_a_store_that_can_t_say(self):
        """Begun anew, and the question of how big a picture may be got no answer."""
        import shutil
        pic = self.tmp / "cat.png"
        pic.write_bytes(b"cat" * 9)
        self.desk.save_draft("new", {"text": "x", "media": [[str(pic), ""]]})
        self.desk.sync_now()
        for f in (self.tmp / "meet").iterdir():
            shutil.rmtree(f)
        self.desk.mark_read(["1"])
        with unittest.mock.patch.object(backends.FolderBackend, "media_kb", return_value=0):
            self.desk.sync_now()
        self.assertFalse((self.tmp / "meet" / "media").exists())
        self.desk.sync_now()
        self.assertEqual(len(list((self.tmp / "meet" / "media").iterdir())), 1)
        self.assertFalse(self.desk.store.kv_get("sync.anew"))

    def test_a_draft_waits_for_cryptography(self):
        """The package is missing for days: nothing of the draft's fault, it goes later."""
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        pic = self.tmp / "cat.png"
        pic.write_bytes(b"cat" * 9)
        self.desk.save_draft("new", {"text": "x", "media": [[str(pic), ""]]})
        with unittest.mock.patch.object(crypto, "seal_media",
                                        side_effect=crypto.CryptoMissing("no")):
            for _ in range(engine.Sync.DRAFT_TRIES + 1):
                self.assertIsNone(self.desk.sync_now())
        self.desk.sync_now()
        self.phone.sync_now()
        self.assertEqual(self.phone.get_draft("new")["text"], "x")

    def test_a_server_s_places_are_shared(self):
        """Its numbers jump by themselves, others write between: no store come back."""
        self.desk.sync_now()
        s, kv = self.desk.sync, self.desk.store

        class Row:
            where = "w"

            def push(self, _blob, _device):
                return 10
        for k, v in (("sync.where", "w"), ("sync.cursor", 9), ("sync.snapshot_due", None),
                     ("sync.mine_last", ["w", s.device, 6, 9])):
            kv.kv_set(k, v)
        s._send(Row(), b"x")
        self.assertFalse(kv.kv_get("sync.snapshot_due"))

    def test_a_share_away_for_a_while(self):
        """Its mount point is there, empty: the marks went into it and were taken for
        sent."""
        import shutil
        meet = self.tmp / "meet"
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        for i in range(20):  # (far more files than the empty folder will get)
            self.desk.mark_read([str(i)])
            self.desk.sync_now()
        self.phone.sync_now()
        meet.rename(self.tmp / "nas")
        meet.mkdir()
        self.desk.mark_read(["77"])
        self.desk.sync_now()
        self.desk.sync_put_escrow("correct horse battery")
        self.desk.sync_now()
        shutil.rmtree(meet)
        (self.tmp / "nas").rename(meet)
        self.desk.mark_read(["78"])
        self.desk.sync_now()
        self.phone.sync_now()
        self.assertEqual(self.phone.store.read_set(["77", "78"]), {"77", "78"})
        self.assertEqual(len(self.escrows()), 1)

    def test_a_switch_turned_on_later_reads_what_was_passed_by(self):
        self.desk.mark_read(["5"])
        self.desk.sync_now()
        late = self.device("late", self.world, read=False)
        late.sync_join(self.desk.sync_key())
        late.sync_now()
        self.assertEqual(late.store.read_set(["5"]), set())
        late.cfg["sync"]["read"] = True
        late.sync = engine.Sync(late)
        late.sync_now()
        self.assertEqual(late.store.read_set(["5"]), {"5"})

    def test_a_half_written_file_of_a_killed_program_goes(self):
        root, me = self.tmp / "meet", "a" * 16
        b = backends.FolderBackend(root)
        b.push(b"one", me)
        old, new = root / me / ".000000000002.fts.1-1.part", root / me / ".x.part"
        for f in (old, new):
            f.write_bytes(b"ha")
        os.utime(old, (1, 1))
        stuck = root / me / ".y.part"
        stuck.symlink_to("nowhere")  # one that can't be looked at stops nothing
        backends.LocalTree._swept.clear()  # a day later
        self.assertEqual(b.push(b"two", me), 2)
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())  # being written, maybe

    def test_a_folder_emptied_is_begun_anew(self):
        """The numbers go from 1 again: the others took all of it for read already, and
        what was in the folder came back from nowhere."""
        import shutil
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        for i in range(5):
            self.desk.mark_read([str(i)])
            self.desk.sync_now()
        self.desk.sync_put_escrow("correct horse battery")
        self.phone.sync_now()
        for f in (self.tmp / "meet").iterdir():
            shutil.rmtree(f)
        self.desk.mark_read(["77"])
        self.desk.sync_now()
        self.phone.sync_now()
        self.assertEqual(self.phone.store.read_set(["77"]), {"77"})
        self.assertEqual(len(self.escrows()), 1)
        third = self.device("third", self.world)
        third.sync_join(self.desk.sync_key())
        third.sync_now()  # all of it is there again, not only what came since
        self.assertEqual(third.store.read_set(["0", "4", "77"]), {"0", "4", "77"})

    def test_of_two_passwords_the_newest_stays(self):
        """Set on both before either saw the other's: both packed, both let go of theirs."""
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.desk.sync_put_escrow("correct horse battery")
        self.phone.sync_put_escrow("another horse battery")
        for _ in range(2):
            self.desk.sync_now()
            self.phone.sync_now()
        self.pack(self.desk, self.phone, self.desk)
        self.assertEqual([f.parent.name for f in self.escrows()], [self.phone.sync.device])

    def test_a_password_of_another_key_counts_for_nothing(self):
        """The desk had a journal and a password of its own before it joined the phone's."""
        self.desk.sync_now()
        (self.tmp / "other").mkdir()
        self.phone.sync.cfg["folder"] = str(self.tmp / "other")
        self.phone.sync_now()
        self.phone.sync_put_escrow("phone horse battery")
        self.phone.sync_now()
        self.desk.sync_put_escrow("desk horse battery")
        self.desk.sync_now()
        self.desk.sync.cfg["folder"] = str(self.tmp / "other")
        self.desk.sync_join(self.phone.sync_key())
        self.desk.sync_now()
        self.phone.sync_now()
        self.pack(self.desk, self.phone)
        left = [f for f in (self.tmp / "other").glob("*/*.fts")
                if crypto.is_escrow(f.read_bytes())]
        self.assertEqual([f.parent.name for f in left], [self.phone.sync.device])

    def test_the_newest_password_opens_whatever_the_order(self):
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        for i, (old, new) in enumerate(((self.desk, self.phone), (self.phone, self.desk))):
            old.sync_put_escrow(f"old horse battery {i}")
            new.sync_put_escrow(f"new horse battery {i}")
            late = self.device(f"late{i}", self.world)
            with self.assertRaises(crypto.BadBlob):
                late.sync_take_escrow("nobody's horse battery")
            self.assertEqual(late.sync_take_escrow(f"new horse battery {i}"),
                             self.desk.sync_status()["key"])

    def test_a_password_seen_costs_no_journal(self):
        """A mistyped one either: the journal is looked through once, then only what is
        new; one that opens what was seen needs no network."""
        self.desk.sync_now()
        self.desk.sync_put_escrow("correct horse battery")
        for i in range(40):
            self.desk.mark_read([str(i)])
            self.desk.sync_now()
        read, real = [], backends.LocalTree.read

        def counted(tree, path):
            read.append(path)
            return real(tree, path)
        with unittest.mock.patch.object(backends.LocalTree, "read", counted):
            for _ in range(2):
                with self.assertRaises(crypto.BadBlob):
                    self.phone.sync_take_escrow("a wrong horse battery")
        self.assertEqual(len(read), len(set(read)))
        with unittest.mock.patch.object(backends.LocalTree, "ready",
                                        side_effect=backends.BackendError("net", "out")):
            with self.assertRaises(crypto.BadBlob):
                self.phone.sync_take_escrow("a wrong horse battery")
            self.assertEqual(self.phone.sync_take_escrow("correct horse battery"),
                             self.desk.sync_status()["key"])

    def test_ones_own_password_beside_another_s(self):
        """The key's file was lost: this device's own password brings it back."""
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.desk.sync_put_escrow("desk horse battery")
        self.phone.sync_put_escrow("phone horse battery")
        self.phone.sync_now()
        self.desk.sync_now()
        kid = self.desk.sync_status()["key"]
        engine.key_path(self.desk.paths).unlink()
        self.assertEqual(self.desk.sync_take_escrow("desk horse battery"), kid)

    def test_one_password_for_the_old_key_and_the_new(self):
        """The desk began a new key under the password the phone had put the old one: typed
        on the phone, it is the new key that is meant — come already or not yet."""
        for come in (True, False):
            with self.subTest(come=come):
                a, b = (self.device(f"{n}{come}", self.world,
                                    folder=str(self.tmp / f"meet{come}")) for n in "ab")
                (self.tmp / f"meet{come}").mkdir()
                a.sync_now()
                b.sync_join(a.sync_key())
                b.sync_now()
                b.sync_put_escrow("correct horse battery")
                engine.fresh_key(a)
                a.sync_put_escrow("correct horse battery")
                a.sync_now()
                if come:
                    b.sync_now()
                self.assertEqual(b.sync_take_escrow("correct horse battery"),
                                 a.sync_status()["key"])

    def test_the_password_typed_again_leaves_the_key_as_it_is(self):
        """The old key lies under the same password, and was read last."""
        self.desk.sync_now()
        old = crypto.load_key(engine.key_path(self.desk.paths))
        kid = engine.fresh_key(self.desk)
        self.desk.sync_put_escrow("correct horse battery")
        self.desk.sync._keep_escrow(crypto.escrow_seal(old, "correct horse battery"))
        self.assertEqual(self.desk.sync_take_escrow("correct horse battery"), kid)

    def test_ones_own_password_after_many_others(self):
        self.desk.sync_now()
        self.desk.sync_put_escrow("desk horse battery")
        kid = self.desk.sync_status()["key"]
        for i in range(engine.Sync.ESCROWS):
            self.desk.sync._keep_escrow(crypto.ESCROW + bytes([i]) * 80)
        engine.key_path(self.desk.paths).unlink()
        self.assertEqual(self.desk.sync_take_escrow("desk horse battery"), kid)

    def test_a_new_key_after_the_old_was_lost(self):
        """The key's file is gone and a new one begun: the old key under its password is
        neither put back by the packing nor opened here."""
        self.desk.sync_now()
        self.desk.sync_put_escrow("correct horse battery")
        engine.key_path(self.desk.paths).unlink()
        kid = engine.fresh_key(self.desk)
        with self.assertRaises(ValueError):
            self.desk.sync_take_escrow("correct horse battery")
        self.assertEqual(self.desk.sync_status()["key"], kid)
        self.pack(self.desk)
        self.assertEqual(self.escrows(), [])

    def test_a_key_let_go_of_is_not_put_back(self):
        """The desk's own password held the key it had before: packing doesn't bring that
        blob again, and a mark of another key says nothing of this one's."""
        self.desk.sync_now()
        self.desk.sync_put_escrow("correct horse battery")
        self.desk.sync_now()
        self.desk.sync_join(crypto.key_text(crypto.new_key()))
        self.pack(self.desk)
        self.assertEqual(self.escrows(), [])
        self.desk.sync.apply({"d": "e" * 16, "ops": [
            {"e": "0" * 32, "kid": "another", "at": 5}, {"e": "0" * 32, "at": 6}]})
        self.assertFalse([k for k, *_r in self.desk.store.sync_lww_rows()
                          if k == f"e:{self.desk.sync._kid()}"])

    def test_an_old_password_read_again_is_not_the_newest(self):
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.phone.sync_put_escrow("another horse battery")
        self.phone.sync_now()
        self.desk.sync_now()
        self.desk.sync_put_escrow("correct horse battery")
        self.desk.sync_now()
        self.phone.sync_now()
        self.desk.store.kv_set("sync.where", "the folder's old path")  # from its start again
        self.desk.sync_now()
        self.pack(self.desk, self.phone)
        self.assertEqual([f.parent.name for f in self.escrows()], [self.desk.sync.device])

    def test_a_password_put_by_an_older_fedtail_is_kept(self):
        self.desk.sync_now()
        self.desk.sync_put_escrow("correct horse battery")
        with self.desk.store._tx() as db:
            db.execute("DELETE FROM sync_lww WHERE key LIKE 'e:%'")
        self.desk.store.kv_set("sync.escrow_own", None)
        self.pack(self.desk, self.desk)
        self.assertEqual(len(self.escrows()), 1)

    def test_the_newest_file_first(self):
        """A new device, its folder still filling: hundreds of older files come later."""
        b, d, me = backends.FolderBackend(self.tmp / "meet"), "a" * 16, "b" * 16
        folder = self.tmp / "meet" / d
        folder.mkdir()

        def put(*numbers):
            for n in numbers:
                (folder / f"{n:012d}.fts").write_bytes(str(n).encode())
        put(501)
        _got, cur, _more = b.pull(None, me)
        put(*range(1, 501, 2))
        got, more = [], True
        while more:
            out, cur, more = b.pull(cur, me)
            got += out
        put(*range(2, 501, 2))
        more = True
        while more:
            out, cur, more = b.pull(cur, me)
            got += out
        self.assertEqual(sorted(map(int, got)), list(range(1, 501)))  # all, none twice
        self.assertNotIn("gaps", cur)

    def test_threads_turned_off_are_not_tried_again(self):
        root = self.world.add(status("500", fakes.ME, minute=1))
        s = self.phone.sync
        self.phone.store.sync_newer(f"t:{root}", 5, "x", "sub")
        s._thread_todo(root, "sub", 5)
        s.what.discard("threads")
        s._threads_again()
        self.assertFalse(self.phone.subscribed(root))
        self.assertFalse(self.phone.store.kv_get("sync.threads_todo"))

    def test_an_older_fedtail_s_setting_beats_nothing(self):
        self.desk.store.kv_set("list_order", ["mine"])
        self.desk.sync_now()
        self.desk.sync.apply({"d": "f" * 16, "ops": [
            {"k": "list_order", "v": ["old"], "at": 0}]})
        self.assertEqual(self.desk.store.kv_get("list_order"), ["mine"])

    def test_a_device_joining_beats_no_real_change(self):
        for low in (True, False):  # whichever id is the greater
            with self.subTest(low=low):
                a, b = (self.device(f"{n}{low}", self.world,
                                    folder=str(self.tmp / f"meet{low}")) for n in "ab")
                (self.tmp / f"meet{low}").mkdir()
                a.sync.device, b.sync.device = ("0" * 16, "f" * 16) if low else \
                    ("f" * 16, "0" * 16)
                a.store.kv_set("list_order", ["real"])
                a.sync.record_setting("list_order")
                a.sync_now()
                b.store.kv_set("list_order", ["before"])
                b.sync_join(a.sync_key())
                for _ in range(2):
                    b.sync_now()
                    a.sync_now()
                self.assertEqual([c.store.kv_get("list_order") for c in (a, b)],
                                 [["real"]] * 2)

    def test_folder_backend_pages_and_skips_its_own(self):
        b = backends.FolderBackend(self.tmp / "meet")
        for i in range(backends.PAGE + 5):
            b.push(f"blob{i}".encode(), "aaaaaaaaaaaaaaaa")
        b.push(b"mine", "bbbbbbbbbbbbbbbb")
        got, cur, more = b.pull(None, "bbbbbbbbbbbbbbbb")
        self.assertEqual((len(got), more), (backends.PAGE, True))
        got2, cur, more = b.pull(cur, "bbbbbbbbbbbbbbbb")
        self.assertEqual((len(got2), more), (5, False))
        self.assertNotIn(b"mine", got + got2)
        self.assertEqual(b.pull(cur, "bbbbbbbbbbbbbbbb")[0], [])


class SyncOffTest(TmpDir):
    def test_off_records_nothing_and_says_so(self):
        FakeApi.world = fakes.World()
        cfg, _ = config.validate({"ui": {"language": "en"}})
        p = paths.resolve("o", config=str(self.tmp / "o.toml"), data=str(self.tmp / "o"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        core = Core(cfg, p, api_class=FakeApi)
        self.addCleanup(core.shutdown)
        core.mark_read(["1"])
        self.assertIsNone(core.sync)
        self.assertEqual(core.store.sync_pending_count(), 0)
        out = io.StringIO()
        with self.assertRaises(SystemExit) as e:
            cli.run(core, ["sync", "status"], stream=out)
        self.assertIn("sync.url", str(e.exception.code))

    def test_off_without_an_address_and_the_old_switch_is_told(self):
        cfg, warns = config.validate({"sync": {"enabled": True, "backend": "server"}})
        self.assertFalse(engine.wanted(cfg))
        self.assertTrue(any("sync.enabled is gone" in w for w in warns))
        self.assertTrue(engine.wanted(config.validate(
            {"sync": {"url": "https://sync.example"}})[0]))
        self.assertTrue(engine.wanted(config.validate({"sync": {"folder": "~/meet"}})[0]))

    def test_the_old_what_list_becomes_switches(self):
        cfg, warns = config.validate({"sync": {"what": ["read"], "drafts": True}})
        self.assertEqual({k: cfg["sync"][k] for k in config.SYNC_WHAT},
                         {"read": True, "threads": False, "lanes": False, "drafts": True,
                          "activity": False, "tiles": False, "lane_rules": False,
                          "people": False, "nostr_key": False})
        self.assertTrue(any("sync.what is now" in w for w in warns))

    def test_config_is_checked(self):
        with self.assertRaises(config.ConfigError):
            config.validate({"sync": {"read": "yes"}})
        with self.assertRaises(config.ConfigError):
            config.validate({"sync": {"url": "http://sync.example"}})
        with self.assertRaises(config.ConfigError):
            config.validate({"sync": {"url": "https://sync.example", "folder": "~/meet"}})
        cfg, _ = config.validate({"sync": {"url": "https://sync.example"}})
        self.assertEqual(cfg["sync"]["interval_seconds"], 60)


class SyncLineTest(Devices):
    """The status bar's word and About's row (frontends/common/syncline.py)."""

    def test_off_waiting_done_and_trouble(self):
        from fedtail.frontends.common import about, syncline
        off = self.device("off", self.world, folder="")
        self.assertEqual(syncline.bar(off)[0], "⇅ off")
        self.assertIn("sync.url", syncline.bar(off)[1])
        self.assertIn("sync.url", dict(about.facts(off).rows)["Sync"])
        self.assertEqual(syncline.bar(self.desk)[0], "⇅ …")
        if HAVE_CRYPTO:
            self.desk.mark_read(["1"])
            self.desk.sync_now()
            text, tip = syncline.bar(self.desk)
            self.assertRegex(text, r"^⇅ \d\d:\d\d$")
            self.assertIn("sent 1", tip)
            self.assertTrue(any(n == "sync_changed" for n, _ in self.desk.events_seen))
            self.assertIsNone(self.phone.sync_now())  # no key here yet
            self.assertEqual(syncline.bar(self.phone)[0], "⇅ !")
            self.assertIn("≡ → Sync", syncline.bar(self.phone)[1])
        self.assertIn(str(self.tmp / "meet"), syncline.about(self.desk))


# ---- the client against the real server (its own tests are in its own repository) --------

@unittest.skipIf(server_file() is None, "the fedtail-syncserver repository isn't here "
                 "(clone it beside this one, or set FEDTAIL_SYNCSERVER)")
class ClientServerTest(TmpDir):
    """fedtail against the real fedtail-sync (its own repository): protocol 2 — the
    journal is the key's, made with an invite code."""

    def setUp(self):
        super().setUp()
        if server_file() is None:
            self.skipTest("fedtail-syncserver is not checked out here")
        syncserver = load_server()
        self.mod = syncserver
        self.app = syncserver.Server(
            {"db": str(self.tmp / "s.db"), "quota_mb": 1, "listen": "127.0.0.1:0",
             "max_blob_kb": 64})
        self.code = self.app.invite_add("tests")
        self.httpd = syncserver.make_http_server(self.app)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        t = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        t.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.addCleanup(self.app.db.close)

    @need_crypto
    def test_two_devices_through_the_server(self):
        key = crypto.new_key()
        b1 = backends.HttpBackend(self.url, key, self.code)
        b2 = backends.HttpBackend(self.url, key)  # the journal is there: no code needed
        with self.assertRaises(backends.BackendError) as e:
            b2.pull(None, "b" * 16)  # …but not yet: nobody made it
        self.assertEqual(e.exception.kind, "invite")
        b1.push(crypto.seal(key, {"d": "a", "ops": [{"r": ["9"]}]}), "a" * 16)
        got, cur, more = b2.pull(None, "b" * 16)
        self.assertEqual(crypto.unseal(key, got[0])["ops"], [{"r": ["9"]}])
        self.assertEqual((cur, more), (1, False))
        self.assertEqual(b1.pull(None, "a" * 16)[0], [])  # its own: skipped
        other = backends.HttpBackend(self.url, crypto.new_key(), "WRONG-CODE")
        with self.assertRaises(backends.BackendError) as e:
            other.pull(None, "c" * 16)
        self.assertEqual(e.exception.kind, "invite")
        self.app.invite_revoke("tests")  # taken back: the journal is gone with it
        with self.assertRaises(backends.BackendError) as e:
            backends.HttpBackend(self.url, key).pull(None, "b" * 16)
        self.assertEqual(e.exception.kind, "invite")

    @need_crypto
    def test_the_key_under_a_password_through_the_server(self):
        """The id is the password's and the account's: the same password of two people
        makes two ids (no global oracle, no meeting); one journal can't take another's
        place under an id (409); the id goes in a header, never in the URL."""
        key = crypto.new_key()
        b = backends.HttpBackend(self.url, key, self.code)
        pw, me = "correct horse battery", "me@example.test"
        eid = crypto.escrow_id(pw, self.url, me)
        self.assertEqual(eid, crypto.escrow_id(pw, self.url + "/", "@ME@example.test"))
        self.assertNotEqual(eid, crypto.escrow_id(pw, "https://x.test", me))
        self.assertNotEqual(eid, crypto.escrow_id(pw, self.url, "you@example.test"))
        with self.assertRaises(ValueError):
            crypto.escrow_id(pw, self.url, "me")  # no host: not an account
        b.escrow_put(eid, crypto.escrow_seal(key, pw))
        keyless = backends.HttpBackend(self.url)
        self.assertEqual(crypto.escrow_open(keyless.escrow_get(eid), pw), key)
        self.assertIsNone(keyless.escrow_get(crypto.escrow_id("wrong one!", self.url, me)))
        intruder = backends.HttpBackend(self.url, crypto.new_key(), self.code)
        with self.assertRaises(backends.BackendError) as e:
            intruder.escrow_put(eid, crypto.escrow_seal(crypto.new_key(), pw))
        self.assertIn("409", str(e.exception))
        self.assertEqual(crypto.escrow_open(keyless.escrow_get(eid), pw), key)  # untouched
        b.escrow_put(eid, crypto.escrow_seal(key, pw))  # its own: replaced, fine

    @need_crypto
    def test_a_device_packs_its_journal_on_the_server(self):
        key = crypto.new_key()
        b1 = backends.HttpBackend(self.url, key, self.code)
        b2 = backends.HttpBackend(self.url, key)
        self.assertTrue(b1.can_compact())
        a, b = "a" * 16, "b" * 16
        self.assertEqual([b1.push(f"old{i}".encode(), a) for i in range(3)], [1, 2, 3])
        b2.push(b"theirs", b)
        snap = b1.push(b"snapshot", a)
        self.assertEqual(b1.compact(a, snap), 3)
        self.assertEqual(b2.pull(None, b)[0], [b"snapshot"])  # theirs stay, mine packed
        self.assertEqual(b1.compact("../x", snap), 0)  # never a path of another kind
        old = backends.HttpBackend(self.url, key)
        old._said = {"fedtail-sync": 2}  # a server that doesn't say "compact": never asked
        self.assertEqual(old.compact(a, snap), 0)

    @need_crypto
    def test_pictures_through_the_server(self):
        key = crypto.new_key()
        b1 = backends.HttpBackend(self.url, key, self.code)
        b2 = backends.HttpBackend(self.url, key)
        self.assertEqual(b1.media_kb(), 4096)  # the server keeps them
        data = b"a picture" * 100
        name = crypto.media_name(key, data)
        b1.media_put(name, crypto.seal_media(key, data))
        self.assertEqual(crypto.unseal_media(key, b2.media_get(name)), data)
        b2.media_delete(name)
        self.assertIsNone(b1.media_get(name))
        b1.media_delete(name)  # gone already: no error
        with self.assertRaises(ValueError):
            b1.media_get("../etc")
        with self.assertRaises(crypto.BadBlob):
            crypto.unseal_media(crypto.new_key(), crypto.seal_media(key, data))
        self.app.cfg["media_quota_mb"] = 0  # a server without pictures
        self.assertEqual(backends.HttpBackend(self.url, key).media_kb(), 0)

    @need_crypto
    def test_two_cores_through_the_server_with_no_login(self):
        """The whole way, as the window goes: the address and the invite code, the first
        device's key, the other device takes it — no fediverse login for sync."""
        FakeApi.world = world = fakes.World()

        def core(name):
            cfg, _ = config.validate({"feed": {"first_run_mark_read": False},
                                      "ui": {"language": "en"},
                                      "sync": {"url": self.url}})
            p = paths.resolve(name, config=str(self.tmp / f"{name}.toml"),
                              data=str(self.tmp / name))
            auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
            c = Core(cfg, p, api_class=FakeApi)
            c._origin_json = lambda url: None
            self.addCleanup(c.shutdown)
            c.connect().result()
            return c
        desk, phone = core("desk"), core("phone")
        self._place_asks_for_the_code(core("third"))
        self.assertIsNone(desk.sync_now())  # no key yet: says so, makes none by itself
        self.assertIsNone(desk.sync_key())
        desk.sync_first_key()
        self.assertIsNone(desk.sync_now())  # no invite code: the journal isn't made
        self.assertIn("invite", desk.sync_status()["last"]["error"])
        desk.sync_setup(invite=self.code)
        self.assertNotIn(self.code, desk.paths.config_file.read_text("utf-8")
                         if desk.paths.config_file.exists() else "")
        desk.mark_read(["101"])
        self.assertTrue(desk.sync_now())
        desk.sync_put_escrow("correct horse battery")
        self.assertIsNone(phone.sync_has_escrow())  # a server: can't be told before
        phone.sync_take_escrow("correct horse battery")
        self.assertEqual(phone.sync_key(), desk.sync_key())
        phone.sync_now()
        self.assertEqual(phone.store.read_set(["101"]), {"101"})
        del world

    @need_crypto
    def test_a_full_journal_packs_itself_and_a_big_snapshot_goes_in_parts(self):
        """20.12: a snapshot of 40 000 read marks sealed into 640 KB, the server said 413
        (taken for "full"), no device packed its journal again, the quota filled up —
        and then a round stopped at the first refused blob: nothing sent, nothing got,
        for days. Now blobs go in parts the server takes, and a full journal is packed:
        the devices silent for a month lose their blobs, this one's go into a snapshot."""
        import random

        from fedtail.core.sync import engine
        FakeApi.world = world = fakes.World()

        def core(name):
            cfg, _ = config.validate({"feed": {"first_run_mark_read": False},
                                      "ui": {"language": "en"},
                                      "sync": {"url": self.url}})
            p = paths.resolve(name, config=str(self.tmp / f"{name}.toml"),
                              data=str(self.tmp / name))
            auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
            c = Core(cfg, p, api_class=FakeApi)
            c._origin_json = lambda url: None
            self.addCleanup(c.shutdown)
            c.connect().result()
            return c
        desk, phone = core("desk"), core("phone")
        desk.sync_first_key()
        desk.sync_setup(invite=self.code)
        self.assertEqual(desk.sync_now(), (0, 0))
        desk.sync_put_escrow("correct horse battery")
        phone.sync_take_escrow("correct horse battery")
        key = crypto.load_key(engine.key_path(desk.paths))
        # an old phone, set up anew since: its journal fills the quota
        old = backends.HttpBackend(self.url, key)
        gone = "0dd0dd0dd0dd0dd0"
        month_ago = engine.now_ms() - 40 * 86400 * 1000
        rnd = random.Random(7)
        with self.assertRaises(backends.BackendError) as full:
            for _ in range(100):
                ids = [str(rnd.getrandbits(60)) for _ in range(4000)]
                old.push(crypto.seal(key, {"v": 1, "d": gone, "at": month_ago,
                                           "ops": [{"r": ids}]}), gone)
        self.assertEqual(full.exception.kind, "full")
        # the desk read a lot: its marks seal far past the server's 64 KB a blob
        many = [str(rnd.getrandbits(60)) for _ in range(20000)]
        desk.mark_read(many)
        sent, _got = desk.sync_now()
        self.assertGreater(sent, 0)
        self.assertNotIn("error", {k for k, v in desk.sync_status()["last"].items() if v})
        # the old phone's blobs are gone, the desk's marks went in parts
        theirs = [d for seq, d, _b in old.scan(0)[0]]
        self.assertNotIn(gone, theirs)
        phone.sync_now()
        self.assertEqual(phone.store.read_set(many[:3] + many[-3:]),
                         set(many[:3] + many[-3:]))
        del world

    def server_core(self, name, **sync):
        cfg, _ = config.validate({"feed": {"first_run_mark_read": False},
                                  "ui": {"language": "en"},
                                  "sync": {"url": self.url, **sync}})
        p = paths.resolve(name, config=str(self.tmp / f"{name}.toml"),
                          data=str(self.tmp / name))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        c = Core(cfg, p, api_class=FakeApi)
        c._origin_json = lambda url: None
        self.addCleanup(c.shutdown)
        c.connect().result()
        return c

    @need_crypto
    def test_a_silent_device_s_words_not_kept_here_stay(self):
        """A full journal, a device silent for a month, a switch of [sync] off here: what it
        said of that is in no snapshot of this device, and its blobs were the only copy."""
        FakeApi.world = fakes.World()
        desk = self.server_core("desk", threads=False)
        desk.sync_first_key()
        desk.sync_setup(invite=self.code)
        desk.sync_now()
        key = crypto.load_key(engine.key_path(desk.paths))
        b = backends.HttpBackend(self.url, key)
        long_ago = engine.now_ms() - 40 * 86400 * 1000
        marks, thread = "a" * 16, "b" * 16
        for dev, op in ((marks, {"r": ["5"]}), (thread, {"t": "7", "s": "sub", "at": 9})):
            b.push(crypto.seal(key, {"v": 1, "d": dev, "at": long_ago, "ops": [op]}), dev)
        desk.sync_now()

        def drop():
            desk.sync._drop_silent(b, key, desk.store.kv_get("sync.cursor"))
            return {d for _s, d, _b in b.scan(0)[0]} & {marks, thread}
        self.assertEqual(drop(), {thread})
        # the switch turned on since: that word was passed by all the same
        desk.sync.what.add("threads")
        self.assertEqual(drop(), {thread})
        desk.store.kv_set("sync.cursor", None)
        desk.sync_now()  # taken now
        self.assertEqual(drop(), set())

    @need_crypto
    def test_a_server_begun_anew_gets_all_again(self):
        """Its database made anew: places go from 1, and everything up to the old place
        was taken for read."""
        FakeApi.world = fakes.World()
        desk, phone = self.server_core("desk"), self.server_core("phone")
        desk.sync_first_key()
        desk.sync_setup(invite=self.code)
        for i in range(5):
            desk.mark_read([str(i)])
            desk.sync_now()
        phone.sync_join(desk.sync_key())
        phone.sync_now()
        with self.app.lock:
            self.app.db.execute("DELETE FROM blobs")
            self.app.db.execute("DELETE FROM sqlite_sequence")
        desk.mark_read(["77"])
        desk.sync_now()
        phone.mark_read(["88"])
        phone.sync_now()  # its own mark tells it
        desk.sync_now()
        self.assertEqual(phone.store.read_set(["77", "88"]), {"77", "88"})
        self.assertEqual(desk.store.read_set(["77", "88"]), {"77", "88"})
        third = self.server_core("third")
        third.sync_join(desk.sync_key())
        third.sync_now()
        self.assertEqual(third.store.read_set(["0", "4"]), {"0", "4"})

    @need_crypto
    def test_one_reading_goes_out_in_few_blobs(self):
        """Scrolling marks a post every second or two, and each mark sent a blob of its
        own after DEBOUNCE: 15 a minute. Now SEND_GAP at most, while marks keep coming."""
        from unittest import mock

        from fedtail.core.sync import engine
        rounds = []
        s = engine.Sync.__new__(engine.Sync)
        s._wake, s._stop = threading.Event(), threading.Event()
        s.cfg = {"interval_seconds": 3600}
        s._round = lambda pull=True: rounds.append(time.monotonic())
        with mock.patch.object(engine, "DEBOUNCE", 0.05), \
                mock.patch.object(engine, "SEND_GAP", 0.4):
            t = threading.Thread(target=s._loop, daemon=True)
            t.start()
            end = time.monotonic() + 1.2
            while time.monotonic() < end:  # a mark every 20 ms
                s._wake.set()
                time.sleep(0.02)
            time.sleep(0.2)
            s._stop.set()
            s._wake.set()
            t.join(2)
        # the first round, about one per SEND_GAP, the last at the stop — not ~20
        self.assertLessEqual(len(rounds), 7)
        self.assertGreaterEqual(len(rounds), 3)

    def _place_asks_for_the_code(self, c):
        """28.10: "go to Sync → Where" — and no Where to be seen. The place itself goes
        back to step 1 with the code's field when the server wants one, and the code
        typed there makes the journal at once."""
        from fedtail.core.view import View
        from fedtail.frontends.common.places import Places
        p = Places(View(c))
        self.assertEqual(p.page("sync").tab, "key")  # a server: no login step
        p.act("sync", "first", "")
        page = p.page("sync")
        self.assertEqual(page.tab, "where")  # no code: the journal wasn't made
        self.assertIn("invite", [r.key for r in page.rows])
        self.assertIn("invite", [f.name for f in page.form])
        out = p.act("sync", "where", "", {"url": self.url, "invite": self.code})
        self.assertFalse(out.error, out.error)
        self.assertEqual(p.page("sync").tab, "done")


class CliSyncTest(Devices):
    def run_cli(self, name, *argv):
        """A command on that device, as from a terminal: a Core of its own, shut after."""
        out = io.StringIO()
        cli.run(self.device(name, self.world), list(argv), stream=out)
        return out.getvalue()

    @need_crypto
    def test_key_join_now_status(self):
        self.assertIn("fedtail sync join", self.run_cli("desk", "sync", "key"))  # none yet
        self.desk.mark_read(["42"])
        self.assertIn("sent 1", self.run_cli("desk", "sync", "now"))
        shown = self.run_cli("desk", "sync", "key").strip().splitlines()[-1]
        self.assertEqual(crypto.key_text(crypto.key_from_text(shown)), shown)
        self.assertIn("(id ", self.run_cli("phone", "sync", "join", shown))
        self.run_cli("phone", "sync", "now")
        # the command's own Core wrote the marks; this one has its read set in memory
        # already (the lanes are counted after every background event): read it anew
        self.phone.store._read = None
        self.assertEqual(self.phone.store.read_set(["42"]), {"42"})
        status = self.run_cli("phone", "sync", "status")
        self.assertIn("folder", status)
        self.assertIn(crypto.key_id(crypto.key_from_text(shown)).hex(), status)
        with self.assertRaises(SystemExit):
            self.run_cli("phone", "sync", "join", "nonsense")

    @need_crypto
    def test_a_short_password_and_a_folder_gone_are_said(self):
        self.run_cli("desk", "sync", "now")
        with self.assertRaises(SystemExit) as e:
            self.run_cli("desk", "sync", "keep", "9 letters")
        self.assertIn("10", str(e.exception.code))
        (self.tmp / "meet").rename(self.tmp / "away")
        with self.assertRaises(SystemExit) as e:
            self.run_cli("desk", "sync", "keep", "correct horse battery")
        self.assertIn("not there", str(e.exception.code))


class LoginTest(Devices):
    def test_no_login_for_a_server_only_its_invite(self):
        out = io.StringIO()
        with self.assertRaises(SystemExit) as e:
            cli.run(self.device("desk", self.world), ["sync", "login"], stream=out)
        self.assertIn("need no login", str(e.exception.code))
        cli.run(self.device("desk", self.world), ["sync", "invite", "ABCD-1234"], stream=out)
        self.assertEqual(engine.load_invite(self.desk.paths), "ABCD-1234")
        f = engine.invite_path(self.desk.paths)
        import os
        import stat
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)
        self.desk.sync_setup(invite="")  # emptied: gone
        self.assertFalse(f.exists())


if __name__ == "__main__":
    unittest.main()


@need_crypto
class LaneRulesSyncTest(Devices):
    """sync.lane_rules: the lanes themselves, written into the other device's config.toml."""

    def setUp(self):
        TmpDir.setUp(self)
        from fedtail import i18n
        was = i18n.current_language()
        i18n.setup("en")
        self.addCleanup(i18n.setup, was)
        (self.tmp / "meet").mkdir()
        self.world = fakes.World()
        self.desk = self.device("desk", self.world, lane_rules=True)
        self.phone = self.device("phone", self.world, lane_rules=True)

    def test_the_lanes_travel(self):
        import tomllib
        self.assertEqual(self.desk.sync_now()[0], 0)  # a start sends nothing of its own
        self.phone.sync_join(self.desk.sync_key())
        mine = [{"name": "pics", "icon": "list", "any": [{"has": "image"}]}]
        from fedtail.core import config_edit
        cfg, _w = config_edit.save(self.desk.paths.config_file,
                                   {("lanes", "custom"): mine,
                                    ("lanes", "enabled"): ["home", "pics"]})
        self.desk.lanes_saved(cfg)
        self.assertIn("pics", self.desk.lane_by_name)
        self.assertEqual(self.desk.sync_now()[0], 1)
        self.phone.sync_now()
        got = tomllib.loads(self.phone.paths.config_file.read_text("utf-8"))
        self.assertEqual(got["lanes"]["custom"], mine)
        self.assertEqual(got["lanes"]["enabled"], ["home", "pics"])
        self.assertIn("pics", self.phone.lane_by_name)
        self.assertEqual(self.phone.sync_now(), (0, 0))  # nothing goes back

    def test_the_sections_order_travels(self):
        """24.11: lanes.section_order is the sidebar's arrangement as much as
        lanes.enabled — it goes with the lanes."""
        import tomllib

        from fedtail.core import config_edit
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        cfg, _w = config_edit.save(self.desk.paths.config_file,
                                   {("lanes", "section_order"): ["tags", "standard"]})
        self.desk.lanes_saved(cfg)
        self.assertEqual(self.desk.sync_now()[0], 1)
        self.phone.sync_now()
        got = tomllib.loads(self.phone.paths.config_file.read_text("utf-8"))["lanes"]
        self.assertEqual(got["section_order"], ["tags", "standard"])
        self.assertEqual(self.phone.cfg["lanes"]["section_order"], ["tags", "standard"])
        self.assertEqual(self.phone.sync_now(), (0, 0))

    def test_a_set_of_ones_own_travels_with_its_name(self):
        """24.11: the sets live in the config, a set of one's own among them — chosen on
        one device, its lanes go with its name: the other has no such set otherwise (and
        the name alone would not pass its config)."""
        import tomllib

        from fedtail.core import config_edit, presets
        self.addCleanup(presets.use, None)
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        mine = [{"name": "home", "source": "home", "any": [{}]},
                {"name": "pics", "source": "home", "any": [{"has": "image"}]}]
        cfg, _w = config_edit.save(self.desk.paths.config_file,
                                   {("lanes", "sets.reading"): mine,
                                    ("lanes", "preset"): "reading"})
        self.desk.lanes_saved(cfg)
        self.assertEqual([x.name for x in self.desk.lanes if x.source][:2], ["home", "pics"])
        self.assertEqual(self.desk.sync_now()[0], 1)
        self.phone.sync_now()
        got = tomllib.loads(self.phone.paths.config_file.read_text("utf-8"))["lanes"]
        self.assertEqual(got["preset"], "reading")
        self.assertEqual(got["sets"]["reading"], mine)
        self.assertIn("pics", self.phone.lane_by_name)
        self.assertEqual(self.phone.sync_now(), (0, 0))
        # a set fedtail comes with: its name alone, as before
        self.assertNotIn("set", self.device("third", self.world, lane_rules=True)._lane_rules())

    def test_on_by_default(self):
        """12.11: the lanes travel unless the file says sync.lane_rules = false."""
        cfg, _ = config.validate({})
        self.assertTrue(cfg["sync"]["lane_rules"])

    def test_sent_by_hand_with_what_makes_the_counts(self):
        """08.11: lanes set before sync never went (a start isn't a change); "Send my
        lanes" sends them — with their languages and the counting window, so the same
        lanes count the same; each device says whether it takes the lanes."""
        import tomllib

        from fedtail.core import config_edit
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        cfg, _w = config_edit.save(self.desk.paths.config_file, {
            ("lanes", "languages"): ["ru", "en"], ("feed", "render_limit"): 120,
            ("feed", "count_filtered"): False})
        for s_, k in (("lanes", "languages"), ("feed", "render_limit"),
                      ("feed", "count_filtered")):
            self.desk.cfg[s_][k] = cfg[s_][k]  # set by hand, before: never sent
        self.assertTrue(self.desk.push_lane_rules())
        self.desk.sync_now()
        self.phone.sync_now()
        got = tomllib.loads(self.phone.paths.config_file.read_text("utf-8"))
        self.assertEqual(got["lanes"]["languages"], ["ru", "en"])
        self.assertEqual(got["reading"]["render_limit"], 120)  # [reading] in the file
        self.assertFalse(got["reading"]["count_filtered"])
        self.assertEqual(self.phone.cfg["feed"]["render_limit"], 120)  # in use at once
        # who takes the lanes: the desk said so in its batch; the phone says it with its
        self.assertEqual([d["lane_rules"] for d in self.phone.sync_devices()], [True])
        self.phone.mark_read(["1"])
        self.phone.sync_now()
        self.desk.sync_now()
        self.assertEqual([d["lane_rules"] for d in self.desk.sync_devices()], [True])

    def test_the_sync_page_shows_and_sends_them(self):
        """≡ → Sync, every interface (common/syncplace.py): the lanes' row, "Send my
        lanes" (asked first), each other device — whether it takes the lanes."""
        from fedtail import i18n
        from fedtail.core.view import View
        from fedtail.frontends.common.places import Places
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.mark_read(["1"])
        self.phone.sync_now()
        self.desk.sync_now()
        p = Places(View(self.desk))
        page = p.page("sync")
        self.assertEqual(page.tab, "done")
        lanes = next(r for r in page.rows if r.key == "lanes")
        self.assertEqual([b.act for b in lanes.buttons], [("sync", "pushlanes", "")])
        dev = [r for r in page.rows if r.key.startswith("dev:")]
        self.assertEqual([r.line for r in dev], [i18n._("sync_device_lanes_yes")])
        out = p.act("sync", "pushlanes", "")
        self.assertTrue(out.confirm)  # replaces the others' lanes: asked
        out = p.act("sync", "pushlanes", "", confirmed=True)
        self.assertFalse(out.error, out.error)
        self.assertEqual(self.desk.store.sync_pending_count(), 0)  # gone at once

    def test_turned_on_from_the_sync_page(self):
        import tomllib
        self.desk.paths.config_file.write_text("[sync]\nlane_rules = false\n", "utf-8")
        self.desk.cfg["sync"]["lane_rules"] = False
        self.desk.sync_setup()
        self.assertFalse(self.desk.push_lane_rules())  # off here: nothing goes
        self.desk.sync_lane_rules_on()
        got = tomllib.loads(self.desk.paths.config_file.read_text("utf-8"))
        self.assertTrue(got["sync"]["lane_rules"])
        self.desk.sync_now()
        self.assertTrue(self.desk.push_lane_rules())


@need_crypto
class DevicesJoinTest(Devices):
    """A device joining sync is said in Activity — on it and on the others — under its
    name (sync.device_name, else the machine's); not for the journal's old news. No switch
    turns it off: a device nobody expected is what it must tell (02.11)."""

    def rows(self, core):
        return [e for e in core.activity_entries() if e.get("type") == "fedtail.device"]

    def names(self, core):
        return [e["account"]["display_name"] for e in self.rows(core)]

    def test_joined_here_and_there(self):
        self.desk.cfg["sync"]["device_name"] = "Linux · desk"
        self.phone.cfg["sync"]["device_name"] = "Android · Pixel 7"
        self.desk.sync_setup()
        self.phone.sync_setup()
        self.desk.sync_now()  # the first device: its key, and it says so itself
        self.assertEqual(self.names(self.desk), ["Linux · desk"])
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        # the phone: its own joining; the desk's from long ago — not news here
        self.assertEqual(self.names(self.phone), ["Android · Pixel 7"])
        self.desk.sync_now()
        self.assertEqual(sorted(self.names(self.desk)), ["Android · Pixel 7", "Linux · desk"])
        self.assertIn("activity_updated", [n for n, _p in self.desk.events_seen])
        # once: the next rounds say nothing more
        self.phone.mark_read(["1"])
        self.phone.sync_now()
        self.desk.sync_now()
        self.assertEqual(len(self.rows(self.desk)), 2)
        # as a row: "<name> — joined sync", the name leads to ≡ → Sync
        from fedtail.core.view import View
        from fedtail.frontends.common import activity
        v = View(self.desk)
        rows = activity.rows(v.activity(), "", str)
        row = next(r for r in rows if r.kind == "device")
        self.assertEqual(row.what, "joined sync")
        self.assertEqual(activity.who_link(row.people[0]), "fedtail:place/sync")

    def test_two_of_one_name(self):
        self.desk.cfg["sync"]["device_name"] = "Android · Pixel 7"
        self.phone.cfg["sync"]["device_name"] = "Android · Pixel 7"
        self.desk.sync_setup()
        self.phone.sync_setup()
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.desk.sync_now()
        got = self.names(self.desk)
        self.assertIn("Android · Pixel 7", got)
        self.assertIn(f"Android · Pixel 7 ({self.phone.sync.device[:4]})", got)
        self.assertNotIn("tell_devices", self.desk.cfg["sync"])  # no way to keep it quiet

    def test_a_device_renamed_is_not_new(self):
        """A device's name changed: the others take the new one, nothing said."""
        self.desk.sync_now()
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.desk.sync_now()
        before = len(self.rows(self.desk))
        self.phone.cfg["sync"]["device_name"] = "renamed"
        self.phone.sync_setup()  # a name changed: told with its next batch, not "joined"
        self.phone.mark_read(["7"])
        self.phone.sync_now()
        self.desk.sync_now()
        self.assertEqual(len(self.rows(self.desk)), before)
        self.assertEqual(
            self.desk.store.kv_get("sync.devices")[self.phone.sync.device]["name"], "renamed")

    def test_the_name_by_default(self):
        from unittest import mock

        from fedtail import diag
        from fedtail.core.sync import engine
        with mock.patch("platform.system", return_value="Linux"), \
                mock.patch("platform.node", return_value="desk"):
            self.assertEqual(engine.device_name({"device_name": ""}), "Linux · desk")
        with mock.patch.object(diag, "device", return_value={"device": "Google Pixel 7"}):
            self.assertEqual(engine.device_name({}), "Android · Google Pixel 7")
        self.assertEqual(engine.device_name({"device_name": " mine "}), "mine")

    def test_a_place_link_opens_the_page(self):
        """fedtail:place/<name> — a device's name in its row: ≡ → Sync, in every host."""
        from unittest import mock

        from fedtail.core.view import View
        from fedtail.frontends.common.links import Links
        host = mock.Mock()
        Links(View(self.desk), host).open("fedtail:place/sync")
        host.open_place.assert_called_once_with("sync")
        from fedtail.frontends.tui.host import TuiHost
        from fedtail.frontends.web.server import _WebHost
        self.assertTrue(callable(getattr(TuiHost, "open_place", None)))
        self.assertTrue(callable(getattr(_WebHost, "open_place", None)))
