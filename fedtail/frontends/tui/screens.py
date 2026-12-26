"""The terminal's screens beyond the lanes, the thread and the profile: a question
("sure?"), a line to type, a menu to choose from (a post's ⋯, the ≡ menu), a place
(frontends/common/places.py — the same silence, lists, search, help… the web page
shows), and the editor for a whole post. Keys: Enter — choose, Esc — back; in a place,
1…9 press the buttons of the row under the cursor, [ / ] — its tabs; in the editor,
Ctrl+S — send."""

from __future__ import annotations

import asyncio
import logging

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.screen import ModalScreen, Screen
from textual.widgets import (
    Button,
    Checkbox,
    Input,
    Label,
    ListItem,
    ListView,
    Markdown,
    OptionList,
    Select,
    Static,
    TabbedContent,
    TabPane,
    TextArea,
)
from textual.widgets.option_list import Option

from ...i18n import _
from ...model import real
from ..common import places as places_mod
from .footer import footer
from .keymap import named

log = logging.getLogger(__name__)


# ---- a question, a line, a choice ------------------------------------------------------

class ConfirmScreen(ModalScreen):
    """"Sure?": y or Enter — yes, n or Esc — no. Dismissed with True or False."""

    BINDINGS = named([Binding("y,enter", "answer(True)", _("yes_short")),
                Binding("n,escape", "answer(False)", _("no_short"))])
    CSS = """
    ConfirmScreen { align: center middle; }
    ConfirmScreen > Vertical { width: 70; height: auto; max-height: 80%;
                               border: thick $warning; background: $surface; padding: 1 2; }
    ConfirmScreen #q-title { text-style: bold; }
    """

    def __init__(self, title, text):
        super().__init__()
        self.q_title, self.text = str(title or ""), str(text or "")

    def compose(self) -> ComposeResult:
        with Vertical():
            # Text, not a str: a str is Textual markup — a post's "[/b]" broke the dialog,
            # "[@click=…]" made an action of it
            yield Static(Text(self.q_title), id="q-title")
            yield Static(Text(self.text), id="q-text")
            yield Static(Text(_("tui_yes_no"), style="dim"))

    def action_answer(self, yes):
        self.dismiss(bool(yes))


class AskScreen(ModalScreen):
    """A line to type: Enter — done (dismissed with the text), Esc — never mind (None)."""

    BINDINGS = named([Binding("escape", "cancel", _("cancel"))])
    CSS = """
    AskScreen { align: center middle; }
    AskScreen > Vertical { width: 76; height: auto; border: thick $primary;
                           background: $surface; padding: 1 2; }
    """

    def __init__(self, title, question, text="", allow_empty=False):
        super().__init__()
        self.q_title, self.question = str(title or ""), str(question or "")
        self.text, self.allow_empty = str(text or ""), allow_empty

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(Text(self.q_title, style="bold"))
            yield Static(Text(self.question))
            yield Input(value=self.text, id="ask")

    def on_mount(self):
        self.query_one("#ask", Input).focus()

    def on_input_submitted(self, e: Input.Submitted):
        e.stop()
        if e.value.strip() or self.allow_empty:
            self.dismiss(e.value)

    def action_cancel(self):
        self.dismiss(None)


class ChoiceItem(ListItem):
    def __init__(self, label, value, enabled=True):
        super().__init__(Label(Text(label, style="" if enabled else "dim")))
        self.value = value
        self.enabled = enabled


class MenuScreen(ModalScreen):
    """A menu: [(label, value)] or [(label, value, hint)], "-" a line between. Enter —
    dismissed with the value, Esc — with None. A post's ⋯ menu and the ≡ menu are these.
    An item's hint (the windows' tooltip) shows under the menu while it is chosen."""

    BINDINGS = named([Binding("escape,q", "cancel", _("tui_back")),
                Binding("j", "down", show=False), Binding("k", "up", show=False)])
    CSS = """
    MenuScreen { align: center middle; }
    MenuScreen > Vertical { width: 64; height: auto; max-height: 90%;
                            border: thick $primary; background: $surface; }
    MenuScreen #menu-title { padding: 0 1; background: $primary-background;
                             text-style: bold; }
    MenuScreen ListView { height: auto; max-height: 40; }
    MenuScreen #menu-hint { padding: 0 1; color: $text-muted; height: auto; }
    """

    def __init__(self, title, items):
        super().__init__()
        self.m_title = str(title or "")
        self.items = list(items)

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(Text(self.m_title), id="menu-title")
            yield ListView(*[ChoiceItem("─" * 20, None, False) if it == "-" else
                             ChoiceItem(it[0], it[1]) for it in self.items], id="menu")
            yield Static("", id="menu-hint")

    def on_mount(self):
        lv = self.query_one("#menu", ListView)
        lv.focus()
        for i, it in enumerate(lv.children):
            if isinstance(it, ChoiceItem) and it.enabled:
                lv.index = i
                break

    def labels(self):
        """What the menu offers, in order (the walks and the scenario read this)."""
        return [it[0] for it in self.items if it != "-"]

    def hint_of(self, index):
        """The hint of the item at index of the list (lines included), or ""."""
        it = self.items[index] if 0 <= index < len(self.items) else "-"
        return it[2] if it != "-" and len(it) > 2 else ""

    def on_list_view_highlighted(self, e: ListView.Highlighted):
        e.stop()
        lv = self.query_one("#menu", ListView)
        hint = self.hint_of(lv.index if lv.index is not None else -1)
        box = self.query_one("#menu-hint", Static)
        box.update(Text(hint, style="dim"))
        box.display = bool(hint)

    def on_list_view_selected(self, e: ListView.Selected):
        e.stop()
        if isinstance(e.item, ChoiceItem) and e.item.enabled:
            self.dismiss(e.item.value)

    def action_down(self):
        self.query_one("#menu", ListView).action_cursor_down()

    def action_up(self):
        self.query_one("#menu", ListView).action_cursor_up()

    def action_cancel(self):
        self.dismiss(None)


class ChooseScreen(ModalScreen):
    """One of a few answers (how long a mute lasts…), and maybe a box to tick: Enter on
    an answer — dismissed with (key, ticked), space or t — the box, Esc — None. The
    host's choose() (common/timed.py) is this."""

    BINDINGS = named([Binding("escape,q", "cancel", _("tui_back")),
                Binding("space,t", "tick", "☑"),
                Binding("j", "down", show=False), Binding("k", "up", show=False)])
    CSS = """
    ChooseScreen { align: center middle; }
    ChooseScreen > Vertical { width: 64; height: auto; max-height: 90%;
                              border: thick $primary; background: $surface; }
    ChooseScreen #choose-title { padding: 0 1; background: $primary-background;
                                 text-style: bold; }
    ChooseScreen #choose-text { padding: 0 1; }
    ChooseScreen ListView { height: auto; max-height: 20; }
    ChooseScreen #choose-check { padding: 0 1; }
    """

    def __init__(self, title, text, options, check=None):
        super().__init__()
        self.c_title, self.text = str(title or ""), str(text or "")
        self.options = list(options)
        self.check = str(check) if check else ""
        self.ticked = False

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(Text(self.c_title), id="choose-title")
            if self.text:
                yield Static(Text(self.text), id="choose-text")
            yield ListView(*[ChoiceItem(label, key) for key, label in self.options],
                           id="choose")
            if self.check:
                yield Static(self.check_line(), id="choose-check")

    def check_line(self):
        return Text(("☑ " if self.ticked else "☐ ") + self.check + "  (t)")

    def on_mount(self):
        lv = self.query_one("#choose", ListView)
        lv.focus()
        lv.index = 0

    def labels(self):
        return [label for _k, label in self.options]

    def action_tick(self):
        if self.check:
            self.ticked = not self.ticked
            self.query_one("#choose-check", Static).update(self.check_line())

    def on_list_view_selected(self, e: ListView.Selected):
        e.stop()
        if isinstance(e.item, ChoiceItem):
            self.dismiss((e.item.value, self.ticked))

    def action_down(self):
        self.query_one("#choose", ListView).action_cursor_down()

    def action_up(self):
        self.query_one("#choose", ListView).action_cursor_up()

    def action_cancel(self):
        self.dismiss(None)


# ---- a place: common/places.py drawn in the terminal -------------------------------------

def _md_parser():
    """CommonMark with tables, no linkify: Textual's own default wants linkify-it, which
    a system may not have (and the help needs none: its links are written out)."""
    from markdown_it import MarkdownIt
    return MarkdownIt("commonmark").enable("table")


class RowItem(ListItem):
    """A row of a place that isn't a post: words, and its buttons numbered."""

    def __init__(self, row, body):
        super().__init__(Static(body, classes="post"))
        self.row = row
        self.key = row.key


def row_text(row):
    t = Text(row.title or "", style="bold" if row.kind in ("account", "tag", "item")
             else ("bold underline" if row.kind == "heading" else ""))
    if row.line:
        t.append("\n" + row.line, style="dim")
    if row.buttons:
        t.append("\n")
        for i, b in enumerate(row.buttons, 1):
            if i > 1:
                t.append("  ")
            t.append(f"{i}", style="bold cyan")
            t.append(" " + b.label, style="cyan" if b.primary else "")
    return t


def qr_text(row):
    """A QR code row (common/qr.rows) in half blocks: light on a dark ground, as a scanner
    wants it whatever the terminal's colours."""
    from ..common.qr import blocks
    t = Text("\n".join(blocks(row.data or ())), style="white on black", no_wrap=True)
    if row.line:
        t.append("\n" + row.line, style="dim")
    return t


class PlaceScreen(Screen):
    """A place (common/places.py) as the terminal draws it: the hint, the tabs ([ / ]),
    the rows (Enter — a post's thread, a person's profile, else the row's first button;
    1…9 — its buttons), a form (Ctrl+S — its button) and "more" at the end."""

    BINDINGS = named([Binding("escape,q", "back", _("tui_back")),
                Binding("j", "cursor_down", show=False), Binding("k", "cursor_up", show=False),
                Binding("left_square_bracket", "tab(-1)", _("tui_tab_prev")),
                Binding("right_square_bracket", "tab(1)", _("tui_tab_next")),
                Binding("ctrl+s", "submit", _("tui_submit")),
                *[Binding(str(i), f"press({i})", show=False) for i in range(1, 10)],
                Binding("r", "reply", _("reply"), show=False),
                Binding("f", "fav", _("fav"), show=False),
                Binding("z", "dislike", _("dislike"), show=False),
                Binding("b", "boost", _("boost"), show=False),
                Binding("m", "bookmark", _("bookmark"), show=False),
                Binding("p", "profile", _("tui_profile"), show=False),
                Binding("full_stop", "post_menu", "⋯", show=False),
                # the help's pages, as the windows' ← and →
                Binding("alt+left", "help_back", _("help_back")),
                Binding("alt+right", "help_forward", _("help_forward"))])
    CSS = """
    PlaceScreen { overflow: hidden hidden; layout: vertical; }
    PlaceScreen #title { height: 1; padding: 0 1; background: $primary-background; }
    PlaceScreen #hint { height: auto; max-height: 4; padding: 0 1; color: $text-muted; }
    PlaceScreen #tabs { height: auto; padding: 0 1; }
    PlaceScreen #form { height: auto; max-height: 60%; padding: 0 1;
                        border-bottom: solid $primary-background; }
    PlaceScreen #form Input, PlaceScreen #form Select { width: 1fr; }
    PlaceScreen #form TextArea { height: 6; }
    PlaceScreen #form .checks { height: auto; }
    PlaceScreen #form .tip { height: auto; margin-bottom: 1; }
    PlaceScreen #posts { height: 1fr; }
    PlaceScreen #posts > ListItem { padding: 0 1 1 1; }
    """

    def __init__(self, name, arg="", tab="", cursor="", anchor=""):
        super().__init__()
        self.name_, self.arg, self.tab, self.cursor = name, str(arg or ""), tab, cursor
        self.anchor = anchor
        self.page = None
        self.form_widgets = {}

    @property
    def places(self):
        return places_mod.Places(self.app.core, self.app.date_words)

    def compose(self) -> ComposeResult:
        yield Static(_("loading"), id="title")
        yield Static("", id="hint")
        yield Static("", id="tabs")
        yield VerticalScroll(id="form")
        from .app import PostList  # app imports this module
        yield PostList(id="posts")
        yield from footer(self.app.core.cfg)

    async def on_mount(self):
        try:
            self.query_one("#posts", ListView).focus()
        except NoMatches:  # closed as it opened (a busy machine): nothing to load into
            return
        await self.load()

    async def load(self):
        try:
            page = await asyncio.to_thread(self.places.page, self.name_, self.arg, self.tab,
                                           self.cursor)
        except Exception as e:  # noqa: BLE001 — said on the screen
            log.info("place %s: %s", self.name_, e.__class__.__name__)
            self.query_one("#title", Static).update(Text(_("load_failed", err=e), style="red"))
            return
        if not self.is_attached:
            return
        await self.show(page)

    async def show(self, page):
        self.page = page
        self.tab = page.tab
        self.query_one("#title", Static).update(Text(page.title, style="bold"))
        self.query_one("#hint", Static).update(Text(page.hint or ""))
        self.query_one("#hint", Static).display = bool(page.hint)
        tabs = Text()
        for i, (key, words) in enumerate(page.tabs):
            if i:
                tabs.append("  ")
            tabs.append(f" {words} ", style="reverse bold" if key == page.tab else "")
        self.query_one("#tabs", Static).update(tabs)
        self.query_one("#tabs", Static).display = bool(page.tabs)
        await self.show_form(page)
        lv = self.query_one("#posts", ListView)
        keep, self._keep_key = getattr(self, "_keep_key", None), None
        await lv.clear()
        await lv.extend(self.items(page))
        if len(lv.children):
            # after a button of a row (↓ in the lane editor): that row again, where it is
            # now — not the first one (10.11)
            at = next((i for i, x in enumerate(lv.children)
                       if keep is not None and getattr(x, "key", None) == keep), 0)
            lv.index = at
            if at:
                lv.scroll_to_widget(lv.children[at], animate=False)
        self.app.load_pictures([x for x in lv.children if hasattr(x, "entry")])

    def items(self, page):
        from .app import PostItem, render
        from .model import show_post
        core = self.app.core
        width = max(30, (self.size.width or 80) - 6)
        posts = [r.data for r in page.rows if r.kind == "post"]
        short = core.short_ids(posts) if posts else {}
        unread = core.unread(posts) if posts else set()
        out = []
        for r in page.rows:
            if r.kind == "post":
                e = r.data
                out.append(PostItem(e, render(show_post(core, e, short.get(real(e).id),
                                                        e.id in unread, width=width)),
                                    key=e.id))
            elif r.kind == "html":
                md = r.data if isinstance(r.data, str) else None
                if md is not None:
                    item = ListItem(Markdown(md, classes="help", parser_factory=_md_parser))
                    item.key = r.key
                    out.append(item)
                else:
                    from ...model.text import html_to_text
                    out.append(RowItem(r, Text(html_to_text(r.title))))
            elif r.kind == "qr":
                out.append(RowItem(r, qr_text(r)))
            else:
                out.append(RowItem(r, row_text(r)))
        if not page.rows and page.empty:
            out.append(ListItem(Static(Text(page.empty, style="dim"))))
        if page.more is not None:
            more = places_mod.Row("item", "▼ " + page.more.label, buttons=(page.more,))
            out.append(RowItem(more, Text("▼ " + page.more.label, style="cyan")))
        return out

    async def show_form(self, page):
        box = self.query_one("#form", VerticalScroll)
        await box.remove_children()
        self.form_widgets = {}
        box.display = bool(page.form or page.submit)
        # a place that is all form (the settings): the form takes the screen
        box.styles.max_height = "75%" if page.name == "settings" else "60%"
        if not box.display:
            return
        widgets = []
        for f in page.form:
            if f.kind == "check":
                w = Checkbox(Text(f.label), bool(f.value))
                widgets.append(w)
            elif f.kind == "checks":
                if f.label:
                    widgets.append(Label(Text(f.label)))
                boxes = [(v, Checkbox(Text(words), v in (f.value or ())))
                         for v, words in f.choices]
                row = Horizontal if len(boxes) <= 4 else Vertical  # many: one under another
                widgets.append(row(*[b for _v, b in boxes], classes="checks"))
                w = boxes
            elif f.kind == "choice":
                widgets.append(Label(Text(f.label)))
                w = Select([(words, v) for v, words in f.choices], value=f.value,
                           allow_blank=False)
                widgets.append(w)
            elif f.kind == "text":
                widgets.append(Label(Text(f.label)))
                w = TextArea(str(f.value or ""))
                widgets.append(w)
            else:
                widgets.append(Label(Text(f.label)))
                w = Input(value=str(f.value or ""), placeholder=f.label,
                          password=f.kind == "secret")
                widgets.append(w)
            self.form_widgets[f.name] = w
            if f.tip:
                widgets.append(Static(Text(f.tip, style="dim"), classes="tip"))
        if page.submit is not None:
            widgets.append(Button(page.submit.label + "  (Ctrl+S)", id="submit",
                                  variant="primary" if page.submit.primary else "default"))
        await box.mount(*widgets)
        first = next((w for w in widgets if isinstance(w, (Input, TextArea))), None)
        if first is not None and page.name in ("search",) and not page.arg:
            first.focus()

    def values(self):
        out = {}
        for name, w in self.form_widgets.items():
            if isinstance(w, list):
                out[name] = [v for v, b in w if b.value]
            elif isinstance(w, TextArea):
                out[name] = w.text
            elif isinstance(w, (Checkbox, Input, Select)):
                out[name] = w.value
        return out

    # ---- doing ----------------------------------------------------------------------
    async def act(self, btn, values=None, confirmed=False, answer=None):
        out = await asyncio.to_thread(self.places.act, *btn.act, values=values,
                                      confirmed=confirmed, answer=answer)
        if out.confirm:
            def then(yes):
                if yes:
                    self.app.call_next(self.act, btn, values, True, answer)
            self.app.push_screen(ConfirmScreen(btn.label, out.confirm), then)
            return
        if out.ask:
            def got(text):
                if text is not None:
                    self.app.call_next(self.act, btn, values, confirmed, text)
            self.app.push_screen(AskScreen(*out.ask), got)
            return
        if out.error:
            self.app.show_error(out.error)
            return
        if out.copy:  # the terminal's clipboard (OSC 52), where it has one
            copy = getattr(self.app, "copy_to_clipboard", None)
            try:
                copy(out.copy)
            except Exception:  # noqa: BLE001 — none: the message says it all the same
                pass
        if out.message:
            self.app.notify(out.message)
        if out.compose:
            self.app.host.compose(**out.compose)
        if out.open:
            if out.open.get("back"):
                self.app.pop_screen()
                return
            if out.open.get("page") == self.name_ and not out.open.get("back"):
                self.arg = out.open.get("arg", self.arg)
                self.tab = out.open.get("tab", "") or self.tab
                self.cursor = out.open.get("cursor", "")
                await self.load()
                return
            self.app.open_thing(out.open)
            return
        if out.refresh:
            self.cursor = ""
            item = self.current_item()
            self._keep_key = getattr(item, "key", None)
            await self.load()

    def current_item(self):
        return self.query_one("#posts", ListView).highlighted_child

    def current(self):
        item = self.current_item()
        return getattr(item, "entry", None)

    async def action_press(self, n):
        item = self.current_item()
        row = getattr(item, "row", None)
        if row is not None and 0 < n <= len(row.buttons):
            await self.act(row.buttons[n - 1])

    async def on_list_view_selected(self, e: ListView.Selected):
        e.stop()
        item = e.item
        if hasattr(item, "entry"):
            at = getattr(item, "open_at", None) or self.app.core.open_at()
            self.app.push_screen(self.app.thread_screen(real(item.entry).id, at))
            return
        row = getattr(item, "row", None)
        if row is None:
            return
        if row.kind == "account" and row.data is not None and not row.buttons:
            self.app.push_screen(self.app.profile_screen(row.data.id))
        elif row.buttons:
            await self.act(row.buttons[0])

    async def action_submit(self):
        if self.page is not None and self.page.submit is not None:
            await self.act(self.page.submit, self.values())

    async def on_button_pressed(self, e: Button.Pressed):
        if e.button.id == "submit":
            e.stop()
            await self.action_submit()

    async def on_input_submitted(self, e: Input.Submitted):
        e.stop()
        if self.page is not None and self.page.submit is not None and len(self.form_widgets) == 1:
            await self.action_submit()  # one line (search, a list's name): Enter sends

    async def action_tab(self, d):
        if self.page is None or not self.page.tabs:
            return
        keys = [k for k, _w in self.page.tabs]
        i = keys.index(self.tab) if self.tab in keys else 0
        self.tab = keys[(i + d) % len(keys)]
        self.cursor = ""
        await self.load()

    def action_back(self):
        self.app.pop_screen()

    def _help_fwd(self):
        """Pages left by ← (alt+left), for →; the app keeps them, the screens come and go."""
        if not hasattr(self.app, "help_forward_pages"):
            self.app.help_forward_pages = []
        return self.app.help_forward_pages

    def check_action(self, action, parameters):
        if action in ("help_back", "help_forward"):
            if self.name_ != "help":
                return False
            if action == "help_back":
                stack = self.app.screen_stack
                return len(stack) > 1 and getattr(stack[-2], "name_", "") == "help" or None
            return bool(self._help_fwd()) or None
        return True

    def action_help_back(self):
        """← in the help: the page before this one (the one under it on the stack)."""
        stack = self.app.screen_stack
        if self.name_ == "help" and len(stack) > 1 and getattr(stack[-2], "name_", "") == "help":
            self._help_fwd().append((self.arg, self.anchor))
            self.app.pop_screen()

    def action_help_forward(self):
        """→ in the help: the page ← left."""
        fwd = self._help_fwd()
        if self.name_ == "help" and fwd:
            page, anchor = fwd.pop()
            self.app.push_screen(PlaceScreen("help", page, anchor=anchor))

    def action_cursor_down(self):
        self.query_one("#posts", ListView).action_cursor_down()

    def action_cursor_up(self):
        self.query_one("#posts", ListView).action_cursor_up()

    # a post in a place: the lane's keys
    def _post_key(self, name):
        st = self.current()
        if st is not None:
            getattr(self.app, "post_" + name)(st, self)

    def action_reply(self):
        self._post_key("reply")

    def action_fav(self):
        self._post_key("fav")

    def action_dislike(self):
        self._post_key("dislike")

    def action_boost(self):
        self._post_key("boost")

    def action_bookmark(self):
        self._post_key("bookmark")

    def action_profile(self):
        st = self.current()
        if st is not None:
            self.app.push_screen(self.app.profile_screen(real(st).author.id))

    def action_post_menu(self):
        st = self.current()
        if st is not None:
            self.app.post_menu(st)

    def status_changed(self, _st):
        self.app.call_next(self.load)

    async def on_markdown_link_clicked(self, e):
        """A link in the help: another page of it, or the web."""
        e.stop()
        href = getattr(e, "href", "") or ""
        if href.startswith("fedtail:help/"):
            page, _s, anchor = href[len("fedtail:help/"):].partition("#")
            self._help_fwd().clear()  # a new way: what ← left is gone, as in a browser
            self.app.push_screen(PlaceScreen("help", page, anchor=anchor))
        else:
            self.app.open_thing(self.places.help_target(href, self.arg or "index").open or {})


# ---- the editor ------------------------------------------------------------------------

VISIBILITIES = ("public", "unlisted", "followers", "direct")
VIS_WORD = {"public": "vis_public", "unlisted": "vis_unlisted", "followers": "vis_private",
            "direct": "vis_direct"}


class EmojiScreen(ModalScreen):
    """The emoji picker: a Standard tab (post.emoji_standard) and the server's, a search
    line. Dismissed with the text to put into the editor (the emoji, or ":shortcode: "),
    None with Esc. Down / Up go to the list, Enter chooses, Ctrl+Left / Ctrl+Right change
    the tab. What each tab lists comes from common/compose.py (the core searches)."""

    BINDINGS = named([Binding("escape", "cancel", _("tui_back")),
                Binding("down", "to_list(1)", show=False, priority=True),
                Binding("up", "to_list(-1)", show=False, priority=True),
                Binding("ctrl+right", "tab(1)", show=False, priority=True),
                Binding("ctrl+left", "tab(-1)", show=False, priority=True)])
    CSS = """
    EmojiScreen { align: center middle; }
    EmojiScreen > Vertical { width: 64; height: 80%; border: thick $primary;
                             background: $surface; }
    EmojiScreen #e-title { padding: 0 1; background: $primary-background;
                           text-style: bold; }
    EmojiScreen TabbedContent { height: 1fr; }
    EmojiScreen TabPane { padding: 0; }
    EmojiScreen OptionList { height: 1fr; }
    EmojiScreen #e-settings { margin: 0 1; }
    """

    def __init__(self, standard=True):
        super().__init__()
        self.standard_on = bool(standard)
        self.server_items = None   # None: not loaded yet
        self.values = {"e-server": []}  # per tab: option index -> the text it puts in
        if self.standard_on:
            self.values["e-standard"] = []

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(Text(_("emoji_title")), id="e-title")
            yield Input(placeholder=_("emoji_search"), id="e-search")
            with TabbedContent(id="e-tabs"):
                if self.standard_on:
                    with TabPane(_("emoji_tab_standard"), id="e-standard"):
                        yield OptionList(id="e-standard-list")
                with TabPane(_("emoji_tab_server"), id="e-server"):
                    yield OptionList(id="e-server-list")
            # the emoji's options, at hand where emoji are picked (none found them, 19.11)
            yield Button(_("emoji_settings"), id="e-settings", tooltip=_("emoji_settings_tip"))

    def on_mount(self):
        self.query_one("#e-search", Input).focus()
        for pane in self.values:
            self.fill(pane)
        from .app import Ui  # (closed before the answer: dropped)
        Ui.later(self, self.app.core.emoji_all(), ok=self._loaded,
                 fail=lambda _e: self._loaded([]))

    def _loaded(self, items):
        self.server_items = list(items or [])
        self.fill("e-server")

    def fill(self, pane):
        """The list of a tab, drawn anew for the words in the search line."""
        from ..common import compose as cc
        words = self.query_one("#e-search", Input).value
        box = self.query_one("#" + pane + "-list", OptionList)
        box.clear_options()
        values = self.values[pane] = []
        if pane == "e-standard":
            groups = [(t, [(f"{e['char']} :{e['code']}:", e["char"]) for e in g])
                      for t, g in cc.emoji_standard(self.app.core, words)]
        elif self.server_items is None:
            groups = []
        else:
            groups = [(t, [(f":{e['shortcode']}:", f":{e['shortcode']}: ") for e in g])
                      for t, g in cc.emoji_server(self.server_items, words)]
        options = []
        for title, rows in groups:
            if title:
                options.append(Option(Text(title, style="bold"), disabled=True))
                values.append(None)
            for label, value in rows:
                options.append(Option(label))
                values.append(value)
        if not options and (pane == "e-standard" or self.server_items is not None):
            none = "emoji_server_none" if pane == "e-server" and not words.strip() \
                else "emoji_none"
            options.append(Option(Text(_(none), style="dim"), disabled=True))
            values.append(None)
        box.add_options(options)
        box.highlighted = next((i for i, v in enumerate(values) if v is not None), None)

    def on_input_changed(self, e: Input.Changed):
        e.stop()
        for pane in self.values:
            self.fill(pane)

    def _active(self):
        return self.query_one("#e-tabs", TabbedContent).active

    def on_input_submitted(self, e: Input.Submitted):
        e.stop()
        self._choose(self.query_one("#" + self._active() + "-list", OptionList).highlighted)

    def on_option_list_option_selected(self, e: OptionList.OptionSelected):
        e.stop()
        self._choose(e.option_index)

    def _choose(self, index):
        values = self.values.get(self._active(), [])
        if index is not None and 0 <= index < len(values) and values[index] is not None:
            self.dismiss(values[index])

    def action_to_list(self, step):
        box = self.query_one("#" + self._active() + "-list", OptionList)
        box.focus()
        if step > 0:
            box.action_cursor_down()
        else:
            box.action_cursor_up()

    def action_tab(self, step):
        tabs = self.query_one("#e-tabs", TabbedContent)
        panes = [p.id for p in tabs.query(TabPane)]
        tabs.active = panes[(panes.index(tabs.active) + step) % len(panes)]

    def action_cancel(self):
        self.dismiss(None)

    def on_button_pressed(self, e: Button.Pressed):
        if e.button.id == "e-settings":
            e.stop()
            app = self.app
            self.dismiss(None)
            app.push_screen(PlaceScreen("settings", "emoji"))  # its search at the emoji


class PostText(TextArea):
    """The editor's text. A paste that is files — their paths, as a terminal gives a
    file dropped on it — attaches them (common/compose.pasted_files: Qt and GTK take a
    pasted or dropped file; here it went into the text as its path, 23.11); any other
    paste is text, as ever."""

    async def _on_paste(self, event):
        from ..common.compose import pasted_files
        files = pasted_files(event.text)
        attach = getattr(self.screen, "attach_files", None)
        if files and attach is not None and not self.read_only:
            event.stop()
            event.prevent_default()  # (TextArea's own handler, run after this one)
            attach(files)


class ComposeScreen(Screen):
    """A whole post: the text (several lines), the warning, who sees it, the language.
    What it starts with and how drafts are kept are the windows' (common/compose.py).
    Ctrl+S — send; Esc — away (the draft is kept, as in the windows)."""

    BINDINGS = named([Binding("ctrl+s", "send", _("tui_send")),
                Binding("ctrl+o", "extras", "📎 " + _("tui_extras")),
                Binding("ctrl+e", "emoji", _("emoji_pick"), priority=True),
                # Ctrl+R: Textual keeps Ctrl+P for its command palette, above any screen
                Binding("ctrl+r", "preview", _("preview")),
                # priority: Textual's TextArea takes F7 for "select all" otherwise
                Binding("f7", "spell", _("spell_check"), priority=True),
                Binding("escape", "leave", _("web_cancel"))])
    CSS = """
    ComposeScreen { layout: vertical; padding: 0 1; }
    ComposeScreen #c-extras { height: auto; color: $accent; }
    ComposeScreen #c-title { height: 1; background: $primary-background; padding: 0 1; }
    ComposeScreen #c-context { height: auto; max-height: 8; color: $text-muted; }
    ComposeScreen #c-hint { height: auto; color: $text-muted; }
    ComposeScreen #c-count { height: auto; color: $text-muted; }
    ComposeScreen #c-suggest { height: auto; color: $text-muted; }
    ComposeScreen #c-text { height: 1fr; }
    ComposeScreen #c-side { height: 1fr; }
    ComposeScreen #c-format.row { height: 1; }
    ComposeScreen #c-format.column { width: 7; height: auto; }
    ComposeScreen #c-format Button { height: 1; min-width: 5; border: none; margin: 0 1 0 0; }
    ComposeScreen #c-row { height: auto; }
    ComposeScreen #c-tools { height: 1; }
    ComposeScreen #c-tools Button { height: 1; min-width: 8; border: none; margin: 0 1 0 0; }
    ComposeScreen #c-tools #c-pics { width: auto; }
    ComposeScreen #c-row Select { width: 30; }
    ComposeScreen #c-row Input { width: 1fr; }
    """

    def __init__(self, reply_to=None, invite=False, edit=None, quote=None, text=None,
                 warning="", visibility=None, language=""):
        super().__init__()
        self.reply_to, self.invite, self.edit, self.quote = reply_to, invite, edit, quote
        self.text0, self.warning0 = text, warning
        self.visibility0, self.language0 = visibility, language
        self.sending = False
        self.gone = False      # sent, to close as soon as nothing stands over the editor
        self.key = None
        self.start = None
        self.initial = None
        self.media = []        # [(path, description)]
        self.covers = {}       # a video's or a sound's path -> its cover picture's path
        self.edit_alts = {}    # editing my post: its picture's id -> the new description
        self.poll = None       # {"options", "expires_in", "multiple"}
        self.sensitive = False
        self.pictures = ""     # this post's pictures: a preset, one's own, "" — as set
        self.when = ""         # "2026-10-23 09:30": later, else now
        self.alt_ok = False    # "send as is" said once: pictures without a description go

    def compose(self) -> ComposeResult:
        from ..common import compose as cc
        core = self.app.core
        self.key = cc.draft_key(core, self.reply_to, self.quote, self.edit, self.invite)
        st = cc.start(core, self.key, self.reply_to, self.text0 or "", self.invite)
        if self.text0 and not st.restored and self.edit is None and self.reply_to is not None \
                and not self.invite:  # a reply with a quote: the mentions, then the quote
            mentions = st.text if st.text.strip() != self.text0.strip() else ""
            st.text = (mentions.rstrip() + "\n" if mentions.strip() else "") + self.text0
        if self.edit is not None and not st.restored:
            st.text = self.text0 or ""
            st.cw = self.warning0 or ""
            st.visibility = self.visibility0 or st.visibility
        if self.visibility0 and not st.restored:
            st.visibility = self.visibility0
        if self.warning0 and not st.restored:
            st.cw = self.warning0
        if self.language0 and not st.restored:
            st.language = self.language0
        self.start = st
        if self.edit is not None:
            title = _("compose_edit")
        elif self.quote is not None:
            title = _("compose_quote")
        elif self.invite:
            title = _("compose_invite")
        elif self.reply_to is not None:
            title = _("compose_reply")
        else:
            title = _("compose_new")
        from ..common.editorparts import part_on
        self.parts = {w: part_on(core.cfg, w) for w in
                      ("emoji", "visibility", "language", "title", "more", "hints")}
        if self.parts["title"]:  # post.editor_parts: the title line (Esc, Ctrl+S stay)
            yield Static(Text(title + "  ·  Ctrl+S — " + _("send").split(" (")[0],
                              style="bold"), id="c-title")
        ctx = self.reply_to or self.quote
        if ctx is not None:
            from ...model.text import snippet
            p = real(ctx)
            yield Static(Text(("❝ " if self.quote is not None else "↳ ") + "@" + p.author.handle
                              + ": " + snippet(p, 400)), id="c-context")
        if not self.parts["hints"]:  # post.editor_parts: the general tips under the title
            pass
        elif self.edit is not None:
            yield Static(_("edit_hint") + " " + _("edit_media_kept"), id="c-hint")
        elif st.hint:
            yield Static(_(st.hint), id="c-hint")
        vis = "followers" if st.visibility == "private" else st.visibility
        # all accounts in one window: whom it goes from, whole @name@server (as the windows)
        rid = None if self.reply_to is None else getattr(real(self.reply_to), "id",
                                                         self.reply_to)
        pick = getattr(core, "post_accounts", None)
        accounts, first = pick(rid) if pick is not None else ([], "")
        self.accounts = accounts if len(accounts) > 1 and self.edit is None else []
        self.from_first = first or ""  # the account that got the post replied to
        with Horizontal(id="c-row"):
            if self.accounts:
                yield Select([(_("post_from", acct=h), k) for k, h in self.accounts],
                             value=first if first in [k for k, _h in self.accounts] else "",
                             allow_blank=False, id="c-from")
            circles = cc.circle_choices(core) if self.edit is None else []  # Friendica's
            pick_vis = Select([(_(VIS_WORD[v]), v) for v in VISIBILITIES]
                              + [(label, v) for v, label in circles],
                              value=vis if vis in (*VISIBILITIES, *(v for v, _l in circles))
                              else "direct" if cc.is_circle(vis) else "followers",
                              allow_blank=False, id="c-vis")
            pick_vis.display = self.parts["visibility"]  # (left out: still holds the value)
            yield pick_vis
            cw = Input(value=st.cw or "", placeholder=_("cw_placeholder"), id="c-cw")
            # post.cw_field: the warning's field from the start, or behind Ctrl+O →
            # "Warning" (as the windows' button) — the terminal showed it always (21.11)
            cw.display = bool(st.cw) or bool(core.cfg["post"].get("cw_field", False))
            yield cw
            lang_in = Input(value=st.language or "", placeholder=_("lang_label"), id="c-lang")
            lang_in.display = self.parts["language"]
            yield lang_in
        if self.edit is None and cc.title_field(core):  # Friendica: the post's title
            yield Input(value=st.title, placeholder=_("compose_title"), id="c-post-title",
                        tooltip=_("compose_title_tip"))
        pics = self.edit is None and cc.picture_choice_on(core.cfg)  # post.picture_choice
        tools = Horizontal(id="c-tools")
        tools.display = self.parts["emoji"] or self.parts["more"] or pics
        with tools:
            if self.parts["emoji"]:
                yield Button(_("emoji_pick"), id="c-emoji", tooltip=_("emoji_pick_tip"))
            if self.parts["more"]:  # the terminal's ⋯: a new draft, the drafts waiting
                if core.shelvable(self.key) and core.cfg["post"].get("drafts_place", True):
                    yield Button(_("draft_shelve"), id="c-shelve",
                                 tooltip=_("draft_shelve_tip"))
                # "Drafts (N)": the ones set aside, right here (they were in the menu only)
                n = core.drafts_waiting(self.key)
                b = Button("🗂 " + _("drafts_waiting", n=n), id="c-drafts",
                           tooltip=_("drafts_waiting_tip"))
                b.display = n > 0
                yield b
            # this post's pictures (post.picture_presets): a preset or one's own, the
            # settings untouched (a tester, 100) — Ctrl+O has it too; an edit keeps its own
            if pics:
                yield Button(_("pics_choice", name=_("pics_as_set")), id="c-pics",
                             tooltip=_("pics_tip"))
        from ..common import markup
        where = markup.place(core.cfg, getattr(core, "markdown", False))
        # the formatting buttons (post.format_bar), clicked with the mouse (the terminal's
        # Ctrl+B/I/K belong to the text field): a column beside the text or a row
        if where in markup.VERTICAL:
            with Horizontal(id="c-side"):
                if where == "left":
                    yield from self._format_buttons(Vertical, markup)
                yield PostText("", id="c-text")
                if where == "right":
                    yield from self._format_buttons(Vertical, markup)
        else:
            if where == "top":
                yield from self._format_buttons(Horizontal, markup)
            yield PostText("", id="c-text")
            if where == "bottom":
                yield from self._format_buttons(Horizontal, markup)
        yield Static("", id="c-suggest")
        yield Static("", id="c-count")
        yield Static("", id="c-extras")
        yield from footer(self.app.core.cfg)

    def _format_buttons(self, box, markup):
        with box(id="c-format", classes="column" if box is Vertical else "row"):
            for f in markup.FORMATS:
                b = Button(f.face, id="fmt-" + f.name, tooltip=_(f.tip))
                b.can_focus = False  # the selection stays in the text
                yield b

    def on_button_pressed(self, e: Button.Pressed):
        """A formatting button (common/markup.py): Markdown around the selection."""
        bid = e.button.id or ""
        if bid == "c-emoji":
            e.stop()
            self.action_emoji()
        elif bid == "c-shelve":
            e.stop()
            self.shelve()
        elif bid == "c-drafts":
            e.stop()
            self.app.push_screen(PlaceScreen("drafts"))
        elif bid == "c-pics":
            e.stop()
            self.pictures_menu()
        elif bid.startswith("fmt-"):
            e.stop()
            self.format_text(bid[4:])

    def action_emoji(self):
        """Ctrl+E / the button: the emoji picker; what it chooses goes in at the cursor."""
        def chosen(text):
            if text:
                ta = self.query_one("#c-text", TextArea)
                ta.insert(text)
                ta.focus()
        std = self.app.core.cfg["post"].get("emoji_standard", True)
        self.app.push_screen(EmojiScreen(std), chosen)

    def shelve(self):
        """"New draft": what is typed is kept (as Esc would), set aside in Drafts by the
        core, and the editor starts clean."""
        if self.sending:  # (the core has it: there's nothing here to keep)
            return
        core = self.app.core
        core.save_draft(self.key, self._snapshot(), keep=True)
        if not core.shelve_draft(self.key):
            return
        self.query_one("#c-text", TextArea).load_text("")
        self.query_one("#c-cw", Input).value = ""
        self.media, self.covers, self.poll, self.sensitive = [], {}, None, False
        self.set_pictures("")
        self.show_extras()
        self.show_count()
        self.start.restored = False
        self.initial = self._snapshot()
        n = core.drafts_waiting(self.key)
        for drafts in self.query("#c-drafts"):  # (post.editor_parts "more" left out: none)
            drafts.label = "🗂 " + _("drafts_waiting", n=n)
            drafts.display = n > 0
        hint = _("draft_shelved")
        if self.parts["hints"]:
            try:
                self.query_one("#c-hint", Static).update(hint)
            except Exception:  # noqa: BLE001 — no hint line yet: put one in
                self.mount(Static(hint, id="c-hint"), before=0)
        self.query_one("#c-text", TextArea).focus()

    def format_text(self, name):
        from ..common import markup
        ta = self.query_one("#c-text", TextArea)
        text = ta.text
        lines = text.split("\n")

        def index(loc):
            row, col = loc
            return sum(len(x) + 1 for x in lines[:row]) + col

        def location(i, t):
            before = t[:i]
            return before.count("\n"), i - (before.rfind("\n") + 1)
        sel = ta.selection
        got = markup.apply(name, text, index(sel.start), index(sel.end))
        ta.text = got.text
        from textual.widgets.text_area import Selection
        ta.selection = Selection(location(got.start, got.text), location(got.end, got.text))
        ta.focus()

    def on_mount(self):
        if self.accounts:
            self.query_one("#c-from", Select).tooltip = _("post_from_tip")
        ta = self.query_one("#c-text", TextArea)
        ta.text = self.start.text or ""
        self.media = [tuple(m)[:2] for m in self.start.media or ()]
        self.sensitive = bool(self.start.sensitive)
        self.poll = self.start.poll or None
        if self.edit is None and self.start.pictures:
            self.set_pictures(self.start.pictures)
        self.show_extras()
        self.show_count()
        ta.focus()
        at = self.start.cursor
        if at is None:
            ta.move_cursor(ta.document.end)
        else:  # a reply: after the mention, before the copy (post.reply_mentions = "cc")
            before = ta.text[:at]
            ta.move_cursor((before.count("\n"), at - (before.rfind("\n") + 1)))
        self.initial = self._snapshot()
        self.app.core.prepare_completion()  # what #tags and @names complete from
        self.show_suggest()

    # ---- the count, a chain, #CamelCase; whom it goes from --------------------------------
    def show_count(self):
        """n / limit, "a chain of N posts" when it will be split, and the accessibility
        hint for #lowercasetags (post.camelcase_hint) — as the windows' counter."""
        from ..common import compose as cc
        from ..common import editorparts
        core = self.app.core
        text = self.query_one("#c-text", TextArea).text
        cw = self.query_one("#c-cw", Input).value
        try:
            vis = self.query_one("#c-vis", Select).value
        except Exception:  # noqa: BLE001 — not composed yet
            vis = ""
        # the server's limit — of the account it goes from (all accounts in one, 08.11)
        account = None
        if self.accounts:
            try:
                account = self.query_one("#c-from", Select).value or ""
            except Exception:  # noqa: BLE001 — not composed yet
                account = None
        limit = core.post_limit(account, self.reply_to) if hasattr(core, "post_limit") \
            else int(getattr(core.caps, "max_characters", 500) or 500)
        vis = cc.visibility_args(vis)[0]
        c = cc.count(text, cw, limit,
                     core.cfg, reply_to=self.reply_to, visibility=vis if isinstance(vis, str)
                     else "", me=getattr(core, "me", None))
        # post.char_counter: the count itself, or — over the limit with no count — a line
        if editorparts.counter_shown(core.cfg, c):
            line = Text(f"{c.n} / {c.limit}", style="bold red" if c.over else "")
            if c.parts > 1:
                line = Text(_("chain_count", n=c.parts) + " · ") + line
        else:
            line = Text(editorparts.over_warning(core.cfg, c), style="bold red")
        if c.newcomers:  # a private answer that brings someone new in
            line = Text(_("dm_newcomer_typed", who=", ".join(c.newcomers)) + "\n",
                        style="bold red") + line
        if c.flat_tags:
            line.append(("\n" if line.plain else "")
                        + _("camel_hint", tags=", ".join("#" + t for t in c.flat_tags[:3])),
                        style="dim")
        self.query_one("#c-count", Static).update(line)
        return c

    def on_text_area_changed(self, _e):
        self.show_count()
        self.show_suggest()
        self._autosave_soon()

    def on_input_changed(self, e):
        if getattr(e.input, "id", "") == "c-cw":
            self._autosave_soon()

    def _autosave_soon(self):
        """post.drafts_autosave: the draft kept a moment after the last key, as the
        windows' and the page's editors keep theirs — the terminal kept it only on Esc,
        and an SSH dropped lost what was typed (21.11)."""
        core = self.app.core
        if not core.cfg["post"].get("drafts_autosave", True) or self.initial is None:
            return
        timer = getattr(self, "_autosave", None)
        if timer is not None:
            timer.stop()
        from ..common.compose import autosave_ms
        self._autosave = self.set_timer(autosave_ms(core.cfg) / 1000, self._autosave_now)

    def _autosave_now(self):
        self._autosave = None
        if self.sending or not self.is_mounted:
            return
        from ..common import compose as cc
        core = self.app.core
        snap = self._snapshot()
        if snap == self.initial:  # (opened, not touched: not written anew)
            return
        what = cc.keep(snap, self.initial, bool(core.get_draft(self.key)))
        if what == "save":
            core.save_draft(self.key, snap)
            self.initial = snap  # this is what is kept now
        elif what == "delete":
            core.delete_draft(self.key)
            self.initial = {}  # the same words typed anew are new: no draft has them

    # ---- completing #tags, @names, :emoji: (as the windows: common/compose.py) ----------
    def _token(self):
        """(sigil, word) typed right before the cursor, or (None, None)."""
        from ..common import compose as cc
        ta = self.query_one("#c-text", TextArea)
        row, col = ta.cursor_location
        return cc.token_at_end(ta.document.get_line(row)[:col])

    def show_suggest(self):
        """What fits the word before the cursor, as a line under the text — Tab puts the
        first one in (as GTK's editor)."""
        from ..common import compose as cc
        sigil, word = self._token()
        items = cc.suggestions(self.app.core, sigil, word) if sigil else []
        self._offer = (word, items) if cc.worth_offering(items, word) else None
        line = self.query_one("#c-suggest", Static)
        line.update(Text("Tab: " + "  ".join(label for _i, label in items[:6])
                         if self._offer else ""))
        line.display = self._offer is not None

    def complete_by_tab(self):
        """Tab (the app's, app.py action_switch): the first thing offered goes in → True;
        nothing offered, or the text not where the keys are → False, Tab moves on."""
        if not getattr(self, "_offer", None) or getattr(self.focused, "id", "") != "c-text":
            return False
        word, items = self._offer
        ta = self.query_one("#c-text", TextArea)
        row, col = ta.cursor_location
        ta.replace(items[0][0] + " ", (row, col - len(word) - 1), (row, col))
        return True

    def on_select_changed(self, e):
        """All accounts in one window: a reply from another account than the one that
        got the post is looked up on its server — said under the fields."""
        if getattr(e.select, "id", "") == "c-vis":  # made private: whom it adds
            self.show_count()
            return
        if getattr(e.select, "id", "") != "c-from":
            return
        self.show_count()  # another server: its limit
        if self.reply_to is None:
            return
        chosen = e.value or ""
        acct = dict(self.accounts).get(chosen, "")
        hint = _("post_from_other", acct=acct) if chosen != self.from_first else ""
        self.query_one("#c-count", Static).update(Text(hint, style="yellow") if hint else
                                                  "")

    def check_action(self, action, parameters):
        """post.preview = false: no Ctrl+R (nor its word in the footer), as the windows
        have no button then."""
        if action == "preview":
            return bool(self.app.core.cfg["post"].get("preview", True))
        return True

    def action_preview(self):
        """Ctrl+R: the post as it will go (Esc — back to the text)."""
        from .more import PreviewScreen
        text, cw, _vis, _lang = self._fields()
        c = self.show_count()
        self.app.push_screen(PreviewScreen(text, cw, bool(getattr(self.app.core, "markdown",
                                                                  False)),
                                           c.parts, len(self.media)))

    def _snapshot(self):
        from ..common import compose as cc
        text, cw, vis, lang = self._fields()
        return cc.snapshot(text, cw, vis, [list(m) for m in self.media], lang or None,
                           self.sensitive, self.poll, self.pictures,
                           "".join(i.value for i in self.query("#c-post-title")))

    # ---- this post's pictures: a preset or one's own ("Pictures:", Ctrl+O) ----------------
    def pictures_menu(self):
        """"Pictures:" — how this post's pictures are made lighter: as set, a preset
        (post.picture_presets) or one's own line ("jpeg 70 480"); the settings stay."""
        from ..common import compose as cc
        items = [(("● " if choice == self.pictures else "  ") + label, ("pics", choice))
                 for choice, label in cc.picture_menu(self.app.core.cfg)]
        items += ["-", ("  " + _("pics_own"), "own")]

        def chosen(v):
            if v == "own":
                self.app.push_screen(AskScreen(_("pics_own").rstrip("…"), _("pics_own_q"),
                                               self.pictures, allow_empty=True),
                                     self._pictures_own)
            elif isinstance(v, tuple):
                self.set_pictures(v[1])
        self.app.push_screen(MenuScreen(_("pics_choice", name=self._pictures_label()),
                                        items), chosen)

    def _pictures_own(self, text):
        """One's own line typed: understood — this post's; not — said, the old choice kept."""
        from ..common import compose as cc
        if text is None:
            return
        text = " ".join(text.split())
        if text and cc.picture_choice(self.app.core.cfg, text) is None:
            self.app.show_error(_("pics_bad", text=text))
            return
        self.set_pictures(text)

    def _pictures_label(self):
        from ..common import compose as cc
        return cc.picture_label(self.app.core.cfg, self.pictures)

    def set_pictures(self, choice):
        """This post's pictures: a preset's name, one's own ("jpeg 70 480"), "" — as set."""
        self.pictures = choice or ""
        for b in self.query("#c-pics"):
            b.label = _("pics_choice", name=self._pictures_label())
        self._autosave_soon()

    # ---- pictures, a poll, later (Ctrl+O) -------------------------------------------------
    def show_extras(self):
        from ..common import compose as cc
        bits = []
        from pathlib import Path
        for path, alt in self.media:
            bits.append("📎 " + Path(path).name + (f" — {alt}" if alt else
                                                    " — " + _("no_alt")) +
                        (" · " + _("media_cover_set", name=Path(self.covers[path]).name)
                         if path in self.covers else ""))
        for m in self._edit_media():
            alt = self.edit_alts.get(m.ref.id, m.alt)
            bits.append("📎 " + m.kind + (f" — {alt}" if alt else " — " + _("no_alt")))
        if self.media and self.sensitive:
            bits.append("⚠ " + _("sensitive_mark"))
        if self.poll:
            words = dict((s, _(k)) for s, k in cc.POLL_TIMES)
            bits.append("📊 " + " / ".join(self.poll["options"]) + " · " +
                        words.get(self.poll["expires_in"], "") +
                        (" · " + _("poll_several") if self.poll.get("multiple") else ""))
        if self.when:
            bits.append("🕒 " + _("schedule_when") + " " + self.when)
        box = self.query_one("#c-extras", Static)
        box.update(Text("\n".join(bits)))  # names and descriptions: words, no markup
        box.display = bool(bits)

    def action_extras(self):
        from ..common import compose as cc
        caps = self.app.core.caps
        items = []
        new = self.edit is None  # an edit keeps the pictures, takes no poll, no date
        if new and not self.poll and len(self.media) < getattr(caps, "max_media", 4):
            items.append((_("attach"), "attach"))
        from pathlib import Path
        for i, (path, _alt) in enumerate(self.media):
            items.append(("✕ " + _("detach") + " " + Path(path).name, ("detach", i)))
            if self._playable(path):  # a cover for a video or a sound
                items.append(("🖼 " + _("media_cover") + " " + Path(path).name,
                              ("cover", path)))
        for m in self._edit_media():  # my post's pictures stay; their words can change
            items.append(("✎ " + _("alt_title") + ": " + m.kind + " " +
                          (self.edit_alts.get(m.ref.id, m.alt) or "")[:30], ("alt", m.ref.id)))
        if self.media:
            items.append((("☑ " if self.sensitive else "☐ ") + _("sensitive_mark"),
                          "sensitive"))
        if new and not self.media and (self.poll or cc.poll_offered(self.app.core)):
            items.append(((_("detach") + " " if self.poll else "") + _("poll_add"), "poll"))
        if not self.query_one("#c-cw", Input).display:  # post.cw_field off: here
            items.append(("⚠ " + _("cw_add"), "cw"))
        if new and (self.app.core.cfg["post"].get("schedule", True) or self.when):  # post.schedule
            items.append(((_("detach") + " " if self.when else "") + _("schedule"), "when"))
        if self.edit is None:
            from ..common import compose as cc
            if cc.picture_choice_on(self.app.core.cfg):  # post.picture_choice
                items.append(("🖼 " + _("pics_choice", name=self._pictures_label()), "pics"))
            items.append((_("lang_other"), "lang"))
        if self.app.core.cfg["post"].get("spellcheck", True):
            items.append(("abc " + _("spell_check") + " (F7)", "spell"))
        items += ["-", ("🗑 " + _("discard"), "discard")]

        def chosen(v):
            if v == "attach":
                self.app.push_screen(AskScreen(_("attach"), _("tui_attach_path")),
                                     self._attached)
            elif isinstance(v, tuple) and v[0] == "cover":
                self.app.push_screen(AskScreen(_("media_cover"), _("media_cover_tip")),
                                     lambda got, path=v[1]: self._covered(path, got))
                return
            elif isinstance(v, tuple) and v[0] == "alt":
                m = next((x for x in self._edit_media() if x.ref.id == v[1]), None)
                if m is not None:
                    self.app.push_screen(
                        AskScreen(_("alt_title"), _("alt_prompt"),
                                  self.edit_alts.get(m.ref.id, m.alt), allow_empty=True),
                        lambda alt, mid=m.ref.id: self._redescribed(mid, alt))
                return
            elif isinstance(v, tuple):
                path = self.media[v[1]][0]
                del self.media[v[1]]
                self.covers.pop(path, None)
            elif v == "sensitive":
                self.sensitive = not self.sensitive
            elif v == "poll":
                if self.poll:
                    self.poll = None
                else:
                    self.app.push_screen(AskScreen(_("poll_add"), _("tui_poll_options")),
                                         self._polled)
                    return
            elif v == "cw":
                field = self.query_one("#c-cw", Input)
                field.display = True
                field.focus()
                return
            elif v == "when":
                if self.when:
                    self.when = ""
                else:
                    self.app.push_screen(AskScreen(_("schedule"), _("tui_when")),
                                         self._scheduled)
                    return
            elif v == "pics":
                self.pictures_menu()
                return
            elif v == "lang":
                self.app.push_screen(AskScreen(_("lang_other_title"), _("lang_other_ask")),
                                     self._language)
                return
            elif v == "discard":
                self.app.push_screen(ConfirmScreen(_("discard_q_title"), _("discard_q")),
                                     self._discard)
                return
            elif v == "spell":
                self.action_spell()
                return
            self.show_extras()
        self.app.push_screen(MenuScreen("📎 " + _("tui_extras"), items), chosen)

    def attach_files(self, paths):
        """Files given at once (pasted as paths): one — asked for its description, as
        📎 does; several — attached as they are, described from 📎 after."""
        if self.edit is not None:
            self.app.notify(_("edit_media_kept"))
            return
        if len(paths) == 1:
            self._attached(paths[0])
            return
        self.media += [(str(p), "") for p in paths]
        self.show_extras()

    def _attached(self, path):
        from pathlib import Path
        if not path:
            return
        if self.edit is not None:
            self.app.notify(_("edit_media_kept"))
            return
        p = Path(path.strip().strip("'\"")).expanduser()
        if not p.is_file():
            self.app.show_error(_("save_failed", err=str(p)))
            return

        def described(alt):
            self.media.append((str(p), (alt or "").strip()))
            self.show_extras()
        self.app.push_screen(AskScreen(_("alt_title"), _("alt_prompt"), allow_empty=True),
                             described)

    @staticmethod
    def _playable(path):
        import mimetypes
        kind = mimetypes.guess_type(str(path))[0] or ""
        return kind.startswith(("video/", "audio/"))

    def _edit_media(self):
        """My post's own attachments, when this edits it ([] otherwise)."""
        if self.edit is None:
            return []
        from ...model import real
        return list(real(self.edit).media or ())

    def _covered(self, path, got):
        from pathlib import Path
        if not got:
            return
        p = Path(got.strip().strip("'\"")).expanduser()
        if not p.is_file():
            self.app.show_error(_("save_failed", err=str(p)))
            return
        self.covers[path] = str(p)
        self.show_extras()

    def _redescribed(self, media_id, alt):
        if alt is None:
            return
        self.edit_alts[media_id] = alt.strip()
        self.show_extras()

    def _media_out(self):
        """The pictures to send: (path, description[, None, cover])."""
        return [(path, alt, None, self.covers[path]) if path in self.covers else (path, alt)
                for path, alt in self.media]

    def _media_changes(self):
        """{id: (description, focus)} of my post's pictures whose words changed."""
        return {m.ref.id: (self.edit_alts[m.ref.id], m.focus) for m in self._edit_media()
                if m.ref.id in self.edit_alts and self.edit_alts[m.ref.id] != m.alt}

    def _polled(self, text):
        from ..common import compose as cc
        if not text:
            return
        options = [o.strip() for o in text.replace(";", "|").split("|") if o.strip()]
        poll = cc.poll_data(True, options[:getattr(self.app.core.caps, "max_poll_options", 4)],
                            86400, False)
        if poll is None:
            self.app.show_error(_("tui_poll_options"))
            return
        self.poll = poll
        self.show_extras()

    # ---- spell checking (core/spell.py): a list of what looks wrong, F7 ------------------
    def _speller(self):
        """The checker for this post's language (or the interface's), or None."""
        from ...core import spell
        from ...i18n import current_language
        lang = self.query_one("#c-lang", Input).value.strip()
        core = self.app.core
        return spell.for_post(core.cfg, core.paths.config_file.parent, lang,
                              current_language())

    def action_spell(self):
        """F7: the words that look wrong, each to put right — a suggestion in its
        place, or into my own dictionary."""
        if not self.app.core.cfg["post"].get("spellcheck", True):
            return
        checker = self._speller()
        if checker is None:
            self.app.notify(_("spell_unavailable"), timeout=10)
            return
        text = self.query_one("#c-text", TextArea).text
        wrong = checker.wrong(text)
        if not wrong:
            self.app.notify(_("spell_all_ok"))
            return
        items = [(f"{w}  ({text[max(0, s - 12):s].split(chr(10))[-1]}…)", (s, e, w))
                 for s, e, w in wrong]

        def chosen(v):
            if v is not None:
                self._spell_word(checker, *v)
        self.app.push_screen(MenuScreen("abc " + _("spell_wrong_n", n=len(wrong)), items),
                             chosen)

    def _spell_word(self, checker, start, end, word):
        options = [(s, ("put", s)) for s in checker.suggest(word)] or \
            [("(" + _("spell_none") + ")", None)]
        options += ["-", ("＋ " + _("spell_add"), ("add", word))]

        def chosen(v):
            if not v:
                return
            if v[0] == "add":
                checker.add(v[1])
            else:
                self._spell_put(start, end, word, v[1])
            self.action_spell()  # on to the next one
        self.app.push_screen(MenuScreen(word, options), chosen)

    def _spell_put(self, start, end, word, instead):
        """The word at start…end (still there, still that word) becomes instead."""
        ta = self.query_one("#c-text", TextArea)
        text = ta.text
        if text[start:end] != word:  # the text changed meanwhile: its first such word
            start = text.find(word)
            if start < 0:
                return
            end = start + len(word)
        ta.load_text(text[:start] + instead + text[end:])

    def _language(self, code):
        """Another language: an ISO 639 code typed (eo, tok…) — into the field."""
        code = (code or "").strip().lower()
        if code and code.replace("-", "").isalpha() and len(code) <= 8:
            self.query_one("#c-lang", Input).value = code

    def _discard(self, yes):
        """Discard (asked first): the text and its draft gone, the editor closed."""
        if yes:
            self.app.core.delete_draft(self.key)
            self.dismiss(False)

    def _scheduled(self, text):
        from ..common import compose as cc
        if not text:
            return
        try:
            cc.when_utc(text)
        except ValueError:
            self.app.show_error(_("tui_when"))
            return
        self.when = text.strip()
        self.show_extras()

    def _fields(self):
        return (self.query_one("#c-text", TextArea).text,
                self.query_one("#c-cw", Input).value.strip(),
                self.query_one("#c-vis", Select).value,
                self.query_one("#c-lang", Input).value.strip())

    def action_send(self):
        if self.sending or self.gone:
            return
        text, cw, vis, lang = self._fields()
        text = text.strip()
        if not text:
            return
        core = self.app.core
        bare = [i for i, (_p, alt) in enumerate(self.media) if not alt]
        if bare and not self.alt_ok and self.edit is None and \
                core.cfg["post"].get("alt_reminder", True):
            self._ask_alt(bare)
            return
        from ..common import compose as cc
        said = None if getattr(self, "lang_ok", False) or self.edit is not None else \
            cc.lang_mismatch(core.cfg, text, lang)
        if said:  # post.lang_check: the text reads as another language
            self._ask_lang(said, lang or core.cfg["post"].get("language"))
            return
        self.sending = True
        # before it goes, whatever the autosave did: the core takes the draft along
        core.save_draft(self.key, self._snapshot(), keep=True)
        self.query_one("#c-text", TextArea).read_only = True
        try:
            fut = self._send_future(core, cc, text, cw, vis, lang)
        except Exception as e:  # noqa: BLE001 — a file gone since it was attached, a picture
            # that can't be read: said, and Send works again (it stayed dead, the draft
            # no longer kept, 24.11)
            self.sending = False
            self.query_one("#c-text", TextArea).read_only = False
            self.app.show_error(_("send_failed_text", err=f"{type(e).__name__}: {e}"))
            return
        self._sent_soon(core, fut)

    def _send_future(self, core, cc, text, cw, vis, lang):
        if self.edit is not None:
            changed = self._media_changes()
            fut = core.edit(self.edit, text, cw, media=changed) if changed else \
                core.edit(self.edit, text, cw)
        else:
            vis, extra = cc.visibility_args(vis)  # a circle: private, to that circle
            title = self.query_one("#c-post-title", Input).value.strip() \
                if self.query("#c-post-title") else ""
            if title:
                extra["title"] = title
            fut = core.post(text, vis, self.reply_to, cw, language=lang or None,
                            quote=self.quote, draft_key=self.key, **extra,
                            # a picture bigger than the server takes made to fit
                            # (post.resize_images, Pillow), as the windows send it
                            media=cc.fit_media(self._media_out(), core.cfg, core.caps,
                                               core.paths.cache_dir,
                                               pictures=self.pictures),
                            sensitive=self.sensitive and bool(self.media),
                            poll=None if self.media else self.poll,
                            scheduled_at=cc.when_utc(self.when),
                            **({"account": self.query_one("#c-from", Select).value}
                               if self.accounts else {}))
        return fut

    def _away(self, core):
        """post.send_in_background: the editor goes at once, nobody waits in it."""
        return self.edit is None and bool(core.cfg["post"].get("send_in_background"))

    def _leave(self):
        """The editor closed — now, or once what stands over it goes (a question not off
        the screen yet, the help): Textual closes only the top screen, and says nothing."""
        self.gone = True
        if self.is_active:
            self.dismiss(True)

    def on_screen_resume(self):
        if self.gone:
            self.call_later(self._leave)  # (returns nothing: a dismiss isn't awaited here)

    def _sent_soon(self, core, fut):
        from ..common import compose as cc
        away = self._away(core)
        app = self.app

        def ok(_p):
            self.sending = False
            if self.edit is not None:  # (a post's draft is the core's to drop)
                core.delete_draft(self.key)
            app.notify(_("edited_msg") if self.edit is not None else _("sent"))
            if not away and self.is_attached:  # (left with Esc meanwhile: gone already)
                self._leave()
            app.refresh_lane()

        def fail(err):
            self.sending = False
            if away:  # the editor is gone: what was typed waits as a draft
                app.show_error(_("sent_background_failed", err=err))
                return
            if self.is_attached:
                self.key = cc.failed_key(core, self.key, err, False)
                self.query_one("#c-text", TextArea).read_only = False
            app.show_error(_("send_failed_text", err=err))
        if away:  # post.send_in_background: out of the way at once, the draft kept
            app.notify(_("sent_background"))
            self._leave()
        app.later(fut, ok=ok, fail=fail)

    def _ask_lang(self, said, chosen):
        """post.lang_check: the text reads as `said` — mark it so, or send as is."""
        from ..common import compose as cc
        title, text, switch_w, anyway_w = cc.lang_question(said, chosen)

        def chosen_(v):
            if v == "switch":
                self.query_one("#c-lang", Input).value = said
            if v in ("switch", "send"):
                self.lang_ok = True
                self.action_send()
                self.lang_ok = False
        self.app.push_screen(MenuScreen(title + ": " + text, [(switch_w, "switch"),
                                                              (anyway_w, "send")]), chosen_)

    def _ask_alt(self, bare):
        """post.alt_reminder: pictures without a description — describe them, or send
        as they are (as the windows ask)."""
        title = _("alt_missing_title") + ": " + _("alt_missing", n=len(bare))

        def chosen(v):
            if v == "send":
                self.alt_ok = True
                self.action_send()
            elif v == "describe":
                i = bare[0]

                def described(alt):
                    if alt and alt.strip():
                        self.media[i] = (self.media[i][0], alt.strip())
                        self.show_extras()
                self.app.push_screen(AskScreen(_("alt_title"), _("alt_prompt")), described)
        self.app.push_screen(MenuScreen(title, [(_("alt_describe"), "describe"),
                                                (_("alt_send_anyway"), "send")]), chosen)

    def action_leave(self):
        from ..common import compose as cc
        if self.sending:  # the core has it: nothing to keep, nothing to drop
            self.dismiss(False)
            return
        snap = self._snapshot()
        core = self.app.core
        what = cc.keep(snap, self.initial, bool(core.get_draft(self.key)))
        if snap == self.initial:  # (a draft opened and not touched stays as it is)
            self.dismiss(False)
            return
        if what == "save" and not core.cfg["post"]["drafts_autosave"]:
            # nothing is kept: asked first, as the windows do
            self.app.push_screen(ConfirmScreen(_("discard_q_title"), _("discard_q")),
                                 self._discard)
            return
        if what == "save":
            core.save_draft(self.key, snap)
            self.app.notify(_("draft_saved"))
        elif what == "delete":
            core.delete_draft(self.key)
        self.dismiss(False)


# ---- a profile's buttons -----------------------------------------------------------------

def profile_line(acts):
    """The profile's buttons (common/profile.py) as a line: 1 Follow  2 Mention … —
    nine by their digits, and "0 ⋯ +N" when there are more: 0 lists all of them (a
    followed person has some twenty; the ones past the ninth could not be reached at
    all, 23.11)."""
    t = Text()
    for i, a in enumerate(acts[:9], 1):
        if i > 1:
            t.append("  ")
        t.append(str(i), style="bold cyan")
        t.append(" " + a.label, style="bold" if a.primary else "")
    if len(acts) > 9:
        t.append("  ")
        t.append("0", style="bold cyan")
        t.append(f" ⋯ +{len(acts) - 9}")
    return t
