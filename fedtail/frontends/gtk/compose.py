"""Writing a post in GTK: a new one, a reply, a quote, a call into a thread, or my post
corrected. The rules — which draft, what it starts with, the counter, completing
#tags and @names, when a draft is kept, a picture made to fit the server, the
languages offered — are common/compose.py's (the Qt editor asks there too); this is
the panel around them, as Qt's: over the lanes inside the main window (ui.compose =
"inline", the default — a new window can come up with another keyboard layout), or a
window of its own. Its parts: the text, the warning, who sees it, the language,
pictures with their descriptions or a poll; Close (the draft stays), Discard, Later,
Preview, Send.
"""

from __future__ import annotations

import logging

from ...i18n import _
from ...model import VISIBILITIES, Scheduled, real
from ...model.text import snippet
from ..common import compose as rules
from ..common import editorparts
from ..common import markup as rules_markup
from ..common.actions import vis_word
from .gi_setup import Gdk, GLib, GObject, Gtk, Pango, close_on_esc, focus_back, tip

log = logging.getLogger(__name__)

BIG_PCT = 90  # ⤡: this share of the main window


COVERED = ("mp4", "webm", "mov", "mp3", "ogg", "m4a", "flac")  # a cover goes with these


class ComposeWindow(Gtk.Box):
    """The editor. Inline, the window's overlay holds it; else a Gtk.Window does
    (self.host). close() closes either, keeping the draft."""

    def __init__(self, win, reply_to=None, invite=False, edit=None, quote=None, text=""):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.win, self.view = win, win.view
        self.cfg = win.cfg
        self.reply_to = real(reply_to) if reply_to is not None else None
        self.quote = real(quote) if quote is not None else None
        self.edit = real(edit) if edit is not None else None
        self.invite = bool(invite and self.reply_to)
        self.key = rules.draft_key(self.view, self.reply_to, self.quote, self.edit,
                                   self.invite)
        if not edit and self.cfg["ui"].get("compose", "inline") != "inline" and any(
                not c.on_way for c in win.editors(self.key)):
            self.key = self.view.free_draft(self.key)  # two windows never write one draft
        self.sent = False
        self.on_way = False  # being sent now
        self.closed = False
        self._kept = {}            # a draft's pictures and poll: kept as they were
        self._autosave = 0
        self.inline = self.cfg["ui"].get("compose", "inline") == "inline"
        self.host = None
        self.add_css_class("fedtail")
        self.add_css_class("ft-compose")
        for m in ("top", "bottom", "start", "end"):
            getattr(self, f"set_margin_{m}")(0)
        title = _("compose_edit") if self.edit else _("compose_invite") if self.invite \
            else _("compose_reply") if self.reply_to else _("compose_quote") if self.quote \
            else _("compose_new")
        self.title = title
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for m in ("top", "bottom", "start", "end"):
            getattr(inner, f"set_margin_{m}")(14)
        inner.set_vexpand(True)
        if self.inline:  # the title strip: ⤡ bigger / smaller, the title, ✕
            head = Gtk.Box(spacing=8)
            head.add_css_class("ft-compose-head")
            self.size_btn = Gtk.Button(label="⤡")
            self.size_btn.add_css_class("flat")
            tip(self.size_btn, _("compose_bigger_tip"))
            self.size_btn.connect("clicked", lambda _b: self._toggle_big())
            head.append(self.size_btn)
            t = Gtk.Label(label=title, xalign=0, hexpand=True)
            t.add_css_class("ft-lane-title")
            head.append(t)
            # dragged by its title strip anywhere in the window, kept there (01.12)
            tip(t, _("compose_move_tip"))
            t.set_cursor_from_name("move")
            drag = Gtk.GestureDrag.new()
            drag.connect("drag-begin", lambda _g, _x, _y: self._drag_begin())
            drag.connect("drag-update", lambda _g, dx, dy: self._drag_to(dx, dy))
            drag.connect("drag-end", lambda _g, dx, dy: self._drag_to(dx, dy, keep=True))
            t.add_controller(drag)
            twice = Gtk.GestureClick.new()
            twice.connect("pressed", lambda _g, n, _x, _y: n == 2 and self._centre())
            t.add_controller(twice)
            x = Gtk.Button(label="✕")
            x.add_css_class("flat")
            tip(x, _("close_tip") + " (Esc)")
            x.connect("clicked", lambda _b: self.ask_close())
            head.append(x)
            if editorparts.part_on(self.cfg, "title"):  # post.editor_parts: else no strip
                inner.append(head)
        box = inner
        about = self._about()
        if about:
            lab = Gtk.Label(label=about, xalign=0, wrap=True)
            lab.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            lab.add_css_class("ft-ctx")
            box.append(lab)
        self.cw = Gtk.Entry(placeholder_text=_("cw_placeholder"))
        self.cw.set_visible(False)
        box.append(self.cw)
        self.title_entry = Gtk.Entry(placeholder_text=_("compose_title"))  # Friendica's title
        tip(self.title_entry, _("compose_title_tip"))
        self.title_entry.set_visible(rules.title_field(self.view))
        box.append(self.title_entry)
        self.text = Gtk.TextView()
        self.text.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.text.set_vexpand(True)
        self.text.add_css_class("ft-body")
        self.text.add_css_class("ft-compose-text")
        for m in ("top", "bottom", "left", "right"):
            getattr(self.text, f"set_{m}_margin")(8)
        scroll = Gtk.ScrolledWindow()
        scroll.set_child(self.text)
        scroll.set_vexpand(True)
        scroll.add_css_class("ft-compose-frame")
        # a TextView has no placeholder: a quiet line over it while it's empty
        over = Gtk.Overlay()
        over.set_child(scroll)
        self.placeholder = Gtk.Label(
            label=_("text_placeholder_md") if self._markdown() else _("text_placeholder"),
            xalign=0, yalign=0, halign=Gtk.Align.START, valign=Gtk.Align.START)
        self.placeholder.add_css_class("ft-muted")
        self.placeholder.set_can_target(False)
        self.placeholder.set_margin_start(10)
        self.placeholder.set_margin_top(8)
        over.add_overlay(self.placeholder)
        over.set_vexpand(True)
        from . import markup
        from .markup import around
        from .markup import bar as format_bar
        # the bar by the text — what goes INTO the post: its marks, B I S code link quote
        # list (post.format_bar: at the side, above or below), and after a line what is
        # put in: a file, an emoji, a poll, a warning
        self.format_bar = format_bar(self.text, self.cfg, self._markdown(), held=True)
        self._build_inserts()
        # post.editor_parts: a left-out one is in no bar (it still holds its state)
        shown = [b for w, b in zip(("attach", "emoji", "poll", "cw"),
                                   (self.attach_btn, self.emoji_btn, self.poll_btn,
                                    self.cw_btn), strict=True)
                 if editorparts.part_on(self.cfg, w)]
        self.tool_bar = markup.tools(self.format_bar, self.cfg, shown) \
            if self.format_bar is not None or shown else None
        # a column that doesn't fit the text's height gives its insert group to a second
        # column on the other side of the text (_balance)
        self.side_bar = None
        self._split = False
        if self.tool_bar is not None and self.format_bar is not None \
                and self.tool_bar.place in rules_markup.VERTICAL:
            self.side_bar = markup.column()
            self.side_bar.holder.set_visible(False)
        self.sides = around(over, self.tool_bar, self.side_bar)
        box.append(self.sides)
        self._tick_key = None
        self.add_tick_callback(self._tick)
        self.suggest = Gtk.Label(xalign=0, wrap=True)  # what #tag or @name fits
        self.suggest.add_css_class("ft-muted")
        self.suggest.set_visible(False)
        box.append(self.suggest)
        # ♿ #tags all small: screen readers spell them as one word (post.camelcase_hint)
        self.camel = Gtk.Label(xalign=0, wrap=True)
        self.camel.add_css_class("ft-muted")
        self.camel.set_visible(False)
        box.append(self.camel)
        # post.char_counter = "off": the one thing said of the count, a text too long
        self.over = Gtk.Label(xalign=0, wrap=True)
        self.over.add_css_class("ft-newcomer")
        self.over.set_visible(False)
        box.append(self.over)
        # a private answer that brings someone new into the talk: said before it goes
        self.newcomer = Gtk.Label(xalign=0, wrap=True)
        self.newcomer.add_css_class("ft-newcomer")
        self.newcomer.set_visible(False)
        box.append(self.newcomer)
        # the attachments, and what is theirs alone: shown once there are any
        self.media_box = Gtk.Box(spacing=8)
        self.media_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                                  hexpand=True)  # a row per picture: name, description, ✕
        self.media_box.append(self.media_rows)
        theirs = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                         valign=Gtk.Align.START)
        # this post's pictures (post.picture_presets): a preset or one's own, the
        # settings untouched (100); the menu made anew each time it opens (as Qt's)
        self.pictures = ""
        self.pics_btn = Gtk.MenuButton(label=_("pics_choice", name=_("pics_as_set")))
        tip(self.pics_btn, _("pics_tip"))
        self.pics_btn.set_create_popup_func(lambda _b: self._pics_menu())
        # an edit keeps its pictures; post.picture_choice off: no chooser
        self.pics_btn.set_visible(self.edit is None and rules.picture_choice_on(self.cfg))
        theirs.append(self.pics_btn)
        self.sensitive_btn = Gtk.ToggleButton(label="🔞 " + _("sensitive_mark"))
        tip(self.sensitive_btn, _("sensitive_mark_tip"))
        self.sensitive_btn.set_visible(False)
        self.sensitive_btn.connect("toggled", lambda _b: self._changed())
        theirs.append(self.sensitive_btn)
        self.media_box.append(theirs)
        self.media_box.set_visible(False)
        box.append(self.media_box)
        self.media = []             # [[path, description entry, focus [x, y] or None]]
        self.covers = {}            # path of a video or a sound -> its cover picture's path
        self._cover_labels = {}     # path -> the label saying which cover
        self._media_names = {}      # id(media item) -> the label naming its file
        self._edit_btns = {}        # id(media item) -> its "Edit the picture…" button
        # edit: the post's attachments — [media id, description entry, focus, as they were]
        self.remote = []
        self.poll_box = self._build_poll()
        box.append(self.poll_box)

        # the bottom row — how the post GOES: from whom, who sees it, its language, when
        # (left); the rare things under ⋯, a look at it, Send (right). Wrapping onto a
        # second line in a narrow window (with ☺ Emoji it grew wider than a 1000 px
        # window, 17.11): the halves keep to their sides
        bar = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=False,
                          min_children_per_line=1, max_children_per_line=12,
                          column_spacing=6, row_spacing=6)
        # all accounts in one window: which one it goes from, its whole @name@server (as Qt)
        self.from_keys = []
        accounts, first = self.view.post_accounts(self.reply_to)
        if len(accounts) > 1 and not self.edit:
            self.from_keys = [k for k, _h in accounts]
            self.from_drop = Gtk.DropDown.new_from_strings(
                [_("post_from", acct=h) for _k, h in accounts])
            self.from_drop.set_selected(self.from_keys.index(first)
                                        if first in self.from_keys else 0)
            tip(self.from_drop, _("post_from_tip"))
            self._from_first = first

            def said(*_a):
                k = self.from_keys[self.from_drop.get_selected()]
                self._count()  # another server: its limit
                if self.reply_to is not None and k != self._from_first:
                    self.win.status(_("post_from_other", acct=accounts[
                        self.from_drop.get_selected()][1]))
            self.from_drop.connect("notify::selected", said)
            bar.append(self.from_drop)
        self._circles = rules.circle_choices(self.view)  # Friendica: my circles, as visibilities
        self.vis = Gtk.DropDown.new_from_strings(
            [vis_word(v) for v in VISIBILITIES] + [lab for _v, lab in self._circles])
        tip(self.vis, _("web_visibility"))
        if editorparts.part_on(self.cfg, "visibility"):
            bar.append(self.vis)
        self._langs = [""]
        self.lang = Gtk.DropDown.new_from_strings([_("lang_default")])
        tip(self.lang, _("lang_tip"))
        self._fill_languages()
        if editorparts.part_on(self.cfg, "language"):
            bar.append(self.lang)
        self.later_btn = Gtk.Button(label=_("schedule"))
        # the theme's clock, not the glyph ⏰ (an emoji font's, taller than the row: 01.12)
        from . import icons
        icons.dress(self.later_btn, "clock", self.win.theme, words=_("schedule"))
        tip(self.later_btn, _("schedule_tip"))
        self.later_btn.connect("clicked", lambda _b: self.ask_schedule())
        self.later_btn.set_visible(not self.edit and self.cfg["post"].get("schedule", True))
        bar.append(self.later_btn)
        # the count in the text field's own corner, bottom right (as Qt's)
        self.counter = Gtk.Label(halign=Gtk.Align.END, valign=Gtk.Align.END)
        self.counter.add_css_class("ft-muted")
        self.counter.set_can_target(False)
        self.counter.set_margin_end(14)
        self.counter.set_margin_bottom(6)
        over.add_overlay(self.counter)
        # a line of what happened (draft restored, saved…): there only when it says something
        self.hint = Gtk.Label(xalign=0, wrap=True)
        self.hint.add_css_class("ft-muted")
        self.hint.set_visible(False)
        self._hint_matters = False  # what is said now can't be left out (an error)
        self.hint.connect("notify::label", lambda lab, *_a: lab.set_visible(
            bool(lab.get_label()) and (self._hint_matters
                                       or editorparts.part_on(self.cfg, "hints"))))
        box.append(self.hint)
        row = Gtk.Box(spacing=6)
        # ⋯ — the rare things: this draft set aside, the ones waiting, thrown away, closed
        self.more_btn = Gtk.MenuButton()
        self.more_label = Gtk.Label(label="⋯")  # (a label of the button's own brings an arrow)
        self.more_btn.set_child(self.more_label)
        tip(self.more_btn, _("compose_more_tip"))
        self.more_menu = Gtk.Popover()
        menu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.more_menu.set_child(menu)
        self.more_btn.set_popover(self.more_menu)

        def item(label, words, call):
            b = Gtk.Button(label=label)
            b.add_css_class("flat")
            b.get_child().set_xalign(0)
            if words:
                tip(b, words)
            b.connect("clicked", lambda _b: (self.more_menu.popdown(), call()))
            menu.append(b)
            return b
        # "New draft": this text set aside in Drafts, a clean editor in its place
        self.shelve_btn = item(_("draft_shelve"), _("draft_shelve_tip"), self.shelve)
        self.shelve_btn.set_visible(bool(self.view.shelvable(self.key))
                                    and bool(self.cfg["post"].get("drafts_place")))
        # "Drafts (N)": the ones set aside, right here (they were in the ≡ menu only)
        self.drafts_btn = item("", _("drafts_waiting_tip"),
                               lambda: self.win.open_place("drafts"))
        menu.append(Gtk.Separator())
        self.discard_btn = item(_("discard"), "", self.discard)
        self.close_btn = item(_("close") + " (Esc)", _("close_tip"), self.ask_close)
        if editorparts.part_on(self.cfg, "more"):
            row.append(self.more_btn)
        self._drafts_count()
        if self.cfg["post"].get("preview", True):
            pv = Gtk.Button(label="👁")  # a look at it: its words in the tooltip
            tip(pv, _("preview") + ": " + _("preview_tip"))
            pv.connect("clicked", lambda _b: self.preview())
            self.preview_btn = pv
            row.append(pv)
        self.send_btn = Gtk.Button(label=_("send"))
        self.send_btn.add_css_class("suggested-action")
        self.send_btn.add_css_class("ft-primary")
        self.send_btn.connect("clicked", lambda _b: self.send())
        row.append(self.send_btn)
        bottom = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=False,
                             min_children_per_line=1, max_children_per_line=2,
                             column_spacing=8, row_spacing=6)
        bottom.add_css_class("ft-compose-bar")
        i = 0
        while (child := bar.get_child_at_index(i)) is not None:
            child.set_can_focus(False)  # the buttons inside take the focus
            # a hidden button (🔞 without pictures, 📊 in an edit) leaves no gap
            child.get_child().bind_property("visible", child, "visible",
                                            GObject.BindingFlags.SYNC_CREATE)
            i += 1
        bar.set_halign(Gtk.Align.START)
        row.set_halign(Gtk.Align.END)
        row.set_hexpand(True)
        bottom.append(bar)
        bottom.append(row)
        for child in (bottom.get_child_at_index(0), bottom.get_child_at_index(1)):
            child.set_can_focus(False)  # the buttons inside take the focus, not the halves
        bottom.get_child_at_index(1).set_hexpand(True)
        box.append(bottom)
        self.append(inner)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        # Tab, Ctrl+Enter, Ctrl+B/I/K: looked at before the text field takes them (it
        # puts in a tab character, a new line — the bubbling key never came here: no
        # completion, Ctrl+Enter never sent, 20–21.11)
        first = Gtk.EventControllerKey()
        first.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        first.connect("key-pressed", self._key_first)
        self.add_controller(first)
        self.view.prepare_completion()  # what #tags and @names complete from
        # pictures and files: dropped on the editor or pasted (Ctrl+V) — attachments;
        # the paste is looked at before the text field takes it as text
        from . import dropin
        dropin.add_drop(self, self._data_dir, self.add_paths)
        paste = Gtk.EventControllerKey()
        paste.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        paste.connect("key-pressed", self._paste_key)
        self.add_controller(paste)
        self.buffer = self.text.get_buffer()
        self._load(text)
        self.buffer.connect("changed", lambda _b: self._changed())
        self.cw.connect("changed", lambda _e: self._changed())
        self.vis.connect("notify::selected", lambda *_a: self._changed())
        self.lang.connect("notify::selected", lambda *_a: self._lang_picked())
        # spelling (core/spell.py): checked in the post's language, picked anew with it
        from .spellcheck import Spell
        self.spell = Spell(self, self.text)
        self.lang.connect("notify::selected", self.spell.repick)
        self._count()
        self._placeholder()
        if self.edit:
            self.attach_btn.set_sensitive(False)
            tip(self.attach_btn, _("edit_media_kept"))

    # ---- where it lives ---------------------------------------------------------------------
    def open(self):
        """Into the main window over the lanes (one editor at a time: an open one closes,
        its text kept as a draft), or into a window of its own."""
        win = self.win
        self._focus_was = win.get_focus()  # given back on closing
        win.composers = [c for c in getattr(win, "composers", ()) if not c.closed] + [self]
        if self.inline:
            old = getattr(win, "composer", None)
            if old is not None and not old.closed:
                old.close()
            win.composer = self
            self.add_css_class("ft-compose-panel")
            self.set_halign(Gtk.Align.FILL)
            self.set_valign(Gtk.Align.FILL)
            win.overlay.add_overlay(self)
            # placed anew when the window's size changes — not every frame: a tick
            # callback kept the frame clock going all the while the editor was open
            # (the processor awake on a laptop's battery, 21.11)
            self._watch = [win.connect(f"notify::{p}", lambda *_a: self._place_soon())
                           for p in ("default-width", "default-height", "maximized",
                                     "fullscreened")]
            self.connect("map", lambda *_a: self._place_soon())
            self._place()
        else:
            self.host = Gtk.Window(transient_for=win, title=self.title)
            self.host.set_default_size(620, 420)
            self.host.add_css_class("fedtail")
            self.host.set_child(self)
            self.host.connect("close-request", lambda _w: self._host_closed())
            self.host.present()
        self.text.grab_focus()
        GLib.idle_add(self._cursor_to_end)
        return self

    def _big(self):
        big = self.view.get_state("compose_big")
        if big:
            return BIG_PCT
        if big is False:
            return 0
        return min(100, int(self.cfg["ui"].get("compose_size", 0) or 0))

    def _toggle_big(self):
        self.view.set_state("compose_big", not self._big())
        self._place()

    def _place_soon(self):
        """_place once the window has its new size (a frame or two after it's asked),
        till it's the size it stays."""
        if getattr(self, "_placing", 0):
            return
        tries = [0]

        def again():
            before = (self.win.overlay.get_width(), self.win.overlay.get_height())
            self._place()
            tries[0] += 1
            if tries[0] < 20 and (before[0] <= 0 or tries[0] < 3 or before != getattr(
                    self, "_placed_for", None)):
                self._placed_for = before
                return GLib.SOURCE_CONTINUE
            self._placing = 0
            return GLib.SOURCE_REMOVE
        self._placing = GLib.timeout_add(50, again)

    def _place(self):
        """In the middle of the window: ui.compose_size per cent of it (⤡: 90), or at
        most 820 × 540 — following the window as it's resized."""
        parent = self.win.overlay
        w, h = parent.get_width(), parent.get_height()
        if w <= 0 or h <= 0:
            return GLib.SOURCE_CONTINUE
        pct = self._big()
        if pct:
            pw, ph = max(420, int(w * pct / 100) - 20), max(320, int(h * pct / 100) - 20)
        else:
            pw, ph = min(820, max(420, w - 80)), min(540, max(320, h - 120))
        pw, ph = min(pw, w), min(ph, h)
        mx, my = rules.panel_xy(self.view, w, h, pw, ph)
        if (self.get_margin_start(), self.get_margin_top()) != (mx, my) or \
                self.get_margin_end() != w - pw - mx or self.get_margin_bottom() != h - ph - my:
            self.set_margin_start(mx)
            self.set_margin_end(w - pw - mx)
            self.set_margin_top(my)
            self.set_margin_bottom(h - ph - my)
        return GLib.SOURCE_CONTINUE

    def _drag_begin(self):
        self._drag_from = (self.get_margin_start(), self.get_margin_top())

    def _drag_to(self, dx, dy, keep=False):
        """The title strip dragged: the panel follows (its margins in the overlay); let
        go — the place kept for the next one (common/compose.panel_moved)."""
        x0, y0 = getattr(self, "_drag_from", (self.get_margin_start(), self.get_margin_top()))
        parent = self.win.overlay
        w, h = parent.get_width(), parent.get_height()
        pw = w - self.get_margin_start() - self.get_margin_end()
        ph = h - self.get_margin_top() - self.get_margin_bottom()
        x, y = rules.panel_moved(self.view if keep else None, int(x0 + dx), int(y0 + dy),
                                 w, h, pw, ph)
        self.set_margin_start(x)
        self.set_margin_end(w - pw - x)
        self.set_margin_top(y)
        self.set_margin_bottom(h - ph - y)

    def _centre(self):
        rules.panel_centred(self.view)
        self._place()

    def ask_close(self):
        """The reader closes it (✕, Esc): with post.drafts_autosave off nothing is kept, so
        words typed are asked about first, as Qt does."""
        if self.closed or self.sent or not self.send_btn.get_sensitive() or \
                self.cfg["post"]["drafts_autosave"] or self._snapshot() == self.initial:
            self.close()
            return
        self.discard()

    def _host_closed(self):
        """Its own window closed by its X."""
        if not self.closed:
            self._closing()
            self.closed = True
        return False

    def close(self):
        """Close; whatever was typed waits as a draft."""
        if self.closed:
            return
        self._closing()
        self.closed = True
        if self.inline:
            for h in getattr(self, "_watch", ()):
                self.win.disconnect(h)
            self._watch = []
            if getattr(self, "_placing", 0):
                GLib.source_remove(self._placing)
                self._placing = 0
            parent = self.get_parent()
            if parent is not None:
                self.win.overlay.remove_overlay(self)
            if getattr(self.win, "composer", None) is self:
                self.win.composer = None
            focus_back(self.win, getattr(self, "_focus_was", None))
        elif self.host is not None:
            host, self.host = self.host, None
            host.destroy()

    def _away(self, away):
        """Out of sight while the post goes in the background (or back: it failed)."""
        (self.host or self).set_visible(not away)

    def _markdown(self):
        try:
            return bool(self.view.markdown)
        except Exception:  # noqa: BLE001 — not connected yet
            return False

    def _placeholder(self):
        self.placeholder.set_visible(not self._text())

    # ---- the language ------------------------------------------------------------------
    def _fill_languages(self):
        """"As in settings" first, then post.languages and post.language, then any added
        by hand; "Another language…" at the bottom."""
        added = list(self.view.get_state("languages_added", []) or [])
        self._langs = [""] + rules.languages(self.cfg, added) + [rules.OTHER_LANG]
        labels = [_("lang_default")] + [rules.language_label(c) for c in self._langs[1:-1]] \
            + [_("lang_other")]
        self.lang.set_model(Gtk.StringList.new(labels))
        self._set_language(self.cfg["post"].get("language") or "")

    def _set_language(self, code):
        code = code or ""
        if code not in self._langs:
            self._langs.insert(len(self._langs) - 1, code)
            model = self.lang.get_model()
            model.splice(len(self._langs) - 2, 0, [rules.language_label(code)])
        self._lang_before = self._langs.index(code)
        self.lang.set_selected(self._lang_before)

    def language(self):
        i = self.lang.get_selected()
        code = self._langs[i] if 0 <= i < len(self._langs) else ""
        return "" if code == rules.OTHER_LANG else code

    def _lang_picked(self):
        i = self.lang.get_selected()
        if i >= len(self._langs) or self._langs[i] != rules.OTHER_LANG:
            self._lang_before = i
            self._changed()
            return
        from . import dialogs

        def got(code):
            code = code.strip().lower()
            if not rules.LANG_CODE.fullmatch(code):
                self.lang.set_selected(self._lang_before)
                return
            added = list(self.view.get_state("languages_added", []) or [])
            if code not in added:
                self.view.set_state("languages_added", added + [code])
                log.info("compose: language %s added to the list", code)
            self._set_language(code)
            self._changed()
        self.lang.set_selected(self._lang_before)
        dialogs.ask_text(self.get_root(), _("lang_other_title"), _("lang_other_ask"), got)

    # ---- this post's pictures -----------------------------------------------------------
    def _pics_menu(self):
        """The popover of "Pictures:": as set, the presets (this one marked), one's own."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for m in ("start", "end", "top", "bottom"):
            getattr(box, "set_margin_" + m)(6)
        pop = Gtk.Popover()
        first = None
        for choice, label in rules.picture_menu(self.cfg):
            c = Gtk.CheckButton(label=label)
            if first is None:
                first = c
            else:
                c.set_group(first)
            c.set_active(choice == self.pictures)

            def picked(b, choice=choice):
                if b.get_active() and choice != self.pictures:
                    pop.popdown()
                    self.set_pictures(choice)
            c.connect("toggled", picked)
            box.append(c)
        own = Gtk.Button(label=_("pics_own"))
        own.add_css_class("flat")

        def ask(_b):
            pop.popdown()
            self._pics_own()
        own.connect("clicked", ask)
        box.append(own)
        pop.set_child(box)
        self.pics_btn.set_popover(pop)
        return pop

    def _pics_own(self):
        """One's own ("jpeg 70 480"), asked as a line; not understood — said, kept as was."""
        from . import dialogs

        def got(text):
            text = " ".join((text or "").split())
            if text and rules.picture_choice(self.cfg, text) is None:
                self._say(_("pics_bad", text=text), True)
                return
            self.set_pictures(text)
        dialogs.ask_text(self.get_root(), _("pics_own").rstrip("…"), _("pics_own_q"), got,
                         text=self.pictures, allow_empty=True)

    def set_pictures(self, choice):
        """This post's pictures: a preset's name, one's own ("jpeg 70 480"), "" — as set."""
        self.pictures = choice or ""
        self.pics_btn.set_label(_("pics_choice",
                                  name=rules.picture_label(self.cfg, self.pictures)))
        self._changed()

    # ---- what it starts with -------------------------------------------------------------
    def _about(self):
        if self.edit:
            return _("edit") + ": " + snippet(self.edit, 80)
        if self.reply_to:
            return "↩ @" + self.reply_to.author.handle + ": " + snippet(self.reply_to, 80)
        if self.quote:
            return "❝ @" + self.quote.author.handle + ": " + snippet(self.quote, 80)
        return ""

    def _clear(self):
        """Back to a bare editor: no text, warning, pictures, poll."""
        self.buffer.set_text("")
        self._set_cw("")
        self.title_entry.set_text("")
        child = self.media_rows.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.media_rows.remove(child)
            child = nxt
        self.media.clear()
        self.remote.clear()
        self.covers.clear()
        self._cover_labels.clear()
        self._kept = {}
        self.sensitive_btn.set_active(False)
        self.poll_btn.set_active(False)
        for e in self.poll_options:
            e.set_text("")
        self.poll_multiple.set_active(False)
        self.poll_time.set_selected(4)  # a day
        self._media_or_poll()

    def reload(self):
        """The editor shows what the store holds now under its key (Drafts → Open moved a
        set-aside draft there): what was typed is set aside, not saved over it."""
        if self._autosave:
            GLib.source_remove(self._autosave)
            self._autosave = 0
        rules.spare(self.view, self.key, self._snapshot())
        self._clear()
        self._load("")
        self._cursor_to_end()

    def shelve(self):
        """"New draft": this text kept now, set aside in Drafts under a name of its own,
        and the editor made clean (so its autosave keeps nothing empty)."""
        if self.sent or self.on_way or self.edit or not self.view.shelvable(self.key):
            return
        if self._autosave:
            GLib.source_remove(self._autosave)
            self._autosave = 0
        self.save_draft(keep=True)
        new = self.view.shelve_draft(self.key)
        if not new and self.buffer.props.text.strip():
            return  # (not kept: not cleared either)
        self._clear()
        self.initial = self._snapshot()
        self._say(_("draft_shelved") if new else "")
        self._drafts_count()
        self.text.grab_focus()

    def _drafts_count(self):
        """How many drafts wait besides this one (the core's count): none — no button."""
        n = self.view.drafts_waiting(self.key)
        self.drafts_btn.set_label(_("drafts_waiting", n=n))
        self.drafts_btn.get_child().set_xalign(0)
        self.drafts_btn.set_visible(n > 0)
        self.more_label.set_label(f"⋯ {n}" if n else "⋯")  # (they wait: said on the button)

    def _say(self, text, matters=False):
        """The line under the text. post.editor_parts without "hints": only what matters
        (an error, a limit) is shown, the general tips are not."""
        self._hint_matters = matters
        self.hint.set_text(text)
        self.hint.set_visible(bool(text) and (matters or editorparts.part_on(self.cfg, "hints")))

    def _insert(self, name, glyph, words, button, checkable=False):
        """A button of the bar by the text: the theme's picture (or its glyph), its
        words in the tooltip."""
        from . import icons
        b = button
        b.add_css_class("flat")
        if isinstance(b, Gtk.MenuButton):
            b.set_always_show_arrow(False)  # the picture alone
        tip(b, words)
        if not icons.dress(b, name, self.win.theme, glyph=glyph) \
                and isinstance(b, Gtk.MenuButton):
            b.set_child(Gtk.Label(label=glyph))  # (its label would bring an arrow along)
        return b

    def _build_inserts(self):
        """What is put into the post, for the bar by the text: a file, an emoji, a poll,
        a warning — pictures of one size, the words in their tooltips."""
        self.attach_btn = self._insert("attach", "📎\ufe0e", _("attach"), Gtk.Button())
        self.attach_btn.connect("clicked", lambda _b: self.attach())
        # ☺ the standard emoji and the server's, in a popover (gtk/emoji.py)
        from .emoji import EmojiPicker
        self.emoji_btn = self._insert("emoji", "☺", _("emoji_pick_tip"), Gtk.MenuButton())
        self.emoji_pop = EmojiPicker(self.win, self._emoji_picked)
        self.emoji_btn.set_popover(self.emoji_pop)
        self.poll_btn = self._insert("poll", "📊\ufe0e", _("poll_add") + ": "
                                     + _("poll_add_tip"), Gtk.ToggleButton())
        self.poll_btn.connect("toggled", lambda b: self._toggle_poll(b.get_active()))
        self.poll_btn.set_visible(not self.edit and rules.poll_offered(self.view))
        self.cw_btn = self._insert("warning", "⚠", _("cw_add") + ": " + _("cw_add_tip"),
                                   Gtk.ToggleButton())
        self.cw_btn.connect("toggled", lambda b: self._toggle_cw(b.get_active()))

    def _tick(self, _w, _clock):
        """Once a frame: did what decides the columns change (the height of the text's
        row, the strip, the poll, the warning field showing or hiding)?"""
        key = (self.sides.get_height(), self.media_box.get_visible(),
               self.poll_box.get_visible(), self.cw.get_visible(),
               self.poll_btn.get_visible())
        if key != self._tick_key:
            self._tick_key = key
            self._balance()
        return GLib.SOURCE_CONTINUE

    def _balance(self):
        """One column while it fits the height the text has; when it doesn't (a low
        window, an attachment's strip, a poll), what is put in goes to a column on the
        other side of the text, and back when there is room again."""
        if self.side_bar is None:
            return
        from . import markup
        room = self.sides.get_height()
        if room <= 0:
            return
        split = markup.needs(self.tool_bar) > room
        if split == self._split:
            return
        self._split = split
        bar, side = self.tool_bar, self.side_bar
        for b in [bar.line] + bar.inserts:
            if b.get_parent() is not None:
                b.get_parent().remove(b)
        if split:
            for b in bar.inserts:
                side.append(b)
        else:
            for b in [bar.line] + bar.inserts:
                bar.append(b)
        bar.line.set_visible(not split and bool(bar.buttons))
        side.holder.set_visible(split)

    def _emoji_picked(self, text):
        """A click in the picker: the character, or ":code: ", at the cursor."""
        self.buffer.insert_at_cursor(text)
        self.text.grab_focus()

    def _load(self, start_text):
        self._at = None  # where the cursor starts (a reply's, past its mention), else the end
        if self.edit:
            self._load_edit()
            return
        st = rules.start(self.view, self.key, self.reply_to, start_text, self.invite)
        self.buffer.set_text(st.text)
        self._at = st.cursor
        if st.cursor is not None:  # a reply: after the mention, before the copy
            self.buffer.place_cursor(self.buffer.get_iter_at_offset(st.cursor))
        self._set_cw(st.cw)
        self._set_vis(st.visibility)
        self._kept = {}
        if st.language:
            self._set_language(st.language)
        from pathlib import Path
        for path, desc, *rest in st.media:
            if Path(path).exists():
                self._add_media(path, desc, rest[0] if rest else None)
                if len(rest) > 1 and rest[1] and Path(rest[1]).exists():
                    self.pick_cover(path, rest[1])
        self.sensitive_btn.set_active(st.sensitive)
        self.title_entry.set_text(st.title)
        if st.pictures:
            self.set_pictures(st.pictures)
        if st.poll:
            self.poll_btn.set_visible(True)  # to be taken off where the server has none
            self.poll_btn.set_active(True)
            for e, text in zip(self.poll_options, st.poll.get("options", []), strict=False):
                e.set_text(text)
            secs = [t for t, _k in rules.POLL_TIMES]
            if st.poll.get("expires_in") in secs:
                self.poll_time.set_selected(secs.index(st.poll["expires_in"]))
            self.poll_multiple.set_active(bool(st.poll.get("multiple")))
        if st.hint:
            self._say(_(st.hint))
        self.initial = self._snapshot()

    def _load_edit(self):
        for m in self.edit.media:  # their words and focus can change; they stay
            self._add_remote(m)
        self._set_vis(self.edit.visibility)
        self.vis.set_sensitive(False)
        d = self.view.get_draft(self.key)
        if d:
            self.buffer.set_text(d.get("text", ""))
            self._set_cw(d.get("cw", ""))
            self._say(_("draft_restored"))
            self.initial = self._snapshot()
            return
        self.text.set_sensitive(False)
        self._say(_("loading"))
        self.initial = self._snapshot()

        def got(src):
            text, warning = src
            self.text.set_sensitive(True)
            self.buffer.set_text(text)
            self._set_cw(warning)
            self._say(_("edit_hint"))
            self.initial = self._snapshot()
        self.win.call(self.view.source(self.edit), got,
                      lambda e: (self.text.set_sensitive(True),
                                 self._say(_("load_failed", err=e), True)))

    def fill(self, text, warning="", visibility=None, language=None):
        """Put a redrafted post in."""
        self.buffer.set_text(text or "")
        self._set_cw(warning or "")
        if visibility:
            self._set_vis(visibility)
        if language:
            self._set_language(language)

    def _set_cw(self, text):
        """The warning's text; its field shown when there is one — or always, with
        post.cw_field (as Qt's)."""
        self.cw.set_text(text or "")
        shown = bool(text) or bool(self.cfg["post"].get("cw_field"))
        self.cw_btn.set_active(shown)
        self.cw.set_visible(shown)

    def _set_vis(self, vis):
        if vis in VISIBILITIES:
            self.vis.set_selected(VISIBILITIES.index(vis))
            return
        known = [v for v, _l in self._circles]
        if rules.is_circle(vis) and vis not in known:  # gone: the narrowest
            self.vis.set_selected(len(VISIBILITIES) - 1)
            return
        self.vis.set_selected(len(VISIBILITIES) + known.index(vis) if vis in known else 2)

    def _toggle_cw(self, on):
        self.cw.set_visible(on)
        if on:
            self.cw.grab_focus()

    def _cursor_to_end(self):
        """The cursor where typing starts: a reply's after its mention, before the copy
        (post.reply_mentions = "cc": it went to the end, past the copy, 13.12), else the
        end."""
        at = getattr(self, "_at", None)
        self.buffer.place_cursor(self.buffer.get_end_iter() if at is None
                                 else self.buffer.get_iter_at_offset(at))
        return GLib.SOURCE_REMOVE

    # ---- state -------------------------------------------------------------------------
    def _text(self):
        return self.buffer.get_text(self.buffer.get_start_iter(), self.buffer.get_end_iter(),
                                    False)

    def visibility(self):
        """The chooser's value: one of VISIBILITIES, or a circle (rules.CIRCLE + id)."""
        at = self.vis.get_selected()
        if at >= len(VISIBILITIES):
            return self._circles[at - len(VISIBILITIES)][0]
        return VISIBILITIES[at]

    def _vis_label(self):
        """The chooser's words for what is picked (a circle: "Circle: name")."""
        at = self.vis.get_selected()
        if at >= len(VISIBILITIES):
            return self._circles[at - len(VISIBILITIES)][1]
        return vis_word(VISIBILITIES[at])

    def post_title(self):
        """The title's words ("" — none, or the field is hidden: the server has no titles)."""
        return self.title_entry.get_text().strip() if self.title_entry.get_visible() else ""

    def _media_list(self):
        out = []
        for path, e, f in self.media:
            entry = [path, e.get_text().strip()]
            cover = self.covers.get(path)
            if f or cover:
                entry.append(list(f) if f else None)
            if cover:
                entry.append(cover)
            out.append(entry)
        return out

    def media_changes(self):
        """Edit: {media id: (description, focus)} of the post's attachments whose words or
        focus point were changed here."""
        out = {}
        for item in self.remote:
            mid, e, focus, was = item
            now = (e.get_text().strip(), tuple(round(float(x), 2) for x in focus)
                   if focus else None)
            if now != was:
                out[mid] = now
        return out

    def _add_remote(self, m):
        """An attachment of the post being edited: its description (and a picture's focus
        point, its preview being at hand) can be changed; it can't go or be replaced."""
        row = Gtk.Box(spacing=6)
        row.append(Gtk.Label(label=("🖼 " if m.kind == "image" else "🎞 ") + _("alt_title"),
                             xalign=0))
        alt = Gtk.Entry(placeholder_text=_("alt_prompt"))
        alt.set_text(m.alt or "")
        alt.set_hexpand(True)
        alt.connect("changed", lambda _e: self._changed())
        row.append(alt)
        focus = list(m.focus) if m.focus else None
        item = [m.ref.id, alt, focus,
                ((m.alt or "").strip(), tuple(round(float(x), 2) for x in focus)
                 if focus else None)]
        images = getattr(self.win, "images", None)
        local = images.local(m.preview or m.url) if images is not None and \
            m.kind == "image" else None
        if local and self.cfg["post"].get("focus_point", True):
            aim = Gtk.Button(label="◎")
            aim.add_css_class("flat")
            tip(aim, _("focus_tip"))
            aim.connect("clicked", lambda _b: self._focus_remote(item, local))
            row.append(aim)
        self.remote.append(item)
        self.media_rows.append(row)

    def _focus_remote(self, item, local):
        from .focus import FocusDialog

        def done(desc, focus):
            item[1].set_text(desc)
            item[2] = focus
            self._changed()
        return FocusDialog(self.get_root(), local, item[1].get_text(), item[2], done)

    def pick_cover(self, path, file=None):
        """A cover picture for the video or the sound at path: file, or asked."""
        if file:
            self.covers[path] = file
            self._cover_labels[path].set_text(_("media_cover_set",
                                                name=file.rsplit("/", 1)[-1]))
            self._changed()
            return
        dlg = Gtk.FileDialog(title=_("media_cover"))
        flt = Gtk.FileFilter()
        flt.set_name(_("media_cover"))
        for ext in ("jpg", "jpeg", "png", "webp", "gif"):
            flt.add_suffix(ext)
        from gi.repository import Gio
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dlg.set_filters(filters)

        def done(d, res):
            try:
                f = d.open_finish(res)
            except GLib.Error:
                return  # cancelled
            if f is not None and f.get_path():
                self.pick_cover(path, f.get_path())
        dlg.open(self.get_root(), None, done)

    def poll_data(self):
        secs = rules.POLL_TIMES[self.poll_time.get_selected()][0]
        return rules.poll_data(self.poll_btn.get_active(),
                               [e.get_text() for e in self.poll_options], secs,
                               self.poll_multiple.get_active())

    def _snapshot(self):
        return rules.snapshot(self._text(), self.cw.get_text(), self.visibility(),
                              self._media_list(), self.language() or None,
                              self.sensitive_btn.get_active(), self.poll_data(),
                              self.pictures, self.title_entry.get_text())

    # ---- pictures and a poll -------------------------------------------------------------
    def attach(self):
        """Pick files (Gtk.FileDialog: the desktop's own picker, portal or not)."""
        dlg = Gtk.FileDialog(title=_("media_files"))
        flt = Gtk.FileFilter()
        flt.set_name(_("media_files"))
        for ext in rules.MEDIA_EXT:
            flt.add_suffix(ext.lstrip("."))
        from gi.repository import Gio
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dlg.set_filters(filters)

        def done(d, res):
            try:
                files = d.open_multiple_finish(res)
            except GLib.Error:
                return  # cancelled
            for i in range(files.get_n_items()):
                path = files.get_item(i).get_path()
                if path:
                    self._add_media(path)
        dlg.open_multiple(self.get_root(), None, done)

    def _data_dir(self):
        return self.view.paths.data_dir

    def add_paths(self, paths):
        """Files in as attachments (a drop, a paste, a drop on the window), each once.
        An edit takes none (it sends no new pictures: shown, they went nowhere): it says
        so instead."""
        if self.edit:
            if paths:
                self._say(_("edit_media_kept"))
            return
        known = {m[0] for m in self.media}
        for path in paths:
            if path not in known:
                known.add(path)
                self._add_media(path)

    def _paste_key(self, _ctl, keyval, _code, state):
        from gi.repository import Gdk

        from . import dropin
        if not state & Gdk.ModifierType.CONTROL_MASK or keyval not in (Gdk.KEY_v, Gdk.KEY_V):
            return False
        if state & Gdk.ModifierType.SHIFT_MASK:
            return False  # Ctrl+Shift+V: always as text
        return dropin.paste(self, self._data_dir, self.add_paths,
                            as_text=self.buffer.insert_at_cursor)

    def _add_media(self, path, desc="", focus=None):
        from pathlib import Path
        limit = getattr(self.view.caps, "max_media", 4) or 4
        if len(self.media) >= limit:
            self._say(_("media_limit", n=limit), True)
            return
        row = Gtk.Box(spacing=6)
        name = Gtk.Label(label="🖼 " + Path(path).name, xalign=0)
        row.append(name)
        alt = Gtk.Entry(placeholder_text=_("alt_prompt"))
        alt.set_text(desc or "")
        alt.set_hexpand(True)
        alt.connect("changed", lambda _e: self._changed())
        row.append(alt)
        item = [path, alt, list(focus) if focus else None]
        self._media_names[id(item)] = name
        picture = path.lower().rsplit(".", 1)[-1] in ("png", "jpg", "jpeg", "gif", "webp")
        if picture and self.cfg["post"].get("focus_point", True):
            aim = Gtk.Button(label="◎")  # where on the picture the main thing is (Qt's)
            aim.add_css_class("flat")
            tip(aim, _("focus_tip"))
            aim.connect("clicked", lambda _b: self._focus_dialog(item))
            row.append(aim)
        if picture and self._can_edit(path) and self._picture_edit_on():
            # post.picture_edit_button: the editor where it can be seen
            edit_btn = Gtk.Button(label="✎ " + _("img_edit"))
            edit_btn.add_css_class("flat")
            tip(edit_btn, _("img_edit_tip"))
            edit_btn.connect("clicked", lambda _b: self.edit_picture(item))
            self._edit_btns[id(item)] = edit_btn
            row.append(edit_btn)
        elif picture and not self.cfg["post"].get("focus_point", True) \
                and self._can_edit(path):  # no focus point: the editor all the same
            pen = Gtk.Button(label="✎")
            pen.add_css_class("flat")
            tip(pen, _("img_edit_tip"))
            pen.connect("clicked", lambda _b: self._focus_dialog(item))
            row.append(pen)
        right = Gtk.GestureClick.new()  # a right click on the row: description, editor
        right.set_button(3)
        right.connect("pressed", lambda _g, _n, x, y: self._row_menu(item, row, x, y))
        row.add_controller(right)
        if path.lower().rsplit(".", 1)[-1] in COVERED:  # a video or a sound: a cover
            cover = Gtk.Button(label=_("media_cover"))
            cover.add_css_class("flat")
            tip(cover, _("media_cover_tip"))
            cover.connect("clicked", lambda _b: self.pick_cover(path))
            row.append(cover)
            label = Gtk.Label(label="", xalign=0)
            label.add_css_class("ft-muted")
            self._cover_labels[path] = label
            row.append(label)
        rm = Gtk.Button(label="✕")
        rm.add_css_class("flat")
        tip(rm, _("detach"))
        rm.connect("clicked", lambda _b: self._remove_media(item, row))
        row.append(rm)
        self.media.append(item)
        self.media_rows.append(row)
        self._media_or_poll()
        self._changed()

    def insert_quote(self, text, whole=False, at_end=False):
        """`text` in as a quote (post.quote_prefix) where the cursor is (at_end: after
        what's there), the cursor after it, ready for the answer — as Qt's."""
        from ...model.text import join_quote, quote_lines
        q = quote_lines(text, self.cfg["post"].get("quote_prefix", "> ") or "> ",
                        strip_mentions=whole)
        if not q:
            return
        buf = self.buffer
        it = buf.get_end_iter() if at_end else buf.get_iter_at_mark(buf.get_insert())
        before = buf.get_text(buf.get_start_iter(), it, False)
        buf.insert(it, join_quote(before, q) + q)
        buf.place_cursor(it)
        self.text.grab_focus()

    def _picture_edit_on(self):
        """post.picture_edit_button (and the editor itself): the button by the pictures."""
        from ..common import imageedit
        return imageedit.button_on(self.cfg)

    def _row_menu(self, item, row, x=0, y=0):
        """The right-click menu of an attached picture: its description, the editor."""
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        def entry(label, call, tooltip=None):
            b = Gtk.Button(label=label, halign=Gtk.Align.FILL)
            b.add_css_class("flat")
            if tooltip:
                tip(b, tooltip)
            b.connect("clicked", lambda _b: (pop.popdown(), call()))
            box.append(b)
            return b
        entry(_("alt_title") + "…", lambda: self._focus_dialog(item))
        if self._can_edit(item[0]):
            self.row_edit_item = entry(_("img_edit"), lambda: self.edit_picture(item),
                                       _("img_edit_tip"))
        pop.set_child(box)
        pop.set_parent(row)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        pop.set_pointing_to(rect)
        pop.connect("closed", lambda p: GLib.idle_add(p.unparent))
        self.row_menu = pop
        pop.popup()
        return pop

    def edit_picture(self, item=None):
        """The picture editor straight away, on `item` (else the first picture that can be
        edited); done — the attachment is its edited copy."""
        from pathlib import Path

        from ..common import imageedit
        from .imageedit import ImageEditDialog
        if item is None:
            item = next((m for m in self.media if self._can_edit(m[0])), None)
        if item is None or not self._can_edit(item[0]):
            return None
        path = item[0]
        folder = imageedit.edit_folder(self.cfg, self.view.paths.cache_dir, path)

        def done(edit):
            new = imageedit.apply(path, edit, folder)
            if new == path:
                return
            item[0] = new
            item[2] = None  # a crop moved the focus point
            name = self._media_names.get(id(item))
            if name is not None:
                name.set_text("🖼 " + Path(new).name)
            self._changed()
        self.picture_editor = ImageEditDialog(self.get_root(), path, done)
        return self.picture_editor

    def _can_edit(self, path):
        """Can "Edit the picture…" be offered for path (a still picture, Pillow)?"""
        from ..common import imageedit
        from ..common.compose import picture_kind
        return bool(picture_kind(path)) and imageedit.enabled(self.cfg)  # post.picture_editor

    def _focus_dialog(self, item):
        """The picture's description and focus point — and "Edit the picture…": done,
        the attachment is its edited copy (the file picked stays as it was)."""
        from pathlib import Path

        from ..common import imageedit
        from .focus import FocusDialog

        def done(desc, focus):
            if dlg.path != item[0]:  # edited: its copy goes
                item[0] = dlg.path
                name = self._media_names.get(id(item))
                if name is not None:
                    name.set_text("🖼 " + Path(dlg.path).name)
            item[1].set_text(desc)
            item[2] = focus
            self._changed()
        dlg = FocusDialog(self.get_root(), item[0], item[1].get_text(), item[2], done,
                          edit_folder=imageedit.edit_folder(self.cfg, self.view.paths.cache_dir,
                                                            item[0]),
                          with_focus=self.cfg["post"].get("focus_point", True))
        return dlg

    def _remove_media(self, item, row):
        self.media.remove(item)
        self._media_names.pop(id(item), None)
        self.covers.pop(item[0], None)
        self.media_rows.remove(row)
        self._media_or_poll()
        self._changed()

    def _build_poll(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.set_visible(False)
        n = getattr(getattr(self.view, "caps", None), "max_poll_options", 4) or 4
        self.poll_options = []
        for i in range(max(2, min(n, 8))):
            e = Gtk.Entry(placeholder_text=_("poll_option", n=i + 1))
            e.connect("changed", lambda _e: self._changed())
            self.poll_options.append(e)
            box.append(e)
        row = Gtk.Box(spacing=6)
        self.poll_time = Gtk.DropDown.new_from_strings([_(k) for _t, k in rules.POLL_TIMES])
        self.poll_time.set_selected(4)  # a day
        row.append(self.poll_time)
        self.poll_multiple = Gtk.CheckButton(label=_("poll_several"))
        row.append(self.poll_multiple)
        box.append(row)
        return box

    def _toggle_poll(self, on):
        self.poll_box.set_visible(on)
        self._media_or_poll()
        self._changed()

    def _media_or_poll(self):
        """A server takes pictures or a poll, not both: one closes the other's door."""
        has_media = bool(self.media)
        self.poll_btn.set_sensitive(not has_media and not self.edit)
        self.attach_btn.set_sensitive(not self.poll_btn.get_active() and not self.edit)
        self.sensitive_btn.set_visible(has_media)
        self.media_box.set_visible(bool(self.media or self.remote))  # the strip

    def _changed(self):
        self._placeholder()
        self._count()
        self._suggest()
        if self.cfg["post"]["drafts_autosave"]:
            if self._autosave:
                GLib.source_remove(self._autosave)
            from ..common.compose import autosave_ms
            self._autosave = GLib.timeout_add(autosave_ms(self.cfg), self._autosave_now)

    def _autosave_now(self):
        self._autosave = 0
        self.save_draft()
        return GLib.SOURCE_REMOVE

    def save_draft(self, keep=False):
        """keep: whatever post.drafts_autosave says (it is being sent, or closed)."""
        if self.sent or self.on_way:  # (the core has it: the key is anybody's meanwhile)
            return
        snap = self._snapshot()
        kept = bool(self.view.get_draft(self.key))
        if snap == self.initial and (kept or not keep):
            return  # opened, not touched: not written anew
        what = rules.keep(snap, self.initial, kept)
        if what == "delete":
            self.view.delete_draft(self.key)
            self.initial = {}  # the same words typed anew are new: no draft has them
        elif what == "save":
            self.view.save_draft(self.key, snap, keep=keep)
            if keep or self.cfg["post"]["drafts_autosave"]:
                self.initial = snap  # this is what is kept now
                self._say(_("draft_saved"))

    def _count(self):
        # the server's limit — of the account it goes from (all accounts in one, 08.11)
        try:
            limit = self.view.post_limit(
                self.from_keys[self.from_drop.get_selected()] if self.from_keys else None,
                self.reply_to)
        except Exception:  # noqa: BLE001
            limit = 500
        c = rules.count(self._text(), self.cw.get_text(), limit, self.cfg,
                        reply_to=self.reply_to,
                        visibility=rules.visibility_args(self.visibility())[0],
                        me=self.view.me)
        self.newcomer.set_visible(bool(c.newcomers))
        if c.newcomers:
            self.newcomer.set_text(_("dm_newcomer_typed", who=", ".join(c.newcomers)))
        text = (_("chain_count", n=c.parts) + " · " if c.parts > 1 else "") + f"{c.n} / {c.limit}"
        self.counter.set_text(text)
        (self.counter.add_css_class if c.over else self.counter.remove_css_class)("error")
        # post.char_counter: the count itself, or — over the limit with no count — a line
        self.counter.set_visible(editorparts.counter_shown(self.cfg, c))
        said = editorparts.over_warning(self.cfg, c)
        self.over.set_text(said)
        self.over.set_visible(bool(said))
        flat = c.flat_tags if self.cfg["post"].get("camelcase_hint", True) else []
        self.camel.set_visible(bool(flat))
        if flat:
            self.camel.set_text(_("camel_hint", tags=", ".join("#" + t for t in flat[:3])))

    def _suggest(self):
        """What fits the #tag, @name or :emoji: before the cursor, as a line under the
        text (Tab puts the first one in)."""
        it = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        start = it.copy()
        start.set_line_offset(0)
        sigil, word = rules.token_at_end(self.buffer.get_text(start, it, False))
        items = rules.suggestions(self.view, sigil, word) if sigil else []
        self._offer = (sigil, word, items) if rules.worth_offering(items, word) else None
        self.suggest.set_visible(self._offer is not None)
        if self._offer:
            self.suggest.set_text("Tab: " + "  ".join(label for _i, label in items[:6]))

    def _complete(self):
        if not getattr(self, "_offer", None):
            return False
        _sigil, word, items = self._offer
        it = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        start = it.copy()
        start.backward_chars(len(word) + 1)
        self.buffer.delete(start, it)
        self.buffer.insert_at_cursor(items[0][0] + " ")
        return True

    def _key_first(self, _ctl, keyval, _code, state):
        from ...core import keys as keymap
        from .keys import key_of
        ctrl = state & Gdk.ModifierType.CONTROL_MASK
        if key_of(keyval, state) in keymap.of(self.win.cfg, "send"):  # the config's [keys]
            self.send()
            return True
        if keyval == Gdk.KEY_Tab and not ctrl and self._complete():
            return True
        if ctrl and self.format_bar is not None and self.text.has_focus():
            from .markup import KEYS, apply
            name = KEYS.get((Gdk.keyval_name(Gdk.keyval_to_lower(keyval)) or "").lower())
            if name:  # Ctrl+B / Ctrl+I / Ctrl+K: the formatting buttons' keys
                apply(self.text, name)
                return True
        return False

    def _key(self, _ctl, keyval, _code, state):
        if keyval == Gdk.KEY_Escape:
            self.ask_close()
            return True
        return False

    # ---- sending -------------------------------------------------------------------------
    def send(self, scheduled_at=None):
        if not self.send_btn.get_sensitive():  # one is on its way: the key pressed again
            return
        text = self._text().strip()
        media = [tuple(m) for m in self._media_list()]
        # made to fit the server, and lighter by its kind (post.resize_images, photo_*,
        # png_*): one rule for every editor
        media = rules.fit_media(media, self.cfg, self.view.caps, self.view.paths.cache_dir,
                                _PixbufImages, pictures=self.pictures)
        if not text and not media and not (self.edit and self.media_changes()):
            return
        if any(not m[1] for m in media) and not getattr(self, "_alt_ok", False) and \
                not self.edit and self.cfg["post"].get("alt_reminder", True):
            self._ask_alt(sum(1 for m in media if not m[1]), scheduled_at)
            return
        said = None if getattr(self, "_lang_ok", False) or self.edit else \
            rules.lang_mismatch(self.cfg, text, self.language())
        if said:  # post.lang_check: the text reads as another language
            self._ask_lang(said, scheduled_at)
            return
        self.save_draft(keep=True)  # whatever happens next, the text is safe
        log.info("send: %s, reply to %s, %s, %d chars", "edit" if self.edit else "post",
                 self.reply_to.id if self.reply_to else "-", self.visibility(), len(text))
        self.on_way = True
        self.text.set_editable(False)  # what was typed now would go with the editor
        self.send_btn.set_sensitive(False)
        self.send_btn.set_label(_("sending"))
        cw = self.cw.get_text().strip() if self.cw.get_visible() else ""
        if self.edit:
            changed = self.media_changes()
            fut = self.view.edit(self.edit, text, cw, draft_key=self.key,
                                 **({"media": changed} if changed else {}))
            self.win.call(fut, self._edited, self._failed)
            return
        vis, vis_kw = rules.visibility_args(self.visibility())  # a circle: its id
        fut = self.view.post(text, vis, self.reply_to, cw, media=media, **vis_kw,
                             **({"title": self.post_title()} if self.post_title() else {}),
                             draft_key=self.key, language=self.language() or None,
                             sensitive=self.sensitive_btn.get_active(), poll=self.poll_data(),
                             quote=self.quote, scheduled_at=scheduled_at,
                             **({"account": self.from_keys[self.from_drop.get_selected()]}
                                if self.from_keys else {}))
        self.win.call(fut, self._sent, self._failed)
        if self.cfg["post"].get("send_in_background"):  # out of the way at once
            self._away(True)
            self.win.status(_("sent_background"))

    def _ask_lang(self, said, scheduled_at=None):
        """post.lang_check: the text reads as `said` — mark it so, send as is, or back."""
        title, text, switch_w, anyway_w = rules.lang_question(
            said, self.language() or self.cfg["post"].get("language"))
        dlg = Gtk.AlertDialog()
        dlg.set_message(title)
        dlg.set_detail(text)
        dlg.set_buttons([_("cancel"), anyway_w, switch_w])
        dlg.set_cancel_button(0)
        dlg.set_default_button(2)

        def done(d, res):
            try:
                choice = d.choose_finish(res)
            except GLib.Error:
                choice = 0
            if choice == 2:
                self._set_language(said)
            if choice in (1, 2):
                self._lang_ok = True
                self.send(scheduled_at)
                self._lang_ok = False
        dlg.choose(self.get_root(), None, done)

    def _ask_alt(self, n, scheduled_at=None):
        """post.alt_reminder: a picture without a description — describe it, or send as is."""
        dlg = Gtk.AlertDialog()
        dlg.set_message(_("alt_missing_title"))
        dlg.set_detail(_("alt_missing", n=n))
        dlg.set_buttons([_("alt_describe"), _("alt_send_anyway")])
        dlg.set_cancel_button(0)
        dlg.set_default_button(0)

        def done(d, res):
            try:
                choice = d.choose_finish(res)
            except GLib.Error:
                choice = 0
            if choice == 1:
                self._alt_ok = True
                self.send(scheduled_at)
            else:
                bare = next((e for _p, e, _f in self.media if not e.get_text().strip()),
                            None)
                if bare is not None:
                    bare.grab_focus()
        dlg.choose(self.get_root(), None, done)
        self._asking = dlg

    def _sent(self, st):
        self.sent = True  # (its draft is the core's to drop)
        if isinstance(st, Scheduled):
            self.win.status(_("scheduled_msg", when=self.win.theme.date(st.at) if st.at else ""))
        else:
            self.win.status(_("sent"))
        self.close()

    def _edited(self, _st):
        self.sent = True
        self.view.delete_draft(self.key)
        self.win.status(_("edited_msg"))
        self.close()

    def _failed(self, err):
        self.on_way = False
        self.key = rules.failed_key(self.view, self.key, err, any(
            c is not self for c in self.win.editors(self.key)))
        self.text.set_editable(True)
        if self.closed:  # closed while it was on its way: the text waits as a draft
            self.win.status(_("send_failed_text", err=err))
            return
        self.send_btn.set_sensitive(True)
        self.send_btn.set_label(_("send"))
        away = not (self.host or self).get_visible()
        self._away(False)  # sent in the background (post.send_in_background): back
        maybe = getattr(err, "maybe_sent", False)  # no answer: the post may be out
        self._say((_("send_maybe") + ". " if maybe else "")
                  + _("sent_background_failed" if away else "send_failed_text", err=err), True)

    def _closing(self, *_a):
        if getattr(self, "spell", None) is not None:
            self.spell.stop()
        if self._autosave:
            GLib.source_remove(self._autosave)
            self._autosave = 0
        self.save_draft(keep=True)  # never lost: it waits as a draft
        return False

    # ---- discard, later, preview ---------------------------------------------------------
    def discard(self):
        """Throw the text away for good (asked first)."""
        def go():
            self.view.delete_draft(self.key)
            self.sent = True  # nothing to keep
            self.close()
        if not self._text().strip() and not self.media:
            go()
            return
        self.win.confirm(_("discard_q_title"), _("discard_q"), go)

    def ask_schedule(self):
        """When to send it: the server keeps the post and sends it then (at least five
        minutes on; an hour on to start with)."""
        from datetime import UTC, datetime, timedelta
        start = datetime.now().astimezone() + timedelta(hours=1)
        dlg = close_on_esc(Gtk.Window(title=_("schedule"), transient_for=self.get_root(),
                                      modal=True))
        dlg.add_css_class("fedtail")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{m}")(12)
        box.append(Gtk.Label(label=_("schedule_when"), xalign=0))
        cal = Gtk.Calendar()
        cal.select_day(GLib.DateTime.new_local(start.year, start.month, start.day, 0, 0, 0))
        box.append(cal)
        row = Gtk.Box(spacing=4, halign=Gtk.Align.CENTER)
        hour = Gtk.SpinButton.new_with_range(0, 23, 1)
        hour.set_value(start.hour)
        minute = Gtk.SpinButton.new_with_range(0, 59, 1)
        minute.set_value(start.minute)
        row.append(hour)
        row.append(Gtk.Label(label=":"))
        row.append(minute)
        box.append(row)
        note = Gtk.Label(xalign=0)
        note.add_css_class("ft-muted")
        box.append(note)
        cancel = Gtk.Button(label=_("cancel"))
        ok = Gtk.Button(label=_("schedule_ok"))
        ok.add_css_class("suggested-action")
        buttons = Gtk.Box(spacing=6, halign=Gtk.Align.END)
        buttons.append(cancel)
        buttons.append(ok)
        box.append(buttons)
        dlg.set_child(box)

        def when():
            d = cal.get_date()
            local = datetime(d.get_year(), d.get_month(), d.get_day_of_month(),
                             int(hour.get_value()), int(minute.get_value()))
            return local.astimezone()

        def go(_b):
            at = when()
            if at < datetime.now().astimezone() + timedelta(minutes=5):
                note.set_text(_("schedule_too_soon"))
                return
            dlg.close()
            utc = at.astimezone(UTC)
            self.send(scheduled_at=utc.strftime("%Y-%m-%dT%H:%M:%S.000Z"))
        cancel.connect("clicked", lambda _b: dlg.close())
        ok.connect("clicked", go)
        self.schedule_dialog = dlg
        dlg.present()
        return dlg

    def preview(self):
        """How it will look: Markdown made into text the way a Markdown server does (when
        this one is), the warning, who sees it, each post of a chain, the pictures; Send
        or back to editing from here."""
        from ...model.text import chain_parts
        from .. import pango
        text = self._text().strip()
        parts = (chain_parts(text) if self.cfg["post"].get("chain", True) else [text]) or [text]
        md = self._markdown()
        head = " · ".join(x for x in (
            self._vis_label(),
            rules.language_label(self.language()) if self.language() else "",
            _("chain_count", n=len(parts)) if len(parts) > 1 else "",
            _("preview_media", n=len(self.media)) if self.media else "",
            _("preview_md") if md else _("preview_plain")) if x)
        dlg = close_on_esc(Gtk.Window(title=_("preview"), transient_for=self.get_root(),
                                      modal=True))
        dlg.set_default_size(640, 520)
        dlg.add_css_class("fedtail")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{m}")(12)
        info = Gtk.Label(label=head, xalign=0, wrap=True)
        info.add_css_class("ft-muted")
        box.append(info)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        cw = self.cw.get_text().strip() if self.cw.get_visible() else ""
        for i, part in enumerate(parts):
            if cw:
                body.append(Gtk.Label(label="⚠ " + cw, xalign=0, wrap=True))
            lab = Gtk.Label(xalign=0, yalign=0, wrap=True)
            lab.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
            lab.add_css_class("ft-card")
            if md:
                lab.set_markup(pango.markdown(part))
            else:
                lab.set_text(part)
            body.append(lab)
            if i < len(parts) - 1:
                body.append(Gtk.Label(label="↳", xalign=0))
        sc = Gtk.ScrolledWindow(vexpand=True)
        sc.set_child(body)
        box.append(sc)
        back = Gtk.Button(label=_("preview_back"))
        send = Gtk.Button(label=_("send"))
        send.add_css_class("suggested-action")
        back.connect("clicked", lambda _b: dlg.close())
        send.connect("clicked", lambda _b: (dlg.close(), self.send()))
        row = Gtk.Box(spacing=6, halign=Gtk.Align.END)
        row.append(send)
        row.append(back)
        box.append(row)
        dlg.set_child(box)
        dlg.present()
        self.preview_dialog = dlg
        return dlg


class _PixbufImages:
    """What common/compose.fit_for_server needs, with GdkPixbuf."""

    @staticmethod
    def size(path):
        from gi.repository import GdkPixbuf
        try:
            _fmt, w, h = GdkPixbuf.Pixbuf.get_file_info(path)
        except Exception:  # noqa: BLE001
            return None
        return (w, h) if w and h else None

    @staticmethod
    def load(path):
        from gi.repository import GdkPixbuf
        try:
            pic = GdkPixbuf.Pixbuf.new_from_file(path)
        except Exception:  # noqa: BLE001
            return None
        # a phone's photo stands as taken (its EXIF says how it was held)
        return pic.apply_embedded_orientation() or pic

    @staticmethod
    def dims(img):
        return img.get_width(), img.get_height()

    @staticmethod
    def scaled(img, w, h):
        from gi.repository import GdkPixbuf
        return img.scale_simple(max(1, w), max(1, h), GdkPixbuf.InterpType.BILINEAR)

    @staticmethod
    def alpha(img):
        return img.get_has_alpha()

    @staticmethod
    def can(kind):
        from gi.repository import GdkPixbuf
        return any(f.get_name() == kind and f.is_writable()
                   for f in GdkPixbuf.Pixbuf.get_formats())

    @staticmethod
    def save(img, out, kind, quality):
        # GdkPixbuf writes the pixels alone: no EXIF goes with them
        try:
            if kind in ("jpeg", "webp"):  # (webp: webp-pixbuf-loader)
                return img.savev(out, kind, ["quality"], [str(quality)])
            return img.savev(out, "png", [], [])
        except Exception:  # noqa: BLE001
            return False
