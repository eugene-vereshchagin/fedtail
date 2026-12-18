"""Report 111: in a thread I talk in, Home had only the answers of people I follow (the
server's home feed), and the thread lit only what was unread — answers read in Home or
"To me" came to it unlit, and which were new no one could tell."""

import tomllib
from importlib import resources

from fedtail.core import config, config_update, presets
from fedtail.core.view import View
from tests import fakes
from tests.fakes import BOB, ME, status

from .test_custom import FreeBase

ALICE = fakes.acct("A", "alice@example.org")
CAROL = fakes.acct("C", "carol@example.org")


def home_of(sets):
    return next(t for t in sets["fedtail"] if t["name"] == "home")


class HomeTest(FreeBase):
    def test_a_thread_i_talk_in_comes_whole_to_home(self):
        core, w = self.make([])  # the set "fedtail", as it ships
        core.connect().result()
        core.poll_once()
        core.cfg["subs"]["interval_minutes"] = 0
        w.add(status("300", BOB, minute=40), home=True)
        w.add(status("301", ME, "300", "B", minute=41), home=True)  # I answer: followed
        core.poll_once()
        w.add(status("302", ALICE, "301", "ME", minute=42), mention=True)  # a stranger to me
        w.add(status("303", ALICE, "300", "B", minute=43))  # …and to Bob, no @me
        w.add(status("400", CAROL, None, "ME", minute=44), mention=True)  # @me, no thread
        core.poll_once()
        self.assertEqual(self.ids(core, "home"), ["300", "301", "302", "303"])
        self.assertIn("400", self.ids(core, "to_me"))  # a stranger's @me stays there
        # carried items are fedtail's own: the server's list to page from doesn't see them
        self.assertEqual(core.store.newest_item("home"), "301")

    def test_one_card_when_the_server_brings_it_too(self):
        core, w = self.make([])
        core.connect().result()
        core.poll_once()
        core.cfg["subs"]["interval_minutes"] = 0
        w.add(status("300", BOB, minute=40), home=True)
        w.add(status("301", ME, "300", "B", minute=41), home=True)
        core.poll_once()
        w.add(status("302", ALICE, "301", "ME", minute=42))  # came by the thread's check
        core.poll_once()
        self.assertEqual(self.ids(core, "home"), ["300", "301", "302"])
        w.home.append(w.statuses["302"])  # …and then the server's home has it too
        core.poll_once()
        self.assertEqual(self.ids(core, "home"), ["300", "301", "302"])
        self.assertEqual([i for i, _st in core.store.items("home", 10)],
                         ["300", "301", "302"])  # the server's own item, not the carried

    def test_the_sets_like_other_clients_keep_the_servers_home(self):
        for name in ("mastodon", "tusky", "fedilab", "phanpy"):
            home = [t for t in presets.lanes_of(name) if t.get("name") == "home"]
            self.assertTrue(home and all("carry" not in t for t in home), name)


class RenewTest(FreeBase):
    def old_text(self, lang):
        """The example config with Home as an older version wrote it: the retired table
        (data/lanes_retired.toml) and an explanation of its own."""
        text = config.example_text(lang)
        start = text.index('[[lanes.sets.fedtail]]\nname = "home"')
        end = text.index("[[lanes.sets.fedtail]]", start + 1)
        retired = (resources.files("fedtail") / "data" / "lanes_retired.toml").read_text("utf-8")
        table = retired[retired.index("[[fedtail]]"):].replace("[[fedtail]]",
                                                               "[[lanes.sets.fedtail]]")
        table = table.replace('source = "home"\n', 'source = "home"\n# an old word\n')
        return text[:start] + table.rstrip("\n") + "\n\n" + text[end:]

    def test_the_old_home_reads_as_the_new_one(self):
        old = home_of(presets._retired())
        self.assertNotEqual(old, home_of(presets.reference()["sets"]))
        cfg, _ = config.validate({"lanes": {"sets": {"fedtail": [old]}}})
        self.assertEqual(home_of(cfg["lanes"]["sets"])["carry"], ["subs", "mentions"])

    def test_a_home_changed_by_hand_is_left_as_it_is(self):
        mine = dict(home_of(presets._retired()), start=False)
        cfg, _ = config.validate({"lanes": {"sets": {"fedtail": [mine]}}})
        self.assertEqual(home_of(cfg["lanes"]["sets"]), mine)

    def test_update_config_writes_the_new_home(self):
        for lang in ("en", "ru"):
            old = self.old_text(lang)
            self.assertEqual(home_of(tomllib.loads(old)["lanes"]["sets"]),
                             home_of(presets._retired()))
            report = {}
            new = config_update.update(old, config.example_text(lang), report)
            self.assertEqual(report.get("renewed"), ["fedtail.home"])
            # the lane as this version writes it, its explanation too; the rest as it was
            self.assertEqual(new, config.example_text(lang))
            again = {}
            self.assertEqual(config_update.update(new, config.example_text(lang), again), new)
            self.assertNotIn("renewed", again)


class ThreadNewsTest(FreeBase):
    def test_what_came_since_the_last_visit_is_lit_read_or_not(self):
        core, w = self.make([])
        core.connect().result()
        view = View(core)
        w.add(status("500", ME, minute=1), home=True)
        w.add(status("501", BOB, "500", "ME", minute=2))
        core.poll_once()
        posts = [n.post for n in view.thread("500").result()]
        core.mark_read([p.id for p in posts])
        self.assertEqual(view.thread_lit(posts), set())  # all read, first visit
        w.add(status("502", ALICE, "501", "B", minute=3))
        w.add(status("503", BOB, "500", "ME", minute=4))
        core.mark_read(["502", "503"])  # read in Home and "To me" before the thread opens
        posts = [n.post for n in view.thread("500").result()]
        self.assertEqual(view.thread_lit(posts), {"502", "503"})
        # asked again while it is open: only what came meanwhile (the window keeps the rest)
        self.assertEqual(view.thread_lit(posts), set())
        core.cfg["feed"]["highlight_new"] = False
        w.add(status("504", ALICE, "503", "B", minute=5))
        posts = [n.post for n in view.thread("500").result()]
        self.assertEqual(view.thread_lit(posts), set())  # off: nothing lit

    def test_visits_are_kept_for_so_many_threads(self):
        from fedtail.core import thread_ops
        core, _w = self.make([])
        old = thread_ops.VISITS_KEPT
        thread_ops.VISITS_KEPT = 3
        self.addCleanup(setattr, thread_ops, "VISITS_KEPT", old)
        for root in ("1", "2", "3", "4"):
            core.thread_since_visit([root, root + "a"])
        self.assertEqual(list(core.store.kv_get("thread_visits")), ["2", "3", "4"])
        self.assertEqual(core.thread_since_visit(["1", "1a", "1b"]), set())  # forgotten: first
        self.assertEqual(core.thread_since_visit(["4", "4a", "4b"]), {"4b"})


class LostParentTest(FreeBase):
    """18.12: a comment's server gave it again with in_reply_to null (it answered a post
    that server never got) — its branch, seven comments of a talk of 74, left the thread
    and opened as a thread apart. A number once said stays in its thread."""

    def ids_of(self, core, sid):
        return [n.status["id"] for n in core._thread_nodes(sid)]

    def test_a_branch_cut_off_by_its_server_stays_in_its_thread(self):
        self.cut_off("tree")

    def test_flat_too(self):
        self.cut_off("flat")

    def cut_off(self, layout):
        core, w = self.make([])  # a store of its own: one data dir per test
        core.cfg["feed"]["thread_layout"] = layout
        core.cfg["feed"]["complete_threads"] = False
        core.connect().result()
        w.add(status("100", BOB, minute=1), home=True)
        w.add(status("101", ALICE, "100", "B", minute=2))
        w.add(status("102", ME, "101", "A", minute=3))
        w.add(status("103", CAROL, "100", "B", minute=4))
        self.assertEqual(sorted(self.ids_of(core, "100")), ["100", "101", "102", "103"])
        w.statuses["101"]["in_reply_to_id"] = None  # its server lost the parent
        w.statuses["101"]["in_reply_to_account_id"] = None
        w.add(status("104", ALICE, "102", "ME", minute=5), mention=True)  # goes on there
        core.poll_once()
        got = self.ids_of(core, "100")
        self.assertEqual(sorted(got), ["100", "101", "102", "103", "104"], layout)
        self.assertEqual(got[0], "100")
        # opened from the branch: the whole thread, not the branch alone
        for sid in ("101", "104"):
            self.assertEqual(sorted(self.ids_of(core, sid)),
                             ["100", "101", "102", "103", "104"], (layout, sid))
        nodes = core._thread_nodes("104")
        self.assertEqual({n.status["id"]: n.number for n in nodes}["101"], 1)
