"""Profiles: one account each, each with its own config, theme, data and window.

The window's account switcher and `--profiles` list them from the data folders;
each profile keeps a small profile.json there (who it is and on which server —
never the token) so the list can say "@me@server" without logging in.
"""

import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

from . import paths

log = logging.getLogger(__name__)

CARD = "profile.json"
NOT_PROFILES = {"themes", paths.MAIN_FILE}  # themes/: shared by all; main-profile: a mark


def data_root():
    return paths.data_base()


def config_root():
    return paths.config_base()


# ours: the keys of a profile's card (profile.json) and of listing()'s rows — fedtail's own
# file; the frontends read them by these names
HANDLE, NAME = "acct", "display_name"  # ours: a file of fedtail's, not the server's object


ADDRESS_FILE = "login_address.txt"  # what "Add an account" was given, for the login field


def new_profile(answer, taken=None):
    """What "Add an account…" was answered → (the new profile's name, the address its
    login window starts with, or ""). A free name is a name; an address — a server's,
    an npub, wss://relays, "nostr …" — makes the name itself ("nostr", the server's
    first word; a number after it when taken) and goes on to the login. ValueError
    (its words) when it is neither."""

    from . import proto
    text = str(answer or "").strip()
    taken = {p["name"] for p in listing()} if taken is None else set(taken)

    def free(name):
        return name not in taken and name not in NOT_PROFILES and \
            bool(paths._PROFILE_RE.match(name))
    if free(text) and not proto.login_is_address(text):
        return text, ""
    if not text or not proto.login_is_address(text):
        raise ValueError(text)
    if not proto.login_needs_browser(text):
        base = "nostr"
    else:
        try:
            host = proto.login_address(text)[0].split("://", 1)[-1]
        except ValueError:
            raise ValueError(text) from None
        base = re.sub(r"[^A-Za-z0-9_.-]", "", host.split(".")[0]) or "account"
    name, n = base, 2
    while not free(name):
        name, n = f"{base}{n}", n + 1
    return name, text


def put_login_address(name, text):
    """The address "Add an account" was given, for the new profile's login window."""
    from . import proto
    if not text or proto.login_shown(text) != text:
        return  # a secret (a key, a signer's or wallet's secret, a seed phrase) is never
        # written down: the login field opens empty then
    d = paths.resolve(name).data_dir
    try:
        d.mkdir(parents=True, exist_ok=True)
        (d / ADDRESS_FILE).write_text(text, "utf-8")
    except OSError as e:
        log.warning("login address for %s: %s", name, e)


def take_login_address(where):
    """The address left for this profile's login window (once: the file goes), or ""."""
    f = where.data_dir / ADDRESS_FILE
    try:
        text = f.read_text("utf-8").strip()
        f.unlink()
    except OSError:
        return ""
    return text[:2000]


def remember(where, me, server):
    """Write who this profile is (on connect)."""
    from .proto import raw  # (here, not at the top: listing profiles needs no protocol)
    # ours: the card's own keys (a file of fedtail's), filled from the server's account
    card = {HANDLE: raw.handle(me), NAME: raw.name(me), "server": server}
    try:
        f = where.data_dir / CARD
        if not f.exists() or json.loads(f.read_text("utf-8")) != card:
            f.write_text(json.dumps(card, ensure_ascii=False), "utf-8")
    except (OSError, ValueError) as e:
        log.warning("profile card: %s", e)


def listing():
    """[{name, acct, server, display_name, logged_in, main}] for every
    profile found in the data and config folders, the main one first, then by name."""
    # a profile is a config folder with config.toml or a data folder with a login or a
    # database in it — not just any folder there (themes/ lives next to the profiles)
    marks = {config_root(): ("config.toml",), data_root(): ("auth.json", "state.db")}
    names = set()
    for root, files in marks.items():
        if root.is_dir():
            names |= {p.name for p in root.iterdir() if p.is_dir()
                      and p.name not in NOT_PROFILES and paths._PROFILE_RE.match(p.name)
                      and any((p / f).exists() for f in files)}
    out = []
    main = paths.main_profile()
    for name in names:
        d = data_root() / name
        card = {}
        try:
            card = json.loads((d / CARD).read_text("utf-8"))
        except (OSError, ValueError):
            pass
        if not isinstance(card, dict):  # a broken card: the profile by its name
            card = {}
        out.append({"name": name, HANDLE: card.get(HANDLE, ""),
                    NAME: card.get(NAME, ""),
                    "server": card.get("server", ""),
                    "logged_in": (d / "auth.json").exists(), "main": name == main})
    out.sort(key=lambda p: (not p["main"], p["name"].lower()))
    return out


def hand_over_main(name):
    """This profile has just logged out: if it was the main one, the first other profile
    still logged in becomes main (else it stays: there is no better one). The main
    profile's name after it."""
    main = paths.main_profile()
    if main != name:
        return main
    others = [p["name"] for p in listing() if p["logged_in"] and p["name"] != name]
    if not others:
        return main
    paths.set_main(others[0])
    log.info("main profile: %s -> %s (logged out)", name, others[0])
    return others[0]


def label(p):
    """"@me@server (work)" — how a profile is named in menus and lists."""
    host = p["server"].split("://")[-1].rstrip("/") if p["server"] else ""
    who = f"@{p[HANDLE]}" + (f"@{host}" if host and "@" not in p[HANDLE] else "") \
        if p[HANDLE] else ""
    if who:
        return who if p.get("main", p["name"] == paths.main_profile()) \
            else f"{who} ({p['name']})"
    return p["name"]


def command(profile):
    """(argv, cwd) that starts fedtail with this profile — from the same checkout
    or installation this one runs from."""
    if getattr(sys, "frozen", False):  # the one-file build, the AppImage
        from ..sysenv import own_binary
        return [own_binary(), "--profile", profile], None
    root = Path(__file__).resolve().parent.parent.parent
    if (root / "pyproject.toml").exists():
        return [sys.executable, "-m", "fedtail", "--profile", profile], str(root)
    return [sys.executable, "-m", "fedtail", "--profile", profile], None


# --layout / --theme given to this run (fedtail/__main__.py): a profile started from
# here gets them too, or switching accounts would drop back to the config's layout
RUN_FLAGS = []


# the restart's little helper: waits until the old process is gone (up to a minute),
# then starts the new one. A fixed pause wasn't enough: a window still closing (a slow
# server holding a request for 15 s) was "already running", so the new one only asked
# it to show itself and left — and then the old one closed: nothing ran (23.10)
_RELAUNCH = """
import os, subprocess, sys, time
pid, after, argv, cwd = {pid}, {after}, {argv!r}, {cwd!r}
time.sleep(after)
end = time.time() + 60
def alive(p):
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x00100000, False, p)  # SYNCHRONIZE
        if not h:
            return False
        try:
            return k.WaitForSingleObject(h, 0) == 0x102  # WAIT_TIMEOUT: still running
        finally:
            k.CloseHandle(h)
    try:
        os.kill(p, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
while pid and alive(pid) and time.time() < end:
    time.sleep(0.2)
time.sleep(0.3)  # its single-instance socket let go
subprocess.Popen(argv, cwd=cwd)
"""


# the one-file build has no Python to give `-c` to — its executable is fedtail itself,
# which took "-c …" for its own arguments and left: the restart only quit (11.11). There
# the helper goes in this variable, and the build's entry runs it before anything else
RELAUNCH_ENV = "FEDTAIL_RELAUNCH"


def relaunch_from_env(environ=None):
    """The one-file build's entry (packaging/fedtail_main.py): started as the restart's
    helper (RELAUNCH_ENV set) — run it and say True (the caller exits); else False.
    Taken out of the environment first: the fedtail it starts is not a helper — nor a
    child of this unpacked copy (sysenv.child_env: the loader's _PYI_* would have it live
    in the helper's folder, gone when the helper leaves)."""
    environ = os.environ if environ is None else environ
    code = environ.pop(RELAUNCH_ENV, None)
    if code is None:
        return False
    if environ is os.environ:
        from .. import sysenv
        clean = sysenv.child_env()
        if clean is not None:
            os.environ.clear()
            os.environ.update(clean)
    exec(compile(code, "<fedtail relaunch>", "exec"), {"__name__": "__relaunch__"})  # noqa: S102
    return True


# a restart started from a terminal: (argv, cwd, env) this process becomes at its very
# end (__main__._leave → exec_pending), instead of a detached copy
_IN_PLACE = []


def _on_terminal():
    try:
        return os.isatty(0) or os.isatty(2)
    except (OSError, ValueError):
        return False


def start_env():
    """The environment for a fedtail started from this one: the system's, without what
    this run put there (net.proxy: the new one reads its own config)."""
    from .. import sysenv
    from . import config
    return config.system_proxy(sysenv.child_env() or os.environ)


def restart(profile):
    """fedtail again with this profile, once this process has gone. Started from a
    terminal (not on Windows), this very process becomes the new one at its end (exec):
    the same terminal, its output there, the shell still waiting for it — a detached
    copy ran like a daemon, the terminal given back to the shell (a tester, 01.12).
    Otherwise a detached copy, as launch(). → True when it is in place."""
    if not paths.WINDOWS and _on_terminal():
        argv, cwd = command(profile)
        _IN_PLACE[:] = [(list(argv) + RUN_FLAGS, cwd, start_env())]
        log.info("restart of %s: in place, on this terminal", profile)
        return True
    launch(profile, after=0.5, wait_for=os.getpid())
    return False


def pending():
    """A restart in place waits for the end of this process."""
    return bool(_IN_PLACE)


def exec_pending():
    """The end of the process (__main__._leave): a restart in place becomes the new
    fedtail now. Returns only when there is none (or the exec failed)."""
    if not _IN_PLACE:
        return
    argv, cwd, env = _IN_PLACE.pop()
    try:
        if cwd:
            os.chdir(cwd)
        os.execve(argv[0], argv, env)
    except OSError as e:  # the binary gone (an update moved it): the old way
        log.warning("restart in place failed (%s): a detached copy", e)
        subprocess.Popen(argv, cwd=cwd, env=env, start_new_session=True)


def launch(profile, after=0.0, wait_for=None):
    """Start fedtail with that profile, detached. If it is already running, the new
    process asks it to show itself and leaves (SingleInstance). after: seconds to
    wait first; wait_for: a process id to outlive first (a restart of this very
    profile: this process, closing)."""
    argv, cwd = command(profile)
    argv = list(argv) + RUN_FLAGS
    log.info("starting profile %s%s", profile, f" in {after} s" if after else "")
    from .. import sysenv
    env = start_env()
    if after or wait_for:  # a small Python waits, then starts it: the same everywhere
        code = _RELAUNCH.format(pid=int(wait_for or 0), after=float(after), argv=argv,
                                cwd=cwd)
        if getattr(sys, "frozen", False):  # no `-c` there: the build's entry runs it
            env[RELAUNCH_ENV] = code
            argv = [sysenv.own_binary()]
        else:
            argv = [sys.executable, "-c", code]
    detached = {"creationflags": 0x00000008 | 0x00000200} if paths.WINDOWS else \
        {"start_new_session": True}  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **detached)
