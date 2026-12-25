"""The web interface's server: the key, the page, the API — over real HTTP on localhost."""

import json
import os
import stat
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

from fedtail import i18n
from fedtail.frontends.web import server as web

from . import test_cli
from .fakes import BOB, ME, status
from .test_core import TmpDir


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class WebTest(TmpDir):
    make = test_cli.CliTest.make

    def setUp(self):
        super().setUp()
        i18n.setup("en")
        self.core, self.w = self.make()
        self.w.add(status("001", ME, minute=1, text="my <b>post</b>", vis="public"), home=True)
        hostile = status("002", BOB, "001", "ME", minute=2,
                         text='hi <script>alert(1)</script><a href="javascript:x()">x</a>')
        self.w.add(hostile, home=True, mention=True)
        self.core.connect().result()
        self.core.poll_once()
        self.key = web.load_key(self.core.paths.data_dir)
        self.srv = web.make_server(self.core, "127.0.0.1", 0, self.key)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def test_a_post_with_its_layout_gives_blocks_and_the_grid_keeps_the_gallery(self):
        """feed.inline_images: text, picture, text for the page; "index" its place among
        the post's media (the viewer opens there); a post without a layout has none."""
        from fedtail.core.view import View
        st = status("050", BOB, minute=3, vis="public", text="plain")
        st["media_attachments"] = [
            {"id": "m1", "type": "image", "url": "https://example.test/c/a.jpg",
             "preview_url": "https://example.test/c/a_s.jpg", "remote_url": None,
             "description": "a river", "meta": {}},
            {"id": "m2", "type": "image", "url": "https://example.test/c/b.jpg",
             "preview_url": None, "remote_url": None, "description": None, "meta": {}}]
        self.w.add(st, home=True)
        self.core.poll_once()
        view = View(self.core)
        self.assertEqual(web.post_json(view, view.entry(self.core.store.get_status("050")))
                         ["blocks"], [])
        self.core.store.set_inline("050", {"v": 1, "edited": "", "blocks": [
            {"kind": "text", "html": "<p>before <b>x</b></p>"},
            {"kind": "image", "src": "https://fabler.test/p/a.jpg", "alt": "a river",
             "link": "https://fabler.test/photos/1", "media_id": "m2"},
            {"kind": "text", "html": "<p>after</p>"}]})
        out = web.post_json(view, view.entry(self.core.store.get_status("050")))
        kinds = [b["kind"] for b in out["blocks"]]
        self.assertEqual(kinds, ["text", "image", "text"])
        img = out["blocks"][1]
        self.assertEqual((img["media_id"], img["index"]), ("m2", 1))
        self.assertEqual(img["link"], "https://fabler.test/photos/1")
        self.assertEqual(len(out["media"]), 2)  # the gallery keeps every picture

    def test_a_video_my_server_wouldnt_take_is_a_video_tile(self):
        """feed.media_from_origin: the page gets a video with the picture from its
        author's server and its own address to play from, not a file line."""
        from fedtail.core.view import View
        from tests import test_origin_media as om
        view = View(self.core)
        self.core._origin_json = lambda url: om.PEERTUBE
        self.core._origin_api_json = lambda url: None
        st = om.post(om.PT_URI, om.unknown(om.PT_FILE))
        with mock.patch.object(self.core.bg, "submit", lambda f, *a: f(*a)):
            (m,) = web.post_json(view, view.entry(st))["media"]
        self.assertEqual((m["kind"], m["url"]), ("video", om.PT_FILE))
        self.assertIn("thumbnails%2F850.jpg", m["preview"])
        self.assertNotIn("file", m)
        self.core.cfg["feed"]["media_from_origin"] = False  # off: as it was, a file
        (m,) = web.post_json(view, view.entry(st))["media"]
        self.assertEqual(m["kind"], "unknown")

    def test_notifications_and_places(self):
        """What the windows notify about comes to the page with the news (the browser
        shows it); the places of the ≡ menu open and their buttons work."""
        webs = self.srv.web
        self.assertEqual(webs.notes_since(-1), ([], 0))  # a page that just opened: nothing
        self.w.add(status("050", BOB, "001", "ME", minute=50, text="ping"), mention=True)
        self.core.poll_once()
        got = json.loads(self.req("/api/wait?v=-5&s=0&n=0")[2])
        self.assertTrue(got["notes"])
        self.assertIn("ping", got["notes"][0]["body"])
        # the tab in front, that lane open: quiet about it, not about the others — the
        # windows' rule (notifytext.quiet); the page was quiet about every lane (21.11)
        lane = got["notes"][0]["lane"]
        looking = json.loads(self.req(f"/api/wait?v=-5&s=0&n=0&looking={lane}")[2])
        self.assertEqual(looking["notes"], [])
        self.assertTrue(json.loads(self.req("/api/wait?v=-5&s=0&n=0&looking=home")[2])
                        ["notes"])
        self.core.cfg["notify"]["when_focused"] = True
        self.assertTrue(json.loads(self.req(f"/api/wait?v=-5&s=0&n=0&looking={lane}")[2])
                        ["notes"])
        self.core.cfg["notify"]["when_focused"] = False
        webs.error_said("a part not sent")  # the core's errors: always said
        self.assertIn("a part not sent", [n["body"] for n in json.loads(self.req(
            f"/api/wait?v=-5&s=0&n=0&looking={lane}")[2])["notes"]])
        names = [x["name"] for x in json.loads(self.req("/api/places")[2])]
        for n in ("search", "lists", "silence", "help"):
            self.assertIn(n, names)
        page = json.loads(self.req("/api/page?name=lists")[2])
        self.assertEqual(page["submit"]["act"], ["lists", "new", ""])
        r = json.loads(self.req("/api/place", {"act": ["lists", "new", ""],
                                               "values": {"title": "Друзья"}})[2])
        self.assertTrue(r.get("refresh"))
        page = json.loads(self.req("/api/page?name=lists")[2])
        self.assertEqual([x["title"] for x in page["rows"]], ["Друзья"])
        self.assertEqual(self.req("/api/place", {"act": ["lists", "boom", ""]})[0], 400)
        self.assertEqual(self.req("/api/page?name=nope")[0], 400)
        help_page = json.loads(self.req("/api/page?name=help")[2])
        self.assertIn("<h1", help_page["rows"][0]["html"])

    def test_the_settings_page_offers_the_looks(self):
        """Settings: "Look: Full · Minimal" as a row of two buttons; a press writes the
        look's keys into config.toml (read at the start: the words say so) and the page
        shows the mark on it."""
        from fedtail.core import config, looks
        f = self.core.paths.config_file
        f.write_text(config.example_text("en"), "utf-8")
        page = json.loads(self.req("/api/page?name=settings")[2])
        row = next(r for r in page["rows"] if r["key"] == "_look")
        self.assertEqual([b["label"].lstrip("✓ ") for b in row["buttons"]],
                         [i18n._("look_full"), i18n._("look_standard"),
                          i18n._("look_minimal")])
        self.assertTrue(row["buttons"][0]["label"].startswith("✓"))
        self.assertTrue(row["buttons"][1]["tip"])
        r = json.loads(self.req("/api/place", {"act": row["buttons"][2]["act"]})[2])
        self.assertTrue(r.get("refresh"))
        self.assertIn(i18n._("settings_after_restart"), r["message"])
        self.assertEqual(looks.current_of_text(f.read_text("utf-8")), "minimal")
        page = json.loads(self.req("/api/page?name=settings")[2])
        row = next(r for r in page["rows"] if r["key"] == "_look")
        self.assertTrue(row["buttons"][2]["label"].startswith("✓"))
        self.assertEqual(self.req("/api/place", {"act": ["settings", "look", "huge"]})[0], 400)

    def test_the_settings_page_has_the_two_levels(self):
        """Settings: "Main · Advanced" as a row of two buttons; Advanced brings the own lane
        sets and "What is on the screen" tabs up, with the button to the lane editor."""
        from fedtail.core import config
        self.core.paths.config_file.write_text(config.example_text("en"), "utf-8")
        page = json.loads(self.req("/api/page?name=settings")[2])
        self.assertEqual(page["tab"], "presets")
        row = next(r for r in page["rows"] if r["key"] == "_level")
        self.assertEqual([b["label"].lstrip("✓ ") for b in row["buttons"]],
                         [i18n._("settings_level_main"), i18n._("settings_level_advanced")])
        self.assertTrue(row["buttons"][0]["label"].startswith("✓"))
        self.assertTrue(any(f["name"] == "lanes.preset" for f in page["form"]))
        r = json.loads(self.req("/api/place", {"act": row["buttons"][1]["act"]})[2])
        self.assertEqual(r["open"], {"page": "settings", "tab": "+lane_sets"})
        page = json.loads(self.req("/api/page?name=settings&tab=%2Blane_sets")[2])
        self.assertEqual([t[0] for t in page["tabs"]][:2], ["+shown", "+lane_sets"])
        self.assertTrue(any(r["key"] == "_lanes" for r in page["rows"]))
        self.assertFalse(any(r["key"] == "_look" for r in page["rows"]))

    def test_pictures_come_through_the_page_s_own_server(self):
        """The page's pictures are /pic: the windows' disk cache, fetched into it the
        checked way when missing — some servers give pictures to no other site, and the
        browser had asked them itself (grey avatars, 29.10)."""
        from fedtail.frontends.common import images as pictures

        from .test_fetch_picture import png
        url = "https://pics.example/avatar.png"
        self.assertEqual(web._pic(url), "/pic?u=https%3A%2F%2Fpics.example%2Favatar.png")
        self.assertEqual(web._pic("http://pics.example/a.png"), "")  # never plain http
        p = pictures.picture_path(self.core.paths.cache_dir, url)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(png())
        r = urllib.request.Request(self.base + web._pic(url),
                                   headers={"Cookie": f"{web.COOKIE}={self.key}"})
        with urllib.request.urlopen(r, timeout=30) as resp:
            self.assertEqual(resp.headers["Content-Type"], "image/png")
            self.assertEqual(resp.read(), png())
            # kept a day by the browser: one Cache-Control, not no-store beside it
            # (the browser took no-store and fetched every face at every redraw)
            self.assertEqual(resp.headers.get_all("Cache-Control"),
                             ["private, max-age=86400"])
        # not in the cache and nowhere to get it from (the tests are offline): 404
        self.assertEqual(self.req(web._pic("https://nowhere.example/x.png"))[0], 404)
        self.assertEqual(self.req("/pic?u=" + url, cookie=False)[0], 403)
        self.assertNotIn("https:", web.CSP.split("img-src")[1].split(";")[0])
        # an attachment's picture before it goes: the page's own object URL
        self.assertIn("blob:", web.CSP.split("img-src")[1].split(";")[0])

    def test_a_page_that_hangs_up_is_no_error(self):
        # a reload or a closed tab while /api/wait waits: the answer has nowhere to go —
        # no traceback on the terminal (it was two BrokenPipeErrors), the server goes on
        import contextlib
        import io
        import socket
        import struct
        from unittest import mock
        err = io.StringIO()
        with contextlib.redirect_stderr(err), mock.patch.object(web, "WAIT_SECONDS", 0.5):
            for _ in range(3):
                s = socket.create_connection(self.srv.server_address[:2])
                s.sendall(f"GET /api/wait?v=0 HTTP/1.1\r\nHost: x\r\n"
                          f"Cookie: {web.COOKIE}={self.key}\r\n\r\n".encode())
                # close at once with a reset: the answer's write fails
                s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                s.close()
            time.sleep(1.2)
        self.assertNotIn("Traceback", err.getvalue())
        self.assertNotIn("BrokenPipe", err.getvalue())
        self.assertEqual(self.req("/api/me")[0], 200)

    def req(self, path, body=None, cookie=True, header=True):
        headers = {}
        if cookie:
            headers["Cookie"] = f"{web.COOKIE}={self.key}"
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
            if header:
                headers["X-Fedtail"] = "1"
        r = urllib.request.Request(self.base + path, data=data, headers=headers)
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, resp.headers, resp.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read().decode()

    def upload(self, data, name):
        r = urllib.request.Request(self.base + "/api/upload", data=data, headers={
            "Cookie": f"{web.COOKIE}={self.key}", "X-Fedtail": "1",
            "X-Name": urllib.parse.quote(name), "Content-Type": "application/octet-stream"})
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_a_burst_of_events_is_one_change_for_the_page(self):
        """07.12: an answered follow request made the lane draw for each event of the
        burst. The long poll waits for the lanes to stand still a moment: one answer."""
        import threading
        import time
        webs = self.srv.web
        since = webs.version
        got = []
        t = threading.Thread(target=lambda: got.append(webs.wait(since, timeout=5)))
        t.start()
        time.sleep(0.05)
        for _i in range(5):  # five events 60 ms apart
            webs.bump()
            time.sleep(0.06)
        t.join(3)
        self.assertEqual(got, [since + 5])  # all five in the one answer
        t0 = time.monotonic()  # nothing new: answered at its timeout, no extra wait
        self.assertEqual(webs.wait(webs.version, timeout=0.2), since + 5)
        self.assertLess(time.monotonic() - t0, 0.6)

    def test_one_posts_pictures(self):
        """The editor's "Pictures:" (post.picture_presets): the presets and "One's own…"
        listed, one's own checked by the core, kept in the draft, sent with the post —
        the settings untouched (a tester, 100)."""
        from unittest import mock

        from fedtail.frontends.common import compose as cc
        me = json.loads(self.req("/api/me")[2])
        menu = me["editor"]["pictures"]
        self.assertEqual(menu[0][0], "")
        self.assertIn("light", [c for c, _l in menu])
        self.assertEqual(menu[-1][0], cc.OTHER_LANG)  # "One's own…" last
        got = json.loads(self.req("/api/pictures_choice", {"text": " jpeg  70 480 "})[2])
        self.assertEqual(got["choice"], "jpeg 70 480")
        code, _h, body = self.req("/api/pictures_choice", {"text": "gif 5"})
        self.assertEqual(code, 400)
        self.assertIn("gif 5", body)
        self.req("/api/draft_save", {"key": "new", "snap": {"text": "с картинкой",
                                                            "pictures": "light"}})
        st = json.loads(self.req("/api/draft_start", {"reply_to": ""})[2])
        self.assertEqual(st["pictures"], "light")
        seen = {}
        real = cc.fit_media

        def fit(*a, **kw):
            seen["pictures"] = kw.get("pictures")
            return real(*a, **kw)
        _code, tok = self.upload(b"\x89PNG fake", "кот.png")
        with mock.patch.object(cc, "fit_media", fit):
            code, _h, body = self.req("/api/post", {
                "text": "смотрите", "visibility": "public", "pictures": "small",
                "media": [{"token": tok["token"], "alt": "кот"}]})
        self.assertEqual(code, 200, body)
        self.assertEqual(seen["pictures"], "small")
        self.assertEqual(self.core.cfg["post"]["photo_format"], "webp")  # untouched
        js = web.static_text("app.js")
        self.assertIn("pictures: picsChoice()", js)
        self.assertIn('"/api/pictures_choice"', js)
        self.assertIn('id="pics"', web.static_text("index.html"))
        self.core.cfg["post"]["picture_choice"] = False  # off: nothing to choose from
        self.addCleanup(self.core.cfg["post"].__setitem__, "picture_choice", True)
        self.assertEqual(json.loads(self.req("/api/me")[2])["editor"]["pictures"], [])

    def test_picture_editor(self):
        """"Edit the picture…" on the page (a tester, 102): the core's preview of an edit
        as PNG, the edit applied — a new token, its file the edited copy (a crop makes it
        smaller), the first one kept; a bad token refused, a junk edit normalised."""
        import base64
        import io

        from fedtail.frontends.common import imageedit
        if not imageedit.available():
            self.skipTest("no Pillow")
        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (200, 100), "#3060a0").save(buf, "JPEG")
        _code, got = self.upload(buf.getvalue(), "фото.jpg")
        token = got["token"]
        me = json.loads(self.req("/api/me")[2])
        facts = me["editor"]["image_edit"]
        self.assertIn(".jpg", facts["exts"])
        self.assertNotIn(".gif", facts["exts"])
        self.assertEqual(facts["words"]["img_crop"], "Crop")
        self.assertIs(facts["button"], True)  # post.picture_edit_button
        self.core.cfg["post"]["picture_edit_button"] = False
        self.addCleanup(self.core.cfg["post"].__setitem__, "picture_edit_button", True)
        self.assertIs(json.loads(self.req("/api/me")[2])["editor"]["image_edit"]["button"], False)
        self.core.cfg["post"]["picture_edit_button"] = True
        self.assertIn("ie.button !== false", web.static_text("app.js"))
        self.assertEqual(me["words"]["img_edit"], i18n._("img_edit"))
        code, _h, body = self.req("/api/image_preview", {
            "token": token, "edit": {"rotate": 90, "brightness": 1.5}, "side": 100})
        self.assertEqual(code, 200, body)
        r = json.loads(body)
        png = base64.b64decode(r["png"])
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertEqual((r["width"], r["height"]), (50, 100))  # turned, made to fit
        edit = {"crop": [0, 0, 0.5, 0.5], "marks": [
            {"kind": "rect", "points": [[0.1, 0.1], [0.3, 0.3]], "color": "#00ff00"}]}
        code, _h, body = self.req("/api/image_apply", {"token": token, "edit": edit})
        self.assertEqual(code, 200, body)
        r = json.loads(body)
        self.assertNotEqual(r["token"], token)
        new = self.core.paths.data_dir / "web-uploads" / r["token"]
        with Image.open(new) as im:
            self.assertEqual(im.size, (100, 50))  # cropped
        self.assertTrue((self.core.paths.data_dir / "web-uploads" / token).is_file())
        self.assertTrue(base64.b64decode(r["png"]).startswith(b"\x89PNG"))
        # the edited copy is an attachment as any: it is posted
        code, _h, body = self.req("/api/post", {"text": "обрезано", "visibility": "public",
                                                "media": [{"token": r["token"], "alt": "x"}]})
        self.assertEqual(code, 200, body)
        # nothing done: the same picture; junk normalised, not refused
        junk = {"rotate": "x", "brightness": "bright", "marks": [{"kind": "bomb"}, 7,
                {"kind": "text", "points": [[0.5, 0.5]], "text": "  "}], "crop": "all"}
        r = json.loads(self.req("/api/image_apply", {"token": token, "edit": junk})[2])
        self.assertEqual(r["token"], token)  # only junk: nothing to do
        r = json.loads(self.req("/api/image_apply", {"token": token, "edit": {}})[2])
        self.assertEqual((r["token"], r["size"]), (token, len(buf.getvalue())))
        self.assertEqual(self.req("/api/image_preview", {"token": token, "edit": junk})[0], 200)
        self.assertEqual(self.req("/api/image_preview", {"token": token, "edit": "junk"})[0],
                         200)
        # tokens as the post takes them: nothing outside the uploads, no film
        for bad in ("../state.db", "../../x.jpg", "nonexistent00000.jpg", 5, None):
            for path in ("/api/image_preview", "/api/image_apply"):
                self.assertEqual(self.req(path, {"token": bad, "edit": {}})[0], 400, (bad, path))
        _code, gif = self.upload(b"GIF89a fake", "кот.gif")
        self.assertEqual(self.req("/api/image_apply", {"token": gif["token"],
                                                       "edit": {"rotate": 90}})[0], 400)
        js = web.static_text("app.js")
        self.assertIn('"/api/image_apply"', js)
        self.assertIn("function editPicture", js)

    def test_editor_media_poll_schedule_and_lane_choices(self):
        """The editor as the windows': a picture with its description, a poll, later;
        a lane's choices (common/lane.py): posts only, the media funnel."""
        me = json.loads(self.req("/api/me")[2])
        self.assertIs(me["command_line"], False)  # Point's line hidden: ":" brings it
        self.assertEqual(me["editor"]["limit"], self.core.caps.max_characters)
        self.assertEqual(me["editor"]["languages"][0][0], "")
        from fedtail.core import config
        self.assertEqual(me["editor"]["parts"], list(config.EDITOR_PARTS))  # post.editor_parts
        self.assertEqual(me["editor"]["char_counter"], "always")  # post.char_counter
        self.assertNotIn("counter_near", me["editor"])  # the core counts; the page draws
        chk = json.loads(self.req("/api/compose_check", {"text": "hi"})[2])
        self.assertIs(chk["counter"], True)
        self.core.cfg["post"]["editor_parts"] = ["poll"]
        self.core.cfg["post"]["char_counter"] = "off"
        me2 = json.loads(self.req("/api/me")[2])["editor"]
        self.assertEqual((me2["parts"], me2["char_counter"]), (["poll"], "off"))
        long = {"text": "x" * (me["editor"]["limit"] + 1)}
        chk = json.loads(self.req("/api/compose_check", long)[2])
        self.assertIs(chk["counter"], False)
        self.assertTrue(chk["over_line"])
        # a chain: the longest part counts, not the whole text — nothing over, no line
        lim = me["editor"]["limit"]
        chain = {"text": "a" * (lim - 10) + "\n---\n" + "b" * (lim - 10)}
        chk = json.loads(self.req("/api/compose_check", chain)[2])
        self.assertEqual((chk["parts"], chk["over"], chk["over_line"]), (2, False, ""))
        self.core.cfg["post"]["editor_parts"] = list(config.EDITOR_PARTS)
        self.core.cfg["post"]["char_counter"] = "always"
        code, got = self.upload(b"\x89PNG fake", "кот.png")
        self.assertEqual(code, 200)
        token = got["token"]
        self.assertTrue(token.endswith(".png"))
        stored = self.core.paths.data_dir / "web-uploads" / token
        self.assertTrue(stored.is_file())
        code, _h, body = self.req("/api/post", {"text": "смотрите", "visibility": "public",
                                                "media": [{"token": token, "alt": "кот"}],
                                                "sensitive": True})
        self.assertEqual(code, 200, body)
        self.assertEqual(self.w.uploads[-1][1], "кот")
        self.assertTrue(self.w.extras[-1]["sensitive"])
        self.assertFalse(stored.exists())  # sent: the copy gone
        self.assertEqual(self.req("/api/post", {"text": "x", "media": [{"token": "../x"}]})[0],
                         400)
        self.assertEqual(self.upload(b"", "x.png")[0], 413)
        self.req("/api/post", {"text": "что выбрать?", "visibility": "public",
                               "poll": {"options": ["а", "б", ""], "expires_in": 3600}})
        self.assertEqual(self.w.extras[-1]["poll"],
                         {"options": ["а", "б"], "expires_in": 3600, "multiple": False})
        r = json.loads(self.req("/api/post", {"text": "утром", "visibility": "public",
                                              "scheduled_at": "2099-10-15T09:30"})[2])
        self.assertTrue(r["scheduled"])
        self.assertTrue(self.w.scheduled[-1]["scheduled_at"].endswith("Z"))
        # the lane's choices: posts only hides replies
        lane = json.loads(self.req("/api/lane?name=home")[2])
        self.assertEqual([f[0] for f in lane["filters"]],
                         ["all", "posts", "chip:1", "chip:2", "chip:3", "unread"])
        self.req("/api/lane_set", {"name": "home", "filter": "posts"})
        lane = json.loads(self.req("/api/lane?name=home")[2])
        self.assertEqual(lane["filter"], "posts")
        self.assertFalse(any(p["reply_to"] for p in lane["posts"]))
        self.req("/api/lane_set", {"name": "home", "filter": "all"})
        self.req("/api/lane_set", {"name": "home", "media": "text", "on": False})
        lane = json.loads(self.req("/api/lane?name=home")[2])
        self.assertTrue(lane["media"]["active"])
        self.assertTrue(all(p["media"] for p in lane["posts"]))
        self.req("/api/lane_set", {"name": "home", "media": "reset"})
        lane = json.loads(self.req("/api/lane?name=home")[2])
        self.assertFalse(lane["media"]["active"])
        words = lane["posts"][0]["words"]
        self.assertEqual(words["meta"][0]["kind"], "time")

    def test_page_script_parses(self):
        """app.js is valid JavaScript (node --check, where node is): a slip shows here,
        not as a blank page."""
        import shutil
        import subprocess
        from pathlib import Path
        node = shutil.which("node")
        if not node:
            self.skipTest("no node")
        js = Path(web.__file__).resolve().parent.parent.parent / "data" / "web" / "app.js"
        r = subprocess.run([node, "--check", str(js)], capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_cookie_age_by_bind(self):
        """Loopback keeps web.login_days; a page on a network is capped by
        web.lan_login_days; behind a container's port map the plain days count."""
        wc = {"login_days": 400, "lan_login_days": 1}
        self.assertEqual(web.login_days(wc, "127.0.0.1"), 400)
        self.assertEqual(web.login_days(wc, "::1"), 400)
        self.assertEqual(web.login_days(wc, "0.0.0.0"), 1)
        self.assertEqual(web.login_days(wc, "192.168.1.5"), 1)
        self.assertEqual(web.login_days({"login_days": 3, "lan_login_days": 9}, "0.0.0.0"), 3)
        with mock.patch.dict(os.environ, {"FEDTAIL_BEHIND_PORT_MAP": "1"}):
            self.assertEqual(web.login_days(wc, "0.0.0.0"), 400)
        # …and on the wire, from a server really bound to every address
        srv = web.make_server(self.core, "0.0.0.0", 0, self.key)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        def ask(path, cookie=""):
            try:
                with urllib.request.build_opener(NoRedirect).open(urllib.request.Request(
                        base + path, headers={"Cookie": cookie}), timeout=10) as r:
                    return r.status, r.headers
            except urllib.error.HTTPError as e:
                return e.code, e.headers
        code, h = ask(srv.web.login_link(base)[len(base):])
        said = h["Set-Cookie"]
        self.assertEqual(code, 303)
        self.assertIn(f"Max-Age={24 * 3600}", said)
        self.assertNotIn("Secure", said)  # plain HTTP: it'd break
        # what is heard on the network ends on its day, whoever holds it
        self.assertNotIn(self.key, said)
        cookie = said.split(";")[0]
        name, value = cookie.split("=", 1)
        self.assertEqual(ask("/api/lanes", cookie)[0], 200)
        with mock.patch.object(web.time, "time", return_value=time.time() + 25 * 3600):
            self.assertEqual(ask("/api/lanes", cookie)[0], 403)
        with mock.patch.object(web.time, "time", return_value=time.time() - 60):
            self.assertEqual(ask("/api/lanes", cookie)[0], 200)  # the clock set back
        end, rnd, sign = value.split(".")
        for bad in (f"{int(end) + 9}.{rnd}.{sign}", f"{end}.{rnd}.", "", "..", self.key,
                    web.make_pass(self.key, 400), web.make_pass("another key", 1)):
            self.assertEqual(ask("/api/lanes", f"{name}={bad}")[0], 403, bad)
        self.assertEqual(ask(f"/?k={self.key}")[0], 403)  # the key itself: only at home

    def _run_start(self, host, env=None):
        import io
        from contextlib import redirect_stdout

        from fedtail.frontends import web as web_ui
        core, _w = self.make()  # run() ends by shutting its core down
        core.cfg["web"].update(host=host, port=0, open_browser=False)
        threading_ = mock.Mock()
        threading_.Event.return_value.wait.side_effect = lambda _t: time.sleep(0.3) or True
        threading_.Thread, threading_.Timer = threading.Thread, threading.Timer
        out = io.StringIO()
        with mock.patch.dict(os.environ, env or {}), redirect_stdout(out), \
                mock.patch.object(web_ui, "threading", threading_), \
                mock.patch.object(web_ui.signal, "signal"), \
                mock.patch.object(core, "start_polling"), \
                self.assertLogs("fedtail.frontends.web", "INFO") as lg:
            web_ui.run(core, None, [])
        return out.getvalue(), lg.output

    def test_start_warns_about_a_network_bind(self):
        out, logs = self._run_start("0.0.0.0")
        self.assertIn("WARNING", out)
        self.assertIn("15 minutes", out)
        self.assertTrue(any(line.startswith("WARNING") and "controls your account" in line
                            for line in logs), logs)

    def test_start_loopback_and_container_do_not_warn(self):
        out, _logs = self._run_start("127.0.0.1")
        self.assertNotIn("WARNING", out)
        out, logs = self._run_start("0.0.0.0", {"FEDTAIL_BEHIND_PORT_MAP": "1"})
        self.assertNotIn("WARNING", out)
        self.assertIn("127.0.0.1:8765:8765", out)
        self.assertFalse(any(line.startswith("WARNING") for line in logs), logs)

    def test_key_file_and_login_link(self):
        path = self.core.paths.data_dir / "web.key"
        self.assertEqual(web.load_key(self.core.paths.data_dir), self.key)  # kept
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        opener = urllib.request.build_opener(NoRedirect)
        try:
            opener.open(self.base + "/?k=" + self.key, timeout=10)
            self.fail("expected a redirect")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 303)
            cookie = e.headers["Set-Cookie"]
            # named by the port: two profiles' pages on 127.0.0.1 keep a cookie each
            port = self.srv.server_address[1]
            self.assertIn(f"{web.COOKIE}_{port}=", cookie)
            self.assertNotIn(self.key, cookie)
            self.assertTrue(web.pass_ok(self.key, cookie.split(";")[0].split("=", 1)[1], 400))
            self.assertIn("HttpOnly", cookie)
            self.assertIn(f"Max-Age={400 * 24 * 3600}", cookie)  # web.login_days' default
        self.core.cfg["web"]["login_days"] = 7  # …and the reader's own
        try:
            opener.open(self.base + "/?k=" + self.key, timeout=10)
            self.fail("expected a redirect")
        except urllib.error.HTTPError as e:
            self.assertIn(f"Max-Age={7 * 24 * 3600}", e.headers["Set-Cookie"])
            cookie = e.headers["Set-Cookie"]
            self.assertIn("SameSite=Strict", cookie)
        code, _h, _b = self.req("/?k=wrong", cookie=False)
        self.assertEqual(code, 403)

    def test_one_time_link(self):
        # what fedtail prints: a link that logs in once, with no key in it
        link = self.srv.web.login_link(self.base)
        self.assertNotIn(self.key, link)
        opener = urllib.request.build_opener(NoRedirect)
        path = link[len(self.base):]
        with self.assertRaises(urllib.error.HTTPError) as e:
            opener.open(self.base + path, timeout=10)
        self.assertEqual(e.exception.code, 303)
        said = e.exception.headers["Set-Cookie"]
        self.assertIn(f"{web.COOKIE}_{self.srv.server_address[1]}=", said)
        self.assertNotIn(self.key, said)
        self.assertEqual(self.req(path, cookie=False)[0], 403)  # used: dead
        old = self.srv.web.login_link(self.base)
        token = old.split("t=")[1]
        self.srv.web.links[token] = time.monotonic() - 1  # a quarter of an hour later
        self.assertEqual(self.req(old[len(self.base):], cookie=False)[0], 403)

    def test_reading_changes_nothing_and_ids_are_ids(self):
        self.core.set_state("lane", "replies")
        self.assertEqual(self.req("/api/lane?name=home")[0], 200)
        self.assertEqual(self.core.get_state("lane"), "replies")  # a GET only reads
        self.assertEqual(self.req("/api/active", {"name": "home"})[0], 200)
        self.assertEqual(self.core.get_state("lane"), "home")
        self.assertEqual(self.req("/api/resolve?url=https%3A%2F%2Fx.example%2F1")[0], 404)
        for bad in ("1/../../statuses/2/reblog", "..", "a?b", ""):
            self.assertEqual(self.req("/api/follow", {"id": bad, "on": True})[0], 400, bad)
            self.assertEqual(self.req("/api/account?id=" + urllib.parse.quote(bad))[0], 400)

    def test_connections_are_capped(self):
        import socket
        import threading as th
        self.srv.slots = th.BoundedSemaphore(1)
        held = socket.create_connection(self.srv.server_address[:2], timeout=5)
        self.addCleanup(held.close)
        time.sleep(0.2)  # the server has taken it (and waits for its request)
        extra = socket.create_connection(self.srv.server_address[:2], timeout=5)
        extra.sendall(b"GET / HTTP/1.0\r\n\r\n")
        try:
            got = extra.recv(100)
        except (ConnectionResetError, ConnectionAbortedError):  # Windows: closed with a reset
            got = b""
        self.assertEqual(got, b"")  # closed at the door
        extra.close()

    def test_no_key_no_entry(self):
        for path in ("/", "/app.js", "/api/lanes", "/api/lane?name=people"):
            self.assertEqual(self.req(path, cookie=False)[0], 403, path)
        # a POST without the header: refused even with the cookie (a form elsewhere)
        self.assertEqual(self.req("/api/read", {"ids": ["001"]}, header=False)[0], 403)

    def test_negative_length_is_refused_not_read_to_the_end(self):
        # read(-1) reads until the client closes: the 1 MB limit would be gone
        import http.client
        port = self.srv.server_address[1]
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.putrequest("POST", "/api/read")
        c.putheader("Cookie", f"{web.COOKIE}={self.key}")
        c.putheader("X-Fedtail", "1")
        c.putheader("Content-Length", "-1")
        c.endheaders()
        c.send(b'{"ids": ["001"]}')  # and the connection stays open
        r = c.getresponse()
        self.assertEqual(r.status, 400)
        c.close()

    def test_page_and_headers(self):
        code, headers, body = self.req("/")
        self.assertEqual(code, 200)
        self.assertIn("/app.js", body)
        self.assertIn("script-src 'self'", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.req("/app.js")[0], 200)
        self.assertEqual(self.req("/app.css")[0], 200)

    def test_themes(self):
        """≡ → Try a theme: the windows' themes as the page's colours, for this run."""
        self.assertIn("/theme.css", self.req("/")[2])
        code, headers, css = self.req("/theme.css")
        self.assertEqual((code, css), (200, ""))  # system: the browser's light or dark
        self.assertTrue(headers["Content-Type"].startswith("text/css"))
        t = json.loads(self.req("/api/themes")[2])
        names = [x["name"] for x in t["themes"]]
        self.assertIn("night", names)
        self.assertEqual((t["current"], t["configured"]), ("system", "system"))
        self.assertIn(i18n._("theme_in_config"),
                      next(x["label"] for x in t["themes"] if x["name"] == "system"))
        r = json.loads(self.req("/api/theme", {"name": "night"})[2])
        self.assertIn("night", r["message"])
        css = self.req("/theme.css")[2]
        self.assertIn("--bg: #", css)
        self.assertIn("color-scheme: only dark", css)
        self.assertIn("font-family:", css)
        self.assertTrue(json.loads(self.req("/api/themes")[2])["themes"][names.index("night")]
                        ["on"])
        self.req("/api/theme", {"name": "juick"})
        self.assertIn("only light", self.req("/theme.css")[2])
        self.assertEqual(self.req("/api/theme", {"name": "../etc"})[0], 400)
        self.assertEqual(self.core.cfg["ui"]["theme"], "system")  # the config stays
        webs = self.srv.web
        self.assertNotIn("--tile:", css)  # night: plain buttons, the tiles a card
        self.req("/api/theme", {"name": "qip-retro"})  # glossy buttons: the tiles so too
        self.assertIn("--tile: linear-gradient(to bottom, #", self.req("/theme.css")[2])
        webs.theme = "no-such-theme"
        self.assertEqual(webs.theme_css(), "")  # won't load: the page's own colours

    def test_square_corners_and_relief(self):
        """ui.corners = "square" and ui.relief (a tester's wish, 01.12): no rounded
        corner on the page, buttons raised and fields sunk; neither by default."""
        ui = self.core.cfg["ui"]
        css = self.req("/theme.css")[2]
        self.assertNotIn("outset", css)
        self.assertNotIn("border-radius: 0 !important", css)
        ui["corners"], ui["relief"] = "square", True
        self.addCleanup(ui.update, {"corners": "theme", "relief": False})
        css = self.req("/theme.css")[2]
        self.assertIn("*, *::before, *::after { border-radius: 0 !important; }", css)
        self.assertIn("button { border: 2px outset", css)
        self.assertIn("input, textarea, select { border: 2px inset", css)

    def test_fields_framed_plainly_in_every_theme(self):
        """29.11: a field framed as pale as a card (--line, 1.2:1) read as switched off.
        Every theme gives the page a field's frame 3:1 apart from the field and the
        cards, as the windows' (palette.field_frame); the page's own colours (system)
        too; and every field rule of the page leaves the frame to the one for all."""
        from fedtail.frontends import palette, themefile
        webs = self.srv.web
        for name in sorted(themefile.available()):
            colors, _light, _f = webs.theme_colors(name)
            if not colors:
                continue
            line = palette.Color.parse(colors["field-line"])
            for ground in ("field", "card"):
                if ground in colors:
                    self.assertGreaterEqual(
                        palette.contrast(line, palette.Color.parse(colors[ground])),
                        palette.FIELD_FRAME, f"{name}: on {ground}")
            self.assertIn("field-focus", colors, name)
            self.assertNotEqual(colors["field-off"], colors["field"], name)
        import re
        from pathlib import Path
        css = (Path(__file__).resolve().parent.parent / "fedtail/data/web/app.css").read_text(
            "utf-8")
        # the page's own light and dark (system): their frames on their grounds
        for frame, ground in (("#888886", "#f3f3f0"), ("#888886", "#ffffff"),
                              ("#737473", "#151618"), ("#737473", "#1f2023")):
            self.assertGreaterEqual(palette.contrast(palette.Color.parse(frame),
                                                     palette.Color.parse(ground)), 3)
            self.assertIn(frame, css)
        for rule in re.findall(r"([^{}]*(?:input|textarea|select)[^{}]*)\{([^}]*)\}", css):
            self.assertNotIn("var(--line)", rule[1], rule[0].strip())

    def test_merge_switch(self):
        me = json.loads(self.req("/api/me")[2])
        self.assertFalse(me["merged"])
        self.assertIn("accounts_merge_tip", me["words"])
        r = json.loads(self.req("/api/merge", {})[2])
        self.assertTrue(r["merged"])
        self.assertTrue(r["message"].startswith("☑ "))
        self.assertEqual(self.core.get_state("merge"), ["all"])
        self.assertFalse(json.loads(self.req("/api/merge", {})[2])["merged"])

    def test_web_push(self):
        """The page subscribes the browser at the user's server; fedtail hands it over."""
        code, headers, js = self.req("/sw.js")
        self.assertEqual(code, 200)
        self.assertIn("javascript", headers["Content-Type"])
        self.assertIn("showNotification", js)
        st = json.loads(self.req("/api/push")[2])
        self.assertEqual((st["key"], st["endpoint"]), ("", ""))  # no Web Push there
        self.assertIn("web_push_insecure", st["words"])
        self.w.vapid = "BKEY"
        self.assertEqual(json.loads(self.req("/api/push")[2])["key"], "BKEY")
        bad = {"endpoint": "http://push.example/x", "keys": {"p256dh": "P", "auth": "A"}}
        self.assertEqual(self.req("/api/push_on", bad)[0], 400)
        self.assertEqual(self.req("/api/push_on", {"endpoint": "https://p.example/x"})[0], 400)
        good = {"endpoint": "https://push.example/x", "keys": {"p256dh": "P", "auth": "A"}}
        r = json.loads(self.req("/api/push_on", good)[2])
        self.assertEqual(r["message"], i18n._("web_push_on"))
        self.assertEqual(self.w.push["endpoint"], "https://push.example/x")
        self.assertTrue(self.w.push["alerts"]["mention"])
        self.assertEqual(json.loads(self.req("/api/push")[2])["endpoint"],
                         "https://push.example/x")
        self.req("/api/push_off", {})
        self.assertIsNone(self.w.push)

    def test_lanes_and_posts_cleaned(self):
        _c, _h, body = self.req("/api/lanes")
        lanes = {x["name"]: x for x in json.loads(body)}
        self.assertEqual(lanes["replies"]["unread"], 1)
        _c, _h, body = self.req("/api/lane?name=comments")
        data = json.loads(body)
        post = data["posts"][0]
        self.assertEqual(post["account"]["handle"], "bob@social.example")
        self.assertNotIn("<script", post["html"])
        self.assertNotIn("javascript:", post["html"])
        self.assertTrue(post["unread"])
        self.assertEqual(post["context"]["handle"], "mira")  # what it answers
        self.assertIn(data["posts"][0]["visibility"], ("public", "unlisted", "followers",
                                                       "direct"))  # our words, not the API's
        self.assertEqual(self.req("/api/lane?name=nosuch")[0], 400)

    def test_private_thread_marks_none(self):
        """A thread of private messages only: every post says lane_private (the page and
        the phone draw no frame then); a public one among them — none says it."""
        self.w.add(status("060", BOB, minute=60, text="psst", vis="direct"), mention=True)
        self.w.add(status("061", ME, "060", "B", minute=61, text="ok", vis="direct"))
        self.core.poll_once()
        posts = json.loads(self.req("/api/thread?id=061")[2])["posts"]
        self.assertEqual(len(posts), 2)
        self.assertTrue(all(p.get("lane_private") for p in posts))
        self.w.add(status("062", ME, "002", "B", minute=62, text="dm", vis="direct"))
        posts = json.loads(self.req("/api/thread?id=062")[2])["posts"]
        self.assertFalse(any(p.get("lane_private") for p in posts))

    def test_the_debug_menus_report_and_sound(self):
        """≡ → Debug on the page: the full snapshot as a download and the theme's sound
        test, the windows' two items — "a guest in a browser" was no reason (23.11)."""
        import io
        import tarfile
        r = urllib.request.Request(self.base + "/api/bug_report",
                                   headers={"Cookie": f"{web.COOKIE}={self.key}"})
        with urllib.request.urlopen(r, timeout=60) as resp:
            self.assertIn("fedtail-report-", resp.headers["Content-Disposition"])
            data = resp.read()
        names = tarfile.open(fileobj=io.BytesIO(data)).getnames()
        self.assertTrue(names)
        self.assertFalse([n for n in names if "auth.json" in n or "state.db" in n])
        got = json.loads(self.req("/api/sound_test", {})[2])
        self.assertTrue(got["message"])
        if "sound" in got:  # the theme has a sound for it: the page is told which
            self.assertEqual(got["sound"]["event"], "reply")
            if got["sound"]["kind"] == "file":  # …and its bytes are there to play
                snd = urllib.request.Request(self.base + "/sound/reply", headers={
                    "Cookie": f"{web.COOKIE}={self.key}"})
                with urllib.request.urlopen(snd, timeout=30) as resp:
                    self.assertTrue(resp.read())
        js = web.static_text("app.js")
        self.assertIn('"/api/bug_report"', js)
        self.assertIn('"/api/sound_test"', js)

    def test_back_up_my_lists_runs_and_is_asked_again_until_done(self):
        """≡ → Back up my lists… on the page: started in the background, the page asks
        again with poll until the folder is made (core/backup.py)."""
        import time
        self.core.cfg["backup"]["dir"] = str(self.tmp / "lists")
        self.core.cfg["backup"]["pause_ms"] = 0
        first = json.loads(self.req("/api/backup", {})[2])
        self.assertFalse(first["done"])
        self.assertTrue(first["message"])
        for _ in range(100):
            got = json.loads(self.req("/api/backup", {"poll": True})[2])
            if got["done"]:
                break
            time.sleep(0.1)
        self.assertTrue(got["done"])
        self.assertIn(str(self.tmp / "lists"), got["message"])
        self.assertEqual(len(list((self.tmp / "lists").iterdir())), 1)
        self.assertIn('"/api/backup"', web.static_text("app.js"))

    def test_a_theme_as_a_file_down_and_up(self):
        """The windows' "Save the theme to a file" / "Add a theme from a file" on the
        page: a download and an upload through the one rule (themepack) — it was "not
        the page's to do" (23.11)."""
        import io
        import os
        import zipfile
        from unittest import mock
        env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.tmp / "xdg-themes")})
        env.start()  # the themes folder: this test's own, never the reader's
        self.addCleanup(env.stop)
        t = json.loads(self.req("/api/themes")[2])
        self.assertTrue(t["save"] and t["add"])
        r = urllib.request.Request(self.base + "/api/theme_file",
                                   headers={"Cookie": f"{web.COOKIE}={self.key}"})
        with urllib.request.urlopen(r, timeout=30) as resp:
            self.assertIn("attachment", resp.headers["Content-Disposition"])
            body = resp.read()
        names = zipfile.ZipFile(io.BytesIO(body)).namelist()
        self.assertTrue(any(n.endswith(".toml") for n in names))
        made = io.BytesIO()
        with zipfile.ZipFile(made, "w") as z:
            z.writestr("pagetheme.toml", '[meta]\nname = "pagetheme"\n')

        def up(replace):
            r = urllib.request.Request(self.base + "/api/theme_add", data=made.getvalue(),
                                       headers={"Cookie": f"{web.COOKIE}={self.key}",
                                                "X-Fedtail": "1",
                                                "X-Replace": "1" if replace else "0"})
            with urllib.request.urlopen(r, timeout=30) as resp:
                return json.loads(resp.read())
        from fedtail.frontends import themefile
        got = up(False)
        self.assertEqual(got["themes"], ["pagetheme"])
        self.assertTrue((themefile.user_dir() / "pagetheme.toml").exists())
        self.assertIn("ask", up(False))  # there now: asked before replacing
        self.assertEqual(up(True)["themes"], ["pagetheme"])
        js = web.static_text("app.js")
        self.assertIn('"/api/theme_add"', js)
        self.assertIn('a.href = "/api/theme_file"', js)

    def test_a_threads_branch_folds_on_the_page(self):
        """The windows' and the terminal's "-": a top comment's branch folded away. The
        page had no such thing (no cursor of keys in its thread, 24.11) — the server
        names each top comment's branch by the one rule, the page folds it on a click."""
        self.w.add(status("300", BOB, minute=20, vis="public", text="root"), home=True)
        for sid, parent in (("301", "300"), ("302", "301"), ("303", "302"), ("304", "300")):
            self.w.add(status(sid, BOB, parent, "B", minute=21 + int(sid[-1]), vis="public"))
        self.core.poll_once()
        posts = json.loads(self.req("/api/thread?id=300")[2])["posts"]
        by = {p["id"]: p for p in posts}
        self.assertEqual(by["301"]["branch"], ["302", "303"])  # what is under it
        # a card's number inside a thread is its own answers, not the thread's size
        for p in posts:
            self.assertEqual(p["counts"]["thread"], p["counts"]["replies"])
        self.assertNotIn("branch", by["304"])  # a top comment alone: nothing to fold
        self.assertNotIn("branch", by["300"])
        self.assertNotIn("branch", by["302"])  # (its top comment's is the one folded)
        js = web.static_text("app.js")
        self.assertIn("card.append(foldButton(card, p.branch))", js)
        # threads.remember_folded: off — nothing kept, the page told not to say; on — what
        # the page says it folded comes back with the thread the next time
        self.req("/api/thread_fold", {"root": "300", "folded": ["301"]})
        got = json.loads(self.req("/api/thread?id=300")[2])
        self.assertEqual((got["folded"], got["remember_folded"]), ([], False))
        self.core.cfg["feed"]["remember_folded"] = True
        self.req("/api/thread_fold", {"root": "300", "folded": ["301"]})
        got = json.loads(self.req("/api/thread?id=302")[2])  # (opened from any post of it)
        self.assertEqual((got["folded"], got["remember_folded"]), (["301"], True))
        self.assertEqual(self.req("/api/thread_fold", {"root": "../x", "folded": []})[0], 400)
        self.assertIn('api("/api/thread_fold"', js)

    def test_the_page_asks_for_a_round_only_by_hand(self):
        """The long poll reads the lanes anew when the core has news; it called the ⟳'s
        own function for that — a round of the server after every round, the held posts
        let in unasked (30.10 … 24.11). One place asks for a round: refresh()."""
        js = web.static_text("app.js")
        self.assertEqual(js.count('"/api/refresh"'), 1)
        loop = js[js.index("if (r.v !== state.version) {"):]
        loop = loop[:loop.index("} catch")]
        self.assertIn("await reload();", loop)
        self.assertNotIn("refresh()", loop)

    def test_a_push_pressed_goes_to_its_lane(self):
        """A press on a window's note goes to its lane; the page's push opened "/"
        (23.11). The core says which lane a kind of event is read in — by the lanes'
        rules — and the service worker asks it."""
        core = self.core
        got = json.loads(self.req("/api/push_lane?type=mention")[2])["lane"]
        self.assertIn(core.lane_rank(got), (0, 1, 2))
        self.assertEqual(got, core.lane_for_event("mention"))
        fav = json.loads(self.req("/api/push_lane?type=favourite")[2])["lane"]
        self.assertTrue(fav)
        self.assertTrue(any(c.name == fav and c.wants_event("favourite")
                            for c in core._event_lanes()))
        self.assertEqual(json.loads(self.req("/api/push_lane?type=nonsense")[2]), {"lane": ""})
        sw = web.static_text("sw.js")
        self.assertIn("/api/push_lane?type=", sw)
        self.assertIn("page.postMessage({ lane: name })", sw)
        self.assertIn('navigator.serviceWorker.addEventListener("message"',
                      web.static_text("app.js"))

    def test_a_threads_new_comments_are_to_stay_lit(self):
        """threads.highlight_new: the page is told, and keeps the new comments' ids for
        the visit itself (a class "fresh", lit while this thread is the one open)."""
        got = json.loads(self.req("/api/thread?id=001")[2])
        self.assertTrue(got["highlight_new"])
        self.core.cfg["feed"]["highlight_new"] = False
        self.addCleanup(self.core.cfg["feed"].__setitem__, "highlight_new", True)
        self.assertFalse(json.loads(self.req("/api/thread?id=001")[2])["highlight_new"])
        js = web.static_text("app.js")
        self.assertIn('card.classList.add("fresh")', js)
        self.assertIn("state.thread.fresh", js)
        self.assertIn(".post.fresh", web.static_text("app.css"))
        # kept through a redraw only: opened again, it is opened anew (04.12)
        self.assertIn("const redrawn = (again || grown) && state.thread", js)
        self.assertIn("const fresh = redrawn && state.thread.fresh || new Set()", js)

    def test_the_tab_says_the_unread_number(self):
        """The windows put the unread number on the tray and the taskbar icon; the page
        had none (23.11): each lane says whether window.icon_count counts it, the page
        sums them into its title and the installed page's badge."""
        lanes = json.loads(self.req("/api/lanes")[2])
        self.assertTrue(all("counted" in x for x in lanes))
        chosen = self.core.cfg["ui"]["icon_count"]
        self.assertEqual({x["name"] for x in lanes if x["counted"]},
                         {x["name"] for x in lanes
                          if self.core.lane_chosen(x["name"], chosen, [], "icon_count")})
        # "marked" (the default): the lanes whose rules mark themselves for the count
        self.assertEqual(chosen, ["marked"])
        counted = {x["name"] for x in lanes if x["counted"]}
        self.assertTrue(counted)
        self.assertEqual(counted, {n for n, lane in self.core.lane_by_name.items()
                                   if "icon_count" in lane.marks})
        self.core.cfg["ui"]["icon_count"] = []
        self.assertFalse(any(x["counted"] for x in json.loads(self.req("/api/lanes")[2])))
        js = web.static_text("app.js")
        self.assertIn('document.title = (titled.n ? "(" + titled.n + ") " : "")', js)
        self.assertIn("navigator.setAppBadge", js)

    def test_the_posts_keys_are_the_configs(self):
        """[keys]: the page is told what a key means among posts, and has no letter of
        them written in it; window.post_keys off — no keys at all."""
        me = json.loads(self.req("/api/me")[2])
        by = {k["action"]: k["key"] for k in me["keys"]}
        self.assertEqual((by["next_post"], by["reply"], by["like"]), ("j", "r", "f"))
        self.core.cfg["keys"]["reply"] = "Ctrl+R"
        row = next(k for k in json.loads(self.req("/api/me")[2])["keys"]
                   if k["action"] == "reply")
        self.assertEqual((row["key"], row["ctrl"]), ("r", True))
        # the page's own keys by name (web.keys): n, p, x, Shift+R, q, /, : were written in
        self.assertEqual((by["new"], by["search"], by["command"]), ("n", "/", ":"))
        self.core.cfg["web"]["keys"] = ["new = c", "refresh = g"]
        rows = json.loads(self.req("/api/me")[2])["keys"]
        self.assertEqual({k["action"]: k["key"] for k in rows if k["action"] in
                          ("new", "refresh")}, {"new": "c", "refresh": "g"})
        self.core.cfg["ui"]["post_keys"] = False  # the posts' keys off: its own stay
        left = {k["action"] for k in json.loads(self.req("/api/me")[2])["keys"]}
        self.assertNotIn("next_post", left)
        self.assertIn("new", left)
        js = web.static_text("app.js")
        self.assertIn("const means = postKey(e);", js)
        self.assertNotRegex(js, r"\bj: \(\) => setCursor")
        self.assertNotRegex(js, r"\bn: \(\) => compose\(null\)")

    def test_the_command_line_remembers_its_lines(self):
        """↑ ↓ in the page's command line, the windows' (23.11: Qt and GTK alone had it):
        the server keeps the lines run, the page asks for them."""
        self.assertEqual(json.loads(self.req("/api/cmd_history")[2]), {"lines": []})
        self.req("/api/command", {"line": "#zzz9 hi"})  # no such post: run all the same
        self.req("/api/command", {"line": "#zzz9 hi"})  # the same twice: kept once
        self.req("/api/command", {"line": "? "})
        lines = json.loads(self.req("/api/cmd_history")[2])["lines"]
        self.assertEqual(lines[0], "#zzz9 hi")
        self.assertEqual(len(lines), len(set(lines)))
        js = web.static_text("app.js")
        self.assertIn("/api/cmd_history", js)
        self.assertIn('cmdHistory(e.key === "ArrowUp" ? -1 : 1)', js)

    def test_read_act_post_command(self):
        code, _h, _b = self.req("/api/read", {"ids": ["002"]})
        self.assertEqual(code, 200)
        self.assertEqual(self.core.unread_count("replies"), 0)
        _c, _h, body = self.req("/api/act", {"action": "like", "id": "002"})
        self.assertTrue(json.loads(body)["mine"]["liked"])
        self.assertEqual(self.req("/api/act", {"action": "fav", "id": "002"})[0], 400)
        before = len(self.w.posted)
        self.req("/api/thread?id=002")  # the thread open beside, as the page has it
        _c, _h, body = self.req("/api/post", {"text": "an answer", "reply_to": "002"})
        self.assertEqual(len(self.w.posted), before + 1)
        self.assertEqual(self.w.posted[-1][2], "002")
        # drawn again after sending (the page does): my answer is in it at once
        mine_id = json.loads(body)["id"]
        _c, _h, th = self.req("/api/thread?id=002")
        self.assertIn(mine_id, [p["sid"] for p in json.loads(th)["posts"]])
        self.assertEqual(self.req("/api/post", {"text": "  "})[0], 400)
        self.assertEqual(self.req("/api/post", {"text": "x", "visibility": "everyone"})[0], 400)
        self.req("/api/post", {"text": "to friends", "visibility": "followers"})
        self.assertEqual(self.w.posted[-1][1], "private")  # the API's word goes out
        alias = self.core.short_ids([self.core.store.get_status("002")])["002"]
        _c, _h, body = self.req("/api/command", {"line": f"#{alias}"})
        self.assertEqual(json.loads(body)["open"], {"thread": "002"})
        _c, _h, body = self.req("/api/command", {"line": "#zzz9 hi"})
        self.assertFalse(json.loads(body)["ok"])
        # D #id: asked first ("sure?" on the page), deleted only on the second request
        mine = self.core.short_ids([self.core.store.get_status("001")])["001"]
        _c, _h, body = self.req("/api/command", {"line": f"D #{mine}"})
        got = json.loads(body)
        self.assertFalse(got["ok"])
        self.assertIn("my post", got["confirm"])
        self.assertIn("001", self.w.statuses)  # still there
        _c, _h, body = self.req("/api/command", {"line": f"D #{mine}", "confirm": "yes"})
        self.assertIn("001", self.w.statuses)  # only true is a yes
        _c, _h, body = self.req("/api/command", {"line": f"D #{mine}", "confirm": True})
        self.assertTrue(json.loads(body)["ok"])
        self.assertNotIn("001", self.w.statuses)

    def test_poll_vote_older_and_emojis(self):
        st = status("003", BOB, minute=3, vis="public", text="pick :blob: <b>one</b>")
        st["poll"] = {"id": "P1", "options": [{"title": "a", "votes_count": 1},
                                              {"title": "b", "votes_count": 3}],
                      "votes_count": 4, "multiple": False, "expired": False, "voted": False,
                      "own_votes": [], "expires_at": None, "emojis": []}
        st["emojis"] = [{"shortcode": "blob", "url": "https://x.example/b.png",
                         "static_url": "https://x.example/b.png"},
                        {"shortcode": "evil", "url": "javascript:alert(1)"}]
        self.w.add(st, home=True)
        self.core.poll_once()
        _c, _h, body = self.req("/api/lane?name=home")
        post = next(p for p in json.loads(body)["posts"] if p["sid"] == "003")
        self.assertIn('<img class="emoji" src="/pic?u=https%3A%2F%2Fx.example%2Fb.png" '
                      'alt=":blob:"', post["html"])
        self.assertEqual([o["share"] for o in post["poll"]["options"]], [25, 75])
        self.assertIn("4", post["poll"]["summary"])
        code, _h, body = self.req("/api/vote", {"id": "003", "choices": [1]})
        self.assertEqual(code, 200, body)
        self.assertEqual(self.req("/api/vote", {"id": "../x", "choices": [1]})[0], 400)
        code, _h, body = self.req("/api/older", {"name": "home"})
        self.assertEqual(code, 200, body)
        self.assertIn("n", json.loads(body))
        self.assertEqual(self.req("/api/older", {"name": "nosuch"})[0], 400)

    def test_emojis_stay_out_of_tags(self):
        from fedtail.model import Emoji
        html = '<a href="https://h.example/:blob:" title=":blob:">:blob:</a>'
        got = web.with_emojis(html, (Emoji("blob", "https://x.example/b.png"),))
        self.assertTrue(got.startswith('<a href="https://h.example/:blob:" title=":blob:">'))
        self.assertIn('<img class="emoji"', got)
        self.assertEqual(web.with_emojis(":x:", (Emoji("x", "http://plain.example"),)), ":x:")

    def test_page_words_exist_in_both_languages(self):
        for lang in ("ru", "en"):
            missing = [k for k in web.WORDS if k not in i18n._STRINGS[lang]]
            self.assertEqual(missing, [], lang)

    def test_menus_threads_delete(self):
        """What the page's ≡ and ⋯ menus need: the help, a post's thread state; follow,
        leave and mute a thread (muting works where the server can't); delete only my
        own post."""
        _c, _h, body = self.req("/api/me")
        me = json.loads(body)
        self.assertTrue(me["help_url"].endswith("/fedtail/data/help/en/index.md"))
        self.assertEqual(me["quote_prefix"], "> ")
        self.assertEqual(me["words"]["reply_quote"], "Reply with quote")
        _c, _h, body = self.req("/api/post_menu?id=002")
        got = json.loads(body)
        self.assertEqual({k: got[k] for k in ("subscribed", "muted", "own")},
                         {"subscribed": False, "muted": False, "own": False})
        self.assertEqual(self.req("/api/post_menu?id=../x")[0], 400)
        # the tools over a post (ui.hover_tools, 08.11): the page shows them under the
        # mouse and asks for its menu without them; the phone (no hover) keeps it whole
        self.assertTrue(me["hover_tools"])
        self.assertTrue(me["post_more"] and me["post_counts"])  # ui.post_buttons/_counts
        from fedtail.core import config
        self.assertEqual(me["post_parts"], list(config.POST_PARTS))  # ui.post_parts
        # the tools over a lane and beside the lanes (ui.lane_tools, ui.sidebar_parts)
        self.assertEqual(me["lane_tools"], list(config.LANE_TOOLS))
        self.assertEqual(me["sidebar_parts"], list(config.SIDEBAR_PARTS))
        tools = [t["tool"] for t in got["tools"]]
        self.assertEqual(tools[:2], ["open", "copy_link"])
        self.assertTrue(all(t["glyph"] for t in got["tools"]))
        whole = [i["label"] for i in got["items"]]
        short = [i["label"] for i in json.loads(
            self.req("/api/post_menu?id=002&hover=1")[2])["items"]]
        self.assertIn(i18n._("open_browser"), whole)
        self.assertNotIn(i18n._("open_browser"), short)
        # Author ▸, Thread ▸, More ▸: the page asks for them (nested); the phone doesn't
        subs = [i for i in json.loads(self.req("/api/post_menu?id=002&hover=1&nested=1")[2])
                ["items"] if i["kind"] == "submenu"]
        self.assertTrue(subs and all(s["items"] for s in subs))
        self.assertFalse([i for i in got["items"] if i["kind"] == "submenu"])
        self.assertLess(len(short), len(whole))
        # a right click on a #tag: the windows' menu of it (common/links.tag_menu, 02.11)
        url = urllib.parse.quote("fedtail:tag/cats%20by%3A7", safe="")
        tag = json.loads(self.req("/api/tag_menu?url=" + url)[2])["items"]
        self.assertEqual([x["url"].split("/")[0] for x in tag],
                         ["fedtail:tagby", "fedtail:tagall", "fedtail:followtag",
                          "fedtail:place", "fedtail:mutetag"])
        self.assertIn("cats", tag[1]["label"])
        self.assertEqual(json.loads(self.req("/api/tag_menu?url=https%3A%2F%2Fx")[2]),
                         {"items": []})
        self.assertEqual(self.req("/api/thread_act", {"action": "sub", "id": "002"})[0], 200)
        self.assertTrue(json.loads(self.req("/api/post_menu?id=002")[2])["subscribed"])
        self.w.missing = {"mute_thread"}  # GoToSocial
        self.assertEqual(self.req("/api/thread_act", {"action": "mute", "id": "002"})[0], 200)
        got = json.loads(self.req("/api/post_menu?id=002")[2])
        self.assertTrue(got["muted"])
        self.assertFalse(got["subscribed"])  # muting leaves the thread
        self.assertEqual(self.req("/api/thread_act", {"action": "boom", "id": "002"})[0], 400)
        self.assertTrue(json.loads(self.req("/api/post_menu?id=001")[2])["own"])
        # (deleting goes by the menu's link, /api/link — the route of its own nobody
        # called is gone, 23.11)
        self.assertEqual(self.req("/api/delete", {"id": "001"})[0], 404)
        self.assertIn("001", self.w.statuses)

    def test_the_lane_says_where_reading_starts(self):
        """The lane's own start (LaneModel.start: feed.start_at, "new below"): the page
        and the phone stand there instead of counting it again."""
        web = self.srv.web
        self.core.cfg["feed"]["start_at"] = "first_unread"
        got = web.lane("home")
        unread = [p["id"] for p in got["posts"] if p["unread"]]
        self.assertTrue(unread)
        self.assertEqual(got["start"], unread[0])
        self.core.cfg["feed"]["start_at"] = "newest"
        self.assertIsNone(web.lane("home")["start"])  # the newest end

    def test_a_lane_of_events_starts_on_its_first_unread_event(self):
        """Activity (likes, follows, boosts: no posts) opens on its first unread event —
        the lane's start names the event row ("event:<id>"), not the newest end."""
        web = self.srv.web
        self.core.cfg["feed"]["start_at"] = "first_unread"
        mine = self.w.statuses["001"]
        self.w.act("a1", "favourite", BOB, mine, minute=1)  # history: seen already
        self.core.poll_once()
        self.w.act("a2", "favourite", BOB, mine, minute=2)
        self.w.act("a3", "reblog", BOB, mine, minute=3)
        self.core.poll_once()
        got = web.lane("activity")
        self.assertFalse(got["posts"])
        unread = [x["key"] for x in got["events"] if x["event"]["unread"]]
        self.assertEqual(len(unread), 2)
        self.assertIn(got["start"], unread)
        self.assertIn(got["start_where"], ("top", "bottom"))

    def test_the_lane_leaves_out_the_tools_left_out(self):
        """ui.lane_tools: the switches the lane's payload carries (filters, conversations,
        the funnel, "Clear") are not sent when their word is left out — the phone draws
        what it gets."""
        web = self.srv.web
        full = web.lane("home")
        self.assertTrue(full["filters"] and full["media"])
        self.core.cfg["ui"]["lane_tools"] = ["info"]
        got = web.lane("home")
        self.assertEqual(got["filters"], [])
        self.assertFalse(got["conversations"]["offered"])
        self.assertIsNone(got["media"])
        self.assertIsNone(got["clear"])
        self.assertEqual(got["posts"], full["posts"])

    def test_quote_as_a_link_where_quoting_is_not(self):
        """A server without quotes (GoToSocial, 23.11): the post's menu (the phone's
        too) has "Quote as a link"; it opens the editor with the post's address."""
        self.w.add(status("003", BOB, minute=3, text="news", vis="public"), home=True)
        self.core.poll_once()
        menu = self.srv.web.post_menu("003")  # the phone's: no hover, the menu whole
        item = next(i for i in menu["items"] if i["url"] == "fedtail:quotelink/003")
        self.assertEqual(item["label"], i18n._("quote_link"))
        got = json.loads(self.req("/api/link", {"url": item["url"]})[2])
        self.assertEqual(got["compose"], {"text": "https://example.test/s/003\n\n"})

    def test_read_up_to_here_is_the_cores_count(self):
        """⋯ → "Read up to here": counted on the server over the cards the page shows,
        by time (common/lane.read_up_to) — the page had its own count by place; what was
        marked comes back for the page to paint."""
        self.w.add(status("003", BOB, minute=3, text="third", vis="public"), home=True)
        self.w.add(status("004", BOB, minute=4, text="fourth", vis="public"), home=True)
        self.core.poll_once()
        shown = ["004", "002", "003", "001"]  # in whatever order the page has them
        got = json.loads(self.req("/api/link", {"url": "fedtail:readupto/003",
                                                "shown": shown})[2])
        self.assertEqual(sorted(got["read"]), ["001", "002", "003"])
        self.assertEqual(self.core.store.read_set(["001", "002", "003", "004"]),
                         {"001", "002", "003"})
        got = json.loads(self.req("/api/link", {"url": "fedtail:readupto/004"})[2])
        self.assertEqual(got["read"], ["004"])  # nothing shown said: that post alone

    def test_the_page_s_picture_menu(self):
        """A right click on a picture: its menu, the windows' own (core/lookup.py) —
        save, open, copy, the image searches."""
        pic = status("070", BOB, minute=7, vis="public")
        pic["media_attachments"] = [{"id": "m1", "type": "image", "url": "https://x/p.png"}]
        self.w.add(pic, home=True)
        self.core.poll_once()
        items = json.loads(self.req("/api/media_menu?id=070&i=0")[2])["items"]
        self.assertEqual(items[0], {"kind": "save", "label": "Save picture",
                                    "url": "https://x/p.png", "text": ""})
        self.assertTrue(any(i["url"].startswith("https://yandex.ru/images/search")
                            for i in items))
        self.assertEqual(self.req("/api/media_menu?id=070&i=5")[0], 400)

    def test_post_menu_is_the_windows_menu(self):
        """The ⋯ menu: the very items of the Qt and GTK windows (common/actions), and
        its fedtail: links done the way they do them, the page told what's left."""
        from fedtail.frontends.common import actions
        from fedtail.frontends.web.server import _WebHost
        items = json.loads(self.req("/api/post_menu?id=002")[2])["items"]
        view = self.srv.web.core
        p = view.by_id("002")
        ctx = actions.Ctx(cfg=view.cfg, me_id=view.me.id, supports=view.supports,
                          subscribed=view.subscribed, thread_quiet=view.thread_quiet,
                          lists=True, long_form=True, quote_reply=True)
        want = [it.label for it in actions.menu(p, ctx, view.short_ids([p]).get(p.id),
                                                 p.id in view.unread([p]))
                if it.kind != "act_as"]  # all but "as another account": one a page
        while want and not want[0]:  # (a separator first is dropped)
            want.pop(0)
        self.assertEqual([i["label"] for i in items], want)
        self.assertTrue(any(i["url"].startswith("fedtail:") for i in items))
        mine = json.loads(self.req("/api/post_menu?id=001")[2])["items"]
        urls = [i["url"] for i in mine]
        self.assertIn("fedtail:edit/001", urls)
        self.assertIn("fedtail:redraft/001", urls)
        # a link: a question first, done when confirmed
        code, _h, body = self.req("/api/link", {"url": "fedtail:delete/001"})
        self.assertEqual(code, 200)
        self.assertIn("confirm", json.loads(body))
        self.assertIn("001", self.w.statuses)
        got = json.loads(self.req("/api/link", {"url": "fedtail:delete/001",
                                                "confirmed": True})[2])
        self.assertTrue(got.get("refresh"))
        self.assertNotIn("001", self.w.statuses)
        # the editor and the clipboard: for the page to do
        got = json.loads(self.req("/api/link", {"url": "fedtail:invite/002"})[2])
        self.assertEqual(got["compose"], {"reply_to": "002", "invite": True, "text": "@"})
        got = json.loads(self.req("/api/link", {"url": "fedtail:copyhandle/bob%40x.example"})[2])
        self.assertEqual(got["copy"], "@bob@x.example")
        got = json.loads(self.req("/api/link", {"url": "fedtail:thread/002"})[2])
        self.assertEqual(got["open"], {"thread": "002", "at": "post"})
        self.assertEqual(self.req("/api/link", {"url": "fedtail:boom/002"})[0], 200)
        # how long a mute lasts: asked, then done with the pick ("3600" as a string too)
        got = json.loads(self.req("/api/link", {"url": "fedtail:mute/002"})[2])
        self.assertIn("choose", got)
        got = json.loads(self.req("/api/link", {"url": "fedtail:mute/002",
                                                "chosen": {"key": "3600"}})[2])
        self.assertIn("message", got)
        self.assertEqual(self.w.mute_terms["B"], {"duration": 3600, "notifications": True})
        odd = json.loads(self.req("/api/link", {"url": "fedtail:mute/002",
                                                "chosen": {"key": "7"}})[2])
        self.assertIn("choose", odd)  # not one of the answers: asked again
        # hide this one post: in the menu, asked first, then a server filter has it
        self.assertIn("fedtail:hidepost/002",
                      [i["url"] for i in json.loads(self.req("/api/post_menu?id=002")[2])
                       ["items"]])
        got = json.loads(self.req("/api/link", {"url": "fedtail:hidepost/002"})[2])
        self.assertIn("confirm", got)
        got = json.loads(self.req("/api/link", {"url": "fedtail:hidepost/002",
                                                "confirmed": True})[2])
        self.assertEqual(got["message"], i18n._("post_hidden"))
        self.assertIn("002", self.core.hidden_posts)
        host = _WebHost(view, False)
        host.error("x")
        self.assertEqual(host.out, {"error": "x"})

    def test_profile_posts_say_who_sees_them(self):
        """26.11: a profile's posts came without the card's words — the phone, which
        reads "who sees it" from them, showed none there (nor edited, bot…)."""
        self.w.add(status("010", BOB, minute=10, text="own"))
        got = json.loads(self.req("/api/account?id=B")[2])
        self.assertTrue(got["posts"])
        for p in got["posts"]:
            kinds = [b.get("kind") for b in p["words"]["meta"]]
            self.assertIn("vis", kinds, p["id"])

    def test_profile_buttons_are_the_windows(self):
        """A profile's buttons (common/profile.py), done through the server: mute
        asks how long first, a note asked for first, Mention opens the editor."""
        got = json.loads(self.req("/api/account?id=B")[2])
        keys = [a["key"] for a in got["actions"]]
        for k in ("follow", "mention", "message", "mute", "block", "note", "copy_handle"):
            self.assertIn(k, keys)
        r = json.loads(self.req("/api/profile_act", {"id": "B", "key": "mute"})[2])
        self.assertEqual([o["key"] for o in r["choose"]["options"]],
                         [0, 3600, 86400, 604800, 2592000])
        self.assertEqual(r["choose"]["check"], i18n._("mute_posts_only"))
        self.assertNotIn("B", self.w.muted)  # nothing yet: the page asks
        r = json.loads(self.req("/api/profile_act", {"id": "B", "key": "mute",
                                                     "chosen": {"key": 86400,
                                                                "ticked": True}})[2])
        self.assertTrue(r.get("refresh"))
        self.assertEqual(self.w.mute_terms["B"], {"duration": 86400, "notifications": False})
        got = json.loads(self.req("/api/account?id=B")[2])
        self.assertIn(i18n._("unmute"), [a["label"] for a in got["actions"]])
        r = json.loads(self.req("/api/profile_act", {"id": "B", "key": "note"})[2])
        self.assertIn("ask", r)
        r = json.loads(self.req("/api/profile_act", {"id": "B", "key": "mention"})[2])
        self.assertEqual(r["compose"], {"text": "@bob@social.example "})
        # a private message: the page's editor (and the phone's), direct (29.11)
        r = json.loads(self.req("/api/profile_act", {"id": "B", "key": "message"})[2])
        self.assertEqual(r["compose"], {"text": "@bob@social.example ", "visibility": "direct"})
        r = json.loads(self.req("/api/profile_act", {"id": "B", "key": "block"})[2])
        self.assertIn("confirm", r)
        # the lists: a place the page opens (common/places.py)
        r = json.loads(self.req("/api/profile_act", {"id": "B", "key": "lists"})[2])
        self.assertEqual(r["open"], {"page": "list_of", "arg": "B", "tab": ""})
        self.assertEqual(self.req("/api/profile_act", {"id": "B", "key": "boom"})[0], 400)

    def test_profile_shows_posts_replies_media(self):
        self.w.add(status("010", BOB, minute=10, text="own"))
        pic = self.w.add(status("011", BOB, minute=11, text="pic"))
        pic["media_attachments"] = [{"id": "m1", "type": "image", "url": "https://x/p.png"}]
        got = json.loads(self.req("/api/account?id=B")[2])  # feed.profile_show: posts
        self.assertEqual([s["key"] for s in got["shows"] if s["on"]], ["posts"])
        self.assertEqual([s["label"] for s in got["shows"]],
                         [i18n._("profile_show_posts"), i18n._("profile_show_all"),
                          i18n._("profile_show_media")])
        self.assertEqual(got["show_tip"], i18n._("profile_show_tip"))
        ids = lambda g: sorted(p["id"] for p in g["posts"])  # noqa: E731
        self.assertNotIn("002", ids(got))  # a reply to someone else
        every = json.loads(self.req("/api/account?id=B&show=all")[2])
        self.assertIn("002", ids(every))
        media = json.loads(self.req("/api/account?id=B&show=media")[2])
        self.assertEqual(ids(media), ["011"])
        odd = json.loads(self.req("/api/account?id=B&show=boom")[2])
        self.assertEqual([s["key"] for s in odd["shows"] if s["on"]], ["posts"])
        js = self.req("/app.js")[2]
        for wanted in ("function profileShows", "function chooseDlg", "r.choose"):
            self.assertIn(wanted, js)

    def test_page_has_the_menus(self):
        body = self.req("/")[2]
        for wanted in ('id="more"', 'id="pop"', 'id="quote-sel"', 'id="viewer-next"'):
            self.assertIn(wanted, body)
        js = self.req("/app.js")[2]
        for wanted in ("function postMenu", "function mainMenu", "function insertQuote",
                       "function stepViewer"):
            self.assertIn(wanted, js)

    def test_thread_and_account(self):
        _c, _h, body = self.req("/api/thread?id=002")
        nodes = json.loads(body)["posts"]
        self.assertEqual([p["number"] for p in nodes], [0, 1])
        self.assertEqual(nodes[1]["depth"], 1)
        # "to the next new one" (NOTES/15): the core's next new after every post
        head = json.loads(body)["head"]
        new = [p["id"] for p in nodes[1:] if p.get("unread")]
        self.assertEqual(new, ["002"])  # Bob's answer, unread
        self.assertEqual(head["next_new"][nodes[0]["id"]], "002")
        self.assertIn("↓", head["next_new_label"])
        # the phone's floating button says only the number (and which way)
        self.assertEqual(head["next_new_n"], len(new))
        code, _h, body = self.req("/api/account?id=B")
        self.assertEqual(code, 200)
        got = json.loads(body)
        self.assertEqual(got["account"]["handle"], "bob@social.example")
        self.assertIn("following", got["relation"])

    def test_wait_answers_on_change(self):
        _c, _h, body = self.req("/api/wait?v=-1")
        v = json.loads(body)["v"]
        got = {}

        def waiter():
            got["v"] = json.loads(self.req(f"/api/wait?v={v}")[2])["v"]
        t = threading.Thread(target=waiter)
        t.start()
        time.sleep(0.3)
        self.core.mark_read(["001"])
        t.join(10)
        self.assertGreater(got["v"], v)

    def test_key_not_in_the_log(self):
        import logging
        seen = []

        class Catch(logging.Handler):
            def emit(self, record):
                seen.append(record.getMessage())
        h = Catch(level=logging.DEBUG)
        log = logging.getLogger("fedtail.frontends.web.server")
        log.addHandler(h)
        old = log.level
        log.setLevel(logging.DEBUG)
        try:
            self.req("/?k=" + self.key, cookie=False)
            self.req("/api/lanes")
        finally:
            log.removeHandler(h)
            log.setLevel(old)
        self.assertTrue(seen)
        self.assertFalse(any(self.key in m for m in seen))

    def test_lanes_in_sidebar_order_with_a_start(self):
        _c, _h, body = self.req("/api/lanes")
        lanes = json.loads(body)
        self.assertTrue(lanes[0]["group"])  # a section title over the first lane
        self.assertEqual([x["name"] for x in lanes if x["start"]], ["home"])
        badge = {x["name"]: x["badge"] for x in lanes}  # the colour, by the lane's rule
        self.assertEqual((badge["home"], badge["replies"]), ("normal", "hot"))
        self.req("/api/lane?name=comments")
        self.req("/api/active", {"name": "comments"})  # what the page does after it
        _c, _h, body = self.req("/api/lanes")
        self.assertEqual([x["name"] for x in json.loads(body) if x["start"]], ["replies"])

    def test_the_curtain_and_where_a_lane_opens(self):
        """ui.start_lane = "none": no lane to start with — the page shows the curtain
        (its words the windows' and the terminal's) and Enter opens the lane of last
        time; the last card seen whole goes to /api/stood, where the lane opens next
        time in every interface (LaneModel.stood), on top or at the bottom."""
        self.core.cfg["ui"]["start_lane"] = "none"
        _c, _h, body = self.req("/api/lanes")
        self.assertEqual([x["name"] for x in json.loads(body) if x["start"]], [])
        _c, _h, body = self.req("/api/curtain")
        got = json.loads(body)
        self.assertEqual(got["title"], i18n._("curtain_title"))
        self.assertEqual(got["last"], "home")
        self.assertEqual(got["tiles"], [])  # window.tiles = "none": the curtain as it was
        self.core.cfg["ui"]["tiles"] = "lanes"  # the lanes as tiles, by the sidebar's sections
        got = json.loads(self.req("/api/curtain")[2])
        self.assertEqual(got["hint"], i18n._("curtain_hint_tiles"))
        tiled = [x for sec in got["tiles"] if sec["tiles"] for x in sec["lanes"]]
        self.assertIn("home", [x["name"] for x in tiled])
        self.assertTrue(all(x["title"] for x in tiled))
        self.core.cfg["ui"]["tiles"] = "none"
        posts = [s for s in self.w.statuses]
        self.assertTrue(posts)
        self.req("/api/stood", {"lane": "home", "key": posts[0]})
        self.assertEqual(self.core.get_state("stood.home"), posts[0])
        _c, _h, body = self.req("/api/lane?name=home")
        got = json.loads(body)
        if got["start_where"] == "bottom":  # nothing new under it: where it was read
            self.assertEqual(got["start"], posts[0])
        else:  # new ones under it: the first of them on top (13.11)
            self.assertEqual(got["start_where"], "top")
            self.assertIn(got["start"], [p["id"] for p in got["posts"] if p.get("unread")])

    def test_the_highlight_is_said_to_the_page(self):
        """ui.additional_highlight: the page lights the post under the mouse (body.lit)."""
        _c, _h, body = self.req("/api/me")
        self.assertIs(json.loads(body)["highlight"], True)
        self.core.cfg["ui"]["additional_highlight"] = False
        _c, _h, body = self.req("/api/me")
        self.assertIs(json.loads(body)["highlight"], False)

    def test_registered_as_a_frontend(self):
        from fedtail import frontends
        self.assertTrue(hasattr(frontends.load("web"), "run"))


class ActionsRowTest(unittest.TestCase):
    def test_no_open_link_of_the_pages_own(self):
        """The row under a post is common/actions.button_words alone, as the windows': a
        lane's `buttons` rule that leaves "open" out leaves the plain ↗ link out too."""
        js = web.static_text("app.js")
        row = js[js.index("function renderActions"):js.index("function redraw")]
        self.assertNotIn('link("↗"', row)
        self.assertIn("for (const word of p.buttons || [])", row)

    def test_the_lanes_and_the_windows_tools_are_the_cores_word(self):
        """ui.lane_tools / ui.sidebar_parts reach the page through me(); the lane bar, the
        top bar, Write, ↔, ❯, the account line, the numbers by the lanes and "Older"
        are drawn only when told; "Older" stays in the observer's reach for older_ahead."""
        js = web.static_text("app.js")
        self.assertIn("state.me.lane_tools", js[js.index("function toolOn"):])
        self.assertIn("state.me.sidebar_parts", js[js.index("function sideOn"):])
        bar = js[js.index("function laneBar"):js.index("async function laneClear")]
        for name in ("to_new", "info"):
            self.assertIn(f'toolOn("{name}")', bar)
        for name in ("filters", "conversations", "media", "clear"):  # lane() leaves them out
            self.assertNotIn(f'toolOn("{name}")', bar)
        older = js[js.index("function olderButton"):js.index("// ---- columns")]
        self.assertIn('toolOn("older")', older)
        self.assertIn("older_ahead", older)
        start = js[js.index('who.hidden = !sideOn("account")'):]
        for needle in ('$("#write").hidden = !sideOn("write")',
                       '$("#write2").hidden = !sideOn("write")',
                       '$("#allread").hidden = !toolOn("read_all")',
                       '$("#refresh").hidden = !toolOn("refresh")', "widthSetup(me)"):
            self.assertIn(needle, start)
        self.assertIn('btn.hidden = !sideOn("wide")', js)
        self.assertIn('btn.hidden = !sideOn("columns")', js)
        self.assertIn('sideOn("counts")', js[js.index("async function loadLanes"):])
        self.assertIn('toolOn("info")', js[js.index("function countUnread"):])

    def test_the_editors_parts_and_the_counter_are_the_cores_word(self):
        """post.editor_parts / post.char_counter reach the page with the editor's facts; the
        page hides what is left out (the selects stay, holding the value), draws the title
        and ⋯ only when told, keeps the tips apart from the warnings, and shows the count
        by the core's mode."""
        js = web.static_text("app.js")
        self.assertIn("const editorOn", js)
        parts = js[js.index("function editorParts"):js.index("// post.cw_field")]
        for needle in ('$(id).hidden = !editorOn(word)',
                       '$("#vis").hidden = !editorOn("visibility")',
                       '$("#lang").hidden = !editorOn("language")',
                       '$("#compose-form .dlg-head").hidden = !editorOn("title")',
                       '$("#compose-more").hidden = !editorOn("more")'):
            self.assertIn(needle, parts)
        for word in ("attach", "emoji", "poll", "cw"):
            self.assertIn(f'"{word}"', parts)
        self.assertIn("editorParts();", js[js.index("async function start"):])
        hint = js[js.index("function hint("):js.index("async function checkText")]
        self.assertIn('editorOn("hints")', hint)
        self.assertIn("state.hintMatters", hint)
        check = js[js.index("async function checkText"):js.index("function closeCompose")]
        self.assertIn("true);", check)  # a chain, a newcomer, #CamelCase: what matters
        count = js[js.index("function showCount"):js.index("function counter(")]
        for needle in ("ed.char_counter", "c.counter", "c.over_line"):
            self.assertIn(needle, count)
        for old in ("counter_near", "state.parts > 1", "over_limit", "0.8"):  # the core's rule
            self.assertNotIn(old, js[js.index("function showCount"):js.index("function counter(")])
        self.assertIn("state.check = r", check)
        self.assertIn("!parts || parts.includes(word)", js)
        self.assertIn("filter((b) => !b.dataset.out)", js)

    def test_the_more_button_and_the_numbers_are_the_cores_word(self):
        """ui.post_buttons / ui.post_counts reach the page through me(); the ⋯ is drawn
        only when told, an empty row isn't drawn at all, and a right click on a post card
        opens its menu as ⋯ does."""
        js = web.static_text("app.js")
        row = js[js.index("function renderActions"):js.index("function redraw")]
        self.assertIn("state.me.post_more", row)
        self.assertIn("state.me.post_counts", row)
        self.assertIn("row.childElementCount ? row : null", row)
        self.assertIn("if (acts) card.append(acts)", js)
        menu = js[js.index('document.addEventListener("contextmenu"'):]
        self.assertIn("postMenu(card._post, at)", menu[:900])

    def test_the_parts_of_a_card_are_the_cores_word(self):
        """ui.post_parts reaches the page through me() and the post's own "vis_mark"
        (ui.visibility_mark); renderPost draws each part only when told."""
        js = web.static_text("app.js")
        self.assertIn("state.me.post_parts", js[js.index("function partOn"):])
        post = js[js.index("function renderPost"):js.index("function renderMedia")]
        for name in ("avatar", "handle", "unread", "via", "alias", "time"):
            self.assertIn(f'partOn("{name}")', post)
        self.assertIn("p.vis_mark !== false", post)


class CssTest(unittest.TestCase):
    def test_card_lines_are_blocks(self):
        """The card's lines made of links (common/cardtext Bits: "in reply to…", the
        conversation, new in a thread) are blocks: a link stays inline, its nowrap
        then widened the lane past a phone's screen (27.10)."""
        import re
        from pathlib import Path
        css = (Path(web.__file__).parents[2] / "data" / "web" / "app.css").read_text("utf-8")
        rule = re.search(r"\.post \.ctx \{([^}]*)\}", css).group(1)
        self.assertIn("display: block", rule)



class FriendicaWebTest(TmpDir):
    """The page on a Friendica account: the 👎 beside the ★ (and not on a Mastodon one), the
    post's title and origin, the editor's title and circles, a post sent with both."""
    req = WebTest.req

    def start(self, api_class):
        from fedtail.core import auth, config, paths
        from fedtail.core.app import Core

        from . import fakes
        i18n.setup("en")  # the words below: a test before may have left Russian
        fakes.FakeApi.world = self.w = fakes.World()
        cfg, _ = config.validate({"feed": {"first_run_mark_read": False},
                                  "ui": {"language": "en"},
                                  "lanes": {"enabled": fakes.CLASSIC_LANES}})
        p = paths.resolve("t", config=str(self.tmp / "c.toml"), data=str(self.tmp / "d"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        self.core = Core(cfg, p, api_class=api_class)
        self.core._origin_json = lambda url: None
        self.addCleanup(self.core.shutdown)
        st = status("010", BOB, minute=2, text="hello")
        st["friendica"] = {"title": "A title", "dislikes_count": 2, "disliked": False,
                           "platform": "friendica", "network": "dfrn"}
        self.w.add(st, home=True)
        self.w.lists["1"] = {"title": "Friends", "exclusive": False, "members": set(),
                             "replies_policy": "list"}
        self.core.connect().result()
        self.core.poll_once()
        self.key = web.load_key(self.core.paths.data_dir)
        self.srv = web.make_server(self.core, "127.0.0.1", 0, self.key)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def card(self):
        from fedtail.core.view import View
        view = View(self.core)
        return web.post_json(view, view.entry(self.core.store.get_status("010")))

    def test_friendica_card_and_actions(self):
        from .fakes import FakeFriendicaApi
        self.start(FakeFriendicaApi)
        c = self.card()
        self.assertEqual(c["buttons"][:3], ["reply", "like", "dislike"])
        self.assertEqual((c["title"], c["dislikes"], c["origin"], c["can_dislike"]),
                         ("A title", 2, "friendica", True))
        code, _h, text = self.req("/api/act", {"action": "dislike", "id": "010"})
        self.assertEqual(code, 200, text)
        got = json.loads(text)
        self.assertEqual((got["disliked"], got["dislikes"]), (True, 3))
        got = json.loads(self.req("/api/act", {"action": "undislike", "id": "010"})[2])
        self.assertEqual((got["disliked"], got["dislikes"]), (False, 2))
        ed = json.loads(self.req("/api/me")[2])["editor"]
        self.assertIs(ed["title"], True)
        self.assertIn("circles", ed)

    def test_the_editor_sends_the_title_and_a_circle(self):
        from .fakes import FakeFriendicaApi
        self.start(FakeFriendicaApi)
        ed = json.loads(self.req("/api/me")[2])["editor"]
        self.assertEqual(ed["circles"], [["circle:1", "Circle: Friends"]])
        code, _h, text = self.req("/api/post", {"text": "hi there", "visibility": "public",
                                                "title": "Head"})
        self.assertEqual(code, 200, text)
        self.assertEqual(self.w.friendica_posts[-1], ("Head", "public"))
        code, _h, text = self.req("/api/post", {"text": "to friends", "visibility": "circle:1"})
        self.assertEqual(code, 200, text)
        self.assertEqual(self.w.friendica_posts[-1], ("", "1"))  # the circle's id

    def test_a_circle_s_draft_stays_with_the_circle(self):
        from .fakes import FakeFriendicaApi
        self.start(FakeFriendicaApi)
        self.core.cfg["post"]["send_in_background"] = True
        with mock.patch.object(self.core.api, "post_status",
                               side_effect=ConnectionError("down")):
            self.req("/api/post", {"text": "to friends", "visibility": "circle:1"})
            time.sleep(0.5)
        (key, d, _u), = self.core.drafts()  # it waits in Drafts, its circle with it
        self.assertEqual(d["visibility"], "circle:1")
        self.core.take_draft(key, "new")
        got = json.loads(self.req("/api/draft_start", {"reply_to": ""})[2])
        self.assertEqual(got["visibility"], "circle:1")

    def test_a_mastodon_account_has_none_of_it(self):
        from .fakes import FakeApi
        self.start(FakeApi)
        c = self.card()
        self.assertNotIn("dislike", c["buttons"])
        self.assertIs(c["can_dislike"], False)
        ed = json.loads(self.req("/api/me")[2])["editor"]
        self.assertEqual((ed["title"], ed["circles"]), (False, []))
