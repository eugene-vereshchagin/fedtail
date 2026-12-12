"""The looks (core/looks.py): a group of the display's keys written into config.toml at
once — ordinary keys, the comments kept, each changeable after; the look is read back
from the keys. Also the settings' words (common/settings) and the settings place's row."""

import tempfile
import tomllib
import unittest
from pathlib import Path
from types import SimpleNamespace

from fedtail import i18n
from fedtail.core import config, looks
from fedtail.core import config_edit as ce
from fedtail.frontends.common import settings
from fedtail.frontends.common.places import Places

USER = """# my own notes up here
[appearance]
theme = "nord"   # nord, really

[card]
# my buttons
post_buttons = ["reply", "like"]
"""

MINIMAL = {
    ("ui", "post_buttons"): [], ("ui", "post_counts"): False, ("ui", "post_parts"): ["time"],
    ("ui", "visibility_mark"): "private", ("ui", "hover_tools"): [],
    ("ui", "bookmark_button"): False, ("ui", "lane_tools"): ["filters"],
    ("ui", "sidebar_parts"): ["counts"], ("ui", "status_bar"): "messages",
    ("ui", "tab_close"): False, ("post", "editor_parts"): ["visibility"],
    ("post", "char_counter"): "near", ("post", "format_bar"): "off",
    ("tui", "key_hints"): False, ("tv", "shadows"): False, ("tv", "desk"): False,
    ("feed", "older_ahead"): True,
}


def read(path):
    return config.validate(tomllib.loads(Path(path).read_text("utf-8")))[0]


class LooksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "config.toml"
        self.path.write_text(USER, "utf-8")

    def test_minimal_is_these_keys_and_nothing_else(self):
        self.assertEqual(looks.keys_of("minimal"), MINIMAL)
        self.assertEqual(set(looks.keys_of("full")), set(MINIMAL))

    def test_minimal_never_cuts_off_the_older_posts(self):
        """"Older…" is the one way to older posts: a look without it has them come by themselves."""
        keys = looks.keys_of("minimal")
        self.assertTrue("older" in keys[("ui", "lane_tools")] or keys[("feed", "older_ahead")])

    def test_full_is_the_defaults(self):
        self.assertEqual(looks.keys_of("full"),
                         {(s, k): config.DEFAULTS[s][k] for s, k in MINIMAL})
        self.assertEqual(looks.current(config.DEFAULTS), "full")

    def test_standard_is_the_keys_of_the_same_set_in_between(self):
        """What Mastodon's web page and Tusky show: reply, boost, like and ⋯, no thread
        button, no hover tools; every value one the config accepts."""
        std = looks.keys_of("standard")
        self.assertEqual(set(std), set(MINIMAL))
        self.assertEqual(std[("ui", "post_buttons")], ["reply", "boost", "like", "more"])
        self.assertEqual(std[("ui", "hover_tools")], [])
        self.assertTrue(std[("ui", "bookmark_button")] and std[("ui", "post_counts")])
        self.assertEqual(looks.NAMES, ("full", "standard", "minimal"))
        for (s, k), v in std.items():
            self.assertEqual(type(v), type(config.DEFAULTS[s][k]), f"{s}.{k}")
            if (s, k) in config.CHOICES:
                self.assertIn(v, config.CHOICES[(s, k)], f"{s}.{k}")
        self.assertNotEqual(std, looks.keys_of("full"))
        self.assertNotEqual(std, looks.keys_of("minimal"))

    def test_standard_is_written_and_read_back(self):
        changed = looks.apply(self.path, "standard")
        cfg = read(self.path)
        self.assertEqual(looks.current(cfg), "standard")
        self.assertIn("ui.hover_tools", changed)
        self.assertEqual(cfg["ui"]["post_buttons"], ["reply", "boost", "like", "more"])
        self.assertNotEqual(cfg["ui"]["post_buttons"], config.DEFAULTS["ui"]["post_buttons"])
        self.assertIn("# my own notes up here", self.path.read_text("utf-8"))
        looks.apply(self.path, "full")
        self.assertEqual(looks.current(read(self.path)), "full")

    def test_minimal_writes_the_keys_and_keeps_the_comments(self):
        changed = looks.apply(self.path, "minimal")
        cfg = read(self.path)
        for (s, k), v in MINIMAL.items():
            self.assertEqual(cfg[s][k], v, f"{s}.{k}")
        self.assertEqual(looks.current(cfg), "minimal")
        self.assertIn("ui.post_counts", changed)
        text = self.path.read_text("utf-8")
        self.assertIn("# my own notes up here", text)
        self.assertIn('theme = "nord"   # nord, really', text)
        self.assertEqual(looks.current_of_text(text), "minimal")
        # "the look" is not a key of its own
        self.assertNotIn("look", {k for t in tomllib.loads(text).values() for k in t})

    def test_the_keys_that_were_already_so_are_not_in_the_changed(self):
        looks.apply(self.path, "minimal")
        self.assertEqual(looks.apply(self.path, "minimal"), [])

    def test_full_puts_the_defaults_back(self):
        looks.apply(self.path, "minimal")
        changed = looks.apply(self.path, "full")
        cfg = read(self.path)
        self.assertEqual(looks.current(cfg), "full")
        self.assertEqual(cfg["ui"]["post_buttons"], config.DEFAULTS["ui"]["post_buttons"])
        self.assertEqual(set(changed), {f"{s}.{k}" for s, k in MINIMAL})
        self.assertIn("# my own notes up here", self.path.read_text("utf-8"))

    def test_a_change_after_a_look_makes_it_custom(self):
        looks.apply(self.path, "minimal")
        ce.save(self.path, {("ui", "post_buttons"): ["reply"]})
        self.assertEqual(looks.current(read(self.path)), "")
        looks.apply(self.path, "full")
        ce.save(self.path, {("ui", "tab_close"): False})
        self.assertEqual(looks.current_of_text(self.path.read_text("utf-8")), "")

    def test_not_a_look(self):
        with self.assertRaises(KeyError):
            looks.apply(self.path, "huge")
        self.assertEqual(self.path.read_text("utf-8"), USER)
        self.assertEqual(looks.current_of_text("not = [toml"), "")


class LooksSettingsTest(unittest.TestCase):
    def setUp(self):
        i18n.setup("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "config.toml"
        self.file.write_text(config.example_text("en"), "utf-8")
        self.view = SimpleNamespace(paths=SimpleNamespace(config_file=self.file),
                                    supports=lambda _x: True, lane_title=lambda _n: None)

    def test_the_words_and_the_restart_notice(self):
        self.assertEqual(settings.look_now(self.view), "full")
        self.assertEqual(settings.look_words(self.view), i18n._("look_label"))
        words = settings.apply_look(self.view, "minimal")
        self.assertIn(i18n._("settings_after_restart"), words)  # read at the start
        self.assertEqual(settings.look_now(self.view), "minimal")
        ce.save(self.file, {("ui", "tab_close"): True})
        self.assertEqual(settings.look_now(self.view), "")
        self.assertIn(i18n._("look_custom"), settings.look_words(self.view))

    def test_the_settings_place_offers_it(self):
        places = Places(self.view)
        page = places.page("settings")
        row = next(r for r in page.rows if r.key == "_look")
        self.assertEqual([b.label.lstrip("✓ ") for b in row.buttons],
                         [w for _n, w in settings.look_names()])
        self.assertTrue(all(b.tip for b in row.buttons))
        self.assertTrue(row.buttons[0].label.startswith("✓"))  # Full: the file's keys
        out = places.act(*row.buttons[2].act)
        self.assertEqual(settings.look_now(self.view), "minimal")
        self.assertTrue(out.message and out.refresh)
        page = places.page("settings")
        row = next(r for r in page.rows if r.key == "_look")
        self.assertTrue(row.buttons[2].label.startswith("✓"))


if __name__ == "__main__":
    unittest.main()
