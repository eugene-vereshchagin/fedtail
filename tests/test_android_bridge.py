"""The Android app's Python door (android/app/src/main/python/fedtail_android/bridge.py)
works on any Python: the core comes up in the folders it is given, logs in with the
code coming back to the app, and gives a lane's cards — no phone needed."""

import importlib.util
import json
import os
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from .test_core import TmpDir

BRIDGE = (Path(__file__).resolve().parent.parent / "android" / "app" / "src" / "main"
          / "python" / "fedtail_android" / "bridge.py")


def load_bridge():
    spec = importlib.util.spec_from_file_location("fedtail_android_bridge", BRIDGE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Base(TmpDir):
    def setUp(self):
        super().setUp()
        self.files, self.cache = self.tmp / "files", self.tmp / "cache"
        self.files.mkdir()
        self.cache.mkdir()
        env = mock.patch.dict(os.environ, {}, clear=False)  # XDG_*, LANG come back after
        env.start()
        self.addCleanup(env.stop)
        from fedtail import i18n
        self.addCleanup(i18n.setup, i18n.current_language())
        from fedtail.frontends.web import server as web_server
        self.addCleanup(setattr, web_server, "PIC_THROUGH", True)  # the page's again
        self.bridge = load_bridge()
        self.addCleanup(lambda: self.bridge._s["core"] and self.bridge._s["core"].shutdown())
        from fedtail import diag
        self.addCleanup(diag.running, "")  # start() says "android": not for the next tests

    def call(self, name, *args):
        got = json.loads(getattr(self.bridge, name)(*args))
        if isinstance(got, dict):
            self.assertNotIn("error", got, got.get("trace") or got.get("error"))
        return got

    def demo(self):
        got = json.loads(self.bridge.start(str(self.files), str(self.cache), "en", True))
        self.assertNotIn("error", got, got.get("trace"))
        self.call("open")


class BridgeTest(_Base):
    def test_a_background_round_never_makes_a_core_over_the_screens(self):
        """13.12, an API 30 emulator: a background round woken with the process asked
        ready() while the screen's start was making the demo's core — it saw none and made
        its own after it, without the demo (the tests then asked example.test itself; on a
        phone: two starts, the screen's core thrown away). ready() waits for that start."""
        import threading
        import time
        make, begun = self.bridge._make, threading.Event()

        def slow(demo):
            begun.set()
            time.sleep(0.3)
            return make(demo)
        self.bridge._make = slow
        screen = threading.Thread(target=self.bridge.start,
                                  args=(str(self.files), str(self.cache), "en", True))
        screen.start()
        begun.wait(5)
        got = self.call("ready", str(self.files), str(self.cache), "en")
        screen.join(10)
        self.assertTrue(got["logged_in"])
        self.assertTrue(self.bridge._s["demo"], "the round's core replaced the screen's")

    def test_the_formatting_buttons(self):
        """The phone's editor: the buttons with editor(), a button's work through
        format_text with Kotlin's UTF-16 positions — the desktop's rules."""
        self.demo()
        self.bridge._core().cfg["account"]["markdown"] = "on"
        self.bridge._core().cfg["post"]["format_bar"] = "bottom"
        facts = self.call("editor")
        self.assertIn("link", [b["name"] for b in facts["format_bar"]])
        self.assertEqual(facts["format_place"], "bottom")
        # a column beside the text (the desktop's "left") is a row on the phone's screen
        self.bridge._core().cfg["post"]["format_bar"] = "left"
        self.assertEqual(self.call("editor")["format_place"], "bottom")
        got = self.call("format_text", json.dumps({"name": "italic", "text": "😀 hi",
                                                   "start": 3, "end": 5}))
        self.assertEqual(got, {"text": "😀 *hi*", "start": 4, "end": 6})

    def test_the_command_line_remembers_and_opens_a_profile(self):
        """The phone's command line: the lines run before come back as a list (the
        windows' ↑ ↓), and what a command opens is told whole — "@name" opened nothing,
        the screen looked only for a thread (23.11)."""
        self.demo()
        self.assertEqual(self.call("command_history"), {"lines": []})
        self.call("command", "#zzz9 hi")
        self.assertEqual(self.call("command_history")["lines"], ["#zzz9 hi"])
        root = Path(self.bridge.__file__).resolve().parents[2] / "java/online/dmesg/fedtail"
        model = (root / "AppModel.kt").read_text(encoding="utf-8")
        run = model[model.index("fun runCommand"):model.index("fun openConfig")]
        self.assertIn('optJSONObject("open")?.let { openThing(it) }', run)
        self.assertIn("loadCmdHistory()", run)

    def test_the_phone_says_itself(self):
        """The phone's facts given to start(): the issue's draft and the report say the
        phone, its Android and "interface android" — not the config's "qt"."""
        from types import SimpleNamespace

        from fedtail import diag, issue
        facts = {"device": "Google Pixel 8", "android": "15 (API 35)", "memory": "7 GB"}
        got = json.loads(self.bridge.start(str(self.files), str(self.cache), "en", True,
                                           False, json.dumps(facts)))
        self.assertNotIn("error", got, got.get("trace"))
        self.assertEqual(diag.interface({"ui": {"frontend": "qt"}}), "android")
        body = issue.draft(SimpleNamespace(profile="default", data_dir=self.files),
                           {"ui": {"frontend": "qt"}}).body
        self.assertIn("device Google Pixel 8", body)
        self.assertIn("interface android", body)
        self.assertNotIn("7 GB", body)

    def test_the_core_starts_in_the_apps_folders(self):
        got = json.loads(self.bridge.start(str(self.files), str(self.cache), "en", False))
        self.assertNotIn("error", got, got.get("trace"))
        self.assertTrue(got["version"])
        self.assertIn("statuses", got["store"])
        self.assertEqual(got["profiles"], ["default"])
        self.assertIn("started_ms", got)
        # everything the core wrote is inside the app's own folders
        self.assertTrue((self.files / "config" / "fedtail" / "default" / "config.toml").exists())
        self.assertTrue((self.files / "data" / "fedtail" / "default" / "state.db").exists())
        self.assertEqual(self.call("state")["logged_in"], False)

    def test_a_broken_core_is_told_not_thrown(self):
        self.bridge.start(str(self.files), str(self.cache), "en", False)
        with mock.patch("fedtail.core.paths.data_base", side_effect=OSError("disk gone")):
            got = json.loads(self.bridge.info())
        self.assertEqual(got["error"], "OSError: disk gone")
        self.assertIn("error", json.loads(self.bridge.lane("nowhere")))

    def test_a_config_of_an_older_version_starts(self):
        """phone.overview = "tiles" — the example's own line until 0.22.1, so in every
        file then — is read as now; a config with an error runs with the defaults and
        says so: thrown into Kotlin it closed the app at every start (02.11)."""
        conf = self.files / "config" / "fedtail" / "default"
        conf.mkdir(parents=True)
        (conf / "config.toml").write_text('[phone]\noverview = "tiles"\ntiles = "none"\n')
        got = json.loads(self.bridge.start(str(self.files), str(self.cache), "en", False))
        self.assertNotIn("error", got, got.get("trace"))
        self.assertEqual(self.bridge._core().cfg["phone"]["overview"], "list")
        self.assertEqual(self.call("state")["config_error"], "")
        (conf / "config.toml").write_text('[phone]\noverview = "nonsense"\n')
        got = json.loads(self.bridge.start(str(self.files), str(self.cache), "en", False))
        self.assertNotIn("error", got, got.get("trace"))
        self.assertIn("phone.overview", self.call("state")["config_error"])
        self.assertEqual(self.bridge._core().cfg["phone"]["overview"], "lanes")

    def test_a_start_that_fails_is_told_not_thrown(self):
        with mock.patch.object(self.bridge, "_make", side_effect=RuntimeError("boom")):
            got = json.loads(self.bridge.start(str(self.files), str(self.cache), "en", False))
        self.assertEqual(got["error"], "RuntimeError: boom")
        self.assertIn("trace", got)

    def test_the_crash_of_the_run_before_goes_to_the_logs(self):
        """FedtailApp.kt leaves the trace of an uncaught exception in crash.txt: the next
        start puts it into crash.log (the bug report takes it) and says "crashed"."""
        (self.files / "crash.txt").write_text("java.lang.IllegalStateException: boom\n")
        from fedtail import diag
        with mock.patch.object(diag, "setup"), mock.patch.object(diag, "session_header"), \
                mock.patch.object(diag, "earlier_crash") as told:
            got = json.loads(self.bridge.start(str(self.files), str(self.cache), "en", False,
                                               True))
        self.assertNotIn("error", got, got.get("trace"))
        self.assertTrue(got["crashed"])
        self.assertFalse((self.files / "crash.txt").exists())
        told.assert_called_once_with("java.lang.IllegalStateException: boom\n")

    def test_where_to_get_an_account(self):
        self.bridge.start(str(self.files), str(self.cache), "en", False)
        got = self.call("state")["signup"]
        self.assertEqual(got["url"], "https://joinmastodon.org/servers")
        self.assertTrue(got["text"] and got["label"])
        self.bridge._core().cfg["net"]["signup_url"] = ""
        self.assertIsNone(self.call("state")["signup"])

    def test_login_comes_back_to_the_app(self):
        from fedtail.core import config, paths
        from fedtail.core.app import Core

        from . import fakes
        self.bridge.start(str(self.files), str(self.cache), "en", False)
        fakes.FakeApi.world = fakes.World()
        self.bridge._s["core"].shutdown()
        cfg, _ = config.validate({})
        self.bridge._s["core"] = Core(cfg, paths.resolve(None), api_class=fakes.FakeApi)
        got = self.call("login_begin", "https://example.test")
        self.assertTrue(got["redirect"])
        self.assertIn("redirect_uri=fedtail://oauth", got["url"])
        self.assertEqual(fakes.FakeApi.world.redirects, ["fedtail://oauth"])
        # the phone closed the app while the browser was out: the screen waits again
        self.assertEqual(self.call("state")["login_pending"], "https://example.test")
        # a code from elsewhere (any page or app may open fedtail://oauth): refused, and
        # the login still waits for its own
        state = parse_qs(urlsplit(got["url"]).query)["state"][0]
        for other in ("", "another's", state + "x"):
            said = json.loads(self.bridge.login_finish("good", other))
            self.assertIn("error", said, other)
            self.assertNotIn("ValueError", said["error"])
        self.assertEqual(self.call("state")["login_pending"], "https://example.test")
        self.assertFalse(self.call("state")["logged_in"])
        self.assertEqual(self.call("login_finish", "good\n", state)["acct"], "mira")
        self.assertEqual(self.call("state")["login_pending"], "")
        self.assertTrue(self.call("state")["logged_in"])
        self.assertIn("error", json.loads(self.bridge.login_begin("  ")))
        # the screen shows it under the button: words for a person, not "ValueError: …"
        said = json.loads(self.bridge.login_begin("http://example.test"))["error"]
        self.assertTrue(said)
        self.assertNotIn("ValueError", said)

    def test_a_nostr_login_needs_no_browser(self):
        from fedtail.core import config, paths, proto
        from fedtail.core.app import Core
        from fedtail.protocols.nostr import bech32
        from fedtail.protocols.nostr.api import NostrApi

        from .nostr_fakes import FakePool, pubkey
        pool = FakePool()
        real = proto.client_at
        proto.client_at = lambda server: (lambda s, t=None: NostrApi(s, t, pool=pool))
        self.addCleanup(setattr, proto, "client_at", real)
        self.bridge.start(str(self.files), str(self.cache), "en", False)
        self.bridge._s["core"].shutdown()
        cfg, _ = config.validate({})
        self.bridge._s["core"] = Core(cfg, paths.resolve(None))
        got = self.call("login_begin", bech32.npub(pubkey(5)) + " wss://relay.test")
        self.assertEqual(got["url"], "")  # the app finishes at once with the code given
        self.assertEqual(self.call("login_finish", got["code"])["acct"],
                         bech32.npub(pubkey(5)))
        self.assertTrue(self.call("state")["logged_in"])

    def test_what_is_read_is_the_windows_rule(self):
        """A card taller than the screen is read once its end shows (common/lane.seen):
        the phone counted only whole cards, and such a thread stood unread (31.10)."""
        self.demo()
        cards = [{"key": "tall", "top": -900, "bottom": 1500},  # its end on screen
                 {"key": "whole", "top": 1500, "bottom": 1800},
                 {"key": "cut", "top": 1800, "bottom": 2600},     # half under the edge
                 {"key": "past", "top": -2, "bottom": -1}]        # glimpsed, scrolled by
        got = self.call("seen", json.dumps(cards), 0, 2000, False, json.dumps(["past"]))
        self.assertEqual(sorted(got["read"]), ["past", "tall", "whole"])
        self.assertEqual(got["glimpsed"], ["cut"])
        at_end = self.call("seen", json.dumps(cards[2:3]), 0, 2000, True, "[]")
        self.assertEqual(at_end["read"], ["cut"])  # the list's end: what's on screen is read

    def test_the_overview_by_the_sidebars_sections(self):
        """The phone's overview as the windows' sidebar: the set's lanes as tiles under
        "Timelines" / "Personal", lists as rows under "Lists" (phone.overview = "lanes");
        "all" — every section tiles, "list" — none (31.10)."""
        self.demo()
        got = self.call("hub")["overview"]
        tiles = {o["key"]: o["tiles"] for o in got}
        self.assertTrue(tiles["standard"])
        self.assertTrue(tiles["personal"])
        self.assertFalse(tiles["lists"])
        self.assertIn("home", next(o for o in got if o["key"] == "standard")["names"])
        self.assertTrue(next(o for o in got if o["key"] == "lists")["title"])
        for mode, want in (("all", True), ("list", False)):
            self.bridge._core().cfg["phone"]["overview"] = mode
            self.assertTrue(all(o["tiles"] is want for o in self.call("hub")["overview"]))

    def test_a_link_to_a_clip_goes_to_the_player(self):
        """A link in a post to a .mp4 (a server that didn't take the attachment): the
        phone's own player, as the windows' (media.links_in_player)."""
        self.demo()
        got = self.call("resolve", "https://files.example/x/0ba3a335ab822c8c.mp4")
        self.assertEqual(got, {"found": "media", "kind": "video",
                               "url": "https://files.example/x/0ba3a335ab822c8c.mp4"})

    def test_demo_world_lanes_and_marks(self):
        got = json.loads(self.bridge.start(str(self.files), str(self.cache), "ru", True))
        self.assertNotIn("error", got, got.get("trace"))
        self.assertTrue(got["demo"])
        opened = self.call("open")
        self.assertEqual(opened["me"]["handle"], "mira")
        # the windows' switches the phone draws by (it drew one way whatever they said)
        me = opened["me"]
        self.assertEqual((me["media_grid"], me["alt_text"], me["gifv"], me["image_viewer"],
                          me["read_button"]), ("natural", "tooltip", "play", "internal", False))
        self.assertEqual((me["merge_pinned"], me["announcements_minutes"]), (False, 30))
        names = [x["name"] for x in opened["lanes"]]
        self.assertIn("home", names)
        lane = self.call("lane", "home", False)
        self.assertTrue(lane["posts"])
        first = lane["posts"][0]
        for key in ("id", "alias", "account", "created", "text", "unread"):
            self.assertIn(key, first)
        self.assertNotIn("<p>", first["text"])  # words, not HTML
        unread = [p["id"] for p in lane["posts"] if p["unread"]]
        self.assertTrue(unread)
        v = self.bridge.wait(-1, 0.1)  # something changed since "never"
        self.assertEqual(self.call("read", json.dumps(unread[:1])), {"ok": True})
        self.assertNotEqual(self.bridge.wait(v, 2), v)
        again = self.call("lane", "home", True)
        self.assertFalse(next(p for p in again["posts"] if p["id"] == unread[0])["unread"])
        # "mark all read", as the windows' button: the whole lane, in the core
        got = self.call("lane_read", "home")
        self.assertTrue(got["ok"])
        self.assertFalse([p for p in self.call("lane", "home", True)["posts"] if p["unread"]])
        self.assertEqual(self.call("pause", True), {"ok": True})
        self.assertEqual(self.call("pause", False), {"ok": True})
        got = self.call("refresh")  # answered when its round is over: how it went
        self.assertTrue(got["ok"])
        self.assertTrue(got["message"].startswith(("Updated", "Обновлено")), got)
        self.assertTrue((self.files / "data" / "fedtail" / "demo" / "state.db").exists())

    def demo(self):
        got = json.loads(self.bridge.start(str(self.files), str(self.cache), "en", True))
        self.assertNotIn("error", got, got.get("trace"))
        self.call("open")

    def test_a_browse_lane_is_fetched_when_opened(self):
        """The federated lane on the phone: opening it tells the core it is on screen
        (as the page's /api/active), so its server is asked — it stayed empty before."""
        self.demo()
        core = self.bridge._core()
        core.set_active_lane(None)
        self.assertEqual(self.call("lane", "federated", True).get("posts"), [])
        self.assertIsNone(core._active_lane)  # a reload of the lane on screen: not opening
        self.call("lane", "federated", False)
        self.assertEqual(core._active_lane, "federated")
        self.assertEqual(core.get_state("lane"), "federated")  # opens there next time
        core.poll_once()
        self.assertTrue(self.call("lane", "federated", True)["posts"])

    def test_thread_and_writing(self):
        self.demo()
        th = self.call("thread", "101")
        ids = [p["sid"] for p in th["posts"]]
        self.assertEqual(ids[0], "100")  # from the root, whatever was opened
        self.assertIn("103", ids)
        # window.thread_tools reaches the phone's header as "tools"; a word left out is false
        self.assertEqual(th["head"]["tools"], {"subscribe": True, "cw_all": True,
                                               "next_new": True, "refresh": True})
        self.call("setting_set", "window", "thread_tools", '["refresh"]')
        self.call("settings_apply")
        self.call("open")
        off = self.call("thread", "101")["head"]
        self.assertEqual(off["tools"], {"subscribe": False, "cw_all": False,
                                        "next_new": False, "refresh": True})
        self.assertFalse(off["next_new"])
        self.assertTrue(all("depth" in p and "number" in p and "text" in p for p in th["posts"]))
        self.assertGreater(max(p["depth"] for p in th["posts"]), 0)
        # how far in each is drawn is the model's, as everywhere (the phone kept a 6 of its own)
        from fedtail.model import indent
        self.assertEqual([p["indent"] for p in th["posts"]],
                         [indent(p["depth"]) for p in th["posts"]])
        sent = self.call("post", json.dumps({"text": "a reply from the phone",
                                             "reply_to": "103"}))
        self.assertTrue(sent["id"])
        from tests import fakes
        self.assertEqual(fakes.FakeApi.world.posted[-1][2], "103")
        liked = self.call("act", "like", "106")
        self.assertIn("text", liked)
        self.assertIn("error", json.loads(self.bridge.post(json.dumps({"text": "  "}))))

    def test_config_is_edited_in_the_app(self):
        self.demo()
        text = self.call("config_text")["text"]
        self.assertIn("[sync]", text)
        import re
        bad = json.loads(self.bridge.config_save(re.sub(
            r"(\[reading\][^\[]*?)^#?order = .*$", r'\1order = "sideways"', text,
            count=1, flags=re.M | re.S)))
        self.assertIn("error", bad)
        self.assertEqual(self.call("config_text")["text"], text)  # nothing landed
        self.assertIn("error", json.loads(self.bridge.config_save("this = is = not toml")))
        old_core = self.bridge._s["core"]
        mine = text.replace('[sync]\n', '[sync]\n# mine\n')
        self.assertEqual(self.call("config_save", mine), {"ok": True})
        self.assertIsNot(self.bridge._s["core"], old_core)  # made anew with it
        self.assertIn("# mine", self.call("config_text")["text"])

    def test_sync_from_the_phone(self):
        """The phone syncs through the place every interface draws (common/syncplace.py),
        not calls of its own: where, a round, the key shown, another key taken."""
        from fedtail.core.sync import crypto
        if not crypto.available():
            self.skipTest("needs cryptography")
        self.demo()
        self.assertEqual(self.call("page", "sync")["name"], "sync")
        meet = self.tmp / "meet"
        meet.mkdir()

        def act(*a, values=None, confirmed=False):
            return self.call("place_act", json.dumps(["sync", *a]), confirmed,
                             json.dumps(values) if values is not None else None)
        act("where", "", values={"url": "", "folder": meet.as_posix(), "webdav": ""})
        act("first", "")
        core = self.bridge._s["core"]
        self.assertEqual(core.sync_status()["backend"], "folder")
        self.assertIn("message", act("now", ""))
        key = core.sync_key()
        self.assertTrue(key)
        self.assertEqual(act("show", "", confirmed=True)["open"], {"page": "sync_key"})
        self.assertEqual(act("copykey", "")["copy"], key)
        other = crypto.key_text(crypto.new_key())
        act("take", "", values={"key": other, "password": ""})
        self.assertEqual(core.sync_key(), other)
        for gone in ("sync_status", "sync_key", "sync_join", "sync_now"):  # 0.21's own
            self.assertFalse(hasattr(self.bridge, gone), gone)

    def test_the_overview_of_lanes(self):
        self.demo()
        self.assertIn("n", self.call("older", "home"))  # "earlier": the server asked
        hub = self.call("hub")
        self.assertFalse(any(x["capped"] for s in hub["sections"] for x in s["lanes"]))
        kinds = {s["key"]: [x["name"] for x in s["lanes"]] for s in hub["sections"]}
        self.assertEqual(list(kinds)[0], "you")  # what is addressed to you comes first
        self.assertIn("to_me", kinds["you"])
        self.assertIn("home", kinds["reading"])
        self.assertIn("federated", kinds["browse"])  # no counts: only browsed
        lanes = {x["name"]: x for s in hub["sections"] for x in s["lanes"]}
        self.assertEqual(lanes["federated"]["unread"], 0)
        self.assertTrue(lanes["home"]["unread"])
        self.assertIn(":", lanes["home"]["peek"])  # who: what
        # reading in a row: only lanes with news, yours first
        self.assertEqual(hub["order"], [x for x in hub["order"] if lanes[x]["unread"]])
        self.assertLess(hub["order"].index("to_me"), hub["order"].index("home"))
        # the strip over a lane (09.11, common/sidebar.strip): the main lanes with their
        # pictures first, in the set's order; then, after them, the others with news
        strip = hub["strip"]
        main = [x["name"] for x in strip if x["main"]]
        self.assertIn("home", main)
        self.assertTrue(all(x["icon"] for x in strip if x["main"]))
        self.assertNotIn("federated", [x["name"] for x in strip])  # browsed: out
        rest = [x for x in strip if not x["main"]]
        self.assertTrue(all(lanes[x["name"]]["unread"] for x in rest))
        self.assertEqual(strip, [x for x in strip if x["main"]] + rest)
        self.assertEqual(hub["lane_strip"], "icons")
        # your tiles first when you chose them
        self.call("pin", json.dumps(["to_me", "home"]))
        main = [x["name"] for x in self.call("hub")["strip"] if x["main"]]
        self.assertEqual(main, ["to_me", "home"])
        # the lanes' pictures for it: always, a theme's set or the fallback one
        pics = self.call("pictures")
        self.assertIn("lane.home", pics)
        self.assertEqual(hub["unread"], sum(lanes[x]["unread"] for x in hub["order"]))
        # where the set puts each lane, under which of its sections (lanes.preset)
        every = sorted(lanes.values(), key=lambda x: x["pos"])
        self.assertEqual([x["pos"] for x in every], list(range(len(every))))
        self.assertLess(lanes["federated"]["pos"], lanes["home"]["pos"])  # fedtail's order
        self.assertTrue(lanes["home"]["group"])
        self.assertNotEqual(lanes["home"]["group"], lanes["to_me"]["group"])

    def test_announcements_strip(self):
        """The windows' announcement strip: the ones not dismissed, with reactions, and
        "Got it" — none at all with ui.announcements = "off"."""
        from concurrent.futures import Future

        from fedtail.model import Announcement, Reaction
        self.demo()
        done = Future()
        done.set_result([Announcement("a1", "<p>Maintenance tonight</p>", None,
                                      (Reaction("👍", 2, True),)),
                         Announcement("a2", "<p>Second</p>", None, ())])
        web = self.bridge._s["web"]
        with mock.patch.object(web.core, "announcements", return_value=done), \
                mock.patch.object(self.bridge._core(), "supports", return_value=True):
            got = self.call("announcements")
        self.assertEqual([x["id"] for x in got["items"]], ["a1", "a2"])
        first = got["items"][0]
        self.assertEqual(first["text"], "Maintenance tonight")
        self.assertIn("📢", first["head"])
        self.assertEqual(first["reactions"][0], {"name": "👍", "count": 2, "me": True})
        self.assertIn("❤️", [r["name"] for r in first["reactions"]])
        self.assertTrue(got["ok"])
        self.bridge._core().cfg["ui"]["announcements"] = "off"
        self.assertEqual(self.call("announcements")["items"], [])

    def test_quote_lines_and_reveal(self):
        self.demo()
        got = self.call("quote_lines", "@bob hello\nworld")
        self.assertTrue(got["text"].startswith(">"))
        self.assertNotIn("@bob", got["text"])
        self.assertIn("grew", self.call("reveal", "home", 0))
        self.assertIn("threads", self.call("status"))

    def test_a_quote_once_and_what_it_quotes(self):
        """The phone, as every interface: the server's "RE: <link>" line out of the text when
        the quote is drawn, and a quote that quotes too — its line in words.quote_inner."""
        self.demo()
        from tests.fakes import BOB, NEWS, FakeApi, status
        inner = status("960", NEWS, minute=58, text="the quoted one")
        inner["quote"] = {"state": "accepted", "quoted_status_id": "100"}
        st = status("961", BOB, minute=59, text="look at this")
        st["content"] += '<p class="quote-inline">RE: <a href="x">x</a></p>'
        st["quote"] = {"state": "accepted", "quoted_status": inner}
        FakeApi.world.add(st, home=True)
        self.bridge._core().poll_once()
        p = next(x for x in self.call("lane", "home", True)["posts"] if x["sid"] == "961")
        self.assertNotIn("RE:", p["text"])
        self.assertIn("look at this", p["text"])
        self.assertEqual(p["words"]["quote_inner"]["link"], "fedtail:thread/100")

    def test_a_posts_layout_reaches_the_phone_as_blocks(self):
        """feed.inline_images: the post JSON the phone gets carries the text laid out with
        its picture in place (blocks), [] for a post without; the media keep the picture's
        place (index) for the viewer, and a layout that comes later changes the post."""
        self.demo()
        posts = self.call("lane", "home", True)["posts"]
        mountains = next(x for x in posts if x["sid"] == "104")
        self.assertEqual([b["kind"] for b in mountains["blocks"]], ["text", "image", "text"])
        image = mountains["blocks"][1]
        self.assertEqual(mountains["media"][image["index"]]["alt"], image["alt"])
        self.assertIn("Горный хребет", image["alt"])
        self.assertIn("<p>", mountains["blocks"][0]["html"])
        self.assertTrue(all(x["blocks"] == [] for x in posts if x["sid"] not in ("104", "109")))

    def test_the_phones_frame_grabber_is_only_where_java_is(self):
        """core/videoframe on the phone: the system's decoder (MediaMetadataRetriever) —
        installed only where Java is; here (no Java) the core keeps its own, and the
        function itself says False, never throws."""
        self.assertIsNone(self.bridge._frame_grabber())
        self.assertFalse(self.bridge._grab_frame("https://v.example/a.mp4", self.files / "x"))
        self.assertFalse((self.files / "x").exists())
        with mock.patch.dict("sys.modules", {"java": mock.Mock()}):
            self.assertIs(self.bridge._frame_grabber(), self.bridge._grab_frame)

    def test_the_phones_grabber_takes_a_file_never_an_address(self):
        """The decoder would open the network on its own, past remote's checks: an
        address (or a missing file) is refused before Java is asked anything."""
        java = mock.MagicMock()
        video = self.files / "v.vid"
        video.write_bytes(b"x")
        with mock.patch.dict("sys.modules", {"java": java}):
            for bad in ("https://v.example/a.mp4", "http://127.0.0.1/a.mp4",
                        str(self.files / "nothing")):
                self.assertFalse(self.bridge._grab_frame(bad, self.files / "x"))
            java.jclass.assert_not_called()
            self.bridge._grab_frame(str(video), self.files / "x")  # a file: Java is asked
            java.jclass.assert_called()
        retriever = java.jclass.return_value.return_value
        retriever.setDataSource.assert_called_once_with(str(video))  # a path, no headers

    def test_a_video_my_server_wouldnt_take_is_a_video_for_the_phone(self):
        """feed.media_from_origin: the phone draws from the page's JSON — a video with the
        picture from its author's server and its own address to play, not a file line;
        with no picture anywhere: still a video (Kotlin's tile has its ▶ and no picture)."""
        self.demo()
        from tests import test_origin_media as om
        from tests.fakes import FakeApi
        core = self.bridge._core()
        FakeApi.world.add(om.post(om.PT_URI, om.unknown(om.PT_FILE), "970"), home=True)
        pic = om.post(om.MA_URI, om.unknown(om.MA_FILE), "971")
        FakeApi.world.add(pic, home=True)
        docs = {om.PT_URI: om.PEERTUBE}
        core._origin_json = lambda url: docs.get(url)
        core._origin_api_json = lambda url: None
        with mock.patch.object(core.bg, "submit", lambda f, *a: f(*a)):
            core.poll_once()
            posts = {x["sid"]: x for x in self.call("lane", "home", True)["posts"]}
        tube, bare = posts["970"]["media"][0], posts["971"]["media"][0]
        self.assertEqual((tube["kind"], tube["url"]), ("video", om.PT_FILE))
        self.assertTrue(tube["preview"])
        self.assertNotIn("file", tube)
        self.assertEqual((bare["kind"], bare["url"], bare["preview"]), ("video", om.MA_FILE, ""))

    def test_the_demo_brings_an_answer_and_the_open_thread_hears(self):
        """demo_happen (the UI tests on the emulator): someone's answer comes by a round;
        the thread open on the phone hears of it — the "threads" count its watch loop reads
        — and has it when asked again. Not in a real profile."""
        self.demo()
        before = [p["sid"] for p in self.call("thread", "101")["posts"]]
        seq = self.call("status")["threads"]
        got = self.call("demo_happen", "answer", "101", "an answer from elsewhere")
        self.assertGreater(self.call("status")["threads"], seq)
        after = [p["sid"] for p in self.call("thread", "101")["posts"]]
        self.assertNotIn(got["id"], before)
        self.assertIn(got["id"], after)
        self.bridge._s["demo"] = False
        self.assertIn("error", json.loads(self.bridge.demo_happen("answer", "101", "x")))
        self.bridge._s["demo"] = True

    def test_the_demo_brings_follow_requests(self):
        """demo_happen "requests": that many come by a round, waiting in the core."""
        self.demo()
        self.call("demo_happen", "requests", "req", "3")
        got = {a["acct"] for a in self.bridge._core().follow_requests}
        self.assertLessEqual({"req0@example.org", "req2@example.org"}, got)

    def test_no_stream_on_mobile_data_from_the_first_second(self):
        """phone.stream = "wifi": the stream started with the core and stopped only when
        the app came back; a core made anew forgot the network too."""
        got = json.loads(self.bridge.start(str(self.files), str(self.cache), "en", True))
        self.assertNotIn("error", got, got.get("trace"))
        core = self.bridge._core()
        core.cfg["phone"]["stream"] = "wifi"
        self.call("network", False)
        from tests.fakes import FakeApi
        begun = []
        FakeApi.live = lambda _api, _wake: begun.append(1) or mock.Mock()
        self.addCleanup(delattr, FakeApi, "live")
        self.call("open")
        self.assertEqual(begun, [])
        self.call("network", True)
        self.assertEqual(begun, [1])
        self.assertTrue(self.bridge._stream_wanted(core))
        self.bridge._s["wifi"] = False
        self.assertFalse(self.bridge._stream_wanted(core))
        core.cfg["phone"]["stream"] = "off"
        self.assertFalse(self.call("network", True)["stream"])

    def test_activity_is_a_lane_of_events(self):
        """Activity is a lane like any (a rule of events only): the lane brings its rows as
        events in their parts, every button a fedtail: link the phone runs through link();
        a row seen on screen goes to read() with its "event:<id>" key — its count goes."""
        self.demo()
        core = self.bridge._core()
        core.store.kv_set("activity_seen", "")  # none of it seen yet
        hub = self.call("hub")
        lanes = {x["name"]: x for s in hub["sections"] for x in s["lanes"]}
        you = next(s for s in hub["sections"] if s["key"] == "you")
        self.assertIn("activity", [x["name"] for x in you["lanes"]])  # by its rule, not name
        self.assertTrue(lanes["activity"]["unread"])
        got = self.call("lane", "activity")
        self.assertNotIn("place", got)
        self.assertNotIn("page", got)
        self.assertEqual(got["posts"], [])
        rows = {e["key"]: e["event"] for e in got["events"]}
        self.assertTrue(rows)
        self.assertTrue(all(k.startswith("event:") for k in rows))
        self.assertTrue(any(x["unread"] for x in rows.values()))
        self.assertTrue(all(u.startswith("fedtail:account/") for x in rows.values()
                            for _n, u in x["people"]))
        self.assertTrue(got["clear"])  # a lane of events only: "Clear"
        # …and no ✎ there: a new post isn't written from Activity (20.12); Home has it
        self.assertFalse(got["write"])
        self.assertTrue(self.call("lane", "home")["write"])
        # where reading starts is a row the phone has (LaneModel.start_row), never the divider
        self.assertIn(got["start"], rows)
        # a like seen on screen: seen, the count goes down by it
        before = core.unread_count("activity")
        like = next(k for k, x in rows.items() if x["kind"] == "favourite")
        self.call("read", json.dumps([like]))
        self.assertLess(core.unread_count("activity"), before)
        # a request answered by its button (a fedtail: link, as a card's ⋯ item)
        req = next(x for x in rows.values() if x["answers"])
        self.assertTrue(self.call("link", req["answers"][0][0]).get("refresh"))
        self.assertEqual(core.follow_requests, [])
        # × hides a row
        other = next(x for k, x in rows.items() if k != like and not x["answers"])
        self.call("link", other["hide"])
        after = {e["key"] for e in self.call("lane", "activity")["events"]}
        self.assertEqual(len(after), len(rows) - 2)  # the answered request, the hidden row
        # "mark all read" over the lane: its events all seen
        self.call("read", "[]", "activity")
        self.assertEqual(core.unread_count("activity"), 0)
        # "Clear": asked first, then every notification goes
        self.assertIn("confirm", self.call("lane_clear", "activity"))
        self.assertEqual(self.call("lane_clear", "activity", True), {"refresh": True})
        self.assertNotIn("requests", lanes)  # requests are in Activity (no lane of their own)

    def test_the_command_line_is_off_on_the_phone_unless_asked(self):
        self.demo()
        self.assertFalse(self.call("open")["me"]["command_line"])
        text = self.call("config_text")["text"]
        self.assertEqual(self.call("config_save", text + "\n"), {"ok": True})
        self.assertFalse(self.call("open")["me"]["command_line"])  # the file didn't say
        self.assertIn("command_line = false", text)  # written into the file, once
        on = text.replace("command_line = false", "command_line = true", 1)
        self.assertEqual(self.call("config_save", on), {"ok": True})
        self.assertTrue(self.call("open")["me"]["command_line"])
        alias = self.call("lane", "home", False)["posts"][0]["alias"]
        self.assertIn(alias, self.call("command_preview", f"#{alias} hello")["text"])
        got = self.call("command", f"#{alias}", False)
        self.assertTrue(got["ok"])
        self.assertIn("thread", got["open"])

    def test_the_phone_asks_to_spare_memory(self):
        """08.11: onTrimMemory — phone.free_memory says when: "background" once out of
        sight, "low" only when short, "off" never; the lanes come back as they were."""
        self.demo()
        core = self.bridge._core()
        before = self.call("lane", "home")
        core.lane_entries("home")
        self.assertTrue(core._lane_cache)
        kept = dict(core._lane_cache)
        self.assertEqual(self.call("trim_memory", 5)["lanes"], 0)  # running, moderate
        self.assertGreater(self.call("trim_memory", 20)["lanes"], 0)  # out of sight
        # dropped: what is there now the demo's own poll made anew meanwhile (it raced
        # an emptiness check, CI 19.11), never the entries kept before
        self.assertFalse([k for k, v in core._lane_cache.items() if kept.get(k) is v])
        self.assertEqual([p["id"] for p in self.call("lane", "home")["posts"]],
                         [p["id"] for p in before["posts"]])
        core.cfg["phone"]["free_memory"] = "low"
        core.lane_entries("home")
        self.assertEqual(self.call("trim_memory", 20)["lanes"], 0)
        self.assertGreater(self.call("trim_memory", 15)["lanes"], 0)  # running critical
        core.cfg["phone"]["free_memory"] = "off"
        core.lane_entries("home")
        self.assertEqual(self.call("trim_memory", 80)["lanes"], 0)

    def test_a_cards_menu_and_links(self):
        self.demo()
        got = self.call("open")
        self.assertEqual(got["me"]["overview"], "lanes")
        self.assertEqual(got["me"]["layout"], "auto")
        # a long press on a post's words selects them (10.11: the menu took it, nothing
        # could be copied); "menu" — as before
        self.assertEqual(got["me"]["hold_text"], "select")
        self.assertIn("expand_cw", got["me"])  # ui.expand_cw / ui.arts_mode: CWs open
        # the ⋮ by a card and the numbers by its buttons (ui.post_buttons, ui.post_counts)
        self.assertIs(got["me"]["post_more"], True)
        self.assertIs(got["me"]["post_counts"], True)
        # the parts of a card (ui.post_parts) reach the phone with the rest of me()
        from fedtail.core import config
        self.assertEqual(got["me"]["post_parts"], list(config.POST_PARTS))
        # the tools over a lane and beside the lanes (ui.lane_tools, ui.sidebar_parts) too
        self.assertEqual(got["me"]["lane_tools"], list(config.LANE_TOOLS))
        self.assertEqual(got["me"]["sidebar_parts"], list(config.SIDEBAR_PARTS))
        m = self.call("menu", "103")
        self.assertIn("subscribed", m)
        self.assertIn("url", m)
        self.assertTrue(self.call("thread_act", "sub", "103")["message"])
        self.assertTrue(self.call("menu", "103")["subscribed"])
        self.assertIn("found", self.call("resolve", "https://nowhere.example/@x/1"))
        self.assertIn("error", json.loads(self.bridge.thread_act("sideways", "103")))
        # a long press on a #tag: the windows' menu of it (common/links.tag_menu, 02.11)
        items = self.call("tag_menu", "fedtail:tag/cats")["items"]
        self.assertEqual([x["url"].split("/")[0] for x in items],
                         ["fedtail:tagall", "fedtail:followtag", "fedtail:place",
                          "fedtail:mutetag"])
        self.assertIn("message", self.call("link", items[-1]["url"]))  # muted, said so
        # the phone's sheet (09.11): the tools on top (with their pictures), the rest grouped
        sheet = self.call("post_menu", "103", True)
        self.assertTrue(sheet["tools"])
        self.assertTrue(all(t["picture"] for t in sheet["tools"]))
        tools = {t["url"] or t["text"] for t in sheet["tools"]} - {""}
        self.assertFalse([i for i in sheet["items"] if (i["url"] or i["text"]) in tools])
        # the buttons under a card: the core's list (common/actions.button_words), which
        # the phone draws — it had its own, in its own order (24.11); the row it shows
        # goes with the menu's question: what a lane took off it is in the menu then
        home = self.call("lane", "home")["posts"]
        self.assertTrue(home)
        usual = ["reply", "like", "boost", "thread", "bookmark"]
        for x in home:
            self.assertEqual(x["buttons"], [w for w in usual
                                            if w != "boost" or x["can_boost"]])

        def labels(m):
            return [i["label"] for i in m["items"]] + \
                [j["label"] for i in m["items"] for j in i.get("items") or ()]
        self.assertNotIn("Favourite", labels(self.call("post_menu", "103", True)))
        self.assertIn("Favourite",
                      labels(self.call("post_menu", "103", True, "reply,boost,thread")))
        self.assertTrue([i for i in sheet["items"] if i["kind"] == "submenu"])
        flat = self.call("post_menu", "103")  # as before: everything, one list
        self.assertFalse([i for i in flat["items"] if i["kind"] == "submenu"])
        self.assertIn("tool.open", self.call("pictures"))
        # a tap: the menu too (reading.tag_click = "menu"); else none — the tag opens
        self.assertTrue(self.call("tag_menu", "fedtail:tag/cats", True)["items"])

    def test_pinned_lanes_come_as_tiles_in_their_order(self):
        self.demo()
        self.assertEqual(self.call("hub")["pinned"], [])  # none: every counted lane
        self.assertEqual(self.call("pin", '["home", "list:L1", "nowhere", "to_me"]'),
                         {"ok": True})
        self.assertEqual(self.call("hub")["pinned"], ["home", "list:L1", "to_me"])
        self.assertEqual(self.bridge._s["core"].pinned_tiles()[0], "home")  # the core's

    def test_the_settings_page(self):
        self.demo()
        got = self.call("settings")
        titles = [c["title"] for c in got["main"]]
        self.assertTrue(titles)
        # two levels (common/settings.py): the Presets and the basic ones, then the rest
        self.assertEqual([n for n, _w in got["levels"]], ["main", "advanced"])
        self.assertEqual(got["level"], "main")
        self.assertTrue(got["level_tip"] and got["advanced_mark"])
        main = {(o["section"], o["key"]) for c in got["main"] for o in c["options"]}
        rest = {(o["section"], o["key"]) for c in got["advanced"] for o in c["options"]}
        self.assertIn(("lanes", "preset"), main)
        self.assertIn(("appearance", "language"), main)
        self.assertIn(("window", "command_line"), rest)
        self.assertFalse(main & rest)
        opts = {(o["section"], o["key"]): o
                for c in got["main"] + got["advanced"] for o in c["options"]}
        self.assertNotIn(("web", "port"), opts)  # the desktop's browser: not here
        self.assertNotIn(("appearance", "gtk_headerbar"), opts)  # the windows' own
        self.assertNotIn(("appearance", "font"), opts)
        self.assertIn(("appearance", "language"), opts)
        self.assertIn(("sync", "url"), opts)  # a chapter of its own
        order = opts[("reading", "order")]
        self.assertEqual(order["kind"], "choice")
        self.assertIn("newest_first", [v for v, _w in order["choices"]])
        self.assertTrue(order["title"] and order["about"])
        self.assertEqual(opts[("window", "command_line")]["value"], False)  # the phone's
        self.assertEqual(opts[("phone", "overview")]["kind"], "choice")
        # what the phone heeds is offered, not left to Config (02.11)
        for place in (("card", "bookmark_button"), ("card", "post_buttons"),
                      ("card", "post_counts"), ("card", "post_parts"),
                      ("window", "lane_tools"), ("window", "sidebar_parts"),
                      ("window", "thread_tools"), ("window", "profile_tools"),
                      ("card", "visibility_mark"), ("card", "char_count"), ("accounts", "act_as"),
                      ("window", "icon_count"), ("media", "links_in_player")):
            self.assertIn(place, opts)
        self.assertNotIn(("media", "image_viewer"), opts)  # the windows' viewer only
        before = self.bridge._s["core"]
        self.assertEqual(self.call("setting_set", "reading", "order", '"newest_first"')["value"],
                         "newest_first")
        self.assertIn('order = "newest_first"', self.call("config_text")["text"])
        bad = json.loads(self.bridge.setting_set("reading", "order", '"sideways"'))
        self.assertIn("error", bad)
        self.assertIn('order = "newest_first"', self.call("config_text")["text"])  # kept
        self.assertEqual(self.call("setting_set", "phone", "overview", '"list"')["value"],
                         "list")
        self.assertEqual(self.call("setting_set", "phone", "overview", "null")["value"],
                         "lanes")  # the default again
        self.assertIs(self.bridge._s["core"], before)  # not remade at every tap…
        self.assertEqual(self.call("settings_apply"), {"restarted": True})  # …but on leaving
        self.assertIsNot(self.bridge._s["core"], before)
        self.assertEqual(self.call("settings_apply"), {"restarted": False})

    def test_the_settings_page_offers_the_looks(self):
        """"Look: Full · Minimal" at the top of the settings page: the bridge says which
        looks there are and which is on; choosing one writes its keys into the file and
        the core is made anew once, on leaving the page."""
        self.demo()
        got = self.call("settings")
        self.assertEqual([n for n, _w in got["looks"]], ["full", "standard", "minimal"])
        self.assertEqual(got["look"], "full")
        self.assertTrue(got["look_label"] and got["look_tip"])
        # the core says over which chapter they stand: the main level's Presets, no other
        self.assertEqual([c["looks"] for c in got["main"]][:1], [True])
        self.assertEqual(sum(c["looks"] for c in got["main"] + got["advanced"]), 1)
        before = self.bridge._s["core"]
        done = self.call("settings_look", "minimal")
        self.assertEqual(done["look"], "minimal")
        self.assertTrue(done["message"])
        text = self.call("config_text")["text"]
        self.assertIn("post_buttons = []", text)
        self.assertEqual(self.call("settings")["look"], "minimal")
        self.assertIs(self.bridge._s["core"], before)  # not remade at the tap…
        self.assertEqual(self.call("settings_apply"), {"restarted": True})  # …but on leaving
        self.assertEqual(self.call("settings_look", "full")["look"], "full")
        self.assertIn("error", json.loads(self.bridge.settings_look("huge")))

    def test_the_new_options_are_written_in_from_the_phone(self):
        """No terminal on a phone for --update-config: a config written by an older
        version never got the new options (a tester, 01.12). The settings page says how
        many the file lacks, and writes them in."""
        from fedtail.core import config
        self.demo()
        f = self.bridge._s["web"].core.paths.config_file
        full = config.example_text(config.language_of(f.read_text("utf-8")))
        f.write_text(full.replace("\nnet_quiet_minutes = 15\n", "\n", 1), "utf-8")
        got = self.call("settings")
        self.assertEqual(got["news"], 1)
        self.assertTrue(got["news_button"])
        self.assertTrue(self.call("settings_update")["message"])
        self.assertIn("net_quiet_minutes = 15", f.read_text("utf-8"))
        got = self.call("settings")
        self.assertEqual((got["news"], got["news_button"]), (0, ""))

    def test_the_self_check(self):
        self.demo()
        steps = json.loads(self.bridge.selfcheck_steps())
        self.assertIn("lanes", steps)
        results = []
        # the made-up world's pictures (core/remote.py asks through a session of its own)
        with mock.patch("requests.Session.get") as get:
            r = get.return_value  # what core/remote.py reads of an answer: streamed
            r.__enter__.return_value = r
            r.is_redirect, r.headers, r.status_code = False, {}, 200
            r.iter_content.return_value = [b"x" * 2048]
            for name in steps:
                r = json.loads(self.bridge.selfcheck_step(name))
                self.assertEqual(r["name"], name)
                self.assertIn("ms", r)
                results.append(r)
        bad = [r for r in results if not r["ok"]]
        self.assertEqual(bad, [], bad)
        self.assertIn("home", next(r for r in results if r["name"] == "lanes")["detail"])
        got = self.call("selfcheck_report", json.dumps(results),
                        json.dumps({"device": "Pixel 8", "android": "16"}))
        import tarfile
        with tarfile.open(got["path"]) as tar:
            names = tar.getnames()
            text = tar.extractfile("logs/selfcheck.txt").read().decode()
        self.assertIn("Pixel 8", text)
        self.assertIn("system.txt", names)
        self.assertFalse(any(n.endswith(("auth.json", "state.db")) for n in names))
        self.assertFalse(json.loads(self.bridge.selfcheck_step("nowhere"))["ok"])


class BridgePlacesTest(_Base):
    """The doors the phone's generic screens use: every place, a card's whole ⋯ menu,
    a profile and its buttons, attachments, polls, the editor's facts."""

    def test_every_place_is_data(self):
        self.demo()
        menu = self.call("places")
        names = [x["name"] for x in menu]
        for n in ("search", "lists", "silence", "server", "help", "accounts", "remote"):
            self.assertIn(n, names)
        pg = self.call("page", "lists")
        for key in ("title", "rows", "form", "submit", "more", "empty", "tabs"):
            self.assertIn(key, pg)
        made = self.call("place_act", json.dumps(["lists", "new", ""]), False,
                         json.dumps({"title": "С телефона"}))
        self.assertTrue(made.get("refresh") or made.get("message"))
        titles = [r["title"] for r in self.call("page", "lists")["rows"]]
        self.assertIn("С телефона", titles)
        tag = self.call("page", "tag", "fedi")
        posts = [r["post"] for r in tag["rows"] if r.get("post")]
        self.assertTrue(all("text" in p for p in posts))
        self.assertIn("error", json.loads(self.bridge.page("nowhere")))

    def test_a_refused_token_is_said(self):
        """A round's 401: status() carries it ({title, text, button}) for the phone to
        say once and open Accounts, as the web page does."""
        self.demo()
        self.assertIsNone(self.call("status")["auth_failed"])
        self.call("demo_happen", "token_refused", "", "")
        got = self.call("status")["auth_failed"]
        self.assertEqual(set(got), {"title", "text", "button"})
        self.assertIn("log in again", got["text"])
        self.assertEqual(got["button"], "Log in again…")

    def test_the_core_asks_first(self):
        """The core's question comes with status(), once answered it is over."""
        self.demo()
        self.assertIsNone(self.call("status")["ask"])
        self.bridge._core().emit("ask_first", {"what": "follow_list", "id": "7", "who": "@bob",
                                               "title": "T", "text": "Q", "yes": "Begin"})
        ask = self.call("status")["ask"]
        self.assertEqual((ask["title"], ask["yes"]), ("T", "Begin"))
        self.assertEqual(self.call("ask_answer", ask["n"], False), {})
        self.assertIsNone(self.call("status")["ask"])

    def test_about_checks_for_updates(self):
        """About on the phone (the common place): the "Updates" row, "Check now" asks
        the website at once — but never from the demo's made-up world."""
        self.demo()
        row = next(r for r in self.call("page", "about")["rows"] if r["key"] == "update")
        self.assertIn("Not checked yet", row["title"])
        self.assertEqual([b["label"] for b in row["buttons"]], ["Check now"])
        asked = []
        with mock.patch("fedtail.core.remote.get_json",
                        lambda *a, **k: asked.append(a) or {"version": "9.0.0"}):
            got = self.call("place_act", json.dumps(["about", "check", ""]))
            self.assertEqual(asked, [])  # example.test: not counted
            self.assertIn("Not checked yet", got["message"])
            self.bridge._s["core"]._own_hosts = lambda: {"social.real-server.org"}
            got = self.call("place_act", json.dumps(["about", "check", ""]))
        self.assertTrue(got["message"].startswith("A new version is out: 9.0.0"))
        row = next(r for r in self.call("page", "about")["rows"] if r["key"] == "update")
        self.assertEqual(len(row["buttons"]), 2)

    def test_a_cards_whole_menu(self):
        self.demo()
        m = self.call("post_menu", "103")
        kinds = {i["kind"] for i in m["items"]}
        self.assertIn("link", kinds)
        # (no bookmark here: the button under the card has it — 08.11)
        self.assertFalse([i for i in m["items"] if i["url"].startswith("fedtail:bookmark/")])
        sub = next(i for i in m["items"] if i["url"].startswith(("fedtail:sub/",
                                                                  "fedtail:unsub/")))
        got = self.call("link", sub["url"])
        self.assertTrue(got.get("message") or got.get("refresh"))
        mute = next(i for i in m["items"] if i["url"].startswith("fedtail:mute/"))
        ask = self.call("link", mute["url"])
        self.assertIn("choose", ask)  # how long first
        key = ask["choose"]["options"][1]["key"]
        done = self.call("link", mute["url"], False, json.dumps({"key": key, "ticked": True}))
        self.assertTrue(done.get("message"))

    def test_a_profile_and_its_buttons(self):
        self.demo()
        p = self.call("post_menu", "103")
        author = self.call("lane", "home", True)["posts"][0]["account"]["id"]
        prof = self.call("account", author)
        for key in ("account", "relation", "actions", "posts", "shows"):
            self.assertIn(key, prof)
        self.assertTrue(all("text" in x for x in prof["posts"]))
        keys = [a["key"] for a in prof["actions"]]
        self.assertTrue(keys)
        # window.profile_tools: the Python side names the buttons, the phone draws them
        self.call("setting_set", "window", "profile_tools", '["copy_handle"]')
        self.call("settings_apply")
        self.call("open")
        again = self.call("account", author)
        self.assertEqual([a["key"] for a in again["actions"]], ["edit_profile", "copy_handle"])
        self.call("setting_set", "window", "profile_tools", "[]")
        self.call("settings_apply")
        self.call("open")
        self.assertEqual([a["key"] for a in self.call("account", author)["actions"]],
                         ["edit_profile"])
        media = self.call("account", author, "media")
        self.assertTrue(any(s["on"] and s["key"] == "media" for s in media["shows"]))
        self.assertTrue(p)

    def test_attachments_polls_and_the_editor(self):
        self.demo()
        pic = self.cache / "picked.png"
        pic.write_bytes(b"\x89PNG fake")
        up = self.call("upload", str(pic), "cat.png")
        self.assertTrue(up["token"].endswith(".png"))
        self.assertFalse(pic.exists())  # the cache's copy goes
        sent = self.call("post", json.dumps({"text": "with a cat", "media": [
            {"token": up["token"], "alt": "a cat"}]}))
        self.assertTrue(sent["id"])
        from tests import fakes
        self.assertEqual(fakes.FakeApi.world.uploads[-1][1], "a cat")
        ed = self.call("editor")
        for key in ("limit", "languages", "visibility", "poll_lengths"):
            self.assertIn(key, ed)
        self.assertIn("n", self.call("compose_check", json.dumps({"text": "hello"})))


    def test_the_editor_parts_and_the_counter_reach_the_phone(self):
        """post.editor_parts and post.char_counter come with the editor's facts; a check of
        the text says whether the count shows and the line over the limit without it."""
        from fedtail.core import config
        self.demo()
        ed = self.call("editor")
        self.assertEqual(ed["parts"], list(config.EDITOR_PARTS))
        self.assertEqual(ed["char_counter"], "always")
        self.assertNotIn("counter_near", ed)
        self.assertIs(self.call("compose_check", json.dumps({"text": "hi"}))["counter"], True)
        self.bridge._core().cfg["post"]["editor_parts"] = ["poll"]
        self.bridge._core().cfg["post"]["char_counter"] = "off"
        ed = self.call("editor")
        self.assertEqual((ed["parts"], ed["char_counter"]), (["poll"], "off"))
        got = self.call("compose_check", json.dumps({"text": "x" * (ed["limit"] + 5)}))
        self.assertIs(got["counter"], False)
        self.assertIn(str(ed["limit"]), got["over_line"])
        self.assertEqual(self.call("compose_check", json.dumps({"text": "hi"}))["over_line"], "")

    def test_the_lane_strip_off_and_the_thread_reply_bar_reach_the_phone(self):
        """phone.lane_strip = "off" comes with the hub, phone.thread_reply_bar with me; both
        are on the phone's settings page and the config accepts "off"."""
        from fedtail.core import config
        self.demo()
        core = self.bridge._core()
        self.assertEqual(self.call("hub")["lane_strip"], "icons")
        self.assertIs(self.call("open")["me"]["thread_reply_bar"], True)
        core.cfg["phone"]["lane_strip"] = "off"
        core.cfg["phone"]["thread_reply_bar"] = False
        self.assertEqual(self.call("hub")["lane_strip"], "off")
        self.assertIs(self.call("open")["me"]["thread_reply_bar"], False)
        cfg, errors = config.validate({"phone": {"lane_strip": "off", "thread_reply_bar": False}})
        self.assertEqual(errors, [])
        self.assertEqual(cfg["phone"]["lane_strip"], "off")
        got = self.call("settings")
        keys = {(o["section"], o["key"]) for ch in got["main"] + got["advanced"]
                for o in ch["options"]}
        self.assertIn(("phone", "lane_strip"), keys)
        self.assertIn(("phone", "thread_reply_bar"), keys)

    def test_the_picture_editor(self):
        """"Edit the picture…" on the phone (a tester, 102): the facts and words with the
        editor's, the core's preview, the edit applied — a new token, the file cropped."""
        import base64

        from fedtail.frontends.common import imageedit
        if not imageedit.available():
            self.skipTest("no Pillow")
        from PIL import Image

        self.demo()
        pic = self.cache / "picked.jpg"
        Image.new("RGB", (120, 80), "#a03030").save(pic, "JPEG")
        up = self.call("upload", str(pic), "upload-1.jpg")
        facts = self.call("editor")["image_edit"]
        self.assertIn(".jpg", facts["exts"])
        self.assertTrue(facts["words"]["img_pen"])
        self.assertIs(facts["button"], True)  # post.picture_edit_button
        self.bridge._core().cfg["post"]["picture_edit_button"] = False
        self.assertIs(self.call("editor")["image_edit"]["button"], False)
        self.bridge._core().cfg["post"]["picture_edit_button"] = True
        shown = self.call("image_preview", json.dumps(
            {"token": up["token"], "edit": {"rotate": 270, "contrast": 2}}))
        self.assertTrue(base64.b64decode(shown["png"]).startswith(b"\x89PNG"))
        self.assertEqual((shown["width"], shown["height"]), (80, 120))
        done = self.call("image_apply", json.dumps({"token": up["token"], "edit": {
            "crop": [0.5, 0.5, 1, 1],
            "marks": [{"kind": "pen", "points": [[0, 0], [0.4, 0.2], [0.9, 0.9]]},
                      {"kind": "text", "points": [[0.1, 0.1]], "text": "here"}]}}))
        self.assertNotEqual(done["token"], up["token"])
        web = self.bridge._s["web"]
        with Image.open(web.upload_path(done["token"])) as im:
            self.assertEqual(im.size, (60, 40))
        bad = json.loads(self.bridge.image_apply(json.dumps({"token": "../auth.json"})))
        self.assertIn("error", bad)
        sent = self.call("post", json.dumps({"text": "edited", "media": [
            {"token": done["token"], "alt": "a red one"}]}))
        self.assertTrue(sent["id"])


class BridgeNotesTest(_Base):
    """The phone's notification shade: what the windows notify about, by a round in the
    background as well as while the app is open."""

    def test_a_background_round_brings_the_notes(self):
        self.demo()
        from tests.fakes import BOB, FakeApi, status
        first = self.call("notes", -1)
        self.assertEqual(first["notes"], [])  # a page that just opened: nothing old
        self.assertEqual(first["errors"], [])  # the core's errors: on the screen
        FakeApi.world.add(status("950", BOB, "100", "ME", minute=59, text="ping from the test"),
                          mention=True)
        got = self.call("background_round", first["n"])
        self.assertTrue(any("ping from the test" in n["body"] for n in got["notes"]), got)
        again = self.call("notes", got["n"])
        self.assertEqual(again["notes"], [])  # said once
        lane = got["notes"][0]["lane"]  # the app open on that lane: quiet about it
        self.assertEqual(self.call("notes", first["n"], lane)["notes"], [])
        self.assertTrue(self.call("notes", first["n"], "home")["notes"])  # not the others

    def test_ready_makes_the_core_once(self):
        # the app's own log (diag) stays off here: its file would outlive the test's
        # folder in the process's logger (Windows then can't write it: a Traceback)
        self.bridge._s["logging"] = True
        got = self.call("ready", str(self.files), str(self.cache), "en")
        self.assertFalse(got["logged_in"])  # no account yet: nothing to ask the server
        core = self.bridge._s["core"]
        self.call("ready", str(self.files), str(self.cache), "en")
        self.assertIs(self.bridge._s["core"], core)
        self.assertEqual(self.call("background_round", 0)["notes"], [])

    def test_a_round_in_a_process_the_system_made(self):
        """The app closed: the system wakes a process for the round — the core comes up
        without the screens, connects, asks once; the screens then still get a poller."""
        got = json.loads(self.bridge.start(str(self.files), str(self.cache), "en", True))
        self.assertNotIn("error", got)
        core = self.bridge._s["core"]
        self.assertIsNone(core.me)
        self.call("background_round", 0)
        self.assertIsNotNone(core.me)
        self.assertIsNone(getattr(core, "_poller", None))
        self.call("open")
        self.assertIsNotNone(core._poller)


class BridgeSlowServerTest(_Base):
    """23.11: one slow answer at the start showed "The core didn't start" and stayed;
    now open() says it, and the app connects again (as the windows), or logs in anew."""

    def test_open_while_the_server_is_slow(self):
        from concurrent.futures import Future
        got = json.loads(self.bridge.start(str(self.files), str(self.cache), "en", True))
        self.assertNotIn("error", got)
        core = self.bridge._s["core"]

        def failing(text):
            f = Future()
            f.set_exception(TimeoutError(text))
            return f
        with mock.patch.object(core, "connect", return_value=failing("Read timed out")):
            got = json.loads(self.bridge.open())
        self.assertIn("Read timed out", got["error"])
        self.assertEqual(got["again"], 20)
        self.assertFalse(got["relogin"])
        with mock.patch.object(core, "connect", return_value=failing("HTTP 401: x")), \
                mock.patch.object(core, "logout") as out:
            got = json.loads(self.bridge.open())
        self.assertTrue(got["relogin"])
        out.assert_called_once_with(revoke=False)
        self.assertTrue(self.call("open")["lanes"])  # the server back: it comes up


class BridgeQuickStartTest(_Base):
    """13.12, the author: the phone's start was very long — open() waited for the whole
    first poll round (every lane from the network) on every start. With posts kept from
    before, the lanes open on them at once and the round fills them in place."""

    def test_a_start_with_posts_kept_does_not_wait_for_the_round(self):
        import time
        self.demo()  # the first start: the round is waited for, the store filled
        core = self.bridge._s["core"]
        self.assertTrue(core.store.has_items())
        self.bridge._s["core"] = None  # the app started anew on the same files
        got = json.loads(self.bridge.start(str(self.files), str(self.cache), "en", True))
        self.assertNotIn("error", got)
        core = self.bridge._s["core"]
        never = mock.patch.object(core, "start_polling")  # a round that never comes in
        with never:
            t = time.monotonic()
            got = self.call("open")
        self.assertLess(time.monotonic() - t, 10)  # not the 60 s the round was given
        self.assertTrue(got["lanes"])

    def test_the_starting_screen_hears_what_is_waited_for(self):
        """stage(): the words under the opossum — the server, then the lanes' round."""
        from fedtail import i18n
        self.addCleanup(i18n.setup, i18n.current_language())
        got = json.loads(self.bridge.stage())
        self.assertTrue(got["text"])  # no core yet: "starting"
        json.loads(self.bridge.start(str(self.files), str(self.cache), "en", True))
        i18n.setup("en")
        self.assertIn("Connecting to", self.call("stage")["text"])
        self.call("open")
        self.assertTrue(self.call("stage")["text"])

    def test_kept_lanes_are_made_before_the_round(self):
        """With posts kept, the first screen's lanes are made before the poller starts:
        beside a round each was made again and again (22.12: 10 s of a phone's start)."""
        self.demo()
        core = self.bridge._s["core"]
        order = []
        with mock.patch.object(self.bridge, "_kept_posts", return_value=True), \
                mock.patch.object(self.bridge._s["web"], "lanes",
                                  side_effect=lambda: order.append("lanes") or []), \
                mock.patch.object(core, "_poller", None), \
                mock.patch.object(core, "start_polling",
                                  side_effect=lambda: order.append("round")):
            got = json.loads(self.bridge.open())
        self.assertEqual(got.get("lanes"), [])
        self.assertEqual(order[:2], ["lanes", "round"])
        self.assertEqual(order.count("lanes"), 1)

    def test_the_first_start_waits_for_the_round(self):
        got = json.loads(self.bridge.start(str(self.files), str(self.cache), "en", True))
        self.assertNotIn("error", got)
        self.assertFalse(self.bridge._kept_posts(self.bridge._s["core"]))
        self.call("open")
        self.assertTrue(self.bridge._kept_posts(self.bridge._s["core"]))


class BridgeAccountsTest(_Base):
    """Another account on the phone: the windows' place "accounts" — switching makes
    that profile's core the bridge's, the screens start again on it."""

    def test_the_settings_speak_of_the_phone(self):
        """The settings page's explanations are the config file's — the desktop's: none
        shown on the phone sends the reader to ~/.config, the tray or a command."""
        self.demo()
        got = self.call("settings")
        abouts = {(o["section"], o["key"]): o["about"]
                  for ch in got["main"] + got["advanced"] for o in ch["options"]}
        for place in self.bridge.PHONE_ABOUT:
            self.assertIn(place, abouts)  # (renamed in the file: the table goes stale)
        for place, about in abouts.items():
            for word in ("~/", "--install-desktop", "--lanes-to-config"):
                self.assertNotIn(word, about, place)

    def test_a_folded_branch_is_remembered_when_asked(self):
        """threads.remember_folded on the phone: what it folds comes back with the thread."""
        self.demo()
        got = self.call("thread", "101")
        root = got["posts"][0]["id"]
        head = next(p["id"] for p in got["posts"] if p.get("branch"))
        self.assertEqual((got["folded"], got["remember_folded"]), ([], False))
        self.bridge._core().cfg["feed"]["remember_folded"] = True
        self.call("thread_fold", root, json.dumps([head]))
        got = self.call("thread", "101")
        self.assertEqual((got["folded"], got["remember_folded"]), ([head], True))

    def test_what_the_emulators_tests_ask_of_the_demo(self):
        """demo_happen's "post" and "slow": what FlowTest's double tap and
        "all read in two lanes" stand on."""
        self.demo()
        unread = lambda: {x["name"]: x["unread"] for x in self.call("lanes")}  # noqa: E731
        before = unread()["home"]
        for i in range(3):
            self.call("demo_happen", "post", "101", f"news {i}")
        self.assertEqual(unread()["home"], before + 3)
        from tests.fakes import FakeApi
        real = FakeApi.favourite
        self.addCleanup(setattr, FakeApi, "favourite", real)
        self.call("demo_happen", "slow", "favourite", "0.01")
        self.call("act", "like", "101")
        self.assertEqual(self.call("demo_happen", "slow", "favourite", "0")["id"], "1")
        self.assertIs(FakeApi.favourite, real)

    def test_a_mention_is_a_note_for_the_shade(self):
        """What the emulator's test of the shade stands on: someone writes to me — notes()
        has it for the notification, with its lane to open."""
        self.demo()
        n = self.call("notes", -1)["n"]
        self.call("demo_happen", "mention", "101", "a word for the shade")
        got = self.call("notes", n)
        self.assertTrue(got["enabled"])
        self.assertTrue(any("a word for the shade" in x["body"] for x in got["notes"]), got)
        self.assertTrue(all(x["lane"] for x in got["notes"]))

    def test_switching_to_another_account(self):
        self.demo()
        from fedtail.core import auth, paths
        where = paths.resolve("second")
        where.ensure()
        auth.save(where.auth_file, {"server": self.bridge.DEMO_SERVER, "token": "demo2"})
        names = [r["key"] for r in self.call("page", "accounts")["rows"]]
        self.assertIn("second", names)
        before = self.bridge._s["core"]
        self.assertIsNone(self.bridge._last_profile())
        got = self.call("place_act", json.dumps(["accounts", "switch", "second"]), False)
        self.assertTrue(got.get("reload"), got)
        self.assertIsNone(self.bridge._last_profile())  # the demo's switch isn't kept
        now = self.bridge._s["core"]
        self.assertIsNot(now, before)
        self.assertEqual(now.paths.profile, "second")
        self.assertTrue(self.call("open")["lanes"])  # the screens come up on it
        # …and it stays the account through a rebuild of the core (a setting changed, the
        # config saved): that made the core anew for the first account again (24.11)
        self.bridge._make(True)
        self.assertEqual(self.bridge._s["core"].paths.profile, "second")

    def test_the_account_switched_to_is_the_one_next_time(self):
        """One icon on the phone: the app closed by the system comes back on the account
        it was switched to, not on the main one — while that account is there."""
        self.demo()
        from fedtail.core import auth, paths
        where = paths.resolve("second")
        where.ensure()
        auth.save(where.auth_file, {"server": self.bridge.DEMO_SERVER, "token": "demo2"})
        self.bridge._s["demo"] = False  # (a real account's switch; the world stays made up)
        self.addCleanup(self.bridge._s.__setitem__, "demo", True)
        got = self.call("place_act", json.dumps(["accounts", "switch", "second"]), False)
        self.assertTrue(got.get("reload"), got)
        self.assertEqual(self.bridge._last_profile(), "second")
        for bad in ("gone", "../second", "main-profile", ""):
            (self.files / self.bridge.LAST_FILE).write_text(bad + "\n", "utf-8")
            self.assertIsNone(self.bridge._last_profile(), bad)

    def test_wait_never_raises_and_the_tiles_come_once_each(self):
        self.demo()
        web = self.bridge._s["web"]
        self.bridge._s["web"] = None  # (the core being made anew meanwhile)
        try:
            self.assertEqual(self.bridge.wait(7, 0), 7)
        finally:
            self.bridge._s["web"] = web
        core = self.bridge._s["core"]
        core.set_pinned_tiles(["home", "home", "to_me"])
        self.assertEqual(self.call("hub")["pinned"], ["home", "to_me"])


class BridgeDeviceTranslatorTest(_Base):
    """The phone's Offline Translator (DeviceTranslator.kt) seen from the bridge: offered
    to the core only where Java is, its errors said in the reader's words."""

    def test_offered_and_its_errors_said(self):
        import sys
        import types

        from fedtail import i18n
        from fedtail.core import translate
        from fedtail.core.sync import backends
        old = translate.DEVICE
        self.addCleanup(setattr, translate, "DEVICE", old)
        # _device_on offers the phone's folders too: put back, or a later test's
        # content:// folder would reach for Java
        self.addCleanup(setattr, backends, "CONTENT_TREE", backends.CONTENT_TREE)
        self.bridge._device_on()  # no Java here: nothing offered
        self.assertIs(translate.DEVICE, old)
        answers = {}

        class Kt:
            @staticmethod
            def translate(text, source, target, timeout):
                if text in answers:
                    raise Exception("java.lang.IllegalStateException: " + answers[text])
                return "[" + target + "] " + text
        fake = types.ModuleType("java")
        fake.jclass = lambda name: Kt
        sys.modules["java"] = fake
        self.addCleanup(sys.modules.pop, "java", None)
        self.bridge._device_on()
        self.assertEqual(translate.DEVICE("hola", "", "en"), "[en] hola")
        i18n.setup("en")
        for text, code, words in (("a", "missing", "dev.davidv.translator"),
                                  ("b", "unknown", "couldn't tell"),
                                  ("c", "lang:Basque", "Basque"),
                                  ("d", "timeout", "Offline Translator: timeout")):
            answers[text] = code
            with self.assertRaises(ValueError) as e:
                translate.DEVICE(text, "", "en")
            self.assertIn(words, str(e.exception))


class BridgeSafTreeTest(_Base):
    """Sync through a folder the phone's picker gave (sync.folder = content://…): the
    bridge offers backends.CONTENT_TREE, SafTree.kt does the reading and writing (11.11:
    on Android 13 a typed path had no permission)."""

    def test_a_journal_through_the_phones_folder(self):
        import sys
        import types

        from fedtail.core import translate
        from fedtail.core.sync import backends
        self.addCleanup(setattr, backends, "CONTENT_TREE", backends.CONTENT_TREE)
        self.addCleanup(setattr, translate, "DEVICE", translate.DEVICE)  # offered too
        files, dirs, state = {}, {""}, {"ready": ""}

        class Kt:  # SafTree.kt's calls, over a dict
            @staticmethod
            def ready(root):
                return state["ready"]

            @staticmethod
            def list(root, sub):
                if sub not in dirs:
                    return None
                kids = {p[len(sub) + 1 if sub else 0:].split("/")[0]
                        for p in files.keys() | dirs if p != sub and
                        (p.startswith(sub + "/") if sub else True)}
                return json.dumps([[k, (sub + "/" + k if sub else k) in dirs]
                                   for k in sorted(kids)])

            @staticmethod
            def read(root, path):
                return files.get(path)

            @staticmethod
            def write(root, path, blob):
                assert isinstance(blob, bytes)
                files[path] = blob

            @staticmethod
            def mkdir(root, sub):
                dirs.add(sub)

            @staticmethod
            def delete(root, path):
                if path == "boom":
                    raise Exception("java.io.IOException: denied")
                files.pop(path, None)
        fake = types.ModuleType("java")
        fake.jclass = lambda name: Kt
        sys.modules["java"] = fake
        self.addCleanup(sys.modules.pop, "java", None)
        self.bridge._device_on()
        root = "content://com.android.externalstorage.documents/tree/primary%3ASync"
        here = backends.FolderBackend(root)
        there = backends.FolderBackend(root)
        self.assertEqual(here.push(b"one", "aaaaaaaa"), 1)
        self.assertEqual(here.push(b"two", "aaaaaaaa"), 2)
        blobs, cursor, _more = there.pull(None, "bbbbbbbb")
        self.assertEqual((blobs, cursor), ([b"one", b"two"], {"aaaaaaaa": 2}))
        state["ready"] = "no permission: choose the folder again"
        with self.assertRaises(backends.BackendError) as e:
            here.push(b"x", "aaaaaaaa")
        self.assertEqual(e.exception.kind, "gone")
        self.assertIn("choose the folder again", str(e.exception))
        state["ready"] = ""
        with self.assertRaises(backends.BackendError) as e:
            here.tree.delete("boom")
        self.assertIn("denied", str(e.exception))


class BridgeThemeTest(_Base):
    """The phone in the windows' themes: ui.theme's colours, read as the web page reads
    them; "system" — the phone's own light or dark."""

    def test_a_theme_paints_the_phone(self):
        self.demo()
        self.assertEqual(self.call("theme")["colors"], {})  # system: nothing of its own
        pics = self.call("pictures")  # the desktop's icons: the phone's then — but the
        self.assertEqual([k for k in pics if not k.startswith(("lane.", "tool."))], [])
        self.assertIn("lane.home", pics)  # the lanes' and the tools' pictures (the strip,
        self.assertIn("tool.open", pics)  # the post's sheet, 09.11): the fallback set
        got = self.call("settings")
        names = [o["key"] for c in got["main"] + got["advanced"] for o in c["options"]]
        self.assertIn("theme", names)  # chosen on the phone's settings page
        self.assertIn("when_focused", names)  # and when the shade says what
        self.call("setting_set", "ui", "theme", json.dumps("night"))
        self.call("settings_apply")
        self.call("open")
        got = self.call("theme")
        self.assertEqual(got["name"], "night")
        self.assertFalse(got["light"])
        for k in ("bg", "text", "accent"):
            self.assertRegex(got["colors"][k], r"^#[0-9a-fA-F]{6}")
        # a theme's own font, as files that come with fedtail (no Tahoma on a phone)
        self.call("setting_set", "ui", "theme", json.dumps("paper"))
        self.call("settings_apply")
        self.call("open")
        font = self.call("theme")["font"]
        self.assertTrue(font["text"]["regular"].endswith(".ttf"), font)
        self.assertTrue(os.path.isfile(font["text"]["regular"]))
        self.call("setting_set", "ui", "theme", json.dumps("juick"))
        self.call("settings_apply")
        self.call("open")
        # tried for this run: the config keeps its own
        names = [t["name"] for t in self.call("themes")["themes"]]
        self.assertIn("night", names)
        self.assertTrue(self.call("try_theme", "night")["message"])
        self.assertEqual(self.call("theme")["name"], "night")
        self.assertIn("error", json.loads(self.bridge.try_theme("nope")))
        self.call("try_theme", "juick")
        pics = self.call("pictures")  # juick draws its own: the phone's buttons get them
        for word in ("reply", "boost", "like", "liked", "more", "refresh", "send"):
            self.assertIn("<svg", pics[word].get("svg", "") or open(pics[word]["png"]).read(4))

    def test_square_corners_and_relief_reach_the_phone(self):
        # appearance.corners = "square" and appearance.relief: the windows and the page
        # had them, the phone drew Material's rounded controls whatever was set
        self.demo()
        self.assertEqual(self.call("theme")["shape"], {"square": False, "relief": False})
        self.call("setting_set", "ui", "corners", json.dumps("square"))
        self.call("setting_set", "ui", "relief", json.dumps(True))
        self.call("settings_apply")
        self.call("open")
        self.assertEqual(self.call("theme")["shape"], {"square": True, "relief": True})

    def test_emoji_picker(self):
        # the editor's ☺: every emoji of my server, as the picker draws them
        self.demo()
        got = self.call("emoji_list")
        self.assertIsInstance(got["items"], list)
        for e in got["items"]:
            self.assertTrue(e["code"] and "url" in e)

    def test_theme_out_and_back(self):
        # ≡ → Save the theme to a file / Add a theme from a file: the phone's themes
        # folder is out of a file manager's reach, a zip is the way in and out
        import zipfile
        self.demo()
        self.call("try_theme", "night")
        got = self.call("theme_save")
        self.assertEqual(got["name"], "night")
        with zipfile.ZipFile(got["path"]) as z:
            names = z.namelist()
        self.assertIn("night.toml", names)
        self.assertIn("README.ru.md", names)
        renamed = os.path.join(os.path.dirname(got["path"]), "mine.zip")
        with zipfile.ZipFile(got["path"]) as z, zipfile.ZipFile(renamed, "w") as out:
            for n in z.namelist():
                data = z.read(n)
                out.writestr(n.replace("night", "mine", 1) if n.startswith("night") else n,
                             data)
        added = self.call("theme_add", renamed, False)
        self.assertEqual(added["themes"], ["mine"])
        self.assertTrue(added["message"])
        self.assertIn("mine", [t["name"] for t in self.call("themes")["themes"]])
        again = self.call("theme_add", renamed, False)  # there already: asked, not done
        self.assertEqual(again["have"], ["mine"])
        self.assertTrue(again["ask"])
        self.assertEqual(self.call("theme_add", renamed, True)["themes"], ["mine"])
        self.assertIn("error", json.loads(self.bridge.theme_add(got["path"] + ".no", False)))


class BridgePushTest(_Base):
    """UnifiedPush: the server is told the distributor's address and the phone's keys;
    "off" takes it back. Only https addresses."""

    def test_subscribe_and_back(self):
        self.demo()
        from tests.fakes import FakeApi
        self.assertEqual(self.call("open")["me"]["push"], "auto")
        self.call("push_on", "https://push.example/up/abc", "BKey", "auth")
        self.assertEqual(FakeApi.world.push["endpoint"], "https://push.example/up/abc")
        self.call("push_off")
        self.assertIsNone(FakeApi.world.push)
        self.assertIn("error", json.loads(self.bridge.push_on("http://plain/x", "k", "a")))


class BridgeMergeTest(_Base):
    """All accounts in one window on the phone: the desktop's MergedCore, made by the
    bridge at once; out of sight, every account's rounds stop."""

    def test_two_accounts_in_one(self):
        from fedtail.core import auth, paths
        from tests.fakes import FakeApi, World
        FakeApi.world = World()
        self.call("start", str(self.files), str(self.cache), "en", False)  # the app's folders
        for name in ("one", "two"):
            where = paths.resolve(name)
            where.ensure()
            auth.save(where.auth_file, {"server": "https://example.test", "token": name})
        paths.set_main("one")
        real = self.bridge._make

        def make(demo):  # the real accounts, over the fake server
            from fedtail.core import app
            orig = app.Core.__init__

            def init(core, cfg, where, *a, **kw):
                kw.setdefault("api_class", FakeApi)
                orig(core, cfg, where, *a, **kw)
            with mock.patch.object(app.Core, "__init__", init):
                real(demo)
        self.bridge._make = make
        self.call("start", str(self.files), str(self.cache), "en", False)
        self.assertFalse(self.call("open")["me"]["merged"])
        got = self.call("merge", True)
        self.assertTrue(got["merged"] and got["reload"])
        core = self.bridge._s["core"]
        self.assertEqual(list(core.others), ["two"])
        self.call("pause", True)
        self.assertTrue(core.primary._paused and core.others["two"]._paused)
        self.call("merge", False)
        self.assertFalse(hasattr(self.bridge._s["core"], "others"))


class BridgeDraftTest(_Base):
    """The phone's editor keeps drafts in the core, as the windows do (synced across
    devices): a reply's draft comes back, an emptied one goes, a sent one is dropped."""

    def test_a_text_file_read(self):
        """12.11: the phone reads a post's text file through the web's (Web.text_file);
        a place that is no text file — the error, said."""
        self.demo()
        import json
        got = json.loads(self.bridge.text_file("101", 7))
        self.assertIn("KeyError", got["error"])

    def test_drafts_and_preview(self):
        self.demo()
        start = self.call("draft_start", "103", "", "", False)
        self.assertEqual(start["key"], "reply:103")
        self.assertFalse(start["restored"])
        self.assertTrue(start["text"].startswith("@"))  # the reply's mentions
        self.call("draft_save", "reply:103", json.dumps({"text": "недописанный ответ",
                                                          "visibility": "public"}))
        again = self.call("draft_start", "103", "", "", False)
        self.assertTrue(again["restored"])
        self.assertEqual(again["text"], "недописанный ответ")
        self.assertEqual(again["visibility"], "public")
        self.call("draft_save", "reply:103", json.dumps({"text": "  "}))  # emptied: gone
        self.assertFalse(self.call("draft_start", "103", "", "", False)["restored"])
        self.call("draft_save", "new", json.dumps({"text": "новый"}))
        self.call("draft_drop", "new")
        self.assertFalse(self.call("draft_start", "", "", "", False)["restored"])
        self.assertIn("error", json.loads(self.bridge.draft_save("../x", "{}")))
        # "New draft": only a new post's, set aside by the core, a key back
        self.assertFalse(self.call("draft_shelvable", "reply:103")["shelvable"])
        self.call("draft_save", "new", json.dumps({"text": "отложу"}))
        self.assertTrue(self.call("draft_shelvable", "new")["shelvable"])
        self.assertEqual(self.call("drafts_waiting", "new")["n"], 0)
        key = self.call("draft_shelve", "new")["key"]
        self.assertTrue(key.startswith("new:"))
        self.assertEqual(self.call("drafts_waiting", "new")["n"], 1)  # "Drafts (1)"
        self.assertFalse(self.call("draft_start", "", "", "", False)["restored"])
        self.assertIsNone(self.call("draft_shelve", "new")["key"])  # nothing to keep
        self.assertEqual(self.call("emoji_list", "smile")["standard"][0]["title"], "")
        pv = self.call("preview", json.dumps({"text": "раз\n\nдва", "cw": "осторожно"}))
        self.assertTrue(pv["parts"] and pv["cw"] == "осторожно")


class BridgeLaneToolsTest(_Base):
    """A lane's switches, finding in it and everywhere, a poll's fresh counts — the
    page's own, for the phone."""

    def test_switches_and_finding(self):
        self.demo()
        got = self.call("lane", "home", False)
        for key in ("filters", "conversations", "media", "info"):
            self.assertIn(key, got)
        self.call("lane_set", json.dumps({"name": "home", "media": "text", "on": False}))
        self.assertTrue(self.call("lane", "home", True)["media"]["active"])
        self.call("lane_set", json.dumps({"name": "home", "media": "reset"}))
        word = got["posts"][0]["text"].split()[0]
        found = self.call("find", "home", word)
        self.assertIn(got["posts"][0]["id"], found["ids"])
        every = self.call("find_everywhere", word)
        self.assertTrue(every["hits"] and every["hits"][0]["title"])
        self.assertIn("more", self.call("find_deeper", "home", word))
        with_poll = [p for p in got["posts"] if p.get("poll")]
        if with_poll:
            self.assertIn("poll", self.call("poll_refresh", with_poll[0]["sid"]))


class BridgeGapsTest(_Base):
    """What the phone caught up with: the overview's "of them new" and slow mode, the arts
    mark in ≡, another language, the editor's hints, the log, the background round in
    slow mode."""

    def test_overview_fresh_and_slow(self):
        self.demo()
        hub = self.call("hub")
        self.assertIn("fresh", hub)
        self.assertIn("slow", hub)
        for sec in hub["sections"]:
            for lane in sec["lanes"]:
                self.assertLessEqual(lane["fresh"], lane["unread"])
        core = self.bridge._s["core"]
        core.set_slow(30)
        core._next_round = 2_000_000_000
        self.assertTrue(self.call("hub")["slow"])
        core.set_slow(0)

    def test_arts_mark_language_hints_log(self):
        self.demo()
        core = self.bridge._s["core"]
        core.cfg["ui"]["arts_mode"] = True
        menu = self.call("places")
        self.assertEqual(menu[0]["name"], "")  # a mark, not a place
        self.assertIn("log", [x["name"] for x in menu])
        core.cfg["ui"]["arts_mode"] = False
        self.assertNotEqual(self.call("places")[0]["name"], "")
        got = self.call("add_language", "eo")
        self.assertEqual(got["code"], "eo")
        self.assertIn("error", json.loads(self.bridge.add_language("not a code")))
        hints = self.call("compose_check", json.dumps({"text": "#georgianews hello"}))
        self.assertTrue(hints["camel"])
        log = self.call("page", "log")
        self.assertEqual(log["name"], "log")

    def test_one_posts_pictures(self):
        """The editor's Pictures (post.picture_presets): the chip's words and the
        presets in the facts, one's own checked by the core, the choice in the draft."""
        self.demo()
        facts = self.call("editor")
        self.assertIn("light", [c for c, _l in facts["pictures"]])
        self.assertIn("{name}", facts["pictures_title"])
        self.assertTrue(facts["pictures_own_q"])
        self.assertEqual(self.call("pictures_choice", "png 100")["choice"], "png 100")
        self.assertIn("error", json.loads(self.bridge.pictures_choice("gif 5")))
        self.call("draft_save", "new", json.dumps({"text": "с картинкой",
                                                   "pictures": "small"}))
        st = self.call("draft_start")
        self.assertEqual(st["pictures"], "small")
        self.assertTrue(st["pictures_label"])

    def test_background_round_keeps_slow_mode(self):
        self.demo()
        core = self.bridge._s["core"]
        core.pause_polling(True)  # as on the phone: out of sight, the poller waits (it
        # polled at once when woken by set_slow, and poll_once counted twice: flaky)
        self.addCleanup(lambda: setattr(core, "_paused", False))
        core.set_slow(60)
        core._last_poll_ok = __import__("time").time()
        with mock.patch.object(core, "poll_once") as poll:
            self.call("background_round", 0)
        poll.assert_not_called()  # its turn hasn't come
        core.set_slow(0)
        with mock.patch.object(core, "poll_once") as poll:
            self.call("background_round", 0)
        poll.assert_called_once()
