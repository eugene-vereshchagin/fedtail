"""The Turbo Vision-like interface: the terminal interface (frontends/tui) in other
clothes. The same app, the same lanes, posts, keys, places and command line — FedtailApp
does all of it; here only the look: the menu bar on top (F10, Alt+letter, a click), the
desk, the windows side by side in double frames with their shadows (the lanes — 1, the
lane — 2; a thread, a profile, a place opens as a window over them), the status line
with the keys at the bottom. Windows are tiled, never free (the author's choice):
Window → Next, Alt+1…9, Zoom.

What a menu item does is an action the terminal already has (its binding's), or an
item of its ≡ menu; nothing is decided here. tv.theme: "turbo" or "amiga" (themes.py)."""

import logging

from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import ModalScreen, Screen
from textual.widgets import Footer, ListView, Static

from ...i18n import _
from ..common import backup
from ..common import chrome as look
from ..common.commands import line_always
from ..tui import themes
from ..tui.app import FedtailApp, PostList, ProfileScreen, ThreadScreen, _cmd_line
from ..tui.footer import footer
from ..tui.keymap import named
from . import dialogs
from .chrome import DropMenu, MenuBar, Slot, TvWindow, desk_piece, hot, hot_key

log = logging.getLogger(__name__)

CSS = """
.tv-desk { background: $tv-desk; }
.tv-over { background: $background 0%; }
/* a window beside the lane's: on a screen of its own, nothing else on it but the menu
   bar and the status line — where it has no widget, the screen under it shows */
.tv-beside-slot { dock: right; margin: 1 1 0 0; }
#tiles { height: 1fr; }
#tiles > Desk, .tv-tiles > Desk { width: 1; }
.tv-tiles { height: 1fr; }
#w-lanes-slot { width: 30; }
#lanes { width: 1fr; border-right: none; }
#main { width: 1fr; }
TvWindow ListView { background: $tv-window; }
TvWindow ListView > ListItem { background: $tv-window; color: $tv-text; }
TvWindow ListView > ListItem.-highlight { background: $block-cursor-blurred-background; }
TvWindow ListView:focus > ListItem.-highlight { background: $tv-choice;
                                                color: $tv-choice-text; }
TvWindow #title { background: $tv-header; color: $tv-header-text; }
TvWindow #cmd { background: $tv-input 70%; color: $tv-input-text; border: none; height: 1;
               padding: 0 1; }
TvWindow #cmd:focus { background: $tv-input; }
TvWindow #cmd > .input--placeholder { color: $tv-input-text 60%; }
.tv-zoomed { display: none; }
#w-beside { display: none; }
.tv-beside #w-beside { display: block; }
"""


def menus(app):
    """The menu bar: [(title, [(label, value, keys) | "-"])]. A value is ("action", name)
    — an action of the app or of the screen in front — or the ≡ menu's own
    (("place", name), ("do", what)): the same things the terminal's keys and ≡ do."""
    key = app.key_of

    def act(label, action):
        return (label, ("action", action), key(action))
    places = [it for it in app.main_menu_items() if it != "-" and it[1][0] == "place"
              and it[1][1] not in ("help", "news", "about")]
    return [
        (_("menu_file"), [
            # a new post, as ≡'s "Write" (the key w is a reply to the post under the cursor)
            ("✎ " + _("write"), ("do", "editor"), ""), act(_("tv_line"), "new"),
            ("-"),
            (_("my_profile"), ("do", "my_profile"), ""),
            act(_("refresh"), "refresh"),
            ("-"),
            (backup.title(), ("do", "backup"), ""),
            (_("debug_menu") + " …", ("do", "debug"), ""),
            ("-"),
            act(_("quit"), "quit"),
        ]),
        (_("tv_menu_lane"), [
            act(_("tui_lane_next"), "lane_step(1)"), act(_("tui_lane_prev"), "lane_step(-1)"),
            ("-"),
            act(_("to_new"), "to_new"), act(_("tui_all_read"), "all_read"),
            act(_("media_filter"), "lane_choices"),
            ("-"),
            act(_("find_next"), "find"), act(_("search_title"), "search"),
        ]),
        (_("tv_menu_post"), [
            act(_("menu_thread"), "open"), act(_("reply"), "reply"),
            act(_("tv_reply_editor"), "editor"),
            ("-"),
            act(_("fav"), "fav"), act(_("boost"), "boost"), act(_("bookmark"), "bookmark"),
            ("-"),
            act(_("tui_profile"), "profile"), act(_("tui_picture"), "pictures"),
            act(_("poll_vote"), "poll"), act(_("open_browser"), "browser"),
            ("-"),
            act(_("menu_more") + " ⋯", "post_menu"),
        ]),
        (_("tv_menu_places"), [(label, value, "") for label, value in places]),
        (_("tv_menu_window"), [
            (_("tv_next_window"), ("action", "next_window"), "F6"),
            (_("tv_zoom"), ("action", "zoom"), "F5"),
            (_("tv_close_window"), ("action", "close_window"), "Esc"),
            ("-"),
            *[(f"{t}", ("action", f"tv_theme('{t}')"), "") for t in themes.NAMES],
        ]),
        (_("menu_help"), [
            (_("help_title") + " …", ("place", "help"), ""),
            (_("help_news") + " …", ("place", "news"), ""),
            (_("about") + " …", ("place", "about"), ""),
        ]),
    ]


def unique_letters(items):
    """Each label of a menu gets a letter of its own ("&" before it), the first one not
    taken by the items before — the way Turbo Vision's menus read."""
    taken, out = set(), []
    for it in items:
        if it == "-":
            out.append(it)
            continue
        label = it[0]
        text, i = hot(label)
        if "&" not in label:
            i = next((j for j, c in enumerate(text) if c.isalnum()
                      and c.lower() not in taken), -1)
        if i >= 0:
            taken.add(text[i].lower())
            label = text[:i] + "&" + text[i:]
        else:
            label = text + "&"  # an "&" at the end: no letter at all
        out.append((label, *it[1:]))
    return out


class TvApp(FedtailApp):
    CSS = FedtailApp.CSS + CSS + dialogs.CSS
    BINDINGS = FedtailApp.BINDINGS + named([
        Binding("f10", "menu(0)", _("menu"), priority=True),
        Binding("f6", "next_window", _("tv_next_window"), show=False, priority=True),
        Binding("f5", "zoom", _("tv_zoom"), show=False),
        *[Binding(f"alt+{i}", f"window({i})", show=False, priority=True)
          for i in range(1, 10)],
    ])

    def __init__(self, core, instance=None):
        super().__init__(core, instance)
        tv = self.core.cfg.get("tv", {})
        self._theme_wanted = tv.get("theme", "turbo")
        # how much of the lane's room a thread or a profile beside it takes, % (0: over it)
        self.beside = max(0, min(90, int(tv.get("beside", 55))))

    def get_theme_variable_defaults(self):
        return dict(themes.CHROME)

    # ---- the layout ------------------------------------------------------------------
    def compose(self):
        yield MenuBar(self.menu_titles())
        with Horizontal(id="tiles"):
            yield Slot(TvWindow(_("tv_lanes"), 1, ListView(id="lanes"), id="w-lanes"),
                       id="w-lanes-slot")
            yield Slot(TvWindow("fedtail", 2, Static("fedtail", id="title"),
                                PostList(id="posts"), _cmd_line(line_always(self.core.cfg)),
                                id="w-lane"),
                       id="w-lane-slot")
            yield desk_piece(self.core.cfg, id="w-beside")  # the room a window beside takes
            yield desk_piece(self.core.cfg)
        yield from footer(self.core.cfg)

    def on_mount(self):
        # no super(): Textual calls FedtailApp.on_mount itself, after this one — called
        # here too, it ran twice: every core event heard twice, the instance listened twice
        self.screen.add_class("tv-desk")
        # the lanes' window: tui.lanes_width (FedtailApp gives #lanes that), its frame and
        # its shadow beside
        self.query_one("#w-lanes-slot").styles.width = self.lanes_width + 4
        for i, (title, _items) in enumerate(self.menus_now()):
            letter = hot_key(title)
            if letter:
                self.bind(f"alt+{letter}", f"menu({i})", show=False)

    def menu_titles(self):
        return [m[0] for m in menus(self)]

    def menus_now(self):
        return menus(self)

    def key_of(self, action):
        """The key that runs an action, as the status line says it ("" when none)."""
        for bindings in self._bindings.key_to_bindings.values():
            for b in bindings:
                if b.action == action:
                    try:
                        return self.get_key_display(b)
                    except Exception:  # noqa: BLE001 — an odd key: no hint
                        return b.key
        return ""

    async def refresh_posts(self, first=False):
        await super().refresh_posts(first)
        self.title_lane()

    def title_in_line(self):
        """With frames the window's title bar names the lane: the line under it says only
        the rest; without them the line carries the title, as in the terminal."""
        return not look.tv_on(self.core.cfg, "frames")

    def title_lane(self):
        """The lane's window is titled with the lane open in it."""
        try:
            win = self._main("#w-lane", TvWindow)
        except Exception:  # noqa: BLE001 — not built yet
            return
        win.title = self.core.lane_title(self.lane) if self.lane else "fedtail"

    # ---- screens: a window beside the lane's, or over the desk ---------------------------
    def push_screen(self, screen, *args, **kw):
        if isinstance(screen, ModalScreen):
            dialogs.dress(screen)
        elif isinstance(screen, Screen) and not getattr(screen, "_tv_framed", False):
            frame(self, screen, len(self.screen_stack) + 2, self.is_beside(screen))
        got = super().push_screen(screen, *args, **kw)
        self.sync_beside()
        return got

    def pop_screen(self):
        got = super().pop_screen()
        self.call_later(self.sync_beside)
        return got

    def is_beside(self, screen):
        """A thread and a profile open as a third window beside the lane (tv.beside);
        a place, the editor, the pictures — over the whole desk."""
        return self.beside > 0 and isinstance(screen, (ThreadScreen, ProfileScreen))

    def beside_width(self):
        """The columns a window beside the lane's takes (its shadow included): tv.beside
        per cent of what the lanes' window leaves, one column of the desk kept at the
        right. Both screens are laid out by this one number."""
        room = self.size.width - (self.lanes_width + 4) - 1
        return max(20, room * self.beside // 100)

    def beside_height(self):
        """A docked window doesn't make room for the other docks: the menu bar's line
        above and the status line below are kept for them by hand."""
        return max(3, self.size.height - 2)

    def sync_beside(self):
        """The lane's window gives room while a window beside it is open."""
        if not self.screen_stack:
            return
        main = self.screen_stack[0]
        on = any(getattr(s, "_tv_beside", False) for s in self.screen_stack[1:])
        main.set_class(on, "tv-beside")
        width = self.beside_width()
        for gap in main.query("#w-beside"):
            gap.styles.width = width
        for screen in self.screen_stack[1:]:
            for slot in screen.query(".tv-beside-slot"):
                slot.styles.width = width
                slot.styles.height = self.beside_height()

    def on_resize(self, _event):
        self.call_later(self.sync_beside)

    def on_click(self, event):
        """A click on the windows under the one beside (they show through its screen):
        back to them."""
        if getattr(self.screen, "_tv_beside", False) and event.widget is self.screen:
            self.back_to_main()

    def back_to_main(self):
        while len(self.screen_stack) > 1 and getattr(self.screen, "_tv_beside", False):
            self.pop_screen()

    def screen_title(self, screen):
        from ..tui.screens import ComposeScreen, PlaceScreen
        if isinstance(screen, ThreadScreen):
            return _("thread")
        if isinstance(screen, ProfileScreen):
            return _("tui_profile")
        if isinstance(screen, ComposeScreen):
            return _("write")
        if isinstance(screen, PlaceScreen):
            from ..common.places import Places
            return dict(Places(self.core).menu()).get(getattr(screen, "page", ""), "fedtail")
        return "fedtail"

    # ---- the menu bar ---------------------------------------------------------------
    def action_menu(self, index):
        all_menus = self.menus_now()
        index %= len(all_menus)
        bar = self.screen.query(MenuBar)
        bar = bar.first() if bar else None
        x = bar.spans()[index][0] if bar else 0
        if bar:
            bar.light(index)
        title, items = all_menus[index]

        def chosen(v):
            if bar:
                bar.light(-1)
            if v is None:
                return
            if v[0] == "step":
                self.call_later(self.action_menu, index + v[1])
                return
            self.call_later(self.menu_choice, v)
        self.push_screen(DropMenu(unique_letters(items), x=x, y=1), chosen)

    def on_menu_bar_open(self, event: MenuBar.Open):
        self.action_menu(event.index)

    async def menu_choice(self, value):
        kind, what = value
        if kind == "action":
            # the screen in front first (a thread's r answers its post), then the app
            target = self.screen if self.screen is not self.screen_stack[0] else self
            name = what.split("(")[0]
            if not hasattr(target, f"action_{name}"):
                target = self
            await self.run_action(what, target)
        elif kind == "place":
            self.open_thing({"page": what})
        else:
            await self.menu_do(what)

    # ---- windows ----------------------------------------------------------------------
    def windows(self):
        return list(self.screen.query(TvWindow))

    def action_window(self, n):
        for win in self.windows():
            if win.number == n:
                win.activate()
                return
        if n in (1, 2) and getattr(self.screen, "_tv_beside", False):
            # the lanes or the lane, under a window beside them: back to them
            self.back_to_main()
            self.call_later(self.action_window, n)

    def action_next_window(self):
        wins = [w for w in self.windows() if w.display]
        if not wins:
            return
        now = next((i for i, w in enumerate(wins) if w.has_focus_within), -1)
        wins[(now + 1) % len(wins)].activate()

    def action_zoom(self):
        """The active window over the whole desk, and back."""
        slots = list(self.screen.query(Slot))
        if len(slots) < 2:
            return
        active = next((s for s in slots if s.window.has_focus_within), slots[-1])
        zoom = not any(s.has_class("tv-zoomed") for s in slots)
        for s in slots:
            s.set_class(zoom and s is not active, "tv-zoomed")

    def action_close_window(self):
        if self.screen is not self.screen_stack[0]:
            self.pop_screen()

    def on_title_bar_close(self, event):
        self.action_close_window()

    def action_tv_theme(self, name):
        """Window → a theme, for this run (tv.theme keeps one for good)."""
        try:
            self.theme = name
        except Exception as e:  # noqa: BLE001
            self.show_error(e)
        for bar in self.screen.query(MenuBar):
            bar.refresh()


def frame(app, screen, number, beside=False):
    """A screen of the terminal (a thread, a profile, a place, the editor) as a window of
    its own under the menu bar: what it composes goes inside the frame, its Footer stays
    the status line. Textual composes it as before — only wrapped. beside: the window
    takes the room the lane's gives (#w-beside), the screen under it showing through the
    rest; else it covers the desk."""
    from .chrome import run_compose
    own = screen.compose

    def framed():
        screen.compose = own
        try:
            kids = run_compose(screen)
        finally:
            screen.compose = framed
        footers = [k for k in kids if isinstance(k, Footer)]
        body = [k for k in kids if not isinstance(k, Footer)]
        yield MenuBar(app.menu_titles())
        win = Slot(TvWindow(app.screen_title(screen), number, *body, closable=True))
        if beside:  # docked at the right, as wide as the room the lane's window gave
            win.add_class("tv-beside-slot")
            win.styles.width = app.beside_width()
            win.styles.height = app.beside_height()
            yield win
        else:
            with Horizontal(classes="tv-tiles"):
                yield win
                yield desk_piece(app.core.cfg)
        yield from footers or footer(app.core.cfg)
    screen.compose = framed
    screen._tv_framed = True
    screen._tv_beside = beside
    screen.add_class("tv-over" if beside else "tv-desk")
