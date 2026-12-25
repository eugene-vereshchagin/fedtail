"""The input line at the bottom of the messages window (``ui.layout = "split"``), as in
QIP or the Mail.ru Agent: always there, under whatever tab is in front. In a thread's
tab it answers the thread (its newest post — a private talk stays private); in a lane's
tab it writes a new post. Small buttons around it: who sees it, a content warning, and
⤢ — the same words in the full Compose window (pictures, polls, language, drafts,
schedule)."""

import logging

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...core import keys
from ...i18n import _
from ...model import VISIBILITIES, Scheduled
from ..common import chrome, split
from ..common import compose as rules
from ..common.actions import vis_picture
from ..richtext import plain_tip
from .card import VIS_KEY
from .gone import drop

log = logging.getLogger(__name__)

FACE = 64  # a face beside the messages, as in QIP: as tall as the input line
BAR_FACE = 36  # the author's, in the one-line bar over a lane
AGENT_FACE = 88  # the Agent's, in the column beside the posts


class InputDock(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setObjectName("inputDock")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.target = None      # the Post answered, None: a new post
        self._prefill = ""      # the mentions put in for it (still untouched: replaced)
        self._about = _("dock_new")  # what it says it will do, above the line
        # (before the text is made: its first change already says who will see it)
        self.visibility = self._vis_first = win.ctx.view.reply_visibility(None)
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 4, 6, 6)
        v.setSpacing(4)
        bar = QHBoxLayout()
        bar.setSpacing(2)
        self.vis_btn = self._mini("", _("web_visibility"))
        self.vis_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.vis_btn)
        for vis in VISIBILITIES:
            menu.addAction(_('vis_' + VIS_KEY.get(vis, vis)),
                           lambda x=vis: self.set_visibility(x))
        self.vis_btn.setMenu(menu)
        bar.addWidget(self.vis_btn)
        self.cw_btn = self._mini("CW", _("dock_cw"))
        self.cw_btn.setCheckable(True)
        self.cw_btn.toggled.connect(self._cw_toggled)
        bar.addWidget(self.cw_btn)
        self.attach_btn = self._mini(_("dock_attach_word"), _("dock_attach"))
        self.attach_btn.clicked.connect(self._attach)
        bar.addWidget(self.attach_btn)
        self.media = []         # [(path, description)] going with the next post
        self.lang_btn = self._mini("", _("dock_language"))
        self.lang_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.lang_btn.setMenu(QMenu(self.lang_btn))
        self.lang_btn.menu().aboutToShow.connect(self._fill_languages)
        self.language = None    # None: post.language
        bar.addWidget(self.lang_btn)
        # ⋯: what the full editor has and the line has no room for (common/split.py
        # line_more — the GTK line's own list too): the emoji picker, "From", sensitive
        # here; a poll, later, drafts, a preview, the files' words in the editor, opened
        # with what the line holds
        self.more_btn = self._mini("⋯", _("dock_more"))
        self.more_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more_btn.setMenu(QMenu(self.more_btn))
        self.more_btn.menu().aboutToShow.connect(self._fill_more)
        bar.addWidget(self.more_btn)
        self.sensitive = False  # the files are marked sensitive
        self.account = None     # "From" (all accounts in one window); None: as it starts
        self.core = win.ctx.view  # (the spell checker asks its host for this)
        self.about = QLabel()
        self.about.setObjectName("muted")
        bar.addWidget(self.about, 1)
        self.count = QLabel()
        self.count.setObjectName("muted")
        bar.addWidget(self.count)
        v.addLayout(bar)
        self.cw = QLineEdit()
        self.cw.setPlaceholderText(_("dock_cw"))
        self.cw.hide()
        v.addWidget(self.cw)
        row = QHBoxLayout()
        self.text = QPlainTextEdit()
        self.text.setObjectName("dockText")
        self.text.setMinimumHeight(FACE)
        self.text.textChanged.connect(self._count)
        self.text.installEventFilter(self)
        # a picture dropped or pasted: an attachment — the text field took its address
        # as text, "file:///…", and nothing was attached (21.11)
        self.text.viewport().installEventFilter(self)
        # #tags, @names, :emoji: as in the Compose window (installed after this filter,
        # so it sees the keys first: Enter picks from its list, doesn't send)
        from .complete import Completer
        self.completion = Completer(self, self.text, win.ctx.view, win.bridge)
        # B I S code link quote list (post.format_bar), as in the Compose window: shown
        # once the server is known to take Markdown (dress, after the connection)
        from .markup import bar as format_bar
        from .markup import put
        self.format_bar = format_bar(self.text, win.cfg, True, shortcuts=False)
        text_box = QVBoxLayout()
        text_box.setContentsMargins(0, 0, 0, 0)
        put(text_box, self.text, self.format_bar)
        row.addLayout(text_box, 1)
        # whom I write to, as in QIP: their face beside the line (mine isn't needed)
        from .card import ClickLabel
        self.face = ClickLabel()
        self.face.setFixedSize(FACE, FACE)
        self.face.setCursor(Qt.CursorShape.PointingHandCursor)
        self.face.clicked.connect(lambda: self._to is not None and
                                  self.win.open_account(self._to.id))
        self.face.hide()
        self._to = self._face_url = None
        HoverCard(win, self.face, lambda: self._to)
        # a column on the right: the face in its middle, Send at its foot
        side = QVBoxLayout()
        side.setSpacing(4)
        side.addStretch(1)
        side.addWidget(self.face, 0, Qt.AlignmentFlag.AlignHCenter)
        side.addStretch(1)
        self.send_btn = QPushButton(_("dock_send"))
        self.send_btn.setObjectName("compose")
        self.send_btn.setToolTip(_("dock_send") + keys.hint(win.cfg, "send"))
        self.send_btn.clicked.connect(self.send)
        side.addWidget(self.send_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        row.addLayout(side)
        v.addLayout(row)
        self.dress()
        self._count()
        if split.line_warning_shown(win.cfg):  # post.cw_field: its field from the start
            self.cw_btn.setChecked(True)
        # post.drafts_autosave: what is typed here is kept a moment after the last key,
        # as the editor keeps its own (common/split.line_keep) — and found again
        self._draft_key = None
        self._keeper = QTimer(self, singleShot=True, interval=rules.autosave_ms(win.cfg))
        self._keeper.timeout.connect(self.keep_draft)
        self.text.textChanged.connect(self._keeper.start)
        self._restore_draft(None)  # a new post's words from last time
        # spelling, as in the Compose window (post.spellcheck), in the post's language —
        # made last: its marks are a change of the text, counted as one
        from .spellcheck import Spell
        self.spell = Spell(self, self.text)

    def dress(self):
        """Pictures on the buttons, or words (ui.additional_icons); again after a theme."""
        from . import icons
        t = self.win.theme
        icons.dress(self.cw_btn, "warning", t, glyph="CW")
        n = f" {len(self.media)}" if self.media else ""
        icons.dress(self.attach_btn, "attach", t, words=n.strip(),
                    glyph=_("dock_attach_word") + n)
        self.lang_btn.setText((self.language or _("dock_lang_default")) + " ▾")
        icons.dress(self.send_btn, "send", t, words=_("dock_send"))
        now = split.line_visibility(self.win.ctx.view, self._vis_first, self.visibility,
                                    self.target, self.text.toPlainText())
        if now != self.visibility:  # the server has said what its default is
            self.visibility = self._vis_first = now
        self._show_visibility()
        if self.format_bar is not None:
            self.format_bar.setVisible(self._formatting())

    def _formatting(self):
        """Are the formatting buttons (and their keys) here now: post.format_bar, and a
        server that takes Markdown (known after the connection, or from the last one)."""
        from ..common import markup
        return self.format_bar is not None and markup.shown(self.win.cfg,
                                                            self.win.core.markdown)

    def _attach(self):
        """Pictures or a video for the next post; again: what was chosen goes."""
        from PySide6.QtWidgets import QFileDialog
        if self.media:
            self.media = []
        else:
            paths, _f = QFileDialog.getOpenFileNames(self, _("dock_attach"))
            self.media = [(p, "") for p in paths[:4]]
        self.attach_btn.setToolTip("\n".join(p for p, _d in self.media) or _("dock_attach"))
        self.dress()

    def _fill_languages(self):
        m = self.lang_btn.menu()
        m.clear()
        m.addAction(_("dock_lang_default"), lambda: self._set_language(None))
        for code in self.win.cfg["post"].get("languages") or ("ru", "en"):
            m.addAction(code, lambda c=code: self._set_language(c))

    def _set_language(self, code):
        self.language = code
        self.spell.repick()
        self.dress()

    def _language(self):
        """The post's language as chosen here ("" — post.language): the spell checker's."""
        return self.language or ""

    # ---- ⋯: the rest of the editor ----------------------------------------------------
    def more(self):
        """The ⋯ menu's items now (common/split.line_more)."""
        return split.line_more(self.win.ctx.view, self.win.cfg, self.target,
                               len(self.media), self.sensitive, self.account)

    def _fill_more(self):
        m = self.more_btn.menu()
        m.clear()
        for it in self.more():
            if it.kind == "choice":
                sub = m.addMenu(it.label)
                for key, label in it.choices:
                    a = sub.addAction(label, lambda k=key: self.do_more("from", k))
                    a.setCheckable(True)
                    a.setChecked(key == it.on)
            else:
                a = m.addAction(it.label, lambda k=it.key: self.do_more(k))
                if it.kind == "check":
                    a.setCheckable(True)
                    a.setChecked(bool(it.on))

    def do_more(self, key, value=None):
        """One item of ⋯ done: here (emoji, From, sensitive), or in the full editor."""
        if key == "emoji":
            from .emoji import EmojiPicker
            self.emoji_picker = EmojiPicker(self, self.win, self._put_emoji)
            self.emoji_picker.show()
        elif key == "from":
            self.account = value
        elif key == "sensitive":
            self.sensitive = not self.sensitive
        else:
            self.to_editor(key)

    def _put_emoji(self, s):
        self.text.insertPlainText(s)
        self.text.setFocus()

    def to_editor(self, tool="editor"):
        """The full Compose window with what the line holds — its text, warning,
        visibility, language, files — and the tool asked for at once: a poll, "Later",
        the preview, the first file's words; "drafts" — the Drafts place. The line is
        cleared: the words are in the editor now. → the editor."""
        if tool == "drafts":
            self.win.open_place("drafts")
            return None
        from .compose import Compose
        text = self.text.toPlainText()
        # the words go to the editor, which keeps its own draft: the line's goes first
        self._keeper.stop()
        self._draft_key = split.line_keep(self.win.ctx.view, self.target, False)
        if text.strip() and text.strip() != self._prefill.strip():
            self.win.make_room(rules.draft_key(self.win.ctx.view, self.target), line=False)
        dlg = Compose(self.win, reply_to=self.target,
                      attach=[p for p, _d in self.media], text=text)
        if text.strip() and text.strip() != self._prefill.strip():
            dlg.text.setPlainText(text)  # (over what a kept draft of this reply held)
        vis = split.editor_visibility(
            self.win.ctx.view, self.target, self.visibility,
            bool(text.strip()) and text.strip() != self._prefill.strip(),
            dlg.text.toPlainText(), self._prefill)
        if self.cw_btn.isChecked() and self.cw.text().strip():
            dlg.cw_btn.setChecked(True)
            dlg.cw.setText(self.cw.text())
        i = dlg.vis.findData(vis)
        if vis and i >= 0:
            dlg.vis.setCurrentIndex(i)
        if self.language:
            dlg.set_language(self.language)
        if self.sensitive and self.media:
            dlg.sensitive_btn.setChecked(True)
        if self.account is not None and dlg.from_box is not None:
            dlg.from_box.setCurrentIndex(max(0, dlg.from_box.findData(self.account)))
        dlg.show()
        if text.strip() and text.strip() != self._prefill.strip():
            dlg.initial = None  # the reader's words, not a start of the editor's own:
            dlg.save_draft()    # closed at once, they are kept
        self.editor = dlg  # (the one the line last handed its words to)
        self.media, self.sensitive = [], False
        self.text.clear()
        self._prefill = ""
        self.cw.clear()
        self.cw_btn.setChecked(split.line_warning_shown(self.win.cfg))
        self.dress()
        if tool == "poll":
            dlg.poll_btn.setChecked(True)
        elif tool == "schedule":
            dlg.ask_schedule()
        elif tool == "preview":
            dlg.preview()
        elif tool == "alt" and dlg.media.count():
            dlg.edit_description(dlg.media.item(0))
        return dlg

    def _mini(self, text, tip):
        b = QToolButton()
        b.setObjectName("menu")
        b.setText(text)
        b.setToolTip(tip)
        b.setAutoRaise(True)
        return b

    # ---- what it answers -------------------------------------------------------------
    def follow(self, widget):
        """The tab in front changed: a thread is answered, anything else — a new post."""
        from .feed import ThreadWidget
        post = None
        if isinstance(widget, ThreadWidget):
            # the post I came to the thread for; else its newest (not the last in the
            # tree, which may be an old branch)
            posts = getattr(widget, "posts", None) or []
            post = next((p for p in posts if p.id == widget.focus_id), None) or \
                (max(posts, key=lambda p: (p.created is not None, p.created or 0))
                 if posts else None)
        if self._typed():
            return  # words of mine on their way: they keep whom they answer
        if isinstance(widget, TalkWidget):
            self.write_to(widget.who, focus=False)  # a talk: privately to them
            return
        self.set_target(post)

    def _typed(self):
        return self.text.toPlainText().strip() != self._prefill.strip()

    def leave(self):
        """The window goes: the line's words are kept now, its timer with it."""
        if self._keeper.isActive():
            self._keeper.stop()
            self.keep_draft()

    def keep_draft(self):
        """The line's words kept as a draft (post.drafts_autosave), or its draft dropped
        once they are gone — never one the full editor wrote."""
        if self.command() is not None:
            return
        warning = self.cw.text().strip() if self.cw_btn.isChecked() else ""
        self._draft_key = split.line_keep(
            self.win.ctx.view, self.target, self._typed(), self.text.toPlainText(),
            warning, self.visibility, self.language)

    def _restore_draft(self, post):
        """The words the line left for this post last time (a crash, a restart)."""
        d = split.line_draft(self.win.ctx.view, post)
        if not d or not str(d.get("text") or "").strip():
            return
        self.text.setPlainText(d["text"])
        self.text.moveCursor(QTextCursor.MoveOperation.End)
        if d.get("cw"):
            self.cw_btn.setChecked(True)
            self.cw.setText(d["cw"])
        if d.get("circle_gone"):
            self.win.statusBar().showMessage(_("draft_circle_gone"), 6000)
        if d.get("visibility"):
            self.visibility = d["visibility"]
            self._show_visibility()
        if d.get("language"):
            self._set_language(d["language"])

    def reply_to(self, post):
        """Reply (the card's button, R): this post answered here, not in a window."""
        self.target = None
        self.set_target(post, fresh=not self._typed())
        self.text.setFocus()

    def _cursor_to(self, at):
        """The cursor in the prefill at a str index (None: the end): after a reply's
        mention, before the copy (post.reply_mentions = "cc")."""
        c = self.text.textCursor()
        if at is None:
            c.movePosition(QTextCursor.MoveOperation.End)
        else:
            from ..common import markup
            c.setPosition(markup.utf16(self._prefill, at))
        self.text.setTextCursor(c)

    def _put_by(self):
        """Words typed, and something else about to begin in the line: they are kept."""
        warning = self.cw.text().strip() if self.cw_btn.isChecked() else ""
        if getattr(self, "_sending", False) and self.text.toPlainText() == self._on_way:
            # being sent: the core has them under the draft's key; with no draft (autosave
            # off) they are kept till the post is out
            if not self._draft_key:
                self._put_while = split.line_put_by(
                    self.win.ctx.view, self.target, self._on_way, warning,
                    self.visibility)
        elif self._typed():
            self._keeper.stop()
            if split.line_put_by(self.win.ctx.view, self.target, self.text.toPlainText(),
                                 warning, self.visibility, self.language):
                self.win.statusBar().showMessage(_("draft_shelved"), 6000)
        self._draft_key = None

    def cw_clear(self):
        self.cw.clear()
        self.cw_btn.setChecked(split.line_warning_shown(self.win.cfg))

    def holds(self, key):
        """Has the line words of the reader's under this draft's key — not the ones on
        their way (the core has those)?"""
        if getattr(self, "_sending", False) and self.text.toPlainText() == self._on_way:
            return False
        return self._typed() and rules.draft_key(self.win.ctx.view, self.target) == key

    def make_room(self, key):
        """An editor takes the draft of this key: the line's words for the same post go to
        Drafts, the line starts clean (the same words in both would go out twice)."""
        if not self.holds(key):
            return
        self._put_by()
        post, self.target = self.target, None
        self.cw_clear()
        self.set_target(post, fresh=True, restore=False)

    def write_to(self, account, focus=True):
        """A private message to someone (a person in the roster): "@them ", direct."""
        self._put_by()
        self.target = None
        self.set_target(None, fresh=True, restore=False)
        start = split.private_start(account)
        self._prefill = start.prefill
        self.text.setPlainText(self._prefill)
        self.text.moveCursor(QTextCursor.MoveOperation.End)
        self.set_visibility(start.visibility)
        self.show_whom(start.whom)
        self._about = start.about
        self._say()
        if focus:
            self.text.setFocus()

    def start_with(self, text):
        """A new post beginning with these words ("Mention" on a profile)."""
        self._put_by()
        self.target = None
        self.set_target(None, fresh=True, restore=False)
        self.text.setPlainText(text)
        self.text.moveCursor(QTextCursor.MoveOperation.End)
        self.text.setFocus()

    def set_target(self, post, fresh=None, restore=True):
        if post is not None and self.target is not None and post.id == self.target.id:
            return
        # words of mine going on to another post: their draft goes with them — the one
        # kept for the post they were for would come back there as a second copy
        if getattr(self, "_draft_key", None) and (self._typed() if fresh is None
                                                  else not fresh):
            split.line_drop(self.win.ctx.view, self._draft_key)
            self._draft_key = None
        self.target = post
        view = self.win.ctx.view
        if fresh is None:
            fresh = not self._typed()
        start = split.reply_start(view, post)
        if fresh:  # nothing of mine yet: start anew
            self._prefill = start.prefill
            self.text.setPlainText(self._prefill)
            self._cursor_to(start.cursor)
            self.visibility = start.visibility
            self._show_visibility()
            if restore:  # (not for words put in from outside: a mention, a talk)
                self._restore_draft(post)
        else:  # my words go along: seen by no more than the post answered
            self.visibility = split.kept_visibility(view, post, self.visibility)
            self._show_visibility()
        self.show_whom(start.whom)
        self._about = start.about
        self._say()

    def show_whom(self, account):
        """The face beside the line: whom this goes to (None: nobody in particular) —
        or, as the Agent had it (shape.faces = "agent"), mine whoever it goes to."""
        me = self.win.ctx.view.me if self.win.core.me else None
        account = split.face(faces_mode(self.win), account, me)
        self._to = account
        self.face.setVisible(account is not None)
        self.face.setToolTip(plain_tip("@" + account.handle) if account else "")
        set_face(self.win, self.face, account.avatar_static if account else "", self,
                 "_face_url")

    def _say(self):
        """Above the line, in words: where this goes and who will see it — "in the
        thread: a reply to andy · seen by: followers"."""
        self.about.setText(split.about_line(
            self._about, rules.visibility_args(self.visibility)[0]))

    def set_visibility(self, vis):
        self.visibility, self._vis_first = vis, None  # (chosen: no default comes over it)
        self._say()
        self._show_visibility()

    def _show_visibility(self):
        from . import icons
        # a circle (a draft of GTK's line, which offers them) looks as "followers"
        vis = rules.visibility_args(self.visibility)[0]
        # the picture is "private" for followers-only (actions.vis_picture): with the
        # model's word the default visibility had no picture until another was picked
        icons.dress(self.vis_btn, vis_picture(vis), self.win.theme, words="▾",
                    glyph=_("vis_btn_" + VIS_KEY.get(vis, vis)) + " ▾")
        circle = dict(rules.circle_choices(self.win.ctx.view)).get(self.visibility)
        self.vis_btn.setToolTip(f"{_('web_visibility')}: "
                                f"{circle or _('vis_' + VIS_KEY.get(vis, vis))}")

    def _cw_toggled(self, on):
        self.cw.setVisible(on)
        if on:
            self.cw.setFocus()

    def command(self):
        """The text, when it is a Point-style command (ui.dock_commands): "#a3f",
        "#a3f text", "! #a3f", "S #a3f", "?" — one line; "@user …" stays a post here
        (a reply begins with it)."""
        return split.command(self.text.toPlainText(), self._prefill, self.win.cfg,
                             self.win.ctx.view)

    def put_alias(self, alias):
        """A click on a post's #abc: "#abc " at the start, the cursor at the end."""
        text = self.text.toPlainText()
        if text.strip() == self._prefill.strip():
            text = ""
        self.text.setPlainText(rules.put_alias(text, alias))
        self.text.moveCursor(QTextCursor.MoveOperation.End)
        self.text.setFocus()

    def _count(self):
        cmd = self.command()
        if cmd is not None:  # what Enter will do, as the command line says it
            bar = self.win.cmdline
            bar._preview(cmd)
            self.about.setText(bar.hint.text() or _("dock_command"))
            self.count.setText("")
            self.send_btn.setEnabled(True)
            return
        self._say()
        limit = self.win.ctx.view.post_limit(self.account, self.target)
        n = len(self.text.toPlainText())
        self.count.setText(f"{n}/{limit}")
        self.send_btn.setEnabled(0 < n <= limit and
                                 self.text.toPlainText().strip() != self._prefill.strip())

    def add_paths(self, paths):
        """Files dropped or pasted: with the next post, each once, up to the server's
        limit."""
        known = {p for p, _d in self.media}
        limit = getattr(self.win.core.caps, "max_media", 4) or 4
        for p in paths:
            if p not in known and len(self.media) < limit:
                known.add(p)
                self.media.append((p, ""))
        self.attach_btn.setToolTip("\n".join(p for p, _d in self.media) or _("dock_attach"))
        self.dress()

    def _take(self, mime):
        from PySide6.QtGui import QImage

        from .compose import media_paths, save_image
        paths = media_paths(mime)
        if not paths and mime.hasImage() and not mime.hasText():
            img = QImage(mime.imageData())
            saved = save_image(self.win.core, img) if not img.isNull() else None
            paths = [saved] if saved else []
        if paths:
            self.add_paths(paths)
        return bool(paths)

    def eventFilter(self, obj, e):
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QGuiApplication, QKeySequence

        from .compose import media_paths
        t = e.type()
        if obj is self.text.viewport():
            if t in (QEvent.Type.DragEnter, QEvent.Type.DragMove) and \
                    (media_paths(e.mimeData()) or e.mimeData().hasImage()):
                e.acceptProposedAction()
                return True
            if t == QEvent.Type.Drop and self._take(e.mimeData()):
                e.acceptProposedAction()
                return True
            return super().eventFilter(obj, e)
        if obj is self.text and t == QEvent.Type.KeyPress and \
                e.matches(QKeySequence.StandardKey.Paste) and \
                self._take(QGuiApplication.clipboard().mimeData()):
            return True
        if obj is self.text and e.type() in (QEvent.Type.ShortcutOverride,
                                             QEvent.Type.KeyPress) and self._formatting():
            from .markup import apply, by_key
            name = by_key(e)
            if name:  # Ctrl+B / Ctrl+I / Ctrl+K: the text's, not the window's search
                e.accept()
                if e.type() == QEvent.Type.KeyPress:
                    apply(self.text, name)
                return True
        if obj is self.text and e.type() == QEvent.Type.KeyPress:
            from .keys import key_of
            pressed = key_of(e)
            # the config's key for "send" ([keys]); a command: plain Enter, as on Point
            if pressed in keys.of(self.win.cfg, "send") or (
                    pressed == keys.Key("enter") and self.command() is not None):
                self.send()
                return True
        return super().eventFilter(obj, e)

    # ---- sending ---------------------------------------------------------------------
    def send(self):
        cmd = self.command()
        if cmd is not None:  # run by the command line, as typed there
            bar = self.win.cmdline
            bar.edit.setText(cmd)
            bar.run()
            self.text.clear()
            self._prefill = ""
            self.follow(self.win.tabs.currentWidget())
            return
        text = self.text.toPlainText()
        if not text.strip() or not self.send_btn.isEnabled() or \
                getattr(self, "_sending", False):  # (one on its way: Enter again waits)
            return
        # the editor's own questions (a file without its words, another language than
        # marked): the line has no room to ask — the full editor does, with these words
        ask = split.line_before_send(self.win.cfg, text, self.media, self.language)
        if ask:
            self.to_editor("alt" if ask == "alt" else "editor")
            return
        target = self.target
        warning = self.cw.text().strip() if self.cw_btn.isChecked() else ""
        self.send_btn.setEnabled(False)
        self._sending, self._on_way, self._put_while = True, text, None
        had = list(self.media)
        log.info("dock: %s", "reply to " + target.id if target else "new post")

        def sent(st):
            self._sending = False
            if self._put_while:
                self.win.ctx.view.delete_draft(self._put_while)
            # words typed (or another post picked) while this one was on its way stay:
            # a slow server's answer wiped the next message being written (24.11)
            fresh = self.text.toPlainText() != text or self.target is not target
            if self.media == had:
                self.media, self.sensitive = [], False
            self.dress()
            if not fresh:
                self.text.clear()
                self._prefill = ""
                self.cw.clear()
                self.cw_btn.setChecked(split.line_warning_shown(self.win.cfg))
                self.target = None
            front = self.win.tabs.currentWidget()
            if isinstance(front, TalkWidget) and st is not None and \
                    not isinstance(st, Scheduled):
                front.add_sent(st)  # in the talk at once, not a thread of its own
                self.win.statusBar().showMessage(_("sent"), 4000)
            else:
                self.win.after_post(st, target)
            if not fresh:
                self.follow(self.win.tabs.currentWidget())
            self._count()

        def failed(err):
            self._sending = False
            same = self.text.toPlainText() == text and self.target is target
            key, left = split.line_failed(
                self.win.ctx.view, target, err, same, bool(self.win.editors(
                    rules.draft_key(self.win.ctx.view, target))))
            if same:
                self._draft_key = key
            self._count()
            self.win.error(err)
            if left or self._put_while:
                self.win.statusBar().showMessage(_("draft_shelved"), 6000)

        kw = {"language": self.language} if self.language else {}
        self._keeper.stop()
        self.keep_draft()  # (and its key: the core drops the draft once the post is out)
        if self._draft_key:
            kw["draft_key"] = self._draft_key
        if self.media:
            # made to fit the server first (post.resize_images), as the editor sends them
            from .compose import _QtImages
            view = self.win.ctx.view
            kw["media"] = rules.fit_media(self.media, self.win.cfg, view.caps,
                                          view.paths.cache_dir, _QtImages)
            if self.sensitive:
                kw["sensitive"] = True
        if self.account is not None:  # "From": another account of the window
            kw["account"] = self.account
        vis, vis_kw = rules.visibility_args(self.visibility)  # a circle: its id
        self.win.bridge.call(self.win.ctx.view.post(text, vis, target, warning, **kw, **vis_kw),
                             ok=sent, fail=failed)


def faces_mode(win):
    """How the split layout shows faces: the theme's shape.faces ("qip", "agent",
    "none"), "none" with ui.faces = false."""
    return split.faces_mode(win.cfg, win.theme.shape)


class AgentFace(QWidget):
    """The Mail.ru Agent's column beside the posts (shape.faces = "agent"): the other
    side's face, big, in a frame, the name under it, a click — the profile. In a thread
    whom I answer, in a talk whom I talk to, over a lane the author under the cursor."""

    def __init__(self, win):
        super().__init__()
        from .card import ClickLabel
        self.win, self.who = win, None
        self._url = None
        self.setObjectName("agentFace")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(AGENT_FACE + 16)
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(3)
        self.face = ClickLabel()
        self.face.setObjectName("faceFrame")
        self.face.setFixedSize(AGENT_FACE, AGENT_FACE)
        self.face.setCursor(Qt.CursorShape.PointingHandCursor)
        self.face.clicked.connect(self._profile)
        v.addWidget(self.face, 0, Qt.AlignmentFlag.AlignHCenter)
        self.name = QLabel()
        self.name.setObjectName("faceName")
        self.name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.name.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.name)
        self.link = QLabel()
        self.link.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.link.linkActivated.connect(lambda _u: self._profile())
        v.addWidget(self.link)
        v.addStretch(1)
        HoverCard(win, self.face, lambda: self.who)
        self._timer = QTimer(self, interval=500)
        self._timer.timeout.connect(self.update_face)
        self._timer.start()

    def update_face(self):
        win = self.win
        if not win.isVisible():
            return
        try:
            me = win.ctx.view.me if win.core.me else None
        except Exception:  # noqa: BLE001 — the core going away
            return
        if win.dock is not None and me is not None and win.dock._to is None:
            win.dock.show_whom(None)  # mine by the input line, once I'm known
        front = win.tabs.currentWidget()
        who = front.who if isinstance(front, TalkWidget) else other_side(win, me)
        if who is not None and self.who is not None and who.id == self.who.id:
            return
        self.who = who
        set_face(win, self.face, who.avatar_static if who else "", self, "_url")
        name = (who.name or who.username) if who else ""
        self.name.setText(self.name.fontMetrics().elidedText(
            name, Qt.TextElideMode.ElideRight, AGENT_FACE - 2))  # inside the column's margins
        self.name.setToolTip(plain_tip(name))  # someone's name: never drawn as HTML
        link = win.theme.css("link")
        self.link.setText(f'<a href="#" style="color:{link}">{_("faces_profile")}</a>'
                          if who else "")

    def _profile(self):
        if self.who is not None:
            self.win.open_account(self.who.id)


def _under_pointer(view):
    """The post under the mouse pointer: the widget there, up to its row — not every
    row of the lane measured twice a second (half a second on a long one)."""
    from PySide6.QtGui import QCursor
    from PySide6.QtWidgets import QApplication
    vp = view.viewport()
    if not vp.window().isActiveWindow():
        # the pointer is someone else's: QCursor.pos() and widgetAt() ask the X server
        # and wait for it (0.3–0.5 s, the night of 22.10, the window in the background)
        return None
    pos = QCursor.pos()
    if not vp.rect().contains(vp.mapFromGlobal(pos)):
        return None
    w = QApplication.widgetAt(pos)
    rows = {id(r): k for k, r in view.rows.items()}
    while w is not None and w is not vp:
        key = rows.get(id(w))
        if key is not None:
            row = view.rows[key]
            return key if getattr(row, "spec", None) is not None else None
        w = w.parentWidget()
    return None


def _first_below(view, y):
    """The index in view.order of the first row whose bottom is below y: a binary
    search (rows stand in order down the lane)."""
    order = view.order
    lo, hi = 0, len(order)
    while lo < hi:
        mid = (lo + hi) // 2
        row = view.rows.get(order[mid])
        if row is not None and view._top(row) + row.height() <= y:
            lo = mid + 1
        else:
            hi = mid
    return lo


def _lowest_whole(view):
    sb = view.verticalScrollBar()
    top, bottom = sb.value(), sb.value() + view.viewport().height()
    best = None
    for key in view.order[_first_below(view, top):]:
        row = view.rows.get(key)
        if row is None or getattr(row, "spec", None) is None or row.spec.entry is None:
            continue
        y = view._top(row)
        if y > bottom:
            break
        if y >= top - 2 and y + row.height() <= bottom + 2:
            best = key
    if best is None:  # one card taller than the screen: the one on screen
        i = _first_below(view, top)
        best = view.order[i] if i < len(view.order) else None
    return best


def other_side(win, me):
    """The account on the other side, or None: whose post the cursor is on (else the
    post on top of the screen); my own post there — whom I answer."""
    from ...model import real
    view = win.current_view()
    post = None
    if view is not None:
        # the post under the pointer; else the j/k cursor; else the lowest one on
        # screen whole — where a reader of a messenger's log (newest last) looks
        key = _under_pointer(view)
        if key is None:
            key = view.cursor_key
        if key not in view.rows:
            key = _lowest_whole(view)
        row = view.rows.get(key)
        spec = getattr(row, "spec", None)
        if spec is not None and spec.entry is not None:
            post = real(spec.entry)
    return split.other_side(post, me, win.dock.target if win.dock is not None else None)


class AuthorBar(QWidget):
    """Over a lane's posts (ui.faces): who wrote the post under the cursor — the face on
    the right, changing as the cursor goes; on the left the name, the @address, how we
    stand, and what to do: follow or unfollow, the lists, a private message, the
    profile. Looked at twice a second: cheap, and no signal to miss."""

    def __init__(self, win):
        super().__init__()
        from .card import ClickLabel
        self.win = win
        self.who = None
        self._asked = set()
        self._url = None
        self.setObjectName("authorBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # one line: name @address · how we stand ……… [Follow] [List ▾] [✉] [profile] face
        self.setFixedHeight(BAR_FACE + 8)  # one height whoever it shows: nothing jumps
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 3, 6, 3)
        h.setSpacing(6)
        self.name = QLabel()
        self.name.setObjectName("faceName")
        self.name.setTextFormat(Qt.TextFormat.PlainText)
        h.addWidget(self.name)
        self.about = QLabel()
        self.about.setObjectName("muted")
        self.about.setTextFormat(Qt.TextFormat.PlainText)
        self.about.setMinimumWidth(40)
        from PySide6.QtWidgets import QSizePolicy
        self.about.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        h.addWidget(self.about, 1)
        self.follow_btn = QPushButton()
        self.follow_btn.setObjectName("tool")
        self.follow_btn.clicked.connect(self._follow)
        h.addWidget(self.follow_btn)
        self.lists_btn = QPushButton(_("add_to_list") + " ▾")
        self.lists_btn.setObjectName("tool")
        menu = QMenu(self.lists_btn)
        menu.aboutToShow.connect(lambda: self.who is not None and
                                 self.win.fill_list_menu(menu, self.who))
        self.lists_btn.setMenu(menu)
        h.addWidget(self.lists_btn)
        self.glyph_btns = []
        # without pictures: ✉ (in every font) and a word for the profile (👤 is not)
        for glyph, pic, tip, fn in (("✉", "direct", _("faces_private"), self._write),
                                    (_("faces_profile"), "profile", _("faces_profile"),
                                     self._profile)):
            b = QPushButton(glyph)
            b.setObjectName("tool")
            b.setToolTip(tip)
            b.clicked.connect(fn)
            h.addWidget(b)
            self.glyph_btns.append((b, pic, glyph))
        self.face = ClickLabel()
        self.face.setFixedSize(BAR_FACE, BAR_FACE)
        self.face.setCursor(Qt.CursorShape.PointingHandCursor)
        self.face.clicked.connect(self._profile)
        h.addWidget(self.face)
        for w in (self.face, self.name):
            HoverCard(win, w, lambda: self.who)
        self.hide()
        self.dress()
        self._timer = QTimer(self, interval=500)
        self._timer.timeout.connect(self.update_bar)
        self._timer.start()

    def dress(self):
        from . import icons
        t = self.win.theme
        self._shown = None  # the follow button dressed anew with the rest
        icons.dress(self.lists_btn, "list", t, words=_("add_to_list") + " ▾")
        for b, pic, glyph in self.glyph_btns:
            icons.dress(b, pic, t, glyph=glyph)

    def update_bar(self):
        from .feed import ThreadWidget
        win = self.win
        if not win.isVisible():
            return
        try:
            me = win.ctx.view.me if win.core.me else None
        except Exception:  # noqa: BLE001 — the core going away
            return
        # a thread or a talk has whom I answer by the input line; this is for lanes
        lane = not isinstance(win.tabs.currentWidget(), (ThreadWidget, TalkWidget))
        # over a lane it stays, even empty, so the posts under it never jump
        self.setVisible(lane)
        who = other_side(win, me) if lane else None
        # nobody under the cursor (Activity, an empty lane): the buttons go, the bar stays
        for b in [self.follow_btn, self.lists_btn] + [b for b, _p, _g in self.glyph_btns]:
            b.setVisible(who is not None)
        if who is None:
            if self.who is not None:
                self.who = None
                self.name.setText("")
                self.about.setText("")
                set_face(win, self.face, "", self, "_url")
            return
        changed = self.who is None or self.who.id != who.id
        self.who = who
        if changed:
            self.name.setText(who.name or who.username)
            set_face(win, self.face, who.avatar_static, self, "_url")
        self._show_relation()

    def _show_relation(self):
        who, view = self.who, self.win.ctx.view
        rel = view.relation_known(who.id)
        if rel is None and who.id not in self._asked:
            self._asked.add(who.id)
            self.win.bridge.call(view.relationship(who.id), ok=lambda _r: None,
                                 fail=lambda e: log.debug("relation: %s", e))
        bits = ["@" + who.handle]
        if rel is not None:
            if rel.following and rel.followed_by:
                bits.append(_("faces_mutual"))
            elif rel.followed_by:
                bits.append(_("faces_follows_me"))
            elif rel.requested:
                bits.append(_("faces_requested"))
        text = " · ".join(bits)
        on = bool(rel and (rel.following or rel.requested))
        # asked twice a second: change nothing that's the same — a button's picture or
        # words set anew lays the whole window out again (300 ms with a full lane)
        now = (text, self.about.width(), on, rel is not None)
        if now == getattr(self, "_shown", None):
            return
        self._shown = now
        self.about.setText(self.about.fontMetrics().elidedText(
            text, Qt.TextElideMode.ElideRight, max(40, self.about.width())))
        self.about.setToolTip(plain_tip(text))
        from . import icons
        self._steady_width()
        icons.dress(self.follow_btn, "unfollow" if on else "follow", self.win.theme,
                    words=_("unfollow") if on else _("follow"))
        self.follow_btn.setEnabled(rel is not None)

    def _steady_width(self):
        """Follow and Unfollow differ in length: the button keeps the width of the
        longer (measured once per theme), so it doesn't jump as the post under the
        cursor changes."""
        from . import icons
        key = (id(self.win.theme), self.follow_btn.font().toString())
        if getattr(self, "_follow_width_for", None) == key:
            return
        b = self.follow_btn
        b.setMinimumWidth(0)
        widths = []
        for on in (False, True):
            icons.dress(b, "unfollow" if on else "follow", self.win.theme,
                        words=_("unfollow") if on else _("follow"))
            widths.append(b.sizeHint().width())
        b.setMinimumWidth(max(widths))
        self._follow_width_for = key

    def _follow(self):
        who, view = self.who, self.win.ctx.view
        if who is None:
            return
        rel = view.relation_known(who.id)
        on = not (rel and (rel.following or rel.requested))
        self.follow_btn.setEnabled(False)
        # (a failure: the button stayed grey until another person came under it)
        self.win.bridge.call(view.follow(who.id, on), ok=lambda _r: self._show_relation(),
                             fail=lambda e: (self._show_relation(), self.win.error(e)))

    def _write(self):
        if self.who is not None:
            self.win.write_to(self.who)

    def _profile(self):
        if self.who is not None:
            self.win.open_account(self.who.id)


def set_face(win, lab, url, owner, attr):
    """A face into a label, round, once the picture comes (and only if it's still the
    one wanted: owner.<attr> keeps the url asked last)."""
    if getattr(owner, attr, None) == url and lab.pixmap() is not None and \
            not lab.pixmap().isNull():
        return
    setattr(owner, attr, url)
    from . import icons
    from .card import _round
    stand_in = icons.nobody(win.theme, lab.width())  # until theirs comes, or for nobody
    if stand_in is not None:
        lab.setPixmap(_round(stand_in, lab.width()))
    else:
        lab.clear()
    if url:
        win.images.face(url, lab.width(), lambda pm: getattr(owner, attr, None) == url and
                        lab.setPixmap(_round(pm, lab.width())))


class _TabChip(QFrame):
    """One tab of MessageTabs: its picture, its title, its ×."""

    def __init__(self, bar, text):
        super().__init__()
        self.bar, self.data = bar, None
        self.setObjectName("msgTab")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 3, 3, 3)
        h.setSpacing(5)
        self.icon = QLabel()
        self.icon.hide()
        h.addWidget(self.icon)
        self.label = QLabel(text)
        self.label.setObjectName("msgTabText")
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setMaximumWidth(220)
        h.addWidget(self.label)
        self.close_btn = QToolButton(self)
        self.close_btn.setObjectName("msgTabClose")
        self.close_btn.setText("×")
        self.close_btn.setToolTip(_("close_tab"))
        self.close_btn.clicked.connect(lambda: bar._close_chip(self))
        # ui.tab_close = false: no × (a hidden child, in no layout)
        if chrome.tab_close_on(getattr(bar.win, "cfg", {})):
            h.addWidget(self.close_btn)
        else:
            self.close_btn.hide()

    def set_text(self, text):
        if text == getattr(self, "full", None):
            return
        self.full = text
        self.label.setText(self.label.fontMetrics().elidedText(
            text, Qt.TextElideMode.ElideRight, 220))

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.bar.setCurrentIndex(self.bar.chips.index(self))
        elif e.button() == Qt.MouseButton.MiddleButton:
            self.bar._close_chip(self)
        e.accept()


class MessageTabs(QWidget):
    """The messages window's tabs (the split layout): every lane opened from the roster
    and every thread, profile, talk or search a tab of its own, as contacts are in a
    messenger — in more rows when they don't fit (shape.tab_rows = "wrap", the Agent).
    The window's own QTabWidget keeps holding the widgets (a lane lives in its stack,
    the rest in tabs) — this bar only says which is in front; closing its last tab
    closes the window. It speaks QTabBar's few words the window uses."""

    currentChanged = Signal(int)
    tabCloseRequested = Signal(int)

    def __init__(self, win):
        super().__init__()
        from .flow import FlowLayout
        self.win = win
        self.setObjectName("messageTabs")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # always a flow: tabs that don't fit go to the next row and never widen the
        # window; "wrap" (the Agent) stretches the full rows to the edge, "one" doesn't
        self.lay = FlowLayout(self, spacing=2,
                              justify=win.theme.shape.get("tab_rows", "wrap") == "wrap")
        self.lay.setContentsMargins(4, 3, 4, 0)
        self.chips = []
        self._current = -1
        self._busy = False
        self.currentChanged.connect(self._picked)
        self.tabCloseRequested.connect(self._close)
        self._timer = QTimer(self, interval=1000)
        self._timer.timeout.connect(self.sync)
        self._timer.start()

    # ---- QTabBar's words -------------------------------------------------------------
    def count(self):
        return len(self.chips)

    def addTab(self, text):  # noqa: N802 — QTabBar's name
        chip = _TabChip(self, text)
        chip.set_text(text)
        self.chips.append(chip)
        self.lay.addWidget(chip)
        if self._current < 0:
            self.setCurrentIndex(len(self.chips) - 1)
        return len(self.chips) - 1

    def removeTab(self, i):  # noqa: N802
        if not 0 <= i < len(self.chips):
            return
        chip = self.chips.pop(i)
        drop(chip, self.lay)
        if not self.chips:
            self._current = -1
            self.currentChanged.emit(-1)
        elif i < self._current:
            self._current -= 1  # the same one in front, one place to the left
        elif i == self._current:
            self._current = -1  # a neighbour comes in front, as in QTabBar
            self.setCurrentIndex(min(i, len(self.chips) - 1))

    def tabData(self, i):  # noqa: N802
        return self.chips[i].data if 0 <= i < len(self.chips) else None

    def setTabData(self, i, data):  # noqa: N802
        self.chips[i].data = data

    def tabText(self, i):  # noqa: N802
        return getattr(self.chips[i], "full", self.chips[i].label.text())

    def setTabText(self, i, text):  # noqa: N802
        self.chips[i].set_text(text)

    def setTabToolTip(self, i, text):  # noqa: N802
        self.chips[i].setToolTip(text)

    def setTabIcon(self, i, icon):  # noqa: N802
        chip = self.chips[i]
        key = None if icon is None or icon.isNull() else icon.cacheKey()
        if key == getattr(chip, "icon_key", None):
            return  # the same: a picture set anew lays the window out again
        chip.icon_key = key
        if key is None:
            chip.icon.hide()
        else:
            chip.icon.setPixmap(icon.pixmap(16, 16))
            chip.icon.show()

    def currentIndex(self):  # noqa: N802
        return self._current

    def setCurrentIndex(self, i):  # noqa: N802
        if i == self._current or not 0 <= i < len(self.chips):
            return
        self._current = i
        for n, chip in enumerate(self.chips):
            chip.setProperty("current", "true" if n == i else "false")
            chip.style().unpolish(chip)
            chip.style().polish(chip)
        self.currentChanged.emit(i)

    def _close_chip(self, chip):
        if chip in self.chips:
            self.tabCloseRequested.emit(self.chips.index(chip))

    def _find(self, data):
        for i in range(self.count()):
            d = self.tabData(i)
            if not d:
                continue
            if data[0] == "w":
                if d[0] == "w" and d[1] is data[1]:
                    return i
            elif d[0] == data[0] and d[1] == data[1]:
                return i
        return -1

    def lane_opened(self, name):
        """A lane in front (from the roster, Alt+N, a link): its tab, added if new."""
        self._busy = True
        try:
            i = self._find(("lane", name))
            if i < 0:
                i = self.addTab(self.win.lane_title(name))
                self.setTabData(i, ("lane", name))
            self.setCurrentIndex(i)
        finally:
            self._busy = False
        self.sync()

    def sync(self):
        """The bar made to agree with the window: tabs for widgets that came, none for
        those gone, titles as they are now, the one in front chosen."""
        tabs, stack = self.win.tabs, self.win.stack
        widgets = [tabs.widget(i) for i in range(tabs.count()) if tabs.widget(i) is not stack]
        self._busy = True
        try:
            for i in reversed(range(self.count())):
                d = self.tabData(i)
                if d and d[0] == "w" and d[1] not in widgets:
                    self.removeTab(i)
            for w in widgets:
                i = self._find(("w", w))
                if i < 0:
                    i = self.addTab(tabs.tabText(tabs.indexOf(w)))
                    self.setTabData(i, ("w", w))
            for i in range(self.count()):
                kind, what = self.tabData(i)
                if kind == "w":
                    j = tabs.indexOf(what)
                    text, icon = tabs.tabText(j), tabs.tabIcon(j)
                else:
                    text, icon = self.win.lane_title(what), None
                    try:
                        n = self.win.core.unread_count(what)
                    except Exception:  # noqa: BLE001 — a lane not drawn yet
                        n = 0
                    if n:
                        text = f"{text} ({n})"
                if self.tabText(i) != text:
                    self.setTabText(i, text)
                    self.setTabToolTip(i, plain_tip(text))
                if icon is not None:
                    self.setTabIcon(i, icon)
            front = tabs.currentWidget()
            if front is stack:
                i = self._find(("lane", getattr(self.win, "lane_now", None)))
            else:
                i = self._find(("w", front))
            if i >= 0 and i != self.currentIndex():
                self.setCurrentIndex(i)
        finally:
            self._busy = False

    def _picked(self, i):
        if self._busy or i < 0 or self.tabData(i) is None:  # None: its data comes next
            return
        kind, what = self.tabData(i)
        if kind == "lane":
            self.win.select_lane(what)
        else:
            self.win.tabs.setCurrentWidget(what)

    def _close(self, i):
        kind, what = self.tabData(i)
        if kind == "lane":
            self.removeTab(i)  # the lane stays in the stack, only its tab goes
        else:
            self.win.close_tab(self.win.tabs.indexOf(what))
        self.after_close()

    def close_current(self):
        if self.currentIndex() >= 0:
            self._close(self.currentIndex())

    def after_close(self):
        self.sync()
        if self.count() == 0:
            self.win.hide()  # the last conversation closed: the messages window goes too


class TalkWidget(QWidget):
    """A private talk with one person, as a messenger has it: their private messages
    with me, and mine with them, nobody else's (the Direct lane holds everyone's).
    Its tab is theirs; the input line writes to them, privately."""

    def __init__(self, win, account):
        super().__init__()
        from .feed import FeedView
        self.win, self.who = win, account
        self.title = account.name or account.username or account.handle
        self.sent = {}  # my messages sent from here, until the Direct lane has them
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.view = FeedView(win.ctx)
        self.view.seen.connect(self._seen)
        v.addWidget(self.view, 1)
        self.empty = QLabel(_("talk_empty", name=self.title))
        self.empty.setObjectName("muted")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.empty)
        self._key = None
        self._timer = QTimer(self, interval=2000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()

    def add_sent(self, post):
        """A message of mine just sent: here at once, before a lane of private messages
        has it."""
        self.sent[post.id] = post
        self._key = None
        self.refresh()
        QTimer.singleShot(0, self, lambda: self.view.scroll_to_end(True))

    def refresh(self):
        from .card import make_spec
        view = self.win.ctx.view
        mine, unread = split.talk(view, self.who.handle, self.sent.values())
        key = (tuple(e.id for _i, e in mine), tuple(sorted(unread)))
        if key == self._key:
            return
        self._key = key
        specs = [make_spec(view, e.id, e, unread=e.id in unread) for _i, e in mine]
        self.view.set_specs(specs, keep_position=True)
        self.empty.setVisible(not specs)
        if specs and self._key is not None and not getattr(self, "_placed", False):
            self._placed = True
            QTimer.singleShot(0, self, lambda: self.view.scroll_to_end(True))

    def _seen(self, ids):
        from ..common.lane import seen_read
        ids = seen_read(self.win.cfg, ids)
        if ids:
            self.win.ctx.view.mark_read(ids)

    def apply_read(self, ids):
        self.view.set_unread(ids, False)


class ContactCard(QWidget):
    """Who this is, as QIP showed a contact on hover: a card of its own beside the
    pointer — the face, the name, the @address, how we stand, the bio's first lines, how
    much they post and since when, a link to the whole profile. One for the window."""

    def __init__(self, win):
        super().__init__(None, Qt.WindowType.ToolTip)
        from .card import ClickLabel
        self.win, self.who = win, None
        self.setObjectName("contactCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(340)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 8, 10, 8)
        v = QVBoxLayout()
        v.setSpacing(2)
        self.name = QLabel()
        self.name.setObjectName("faceName")
        self.name.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.name)
        self.lines = QLabel()
        self.lines.setWordWrap(True)
        self.lines.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.lines)
        v.addStretch(1)
        h.addLayout(v, 1)
        self.face = ClickLabel()
        self.face.setFixedSize(FACE + 16, FACE + 16)
        h.addWidget(self.face, 0, Qt.AlignmentFlag.AlignTop)
        self._url = None
        self._timer = QTimer(self, singleShot=True, interval=600)
        self._timer.timeout.connect(self._show_now)
        self._at = None

    def soon(self, account, pos):
        """Shown a moment after the pointer stays (pos: global, where to put it)."""
        self.who, self._at = account, pos
        self._timer.start()

    def away(self):
        self._timer.stop()
        self.hide()

    def _show_now(self):
        from PySide6.QtGui import QTextDocumentFragment

        from .text import esc
        who, win = self.who, self.win
        if who is None:
            return
        self.name.setText(who.name or who.username)
        rel = win.ctx.view.relation_known(who.id)
        stand = ""
        if rel is not None:
            stand = _("faces_mutual") if rel.following and rel.followed_by else \
                _("faces_follows_me") if rel.followed_by else \
                _("following_them") if rel.following else ""
        bio = QTextDocumentFragment.fromHtml(who.note or "").toPlainText().strip()
        bio = bio[:220] + ("…" if len(bio) > 220 else "")
        muted = win.theme.css("muted")
        rows = [f"<span style='color:{muted}'>@{esc(who.handle)}</span>"]
        if stand:
            rows.append(f"<b>{esc(stand)}</b>")
        if bio:
            rows.append(esc(bio).replace("\n", "<br>"))
        if who.posts or who.followers:
            rows.append(esc(_("card_counts", posts=who.posts, followers=who.followers,
                              following=who.following)))
        if who.created:
            rows.append(esc(_("card_since", when=win.theme.date(who.created.isoformat()))))
        if who.bot:
            rows.append(esc(_("bot")))
        self.lines.setText("<br>".join(rows))
        set_face(win, self.face, who.avatar_static, self, "_url")
        self.adjustSize()
        x, y = self._at.x() + 16, self._at.y() + 8
        screen = self.screen().availableGeometry() if self.screen() else None
        if screen is not None:
            if x + self.width() > screen.right():
                x = self._at.x() - self.width() - 16
            y = min(y, screen.bottom() - self.height())
        self.move(x, y)
        self.show()


def card_for(win):
    if getattr(win, "contact_card", None) is None:
        win.contact_card = ContactCard(win)
    return win.contact_card


class HoverCard:
    """An event filter: hovering a widget shows the contact card of who(), leaving it
    hides it."""

    def __init__(self, win, widget, who):
        from PySide6.QtCore import QObject

        class _F(QObject):
            def eventFilter(_s, obj, e):
                from PySide6.QtCore import QEvent
                t = e.type()
                if t == QEvent.Type.Enter:
                    acc = who()
                    if acc is not None:
                        from PySide6.QtGui import QCursor
                        card_for(win).soon(acc, QCursor.pos())
                elif t in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.Hide):
                    card_for(win).away()
                return False
        self.f = _F(widget)
        widget.installEventFilter(self.f)
