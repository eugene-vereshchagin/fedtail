"""The terminal interface's text side (no Textual needed): posts as lines, commands."""

import importlib.util
import unittest

from fedtail import i18n
from fedtail.core import config
from fedtail.core.view import View
from fedtail.frontends.common import sidebar
from fedtail.frontends.tui import model
from fedtail.protocols.mastodon.adapter import post as to_post

from . import test_cli
from .fakes import BOB, ME, status
from .test_core import TmpDir


def _far():
    from fedtail.model import Media, Ref
    return Media(ref=Ref("media", "", "m"), kind="video", url="https://f.example/a.mp4",
                 far="file size limit reached")


class TuiModelTest(TmpDir):
    make = test_cli.CliTest.make

    def setUp(self):
        super().setUp()
        i18n.setup("en")

    @unittest.skipUnless(importlib.util.find_spec("textual"), "Textual is not installed")
    def test_a_post_gives_the_terminal_no_commands(self):
        from rich.text import Text
        from textual.content import Content

        from fedtail.frontends.tui import app, termcaps
        bad = "a\x1b[2J\x1b]0;x\x07\x9b2J\x9c\x7fb\tc\nd"
        core, _w = self.make()
        st = status("002", dict(BOB, display_name="Bob" + bad), minute=2, text=bad)
        drawn = app.render(model.show_post(View(core), to_post(st))).plain
        text = Text("x")
        text.append(bad)
        for said in (drawn, text.plain, Text(bad).plain, Content(bad).plain,
                     termcaps.osc("777", bad, bad)[2:-2]):
            self.assertNotRegex(said, "[\x00-\x08\x0b-\x1f\x7f-\x9f]")
        self.assertIn("\tc\nd", text.plain)

    def test_counters_follow_post_buttons_and_post_counts(self):
        """ui.post_counts off: no numbers in the terminal's foot, only my marks (★ liked,
        ♻ boosted), and no line when there is none; ui.post_buttons leaves a word's
        counter out."""
        core, w = self.make()
        st = status("002", BOB, minute=2, text="hi")
        st["favourites_count"], st["reblogs_count"] = 3, 2
        view = View(core)
        post = to_post(st)
        foot = lambda p: model.show_post(view, p).foot  # noqa: E731
        self.assertIn("☆ 3", foot(post))
        self.assertIn("♻ 2", foot(post))
        core.cfg["ui"]["post_counts"] = False
        self.assertEqual(foot(post), "")
        st["favourited"], st["reblogged"] = True, True
        self.assertEqual(foot(to_post(st)).split(), ["♻", "★"])
        core.cfg["ui"]["post_counts"] = True
        core.cfg["ui"]["post_buttons"] = ["like", "more"]
        self.assertEqual(foot(post), "☆ 3")
        core.cfg["ui"]["post_buttons"] = []
        self.assertEqual(foot(post), "")

    def test_head_follows_post_parts_and_the_visibility_mark(self):
        """ui.post_parts leaves out the handle (the name stays), the time, the #abc, the
        unread mark; ui.visibility_mark: ✉ / 🔒 on every post, only the non-public, none."""
        core, w = self.make()
        view = View(core)
        st = status("003", BOB, minute=2, text="hi", vis="private")
        st["account"] = dict(st["account"], display_name="Bobby")
        post = to_post(st)

        def head(p=post, **kw):
            return model.show_post(view, p, alias="abc", unread=True, **kw).head
        kinds = lambda h: [k for k, _t in h]  # noqa: E731
        self.assertEqual(kinds(head()), ["alias", "who", "name", "time", "muted", "unread"])
        core.cfg["ui"]["post_parts"] = ["time"]
        self.assertEqual(kinds(head()), ["name", "time", "muted"])
        core.cfg["ui"]["post_parts"] = []
        self.assertEqual(kinds(head()), ["name", "muted"])
        core.cfg["ui"]["post_parts"] = list(config.POST_PARTS)
        core.cfg["ui"]["visibility_mark"] = "private"
        self.assertIn("muted", kinds(head()))  # followers only: kept
        public = to_post(status("004", BOB, minute=3, text="hi", vis="public"))
        direct = to_post(status("005", BOB, minute=4, text="hi", vis="direct"))
        self.assertIn("direct", kinds(head(direct)))
        core.cfg["ui"]["visibility_mark"] = "off"
        self.assertNotIn("muted", kinds(head()))
        self.assertNotIn("direct", kinds(head(direct)))
        self.assertEqual(kinds(head(public)), ["alias", "who", "name", "time", "unread"])

    def test_post_lines(self):
        core, w = self.make()
        parent = status("001", ME, minute=1, text="what do you think?")
        st = status("002", BOB, "001", "ME", minute=2, text="I think yes<br>and more")
        st["media_attachments"] = [{"type": "image"}]
        st["favourites_count"] = 3
        parent, st = to_post(parent), to_post(st)
        core = View(core)
        shown = model.show_post(core, st, "a3f", unread=True, parent=parent, width=40)
        kinds = dict(shown.head)
        self.assertEqual(kinds["alias"], "#a3f")
        self.assertEqual(kinds["who"], "@bob@social.example")
        self.assertIn("unread", kinds)
        self.assertEqual(shown.context, "↳ @mira: what do you think?")
        self.assertEqual(shown.body, ["I think yes", "and more"])
        self.assertIn("[1 attachment]", shown.foot)
        self.assertIn("☆ 3", shown.foot)
        gone = model.show_post(core, st, parent="missing")
        self.assertIn("deleted", gone.context)
        core.cfg["feed"]["show_reply_context"] = False  # every interface's switch (21.11)
        self.assertEqual(model.show_post(core, st, parent=parent).context, "")
        core.cfg["feed"]["show_reply_context"] = True
        # in a thread: the /N number instead of the context line
        self.assertEqual(model.show_post(core, st, number=2, parent=parent).head[0],
                         ("num", "/2"))

    def test_a_video_my_server_wouldnt_take_has_its_play_mark(self):
        """feed.media_from_origin: the terminal says "▶ play" of it, and not the file's line."""
        from unittest import mock

        from . import test_origin_media as om
        core, _w = self.make()
        view = View(core)
        core._origin_json = lambda url: om.PEERTUBE
        core._origin_api_json = lambda url: None
        st = om.post(om.PT_URI, om.unknown(om.PT_FILE))
        with mock.patch.object(core.bg, "submit", lambda f, *a: f(*a)):
            shown = model.show_post(view, view.entry(st))
        self.assertIn("▶ " + i18n._("tui_play_mark"), shown.foot)
        self.assertNotIn("📄", shown.foot)
        core.cfg["feed"]["media_from_origin"] = False
        self.assertIn("📄", model.show_post(view, view.entry(st)).foot)

    def test_a_far_attachment_says_where_it_plays_from(self):
        """media.far_mark: GoToSocial's dropped attachment, a line in the terminal's foot."""
        from dataclasses import replace

        core, _w = self.make()
        view = View(core)
        post = to_post(status("003", BOB, text="a song"))
        post = replace(post, media=(_far(),))
        self.assertIn("↗ " + i18n._("media_far_big"), model.show_post(view, post).foot)
        core.cfg["ui"]["far_mark"] = False
        self.assertNotIn("↗", model.show_post(view, post).foot)

    def test_link_cards_and_tag_tails(self):
        """feed.link_cards and feed.collapse_tags, as the windows and the page show them
        (the terminal had no link card at all, and every tag of a tail: 21.11)."""
        core, _w = self.make()
        tags = " ".join(f'<a href="https://x.test/tags/t{i}">#t{i}</a>' for i in range(8))
        st = status("004", BOB, minute=4, text=f"<p>look</p><p>{tags}</p>")
        st["card"] = {"url": "https://news.example/a", "title": "A story",
                      "provider_name": "News"}
        view = View(core)
        shown = model.show_post(view, to_post(st))
        self.assertIn(("link", "🔗 A story · News"), shown.below)
        self.assertTrue(any("+5" in line for line in shown.body), shown.body)
        core.cfg["feed"]["link_cards"] = "off"
        self.assertFalse([b for b in model.show_post(view, to_post(st)).below
                          if b[0] == "link"])

    def test_cw_folds_unless_expand(self):
        core, _w = self.make(ui={"expand_cw": False, "arts_mode": False})
        st = status("003", BOB, minute=3, text="spoiler")
        st["spoiler_text"] = "careful"
        shown = model.show_post(View(core), to_post(st))
        self.assertEqual((shown.cw, shown.body), ("⚠ careful", []))

    def test_commands(self):
        core, w = self.make()
        w.add(status("001", BOB, minute=1, vis="public"), home=True)
        core.connect().result()
        core.poll_once()
        alias = core.short_ids([core.store.get_status("001")])["001"]
        c = model.Commands(View(core))
        fut, _msg = c.run(f"#{alias} hello")
        self.assertEqual(fut.result(), i18n._("sent"))
        self.assertEqual(w.posted[-1][2], "001")
        self.assertTrue(w.posted[-1][0].startswith("@bob@social.example hello"))
        fut, _msg = c.run(f"#{alias}")
        self.assertEqual(fut.result(), ("thread", "001"))
        fut, _msg = c.run(f"! #{alias}")
        self.assertEqual(fut.result(), i18n._("cmd_boosted"))
        fut, msg = c.run("#zzz9 hi")
        self.assertIsNone(fut)
        self.assertIn("zzz9", msg)
        fut, msg = c.run("?")
        self.assertEqual(msg, i18n._("cmd_help"))
        fut, _msg = c.run("just a post")
        fut.result()
        self.assertEqual(w.posted[-1][0], "just a post")

    def test_lane_label(self):
        core, w = self.make()
        w.add(status("001", BOB, minute=1), home=True)
        core.connect().result()
        core.poll_once()
        self.assertEqual(sidebar.lane_label(core, "home"), ("Home", 1))
        title, _n = sidebar.lane_label(core, "home", width=4)
        self.assertLessEqual(len(title), 4)


class DeleteGuardTest(unittest.TestCase):
    def test_deleted_only_when_said_twice(self):
        now = [100.0]
        g = model.DeleteGuard(clock=lambda: now[0])
        self.assertFalse(g.confirmed("1"))  # asks
        self.assertTrue(g.confirmed("1"))   # Enter again: yes
        self.assertFalse(g.confirmed("1"))  # and a third time asks anew
        self.assertFalse(g.confirmed("2"))  # another post: asks about that one
        now[0] += g.WINDOW + 1
        self.assertFalse(g.confirmed("2"))  # too late: asks again
        self.assertTrue(g.confirmed("2"))

class ActivityRowsTest(TmpDir):
    make = test_cli.CliTest.make

    def setUp(self):
        super().setUp()
        i18n.setup("en")

    def test_event_lines(self):
        """An event's row: the windows' parts (common/activity.event_parts) as lines,
        each action a fedtail: link — names, ×, a request's yes / no, the post."""
        from fedtail.frontends.common import activity as act
        from fedtail.protocols.mastodon.adapter import activity
        mine = status("001", ME, minute=1, text="my post")
        a = activity({"id": "a1", "type": "favourite", "account": BOB, "status": mine,
                      "created_at": "2099-10-14T11:00:00.000Z"})
        row = act.rows([a], "", model.when)[0]
        lines = model.event_lines(act.event_parts(row, model.when))
        top = lines[0]
        self.assertEqual(top[0][0], "who")
        self.assertTrue(top[0][2].startswith("fedtail:account/"))
        self.assertIn(i18n._("act_favourite"), "".join(t for _k, t, _l in top))
        self.assertIn(("unread", " ●", None), top)
        self.assertEqual([x[2] for x in top if x[0] == "hide"], ["fedtail:eventhide/a1"])
        self.assertEqual(lines[-1][0][0], "event_post")
        self.assertIn("my post", lines[-1][0][1])
        self.assertTrue(lines[-1][0][2].startswith("fedtail:thread"))
        # a follow request waiting: its yes / no, and the keys for them
        req = activity({"id": "follow_request:Q", "type": "follow_request",
                        "account": BOB})
        row = act.rows([req], "", model.when)[0]
        lines = model.event_lines(act.event_parts(row, model.when))
        answers = [x for line in lines for x in line if x[0] in ("yes", "no")]
        self.assertEqual([x[2] for x in answers], ["fedtail:eventyes/follow_request%3AQ",
                                                   "fedtail:eventno/follow_request%3AQ"])
        self.assertIn(i18n._("ok_interaction"), answers[0][1])
        self.assertEqual(lines[-1][0][1], i18n._("tui_request_keys"))

    def test_activity_and_requests_counted(self):
        from . import fakes
        core, w = self.make(lanes={"enabled": ["home", "activity", "requests"]})
        w.act("a0", "follow", BOB, minute=1)
        core.connect().result()
        core.poll_once()  # the first fetch is history
        w.act("a1", "favourite", BOB, minute=5)
        w.requests.append(fakes.acct("Q", "quinn@example.org"))
        core.poll_once()
        view = View(core)
        self.assertEqual(sidebar.lane_label(view, "activity")[1], 1)
        self.assertEqual(sidebar.lane_label(view, "requests")[1], 1)  # the core's number
        self.assertEqual(sidebar.lane_label(view, "requests")[1], view.unread_count("requests"))
        self.assertEqual([a.kind for a in view.activity()], ["like", "follow"])
        self.assertEqual([x.handle for x in view.follow_requests()], ["quinn@example.org"])
