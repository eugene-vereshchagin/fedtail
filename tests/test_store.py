import json
import os
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from fedtail.core.app import KEEP_FLOOR, next_keep
from fedtail.core.store import Store


class IterItemsTest(unittest.TestCase):
    def test_chunks_follow_on_without_gaps_or_repeats(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "s.db")
            store.put_statuses([{"id": f"{i:03d}"} for i in range(9)])
            with store.lock:  # equal sort keys across a chunk border: both kept, in order
                for i in range(9):
                    store.db.execute("INSERT INTO items(source, item_id, status_id, sort) "
                                     "VALUES ('home', ?, ?, ?)",
                                     (f"{i:03d}", f"{i:03d}", "x" if i in (3, 4, 5) else
                                      f"{i:03d}"))
            got = [item for item, _st in store.iter_items("home", chunk=2)]
            self.assertEqual(sorted(got), [f"{i:03d}" for i in range(9)])
            self.assertEqual(len(got), len(set(got)))
            self.assertEqual(got[:3], ["005", "004", "003"])  # "x" sorts above the digits
            self.assertEqual(len(list(store.iter_items("home", chunk=2, max_rows=4))), 4)
            store.close()


class LinkItemsTest(unittest.TestCase):
    def test_a_post_deleted_takes_its_boosts_along(self):
        """A boost holds the whole post: its text stayed in the lanes after the post
        was deleted (21.11)."""
        from .fakes import BOB, NEWS, status
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        s = Store(Path(d.name) / "s.db")
        self.addCleanup(s.db.close)  # before the folder goes (Windows keeps it open)
        post = status("700", BOB, minute=1, text="gone soon")
        boost = dict(status("701", NEWS, minute=2), reblog=post)
        s.put_items("home", [("700", post, post["created_at"]),
                             ("701", boost, boost["created_at"])])
        s.delete_status("700")
        self.assertEqual(s.items("home", 10), [])
        self.assertIsNone(s.get_status("701"))

    def test_a_stored_post_linked_not_written_again(self):
        """A free lane takes its feeds' posts (core/custom.py): only the items go in;
        the posts stay as stored, and a boost's first sight is the boosted post's."""
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "s.db")
            boost = {"id": "b1", "created_at": "2026-01-02", "reblog": {"id": "p1",
                                                                        "content": "x"}}
            store.put_items("home", [("p2", {"id": "p2", "content": "y"}, "2026-01-01"),
                                     ("b1", boost, "2026-01-02")])
            version = store.status_version
            light = [(st["id"], Store.light_status(st), created) for _i, st, created in
                     [("p2", {"id": "p2", "content": "y"}, "2026-01-01"),
                      ("b1", boost, "2026-01-02")]]
            self.assertEqual(light[1][1], {"id": "b1", "reblog": {"id": "p1"}})
            self.assertEqual(sorted(store.link_items("lane", light)), ["b1", "p2"])
            self.assertEqual(store.link_items("lane", light), [])  # there already
            self.assertEqual(store.status_version, version)
            self.assertEqual([st.get("reblog", {}).get("content") or st["content"]
                              for _i, st in store.items("lane", 5)], ["y", "x"])
            self.assertEqual(store.first_seen("lane", ["p1"]), {"p1": "b1"})
            store.close()


def _st(sid, reply_to=None, author="a", **extra):
    return {"id": sid, "created_at": "2026-01-01T00:00:00.000Z", "in_reply_to_id": reply_to,
            "account": {"id": author, "acct": author}, **extra}


class GcTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.store = Store(Path(self._tmp.name) / "s.db")
        self.addCleanup(self.store.close)
        self.store.me_id = "me"

    def age(self):
        """Every stored post as if stored long ago: only references keep them."""
        with self.store.lock:
            self.store.db.execute("UPDATE statuses SET touched='2000-01-01T00:00:00.000000Z'")

    def ids(self):
        with self.store.lock:
            return {r[0] for r in self.store.db.execute("SELECT id FROM statuses")}

    def test_the_marking_leaves_the_lock_free(self):
        """What stays is worked out outside the writer's lock: up a thread through every
        post's JSON took 22 s on a real profile, and the window waited for the lock all
        the while (01.12). Another thread gets the lock while it goes on."""
        import threading
        s = self.store
        s.put_statuses([_st("01"), _st("02", reply_to="01"), _st("03")])
        s.put_items("home", [("02", _st("02", reply_to="01"), "2026-01-01T00:00:00.000Z")])
        self.age()
        real, got = s._gc_mark, []

        def marking(db, cutoff):
            other = threading.Thread(target=lambda: got.append(s.lock.acquire(timeout=2)
                                                               and (s.lock.release() or 1)))
            other.start()
            other.join()
            return real(db, cutoff)
        s._gc_mark = marking
        s.gc(keep_activity=10, grace_hours=1)
        self.assertEqual(got, [1])
        self.assertEqual(self.ids(), {"01", "02"})  # the same as before: 03 goes

    def test_read_marks_dont_wait_for_a_long_write(self):
        """read_set with the marks in memory and the writer busy: answered at once (the
        badges' count waited 23 s for a poll's gc, 01.12)."""
        import threading
        import time
        s = self.store
        s.mark_read(["01"])
        self.assertEqual(s.read_set(["01", "02"]), {"01"})  # the marks are in memory
        held, done = threading.Event(), threading.Event()

        def writer():
            with s.lock:
                held.set()
                done.wait(5)
        t = threading.Thread(target=writer)
        t.start()
        held.wait(2)
        try:
            start = time.monotonic()
            self.assertEqual(s.read_set(["01", "02"]), {"01"})
            self.assertLess(time.monotonic() - start, 0.5)
        finally:
            done.set()
            t.join()

    def test_keeps_what_is_pointed_at_and_drops_the_rest(self):
        s = self.store
        root, mid = _st("01"), _st("02", reply_to="01")
        boost = _st("10", reblog=_st("03", reply_to="02"))
        quote = _st("11", quote={"state": "accepted", "quoted_status_id": "04"})
        s.put_statuses([root, mid, _st("04"), _st("05"), _st("06"), _st("07"),
                        _st("08", author="me"), _st("09")])
        s.put_items("home", [("10", boost, boost["created_at"]),
                             ("11", quote, quote["created_at"])])
        s.save_draft("reply:06", {"text": "…"})
        s.activity_put([{"id": "n1", "type": "favourite", "account": {"id": "x"},
                         "status": _st("07"), "created_at": "2026-01-01T00:00:00.000Z"}])
        with s.lock:
            s.db.execute("INSERT INTO kv VALUES ('replies_checked:09', '1')")
            s.db.execute("INSERT INTO kv VALUES ('replies_checked:01', '1')")
            s.db.execute("INSERT INTO missing VALUES ('zz')")
        self.age()
        got = s.gc(keep_activity=10, grace_hours=1)
        # boost and its post, up the thread; the quoted post; the draft's parent;
        # the activity's post; my own post
        self.assertEqual(self.ids(), {"10", "03", "02", "01", "11", "04", "06", "07", "08"})
        self.assertEqual(got["statuses"], 2)  # 05 and 09
        self.assertIsNone(s.kv_get("replies_checked:09"))
        self.assertEqual(s.kv_get("replies_checked:01"), 1)
        self.assertFalse(s.is_missing("zz"))  # nobody answers to it any more

    def test_recently_stored_posts_stay_for_the_grace_time(self):
        self.store.put_statuses([_st("01")])
        self.store.gc(grace_hours=48)
        self.assertEqual(self.ids(), {"01"})
        self.age()
        self.store.gc(grace_hours=48)
        self.assertEqual(self.ids(), set())

    def test_activity_keeps_the_newest(self):
        s = self.store
        s.activity_put([{"id": f"n{i}", "type": "follow", "account": {"id": "x"},
                         "created_at": f"2026-01-0{i}T00:00:00.000Z"} for i in range(1, 6)])
        s.gc(keep_activity=2)
        with s.lock:
            left = {r[0] for r in s.db.execute("SELECT id FROM activity")}
        self.assertEqual(left, {"n4", "n5"})

    def test_read_marks_go_only_when_asked(self):
        s = self.store
        s.put_statuses([_st("01")])
        s.mark_read(["01"])
        self.age()
        s.gc()
        self.assertEqual(s.read_set(["01"]), {"01"})
        s.gc(drop_read=True)
        self.assertEqual(s.read_set(["01"]), set())

    def test_short_ids_outlive_their_posts(self):
        s = self.store
        s.put_statuses([_st("01")])
        alias = s.aliases(["01"])["01"]
        self.age()
        s.gc()
        self.assertEqual(s.by_alias(alias), "01")

    def test_file_gives_space_back(self):
        s = self.store
        s.put_statuses([_st(f"{i:05d}", content="x" * 4000) for i in range(2000)])
        with s.lock:
            pages = s.db.execute("PRAGMA page_count").fetchone()[0]
        self.age()
        s.gc()
        with s.lock:
            self.assertLess(s.db.execute("PRAGMA page_count").fetchone()[0], pages / 4)


class MigrationV5Test(unittest.TestCase):
    def test_old_file_gets_touched_and_incremental_vacuum(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            path = Path(d) / "s.db"
            db = sqlite3.connect(path)
            db.executescript(
                "CREATE TABLE statuses (id TEXT PRIMARY KEY, data TEXT NOT NULL, "
                "created_at TEXT NOT NULL, reply_to TEXT, author TEXT);"
                "CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);")
            db.execute("INSERT INTO statuses VALUES ('01', ?, '', NULL, 'a')",
                       (json.dumps(_st("01")),))
            db.execute("INSERT INTO kv VALUES ('schema', '4')")
            db.commit()
            db.close()
            store = Store(path)
            try:
                with store.lock:
                    self.assertEqual(store.db.execute("PRAGMA auto_vacuum").fetchone()[0], 2)
                    touched = store.db.execute("SELECT touched FROM statuses").fetchone()[0]
                self.assertTrue(touched.startswith("20"))
                store.gc(grace_hours=1)
                self.assertIsNotNone(store.get_status("01"))  # migrated as stored just now
            finally:
                store.close()


    def test_a_new_file_is_made_incremental_without_a_vacuum(self):
        """13.12: WAL was switched on first, the new file's vacuum mode was fixed by then,
        and every new state.db went through the old files' VACUUM."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            with self.assertNoLogs("fedtail.core.store", "INFO"):
                store = Store(Path(d) / "new.db")
            try:
                with store.lock:
                    self.assertEqual(store.db.execute("PRAGMA auto_vacuum").fetchone()[0], 2)
            finally:
                store.close()

    def test_a_vacuum_that_cannot_run_now_waits_for_the_next_start(self):
        """13.12: "cannot VACUUM - SQL statements in progress" (a cursor held for a
        moment elsewhere: the leaks census) made the start fail — on the phone its error
        screen. The store opens anyway; the conversion comes at the next start."""
        from unittest import mock

        class Busy(sqlite3.Connection):
            def execute(self, sql, *a):
                if sql == "VACUUM":
                    raise sqlite3.OperationalError("cannot VACUUM - SQL statements in progress")
                return super().execute(sql, *a)

        real = sqlite3.connect
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            path = Path(d) / "s.db"
            db = real(path)
            db.executescript(
                "CREATE TABLE statuses (id TEXT PRIMARY KEY, data TEXT NOT NULL, "
                "created_at TEXT NOT NULL, reply_to TEXT, author TEXT);"
                "CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);")
            db.execute("INSERT INTO kv VALUES ('schema', '4')")
            db.commit()
            db.close()
            with mock.patch("fedtail.core.store.sqlite3.connect",
                            lambda *a, **kw: real(*a, factory=Busy, **kw)), \
                    self.assertLogs("fedtail.core.store", "WARNING"):
                store = Store(path)
            with store.lock:  # pages to give back that this file can't yet: gc() ends
                store.db.execute("CREATE TABLE big (x)")
                store.db.executemany("INSERT INTO big VALUES (?)", [("y" * 4000,)] * 500)
                store.db.execute("DROP TABLE big")
                self.assertGreater(store.db.execute("PRAGMA freelist_count").fetchone()[0], 0)
            tidy = threading.Thread(target=store.gc, daemon=True)
            tidy.start()
            tidy.join(20)
            self.assertFalse(tidy.is_alive())
            store.close()
            store = Store(path)  # the next start: no cursor in the way
            try:
                with store.lock:
                    self.assertEqual(store.db.execute("PRAGMA auto_vacuum").fetchone()[0], 2)
            finally:
                store.close()


class NextKeepTest(unittest.TestCase):
    def test_over_budget_cuts_down_to_the_floor(self):
        self.assertEqual(next_keep(1100, 1024, 3000, 3000), 2100)
        self.assertEqual(next_keep(1100, 1024, KEEP_FLOOR, 3000), KEEP_FLOOR)

    def test_grows_back_when_roomy_and_never_past_the_config(self):
        self.assertEqual(next_keep(100, 1024, 1000, 3000), 1300)
        self.assertEqual(next_keep(100, 1024, 2900, 3000), 3000)
        self.assertEqual(next_keep(800, 1024, 1000, 3000), 1000)
        self.assertEqual(next_keep(100, 1024, 3000, 2000), 2000)


if __name__ == "__main__":
    unittest.main()


class ReadersDontWaitTest(unittest.TestCase):
    """The window's reads don't wait for a poll's write (they froze on the store's lock):
    a reader sees what is committed, the writer its own rows not yet committed."""

    def test_a_read_during_a_write(self):
        import threading
        import time
        with tempfile.TemporaryDirectory() as d:
            st = Store(Path(d) / "s.db")
            st.put_statuses([{"id": "1", "content": "old", "created_at": "2099-01-01"}])
            inside, release = threading.Event(), threading.Event()
            seen_by_writer = []

            def writer():
                with st._tx() as db:
                    db.execute("UPDATE statuses SET data=? WHERE id='1'",
                               (json.dumps({"id": "1", "content": "new"}),))
                    seen_by_writer.append(st.get_status("1")["content"])
                    inside.set()
                    release.wait(5)
            t = threading.Thread(target=writer)
            t.start()
            self.assertTrue(inside.wait(5))
            began = time.monotonic()
            got = st.get_status("1")
            self.assertLess(time.monotonic() - began, 0.5)  # no waiting for the write
            self.assertEqual(got["content"], "old")          # what is committed
            release.set()
            t.join(5)
            self.assertEqual(seen_by_writer, ["new"])        # the writer: its own rows
            self.assertEqual(st.get_status("1")["content"], "new")
            st.close()


class WindowWritesDontWaitTest(unittest.TestCase):
    """What the window writes as it draws and as one types — a card's short code, the
    editor's draft — doesn't wait for a write going on (a clean-up held the lock: 6.6 s
    frozen on short codes, 02.12); the background writes it, and it is seen meanwhile."""

    def setUp(self):
        import threading
        self._tmp = tempfile.TemporaryDirectory()
        self.st = Store(Path(self._tmp.name) / "s.db")
        self.inside, self.release = threading.Event(), threading.Event()

    def tearDown(self):
        self.release.set()
        self.st.close()
        self._tmp.cleanup()

    def _hold(self):
        import threading

        def writer():
            with self.st._tx():
                self.inside.set()
                self.release.wait(10)
        t = threading.Thread(target=writer)
        t.start()
        self.assertTrue(self.inside.wait(5))
        return t

    def _quick(self, call):
        import time
        began = time.monotonic()
        got = call()
        self.assertLess(time.monotonic() - began, 0.5)
        return got

    def _written(self, t):
        import time
        self.release.set()
        t.join(5)
        until = time.monotonic() + 10
        while (self.st._codes_soon or self.st._drafts_soon) and time.monotonic() < until:
            time.sleep(0.05)
        self.assertEqual((self.st._codes_soon, self.st._drafts_soon), ({}, {}))

    def test_short_codes(self):
        t = self._hold()
        got = self._quick(lambda: self.st.aliases(["111", "222"]))
        self.assertEqual(len(got["111"]), 5)
        self.assertEqual(self.st.by_alias(got["222"]), "222")  # found while waiting
        self._written(t)
        self.assertEqual(self.st.aliases(["111", "222"]), got)  # the same names after
        self.assertEqual(self.st.by_alias(got["111"]), "111")
        with self.st._reading() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM short_ids").fetchone()[0], 2)

    def test_a_clash_with_a_waiting_code_makes_both_longer(self):
        from unittest import mock

        from fedtail.core import store as store_mod
        codes = {"a": "kabcde12", "b": "kabcde34"}  # the same first five
        with mock.patch.object(store_mod, "short_code", lambda sid: codes[sid]):
            t = self._hold()
            self.assertEqual(self._quick(lambda: self.st.aliases(["a"])), {"a": "kabcd"})
            self.assertEqual(self.st.aliases(["b"]), {"b": "kabcde3"})
            self.assertEqual(self.st.aliases(["a"]), {"a": "kabcde1"})
            self._written(t)
            self.assertEqual(self.st.aliases(["a", "b"]), {"a": "kabcde1", "b": "kabcde3"})

    def test_drafts(self):
        self.st.save_draft("old", {"text": "kept"})
        t = self._hold()
        self._quick(lambda: self.st.save_draft("new", {"text": "typing"}))
        self._quick(lambda: self.st.delete_draft("old"))
        self.assertEqual(self.st.get_draft("new"), {"text": "typing"})
        self.assertIsNone(self.st.get_draft("old"))
        self.assertEqual([k for k, _d, _u in self.st.list_drafts()], ["new"])
        self._written(t)
        with self.st._reading() as db:
            self.assertEqual([r[0] for r in db.execute("SELECT key FROM drafts")], ["new"])


class AliasesKeptTest(unittest.TestCase):
    """A lane drawn again doesn't read the file for the short ids it named already (a
    lane of bots froze the window 0.3 s on them, 16.12) — yet a new post whose code
    begins as an old one's still makes that one longer."""

    def test_named_once_asked_from_memory(self):
        import contextlib
        from unittest import mock

        from fedtail.core import store as store_mod
        codes = {"a": "kabcde12", "b": "kabcde34", "c": "zzzzz999"}
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(store_mod, "short_code", lambda sid: codes[sid]):
            st = Store(Path(d) / "s.db")
            self.assertEqual(st.aliases(["a", "c"]), {"a": "kabcd", "c": "zzzzz"})
            real, reads = st._reading, []

            @contextlib.contextmanager
            def counted():
                reads.append(1)
                with real() as db:
                    yield db
            st._reading = counted
            self.assertEqual(st.aliases(["a", "c"]), {"a": "kabcd", "c": "zzzzz"})
            self.assertEqual(reads, [])  # from memory
            self.assertEqual(st.aliases(["b"]), {"b": "kabcde3"})
            self.assertEqual(st.aliases(["a", "c"]), {"a": "kabcde1", "c": "zzzzz"})
            st._reading = real
            st.close()


class WrittenInBetweenTest(unittest.TestCase):
    """What waits for the background is found whenever the background writes it — also
    between the question to the file and the look at what waits (CI, 02.12: a short code
    written just then was in neither and by_alias said None)."""

    def test_written_right_after_the_file_was_asked(self):
        import contextlib
        with tempfile.TemporaryDirectory() as d:
            st = Store(Path(d) / "s.db")
            real = st._reading
            st._wake.set = lambda: None  # (the background writes only when this test says)

            @contextlib.contextmanager
            def then_written():
                with real() as db:
                    yield db
                with st.lock:  # the background, the moment the file was asked
                    st._write_soon()
            st._drafts_soon["d"] = (json.dumps({"text": "hi"}), "2099-01-01T00:00:00")
            name = st.aliases(["NEW"])["NEW"]
            self.assertTrue(st._codes_soon)
            st._reading = then_written
            self.assertEqual(st.by_alias(name), "NEW")
            self.assertFalse(st._codes_soon)  # (it was written meanwhile)
            self.assertEqual([k for k, _d, _u in st.list_drafts()], ["d"])
            self.assertFalse(st._drafts_soon)
            st._reading = real
            st.close()


class BehindTest(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "Windows keeps an open file from being removed")
    def test_a_store_whose_file_is_gone_lets_its_thread_wait_quietly(self):
        """The background thread of a store whose folder was removed (a test's temporary
        profile cleaned while its store lived on) waits for the next turn: no traceback in
        whatever output runs then (CI: one landed in another test's captured stderr)."""
        import shutil
        import threading
        import time
        from unittest import mock
        d = tempfile.mkdtemp()
        store = Store(Path(d) / "s.db")
        seen = []
        hook = threading.excepthook
        threading.excepthook = lambda args: seen.append(args.exc_value)
        try:
            with mock.patch.object(Store, "BEHIND_S", 0.05):
                shutil.rmtree(d)
                store.behind()
                store._wake.set()
                time.sleep(0.4)
                self.assertTrue(store._behind_thread.is_alive())
        finally:
            threading.excepthook = hook
            store.closed = True
            store._wake.set()
        self.assertEqual(seen, [])
