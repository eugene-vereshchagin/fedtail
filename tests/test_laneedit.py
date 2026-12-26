"""The lane editor (common/laneedit.py) and its place (common/lanesplace.py): the lanes
of config.toml changed — order, shown, a lane's form — written back and taken at once."""

import tomllib
import unittest

from fedtail import i18n
from fedtail.core import config
from fedtail.frontends.common import laneedit
from fedtail.frontends.common.places import Places

from .test_custom import FreeBase


class LineTest(unittest.TestCase):
    def test_round_trip(self):
        for cond in ({"author": "me"}, {"author": ["me", "followed"], "kind": "post"},
                     {"text": [["грузия", "тбилиси"], ["georgia"]], "text_case": True},
                     {"likes": ">10", "age": "<1d"},
                     {"author": "followed", "any": [{"has": "image"},
                                                    {"kind": "reply", "me": "mention"}]},
                     {"any": [{"text": [["a", "b"], ["c"]]}, {}]},
                     # words with the line's own signs in them (they were cut to pieces)
                     {"text": [["C++"]]}, {"text": [["a{1,3}"]], "text_regex": True},
                     {"text": [["a;b", "[x"], ['"so"', " pad "], ["]"]], "kind": "post"},
                     {"any": [{"text": [["a]; b: ["]]}, {"has": "image"}]},
                     {"author": ["a,b", "c"]}):
            self.assertEqual(laneedit.parse_line(laneedit.cond_line(cond)), cond)
        self.assertEqual(laneedit.cond_line({"author": "me", "switch": "mine", "shown": False}),
                         "author: me")

    def test_lines_without_quotes_read_as_ever(self):
        for line, want in (("text: a + b, c", [["a", "b"], ["c"]]),
                           ('text: say "x, y', [['say "x'], ["y"]]),
                           ('text: "open, y', [['"open'], ["y"]]),
                           ('text: url:"b, c"', [['url:"b'], ['c"']]),
                           ('text: "a + b", "c""d"', [["a + b"], ['c"d']])):
            self.assertEqual(laneedit.parse_line(line)["text"], want, line)
        self.assertEqual(laneedit.part_value("author", [], '"a,b", c'), ["a,b", "c"])

    def test_mistakes_said(self):
        i18n.setup("en")
        with self.assertRaises(ValueError):
            laneedit.parse_line("author me")
        with self.assertRaises(ValueError):
            laneedit.parse_line("colour: red")
        with self.assertRaises(ValueError):
            laneedit.parse_line("author:")
        self.assertEqual(laneedit.parse_line(""), {})
        for bad in ("any: has: image", "any: [has: image", "any: []]", "any: [colour: red]"):
            with self.assertRaises(ValueError, msg=bad):
                laneedit.parse_line(bad)


class EditorTest(unittest.TestCase):
    TEXT = '[lanes]\npreset = "fedtail"\n'

    def test_order_and_shown(self):
        ed = laneedit.Editor(self.TEXT)
        first = [n for n in ed.order if n in ed.shown][:3]
        self.assertEqual(first, ["federated", "home", "local"])
        ed.move("home", -1)
        self.assertEqual([n for n in ed.order if n in ed.shown][:2], ["home", "federated"])
        ed.toggle("local", False)
        ch = ed.changes()
        self.assertNotIn("local", ch[("lanes", "enabled")])
        self.assertEqual(ch[("lanes", "enabled")][:2], ["home", "federated"])
        self.assertEqual(ch[("lanes", "custom")], [])

    def test_untouched_stays_unset(self):
        ch = laneedit.Editor(self.TEXT).changes()
        self.assertIs(ch[("lanes", "enabled")], laneedit.config_edit.UNSET)

    def test_set_lane_changed_and_back(self):
        ed = laneedit.Editor(self.TEXT)
        t = dict(ed.tables["bots"], icon="star_full")
        ed.put("bots", t)
        self.assertTrue(ed.changed("bots"))
        self.assertEqual(ed.changes()[("lanes", "custom")][0]["icon"], "star_full")
        ed.reset("bots")
        self.assertFalse(ed.changed("bots"))
        self.assertEqual(ed.changes()[("lanes", "custom")], [])

    def test_every_set_lane_reads_back_as_it_was(self):
        """A form saved untouched changes no lane of any set (the lines, `*`, switches)."""
        from fedtail.core import presets
        from fedtail.frontends.common import lanesplace
        for preset in presets.names():
            ed = laneedit.Editor(f'[lanes]\npreset = "{preset}"\n')
            for n in ed.order:
                t = ed.tables.get(n)
                if not t or ed.kind(n) != "rule":
                    continue
                vals = {"title": ed.title(n),
                        "icon": t.get("icon", ""), "group": t.get("group", "personal"),
                        "source": lanesplace._words(t.get("source")),
                        "read": t.get("read", "through"), "sort": t.get("sort", "arrival"),
                        "view": t.get("view", ""), "open_at": t.get("open_at", ""),
                        "threads_shown": t.get("threads_shown", ""),
                        "switches": list(t.get("switches") or ())}
                for part in ("any", "none"):
                    for i, c in enumerate(t.get(part) or []):
                        vals[f"{part}.{i}"] = laneedit.cond_line(c)
                        if part == "any":
                            vals[f"{part}.{i}.switch"] = c.get("switch", "")
                            vals[f"{part}.{i}.hidden"] = c.get("shown") is False
                with self.subTest(preset=preset, lane=n):
                    self.assertEqual(lanesplace._table_of(n, t, vals), t)

    def test_set_copies_in_the_file_save(self):
        """Lanes of the set copied into the file as they are — and as they were before 0.22
        (Activity's `kind`, the slots' `kind`): not "changed", saved without a word against
        them, and left to the set."""
        text = self.TEXT + "".join(
            f'[[lanes.custom]]\nname = "{n}"\n{body}\n' for n, body in (
                ("activity", 'group = "personal"\nkind = "activity"'),
                ("lists", 'kind = "lists"'), ("tags", 'slot = "tags"'),
                ("bookmarks", 'group = "personal"\nsource = "bookmarks"\nread = "browse"\n'
                              'any = [{}]\nnone = [{ state = "unbookmarked" }]')))
        ed = laneedit.Editor(text)
        for n in ("activity", "lists", "tags", "bookmarks"):
            self.assertFalse(ed.changed(n), n)
            self.assertEqual(laneedit.problems(ed.tables[n]), [], n)
        self.assertEqual(ed.changes()[("lanes", "custom")], [])
        self.assertTrue(laneedit.problems({"name": "x", "slot": "weird"}))

    def test_new_and_delete(self):
        i18n.setup("en")
        ed = laneedit.Editor(self.TEXT)
        ed.new("pics")
        self.assertIn("pics", ed.shown)
        with self.assertRaises(ValueError):
            ed.new("pics")
        with self.assertRaises(ValueError):
            ed.new("два слова")
        ed.delete("pics")
        self.assertNotIn("pics", ed.tables)
        ed.delete("bots")  # a set's lane: only hidden
        self.assertIn("bots", ed.tables)
        self.assertNotIn("bots", ed.shown)


class PlaceTest(FreeBase):
    def setUp(self):
        super().setUp()
        i18n.setup("en")
        self.core, _w = self.make([])
        self.core.paths.config_file.write_text('[lanes]\npreset = "fedtail"\n', "utf-8")
        from fedtail.core.view import View
        self.places = Places(View(self.core))

    def file(self):
        return tomllib.loads(self.core.paths.config_file.read_text("utf-8"))

    def test_list_and_moves(self):
        page = self.places.page("lanes")
        keys = [r.key for r in page.rows if r.key]
        self.assertEqual(keys[:5], ["set:fedtail", "set:mastodon", "set:tusky", "set:phanpy",
                                    "set:fedilab"])
        i = keys.index("_new")
        self.assertEqual(keys[i:i + 3], ["_new", "federated", "home"])
        out = self.places.act("lanes", "up", "home")
        self.assertFalse(out.error, out.error)
        self.assertEqual(self.file()["lanes"]["enabled"][:2], ["home", "federated"])
        self.assertEqual([x.name for x in self.core.lanes][:2], ["home", "federated"])
        self.places.act("lanes", "toggle", "bots")
        self.assertNotIn("bots", self.core.lane_by_name)

    def test_a_lane_of_ones_own_is_hidden(self):
        """"Hide" left it on the screen, at the end; now its rules stay in the file."""
        self.places.act("lanes", "new", answer="pics")
        self.assertIn("pics", self.core.lane_by_name)
        self.places.act("lanes", "toggle", "pics")
        self.assertNotIn("pics", self.core.lane_by_name)
        lanes = self.file()["lanes"]
        self.assertEqual((lanes["hidden"], [t["name"] for t in lanes["custom"]]),
                         (["pics"], ["pics"]))
        ed = laneedit.Editor(self.core.paths.config_file.read_text("utf-8"))
        kept = ed.as_set("mine")  # a set of the lanes shown: the hidden one isn't lost
        self.assertEqual([t["name"] for t in kept["lanes", "custom"]], ["pics"])
        self.places.act("lanes", "toggle", "pics")
        self.assertIn("pics", self.core.lane_by_name)
        self.assertFalse(self.file()["lanes"].get("hidden"))

    def test_new_lane_through_the_form(self):
        out = self.places.act("lanes", "new", answer="pics")
        self.assertEqual(out.open, {"page": "lane", "arg": "pics"})
        page = self.places.page("lane", "pics")
        keys = [r.key for r in page.rows]
        self.assertIn("any.0", keys)  # its first condition: a row, edited on its page
        self.assertIn("any.new", keys)
        self.assertNotIn("any.0", [f.name for f in page.form])
        values = {f.name: f.value for f in page.form}
        values.update({"title": "Pictures", "icon": "list"})
        out = self.places.act("lane", "save", "pics", values)
        self.assertFalse(out.error, out.error)
        # its line not touched, only the switch: the words stay to the letter
        def words():
            cond = tomllib.loads(self.core.paths.config_file.read_text("utf-8"))
            return cond["lanes"]["custom"][0]["any"][0]
        self.places.act("condpart", "save", "pics|any|0|text", {"typed": '"C++", "a;b"'})
        self.assertEqual(words()["text"], [["C++"], ["a;b"]])
        page = self.places.page("cond", "pics|any|0")
        values = {f.name: f.value for f in page.form}
        out = self.places.act("cond", "save", "pics|any|0", dict(values, switch="own"))
        self.assertFalse(out.error, out.error)
        self.assertEqual((words()["text"], words()["switch"]), ([["C++"], ["a;b"]], "own"))
        self.places.act("cond", "save", "pics|any|0", dict(values, line="author: me"))
        # the first condition: "author: me" → "has: image, video", ticked, with a switch
        out = self.places.act("lane", "cond", "pics|any|0")
        self.assertEqual(out.open, {"page": "cond", "arg": "pics|any|0"})
        cond = self.places.page("cond", "pics|any|0")
        self.assertIn("k:author", [r.key for r in cond.rows])
        out = self.places.act("cond", "unask", "pics|any|0|author")
        self.assertFalse(out.error, out.error)
        part = self.places.page("condpart", "pics|any|0|has")
        ticked = next(f for f in part.form if f.name == "ticked")
        self.assertIn(("image", i18n._("lv_has_image")), ticked.choices)
        out = self.places.act("condpart", "save", "pics|any|0|has",
                              {"ticked": ["image", "video"], "typed": ""})
        self.assertEqual(out.open, {"page": "cond", "arg": "pics|any|0"})
        cond = self.places.page("cond", "pics|any|0")
        values = {f.name: f.value for f in cond.form}
        self.assertEqual(values["line"], "has: image, video")
        values["switch"] = "pics"
        out = self.places.act("cond", "save", "pics|any|0", values)
        self.assertEqual(out.open, {"page": "lane", "arg": "pics"})
        # a new one by its parts: "author: me; kind: post"; one to keep out typed as a line
        out = self.places.act("condpart", "save", "pics|any|new|author",
                              {"ticked": ["me"], "typed": ""})
        self.assertEqual(out.open, {"page": "cond", "arg": "pics|any|1"})
        self.places.act("condpart", "save", "pics|any|1|kind", {"ticked": ["post"]})
        out = self.places.act("cond", "save", "pics|none|new", {"line": "author: bot"})
        self.assertFalse(out.error, out.error)
        lane = next(t for t in self.file()["lanes"]["custom"] if t["name"] == "pics")
        self.assertEqual(lane["title"], "Pictures")
        self.assertEqual(lane["any"][0], {"has": ["image", "video"], "switch": "pics"})
        self.assertEqual(lane["any"][1], {"author": "me", "kind": "post"})
        self.assertEqual(lane["none"], [{"author": "bot"}])
        self.assertIn("pics", self.core.lane_by_name)
        self.assertEqual(self.core.lane_title("pics"), "Pictures")
        # in words on the lane's page; removed with a "sure?"
        rows = {r.key: r for r in self.places.page("lane", "pics").rows}
        self.assertIn(i18n._("lv_has_image"), rows["any.0"].title)
        self.assertTrue(self.places.act("lane", "conddrop", "pics|none|0").confirm)
        self.places.act("lane", "conddrop", "pics|none|0", confirmed=True)
        lane = next(t for t in self.file()["lanes"]["custom"] if t["name"] == "pics")
        self.assertNotIn("none", lane)

    def test_typed_words_and_values_not_in_the_list(self):
        self.places.act("lanes", "new", answer="ka")
        self.places.act("condpart", "save", "ka|any|0|author",
                        {"ticked": ["followed"], "typed": "@bob@x.org"})
        self.places.act("condpart", "save", "ka|any|0|text",
                        {"typed": "georgia + tbilisi, sakartvelo"})
        self.places.act("condpart", "save", "ka|any|0|likes", {"typed": ">10"})
        self.places.act("condpart", "save", "ka|any|0|text_case", {"one": "true"})
        lane = next(t for t in self.file()["lanes"]["custom"] if t["name"] == "ka")
        self.assertEqual(lane["any"][0], {"author": ["followed", "@bob@x.org"],
                                          "text": [["georgia", "tbilisi"], ["sakartvelo"]],
                                          "likes": ">10", "text_case": True})
        part = {f.name: f for f in self.places.page("condpart", "ka|any|0|author").form}
        self.assertEqual(part["ticked"].value, ["followed"])
        self.assertEqual(part["typed"].value, "@bob@x.org")
        # nothing ticked: the key leaves the condition
        self.places.act("condpart", "save", "ka|any|0|author", {"ticked": [], "typed": ""})
        lane = next(t for t in self.file()["lanes"]["custom"] if t["name"] == "ka")
        self.assertNotIn("author", lane["any"][0])

    def test_every_word_of_a_condition_has_its_words(self):
        from fedtail.frontends.common import laneedit
        for lang in ("ru", "en"):
            have = i18n.keys(lang)
            for key, values in laneedit.KEYS.items():
                self.assertIn("lk_" + key, have, lang)
                for v in values or ():
                    self.assertIn(f"lv_{key}_{v}", have, lang)

    def test_bad_line_saves_nothing(self):
        before = self.core.paths.config_file.read_text("utf-8")
        out = self.places.act("cond", "save", "bots|any|new", {"line": "colour: red"})
        self.assertTrue(out.error)
        out = self.places.act("cond", "save", "bots|any|new", {"line": "author: nobody_word"})
        self.assertTrue(out.error)
        self.assertEqual(self.core.paths.config_file.read_text("utf-8"), before)

    def test_untouched_form_changes_nothing(self):
        values = {f.name: f.value for f in self.places.page("lane", "home").form}
        out = self.places.act("lane", "save", "home", values)
        self.assertEqual(out.message, i18n._("le_same"))
        self.assertNotIn("custom", self.file().get("lanes", {}))

    def test_another_set_and_back_to_it_as_is(self):
        self.places.act("lanes", "up", "home")
        out = self.places.act("lanes", "preset", "mastodon")
        self.assertTrue(out.confirm)
        out = self.places.act("lanes", "preset", "mastodon", confirmed=True)
        self.assertFalse(out.error, out.error)
        self.assertEqual(self.file()["lanes"]["preset"], "mastodon")
        self.assertNotIn("enabled", self.file()["lanes"])  # the set's own order
        self.assertIn("mentions", self.core.lane_by_name)
        self.places.act("lanes", "new", answer="pics")
        page = self.places.page("lanes")
        self.assertIn("_own", [r.key for r in page.rows])
        text = self.core.paths.config_file.read_text("utf-8")  # (a changed one, hidden)
        self.core.paths.config_file.write_text(
            text.replace("[lanes]\n", '[lanes]\nhidden = ["mentions"]\n', 1), "utf-8")
        self.assertNotIn("mentions", self.core.lane_by_name)
        out = self.places.act("lanes", "clean", confirmed=True)
        self.assertFalse(out.error, out.error)
        self.assertIn("mentions", self.core.lane_by_name)  # hidden by me: the set's again
        self.assertEqual(self.file()["lanes"].get("hidden", []), [])
        self.assertNotIn("pics", self.core.lane_by_name)
        self.assertNotIn("_own", [r.key for r in self.places.page("lanes").rows])

    def test_media_funnel_kept_only_with_the_tick(self):
        from fedtail.core.view import View
        from fedtail.frontends.common.lane import LaneModel
        m = LaneModel(View(self.core), "home")
        m.media.toggle("text", False)
        m.build(False)
        self.assertIsNone(self.core.store.kv_get("ui.media.home"))  # this run only
        self.assertTrue(LaneModel(View(self.core), "home").media.active())  # …in it
        self.core.cfg["feed"]["remember_choices"] = True
        m.media.boosts = False
        m.build(False)
        self.assertEqual(self.core.store.kv_get("ui.media.home")["boosts"], False)

    def test_a_lane_that_never_fills_is_marked(self):
        from fedtail.core import config_edit
        config_edit.save(self.core.paths.config_file, {("lanes", "custom"): [
            {"name": "never", "any": [{"visibility": "followers", "author": "stranger"}]}]})
        row = next(r for r in self.places.page("lanes").rows if r.key == "never")
        self.assertIn("⚠", row.line)

    def test_in_the_menu(self):
        self.assertIn("lanes", [n for n, _w in self.places.menu()])

    def test_tag_lane_in_home_or_not(self):
        """A saved lane of tags: its posts in Home too, or not — a button of the place
        (and the windows' sidebar menu)."""
        self.core.save_tag_group({"any": ["linux"]}).result()
        lane = next(n for n in self.core.lane_by_name if n.startswith("tags:"))
        page = self.places.page("taglanes", "linux")
        row = next(r for r in page.rows if r.key == "lane:" + lane)
        self.assertEqual(row.buttons[0].act, ("taglane", "home", lane))
        self.assertFalse(self.places.act("taglane", "home", lane).error)
        self.assertTrue(next(g for g in self.core.tag_groups
                             if g.get("saved"))["not_in_home"])
        self.assertIn("linux", self.core._ctx().home_hidden_tags)
        self.places.act("taglane", "home", lane)
        self.assertFalse(next(g for g in self.core.tag_groups
                              if g.get("saved"))["not_in_home"])


if __name__ == "__main__":
    unittest.main()


class OwnSetTest(unittest.TestCase):
    """A set of one's own from the lane editor (24.11): the lanes as they are now under a
    name, written into config.toml beside fedtail's sets and chosen; deleted again."""

    def make(self, text):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace

        from fedtail.frontends.common.places import Places
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "config.toml"
        self.file.write_text(text, "utf-8")
        self.saved = []
        from fedtail.core import presets
        self.addCleanup(presets.use, None)
        view = SimpleNamespace(paths=SimpleNamespace(config_file=self.file),
                               cfg=config.validate({})[0], lanes_saved=self.saved.append,
                               supports=lambda _x: True, lane_title=lambda n: n)
        return Places(view)

    def lanes(self):
        import tomllib
        return tomllib.loads(self.file.read_text("utf-8"))["lanes"]

    def test_saved_chosen_changed_and_deleted(self):
        from fedtail import i18n
        from fedtail.core import custom
        i18n.setup("en")
        pl = self.make(config.example_text("en"))  # a new config: every set written out
        page = pl.page("lanes")
        rows = {r.key: r for r in page.rows}
        self.assertIn("as Tusky's tabs", rows["set:tusky"].line)  # the config's own line
        self.assertEqual([b.label for b in rows["_saveset"].buttons], ["Save as a set…"])
        self.assertEqual(pl.act("lanes", "saveset").ask[2], "mine")  # asks for a name
        # what is shown now: the bots hidden, Local first, a lane changed
        self.assertEqual(pl.act("lanes", "toggle", "bots").error, "")
        for _ in range(2):
            pl.act("lanes", "up", "local")
        for bad in ("my set", "words", "extra", "Набор", ""):
            self.assertTrue(pl.act("lanes", "saveset", answer=bad).error, bad)
        self.assertIn("fedtail comes with", pl.act("lanes", "saveset", answer="tusky").error)
        out = pl.act("lanes", "saveset", answer="Mine")
        self.assertEqual(out.error, "")
        got = self.lanes()
        self.assertEqual(got["preset"], "mine")
        names = [t["name"] for t in got["sets"]["mine"]]
        self.assertEqual(names[:3], ["local", "federated", "home"])
        self.assertNotIn("bots", names)
        self.assertEqual(names[-2:], ["lists", "tags"])
        self.assertEqual(got["sets"]["mine"][-1], {"name": "tags", "slot": "tags"})
        self.assertNotIn("enabled", got)  # nothing over the set: it is the order
        self.assertFalse(got.get("custom"))
        self.assertEqual(list(got["sets"])[:5], ["fedtail", "mastodon", "tusky", "phanpy",
                                                 "fedilab"])  # fedtail's own untouched
        text = self.file.read_text("utf-8")
        self.assertLess(text.index("[[lanes.sets.mine]]"), text.index("[lanes.about]"))
        cfg = self.saved[-1]  # …and the running program has it
        self.assertEqual([x.name for x in custom.build(cfg)][:3], ["local", "federated", "home"])
        rows = {r.key: r for r in pl.page("lanes").rows}
        self.assertTrue(rows["set:mine"].title.startswith("●"))
        self.assertIn("a set of your own", rows["set:mine"].line)
        self.assertEqual([b.label for b in rows["set:mine"].buttons], ["Delete"])
        self.assertNotIn("Delete", [b.label for b in rows["set:tusky"].buttons])
        # the same name again writes over it
        pl.act("lanes", "toggle", "local")
        self.assertEqual(pl.act("lanes", "saveset", answer="mine").error, "")
        self.assertNotIn("local", [t["name"] for t in self.lanes()["sets"]["mine"]])
        # deleted: asked first, then gone, the default set at work
        self.assertTrue(pl.act("lanes", "dropset", "mine").confirm)
        self.assertEqual(pl.act("lanes", "dropset", "mine", confirmed=True).error, "")
        got = self.lanes()
        self.assertNotIn("mine", got["sets"])
        self.assertEqual(self.saved[-1]["lanes"]["preset"], "fedtail")
        self.assertTrue(pl.act("lanes", "dropset", "tusky", confirmed=True).error)

    def test_into_a_config_written_before(self):
        pl = self.make('[lanes]\npreset = "phanpy"\n\n[appearance]\ntheme = "point"\n')
        self.assertEqual(pl.act("lanes", "saveset", answer="reading").error, "")
        got = self.lanes()
        self.assertEqual(list(got["sets"]), ["reading"])  # the file's own; fedtail's — the
        self.assertEqual(got["preset"], "reading")         # reference's, still to choose
        self.assertEqual([t["name"] for t in got["sets"]["reading"]][:3],
                         ["home", "local", "mentions"])
        keys = [r.key for r in pl.page("lanes").rows if r.key.startswith("set:")]
        self.assertEqual(keys, ["set:fedtail", "set:mastodon", "set:tusky", "set:phanpy",
                                "set:fedilab", "set:reading"])
