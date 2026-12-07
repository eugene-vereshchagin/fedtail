"""The formatting buttons over a Qt editor (post.format_bar): a row of small buttons and
their shortcuts; what each one does to the text is frontends/common/markup.py's."""

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QFont, QKeySequence, QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QToolButton, QVBoxLayout, QWidget

from ...i18n import _
from ..common import markup


def apply(edit, name):
    """Format `name` on a QPlainTextEdit's selection — one step of undo."""
    text = edit.toPlainText()
    c = edit.textCursor()
    s = markup.from_utf16(text, c.selectionStart())
    e = markup.from_utf16(text, c.selectionEnd())
    got = markup.apply(name, text, s, e)
    c.beginEditBlock()
    c.select(QTextCursor.SelectionType.Document)
    c.insertText(got.text)
    c.endEditBlock()
    c.setPosition(markup.utf16(got.text, got.start))
    c.setPosition(markup.utf16(got.text, got.end), QTextCursor.MoveMode.KeepAnchor)
    edit.setTextCursor(c)
    edit.setFocus()


def by_key(e):
    """The format a key press asks for (Ctrl+B, Ctrl+I, Ctrl+K), or None — for an editor
    that takes the keys itself: the split layout's input line, where the main window's
    own Ctrl+K would make a shortcut of the text's ambiguous (Qt then runs neither)."""
    combo = e.keyCombination()
    return next((f.name for f in markup.FORMATS
                 if f.keys and QKeySequence(f.keys)[0] == combo), None)


class _Keys(QObject):
    """Ctrl+B / Ctrl+I / Ctrl+K taken by the text itself, before any shortcut: a
    QShortcut of the text's beside the main window's own Ctrl+K (search) was ambiguous
    — Qt ran neither, the window's handler then ran its own: the editor inside the
    window sent Ctrl+K to the search box (21.11)."""

    def __init__(self, edit):
        super().__init__(edit)
        self.edit = edit
        edit.installEventFilter(self)

    def eventFilter(self, obj, e):
        t = e.type()
        if obj is self.edit and t in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            name = by_key(e)
            if name:
                e.accept()
                if t == QEvent.Type.KeyPress:
                    apply(self.edit, name)
                return True
        return False


def bar(edit, cfg, markdown, shortcuts=True):
    """The buttons for `edit` (its shortcuts work while it has the focus) — a column for
    a place at the side, a row above or below — or None when post.format_bar says there
    are none here. The widget's `place` says where it stands (common/markup.place).
    shortcuts: False — the editor takes the keys itself (by_key)."""
    where = markup.place(cfg, markdown)
    if not where:
        return None
    w = QWidget()
    w.setObjectName("formatBar")
    w.place = where
    row = (QVBoxLayout if where in markup.VERTICAL else QHBoxLayout)(w)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(2)
    w.buttons = {}
    for f in markup.FORMATS:
        b = QToolButton()
        b.setObjectName("tool")
        b.setText(f.face)
        b.setAutoRaise(True)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the selection stays in the text
        b.setToolTip(markup.tip(f, _(f.tip)))
        font = QFont(b.font())
        font.setBold(f.name == "bold")
        font.setItalic(f.name == "italic")
        font.setStrikeOut(f.name == "strike")
        b.setFont(font)
        b.clicked.connect(lambda _c=False, n=f.name: apply(edit, n))
        row.addWidget(b)
        w.buttons[f.name] = b
    if shortcuts:
        w.keys = _Keys(edit)
    row.addStretch(1)
    return w


def tools(bar_widget, cfg, buttons):
    """The editor's bar by its text — what goes INTO the post: the marks (bar(), when
    there are any here) and, after a line, `buttons` — what is put in (a file, an emoji,
    a poll, a warning). With no marks the bar is made for the buttons alone, where
    post.format_bar says (a row above the text when it says "off")."""
    from PySide6.QtWidgets import QFrame
    w = bar_widget
    if w is None:
        mode = ((cfg or {}).get("post") or {}).get("format_bar", "left")
        w = QWidget()
        w.setObjectName("formatBar")
        w.place = mode if mode in markup.PLACES else "top"
        row = (QVBoxLayout if w.place in markup.VERTICAL else QHBoxLayout)(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        row.addStretch(1)
        w.buttons = {}
    lay = w.layout()
    at = lay.count() - 1  # before the stretch
    if w.buttons:
        line = QFrame()
        line.setObjectName("barLine")
        # a hairline of the theme's border colour (theme.py), a little apart
        line.setFrameShape(QFrame.Shape.NoFrame)
        if w.place in markup.VERTICAL:
            line.setFixedHeight(1)
        else:
            line.setFixedWidth(1)
        lay.insertWidget(at, line)
        at += 1
    for b in buttons:
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the cursor stays in the text
        lay.insertWidget(at, b)
        at += 1
    # all of one size, squares: B was narrow and </> wide, the column ragged; and none
    # squeezed flat when the window is low (the text gives way)
    mine = [x for x in (lay.itemAt(i).widget() for i in range(lay.count()))
            if isinstance(x, QToolButton)]
    for x in mine:
        x.ensurePolished()
    side = max((x.sizeHint().height() for x in mine), default=0)  # (as tall as they are)
    for x in mine:
        x.setStyleSheet("padding: 0;")  # the widest face, </>, fits the square without it
        x.setFixedSize(side, side)
    return w


def put(lay, edit, bar_widget, stretch=1, other=None):
    """The text and its buttons into `lay` (a vertical layout), where the buttons
    stand: beside it (left / right) or above / below it. `other`: a second column for
    the opposite side of a column bar (hidden until it is needed)."""
    if bar_widget is None:
        lay.addWidget(edit, stretch)
        return
    where = bar_widget.place
    if where in markup.VERTICAL:
        side = QHBoxLayout()
        side.setSpacing(4)
        for x in ((bar_widget, edit, other) if where == "left" else (other, edit, bar_widget)):
            if x is not None:
                side.addWidget(x, 1 if x is edit else 0)
        lay.addLayout(side, stretch)
    elif where == "bottom":
        lay.addWidget(edit, stretch)
        lay.addWidget(bar_widget)
    else:
        lay.addWidget(bar_widget)
        lay.addWidget(edit, stretch)
