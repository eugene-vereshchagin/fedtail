"""What the lanes' rules know around a post through the core itself (Core._world): who
follows me, my lists, bells, hidden boosts, answers, muted threads, what was here before.
Each was a word of the rules that never matched: nothing filled it (the audit of 25.12,
core-lanes A-05). Never a World made by hand here."""

import dataclasses
import inspect
import time
from unittest import mock

from fedtail.core import atoms, custom, derived
from fedtail.core.app import Core
from fedtail.protocols.nostr import api as nostr

from .fakes import BOB, ME, NEWS, status
from .test_custom import LOCAL, FreeBase

FOLLOWERS = {"name": "fans", "any": [{"author": "follower"}]}
OTHERS = {"name": "others", "any": [{"author": "not_follower"}]}


def boost(i, account, st, minute=0):
    return dict(status(i, account, minute=minute), reblog=st, content="")


class RulesBase(FreeBase):
    def start(self, rules, **activity):
        core, w = self.make(rules)
        core.cfg["activity"].update(activity)
        core.connect().result()
        self.core, self.w = core, w
        return core, w

    def author(self, account):
        return atoms.post_facts(status("x", account), self.core._world(), "home").author

    def state(self, sid):
        st = self.core.store.get_status(sid)
        return atoms.post_facts(st, self.core._world(), "home").state

    def told(self, name):
        return any(n == "lanes_updated" and name in (pl or {}) for n, pl in self.events)


class EveryFieldTest(FreeBase):
    def test_the_core_fills_every_field(self):
        """A field added to World and forgotten in _world is a word that never matches
        (that each is filled right, the tests below say)."""
        src = inspect.getsource(Core._world)
        for f in dataclasses.fields(atoms.World):
            if f.name == "now":  # the moment asked: None is "now"
                continue
            self.assertIn(f"{f.name}=", src, f.name)


class FollowersTest(RulesBase):
    def test_a_follower_and_not(self):
        core, w = self.start([FOLLOWERS, OTHERS])
        w.followers_list = [BOB]
        w.add(status("001", BOB, minute=1), home=True)
        w.add(status("002", NEWS, minute=2), home=True)
        core.derived.run()
        core.poll_once()
        self.assertEqual(self.ids(core, "fans"), ["001"])
        self.assertEqual(self.ids(core, "others"), ["002"])

    def test_not_known_yet_is_neither(self):
        core, _w = self.start([])
        self.assertFalse(self.author(BOB) & {"follower", "not_follower", "mutual"})

    def test_mutual(self):
        core, w = self.start([])
        w.followers_list = [BOB, NEWS]
        core._following, core._following_at = {BOB["id"]}, time.time()
        core.derived.run()
        self.assertIn("mutual", self.author(BOB))
        self.assertNotIn("mutual", self.author(NEWS))

    def test_a_change_is_drawn_at_once(self):
        core, w = self.start([FOLLOWERS])
        w.add(status("001", BOB, minute=1), home=True)
        w.followers_list = [NEWS]
        core.derived.run()
        core.poll_once()
        self.assertEqual(self.ids(core, "fans"), [])
        self.events.clear()
        w.followers_list = [NEWS, BOB]
        core.derived.run()
        self.assertEqual(self.ids(core, "fans"), ["001"])
        self.assertTrue(self.told("fans"))

    def test_a_lane_of_its_own_stream_is_filled_when_known(self):
        rule = {"name": "fans", "source": ["home", "local"], "any": [{"author": "follower"}]}
        core, w = self.start([rule])
        w.followers_list = [BOB]
        w.add(status("001", BOB, minute=1), home=True)
        core.store.kv_set("derived.at", time.time())  # the snapshot isn't due: not known
        core.poll_once()
        self.assertEqual(self.ids(core, "fans"), [])
        core.derived.run()
        core.poll_once()
        self.assertEqual(self.ids(core, "fans"), ["001"])

    def test_followed_me_after_the_snapshot(self):
        core, w = self.start([FOLLOWERS])
        w.followers_list = [NEWS]
        core.derived.run()
        self.assertNotIn("follower", self.author(BOB))
        core.store.activity_put([w.act("f1", "follow", BOB)])
        self.assertLessEqual({"follower", "new_follower"}, self.author(BOB))
        self.assertNotIn("new_follower", self.author(NEWS))

    def test_new_by_the_snapshots_and_not_for_long(self):
        core, w = self.start([])
        w.followers_list = [NEWS]
        core.derived.run()
        w.followers_list = [NEWS, BOB]
        core.derived.run()
        self.assertIn("new_follower", self.author(BOB))
        self.assertNotIn("new_follower", self.author(NEWS))  # there from the start
        self.at(core, new={BOB["id"]: time.time() - 4 * 86400})
        self.assertLessEqual({"follower"}, self.author(BOB))
        self.assertNotIn("new_follower", self.author(BOB))

    def at(self, core, **kv):
        """What derived keeps, as if written then."""
        for k, v in kv.items():
            core.store.kv_set(f"derived.{k}", v)
        core.derived._turn += 1

    ROUTED = {"name": "fans", "source": ["home", "local"], "any": [{"author": "follower"}]}

    def test_filled_by_an_old_snapshot_is_put_right_by_a_fresh_one(self):
        core, w = self.start([self.ROUTED])
        w.add(status("001", BOB, minute=1), home=True)
        w.add(status("002", NEWS, minute=2), home=True)
        self.at(core, followers={NEWS["id"]: NEWS}, whole_at=time.time() - 90 * 86400,
                at=time.time())
        core.poll_once()
        self.assertEqual(self.ids(core, "fans"), ["002"])
        w.followers_list = [BOB]
        core.derived.run()
        core.poll_once()
        self.assertEqual(self.ids(core, "fans"), ["001"])

    def test_put_right_it_keeps_what_its_feeds_let_go(self):
        """By an update (the rule's digest of before) and by refill(); a changed rule
        still begins anew."""
        core, w = self.start([self.ROUTED])
        w.followers_list = [BOB]
        core.derived.run()
        w.add(status("001", BOB, minute=1), home=True)
        w.add(status("002", NEWS, minute=2), home=True)
        core.poll_once()
        c = next(c for c in core.customs if c.name == "fans")
        key = f"custom_rule:{c.stream}"
        news = core.store.get_status("002")
        for mark in (c.digest_before, None, "of another rule"):
            core.store.link_items(c.stream, [custom._light(news)])  # taken wrongly once
            core.store.prune("home", 0)
            if mark is None:
                custom.refill(core.store, c)
            else:
                core.store.kv_set(key, mark)
            core._route_custom({})
            self.assertEqual(self.ids(core, "fans"),
                             [] if mark == "of another rule" else ["001"], mark)
            self.assertEqual(core.store.kv_get(key), c.digest)

    def test_known_while_the_lane_was_being_filled(self):
        for mark in (None, "of another rule"):
            core, w = self.start([self.ROUTED])
            w.followers_list = [BOB]
            w.add(status("001", BOB, minute=1), home=True)
            self.at(core, at=time.time(), followers=None)  # (the same store: known no more)
            core.poll_once()
            c = next(c for c in core.customs if c.name == "fans")
            core.store.kv_set(f"custom_rule:{c.stream}", mark)

            def world(core=core):  # the snapshot comes right after the rule's world is made
                got = core._world()
                core.derived.run()
                return got
            self.assertIsNone(core._world().followers)
            custom.backfill(core.store, c, world)
            self.assertEqual(self.ids(core, "fans"), [])
            self.assertTrue(custom.stale(core.store, c), mark)
            core.poll_once()
            self.assertEqual(self.ids(core, "fans"), ["001"], mark)
            self.assertFalse(custom.stale(core.store, c))

    def test_the_round_s_posts_by_what_is_known_after_the_filling(self):
        rule = {"name": "none", "source": ["home", "local"], "any": [{"kind": "post"}],
                "none": [{"author": "follower"}]}
        core, w = self.start([rule])
        w.followers_list = [BOB]
        w.add(status("001", BOB, minute=1), home=True)
        self.at(core, at=time.time())
        real = core._world

        def first():
            got = real()
            core._world = real
            core.derived.run()
            return got
        route = core._route_custom

        def routed(new):
            core._world = first
            return route(new)
        core._route_custom = routed
        core.poll_once()
        core._world = real
        self.assertEqual(self.ids(core, "none"), [])

    def test_a_break_takes_nothing_rightly_taken(self):
        """The rule decided when the post came: read since, old by now, its author no
        longer new — it stays; one taken for a follower who isn't goes."""
        two = {"source": ["home", "local"]}
        rules = [dict(two, name="day", any=[{"author": "follower", "age": "<1d"}]),
                 dict(two, name="unread", any=[{"author": "follower", "state": "unread"}]),
                 dict(two, name="few", any=[{"author": "follower"}], none=[{"likes": ">5"}]),
                 dict(two, name="fresh", any=[{"author": "new_follower"}]),
                 dict(two, name="fans", any=[{"author": "follower"}])]
        core, w = self.start(rules)
        w.followers_list = [NEWS]
        core.derived.run()
        w.followers_list = [NEWS, BOB]
        core.derived.run()
        now = derived._iso(time.time()) + ".000Z"
        w.add(dict(status("001", BOB), created_at=now), home=True)
        w.add(dict(status("002", NEWS), created_at=now), home=True)
        core.poll_once()
        names = ("day", "unread", "few", "fans")
        for n in names:
            self.assertEqual(self.ids(core, n), ["001", "002"], n)
        self.assertEqual(self.ids(core, "fresh"), ["001"])
        for i in ("001", "002"):
            core.store.put_statuses([dict(core.store.get_status(i), favourites_count=9,
                                          created_at="2020-01-01T00:00:00.000Z")])
            core.store.mark_read([i])
        self.at(core, new={}, whole_at=time.time() - 2 * 86400)
        w.followers_list = [BOB]
        core.derived.run()
        core._route_custom({})
        for n in names:
            self.assertEqual(self.ids(core, n), ["001"], n)
        self.assertEqual(self.ids(core, "fresh"), ["001"])

    def test_put_right_by_the_source_it_still_has(self):
        rule = {"name": "f", "source": ["home", "local"], "any": [{"kind": "post"}],
                "none": [{"source": "local", "author": "follower"}]}
        core, w = self.start([rule])
        w.local.append(w.add(status("001", LOCAL, minute=1)))
        self.at(core, at=time.time())
        core.poll_once()
        self.assertEqual(self.ids(core, "f"), ["001"])  # nobody's a follower yet
        w.followers_list = [LOCAL]
        core.derived.run()
        core._route_custom({})
        self.assertEqual(self.ids(core, "f"), [])

    def test_a_rule_changed_while_waiting_begins_anew(self):
        core, _w = self.start([self.ROUTED])
        c = next(c for c in core.customs if c.name == "fans")
        core.store.kv_set(f"custom_rule:{c.stream}", c.digest)
        custom.refill(core.store, c)
        self.assertTrue(custom._same_rule(c, core.store.kv_get(f"custom_rule:{c.stream}")))
        other = custom.Custom(atoms.Rule.parse(dict(self.ROUTED, source=["home", "bubble"])))
        self.assertFalse(custom._same_rule(other,
                                           core.store.kv_get(f"custom_rule:{c.stream}")))

    def test_a_row_s_place_taken_by_a_new_event(self):
        """A server's group with one more in it takes the place of its old row, and an
        Activity cleared begins anew: the follow after the snapshot is heard of all the
        same."""
        core, w = self.start([])
        w.followers_list = [NEWS]

        def group(i, *who):
            n = w.act(i, "follow", who[0])
            return dict(n, _group={"key": "follow-1", "count": len(who),
                                   "accounts": list(who)})
        core.store.activity_put([group("g1", NEWS)])
        core.derived.run()
        self.assertIn("not_follower", self.author(BOB))
        core.store.activity_put([group("g2", BOB, NEWS)])
        self.assertIn("follower", self.author(BOB))
        core.derived.run()  # (by the list BOB doesn't follow)
        core.store.activity_delete()
        core.store.activity_put([w.act("f3", "follow", LOCAL)])
        self.assertIn("follower", self.author(LOCAL))

    def test_an_uncounted_list_that_began_empty(self):
        rule = dict(self.ROUTED, any=[{"author": "not_follower"}])
        core, w = self.start([rule])
        core.caps.missing |= nostr.capabilities().missing
        w.followers_list = []
        w.add(status("001", BOB, minute=1), home=True)
        core.derived.run()
        core.poll_once()
        self.assertEqual(self.ids(core, "fans"), ["001"])
        w.followers_list = [BOB]
        core.derived.run()
        core._route_custom({})
        self.assertEqual(self.ids(core, "fans"), [])

    def test_putting_right_asks_the_store_no_more_for_more_posts(self):
        core, w = self.start([self.ROUTED])
        w.followers_list = [BOB]
        core.derived.run()
        for i in range(30):
            w.add(status(f"{i:03}", BOB, minute=i), home=True)
        core.poll_once()
        c = next(c for c in core.customs if c.name == "fans")
        custom.refill(core.store, c)
        with mock.patch.object(core.store, "in_stream", wraps=core.store.in_stream) as asked, \
                mock.patch.object(core.store, "sources_of") as each:
            custom.backfill(core.store, c, core._world())
        self.assertEqual(asked.call_count, len(c.feeds))
        each.assert_not_called()
        self.assertGreater(len(self.ids(core, "fans")), 5)

    def test_unfollowed_before_the_snapshot(self):
        """Followed, thought better of it, then the list was taken: the event is older
        than the list, whatever the clocks say."""
        core, w = self.start([])
        w.followers_list = [NEWS]
        soon = derived._iso(time.time() - 300) + ".000Z"
        core.store.activity_put([dict(w.act("f1", "follow", BOB), created_at=soon)])
        core.derived.run()
        self.assertIn("not_follower", self.author(BOB))
        core.store.activity_put([dict(w.act("f2", "follow", LOCAL), created_at=soon)])
        self.assertIn("follower", self.author(LOCAL))  # heard of after it

    def test_too_many_followers_is_said(self):
        core, w = self.start([OTHERS], unfollows_max=5)
        w.followers_list, w.followers_count = [BOB], 6
        core.derived.run()
        self.assertFalse(self.author(BOB) & {"follower", "not_follower"})
        self.assertEqual(len(core.lane_notes()), 1)
        self.assertIn("activity.unfollows_max", core.explain_lane("others")["warnings"][0])
        w.followers_count = None
        w.followers_list = [NEWS]
        core.derived.run()
        self.assertEqual(core.lane_notes(), [])

    def test_a_server_that_counts_nobody(self):
        """Nostr: a list, the count 0 — good for the rules, never for "stopped
        following you"."""
        core, w = self.start([OTHERS])
        core.caps.missing |= nostr.capabilities().missing
        w.followers_count = 0
        # a relay forgets one, then says nothing at all, then has them again
        for who in ([BOB, NEWS, LOCAL], [NEWS, LOCAL], [], [BOB, NEWS, LOCAL]):
            w.followers_list = who
            core.derived.run()
            self.assertIn("follower", self.author(BOB), who)
            self.assertNotIn("new_follower", self.author(BOB), who)
        w.followers_list = [NEWS]  # …but not for ever
        core.store.kv_set("derived.seen", {BOB["id"]: time.time() - 8 * 86400})
        for _ in range(3):
            core.derived.run()
        self.assertIn("not_follower", self.author(BOB))
        self.assertFalse([n for n in core.store.activity_recent(50)
                          if n["type"] == "fedtail.unfollow"])

    def test_a_group_of_new_followers(self):
        core, w = self.start([])
        w.followers_list = [NEWS]
        core.derived.run()
        n = w.act("g1", "follow", BOB)
        n["_group"] = {"key": "follow-1", "count": 2, "accounts": [BOB, LOCAL]}
        core.store.activity_put([n])
        self.assertLessEqual({"follower", "new_follower"}, self.author(LOCAL))
        self.assertIn("follower", self.author(BOB))

    def test_a_follow_older_than_the_newest_row(self):
        core, w = self.start([])
        w.followers_list = [NEWS]
        core.derived.run()
        core.store.activity_put([w.act("n9", "favourite", NEWS, minute=30)])
        self.assertIn("not_follower", self.author(BOB))
        core.store.activity_put([w.act("n8", "follow", BOB, minute=10)])
        self.assertIn("follower", self.author(BOB))

    def test_no_snapshots_since_a_follow_of_four_days_ago(self):
        core, w = self.start([])
        w.followers_list = [NEWS]
        core.derived.run()
        now = time.time()
        self.at(core, whole_at=now - 5 * 86400)
        core.store.activity_put([dict(w.act("f1", "follow", BOB),
                                      created_at=derived._iso(now - 4 * 86400))])
        self.assertIn("follower", self.author(BOB))
        self.assertNotIn("new_follower", self.author(BOB))

    def test_a_block_that_failed_changes_nothing(self):
        core, w = self.start([])
        w.followers_list = [BOB]
        core.derived.run()

        def down(*_a):
            raise OSError("down")
        block, core.api.block = core.api.block, down
        self.assertRaises(OSError, core.block(BOB["id"]).result)
        self.assertIn("follower", self.author(BOB))
        core.api.block = block
        core.block(BOB["id"]).result()
        self.assertIn("not_follower", self.author(BOB))

    def test_no_longer_new_leaves_the_lane(self):
        core, w = self.start([{"name": "fresh", "any": [{"author": "new_follower"}]}])
        w.add(status("001", BOB, minute=1), home=True)
        w.followers_list = [NEWS]
        core.derived.run()
        w.followers_list = [NEWS, BOB]
        core.derived.run()
        core.poll_once()
        self.assertEqual(self.ids(core, "fresh"), ["001"])
        core.store.kv_set("derived.new", {BOB["id"]: time.time() - 4 * 86400})
        core.derived.run()
        self.assertEqual(self.ids(core, "fresh"), [])

    def test_a_stranger_is_not_a_follower_either(self):
        core, w = self.start([])
        w.followers_list = [NEWS]
        core.derived.run()
        self.assertLessEqual({"stranger", "not_follower"}, self.author(BOB))

    def test_removed_by_me(self):
        core, w = self.start([FOLLOWERS])
        w.followers_list = [BOB]
        core.derived.run()
        self.events.clear()
        core.remove_follower(BOB["id"]).result()
        self.assertIn("not_follower", self.author(BOB))
        self.assertTrue(self.told("fans"))

    def test_asked_for_a_rule_with_unfollows_off_and_no_events(self):
        core, w = self.start([FOLLOWERS], unfollows=False)
        self.assertTrue(core.derived.due())
        w.followers_list = [BOB, NEWS]
        core.derived.run()
        w.followers_list = [NEWS]
        for _ in range(3):
            core.derived.run()
        self.assertIn("not_follower", self.author(BOB))
        self.assertFalse([n for n in core.store.activity_recent(50)
                          if n["type"] == "fedtail.unfollow"])

    def test_no_rule_no_request(self):
        core, _w = self.start([], unfollows=False)
        self.assertFalse(core.derived.due())
        core._following = {BOB["id"]}
        self.assertFalse(core.follow_marks_due())


class MarksTest(RulesBase):
    RULES = [{"name": "bells", "any": [{"author": "bell"}]},
             {"name": "quiet", "any": [{"any": [{"author": "boosts_off"}]}]}]

    def begin(self):
        core, w = self.start(self.RULES)
        w.following = {BOB["id"], NEWS["id"]}
        core._following, core._following_at = set(w.following), time.time()
        return core, w

    def test_set_elsewhere(self):
        core, w = self.begin()
        w.bells[BOB["id"]] = True
        w.follow_opts[NEWS["id"]] = {"showing_reblogs": False}
        self.assertTrue(core.follow_marks_due())
        core.refresh_follow_marks()
        self.assertFalse(core.follow_marks_due())
        self.assertIn("bell", self.author(BOB))
        self.assertNotIn("boosts_off", self.author(BOB))
        self.assertIn("boosts_off", self.author(NEWS))
        self.assertTrue(self.told("bells") and self.told("quiet"))
        core._follow_marks = None  # the next start: from the store
        self.assertIn("bell", self.author(BOB))

    def test_set_here_is_known_at_once_and_goes_with_the_follow(self):
        core, _w = self.begin()
        core.notify_posts(BOB["id"]).result()
        core.follow_options(BOB["id"], reblogs=False).result()
        self.assertLessEqual({"bell", "boosts_off"}, self.author(BOB))
        core.follow_options(BOB["id"], languages=["ru"]).result()
        self.assertIn("boosts_off", self.author(BOB))
        core.follow(BOB["id"], False).result()
        self.assertFalse({"bell", "boosts_off"} & self.author(BOB))

    def test_asked_once_however_long_the_queue(self):
        core, _w = self.begin()
        asked = []
        core.bg.submit = lambda fn, *a: asked.append(fn)
        for _ in range(3):
            if core.follow_marks_due():
                core.ask_follow_marks()
        self.assertEqual(len(asked), 1)

    def test_a_failure_keeps_the_old_and_waits(self):
        core, w = self.begin()
        w.bells[BOB["id"]] = True
        core.refresh_follow_marks()
        core._follow_marks["at"] = 0.0

        def down(_ids):
            raise OSError("down")
        core.api.relationships = down
        core._marks_tried = -1e9
        core.refresh_follow_marks()
        self.assertIn("bell", self.author(BOB))
        self.assertFalse(core.follow_marks_due())

    def test_an_answer_older_than_what_was_set_here_is_not_taken(self):
        core, _w = self.begin()
        ask = core.api.relationships

        def slow(ids):
            got = ask(ids)
            core.notify_posts(BOB["id"]).result()
            return got
        core.api.relationships = slow
        core.refresh_follow_marks()
        self.assertIn("bell", self.author(BOB))
        self.assertTrue(core.follow_marks_due())  # asked again


class AroundAPostTest(RulesBase):
    def test_in_a_list(self):
        core, _w = self.start([])
        core.list_members = {"7": {BOB["id"]}}
        self.assertIn("in_list", self.author(BOB))
        self.assertNotIn("in_list", self.author(NEWS))
        f = atoms.post_facts(status("x", BOB), core._world(), "home")
        self.assertIn("in_list", f.state)
        self.assertIn("list", f.via)

    def test_lists_off_is_said(self):
        core, _w = self.make([{"name": "mine", "any": [{"author": "in_list"}]}])
        self.assertEqual(core.lane_notes(), [])
        core.cfg["lists"]["enabled"] = False
        self.assertIn("lists.enabled", core.lane_notes()[0])

    def test_replied(self):
        core, w = self.start([])
        w.add(status("001", BOB, minute=1), home=True)
        w.add(status("002", ME, "001", "B", minute=2), home=True)
        w.add(status("003", BOB, minute=3), home=True)
        core.poll_once()
        self.assertIn("replied", self.state("001"))
        self.assertNotIn("replied", self.state("003"))

    def test_a_thread_muted_here(self):
        rule = {"name": "loud", "any": [{"author": "local"}],
                "none": [{"state": "muted_thread"}]}
        core, w = self.start([rule])
        w.local.append(w.add(status("001", LOCAL, minute=1)))
        w.local.append(w.add(status("002", LOCAL, "001", LOCAL["id"], minute=2)))
        w.local.append(w.add(status("003", LOCAL, minute=3)))
        core.poll_once()
        self.assertEqual(self.ids(core, "loud"), ["001", "002", "003"])
        core.store.quiet_set("001")
        self.assertEqual(core.store.quiet_roots(), {"001"})
        self.assertIn("muted_thread", self.state("001"))
        self.assertNotIn("muted_thread", self.state("003"))
        self.assertNotIn("001", self.ids(core, "loud"))  # the lane made anew at once
        w.local.append(w.add(status("004", LOCAL, "002", LOCAL["id"], minute=4)))
        core.poll_once()  # an answer come since, two levels under the top
        self.assertIn("muted_thread", self.state("004"))
        self.assertEqual(self.ids(core, "loud"), ["003"])

    def test_under_a_warning_filter(self):
        self.start([])
        for action, there in (("warn", True), ("hide", False)):
            st = dict(status("x", BOB), filtered=[{"filter": {"id": "1",
                                                              "filter_action": action}}])
            f = atoms.post_facts(st, self.core._world(), "home")
            self.assertEqual("filtered_warn" in f.state, there, action)
        f = atoms.post_facts(status("y", BOB), self.core._world(), "home")
        self.assertNotIn("filtered_warn", f.state)

    def test_a_boost_of_what_was_here(self):
        """The example of the config: none = [{ kind = "boost", target = "seen" }]."""
        rule = {"name": "once", "any": [{"kind": ["post", "boost"]}],
                "none": [{"kind": "boost", "target": "seen"}]}
        core, w = self.start([rule])
        # else repeats are dropped whatever the rule says
        core.cfg["feed"].update(repeat_boosts=True, repeat_across_lanes=True)
        old = w.add(status("001", BOB, minute=1), home=True)
        core.poll_once()
        w.add(boost("002", NEWS, old, minute=2), home=True)
        fresh = status("900", LOCAL, minute=3)
        w.add(boost("003", NEWS, fresh, minute=4), home=True)
        core.poll_once()
        core.poll_once()
        world = core._world()
        seen = {i: "seen" in atoms.post_facts(core.store.get_status(i), world, "home").target
                for i in ("002", "003")}
        self.assertEqual(seen, {"002": True, "003": False})
        self.assertNotIn("002", self.ids(core, "once"))
        self.assertIn("003", self.ids(core, "once"))


class RefillOnceTest(RulesBase):
    def test_only_lanes_asking_for_these_words(self):
        plain = custom.rule_key(atoms.Rule.parse({"name": "a", "any": [{"author": "me"}]}))
        asks = custom.rule_key(atoms.Rule.parse(FOLLOWERS))
        self.assertNotIn("words", plain)  # its stream stands as it was
        self.assertIn("words", asks)



