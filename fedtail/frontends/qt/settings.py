"""The settings window: the chapters of config.toml on the left, the options of one on
the right — each a card with its name, its control, the explanation the reference gives
and "Default" when it is set to something else. What it shows and what saving does is
common/settings.py's: a change is written into the file at once (that line only), and
the window offers to restart, as most options are read at start. The file stays the
one place the settings live: edited outside while the window is open, it is read again.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ...i18n import _
from ..common import settings as model_of

log = logging.getLogger(__name__)

FOUND = "\x00found"  # the list's row for what the search found


def _short(words, n=70):
    return words if len(words) <= n else words[:n - 3].rsplit(" ", 1)[0] + "…"


class _WheelOnlyFocused(QObject):
    """The wheel turns a list or a number only once it was clicked into: scrolling the
    window over one changed the setting under the pointer — three times unnoticed for a
    tester (01.12). Not focused, the wheel goes on to the page (it scrolls)."""

    def eventFilter(self, obj, e):  # noqa: N802 — Qt's name
        if e.type() == QEvent.Type.Wheel and not obj.hasFocus():
            e.ignore()  # to the parent: the scroll area under it
            return True
        return False



class _Twice(QObject):
    """A double click on a card (its control locked: ui.settings_edit) — `then()`."""

    def __init__(self, then, parent):
        super().__init__(parent)
        self.then = then

    def eventFilter(self, obj, e):  # noqa: N802 — Qt's name
        # taken only while it unlocks: an unlocked line keeps its own (a word selected)
        return e.type() == QEvent.Type.MouseButtonDblClick and bool(self.then())


def _on_double_click(card, then):
    """then() on a double click anywhere on the card: on the card itself, and on what's
    in it (a label takes the mouse; a locked control passes it on to the card)."""
    f = _Twice(then, card)
    card.installEventFilter(f)
    for child in card.findChildren(QWidget):
        child.installEventFilter(f)
    card._twice = f  # kept with the card


_WHEEL = None


def _no_stray_wheel(w):
    global _WHEEL
    if _WHEEL is None:
        _WHEEL = _WheelOnlyFocused()
    w.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # the wheel doesn't give it focus
    w.installEventFilter(_WHEEL)


class SettingsDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.view = win.ctx.view
        self.setWindowTitle(_("settings_title"))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.path = model_of.config_file(self.view)
        self.stamp = self._stamp()
        self.chapters = model_of.model(self.view)
        # "Main" (the ready sets, the options most people want) or "Advanced" (the rest):
        # the level the window opens at is ui.settings_advanced
        self.level = "advanced" if model_of.opens_advanced(win.cfg) else "main"
        self.saved = set()  # the options saved while the window is open
        # ui.settings_edit: a double click on an option first, then its Save (01.12)
        self.twice = model_of.by_double_click(win.cfg)
        self.unlocked = set()  # the options double-clicked, their Save not pressed yet
        self.pending = {}  # option's name → the value its control holds, not written yet
        self.cards = {}
        k = win.theme.css
        self.setStyleSheet(f"""
QFrame#setCard {{ background: {k('card')}; border: 1px solid {k('card_border')};
                  border-radius: 8px; }}
QFrame#setCard QLabel {{ background: transparent; border: 0; }}
QFrame#setCard[changed="true"] {{ border-left: 3px solid {k('accent')}; }}
QLabel#setTitle {{ font-weight: 600; }}
QLabel#setAbout {{ color: {k('muted')}; }}
QLabel#setName {{ color: {k('muted')}; font-family: monospace; font-size: 8.5pt; }}
QLabel#setGroup {{ color: {k('accent')}; font-size: 11pt; padding-top: 6px; }}
QLabel#setMuted {{ color: {k('muted')}; }}
QLabel#setSaved {{ color: {k('accent')}; font-weight: 600; }}
""")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 10)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(_("settings_search"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self._timer.start())
        top.addWidget(self.search, 1)
        # the level: "Show settings: Main · Advanced" (common/settings.py levels)
        level = QLabel(_("settings_level_label"))
        level.setToolTip(_("settings_level_tip"))
        top.addWidget(level)
        self.level_buttons = {}
        for name, words in model_of.level_names():
            b = QPushButton(words)
            b.setObjectName("tool")
            b.setCheckable(True)
            b.setToolTip(_("settings_level_tip"))
            b.clicked.connect(lambda _c=False, n=name: self.set_level(n))
            top.addWidget(b)
            self.level_buttons[name] = b
        lay.addLayout(top)
        # the looks: a card of the Presets page (_looks_card), made anew with the page
        self.look_label = None
        self.look_buttons = {}
        self._timer = QTimer(self, singleShot=True, interval=250)
        self._timer.timeout.connect(self._searched)

        split = QSplitter()
        self.list = QListWidget()
        self.list.setMinimumWidth(190)
        self.list.currentItemChanged.connect(lambda cur, _p: cur and self.show_chapter(
            cur.data(Qt.ItemDataRole.UserRole)))
        split.addWidget(self.list)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        split.addWidget(self.scroll)
        split.setStretchFactor(1, 1)
        split.setSizes([210, 640])
        lay.addWidget(split, 1)

        hint = QLabel(_("settings_hint", file=str(self.path))
                      + ("  " + _("settings_twice_tip") + "." if self.twice else ""))
        hint.setObjectName("setMuted")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        bottom = QHBoxLayout()
        self.status = QLabel("")
        self.status.setWordWrap(True)
        bottom.addWidget(self.status, 1)
        # a new version's options the file doesn't have yet: written in by a click, as
        # --update-config does from a terminal (01.12)
        self.update_btn = QPushButton("")
        self.update_btn.setObjectName("tool")
        self.update_btn.clicked.connect(self._bring_up_to_date)
        bottom.addWidget(self.update_btn)
        self._show_news()
        open_file = QPushButton(_("settings_open_file"))
        open_file.setObjectName("tool")
        open_file.clicked.connect(self._open_file)
        bottom.addWidget(open_file)
        self.restart = QPushButton(_("settings_restart"))
        self.restart.setObjectName("primary")
        self.restart.setToolTip(_("settings_restart_tip"))
        self.restart.setVisible(False)
        self.restart.clicked.connect(self._restart)
        bottom.addWidget(self.restart)
        close = QPushButton(_("close"))
        close.setObjectName("tool")
        close.clicked.connect(self.close)
        bottom.addWidget(close)
        lay.addLayout(bottom)
        self.resize(900, 680)
        self.current = ""
        self._fill_list()

    # ---- the level ---------------------------------------------------------------------
    def shown(self):
        """The chapters the level draws now."""
        return model_of.levels(self.chapters, self.level)

    def _fill_list(self, key=""):
        """The list of chapters of this level; `key` (or the one open) stays picked."""
        key = key or self.current
        for name, b in self.level_buttons.items():
            b.setChecked(name == self.level)
        chapters = self.shown()
        self.list.blockSignals(True)
        self.list.clear()
        for ch in chapters:
            item = QListWidgetItem(ch.label)
            item.setData(Qt.ItemDataRole.UserRole, ch.key)
            self.list.addItem(item)
        row = next((i for i, c in enumerate(chapters) if c.key == key), 0)
        self.list.setCurrentRow(row)
        self.list.blockSignals(False)
        self.current = chapters[row].key if chapters else ""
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
        """Read the file again if someone changed it outside since: True if so."""
        if self._stamp() == self.stamp:
            return False
        self.stamp = self._stamp()
        self.chapters = model_of.model(self.view)
        self.status.setText(_("settings_changed_outside"))
        self.restart.setVisible(True)  # most options are read at the start (01.12)
        self._show_news()
        return True

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == e.Type.ActivationChange and self.isActiveWindow() and self._fresh():
            self._redraw()

    def _open_file(self):
        from .opener import open_path
        open_path(self.path)

    def _show_news(self):
        n = len(model_of.news(self.view))
        self.update_btn.setText(model_of.news_button(n))
        self.update_btn.setVisible(n > 0)

    def _bring_up_to_date(self):
        try:
            words = model_of.bring_up_to_date(self.view)
        except model_of.SaveError as e:
            self.status.setText("⚠ " + str(e))
            return
        log.info("settings: the new options written into the file")
        self.stamp = self._stamp()
        self.chapters = model_of.model(self.view)
        self.status.setText(words)
        self._show_news()
        QTimer.singleShot(0, self._redraw)

    def _looks_card(self):
        """The looks: a group of the display's keys at once (core/looks), each key changed
        apart after in its own chapter (Advanced → What is on the screen) — a card of the
        Presets page, as "Lanes as in:" under it: its title, its buttons, what it does."""
        card = QFrame()
        card.setObjectName("setCard")
        g = QGridLayout(card)
        g.setContentsMargins(12, 8, 12, 8)
        g.setHorizontalSpacing(12)
        self.look_label = QLabel("")
        self.look_label.setObjectName("setTitle")
        self.look_label.setToolTip(_("look_tip"))
        g.addWidget(self.look_label, 0, 0)
        row = QHBoxLayout()
        self.look_buttons = {}
        for name, words in model_of.look_names():
            b = QPushButton(words)
            b.setObjectName("tool")
            b.setCheckable(True)
            b.setToolTip(_("look_tip"))
            b.clicked.connect(lambda _c=False, n=name: self._look(n))
            row.addWidget(b)
            self.look_buttons[name] = b
        g.addLayout(row, 0, 1, Qt.AlignmentFlag.AlignRight)
        about = QLabel(_("look_about"))
        about.setObjectName("setAbout")
        about.setWordWrap(True)
        g.addWidget(about, 1, 0, 1, 2)
        g.setColumnStretch(0, 1)
        self._show_look()
        return card

    def _show_look(self):
        if self.look_label is None:
            return
        now = model_of.look_now(self.view)
        self.look_label.setText(model_of.look_words(self.view))
        for name, b in self.look_buttons.items():
            b.setChecked(name == now)

    def _look(self, name):
        """A look chosen: its keys into the file, as the cards would write them."""
        try:
            words = model_of.apply_look(self.view, name)
        except model_of.SaveError as e:
            self.status.setText("⚠ " + str(e))
            self._show_look()
            return
        log.info("settings: the look %s applied", name)
        self.stamp = self._stamp()
        self.chapters = model_of.model(self.view)
        self.status.setText(words)
        self.restart.setVisible(True)
        self._show_look()
        QTimer.singleShot(0, self._redraw)

    def _restart(self):
        self.close()
        self.win.restart()

    def change(self, option, value):
        """A control moved: written at once ("direct"), or held till its card's Save."""
        if not self.twice:
            self.save(option, value)
            return
        if value == option.value:  # back to what it was: nothing to write
            self.pending.pop(option.name, None)
        else:
            self.pending[option.name] = value

    def _changed(self, option, value):
        """change() from a control that also speaks of the value it had: written at once,
        that is nothing; held for Save, it takes back what was chosen before."""
        if self.twice or value != option.value:
            self.change(option, value)

    def _unlock(self, o):
        """A double click on a card: its control works, Save and Cancel come."""
        if o.name in self.unlocked:
            return False
        self.unlocked.add(o.name)
        control, buttons = self.cards[o.name]
        control.setEnabled(True)
        control.setFocus()
        for b in buttons:
            b.show()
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
            self.status.setText("⚠ " + str(e))
            self._redraw()
            return
        log.info("settings: %s changed", option.name)  # the value may be private: not it
        self.saved.add(option.name)  # its card says so ("✓ saved"), till the window closes
        self.stamp = self._stamp()
        self.chapters = model_of.model(self.view)
        self.status.setText(words)
        self.restart.setVisible(True)
        QTimer.singleShot(0, self._redraw)  # after the control that called has finished

    # ---- drawing -----------------------------------------------------------------------
    def _searched(self):
        q = self.search.text().strip()
        self.list.setEnabled(not q)
        self._redraw()

    def choose(self, key):
        """Bring chapter `key` (a table's name too) up, at the level that has it."""
        level, found = model_of.where(self.chapters, key)
        if found:
            self.level = level
            self._fill_list(found)

    def show_chapter(self, key):
        self.current = key
        self._redraw()

    def _redraw(self):
        self.controls = {}  # option's name → its control, as drawn now
        self.cards = {}  # option's name → (its control, its Save and Cancel)
        self.look_label, self.look_buttons = None, {}  # the old page's go with it
        bar = self.scroll.verticalScrollBar()
        keep = bar.value() if getattr(self, "_drawn", None) == self._what() else 0
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(4, 0, 10, 10)
        v.setSpacing(8)
        q = self.search.text().strip()
        if q:
            found = model_of.found(self.chapters, q)
            if not found:
                none = QLabel(_("settings_none"))
                none.setObjectName("setMuted")
                v.addWidget(none)
            for label, hits in found:
                self._group(v, label)
                for o in hits:
                    v.addWidget(self._card(o))
        else:
            ch = next((c for c in self.shown() if c.key == self.current), None)
            act = model_of.chapter_action(ch.key) if ch is not None else None
            if act is not None:  # the lanes' own window
                edit = QPushButton(_(act[1]))
                edit.setObjectName("tool")
                edit.setToolTip(_(act[2]))
                edit.clicked.connect(lambda: self.win.open_place("lanes"))
                v.addWidget(edit, 0, Qt.AlignmentFlag.AlignLeft)
            if model_of.looks_shown(self.level, self.current, q):
                v.addWidget(self._looks_card())  # over "Lanes as in:", the Presets page only
            group = None
            for o in ch.options if ch else ():
                if o.group and o.group != group:
                    group = o.group
                    self._group(v, group)
                v.addWidget(self._card(o))
        v.addStretch(1)
        self.scroll.setWidget(page)
        self._drawn = self._what()
        QTimer.singleShot(0, self, lambda: bar.setValue(keep))

    def _what(self):
        return self.search.text().strip() or self.current

    @staticmethod
    def _group(v, words):
        g = QLabel(words)
        g.setObjectName("setGroup")
        v.addWidget(g)

    def _card(self, o):
        card = QFrame()
        card.setObjectName("setCard")
        card.setProperty("changed", "true" if o.changed else "false")
        g = QGridLayout(card)
        g.setContentsMargins(12, 8, 12, 8)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(4)
        title = QLabel(o.title)
        title.setObjectName("setTitle")
        title.setWordWrap(True)
        g.addWidget(title, 0, 0)
        control = self.controls[o.name] = self._control(o)
        buttons = ()
        if self.twice and o.name not in self.unlocked:
            control.setEnabled(False)  # a double click on the card first (ui.settings_edit)
            card.setToolTip(_("settings_twice_tip"))
        row = 1
        if o.kind == "checks":  # a block of ticks: under the name, the whole width
            g.addWidget(control, row, 0, 1, 2)
            row += 1
        else:
            g.addWidget(control, 0, 1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        about = o.about
        if about and about.split("\n", 1)[0].rstrip(".:") == o.title.rstrip("."):
            about = about.split("\n", 1)[1] if "\n" in about else ""
        if about:
            text = QLabel(about)
            text.setObjectName("setAbout")
            text.setWordWrap(True)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            g.addWidget(text, row, 0, 1, 2)
            row += 1
        foot = QHBoxLayout()
        name = QLabel(o.name + ("" if o.changed else "  ·  " + _("settings_default",
                                                                  value=o.default_shown())))
        name.setObjectName("setName")
        foot.addWidget(name, 1)
        if o.name in self.saved:
            done = QLabel("✓ " + _("settings_saved_here"))
            done.setObjectName("setSaved")
            done.setToolTip(_("settings_after_restart"))
            foot.addWidget(done)
        if self.twice:
            ok = QPushButton(_("save"))
            ok.setObjectName("primary")
            ok.clicked.connect(lambda _c=False, o=o: self._commit(o))
            no = QPushButton(_("cancel"))
            no.setObjectName("tool")
            no.clicked.connect(lambda _c=False, o=o: self._cancel(o))
            buttons = (ok, no)
            for b in buttons:
                b.setVisible(o.name in self.unlocked)
                foot.addWidget(b)
        self.cards[o.name] = (control, buttons)
        if o.changed:
            reset = QPushButton(_("settings_reset"))
            reset.setObjectName("tool")
            reset.setToolTip(_("settings_reset_tip", value=o.default_shown()))
            reset.clicked.connect(lambda _c=False, o=o: self.save(o, model_of.UNSET))
            foot.addWidget(reset)
        g.addLayout(foot, row, 0, 1, 2)
        g.setColumnStretch(0, 1)
        if self.twice:
            _on_double_click(card, lambda o=o: self._unlock(o))
        return card

    def _control(self, o):
        w = self._make_control(o)
        if isinstance(w, (QComboBox, QSpinBox)):
            _no_stray_wheel(w)
        return w

    def _make_control(self, o):
        if o.kind == "bool":
            w = QCheckBox()
            w.setChecked(bool(o.value))
            w.toggled.connect(lambda on, o=o: self.change(o, bool(on)))
            return w
        if o.kind == "int":
            w = QSpinBox()
            low = o.minimum if o.minimum is not None else (0 if o.default >= 0 else -10**6)
            w.setRange(low, 10**9)
            w.setValue(int(o.value))
            w.setKeyboardTracking(False)  # one save when typing is done, not per digit
            w.setMinimumWidth(110)
            w.valueChanged.connect(lambda n, o=o: self._changed(o, int(n)))
            return w
        if o.kind == "choice":
            w = QComboBox()
            for v, words in o.choices:
                w.addItem(str(v) if words == str(v) else f"{v} — {_short(words, 48)}", v)
                w.setItemData(w.count() - 1, words, Qt.ItemDataRole.ToolTipRole)
            w.setCurrentIndex(max(0, w.findData(o.value)))
            w.setMinimumWidth(220)
            w.setMaximumWidth(420)
            w.currentIndexChanged.connect(
                lambda i, w=w, o=o: self._changed(o, w.itemData(i)))
            return w
        if o.kind == "checks":
            box = QWidget()
            grid = QGridLayout(box)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(14)
            ticks = []
            for i, (v, words) in enumerate(o.choices):
                c = QCheckBox(_short(words, 32))
                c.setToolTip(f"{v}: {words}" if words != v else v)
                c.setChecked(v in (o.value or ()))
                ticks.append((v, c))
                grid.addWidget(c, i // 4, i % 4)

            def ticked(_on, o=o, ticks=ticks):
                now = [v for v, c in ticks if c.isChecked()]
                # the order of the file stays: kept ones as they were, new ones after
                kept = [v for v in o.value if v in now] + [v for v in now if v not in o.value]
                self.change(o, kept)
            for _v, c in ticks:
                c.toggled.connect(ticked)
            return box
        w = QLineEdit(o.line())
        w.setMinimumWidth(260)
        w.setToolTip(_("settings_enter_saves"))  # no button: Enter (or leaving it) saves
        if o.kind == "list":
            w.setPlaceholderText("a, b, c")

        def typed(w=w, o=o):
            try:
                value = o.parse(w.text())
            except ValueError as e:
                self.status.setText(f"⚠ {o.title}: {e}")
                return
            self._changed(o, value)
        w.editingFinished.connect(typed)
        return w


__all__ = ["SettingsDialog"]
