"""The settings' two levels (frontends/common/settings.py): "Main" — the Presets block and the
BASIC options of each chapter; "Advanced" — own lane sets, what is on the screen, and every
other option; the search over both; ui.settings_advanced."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fedtail import i18n
from fedtail.core import config, looks
from fedtail.frontends.common import settings
from fedtail.frontends.common.places import Places


def view(path=Path("/nowhere")):
    return SimpleNamespace(paths=SimpleNamespace(config_file=path), supports=lambda _x: True,
                           lane_title=lambda _n: None, cfg=config.DEFAULTS)


class LevelsTest(unittest.TestCase):
    def setUp(self):
        i18n.setup("en")
        self.all = settings.model(view(), lang="en", text="")

    def names(self, level):
        return {o.name for c in settings.levels(self.all, level) for o in c.options}

    def test_every_basic_option_exists_in_both_languages_and_the_defaults(self):
        for lang in ("en", "ru"):
            ref = {(config.internal_place(s, k)[0], k) for _n, _t, s, _g, k, _l
                   in settings.reference(lang)}
            for table, key in settings.BASIC:
                pair = config.internal_place(table, key)
                self.assertIn(pair[0], config.DEFAULTS, (table, key))
                self.assertIn(key, config.DEFAULTS[pair[0]], (table, key))
                self.assertIn(pair, ref, (lang, table, key))
        self.assertEqual(len(settings.basic_pairs()), len(settings.BASIC))  # none twice

    def test_an_option_is_at_one_level_only(self):
        main, adv = self.names("main"), self.names("advanced")
        self.assertFalse(main & adv)
        everything = {o.name for c in self.all for o in c.options}
        self.assertEqual(main | adv | {"lanes.preset"}, everything)
        self.assertIn("lanes.preset", main)  # the Presets block is at the main level

    def test_main_is_the_presets_and_the_basic_options(self):
        main = settings.levels(self.all, "main")
        self.assertEqual(main[0].key, "presets")
        self.assertEqual([o.name for o in main[0].options], ["lanes.preset"])
        self.assertTrue(all(c.options for c in main))
        self.assertIn("appearance.theme", self.names("main"))
        self.assertNotIn("appearance.corners", self.names("main"))
        self.assertNotIn("card.post_buttons", self.names("main"))  # the detail: advanced
        # every chapter of the file has something basic: the numbers go on without a gap
        # (12 was followed by 14, 14 by 16 — Sync and Server software had none)
        numbers = [c.number for c in main if c.number]
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))
        self.assertEqual(numbers[-1], max(c.number for c in self.all if c.number))
        servers = next(c for c in main if "servers" in c.sections)
        self.assertIn("servers.dislike_button", {o.name for o in servers.options})
        # the switch says what it switches
        self.assertTrue(i18n._("settings_level_label"))

    def test_the_servers_cards_say_what_they_switch(self):
        """Each card of Server software is named by what it does, the servers after it —
        not "Friendica, GtS++" over every one of them."""
        for lang in config.EXAMPLE_LANGS:
            i18n.setup(lang)
            every = settings.model(view(), lang=lang, text="")
            [ch] = [c for c in every if "servers" in c.sections]
            titles = [o.title for o in ch.options]
            self.assertEqual(len(set(titles)), len(titles), (lang, titles))
            self.assertFalse([t for t in titles if "GtS++" in t or "Friendica" in t], lang)
        i18n.setup("en")

    def test_no_two_cards_of_a_chapter_share_a_title(self):
        """A card is named by the first words of its option's explanation: two options
        both starting "In a profile —" were two cards of one title (16.12)."""
        for lang in config.EXAMPLE_LANGS:
            i18n.setup(lang)
            for ch in settings.model(view(), lang=lang, text=""):
                titles = [o.title for o in ch.options]
                twice = sorted({t for t in titles if titles.count(t) > 1})
                self.assertEqual(twice, [], (lang, ch.label))
        i18n.setup("en")

    def test_advanced_starts_with_the_own_sets_and_what_is_on_the_screen(self):
        adv = settings.levels(self.all, "advanced")
        self.assertEqual([c.key for c in adv[:2]], ["shown", "lane_sets"])
        # numbered as chapter 1, whose advanced part it is: no gap at either level
        numbers = [c.number for c in adv if c.number]
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))
        self.assertEqual(adv[1].label, "1. " + i18n._("settings_own_sets"))
        sets = {o.name for o in adv[1].options}
        self.assertIn("lanes.unsorted", sets)
        self.assertIn("lists.hide_members", sets)
        self.assertNotIn("lanes.preset", sets)
        self.assertNotIn("lists.enabled", sets)  # basic: the main level has it
        shown = {(config.internal_place(o.section, o.key)[0], o.key) for o in adv[0].options}
        self.assertTrue(set(settings.SHOWN) <= shown)
        # every switch a look sets is in it
        self.assertTrue(set(looks.KEYS) <= shown)
        # then the chapters of the file, numbered as its banners
        self.assertTrue(any(c.label.startswith("2. ") for c in adv[2:]))
        self.assertTrue(all(o.advanced for c in adv for o in c.options))

    def test_the_place_has_the_switch_and_the_levels_chapters(self):
        places = Places(view())
        page = places.page("settings")
        self.assertEqual(page.tab, "presets")
        row = next(r for r in page.rows if r.key == "_level")
        self.assertEqual([b.label.lstrip("✓ ") for b in row.buttons],
                         [w for _n, w in settings.level_names()])
        self.assertTrue(row.buttons[0].label.startswith("✓"))
        self.assertTrue(any(r.key == "_look" for r in page.rows))
        # a level's button: the same chapter where the other level has it, else its first
        out = places.act(*row.buttons[1].act)
        self.assertEqual(out.open, {"page": "settings", "tab": "+lane_sets"})
        page = places.page("settings", "", out.open["tab"])
        self.assertEqual(page.tab, "+lane_sets")
        self.assertEqual([k for k, _t in page.tabs][:2], ["+shown", "+lane_sets"])
        self.assertFalse(any(r.key == "_look" for r in page.rows))
        self.assertTrue(any(r.key == "_lanes" for r in page.rows))  # → the lane editor
        out = places.act("settings", "lanes", "")
        self.assertEqual(out.open, {"page": "lanes"})
        # a tab named from outside brings its own level up
        self.assertEqual(Places(view()).page("settings", "", "lane_sets").tab, "+lane_sets")
        # on the same chapter in the other level
        page = places.page("settings", "", "+card")
        back = next(r for r in page.rows if r.key == "_level").buttons[0]
        self.assertEqual(places.act(*back.act).open, {"page": "settings", "tab": "card"})
        # opened at Advanced by ui.settings_advanced
        adv = view()
        adv.cfg = {"ui": {"settings_advanced": True}}
        self.assertEqual(Places(adv).page("settings").tab, "+shown")  # its first, as Presets

    def test_the_search_goes_through_both_levels_and_marks_the_advanced(self):
        found = dict(settings.found(self.all, "corners"))
        self.assertEqual(list(found), [i18n._("settings_advanced_mark") + " · 2. Appearance"])
        found = settings.found(self.all, "theme")
        labels = [label for label, _h in found]
        self.assertTrue(any(not x.startswith(i18n._("settings_advanced_mark")) for x in labels))
        self.assertTrue(any(x.startswith(i18n._("settings_advanced_mark")) for x in labels))
        self.assertEqual(settings.found(self.all, "no such setting anywhere"), [])
        found = settings.found(self.all, "lanes.preset")
        self.assertEqual(found[0][0], settings.levels(self.all, "main")[0].label)

    def test_the_level_the_window_opens_at(self):
        self.assertFalse(settings.opens_advanced({"ui": {}}))
        self.assertTrue(settings.opens_advanced({"ui": {"settings_advanced": True}}))
        self.assertFalse(config.DEFAULTS["ui"]["settings_advanced"])
        self.assertEqual(settings.where(self.all, "lane_sets"), ("advanced", "lane_sets"))
        self.assertEqual(settings.where(self.all, "presets"), ("main", "presets"))
        self.assertEqual(settings.where(self.all, "nothing"), ("main", ""))
        self.assertEqual(settings.chapter_key(self.all, "card", "advanced"), "card")
        self.assertEqual(settings.chapter_key(self.all, "lane_sets", "main"), "")

    def test_the_presets_are_worded_by_the_config(self):
        opt = settings.preset(self.all)
        self.assertEqual(opt.title, i18n._("settings_lanes_as"))
        words = dict(opt.choices)
        self.assertEqual(set(words), {"fedtail", "mastodon", "tusky", "phanpy", "fedilab"})
        self.assertIn("Tusky", words["tusky"])
        self.assertEqual([n for n, _w in settings.look_names()], list(looks.NAMES))

    def test_a_set_of_ones_own_is_listed(self):
        text = '''
[lanes.about]
mine = { en = "my own one", ru = "мой" }

[[lanes.sets.mine]]
name = "home"
'''
        chapters = settings.model(view(), lang="en", text=text)
        self.assertIn("mine", dict(settings.preset(chapters).choices))

    def test_a_form_left_alone_keeps_what_was_drawn_when_the_place_is_asked_anew(self):
        """The page and the terminal ask for a place anew with every request: what a form
        was drawn with is kept on the view, or a form left alone put back what a look
        had changed meanwhile."""
        import tomllib
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "config.toml"
            f.write_text(config.example_text("en"), "utf-8")
            v = view(f)
            page = Places(v).page("settings", "", "+shown")
            stale = {fld.name: fld.value for fld in page.form}
            self.assertIn("card.post_buttons", stale)
            Places(v).act("settings", "look", "minimal")
            out = Places(v).act("settings", "save", "", stale)  # a place of its own again
            self.assertEqual(out.error, "")
            cfg = tomllib.loads(f.read_text("utf-8"))
            self.assertEqual(cfg["card"]["post_buttons"], [])

    def test_the_new_standard_look_applies_from_the_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "config.toml"
            f.write_text(config.example_text("en"), "utf-8")
            v = view(f)
            self.assertEqual(settings.look_now(v), "full")
            words = settings.apply_look(v, "standard")
            self.assertIn(i18n._("look_standard"), words)
            self.assertEqual(settings.look_now(v), "standard")


if __name__ == "__main__":
    unittest.main()


class SharedRules(unittest.TestCase):
    """The rules every interface reads from common/settings, not codes by itself."""

    def test_looks_shown_only_on_main_presets_without_a_search(self):
        from fedtail.frontends.common import settings as s
        self.assertTrue(s.looks_shown("main", "presets"))
        self.assertTrue(s.looks_shown("main", "presets", "  "))
        self.assertFalse(s.looks_shown("main", "presets", "theme"))
        self.assertFalse(s.looks_shown("advanced", "presets"))
        self.assertFalse(s.looks_shown("main", "lane_sets"))

    def test_chapter_action_is_the_lane_editor_on_lane_sets_only(self):
        from fedtail.frontends.common import settings as s
        kind, label, tip = s.chapter_action("lane_sets")
        self.assertEqual(kind, "lanes")
        self.assertTrue(label and tip)
        self.assertIsNone(s.chapter_action("presets"))
