"""The formatting buttons over the GTK editor (post.format_bar) — Qt's (qt/markup.py):
a row of small buttons; what each does to the text is frontends/common/markup.py's. A
TextBuffer counts in characters, as Python does: no conversion here."""

from ...i18n import _
from ..common import markup
from .gi_setup import Gtk, tip

SQUARE = 30  # the bar's buttons, all of one size

# Ctrl+<letter> → the format, for the editor's own key handler (compose._key)
KEYS = {f.keys.split("+")[-1].lower(): f.name for f in markup.FORMATS if f.keys}


def apply(view, name):
    """Format `name` on a TextView's selection — one step of undo."""
    buf = view.get_buffer()
    text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
    got_sel = buf.get_selection_bounds()
    if got_sel:
        s, e = got_sel[0].get_offset(), got_sel[1].get_offset()
    else:
        s = e = buf.get_iter_at_mark(buf.get_insert()).get_offset()
    got = markup.apply(name, text, s, e)
    buf.begin_user_action()
    buf.set_text(got.text)
    buf.end_user_action()
    buf.select_range(buf.get_iter_at_offset(got.start), buf.get_iter_at_offset(got.end))
    view.grab_focus()


def bar(view, cfg, markdown, held=False):
    """The buttons for the TextView `view` — a column for a place at the side, a row
    above or below — or None when post.format_bar says there are none here. Its `place`
    says where it stands (common/markup.place)."""
    where = markup.place(cfg, markdown)
    if not where:
        return None
    vertical = where in markup.VERTICAL
    row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical
                  else Gtk.Orientation.HORIZONTAL, spacing=2)
    if held and vertical:
        hold(row)
    row.add_css_class("ft-format-bar")
    row.place = where
    row.buttons = {}
    styles = {"bold": "<b>{}</b>", "italic": "<i>{}</i>", "strike": "<s>{}</s>"}
    for f in markup.FORMATS:
        lab = Gtk.Label()
        face = f.face.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        lab.set_markup(styles.get(f.name, "{}").format(face))
        b = Gtk.Button(child=lab)
        b.add_css_class("flat")
        b.add_css_class("ft-tool")
        b.set_can_focus(False)  # the selection stays in the text
        b.set_focus_on_click(False)
        tip(b, markup.tip(f, _(f.tip)))
        b.connect("clicked", lambda _b, n=f.name: apply(view, n))
        row.append(b)
        row.buttons[f.name] = b
    return row


def tools(bar_widget, cfg, buttons):
    """The editor's bar by its text — what goes INTO the post: the marks (bar(), when
    there are any here) and, after a line, `buttons` — what is put in (a file, an
    emoji, a poll, a warning). With no marks the bar is made for the buttons alone,
    where post.format_bar says (a row above the text when it says "off"). The buttons
    are all squares of one size. Returns the bar; `bar.line` is its separator."""
    w = bar_widget
    if w is None:
        mode = ((cfg or {}).get("post") or {}).get("format_bar", "left")
        place = mode if mode in markup.PLACES else "top"
        w = column() if place in markup.VERTICAL else Gtk.Box(spacing=2)
        w.add_css_class("ft-format-bar")
        w.place = place
        w.buttons = {}
    vertical = w.place in markup.VERTICAL
    w.line = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL if vertical
                           else Gtk.Orientation.VERTICAL)
    w.line.set_margin_top(3 if vertical else 0)
    w.line.set_margin_bottom(3 if vertical else 0)
    w.line.set_margin_start(0 if vertical else 3)
    w.line.set_margin_end(0 if vertical else 3)
    w.line.set_visible(bool(w.buttons))
    w.append(w.line)
    w.inserts = list(buttons)
    for b in w.inserts:
        b.set_can_focus(False)  # the cursor stays in the text
        b.set_focus_on_click(False)
        w.append(b)
    for b in list(w.buttons.values()) + w.inserts:
        b.add_css_class("ft-tool")
        b.set_size_request(SQUARE, SQUARE)
        b.set_halign(Gtk.Align.CENTER)
        b.set_valign(Gtk.Align.CENTER)
    return w


def needs(bar_widget):
    """The height a column of the marks and the inserts shown wants."""
    kids = [b for b in list(bar_widget.buttons.values()) + bar_widget.inserts
            if b.get_visible()]
    n = sum(b.measure(Gtk.Orientation.VERTICAL, -1)[0] for b in kids)
    n += max(0, len(kids) - 1) * 2
    if bar_widget.buttons and bar_widget.line.get_visible():
        n += bar_widget.line.measure(Gtk.Orientation.VERTICAL, -1)[0] + 6 + 4
    return n


def hold(col):
    """`col` (a column of buttons) inside a frame that asks for no height of its own
    (the natural one it wants): when it doesn't fit its text's height it is cut, not
    made the editor taller — compose._balance gives its buttons to the other side
    first. The frame is `col.holder`, what stands by the text."""
    sw = Gtk.ScrolledWindow()
    sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL)
    sw.set_propagate_natural_width(True)
    sw.set_has_frame(False)
    sw.set_child(col)
    sw.set_valign(Gtk.Align.FILL)
    col.holder = sw
    return col


def column():
    """A column for the inserts alone, to stand on the other side of the text."""
    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    col.add_css_class("ft-format-bar")
    return hold(col)


def around(text_area, bar_widget, other=None):
    """The text area (the TextView's scrolled frame) with its buttons where they stand:
    a box holding both, or the area itself when there are none. `other`: a second
    column, for the opposite side of a column bar."""
    if bar_widget is None:
        return text_area
    where = bar_widget.place
    vertical = where in markup.VERTICAL
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL if vertical
                  else Gtk.Orientation.VERTICAL, spacing=4)
    box.set_vexpand(True)
    first = where in ("left", "top")
    for x in ((bar_widget, text_area, other) if first else (other, text_area, bar_widget)):
        if x is not None:
            box.append(getattr(x, "holder", x))
    text_area.set_hexpand(True)
    text_area.set_vexpand(True)
    return box
