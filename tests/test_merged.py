"""All accounts in one window (core/merged.py), beyond tests/test_core.py's MergedTest:
every call the window makes is routed to the account the post, person or list came by
— ids prefixed on the way out, unprefixed on the way in — and every event of the other
account reaches the window in the window's terms."""

import importlib.util
import unittest
from concurrent.futures import Future

from fedtail import i18n
from fedtail.core import auth, config, paths
from fedtail.core.app import Core
from fedtail.core.merged import MergedCore, full_handle

from . import fakes
from .fakes import BOB, ME, NEWS, FakeApi, status
from .test_core import TmpDir

T = 10


def done(value):
    f = Future()
    f.set_result(value)
    return f


class MergedRoutingTest(TmpDir):
    def setUp(self):
        super().setUp()
        i18n.setup("en")  # the lanes' words below: a test before may have left Russian
        FakeApi.world = home = fakes.World()
        work = fakes.World()
        work.me = dict(ME, id="W", acct="w", username="w")
        FakeApi.worlds = {"https://work.example": work}
        self.addCleanup(setattr, FakeApi, "worlds", {})
        cfg, _ = config.validate({"feed": {"first_run_mark_read": False,
                                           "complete_threads": False}})
        cores = []
        for name, server in (("home", "https://example.test"),
                             ("work", "https://work.example")):
            p = paths.resolve(name, config=str(self.tmp / f"{name}.toml"),
                              data=str(self.tmp / name))
            auth.save(p.auth_file, {"server": server, "token": "tok"})
            core = Core(self.cfg_for(name, cfg), p, api_class=FakeApi)
            core._origin_json = lambda url: None
            self.addCleanup(core.shutdown)
            cores.append(core)
        self.home, self.work = home, work
        self.p, self.w = cores
        self.m = MergedCore(self.p, {"work": self.w})
        self.events = []
        self.m.events.on("*", lambda n, pl: self.events.append((n, pl)))
        home.add(status("010", BOB, minute=10, text="дома"), home=True)
        work.add(status("500", NEWS, minute=11, text="через work"), home=True)
        work.add(status("501", BOB, "500", "N", minute=12, text="ответ через work"),
                 home=True)
        work.lists["WL"] = {"title": "Коллеги", "exclusive": False, "members": {"B"}}
        for core in (self.p, self.w):
            core.connect().result(timeout=T)
            core.poll_once()

    def cfg_for(self, name, cfg):
        """The config of a profile (a subclass gives one profile another)."""
        return cfg

    def emitted(self, name):
        return [pl for n, pl in self.events if n == name]

    # ---- ids ------------------------------------------------------------------------
    def test_another_account_s_question(self):
        """Its follow asks first (Nostr with no follow list): asked here, answered there."""
        from unittest import mock

        from fedtail.protocols.base import AskFirst
        with mock.patch.object(self.w.api, "follow", side_effect=AskFirst("follow_list", "-")):
            with self.assertRaises(AskFirst):
                self.m.follow("work~B").result(timeout=T)
        ask, = self.emitted("ask_first")
        self.assertEqual(ask["id"], "work~B")
        with mock.patch.object(self.w, "follow_anew", wraps=lambda i: self.w.follow(i)) as begun, \
                mock.patch.object(self.p, "follow_anew") as main:
            self.m.follow_anew(ask["id"]).result(timeout=T)
        begun.assert_called_once_with("B")
        main.assert_not_called()

    def test_lane_notes_of_every_account(self):
        from unittest import mock
        with mock.patch.object(self.w, "lane_notes", return_value=["x", "y"]), \
                mock.patch.object(self.p, "lane_notes", return_value=["x"]):
            self.assertEqual(self.m.lane_notes(), ["x", "@w@work.example: y"])

    def test_handles_and_ids(self):
        m = self.m
        self.assertEqual(m.handle(None), "@mira@example.test")
        self.assertEqual(m.via("work"), "@w@work.example")
        self.assertEqual(m.post_accounts(), ([("", "@mira@example.test"),
                                              ("work", "@w@work.example")], ""))
        self.assertEqual(m.post_accounts("work~501")[1], "work")
        self.assertEqual(m.post_accounts({"id": "010"})[1], "")
        # a post from another account: its server's limit, not the main one's (08.11)
        from fedtail.core.view import View
        self.w.caps.max_characters = 9000
        view = View(m)
        self.assertEqual(view.post_limit(), self.p.caps.max_characters)
        self.assertEqual(view.post_limit("work"), 9000)
        self.assertEqual(view.post_limit("", "work~501"), self.p.caps.max_characters)
        self.assertEqual(view.post_limit(None, "work~501"), 9000)  # whose post answered
        self.assertEqual(View(self.p).post_limit("work"), self.p.caps.max_characters)
        self.assertEqual(m.split("nope~1"), (self.p, None, "nope~1"))  # not a profile
        self.assertEqual(m.split(None), (self.p, None, None))
        self.assertIsNone(m.wrap("work", None))
        self.assertEqual(m.wrap(None, {"id": "1"}), {"id": "1"})

    def test_full_handle(self):
        class C:
            me = None
        self.assertEqual(full_handle(C()), "")
        C.me = {"acct": "a@b.test"}
        self.assertEqual(full_handle(C()), "@a@b.test")
        C.me = {"username": "a", "url": "https://c.test/@a"}
        self.assertEqual(full_handle(C()), "@a@c.test")
        C.me, C.auth = {"username": "a"}, {"server": "d.test"}
        self.assertEqual(full_handle(C()), "@a@d.test")

    def test_wrap_and_unwrap_round_trip(self):
        m = self.m
        st = {"id": "1", "in_reply_to_id": "0", "in_reply_to_account_id": "A",
              "account": {"id": "B"}, "mentions": [{"id": "C"}],
              "reblog": {"id": "2", "account": {"id": "D"}}}
        w = m.wrap("work", st)
        self.assertEqual((w["id"], w["in_reply_to_id"], w["account"]["id"],
                          w["mentions"][0]["id"], w["reblog"]["id"], w["_profile"]),
                         ("work~1", "work~0", "work~B", "work~C", "work~2", "work"))
        back = m._unwrap("work", w)
        self.assertEqual(back["id"], "1")
        self.assertEqual(back["reblog"]["account"]["id"], "D")
        self.assertNotIn("_via", back)
        self.assertEqual(m._unwrap("work", "x"), "x")
        # a status the other account's store doesn't have: unwrapped from what we hold
        core, tag, own = m.own({"id": "work~999", "account": {"id": "work~Z"}})
        self.assertEqual((core, tag, own["id"], own["account"]["id"]),
                         (self.w, "work", "999", "Z"))

    def test_a_boost_is_read_with_its_post_in_any_account(self):
        """The other account's boost counts read once its post is read — the post's
        id inside the boost stayed prefixed, and the boost unread for good (21.11)."""
        post = status("600", BOB, minute=20, text="the post")
        boost = dict(status("601", NEWS, minute=21), reblog=post)
        self.work.add(post)
        self.work.add(boost, home=True)
        self.w.poll_once()
        self.w.store.mark_read(["600"])
        entry = ("work~601", self.m.wrap("work", self.w.store.get_status("601")))
        self.assertEqual(self.m.unread_ids([entry]), set())

    def test_then_passes_errors_on(self):
        bad = Future()
        bad.set_exception(KeyError("x"))
        with self.assertRaises(KeyError):
            self.m._then(bad, lambda r: r).result(timeout=T)
        with self.assertRaises(ZeroDivisionError):
            self.m._then(done(1), lambda r: r / 0).result(timeout=T)

    # ---- events of the other account ---------------------------------------------------
    def test_events_of_the_other_account(self):
        ev = self.w.events
        self.events.clear()
        ev.emit("lanes_updated", {"home": ["500"], "list:WL": ["501"]})
        self.assertEqual(self.emitted("lanes_updated")[-1],
                         {"home": ["work~500"], "list:work~WL": ["work~501"]})
        ev.emit("status_updated", {"id": "500"})
        self.assertEqual(self.emitted("status_updated")[-1]["id"], "work~500")
        ev.emit("status_deleted", "500")
        self.assertEqual(self.emitted("status_deleted")[-1], "work~500")
        ev.emit("arrived", [("a", "b")])
        self.assertEqual(self.emitted("arrived")[-1], [("work~a", "work~b")])
        ev.emit("thread_grew", "500")
        self.assertEqual(self.emitted("thread_grew")[-1], "work~500")
        ev.emit("notify", [("home", {"id": "500"}),
                           ("activity", {"id": "x", "type": "favourite"}),  # an event
                           ("list:WL", {"id": "501"})])
        self.assertEqual([(lane, st["id"]) for lane, st in self.emitted("notify")[-1]],
                         [("home", "work~500"), ("list:work~WL", "work~501")])
        n = len(self.emitted("notify"))
        ev.emit("notify", [("requests", {"id": "x", "type": "follow_request"})])  # main's only
        self.assertEqual(len(self.emitted("notify")), n)
        for name in ("parents", "subs_changed", "sound"):
            ev.emit(name, {"p": 1})
            self.assertEqual(self.emitted(name)[-1], {"p": 1})
        ev.emit("ready", None)
        self.wait_lists()
        self.assertTrue(self.emitted("lists_changed"))
        ev.emit("error", "boom")
        self.assertEqual(self.emitted("error")[-1], "@w@work.example: boom")
        before = len(self.events)
        ev.emit("me_updated", {})  # stays the other account's
        self.assertEqual(len(self.events), before)
        self.p.events.emit("custom", 1)  # the main account's: as they are
        self.assertEqual(self.emitted("custom"), [1])

    def wait_lists(self):
        """Until the burst's timer has said lists_changed (a slow CI: 4 bursts weren't)."""
        t = self.m._lists_timer
        if t is not None:
            t.join(10)  # its thread ends once it has said it

    def test_lists_changed_of_all_accounts_is_one_redraw(self):
        """Each Core says lists_changed on its own; the window gets one per burst,
        with the lists of every account."""
        self.wait_lists()
        self.events.clear()
        for _ in range(3):
            self.p.events.emit("lists_changed", [])
            self.w.events.emit("lists_changed", [])
        self.wait_lists()
        got = self.emitted("lists_changed")
        self.assertEqual(len(got), 1)
        self.assertEqual({x["id"] for x in got[0]}, {x["id"] for x in self.m.lists})
        self.assertIn("work~WL", {x["id"] for x in got[0]})
        self.p.events.emit("lists_changed", [])  # the next burst is one more
        self.wait_lists()
        self.assertEqual(len(self.emitted("lists_changed")), 2)

    # ---- lanes ---------------------------------------------------------------------
    def test_lists_of_the_other_account_are_lanes(self):
        m = self.m
        self.w._refresh_lists()
        lists = m.lists
        self.assertIn({"id": "work~WL", "title": "Коллеги · @w@work.example"},
                      [{"id": x["id"], "title": x["title"]} for x in lists])
        self.assertIn("list:work~WL", m.lane_by_name)
        self.assertEqual(m.lane_title("list:work~WL"), "Коллеги · @w@work.example")
        self.assertEqual(m.lane_title("list:nope"), "?")
        self.assertEqual(m.lane_title("home"), "Home")  # the sets' word (the config's [lanes.sets])
        self.assertEqual(m._own_lane("list:work~WL"), [(self.w, "work", "list:WL")])
        self.assertEqual(m.lane_entries("list:nope"), [])  # a lane nobody has

    def test_active_lanes_and_older(self):
        m = self.m
        seen = []
        for core, tag in ((self.p, "p"), (self.w, "w")):
            core.set_active_lane = lambda n, t=tag: seen.append((t, n))
            core.set_active_lanes = lambda ns, t=tag: seen.append((t, tuple(ns)))
        m.set_active_lane("home")
        self.assertEqual(seen, [("p", "home"), ("w", "home")])
        seen.clear()
        m.set_active_lane(None)
        self.assertEqual(seen, [("p", None), ("w", None)])
        seen.clear()
        m.set_active_lanes(["home", "list:work~WL"])
        self.assertEqual(sorted(seen), [("p", ("home",)), ("w", ("home", "list:WL"))])
        del self.p.set_active_lane, self.p.set_active_lanes
        del self.w.set_active_lane, self.w.set_active_lanes
        self.assertIsInstance(m.load_older("home").result(timeout=T), int)
        self.w._refresh_lists()
        self.assertIsInstance(m.load_older("list:work~WL").result(timeout=T), int)

    # ---- what cards need -----------------------------------------------------------
    def test_parents_and_replies_of_the_other_account(self):
        m = self.m
        reply = m.store.get_status("work~501")
        self.assertEqual(reply["in_reply_to_id"], "work~500")
        parents = m.parents_for([reply, m.store.get_status("010")])
        self.assertEqual(parents["work~501"]["id"], "work~500")  # by the reply's id
        self.assertIsNone(parents["010"])
        self.assertEqual(m.parent_of(reply)["id"], "work~500")
        self.assertIsNone(m.parent_of(m.store.get_status("010")))
        m.ensure_parents([reply])
        self.work.add(status("503", self.work.me, "500", "N", minute=13, text="мой ответ"),
                      home=True)
        self.w.poll_once()
        mine = m.my_replies([m.store.get_status("work~500")])
        self.assertEqual(list(mine), ["work~500"])
        self.assertTrue(all(x["id"].startswith("work~") for v in mine.values() for x in v))
        self.assertIs(m.cfg, self.p.cfg)  # the rest is the main account's
        self.assertTrue(m.thread("010").result(timeout=T))
        m.check_my_replies([reply])
        self.assertEqual(set(m.short_ids([m.store.get_status("010"), reply])), {"010"})
        self.assertEqual(m.store.read_set(["010", "work~501"]), set())
        m.mark_read(["010", "work~501"])
        self.assertEqual(m.store.read_set(["010", "work~501"]), {"010", "work~501"})
        self.assertTrue(callable(m.store.get_draft))  # the rest: the main store's

    # ---- actions -------------------------------------------------------------------
    def test_actions_go_from_the_account_that_got_the_post(self):
        m = self.m
        st = m.store.get_status("work~500")
        self.assertEqual(m.boost(st).result(timeout=T)["id"], "work~500")
        self.assertTrue(self.work.statuses["500"].get("reblogged"))
        m.bookmark(st, True).result(timeout=T)
        self.assertTrue(self.work.statuses["500"].get("bookmarked"))
        self.assertEqual(m.mute_thread(st).result(timeout=T)["id"], "work~500")
        self.assertIsInstance(m.history(st).result(timeout=T), list)
        self.assertEqual(m.reply_visibility(None), self.p.reply_visibility(None))
        self.assertTrue(m.reply_visibility(st))
        m.subscribe(st).result(timeout=T)
        self.assertTrue(m.subscribed(st))
        m.thread_quiet(st)
        m.unsubscribe(st).result(timeout=T)
        self.assertFalse(m.subscribed(st))

    def test_own_posts_of_the_other_account(self):
        m = self.m
        mine = m.post("мой через work", "public", account="work").result(timeout=T)
        self.assertTrue(mine["id"].startswith("work~"))
        self.assertEqual(self.work.posted[-1][0], "мой через work")
        sid = mine["id"].split("~", 1)[1]
        self.assertEqual(m.source(mine).result(timeout=T)["text"], "мой через work")
        m.edit(mine, "поправил").result(timeout=T)
        self.assertIn("поправил", self.work.statuses[sid]["content"])
        m.delete(mine).result(timeout=T)
        self.assertNotIn(sid, self.work.statuses)

    def test_polls(self):
        m = self.m
        poll = status("502", NEWS, minute=13, text="опрос")
        poll["poll"] = {"id": "P", "options": [{"title": "a", "votes_count": 0},
                                               {"title": "b", "votes_count": 0}],
                        "multiple": False, "expired": False, "voted": False,
                        "votes_count": 0}
        self.work.add(poll, home=True)
        self.w.poll_once()
        st = m.store.get_status("work~502")
        self.assertEqual(m.vote(st, [1]).result(timeout=T)["id"], "work~502")
        self.assertEqual(m.refresh_poll(st).result(timeout=T)["id"], "work~502")

    def test_a_list_takes_its_own_account_s_people(self):
        """The same number on the other server is another person."""
        from unittest import mock
        m, got = self.m, []
        with mock.patch.object(type(m.primary), "set_in_list",
                               lambda c, *a: got.append((c, *a)) or mock.Mock()):
            for lid, who in (("7", "work~12345"), ("work~7", "12345")):
                with self.assertRaises(ValueError):
                    m.set_in_list(lid, who, True).result(timeout=T)
            m.set_in_list("work~7", "work~12345", True)
        self.assertEqual(got, [(self.w, "7", "12345", True)])
        with mock.patch.object(type(m), "lists", [{"id": "7", "title": "a"},
                                                  {"id": "work~8", "title": "b"}]):
            self.assertEqual([x["id"] for x in m.lists_for("work~1")], ["work~8"])
            self.assertEqual([x["id"] for x in m.lists_for("1")], ["7"])

    def test_a_list_is_made_and_changed_on_its_own_account(self):
        from unittest import mock
        m, w = self.m, self.w
        with mock.patch.object(type(m.primary), "_list_add_or_wait") as put:
            x = m.create_list("t", add="work~12345").result(timeout=T)
        put.assert_called_once_with(x["id"].partition("~")[2], "12345")
        self.assertTrue(x["id"].startswith("work~"))
        shown = next(y for y in m.lists if y["id"] == x["id"])
        self.assertEqual(shown["title"], f"t · {m.via('work')}")
        m.update_list(x["id"], shown["title"], True).result(timeout=T)
        own, = (y for y in w.lists if y["id"] == x["id"][5:])
        self.assertEqual((own["title"], own["exclusive"]), ("t", True))
        with mock.patch.object(w.api, "list_accounts", return_value=[{"id": "5"}]):
            page, _n = m.list_people(x["id"]).result(timeout=T)
        self.assertEqual([a["id"] for a in page["accounts"]], ["work~5"])
        with mock.patch.object(type(m.primary), "move_list") as move:
            m.move_list(x["id"], 1)
        move.assert_called_once_with(x["id"][5:], 1)
        m.delete_list(x["id"]).result(timeout=T)
        self.assertNotIn(x["id"], [y["id"] for y in m.lists])

    def test_a_quote_goes_by_its_id_on_the_sending_server(self):
        from unittest import mock
        m, got = self.m, []

        def post(core, *a, **k):
            got.append((core, k.get("quote")))
            fut = Future()
            fut.set_result(status("990", NEWS))
            return fut
        st = m.store.get_status("work~500")
        self.home.remote[st["uri"]] = dict(status("701", NEWS, minute=11), uri=st["uri"])
        with mock.patch.object(type(m.primary), "post", post):
            m.post("see", "public", account="", quote="work~500").result(timeout=T)
            m.post("see", "public", quote="work~500").result(timeout=T)
            m.post("see", "public", account="work", reply_to="work~501",
                   quote="work~500").result(timeout=T)
            m.post("see", "public", account="", quote="010").result(timeout=T)
        self.assertEqual(got, [(self.p, "701"), (self.p, "701"), (self.w, "500"),
                               (self.p, "010")])

    def test_a_circle_is_its_own_account_s(self):
        from unittest import mock
        m, got = self.m, []
        with mock.patch.object(type(m.primary), "post",
                               lambda _c, *a, **k: got.append(k.get("circle")) or mock.Mock()):
            for circle, account in (("5", "work"), ("work~5", "")):
                with self.assertRaises(ValueError):
                    m.post("to friends", "private", account=account,
                           circle=circle).result(timeout=T)
            m.post("to friends", "private", account="", circle="5")
            m.post("to friends", "private", reply_to="work~500", circle="work~5")
        self.assertEqual(got, ["5", "5"])  # each server hears its own id

    def test_another_account_s_post_is_not_redrafted_from_here(self):
        m = self.m
        st = m.store.get_status("work~500")
        with self.assertRaises(ValueError):
            m.redraft(st).result(timeout=T)
        self.assertIsNotNone(m.store.get_status("work~500"))
        self.assertEqual(m.drafts(), [])

    def test_the_rest_of_a_circle_s_chain_keeps_its_circle(self):
        from unittest import mock
        m, given = self.m, []
        other = m.others["work"]
        with mock.patch.object(type(other), "post", lambda _c, *a, **k: given.append(k) or
                               mock.Mock()):
            m.post("one", "private", reply_to="work~500", circle="work~5")
        given[0]["rest_to"]("900", {"text": "two", "visibility": "circle:5"})
        self.assertEqual(m.get_draft("reply:work~900")["visibility"], "circle:work~5")

    def test_a_chain_cut_short_on_another_account(self):
        """Its rest is a draft of this window — under the post's id here."""
        from unittest import mock
        m, real, calls = self.m, FakeApi.post_status, []

        def flaky(api, text, *a, **k):
            calls.append(text)
            if len(calls) == 2:
                raise OSError("tls")
            return real(api, text, *a, **k)
        m.primary.save_draft("new", {"text": "all of it"}, keep=True)
        with mock.patch.object(FakeApi, "post_status", flaky):
            st = m.post("one\n---\ntwo", "public", account="work", draft_key="new").result(
                timeout=T)
        self.assertEqual({k: d["text"] for k, d, _u in m.drafts()},
                         {f"reply:{st['id']}": "two"})
        self.assertTrue(st["id"].startswith("work~"))

    def test_reply_from_another_account_looks_the_post_up(self):
        m = self.m
        theirs = m.store.get_status("work~500")
        # the main account's server finds the post by its address
        self.home.remote[theirs["uri"]] = dict(status("700", NEWS, minute=11),
                                               uri=theirs["uri"])
        st = m.post("ответ с главного", "public", reply_to="work~500", account="",
                    draft_key="reply:work~500").result(timeout=T)
        self.assertEqual(st["id"], st["id"].split("~")[-1])  # the main account's
        self.assertEqual(self.home.posted[-1][2], "700")
        # the same account as the post's: straight there
        m.post("ответ с work", "public", reply_to="work~500", account="work").result(
            timeout=T)
        self.assertEqual(self.work.posted[-1][2], "500")
        # nowhere to be found: said plainly
        lost = dict(m.store.get_status("010"), uri="https://nowhere/1", url="")
        with self.assertRaises(LookupError):
            m.post("x", "public", reply_to=lost, account="work").result(timeout=T)
        # a quote goes the same way
        self.work.remote["https://example.test/statuses/010"] = dict(
            status("800", BOB, minute=10), uri="https://example.test/statuses/010")
        m.post("с цитатой", "public", account="work",
               quote=dict(m.store.get_status("010"),
                          uri="https://example.test/statuses/010")).result(timeout=T)
        self.assertTrue(self.work.posted)

    def test_lookup_tries_the_web_address_and_survives_errors(self):
        m = self.m
        calls = []

        def search(q, kind=None, resolve=True, limit=5):
            calls.append(q)
            if q == "https://u/1":
                raise RuntimeError("server error")
            return {"statuses": [dict(status("900", BOB), uri=q)]}
        self.w.api.search = search
        st = m._lookup({"id": "010", "uri": "https://u/1", "url": "https://w/1"}, self.w,
                       "@w")
        self.assertEqual((st["id"], calls), ("900", ["https://u/1", "https://w/1"]))
        # an id of the target's own store: no search at all
        self.assertEqual(m._lookup("work~500", self.w, "@w")["id"], "500")
        # an id nobody holds, asked on its own account: as it was given
        self.assertEqual(m._lookup("unknown-id", self.p, "@me"), {"id": "unknown-id"})

    def test_act_as(self):
        m = self.m
        st = m.store.get_status("work~500")
        self.assertEqual(m.act_accounts(st), [(None, "@mira@example.test")])
        self.assertEqual(m.act_accounts(m.store.get_status("010")),
                         [("work", "@w@work.example")])
        self.home.remote[st["uri"]] = dict(status("701", NEWS, minute=11), uri=st["uri"])
        got = m.act_as(st, None, "fav").result(timeout=T)
        self.assertEqual(got["id"], "701")
        self.assertTrue(self.home.statuses["701"]["favourited"])
        m.act_as(st, None, "boost").result(timeout=T)
        self.assertTrue(self.home.statuses["701"]["reblogged"])
        self.assertEqual(m.act_as(st, None, "find").result(timeout=T)["id"], "701")

    # ---- people ---------------------------------------------------------------------
    def test_zaps_through_their_account(self):
        """A zap and the sums offered are the account's that has the person or post —
        not the main one's (a Nostr account beside a Mastodon one)."""
        from unittest import mock
        m = self.m
        with mock.patch.object(self.w, "zap_account") as zap, \
                mock.patch.object(self.p, "zap_account") as main_zap:
            m.zap_account("work~N", 100)
        zap.assert_called_once_with("N", 100)
        main_zap.assert_not_called()
        st = m.wrap_status("work", {"id": "500", "account": {"id": "N"}}) \
            if hasattr(m, "wrap_status") else {"id": "work~500"}
        with mock.patch.object(self.w, "zap_amounts", return_value=[21]) as amounts, \
                mock.patch.object(self.p, "zap_amounts", return_value=[]):
            self.assertEqual(m.zap_amounts(st), [21])
        amounts.assert_called_once()

    def test_people_through_their_account(self):
        m = self.m
        self.assertEqual(m.account("work~B").result(timeout=T)["id"], "work~B")
        self.assertEqual(m.account("B").result(timeout=T)["id"], "B")
        m.follow("work~N").result(timeout=T)
        self.assertIn("N", self.work.following)
        m.mute("work~N").result(timeout=T)
        self.assertIn("N", self.work.muted)
        m.mute("work~N", duration=60, notifications=False).result(timeout=T)
        self.assertEqual(self.work.mute_terms["N"], {"duration": 60, "notifications": False})
        m.block("work~N").result(timeout=T)
        self.assertIn("N", self.work.blocked)
        page = m.account_statuses("work~N").result(timeout=T)
        self.assertTrue(all(s["id"].startswith("work~") for s in page))
        m.account_statuses("work~N", "work~500").result(timeout=T)
        media = m.account_statuses("work~N", show="media").result(timeout=T)
        self.assertTrue(all(s["media_attachments"] for s in media))
        m.hide_post("work~500").result(timeout=T)  # the work account's filter, its id
        hid = [f for f in self.work.filters.values() if f["title"] == self.w.HIDDEN_POSTS]
        self.assertEqual([x["status_id"] for x in hid[0]["statuses"]], ["500"])
        self.assertIn("500", self.w.hidden_posts)
        self.assertTrue(m.unhide_post({"id": "work~500"}).result(timeout=T))
        m.hide_post("010").result(timeout=T)  # my own account's
        self.assertIn("010", self.p.hidden_posts)
        self.assertIsInstance(m.familiar("work~N").result(timeout=T), list)
        m.endorse("work~N").result(timeout=T)
        m.remove_follower("work~N").result(timeout=T)
        self.assertEqual(m.followed_among([]).result(timeout=T), [])
        among = m.followed_among([{"id": "work~N", "acct": "news"}]).result(timeout=T)
        self.assertTrue(all(a["id"].startswith("work~") for a in among))
        self.w._refresh_lists()
        self.assertEqual(m.lists_of("work~B"), {"work~WL"})
        m.set_in_list("work~WL", "work~N", True).result(timeout=T)
        self.assertIn("N", self.work.lists["WL"]["members"])

    def test_follow_settings_go_through_their_account(self):
        """A profile's buttons on someone the other account follows: "without their
        boosts", the bell, the languages, the note — sent with the prefixed id to the
        main account's server, which said 404 (18.12: "works now and then")."""
        m = self.m
        m.follow("work~N").result(timeout=T)
        m.follow_options("work~N", reblogs=False).result(timeout=T)
        self.assertFalse(self.work.follow_opts["N"]["showing_reblogs"])
        self.assertNotIn("work~N", self.home.follow_opts)
        m.follow_options("work~N", languages=["ru"]).result(timeout=T)
        self.assertEqual(self.work.follow_opts["N"]["languages"], ["ru"])
        self.assertIsNotNone(m.relation_known("work~N"))
        m.notify_posts("work~N", True).result(timeout=T)
        self.assertTrue(self.work.bells["N"])
        m.set_note("work~N", "колега").result(timeout=T)
        self.assertIn("колега", self.work.notes["N"])
        self.assertIsNone(m.followed_since("work~Z"))
        self.assertTrue(m.followed_since("work~N"))  # followed through fedtail just now
        m.hide_from_home("work~N").result(timeout=T)
        self.assertIn("N", self.w.hidden_home())
        self.assertIn("work~N", m.hidden_home())
        m.watch_replies("work~N").result(timeout=T)
        self.assertIn("N", self.w.reply_watched())
        self.assertIn("work~N", m.reply_watched())
        self.work.featured["N"] = {"tags": [{"name": "linux"}], "people": [dict(BOB)]}
        feat = m.featured("work~N").result(timeout=T)
        self.assertEqual([a["id"] for a in feat["people"]], ["work~B"])
        self.assertEqual(feat["tags"], [{"name": "linux"}])
        self.work.statuses["500"]["pinned"] = True
        pins = m.pinned("work~" + self.work.statuses["500"]["account"]["id"]).result(
            timeout=T)
        self.assertEqual([s["id"] for s in pins], ["work~500"])
        res, _nxt = m.people("work~N", "following").result(timeout=T)
        self.assertTrue(all(a["id"].startswith("work~") for a in res["accounts"]))
        self.assertIsInstance(m.collections_of("work~N").result(timeout=T), list)
        self.assertIsInstance(m.in_collections("work~N").result(timeout=T), list)
        # the main account's people stay as they were
        m.follow("B").result(timeout=T)
        m.follow_options("B", reblogs=False).result(timeout=T)
        self.assertFalse(self.home.follow_opts["B"]["showing_reblogs"])

    def test_wrap_any(self):
        m = self.m
        self.assertEqual(m._wrap_any("work", [{"id": "1", "content": "x"}, 3])[0]["id"],
                         "work~1")
        self.assertEqual(m._wrap_any("work", {"id": "1", "acct": "a"})["id"], "work~1")
        self.assertEqual(m._wrap_any("work", 5), 5)

    def test_reactions_and_quotes(self):
        m = self.m
        self.work.reactions["500"] = {"favourited_by": [dict(BOB)], "reblogged_by": []}
        st = m.store.get_status("work~500")
        res, _nxt = m.who_reacted(st, "favourited_by").result(timeout=T)
        self.assertEqual([a["id"] for a in res["accounts"]], ["work~B"])
        self.assertTrue(all(k.startswith("work~") for k in res["relations"]))
        mine = m.who_reacted(m.store.get_status("010"), "favourited_by").result(timeout=T)
        self.assertEqual(mine[0]["accounts"], [])
        res, _n = m.who_reacted_from_origin(st, "favourited_by", ["work~B"]).result(
            timeout=T)
        self.assertIn("accounts", res)
        quote = status("600", BOB, minute=14, text="цитата")
        self.work.add(quote)
        self.work.quotes["500"] = [quote]
        quotes, _n = m.quotes_of(st).result(timeout=T)
        self.assertEqual([q["id"] for q in quotes], ["work~600"])
        m.revoke_quote(st, quotes[0]).result(timeout=T)

    # ---- the family ------------------------------------------------------------------
    def test_poll_state_over_every_account(self):
        """Busy while any account is starting or in a round (the curtain's opossum
        swings in the merged window too); failing as the worst; ok_at the stalest; the
        poll_state events of the other account reach the window."""
        m = self.m
        self.assertFalse(m.poll_state()["busy"])  # both polled once in setUp
        self.events.clear()
        self.w._polling = True
        self.w.emit("poll_state", True)
        self.assertTrue(m.poll_state()["busy"])
        self.assertIn(("poll_state", True), self.events)
        self.w._polling = False
        self.p._last_poll_ok, self.w._last_poll_ok = 2000.0, 1000.0
        self.p._fails_in_row, self.w._fails_in_row = 0, 3
        self.assertEqual(m.poll_state(), {"busy": False, "ok_at": 1000.0, "failing": 3})
        # one that never had a good round, or can't say, doesn't hide the others' time
        self.w._last_poll_ok = None
        self.w.poll_state = lambda: (_ for _ in ()).throw(AttributeError("old core"))
        self.assertEqual(m.poll_state(), {"busy": False, "ok_at": 2000.0, "failing": 0})
        from fedtail.core.view import View
        from fedtail.frontends.common import sidebar
        self.p._starting = True  # the main one starting: the View says busy
        self.assertTrue(sidebar.polling(View(m)))

    def test_connect_poll_shutdown_reach_every_account(self):
        m = self.m
        seen = []
        for core, t in ((self.p, "p"), (self.w, "w")):
            core.poll_now = lambda t=t: seen.append(("poll", t))
            core.start_polling = lambda t=t: seen.append(("start", t))
        m.poll_now()
        self.assertEqual(seen, [("poll", "p"), ("poll", "w")])
        seen.clear()
        m.connect().result(timeout=T)
        for _ in range(100):
            if ("start", "w") in seen:
                break
            import time
            time.sleep(0.02)
        self.assertIn(("start", "w"), seen)  # the other one polls once connected
        m.start_polling()
        self.assertIn(("start", "p"), seen)
        # one that can't connect stays quiet (a warning, nothing else)
        bad = Future()
        bad.set_exception(OSError("down"))
        self.w.connect = lambda: bad
        m.connect().result(timeout=T)
        closed = []
        self.p.shutdown = lambda: closed.append("p")
        self.w.shutdown = lambda: closed.append("w")
        m.shutdown()
        self.assertEqual(closed, ["w", "p"])
        self.assertTrue(self.w.logged_in)
        from unittest import mock
        self.w.connect = lambda: self.fail("connected an account not logged in")
        with mock.patch.object(type(self.w), "logged_in", new_callable=mock.PropertyMock,
                               return_value=False):
            self.p.connect = lambda: done(None)
            m.connect().result(timeout=T)  # one not logged in isn't connected at all

    def test_followed_tags_are_every_accounts(self):
        """"Tags you follow" (g in the terminal) lists the other account's too (10.11),
        each once; "unfollow" takes it out of every account that follows it."""
        self.home.followed_tags.update({"linux"})
        self.work.followed_tags.update({"linux", "georgia"})
        names = [getattr(t, "name", None) or t["name"]
                 for t in self.m.followed_tags().result(timeout=T)]
        self.assertEqual(names, ["linux", "georgia"])
        from fedtail.core.view import View
        from fedtail.frontends.common.places import Places
        page = Places(View(self.m)).page("tags", None, None, None)
        self.assertEqual([r.key for r in page.rows], ["linux", "georgia"])
        self.w.followed_tags().result(timeout=T)
        self.w._followed_tag_names = {"linux", "georgia"}
        self.p._followed_tag_names = {"linux"}
        self.assertTrue(self.m.tag_followed("Georgia"))
        self.assertTrue(self.m.tag_info("georgia").result(timeout=T)["following"])
        self.m.follow_tag("georgia", False).result(timeout=T)
        for _ in range(100):
            if "georgia" not in self.work.followed_tags:
                break
            import time
            time.sleep(0.02)
        self.assertNotIn("georgia", self.work.followed_tags)
        self.assertEqual(self.home.followed_tags, {"linux"})
        # the other account down: the main one's tags still come
        bad = Future()
        bad.set_exception(OSError("down"))
        self.w.followed_tags = lambda: bad
        self.assertEqual(len(self.m.followed_tags().result(timeout=T)), 1)

    # ---- the web page (and the phone, through it) -----------------------------------
    @unittest.skipUnless(importlib.util.find_spec("textual"), "Textual is not installed")
    def test_the_terminal_acts_as_the_other_account_too(self):
        """The terminal's ⋯ menu left "As…" out ("one account a terminal"), though it
        merges accounts as the windows do (23.11): the item is there, and does it."""
        from fedtail.frontends.tui.app import FedtailApp
        app = FedtailApp(self.m)
        st = self.m.store.get_status("work~500")
        entry = app.core.entry(st)
        def every(rows):  # the menu and its submenus (Author ▸, Thread ▸, More ▸)
            for row in rows:
                if row != "-":
                    yield row[1]
                    if getattr(row[1], "kind", "") == "submenu":
                        yield from every(app.menu_rows(row[1].data))
        items = [it for it in every(app.post_menu_items(entry))
                 if getattr(it, "kind", "") == "act_as"]
        self.assertEqual(len(items), 1)
        by_action = {action: (e, tag, action) for _l, e, tag, action in items[0].data}
        self.assertEqual(set(by_action), {"fav", "boost", "reply"})
        said, composed = [], []
        app.notify = lambda text, **_kw: said.append(text)
        app.later = lambda fut, ok=None, fail=None: ok(fut.result(timeout=T))
        app.host.compose = lambda reply_to=None, **_kw: composed.append(reply_to)
        self.home.remote[st["uri"]] = dict(status("701", NEWS, minute=11), uri=st["uri"])
        app.act_as(*by_action["fav"])
        self.assertTrue(self.home.statuses["701"]["favourited"])
        self.assertIn("@mira", said[-1])
        app.act_as(*by_action["reply"])
        self.assertEqual(composed[-1].id, "701")

    def test_one_account_alone_has_nobody_to_act_as(self):
        from fedtail.core.view import View
        from fedtail.frontends.common import actions
        self.assertIsNone(actions.act_as_of(View(self.p), self.p.cfg))
        self.assertIsNotNone(actions.act_as_of(View(self.m), self.m.cfg))
        off = {**self.m.cfg, "ui": {**self.m.cfg["ui"], "act_as": False}}
        self.assertIsNone(actions.act_as_of(View(self.m), off))

    def test_web_act_as_from_the_menu(self):
        """A post's ⋯ on the page offers ★ ♻ ↩ from the other account, as the windows'
        menu does; the other account's ids ("work~500") are ids there too."""
        from fedtail.core.view import View
        from fedtail.frontends.web.server import Web
        web = Web(View(self.m), None)
        st = self.m.store.get_status("work~500")
        menu = web.post_menu("work~500")
        acts = [i for i in menu["items"] if i["kind"] == "act_as"]
        self.assertEqual(len(acts), 1)
        choices = acts[0]["choices"]
        self.assertEqual({c["action"] for c in choices}, {"fav", "boost", "reply"})
        self.assertEqual({c["tag"] for c in choices}, {""})  # the main account
        self.home.remote[st["uri"]] = dict(status("701", NEWS, minute=11), uri=st["uri"])
        got = web.act_as("work~500", "", "fav")
        self.assertIn("@mira", got["message"])
        self.assertTrue(self.home.statuses["701"]["favourited"])
        got = web.act_as("work~500", "", "reply")
        self.assertEqual(got["compose"]["reply_to"], "701")
        self.assertEqual(got["post"]["sid"], "701")
        with self.assertRaises(ValueError):
            web.act_as("work~500", "", "delete")
        # one account alone: no such item, no such act
        alone = Web(View(self.p), None)
        self.assertFalse([i for i in alone.post_menu("010")["items"] if i["kind"] == "act_as"])

    def test_gtk_offers_act_as_too(self):
        """GTK's ⋯ menu had no "From another account" (21.11): its card asks the same
        common/actions with the merged view's accounts, as Qt and the page do."""
        try:
            from fedtail.frontends.gtk import card as cards
        except (ImportError, ValueError):
            self.skipTest("no GTK 4 here")
        from types import SimpleNamespace as NS

        from fedtail.core.view import View
        from fedtail.frontends.common import actions
        view = View(self.m)
        self.assertIsNotNone(actions.act_as_of(view, self.m.cfg))  # the one rule (23.11)
        self.assertIsNone(actions.act_as_of(View(self.p), self.p.cfg))
        ctx = NS(cfg=self.m.cfg, me_id="ME", supports=lambda _w: True, subscribed=None,
                 thread_quiet=None, in_thread=False, view=view)
        actx = cards.Card._actx(NS(ctx=ctx, _can_quote=lambda: False))
        post = view.by_id("work~500")
        acts = [i for i in actions.menu(post, actx) if i.kind == "act_as"]
        self.assertEqual(len(acts), 1)
        self.assertEqual({a for _l, _e, _t, a in acts[0].data}, {"fav", "boost", "reply"})

    def test_web_reply_starts_from_the_account_that_got_it(self):
        """The editor's "From" of a reply (the page's, the phone's): the account the post
        came by; a new post — the main one; one account alone — nothing to choose."""
        from fedtail.core.view import View
        from fedtail.frontends.web.server import Web
        web = Web(View(self.m), None)
        self.assertEqual(web.draft_start(reply_to="work~501")["account"], "work")
        self.assertEqual(web.draft_start(reply_to="010")["account"], "")
        self.assertEqual(web.draft_start()["account"], "")
        self.assertIsNone(Web(View(self.p), None).draft_start(reply_to="010")["account"])


if __name__ == "__main__":
    unittest.main()

class MergedOtherPresetTest(MergedRoutingTest):
    """The other profile's own lane set is not the window's: its lanes follow the main
    one's, so "My posts" and "To me" (and the rest) merge all the same (tester 107)."""

    def cfg_for(self, name, cfg):
        import copy
        if name == "work":
            cfg = copy.deepcopy(cfg)
            cfg["lanes"]["preset"] = "tusky"
        return cfg

    def test_lanes_of_every_account_merge(self):
        self.assertEqual([x.name for x in self.w.lanes if not x.name.startswith("list:")],
                         [x.name for x in self.p.lanes])
        self.work.add(status("600", self.work.me, minute=20, text="my work post"))
        self.work.add(status("601", BOB, "600", "W", minute=21, text="reply to w"),
                      mention=True)
        self.home.add(status("602", ME, minute=22, text="my home post"))
        for core in (self.p, self.w):
            core.poll_once()
        m = self.m
        self.assertEqual({st["id"] for _i, st in m.lane_entries("my_posts")},
                         {"602", "work~600"})
        self.assertEqual([st["id"] for _i, st in m.lane_entries("to_me")], ["work~601"])
        self.assertEqual([st["id"] for _i, st in m.lane_entries("commented")], ["work~601"])
