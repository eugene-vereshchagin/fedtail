"""A dev version's log holds what a bug report would add (diag.debug_context)."""

import logging
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fedtail import diag
from fedtail.core import config, paths


class DebugContextTest(unittest.TestCase):
    def test_log_holds_the_report(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            p = paths.resolve("t", config=str(Path(d) / "c.toml"), data=str(Path(d) / "data"))
            p.config_file.write_text('[ui]\ntheme = "point"\n', "utf-8")
            cfg, _w = config.validate({"ui": {"theme": "point"}})
            with mock.patch.object(diag, "is_on", return_value=True), \
                    self.assertLogs("fedtail", logging.INFO) as got:
                diag.debug_context(p, cfg, "gtk")
            text = "\n".join(got.output)
            self.assertIn("frontend gtk", text)
            self.assertIn("python", text)
            self.assertIn('"ui.theme": "point"', text)
            self.assertIn('theme = "point"', text)  # the config file itself
            with mock.patch.object(diag, "is_on", return_value=False):
                with self.assertNoLogs("fedtail", logging.INFO):
                    diag.debug_context(p, cfg, "qt")

    def test_changed_options(self):
        cfg, _w = config.validate({})
        self.assertEqual(diag.changed_options(cfg), {})
        cfg, _w = config.validate({"feed": {"order": "newest_first"}})
        self.assertEqual(diag.changed_options(cfg), {"feed.order": "newest_first"})


class SecretsTest(unittest.TestCase):
    """The config's secrets — an API key, a proxy's or a WebDAV address's password — go
    into neither the log nor the bug report as they are."""

    def tearDown(self):  # whatever a test did, no proxy is left for the next ones
        import os
        for name in config._PROXY_VARS:
            self.assertNotIn("proxy.example", os.environ.get(name, ""))

    TEXT = ('[feed]\ntranslate_key = "sk-live-123"\ntranslate_url = "https://t.example"\n'
            '[net]\nproxy = "socks5h://me:hunter2@proxy.example:1080"\n'
            '[sync]\nwebdav = "https://bob:pw@dav.example/fedtail"\n')

    def test_the_text_and_the_options(self):
        got = diag.redact_config(self.TEXT)
        for secret in ("sk-live-123", "hunter2", "me:", "bob:pw"):
            self.assertNotIn(secret, got)
        self.assertIn('translate_key = "***"', got)
        self.assertIn("socks5h://***@proxy.example:1080", got)
        self.assertIn('translate_url = "https://t.example"', got)  # the rest as it is
        self.assertEqual(diag.redact_config('translate_key = ""\n'), 'translate_key = ""\n')
        cfg, _w = config.validate({"feed": {"translate_key": "sk-live-123"},
                                   "net": {"proxy": "http://me:hunter2@p.example:3128"}})
        opts = diag.changed_options(cfg)
        self.assertEqual(opts["feed.translate_key"], "***")
        self.assertEqual(opts["net.proxy"], "http://***@p.example:3128")
        self.assertEqual(diag.redact({"translate_key": "x", "l": ["ftp://a:b@h"]}),
                         {"translate_key": "***", "l": ["ftp://***@h"]})

    def test_every_way_toml_has_to_write_it(self):
        for line in ('feed.translate_key = "SECRET"', 'feed = { translate_key = "SECRET" }',
                     '[feed]\n"translate_key" = "SECRET"', '[feed]\ntranslate_key = """SECRET"""',
                     "[feed]\ntranslate_key = '''\nSECRET'''", '#translate_key = "SECRET"',
                     '[net]\nproxy = "http://me:p@SECRET@h.example:1"',
                     '[net]\nproxy = "http:\\u002f/me:SECRET@h.example:1"',
                     '[[x]]\nsource = "rss:https://h.example/f.atom?token=SECRET"',
                     '[feed]\ntranslate_key = "SECRET',
                     '[feed]\ntranslate_key = "x"  # was "SECRET"',
                     '[feed]\ntranslate_key = ""  # SECRET', '# translate_key = SECRET',
                     '# "translate_key" = "SECRET"', '# feed.translate_key = "SECRET"',
                     '# old: translate_key = "SECRET"', '# translate_key = """SECRET"""',
                     '# translate_key = "a\\"SECRET"',
                     '[net]\nproxy = "socks5h://me:a\'SECRET@h.example:1"',
                     '# proxy = "socks5h://me:a\'SECRET@h.example:1"',
                     '[net]\nproxy = "socks5h://me:a/SECRET@h.example:1"',
                     '[net]\nproxy = "me:SECRET@h.example:1"',
                     '# proxy = "me:SECRET@h.example:1"',
                     '[[x]]\nsource = "https://h.example/f?a=\'&token=SECRET"',
                     '[[x]]\nsource = "https://h.example/f?a=(b)&token=SECRET"',
                     '[[x]]\nsource = "feed://h.example/f?token=SECRET"',
                     '[x]\n"https://h.example/f?token=SECRET" = 1',
                     '[net]\nproxy = "http://h:1"  # was socks5h://me:a/SECRET@h:1',
                     '[net]\nproxy = ""  # me:SECRET@h:1', 'a = 1  # feed://h/f?token=SECRET',
                     "a = 1  # https://h/f?a='&token=SECRET", '# TRANSLATE_KEY = "SECRET"',
                     '# translate_key = """\n# SECRET\n# """', '# translate_key =\n# SECRET',
                     'a = """x""""  # me:SECRET@h:1', "a = '''x\n# y''''' # me:SECRET@h:1",
                     '[a]\nwebdav = "https://me:a#SECRET@h/x"',
                     '[a]\nwebdav = "https://me:a/SECRET@h/x"',
                     '[net]\nproxy = "http://me:a SECRET@h:1"',
                     '[x]\nsource = "rss:https://SECRET@h.example/feed/@bob"',
                     '[net]\nproxy = ["me:SECRET@h:1"]', '[net]\nproxy2 = "me:SECRET@h:1"',
                     '[a]\nsource = "https://h.example/f?q=a b&token=SECRET"'):
            got = diag.redact_config("# mine\n" + line + "\n")
            self.assertNotIn("SECRET", got, line)
            self.assertTrue(got.strip(), line)

    def test_the_changed_options(self):
        got = diag.changed_options({"net": {"proxy": "me:a/SECRET@h.example:1"},
                                    "feed": {"translate_key": "SECRET"}})
        self.assertEqual(got, {"net.proxy": "***@h.example:1", "feed.translate_key": "***"})

    def test_no_text_holds_it_up(self):
        import time
        for bad in ("a", "a.", "https://x", "http://a@", "a?", "://", "@", "http://a?"):
            start = time.monotonic()
            diag.redact(bad * (30000 // len(bad)))
            diag.redact_config(f'a = "{bad * (30000 // len(bad))}"')
            self.assertLess(time.monotonic() - start, 2, bad)

    def test_an_address_with_no_secret_stays(self):
        for text in ("https://h.example/@bob", "https://h.example/x#y", "#ff00aa", "@bob@h"):
            self.assertEqual(diag.redact(text), text)
            self.assertIn(text, diag.redact_config(f'a = "{text}"  # note'))

    def test_a_text_with_no_secret_stays_a_text(self):
        for lang in ("en", "ru"):
            text = (Path(diag.__file__).parent / "data" / f"config.example.{lang}.toml"
                    ).read_text("utf-8")
            got = diag.redact_config(text)
            self.assertNotIn("# as fedtail reads it", got)
            self.assertGreater(len(got.splitlines()), 300)
            self.assertIn('translate_key = ""', got)

    def test_the_command_line(self):
        from fedtail.frontends import cli
        self.assertEqual(diag.COMMAND_WORDS, (*cli.COMMANDS, "open"))
        for args, want in ((["sync", "join", "SECRET"], "sync …"),
                           (["--debug", "post", "SECRET words"], "--debug post …"),
                           (["--ui", "tv", "-p=work", "--theme=dark"],
                            "--ui tv -p=work --theme=dark"),
                           (["--sync-key=SECRET", "SECRET", "tail"], "… tail"), ([], "")):
            self.assertEqual(diag.safe_args(args), want)
            with mock.patch("sys.argv", ["fedtail", *args]), \
                    self.assertLogs("fedtail.diag", "INFO") as logs:
                diag.session_header("t")
            self.assertNotIn("SECRET", logs.output[0])

    def test_not_in_the_log_nor_the_report(self):
        import tarfile
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            p = paths.resolve("t", config=str(Path(d) / "c.toml"), data=str(Path(d) / "data"))
            p.config_file.write_text(self.TEXT, "utf-8")
            import tomllib  # validate, not load: load puts net.proxy into the environment
            cfg, _w = config.validate(tomllib.loads(self.TEXT))
            with mock.patch.object(diag, "is_on", return_value=True), \
                    self.assertLogs("fedtail", logging.INFO) as got:
                diag.debug_context(p, cfg, "qt")
            text = "\n".join(got.output)
            for secret in ("sk-live-123", "hunter2", "bob:pw"):
                self.assertNotIn(secret, text)
            out = diag.bug_report(p, d, cfg)
            with tarfile.open(out) as tar:
                kept = tar.extractfile("config.toml").read().decode()
                self.assertIn("system.txt", tar.getnames())
            for secret in ("sk-live-123", "hunter2", "bob:pw"):
                self.assertNotIn(secret, kept)
            self.assertIn("proxy.example", kept)


if __name__ == "__main__":
    unittest.main()
