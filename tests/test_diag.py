import faulthandler
import logging
import os
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from fedtail import diag
from fedtail.core import config, paths


class DiagTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        tmp = Path(self._tmp.name)
        self.paths = paths.resolve("t", config=str(tmp / "c.toml"), data=str(tmp / "d"))
        self.paths.ensure()
        self.paths.config_file.write_text("[ui]\n", "utf-8")
        self.paths.auth_file.write_text('{"token": "SECRET"}', "utf-8")
        self.cfg, _ = config.validate({"debug": {"mode": "on", "log_dir": str(tmp / "logs")}})
        root = logging.getLogger()
        self._saved = (root.handlers[:], root.level, sys.excepthook, threading.excepthook)

    def tearDown(self):
        root = logging.getLogger()
        for h in root.handlers:
            h.close()
        root.handlers[:], root.level = self._saved[0], self._saved[1]
        sys.excepthook, threading.excepthook = self._saved[2], self._saved[3]
        faulthandler.disable()
        for f in ("crash", "stacks"):
            if diag._state[f]:
                diag._state[f].close()
                diag._state[f] = None
        self._tmp.cleanup()

    def test_logging_never_waits_for_the_disk(self):
        """The window's thread waited for the log file's lock while another thread wrote
        (10 s once, 01.12). The session log is written by a thread of its own: logging
        returns at once; flush() waits for what is queued."""
        import time
        folder = diag.setup(self.paths, self.cfg)
        behind = next(h for h in logging.getLogger().handlers
                      if isinstance(h, diag.Behind))
        real = behind.target.emit

        def slow(record):
            time.sleep(0.4)
            real(record)
        behind.target.emit = slow
        try:
            start = time.monotonic()
            for n in range(3):
                logging.getLogger("fedtail.t").warning("line %d of a slow disk", n)
            self.assertLess(time.monotonic() - start, 0.3)
            behind.flush()
        finally:
            behind.target.emit = real
        text = (folder / "latest.log").read_text("utf-8")
        self.assertIn("line 2 of a slow disk", text)
        self.assertIn("[MainThread]", text.split("line 0 of a slow disk")[0].rsplit("\n", 1)[-1])

    def test_a_crash_told_by_the_next_start(self):
        """The phone's Kotlin closed the app: its trace, handed over at the next start,
        lands in crash.log (the bug report takes it) and in the session log."""
        folder = diag.setup(self.paths, self.cfg)
        diag.earlier_crash("java.lang.IllegalStateException: boom\n")
        self.assertIn("IllegalStateException: boom", (folder / "crash.log").read_text())

    def test_log_stats_watchdog_report(self):
        folder = diag.setup(self.paths, self.cfg)
        diag.session_header("t")
        diag.add_stats("demo", lambda: {"things": 3})
        s = diag.log_stats()
        self.assertGreater(s["rss_mb"], 0)
        self.assertEqual(s["demo.things"], 3)

        dog = diag.Watchdog(0.2)
        dog.start()
        time.sleep(1.6)  # no beats: the GUI "hangs"
        dog.beat()
        dog.stop()
        self.assertEqual(folder, tmp_logs := Path(self._tmp.name) / "logs" / "t")
        # the watchdog's own thread writes its dump: on a slow machine that may still be
        # going on when the beat comes
        end = time.time() + 10
        while True:
            for h in logging.getLogger().handlers:
                h.flush()
            # every file of the session: a new hour starts a new one (15:00:00 in CI)
            text = "".join(f.read_text("utf-8")
                           for f in sorted(tmp_logs.glob("2[0-9][0-9][0-9]-*.log")))
            if "hasn't answered" in text or time.time() > end:
                break
            time.sleep(0.05)
        self.assertIn("session start", text)
        self.assertIn('"demo.things": 3', text)
        self.assertIn("hasn't answered", text)
        self.assertIn("responsive again", text)
        self.assertIn("thread MainThread", text)

        try:
            raise ValueError("boom")
        except ValueError:
            diag._excepthook(*sys.exc_info())
        for h in logging.getLogger().handlers:
            h.flush()
        self.assertIn("ValueError: boom", (folder / "latest.log").read_text("utf-8"))

        out = diag.bug_report(self.paths, self.paths.data_dir, cfg=self.cfg)
        with tarfile.open(out) as tar:
            names = tar.getnames()
            everything = b"".join(tar.extractfile(m).read() for m in tar.getmembers()
                                  if m.isfile())
        self.assertTrue(any(n.startswith("logs/20") and n.endswith(".log") for n in names))
        self.assertNotIn("logs/latest.log", names)  # the link, not a second copy
        self.assertIn("system.txt", names)
        self.assertIn("summary.md", names)  # the night in short, read first
        self.assertIn("config.toml", names)
        self.assertNotIn(b"SECRET", everything)  # the token never goes in

    def test_the_night_in_short(self):
        """30.10, the author: "I leave it on for the night, in the morning I give the
        archive" — the report's summary.md: the memory as smem says it at the start,
        lowest, highest and last, before and after reading, freezes, rounds, errors."""
        lines = [
            '2026-10-30 23:00:00.000 INFO    [s] fedtail.diag: stats {"rss_mb": 300.0, '
            '"uss_mb": 190.0, "pss_mb": 210.0, "core.polls": 1}',
            '2026-10-31 03:00:00.000 WARNING [m] fedtail.diag: GUI froze 464 ms: [-] x',
            '2026-10-31 07:00:00.000 INFO    [s] fedtail.diag: stats {"rss_mb": 320.0, '
            '"uss_mb": 200.0, "pss_mb": 220.0, "core.polls": 300}',
            '2026-10-31 07:05:00.000 INFO    [m] fedtail.diag: moment reading began '
            '{"rss_mb": 321.0, "uss_mb": 201.0, "pss_mb": 221.0, "quiet_hours": 8.1}',
            '2026-10-31 07:40:00.000 INFO    [p] fedtail.diag: moment reading ended '
            '{"rss_mb": 340.0, "uss_mb": 215.0, "pss_mb": 236.0, "marked": 412}',
            '2026-10-31 07:41:00.000 ERROR   [p] fedtail.core.app: boom']
        got = diag.night_summary(["\n".join(lines[:3]), "\n".join(lines[3:])])
        self.assertIn("From 2026-10-30 23:00:00 to 2026-10-31 07:41:00.", got)
        self.assertIn("| uss_mb | 190.0 | 190.0 | 200.0 | 200.0 |", got)
        self.assertIn("| 2026-10-31 07:05:00 | reading began | 201.0 | 221.0 | 321.0 |", got)
        self.assertIn("| 2026-10-31 07:40:00 | reading ended | 215.0 | 236.0 | 340.0 |", got)
        self.assertIn("Freezes: 1, the worst 464 ms", got)
        self.assertIn("Rounds: 300", got)
        self.assertIn("Warnings: 1, errors: 1", got)
        self.assertIn("Nothing in the logs", diag.night_summary([]))

    def test_reading_began_and_ended(self):
        from unittest import mock

        from fedtail.core.app import Core
        core = Core.__new__(Core)
        said = []
        clock = [10000.0]
        with mock.patch("fedtail.diag.moment", lambda name, **kw: said.append((name, kw))), \
                mock.patch("time.monotonic", lambda: clock[0]):
            core._reading_moment(3)       # the first marks: began
            clock[0] += 60
            core._reading_moment(2)
            clock[0] += 300
            core._reading_moment()        # a round, 5 min on: still reading
            clock[0] += 400
            core._reading_moment()        # 11 min without marks: ended
            clock[0] += 3700
            core._reading_moment(1)       # an hour's quiet and more: began again
        self.assertEqual([n for n, _kw in said],
                         ["reading began", "reading ended", "reading began"])
        self.assertEqual(said[1][1], {"minutes": 1.0, "marked": 5})

    def test_the_full_snapshot(self):
        """Debug ▸ "a full snapshot into an archive": the stacks, the stats and the census
        go into the log first (census(): the toolkit's widgets), then the report."""
        folder = diag.setup(self.paths, self.cfg)
        counted = []
        out = diag.full_snapshot(self.paths, self.cfg, census=lambda: counted.append(1),
                                 dest_dir=self.paths.data_dir)
        self.assertEqual(counted, [1])
        for h in logging.getLogger().handlers:
            h.flush()
        self.assertIn("full snapshot", (folder / "latest.log").read_text("utf-8"))
        with tarfile.open(out) as tar:
            self.assertIn("system.txt", tar.getnames())

    def test_debug_mode_switch(self):
        import fedtail
        self.assertTrue(diag.enabled({"debug": {"mode": "on"}}))
        self.assertFalse(diag.enabled({"debug": {"mode": "off"}}))
        self.assertTrue(diag.enabled({"debug": {"mode": "off"}}, forced=True))  # --debug
        keep = fedtail.__version__
        try:
            fedtail.__version__ = "1.2.0"
            self.assertFalse(diag.enabled({"debug": {"mode": "auto"}}))  # a release: quiet
            fedtail.__version__ = "1.3.0.dev4"
            self.assertTrue(diag.enabled({"debug": {"mode": "auto"}}))
            fedtail.__version__ = "0.9.0"
            self.assertFalse(diag.enabled({"debug": {"mode": "auto"}}))  # a release: quiet
        finally:
            fedtail.__version__ = keep
        cfg, _ = config.validate({"debug": {"mode": "off",
                                            "log_dir": str(Path(self._tmp.name) / "logs")}})
        folder = diag.setup(self.paths, cfg)
        self.assertEqual(folder, self.paths.data_dir / "logs")  # not the debugging folder
        self.assertFalse(diag.is_on())
        logging.getLogger("fedtail.x").info("chatter")
        logging.getLogger("fedtail.x").warning("trouble")
        for h in logging.getLogger().handlers:
            h.flush()
        text = (folder / "latest.log").read_text("utf-8")
        self.assertIn("trouble", text)
        self.assertNotIn("chatter", text)
        diag._state["dir"] = None
        diag._state["on"] = True

    def test_old_logs_go(self):
        """A new version starts with the last day of the old one's logs only; the logs
        the old default put in the home folder go too; the log goes to the data folder
        unless told otherwise."""
        from fedtail import version
        tmp = Path(self._tmp.name)
        keep = diag.OLD_LOG_DIR
        diag.OLD_LOG_DIR = str(tmp / "home-logs")
        try:
            old_home = tmp / "home-logs" / "t"
            old_home.mkdir(parents=True)
            (old_home / "2026-10-01_10-00-00.log").write_text("old", "utf-8")
            (old_home / "crash.log").write_text("old", "utf-8")
            # the old default in a config means the new default
            cfg, _ = config.validate({"debug": {"mode": "on", "log_dir": diag.OLD_LOG_DIR}})
            folder = self.paths.data_dir / "logs"
            folder.mkdir(parents=True)
            (folder / "version").write_text("0.0.1.dev1+gold\n", "utf-8")
            (folder / "2026-10-02_10-00-00.log").write_text("old", "utf-8")
            os.utime(folder / "2026-10-02_10-00-00.log", (1, 1))  # long ago: it goes
            # the hours before the update stay: the report sent after it is about them
            (folder / "2026-10-31_12-00-00.log").write_text("this morning", "utf-8")
            (folder / "fedtail.log").write_text("first versions' one file", "utf-8")
            (folder / "fedtail.log.1").write_text("old", "utf-8")
            (folder / "notes.txt").write_text("not ours", "utf-8")
            self.assertEqual(diag.setup(self.paths, cfg), folder)
            self.assertFalse(old_home.exists())  # and ~/fedtail-logs itself, empty now
            self.assertFalse((tmp / "home-logs").exists())
            self.assertFalse((folder / "2026-10-02_10-00-00.log").exists())
            self.assertTrue((folder / "2026-10-31_12-00-00.log").exists())
            self.assertEqual(list(folder.glob("fedtail.log*")), [])
            self.assertTrue((folder / "notes.txt").exists())  # not ours: left alone
            now = version.info()["version"].replace(" (dirty)", "")
            self.assertEqual((folder / "version").read_text("utf-8").strip(), now)
            # the same version again: this run's log stays
            for h in logging.getLogger().handlers:
                h.close()
            diag._state["dir"] = None
            for f in ("crash", "stacks"):
                diag._state[f].close()
                diag._state[f] = None
            ours = sorted(folder.glob("2*.log"))
            self.assertTrue(ours)
            diag.setup(self.paths, cfg)
            self.assertTrue(all(f.exists() for f in ours))
            # the terminal interface owns the screen: no log lines printed over it
            diag.quiet_console()
            self.assertFalse(any(getattr(h, "stream", None) is sys.stderr
                                 for h in logging.getLogger().handlers))
        finally:
            diag.OLD_LOG_DIR = keep
            diag._state["dir"] = None

    def test_stall_meter_says_where_the_gui_froze(self):
        meter = diag.StallMeter(100, interval=0.02)
        meter.start()
        try:
            meter.tick()
            with self.assertLogs("fedtail.diag", "WARNING") as caught:
                with diag.busy("lane home: draw"):
                    time.sleep(0.5)  # the "GUI thread" (this one) is stuck in our code
                meter.tick()
            line = caught.output[0]
            self.assertIn("GUI froze", line)
            self.assertIn("lane home: draw", line)
            self.assertIn("test_diag.py", line)  # where in the code it was
            self.assertEqual(meter.counts()["count"], 1)
            meter.tick()  # quick ticks: nothing more said
            self.assertEqual(meter.counts()["count"], 1)
        finally:
            meter.stop()

    def test_session_files_split_and_capped(self):
        folder = Path(self._tmp.name) / "split"
        folder.mkdir()
        old = folder / "2020-01-01_00-00-00.log"
        old.write_text("x" * 3 * 1024 * 1024, encoding="utf-8")
        keep = folder / "crash.log"
        keep.write_text("crash", encoding="utf-8")
        h = diag.SessionLog(folder, max_mb=0.001, keep_mb=1)
        self.assertFalse(old.exists())  # over the cap: the oldest goes
        self.assertTrue(keep.exists())  # never crash.log
        rec = logging.LogRecord("x", logging.INFO, "", 0, "y" * 300, None, None)
        first = h.path
        for _ in range(10):
            h.emit(rec)
        self.assertNotEqual(h.path, first)  # over log_mb: the next file
        # a symlink, or a hard link on Windows: the same file either way
        self.assertTrue(os.path.samefile(folder / "latest.log", h.path))
        h.hour = "1999010100"  # a new hour: a new file too
        before = h.path
        h.emit(rec)
        self.assertNotEqual(h.path, before)
        h.close()

    def test_latest_is_a_hard_link_without_symlinks(self):
        """Windows without developer mode can't make symlinks: latest.log is then a hard
        link to the current file and follows it to the next one."""
        from unittest import mock
        folder = Path(self._tmp.name) / "hard"
        folder.mkdir()
        with mock.patch.object(Path, "symlink_to", side_effect=OSError("no right")):
            h = diag.SessionLog(folder, max_mb=0.001, keep_mb=5)
            rec = logging.LogRecord("x", logging.INFO, "", 0, "y" * 300, None, None)
            h.emit(rec)
            latest = folder / "latest.log"
            self.assertFalse(latest.is_symlink())
            self.assertTrue(os.path.samefile(latest, h.path))
            self.assertIn("y" * 300, latest.read_text("utf-8"))
            first = h.path
            for _ in range(10):
                h.emit(rec)
            self.assertNotEqual(h.path, first)
            self.assertTrue(os.path.samefile(latest, h.path))  # moved on with it
            h.close()

    def test_memory_back_and_files_by_kind(self):
        freed = diag.trim_memory()
        self.assertTrue(freed is None or isinstance(freed, float))  # not glibc: None
        if os.path.isdir("/proc/self/fd"):
            with open(__file__, encoding="utf-8"):
                kinds = diag._fd_kinds()
            self.assertGreaterEqual(kinds.get("file", 0), 1)
            self.assertIn("fds_by_kind", diag.stats())

    def test_timed(self):
        with self.assertLogs("fedtail.diag", level="WARNING") as got:
            with diag.timed("slow thing", warn_s=0.01):
                time.sleep(0.05)
        self.assertIn("slow thing took", got.output[0])


if __name__ == "__main__":
    unittest.main()


class PrivacyInLogsTest(unittest.TestCase):
    def test_queries_never_reach_the_log(self):
        # a request's error names its whole address: a search's words, a signature
        from fedtail.diag import NoQueries, hide_queries
        for line, gone in (
                ("Max retries exceeded with url: /api/v2/search?q=my+secret&type=statuses",
                 "my+secret"),
                ("resolve https://x.example/media/a.png?X-Amz-Signature=abc: timeout", "abc"),
                ("web GET /api/lane?name=home -> 200", "name=home")):
            self.assertNotIn(gone, hide_queries(line))
        self.assertEqual(hide_queries("is this fine? yes"), "is this fine? yes")
        self.assertEqual(hide_queries("url: url: ?SECRET https://a?)https://b?SECRET"),
                         "url: url: ?… https://a?)https://b?…")
        rec = logging.LogRecord("x", logging.WARNING, __file__, 1, "failed: %s", (
            "with url: /api/v2/search?q=secret",), None)
        NoQueries().filter(rec)
        self.assertNotIn("secret", rec.getMessage())


class ApiPathTest(unittest.TestCase):
    def test_an_id_is_one_segment(self):
        from fedtail.protocols.mastodon.api import Api, seg

        class Session:
            headers = {}

            def request(self, method, url, **kw):
                self.url = url
                raise RuntimeError("stop here")
        s = Session()
        api = Api("https://srv.example", "tok", session=s)
        with self.assertRaises(RuntimeError):
            api.favourite("1/../../accounts/2/follow")
        self.assertEqual(s.url, "https://srv.example/api/v1/statuses/"
                                "1%2F..%2F..%2Faccounts%2F2%2Ffollow/favourite")
        self.assertEqual(seg("01HXYZ"), "01HXYZ")
        with self.assertRaises(ValueError):
            seg("..")


class SmapsTest(unittest.TestCase):
    def test_uss_and_pss_in_the_stats_line(self):
        """Linux: what the process holds alone (USS) and its share (PSS), with every
        stats line of the dev log (docs/en/dev/memory.md); elsewhere — nothing."""
        from fedtail import diag
        got = diag.smaps()
        if Path("/proc/self/smaps_rollup").exists():
            self.assertGreater(got["uss_mb"], 0)
            self.assertGreaterEqual(got["pss_mb"], got["uss_mb"])
            self.assertIn("uss_mb", diag.stats())
        with mock.patch.object(diag.Path, "read_text", side_effect=OSError):
            self.assertEqual(diag.smaps(), {})


SMAPS = """\
55d0-55d1 rw-p 00000000 00:00 0                          [heap]
Rss:                2048 kB
Private_Clean:         0 kB
Private_Dirty:      2048 kB
VmFlags: rd wr mr mw me ac
7f00-7f10 rw-p 00000000 00:00 0
Private_Clean:         0 kB
Private_Dirty:      4096 kB
7f10-7f20 r-xp 00000000 08:01 42   /usr/lib/x86_64-linux-gnu/libQt6Gui.so.6.8.2
Private_Clean:       512 kB
Private_Dirty:       512 kB
7f20-7f30 rw-s 00000000 00:05 7                          /dev/dri/renderD128
Private_Dirty:      1024 kB
7f30-7f40 rw-p 00000000 00:00 0                          [anon:dalvik-main space]
Private_Dirty:      3072 kB
7f40-7f50 rw-p 00000000 00:00 0                          [anon:scudo:primary]
Private_Dirty:      1024 kB
7f50-7f60 r--p 00000000 08:01 43                         /data/app/x/oat/arm64/base.odex
Private_Clean:       256 kB
7ffe-7fff rw-p 00000000 00:00 0                          [stack]
Private_Dirty:       128 kB
"""


class MemoryMapTest(unittest.TestCase):
    """08.11: a night's growth said only "rss_mb 337->938"; the breakdown says which
    part grew — the desktop's mappings and the phone's (ART's Java heap, scudo)."""

    def test_the_kinds(self):
        got = diag.memory_map(SMAPS)
        self.assertEqual(got["mem.heap_mb"], 2.0)
        self.assertEqual(got["mem.anon_mb"], 4.0)
        self.assertEqual(got["mem.libs_mb"], 1.0)
        self.assertEqual(got["mem.gpu_mb"], 1.0)
        self.assertEqual(got["mem.java_mb"], 3.0)
        self.assertEqual(got["mem.native_mb"], 1.0)
        self.assertEqual(got["mem.code_mb"], 0.2)
        self.assertEqual(got["mem.stack_mb"], 0.1)
        self.assertEqual(got["mem_libs"], {"libQt6Gui.so.6.8.2": 1.0})

    def test_this_process_and_the_allocator(self):
        if not os.path.exists("/proc/self/smaps"):
            self.skipTest("no /proc")
        got = diag.memory_map()
        self.assertGreater(got.get("mem.heap_mb", 0) + got.get("mem.anon_mb", 0), 0)
        info = diag.malloc_info()
        if info:  # glibc 2.33+
            self.assertGreater(info["malloc.used_mb"], 0)
        s = diag.stats()
        self.assertIn("py.blocks", s)

    def test_given_back_on_the_phone(self):
        """bionic has no malloc_trim: mallopt(M_PURGE_ALL), M_PURGE before Android 12."""
        calls = []

        class Bionic:
            def mallopt(self, what, value):
                calls.append(what)
                return 0  # M_PURGE_ALL not known (Android 10, 11)
        self.assertTrue(diag._give_back(Bionic()))
        self.assertEqual(calls, [diag.M_PURGE_ALL, diag.M_PURGE])

        class Nothing:
            pass
        self.assertFalse(diag._give_back(Nothing()))


@unittest.skipUnless(os.name == "posix" and sys.platform.startswith("linux"),
                     "signals to a process by hand; /proc to see it is ready")
class CtrlCWatchTest(unittest.TestCase):
    """27.11: the window stuck inside Qt holding Python's lock heard no Ctrl+C — only
    kill -9 ended it. The watch beside it (diag.watch_ctrl_c) hears the terminal's
    Ctrl+C: after a while it says the program hangs, one more ends it. Here a program
    that ignores Ctrl+C plays the hung one; the signals are sent as the terminal would."""

    def start(self, wait="0.4"):
        import signal
        import subprocess
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.stacks = Path(tmp.name) / "stacks.log"
        hung = subprocess.Popen([sys.executable, "-c",
                                 "import faulthandler, signal, sys, time\n"
                                 "signal.signal(signal.SIGINT, signal.SIG_IGN)\n"
                                 "f = open(sys.argv[1], 'w')\n"
                                 "faulthandler.register(signal.SIGUSR1, file=f)\n"
                                 "time.sleep(60)", str(self.stacks)])
        self.addCleanup(lambda: hung.poll() is None and hung.kill())
        watch = subprocess.Popen([sys.executable, "-I", "-S", "-c", diag._CTRL_C_WATCH,
                                  str(hung.pid), wait, "HUNG", "ENDED"],
                                 stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(lambda: watch.poll() is None and watch.kill())
        # Both ready. The watch: its second thread, started after its handler is set — not
        # "SIGINT is caught": Python's own handler is there from its first moments, and a
        # signal then ended the watch (CI, 25.12: no press could end the hung one after)
        def field(proc, name):
            status = Path(f"/proc/{proc.pid}/status").read_text()
            return next(x for x in status.splitlines() if x.startswith(name + ":")).split()[1]

        end = time.monotonic() + 10
        while time.monotonic() < end:
            if int(field(watch, "Threads")) > 1 and \
                    int(field(hung, "SigCgt"), 16) & (1 << (signal.SIGUSR1 - 1)):
                break
            time.sleep(0.02)
        else:
            self.fail("the watch or the hung one didn't start in 10 s")
        return hung, watch

    def test_twice_ends_a_hung_one(self):
        import signal
        hung, watch = self.start()
        watch.send_signal(signal.SIGINT)
        time.sleep(0.1)
        watch.send_signal(signal.SIGINT)  # too soon: it may be closing as it should
        time.sleep(0.6)
        self.assertIsNone(hung.poll())
        # pressed again till it goes, as a person would: under load (CI) the first
        # press reached its handler late, and one more at a fixed time was "too soon"
        # (08.12: 10 s of presses weren't enough on a loaded runner — 30 now)
        end = time.monotonic() + 30
        while hung.poll() is None and time.monotonic() < end:
            watch.send_signal(signal.SIGINT)
            try:
                hung.wait(0.5)
            except subprocess.TimeoutExpired:
                pass
        self.assertEqual(hung.wait(10), -signal.SIGKILL)
        watch.wait(5)
        err = watch.stderr.read().decode()
        self.assertIn("HUNG", err)
        self.assertIn("ENDED", err)
        self.assertIn("File", self.stacks.read_text())  # its stacks, before it went

    def test_it_goes_with_the_program(self):
        import signal
        hung, watch = self.start()
        watch.send_signal(signal.SIGINT)
        watch.stdin.close()  # the program ended (its end of the pipe closed)
        self.assertEqual(watch.wait(5), 0)
        self.assertIsNone(hung.poll())
        self.assertNotIn("HUNG", watch.stderr.read().decode())

    def test_not_without_a_terminal(self):
        with mock.patch.object(sys, "stdin", None):
            self.assertIsNone(diag.watch_ctrl_c(True, "h", "g"))
        with mock.patch.object(sys.stdin, "isatty", lambda: True):
            self.assertIsNone(diag.watch_ctrl_c(False, "h", "g"))
