"""Words typed are never lost to other words: a chain cut short, a draft in the way of a
redraft or a private message, a post taken off its schedule — in the core, the shared
rules and the page (the windows' own: tests/test_qt_friendica.py,
tests/test_gtk_emoji_drafts.py)."""

import threading
import time
import types
import unittest
from unittest import mock

from fedtail.core.model import looks_sent
from fedtail.core.view import View
from fedtail.core.writing import MaybeSent
from fedtail.frontends.common import compose, split
from fedtail.model import Redraft

from . import test_core
from .fakes import BOB, FakeApi, status


class DraftsKeptTest(test_core.TmpDir):
    make = test_core.CoreTest.make

    def setUp(self):
        super().setUp()
        self.core, self.w = self.make()
        self.core.connect().result()
        self.view = View(self.core)

    def aside(self):
        """The texts set aside in Drafts."""
        return [d["text"] for k, d, _u in self.core.drafts() if k.startswith("new:")]

    def test_the_rest_of_a_chain_cut_short_is_a_draft(self):
        import requests
        real, calls = FakeApi.post_status, []

        def flaky(api, text, *a, **k):
            calls.append(text)
            if len(calls) == 2:
                raise requests.ConnectionError("gone")
            return real(api, text, *a, **k)
        self.core.cfg["post"]["drafts_autosave"] = False  # kept all the same
        self.core.save_draft("new", {"text": "all of it"}, keep=True)
        with mock.patch.object(FakeApi, "post_status", flaky):
            st = self.core.post("one\n---\ntwo\n---\nthree", "unlisted", None, "careful",
                                draft_key="new").result()
        self.assertIsNone(self.core.get_draft("new"))
        d = self.core.get_draft(f"reply:{st['id']}")
        self.assertEqual((d["text"], d["cw"], d["visibility"]),
                         ("two\n---\nthree", "careful", "unlisted"))

    def test_a_picture_alone_is_not_the_post_before_it(self):
        """No words to compare: the last post, whatever it said, was taken for it."""
        now = time.time()
        made = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
        st = dict(status("1", BOB), created_at=made)
        self.assertFalse(looks_sent(dict(st, content="<p>hello</p>"), "", None, now, media=1))
        bare = dict(st, content="")
        self.assertFalse(looks_sent(bare, "", None, now, media=1))
        self.assertTrue(looks_sent(dict(bare, media_attachments=[{"id": "m"}]), "", None, now,
                                   media=1))

    def test_a_like_post_sent_a_minute_ago_is_not_this_one(self):
        self.core.post("the very same words here", "unlisted").result()
        self.w.send_timeouts, self.w.send_lands = 1, False
        with self.assertRaises(MaybeSent):  # (another warning: another post)
            self.core.post("the very same words here", "unlisted", None, "cw").result()
        self.w.send_timeouts, self.w.send_lands = 1, True  # made, the answer lost: found
        self.core.post("quite other words this time", "unlisted").result()

    def test_set_aside_keeps_every_one(self):
        c = self.core
        for text in ("a", "b", "c"):
            c.save_draft("reply:1", {"text": text}, keep=True)
            self.assertTrue(c.set_aside("reply:1"))
            self.assertIsNone(c.get_draft("reply:1"))
        self.assertEqual(sorted(self.aside()), ["a", "b", "c"])
        self.assertIsNone(c.set_aside("reply:1"))  # nothing there
        self.assertIsNone(c.set_aside(data={"text": "  "}))

    def test_a_redraft_takes_no_draft_s_place(self):
        self.core.save_draft("new", {"text": "unfinished", "poll": {"options": ["x", "y"]}},
                             keep=True)
        self.core.cfg["post"]["drafts_autosave"] = False
        d = Redraft(text="deleted post", warning="w", visibility="direct", language="en",
                    reply_to=None, media=0)
        self.assertEqual(compose.redraft_kept(self.view, d), "new")
        s = compose.start(self.view, "new")
        self.assertEqual((s.text, s.cw, s.visibility, s.poll),
                         ("deleted post", "w", "direct", None))
        self.assertEqual(self.aside(), ["unfinished"])

    def test_the_line_s_words_put_by(self):
        def put(target, text):
            return split.line_put_by(self.view, target, text, "", "public", None)
        self.view.save_draft("new", {"text": "half", split.LINE: True})
        put(None, "half a post")
        self.assertEqual(self.aside(), ["half a post"])
        self.assertIsNone(self.core.get_draft("new"))  # the line's own copy went with it
        target = types.SimpleNamespace(id="5")
        self.assertEqual(put(target, "an answer"), "reply:5")  # waits under its post
        self.view.save_draft("reply:5", {"text": "the editor's"})
        put(target, "another answer")
        self.assertEqual(self.core.get_draft("reply:5")["text"], "the editor's")
        self.assertIn("another answer", self.aside())

    # ---- post.scheduled_to_draft
    def later(self, **params):
        self.w.scheduled = [{"id": "s1", "scheduled_at": "2099-01-01T00:00:00Z",
                             "params": {"text": "later", **params}}]

    def test_a_scheduled_post_comes_back_whole(self):
        self.core.save_draft("new", {"text": "in the way"}, keep=True)
        self.later(visibility="private", spoiler_text="cw", language="de",
                   poll={"options": ["a", "b"], "expires_in": "3600", "multiple": True})
        got = self.view.scheduled_to_draft("s1").result()
        self.assertEqual((got["key"], got["text"], got["thread"]), ("new", "later", None))
        self.assertEqual(self.core.get_draft("new")["text"], "in the way")  # not touched yet
        self.view.take_draft(got["kept"], got["key"])
        s = compose.start(self.view, "new")
        self.assertEqual((s.text, s.cw, s.visibility, s.language),
                         ("later", "cw", "followers", "de"))
        self.assertEqual(s.poll, {"options": ["a", "b"], "expires_in": 3600, "multiple": True})
        self.assertEqual((self.w.scheduled, self.aside()), ([], ["in the way"]))

    def test_a_scheduled_reply_and_one_with_pictures(self):
        self.later(in_reply_to_id=5, visibility="direct")
        got = self.view.scheduled_to_draft("s1").result()
        self.assertEqual((got["key"], got["thread"]), ("reply:5", "5"))
        self.later()
        self.w.scheduled[0]["media_attachments"] = [{"id": "m"}]
        self.assertEqual(self.view.scheduled_to_draft("s1").result(), {"media": 1})
        self.assertEqual(len(self.w.scheduled), 1)  # untouched
        self.assertIsNone(self.view.scheduled_to_draft("nope").result())

    def test_a_scheduled_post_that_would_not_come_off(self):
        self.later()
        with mock.patch.object(FakeApi, "cancel_scheduled", side_effect=OSError("down")), \
                self.assertRaises(OSError):
            self.view.scheduled_to_draft("s1").result()
        self.assertEqual(self.core.drafts(), [])  # it still goes out: no second one

    def test_taken_off_but_the_answer_lost(self):
        """The server did it, or can't be asked: the draft is the only copy, it stays."""
        real = FakeApi.cancel_scheduled

        def lost(api, sid):
            real(api, sid)
            raise OSError("no answer")
        self.later()
        with mock.patch.object(FakeApi, "cancel_scheduled", lost):
            kept = self.view.scheduled_to_draft("s1").result()["kept"]
        self.assertEqual(self.core.get_draft(kept)["text"], "later")
        self.core.delete_draft(kept)
        self.later()
        asked = [list(self.w.scheduled), OSError("down")]
        with mock.patch.object(FakeApi, "cancel_scheduled", side_effect=OSError("down")), \
                mock.patch.object(FakeApi, "scheduled", side_effect=asked), \
                self.assertRaises(OSError):
            self.view.scheduled_to_draft("s1").result()
        self.assertEqual(self.aside(), ["later"])

    def test_the_place_s_button(self):
        from fedtail.frontends.common.places import Places
        self.core.cfg["post"]["scheduled_to_draft"] = True
        p = Places(self.view)

        def act():
            return p._a_scheduled_edit("s1", None, False, None)
        self.later()
        self.assertEqual(act().compose, {"text": "later", "draft": True})
        self.later(in_reply_to_id="5")
        self.assertEqual(act().open, {"thread": "5"})
        self.later(media_ids=["m"])
        self.assertTrue(act().error)
        self.assertTrue(self.w.scheduled)

    # ---- a post on its way, and another begun under the same draft
    def held(self, fail=None):
        """post_status that waits for go; → (the patch, started, go)."""
        real, started, go = FakeApi.post_status, threading.Event(), threading.Event()

        def slow(api, *a, **k):
            started.set()
            go.wait(5)
            if fail:
                raise fail
            return real(api, *a, **k)
        self.addCleanup(go.set)
        return mock.patch.object(FakeApi, "post_status", slow), started, go

    def test_a_post_on_its_way_spares_the_next_one(self):
        c = self.core
        patch, started, go = self.held()
        c.save_draft("new", {"text": "going out"}, keep=True)
        with patch:
            fut = c.post("going out", "public", draft_key="new")
            self.assertTrue(started.wait(5))
            self.assertEqual((c.get_draft("new"), c.drafts(), c.drafts_waiting()), (None, [], 0))
            self.assertIsNone(c.set_aside("new"))  # nothing of anybody's there
            c.save_draft("new", {"text": "precious"}, keep=True)
            go.set()
            fut.settled.result()
        self.assertEqual([d["text"] for _k, d, _u in c.drafts()], ["precious"])

    def test_a_post_that_failed_has_its_draft_back(self):
        from fedtail.core.proto import Error
        c = self.core
        for other in (None, "another"):
            patch, started, go = self.held(Error(422, "no"))
            c.save_draft("new", {"text": "refused"}, keep=True)
            with patch:
                fut = c.post("refused", "public", draft_key="new")
                started.wait(5)
                if other:
                    c.save_draft("new", {"text": other}, keep=True)
                go.set()
                self.assertTrue(fut.exception())
            texts = sorted(d["text"] for _k, d, _u in c.drafts())
            self.assertEqual(texts, sorted(filter(None, [other, "refused"])))
            self.assertEqual((c.get_draft("new") or {}).get("text"), other)
            at = fut.exception().draft_key  # where it waits: its editor takes it back
            self.assertEqual(c.get_draft(at)["text"], "refused")
            self.assertEqual(c.take_back(at, "new"), at if other else "new")
            for k, _d, _u in c.drafts():
                c.delete_draft(k)

    def test_the_rest_of_a_chain_goes_under_the_key_it_had(self):
        """Its answer lost, the part may be out: sent from the draft, the server knows it."""
        import requests
        real, keys = FakeApi.post_status, []

        def flaky(api, text, *a, **k):
            keys.append(k["idempotency_key"])
            if len(keys) == 2:
                raise requests.ReadTimeout("no answer")
            return real(api, text, *a, **k)
        with mock.patch.object(FakeApi, "post_status", flaky):
            st = self.core.post("one\n---\ntwo words here", "unlisted").result()
            key = f"reply:{st['id']}"
            d = self.core.get_draft(key)
            self.core.post(d["text"], d["visibility"], st["id"], d["cw"], draft_key=key).result()
        self.assertEqual(keys[1], keys[2])

    def test_any_failure_of_a_part_keeps_the_rest(self):
        real, calls = FakeApi.post_status, []

        def odd(api, text, *a, **k):
            calls.append(text)
            if len(calls) == 2:
                raise OSError("tls")
            return real(api, text, *a, **k)
        with mock.patch.object(FakeApi, "post_status", odd):
            st = self.core.post("one\n---\ntwo", "unlisted").result()
        self.assertEqual(self.core.get_draft(f"reply:{st['id']}")["text"], "two")

    def test_a_short_text_is_not_a_picture_s_post(self):
        now = time.time()
        made = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
        st = dict(status("1", BOB), created_at=made, content="", media_attachments=[{"id": "m"}])
        self.assertFalse(looks_sent(st, "ok", None, now, media=0))

    def test_a_redraft_is_kept_before_the_post_goes(self):
        from .fakes import ME
        mine = status("9", ME, text="dear words")
        self.w.add(mine)
        self.core.store.put_statuses([mine])

        def gone(_api, _sid):
            self.assertEqual(self.aside(), ["dear words"])  # already
            raise OSError("no answer")
        with mock.patch.object(FakeApi, "delete_status", gone), self.assertRaises(OSError):
            self.core.redraft(mine).result()
        self.assertEqual(self.aside(), ["dear words"])  # it may be deleted: kept

    def test_an_autosave_can_t_come_in_between(self):
        """Dropping a sent post's late copy looks and drops in one go."""
        c, real = self.core, self.core.store.get_draft
        c.save_draft("new", {"text": "A"}, keep=True)
        flight = c.send_begins("new")
        writer = threading.Thread(target=c.save_draft, args=("new", {"text": "B"}, True))

        def looked(key):
            got = real(key)
            if key == "new" and not writer.ident:
                writer.start()
                writer.join(0.2)  # it waits for its turn
            return got
        with mock.patch.object(c.store, "get_draft", looked):
            c.send_ends(flight)
            writer.join(5)
        self.assertEqual(c.get_draft("new")["text"], "B")

    def test_another_post_is_not_taken_for_this_one(self):
        now = time.time()
        made = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))

        def like(text, html, **k):
            return looks_sent(dict(status("1", BOB), created_at=made,
                                   content=f"<p>{html}</p>"), text, None, now, **k)
        for text, html in (("yes", "Yesterday was fine"), ("ok", "a nice book"),
                           ("Thank you", "thank you all for coming"), ("👍", "🎉"),
                           ("https://a.example/one", "https://a.example/two"),
                           ("one two three four", "one two three four five six seven")):
            self.assertFalse(like(text, html), text)
        for text, html in (("yes", "yes"), ("👍", "👍"), ("**Thank** you!", "<b>Thank</b> you!"),
                           ("https://a.example/one", "https://a.example/one"),
                           ("@bob see https://a.example/x now please ok",
                            "@bob see a.example/x now please ok")):
            self.assertTrue(like(text, html), text)
        self.assertFalse(like("same words", "same words", cw="careful"))

    def test_a_refused_redraft_leaves_no_copy_and_the_poll_comes(self):
        from fedtail.core.proto import Error

        from .fakes import ME
        mine = dict(status("9", ME, text="which?"), poll={
            "options": [{"title": "red"}, {"title": "blue"}], "multiple": True,
            "expires_at": None})
        self.w.add(mine)
        with mock.patch.object(FakeApi, "delete_status", side_effect=Error(403, "no")), \
                self.assertRaises(Error):
            self.core.redraft(mine).result()
        self.assertEqual(self.core.drafts(), [])
        kept = self.core.redraft(mine).result()["kept"]
        self.assertEqual(self.core.get_draft(kept)["poll"],
                         {"options": ["red", "blue"], "expires_in": 86400, "multiple": True})

    def test_drafts_offered_while_something_is_set_aside(self):
        from fedtail.frontends.common.places import Places
        self.core.cfg["post"]["drafts_place"] = False
        there = lambda: "drafts" in [n for n, _t in Places(self.view).menu()]  # noqa: E731
        self.assertFalse(there())
        self.core.set_aside(data={"text": "aside"})
        self.assertTrue(there())
        self.assertEqual(self.core.drafts_waiting(), 1)

    def test_a_scheduled_post_out_already(self):
        from fedtail.core.proto import Error
        self.later()
        with mock.patch.object(FakeApi, "cancel_scheduled", side_effect=Error(404, "gone")), \
                self.assertRaises(ValueError):  # said: it may be out
            self.view.scheduled_to_draft("s1").result()
        self.assertEqual(self.aside(), ["later"])

    def test_the_line_s_failed_words(self):
        from fedtail.core.proto import Error

        def failed(key, same, target=None):
            self.core.save_draft(key, {"text": "failed", split.LINE: True}, keep=True)
            err = Error(422, "no")
            self.core.send_ends(self.core.send_begins(key), err)
            return split.line_failed(self.view, target, err, same)
        self.assertEqual(failed("new", True), ("new", False))
        self.assertEqual(failed("new", False), (None, True))  # another begun: not in its way
        self.assertIsNone(self.core.get_draft("new"))
        self.assertEqual(self.aside(), ["failed"])
        post = types.SimpleNamespace(id="5")
        # an editor may be open on that answer, nothing kept yet: not put in its way
        self.assertEqual(failed("reply:5", False, post), (None, True))
        self.assertIsNone(self.core.get_draft("reply:5"))
        at = next(k for k, d, _u in self.core.drafts() if d.get("from") == "reply:5")
        self.assertEqual(self.core.draft_home(at), "reply:5")  # opened: an answer still
        self.assertEqual(self.core.unshelve_draft(at), "reply:5")
        self.assertNotIn("from", self.core.get_draft("reply:5"))

    def test_killed_on_the_way_an_answer_stays_one(self):
        from fedtail.core.app import Core
        c = self.core
        c.save_draft("reply:7", {"text": "an answer"}, keep=True)
        c.save_draft("quote:8", {"text": "words"}, keep=True)
        c.send_begins("reply:7")
        c.send_begins("quote:8")
        c.save_draft("quote:8", {"text": "newer"}, keep=True)
        again = Core(c.cfg, c.paths)
        self.addCleanup(again.shutdown)
        got = {k: d["text"] for k, d, _u in again.drafts()}
        self.assertEqual(got.pop("reply:7"), "an answer")
        self.assertEqual(got.pop("quote:8"), "newer")
        self.assertEqual(list(got.values()), ["words"])

    def test_the_same_words_kept_a_moment_late(self):
        c = self.core
        c.save_draft("new", {"text": "hello", "cw": ""}, keep=True)
        flight = c.send_begins("new")
        c.save_draft("new", {"text": "hello ", "cw": "", "poll": None, "sensitive": False},
                     keep=True)
        c.send_ends(flight)
        self.assertEqual(c.drafts(), [])

    def page(self):
        from fedtail.frontends.web.server import Web
        return Web(self.core, "k")

    def test_two_editors_of_the_page_on_one_post(self):
        """The first answer fails after the second editor opened, nothing in it kept yet."""
        from fedtail.core.proto import Error
        self.core.store.put_statuses([status("7", BOB)])
        web = self.page()
        patch, started, go = self.held(Error(422, "no"))
        errs = []

        def send():
            try:
                web.post({"text": "FIRST", "reply_to": "7"})
            except Error as e:
                errs.append(e)
        with patch:
            t = threading.Thread(target=send)
            t.start()
            started.wait(5)
            self.assertFalse(web.draft_start("7")["restored"])
            go.set()
            t.join(5)
        web.draft_save("reply:7", {"text": "second"})
        self.assertEqual(sorted(d["text"] for _k, d, _u in self.core.drafts()),
                         ["FIRST", "second"])
        self.core.delete_draft("reply:7")
        self.assertEqual(web.draft_back(errs[0].draft_key), {"key": "reply:7"})
        self.assertEqual(web.draft_back(errs[0].draft_key), {"key": None})  # once
        self.assertEqual(web.draft_back("reply:7"), {"key": None})

    def test_the_page_s_poll_is_kept_and_redrafted(self):
        from fedtail.core.proto import Error
        web, poll = self.page(), {"options": ["a", "b"], "expires_in": 600, "multiple": True}
        with mock.patch.object(FakeApi, "post_status", side_effect=Error(422, "no")), \
                self.assertRaises(Error):
            web.post({"text": "which", "poll": poll})
        (_k, d, _u), = self.core.drafts()
        self.assertEqual(d["poll"], poll)

    def test_who_sees_it_before_the_server_says(self):
        from fedtail.core.app import Core
        c = self.core
        c.cfg["post"]["default_visibility"] = "server"
        with mock.patch.object(FakeApi, "preferences", create=True, return_value={
                "posting:default:visibility": "direct"}):
            c.load_preferences()
        self.assertEqual(c.default_visibility(), "direct")
        with mock.patch.object(FakeApi, "preferences", create=True, side_effect=OSError):
            c.load_preferences()
        self.assertEqual(c.default_visibility(), "direct")  # one failure forgets nothing
        again = Core(c.cfg, c.paths)
        self.addCleanup(again.shutdown)
        self.assertEqual(again.default_visibility(), "direct")
        again.server_prefs = {}  # never heard: not public
        self.assertEqual(again.default_visibility(), "private")

    def test_a_visibility_not_known_is_not_public(self):
        from fedtail.protocols.mastodon import adapter
        self.assertEqual(adapter.visibility_in("list"), "followers")
        self.assertEqual(adapter.visibility_in("private"), "followers")
        self.assertEqual(adapter.visibility_in(None), "public")
        self.core.store.put_statuses([dict(status("9", BOB), visibility="list")])
        self.assertEqual(split.kept_visibility(self.view, self.view.by_id("9"), "public"),
                         "followers")

    def test_the_line_and_its_editor(self):
        cfg, view = self.core.cfg, self.view
        self.assertIsNone(split.command("#cats a secret", "", cfg, view))  # a post, the line's
        with mock.patch.object(type(self.core), "by_alias", lambda *_a: "7"):
            self.assertEqual(split.command("#cats hi", "", cfg, view), "#cats hi")
        self.assertEqual(split.editor_visibility(view, None, "public", False, "", ""), "public")
        self.core.save_draft("new", {"text": "x", "visibility": "direct"}, keep=True)
        self.assertIsNone(split.editor_visibility(view, None, "public", False, "x", ""))
        self.assertEqual(split.editor_visibility(view, None, "public", True, "x", ""), "public")
        self.assertEqual(split.editor_visibility(view, None, "circle:9", True, "x", ""),
                         "direct")  # gone

    # ---- the page's host: words of its own set aside what is kept
    def test_the_page_sets_a_draft_aside(self):
        from fedtail.frontends.web import server
        cls = next(c for c in vars(server).values() if isinstance(c, type)
                   and "redrafted" in vars(c))
        host = cls.__new__(cls)
        host.view, host.out = self.view, {}
        who = types.SimpleNamespace(handle="bob@x.test")
        for begin in (lambda: host.write_to(who), lambda: host.compose(text="@bob ")):
            self.core.save_draft("new", {"text": "unfinished"}, keep=True)
            begin()
            self.assertIsNone(self.core.get_draft("new"))
            self.assertTrue(host.out["message"])
        self.assertEqual(self.aside(), ["unfinished"] * 2)
        host.redrafted(Redraft(text="deleted", warning="", visibility="public", language="",
                               reply_to=None, media=0))
        self.assertEqual(self.core.get_draft("new")["text"], "deleted")
        self.core.store.put_statuses([status("7", BOB)])  # a reply: its post comes along
        host.redrafted(Redraft(text="an answer", warning="", visibility="public", language="",
                               reply_to="7", media=0))
        self.assertEqual(host.out["compose"]["parent"]["sid"], "7")
        self.assertEqual(self.core.get_draft("reply:7")["text"], "an answer")

    def test_new_draft_with_autosave_off(self):
        """The editor was cleared, its words kept nowhere."""
        self.core.cfg["post"].update(drafts_autosave=False, drafts_place=True)
        self.addCleanup(self.core.cfg["post"].update, {"drafts_autosave": True})
        web = self.page()
        self.assertTrue(web.draft_shelve("new", {"text": "dear words"})["key"])
        self.assertEqual(self.aside(), ["dear words"])
        self.assertIsNone(web.draft_shelve("reply:7", {"text": "x"})["key"])
        self.assertIsNone(web.draft_shelve("new", {"text": ""})["key"])
        self.assertFalse(web.editor_facts()["autosave"])

    def test_a_quote_s_and_a_call_s_own_drafts(self):
        self.core.store.put_statuses([status("7", BOB)])
        web = self.page()
        self.core.save_draft("quote:7", {"text": "my quote"}, keep=True)
        st = web.draft_start(quote="7")
        self.assertEqual((st["key"], st["text"], st["restored"]), ("quote:7", "my quote", True))
        self.assertEqual(web.draft_start("7", invite=True)["key"], "invite:7")
        # typed sooner than it came: the old one waits in Drafts
        self.assertTrue(web.draft_aside(st["key"])["key"])
        self.assertIsNone(self.core.get_draft("quote:7"))
        self.assertEqual(self.aside(), ["my quote"])
        with self.assertRaises(ValueError):
            web.draft_aside("../x")
        # a call into the thread leaves the reply's draft alone
        self.core.save_draft("reply:002", {"text": "my reply"}, keep=True)
        self.w.add(status("002", BOB))
        self.core.store.put_statuses([status("002", BOB)])
        web.post({"text": "@andy look", "reply_to": "002", "invite": True})
        self.assertEqual(self.core.get_draft("reply:002")["text"], "my reply")

    def test_the_line_s_mark_goes_with_its_words(self):
        """An editor's draft with the line's mark on it was the line's to write over."""
        split.line_keep(self.view, None, True, "words of the line", "", "public")
        self.assertTrue(self.core.get_draft("new")["line"])
        at = self.view.set_aside("new")
        self.assertNotIn("line", self.core.get_draft(at))
        self.core.unshelve_draft(at)
        split.line_keep(self.view, None, True, "typed in the line", "", "public")
        self.assertEqual(self.core.get_draft("new")["text"], "words of the line")

    def test_a_second_editor_s_answer_stays_one(self):
        """Failed with another answer to the same post begun: opened from Drafts later it
        was a new post."""
        for at in (self.view.free_draft("reply:7"), "new:1a"):
            if at == "new:1a":
                self.core.store.save_draft(at, {"text": "A", "from": "reply:7"})
                self.assertEqual(self.core.take_back(at, "reply:7", rival=True), at)
            self.core.save_draft(at, {"text": "A, and more"}, keep=True)  # its autosave
            self.assertEqual(self.core.draft_home(at), "reply:7")
        self.assertEqual(self.core.draft_home(self.view.free_draft("new")), "new")

    def test_brought_home_the_other_devices_hear(self):
        self.core.store.save_draft("new:1a", {"text": "x", "from": "new"})
        self.core.sync = mock.Mock()
        self.addCleanup(setattr, self.core, "sync", None)
        self.core.drafts_home()
        self.assertEqual(self.core.get_draft("new"), {"text": "x"})
        self.assertEqual({c.args[0] for c in self.core.sync.record_draft.call_args_list},
                         {"new", "new:1a"})

    def test_a_circle_by_its_id_and_a_word_unknown(self):
        with mock.patch.object(type(self.core.caps), "has", lambda _c, _f: True):
            self.assertEqual(self.core._chosen("12"), "circle:12")
            self.assertEqual(self.core._chosen("private"), "private")
        self.assertEqual(compose.draft_visibility(self.core, "mutuals")[0], "direct")

    def test_an_answer_s_draft_is_one_whatever_happened(self):
        """Sent from a second window, a call into the thread, a redraft whose answer was
        lost: opened from Drafts it goes under its post."""
        import requests

        from fedtail.core.proto import Error
        c = self.core
        at = c.free_draft("reply:7")
        c.save_draft(at, {"text": "A"}, keep=True)
        c.save_draft("reply:7", {"text": "B"}, keep=True)
        flight, err = c.send_begins(at), Error(422, "no")
        c.send_ends(flight, err)
        c._homes = {}  # the program closed and started again
        c.drafts_home()
        self.assertEqual(c.draft_home(err.draft_key), "reply:7")
        c.save_draft("invite:7", {"text": "@andy look"}, keep=True)
        self.assertEqual(c.draft_home(c.set_aside("invite:7")), "invite:7")
        self.w.add(status("5", test_core.ME, "7"))
        with mock.patch.object(FakeApi, "delete_status", side_effect=requests.Timeout("x")), \
                self.assertRaises(requests.Timeout):
            c.redraft(self.w.statuses["5"]).result()
        at = next(k for k, d, _u in c.drafts() if d["text"] == "text 5" or d.get("from")
                  == "reply:7" and d["text"] not in ("A", "B"))
        self.assertEqual(c.draft_home(at), "reply:7")

    def test_nothing_in_it_leaves_no_draft(self):
        self.assertIsNone(self.core.shelve_draft("new", {"text": "", "visibility": "direct"}))
        self.assertIsNone(self.core.get_draft("new"))
        self.assertEqual(self.core.drafts(), [])
        snap = compose.snapshot("", "", "public", [], None, False,
                                {"options": ["a", "b"], "expires_in": 60, "multiple": False})
        self.assertEqual(compose.keep(snap, None, False), "save")  # a poll begun: words too
        snap = dict(snap, poll={"options": ["", " "]})
        self.assertEqual(compose.keep(snap, None, False), "delete")

    def test_a_correction_s_draft_of_the_page(self):
        mine = self.core.post("as it was", "public").result()
        web, key = self.page(), f"edit:{mine['id']}"
        web.draft_save(key, {"text": "as it should be"})
        st = web.draft_start(edit=mine["id"])
        self.assertEqual((st["key"], st["text"], st["restored"]),
                         (key, "as it should be", True))
        web.post({"edit": mine["id"], "text": "as it should be"})
        self.assertIsNone(self.core.get_draft(key))

    def test_words_kept_there_already_are_not_kept_twice(self):
        web = self.page()
        snap = {"text": "typed ", "visibility": "direct"}
        self.core.save_draft("new", {"text": "typed", "visibility": "direct"}, keep=True)
        self.assertEqual(web.draft_aside("new", snap)["key"], "new")
        self.assertEqual(len(self.core.drafts()), 1)
        web.draft_aside("new", dict(snap, visibility="public"))  # other readers: another
        web.draft_aside("new", {"text": "other"})
        self.assertEqual(self.core.get_draft("new")["text"], "typed")
        self.assertEqual(sorted(self.aside()), ["other", "typed "])
        # nothing in the editor: the draft there isn't touched
        self.assertIsNone(web.draft_aside("new", {"text": ""})["key"])
        self.assertEqual(self.core.get_draft("new")["text"], "typed")

    def test_words_told_again_are_kept_once(self):
        """The answer was lost, not the asking: the page asks again."""
        web = self.page()
        self.core.save_draft("new", {"text": "another's"}, keep=True)
        for snap in ({"text": "words"}, {"text": "words", "visibility": "direct"}):
            at = {web.draft_aside("new", snap)["key"] for _n in range(3)}
            self.assertEqual(len(at), 1)
        self.assertEqual(self.aside(), ["words"])
        self.assertEqual(self.core.get_draft(at.pop())["visibility"], "direct")
        web.draft_aside("reply:7", {"text": "words"})  # an answer: another draft
        self.assertEqual(self.aside(), ["words"] * 2)
        # picked after it was saved
        self.core.save_draft("reply:8", {"text": "mine", "visibility": ""}, keep=True)
        web.draft_aside("reply:8", {"text": "mine", "visibility": "direct"})
        self.assertEqual(self.core.get_draft("reply:8")["visibility"], "direct")
        # a correction stays one
        self.assertEqual(web.draft_aside("edit:9", {"text": "corrected"})["key"], "edit:9")
        self.assertEqual(self.core.get_draft("edit:9")["text"], "corrected")

    def test_the_core_names_the_draft_no_key_was_heard_of(self):
        web = self.page()
        with mock.patch.object(web, "_post_by_id", lambda i: types.SimpleNamespace(id=i)):
            got = web.draft_aside("", {"text": "words"}, {"reply_to": "77"})
            self.assertEqual(got["at"], "reply:77")
            self.assertEqual(self.core.get_draft(got["key"])["from"], "reply:77")
            self.core.save_draft("quote:78", {"text": "unseen"}, keep=True)
            self.assertEqual(web.draft_aside(None, None, {"quote": "78"})["at"], "quote:78")
        self.assertEqual(sorted(self.aside()), ["unseen", "words"])

    def test_words_set_aside_with_another_draft_in_their_place(self):
        web = self.page()
        self.core.save_draft("new", {"text": "opened from Drafts"}, keep=True)
        at = web.draft_aside("new", {"text": "typed", "visibility": "public"})["key"]
        self.assertEqual(self.core.get_draft(at)["text"], "typed")
        self.assertEqual(self.core.get_draft("new")["text"], "opened from Drafts")

    def test_a_correction_refused_is_kept(self):
        from fedtail.core.proto import Error
        mine, web = self.core.post("as it was", "public").result(), self.page()
        self.core.cfg["post"]["drafts_autosave"] = False
        body, key = {"edit": mine["id"], "text": "better", "cw": "w"}, f"edit:{mine['id']}"
        with mock.patch.object(self.core.api, "edit_status", side_effect=Error(422, "no")), \
                self.assertRaises(Error):
            web.post(body)
        got = self.core.get_draft(key)
        self.assertEqual((got["text"], got["cw"]), ("better", "w"))
        web.post(body)
        self.assertIsNone(self.core.get_draft(key))


if __name__ == "__main__":
    unittest.main()
