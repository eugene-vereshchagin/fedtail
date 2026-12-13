"""Pictures inside a post's text, as the author wrote them (core/inline.py,
feed.inline_images): the HTML cut into blocks, matched to my server's attachments, kept with
the post, fetched from the authors' servers of the named software, and given to the
interfaces (Post.blocks, the web page's JSON)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fedtail.core import inline
from fedtail.core.store import Store
from fedtail.core.view import View
from fedtail.frontends.web import server as web
from fedtail.model import loose_media
from tests.fakes import BOB, ME, status

from .test_custom import FreeBase

# the two real Friendica objects (fabler.su, friends.deko.cloud), the parts that matter
PHOTO = "https://fabler.su/photo/15925488486b05dc4d36d5c134322237"
FRIENDICA_1 = {
    "id": "https://fabler.su/objects/58f9acad-226b-05dc-bb09-fe3516550340", "type": "Note",
    "content": "вот как можно воспринимать то, что этот человек говорит, всерьез?",
    "contentMap": {"ru": (
        '<p><a href="https://fabler.su/photos/ludivokrug/image/15925488486b05dc4d36d5c134322237">'
        f'<img src="{PHOTO}-1.jpeg" alt="" title="" class="empty-description"></a></p>'
        "<p>вот как можно воспринимать то, что этот человек говорит, всерьез?</p>")},
    "attachment": [{"type": "Document", "mediaType": "image/jpeg", "url": f"{PHOTO}-0.jpeg",
                    "name": None, "image": f"{PHOTO}-1.jpeg"}]}
DEKO = "https://friends.deko.cloud/photo/17516317016b15113bcab0f832573159"
ALT = "Snowy river shore with a bridge in the distance."
FRIENDICA_2 = {
    "id": "https://friends.deko.cloud/objects/d0446be5-616b-1511-791f-8fd427038955",
    "type": "Note",
    "content": '<a href="https://friends.deko.cloud/search?tag=x" class="mention hashtag">#x</a>',
    "contentMap": {"en": (
        '<p><a href="https://friends.deko.cloud/photos/shuro/image/17516317016b15113bcab0f8325">'
        f'<img src="{DEKO}-0.jpeg" alt="{ALT}" title="{ALT}" class="has-alt-description">'
        '</a></p><p>#<a href="https://friends.deko.cloud/search?tag=x">ТакойДень</a></p>')},
    "attachment": [{"type": "Document", "url": f"{DEKO}-0.jpeg", "name": ALT}]}


class SplitTest(unittest.TestCase):
    def test_a_friendica_post_image_first_the_wrapping_p_and_a_go_into_the_link(self):
        got = inline.split_blocks(FRIENDICA_1["contentMap"]["ru"])
        self.assertEqual([b["kind"] for b in got], ["image", "text"])
        self.assertEqual(got[0], {
            "kind": "image", "src": f"{PHOTO}-1.jpeg", "alt": "", "media_id": "",
            "link": "https://fabler.su/photos/ludivokrug/image/15925488486b05dc4d36d5c134322237"})
        self.assertEqual(got[1]["html"], "<p>вот как можно воспринимать то, что этот "
                         "человек говорит, всерьез?</p>")

    def test_the_description_comes_from_alt_or_the_title(self):
        got = inline.split_blocks(FRIENDICA_2["contentMap"]["en"])
        self.assertEqual(got[0]["alt"], ALT)
        self.assertEqual(got[1]["html"],
                         '<p>#<a href="https://friends.deko.cloud/search?tag=x">ТакойДень</a></p>')
        (img,) = inline.split_blocks(f'<img src="{DEKO}-0.jpeg" title="only a title">')
        self.assertEqual(img["alt"], "only a title")

    def test_hubzilla_pictures_between_paragraphs(self):
        got = inline.split_blocks('<p>a</p><img src="https://h.example/1.png"><p>b</p>')
        self.assertEqual([(b["kind"], b.get("html") or b["src"]) for b in got], [
            ("text", "<p>a</p>"), ("image", "https://h.example/1.png"), ("text", "<p>b</p>")])

    def test_a_cut_closes_what_it_opened_and_opens_it_again(self):
        got = inline.split_blocks(
            '<div><p>a <b>bold <i>both<img src="https://x.example/1.png">still</i> after</b>'
            ' end</p></div>')
        self.assertEqual([b["kind"] for b in got], ["text", "image", "text"])
        self.assertEqual(got[0]["html"], "<p>a <b>bold <i>both</i></b></p>")
        self.assertEqual(got[2]["html"], "<p><b><i>still</i> after</b> end</p>")

    def test_a_wrapper_with_only_the_picture_vanishes(self):
        got = inline.split_blocks('<p><b><img src="https://x.example/1.png"></b></p>'
                                  '<p><img src="https://x.example/2.png"> <br> </p>')
        self.assertEqual([b["kind"] for b in got], ["image", "image"])

    def test_pictures_only_or_no_picture(self):
        self.assertEqual(inline.split_blocks("<p>just words</p>"),
                         [{"kind": "text", "html": "<p>just words</p>"}])
        self.assertEqual(inline.split_blocks(""), [])
        self.assertEqual(inline.split_blocks(None), [])

    def test_hostile_html(self):
        got = inline.split_blocks(
            '<p onclick="x()">hi <script>alert(1)</script><style>p{}</style>'
            '<a href="javascript:alert(1)">bad</a> <a href="data:text/html,x">worse</a> '
            '<a href=" https://ok.example/a?b=1&amp;c=2">fine</a></p>'
            '<img src="http://plain.example/p.png"><img src="javascript:x" onerror="y()">'
            '<img src="data:image/png;base64,AAAA"><iframe src="https://e.example"></iframe>'
            '<p>after<img src="https://ok.example/p.png" onerror="y()"></p>')
        kinds = [b["kind"] for b in got]
        self.assertEqual(kinds, ["text", "image"])
        html = got[0]["html"]
        self.assertEqual(html.count("<p>"), 2)
        for bad in ("script", "alert", "javascript", "onclick", "style", "data:", "iframe"):
            self.assertNotIn(bad, html)
        self.assertIn("bad", html)  # its words stay
        self.assertIn('<a href="https://ok.example/a?b=1&amp;c=2">fine</a>', html)
        self.assertEqual(got[1]["src"], "https://ok.example/p.png")

    def test_the_link_around_a_picture_is_the_webs_only(self):
        (img,) = inline.split_blocks(
            '<a href="javascript:x"><img src="https://x.example/1.png"></a>')
        self.assertEqual(img["link"], "")

    def test_text_is_escaped(self):
        (t,) = inline.split_blocks("<p>a &lt;b&gt; &amp; c</p>")
        self.assertEqual(t["html"], "<p>a &lt;b&gt; &amp; c</p>")


def att(i, url, remote=None, preview=None, kind="image"):
    return {"id": i, "type": kind, "url": url, "preview_url": preview, "remote_url": remote,
            "description": None, "meta": {}}


class MatchTest(unittest.TestCase):
    def test_exact_first_then_without_the_size_suffix(self):
        blocks = [{"kind": "image", "src": f"{PHOTO}-1.jpeg", "alt": "", "link": "",
                   "media_id": ""}]
        # our server's remote_url has the other size's name (-0): matched without the suffix
        got = inline.match_media(blocks, [att("7", "https://my.example/a.jpg",
                                              remote=f"{PHOTO}-0.jpeg")])
        self.assertEqual(got[0]["media_id"], "7")
        exact = inline.match_media(blocks, [att("7", "https://my.example/a.jpg",
                                                remote=f"{PHOTO}-0.jpeg"),
                                            att("8", "https://my.example/b.jpg",
                                                remote=f"{PHOTO}-1.jpeg")])
        self.assertEqual(exact[0]["media_id"], "8")
        self.assertEqual(inline.match_media(blocks, [att("9", "https://o.example/z.jpg")])[0]
                         ["media_id"], "")

    def test_by_my_url_or_the_preview_and_each_picture_its_own(self):
        blocks = [{"kind": "image", "src": "https://my.example/a.jpg", "alt": "", "link": "",
                   "media_id": ""},
                  {"kind": "image", "src": "https://my.example/a.jpg", "alt": "", "link": "",
                   "media_id": ""},
                  {"kind": "text", "html": "<p>x</p>"}]
        got = inline.match_media(blocks, [att("1", "https://my.example/a.jpg"),
                                          att("2", "https://my.example/q.jpg",
                                              preview="https://my.example/a.jpg")])
        self.assertEqual([b.get("media_id") for b in got], ["1", "2", None])
        again = inline.match_media(blocks[:2], [att("1", "https://my.example/a.jpg")])
        self.assertEqual([b["media_id"] for b in again], ["1", "1"])  # none left: shared

    def test_a_video_is_not_a_picture(self):
        blocks = [{"kind": "image", "src": "https://my.example/a.jpg", "alt": "", "link": "",
                   "media_id": ""}]
        self.assertEqual(inline.match_media(
            blocks, [att("1", "https://my.example/a.jpg", kind="video")])[0]["media_id"], "")


class PickTest(unittest.TestCase):
    def test_content_map_over_content_the_posts_language_first(self):
        obj = {"content": "<p>min</p>", "contentMap": {
            "en": '<p>e<img src="https://x.example/e.png"></p>',
            "ru": '<p>r<img src="https://x.example/r.png"></p>'}}
        self.assertIn("r.png", inline.pick_html(obj, "ru"))
        self.assertIn("e.png", inline.pick_html(obj, "en-GB"))
        self.assertIn("e.png", inline.pick_html(obj, "de"))  # none: the first with a picture
        self.assertEqual(inline.pick_html({"content": "<p>min</p>", "contentMap": {
            "en": "<p>none</p>"}}), "")

    def test_content_when_it_holds_the_pictures(self):
        obj = {"content": '<p>a<img src="https://x.example/a.png"></p>'}
        self.assertIn("a.png", inline.pick_html(obj))
        self.assertIn("a.png", inline.pick_html({"type": "Create", "object": obj}))
        self.assertEqual(inline.pick_html(None), "")
        self.assertEqual(inline.pick_html({"content": 5}), "")

    def test_nothing_safe_is_nothing(self):
        self.assertEqual(inline.blocks_of(
            {"content": '<p>a<img src="http://x.example/a.png"></p>'}, []), [])

    def test_the_software_word(self):
        self.assertEqual(inline.software_word("Friendica 2024.12"), "friendica")
        self.assertEqual(inline.software_word(""), "")


class StoreTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.store = Store(Path(self._tmp.name) / "s.db")
        self.addCleanup(self.store.close)

    def post(self, **more):
        st = status("p1", BOB, minute=1)
        st.update(more)
        return st

    DATA = {"v": 1, "blocks": [{"kind": "text", "html": "<p>x</p>"}], "edited": ""}

    def test_a_refresh_from_the_server_keeps_it_an_edit_drops_it(self):
        self.store.put_statuses([self.post()])
        v = self.store.status_version
        self.assertTrue(self.store.set_inline("p1", self.DATA))
        self.assertGreater(self.store.status_version, v)
        self.assertEqual(self.store.get_status("p1")["fedtail_inline"]["blocks"][0]["html"],
                         "<p>x</p>")
        v = self.store.status_version
        self.store.put_statuses([self.post()])  # the same again: nothing changed
        self.assertEqual(self.store.status_version, v)
        self.assertIn("fedtail_inline", self.store.get_status("p1"))
        self.store.put_statuses([self.post(favourites_count=3)])  # counts: kept
        got = self.store.get_status("p1")
        self.assertEqual(got["favourites_count"], 3)
        self.assertIn("fedtail_inline", got)
        self.store.put_statuses([self.post(edited_at="2099-10-14T11:00:00.000Z")])  # edited
        self.assertNotIn("fedtail_inline", self.store.get_status("p1"))

    def test_the_stored_boosts_copy_gets_it_too_and_a_new_boost_keeps_it(self):
        inner = self.post()
        boost = {**status("b1", ME, minute=2), "reblog": inner}
        self.store.put_statuses([boost])
        self.assertTrue(self.store.set_inline("p1", self.DATA))
        self.assertIn("fedtail_inline", self.store.get_status("b1")["reblog"])
        self.assertFalse(self.store.set_inline("p1", self.DATA))  # as it is
        boost2 = {**status("b2", ME, minute=3), "reblog": self.post()}
        self.store.put_statuses([boost2])
        self.assertIn("fedtail_inline", self.store.get_status("b2")["reblog"])
        self.assertIn("fedtail_inline", self.store.get_status("p1"))

    def test_no_such_post(self):
        self.assertFalse(self.store.set_inline("nope", self.DATA))


def picture_post(sid="p1", uri="https://fabler.su/objects/58f9acad", **more):
    st = status(sid, BOB, minute=1, vis="public")
    st["uri"] = uri
    st["language"] = "ru"
    st["media_attachments"] = [att("m1", "https://example.test/cache/a.jpg",
                                   remote=f"{PHOTO}-0.jpeg",
                                   preview="https://example.test/cache/a_s.jpg")]
    st.update(more)
    return st


class FetchBase(FreeBase):
    """A core whose authors' servers answer from self.docs and whose nodeinfo from
    self.software."""

    def make(self, inline_images=None):
        core, w = super().make([])
        if inline_images is not None:
            core.cfg["feed"]["inline_images"] = inline_images
        self.enterContext(mock.patch.object(core.bg, "submit", lambda f, *a: f(*a)))
        self.asked, self.docs = [], {}
        self.software = {"fabler.su": "Friendica 2024.12", "mast.example": "Mastodon 4.3"}

        def origin_json(url):
            self.asked.append(url)
            doc = self.docs.get(url)
            if isinstance(doc, Exception):
                raise doc
            return doc
        core._origin_json = origin_json
        core.server_software_now = lambda host: self.software.get(host, "")
        core.software_cached = lambda host: self.software.get(host)
        core.me = ME
        return core, w

    def fetch(self, core, st):
        core.store.put_statuses([st])
        core.ask_inline([st])
        return core.store.get_status(st["id"])


class FetchTest(FetchBase):
    def test_the_post_gets_its_blocks_and_is_told_as_changed(self):
        core, _w = self.make()
        st = picture_post()
        self.docs[st["uri"]] = FRIENDICA_1
        got = self.fetch(core, st)
        blocks = got["fedtail_inline"]["blocks"]
        self.assertEqual([b["kind"] for b in blocks], ["image", "text"])
        self.assertEqual(blocks[0]["media_id"], "m1")  # -1 in the text, -0 on my server
        self.assertTrue(any(n == "status_updated" and pl["id"] == "p1"
                            for n, pl in self.events))
        # on screen: the model has blocks, my server's picture in the image block
        post = View(core).entry(core.store.get_status("p1"))
        self.assertEqual([b.kind for b in post.blocks], ["image", "text"])
        self.assertEqual(post.blocks[0].media.ref.id, "m1")
        self.assertEqual(post.blocks[0].media.url, "https://example.test/cache/a.jpg")
        self.assertEqual(loose_media(post), ())
        self.assertEqual(len(post.media), 1)  # the gallery has every picture
        self.assertEqual(self.asked, [st["uri"]])

    def test_content_map_over_content_and_content_when_it_has_the_picture(self):
        core, _w = self.make()
        st = picture_post("p2", uri="https://fabler.su/objects/2")
        self.docs[st["uri"]] = {"content": '<p>a</p><img src="https://fabler.su/photo/x-1.jpeg">'
                                '<p>b</p>', "contentMap": {"ru": "<p>minimized</p>"}}
        blocks = self.fetch(core, st)["fedtail_inline"]["blocks"]
        self.assertEqual([b["kind"] for b in blocks], ["text", "image", "text"])
        self.assertEqual(blocks[1]["media_id"], "")  # none of mine: the author's address

    def test_nothing_in_it_is_remembered_and_not_asked_again_for_a_day(self):
        core, _w = self.make()
        st = picture_post()
        self.docs[st["uri"]] = {"content": "<p>no picture</p>"}
        got = self.fetch(core, st)
        self.assertTrue(got["fedtail_inline"]["none"])
        core.ask_inline([got])
        core.ask_inline([core.store.get_status("p1")])
        self.assertEqual(self.asked, [st["uri"]])  # once
        stored = core.store.get_status("p1")
        self.assertFalse(core.inline_wanted(stored))
        import time
        real = time.time
        with mock.patch("fedtail.core.inline.time.time", lambda: real() + 2 * 86400):
            self.assertTrue(core.inline_wanted(stored))  # a day on: again

    def test_an_error_is_nothing_for_now(self):
        core, _w = self.make()
        st = picture_post()
        self.docs[st["uri"]] = OSError("timeout")
        self.assertTrue(self.fetch(core, st)["fedtail_inline"]["none"])
        st2 = picture_post("p3", uri="https://fabler.su/objects/3")
        self.assertTrue(self.fetch(core, st2)["fedtail_inline"]["none"])  # no JSON at all

    def test_an_edit_asks_again(self):
        core, _w = self.make()
        st = picture_post()
        self.docs[st["uri"]] = FRIENDICA_1
        self.fetch(core, st)
        edited = picture_post(edited_at="2099-10-14T12:00:00.000Z")
        core.store.put_statuses([edited])
        self.assertTrue(core.inline_wanted(core.store.get_status("p1")))
        core.ask_inline([edited])
        self.assertEqual(len(self.asked), 2)
        self.assertEqual(core.store.get_status("p1")["fedtail_inline"]["edited"],
                         "2099-10-14T12:00:00.000Z")

    def test_unknown_software_mine_no_picture_no_https_ask_nothing(self):
        core, _w = self.make()
        rows = [picture_post("a", uri="https://mast.example/objects/a"),   # Mastodon
                picture_post("b", uri="https://fabler.su/objects/b",
                             account=ME),                                   # mine
                picture_post("c", uri="https://fabler.su/objects/c",
                             media_attachments=[]),                         # no picture
                picture_post("d", uri="https://fabler.su/objects/d",
                             media_attachments=[att("m", "https://x/a.mp4", kind="video")]),
                picture_post("e", uri="http://fabler.su/objects/e"),        # not https
                picture_post("f", uri="https://unknown.example/objects/f")]  # nodeinfo: none
        for st in rows:
            self.docs[st["uri"]] = FRIENDICA_1
            self.fetch(core, st)
        self.assertEqual(self.asked, [])
        self.assertTrue(all("fedtail_inline" not in core.store.get_status(s["id"])
                            for s in rows))

    def test_a_boost_asks_for_its_post(self):
        core, _w = self.make()
        inner = picture_post()
        boost = {**status("b1", ME, minute=2), "reblog": inner}
        self.docs[inner["uri"]] = FRIENDICA_1
        core.store.put_statuses([boost])
        core.ask_inline([boost])
        self.assertIn("fedtail_inline", core.store.get_status("b1")["reblog"])

    def test_an_empty_list_asks_nothing(self):
        core, _w = self.make(inline_images=[])
        st = picture_post()
        self.docs[st["uri"]] = FRIENDICA_1
        self.assertNotIn("fedtail_inline", self.fetch(core, st))
        self.assertEqual(self.asked, [])
        self.assertFalse(core.inline_wanted(st))

    def test_at_most_twenty_a_round_and_never_one_twice_at_once(self):
        core, _w = self.make()
        rows = [picture_post(f"{i:03d}", uri=f"https://fabler.su/objects/{i}")
                for i in range(30)]
        for st in rows:
            self.docs[st["uri"]] = FRIENDICA_1
        core.store.put_statuses(rows)
        with mock.patch.object(core.bg, "submit") as sub:
            core.ask_inline(rows)
            self.assertEqual(sub.call_count, inline.PER_ROUND)
            core.ask_inline(rows[:inline.PER_ROUND])  # in flight: nothing new
            self.assertEqual(sub.call_count, inline.PER_ROUND)

    def test_a_thread_asks_too(self):
        core, w = self.make()
        st = picture_post()
        self.docs[st["uri"]] = FRIENDICA_1
        w.add(st, home=True)
        core.connect().result()
        core.thread("p1").result()
        self.assertIn("fedtail_inline", core.store.get_status("p1"))

    def test_the_config_is_a_list_of_names_lowered(self):
        from fedtail.core import config
        cfg, _w = config.validate({"feed": {"inline_images": [" Friendica ", "AKKOMA"]}})
        self.assertEqual(cfg["feed"]["inline_images"], ["friendica", "akkoma"])
        self.assertEqual(config.validate({})[0]["feed"]["inline_images"],
                         ["friendica", "hubzilla", "akkoma"])
        for bad in ("friendica", [1]):
            with self.assertRaises(config.ConfigError):
                config.validate({"feed": {"inline_images": bad}})


class ModelAndWebTest(FetchBase):
    def test_the_adapter_makes_blocks_and_the_loose_ones_stay_in_the_grid(self):
        core, _w = self.make()
        st = picture_post()
        st["media_attachments"].append(att("m2", "https://example.test/cache/b.jpg"))
        self.docs[st["uri"]] = FRIENDICA_1
        self.fetch(core, st)
        post = View(core).entry(core.store.get_status("p1"))
        self.assertEqual([m.ref.id for m in loose_media(post)], ["m2"])
        self.assertEqual(len(post.media), 2)

    def test_a_post_without_blocks_has_none_and_everything_loose(self):
        core, _w = self.make()
        post = View(core).entry(picture_post())
        self.assertEqual(post.blocks, ())
        self.assertEqual(loose_media(post), post.media)

    def test_the_web_json_carries_the_blocks(self):
        core, _w = self.make()
        st = picture_post()
        self.docs[st["uri"]] = FRIENDICA_1
        self.fetch(core, st)
        view = View(core)
        got = web.post_json(view, view.entry(core.store.get_status("p1")))
        self.assertEqual([b["kind"] for b in got["blocks"]], ["image", "text"])
        img, text = got["blocks"]
        self.assertEqual((img["media_id"], img["index"]), ("m1", 0))
        self.assertEqual(img["src"], web._pic("https://example.test/cache/a.jpg"))
        self.assertTrue(img["link"].startswith("https://fabler.su/photos/"))
        self.assertIn("<p>", text["html"])
        json.dumps(got)  # all of it is data
        plain = web.post_json(view, view.entry(picture_post("zz")))
        self.assertEqual(plain["blocks"], [])


if __name__ == "__main__":
    unittest.main()
