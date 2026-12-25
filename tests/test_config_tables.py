"""Arrays of tables ([[lanes.custom]]) written by config_edit: the lane editor and the
sync of lanes put the user's lanes into config.toml through it."""

import tempfile
import tomllib
import unittest
from pathlib import Path

from fedtail.core import config_edit

TEXT = '''[ui]
theme = "paper"

[lanes]
preset = "fedtail"
custom = []

# my posts, the way I like them
[[lanes.custom]]
name = "posts"
any = [{ author = "me" }]

# a note about the next one
[[lanes.custom]]
name = "old"
any = [{}]

[feed]
page_size = 40
'''


class TablesTest(unittest.TestCase):
    def test_replaced_in_place(self):
        new = [{"name": "posts", "icon": "my_posts", "any": [{"author": "me"}]},
               {"name": "pics", "title": {"en": "Pictures"},
                "any": [{"has": "image"}, {"has": "video"}], "none": [{"author": "bot"}]}]
        text = config_edit.set_tables(TEXT, "lanes", "custom", new)
        got = tomllib.loads(text)
        self.assertEqual(got["lanes"]["custom"], new)
        self.assertEqual(got["feed"]["page_size"], 40)
        self.assertEqual(got["ui"]["theme"], "paper")
        self.assertIn("# my posts, the way I like them", text)
        self.assertLess(text.index("name = \"pics\""), text.index("[feed]"))
        self.assertIn("#custom = []", text)  # TOML won't have both

    def test_none_left(self):
        text = config_edit.set_tables(TEXT, "lanes", "custom", [])
        self.assertNotIn("[[lanes.custom]]", text)
        self.assertEqual(tomllib.loads(text)["feed"]["page_size"], 40)

    def test_into_a_file_without_any(self):
        text = config_edit.set_tables("[ui]\ntheme = \"paper\"\n", "lanes", "custom",
                                      [{"name": "x", "any": [{}]}])
        self.assertEqual(tomllib.loads(text)["lanes"]["custom"], [{"name": "x", "any": [{}]}])

    def test_save_checks_what_it_wrote(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "config.toml"
            f.write_text(TEXT, "utf-8")
            new = [{"name": "posts", "any": [{"author": "me"}]}]
            cfg, _w = config_edit.save(f, {("lanes", "custom"): new,
                                           ("lanes", "enabled"): ["home", "posts"]})
            self.assertEqual(cfg["lanes"]["enabled"], ["home", "posts"])
            self.assertEqual(tomllib.loads(f.read_text("utf-8"))["lanes"]["custom"], new)



class NamesTest(unittest.TestCase):
    """Tables whose names TOML wants in quotes, or with a "-": a lane's words."""
    TEXT = ('[lanes]\npreset = "fedtail"\n\n[[lanes.custom]]\nname = "друзья"\nany = [\n'
            '  { author = "me" },\n]\n\n# my words\n[lanes.words."друзья"]\ntitle = "Свои"\n\n'
            '[ lanes . words . my-lane ]  # mine\ntitle = "My"\n\n[ui]  # the window\n'
            'theme = "paper"\n')

    def test_a_lane_changed_leaves_the_words(self):
        import tempfile
        path = Path(tempfile.mkdtemp()) / "config.toml"
        path.write_text(self.TEXT, "utf-8")
        for custom in ([{"name": "друзья", "any": [{"author": "followed"}]}], []):
            config_edit.save(path, {("lanes", "custom"): custom})
            got = tomllib.loads(path.read_text("utf-8"))
            self.assertEqual(got["lanes"]["words"],
                             {"друзья": {"title": "Свои"}, "my-lane": {"title": "My"}})
            self.assertEqual(got["ui"], {"theme": "paper"})
            self.assertIn("# my words", path.read_text("utf-8"))

    def test_nothing_else_may_change(self):
        """Whatever the writer didn't understand: said, the file as it was."""
        new = config_edit.apply(self.TEXT, {("ui", "theme"): "dark"})
        config_edit.check(new, {("ui", "theme"): "dark"}, self.TEXT)
        with self.assertRaises(config_edit.SaveError):
            config_edit.check(new.replace('title = "My"', ""), {("ui", "theme"): "dark"},
                              self.TEXT)

    def test_a_lane_s_own_tables_go_with_it(self):
        text = ('[lanes]\npreset = "fedtail"\n\n[[lanes.custom]]\nname = "x"\n\n'
                '[[lanes.custom.any]]\nauthor = "me"\n\n[[lanes.custom]]\nname = "y"\n'
                '[[lanes.custom.any]]\nhas = "image"\n\n# the window\n[ui]\ntheme = "paper"\n')
        for custom in ([{"name": "x", "any": [{"author": "followed"}]}], []):
            change = {("lanes", "custom"): custom}
            new = config_edit.apply(text, change)
            config_edit.check(new, change, text)
            self.assertIn("# the window", new)

    def test_marks_that_end_no_line_and_no_number(self):
        from fedtail.core import config, config_update
        text = ('# a note\u2028goes on\u0085so\n[ui]\ntheme = "paper"\n\n[mine]\nx = nan\n'
                'y = [1, nan]\n')
        change = {("ui", "theme"): "dark", ("post", "quote_prefix"): "\x7f> "}
        new = config_edit.apply(text, change)
        config_edit.check(new, change, text)
        self.assertIn("# a note\u2028goes on\u0085so\n", new)
        for how in (config_update.rebuild, config_update.update):
            got = tomllib.loads(how(new, config.example_text("en")))
            self.assertEqual(config.validate(got)[0]["ui"]["theme"], "dark")

    def test_a_set_of_a_name_in_quotes(self):
        lanes = [{"name": "x", "any": [{"author": "me"}]}]
        change = {("lanes", "sets.мой набор"): lanes}
        new = config_edit.apply(self.TEXT, change)
        config_edit.check(new, change, self.TEXT)
        self.assertEqual(tomllib.loads(new)["lanes"]["sets"], {"мой набор": lanes})

    def test_rebuilt_and_brought_up_to_date(self):
        from fedtail.core import config, config_update
        example = config.example_text("en")
        words = tomllib.loads(self.TEXT)["lanes"]["words"]
        for how in (config_update.rebuild, config_update.update):
            got = tomllib.loads(how(self.TEXT, example))
            self.assertEqual(got["lanes"]["words"], words, how)
            self.assertEqual(config.validate(got)[0]["ui"]["theme"], "paper")
        self.assertEqual(tomllib.loads("x = " + config_update._toml({"a б": {"c-d": 1}})),
                         {"x": {"a б": {"c-d": 1}}})


if __name__ == "__main__":
    unittest.main()
