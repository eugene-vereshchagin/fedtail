import re
import subprocess
import sys
import unittest
from pathlib import Path

from fedtail import __version__, i18n

ROOT = Path(__file__).resolve().parent.parent


class I18nTest(unittest.TestCase):
    def test_languages_have_same_keys(self):
        self.assertEqual(i18n.keys("ru"), i18n.keys("en"))

    def test_every_used_key_exists(self):
        used = set()
        prefixes = set()
        for f in (ROOT / "fedtail").rglob("*.py"):
            text = f.read_text("utf-8")
            used |= set(re.findall(r'\b_\("([a-z_0-9]+)"', text))
            prefixes |= set(re.findall(r'\b_\("([a-z_]+_)"\s*\+', text))
        known = i18n.keys("en")
        concrete = {k for k in used if k not in prefixes}
        self.assertEqual(concrete - known, set())
        for p in prefixes:
            self.assertTrue(any(k.startswith(p) for k in known), p)

    def test_months(self):
        i18n.setup("ru")
        self.assertEqual(len(i18n.months()), 12)
        self.assertEqual(i18n._("new_n", n=1), "1 новое")
        self.assertEqual(i18n._("new_n", n=3), "3 новых")
        self.assertEqual(i18n._("thread_info", n=2), "пост и 2 ответа")
        self.assertEqual(i18n._("thread_info", n=11), "пост и 11 ответов")
        self.assertEqual(i18n._("thread_info", n=21), "пост и 21 ответ")
        i18n.setup("xx")
        self.assertEqual(i18n._("thread_info", n=1), "post and 1 reply")


class VersionTest(unittest.TestCase):
    def test_compose(self):
        from fedtail.version import compose
        self.assertEqual(compose("0.2.0", 0, "abc"), "0.2.0")
        self.assertEqual(compose("0.3.0.dev0", 7, "abc"), "0.3.0.dev7+gabc")
        self.assertEqual(compose("0.2.0", 3, "abc"), "0.2.0+3.gabc")  # past it, not bumped


class CliTest(unittest.TestCase):
    def test_version(self):
        out = subprocess.run([sys.executable, "-m", "fedtail", "--version"], cwd=ROOT,
                             capture_output=True, text=True, check=True)
        self.assertIn("fedtail " + __version__.split(".dev")[0], out.stdout)

    def test_run_as_folder(self):
        out = subprocess.run([sys.executable, "fedtail", "--version"], cwd=ROOT,
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("fedtail " + __version__.split(".dev")[0], out.stdout)

    @unittest.skipUnless(sys.platform == "win32", "the Start menu: Windows")
    def test_install_start_menu(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            import site
            # pip's user installs live under %APPDATA% too: keep them in sight
            env = dict(os.environ, APPDATA=d, PYTHONUSERBASE=site.getuserbase())
            out = subprocess.run([sys.executable, "-m", "fedtail", "--install-desktop",
                                  "--profile", "croco"], cwd=ROOT, env=env,
                                 capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            link = Path(d) / "Microsoft/Windows/Start Menu/Programs/fedtail-croco.lnk"
            self.assertTrue(link.exists())

    @unittest.skipIf(sys.platform == "win32", "a .desktop entry: Linux and the like")
    def test_install_desktop(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            env = dict(os.environ, XDG_DATA_HOME=d)
            out = subprocess.run([sys.executable, "-m", "fedtail", "--install-desktop",
                                  "--profile", "croco"], cwd=ROOT, env=env,
                                 capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            entry = (Path(d) / "applications" / "online.dmesg.fedtail.croco.desktop"
                     ).read_text("utf-8")
            self.assertIn("-m fedtail --profile croco", entry)
            self.assertIn(f"Path={ROOT}", entry)
            # a full path: Plasma doesn't have to find it in a cached icon theme
            self.assertIn("Icon=" + str(Path(d) / "icons/hicolor/512x512/apps/fedtail.png"),
                          entry)
            png = Path(d) / "icons/hicolor/512x512/apps/fedtail.png"
            self.assertTrue(png.read_bytes().startswith(b"\x89PNG"))  # the opossum

    def test_bug_report_flag(self):
        import os
        import tarfile
        import tempfile
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            env = dict(os.environ, HOME=d, USERPROFILE=d,  # the home on Windows
                       XDG_DATA_HOME=d + "/data", XDG_CONFIG_HOME=d + "/cfg")
            out = subprocess.run([sys.executable, "-m", "fedtail", "--bug-report"], cwd=ROOT,
                                 env=env, capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            [archive] = Path(d).glob("fedtail-report-default-*.tar.gz")
            with tarfile.open(archive) as tar:
                self.assertIn("system.txt", tar.getnames())

    def test_update_config_flag(self):
        import tempfile
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            cfg = Path(d) / "c.toml"
            cfg.write_text('[ui]\ntheme = "terminal"\n', encoding="utf-8")
            out = subprocess.run([sys.executable, "-m", "fedtail", "-c", str(cfg), "-d", d,
                                  "--update-config"], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("card.actions", out.stdout)
            self.assertTrue((Path(d) / "c.toml.bak").exists())
            self.assertTrue((Path(d) / "config.example.ru.toml").exists())
            self.assertTrue((Path(d) / "config.example.en.toml").exists())
            self.assertFalse((Path(d) / "config.example.toml").exists())
            self.assertIn("\nactions = ", cfg.read_text("utf-8"))

    def test_look_alone_says_which(self):
        """08.12: `fedtail --look` alone was "expected one argument"; now it says which
        look the config makes and how to write one, the file untouched."""
        import tempfile
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            cfg = Path(d) / "c.toml"
            cfg.write_text('[ui]\ntheme = "terminal"\n', encoding="utf-8")
            run = [sys.executable, "-m", "fedtail", "-c", str(cfg), "-d", d, "--look"]
            out = subprocess.run(run, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("the look now: full", out.stdout)
            self.assertIn("--look full|standard|minimal", out.stdout)
            self.assertEqual(cfg.read_text("utf-8"), '[ui]\ntheme = "terminal"\n')
            subprocess.run(run + ["minimal"], cwd=ROOT, capture_output=True, check=True)
            out = subprocess.run(run, cwd=ROOT, capture_output=True, text=True)
            self.assertIn("the look now: minimal", out.stdout)

    def test_bad_config_is_explained(self):
        import tempfile
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            cfg = Path(d) / "c.toml"
            cfg.write_text('[feed]\norder = "sideways"\n', encoding="utf-8")
            out = subprocess.run([sys.executable, "-m", "fedtail", "-c", str(cfg), "-d", d],
                                 cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(out.returncode, 2)
            self.assertIn("reading.order", out.stderr)


if __name__ == "__main__":
    unittest.main()
