"""Friendica (protocols/friendica): the Mastodon API plus dislikes, a post's title and
circles. Detection and what the server is known to lack, the model's title / dislikes /
origin, the dislike actions and who disliked, the compose options, the page's post JSON,
the client's requests, and what a server that isn't Friendica says to all of it."""

import dataclasses
import tempfile
import unittest
from unittest import mock

from fedtail import protocols
from fedtail.core import auth, config, paths
from fedtail.core.app import Core
from fedtail.core.dislikes import DISLIKING, can_dislike
from fedtail.core.social import NotSupported
from fedtail.core.view import View
from fedtail.protocols.base import Capabilities
from fedtail.protocols.friendica import FriendicaApi
from fedtail.protocols.mastodon import adapter
from fedtail.protocols.mastodon.api import Api, capabilities_from_instance

from . import fakes
from .fakes import BOB, ME, FakeApi, FakeFriendicaApi, acct, status
from .test_api import Resp, Session

FRIENDICA = {"version": "2.8.0 (compatible; Friendica 2026.05)"}


def friendica_status(i, account, title="", platform="friendica", dislikes=0, disliked=False,
                     **kw):
    st = status(i, account, **kw)
    st["friendica"] = {"title": title, "dislikes_count": dislikes, "disliked": disliked,
                       "platform": platform, "network": "dfrn", "version": "2026.05"}
    return st


class Base(unittest.TestCase):
    def make(self, api_class=FakeFriendicaApi, **over):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        FakeApi.world = fakes.World()
        user = {"feed": {"first_run_mark_read": False},
                "lanes": {"enabled": fakes.CLASSIC_LANES}}
        for k, v in over.items():
            user.setdefault(k, {}).update(v)
        cfg, _ = config.validate(user)
        p = paths.resolve("t", config=f"{tmp.name}/c.toml", data=f"{tmp.name}/d")
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        core = Core(cfg, p, api_class=api_class)
        core._origin_json = lambda url: None
        self.addCleanup(core.shutdown)
        core.connect().result()
        return core, FakeApi.world


class DetectionTest(unittest.TestCase):
    def test_the_version_says_friendica(self):
        caps = capabilities_from_instance(FRIENDICA)
        self.assertEqual((caps.software, caps.software_sure), ("friendica", True))
        self.assertEqual(caps.streaming, "")  # it has no live stream: the core polls
        for feature in ("dislike", "title", "circle_visibility"):
            self.assertTrue(caps.has(feature), feature)
        for feature in ("filters", "status_history", "trends_tags", "endorse"):
            self.assertFalse(caps.has(feature), feature)  # what it hasn't, known
        self.assertTrue(caps.has("lists"))  # circles are lists

    def test_others_have_none_of_it(self):
        for inst in ({"version": "4.3.0"}, {"version": "0.17.3 git-abc (gotosocial)"},
                     {"version": "2.8.0 (compatible; Pleroma 2.6)"}):
            caps = capabilities_from_instance(inst)
            for feature in ("dislike", "title", "circle_visibility"):
                self.assertFalse(caps.has(feature), (caps.software, feature))
        self.assertTrue(Capabilities(software="mastodon").has("filters"))

    def test_the_protocol_on_top_of_the_mastodon_one(self):
        self.assertEqual(protocols.name_for("Friendica"), "friendica")
        self.assertEqual(protocols.name_for("gotosocial"), "mastodon")
        fr = protocols.get("friendica")
        self.assertIs(fr.client, FriendicaApi)
        self.assertTrue(issubclass(FriendicaApi, Api))
        self.assertIs(fr.adapter, protocols.get("mastodon").adapter)  # one adapter
        self.assertFalse(hasattr(Api, "dislike"))


class ConnectTest(Base):
    def test_connecting_picks_friendica_s_client(self):
        from fedtail.core import proto

        class Plain(FakeApi):  # what the core makes first: it asks the server who it is
            def instance(self):
                return FakeFriendicaApi.instance(self)
        core, _w = self.make(api_class=Plain)
        self.assertNotIsInstance(core.api, FakeFriendicaApi)
        # as if Plain were the Mastodon client the core makes first
        core.proto = dataclasses.replace(core.proto, client=Plain)
        core.api_class = Plain
        with mock.patch.object(proto, "client_for", lambda sw: FakeFriendicaApi
                               if sw == "friendica" else Plain):
            core.connect().result()
        self.assertIsInstance(core.api, FakeFriendicaApi)
        self.assertEqual(core.caps.software, "friendica")


class ModelTest(unittest.TestCase):
    def test_title_dislikes_and_origin_from_friendica(self):
        st = friendica_status("1", BOB, title="A title", dislikes=3, disliked=True,
                              platform="Hubzilla")
        p = adapter.post(st)
        self.assertEqual((p.title, p.dislikes, p.disliked, p.origin),
                         ("A title", 3, True, "hubzilla"))

    def test_a_title_is_not_a_content_warning(self):
        """Friendica repeats a post's title as its spoiler_text (live, 13.12)."""
        st = friendica_status("1", BOB, title="Hello")
        st["spoiler_text"] = "Hello"
        self.assertEqual((adapter.post(st).warning, adapter.post(st).title), ("", "Hello"))
        st["spoiler_text"] = "a real warning"
        self.assertEqual(adapter.post(st).warning, "a real warning")

    def test_a_post_without_the_object_has_defaults(self):
        p = adapter.post(status("1", BOB))
        self.assertEqual((p.title, p.dislikes, p.disliked, p.origin), ("", 0, False, ""))

    def test_origin_from_what_is_known_of_the_authors_host(self):
        asked = []

        def software(host):
            asked.append(host)
            return "GoToSocial 0.17.3"
        far = dict(BOB, url="https://social.example/@bob")
        p = adapter.post(status("1", far), software=software)
        self.assertEqual(p.origin, "gotosocial")
        self.assertEqual(asked, ["social.example"])  # the host of the profile's address
        self.assertEqual(adapter.post(status("1", far), software=lambda h: None).origin, "")
        # a boost: the post inside has it too
        boost = dict(status("2", far), reblog=status("1", far))
        self.assertEqual(adapter.post(boost, software=lambda h: "mastodon").post.origin,
                         "mastodon")
        # what Friendica says of its own post wins: nothing is asked
        said = adapter.post(friendica_status("3", BOB), software=lambda h: 1 / 0)
        self.assertEqual(said.origin, "friendica")


class CanDislikeTest(unittest.TestCase):
    def test_only_my_friendica_and_a_post_from_software_that_has_them(self):
        mine = Capabilities(software="friendica")
        self.assertEqual(DISLIKING, {"friendica", "hubzilla", "gtspp"})
        self.assertTrue(can_dislike(mine, "friendica"))
        self.assertTrue(can_dislike(mine, "Hubzilla"))
        self.assertFalse(can_dislike(mine, "mastodon"))
        self.assertFalse(can_dislike(mine, ""))  # not known: not offered
        self.assertFalse(can_dislike(Capabilities(software="mastodon"), "friendica"))
        self.assertFalse(can_dislike(mine, "nostr"))  # a dislike there would go nowhere
        nostr = Capabilities(software="nostr")  # a Nostr account: Nostr posts only
        self.assertTrue(can_dislike(nostr, "nostr"))
        self.assertFalse(can_dislike(nostr, "friendica"))
        mine.learn("dislike", False)  # the server said no
        self.assertFalse(can_dislike(mine, "friendica"))


class DislikeTest(Base):
    def test_dislike_and_back(self):
        core, w = self.make()
        w.add(friendica_status("100", BOB, dislikes=2, minute=1), home=True)
        core.poll_once()
        seen = []
        core.events.on("status_updated", lambda _n, p: seen.append(
            (p["friendica"]["disliked"], p["friendica"]["dislikes_count"])))
        st = core.store.get_status("100")
        self.assertTrue(core.can_dislike(st))
        got = core.dislike(st).result()
        self.assertEqual((got["friendica"]["disliked"], got["friendica"]["dislikes_count"]),
                         (True, 3))
        self.assertEqual(seen[0], (True, 3))  # at once, before the server's answer
        self.assertTrue(core.store.get_status("100")["friendica"]["disliked"])
        got = core.undislike(core.store.get_status("100")).result()
        self.assertEqual((got["friendica"]["disliked"], got["friendica"]["dislikes_count"]),
                         (False, 2))
        self.assertEqual(w.dislike_calls, [("100", True), ("100", False)])
        # the model says it
        p = View(core).by_id("100")
        self.assertEqual((p.disliked, p.dislikes), (False, 2))

    def test_a_server_that_lags_still_shows_what_i_did(self):
        core, w = self.make()
        w.add(friendica_status("101", BOB, dislikes=0, minute=1), home=True)
        core.poll_once()
        with mock.patch.object(FakeFriendicaApi, "dislike",
                               lambda self, sid, on=True: self.w.statuses[sid]):  # no change
            got = core.dislike(core.store.get_status("101")).result()
        self.assertEqual((got["friendica"]["disliked"], got["friendica"]["dislikes_count"]),
                         (True, 1))

    def test_a_refusal_puts_the_post_back_and_says_so(self):
        core, w = self.make()
        w.add(friendica_status("102", BOB, dislikes=1, minute=1), home=True)
        core.poll_once()
        w.missing.add("dislike")  # the route answers 404
        seen = []
        core.events.on("status_updated", lambda _n, p: seen.append(p["friendica"]["disliked"]))
        with self.assertRaises(NotSupported):
            core.dislike(core.store.get_status("102")).result()
        self.assertEqual(seen, [True, False])  # shown, then taken back
        self.assertFalse(core.store.get_status("102")["friendica"]["disliked"])
        self.assertFalse(core.supports("dislike"))  # and not offered any more

    def test_who_disliked(self):
        core, w = self.make()
        st = w.add(friendica_status("103", ME, dislikes=1, minute=1), home=True)
        w.reactions["103"] = {"disliked_by": [BOB]}
        got, nxt = core.who_reacted(st, "disliked_by").result()
        self.assertEqual([a["id"] for a in got["accounts"]], ["B"])
        self.assertIsNone(nxt)

    def test_not_on_other_servers(self):
        core, w = self.make(api_class=FakeApi)
        st = w.add(status("104", BOB, minute=1), home=True)
        core.poll_once()
        self.assertFalse(core.supports("dislike"))
        self.assertFalse(core.can_dislike(st))
        with self.assertRaises(NotSupported):
            core.dislike(st).result()
        with self.assertRaises(NotSupported):
            core.undislike(st).result()
        with self.assertRaises(NotSupported):
            core.who_reacted(st, "disliked_by").result()

    def test_the_view_decides_for_every_interface(self):
        core, w = self.make()
        w.add(friendica_status("105", BOB, minute=1), home=True)
        w.add(friendica_status("106", BOB, minute=2, platform="mastodon"), home=True)
        far = dict(acct("F", "far@elsewhere.example"), url="https://elsewhere.example/@far")
        w.add(status("107", far, minute=3), home=True)  # origin not known
        core.poll_once()
        view = View(core)
        self.assertEqual([view.can_dislike(view.by_id(i)) for i in ("105", "106", "107")],
                         [True, False, False])
        got = view.dislike(view.by_id("105")).result()
        self.assertEqual((got.disliked, got.dislikes), (True, 1))
        got = view.undislike(got).result()
        self.assertEqual((got.disliked, got.dislikes), (False, 0))


class OriginTest(Base):
    NODEINFO = {"https://social.example/.well-known/nodeinfo": {"links": [
        {"rel": "http://nodeinfo.diaspora.software/ns/schema/2.0",
         "href": "https://social.example/nodeinfo/2.0"}]},
        "https://social.example/nodeinfo/2.0": {"software": {"name": "gotosocial",
                                                             "version": "0.17.3"}}}

    def setUp(self):
        self.asked = []

    def origin(self, url):
        self.asked.append(url)
        return self.NODEINFO.get(url)

    def test_a_mastodon_account_learns_the_origin_from_nodeinfo(self):
        core, w = self.make(api_class=FakeApi)
        core._origin_get = self.origin
        core.bg.submit = lambda fn, *a: fn(*a)  # the background's jobs, here and now
        far = dict(acct("F", "far@social.example"), url="https://social.example/@far")
        st = w.add(status("200", far, minute=1), home=True)
        view = View(core)
        core.store.put_statuses([st])
        self.assertEqual(view.by_id("200").origin, "")  # not known yet
        seen = []
        core.events.on("status_updated", lambda _n, p: seen.append(p["id"]))
        core.ask_origins([st])
        self.assertEqual(seen, ["200"])  # said again, now it is known
        self.assertEqual(view.by_id("200").origin, "gotosocial")  # a new copy, not the old
        core.ask_origins([st])
        self.assertEqual(len(self.asked), 2)  # asked once: kept
        self.assertEqual(core.origin_word("social.example"), "gotosocial")

    def test_nothing_asked_when_off_or_when_friendica_says(self):
        core, w = self.make(api_class=FakeApi, ui={"origin_mark": False})
        core._origin_get = self.origin
        core.bg.submit = lambda fn, *a: fn(*a)
        far = dict(acct("F", "far@social.example"), url="https://social.example/@far")
        core.ask_origins([status("201", far)])
        self.assertEqual(self.asked, [])
        core.cfg["ui"]["origin_mark"] = True
        core.ask_origins([friendica_status("202", far)])  # it said: friendica
        self.assertEqual(self.asked, [])
        core.cfg["feed"]["server_info"] = False
        core.ask_origins([status("203", far)])
        self.assertEqual(self.asked, [])

    def test_my_own_server_is_known_without_asking(self):
        core, _w = self.make()
        self.assertEqual(core.origin_word("example.test"), "friendica")


class ComposeTest(Base):
    def test_a_title_and_a_circle(self):
        core, w = self.make()
        st = core.post("body", "public", title="My title", circle="7").result()
        self.assertEqual(w.friendica_posts, [("My title", "7")])  # visibility: the circle's id
        self.assertEqual(st["friendica"]["title"], "My title")
        core.post("plain", "public").result()
        self.assertEqual(w.friendica_posts[-1], ("", "public"))

    def test_other_servers_say_no(self):
        core, w = self.make(api_class=FakeApi)
        with self.assertRaises(NotSupported):
            core.post("body", "public", title="T").result()
        with self.assertRaises(NotSupported):
            core.post("body", "public", circle="7").result()
        self.assertEqual(w.posted, [])


class PageTest(Base):
    def test_post_json_has_the_fields(self):
        from fedtail.frontends.web.server import post_json
        core, w = self.make()
        w.add(friendica_status("300", BOB, title="Hello", dislikes=4, disliked=True, minute=1),
              home=True)
        core.poll_once()
        view = View(core)
        got = post_json(view, view.by_id("300"))
        self.assertEqual((got["title"], got["dislikes"], got["disliked"], got["origin"],
                          got["can_dislike"], got["origin_mark"]),
                         ("Hello", 4, True, "friendica", True, True))
        core.cfg["ui"]["origin_mark"] = False
        self.assertFalse(post_json(view, view.by_id("300"))["origin_mark"])

    def test_post_json_on_a_mastodon_account(self):
        from fedtail.frontends.web.server import post_json
        core, w = self.make(api_class=FakeApi)
        w.add(status("301", BOB, minute=1), home=True)
        core.poll_once()
        view = View(core)
        got = post_json(view, view.by_id("301"))
        self.assertEqual((got["title"], got["dislikes"], got["disliked"], got["can_dislike"]),
                         ("", 0, False, False))

    def test_the_act_route(self):
        from fedtail.frontends.web import server
        core, w = self.make()
        w.add(friendica_status("302", BOB, minute=1), home=True)
        core.poll_once()
        view = View(core)
        web = server.Web.__new__(server.Web)
        web.core = view
        web._post_by_id = lambda sid: view.by_id(sid)
        got = web.act("dislike", "302")
        self.assertEqual((got["disliked"], got["dislikes"]), (True, 1))
        got = web.act("undislike", "302")
        self.assertEqual((got["disliked"], got["dislikes"]), (False, 0))


class ClientTest(unittest.TestCase):
    def make(self, *answers):
        s = Session(*answers)
        return FriendicaApi("friendica.example", "tok", session=s), s

    @staticmethod
    def sent(session):
        """(method, path) of the last request."""
        method, url, _kw = session.calls[-1]
        return method, url.removeprefix("https://friendica.example")

    def test_dislike_routes(self):
        a, s = self.make(Resp(body={"id": "5", "friendica": {"disliked": True}}))
        got = a.dislike("5")
        self.assertEqual(self.sent(s), ("POST", "/api/friendica/statuses/5/dislike"))
        self.assertTrue(got["friendica"]["disliked"])
        a, s = self.make(Resp(body={"id": "5"}))
        a.dislike("5", on=False)
        self.assertEqual(self.sent(s), ("POST", "/api/friendica/statuses/5/undislike"))
        # an answer that isn't the post: the post is asked for
        a, s = self.make(Resp(body={}), Resp(body={"id": "5", "content": "x"}))
        self.assertEqual(a.dislike("5")["content"], "x")
        self.assertEqual(self.sent(s), ("GET", "/api/v1/statuses/5"))

    def test_disliked_by(self):
        a, s = self.make(Resp(body=[{"id": "B"}]))
        people, _nxt = a.disliked_by("5")
        self.assertEqual(self.sent(s), ("GET", "/api/friendica/statuses/5/disliked_by"))
        self.assertEqual([x["id"] for x in people], ["B"])

    def test_lists_are_the_circles_not_the_channels(self):
        a, _s = self.make(Resp(body=[{"id": "3", "title": "Friends"},
                                     {"id": "channel:foryou", "title": "For you"},
                                     {"id": "4", "title": "Groups"}]))
        self.assertEqual([x["id"] for x in a.lists()], ["3", "4"])

    def test_title_in_the_body(self):
        a, s = self.make(Resp(body={"id": "9"}))
        a.post_status("hi", "5", title="T")
        self.assertEqual(s.last[2]["json"], {"status": "hi", "visibility": "5",
                                             "friendica": {"title": "T"}})
        a.post_status("hi", "public")
        self.assertNotIn("friendica", s.last[2]["json"])


class CommonPartsTest(Base):
    """What every interface draws is decided in frontends/common: the dislike button next
    to the like, the origin word, the title line, the editor's title and circles."""

    def card(self, core, sid, **kw):
        from fedtail.frontends.common import actions
        view = View(core)
        entry = view.by_id(sid)
        ctx = actions.Ctx(cfg=core.cfg, me_id=None, supports=view.supports,
                          can_dislike=view.can_dislike, **kw)
        return view, entry, ctx

    def test_the_dislike_button_stands_after_the_like(self):
        from fedtail.frontends.common import actions
        core, w = self.make()
        w.add(friendica_status("100", BOB, dislikes=2, minute=1), home=True)
        w.add(friendica_status("101", BOB, platform="mastodon", minute=2), home=True)
        core.poll_once()
        view, entry, ctx = self.card(core, "100")
        words = actions.button_words(entry, ctx)
        self.assertEqual(words[words.index("like") + 1], "dislike")
        done = {b.action: b for b in actions.buttons(entry, ctx)}
        self.assertEqual((done["dislike"].glyph, done["dislike"].count, done["dislike"].active),
                         ("👎", " · 2", False))
        self.assertTrue(done["dislike"].url.endswith("dislike/100"))
        _v, other, ctx2 = self.card(core, "101")  # a post of Mastodon: no button
        self.assertNotIn("dislike", actions.button_words(other, ctx2))
        view.dislike(entry).result()
        again = {b.action: b for b in actions.buttons(view.by_id("100"), ctx)}
        self.assertEqual((again["dislike"].count, again["dislike"].active), (" · 3", True))

    def test_no_button_on_a_mastodon_account(self):
        from fedtail.frontends.common import actions
        core, w = self.make(api_class=FakeApi)
        w.add(status("100", BOB, minute=1), home=True)
        core.poll_once()
        _v, entry, ctx = self.card(core, "100")
        self.assertNotIn("dislike", actions.button_words(entry, ctx))

    def test_the_menu_lists_who_disliked(self):
        from fedtail.frontends.common import actions
        core, w = self.make()
        w.add(friendica_status("100", BOB, dislikes=2, minute=1), home=True)
        core.poll_once()
        _v, entry, ctx = self.card(core, "100")
        urls = [i.url for i in actions.menu(entry, ctx)]
        self.assertIn("fedtail:disliked_by/100", urls)

    def test_the_origin_word_and_the_title_line(self):
        from fedtail.frontends.common.cardtext import card_words, origin_name
        from fedtail.frontends.common.lane import CardSpec
        core, w = self.make()
        w.add(friendica_status("100", BOB, title="A heading", minute=1), home=True)
        core.poll_once()
        view = View(core)
        spec = CardSpec(key="100", entry=view.by_id("100"))
        words = card_words(spec, core.cfg, str)
        mark = [b for b in words.meta if b.kind == "origin"][0]
        self.assertEqual(mark.text, "Friendica")
        self.assertIn("Friendica", mark.tip)
        self.assertEqual(words.title, "A heading")
        core.cfg["ui"]["origin_mark"] = False
        self.assertFalse([b for b in card_words(spec, core.cfg, str).meta if b.kind == "origin"])
        self.assertEqual((origin_name("gotosocial"), origin_name("Lemmy"), origin_name("zzz")),
                         ("GoToSocial", "Lemmy", "zzz"))

    def test_a_title_that_is_the_warning_is_not_a_title(self):
        from types import SimpleNamespace as P

        from fedtail.frontends.common.cardtext import post_title
        self.assertEqual(post_title(P(title="T", warning="T")), "")
        self.assertEqual(post_title(P(title="T", warning="W")), "T")
        self.assertEqual(post_title(P(title="", warning="W")), "")

    def test_the_editor_offers_title_and_circles_where_the_server_has_them(self):
        from fedtail import i18n
        from fedtail.frontends.common import compose
        self.addCleanup(i18n.setup, i18n.current_language())
        i18n.setup("en")  # (a test before this one may have left another)
        core, w = self.make()
        w.lists["9"] = {"title": "Close", "exclusive": False, "members": set()}
        core.lists = [{"id": "9", "title": "Close", "exclusive": False}]
        view = View(core)
        self.assertTrue(compose.title_field(view))
        self.assertEqual(compose.visibility_args("circle:9"), ("followers", {"circle": "9"}))
        self.assertEqual(compose.visibility_args("public"), ("public", {}))
        self.assertEqual(compose.circle_choices(view), [("circle:9", "Circle: Close")])
        mastodon, _w = self.make(api_class=FakeApi)
        self.assertFalse(compose.title_field(View(mastodon)))
        self.assertEqual(compose.circle_choices(View(mastodon)), [])
