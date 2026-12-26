"""A damaged state.db (core/store_repair.py): fedtail starts all the same, what was made here
is carried over, the damaged file is kept."""
import json
import random
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fedtail.core import store_repair
from fedtail.core.app import Core
from fedtail.core.store import CHECK, Store
from fedtail.core.sync import engine
from tests.fakes import FakeApi
from tests.test_core import BOB, status
from tests.test_core import CoreTest as _Core


def head(p):  # not a database any more: nothing to read
    b = bytearray(p.read_bytes())
    b[:100] = bytes(100)
    p.write_bytes(b)


def text(p):
    p.write_text("not a database at all\n" * 500)


def cut(p):
    b = p.read_bytes()
    p.write_bytes(b[:len(b) // 2])


def noise(p):
    b, r = bytearray(p.read_bytes()), random.Random(1)
    for i in range(len(b) // 3, len(b)):
        b[i] = r.randrange(256)
    p.write_bytes(b)


class RepairTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = tmp.name
        self.path = Path(tmp.name) / "state.db"

    def fresh(self):
        """A folder of its own for a step: the last one's store is still open, and
        Windows deletes no open file."""
        self.path = Path(tempfile.mkdtemp(dir=self.top)) / "state.db"

    def made(self, posts=300):
        s = Store(self.path)
        s.db.execute("INSERT INTO drafts VALUES ('new', ?, '2026')",
                     (json.dumps({"text": "my words"}),))
        s.db.executemany("INSERT INTO read VALUES (?)", [(f"r{i}",) for i in range(50)])
        s.db.execute("INSERT INTO unsubs VALUES ('left')")
        s.kv_set("ui.place", {"lane": "home"})
        s.kv_set("sync.cursor", 5)
        s.put_statuses([{"id": str(i), "created_at": "2026", "content": "x" * 900,
                         "account": {"id": "A"}} for i in range(posts)])
        s.close()

    def opened(self, **kw):
        s = store_repair.open_store(self.path, **kw)
        self.addCleanup(s.close)
        return s, s.kv_get(store_repair.REPAIRED)

    def aside(self):
        return [p for p in self.path.parent.iterdir() if ".damaged-" in p.name
                and not p.name.endswith(("-wal", "-shm"))]

    def test_a_sound_one_is_left_alone(self):
        self.made()
        s, told = self.opened()
        self.assertIsNone(told)
        self.assertEqual(self.aside(), [])
        self.assertEqual(s.kv_get("sync.cursor"), 5)

    def test_every_damage_ends_with_a_store_that_works(self):
        for hurt in (head, text, cut, noise):
            with self.subTest(hurt.__name__):
                self.fresh()
                self.made()
                hurt(self.path)
                was = self.path.read_bytes()
                Path(f"{self.path}{CHECK}").touch()
                s, told = self.opened()
                self.assertEqual([str(p) for p in self.aside()], [told["kept"]])
                self.assertEqual(self.aside()[0].read_bytes()[-500:], was[-500:])
                s.kv_set("works", 1)
                self.assertEqual(s.kv_get("works"), 1)
                s.put_statuses([{"id": "9", "created_at": "2026", "account": {"id": "A"}}])
                self.assertIsNotNone(s.get_status("9"))

    def test_what_was_made_here_is_carried_over(self):
        self.made()
        b = bytearray(self.path.read_bytes())  # the posts' pages spoilt, the rest whole
        size = 4096
        for page in range(1, len(b) // size):
            if b[page * size:(page + 1) * size].count(b"x") > 1500:
                b[page * size:(page + 1) * size] = b"\xff" * size
        self.path.write_bytes(b)
        Path(f"{self.path}{CHECK}").touch()  # met while running
        s, told = self.opened()
        self.assertEqual(told["drafts"], 1)
        self.assertEqual(json.loads(s.db.execute("SELECT data FROM drafts").fetchone()[0]),
                         {"text": "my words"})
        self.assertEqual(s.db.execute("SELECT count(*) FROM read").fetchone()[0], 50)
        self.assertEqual(s.db.execute("SELECT * FROM unsubs").fetchall(), [("left",)])
        self.assertEqual(s.kv_get("ui.place"), {"lane": "home"})
        self.assertIsNone(s.kv_get("sync.cursor"))  # a sync's place in a file gone: no
        self.assertFalse(Path(f"{self.path}{CHECK}").exists())

    def test_rows_that_make_no_sense_stay_behind(self):
        self.made(1)
        db = sqlite3.connect(self.path)
        db.execute("INSERT INTO drafts VALUES ('broken', '{\"text\": ', '2026')")
        db.execute("INSERT INTO read VALUES (x'00ff')")
        db.commit()
        db.close()
        with mock.patch.object(store_repair, "_sound", return_value=False):
            Path(f"{self.path}{CHECK}").touch()
            s, told = self.opened()
        self.assertEqual(told["drafts"], 1)
        self.assertEqual(s.db.execute("SELECT count(*) FROM read").fetchone()[0], 50)

    def left(self):
        return sorted(p.name.split("damaged-")[0] for p in self.path.parent.iterdir())

    def test_a_repair_cut_short_is_done_again(self):
        """No room for the new file, the power gone between two steps: the next start has
        everything still, whichever step it was."""
        import os
        real_replace, real_init = os.replace, Store.__init__
        for cut_at in ("new", 0, 1, 2, 3):
            with self.subTest(cut_at):
                self.fresh()
                self.made(3)
                Path(f"{self.path}-wal").write_bytes(b"")  # (left by a crash)
                Path(f"{self.path}{CHECK}").touch()
                calls = []

                def replace(a, b, calls=calls, cut_at=cut_at):
                    if not str(a).endswith("-shm"):  # (none there)
                        calls.append(a)
                        if len(calls) - 1 == cut_at:
                            raise OSError("cut")
                    real_replace(a, b)

                def init(store, path, cut_at=cut_at):
                    if cut_at == "new" and str(path).endswith(store_repair.NEW):
                        raise sqlite3.OperationalError("database or disk is full")
                    real_init(store, path)
                with mock.patch.object(store_repair, "_sound", return_value=False), \
                        mock.patch.object(store_repair.os, "replace", replace), \
                        mock.patch.object(Store, "__init__", init), \
                        self.assertRaises((OSError, sqlite3.OperationalError)):
                    store_repair.open_store(self.path)
                with mock.patch.object(store_repair, "_sound", return_value=False):
                    s, told = self.opened()
                self.assertEqual(told["drafts"], 1)
                self.assertEqual(s.db.execute("SELECT count(*) FROM read").fetchone()[0], 50)
                self.assertEqual(len(self.aside()), 1)
                self.assertFalse([n for n in self.left() if n.endswith((".new", ".ready"))])
                self.assertFalse(Path(f"{self.path}{CHECK}").exists())

    def test_a_schema_in_no_language_is_damage(self):
        """SQLite quotes the damaged words, Python can't decode its message: an error that
        is no DatabaseError, and fedtail never started."""
        for marked in (False, True):
            with self.subTest(marked=marked):
                self.made()
                b = self.path.read_bytes()
                word = b"CREATE TABLE short_ids"
                self.assertIn(word, b)
                b = b.replace(word, b"\xff\xfe\xfd" + word[3:])
                self.path.write_bytes(b.replace(b"tableshort_ids", b"table\xff\xfeort_ids"))
                with self.assertRaises(UnicodeDecodeError):
                    Store(self.path)
                if marked:
                    Path(f"{self.path}{CHECK}").touch()
                s, told = self.opened()
                self.assertTrue(told)
                self.assertEqual(s.db.execute("SELECT count(*) FROM read").fetchone()[0], 50)
                self.assertEqual(told["drafts"], 1)  # the other tables are read
                s.close()
                for p in self.path.parent.iterdir():
                    p.unlink()

    def test_damage_sqlite_calls_by_another_name(self):
        """20 of 2100 stores damaged at random didn't start after the repair (26.12)."""
        def header(at):
            return lambda b: b[:at] + b"\xe9" + b[at + 1:]
        for name, spoil in {
                "unsupported file format": header(19),
                "the schema's format": header(47),
                "readonly database": header(18),
                "a column's name": lambda b: b.replace(b"updated TEXT", b"upd\xffted TEXT"),
                "another column": lambda b: b.replace(b"updated TEXT", b"upzated TEXT"),
                "the drafts' key": lambda b: b.replace(
                    b"CREATE TABLE drafts (\n    key ", b"CREATE TABLE drafts (\n    kez "),
                "kv's key": lambda b: b.replace(b"key   TEXT", b"kez   TEXT").replace(
                    b"key TEXT", b"kez TEXT")}.items():
            # (one letter of another table's column is a sound file to SQLite: only a repair
            # begun for some other reason sees it)
            for marked in (True,) if name == "the drafts' key" else (False, True):
                with self.subTest(name, marked=marked):
                    self.made()
                    b = self.path.read_bytes()
                    self.assertNotEqual(spoil(b), b)
                    self.path.write_bytes(spoil(b))
                    if marked:
                        Path(f"{self.path}{CHECK}").touch()
                        with mock.patch.object(store_repair, "_sound", return_value=False):
                            s, told = self.opened()
                        self.assertTrue(told)
                    else:
                        s, _told = self.opened()
                    self.assertFalse(s.db.execute("SELECT 1 FROM drafts WHERE key IS NULL")
                                     .fetchall())
                    s.close()
                    for p in self.path.parent.iterdir():
                        p.unlink()

    def test_a_new_one_that_cannot_be_read_is_made_again(self):
        for left in (False, True):  # the old one had left its place already, or not
            with self.subTest(left=left):
                self.made()
                if not left:
                    head(self.path)
                if left:
                    self.path.rename(f"{self.path}.damaged-1")
                Path(f"{self.path}.ready").write_bytes(b"\xff" * 5000)
                s, told = self.opened()
                self.assertEqual(bool(told), not left)  # (the old one was whole)
                self.assertEqual(s.db.execute("SELECT count(*) FROM drafts").fetchone()[0],
                                 int(left))
                s.close()
                self.assertTrue([p for p in self.path.parent.iterdir()
                                 if p.name.endswith(".ready")])  # kept, out of the way
                again, _told = self.opened()
                again.close()
                for p in self.path.parent.iterdir():
                    p.unlink()

    def test_a_wal_that_left_before_its_file_comes_back(self):
        """Cut between the "-wal" and the file, and the new one unreadable at the next
        start: what only the "-wal" held was left out."""
        real = store_repair.os.replace

        def cut_at_the_file(a, b):
            if str(a) == str(self.path):
                raise OSError("no power")
            return real(a, b)
        for once in (False, True):
            with self.subTest(once=once):
                self.made(5)
                s = Store(self.path)  # not closed: its words are in the -wal only
                s.db.execute("PRAGMA wal_autocheckpoint=0")
                s.db.execute("INSERT INTO drafts VALUES ('late', '{}', '2026')")
                kept = {t: Path(f"{self.path}{t}").read_bytes() for t in ("", "-wal")}
                s.close()
                for t, b in kept.items():
                    Path(f"{self.path}{t}").write_bytes(b)
                Path(f"{self.path}{CHECK}").touch()
                with mock.patch.object(store_repair, "_sound", return_value=False), \
                        mock.patch.object(store_repair.os, "replace", cut_at_the_file), \
                        self.assertRaises(OSError):
                    store_repair.open_store(self.path)
                if once:  # the disk, for a moment: nothing is begun again
                    with mock.patch.object(store_repair, "_swap", side_effect=(
                            sqlite3.OperationalError("disk I/O error"))), \
                            self.assertRaises(sqlite3.OperationalError):
                        store_repair.open_store(self.path)
                else:
                    Path(f"{self.path}.ready").write_bytes(b"\xff" * 5000)
                s, _told = self.opened()
                self.assertEqual({r[0] for r in s.db.execute("SELECT key FROM drafts")},
                                 {"new", "late"})
                s.close()
                for p in self.path.parent.iterdir():
                    p.unlink()

    def test_what_cannot_be_written_fails_the_repair(self):
        self.made(1)
        Path(f"{self.path}{CHECK}").touch()
        real = store_repair._rows

        def rows(old, new, table, as_json):
            if table == "subs":
                new.execute("PRAGMA query_only=ON")
                return [{"root_id": "1", "since": "", "last_activity": ""}]
            return real(old, new, table, as_json)
        was = self.path.read_bytes()
        with mock.patch.object(store_repair, "_sound", return_value=False), \
                mock.patch.object(store_repair, "_rows", rows), \
                self.assertRaises(sqlite3.OperationalError):
            store_repair.open_store(self.path)
        self.assertEqual(self.path.read_bytes(), was)
        self.assertEqual([n for n in self.left() if not n.endswith(("-wal", "-shm"))],
                         ["state.db", "state.db" + CHECK])

    def test_a_command_beside_a_window_repairs_nothing(self):
        """`fedtail show …` runs with no lock, the window open on the same file: moved away
        under it, the window would go on writing into the one set aside."""
        self.made(1)
        Path(f"{self.path}{CHECK}").touch()
        with mock.patch.object(store_repair, "_sound", return_value=False):
            _s, told = self.opened(alone=False)
        self.assertIsNone(told)
        self.assertEqual(self.aside(), [])
        self.assertTrue(Path(f"{self.path}{CHECK}").exists())
        text(self.path)
        with self.assertRaises(sqlite3.DatabaseError):
            store_repair.open_store(self.path, alone=False)
        self.assertEqual(self.aside(), [])

    def test_my_own_settings_come_along(self):
        self.made(1)
        s = Store(self.path)
        mine = [*engine.SETTINGS, "people.reply_watch", "activity_hidden", "list_pending",
                "nostr.follows"]
        for k in mine:
            s.kv_set(k, {"mine": k})
        for k in ("sync.device", "initialized", "marker.home", "lists_seen"):
            s.kv_set(k, 1)
        s.db.execute("INSERT INTO sync_out (op) VALUES ('{\"a\": 1}')")
        s.close()
        Path(f"{self.path}{CHECK}").touch()
        with mock.patch.object(store_repair, "_sound", return_value=False):
            s, _told = self.opened()
        for k in mine:
            self.assertEqual(s.kv_get(k), {"mine": k})
        for k in ("sync.device", "initialized", "marker.home", "lists_seen"):
            self.assertIsNone(s.kv_get(k), k)
        self.assertEqual(s.db.execute("SELECT op FROM sync_out").fetchall(), [('{"a": 1}',)])

    def test_a_busy_or_unreadable_file_is_not_damage(self):
        self.made(1)
        s = Store(self.path)
        for e in (sqlite3.OperationalError("database is locked"), OSError("disk"),
                  ValueError("x"), None):
            s.note_damage(e)
        self.assertFalse(Path(f"{self.path}{CHECK}").exists())
        s.close()
        self.path.unlink()
        self.path.mkdir()  # can't be opened at all: said, nothing moved
        with self.assertRaises(sqlite3.OperationalError):
            store_repair.open_store(self.path)
        self.assertEqual(self.aside(), [])


class CoreRepairTest(_Core):
    def test_it_is_said_once_connected(self):
        core, _w = self.make()
        path = core.paths.db_file
        core.shutdown()
        path.write_text("not a database\n" * 500)
        cfg = core.cfg
        core, _w = self.make()
        self.addCleanup(core.shutdown)
        beside = Core(cfg, core.paths, api_class=FakeApi, alone=False)  # `fedtail --backup`
        self.addCleanup(beside.shutdown)
        beside.connect().result()
        self.assertTrue(core.store.kv_get(store_repair.REPAIRED))  # left for the window
        core.connect().result()
        said = [p for n, p in self.events if n == "error"]
        self.assertEqual(len(said), 1, said)
        self.assertIn(".damaged-", said[0])
        core.connect().result()
        self.assertEqual(len([1 for n, _p in self.events if n == "error"]), 1)

    def test_what_was_unread_stays_unread(self):
        """The round after a repair is the first of a new store — and a first run marks all
        it finds as read: ten unread posts were none (the audit of 26.12)."""
        over = {"feed": {"first_run_mark_read": True, "page_size": 40}}
        core, w = self.make(**over)
        core.connect().result()
        w.add(status("100", BOB, minute=1), home=True)
        core.poll_once()  # the first run: read
        for i in range(101, 106):
            w.add(status(str(i), BOB, minute=i - 100), home=True)
        core.poll_once()
        core.mark_read(["101"])
        before = core.unread_ids(core.lane_entries("home"))
        self.assertEqual(before, {"102", "103", "104", "105"})
        path = core.paths.db_file
        core.shutdown()
        Path(f"{path}{CHECK}").touch()
        with mock.patch.object(store_repair, "_sound", return_value=False):
            core, _w = self.make(**over)
        FakeApi.world = w
        core.connect().result()
        core.poll_once()
        self.assertEqual(core.unread_ids(core.lane_entries("home")), before)

    def test_damage_met_by_any_thread_is_noted(self):
        core, _w = self.make()
        e = sqlite3.DatabaseError("malformed")
        e.sqlite_errorcode = 11
        for way in (core.store._reading, core.store._tx):
            core.store._damage_noted = False
            Path(f"{core.paths.db_file}{CHECK}").unlink(missing_ok=True)
            with self.assertRaises(sqlite3.DatabaseError), way():
                raise e
            self.assertTrue(Path(f"{core.paths.db_file}{CHECK}").exists())

    def test_damage_met_in_a_round_is_looked_for_at_the_next_start(self):
        core, _w = self.make()
        core.connect().result()
        e = sqlite3.DatabaseError("database disk image is malformed")
        e.sqlite_errorcode = 11
        core._round_error("home", e)
        self.assertTrue(Path(f"{core.paths.db_file}{CHECK}").exists())


# (the class it borrows make() from isn't run a second time here)
for _name in [n for n in dir(_Core) if n.startswith("test_")]:
    setattr(CoreRepairTest, _name, None)

del _Core

if __name__ == "__main__":
    unittest.main()
