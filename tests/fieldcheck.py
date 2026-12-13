"""Fields to type in, as they are drawn: their background the theme's field colour (off —
field_off), their frame standing 3:1 apart from what is around it (WCAG 1.4.11).

29.11: Point's fields on KDE — white on a white card, framed 2.75:1 (Breeze's spin boxes
1.35:1) — all read as switched off. Used by tests/test_qt_smoke.py on every theme and by
tools/qt_tour.py on every window the tour opens.
"""

import sys
from collections import Counter

from fedtail.frontends import palette

TOLERANCE = 8  # of 255 a channel: what antialiasing and rounding may move a colour


def _c(q):
    return palette.Color(q.red(), q.green(), q.blue())


def _apart(a, b):
    return max(abs(a.r - b.r), abs(a.g - b.g), abs(a.b - b.b))


def fields(root):
    """The visible fields to type in under root (root too): line edits (not the one
    inside a spin box or a list), text editors (not read-only ones), spin boxes, lists
    to pick from."""
    from PySide6.QtWidgets import (
        QAbstractSpinBox,
        QComboBox,
        QLineEdit,
        QPlainTextEdit,
        QTextEdit,
        QWidget,
    )
    out = []
    for w in [root] + root.findChildren(QWidget):
        try:
            if not w.isVisible() or w.width() < 24 or w.height() < 16:
                continue
        except RuntimeError:  # gone meanwhile
            continue
        if isinstance(w, QLineEdit):
            if isinstance(w.parentWidget(), (QAbstractSpinBox, QComboBox)):
                continue
        elif isinstance(w, (QPlainTextEdit, QTextEdit)):
            if w.isReadOnly():
                continue
        elif not isinstance(w, (QAbstractSpinBox, QComboBox)):
            continue
        out.append(w)
    return out


def name_of(w):
    path, p = [], w
    while p is not None and len(path) < 3:
        path.append(type(p).__name__ + (f"#{p.objectName()}" if p.objectName() else ""))
        p = p.parentWidget()
    return " < ".join(path)


class _Pixels:
    """A picture's pixels read at once, as bytes: one call into Qt, not one a pixel —
    hundreds of thousands of small PySide calls brought Python 3.11 on CI down with
    "deallocating None" (a refcount slip in the binding; None is immortal from 3.12)."""

    def __init__(self, image):
        from PySide6.QtGui import QImage
        img = image.convertToFormat(QImage.Format.Format_RGB32)
        self.width, self.height = img.width(), img.height()
        self.stride = img.bytesPerLine()
        self.data = bytes(img.constBits())[:self.stride * self.height]

    def at(self, x, y):
        i = y * self.stride + x * 4  # 0xffRRGGBB, a 32-bit word in the machine's order
        if sys.byteorder == "little":
            b, g, r = self.data[i], self.data[i + 1], self.data[i + 2]
        else:
            r, g, b = self.data[i + 1], self.data[i + 2], self.data[i + 3]
        return palette.Color(r, g, b)


def fill_of(w):
    """The colour most of the field's inside is painted (the words are few)."""
    px = _Pixels(w.grab().toImage())
    width, height = px.width, px.height
    seen = Counter()
    for x in range(width // 8, width - width // 8, max(1, width // 40)):
        for y in range(height // 4, height - height // 4 + 1, max(1, height // 10)):
            if 0 <= x < width and 0 <= y < height:
                seen[px.at(x, y)] += 1
    return seen.most_common(1)[0][0] if seen else None


def frame_contrast(w):
    """How far the field's left edge stands from the surface left of it, as drawn: the
    window's picture across the edge at half the field's height, the most contrasting
    pixel against the one a few pixels out."""
    from PySide6.QtCore import QPoint, QRect
    if not w.visibleRegion().contains(QPoint(1, w.height() // 2)):
        return None  # its edge out of sight: scrolled away under a scroll area's edge
    win = w.window()
    at = w.mapTo(win, QPoint(0, w.height() // 2))
    if at.x() < 6:
        return None  # nothing left of it to stand on
    top = win.childAt(at + QPoint(2, 0))
    if top is not None and top is not w and not w.isAncestorOf(top):
        return None  # something laid over it there (the help's panel over the sidebar)
    px = _Pixels(win.grab(QRect(at.x() - 6, at.y() - 2, 12, 5)).toImage())
    if px.width < 4 or px.height < 1:
        return None
    y = px.height // 2
    # the surface right outside the frame (3 device px out), not 6 px: a field beside a
    # row of buttons (bnw's compose, its formatting bar 4 px away; at 200 % the wider
    # buttons' own edges) was measured against a button (13.12)
    gi = px.width // 2 - 3
    ground = px.at(gi, y)
    if any(palette.contrast(px.at(i, y), ground) > 1.1 for i in range(gi)):
        return None  # no plain surface left of it: words or a button's edge come up close
    edge = [px.at(x, y) for x in range(px.width // 2 - 2, px.width)]
    return max(palette.contrast(c, ground) for c in edge)


def field_problems(root, colors):
    """What is wrong with the fields under root, as lines; colors: the theme's resolved
    colours as QColor (Theme.c)."""
    want_on, want_off = _c(colors["field"]), _c(colors["field_off"])
    out = []
    for w in fields(root):
        on = w.isEnabled()
        fill = fill_of(w)
        want = want_on if on else want_off
        if fill is not None and _apart(fill, want) > TOLERANCE:
            out.append(f"{name_of(w)}: {'on' if on else 'off'}, painted {fill.name()} — "
                       f"the theme's {'field' if on else 'field_off'} is {want.name()}")
        if on:
            seen = frame_contrast(w)
            if seen is not None and seen < palette.FIELD_FRAME - 0.05:
                out.append(f"{name_of(w)}: its frame {seen:.2f}:1 against what is "
                           f"around it — under {palette.FIELD_FRAME:g}:1 reads as off")
    return out
