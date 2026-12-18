"""frontends/common: links, post actions, the writing rules and the command line — the
decisions both windows share, tested without a toolkit."""

import unittest

from fedtail import i18n
from fedtail.core.view import View
from fedtail.frontends.common import actions, commands, links
from fedtail.frontends.common import compose as rules
from fedtail.frontends.common import lane as lanes
from fedtail.protocols.mastodon.adapter import post as to_post

from . import test_cli
from .fakes import BOB, ME, status
from .test_core import TmpDir


class Host:
    """A window as common/links.py sees it, writing down what it was asked."""

    def __init__(self, yes=True):
        self.did, self.yes = [], yes

    def call(self, future, ok=None, fail=None):
        try:
            got = future.result()
        except Exception as e:  # noqa: BLE001
            self.did.append(("failed", str(e)))
            if fail:
                fail(str(e))
            return future
        if ok:
            ok(got)
        return future

    def status(self, text):
        self.did.append(("status", text))

    def error(self, text):
        self.did.append(("error", text))

    def choose(self, title, text, options, done, check=None):
        """How long and the like: the first choice, the box unticked."""
        self.did.append(("choose", title))
        done(options[0][0], False)

    def confirm(self, title, text, then):
        self.did.append(("asked", title))
        if self.yes:
            then()

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: self.did.append((name, a, k))


class CommonTest(TmpDir):
    make = test_cli.CliTest.make

    def setUp(self):
        super().setUp()
        i18n.setup("en")
        self.core, self.w = self.make()
        self.w.add(status("001", BOB, minute=1, vis="public", text="hello"), home=True)
        self.w.add(status("002", ME, minute=2, vis="public", text="mine"), home=True)
        self.core.connect().result()
        self.core.poll_once()
        self.view = View(self.core)

    # ---- the input line's own draft ---------------------------------------------------
    def test_the_input_line_keeps_its_words(self):
        """post.drafts_autosave in the split layout's line (it kept nothing, 24.11):
        words typed are the draft the full editor would open for the same post; none
        typed — the line's draft goes; a draft the editor wrote is never touched."""
        from fedtail.frontends.common import split
        v = self.view
        post = to_post(self.w.statuses["001"])
        self.assertIsNone(split.line_draft(v, post))
        key = split.line_keep(v, post, True, "@bob words", "cw", "unlisted", "en")
        self.assertEqual(key, rules.draft_key(v, post))
        d = split.line_draft(v, post)
        self.assertEqual((d["text"], d["cw"], d["visibility"], d["language"]),
                         ("@bob words", "cw", "unlisted", "en"))
        self.assertTrue(rules.start(v, key, post).restored)  # the editor opens it too
        self.assertIsNone(split.line_draft(v, None))  # a new post's is another
        self.assertIsNone(split.line_keep(v, post, False))  # emptied: gone
        self.assertIsNone(v.get_draft(key))
        # the editor's own draft: not shown in the line, not written over, not dropped
        mine = rules.snapshot("long", "", "public", [("/a.png", "a cat")], None, False, None)
        v.save_draft(key, mine)
        self.assertIsNone(split.line_draft(v, post))
        self.assertIsNone(split.line_keep(v, post, True, "short"))
        self.assertIsNone(split.line_keep(v, post, False))
        self.assertEqual(v.get_draft(key)["text"], "long")
        v.delete_draft(key)
        # the switch off: nothing kept, nothing restored
        split.line_keep(v, None, True, "new post")
        self.core.cfg["post"]["drafts_autosave"] = False
        self.assertIsNone(split.line_draft(v, None))
        self.assertIsNone(split.line_keep(v, post, True, "words"))
        self.assertIsNone(v.get_draft(key))

    def test_the_debug_corner_fits_a_narrow_window(self):
        from fedtail.frontends.common import corner
        words = corner.text("terminal", "Qt 6.8.2", "QCommonStyle", "Mono 10pt", "xcb", 1)
        self.assertEqual(corner.fitted(words, len, 1000), words)
        short = corner.fitted(words, len, 30)
        self.assertTrue(words.startswith(short))
        self.assertLessEqual(len(short), 30)
        self.assertEqual(len(corner.fitted(words, len, 1).split(" · ")), 2)  # never less

    # ---- links ---------------------------------------------------------------------
    def test_link_kinds(self):
        self.assertIsNone(links.parse("https://x.test/"))
        self.assertEqual(links.parse("fedtail:thread/001"), links.Link("thread", "001"))
        self.assertEqual(links.make("fav", "001"), "fedtail:fav/001")

    def test_links_go_to_the_host_and_the_core(self):
        h = Host()
        ls = links.Links(self.view, h)
        ls.open("https://x.test/a")
        ls.open("fedtail:thread/001")
        ls.open("fedtail:account/B")
        self.core.cfg["feed"]["tag_click"] = "everywhere"  # (the default: its menu)
        ls.open("fedtail:tag/linux%2B")
        ls.open("fedtail:reply/001")
        names = [d[0] for d in h.did]
        self.assertEqual(names, ["open_url", "open_thread", "open_account", "open_tag",
                                 "compose"])
        self.assertEqual(h.did[3][1], ("linux+",))  # unquoted
        ls.open("fedtail:fav/001")
        self.assertTrue(self.view.by_id("001").mine.liked)
        ls.open("fedtail:nosuch/999")
        self.assertEqual(h.did[-1][0], "error")

    def test_dangerous_ones_ask_first(self):
        h = Host(yes=False)
        ls = links.Links(self.view, h)
        ls.open("fedtail:delete/002")
        self.assertEqual(h.did[-1][0], "asked")
        self.assertIsNotNone(self.view.by_id("002"))  # not deleted: the answer was no
        ls.open("fedtail:mute/001")  # muting asks only how long
        self.assertEqual([d[0] for d in h.did[-2:]], ["choose", "status"])

    def test_a_host_without_a_thing_says_so(self):
        class Small(Host):
            report = None
        h = Small()
        h.report = None
        ls = links.Links(self.view, type("H", (), {
            "status": h.status, "error": h.error, "call": h.call, "confirm": h.confirm})())
        ls.open("fedtail:report/001")
        self.assertEqual(h.did[-1], ("status", i18n._("gtk_not_yet")))

    def test_hide_one_post(self):
        h = Host()
        links.Links(self.view, h).open("fedtail:hidepost/001")
        self.assertEqual([d[0] for d in h.did], ["asked", "status"])
        self.assertEqual(h.did[-1], ("status", i18n._("post_hidden")))
        hid = [f for f in self.w.filters.values() if f["title"] == self.core.HIDDEN_POSTS]
        self.assertEqual([x["status_id"] for x in hid[0]["statuses"]], ["001"])
        self.assertTrue(self.core.silenced(self.w.statuses["001"]))
        no = Host(yes=False)  # said no: nothing hidden
        links.Links(self.view, no).open("fedtail:hidepost/002")
        self.assertEqual(len(hid[0]["statuses"]), 1)

    # ---- what a post offers -----------------------------------------------------------
    def ctx(self, **kw):
        kw.setdefault("supports", lambda _w: True)
        return actions.Ctx(cfg=self.core.cfg, me_id="ME", **kw)

    def test_buttons(self):
        p = self.view.by_id("001")
        got = actions.buttons(p, self.ctx(), unread=False)
        self.assertEqual([b.action for b in got][:4], ["reply", "fav", "boost", "thread"])
        self.assertEqual(got[1].url, "fedtail:fav/001")
        in_thread = actions.buttons(p, self.ctx(in_thread=True))
        self.assertNotIn("thread", [b.action for b in in_thread])

    def test_menu_mine_and_theirs(self):
        theirs = actions.menu(self.view.by_id("001"), self.ctx(), short_id="a00")
        mine = actions.menu(self.view.by_id("002"), self.ctx())
        urls = lambda items: [i.url for i in items if i.kind == "link"]  # noqa: E731
        self.assertIn("fedtail:block/001", urls(theirs))
        self.assertNotIn("fedtail:delete/001", urls(theirs))
        self.assertIn("fedtail:delete/002", urls(mine))
        self.assertNotIn("fedtail:block/002", urls(mine))
        # #abc isn't copied from the menu: a click on the code opens the thread (08.11)
        self.assertNotIn(("copy", "#a00"), [(i.kind, i.text) for i in theirs])
        # the bookmark button under the post: not in the menu twice
        self.assertNotIn("fedtail:bookmark/001", urls(theirs))
        self.assertIn("fedtail:hidepost/001", urls(theirs))
        self.assertIn("fedtail:hidepost/002", urls(mine))  # my own too
        cannot = actions.menu(self.view.by_id("001"),
                              self.ctx(supports=lambda w: w != "filter_status"))
        self.assertNotIn("fedtail:hidepost/001", urls(cannot))
        arts = dict(self.core.cfg, ui=dict(self.core.cfg["ui"], arts_mode=True))
        no_report = actions.menu(self.view.by_id("001"),
                                 actions.Ctx(cfg=arts, me_id="ME"))
        self.assertNotIn("fedtail:report/001", urls(no_report))

    def test_the_tools_over_a_post(self):
        """ui.hover_tools (08.11): the menu's own items over the post, in the config's
        order, only those the post has now; out of the menu where they show."""
        from fedtail.core import config
        self.assertEqual(tuple(actions.TOOLS), config.HOVER_TOOLS)
        ctx = self.ctx()
        theirs = actions.tools(self.view.by_id("001"), ctx, unread=True)
        names = [it.tool for it, _pic, _glyph in theirs]
        self.assertEqual(names[:2], ["open", "copy_link"])
        self.assertIn("read_upto", names)  # unread: read up to here
        self.assertNotIn("edit", names)  # someone else's
        mine = [it.tool for it, _p, _g in actions.tools(self.view.by_id("002"), ctx)]
        self.assertIn("delete", mine)
        self.assertIn("edit", mine)
        import dataclasses  # a post that can't be changed (a Nostr note): no Edit

        from fedtail.model import real
        fixed = self.view.by_id("002")
        p = real(fixed)
        fixed = dataclasses.replace(p, editable=False) if fixed is p else \
            dataclasses.replace(fixed, post=dataclasses.replace(p, editable=False))
        unfixed = [it.tool for it, _p, _g in actions.tools(fixed, ctx)]
        self.assertNotIn("edit", unfixed)
        self.assertIn("delete", unfixed)
        whole = actions.menu(self.view.by_id("001"), ctx, unread=True)
        short = actions.menu(self.view.by_id("001"), ctx, unread=True, without_tools=True)
        self.assertLess(len(short), len(whole))
        self.assertFalse({it.tool for it in short} & set(names))
        self.assertNotEqual(short[0].kind, "separator")
        self.assertNotEqual(short[-1].kind, "separator")
        ui = dict(self.core.cfg["ui"], hover_tools=[])
        none = actions.Ctx(cfg=dict(self.core.cfg, ui=ui), me_id="ME")
        self.assertEqual(actions.tools(self.view.by_id("001"), none), [])
        self.assertEqual(len(actions.menu(self.view.by_id("001"), none, without_tools=True)),
                         len(actions.menu(self.view.by_id("001"), none)))

    def test_post_buttons_are_checked_and_ticked_in_the_settings(self):
        """ui.post_buttons: an unknown word is an error (as hover_tools'); the settings
        window offers a tick for each word."""
        from fedtail.core import config
        self.assertEqual(config.validate({})[0]["ui"]["post_buttons"], list(config.POST_WORDS))
        with self.assertRaises(config.ConfigError):
            config.validate({"card": {"post_buttons": ["reply", "fly"]}})
        from fedtail.frontends.common import settings
        opts = {(o.section, o.key): o for c in settings.model(self.view)
                for o in c.options}
        o = opts[("card", "post_buttons")]
        self.assertEqual(o.kind, "checks")
        self.assertEqual({v for v, _w in o.choices}, set(config.POST_WORDS))
        self.assertEqual(opts[("card", "post_counts")].kind, "bool")

    def test_post_parts_and_visibility_mark_are_one_decision(self):
        """ui.post_parts / ui.visibility_mark: cardparts decides; an unknown word or a
        mark is an error; the settings offer a tick per part and a choice for the mark;
        a theme's shape and the list must both allow the avatar."""
        from fedtail.core import config
        from fedtail.frontends.common import cardparts, settings
        cfg = config.validate({})[0]
        self.assertEqual(cfg["ui"]["post_parts"], list(config.POST_PARTS))
        self.assertEqual(cfg["ui"]["visibility_mark"], "always")
        for name in config.POST_PARTS:
            self.assertTrue(cardparts.part_on(cfg, name))
        cfg["ui"]["post_parts"] = ["time", "fly"]
        self.assertEqual(cardparts.part_words(cfg), ["time"])
        self.assertTrue(cardparts.part_on(cfg, "time"))
        self.assertFalse(cardparts.part_on(cfg, "handle"))
        cfg["ui"]["post_parts"] = ["avatar"]
        self.assertTrue(cardparts.part_on(cfg, "avatar", {"card_avatars": True, "avatar": 40}))
        self.assertFalse(cardparts.part_on(cfg, "avatar", {"card_avatars": False, "avatar": 40}))
        self.assertFalse(cardparts.part_on(cfg, "avatar", {"card_avatars": True, "avatar": 0}))
        for want, shown in (("always", (True, True, True, True)),
                            ("private", (False, True, True, True)),
                            ("off", (False, False, False, False))):
            cfg["ui"]["visibility_mark"] = want
            self.assertEqual(tuple(cardparts.visibility_shown(cfg, v) for v in (
                "public", "unlisted", "followers", "direct")), shown, want)
        with self.assertRaises(config.ConfigError):
            config.validate({"card": {"post_parts": ["avatar", "fly"]}})
        with self.assertRaises(config.ConfigError):
            config.validate({"card": {"visibility_mark": "sometimes"}})
        opts = {(o.section, o.key): o for c in settings.model(self.view) for o in c.options}
        o = opts[("card", "post_parts")]
        self.assertEqual(o.kind, "checks")
        self.assertEqual({v for v, _w in o.choices}, set(config.POST_PARTS))
        o = opts[("card", "visibility_mark")]
        self.assertEqual(o.kind, "choice")
        self.assertEqual({v for v, _w in o.choices}, {"always", "private", "off"})

    def test_window_bars_are_one_decision(self):
        """ui.status_bar / tab_bar / tab_close: chrome decides; an unknown value is an
        error; "off" lets an error through only; the settings offer the choices."""
        from fedtail.core import config
        from fedtail.frontends.common import chrome, settings
        cfg = config.validate({})[0]
        self.assertTrue(chrome.status_resident(cfg))
        self.assertTrue(chrome.tab_close_on(cfg))
        self.assertFalse(chrome.tab_bar_off(cfg))
        for mode, plain, error in (("on", True, True), ("messages", True, True),
                                   ("off", False, True)):
            cfg["ui"]["status_bar"] = mode
            self.assertEqual(chrome.status_shows(cfg, "Sent."), plain, mode)
            self.assertEqual(chrome.status_shows(cfg, "Error: x"), error, mode)
            self.assertEqual(chrome.status_shows(cfg, "Ошибка: x"), error, mode)
            self.assertFalse(chrome.status_shows(cfg, ""))
            self.assertEqual(chrome.status_resident(cfg), mode == "on")
        cfg["ui"]["status_bar"] = "fly"
        self.assertEqual(chrome.status_mode(cfg), "on")
        for bad in ({"status_bar": "fly"}, {"tab_bar": "fly"}):
            with self.assertRaises(config.ConfigError):
                config.validate({"window": bad})
        opts = {(o.section, o.key): o for c in settings.model(self.view) for o in c.options}
        self.assertEqual({v for v, _w in opts[("window", "status_bar")].choices},
                         {"on", "messages", "off"})
        self.assertEqual({v for v, _w in opts[("window", "tab_bar")].choices},
                         {"auto", "off"})
        self.assertEqual(opts[("window", "tab_close")].kind, "bool")

    def test_lane_tools_and_sidebar_parts_are_one_decision(self):
        """ui.lane_tools / ui.sidebar_parts: lanetools decides; an unknown word is an
        error; the settings offer a tick per word; the page's lane payload leaves out
        the switches a left-out word names."""
        from fedtail.core import config
        from fedtail.frontends.common import lanetools, settings
        cfg = config.validate({})[0]
        self.assertEqual(cfg["ui"]["lane_tools"], list(config.LANE_TOOLS))
        self.assertEqual(cfg["ui"]["sidebar_parts"], list(config.SIDEBAR_PARTS))
        for name in config.LANE_TOOLS:
            self.assertTrue(lanetools.tool_on(cfg, name))
        for name in config.SIDEBAR_PARTS:
            self.assertTrue(lanetools.part_on(cfg, name))
        cfg["ui"]["lane_tools"] = ["refresh", "fly"]
        cfg["ui"]["sidebar_parts"] = ["counts", "fly"]
        self.assertEqual(lanetools.tool_words(cfg), ["refresh"])
        self.assertEqual(lanetools.part_words(cfg), ["counts"])
        self.assertFalse(lanetools.tool_on(cfg, "older"))
        self.assertFalse(lanetools.part_on(cfg, "write"))
        self.assertTrue(lanetools.part_on(cfg, "counts"))
        for bad in ({"lane_tools": ["older", "fly"]}, {"sidebar_parts": ["fly"]}):
            with self.assertRaises(config.ConfigError):
                config.validate({"window": bad})
        opts = {(o.section, o.key): o for c in settings.model(self.view) for o in c.options}
        for key, known in (("lane_tools", config.LANE_TOOLS),
                           ("sidebar_parts", config.SIDEBAR_PARTS)):
            o = opts[("window", key)]
            self.assertEqual(o.kind, "checks")
            self.assertEqual({v for v, _w in o.choices}, set(known))

    def test_editor_parts_and_the_counter_are_one_decision(self):
        """post.editor_parts: editorparts decides, an unknown word is an error, the
        settings offer a tick per word and a choice for post.char_counter. The counter:
        "always" at any length; "near" from 80 % of the limit, over it and for a chain;
        "off" never — and then a text over the limit is told in a line of its own."""
        from fedtail.core import config
        from fedtail.frontends.common import compose as cc
        from fedtail.frontends.common import editorparts, settings
        cfg = config.validate({})[0]
        self.assertEqual(cfg["post"]["editor_parts"], list(config.EDITOR_PARTS))
        self.assertEqual(cfg["post"]["char_counter"], "always")
        for name in config.EDITOR_PARTS:
            self.assertTrue(editorparts.part_on(cfg, name))
        cfg["post"]["editor_parts"] = ["poll", "fly"]
        self.assertEqual(editorparts.part_words(cfg), ["poll"])
        self.assertFalse(editorparts.part_on(cfg, "attach"))
        for bad in ({"editor_parts": ["attach", "fly"]}, {"char_counter": "sometimes"}):
            with self.assertRaises(config.ConfigError):
                config.validate({"post": bad})
        limit = 500
        for mode, tenth, near, over in (("always", True, True, True),
                                        ("near", False, True, True),
                                        ("off", False, False, False)):
            cfg["post"]["char_counter"] = mode
            for n, want in ((50, tenth), (425, near), (550, over)):
                c = cc.count("x" * n, "", limit, cfg)
                self.assertEqual(editorparts.counter_shown(cfg, c), want, (mode, n))
                said = editorparts.over_warning(cfg, c)
                self.assertEqual(bool(said), mode == "off" and n > limit, (mode, n))
        cfg["post"]["char_counter"] = "near"  # a chain: each part counted, shown at 10 %
        c = cc.count("a" * 50 + "\n\n" + "---" + "\n\n" + "b" * 50, "", limit, cfg)
        self.assertEqual(c.parts, 2)
        self.assertTrue(editorparts.counter_shown(cfg, c))
        opts = {(o.section, o.key): o for c in settings.model(self.view) for o in c.options}
        o = opts[("post", "editor_parts")]
        self.assertEqual(o.kind, "checks")
        self.assertEqual({v for v, _w in o.choices}, set(config.EDITOR_PARTS))
        o = opts[("post", "char_counter")]
        self.assertEqual(o.kind, "choice")
        self.assertEqual({v for v, _w in o.choices}, {"always", "near", "off"})

    def test_card_words_leave_out_the_parts(self):
        """The words every interface shares (card_words) drop the time, the mark of who
        sees it, the reactions, "you replied" and the conversation with ui.post_parts and
        ui.visibility_mark."""
        from fedtail.frontends.common.cardtext import card_words
        from fedtail.frontends.common.lane import CardSpec
        spec = CardSpec(key="001", entry=self.view.by_id("001"))
        cfg = self.core.cfg
        was = dict(cfg["ui"])
        self.addCleanup(lambda: cfg["ui"].update(was))
        kinds = lambda: [b.kind for b in card_words(spec, cfg, str).meta]  # noqa: E731
        self.assertEqual(kinds()[:2], ["time", "vis"])
        cfg["ui"]["origin_mark"] = False  # the software's word has its own switch
        self.assertEqual(kinds(), ["time", "vis"])
        cfg["ui"]["post_parts"] = []
        self.assertEqual(kinds(), ["vis"])
        cfg["ui"]["visibility_mark"] = "off"
        self.assertEqual(kinds(), [])
    def test_a_click_on_the_code(self):
        """ui.code_click (08.11): "auto" — with point.im's command line on (ui.command_line)
        #abc goes into it, without it the post's thread opens; "thread", "line" — always
        that; the tip says which."""
        h = Host()
        ls = links.Links(self.view, h)
        alias = self.view.short_ids([self.view.by_id("001")])[self.view.by_id("001").id]
        ui = self.core.cfg["ui"]
        cases = (("auto", True, "put_alias"), ("auto", False, "open_thread"),
                 ("thread", True, "open_thread"), ("line", False, "put_alias"))
        for how, line_on, want in cases:
            ui["code_click"], ui["command_line"] = how, line_on
            ls.open("fedtail:alias/" + alias)
            self.assertEqual(h.did[-1][0], want, (how, line_on))
            if want == "open_thread":
                self.assertEqual(h.did[-1][1], ("001", "post"))
            self.assertEqual(actions.short_id_tip(self.core.cfg),
                             i18n._("short_id_tip_line" if want == "put_alias"
                                    else "short_id_tip"))
        ui["code_click"], ui["command_line"] = "auto", True

    def test_copy_the_text(self):
        """12.11: the post's menu copies its words as plain text, the warning first; a
        post of pictures only has no such item."""
        from dataclasses import replace
        p = self.view.by_id("001")
        items = {it.label: it for it in actions.menu(p, self.ctx(), unread=True)}
        got = items[i18n._("copy_text")]
        self.assertEqual(got.kind, "copy")
        self.assertNotIn("<", got.text)
        self.assertTrue(got.text)
        warned = replace(p, warning="spoilers", text="<p>a<br>b</p>")
        self.assertEqual(actions.post_text(warned), "spoilers\n\na\nb")
        self.assertEqual(actions.post_text(replace(p, warning="", text="")), "")

    def test_a_long_read_stays_whole(self):
        """feed.fold_chars (12.11): 2000 by default — eight paragraphs, 1660 characters,
        read fine in a lane (the author's word): whole; longer — folded."""
        from fedtail.core import config
        from fedtail.frontends.common.cardtext import fold
        cfg, _w = config.validate({})
        para = "<p>" + "слово " * 34 + "</p>"  # 204 characters
        self.assertIsNone(fold(para * 8, cfg))
        self.assertIsNotNone(fold(para * 11, cfg))
        self.assertIsNone(fold(para * 11, cfg, in_thread=True))

    def test_the_char_count(self):
        """card.char_count (12.11): off by default; on — "N chars" of the text, the
        warning not counted; nothing for a post without words."""
        from dataclasses import replace
        p = replace(self.view.by_id("001"), warning="cw", text="<p>héllo<br>world</p>")
        cfg = {"ui": {}}
        self.assertEqual(actions.char_count(p, cfg), "")
        cfg["ui"]["char_count"] = True
        self.assertEqual(actions.char_count(p, cfg), i18n._("char_count", n=11))
        self.assertEqual(actions.char_count(replace(p, text=""), cfg), "")

    def test_the_command_line_hidden_by_default(self):
        """ui.command_line (12.11): Point's line is off unless asked — Ctrl+L brings it; so
        a click on #abc opens the thread."""
        from fedtail.core import config
        self.assertIs(config.DEFAULTS["ui"]["command_line"], False)
        self.assertEqual(actions.short_id_tip({"ui": {"code_click": "auto"}}),
                         i18n._("short_id_tip"))

    def test_the_menu_in_submenus(self):
        """ui.menu_groups (08.11): Author ▸ (the address, a list, mute, block, report…),
        Thread ▸, More ▸ (why here, who liked…) after the top items; a group of one stays
        on top; flat for whoever doesn't ask for nesting (the phone, the terminal)."""
        ctx = self.ctx()
        p = self.view.by_id("001")
        nested = actions.menu(p, ctx, unread=True, without_tools=True, nested=True)
        subs = {it.label: it.data for it in nested if it.kind == "submenu"}
        author = subs[i18n._("menu_author", acct="@" + p.author.handle)]
        self.assertIn("fedtail:block/001", [it.url for it in author])
        more = subs[i18n._("menu_more")]
        self.assertIn("fedtail:why/001", [it.url for it in more])
        top = [it.url for it in nested if it.kind == "link"]
        self.assertNotIn("fedtail:block/001", top)
        self.assertIn(nested[-1].kind, ("submenu",))
        flat = actions.menu(p, ctx, unread=True, without_tools=True)
        self.assertFalse([it for it in flat if it.kind == "submenu"])
        self.assertEqual(sorted(it.label for it in flat if it.kind != "separator"),
                         sorted([it.label for it in nested
                                 if it.kind not in ("separator", "submenu")] +
                                [x.label for d in subs.values() for x in d
                                 if x.kind != "separator"]))  # nothing lost
        ui = dict(self.core.cfg["ui"], menu_groups=False)
        off = actions.Ctx(cfg=dict(self.core.cfg, ui=ui), me_id="ME")
        self.assertFalse([it for it in actions.menu(p, off, nested=True)
                          if it.kind == "submenu"])

    # ---- writing ------------------------------------------------------------------------
    def test_a_reply_starts_with_the_mentions_and_the_warning(self):
        st = status("003", BOB, minute=3, vis="public", text="careful")
        st["spoiler_text"] = "spoilers"
        p = to_post(st)
        key = rules.draft_key(self.view, reply_to=p)
        s = rules.start(self.view, key, reply_to=p)
        self.assertTrue(s.text.startswith("@bob@social.example"))
        self.assertEqual(s.cw, "spoilers")
        call = rules.start(self.view, rules.draft_key(self.view, p, invite=True), p,
                           invite=True)
        self.assertEqual((call.text, call.hint), ("@", "invite_hint"))

    def test_drafts_come_back(self):
        key = rules.draft_key(self.view)
        snap = rules.snapshot("half", "", "public", [], None, False, None)
        self.assertEqual(rules.keep(snap, {}, False), "save")
        self.view.save_draft(key, snap)
        back = rules.start(self.view, key)
        self.assertEqual((back.text, back.visibility, back.restored), ("half", "public", True))
        empty = rules.snapshot("  ", "", "public", [], None, False, None)
        self.assertEqual(rules.keep(empty, snap, True), "delete")
        self.assertEqual(rules.keep(snap, snap, False), "skip")

    def test_counter_tokens_poll(self):
        c = rules.count("hello #lowercasetag", "cw", 10, self.core.cfg)
        self.assertEqual((c.n, c.over), (21, True))
        self.assertEqual(rules.token_at_end("a #lin"), ("#", "lin"))
        self.assertEqual(rules.token_at_end("say @bob@soc"), ("@", "bob@soc"))
        self.assertEqual(rules.token_at_end("a:b"), (None, None))
        self.assertIsNone(rules.poll_data(True, ["one", " "], 300, False))
        self.assertEqual(rules.poll_data(True, ["a", "b"], 300, True)["options"], ["a", "b"])
        self.assertEqual(rules.put_alias("#abc/2 hi", "k9"), "#k9 hi")
        self.assertEqual(rules.more_people([("a@x", "")], [("A@x", ""), ("b@y", "B")]),
                         [("@a@x", "@a@x"), ("@b@y", "@b@y — B")])

    # ---- the command line ---------------------------------------------------------------
    def test_preview_and_history(self):
        alias = self.view.short_ids([self.view.by_id("001")])["001"]
        self.assertIn(alias, commands.preview(self.view, f"#{alias} hi"))
        self.assertIn("zz9", commands.preview(self.view, "#zz9 hi"))
        self.assertEqual(commands.preview(self.view, " "), "")
        h = commands.History()
        h.add("one")
        h.add("two")
        h.add("two")
        self.assertEqual((h.up(), h.up(), h.up(), h.down(), h.down()),
                         ("two", "one", "one", "two", ""))

    def test_unknown_alias_as_a_post_only_when_asked(self):
        cmds = commands.Commands(self.view)
        fut, msg = cmds.run("#zz9 hi")
        self.assertIsNone(fut)
        fut, _msg = cmds.run("#zz9 hi", unknown_as_post=True)
        fut.result()
        self.assertEqual(self.w.posted[-1][0], "#zz9 hi")
        fut, _msg = cmds.run("@nobody@nowhere.test")
        self.assertIsInstance(fut.result(), commands.Failed)

    # ---- a lane ---------------------------------------------------------------------------
    def test_a_lane_builds_with_the_divider_and_starts_at_it(self):
        self.w.add(status("003", BOB, minute=3, vis="public", text="new"), home=True)
        self.core.poll_once()
        self.view.mark_read(["001", "002"])
        lm = lanes.LaneModel(self.view, "home", lambda n: f"{n} new")
        built = lm.build(positioned=False)
        keys = [s.key for s in built.specs]
        self.assertEqual(built.unread, 1)
        self.assertEqual(keys[-2], lanes.SEPARATOR)
        self.assertEqual(built.specs[-2].extra["separator"], "1 new")
        self.assertEqual(lm.start(built.specs), (lanes.SEPARATOR, "top"))
        self.assertIn("short_id", built.specs[-1].extra)
        self.assertEqual(lm.filters, ["all", "posts", "chip:1", "chip:2", "chip:3", "unread"])
        lm.set_filter("unread")
        only = lm.build(positioned=False)
        self.assertEqual([s.post.id for s in only.specs], ["003"])
        self.assertTrue(lm.read(["003"]))

    def test_the_media_funnel_and_true_kinds(self):
        from fedtail.protocols.mastodon import adapter
        clip = {"id": "m", "type": "image", "url": "https://x/a.MP4?x=1",
                "preview_url": "", "description": ""}
        self.assertEqual(lanes.true_kind(adapter.media(clip)).kind, "video")
        f = lanes.MediaFilter()
        self.assertFalse(f.active())
        f.toggle("text", False)
        self.assertTrue(f.active())
        self.assertFalse(f.keeps(self.view.by_id("001")))  # text only
        f.reset()
        self.assertTrue(f.keeps(self.view.by_id("001")))

    def test_what_counts_as_seen(self):
        self.assertEqual(lanes.seen(10, 90, 0, 100), "read")
        self.assertEqual(lanes.seen(50, 150, 0, 100), "glimpsed")
        self.assertEqual(lanes.seen(50, 150, 0, 100, at_end=True), "read")
        self.assertEqual(lanes.seen(-200, 60, 0, 100), "read")      # taller, its end seen
        self.assertEqual(lanes.seen(-80, -10, 0, 100, glimpsed=True), "read")  # went past
        self.assertIsNone(lanes.seen(200, 300, 0, 100))

    # ---- what the Silence dialog and the announcements bar get -------------------------------
    def test_filters_people_announcements_as_the_model(self):
        self.core.add_filter("крипта", ["крипта", "nft"], "hide").result()
        (f,) = self.view.filters().result()
        self.assertEqual((f.title, f.words, f.action), ("крипта", ("крипта", "nft"), "hide"))
        self.core.mute("B").result()
        got = self.view.silenced_people().result()
        self.assertEqual([a.id for a in got.muted], ["B"])
        self.w.announcements = [{"id": "a1", "content": "<p>hi</p>", "read": False,
                                 "published_at": "2099-10-14T09:00:00.000Z",
                                 "reactions": [{"name": "👍", "count": 2, "me": False}]}]
        (a,) = self.view.announcements().result()
        self.assertEqual((a.id, a.published.year, a.reactions[0].count), ("a1", 2099, 2))
        from fedtail.frontends.common.announce import react
        after = react(a.reactions, "👍", True)
        self.assertEqual((after[0].count, after[0].me), (3, True))
        self.assertEqual(react(after, "👍", False)[0].count, 2)
        self.assertEqual([r.name for r in react((), "🎉", True)], ["🎉"])

    # ---- the split layout ------------------------------------------------------------------
    def test_the_input_line_of_the_split_layout(self):
        from fedtail.frontends.common import split
        bob = self.view.by_id("001")
        start = split.reply_start(self.view, bob)
        self.assertTrue(start.prefill.startswith("@bob"))
        self.assertEqual(start.whom.id, bob.author.id)
        self.assertEqual(split.private_start(bob.author).visibility, "direct")
        cfg = self.core.cfg
        self.assertEqual(split.command("#a3f hi", "", cfg), "#a3f hi")
        self.assertIsNone(split.command("@bob hi", "", cfg))
        self.assertIsNone(split.command("#a3f\nhi", "", cfg))
        self.assertIsNone(split.command(start.prefill, start.prefill, cfg))
        me = self.view.by_id("002").author
        self.assertIsNone(split.face("qip", me, me))
        self.assertEqual(split.face("agent", bob.author, me), me)
        self.assertEqual(split.other_side(self.view.by_id("002"), me, bob).id, bob.author.id)
        self.assertIsNone(split.other_side(None, me))
        self.assertIn("·", split.about_line(start.about, "public"))

    def test_the_roster_rows(self):
        from fedtail.frontends.common import roster
        from fedtail.model import RosterItem
        bob = self.view.by_id("001")
        lane = RosterItem("lane", "home", "Home", unread=2, total=5, last=bob)
        talk = RosterItem("talk", "001", "Bob", ids=("001",))
        person = RosterItem("person", "B", "Bob", who=bob.author)
        self.assertEqual([roster.row_key(x) for x in (lane, talk)], ["home", "talk/001"])
        self.assertEqual(roster.what("talk/001"), ("talk", "001"))
        self.assertEqual(roster.what("home"), ("lane", "home"))
        line, tip, status = roster.lines(lane, faces=True)
        self.assertIn("hello", line)
        self.assertTrue(status)
        self.assertEqual(roster.lines(person, faces=False)[0], "@" + bob.author.handle)
        self.assertEqual(roster.tip(person), "")
        look = dict(roster.LOOK, only_new=True)
        self.assertTrue(roster.hidden(talk, "", "", False, look))      # read: away
        self.assertFalse(roster.hidden(lane, line, "", False, look))
        self.assertTrue(roster.hidden(lane, line, "nothing like it", False, look))
        self.assertEqual(roster.read_ids(self.view, "talk/001", talk), ["001"])
        self.assertEqual(roster.look(self.view)["groups"], True)

    def test_results_reach_the_window(self):
        from concurrent.futures import Future

        from fedtail.frontends.common import results
        said = []
        bad = Future()
        bad.set_exception(TimeoutError("slow"))
        results.handle(bad, None, said.append)
        good = Future()
        good.set_result(1)
        with self.assertLogs("fedtail.frontends.common.results", "ERROR"):
            results.handle(good, lambda _r: 1 / 0, None, on_error=said.append)
        gone = Future()
        gone.set_result(1)
        results.handle(gone, lambda _r: (_ for _ in ()).throw(RuntimeError("deleted")), None,
                       on_error=said.append, gone=lambda e: isinstance(e, RuntimeError))
        self.assertEqual(said, ["slow", "ZeroDivisionError: division by zero"])

    def test_server_page_probe_table_profile_changes(self):
        from fedtail.frontends.common import server
        from fedtail.model import MyProfile, ServerInfo
        info = ServerInfo(title="Ex", domain="x.test", description="plain <words>",
                          rules=(("be nice", "really"),), about="<p>long</p>")
        page = server.server_html(info, lambda h: "[" + h + "]")
        self.assertIn("<h2>Ex</h2>", page)
        self.assertIn("[plain <words>]", page)  # "<" in it: HTML, the toolkit cleans it
        self.assertIn("<li>be nice<br><small>really</small></li>", page)
        md = server.probe_markdown("x.test", "today", [("polls", "yes")])
        self.assertTrue(md.startswith("x.test — today\n"))
        self.assertIn("| polls | yes |", md)
        me = self.view.by_id("002").author
        prof = MyProfile(me, bio="hi", fields=(("site", "x"),))
        flags = {"locked": me.locked, "bot": me.bot, "discoverable": bool(me.discoverable)}
        self.assertEqual(server.profile_changes(prof, me.name, "hi", [(" site", "x ")],
                                                flags), {})
        got = server.profile_changes(prof, "New", "hi", [("", "")], dict(flags, bot=True),
                                     avatar="/a.png")
        self.assertEqual(got, {"name": "New", "fields": [], "bot": True, "avatar": "/a.png"})

    def test_find(self):
        from fedtail.frontends.common import find
        lm = lanes.LaneModel(self.view, "home")
        specs = lm.build(positioned=True).specs
        self.assertEqual(len(find.hits(specs, "hello")), 1)
        self.assertEqual(find.hits(specs, "  "), [])
        self.assertEqual((find.step(-1, 3, 1), find.step(-1, 3, -1), find.step(2, 3, 1)),
                         (0, 2, 0))
        self.assertEqual(find.count_text("x", 0, 0), (i18n._("find_none"), True))
        self.assertEqual(find.count_text("x", 0, 0, everywhere=True, searched=False),
                         ("", False))


if __name__ == "__main__":
    unittest.main()
