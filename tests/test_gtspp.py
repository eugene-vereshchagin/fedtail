"""GtS++ (protocols/gtspp): GoToSocial's fork, the Mastodon API with extensions of its own.
Detection and the list of extensions its admin has on (gtspp_capabilities), what each one
offers, and what a server that isn't GtS++ says to all of it."""

import dataclasses
import tempfile
import time
import unittest

from fedtail import i18n, protocols
from fedtail.core import auth, config, paths
from fedtail.core.app import Core
from fedtail.core.dislikes import can_dislike
from fedtail.core.social import NotSupported
from fedtail.core.view import View
from fedtail.frontends.common import actions, compose, links
from fedtail.frontends.common.cardtext import place_bit, place_link
from fedtail.protocols.base import Capabilities
from fedtail.protocols.gtspp import GtsppApi
from fedtail.protocols.mastodon import adapter, raw, stream
from fedtail.protocols.mastodon.api import Api, capabilities_from_instance, software_of

from . import fakes
from .fakes import BOB, ME, FakeApi, FakeGtsppApi, acct, status
from .test_api import Resp, Session

ALL_ON = ["inline_media_marker", "status_location", "status_remote_application",
          "friendica_status", "dislikes", "accept_dislikes_setting",
          "notification:gtspp:dislike", "notification:gtspp:friend_request",
          "notification:gtspp:emoji_request", "streaming:emoji_reaction"]
GTSPP = {"version": "gtspp-0.1.0+git-e811ef1", "account_domain": "example.test",
         "configuration": {"accounts": {"allow_custom_css": True}},
         "gtspp_capabilities": ALL_ON}


class DetectionTest(unittest.TestCase):
    def test_its_list_or_its_version_says_gtspp(self):
        self.assertEqual(software_of(GTSPP), ("gtspp", True))
        for version in ("gtspp-0.1.0+git-e811ef1", "3.5.3+gtspp-0.1.0+git-e811ef1",
                        "0.2.0-dev+gts.main-87eee14"):
            self.assertEqual(software_of({"version": version}), ("gtspp", True), version)
        self.assertEqual(software_of({"version": "4.3.0", "gtspp_capabilities": []}),
                         ("gtspp", True))
        # GoToSocial itself stays GoToSocial
        self.assertEqual(software_of({"version": "0.22.1+git-abc", "account_domain": "x"}),
                         ("gotosocial", True))

    def test_the_extensions_come_from_v1_or_v2(self):
        caps = capabilities_from_instance(GTSPP)
        self.assertEqual(caps.software, "gtspp")
        self.assertEqual(caps.extensions, sorted(ALL_ON))
        caps = capabilities_from_instance({"version": "3.5.3+0.2.0+gts.x"},
                                          {"gtspp_capabilities": ["dislikes"]})
        self.assertEqual(caps.extensions, ["dislikes"])
        self.assertTrue(caps.markdown)  # GoToSocial's markdown, kept

    def test_a_feature_is_there_when_its_extension_is_on(self):
        caps = capabilities_from_instance(GTSPP)
        for feature in ("dislike", "title", "location", "inline_media", "friend_requests",
                        "reaction_stream", "reactions", "circle_visibility"):
            self.assertTrue(caps.has(feature), feature)
        off = capabilities_from_instance(dict(GTSPP, gtspp_capabilities=[]))
        for feature in ("dislike", "title", "location", "inline_media", "friend_requests"):
            self.assertFalse(off.has(feature), feature)
        # what isn't an extension is there as on any server, until it says no
        self.assertTrue(off.has("grouped") and off.has("dismiss_one"))

    def test_other_servers_have_none_of_it(self):
        for inst in ({"version": "4.3.0"}, {"version": "0.22.1+git", "account_domain": "x"}):
            caps = capabilities_from_instance(inst)
            for feature in ("location", "inline_media", "friend_requests"):
                self.assertFalse(caps.has(feature), (caps.software, feature))

    def test_the_protocol(self):
        from fedtail.protocols.gtspp import GtsppApi
        self.assertEqual(protocols.name_for("gtspp"), "gtspp")
        self.assertIs(protocols.get("gtspp").client, GtsppApi)
        self.assertTrue(issubclass(GtsppApi, Api))
        self.assertEqual(protocols.get("gtspp").name, "gtspp")

    def test_dislike_from_a_gtspp_account(self):
        caps = capabilities_from_instance(GTSPP)
        for origin in ("friendica", "hubzilla", "gtspp"):
            self.assertTrue(can_dislike(caps, origin), origin)
        self.assertFalse(can_dislike(caps, "mastodon"))
        self.assertFalse(can_dislike(Capabilities(software="gotosocial"), "friendica"))


if __name__ == "__main__":
    unittest.main()


# ---- the core with a GtS++ server ---------------------------------------------------------
EVE = acct("E", "eve@events.example")


class Base(unittest.TestCase):
    def make(self, api_class=FakeGtsppApi, world=None, **over):
        i18n.setup("en")  # the words checked below: a test before may have left Russian
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        FakeApi.world = world or fakes.World()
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

    def view(self, core):
        return View(core)


class ConnectTest(Base):
    def test_the_server_is_known_with_its_extensions(self):
        core, _w = self.make()
        self.assertEqual(core.caps.software, "gtspp")
        self.assertIn("dislikes", core.caps.extensions)
        for feature in ("dislike", "title", "reactions", "circles", "events",
                        "delivery_report", "thread_follow", "bookmark_folders"):
            self.assertTrue(core.supports(feature), feature)

    def test_the_extensions_are_remembered(self):
        core, _w = self.make()
        self.assertIn("dislikes", core._remembered_caps().extensions)


class PostTest(Base):
    def test_a_title_and_a_circle(self):
        w = fakes.World()
        w.circles = [{"id": "c1", "title": "Close"}]
        core, w = self.make(world=w)
        core._refresh_lists()
        v = self.view(core)
        self.assertEqual([(x.ref.id, x.title) for x in v.circles], [("c1", "Close")])
        self.assertEqual(compose.circle_choices(v), [("circle:c1", "Circle: Close")])
        st = core.post("body", "public", title="My title", circle="c1").result()
        self.assertEqual(w.gtspp_posts[-1], ("My title", "private", "c1"))
        self.assertEqual(adapter.post(st).title, "My title")

    def test_no_circles_on_the_server(self):
        w = fakes.World()
        w.missing = {"circles"}
        core, _w = self.make(world=w)
        core._refresh_lists()
        self.assertFalse(core.supports("circles"))
        self.assertEqual(self.view(core).circles, [])  # not the lists


class AntennaTest(Base):
    def world(self):
        w = fakes.World()
        w.lists = {"L1": {"title": "Friends", "exclusive": False, "members": {"B"}}}
        w.antennas = {"a1": {"title": "Linux", "account_ids": ["B"],
                             "posts": [status("90", BOB, text="kernel")]}}
        w.statuses["90"] = w.antennas["a1"]["posts"][0]
        return w

    def test_antennas_come_among_the_lists_and_set_no_one_apart(self):
        core, _w = self.make(world=self.world())
        core._refresh_lists()
        ids = [x["id"] for x in core.lists]
        self.assertIn("antenna:a1", ids)
        self.assertTrue(raw.is_antenna({"id": "antenna:a1"}))
        self.assertEqual(core.list_members["antenna:a1"], {"B"})
        # Bob is out of the other lanes for his list, not for his antenna
        core.lists = [x for x in core.lists if x["id"] != "L1"]
        self.assertEqual(core._hidden_authors(), frozenset())
        # an antenna isn't a circle to post to
        self.assertNotIn("antenna:a1", [x.ref.id for x in self.view(core).circles
                                         if not core.supports("circles")])

    def test_switched_off(self):
        core, _w = self.make(world=self.world(), servers={"antennas": False})
        core._refresh_lists()
        self.assertNotIn("antenna:a1", [x["id"] for x in core.lists])


class CirclesPlaceTest(Base):
    """≡ → Circles and antennas: made, filled, renamed, deleted."""

    def test_the_page(self):
        from fedtail.frontends.common.places import Places
        core, w = self.make()
        w.circles, w.antennas = [], {}
        st = status("1", BOB, "hi")
        w.statuses[st["id"]] = st
        places = Places(self.view(core))
        self.assertIn("circles", [n for n, _w in places.menu()])
        self.assertIn("new_event", [n for n, _w in places.menu()])
        self.assertTrue(places.act("circles", "new", "circles", {"title": " "}).error)
        out = places.act("circles", "new", "circles", {"title": "Close"})
        self.assertFalse(out.error)
        row = places.page("circles").rows[0]
        self.assertEqual((row.title, row.key), ("Close", "circle:c1"))
        self.assertFalse(places.act("list_of", "toggle", f"circle:c1 {fakes.BOB['id']} 0").error)
        page = places.page("list_of", fakes.BOB["id"])
        self.assertIn("☑ Close", [r.title for r in page.rows])
        people = places.page("list_people", "circle:c1")
        self.assertEqual([r.key for r in people.rows], [fakes.BOB["id"]])
        places.act("lists", "rename", "circle:c1", answer="Closer")
        self.assertEqual(places.page("circles").rows[0].title, "Closer")
        self.assertIn("Closer", places.act("circles", "delete", "circle:c1").confirm)
        places.act("circles", "delete", "circle:c1", confirmed=True)
        self.assertEqual(places.page("circles").rows, [])
        # antennas
        self.assertTrue(places.act("circles", "new", "antennas", {"title": "T"}).error)
        out = places.act("circles", "new", "antennas", {"title": "T", "words": "linux, , bsd"})
        self.assertFalse(out.error, out.error)
        row = places.page("circles", tab="antennas").rows[0]
        self.assertEqual(w.antennas["a1"]["keywords"], ["linux", "bsd"])
        ask = places.act("circles", "words", row.key).ask
        self.assertEqual(ask[2], "linux, bsd")
        places.act("circles", "words", row.key, answer="tux")
        self.assertEqual(w.antennas["a1"]["keywords"], ["tux"])

    def test_an_event_from_the_form_and_its_time_over_the_text(self):
        from fedtail.frontends.common.places import Places
        core, w = self.make()
        view = self.view(core)
        out = Places(view).act("new_event", "make", "", {
            "title": "Party", "start": "2026-12-24", "end": "2026-12-26", "place": "Here",
            "location": "Here", "text": "come"})
        self.assertFalse(out.error, out.error)
        st = max(w.statuses.values(), key=lambda s: str(s["created_at"]))
        text = adapter.post(st).text
        self.assertTrue(text.startswith("<p>🗓 2026-12-24 – 2026-12-26</p>"), text)
        self.assertIn("📍 Here", text)

    def test_when_an_event_is(self):
        def said(**ev):
            return adapter.post({"id": "1", "content": "x", "account": {"id": "1"},
                                   "gtspp_event": ev}).text
        day = {"all_day": True}
        # its author's midnight (+4, −8) or UTC's: the same day
        for a, b in (("2026-12-23T20:00:00.000Z", "2026-12-24T19:59:00.000Z"),
                     ("2026-12-24T08:00:00Z", "2026-12-25T07:59:00Z"),
                     ("2026-12-24T00:00:00Z", None)):
            self.assertEqual(said(start_time=a, end_time=b, **day), "<p>🗓 2026-12-24</p>x")
        self.assertRegex(said(start_time="2026-12-24T10:00:00Z",
                              end_time="2026-12-24T10:30:00Z"),
                         r"^<p>🗓 2026-12-2\d \d\d:\d\d – \d\d:\d\d</p>x$")
        for bad in ("", None, 5, "soon", "<b>", "9999-12-31T23:59:59Z", "0001-01-01T00:00:00Z"):
            self.assertNotIn("<b>", said(start_time=bad, end_time=bad))
            said(start_time=bad, end_time=bad, **day)

    def test_the_same_words_to_another_circle_are_another_post(self):
        from fedtail.core.writing import _post_print
        prints = {_post_print((), False, None, x) for x in (
            {}, {"circle": "1"}, {"circle": "2"}, {"title": "T"}, {"event": {"start": 1}},
            {"event": {"start": 2}})}
        self.assertEqual(len(prints), 6)

    def test_a_window_of_several_accounts(self):
        from fedtail.core.merged import SEP, MergedCore
        from fedtail.frontends.common.places import Places
        core, w = self.make()
        w.circles, w.antennas = [], {}
        st = status("1", BOB, "hi")
        w.statuses[st["id"]] = st
        both = MergedCore(core, {"two": core})
        places = Places(self.view(both))
        self.assertFalse(places.act("circles", "new", "circles", {"title": "Close"}).error)
        mine, theirs = (places.page("list_of", who) for who in (
            BOB["id"], f"two{SEP}{BOB['id']}"))
        self.assertIn("☐ Close", [r.title for r in mine.rows])
        self.assertNotIn("☐ Close", [r.title for r in theirs.rows])

    def test_not_on_other_servers(self):
        from fedtail.frontends.common.places import Places
        core, _w = self.make(api_class=FakeApi)
        names = [n for n, _w in Places(self.view(core)).menu()]
        self.assertFalse({"circles", "new_event"} & set(names))


class EventTest(Base):
    def event_post(self, w):
        st = status("70", EVE, vis="public", text="Meetup on Friday")
        st["url"] = "https://events.example/events/42"
        w.statuses["70"] = st
        return st

    def test_going_maybe_and_back(self):
        core, w = self.make()
        st = self.event_post(w)
        core.store.put_statuses([st])
        got = adapter.post(core.event_answer(st, "going").result())
        self.assertEqual(got.event, "pending")  # the organiser hasn't said yes yet
        got = adapter.post(core.event_answer(st, "maybe").result())
        self.assertEqual(got.event, "maybe")
        got = adapter.post(core.event_answer(st, "none").result())
        self.assertEqual(got.event, "")
        self.assertEqual([a for _s, a in w.event_calls], ["going", "maybe", "none"])
        with self.assertRaises(ValueError):
            core.event_answer(st, "perhaps")

    def test_the_menu_offers_answers_to_an_event_only(self):
        core, w = self.make()
        v = self.view(core)
        ev = adapter.post(self.event_post(w))
        plain = adapter.post(status("71", EVE, vis="public"))
        ctx = actions.Ctx(core.cfg, ME["id"], supports=core.supports)
        urls = [i.url for i in actions.menu(ev, ctx, False) if getattr(i, "url", "")]
        self.assertIn("fedtail:rsvpgoing/70", urls)
        self.assertNotIn("fedtail:rsvpnone/70", urls)  # nothing to take back yet
        urls = [i.url for i in actions.menu(plain, ctx, False) if getattr(i, "url", "")]
        self.assertNotIn("fedtail:rsvpgoing/71", urls)
        answered = dataclasses.replace(plain, event="maybe")
        self.assertTrue(actions.looks_like_event(answered))
        core.cfg["servers"]["event_answers"] = False
        urls = [i.url for i in actions.menu(ev, ctx, False) if getattr(i, "url", "")]
        self.assertNotIn("fedtail:rsvpgoing/70", urls)
        del v

    def test_a_server_without_answers(self):
        w = fakes.World()
        w.missing = {"events"}
        core, w = self.make(world=w)
        st = self.event_post(w)
        with self.assertRaises(NotSupported):
            core.event_answer(st, "going").result()
        self.assertFalse(core.supports("events"))

    def test_mastodon_has_no_answers(self):
        core, w = self.make(api_class=FakeApi)
        self.assertFalse(core.supports("events"))
        with self.assertRaises(NotSupported):
            core.event_answer(self.event_post(w), "going").result()


class DeliveryTest(Base):
    def test_the_report_in_words(self):
        w = fakes.World()
        w.delivery = {"m1": {"enabled": True, "servers": 3, "delivered": 1, "pending": 1,
                             "failed": 1, "skipped": 0, "hosts": [
                                 {"host": "a.example", "delivered": 1},
                                 {"host": "b.example", "failed": 2, "last_error": "502"},
                                 {"host": "c.example", "skipped": "unavailable"}]}}
        core, w = self.make(world=w)
        mine = status("m1", ME, vis="public")
        w.statuses["m1"] = mine
        rep = self.view(core).delivery_report(adapter.post(mine)).result()
        self.assertEqual([h["host"] for h in rep["hosts"]][0], "b.example")  # failed first
        head, lines = links.delivery_lines(rep)
        self.assertIn("3", head)
        self.assertTrue(any("502" in x for x in lines))
        self.assertTrue(any("unavailable" in x for x in lines))
        self.assertEqual(links.delivery_lines({"enabled": False})[1], [])

    def test_offered_on_my_posts(self):
        core, _w = self.make()
        ctx = actions.Ctx(core.cfg, ME["id"], supports=core.supports)
        mine = adapter.post(status("m1", ME, vis="public"))
        theirs = adapter.post(status("t1", BOB, vis="public"))
        self.assertIn("fedtail:delivery/m1", [getattr(i, "url", "") for i in
                                              actions.menu(mine, ctx, False)])
        self.assertNotIn("fedtail:delivery/t1", [getattr(i, "url", "") for i in
                                                 actions.menu(theirs, ctx, False)])


class ThreadFollowTest(Base):
    def test_a_thread_followed_here_is_followed_there(self):
        core, w = self.make()
        st = status("40", BOB, vis="public")
        w.statuses["40"] = st
        # the server is told on the bg pool — two workers: a no-op submitted after it may
        # finish first on the other one (CI, 20.12), so the answer is waited for itself
        def told(want):
            end = time.time() + 5
            while time.time() < end and (w.thread_follows or [None])[-1] != want:
                time.sleep(0.01)
            return (w.thread_follows or [None])[-1]
        core.subscribe(st).result()
        self.assertEqual(told(("40", True)), ("40", True))
        core.unsubscribe(st).result()
        self.assertEqual(told(("40", False)), ("40", False))

    def test_switched_off(self):
        core, w = self.make(servers={"thread_follow": False})
        st = status("40", BOB, vis="public")
        w.statuses["40"] = st
        core.subscribe(st).result()
        core.bg.submit(lambda: None).result()
        self.assertEqual(w.thread_follows, [])


class NotificationTest(Base):
    def test_its_own_kinds_are_asked_for_and_read(self):
        core, w = self.make()
        types = core._server_extra_types()
        self.assertEqual(types, ["gtspp:dislike", "gtspp:friend_request",
                                 "gtspp:emoji_request"])
        core.cfg["servers"]["own_notifications"] = False
        self.assertEqual(core._server_extra_types(), [])
        a = adapter.activity({"id": "n1", "type": "gtspp:dislike", "account": BOB,
                              "status": status("1", ME), "created_at": "2099-10-14T10:00:00Z"})
        self.assertEqual(a.kind, "dislike")
        a = adapter.activity({"id": "n2", "type": "gtspp:friend_request", "account": BOB,
                              "gtspp_friend_request": {"id": "fr1", "message": "hi!"},
                              "created_at": "2099-10-14T10:00:00Z"})
        self.assertEqual((a.kind, a.asks, a.notice), ("request", "friend", "hi!"))
        a = adapter.activity({"id": "n3", "type": "gtspp:emoji_request", "account": ME,
                              "gtspp_emoji_request": {"shortcode": "blob",
                                                      "status": "approved"},
                              "created_at": "2099-10-14T10:00:00Z"})
        from fedtail.frontends.common.activity import act_key, notice_text
        self.assertEqual(act_key(a), "emoji_request")
        self.assertIn(":blob:", notice_text(a.details))

    def test_a_friend_request_answered_from_its_row(self):
        core, w = self.make()
        n = {"id": "n2", "type": "gtspp:friend_request", "account": BOB,
             "gtspp_friend_request": {"id": "fr1", "message": "hi!"},
             "created_at": "2099-10-14T10:00:00Z"}
        self.assertTrue(core.answer_interaction(n, True).result())
        self.assertEqual(w.friend_answers, [("fr1", True)])


class BookmarkFolderTest(Base):
    def test_into_a_folder_and_its_lane(self):
        w = fakes.World()
        w.bookmark_folders = [{"id": "f1", "name": "Read later"}]
        core, w = self.make(world=w)
        core._refresh_lists()
        v = self.view(core)
        self.assertEqual(v.bookmark_folders, [("f1", "Read later")])
        st = status("50", BOB, vis="public")
        w.statuses["50"] = st
        got = v.bookmark(adapter.post(st), True, folder="f1").result()
        self.assertEqual(got.folder, "f1")
        self.assertTrue(got.mine.bookmarked)
        from fedtail.core import sources
        src = sources.prefixed_source(core.api, "bookmarks:f1")
        self.assertEqual([x["id"] for x in src.fetch(limit=10)], ["50"])
        fid = v.create_bookmark_folder("Recipes").result()
        self.assertEqual(fid, "f2")
        self.assertIn(("f2", "Recipes"), v.bookmark_folders)

    def test_the_menu(self):
        core, _w = self.make()
        ctx = actions.Ctx(core.cfg, ME["id"], supports=core.supports)
        p = adapter.post(status("50", BOB, vis="public"))
        self.assertIn("fedtail:bmfolder/50", [getattr(i, "url", "") for i in
                                              actions.menu(p, ctx, False)])
        mast, _w = self.make(api_class=FakeApi)
        ctx = actions.Ctx(mast.cfg, ME["id"], supports=mast.supports)
        self.assertNotIn("fedtail:bmfolder/50", [getattr(i, "url", "") for i in
                                                 actions.menu(p, ctx, False)])


class ModelTest(Base):
    def test_place(self):
        st = dict(status("1", BOB), location={"name": "Berlin", "latitude": 52.52,
                                              "longitude": 13.405})
        p = adapter.post(st)
        self.assertEqual(p.place.name, "Berlin")
        cfg, _ = config.validate({})
        bit = place_bit(p, cfg)
        self.assertEqual(bit.text, "📍 Berlin")
        self.assertIn("openstreetmap.org", bit.link)
        cfg["ui"]["place_mark"] = False
        self.assertIsNone(place_bit(p, cfg))
        # nonsense coordinates are dropped; a name alone stays, with no map
        p = adapter.post(dict(st, location={"name": "Home", "latitude": 400, "longitude": 1}))
        self.assertEqual((p.place.name, place_link(p.place)), ("Home", ""))
        self.assertIsNone(adapter.post(dict(st, location={})).place)

    def test_pronouns(self):
        core, w = self.make()
        acc = adapter.account(dict(BOB, gtspp={"pronouns": {"en": "they/them",
                                                             "ru": "они"}}))
        self.assertEqual(dict(acc.pronouns)["en"], "they/them")
        v = self.view(core)
        shown = v.with_pronouns(acc)
        self.assertEqual(shown.fields[0].value, "they/them")
        core.cfg["feed"]["profile_pronouns"] = False
        self.assertEqual(v.with_pronouns(acc).fields, ())

    def test_pictures_in_the_text_from_my_own_server(self):
        core, _w = self.make()
        st = status("60", BOB, vis="public")
        st["content"] = ('<p>before</p><p><img src="https://example.test/m/1.png" alt="a">'
                         '</p><p>after</p>')
        st["media_attachments"] = [{"id": "m1", "type": "image",
                                    "url": "https://example.test/m/1.png",
                                    "preview_url": "https://example.test/m/1s.png",
                                    "gtspp_inline": True}]
        core.store.put_statuses([st])
        blocks = core.own_inline(st)
        self.assertEqual([b["kind"] for b in blocks], ["text", "image", "text"])
        p = adapter.post(core.store.get_status("60"))
        self.assertEqual(len(p.blocks), 3)
        self.assertIsNone(core.own_inline(core.store.get_status("60")))  # done already
        core.cfg["servers"]["server_inline_images"] = False
        self.assertIsNone(core.own_inline(dict(st, id="61")))


class StreamTest(Base):
    def test_a_reaction_said_live_redraws_the_post(self):
        self.assertEqual(stream.changed_post('{"name": "👍", "count": 1, "status_id": "5"}'),
                         "5")
        self.assertEqual(stream.changed_post("not json"), "")
        self.assertEqual(stream.told_post('{"id": "7", "created_at": "2026-12-26T10:00:00Z"}'),
                         ("7", "2026-12-26T10:00:00Z"))
        for bad in ("not json", "[]", "7", '{"id": {}, "created_at": "x"}', '{"id": "7"}',
                    '{"id": "", "created_at": "x"}', None, 5):
            self.assertIsNone(stream.told_post(bad), bad)
        core, w = self.make()
        st = status("5", BOB, vis="public")
        w.statuses["5"] = st
        core.store.put_statuses([st])
        w.statuses["5"] = dict(st, emoji_reactions=[{"name": "👍", "count": 1, "me": False}])
        got = core.post_changed("5").result()
        self.assertEqual(raw.reactions_of(got)[0]["name"], "👍")
        self.assertIsNone(core.post_changed("unknown"))


class ClientTest(unittest.TestCase):
    def make(self, *answers):
        s = Session(*answers)
        return GtsppApi("gtspp.example", "tok", session=s), s

    @staticmethod
    def sent(session):
        method, url, kw = session.calls[-1]
        return method, url.removeprefix("https://gtspp.example"), kw

    def test_title_and_circle(self):
        a, s = self.make(Resp(body={"id": "9"}))
        a.post_status("hi", "private", title="T", circle="c1")
        body = self.sent(s)[2]["json"]
        self.assertEqual((body["title"], body["visibility"], body["circle_id"]),
                         ("T", "circle", "c1"))
        self.assertNotIn("friendica", body)

    def test_antennas_as_lists(self):
        a, s = self.make(Resp(body=[{"id": "L"}]), Resp(body=[{"id": "A", "title": "Tech"}]))
        got = a.lists()
        self.assertEqual([x["id"] for x in got], ["L", "antenna:A"])
        self.assertEqual(got[1]["title"], "📡 Tech")
        a.list_timeline("antenna:A")
        self.assertEqual(self.sent(s)[:2], ("GET", "/api/v1/timelines/antenna/A"))
        # someone into an antenna: its account_ids anew
        a, s = self.make(Resp(body={"id": "A", "account_ids": ["1"]}), Resp(body={}))
        a.list_add("antenna:A", "2")
        method, path, kw = self.sent(s)
        self.assertEqual((method, path), ("PUT", "/api/v1/antennas/A"))
        self.assertEqual(kw["data"]["account_ids[]"], ["1", "2"])
        a, s = self.make(Resp(body={"id": "A", "account_ids": ["1"]}), Resp(body={}))
        a.list_remove("antenna:A", "1")
        self.assertEqual(self.sent(s)[2]["data"]["account_ids[]"], [""])  # cleared
        a, s = self.make(Resp(body={}))
        a.update_list("antenna:A", "📡 Tech news", False)
        self.assertEqual(self.sent(s)[2]["data"], {"title": "Tech news"})

    def test_circles_and_antennas_made(self):
        a, s = self.make(Resp(body={"id": "C", "title": "Close"}), *[Resp(body={})] * 5)
        self.assertEqual(a.create_circle("Close")["id"], "circle:C")
        self.assertEqual(self.sent(s)[:2], ("POST", "/api/v1/circles"))
        for call, want in (((a.list_add, "circle:C", "2"), ("POST", "/C/accounts")),
                           ((a.list_remove, "circle:C", "2"), ("DELETE", "/C/accounts")),
                           ((a.update_list, "circle:C", "New", False), ("PUT", "/C")),
                           ((a.list_accounts, "circle:C"), ("GET", "/C/accounts")),
                           ((a.delete_list, "circle:C"), ("DELETE", "/C"))):
            call[0](*call[1:])
            self.assertEqual(self.sent(s)[:2], (want[0], "/api/v1/circles" + want[1]))
        a, s = self.make(Resp(body={"id": "A"}), Resp(body={"keywords": ["x", "y"]}))
        self.assertEqual(a.create_antenna("Tech", ["x"])["id"], "antenna:A")
        self.assertEqual(self.sent(s)[2]["data"], {"title": "Tech", "keywords[]": ["x"]})
        self.assertEqual(a.antenna_words("antenna:A", ["x", "y"]), ["x", "y"])
        self.assertEqual(self.sent(s)[:2], ("PUT", "/api/v1/antennas/A"))

    def test_an_event_of_mine(self):
        from fedtail.core.writing import event_times
        a, s = self.make(Resp(body={"id": "9"}), Resp(body={"id": "9"}))
        a.post_status("come", "public", title="T", event=dict(
            event_times("2026-12-24 19:00", "21:00"), location="Here"))
        body = self.sent(s)[2]["json"]
        self.assertEqual((body["title"], "location" in body["gtspp_event"]), ("T", False))
        times = [body["gtspp_event"][k] for k in ("start_time", "end_time")]
        self.assertRegex(times[0], r"^2026-12-2\dT\d\d:00:00Z$")
        self.assertLess(times[0], times[1])
        a.post_status("day", "public", title="T", event=event_times("2026-12-24", "2026-12-25"))
        self.assertEqual(self.sent(s)[2]["json"]["gtspp_event"], {
            "start_time": "2026-12-24T00:00:00Z", "end_time": "2026-12-25T23:59:00Z",
            "all_day": True})

    def test_no_antennas_asked_once(self):
        from fedtail.protocols.mastodon.api import ApiError
        a, s = self.make(Resp(body=[]), ApiError(404, "nope"), Resp(body=[]))
        a.lists()
        a.lists()
        self.assertEqual([u for _m, u, _k in s.calls].count(
            "https://gtspp.example/api/v1/antennas"), 1)

    def test_events_delivery_threads_friends(self):
        a, s = self.make(Resp(body={"id": "5"}))
        a.event_answer("5", "maybe")
        self.assertEqual(self.sent(s)[:2], ("POST", "/api/v1/gtspp/statuses/5/join"))
        self.assertEqual(self.sent(s)[2]["data"], {"tentative": "true"})
        for answer, route in (("going", "join"), ("declined", "decline"), ("none", "leave")):
            a, s = self.make(Resp(body={"id": "5"}))
            a.event_answer("5", answer)
            self.assertEqual(self.sent(s)[1], f"/api/v1/gtspp/statuses/5/{route}")
        a, s = self.make(Resp(body={}))
        a.delivery_report("5")
        self.assertEqual(self.sent(s)[1], "/api/v1/statuses/5/gtspp_delivery_report")
        a, s = self.make(Resp(body={}))
        a.follow_thread("5", False)
        self.assertEqual(self.sent(s)[1], "/api/v1/statuses/5/unfollow_thread")
        a, s = self.make(Resp(body={}))
        a.answer_friend_request("r1", True)
        self.assertEqual(self.sent(s)[1], "/api/v1/gtspp/friend_requests/r1/accept")

    def test_bookmark_folders_and_bubble(self):
        a, s = self.make(Resp(body={"id": "5"}))
        a.bookmark("5", True, folder="f1")
        self.assertEqual(self.sent(s)[2]["data"], {"folder_id": "f1"})
        a, s = self.make(Resp(body=[]))
        a.bookmarks(folder="f1")
        self.assertEqual(self.sent(s)[2]["params"]["folder_id"], "f1")
        a, s = self.make(Resp(body=[]))
        a.bubble_timeline(limit=5)
        self.assertEqual(self.sent(s)[1], "/api/v1/timelines/bubble")


class LinksTest(Base):
    """The ⋯ menu's new links done as every interface does them (common/links.py)."""

    def host(self, pick=None, text=""):
        from .test_common import Host

        class Picking(Host):
            def choose(self, title, text_, options, done, check=None):
                self.did.append(("choose", [k for k, _w in options]))
                done(pick if pick is not None else options[0][0], False)

            def ask_text(self, title, question, then, text_="", allow_empty=False):
                self.did.append(("ask", title))
                then(text)
        return Picking()

    def setUp(self):
        w = fakes.World()
        w.bookmark_folders = [{"id": "f1", "name": "Later"}]
        st = status("70", EVE, vis="public")
        st["url"] = "https://events.example/events/42"
        w.statuses["70"] = st
        w.statuses["m1"] = status("m1", ME, vis="public")
        w.delivery = {"m1": {"enabled": True, "servers": 1, "delivered": 1,
                             "hosts": [{"host": "a.example", "delivered": 1}]}}
        self.core, self.w = self.make(world=w)
        self.core.store.put_statuses([st, w.statuses["m1"]])
        self.core._refresh_lists()
        self.v = self.view(self.core)

    def test_rsvp(self):
        h = self.host()
        links.Links(self.v, h).open("fedtail:rsvpmaybe/70")
        self.assertEqual(self.w.event_calls[-1][1], "maybe")
        self.assertFalse([d for d in h.did if d[0] in ("error", "failed")])

    def test_delivery(self):
        h = self.host()
        links.Links(self.v, h).open("fedtail:delivery/m1")
        self.assertTrue(any(d[0] == "choose" for d in h.did))

    def test_into_a_folder_and_a_new_one(self):
        h = self.host(pick="f1")
        links.Links(self.v, h).open("fedtail:bmfolder/70")
        self.assertIn(["f1", "__none", "__new"], [d[1] for d in h.did if d[0] == "choose"])
        self.assertEqual(self.core.store.get_status("70")["pleroma"]["bookmark_folder"], "f1")
        h = self.host(pick="__new", text="Recipes")
        links.Links(self.v, h).open("fedtail:bmfolder/70")
        self.assertIn(("f2", "Recipes"), self.v.bookmark_folders)
        self.assertEqual(self.core.store.get_status("70")["pleroma"]["bookmark_folder"], "f2")


class SwitchesTest(Base):
    """[servers]: each thing of a server switched off — the core says it isn't there."""

    def test_title_circles_events_delivery_threads(self):
        w = fakes.World()
        w.circles = [{"id": "c1", "title": "Close"}]
        core, _w = self.make(world=w)
        v = self.view(core)
        for feature in ("title", "circle_visibility", "events", "delivery_report",
                        "thread_follow"):
            self.assertTrue(core.supports(feature), feature)
        self.assertTrue(compose.title_field(v))
        for key in ("post_title", "circles", "event_answers", "delivery_report",
                    "thread_follow"):
            core.cfg["servers"][key] = False
        for feature in ("title", "circle_visibility", "circles", "events", "delivery_report",
                        "thread_follow"):
            self.assertFalse(core.supports(feature), feature)
        self.assertFalse(compose.title_field(v))
        self.assertEqual(compose.circle_choices(v), [])
        self.assertTrue(core.supports("dislike"))  # not a switch of its own here

    def test_dislike_button_and_count(self):
        core, w = self.make()
        st = dict(status("80", BOB, vis="public"),
                  friendica={"dislikes_count": 3, "disliked": False, "platform": "friendica"})
        core.store.put_statuses([st])
        v = self.view(core)
        p = v.entry(core.store.get_status("80"))
        self.assertTrue(v.can_dislike(p))
        self.assertTrue(core.can_dislike(st))
        self.assertEqual(p.dislikes, 3)
        core.cfg["servers"]["dislike_button"] = False
        self.assertFalse(v.can_dislike(p))
        self.assertFalse(core.can_dislike(st))
        ctx = actions.Ctx(core.cfg, ME["id"], supports=core.supports,
                          can_dislike=v.can_dislike)
        self.assertNotIn("dislike", actions.button_words(p, ctx))
        core.cfg["servers"]["dislike_count"] = False
        self.assertEqual(v.entry(core.store.get_status("80")).dislikes, 0)  # made anew

    def test_friendica_channels_are_a_source(self):
        from fedtail.core import sources

        class Api:
            asked = []

            def list_timeline(self, list_id, **kw):
                self.asked.append(list_id)
                return []
        api = Api()
        src = sources.prefixed_source(api, "channel:foryou")
        src.fetch(limit=5)
        self.assertEqual(api.asked, ["channel:foryou"])
        self.assertIsNone(sources.prefixed_source(api, "channel:"))
