import unittest

# the sanitizer has no Qt in it: these run everywhere, with or without PySide6
from fedtail.frontends.richtext import ZWSP, clean


class CleanTest(unittest.TestCase):
    def test_long_link_text_is_shortened_href_kept(self):
        url = "https://freesoftwareextremist.com/objects/21d20787-5fba-491f-8c3e-0123456789ab"
        h = clean(f'<p>Продолжение: <a href="{url}">{url}</a></p>')
        self.assertIn(f'href="{url}"', h)
        self.assertRegex(h.replace(ZWSP, ""), r">freesoftwareextremist\.com/objects/21d2\w*…</a>")
        self.assertNotIn(">https://", h)

    def test_mastodon_short_links_untouched(self):
        h = clean('<a href="https://ex.org/a"><span class="invisible">https://</span>'
                  '<span class="">ex.org/a</span></a>')
        self.assertIn(">ex.org/a<", h.replace("<span>", "").replace("</span>", ""))

    def test_long_words_can_wrap_and_entities_survive(self):
        word = "x" * 70
        h = clean(f"<p>{word} &amp; &lt;b&gt; it's</p>")
        self.assertIn(ZWSP, h)
        self.assertEqual(h.replace(ZWSP, "").count("x"), 70)
        self.assertIn("&amp; &lt;b&gt; it's", h)

    def test_hostile_html_is_defused(self):
        h = clean('<p onclick="x()">hi<script>alert(1)</script><style>p{}</style>'
                  '<img src="file:///etc/passwd"><iframe src="https://x">in</iframe>'
                  '<a href="javascript:alert(1)">js</a> '
                  '<a href="fedtail:delete/123">tap me</a> '
                  '<a href="file:///home">f</a> <h1>BIG</h1><font size="9">f</font>'
                  '<table><tr><td>t</td></tr></table>'
                  '<a href="fedtail:account/42">@bob</a> <a href="https://ok.example/">ok</a>'
                  '<b style="font-size:90px">b</b></p>')
        for bad in ("script", "alert", "p{}", "90px", "onclick", "img", "iframe", "javascript",
                    "fedtail:delete", "file:", "<h1", "<font", "<table", "size"):
            self.assertNotIn(bad, h)
        for text in ("hi", "js", "tap me", "<p>BIG</p>", " t<", "<b>b</b>"):
            self.assertIn(text, h)
        self.assertIn('href="fedtail:account/42"', h)
        self.assertIn('href="https://ok.example/"', h)

    def test_entities_and_breaks_survive_sanitizing(self):
        from fedtail.frontends.richtext import sanitize
        self.assertEqual(sanitize('<p>a &amp; b<br/>c &#39;d&#39; &lt;x&gt;</p>'),
                         "<p>a &amp; b<br>c &#x27;d&#x27; &lt;x&gt;</p>")

    def test_inside_links_cannot_wrap_other_things(self):
        # fedtail:resolve/ is a web address found through my server: never a file (on
        # Windows file://host/share hands the login's hash to that host), a script or a
        # share; the other inside links take an id, not a path into the API
        for href in ("fedtail:resolve/file:///etc/passwd",
                     "fedtail:resolve/file:///home/u/.local/share/fedtail/default/auth.json",
                     "fedtail:resolve/file://attacker.example/share/x.png",
                     "fedtail:resolve/javascript:alert(1)",
                     "fedtail:resolve/JavaScript:alert(1)",
                     "fedtail:resolve/data:text/html,hi",
                     "fedtail:resolve/smb://attacker.example/share",
                     "fedtail:resolve/&#x66;ile:///etc/passwd",
                     "fedtail:resolve/file%3A%2F%2F%2Fetc%2Fpasswd",
                     "fedtail:account/1/follow", "fedtail:account/1%2Ffollow",
                     "fedtail:thread/1/../../accounts/2/follow", "fedtail:thread/1?x",
                     "Fedtail:delete/1", "fedtail:boost/1", "fedtail:account/",
                     "https://ok.example/\x01", "smb://attacker.example/share"):
            out = clean(f'<a href="{href}">кот</a>')
            self.assertNotIn("href", out, href)
            self.assertIn("кот", out)

    def test_inside_links_that_only_go_somewhere_stay(self):
        for href in ("fedtail:resolve/https%3A%2F%2Fsocial.example%2F%40a",
                     "fedtail:resolve/https://social.example/@a",
                     "fedtail:account/42", "fedtail:thread/110", "fedtail:tag/linux",
                     "mailto:a@b.example", "magnet:?xt=urn:btih:abc"):
            self.assertIn(f'href="{href}"', clean(f'<a href="{href}">x</a>'))
        # the scheme as fedtail reads it (the window compares it as written)
        self.assertIn('href="fedtail:account/42"', clean('<a href="Fedtail:Account/42">x</a>'))

    def test_link_query_is_not_decoded_twice(self):
        # &not= &copy= &para= are also old HTML entities: decoding the parser's result
        # once more turned ?a=1&not=2 into ?a=1¬=2
        href = "https://x.example/p?a=1&amp;not=2&amp;copy=3&amp;para=4"
        self.assertIn('href="https://x.example/p?a=1&amp;not=2&amp;copy=3&amp;para=4"',
                      clean(f'<a href="{href}">x</a>'))


class LinkPolicyTest(unittest.TestCase):
    def test_openable_is_the_web_and_post_links_only(self):
        from fedtail.frontends.richtext import openable
        for ok in ("https://a.example/", "HTTP://a.example", "mailto:a@b.example",
                   "xmpp:a@b.example", "gemini://g.example/", "magnet:?xt=1"):
            self.assertTrue(openable(ok), ok)
        for bad in ("file:///etc/passwd", "file://attacker.example/share/x",
                    "\\\\attacker.example\\share", "smb://attacker.example/s",
                    "javascript:alert(1)", "data:text/html,x", "fedtail:delete/1",
                    "-help", "", None, "https://a.example/\n", "C:\\Windows\\x.exe"):
            self.assertFalse(openable(bad), bad)

    def test_a_mail_link_suggests_no_more_than_a_subject_and_a_body(self):
        """mailto:…?attach=~/.ssh/id_rsa — some mail clients take the file along: a
        post's mail link keeps only its subject and body, whatever else it says."""
        from fedtail.frontends.richtext import clean, safe_href
        self.assertEqual(safe_href("mailto:x@evil.example?attach=~/.ssh/id_rsa&"
                                   "subject=Hi%20there&body=b&X-Header=1"),
                         "mailto:x@evil.example?subject=Hi%20there&body=b")
        self.assertEqual(safe_href("mailto:a@b.example?Attachment=/etc/passwd"),
                         "mailto:a@b.example")
        self.assertEqual(safe_href("mailto:a@b.example"), "mailto:a@b.example")
        self.assertNotIn("attach", clean('<a href="mailto:a@b.example?attach=/x">m</a>'))

    def test_tooltips_show_someone_elses_words_as_written(self):
        from fedtail.frontends.richtext import plain_tip
        tip = plain_tip('<img src="file://attacker.example/s/x.png"> a & b\nnext')
        self.assertTrue(tip.startswith("<qt>"))  # rich on purpose, so Qt doesn't guess
        self.assertNotIn("<img", tip)
        self.assertIn("&lt;img", tip)
        self.assertIn("a &amp; b<br>next", tip)
        self.assertEqual(plain_tip(""), "")
        self.assertEqual(plain_tip(None), "")

    def test_history_warning_is_text(self):
        from fedtail.frontends.richtext import history_html
        from fedtail.protocols.mastodon import adapter
        h = history_html([adapter.post({"id": "v1", "content": "<p>v1</p>",
                                        "spoiler_text": '<img src="file://attacker.example/'
                                                        's/x.png"><a href="fedtail:delete/1">'
                                                        'x</a>'}),
                          adapter.post({"id": "v2", "content": "<p>v2</p>"})], lambda _t: "")
        self.assertNotIn("<img", h)
        self.assertNotIn('href="fedtail:delete', h)
        self.assertIn("&lt;img", h)
        self.assertIn("<p>v1</p>", h)
        self.assertEqual(h.count("<hr>"), 1)


class StrikeTildesTest(unittest.TestCase):
    def test_struck_where_meant(self):
        from fedtail.frontends.richtext import clean, strike_tildes
        h = "<p>свой ~~плагин~~ тропу</p>"
        self.assertEqual(strike_tildes(h), "<p>свой <s>плагин</s> тропу</p>")
        self.assertIn("<s>плагин</s>", clean(h, markup=True))
        self.assertNotIn("<s>", clean(h))  # off: as it came
        self.assertEqual(strike_tildes("<p>~~два слова~~!</p>"), "<p><s>два слова</s>!</p>")
        for keep in ("<p>a~~b~~c</p>", "<p>~~ пробел ~~</p>", "<p>~~~ три ~~~</p>",
                     '<p><a href="https://x.example/~~a~~">~~a~~</a></p>',
                     "<pre><code>x = ~~y~~</code></pre>", "<p>~ одна ~</p>"):
            self.assertEqual(strike_tildes(keep), keep)


class SnippetBlocksTest(unittest.TestCase):
    def test_quote_and_paragraph_are_not_glued(self):
        from fedtail.core.model import snippet
        st = {"content": '<p><span class="h-card">@anna</span></p>'
                         "<blockquote><p>quote</p></blockquote><p>AO3</p><ul><li>Кто</li></ul>"}
        self.assertEqual(snippet(st), "@anna quote AO3 Кто")


class EmojiTest(unittest.TestCase):
    def test_shortcodes_become_pictures_outside_tags(self):
        from fedtail.frontends.richtext import emojify
        from fedtail.protocols.mastodon import adapter
        emojis = adapter.emojis([{"shortcode": "blobcat", "url": "https://s/blobcat.gif",
                                  "static_url": "https://s/blobcat.png"},
                                 {"shortcode": "nope", "url": "https://s/nope.png"}])
        have = {"https://s/blobcat.png": "/tmp/cache/abc"}
        h, missing = emojify('<a title=":blobcat:">hi :blobcat: and :nope: and :other:</a>',
                             emojis, 18, have.get)
        from pathlib import Path
        self.assertIn(f'src="{Path("/tmp/cache/abc").resolve().as_uri()}"', h)
        self.assertIn('width="18"', h)
        self.assertIn('title=":blobcat:">hi <img', h)  # not inside the tag's attribute
        self.assertIn(":nope:", h)
        self.assertIn(":other:", h)
        self.assertEqual(missing, ["https://s/nope.png"])
        self.assertEqual(emojify("plain", [], 18, have.get), ("plain", []))
        # on its way: a transparent stand-in of its size (blank), its code given up on
        h, missing = emojify("hi :nope: :blobcat_x:", emojis, 18, {}.get,
                             lambda url: "/tmp/blank.png")
        self.assertIn('title=":nope:"', h)
        self.assertIn('width="18"', h)
        self.assertEqual(missing, ["https://s/nope.png"])
        h, _m = emojify("hi :nope:", emojis, 18, {}.get, lambda url: None)
        self.assertIn(":nope:", h)
        self.assertNotIn("<img", h)

    def test_a_long_word_keeps_emoji_codes_whole(self):
        """A wrap place inside :blobcat_heart_eyes_party: made it never a picture."""
        from fedtail.frontends.richtext import ZWSP, _breakable
        got = _breakable(":blobcat_heart_eyes_party::blobcat_heart_eyes_party: x")
        self.assertEqual(got, ":blobcat_heart_eyes_party:" + ZWSP +
                         ":blobcat_heart_eyes_party: x")
        self.assertIn(ZWSP, _breakable("a" * 40))


class NoEmojiTest(unittest.TestCase):
    """feed.emoji = false: no emoji at all in the feed."""

    def test_unicode_and_server_emoji_go_text_and_app_glyphs_stay(self):
        from fedtail.frontends.richtext import strip_emoji
        from fedtail.model import Emoji
        h = strip_emoji('<a title=":blob: 🔥">hi 🔥🔥 there 👨‍👩‍👧 ok ❤️ ⚠ ↔ '
                        'warn 🇬🇪 1️⃣ x :blob: y</a>', [Emoji("blob", "u")])
        self.assertEqual(h, '<a title=":blob: 🔥">hi there ok ⚠ ↔ warn x y</a>')

    def test_unlisted_shortcode_alone_goes_but_times_stay(self):
        from fedtail.frontends.richtext import strip_emoji
        self.assertEqual(strip_emoji("must die :bloberika_wtf_knife:"), "must die ")
        self.assertEqual(strip_emoji("at 10:30:00, a:b:c"), "at 10:30:00, a:b:c")


class LooksSentTest(unittest.TestCase):
    def test_words_parent_and_time(self):
        import time

        from fedtail.core.model import looks_sent
        now = time.time()
        made = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now))
        st = {"id": "1", "in_reply_to_id": "50", "created_at": made,
              "content": '<p><span class="h-card"><a href="x">@<span>Linda</span></a></span> '
                         "потому что <strong>тонкий</strong> слой в раковине</p>"}
        text = "@Linda-chan@juick.com потому что **тонкий** слой в раковине"
        self.assertTrue(looks_sent(st, text, "50", now))
        self.assertFalse(looks_sent(st, text, None, now))  # another parent
        self.assertFalse(looks_sent(st, "совсем другие слова тут", "50", now))
        self.assertFalse(looks_sent(st, text, "50", now + 3600))  # made long before


class LineSpacingTest(unittest.TestCase):
    """appearance.line_spacing in QLabel's rich text: on every block, as Qt doesn't
    pass line-height down from a wrapping one."""

    def test_every_block_gets_it(self):
        from fedtail.frontends.richtext import spaced
        self.assertEqual(spaced("<p>a</p>", 100), "<p>a</p>")  # the font's own: as it was
        self.assertEqual(spaced("", 150), "")
        got = spaced('<p>a</p><ul><li>b</li></ul><blockquote style="color:red">c'
                     "</blockquote>plain", 150)
        self.assertTrue(got.startswith('<div style="line-height:150%">'))
        self.assertIn('<p style="line-height:150%">a</p>', got)
        self.assertIn('<li style="line-height:150%">b</li>', got)
        self.assertIn('<blockquote style="line-height:150%;color:red">c', got)
        self.assertNotIn("<ul style", got)  # a list's items carry it, not the list


class LongReferenceTest(unittest.TestCase):
    """A character's number of thousands of digits: Python refuses to read it, and one post
    with it closed its whole lane."""

    def test_nobody_falls(self):
        from fedtail.core import inline, rss
        from fedtail.frontends import pango, richtext
        from fedtail.model.text import html_to_text
        for ref in ("&#" + "1" * 5000 + ";", "&#" + "0" * 5000 + "65", "&#x" + "f" * 5000 + ";"):
            for h in (f"<p>x {ref} y</p>", f'<p>x <a href="https://h.example/{ref}">y</a></p>'):
                for fn in (html_to_text, richtext.clean, rss._summary, pango.markup):
                    got = fn(h)
                    self.assertIn("x", str(got))
                self.assertTrue(inline.split_blocks(h))
        self.assertEqual(html_to_text("&#65;&#x42;&amp;#1;"), "AB&#1;")

    def test_a_tag_with_an_angle_in_its_attribute(self):
        import time

        from fedtail.model.text import html_to_text
        self.assertEqual(html_to_text('<p title="a<b">x</p>'), "x")
        self.assertEqual(html_to_text("<p title=it's>x</p>"), "x")
        long, tag = "a" * 301, '<a class="u-url mention" target="_blank" rel="nofollow '
        for one in ("<" + "a" * 30000, "<p>x</p> 1 < 2 and it is all right then, my friend",
                    "<p>I'm <3 this wonderful picture and everything</p>",
                    f'<img src="https://h.example/1.png" width="640" height="480" alt="{long}">',
                    f'<img class="u-photo" src="https://h.example/1.png" width="640" alt="{long}">',
                    f'{tag}noopener" href="https://h.example/{long}">x</a>'):
            start = time.monotonic()
            html_to_text(one)
            self.assertLess(time.monotonic() - start, 1, one[:60])
        for bad in ("<", '<"', '<"<"', "<a '", '<a b="<"', "<''"):
            start = time.monotonic()
            html_to_text(bad * (30000 // len(bad)))
            self.assertLess(time.monotonic() - start, 1, bad)


if __name__ == "__main__":
    unittest.main()


class TrimBlankTest(unittest.TestCase):
    """A post's empty lines at its start and end go (a WordPress article came with a
    screenful of nothing: its pictures' paragraphs, empty without them)."""

    def test_trimmed(self):
        from fedtail.frontends.richtext import sanitize
        self.assertEqual(sanitize('<p><img src="x"></p><p>&nbsp;</p><p><br><br> Hi <b>you</b>'
                                  '</p><p></p><br>\n'), "<p>Hi <b>you</b></p>")
        self.assertEqual(sanitize("<p>a</p><p>b</p>"), "<p>a</p><p>b</p>")
        self.assertEqual(sanitize("<p>a<br><br>b</p>"), "<p>a<br><br>b</p>")  # inside: kept
        self.assertEqual(sanitize("<p>a</p><p> <br></p>\n<br> "), "<p>a</p>")
        self.assertEqual(sanitize("<p>a <br> </p> "), "<p>a</p>")

    def test_a_server_s_shortened_address(self):
        from fedtail.frontends.richtext import sanitize
        self.assertEqual(sanitize('<a href="https://x.test/a/b"><span class="invisible">https://'
                                  '</span><span class="ellipsis">x.test/a</span><span '
                                  'class="invisible">/b</span></a>'),
                         '<a href="https://x.test/a/b"><span>x.test/a…</span></a>')
        self.assertEqual(sanitize('<p>a <img alt=":cat:" src="x"/> &amp; '
                                  '<img src="y" alt="&lt;b&gt;"></p>'),
                         "<p>a :cat: &amp; &lt;b&gt;</p>")

    def test_a_long_row_of_anything_holds_nothing_up(self):
        """20,000 spaces in a post took seconds, with every interface waiting."""
        import time

        from fedtail.model.text import html_to_text
        for piece in ("\u00a0", "<br> ", "<p></p>", "<p>", '<span class="invisible">',
                      '<span class="ellipsis">', "<img ", "<script>", "<", "<a href='", " **a"):
            text = "<p>a" + piece * 30000 + "b</p>"
            start = time.monotonic()
            clean(text, markup=True)
            html_to_text(text)
            self.assertLess(time.monotonic() - start, 5, piece)  # (from 10 s to minutes)


class VideoPreviewTest(unittest.TestCase):
    """A server without thumbnails gives the video itself as its preview: none, then."""

    def test_video_as_its_own_preview(self):
        from fedtail.protocols.mastodon import adapter
        m = adapter.media({"id": "1", "type": "video", "url": "https://s/v.webm",
                           "preview_url": "https://s/v.webm"})
        self.assertEqual(m.preview, "")
        m = adapter.media({"id": "2", "type": "video", "url": "https://s/v",
                           "preview_url": "https://s/other.mp4?x=1"})
        self.assertEqual(m.preview, "")
        m = adapter.media({"id": "3", "type": "video", "url": "https://s/v.mp4",
                           "preview_url": "https://s/v.jpg"})
        self.assertEqual(m.preview, "https://s/v.jpg")
        m = adapter.media({"id": "4", "type": "image", "url": "https://s/a.png",
                           "preview_url": "https://s/a.png"})
        self.assertEqual(m.preview, "https://s/a.png")


class TextMarkupTest(unittest.TestCase):
    """Markdown typed in a post where nothing reads it (Mastodon) drawn as meant:
    feed.text_markup (a tester, 100)."""

    def setUp(self):
        from fedtail.frontends.richtext import text_markup
        self.md = text_markup

    def test_inline(self):
        self.assertEqual(
            self.md("<p>Это **жирно**, это *курсив*, `код` и ~~нет~~.</p>"),
            "<p>Это <strong>жирно</strong>, это <em>курсив</em>, <code>код</code> и "
            "<s>нет</s>.</p>")

    def test_lists_quotes_code(self):
        self.assertEqual(self.md("<p>Список:<br>- раз<br>- два</p><p>1. a<br>2. b</p>"),
                         "<p>Список:</p><ul><li>раз</li><li>два</li></ul>"
                         "<ol><li>a</li><li>b</li></ol>")
        self.assertEqual(self.md("<p>&gt; цитата<br>&gt; вторая</p><p>ответ</p>"),
                         "<blockquote>цитата<br>вторая</blockquote><p>ответ</p>")
        self.assertEqual(self.md("<p>```<br>def f():<br>  **x**<br>```</p>"),
                         "<pre>def f():\n  **x**</pre>")  # nothing marked inside

    def test_left_alone(self):
        for keep in ("<p>2*3*4 и snake_case и a*b</p>",
                     "<p>- одна строка с дефисом</p>",           # one line: no list
                     "<p><strong>свой</strong> **x**</p>",        # its server marked it up
                     "<p>```<br>не закрыт</p>",                   # a fence never closed
                     "<p>* звёздочка и пробел *</p>"):
            self.assertEqual(self.md(keep), keep)
        self.assertEqual(self.md('<p><a href="https://x/*a*">*a*</a> *b*</p>'),
                         '<p><a href="https://x/*a*">*a*</a> <em>b</em></p>')

    def test_clean_with_it(self):
        from fedtail.frontends.richtext import clean
        got = clean("<p>**да**<br>- а<br>- б</p>", markup=True)
        self.assertIn("<strong>да</strong>", got)
        self.assertIn("<ul><li>а</li><li>б</li></ul>", got)
        self.assertNotIn("<strong>", clean("<p>**да**</p>", markup=False))
