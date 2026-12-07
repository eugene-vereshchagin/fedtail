"""The picture editor of the windows (Qt): a picture turned, cropped, lighter or darker,
marked with a rectangle, an oval, a line, an arrow, a pencil, words — before it is sent
(a tester, 102). It only collects the edit; common/imageedit.py makes the picture (and
the preview shown here), the same as every other interface's."""

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
)

from ...i18n import _
from ..common import imageedit

VIEW_W, VIEW_H = 760, 520
TOOLS = ("crop", "rect", "ellipse", "line", "arrow", "pen", "text")
WIDTHS = ((0.003, "img_thin"), (0.006, "img_medium"), (0.012, "img_thick"))


class _Canvas(QLabel):
    """The picture as edited so far; a drag draws the mark being made over it."""
    pressed = Signal(float, float)
    moved = Signal(float, float)
    released = Signal(float, float)

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.overlay = None  # paint(QPainter, w, h)

    def _frac(self, e):
        pm = self.pixmap()
        if pm is None or pm.isNull():
            return None
        p = e.position()
        return p.x() / max(1, pm.width()), p.y() / max(1, pm.height())

    def mousePressEvent(self, e):  # noqa: N802 — Qt's names
        f = self._frac(e)
        if f:
            self.pressed.emit(*f)

    def mouseMoveEvent(self, e):  # noqa: N802
        f = self._frac(e)
        if f:
            self.moved.emit(*f)

    def mouseReleaseEvent(self, e):  # noqa: N802
        f = self._frac(e)
        if f:
            self.released.emit(*f)

    def paintEvent(self, e):  # noqa: N802
        super().paintEvent(e)
        pm = self.pixmap()
        if self.overlay is not None and pm is not None and not pm.isNull():
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.overlay(p, pm.width(), pm.height())
            p.end()


class ImageEditDialog(QDialog):
    """edit(): what was done (common/imageedit's dict); path: the picture edited."""

    def __init__(self, parent, path, edit=None):
        super().__init__(parent)
        self.setWindowTitle(_("img_edit_title"))
        self.path = path
        e = imageedit.normal(edit or {})
        self.rotate, self.marks, self.crop = e["rotate"], e["marks"], e["crop"]
        self.done_marks = []  # undo: what each step was ("mark", "crop")
        self.color = "#e02020"
        self.drag = None  # [tool, points]
        lay = QVBoxLayout(self)
        tools = QHBoxLayout()
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for name in TOOLS:
            b = QPushButton(_("img_" + name))
            b.setObjectName("tool")
            b.setCheckable(True)
            b.setProperty("tool", name)
            self.group.addButton(b)
            tools.addWidget(b)
        self.group.buttons()[1].setChecked(True)  # the rectangle first
        tools.addStretch(1)
        self.color_btn = QPushButton(_("img_color"))
        self.color_btn.setObjectName("tool")
        self.color_btn.clicked.connect(self._pick_color)
        tools.addWidget(self.color_btn)
        self.width_box = QComboBox()
        for w, key in WIDTHS:
            self.width_box.addItem(_(key), w)
        self.width_box.setCurrentIndex(1)
        tools.addWidget(self.width_box)
        lay.addLayout(tools)
        self.canvas = _Canvas()
        self.canvas.setMinimumSize(200, 150)
        self.canvas.pressed.connect(self._press)
        self.canvas.moved.connect(self._move)
        self.canvas.released.connect(self._release)
        self.canvas.overlay = self._overlay
        lay.addWidget(self.canvas, 1)
        adjust = QHBoxLayout()
        turn = QPushButton("↻ " + _("img_rotate"))
        turn.setObjectName("tool")
        turn.clicked.connect(self._turn)
        adjust.addWidget(turn)
        self.bright = self._slider(adjust, "img_bright", e["brightness"])
        self.contrast = self._slider(adjust, "img_contrast", e["contrast"])
        undo = QPushButton(_("img_undo"))
        undo.setObjectName("tool")
        undo.clicked.connect(self.undo)
        adjust.addWidget(undo)
        reset = QPushButton(_("img_reset"))
        reset.setObjectName("tool")
        reset.clicked.connect(self.reset)
        adjust.addWidget(reset)
        lay.addLayout(adjust)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self._redraw_soon = QTimer(self, singleShot=True, interval=60)
        self._redraw_soon.timeout.connect(self.redraw)
        self.redraw()

    def _slider(self, row, key, value):
        row.addWidget(QLabel(_(key)))
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(25, 300)
        s.setValue(round(value * 100))
        s.setMinimumWidth(100)
        s.valueChanged.connect(lambda _v: self._redraw_soon.start())
        row.addWidget(s)
        return s

    def tool(self):
        b = self.group.checkedButton()
        return b.property("tool") if b is not None else "rect"

    def set_tool(self, name):
        for b in self.group.buttons():
            if b.property("tool") == name:
                b.setChecked(True)

    def edit(self):
        return imageedit.normal({"rotate": self.rotate, "marks": self.marks,
                                 "crop": self.crop,
                                 "brightness": self.bright.value() / 100,
                                 "contrast": self.contrast.value() / 100})

    def redraw(self):
        """The picture as the core makes it, without the crop (it's drawn over)."""
        e = dict(self.edit(), crop=None)
        data = imageedit.preview(self.path, e, max_side=max(VIEW_W, VIEW_H))
        pm = QPixmap()
        if data:
            pm.loadFromData(data)
        if not pm.isNull():
            pm = pm.scaled(VIEW_W, VIEW_H, Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
        self.canvas.setPixmap(pm)
        self.canvas.setFixedSize(pm.size() if not pm.isNull() else self.canvas.size())
        self.canvas.update()

    # ---- drawing ------------------------------------------------------------------
    def _press(self, x, y):
        tool = self.tool()
        if tool == "text":
            text, ok = QInputDialog.getText(self, _("img_text"), _("img_text_q"))
            if ok and text.strip():
                self.add_mark({"kind": "text", "points": [[x, y]], "text": text.strip(),
                               "color": self.color, "size": self.width_box.currentData() * 8})
            return
        self.drag = [tool, [[x, y]]]

    def _move(self, x, y):
        if self.drag is None:
            return
        if self.drag[0] == "pen":
            self.drag[1].append([x, y])
        else:
            self.drag[1][1:] = [[x, y]]
        self.canvas.update()

    def _release(self, x, y):
        if self.drag is None:
            return
        tool, pts = self.drag
        self.drag = None
        if tool != "pen":
            pts = [pts[0], [x, y]]
        if tool == "crop":
            (x0, y0), (x1, y1) = pts
            self.set_crop([x0, y0, x1, y1])
            return
        self.add_mark({"kind": tool, "points": pts, "color": self.color,
                       "width": self.width_box.currentData()})

    def add_mark(self, mark):
        before = len(self.marks)
        self.marks = imageedit.normal({"marks": self.marks + [mark]})["marks"]
        if len(self.marks) > before:
            self.done_marks.append("mark")
        self.redraw()

    def set_crop(self, box):
        self.crop = imageedit.normal({"crop": box})["crop"]
        self.done_marks.append("crop")
        self.canvas.update()

    def undo(self):
        if not self.done_marks:
            return
        what = self.done_marks.pop()
        if what == "mark" and self.marks:
            self.marks = self.marks[:-1]
        elif what == "crop":
            self.crop = None
        self.redraw()

    def reset(self):
        self.rotate, self.marks, self.crop, self.done_marks = 0, [], None, []
        self.bright.setValue(100)
        self.contrast.setValue(100)
        self.redraw()

    def _turn(self):
        # what was marked or cut stands on the picture as it was turned: turned with it
        self.rotate = (self.rotate + 90) % 360
        self.marks = [dict(m, points=[[1 - y, x] for x, y in m["points"]])
                      for m in self.marks]
        if self.crop:
            x0, y0, x1, y1 = self.crop
            self.crop = [1 - y1, x0, 1 - y0, x1]
        self.redraw()

    def _pick_color(self):
        c = QColorDialog.getColor(QColor(self.color), self, _("img_color"))
        if c.isValid():
            self.color = c.name()
            self.color_btn.setStyleSheet(f"color: {self.color}")

    def _overlay(self, p, w, h):
        if self.crop:  # outside the crop dimmed
            x0, y0, x1, y1 = self.crop
            keep = QRectF(x0 * w, y0 * h, (x1 - x0) * w, (y1 - y0) * h)
            shade = QColor(0, 0, 0, 140)
            for r in (QRectF(0, 0, w, keep.top()), QRectF(0, keep.bottom(), w, h - keep.bottom()),
                      QRectF(0, keep.top(), keep.left(), keep.height()),
                      QRectF(keep.right(), keep.top(), w - keep.right(), keep.height())):
                p.fillRect(r, shade)
            p.setPen(QPen(QColor("white"), 1, Qt.PenStyle.DashLine))
            p.drawRect(keep)
        if self.drag is None:
            return
        tool, pts = self.drag
        p.setPen(QPen(QColor(self.color), 2, Qt.PenStyle.DashLine if tool == "crop"
                      else Qt.PenStyle.SolidLine))
        pts = [QPointF(x * w, y * h) for x, y in pts]
        if len(pts) < 2:
            return
        if tool in ("crop", "rect"):
            p.drawRect(QRectF(pts[0], pts[-1]).normalized())
        elif tool == "ellipse":
            p.drawEllipse(QRectF(pts[0], pts[-1]).normalized())
        elif tool == "pen":
            p.drawPolyline(pts)
        else:
            p.drawLine(pts[0], pts[-1])
