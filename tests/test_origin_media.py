"""A video the user's server wouldn't take: its picture from the author's server."""

from unittest import mock

from fedtail.core import origin_media as om
from fedtail.core.view import View
from tests.fakes import BOB, status

from .test_custom import FreeBase

PT_URI = "https://tube.example/videos/watch/b10f2259"
PT_FILE = "https://tube.example/download/videos/b10f2259-1080.mp4"
PT_THUMB = "https://tube.example/lazy-static/thumbnails/b10f2259.jpg"
MA_URI = "https://remote.example/users/csanchez/statuses/117744881357396786"
MA_FILE = "https://cdn.remote.example/media_attachments/files/original/a6ece.mp4"
MA_PIC = "https://cdn.remote.example/media_attachments/files/small/a6ece.png"


def icons():
    return [{"type": "Image", "mediaType": "image/jpeg", "width": w, "height": w * 9 // 16,
             "url": f"https://tube.example/lazy-static/thumbnails/{w}.jpg"}
            for w in (1920, 1280, 850, 280)]


PEERTUBE = {"type": "Video", "duration": "PT889S", "icon": icons(),
            "url": [{"type": "Link", "mediaType": "text/html", "href": PT_URI},
                    {"type": "Link", "mediaType": "video/mp4", "href": PT_FILE,
                     "height": 1080}]}
MASTODON = {"type": "Note", "attachment": [
    {"type": "Document", "mediaType": "video/mp4", "url": MA_FILE, "blurhash": "UrKK+t",
     "width": 1080, "height": 1920}]}
MASTODON_API = {"media_attachments": [
    {"type": "video", "url": MA_FILE, "preview_url": MA_PIC, "blurhash": "UrKK+t",
     "meta": {"original": {"duration": 10.63, "width": 1080, "height": 1920}}}]}


def unknown(remote_url, **more):
    """An attachment the user's server wouldn't take: nothing but where it is."""
    return {"id": "m1", "type": "unknown", "url": None, "preview_url": None,
            "remote_url": remote_url, "description": None, **more}


def post(uri, att, i="1"):
    st = status(i, BOB, minute=1)
    st["uri"] = uri
    st["media_attachments"] = [att]
    return st


class PickerTest(FreeBase):
    def test_the_smallest_wide_enough_else_the_biggest(self):
        self.assertTrue(om.pick_picture(icons()).endswith("/850.jpg"))
        self.assertTrue(om.pick_picture(icons()[2:]).endswith("/850.jpg"))
        self.assertTrue(om.pick_picture(icons()[3:]).endswith("/280.jpg"))
        small = [{"url": "https://a.example/1.jpg", "width": 100},
                 {"url": "https://a.example/2.jpg", "width": 300}]
        self.assertEqual(om.pick_picture(small), "https://a.example/2.jpg")

    def test_one_picture_a_link_an_address_nothing(self):
        self.assertEqual(om.pick_picture({"url": "https://a.example/1.jpg"}),
                         "https://a.example/1.jpg")
        self.assertEqual(om.pick_picture({"url": {"href": "https://a.example/2.jpg"}}),
                         "https://a.example/2.jpg")
        self.assertEqual(om.pick_picture("https://a.example/3.jpg"), "https://a.example/3.jpg")
        self.assertEqual(om.pick_picture({"url": "http://plain.example/x.jpg"}), "")
        self.assertEqual(om.pick_picture(None), "")
        self.assertEqual(om.pick_picture([{"url": "https://a.example/x.jpg", "width": "wide"}]),
                         "https://a.example/x.jpg")

    def test_a_length(self):
        self.assertEqual(om.seconds("PT889S"), 889)
        self.assertEqual(om.seconds("PT1H2M3.5S"), 3723.5)
        self.assertEqual(om.seconds(10.5), 10.5)
        self.assertEqual(om.seconds("soon"), 0)
        self.assertEqual(om.seconds(None), 0)


class OriginFixture(FreeBase):
    """A core whose author's servers answer from self.docs / self.api_docs."""

    def make(self, rules=()):
        core, w = super().make(list(rules))
        self.enterContext(mock.patch.object(core.bg, "submit", lambda f, *a: f(*a)))
        self.enterContext(mock.patch.object(core.frames, "submit", lambda f, *a: None))
        self.asked = []
        self.api = []
        self.docs = {PT_URI: PEERTUBE, MA_URI: MASTODON}
        self.api_docs = {"https://remote.example/api/v1/statuses/117744881357396786":
                         MASTODON_API}

        def origin_json(url):
            self.asked.append(url)
            return self.docs.get(url)

        def api_json(url):
            self.api.append(url)
            return self.api_docs.get(url)
        core._origin_json = origin_json
        core._origin_api_json = api_json
        return core, w


class OriginMediaTest(OriginFixture):

    def test_a_peertube_video_is_itself_the_answer(self):
        core, _w = self.make()
        st = post(PT_URI, unknown(PT_FILE))
        core.media_filled(st)  # not known yet: asked (here at once)
        self.assertEqual(self.asked, [PT_URI])
        self.assertEqual(self.api, [])  # a picture came: the API isn't asked
        self.assertIn(("lanes_updated", {lane.name: [] for lane in core.lanes}), self.events)
        (m,) = View(core).entry(st).media
        self.assertEqual((m.kind, m.url, m.remote_url), ("video", PT_FILE, PT_FILE))
        self.assertEqual(m.preview, "https://tube.example/lazy-static/thumbnails/850.jpg")
        self.assertEqual(m.duration, 889)

    def test_a_mastodon_attachment_goes_on_to_the_api(self):
        core, _w = self.make()
        st = post(MA_URI, unknown(MA_FILE))
        core.media_filled(st)
        self.assertEqual(self.api, ["https://remote.example/api/v1/statuses/117744881357396786"])
        (m,) = View(core).entry(st).media
        self.assertEqual((m.kind, m.preview, m.blurhash), ("video", MA_PIC, "UrKK+t"))
        self.assertEqual((m.duration, m.width, m.height), (10.63, 1080, 1920))
        self.assertEqual(m.url, MA_FILE)

    def test_no_token_goes_there(self):
        """The asking is the author's-server kind: no Authorization on any request."""
        from fedtail.core import remote
        core, _w = self.make()
        sent = []
        del core._origin_json  # the real ones, over remote.get_json
        del core._origin_api_json

        def get_json(url, **kw):
            sent.append((url, kw.get("headers") or {}))
            return None
        with mock.patch.object(remote, "get_json", get_json):
            core.media_filled(post(MA_URI, unknown(MA_FILE)))
        self.assertEqual(len(sent), 2)
        for _url, headers in sent:
            self.assertNotIn("Authorization", headers)
            self.assertNotIn("tok", str(headers))

    def test_an_api_that_refuses_leaves_a_video_without_a_picture(self):
        core, _w = self.make()
        self.docs[MA_URI] = {"type": "Note"}
        self.api_docs.clear()  # 401 / 403 / 404: nothing
        st = post(MA_URI, unknown(MA_FILE))
        core.media_filled(st)
        (m,) = View(core).entry(st).media
        self.assertEqual((m.kind, m.preview, m.url), ("video", "", MA_FILE))  # by its name

    def test_nothing_from_the_object_either_with_no_video_in_the_name(self):
        core, _w = self.make()
        file = "https://cdn.remote.example/media/ab12cd"
        self.docs[MA_URI] = None
        self.api_docs.clear()
        st = post(MA_URI, unknown(file))
        core.media_filled(st)
        (m,) = View(core).entry(st).media
        self.assertEqual(m.kind, "unknown")  # nothing says it is a video: a file as before
        # …but the origin's media type does
        self.docs[MA_URI] = {"attachment": [{"mediaType": "video/webm", "url": file}]}
        other = post(MA_URI, unknown(file), "2")
        other["uri"] = MA_URI + "9"
        self.docs[other["uri"]] = self.docs[MA_URI]
        core.media_filled(other)
        (m,) = View(core).entry(other).media
        self.assertEqual(m.kind, "video")

    def test_a_pdf_and_a_picture_are_not_asked(self):
        core, _w = self.make()
        for att in (unknown("https://cdn.remote.example/a/notes.pdf"),
                    {"id": "1", "type": "image", "url": "https://x.example/a.png",
                     "preview_url": "https://x.example/a.png"},
                    {"id": "1", "type": "video", "url": "https://x.example/a.mp4",
                     "remote_url": "https://x.example/a.mp4",
                     "preview_url": "https://x.example/a.png"},
                    unknown("http://plain.example/a.mp4")):
            self.assertIsNone(core.media_filled(post(MA_URI, att)))
        self.assertEqual(self.asked, [])

    def test_the_switch(self):
        core, _w = self.make()
        core.cfg["feed"]["media_from_origin"] = False
        self.assertIsNone(core.media_filled(post(PT_URI, unknown(PT_FILE))))
        self.assertEqual(self.asked, [])
        m, = View(core).entry(post(PT_URI, unknown(PT_FILE))).media
        self.assertEqual(m.kind, "unknown")  # as it was

    def test_asked_once_and_kept(self):
        core, _w = self.make()
        st = post(PT_URI, unknown(PT_FILE))
        core.media_filled(st)
        core.media_filled(st)
        View(core).entry(st)
        self.assertEqual(self.asked, [PT_URI])
        kept = core.store.kv_get(f"origin_media:{PT_URI}")
        self.assertEqual(kept["items"][PT_FILE]["duration"], 889)
        core._origin_media["got"].clear()  # a restart: from the store
        core.media_filled(st)
        self.assertEqual(self.asked, [PT_URI])

    def test_nothing_found_is_kept_too_and_asked_again_a_day_later(self):
        core, _w = self.make()
        self.docs.clear()
        self.api_docs.clear()
        st = post(MA_URI, unknown(MA_FILE))
        core.media_filled(st)
        core.media_filled(st)
        self.assertEqual(self.asked, [MA_URI])
        self.assertEqual(core.store.kv_get(f"origin_media:{MA_URI}")["items"], {})
        got = core._origin_media["got"][MA_URI]
        got["at"] -= 2 * 86400
        core.media_filled(st)
        self.assertEqual(self.asked, [MA_URI, MA_URI])

    def test_my_own_servers_posts_are_not_asked(self):
        core, _w = self.make()
        own = "https://example.test/users/me/statuses/5"
        out = core.media_filled(post(own, unknown(PT_FILE)))
        self.assertEqual(out["media_attachments"][0]["preview_url"], None)  # by its name only
        self.assertEqual((self.asked, self.api), ([], []))

    def test_a_boost_gets_its_inner_posts_video(self):
        core, _w = self.make()
        boost = status("2", BOB, minute=2)
        boost["reblog"] = post(PT_URI, unknown(PT_FILE), "1")
        out = core.media_filled(boost)
        self.assertEqual(out["reblog"]["media_attachments"][0]["type"], "video")
        self.assertEqual(out["id"], "2")

    def test_the_old_answers_go_with_gc(self):
        core, _w = self.make()
        core.media_filled(post(PT_URI, unknown(PT_FILE)))
        core.media_filled(post(MA_URI, unknown(MA_FILE), "2"))
        core.store.kv_set(f"origin_media:{MA_URI}", {"at": 1.0, "items": {}})
        core.store.gc(30)
        self.assertIsNotNone(core.store.kv_get(f"origin_media:{PT_URI}"))
        self.assertIsNone(core.store.kv_get(f"origin_media:{MA_URI}"))


class StatusUrlTest(FreeBase):
    def test_a_posts_api_address(self):
        from fedtail.core import proto
        self.assertEqual(proto.urls.status(MA_URI),
                         "https://remote.example/api/v1/statuses/117744881357396786")
        self.assertEqual(proto.urls.status("https://remote.example/@x/117744881357396786"),
                         "https://remote.example/api/v1/statuses/117744881357396786")
        for no in ("", PT_URI, "http://remote.example/users/x/statuses/1",
                   "https://remote.example/objects/ab-cd-ef", "https://r.example:99/users/x/statuses/1"):
            self.assertEqual(proto.urls.status(no), "", no)
