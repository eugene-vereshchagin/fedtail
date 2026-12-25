"""The Turbo Vision look, drawn with Textual: the desk (░), a window in its double frame
with [■] on the left, the title in the middle and its number on the right, the shadow at
its right and bottom, the menu bar with its red letters and a menu dropped from it. No
behaviour lives here: what a menu item does is the app's (app.py), and that is the
terminal interface's own (frontends/tui) — the same actions, the same keys.

The colours are the theme's tv-* variables (frontends/tui/themes.py)."""

from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual import events
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.screen import ModalScreen
from textual.strip import Strip
from textual.widget import Widget
from textual.widgets import ListItem, ListView, Static

from ...i18n import _
from ...model.text import printable
from ..common import chrome as look
from ..tui.keymap import named

DOUBLE = {"left": "╔", "right": "╗", "line": "═"}
SINGLE = {"left": "┌", "right": "┐", "line": "─"}
CLOSE = "[■]"


def run_compose(node):
    """node.compose() run as Textual runs it (its `with` blocks too): the widgets it
    makes. Public since Textual 1.0 or so (textual.compose); before, only private —
    Debian 13 has 2.1, CI the newest (8.x had no textual._compose: 30.11)."""
    try:
        from textual.compose import compose
    except ImportError:
        from textual._compose import compose
    return compose(node)


def flag(widget, part):
    """Is this part of tv's look drawn (tv.shadows, tv.desk, tv.frames)? Asked of the app's
    config; true where there is none (a widget alone)."""
    core = getattr(widget.app, "core", None)
    return look.tv_on(core.cfg, part) if core is not None else True


def hot(label):
    """A label with its letter marked by "&" ("&Файл") → (the text, the letter's index,
    or -1). No "&": the first letter; an "&" at the end: none."""
    i = label.find("&")
    if i < 0:
        return label, 0 if label else -1
    return label[:i] + label[i + 1:], i


def hot_text(label, style="", key_style="", width=0):
    """A label as rich Text, its letter in key_style, padded to width."""
    text, i = hot(label)
    t = Text(text, style=style)
    if 0 <= i < len(text):
        t.stylize(key_style, i, i + 1)
    if width > len(text):
        t.append(" " * (width - len(text)), style=style)
    return t


def hot_style(app):
    """How a menu's letter is drawn in the app's theme: its colour, maybe underlined."""
    v = app.get_css_variables()
    return f"{v.get('tv-hotkey', 'red')} {v.get('tv-hotkey-style', '')}".strip()


def hot_key(label):
    """The letter of a label, lower case ("" when there is none)."""
    text, i = hot(label)
    return text[i].lower() if 0 <= i < len(text) else ""


class Desk(Widget):
    """The desk's piece between and around the windows: a plain one (tv.desk off) in the
    desk's colour; Pattern is the one with the ░."""

    DEFAULT_CSS = "Desk { background: $tv-desk; color: $tv-desk-pattern; }"

    def render_line(self, y):
        return Strip([Segment(" " * self.size.width, self.rich_style)])


class Pattern(Desk):
    """The desk: ░ all over."""

    def render_line(self, y):
        return Strip([Segment("░" * self.size.width, self.rich_style)])


def desk_piece(cfg, **kw):
    """A piece of the desk: the pattern, or (tv.desk off) the plain colour."""
    return (Pattern if look.tv_on(cfg, "desk") else Desk)(**kw)


class Shade(Widget):
    """A window's shadow."""

    DEFAULT_CSS = "Shade { background: $tv-shadow; }"

    def render_line(self, y):
        return Strip([Segment(" " * self.size.width, self.rich_style)])


class TitleBar(Widget):
    """A window's top line: ╔═[■]═══ Title ═══ 2 ═╗ when it is the active one, single
    lines when not. [■] closes it (when it may be closed); a click elsewhere makes it the
    active one."""

    DEFAULT_CSS = "TitleBar { height: 1; color: $tv-frame-idle; } " \
                  "TvWindow:focus-within > TitleBar { color: $tv-frame; }"

    class Close(Message):
        def __init__(self, window):
            super().__init__()
            self.window = window

    def render_line(self, y):
        win = self.parent
        width = self.size.width
        active = win.has_focus_within if win is not None else False
        lines = DOUBLE if active else SINGLE
        base = self.rich_style
        title_style = base + Style(color=win.title_color() if win else None, bold=True)
        left = lines["left"] + lines["line"] + (CLOSE if win and win.closable else "")
        number = f" {win.number} " if win and win.number else ""
        right = number + lines["line"] + lines["right"]
        title = f" {printable(win.title)} " if win and win.title else ""
        room = width - len(left) - len(right)
        if len(title) > room - 2:
            title = title[:max(0, room - 3)] + ("… " if room > 4 else "")
        fill = max(0, room - len(title))
        a = fill // 2
        return Strip([Segment(left + lines["line"] * a, base),
                      Segment(title, title_style),
                      Segment(lines["line"] * (fill - a) + right, base)]).crop(0, width)

    def on_click(self, event: events.Click):
        win = self.parent
        if win is None:
            return
        if win.closable and 2 <= event.x < 2 + len(CLOSE):
            event.stop()
            self.post_message(self.Close(win))
            return
        win.activate()


class TvWindow(Vertical):
    """A window: its title bar, then what it holds inside three double edges."""

    DEFAULT_CSS = """
    TvWindow { background: $tv-window; color: $tv-text; width: 1fr; height: 1fr; }
    TvWindow > .tv-body { border-left: solid $tv-frame-idle; border-right: solid $tv-frame-idle;
                          border-bottom: solid $tv-frame-idle; border-top: none;
                          height: 1fr; background: $tv-window; }
    TvWindow:focus-within > .tv-body { border-left: double $tv-frame;
                                       border-right: double $tv-frame;
                                       border-bottom: double $tv-frame; }
    TvWindow.tv-bare > .tv-body, TvWindow.tv-bare:focus-within > .tv-body { border: none; }
    """

    def __init__(self, title, number, *body, closable=False, **kw):
        super().__init__(**kw)
        self._title, self.number, self.closable = str(title), number, closable
        self._body = body

    def compose(self):
        # tv.frames off: no frame and no title bar, a window is what it holds
        framed = flag(self, "frames")
        self.set_class(not framed, "tv-bare")
        if framed:
            yield TitleBar()
        with Vertical(classes="tv-body"):
            yield from self._body

    @property
    def title(self):
        return self._title

    @title.setter
    def title(self, value):
        value = str(value)
        if value != self._title:
            self._title = value
            self.redraw_title()

    def title_color(self):
        return self.app.get_css_variables().get("tv-title") if self.is_attached else None

    def redraw_title(self):
        for bar in self.query(TitleBar):
            bar.refresh()

    def on_descendant_focus(self, _event):
        self.redraw_title()

    def on_descendant_blur(self, _event):
        self.redraw_title()

    def activate(self):
        """Focus what the window holds: its first focusable widget."""
        for w in self.query("*"):
            if w.focusable and w.display:
                w.focus()
                return


class Gap(Widget):
    """Nothing: where the screen below shows through (a window beside the lane's sits on a
    screen of its own). A click on it means the windows under it: it says so."""

    DEFAULT_CSS = "Gap { background: $background 0%; }"

    class Clicked(Message):
        pass

    def render_line(self, y):
        return Strip([])

    def on_click(self, event: events.Click):
        event.stop()
        self.post_message(self.Clicked())


class Slot(Vertical):
    """A window with its shadow: two columns at its right (the desk on its top line),
    one line under it (the desk under its first two columns) — as Turbo Vision drew.
    over=True: a dialog over the screen — what lies under shows instead of the desk, and
    the slot is as big as the window."""

    DEFAULT_CSS = """
    Slot { width: 1fr; height: 1fr; }
    Slot > .tv-top { height: 1fr; }
    Slot > .tv-top > .tv-side { width: 2; }
    Slot > .tv-top > .tv-side > Desk, Slot > .tv-top > .tv-side > Gap { height: 1; }
    Slot > .tv-bottom { height: 1; }
    Slot > .tv-bottom > Desk, Slot > .tv-bottom > Gap { width: 2; }
    Slot.tv-over { width: auto; height: auto; }
    Slot.tv-over > .tv-top { height: auto; width: auto; }
    Slot.tv-over > .tv-top > .tv-side { height: auto; }
    Slot.tv-over > .tv-top > .tv-side > Shade { height: 1; }
    Slot.tv-over > .tv-bottom { width: 100%; }
    """

    def __init__(self, window, over=False, **kw):
        super().__init__(**kw)
        self.window = window
        self.over = over
        if over:
            self.add_class("tv-over")

    def on_mount(self):
        if self.over:
            self.call_after_refresh(self.fit)

    def on_resize(self, _event):
        if self.over:
            self.call_after_refresh(self.fit)

    def fit(self):
        """A dialog's shadow at its right: as tall as the dialog, less its first line
        (a box sized by what it holds is known only once laid out)."""
        width, height = self.window.outer_size
        for shade in self.query(".tv-side > Shade"):
            if height and shade.styles.height != height - 1:
                shade.styles.height = height - 1
        for shade in self.query(".tv-bottom > Shade"):
            if width and shade.styles.width != width:
                shade.styles.width = width

    def compose(self):
        shadow = flag(self, "shadows")  # tv.shadows off: the window alone, its room whole
        under = Gap if self.over else (Pattern if flag(self, "desk") else Desk)
        with Horizontal(classes="tv-top"):
            yield self.window
            if shadow:
                with Vertical(classes="tv-side"):
                    yield under()
                    yield Shade()
        if shadow:
            with Horizontal(classes="tv-bottom"):
                yield under()
                yield Shade()


class TvButton(Widget):
    """A Turbo Vision button: [ OK ] on green, its shadow ▄ at the right and ▀ under it.
    A click runs what it was given; the keys of the dialog stay what they were."""

    DEFAULT_CSS = """
    TvButton { width: auto; height: 2; margin: 0 2 0 0; }
    """

    def __init__(self, label, then, **kw):
        super().__init__(**kw)
        self.label, self.then = f" {label} ", then

    def get_content_width(self, container, viewport):
        return len(self.label) + (1 if self.shadowed() else 0)

    def shadowed(self):
        return flag(self, "shadows")

    def get_content_height(self, container, viewport, width):
        return 2 if self.shadowed() else 1

    def render_line(self, y):
        v = self.app.get_css_variables()
        face = Style.parse(f"{v.get('tv-button-text', 'black')} on {v.get('tv-button', 'green')}")
        shade = Style.parse(f"{v.get('tv-shadow', 'black')}")
        n = len(self.label)
        if not self.shadowed():
            return Strip([Segment(self.label, face)]) if y == 0 else Strip([])
        if y == 0:
            return Strip([Segment(self.label, face), Segment("▄", shade)])
        if y == 1:
            return Strip([Segment(" "), Segment("▀" * n, shade)])
        return Strip([])

    def on_click(self, event: events.Click):
        event.stop()
        self.call_later(self.then)  # awaited when it is a coroutine (Input's submit is)


class MenuBar(Widget):
    """The top line: the menus' names, each with its letter; a click or F10 / Alt+letter
    (the app's bindings) drops one."""

    DEFAULT_CSS = "MenuBar { height: 1; dock: top; background: $tv-menu; color: $tv-menu-text; }"
    GAP = 2

    class Open(Message):
        def __init__(self, index):
            super().__init__()
            self.index = index

    def __init__(self, labels, **kw):
        super().__init__(**kw)
        self.labels = list(labels)
        self.lit = -1  # the menu dropped now

    def spans(self):
        """[(x, width)] of each menu's name on the line."""
        out, x = [], 1
        for label in self.labels:
            w = len(hot(label)[0]) + 2
            out.append((x, w))
            x += w + self.GAP - 2 + 1
        return out

    def render(self):
        key_style = hot_style(self.app)
        choice = self.app.get_css_variables().get("tv-menu-choice", "green")
        t = Text(" ")
        for i, label in enumerate(self.labels):
            style = f"on {choice}" if i == self.lit else ""
            t.append(" ", style=style)
            t.append_text(hot_text(label, style=style, key_style=key_style))
            t.append(" ", style=style)
            t.append(" " * (self.GAP - 1))
        return t

    def on_click(self, event: events.Click):
        for i, (x, w) in enumerate(self.spans()):
            if x <= event.x < x + w:
                event.stop()
                self.post_message(self.Open(i))
                return

    def light(self, index):
        self.lit = index
        self.refresh()


class DropItem(ListItem):
    def __init__(self, label, value, keys="", width=20, enabled=True):
        self.value, self.enabled = value, enabled
        self.label, self.keys, self.width = label, keys, width
        super().__init__(Static(""), disabled=not enabled)

    def on_mount(self):
        self.draw()

    def draw(self):
        if self.value is None and not self.enabled:  # a line between
            self.query_one(Static).update(Text(self.label))
            return
        text = hot_text(self.label, key_style=hot_style(self.app))
        pad = self.width - len(text.plain) - len(self.keys)
        text.append(" " * max(1, pad) + self.keys)
        self.query_one(Static).update(text)


class DropMenu(ModalScreen):
    """A menu dropped from the bar: items [(label, value, keys)] ("-" a line), its letter
    ("&") chooses it, ← → the menu beside it. Dismissed with the value, with ("step", ±1)
    for ← →, or with None."""

    BINDINGS = named([Binding("escape,f10", "cancel", _("tui_back")),
                      Binding("left", "step(-1)", show=False),
                      Binding("right", "step(1)", show=False)])
    DEFAULT_CSS = """
    DropMenu { align: left top; background: $background 0%; }
    DropMenu > Vertical { width: auto; height: auto; background: $background 0%; }
    DropMenu .tv-drop-row { width: auto; height: auto; }
    DropMenu .tv-drop { width: auto; height: auto; background: $tv-menu; color: $tv-menu-text;
                        border: solid $tv-menu-text; padding: 0 1; }
    DropMenu ListView { width: auto; height: auto; background: $tv-menu;
                        scrollbar-size: 0 0; }
    DropMenu ListItem { background: $tv-menu; color: $tv-menu-text; padding: 0 1;
                        width: auto; }
    DropMenu ListItem Static { width: auto; }
    DropMenu ListView > ListItem.-highlight { background: $tv-menu-choice;
                                              color: $tv-menu-choice-text; }
    DropMenu ListView:focus > ListItem.-highlight { background: $tv-menu-choice;
                                                    color: $tv-menu-choice-text; }
    DropMenu ListItem.tv-line { color: $tv-menu-text 60%; }
    DropMenu .tv-shade-right { width: 2; margin: 1 0 0 0; background: $tv-shadow; }
    DropMenu .tv-shade-bottom { height: 1; margin: 0 0 0 2; background: $tv-shadow; }
    """

    def __init__(self, items, x=0, y=1):
        super().__init__()
        self.items = list(items)
        self.at = (x, y)

    def compose(self):
        width = max([len(hot(it[0])[0]) + 2 + len(it[2] if len(it) > 2 else "")
                     for it in self.items if it != "-"] or [10]) + 2
        rows = []
        for it in self.items:
            if it == "-":
                rows.append(DropItem("─" * width, None, "", width, enabled=False))
                rows[-1].add_class("tv-line")
            else:
                rows.append(DropItem(it[0], it[1], it[2] if len(it) > 2 else "", width))
        # the frame's size, known before layout: the rows, their padding, the frame's
        outer = (width + 6, len(rows) + 2)
        shadow = flag(self, "shadows")
        with Vertical():
            with Horizontal(classes="tv-drop-row"):
                with Vertical(classes="tv-drop"):
                    yield ListView(*rows)
                if shadow:
                    right = Static("", classes="tv-shade-right")
                    right.styles.height = outer[1] - 1
                    yield right
            if shadow:
                bottom = Static("", classes="tv-shade-bottom")
                bottom.styles.width = outer[0]
                yield bottom

    def on_mount(self):
        self.query_one(Vertical).styles.offset = self.at
        lv = self.query_one(ListView)
        lv.focus()
        for i, row in enumerate(lv.children):
            if isinstance(row, DropItem) and row.enabled:
                lv.index = i
                break

    def labels(self):
        """What the menu offers, in order (the walks read this)."""
        return [hot(it[0])[0] for it in self.items if it != "-"]

    def on_list_view_selected(self, e: ListView.Selected):
        e.stop()
        if isinstance(e.item, DropItem) and e.item.enabled:
            self.dismiss(e.item.value)

    def on_key(self, event: events.Key):
        ch = (event.character or "").lower()
        if not ch or not ch.isalnum():
            return
        for it in self.items:
            if it != "-" and hot_key(it[0]) == ch:
                event.stop()
                self.dismiss(it[1])
                return

    def on_click(self, event: events.Click):
        box = self.query_one(".tv-drop")
        if not box.region.contains(event.screen_x, event.screen_y):
            self.dismiss(None)

    def action_step(self, d):
        self.dismiss(("step", d))

    def action_cancel(self):
        self.dismiss(None)
