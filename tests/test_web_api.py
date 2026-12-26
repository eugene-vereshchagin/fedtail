"""The web page on the rest of the Mastodon API (0.20): a video's cover sent with it,
my post's pictures described anew in an edit, "who else shared this link" opening its
place."""

import json
import threading
import time

from fedtail import i18n
from fedtail.frontends.common import places as places_mod
from fedtail.frontends.web import server as web

from . import test_cli, test_web
from .fakes import BOB, ME, status
from .test_core import TmpDir


class WebApiTest(TmpDir):
    make = test_cli.CliTest.make
    req = test_web.WebTest.req
    upload = test_web.WebTest.upload

    def setUp(self):
        super().setUp()
        i18n.setup("en")
        self.core, self.w = self.make()
        self.core.connect().result()
        self.core.poll_once()
        self.key = web.load_key(self.core.paths.data_dir)
        self.srv = web.make_server(self.core, "127.0.0.1", 0, self.key)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def test_cover_goes_with_the_video(self):
        code, got = self.upload(b"\x00\x00\x00\x18ftypmp42", "clip.mp4")
        self.assertEqual(code, 200, got)
        code, cover = self.upload(b"\xff\xd8\xff\xe0jpeg", "cover.jpg")
        self.assertEqual(code, 200, cover)
        body = {"text": "a clip", "visibility": "public", "alt_ok": True,
                "media": [{"token": got["token"], "alt": "a cat", "cover": cover["token"]}]}
        code, _h, r = self.req("/api/post", body)
        self.assertEqual(code, 200, r)
        path, alt, focus, thumb = self.w.uploads[-1]
        self.assertEqual((alt, focus), ("a cat", None))
        self.assertTrue(thumb.endswith(cover["token"]))

    def test_pictures_alone_are_a_post(self):
        """A photo without a caption goes (Qt's rule): the page and the phone refused it
        as "empty" (31.10); nothing at all still is."""
        code, got = self.upload(b"\xff\xd8\xff\xe0jpeg", "cat.jpg")
        self.assertEqual(code, 200, got)
        body = {"text": "", "visibility": "public", "alt_ok": True,
                "media": [{"token": got["token"], "alt": "a cat"}]}
        code, _h, r = self.req("/api/post", body)
        self.assertEqual(code, 200, r)
        self.assertEqual(self.w.uploads[-1][1], "a cat")
        self.assertNotEqual(self.req("/api/post", {"text": "  "})[0], 200)

    def test_no_two_elements_of_the_page_share_an_id(self):
        """The post's title and the lane's were both #title: the field never worked, and
        the lane's name was hidden."""
        import re
        from pathlib import Path

        import fedtail
        page = (Path(fedtail.__file__).parent / "data/web/index.html").read_text("utf-8")
        ids = re.findall(r'\bid="([^"]+)"', page)
        self.assertEqual([i for i in set(ids) if ids.count(i) > 1], [])

    def test_the_card_says_whether_it_boosts(self):
        """The core's word on a boost (common/actions.can_boost), not each interface's:
        the phone offered one on followers' posts, and the server refused."""
        from fedtail.frontends.common import actions
        self.w.add(status("401", ME, text="mine, followers", vis="private"), home=True)
        self.w.add(status("402", ME, text="mine, public", vis="public"), home=True)
        self.core.poll_once()
        cards = {p["sid"]: p for p in json.loads(self.req("/api/lane?name=home")[2])["posts"]}
        self.assertFalse(cards["401"]["can_boost"])
        self.assertTrue(cards["402"]["can_boost"])
        self.assertTrue(actions.can_boost(type("P", (), {"visibility": "unlisted"})))
        me = json.loads(self.req("/api/me")[2])
        self.assertTrue(me["bookmark_button"])  # ui.bookmark_button, the windows' default

    def test_the_cards_follow_the_settings(self):
        """feed.link_cards, feed.custom_emoji, feed.text_markup, ui.alt_text,
        ui.media_grid, window.post_keys: the page shows what the windows show (it drew
        one way whatever they said, 21.11)."""
        st = self.w.add(status("403", BOB, text="~~old~~ :blob:", vis="public"), home=True)
        st["card"] = {"url": "https://news.example/a", "title": "A",
                      "image": "https://news.example/a.png"}
        st["emojis"] = [{"shortcode": "blob", "url": "https://example.test/blob.png"}]
        self.core.poll_once()

        def card():
            got = json.loads(self.req("/api/lane?name=home")[2])["posts"]
            return next(p for p in got if p["sid"] == "403")
        p = card()
        self.assertTrue(p["card"]["image"])
        self.assertIn("<s>old</s>", p["html"])
        self.assertIn("<img", p["html"])
        feed = self.core.cfg["feed"]
        feed.update(link_cards="text", custom_emoji=False, text_markup=False)
        self.addCleanup(feed.update, link_cards="full", custom_emoji=True, text_markup=True)
        p = card()
        self.assertEqual(p["card"]["image"], "")
        self.assertNotIn("<s>", p["html"])
        self.assertNotIn("<img", p["html"])
        feed["link_cards"] = "off"
        self.assertIsNone(card()["card"])
        me = json.loads(self.req("/api/me")[2])
        self.assertEqual((me["post_keys"], me["alt_text"], me["media_grid"]),
                         (True, "tooltip", "natural"))

    def test_edit_describes_my_pictures(self):
        mine = self.w.add(status("400", ME, text="pic", vis="public"), home=True)
        mine["media_attachments"] = [{"id": "m9", "type": "image",
                                      "url": "https://example.test/m9.png",
                                      "preview_url": "https://example.test/m9s.png",
                                      "description": "old"}]
        self.core.poll_once()
        r = json.loads(self.req("/api/link", {"url": "fedtail:edit/400"})[2])
        media = r["compose"]["media"]
        self.assertEqual([(m["id"], m["alt"]) for m in media], [("m9", "old")])
        body = {"text": "pic", "edit": "400",
                "media_edit": [{"id": "m9", "alt": "new words", "focus": None},
                               {"id": "nope", "alt": "x"}]}
        code, _h, out = self.req("/api/post", body)
        self.assertEqual(code, 200, out)
        self.assertEqual(self.w.statuses["400"]["media_attachments"][0]["description"],
                         "new words")
        # unchanged: no media attributes sent (the post's words only)
        self.assertEqual(self.srv.web._media_changes(
            self.srv.web.core.by_id("400"), [{"id": "m9", "alt": "new words"}]), {})

    def test_the_formatting_buttons(self):
        """post.format_bar: the page is told the buttons, and a button's work is asked of
        the server with the browser's UTF-16 positions."""
        self.core.cfg["account"]["markdown"] = "on"
        self.core.cfg["post"]["format_bar"] = "right"
        me = json.loads(self.req("/api/me")[2])
        bar = me["editor"]["format_bar"]
        self.assertEqual(me["editor"]["format_place"], "right")
        self.assertEqual([b["name"] for b in bar][:2], ["bold", "italic"])
        self.assertEqual(bar[0]["tip"], "Bold (Ctrl+B)")
        # "say hi 😀 now": 😀 is two UTF-16 units, so "hi 😀" is [4, 9) in the browser
        code, _h, got = self.req("/api/format", {"name": "bold", "text": "say hi 😀 now",
                                                 "start": 4, "end": 9})
        self.assertEqual(code, 200, got)
        self.assertEqual(json.loads(got), {"text": "say **hi 😀** now", "start": 6, "end": 11})
        self.core.cfg["post"]["format_bar"] = "off"
        self.assertEqual(json.loads(self.req("/api/me")[2])["editor"]["format_bar"], [])
        code, _h, _r = self.req("/api/format", {"name": "blink", "text": "x"})
        self.assertNotEqual(code, 200)

    def test_the_editor_layout(self):
        """The bar by the text holds what goes INTO the post (the marks, a line, the inserts),
        the strip under it what belongs to attachments, the ⋯ by Send what isn't the post's
        way out; the words they need reach the page."""
        from fedtail.frontends.web import server as web
        html = web.static_text("index.html")
        bar = html[html.index('id="format-bar"'):html.index('id="text"')]
        for ins in ("attach", "emoji-pick", "poll-toggle", "cw-toggle"):
            self.assertIn(f'id="{ins}"', bar)
        for out in ("sched-toggle", "discard", "draft-shelve", "drafts-open", "pics", "sensitive"):
            self.assertNotIn(f'id="{out}"', bar)
        strip = html[html.index('id="strip"'):html.index('id="pollbox"')]
        for mine in ("attached", "pics", "sensitive"):
            self.assertIn(f'id="{mine}"', strip)
        foot = html[html.index('class="dlg-foot"'):html.index('id="emoji-dlg"')]
        for mine in ("vis", "lang", "sched-toggle", "compose-more", "preview", "send"):
            self.assertIn(f'id="{mine}"', foot)
        # no buttons of their own for what the ⋯ menu holds now: the items carry the ids
        for gone in ("discard", "draft-shelve", "drafts-open"):
            self.assertNotIn(f'id="{gone}"', html)
        js = web.static_text("app.js")
        for item in ("draft-shelve", "drafts-open", "discard", "compose-close-item"):
            self.assertIn(f'"{item}"', js)
        self.assertIn("function balanceBar", js)
        self.assertIn("ResizeObserver", js)
        me = json.loads(self.req("/api/me")[2])
        for key in ("compose_more_tip", "close", "draft_shelve", "drafts_waiting_tip"):
            self.assertIn(key, me["words"])

    def test_link_posts_place(self):
        st = self.w.add(status("401", BOB, text="look", vis="public"), home=True)
        st["card"] = {"url": "https://news.example/a", "title": "A"}
        self.core.poll_once()
        r = json.loads(self.req("/api/link", {"url": "fedtail:linkposts/401"})[2])
        self.assertEqual(r["open"], {"page": "link", "arg": "https://news.example/a",
                                     "tab": ""})
        self.assertIn("link", places_mod.PLACES)
        page = json.loads(self.req("/api/page?name=link&arg=https%3A%2F%2Fnews.example%2Fa")[2])
        self.assertEqual([x["post"]["id"] for x in page["rows"] if x["kind"] == "post"],
                         ["401"])


    def test_the_curtains_opossum(self):
        # the empty lane's opossum: still, and swinging while a round is on
        import urllib.request
        for path, magic, kind in (("/possum.png", b"\x89PNG", "image/png"),
                                  ("/possum.gif", b"GIF89a", "image/gif")):
            r = urllib.request.Request(self.base + path,
                                       headers={"Cookie": f"{web.COOKIE}={self.key}"})
            with urllib.request.urlopen(r, timeout=30) as resp:
                self.assertEqual(resp.headers["Content-Type"], kind)
                self.assertTrue(resp.read().startswith(magic))
        from fedtail.frontends.common import sidebar
        self.assertFalse(sidebar.polling(self.srv.web.core))
        self.core._polling = True
        self.assertTrue(sidebar.polling(self.srv.web.core))
        got = self.srv.web.wait_answer(-5, -1, -1, -1)
        self.assertTrue(got["busy"])
        self.assertIn("updat", got["status"])
        self.core._polling = False

    def test_columns_start_kept_and_off(self):
        # ❯ on the web page: the lanes side by side, as the windows' columns
        # an account with lists (26.10: a 502 on the first real one — the View's lists
        # are objects, the test world had none)
        self.core.lists = [{"id": "7", "title": "Friends", "exclusive": False}]
        self.core.cfg["ui"]["columns"] = ["list:Friends", "home"]
        code, _h, r = self.req("/api/columns")
        self.assertEqual(code, 200, r)
        self.core.cfg["ui"]["columns"] = []
        got = json.loads(self.req("/api/columns")[2])
        self.assertEqual(got["names"], ["home", "replies", "activity"])  # the default
        self.assertEqual((got["layout"], got["width"]), ("single", 460))
        code, _h, r = self.req("/api/columns", {"names": ["replies", "home", "home"]})
        self.assertEqual(code, 200, r)
        self.assertEqual(json.loads(r)["names"], ["replies", "home"])
        self.assertEqual(self.core.get_state("columns"), ["replies", "home"])
        self.assertEqual(self.core._active_lanes, {"replies", "home"})
        self.assertEqual(json.loads(self.req("/api/columns")[2])["names"],
                         ["replies", "home"])  # as left: for every window
        self.assertEqual(self.req("/api/columns", {"names": ["nope"]})[0], 400)
        self.assertEqual(self.req("/api/columns", {"names": []})[0], 400)
        self.req("/api/columns", {"on": False})
        self.assertEqual(self.core._active_lanes, set())
        self.assertEqual(self.core.get_state("columns"), ["replies", "home"])  # kept


class WebProfileTest(TmpDir):
    """A profile as the windows have it: the pinned posts on top (once), what the person
    puts forward, and page after page further back."""
    make = test_cli.CliTest.make

    def setUp(self):
        super().setUp()
        i18n.setup("en")
        self.core, self.w = self.make()
        self.core.connect().result()
        self.core.poll_once()
        self.web = web.Web(self.core, None)

    def test_pinned_featured_and_further_back(self):
        from tests import fakes
        b_posts = [f"{i:03d}" for i in range(201, 209)]  # more than a page (page_size 3)
        for m, i in enumerate(b_posts):
            self.w.add(fakes.status(i, fakes.BOB, minute=m, vis="public", text=f"b{i}"))
        pin = b_posts[0]  # the oldest, pinned: on top all the same
        self.w.statuses[pin]["pinned"] = True
        self.w.featured["B"] = {"tags": [{"name": "fediverse", "statuses_count": "12"}],
                                "people": [fakes.NEWS]}
        got = self.web.account("B", "all")
        ids = [p["sid"] for p in got["posts"]]
        self.assertEqual(ids[0], pin)
        self.assertTrue(got["posts"][0]["pinned"])
        self.assertEqual(ids.count(pin), 1)  # not twice
        self.assertEqual([f["title"] for f in got["featured"]],
                         ["Often writes about:", "Recommends:"][:len(got["featured"])])
        self.assertIn("#fediverse (12)", got["featured"][0]["text"])
        self.assertEqual(got["featured"][1]["people"][0]["id"], "N")
        seen = set(ids)
        more = got["older"]
        for _round in range(10):  # page by page until my server has nothing older
            if not more or more["cursor"]:
                break
            nxt = self.web.account_more("B", "all", got["max_id"], more["cursor"])
            seen |= {p["sid"] for p in nxt["posts"]}
            got, more = nxt, nxt["older"]
        self.assertEqual(seen, set(b_posts))

    def test_a_profile_i_follow_says_since_when(self):
        """The date I follow someone since is ISO text (core.followed_since): the page's
        and the phone's profile of everyone followed through fedtail failed with
        "'str' object has no attribute 'astimezone'" (31.10)."""
        self.w.following.add("B")
        self.core.store.kv_set("followed_at", {"B": "2026-10-31T10:00:00+00:00"})
        got = self.web.account("B", "all")
        self.assertTrue(got["relation"]["following"])
        self.assertIn("following since 31.10.2026", " ".join(got["meta"]))

    def test_origin_step_by_step(self):
        """Their own server: the addresses first, then the posts a few at a time."""
        from unittest import mock

        from tests import fakes
        st = fakes.status("401", fakes.BOB, minute=1, vis="public", text="old one")
        self.w.add(st, home=True)
        self.core.poll_once()
        acc = object()  # who they are: only what the patched calls below are given
        uris = ["https://far.example/s/1", "http://plain.example/s/2"]
        with mock.patch.object(self.core, "account", return_value=_done(acc)), \
                mock.patch.object(self.core, "older_from_origin",
                                  return_value=_done((uris, None))) as older, \
                mock.patch.object(self.web, "_remote_host", return_value="far.example"):
            got = self.web.origin_list("B", "origin")
        self.assertEqual(got["uris"], uris)
        self.assertIsNone(older.call_args[0][1])  # from their newest
        self.assertFalse(older.call_args.kwargs["resolve"])  # addresses only, fast
        self.assertIn("{n}", got["words"]["fetching"])
        self.assertIsNone(got["older"])  # nothing further back: no button
        with mock.patch.object(self.core, "resolve_statuses",
                               return_value=_done([self.core.store.get_status("401")])) as res:
            got = self.web.origin_fetch("B", uris, "all")
        self.assertEqual(res.call_args[0][0], uris[:1])  # https only
        self.assertEqual([p["sid"] for p in got["posts"]], ["401"])
        with mock.patch.object(self.web, "_remote_host", return_value=""):
            self.assertEqual(self.web.origin_list("B")["uris"], [])
        self.assertEqual(self.web.origin_fetch("B", [])["posts"], [])

    def test_the_core_s_question(self):
        """A first follow list (Nostr): asked on the page, and done on "yes" only."""
        from unittest import mock

        from fedtail.protocols.base import AskFirst
        api, began = self.core.api, []
        real = type(api).follow

        def follow(me, acc_id, on=True):
            if not began:
                raise AskFirst("follow_list", "no list of yours")
            return real(me, acc_id, on)

        def begin(me, acc_id):
            began.append(1)
            return real(me, acc_id)
        with mock.patch.object(type(api), "follow", follow), \
                mock.patch.object(type(api), "begin_follow_list", begin, create=True):
            with self.assertRaises(AskFirst):
                self.web.follow(BOB["id"], True)
            ask = self.web.wait_answer(-99, -1)["ask"]
            self.assertEqual(ask["title"], i18n._("ask_follow_list_title"))
            self.assertIn(BOB["acct"], ask["text"])
            self.web.ask_answer(ask["n"], False)
            self.assertNotIn("ask", self.web.wait_answer(-99, -1))
            self.assertEqual((self.web.ask_answer(ask["n"], True), began), ({}, []))  # over
            with self.assertRaises(AskFirst):
                self.web.follow(BOB["id"], True)
            again = self.web.wait_answer(-99, -1)["ask"]
            self.assertNotEqual(again["n"], ask["n"])
            self.assertIn(BOB["acct"], self.web.ask_answer(again["n"], True)["said"])
            self.assertEqual(began, [1])

    def test_the_token_refused(self):
        """The server no longer takes the token: the page hears it with the news."""
        self.assertNotIn("auth_failed", self.web.wait_answer(-99, -1))
        self.assertNotIn("ask", self.web.wait_answer(-99, -1))
        self.core.emit("auth_failed", "HTTP 401")
        got = self.web.wait_answer(-99, -1)
        self.assertEqual(got["auth_failed"]["title"], i18n._("auth_failed_title"))

    def test_completion_of_names_tags_emoji(self):
        """The editor's #tag, @name, :emoji: — the windows' completion, on the page."""
        from tests import fakes
        st = fakes.status("301", fakes.BOB, minute=1, vis="public", text="про #fediverse")
        st["tags"] = [{"name": "fediverse"}]
        self.w.add(st, home=True)
        self.core.poll_once()
        self.web.complete("")  # the first call warms what completion reads
        time.sleep(0.3)
        got = self.web.complete("привет @bo")
        self.assertEqual(got["word"], "@bo")
        self.assertTrue(any(i["insert"].startswith("@bob") for i in got["items"]), got)
        got = self.web.complete("и #fed")
        self.assertIn("#fediverse", [i["insert"] for i in got["items"]])
        self.assertEqual(self.web.complete("просто слово")["items"], [])

    def test_emoji_with_pictures_and_all_of_them(self):
        """The server's emoji: completed with their pictures (the phone's chips), and the
        picker's list of all of them — fetched when opened first, by category."""
        self.w.emoji = [{"shortcode": "blobcat", "static_url": "https://e/bc.png",
                         "category": "blobs"},
                        {"shortcode": "catjam", "url": "https://e/cj.gif"},
                        {"shortcode": "hidden", "url": "https://e/h.png",
                         "visible_in_picker": False}]
        got = self.web.emoji_list()["items"]  # before any completion warmed them
        self.assertEqual([e["code"] for e in got], ["catjam", "blobcat"])
        self.assertEqual(got[1], {"code": "blobcat", "url": "https://e/bc.png",
                                  "category": "blobs"})
        self.web.complete("")
        got = self.web.complete("ну :cat")
        self.assertEqual(got["word"], ":cat")
        pics = {i["insert"]: i.get("picture") for i in got["items"]}
        self.assertEqual(pics[":catjam:"], "https://e/cj.gif")
        self.assertEqual(pics[":blobcat:"], "https://e/bc.png")


def _done(value):
    from concurrent.futures import Future
    f = Future()
    f.set_result(value)
    return f
