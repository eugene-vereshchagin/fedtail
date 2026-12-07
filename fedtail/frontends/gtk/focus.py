"""A picture's description and focus point before it is sent, as Qt's: a click on the
picture puts a cross there (Mastodon's focus: what a cropped preview keeps), "Centre"
takes it away; the description below. done(description, focus or None) on OK.
"Edit the picture…" (common/imageedit, Pillow) above: the picture becomes its edited
copy — `path` then names it."""

from __future__ import annotations

import math

from ...i18n import _
from ..common.focus import from_focus, to_focus
from .dialogs import _box, _buttons, _window
from .gi_setup import Gdk, GLib, Gtk

SIDE = 360


class FocusDialog:
    def __init__(self, parent, path, description, focus, done, edit_folder=None,
                 with_focus=True):
        self.focus = list(focus) if focus else None
        self.done = done
        self.path = path  # the picture: an edited copy once "Edit the picture…" is done
        self.edit_folder = edit_folder
        self.dlg = dlg = _window(parent, _("alt_title"), 460, 560)
        dlg.set_modal(True)
        box = _box()
        self.size = (0, 0)
        self.pic = None
        # "Edit the picture…": a still picture only, and Pillow to make it
        from ..common import imageedit
        from ..common.compose import picture_kind
        from .gi_setup import tip
        if edit_folder and imageedit.available() and picture_kind(path):
            self.edit_btn = Gtk.Button(label=_("img_edit"), halign=Gtk.Align.START)
            tip(self.edit_btn, _("img_edit_tip"))
            self.edit_btn.connect("clicked", lambda _b: self.edit_picture())
            box.append(self.edit_btn)
        tex = self._texture(path) if with_focus else None
        if tex is not None:
            self.pic = pic = Gtk.Picture.new_for_paintable(tex)
            pic.set_can_shrink(True)
            pic.set_size_request(*self.size)
            self.cross = Gtk.DrawingArea()
            self.cross.set_draw_func(self._draw)
            self.over = over = Gtk.Overlay(halign=Gtk.Align.CENTER)
            over.set_child(pic)
            over.add_overlay(self.cross)
            over.set_size_request(*self.size)
            over.set_cursor(Gdk.Cursor.new_from_name("crosshair", None))
            tip(over, _("focus_tip"))
            click = Gtk.GestureClick()
            click.connect("pressed", lambda _g, _n, x, y: self._clicked(x, y))
            over.add_controller(click)
            box.append(over)
            row = Gtk.Box(spacing=6)
            self.where = Gtk.Label(xalign=0, hexpand=True)
            self.where.add_css_class("ft-muted")
            row.append(self.where)
            centre = Gtk.Button(label=_("focus_centre"))
            centre.connect("clicked", lambda _b: self._centre())
            row.append(centre)
            box.append(row)
        box.append(Gtk.Label(label=_("alt_prompt"), xalign=0, wrap=True))
        self.text = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.text.get_buffer().set_text(description or "")
        self.text.set_size_request(-1, 90)
        frame = Gtk.Frame(child=self.text)
        box.append(frame)
        cancel = Gtk.Button(label=_("cancel"))
        cancel.connect("clicked", lambda _b: dlg.close())
        ok = Gtk.Button(label=_("save"))
        ok.add_css_class("suggested-action")
        ok.connect("clicked", lambda _b: self._ok())
        box.append(_buttons(cancel, ok))
        dlg.set_child(box)
        self._show_where()
        dlg.present()
        self.text.grab_focus()

    def _texture(self, path):
        """The picture to show, its size on screen in self.size; None — unreadable."""
        try:
            tex = Gdk.Texture.new_from_filename(path)
        except GLib.Error:
            return None
        w, h = tex.get_width(), tex.get_height()
        k = min(SIDE / w, SIDE / h, 1.0)
        self.size = (max(1, int(w * k)), max(1, int(h * k)))
        return tex

    def edit_picture(self):
        """The editor; done — the picture is its edited copy (the focus point set anew:
        a crop moved what it pointed at)."""
        from .imageedit import ImageEditDialog

        def done(edit):
            from ..common import imageedit
            new = imageedit.apply(self.path, edit, self.edit_folder)
            if new == self.path:
                return
            self.path = new
            self.focus = None
            if self.pic is not None:
                tex = self._texture(new)
                if tex is not None:
                    self.pic.set_paintable(tex)
                    self.pic.set_size_request(*self.size)
                    self.over.set_size_request(*self.size)
            self._show_where()
        self.editor = ImageEditDialog(self.dlg, self.path, done)
        return self.editor

    def description(self):
        buf = self.text.get_buffer()
        return buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()

    def _ok(self):
        self.done(self.description(), self.focus)
        self.dlg.close()

    def _clicked(self, x, y):
        w, h = self.size
        if w and h:
            self.focus = list(to_focus(x, y, w, h))
            self._show_where()

    def _centre(self):
        self.focus = None
        self._show_where()

    def _show_where(self):
        if not hasattr(self, "where"):
            return
        self.where.set_text(_("focus_at", x=f"{self.focus[0]:+.2f}", y=f"{self.focus[1]:+.2f}")
                            if self.focus else _("focus_none"))
        self.cross.queue_draw()

    def _draw(self, _area, cr, w, h):
        if not self.focus:
            return
        x, y = from_focus(self.focus, w, h)
        for (r, g, b, a), width in (((0, 0, 0, 0.67), 4), ((1, 1, 1, 1), 2)):
            cr.set_source_rgba(r, g, b, a)
            cr.set_line_width(width)
            cr.arc(x, y, 12, 0, 2 * math.pi)
            cr.stroke()
            cr.move_to(x - 20, y)
            cr.line_to(x + 20, y)
            cr.move_to(x, y - 20)
            cr.line_to(x, y + 20)
            cr.stroke()
