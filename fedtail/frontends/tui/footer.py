"""The line of key hints at the foot of the terminal's screens (Textual's Footer; tv calls
it its status line), as tui.key_hints says. Every screen asks here, so one switch serves
them all and no screen composes a Footer of its own:

    yield from footer(cfg)         # the Footer, or nothing
"""

from textual.widgets import Footer

from ..common import chrome


def footer(cfg):
    """The Footer when tui.key_hints is on, else nothing (to `yield from`). Textual's
    command-palette hint lives in the Footer, so it goes with it."""
    if chrome.key_hints_on(cfg):
        yield Footer()
