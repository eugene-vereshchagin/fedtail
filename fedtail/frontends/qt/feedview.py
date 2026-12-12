"""A scrollable list of cards that builds only the ones on screen (docs/en/dev/memory.md,
step 5): lanes, threads, profiles.

The one rule: nothing moves under the reader. Every update keeps the first visible card
at the same place on screen, and pictures reserve their space before they load.

How: every spec of the list has a place — a top and a height (measured once its card was
built at this width, else the mean of those measured); the body is as tall as all of
them; only the cards within AHEAD screens of the screen exist as widgets, placed by hand.
Scrolling builds the ones coming near and lets go of the ones gone far, keeping what the
reader did to them (an opened warning, a translation shown). A card whose height changes
(its text laid out at last, a warning opened) moves the ones below it, and the reading
place is held by the card on top of the screen. A lane of a thousand posts is some 25
cards at a time — before, a window of 40 to 120 cards was built and kept, about a megabyte
each with its pictures (some 18 MB a lane), and a lane took 0.6 s to open.

The cards themselves are card.py's: the same widgets, the same look, links, selection,
menus and accessibility; only how many of them exist changed. `windowed = False` (a
short thread, a profile: read whole) builds them all; a thread of more than
feed.THREAD_WINDOWED posts is windowed as a lane (12.11: one of hundreds of posts with
pictures held them all, some 300 MB, while its tab was open).
"""

import logging
import time
from dataclasses import replace

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from ... import diag
from ...i18n import _
from ...model import Share
from ...model import real as real_entry
from ..common import postkeys
from ..common.lane import seen
from ..common.strip import Strip
from .card import _set_prop as _mark
from .card import row_class
from .gone import drop
from .keys import key_of

log = logging.getLogger(__name__)



class _Watch(QObject):
    """Tells the view when a card (or the header, the footer) wants another height."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def eventFilter(self, obj, e):  # noqa: N802 — Qt's name
        if e.type() == QEvent.Type.LayoutRequest:
            self.view._remeasure(obj)
        return False


class FeedView(QScrollArea):
    seen = Signal(list)  # status ids the reader has actually seen
    stood = Signal(str, bool)  # the last card seen whole, the scroll standing; at the
    # lane's end (LaneModel.stood)

    MARGIN = 10   # around the column
    GAP = 8       # between cards
    AHEAD = 1.0   # cards exist this many screens above and below the screen
    KEPT = ("cw_open", "translation", "show_translation")  # what a card let go remembers
    FIRST_GUESS = 160  # a card's height before any was measured here

    # the places (common/strip.py, shared with GTK's lane): these names are the strip's
    _ys = property(lambda self: self.strip.ys,
                   lambda self, v: setattr(self.strip, "ys", v))
    _h = property(lambda self: self.strip.h, lambda self, v: setattr(self.strip, "h", v))
    _hidden = property(lambda self: self.strip.hidden,
                       lambda self, v: setattr(self.strip, "hidden", v))
    _width = property(lambda self: self.strip.width,
                      lambda self, v: setattr(self.strip, "width", v))

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.strip = Strip(self.GAP, self.MARGIN, self.FIRST_GUESS)
        self.setObjectName("feed")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # j / k and friends
        self.cursor_key = None
        self.setWidgetResizable(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.body = QWidget()
        self.body.setObjectName("feedBody")
        self.setWidget(self.body)
        self._watch = _Watch(self)
        # the header and the footer: what the lane puts above and below the cards
        self._head = QWidget(self.body)
        self.header = QVBoxLayout(self._head)
        self._foot = QWidget(self.body)
        self.footer = QVBoxLayout(self._foot)
        for box, lay in ((self._head, self.header), (self._foot, self.footer)):
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(self.GAP)
            box.installEventFilter(self._watch)
        self.model = []      # every spec, top to bottom
        self._index = {}     # key -> its place in model
        self.rows = {}       # key -> card, for the cards that exist now
        self.order = []      # their keys, top to bottom
        self._ys = {}        # key -> the top of its place in the body
        self._h = {}         # key -> (width, height) measured
        self._kept = {}      # key -> what its card held when let go (KEPT)
        self._hidden = set()  # keys folded away ("-" in a thread)
        # cards that exist wherever the screen is: the one gone to (a link, find, j / k)
        # until the reader scrolls by hand — it is being looked at, marked, waited for
        self._held = set()
        self.found_key = None  # the match find shows (its card marked "found")
        self._width = 0      # the cards' width the heights were measured at
        self._total = 0
        self.windowed = False  # lanes: only the cards near the screen; else all
        self._relayout = QTimer(self, singleShot=True, interval=0)
        self._relayout.timeout.connect(self._settle_heights)
        self._dirty = set()  # cards that asked for another height
        self._pending = []   # keys near the screen not built yet (_build_more)
        self._more = QTimer(self, singleShot=True, interval=0)
        self._more.timeout.connect(self._build_more)
        from ..common.lane import dwell_ms
        self._seen_timer = QTimer(self, singleShot=True, interval=dwell_ms(ctx.cfg))
        self._seen_timer.timeout.connect(self._emit_seen)
        # while the feed keeps moving the quiet moment never comes: look every so often
        # anyway, so posts that went by under the reader's eyes count too
        self._seen_tick = QTimer(self, singleShot=True, interval=300)
        self._seen_tick.timeout.connect(self._emit_seen)
        self._glimpsed = set()  # unread rows that have been on screen at some point
        self._swept = set()  # unread rows the screen went over whole while scrolling
        self._touched_at = 0.0  # when the reader last scrolled by hand (monotonic)
        sb = self.verticalScrollBar()
        sb.valueChanged.connect(self._scrolled)
        # a card's real height comes only when it is laid out, sometimes passes later:
        # "where to stand" is kept as a target and applied again while things settle,
        # until the reader touches the scroll or it has been quiet for a while
        self._target = None
        self._target_timer = QTimer(self, singleShot=True, interval=1500)
        self._target_timer.timeout.connect(self._drop_target)
        sb.rangeChanged.connect(lambda *_: self._apply_target())
        sb.actionTriggered.connect(lambda _a: self._touched())

    # ---- geometry ---------------------------------------------------------------
    def _column(self):
        """(x, width) of the cards: ui.max_width wide at most, or the whole width (0, or
        "full width" ticked in the ≡ menu), in the middle."""
        vw = self.viewport().width()
        maxw = self.ctx.cfg["ui"]["max_width"]
        cw = min(vw, maxw) if maxw else vw
        return (vw - cw) // 2 + self.MARGIN, max(50, cw - 2 * self.MARGIN)

    def apply_width(self):
        """Laid out anew for the window's width (or ui.max_width changed)."""
        self._lay_out()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._lay_out()
        self._seen_timer.start()

    def _guess(self):
        return self.strip.guess()

    def _height(self, key, guess):
        return self.strip.height(key, guess)

    def _measure(self, row, width):
        row.ensurePolished()  # the theme's fonts and margins first: they are the height
        lay = row.layout()
        if lay is not None:
            lay.activate()
        h = row.heightForWidth(width) if row.hasHeightForWidth() else -1
        if h <= 0:
            h = row.sizeHint().height()
        return max(1, h)

    def _lay_out(self, anchor=None, depth=0):
        """Every place again — the tops from the heights — and the cards where they go;
        the reading place held: `anchor` (key, offset from the screen's top), else the
        card on top of the screen now."""
        x, w = self._column()
        if anchor is None and (self._target is None or self._target[0] == "anchor"):
            anchor = self._reading_anchor()
        if w != self._width:
            self._width = w
            for key, row in self.rows.items():  # the ones there: measured at once
                self._h[key] = (w, self._measure(row, w))
        hh = self._head.sizeHint().height() if self.header.count() else 0
        fh = self._foot.sizeHint().height() if self.footer.count() else 0
        self._total = self.strip.lay_out(w, hh, fh)
        ys = self._ys
        # shown while anything is in them, even of no height yet: a hidden one's layout
        # is never activated, and what comes into it later asks for no new height (the
        # who-liked tab, 04.12: "shown: 6", the six rows in a header nobody laid out)
        if self.header.count():
            self._head.setGeometry(x, self.strip.head[0], w, hh)
            self._head.show()
        else:
            self._head.hide()
        if self.footer.count():
            self._foot.setGeometry(x, self.strip.foot_top, w, fh)
            self._foot.show()
        else:
            self._foot.hide()
        guess = self._guess()
        self._layouts = getattr(self, "_layouts", 0) + 1
        mine = self._layouts
        self._placing = True  # the cards stand at the old places till the loop below
        try:
            self.body.setFixedSize(self.viewport().width(), self._total)
        finally:
            self._placing = False
        if self._layouts != mine:
            # the body's new size moved the scroll, the scroll built cards, and they laid
            # the lane out again inside this call — with places of their own: this one's
            # are old. Going on put every card back at the old places, the reading place
            # and the hole check with the new ones — a card's height of nothing above the
            # cards, all of them drawn lower (the log of 29.10: drawn 90327, its place 88346)
            return
        for key, row in self.rows.items():
            row.setGeometry(x, ys[key], w, self._height(key, guess))
        if anchor is not None and anchor[0] in ys:
            self._move_by_itself(max(0, ys[anchor[0]] - anchor[1]), "places", anchor)
        self._chrome = (self._head.sizeHint().height() if self.header.count() else 0,
                        self._foot.sizeHint().height() if self.footer.count() else 0)
        self._apply_target()
        self._realize(depth)

    _placing = False  # inside _lay_out, the body resized, the cards not yet at their places
    _chrome = (0, 0)  # the header's and the footer's heights as laid out

    def _remeasure(self, obj):
        if obj in (self._head, self._foot):
            self._relayout.start()
            return
        key = getattr(getattr(obj, "spec", None), "key", None)
        if key is not None and self.rows.get(key) is obj:
            self._dirty.add(key)
            self._relayout.start()

    def _settle_heights(self):
        """Cards that asked for another height (laid out at last, a warning opened):
        measured, and if any changed — every place again, the reading place held."""
        changed = False
        for key in self._dirty:
            row = self.rows.get(key)
            if row is None:
                continue
            h = self._measure(row, self._width)
            if self._h.get(key) != (self._width, h):
                self._h[key] = (self._width, h)
                changed = True
        self._dirty = set()
        chrome = (self._head.sizeHint().height() if self.header.count() else 0,
                  self._foot.sizeHint().height() if self.footer.count() else 0)
        if changed or chrome != self._chrome:
            self._lay_out()

    # ---- which cards exist --------------------------------------------------------
    def _wanted(self):
        """The keys whose places are near the screen (all of them, not windowed)."""
        if not self.windowed:
            return [s.key for s in self.model if s.key not in self._hidden]
        sb = self.verticalScrollBar()
        return self.strip.wanted(sb.value(), self.viewport().height(), self.AHEAD,
                                 self._held | {self.cursor_key, self.found_key})

    def _first_place(self, y, guess):
        """The index in the model of the first place whose bottom is below y."""
        return self.strip.first_place(y, guess)

    _paused = False  # the cards let go for a restyle: none built till they're brought back

    SLICE_MS = 8  # the cards beyond the screen are built this long at a time

    def _realize(self, depth=0):
        """The cards near the screen built, the others let go. The ones on screen (and
        held) at once; the ones a screen above and below a few at a time, between the
        window's other work — built all at once they froze it for 300–430 ms when a
        lane opened or a jump went far (the logs of 29.10: card.__init__, _measure)."""
        if self._paused:
            return
        want = self._wanted()
        wanted = set(want)
        gone = [k for k in self.rows if k not in wanted]
        for key in gone:
            self._let_go(key)
        if gone:  # their memory back to the system once the scrolling settles
            diag.trim_soon("cards scrolled past")
        now = self._on_screen(want) if self.windowed else want
        x, w = self._column()
        guess = self._guess()
        new = False
        for key in now:
            if key not in self.rows:
                new = self._build(key, x, w, guess) or new
        self._pending = self._by_nearness([k for k in want if k not in self.rows])
        self.order = [k for k in want if k in self.rows]
        if new and depth < 4:
            # heights not as guessed: the places anew (and the cards near the screen again)
            self._lay_out(depth=depth + 1)
            return
        if new:
            # still not as guessed after four rounds (tall pictures, a lane opened far
            # from where the heights were known): the places anew at the next turn, not
            # at the lane's next refresh — till then the cards stood at the old places,
            # a gap above the last post for 15–30 s (29.10)
            QTimer.singleShot(0, self, self._lay_out)
        if self._pending:
            self._more.start()
        self._seen_timer.start()

    def _on_screen(self, want):
        """Of the keys wanted, those whose places the screen shows now, and the held."""
        sb = self.verticalScrollBar()
        return self.strip.on_screen(want, sb.value(), self.viewport().height(),
                                    self._held | {self.cursor_key, self.found_key})

    def _by_nearness(self, keys):
        """Nearest the screen first — below it first at the same distance (reading on)."""
        sb = self.verticalScrollBar()
        return self.strip.by_nearness(keys, sb.value(), self.viewport().height())

    def _build_more(self):
        """A few of the cards beyond the screen, SLICE_MS at most, then the window's
        turn again; on until they are all there."""
        if self._paused or not self._pending:
            return
        x, w = self._column()
        guess = self._guess()
        until = time.monotonic() + self.SLICE_MS / 1000
        new = False
        while self._pending and time.monotonic() < until:
            key = self._pending.pop(0)
            if key in self.rows or key not in self._index or key in self._hidden:
                continue
            new = self._build(key, x, w, guess) or new
        self.order = [s.key for s in self.model if s.key in self.rows]
        if new:
            self._lay_out()  # places anew, the reading place held; what's left requeued
            return
        if self._pending:
            self._more.start()
        else:
            self._seen_timer.start()

    def _build(self, key, x, w, guess):
        """One card made and put in its place. → whether its height is not as guessed."""
        spec = self.model[self._index[key]]
        try:
            row = row_class(spec)(spec, self.ctx)
        except Exception as e:  # noqa: BLE001 — one card broken: said in its place, the
            # rest built as ever (it stopped the loop: the cards after it on screen never
            # came — holes in the lane)
            row = self._broken(key, spec, e)
        kept = self._kept.pop(key, None)
        if kept:
            changed = False
            for a, v in kept.items():
                if getattr(row, a, None) != v:
                    setattr(row, a, v)
                    changed = True
            if changed and hasattr(row, "_build"):
                row._build()
        row.setParent(self.body)
        h = self._measure(row, w)
        new = self.strip.measured(key, w, h, guess)
        row.setGeometry(x, self._ys.get(key, 0), w, h)
        row.show()
        # the layout Qt asks of a card just shown, done now — before the watcher is on:
        # through it each card was measured twice more for nothing (9185 measures for
        # 2962 cards, 3 ms each); the height is cached then, the second look costs little
        QCoreApplication.sendPostedEvents(row, QEvent.Type.LayoutRequest)
        h2 = self._measure(row, w)
        if h2 != h:
            new = self.strip.measured(key, w, h2, guess) or new
            row.setGeometry(x, self._ys.get(key, 0), w, h2)
        row.installEventFilter(self._watch)
        old = self.rows.get(key)
        if old is not None and old is not row:  # built meanwhile by a call from inside
            # this one: the first would stay on screen, owned by no one, never moved again
            # — two posts drawn in one place (29.10)
            log.warning("lane: card %s built twice; the first one goes", key)
            old.removeEventFilter(self._watch)
            drop(old)
        self.rows[key] = row
        if hasattr(row, "card"):
            if key == self.cursor_key:
                _mark(row.card, "keyed", True)
            if key == self.found_key:
                _mark(row.card, "found", "true")
        return new

    _logged = set()  # keys whose broken card is in the log already (once each)

    def _broken(self, key, spec, err):
        """A card that couldn't be built: one line in its place saying so; its story in
        the log, once."""
        from PySide6.QtWidgets import QLabel
        if key not in FeedView._logged:
            FeedView._logged.add(key)
            log.exception("card %s couldn't be built", key)
        row = QLabel(_("card_broken", err=type(err).__name__))
        row.setObjectName("muted")
        row.setWordWrap(True)
        row.spec, row.status_id = spec, None
        row.update_spec = lambda s, row=row: setattr(row, "spec", s)
        row.set_unread = lambda _on: None
        return row

    def _let_go(self, key):
        # let go already: a card hidden here can move the scroll, and the _realize that
        # runs from it lets the same cards go first — then this one found none (12.11:
        # KeyError from _scrolled, a lane opening at its first unread)
        row = self.rows.pop(key, None)
        if row is None:
            return
        # the focus in it (its text clicked): to the lane first — hidden with it, Qt
        # handed it to the next card's button and the scroll area scrolled there, the
        # screen a card or two ahead at every card let go (12.11: no move of the lane's
        # own in the log, the posts by twice and three times)
        from PySide6.QtWidgets import QApplication
        fw = QApplication.focusWidget()
        if fw is not None and (fw is row or row.isAncestorOf(fw)):
            self.setFocus(Qt.FocusReason.OtherFocusReason)
        if key in self.order:
            self.order.remove(key)
        kept = {a: getattr(row, a) for a in self.KEPT if hasattr(row, a)}
        if kept:
            self._kept[key] = kept
        row.removeEventFilter(self._watch)
        row.hide()
        row.deleteLater()

    # ---- the reading place ----------------------------------------------------------
    def _top(self, row):
        return self._ys.get(getattr(getattr(row, "spec", None), "key", None), 0)

    def _anchor(self):
        """(key, its top less the screen's top) of the card on top of the screen — by the
        places, built or not: the one there now is what the reader sees."""
        if not self.model:
            return None
        # the first card beginning on the screen (common/strip.reading_anchor)
        return self.strip.reading_anchor(self.verticalScrollBar().value(),
                                         self.viewport().height())

    def _reading_anchor(self):
        """The card that holds the reading place: the anchor being held, while one is,
        else the card on top of the screen."""
        t = self._target
        if t is not None and t[0] == "anchor" and t[1] in self._ys:
            return t[1], t[2]
        return self._anchor()

    def _set_target(self, target):
        self._target = target
        self._apply_target()
        QTimer.singleShot(0, self._apply_target)
        self._target_timer.start()

    def _drop_target(self):
        if self._target is not None:
            self._target = None
            self._seen_timer.start()

    def _apply_target(self):
        t = self._target
        if t is None:
            return
        sb = self.verticalScrollBar()
        if t[0] == "end":
            value = sb.maximum() if t[1] else 0
        else:
            if t[1] not in self._ys:
                self._target = None
                return
            top = self._ys[t[1]]
            if t[0] == "anchor":
                value = top - t[2]
            elif t[2] == "bottom":
                value = top + self._height(t[1], self._guess()) - self.viewport().height() + 10
            else:
                value = top - 6
        if sb.value() != max(0, value):
            self._move_by_itself(max(0, value), "target", t)
        self._target_timer.start()  # still settling: keep the target a bit longer

    def _move_by_itself(self, value, why, what):
        """The screen put at value by the lane itself (the places moved, a target held).
        A move of more than a third of the screen while the reader is scrolling is what
        they see as a jump — said in the log, with what held the place (12.11: posts came
        by two and three times scrolling a lane of pictures up; no test showed why)."""
        sb = self.verticalScrollBar()
        old = sb.value()
        key = what[1] if why == "target" and len(what) > 1 else what[0]
        row = self.rows.get(key)
        seen = self._drawn_at(row)  # where the reader sees that card now
        sb.setValue(value)
        moved = sb.value() - old
        if abs(moved) > self.viewport().height() / 3 and \
                time.monotonic() - self._touched_at < 1.0:
            import traceback
            after = self._drawn_at(row)
            calls = " <- ".join(f"{f.name}:{f.lineno}" for f in
                                reversed(traceback.extract_stack()[-9:-1]))
            # (inside a layout the card is drawn where it stood: its new place is set a
            # moment later — "drawn" then says nothing; the next line of the log does)
            log.info("lane: the screen moved %+d px by itself while scrolled (%s, %s; "
                     "%d → %d of %d, %d cards built, %d waiting; the card drawn at %s → %s "
                     "on screen%s, guess %d, layouts %d) %s", moved, why, what, old,
                     sb.value(), sb.maximum(), len(self.rows), len(self._pending), seen,
                     after, " (mid-layout: not put at its new place yet)" if self._placing
                     else "", self._guess(), getattr(self, "_layouts", 0), calls)

    def _drawn_at(self, row):
        """Where a built card stands on the screen as drawn (its widget), or None."""
        if row is None:
            return None
        try:
            return row.mapTo(self.viewport(), row.rect().topLeft()).y()
        except RuntimeError:
            return None

    def wheelEvent(self, e):
        self._touched()
        super().wheelEvent(e)

    def _touched(self):
        """The reader moved the feed (wheel, keys, scroll bar): what comes on screen now
        is being read, even in a window without focus (KDE scrolls those too)."""
        self._touched_at = time.monotonic()
        self._held = set()  # the card gone to may go now, as any other
        self._drop_target()

    def mark_found(self, key):
        """The match find shows: its card marked (and kept built while it is)."""
        old, self.found_key = self.found_key, key
        for k in (old, key):
            row = self.rows.get(k)
            if row is not None and hasattr(row, "card"):
                _mark(row.card, "found", "true" if k == key else "false")
        if key is not None:
            self._bring(key)

    def _window_active(self):
        # any window of fedtail in front counts: in the split layout the roster is the
        # active one right after a lane is opened from it (and the desktop may refuse
        # to hand the focus over), while the posts are plainly being read
        if self.window().isActiveWindow():
            return True
        from PySide6.QtWidgets import QApplication
        front = QApplication.activeWindow()
        return front is not None and getattr(self.window(), "roster", None) is front

    def _scrolled(self, value):
        self._realize()
        # what the screen went over on its way here: a card the window passed whole is
        # read, though no tick caught it standing (a scroll by the wheel moves less than
        # a screen at a time; a jump — the scroll bar dragged, End — counts nothing)
        old = getattr(self, "_last_value", value)
        self._last_value = value
        vh = self.viewport().height()
        if old != value and abs(value - old) <= vh and \
                time.monotonic() - self._touched_at < 1.0:
            lo, hi = min(old, value), max(old, value) + vh
            for key in self.order[self._first_below(lo):]:
                row = self.rows.get(key)
                if row is None:
                    continue
                top = self._top(row)
                if top > hi:
                    break
                if row.spec.unread and top >= lo - 2 and top + row.height() <= hi + 2:
                    self._swept.add(key)
        self._seen_timer.start()
        if not self._seen_tick.isActive():
            self._seen_tick.start()

    def _first_below(self, y):
        """The index in self.order of the first card whose bottom is below y (binary
        search: the cards stand in order down the feed)."""
        lo, hi = 0, len(self.order)
        while lo < hi:
            mid = (lo + hi) // 2
            row = self.rows[self.order[mid]]
            if self._top(row) + row.height() <= y:
                lo = mid + 1
            else:
                hi = mid
        return lo

    # ---- keys -------------------------------------------------------------------------
    # j / k between posts; r f b m o act on the one under the cursor (ui.post_keys):
    # the table every window shares (common/postkeys.py)
    def keyPressEvent(self, e):
        from PySide6.QtWidgets import QApplication, QLineEdit, QTextEdit
        if isinstance(QApplication.focusWidget(), (QLineEdit, QTextEdit)):
            # a field in the header (Search): its Enter is its own, not "open the post"
            e.accept()
            return
        if self._post_key(key_of(e)):  # the config's [keys], through common/postkeys
            e.accept()
            return
        self._touched()
        super().keyPressEvent(e)

    def _spec(self, key):
        i = self._index.get(key)
        return self.model[i] if i is not None else None

    def _posts(self):
        """The keys of posts (not dividers, not events), top to bottom, built or not."""
        return [s.key for s in self.model if s.entry is not None and
                s.key not in self._hidden and not s.extra.get("event")]

    def _post_key(self, key):
        what = postkeys.meaning(self.ctx.cfg, key)
        posts = self._posts() if what else None
        if not posts:
            return False
        kind, value = what
        if kind == "walk":
            # no cursor yet: from the post at the top of the screen
            top = self.verticalScrollBar().value()
            guess = self._guess()
            first = next((k for k in posts if self._ys.get(k, 0) + self._height(k, guess)
                          > top + 4), posts[0])
            self.put_cursor(postkeys.step(posts, self.cursor_key, value, first))
            return True
        if kind == "top":
            # a thread: the next / previous comment at the top of the tree (common/postkeys)
            nxt = postkeys.top_comment(posts, self.cursor_key, value, self._depth_of)
            if nxt is None:
                return False
            self.put_cursor(nxt)
            return True
        if kind == "fold":
            return self.cursor_key in posts and self._fold_branch(posts)
        action = value
        if self.cursor_key not in posts:
            return False
        p = self._spec(self.cursor_key).post
        self.ctx.on_link(postkeys.link(action, p.id))
        return True

    def _depth_of(self, k):
        return getattr(self._spec(k), "depth", 0)

    def _fold_branch(self, posts):
        """"-" in a thread: the branch under the post at the cursor folded away, or shown
        again — from however deep a reply it is pressed, its whole top comment's branch
        (common/postkeys: the same in every interface)."""
        head, below = postkeys.branch(self._thread_keys(), self.cursor_key, self._depth_of)
        if head != self.cursor_key:
            self.put_cursor(head)
        self._folded = getattr(self, "_folded", set())
        if not postkeys.fold(self._folded, self._hidden, head, below):
            return False
        self._lay_out()
        self._fold_changed()
        return True

    on_fold = None  # a thread's: its folded heads changed (threads.remember_folded)

    def _fold_changed(self):
        if self.on_fold is not None:
            self.on_fold(set(self._folded))

    def _thread_keys(self):
        return [s.key for s in self.model if s.entry is not None]

    def unfold_for(self, key):
        """The post to go to lies in a folded branch ("to the next new one"): the branch
        is shown again (common/postkeys)."""
        folded = getattr(self, "_folded", None)
        if folded and postkeys.unfold_for(folded, self._hidden, self._thread_keys(), key,
                                          self._depth_of) is not None:
            self._lay_out()
            self._fold_changed()

    def put_cursor(self, key):
        old = self.rows.get(self.cursor_key)
        if old is not None and hasattr(old, "card"):
            _mark(old.card, "keyed", False)
        self.cursor_key = key
        self.scroll_to(key, "top")
        row = self.rows.get(key)
        if row is not None and hasattr(row, "card"):
            _mark(row.card, "keyed", True)

    # ---- content ------------------------------------------------------------------
    def set_specs(self, specs, keep_position=True, around=None):
        """Show these specs. keep_position: the card on top of the screen stays where it
        is; around (a key): when it starts over, the screen goes near it (the caller
        places it exactly)."""
        anchor = self._reading_anchor() if keep_position else None
        once = {}
        for sp in specs:  # a key twice: two places, the first blank (LaneModel shows
            once.setdefault(sp.key, sp)  # each once; a thread's cards come here too)
        # its card going: a neighbour's
        anchor = self.strip.kept_anchor(anchor, once, self.viewport().height())
        self.model = list(once.values())
        self._index = {s.key: i for i, s in enumerate(self.model)}
        self.strip.set_keys(s.key for s in self.model)
        if getattr(self, "_folded", None):  # a thread grown: its folded branches stay so
            self._hidden = postkeys.hidden_under(self._folded, self._thread_keys(),
                                                 self._depth_of)
        for key in [k for k in self.rows if k not in self._index]:
            self._let_go(key)
        for key in [k for k in self._kept if k not in self._index]:
            del self._kept[key]
        # a copy: a card made anew can move the scroll bar (the focus it held hidden),
        # and _realize then lets cards go or builds some, mid-loop — "dictionary changed
        # size during iteration", seven times in a night's log (07.11)
        for key, row in list(self.rows.items()):
            if self.rows.get(key) is not row or key not in self._index:
                continue  # let go meanwhile, or built from the new specs already
            spec = self.model[self._index[key]]
            if row.spec is not spec:
                row.update_spec(spec)
                self._dirty.add(key)
        if self._dirty:
            for key in list(self._dirty):  # their new heights, before the places
                row = self.rows.get(key)
                if row is not None:
                    self._h[key] = (self._width, self._measure(row, self._width))
            self._dirty = set()
        if not keep_position and around in self._index:
            self._lay_out(anchor=(around, 6))
        else:
            self._lay_out(anchor=anchor)
        if anchor and anchor[0] in self._ys and \
                (self._target is None or self._target[0] == "anchor"):
            self._set_target(("anchor", anchor[0], anchor[1]))
        self._seen_timer.start()

    def update_spec(self, key, spec):
        """One card's spec changed (a thread's focus moved): its place in the model, and
        its card if it is built — one not built yet comes so."""
        i = self._index.get(key)
        if i is None:
            return
        self.model[i] = spec
        row = self.rows.get(key)
        if row is not None and row.spec is not spec:
            row.update_spec(spec)

    def keep_for_all(self, **kept):
        """What every card holds (a thread's "open every warning"): set on the built
        ones by the caller, kept here for the ones built later (KEPT)."""
        for spec in self.model:
            if spec.key not in self.rows:
                self._kept[spec.key] = {**self._kept.get(spec.key, {}), **kept}

    def keys(self):
        """Every key shown or to be shown (built or not)."""
        return [s.key for s in self.model]

    def has(self, key):
        return key in self._index

    def _bring(self, key):
        """The card of key built: the screen goes to it. True if it is there now."""
        if key in self.rows:
            return True
        if key not in self._index:
            return False
        if key in self._hidden:
            return False
        self._held.add(key)
        self.verticalScrollBar().setValue(max(0, self._ys.get(key, 0) - 6))
        self._realize()
        return key in self.rows

    def clear(self):
        self.set_specs([], keep_position=False)

    def rebuild_rows(self):
        """Every card built again from what it holds, in its place, the reading place
        kept (another theme tried from the menu: new colours, shapes and words)."""
        anchor = self._reading_anchor()
        for key in list(self.rows):
            self._let_go(key)
        self._h = {}
        self._width = 0  # measured anew in the new look
        self._lay_out(anchor=anchor)
        if anchor and anchor[0] in self._ys:
            self._set_target(("anchor", anchor[0], anchor[1]))

    def let_go_rows(self):
        """Before the whole application is restyled (a theme tried): the cards go now,
        not after — Qt restyles every widget alive, and restyling them only to build them
        again in the new theme was most of the seconds a theme took. bring_back_rows()
        builds them again, the reading place kept. The caller flushes the deletions
        (sendPostedEvents DeferredDelete) before restyling."""
        if not self.rows:
            return None
        anchor = self._reading_anchor()
        for key in list(self.rows):
            self._let_go(key)
        self.order = []
        self._pending = []
        # the restyle resizes and re-lays out everything: no card is built meanwhile —
        # it would be built in the old theme, and kept
        self._paused = True
        return anchor

    def bring_back_rows(self, state):
        self._paused = False
        if state is None:
            self._lay_out()
            return
        self._h = {}
        self._width = 0
        self._lay_out(anchor=state)
        if state[0] in self._ys:
            self._set_target(("anchor", state[0], state[1]))

    def scroll_to(self, key, where="top"):
        if self._bring(key):
            self._set_target(("row", key, where))

    def scroll_to_end(self, end=True):
        sb = self.verticalScrollBar()
        sb.setValue(sb.maximum() if end else 0)
        self._realize()
        self._set_target(("end", end))

    def set_unread(self, status_ids, unread=False):
        ids = set(status_ids)
        for spec in self.model:  # cards not built too: they're built as they are now
            if spec.entry is not None and spec.entry.id in ids or spec.key in ids:
                spec.unread = unread  # (an event's row by its key, "event:<id>")
        for row in self.rows.values():
            if row.status_id in ids:
                row.set_unread(unread)

    def refresh_status(self, changed):
        """One post changed (a like, a boost, an edit): only its cards are redone.
        changed: the Post as it is now (None: look at every card)."""
        if changed is None:
            self.refresh_from_store()
            return
        changed = real_entry(changed)
        for i, spec in enumerate(self.model):
            if spec.entry is None or spec.post.id != changed.id:
                continue
            # the post itself changed: on its own card, and inside every boost of it
            # (a boost's stored copy still holds the post as it was)
            fresh = replace(spec.entry, post=changed) if isinstance(spec.entry, Share) \
                else changed
            if fresh == spec.entry:
                continue
            new = replace(spec, entry=fresh)
            self.model[i] = new
            row = self.rows.get(spec.key)
            if row is not None:
                row.update_spec(new)

    def refresh_from_store(self):
        for key, row in self.rows.items():
            if row.status_id is None:
                continue
            fresh = self.ctx.view.stored(row.status_id)
            if fresh is not None and fresh != row.spec.entry:
                new = replace(row.spec, entry=fresh)
                self.model[self._index[key]] = new
                row.update_spec(new)

    def remove_status(self, sid):
        keep = [s for s in self.model if s.entry is None or
                (s.entry.id != sid and s.post.id != sid)]
        if len(keep) != len(self.model):
            self.set_specs(keep)

    def unread_keys(self):
        """Unread, built or not, top to bottom."""
        return [s.key for s in self.model if s.unread]

    def unread_status_ids(self):
        return [s.entry.id for s in self.model if s.unread and s.entry is not None]

    # ---- what the reader saw --------------------------------------------------------
    HOLE_PX = 40  # an empty stretch on screen this tall, the gaps between cards aside

    def _check_holes(self):
        """An empty stretch on the screen with nothing waiting to be built: a hole in the
        lane — the screen mostly empty, or a card's room left blank (at the lane's end:
        the last post, then a post's height of nothing, 29.10). Said in the log with what
        stands where, once a minute at most, so a report shows it; and mended: every place
        again from the heights known now, the cards near the screen built — once a hole."""
        if not self.windowed or not self.model or self._paused:
            return
        if self._pending:
            if self._more.isActive():
                return  # still being built
            # waiting with nothing to build them: a hole that never mends (29.10)
            log.warning("lane: %d cards waited to be built, none building: %s",
                        len(self._pending), self._pending[:8])
            self._more.start()
            return
        sb = self.verticalScrollBar()
        top, vh = sb.value(), self.viewport().height()
        if vh < 100 or self._total <= vh:
            return
        bottom = min(top + vh, self._total)
        # what is drawn where, as Qt has it — not the places as they should be: a card
        # hidden, or left where it stood, covers nothing (the blank under the last post
        # after a new one came, 29.10, said nothing in the log)
        spans = [(r.y(), r.y() + r.height()) for r in
                 (self.rows[k] for k in self.order) if r.isVisibleTo(self.body)]
        if self.header.count():
            spans.append((self.strip.head[0], self.strip.head[0] + self._chrome[0]))
        if self.footer.count():
            spans.append((self.strip.foot_top, self.strip.foot_top + self._chrome[1]))
        at, hole, shown = top, None, 0
        for a, b in sorted(spans):
            if b <= at:
                continue
            if a >= bottom:
                break
            if a - at > self.HOLE_PX and hole is None:
                hole = (at, a)
            shown += min(b, bottom) - max(a, at)
            at = max(at, b)
        if hole is None and bottom - at > self.HOLE_PX:
            hole = (at, bottom)
        if hole is None:
            return
        now = time.monotonic()
        if now - getattr(self, "_hole_said", 0) >= 60:
            self._hole_said = now
            want = self._wanted()
            log.warning("hole in a lane: %d–%d empty, %d of %d px on screen covered at %d "
                        "(max %d, total %d, width %d, hidden %d, target %s); wanted %s; "
                        "built %s; places %s", hole[0], hole[1], shown, vh, top,
                        sb.maximum(), self._total, self._width, len(self._hidden),
                        self._target, want[:12], self.order[-12:],
                        [(k, self._ys.get(k), self._h.get(k)) for k in want[:12]])
            log.warning("hole in a lane: drawn %s", [
                (k, r.y(), r.height(), r.isVisibleTo(self.body)) for k, r in
                ((k, self.rows[k]) for k in self.order) if r.y() + r.height() > top - vh
                and r.y() < bottom + vh])
        if getattr(self, "_mended_at", None) != (top, self._total):
            self._mended_at = (top, self._total)
            for row in self.rows.values():  # a card of the lane hidden: shown again
                if not row.isVisibleTo(self.body):
                    row.show()
            self._lay_out()

    def _check_places(self):
        """The cards on screen measured again once the screen stands still: a card whose
        height changed without telling the watcher (a picture in, a warning opened) kept
        the place it had — a gap, or one card over another — until the lane's next
        refresh, 15–30 s later (29.10). They are few, and their heights are cached: under
        a millisecond each."""
        if not self.rows or self._paused or not self._width:
            return
        sb = self.verticalScrollBar()
        top, vh = sb.value(), self.viewport().height()
        changed = False
        for k in self.order:
            y = self._ys.get(k, 0)
            if y > top + vh:
                break
            row = self.rows[k]
            if y + row.height() < top:
                continue
            if self.strip.measured(k, self._width, self._measure(row, self._width)):
                changed = True
        if changed:
            log.debug("lane: places mended on screen")
            self._lay_out()

    def _strays(self):
        """Cards on the lane's body that the lane doesn't own (self.rows): nothing moves
        or lets them go, so they stand where they were — over the cards that came there
        since (two posts in one place, 29.10). Gone, and said in the log with how."""
        own = set(map(id, self.rows.values())) | {id(self._head), id(self._foot)}
        gone = [c for c in self.body.children() if isinstance(c, QWidget)
                and id(c) not in own and not c.isHidden()]
        for c in gone:
            key = getattr(getattr(c, "spec", None), "key", None)
            log.warning("lane: a card no one owns (%s %s) was on screen at %d; gone",
                        type(c).__name__, key, c.y())
            drop(c)
        return len(gone)

    def _emit_seen(self):
        self._strays()
        self._check_places()
        self._check_holes()
        if not self.isVisible() or self.window().isMinimized():
            return
        # a window in the background isn't being read — unless the reader scrolls it
        from ..common.lane import reading_now
        if not reading_now(self.ctx.cfg, self._window_active(), self._touched_at,
                           time.monotonic()):
            from PySide6.QtWidgets import QApplication
            log.debug("seen: not counted, the window is in the background (%s active)",
                      type(QApplication.activeWindow()).__name__)
            return
        if self._target is not None and self._target[0] != "anchor":
            log.debug("seen: not counted, on the way to %s", self._target[:2])
            return  # still on its way somewhere: what's on screen is not what's read
        # (an anchor only holds the post on top in place while pictures come in: the
        # reader sees exactly that, so it doesn't stop anything)
        sbar = self.verticalScrollBar()
        last = self.strip.last_whole(sbar.value(), self.viewport().height()) \
            if self.model else None
        if last is not None:  # where it opens next time (LaneModel.stood)
            # at the end, or nearly: the heights settling below move the end a little
            # while the reader sees the last post (21 px off it in a test, 29.10)
            self.stood.emit(str(last), sbar.maximum() - sbar.value() <= self.HOLE_PX)
        sb = self.verticalScrollBar()
        vtop, vh = sb.value(), self.viewport().height()
        vbot = vtop + vh
        at_end = sb.value() >= sb.maximum()
        ids = []
        glimpsed = set()
        # the cards on screen, those glimpsed before and those the scroll went past
        near = set(self._glimpsed) | self._swept
        start = self._first_below(vtop)
        shown = []
        for key in self.order[start:]:
            if self._top(self.rows[key]) >= vbot:
                break
            near.add(key)
            sid = getattr(self.rows[key], "status_id", None)
            if sid and not str(sid).startswith("event:"):
                shown.append(sid)
        tell = getattr(getattr(self.ctx, "view", None), "on_screen", None)
        if shown and tell is not None:
            tell(shown)  # their numbers asked again in a while (core/counts.py)
        swept, self._swept = self._swept, set()
        for key in [k for k in self.order if k in near]:
            row = self.rows.get(key)
            if row is None or not row.spec.unread:
                continue
            if key in swept:
                ids.append(row.status_id)
                continue
            top = self._top(row)
            got = seen(top, top + row.height(), vtop, vbot, at_end, key in self._glimpsed)
            if got == "read":
                ids.append(row.status_id)
            elif got == "glimpsed":
                glimpsed.add(key)
        before = self._glimpsed
        self._glimpsed = (self._glimpsed & {k for k in self.order
                                             if self.rows[k].spec.unread}) | glimpsed
        # on screen, not all of it yet: still to be read (the debug theme shows it)
        for key in before ^ self._glimpsed:
            row = self.rows.get(key)
            if row is not None and hasattr(row, "card"):
                _mark(row.card, "glimpsed", key in self._glimpsed)
        if ids:
            log.debug("seen on screen: %d", len(ids))
            self.seen.emit(ids)

    restyle = False  # another theme was tried while this was out of sight

    def showEvent(self, e):
        super().showEvent(e)
        if self.restyle:
            self.restyle = False
            self.rebuild_rows()
        else:
            self._lay_out()
        self._seen_timer.start()
