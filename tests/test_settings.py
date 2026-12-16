"""The settings window's ground (core/config_edit.py, frontends/common/settings.py, the
"settings" place): config.toml stays the one place the settings live, and a change
touches that one line and nothing else."""

import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from types import SimpleNamespace

from fedtail import i18n
from fedtail.core import config
from fedtail.core import config_edit as ce
from fedtail.frontends.common import settings
from fedtail.frontends.common.places import Places

USER = """# my own notes up here
[appearance]
# the theme I like
theme = "nord"   # nord, really
#font_size = 0

[window]
columns = [
    "home",
    "local",  # two of them
]

[reading]
order = "oldest_first"
"""

# a file of 0.20 and before: the same options in their older places
OLD = """[ui]
# the theme I like
theme = "nord"
esc = "tray"

[feed]
order = "oldest_first"
"""


def changed_lines(a, b):
    import difflib
    return [x for x in difflib.unified_diff(a.splitlines(), b.splitlines(), n=0, lineterm="")
            if x[:1] in "+-" and not x.startswith(("+++", "---"))]


class EditTest(unittest.TestCase):
    def setUp(self):
        self.ex = config.example_text("en")

    def test_a_set_line_changes_and_nothing_else(self):
        out = ce.set_value(USER, "appearance", "theme", "paper")
        self.assertEqual(changed_lines(USER, out), ['-theme = "nord"   # nord, really',
                                                    '+theme = "paper"'])

    def test_a_list_over_several_lines_becomes_one(self):
        out = ce.set_value(USER, "window", "columns", ["home"])
        self.assertEqual(tomllib.loads(out)["window"]["columns"], ["home"])
        self.assertNotIn("two of them", out)
        self.assertIn("[reading]", out)
        self.assertEqual(tomllib.loads(out)["reading"]["order"], "oldest_first")

    def test_commented_out_is_switched_on_in_place(self):
        out = ce.set_value(USER, "appearance", "font_size", 12)
        self.assertEqual(changed_lines(USER, out), ["-#font_size = 0", "+font_size = 12"])

    def test_not_mentioned_goes_into_its_section_with_the_explanation(self):
        out = ce.set_value(USER, "window", "esc", "tray", self.ex)
        data = tomllib.loads(out)
        self.assertEqual(data["window"]["esc"], "tray")
        ui_part = out.split("[reading]")[0].split("[window]")[1]
        self.assertIn('esc = "tray"', ui_part)
        self.assertIn('"curtain"', ui_part)  # what the choices mean came along

    def test_a_section_the_file_lacks_is_added(self):
        out = ce.set_value(USER, "sound", "enabled", "off", self.ex)
        self.assertEqual(tomllib.loads(out)["sound"]["enabled"], "off")
        self.assertTrue(out.rstrip().endswith('enabled = "off"'))

    def test_unset_comments_the_line_out(self):
        out = ce.unset(USER, "appearance", "theme", "system")
        self.assertNotIn("theme", tomllib.loads(out)["appearance"])
        self.assertIn('#theme = "system"', out)
        self.assertIn("# the theme I like", out)
        self.assertEqual(ce.unset(out, "appearance", "theme"), out)  # once is enough

    def test_strings_are_written_so_they_read_back(self):
        for s in ('a "quoted" one', "back\\slash", "кириллица", "tab\there", ""):
            out = ce.set_value(USER, "appearance", "font", s)
            self.assertEqual(tomllib.loads(out)["appearance"]["font"], s)

    def test_the_reference_takes_every_default_back(self):
        """Every option of the reference set to its own default: the file reads the same,
        and the result passes validate."""
        text = self.ex
        for table, opts in config.FILE_LAYOUT:
            for section, key in opts:
                if ce.is_set(text, table, key):
                    text = ce.set_value(text, table, key, config.DEFAULTS[section][key],
                                        self.ex)
        self.assertEqual(tomllib.loads(text), tomllib.loads(self.ex))
        config.validate(tomllib.loads(text))

    def test_save_keeps_a_copy_and_refuses_what_wouldnt_read(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "config.toml"
            f.write_text(USER, "utf-8")
            ce.save(f, {("appearance", "theme"): "paper"}, self.ex)
            self.assertEqual(Path(str(f) + ".bak").read_text("utf-8"), USER)
            self.assertEqual(tomllib.loads(f.read_text("utf-8"))["appearance"]["theme"],
                             "paper")
            before = f.read_text("utf-8")
            with self.assertRaises(ce.SaveError):
                ce.save(f, {("appearance", "font_size"): "big"}, self.ex)  # must be a number
            self.assertEqual(f.read_text("utf-8"), before)
            self.assertFalse(Path(str(f) + ".tmp").exists())

    def test_the_backup_is_the_file_before_this_runs_first_change(self):
        """The window saves at every tick and step: the .bak must stay the file as it
        was before them all, not the step before the last (25.10)."""
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "config.toml"
            f.write_text(USER, "utf-8")
            for size in (13, 14, 15):
                ce.save(f, {("appearance", "font_size"): size}, self.ex)
            self.assertEqual(Path(str(f) + ".bak").read_text("utf-8"), USER)
            self.assertEqual(tomllib.loads(f.read_text("utf-8"))["appearance"]["font_size"], 15)
            ce._backed_up.clear()  # the next run: its own starting point
            ce.save(f, {("appearance", "font_size"): 16}, self.ex)
            self.assertEqual(tomllib.loads(Path(str(f) + ".bak").read_text("utf-8"))
                             ["appearance"]["font_size"], 15)

    def test_a_save_moves_an_option_out_of_its_older_place(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "config.toml"
            f.write_text(OLD, "utf-8")
            ce.save(f, {("appearance", "theme"): "paper"}, self.ex)
            data = tomllib.loads(f.read_text("utf-8"))
            self.assertEqual(data["appearance"]["theme"], "paper")
            self.assertNotIn("theme", data["ui"])
            self.assertEqual(data["ui"]["esc"], "tray")  # the rest stays where it was
            cfg, _w = config.validate(data)
            self.assertEqual((cfg["ui"]["theme"], cfg["ui"]["esc"]), ("paper", "tray"))
            # named the program's way, it goes to the same place
            ce.save(f, {("ui", "esc"): "off"}, self.ex)
            data = tomllib.loads(f.read_text("utf-8"))
            self.assertEqual(data["window"]["esc"], "off")
            self.assertNotIn("esc", data["ui"])

    @unittest.skipIf(os.name == "nt", "symlinks need rights on Windows")
    def test_a_symlinked_config_stays_a_link(self):
        with tempfile.TemporaryDirectory() as d:
            real = Path(d) / "dotfiles" / "fedtail.toml"
            real.parent.mkdir()
            real.write_text(USER, "utf-8")
            link = Path(d) / "config.toml"
            link.symlink_to(real)
            ce.save(link, {("appearance", "theme"): "paper"}, self.ex)
            self.assertTrue(link.is_symlink())
            self.assertEqual(tomllib.loads(real.read_text("utf-8"))["appearance"]["theme"],
                             "paper")
            self.assertEqual(Path(str(real) + ".bak").read_text("utf-8"), USER)


def _view(path):
    return SimpleNamespace(paths=SimpleNamespace(config_file=path),
                           supports=lambda _x: True, lane_title=lambda _n: None)


class ModelTest(unittest.TestCase):
    def test_every_option_is_in_the_window_in_both_languages(self):
        want = {f"{s}.{k}" for s, v in config.DEFAULTS.items() for k in v}
        for lang in config.EXAMPLE_LANGS:
            with self.subTest(lang=lang):
                chapters = settings.model(_view(Path("/nowhere")), lang=lang, text="")
                have = {o.name for c in chapters for o in c.options}
                missing = want - have
                # those the reference leaves out on purpose are the ones it doesn't list
                listed = {f"{s}.{k}" for s, opts in __import__(
                    "fedtail.core.config_update", fromlist=["x"]).parse_example(
                    config.example_text(lang)).items() for k, _b in opts}
                # arrays of tables stay in the file (settings.TABLES)
                listed -= {f"{s}.{k}" for s, k in settings.TABLES}
                self.assertEqual(missing & listed, set())
                for c in chapters:
                    self.assertTrue(c.title)
                    for o in c.options:
                        self.assertTrue(o.title, o.name)
                        self.assertLessEqual(len(o.title), 64, o.name)
                        if o.kind == "choice":
                            known = config.CHOICES.get((o.section, o.key), set())
                            self.assertLessEqual(known, {v for v, _w in o.choices}, o.name)
                            self.assertIn(o.value, [v for v, _w in o.choices], o.name)

    def test_values_come_from_the_file(self):
        chapters = settings.model(_view(Path("/nowhere")), lang="en", text=USER)
        theme = settings.option(chapters, "appearance.theme")
        self.assertEqual(theme.value, "nord")
        self.assertTrue(theme.changed)
        size = settings.option(chapters, "appearance.font_size")
        self.assertFalse(size.in_file)
        self.assertEqual(settings.option(chapters, "window.columns").value, ["home", "local"])
        # a file of the older layout reads the same
        old = settings.model(_view(Path("/nowhere")), lang="en", text=OLD)
        self.assertEqual(settings.option(old, "appearance.theme").value, "nord")
        self.assertTrue(settings.option(old, "appearance.theme").in_file)
        self.assertEqual(settings.option(old, "window.esc").value, "tray")
        self.assertTrue(settings.find(chapters, "font"))
        self.assertEqual(settings.find(chapters, "no such thing at all"), [])

    def test_ones_own_lanes_are_offered_where_lanes_are_picked(self):
        """The checklists of lanes (notify.lanes, icon_count…) offer the lanes shown —
        one's own and the lanes of tags — not only the sets' names; and such a name in
        the file is a lane, not "unknown"."""
        view = _view(Path("/nowhere"))
        view.lanes = [SimpleNamespace(name="feed"), SimpleNamespace(name="tags:cats"),
                      SimpleNamespace(name="list:7")]
        chapters = settings.model(view, lang="en", text="")
        picks = [v for v, _w in settings.option(chapters, "notify.lanes").choices]
        self.assertIn("feed", picks)
        self.assertIn("tags:cats", picks)
        self.assertNotIn("list:7", picks)  # a list goes by its title, as it did
        self.assertIn("home", picks)
        _cfg, warnings = config.validate({"notify": {"lanes": ["tags:cats"]}})
        self.assertFalse([w for w in warnings if "unknown lanes" in w])

    def test_typed_values(self):
        chapters = settings.model(_view(Path("/nowhere")), lang="en", text="")
        poll = settings.option(chapters, "server.interval_seconds")
        self.assertEqual(poll.parse(" 60 "), 60)
        with self.assertRaises(ValueError):
            poll.parse("10")  # under the minimum
        with self.assertRaises(ValueError):
            poll.parse("often")
        langs = settings.option(chapters, "post.languages")
        self.assertEqual(langs.parse("ru, en"), ["ru", "en"])


class OpensQuicklyTest(unittest.TestCase):
    def test_the_file_is_split_once_for_all_its_options(self):
        """The window asks is_set of every option: the file was split and its sections
        found anew each time, 0.4 s frozen on opening (16.12)."""
        from unittest import mock
        text = config.example_text("en") + "\n# opens quickly\n"
        ce._read_only.cache_clear()
        with mock.patch.object(ce, "_sections", wraps=ce._sections) as split:
            settings.model(SimpleNamespace(cfg=config.validate({})[0]), "en", text)
        self.assertEqual(split.call_count, 1)


class PlaceTest(unittest.TestCase):
    def setUp(self):
        i18n.setup("en")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.file = Path(self._tmp.name) / "config.toml"
        self.file.write_text(USER, "utf-8")
        self.pl = Places(_view(self.file))

    def test_save_writes_only_what_changed(self):
        self.assertEqual(self.pl.page("settings").tab, "presets")  # the first chapter
        page = self.pl.page("settings", "", "appearance")
        self.assertEqual(page.tab, "appearance")
        values = {f.name: f.value for f in page.form}
        values["appearance.font_size"] = "13"
        out = self.pl.act("settings", "save", "", values)
        self.assertEqual(out.error, "")
        self.assertIn("appearance.font_size", out.message)
        text = self.file.read_text("utf-8")
        self.assertEqual(changed_lines(USER, text), ["-#font_size = 0", "+font_size = 13"])

    def test_a_form_left_alone_doesnt_undo_a_change_made_elsewhere(self):
        """08.12: a form sends its whole chapter; a field left alone held what it was
        drawn with and put it back over a change made since — by a look, another chapter,
        another window. Only what is changed in the form is written; changed here and
        there — this one, and said so."""
        import tomllib
        page = self.pl.page("settings", "", "appearance")
        self.assertEqual(page.tab, "appearance")
        tabs = dict(page.tabs)
        self.assertTrue(tabs["appearance"].startswith("2. "), tabs["appearance"])
        self.assertNotIn("shown", tabs)  # the main level: no detailed choice of what is shown
        out = self.pl.act("settings", "level", "advanced:appearance")
        self.assertEqual(out.open, {"page": "settings", "tab": "+appearance"})
        page = self.pl.page("settings", "", "+shown")
        self.assertEqual(page.tab, "+shown")
        self.assertIn("+shown", dict(page.tabs))
        stale = {f.name: f.value for f in page.form}
        self.assertIn("card.post_buttons", stale)
        out = self.pl.act("settings", "look", "minimal")  # meanwhile: elsewhere
        self.assertEqual(out.error, "")
        stale["window.status_bar"] = "off"  # the one thing changed in this form
        out = self.pl.act("settings", "save", "", stale)
        self.assertEqual(out.error, "")
        cfg = tomllib.loads(self.file.read_text("utf-8"))
        self.assertEqual(cfg["card"]["post_buttons"], [])  # the look's, not put back
        self.assertEqual(cfg["window"]["status_bar"], "off")  # mine, over the look's
        self.assertIn("window.status_bar", out.message)  # said: changed there too
        self.assertIn(i18n._("settings_also_elsewhere", names="window.status_bar"),
                      out.message)

    def test_reset_and_a_bad_number(self):
        page = self.pl.page("settings", "", "appearance")
        self.assertIn("appearance.theme", [r.key for r in page.rows])  # other than default
        out = self.pl.act("settings", "reset", "appearance.theme")
        self.assertEqual(out.error, "")
        self.assertNotIn("theme", tomllib.loads(self.file.read_text("utf-8"))["appearance"])
        values = {f.name: f.value for f in self.pl.page("settings", "", "appearance").form}
        values["appearance.font_size"] = "-5"
        out = self.pl.act("settings", "save", "", values)
        self.assertTrue(out.error)

    def test_search_and_chapters(self):
        page = self.pl.page("settings", "sound")
        self.assertTrue(page.form)
        self.assertTrue(all("sound" in (f.name + f.label + f.tip).lower() for f in page.form))
        for key, _words in page.tabs:
            self.assertTrue(self.pl.page("settings", "", key).form, key)

    def test_the_windows_extras(self):
        """Find…, Open the file, and "default: …" in the tips, as the settings windows."""
        tools = self.pl.page("settings").rows[0]
        self.assertEqual(tools.key, "_tools")
        self.assertEqual([b.act[1] for b in tools.buttons][:2], ["find", "file"])
        out = self.pl.act("settings", "find", "")
        self.assertEqual(out.ask[1], i18n._("settings_search"))
        out = self.pl.act("settings", "find", "", answer=" sound ")
        self.assertEqual(out.open, {"page": "settings", "arg": "sound"})
        self.assertIn("🔍 sound", self.pl.page("settings", "sound").rows[0].title)
        self.assertEqual(self.pl.act("settings", "file").open, {"file": str(self.file)})
        tips = [f.tip for f in self.pl.page("settings").form]
        self.assertTrue(any(i18n._("settings_default", value="").rstrip() in t for t in tips))

    def test_the_new_options_are_written_in_by_a_button(self):
        """No terminal for --update-config (the windows from a menu, the phone): the page
        offers "Add the new options (N)" while the file lacks some (a tester, 01.12)."""
        self.file.write_text(config.example_text("en"), "utf-8")
        tools = self.pl.page("settings").rows[0]
        self.assertNotIn("update", [b.act[1] for b in tools.buttons])  # up to date
        text = config.example_text("en").replace("\nnet_quiet_minutes = 15\n", "\n", 1)
        text = text.replace('theme = "system"', 'theme = "paper"', 1)
        self.file.write_text(text, "utf-8")
        tools = self.pl.page("settings").rows[0]
        update = [b for b in tools.buttons if b.act[1] == "update"]
        self.assertEqual(update[0].label, i18n._("settings_update", n=1))
        out = self.pl.act("settings", "update", "")
        self.assertEqual(out.error, "")
        self.assertIn("1", out.message)
        self.assertIn("net_quiet_minutes = 15", self.file.read_text("utf-8"))
        self.assertIn('theme = "paper"', self.file.read_text("utf-8"))
        tools = self.pl.page("settings").rows[0]
        self.assertNotIn("update", [b.act[1] for b in tools.buttons])


if __name__ == "__main__":
    unittest.main()
