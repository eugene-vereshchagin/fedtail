"""Which of the window's own tools are drawn, without a toolkit: ui.lane_tools lists what
stands over a lane and at its end (the note and "N new", the filters, Feed / Conversations,
the media funnel, "To new", "Mark all read", "Clear", refresh, "Older…"), ui.sidebar_parts
what stands beside the lanes (my account, Write, the search box, ↔, ❯, the unread numbers).
Every interface asks here, so a word left out is gone from all of them; the ≡ menu button is
in neither list: it never goes.

    if lanetools.tool_on(cfg, "refresh"): ...
    if lanetools.part_on(cfg, "write"): ...
"""

from __future__ import annotations


def _words(cfg, key, known):
    return [w for w in (cfg.get("ui") or {}).get(key, known) if w in known]


def tool_words(cfg):
    """The words ui.lane_tools lists, in its order; unknown ones left out."""
    from ...core.config import LANE_TOOLS
    return _words(cfg, "lane_tools", LANE_TOOLS)


def tool_on(cfg, name):
    """Is this tool over / at the end of a lane drawn?"""
    return name in tool_words(cfg)


def thread_tool_on(cfg, name):
    """Is this button in a thread's header drawn (ui.thread_tools)?"""
    from ...core.config import THREAD_TOOLS
    return name in _words(cfg, "thread_tools", THREAD_TOOLS)


def thread_tools(cfg):
    """{button: drawn?} for every button of a thread's header (ui.thread_tools), in the
    header's order: the one answer Qt, GTK and the web page read."""
    from ...core.config import THREAD_TOOLS
    on = _words(cfg, "thread_tools", THREAD_TOOLS)
    return {n: n in on for n in THREAD_TOOLS}


def part_words(cfg):
    """The words ui.sidebar_parts lists, in its order; unknown ones left out."""
    from ...core.config import SIDEBAR_PARTS
    return _words(cfg, "sidebar_parts", SIDEBAR_PARTS)


def part_on(cfg, name):
    """Is this tool beside the lanes drawn?"""
    return name in part_words(cfg)
