"""The Turbo Vision-like interface: `fedtail --ui tv`, or ui.frontend = "tv".

The terminal interface (frontends/tui) with Borland's look of the nineties: a menu bar,
windows in double frames side by side on a grey desk, a status line with the keys. The
same lanes, threads, keys and command line — it is the same app (app.py says how)."""

import logging

log = logging.getLogger(__name__)


def run(core, instance, argv):
    from ..tui import pictures, relaunch, run_app
    pictures.prepare(pictures.mode(core.cfg))
    log.info("pictures in the lane: %s", pictures.how(pictures.mode(core.cfg)))
    from .app import TvApp
    app = TvApp(core, instance)
    try:
        run_app(app, core.cfg)
        code = app.return_code or 0
    finally:
        core.shutdown()
    name = getattr(app, "relaunch", None)
    if name:
        relaunch(name, instance, ui="tv")
    return code
