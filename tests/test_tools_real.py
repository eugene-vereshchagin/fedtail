"""tools/real.py, the dev tools' --real: the copy of your profile they run on."""

import os
import tempfile
import unittest
from pathlib import Path

from .test_core import TmpDir


class RealCopyTest(TmpDir):
    def test_the_copy_never_syncs(self):
        """13.12: the sync key is never copied (AGENTS.md), so a profile with sync on
        filled every --real report with "no key on this device" over the problems worth
        reading. The copy's settings have no sync place; the rest is the profile's."""
        from tools import real
        (self.tmp / "config.toml").write_text(
            '[sync]\nurl = "https://sync.example"\n'
            '[ui]\ntheme = "point"\n', "utf-8")
        cfg = real.config({"dir": self.tmp, "profile": ""}, ui={"layout": "single"})
        self.assertEqual((cfg["sync"]["url"], cfg["sync"]["folder"], cfg["sync"]["webdav"]),
                         ("", "", ""))
        self.assertEqual(cfg["ui"]["theme"], "point")
        self.assertEqual(cfg["ui"]["layout"], "single")


class CopyGoesTest(unittest.TestCase):
    ROOT = Path(__file__).resolve().parent.parent

    def test_the_copy_goes_with_the_tool(self):
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / "data" / "fedtail" / "default"
            data.mkdir(parents=True)
            (data / "auth.json").write_text("{}")
            code = ("import sys; sys.path.insert(0, sys.argv[1]); from tools import real; "
                    "s = real.snapshot(sys.argv[2], ['x', '--real']); "
                    "assert (s['dir'] / 'data' / 'auth.json').exists()")
            subprocess.run([sys.executable, "-c", code, str(self.ROOT), str(Path(d) / "t")],
                           check=True, stdout=subprocess.DEVNULL,
                           env=dict(os.environ, XDG_DATA_HOME=str(Path(d) / "data"),
                                    XDG_CONFIG_HOME=str(Path(d) / "config")))
            self.assertFalse((Path(d) / "t" / "real").exists())
            self.assertTrue((data / "auth.json").exists())

    @unittest.skipIf(os.name == "nt", "no such signals")
    def test_the_copy_goes_with_a_tool_stopped(self):
        import signal
        import subprocess
        import sys
        for sig in (signal.SIGTERM, signal.SIGHUP):
            with tempfile.TemporaryDirectory() as d:
                data = Path(d) / "data" / "fedtail" / "default"
                data.mkdir(parents=True)
                (data / "auth.json").write_text("{}")
                code = ("import sys, time; sys.path.insert(0, sys.argv[1]); from tools import "
                        "real; real.snapshot(sys.argv[2], ['x', '--real']); print('ready', "
                        "flush=True); time.sleep(60)")
                with subprocess.Popen(
                        [sys.executable, "-c", code, str(self.ROOT), str(Path(d) / "t")],
                        stdout=subprocess.PIPE, text=True,
                        env=dict(os.environ, XDG_DATA_HOME=str(Path(d) / "data"),
                                 XDG_CONFIG_HOME=str(Path(d) / "config"))) as p:
                    while "ready" not in p.stdout.readline():
                        self.assertIsNone(p.poll())
                    self.assertTrue((Path(d) / "t" / "real").exists())
                    p.send_signal(sig)
                self.assertFalse((Path(d) / "t" / "real").exists(), sig)

    def test_every_folder_of_the_tools_is_tidied_up(self):
        import re

        from tools import selfcheck
        names = {n for f in (self.ROOT / "tools").glob("*.py")
                 for n in re.findall(r"""mkdtemp\(prefix=f?["']([^"'{]+)""", f.read_text("utf-8"))}
        self.assertIn("fedtail-tabs-", names)
        self.assertEqual([n for n in names if not n.startswith(selfcheck.TEMP_PREFIXES)], [])

if __name__ == "__main__":
    unittest.main()
