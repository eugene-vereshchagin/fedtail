"""Every lane is a rule, events too (feeds.md, 28.10): Activity and Requests are lanes of
events only, built by the same lane model as any other; a follow request is an event any
lane may take; an event's row is the same everywhere (common/activity.EventParts), its
buttons fedtail: links; seen on screen = seen everywhere."""

import tempfile
import unittest
from pathlib import Path

from fedtail import i18n
from fedtail.core import auth, config, paths
from fedtail.core.app import Core
from fedtail.core.view import View
from fedtail.frontends.common import activity, links
from fedtail.frontends.common.lane import LaneModel
from tests import fakes
from tests.fakes import BOB, FakeApi, status


class Host:
    """What common/links.py asks of a window, writing down what it was asked."""

    def __init__(self):
        self.said, self.errors = [], []

    def call(self, fut, ok=None, fail=None):
        try:
            got = fut.result(5)
        except Exception as e:  # noqa: BLE001
            if fail:
                fail(str(e))
            return
        if ok:
            ok(got)

    def status(self, text):
        self.said.append(text)

    def error(self, text):
        self.errors.append(text)


class EventLanesTest(unittest.TestCase):
    def make(self, lanes=None, custom=()):
        i18n.setup("en")
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        FakeApi.world = w = fakes.World()
        user = {"feed": {"first_run_mark_read": False},
                "lanes": {"custom": list(custom)}}
        if lanes:
            user["lanes"]["enabled"] = lanes
        cfg, _ = config.validate(user)
        p = paths.resolve("t", config=str(Path(tmp.name) / "c.toml"),
                          data=str(Path(tmp.name) / "d"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        core = Core(cfg, p, api_class=FakeApi)
        core._origin_json = lambda url: None
        self.addCleanup(core.shutdown)
        core.connect().result()
        core.poll_once()
        return core, w

    def like(self, core, nid, post_id="500"):
        core.store.activity_put([{"id": nid, "type": "favourite", "account": BOB,
                                  "created_at": "2026-10-28T10:00:00.000Z",
                                  "status": status(post_id, fakes.ME, minute=1)}])

    def test_activity_is_a_lane_of_rules(self):
        core, w = self.make()
        lane = core.lane_by_name["activity"]
        self.assertTrue(lane.events)
        self.assertIsNone(lane.source)  # no posts at all
        c = next(c for c in core.customs if c.name == "activity")
        self.assertTrue(c.events_only)
        # its quick filters are its rule's switches: reactions, follows, requests…
        self.assertIn("@actf_reactions", dict(lane.chips).values())

    def test_rows_seen_and_answered_in_any_lane(self):
        core, w = self.make()
        view = View(core)
        self.like(core, "n1")
        w.requests.append(BOB)
        core.poll_once()
        self.assertEqual(core.unread_count("activity"), 2)  # the like, the request
        m = LaneModel(view, "activity")
        specs = [s for s in m.build(False).specs if s.extra.get("event")]
        self.assertEqual(len(specs), 2)
        kinds = {s.extra["row"].kind for s in specs}
        self.assertEqual(kinds, {"favourite", "follow_request"})
        req = next(s for s in specs if s.extra["row"].request)
        parts = activity.event_parts(req.extra["row"], str)
        self.assertEqual(len(parts.answers), 1)
        self.assertTrue(parts.answers[0][0].startswith("fedtail:eventyes/"))
        self.assertTrue(parts.hide.startswith("fedtail:eventhide/"))
        self.assertEqual(parts.people[0][1], "fedtail:account/B")
        like = next(s for s in specs if not s.extra["row"].request)
        lp = activity.event_parts(like.extra["row"], str)
        self.assertEqual(lp.post_link, "fedtail:thread/500")
        self.assertIn("«", lp.post)
        # the like seen on screen: seen everywhere; the request still waits
        m.read([like.key])
        self.assertEqual(core.unread_count("activity"), 1)
        # answered by its link, as any interface's button does
        host = Host()
        links.Links(view, host).open(parts.answers[0][0])
        self.assertEqual(host.errors, [])
        self.assertEqual(core.follow_requests, [])
        self.assertEqual(core.unread_count("activity"), 0)

    def test_a_waiting_request_doesnt_pull_the_lane_up(self):
        """13.11: a follow request waits unread, where it came — long ago, up the lane;
        Activity opened up there, on the old ones, not on the new event below. The other
        new ones first; the request if nothing else is new."""
        core, w = self.make()
        view = View(core)
        w.requests.append(dict(BOB, created_at="2024-10-09T00:00:00.000Z"))
        core.poll_once()
        m = LaneModel(view, "activity")
        specs = m.build(False).specs
        req = next(s.key for s in specs if s.extra.get("row") and s.extra["row"].request)
        self.assertEqual(m.start(specs)[0] if m.start(specs)[0] != "__sep__" else
                         next(s.key for s in specs[[x.key for x in specs].index("__sep__")
                                                     + 1:]), req)  # only it: there
        self.like(core, "n9")
        core.poll_once()
        specs = m.build(False).specs
        like = next(s.key for s in specs if s.extra.get("row") and not s.extra["row"].request)
        key, where = m.start(specs)
        if key == "__sep__":
            key = specs[[x.key for x in specs].index("__sep__") + 1].key
        self.assertEqual((key, where), (like, "top"))

    def test_a_lane_shown_again_is_opened_anew_when_there_is_news(self):
        """13.12 (the third time): a lane the window kept drawn and shown again kept the
        place it was scrolled to — Activity, among the old events where a follow request
        was answered — with the new event far below. With news it is built as opened
        (Built.anew: the divider over the new one, start() takes it); without news, or
        with only a request waiting, the place stays."""
        core, w = self.make()
        view = View(core)
        self.like(core, "n1")
        core.poll_once()
        m = LaneModel(view, "activity")
        m.build(False)
        core.mark_activity_seen()
        built = m.build(True, returning=True)  # nothing new: the place stays
        self.assertFalse(built.anew)
        w.requests.append(dict(BOB, created_at="2024-10-09T00:00:00.000Z"))
        core.poll_once()
        self.assertFalse(m.build(True, returning=True).anew)  # a request waiting is no news
        self.like(core, "n2")
        core.poll_once()
        self.assertFalse(m.build(True).anew)  # open on screen: nothing moves
        built = m.build(True, returning=True)
        self.assertTrue(built.anew)
        self.assertEqual(m.start(built.specs), ("event:n2", "top"))
        self.assertEqual(sum(1 for s in built.specs if s.extra.get("event")
                             and s.unread and not s.extra["row"].request), 1)

    def test_requests_where_one_wants_them(self):
        """A lane of one's own taking follow requests (here: among the federated posts
        of Home) — the requests come there; Activity keeps them too (no Requests lane)."""
        mine = {"name": "home", "source": "home",
                "any": [{}, {"event": "follow_request", "switch": "requests"}]}
        core, w = self.make(custom=[mine])
        view = View(core)
        w.add(status("010", BOB, minute=2), home=True)
        w.requests.append(BOB)
        core.poll_once()
        self.assertTrue(core.lane_by_name["home"].events)
        m = LaneModel(view, "home")
        keys = [s.key for s in m.build(False).specs if s.entry is not None or
                s.extra.get("event")]
        self.assertIn("event:follow_request:B", keys)
        self.assertTrue(any(k.endswith("010") for k in keys))
        notes = [pl for n, pl in core._events_by_lane([BOB]).items()]
        self.assertTrue(notes)

    def test_a_request_stands_when_it_came(self):
        """A follow request among the other events by when it came — when first seen,
        kept — not the account's creation date (it stood on top of a lane read oldest
        first, 29.10)."""
        core, w = self.make()
        w.requests.append(dict(BOB, created_at="2024-10-09T00:00:00.000Z"))
        core.poll_once()
        first = core.store.kv_get(core.REQUESTS_SEEN)[BOB["id"]]
        self.assertGreater(first, "2026")
        got = core._request_events(core.follow_requests)[0]
        self.assertEqual(got["created_at"], first)
        core.note_requests(core.follow_requests)  # and it stays
        self.assertEqual(core.store.kv_get(core.REQUESTS_SEEN)[BOB["id"]], first)
        core.note_requests([])  # answered: forgotten
        self.assertEqual(core.store.kv_get(core.REQUESTS_SEEN), {})

    def test_requests_apart_when_their_lane_is_shown(self):
        core, w = self.make(lanes=["home", "activity", "requests"])
        w.requests.append(BOB)
        core.poll_once()
        self.assertEqual(core.unread_count("requests"), 1)
        self.assertEqual(core.unread_count("activity"), 0)  # apart = "requests"
        self.assertEqual([n["type"] for n in core.lane_events("requests")],
                         ["follow_request"])

    def test_the_count_for_a_window_never_reads_the_events(self):
        """The sidebar's count of a lane of events: the last one while it is made anew
        in the read thread, "counts_ready" then (1.3 s frozen on reading 3000 stored
        events after a list changed, 16.12)."""
        import threading
        core, w = self.make()
        core.unread_count("activity")
        before = core.unread_count_now("activity")
        ready = threading.Event()
        core.events.on("counts_ready", lambda *_a: ready.set())
        self.like(core, "n9")
        asked = []
        real = core.events_unread

        def reading(name):
            asked.append(threading.current_thread() is threading.main_thread())
            return real(name)
        core.events_unread = reading
        self.assertEqual(core.unread_count_now("activity"), before)  # the last one
        self.assertTrue(ready.wait(5))
        self.assertNotIn(True, asked)  # never in the asking thread
        self.assertEqual(core.unread_count_now("activity"), before + 1)
        self.assertEqual(core.activity_unread_now(), before + 1)
        core.mark_activity_seen()
        ready.clear()
        core.unread_count_now("activity")
        self.assertTrue(ready.wait(5))
        self.assertEqual(core.unread_count_now("activity"), 0)

    def test_hide_by_link(self):
        core, w = self.make()
        view = View(core)
        self.like(core, "n7")
        core._events_cache = {}
        m = LaneModel(view, "activity")
        (spec,) = [s for s in m.build(False).specs if s.extra.get("event")]
        host = Host()
        links.Links(view, host).open(activity.event_parts(spec.extra["row"], str).hide)
        self.assertEqual(host.errors, [])
        self.assertEqual(core.lane_events("activity"), [])

    def test_legacy_kind_in_the_file(self):
        """`kind = "activity"` written into config.toml before 0.22: the set's rule."""
        core, w = self.make(custom=[{"name": "activity", "group": "personal",
                                     "kind": "activity"}])
        self.assertTrue(core.lane_by_name["activity"].events)


if __name__ == "__main__":
    unittest.main()


class EventsLaneByRuleTest(unittest.TestCase):
    """The lane the events are read in is found by its rule (Core.events_lane), never by
    the name "activity": a lane of events called anything else counted nothing beside my
    name, and its news opened nowhere (24.11)."""

    def make(self, lanes_cfg):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        FakeApi.world = fakes.World()
        cfg, _ = config.validate({"feed": {"first_run_mark_read": False}, "lanes": lanes_cfg})
        p = paths.resolve("t", config=str(Path(tmp.name) / "c.toml"),
                          data=str(Path(tmp.name) / "d"))
        auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
        core = Core(cfg, p, api_class=FakeApi)
        self.addCleanup(core.shutdown)
        core.connect().result()
        return core

    def test_found_by_what_it_takes(self):
        core = self.make({})
        self.assertEqual(core.events_lane(), "activity")  # the set's lane of events
        own = [{"name": "bells", "any": [{"event": ["favourite", "reblog", "follow"]}]},
               {"name": "knocks", "any": [{"event": "follow_request"}]},
               {"name": "mixed", "source": "home", "any": [{}, {"event": "favourite"}]}]
        core = self.make({"enabled": ["home", "knocks", "bells", "mixed"], "custom": own})
        self.assertNotIn("activity", core.lane_by_name)
        self.assertEqual(core.events_lane(), "bells")  # the widest lane of events only
        self.assertEqual(core.activity_unread(), core.events_unread("bells"))
        self.assertEqual(core.activity_entries(), core.lane_events("bells", 300, which="all"))
        core = self.make({"enabled": ["home"]})
        self.assertEqual(core.events_lane(), "")
        self.assertEqual(core.activity_entries(), core.event_items(300))

    def test_followed_threads_by_the_source(self):
        core = self.make({"enabled": ["home"]})
        self.assertFalse(core._follows_threads())
        own = [{"name": "watching", "source": "subs", "any": [{}]}]
        core = self.make({"enabled": ["home", "watching"], "custom": own})
        self.assertTrue(core._follows_threads())  # whatever the lane is called


class ModeratorsEventsTest(unittest.TestCase):
    """A moderator's notifications (admin.sign_up, admin.report): asked for
    (activity.admin), taken by Activity's rule and said in words — the rules knew the
    word "admin", nothing asked the server for them and a row had no words (25.11)."""

    def test_asked_taken_and_said(self):
        from fedtail.core import atoms, presets
        from fedtail.frontends.common import activity as act
        from fedtail.protocols.mastodon import adapter
        i18n.setup("en")
        rule = next(t for t in presets.lanes_of("fedtail") if t["name"] == "activity")
        took = {w for c in rule["any"] for w in ([c["event"]] if isinstance(c["event"], str)
                                                  else c["event"])}
        self.assertEqual(took, set(atoms.EVENTS))  # every event the core knows of
        self.assertNotIn("deleted", atoms.EVENTS)   # a post's state, never an event
        up = adapter.activity({"id": "1", "type": "admin.sign_up", "account": BOB,
                               "created_at": "2099-01-01T00:00:00Z"})
        self.assertEqual((up.kind, up.details.kind), ("notice", "sign_up"))
        self.assertEqual(i18n._("act_" + act.act_key(up)), "signed up on the server")
        rep = adapter.activity({"id": "2", "type": "admin.report", "account": BOB,
                                "created_at": "2099-01-01T00:00:00Z",
                                "report": {"comment": "spam", "category": "spam",
                                           "target_account": {"acct": "eve@x.test"}}})
        self.assertEqual(act.act_key(rep), "admin.report")
        self.assertEqual(act.notice_text(rep.details), "about @eve@x.test: spam")
        for kind in act.ACT_KINDS:
            self.assertNotEqual(i18n._("act_" + kind), "act_" + kind, kind)
        self.assertTrue(config.DEFAULTS["activity"]["admin"])
        # the quick filters' words are the config's ([lanes.switches]), every one the
        # sets name — "@chip_followed" of the Phanpy set had none and showed its key
        for tables in presets.reference()["sets"].values():
            for t in tables:
                for c in t.get("any") or ():
                    key = str(c.get("switch") or "")
                    if key.startswith("@"):
                        title, tip = presets.switch_words(key[1:])
                        self.assertNotEqual(title, key[1:], key)
                        self.assertTrue(tip, key)
        self.assertEqual(presets.switch_words("no_such")[0], "no_such")
        mine = next(t for t in presets.lanes_of("fedtail") if t["name"] == "my_posts")
        self.assertEqual(mine["switches"], ["posts_only"])  # one's own are never unread
