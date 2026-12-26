"""The application from the competitors' report, every bit off by default: a proxy for
everything (and typed at login), a lane by Ctrl+number, pinned tabs, the phone's live
stream on Wi-Fi only, "Statistics", LibreTranslate and posts translated by themselves."""

import datetime as dt
import json
import os
import unittest
from unittest import mock

from fedtail import i18n
from fedtail.core import config
from fedtail.core.view import View
from fedtail.frontends.common.places import Places
from tests.fakes import BOB, status

from .test_android_bridge import _Base
from .test_custom import FreeBase


class OffByDefaultTest(unittest.TestCase):
    def test_as_before(self):
        cfg, _w = config.validate({})
        self.assertEqual(cfg["net"], {"proxy": "", "proxy_at_login": False,
                                      "retry_seconds": 20,  # (as it was nailed in, 23.11)
                                      "error_repeat_minutes": 10,
                                      "idle_seconds": 30,  # (02.12: a dropped one hung a post)
                                      "signup_url": "https://joinmastodon.org/servers"})
        self.assertEqual(cfg["ui"]["number_keys"], "alt")
        self.assertFalse(cfg["ui"]["pin_tabs"])
        self.assertEqual(cfg["phone"]["stream"], "always")
        self.assertFalse(cfg["feed"]["stats"])
        self.assertFalse(cfg["feed"]["translate_auto"])
        self.assertEqual(cfg["feed"]["translate_backend"], "server")


class ProxyTest(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(setattr, config, "_proxy_set", None)
        for name in config._PROXY_VARS:
            os.environ.pop(name, None)

    def test_the_environment_carries_it(self):
        self.assertTrue(config.proxy_ok("socks5h://127.0.0.1:1080"))
        for scheme in ("socks5", "socks4", "socks4a"):  # PySocks speaks them all
            self.assertTrue(config.proxy_ok(f"{scheme}://127.0.0.1:1080"), scheme)
        self.assertTrue(config.proxy_ok(""))
        self.assertFalse(config.proxy_ok("127.0.0.1:1080"))  # no scheme
        self.assertFalse(config.proxy_ok("ftp://h:1"))
        config.apply_proxy({"net": {"proxy": "http://u:p@proxy.example:3128"}})
        self.assertEqual(os.environ["HTTPS_PROXY"], "http://u:p@proxy.example:3128")
        self.assertEqual(os.environ["all_proxy"], "http://u:p@proxy.example:3128")
        config.apply_proxy({"net": {"proxy": ""}})  # taken back: the system's again
        self.assertNotIn("HTTPS_PROXY", os.environ)
        os.environ["HTTPS_PROXY"] = "http://system.example:8080"
        config.apply_proxy({"net": {"proxy": ""}})
        self.assertEqual(os.environ["HTTPS_PROXY"], "http://system.example:8080")  # not ours

    def test_the_system_s_own_comes_back_on_windows(self):
        class Windows(dict):  # os.environ there: names in capitals, whatever is asked
            def __setitem__(self, k, v): super().__setitem__(k.upper(), v)
            def get(self, k, d=None): return super().get(k.upper(), d)
            def pop(self, k, *d): return super().pop(k.upper(), *d)
            def update(self, other): [self.__setitem__(k, v) for k, v in other.items()]
        with mock.patch.object(os, "environ", Windows(HTTPS_PROXY="http://sys:1")):
            for mine in ("http://a.example:1", ""):
                config.apply_proxy({"net": {"proxy": mine}})
            self.assertEqual(dict(os.environ), {"HTTPS_PROXY": "http://sys:1"})

    def test_the_system_s_own_comes_back(self):
        """Ours taken back removed the system's too; and a fedtail started from this one
        took ours for the system's."""
        from fedtail.core import profiles
        os.environ["HTTPS_PROXY"] = "http://system.example:8080"
        for mine in ("http://a.example:1", "http://b.example:2"):
            config.apply_proxy({"net": {"proxy": mine}})
            self.assertEqual(os.environ["HTTPS_PROXY"], mine)
        env = profiles.start_env()
        self.assertEqual(env["HTTPS_PROXY"], "http://system.example:8080")
        self.assertNotIn("ALL_PROXY", env)
        config.apply_proxy({"net": {"proxy": ""}})
        self.assertEqual(os.environ["HTTPS_PROXY"], "http://system.example:8080")
        self.assertNotIn("ALL_PROXY", os.environ)


class LoginProxyTest(FreeBase):
    def setUp(self):
        super().setUp()
        i18n.setup("en")
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(setattr, config, "_proxy_set", None)

    def test_typed_at_login_written_and_used(self):
        core, _w = self.make([])
        core.paths.config_file.write_text("", "utf-8")
        page = Places(View(core)).page("login", core.paths.profile)
        self.assertEqual([f.name for f in page.form], ["server"])  # off: no field
        core.cfg["net"]["proxy_at_login"] = True
        page = Places(View(core)).page("login", core.paths.profile)
        self.assertEqual([f.name for f in page.form], ["server", "proxy"])
        with self.assertRaises(ValueError):
            core.set_proxy("nonsense")
        core.begin_login("https://example.test", proxy="socks5h://127.0.0.1:1080").result()
        self.assertEqual(os.environ["HTTPS_PROXY"], "socks5h://127.0.0.1:1080")
        cfg, _w = config.load(core.paths.config_file)
        self.assertEqual(cfg["net"]["proxy"], "socks5h://127.0.0.1:1080")
        self.assertIn("[server]", core.paths.config_file.read_text("utf-8"))


class PhoneStreamTest(_Base):
    def test_wifi_only(self):
        self.demo()
        core = self.bridge._s["core"]
        seen = []
        core.stream_allowed = seen.append
        self.assertEqual(self.call("network", False)["stream"], True)  # "always"
        core.cfg["phone"]["stream"] = "wifi"
        self.assertEqual(self.call("network", False)["stream"], False)
        self.assertEqual(self.call("network", True)["stream"], True)
        core.cfg["phone"]["stream"] = "off"
        self.assertEqual(self.call("network", True)["stream"], False)
        self.assertEqual(seen, [True, False, True, False])

    def test_the_login_screen_hears_of_the_proxy_field(self):
        json.loads(self.bridge.start(str(self.files), str(self.cache), "en", False))
        got = self.call("state")
        self.assertEqual((got["proxy_at_login"], got["proxy"]), (False, ""))


class StreamStopTest(FreeBase):
    def test_stopped_and_started(self):
        core, _w = self.make([])
        core.connect().result()
        stopped = []
        core._stream = mock.Mock(stop=lambda: stopped.append(True))
        core.stream_allowed(False)
        self.assertEqual(stopped, [True])
        self.assertIsNone(core._stream)
        started = []
        core._start_stream = lambda: started.append(True)
        core.stream_allowed(True)
        self.assertEqual(started, [True])


class StatsTest(FreeBase):
    def test_the_week(self):
        i18n.setup("en")
        core, w = self.make([])
        now = dt.datetime.now(dt.UTC)
        for i, back in enumerate((0, 0, 1, 3)):
            st = status(f"00{i}", BOB, vis="public")
            st["created_at"] = (now - dt.timedelta(days=back)).strftime(
                "%Y-%m-%dT%H:%M:%S.000Z")
            if i < 2:
                st["card"] = {"url": "https://news.example/a", "title": "A story"}
            w.add(st, home=True)
        core.connect().result()
        core.poll_once()
        days, authors = core.stats(7)
        self.assertEqual(len(days), 7)
        self.assertEqual(days[-1][0], dt.date.today())
        self.assertEqual(sum(d[1] for d in days), 4)
        self.assertEqual(days[-1][1], 2)
        self.assertEqual(authors[0], (BOB["acct"], 4))
        places = Places(View(core))
        self.assertNotIn("stats", [n for n, _t in places.menu()])
        core.cfg["feed"]["stats"] = True
        self.assertIn("stats", [n for n, _t in places.menu()])
        page = places.page("stats")
        self.assertIn("@" + BOB["acct"], [r.title for r in page.rows])
        self.assertIn("A story", [r.title for r in page.rows])
        self.assertEqual(places.act("stats", "open", "https://news.example/a").open,
                         {"url": "https://news.example/a"})


class TranslateTest(FreeBase):
    def setUp(self):
        super().setUp()
        i18n.setup("en")

    def test_libretranslate(self):
        core, w = self.make([])
        w.add(status("001", BOB, minute=1, vis="public", text="hola"), home=True)
        core.connect().result()
        core.poll_once()
        core.cfg["feed"].update(translate_backend="libretranslate",
                                translate_url="https://lt.example", translate_key="k")
        asked = []

        def post(url, json=None, **_kw):
            asked.append((url, json))
            return mock.Mock(status_code=200, json=lambda: {
                "translatedText": "<p>hello</p>", "detectedLanguage": {"language": "es"}})
        with mock.patch("fedtail.core.app.requests.post", post):
            got = core.translate(core.store.get_status("001")).result()
        self.assertEqual(got["content"], "<p>hello</p>")
        self.assertEqual(got["provider"], "LibreTranslate")
        self.assertEqual(asked[0][0], "https://lt.example/translate")
        self.assertEqual((asked[0][1]["target"], asked[0][1]["api_key"]), ("en", "k"))
        core.load_translation_languages()
        self.assertTrue(core.caps.translation)  # "Translate" in the menus, any server
        core.cfg["feed"]["translate_url"] = "http://lt.example"  # the internet, in the clear
        with self.assertRaises(ValueError):
            core._libre(core.store.get_status("001"), "en")

    def test_a_profile_translated(self):
        # the profile's "Translate" (common/profile.py) opens a place every interface
        # draws: the bio and the fields, by a translator of my own — no server does it
        from fedtail.frontends.common import profile as prof
        core, w = self.make([])
        ana = dict(BOB, id="A", acct="ana@es.example", note="<p>hola</p>",
                   fields=[{"name": "web", "value": "<a href='https://ana.es'>ana.es</a>"}])
        w.add(status("001", ana, minute=1, vis="public"), home=True)
        core.connect().result()
        core.poll_once()
        view = View(core)
        acc = view.account("A").result()
        keys = [a.key for a in prof.actions(acc, None, False, core.cfg, core.supports)]
        self.assertIn("translate", keys)
        import dataclasses
        bare = dataclasses.replace(acc, note="", fields=())  # nothing to translate
        self.assertNotIn("translate", [a.key for a in prof.actions(
            bare, None, False, core.cfg, core.supports)])
        places = Places(view)
        page = places.page("profile_translate", "A")  # the server alone: said why not
        self.assertEqual(page.rows, [])
        self.assertIn("translate_backend", page.empty)
        core.cfg["feed"].update(translate_backend="libretranslate",
                                translate_url="https://lt.example")
        asked = []

        def post(url, json=None, **_kw):
            asked.append(json["q"])
            return mock.Mock(status_code=200, json=lambda: {
                "translatedText": "<p>hello</p><p><b>web</b>: ana.es</p>",
                "detectedLanguage": {"language": "es"}})
        with mock.patch("fedtail.core.app.requests.post", post):
            page = places.page("profile_translate", "A")
        self.assertIn("<p>hola</p>", asked[0])
        self.assertIn("<b>web</b>", asked[0])  # the fields go along, under the bio
        self.assertIn("hello", page.rows[0].title)
        self.assertIn("LibreTranslate", page.hint)

    def test_the_devices_own_translator(self):
        # feed.translate_backend = "device": the phone's Offline Translator (its bridge
        # sets core/translate.DEVICE) — plain text in, paragraphs back; a profile too; a
        # private post may go by itself, it never leaves the phone
        from fedtail.core import translate
        core, w = self.make([])
        ana = dict(BOB, id="A", acct="ana@es.example", note="<p>hola</p>")
        st = status("001", ana, minute=1, vis="private", text="hola")
        st["content"] = "<p>hola</p><p>amigos</p>"
        st["language"] = "es"
        w.add(st, home=True)
        core.connect().result()
        core.poll_once()
        core.cfg["feed"]["translate_backend"] = "device"
        self.assertFalse(core._own_translator())  # a desktop: no such translator here
        asked = []

        def device(text, source, target):
            asked.append((text, source, target))
            return text.replace("hola", "hello").replace("amigos", "friends")
        old = translate.DEVICE
        translate.DEVICE = device
        self.addCleanup(setattr, translate, "DEVICE", old)
        self.assertTrue(core._own_translator())
        got = core.translate(core.store.get_status("001")).result()
        self.assertEqual(got["content"], "<p>hello</p><p>friends</p>")
        self.assertEqual(got["provider"], "Offline Translator")
        self.assertEqual(asked[0], ("hola\n\namigos", "", "en"))
        self.assertTrue(core._wants_translation(core.store.get_status("001")))
        page = Places(View(core)).page("profile_translate", "A")
        self.assertIn("hello", page.rows[0].title)

        def broken(text, source, target):
            raise ValueError("no such language there")
        translate.DEVICE = broken
        with self.assertRaises(ValueError):
            core.translate(core.store.get_status("001")).result()

    def test_translated_by_itself(self):
        core, w = self.make([])
        st = status("001", BOB, minute=1, vis="public", text="hola amigos")
        st["language"] = "es"
        w.add(st, home=True)
        core.connect().result()
        core.poll_once()
        core.caps.translation = True
        raw = core.store.get_status("001")
        view = View(core)
        self.assertNotIn("[en]", view.entry(raw).text)  # off
        core.cfg["feed"]["translate_auto"] = True
        self.assertNotIn("[en]", view.entry(raw).text)  # asked for, not there yet
        import time
        for _i in range(300):  # the translation itself: other status_updated come too
            text = view.entry(raw).text  # (a post's origin learned, core/software.py)
            if "[en]" in text:
                break
            time.sleep(0.01)
        self.assertIn("[en] hola amigos", text)
        self.assertIn("translated from xx", text)
        core.cfg["post"]["languages"] = ["es"]  # a language I write: left as it is
        self.assertNotIn("[en]", view.entry(raw).text)

    def test_no_private_post_goes_to_a_translator_by_itself(self):
        """An outside translator (LibreTranslate) is given by itself only what anyone
        may read: a direct or followers-only post is translated on a click, not sent out
        as it arrives (the server's own /translate refuses those too)."""
        core, _w = self.make([])
        core.cfg["feed"]["translate_backend"] = "libretranslate"
        core.cfg["feed"]["translate_url"] = "https://translate.example"
        post = {"id": "9", "language": "es", "content": "<p>hola</p>"}
        self.assertTrue(core._wants_translation({**post, "visibility": "public"}))
        self.assertTrue(core._wants_translation({**post, "visibility": "unlisted"}))
        for vis in ("private", "direct", None):
            self.assertFalse(core._wants_translation({**post, "visibility": vis}), vis)


if __name__ == "__main__":
    unittest.main()


class HoldTest(FreeBase):
    def test_new_posts_wait_for_refresh(self):
        from fedtail.frontends.common.lane import LaneModel
        i18n.setup("en")
        core, w = self.make([])
        w.add(status("001", BOB, minute=1, vis="public"), home=True)
        w.add(status("002", BOB, minute=2, vis="public"), home=True)
        core.connect().result()
        core.poll_once()
        core.cfg["feed"]["on_new"] = "hold"
        view = View(core)
        m = LaneModel(view, "home")
        keys = lambda b: [s.key for s in b.specs if s.entry is not None]  # noqa: E731
        first = m.build(False)
        self.assertEqual(keys(first), ["001", "002"])
        w.add(status("003", BOB, minute=3, vis="public"), home=True)
        core.poll_once()
        view._cache.clear()
        later = m.build(True)
        self.assertEqual(keys(later), ["001", "002"])  # held
        self.assertEqual(later.held, 1)
        self.assertIn("1 new", later.info)
        view.refresh_by_hand()
        shown = m.build(True)
        self.assertEqual(keys(shown), ["001", "002", "003"])
        self.assertEqual(shown.held, 0)
        core.cfg["feed"]["on_new"] = "keep_position"  # as before: in at once
        w.add(status("004", BOB, minute=4, vis="public"), home=True)
        core.poll_once()
        view._cache.clear()
        self.assertIn("004", keys(m.build(True)))


class PollShareTest(unittest.TestCase):
    def test_never_over_a_hundred(self):
        from fedtail.model import Poll, PollOption, Ref
        lagging = Poll(Ref("m", "", "p"), (PollOption("yes", 4), PollOption("no", 1),
                                      PollOption("depends", 1)), multiple=True,
                       votes=6, voters=1)  # 28.10: "1 person", 4 votes for "yes"
        self.assertEqual(lagging.people, 4)
        self.assertEqual(lagging.total, 4)
        self.assertLessEqual(max(100 * o.votes // lagging.total for o in lagging.options),
                             100)
        one = Poll(Ref("m", "", "q"), (PollOption("a", 3), PollOption("b", 2)), votes=4)
        self.assertEqual(one.total, 5)  # the counts ran ahead of votes_count
        none = Poll(Ref("m", "", "r"), (PollOption("a", 0),), votes=0)
        self.assertEqual(none.total, 0)


class BrowseWaitingTest(FreeBase):
    def test_federated_says_loading_till_the_server_answers(self):
        core, w = self.make([])
        core.connect().result()
        lane = next((x for x in core.lanes if x.lazy), None)
        if lane is None:
            self.skipTest("no browse lane in this set")
        self.assertFalse(core.lane_waiting(lane.name))
        core.set_active_lane(lane.name)
        self.assertTrue(core.lane_waiting(lane.name))
        core.poll_once()
        self.assertFalse(core.lane_waiting(lane.name))
