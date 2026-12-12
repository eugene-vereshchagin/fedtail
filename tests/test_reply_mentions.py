"""post.reply_mentions: whom a reply starts with (model/text.py), in every mode, for a
private message, with me left out, and as every interface asks it (reply_prefix)."""

import types
import unittest

from fedtail.frontends.common.compose import reply_prefix
from fedtail.model.text import reply_mentions


def acc(h):
    return types.SimpleNamespace(handle=h)


def post(vis="public"):
    return types.SimpleNamespace(
        author=acc("bob@x.test"), visibility=vis,
        mentions=[acc("Mira@me.test"), acc("alice@y.test"), acc("BOB@x.test"),
                  acc("alice@y.test")])


class View:
    def __init__(self, mode=None, vis="public"):
        self.me = acc("mira@me.test")
        self.cfg = {"post": {} if mode is None else {"reply_mentions": mode}}
        self.vis = vis

    def reply_visibility(self, _post):
        return self.vis


class ReplyMentionsTest(unittest.TestCase):
    ME = "mira@me.test"

    def test_modes(self):
        p = post()
        self.assertEqual(reply_mentions(p, self.ME, "author"), ("@bob@x.test ", ""))
        self.assertEqual(reply_mentions(p, self.ME, "all"), ("@bob@x.test @alice@y.test ", ""))
        self.assertEqual(reply_mentions(p, self.ME, "none"), ("", ""))

    def test_cc_layout(self):
        """The author in front (the cursor after it), the others as a copy after the
        typed text on a line of its own; me left out, no one twice."""
        p = post()
        self.assertEqual(reply_mentions(p, self.ME, "cc"),
                         ("@bob@x.test ", "\n\n@alice@y.test"))
        p.mentions = [acc("alice@y.test"), acc("cy@z.test"), acc("ALICE@y.test")]
        self.assertEqual(reply_mentions(p, self.ME, "cc"),
                         ("@bob@x.test ", "\n\n@alice@y.test @cy@z.test"))

    def test_cc_nobody_else_no_trailing_line(self):
        p = post()
        p.mentions = [acc("mira@me.test"), acc("bob@x.test")]
        self.assertEqual(reply_mentions(p, self.ME, "cc"), ("@bob@x.test ", ""))

    def test_never_me(self):
        p = post()
        p.author = acc("MIRA@me.test")
        self.assertEqual(reply_mentions(p, self.ME, "author"), ("", ""))
        self.assertEqual(reply_mentions(p, "@mira@me.test", "all"),
                         ("@alice@y.test @BOB@x.test ", ""))
        self.assertEqual(reply_mentions(p, self.ME, "cc"),
                         ("", "\n\n@alice@y.test @BOB@x.test"))

    def test_direct_keeps_everyone(self):
        both = ("@bob@x.test @alice@y.test ", "")
        for mode in ("author", "none"):
            self.assertEqual(reply_mentions(post("direct"), self.ME, mode), both)
            self.assertEqual(reply_mentions(post(), self.ME, mode, "direct"), both)
        self.assertEqual(reply_mentions(post("direct"), self.ME, "cc"),
                         ("@bob@x.test ", "\n\n@alice@y.test"))

    def test_through_the_view(self):
        p = post()
        self.assertEqual(reply_prefix(View("author"), p), ("@bob@x.test ", ""))
        self.assertEqual(reply_prefix(View(), p), ("@bob@x.test ", "\n\n@alice@y.test"))  # cc
        self.assertEqual(reply_prefix(View("all"), p), ("@bob@x.test @alice@y.test ", ""))
        self.assertEqual(reply_prefix(View("none"), p), ("", ""))
        self.assertEqual(reply_prefix(View("none", "direct"), p),
                         ("@bob@x.test @alice@y.test ", ""))
        self.assertEqual(reply_prefix(View("cc"), p), ("@bob@x.test ", "\n\n@alice@y.test"))

    def test_the_editor_starts_with_the_cursor_after_the_author(self):
        from fedtail.frontends.common import compose
        from fedtail.frontends.common.split import reply_start

        class V(View):
            def get_draft(self, key):
                return None

        p = post()
        p.warning = ""
        p.id = "1"
        s = compose.start(V("cc"), "k", reply_to=p)
        self.assertEqual(s.text, "@bob@x.test \n\n@alice@y.test")
        self.assertEqual(s.cursor, len("@bob@x.test "))
        p.author.username = "bob"
        a = reply_start(V("cc"), p)
        self.assertEqual((a.prefill, a.cursor), (s.text, s.cursor))
        self.assertEqual(compose.start(V(), "k", reply_to=p).cursor,
                         len("@bob@x.test "))


if __name__ == "__main__":
    unittest.main()
