"""The terminal's dialogs dressed as Turbo Vision's: a "sure?", a line to type, a choice
and the ≡ / ⋯ menus in a grey box with a double frame and a shadow, nothing dimmed
around it, and buttons with their own shadows ([ Yes ] [ No ], [ OK ] [ Cancel ]).

A button only does what the dialog's key does (y, n, Enter, Esc): the dialogs are the
terminal's (frontends/tui/screens.py), composed as they are and then wrapped here."""

from textual.containers import Horizontal

from ...i18n import _
from .chrome import Slot, TvButton

CSS = """
.tv-dialog-screen { background: $background 0%; }
/* the terminal's own rules size "ConfirmScreen > Vertical": the slot is one too */
.tv-dialog-screen > Slot { border: none; padding: 0; width: auto; height: auto;
                           max-height: 100%; background: $background 0%; }
.tv-dialog-box { background: $tv-dialog; color: $tv-dialog-text; border: double $tv-frame;
                 border-title-color: $tv-frame; border-title-style: bold;
                 padding: 0 1; height: auto; max-height: 90vh; }
.tv-dialog-box ListView { background: $tv-dialog; }
.tv-dialog-box ListView > ListItem { background: $tv-dialog; color: $tv-dialog-text; }
.tv-dialog-box ListView:focus > ListItem.-highlight { background: $tv-menu-choice;
                                                      color: $tv-menu-choice-text; }
.tv-dialog-box Input { background: $tv-input; color: $tv-input-text; border: none;
                       height: 1; margin: 1 0; }
.tv-dialog-box #menu-title, .tv-dialog-box #choose-title { display: none; }
.tv-buttons { height: 2; width: auto; margin: 1 0 0 0; }
"""

# the width each dialog had, now its box's: the screens' own CSS sized their box by a
# selector (ConfirmScreen > Vertical) that the wrapping no longer matches
WIDTH = {"ConfirmScreen": 70, "AskScreen": 76, "ChooseScreen": 64, "MenuScreen": 64}


def buttons(screen):
    """The dialog's buttons: [(label, what it does)] — its keys' doing, nothing else."""
    kind = type(screen).__name__
    if kind == "ConfirmScreen":
        return [(_("yes_short"), lambda: screen.action_answer(True)),
                (_("no_short"), lambda: screen.action_answer(False))]
    if kind == "AskScreen":
        return [("OK", lambda: screen.query_one("#ask").action_submit()),
                (_("cancel"), screen.action_cancel)]
    if kind == "ChooseScreen":
        return [(_("cancel"), screen.action_cancel)]
    return []


def title_of(screen):
    for name in ("q_title", "m_title", "c_title"):
        title = getattr(screen, name, "")
        if title:
            return title
    return ""


def dress(screen):
    """Wrap a dialog of the terminal: its box framed and shadowed, buttons under it.
    Screens it doesn't know are left as they are."""
    kind = type(screen).__name__
    if kind not in WIDTH or getattr(screen, "_tv_framed", False):
        return
    from textual._compose import compose as run_compose
    own = screen.compose

    def dressed():
        screen.compose = own
        try:
            kids = run_compose(screen)
        finally:
            screen.compose = dressed
        if len(kids) != 1:  # not the one box this module knows: as it was
            yield from kids
            return
        box = kids[0]
        box.add_class("tv-dialog-box")
        box.styles.width = WIDTH[kind]
        title = title_of(screen)
        if title and kind in ("MenuScreen", "ChooseScreen"):
            box.border_title = title  # its own title line is hidden: in the frame instead
        row = [TvButton(label, then) for label, then in buttons(screen)]
        if row:
            box.compose_add_child(Horizontal(*row, classes="tv-buttons"))
        yield Slot(box, over=True)
    screen.compose = dressed
    screen._tv_framed = True
    screen.add_class("tv-dialog-screen")
