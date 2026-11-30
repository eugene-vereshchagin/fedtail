"""fedtail's own Textual themes, for the terminal (tui.theme) and the Turbo Vision-like
interface (tv.theme): "turbo" — Borland's Turbo Vision, blue windows on a grey desk,
cyan choices; "amiga" — AmigaOS / AROS, grey windows, a blue-grey choice, black text.

Textual's colours ($background, $primary…) make the terminal's own widgets look the part;
the tv-* variables are the Turbo Vision interface's chrome (the desk, a window's frame and
title, the menu bar, the status line, the shadow) — frontends/tv/chrome.py draws with
them. Every theme, Textual's own included, gets CHROME as the defaults of those."""

from textual.theme import Theme

# the 16 colours of a VGA text screen, as Turbo Vision drew with them
BLACK, BLUE, GREEN, CYAN = "#000000", "#0000aa", "#00aa00", "#00aaaa"
RED, GREY, DARK, YELLOW, WHITE = "#aa0000", "#aaaaaa", "#555555", "#ffff55", "#ffffff"

# the chrome of the tv interface, as the "turbo" theme has it
CHROME = {
    "tv-desk": GREY, "tv-desk-pattern": BLUE,   # the desk: ░ in this colour on that
    "tv-window": BLUE, "tv-text": YELLOW,       # a window's inside and its text
    "tv-frame": WHITE, "tv-frame-idle": GREY,   # the active window's frame, the others'
    "tv-title": WHITE,                          # a window's title in its frame
    "tv-choice": CYAN, "tv-choice-text": BLACK,  # the row under the cursor
    "tv-menu": GREY, "tv-menu-text": BLACK,     # the menu bar, the status line, a menu
    "tv-menu-choice": GREEN, "tv-menu-choice-text": BLACK,
    "tv-hotkey": RED,                           # a menu's letter, a key in the status line
    "tv-shadow": BLACK,
    "tv-header": GREY, "tv-header-text": BLACK,  # the line under a window's title
    "tv-input": CYAN, "tv-input-text": BLACK,   # a line to type in
    "tv-hotkey-style": "",                      # "underline": the letter underlined too
    "tv-dialog": GREY, "tv-dialog-text": BLACK,  # a dialog's inside
    "tv-button": GREEN, "tv-button-text": BLACK,
}

AMIGA = {"grey": "#999999", "light": "#a3a3a3", "white": "#eeeeee", "blue": "#6688bb",
         "dark": "#51517f"}

TURBO = Theme(
    name="turbo", dark=True,
    primary=CYAN, secondary=GREEN, accent=YELLOW, warning=YELLOW, error=RED, success=GREEN,
    foreground=YELLOW, background=BLUE, surface=BLUE, panel=GREY, boost="#0000cc",
    variables={**CHROME,
               "block-cursor-background": CYAN, "block-cursor-foreground": BLACK,
               "block-cursor-blurred-background": DARK,
               "footer-background": GREY, "footer-foreground": BLACK,
               "footer-key-foreground": RED, "footer-description-foreground": BLACK,
               "footer-key-background": GREY, "footer-description-background": GREY,
               "footer-item-background": GREY,
               "scrollbar": BLUE, "scrollbar-background": CYAN, "scrollbar-hover": "#0000cc",
               "scrollbar-active": "#0000cc", "scrollbar-background-hover": CYAN,
               "scrollbar-background-active": CYAN, "scrollbar-corner-color": CYAN,
               "input-selection-background": f"{CYAN} 60%"},
)

AMIGA_THEME = Theme(
    name="amiga", dark=False,
    primary=AMIGA["blue"], secondary=AMIGA["dark"], accent=AMIGA["blue"],
    warning="#bb8800", error="#aa0000", success="#227722",
    foreground=BLACK, background=AMIGA["grey"], surface=AMIGA["grey"],
    panel=AMIGA["light"], boost=AMIGA["light"],
    variables={**CHROME,
               "tv-desk": AMIGA["blue"], "tv-desk-pattern": "#5577aa",
               "tv-window": AMIGA["grey"], "tv-text": BLACK,
               "tv-frame": AMIGA["white"], "tv-frame-idle": AMIGA["light"],
               "tv-title": BLACK,
               "tv-choice": AMIGA["blue"], "tv-choice-text": WHITE,
               "tv-menu": AMIGA["white"], "tv-menu-text": BLACK,
               "tv-menu-choice": AMIGA["blue"], "tv-menu-choice-text": WHITE,
               "tv-hotkey": BLACK, "tv-hotkey-style": "underline",
               "tv-shadow": AMIGA["dark"],
               "tv-header": AMIGA["light"], "tv-header-text": BLACK,
               "tv-input": AMIGA["white"], "tv-input-text": BLACK,
               "tv-dialog": AMIGA["grey"], "tv-dialog-text": BLACK,
               "tv-button": AMIGA["light"], "tv-button-text": BLACK,
               "block-cursor-background": AMIGA["blue"], "block-cursor-foreground": WHITE,
               "block-cursor-blurred-background": AMIGA["light"],
               "footer-background": AMIGA["white"], "footer-foreground": BLACK,
               "footer-key-foreground": AMIGA["blue"],
               "footer-description-foreground": BLACK,
               "footer-key-background": AMIGA["white"],
               "footer-description-background": AMIGA["white"],
               "footer-item-background": AMIGA["white"],
               "scrollbar": AMIGA["dark"], "scrollbar-background": AMIGA["light"],
               "scrollbar-hover": AMIGA["blue"], "scrollbar-active": AMIGA["blue"],
               "scrollbar-background-hover": AMIGA["light"],
               "scrollbar-background-active": AMIGA["light"],
               "scrollbar-corner-color": AMIGA["light"],
               "input-selection-background": f"{AMIGA['blue']} 60%"},
)

THEMES = (TURBO, AMIGA_THEME)
NAMES = tuple(t.name for t in THEMES)


def register(app):
    """Make "turbo" and "amiga" known to a Textual app (before its theme is set)."""
    for theme in THEMES:
        app.register_theme(theme)
