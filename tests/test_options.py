"""Behaviours that were numbers in the code and are options now (30.10): each does what its
config key says — how far whom I follow is read, how many search results, for how long
an opened thread is asked again, how many posts another server's lane gives a round, how
much of an RSS feed is taken."""

import time
import unittest
from unittest import mock

from fedtail.core import rss

from . import test_cli
from .test_core import TmpDir


class CoreOptionsTest(TmpDir):
    make = test_cli.CliTest.make

    def test_whom_i_follow_read_as_far_as_following_max(self):
        core, _w = self.make(feed={"following_max": 80})
        core.connect().result()
        pages = []

        def following(acc_id, max_id=None):
            pages.append(max_id)
            return [{"id": f"p{len(pages)}"}], f"m{len(pages)}"  # always one more page
        core._following_at = 0
        with mock.patch.object(core.api, "following", following), \
                mock.patch.object(core.api, "followed_tags", return_value=[]):
            core._refresh_following()
        self.assertEqual(len(pages), 2)  # 80 people, 40 a page

    def test_search_asks_for_search_limit(self):
        core, _w = self.make(feed={"search_limit": 33})
        core.connect().result()
        with mock.patch.object(core.api, "search", return_value={}) as s:
            core.search("bob").result()
        self.assertEqual(s.call_args.kwargs["limit"], 33)

    def test_an_opened_thread_is_asked_again_for_its_minutes(self):
        core, _w = self.make(feed={"thread_recheck_minutes": 1,
                                   "thread_recheck_for_minutes": 60})
        core.connect().result()
        core._opened_threads = {"010": time.monotonic() - 40 * 60}
        with mock.patch.object(core.api, "context", return_value={"descendants": []}):
            core.recheck_threads()
        self.assertIn("010", core._opened_threads)  # 40 min of 60: still followed
        core.cfg["feed"]["thread_recheck_for_minutes"] = 30
        core.recheck_threads()
        self.assertNotIn("010", core._opened_threads)

    def test_another_servers_lane_gives_extra_posts_a_round(self):
        core, _w = self.make(lanes={"extra_posts": 2})
        core.connect().result()
        page = [{"uri": f"https://x.example/{i}", "visibility": "public"} for i in range(9)]
        asked = []
        with mock.patch.object(core, "_origin_get", return_value=page), \
                mock.patch.object(core, "_resolve_statuses",
                                  side_effect=lambda uris: asked.extend(uris) or []):
            core.wider._one("public", "x.example", "federated", None)
        self.assertEqual(len(asked), 2)


class RssOptionsTest(TmpDir):
    FEED = ("<rss><channel><title>t</title>"
            + "".join(f"<item><title>i{i}</title><link>https://f.example/{i}</link>"
                      f"<description>{'word ' * 400}</description></item>" for i in range(9))
            + "</channel></rss>")

    def test_rss_items_and_summary_chars(self):
        got = rss.parse(self.FEED, "https://f.example/feed", items_max=3, summary_max=200)
        self.assertEqual(len(got), 3)
        self.assertLess(len(got[0]["content"]), 300)
        self.assertEqual(len(rss.parse(self.FEED, "https://f.example/feed")), 9)

    def test_a_dtd_is_not_a_feed(self):
        bomb = ('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]>'
                "<rss><channel><title>&a;</title></channel></rss>")
        with self.assertLogs("fedtail.core.rss", "INFO") as lg:
            self.assertEqual(rss.parse(bomb, "https://f.example/feed"), [])
        self.assertIn("not a feed", lg.output[0])
        self.assertNotIn("Traceback", lg.output[0])


class CommonOptionsTest(unittest.TestCase):
    def test_how_deep_a_thread_indents(self):
        from fedtail.frontends.common.cardtext import indent_of
        self.assertEqual([indent_of({}, d) for d in (0, 3, 20)], [0, 3, 8])
        self.assertEqual(indent_of({"feed": {"thread_indent_max": 2}}, 5), 2)

    def test_how_much_of_the_answered_post(self):
        from fedtail.frontends.common.cardtext import context_chars
        self.assertEqual(context_chars({}), 160)
        self.assertEqual(context_chars({"feed": {"reply_context_chars": 60}}), 60)

    def test_a_notification_lists_max_lines_and_stays_seconds(self):
        from fedtail.frontends import notifytext
        note = notifytext.Note("t", "b", "home")
        argv = notifytext.desktop_argv(["notify-send"], note, 12)
        self.assertIn("--expire-time=12000", argv)
        self.assertLess(argv.index("--expire-time=12000"), argv.index("--"))
        self.assertFalse(any(a.startswith("--expire") for a in
                             notifytext.desktop_argv(["notify-send"], note)))

    def test_default_columns(self):
        from types import SimpleNamespace

        from fedtail.frontends.common import columns
        view = SimpleNamespace(cfg={"ui": {"default_columns": 1}}, lane_by_name={},
                               lane_rank=lambda n: 1)
        with mock.patch("fedtail.frontends.common.sidebar.start_lane", return_value="home"):
            got = columns.default_names(view, ["home", "replies", "mentions"])
        self.assertEqual(got, ["home"])


class ReadingRuleTest(unittest.TestCase):
    """One reading rule for the windows and the web page (common/lane): Qt counted a
    window out of focus for 5 s after a hand's scroll, GTK never, the web page always."""

    def test_in_focus_or_for_a_while_after_the_hand(self):
        from fedtail.frontends.common.lane import dwell_ms, reading_now
        cfg = {"read": {"unfocused_seconds": 5, "dwell_ms": 500}}
        self.assertTrue(reading_now(cfg, True, 0, 100))
        self.assertTrue(reading_now(cfg, False, 97, 100))
        self.assertFalse(reading_now(cfg, False, 90, 100))
        self.assertFalse(reading_now({"read": {"unfocused_seconds": 0}}, False, 100, 100))
        self.assertEqual(dwell_ms(cfg), 500)
        self.assertEqual(dwell_ms({}), 350)


class TextOptionsTest(unittest.TestCase):
    def test_a_bare_link_cut_at_link_chars_or_never(self):
        from fedtail.frontends import richtext
        url = "https://example.com/" + "a" * 80
        html = f'<p><a href="{url}">{url}</a></p>'
        self.assertIn("…", richtext.clean(html))
        self.assertIn("a" * 80, richtext.clean(html, link_chars=0))
        self.assertIn(f'href="{url}"', richtext.clean(html, link_chars=10))  # the link: whole
        self.assertEqual(richtext.link_chars({"feed": {"link_chars": 0}}), 0)

    def test_the_draft_kept_after_autosave_ms(self):
        from fedtail.frontends.common.compose import autosave_ms
        self.assertEqual(autosave_ms({}), 700)
        self.assertEqual(autosave_ms({"post": {"autosave_ms": 2000}}), 2000)

    @unittest.skipUnless(__import__("importlib").util.find_spec("PySide6"), "no PySide6")
    def test_gifvs_at_once_and_their_frames(self):
        from fedtail.frontends.qt import player
        keep = (player.MAX_LOOPS, player.FRAME_FPS)
        self.addCleanup(lambda: setattr(player, "MAX_LOOPS", keep[0]) or
                        setattr(player, "FRAME_FPS", keep[1]))
        player.configure({"ui": {"gifv_max": 1, "gifv_fps": 30}})
        self.assertEqual((player.MAX_LOOPS, player.FRAME_FPS), (1, 30))


class AnnouncementsTest(TmpDir):
    """The server's announcements are asked again by the core (poll.announcements_minutes)
    for every interface: the windows each kept a timer, the terminal and the page none."""
    make = test_cli.CliTest.make

    def test_asked_by_the_round_said_when_they_change(self):
        core, w = self.make()
        core.connect().result()
        heard = []
        core.events.on("announcements_updated", lambda _n, p: heard.append(p))
        w.announcements = [{"id": "a1", "content": "<p>hi</p>", "published_at": "2026-10-30"}]
        core.poll_once()
        self.assertEqual(heard, [1])
        self.assertEqual([a["id"] for a in core.announcements().result()], ["a1"])
        core._announced_at = None  # due again, nothing new: quiet
        core.poll_once()
        self.assertEqual(heard, [1])
        w.announcements = []
        core._announced_at = None
        core.poll_once()
        self.assertEqual(heard, [1, 0])
        core.cfg["poll"]["announcements_minutes"] = 0  # 0: only at the start —
        core._announced_at = None                     # asked then (it never was: 21.11)
        w.announcements = [{"id": "a2", "content": "", "published_at": "2026-10-30"}]
        core.poll_once()
        self.assertEqual(heard, [1, 0, 1])
        w.announcements = []
        core._announced_at -= 10 ** 6                 # and never again
        core.poll_once()
        self.assertEqual(heard, [1, 0, 1])


class MessageTimeTest(unittest.TestCase):
    def test_every_message_times_message_percent(self):
        from fedtail.frontends.common.lane import message_seconds
        self.assertEqual(message_seconds({}, 8), 8)
        self.assertEqual(message_seconds({"ui": {"message_percent": 200}}, 8), 16)
        self.assertEqual(message_seconds({"ui": {"message_percent": 1}}, 10), 2)  # 20 % least


class InnerQuoteTest(unittest.TestCase):
    """A quoted post that quotes too: one line under the quote, as Mastodon's page shows it
    — Mastodon gives that level as an id only (ShallowQuote), Akkoma whole."""

    def post(self, inner):
        from fedtail.protocols.mastodon import adapter

        from .fakes import BOB, status
        quoted = status("020", BOB, text="the quote")
        quoted["quote"] = inner
        outer = status("030", BOB, text="mine")
        outer["quote"] = {"state": "accepted", "quoted_status": quoted}
        return adapter.post(outer)

    def test_mastodon_an_id_akkoma_the_whole_post(self):
        from fedtail import i18n
        from fedtail.frontends.common.cardtext import inner_quote_bit
        i18n.setup("en")
        shallow = self.post({"state": "accepted", "quoted_status_id": "010"})
        b = inner_quote_bit(shallow.quote.post)
        self.assertEqual((b.text, b.link), ("❝ quotes a post", "fedtail:thread/010"))
        from .fakes import NEWS, status
        whole = self.post(status("011", NEWS, text="deep"))  # Akkoma: the status itself
        self.assertIn("quotes", inner_quote_bit(whole.quote.post).text)
        self.assertEqual(inner_quote_bit(whole.quote.post).link, "fedtail:thread/011")
        self.assertIsNone(inner_quote_bit(whole.quote.post, "off"))
        pending = self.post({"state": "pending", "quoted_status_id": "012"})
        self.assertIsNone(inner_quote_bit(pending.quote.post))

    def test_the_re_line_goes_when_the_quote_is_drawn(self):
        """The server's "RE: <link>" for clients without quotes: out of the text when
        fedtail draws the quote (Qt did it alone; GTK and the web page showed it twice)."""
        from fedtail.frontends.common.cardtext import shown_text
        from fedtail.protocols.mastodon import adapter

        from .fakes import BOB, NEWS, status
        st = status("094", BOB, text="look")
        st["content"] += '<p class="quote-inline">RE: <a href="x">x</a></p>'
        st["quote"] = {"state": "accepted", "quoted_status": status("093", NEWS)}
        p = adapter.post(st)
        self.assertNotIn("RE:", shown_text(p, {}))
        self.assertIn("RE:", shown_text(p, {"feed": {"quotes": "off"}}))



class BrowseFillTest(TmpDir):
    """A browse lane the languages filter left short of a page asks pages older by itself
    (lanes.browse_fill_pages), and keeps them: Federated showed one post of 200 (30.10)."""
    make = test_cli.CliTest.make

    def test_federated_fills_from_older_pages(self):
        from .fakes import BOB, status
        core, w = self.make(lanes={"languages": ["ru"], "languages_in": ["federated"],
                                   "browse_keep": 20, "browse_fill_pages": 3},
                            feed={"page_size": 5})
        for i in range(10):  # older: Russian ones
            st = status(f"1{i:02d}", BOB, minute=i, vis="public", text="русский пост")
            st["language"] = "ru"
            w.local.append(st)
        for i in range(25):  # the newest: a relay's flood in English (20 kept + 3 pages)
            st = status(f"2{i:02d}", BOB, minute=10 + i, vis="public", text="english")
            st["language"] = "en"
            w.local.append(st)
        core.connect().result()
        core.set_active_lanes(["federated"])
        core.poll_once()
        shown = core.lane_entries("federated")
        self.assertGreaterEqual(len(shown), 5, "filled from older pages")
        self.assertTrue(all(st.get("language") == "ru" for _i, st in shown))
        core.poll_once()  # the next round keeps them (beyond browse_keep)
        self.assertGreaterEqual(len(core.lane_entries("federated")), 5)
        core.set_active_lanes([])
        core.poll_once()  # closed: back to browse_keep
        self.assertNotIn("federated", core._browse_extra)


class BrowseStartTest(unittest.TestCase):
    """Where a browse lane opens (lanes.browse_start): the last place — or, gone from the
    store, the first post of the last hours; the first of the last hours; the newest."""

    def model(self, mode, stood=None, hours=2):
        from types import SimpleNamespace

        from fedtail.frontends.common.lane import LaneModel
        m = object.__new__(LaneModel)
        m.lazy, m.name, m.newest_first = True, "federated", False
        m.cfg = {"lanes": {"browse_start": mode, "browse_start_hours": hours},
                 "feed": {"start_at": "first_unread"}}
        m.view = SimpleNamespace(get_state=lambda key: stood)
        return m

    def specs(self):
        from datetime import UTC, datetime, timedelta
        from types import SimpleNamespace

        from fedtail.frontends.common.lane import CardSpec
        now = datetime.now(UTC)
        ages = [10, 5, 1.5, 0.5, 0.1]  # hours ago, oldest first
        return [CardSpec(key=f"p{i}", entry=SimpleNamespace(
            id=f"p{i}", created=now - timedelta(hours=h))) for i, h in enumerate(ages)]

    def test_each_way(self):
        specs = self.specs()
        self.assertEqual(self.model("newest").start(specs), (None, "end"))
        self.assertEqual(self.model("hours").start(specs), ("p2", "top"))  # 1.5 h ago
        self.assertEqual(self.model("last", stood="p1").start(specs), ("p1", "bottom"))
        # the place let go from the store: the first of the last hours, not the top
        self.assertEqual(self.model("last", stood="gone").start(specs), ("p2", "top"))
        self.assertEqual(self.model("last", stood=None).start(specs), (None, "end"))  # never
        self.assertEqual(self.model("hours", hours=0.01).start(specs), (None, "end"))
