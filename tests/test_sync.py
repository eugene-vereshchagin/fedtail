"""Sync between an account's devices (core/sync) and the fedtail-sync server."""

import io
import threading
import time
import unittest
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
