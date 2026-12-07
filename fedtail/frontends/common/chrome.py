"""The window's bars, without a toolkit: ui.status_bar says when the status bar at the foot
of the Qt and GTK windows is drawn, ui.tab_bar whether their tab bar is, ui.tab_close
whether a tab has its ×. Both windows ask here, so one decision serves both; the
terminal and tv ask for tui.key_hints, tv's chrome (shadows, desk, frames) from here too.

    if chrome.status_resident(cfg): ...        # "on": the bar is always there
    if chrome.status_shows(cfg, text): ...     # may this message be seen at all?
    if chrome.tab_bar_off(cfg): ...            # the tab bar never shown
    if chrome.key_hints_on(cfg): ...           # the terminal's line of key hints
"""

from __future__ import annotations

STATUS_MODES = ("on", "messages", "off")


def status_mode(cfg):
    """ui.status_bar: "on" (always there), "messages" (only while a message is shown) or
    "off" (never — but an error still shows for its time: nothing else shows it)."""
    mode = (cfg.get("ui") or {}).get("status_bar", "on")
    return mode if mode in STATUS_MODES else "on"


def status_resident(cfg):
    """Is the status bar a permanent part of the window?"""
    return status_mode(cfg) == "on"


def is_error(text):
    """Is this message an error ("Error: …" / "Ошибка: …", the `error` string)?"""
    from ...i18n import _STRINGS as STRINGS
    return any(str(text or "").startswith(s["error"].split("{")[0])
               for s in STRINGS.values() if "error" in s)


def status_shows(cfg, text):
    """May this message be drawn: always, but with "off" only an error (it has no other
    place to be seen)."""
    return bool(text) and (status_mode(cfg) != "off" or is_error(text))


def tab_bar_off(cfg):
    """ui.tab_bar = "off": the tab bar is never shown (the tabs still switch by keys)."""
    return (cfg.get("ui") or {}).get("tab_bar", "auto") == "off"


def tab_close_on(cfg):
    """ui.tab_close: does a tab have its ×?"""
    return bool((cfg.get("ui") or {}).get("tab_close", True))


def key_hints_on(cfg):
    """tui.key_hints: does every screen of the terminal and tv have its line of key hints?"""
    return bool((cfg.get("tui") or {}).get("key_hints", True))


def tv_on(cfg, part):
    """tv.shadows / tv.desk / tv.frames ("shadows", "desk", "frames"): is this part of tv's
    look drawn? A dialog keeps its frame whatever tv.frames says; the menu bar always stays."""
    return bool((cfg.get("tv") or {}).get(part, True))
