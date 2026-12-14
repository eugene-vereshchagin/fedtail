"""Free lanes, first version (core/custom.py): [[lanes.custom]] read from the config, fed from
the real sources after each poll, filled anew from the store when a rule is new or changed,
shown like any other lane (title, sidebar section, counts)."""

import json
import tempfile
import unittest
from pathlib import Path

from fedtail import i18n
from fedtail.core import auth, config, custom, lanes, paths
from fedtail.core.app import Core
from fedtail.core.atoms import Rule, World

from . import fakes
from .fakes import BOB, ME, NEWS, FakeApi, status

LOCAL = fakes.acct("L", "lena")


def _own(loaded):
    """custom.load gives every lane of rules (the set's too): the config's own one and the
    warnings."""
    from fedtail.core import presets
    rules, warnings = loaded
    theirs = {x["name"] for x in presets.lanes_of("fedtail") + presets.extra()}
    return next(c for c in rules if c.name not in theirs), warnings  # my server's: no @host

FEED = {"name": "feed", "title": "Лента", "any": [
    {"author": "local", "kind": "post"}, {"me": "reply"}, {"author": "me"}]}


class LoadTest(unittest.TestCase):
    def test_load_and_sources(self):
        cfg, warnings = config.validate({"lanes": {"custom": [FEED]}})
        self.assertEqual(warnings, [])
        c = next(c for c in custom.load(cfg)[0] if c.name == "feed")
        self.assertEqual((c.name, c.title, c.stream, c.routed), ("feed", "Лента", "custom:feed",
                                                                 True))
        self.assertEqual(c.feeds, {"local", "mentions", "mine"})
        lane = c.lane()
        self.assertEqual((lane.source, lane.feeds, lane.lazy), ("custom:feed",
                         ("local", "mentions", "mine"), False))
        names = [x.name for x in lanes.enabled(cfg)]
        self.assertIn("feed", names)
        personal = dict(lanes.grouped(lanes.enabled(cfg)))["personal"]
        self.assertEqual(personal[-2:], ["feed", "unsorted"])  # at the end of Personal
        self.assertNotIn("custom", dict(lanes.grouped(lanes.enabled(cfg))))
        self.assertIn("local", lanes.sources_needed(lanes.enabled(cfg)))
        self.assertNotIn("custom:feed", lanes.sources_needed(lanes.enabled(cfg)))

    def test_no_custom_no_section(self):
        cfg, _ = config.validate({})
        self.assertNotIn("custom", [g for g, _n in lanes.grouped(lanes.enabled(cfg))])

    def test_warnings(self):
        cfg, warnings = config.validate({"lanes": {"custom": [
            {"name": "a", "any": [{"me": "replys"}]},
            {"name": "a", "any": [{"author": "me"}]},
            {"any": [{"author": "me"}]},
            {"name": "far", "any": [{"source": "context"}]},
        ]}})
        text = "\n".join(warnings)
        self.assertIn("lanes.custom[0] a: me: unknown value 'replys'", text)
        self.assertIn("lanes.custom[1] a: the name is taken", text)
        self.assertIn("lanes.custom[2] ?: a lane needs a name", text)
        self.assertIn("sources not in this version: context", text)
        own = {"a", "far"} & {c.name for c in custom.load(cfg)[0]}
        self.assertEqual(own, {"a", "far"})
        with self.assertRaises(config.ConfigError):
            config.validate({"lanes": {"custom": {"name": "x"}}})

    def test_infer_sources(self):
        def feeds(**cond):
            return custom.infer_sources(Rule.parse({"name": "x", "any": [cond]}).any[0])
        self.assertEqual(feeds(source=["home", "list:3"]), {"home", "list:3"})
        self.assertEqual(feeds(me="mention"), {"mentions"})
        self.assertEqual(feeds(me="in_my_thread"), {"subs", "home"})  # followed or not (§10, 30.10)
        self.assertEqual(feeds(author="me"), {"mine"})
        self.assertEqual(feeds(author="local"), {"local"})
        self.assertEqual(feeds(state="bookmarked"), {"bookmarks"})
        self.assertEqual(feeds(state="liked"), {"favourites"})
        self.assertEqual(feeds(kind="post"), {"home"})
        rule = Rule.parse({"name": "x", "source": "federated", "any": [{"author": "me"}]})
        self.assertEqual(custom.Custom(rule).feeds, {"federated"})

    def test_is_custom(self):
        self.assertTrue(custom.is_custom("custom:x"))
        self.assertFalse(custom.is_custom("home"))
        self.assertFalse(custom.is_custom(None))

    def test_takes(self):
        c = custom.Custom(Rule.parse(FEED))
        w = World(me_id="ME", my_host="example.test")
        self.assertTrue(c.takes(status("1", ME), w, "mine"))
        self.assertTrue(c.takes(status("2", LOCAL), w, "local"))
        self.assertFalse(c.takes(status("3", BOB), w, "home"))


class FreeBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def make(self, rules):
        FakeApi.world = fakes.World()
        cfg, _ = config.validate({"feed": {"first_run_mark_read": False, "page_size": 10},
                                  "lanes": {"custom": rules}})
        p = paths.resolve("t", config=str(self.tmp / "c.toml"), data=str(self.tmp / "d"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        core = Core(cfg, p, api_class=FakeApi)
        core._origin_json = lambda url: None
        self.events = []
        core.events.on("*", lambda n, pl: self.events.append((n, pl)))
        self.addCleanup(core.shutdown)
        return core, FakeApi.world

    def ids(self, core, name="feed"):
        return [st["id"] for _i, st in core.lane_entries(name)]


class CoreFreeLaneTest(FreeBase):

    def test_fed_from_several_sources(self):
        core, w = self.make([FEED])
        w.add(status("001", BOB, minute=1), home=True)                 # far away: no
        w.local.append(w.add(status("002", LOCAL, minute=2)))          # my server's post
        w.local.append(w.add(status("003", LOCAL, reply_to="x", reply_acc="Z", minute=3)))
        w.add(status("004", BOB, reply_to="999", reply_acc="ME", minute=4), mention=True)
        w.add(status("005", ME, minute=5), home=True)                   # mine
        core.connect().result()
        core.poll_once()
        self.assertEqual(self.ids(core), ["002", "004", "005"])
        self.assertEqual(core.lane_title("feed"), "Лента")
        self.assertEqual(core.lane_title("gone"), "gone")  # no such lane: its name
        from fedtail.core import presets
        self.assertEqual(core.lane_title("home"), presets.title("home"))  # the sets' word
        self.assertIn(core.lane_title("home"), ("Home", "Лента"))
        self.assertTrue(any(n == "lanes_updated" and "feed" in pl
                            for n, pl in self.events))
        # the next round: only what's new goes through the rules
        w.local.append(w.add(status("006", LOCAL, minute=6)))
        w.add(status("007", NEWS, minute=7), home=True)
        core.poll_once()
        self.assertEqual(self.ids(core), ["002", "004", "005", "006"])
        self.assertTrue(any(n == "lanes_updated" and pl.get("feed") for n, pl
                            in self.events))
        self.assertGreaterEqual(core.unread_count("feed"), 3)

    def test_two_lanes_their_own_feeds(self):
        core, w = self.make([FEED, {"name": "botz", "source": "home",
                                     "any": [{"author": "bot"}]}])
        w.add(status("005", ME, minute=5), home=True)
        w.add(status("007", NEWS, minute=7), home=True)
        core.connect().result()
        core.poll_once()
        self.assertEqual(self.ids(core), ["005"])
        self.assertEqual(self.ids(core, "botz"), ["007"])
        w.add(status("008", NEWS, minute=8), home=True)
        w.add(status("009", ME, minute=9), home=True)
        core.poll_once()
        self.assertEqual(self.ids(core, "botz"), ["007", "008"])
        self.assertEqual(self.ids(core), ["005", "009"])

    def test_a_round_cut_short_hands_its_posts_on(self):
        """A source stored its new posts, the next one failed (the network gone): the
        round stopped before sorting them; the next round sorts them still (21.11: the
        free lane never got them — stored, no source brought them again)."""
        import requests
        core, w = self.make([{"name": "botz", "source": ["home", "mentions"],
                              "any": [{"author": "bot"}]}])
        core.connect().result()
        core.poll_once()
        w.add(status("007", NEWS, minute=7), home=True)
        src = core.sources["mentions"]
        real = src.fetch

        def down(*_a, **_k):
            raise requests.ConnectionError("gone")
        src.fetch = down
        from fedtail.core.poll import Offline
        with self.assertRaises(Offline):
            core.poll_once()
        self.assertIsNotNone(core.store.get_status("007"))  # stored already
        src.fetch = real
        self.events.clear()
        core.poll_once()
        self.assertEqual(self.ids(core, "botz"), ["007"])
        self.assertTrue(any(n == "lanes_updated" and pl.get("botz") for n, pl in self.events))
        self.events.clear()
        core.poll_once()  # handed on once, not every round
        self.assertFalse(any(n == "lanes_updated" and pl.get("botz") for n, pl in self.events))

    def test_a_late_post_deep_in_a_busy_lane_is_sorted(self):
        """A post come late sits far below the newest: it's sorted all the same (the
        newest "how many + 50" missed it)."""
        core, w = self.make([{"name": "botz", "source": ["home", "mentions"],
                              "any": [{"author": "bot"}]}])
        core.cfg["feed"]["page_size"] = 40

        def post(n, who=BOB):
            st = status(str(10000 + n), who)
            st["created_at"] = f"2099-10-14T{10 + n // 60:02d}:{n % 60:02d}:00.000Z"
            w.add(st, home=True)
        core.connect().result()
        for batch in range(5):  # Home fills up round by round, as it does
            for n in range(batch * 80, batch * 80 + 80, 2):
                post(n)
            core.poll_once()
        post(81, NEWS)  # written long ago, delivered only now: ~160 posts down
        core._late_checked["home"] -= 3600
        self.events.clear()
        core.poll_once()
        self.assertIsNotNone(core.store.get_status("10081"))
        self.assertTrue(any(n == "lanes_updated" and pl.get("botz") for n, pl in self.events))
        self.assertEqual(self.ids(core, "botz"), ["10081"])

    def test_filled_anew_when_the_rule_changes(self):
        core, w = self.make([FEED])
        w.local.append(w.add(status("002", LOCAL, minute=2)))
        w.add(status("005", ME, minute=5), home=True)
        core.connect().result()
        core.poll_once()
        self.assertEqual(self.ids(core), ["002", "005"])
        c = next(c for c in core.customs if c.name == "feed")
        self.assertFalse(custom.stale(core.store, c))
        # another rule under the same name: what's stored is sorted again, nothing fetched
        core.cfg["lanes"]["custom"] = [{"name": "feed", "source": ["mine", "mentions"],
                                        "any": [{"author": "me"}]}]
        core._apply_lists(core.lists, core.list_members)
        self.assertTrue(custom.stale(core.store, next(c for c in core.customs
                                                      if c.name == "feed")))
        core.poll_once()
        self.assertEqual(self.ids(core), ["005"])

    def test_following_known_for_atoms(self):
        core, w = self.make([{"name": "f", "source": "home", "any": [{"author": "followed"}]}])
        w.following = {"B"}
        w.followed_tags = {"грузия"}
        w.add(status("001", BOB, minute=1), home=True)
        w.add(status("002", NEWS, minute=2), home=True)
        core.connect().result()
        core.poll_once()
        self.assertEqual(self.ids(core, "f"), ["001"])
        self.assertEqual(core._followed_tag_names, {"грузия"})
        kept = core.store.kv_get("custom_following")
        self.assertEqual((kept["ids"], kept["tags"]), (["B"], ["грузия"]))
        # a new run reads it back and doesn't ask again within the hours
        core._following = None
        calls = len(w.calls)
        core._refresh_following()
        self.assertEqual(core._following, {"B"})
        self.assertEqual(len(w.calls), calls)

    def test_following_failure_keeps_the_old(self):
        core, w = self.make([{"name": "f", "any": [{"author": "followed"}]}])
        core.connect().result()
        core._following, core._following_at = {"B"}, 0.0

        def broken(*a, **kw):
            raise RuntimeError("down")
        core.api.following = broken
        core._refresh_following()
        self.assertEqual(core._following, {"B"})

    def test_following_pages(self):
        core, w = self.make([{"name": "f", "any": [{"author": "followed"}]}])
        core.connect().result()
        pages = iter([([{"id": "1"}], "m1"), ([{"id": "2"}], None)])
        core.api.following = lambda me, max_id=None: next(pages)
        core._following_at = 0.0
        core._refresh_following()
        self.assertEqual(core._following, {"1", "2"})

    def test_world(self):
        core, w = self.make([FEED])
        w.add(status("001", ME, minute=1), home=True)
        core.connect().result()
        core.poll_once()
        world = core._world()
        self.assertEqual((world.me_id, world.my_host), ("ME", "example.test"))
        self.assertNotIn("zzz", world.read)
        core.store.mark_read(["001"])
        self.assertIn("001", world.read)
        self.assertEqual(world.parents.get("001")["id"], "001")
        self.assertIsNone(world.parents.get("nope"))
        core.store.mark_missing("gone")
        self.assertEqual(world.parents.get("gone"), "missing")

    def test_no_customs_no_work(self):
        core, w = self.make([])
        core.connect().result()
        self.assertEqual(core._route_custom({"home": ["1"]}), {})

    def test_browse_lane_fetches_its_feeds_only_while_open(self):
        core, w = self.make([{"name": "b", "read": "browse", "source": "federated",
                              "any": [{"kind": "post"}]}])
        self.assertTrue(core.lane_by_name["b"].lazy)
        w.local.append(w.add(status("002", LOCAL, minute=2)))
        core.connect().result()
        core.poll_once()
        self.assertEqual(self.ids(core, "b"), [])  # closed: federated not fetched
        core.set_active_lane("b")
        core.poll_once()
        self.assertEqual(self.ids(core, "b"), ["002"])

    def test_read_through_lane_catches_local_up(self):
        core, w = self.make([{"name": "l", "source": "local", "any": [{"kind": "post"}]}])
        w.local.append(w.add(status("002", LOCAL, minute=2)))
        core.connect().result()
        core.poll_once()  # Local is a browse lane, closed; the free lane still needs it
        self.assertEqual(self.ids(core, "l"), ["002"])


if __name__ == "__main__":
    unittest.main()


class WebShowsFreeLanesTest(FreeBase):
    """The interfaces need nothing new: a free lane is a lane (the web page as the witness —
    it runs without a toolkit)."""

    def test_sidebar_and_lane(self):
        from fedtail import i18n
        from fedtail.frontends.web import server as web
        i18n.setup("en")
        self.addCleanup(i18n.setup, "ru")
        core, w = self.make([FEED])
        w.add(status("005", ME, minute=5), home=True)
        core.connect().result()
        core.poll_once()
        rows = web.Web(core, "KEY").lanes()
        first = next(x for x in rows if x["name"] == "feed")
        self.assertEqual((first["title"], first["section"], first["tip"]),
                         ("Лента", "personal", ""))
        got = web.Web(core, "KEY").lane("feed")
        self.assertIn("005", json.dumps(got, default=str))


class ConfigToolsWithTablesTest(unittest.TestCase):
    """--update-config, --rebuild-config and the settings page with [[lanes.custom]] (and
    [[lanes.tag_groups]]) in the file: a section's options stay in the section, before its
    sub-tables — never inside the last one, where TOML would read them as its keys."""

    USER = """[lanes]
enabled = ["home", "local"]

[[lanes.custom]]
name = "feed"
any = [{ author = "me" }]

[[lanes.tag_groups]]
name = "Georgia"
any = ["грузия"]

[ui]
theme = "point"
"""

    def test_mentioned_and_missing(self):
        from fedtail.core import config_update as u
        have = u.mentioned(self.USER)
        self.assertIn("custom", have["lanes"])
        self.assertIn("tag_groups", have["lanes"])
        self.assertEqual(have["lanes.custom"], {"name", "any"})
        missing = u.missing(self.USER, config.example_text("en"))
        self.assertNotIn("lanes.custom", missing)
        self.assertIn("lanes.preset", missing)

    def test_update_keeps_tables_whole(self):
        import tomllib

        from fedtail.core import config_update as u
        for lang in ("ru", "en"):
            out = u.update(self.USER, config.example_text(lang))
            out = out if isinstance(out, str) else out[0]
            d = tomllib.loads(out)
            self.assertEqual(d["lanes"]["custom"], [{"name": "feed", "any": [{"author": "me"}]}])
            self.assertEqual(d["lanes"]["tag_groups"], [{"name": "Georgia", "any": ["грузия"]}])
            self.assertEqual(d["lanes"]["preset"], "fedtail")
            self.assertEqual(d["ui"]["theme"], "point")
            config.validate(d)

    def test_rebuild_writes_tables_as_tables(self):
        import tomllib

        from fedtail.core import config_update as u
        out = u.rebuild(self.USER, config.example_text("en"))
        out = out if isinstance(out, str) else out[0]
        self.assertIn("\n[[lanes.custom]]\nname = \"feed\"\n", out)
        self.assertIn("#custom = []  # → [[lanes.custom]]", out)
        d = tomllib.loads(out)
        self.assertEqual(d["lanes"]["custom"][0]["name"], "feed")
        self.assertEqual(d["lanes"]["enabled"], ["home", "local"])
        empty = u.rebuild("[lanes]\ncustom = []\n", config.example_text("en"))
        empty = empty if isinstance(empty, str) else empty[0]
        self.assertEqual(tomllib.loads(empty)["lanes"]["custom"], [])

    def test_settings_page_writes_into_the_section(self):
        import tomllib

        from fedtail.core import config_edit as e
        for key, value in (("mentions_all", True), ("enabled", ["home"])):
            out = e.set_value(self.USER, "lanes", key, value)
            d = tomllib.loads(out)
            self.assertEqual(d["lanes"][key], value)
            self.assertNotIn(key, d["lanes"]["custom"][0])
            self.assertNotIn(key, d["lanes"]["tag_groups"][0])


CHIPPED = {"name": "feed", "title": "Лента", "any": [
    {"source": "home", "kind": "post"},
    {"source": "home", "kind": "reply", "switch": "Комменты", "shown": False},
    {"author": "me", "switch": "Моё"}]}


class ChipsTest(FreeBase):
    """Quick filters of a free lane: `switch` makes a condition one, `shown = false` keeps
    it out of the main view (and of the counts and the news) until its chip is on."""

    def setup_lane(self):
        core, w = self.make([CHIPPED])
        w.add(status("001", BOB, minute=1), home=True)
        w.add(status("002", BOB, reply_to="001", reply_acc="B", minute=2), home=True)
        w.add(status("003", ME, minute=3), home=True)
        core.connect().result()
        core.poll_once()
        return core, w

    def test_chips_of_the_rule(self):
        c, _w = _own(custom.load(config.validate({"lanes": {"custom": [CHIPPED]}})[0]))
        self.assertEqual(c.chips(), (("main", ""), ("chip:1", "Комменты"), ("chip:2", "Моё")))
        self.assertEqual(c.default_filter(), "main")
        plain, _w = _own(custom.load(config.validate({"lanes": {"custom": [FEED]}})[0]))
        self.assertEqual((plain.chips(), plain.default_filter()), ((), "all"))
        self.assertEqual(plain.lane().chips, ())

    def test_main_all_and_one_chip(self):
        core, w = self.setup_lane()
        name = "feed"
        self.assertEqual(core.lane_filter(name), "main")
        self.assertEqual(self.ids(core), ["001", "003"])       # the comment hidden
        core.set_lane_filter(name, "all")
        self.assertEqual(self.ids(core), ["001", "002", "003"])
        core.set_lane_filter(name, "chip:1")
        self.assertEqual(self.ids(core), ["002"])
        core.set_lane_filter(name, "chip:2")
        self.assertEqual(self.ids(core), ["003"])
        core.set_lane_filter(name, "chip:9")                   # gone from the rule
        self.assertEqual(core.lane_filter(name), "main")
        self.assertEqual(core.lane_filter("home"), "all")

    def test_hidden_counted_and_news_by_default(self):
        """feed.count_filtered (on): what the quick filter hides is news all the same —
        in the lane's number and notified (08.11: a lane filtered and forgotten)."""
        core, w = self.setup_lane()
        name = "feed"
        self.assertEqual(core.unread_count(name), 2)  # 001 and the comment 002, hidden
        self.assertEqual(core.filter_hidden_unread(name), ["002"])
        self.events.clear()
        core.cfg["notify"]["lanes"] = ["all"]
        w.add(status("004", BOB, reply_to="001", reply_acc="B", minute=4), home=True)
        core.poll_once()
        news = [st["id"] for n, pl in self.events if n == "notify" for _lane, st in pl]
        self.assertEqual(news, ["004"])  # notified (once a post: by Home, its first lane)
        self.assertEqual(core.unread_count(name), 3)
        self.assertEqual(core.filter_hidden_unread(name), ["004", "002"])

    def test_count_filtered_flipped_after_a_count_counts_anew(self):
        """A count cached with the switch on is not kept once it is off (a slow CI's
        background count came first and the lane said 2 where 1 was meant)."""
        core, _w = self.setup_lane()
        self.assertEqual(core.unread_count("feed"), 2)
        core.cfg["feed"]["count_filtered"] = False
        self.assertEqual(core.unread_count("feed"), 1)

    def test_hidden_not_counted_nor_news(self):
        core, w = self.setup_lane()
        core.cfg["feed"]["count_filtered"] = False
        name = "feed"
        self.assertEqual(core.unread_count(name), 1)  # 001 (003 is mine: read)
        self.events.clear()
        core.cfg["notify"]["lanes"] = ["all"]
        w.add(status("004", BOB, reply_to="001", reply_acc="B", minute=4), home=True)
        core.poll_once()
        news = [st for n, pl in self.events if n == "notify" for lane, st in pl
                if lane == name]
        self.assertEqual(news, [])
        self.assertEqual(core.unread_count(name), 1)
        core.set_lane_filter(name, "chip:1")
        self.assertEqual(self.ids(core), ["002", "004"])

    def test_shows_odd_keys(self):
        c, _w = _own(custom.load(config.validate({"lanes": {"custom": [CHIPPED]}})[0]))
        w = World(me_id="ME")
        st = status("1", BOB)
        self.assertTrue(c.shows(st, w, "all"))
        self.assertTrue(c.shows(st, w, ""))
        self.assertTrue(c.shows(st, w, "chip:x"))
        self.assertTrue(c.shows(st, w, "whatever"))

    def test_lane_model_offers_them(self):
        from fedtail import i18n
        from fedtail.core.view import View
        from fedtail.frontends.common.lane import LaneModel
        i18n.setup("ru")
        core, w = self.setup_lane()
        m = LaneModel(View(core), "feed")
        # a lane of posts like Home: "posts only" too — by its rule, as Home has it
        self.assertEqual(m.filters, ["main", "all", "posts", "chip:1", "chip:2", "unread"])
        self.assertEqual(m.filter_words("main")[0], "Основное")
        self.assertEqual(m.filter_words("chip:1")[0], "Комменты")
        self.assertIn("Комменты", m.filter_words("chip:1")[1])
        self.assertEqual(m.filter_words("all")[0], i18n._("show_all"))
        self.assertEqual(m.current_filter(), "main")
        m.set_filter("chip:2")
        self.assertEqual(m.current_filter(), "chip:2")
        m.set_filter("unread")
        self.assertEqual((m.current_filter(), core.lane_filter("feed")),
                         ("unread", "all"))
        m.set_filter("all")
        self.assertEqual(m.current_filter(), "all")
        plain = LaneModel(View(core), "home")
        self.assertEqual(plain.filters, ["all", "posts", "chip:1", "chip:2", "chip:3", "unread"])

    def test_web_gives_the_words(self):
        from fedtail import i18n
        from fedtail.frontends.web import server as web
        i18n.setup("en")
        self.addCleanup(i18n.setup, "ru")
        core, w = self.setup_lane()
        got = web.Web(core, "KEY").lane("feed")
        self.assertEqual([f[:2] for f in got["filters"]],
                         [["main", "Main"], ["all", i18n._("show_all")],
                          ["posts", i18n._("posts_only")],
                          ["chip:1", "Комменты"], ["chip:2", "Моё"],
                          ["unread", i18n._("unread_only")]])
        self.assertEqual(got["filter"], "main")


class OlderTest(FreeBase):
    def test_older_through_the_rule(self):
        # several sources: a stream of its own, filled through the rule
        core, w = self.make([{"name": "botz", "source": ["home", "subs"],
                              "any": [{"author": "bot"}]}])
        for i in range(1, 31):
            w.add(status(f"{i:03d}", NEWS if i % 2 else BOB, minute=i), home=True)
        core.connect().result()
        core.poll_once()  # the first page: the newest ten
        first = self.ids(core, "botz")
        self.assertEqual(len(first), 5)
        got = core.load_older("botz").result()
        self.assertEqual(got, 5)
        ids = self.ids(core, "botz")
        self.assertEqual(len(ids), 10)
        self.assertTrue(set(first) < set(ids))
        self.assertTrue(all(core.store.read_set([i]) for i in set(ids) - set(first)))

    def test_older_feed_failing_and_unknown(self):
        core, w = self.make([{"name": "x", "source": ["home", "subs"],
                              "any": [{"author": "bot"}]}])
        core.connect().result()
        core.poll_once()

        def broken(*a, **kw):
            raise RuntimeError("down")
        core.sources["home"].fetch = broken
        self.assertEqual(core.load_older("x").result(), 0)
        self.assertTrue(any(n == "error" and "home" in pl for n, pl in self.events))
        self.assertEqual(core._older_custom("nope"), 0)


class UnsortedTest(FreeBase):
    """"Unsorted": with free lanes, what came from a read-through source and no lane took."""

    def test_what_no_lane_took(self):
        core, w = self.make([{"name": "botz", "source": ["home", "mentions"],
                              "any": [{"author": "bot"}]}])
        core.cfg["lanes"]["enabled"] = ["my_posts"]  # no Home: its posts need a lane
        core._apply_lists([], {})
        self.assertNotIn("unsorted", core.lane_by_name)  # nothing in it yet
        w.add(status("001", NEWS, minute=1), home=True)   # the bots lane takes it
        w.add(status("002", BOB, minute=2), home=True)    # nobody does
        w.add(status("003", ME, minute=3), home=True)     # My posts takes it (source mine)
        core.connect().result()
        core.poll_once()
        self.assertEqual(dict(lanes.grouped(core.lanes))["personal"][-2:],
                         ["botz", "unsorted"])
        unsorted = self.ids(core, "unsorted")
        self.assertIn("002", unsorted)
        self.assertNotIn("001", unsorted)
        # a post the free lane took before, come again through another source: not unsorted
        w.add(status("001", NEWS, minute=1), mention=True)
        core.poll_once()
        self.assertNotIn("001", self.ids(core, "unsorted"))

    def test_browse_sources_never(self):
        core, w = self.make([{"name": "bots", "source": "home", "any": [{"author": "bot"}]}])
        w.local.append(w.add(status("009", LOCAL, minute=9)))
        core.connect().result()
        core.set_active_lane("local")
        core.poll_once()
        self.assertNotIn("009", self.ids(core, "unsorted"))

    def test_off_and_without_free_lanes(self):
        cfg, _ = config.validate({"lanes": {"custom": [FEED], "unsorted": False}})
        self.assertNotIn("unsorted", [x.name for x in lanes.enabled(cfg)])
        cfg, _ = config.validate({"lanes": {"enabled": ["home", "unsorted"]}})
        self.assertEqual([x.name for x in lanes.enabled(cfg)], ["home", "unsorted"])
        self.assertNotIn("unsorted", lanes.sources_needed(lanes.enabled(config.validate(
            {"lanes": {"custom": [FEED]}})[0])))

    def test_held_by(self):
        core, w = self.make([FEED])
        w.add(status("005", ME, minute=5), home=True)
        core.connect().result()
        core.poll_once()
        self.assertEqual(core.store.held_by("custom:", ["005", "zzz"]), {"005"})
        self.assertEqual(core.store.held_by("custom:", []), set())


class NewDefaultsTest(FreeBase):
    """The lanes of 27 Oct: To me (replies and mentions, chips part them), Home's chips
    (tags, boosts, threads with news), Important people, tag lanes "not in Home"."""

    def make_new(self, **lanes_kw):
        FakeApi.world = fakes.World()
        user = {"feed": {"first_run_mark_read": False, "page_size": 10}}
        if lanes_kw:
            user["lanes"] = lanes_kw
        cfg, _ = config.validate(user)
        p = paths.resolve("t", config=str(self.tmp / "c.toml"), data=str(self.tmp / "d"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        core = Core(cfg, p, api_class=FakeApi)
        core._origin_json = lambda url: None
        self.events = []
        core.events.on("*", lambda n, pl: self.events.append((n, pl)))
        self.addCleanup(core.shutdown)
        return core, FakeApi.world

    def test_defaults(self):
        self.assertEqual(config.DEFAULTS["lanes"]["enabled"], [])  # the set's own order
        d = [x.name for x in lanes.enabled(config.validate({})[0])]
        self.assertIn("to_me", d)
        self.assertNotIn("replies", d)
        self.assertIn("important", d)

    def test_to_me_and_its_chips(self):
        core, w = self.make_new()
        w.add(status("001", ME, minute=1), home=True)
        w.add(status("002", BOB, reply_to="001", reply_acc="ME", minute=2), mention=True)
        m = status("003", BOB, minute=3)
        m["mentions"] = [{"id": "ME", "acct": "mira"}]
        w.add(m, mention=True)
        core.connect().result()
        core.poll_once()
        self.assertEqual(self.ids(core, "to_me"), ["002", "003"])
        core.set_lane_filter("to_me", "chip:1")
        self.assertEqual(self.ids(core, "to_me"), ["002"])
        core.set_lane_filter("to_me", "chip:2")
        self.assertEqual(self.ids(core, "to_me"), ["003"])
        self.assertEqual(core.lane_filter("home"), "all")
        self.assertIsNone(core._chipper("bots"))

    def test_home_chips(self):
        core, w = self.make_new()
        w.following = {"B"}
        w.followed_tags = {"грузия"}
        w.add(status("001", BOB, minute=1), home=True)
        stranger = fakes.acct("S", "sam@far.example")
        tagged = status("002", stranger, minute=2)
        tagged["tags"] = [{"name": "Грузия"}]
        w.add(tagged, home=True)
        w.add(dict(status("003", BOB, minute=3), reblog=status("004", stranger, minute=0)),
              home=True)
        core.connect().result()
        core._following, core._following_at = {"B"}, 1e18
        core._followed_tag_names = {"грузия"}
        core.poll_once()
        self.assertEqual(self.ids(core, "home"), ["001", "002", "003"])
        core.set_lane_filter("home", "chip:1")
        self.assertEqual(self.ids(core, "home"), ["002"])
        core.set_lane_filter("home", "chip:2")
        self.assertEqual(self.ids(core, "home"), ["003"])

    def test_home_leaves_out_strangers_talk(self):
        """Mastodon's home brings what the followed reply to each other: fedtail's Home
        takes a reply only when it's mine, to me, in my thread or a followed one's — an
        author going on under their own post neither (the author's wish); the rest waits
        in Unsorted (11.11). Another set (fedilab) keeps the server's Home, as its client."""
        core, w = self.make_new()
        cat = fakes.acct("C", "cat@far.example")
        w.following = {"B", "C"}
        w.add(status("030", cat, minute=1), home=True)
        w.add(status("031", BOB, reply_to="030", reply_acc="C", minute=2), home=True)
        w.add(status("032", ME, minute=3), home=True)
        w.add(status("033", cat, reply_to="032", reply_acc="ME", minute=4), home=True)
        w.add(status("034", BOB, minute=5), home=True)
        w.add(status("035", BOB, reply_to="034", reply_acc="B", minute=6), home=True)
        w.add(status("036", ME, reply_to="034", reply_acc="B", minute=7), home=True)
        # someone else in a thread I wrote in (not followed): mine, so Home's
        w.add(status("037", cat, reply_to="035", reply_acc="B", minute=8), home=True)
        # Bob answers Cat under Cat's post, then adds to his own answer: a reply to
        # himself, but in Cat's thread — talk, not Bob's thread going on (11.11)
        w.add(status("038", BOB, reply_to="030", reply_acc="C", minute=9), home=True)
        w.add(status("039", BOB, reply_to="038", reply_acc="B", minute=9), home=True)
        # Cat's own thread going on (1/2, 2/2): the thread, not Home
        w.add(status("050", cat, minute=9), home=True)
        w.add(status("051", cat, reply_to="050", reply_acc="C", minute=9), home=True)
        core.cfg["feed"]["page_size"] = 40  # all of them in the first page
        core.connect().result()
        core._following, core._following_at = {"B", "C"}, 1e18
        core.poll_once()
        self.assertEqual(self.ids(core, "home"), ["030", "032", "033", "034", "035", "036",
                                                 "037", "050"])
        self.assertEqual(self.ids(core, "unsorted"), ["031", "038", "039", "051"])
        # a thread followed: what comes in it after is Home's again
        root = w.add(status("040", cat, minute=10), home=True)
        core.poll_once()
        core.subscribe(root).result()
        w.add(status("041", BOB, reply_to="040", reply_acc="C", minute=11), home=True)
        core.poll_once()
        core._lane_cache.clear()
        self.assertIn("041", self.ids(core, "home"))

    def test_other_sets_keep_the_servers_home(self):
        """mastodon, tusky, fedilab, phanpy: Home as the server gives it — the followed
        talking to each other and to themselves too, as in those clients (11.11)."""
        cat = fakes.acct("C", "cat@far.example")
        for preset in ("mastodon", "tusky", "fedilab", "phanpy"):
            core, w = self.make_new(preset=preset)
            w.following = {"B", "C"}
            w.add(status("030", cat, minute=1), home=True)
            w.add(status("031", BOB, reply_to="030", reply_acc="C", minute=2), home=True)
            w.add(status("032", cat, reply_to="030", reply_acc="C", minute=3), home=True)
            core.connect().result()
            core._following, core._following_at = {"B", "C"}, 1e18
            core.poll_once()
            self.assertEqual(self.ids(core, "home"), ["030", "031", "032"], preset)
            core.shutdown()

    def test_threads_with_news(self):
        core, w = self.make_new()
        root = w.add(status("010", BOB, minute=1), home=True)
        w.add(status("011", ME, reply_to="010", reply_acc="B", minute=2))
        core.connect().result()
        core.poll_once()
        core.subscribe(root).result()
        w.add(status("012", fakes.acct("S", "sam@far.example"), reply_to="011",
                     reply_acc="ME", minute=3))
        core.set_lane_filter("home", "chip:3")
        core.store.kv_set("unused", 1)
        import fedtail.core.subs as subs
        subs.check(core.store, core.api, "ME", 0, 30, 50)
        core._lane_cache.clear()
        self.assertEqual(core.store.threads_with_news(), {"010"})
        self.assertEqual(self.ids(core, "home"), ["010"])
        core.store.mark_read(["012"])
        core._lane_cache.clear()
        self.assertEqual(self.ids(core, "home"), [])

    def test_important_people_shows_once_there_is(self):
        core, w = self.make_new()
        core.connect().result()
        core.poll_once()
        self.assertNotIn("important", core.lane_by_name)  # nothing yet: not shown
        st = w.add(status("020", BOB, minute=5))
        w.activity.append({"id": "n20", "type": "status", "created_at": st["created_at"],
                           "account": BOB, "status": st})
        core.poll_once()
        self.assertIn("important", core.lane_by_name)
        self.assertTrue(any(n == "lists_changed" for n, _p in self.events))
        self.assertEqual(self.ids(core, "important"), ["020"])

    def test_a_lane_of_ones_own_waits_to_have_something(self):
        """hide_empty = true: any lane waits out of the sidebar till its stream has
        something — not only the one called "important" — and its source is fetched
        meanwhile, or it would never fill."""
        own = {"name": "news", "hide_empty": True, "source": "watched", "any": [{}]}
        core, w = self.make_new(custom=[own])
        core.connect().result()
        core.poll_once()
        self.assertNotIn("news", core.lane_by_name)
        self.assertIn("watched", core._waiting_sources())
        st = w.add(status("021", BOB, minute=6))
        w.activity.append({"id": "n21", "type": "status", "created_at": st["created_at"],
                           "account": BOB, "status": st})
        core.poll_once()
        self.assertIn("news", core.lane_by_name)
        self.assertEqual(self.ids(core, "news"), ["021"])

    def test_tag_lane_not_in_home(self):
        core, w = self.make_new()
        tagged = status("030", BOB, minute=1)
        tagged["tags"] = [{"name": "politics"}]
        w.add(tagged, home=True)
        w.add(status("031", BOB, minute=2), home=True)
        core.connect().result()
        core.poll_once()
        self.assertEqual(self.ids(core, "home"), ["030", "031"])
        name = core.save_tag_group({"any": ["politics"]}, "P", in_home=False).result()
        self.assertTrue(core.tag_groups[0]["not_in_home"])
        self.assertEqual(self.ids(core, "home"), ["031"])
        core.set_tag_group_in_home(name, True).result()
        self.assertEqual(self.ids(core, "home"), ["030", "031"])
        cfg, _ = config.validate({"lanes": {"tag_groups": [
            {"name": "x", "any": ["a"], "not_in_home": True}]}})
        self.assertTrue(cfg["lanes"]["tag_groups"][0]["not_in_home"])


class RebuildNoteLanguageTest(unittest.TestCase):
    def test_the_note_speaks_the_files_language(self):
        from fedtail.core import config_update as u
        old = "[sync]\nwhat = [\"read\"]\n"
        en = u.rebuild(old, config.example_text("en"))
        ru = u.rebuild(old, config.example_text("ru"))
        en, ru = (x if isinstance(x, str) else x[0] for x in (en, ru))
        self.assertIn("# not of this version — kept as it was:", en)
        self.assertIn("# не из этой версии — оставлено как было:", ru)


class RequestsInActivityTest(FreeBase):
    """activity.requests: without a Requests lane, follow requests stand in Activity, on
    top, answered by its buttons; counted there; × doesn't touch them."""

    def make_new(self, enabled=None, **activity):
        FakeApi.world = fakes.World()
        user = {"feed": {"first_run_mark_read": False}}
        if enabled is not None:
            user["lanes"] = {"enabled": enabled}
        if activity:
            user["activity"] = activity
        cfg, _ = config.validate(user)
        p = paths.resolve("t", config=str(self.tmp / "c.toml"), data=str(self.tmp / "d"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        core = Core(cfg, p, api_class=FakeApi)
        core._origin_json = lambda url: None
        self.events = []
        core.events.on("*", lambda n, pl: self.events.append((n, pl)))
        self.addCleanup(core.shutdown)
        return core, FakeApi.world

    def test_in_activity_and_answered(self):
        from fedtail.core.view import View
        from fedtail.frontends.common import activity as act
        core, w = self.make_new()
        self.assertNotIn("requests", core.lane_by_name)
        w.requests.append(BOB)
        core.connect().result()
        core.poll_once()
        self.assertEqual(core.activity_unread(), 1)
        self.assertTrue(any(n == "activity_updated" for n, _p in self.events))
        view = View(core)
        rows = view.activity()
        self.assertEqual((rows[0].kind, rows[0].asks, rows[0].who.id), ("request", "follow", "B"))
        self.assertEqual(act.act_key(rows[0]), "follow_request")
        (row,) = [r for r in act.rows(rows, view.activity_seen(), str) if r.request]
        self.assertEqual(row.kind, "follow_request")
        core.dismiss_activity(rows[0].id).result()  # × leaves it waiting
        self.assertEqual(len(core.follow_requests), 1)
        self.assertTrue(view.answer_interaction(rows[0], True).result())
        self.assertEqual(core.follow_requests, [])
        self.assertEqual(core.activity_unread(), 0)

    def test_with_its_own_lane_not_twice(self):
        core, w = self.make_new(enabled=["home", "activity", "requests"])
        w.requests.append(BOB)
        core.connect().result()
        core.poll_once()
        self.assertEqual(core.activity_unread(), 0)
        self.assertFalse(any(e["type"] == "follow_request" for e in core.activity_entries()))

    def test_off(self):
        core, w = self.make_new(requests=False)
        w.requests.append(BOB)
        core.connect().result()
        core.poll_once()
        self.assertEqual(core.activity_entries(), [])
        self.assertEqual(core.follow_requests, [])  # nobody shows them: not even asked

    def test_off_for_a_lane_of_events_of_any_name(self):
        """activity.requests = false keeps follow requests out of every lane of events
        that takes others too — a lane of one's own like Activity under another name —
        not only of the lane called "activity"; a lane of requests alone keeps them."""
        own = [{"name": "bell", "any": [{"event": ["favourite", "follow_request"]}]},
               {"name": "asks", "any": [{"event": "follow_request"}]}]
        cfg, _w = config.validate({"activity": {"requests": False},
                                   "lanes": {"custom": own}})
        rules = {c.name: c.rule for c in custom.load(cfg)[0]}
        stopped = [c for c in rules["bell"].none if c.sets.get("event") == {"follow_request"}]
        self.assertTrue(stopped)
        self.assertFalse([c for c in rules["asks"].none
                          if c.sets.get("event") == {"follow_request"}])

    def test_answer_by_id_alone(self):
        core, w = self.make_new()
        w.requests.append(BOB)
        core.connect().result()
        core.poll_once()
        self.assertTrue(core.answer_interaction({"id": "follow_request:B",
                                                 "type": "follow_request"}, False).result())
        self.assertEqual(core.follow_requests, [])


class TitleLanguagesTest(unittest.TestCase):
    def test_title_per_language(self):
        from fedtail import i18n
        self.addCleanup(i18n.setup, "ru")
        rule = {"name": "posts", "title": {"ru": "Посты", "en": "Posts"},
                "any": [{"author": "me"}]}
        c, w = _own(custom.load(config.validate({"lanes": {"custom": [rule]}})[0]))
        self.assertEqual(w, [])
        i18n.setup("en")
        self.assertEqual(c.title, "Posts")
        i18n.setup("ru")
        self.assertEqual(c.title, "Посты")
        only, _w = _own(custom.load(config.validate({"lanes": {"custom": [
            dict(rule, title={"ka": "პოსტები"})]}})[0]))
        self.assertEqual(only.title, "პოსტები")
        en, _w = _own(custom.load(config.validate({"lanes": {"custom": [
            dict(rule, title={"en": "Posts", "ka": "პოსტები"})]}})[0]))
        self.assertEqual(en.title, "Posts")
        empty, _w = _own(custom.load(config.validate({"lanes": {"custom": [
            dict(rule, title={"en": ""})]}})[0]))
        self.assertEqual(empty.title, "posts")


class NamedInListsTest(FreeBase):
    def test_free_lanes_in_notify_icon_sound_start(self):
        user = {"lanes": {"custom": [FEED]}, "notify": {"lanes": ["custom:feed"]},
                "ui": {"icon_count": ["custom:feed"], "start_lane": "custom:feed"},
                "sound": {"lanes": ["custom:feed"]}}
        cfg, warnings = config.validate(user)
        self.assertEqual(cfg["notify"]["lanes"], ["feed"])  # the old way of naming it
        with self.assertRaises(config.ConfigError):
            config.validate(dict(user, notify={"lanes": ["custom:nope"]}))
        # lanes.enabled may name it: it stands there
        cfg, _ = config.validate({"lanes": {"enabled": ["home", "custom:feed", "direct"],
                                            "custom": [FEED]}})
        self.assertEqual([x.name for x in lanes.enabled(cfg)][:3],
                         ["home", "feed", "direct"])
        self.assertEqual(dict(lanes.grouped(lanes.enabled(cfg)))["personal"],
                         ["feed", "direct", "unsorted"])
        with self.assertRaises(config.ConfigError):
            config.validate({"lanes": {"enabled": ["home", "custom:nope"], "custom": [FEED]}})
        cfg, _ = config.validate({"lanes": {"custom": [dict(FEED, group="standard")]}})
        self.assertIn("feed", dict(lanes.grouped(lanes.enabled(cfg)))["standard"])

    def test_notified(self):
        core, w = self.make([FEED])
        core.cfg["notify"]["lanes"] = ["feed"]
        core.connect().result()
        core.poll_once()
        w.local.append(w.add(status("009", LOCAL, minute=9)))
        core.poll_once()
        got = [(lane, st["id"]) for n, pl in self.events if n == "notify" for lane, st in pl]
        self.assertIn(("feed", "009"), got)


class LanesToConfigTest(unittest.TestCase):
    """fedtail --lanes-to-config: the set's lanes into config.toml, the lanes the same."""

    def test_written_out_and_the_same_lanes(self):
        import tomllib

        from fedtail.core import config_update as u
        user = config.example_text("en")
        before = [(x.name, x.source) for x in lanes.enabled(config.validate(
            tomllib.loads(user))[0])]
        report = {}
        out = u.lanes_to_config(user, report)
        self.assertIn("home", report["written"])
        self.assertIn("#custom = []  # → [[lanes.custom]] below", out)
        cfg, warnings = config.validate(tomllib.loads(out))
        self.assertEqual(warnings, [])
        self.assertEqual([(x.name, x.source) for x in lanes.enabled(cfg)], before)
        home = next(x for x in cfg["lanes"]["custom"] if x["name"] == "home")
        self.assertEqual(home["none"], [{"author": "hidden_home"}, {"author": "bot"}])
        self.assertEqual(u.lanes_to_config(out), out)  # all there: nothing more

    def test_own_lanes_stay_and_russian(self):
        import tomllib

        from fedtail.core import config_update as u
        user = config.example_text("ru").replace(
            "\ncustom = []\n", "\n#custom = []\n") + \
            '\n[[lanes.custom]]\nname = "home"\nsource = "home"\nany = [{}]\n'
        report = {}
        out = u.lanes_to_config(user, report)
        self.assertNotIn("home", report["written"])
        self.assertIn("Ленты набора «fedtail»", out)
        cfg, _ = config.validate(tomllib.loads(out))
        homes = [x for x in cfg["lanes"]["custom"] if x["name"] == "home"]
        self.assertEqual(homes, [{"name": "home", "source": "home", "any": [{}]}])
        cfg, _ = config.validate({"lanes": {"preset": "tusky"}})
        self.assertIn("mentions", [x.name for x in lanes.enabled(cfg)])

    def test_hidden_lanes_stay_out(self):
        import tomllib

        from fedtail.core import config_update as u
        user = "[lanes]\nenabled = [\"home\", \"direct\"]\n"
        report = {}
        out = u.lanes_to_config(user, report)
        self.assertEqual(report["written"], ["home", "direct", "lists", "tags"])
        cfg, _ = config.validate(tomllib.loads(out))
        self.assertEqual([x.name for x in lanes.enabled(cfg)], ["home", "direct", "unsorted"])


class UnsortedAndListsTest(FreeBase):
    def test_list_members_are_not_unsorted(self):
        """Someone in a list leaves Home (lists.hide_in) for the list's lane: not Unsorted
        (24.10: "tits" went there)."""
        core, w = self.make([FEED])
        w.lists = {"L1": {"title": "tits", "exclusive": False, "members": {"B"}}}
        w.add(status("001", BOB, minute=1), home=True)
        w.add(dict(status("002", NEWS, minute=2), reblog=status("003", BOB, minute=0)),
              home=True)
        core.connect().result()
        core.poll_once()
        core.poll_once()  # the lists come with the first round; their lanes catch up next
        self.assertIn("list:L1", core.lane_by_name)
        self.assertNotIn("001", self.ids(core, "home"))
        self.assertIn("001", self.ids(core, "list:L1"))
        self.assertEqual(self.ids(core, "unsorted"), [])

    def test_shown_only_when_not_empty(self):
        """lanes.unsorted = true: collected always, shown once something is in it."""
        core, w = self.make([FEED])
        core.cfg["lanes"]["enabled"] = ["feed"]  # no Home: far away posts need a lane
        core._apply_lists([], {})
        core.connect().result()
        core.poll_once()
        self.assertNotIn("unsorted", core.lane_by_name)
        w.add(status("010", BOB, minute=1), mention=True)  # a mention, not a reply: no lane
        core.poll_once()
        self.assertIn("unsorted", core.lane_by_name)
        self.assertEqual(self.ids(core, "unsorted"), ["010"])

    def test_cleaning_is_heard(self):
        """What leaves Unsorted (another lane holds it now) redraws it and its number."""
        core, w = self.make([FEED])
        core.cfg["lanes"]["enabled"] = ["feed"]
        core._apply_lists([], {})
        core.connect().result()
        core.poll_once()
        w.add(status("013", BOB, minute=1), mention=True)
        core.poll_once()
        self.assertIn("unsorted", core.lane_by_name)
        core.store.put_items("custom:feed", [("013", status("013", BOB), "")])
        self.events.clear()
        core.poll_once()
        self.assertEqual(core.unread_count("unsorted"), 0)
        self.assertTrue(any(n == "lanes_updated" and "unsorted" in pl
                            for n, pl in self.events))

    def test_set_lane_written_out_keeps_its_word(self):
        """The set written into the config (--lanes-to-config) without titles: the
        sets' words for those names (the config's [lanes.words.<name>]), not "home", "to_me" —
        and its own words over them."""
        cfg, _ = config.validate({"lanes": {"custom": [
            {"name": "home", "any": [{}]}, {"name": "mine2", "any": [{}]}]}})
        was = i18n.current_language()
        self.addCleanup(i18n.setup, was)
        i18n.setup("ru")
        by = {c.name: c for c in custom.load(cfg)[0]}
        self.assertEqual(by["home"].title, "Лента")
        self.assertTrue(by["home"].tip)
        self.assertEqual(by["home"].rule.icon, "home")
        self.assertEqual(by["mine2"].title, "mine2")
        self.assertEqual(by["mine2"].tip, "")
        i18n.setup("en")
        self.assertEqual(by["home"].title, "Home")
        cfg, _ = config.validate({"lanes": {"custom": [
            {"name": "home", "any": [{}], "title": {"ru": "Дом", "en": "My home"},
             "tip": "what I read", "icon": "sun"}]}})
        mine = next(c for c in custom.load(cfg)[0] if c.name == "home")
        self.assertEqual((mine.title, mine.tip, mine.rule.icon),
                         ("My home", "what I read", "sun"))
        self.assertEqual(mine.rule.warnings, [])  # `tip` is a lane's key
        # every lane the sets have is called something in both languages, and no lane
        # is named in the strings of the interface any more
        from fedtail.core import presets
        for name in sorted(presets.known_names() - {"lists", "tags"}) + ["unsorted"]:
            said = presets.words(name)
            for key in ("title", "tip"):
                self.assertTrue(said[key]["ru"] and said[key]["en"], f"{name}: {key}")
            self.assertNotIn("lane_" + name, i18n.strings("en"))
            self.assertNotIn("tip_" + name, i18n.strings("ru"))
        self.assertEqual(presets.title("nowhere"), "nowhere")
        self.assertEqual(presets.tip("nowhere"), "")
        self.assertNotIn("words", presets.names())

    def test_unsorted_stands_where_it_is_named(self):
        """Any order: lanes.enabled may name Unsorted too — it stood last whatever the
        order said (24.11); not named — at the very end, as before."""
        cfg, _ = config.validate({"lanes": {"enabled": ["unsorted", "home", "direct"]}})
        self.assertEqual([x.name for x in custom.build(cfg)][:2], ["unsorted", "home"])
        cfg, _ = config.validate({"lanes": {"enabled": ["home", "direct"]}})
        self.assertEqual([x.name for x in custom.build(cfg)][-1], "unsorted")
        cfg, _ = config.validate({"lanes": {"enabled": ["unsorted", "home"],
                                            "unsorted": False}})
        self.assertNotIn("unsorted", [x.name for x in custom.build(cfg)])
        # the lanes once named otherwise are data too (the config's [lanes.renamed])
        from fedtail.core import presets
        self.assertEqual(lanes.canonical("people"), "home")
        self.assertEqual(lanes.RENAMED, presets.renamed())
        self.assertNotIn("renamed", presets.names())

    def test_view_lanes_only_still_collect(self):
        """No routed lane (a set of views): Unsorted still catches what none keeps."""
        rule = {"name": "plain", "any": [{"source": "home", "author": "local"}]}
        core, w = self.make([rule])
        core.cfg["lanes"]["enabled"] = ["plain"]
        core._apply_lists([], {})
        core.connect().result()
        core.poll_once()
        w.add(status("011", BOB, minute=1), home=True)
        core.poll_once()
        self.assertIn("011", [st["id"] for _i, st in core.store.items("unsorted", 10)])

    def test_forced_off(self):
        FakeApi.world = fakes.World()
        cfg, _ = config.validate({"feed": {"first_run_mark_read": False, "page_size": 10},
                                  "lanes": {"custom": [FEED], "unsorted": False}})
        p = paths.resolve("t", config=str(self.tmp / "c.toml"), data=str(self.tmp / "d"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        cfg["lanes"]["enabled"] = ["feed"]
        core = Core(cfg, p, api_class=FakeApi)
        core._origin_json = lambda url: None
        self.addCleanup(core.shutdown)
        core.connect().result()
        FakeApi.world.add(status("012", BOB, minute=1), mention=True)
        core.poll_once()
        core.poll_once()
        self.assertNotIn("unsorted", core.lane_by_name)
        self.assertEqual(core.store.count_items("unsorted"), 0)

    def test_cleared_once_a_lane_has_it(self):
        core, w = self.make([FEED])
        core.connect().result()
        core.poll_once()
        core.store.put_items("unsorted", [("009", status("009", BOB), "")])
        core.store.put_items("home", [("009", status("009", BOB), "")])
        self.assertEqual(core.store.drop_held("unsorted", {"home", "unsorted"}), 1)
        self.assertEqual(core.store.drop_held("unsorted", {"unsorted"}), 0)
        self.assertEqual(core.store.held_in([], ["009"]), set())


class EventsInLanesTest(FreeBase):
    """A lane of rules with `event` shows Activity's rows among its posts (feeds.md §2.3)."""

    RULE = {"name": "mine_and_likes", "any": [
        {"author": "me"},
        {"event": ["favourite", "reblog"], "switch": "likes"},
        {"event": "follow", "switch": "follows", "shown": False}]}

    def setup(self):
        core, w = self.make([self.RULE])
        core.cfg["lanes"]["enabled"] = ["mine_and_likes"]
        core._apply_lists([], {})
        mine = w.add(status("100", ME, minute=1), home=True)
        w.act("n1", "favourite", BOB, mine, minute=2)
        w.act("n2", "favourite", NEWS, mine, minute=3)
        w.act("n3", "follow", BOB, minute=4)
        w.act("n4", "mention", BOB, status("101", BOB, minute=5))
        core.connect().result()
        core.poll_once()
        core.poll_once()
        return core, w

    def test_parsed(self):
        cfg, _ = config.validate({"lanes": {"custom": [self.RULE]}})
        c = next(c for c in custom.load(cfg)[0] if c.name == "mine_and_likes")
        self.assertEqual(len(c.event_conds), 2)
        self.assertEqual(c.feeds, {"mine"})  # events ask no stream of posts
        self.assertFalse(c.routed)
        like = {"id": "x", "type": "favourite", "account": BOB, "status": None}
        self.assertTrue(c.takes_event(like))
        self.assertFalse(c.takes_event(dict(like, type="mention")))
        self.assertTrue(c.takes_event(dict(like, type="follow"), which="all"))
        self.assertFalse(c.takes_event(dict(like, type="follow"), which="main"))
        self.assertTrue(c.takes_event(dict(like, type="follow"), which="chip:2"))
        self.assertFalse(c.takes_event(like, which="chip:2"))

    def test_core_and_lane(self):
        core, _w = self.setup()
        got = [n["id"] for n in core.lane_events("mine_and_likes")]
        self.assertEqual(got, ["n2", "n1"])  # "main": the follow is hidden till chosen
        core.set_lane_filter("mine_and_likes", "chip:2")
        self.assertEqual([n["id"] for n in core.lane_events("mine_and_likes")], ["n3"])
        core.set_lane_filter("mine_and_likes", "all")
        self.assertEqual({n["id"] for n in core.lane_events("mine_and_likes")},
                         {"n1", "n2", "n3"})
        self.assertEqual(core.lane_events("feed"), [])

    def test_rows_among_posts(self):
        from fedtail.core.view import View
        from fedtail.frontends.common.activity import event_bit
        from fedtail.frontends.common.lane import LaneModel
        core, _w = self.setup()
        core.set_lane_filter("mine_and_likes", "all")
        specs = LaneModel(View(core), "mine_and_likes").build(False).specs
        keys = [s.key for s in specs]
        self.assertEqual(keys[0], "100")  # the post, then what came after it
        events = [s for s in specs if s.extra.get("event")]
        self.assertEqual(len(events), 2)  # the two likes of one post: one row
        likes = next(s for s in events if len(s.extra["event"]) == 2)
        bit = event_bit(likes.extra["event"], lambda d: "t")
        self.assertEqual(bit.link, "fedtail:thread/100")
        self.assertTrue(all(not s.unread for s in events))

    def test_activity_polled_without_its_lane(self):
        core, _w = self.setup()
        self.assertNotIn("activity", core.lane_by_name)
        self.assertTrue(core.store.activity_recent(10))

    def test_web_lane(self):
        from fedtail.frontends.web.server import Web
        core, _w = self.setup()
        core.set_lane_filter("mine_and_likes", "all")
        got = Web(core, "k").lane("mine_and_likes")
        self.assertEqual([p["id"] for p in got["posts"]], ["100"])
        self.assertEqual(len(got["events"]), 2)
        self.assertTrue(all(e["before"] is None for e in got["events"]))


class LaneIconTest(FreeBase):
    def test_icon_of_a_lane(self):
        core, _w = self.make([{"name": "posts", "icon": "my_posts", "any": [{"author": "me"}]},
                              {"name": "plain", "any": [{"author": "me"}]},
                              {"name": "odd", "icon": "pizza", "any": [{"author": "me"}]}])
        self.assertEqual(core.lane_icon("posts"), "my_posts")
        self.assertEqual(core.lane_icon("plain"), "list")  # one's own: a list's picture
        self.assertEqual(core.lane_icon("odd"), "list")
        self.assertEqual(core.lane_icon("home"), "home")    # the set's: its words' icon
        self.assertEqual(core.lane_icon("unsorted"), "list")
        self.assertIsNone(core.lane_icon("list:7"))         # by its kind: iconpack
        rule = Rule.parse({"name": "odd", "icon": "pizza", "any": [{}]})
        self.assertTrue(any("icon" in w for w in rule.warnings))
        from fedtail.frontends import iconpack
        self.assertEqual(iconpack.lane_picture("posts", "my_posts"), "my_posts")
        self.assertEqual(iconpack.lane_picture("home", None), "home")
        self.assertEqual(iconpack.lane_picture("home", "pizza"), "home")


class BrowseKeepTest(FreeBase):
    """Federated, however fast a relay pours: the newest lanes.browse_keep of it."""

    def test_newest_n_of_the_stream(self):
        core, w = self.make([])
        core.cfg["feed"]["page_size"] = 10
        core.cfg["lanes"]["browse_keep"] = 25
        for i in range(60):
            w.local.append(w.add(status(f"{i:03d}", LOCAL, minute=i % 60)))
        core.connect().result()
        core.set_active_lane("federated")
        core.poll_once()
        got = [i for i, _st in core.store.items("federated", 100)]
        self.assertEqual(len(got), 25)
        self.assertIn("059", got)
        self.assertNotIn("030", got)
        for i in range(60, 64):  # a few more: one page, it meets what is stored
            w.local.append(w.add(status(f"{i:03d}", LOCAL, minute=59)))
        core.poll_once()
        got = [i for i, _st in core.store.items("federated", 100)]
        self.assertEqual(len(got), 25)
        self.assertIn("063", got)

    def _hole(self, mode="drop"):
        """Federated opened, closed, and opened again days of posts later: the first
        update leaves a hole between today's and what was stored."""
        core, w = self.make([])
        core.cfg["feed"]["page_size"] = 10
        core.cfg["lanes"]["browse_keep"] = 25
        core.cfg["lanes"]["browse_hole"] = mode
        # a long lane drawn ("Older" pressed): browse_keep alone doesn't trim the stale
        # part then (29.11: 400 kept, the 18th's among them)
        core.cfg["feed"]["render_limit"] = 20
        core._limits["federated"] = 200

        def add(i, day):
            st = status(f"{i:03d}", LOCAL)
            st["created_at"] = f"2099-10-{day:02d}T{i // 60:02d}:{i % 60:02d}:00Z"
            w.local.append(w.add(st))
        for i in range(30):
            add(i, 14)
        core.connect().result()
        core.set_active_lane("federated")
        core.poll_once()
        core.set_active_lane("home")  # closed
        for i in range(30, 130):
            add(i, 23)  # nine days later: far more than browse_keep back to them
        return core, add

    def _ids(self, core):
        return [i for i, _st in core.store.items("federated", 200)]

    def test_a_hole_on_opening_drops_the_stale_part(self):
        """29.11: Federated showed a post of the 19th right above the 29th's, as if the
        stream went on — what lies past the hole goes as the lane opens."""
        core, _add = self._hole()
        core.set_active_lane("federated")
        core.poll_once()
        got = self._ids(core)
        self.assertNotIn("029", got)  # the 14th's: gone
        self.assertIn("129", got)
        self.assertEqual(len(got), 25)

    def test_a_round_begun_before_a_reopening_doesnt_answer_it(self):
        """29.11, CI: Federated opened while a round was fetching it — that round, with
        nothing of the reopening's in it, took the "loading…" off, and the next one
        (no longer an opening) kept the stale part: the lane opened on the old posts.
        The round answers an opening only if none came after it began fetching."""
        core, w = self.make([])
        core.cfg["feed"]["page_size"] = 10
        core.cfg["lanes"]["browse_keep"] = 25
        core.cfg["feed"]["render_limit"] = 20
        core._limits["federated"] = 200

        def add(i, day):
            st = status(f"{i:03d}", LOCAL)
            st["created_at"] = f"2099-10-{day:02d}T{i // 60:02d}:{i % 60:02d}:00Z"
            w.local.append(w.add(st))
        for i in range(30):
            add(i, 14)
        core.connect().result()
        core.set_active_lane("federated")
        core.poll_once()
        core.set_active_lane("home")
        src = core.sources["federated"]
        fetch, calls = src.fetch, []

        def slow(*a, **k):  # the server answers what it had; meanwhile it is reopened
            page = fetch(*a, **k)
            if not calls:
                calls.append(1)
                for i in range(30, 130):
                    add(i, 23)
                core.set_active_lane("federated")
            return page
        core.set_active_lane("federated")  # opened: a round begins
        from unittest import mock
        with mock.patch.object(src, "fetch", slow):
            core.poll_once()
        self.assertTrue(core.lane_waiting("federated"))  # the reopening not answered yet
        core.poll_once()  # the next round (poll_now) answers it
        self.assertFalse(core.lane_waiting("federated"))
        got = [i for i, _st in core.store.items("federated", 200)]
        self.assertNotIn("029", got)  # the 14th's: gone past the hole
        self.assertIn("129", got)

    def test_a_hole_kept_on_asking(self):
        core, _add = self._hole("keep")  # lanes.browse_hole = "keep": as it was
        core.set_active_lane("federated")
        core.poll_once()
        self.assertIn("029", self._ids(core))

    def test_a_hole_while_open_keeps_what_is_read(self):
        """The lane open, a relay pours more than browse_keep between two rounds: what
        one reads stays (only an opening drops)."""
        core, add = self._hole()
        core.set_active_lane("federated")
        core.poll_once()
        before = set(self._ids(core))
        for i in range(130, 200):
            add(i, 24)
        core.poll_once()  # still open: a hole again, nothing dropped for it
        after = set(self._ids(core))
        self.assertIn("199", after)
        self.assertTrue(before <= after, sorted(before - after))


class MyFollowsTest(FreeBase):
    """activity.my_follows: whom I followed, a row of Activity of my own (27.10)."""

    def test_a_follow_here_is_a_row(self):
        core, w = self.make([])
        core.connect().result()
        core.poll_once()
        seen = core.activity_unread()
        core.follow("B").result()
        rows = [n for n in core.store.activity_recent(20) if n["type"] == core.MY_FOLLOW]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["account"]["id"], "B")
        self.assertEqual(core.activity_unread(), seen)  # not news
        core.follow("B").result()  # again the same day: still one row
        self.assertEqual(len([n for n in core.store.activity_recent(20)
                              if n["type"] == core.MY_FOLLOW]), 1)
        # the server's cursor isn't fedtail's own row
        self.assertFalse(str(core.store.activity_newest(server=True)[0] or "")
                         .startswith("fedtail:"))
        from fedtail.core.view import View
        from fedtail.frontends.common.activity import rows as act_rows
        got = act_rows(View(core).activity(), "", lambda d: "t")
        self.assertIn(i18n_word("act_my_follow"), [r.what for r in got])

    def test_followed_elsewhere_seen_in_whom_i_follow(self):
        core, w = self.make([])
        core.connect().result()
        w.add(status("700", BOB, minute=1), home=True)
        w.add(status("701", NEWS, minute=2), home=True)
        w.following = {NEWS["id"]}
        core._following_at = 0
        core._refresh_following()  # the first look: what is, not what came
        self.assertEqual([n for n in core.store.activity_recent(20)
                          if n["type"] == core.MY_FOLLOW], [])
        w.following = {NEWS["id"], BOB["id"]}  # another client followed Bob
        core._following_at = 0
        core._refresh_following()
        rows = [n for n in core.store.activity_recent(20) if n["type"] == core.MY_FOLLOW]
        self.assertEqual([r["account"]["id"] for r in rows], [BOB["id"]])

    def test_rule_lanes_take_it(self):
        rule = {"name": "doings", "any": [{"event": "i_followed"}]}
        core, w = self.make([rule])
        core.cfg["lanes"]["enabled"] = ["doings"]
        core._apply_lists([], {})
        core.connect().result()
        core.poll_once()
        core.follow("B").result()
        self.assertEqual(len(core.lane_events("doings")), 1)

    def test_off(self):
        core, w = self.make([])
        core.cfg["activity"]["my_follows"] = False
        core.connect().result()
        core.follow("B").result()
        self.assertEqual([n for n in core.store.activity_recent(20)
                          if n["type"] == core.MY_FOLLOW], [])

    def test_dismissed_here_only(self):
        core, w = self.make([])
        core.connect().result()
        core.follow("B").result()
        nid = next(n["id"] for n in core.store.activity_recent(20)
                   if n["type"] == core.MY_FOLLOW)
        core.dismiss_activity(nid).result()
        self.assertNotIn(nid, [n["id"] for n in core.store.activity_recent(20)])


def i18n_word(key):
    from fedtail.i18n import _
    return _(key)


class ThreadNewsLaneTest(FreeBase):
    def test_counted_and_on_the_spec(self):
        from fedtail.core.view import View
        from fedtail.frontends.common.lane import LaneModel
        core, w = self.make([])
        root = w.add(status("800", ME, minute=1, vis="public"), home=True)
        core.connect().result()
        core.poll_once()
        core.subscribe(root).result()
        w.add(status("801", BOB, reply_to="800", reply_acc="ME", minute=2), mention=True)
        core.poll_once()
        core.poll_once()
        news = core.thread_news()
        self.assertEqual(news.get("800"), 1, news)
        specs = LaneModel(View(core), "my_posts").build(False).specs
        mine = next(s for s in specs if s.entry is not None and s.entry.id == "800")
        self.assertEqual(mine.extra.get("thread_news"), 1)
        core.mark_read(["801"])
        self.assertEqual(core.thread_news(), {})
        core.cfg["feed"]["thread_news"] = False
        self.assertEqual(core.thread_news(), {})


class SetsInTheConfigTest(unittest.TestCase):
    """The sets of lanes live in the config (24.11): every one written out in config.toml,
    `preset` at the top of its first chapter choosing; a set of one's own goes beside
    them. No file of sets apart, no lane in the code."""

    def tearDown(self):
        from fedtail.core import presets
        presets.use(None)

    def test_the_reference_holds_every_set_first(self):
        import tomllib

        from fedtail.core import presets
        for lang in config.EXAMPLE_LANGS:
            text = config.example_text(lang)
            first = next(x for x in text.splitlines() if x and not x.startswith("#"))
            self.assertEqual(first, "[lanes]", lang)  # the first chapter: the lanes
            option = next(x for x in text.split("\n[lanes]\n", 1)[1].splitlines()
                          if x and not x.startswith("#"))
            self.assertEqual(option, 'preset = "fedtail"', lang)  # …its first option
            lanes_tables = tomllib.loads(text)["lanes"]
            self.assertEqual({k: lanes_tables[k] for k in presets.TABLES},
                             presets.reference(), lang)
        self.assertEqual(presets.names(), ["fedtail", "mastodon", "tusky", "phanpy",
                                           "fedilab"])
        from importlib import resources
        self.assertFalse(resources.files("fedtail").joinpath("data", "presets.toml").is_file())

    def test_every_choice_is_written_beside_its_line(self):
        """25.11: nobody should guess which word a lane's key takes — in the reference
        config a line of a set that takes words of a list says the whole list after
        itself, and a block before the first set lists every key of a lane and of a
        condition with all its words (tools/docs_build.py writes both, --check holds)."""
        import re

        from fedtail.core import atoms
        from fedtail.core.config_update import cut_sets
        for lang in config.EXAMPLE_LANGS:
            sets = cut_sets(config.example_text(lang))[1]
            lines = [x for x in sets if re.match(r"^(switches|read|sort|marks|badge) = ", x)]
            self.assertGreater(len(lines), 60, lang)
            for line in lines:
                self.assertIn("  # ⇠ ", line, lang)
            said = [x for x in sets if x.startswith("switches = ")][0].split("# ⇠ ")[1]
            self.assertEqual(said, ", ".join(atoms.SWITCHES))
            a = next(i for i, x in enumerate(sets) if "words:begin" in x)
            b = next(i for i, x in enumerate(sets) if "words:end" in x)
            block = " ".join(x.lstrip("# ") for x in sets[a:b])
            for word in (*atoms.SWITCHES, *atoms.MARKS, *atoms.CARD_BUTTONS, *atoms.KIND,
                         *atoms.ME, *atoms.EVENTS, *atoms.STATE, *atoms.VISIBILITY):
                self.assertIn(word, block, f"{lang}: {word}")
            for x in sets[a:b + 1]:  # explanations, never mistaken for options
                self.assertFalse(re.match(r"^\s*#?\s*[A-Za-z0-9_]+\s*=", x), x)

    def test_a_set_of_ones_own_and_a_set_changed(self):
        from fedtail.core import presets
        self.addCleanup(i18n.setup, i18n.current_language())
        i18n.setup("en")
        mine = [{"name": "reading", "source": "home", "any": [{}], "group": "Чтение",
                 "title": {"ru": "Читаю", "en": "Reading"}, "marks": ["notify"]},
                {"name": "to_me", "source": "mentions", "any": [{}]},
                {"name": "lists", "slot": "lists"}]
        cfg, warnings = config.validate({"lanes": {
            "preset": "mine", "sets": {"mine": mine, "tusky": [
                {"name": "home", "source": "home", "any": [{}]}]},
            "words": {"to_me": {"title": "Мне"}, "reading": {"tip": "what I read"}}}})
        self.assertEqual(warnings, [])
        self.assertEqual(presets.names(cfg)[-1], "mine")
        self.assertIn("fedilab", presets.names(cfg))  # the reference's stay
        self.assertEqual([t["name"] for t in presets.lanes_of("tusky", cfg)], ["home"])
        by = {c.name: c for c in custom.load(cfg)[0]}
        self.assertEqual(by["reading"].title, "Reading")
        self.assertEqual(by["reading"].tip, "what I read")
        self.assertEqual(by["to_me"].title, "Мне")           # the config's word…
        self.assertEqual(by["to_me"].rule.icon, "replies")    # …the rest the reference's
        built = [x.name for x in custom.build(cfg)]
        self.assertEqual(built, ["reading", "to_me", "unsorted"])
        self.assertEqual(lanes.grouped(custom.build(cfg))[-1][0], "Чтение")
        # a name of the set's lanes is a lane's name in the options that pick lanes
        cfg, _w = config.validate({"lanes": {"preset": "mine", "sets": {"mine": mine}},
                                   "notify": {"lanes": ["reading"]}})
        self.assertEqual(cfg["notify"]["lanes"], ["reading"])
        with self.assertRaises(config.ConfigError):  # no such set
            config.validate({"lanes": {"preset": "nowhere"}})
        with self.assertRaises(config.ConfigError):
            config.validate({"lanes": {"sets": {"mine": "home, local"}}})
        with self.assertRaises(config.ConfigError):
            config.validate({"lanes": {"sets": {"words": []}}})
        # a config written before, without the sets: the reference's
        cfg, _w = config.validate({"lanes": {"preset": "phanpy"}})
        self.assertEqual(presets.lanes_of("phanpy", cfg), presets.reference()["sets"]["phanpy"])

    def test_the_file_keeps_its_sets_through_update_and_rebuild(self):
        import tomllib

        from fedtail.core import config_update as u
        ref = config.example_text("en")
        old = '[lanes]\npreset = "tusky"\n\n[appearance]\ntheme = "point"\n'
        out = u.update(old, ref)
        got = tomllib.loads(out)
        self.assertEqual(got["lanes"]["preset"], "tusky")
        self.assertEqual(list(got["lanes"]["sets"]), ["fedtail", "mastodon", "tusky",
                                                      "phanpy", "fedilab", "extra"])
        # after the lanes' own tables ([lists] was added at the end of this old file)
        self.assertLess(out.index("\n[lists]\n"), out.index("[[lanes.sets.fedtail]]"))
        config.validate(got)
        self.assertEqual(u.update(out, ref), out)  # once: nothing more to add
        self.assertEqual(u.missing(old, ref)[:1], ["lanes.enabled"])  # options only
        self.assertFalse([x for x in u.missing(old, ref) if x.startswith("lanes.sets")])
        own = old + '''
# mine: what I read
[[lanes.sets.mine]]
name = "reading"
source = "home"
any = [{}]

[lanes.words.reading]
title = "Reading"
'''
        for fn in (u.update, u.rebuild):
            out = fn(own, ref)
            out = out if isinstance(out, str) else out[0]
            got = tomllib.loads(out)["lanes"]
            self.assertEqual(list(got["sets"]), ["mine"], fn.__name__)  # its own, as it is
            self.assertEqual(got["words"], {"reading": {"title": "Reading"}})
            self.assertIn("# mine: what I read", out)
            config.validate(tomllib.loads(out))
        rest, sets = u.cut_sets(ref)
        self.assertNotIn("lanes.sets", rest)
        self.assertEqual(u.with_sets(rest, sets), ref)
