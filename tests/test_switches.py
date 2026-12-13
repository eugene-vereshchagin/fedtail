"""Every automatic behaviour and always-shown element has its switch (principles.md,
behaviour 5): the freshness words, "of them new", the newcomer notes, the explanation of
an empty lane, own posts read, the repeated error, a thread header's buttons. Each is on
by default and gone with its key."""

import unittest
from datetime import UTC
from unittest import mock

from fedtail import i18n
from fedtail.core import config, store
from fedtail.core.app import Core
from fedtail.frontends.common import cardtext, lanetools, sidebar
from fedtail.frontends.common import compose as cc
from fedtail.protocols.mastodon import adapter
from tests.test_cov_common_lane import View, lane, post
from tests.test_newcomer import BOB, EVE, ME
from tests.test_newcomer import post as dm


def cfg_with(**ui):
    c, _ = config.validate({"ui": ui})
    return c


class UiSwitchesTest(unittest.TestCase):
    def setUp(self):
        i18n.setup("en")

    def test_defaults_are_todays_behaviour(self):
        ui = config.DEFAULTS["ui"]
        for key in ("poll_state", "fresh_counts", "dm_newcomer", "explain_empty"):
            self.assertIs(ui[key], True, key)
        self.assertEqual(ui["thread_tools"], list(config.THREAD_TOOLS))
        self.assertIs(config.DEFAULTS["read"]["own_posts"], True)
        self.assertEqual(config.DEFAULTS["net"]["error_repeat_minutes"], 10)

    def test_poll_state_words(self):
        for on in (True, False):
            view = mock.Mock()
            view.cfg = cfg_with(poll_state=on)
            view.poll_state.return_value = {"busy": True, "ok_at": None, "failing": 0}
            self.assertEqual(bool(sidebar.poll_words(view)), on)

    def test_fresh_counts(self):
        for on in (True, False):
            view = mock.Mock()
            view.cfg = cfg_with(fresh_counts=on)
            view.me = {"id": "1"}
            view.lane_by_name = {}
            view.fresh_count.return_value = 5
            self.assertEqual(sidebar.fresh(view, "home"), 5 if on else 0)

    def test_dm_newcomer_on_a_card_and_in_the_editor(self):
        first = dm("1", BOB, [ME])
        answer = dm("2", BOB, [ME, EVE], reply_to="1")
        for on in (True, False):
            cfg = cfg_with(dm_newcomer=on)
            self.assertEqual(cardtext.newcomer_bit(answer, first, cfg) is not None, on)
            c = cc.count("@eve@else.example hi", "", 500, cfg, reply_to=first,
                         visibility="direct", me=adapter.account(ME))
            self.assertEqual(bool(c.newcomers), on)

    def test_edited_and_bot_marks_are_post_parts(self):
        import dataclasses
        from datetime import datetime

        from fedtail.frontends.common.lane import CardSpec
        p = dataclasses.replace(post("1"), edited=datetime.now(UTC))
        kinds = {}
        for parts in (list(config.POST_PARTS), ["time"]):
            w = cardtext.card_words(CardSpec(key="1", entry=p), cfg_with(post_parts=parts),
                                    lambda d: "")
            kinds[len(parts) > 1] = [b.kind for b in w.meta]
        self.assertIn("edited", kinds[True])
        self.assertNotIn("edited", kinds[False])
        bot = dataclasses.replace(p.author, bot=True)
        self.assertTrue(cardtext.bot_mark(bot, cfg_with()))
        self.assertFalse(cardtext.bot_mark(bot, cfg_with(post_parts=["time"])))

    def test_follow_tag_is_a_lane_tool(self):
        self.assertIn("follow_tag", config.DEFAULTS["ui"]["lane_tools"])
        self.assertTrue(lanetools.tool_on(cfg_with(), "follow_tag"))
        self.assertFalse(lanetools.tool_on(cfg_with(lane_tools=["info"]), "follow_tag"))

    def test_explain_empty(self):
        for on in (True, False):
            v = View([], name="tag:x", lazy=True, browse_empty=("src",), cfg=cfg_with(
                explain_empty=on))
            self.assertEqual(lane.LaneModel(v, "tag:x").build(positioned=False).empty, on)

    def test_thread_tools_words(self):
        cfg = cfg_with(thread_tools=["subscribe"])
        self.assertTrue(lanetools.thread_tool_on(cfg, "subscribe"))
        for gone in ("cw_all", "next_new", "refresh"):
            self.assertFalse(lanetools.thread_tool_on(cfg, gone))
        self.assertTrue(lanetools.thread_tool_on(cfg_with(), "cw_all"))
        self.assertEqual(lanetools.thread_tools(cfg), {
            "subscribe": True, "cw_all": False, "next_new": False, "refresh": False})
        self.assertEqual(list(lanetools.thread_tools(cfg_with())),
                         ["subscribe", "cw_all", "next_new", "refresh"])
        self.assertTrue(all(lanetools.thread_tools(cfg_with()).values()))
        with self.assertRaises(config.ConfigError):
            config.validate({"ui": {"thread_tools": ["nope"]}})


class ProfileToolsTest(unittest.TestCase):
    def setUp(self):
        i18n.setup("en")

    def keys(self, **ui):
        from fedtail.frontends.common import profile
        from fedtail.protocols.mastodon import adapter
        from tests.fakes import BOB
        acc = adapter.account(BOB)
        return [a.key for a in profile.actions(acc, None, False, cfg_with(**ui),
                                               lambda _w: True, lists=True, details=True)]

    def test_every_button_by_default_and_a_word_left_out_takes_its_buttons(self):
        every = self.keys()
        for word in ("follow", "mute", "block", "message", "copy_handle", "note"):
            self.assertIn(word if word != "note" else "note", every)
        some = self.keys(profile_tools=["mute", "block"])
        self.assertEqual(some, ["mute", "block"])
        self.assertEqual(self.keys(profile_tools=[]), [])
        self.assertNotIn("follow", self.keys(profile_tools=["mute"]))
        with self.assertRaises(config.ConfigError):
            config.validate({"ui": {"profile_tools": ["nope"]}})


class CoreSwitchesTest(unittest.TestCase):
    def test_own_posts_unread_when_asked(self):
        for own_read in (True, False):
            s = store.Store(":memory:")
            self.addCleanup(s.close)
            s.me_id = "7"
            s.own_read = own_read
            s.put_statuses([{"id": "1", "created_at": "2026-01-01T00:00:00.000Z",
                             "in_reply_to_id": None, "account": {"id": "7", "acct": "me"}}])
            sql = "SELECT 1 FROM read WHERE status_id = '1'"
            self.assertEqual(bool(s.db.execute(sql).fetchall()), own_read)
            s.mark_mine_read()  # off: nothing marked
            self.assertEqual(bool(s.db.execute(sql).fetchall()), own_read)

    def test_same_error_shown_again_after_the_configured_time(self):
        core = Core.__new__(Core)
        core._errors_seen = None
        core.cfg = {"net": {"error_repeat_minutes": 0}}
        core.events = mock.Mock()
        core._warm_if_changed = lambda: None
        core.emit("error", "boom")
        core.emit("error", "boom")
        self.assertEqual(core.events.emit.call_count, 2)
        core._errors_seen = None
        core.cfg = {"net": {"error_repeat_minutes": 10}}
        core.events.reset_mock()
        core.emit("error", "boom")
        core.emit("error", "boom")
        self.assertEqual(core.events.emit.call_count, 1)


if __name__ == "__main__":
    unittest.main()
