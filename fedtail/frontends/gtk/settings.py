"""The settings window drawn by GTK — Qt's (qt/settings.py): the chapters on the left,
one chapter's options as cards on the right, a search over all of them. What it shows
and what saving does is common/settings.py's: a change goes into config.toml at once
(that line only), and the window offers to restart."""

from __future__ import annotations

import logging

from ...i18n import _
from ..common import settings as model_of
from .gi_setup import GLib, Gtk, close_on_esc, vscroll

log = logging.getLogger(__name__)

CSS = """
.ft-set-card { border-radius: 8px; padding: 8px 12px; }
.ft-set-changed { border-left: 3px solid @accent_color; }
.ft-set-title { font-weight: 600; }
.ft-set-about { opacity: 0.75; }
.ft-set-name { font-family: monospace; font-size: smaller; opacity: 0.6; }
.ft-set-group { font-size: larger; margin-top: 6px; }
"""

_provider = None


def _short(words, n=70):
    return words if len(words) <= n else words[:n - 3].rsplit(" ", 1)[0] + "…"


def _label(text, *classes, wrap=False, select=False):
    lab = Gtk.Label(label=text, xalign=0, wrap=wrap, selectable=select)
    if wrap:
        lab.set_wrap_mode(2)  # Pango.WrapMode.WORD_CHAR
    for c in classes:
        lab.add_css_class(c)
    return lab



def _no_stray_wheel(spin):
    """The wheel turns a number only once it was clicked into: scrolling the window over
    one changed the setting under the pointer (a tester, 01.12). Not focused, the wheel
    scrolls the page around it instead."""
    def scrolled(ctl, _dx, dy):
        if spin.has_focus() or spin.get_focus_child() is not None:
            return False  # its own: up and down
        parent = spin.get_parent()
        while parent is not None and not isinstance(parent, Gtk.ScrolledWindow):
            parent = parent.get_parent()
        if parent is not None:
            adj = parent.get_vadjustment()
            adj.set_value(adj.get_value() + dy * max(adj.get_step_increment(), 40))
        return True
    ctl = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
    ctl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    ctl.connect("scroll", scrolled)
    spin.add_controller(ctl)

class SettingsWindow(Gtk.Window):
    def __init__(self, win):
        super().__init__(transient_for=win, title=_("settings_title"))
        close_on_esc(self)
        self.win = win
        self.view = win.view
        self.path = model_of.config_file(self.view)
        self.stamp = self._stamp()
        self.chapters = model_of.model(self.view)
        # "Main" (the ready sets, the options most people want) or "Advanced" (the rest):
        # the level the window opens at is ui.settings_advanced
        self.level = "advanced" if model_of.opens_advanced(win.cfg) else "main"
        # ui.settings_edit: a double click on an option first, then its Save (01.12)
        self.twice = model_of.by_double_click(win.cfg)
        self.unlocked = set()  # the options double-clicked, their Save not pressed yet
        self.pending = {}  # option's name → the value its control holds, not written yet
        self.cards = {}
        self.current = ""
        self.set_default_size(900, 680)
        global _provider
        if _provider is None:
            _provider = Gtk.CssProvider()
            if hasattr(_provider, "load_from_string"):
                _provider.load_from_string(CSS)
            else:
                _provider.load_from_data(CSS, -1)
            Gtk.StyleContext.add_provider_for_display(
                self.get_display(), _provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for m in ("top", "bottom", "start", "end"):
            getattr(outer, f"set_margin_{m}")(12)
        self.search = Gtk.SearchEntry(placeholder_text=_("settings_search"))
        self.search.connect("search-changed", lambda _e: self._redraw())
        self.search.set_hexpand(True)
        top = Gtk.Box(spacing=8)
        top.append(self.search)
        # the level: "Show settings: Main · Advanced" (common/settings.py levels)
        top.append(_label(_("settings_level_label")))
        self.level_buttons = {}
        for name, words in model_of.level_names():
            b = Gtk.ToggleButton(label=words, tooltip_text=_("settings_level_tip"))
            b.connect("clicked", lambda _b, n=name: self.set_level(n))
            top.append(b)
            self.level_buttons[name] = b
        outer.append(top)
        # the looks: a card of the Presets page (_looks_card), made anew with the page
        self.look_label = None
        self.look_buttons = {}

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, vexpand=True)
        self.list = Gtk.ListBox()
        self.list.add_css_class("navigation-sidebar")
        self.list.connect("row-selected", self._chosen)
        side = vscroll(hscrollbar_policy=Gtk.PolicyType.NEVER)
        side.set_child(self.list)
        side.set_size_request(200, -1)
        paned.set_start_child(side)
        paned.set_resize_start_child(False)
        self.scroll = vscroll(hscrollbar_policy=Gtk.PolicyType.NEVER, hexpand=True)
        paned.set_end_child(self.scroll)
        paned.set_position(210)
        outer.append(paned)

        outer.append(_label(_("settings_hint", file=str(self.path))
                            + ("  " + _("settings_twice_tip") + "." if self.twice else ""),
                            "ft-muted", wrap=True))
        bottom = Gtk.Box(spacing=8)
        self.saved = set()  # the options saved while the window is open
        self.status = _label("", wrap=True)
        self.status.set_hexpand(True)
        bottom.append(self.status)
        # a new version's options the file doesn't have yet: written in by a click, as
        # --update-config does from a terminal (01.12)
        self.update_btn = Gtk.Button(label="")
        self.update_btn.connect("clicked", lambda _b: self._bring_up_to_date())
        bottom.append(self.update_btn)
        self._show_news()
        b = Gtk.Button(label=_("settings_open_file"))
        b.connect("clicked", lambda _b: self.win.open_path(self.path))
        bottom.append(b)
        self.restart = Gtk.Button(label=_("settings_restart"),
                                  tooltip_text=_("settings_restart_tip"))
        self.restart.add_css_class("suggested-action")
        self.restart.set_visible(False)
        self.restart.connect("clicked", lambda _b: (self.close(), self.win.restart()))
        bottom.append(self.restart)
        b = Gtk.Button(label=_("close"))
        b.connect("clicked", lambda _b: self.close())
        bottom.append(b)
        outer.append(bottom)
        self.set_child(outer)
        self.connect("notify::is-active", self._activated)
        self._fill_list()

    # ---- the level ---------------------------------------------------------------------
    def shown(self):
        """The chapters the level draws now."""
        return model_of.levels(self.chapters, self.level)

    def _fill_list(self, key=""):
        """The list of chapters of this level; `key` (or the one open) stays picked."""
        key = key or self.current
        for name, b in self.level_buttons.items():
            b.set_active(name == self.level)
        chapters = self.shown()
        self.list.disconnect_by_func(self._chosen)
        self.list.remove_all()
        for ch in chapters:
            row = Gtk.ListBoxRow()
            row.set_child(_label(ch.label))
            row.key = ch.key
            self.list.append(row)
        self.list.connect("row-selected", self._chosen)
        i = next((i for i, c in enumerate(chapters) if c.key == key), 0)
        self.current = chapters[i].key if chapters else ""
        row = self.list.get_row_at_index(i)
        if row is not None:
            self.list.select_row(row)
        self._redraw()

    def set_level(self, level):
        """The switch: "main" or "advanced" (the chapter open is kept if the level has it)."""
        self.level = level
        self._fill_list(model_of.chapter_key(self.chapters, self.current, level))

    # ---- the file ----------------------------------------------------------------------
    def _stamp(self):
        try:
            st = self.path.stat()
            return st.st_mtime_ns, st.st_size
        except OSError:
            return None

    def _fresh(self):
        if self._stamp() == self.stamp:
            return False
        self.stamp = self._stamp()
        self.chapters = model_of.model(self.view)
        self.status.set_text(_("settings_changed_outside"))
        self.restart.set_visible(True)  # most options are read at the start (01.12)
        self._show_news()
        return True

    def _show_news(self):
        n = len(model_of.news(self.view))
        self.update_btn.set_label(model_of.news_button(n))
        self.update_btn.set_visible(n > 0)

    def _bring_up_to_date(self):
        try:
            words = model_of.bring_up_to_date(self.view)
        except model_of.SaveError as e:
            self.status.set_text("⚠ " + str(e))
            return
        log.info("settings: the new options written into the file")
        self.stamp = self._stamp()
        self.chapters = model_of.model(self.view)
        self.status.set_text(words)
        self._show_news()
        GLib.idle_add(lambda: (self._redraw(), False)[1])

    def _looks_card(self):
        """The looks: a group of the display's keys at once (core/looks), each key changed
        apart after in its own chapter (Advanced → What is on the screen) — a card of the
        Presets page, as "Lanes as in:" under it: its title, its buttons, what it does."""
        card = Gtk.Grid(column_spacing=12, row_spacing=4)
        card.add_css_class("ft-card")
        card.add_css_class("ft-set-card")
        self.look_label = _label("", "ft-set-title")
        self.look_label.set_hexpand(True)
        self.look_label.set_tooltip_text(_("look_tip"))
        card.attach(self.look_label, 0, 0, 1, 1)
        row = Gtk.Box(spacing=6, halign=Gtk.Align.END)
        self.look_buttons = {}
        for name, words in model_of.look_names():
            b = Gtk.ToggleButton(label=words, tooltip_text=_("look_tip"))
            b.connect("clicked", lambda _b, n=name: self._look(n))
            row.append(b)
            self.look_buttons[name] = b
        card.attach(row, 1, 0, 1, 1)
        card.attach(_label(_("look_about"), "ft-set-about", wrap=True), 0, 1, 2, 1)
        self._show_look()
        return card

    def _show_look(self):
        if self.look_label is None:
            return
        now = model_of.look_now(self.view)
        self.look_label.set_text(model_of.look_words(self.view))
        for name, b in self.look_buttons.items():
            b.set_active(name == now)

    def _look(self, name):
        """A look chosen: its keys into the file, as the cards would write them."""
        try:
            words = model_of.apply_look(self.view, name)
        except model_of.SaveError as e:
            self.status.set_text("⚠ " + str(e))
            self._show_look()
            return
        log.info("settings: the look %s applied", name)
        self.stamp = self._stamp()
        self.chapters = model_of.model(self.view)
        self.status.set_text(words)
        self.restart.set_visible(True)
        self._show_look()
        GLib.idle_add(lambda: (self._redraw(), False)[1])

    def _activated(self, *_a):
        if self.is_active() and self._fresh():
            self._redraw()

    def change(self, option, value):
        """A control moved: written at once ("direct"), or held till its card's Save."""
        if not self.twice:
            self.save(option, value)
            return
        self.pending[option.name] = value

    def _unlock(self, o):
        """A double click on a card: its control works, Save and Cancel come. True if
        it was locked."""
        if o.name in self.unlocked or o.name not in self.cards:
            return False
        self.unlocked.add(o.name)
        control, buttons = self.cards[o.name]
        control.set_sensitive(True)
        control.grab_focus()
        for b in buttons:
            b.set_visible(True)
        return True

    def _commit(self, o):
        self.unlocked.discard(o.name)
        if o.name in self.pending:
            self.save(o, self.pending.pop(o.name))  # (drawn anew: locked again)
        else:
            self._redraw()

    def _cancel(self, o):
        self.unlocked.discard(o.name)
        self.pending.pop(o.name, None)
        self._redraw()

    def save(self, option, value):
        self._fresh()
        now = model_of.option(self.chapters, option.name)
        if now is None or (value is not model_of.UNSET and value == now.value
                           and now.in_file):
            return  # a control drawn before the last save, saying it again
        try:
            words = model_of.save(self.view, {(option.section, option.key): value})
        except model_of.SaveError as e:
            self.status.set_text("⚠ " + str(e))
            GLib.idle_add(lambda: (self._redraw(), False)[1])
            return
        log.info("settings: %s changed", option.name)
        self.saved.add(option.name)  # its card says so ("✓ saved"), as Qt's
        self.stamp = self._stamp()
        self.chapters = model_of.model(self.view)
        self.status.set_text(words)
        self.restart.set_visible(True)
        GLib.idle_add(lambda: (self._redraw(), False)[1])  # once the control's signal is done

    # ---- drawing -----------------------------------------------------------------------
    def choose(self, key):
        """Bring chapter `key` (a table's name too) up, at the level that has it."""
        level, found = model_of.where(self.chapters, key)
        if found:
            self.level = level
            self._fill_list(found)

    def _chosen(self, _lb, row):
        if row is not None:
            self.current = row.key
            self._redraw()

    def _redraw(self):
        self.controls = {}  # option's name → its control, as drawn now
        self.cards = {}  # option's name → (its control, its Save and Cancel)
        self.look_label, self.look_buttons = None, {}  # the old page's go with it
        adj = self.scroll.get_vadjustment()
        what = self.search.get_text().strip() or self.current
        keep = adj.get_value() if getattr(self, "_drawn", None) == what else 0
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for m in ("bottom", "start", "end"):
            getattr(page, f"set_margin_{m}")(8)
        q = self.search.get_text().strip()
        self.list.set_sensitive(not q)
        if q:
            found = model_of.found(self.chapters, q)
            if not found:
                page.append(_label(_("settings_none"), "ft-muted"))
            for label, hits in found:
                page.append(_label(label, "ft-set-group", "ft-active"))
                for o in hits:
                    page.append(self._card(o))
        else:
            ch = next((c for c in self.shown() if c.key == self.current), None)
            act = model_of.chapter_action(ch.key) if ch is not None else None
            if act is not None:  # the lanes' own window
                edit = Gtk.Button(label=_(act[1]),
                                  tooltip_text=_(act[2]), halign=Gtk.Align.START)
                edit.connect("clicked", lambda _b: self.win.open_place("lanes"))
                page.append(edit)
            if model_of.looks_shown(self.level, self.current, q):
                page.append(self._looks_card())  # over "Lanes as in:", the Presets page only
            group = None
            for o in ch.options if ch else ():
                if o.group and o.group != group:
                    group = o.group
                    page.append(_label(group, "ft-set-group", "ft-active"))
                page.append(self._card(o))
        self.scroll.set_child(page)
        self._drawn = what
        GLib.idle_add(lambda: (adj.set_value(keep), False)[1])

    def _card(self, o):
        card = Gtk.Grid(column_spacing=12, row_spacing=4)
        card.add_css_class("ft-card")
        card.add_css_class("ft-set-card")
        if o.changed:
            card.add_css_class("ft-set-changed")
        title = _label(o.title, "ft-set-title", wrap=True)
        title.set_hexpand(True)
        card.attach(title, 0, 0, 1, 1)
        control = self.controls[o.name] = self._control(o)
        locked = self.twice and o.name not in self.unlocked
        if locked:  # a double click on the card first (ui.settings_edit)
            control.set_sensitive(False)
            card.set_tooltip_text(_("settings_twice_tip"))
        row = 1
        if o.kind == "checks":
            card.attach(control, 0, row, 2, 1)
            row += 1
        else:
            control.set_halign(Gtk.Align.END)
            control.set_valign(Gtk.Align.START)
            card.attach(control, 1, 0, 1, 1)
        about = o.about
        if about and about.split("\n", 1)[0].rstrip(".:") == o.title.rstrip("."):
            about = about.split("\n", 1)[1] if "\n" in about else ""
        if about:
            card.attach(_label(about, "ft-set-about", wrap=True, select=True), 0, row, 2, 1)
            row += 1
        foot = Gtk.Box(spacing=8)
        name = _label(o.name + ("" if o.changed else "  ·  " + _(
            "settings_default", value=o.default_shown())), "ft-set-name")
        name.set_hexpand(True)
        foot.append(name)
        if o.name in getattr(self, "saved", ()):
            done = _label("✓ " + _("settings_saved_here"), "ft-dot")
            done.set_tooltip_text(_("settings_after_restart"))
            foot.append(done)
        buttons = ()
        if self.twice:
            ok = Gtk.Button(label=_("save"))
            ok.add_css_class("suggested-action")
            ok.connect("clicked", lambda _b, o=o: self._commit(o))
            no = Gtk.Button(label=_("cancel"))
            no.connect("clicked", lambda _b, o=o: self._cancel(o))
            buttons = (ok, no)
            for b in buttons:
                b.set_visible(not locked)
                foot.append(b)
        self.cards[o.name] = (control, buttons)
        if o.changed:
            reset = Gtk.Button(label=_("settings_reset"),
                               tooltip_text=_("settings_reset_tip", value=o.default_shown()))
            reset.connect("clicked", lambda _b, o=o: self.save(o, model_of.UNSET))
            foot.append(reset)
        card.attach(foot, 0, row, 2, 1)
        if self.twice:  # a double click anywhere on it, its locked control too
            twice = Gtk.GestureClick.new()
            twice.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

            def pressed(g, n, _x, _y, o=o):
                if n == 2 and self._unlock(o):
                    g.set_state(Gtk.EventSequenceState.CLAIMED)
            twice.connect("pressed", pressed)
            card.add_controller(twice)
        return card

    def _control(self, o):
        if o.kind == "bool":
            w = Gtk.Switch(active=bool(o.value))
            w.connect("notify::active", lambda s, _p, o=o: self.change(o, bool(s.get_active())))
            return w
        if o.kind == "int":
            low = o.minimum if o.minimum is not None else (0 if o.default >= 0 else -10**6)
            w = Gtk.SpinButton.new_with_range(low, 10**9, 1)
            w.set_value(int(o.value))
            w.set_width_chars(8)
            w.set_update_policy(Gtk.SpinButtonUpdatePolicy.IF_VALID)

            def done(s, o=o):
                n = int(s.get_value())
                if n != o.value:
                    self.change(o, n)
            w.connect("value-changed", done)
            _no_stray_wheel(w)
            return w
        if o.kind == "choice":
            words = [str(v) if t == str(v) else f"{v} — {_short(t, 48)}" for v, t in o.choices]
            w = Gtk.DropDown.new_from_strings(words)
            values = [v for v, _t in o.choices]
            if o.value in values:
                w.set_selected(values.index(o.value))
            w.set_size_request(240, -1)

            def picked(d, _p, o=o, values=values):
                i = d.get_selected()
                if 0 <= i < len(values) and values[i] != o.value:
                    self.change(o, values[i])
            w.connect("notify::selected", picked)
            return w
        if o.kind == "checks":
            box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                              column_spacing=14, homogeneous=True)
            ticks = []
            for v, words in o.choices:
                c = Gtk.CheckButton(label=_short(words, 32), active=v in (o.value or ()),
                                    tooltip_text=f"{v}: {words}" if words != v else v)
                ticks.append((v, c))
                box.append(c)

            def ticked(_c, o=o, ticks=ticks):
                now = [v for v, c in ticks if c.get_active()]
                self.change(o, [v for v in o.value if v in now] +
                          [v for v in now if v not in o.value])
            for _v, c in ticks:
                c.connect("toggled", ticked)
            return box
        w = Gtk.Entry(text=o.line(), width_chars=28)
        w.set_tooltip_text(_("settings_enter_saves"))  # no button: Enter (or leaving) saves
        if o.kind == "list":
            w.set_placeholder_text("a, b, c")

        def typed(*_a, w=w, o=o):
            try:
                value = o.parse(w.get_text())
            except ValueError as e:
                self.status.set_text(f"⚠ {o.title}: {e}")
                return
            if value != o.value:
                self.change(o, value)
        w.connect("activate", typed)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", typed)
        w.add_controller(focus)
        return w


__all__ = ["SettingsWindow"]
