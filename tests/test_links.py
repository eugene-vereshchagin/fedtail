import unittest
from urllib.parse import unquote

from fedtail.core.links import in_app, looks_fediverse

from .fakes import BOB, status


class LinksTest(unittest.TestCase):
    def setUp(self):
        self.st = status("1", BOB)
        self.st["mentions"] = [{"id": "K", "url": "https://kot.example/@kot",
                                "acct": "kot@kot.example"}]

    def test_mentions_tags_and_fedi_links_stay_inside(self):
        html = ('<p><span class="h-card"><a href="https://kot.example/@kot" '
                'class="u-url mention">@<span>kot</span></a></span> '
                '<a href="https://gts.example/tags/%D0%B8%D0%B3%D1%80%D1%8B" class="mention '
                'hashtag" rel="tag">#<span>игры</span></a> '
                '<a href="https://other.example/@ann/1234567">post</a> '
                '<a href="https://example.com/article">site</a></p>')
        out = in_app(html, self.st)
        self.assertIn('href="fedtail:account/K"', out)
        # the tag carries its post's author: a click may open it as they write it
        self.assertIn('href="fedtail:tag/%D0%B8%D0%B3%D1%80%D1%8B%20by%3AB"', out)
        self.assertEqual(unquote("%D0%B8%D0%B3%D1%80%D1%8B%20by%3AB"), "игры by:B")
        self.assertIn('href="fedtail:resolve/https%3A%2F%2Fother.example%2F%40ann%2F1234567"',
                      out)
        self.assertIn('href="https://example.com/article"', out)  # an ordinary site stays

    def test_every_servers_hashtags_stay_inside(self):
        """Each server marks a tag its own way; one not recognised went to the other
        server's web page, which asked to log in (29.10)."""
        cases = [
            ('<a href="https://p.example/tag/linux" rel="tag">#linux</a>', None),  # Pleroma
            ('<a href="https://k.example/tags/linux">#linux</a>', None),            # Misskey
            ('<a href="https://f.example/search?tag=linux">#linux</a>', None),      # Friendica
            ('<a href="https://x.example/whatever/1">#linux</a>', ["linux"]),       # by the list
            ('<a href="https://x.example/tags/linux" class="u-url">#Linux</a>', None),
        ]
        for html, tags in cases:
            out = in_app(html, {}, tags=tags)
            self.assertIn("fedtail:tag/", out, html)
            self.assertIn('title="', out)  # the address kept to see
        # a site's own tag page with other words is the site's
        out = in_app('<a href="https://blog.example/tag/linux">my notes</a>', {})
        self.assertNotIn("fedtail:", out)
        # the post's own tags (a raw status)
        st = dict(status("2", BOB), tags=[{"name": "игры", "url": "https://x.example/t/1"}])
        out = in_app('<a href="https://x.example/t/1">#игры</a>', st)
        self.assertIn("fedtail:tag/%D0%B8%D0%B3%D1%80%D1%8B", out)

    def test_unknown_mention_is_resolved(self):
        out = in_app('<a href="https://x.example/@zed" class="u-url mention">@zed</a>', {})
        self.assertIn("fedtail:resolve/", out)

    def test_shapes(self):
        for url in ("https://m.example/@u", "https://m.example/@u/110000",
                    "https://g.example/@u/statuses/01HXYZ", "https://g.example/users/u",
                    "https://a.example/notice/AbC", "https://k.example/notes/9xyz"):
            self.assertTrue(looks_fediverse(url), url)
        for url in ("https://example.com/", "https://example.com/blog/post-1",
                    "ftp://m.example/@u"):
            self.assertFalse(looks_fediverse(url), url)


if __name__ == "__main__":
    unittest.main()


class MediaLinkTest(unittest.TestCase):
    """30.10: "1 attachment was not downloaded … 0ba3a335ab822c8c.mp4 (error: file size
    limit reached)" — the server leaves the clip's link in the text, and it went to the
    browser. A link to a video or sound file goes to the interface's own player
    (media.links_in_player), the browser when off or where there's none."""

    def test_the_player_or_the_browser(self):
        import types

        from fedtail.frontends.common import links as L
        self.assertEqual(L.media_link("https://f.example/a/0ba3.mp4"), "video")
        self.assertEqual(L.media_link("https://f.example/s.OPUS?x=1"), "audio")
        self.assertEqual(L.media_link("https://f.example/page.html"), "")
        self.assertEqual(L.media_link("file:///etc/x.mp4"), "")  # the web only
        cfg = {"ui": {"links_in_player": True}}
        played, opened = [], []
        host = types.SimpleNamespace(play_link=played.append, open_url=opened.append)
        links = L.Links(types.SimpleNamespace(cfg=cfg), host)
        links.open("https://f.example/a/0ba3.mp4")
        self.assertEqual([(m.kind, m.url) for m in played],
                         [("video", "https://f.example/a/0ba3.mp4")])
        links.open("https://f.example/page")
        self.assertEqual(opened, ["https://f.example/page"])
        cfg["ui"]["links_in_player"] = False
        links.open("https://f.example/a/0ba3.mp4")
        self.assertEqual(opened[-1], "https://f.example/a/0ba3.mp4")
        cfg["ui"]["links_in_player"] = True
        bare = L.Links(types.SimpleNamespace(cfg=cfg),
                       types.SimpleNamespace(open_url=opened.append))  # no player there
        bare.open("https://f.example/b.mp3")
        self.assertEqual(opened[-1], "https://f.example/b.mp3")


class NotDownloadedNoteTest(unittest.TestCase):
    """08.12: GoToSocial's "ℹ️ Note from …: 1 attachment in this status was not downloaded.
    Treat the following external link with care: ….mp4 (error: file size limit reached)"
    stood at the end of the post's text in the lane. The note goes; its link comes back as
    the post's attachment (a clip, played like any other)."""

    # as GoToSocial 0.22 writes it (taken from a real post, 08.12): in a <div> of its own —
    # the first fixture, without it, was a guess, and the real note stayed in the lane
    NOTE = ('<p>A song</p><div class="gts-system-message gts-placeholder-attachments"><hr>'
            '<p><i lang="en">ℹ️ Note from g.example: 1 attachment in this status was not '
            'downloaded. Treat the following external link with care:</i></p><ul><li><a '
            'href="https://f.example/a/ce22.mp4" rel="nofollow noreferrer noopener" '
            'target="_blank">ce22.mp4</a> (error: file size limit reached)</li></ul></div>')
    BARE = NOTE.replace('<div class="gts-system-message gts-placeholder-attachments">',
                        '').replace('</div>', '')  # without the wrapper: taken out too

    def test_the_kinds_and_the_bare_note(self):
        from fedtail.protocols.mastodon.raw import cleaned
        st = cleaned({"id": "1", "account": BOB, "content": self.BARE})
        self.assertEqual(st["content"], "<p>A song</p>")
        for name, kind in (("p.PNG", "image"), ("a.gif", "image"), ("s.opus", "audio"),
                           ("f48d0620-2364", "unknown")):
            text = self.NOTE.replace("ce22.mp4", name)
            got = cleaned({"id": "2", "account": BOB, "content": text})
            self.assertEqual(got["media_attachments"][0]["type"], kind, name)
            self.assertNotIn("Note from", got["content"])

    def test_the_note_becomes_an_attachment(self):
        import json

        from fedtail.protocols.mastodon import adapter
        from fedtail.protocols.mastodon.raw import cleaned
        st = dict(status("7", BOB), content=self.NOTE,
                  media_attachments=[{"id": "m1", "type": "image", "url": "https://g/p.png"}])
        answer = cleaned(json.loads(json.dumps([{"id": "n", "account": BOB, "status": st}])))
        got = answer[0]["status"]
        self.assertEqual(got["content"], "<p>A song</p>")
        self.assertEqual([(m["type"], m.get("remote_url")) for m in got["media_attachments"]],
                         [("image", None), ("video", "https://f.example/a/ce22.mp4")])
        post = adapter.post(got)
        self.assertEqual(post.media[1].kind, "video")
        self.assertEqual(post.media[1].url, "https://f.example/a/ce22.mp4")
        # already among the attachments: not twice; a text without the note: untouched
        again = cleaned({"id": "8", "account": BOB, "content": self.NOTE,
                         "media_attachments": [{"id": "v", "type": "unknown",
                                                "remote_url": "https://f.example/a/ce22.mp4"}]})
        self.assertEqual(len(again["media_attachments"]), 1)
        self.assertEqual(again["content"], "<p>A song</p>")
        plain = {"id": "9", "account": BOB, "content": "<p>Note from a friend</p>"}
        self.assertEqual(cleaned(dict(plain)), plain)

    def test_a_post_kept_before(self):
        import tempfile
        from pathlib import Path

        from fedtail.core.store import Store
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = Store(Path(tmp.name) / "s.db")
        self.addCleanup(store.close)
        store.put_statuses([dict(status("7", BOB), content=self.NOTE)])
        got = store.get_status("7")
        self.assertEqual(got["content"], "<p>A song</p>")
        self.assertEqual(got["media_attachments"][0]["remote_url"],
                         "https://f.example/a/ce22.mp4")

    def test_the_mark_of_a_far_attachment(self):
        """The reason of the note goes with the attachment (Media.far); the core says in
        words where it plays from (common/cardparts.far_note), media.far_mark off — no
        words, in the page's JSON too."""
        import json

        from fedtail import i18n
        from fedtail.frontends.common.cardparts import far_note
        from fedtail.frontends.web import server as web
        from fedtail.protocols.mastodon import adapter
        from fedtail.protocols.mastodon.raw import cleaned
        i18n.setup("en")
        got = cleaned(json.loads(json.dumps(dict(status("7", BOB), content=self.NOTE))))
        raw = got["media_attachments"][0]
        self.assertEqual(raw["_fedtail_far"], "file size limit reached")
        m = adapter.post(got).media[0]
        self.assertEqual(m.far, "file size limit reached")
        cfg = {"ui": {"far_mark": True}}
        self.assertIn("Too big", far_note(cfg, m))
        self.assertEqual(web.media_json(m, cfg)["far"], far_note(cfg, m))
        other = adapter.media(dict(raw, _fedtail_far="not downloaded"))
        self.assertIn("didn't fetch", far_note(cfg, other))
        # no reason in the note: still marked; a note without a link item: no attachment
        bare = cleaned(dict(status("8", BOB), content=self.NOTE.replace(
            " (error: file size limit reached)", "")))
        self.assertEqual(bare["media_attachments"][0]["_fedtail_far"], "not downloaded")
        cfg["ui"]["far_mark"] = False
        self.assertEqual(far_note(cfg, m), "")
        self.assertNotIn("far", web.media_json(m, cfg))
        self.assertEqual(far_note(cfg, adapter.media({"id": "1", "type": "video"})), "")

    def test_a_video_without_a_frame_says_where_a_click_goes(self):
        """08.12: "click to open in the browser" stood under a video that plays here."""
        from fedtail import i18n
        from fedtail.frontends.common.cardparts import click_words
        i18n.setup("en")
        self.assertEqual(click_words({"ui": {"video_player": "internal"}}), "click to play")
        self.assertEqual(click_words({"ui": {"video_player": "browser"}}),
                         "click to open in the browser")
