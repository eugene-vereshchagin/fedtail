"""What common/links.py and common/profile.py ask of a window, the terminal's way: a
question is a ConfirmScreen, a line to type an AskScreen, the editor a ComposeScreen,
a place (history, report, who liked, quotes, whom someone follows, my profile, a
list's people) a PlaceScreen; a thread and a profile their screens; a link to the
outside the browser (the web only). So a ⋯ menu item, a profile's button or a link in
a post does in the terminal just what it does in the windows and on the web page."""

from __future__ import annotations

import logging
import webbrowser

from ...i18n import _
from ...model import Account, real
from ..richtext import openable

log = logging.getLogger(__name__)


class TuiHost:
    """The host for one FedtailApp (app: its screens, `later`, `notify`)."""

    def __init__(self, app):
        self.app = app

    @property
    def view(self):
        return self.app.core

    # ---- doing and telling -------------------------------------------------------------
    def call(self, fut, ok=None, fail=None):
        def done(result):
            if ok is not None:
                ok(result)
            self.app.refresh_lane()
        return self.app.later(fut, ok=done, fail=fail or self.error)

    def status(self, text):
        self.app.notify(str(text))

    def error(self, text):
        self.app.show_error(text)

    def confirm(self, title, text, then):
        from .screens import ConfirmScreen
        self.app.push_screen(ConfirmScreen(title, text), lambda yes: yes and then())

    def ask_text(self, title, question, then, text="", allow_empty=False):
        from .screens import AskScreen

        def got(answer):
            if answer is not None and (answer.strip() or allow_empty):
                then(answer)
        self.app.push_screen(AskScreen(title, question, text, allow_empty), got)

    def choose(self, title, text, options, done, check=None):
        """One of a few answers, and maybe a box to tick (common/timed.py)."""
        from .screens import ChooseScreen

        def got(answer):
            if answer is not None:
                done(*answer)
        self.app.push_screen(ChooseScreen(title, text, options, check), got)

    # ---- places --------------------------------------------------------------------------
    def play_link(self, m):
        """A link to a video or sound file (common/links.py): mpv, as an attachment."""
        self.app.play(m)

    def show_text_file(self, url):
        """A text file attached to a post (common/links "textfile"): read here."""
        from ...model import Media, Ref
        from ...model.text import attachment_name
        from .more import TextFileScreen
        screen = TextFileScreen(attachment_name(Media(ref=Ref("file", "", url), url=url)), url)
        self.app.push_screen(screen)
        self.app.later(self.view.attachment_text(url), ok=screen.fill,
                       fail=lambda e: screen.failed(str(e)))
        return screen

    def open_url(self, url):
        if url and openable(url):  # the web only: never a file or a share from a post
            webbrowser.open(url)
        elif url:
            self.app.notify(_("link_refused"))

    def open_thread(self, sid, at="post"):
        self.app.push_screen(self.app.thread_screen(sid, at))

    def go_to_comment(self, sid):
        """"In reply to /12": the cursor there, in the thread on screen; False — not there."""
        go = getattr(self.app.screen, "go_to", None)
        try:
            return bool(go(sid)) if go is not None else False
        except Exception:  # noqa: BLE001 — a screen without its list: the thread opens
            return False

    def open_account(self, acc_id):
        self.app.push_screen(self.app.profile_screen(acc_id))

    def _place(self, name, arg="", tab=""):
        from .screens import PlaceScreen
        self.app.push_screen(PlaceScreen(name, arg, tab))

    open_place = _place  # a fedtail:place/<name> link (common/links.py)

    def open_tag(self, tag):
        self._place("tag", tag)

    def show_history(self, post):
        self._place("history", real(post).id)

    def report(self, post):
        self._place("report", post.id)

    def open_reactions(self, post, kind):
        self._place("reactions", post.id, kind)

    def open_quotes(self, post):
        self._place("quotes", post.id)

    def open_link_posts(self, url):
        """Who else shared this link: the "link" place (common/places.py)."""
        self._place("link", url)

    def open_people(self, acc, which):
        self._place("people", acc.id, which)

    def edit_profile(self):
        self._place("profile_edit")

    def open_lists(self, acc):
        self._place("list_of", acc.id)

    def resolve_link(self, url):
        """A fediverse address: what my server finds there, else the browser."""
        def found(what):
            if isinstance(what, Account):
                self.open_account(what.id)
            elif what is not None:
                self.open_thread(what.id)
            else:
                self.status(_("resolve_browser"))
                self.open_url(url)
        self.status(_("resolving", url=url))
        self.app.later(self.view.resolve(url), ok=found, fail=lambda _e: self.open_url(url))

    def copy_handle(self, handle):
        self.app.copy_text("@" + handle.lstrip("@"))
        self.status(_("handle_copied", handle="@" + handle.lstrip("@")))

    def put_alias(self, alias):
        self.app.put_in_command_line(f"#{alias} ")

    def read_up_to(self, sid):
        """This post and everything older in the lane on screen: read."""
        self.app.read_up_to(sid)

    # ---- the editor ------------------------------------------------------------------
    def compose(self, reply_to=None, invite=False, edit=None, quote=None, text=None,
                draft=False):
        """draft: the text is the draft kept under "new" (Drafts → Open), not words to
        begin a post with — those set aside what is kept there."""
        from .screens import ComposeScreen
        if edit is not None:  # the text as typed, from the server
            def got(src):
                body, cw = src
                self.app.push_screen(ComposeScreen(edit=edit, text=body, warning=cw,
                                                   visibility=real(edit).visibility))
            self.app.later(self.view.source(edit), ok=got)
            return
        if text and not (draft or invite or reply_to or quote):
            self._make_room()
        self.app.push_screen(ComposeScreen(reply_to=reply_to, invite=invite, quote=quote,
                                           text=text))

    def _make_room(self):
        if self.view.set_aside("new"):
            self.status(_("draft_shelved"))

    def write_to(self, account):
        """A private message to them (a profile's button): "@them ", direct."""
        from .screens import ComposeScreen
        self._make_room()
        self.app.push_screen(ComposeScreen(text="@" + account.handle + " ",
                                           visibility="direct"))

    def redrafted(self, d):
        from ..common.compose import redraft_kept
        from .screens import ComposeScreen
        parent = self.view.by_id(d.reply_to) if d.reply_to else None
        redraft_kept(self.view, d, parent)
        self.app.push_screen(ComposeScreen(reply_to=parent))
        if d.media:
            self.status(_("redraft_media", n=d.media))
