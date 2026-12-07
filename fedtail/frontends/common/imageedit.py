"""A picture edited before it is sent: turned, cropped, lighter or darker, marked with a
rectangle, an oval, a line, an arrow, a pencil's stroke, words (a tester, 102).

One rule for every interface: the editor on screen only collects what was done — an
"edit", a dict of plain values — and this module makes the picture from it, with
Pillow, the same in the windows, on the page and on the phone. Positions are fractions
of the picture as it stands after turning (0…1 across and down), so the size the editor
shows it at doesn't matter.

    {"rotate": 90,                     # 0, 90, 180, 270 — clockwise
     "brightness": 1.2,                # 1 — as it is (0.2…3)
     "contrast": 0.9,                  # 1 — as it is (0.2…3)
     "marks": [{"kind": "rect", "points": [[.1, .1], [.5, .4]],
                "color": "#e02020", "width": 0.006},
               {"kind": "text", "points": [[.2, .8]], "text": "вот", "color": "#ffffff",
                "size": 0.05}],
     "crop": [0.1, 0.05, 0.9, 0.95]}   # left, top, right, bottom — last of all

The marks are drawn on the turned picture before the crop: what the editor shows. The
file the reader picked is never touched; the result is a copy (PNG for a PNG, else
JPEG at 92, its metadata gone).
"""

from __future__ import annotations

import math
import re
from pathlib import Path

KINDS = ("rect", "ellipse", "line", "arrow", "pen", "text")
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
LIMIT = 3.0  # brightness and contrast: from 1/…​ to this many times


def available():
    """Can pictures be edited here (Pillow)?"""
    try:
        import PIL.Image  # noqa: F401
        import PIL.ImageDraw  # noqa: F401
        import PIL.ImageEnhance  # noqa: F401
    except ImportError:
        return False
    return True


def enabled(cfg):
    """post.picture_editor on, and Pillow here: "Edit the picture…" is offered."""
    return bool(((cfg or {}).get("post") or {}).get("picture_editor", True)) and available()


def button_on(cfg):
    """post.picture_edit_button on (and the editor itself enabled): "Edit the picture…"
    stands by the attached picture, not only inside its description's window."""
    return enabled(cfg) and bool(((cfg or {}).get("post") or {}).get("picture_edit_button", True))


def edit_folder(cfg, cache_dir, path, remote=False):
    """Where the edited copy of the attached picture at `path` goes — None: it can't be
    edited (the editor off or no Pillow, an attachment of the post being edited, not a
    still picture). The one rule of the windows' button, menu and description dialog."""
    from .compose import picture_kind
    if remote or not enabled(cfg) or not picture_kind(path):
        return None
    return Path(cache_dir) / "edited"


def _num(v, lo, hi, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(v) else min(hi, max(lo, v))


def _point(p):
    try:
        return _num(p[0], -1.0, 2.0, 0.0), _num(p[1], -1.0, 2.0, 0.0)
    except (TypeError, IndexError):
        return None


def normal(edit):
    """The edit as it may be done — anything else dropped, numbers in their bounds; a
    page's or a phone's edit comes from outside and is never trusted as it is."""
    edit = edit if isinstance(edit, dict) else {}
    out = {"rotate": int(_num(edit.get("rotate"), 0, 270, 0)) // 90 * 90,
           "brightness": _num(edit.get("brightness"), 1 / LIMIT, LIMIT, 1.0),
           "contrast": _num(edit.get("contrast"), 1 / LIMIT, LIMIT, 1.0),
           "marks": [], "crop": None}
    for m in (edit.get("marks") or [])[:500]:
        if not isinstance(m, dict) or m.get("kind") not in KINDS:
            continue
        pts = [p for p in map(_point, (m.get("points") or [])[:5000]) if p is not None]
        need = 1 if m["kind"] == "text" else 2
        if len(pts) < need:
            continue
        color = str(m.get("color") or "#e02020")
        mark = {"kind": m["kind"], "points": pts,
                "color": color if _COLOR.match(color) else "#e02020",
                "width": _num(m.get("width"), 0.001, 0.05, 0.006)}
        if m["kind"] == "text":
            text = str(m.get("text") or "").strip()[:500]
            if not text:
                continue
            mark["text"] = text
            mark["size"] = _num(m.get("size"), 0.01, 0.3, 0.05)
        out["marks"].append(mark)
    crop = edit.get("crop")
    if isinstance(crop, (list, tuple)) and len(crop) == 4:
        x0, y0, x1, y1 = (_num(v, 0.0, 1.0, d) for v, d in zip(crop, (0, 0, 1, 1),
                                                                 strict=True))
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        if x1 - x0 >= 0.01 and y1 - y0 >= 0.01 and (x0, y0, x1, y1) != (0, 0, 1, 1):
            out["crop"] = [x0, y0, x1, y1]
    return out


def is_empty(edit):
    """Nothing done: the picture goes as it was."""
    e = normal(edit)
    return not e["rotate"] and e["brightness"] == 1 and e["contrast"] == 1 and \
        not e["marks"] and e["crop"] is None


def _font(px):
    from PIL import ImageFont
    for name in ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf", "LiberationSans-Bold.ttf",
                 "Arial.ttf", "NotoSans-Regular.ttf"):
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    try:
        return ImageFont.load_default(px)
    except TypeError:  # Pillow before 10.1: one size only
        return ImageFont.load_default()


def _draw(img, marks):
    from PIL import ImageDraw
    w, h = img.size
    side = max(w, h)
    draw = ImageDraw.Draw(img)
    for m in marks:
        pts = [(x * w, y * h) for x, y in m["points"]]
        width = max(1, round(m["width"] * side))
        color = m["color"]
        if m["kind"] in ("rect", "ellipse"):
            (x0, y0), (x1, y1) = pts[0], pts[-1]
            box = [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]
            (draw.rectangle if m["kind"] == "rect" else draw.ellipse)(
                box, outline=color, width=width)
        elif m["kind"] in ("line", "arrow"):
            a, b = pts[0], pts[-1]
            draw.line([a, b], fill=color, width=width)
            if m["kind"] == "arrow":
                ang = math.atan2(b[1] - a[1], b[0] - a[0])
                head = max(width * 4, side * 0.02)
                for turn in (math.pi * 5 / 6, -math.pi * 5 / 6):
                    draw.line([b, (b[0] + head * math.cos(ang + turn),
                                   b[1] + head * math.sin(ang + turn))],
                              fill=color, width=width)
        elif m["kind"] == "pen":
            draw.line(pts, fill=color, width=width, joint="curve")
        elif m["kind"] == "text":
            font = _font(max(8, round(m["size"] * side)))
            # outlined: readable on any picture
            draw.text(pts[0], m["text"], fill=color, font=font,
                      stroke_width=max(1, round(m["size"] * side / 15)),
                      stroke_fill="#000000" if color.lower() != "#000000" else "#ffffff")
    return img


def render(img, edit):
    """A Pillow picture with the edit done (a new one)."""
    from PIL import ImageEnhance, ImageOps
    e = normal(edit)
    img = ImageOps.exif_transpose(img)  # standing as it was held, as fit_media does
    img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
    if e["rotate"]:
        img = img.rotate(-e["rotate"], expand=True)
    if e["brightness"] != 1:
        img = ImageEnhance.Brightness(img).enhance(e["brightness"])
    if e["contrast"] != 1:
        img = ImageEnhance.Contrast(img).enhance(e["contrast"])
    if e["marks"]:
        img = _draw(img, e["marks"])
    if e["crop"]:
        w, h = img.size
        x0, y0, x1, y1 = e["crop"]
        img = img.crop((round(x0 * w), round(y0 * h), round(x1 * w), round(y1 * h)))
    return img


def apply(path, edit, folder):
    """The picture at `path` with `edit` done, as a new file in `folder` → its path;
    `path` itself when nothing was done (or it can't be read)."""
    if is_empty(edit):
        return str(path)
    from PIL import Image
    try:
        with Image.open(path) as src:
            src.load()
            img = render(src, edit)
    except (OSError, ValueError):
        return str(path)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    keep_png = str(path).lower().endswith((".png", ".bmp")) or img.mode == "RGBA"
    import hashlib
    import json
    tag = hashlib.sha1((str(path) + json.dumps(normal(edit), sort_keys=True))
                       .encode()).hexdigest()[:12]
    out = folder / f"{Path(path).stem}-edited-{tag}{'.png' if keep_png else '.jpg'}"
    if keep_png:
        img.save(out, "PNG")
    else:
        img.convert("RGB").save(out, "JPEG", quality=92)
    return str(out)


def preview(path, edit, max_side=1024):
    """The edited picture, small, as PNG bytes — for an editor that can't draw it itself
    (the page, the phone) or to check one; None when it can't be read."""
    import io

    from PIL import Image
    try:
        with Image.open(path) as src:
            src.load()
            img = render(src, edit)
    except (OSError, ValueError):
        return None
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
