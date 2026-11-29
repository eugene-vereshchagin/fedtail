"""Fields to type in, as they are drawn: their background the theme's field colour (off —
field_off), their frame standing 3:1 apart from what is around it (WCAG 1.4.11).

29.11: Point's fields on KDE — white on a white card, framed 2.75:1 (Breeze's spin boxes
1.35:1) — all read as switched off. Used by tests/test_qt_smoke.py on every theme and by
tools/qt_tour.py on every window the tour opens.
"""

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


def fill_of(w):
    """The colour most of the field's inside is painted (the words are few)."""
    img = w.grab().toImage()
    width, height = img.width(), img.height()
    seen = Counter()
    for x in range(width // 8, width - width // 8, max(1, width // 40)):
        for y in range(height // 4, height - height // 4 + 1, max(1, height // 10)):
            seen[img.pixelColor(x, y).name()] += 1
    return palette.Color.parse(seen.most_common(1)[0][0]) if seen else None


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
    img = win.grab(QRect(at.x() - 6, at.y() - 2, 12, 5)).toImage()
    if img.width() < 4 or img.height() < 1:
        return None
    y = img.height() // 2
    ground = _c(img.pixelColor(0, y))
    edge = [_c(img.pixelColor(x, y)) for x in range(img.width() // 2 - 2, img.width())]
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
