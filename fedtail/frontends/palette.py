"""A theme's colours worked out without a toolkit: "auto" from a desktop palette, the
colours that follow or tint others, mixing and contrast.

frontends/qt/theme.py does the same with QColor today; this module is the shared
version the GTK frontend is built on (docs/en/dev/gtk.md, stage 0), and a test checks the
two agree wherever PySide6 is installed. Colour arithmetic copies QColor's: lightness
is HSL's, lighter()/darker() scale HSV's value and take saturation off when the value
runs past the top, so a theme looks the same on both toolkits.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from ..i18n import months


@dataclass(frozen=True)
class Color:
    """An sRGB colour, 0–255 a channel, alpha 255 = opaque."""
    r: int
    g: int
    b: int
    a: int = 255

    # ---- reading ----------------------------------------------------------------
    @classmethod
    def parse(cls, text):
        """'#rgb', '#rrggbb', '#rrggbbaa' (alpha last, as CSS) or 'rgba(r,g,b,a)' (alpha
        0–1, or 0–255 when above 1). ValueError for anything else."""
        s = (text or "").strip()
        if s.startswith("rgb"):
            nums = [float(x.strip().rstrip("%")) for x in s[s.index("(") + 1:s.rindex(")")]
                    .split(",")]
            a = 255
            if len(nums) > 3:
                a = round(nums[3] * 255) if nums[3] <= 1 else round(nums[3])
            return cls(int(nums[0]), int(nums[1]), int(nums[2]), a)
        if s.startswith("#"):
            h = s[1:]
            if len(h) == 3:
                h = "".join(c * 2 for c in h)
            if len(h) in (6, 8):
                v = [int(h[i:i + 2], 16) for i in range(0, len(h), 2)]
                return cls(*v)
        raise ValueError(f"not a colour: {text!r}")

    # ---- writing ----------------------------------------------------------------
    def name(self):
        """'#rrggbb' (alpha left out, as QColor.name())."""
        return f"#{self.r:02x}{self.g:02x}{self.b:02x}"

    def css(self):
        """For a stylesheet: '#rrggbb', or rgba() when not opaque."""
        if self.a < 255:
            return f"rgba({self.r},{self.g},{self.b},{self.a / 255:.3g})"
        return self.name()

    def with_alpha(self, a):
        return Color(self.r, self.g, self.b, max(0, min(255, round(a))))

    # ---- QColor's arithmetic ----------------------------------------------------
    def lightness(self):
        """HSL lightness, 0–255."""
        return (max(self.r, self.g, self.b) + min(self.r, self.g, self.b) + 1) // 2  # as Qt

    def _hsv(self):
        mx, mn = max(self.r, self.g, self.b), min(self.r, self.g, self.b)
        v = mx / 255
        s = 0.0 if mx == 0 else (mx - mn) / mx
        if mx == mn:
            h = 0.0
        elif mx == self.r:
            h = ((self.g - self.b) / (mx - mn)) % 6
        elif mx == self.g:
            h = (self.b - self.r) / (mx - mn) + 2
        else:
            h = (self.r - self.g) / (mx - mn) + 4
        return h * 60, s, v

    @classmethod
    def _from_hsv(cls, h, s, v, a=255):
        c = v * s
        x = c * (1 - abs((h / 60) % 2 - 1))
        m = v - c
        i = int(h // 60) % 6
        r, g, b = [(c, x, 0), (x, c, 0), (0, c, x), (0, x, c), (x, 0, c), (c, 0, x)][i]
        return cls(round((r + m) * 255), round((g + m) * 255), round((b + m) * 255), a)

    def lighter(self, factor=150):
        if factor <= 0:
            return self
        if factor < 100:
            return self.darker(10000 / factor)
        h, s, v = self._hsv()
        v = v * factor / 100
        if v > 1:
            s = max(0.0, s - (v - 1))
            v = 1.0
        return Color._from_hsv(h, s, v, self.a)

    def darker(self, factor=200):
        if factor <= 0:
            return self
        if factor < 100:
            return self.lighter(10000 / factor)
        h, s, v = self._hsv()
        return Color._from_hsv(h, s, v * 100 / factor, self.a)


GREY = Color(0x88, 0x88, 0x88)


def mix(a, b, t):
    """a moved towards b by t (0 = a, 1 = b); opaque."""
    return Color(round(a.r * (1 - t) + b.r * t), round(a.g * (1 - t) + b.g * t),
                 round(a.b * (1 - t) + b.b * t))


FRESH_ALPHA = 42  # of 255: how strongly a thread's new comment is tinted


def fresh(colors):
    """A thread's comment new as it opened (threads.highlight_new): the tint of its card,
    from resolved colours ({key: Color}). The theme's own "card_fresh" if it names one;
    else its colour of the unread — unless that is no colour of its own (the same as a
    plain card's border, as Point has it, or near the card itself): then the accent. Point
    drew a grey a sixth strong on white, and nobody saw the new comments (26.11)."""
    if "card_fresh" in colors:
        return colors["card_fresh"]
    unread, card = colors.get("card_border_unread"), colors.get("card")
    border = colors.get("card_border")

    def apart(a, b):
        return max(abs(a.r - b.r), abs(a.g - b.g), abs(a.b - b.b))
    if unread is None or (border is not None and apart(unread, border) < 24) or \
            (card is not None and apart(unread, card) < 64):
        unread = colors.get("accent") or colors.get("link") or unread or GREY
    return unread.with_alpha(FRESH_ALPHA)


def luminance(c):
    """WCAG's relative luminance, 0 (black) – 1 (white)."""
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c.r) + 0.7152 * ch(c.g) + 0.0722 * ch(c.b)


def contrast(a, b):
    """WCAG's contrast ratio of two colours, 1 – 21."""
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# a field's frame against the field and what it stands on: WCAG 1.4.11's 3:1 for the
# edge of a control. 29.11: Point's fields drawn 2.75:1 (and 2:1 smeared at 125 %)
# on its white cards read as switched off, the spin boxes (Breeze's own 1.35:1) worst
FIELD_FRAME = 3.0
# what a field may stand on: a theme's surfaces, the far ends of their gradients too
# (13.12, MRA blue: the input line on the bar's gradient, framed 2.4:1 at its foot)
FIELD_GROUNDS = ("field", "view", "card", "window", "panel", "sidebar", "header",
                 "window_end", "header_end", "view_end")


def _apart_enough(start, towards, t, grounds):
    """start moved towards `towards` from t on, by 0.05, till it stands FIELD_FRAME
    apart from every ground (or reaches it)."""
    while True:
        c = mix(start, towards, t)
        if t >= 1 or all(contrast(c, g) >= FIELD_FRAME for g in grounds):
            return c
        t = min(1.0, t + 0.05)


def field_frame(colors):
    """A field's frame for "auto": the field's colour moved towards the text, from
    0.45 on, till it stands FIELD_FRAME apart from the field and from every surface a
    field is put on (colors: resolved {key: Color})."""
    fill, text = colors.get("field") or colors.get("view"), colors.get("text")
    if fill is None or text is None:
        return GREY
    return _apart_enough(fill, text, 0.45, [colors[k] for k in FIELD_GROUNDS if k in colors])


def field_focus(colors):
    """The frame of the field being typed in, for "auto": the accent — moved towards
    the text where it is too pale to stand FIELD_FRAME apart (bnw's, psi's, mra's: the
    field took the focus and its frame faded)."""
    accent = colors.get("accent") or colors.get("link")
    text = colors.get("text")
    if accent is None or text is None:
        return accent or GREY
    return _apart_enough(accent, text, 0.0,
                         [colors[k] for k in FIELD_GROUNDS if k in colors])


def frame_px(scale):
    """A field's frame width in the toolkit's pixels at this screen scale: 1, or 2 at a
    fractional scale (125 %, 150 %) — a line of one there falls between two device
    pixels and comes out half as dark (29.11, KDE at 125 %: 2.75:1 drawn as 2:1)."""
    try:
        scale = float(scale or 1)
    except (TypeError, ValueError):
        return 1
    return 1 if abs(scale - round(scale)) < 0.01 else 2


def field_off(colors):
    """A switched-off field's background: the theme's quiet colour — unless that is
    the field's own (Contrast, Terminal: a field off looked on): then the field moved a
    step towards the text."""
    fill, text = colors.get("field") or colors.get("view"), colors.get("text")
    quiet = colors.get("quiet")
    if quiet is not None and fill is not None and \
            max(abs(quiet.r - fill.r), abs(quiet.g - fill.g), abs(quiet.b - fill.b)) >= 12:
        return quiet
    if fill is None or text is None:
        return quiet or GREY
    return mix(fill, text, 0.15)


def readable_on(bg):
    """Black or white, whichever reads better on bg."""
    lum = 0.2126 * bg.r / 255 + 0.7152 * bg.g / 255 + 0.0722 * bg.b / 255
    return Color(0x11, 0x11, 0x11) if lum > 0.45 else Color(0xff, 0xff, 0xff)


@dataclass(frozen=True)
class Desktop:
    """What a toolkit can say about the desktop's colours: Qt has the whole QPalette,
    GTK 4 has light/dark and maybe an accent (see gtk/theme.py)."""
    base: Color        # behind text you read (QPalette.Base)
    window: Color      # around it (QPalette.Window)
    text: Color
    highlight: Color   # the selection / accent
    link: Color


def auto_colors(d):
    """Every 'auto' colour, derived from the desktop palette (works light and dark)."""
    base, win, text, hl, link = d.base, d.window, d.text, d.highlight, d.link
    dark = base.lightness() < 128
    green = Color(0x3c, 0x9a, 0x3c)
    accent = hl.darker(135) if dark else hl.darker(145)
    sidebar = win.lighter(112) if dark else win.darker(104)
    return {
        "window": win,
        "sidebar": sidebar,
        "sidebar_border": mix(win, text, 0.15),
        # dark: a step towards the text from the sidebar — base.lighter() of a near-black
        # base came out the sidebar's own colour, and the chosen lane didn't show
        "selected": mix(sidebar, text, 0.14) if dark else base,
        "selected_text": text,
        "view": base,
        "header_border": mix(base, text, 0.12),
        "card": base.lighter(115) if dark else base,
        "card_border": mix(base, text, 0.13),
        "card_border_unread": mix(base, hl, 0.45),
        "text": text,
        "muted": mix(text, base, 0.36),
        "link": link,
        "accent": accent,
        "on_accent": readable_on(accent),
        "quiet": mix(base, text, 0.18),
        "on_quiet": text,
        "new_pill": mix(base, hl, 0.16),
        "on_new_pill": hl.lighter(150) if dark else hl.darker(170),
        "ctx": mix(base, text, 0.05),
        "ctx_bar": mix(base, text, 0.35),
        "focus": mix(base, hl, 0.12),
        "focus_border": mix(base, hl, 0.5),
        "myreply": mix(base, green, 0.12),
        "on_myreply": mix(text, green, 0.55) if not dark else green.lighter(150),
        "separator": accent,
        "rail": mix(base, text, 0.22),
        "button": base,
        "button_border": mix(base, text, 0.22),
        "dot": hl,
    }


# colours that, left at "auto", copy another one of the same theme (not the desktop):
# a theme with its own text colour gets it in the sidebar too
FOLLOWS = {"sidebar_text": "text", "sidebar_muted": "muted", "panel": "window",
           "primary": "accent", "on_primary": "on_accent", "name": "text",
           "header_bar": "accent", "chat_me": "link", "chat_them": "hot",
           "view_end": "view", "tab_mark": "accent", "window_end": "window",
           "button_end": "button", "header_end": "header", "field": "view"}
# "auto" mixed from two colours of the same theme: (from, towards, how far)
TINTS = {"header": ("view", "accent", 0.16)}
# "auto" worked out from the others once they are known: a field's frame plainly there
# in every theme (29.10: the sync's fields framed as pale as a card read as switched
# off; 29.11: 3:1 against what it stands on — field_frame)
DERIVED = {"field_border": field_frame, "field_off": field_off, "field_focus": field_focus}
# "auto": black or white, whichever reads on that colour of the same theme
READABLE = {"on_direct": "direct"}
# "auto" by how dark the theme's own posts' background is: (on light, on dark) — the
# violet of a private message (shape.direct), Fedilab's, fit for the theme, not the desktop
BY_VIEW = {"direct": (Color(0x7e, 0x4c, 0xc9), Color(0xb3, 0x8c, 0xf5))}


def resolve(colors, desktop):
    """A theme's [colors] table (key → "auto" | colour text) as {key: Color}."""
    auto = auto_colors(desktop)
    out, follow = {}, []
    for key, val in colors.items():
        val = val.strip()
        if val == "auto" and (key in FOLLOWS or key in TINTS or key in READABLE
                               or key in BY_VIEW or key in DERIVED):
            follow.append(key)
        elif val == "auto":
            out[key] = auto.get(key, GREY)
        else:
            out[key] = Color.parse(val)
    for key in follow:  # "auto" here means "the same as the colour it stands for"
        if key in FOLLOWS and FOLLOWS[key] in out:
            out[key] = out[FOLLOWS[key]]
    for key in follow:  # …or a mix of two of them, once the plain ones are known
        if key in TINTS:
            a, b, t = TINTS[key]
            out[key] = mix(out[a], out[b], t)
    for key in follow:  # following a mixed one (header_end → header): now it's known
        if key in FOLLOWS and key not in out:
            out[key] = out[FOLLOWS[key]]
    for key in follow:  # light or dark, as the theme's posts are
        if key in BY_VIEW and "view" in out:
            out[key] = BY_VIEW[key][out["view"].lightness() < 128]
    for key in follow:  # the words on a colour: black or white
        if key in READABLE and READABLE[key] in out:
            out[key] = readable_on(out[READABLE[key]])
    for key in follow:  # worked out from all the rest (a field's frame)
        if key in DERIVED:
            out[key] = DERIVED[key](out)
    return out


def word(words, key, text, **kw):
    """A theme's [words] template filled in (Theme.word in qt/theme.py)."""
    if words.get("lowercase"):
        text = text.lower()
    return words[key].format(text=text, **kw)


def date(words, when, fmt=None):
    """A time as the theme writes it (words.date, or fmt): an aware datetime or ISO
    text. Placeholders: {day} {mon} {time} (the year, for another year) {dd} {mm} {yyyy}
    {yy} {clock} (HH:MM) {secs} (HH:MM:SS)."""
    if isinstance(when, datetime):
        dt = when.astimezone()
    else:
        try:
            dt = datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone()
        except (ValueError, AttributeError):
            return ""
    now = datetime.now(UTC).astimezone()
    time = f"{dt:%H:%M}" if dt.year == now.year else str(dt.year)
    return (fmt or words["date"]).format(
        day=dt.day, mon=months()[dt.month - 1], dd=f"{dt.day:02d}", mm=f"{dt.month:02d}",
        yyyy=dt.year, yy=f"{dt:%y}", time=time, clock=f"{dt:%H:%M}", secs=f"{dt:%H:%M:%S}")
