"""The Textual application: lanes on the left, posts on the right, the command
line at the bottom. Keys as in the window: j / k, Enter — the thread, r — reply,
f — like, b — boost, m — bookmark, . — the post's ⋯ menu, n — a line to post, w — the
editor, x — the lane read, g — the ≡ menu (every place: search, lists, silence, help…),
/ — search, Ctrl+F — find in the lane, Esc — back; [ / ] or 1…9 — another lane,
h / l — to the lanes / the posts, Tab — between them; v — the post's pictures full
screen (sixel or kitty graphics where the terminal can, half blocks elsewhere — see
pictures.py; with chafa, timg or kitty's icat the picture is shown by them, the app
suspended) and its video in mpv (termcaps.py). What a menu item, a profile's button
or a link does is the windows' (common/links.py, common/profile.py) through TuiHost
(host.py); the places are common/places.py's (screens.py)."""

import asyncio
import contextlib
import functools
import inspect
import logging
import os
import subprocess
import tempfile
import threading
import time
import webbrowser

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.screen import Screen
from textual.widgets import Input, Label, ListItem, ListView, Static

from ... import sysenv
from ...core.view import View
from ...i18n import _
from ...model import Share, loose_media, only_private, real
from ...model.text import html_to_text, snippet
from ...version import NAME
from ..common import backup, lanetools, sidebar, timed
from ..common.cardtext import direct_mark, indent_of
from ..common.commands import History, line_always
from ..common.lane import redraw_wait
from ..common.strip import nearest_staying
from ..richtext import openable
from . import keymap, no_commands, pictures, termcaps, themes
from .footer import footer
from .keymap import named
from .model import (
    Commands,
    DeleteGuard,
    event_lines,
    inline_pictures,
    show_post,
)

log = logging.getLogger(__name__)
no_commands()  # whatever a post holds, the terminal takes none of it for a command


def one_fill_at_a_time(fill):
    """A screen's async fill that clears its list and adds the rows anew, one at a time:
    a second call while one is drawing waits, and the newest call's rows are drawn once
    the drawing ends (the ones between are dropped). Two at once went in turns over
    their awaits — both cleared, both added: every post twice in a thread (CI, 25.11),
    as the lanes' list was (28.10, refresh_lanes)."""
    @functools.wraps(fill)
    async def one(self, *args, **kw):
        self._fill_next = (args, kw)
        if getattr(self, "_filling", False):
            return
        self._filling = True
        try:
            while self._fill_next is not None:
                (a, k), self._fill_next = self._fill_next, None
                await fill(self, *a, **k)
        finally:
            self._filling = False
    return one

STYLE = {"num": "bold magenta", "reply": "dim", "alias": "cyan", "who": "bold", "name": "dim",
         "time": "dim", "boost": "green", "direct": "yellow", "muted": "dim",
         "dm_badge": "bold white on red",
         "unread": "bold green", "quote": "italic", "myreply": "dim cyan",
         "conv": "cyan", "divider": "bold green", "newcomer": "bold red", "link": "blue",
         # an event's row (event_lines): its links stand out as the windows' do
         "notice": "bold yellow", "hide": "dim", "yes": "bold green", "no": "red",
         "event_post": "italic dim"}


class CmdInput(Input):
    """The command line's field: ↑ and ↓ walk the lines run before (the windows' own
    common/commands.History, kept by the app — one for the lanes, a thread, a profile)."""

    def on_key(self, event):
        if event.key not in ("up", "down"):
            return
        history = getattr(self.app, "cmd_history", None)
        if history is None:
            return
        line = history.up() if event.key == "up" else history.down()
        if line is None:
            return
        event.stop()
        event.prevent_default()
        self.value = line
        self.cursor_position = len(line)


def _cmd_line(shown=True):
    """The command line. Focusing it must not select what "r" put there (Textual
    selects on focus by default): what's typed goes after "#a3f ", not over it.
    shown False (ui.command_line off): it is there but hidden until asked for."""
    try:
        line = CmdInput(placeholder=_("tui_cmd_hint"), id="cmd", select_on_focus=False)
    except TypeError:  # an older Textual, which doesn't select anyway
        line = CmdInput(placeholder=_("tui_cmd_hint"), id="cmd")
    line.display = shown
    return line


def _cmd_show(where):
    """The line of this app or screen, shown and focused (":" / reply / new)."""
    cmd = where.query_one("#cmd", Input)
    cmd.display = True
    cmd.focus()
    return cmd


def _cmd_hide(where, cmd):
    """Done with the line (Enter, Esc): off the screen again unless ui.command_line."""
    if not line_always(where.app.core.cfg):
        cmd.display = False


def render(shown):
    """Shown → one rich Text block."""
    t = Text()
    for kind, line in getattr(shown, "above", ()):
        t.append(line + "\n", style=STYLE.get(kind, ""))
    colors = getattr(shown, "colors", None) or {}
    for i, (kind, part) in enumerate(shown.head):
        if i:
            t.append(" ")
        style = STYLE.get(kind, "")
        if kind in colors:  # people.nick_colors
            style = ("bold " if kind == "who" else "") + colors[kind]
        t.append(part, style=style)
    if shown.context:
        t.append("\n" + shown.context, style="italic dim")
    if shown.cw:
        t.append("\n" + shown.cw, style="yellow")
    if getattr(shown, "title", ""):
        t.append("\n" + shown.title, style="bold")
    for line in shown.body:
        t.append("\n" + line)
    if shown.foot:
        t.append("\n" + shown.foot, style="dim")
    for kind, line in getattr(shown, "below", ()):
        t.append("\n" + line, style=STYLE.get(kind, ""))
    return t


def render_event(lines):
    """event_lines → one rich Text: each part with a link is clickable (the app's
    `link` action: the windows' common/links.py handles it)."""
    from rich.style import Style
    t = Text()
    for i, line in enumerate(lines):
        if i:
            t.append("\n")
        for kind, part, link in line:
            style = Style.parse(STYLE.get(kind, "") or "none")
            if link:
                style += Style.from_meta({"@click": f"app.link({link!r})"})
            t.append(part, style=style)
    return t


CURTAIN = "__curtain__"  # the key of the curtain's one row (every lane closed)


class PostList(ListView):
    """A list of posts whose Home, End, PgUp and PgDn move the cursor, not only the view.
    A ListView is a scrolling container: those keys scrolled it and left the highlighted
    post where it was — End showed the last post, and the next j went on from the old one
    (a tester's report, 01.12).

    The post under the cursor (``tui.cursor``): "bar" — a bar down its left side and a
    faint tint, its words in their own colours; "fill" — Textual's own block of the
    theme's cursor colour over the whole post, its words bold in one colour (too bright
    in monokai and most themes, and a "you replied" line in its link colour on it could
    not be read: a tester, 01.12)."""

    DEFAULT_CSS = """
    PostList.cursor-bar > ListItem { border-left: tall transparent; }
    PostList.cursor-bar > ListItem.-highlight {
        color: $foreground; text-style: none; background: $foreground 6%;
        border-left: tall $foreground 30%;
    }
    PostList.cursor-bar:focus > ListItem.-highlight {
        color: $foreground; text-style: none; background: $accent 14%;
        border-left: tall $accent;
    }
    """

    BINDINGS = named([Binding("home", "first", show=False),
                      Binding("end", "last", show=False),
                      Binding("pageup", "page(-1)", show=False),
                      Binding("pagedown", "page(1)", show=False)])

    def on_mount(self):
        core = getattr(self.app, "core", None)
        cfg = getattr(core, "cfg", None) or {}
        if (cfg.get("tui") or {}).get("cursor", "bar") == "bar":
            self.add_class("cursor-bar")

    def _enabled(self, order):
        return next((i for i in order if not self._nodes[i].disabled), None)

    def action_first(self):
        i = self._enabled(range(len(self._nodes)))
        if i is not None:
            self.index = i
            self.scroll_home(animate=False)

    def action_last(self):
        i = self._enabled(range(len(self._nodes) - 1, -1, -1))
        if i is not None:
            self.index = i
            self.scroll_end(animate=False)

    def action_page(self, step):
        """A page down (up): the post a screenful below (above) the highlighted one."""
        if not self._nodes:
            return
        if self.index is None:
            self.action_first()
            return
        here = self._nodes[self.index].virtual_region.y
        target = here + step * max(1, self.scrollable_content_region.height)
        if step > 0:
            ahead = range(self.index + 1, len(self._nodes))
            near = [i for i in ahead if self._nodes[i].virtual_region.y <= target]
            order = near[::-1] or list(ahead)
        else:
            ahead = range(self.index - 1, -1, -1)
            near = [i for i in ahead if self._nodes[i].virtual_region.y >= target]
            order = near[::-1] or list(ahead)
        i = self._enabled(order)
        if i is None:
            return
        self.index = i
        self.scroll_to(y=self._nodes[i].virtual_region.y, animate=False)


class PostItem(ListItem):
    def __init__(self, entry, text, key=None, open_at=None):
        self.body = Static(text, classes="post")  # kept: a picture comes in later
        super().__init__(self.body)
        self.entry = entry  # a Post or a Share
        self.key = key
        self.open_at = open_at  # where its thread opens (CardSpec.open_at; None: the
        # setting's — threads.open_at)
        self.text = text
        self.has_picture = False
        self.pic = None        # the first loose picture, in half blocks, under the text
        self.inline = {}       # a placeholder line of the text -> its picture drawn in text
        self.graphic = None
        self.unread = False  # a lane's row: its ● (read_changed takes it off in place)
        self.redraw = None   # unread → its text anew (the lane's builder sets it)

    def composed(self):
        """The text with the pictures drawn so far: each in the place of its line
        (the post's layout, feed.inline_images), the loose one under it."""
        t = self.text
        for line, drawn in self.inline.items():
            at = t.plain.find("\n" + line)
            if at < 0:
                continue
            at += 1
            head, _mid, tail = t.divide([at, at + len(line)])
            t = Text().append_text(head).append_text(drawn).append_text(tail)
        return t + Text("\n") + self.pic if self.pic is not None else t

    def refresh_body(self):
        self.body.update(self.composed())

    def set_picture(self, pic):
        """The post's first loose picture under its text, in half blocks."""
        self.pic = pic
        self.has_picture = pic is not None or bool(self.inline)
        self.refresh_body()

    def set_inline(self, line, drawn):
        """A picture of the post's layout, in half blocks in the place of its line."""
        self.inline[line] = drawn
        self.has_picture = True
        self.refresh_body()

    def set_graphic(self, widget):
        """The post's first picture under its text for real (sixel, kitty): a widget of
        its own under the text, the one before it gone."""
        if self.graphic is not None:
            self.graphic.remove()
        self.graphic = widget
        self.has_picture = widget is not None
        if widget is not None:
            self.mount(widget)


class EventItem(ListItem):
    """An event's row in any lane that takes events — Activity, Requests, a lane of
    one's own (common/activity.EventParts, as the windows' EventRow): who — what · when,
    the post it is about, × and a request's yes / no, each a fedtail: link (a click, or
    Enter / p / a / d / Delete on the row). Unread until it is on the cursor, as a post
    is; its key ("event:<id>") goes to LaneModel.read."""

    def __init__(self, spec, parts):
        self.body = Static(render_event(event_lines(parts)), classes="post")
        super().__init__(self.body)
        self.spec, self.parts = spec, parts
        self.key = spec.key
        self.unread = parts.unread
        self.tooltip = "\n".join(x for x in (parts.tip, "Delete — " + parts.hide_tip) if x)

    @property
    def post(self):
        """The Post it is about (r, f, b, ⋯ act on it), or None."""
        return self.spec.extra["row"].post

    def first_link(self):
        """Where Enter goes: the post's thread, else the first person."""
        return self.parts.post_link or (self.parts.people[0][1] if self.parts.people else "")

    def set_unread(self, unread):
        if unread != self.unread:
            from dataclasses import replace
            self.unread = unread
            self.parts = replace(self.parts, unread=unread)
            self.body.update(render_event(event_lines(self.parts)))


PLAYABLE = ("video", "gifv")
INLINE_MAX = 6  # the pictures of one post's layout drawn in a lane (the rest: their lines)


def first_picture(entry):
    """The first picture of a post (Post or Share) worth drawing under its text, or None:
    one the post's layout puts in its text is drawn there (PostItem.inline)."""
    for m in loose_media(real(entry)):
        if m.kind in ("image", "gifv", "video") and (m.preview or m.url):
            return m
    return None


class PictureScreen(Screen):
    """A post's pictures over everything: ← / → through them, Enter — play a video,
    o — the original in the browser, Esc — back. As big as the terminal allows: sixel
    or kitty graphics where it can, half blocks elsewhere."""

    BINDINGS = named([Binding("escape,q,v", "app.pop_screen", _("tui_back")),
                Binding("left,h,k", "step(-1)", "←"), Binding("right,l,j", "step(1)", "→"),
                Binding("enter,p,space", "play", _("tui_play")),
                Binding("s", "save", _("viewer_save")),
                Binding("r", "again", show=False),
                Binding("d", "description", _("alt_title")),
                Binding("o", "original", _("open_browser")),
                Binding("f", "search", _("tui_image_search"))])
    CSS = """
    PictureScreen { align: center middle; }
    PictureScreen #pic { width: auto; height: auto; }
    PictureScreen #pic-title { dock: top; height: 1; padding: 0 1;
                               background: $primary-background; }
    PictureScreen #pic-alt { dock: bottom; height: auto; max-height: 4; padding: 0 1; }
    """

    def __init__(self, media):
        super().__init__()
        self.media = list(media)
        self.at = 0

    def compose(self) -> ComposeResult:
        yield Static("", id="pic-title")
        yield Static("…", id="pic")
        yield Static("", id="pic-alt")
        yield from footer(self.app.core.cfg)

    def on_mount(self):
        self.show()

    def action_description(self):
        """d: a long description whole (most of the screen), and back to four lines."""
        alt = self.query_one("#pic-alt", Static)
        alt.styles.max_height = 4 if alt.styles.max_height and \
            alt.styles.max_height.value != 4 else "70%"

    def on_resize(self, _event):
        self.show()

    def show(self):
        m = self.media[self.at]
        n = len(self.media)
        title = _("tui_picture_of", i=self.at + 1, n=n) if n > 1 else _("tui_picture")
        if m.kind in PLAYABLE:  # its still frame below: Enter plays it
            title += " · ▶ " + _("tui_play_hint")
        title += " · s — " + (_("save_media") if m.kind in PLAYABLE else _("save_image"))
        head = self.query_one("#pic-title", Static)
        head.update(title)
        head.tooltip = _("viewer_save_tip")
        from ..common.cardparts import far_note
        far = far_note(self.app.core.cfg, m)  # not on my server: plays from the author's
        self.query_one("#pic-alt", Static).update(
            Text("\n".join(x for x in (m.alt or "", "↗ " + far if far else "") if x),
                 style="dim"))
        pic = self.query_one("#pic", Static)
        self._drop_graphic()
        pic.display = True
        if not pictures.available():
            pic.update(_("tui_no_pil"))
            return
        pic.update("▶ " + _("tui_play_hint") if m.kind in PLAYABLE else _("image_loading"))
        cols = max(10, self.size.width - 2)
        rows = max(4, self.size.height - 4 - (2 if m.alt else 0))
        # a picture whole; a video's still frame (never the video fetched as a picture)
        url = (m.url or m.preview) if m.kind == "image" else m.preview
        if not url:
            from ..common.cardparts import size_words
            size = size_words(m.bytes)
            pic.update("▶ " + _("media_" + m.kind) + (" · " + size if size else "")
                       + " — " + _("tui_play_hint"))
            return
        at = self.at
        real_ones = pictures.graphics() is not None
        app = self.app  # kept now: the answer may come after the app has ended

        def done(f):
            try:
                data = f.result()
            except Exception as e:  # noqa: BLE001 — said on the screen: r again, o browser
                app.in_ui(self._put, at, _("viewer_unreachable", err=e))
                return
            if real_ones:
                app.in_ui(self._put_graphic, at, data, cols, rows)
                return
            drawn = pictures.text(data, cols, rows)
            app.in_ui(self._put, at, drawn if drawn is not None else
                      _("tui_picture_failed", err="?"))
        app.core.media_bytes(url, elsewhere=m.remote_url).add_done_callback(done)

    def _put(self, at, what):
        if at == self.at and self.is_attached:
            self.query_one("#pic", Static).update(what)

    def _put_graphic(self, at, data, cols, rows):
        if at != self.at or not self.is_attached:
            return
        w = pictures.graphic(data, rows, classes="pic-img")
        if w is None:
            self._put(at, _("tui_picture_failed", err="?"))
            return
        w.styles.max_width = cols
        self._drop_graphic()
        self.query_one("#pic", Static).display = False
        self.mount(w, before=self.query_one("#pic-alt"))

    def _drop_graphic(self):
        for old in self.query(".pic-img"):
            old.remove()

    def action_play(self):
        m = self.media[self.at]
        if m.kind in PLAYABLE:
            self.app.play(m)

    def action_step(self, d):
        if len(self.media) > 1:
            self.at = (self.at + d) % len(self.media)
            self.show()

    def action_again(self):
        """r: once more, after the original didn't load (viewer_unreachable)."""
        self.show()

    def action_original(self):
        m = self.media[self.at]
        url = m.remote_url or m.url
        if url and openable(url):
            webbrowser.open(url)

    def action_search(self):
        """f: the picture in the image searches (media.image_search), as the windows'
        right click on it — a menu of them, the one chosen in the browser."""
        from ...core.lookup import image_search
        from .screens import MenuScreen
        found = image_search(self.app.core.cfg, self.media[self.at])
        if not found:
            self.app.notify(_("tui_image_search") + ": —")
            return
        items = [(_("image_search_in", name=name), url) for name, url in found]
        self.app.push_screen(MenuScreen("🔍 " + _("tui_image_search"), items),
                             lambda url: url and self.app.host.open_url(url))

    def action_save(self):
        """s: the original into ui.save_dir, as the windows' "Save picture"."""
        self.app.save_media(self.media[self.at])


class GroupItem(ListItem):
    """A section's heading in the lanes (ui.sidebar_groups): Enter folds it away and
    back (kept in the profile's state, the windows fold the same)."""

    def __init__(self, key, title, folded, n=0):
        self.label = Label(self._text(title, folded, n))
        super().__init__(self.label)
        self.group, self.title, self.folded = key, title, folded
        self.tooltip = _("group_fold_tip")

    @staticmethod
    def _text(title, folded, n):
        t = Text(("▸ " if folded else "▾ ") + title.upper(), style="bold dim")
        if folded and n:
            t.append(f" {n}", style="bold green")
        return t


class LaneItem(ListItem):
    def __init__(self, name, title, n, fresh=0, counts=True):
        # kept by reference: a count can come before the item is mounted, when a query
        # for its Label finds nothing yet (and that error took the whole app down)
        self.counts = counts  # ui.sidebar_parts lists "counts": the numbers by the lanes
        self.label = Label(self._text(title, n, fresh, counts))
        super().__init__(self.label)
        self.lane = name

    @staticmethod
    def _text(title, n, fresh=0, counts=True):
        t = Text(title, style="bold" if n else "")
        if n and counts:
            t.append(f" {n}", style="bold green")
            if fresh:  # of them, what the last update brought
                t.append(f" +{fresh}", style="dim green")
        return t

    def update(self, title, n, fresh=0):
        self.label.update(self._text(title, n, fresh, self.counts))


class Ui:
    """What both screens need: run a core future, hear back in the UI thread."""

    def later(self, fut, ok=None, fail=None):
        """fut's answer to ok (or its error to fail) in the interface's thread — unless
        this screen was closed meanwhile: a thread that loaded after Esc took it away
        found no "#posts" and brought the whole terminal down (the night of 23.10)."""
        app = self.app
        me = self

        async def guarded(fn, arg):
            if me is not app and not getattr(me, "is_attached", True):
                if getattr(app, "is_running", False):  # closed by the reader: said, rarely
                    log.info("answer for %s dropped: the screen is gone", fn)
                return
            if me is app and (not getattr(app, "is_running", True) or not app.screen_stack):
                return  # the app is closing (Esc while it connected): nothing to draw on
            got = fn(arg)
            if inspect.isawaitable(got):
                await got

        def done(f):
            if f.cancelled():
                log.info("answer for %s dropped: its job was cancelled", ok)
                return
            exc = f.exception()
            if exc is not None:
                if fail is None:
                    app.in_ui(app.show_error, str(exc))
                else:
                    from ..common.results import Said
                    app.in_ui(guarded, fail, Said.of(exc))
            elif ok:
                app.in_ui(guarded, ok, f.result())
        fut.add_done_callback(done)
        return fut


class PostsMixin(Ui):
    def current(self):
        lv = self.query_one("#posts", ListView)
        item = lv.highlighted_child
        if isinstance(item, EventItem):  # a like, a mention…: the post it is about
            return item.post
        return item.entry if isinstance(item, PostItem) else None

    def current_item(self):
        return self.query_one("#posts", ListView).highlighted_child

    def action_pictures(self):
        """v: the post's pictures — shown by chafa/timg/icat with the app suspended
        when one is there (tui.viewer = "auto"), else in the app; a post of videos
        only — the first one plays (tui.video)."""
        st = self.current()
        media = [m for m in real(st).media if m.kind in ("image", "gifv", "video")
                 and (m.preview or m.url)] if st else []
        if not media:
            files = [m for m in real(st).media if m.kind == "unknown"] if st else []
            if files:  # a file attached: a text one read here, any other in the browser
                from ..common.links import file_link
                self.app.links.open(file_link(files[0])[1])
                return
            if st:
                self.app.notify(_("tui_no_pictures"))
            return
        if all(m.kind in PLAYABLE for m in media):
            self.app.play(media[0])
            return
        images = [m for m in media if m.kind == "image"]
        if images and self.app.show_outside(images):
            return
        self.app.push_screen(PictureScreen(media))

    def action_cursor_down(self):
        self.query_one("#posts", ListView).action_cursor_down()

    def action_cursor_up(self):
        self.query_one("#posts", ListView).action_cursor_up()

    def action_fav(self):
        st = self.current()
        if st:
            self.later(self.app.core.like(st), ok=self.status_changed)

    def action_dislike(self):
        st = self.current()
        if st:
            self.app.post_dislike(st, self)

    def action_boost(self):
        st = self.current()
        if st and real(st).visibility in ("public", "unlisted"):
            self.later(self.app.core.share(st), ok=self.status_changed)

    def action_bookmark(self):
        st = self.current()
        if st:
            self.later(self.app.core.bookmark(st), ok=self.status_changed)

    def action_reply(self):
        st = self.current()
        if not st:
            return
        alias = self.app.core.short_ids([st]).get(real(st).id)
        cmd = _cmd_show(self)
        cmd.value = f"#{alias} " if alias else ""
        cmd.cursor_position = len(cmd.value)

    def action_open(self):
        st = self.current()
        if st:
            item = self.current_item()
            at = getattr(item, "open_at", None) or self.app.core.open_at()
            self.app.push_screen(ThreadScreen(real(st).id, at))

    def action_profile(self):
        item = self.current_item()
        if isinstance(item, EventItem) and item.parts.people:  # who did it
            self.app.links.open(item.parts.people[0][1])
            return
        st = self.current()
        if st:
            self.app.push_screen(ProfileScreen(real(st).author.id))

    def action_browser(self):
        st = self.current()
        url = real(st).url if st else None
        if url and openable(url):  # the web only: never a file or a share from a post
            webbrowser.open(url)
        elif url:
            self.app.notify(_("link_refused"))

    def status_changed(self, st):
        self.app.refresh_lane()

    def action_post_menu(self):
        st = self.current()
        if st is not None:
            self.app.post_menu(st, self)

    def action_editor(self):
        st = self.current()
        self.app.host.compose(reply_to=st)

    def action_poll(self):
        """u: the post's poll — vote, the results, fresh counts (more.py)."""
        st = self.current()
        if st is not None and real(st).poll is not None:
            from .more import PollScreen
            self.app.push_screen(PollScreen(st, self))


class ThreadScreen(Screen, PostsMixin):
    BINDINGS = named([Binding("escape,q", "app.pop_screen", _("tui_back")),
                Binding("j", "cursor_down", show=False), Binding("k", "cursor_up", show=False),
                Binding("r", "reply", _("reply")), Binding("f", "fav", _("fav")),
                Binding("z", "dislike", _("dislike"), show=False),
                Binding("b", "boost", _("boost")), Binding("m", "bookmark", _("bookmark")),
                Binding("right_square_bracket", "top_comment(1)", show=False),
                Binding("left_square_bracket", "top_comment(-1)", show=False),
                Binding("minus", "fold_branch", show=False),
                Binding("o", "browser", _("open_browser"), show=False),
                Binding("p", "profile", _("tui_profile")),
                Binding("v", "pictures", _("tui_picture"), show=False),
                Binding("full_stop", "post_menu", "⋯"),
                Binding("w", "editor", _("tui_editor"), show=False),
                Binding("u", "poll", "📊 " + _("poll_vote"), show=False),
                Binding("c", "all_cw", _("cw_all_show"), show=False),
                Binding("s", "follow_thread", _("sub_tip"), show=False),
                # "to the next new one" (NOTES/15); n is "write" everywhere
                Binding("N", "next_new", "↓ " + _("thread_next_new", n="N")),
                # "in reply to /12": to that comment (threads.reply_to_number)
                Binding("circumflex_accent", "to_answered", _("reply_to_num_tip"),
                        show=False),
                Binding("colon", "command", ":", show=False)])
    # the screen doesn't scroll as a whole, the list does (see ProfileScreen)
    CSS = """
    ThreadScreen { overflow: hidden hidden; layout: vertical; }
    ThreadScreen #posts { height: 1fr; }
    """

    def __init__(self, status_id, at="post"):
        super().__init__()
        self.status_id = status_id
        self.at = at  # where it stands once loaded (common/links.py THREAD_AT)
        self.stand = None
        self.cw_open = False
        self.root = None
        self.nodes = []
        self.new = set()  # new as it opened: the thread is read on screen at once
        self.fresh = set()  # lit till it closes (threads.highlight_new: View.thread_lit)

    def compose(self) -> ComposeResult:
        yield Static(_("thread_loading"), id="title")
        yield PostList(id="posts")
        yield _cmd_line(line_always(self.app.core.cfg))
        yield from footer(self.app.core.cfg)

    def on_mount(self):
        self.query_one("#posts", ListView).focus()
        self.load()

    def load(self):
        self.later(self.app.core.thread(self.status_id), ok=self.fill)

    def action_top_comment(self, step):
        """] / [: the next / previous comment at the top of the tree (common/postkeys,
        as the windows' and the page's; folded ones stepped over)."""
        from ..common import postkeys
        lv = self.query_one("#posts", ListView)
        items = list(lv.children)
        shown = [i for i, it in enumerate(items) if not it.disabled]
        nxt = postkeys.top_comment(shown, lv.index, step,
                                   lambda i: getattr(items[i], "depth", 0))
        if nxt is not None:
            lv.index = nxt

    def action_fold_branch(self):
        """-: the branch under the comment at the cursor folded away, or shown again — its
        top comment's, from however deep (common/postkeys, as the windows')."""
        from ..common import postkeys
        lv = self.query_one("#posts", ListView)
        items = list(lv.children)
        if lv.index is None or not items:
            return
        keys = [getattr(it, "key", None) for it in items]
        depth = {k: getattr(it, "depth", 0) for k, it in zip(keys, items, strict=True)}
        head, below = postkeys.branch(keys, keys[lv.index], depth.get)
        hidden = {k for k, it in zip(keys, items, strict=True) if it.disabled}
        self._folded = getattr(self, "_folded", None) or set()
        if not postkeys.fold(self._folded, hidden, head, below):
            return
        self._hide(items, hidden)
        lv.index = keys.index(head)
        postkeys.remember(self.app.core, keys[0], self._folded)

    @staticmethod
    def _hide(items, hidden):
        for it in items:
            it.disabled = getattr(it, "key", None) in hidden
            it.display = not it.disabled

    def action_next_new(self):
        """N: the comment the core names after the one under the cursor (common to every
        interface: View.thread_next_unread)."""
        lv = self.query_one("#posts", ListView)
        here = getattr(lv.highlighted_child, "key", None)
        sid, _n = self.app.core.thread_next_unread(self.nodes, here, new=self.new)
        if not self.go_to(sid):  # nothing new (or no such key): say what the key does
            self.app.notify(_("thread_next_new_tip"), timeout=3)

    def action_to_answered(self):
        """^: the comment the one under the cursor answers — its "in reply to /12"."""
        lv = self.query_one("#posts", ListView)
        here = getattr(lv.highlighted_child, "key", None)
        node = next((n for n in self.nodes if n.post.id == here), None)
        if node is None or not node.answers_id or not self.go_to(node.answers_id):
            self.app.notify(_("reply_to_num_tip"), timeout=3)

    def go_to(self, sid):
        """The cursor on comment `sid` of this thread (unfolded if folded away); False —
        not here."""
        lv = self.query_one("#posts", ListView)
        items = list(lv.children)
        keys = [getattr(it, "key", None) for it in items]
        if sid in keys and getattr(self, "_folded", None):
            from ..common import postkeys
            hidden = {k for k, it in zip(keys, items, strict=True) if it.disabled}
            depth = {k: getattr(it, "depth", 0) for k, it in zip(keys, items, strict=True)}
            if postkeys.unfold_for(self._folded, hidden, keys, sid, depth.get) is not None:
                self._hide(items, hidden)  # (folded away with its branch: shown again)
                postkeys.remember(self.app.core, keys[0], self._folded)
        if sid in keys:
            lv.index = keys.index(sid)
            return True
        return False

    @one_fill_at_a_time
    async def fill(self, items_in):
        if not (self.query("#posts") and self.query("#title")):
            log.info("thread %s: drawn nowhere (no list on its screen)", self.status_id)
            return  # the screen went (or isn't drawn yet) while its thread came: no place
        core = self.app.core
        self.nodes = list(items_in)
        lv = self.query_one("#posts", ListView)
        keep = getattr(lv.highlighted_child, "key", None)
        width = max(30, self.size.width - 6)
        posts = [n.post for n in items_in]
        short = core.short_ids(posts)
        unread = core.unread(posts)
        self.new |= set(unread)
        self.fresh |= core.thread_lit(posts)  # threads.highlight_new
        from ..common import postkeys
        lit = postkeys.lights_new(core.cfg)  # turned off while open: dark at once
        if self.stand is None:  # the first time: where it was asked to stand
            self.stand = core.thread_focus(self.status_id, items_in, self.at)
        items, focus = [], 0
        private = only_private(items_in)  # all private: none marked out (model.only_private)
        for i, n in enumerate(items_in):
            pad = "  " * indent_of(core.cfg, n.depth)
            dm = direct_mark(core.cfg, None, n.post, private)
            wide = width - len(pad) - (4 if dm == "frame" else 0)  # the frame's own columns
            shown = show_post(core, n.post, short.get(n.post.id), n.post.id in unread,
                              n.number, wide, open_cw=self.cw_open, lane_private=private,
                              answers=n.answers)
            if n.post.id == self.status_id and i:  # where the reader came from
                shown.above.insert(0, ("conv", "↘ " + _("came_from")))
            text = render(shown)
            if pad:
                text = Text("\n").join(Text(pad) + line for line in text.split())
            item = PostItem(n.post, text, key=n.post.id)
            item.depth = n.depth
            if dm in ("frame", "fill"):
                item.add_class("dm-" + dm)
            if lit and n.post.id in self.fresh:  # new as it opened: lit till it closes
                item.add_class("fresh")
            items.append(item)
            if n.post.id == self.stand:
                focus = i
        root = posts[0] if posts else None
        self.root = root
        self.info = ""
        if root is not None:
            self.info = "@" + root.author.handle + " · " + _("thread_info", n=len(posts) - 1) \
                + (f" · #{short[root.id]}" if short.get(root.id) else "") \
                + (" · ✓ " + _("subscribed") if core.subscribed(root) else "")
            if any(p.warning for p in posts) and lanetools.thread_tool_on(core.cfg, "cw_all"):
                self.info += " · c — " + (_("cw_all_hide") if self.cw_open else
                                          _("cw_all_show"))
            n_new = core.thread_next_unread(items_in, None, new=self.new)[1]
            if n_new:
                self.info += " · N — " + _("thread_next_new", n=n_new)
        self.query_one("#title", Static).update(self.info)
        if root is not None and not core.subscribed(root):
            self.later(core.followed_among([p.author for p in posts]), ok=self.via_home,
                       fail=lambda _e: None)
        await lv.clear()
        await lv.extend(items)
        keys = [it.key for it in items]
        from ..common import postkeys
        depth = {it.key: it.depth for it in items}
        if getattr(self, "_folded", None) is None and keys:
            # the first time — threads.remember_folded: folded as it was left, but not
            # over the post it opens at
            self._folded = postkeys.remembered(core, keys[0])
            hidden = postkeys.hidden_under(self._folded, keys, depth.get)
            if postkeys.unfold_for(self._folded, hidden, keys, keys[focus], depth.get):
                postkeys.remember(core, keys[0], self._folded)
        if getattr(self, "_folded", None):  # the thread anew: its folded branches stay so
            self._hide(items, postkeys.hidden_under(self._folded, keys, depth.get))
        lv.index = keys.index(keep) if keep in keys else focus
        self.app.load_pictures(items)
        from ..common.lane import seen_read
        ids = seen_read(core.cfg, posts)  # the thread on screen whole: seen (common/lane.py)
        if ids:
            core.mark_read(ids)

    def show_progress(self, words, done=False):
        """threads.thread_progress: how fetching replies goes, after the title line;
        once done, gone again a few seconds later."""
        title = self.query_one("#title", Static)
        base = getattr(self, "info", "") or _("loading")
        title.update(base + (" · " + words if words else ""))
        if done:
            self.set_timer(8.5, lambda: title.update(getattr(self, "info", "") or ""))

    def via_home(self, followed):
        """Not followed, yet the replies come: the server puts replies between people I
        follow into Home — said in the title, as the windows' thread header."""
        if not followed or self.root is None or self.app.core.subscribed(self.root):
            return
        names = ", ".join("@" + a.handle.split("@")[0] for a in followed[:3])
        if len(followed) > 3:
            names += " " + _("and_more", n=len(followed) - 3)
        self.query_one("#title", Static).update(
            Text(self.info + " · " + _("thread_via_home", names=names)))
        self.tooltip = _("thread_via_home_tip")

    async def action_all_cw(self):
        """c: every text behind a warning in the thread, open or closed (cw_all_tip)."""
        self.cw_open = not self.cw_open
        await self.fill(self.nodes)
        self.app.notify(_("cw_all_tip"), timeout=3)

    def action_follow_thread(self):
        """s: follow the thread (its new comments to the Subscriptions lane) or stop."""
        if self.root is None:
            return
        core = self.app.core
        if core.subscribed(self.root):
            self.later(core.unsubscribe(self.root),
                       ok=lambda _r: (self.app.notify(_("unsubbed")), self.load()))
        else:
            self.later(core.subscribe(self.root),
                       ok=lambda _r: (self.app.notify(_("subscribed")), self.load()))

    def action_command(self):
        _cmd_show(self)

    def status_changed(self, st):
        self.load()

    async def on_input_submitted(self, e: Input.Submitted):
        e.stop()
        await self.app.run_line(e.input, self)


class ProfileScreen(Screen, PostsMixin):
    """Someone's profile: who, the bio, follows you or not; F — follow / unfollow;
    their posts below (Enter — a thread); s — which of them: posts, posts and replies,
    media (common/timed.py, feed.profile_show first).

    The header is a box of its own and the screen doesn't scroll as a whole: it used
    to, and highlighting the first post scrolled the header away — the profile
    flashed and what stayed looked just like a lane."""

    BINDINGS = named([Binding("escape,q", "app.pop_screen", _("tui_back")),
                Binding("j", "cursor_down", show=False), Binding("k", "cursor_up", show=False),
                Binding("F", "follow", _("follow")),
                Binding("r", "reply", _("reply")), Binding("f", "fav", _("fav")),
                Binding("z", "dislike", _("dislike"), show=False),
                Binding("b", "boost", _("boost")), Binding("m", "bookmark", _("bookmark")),
                Binding("o", "browser", _("open_browser"), show=False),
                Binding("v", "pictures", _("tui_picture"), show=False),
                Binding("full_stop", "post_menu", "⋯", show=False),
                Binding("u", "poll", "📊 " + _("poll_vote"), show=False),
                Binding("s", "show_next", _("profile_show_posts") + " / " +
                        _("profile_show_media")),
                Binding("M", "more", _("more")),
                *[Binding(str(i), f"button({i})", show=False) for i in range(1, 10)],
                Binding("0", "all_buttons", show=False),
                Binding("colon", "command", ":", show=False)])
    CSS = """
    ProfileScreen { overflow: hidden hidden; layout: vertical; }
    ProfileScreen #buttons { height: auto; padding: 0 1; }
    ProfileScreen #about { height: auto; max-height: 14; padding: 0 1 1 1;
                           border-bottom: solid $primary; overflow-y: auto; }
    ProfileScreen #posts-head { height: 1; padding: 0 1; color: $text-muted; }
    ProfileScreen #posts { height: 1fr; }
    """

    def __init__(self, acc_id):
        super().__init__()
        self.acc_id = acc_id
        self.acc, self.rel = None, None
        self.show = None  # which of their posts: common/timed.py PROFILE_SHOWS
        # what the windows and the page add to a profile (the terminal had none, 24.11)
        self.pinned, self.featured, self.familiar = [], None, []
        self._page = None
        self._older = ""  # where "more" goes on: "" my server, "origin" / a cursor — theirs
        self._more_busy = False

    def compose(self) -> ComposeResult:
        yield Static(_("tui_profile") + " …", id="title")
        yield Static("…", id="about")
        yield Static("", id="buttons")
        yield Static(_("tui_profile_posts"), id="posts-head")
        yield PostList(id="posts")
        yield _cmd_line(line_always(self.app.core.cfg))
        yield from footer(self.app.core.cfg)

    def on_mount(self):
        core = self.app.core
        self.query_one("#posts", ListView).focus()
        self.later(core.account(self.acc_id), ok=self.got_account,
                   fail=lambda e: self.query_one("#about", Static).update(
                       Text(_("tui_profile_failed", err=e), style="red")))
        me = core.me
        if not me or self.acc_id != me.id:
            self.later(core.relationship(self.acc_id), ok=self.got_relation,
                       fail=lambda _e: None)
        self.show = timed.profile_show(core.cfg)
        self.load_posts()
        feed = core.cfg["feed"]
        if feed.get("profile_pinned", True):  # their pinned posts on top
            self.later(core.pinned(self.acc_id), ok=self.got_pinned, fail=lambda _e: None)
        if feed.get("profile_featured", True):  # the tags and people they put forward
            self.later(core.featured(self.acc_id), ok=lambda got: self.got_more(featured=got),
                       fail=lambda _e: None)
        if (not me or self.acc_id != me.id) and core.supports("familiar"):
            self.later(core.familiar(self.acc_id), ok=lambda got: self.got_more(familiar=got),
                       fail=lambda _e: None)

    def posts_head(self):
        """"Posts: Posts · Posts and replies · Media (s)" — the one shown in brackets."""
        bits = [f"[{label}]" if key == self.show else label
                for key, label in timed.profile_shows()]
        return _("tui_profile_posts") + ": " + " · ".join(bits) + "  (s)"

    def load_posts(self):
        head = self.query_one("#posts-head", Static)
        head.update(Text(self.posts_head()))
        head.tooltip = _("profile_show_tip")
        # ("s" pressed again before the answer: that one's posts aren't this kind's)
        self.later(self.app.core.account_posts(self.acc_id, show=self.show),
                   ok=lambda page, show=self.show: self.fill(page) if show == self.show
                   else None)

    def action_more(self):
        """M: their older posts — my server's next page, then (feed.remote_profiles)
        their own server's, each fetched into mine: the windows' and the page's "more"
        and "further back — from their server" (the terminal showed one page, 24.11)."""
        from ..common import profile as prof
        core = self.app.core
        if self._more_busy or not self.acc or self._page is None:
            return
        host = prof.origin_host(self.acc, core.cfg)
        if self._older == "" and not self._page:
            self._older = "origin"
        if self._older == "end" or (self._older and not host):
            self.app.notify(_("no_older"))
            return
        self._more_busy = True
        fail = lambda e: (setattr(self, "_more_busy", False),  # noqa: E731
                          self.app.notify(str(e), severity="error"))
        if self._older == "":
            self.later(core.account_posts(self.acc_id, core.next_page(self._page),
                                          show=self.show),
                       ok=lambda page, show=self.show: self._more_mine(page, show),
                       fail=fail)
            return
        self.app.notify(_("older_from_origin", host=host), timeout=3)
        self.later(core.older_from_origin(self.acc, None if self._older == "origin"
                                          else self._older, (), resolve=True),
                   ok=lambda got, show=self.show: self._more_theirs(got, show), fail=fail)

    async def _more_mine(self, page, show=None):
        self._more_busy = False
        if show != self.show:  # "s" pressed meanwhile: these are the other kind's
            return
        if not page:  # my server has no more: theirs next, when they live elsewhere
            self._older = "origin"
            self.action_more()
            return
        await self._append(page)

    async def _more_theirs(self, answer, show=None):
        from ..common import profile as prof
        self._more_busy = False
        if show != self.show:
            return
        got, nxt = answer
        self._older = nxt or "end"
        got = [e for e in got or () if timed.keeps(e, self.show, self.acc_id)]
        if got:
            host = prof.origin_host(self.acc, self.app.core.cfg)
            self.app.notify(_("origin_got", n=len(got), host=host))
            await self._append(got)
        else:
            self.app.notify(_("no_older"))

    async def _append(self, more):
        lv = self.query_one("#posts", ListView)
        at = lv.index
        have = {e.id for e in self._page}
        await self.fill(list(self._page) + [e for e in more if e.id not in have], at=at)

    def action_show_next(self):
        """Posts → posts and replies → media → posts, from the top each time."""
        keys = [k for k, _label in timed.PROFILE_SHOWS]
        at = keys.index(self.show) if self.show in keys else -1
        self.show = keys[(at + 1) % len(keys)]
        self._older = ""
        self.load_posts()

    def got_account(self, acc):
        self.acc = acc
        self.show_about()
        if not hasattr(self, "software"):  # what their server runs, when it is known
            from ..common import profile as prof
            self.software = ""
            host = prof.home_of(acc)
            if host:
                self.later(self.app.core.server_software(host), ok=self.got_software)

    def got_more(self, featured=None, familiar=None):
        if featured is not None:
            self.featured = featured
        if familiar is not None:
            self.familiar = familiar
        self.show_about()

    async def got_pinned(self, posts):
        self.pinned = list(posts or [])
        if self.pinned and self._page is not None:
            # (they may come late: the reader stays on the post they stood on)
            lv = self.query_one("#posts", ListView)
            here = getattr(lv.highlighted_child, "entry", None)
            await self.fill(self._page)
            ids = [getattr(i, "entry", None) and i.entry.id for i in lv.children]
            if here is not None and here.id in ids:
                lv.index = ids.index(here.id)

    def got_software(self, name):
        if name:
            self.software = name
            self.show_about()

    def got_relation(self, rel):
        self.rel = rel
        self.show_about()

    def own(self):
        me = self.app.core.me
        return bool(me and self.acc_id == me.id)

    def buttons(self):
        """The profile's buttons, the windows' (common/profile.py): keys 1…9."""
        from ..common import profile as prof
        if not self.acc:
            return []
        core = self.app.core
        return prof.actions(self.acc, self.rel, self.own(), core.cfg, core.supports,
                            lists=True, details=True, collections=True)

    def action_all_buttons(self):
        """0: every button of the profile as a list — the line shows nine."""
        from .screens import MenuScreen
        acts = self.buttons()
        if not acts or not self.acc:
            return
        items = [(a.label, i, a.tip) if getattr(a, "tip", "") else (a.label, i)
                 for i, a in enumerate(acts, 1)]
        self.app.push_screen(MenuScreen("@" + self.acc.handle, items),
                             lambda n: n and self.action_button(n))

    def action_button(self, n):
        from ..common import profile as prof
        acts = self.buttons()
        if not (0 < n <= len(acts)):
            return
        key = acts[n - 1].key

        def changed(rel):
            if rel is not None:
                self.got_relation(rel)
        prof.do(key, self.acc, self.rel, self.app.core, self.app.host, changed)

    def show_about(self):
        acc = self.acc
        if not acc:
            return
        head = Text(_("tui_profile_title", who=acc.handle) + "  ", style="bold")
        if acc.name and acc.name != acc.username:
            head.append(acc.name)
        self.query_one("#title", Static).update(head)
        t = Text()
        bits = [_("posts_n", n=acc.posts), _("followers_n", n=acc.followers),
                _("following_n", n=acc.following)]
        if self.rel and self.rel.followed_by:
            bits.append(_("acc_follows_you"))
        if self.rel and self.rel.following:
            bits.append("✓ " + _("tui_you_follow"))
        t.append(" · ".join(bits), style="dim")
        # the line about the person, as the windows and the page say it (a bot, locked,
        # here since, what their server runs, since when I follow them): the terminal
        # said none of it (24.11). The @ is in the title, "follows you" just above.
        from ..common import profile as prof
        core = self.app.core
        since = self.rel is not None and self.rel.following and \
            core.followed_since(acc.id, self.rel)
        more = [b for b in prof.meta(acc, self.rel, prof.day, since or None,
                                     getattr(self, "software", ""))[1:]
                if b != _("acc_follows_you")]
        if more:
            t.append("\n" + " · ".join(more), style="dim")
        note = html_to_text(acc.note).strip()
        if note:
            t.append("\n" + note)
        for f in acc.fields:
            t.append("\n" + f.name + ": ", style="bold")
            t.append(html_to_text(f.value))
        line = prof.note_line(self.rel, self.own())
        if line:
            t.append("\n" + line, style="italic")
        moved = prof.moved_line(acc, core.cfg)  # the account moved: where to
        if moved:
            t.append("\n" + moved, style="bold yellow")
        known = prof.familiar_line(self.familiar)  # whom of mine follows them too
        if known:
            t.append("\n" + known, style="dim")
        for title, text, _tags, _people in prof.featured_lines(self.featured):
            t.append("\n" + title + ": ", style="bold")
            t.append(text)
        self.query_one("#about", Static).update(t)
        from .screens import profile_line
        self.query_one("#buttons", Static).update(profile_line(self.buttons()))

    @one_fill_at_a_time
    async def fill(self, page, at=None):
        core = self.app.core
        lv = self.query_one("#posts", ListView)
        width = max(30, self.size.width - 6)
        self._page = page
        # their pinned posts on top, marked (feed.profile_pinned; which of them under
        # "media" — common/timed.pinned_shown, the one rule), once each
        top = timed.pinned_shown(self.pinned, self.show, self.acc_id)
        marked = {e.id for e in top}
        page = top + [e for e in page if e.id not in {e.id for e in self.pinned}]
        short = core.short_ids(page)
        parents = core.parents(page)
        items = []
        for e in page:
            shown = show_post(core, e, short.get(real(e).id), width=width,
                              parent=parents.get(e.id))
            if e.id in marked:
                shown.above.insert(0, ("notice", "📌 " + _("pinned")))
            items.append(PostItem(e, render(shown), key=e.id))
        await lv.clear()
        await lv.extend(items)
        if items and at is not None:  # more came: the reader stays where they were
            lv.index = min(at, len(items) - 1)
        elif items:
            lv.index = 0
            lv.scroll_home(animate=False)
        self.app.load_pictures(items)

    def action_follow(self):
        on = not (self.rel and self.rel.following)
        who = self.acc.handle if self.acc else "?"
        self.later(self.app.core.follow(self.acc_id, on),
                   ok=lambda rel: (self.app.notify(_("cmd_followed" if on else "cmd_unfollowed",
                                                     who=who)),
                                   self.got_relation(rel)))

    def action_command(self):
        _cmd_show(self)

    def status_changed(self, st):
        # ("s" pressed again before the answer: that one's posts aren't this kind's)
        self.later(self.app.core.account_posts(self.acc_id, show=self.show),
                   ok=lambda page, show=self.show: self.fill(page) if show == self.show
                   else None)

    async def on_input_submitted(self, e: Input.Submitted):
        e.stop()
        await self.app.run_line(e.input, self)


class FedtailApp(App, PostsMixin):
    CSS = """
    #lanes { width: 26; border-right: solid $primary-background; }
    #main { width: 1fr; }
    #title { height: 1; padding: 0 1; background: $primary-background; }
    #posts > ListItem { padding: 0 1 1 1; }
    #posts > ListItem.lit:hover { background: $boost; }
    /* a private message (ui.direct_highlight): framed, or tinted */
    #posts > ListItem.dm-frame { border: round #9b6bdf; padding: 0 1; margin-bottom: 1; }
    #posts > ListItem.dm-fill { background: #9b6bdf 18%; }
    /* a thread's comment new as it opened (threads.highlight_new) */
    #posts > ListItem.fresh { background: $success 14%; }
    #cmd { dock: bottom; }
    .post { width: 1fr; }
    """
    BINDINGS = named([Binding("q", "quit", _("quit")),
                Binding("j", "cursor_down", show=False), Binding("k", "cursor_up", show=False),
                Binding("r", "reply", _("reply")), Binding("f", "fav", _("fav")),
                Binding("z", "dislike", _("dislike"), show=False),
                Binding("b", "boost", _("boost")), Binding("m", "bookmark", _("bookmark")),
                Binding("n", "new", _("write")), Binding("x", "all_read", _("tui_all_read")),
                Binding("R", "refresh", _("refresh"), show=False),
                Binding("o", "browser", _("open_browser"), show=False),
                Binding("p", "profile", _("tui_profile")),
                Binding("v", "pictures", _("tui_picture"), show=False),
                Binding("full_stop", "post_menu", "⋯"),
                Binding("g", "main_menu", "≡ " + _("menu")),
                Binding("slash", "search", _("search_title"), show=False),
                Binding("w", "editor", _("tui_editor"), show=False),
                Binding("ctrl+f", "find", _("find_next"), show=False),
                Binding("N", "find_prev", _("find_prev"), show=False),
                Binding("D", "find_deeper", _("find_deeper"), show=False),
                Binding("E", "find_everywhere", _("find_everywhere"), show=False),
                Binding("J", "to_new", _("to_new"), show=False),
                Binding("u", "poll", "📊 " + _("poll_vote"), show=False),
                Binding("s", "lane_choices", _("media_filter"), show=False),
                Binding("a", "answer(0)", show=False),
                Binding("d", "answer(1)", show=False),
                Binding("delete", "event_hide", "×", show=False),
                Binding("left_square_bracket", "lane_step(-1)", _("tui_lane_prev")),
                Binding("right_square_bracket", "lane_step(1)", _("tui_lane_next")),
                Binding("h", "to_lanes", _("tui_lanes_keys"), show=False),
                Binding("l", "to_posts", show=False),
                *[Binding(str(i), f"lane_number({i})", show=False) for i in range(1, 10)],
                # priority: the screen's own Tab (focus next) used to win, and the lanes
                # couldn't be reached without the mouse
                Binding("tab", "switch", _("tui_switch"), show=False, priority=True),
                Binding("colon", "command", ":", show=False),
                Binding("escape", "escape", _("find_close"), show=False)])

    # the app's keys that act on the post under the cursor, or on the command line: a
    # screen over the lanes without a list (a picture) or without the line has none
    ON_A_POST = {"reply", "fav", "dislike", "boost", "bookmark", "browser", "profile",
                 "pictures", "post_menu", "poll", "editor", "answer", "event_hide",
                 "cursor_down", "cursor_up"}
    ON_THE_LINE = {"command", "escape"}

    def check_action(self, action, parameters):
        if len(self.screen_stack) > 1:
            if action == "all_read":  # the lane under an open thread, unseen
                return False
            if action in self.ON_A_POST and not self.screen.query("#posts") or \
                    action in self.ON_THE_LINE and not self.screen.query("#cmd"):
                return False
        return super().check_action(action, parameters)

    async def _replace_screen(self, screen):
        """A screen closed is taken down once it is built. Closed while it was still being
        built (Esc as the editor opened, a dialog answered at once), its own on_mount
        looked for what was gone and took the whole app down (30.11). The stack is
        Textual's as ever (the screen leaves it at once); only its removal waits."""
        if not screen.is_mounted:
            await screen._mounted_event.wait()
        return await super()._replace_screen(screen)

    def notify(self, message, *, timeout=None, **kw):
        """Textual's notify, its time times ui.message_percent (common/lane.message_seconds),
        as the windows' messages."""
        from ..common.lane import message_seconds
        seconds = timeout if timeout is not None else self.NOTIFICATION_TIMEOUT
        # words, never Textual's markup: "[/b]" in a post took the terminal down
        if "markup" in inspect.signature(App.notify).parameters:
            kw.setdefault("markup", False)
        else:
            from rich.markup import escape
            message = escape(str(message))
        super().notify(message, timeout=message_seconds(self.core.cfg, seconds), **kw)

    def __init__(self, core, instance=None):
        super().__init__()
        themes.register(self)  # "turbo", "amiga" for tui.theme
        self.core = core if isinstance(core, View) else View(core)
        core = self.core
        from ..common.links import Links
        from .host import TuiHost
        self.host = TuiHost(self)  # what a link, a menu item, a profile button asks for
        self.links = Links(core, self.host)
        self._instance = instance
        self.cmds = Commands(core)
        self.cmd_history = History()  # ↑ ↓ in the command line (CmdInput)
        self.delete_guard = DeleteGuard()
        self.lane = None
        self._ui_thread = None
        self._ui_loop = None
        tcfg = core.cfg.get("tui", {})
        self.lanes_width = int(tcfg.get("lanes_width", 26))
        self._theme_wanted = tcfg.get("theme", "")
        self._redraw_pending = False
        self._redraw_timer = None  # the draw after a burst of events, waiting
        self._redraw_again = False
        self._drawn_at = 0.0
        self._pictures = {}  # (address, cols, rows) -> the drawn picture
        self._picture_failed = False

    # ---- threads -------------------------------------------------------------------
    def in_ui(self, fn, *args):
        """Run fn(*args) in the interface's thread, from wherever — without waiting for
        it: Textual's call_from_thread waits for the answer, and a picture's or a poll's
        thread that came back while the app was closing waited forever (and with it the
        core's shutdown, which waits for its threads)."""
        if threading.get_ident() == self._ui_thread:
            self.call_next(self._while_running, fn, args)
            return
        loop = self._ui_loop
        if loop is None or loop.is_closed() or not getattr(self, "is_running", True):
            if loop is None:  # not started yet: said (a closing app drops them quietly)
                log.info("answer for %s dropped: the interface isn't started", fn)
            return  # not started yet, or gone
        try:
            loop.call_soon_threadsafe(self._run_in_ui, fn, args)
        except RuntimeError:  # the loop closed just now
            pass

    def _run_in_ui(self, fn, args):
        if getattr(self, "is_running", True):
            self.call_next(self._while_running, fn, args)

    def _while_running(self, fn, args):
        """fn's turn came: nothing is left to draw on in an app closed meanwhile."""
        return fn(*args) if getattr(self, "is_running", True) else None

    def _main(self, selector, kind=None):
        """A widget of the main screen, whatever screen is on top now: core events come
        while a thread, a profile or the composer is open (App.query_one only looks at
        the screen on top, and the lanes aren't there)."""
        if not self.screen_stack:  # the app closing: as a widget gone, not an error
            raise NoMatches(f"no screen for {selector}")
        screen = self.screen_stack[0]
        return screen.query_one(selector, kind) if kind else screen.query_one(selector)

    def _make_sounds(self):
        """tui.sound: the terminal's bell, the theme's sounds on this computer, or none."""
        how = self.core.cfg.get("tui", {}).get("sound", "bell")
        if how == "off":
            return None
        from ..common.sound import Sounds
        return Sounds(self.core.cfg, self.core.cfg["ui"].get("theme", "system"),
                      bell=self.bell, only_bell=(how == "bell"))

    def play_sound(self, event):
        # the terminal can't tell whether it is looked at: "when focused" is always so
        self.sounds.play(event, focused=False)

    def show_error(self, message):
        # in the log too: a thread that failed to load left an empty screen and no trace
        # (a CI run's test saw nothing to say why, 14.12)
        log.info("shown: %s", str(message)[:300])
        self.notify(str(message)[:300], severity="error", timeout=8)

    # ---- layout --------------------------------------------------------------------
    def compose(self) -> ComposeResult:
        with Horizontal():
            yield ListView(id="lanes")
            with Vertical(id="main"):
                yield Static("fedtail", id="title")
                yield PostList(id="posts")
        yield _cmd_line(line_always(self.core.cfg))
        yield from footer(self.core.cfg)

    def on_mount(self):
        # the keys as the config says them ([keys] for the posts', tui.keys for the rest)
        keymap.apply(self, self.core.cfg, keymap.ids(*SCREENS))
        self._ui_thread = threading.get_ident()
        self._ui_loop = asyncio.get_running_loop()
        self.title = NAME
        self.query_one("#lanes").styles.width = self.lanes_width
        # what scrolled through the screen is read, as in the windows (common/lane.py
        # seen()) — not only the post under the cursor: posts read by the wheel stayed
        # unread, and the next start offered a score of them (29.10)
        self.watch(self.query_one("#posts", ListView), "scroll_y",
                   lambda old, new: (self._swept(old, new), self._seen_soon()), init=False)
        if self._theme_wanted:
            try:
                self.theme = self._theme_wanted
            except Exception as e:  # noqa: BLE001 — an unknown name: Textual's default
                log.warning("tui.theme %s: %s", self._theme_wanted, e)
        if self._instance is not None:
            self._instance.listen(lambda _m: None)
        self.core.on("lanes_updated", lambda _n, p: self.in_ui(self.lanes_updated, p))
        for event in ("activity_updated", "activity_seen", "requests_updated"):
            self.core.on(event, lambda n, _p: self.in_ui(self.events_updated, n))
        self.core.on("error", lambda _n, p: self.in_ui(self.show_error, p))
        # notify.filtered = "remind": the core asked once at start
        self.core.on("filtered_waiting", lambda _n, p: self.in_ui(
            self.notify, _("filtered_waiting", n=p), timeout=30))
        # replies from other servers, or an open thread asked again: it grows
        self.core.on("thread_grew", lambda _n, p: self.in_ui(self.thread_grew, p))
        # read here or anywhere else (another window, the phone, a device through sync):
        # the rows on screen lose their ● in place, as the windows' apply_read
        self.core.on("read_changed", lambda _n, p: self.in_ui(self.read_changed, p))
        self.core.on("counts_ready", lambda _n, _p: self.in_ui(self.update_lane_counts))
        # how a Refresh went: never a press without an answer
        self.core.on("refreshed", lambda _n, p: self.in_ui(self._refreshed, p))
        # a post changed — liked, boosted, edited, here or anywhere else: shown anew
        self.core.on("status_updated", lambda _n, p: self.in_ui(self.post_changed, p))
        # a post deleted — from the command line, another window, the phone: gone from
        # the screen (only the ⋯ menu's Delete redrew it, 21.11)
        self.core.on("status_deleted", lambda _n, _p: self.in_ui(self.refresh_lane))
        # threads.thread_progress: "fetching replies: 3 of 12" in the thread's title line
        self.core.on("thread_progress", lambda _n, p: self.in_ui(self.thread_progress, p))
        # a round began or ended: "⟳ updating the lanes…" / "updated at 14:32" on top
        self.core.on("poll_state", lambda _n, _p: self.in_ui(self._slow_title))
        # the server no longer takes the token: said as the windows say it, and Accounts
        # opened — "log in again" is there
        self.core.on("auth_failed", lambda _n, _p: self.in_ui(self.auth_lost))
        self.core.on("ask_first", lambda _n, p: self.in_ui(self.ask_first, p))
        self.sounds = self._make_sounds()
        if self.sounds is not None:
            self.core.on("sound", lambda _n, p: self.in_ui(self.play_sound, p))
        from .notify import Notifier
        self.notifier = Notifier(self)  # notify-send, or the terminal's own (notify.py)
        self.core.on("notify", lambda _n, p: self.in_ui(self.notifier.notify, p))
        if not self.core.logged_in:
            self.push_screen(LoginScreen())
            return
        self.begin()

    def ask_first(self, ask):
        """The core asks before it goes on (a Nostr account with no follow list)."""
        from .screens import ConfirmScreen

        def then(yes):
            if yes:
                self.later(self.core.follow_anew(ask["id"]), ok=lambda _r: self.notify(
                    _("followed_now", acct=ask["who"]), markup=False))
        self.push_screen(ConfirmScreen(ask["title"], ask["text"]), then)

    def auth_lost(self):
        if getattr(self, "_auth_said", False):
            return
        self._auth_said = True
        self.show_error(f"{_('auth_failed_title')}: {_('auth_failed')}")
        try:
            from .screens import PlaceScreen
            self.push_screen(PlaceScreen("accounts"))
        except Exception:  # noqa: BLE001 — the words are said in any case
            log.debug("auth lost: accounts not opened", exc_info=True)

    def begin(self):
        self._main("#title", Static).update(_("tui_connecting"))
        self.later(self.core.connect(), ok=self.connected, fail=self.connect_failed)

    def connect_failed(self, err):
        """As the windows: a refused token — said, Accounts opened; anything else (a
        server slow to answer) — said, and connected again in 20 s (it only said it)."""
        from ..common.connecting import trouble
        t = trouble(err, self.core.cfg)
        if t["relogin"]:
            self.auth_lost()
            return
        self._main("#title", Static).update(_("tui_connect_failed", err=err))
        self.show_error(t["text"])
        self.set_timer(t["again"], self.begin)

    async def connected(self, _me):
        self._slow_title()
        self.set_interval(30, self._slow_title)  # slow mode: when the next batch comes
        await self.fill_lanes()
        self.core.start_polling()
        if self.lane is not None:
            # a lane chosen while connecting (the sidebar is there from fill_lanes on):
            # it stays — the curtain drawn after it cleared it, Home stood empty (CI, 18.11)
            self._main("#posts", ListView).focus()
            return
        first = sidebar.start_lane(self.core, self._lane_names())
        if first:
            await self.select_lane(first)
        else:  # ui.start_lane = "none": the curtain, as the windows open on
            await self.show_curtain()
        self._main("#posts", ListView).focus()

    async def show_curtain(self):
        """Every lane closed: the opossum's words where the posts go — what piles up,
        how to open (common/sidebar.curtain); Enter opens the lane of last time."""
        lv = self._main("#posts", ListView)
        await lv.clear()
        item = ListItem(Static(self._curtain_text()))
        item.key = CURTAIN
        await lv.append(item)
        lv.index = 0  # Enter on it opens the lane of last time
        self._rows, self._lo, self._hi = [], 0, 0
        self._main("#title", Static).display = True
        self._main("#title", Static).update(Text(_("curtain_title"), style="bold"))

    def _curtain_text(self):
        title, info, hint = sidebar.curtain(self.core, self._lane_names())
        return Text.assemble(("\n   (\\_/)\n   (o.o)  ~\n   (> <)\n\n", "dim"),
                             (title + "\n\n", "bold"), (info + "\n\n", ""), (hint, "dim"))

    def _curtain_shown(self):
        try:
            items = self._main("#posts", ListView).children
        except NoMatches:
            return None
        return next((i for i in items if getattr(i, "key", None) == CURTAIN), None) \
            if self.lane is None else None

    async def fill_lanes(self):
        """The lanes in the windows' sections (ui.sidebar_groups): a heading each, Enter
        on it folds the section (its unread stays as a number on the heading).
        One at a time: news asking for the list again while it is being made (a poll's
        lanes_updated right after the start) wait and make it once more after — two at
        once cleared and filled one list in turns, and an Enter on a heading met a list
        half made (28.10)."""
        if getattr(self, "_lanes_busy", False):
            self._lanes_again = True
            return
        self._lanes_busy = True
        try:
            while True:
                self._lanes_again = False
                await self._fill_lanes()
                if not self._lanes_again:
                    break
        finally:
            self._lanes_busy = False

    async def _fill_lanes(self):

        lv = self._main("#lanes", ListView)
        if not lv.is_mounted:  # news before the screen is up, or while the app ends
            return
        at = getattr(lv.highlighted_child, "lane", None) or \
            getattr(lv.highlighted_child, "group", None)
        await lv.clear()
        items = []
        folded = sidebar.folded(self.core)
        for key, names in sidebar.groups(self.core, self.core.cfg):
            title = sidebar.group_title(key)
            if title is not None and names:
                n = sum(sidebar.lane_label(self.core, x)[1] for x in names) if key in folded else 0
                items.append(GroupItem(key, title, key in folded,
                                       n if lanetools.part_on(self.core.cfg, "counts") else 0))
                if key in folded:
                    continue
            for name in names:
                title_, n = sidebar.lane_label(self.core, name, self.lanes_width - 2)
                items.append(LaneItem(name, title_, n, sidebar.fresh(self.core, name) if n else 0,
                                      lanetools.part_on(self.core.cfg, "counts")))
        if not lv.is_mounted:  # the app ended while the list was being cleared
            return
        await lv.extend(items)
        for i, it in enumerate(items):
            if at is not None and at in (getattr(it, "lane", None), getattr(it, "group", None)):
                lv.index = i
                break

    async def fold_group(self, item):

        sidebar.fold(self.core, item.group)
        await self.fill_lanes()

    def _slow_title(self):
        """The subtitle: "@me", how fresh the lanes are ("⟳ updating the lanes…",
        "updated at 14:32"), and in slow mode when the next batch comes."""

        me = self.core.me
        slow = sidebar.status_words(self.core)
        self.sub_title = "@" + (me.handle if me else "") + (f" · {slow}" if slow else "")

    def update_lane_counts(self):

        self._slow_title()
        shown = self._curtain_shown()
        if shown is not None:  # what piles up behind the curtain, as it comes
            shown.query_one(Static).update(self._curtain_text())
        numbers = {}
        for item in self._main("#lanes", ListView).children:
            if isinstance(item, LaneItem):
                title, n = sidebar.lane_label(self.core, item.lane, self.lanes_width - 2)
                item.update(title, n, sidebar.fresh(self.core, item.lane) if n else 0)
                numbers[item.lane] = n
        self._window_title(numbers)

    def _window_title(self, numbers):
        """The terminal window's (or tab's) title: "(3) FedTail" — the unread number of
        the lanes window.icon_count chose, what the windows put on the tray and the
        taskbar icon and the page into its tab (the terminal showed it nowhere, 23.11).
        Said to the terminal by its own escape (OSC 2), only when it changes."""
        cfg = self.core.cfg
        n = sidebar.icon_total(self.core, cfg, numbers) if cfg["ui"].get("icon_count") \
            else 0
        title = (f"({n}) " if n else "") + NAME
        if title == getattr(self, "window_title", None):
            return
        self.window_title = title
        driver = getattr(self, "_driver", None)
        if driver is not None:
            try:
                driver.write(f"\x1b]2;{title}\x07")
            except Exception as e:  # noqa: BLE001 — a title is never worth an error
                log.debug("terminal title: %s", e)

    async def select_lane(self, name):
        self._found = None
        self.lane = name
        self.core.set_active_lane(name)
        self.core.set_state("lane", name)
        lanes = self._main("#lanes", ListView)
        for i, item in enumerate(lanes.children):
            if isinstance(item, LaneItem) and item.lane == name:
                if lanes.index != i:
                    lanes.index = i
        await self.refresh_posts(first=True)

    async def refresh_posts(self, first=False):
        core, name = self.core, self.lane
        if name is None:
            return
        try:
            lv = self._main("#posts", ListView)
        except NoMatches:  # a redraw queued (a post sent) while the app was closing
            return
        from ..common.lane import SEPARATOR, jumps_to_new
        m = self.lane_model(name)
        if first:  # opened anew: "new below" stands where reading stands now
            m.separator = None
            m.left()
        built = m.build(not first)
        keep = getattr(lv.highlighted_child, "key", None)
        width = max(30, lv.size.width - 4 if lv.size.width else 76)
        rows, entries, unread = [], [], set()  # every row of the lane, built when near
        events_unread = 0
        for sp in built.specs:
            if sp.key == SEPARATOR:  # "new below", fixed where reading stood
                def divider(sp=sp):
                    div = ListItem(Static(Text("── " + sp.extra.get("separator", "") + " ──",
                                               style=STYLE["divider"])))
                    div.key = SEPARATOR
                    div.disabled = True  # j / k step over it, as over the windows' divider
                    return div
                rows.append((SEPARATOR, None, divider))
                continue
            if sp.extra.get("event"):  # a like, a follow, a request… in any lane
                rows.append((sp.key, None, lambda sp=sp: self.event_item(sp)))
                events_unread += sp.unread
                continue
            e = sp.entry
            entries.append((sp.key, e))
            if sp.unread:
                unread.add(e.id)

            def post(sp=sp, e=e):
                dm = direct_mark(core.cfg, None, e, sp.extra.get("lane_private", False))
                wide = width - 4 if dm == "frame" else width  # the frame's own columns
                shown = show_post(core, e, sp.extra.get("short_id"), sp.unread, width=wide,
                                  parent=sp.parent, spec=sp)
                item = PostItem(e, render(shown), key=sp.key, open_at=sp.open_at)
                item.unread = bool(sp.unread)
                item.redraw = lambda unread, entry=None, sp=sp, e=e: render(show_post(
                    core, entry or e, sp.extra.get("short_id"), unread, width=wide,
                    parent=sp.parent, spec=sp))
                if core.cfg["ui"].get("additional_highlight", True):
                    item.add_class("lit")  # under the mouse: tinted (the windows' highlight)
                if dm in ("frame", "fill"):
                    item.add_class("dm-" + dm)
                return item
            rows.append((sp.key, e, post))
        title = core.lane_title(name)
        n_unread = len(unread) + events_unread
        line = Text(title, style="bold") if self.title_in_line() else Text()
        gap = "  " if line.plain else ""  # without the title the line starts at its info
        if n_unread:
            line.append(gap + _("tui_unread", n=n_unread), style="dim")
            gap = "  "
        if built.info:
            line.append(gap + "· " + built.info, style="yellow")
        elif m.current_filter() != "all" or m.conversations():
            line.append(gap + "· " + self.lane_choice_words(m), style="dim")
        shown = self._main("#title", Static)
        shown.display = lanetools.tool_on(core.cfg, "info")  # ui.lane_tools: the info line
        shown.update(line)
        # read.mark_read = "on_open": read as it opens (the windows' rule; the marks stay
        # on screen till next time) — the terminal only read on scrolling (21.11). A lane
        # opened before its posts came (the start): read when they first do
        if first:
            self._read_when_filled = name if m.read_on_open() and not rows else None
        opening = first or getattr(self, "_read_when_filled", None) == name and rows
        if opening and rows:
            self._read_when_filled = None
        if opening and m.read_on_open() and (unread or events_unread):
            if unread:
                core.mark_read(sorted(unread))
            if events_unread:
                core.mark_activity_seen()
        keys = [k for k, _e, _m in rows]
        had = {k for k, _e, _m in getattr(self, "_rows", ())}
        if not first and had and jumps_to_new(core.cfg, had, keys):
            # feed.on_new = "jump_to_newest": to the newest end, as the windows (21.11)
            keep = keys[0] if m.newest_first else keys[-1]
        if keep is not None and keep not in keys and not first:
            # the cursor's row went (a follow request answered): a neighbour's, not the
            # lane's start (02.11)
            keep = nearest_staying([k for k, _e, _m in self._rows], keep, set(keys))
        self._rows = rows
        if not rows:
            self._lo = self._hi = 0
            await lv.clear()
            if m.events_only():  # nothing happened yet: said so
                await lv.append(ListItem(Static(Text(_("activity_none"), style="dim"))))
            self.update_lane_counts()
            return
        if keep in keys and not first:
            at = keys.index(keep)
        else:
            start, where = m.start_row(built.specs) if built.specs else (None, "end")
            if start is None:  # the newest end (or the divider with nothing under it)
                start = m.start_key(built.specs)
            at = keys.index(start) if start in keys else \
                keys.index(entries[self._start_index(entries, unread)][0]) if entries else 0
            # on top: the first new post, the read one with new ones under it — the
            # cursor alone puts its card at the screen's bottom
            if where == "top":
                await self._window_at(at, top=True)
                self.update_lane_counts()
                return
        await self._window_at(at)
        self.update_lane_counts()

    # ---- pictures in the lane (tui.pictures = "inline") ------------------------------
    def load_pictures(self, items):
        """Draw each post's first picture under it, as the bytes come. Small and
        cached by address and size, so redrawing a lane costs nothing."""
        tcfg = self.core.cfg.get("tui", {})
        how = pictures.mode(self.core.cfg)
        if how not in ("auto", "blocks") or not pictures.available():
            return
        real_ones = how == "auto" and pictures.graphics() is not None
        rows = max(2, int(tcfg.get("picture_rows", 8)))
        cols = rows * 4  # about a 2:1 box: room for a landscape photo
        cache = self._pictures
        asked = 0
        for item in items:
            if not isinstance(item, PostItem):
                continue
            for line, pm in inline_pictures(real(item.entry))[:INLINE_MAX]:
                self._draw_inline(item, line, pm, cols, rows)
            m = first_picture(item.entry)
            if m is None:
                continue
            url = m.preview or (m.url if m.kind == "image" else "")
            if not url:
                continue
            asked += 1
            key = (url, cols, rows) if not real_ones else ("bytes", url)
            if key in cache:
                if real_ones:
                    self._put_graphic(item, cache[key], rows)
                else:
                    item.set_picture(cache[key])
                continue

            def done(f, item=item, key=key, url=url):
                try:
                    drawn = f.result() if real_ones else pictures.text(f.result(), cols,
                                                                       rows)
                except Exception as e:  # noqa: BLE001 — no picture, the text stays
                    # the first one said aloud: "no pictures in the terminal" was
                    # silent before (a refused address, a proxy, a timeout)
                    (log.debug if self._picture_failed else log.warning)(
                        "tui picture %s: %s", url, e)
                    self._picture_failed = True
                    return
                if drawn is None:
                    # read but not drawn: a format Pillow here can't open (AVIF on an
                    # older Pillow) — said once aloud, as a failed fetch is
                    (log.debug if self._picture_failed else log.warning)(
                        "tui picture %s: %d B, not a picture this Pillow reads", url,
                        len(f.result() or b""))
                    self._picture_failed = True
                    return
                if len(cache) > 400:
                    cache.clear()
                cache[key] = drawn
                if real_ones:
                    self.in_ui(self._picture_in, self._put_graphic, item, drawn, rows)
                else:
                    self.in_ui(self._picture_in, self._put_picture, item, drawn)
            self.core.media_bytes(url, elsewhere=m.remote_url).add_done_callback(done)
        log.debug("tui pictures: %d of %d rows have one (%s)", asked, len(items),
                  "real" if real_ones else "drawn in text")

    def _draw_inline(self, item, line, m, cols, rows):
        """A picture of the post's layout (feed.inline_images) drawn in text — half blocks
        or chafa's symbols, whatever the terminal: it stands in the place of its line, and
        a sixel one can't (the text is one widget)."""
        if m.kind != "image":
            return
        url = m.preview or m.url
        if not url:
            return
        key = (url, cols, rows)
        if key in self._pictures:
            item.set_inline(line, self._pictures[key])
            return

        def done(f):
            try:
                drawn = pictures.text(f.result(), cols, rows)
            except Exception as e:  # noqa: BLE001 — no picture, its line stays
                log.debug("tui picture %s: %s", url, e)
                return
            if drawn is None:
                return
            if len(self._pictures) > 400:
                self._pictures.clear()
            self._pictures[key] = drawn
            self.in_ui(self._picture_in, self._put_inline, item, line, drawn)
        self.core.media_bytes(url, elsewhere=m.remote_url).add_done_callback(done)

    @staticmethod
    def _put_inline(item, line, drawn):
        if item.is_attached:
            item.set_inline(line, drawn)

    @staticmethod
    def _put_picture(item, drawn):
        if item.is_attached:
            item.set_picture(drawn)

    @staticmethod
    def _put_graphic(item, data, rows):
        if item.is_attached:
            w = pictures.graphic(data, rows, classes="inline-pic")
            if w is not None:
                item.set_graphic(w)

    # ---- outside the app: a picture viewer, a video player ----------------------------
    def caps(self):
        return termcaps.detect()

    def run_outside(self, argv, wait=False):
        """argv in this terminal, the app suspended until it ends (and, with wait,
        until Enter). False when the app can't be suspended (a test, Textual Web)."""
        if self.is_headless:
            return False
        try:
            with self.suspend():
                subprocess.run(argv, env=sysenv.child_env(), check=False)
                if wait:
                    with contextlib.suppress(EOFError, KeyboardInterrupt):
                        input("\n" + _("tui_enter_back"))
        except Exception as e:  # noqa: BLE001 — SuspendNotSupported, a failed program
            log.info("outside the app: %s: %s", argv[0], e)
            return False
        return True

    def show_outside(self, media):
        """The pictures by chafa / timg / kitty's icat, the app suspended: their real
        size and colours in any terminal those know. True when it went that way."""
        if self.core.cfg.get("tui", {}).get("viewer", "auto") != "auto" or self.is_headless:
            return False
        tool = termcaps.viewer(self.caps())
        if tool is None:
            # the app's own blocks only: said once, with what would show them properly
            if not getattr(self, "_viewer_said", False):
                self._viewer_said = True
                self.notify(_("tui_viewer_missing"), timeout=12)
            return False
        futs = [self.core.media_bytes(m.url or m.preview, elsewhere=m.remote_url)
                for m in media[:8]]
        size = self.size

        def go(results):
            files = []
            try:
                for data in results:
                    fd, path = tempfile.mkstemp(prefix="fedtail-", suffix=".img")
                    with os.fdopen(fd, "wb") as f:
                        f.write(data)
                    files.append(path)
                with self.suspend():
                    for path in files:
                        subprocess.run(tool.argv(path, size.width, size.height - 2),
                                       env=sysenv.child_env(), check=False)
                    with contextlib.suppress(EOFError, KeyboardInterrupt):
                        input(_("tui_enter_back"))
            except Exception as e:  # noqa: BLE001 — shown in the app instead
                log.info("picture viewer %s: %s", tool.name, e)
                self.push_screen(PictureScreen(media))
            finally:
                for path in files:
                    with contextlib.suppress(OSError):
                        os.unlink(path)

        def gathered():
            got = []
            for f in futs:
                try:
                    got.append(f.result(timeout=60))
                except Exception as e:  # noqa: BLE001 — a picture that didn't come
                    log.info("picture viewer: %s", e)
            if got:
                self.in_ui(go, got)
            else:
                self.in_ui(self.notify, _("tui_picture_failed", err="?"))
        threading.Thread(target=gathered, name="tui-viewer", daemon=True).start()
        return True

    def play(self, m):
        """A video or gifv by mpv: in a window of its own on a desktop, drawn into the
        terminal otherwise (tui.video); no mpv — the browser, and it says so."""
        url = m.url or m.remote_url
        if not url or not openable(url):
            self.notify(_("tui_no_video"))
            return
        how, argv = termcaps.video(self.caps(), self.core.cfg.get("tui", {}).get(
            "video", "auto"), loop=m.kind == "gifv")
        if how == "window":
            subprocess.Popen(argv + [url], env=sysenv.child_env(), stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
            self.notify(_("tui_playing"))
            return
        if how == "terminal" and self.run_outside(argv + [url]):
            return
        webbrowser.open(m.remote_url or url)
        self.notify(_("tui_video_browser") if argv is None else _("open_browser"))

    def event_item(self, spec):
        """An event's row (CardSpec "event:<id>") as the windows draw it."""
        from ..common.activity import event_parts
        from .model import when as tui_when
        try:
            dismiss_one = bool(self.core.supports("dismiss_one"))
        except Exception:  # noqa: BLE001 — a core that can't say: the server's way
            dismiss_one = True
        return EventItem(spec, event_parts(spec.extra["row"], tui_when, dismiss_one))

    # ---- a lane's choices (common/lane.py LaneModel: the windows' own) ---------------
    def lane_model(self, name):
        from ..common.lane import LaneModel
        models = self.__dict__.setdefault("_models", {})
        if name not in models:
            models[name] = LaneModel(self.core, name)
        return models[name]

    def title_in_line(self):
        """Does the lane's line (#title) carry the lane's name? Here it does; tv, whose
        window's title bar names it, says it only without its frames."""
        return True

    def lane_choice_words(self, m):
        bits = [m.filter_words(m.current_filter())[0]]
        if m.conversations():
            bits.append(_("conv_mode"))
        return " · ".join(bits)

    def action_lane_choices(self):
        """s: what the lane shows — All | Posts only | New, Feed | Conversations, and the
        media funnel (as the windows' lane header)."""
        from ..common.lane import MEDIA_KINDS
        from .screens import MenuScreen
        if not self.lane:
            return
        m = self.lane_model(self.lane)
        items = []
        if len(m.filters) > 1:
            now = m.current_filter()
            items += [(("● " if f == now else "○ ") + m.filter_words(f)[0], ("filter", f),
                       m.filter_words(f)[1]) for f in m.filters] + ["-"]
        if m.conversations_offered():
            on = m.conversations()
            items += [(("● " if not on else "○ ") + _("view_feed"), ("conv", False),
                       _("view_feed_tip")),
                      (("● " if on else "○ ") + _("conv_mode"), ("conv", True),
                       _("conv_mode_tip")), "-"]
        items.append(("⇣ " + _("to_new"), ("new", None), _("to_new_tip")))
        if m.events_only():  # no posts, no pictures: "Clear" instead of the funnel
            if self._supports("dismiss"):
                items.append((_("activity_clear") + " …", ("clear", None),
                              _("activity_clear_tip")))
        else:
            items += [(("☑ " if k in m.media.wanted else "☐ ") + _("filter_" + k),
                       ("media", k)) for k in MEDIA_KINDS]
            items += [(("☑ " if m.media.boosts else "☐ ") + _("filter_boosts"),
                       ("media", "boosts")), (_("filter_all"), ("media", "reset"))]

        def chosen(v):
            if v is None:
                return
            what, arg = v
            if what == "new":
                self.action_to_new()
                return
            if what == "clear":
                self.clear_events()
                return
            if what == "filter":
                m.set_filter(arg)
            elif what == "conv":
                m.set_conversations(arg)
            elif arg == "reset":
                m.media.reset()
            elif arg == "boosts":
                m.media.boosts = not m.media.boosts
            else:
                m.media.toggle(arg, arg not in m.media.wanted)
            self.call_next(self.refresh_posts, True)
        self.push_screen(MenuScreen(_("media_filter"), items), chosen)

    def _supports(self, feature):
        try:
            return bool(self.core.supports(feature))
        except Exception:  # noqa: BLE001 — a core that can't say
            return False

    def clear_events(self):
        """Every notification gone, on the server too (a lane of events only: "Clear",
        as the windows' button) — after a "sure?"."""
        self.host.confirm(_("activity_clear"), _("activity_clear_q"),
                          lambda: self.later(self.core.clear_activity(),
                                             ok=lambda _r: self.refresh_lane()))

    # ---- what was on screen ------------------------------------------------------------
    _seen_timer = None
    _glimpsed = set()

    def _seen_soon(self):
        if self._seen_timer is not None:
            self._seen_timer.stop()
        self._seen_timer = self.set_timer(0.4, self._mark_on_screen)

    def _swept(self, old, new):
        """What the screen went over on its way (the windows' rule): a post it passed
        whole in a step of less than a screen is read — the look came only where the
        wheel stopped."""
        if not self.lane or not self.screen_stack or self.screen is not \
                self.screen_stack[0] or self.core.cfg["read"]["mark_read"] != "on_scroll":
            return
        try:
            lv = self._main("#posts", ListView)
        except NoMatches:
            return
        vh = lv.content_region.height
        if old == new or abs(new - old) > vh:
            return
        base = lv.content_region.y - lv.scroll_y  # the list's own coordinates: + this
        lo, hi = min(old, new), max(old, new) + vh
        ids = []
        for it in lv.children:
            if not isinstance(it, PostItem) or it.region.height <= 0:
                continue
            top = it.region.y - base
            if top > hi:
                break
            if top >= lo - 1 and top + it.region.height <= hi + 1:
                ids.append(it.entry.id)
        if ids:
            self._read_ids(ids)

    def _read_ids(self, ids):
        read = self.lane_model(self.lane).read(ids)
        if not read:
            return
        lv = self._main("#posts", ListView)
        unread = self.core.unread([it.entry for it in lv.children
                                   if isinstance(it, PostItem) and it.entry.id in read])
        if unread:
            self.core.mark_read(sorted(unread))
            self.update_lane_counts()

    def _mark_on_screen(self):
        """The posts the screen shows (or went past after showing) are read — the same
        rule as the windows' (common/lane.py seen, LaneModel.read)."""
        from ..common.lane import seen
        self._seen_timer = None
        if not self.screen_stack:  # the app closing
            return
        if not self.lane or self.screen is not self.screen_stack[0]:
            return
        try:
            lv = self._main("#posts", ListView)
        except NoMatches:
            return
        view = lv.content_region
        vtop, vbot = view.y, view.y + view.height
        cards = [it for it in lv.children if isinstance(it, (PostItem, EventItem))
                 and it.region.height > 0 and it.region.y < vbot
                 and it.region.y + it.region.height > vtop]
        # the last card seen whole — what was read last; one taller than the screen:
        # the one on top (LaneModel.stood)
        whole = [it for it in cards if it.region.y >= vtop
                 and it.region.y + it.region.height <= vbot]
        top = whole[-1] if whole else (cards[0] if cards else None)
        shown = [real(it.entry).id for it in lv.children if isinstance(it, PostItem)
                 and it.entry is not None and it.region.height > 0
                 and it.region.y < vbot and it.region.y + it.region.height > vtop]
        if shown:  # their numbers asked again in a while (core/counts.py)
            self.core.on_screen(shown)
        if self.holding():  # the place still settling: said once it stands
            self.set_timer(1.0, self._mark_on_screen)
        elif top is not None and getattr(top, "key", None):  # where it opens next, anywhere
            self.lane_model(self.lane).stood(top.key, lv.scroll_y >= lv.max_scroll_y - 2)
        if self.core.cfg["read"]["mark_read"] != "on_scroll":
            return
        at_end = lv.scroll_y >= lv.max_scroll_y
        ids, glimpsed = [], set()
        for it in lv.children:
            if not isinstance(it, PostItem):
                continue
            r = it.region
            if r.height <= 0:
                continue
            got = seen(r.y, r.y + r.height, vtop, vbot, at_end, it.key in self._glimpsed)
            if got == "read":
                ids.append(it.entry.id)
            elif got == "glimpsed":
                glimpsed.add(it.key)
        self._glimpsed = glimpsed
        if ids:
            self._read_ids(ids)

    # ---- a lane's window: only the rows near the reading place are built ---------------
    # A lane of thousands of posts built every row at once ("from the start of time",
    # 29.10); now WINDOW rows around where reading stands, STEP more as the cursor comes
    # near an end — the whole lane is still there for find, J and the counts.
    WINDOW_BACK, WINDOW_AHEAD, STEP, EDGE = 20, 40, 30, 5
    _rows, _lo, _hi = [], 0, 0

    HOLD_S = 10  # the place a lane opened on, held this long while pictures come in

    def _keep_place(self):
        """The card the lane opened on back where it stood (its top on top, or seen at
        the bottom) — until the reader moves the screen or the time is up."""
        h = getattr(self, "_hold", None)
        if not h:
            return
        try:
            lv = self._main("#posts", ListView)
        except NoMatches:
            self._hold = None
            return
        card, top, until, was = h
        if time.monotonic() > until or not card.is_attached or \
                (was is not None and lv.scroll_y != was):  # moved by the reader
            self._hold = None
            return
        lv.scroll_to_widget(card, animate=False, top=top)
        self.call_after_refresh(lambda: self._hold is h and h.__setitem__(3, lv.scroll_y))

    def holding(self):
        h = getattr(self, "_hold", None)
        return bool(h) and time.monotonic() <= h[2]

    def _picture_in(self, put, *args):
        put(*args)
        self.call_after_refresh(self._keep_place)

    async def _window_at(self, at, top=False):
        """The window around row `at` (of the whole lane), the cursor on it — its card
        at the screen's bottom, or on top."""
        lv = self._main("#posts", ListView)
        n = len(self._rows)
        self._lo = max(0, at - self.WINDOW_BACK)
        self._hi = min(n, at + self.WINDOW_AHEAD)
        items = [make() for _k, _e, make in self._rows[self._lo:self._hi]]
        await lv.clear()
        await lv.extend(items)
        lv.index = at - self._lo
        self._hold = None
        if 0 <= at - self._lo < len(items):
            # the card held where it stands while the pictures above it come in: they
            # pushed it down, and the lane showed older posts, read ones (29.10)
            self._hold = [items[at - self._lo], top, time.monotonic() + self.HOLD_S, None]
            self.call_after_refresh(self._keep_place)
        self.load_pictures(items)

    async def _grow(self, up):
        """STEP more rows at the window's top (up) or bottom; the cursor stays on its
        row. → whether any came."""
        lv = self._main("#posts", ListView)
        if up and self._lo > 0:
            lo = max(0, self._lo - self.STEP)
            items = [make() for _k, _e, make in self._rows[lo:self._lo]]
            index = lv.index or 0
            await lv.insert(0, items)
            self._lo = lo
            lv.index = index + len(items)
        elif not up and self._hi < len(self._rows):
            hi = min(len(self._rows), self._hi + self.STEP)
            items = [make() for _k, _e, make in self._rows[self._hi:hi]]
            await lv.extend(items)
            self._hi = hi
        else:
            return False
        self.load_pictures(items)
        return True

    async def _show_row(self, at):
        """Row `at` of the whole lane under the cursor: in the window, or the window
        moved there."""
        lv = self._main("#posts", ListView)
        if self._lo <= at < self._hi:
            lv.index = at - self._lo
        else:
            await self._window_at(at)
        lv.focus()

    def _start_index(self, entries, unread):
        """feed.start_at: the first unread (oldest first) or the newest."""
        newest = 0 if self.core.cfg["feed"]["order"] == "newest_first" else len(entries) - 1
        if self.core.cfg["feed"]["start_at"] == "newest" or not unread:
            return newest
        for i, (_item, e) in enumerate(entries):
            if e.id in unread:
                if self.core.cfg["feed"]["order"] == "newest_first":
                    continue  # the last unread in this order is the oldest one
                return i
        return max(i for i, (_x, e) in enumerate(entries) if e.id in unread)

    async def lanes_updated(self, per_lane):
        if set(per_lane) - set(self._lane_names()):
            await self.fill_lanes()
        if self.lane in per_lane:
            await self._redraw_lane()
        else:
            self.update_lane_counts()

    async def _redraw_lane(self):
        """The lane on screen drawn anew for an event: at once if it was not drawn just
        now, else once after (common/lane.redraw_wait) — a burst of events draws it twice,
        not once each; one that came while it was drawing is not lost either."""
        if self._redraw_pending or self._redraw_timer is not None:
            self._redraw_again = True  # the draw after covers this event too
            return
        wait = redraw_wait(self._drawn_at, time.monotonic())
        if wait > 0:
            self._redraw_again = True
            self._redraw_timer = self.set_timer(wait + 0.005, self._redraw_later)
            return
        self._redraw_pending = True
        try:
            await self.refresh_posts()
        finally:
            self._redraw_pending = False
            self._drawn_at = time.monotonic()
        if self._redraw_again and self._redraw_timer is None:  # came while it was drawing
            self._redraw_timer = self.set_timer(redraw_wait(self._drawn_at, time.monotonic())
                                                + 0.005, self._redraw_later)

    async def _redraw_later(self):
        self._redraw_timer = None
        if self._redraw_again and self.lane and self.screen_stack:  # not while closing
            self._redraw_again = False
            await self._redraw_lane()

    async def read_changed(self, ids):
        """Posts marked read — here or anywhere else: the lane on screen takes their ● off
        in place (nothing rebuilt), and the counts on the left follow."""
        ids = set(ids or ())
        try:
            lv = self._main("#posts", ListView)
        except Exception:  # noqa: BLE001 — no lane on screen (starting, closing)
            return
        for it in lv.children:
            if isinstance(it, PostItem) and it.unread and it.redraw is not None and \
                    (it.entry.id in ids or real(it.entry).id in ids):
                it.unread = False
                it.text = it.redraw(False)
                it.refresh_body()
        # the counts on the left: on "counts_ready", made by the core meanwhile

    async def post_changed(self, post):
        """A post changed (status_updated: a like, a boost, an edit — here or anywhere
        else): its rows in the lane on screen drawn anew in place, a thread that shows it
        loaded anew (the windows do the same; the terminal heard none of it)."""
        if post is None:
            return
        from dataclasses import replace
        pid = real(post).id
        try:
            lv = self._main("#posts", ListView)
        except Exception:  # noqa: BLE001 — no lane on screen (starting, closing)
            lv = None
        relaid = []
        for it in (lv.children if lv is not None else ()):
            if isinstance(it, PostItem) and it.redraw is not None and \
                    real(it.entry).id == pid:
                before = real(it.entry).blocks
                it.entry = replace(it.entry, post=real(post)) if isinstance(it.entry, Share) \
                    else real(post)
                it.text = it.redraw(it.unread, it.entry)
                if real(it.entry).blocks != before:  # a layout came later
                    it.inline.clear()
                    it.has_picture = it.pic is not None
                    relaid.append(it)
                it.refresh_body()
        if relaid:
            self.load_pictures(relaid)
        for screen in self.screen_stack:
            if isinstance(screen, ThreadScreen) and any(
                    n.post.id == pid for n in screen.nodes):
                screen.load()

    async def thread_progress(self, root_id):
        from ..common.progress import bar, thread_words
        step = self.core.thread_progress(root_id)
        words = (bar(step) + " " + thread_words(step)).strip()
        for screen in self.screen_stack:
            if isinstance(screen, ThreadScreen) and (
                    screen.root.id == root_id if screen.root is not None else True):
                screen.show_progress(words, done=(step or {}).get("stage") in
                                     ("done", "failed"))

    async def thread_grew(self, root_id):
        """A thread on screen whose root is root_id is loaded anew (keeping its place)."""
        for screen in self.screen_stack:
            if isinstance(screen, ThreadScreen) and screen.root is not None and \
                    screen.root.id == root_id:
                screen.load()

    def _takes_events(self, name):
        return bool(getattr(self.core.lane_by_name.get(name), "events", False))

    async def events_updated(self, event):
        """Events came or were answered (activity_updated, requests_updated): the lane on
        screen drawn anew if it takes events — any lane, Activity or one's own. Seen
        (activity_seen, one mark for every lane): its rows lose their unread mark in
        place. The counts on the left anyway."""
        if self.lane and self._takes_events(self.lane) and self.screen_stack:
            if event == "activity_seen":
                self._events_seen()
            else:
                await self._redraw_lane()
                return
        self.update_lane_counts()

    def _events_seen(self):
        try:
            lv = self._main("#posts", ListView)
        except NoMatches:
            return
        seen = self.core.activity_seen()
        for it in lv.children:
            if isinstance(it, EventItem) and it.unread:
                it.set_unread(any(a.sort > seen for a in it.spec.extra["event"]))

    def _lane_names(self):
        return [i.lane for i in self._main("#lanes", ListView).children
                if isinstance(i, LaneItem)]

    def refresh_lane(self):
        self.call_next(self.refresh_posts)

    # ---- events --------------------------------------------------------------------
    async def on_list_view_selected(self, e: ListView.Selected):
        e.stop()
        if e.list_view.id == "lanes" and isinstance(e.item, GroupItem):
            await self.fold_group(e.item)
        elif e.list_view.id == "lanes" and isinstance(e.item, LaneItem):
            await self.select_lane(e.item.lane)
            self.query_one("#posts", ListView).focus()
        elif e.list_view.id == "posts" and getattr(e.item, "key", None) == CURTAIN:
            last = sidebar.start_lane(self.core, self._lane_names(), closable=False)
            if last:
                await self.select_lane(last)
        elif e.list_view.id == "posts" and isinstance(e.item, EventItem):
            link = e.item.first_link()  # the post it is about, or who did it
            if link:
                self.links.open(link)
        elif e.list_view.id == "posts" and self.screen is self.screen_stack[0]:
            self.action_open()
        elif e.list_view.id == "posts" and isinstance(self.screen, ProfileScreen):
            self.screen.action_open()

    def on_list_view_highlighted(self, e: ListView.Highlighted):
        if e.list_view.id != "posts" or not self.screen_stack:
            return  # no screens: it came in as the app was closing
        if isinstance(e.item, EventItem):
            if self.lane and self.screen is self.screen_stack[0] and e.item.unread:
                # on the cursor: seen, here and in every lane (LaneModel.read → the core)
                self.lane_model(self.lane).read([e.item.key])
                e.item.set_unread(False)
                self.update_lane_counts()
            return
        if not isinstance(e.item, PostItem):
            return
        lv = e.list_view
        if self.lane and self.screen is self.screen_stack[0] and lv.index is not None:
            # reading.older_ahead: a few posts from the "older" end — the core fetches a
            # page itself (core.older_ahead: one at a time, none after an empty page)
            if lv.index < self.EDGE and self._lo > 0:
                self.call_next(self._grow, True)
            elif len(lv.children) - 1 - lv.index < self.EDGE and self._hi < len(self._rows):
                self.call_next(self._grow, False)
            oldest_first = self.core.cfg["feed"]["order"] == "oldest_first"
            at = self._lo + lv.index  # in the whole lane
            left = at if oldest_first else len(self._rows) - 1 - at
            if left < 5:
                self.call_next(self._older_ahead)
        if self.core.cfg["read"]["mark_read"] == "on_scroll":
            entry = e.item.entry
            ids = [entry.id]
            if self.lane and self.screen is self.screen_stack[0]:  # a conversation: all of it
                ids = self.lane_model(self.lane).read(ids) or ids
            if entry.id in self.core.unread([entry]) or len(ids) > 1:
                self.core.mark_read(ids)
                self.update_lane_counts()

    async def on_input_submitted(self, e: Input.Submitted):
        await self.run_line(e.input, self)

    async def run_line(self, field, where):
        line = field.value.strip()
        if not line:
            where.query_one("#posts", ListView).focus()
            _cmd_hide(where, field)
            return
        fut, message = self.cmds.run(line)
        self.cmd_history.add(line)
        if fut is None:
            self.notify(message, severity="warning" if message != _("cmd_help") else
                        "information", timeout=12)
            return
        field.disabled = True

        def here():  # Esc closed the thread meanwhile: said all the same, nothing drawn
            return where is self or where.is_attached

        def ok(result):
            if here():
                field.disabled = False
                field.value = ""
            # a screen opened takes the focus itself: its list isn't there yet to be
            # focused from here (Textual 2 raised NoMatches and closed the terminal)
            if isinstance(result, tuple) and result[0] == "thread":
                self.push_screen(ThreadScreen(result[1]))
                return
            if isinstance(result, tuple) and result[0] == "profile":
                self.push_screen(ProfileScreen(result[1].id))
                return
            if isinstance(result, tuple) and result[0] == "delete":
                st = result[1]
                if self.delete_guard.confirmed(st.id):
                    self.later(self.core.delete(st), ok=lambda _r: self.notify(_("deleted")))
                else:  # asked first: the line stays, Enter again deletes
                    if here():
                        field.value = line
                    self.notify(_("tui_delete_again", text=snippet(st, 120)),
                                severity="warning", timeout=15)
            elif isinstance(result, str):
                self.notify(result)
            elif result is not None:  # a post went out
                self.notify(message or _("sent"))
            if here():
                where.query_one("#posts", ListView).focus()
                if not field.value:
                    _cmd_hide(where, field)

        def fail(err):
            if here():
                field.disabled = False
            self.show_error(_("send_failed_text", err=err))
        self.later(fut, ok=ok, fail=fail)

    # ---- what the host and the screens ask of the app -----------------------------------
    @staticmethod
    def date_words(when):
        return when.astimezone().strftime("%d.%m.%Y %H:%M") if when else ""

    def thread_screen(self, sid, at="post"):
        return ThreadScreen(sid, at)

    def profile_screen(self, acc_id):
        return ProfileScreen(acc_id)

    relaunch = None  # a profile to start anew with when the app ends (tui/__init__.run)

    def open_thing(self, o):
        """Where an action leads: {"thread"}, {"account"}, {"url"}, {"page", "arg", …}."""
        if not o:
            return
        if o.get("thread"):
            self.push_screen(ThreadScreen(o["thread"]))
        elif o.get("account"):
            self.push_screen(ProfileScreen(o["account"]))
        elif o.get("url"):
            self.host.open_url(o["url"])
        elif o.get("profile"):  # another account: fedtail again, in this terminal (run())
            from ...core import paths
            from ...core.instance import SingleInstance
            name = str(o["profile"])
            # open in its own window already: brought up there, this terminal stays
            if SingleInstance(paths.resolve(name).socket_file).poke_existing():
                self.notify(_("profile_busy", profile=name), timeout=10)
                return
            self.relaunch = name
            self.exit()
        elif o.get("file"):  # the config: in $EDITOR, or its path copied
            self.open_file(o["file"])
        elif o.get("page"):
            from .screens import PlaceScreen
            self.push_screen(PlaceScreen(o["page"], o.get("arg", ""), o.get("tab", ""),
                                         o.get("cursor", ""), o.get("anchor", "")))

    def copy_text(self, text):
        """To the clipboard: the terminal's own (OSC 52), where it has one."""
        copy = getattr(self, "copy_to_clipboard", None)
        if copy is not None:
            try:
                copy(text)
            except Exception as e:  # noqa: BLE001 — a terminal without it: said below
                log.debug("clipboard: %s", e)
        self.notify(_("web_copied") + ": " + text)

    def put_in_command_line(self, text):
        """→ False: the screen on top has no such line (a place, a picture)."""
        if not self.screen.query("#cmd"):
            return False
        cmd = _cmd_show(self.screen)
        cmd.value = text
        cmd.cursor_position = len(text)
        return True

    def read_up_to(self, sid):
        """This post and everything older in the lane: read (⋯ → read up to here)."""
        from ..common.lane import read_up_to
        if not self.lane:
            return
        # the one rule: by time, a boost where it was boosted (it went by place and by
        # the item's id, so a boost's post never matched)
        self.core.mark_read(read_up_to([e for _i, e in self.core.entries(self.lane)], sid))
        self.refresh_lane()

    def post_reply(self, st, _where=None):
        alias = self.core.short_ids([st]).get(real(st).id)
        if not self.put_in_command_line(f"#{alias} " if alias else ""):
            self.host.compose(reply_to=st)

    def post_fav(self, st, where=None):
        self.later(self.core.like(st), ok=lambda _s: (where or self).status_changed(_s))

    def post_dislike(self, st, where=None):
        """z: Friendica's thumb down, a toggle like the star (View.can_dislike decides)."""
        if not self.core.can_dislike(st):
            return
        call = self.core.undislike if real(st).disliked else self.core.dislike
        self.later(call(st), ok=lambda _s: (where or self).status_changed(_s))

    def post_boost(self, st, where=None):
        if real(st).visibility in ("public", "unlisted"):
            self.later(self.core.share(st), ok=lambda _s: (where or self).status_changed(_s))

    def post_bookmark(self, st, where=None):
        self.later(self.core.bookmark(st), ok=lambda _s: (where or self).status_changed(_s))

    def menu_ctx(self, in_thread=False):
        from ..common import actions
        core = self.core
        me = core.me
        return actions.Ctx(cfg=core.cfg, me_id=me.id if me else None, supports=core.supports,
                           subscribed=core.subscribed, thread_quiet=core.thread_quiet,
                           lists=True, long_form=bool(core.cfg["feed"].get("long_form", True)),
                           translate=bool(getattr(core.caps, "translation", False)),
                           translates=getattr(core, "translation_languages", None),
                           quote_reply=True, in_thread=in_thread,
                           can_dislike=core.can_dislike,
                           # all accounts in one: ★ ♻ ↩ from another of them (ui.act_as)
                           act_as=actions.act_as_of(core, core.cfg))

    @staticmethod
    def menu_rows(items):
        """common/actions Items as a MenuScreen's rows: [(label, item)], "-" between
        groups; "…" — it asks more, "▸" — a submenu (Author, Thread, More)."""
        out = []
        for it in items:
            if it.kind == "separator":
                if out and out[-1] != "-":
                    out.append("-")
            else:
                mark = " ▸" if it.kind == "submenu" else " …" if it.kind in (
                    "lists", "long_form", "translate", "act_as") else ""
                out.append((it.label + mark, it))
        while out and out[-1] == "-":
            out.pop()
        return out

    def post_menu_items(self, st, in_thread=False):
        """A post's ⋯ menu, the windows' own (common/actions.py): [(label, item)] — with
        ui.menu_groups its submenus too (Author ▸, Thread ▸, More ▸), as the windows, the
        page and the phone have them: the terminal's was one long list (23.11)."""
        from ..common import actions
        core = self.core
        short = core.short_ids([st]).get(real(st).id)
        unread = st.id in core.unread([st])
        out = self.menu_rows(actions.menu(st, self.menu_ctx(in_thread), short, unread,
                                          nested=True))
        if real(st).poll is not None:  # the windows vote on the card; here: its screen
            from types import SimpleNamespace
            out.insert(0, ("📊 " + _("poll_vote") + " …  (u)", SimpleNamespace(kind="poll")))
        return out

    def post_menu(self, st, where=None):
        from .screens import MenuScreen
        items = self.post_menu_items(st, isinstance(where, ThreadScreen))
        via = self.core.via(st) if hasattr(self.core, "via") else ""
        title = "⋯ " + "@" + real(st).author.handle
        if via:  # every account in one window: which one acts on it
            items = [(it[0], it[1], _("via_tip", acct=via)) if it != "-" else it
                     for it in items]

        def chosen(it):
            if it is not None:
                if getattr(it, "kind", "") == "poll":
                    from .more import PollScreen
                    self.push_screen(PollScreen(st, where or self))
                    return
                self.do_menu_item(st, it)
        self.push_screen(MenuScreen(title, items), chosen)

    def do_menu_item(self, st, it):
        """One item of a post's ⋯ menu, as the windows do it."""
        if it.kind == "link":
            self.links.open(it.url)
        elif it.kind == "open":
            self.host.open_url(it.url)
        elif it.kind == "copy":
            self.copy_text(it.text)
        elif it.kind == "lists":
            self.host.open_lists(it.data)
        elif it.kind in ("long_form", "translate"):
            self.open_thing({"page": it.kind, "arg": real(st).id})
        elif it.kind == "submenu":  # Author ▸, Thread ▸, More ▸: a menu of its own
            from .screens import MenuScreen
            self.push_screen(MenuScreen(it.label, self.menu_rows(it.data)),
                             lambda sub: sub is not None and self.do_menu_item(st, sub))
        elif it.kind == "act_as":  # a choice of its own: which account, which action
            from .screens import MenuScreen
            picks = [(label, (entry, tag, action)) for label, entry, tag, action in it.data]
            self.push_screen(MenuScreen(it.label, picks),
                             lambda pick: pick and self.act_as(*pick))
        elif it.kind == "quote_reply":
            from ...model.text import quote_lines, without_quote_fallback
            # the words, as the windows quote them: not the post's HTML
            self.host.compose(reply_to=st, text=quote_lines(
                html_to_text(without_quote_fallback(real(st).text)),
                self.core.cfg["post"].get("quote_prefix", "> "), strip_mentions=True))

    def act_as(self, st, tag, action):
        """★ / ♻ / ↩ from another account of the window (all in one): the post found on
        that account's server, the action done there; a reply opens the editor on it
        (common/window.act_as, every interface's)."""
        from ..common import window as flows
        flows.act_as(self.core, st, tag, action, self.later,
                     lambda text, _s: self.notify(text),
                     lambda got: self.host.compose(reply_to=got))

    def send_report(self, out):
        """Into debug.report_repo too, if one is set (common/window.send_report, every
        interface's)."""
        from ..common import window as flows
        flows.send_report(self.core, out, self.later,
                          lambda text, s: self.notify(
                              text, **({"timeout": s} if s else {}),
                              **({"severity": "error"} if s >= 30 else {})))

    def main_menu_items(self):
        """The ≡ menu: writing, the places (common/places.py), help, debug, quit."""
        from ..common.places import Places
        places = [(t + " …", ("place", n)) for n, t in Places(self.core).menu()
                  if n not in ("help", "news", "about", "issue", "federation", "log")]
        return ([("✎ " + _("write"), ("do", "editor")),
                 (_("my_profile"), ("do", "my_profile")),
                 (_("refresh"), ("do", "refresh")),
                 (_("tui_all_read"), ("do", "all_read")), "-"]
                + places + ["-",
                            (backup.title(), ("do", "backup"), _("backup_menu_tip")), "-",
                            (_("help_title") + " …", ("place", "help")),
                            (_("help_news") + " …", ("place", "news")),
                            (_("about") + " …", ("place", "about")),
                            (_("debug_menu") + " …", ("do", "debug")), "-",
                            (_("quit"), ("do", "quit"))])

    def action_main_menu(self):
        from .screens import MenuScreen

        def chosen(v):
            if v is None:
                return
            kind, what = v
            if kind == "place":
                self.open_thing({"page": what})
            else:
                self.call_next(self.menu_do, what)
        self.push_screen(MenuScreen("≡ fedtail", self.main_menu_items()), chosen)

    async def menu_do(self, what):
        from ... import diag
        if what == "editor":
            self.host.compose()
        elif what == "my_profile" and self.core.me:
            self.push_screen(ProfileScreen(self.core.me.id))
        elif what == "refresh":
            self.action_refresh()
        elif what == "all_read":
            self.action_all_read()
        elif what == "backup":  # the lists into a folder, in the background
            self.notify(_("backup_started"))
            self.later(self.core.backup_start(),
                       lambda got: self.notify(backup.message(got), timeout=30,
                                               **({} if got.get("ok") else
                                                  {"severity": "error"})))
        elif what == "bug_report":
            try:
                out = diag.full_snapshot(self.core.paths, self.core.cfg)
                self.notify(_("debug_report_done", path=str(out)), timeout=20)
                self.send_report(out)
            except OSError as e:
                self.show_error(e)
        elif what == "test_sound" and self.sounds is not None:
            self.notify(self.sounds.test())
        elif what == "debug":
            self.debug_menu()
        elif what == "quit":
            self.exit()

    # ---- ≡ → Debugging: the windows' debug menu, memory and all ----------------------------
    def corner_words(self):
        """How the terminal draws it: the windows' debug corner (common/corner.py)."""
        from textual import __version__ as textual_version

        from ..common import corner
        return corner.text(self.theme or "textual", f"Textual {textual_version}", "",
                           "", termcaps.detect().name, 0)

    def debug_menu(self):
        from .screens import MenuScreen
        # debugging, all of it in one place, as the windows': the full snapshot does what
        # eight items did (stacks, census, trim, tracing, memory, folders: diag.full_snapshot)
        items = [(_("debug_report"), ("bug_report", None)),
                 (_("debug_log_title") + " …", ("place", "log")),
                 (_("debug_federation") + " …", ("place", "federation")),
                 (_("debug_notify"), ("notify", None)),
                 (_("debug_sound"), ("test_sound", None)), "-",
                 (_("issue_menu") + " …", ("place", "issue")), "-",
                 (self.corner_words(), ("corner", None), _("debug_corner_tip"))]
        if not self.core.cfg["ui"].get("merge"):  # the config decides then (as Qt greys it)
            items.append((("☑ " if self.merged() else "☐ ") + _("accounts_merge"),
                          ("merge", None), _("accounts_merge_tip")))

        def chosen(v):
            if v is None:
                return
            if v[0] == "place":
                self.open_thing({"page": v[1]})
            elif v[0] in ("bug_report", "test_sound"):
                self.call_next(self.menu_do, v[0])
            else:
                self.call_next(self.debug_do, v[0])
        self.push_screen(MenuScreen(_("debug_menu"), items), chosen)

    def merged(self):
        primary = getattr(self.core, "primary", self.core)
        return bool(self.core.cfg["ui"].get("merge") or primary.get_state("merge"))

    async def debug_do(self, what):
        if what == "notify":
            self.notify(self.notifier.test())
        elif what == "merge":
            primary = getattr(self.core, "primary", self.core)
            primary.set_state("merge", [] if self.merged() else ["all"])
            self.notify(("☑ " if self.merged() else "☐ ") + _("accounts_merge") + " — " +
                        _("settings_restart_tip"), timeout=10)
        else:  # the corner: copied, for a bug report
            self.copy_text(self.corner_words())

    def open_file(self, path):
        """The config in $VISUAL / $EDITOR, the terminal handed over and back; without
        one — its path, copied."""
        editor = os.environ.get("VISUAL") or os.environ.get("EDITOR")
        if editor and self.run_outside(editor.split() + [str(path)]):
            return
        self.copy_text(str(path))

    def save_media(self, m):
        """A picture's (or a video's) original into ui.save_dir, as the windows' "Save"."""
        from ...core import saving
        url = m.url or m.remote_url or m.preview
        if not url:
            return
        self.notify(_("saving"))

        def write(data):
            folder = saving.save_dir(self.core.cfg)
            folder.mkdir(parents=True, exist_ok=True)
            path = saving.free_path(folder, saving.file_name(url, ""))
            path.write_bytes(data)
            return path

        def done(f):
            try:
                path = write(f.result())
            except Exception as e:  # noqa: BLE001 — said, nothing left half written
                self.in_ui(self.show_error, _("save_failed", err=e))
                return
            self.in_ui(self.notify, _("saved_to", path=str(path)))
        self.core.media_bytes(url, elsewhere=m.remote_url).add_done_callback(done)

    def action_search(self):
        self.open_thing({"page": "search"})

    # ---- Ctrl+F: find in the lane (the windows' rule: every word, text, names, #id) -----
    def action_find(self):
        f = getattr(self, "_found", None)
        if f and f["hits"] and f["lane"] == self.lane:
            self._find_step()
            return
        from .screens import AskScreen

        def got(q):
            if q is not None:
                self.find(q)
        keys = "\n".join([f"Ctrl+F — {_('find_next')}", f"N — {_('find_prev')}",
                          f"D — {_('find_deeper')}: {_('find_deeper_tip')}",
                          f"E — {_('find_everywhere')}: {_('find_everywhere_tip')}",
                          f"Esc — {_('find_close')}"])
        self.push_screen(AskScreen(_("find_next"), _("find_placeholder") + "\n\n" + keys),
                         got)

    def find(self, query):
        from ...model.text import haystack, matches
        from ..common.find import count_text
        # the whole lane, not only the rows built (the window goes to the hit)
        short = self.core.short_ids([e for _k, e, _m in self._rows if e is not None])
        hits = [i for i, (_k, e, _m) in enumerate(self._rows) if e is not None and
                matches(query, haystack(e, short.get(real(e).id)))]
        self._found = {"lane": self.lane, "hits": hits, "at": -1, "query": query}
        if not hits:  # the query kept: D looks further back, E everywhere
            self.notify(count_text(query, -1, 0)[0] + f" · D — {_('find_deeper')}, "
                        f"E — {_('find_everywhere')}", severity="warning")
            return
        self._find_step()

    def action_find_prev(self):
        """N: the match before (find_prev)."""
        f = getattr(self, "_found", None)
        if f and f["hits"] and f["lane"] == self.lane:
            self._find_step(-1)

    def action_find_deeper(self):
        """D: past what the lane shows — everything stored for it; the lane grows down to
        an older match (find_deeper_tip)."""
        f = getattr(self, "_found", None)
        if not f or not self.lane:
            return
        query = f["query"]
        lane = self.lane
        self.notify(_("find_searching"))

        def done(res):
            if self.lane != lane:  # another lane by now: not searched with these words
                return
            if not res.get("more"):
                self.notify(_("find_archive_none") if not res.get("total") else
                            _("find_count", i=f["at"] + 1, n=len(f["hits"])))
                return
            self.call_next(self._refound, query)
        self.later(self.core.deep_find(self.lane, query), ok=done)

    async def _refound(self, query):
        await self.refresh_posts()
        self.find(query)

    def action_find_everywhere(self):
        """E: everything stored, in every lane at once (find_everywhere_tip): a menu of
        the matches; the one chosen opens in its lane."""
        f = getattr(self, "_found", None)
        query = f["query"] if f else ""
        if not query:
            self.action_find()
            return
        self.notify(_("find_searching"))
        self.later(self.core.find_everywhere(query), ok=lambda hits: self._everywhere(
            query, hits))

    def _everywhere(self, query, hits):
        from ..common.find import count_text
        from .screens import MenuScreen
        names = set(self._lane_names())
        hits = [h for h in hits or () if h["lane"] in names]
        if not hits:
            self.notify(count_text(query, -1, 0, everywhere=True)[0], severity="warning")
            return
        items = []
        for h in hits[:60]:
            st = self.core.by_id(h["status_id"])
            words = snippet(st, 50) if st is not None else h["status_id"]
            items.append((f"{self.core.lane_title(h['lane'])}: "
                          + words, h))

        def chosen(h):
            if h is not None:
                self.call_next(self._go_hit, h)
        self.push_screen(MenuScreen(_("find_everywhere") + f" · {len(hits)}", items), chosen)

    async def _go_hit(self, h):
        self.core.reveal_in_lane(h["lane"], h["index"])
        await self.select_lane(h["lane"])
        for i, (_k, e, _m) in enumerate(self._rows):
            if e is not None and h["status_id"] in (e.id, real(e).id):
                await self._show_row(i)
                break

    def _find_step(self, step=1):
        f = self._found
        f["at"] = (f["at"] + step) % len(f["hits"])
        at = f["hits"][f["at"]]
        if self._lo <= at < self._hi:  # built: at once (the focus goes on from there)
            lv = self._main("#posts", ListView)
            lv.index = at - self._lo
            lv.focus()
        else:
            self.call_next(self._show_row, at)
        self.notify(_("find_count", i=f["at"] + 1, n=len(f["hits"])))

    # ---- actions -------------------------------------------------------------------
    def action_new(self):
        if not self.put_in_command_line(""):
            self.host.compose()

    def action_command(self):
        _cmd_show(self)

    def action_switch(self):
        if self.screen is not self.screen_stack[0]:  # a thread, a profile: Tab as usual
            complete = getattr(self.screen, "complete_by_tab", None)
            if complete is not None and complete():  # the editor: a #tag offered goes in
                return
            self.screen.focus_next()
            return
        lanes, posts = self.query_one("#lanes", ListView), self.query_one("#posts", ListView)
        (posts if lanes.has_focus else lanes).focus()

    def _lanes_focused(self):
        try:
            return self._main("#lanes", ListView).has_focus
        except Exception:  # noqa: BLE001 — not built yet
            return False

    def action_cursor_down(self):  # j / k move whichever list has the focus
        if self._lanes_focused():
            self._main("#lanes", ListView).action_cursor_down()
            return
        lv = self.query_one("#posts", ListView)
        oldest_first = self.core.cfg["feed"]["order"] == "oldest_first"
        if lv.children and lv.index == len(lv.children) - 1 and \
                self.screen is self.screen_stack[0] and self._hi < len(self._rows):
            self.call_next(self._grow, False)  # the window first, then the server
            return
        if not oldest_first and lv.children and lv.index == len(lv.children) - 1 and \
                self.screen is self.screen_stack[0]:
            self.call_next(self.action_older)  # newest first: older ones are below
            return
        super().action_cursor_down()

    def action_cursor_up(self):
        if self._lanes_focused():
            self._main("#lanes", ListView).action_cursor_up()
            return
        lv = self.query_one("#posts", ListView)
        if lv.children and lv.index == 0 and self.screen is self.screen_stack[0] and \
                self._lo > 0:
            self.call_next(self._grow, True)  # the window first, then the server
            return
        if self.core.cfg["feed"]["order"] == "oldest_first" and lv.children and \
                lv.index == 0 and self.screen is self.screen_stack[0]:
            self.call_next(self.action_older)  # oldest first: older ones are above
            return
        super().action_cursor_up()

    def action_to_lanes(self):
        self._main("#lanes", ListView).focus()

    def action_to_posts(self):
        lanes = self._main("#lanes", ListView)
        if lanes.has_focus and isinstance(lanes.highlighted_child, LaneItem) and \
                lanes.highlighted_child.lane != self.lane:
            self.call_next(self.select_lane, lanes.highlighted_child.lane)
        self._main("#posts", ListView).focus()

    async def action_lane_step(self, d):
        names = self._lane_names()
        if not names:
            return
        i = names.index(self.lane) if self.lane in names else -1
        await self.select_lane(names[(i + d) % len(names)])

    async def action_lane_number(self, n):
        names = self._lane_names()
        if 0 < n <= len(names):
            await self.select_lane(names[n - 1])

    def action_link(self, url):
        """A click on a link of an event's row: the windows' links (common/links.py)."""
        self.links.open(url)

    def action_answer(self, which):
        """a / d on an event's row waiting for my yes: its first request answered
        (0 — yes, 1 — no), as its buttons do."""
        item = self.current_item()
        if isinstance(item, EventItem) and item.parts.answers:
            self.links.open(item.parts.answers[0][which])

    def action_event_hide(self):
        """Delete on an event's row: its × (the row's events gone)."""
        item = self.current_item()
        if isinstance(item, EventItem):
            self.links.open(item.parts.hide)

    def action_escape(self):
        cmd = self.query_one("#cmd", Input)
        if cmd.has_focus:
            self.query_one("#posts", ListView).focus()
            _cmd_hide(self, cmd)
        elif getattr(self, "_found", None):  # Esc closes the find (find_close)
            self._found = None
            self.notify(_("find_close"), timeout=2)

    def action_to_new(self):
        """J: to the first unread of the lane (to_new_tip) — of the whole lane, the
        window going there."""
        lv = self._main("#posts", ListView)
        built = {self._lo + i: it for i, it in enumerate(lv.children)}
        entries = [e for _k, e, _m in self._rows if e is not None]
        unread = self.core.unread(entries) if entries else set()
        order = list(range(len(self._rows)))
        if self.core.cfg["feed"]["order"] == "newest_first":
            order.reverse()  # the first new one is the oldest unread: the lowest
        for i in order:
            _k, e, _m = self._rows[i]
            it = built.get(i)
            if e is not None and e.id in unread or \
                    isinstance(it, EventItem) and it.unread:
                self.call_next(self._show_row, i)
                return
        self.notify(_("to_new_tip") + ": —")

    async def _older_ahead(self):
        if not self.lane or self.lane_model(self.lane).events_only():
            return
        fut = self.core.older_ahead(self.lane)
        if fut is None:
            return
        try:
            n = await asyncio.wrap_future(fut)
        except Exception as e:  # noqa: BLE001 — nobody asked: tried again on the way down
            log.info("older posts of %s: %s: %s", self.lane, type(e).__name__, e)
            return
        if n:
            await self.refresh_posts()

    async def action_older(self):
        """j past the last post: older ones from the server, or "nothing older"."""
        if not self.lane or self.lane_model(self.lane).events_only():
            return  # no posts: nothing older on a server
        if getattr(self, "_older_busy", False):
            return  # (j held at the last post: one page at a time)
        self._older_busy = True
        lane = self.lane
        try:
            n = await asyncio.wrap_future(self.core.load_older(lane))
        except Exception as e:  # noqa: BLE001 — no connection: said, j asks again
            self.show_error(_("load_failed", err=e))
            return
        finally:
            self._older_busy = False
        if self.lane != lane:
            return
        if not n:
            self.notify(_("no_older"))
        else:
            await self.refresh_posts()

    def _refreshed(self, result):
        from ..common import results
        self.notify(results.refresh_text(result), timeout=5)

    def action_refresh(self):
        self.core.refresh_by_hand()
        self.notify(_("refresh"))

    def action_all_read(self):
        if self.lane:
            self.core.mark_lane_read(self.lane)
            self.refresh_lane()


class LoginScreen(Screen, Ui):
    """No token yet: the server, then the code the browser shows (OAuth, as in the window)."""

    BINDINGS = named([Binding("escape", "app.quit", _("quit"))])

    def compose(self) -> ComposeResult:
        yield Static(_("tui_login_server"), id="ask")
        # what "Add an account…" was given, if it was an address
        yield Input(self.app.core.login_address_typed(), placeholder="example.social",
                    id="answer")
        yield Static(_("login_nostr_hint"), id="nostr-hint")
        signup = self.app.core.signup_url()
        if signup:  # an account is made on a server: where to find one
            yield Static(Text.assemble(_("login_no_account") + " ",
                                       (signup, f"link {signup}")), id="signup")
        if self.app.core.cfg["net"].get("proxy_at_login"):  # before the first request
            yield Static(_("login_proxy") + " " + _("login_proxy_tip"), id="proxy-ask")
            yield Input(str(self.app.core.cfg["net"].get("proxy") or ""),
                        placeholder="socks5h://127.0.0.1:1080", id="proxy")
        yield Static("", id="url")
        yield from footer(self.app.core.cfg)

    def on_mount(self):
        self.step = "server"
        self.query_one("#answer", Input).focus()

    def on_input_submitted(self, e: Input.Submitted):
        e.stop()
        if e.input.id == "proxy":  # Enter in the proxy line: on to the server's
            self.query_one("#answer", Input).focus()
            return
        value = e.value.strip()
        if not value:
            return
        if self.step == "server":
            proxy = self.query("#proxy")
            more = {"proxy": proxy.first(Input).value} if proxy else {}
            self.later(self.app.core.begin_login(value, **more), ok=self.got_url)
        else:
            self.later(self.app.core.finish_login(value), ok=self.done)

    def got_url(self, url):
        if not url:  # nothing to allow in a browser (Nostr): the login is done at once
            self.later(self.app.core.finish_login(self.app.core.NO_CODE), ok=self.done)
            return
        self.step = "code"
        self.query_one("#ask", Static).update(_("tui_login_code"))
        self.query_one("#url", Static).update(url)
        field = self.query_one("#answer", Input)
        field.value = ""
        field.placeholder = _("tui_code")
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001 — no browser here: the link is on the screen
            pass

    def done(self, _me):
        self.app.pop_screen()
        self.app.begin()


def _screens():
    """Every screen with keys of its own, for the keymap (tui/keymap.py)."""
    from . import more, screens
    return (FedtailApp, PostList, ThreadScreen, ProfileScreen, PictureScreen, LoginScreen,
            screens.ConfirmScreen, screens.AskScreen, screens.MenuScreen,
            screens.ChooseScreen, screens.PlaceScreen, screens.EmojiScreen,
            screens.ComposeScreen, more.PollScreen, more.PreviewScreen,
            more.TextFileScreen)


# every screen's bindings are named by their actions (keymap.named, at each BINDINGS):
# [keys] and tui.keys reach them (set in on_mount)
SCREENS = _screens()
