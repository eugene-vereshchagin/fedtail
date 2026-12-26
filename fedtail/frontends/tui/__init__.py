"""Terminal interface (Textual): `fedtail --ui tui`, or ui.frontend = "tui".

Over ssh, in a console without a desktop: the same lanes, threads, read marks and
command line as the window, in text."""


import logging
import os
import sys

log = logging.getLogger(__name__)


# tui.mouse = "clicks": the terminal is asked for clicks and the wheel (1000, with drags:
# 1002) but not for every move of the mouse (1003, Textual's any-event tracking) — a
# tester's urxvt and xterm scrolled and did things of their own as the mouse went over
# fedtail (100, 0.25), which nothing here could reproduce; this way the moves don't come.
CLICKS_ONLY = "\x1b[?1003l\x1b[?1002h"


def no_commands():
    """Every text drawn goes without the terminal's control characters: Rich and Textual
    take out five of them, an escape in a post's or a name's words reached the terminal.
    (Their own tables, one place for every widget; tests watch that they are there.)"""
    import rich.control
    libs = [rich.control]
    try:
        import textual.content
        libs.append(textual.content)
    except ImportError:  # an older Textual (pyproject: from 0.86) draws with Rich alone
        pass

    from ...model.text import _NOT_PRINTED
    for lib in libs:
        table = getattr(lib, "_CONTROL_STRIP_TRANSLATE", None)
        if isinstance(table, dict):
            table.update(_NOT_PRINTED)
        else:
            log.warning("%s: control characters can't be taken out", lib.__name__)


def mouse_mode(cfg):
    """tui.mouse: "all", "clicks" or "off"."""
    mode = ((cfg or {}).get("tui") or {}).get("mouse", "all")
    return mode if mode in ("all", "clicks", "off") else "all"


def clicks_only(driver_class):
    """A Textual driver that asks the terminal for clicks and the wheel, not moves."""
    class ClicksOnly(driver_class):
        def _enable_mouse_support(self):
            super()._enable_mouse_support()
            if getattr(self, "_mouse", True):
                self.write(CLICKS_ONLY)
                self.flush()
    ClicksOnly.__name__ = "ClicksOnly" + driver_class.__name__
    return ClicksOnly


def run_app(app, cfg):
    """The app run with tui.mouse: the terminal's mouse as the profile wants it."""
    mode = mouse_mode(cfg)
    if mode == "clicks":
        app.driver_class = clicks_only(app.driver_class)
    log.info("tui: mouse %s", mode)
    app.run(mouse=mode != "off")


def run(core, instance, argv):
    from . import pictures
    # textual-image asks the terminal what it can show: only before Textual takes it
    pictures.prepare(pictures.mode(core.cfg))
    log.info("pictures in the lane: %s", pictures.how(pictures.mode(core.cfg)))
    from .app import FedtailApp
    app = FedtailApp(core, instance)
    try:
        run_app(app, core.cfg)
        code = app.return_code or 0
    finally:
        core.shutdown()
    name = getattr(app, "relaunch", None)
    if name:
        relaunch(name, instance)
    return code


def relaunch(name, instance=None, ui="tui"):
    """Another account (Accounts → Open, a login done, a logout): fedtail started anew
    with that profile, in this same terminal — the process replaced, not a second one
    beside it. A whole new start rather than a core swapped in place: every screen,
    picture worker and notifier of the terminal is the old account's, and a start is
    what makes them all right (as a window opens the other profile in a window of its
    own). The terminal is the user's again by now (Textual has given it back)."""
    from ...core import profiles
    argv, cwd = profiles.command(name)
    argv = argv + ["--ui", ui] + list(profiles.RUN_FLAGS)
    if instance is not None:
        instance.close()  # this profile's lock: free before the process is replaced
    log.info("tui: switching to profile %s: %s", name, argv)
    sys.stdout.flush()
    sys.stderr.flush()
    if cwd:
        os.chdir(cwd)
    os.execve(argv[0], argv, profiles.start_env())  # (not this profile's own proxy)
