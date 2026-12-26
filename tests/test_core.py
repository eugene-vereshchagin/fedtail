"""Core tests. No network, no display:  python3 -m unittest -v"""

import contextlib
import json
import os
import re
import sqlite3
import stat
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import requests

from fedtail.core import auth, config, model, paths, sources, threads
from fedtail.core.app import Core
from fedtail.core.store import EVERYWHERE, Store
from fedtail.protocols.mastodon.api import ApiError, capabilities_from_instance

from . import fakes
from .fakes import BOB, ME, NEWS, FakeApi, status

CAROL = fakes.acct("C", "carol@far.example")


class TmpDir(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp = Path(self._tmp.name)
        # a cleanup, not tearDown: it must run after the cores' shutdowns (registered
        # later, run earlier), or Windows refuses to delete their open databases
        self.addCleanup(self._tmp.cleanup)


class ConfigTest(TmpDir):
    def test_defaults_and_example_written(self):
        p = self.tmp / "c" / "config.toml"
        cfg, warns = config.load(p)
        self.assertTrue(p.exists())
        self.assertEqual(cfg["post"]["default_visibility"], "private")
        self.assertEqual(warns, [])

    def test_activity_all_and_the_reference_layout(self):
        cfg, _ = config.validate({"activity": {"types": ["all"]}})
        self.assertEqual(set(cfg["activity"]["types"]), config.ACTIVITY_TYPES)
        text = config.example_text()
        # every launch key of this version is listed at the top of the reference
        import re

        import fedtail.__main__ as main_mod
        src = Path(main_mod.__file__).read_text("utf-8")
        for lang in config.EXAMPLE_LANGS:
            ref = config.example_text(lang)
            for key in re.findall(r'add_argument\((?:"-\w", )?"(--[a-z-]+)"', src):
                self.assertIn(key, ref.split("[appearance]")[0], f"{lang}: {key}")
            # one option, one block: a blank line before the next explanation (the sets
            # of lanes aside: tables, a lane's keys together)
            from fedtail.core.config_update import cut_sets
            lines = cut_sets(ref)[0].splitlines()
            for i, line in enumerate(lines[:-1]):
                if re.match(r"^[a-z_]+ = ", line) and lines[i + 1].startswith("# "):
                    self.fail(f"{lang}: no blank line after {line!r}")
        # --update-config adds missing options the same way
        from fedtail.core import config_update
        out = config_update.update("[activity]\n", text)
        self.assertIn("\n\n# Что показывать в «Активности»", out)

    def test_example_is_all_defaults(self):
        # every option in the example is set to the real default
        import tomllib
        for lang in config.EXAMPLE_LANGS:
            parsed = tomllib.loads(config.example_text(lang))
            cfg, warns = config.validate(parsed)
            self.assertEqual(warns, [], lang)
            # …and the sets of lanes it writes out are the reference's own
            from fedtail.core import presets
            sets = {k: cfg["lanes"].pop(k) for k in presets.TABLES}
            self.assertEqual(sets, presets.reference(), lang)
            self.assertEqual(cfg, config.DEFAULTS, lang)

    def test_examples_are_twins(self):
        """The Russian and English references hold the same options, values, sections,
        banners and commented-out options in the same order — only `# comments` differ."""
        import re

        def skeleton(text):
            out = []
            for line in text.splitlines():
                if re.match(r"^#\s*═{5,}", line):
                    out.append("═")
                elif line.strip() and not (line.startswith("# ") or line.strip() == "#"):
                    out.append(line)
            return out
        ru, en = (skeleton(config.example_text(lg)) for lg in ("ru", "en"))
        self.assertEqual(ru, en)
        self.assertGreater(len(ru), 100)

    def test_language_of_a_config(self):
        self.assertEqual(config.language_of(config.example_text("ru")), "ru")
        self.assertEqual(config.language_of(config.example_text("en")), "en")
        self.assertEqual(config.language_of("# моя тема\n[ui]\ntheme = 'x'\n"), "ru")
        self.assertEqual(config.language_of("# my theme\n[ui]\ntheme = 'x'\n"), "en")
        self.assertEqual(config.language_of("[ui]\ntheme = 'x'\n", "en"), "en")
        self.assertEqual(config.example_text("de"), config.example_text("en"))

    def test_update_config_keeps_the_files_language(self):
        """--update-config on an English config brings English explanations, a Russian one
        Russian — the reference in the user's own language is the one used."""
        from fedtail.core import config_update
        for lang, word in (("ru", "# Что показывать в «Активности»"),
                           ("en", "# What to show in \"Activity\"")):
            head = config.example_text(lang).split("\n[appearance]")[0]
            ex = config.example_text(config.language_of(head))
            out = config_update.update(head + "\n[activity]\n", ex)
            self.assertIn(word, out, lang)

    def test_the_new_options_written_in_without_a_terminal(self):
        """--update-config was the only way to the options a new version brought: no
        terminal, no new options in the file — and on the phone none at all (a tester,
        01.12). config_edit.news says which are missing; bring_up_to_date writes them in,
        the person's values untouched, the old file in .bak."""
        from fedtail.core import config_edit
        f = self.tmp / "config.toml"
        old = config.example_text("ru")
        old = old.replace('theme = "system"', 'theme = "paper"', 1)
        old = re.sub(r"\n(#[^\n]*\n)*net_quiet_minutes = 15\n", "\n", old, count=1)
        old = re.sub(r"\n(#[^\n]*\n)*cursor = \"bar\"\n", "\n", old, count=1)
        f.write_text(old, "utf-8")
        self.assertEqual(sorted(config_edit.news(f)), ["sync.net_quiet_minutes", "tui.cursor"])
        report = config_edit.bring_up_to_date(f)
        self.assertEqual(sorted(report["added"]), ["sync.net_quiet_minutes", "tui.cursor"])
        new = f.read_text("utf-8")
        self.assertIn("net_quiet_minutes = 15", new)
        self.assertIn('theme = "paper"', new)  # the person's own value stays
        self.assertEqual((self.tmp / "config.toml.bak").read_text("utf-8"), old)
        self.assertEqual(config_edit.news(f), [])
        self.assertEqual(config_edit.bring_up_to_date(f), {})  # up to date: nothing written
        # a file that doesn't read is left as it is
        f.write_text("[ui\nbroken", "utf-8")
        with self.assertRaises(config_edit.SaveError):
            config_edit.bring_up_to_date(f)
        self.assertEqual(f.read_text("utf-8"), "[ui\nbroken")

    def test_errors_and_warnings(self):
        with self.assertRaises(config.ConfigError) as e:
            config.validate({"feed": {"order": "sideways", "page_size": "10"},
                             "poll": {"interval_seconds": 5}})
        msg = str(e.exception)
        # named as the file names them now
        self.assertIn("reading.order", msg)
        self.assertIn("reading.page_size", msg)
        self.assertIn("server.interval_seconds", msg)
        _, warns = config.validate({"nope": {}, "ui": {"colour": 1}})
        self.assertEqual(len(warns), 2)
        # the old ui.esc_hides: true gets the curtain (the new default), false stays off
        cfg, warns = config.validate({"ui": {"esc_hides": True}})
        self.assertEqual((cfg["ui"]["esc"], len(warns)), ("curtain", 1))
        cfg, _ = config.validate({"ui": {"esc_hides": False}})
        self.assertEqual(cfg["ui"]["esc"], "off")
        cfg, _ = config.validate({"lists": {"exclusive_hides": False}})
        self.assertEqual(cfg["lists"]["hide_members"], "off")
        with self.assertRaises(config.ConfigError):
            config.validate({"lanes": {"enabled": ["home", "tiktok"]}})
        with self.assertRaises(config.ConfigError):
            config.validate({"ui": {"close_to_tray": 1}})  # int is not bool
        with self.assertRaises(config.ConfigError):
            config.validate({"ui": {"layout": "tiles"}})
        with self.assertRaises(config.ConfigError):
            config.validate({"ui": {"column_width": 100}})
        cfg, _ = config.validate({"ui": {"layout": "columns",
                                         "columns": ["home", "list:Друзья"]}})
        self.assertEqual(cfg["ui"]["columns"], ["home", "list:Друзья"])
        # two layouts: "columns" is the single window opening in columns, "qip" — split
        self.assertEqual((cfg["ui"]["layout"], cfg["ui"]["open_columns"]), ("single", True))
        cfg, _ = config.validate({"ui": {"layout": "qip"}})
        self.assertEqual((cfg["ui"]["layout"], cfg["ui"]["open_columns"]), ("split", False))
        from fedtail.frontends.common import settings
        lay = next(o for ch in settings.model(_PathView(), lang="en", text="")
                   for o in ch.options if o.name == "window.layout")
        self.assertEqual(sorted(v for v, _w in lay.choices), ["single", "split"])


class ConfigUpdateTest(unittest.TestCase):
    def test_missing_and_update(self):
        import tomllib

        from fedtail.core import config_update as cu
        example = config.example_text()
        old = ("# my config\n[ui]\ntheme = \"terminal\"\n#language = \"auto\"\n\n"
               "[feed]\norder = \"newest_first\"\n")
        miss = cu.missing(old, example)
        self.assertIn("card.actions", miss)
        self.assertIn("post.default_visibility", miss)
        self.assertNotIn("appearance.theme", miss)  # in its older place: there
        self.assertNotIn("appearance.language", miss)  # commented out still counts
        new = cu.update(old, example)
        self.assertEqual(cu.missing(new, example), [])
        parsed = tomllib.loads(new)  # still valid TOML, user values untouched
        self.assertEqual(parsed["ui"]["theme"], "terminal")
        self.assertEqual(parsed["feed"]["order"], "newest_first")
        warns = config.validate(parsed)[1]
        self.assertEqual(len(warns), 1)
        self.assertIn("--rebuild-config", warns[0])  # the older places: said once
        self.assertGreater(new.index("\nactions ="), new.index("\n[card]"))  # its table
        self.assertEqual(cu.update(new, example), new)  # idempotent

    def test_an_option_of_an_older_name_moves(self):
        """ui.button_icons (0.17 dev) and ui.additional_icons are ui.icons now:
        --update-config moves them, their value put the new way; the start says so
        instead of "unknown"."""
        import tomllib

        from fedtail.core import config_update as cu
        example = config.example_text()
        for line, now in (('button_icons = "on"', "additional"),
                          ('additional_icons = "all"', "additional"),
                          ('additional_icons = "layout"', "theme"),
                          ('additional_icons = "none"', "words")):
            old = f'[ui]\ntheme = "psi"\n{line}\n'
            name = line.split(" ")[0]
            self.assertTrue(any("icons" in w for w in config.validate(tomllib.loads(old))[1]))
            report = {}
            new = cu.update(old, example, report)
            parsed = tomllib.loads(new)
            self.assertNotIn(name, parsed["ui"])
            self.assertEqual(parsed["ui"]["icons"], now, line)
            self.assertEqual(report["renamed"], [f"ui.{name} → ui.icons"])
            self.assertFalse([w for w in config.validate(parsed)[1] if "unknown" in w])
            self.assertEqual(cu.update(new, example), new)  # idempotent
        both = '[ui]\nicons = "words"\nadditional_icons = "all"\n'
        self.assertEqual(tomllib.loads(cu.update(both, example))["ui"]["icons"],
                         "words")  # the new name, set already, wins

    def test_update_a_packed_file(self):
        """A file of an older version, no blank lines: a new option lands in its own
        section (not under the next chapter's banner) and options get their gaps."""
        from fedtail.core import config_update as cu
        example = config.example_text()
        lines = [x for x in example.splitlines() if x.strip()]
        old = "\n".join(x for x in lines if "follow_date_note" not in x) + "\n"
        new = cu.update(old, example)
        at = new.index("follow_date_note = ")
        self.assertLess(at, new.index("\n[media]"))
        self.assertGreater(new.rfind("[people]", 0, at), new.rfind("Картинки и видео", 0, at))
        self.assertIn("profile_featured = true\n\n#", new)
        self.assertEqual(cu.update(new, example), new)

    def test_new_options_checked(self):
        """The options of this version say what's wrong with a bad value, all at once."""
        with self.assertRaises(config.ConfigError) as e:
            config.validate({"ui": {"image_decode": "huge"},
                             "poll": {"stream_gap_seconds": -5},
                             "activity": {"approvals": "yes"},
                             "feed": {"follow_date_note": 1}})
        text = str(e.exception)
        for name in ("media.image_decode", "server.stream_gap_seconds", "activity.approvals",
                     "people.follow_date_note"):
            self.assertIn(name, text)
        cfg, _w = config.validate({})
        self.assertEqual((cfg["ui"]["image_decode"], cfg["poll"]["stream_gap_seconds"],
                          cfg["activity"]["approvals"], cfg["feed"]["follow_date_note"]),
                         ("box", 10, True, True))

    def test_update_keeps_my_notes(self):
        """My own comments next to my values stay word for word; a blank line goes in
        only after an option, never inside my note."""
        from fedtail.core import config_update as cu
        example = config.example_text()
        old = ("[ui]\ntheme = \"terminal\"\n# моя заметка: тёмная тема на ночь\n"
               "# и вторая строка заметки\nlanguage = \"ru\"\n")
        new = cu.update(old, example)
        self.assertIn("# моя заметка: тёмная тема на ночь\n# и вторая строка заметки\n"
                      "language = \"ru\"", new)
        self.assertIn('theme = "terminal"\n\n# моя заметка', new)
        self.assertEqual(cu.update(new, example), new)

    def test_rebuild_keeps_values_in_chapters(self):
        import tomllib

        from fedtail.core import config_update as cu
        example = config.example_text()
        old = ("# my notes\n[ui]\ntheme = \"bnw\"\n#font_size = 14\nwhatever = 3\n\n"
               "[notify]\nlanes = [\"comments\", \"list:Друзья\"]\n\n[mystery]\nx = \"y\"\n")
        report = {}
        new = cu.rebuild(old, example, report)
        parsed = tomllib.loads(new)
        # a file of 0.20 and before: its options go to the tables the file has now
        self.assertEqual(parsed["appearance"]["theme"], "bnw")
        self.assertEqual(parsed["appearance"]["font_size"], 0)  # commented out: the default
        self.assertEqual(parsed["notify"]["lanes"], ["comments", "list:Друзья"])  # kept as written
        self.assertEqual(parsed["ui"]["whatever"], 3)
        self.assertEqual(parsed["mystery"], {"x": "y"})
        self.assertEqual(sorted(report["kept"]), ["appearance.theme", "notify.lanes"])
        self.assertEqual(sorted(report["extra"]), ["mystery.x", "ui.whatever"])
        self.assertIn("Главы:", new)
        self.assertEqual(config.validate(parsed)[0]["ui"]["theme"], "bnw")
        self.assertEqual(cu.missing(new, example), [])
        self.assertEqual(cu.rebuild(new, example), new)  # stable

    def test_update_refreshes_explanations_keeps_user_lines(self):
        import tomllib

        from fedtail.core import config_update as cu
        example = config.example_text()
        old = ("# fedtail — конфиг профиля.\n# старая шапка\n\n[ui]\n"
               "# Тема — файл в ~/.config/fedtail/themes/<имя>.toml или встроенная:\n"
               "#   \"system\"   — светлая/тёмная, как в KDE;\n"
               "theme = \"point\"\n"
               "# Esc закрывает то, что сверху, а последний Esc сразу убирает окно\n"
               "#esc_hides = true\n"
               "# моя заметка: шрифт побольше\nfont_size = 12\n")
        report = {}
        new = cu.update(old, example, report)
        self.assertEqual(report["refreshed"], ["ui.theme"])
        self.assertEqual(report["dropped"], ["ui.esc_hides"])
        self.assertIn('"pink"', new)  # the themes of this version are listed now
        self.assertNotIn("esc_hides", new)
        self.assertNotIn("старая шапка", new)  # our header, refreshed
        self.assertIn("# моя заметка: шрифт побольше\nfont_size = 12", new)  # theirs stays
        parsed = tomllib.loads(new)
        self.assertEqual((parsed["ui"]["theme"], parsed["ui"]["font_size"]), ("point", 12))
        self.assertEqual(cu.update(new, example), new)


class MergedTest(TmpDir):
    """Two accounts in one window: the other one's ids prefixed, actions routed."""

    def setUp(self):
        super().setUp()
        from fedtail.core.merged import MergedCore
        FakeApi.world = home = fakes.World()
        work = fakes.World()
        work.me = dict(ME, id="W", acct="w", username="w")
        FakeApi.worlds = {"https://work.example": work}
        self.addCleanup(setattr, FakeApi, "worlds", {})
        cfg, _ = config.validate({"feed": {"first_run_mark_read": False}})
        cores = []
        for name, server in (("home", "https://example.test"), ("work", "https://work.example")):
            p = paths.resolve(name, config=str(self.tmp / f"{name}.toml"),
                              data=str(self.tmp / name))
            auth.save(p.auth_file, {"server": server, "token": "tok"})
            core = Core(cfg, p, api_class=FakeApi)
            core._origin_json = lambda url: None
            self.addCleanup(core.shutdown)
            cores.append(core)
        self.home, self.work = home, work
        self.m = MergedCore(cores[0], {"work": cores[1]})
        self.events = []
        self.m.events.on("*", lambda n, pl: self.events.append((n, pl)))

    def test_lanes_merge_and_actions_route(self):
        m = self.m
        self.home.add(status("010", BOB, minute=10), home=True)
        shared = status("010", BOB, minute=10)  # the same post reached both accounts
        self.work.add(dict(shared, id="499"), home=True)
        self.work.add(status("500", NEWS, minute=11, text="через work"), home=True)
        self.work.add(status("501", BOB, minute=12, text="тоже через work"), home=True)
        for core in (m.primary, m.others["work"]):
            core.connect().result()
            core.poll_once()
        got = m.lane_entries("home")
        self.assertEqual([st["id"] for _i, st in got], ["010", "work~501"])  # bob, no dup
        self.assertEqual(got[1][1]["_via"], "@w@work.example")  # whole: names repeat
        self.assertEqual(got[1][1]["account"]["id"], "work~B")
        self.assertEqual(m.unread_ids(got), {"010", "work~501"})
        self.assertEqual(m.unread_count("home"), 2)
        m.mark_read(["work~501"])
        self.assertEqual(m.unread_ids(got), {"010"})
        self.assertIn(("read_changed", ["work~501"]), self.events)  # translated back
        self.assertEqual(m.store.get_status("work~501")["id"], "work~501")
        # a like and a reply go from the account that got the post
        m.favourite(m.store.get_status("work~501")).result()
        self.assertTrue(self.work.statuses["501"]["favourited"])
        self.assertFalse(self.home.statuses["010"].get("favourited"))
        st = m.post("ответ", "private", reply_to="work~501").result()
        self.assertTrue(st["id"].startswith("work~"))
        self.assertEqual(self.work.posted[-1][2], "501")
        self.assertEqual(self.home.posted, [])
        m.post("новый пост", "private").result()  # new posts: the main account
        self.assertEqual(self.home.posted[-1][0], "новый пост")
        nodes = m.thread("work~501").result()
        self.assertTrue(all(n.status["id"].startswith("work~") for n in nodes))
        self.assertEqual(m.relationship("work~B").result()["id"], "B")

    def test_columns_tell_each_account_its_lanes(self):
        m = self.m
        for core in (m.primary, m.others["work"]):
            core.connect().result()
        m.set_active_lanes(["home", "federated"])
        self.assertEqual(m.primary._active_lanes, {"home", "federated"})
        self.assertEqual(m.others["work"]._active_lanes, {"home", "federated"})
        m.set_active_lanes([])
        self.assertEqual(m.others["work"]._active_lanes, set())

    def test_post_from_any_account(self):
        """The editor's "From": a new post from the other account; a reply from it to a
        post the main one got — found on its server first; the draft goes."""
        m = self.m
        mine = self.home.add(status("020", BOB, minute=20), home=True)
        self.work.remote[mine["uri"]] = dict(mine, id="777")
        for core in (m.primary, m.others["work"]):
            core.connect().result()
            core.poll_once()
        accounts, first = m.post_accounts(None)
        self.assertEqual([k for k, _h in accounts], ["", "work"])
        self.assertEqual(first, "")
        self.assertEqual(accounts[1][1], "@w@work.example")
        self.assertEqual(m.post_accounts("work~5")[1], "work")  # a reply: whose post
        st = m.post("from work", "public", account="work").result()
        self.assertTrue(st["id"].startswith("work~"))
        self.assertEqual(self.work.posted[-1][0], "from work")
        m.primary.store.save_draft("d1", {"text": "x"})
        st = m.post("@bob a reply from work", "public", "020", account="work",
                    draft_key="d1").result()
        self.assertEqual(self.work.posted[-1][2], "777")  # the reply to work's copy
        self.assertIsNone(m.primary.store.get_draft("d1"))
        # the usual way: no "From" — the account that got it
        m.post("plain", "public", "020").result()
        self.assertEqual(self.home.posted[-1][0], "plain")

    def test_act_as_the_other_account(self):
        """A post my main account got, liked from work: looked up on work's server."""
        m = self.m
        mine = self.home.add(status("020", BOB, minute=20), home=True)
        self.work.remote[mine["uri"]] = dict(mine, id="777")  # work's server fetches it
        for core in (m.primary, m.others["work"]):
            core.connect().result()
            core.poll_once()
        st = m.store.get_status("020")
        self.assertEqual(m.act_accounts(st), [("work", "@w@work.example")])
        got = m.act_as(st, "work", "fav").result()
        self.assertEqual(got["id"], "work~777")
        self.assertTrue(self.work.statuses["777"]["favourited"])
        self.assertFalse(self.home.statuses["020"].get("favourited"))
        found = m.act_as(st, "work", "find").result()  # a reply: found, nothing done
        self.assertEqual(found["id"], "work~777")
        self.assertEqual(m.act_accounts(found)[0][0], None)  # and back: the main one
        with self.assertRaises(LookupError):
            m.act_as(dict(st, uri="https://nowhere.example/1", url="https://nowhere.example/@x/1"),
                     "work", "boost").result()
        # by its address, when its id isn't known there (GoToSocial and kin)
        got = m.act_as(dict(st, uri="https://nowhere.example/1"), "work", "find").result()
        self.assertEqual(got["id"], "work~777")


class PathsAuthTest(TmpDir):
    def test_profiles_listing(self):
        from fedtail.core import profiles
        os.environ["XDG_CONFIG_HOME"] = str(self.tmp / "cfg")
        os.environ["XDG_DATA_HOME"] = str(self.tmp / "data")
        self.addCleanup(os.environ.pop, "XDG_CONFIG_HOME")
        self.addCleanup(os.environ.pop, "XDG_DATA_HOME")
        home = paths.resolve()
        home.ensure()
        auth.save(home.auth_file, {"server": "https://social.example", "token": "SECRET"})
        profiles.remember(home, {"acct": "mira", "display_name": "V"},
                          "https://social.example")
        work = paths.resolve("work")
        work.ensure()  # made, not logged in yet
        work.config_file.write_text("", encoding="utf-8")
        (self.tmp / "cfg/fedtail/themes").mkdir()   # the shared themes: not a profile
        (self.tmp / "cfg/fedtail/stray").mkdir()    # an empty folder: not one either
        got = profiles.listing()
        self.assertEqual([p["name"] for p in got], ["default", "work"])
        self.assertEqual(profiles.label(got[0]), "@mira@social.example")
        self.assertEqual(profiles.label(got[1]), "work")
        self.assertEqual([p["logged_in"] for p in got], [True, False])
        card = (home.data_dir / profiles.CARD).read_text("utf-8")
        self.assertNotIn("SECRET", card)  # the card never holds the token
        argv, _cwd = profiles.command("work")
        self.assertEqual(argv[-2:], ["--profile", "work"])

    def test_main_profile_mark(self):
        from fedtail import desktop
        from fedtail.core import profiles
        os.environ["XDG_CONFIG_HOME"] = str(self.tmp / "cfg")
        os.environ["XDG_DATA_HOME"] = str(self.tmp / "data")
        self.addCleanup(os.environ.pop, "XDG_CONFIG_HOME")
        self.addCleanup(os.environ.pop, "XDG_DATA_HOME")
        self.assertEqual(paths.main_profile(), "default")  # no mark: the first profile
        for name, acct in (("default", "mira"), ("work", "w"), ("old", "o")):
            p = paths.resolve(name)
            p.ensure()
            auth.save(p.auth_file, {"server": "https://social.example", "token": "T"})
            profiles.remember(p, {"acct": acct}, "https://social.example")
        paths.set_main("work")
        self.assertEqual(paths.resolve().profile, "work")  # no --profile: the main one
        got = profiles.listing()
        self.assertEqual([p["name"] for p in got], ["work", "default", "old"])
        self.assertEqual(profiles.label(got[0]), "@w@social.example")
        self.assertEqual(profiles.label(got[1]), "@mira@social.example (default)")
        self.assertEqual(desktop.desktop_id("work"), "online.dmesg.fedtail")
        self.assertEqual(desktop.desktop_id("default"), "online.dmesg.fedtail.default")
        self.assertNotIn("--profile", desktop.entry_text("work"))
        # not the main one logs out: the mark stays
        auth.forget(paths.resolve("old").auth_file)
        self.assertEqual(profiles.hand_over_main("old"), "work")
        # the main one logs out: the mark goes to the first one still logged in
        auth.forget(paths.resolve("work").auth_file)
        self.assertEqual(profiles.hand_over_main("work"), "default")
        self.assertEqual(paths.main_profile(), "default")
        # the last one: nobody to hand it to, it stays
        auth.forget(paths.resolve("default").auth_file)
        self.assertEqual(profiles.hand_over_main("default"), "default")
        # a mark naming a profile that's gone: back to "default"; the mark's name is no profile
        paths.set_main("gone")
        self.assertEqual(paths.main_profile(), "default")
        with self.assertRaises(ValueError):
            paths.resolve(paths.MAIN_FILE)
        self.assertNotIn(paths.MAIN_FILE, [p["name"] for p in profiles.listing()])

    def test_profiles(self):
        os.environ["XDG_CONFIG_HOME"] = str(self.tmp / "cfg")
        os.environ["XDG_DATA_HOME"] = str(self.tmp / "data")
        p = paths.resolve()
        self.assertEqual(p.config_file, self.tmp / "cfg/fedtail/default/config.toml")
        p = paths.resolve("croco")
        self.assertEqual(p.data_dir, self.tmp / "data/fedtail/croco")
        p = paths.resolve("x", config=str(self.tmp / "my.toml"), data=str(self.tmp / "d"))
        self.assertEqual(p.data_dir, self.tmp / "d")
        for bad in ("../etc", "..", ".", ".hidden", "-x", "a/b", "a\\b", "x" * 65):
            with self.assertRaises(ValueError, msg=bad):
                paths.resolve(bad)

    def test_auth_file_odd_contents(self):
        f = self.tmp / "auth.json"
        for text in ("[]", "null", "123", '"x"', "{}", '{"token": 5, "server": "s"}',
                     '{"token": "t", "server": ["s"]}', "{not json"):
            f.write_text(text, "utf-8")
            self.assertIsNone(auth.load(f), text)  # not a crash: "log in"

    def test_auth_file_is_private_even_over_a_leftover(self):
        f = self.tmp / "auth.json"
        if os.name != "nt":  # a temp file left by a crash, readable by all
            leftover = f.with_suffix(".tmp")
            leftover.write_text("{}", "utf-8")
            leftover.chmod(0o644)
            auth.save(f, {"server": "https://x", "token": "t"})
            self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)

    def test_auth_file_is_private(self):
        f = self.tmp / "auth.json"
        auth.save(f, {"server": "https://x", "token": "t"})
        if os.name != "nt":  # Windows: the user's AppData is theirs, no mode bits
            self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)
        self.assertEqual(auth.load(f)["token"], "t")
        auth.forget(f)
        self.assertIsNone(auth.load(f))

    def test_database_is_private(self):
        if os.name == "nt":
            return
        s = Store(self.tmp / "state.db")
        s.kv_set("x", 1)
        self.assertEqual(stat.S_IMODE((self.tmp / "state.db").stat().st_mode), 0o600)
        s.close()

    def test_one_window_per_profile_and_strangers_kept_out(self):
        from fedtail.core import instance
        got = []
        first = instance.SingleInstance(self.tmp / "fedtail.sock")
        first.listen(got.append)
        self.addCleanup(first.close)
        second = instance.SingleInstance(self.tmp / "fedtail.sock")
        self.assertTrue(second.poke_existing("open https://x.example/@a"))
        for _ in range(100):
            if got:
                break
            time.sleep(0.02)
        self.assertEqual(got, ["open https://x.example/@a"])
        if instance.WINDOWS:  # the pipe: only who has the key in the profile's folder
            from multiprocessing import AuthenticationError
            from multiprocessing.connection import Client
            with self.assertRaises((AuthenticationError, EOFError, OSError)):
                with Client(instance._pipe_name(first.path), family="AF_PIPE",
                            authkey=b"x" * 32) as c:
                    c.send_bytes(b"open file:///C:/Windows")
            time.sleep(0.2)
            self.assertEqual(len(got), 1)
        else:  # the socket: the owner's only
            self.assertEqual(stat.S_IMODE(os.stat(first.path).st_mode), 0o600)

    def test_plain_http_only_at_home(self):
        from fedtail.protocols.mastodon.api import cleartext_ok
        for ok in ("https://social.example", "social.example", "http://localhost:8080",
                   "http://127.0.0.1", "http://192.168.1.10", "http://[::1]:3000",
                   "http://gts.lan", "http://box.local", "http://pi.home.arpa"):
            self.assertTrue(cleartext_ok(ok), ok)
        for bad in ("http://social.example", "http://8.8.8.8", "HTTP://social.example"):
            self.assertFalse(cleartext_ok(bad), bad)


class HandleTest(unittest.TestCase):
    def test_full_handle_works_from_anywhere(self):
        from fedtail.core.model import full_handle
        self.assertEqual(full_handle("shadeweb@mastodon.ml", "https://my.example"),
                         "@shadeweb@mastodon.ml")
        self.assertEqual(full_handle("mira", "https://my.example"), "@mira@my.example")
        self.assertEqual(full_handle("@mira", "my.example"), "@mira@my.example")
        self.assertEqual(full_handle("mira", ""), "@mira")
        self.assertEqual(full_handle("", "https://my.example"), "")


class ModelTest(unittest.TestCase):
    def test_visibility_and_mentions(self):
        self.assertEqual(model.narrower("public", "private"), "private")
        self.assertEqual(model.narrower("direct", "private"), "direct")
        p = status("1", BOB)
        p["mentions"] = [{"acct": "mira"}, {"acct": "alice@x.y"}, {"acct": "BOB@social.example"}]
        self.assertEqual(model.reply_mentions(p, "mira"), "@bob@social.example @alice@x.y ")
        self.assertTrue(model.is_bot(NEWS))  # (reply_mentions: tests/test_reply_mentions.py)
        self.assertTrue(model.is_bot(BOB, ["@Bob@Social.example"]))

    def test_capabilities(self):
        c = capabilities_from_instance({"version": "4.3.0", "configuration": {}})
        self.assertFalse(c.markdown)
        c = capabilities_from_instance(FakeApi().instance())
        self.assertTrue(c.markdown)
        self.assertEqual(c.max_media, 10)


class ThreadTest(unittest.TestCase):
    def test_tree_numbering_and_orphans(self):
        root = status("r", ME, minute=1)
        a = status("a", BOB, "r", "ME", minute=2)
        b = status("b", ME, "a", "B", minute=3)
        c = status("c", BOB, "r", "ME", minute=4)
        lost = status("z", BOB, "gone", "X", minute=5)
        nodes = threads.build(b, {"ancestors": [root, a], "descendants": [c, lost]})
        self.assertEqual([(n.status["id"], n.depth, n.number) for n in nodes],
                         [("r", 0, 0), ("a", 1, 1), ("b", 2, 2), ("c", 1, 3), ("z", 1, 4)])

    def test_flat_by_time_newest_at_the_bottom(self):
        """NOTES/21: a late answer to the first comment stood above the comments written
        before it; flat — every reply by time under the post, no branches."""
        root = status("r", ME, minute=1)
        a = status("a", BOB, "r", "ME", minute=2)
        c = status("c", BOB, "r", "ME", minute=3)
        b = status("b", ME, "a", "B", minute=4)  # answers a, written after c
        lost = status("z", BOB, "gone", "X", minute=5)
        nodes = threads.build(root, {"ancestors": [], "descendants": [b, a, lost, c]},
                              flat=True)
        self.assertEqual([(n.status["id"], n.depth) for n in nodes],
                         [("r", 0), ("a", 1), ("c", 1), ("b", 1), ("z", 1)])
        tree = threads.build(root, {"ancestors": [], "descendants": [b, a, lost, c]})
        self.assertEqual([n.status["id"] for n in tree], ["r", "a", "b", "c", "z"])

    def test_deep_thread(self):
        chain = [status("0", ME)] + [status(str(i), BOB, str(i - 1), "X") for i in range(1, 3000)]
        nodes = threads.build(chain[-1], {"ancestors": chain[:-1], "descendants": []})
        self.assertEqual(nodes[-1].depth, 2999)


class StoreTest(TmpDir):
    def test_items_read_drafts(self):
        s = Store(self.tmp / "s.db")
        sts = [status(str(i), BOB, minute=i) for i in range(1, 6)]
        new = s.put_items("home", [(x["id"], x, x["created_at"]) for x in sts])
        self.assertEqual(len(new), 5)
        self.assertEqual(s.put_items("home", [(sts[0]["id"], sts[0], sts[0]["created_at"])]), [])
        self.assertEqual(s.newest_item("home"), "5")
        self.assertEqual(s.oldest_item("home"), "1")
        self.assertEqual([i for i, _ in s.items("home", 3)], ["3", "4", "5"])
        s.mark_read(["1", "2"])
        self.assertEqual(s.read_set(["1", "2", "3"]), {"1", "2"})
        s.save_draft("new", {"text": "привет"})
        self.assertEqual(s.get_draft("new")["text"], "привет")
        s.prune("home", 2)
        self.assertEqual(s.count_items("home"), 2)
        s.close()

    def test_the_same_posts_again_keep_the_version(self):
        """A followed thread read again every round: the lanes' caches stay."""
        s = Store(self.tmp / "s.db")
        sts = [status(str(i), BOB, minute=i) for i in range(1, 4)]
        s.put_statuses(sts)
        v = s.status_version
        s.put_statuses([dict(x) for x in sts])
        self.assertEqual(s.status_version, v)
        sts[1]["favourites_count"] = 7  # something did change: a new version
        s.put_statuses(sts)
        self.assertEqual(s.status_version, v + 1)
        s.close()


class LaneRenameTest(TmpDir):
    """0.15: lanes are named as they show ("people" is "home"…); the old names still
    work in the config, and what the window remembered follows them."""

    def test_old_names_in_the_config(self):
        cfg, warns = config.validate({
            "lanes": {"enabled": ["global", "people", "mine", "comments", "favourites"]},
            "notify": {"lanes": ["people", "list:Друзья"], "except": ["global"]},
            "window": {"start_lane": "comments", "icon_count": ["comments"],
                       "columns": ["people", "home"]}})
        self.assertEqual(warns, [])
        self.assertEqual(cfg["lanes"]["enabled"],
                         ["federated", "home", "my_posts", "replies", "my_likes"])
        self.assertEqual(cfg["notify"]["lanes"], ["home", "list:Друзья"])
        self.assertEqual(cfg["notify"]["except"], ["federated"])
        self.assertEqual(cfg["ui"]["start_lane"], "replies")
        self.assertEqual(cfg["ui"]["columns"], ["home"])  # the same lane once

    def test_icon_count_picks_like_notify(self):
        # the icon's count takes "all", "lists" and "list:Друзья", and an except list,
        # the same way as notifications
        cfg, warns = config.validate({"window": {"icon_count": ["all"],
                                                 "icon_count_except": ["people",
                                                                       "list:Новости"]}})
        self.assertEqual(warns, [])
        self.assertEqual(cfg["ui"]["icon_count_except"], ["home", "list:Новости"])
        with self.assertRaises(config.ConfigError):
            config.validate({"ui": {"icon_count_except": ["all"]}})  # "all" only picks
        with self.assertRaises(config.ConfigError):
            config.validate({"ui": {"icon_count": ["nonsense"]}})

    def test_remembered_state_follows(self):
        s = Store(self.tmp / "s.db")
        s.kv_set("schema", 2)
        s.kv_set("ui.lane", "comments")
        s.kv_set("ui.columns", ["people", "activity"])
        s.kv_set("ui.conversations.comments", True)
        s.kv_set("ui.posts_only.people", True)
        s.close()
        s = Store(self.tmp / "s.db")
        self.assertEqual(s.kv_get("ui.lane"), "replies")
        self.assertEqual(s.kv_get("ui.columns"), ["home", "activity"])
        self.assertTrue(s.kv_get("ui.conversations.replies"))
        self.assertTrue(s.kv_get("ui.posts_only.home"))
        self.assertIsNone(s.kv_get("ui.conversations.comments"))
        s.kv_set("ui.lane", "comments")  # a v3 database is left alone
        s.close()
        s = Store(self.tmp / "s.db")
        self.assertEqual(s.kv_get("ui.lane"), "comments")
        s.close()


class RepeatBoostsTest(TmpDir):
    def test_v4_knows_where_stored_posts_first_came(self):
        s = Store(self.tmp / "s.db")
        orig = status("010", BOB, minute=10)
        again = dict(status("020", NEWS, minute=20), reblog=orig)
        s.put_items("home", [("010", orig, orig["created_at"]),
                             ("020", again, again["created_at"])])
        s.db.execute("DELETE FROM first_seen")  # as a v3 database had it
        s.kv_set("schema", 3)
        s.close()
        s = Store(self.tmp / "s.db")
        self.assertEqual(s.first_seen("home", ["010"]), {"010": "010"})
        s.close()


    def test_v6_knows_where_stored_posts_first_came_into_fedtail(self):
        s = Store(self.tmp / "s.db")
        orig = status("010", BOB, minute=10)
        again = dict(status("020", NEWS, minute=20), reblog=orig)
        s.put_items("home", [("010", orig, orig["created_at"])])
        s.put_items("list:L1", [("020", again, again["created_at"])])
        self.assertEqual(s.first_seen(EVERYWHERE, ["010"]), {"010": "010"})
        s.db.execute("DELETE FROM first_seen WHERE source=?", (EVERYWHERE,))  # v5's
        s.kv_set("schema", 5)
        s.close()
        s = Store(self.tmp / "s.db")
        self.assertEqual(s.first_seen(EVERYWHERE, ["010"]), {"010": "010"})
        # forgotten by every lane: forgotten by fedtail too
        s.prune("home", 0)
        s.prune("list:L1", 0)
        self.assertEqual(s.gc()["first_seen"], 1)
        self.assertEqual(s.first_seen(EVERYWHERE, ["010"]), {})
        s.close()


class AliasTest(TmpDir):
    def test_aliases(self):
        from fedtail.core.store import alias_number, alias_text
        self.assertEqual(alias_text(1), "a00")
        for n in (1, 2, 35, 36, 1000, 33696, 33697, 2_000_000):
            self.assertEqual(alias_number(alias_text(n)), n)
            self.assertTrue(alias_text(n)[0].isalpha())
        self.assertIsNone(alias_number("#!!"))
        s = Store(self.tmp / "a.db")
        a = s.aliases(["X", "Y"])
        self.assertEqual(s.aliases(["Y", "Z"])["Y"], a["Y"])  # stable
        self.assertEqual(len({*a.values(), s.aliases(["Z"])["Z"]}), 3)  # unique
        self.assertEqual(s.by_alias("#" + a["X"]), "X")
        s.close()

    def test_derived_names_are_the_same_on_every_device(self):
        from fedtail.core.store import SHORT_LEN, short_code
        one, two = Store(self.tmp / "one.db"), Store(self.tmp / "two.db")
        a = one.aliases(["01J9", "01JA"])
        b = two.aliases(["01JA", "01J9"])  # another order, another database
        self.assertEqual(a, b)
        self.assertEqual(len(a["01J9"]), SHORT_LEN)
        self.assertTrue(a["01J9"][0].isalpha())
        self.assertEqual(two.by_alias("#" + a["01J9"]), "01J9")
        self.assertEqual(two.by_alias(short_code("01J9")), "01J9")  # the full code too
        one.close()
        two.close()

    def test_old_counter_names_stay(self):
        s = Store(self.tmp / "old.db")
        with s.lock:  # a name given by an older fedtail
            s.db.execute("INSERT INTO aliases (status_id) VALUES ('OLD')")
        names = s.aliases(["OLD", "NEW"])
        self.assertEqual(names["OLD"], "a00")
        self.assertEqual(s.by_alias("a00"), "OLD")
        self.assertEqual(len(names["NEW"]), 5)
        self.assertEqual(s.by_alias(names["NEW"]), "NEW")
        s.close()

    def test_clashing_beginnings_grow_longer(self):
        from fedtail.core import store as store_mod
        s = Store(self.tmp / "clash.db")
        real_code = store_mod.short_code
        fake = {"P": "kqzzz001", "Q": "kqzzz002"}
        store_mod.short_code = lambda sid: fake.get(sid) or real_code(sid)
        try:
            names = s.aliases(["P", "Q"])
        finally:
            store_mod.short_code = real_code
        self.assertEqual(names, {"P": "kqzzz001", "Q": "kqzzz002"})  # as long as it takes
        self.assertEqual(s.by_alias("kqzzz001"), "P")
        self.assertEqual(s.by_alias("kqzzz002"), "Q")
        s.close()


class StoreLockTest(TmpDir):
    def test_failed_begin_releases_lock(self):
        import threading
        s = Store(self.tmp / "s.db")
        s.db.execute("BEGIN")  # simulate a dangling transaction
        with self.assertRaises(sqlite3.OperationalError):
            s.mark_read(["1"])
        s.db.execute("ROLLBACK")
        done = []
        t = threading.Thread(target=lambda: (s.mark_read(["2"]), done.append(1)))
        t.start()
        t.join(2)
        self.assertEqual(done, [1])  # another thread can still get the lock
        s.close()


class CoreTest(TmpDir):
    def make(self, **over):
        FakeApi.world = fakes.World()
        user = {"feed": {"first_run_mark_read": False, "page_size": 3},
                "lanes": {"enabled": fakes.CLASSIC_LANES}}
        for k, v in over.items():
            user.setdefault(k, {}).update(v)
        cfg, _ = config.validate(user)
        p = paths.resolve("t", config=str(self.tmp / "c.toml"), data=str(self.tmp / "d"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        core = Core(cfg, p, api_class=FakeApi)
        core._origin_json = lambda url: None  # tests never reach other servers
        self.events = []
        core.events.on("*", lambda n, pl: self.events.append((n, pl)))
        self.addCleanup(core.shutdown)
        return core, FakeApi.world

    def test_emoji_suggestions(self):
        core, w = self.make()
        w.emoji = [{"shortcode": "blobcat"}, {"shortcode": "catjam"}, {"shortcode": "hidden_cat",
                                                                    "visible_in_picker": False},
                   {"shortcode": "dog"}]
        core.connect().result()
        self.assertEqual(core.emoji_suggestions("cat"), [])  # not fetched yet
        core.prepare_emoji()
        deadline = time.time() + 5
        while not core._emoji and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual([c for c, _e in core.emoji_suggestions("cat")], ["catjam", "blobcat"])
        self.assertEqual(core.emoji_suggestions(""), [])

    def test_featured_tags_and_people(self):
        core, w = self.make()
        core.connect().result()
        self.assertEqual(core.featured("B").result(), {"tags": [], "people": []})
        w.featured["B"] = {"tags": [{"name": "x"}], "people": [NEWS]}
        got = core.featured("B").result()
        self.assertEqual((got["tags"][0]["name"], got["people"][0]["id"]), ("x", "N"))

    def test_filtered_notifications(self):
        core, w = self.make()
        core.connect().result()
        self.assertIsNone(core.filtered().result())  # no such API: nothing to show
        self.assertFalse(core.supports("notification_policy"))  # and not asked again
        core.unsupported.discard("notification_policy")  # (a server upgraded since)
        w.policy = {"for_not_following": "accept", "for_new_accounts": "filter"}
        w.held = [{"id": "r1", "account": BOB, "notifications_count": "2"}]
        got = core.filtered().result()
        self.assertEqual(got["pending"], 1)
        self.assertEqual(got["policy"]["for_new_accounts"], "filter")
        core.answer_filtered("r1", True).result()
        self.assertEqual(w.answered, [("r1", True)])
        core.set_filter_policy(for_not_following="drop").result()
        self.assertEqual(w.policy["for_not_following"], "drop")
        with self.assertRaises(ValueError):
            core.set_filter_policy(for_everyone="drop")

    def test_announcements_not_read_oldest_first(self):
        core, w = self.make()
        w.announcements = [{"id": "2", "read": False, "published_at": "2099-01-02"},
                           {"id": "1", "read": False, "published_at": "2099-01-01"},
                           {"id": "0", "read": True}]
        core.connect().result()
        self.assertEqual([a["id"] for a in core.announcements().result()], ["1", "2"])
        core.dismiss_announcement("1").result()
        self.assertEqual([a["id"] for a in core.announcements().result()], ["2"])
        core.api.announcements = lambda: (_ for _ in ()).throw(ApiError(404, "no"))
        self.assertEqual(core.announcements().result(), [])
        core.cfg["ui"]["announcements"] = "off"
        self.assertEqual(core.announcements().result(), [])

    def test_catch_up_forward_without_holes(self):
        core, w = self.make()
        for i in range(1, 5):
            w.add(status(f"{i:03d}", BOB, minute=i), home=True)
        core.connect().result()
        core.poll_once()
        self.assertEqual(len(core.lane_entries("home")), 3)  # first fetch = one page
        for i in range(5, 13):
            w.add(status(f"{i:03d}", BOB, minute=i), home=True)
        core.poll_once()
        ids = [st["id"] for _, st in core.lane_entries("home")]
        self.assertEqual(ids, [f"{i:03d}" for i in range(2, 13)])  # 005..012 fetched in pages
        self.assertTrue(any(c[2] for c in w.calls if c[0] == "home"))  # used min_id
        core.load_older("home").result()
        ids = [st["id"] for _, st in core.lane_entries("home")]
        self.assertEqual(ids[0], "001")
        self.assertIn("001", core.store.read_set(["001"]))  # history counts as read

    def test_long_form_from_the_authors_server(self):
        core, w = self.make()
        st = w.add(status("060", BOB, vis="public"), home=True)
        st["uri"] = "https://blog.example/p/1"
        asked = []

        def origin(url):
            asked.append(url)
            return {"type": "Article", "name": "Длинное", "content": "<p>всё</p>"}
        core._origin_json = origin
        got = core.long_form(st).result()
        self.assertEqual((got["name"], got["content"]), ("Длинное", "<p>всё</p>"))
        self.assertEqual(asked, ["https://blog.example/p/1"])
        st["uri"] = "tag:odd"  # nothing to ask
        self.assertIsNone(core.long_form(st).result())

    def test_server_software_from_nodeinfo(self):
        core, _w = self.make()
        asked = []
        docs = {"https://far.example/.well-known/nodeinfo": {"links": [
                    {"rel": "http://nodeinfo.diaspora.software/ns/schema/2.0",
                     "href": "https://far.example/nodeinfo/2.0"}]},
                "https://far.example/nodeinfo/2.0": {"software": {"name": "gotosocial",
                                                                  "version": "0.17.3"}}}

        def origin(url):
            asked.append(url)
            return docs.get(url)
        core._origin_get = origin
        self.assertEqual(core.server_software("far.example").result(), "GoToSocial 0.17.3")
        self.assertEqual(core.server_software("far.example").result(), "GoToSocial 0.17.3")
        self.assertEqual(len(asked), 2)  # the second time from the week's memory
        self.assertEqual(core.server_software("silent.example").result(), "")
        core.cfg["feed"]["server_info"] = False
        self.assertEqual(core.server_software("other.example").result(), "")
        self.assertEqual(len(asked), 3)  # off: nobody asked

    def test_a_thread_opened_while_connecting_waits_for_the_connection(self):
        """Asked before the connection was made (the terminal's thread screen opened as it
        started), the thread failed at once — no client yet — and the screen said
        "loading" for good (CI, 13–14.12). Now it waits for the connection; none in time:
        "connecting…", not an AttributeError."""
        from unittest import mock
        core, w = self.make()
        w.add(status("060", BOB, vis="public"), home=True)
        fut = core.thread("060")  # no connection yet
        time.sleep(0.2)
        self.assertFalse(fut.done())
        core.connect().result()
        self.assertEqual([n.status["id"] for n in fut.result(5)], ["060"])
        from fedtail.core.proto import Error as ProtoError
        other, _w = self.make()
        with mock.patch.object(type(other), "CONNECT_WAIT_S", 0.2):
            with self.assertRaises(ProtoError) as e:
                other.thread("060").result(5)
        self.assertEqual(e.exception.status, 0)

    def test_honest_counters_on_thread_open(self):
        core, w = self.make(feed={"honest_counters": True})
        st = w.add(status("050", BOB, vis="public"), home=True)
        st["uri"] = "https://mastodon.social/users/bob/statuses/9"
        asked = []

        def origin(url):
            asked.append(url)
            return {"uri": st["uri"], "favourites_count": 12, "reblogs_count": 2,
                    "replies_count": 0}
        core._origin_get = origin
        core.connect().result()
        core.thread("050").result()
        deadline = time.time() + 5
        while core.store.get_status("050")["favourites_count"] != 12 and time.time() < deadline:
            time.sleep(0.01)  # the check runs in the background
        self.assertEqual(asked, ["https://mastodon.social/api/v1/statuses/9"])
        self.assertEqual(core.store.get_status("050")["favourites_count"], 12)
        core.thread("050").result()
        time.sleep(0.2)
        self.assertEqual(len(asked), 1)  # not again within ten minutes

    def test_people_tags_and_resolving(self):
        core, w = self.make()
        st = w.add(status("070", BOB, text="про #Linux и прочее"), home=True)
        core.connect().result()
        self.assertFalse(core.relationship("B").result()["following"])
        self.assertTrue(core.follow("B").result()["following"])
        self.assertTrue(core.followed_since("B"))  # the server won't say: written down here
        self.assertEqual([s["id"] for s in core.tag_timeline("linux").result()], ["070"])
        self.assertEqual(core.resolve(st["url"]).result()[0], "status")
        self.assertEqual(core.resolve(BOB["url"]).result()[0], "account")
        self.assertIsNone(core.resolve("https://nowhere.example/@x").result())

    def test_search_people_and_tags(self):
        core, w = self.make()
        w.add(status("080", BOB), home=True)
        core.connect().result()
        res = core.search("bob").result()
        self.assertEqual([a["id"] for a in res["accounts"]], ["B"])
        self.assertFalse(res["relations"]["B"]["following"])
        core.follow("B").result()
        got, nxt = core.people("ME", "following").result()
        self.assertEqual([a["id"] for a in got["accounts"]], ["B"])
        self.assertIsNone(nxt)
        self.assertEqual([t["name"] for t in core.search("#lin").result()["hashtags"]], ["linux"])
        core.follow_tag("linux").result()
        self.assertTrue(core.tag_info("linux").result()["following"])
        self.assertEqual([t["name"] for t in core.followed_tags().result()], ["linux"])

    def test_browse_lanes_fetch_only_while_open(self):
        core, w = self.make()
        w.add(status("090", BOB), home=True)
        core.connect().result()
        core.poll_once()
        self.assertEqual(core.lane_entries("federated"), [])  # not open: not fetched
        core.set_active_lane("federated")
        core.poll_once()
        self.assertEqual([st["id"] for _, st in core.lane_entries("federated")], ["090"])
        from fedtail.core import lanes
        groups = dict(lanes.grouped(core.lanes))
        self.assertEqual(groups["standard"], ["federated", "home", "local", "bots"])
        self.assertEqual(groups["personal"][:4], ["my_posts", "direct", "mentions", "replies"])
        self.assertEqual([g for g, _n in lanes.grouped(core.lanes)][-1], "lists")

    def test_browse_lane_in_a_column(self):
        """Columns side by side: a browse lane among them is fetched though another
        lane is the one in focus."""
        core, w = self.make()
        w.add(status("091", BOB), home=True)
        core.connect().result()
        core.set_active_lane("home")
        core.set_active_lanes(["home", "federated"])
        core.poll_once()
        self.assertEqual([st["id"] for _, st in core.lane_entries("federated")], ["091"])
        core.set_active_lanes([])
        w.add(status("092", BOB, minute=9), home=True)
        core.poll_once()
        self.assertNotIn("092", [st["id"] for _, st in core.lane_entries("federated")])

    def test_bookmarks(self):
        core, w = self.make()
        st = w.add(status("095", BOB), home=True)
        w.add(status("096", BOB, minute=5, text="old one"), home=True)
        w.statuses["096"]["bookmarked"] = True  # bookmarked from another client
        core.connect().result()
        core.poll_once()
        core.bookmark(st).result()  # here: shows at once
        self.assertEqual([s["id"] for _, s in core.lane_entries("bookmarks")], ["095"])
        core.set_active_lane("bookmarks")
        core.poll_once()  # the server's list joins in
        self.assertEqual(sorted(s["id"] for _, s in core.lane_entries("bookmarks")),
                         ["095", "096"])
        core.bookmark(core.store.get_status("095")).result()  # toggled off
        self.assertEqual([s["id"] for _, s in core.lane_entries("bookmarks")], ["096"])

    def test_followed_among_explains_home_replies(self):
        core, w = self.make()
        carol = fakes.acct("C", "carol@x.example")
        w.following.add("B")
        core.connect().result()
        got = core.followed_among([ME, BOB, carol, BOB]).result()
        self.assertEqual([a["id"] for a in got], ["B"])  # me left out, once each
        self.assertEqual(core.followed_among([ME]).result(), [])

    def test_new_replies_announced_for_open_threads(self):
        core, w = self.make()
        w.add(status("110", BOB, minute=1), home=True)
        core.connect().result()
        core.poll_once()
        seen = []
        core.events.on("arrived", lambda name, payload: seen.append((name, payload)))
        w.add(status("111", BOB, "110", "B", minute=2), home=True)
        core.poll_once()
        arrived = [p for n, p in seen if n == "arrived"]
        self.assertEqual(arrived, [[("111", "110")]])

    def test_the_core_says_which_open_thread_grew(self):
        """An answer to any post of an opened thread — a round's, my own sent — grows
        that thread (thread_grew with its root), decided here for every interface; my
        answer, stored as it is sent, showed only on opening anew (30.10)."""
        from unittest import mock
        core, w = self.make()
        w.add(status("110", BOB, minute=1), home=True)
        w.add(status("111", BOB, "110", "B", minute=2), home=True)
        core.connect().result()
        core.poll_once()
        core.thread("111").result()
        grew = []
        core.events.on("thread_grew", lambda name, payload: grew.append(payload))
        w.add(status("112", BOB, "111", "B", minute=3), home=True)
        core.poll_once()
        self.assertEqual(grew, ["110"])
        grew.clear()
        with mock.patch.object(core, "poll_now"):  # no round to bring it
            mine = core.post("me too", "private", reply_to="112").settled.result()
        self.assertEqual(grew, ["110"])  # an answer to the round's answer: the thread's too
        grew.clear()
        w.add(status("120", BOB, minute=4), home=True)  # in no thread opened
        core.post("other", "private", reply_to="120").settled.result()
        self.assertEqual(grew, [])
        self.assertTrue(mine["id"])

    def test_follow_requests_event_only_on_change(self):
        core, w = self.make()
        core.connect().result()
        seen = []
        core.events.on("requests_updated", lambda name, payload: seen.append(len(payload)))
        core.poll_once()
        core.poll_once()
        self.assertEqual(seen, [0])  # the first look, then nothing new: quiet
        w.requests.append(fakes.acct("R", "reader@x.example"))
        core.poll_once()
        core.poll_once()
        self.assertEqual(seen, [0, 1])

    def test_thread_is_the_same_from_any_post(self):
        core, w = self.make()
        root = w.add(status("130", BOB, minute=1, vis="public"))
        w.add(status("131", NEWS, "130", "B", minute=2, vis="public"))   # branch one
        w.add(status("132", ME, "131", "N", minute=3, vis="public"))
        w.add(status("133", fakes.acct("H", "hub@x.example"), "130", "B", minute=4,
                      vis="public"))                                    # branch two
        core.connect().result()
        core.cfg["feed"]["complete_threads"] = False
        ids = lambda sid: [n.status["id"] for n in core.thread(sid).result()]
        # a server's context of 133 knows nothing of 131/132 (siblings): read from the top
        self.assertEqual(ids("133"), ids("132"))
        self.assertEqual(ids("133"), ["130", "131", "132", "133"])
        del root

    def test_thread_completed_from_the_origin(self):
        core, w = self.make()
        root = w.add(status("140", BOB, minute=1, vis="public"))
        root["uri"] = "https://far.example/objects/140"
        w.add(status("141", ME, "140", "B", minute=2, vis="public"))
        lost = status("142", fakes.acct("K", "kos@far.example"), "140", "B", minute=3,
                      vis="public")
        lost["uri"] = "https://far.example/objects/142"
        w.remote[lost["uri"]] = lost  # my server never got this one
        far = {"https://far.example/objects/140": {
            "id": "https://far.example/objects/140",
            "replies": {"type": "Collection", "first": {
                "type": "CollectionPage",
                "items": ["https://example.test/s/141", "https://far.example/objects/142"]}}}}
        asked = []
        core._origin_json = lambda url: asked.append(url) or far.get(url)
        grew = []
        core.events.on("thread_grew", lambda _n, p: grew.append(p))
        core.connect().result()
        first = [n.status["id"] for n in core.thread("141").result()]
        self.assertEqual(first, ["140", "141"])
        import time
        end = time.time() + 5
        while not grew and time.time() < end:  # the look runs in the background
            time.sleep(0.01)
        self.assertEqual(grew, ["140"])
        self.assertEqual([n.status["id"] for n in core.thread("141").result()],
                         ["140", "141", "142"])
        self.assertIn("https://far.example/objects/140", asked)
        # not again right away; never without the flag
        asked.clear()
        core.thread("141").result()
        time.sleep(0.2)
        self.assertEqual(asked, [])

    def test_thread_completed_from_the_context_collection(self):
        """A server that lists the whole conversation (the post's "context"): read in
        one go, activities and posts alike, paged."""
        from fedtail.core import replies
        objs = {
            "https://far.example/objects/1": {
                "id": "https://far.example/objects/1",
                "context": "https://far.example/contexts/1",
                "replies": {"type": "Collection", "items": ["https://far.example/never"]}},
            "https://far.example/contexts/1": {
                "type": "OrderedCollection", "first": "https://far.example/contexts/1?p=1",
                "orderedItems": [{"type": "Create",
                                  "object": {"id": "https://far.example/objects/2"}}]},
            "https://far.example/contexts/1?p=1": {
                "type": "OrderedCollectionPage",
                "orderedItems": ["https://far.example/objects/1",
                                 "https://far.example/objects/3"]},
        }
        got = replies.context_uris(objs.get, "https://far.example/objects/1")
        self.assertEqual(got, ["https://far.example/objects/2", "https://far.example/objects/3"])
        # no context list: [] (the replies walk takes over)
        self.assertEqual(replies.context_uris(objs.get, "https://far.example/objects/2"), [])

    def test_polls_vote_and_refresh(self):
        core, w = self.make()
        st = w.add(status("120", BOB, minute=1, text="чай или кофе?"), home=True)
        st["poll"] = {"id": "P1", "expired": False, "multiple": False, "voted": False,
                      "own_votes": [], "votes_count": 3, "voters_count": 3,
                      "expires_at": "2099-01-01T00:00:00Z",
                      "options": [{"title": "чай", "votes_count": 2},
                                  {"title": "кофе", "votes_count": 1}]}
        core.connect().result()
        core.poll_once()
        got = []
        core.events.on("status_updated", lambda _n, p: got.append(p["id"]))
        voted = core.vote(core.store.get_status("120"), [1]).result()
        self.assertTrue(voted["poll"]["voted"])
        self.assertEqual(voted["poll"]["own_votes"], [1])
        self.assertEqual([o["votes_count"] for o in voted["poll"]["options"]], [2, 2])
        self.assertEqual(core.store.get_status("120")["poll"]["voters_count"], 4)  # stored
        self.assertEqual(got, ["120"])  # cards update everywhere
        with self.assertRaises(ApiError):
            core.vote(core.store.get_status("120"), [0]).result()  # once is enough
        w.statuses["120"]["poll"]["options"][0]["votes_count"] = 9  # others voted meanwhile
        fresh = core.refresh_poll(core.store.get_status("120")).result()
        self.assertEqual(fresh["poll"]["options"][0]["votes_count"], 9)

    def test_silence_mute_block_filters(self):
        core, w = self.make(ui={"arts_mode": False})
        w.add(status("100", BOB, minute=1), home=True)
        w.add(status("101", NEWS, minute=2), home=True)
        spam = w.add(status("102", fakes.acct("S", "spam@x.example"), minute=3), home=True)
        spam["filtered"] = [{"filter": {"id": "F1", "title": "крипта", "filter_action": "hide"},
                             "keyword_matches": ["крипта"]}]
        core.connect().result()
        core.poll_once()
        self.assertEqual([st["id"] for _, st in core.lane_entries("home")], ["100"])
        core.mute("B").result()  # gone from every lane at once
        self.assertEqual(core.lane_entries("home"), [])
        core.mute("B", False).result()
        core.block("N").result()
        self.assertEqual(core.lane_entries("bots"), [])
        self.assertEqual(w.blocked, {"N"})
        f = core.add_filter("шум", ["крипта", "nft"], "hide").result()
        self.assertEqual([x["title"] for x in core.filters().result()], ["шум"])
        core.delete_filter(f["id"]).result()
        self.assertEqual(core.filters().result(), [])
        w.muted.add("B")  # muted from another client: picked up on refresh
        core._silence_checked = None
        core.poll_once()
        self.assertEqual(core.lane_entries("home"), [])
        # arts mode: a server filter hides nothing; your own mutes and blocks still do
        self.assertTrue(core.silenced(spam))
        core.cfg["ui"]["arts_mode"] = True
        self.assertFalse(core.silenced(spam))
        self.assertTrue(core.silenced(w.statuses["100"]))  # B is still muted

    def test_profile_shows_posts_replies_media(self):
        core, w = self.make(feed={"page_size": 10})
        w.add(status("120", BOB, minute=1))
        w.add(status("121", BOB, reply_to="9", reply_acc="N", minute=2))  # to someone else
        w.add(status("122", BOB, reply_to="120", reply_acc="B", minute=3))  # their thread
        pic = w.add(status("123", BOB, minute=4))
        pic["media_attachments"] = [{"id": "m1", "type": "image", "url": "u"}]
        core.connect().result()

        def ids(show):
            return sorted(st["id"] for st in core.account_statuses("B", show=show).result())
        self.assertEqual(ids("all"), ["120", "121", "122", "123"])
        self.assertEqual(ids("posts"), ["120", "122", "123"])
        self.assertEqual(ids("media"), ["123"])
        self.assertEqual(ids("whatever"), ids("all"))  # unknown: everything

    def test_mute_for_a_while_and_posts_only(self):
        core, w = self.make()
        core.connect().result()
        core.mute("B", duration=3600, notifications=False).result()
        self.assertEqual(w.mute_terms["B"], {"duration": 3600, "notifications": False})
        self.assertIn("B", core.muted)
        core.mute("B", False).result()
        self.assertNotIn("B", w.mute_terms)
        core.mute("B").result()  # plain: for good, notifications too
        self.assertEqual(w.mute_terms["B"], {"duration": 0, "notifications": True})

    def test_filter_for_a_while(self):
        core, w = self.make()
        core.connect().result()
        f = core.add_filter("спойлеры", ["финал"], "warn", expires_in=86400).result()
        self.assertEqual(w.filters[f["id"]]["expires_in"], 86400)
        g = core.add_filter("навсегда", ["x"]).result()
        self.assertIsNone(w.filters[g["id"]]["expires_in"])

    def test_hide_one_post(self):
        core, w = self.make(ui={"arts_mode": False})
        w.add(status("130", BOB, minute=1), home=True)
        w.add(status("131", BOB, minute=2), home=True)
        core.connect().result()
        core.poll_once()
        self.assertEqual(core.unhide_post("130").result(), False)  # no filter yet
        core.hide_post(w.statuses["130"]).result()  # a dict does too
        self.assertEqual([st["id"] for _, st in core.lane_entries("home")], ["131"])
        mine = [f for f in w.filters.values() if f["title"] == core.HIDDEN_POSTS]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["filter_action"], "hide")
        self.assertEqual([x["status_id"] for x in mine[0]["statuses"]], ["130"])
        core.hide_post("131").result()  # the same filter, not a second one
        self.assertEqual(len([f for f in w.filters.values()
                              if f["title"] == core.HIDDEN_POSTS]), 1)
        self.assertTrue(core.unhide_post("130").result())
        self.assertEqual([x["status_id"] for x in mine[0]["statuses"]], ["131"])
        again = Core(core.cfg, core.paths, api_class=FakeApi)  # …and after a restart
        self.addCleanup(again.shutdown)
        again._origin_json = lambda url: None
        with mock.patch.object(FakeApi, "filters", side_effect=OSError("out")):
            again.connect().result()
            self.assertEqual([st["id"] for _, st in again.lane_entries("home")], ["130"])
        next(f for f in w.filters.values() if f["title"] == core.HIDDEN_POSTS)["statuses"] = []
        again._refresh_silence()  # shown again in another client
        self.assertEqual([st["id"] for _, st in again.lane_entries("home")], ["130", "131"])
        self.assertFalse(core.unhide_post("999").result())  # never hidden
        mine[0]["statuses"] = []
        core._refresh_silence()
        core.hide_post("131").result()  # …and shown elsewhere before any look at the filters
        mine[0]["statuses"] = []
        core._refresh_silence()
        self.assertEqual(core.hidden_posts, set())
        core.hide_post("131").result()
        core._refresh_silence()
        real = core.api.unfilter_status

        def meanwhile(fsid):  # a look at the filters while the server is being told
            core._refresh_silence()
            self.assertEqual(core.hidden_posts, {"131"})
            return real(fsid)
        with mock.patch.object(core.api, "unfilter_status", meanwhile):
            core.unhide_post("131").result()
        self.assertEqual(core.hidden_posts, set())
        third = Core(core.cfg, core.paths, api_class=FakeApi)
        self.addCleanup(third.shutdown)
        third._take_kept_silence()  # the filters kept are older than the posts kept
        self.assertEqual(third.hidden_posts, set())
        core.hide_post("131").result()
        self.assertEqual([st["id"] for _, st in core.lane_entries("home")], ["130"])

    def test_list_replies_policy(self):
        core, w = self.make()
        core.connect().result()
        x = core.create_list("друзья", replies_policy="followed").result()
        self.assertEqual(w.lists[x["id"]]["replies_policy"], "followed")
        core.update_list(x["id"], "друзья", False, replies_policy="none").result()
        self.assertEqual(w.lists[x["id"]]["replies_policy"], "none")
        core.update_list(x["id"], "други", False).result()  # untouched when not given
        self.assertEqual(w.lists[x["id"]]["replies_policy"], "none")
        y = core.create_list("просто").result()
        self.assertEqual(w.lists[y["id"]]["replies_policy"], "list")

    def test_edit_my_post(self):
        core, w = self.make()
        mine = w.add(status("110", ME, text="очепятка"), home=True)
        mine["media_attachments"] = [{"id": "m9", "type": "image", "url": "u"}]
        core.connect().result()
        self.assertEqual(core.source(mine).result()["text"], "очепятка")
        st = core.edit(mine, "опечатка", "", draft_key="edit:110").result()
        self.assertIn("опечатка", core.store.get_status("110")["content"])
        self.assertEqual([m["id"] for m in st["media_attachments"]], ["m9"])  # kept
        self.assertTrue(st.get("edited_at"))
        self.assertEqual(len(core.history(mine).result()), 2)
        # what the editor doesn't touch goes as it was: Mastodon takes "not sent" for
        # "none" — sensitive pictures shown, the poll gone (21.11)
        mine["sensitive"] = True
        mine["poll"] = {"options": [{"title": "да"}, {"title": "нет"}], "multiple": False}
        with mock.patch.object(FakeApi, "edit_status", autospec=True,
                               side_effect=FakeApi.edit_status) as ed:
            core.edit(mine, "ещё раз", "").result()
        self.assertTrue(ed.call_args.kwargs["sensitive"])
        self.assertEqual(ed.call_args.kwargs["poll"], mine["poll"])

    def test_deep_find_extends_the_lane(self):
        core, w = self.make(feed={"render_limit": 20, "page_size": 40})
        for i in range(1, 41):
            w.add(status(f"{i:03d}", BOB, minute=i % 60, text="иголка" if i == 3 else "сено"),
                  home=True)
        core.connect().result()
        core.poll_once()  # all 40 stored, the lane shows the newest 20
        self.assertNotIn("003", [st["id"] for _, st in core.lane_entries("home")])
        res = core.deep_find("home", "ИГОЛКА").result()
        self.assertEqual(res, {"total": 1, "more": True})
        self.assertIn("003", [st["id"] for _, st in core.lane_entries("home")])
        self.assertEqual(core.deep_find("home", "нету").result(), {"total": 0, "more": False})

    def test_the_window_keeps_the_reading_place(self):
        """A busy lane: new posts came, the newest render_limit moved on — the posts the
        reader stood at (and a page above) stay in it; a place far off doesn't count."""
        core, w = self.make(feed={"render_limit": 20, "page_size": 40})
        for i in range(1, 41):
            w.add(status(f"{i:03d}", BOB, minute=i % 60), home=True)
        core.connect().result()
        core.poll_once()

        def ids():
            return [st["id"] for _, st in core.lane_entries("home")]
        self.assertEqual(ids()[0], "021")
        core.set_state("stood.home", "025")
        for i in range(41, 51):
            w.add(status(f"{i:03d}", BOB, minute=i % 60), home=True)
        core.poll_once()
        core.cfg["feed"]["page_size"] = 3  # a page above the place
        core._lane_cache.clear()
        self.assertEqual(ids()[0], "022")
        self.assertEqual(ids()[-1], "050")
        core.set_state("stood.home", "002")  # beyond twice the window: as ever
        core._lane_cache.clear()
        self.assertEqual(ids()[0], "031")
        self.assertEqual(len(ids()), 20)
        core.set_state("stood.home", "")  # stood at the end: as ever
        core._lane_cache.clear()
        self.assertEqual(ids()[0], "031")

    def test_find_in_every_lane(self):
        core, w = self.make(feed={"render_limit": 20, "page_size": 40})
        for i in range(1, 41):
            w.add(status(f"{i:03d}", BOB, minute=i % 60,
                         text="иголка" if i in (3, 38) else "сено"), home=True)
        core.connect().result()
        core.poll_once()
        hits = core.find_everywhere("ИГОЛКА").result()
        home = [h for h in hits if h["lane"] == "home"]
        # newest first, each with its place in the lane counted from the newest
        self.assertEqual([(h["status_id"], h["index"]) for h in home],
                         [("038", 3), ("003", 38)])
        self.assertEqual(len({h["status_id"] for h in hits}), len(hits))  # once each
        self.assertFalse(core.reveal_in_lane("home", 3))  # on screen already
        self.assertTrue(core.reveal_in_lane("home", 38))
        self.assertIn("003", [st["id"] for _, st in core.lane_entries("home")])
        self.assertEqual(core.find_everywhere("нету").result(), [])

    def test_work_after_shutdown_is_turned_away_quietly(self):
        # a window timer or a badge count at exit: no RuntimeError, no closed database
        import threading
        core, _w = self.make()
        core.connect().result()
        running = threading.Event()
        done = []

        def slow():
            running.set()
            time.sleep(0.3)
            done.append(core.store.kv_get("x"))  # the database is still open meanwhile
        core.bg.submit(slow)
        running.wait(2)
        core.shutdown()
        self.assertEqual(done, [None])
        self.assertTrue(core.submit(lambda: 1).cancelled())
        self.assertTrue(core.bg.submit(lambda: 1).cancelled())

    def test_boosts_do_not_bring_old_posts_again(self):
        core, w = self.make()
        core.connect().result()
        w.add(status("010", BOB, minute=10), home=True)
        core.poll_once()

        zed = fakes.acct("Z", "zed@example.org")

        def boost(sid, of, minute, who=zed):
            b = status(sid, who, minute=minute)
            b["reblog"] = w.statuses.setdefault(of, status(of, BOB, minute=1))
            w.add(b, home=True)

        boost("020", "010", 20)                  # a post I have here, boosted
        boost("021", "005", 21)                  # an old post, first time here: shows
        boost("022", "005", 22, who=fakes.ME)    # …and the same again
        core.store.mark_read(["006"])            # read in a thread somewhere
        boost("023", "006", 23)
        core.poll_once()
        shown = lambda: [i for i, _ in core.lane_entries("home")]
        self.assertEqual(shown(), ["010", "021"])
        self.assertEqual(core.unread_count("home"), 2)
        boost("030", "005", 30)                  # a week later, boosted once more
        boost("031", "010", 31)
        core.poll_once()
        self.assertEqual(shown(), ["010", "021"])
        core.cfg["feed"]["repeat_boosts"] = True  # like everyone else: every boost shows
        self.assertEqual(shown(), ["010", "020", "021", "022", "023", "030", "031"])

    def test_a_boost_of_what_came_in_another_lane_is_a_repeat(self):
        """NOTES/20: bots recommending the same post one after another, each in a lane of
        its own, and boosts of posts home has already: once for fedtail, not per lane."""
        core, w = self.make()
        zed, yan = fakes.acct("Z", "zed@example.org"), fakes.acct("Y", "yan@example.org")
        w.lists["L1"] = {"title": "Боты", "exclusive": False, "members": {"Z"}}
        w.lists["L2"] = {"title": "Ещё боты", "exclusive": False, "members": {"Y"}}
        core.connect().result()
        w.add(status("010", BOB, minute=10), home=True)  # followed: home has it
        core.poll_once()

        def boost(sid, of, minute, who):
            b = status(sid, who, minute=minute)
            b["reblog"] = w.statuses.setdefault(of, status(of, BOB, minute=1))
            return w.add(b, home=True)

        boost("020", "010", 20, zed)    # a followed one's post, boosted by a bot
        boost("021", "005", 21, zed)    # new to fedtail: shows in zed's list
        boost("022", "005", 22, yan)    # …and the second bot boosting the same
        boost("023", "006", 23, yan)    # new: shows in yan's list
        core.poll_once()
        shown = lambda name: [i for i, _ in core.lane_entries(name)]
        self.assertEqual(shown("list:L1"), ["021"])  # the very same boost as home's: no repeat
        self.assertEqual(shown("list:L2"), ["023"])
        self.assertEqual(core.unread_count("list:L2"), 1)
        boost("030", "023", 30, fakes.ME)  # a boost of mine always shows
        core.poll_once()
        self.assertIn("030", [st["id"] for _, st in core.store.items("mine", 50)])
        self.assertEqual(list(core._without_repeats("mine", core.store.items("mine", 50)))[-1][0],
                         "030")
        core.cfg["feed"]["repeat_across_lanes"] = True  # a repeat within one lane only
        self.assertEqual(shown("list:L1"), ["020", "021"])
        self.assertEqual(shown("list:L2"), ["022", "023"])

    def test_activity_seen_up_to_a_point(self):
        core, w = self.make()
        core.connect().result()
        mine = w.add(status("100", fakes.ME, minute=1))
        w.act("a1", "favourite", BOB, mine, minute=1)
        core.poll_once()  # the first fetch: history, seen
        w.act("a2", "favourite", NEWS, mine, minute=2)
        w.act("a3", "follow", NEWS, minute=3)
        core.poll_once()
        self.assertEqual(core.activity_unread(), 2)
        a2 = next(e["sort"] for e in core.activity_entries() if e["id"] == "a2")
        core.mark_activity_seen(a2)  # only a2 came on screen
        self.assertEqual(core.activity_unread(), 1)
        core.mark_activity_seen("")  # never backwards
        self.assertEqual(core.activity_unread(), 1)
        core.mark_activity_seen()  # "all read"
        self.assertEqual(core.activity_unread(), 0)

    def test_activity_favourites_boosts_follows(self):
        core, w = self.make()
        mine = w.add(status("100", ME, minute=1), home=True)
        w.act("a1", "favourite", BOB, mine, minute=1)  # history: seen already
        core.connect().result()
        core.poll_once()
        self.assertEqual(core.activity_unread(), 0)
        self.assertEqual(len(core.activity_entries()), 1)
        w.act("a2", "favourite", NEWS, mine, minute=2)
        w.act("a3", "reblog", BOB, mine, minute=3)
        w.act("a4", "follow", NEWS, minute=4)
        w.act("a5", "mention", BOB, mine, minute=5)  # not an activity kind
        core.poll_once()
        self.assertEqual(core.activity_unread(), 3)
        got = core.activity_entries()
        self.assertEqual([(x["type"], x["account"]["id"]) for x in got],
                         [("follow", "N"), ("reblog", "B"), ("favourite", "N"),
                          ("favourite", "B")])
        self.assertEqual(got[1]["status"]["id"], "100")
        notes = [e for e in self.events if e[0] == "notify"][-1][1]
        self.assertEqual(sorted(n["id"] for lane, n in notes if lane == "activity"),
                         ["a2", "a3", "a4"])
        core.mark_activity_seen()
        self.assertEqual(core.activity_unread(), 0)

    def test_lists_are_lanes_and_members_leave_general_lanes(self):
        core, w = self.make()
        w.lists["L1"] = {"title": "Новости", "exclusive": True, "members": {"N"}}
        core.connect().result()
        self.assertIn("list:L1", core.lane_by_name)
        self.assertEqual(core.lane_title("list:L1"), "Новости")
        # lists picked by an option pair (notify.lanes, ui.icon_count): all, by title, by id
        for wanted, never, want in ((["lists"], [], True), (["all"], [], True),
                                    (["list:новости"], [], True), (["list:L1"], [], True),
                                    (["list:Друзья"], [], False), (["replies"], [], False),
                                    (["all"], ["lists"], False),
                                    (["lists"], ["list:Новости"], False)):
            self.assertEqual(core.lane_chosen("list:L1", wanted, never), want, (wanted, never))
        self.assertTrue(core.lane_chosen("home", ["all"], ["list:Новости"]))
        self.assertFalse(core.lane_chosen("home", ["lists"]))
        w.add(status("010", BOB, minute=10), home=True)
        w.add(status("011", NEWS, minute=11), home=True)
        core.poll_once()
        self.assertEqual([st["id"] for _, st in core.lane_entries("list:L1")], ["011"])
        # in an exclusive list: gone from "bots", only its list shows it
        self.assertEqual(core.lane_entries("bots"), [])
        self.assertEqual([st["id"] for _, st in core.lane_entries("home")], ["010"])
        # somebody boosts a post of the list's member: that stays out of Home too
        boost = status("012", fakes.acct("Z", "zed@example.org"), minute=12)
        boost["reblog"] = w.statuses["011"]
        w.add(boost, home=True)
        core.poll_once()
        self.assertEqual([st["id"] for _, st in core.lane_entries("home")], ["010"])

        # a new list with bob in it, from a post's menu
        x = core.create_list("Друзья", add="B").result()
        self.assertIn(f"list:{x['id']}", core.lane_by_name)
        self.assertEqual(core.lists_of("B"), {x["id"]})
        # in any list (lists.hide_members = "all"): gone from Home too, read in the list
        self.assertEqual(core.lane_entries("home"), [])
        core.poll_once()  # the new list's timeline comes with the next poll
        self.assertEqual([st["id"] for _, st in core.lane_entries(f"list:{x['id']}")], ["010"])
        core.cfg["lists"]["hide_members"] = "exclusive"  # only exclusive lists hide
        core._lists_version += 1
        self.assertIn("010", [st["id"] for _, st in core.lane_entries("home")])
        core.cfg["lists"]["hide_members"] = "all"
        core.cfg["lists"]["hide_in"] = ["bots"]  # hidden only where asked
        core._lists_version += 1
        self.assertIn("010", [st["id"] for _, st in core.lane_entries("home")])
        core.cfg["lists"]["hide_in"] = ["home", "bots", "federated", "local"]
        core._lists_version += 1
        core.set_in_list("L1", "N", False).result()
        # out of the list: the posts its timeline brought stay its own (lists.hide_posts)
        self.assertEqual(core.lane_entries("bots"), [])
        core.cfg["lists"]["hide_posts"] = False
        core._lists_version += 1
        self.assertEqual([st["id"] for _, st in core.lane_entries("bots")], ["011"])
        core.cfg["lists"]["hide_posts"] = True
        core.delete_list(x["id"]).result()
        self.assertNotIn(f"list:{x['id']}", core.lane_by_name)
        self.assertEqual(core.lane_entries(f"list:{x['id']}"), [])

    def test_friendicas_circles_take_nobody_out_of_home(self):
        """Friendica puts everyone I follow into its circle "Friends", served as a list:
        with lists.hide_members = "all" Home stood empty (the lab of 26.12)."""
        core, w = self.make()
        w.lists["1"] = {"title": "Friends", "exclusive": False, "members": {"B"}}
        core.connect().result()
        w.add(status("010", BOB, minute=10), home=True)
        core.poll_once()
        self.assertEqual(core.lane_entries("home"), [])
        core.caps.software = "friendica"
        core._lists_version += 1
        self.assertEqual([x["id"] for _, x in core.lane_entries("home")], ["010"])
        self.assertEqual([x["id"] for _, x in core.lane_entries("list:1")], ["010"])

    def test_what_a_lists_timeline_brought_leaves_home(self):
        """NOTES/17: someone moved to another account; the list still names the old one,
        the server's list timeline brings the new one's posts — and Home did too."""
        core, w = self.make()
        # the old account in the list; the server's list timeline brings the new one's
        w.lists["L1"] = {"title": "tits", "exclusive": False, "members": {"N"},
                         "brings": {"020"}}
        moved = fakes.acct("M", "moved@example.org")
        core.connect().result()
        w.add(status("020", moved, minute=20), home=True)
        w.add(status("021", BOB, minute=21), home=True)
        core.poll_once()
        self.assertEqual([x["id"] for _, x in core.lane_entries("list:L1")], ["020"])
        self.assertEqual([x["id"] for _, x in core.lane_entries("home")], ["021"])
        core.cfg["lists"]["hide_posts"] = False  # only by who is in the list: as before
        core._lists_version += 1
        self.assertEqual([x["id"] for _, x in core.lane_entries("home")], ["020", "021"])

    def test_stream_wakes_gathered_refresh_doesnt_wait(self):
        """Stream events right after a poll make one poll after poll.stream_gap_seconds,
        not one each; Refresh (poll_now) goes at once."""
        core, _w = self.make()
        core.connect().result()
        core.cfg["poll"]["stream_gap_seconds"] = 1.0
        polls = []
        core.poll_once = lambda: polls.append(time.monotonic())
        core.start_polling()
        until = lambda cond, t=3.0: any(cond() or time.sleep(0.02) for _ in range(int(t / 0.02)))
        self.assertTrue(until(lambda: len(polls) == 1))
        for _ in range(3):
            core._poll_soon()
        time.sleep(0.4)
        self.assertEqual(len(polls), 1)  # still gathering
        self.assertTrue(until(lambda: len(polls) == 2))
        time.sleep(1.3)
        self.assertEqual(len(polls), 2)  # three events, one poll
        t = time.monotonic()
        core.poll_now()
        self.assertTrue(until(lambda: len(polls) == 3))
        self.assertLess(polls[2] - t, 0.5)

    def test_pictures_of_new_posts_asked_ahead(self):
        core, w = self.make()
        core.connect().result()
        asked, videos = [], []
        core.events.on("prefetch", lambda _n, p: asked.extend(p))
        core.events.on("prefetch_video", lambda _n, p: videos.extend(p))
        st = dict(status("090", BOB, minute=1), media_attachments=[
            {"type": "image", "preview_url": "https://x/s.png", "url": "https://x/o.png"},
            {"type": "video", "preview_url": "https://x/v.png", "url": "https://x/v.mp4"}])
        st["account"] = dict(BOB, avatar_static="https://x/bob.png")
        self.assertEqual(core.cfg["feed"]["prefetch"], "previews")  # the default
        w.add(st, home=True)
        core.poll_once()  # previews: the pictures small, the video's still, no video
        self.assertTrue({"https://x/s.png", "https://x/bob.png", "https://x/v.png"}
                        <= set(asked))
        self.assertNotIn("https://x/o.png", asked)
        self.assertEqual(videos, [])
        core.cfg["feed"]["prefetch"] = "all"
        asked.clear()
        videos.clear()
        w.add(dict(st, id="092"), home=True)
        core.poll_once()  # all: the originals too, the video apart
        self.assertTrue({"https://x/s.png", "https://x/o.png", "https://x/v.png"}
                        <= set(asked))
        self.assertEqual(videos, ["https://x/v.mp4"])
        core.cfg["feed"]["prefetch"] = "off"
        asked.clear()
        w.add(dict(st, id="091"), home=True)
        core.poll_once()
        self.assertEqual(asked, [])

    def test_lanes_of_several_tags(self):
        """"#a #b -#c" from the search: one lane of any of them, without c; saved, it's a
        lane in the sidebar's Tags group, browsed while open; the config's too."""
        from fedtail.core import lanes, taggroups
        self.assertIsNone(taggroups.parse("#один"))  # one tag: its ordinary lane
        self.assertIsNone(taggroups.parse("#a hello"))  # not only tags: a search
        spec = taggroups.parse("#Georgia #грузия -#politics +#photo")
        self.assertEqual(spec, {"any": ["georgia", "грузия"], "all": ["photo"],
                                "none": ["politics"]})
        tagged = lambda sid, *tags: dict(status(sid, BOB, minute=int(sid[-1])),
                                         tags=[{"name": t} for t in tags])
        pages = {"georgia": [tagged("201", "georgia", "photo"),
                             tagged("202", "georgia", "politics", "photo")],
                 "грузия": [tagged("201", "georgia", "photo"), tagged("203", "грузия")]}
        got = taggroups.fetch(lambda t, **kw: pages.get(t, []), spec)
        self.assertEqual([st["id"] for st in got], ["201"])  # once; +photo; -politics
        core, w = self.make()
        core.connect().result()
        name = core.save_tag_group({"any": ["georgia", "грузия"]}).result()
        self.assertIn(name, core.lane_by_name)
        self.assertTrue(core.lane_by_name[name].lazy)
        self.assertIn("tags", [g for g, _n in lanes.grouped(core.lanes)])
        self.assertEqual(core.lane_title(name), "#georgia #грузия")
        core.drop_tag_group(name).result()
        self.assertNotIn(name, core.lane_by_name)
        # one tag kept as a lane of its own (its tab's "＋ to lanes")
        one = core.save_tag_group({"any": ["tbilisi"]}).result()
        self.assertIn(one, core.lane_by_name)
        self.assertEqual(core.lane_title(one), "#tbilisi")
        core.drop_tag_group(one).result()
        # one more tag into a lane of tags (the tag's "＋ to lanes ▾")
        from fedtail.core.view import View
        from fedtail.frontends.common import taglanes
        two = core.save_tag_group({"any": ["georgia", "грузия"]}).result()
        view = View(core)
        keys = [k for k, _w, on in taglanes.choices(view, "tbilisi") if on]
        self.assertEqual(keys, [taglanes.OWN, two])
        moved = taglanes.apply(view, two, "#Tbilisi").result()
        self.assertEqual(core.lane_title(moved), "#georgia #tbilisi #грузия")
        self.assertNotIn(two, core.lane_by_name)
        self.assertEqual([on for k, _w, on in taglanes.choices(view, "tbilisi")
                          if k == moved], [False])  # in it already
        core.drop_tag_group(moved).result()
        core.cfg["lanes"]["tag_groups"] = [{"name": "Грузия", "any": ["georgia"],
                                            "none": ["politics"]}]
        core._apply_lists([], {})
        name = taggroups.lane_name({"any": ["georgia"], "none": ["politics"]})
        self.assertEqual(core.lane_title(name), "Грузия")

    def test_follow_options_and_redraft(self):
        """Their boosts off and only their Russian posts — kept by the server; my post
        deleted and given back as typed, for a new draft."""
        core, w = self.make()
        core.connect().result()
        core.follow("B").result()
        rel = core.follow_options("B", reblogs=False).result()
        self.assertFalse(rel["showing_reblogs"])
        rel = core.follow_options("B", languages=["ru"]).result()
        self.assertEqual((rel["showing_reblogs"], rel["languages"]), (False, ["ru"]))
        self.assertEqual(core.relation_known("B")["languages"], ["ru"])
        mine = w.add(dict(status("300", ME, minute=1, text="старый текст", vis="unlisted"),
                          spoiler_text="кат", language="ru"), home=True)
        core.poll_once()
        got = core.redraft(mine).result()
        self.assertEqual((got["text"], got["cw"], got["visibility"], got["language"]),
                         ("старый текст", "кат", "unlisted", "ru"))
        self.assertNotIn("300", w.statuses)
        self.assertIsNone(core.store.get_status("300"))

    def test_server_notices_kept_with_their_details(self):
        core, w = self.make()
        core.connect().result()
        core.poll_once()  # the first fetch is history
        n = w.act("s1", "severed_relationships", ME, minute=5)
        n["event"] = {"type": "domain_block", "target_name": "bad.example",
                      "followers_count": 3, "following_count": 2}
        core.poll_once()
        got = [x for x in core.store.activity_recent(10) if x["id"] == "s1"]
        self.assertEqual(got[0]["account"]["_notice"]["target_name"], "bad.example")

    def test_a_post_goes_out_with_the_pool_busy(self):
        """The window's four workers busy on a slow server (a thread, a profile timing
        out at 30 s each): the post waited behind them, the editor stood "sending", and
        the same post sent again went at once (a tester, 01.12). Posts and edits go out
        in a pool of their own."""
        import threading
        core, _w = self.make()
        core.connect().result()
        hold = threading.Event()
        busy = [core.submit(hold.wait, 10) for _ in range(8)]
        try:
            st = core.post("out at once", "unlisted").result(timeout=5)
            self.assertEqual(st["content"], "<p>out at once</p>")
            edited = core.edit(st, "edited at once").result(timeout=5)
            self.assertIn("edited at once", edited["content"])
        finally:
            hold.set()
            for f in busy:
                f.result(timeout=10)

    def test_chain_and_tag_stuffing(self):
        from fedtail.core.model import chain_parts, collapse_tag_stuffing
        self.assertEqual(chain_parts("раз\n---\nдва\n  ---  \nтри"), ["раз", "два", "три"])
        self.assertEqual(chain_parts("a --- b"), ["a --- b"])  # only a line of its own
        core, w = self.make()
        core.connect().result()
        st = core.post("первый\n---\nвторой\n---\nтретий", "unlisted").result()
        self.assertEqual(st["chain"], 3)
        posted = sorted((x for x in w.statuses.values() if x["account"]["id"] == ME["id"]),
                        key=lambda x: x["id"])[-3:]
        self.assertEqual([x.get("in_reply_to_id") for x in posted],
                         [None, posted[0]["id"], posted[1]["id"]])
        self.assertEqual({x["visibility"] for x in posted}, {"unlisted"})
        core.cfg["post"]["chain"] = False
        self.assertNotIn("chain", core.post("a\n---\nb", "private").result())
        tag = lambda t: f'<a href="/tags/{t}">#<span>{t}</span></a>'
        html = "<p>текст #внутри</p><p>" + " ".join(tag(t) for t in "abcde") + "</p>"
        out = collapse_tag_stuffing(html)
        self.assertIn("… <a href=\"fedtail:tagsrest/d%20e\">+2</a>", out)  # the rest, a link
        self.assertIn("<p>текст #внутри</p>", out)  # tags in the text: untouched
        self.assertNotIn("…", collapse_tag_stuffing("<p>" + tag("a") + " " + tag("b") + "</p>"))
        self.assertNotIn("…", collapse_tag_stuffing(html, full=True))  # in a thread: all

    def test_the_same_error_once(self):
        core, _w = self.make()
        shown = []
        core.events.on("error", lambda _n, p: shown.append(p))
        for _ in range(5):
            core.emit("error", "list:L1: HTTP 502: Bad Gateway")
        core.emit("error", "home: timed out")
        self.assertEqual(shown, ["list:L1: HTTP 502: Bad Gateway", "home: timed out"])
        core._errors_seen = {k: v - core.ERROR_QUIET_S for k, v in core._errors_seen.items()}
        core.emit("error", "home: timed out")  # a while later: said again
        self.assertEqual(len(shown), 3)

    def test_lists_in_my_order_and_who_is_in_them(self):
        core, w = self.make()
        core.connect().result()
        ids = [core.create_list(t).result()["id"] for t in ("Сиськи", "Новости", "Котики")]
        core.move_list(ids[2], -1)
        core.move_list(ids[2], -1)  # Котики on top
        core.move_list(ids[0], 1)   # Сиськи under Новости
        order = [x["id"] for x in core.lists]
        self.assertEqual(order, [ids[2], ids[1], ids[0]])
        self.assertEqual([n for n in (lane.name for lane in core.lanes) if n.startswith("list:")],
                         [f"list:{i}" for i in order])  # the sidebar follows
        core._refresh_lists()  # the server's order doesn't undo mine
        self.assertEqual([x["id"] for x in core.lists], order)
        new = core.create_list("Мемы").result()["id"]  # a new one: at the end
        self.assertEqual(core.lists[-1]["id"], new)
        # who is in a list, including someone still waiting to go in
        core.set_in_list(ids[1], "B", True).result()
        w.list_refuse.add("N")
        core.set_in_list(ids[1], "N", True).result()
        got, nxt = core.list_people(ids[1]).result()
        self.assertEqual(nxt, None)
        self.assertEqual(len(got["accounts"]), 2)

    def test_relation_kept_for_menus(self):
        """A menu opening at once can ask what was learnt lately: following or not."""
        core, w = self.make()
        core.connect().result()
        self.assertIsNone(core.relation_known("B"))
        self.assertFalse(core.relationship("B").result()["following"])
        self.assertFalse(core.relation_known("B")["following"])
        core.follow("B").result()
        self.assertTrue(core.relation_known("B")["following"])  # the follow updated it

    def test_new_list_with_someone_not_followed(self):
        """"New list" from a boost's menu with its author, whom I don't follow: the list
        is there all the same (it used to vanish until a restart, and a second try said
        it already exists), the author waits to go in; taking them out is no error."""
        core, w = self.make()
        core.connect().result()
        w.list_refuse.add("N")
        x = core.create_list("Ретрансляторы", add="N").result()
        self.assertIn(f"list:{x['id']}", core.lane_by_name)
        self.assertIn(x["id"], core.lists_of("N"))  # waiting, here
        self.assertEqual(core.set_in_list(x["id"], "N", False).result(), "done")
        self.assertNotIn(x["id"], core.lists_of("N"))
        self.assertEqual(core.store.kv_get("list_pending"), [])

    def test_list_pending_let_go_when_the_follow_is_refused(self):
        # the logs: a 404 "not currently followed" every ten minutes all night
        core, w = self.make()
        core.connect().result()
        x = core.create_list("Ждут").result()
        w.list_refuse.add("N")
        self.assertEqual(core.set_in_list(x["id"], "N", True).result(), "pending")
        tried = []
        real_add = core.api.list_add
        core.api.list_add = lambda *a: (tried.append(a), real_add(*a))[1]
        core._refresh_lists()  # still a request: waits, the server isn't asked
        self.assertEqual(tried, [])
        self.assertEqual([p[1] for p in core._list_pending()], ["N"])
        w.list_refuse.discard("N")  # refused: not followed, not requested
        core._refresh_lists()
        self.assertEqual(tried, [])
        self.assertEqual(core.store.kv_get("list_pending"), [])

    def test_a_lane_says_what_the_language_filter_hid(self):
        """lanes.languages took posts out of a lane: its line says how many (a lane of
        one post of forty, the rest gone without a word, 29.10)."""
        from fedtail import i18n
        from fedtail.core.view import View
        from fedtail.frontends.common.lane import LaneModel
        core, w = self.make(lanes={"languages": ["ru"], "languages_in": ["home"]})
        core.connect().result()
        for i, lang in enumerate(("en", "de", "ru")):  # (a page is 3 here)
            words = "слова " if lang == "ru" else "words "
            st = status(f"07{i}", BOB, minute=i, vis="public", text=words * 20)
            st["language"] = lang
            w.add(st, home=True)
        core.poll_once()
        self.assertEqual([st["id"] for _i, st in core.lane_entries("home")], ["072"])
        self.assertEqual(core.language_hidden("home"), 2)
        built = LaneModel(View(core), "home").build(False)
        self.assertIn(i18n._("lang_hidden_info", n=2, langs="ru"), built.info)

    def test_list_pending_let_go_when_already_in(self):
        # the logs (29.10): "is already in list" — a 422 for the same two every round
        core, w = self.make()
        core.connect().result()
        x = core.create_list("Уже там").result()
        core.follow("B").result()
        core.store.kv_set("list_pending", [[x["id"], "B", time.time()]])

        def refused(*_a):
            raise ApiError(422, "account B is already in list")
        core.api.list_add = refused
        core._refresh_lists()
        self.assertEqual(core.store.kv_get("list_pending"), [])

    def test_a_slow_conversations_answer_doesnt_fail_the_poll(self):
        import requests
        core, w = self.make()
        core.connect().result()
        w.add(status("010", BOB, minute=10), home=True)

        def slow(*_a, **_k):
            raise requests.ReadTimeout("read timed out")
        core.api.conversations = slow
        core.poll_once()
        self.assertEqual([st["id"] for _, st in core.lane_entries("home")], ["010"])
        self.assertFalse([e for e in self.events if e[0] == "error"])

    def test_missing_endpoints_asked_once(self):
        core, w = self.make()
        core.connect().result()
        asked = []

        def none(*_a):
            asked.append(1)
            raise ApiError(404, "Not Found")
        core.caps.software = "mastodon"  # (GoToSocial is known not to have it: not asked)
        core.api.domain_blocks = none
        core._refresh_silence()
        core._refresh_silence()
        self.assertEqual(len(asked), 1)
        self.assertFalse(core.supports("domain_blocks"))

    def test_list_pending_given_up_after_a_month(self):
        core, w = self.make()
        core.connect().result()
        x = core.create_list("Старые").result()
        old = time.time() - (core.LIST_PENDING_DAYS + 1) * 86400
        core.store.kv_set("list_pending", [[x["id"], "N", old], [x["id"], "B", time.time()]])
        self.assertEqual([p[1] for p in core._list_pending()], ["B"])
        w.following.add("B")  # B accepted the follow
        core._refresh_lists()  # the server takes B now; N was given up, never tried
        self.assertEqual(w.lists[x["id"]]["members"], {"B"})
        self.assertEqual(core.store.kv_get("list_pending"), [])

    def test_my_posts_are_read_however_they_come(self):
        """Posts I wrote in another client (Tusky at night) are never unread here: not
        through a lane, not stored some other way, not those stored before the rule."""
        core, w = self.make()
        core.store.put_statuses([status("060", ME, minute=1)])  # stored before connecting
        self.assertEqual(core.store.read_set(["060"]), set())
        core.connect().result()
        self.assertEqual(core.store.read_set(["060"]), {"060"})  # fixed on connect
        w.add(status("061", ME, minute=2), home=True)
        w.add(status("062", BOB, minute=3), home=True)
        core.poll_once()
        unread = core.unread_ids(core.lane_entries("home"))
        self.assertNotIn("061", unread)
        self.assertIn("062", unread)
        core.store.put_statuses([status("063", ME, minute=4)])  # a thread, a context…
        self.assertEqual(core.store.read_set(["063"]), {"063"})

    def test_follow_date_in_private_note(self):
        """The follow date goes at the end of my note on them, my own text stays; editing
        the note keeps the line; unfollowing takes it out."""
        from fedtail.core.model import note_followed, note_text
        core, w = self.make()
        core.connect().result()
        w.notes["B"] = "знакомый с форума"
        rel = core.follow("B").result()
        day = note_followed(w.notes["B"])
        self.assertTrue(day)
        self.assertEqual(note_text(w.notes["B"]), "знакомый с форума")
        self.assertEqual(core.followed_since("B", rel), day)
        core.set_note("B", "знакомый с форума, байкер", w.notes["B"]).result()
        self.assertEqual(note_followed(w.notes["B"]), day)
        self.assertEqual(note_text(w.notes["B"]), "знакомый с форума, байкер")
        core.follow("B", False).result()
        self.assertEqual(w.notes["B"], "знакомый с форума, байкер")
        core.cfg["feed"]["follow_date_note"] = False
        core.follow("N").result()
        self.assertNotIn("N", w.notes)

    def test_unfollowed_leave_home(self):
        """27.10: unfollowed — out of their list, and their posts showed up in Home
        (the list had kept them out of it). Their posts and boosts leave Home, as they
        leave the server's; someone else's stay."""
        from .fakes import BOB, acct, status
        carol = acct("C", "carol@other.example")
        core, w = self.make()
        core.connect().result()
        w.add(status("801", BOB, text="bob's own"), home=True)
        w.add(status("802", carol, text="carol's"), home=True)
        core.poll_once()
        self.assertIn("801", [st["id"] for _i, st in core.lane_entries("home")])
        updated = []
        core.events.on("lanes_updated", lambda _n, p: updated.append(p))
        core.follow(BOB["id"], False).result()
        ids = [st["id"] for _i, st in core.lane_entries("home")]
        self.assertNotIn("801", ids)
        self.assertIn("802", ids)
        self.assertTrue(any("home" in p for p in updated))
        core.follow("C", True).result()  # following: nothing taken out
        self.assertIn("802", [st["id"] for _i, st in core.lane_entries("home")])

    def test_unfollowed_elsewhere_leave_home_later(self):
        """Unfollowed on the server's page: asked every few hours; who was followed last
        time and isn't now leaves Home; a followed tag's author never followed stays;
        feed.forget_unfollowed = false keeps everyone."""
        from .fakes import BOB, acct, status
        carol, tagged = acct("C", "carol@other.example"), acct("T", "tagged@x.example")
        core, w = self.make()
        core.connect().result()
        w.following |= {"B", "C"}
        for i, who in (("811", BOB), ("812", carol), ("813", tagged)):
            w.add(status(i, who, text="hi"), home=True)
        core.poll_once()
        self.assertEqual(core._forget_unfollowed_elsewhere(), 0)  # the first look: noted
        w.following.discard("B")  # elsewhere
        self.assertEqual(core._forget_unfollowed_elsewhere(), 1)
        ids = [st["id"] for _i, st in core.lane_entries("home")]
        self.assertNotIn("811", ids)
        self.assertIn("812", ids)
        self.assertIn("813", ids)  # never followed: a tag brought it, it stays
        # in the poll: not in the first rounds, then once every few hours
        w.following.discard("C")
        core._poll_count = 5
        core.store.kv_set("home_followed_at", 0)
        core.poll_once()
        self.assertNotIn("812", [st["id"] for _i, st in core.lane_entries("home")])
        core.cfg["feed"]["forget_unfollowed"] = False
        core.follow("T", False).result()
        self.assertIn("813", [st["id"] for _i, st in core.lane_entries("home")])

    def test_follow_date_without_notes_on_the_server(self):
        from fedtail.protocols.mastodon.api import ApiError
        core, w = self.make()
        core.connect().result()

        def refuse(acc_id, text):
            raise ApiError(404, "no notes here")
        core.api.set_note = refuse
        rel = core.follow("B").result()
        self.assertTrue(rel["following"])  # the follow itself went through
        self.assertTrue(core.followed_since("B", rel))  # remembered here instead
        self.assertNotIn("B", w.notes)

    def test_list_add_before_follow_confirmed(self):
        """The server refuses someone just followed: they go into the list here at once
        and into the server's list on a later lists refresh."""
        core, w = self.make()
        core.connect().result()
        x = core.create_list("Новые").result()
        w.list_refuse.add("N")
        self.assertEqual(core.set_in_list(x["id"], "N", True).result(), "pending")
        self.assertIn(x["id"], core.lists_of("N"))
        self.assertNotIn("N", w.lists[x["id"]]["members"])
        core._refresh_lists()  # still refused: still waiting, still in here
        self.assertIn(x["id"], core.lists_of("N"))
        real_add = core.api.list_add

        def slow(*_a):  # the server too slow to answer: no error, try again later
            raise TimeoutError("read timed out")
        core.api.list_add = slow
        core._refresh_lists()
        self.assertIn(x["id"], core.lists_of("N"))
        core.api.list_add = real_add
        w.list_refuse.clear()  # the request accepted: followed now
        w.following.add("N")
        core._refresh_lists()
        self.assertIn("N", w.lists[x["id"]]["members"])
        self.assertEqual(core.store.kv_get("list_pending"), [])
        # taken out before the server took them: forgotten, not added later
        w.list_refuse.add("B")
        core.set_in_list(x["id"], "B", True).result()
        core.set_in_list(x["id"], "B", False).result()
        w.list_refuse.clear()
        core._refresh_lists()
        self.assertNotIn("B", w.lists[x["id"]]["members"])

    def test_tag_suggestions(self):
        core, w = self.make()
        core.connect().result()
        a = status("010", BOB, minute=10)
        a["tags"] = [{"name": "georgia"}, {"name": "GeorgiaNews"}]
        b = status("011", NEWS, minute=11)
        b["tags"] = [{"name": "georgia"}, {"name": "go"}]
        w.add(a, home=True)
        w.add(b, home=True)
        core.poll_once()
        self.assertIsNone(core.store.tag_counts(compute=False))  # not built before asked
        # the first suggestion asked warms everything itself: no interface has to know
        # (GTK's and the terminal's editors never called prepare_*, 20.11)
        core.tag_suggestions("ge")
        self.assertTrue(core._completion_warm)
        core.store.tag_counts()  # waits for the background pass, if still running
        self.assertEqual(core.tag_suggestions("ge"), ["georgia", "GeorgiaNews"])
        self.assertEqual(core.tag_suggestions("G"), ["georgia", "GeorgiaNews", "go"])
        c = status("012", NEWS, minute=12)
        c["tags"] = [{"name": "gogo"}]
        core.store.put_statuses([c])  # kept up to date as posts come
        self.assertIn("gogo", core.tag_suggestions("go"))
        self.assertEqual(core.tag_suggestions(""), [])

    def test_posts_from_origin_outbox(self):
        """A profile my server knows little about: newest public posts from the
        author's outbox, fetched into my server by address."""
        core, w = self.make()
        core.connect().result()
        far = fakes.acct("F", "fay@far.example")
        far["uri"] = "https://far.example/users/fay"
        pub = "https://www.w3.org/ns/activitystreams#Public"
        docs = {
            "https://far.example/users/fay": {"outbox": "https://far.example/users/fay/outbox"},
            "https://far.example/users/fay/outbox": {
                "first": "https://far.example/users/fay/outbox?page=1"},
            "https://far.example/users/fay/outbox?page=1": {"orderedItems": [
                {"type": "Create", "to": [pub], "object": {"id": "https://far.example/n/3"}},
                {"type": "Create", "to": ["https://far.example/users/fay/followers"],
                 "object": {"id": "https://far.example/n/2", "to": []}},  # not public
                {"type": "Announce", "to": [pub], "object": "https://else.example/n/9"},
                {"type": "Create", "cc": [pub], "object": "https://far.example/n/1"}]},
        }
        core._origin_json = docs.get
        for n in (1, 3):
            st = status(f"7{n}", far, minute=n, vis="public")
            st["uri"] = f"https://far.example/n/{n}"
            w.remote[st["uri"]] = st
        got = core.posts_from_origin(far).result()
        self.assertEqual(sorted(st["id"] for st in got), ["71", "73"])
        self.assertIsNotNone(core.store.get_status("73"))
        core.cfg["feed"]["remote_profiles"] = False
        self.assertEqual(core.posts_from_origin(far).result(), [])

    def test_newest_posts_through_the_api_without_outbox(self):
        """A server that hides its outbox (GoToSocial, authorized fetch): the profile's
        newest posts come through its public API instead; private ones stay out."""
        core, w = self.make()
        core.connect().result()
        far = dict(fakes.acct("F", "fay@far.example"), username="fay",
                   url="https://far.example/@fay", uri="https://far.example/users/fay")
        core._origin_json = lambda url: None  # no actor, no outbox
        for n in (1, 2):
            st = dict(status(f"9{n}", far, minute=n, vis="public"),
                      uri=f"https://far.example/n/{n}")
            w.remote[st["uri"]] = st
        api = {"https://far.example/api/v1/accounts/lookup?acct=fay": {"id": "7"},
               "https://far.example/api/v1/accounts/7/statuses?limit=40&exclude_reblogs=true":
                   [{"id": "2", "uri": "https://far.example/n/2", "visibility": "public"},
                    {"id": "1", "uri": "https://far.example/n/1", "visibility": "direct"}]}
        core._origin_get = api.get
        got = core.posts_from_origin(far).result()
        self.assertEqual([st["id"] for st in got], ["92"])
        core._origin_get = lambda url: None  # won't answer strangers either: nothing
        self.assertEqual(core.posts_from_origin(far).result(), [])

    def test_older_posts_from_origin_page_by_page(self):
        """My server ran out of someone's posts: further back from their outbox, a page
        at a time, leaving out what's already here."""
        core, w = self.make()
        core.connect().result()
        core.cfg["feed"]["remote_posts"] = 2
        far = fakes.acct("F", "fay@far.example")
        far["uri"] = "https://far.example/users/fay"
        pub = "https://www.w3.org/ns/activitystreams#Public"
        base = "https://far.example/users/fay/outbox"

        def page(n, nums, nxt):
            d = {"type": "OrderedCollectionPage", "orderedItems": [
                {"type": "Create", "to": [pub], "object": f"https://far.example/n/{k}"}
                for k in nums]}
            if nxt:
                d["next"] = f"{base}?page={nxt}"
            return d
        docs = {"https://far.example/users/fay": {"outbox": base},
                base: {"type": "OrderedCollection", "first": f"{base}?page=1"},
                f"{base}?page=1": page(1, (6, 5), 2),
                f"{base}?page=2": page(2, (4, 3), 3),
                f"{base}?page=3": page(3, (2, 1), None)}
        core._origin_json = docs.get
        for n in range(1, 7):
            st = status(f"8{n}", far, minute=n, vis="public")
            st["uri"] = f"https://far.example/n/{n}"
            w.remote[st["uri"]] = st
        have = ["https://far.example/n/6", "https://far.example/n/5"]  # mine has these
        got, cur = core.older_from_origin(far, None, have).result()
        self.assertEqual([st["id"] for st in got], ["84", "83"])
        self.assertEqual(cur, f"{base}?page=3")
        got, cur = core.older_from_origin(far, cur, have).result()
        self.assertEqual(([st["id"] for st in got], cur), (["82", "81"], None))
        # no outbox for strangers (GoToSocial): their public API instead
        core._origin_json = lambda url: None
        far["url"] = "https://far.example/@fay"
        far["username"] = "fay"
        api = {"https://far.example/api/v1/accounts/lookup?acct=fay": {"id": "99"},
               "https://far.example/api/v1/accounts/99/statuses?limit=40&exclude_reblogs=true":
                   [{"id": "6", "uri": "https://far.example/n/6", "visibility": "public"},
                    {"id": "4", "uri": "https://far.example/n/4", "visibility": "public"},
                    {"id": "3", "uri": "https://far.example/n/3", "visibility": "private"}],
               "https://far.example/api/v1/accounts/99/statuses?limit=40&exclude_reblogs=true"
               "&max_id=3": []}
        core._origin_get = api.get
        got, cur = core.older_from_origin(far, None, have).result()
        self.assertEqual(([st["id"] for st in got], cur), (["84"], None))  # read to the end
        mine = dict(far, acct="fay")  # someone from my own server: nothing elsewhere
        self.assertEqual(core.older_from_origin(mine).result(), ([], None))

    def test_interaction_policy_for_gotosocial(self):
        from fedtail.core.model import interaction_policy
        self.assertIsNone(interaction_policy({}))
        self.assertEqual(interaction_policy({"who_can_reply": "followers", "who_can_like": ""}),
                         {"can_reply": {"always": ["author", "followers", "mentioned"],
                                        "with_approval": []}})
        core, w = self.make(post={"who_can_reply": "mentioned"})
        core.connect().result()  # the fake server says it's GoToSocial
        core.post("тест", "public").result()
        self.assertEqual(w.extras[-1]["interaction_policy"]["can_reply"]["always"],
                         ["author", "mentioned"])

    def test_block_domain_and_note(self):
        core, w = self.make()
        core.connect().result()
        w.add(status("040", BOB, minute=1), home=True)
        w.add(status("041", NEWS, minute=2), home=True)
        core.poll_once()
        ids = lambda: [st["id"] for _, st in core.lane_entries("home")] + \
            [st["id"] for _, st in core.lane_entries("bots")]
        self.assertIn("040", ids())
        core.block_domain("Social.Example", True).result()
        self.assertNotIn("040", ids())
        self.assertIn("041", ids())  # from my own server
        self.assertEqual(core.silenced_people().result()["domains"], ["social.example"])
        core.block_domain("social.example", False).result()
        self.assertIn("040", ids())
        core.set_note("B", "знакомый по Point").result()
        self.assertEqual(w.notes["B"], "знакомый по Point")

    def test_my_likes_lane_and_bell(self):
        core, w = self.make(lanes={"enabled": ["home", "my_likes"]})
        core.connect().result()
        liked = w.add(status("050", BOB, minute=1), home=True)
        liked["favourited"] = True
        core.set_active_lane("my_likes")
        core.poll_once()
        self.assertEqual([st["id"] for _, st in core.lane_entries("my_likes")], ["050"])
        core.notify_posts("B", True).result()
        self.assertTrue(w.bells["B"])

    def test_pin_my_post(self):
        core, w = self.make()
        core.connect().result()
        mine = w.add(status("030", fakes.ME, minute=1, vis="public"))
        core.pin(mine, True).result()
        self.assertEqual([s["id"] for s in core.pinned("ME").result()], ["030"])
        core.pin(mine, False).result()
        self.assertEqual(core.pinned("ME").result(), [])

    def test_direct_lane(self):
        core, w = self.make()
        core.connect().result()
        dm = status("020", BOB, "010", "ME", minute=20, vis="direct", text="лично")
        w.add(status("010", fakes.ME, minute=10), home=True)
        w.add(dm, mention=True)
        w.add(status("021", BOB, "010", "ME", minute=21), mention=True)
        core.poll_once()
        ids = lambda lane: [st["id"] for _, st in core.lane_entries(lane)]
        self.assertEqual(ids("direct"), ["020"])
        self.assertEqual(ids("replies"), ["021"])  # the private one lives apart…
        core.cfg["lanes"]["enabled"] = [x for x in fakes.CLASSIC_LANES if x != "direct"]
        core._apply_lists(core.lists, core.list_members)
        self.assertEqual(ids("replies"), ["020", "021"])  # …while Direct is shown

    def test_direct_is_a_dialogue(self):
        """"Direct": their messages and mine, by the posts' own time; mine read at once
        (the count is theirs only), and never in Replies or Mentions."""
        core, w = self.make(feed={"page_size": 10})
        core.connect().result()
        w.add(status("030", BOB, minute=30, vis="direct", text="привет"), mention=True)
        # mine from another client, met by the poll (my posts) — sent before Bob's answer
        w.add(status("025", fakes.ME, minute=25, vis="direct", text="ты тут?"), home=True)
        w.add(status("026", fakes.ME, minute=26, vis="public", text="не личное"), home=True)
        core.poll_once()
        ids = lambda lane: [st["id"] for _, st in core.lane_entries(lane)]  # noqa: E731
        self.assertEqual(ids("direct"), ["025", "030"])
        self.assertEqual(core.unread_count("direct"), 1)  # Bob's only
        # sent from here: in the dialogue at once, after Bob's (its own time), read
        sent = core.post("@bob и ещё", "direct").settled.result()
        self.assertEqual(ids("direct"), ["025", "030", sent["id"]])
        self.assertEqual(core.unread_count("direct"), 1)  # mine adds nothing
        answer = core.post("да, тут", "direct", reply_to="030").settled.result()
        self.assertEqual(ids("direct")[-1], answer["id"])
        self.assertEqual(core.unread_count("direct"), 0)  # answered: Bob's is read too
        core.poll_once()  # met again by the poll: no double
        self.assertEqual(ids("direct"), ["025", "030", sent["id"], answer["id"]])
        for direct in (True, False):  # mine never go to Replies or Mentions
            core.cfg["lanes"]["enabled"] = [x for x in fakes.CLASSIC_LANES
                                            if direct or x != "direct"]
            core._apply_lists(core.lists, core.list_members)
            self.assertNotIn(sent["id"], ids("replies") + ids("mentions"))
            self.assertNotIn("025", ids("replies") + ids("mentions"))
        self.assertIn("030", ids("mentions"))  # Bob's, without Direct: as before

    def test_my_direct_from_a_thread_joins_too(self):
        core, w = self.make()
        core.connect().result()
        core.store.put_statuses([status("040", fakes.ME, minute=40, vis="direct",
                                        text="из треда")])
        self.assertEqual(core._carry_my_direct(), 1)
        self.assertEqual(core._carry_my_direct(), 0)  # once
        self.assertEqual([st["id"] for _, st in core.lane_entries("direct")], ["040"])
        # the server's list is paged from its own ids, never from one fedtail put in
        self.assertIsNone(core.store.newest_item("mentions"))
        self.assertIsNone(core.store.oldest_item("mentions"))
        w.add(status("043", BOB, minute=43, vis="direct"), mention=True)
        core.poll_once()
        self.assertEqual(core.store.newest_item("mentions"), "n043")
        self.assertEqual([st["id"] for _, st in core.lane_entries("direct")], ["040", "043"])
        core.mark_read(["043"])
        core._sync_markers()  # the server's marker: its own notification id, never "mine:…"
        self.assertEqual(w.markers.get("notifications"), "n043")
        self.assertEqual(core._carry_my_direct([status("041", BOB, vis="direct")]), 0)
        self.assertEqual(core._carry_my_direct([status("042", fakes.ME, vis="public")]), 0)

    def test_people_from_origin(self):
        core, w = self.make()
        core.connect().result()
        far = fakes.acct("F", "fay@far.example")
        far["uri"] = "https://far.example/users/fay"
        w.add(status("080", BOB, minute=1))  # Bob is known to my server
        bob_uri = "https://social.example/users/bob"
        w.statuses["080"]["account"]["url"] = bob_uri
        core._origin_json = {
            "https://far.example/users/fay": {"followers": "https://far.example/f"},
            "https://far.example/f": {"totalItems": 120, "first": {"orderedItems": [bob_uri]}},
        }.get
        res, nxt = core.people_from_origin(far, "followers").result()
        self.assertIsNone(nxt)
        self.assertEqual(res["total"], 120)
        self.assertEqual([a["id"] for a in res["accounts"]], ["B"])
        res, _ = core.people_from_origin(far, "followers", have_ids={"B"}).result()
        self.assertEqual(res["accounts"], [])  # shown already

    def test_async_refresh_grows_thread(self):
        """Mastodon 4.5+ says it's fetching the rest of a thread: when it's done, the
        open thread is told to grow."""
        core, w = self.make()
        core.connect().result()
        root = w.add(status("010", BOB, minute=10, vis="public"), home=True)
        hints = [("r1", 1)]
        core.api.last_async_refresh = lambda: hints.pop() if hints else None
        core.api.async_refresh = lambda rid: "finished"
        core.thread(root["id"]).result()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not any(
                e == ("thread_grew", "010") for e in self.events):
            time.sleep(0.05)
        self.assertIn(("thread_grew", "010"), self.events)
        core.cfg["feed"]["complete_threads"] = False  # that switch covers this too
        self.events.clear()
        hints.append(("r2", 1))
        core.thread(root["id"]).result()
        time.sleep(1.5)
        self.assertNotIn(("thread_grew", "010"), self.events)

    def test_markers_shared_read_position(self):
        core, w = self.make(feed={"page_size": 40})
        core.connect().result()
        for i in range(10, 15):
            w.add(status(f"0{i}", BOB, minute=i), home=True)
        core.poll_once()
        core.poll_once()
        self.assertEqual(core.unread_count("home"), 5)
        # read on the phone up to 012: those are read here too
        w.markers["home"] = "012"
        core.poll_once()
        self.assertEqual(sorted(core.store.read_set(["010", "011", "012", "013", "014"])),
                         ["010", "011", "012"])
        # read here up to 013 (014 still not): the server hears 013
        core.mark_read(["013"])
        core.poll_once()
        self.assertEqual(w.markers["home"], "013")
        core.cfg["read"]["sync_markers"] = False
        w.markers["home"] = "014"
        core.poll_once()
        self.assertNotIn("014", core.store.read_set(["014"]))

    def test_another_clients_glance_at_notifications_reads_nothing(self):
        """The notifications' place moved by another client (Tusky: its notification
        opened) read the answers here and on every device, and nothing said they had
        come (31.10) — unless sync.mentions_by_marker. fedtail's own place still goes."""
        core, w = self.make()
        core.connect().result()
        core.poll_once()
        w.add(status("020", BOB, "100", "ME", minute=20, text="an answer"), mention=True)
        core.poll_once()
        self.assertEqual(core.store.read_set(["020"]), set())
        w.markers["notifications"] = "n020"   # glanced at in Tusky
        core.poll_once()
        self.assertEqual(core.store.read_set(["020"]), set())  # still to be read here
        core.cfg["read"]["mentions_by_marker"] = True
        core.poll_once()
        self.assertEqual(core.store.read_set(["020"]), {"020"})

    def test_a_post_that_came_late_is_fetched(self):
        """A server numbers a post by when it was written: one delivered late stands
        among what was fetched already, and "newer than the newest" never brings it — a
        device asking often lost it, one asking seldom had it (31.10: the phone counted
        3–5 more than the desktop). Every feed.late_minutes the lane is looked back —
        for holes only, never older than what is stored (that's history)."""
        core, w = self.make(feed={"page_size": 40})
        core.connect().result()
        for i in (100, 110, 120, 130, 140, 150):
            w.add(status(str(i), BOB, minute=i // 10), home=True)
        core.poll_once()   # the first run
        core.poll_once()   # looked back once: nothing late yet
        w.add(status("125", BOB, minute=12, text="late"), home=True)
        core.poll_once()
        self.assertIsNone(core.store.get_status("125"))  # not due again yet: still missed
        core._late_checked["home"] -= 3600                # feed.late_minutes later
        core.poll_once()
        self.assertIsNotNone(core.store.get_status("125"))
        self.assertIn("125", core.unread_ids(core.lane_entries("home")))  # news, unread
        w.add(status("090", BOB, minute=9, text="history"), home=True)  # before them all
        core._late_checked["home"] -= 3600
        core.poll_once()
        self.assertIsNone(core.store.get_status("090"))  # not a late post: "Older" brings it
        core.cfg["feed"]["late_minutes"] = 0  # never
        w.add(status("126", BOB, minute=12, text="later"), home=True)
        core._late_checked["home"] -= 3600
        core.poll_once()
        self.assertIsNone(core.store.get_status("126"))

    def test_who_answers_whom_is_asked_without_parsing_posts(self):
        """me = "in_my_thread" and kind = "self_thread" climb a reply's stored parents by
        the store's columns: each step parsed a whole post for two ids, half of a lane's
        making. A parent not stored, a loop, a chain too long — as before."""
        core, w = self.make()
        core.connect().result()
        put = core.store.put_statuses
        put([status("1", BOB), status("2", BOB, "1", "B"), status("3", BOB, "2", "B"),
             status("4", NEWS, "3", "B"), status("5", NEWS, "4", "N"),
             status("6", ME, "5", "N"), status("7", BOB, "6", ME["id"]),
             status("20", BOB, "19", "B"),                               # the top isn't here
             status("30", BOB, "31", "B"), status("31", BOB, "30", "B")])  # a loop
        put([status(str(100 + i), BOB, str(99 + i) if i else None, "B" if i else None)
             for i in range(core.SUB_CHAIN + 1)])
        self.assertEqual([r[0] for r in core.store.climb("3", 40)], ["3", "2", "1"])
        self.assertEqual([r[0] for r in core.store.climb("3", 2)], ["3", "2"])
        self.assertEqual(core.store.climb("none", 40), [])
        with mock.patch.object(core.store, "_parse", side_effect=AssertionError("parsed")):
            self.assertEqual(core._my_roots(), {"1"})
            self.assertTrue(all(core.in_my_thread(i) for i in "1234567"))
            self.assertFalse(any(core.in_my_thread(i) for i in ("20", "30", "100", "none")))
            self.assertTrue(all(core.self_thread(i) for i in ("1", "2", "3", "139")))
            # 140: its top is past SUB_CHAIN
            self.assertFalse(any(core.self_thread(i) for i in ("4", "7", "20", "30", "140",
                                                              "none")))

    def test_a_post_written_a_moment_before_mine_comes_at_once(self):
        """Another's post written just before mine and delivered just after has a number
        behind mine: "newer than the newest" never brought it, only the look for late
        posts ten minutes on (the lab, 26.12: GoToSocial and Mastodon alike). The stream
        names it — the next round looks for it."""
        from fedtail.core.poll import _iso_ago
        core, w = self.make(feed={"page_size": 40})
        core.connect().result()

        def post(n, ago):
            at = _iso_ago(ago)
            return w.add(dict(status(str(n), BOB, text=f"post {n}"), created_at=at),
                         home=True), at
        post(100, 50)
        _st, newest = post(130, 5)
        core.poll_once()
        core.poll_once()
        _st, at = post(120, 6)
        core.poll_once()
        self.assertIsNone(core.store.get_status("120"))  # no one said: missed as before
        core._told_of("120", at)
        asked = len(w.calls)
        core.poll_once()
        self.assertEqual([i for i, _s in core.lane_entries("home")], ["100", "120", "130"])
        self.assertEqual([c for c in w.calls[asked:] if c[0] == "home"],
                         [("home", None, "130"), ("home", None, None)])  # one page more
        # one the round brought, one dated days back, feed.late_minutes = 0: no page for them
        _st, at = post(110, 20)
        for told, minutes in (({"130": newest}, 10), ({"110": _iso_ago(9e5)}, 10),
                              ({"110": at}, 0)):
            core.cfg["feed"]["late_minutes"] = minutes
            core._told_posts.update(told)
            asked = len(w.calls)
            core.poll_once()
            self.assertEqual(len([c for c in w.calls[asked:] if c[0] == "home"]), 1, told)
            self.assertEqual(core._told_posts, {})
        for i in range(core.TOLD_KEPT + 50):  # a flood is kept within bounds
            core._told_of(str(1000 + i), at)
        self.assertEqual(len(core._told_posts), core.TOLD_KEPT)

    def test_a_deleted_post_isnt_put_back_by_a_round_under_way(self):
        """A round had fetched Home before I deleted the post and stored it after: the
        post stood in the lanes again, for good (the lab, 26.12)."""
        core, w = self.make()
        core.connect().result()
        st = w.add(status("100", ME, minute=10), home=True)
        w.add(status("101", BOB, minute=11), home=True)
        core.poll_once()
        boost = dict(status("102", BOB, minute=12), reblog=st)
        core.delete(st).result()
        core.store.put_items("home", [(x["id"], x, x["created_at"]) for x in (st, boost)])
        core.store.put_statuses([st])  # a thread asked for before that
        self.assertIsNone(core.store.get_status("100"))
        self.assertEqual([i for i, _s in core.lane_entries("home")], ["101"])

    def test_logged_out_in_the_middle_of_a_round_says_no_error(self):
        """The round's next step found no client: "'NoneType' object has no attribute…"
        was shown to who had just logged out (the lab, 26.12)."""
        core, w = self.make()
        core.connect().result()

        def out(**kw):
            core.logout(revoke=False)
            raise ApiError(401, "revoked")
        core.sources["home"].fetch = out
        core.poll_once()
        self.assertEqual([e for e in self.events if e[0] in ("error", "auth_failed")], [])

    def test_a_list_deleted_while_a_round_asks_for_it_is_no_error(self):
        core, w = self.make()
        w.lists = {"L1": {"title": "News", "exclusive": False, "members": set()},
                   "L2": {"title": "Old", "exclusive": False, "members": set()}}
        core.connect().result()
        core.poll_once()

        core.delete_list("L1").result()
        core._round_error("list:L1", ApiError(404, "list not found"))
        self.assertEqual([e for e in self.events if e[0] == "error"], [])
        core._round_error("list:L2", ApiError(404, "list not found"))  # not my doing: said
        self.assertEqual(len([e for e in self.events if e[0] == "error"]), 1)

    def test_a_list_left_and_joined_anew_says_its_errors_again(self):
        core, w = self.make()
        core.connect().result()
        x = core.create_list("place").result()
        core.delete_list(x["id"]).result()
        with mock.patch.object(core.api, "create_list", lambda *a, **kw: dict(x)):
            core.create_list("place").result()  # a Nostr place: the same id
        core._round_error(f"list:{x['id']}", ApiError(500, "down"))
        self.assertEqual(len([e for e in self.events if e[0] == "error"]), 1)

    def test_a_pasted_codes_login_takes_no_answer_that_comes_by_itself(self):
        """The server refused the app's address, the code is to be pasted: that login has
        no state, and "no state" from another app is no match for it."""
        core, _w = self.make()
        auth.forget(core.paths.auth_file)
        core.auth = None
        core.begin_login("example.test").result()
        with self.assertRaises(ValueError):
            core.finish_login("good", state="").result()
        core.finish_login("good").result()
        self.assertTrue(core.logged_in)

    def test_friendica_is_asked_for_the_right_to_follow(self):
        """Friendica checks "follow" apart from "write": without it following, muting and
        blocking were 403 (the lab, 26.12)."""
        from fedtail.protocols.mastodon import api as mastodon
        for version, want in (("2.8.0 (compatible; Friendica 2026.05)", "read write follow"),
                              ("4.3.0", mastodon.SCOPES)):
            api = mastodon.Api("https://example.test")
            sent = []

            def post(path, sent=sent, **kw):
                sent.append(kw["data"])
                return {"client_id": "c", "client_secret": "s", "access_token": "t"}
            with mock.patch.object(api, "instance", return_value={"version": version}), \
                    mock.patch.object(api, "post", post):
                core, _w = self.make()
                with mock.patch.object(core, "_client", return_value=api):
                    url = core.begin_login("example.test").result()
                    where = core._pending_login[2]
                    api.get_token("c", "s", "code", **where)
            self.assertEqual({sent[0]["scopes"], sent[1]["scope"]}, {want})
            self.assertIn("scope=" + want.replace(" ", "+"), url.replace("%20", "+"))

    def test_a_poll_is_never_dropped_without_a_word(self):
        """Friendica has no polls: a post went out without it, and nothing was said."""
        from fedtail.core.social import NotSupported
        from fedtail.frontends.common import compose as cc
        core, w = self.make()
        core.connect().result()
        self.assertTrue(cc.poll_offered(core))
        core.caps.software = "friendica"
        self.assertFalse(cc.poll_offered(core))
        with self.assertRaises(NotSupported):
            core.post("text", "public", poll={"options": ["a", "b"], "expires_in": 60}).result()

    def test_a_token_refused_at_the_start_asks_to_log_in(self):
        """Akkoma's 403 was told as "the server is down", and tried again for ever."""
        from fedtail.frontends.common.connecting import trouble
        core, w = self.make()
        with mock.patch.object(core.api_class, "me", side_effect=ApiError(
                403, "Invalid credentials.")), self.assertRaises(ApiError) as caught:
            core.connect().result()
        self.assertTrue(trouble(caught.exception)["relogin"])
        self.assertFalse(trouble(ApiError(403, "Forbidden"))["relogin"])

    def test_no_poll_in_the_lines_menu_where_there_is_none(self):
        from fedtail.core.view import View
        from fedtail.frontends.common.split import line_more
        core, w = self.make()
        core.connect().result()
        for software, there in (("mastodon", True), ("friendica", False)):
            core.caps.software = software
            self.assertEqual("poll" in [m.key for m in line_more(View(core), core.cfg)],
                             there, software)

    def test_line_breaks_are_kept_on_akkoma(self):
        """Its Markdown takes a single break for a space: two lines came out as one."""
        from fedtail.core.model import hard_breaks
        self.assertEqual(hard_breaks("a\nb\n\nc\n```\nx\ny\n```\nd"),
                         "a  \nb\n\nc  \n```\nx\ny\n```\nd")
        self.assertEqual(hard_breaks(hard_breaks("a\nb")), "a  \nb")  # an edit of an edit
        self.assertEqual(hard_breaks("```so```\na\nb"), "```so```  \na  \nb")
        self.assertEqual(hard_breaks("```\n~~~\nx\n```\na\nb"), "```\n~~~\nx\n```\na  \nb")
        core, w = self.make()
        core.connect().result()
        for software, want in (("akkoma", "a  \nb"), ("gotosocial", "a\nb")):
            core.caps.software, core.caps.markdown = software, True
            sent = []
            for name in ("post_status", "edit_status"):
                real = getattr(core.api, name)

                def call(*a, real=real, at=0 if name == "post_status" else 1, sent=sent, **kw):
                    sent.append(a[at])
                    return real(*a, **kw)
                setattr(core.api, name, call)
            st = core.post("a\nb\n---\na\nb", "public").result()  # a chain, each part
            core.edit(st, "a\nb").result()
            self.assertEqual(sent, [want] * 3)
            del core.api.post_status, core.api.edit_status
        core.caps.software, core.caps.max_characters = "akkoma", 4
        self.assertEqual(core._lines_kept("a\nb"), "a\nb")  # not over the limit by it

    def test_akkoma_refuses_a_token_with_403(self):
        """Akkoma's word for a dead token is 403 "Invalid credentials.": taken for a server
        coming up, it was never said, and nobody was asked to log in anew."""
        core, w = self.make()
        core.connect().result()
        for words, refused in (("Invalid credentials.", True), ("Forbidden", False)):
            def me(words=words):
                raise ApiError(403, words)
            core.api.me = me
            self.assertEqual(core.token_refused(), refused, words)

    def test_a_start_shows_what_is_new_before_it_looks_for_late_posts(self):
        """The loop's first round fetched Home's last twelve hours again before it showed
        anything (a phone, 7–9 s): the lanes are told first now, then the look back — and
        what it finds is told by a round of its own, at once."""
        core, w = self.make(feed={"page_size": 40})
        core.connect().result()
        for i in (100, 110, 120, 130):
            w.add(status(str(i), BOB, minute=i // 10), home=True)
        core.poll_once()  # the first run ever
        core._poll_count = 0  # …and the program started again
        w.add(status("125", BOB, minute=12, text="late"), home=True)
        w.add(status("140", BOB, minute=14, text="new"), home=True)
        told, look = [], sources.late_arrivals
        core.events.on("lanes_updated", lambda _n, lanes: told.append(lanes.get("home")))

        def looked(*a, **kw):
            told.append("looked")
            return look(*a, **kw)
        with mock.patch.object(sources, "late_arrivals", looked):
            core._loop_round()
            self.assertEqual([t for t in told if t], [["140"], "looked"])
            self.assertTrue(core._urgent)  # the next round doesn't wait its time
            core._loop_round()
        self.assertEqual([t for t in told if t], [["140"], "looked", ["125"]])

    def again(self, core, **over):
        """The same profile's core made anew, as the program started again."""
        core.shutdown()
        world = FakeApi.world
        new, _w = self.make(**over)
        FakeApi.world = world
        new.connect().result()
        return new

    def test_a_start_asks_for_the_lists_after_the_posts(self):
        """A start by what the last run knew: the muted are hidden from the first lane
        made, and the server is asked who is in which list — and the store is tidied up —
        once the new posts are told (a phone: seconds before them)."""
        core, w = self.make(feed={"page_size": 40})
        w.lists = {"L1": {"title": "News", "exclusive": False, "members": {"N"}}}
        core.connect().result()
        w.add(status("100", BOB, minute=10), home=True)
        w.add(status("101", CAROL, minute=11), home=True)
        core.poll_once()
        self.assertEqual([i for i, _st in core.lane_entries("home")], ["100", "101"])
        core.mute("C").result()
        core = self.again(core, feed={"page_size": 40})
        self.assertEqual([i for i, _st in core.lane_entries("home")], ["100"])  # not asked yet
        w.add(status("102", BOB, minute=12), home=True)
        w.lists["L2"] = {"title": "New", "exclusive": False, "members": set()}
        order = []
        core.events.on("lanes_updated", lambda _n, p: order.append("told")
                       if "102" in (p.get("home") or ()) else None)
        for name in ("_refresh_lists", "collect_garbage"):
            real = getattr(core, name)
            setattr(core, name, lambda name=name, real=real: (order.append(name), real())[1])
        core.store.kv_set(core.GC_KEPT, 0)  # long ago
        core._loop_round()
        self.assertEqual(order, ["told", "_refresh_lists", "collect_garbage"])
        self.assertIn("list:L2", core.sources)
        self.assertTrue(core._urgent)  # a list made elsewhere: its posts, at once
        order.clear()
        core._loop_round()
        self.assertEqual(order, [])  # done: not again with every round

    def told_of(self):
        """The posts the events "notify" named so far."""
        return [st["id"] for n, p in self.events if n == "notify" for _lane, st in p]

    def muted_start(self, between, **over):
        """A profile with a post of CAROL's in Home, closed; between(world) happens; the
        program again, with a new post of CAROL's waiting → the core after its first round."""
        over = {"feed": {"page_size": 40}, "notify": {"lanes": ["home"]}, **over}
        core, w = self.make(**over)
        core.connect().result()
        w.add(status("100", BOB, minute=10), home=True)
        w.add(status("101", CAROL, minute=11), home=True)
        core.poll_once()
        core.shutdown()
        between(w)
        core = self.again(core, **over)
        w.add(status("102", CAROL, minute=12), home=True)
        self.events.clear()
        core._loop_round()
        return core

    def test_who_was_muted_elsewhere_is_not_told_of_at_the_start(self):
        """The first round went by the muted of the last run and asked after it: someone
        muted in another client meanwhile was notified of (the audit of 24.12)."""
        for how in ("nobody", "muted", "blocked"):
            with self.subTest(how), tempfile.TemporaryDirectory(dir=self.tmp) as profile:
                own, self.tmp = self.tmp, Path(profile)
                try:
                    core = self.muted_start(lambda w, how=how: None if how == "nobody"
                                            else getattr(w, how).add("C"))
                finally:
                    self.tmp = own
                    core.shutdown()
                if how == "nobody":  # (told of, then)
                    self.assertEqual(self.told_of(), ["102"])
                    continue
                self.assertEqual(self.told_of(), [])

    def test_the_muted_kept_are_the_account_s_own(self):
        """Another account logged in in the same profile: whom the one before had muted
        is not what it goes by, nor are its lists."""
        def other(w):
            w.me = dict(w.me, id="ME2", acct="other", username="other")
        core, w = self.make()
        w.lists = {"L1": {"title": "News", "exclusive": False, "members": {"N"}}}
        core.connect().result()
        core.mute("C").result()
        core.poll_once()
        core = self.again(core)
        self.assertTrue(core._silence_kept)
        self.assertTrue(core._lists_kept)
        other(w)
        w.muted.clear()
        core = self.again(core)
        self.assertFalse(core._silence_kept)
        self.assertFalse(core._lists_kept)
        self.assertEqual(core.muted, set())

    def test_a_mute_while_the_muted_are_asked_is_not_undone(self):
        """The server's answer, on its way while I muted (or unmuted) someone, was older
        than that and took it back — and was kept for the next start."""
        acts = {"mute": ("muted", lambda c, on: c.mute("C", on)),
                "block": ("blocked", lambda c, on: c.block("C", on)),
                "domain": ("blocked_domains", lambda c, on: c.block_domain("far.example", on))}
        for what, (attr, act) in acts.items():
            for on in (True, False):
                with self.subTest(what, on=on):
                    core, _w = self.make()
                    core.connect().result()
                    core.supports = lambda _what: True
                    if not on:
                        act(core, True).result()
                    who = {"far.example" if what == "domain" else "C"}
                    real, once = core.api.domain_blocks, []

                    def late(core=core, act=act, on=on, real=real, once=once):
                        got = real()  # the last of the questions: all answered by now
                        if not once:
                            once.append(1)
                            act(core, on).result(5)
                        return got
                    core.api.domain_blocks = late
                    core._refresh_silence()
                    self.assertTrue(once)
                    self.assertEqual(getattr(core, attr), who if on else set())
                    kept = core.store.kv_get(core.KEPT_SILENCE)
                    key = {"blocked_domains": "domains"}.get(attr, attr)
                    self.assertEqual(set(kept[key]), who if on else set())

    def test_the_silence_dialog_puts_off_no_look_at_the_filters(self):
        """The dialog asks who is muted, not the filters: a hashtag muted elsewhere stayed
        in the lanes for as long as the dialog was opened now and then."""
        core, _w = self.make()
        core.connect().result()
        core.silenced_people().result()
        self.assertIsNone(core._silence_checked)
        real, asked = core.api.filters, []

        def filters():
            asked.append(1)
            raise ApiError(404, "no filters here")
        core.api.filters = filters
        core.poll_once()
        self.assertTrue(asked)
        self.assertIsNotNone(core._silence_checked)  # an old server: not with every round
        core.api.filters = real

    def test_a_mute_waiting_its_turn_lands_in_the_muted_of_then(self):
        """The mute's job held the set of the moment it was asked: a refresh meanwhile put
        another in its place, and the mute went into the one thrown away."""
        core, w = self.make()
        core.connect().result()
        jobs = []
        core.submit, real = lambda job: jobs.append(job), core.submit
        core.mute("C")
        core.submit = real
        w.muted.add("X")
        core._refresh_silence()
        jobs[0]()
        self.assertEqual(core.muted, {"C", "X"})

    def test_a_late_post_found_after_the_first_round_outlives_a_restart(self):
        """Found and stored after the first round, sorted into lanes of rules by the next:
        the program closed in between, no round ever brought it to them again."""
        over = {"feed": {"page_size": 40}, "lanes": {
            "enabled": [*fakes.CLASSIC_LANES, "mix"],
            "custom": [{"name": "mix", "any": [{"source": ["home", "mentions"]}]}]}}
        core, w = self.make(**over)
        core.connect().result()
        for n in (100, 110, 130):
            w.add(status(str(n), BOB, minute=n // 10), home=True)
        core._loop_round()
        core._loop_round()
        core = self.again(core, **over)
        core.store.kv_set(core.LATE_KEPT, {})
        w.add(status("125", BOB, minute=12), home=True)
        core._loop_round()
        self.assertIsNotNone(core.store.get_status("125"))
        core = self.again(core, **over)
        core._loop_round()
        self.assertIn("125", [i for i, _st in core.lane_entries("mix")])
        self.events.clear()
        core._loop_round()  # sorted once, not with every round
        self.assertFalse([p for n, p in self.events if n == "arrived" and p])

    def test_a_round_cut_short_loses_no_post_of_another_server(self):
        """A source that notes what it has given (remote:, rss:) isn't asked ahead: the
        round cut short, its page was thrown away and never asked again."""
        page = [status("201", NEWS, minute=5)]
        core, w = self.make(lanes={"enabled": [*fakes.CLASSIC_LANES, "far"], "custom": [
            {"name": "far", "source": "remote:far.example", "any": [{}]}]})
        core.connect().result()
        w.add(status("900", BOB, minute=1), home=True)
        core.wider.remote_lane = lambda host: [page.pop()] if page else []  # each once
        core.poll_once()
        page.append(status("202", NEWS, minute=6))
        home = core.sources["home"].fetch

        def cut(**kw):
            time.sleep(0.2)
            raise requests.ConnectionError("reset")
        core.sources["home"].fetch = cut
        with contextlib.suppress(Exception):
            core.poll_once()
        core.sources["home"].fetch = home
        core.poll_once()
        self.assertEqual([i for i, _st in core.lane_entries("far")], ["201", "202"])

    def test_the_bookmarks_and_their_folders_are_not_asked_at_once(self):
        """The client keeps one "older goes on here" for them all: asked side by side, one
        lane could take the other's."""
        core, w = self.make()
        core.connect().result()
        folder = sources.prefixed_source(core.api, "bookmarks:7")
        core.sources["bookmarks:7"] = folder
        w.add(status("100", BOB, minute=1), home=True)
        core.poll_once()
        names = ["home", "mentions", "bookmarks", "bookmarks:7"]
        core.store.newest_item = lambda name: "1"  # (all have been asked before)
        with core._asking_ahead():
            core._ask_ahead(names, 40)
            self.assertEqual(sorted(core._ahead), ["home", "mentions"])

    def test_a_tidying_up_that_failed_is_due_at_the_next_start(self):
        core, _w = self.make()
        core.connect().result()

        def fails(*a, **kw):
            raise RuntimeError("disk")
        core.store.gc = fails
        core.poll_once()
        self.assertFalse(core._gc_due())  # not with every round
        core = self.again(core)
        self.assertTrue(core._gc_due())

    def test_the_store_is_tidied_up_by_the_clock_of_all_runs(self):
        """storage.gc_hours counted anew with each start: a phone's app, made for a round
        in the background every twenty minutes, tidied up in each."""
        core, _w = self.make()
        core.connect().result()
        self.assertTrue(core._gc_due())
        core.poll_once()
        self.assertFalse(core._gc_due())
        core = self.again(core)
        self.assertFalse(core._gc_due())
        core.store.kv_set(core.GC_KEPT, time.time() - 7 * 3600)
        self.assertTrue(core._gc_due())
        core.store.kv_set(core.GC_KEPT, time.time() + 7 * 3600)  # a clock set back
        self.assertTrue(core._gc_due())

    def test_a_round_asks_its_sources_side_by_side(self):
        """One after another, a dozen lanes were a dozen waits for the server. A source
        that fails is said, the others come all the same."""
        core, w = self.make(feed={"page_size": 40})
        core.connect().result()
        w.add(status("100", BOB, minute=10), home=True)
        w.add(status("101", BOB, minute=11, text="@me"), mention=True)
        core.poll_once()
        w.add(status("102", BOB, minute=12), home=True)
        w.add(status("103", BOB, minute=13, text="@me"), mention=True)
        both = threading.Barrier(2, timeout=5)  # broken unless they wait at the same time
        for name in ("home", "mentions"):
            fetch = core.sources[name].fetch

            def slow(fetch=fetch, **kw):
                if kw.get("min_id") in ("100", core.store.newest_item("mentions")):
                    both.wait()
                return fetch(**kw)
            core.sources[name].fetch = slow
        core.cfg["feed"]["late_minutes"] = 0
        core.poll_once()
        self.assertFalse(both.broken)
        self.assertIsNotNone(core.store.get_status("102"))
        self.assertIsNotNone(core.store.get_status("103"))
        self.assertIsNone(core._ahead)

        def fails(**kw):
            raise RuntimeError("no")
        core.sources["mentions"].fetch = fails
        core.sources["home"].fetch = lambda **kw: core.api.home(**kw)
        w.add(status("104", BOB, minute=14), home=True)
        core.poll_once()
        self.assertIsNotNone(core.store.get_status("104"))
        self.assertIn(("error", "mentions: no"), self.events)

    def test_a_put_off_look_for_late_posts_is_not_lost(self):
        """The first round cut short, or the app put away before the look: due still."""
        core, w = self.make(feed={"page_size": 40})
        core.connect().result()
        w.add(status("100", BOB, minute=10), home=True)
        w.add(status("130", BOB, minute=13), home=True)
        core.poll_once()
        w.add(status("125", BOB, minute=12, text="late"), home=True)
        core._poll_count, core._paused = 0, True
        core._loop_round()  # put away: not looked
        self.assertIsNone(core.store.get_status("125"))
        core._paused, core._poll_count = False, 0
        with mock.patch.object(core, "_split_by_lane", side_effect=RuntimeError("cut")), \
                self.assertRaises(RuntimeError):
            core._loop_round()
        self.assertIsNone(core.store.get_status("125"))
        core._loop_round()
        self.assertIsNotNone(core.store.get_status("125"))

    def test_the_look_for_late_posts_keeps_its_time_over_a_restart(self):
        """A phone's app starts many times a day: started again within feed.late_minutes,
        it doesn't fetch the same twelve hours anew; past them, it does."""
        core, w = self.make(feed={"page_size": 40})
        core.connect().result()
        w.add(status("100", BOB, minute=10), home=True)
        w.add(status("130", BOB, minute=13), home=True)
        core.poll_once()
        core.poll_once()  # looked through
        w.add(status("125", BOB, minute=12, text="late"), home=True)
        core._late_checked.clear()  # a new process knows nothing but the store
        core.poll_once()
        self.assertIsNone(core.store.get_status("125"))
        for at in (time.time() - 3600, time.time() + 3600):  # long ago; a clock set back
            core.store.kv_set(core.LATE_KEPT, {"home": at})
            core._late_checked.clear()
            self.assertTrue(core._late_due("home"))
        core._late_checked.clear()
        core.poll_once()
        self.assertIsNotNone(core.store.get_status("125"))

    def test_a_late_post_goes_to_the_end(self):
        """27.11: two boosts came five hours late (their server held them) and stood back
        by their time, among what was read — "the boost again there" at the end, the new
        ones above it, unseen. feed.late_at_end: a late one goes to the lane's end (after
        what was last when it came), its card says "came late"; the server's place to ask newer from
        stays the newest by the server's order; one newer than all is simply new."""
        from fedtail.core.view import View
        from fedtail.frontends.common.cardtext import card_words
        from fedtail.frontends.common.lane import LaneModel
        core, w = self.make(feed={"page_size": 40})
        core.connect().result()
        for i in (100, 110, 120, 130, 140, 150):
            w.add(status(str(i), BOB, minute=i // 10), home=True)
        core.poll_once()
        core.poll_once()
        w.add(status("125", BOB, minute=12, text="late"), home=True)
        core._late_checked["home"] -= 3600
        with mock.patch("fedtail.core.sources.now_iso",
                        return_value="2099-10-14T10:50:00.000000Z"):  # came at 10:50
            core.poll_once()

        def order():
            return [k for k, _e in core.lane_entries("home")]
        self.assertEqual(order()[-2:], ["150", "125"])  # at the end, not between 120 and 130
        self.assertEqual(core.store.newest_item("home"), "150")  # asked newer than 150
        self.assertEqual(set(core.late_items("home")), {"125"})
        self.assertIn("125", core.unread_ids(core.lane_entries("home")))
        self.assertEqual(core.late_items("home")["125"], "2099-10-14T10:50:00.000000Z")
        # written at 10:16, before the late one came, delivered after it (the same held-up
        # server's next boost, 27.11): newer than the newest, it follows — placed by when
        # the late one came, it stood above it and the lane read jumbled
        w.add(status("160", BOB, minute=16), home=True)
        core.poll_once()
        self.assertEqual(order()[-3:], ["150", "125", "160"])
        # another late one, older still, comes after all that, not back before 125
        w.add(status("115", BOB, minute=11, text="later still"), home=True)
        core._late_checked["home"] -= 3600
        core.poll_once()
        self.assertEqual(order()[-4:], ["150", "125", "160", "115"])
        self.assertEqual(core.store.newest_item("home"), "160")
        self.assertEqual(core.store.oldest_item("home"), "100")
        # its card says so, in every interface's words
        specs = LaneModel(View(core), "home").build(positioned=False).specs
        spec = next(s for s in specs if s.key == "125")
        words = card_words(spec, core.cfg, lambda d: d.strftime("%H:%M"))
        self.assertIn("late", [b.kind for b in words.meta])
        self.assertFalse(any(b.kind == "late" for s in specs if s.key not in ("125", "115")
                             for b in card_words(s, core.cfg, lambda d: "").meta))
        # off: back by its time, as before
        core.cfg["feed"]["late_at_end"] = False
        w.add(status("135", BOB, minute=13, text="late too"), home=True)
        core._late_checked["home"] -= 3600
        core.poll_once()
        self.assertEqual(order().index("135"), order().index("130") + 1)
        self.assertNotIn("135", core.late_items("home"))

    def test_first_start_keeps_the_server_marker(self):
        """A new machine's first start: what another client left unread (newer than the
        server's home marker) stays unread, and the marker isn't pushed to "all read"."""
        core, w = self.make(feed={"page_size": 40, "first_run_mark_read": True})
        for i in range(10, 16):
            w.add(status(f"0{i}", BOB, minute=i), home=True)
        w.markers["home"] = "012"  # the Linux one read up to here
        core.connect().result()
        core.poll_once()  # the first start
        self.assertEqual(sorted(core.store.read_set([f"0{i}" for i in range(10, 16)])),
                         ["010", "011", "012"])
        self.assertEqual(core.unread_count("home"), 3)
        core.poll_once()
        self.assertEqual(w.markers["home"], "012")  # not moved by this machine

    def test_mention_suggestions(self):
        core, w = self.make()
        core.connect().result()
        a = status("010", BOB, minute=10)
        a["mentions"] = [{"acct": "bonnie@far.example"}, {"acct": "mira"}]
        w.add(a, home=True)
        w.add(status("011", BOB, minute=11), home=True)
        core.poll_once()
        core.prepare_people()
        core.store.people_counts()  # waits for the background pass, if still running
        got = core.mention_suggestions("bo")
        self.assertEqual(got[0][0], "bob@social.example")  # seen most
        self.assertIn("bonnie@far.example", [x[0] for x in got])
        self.assertEqual(core.mention_suggestions("mira"), [])  # never yourself
        self.assertEqual(core.search_people("bob").result()[0][0], "bob@social.example")

    def test_notify_about_one_list_by_title(self):
        core, w = self.make()
        w.lists["L1"] = {"title": "Новости", "exclusive": True, "members": {"N"}}
        w.lists["L2"] = {"title": "Друзья", "exclusive": True, "members": {"B"}}
        core.cfg["notify"]["lanes"] = ["replies", "list:друзья"]
        core.connect().result()
        core.poll_once()
        w.add(status("010", BOB, minute=10), home=True)
        w.add(status("011", NEWS, minute=11), home=True)
        core.poll_once()
        notes = [e for e in self.events if e[0] == "notify"][-1][1]
        self.assertEqual([(lane, st["id"]) for lane, st in notes], [("list:L2", "010")])
        cfg, errors = config.validate({"notify": {"lanes": ["mentions", "list:Друзья"]}})
        self.assertEqual(errors, [])

    def test_subs_a_slow_thread_waits(self):
        """A followed thread the server times out on: the others are still checked,
        the reader sees no error, and it isn't asked again at once."""
        from fedtail.core import subs
        alice = fakes.acct("A", "alice@example.org")
        core, w = self.make()
        core.connect().result()
        core.poll_once()
        core.cfg["subs"]["interval_minutes"] = 0
        w.add(status("100", ME, minute=20), home=True)
        w.add(status("200", ME, minute=21), home=True)
        core.poll_once()
        w.add(status("101", alice, "100", "ME", minute=22))
        w.add(status("201", alice, "200", "ME", minute=23))
        asked = []
        real_context = core.api.context

        def context(sid):
            asked.append(sid)
            if sid == "100":
                raise TimeoutError("read timed out")
            return real_context(sid)
        core.api.context = context
        self.events.clear()
        new = subs.check(core.store, core.api, core.me["id"], 60, 30, 10)
        self.assertEqual(sorted(asked), ["100", "200"])
        self.assertTrue(new)  # 201 came
        self.assertFalse([e for e in self.events if e[0] == "error"])
        asked.clear()
        subs.check(core.store, core.api, core.me["id"], 60, 30, 10)
        self.assertEqual(asked, [])  # both checked just now: wait their turn

    def test_thread_subscriptions(self):
        alice = fakes.acct("A", "alice@example.org")
        core, w = self.make()
        core.connect().result()
        core.poll_once()  # first run
        core.cfg["subs"]["interval_minutes"] = 0  # check every poll here

        # my post: followed by itself; a talk under it reaches me even without @me
        w.add(status("100", ME, minute=20), home=True)
        core.poll_once()
        self.assertTrue(core.subscribed(w.statuses["100"]))
        w.add(status("101", BOB, "100", "ME", minute=21), mention=True)
        w.add(status("102", alice, "101", "B", minute=22))  # alice answers bob, no @me
        core.poll_once()
        self.assertEqual([st["id"] for _, st in core.lane_entries("replies")], ["101"])
        self.assertEqual([st["id"] for _, st in core.lane_entries("subs")], ["102"])
        notes = [e for e in self.events if e[0] == "notify"]
        self.assertIn("102", [s["id"] for lane, s in notes[-1][1] if lane == "subs"])
        core.poll_once()  # nothing new: nothing twice
        self.assertEqual(len(core.lane_entries("subs")), 1)

        # leaving the thread empties the lane, and my next comment doesn't bring it back
        core.unsubscribe(w.statuses["102"]).result()
        self.assertFalse(core.subscribed(w.statuses["100"]))
        self.assertEqual(core.lane_entries("subs"), [])
        w.add(status("103", ME, "102", "A", minute=23), home=True)
        core.poll_once()
        self.assertFalse(core.subscribed(w.statuses["100"]))

        # by hand: someone else's thread; only what comes after counts
        w.add(status("200", BOB, minute=30), home=True)
        w.add(status("201", alice, "200", "B", minute=31))
        core.poll_once()
        core.subscribe(w.statuses["201"]).result()
        self.assertTrue(core.subscribed(w.statuses["200"]))
        core.poll_once()
        self.assertEqual(core.lane_entries("subs"), [])
        w.add(status("202", alice, "201", "A", minute=32))
        core.poll_once()
        self.assertEqual([st["id"] for _, st in core.lane_entries("subs")], ["202"])

        # my comment in a thread follows it (subs.auto = comments)
        w.add(status("300", BOB, minute=40), home=True)
        w.add(status("301", ME, "300", "B", minute=41), home=True)
        core.poll_once()
        self.assertTrue(core.subscribed(w.statuses["300"]))

    def test_lanes_split_and_notify(self):
        core, w = self.make()
        core.connect().result()
        core.poll_once()  # first run: nothing to notify
        w.add(status("010", BOB, minute=10), home=True)
        w.add(status("011", NEWS, minute=11), home=True)
        mine = w.add(status("012", ME, minute=12), home=True)
        w.add(status("013", BOB, mine["id"], "ME", minute=13), home=True, mention=True)
        w.add(status("014", BOB, "xxx", "SOMEONE", minute=14), mention=True)
        core.poll_once()
        people = [st["id"] for _, st in core.lane_entries("home")]
        self.assertEqual(people, ["010", "012", "013"])
        self.assertEqual([st["id"] for _, st in core.lane_entries("bots")], ["011"])
        self.assertEqual([st["id"] for _, st in core.lane_entries("replies")], ["013"])
        self.assertEqual([st["id"] for _, st in core.lane_entries("mentions")], ["014"])
        # a lane of one's own of the same name takes the set's place: replies there too
        core.cfg["lanes"]["custom"] = [{"name": "mentions", "source": "mentions",
                                        "any": [{}], "none": [{"author": "me"}]}]
        core._apply_lists(core.lists, core.list_members)
        self.assertEqual(sorted(st["id"] for _, st in core.lane_entries("mentions")),
                         ["013", "014"])
        core.cfg["lanes"]["custom"] = []
        core._apply_lists(core.lists, core.list_members)
        self.assertIn("012", core.store.read_set(["012"]))  # my own post is read
        notes = [e for e in self.events if e[0] == "notify"]
        self.assertEqual(sorted(s["id"] for _, s in notes[0][1]), ["013", "014"])
        # a new follow request is news too; an old one is not
        w.requests = [BOB]
        core.poll_once()
        notes = [e for e in self.events if e[0] == "notify"]
        self.assertEqual([(lane, n["type"], n["account"]["id"]) for lane, n in notes[-1][1]],
                         [("requests", "follow_request", "B")])  # an event, as Activity's
        core.poll_once()
        self.assertEqual(len([e for e in self.events if e[0] == "notify"]), len(notes))
        self.assertEqual(core.parent_of(core.store.get_status("014")), "missing")
        self.assertEqual(core.parent_of(core.store.get_status("013"))["id"], "012")

    def test_notify_all_but_the_except_list(self):
        core, w = self.make(notify={"lanes": ["all"], "except": ["bots", "mentions"]})
        core.connect().result()
        core.poll_once()
        w.add(status("010", BOB, minute=10), home=True)
        w.add(status("011", NEWS, minute=11), home=True)  # a bot: in "bots", excepted
        w.add(status("014", BOB, "xxx", "SOMEONE", minute=14), mention=True)  # excepted
        w.requests = [BOB]
        core.poll_once()
        got = sorted((lane, (x.get("account") or {}).get("id") if "type" in x else x["id"])
                     for e in self.events if e[0] == "notify" for lane, x in e[1])
        self.assertEqual(got, [("home", "010"), ("requests", BOB["id"])])

    def test_mentions_ordered_by_post_time(self):
        core, w = self.make()
        core.connect().result()
        mine = w.add(status("020", ME, minute=1), home=True)
        late = status("021", BOB, mine["id"], "ME", minute=5)
        early = status("022", BOB, mine["id"], "ME", minute=3)
        w.add(late, mention=True)   # notification for the later post arrives first
        w.add(early, mention=True)  # the earlier post federates late
        w.notifications[-2]["created_at"] = "2099-10-14T10:06:00.000Z"
        w.notifications[-1]["created_at"] = "2099-10-14T10:07:00.000Z"
        core.poll_once()
        self.assertEqual([st["id"] for _, st in core.lane_entries("replies")], ["022", "021"])

    def test_reply_comes_in_with_its_parent(self):
        # feed.parents_first: when the lanes hear of a reply, its parent is in the store
        # already — the "in reply to" strip drawn at once, not grown under the reader a
        # few seconds later (a slow server, 10.11) — all of a round's, not only the 20 the
        # rules wait for; and no "parents" redraw after
        from fedtail.core.poll import PARENTS_FIRST
        n = PARENTS_FIRST + 5
        for first, base in ((True, 100), (False, 200)):
            with self.subTest(parents_first=first):
                core, w = self.make(feed={"parents_first": first}, lanes={"enabled": ["home"]})
                core.connect().result()
                core.poll_once()
                pids = []
                for i in range(n):  # their parents only on the server, not in my lanes
                    parent = status(f"{base + 2 * i:03d}", BOB, minute=1)
                    w.statuses[parent["id"]] = parent
                    pids.append(parent["id"])
                    w.add(status(f"{base + 2 * i + 1:03d}", BOB, parent["id"], "BOB",
                                 minute=2), home=True)
                known, heard = [], []
                core.events.on("lanes_updated", lambda _n, _p, c=core, ps=pids, k=known:
                               k.append(sum(c.store.get_status(p) is not None for p in ps)))
                core.events.on("parents", lambda e, _p, h=heard: h.append(e))
                core.poll_once()
                self.assertTrue(known)
                self.assertEqual(known[0], n if first else PARENTS_FIRST)
                self.assertTrue(all(core.store.get_status(p) for p in pids))  # in the end
                self.assertEqual(bool(heard), not first)

    def test_the_sidebar_count_never_works_in_the_interface(self):
        # unread_count_now (the sidebar's): a stale count is the last one, the lanes
        # are worked out in the read thread and "counts_ready" says so — the window
        # froze 0.3–0.9 s working a lane out between two frames (10.11)
        from fedtail.core.view import View
        core, w = self.make(lanes={"enabled": ["home"]})
        core.connect().result()
        w.add(status("060", BOB, minute=1), home=True)
        core.poll_once()
        self.assertEqual(core.unread_count_now("home"), core.unread_count("home"))
        w.add(status("061", BOB, minute=2), home=True)
        core.poll_once()
        before = core.unread_count("home")
        core.store.mark_read(["060"])  # stale now: nothing worked out for it yet
        ready = threading.Event()
        core.events.on("counts_ready", lambda _n, _p: ready.set())
        self.assertEqual(core.unread_count_now("home"), before)  # the last one, at once
        self.assertTrue(ready.wait(5))
        self.assertEqual(core.unread_count_now("home"), before - 1)
        # a read mark from an interface: written in the read thread, heard as before
        heard = threading.Event()
        core.events.on("read_changed", lambda _n, ids: "061" in ids and heard.set())
        View(core).mark_read(["061"], later=True)
        self.assertTrue(heard.wait(5))
        self.assertIn("061", core.store.read_set(["061"]))

    def test_lane_cache_invalidates(self):
        core, w = self.make()
        core.connect().result()
        w.add(status("030", BOB, minute=1), home=True)
        core.poll_once()
        first = core.lane_entries("home")
        self.assertIs(core.lane_entries("home"), first)  # cached
        core.favourite(first[0][1]).result()
        self.assertTrue(core.lane_entries("home")[0][1]["favourited"])

    def test_my_replies_are_found(self):
        core, w = self.make()
        core.connect().result()
        mine = w.add(status("040", ME, minute=1), home=True)
        c1 = w.add(status("041", BOB, mine["id"], "ME", minute=2), mention=True)
        c2 = w.add(status("042", BOB, mine["id"], "ME", minute=3), mention=True)
        core.poll_once()
        # I answered c1 long ago, in another client: only the server knows
        old = status("043", ME, c1["id"], "B", minute=4, text="ответ")
        w.statuses[old["id"]] = old
        c1["replies_count"] = 1
        self.assertEqual(core.my_replies([c1, c2]), {})
        core.check_my_replies([c1, c2])
        import time
        end = time.time() + 5
        while core._replies_inflight and time.time() < end:  # background check
            time.sleep(0.01)
        self.assertEqual([r["id"] for r in core.my_replies([c1])["041"]], ["043"])
        self.assertIn("041", core.store.read_set(["041"]))  # answered → read
        self.assertNotIn("042", core.store.read_set(["042"]))
        # replying from fedtail marks the comment read and is found at once — and the
        # windows hear of it, so "you replied" shows under the post without a new poll
        heard = []
        core.events.on("parents", lambda n, p: heard.append(n))
        core.post("ага", "private", reply_to="042").settled.result()
        self.assertIn("042", core.store.read_set(["042"]))
        self.assertIn("042", core.my_replies([c2]))
        # heard (a background check of the poll's may say so once more: CI, 29.10)
        self.assertIn("parents", heard)

    def test_migration_from_v1(self):
        import json as _json
        import sqlite3 as _sq
        db = self.tmp / "old.db"
        con = _sq.connect(db)
        con.executescript("CREATE TABLE statuses (id TEXT PRIMARY KEY, data TEXT NOT NULL, "
                          "created_at TEXT NOT NULL);")
        st = status("1", ME, "p", "B")
        con.execute("INSERT INTO statuses VALUES (?, ?, ?)", ("1", _json.dumps(st), "x"))
        con.commit()
        con.close()
        s = Store(db)
        self.assertEqual(list(s.replies_by(["p"], "ME")), ["p"])
        s.close()

    def test_first_run_mark_read(self):
        core, w = self.make(feed={"first_run_mark_read": True})
        w.add(status("001", BOB, minute=1), home=True)
        core.connect().result()
        core.poll_once()
        self.assertEqual(core.unread_count("home"), 0)
        w.add(status("002", BOB, minute=2), home=True)
        core.poll_once()
        self.assertEqual(core.unread_count("home"), 1)
        core.mark_read(["002"])
        self.assertEqual(core.unread_count("home"), 0)

    def test_post_reply_visibility_and_actions(self):
        core, w = self.make()
        parent = w.add(status("050", BOB, minute=1, vis="private"), home=True)
        core.connect().result()
        self.assertEqual(core.reply_visibility(None), "private")
        self.assertEqual(core.reply_visibility(dict(parent, visibility="direct")), "direct")
        core.save_draft("reply:050", {"text": "**hi**"})
        st = core.post("**hi**", "private", reply_to="050", draft_key="reply:050").result()
        self.assertIsNone(core.get_draft("reply:050"))  # dropped by the core itself
        self.assertEqual(w.posted[-1], ("**hi**", "private", "050", True))  # GtS → markdown
        core.favourite(parent).result()
        self.assertTrue(core.store.get_status("050")["favourited"])
        core.delete(st).result()
        self.assertIsNone(core.store.get_status(st["id"]))
        nodes = core.thread("050").result()
        self.assertEqual(nodes[0].status["id"], "050")

    def test_send_timeout_looks_before_saying_not_sent(self):
        from fedtail.core.writing import MaybeSent
        core, w = self.make()
        w.add(status("050", BOB, minute=1), home=True)
        core.connect().result()
        # the answer is lost, but the post was made: it's found, the draft goes
        core.save_draft("reply:050", {"text": "@bob тонкий слой в раковине"})
        w.send_timeouts, w.send_lands = 1, True
        st = core.post("@bob тонкий слой в раковине", "private", reply_to="050",
                       draft_key="reply:050").result()
        self.assertEqual(st["in_reply_to_id"], "050")
        self.assertIsNone(core.get_draft("reply:050"))
        self.assertEqual(len(w.posted), 1)  # once, not twice
        # it didn't get there: "maybe sent", the draft stays
        core.save_draft("new", {"text": "совсем другое"})
        w.send_timeouts, w.send_lands = 1, False
        with self.assertRaises(MaybeSent) as e:
            core.post("совсем другое", "private", draft_key="new").result()
        self.assertTrue(e.exception.maybe_sent)
        self.assertEqual(core.take_back(e.exception.draft_key, "new"), "new")
        self.assertIsNotNone(core.get_draft("new"))
        # a retry carries the same Idempotency-Key as the try before would have
        core.post("совсем другое", "private", draft_key="new").result()
        core.post("совсем другое", "private").result()
        self.assertEqual(w.send_keys[-1], w.send_keys[-2])
        self.assertTrue(w.send_keys[-1].startswith("fedtail-"))

    def test_a_gateway_giving_up_on_a_send_is_a_lost_answer(self):
        """A proxy's 502 / 504 after waiting for the server (20.12: 502 after 45 s, the
        server alive but slow): the post may be out — looked for, never a plain "failed"
        that invites sending it twice. The server's own "no" (500, 422) stays one."""
        from fedtail.core.writing import MaybeSent
        core, w = self.make()
        core.connect().result()
        real = FakeApi.post_status
        plan = []

        def gateway(api, text, *a, **k):
            status_, lands = plan.pop(0) if plan else (0, True)
            if lands:
                st = real(api, text, *a, **k)
            if status_:
                raise ApiError(status_, "Bad Gateway")
            return st
        with mock.patch.object(FakeApi, "post_status", gateway):
            plan.append((502, True))  # made, the answer lost: found, not sent again
            st = core.post("роутер новый", "private").result()
            self.assertEqual(st["content"].count("роутер новый"), 1)
            self.assertEqual(len(w.posted), 1)
            plan.append((504, False))  # not made: "maybe", with the code said
            with self.assertRaises(MaybeSent) as e:
                core.post("другой", "private").result()
            self.assertIn("HTTP 504", str(e.exception))
            for code in (500, 422):  # the server said no: an error as before
                plan.append((code, False))
                with self.assertRaises(ApiError) as e:
                    core.post(f"нет {code}", "private").result()
                self.assertNotIsInstance(e.exception, MaybeSent)
        self.assertEqual(len(w.posted), 1)

    def test_a_chain_part_lost_on_the_way_is_no_failed_send(self):
        """Part 2 of a chain: no network. The first part is out — the send isn't "failed"
        (sent again, the parts went out twice): the chain ends there and says so."""
        import requests
        core, w = self.make()
        core.connect().result()
        real = FakeApi.post_status
        calls = []

        def flaky(api, text, *a, **k):
            calls.append(text)
            if len(calls) == 2:
                raise requests.ConnectionError("gone")
            return real(api, text, *a, **k)
        with mock.patch.object(FakeApi, "post_status", flaky):
            st = core.post("раз\n---\nдва\n---\nтри", "unlisted").result()
        self.assertEqual(st["chain"], 1)
        self.assertEqual([x[0] for x in w.posted], ["раз"])
        self.assertTrue(any(n == "error" and "1 / 3" in str(pl) for n, pl in self.events))

    def test_a_direct_chain_names_its_people_in_every_part(self):
        """A direct chain: parts 2+ name whom the first did — naming nobody, only I saw
        them (21.11)."""
        core, w = self.make()
        core.connect().result()
        core.post("@bob привет\n---\nещё\n---\n@bob и ещё", "direct").result()
        self.assertEqual([x[0] for x in w.posted],
                         ["@bob привет", "@bob@social.example ещё", "@bob и ещё"])
        core.post("всем\n---\nдальше", "unlisted").result()  # public: as written
        self.assertEqual(w.posted[-1][0], "дальше")

    def test_a_post_made_anew_gets_a_key_of_its_own(self):
        """The Idempotency-Key: another picture — another post; a post deleted (a
        redraft) — the same words sent again are a new post, not the deleted one."""
        core, w = self.make()
        core.connect().result()
        pic = self.tmp / "a.png"
        pic.write_bytes(b"\x89PNG" + b"0" * 10)
        core.post("смотри", "private", media=[(str(pic), "")]).result()
        core.post("смотри", "private", media=[(str(pic), "кот")]).result()
        self.assertNotEqual(w.send_keys[-1], w.send_keys[-2])
        st = core.post("слово", "private").result()
        first = w.send_keys[-1]
        core.redraft(st).result()
        core.post("слово", "private").result()
        self.assertNotEqual(w.send_keys[-1], first)
        again = w.send_keys[-1]
        core.post("слово", "private").result()  # a retry of that one: its key
        self.assertEqual(w.send_keys[-1], again)

    def test_the_picture_cache_is_kept_within_its_size_by_the_core(self):
        """ui.image_disk_mb: the core trims the files of every interface's pictures — the
        windows' picture cache did, the web page, the phone and the terminal never."""
        import hashlib
        import os
        core, _w = self.make(ui={"image_disk_mb": 1})
        d = core.paths.cache_dir
        d.mkdir(parents=True, exist_ok=True)
        names = [hashlib.sha1(str(i).encode()).hexdigest() for i in range(4)]
        for i, n in enumerate(names):
            (d / n).write_bytes(b"x" * 400_000)
            os.utime(d / n, (1000 + i, 1000 + i))  # the first the longest unused
        (d / "keep.txt").write_bytes(b"x" * 10)  # not ours: never touched
        core.collect_garbage()
        left = sorted(p.name for p in d.iterdir() if p.is_file())
        self.assertNotIn(names[0], left)
        self.assertIn(names[-1], left)
        self.assertIn("keep.txt", left)

    def test_post_language(self):
        core, w = self.make(post={"language": "ka"})
        core.connect().result()
        core.post("გამარჯობა", "private").result()  # post.language by default
        core.post("hello", "private", language="en").result()  # chosen for this one
        core.post("whatever", "private", language="").result()  # none: the server decides
        self.assertEqual(w.languages, ["ka", "en", ""])
        with self.assertRaises(config.ConfigError):
            config.validate({"post": {"language": "Russian"}})
        with self.assertRaises(config.ConfigError):
            config.validate({"post": {"languages": ["ru", "EN"]}})

    def test_markdown_flag_override(self):
        core, w = self.make(account={"markdown": "off"})
        core.connect().result()
        core.post("x", "private").result()
        self.assertFalse(w.posted[-1][3])

    def test_login(self):
        core, w = self.make()
        auth.forget(core.paths.auth_file)
        core.auth = None
        with self.assertRaises(ValueError):  # the token in the clear over the internet: no
            core.begin_login("http://example.test").result()
        url = core.begin_login("example.test").result()
        self.assertIn("oauth/authorize", url)
        with self.assertRaises(ApiError):
            core.finish_login("bad").result()
        core.finish_login("good").result()
        self.assertEqual(auth.load(core.paths.auth_file)["acct"], "mira")
        self.assertEqual(w.revoked, [])  # nothing was there before
        core.logout()  # out: off the disk, and dead on the server
        self.assertIsNone(auth.load(core.paths.auth_file))
        for _ in range(100):
            if w.revoked:
                break
            time.sleep(0.02)
        self.assertEqual(w.revoked, ["tok"])

    def test_a_rounds_steps_are_its_own_threads(self):
        """_warm_lanes after a read mark (another thread) took the round's slow request
        for "warm lanes 21.77 s" in the round's timing (31.10): it times nothing now."""
        import threading
        core, w = self.make()
        core._steps, core._step_at = {}, time.monotonic() - 20
        core._round_thread = threading.current_thread()
        other = threading.Thread(target=core._step, args=("warm lanes",))
        other.start()
        other.join()
        self.assertEqual(core._steps, {})
        core._step("counts")  # the round's own: the 20 s are its
        self.assertGreaterEqual(core._steps["counts"], 20)

    def test_lanes_are_made_by_one_thread_at_a_time(self):
        """The round, the read thread and a screen's request made the same lanes side by
        side, each twice as slow under the GIL (22.12: a phone's first round 43 s, 28 of
        them warming; two warms of 10 s at once). A lane is made once: who asks meanwhile
        waits and takes it; a warm asked during a warm is one more pass of that one, and
        returns when the lanes are made."""
        import threading
        core, w = self.make()
        core.connect().result()
        for i in range(5):
            w.add(status(f"05{i}", BOB, minute=i, text=f"p{i}"), home=True)
        core.poll_once()
        real = core._lane_entries
        made, inside, go = [], threading.Event(), threading.Event()

        def slow(name, make=True):
            if not make:
                return real(name, make=False)
            if real(name, make=False) is None:  # really made now, not taken
                made.append(name)
                if name == "home" and not go.is_set():
                    inside.set()
                    go.wait(5)
            return real(name, make=make)
        core._lane_cache.clear()
        core._unread_cache = {}
        got = {}
        with mock.patch.object(core, "_lane_entries", slow):
            first = threading.Thread(target=core._warm_lanes)
            first.start()
            self.assertTrue(inside.wait(5))
            second = threading.Thread(target=lambda: got.setdefault("w", core._warm_lanes()))
            asker = threading.Thread(target=lambda: got.setdefault("h",
                                                                   core.lane_entries("home")))
            second.start()
            asker.start()
            time.sleep(0.1)
            self.assertNotIn("w", got)  # waits for the warm going on…
            self.assertNotIn("h", got)  # …and for the lane being made
            go.set()
            for t in (first, second, asker):
                t.join(5)
                self.assertFalse(t.is_alive())
        self.assertEqual(made.count("home"), 1)  # once, not by each of the three
        self.assertEqual([e[1]["id"] for e in got["h"]][-1], "054")
        self.assertEqual(len(made), len(set(made)))  # no lane made twice

    def test_lists_in_my_order_are_not_changed_lists(self):
        """Lists moved by hand differ from the server's order: each refresh took them for
        changed and made every lane anew (22.12: 4–12 s a time on a phone)."""
        core, w = self.make()
        core.connect().result()
        a, b = (core.create_list(t).result()["id"] for t in ("A", "B"))
        core.move_list(b, -1)
        self.assertEqual([x["id"] for x in core.lists], [b, a])
        with mock.patch.object(core, "_apply_lists") as applied:
            core._refresh_lists()
            applied.assert_not_called()
            w.lists[b]["title"] = "renamed"
            core._refresh_lists()
            applied.assert_called_once()

    def test_events_out_of_sight_do_not_make_the_lanes(self):
        """A phone's app in the background: an event after a changed post made every lane
        anew for nobody (22.12: 12 s more in a background round); in sight it does."""
        import threading
        core, w = self.make()
        core.connect().result()
        core.poll_once()

        def event():
            core.store.status_version += 1
            t = threading.Thread(target=core._warm_if_changed)
            t.start()
            t.join(5)
        with mock.patch.object(core, "_warm_lanes") as warm:
            core._paused = True
            event()
            warm.assert_not_called()
            core._paused = False
            me, core.me = core.me, None  # connecting: who I am changes every lane
            event()
            warm.assert_not_called()
            core.me = me
            event()
            warm.assert_called_once()

    def _made(self, core):
        """The lanes made anew since the last look, by name."""
        before = getattr(self, "_lists_were", {})
        now = {x.name: core.lane_entries(x.name) for x in core.lanes if x.source}
        self._lists_were = now
        return {n for n, got in now.items() if before.get(n) is not got}

    def test_a_post_elsewhere_leaves_the_lanes_made(self):
        """Any one post changed made every lane anew — a page of the federated lane, a
        like counted (22.12: seconds each on a phone): now the lanes it is in, and those
        whose rules look at what stands over their posts, when that changed."""
        core, w = self.make()
        core.connect().result()
        w.add(status("010", BOB, "009", "X", minute=1), home=True)
        w.add(status("011", BOB, minute=2), home=True)
        core.poll_once()
        self._made(core)
        self.assertEqual(self._made(core), set())
        core.store.put_items("federated", [("500", status("500", NEWS, minute=3), "2099")])
        self.assertLessEqual(self._made(core), {"federated"})
        core.store.put_statuses([status("501", NEWS, minute=3)])  # in no lane
        self.assertEqual(self._made(core), set())
        liked = dict(core.store.get_status("011"), favourites_count=7)
        core.store.put_statuses([liked])
        made = self._made(core)
        self.assertIn("home", made)
        self.assertNotIn("mentions", made)
        got = dict(core.lane_entries("home"))
        self.assertEqual(got["011"]["favourites_count"], 7)
        core.store.put_statuses([status("009", NEWS, minute=0)])  # what 010 answers came
        self.assertIn("home", self._made(core))
        core.store.put_statuses([status("502", ME, "499", "X", minute=4)])  # I wrote in one
        self.assertIn("home", self._made(core))
        core.store.sub_checked("010", "2099", "2099", ["777"])  # a followed thread grew
        self.assertIn("home", self._made(core))
        core.store.sub_checked("010", "2099", "2099", ["777"])  # …and did not
        self.assertEqual(self._made(core), set())

    def test_a_lane_kept_is_the_lane_made_anew(self):
        """Whatever happens to the posts, a lane taken as made is what making it now
        gives, and so is its count (the keys leave out what a lane doesn't hang on:
        something forgotten there would show old posts, silently)."""
        import random
        rules = {"par": {"any": [{"source": "home", "parent": ["mine", "stranger"]}]},
                 "own": {"any": [{"source": "home", "kind": "self_thread"}]},
                 "talk": {"any": [{"source": "home", "me": ["in_my_thread",
                                                            "reply_to_comment"]}]},
                 "news": {"any": [{"source": "home", "state": ["subscribed", "liked",
                                                               "new_replies"]}]},
                 "threads": {"any": [{"source": "home"}], "view": "threads"},
                 "both": {"any": [{"source": ["home", "mentions"], "kind": "reply"}]}}
        core, w = self.make(lanes={"enabled": [*fakes.CLASSIC_LANES, *rules],
                                   "custom": [dict(r, name=n) for n, r in rules.items()]})
        core.connect().result()
        core.poll_once()
        self.assertLessEqual(set(rules), {x.name for x in core.lanes})
        store, people = core.store, [ME, BOB, NEWS]
        for seed in range(6):
            rnd = random.Random(seed)
            ids = [f"{seed}{n:03d}" for n in range(24)]
            for step in range(60):
                have = [i for i in ids if store.get_status(i)]
                what = rnd.choice(["post"] * 6 + ["count", "like", "read", "delete", "sub",
                                                  "unsub", "checked", "inline", "edit"])
                sid = rnd.choice(have or ids)
                st = store.get_status(sid)
                if what == "post":  # an answer may come before what it answers
                    up = rnd.choice([None, rnd.choice(ids), rnd.choice(ids)])
                    new = rnd.choice(ids)
                    if up == new or store.get_status(new):
                        continue
                    who = rnd.choice(people)
                    over = (store.get_status(up) or {}).get("account") if up else None
                    post = status(new, who, up, (over or rnd.choice(people))["id"] if up
                                  else None, minute=rnd.randrange(60))
                    src = rnd.choice(["home", "home", "mentions", "federated", "subs", None])
                    if src:
                        store.put_items(src, [(new, post, post["created_at"])])
                    else:
                        store.put_statuses([post])
                elif st is None:
                    continue
                elif what in ("count", "like", "edit"):
                    store.put_statuses([dict(st, **{
                        "count": {"favourites_count": rnd.randrange(9)},
                        "like": {"favourited": not st["favourited"]},
                        "edit": {"content": f"<p>{step}</p>"}}[what])])
                elif what == "read":
                    core.mark_read([sid])
                elif what == "delete":
                    store.delete_status(sid)
                elif what == "sub":
                    store.sub_add(sid, "2000", "2099", False, [sid])
                elif what == "unsub":
                    store.sub_remove(sid)
                elif what == "checked":
                    store.sub_checked(sid, "2099", "2099", [rnd.choice(ids)])
                elif what == "inline":
                    store.set_inline(sid, {"n": step})
                kept = {x.name: (core.lane_entries(x.name), core.unread_count(x.name))
                        for x in core.lanes if x.source}
                core._lane_cache.clear()
                core._unread_cache.clear()
                for name, (entries, n) in kept.items():
                    with self.subTest(seed=seed, step=step, what=what, lane=name):
                        self.assertEqual(entries, core.lane_entries(name))
                        self.assertEqual(n, core.unread_count(name))

    def test_what_fills_a_card_from_elsewhere_is_seen_in_a_kept_lane(self):
        """A thread's size (emoji and frames of other servers the same) learned: the lane
        stands as made, its cards are made anew."""
        from fedtail.core.view import View
        core, w = self.make()
        core.connect().result()
        w.add(status("010", BOB, minute=1), home=True)
        core.poll_once()
        view = View(core)
        raw = core.lane_entries("home")
        self.assertNotEqual(view.entries("home")[-1][1].counts.thread, 5)
        core.learn_thread_size("010", ["010"], 5)
        self.assertIs(core.lane_entries("home"), raw)
        self.assertEqual(view.entries("home")[-1][1].counts.thread, 5)

    def test_connecting_makes_the_lanes_once(self):
        """An event amid connecting ("unsupported") made every lane, undone at once by the
        lists (22.12: 3 s of a phone's start): made once, when all is known."""
        core, w = self.make()
        core.connect().result()
        for i in range(3):
            w.add(status(f"06{i}", BOB, minute=i, text=f"p{i}"), home=True)
        core.poll_once()
        core.me = None
        warmed, real = [], core._warm_lanes

        def warm():
            warmed.append((core.me is not None, core._lists_version))
            real()

        def languages():  # amid it: the posts changed, and an event
            core.store.status_version += 1
            core.emit("unsupported", "x")
        with mock.patch.object(core, "_warm_lanes", warm), \
                mock.patch.object(core, "load_translation_languages", languages):
            core.connect().result()
        self.assertEqual(warmed, [(True, core._lists_version)])
        self.assertFalse(core._connecting)

    def test_the_report_says_which_posts_are_unread(self):
        """Two devices' counts that differ are compared post by post: the bug report has
        each lane's unread ids (ids only, never words) — 31.10, the phone 37, the desktop
        33, and no way to tell which posts."""
        import tarfile

        from fedtail import diag
        core, w = self.make()
        core.connect().result()
        w.add(status("030", BOB, minute=30, text="secret words"), home=True)
        core.poll_once()
        out = diag.bug_report(core.paths, self.tmp, core.cfg)
        with tarfile.open(out) as tar:
            text = tar.extractfile("unread.txt").read().decode()
        self.assertIn("030", text)
        self.assertIn("home", text)
        self.assertNotIn("secret words", text)

    def test_login_outlives_the_app(self):
        """A phone kills the app while the browser is out: the code that comes back to
        the app started anew still finds the login begun (login.json), within the hour."""
        from fedtail.core.app import Core
        core, w = self.make()
        auth.forget(core.paths.auth_file)
        core.auth = None
        with self.assertRaises(ValueError):  # nothing begun yet: said, not a TypeError
            core.finish_login("good").result()
        core.begin_login("example.test").result()
        self.assertTrue(core.paths.login_file.exists())
        again = Core(core.cfg, core.paths, api_class=FakeApi)
        self.addCleanup(again.shutdown)
        again.finish_login("good").result()
        self.assertEqual(auth.load(core.paths.auth_file)["acct"], "mira")
        self.assertFalse(core.paths.login_file.exists())  # done: its secret goes
        core.begin_login("example.test").result()
        # the same with an app's address: what guards it outlives the run too
        url = core.begin_login("example.test", redirect="fedtail://oauth").result()
        state = url.split("&state=")[1]
        self.assertGreater(len(state), 20)
        third = Core(core.cfg, core.paths, api_class=FakeApi)
        self.addCleanup(third.shutdown)
        with self.assertRaises(ValueError):
            third.finish_login("good", state="").result()
        third.finish_login("good", state=state).result()  # (the fake checks PKCE)
        self.assertNotIn(state, core.begin_login("example.test",
                                                 redirect="fedtail://oauth").result())
        data = json.loads(core.paths.login_file.read_text("utf-8"))
        auth.save(core.paths.login_file, dict(data, at=data["at"] - 7200))
        stale = Core(core.cfg, core.paths, api_class=FakeApi)
        self.addCleanup(stale.shutdown)
        with self.assertRaises(ValueError):  # two hours on: begin anew
            stale.finish_login("good").result()

    def test_login_to_no_server_says_so(self):
        """A typo's domain answers, but not as a server: said in words, not "HTTP 404"."""
        core, w = self.make()
        with mock.patch.object(FakeApi, "register_app",
                               side_effect=ApiError(404, "Not Found")):
            with self.assertRaises(ValueError) as e:
                core.begin_login("exampel.test").result()
        self.assertIn("exampel.test", str(e.exception))
        with mock.patch.object(FakeApi, "register_app",
                               side_effect=ApiError(422, "redirect_uri invalid")):
            with self.assertRaises(ApiError):  # the app refused: the phone tries a code
                core.begin_login("example.test").result()

    def test_login_anew_keeps_to_this_account(self):
        from fedtail.core.app import OtherAccount
        core, w = self.make()
        auth.save(core.paths.auth_file, dict(auth.load(core.paths.auth_file), token="old",
                                             acct="mira"))
        core.auth = before = auth.load(core.paths.auth_file)
        core.begin_login("example.test").result()
        with self.assertRaises(OtherAccount) as e:  # another account: refused, nothing saved
            core.finish_login("good", expect=("https://example.test", "someone")).result()
        self.assertTrue(str(e.exception).startswith(OtherAccount.PREFIX))
        self.assertIn("@mira", str(e.exception))
        self.assertEqual(auth.load(core.paths.auth_file), before)
        self.assertEqual(w.revoked, [])  # refused: the old one stays and stays good
        core.finish_login("good", expect=("https://example.test/", "mira")).result()
        self.assertEqual(auth.load(core.paths.auth_file)["token"], "tok")
        self.assertEqual(w.revoked, ["old"])  # the new one in: the old one let go

    def test_login_anew_while_connected_goes_on_with_the_new_token(self):
        """The phone's second login (02.11) revoked the first token while the connected
        core kept asking with it: 401 "token not supplied" to everything after."""
        core, w = self.make()
        auth.save(core.paths.auth_file, dict(auth.load(core.paths.auth_file), token="old",
                                             acct="mira"))
        core.auth = auth.load(core.paths.auth_file)
        core.connect().result()
        self.assertEqual(core.api.token, "old")
        core.begin_login("example.test").result()
        core.finish_login("good").result()
        self.assertEqual(w.revoked, ["old"])
        self.assertEqual(core.api.token, "tok")

    def test_a_server_coming_back_is_no_lost_token(self):
        """09.11: "fedtail thinks the server logged it out after the server was down for
        a moment". One 401 / 403 is asked again ("who am I?", Core.token_refused): a lane
        of its own refused, or the server still coming up, is no lost token — the round
        goes on, nothing is said, nothing revoked."""
        core, w = self.make()
        core.connect().result()
        for status_ in (401, 403):  # a lane's own refusal: "who am I?" answers
            def refused(code=status_, **kw):
                raise ApiError(code, "a list gone")
            core.sources["home"].fetch = refused
            core.poll_once()
        self.assertFalse(any(e[0] == "auth_failed" for e in self.events))
        answers = [ApiError(401, "booting"), ConnectionError("down")]  # coming back up

        def flaky():
            raise answers.pop(0) if answers else AssertionError("asked too often")
        core.api.me = flaky
        core.poll_once()
        self.assertFalse(any(e[0] == "auth_failed" for e in self.events))
        self.assertEqual(w.revoked, [])

    def test_connect_asks_again_before_logging_out(self):
        """Connecting, a 401 that doesn't last is the server, not the token: said as a
        server that isn't answering (the windows try again in 20 s); a 401 every time
        asked — the token refused, and the window's logout leaves it unrevoked."""
        core, w = self.make()
        calls = []
        orig = core.api_class

        class Flaky(orig):
            def me(self):
                calls.append(1)
                if len(calls) == 1:
                    raise ApiError(401, "booting")
                if len(calls) == 2:
                    raise ConnectionError("still down")
                return super().me()
        core.api_class = Flaky
        with self.assertRaises(ConnectionError) as e:
            core.connect().result()
        self.assertNotIn("HTTP 40", str(e.exception))
        core.api_class = orig
        w.fail_auth = True
        with self.assertRaises(ApiError) as e:
            core.connect().result()
        self.assertIn("HTTP 401", str(e.exception))
        self.assertTrue(core.token_refused(core.api_class("https://example.test", "t")))
        core.logout(revoke=False)
        self.assertEqual(w.revoked, [])
        self.assertIsNone(core.auth)

    def test_auth_failure_event(self):
        core, w = self.make()
        core.connect().result()
        w.fail_auth = True
        w.home = None  # home() will blow up; make it an auth error instead

        def boom(**kw):
            raise ApiError(401, "expired")
        core.sources["home"].fetch = boom
        core.poll_once()
        self.assertTrue(any(e[0] == "auth_failed" for e in self.events))


if __name__ == "__main__":
    unittest.main()


class ConversationsTest(unittest.TestCase):
    def test_grouped_by_thread_at_the_newest(self):
        from fedtail.core.threads import conversations
        root = status("1", BOB, minute=1)
        a = status("2", ME, "1", "B", minute=2)
        other = status("3", NEWS, minute=3)
        b = status("4", BOB, "2", "ME", minute=4)
        known = {s["id"]: s for s in (root, a, other, b)}
        got = conversations([("2", a), ("3", other), ("4", b)], known.get, {"4"})
        self.assertEqual([g["key"] for g in got], ["3", "1"])  # the thread moved down
        thread = got[1]
        self.assertEqual(thread["top"]["id"], "1")  # its root, though not in the lane
        self.assertEqual([m["id"] for m in thread["members"]], ["2", "4"])
        self.assertEqual((thread["unread"], thread["last"]["id"]), (1, "4"))


class SubsPaceTest(unittest.TestCase):
    """Followed threads don't spend the server's limit (the night of 22.10)."""

    def test_a_quiet_thread_is_asked_less_often(self):
        from datetime import UTC, datetime, timedelta

        from fedtail.core import subs
        now = datetime(2026, 10, 22, 12, tzinfo=UTC)

        def ago(**kw):
            return (now - timedelta(**kw)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        self.assertEqual(subs.every(ago(minutes=10), now, 5), timedelta(minutes=5))
        self.assertEqual(subs.every(ago(hours=2), now, 5), timedelta(minutes=15))
        self.assertEqual(subs.every(ago(hours=30), now, 5), timedelta(minutes=60))
        self.assertEqual(subs.every(ago(days=5), now, 5), timedelta(minutes=180))
        self.assertEqual(subs.every("nonsense", now, 5), timedelta(minutes=5))

    def test_threads_take_a_quarter_of_what_is_left(self):
        from fedtail.core import subs
        from fedtail.protocols.base import Budget

        class Api:
            budget = Budget()
        api = Api()
        self.assertEqual(subs.budget_share(api, 30, now=1000), 30)  # the server says nothing
        api.budget = Budget(300, 280, 2000)
        self.assertEqual(subs.budget_share(api, 30, now=1000), 30)
        api.budget = Budget(300, 40, 2000)
        self.assertEqual(subs.budget_share(api, 30, now=1000), 10)
        api.budget = Budget(300, 3, 2000)
        self.assertEqual(subs.budget_share(api, 30, now=1000), 0)
        self.assertEqual(subs.budget_share(api, 30, now=3000), 30)  # a new window


class _PathView:
    """What settings.model asks of a view: where the config is (nowhere here)."""
    from pathlib import Path as _P
    paths = type("P", (), {"config_file": _P("/nowhere/config.toml")})()
    cfg = None

    def lane_title(self, name):
        return None



class ReadOnceTest(TmpDir):
    """A post read once is read everywhere: as a boost in one lane, as itself or as
    someone else's boost in another — each was read by its own id, and the same post
    stood unread in the next lane or interface (29.10)."""

    def test_a_boost_and_its_post(self):
        from . import test_cli
        from .fakes import BOB, NEWS, status
        core, w = test_cli.CliTest.make(self)
        p = status("100", NEWS, minute=1, text="original", vis="public")
        a = dict(status("200", BOB, minute=2, vis="public"), reblog=p)
        b = dict(status("300", BOB, minute=3, vis="public"), reblog=p)
        core.connect().result()
        core.store.put_statuses([p, a, b])
        entries = [(None, s) for s in (p, a, b)]
        self.assertEqual(core.unread_ids(entries), {"100", "200", "300"})
        core.mark_read(["200"])  # read as Bob's boost
        self.assertEqual(core.unread_ids(entries), set())  # the post, and any boost of it
        self.assertTrue(core.store.read_set(["100"]))

    def test_a_post_read_takes_the_mark_off_its_boost_in_the_next_lane(self):
        # read as itself in Home, the post stood boosted in another lane with its unread
        # mark: the cards go by their own ids, and read_changed named the post alone
        # (20.12) — the count was right, the card not
        from . import test_cli
        from .fakes import BOB, NEWS, status
        core, w = test_cli.CliTest.make(self)
        core.connect().result()
        p = status("110", NEWS, minute=1, text="original", vis="public")
        b = dict(status("210", BOB, minute=2, vis="public"), reblog=p)
        p2 = status("111", NEWS, minute=3, vis="public")
        b2 = dict(status("211", BOB, minute=4, vis="public"), reblog=p2)
        core.store.put_statuses([p, b, p2, b2])
        # a lane as made: the boosts stand there, their posts elsewhere
        core._lane_cache["bots"] = (None, [(None, b), (None, b2)])
        heard = []
        core.events.on("read_changed", lambda _n, ids: heard.append(list(ids)))
        core.mark_read(["110"])
        self.assertEqual(heard[-1], ["110", "210"])  # the boost's card loses its mark too
        self.assertEqual(core.unread_ids([(None, b)]), set())
        # …and a mark from another device: the same (the lane as made again: the mark
        # above had the lanes worked out anew in the background)
        from fedtail.core.sync.engine import Sync
        core.reads.submit(lambda: None).result()
        core._lane_cache["bots"] = (None, [(None, b), (None, b2)])
        Sync.apply(type("S", (), {"store": core.store, "core": core, "what": {"read"},
                                  "device": "me", "_met": lambda *a, **k: None})(),
                   {"d": "other", "ops": [{"r": ["111"]}]})
        self.assertEqual(heard[-1], ["111", "211"])
