"""fedtail entry point:  python3 -m fedtail [--profile NAME] …"""

import argparse
import logging
import os
import sys

if not __package__:
    # started as `python3 fedtail` (the folder) instead of `python3 -m fedtail`
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from fedtail.__main__ import main

    sys.exit(main())

from . import deps, i18n  # noqa: E402  (the standard library only: before the rest)

if "--check" in sys.argv[1:] or not deps.at_start(None, quiet=True):
    # `fedtail --check`, or a must-have (requests…) missing: said in words, with the
    # command that installs it — never a traceback from the imports below
    i18n.setup("auto")
    if "--check" in sys.argv[1:]:
        sys.exit(deps.report())
    deps.at_start(None)
    sys.exit(3)

from . import frontends, version  # noqa: E402
from .core import config, config_update, looks, paths  # noqa: E402
from .core.app import Core  # noqa: E402
from .core.instance import SingleInstance  # noqa: E402
from .frontends import cli  # noqa: E402


def for_this_run(args, cfg):
    """--ui / --layout / --theme: this run only, the config file stays as it is. An error to
    say, or None."""
    from .core import profiles
    profiles.RUN_FLAGS[:] = []
    if getattr(args, "ui", None):  # an account switched to opens in the same window kind
        profiles.RUN_FLAGS += ["--ui", args.ui]
    if getattr(args, "layout", None):
        cfg["ui"]["layout"] = "single" if args.layout == "columns" else args.layout
        if args.layout == "columns":  # the single window with its lanes side by side
            cfg["ui"]["open_columns"] = True
        profiles.RUN_FLAGS += ["--layout", args.layout]
    if getattr(args, "theme", None):
        from .frontends import themefile
        have = themefile.available()
        if args.theme not in have:
            return f"no theme {args.theme!r}; there are: {', '.join(have)}"
        cfg["ui"]["theme"] = args.theme
        profiles.RUN_FLAGS += ["--theme", args.theme]
    return None


def parse_args(argv):
    p = argparse.ArgumentParser(
        prog="fedtail",
        description="Desktop fediverse client. One profile = one account = one window.")
    p.add_argument("-p", "--profile",
                   help="profile name (default: the main one, marked * in --profiles)")
    p.add_argument("-c", "--config", help="config file (overrides the profile's one)")
    p.add_argument("-d", "--data", help="data directory (overrides the profile's one)")
    p.add_argument("--ui", choices=sorted(frontends.FRONTENDS), help="frontend to use")
    p.add_argument("--layout", choices=("single", "columns", "split"),
                   help="the window's layout for this run (ui.layout): one window (columns — "
                        "it with its lanes side by side, ui.open_columns), or a roster "
                        "window and a messages window (split)")
    p.add_argument("--theme", metavar="NAME",
                   help="the theme for this run (ui.theme), the config untouched")
    p.add_argument("--theme-export", nargs=2, metavar=("NAME", "FILE"),
                   help="a theme (yours or a built-in one) into a zip, with the manual on "
                        "changing, renaming and bringing it back — and exit")
    p.add_argument("--theme-import", metavar="FILE",
                   help="a theme from a zip into the themes folder — and exit")
    p.add_argument("--replace", action="store_true",
                   help="with --theme-import: over a theme of the same name")
    p.add_argument("--update-config", action="store_true",
                   help="add options your config doesn't mention yet (with explanations; "
                        "a .bak copy is kept) and exit")
    p.add_argument("--rebuild-config", action="store_true",
                   help="write your config anew, in the chapters of this version, with your "
                        "values in place (your own comments are dropped; a .bak copy is "
                        "kept) and exit")
    p.add_argument("--lanes-to-config", action="store_true",
                   help="write the chosen set's lanes (lanes.preset) into your config as "
                        "[[lanes.custom]], to read and change there (a .bak copy is kept), "
                        "and exit")
    p.add_argument("--look", nargs="?", const="", choices=("",) + looks.NAMES,
                   metavar="NAME",
                   help="a look (full, standard, minimal) written into your config as the ordinary "
                        "keys it stands for (what each controls: the settings window; a "
                        ".bak copy is kept) and exit; without NAME: which look the config "
                        "makes now, and the looks there are")
    p.add_argument("--backup", nargs="?", const="", metavar="DIR",
                   help="back up your lists from the server (follows, followers, mutes, "
                        "blocks, bookmarks, lists, tags, filters) into a dated folder of DIR "
                        "(backup.dir; without DIR: the config's) and exit")
    p.add_argument("--explain-lane", metavar="NAME",
                   help="a lane of rules: its warnings, its sources and, for the newest "
                        "stored posts, whether it takes each and by which condition — "
                        "and exit")
    p.add_argument("--keys", action="store_true",
                   help="which key does what, as your config says ([keys]), and the "
                        "terminal's and the web page's own keys by the names tui.keys and "
                        "web.keys take — and exit")
    p.add_argument("--profiles", action="store_true",
                   help="list the profiles (accounts) there are and exit")
    p.add_argument("--install-desktop", action="store_true",
                   help="add fedtail (this profile) to the desktop menu, with its icon, and exit")
    p.add_argument("--debug", action="store_true",
                   help="also print the full log to the terminal (the log file is always kept)")
    p.add_argument("--check", action="store_true",
                   help="what fedtail needs from the system: what is there, what is "
                        "missing and the command that installs it — and exit")
    p.add_argument("--bug-report", action="store_true",
                   help="pack logs, crash traces and system info into an archive in your home "
                        "folder (no token, no database) and exit")
    p.add_argument("-V", "--version", action="version", version=f"fedtail {version.full()}")
    p.add_argument("command", nargs="?", choices=(*cli.COMMANDS, "open"), metavar="COMMAND",
                   help="work in the terminal instead of opening the window: "
                        + ", ".join(cli.COMMANDS) + " (`fedtail COMMAND -h` for each)")
    p.add_argument("rest", nargs=argparse.REMAINDER, help=argparse.SUPPRESS)
    p.epilog = ("terminal: fedtail lanes | show LANE [-n N] [--unread] | tail [LANE…] | "
                "read LANE | post [--reply ALIAS] [-v VIS] [--cw TEXT] TEXT|- | "
                "sync status|key|join KEY|login|now|keep|unlock")
    return p.parse_args(argv)


def _write_whole(path, text):
    """The file replaced in one step (a new one beside it, then renamed over it): power
    gone halfway leaves the old file, never half of the new one."""
    tmp = path.with_name(path.name + ".new")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _config_trouble(path, err):
    """A broken config.toml, said in a window (Qt, when there is one): True — go on with
    the defaults for this run, False — quit. No window to show it in: False."""
    if sys.stdin is not None and sys.stdin.isatty() and not getattr(sys, "frozen", False):
        return False  # a terminal: it was printed there, and fixing the file is the way
    if os.environ.get("FEDTAIL_NO_DIALOGS") or \
            os.environ.get("QT_QPA_PLATFORM", "").startswith(("offscreen", "minimal")):
        return False  # tests, CI, a headless run: nobody would see the window
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError:
        return False
    app = QApplication.instance() or QApplication(sys.argv[:1])
    box = QMessageBox(QMessageBox.Icon.Warning, "fedtail", i18n._("config_broken", path=str(path)))
    box.setInformativeText(str(err)[:800])
    go = box.addButton(i18n._("config_broken_go"), QMessageBox.ButtonRole.AcceptRole)
    box.addButton(i18n._("quit"), QMessageBox.ButtonRole.RejectRole)
    opened = box.addButton(i18n._("open_config"), QMessageBox.ButtonRole.ActionRole)
    box.exec()
    if box.clickedButton() is opened:
        from .frontends.qt.opener import open_path
        open_path(path)
        return False
    del app
    return box.clickedButton() is go


def _theme_file(args):
    """--theme-export NAME FILE / --theme-import FILE [--replace] (frontends/themepack)."""
    from .frontends import themepack
    try:
        if args.theme_export:
            name, dest = args.theme_export
            names = themepack.pack(name, dest)
            print(f"fedtail: theme {name} → {dest} ({len(names)} files, README.*.md inside)")
            return 0
        got = themepack.unpack(args.theme_import, replace=args.replace)
    except (themepack.PackError, OSError) as e:
        print(f"fedtail: {e}", file=sys.stderr)
        return 1
    for line in got["warnings"]:
        print(f"fedtail: {line}", file=sys.stderr)
    if got["skipped"]:
        print("fedtail: left out: " + ", ".join(got["skipped"]), file=sys.stderr)
    print("fedtail: themes added: " + ", ".join(got["themes"]))
    return 0


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.check:
        return deps.report()
    if args.profiles:
        from .core import profiles
        for prof in profiles.listing():
            state = "" if prof["logged_in"] else "  (not logged in)"
            mark = "*" if prof["main"] else " "
            print(f"{mark} {prof['name']:<16} {profiles.label(prof)}{state}")
        return 0
    if args.theme_export or args.theme_import:
        return _theme_file(args)
    if args.install_desktop:
        from .desktop import install
        entry, icon = install(args.profile or paths.main_profile())
        print(f"fedtail: menu entry {entry}\nfedtail: icon {icon}")
        return 0
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.WARNING,
                        format="fedtail: %(levelname)s %(name)s: %(message)s")
    try:
        where = paths.resolve(args.profile, args.config, args.data)
        where.ensure()
        cfg, warnings = config.load(where.config_file)
    except ValueError as e:
        print(f"fedtail: {e}", file=sys.stderr)
        return 2
    except config.ConfigError as e:
        print(f"fedtail: config error in {where.config_file}:\n{e}", file=sys.stderr)
        # started from a menu or a shortcut, nobody reads the terminal: a window says it,
        # and offers this run with the defaults (the file stays as it is, to be fixed)
        if args.command or not _config_trouble(where.config_file, e):
            return 2
        cfg, warnings = config.validate({})
        warnings = [i18n._("config_broken_defaults")] + list(warnings)
    for w in warnings:
        print(f"fedtail: {where.config_file}: {w}", file=sys.stderr)

    # the full reference for this version always sits next to the user's config, in every
    # language; the one in the language of the user's own file is what updates use
    user_text = where.config_file.read_text("utf-8")
    lang = config.language_of(user_text, config.default_language())
    for lg in config.EXAMPLE_LANGS:
        text = config.example_text(lg)
        out = where.config_file.with_name(config.example_name(lg))
        try:
            if not out.exists() or out.read_text("utf-8") != text:
                out.write_text(text, "utf-8")
        except OSError:
            pass
    try:  # the one-language reference of versions before 0.17
        where.config_file.with_name("config.example.toml").unlink(missing_ok=True)
    except OSError:
        pass
    example = config.example_text(lang)
    ref = where.config_file.with_name(config.example_name(lang))
    new_options = config_update.missing(user_text, example)
    if args.rebuild_config:
        report = {}
        import tomllib

        from .core import config_edit
        try:
            new_text = config_update.rebuild(user_text, example, report)
            config_edit.same_settings(user_text, new_text, report)
        except (config_edit.SaveError, tomllib.TOMLDecodeError) as e:
            print(f"fedtail: {where.config_file} left as it is: {e}", file=sys.stderr)
            return 1
        where.config_file.with_name(where.config_file.name + ".bak").write_text(user_text,
                                                                                 "utf-8")
        _write_whole(where.config_file, new_text)
        print(f"fedtail: rebuilt {where.config_file} (the old one is config.toml.bak)")
        if report["kept"]:
            print("  your values:\n    " + "\n    ".join(report["kept"]))
        if report["extra"]:
            print("  kept, though this version doesn't know them:\n    "
                  + "\n    ".join(report["extra"]))
        return 0
    if getattr(args, "explain_lane", None):
        return _explain_lane(cfg, where, args.explain_lane)
    if args.keys:
        return _keys(cfg)
    if args.lanes_to_config:
        report = {}
        import tomllib
        new_text = config_update.lanes_to_config(user_text, report)
        if new_text == user_text:
            print(f"fedtail: every lane of the set \"{report['preset']}\" is in "
                  f"{where.config_file} already.")
            return 0
        from .core import config_edit
        try:
            config_edit.check(new_text, {("lanes", "custom"): tomllib.loads(new_text)
                                         ["lanes"]["custom"]}, user_text)
        except (config_edit.SaveError, tomllib.TOMLDecodeError) as e:
            print(f"fedtail: {where.config_file} left as it is: {e}", file=sys.stderr)
            return 1
        where.config_file.with_name(where.config_file.name + ".bak").write_text(user_text,
                                                                                 "utf-8")
        _write_whole(where.config_file, new_text)
        print(f"fedtail: the lanes of \"{report['preset']}\" written into {where.config_file} "
              f"(the old one is config.toml.bak):\n    " + ", ".join(report["written"]))
        return 0
    if args.look == "":  # --look alone: say which, change nothing
        try:
            now = looks.current_of_text(where.config_file.read_text(encoding="utf-8"))
        except OSError:
            now = "full"  # no config yet: the defaults
        print(f"fedtail: the look now: {now or 'your own (none of full, standard, minimal)'}\n"
              f"    fedtail --look {'|'.join(looks.NAMES)} — to write one into "
              f"{where.config_file}")
        return 0
    if args.look:  # the same as the settings' Look buttons
        from .core import config_edit
        try:
            changed = looks.apply(where.config_file, args.look)
        except config_edit.SaveError as e:
            print(f"fedtail: {where.config_file} left as it is: {e}", file=sys.stderr)
            return 1
        print(f"fedtail: look \"{args.look}\" written into {where.config_file}"
              + (":\n    " + ", ".join(changed) if changed else " (nothing to change)"))
        return 0
    if args.update_config:  # the same as the settings' "Add the new options" (01.12)
        from .core import config_edit
        try:
            report = config_edit.bring_up_to_date(where.config_file)
        except config_edit.SaveError as e:
            print(f"fedtail: {where.config_file} left as it is: {e}", file=sys.stderr)
            return 1
        if not report:
            print(f"fedtail: {where.config_file} is up to date.")
            return 0
        print(f"fedtail: updated {where.config_file} (the old one is config.toml.bak)")
        for what, keys in (("renamed", report.get("renamed", [])),
                           ("moved to its chapter", report.get("moved", [])),
                           ("added", report["added"]),
                           ("explanation refreshed", report["refreshed"]),
                           ("lane as this version writes it (was an older one's)",
                            report.get("renewed", [])),
                           ("dropped (no longer exists, was commented out)",
                            report["dropped"])):
            if keys:
                print(f"  {what}:\n    " + "\n    ".join(keys))
        return 0
    if new_options:
        print(f"fedtail: your config doesn't mention {len(new_options)} option(s): "
              f"{', '.join(new_options)}.\n  Run `python3 -m fedtail --update-config` to add them "
              f"(or --rebuild-config to lay the file out anew), or see {ref}", file=sys.stderr)

    if args.bug_report:
        from . import diag
        out = diag.bug_report(where, cfg=cfg)
        print(f"fedtail: report {out}\n  Send this file. It has the logs and the config, "
              f"no token and no database.")
        from . import reportsend
        try:
            sent = reportsend.send_report(out, cfg, where.data_dir)
        except reportsend.SendError as e:
            print(f"fedtail: not sent to {cfg['debug']['report_repo']}: {e}", file=sys.stderr)
            return 1
        if sent:
            print(f"fedtail: sent to {sent}")
        return 0

    i18n.setup(cfg["ui"]["language"])
    bad = for_this_run(args, cfg)
    if bad:
        print(f"fedtail: {bad}", file=sys.stderr)
        return 2

    if args.backup is not None:
        return _backup(cfg, where, args.backup)

    open_url = None
    if args.command == "open":  # `fedtail open URL`: in the window, running or not
        if not args.rest:
            print("fedtail: open what? fedtail open https://server/@someone/123",
                  file=sys.stderr)
            return 2
        open_url = args.rest[0]
    elif args.command:
        return _terminal(args, cfg, where)

    instance = SingleInstance(where.socket_file)
    if open_url and instance.poke_existing("open " + open_url):
        print(f"fedtail: opened in the running '{where.profile}'.", file=sys.stderr)
        return 0
    if instance.poke_existing():
        print(f"fedtail: profile '{where.profile}' is already running — brought it to front.",
              file=sys.stderr)
        return 0
    if instance.hung_pid:  # the running copy's window hangs (window.hung_copy_seconds)
        from .core.instance import end_process
        logging.getLogger("fedtail").warning(
            "the running copy (pid %d) hangs — ended, starting anew", instance.hung_pid)
        print(f"fedtail: the running '{where.profile}' (pid {instance.hung_pid}) hangs — "
              "ending it and starting anew.", file=sys.stderr)
        end_process(instance.hung_pid)

    from . import diag
    ui = args.ui or cfg["ui"]["frontend"]
    if ui == "auto":
        ui = deps.auto_frontend()
    diag.running(ui)  # what runs, not what the config wished: the log, reports, the issue
    folder = diag.setup(where, cfg, console_debug=args.debug)
    diag.session_header(where.profile, {"logs": str(folder)})
    if not getattr(sys, "frozen", False):  # from the source: say where to look
        print(f"fedtail: logs in {folder} (latest.log)", file=sys.stderr)
    diag.start_stats(cfg)
    if ui not in ("tui", "tv"):  # the terminal interfaces read Ctrl+C as a key: no signal
        from .i18n import _
        diag.watch_ctrl_c(cfg["ui"].get("ctrl_c_force", True),
                          _("ctrl_c_hung", s=int(diag.CTRL_C_WAIT)), _("ctrl_c_ended"))

    if not deps.at_start(ui):  # the interface's own pieces, said with the command
        return 3
    frontend = frontends.load(ui)
    diag.debug_context(where, cfg, ui)  # a dev version: the log holds a bug report's all
    if ui in ("qt", "gtk") and cfg["ui"]["desktop_entry"]:
        from .desktop import ensure
        made = ensure(where.profile)
        if made:
            logging.getLogger("fedtail").info("desktop: %s", made)
    if ui in ("tui", "tv"):
        diag.quiet_console()
    core = Core(cfg, where)
    core.check_updates_at_start()  # the first run after an install too, before the login
    core.new_options = new_options
    core.open_at_start = open_url  # `fedtail open URL` with no window yet: once it's up
    core, held = merge_accounts(core, where.profile)
    try:
        code = frontend.run(core, instance, sys.argv[:1])
    finally:
        instance.close()
        for other in held:
            other.close()
    return _leave(code)


def _keys(cfg):
    """--keys: the config's [keys] as they are now, then the terminal's keys by the
    names tui.keys takes (when Textual is here)."""
    from .core import keys
    print("[keys]")
    for action in keys.ACTIONS:
        print(f"  {action:<18} {keys.words(cfg, action) or '—'}")
    mine, _wrong = keys.own(cfg["web"].get("keys"), keys.PAGE)
    print("\n[web] keys — the page's own, by name (name = keys)")
    for name, got in mine.items():
        print(f"  {name:<22} {' '.join(k.words() for k in got) or '—'}")
    try:
        from .frontends.tui import app as tui_app
        from .frontends.tui import keymap
    except ImportError:
        print("\n(the terminal interface isn't installed: `fedtail --check`)")
        return 0
    over = keymap.keymap(cfg)
    print("\n[tui] keys — the terminal's own, by name (name = keys)")
    for name, default in keymap.defaults(*tui_app.SCREENS):
        now = over.get(name)
        print(f"  {name:<22} {now.replace(',', ' ') if now else default}")
    return 0


def _backup(cfg, where, dest):
    """--backup [DIR]: the lists copied from the server into a dated folder (core/backup.py),
    no window; the same as ≡ → "Back up my lists…"."""
    from .core.app import Core
    from .frontends.common import backup
    core = Core(cfg, where, alone=False)
    try:
        if not core.logged_in:
            print("fedtail: not logged in: start fedtail once and log in", file=sys.stderr)
            return 1
        try:
            core.connect().result(timeout=60)
        except Exception as e:  # noqa: BLE001 — said, whatever the reason
            print(f"fedtail: no connection to the server: {e}", file=sys.stderr)
            return 1
        print("fedtail: " + i18n._("backup_started"), file=sys.stderr)
        got = core.backup_run(dest or None)
        text = backup.message(got)
        print(f"fedtail: {text}", file=sys.stderr if not got["ok"] else sys.stdout)
        if got["ok"]:
            for name, n in got["files"].items():
                print(f"    {name:<24} {n}")
        return 0 if got["ok"] else 1
    finally:
        core.shutdown()


def print_explained(name, got):
    """What Core.explain_lane says, for a terminal."""
    from .frontends.common.laneedit import cond_line
    from .model.text import printable
    def say(line):
        print(printable(line))
    say(f"lane {name}: reads {', '.join(got['feeds'])}"
        + (" (a stream of its own)" if got["routed"] else ""))
    for w in got["warnings"]:
        say(f"  ⚠ {w}")
    for r in got["rows"]:
        mark = "✓" if r["taken"] else "·"
        text = " ".join(printable(r["text"]).split())[:60]
        say(f"{mark} {r['created'][:16]} @{r['who']}: {text}")
        if r["taken"]:
            raw = next(c for w, i, c, _r in r["conds"] if w == "any" and i == r["by"])
            say(f"      taken by any[{r['by']}]: {cond_line(raw)}")
        elif r["out"] is not None:
            raw = next(c for w, i, c, _r in r["conds"] if w == "none" and i == r["out"])
            say(f"      kept out by none[{r['out']}]: {cond_line(raw)}")
        else:
            for w, i, raw, why in r["conds"]:
                if w == "any" and why:
                    say(f"      any[{i}] {cond_line(raw)} — not: {why}")


def _explain_lane(cfg, where, name):
    """--explain-lane NAME: what the lane's rule does with what is stored."""
    from .core.app import Core
    core = Core(cfg, where, alone=False)
    try:
        try:
            core.connect().result(timeout=30)  # who "me" is, and whom I follow
        except Exception as e:  # noqa: BLE001 — offline: what the store says
            print(f"fedtail: not connected ({e}): the atoms about me may be off")
        got = core.explain_lane(name)
        if got is None:
            known = ", ".join(c.name for c in core.customs)
            print(f"fedtail: no lane of rules \"{name}\"; there are: {known}")
            return 1
        print_explained(name, got)
        return 0
    finally:
        core.shutdown()


def _terminal(args, cfg, where):
    """`fedtail show comments`: no window, no single-instance lock (the window of the
    same profile may well be open: they share the database and the read marks)."""
    if not cfg["cli"]["enabled"]:
        print("fedtail: terminal commands are off (cli.enabled = false)", file=sys.stderr)
        return 2
    from . import diag
    diag.running("cli")
    diag.setup(where, cfg, console_debug=args.debug)
    diag.session_header(where.profile, {"cli": args.command})
    core = Core(cfg, where, alone=False)
    try:
        code = cli.run(core, [args.command, *args.rest])
    except SystemExit as e:
        if isinstance(e.code, str):
            print(f"fedtail: {e.code}", file=sys.stderr)
            code = 1
        else:
            code = e.code or 0
    except KeyboardInterrupt:
        code = 130
    return _leave(code)


def _leave(code):
    """Exit now. Workers still waiting on the network (a picture's original may take
    two minutes) would otherwise keep the process alive after the window is gone:
    their results are not needed any more, and everything worth keeping is saved."""
    import os
    import threading
    log = logging.getLogger("fedtail")
    busy = [t.name for t in threading.enumerate()
            if t is not threading.current_thread() and not t.daemon and t.is_alive()]
    if busy:
        log.info("exit: not waiting for %s", ", ".join(sorted(busy)))
    try:
        from . import diag
        diag.session_summary()
    except Exception:  # noqa: BLE001 — a last log line is never worth a crash
        log.debug("session summary failed", exc_info=True)
    log.info("==== session end, exit code %s", code)
    flush = getattr(sys, "fedtail_coverage_flush", None)  # a self-check's night run
    if flush is not None:
        flush()
    from .core import profiles
    if profiles.pending():
        log.info("==== restarting in place")
    logging.shutdown()
    sys.stdout.flush()
    sys.stderr.flush()
    profiles.exec_pending()  # a restart from a terminal: this process becomes the new one
    os._exit(code or 0)


def merge_accounts(core, me):
    """ui.merge (or the window's "All accounts in one window"): the other profiles'
    Cores join this one behind a MergedCore. A profile already running in its own
    window stays there. Returns (the core to use, the instance locks held)."""
    from .core import profiles
    log = logging.getLogger("fedtail")
    want = core.cfg["ui"]["merge"] or core.get_state("merge") or []
    if not want:
        return core, []
    names = [p["name"] for p in profiles.listing() if p["logged_in"] and p["name"] != me] \
        if "all" in want else [n for n in want if n != me]
    others, held = {}, []
    for name in names:
        try:
            where = paths.resolve(name)
            cfg, _warn = config.load(where.config_file)
        except (ValueError, config.ConfigError) as e:
            log.warning("merge: profile %s skipped: %s", name, e)
            continue
        lock = SingleInstance(where.socket_file)
        if lock.poke_existing():
            log.warning("merge: profile %s runs in its own window, not merged", name)
            continue
        lock.listen(lambda _m: None)
        held.append(lock)
        others[name] = Core(cfg, where)
    if not others:
        return core, held
    from .core.merged import MergedCore
    log.info("merged window: %s + %s", me, ", ".join(others))
    return MergedCore(core, others), held


if __name__ == "__main__":
    sys.exit(main())
