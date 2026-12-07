"""The picture editor of the GTK window, as Qt's: a picture turned, cropped, lighter or
darker, marked with a rectangle, an oval, a line, an arrow, a pencil, words — before it
is sent (a tester, 102). It only collects the edit; common/imageedit.py makes the
picture (and the preview shown here), the same as every other interface's."""

from __future__ import annotations

import math

from ...i18n import _
from ..common import imageedit
from .dialogs import _box, _buttons, _window, ask_text
from .gi_setup import Gdk, GLib, Gtk, tip

VIEW_W, VIEW_H = 760, 520
TOOLS = ("crop", "rect", "ellipse", "line", "arrow", "pen", "text")
WIDTHS = ((0.003, "img_thin"), (0.006, "img_medium"), (0.012, "img_thick"))


def _rgb(color):
    c = color.lstrip("#")
    return tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))


class ImageEditDialog:
    """edit(): what was done (common/imageedit's dict); path: the picture edited;
    done(edit) on OK, nothing on Cancel."""

    def __init__(self, parent, path, done, edit=None):
        self.path = path
        self.done = done
        e = imageedit.normal(edit or {})
        self.rotate, self.marks, self.crop = e["rotate"], e["marks"], e["crop"]
        self.done_marks = []  # undo: what each step was ("mark", "crop")
        self.color = "#e02020"
        self.drag = None  # [tool, points]
        self.size = (0, 0)  # the preview as shown
        self._soon = 0
        self.dlg = dlg = _window(parent, _("img_edit_title"), VIEW_W + 40, VIEW_H + 160)
        dlg.set_modal(True)
        dlg.connect("close-request", lambda _w: self._stop_soon() or False)
        box = _box()
        tools = Gtk.Box(spacing=4)
        self.tool_btns = {}
        first = None
        for name in TOOLS:
            b = Gtk.ToggleButton(label=_("img_" + name))
            if first is None:
                first = b
            else:
                b.set_group(first)
            self.tool_btns[name] = b
            tools.append(b)
        self.tool_btns["rect"].set_active(True)  # the rectangle first
        tools.append(Gtk.Box(hexpand=True))
        if hasattr(Gtk, "ColorDialogButton"):  # GTK 4.10+
            self.color_btn = Gtk.ColorDialogButton(
                dialog=Gtk.ColorDialog(title=_("img_color"), with_alpha=False))
            self.color_btn.connect("notify::rgba", lambda b, _p: self._color_picked(b))
            tip(self.color_btn, _("img_color"))
            tools.append(self.color_btn)
            self.set_color(self.color)
        else:
            self.color_btn = None
        self.width_box = Gtk.DropDown.new_from_strings([_(k) for _w, k in WIDTHS])
        self.width_box.set_selected(1)
        tools.append(self.width_box)
        box.append(tools)
        self.pic = Gtk.Picture(can_shrink=True)
        self.layer = Gtk.DrawingArea()
        self.layer.set_draw_func(self._overlay)
        self.canvas = Gtk.Overlay(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                                  vexpand=True)
        self.canvas.set_child(self.pic)
        self.canvas.add_overlay(self.layer)
        self.canvas.set_cursor(Gdk.Cursor.new_from_name("crosshair", None))
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda _g, x, y: self._at(self._press, x, y))
        drag.connect("drag-update", lambda g, dx, dy: self._dragged(g, self._move, dx, dy))
        drag.connect("drag-end", lambda g, dx, dy: self._dragged(g, self._release, dx, dy))
        self.canvas.add_controller(drag)
        box.append(self.canvas)
        adjust = Gtk.Box(spacing=6)
        turn = Gtk.Button(label="↻ " + _("img_rotate"))
        turn.connect("clicked", lambda _b: self._turn())
        adjust.append(turn)
        self.bright = self._slider(adjust, "img_bright", e["brightness"])
        self.contrast = self._slider(adjust, "img_contrast", e["contrast"])
        undo = Gtk.Button(label=_("img_undo"))
        undo.connect("clicked", lambda _b: self.undo())
        adjust.append(undo)
        reset = Gtk.Button(label=_("img_reset"))
        reset.connect("clicked", lambda _b: self.reset())
        adjust.append(reset)
        box.append(adjust)
        cancel = Gtk.Button(label=_("cancel"))
        cancel.connect("clicked", lambda _b: self.reject())
        ok = Gtk.Button(label="OK")
        ok.add_css_class("suggested-action")
        ok.connect("clicked", lambda _b: self.accept())
        box.append(_buttons(cancel, ok))
        dlg.set_child(box)
        self.redraw()
        dlg.present()

    def _slider(self, row, key, value):
        row.append(Gtk.Label(label=_(key)))
        s = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 25, 300, 1)
        s.set_value(round(value * 100))
        s.set_draw_value(False)
        s.set_hexpand(True)
        s.set_size_request(100, -1)
        s.connect("value-changed", lambda _s: self._redraw_soon())
        row.append(s)
        return s

    def _redraw_soon(self):
        self._stop_soon()

        def go():
            self._soon = 0
            self.redraw()
            return False
        self._soon = GLib.timeout_add(60, go)

    def _stop_soon(self):
        if self._soon:
            GLib.source_remove(self._soon)
            self._soon = 0

    def tool(self):
        return next((n for n, b in self.tool_btns.items() if b.get_active()), "rect")

    def set_tool(self, name):
        self.tool_btns[name].set_active(True)

    def width(self):
        return WIDTHS[min(self.width_box.get_selected(), len(WIDTHS) - 1)][0]

    def edit(self):
        return imageedit.normal({"rotate": self.rotate, "marks": self.marks,
                                 "crop": self.crop,
                                 "brightness": self.bright.get_value() / 100,
                                 "contrast": self.contrast.get_value() / 100})

    def redraw(self):
        """The picture as the core makes it, without the crop (it's drawn over)."""
        self._stop_soon()
        e = dict(self.edit(), crop=None)
        data = imageedit.preview(self.path, e, max_side=max(VIEW_W, VIEW_H))
        tex = None
        if data:
            try:
                tex = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
            except GLib.Error:
                tex = None
        self.pic.set_paintable(tex)
        if tex is not None:
            w, h = tex.get_width(), tex.get_height()
            k = min(VIEW_W / max(1, w), VIEW_H / max(1, h))
            self.size = (max(1, round(w * k)), max(1, round(h * k)))
            self.pic.set_size_request(*self.size)
            self.canvas.set_size_request(*self.size)
        self.layer.queue_draw()

    # ---- drawing ------------------------------------------------------------------
    def _at(self, then, x, y):
        w, h = self.size
        if w and h:
            then(x / w, y / h)

    def _dragged(self, gesture, then, dx, dy):
        ok, x, y = gesture.get_start_point()
        if ok:
            self._at(then, x + dx, y + dy)

    def _press(self, x, y):
        tool = self.tool()
        if tool == "text":
            size = self.width() * 8
            color = self.color
            ask_text(self.dlg, _("img_text"), _("img_text_q"),
                     lambda text: self.add_mark({"kind": "text", "points": [[x, y]],
                                                 "text": text, "color": color,
                                                 "size": size}))
            return
        self.drag = [tool, [[x, y]]]

    def _move(self, x, y):
        if self.drag is None:
            return
        if self.drag[0] == "pen":
            self.drag[1].append([x, y])
        else:
            self.drag[1][1:] = [[x, y]]
        self.layer.queue_draw()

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
                       "width": self.width()})

    def add_mark(self, mark):
        before = len(self.marks)
        self.marks = imageedit.normal({"marks": self.marks + [mark]})["marks"]
        if len(self.marks) > before:
            self.done_marks.append("mark")
        self.redraw()

    def set_crop(self, box):
        self.crop = imageedit.normal({"crop": box})["crop"]
        self.done_marks.append("crop")
        self.layer.queue_draw()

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
        self.bright.set_value(100)
        self.contrast.set_value(100)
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

    def set_color(self, color):
        self.color = color
        if self.color_btn is not None:
            rgba = Gdk.RGBA()
            if rgba.parse(color) and not rgba.equal(self.color_btn.get_rgba()):
                self.color_btn.set_rgba(rgba)

    def _color_picked(self, btn):
        c = btn.get_rgba()
        self.color = "#{:02x}{:02x}{:02x}".format(*(round(v * 255)
                                                    for v in (c.red, c.green, c.blue)))

    def _overlay(self, _area, cr, w, h):
        if self.crop:  # outside the crop dimmed
            x0, y0, x1, y1 = self.crop
            kx, ky, kw, kh = x0 * w, y0 * h, (x1 - x0) * w, (y1 - y0) * h
            cr.set_source_rgba(0, 0, 0, 0.55)
            cr.rectangle(0, 0, w, h)
            cr.rectangle(kx, ky, kw, kh)
            cr.set_fill_rule(1)  # cairo.FILL_RULE_EVEN_ODD: the frame round the crop
            cr.fill()
            cr.set_source_rgb(1, 1, 1)
            cr.set_line_width(1)
            cr.set_dash([4, 3])
            cr.rectangle(kx, ky, kw, kh)
            cr.stroke()
        if self.drag is None:
            return
        tool, pts = self.drag
        if len(pts) < 2:
            return
        cr.set_source_rgb(*_rgb(self.color))
        cr.set_line_width(2)
        cr.set_dash([4, 3] if tool == "crop" else [])
        pts = [(x * w, y * h) for x, y in pts]
        (ax, ay), (bx, by) = pts[0], pts[-1]
        if tool in ("crop", "rect"):
            cr.rectangle(min(ax, bx), min(ay, by), abs(bx - ax), abs(by - ay))
        elif tool == "ellipse":
            rx, ry = abs(bx - ax) / 2, abs(by - ay) / 2
            if rx < 1 or ry < 1:
                return
            cr.save()
            cr.translate((ax + bx) / 2, (ay + by) / 2)
            cr.scale(rx, ry)
            cr.arc(0, 0, 1, 0, 2 * math.pi)
            cr.restore()
        elif tool == "pen":
            cr.move_to(*pts[0])
            for p in pts[1:]:
                cr.line_to(*p)
        else:
            cr.move_to(ax, ay)
            cr.line_to(bx, by)
        cr.stroke()

    def accept(self):
        edit = self.edit()
        self.dlg.close()
        self.done(edit)

    def reject(self):
        self.dlg.close()
