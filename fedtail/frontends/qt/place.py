"""A place of common/places.py in a window of its own — any of them, drawn as the web page,
the terminal and the phone draw it: the hint, the tabs, the rows with their buttons, the
form and its button, "more". What a button does is the place's (Places.act); what it
answers is done here the window's way: a question, a line to type, the status bar, a
thread or a profile in a tab, the browser. Collections (Mastodon 4.6) live here — and
any place the windows have no widget of their own for."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ...i18n import _
from ...model import real
from ..common.places import PLACES, Places
from .gone import clear


class PlaceDialog(QDialog):
    """One place; a button that opens another place of it goes on in the same window."""

    def __init__(self, win, name, arg="", tab=""):
        super().__init__(win)
        self.win = win
        self.view = win.ctx.view
        self.places = Places(self.view)
        self.places.editors_open = True
        self.name, self.arg, self.tab, self.cursor = name, arg, tab, ""
        self.page = None
        self.fields = {}  # name -> (kind, widget(s))
        self._buttons = {}  # a row button's act -> its widget (focus kept over a redraw)
        self._keep = None   # (scroll position, act of the pressed button) for the redraw
        self.setWindowTitle(_(PLACES.get(name, name)))
        self.resize(640, 640)
        lay = QVBoxLayout(self)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setObjectName("muted")
        lay.addWidget(self.hint)
        self.tabs = QHBoxLayout()
        lay.addLayout(self.tabs)
        scroll = self.scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        self.rows = QVBoxLayout(body)
        self.rows.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(body)
        lay.addWidget(scroll, 1)
        self.form = QVBoxLayout()
        lay.addLayout(self.form)
        # what a button answered — here, in the dialog: the main window's status bar is
        # behind it ("Save" said nothing, 27.10)
        self.said = QLabel()
        self.said.setWordWrap(True)
        self.said.setObjectName("placeSaid")
        self.said.setVisible(False)
        lay.addWidget(self.said)
        self.load()

    def say(self, text, error=False):
        from PySide6.QtCore import QTimer
        k = self.win.theme.css
        self.said.setStyleSheet(f"QLabel#placeSaid {{ color: {k('hot') if error else k('accent')};"
                                " font-weight: 600; padding: 4px 2px; }")
        self.said.setText(("⚠ " if error else "✓ ") + _plain(text))
        self.said.setVisible(True)
        stamp = self._said_at = object()
        if not error:  # a "done" goes after a while; an error stays till the next press
            QTimer.singleShot(8000, self, lambda: self._said_at is stamp and self.said.hide())

    # ---- the page, built off the GUI thread (the place asks the server) ----------------
    def load(self):
        name, arg, tab, cursor = self.name, self.arg, self.tab, self.cursor
        # the newest page asked for only: a tab's slow answer was drawn over the tab
        # clicked after it (24.11)
        self._asked = turn = getattr(self, "_asked", 0) + 1
        fut = self.view.bg.submit(lambda: self.places.page(name, arg, tab, cursor))
        self.win.bridge.call(fut, ok=lambda page: turn == self._asked and self.draw(page),
                             fail=lambda e: turn == self._asked and self.win.error(e))

    def draw(self, page):
        self.page = page
        self.setWindowTitle(page.title)
        self.hint.setText(page.hint)
        self.hint.setVisible(bool(page.hint))
        clear(self.tabs)
        for key, words in page.tabs:
            b = QPushButton(words)
            b.setObjectName("primary" if key == page.tab else "tool")
            b.clicked.connect(lambda _c=False, k=key: self.go(self.name, self.arg, k))
            self.tabs.addWidget(b)
        if page.tabs:
            self.tabs.addStretch(1)
        keep, self._keep = self._keep, None
        if not self.cursor:
            if keep is not None:
                # the pressed button goes with its row: focus handed on to the last button
                # would scroll the page to the end (10.11) — the scroll area holds it
                self.scroll.setFocus()
            self._buttons = {}
            clear(self.rows)
        for row in page.rows:
            self.rows.addWidget(self.row(row))
        if not page.rows and not self.cursor:
            empty = QLabel(page.empty or "—")
            empty.setObjectName("muted")
            self.rows.addWidget(empty)
        clear(self.form)
        self.fields = {}
        for f in page.form:
            self.field(f)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        for b in (page.more, page.submit):
            if b is not None:
                w = QPushButton(b.label)
                w.setObjectName("primary" if b.primary else "tool")
                if b.tip:
                    w.setToolTip(b.tip)
                w.clicked.connect(lambda _c=False, btn=b: self.press(btn))
                buttons.addWidget(w)
        self.form.addLayout(buttons)
        if keep is not None:
            self._restore(*keep)

    def _restore(self, value, act):
        """After a button's redraw: the page where it was, the focus on the same button
        of the same row (↓ moves it — the focus goes with it), not at the page's top or
        end."""
        from PySide6.QtCore import QTimer
        bar = self.scroll.verticalScrollBar()

        def back():
            bar.setValue(min(value, bar.maximum()))
            w = self._buttons.get(act)
            if w is not None:
                w.setFocus()
                self.scroll.ensureWidgetVisible(w, 0, 0)
        back()
        QTimer.singleShot(0, self, back)  # once the new rows have their sizes

    def row(self, r):
        box = QWidget()
        box.setObjectName("card")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(10, 8, 10, 8)
        if r.kind == "html":
            text = QLabel(r.title)
            text.setTextFormat(Qt.TextFormat.RichText)
            text.setOpenExternalLinks(False)
            text.linkActivated.connect(self.win.on_link)
        elif r.kind == "pre":
            text = QLabel(r.title)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        elif r.kind == "qr":
            text = QLabel(r.line)
            lay.addWidget(_qr_label(r.data or ()))
        elif r.kind == "post" and r.data is not None:
            from ...model.text import snippet
            p = real(r.data)
            text = QLabel(f"<b>{_esc(p.author.name or p.author.handle)}</b> "
                          f"@{_esc(p.author.handle)}<br>{_esc(snippet(p, 400))}")
            text.setTextFormat(Qt.TextFormat.RichText)
        elif r.kind == "heading":
            text = QLabel(f"<b>{_esc(r.title)}</b>")
        else:
            words = f"<b>{_esc(r.title)}</b>" if r.title else ""
            if r.line:
                words += ("<br>" if words else "") + _esc(r.line)
            text = QLabel(words)
            text.setTextFormat(Qt.TextFormat.RichText)
        text.setWordWrap(True)
        lay.addWidget(text)
        btns = list(r.buttons)
        if r.kind == "post" and r.data is not None:
            sid = real(r.data).id
            open_it = QPushButton(_("thread"))
            open_it.setObjectName("tool")
            open_it.clicked.connect(lambda _c=False: self.win.open_thread(sid))
            btns_row = [open_it]
        else:
            btns_row = []
        if btns or btns_row:
            row = QHBoxLayout()
            row.addStretch(1)
            for w in btns_row:
                row.addWidget(w)
            for b in btns:
                w = QPushButton(b.label)
                w.setObjectName("primary" if b.primary else "tool")
                if b.tip:
                    w.setToolTip(b.tip)
                w.clicked.connect(lambda _c=False, btn=b: self.press(btn))
                self._buttons[tuple(b.act)] = w
                row.addWidget(w)
            lay.addLayout(row)
        return box

    def field(self, f):
        if f.kind == "check":
            w = QCheckBox(f.label)
            w.setChecked(bool(f.value))
            self.form.addWidget(w)
            self.fields[f.name] = ("check", w)
        elif f.kind == "choice":
            if f.label:
                self.form.addWidget(QLabel(f.label))
            w = QComboBox()
            pics = getattr(f, "pictures", False) and self._pictures()
            for value, words in f.choices:
                ic = pics(value) if pics and value else None
                if ic is not None and not ic.isNull():
                    w.addItem(ic, words, value)
                else:
                    w.addItem(words, value)
            i = w.findData(f.value)
            if i < 0:
                i = w.findData(str(f.value))
            w.setCurrentIndex(max(i, 0))
            self.form.addWidget(w)
            self.fields[f.name] = ("choice", w)
        elif f.kind == "checks":
            if f.label:
                self.form.addWidget(QLabel(f.label))
            row = QHBoxLayout()
            boxes = []
            for value, words in f.choices:
                c = QCheckBox(words)
                c.setChecked(value in (f.value or ()))
                row.addWidget(c)
                boxes.append((value, c))
            row.addStretch(1)
            self.form.addLayout(row)
            self.fields[f.name] = ("checks", boxes)
        elif f.kind == "file":
            w = QPushButton(f.label)
            w.setObjectName("tool")
            picked = {"path": ""}

            def choose(_c=False, w=w, picked=picked):
                path, _flt = QFileDialog.getOpenFileName(self, f.label)
                if path:
                    picked["path"] = path
                    w.setText(f.label + " ✓")
            w.clicked.connect(choose)
            self.form.addWidget(w)
            self.fields[f.name] = ("file", picked)
        elif f.kind == "text":
            if f.label:
                self.form.addWidget(QLabel(f.label))
            w = QPlainTextEdit(str(f.value or ""))
            w.setMaximumHeight(110)
            self.form.addWidget(w)
            self.fields[f.name] = ("text", w)
        else:
            # its words above it, as every other field's: the words only inside an empty
            # field, grey, made it look switched off (the sync's invite code, 29.10)
            if f.label:
                self.form.addWidget(QLabel(f.label))
            w = QLineEdit(str(f.value or ""))
            w.setAccessibleName(f.label)
            if f.kind == "secret":  # a password: dots, as everywhere
                w.setEchoMode(QLineEdit.EchoMode.Password)
            self.form.addWidget(w)
            self.fields[f.name] = ("line", w)
        if f.tip:
            tip = QLabel(f.tip)
            tip.setObjectName("muted")
            tip.setWordWrap(True)
            self.form.addWidget(tip)

    def values(self):
        out = {}
        for name, (kind, w) in self.fields.items():
            if kind == "check":
                out[name] = w.isChecked()
            elif kind == "choice":
                out[name] = w.currentData()
            elif kind == "checks":
                out[name] = [value for value, c in w if c.isChecked()]
            elif kind == "file":
                if w["path"]:
                    out[name] = w["path"]
            elif kind == "text":
                out[name] = w.toPlainText()
            else:
                out[name] = w.text()
        return out

    # ---- a button: the place does it; what it says is done here ------------------------
    def press(self, btn, confirmed=False, answer=None):
        values = self.values()
        # one press at a time: a double click on "Approve" asked twice, the second
        # answered with an error that stayed in the window
        going = getattr(self, "_going", None)
        if going is None:
            going = self._going = set()
        mark = (tuple(btn.act), confirmed, repr(answer))
        if mark in going:
            return
        going.add(mark)
        fut = self.view.bg.submit(lambda: self.places.act(
            *btn.act, values=values, confirmed=confirmed, answer=answer))
        self.win.bridge.call(
            fut, ok=lambda out: (going.discard(mark), self.answered(btn, out, answer)),
            fail=lambda e: (going.discard(mark), self.say(e, error=True)))

    def answered(self, btn, out, answer):
        if out.error:
            self.say(out.error, error=True)
            return
        if out.confirm:
            if QMessageBox.question(self, self.windowTitle(), _plain(out.confirm)) == \
                    QMessageBox.StandardButton.Yes:
                self.press(btn, True, answer)
            return
        if out.ask:
            title, question, text = out.ask
            got, ok = QInputDialog.getText(self, title, question, text=text)
            if ok:
                self.press(btn, False, got)
            return
        if out.copy:
            QApplication.clipboard().setText(out.copy)
        if out.message:
            self.say(out.message)
            self.win.statusBar().showMessage(_plain(out.message), 8000)
        if out.draft:
            self.win.make_room(out.draft[1])
            self.view.take_draft(*out.draft)
        if out.compose:
            self.win.compose(text=str(out.compose.get("text") or ""),
                             draft=bool(out.compose.get("draft")))
        o = out.open or {}
        if o.get("thread"):
            self.win.open_thread(o["thread"])
        elif o.get("account"):
            self.win.open_account(o["account"])
        elif o.get("url"):
            self.win.open_url(o["url"])
        elif o.get("back"):
            self.close()
            return
        elif o.get("page") == "settings" and hasattr(self.win, "open_settings"):
            self.win.open_settings(o.get("arg", ""), o.get("tab", ""))  # the real window
            return
        elif o.get("page"):
            page = o["page"]
            if isinstance(page, (tuple, list)):
                self.go(page[0], page[1] if len(page) > 1 else "")
            else:
                self.go(page, o.get("arg", ""), o.get("tab", ""), o.get("cursor", ""))
            return
        if out.refresh:
            self.cursor = ""
            self._keep = (self.scroll.verticalScrollBar().value(), tuple(btn.act))
            self.load()

    def _pictures(self):
        """name → the theme's QIcon of that picture, or None without pictures."""
        from . import icons as pictures
        theme = getattr(self.win, "theme", None)
        if theme is None or not pictures.pictures(theme):
            return None
        return lambda name: pictures.icon(name, theme, 16)

    def go(self, name, arg="", tab="", cursor=""):
        """Another place (or this one's tab, or its next rows) in this window."""
        same = (name, arg) == (self.name, self.arg)
        self.name, self.arg, self.tab = name, arg, tab
        self.cursor = cursor if same else ""
        self.load()


def _esc(text):
    from html import escape
    return escape(str(text or ""))


def _plain(text):
    import re

    from ...model.text import unescape
    return unescape(re.sub(r"<br\s*/?>", "\n", re.sub(r"<(?!br)[^>]+>", "", str(text or ""))))


__all__ = ["PlaceDialog"]


def _qr_label(rows, module=6):
    """A QR code (common/qr.rows) as a picture: dark on white whatever the theme."""
    from PySide6.QtGui import QColor, QImage, QPixmap
    n = len(rows)
    img = QImage(n, n, QImage.Format.Format_RGB32)
    img.fill(QColor("white"))
    black = QColor("black").rgb()
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c == "1":
                img.setPixel(x, y, black)
    label = QLabel()
    label.setPixmap(QPixmap.fromImage(img.scaled(n * module, n * module)))
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label
