"""Writing a post or a reply. Drafts are saved as you type."""

import json
import logging
import re
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import (
    QGuiApplication,
    QIcon,
    QImage,
    QKeySequence,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...i18n import _
from ...model import VISIBILITIES, Post, Scheduled, Share, real
from ...model.text import chain_parts, join_quote, quote_lines, snippet
from ..common import compose as rules
from ..common import editorparts
from .card import VIS_KEY
from .text import display_name, esc


class _Hint(QLabel):
    """A line of what happened (draft restored, saved…): there only when it says
    something. Without post.editor_parts' "hints" only what matters is told: a text that
    can't be loaded, a picture that isn't taken, too many attachments."""

    def __init__(self, tips=True):
        super().__init__()
        self.tips = tips

    def setText(self, text, matters=False):
        super().setText(text)
        self.setVisible(bool(text) and (self.tips or matters))


class _Bar(QWidget):
    """The editor's bottom: what the post is on the left, what to do with it on the
    right — one row when both fit, else the two halves in two rows, each keeping to
    its side."""

    def __init__(self, left, right):
        super().__init__()
        from PySide6.QtWidgets import QBoxLayout
        self.left, self.right = left, right
        self.box = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(8)
        self.box.addWidget(left, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.box.addWidget(right, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.setMinimumWidth(240)  # narrower: two rows (the layout alone would hold it wide)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        from PySide6.QtWidgets import QBoxLayout
        lay = self.left.layout()
        left = lay.natural_width() if hasattr(lay, "natural_width") else \
            self.left.sizeHint().width()
        need = left + self.right.sizeHint().width() + 24
        want = QBoxLayout.Direction.LeftToRight if self.width() >= need else \
            QBoxLayout.Direction.TopToBottom
        if self.box.direction() != want:
            self.box.setDirection(want)


MEDIA_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".heic",
             ".mp4", ".webm", ".mov", ".mp3", ".ogg", ".m4a", ".flac")
MEDIA_FILTER = " ".join("*" + e for e in MEDIA_EXT)
# what a cover picture goes with: a video or a sound (the server shows the cover until
# it's played)
COVERED_EXT = (".mp4", ".webm", ".mov", ".mp3", ".ogg", ".m4a", ".flac")
COVER_FILTER = " ".join("*" + e for e in (".jpg", ".jpeg", ".png", ".webp", ".gif"))
# the media list's item roles past path / description / focus
ROLE_REMOTE = Qt.ItemDataRole.UserRole + 3   # an attachment of the post being edited: its id
ROLE_COVER = Qt.ItemDataRole.UserRole + 4    # a cover picture's path
ROLE_WAS = Qt.ItemDataRole.UserRole + 5      # its description and focus as they were


def _was(desc, focus):
    """An attachment's words and focus as one comparable string."""
    return json.dumps([desc or "", [round(float(x), 2) for x in focus] if focus else None])

log = logging.getLogger(__name__)



class _QtImages:
    """What common/compose.fit_for_server needs, with Qt's pictures."""

    @staticmethod
    def size(path):
        from PySide6.QtGui import QImageReader
        reader = QImageReader(str(path))
        if not reader.canRead():
            return None
        size = reader.size()
        return (size.width(), size.height()) if size.isValid() else (0, 0)

    @staticmethod
    def load(path):
        from PySide6.QtGui import QImageReader
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)  # a phone's photo stands as taken (its EXIF)
        img = reader.read()
        return None if img.isNull() else img

    @staticmethod
    def scaled(img, w, h):
        return img.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)

    @staticmethod
    def dims(img):
        return img.width(), img.height()

    @staticmethod
    def alpha(img):
        return img.hasAlphaChannel()

    @staticmethod
    def can(kind):
        from PySide6.QtGui import QImageWriter
        return kind.encode() in [bytes(x).lower() for x in
                                 QImageWriter.supportedImageFormats()]

    @staticmethod
    def save(img, out, kind, quality):
        # Qt writes the pixels alone: no EXIF goes with them
        fmt = {"png": "PNG", "webp": "WEBP"}.get(kind, "JPG")
        return img.save(out, fmt, -1 if kind == "png" else min(quality, 99))


def media_paths(mime):
    """Local media files in a drag or the clipboard (Dolphin, browser, file dialog)."""
    out = []
    if mime.hasUrls():
        for url in mime.urls():
            if url.isLocalFile() and url.toLocalFile().lower().endswith(MEDIA_EXT):
                out.append(str(Path(url.toLocalFile())))  # C:\\… on Windows, not C:/…
    return out


def save_image(core, image):
    """A picture without a file (a screenshot, an image from a web page): keep it
    as PNG next to the profile's data, so the draft can refer to it."""
    folder = core.paths.data_dir / "attachments"
    folder.mkdir(exist_ok=True)
    path = folder / f"pasted-{datetime.now():%Y%m%d-%H%M%S-%f}.png"
    return str(path) if image.save(str(path), "PNG") else None



from ..common.compose import (  # noqa: E402,F401  (Qt's names)
    LANG_NAMES,
    OTHER_LANG,
    lang_mismatch,
    lang_question,
)

BIG_PCT = 90  # the ⤢ button: this share of the main window
# languages Qt has no name of their own for
def _lang_label(code, qlocale):
    def native(c):
        loc = qlocale(c)
        if loc.language() == qlocale.Language.C and c != "c":
            return None
        return loc.nativeLanguageName() or None
    return rules.language_label(code, native)

# a draft kept before the composer spoke the model's words
_OLD_VIS = {"private": "followers"}


class Compose(QDialog):
    def __init__(self, win, reply_to=None, attach=(), text="", edit=None, quote=None,
                 invite=False):
        """invite: "Call into the thread" — a reply to reply_to that is only "@" at first,
        the people list open: the one named gets a notification and the thread with it."""
        super().__init__(win)
        self.win, self.core = win, win.ctx.view
        # Posts (the model); a stored status still comes in from older callers
        self.edit = self._as_post(edit)  # my post being corrected
        self.reply_to = self._as_post(reply_to)
        self.quote = self._as_post(quote)  # the post this one quotes
        self.invite = bool(invite and self.reply_to)
        self.key = rules.draft_key(self.core, self.reply_to, self.quote, self.edit,
                                   self.invite)
        if not edit and win.cfg["ui"]["compose"] != "inline" and any(
                not c.on_way for c in win.editors(self.key)):
            self.key = self.core.free_draft(self.key)  # two windows never write one draft
        self.start_text = text  # "@someone " from a profile's Mention button
        # the window finds an open reply here to put a quote into (quote_reply)
        alive = []
        for c in getattr(win, "open_composes", []):
            try:
                if c.isVisible() or c.on_way:  # (sent and put away: a failure shows it)
                    alive.append(c)
            except RuntimeError:  # closed and gone
                pass
        win.open_composes = alive + [self]
        self.sent = False
        self.on_way = False  # being sent now
        title = _("compose_edit") if edit else _("compose_invite") if self.invite else \
            _("compose_reply") if reply_to else _("compose_quote") if quote else _("compose_new")
        self.setWindowTitle(title)
        # ui.compose = "inline": a panel inside the main window, not a window of its own.
        # A new window can come up with another keyboard layout (KDE keeps one per
        # window): typing on in Russian you'd get Latin letters. Inside, it stays.
        self.inline = win.cfg["ui"]["compose"] == "inline"
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 12)
        lay.setSpacing(10)
        if self.inline:
            old = getattr(win, "inline_compose", None)
            try:
                if old is not None and old.isVisible():
                    old.reject()  # one panel at a time; its text stays a draft
            except RuntimeError:  # already gone
                pass
            win.inline_compose = self
            self.setWindowFlags(Qt.WindowType.Widget)
            self.setObjectName("composePanel")
            self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            # the title strip (shape.header_stripes: point.im's hatched band)
            head_box = QWidget(self)
            head_box.setObjectName("composeHead")
            head_box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            top = QHBoxLayout(head_box)
            top.setContentsMargins(10, 6, 6, 6)
            # bigger / smaller (⤡) at the top left, as ✕ is at the top right
            self.size_btn = QPushButton("⤡")
            self.size_btn.setObjectName("tool")
            self.size_btn.setToolTip(_("compose_bigger_tip"))
            self.size_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.size_btn.clicked.connect(self._toggle_big)
            top.addWidget(self.size_btn)
            head = QLabel(title)
            head.setObjectName("laneTitle")
            top.addWidget(head, 1)
            # dragged by its title strip anywhere in the window, kept there (01.12)
            self._drag = None
            self._grips = (head_box, head)
            for g in self._grips:
                g.setCursor(Qt.CursorShape.SizeAllCursor)
                g.setToolTip(_("compose_move_tip"))
                g.installEventFilter(self)
            close = QPushButton("✕")
            close.setObjectName("tool")
            close.setToolTip(_("close_tip") + " (Esc)")
            close.setCursor(Qt.CursorShape.PointingHandCursor)
            close.clicked.connect(self.reject)
            top.addWidget(close)
            if editorparts.part_on(win.cfg, "title"):
                lay.addWidget(head_box)
            else:  # post.editor_parts: no strip; kept, hidden, so no stray show() makes a window
                head_box.setParent(self)
                head_box.hide()
            win.installEventFilter(self)

        if self.reply_to:
            q = QLabel(f"↑ <b>{display_name(self.reply_to.author)}</b>: "
                       f"{esc(snippet(self.reply_to, 400))}")
            q.setWordWrap(True)
            q.setObjectName("ctx")
            lay.addWidget(q)
        if self.quote:
            q = QLabel(f"❝ <b>{display_name(self.quote.author)}</b>: "
                       f"{esc(snippet(self.quote, 400))}")
            q.setWordWrap(True)
            q.setObjectName("ctx")
            lay.addWidget(q)

        self.cw = QLineEdit()
        self.cw.setPlaceholderText(_("cw_placeholder"))
        self.cw.setVisible(False)
        lay.addWidget(self.cw)

        # Friendica: an optional one-line title above the text (capability "title")
        self.title = QLineEdit()
        self.title.setPlaceholderText(_("compose_title"))
        self.title.setToolTip(_("compose_title_tip"))
        self.title.setVisible(rules.title_field(self.core) and not self.edit)
        self.title.textChanged.connect(lambda _t: self._changed())
        lay.addWidget(self.title)

        self.text = QPlainTextEdit()
        # pictures dropped or pasted into the text become attachments
        self.text.installEventFilter(self)
        self.text.viewport().installEventFilter(self)
        self.setAcceptDrops(True)
        self.text.setPlaceholderText(_("text_placeholder_md") if self.core.markdown
                                     else _("text_placeholder"))
        from .markup import bar as format_bar
        from .markup import put
        from .markup import tools as tool_bar
        # the bar by the text — what goes INTO the post: its marks, B I S code link
        # quote list (post.format_bar: at the side, above or below), and after a line
        # what is put in: a file, an emoji, a poll, a warning
        self.format_bar = format_bar(self.text, win.cfg, self.core.markdown)
        self._build_inserts()
        # post.editor_parts: a left-out one is in no layout, kept as a hidden child
        self.inserts = [b for w, b in zip(("attach", "emoji", "poll", "cw"), self._all_inserts,
                                          strict=True)
                        if editorparts.part_on(win.cfg, w)]
        for b in self._all_inserts:
            if b not in self.inserts:
                b.setParent(self)
                b.hide()
        self.tool_bar = tool_bar(self.format_bar, win.cfg, self.inserts) \
            if self.format_bar is not None or self.inserts else None
        # a column that doesn't fit the text's height gives its insert group to a second
        # column on the other side of the text (_balance)
        from PySide6.QtWidgets import QFrame

        from ..common import markup as cmarkup
        self.side_bar = None
        self._split = False
        if self.tool_bar is not None and self.format_bar is not None \
                and self.tool_bar.place in cmarkup.VERTICAL:
            self.side_bar = QWidget()
            self.side_bar.setObjectName("formatBar")
            col = QVBoxLayout(self.side_bar)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(2)
            col.addStretch(1)
            self.side_bar.hide()
            self._bar_line = self.tool_bar.findChild(QFrame, "barLine")
        put(lay, self.text, self.tool_bar, other=self.side_bar)
        # "#ge" offers the tags already in use: #georgia, #GeorgiaNews…
        from .complete import Completer
        self.completion = Completer(self, self.text, self.core, win.bridge)
        self._tag_model = self.completion.model          # (the names tests know)
        self.tag_completer = self.completion.completer
        self.camel = QLabel()
        self.camel.setObjectName("counter")
        self.camel.setWordWrap(True)
        self.camel.hide()
        lay.addWidget(self.camel)
        # post.char_counter = "off": the one thing said of the count, a text too long
        self.over = QLabel()
        self.over.setObjectName("newcomer")
        self.over.setWordWrap(True)
        self.over.hide()
        lay.addWidget(self.over)
        # a private answer that brings someone new into the talk: said before it goes
        self.newcomer = QLabel()
        self.newcomer.setObjectName("newcomer")
        self.newcomer.setWordWrap(True)
        self.newcomer.hide()
        lay.addWidget(self.newcomer)

        # ---- the attachments, and what is theirs alone: shown once there are any
        self.media_box = QWidget()
        self.media_box.setObjectName("mediaBox")
        strip = QHBoxLayout(self.media_box)
        strip.setContentsMargins(0, 0, 0, 0)
        strip.setSpacing(8)
        self.media = QListWidget()
        self.media.setObjectName("mediaList")
        self.media.setViewMode(QListWidget.ViewMode.IconMode)
        self.media.setIconSize(QSize(72, 72))
        self.media.setMovement(QListWidget.Movement.Static)
        self.media.setWrapping(False)
        self.media.setFixedHeight(112)
        self.media.setVisible(False)
        self.media.setToolTip(_("media_tip"))
        self.media.itemDoubleClicked.connect(self.edit_description)
        self.media.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.media.customContextMenuRequested.connect(self._thumb_menu_at)
        self.media.itemSelectionChanged.connect(self._media_or_poll)
        strip.addWidget(self.media, 1)
        theirs = QVBoxLayout()
        theirs.setSpacing(4)
        # this post's pictures (post.picture_presets): a preset or one's own, the
        # settings untouched (100)
        self.pictures = ""
        self.pics_btn = QPushButton(_("pics_choice", name=_("pics_as_set")))
        self.pics_btn.setObjectName("tool")
        self.pics_btn.setToolTip(_("pics_tip"))
        self.pics_btn.clicked.connect(self._pics_menu)
        # an edit keeps its pictures; post.picture_choice off: no chooser
        self.pics_btn.setVisible(not self.edit and rules.picture_choice_on(self.core.cfg))
        theirs.addWidget(self.pics_btn)
        self.sensitive_btn = QPushButton(_("sensitive_mark"))
        self.sensitive_btn.setObjectName("tool")
        self.sensitive_btn.setCheckable(True)
        self.sensitive_btn.setToolTip(_("sensitive_mark_tip"))
        self.sensitive_btn.setVisible(False)
        self.sensitive_btn.toggled.connect(lambda _on: self._changed())
        theirs.addWidget(self.sensitive_btn)
        # post.picture_edit_button: the picture editor where it can be seen
        self.edit_pic_btn = QPushButton(_("img_edit"))
        self.edit_pic_btn.setObjectName("tool")
        self.edit_pic_btn.setToolTip(_("img_edit_tip"))
        self.edit_pic_btn.clicked.connect(lambda: self.edit_picture())
        self.edit_pic_btn.setVisible(False)
        theirs.addWidget(self.edit_pic_btn)
        pair = QHBoxLayout()
        pair.setSpacing(4)
        self.cover_btn = QPushButton(_("media_cover"))
        self.cover_btn.setObjectName("tool")
        self.cover_btn.setToolTip(_("media_cover_tip"))
        self.cover_btn.clicked.connect(lambda: self.pick_cover())
        self.cover_btn.setVisible(False)
        pair.addWidget(self.cover_btn)
        self.detach_btn = QPushButton(_("detach"))
        self.detach_btn.setObjectName("tool")
        self.detach_btn.clicked.connect(self.detach)
        pair.addWidget(self.detach_btn)
        theirs.addLayout(pair)
        theirs.addStretch(1)
        strip.addLayout(theirs)
        self.media_box.setVisible(False)
        lay.addWidget(self.media_box)
        self._build_poll(lay)

        # the count in the text field's own corner, bottom right (no row of its own)
        self.counter = QLabel(self.text)
        self.counter.setObjectName("counter")
        self.counter.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hint = _Hint(editorparts.part_on(win.cfg, "hints"))
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        self.hint.setVisible(False)
        lay.addWidget(self.hint)

        # ---- the bottom row — how the post GOES: from whom, who sees it, its
        # language, when (left); the rare things under ⋯, a look at it, Send (right).
        # One row when there's room, two in a narrow window: the halves keep their sides
        tools_w = QWidget()
        from .flow import FlowLayout
        row = FlowLayout(tools_w, spacing=6, one_row_hint=True)
        # all accounts in one window: which one it goes from, its whole @name@server
        # (one name on two servers looked like one account — 23.10)
        self.from_box = None
        accounts, first = self.core.post_accounts(self.reply_to)
        if len(accounts) > 1 and not self.edit:
            self.from_box = QComboBox()
            self.from_box.setObjectName("postFrom")
            self.from_box.setToolTip(_("post_from_tip"))
            self.from_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
            for key, handle in accounts:
                self.from_box.addItem(_("post_from", acct=handle), key)
            self.from_box.setCurrentIndex(max(0, self.from_box.findData(first)))
            self._from_first = first
            self.from_box.currentIndexChanged.connect(self._from_changed)
            row.addWidget(self.from_box)
        self.vis = QComboBox()
        self.vis.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for v in VISIBILITIES:
            self.vis.addItem(_("vis_" + VIS_KEY.get(v, v)), v)
        if not self.edit:  # Friendica: my circles after the visibilities
            for value, label in rules.circle_choices(self.core):
                self.vis.addItem(label, value)
        self._row_or_away(row, self.vis, "visibility")
        self.lang = QComboBox()
        self.lang.setToolTip(_("lang_tip"))
        self.lang.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._fill_languages()
        self._row_or_away(row, self.lang, "language")
        self.later_btn = QPushButton(_("schedule"))
        self.later_btn.setObjectName("tool")
        # the theme's clock, not the glyph ⏰: drawn from an emoji font, taller than the
        # others, it made the button stand out of its row (a tester's screenshot, 01.12)
        from . import icons
        icons.dress(self.later_btn, "clock", self.win.theme, words=_("schedule"))
        # the clock no taller than the words: a 16 px one made the button 2 px taller than
        # its row where the font's line is 14 (CI, 01.12)
        line = self.later_btn.fontMetrics().height()
        self.later_btn.setIconSize(QSize(min(16, line), min(16, line)))
        self.later_btn.setToolTip(_("schedule_tip"))
        self.later_btn.clicked.connect(self.ask_schedule)
        self.later_btn.setVisible(not self.edit and self.core.cfg["post"].get("schedule", True))
        row.addWidget(self.later_btn)

        acts_w = QWidget()
        row = QHBoxLayout(acts_w)
        row.setContentsMargins(0, 0, 0, 0)
        # ⋯ — the rare things: this draft set aside, the ones waiting, thrown away, closed
        self.more_btn = QPushButton("⋯")
        self.more_btn.setObjectName("tool")
        self.more_btn.setToolTip(_("compose_more_tip"))
        self.more_menu = QMenu(self.more_btn)
        # "New draft": the new post's text set aside (Drafts), the editor clean
        self.shelve_btn = self.more_menu.addAction(_("draft_shelve"), self.shelve)
        self.shelve_btn.setToolTip(_("draft_shelve_tip"))
        self.shelve_btn.setVisible(self._shelvable())
        # "Drafts (N)": the ones set aside, right here (they were in the ≡ menu only)
        self.drafts_btn = self.more_menu.addAction(
            "", lambda: self.win.open_place("drafts"))
        self.drafts_btn.setToolTip(_("drafts_waiting_tip"))
        self.more_menu.addSeparator()
        self.discard_btn = self.more_menu.addAction(_("discard"), self.discard)
        self.close_act = self.more_menu.addAction(_("close") + " (Esc)", self.reject)
        self.close_act.setToolTip(_("close_tip"))
        self.more_menu.setToolTipsVisible(True)
        self.more_btn.clicked.connect(lambda: self.more_menu.exec(
            self.more_btn.mapToGlobal(self.more_btn.rect().topLeft())
            - QPoint(0, self.more_menu.sizeHint().height())))
        self._row_or_away(row, self.more_btn, "more")
        self._drafts_count()
        if self.core.cfg["post"].get("preview", True):
            pv = QPushButton("👁")  # a look at it: its words in the tooltip
            pv.setObjectName("tool")
            pv.setToolTip(_("preview") + ": " + _("preview_tip"))
            self.preview_btn = pv
            pv.clicked.connect(self.preview)
            row.addWidget(pv)
        self.send_btn = QPushButton(_("send"))
        self.send_btn.setObjectName("primary")
        self.send_btn.setDefault(True)
        self.send_btn.clicked.connect(self.send)
        row.addWidget(self.send_btn)
        lay.addWidget(_Bar(tools_w, acts_w))

        from .keys import bind
        bind(self, win.cfg, "send", self.send)  # the config's key ([keys]): Ctrl+Enter

        from ..common.compose import autosave_ms
        self._autosave = QTimer(self, singleShot=True, interval=autosave_ms(win.cfg))
        self._autosave.timeout.connect(self.save_draft)
        self._load()
        if self.cw.text() or self.core.cfg["post"]["cw_field"]:
            self.cw_btn.setChecked(True)
        if attach:
            self.add_paths(attach)
        self.text.textChanged.connect(self._changed)
        self.cw.textChanged.connect(self._changed)
        self.vis.currentIndexChanged.connect(self._changed)
        self._count()
        # the title and the tip for the account it starts from; it counts too, so only
        # once the counter is there (it was called before: no editor with two accounts)
        self._from_changed()
        pct = self._size_pct()
        if pct and not self.inline:  # a window of its own: the same share of the main one
            self.resize(int(win.width() * pct / 100), int(win.height() * pct / 100))
        else:
            self.resize(720, 500)
        if self.inline:
            self._place()
        self.text.setFocus()
        if self._at is None:  # a reply's cursor stays after its mention, before the copy
            cur = self.text.textCursor()
            cur.movePosition(cur.MoveOperation.End)
            self.text.setTextCursor(cur)
        if self.invite and self.text.toPlainText() == "@":  # who to call: the list at once
            QTimer.singleShot(0, self._suggest_tags)

    def _fill_languages(self):
        """"As in settings" first, then post.languages, then post.language if it's
        not among them — each by its own name (Русский, ქართული…)."""
        from PySide6.QtCore import QLocale
        cfg = self.core.cfg["post"]
        added = list(self.core.get_state("languages_added", []) or [])
        codes = list(dict.fromkeys(cfg["languages"] + ([cfg["language"]] if cfg["language"]
                                                       else []) + added))
        self.lang.addItem(_("lang_default"), "")
        for code in codes:
            self.lang.addItem(_lang_label(code, QLocale), code)
        # one more at the bottom: any language by its code, kept for the next posts
        self.lang.addItem(_("lang_other"), OTHER_LANG)
        self.set_language(cfg["language"])
        self._lang_before = self.lang.currentIndex()
        self.lang.activated.connect(self._lang_picked)
        # spelling (core/spell.py): checked in the post's language, picked anew with it
        from .spellcheck import Spell
        self.spell = Spell(self, self.text)
        self.lang.currentIndexChanged.connect(self.spell.repick)

    def _balance(self):
        """One column while it fits the height the text has; when it doesn't (a low
        window, an attachment's strip, a poll), what is put in goes to a column on the
        other side of the text, and back when there is room again."""
        if getattr(self, "side_bar", None) is None:
            return
        bar, side = self.tool_bar, self.side_bar
        marks = [b for b in bar.buttons.values()]
        ins = [b for b in self.inserts if not b.isHidden()]
        sp = bar.layout().spacing()
        need = sum(b.minimumSize().height() for b in marks + ins) + 1 \
            + sp * (len(marks) + len(ins))  # (the line is one more, a gap each)
        # the room: the window's height less what stands over and under that row
        rest = self.layout().minimumSize().height() - max(
            self.text.minimumSizeHint().height(), bar.minimumSizeHint().height(),
            side.minimumSizeHint().height() if side.isVisibleTo(self) else 0)
        split = need > self.height() - rest
        if split == self._split:
            return
        self._split = split
        for b in [self._bar_line] + self.inserts:
            bar.layout().removeWidget(b)
        if split:
            self._bar_line.hide()
            col = side.layout()
            for i, b in enumerate(self.inserts):
                col.insertWidget(i, b)
            side.show()
        else:
            side.hide()
            at = bar.layout().count() - 1  # before the stretch
            for b in [self._bar_line] + self.inserts:
                bar.layout().insertWidget(at, b)
                at += 1
            self._bar_line.show()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._balance()

    def _insert(self, name, glyph, tip, checkable=False):
        """A button of the bar by the text: the theme's picture (or its glyph), its
        words in the tooltip."""
        from PySide6.QtWidgets import QToolButton

        from . import icons
        b = QToolButton()
        b.setObjectName("tool")
        b.setAutoRaise(True)
        b.setCheckable(checkable)
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        icons.dress(b, name, self.win.theme, glyph=glyph)
        return b

    def _build_inserts(self):
        """What is put into the post, for the bar by the text: a file, an emoji, a
        poll, a warning — pictures of one size, the words in their tooltips."""
        self.attach_btn = self._insert("attach", "📎\ufe0e", _("attach"))
        self.attach_btn.clicked.connect(self.attach)
        if self.edit:  # an edit changes words; pictures and who sees it stay as they were
            self.attach_btn.setEnabled(False)
            self.attach_btn.setToolTip(_("edit_media_kept"))
            self.setAcceptDrops(False)
        self.emoji_btn = self._insert("emoji", "☺", _("emoji_pick_tip"))
        self.emoji_btn.clicked.connect(self.pick_emoji)
        self.poll_btn = self._insert("poll", "📊\ufe0e", _("poll_add") + ": "
                                     + _("poll_add_tip"), checkable=True)
        self.poll_btn.toggled.connect(self._toggle_poll)
        self.poll_btn.setVisible(not self.edit and rules.poll_offered(self.core))
        self.cw_btn = self._insert("warning", "⚠", _("cw_add") + ": " + _("cw_add_tip"),
                                   checkable=True)
        self.cw_btn.toggled.connect(self._toggle_cw)
        self._all_inserts = (self.attach_btn, self.emoji_btn, self.poll_btn, self.cw_btn)

    def _row_or_away(self, row, widget, word):
        """The widget into the bottom row — or, with post.editor_parts leaving `word`
        out, kept as a hidden child: it still holds the value (who sees it, the language)."""
        if editorparts.part_on(self.win.cfg, word):
            row.addWidget(widget)
        else:
            widget.setParent(self)
            widget.hide()

    def _pics_menu(self):
        menu = QMenu(self)
        for choice, label in rules.picture_menu(self.core.cfg):
            a = menu.addAction(label, lambda c=choice: self.set_pictures(c))
            a.setCheckable(True)
            a.setChecked(choice == self.pictures)
        menu.addSeparator()
        menu.addAction(_("pics_own"), self._pics_own)
        menu.exec(self.pics_btn.mapToGlobal(self.pics_btn.rect().bottomLeft()))

    def _pics_own(self):
        from PySide6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getText(self, _("pics_own").rstrip("…"), _("pics_own_q"),
                                        text=self.pictures)
        if not ok:
            return
        text = " ".join((text or "").split())
        if text and rules.picture_choice(self.core.cfg, text) is None:
            self.hint.setText(_("pics_bad", text=text), True)
            return
        self.set_pictures(text)

    def set_pictures(self, choice):
        """This post's pictures: a preset's name, one's own ("jpeg 70 480"), "" — as set."""
        self.pictures = choice or ""
        self.pics_btn.setText(_("pics_choice",
                                name=rules.picture_label(self.core.cfg, self.pictures)))
        self._changed()

    def _language(self):
        code = self.lang.currentData()
        return "" if code == OTHER_LANG else code

    def _lang_picked(self, i):
        if self.lang.itemData(i) != OTHER_LANG:
            self._lang_before = i
            return
        from PySide6.QtCore import QLocale
        from PySide6.QtWidgets import QInputDialog
        code, ok = QInputDialog.getText(self, _("lang_other_title"), _("lang_other_ask"))
        code = (code or "").strip().lower()
        if not ok or not re.fullmatch(r"[a-z]{2,3}(-[a-z0-9]{2,8})?", code):
            self.lang.setCurrentIndex(self._lang_before)
            return
        if self.lang.findData(code) < 0:
            self.lang.insertItem(self.lang.count() - 1, _lang_label(code, QLocale), code)
            added = list(self.core.get_state("languages_added", []) or [])
            if code not in added:
                self.core.set_state("languages_added", added + [code])
                log.info("compose: language %s added to the list", code)
        self.set_language(code)
        self._lang_before = self.lang.currentIndex()

    def set_language(self, code):
        i = self.lang.findData(code or "")
        if i < 0 and code:
            self.lang.addItem(code, code)
            i = self.lang.count() - 1
        self.lang.setCurrentIndex(max(i, 0))

    # ---- quoting --------------------------------------------------------------------
    def insert_quote(self, text, whole=False, at_end=False):
        """Put `text` in as a quote (post.quote_prefix) where the cursor is (at_end: after
        what's there), the cursor after it, ready for the answer."""
        q = quote_lines(text, self.core.cfg["post"].get("quote_prefix", "> ") or "> ",
                        strip_mentions=whole)
        if not q:
            return
        cur = self.text.textCursor()
        if at_end:
            cur.movePosition(QTextCursor.MoveOperation.End)
        head = QTextCursor(cur)  # the text up to the cursor (positions aren't str indexes)
        head.clearSelection()
        head.movePosition(QTextCursor.MoveOperation.Start, QTextCursor.MoveMode.KeepAnchor)
        before = head.selectedText().replace("\u2029", "\n")
        cur.insertText(join_quote(before, q) + q)
        self.text.setTextCursor(cur)
        self.text.ensureCursorVisible()
        self.raise_()
        self.activateWindow()
        self.text.setFocus()

    def _as_post(self, x):
        if x is None:
            return None
        if isinstance(x, (Post, Share)):
            return real(x)
        return real(self.core.entry(x))  # a stored status

    # ---- drafts -------------------------------------------------------------------
    def _load(self):
        self._at = None  # where the cursor starts (a reply's, past its mention), else the end
        if self.edit:
            self._load_edit()
            return
        st = rules.start(self.core, self.key, self.reply_to, self.start_text, self.invite)
        self.text.setPlainText(st.text)
        self._at = st.cursor
        if st.cursor is not None:  # a reply: after the mention, before the copy
            from ..common import markup as cmarkup
            c = self.text.textCursor()
            c.setPosition(cmarkup.utf16(st.text, st.cursor))
            self.text.setTextCursor(c)
        self.cw.setText(st.cw)
        if st.language is not None:
            self.set_language(st.language)
        for path, desc, *rest in st.media:
            if Path(path).exists():
                cover = rest[1] if len(rest) > 1 and rest[1] and Path(rest[1]).exists() \
                    else None
                self._add_media(path, desc, rest[0] if rest else None, cover)
        self.sensitive_btn.setChecked(st.sensitive)
        self.title.setText(st.title)
        if st.pictures:
            self.set_pictures(st.pictures)
        if st.poll:
            # to be taken off where the server has none (its place may be off: editor_parts)
            self.poll_btn.setVisible(self.poll_btn in self.inserts)
            self.poll_btn.setChecked(True)
            for e, text in zip(self.poll_options, st.poll.get("options", []), strict=False):
                e.setText(text)
            i = self.poll_time.findData(st.poll.get("expires_in"))
            if i >= 0:
                self.poll_time.setCurrentIndex(i)
            self.poll_multiple.setChecked(bool(st.poll.get("multiple")))
        if st.hint:
            self.hint.setText(_(st.hint))
        at = self.vis.findData(st.visibility)  # (a circle too; one not here: the narrowest)
        self.vis.setCurrentIndex(at if at >= 0 else len(VISIBILITIES) - 1)
        self.initial = self._snapshot()

    def _shelvable(self):
        return bool(self.core.shelvable(self.key)
                    and self.core.cfg["post"].get("drafts_place", True))

    def _clear_state(self):
        """Text, warning, pictures, poll back to nothing (the visibility stays)."""
        self.text.clear()
        self.cw.clear()
        self.title.clear()
        self.media.clear()
        self.poll_btn.setChecked(False)
        for e in self.poll_options:
            e.clear()
        self.poll_multiple.setChecked(False)
        self.sensitive_btn.setChecked(False)
        if not self.core.cfg["post"]["cw_field"]:
            self.cw_btn.setChecked(False)

    def reload(self, text=""):
        """Show again what the store holds under this editor's key (a draft moved into
        "new" by Drafts → Open), without saving what stood here over it."""
        self._autosave.stop()
        rules.spare(self.core, self.key, self._snapshot())
        self.start_text = text
        self._clear_state()
        self._load()
        if self.cw.text():
            self.cw_btn.setChecked(True)
        self._autosave.stop()
        if self._at is None:
            self.text.moveCursor(QTextCursor.MoveOperation.End)
        self.text.setFocus()

    def shelve(self):
        """"New draft": keep this one in Drafts and start with a clean editor."""
        if self.on_way or self.sent:  # (the core has it: there's nothing here to keep)
            return
        self._autosave.stop()
        self.save_draft(keep=True)
        new = self.core.shelve_draft(self.key)
        if not new and self.text.toPlainText().strip():
            return  # (not kept: not cleared either)
        self._clear_state()
        self.initial = self._snapshot()
        self._autosave.stop()
        self.hint.setText(_("draft_shelved") if new else "")
        self._drafts_count()
        self.text.setFocus()

    def _drafts_count(self):
        """How many drafts wait besides this one (the core's count): none — no button."""
        n = self.core.drafts_waiting(self.key)
        self.drafts_btn.setText(_("drafts_waiting", n=n))
        self.drafts_btn.setVisible(n > 0)
        self.more_btn.setText(f"⋯ {n}" if n else "⋯")  # (they wait: said on the button)

    def pick_emoji(self):
        """The picker: a click puts the emoji where the cursor is."""
        old = getattr(self, "emoji_picker", None)
        try:
            if old is not None and old.isVisible():
                old.raise_()
                return
        except RuntimeError:
            pass
        from .emoji import EmojiPicker
        self.emoji_picker = EmojiPicker(self, self.win, self._put_emoji)
        self.emoji_picker.show()

    def _put_emoji(self, s):
        self.text.insertPlainText(s)
        self.text.setFocus()

    def _load_edit(self):
        for m in self.edit.media:  # their words and focus can change; they stay
            self._add_remote(m)
        v = self.edit.visibility
        self.vis.setCurrentIndex(VISIBILITIES.index(v) if v in VISIBILITIES else 2)
        self.set_language(self.edit.lang or "")
        self.lang.setEnabled(False)
        self.vis.setEnabled(False)
        self.vis.setToolTip(_("edit_media_kept"))
        d = self.core.get_draft(self.key)
        if d:
            self.text.setPlainText(d.get("text", ""))
            self.cw.setText(d.get("cw", ""))
            self.hint.setText(_("draft_restored"))
            self.initial = self._snapshot()
            return
        self.text.setEnabled(False)
        self.hint.setText(_("loading"))

        def got(src):
            text, warning = src
            self.text.setEnabled(True)
            self.text.setPlainText(text)
            self.cw.setText(warning)
            if self.cw.text():
                self.cw_btn.setChecked(True)
            self.hint.setText(_("edit_hint"))
            self.initial = self._snapshot()
            self.text.setFocus()
        self.initial = self._snapshot()
        self.win.bridge.call(self.core.source(self.edit), ok=got,
                             fail=lambda e: (self.text.setEnabled(True),
                                             self.hint.setText(_("load_failed", err=e), True)))

    def _snapshot(self):
        return rules.snapshot(self.text.toPlainText(), self.cw.text(), self.vis.currentData(),
                              self._media_list(), self._language(),
                              self.sensitive_btn.isChecked(), self.poll_data(),
                              self.pictures, self.title.text())

    # ---- a poll -------------------------------------------------------------------
    POLL_TIMES = rules.POLL_TIMES

    def _build_poll(self, lay):
        self.poll_box = QWidget()
        self.poll_box.setObjectName("pollEditor")
        v = QVBoxLayout(self.poll_box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        self.poll_options = []
        for i in range(max(2, self.core.caps.max_poll_options)):
            e = QLineEdit()
            e.setPlaceholderText(_("poll_option", n=i + 1))
            e.textChanged.connect(lambda _t: self._changed())
            v.addWidget(e)
            self.poll_options.append(e)
        h = QHBoxLayout()
        self.poll_time = QComboBox()
        for secs, key in self.POLL_TIMES:
            self.poll_time.addItem(_(key), secs)
        self.poll_time.setCurrentIndex(4)  # a day
        self.poll_time.currentIndexChanged.connect(lambda _i: self._changed())
        h.addWidget(self.poll_time)
        self.poll_multiple = QCheckBox(_("poll_several"))
        self.poll_multiple.toggled.connect(lambda _on: self._changed())
        h.addWidget(self.poll_multiple)
        h.addStretch(1)
        v.addLayout(h)
        self.poll_box.setVisible(False)
        lay.addWidget(self.poll_box)

    def _toggle_poll(self, on):
        QTimer.singleShot(0, self._balance)
        self.poll_box.setVisible(on)
        if on:
            self.poll_options[0].setFocus()
        self._media_or_poll()
        self._changed()

    def _media_or_poll(self):
        """A server takes pictures or a poll, not both: one closes the other's door."""
        if not hasattr(self, "edit_pic_btn"):
            return  # still being built
        has_media = bool(self._media_list())
        self.poll_btn.setEnabled(not has_media and not self.edit)
        self.sensitive_btn.setVisible(has_media)
        self.edit_pic_btn.setVisible(
            self._picture_edit_on() and any(self._can_edit(self.media.item(i))
                                            for i in range(self.media.count())))
        if getattr(self, "attach_btn", None) is not None:
            self.attach_btn.setEnabled(not self.poll_btn.isChecked() and not self.edit)

    def poll_data(self):
        if not getattr(self, "poll_btn", None):
            return None
        return rules.poll_data(self.poll_btn.isChecked(), [e.text() for e in self.poll_options],
                               self.poll_time.currentData(), self.poll_multiple.isChecked())

    def _changed(self):
        self._count()
        self._media_or_poll()
        self._autosave.start()

    # ---- completing #tags and @people -----------------------------------------------
    def _token_at_cursor(self):
        return self.completion.token()

    # (kept for the name the tests know it by)
    def _suggest_tags(self):
        self.completion.suggest()

    def _put_tag(self, label):
        self.completion.put(label)

    def put_by(self):
        """Closed to make room for another post under the same draft: the text kept."""
        if self.on_way:
            return  # the core has it, under a name of its own
        self.save_draft(keep=True)
        self._leave()

    def save_draft(self, keep=False):
        """keep: whatever post.drafts_autosave says (it is being sent, or put by)."""
        if self.sent or self.on_way:  # (the core has it: the key is anybody's meanwhile)
            return
        snap = self._snapshot()
        kept = bool(self.core.get_draft(self.key))
        if snap == self.initial and (kept or not keep):
            return  # opened, not touched: not written anew
        what = rules.keep(snap, self.initial, kept)
        if what == "skip":
            return
        if what == "delete":
            self.core.delete_draft(self.key)
            self.initial = {}  # the same words typed anew are new: no draft has them
            return
        self.core.save_draft(self.key, snap, keep=keep)
        if keep or self.core.cfg["post"]["drafts_autosave"]:
            self.initial = snap  # this is what is kept now
        if self.core.cfg["post"]["drafts_autosave"]:
            self.hint.setText(_("draft_saved"))

    def discard(self):
        if QMessageBox.question(self, _("discard_q_title"), _("discard_q")) \
                == QMessageBox.StandardButton.Yes:
            self.core.delete_draft(self.key)
            self.sent = True  # nothing to keep
            self._leave()

    def _toggle_cw(self, on):
        self.cw.setVisible(on)
        QTimer.singleShot(0, self._balance)
        if on:
            self.cw.setFocus()
        elif self.cw.text():
            self.cw.clear()  # hiding the field drops the warning
            self.text.setFocus()

    # ---- drag & drop, paste -----------------------------------------------------------
    def _accepts(self, mime):
        return bool(media_paths(mime)) or mime.hasImage()

    def _take(self, mime):
        paths = media_paths(mime)
        if not paths and mime.hasImage():
            img = QImage(mime.imageData())
            saved = save_image(self.core, img) if not img.isNull() else None
            paths = [saved] if saved else []
        if paths:
            self.add_paths(paths)
        return bool(paths)

    def _place_counter(self):
        c, t = getattr(self, "counter", None), self.text
        if c is None:
            return
        c.adjustSize()
        bar = t.verticalScrollBar()
        right = bar.width() if bar.isVisible() else 0
        c.move(max(0, t.width() - c.width() - right - 10), max(0, t.height() - c.height() - 6))
        c.raise_()

    def eventFilter(self, obj, e):
        if self.inline and self._grip(obj, e):  # the title strip dragged
            return True
        t = e.type()
        if obj in getattr(self, "_grips", ()):  # (watched before the text box is made)
            return False
        if obj is self.text and t == QEvent.Type.Resize:
            self._place_counter()
        if self.inline and obj is self.win and t == QEvent.Type.Resize:
            self._place()  # the panel follows the window
            return False
        if t in (QEvent.Type.DragEnter, QEvent.Type.DragMove) and self._accepts(e.mimeData()):
            e.acceptProposedAction()
            return True
        if t == QEvent.Type.Drop and self._accepts(e.mimeData()):
            e.acceptProposedAction()
            self._take(e.mimeData())
            return True
        if t == QEvent.Type.KeyPress and e.matches(QKeySequence.StandardKey.Paste):
            mime = QGuiApplication.clipboard().mimeData()
            if (media_paths(mime) or (mime.hasImage() and not mime.hasText())) and \
                    self._take(mime):
                return True
        return super().eventFilter(obj, e)

    def dragEnterEvent(self, e):
        if self._accepts(e.mimeData()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        if self._take(e.mimeData()):
            e.acceptProposedAction()

    # ---- media --------------------------------------------------------------------
    def _media_list(self):
        """[path, description(, focus(, cover))] of the files to upload (not the
        attachments of a post being edited: those are the server's already)."""
        out = []
        for i in range(self.media.count()):
            it = self.media.item(i)
            if it.data(ROLE_REMOTE):
                continue
            entry = [it.data(Qt.ItemDataRole.UserRole), it.data(Qt.ItemDataRole.UserRole + 1)]
            focus = it.data(Qt.ItemDataRole.UserRole + 2)
            cover = it.data(ROLE_COVER)
            if focus or cover:
                entry.append(list(focus) if focus else None)
            if cover:
                entry.append(cover)
            out.append(entry)
        return out

    def media_changes(self):
        """Edit: {media id: (description, focus)} of the post's attachments whose words or
        focus point were changed here."""
        out = {}
        for i in range(self.media.count()):
            it = self.media.item(i)
            mid = it.data(ROLE_REMOTE)
            if not mid:
                continue
            desc = it.data(Qt.ItemDataRole.UserRole + 1) or ""
            focus = it.data(Qt.ItemDataRole.UserRole + 2)
            if _was(desc, focus) != it.data(ROLE_WAS):
                out[mid] = (desc, tuple(focus) if focus else None)
        return out

    def _is_covered(self, it):
        path = it.data(Qt.ItemDataRole.UserRole) or ""
        return not it.data(ROLE_REMOTE) and Path(path).suffix.lower() in COVERED_EXT

    def pick_cover(self, path=None):
        """A cover for the chosen video or sound (or the first one): path, or asked."""
        items = [self.media.item(i) for i in range(self.media.count())]
        chosen = [it for it in self.media.selectedItems() if self._is_covered(it)]
        it = (chosen or [x for x in items if self._is_covered(x)] or [None])[0]
        if it is None:
            return
        if path is None:
            last = self.core.get_state("last_media_dir", str(Path.home()))
            path, _f = QFileDialog.getOpenFileName(self, _("media_cover"), last,
                                                   f"{_('media_files')} ({COVER_FILTER})")
        if path:
            it.setData(ROLE_COVER, path)
            self._label_item(it)
            self._changed()

    def _add_remote(self, m):
        """An attachment of the post being edited: its description (and a picture's focus
        point, its preview being at hand) can be changed; it can't go or be replaced."""
        it = QListWidgetItem("")
        local = self.win.images.local(m.preview or m.url) if m.kind == "image" else None
        if local:
            it.setIcon(QIcon(local))
        it.setData(Qt.ItemDataRole.UserRole, local or "")
        it.setData(Qt.ItemDataRole.UserRole + 1, m.alt)
        it.setData(Qt.ItemDataRole.UserRole + 2, list(m.focus) if m.focus else None)
        it.setData(ROLE_REMOTE, m.ref.id)
        it.setData(ROLE_WAS, _was(m.alt, m.focus))
        self._label_item(it)
        self.media.addItem(it)

    def add_paths(self, paths):
        """Files in as attachments (a drop, a paste). An edit takes none (it sends no new
        pictures: shown, they went nowhere): it says so instead."""
        if self.edit:
            if paths:
                self.hint.setText(_("edit_media_kept"))
            return
        known = {m[0] for m in self._media_list()}
        paths = [p for p in paths if p not in known]
        left = self.core.caps.max_media - self.media.count()
        if len(paths) > left:
            self.hint.setText(_("media_limit", n=self.core.caps.max_media), True)
        for p in paths[:max(left, 0)]:
            self._add_media(p)
        if paths:
            self._changed()

    def _add_media(self, path, desc="", focus=None, cover=None):
        it = QListWidgetItem(QIcon(path), "")
        it.setData(Qt.ItemDataRole.UserRole, path)
        it.setData(Qt.ItemDataRole.UserRole + 1, desc)
        it.setData(Qt.ItemDataRole.UserRole + 2, list(focus) if focus else None)
        it.setData(ROLE_COVER, cover or None)
        self._label_item(it)
        self.media.addItem(it)
        self._media_or_poll()

    def _label_item(self, it):
        name = Path(it.data(Qt.ItemDataRole.UserRole) or "").name
        desc = it.data(Qt.ItemDataRole.UserRole + 1)
        cover = it.data(ROLE_COVER)
        it.setText((_("alt_set") if desc else _("no_alt"))
                   + ("\n" + _("media_cover_set", name=Path(cover).name) if cover else ""))
        it.setToolTip(f"{name}\n{desc}" if desc else f"{name}\n{_('media_tip')}")

    def attach(self):
        left = self.core.caps.max_media - self.media.count()
        if left <= 0:
            self.hint.setText(_("media_limit", n=self.core.caps.max_media), True)
            return
        last = self.core.get_state("last_media_dir", str(Path.home()))
        paths, _f = QFileDialog.getOpenFileNames(self, _("attach"), last,
                                                 f"{_('media_files')} ({MEDIA_FILTER});;* (*)")
        if paths:
            self.core.set_state("last_media_dir", str(Path(paths[0]).parent))
            self.add_paths(paths)

    def detach(self):
        for it in self.media.selectedItems():
            self.media.takeItem(self.media.row(it))
        self._changed()

    def _picture_edit_on(self):
        """post.picture_edit_button (and the editor itself): the button by the pictures."""
        from ..common import imageedit
        return imageedit.button_on(self.core.cfg)

    def _edit_folder(self, it):
        """Where the edited copy of the attachment `it` goes; None: it can't be edited."""
        from ..common import imageedit
        return imageedit.edit_folder(self.core.cfg, self.core.paths.cache_dir,
                                     it.data(Qt.ItemDataRole.UserRole),
                                     remote=bool(it.data(ROLE_REMOTE)))

    def _can_edit(self, it):
        return self._edit_folder(it) is not None

    def _thumb_menu_at(self, pos):
        it = self.media.itemAt(pos)
        if it is not None:
            self.media.setCurrentItem(it)
            self._thumb_menu(it).exec(self.media.viewport().mapToGlobal(pos))

    def _thumb_menu(self, it):
        """The right-click menu of an attached picture: its description, the editor."""
        menu = QMenu(self.media)
        menu.addAction(_("alt_title") + "…").triggered.connect(
            lambda: self.edit_description(it))
        if self._can_edit(it):
            act = menu.addAction(_("img_edit"))
            act.setToolTip(_("img_edit_tip"))
            act.triggered.connect(lambda: self.edit_picture(it))
        return menu

    def edit_picture(self, it=None):
        """The picture editor straight away, on `it` — else the selected attachment, else
        the first one that can be edited; done — the attachment is its edited copy."""
        from ..common import imageedit
        from .imageedit import ImageEditDialog
        if it is None:
            its = [self.media.item(i) for i in range(self.media.count())]
            its = [x for x in its if self._can_edit(x)]
            it = next((x for x in self.media.selectedItems() if x in its), None) \
                or (its[0] if its else None)
        if it is None or not self._can_edit(it):
            return None
        self.media.setCurrentItem(it)
        path, folder = it.data(Qt.ItemDataRole.UserRole), self._edit_folder(it)
        dlg = ImageEditDialog(self, path)

        def done():
            new = imageedit.apply(path, dlg.edit(), folder)
            if new == path:
                return
            it.setData(Qt.ItemDataRole.UserRole, new)
            it.setData(Qt.ItemDataRole.UserRole + 2, None)  # a crop moved the focus point
            it.setIcon(QIcon(new))
            self._label_item(it)
            self._changed()
        dlg.accepted.connect(done)
        self.picture_editor = dlg
        dlg.open()
        return dlg

    def edit_description(self, it):
        """The picture's description and (post.focus_point) its focus point: a click on
        the picture puts the cross where the main thing is."""
        from .focus import FocusDialog
        dlg = FocusDialog(self, it.data(Qt.ItemDataRole.UserRole),
                          it.data(Qt.ItemDataRole.UserRole + 1) or "",
                          it.data(Qt.ItemDataRole.UserRole + 2),
                          with_focus=self.core.cfg["post"].get("focus_point", True),
                          edit_folder=self._edit_folder(it))  # post.picture_editor

        def done():
            if dlg.path != it.data(Qt.ItemDataRole.UserRole):  # edited: its copy goes
                it.setData(Qt.ItemDataRole.UserRole, dlg.path)
                it.setIcon(QIcon(dlg.path))
            it.setData(Qt.ItemDataRole.UserRole + 1, dlg.description())
            it.setData(Qt.ItemDataRole.UserRole + 2, dlg.focus)
            self._label_item(it)
            self._changed()
        dlg.accepted.connect(done)
        self.focus_dialog = dlg
        dlg.open()
        return dlg

    # ---- preview ----------------------------------------------------------------------
    def preview(self):
        """How it will look: Markdown made into text the way a Markdown server does (when
        this one is), the CW, who sees it, each post of a chain, the pictures; Send or
        back to editing from here."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser

        text = self.text.toPlainText().strip()
        parts = chain_parts(text) if self.core.cfg["post"].get("chain", True) else [text]
        parts = parts or [text]
        dlg = QDialog(self)
        dlg.setWindowTitle(_("preview"))
        dlg.resize(min(720, self.win.width() - 80), min(600, self.win.height() - 80))
        lay = QVBoxLayout(dlg)
        head = " · ".join(x for x in (
            self.vis.currentText(), self.lang.currentText() if self._language() else "",
            _("chain_count", n=len(parts)) if len(parts) > 1 else "",
            _("preview_media", n=self.media.count()) if self.media.count() else "",
            _("preview_md") if self.core.markdown else _("preview_plain")) if x)
        info = QLabel(head)
        info.setObjectName("meta")
        info.setWordWrap(True)
        lay.addWidget(info)
        for i, part in enumerate(parts):
            if self.cw.text().strip():
                cw = QLabel("⚠ " + esc(self.cw.text().strip()))
                cw.setWordWrap(True)
                lay.addWidget(cw)
            view = QTextBrowser()
            view.setOpenExternalLinks(False)
            if self.core.markdown:
                view.setMarkdown(part)
            else:
                view.setPlainText(part)
            lay.addWidget(view, 1)
            if i < len(parts) - 1:
                lay.addWidget(QLabel("↳"))
        box = QDialogButtonBox()
        send = box.addButton(_("send"), QDialogButtonBox.ButtonRole.AcceptRole)
        box.addButton(_("preview_back"), QDialogButtonBox.ButtonRole.RejectRole)
        box.rejected.connect(dlg.reject)
        send.clicked.connect(lambda: (dlg.accept(), self.send()))
        lay.addWidget(box)
        dlg.open()
        return dlg

    # ---- sending --------------------------------------------------------------------
    def _count(self):
        # the server's limit — of the account it goes from (all accounts in one, 08.11)
        limit = self.core.post_limit(
            self.from_box.currentData() if self.from_box is not None else None, self.reply_to)
        c = rules.count(self.text.toPlainText(), self.cw.text(), limit,
                        self.core.cfg, reply_to=self.reply_to,
                        visibility=self.vis.currentData() or "", me=self.core.me)
        self.newcomer.setVisible(bool(c.newcomers))
        if c.newcomers:
            self.newcomer.setText(_("dm_newcomer_typed", who=", ".join(c.newcomers)))
        if c.parts > 1:  # a chain: each part counts on its own
            self.counter.setText(_("chain_count", n=c.parts) + f" · {c.n} / {c.limit}")
        else:
            self.counter.setText(f"{c.n} / {c.limit}")
        # post.char_counter: the count itself, or — over the limit with no count — a line
        self.counter.setVisible(editorparts.counter_shown(self.core.cfg, c))
        said = editorparts.over_warning(self.core.cfg, c)
        self.over.setText(said)
        self.over.setVisible(bool(said))
        over = "true" if c.over else "false"
        self._place_counter()
        if self.counter.property("over") != over:
            self.counter.setProperty("over", over)
            self.counter.style().unpolish(self.counter)
            self.counter.style().polish(self.counter)
        if self.core.cfg["post"]["camelcase_hint"]:
            flat = c.flat_tags
            self.camel.setVisible(bool(flat))
            if flat:
                self.camel.setText(_("camel_hint", tags=", ".join("#" + t for t in flat[:3])))
        has_media = self.media.count() > 0
        self.media.setVisible(has_media)
        was = self.media_box.isVisibleTo(self)
        self.media_box.setVisible(has_media)
        QTimer.singleShot(0, self._balance)  # (the text is another height now)
        if self.inline and has_media != was and self.isVisible():
            self._place()  # the strip is a row more: the panel as high as it needs
        self.detach_btn.setVisible(has_media and not self.edit)  # an edit keeps them all
        self.cover_btn.setVisible(any(self._is_covered(self.media.item(i))
                                      for i in range(self.media.count())))

    def ask_schedule(self):
        """When to send it: the server keeps the post and sends it then."""
        from PySide6.QtCore import QDateTime
        from PySide6.QtWidgets import QDateTimeEdit, QDialogButtonBox
        dlg = QDialog(self)
        dlg.setWindowTitle(_("schedule"))
        v = QVBoxLayout(dlg)
        when = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600))
        when.setCalendarPopup(True)
        when.setMinimumDateTime(QDateTime.currentDateTime().addSecs(300))
        when.setDisplayFormat("dd.MM.yyyy HH:mm")
        v.addWidget(QLabel(_("schedule_when")))
        v.addWidget(when)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        ok = buttons.addButton(_("schedule_ok"), QDialogButtonBox.ButtonRole.AcceptRole)
        ok.setObjectName("primary")
        buttons.rejected.connect(dlg.reject)
        ok.clicked.connect(dlg.accept)
        v.addWidget(buttons)
        self.schedule_dialog = dlg
        dlg.accepted.connect(lambda: self.send(
            scheduled_at=when.dateTime().toUTC().toString("yyyy-MM-ddTHH:mm:ss.zzzZ")))
        dlg.open()
        return dlg

    def _from_changed(self, *_a):
        """The title says whom it goes from; a reply from another account says how."""
        if self.from_box is None:
            return
        handle = self.from_box.currentText()
        self._count()  # another server: its limit
        base = self.windowTitle().split(" · ")[0]
        self.setWindowTitle(f"{base} · {handle}")
        key = self.from_box.currentData()
        if self.reply_to is not None and key != self._from_first:
            acct = handle.split(" ", 1)[-1]
            self.from_box.setToolTip(_("post_from_other", acct=acct))
        else:
            self.from_box.setToolTip(_("post_from_tip"))

    def send(self, scheduled_at=None, alt_checked=False, lang_checked=False):
        if not self.send_btn.isEnabled():  # one is on its way: the key pressed again
            return  # (the button was dead, the shortcut wasn't — two posts, 24.11)
        text = self.text.toPlainText().strip()
        media = [tuple(m) for m in self._media_list()]
        # made to fit the server, and lighter by its kind (post.resize_images, photo_*,
        # png_*): one rule for every editor
        media = rules.fit_media(media, self.core.cfg, self.core.caps,
                                self.core.paths.cache_dir, _QtImages,
                                pictures=self.pictures)
        if not text and not media and not (self.edit and self.media_changes()):
            return
        bare = [i for i in range(self.media.count())
                if not self.media.item(i).data(Qt.ItemDataRole.UserRole + 1)
                and not self.media.item(i).data(ROLE_REMOTE)]
        if bare and not alt_checked and not self.edit and \
                self.core.cfg["post"].get("alt_reminder", True):
            self._ask_alt(bare, scheduled_at)
            return
        said = None if lang_checked or self.edit else \
            lang_mismatch(self.core.cfg, text, self._language())
        if said:  # post.lang_check: the text reads as another language
            self._ask_lang(said, scheduled_at)
            return
        self.save_draft(keep=True)  # whatever happens next, the text is safe
        log.info("send: %s, reply to %s, %s, language %s, %d chars, %d pictures",
                 "edit" if self.edit else "post", self.reply_to.id if self.reply_to else "-",
                 self.vis.currentData(), self._language() or "-", len(text), len(media))
        self._autosave.stop()
        self.on_way = True
        self.text.setReadOnly(True)  # what was typed now would go with the editor
        self.send_btn.setEnabled(False)
        self.send_btn.setText(_("sending"))
        if self.edit:
            changed = self.media_changes()
            fut = self.core.edit(self.edit, text, self.cw.text().strip(), draft_key=self.key,
                                 **({"media": changed} if changed else {}))
            self.win.bridge.call(fut, ok=self._edited, fail=self._failed)
            return
        vis, extra = rules.visibility_args(self.vis.currentData())
        if not self.title.isHidden() and self.title.text().strip():
            extra["title"] = self.title.text().strip()
        fut = self.core.post(text, vis, self.reply_to,
                             self.cw.text().strip(), media=media, draft_key=self.key,
                             **extra,
                             language=self._language(),
                             sensitive=self.sensitive_btn.isChecked(), poll=self.poll_data(),
                             quote=self.quote, scheduled_at=scheduled_at,
                             **({"account": self.from_box.currentData()}
                                if self.from_box is not None else {}))
        self.win.bridge.call(fut, ok=self._sent, fail=self._failed)
        if self.core.cfg["post"].get("send_in_background"):  # out of the way at once
            self.hide()
            self.win.statusBar().showMessage(_("sent_background"), 4000)

    def _ask_alt(self, bare, scheduled_at):
        """post.alt_reminder: a picture without a description — describe it, or send as is."""
        box = QMessageBox(QMessageBox.Icon.Question, _("alt_missing_title"),
                          _("alt_missing", n=len(bare)), parent=self)
        describe = box.addButton(_("alt_describe"), QMessageBox.ButtonRole.AcceptRole)
        anyway = box.addButton(_("alt_send_anyway"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(describe)

        def done(button):
            if button is describe:
                self.edit_description(self.media.item(bare[0]))
            elif button is anyway:
                self.send(scheduled_at, alt_checked=True)
        box.buttonClicked.connect(done)
        self.alt_box = box
        box.open()
        return box

    def _ask_lang(self, said, scheduled_at):
        """post.lang_check: the text reads as `said`, the post says otherwise — mark it
        so and send, send as is, or go back to the text."""
        title, text, switch_w, anyway_w = lang_question(
            said, self._language() or self.core.cfg["post"].get("language"))
        box = QMessageBox(QMessageBox.Icon.Question, title, text, parent=self)
        switch = box.addButton(switch_w, QMessageBox.ButtonRole.AcceptRole)
        anyway = box.addButton(anyway_w, QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(switch)

        def done(button):
            if button is switch:
                self.set_language(said)
            if button in (switch, anyway):
                self.send(scheduled_at, alt_checked=True, lang_checked=True)
        box.buttonClicked.connect(done)
        self.lang_box = box
        box.open()
        return box

    def _sent(self, st):
        self.sent = True
        try:
            if isinstance(st, Scheduled):  # (its draft is the core's to drop)
                self.win.statusBar().showMessage(
                    _("scheduled_msg", when=self.win.theme.date(st.at) if st.at else ""), 8000)
                return
            self.win.after_post(st, self.reply_to)
        finally:
            self._leave()

    def _edited(self, st):
        self.sent = True
        self.core.delete_draft(self.key)
        self.win.statusBar().showMessage(_("edited_msg"), 4000)
        self._leave()

    def _failed(self, err):
        self.on_way = False
        self.key = rules.failed_key(self.core, self.key, err, any(
            c is not self for c in self.win.editors(self.key)))
        self.text.setReadOnly(False)
        self.send_btn.setEnabled(True)
        self.send_btn.setText(_("send"))
        away = self.isHidden()
        if away:  # sent in the background (post.send_in_background): back
            self.show()
        maybe = getattr(err, "maybe_sent", False)  # no answer: the post may be out
        QMessageBox.warning(self, _("send_maybe" if maybe else "send_failed"),
                            _("sent_background_failed" if away else "send_failed_text",
                              err=err))

    # Every way out (Esc, the window's X, Close, after sending) goes through
    # reject(): QDialog.closeEvent itself calls reject(), so reject() must
    # never call close() again — that loop is what kept the window stuck.
    def reject(self):
        if not self.sent and self.send_btn.isEnabled():
            if self.core.cfg["post"]["drafts_autosave"]:
                self.save_draft()
            elif self._snapshot() != self.initial and self.text.toPlainText().strip():
                if QMessageBox.question(self, _("discard_q_title"), _("discard_q")) \
                        != QMessageBox.StandardButton.Yes:
                    return
                self.core.delete_draft(self.key)  # (kept when a send failed)
        elif not self.sent:  # still sending: out of sight, not gone — a failure brings it back
            self.hide()
            self.win.statusBar().showMessage(_("sent_background"), 4000)
            return
        self._leave()

    # ---- the inline panel: over the lanes, in the middle, following the window ------
    def _size_pct(self):
        """How big, in % of the main window: the ⤢ choice if made, else ui.compose_size
        (0: as before — at most 820 × 540)."""
        big = self.core.get_state("compose_big")
        if big:
            return BIG_PCT
        if big is False:
            return 0
        return min(100, int(self.win.cfg["ui"].get("compose_size", 0) or 0))

    def _toggle_big(self):
        self.core.set_state("compose_big", not self._size_pct())
        self._place()

    def _place(self):
        win = self.win
        pct = self._size_pct()
        if pct:
            w = max(420, int(win.width() * pct / 100) - 20)
            h = max(320, int(win.height() * pct / 100) - 20)
        else:
            w = min(820, max(420, win.width() - 80))
            h = min(540, max(320, win.height() - 120))
        # never lower than the layout needs (a column of buttons at the text's side, an
        # attachment's strip): they would overlap — as far as the window allows
        h = min(max(h, self.layout().minimumSize().height()), max(320, win.height() - 20))
        x, y = rules.panel_xy(self.core, win.width() - 20, win.height() - 20, w, h)
        self.setGeometry(x + 10, y + 10, w, h)
        self.raise_()

    def _grip(self, obj, e):
        """The title strip dragged: the panel follows; let go — the place kept for the
        next one; a double click — the middle again. True if it was the strip's."""
        if obj not in getattr(self, "_grips", ()):
            return False
        t = e.type()
        if t == QEvent.Type.MouseButtonDblClick:
            rules.panel_centred(self.core)
            self._place()
            return True
        if t == QEvent.Type.MouseButtonPress and e.button() == Qt.MouseButton.LeftButton:
            self._drag = (e.globalPosition().toPoint(), self.pos())
            return True
        if t == QEvent.Type.MouseMove and self._drag is not None:
            start, was = self._drag
            to = was + e.globalPosition().toPoint() - start
            x, y = rules.panel_moved(None, to.x() - 10, to.y() - 10, self.win.width() - 20,
                                     self.win.height() - 20, self.width(), self.height())
            self.move(x + 10, y + 10)
            return True
        if t == QEvent.Type.MouseButtonRelease and self._drag is not None:
            self._drag = None
            rules.panel_moved(self.core, self.x() - 10, self.y() - 10, self.win.width() - 20,
                              self.win.height() - 20, self.width(), self.height())
            return True
        return False

    def showEvent(self, e):
        super().showEvent(e)
        if self.inline:
            self._place()
            self.text.setFocus()

    def _leave(self):
        self._autosave.stop()
        if self.inline:
            self.win.removeEventFilter(self)
        super().reject()  # hides the dialog
        self.deleteLater()
