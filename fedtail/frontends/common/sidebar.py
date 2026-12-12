"""The sidebar without a toolkit: its sections (grouped or plain), the count on every
lane, the number on the tray/launcher icon, and which sections are folded (kept in
the profile's state, so both windows fold the same)."""

from __future__ import annotations

from ...core import lanes as lanes_mod
from ...i18n import _


def groups(view, cfg):
    """[(group | None, [lane names])], top to bottom: ui.sidebar_groups' sections, or
    the lanes and then the lists. "lists" is left out when lists are off."""
    if cfg["ui"]["sidebar_groups"]:
        out = lanes_mod.grouped(view.lanes, (cfg.get("lanes") or {}).get("section_order") or ())
    else:
        out = [(None, [x.name for x in view.lanes if not lanes_mod.is_list(x.name)]),
               ("lists", [x.name for x in view.lanes if lanes_mod.is_list(x.name)])]
    return [(g, names) for g, names in out if g != "lists" or cfg["lists"]["enabled"]]


def overview(view, cfg, mode=None):
    """The lanes as tiles, by the sidebar's sections (groups(): the set's "Timelines"
    and "Personal", then lists, tags): [{key, title, names, tiles}] — the phone's
    overview and the windows' curtain alike. mode (phone.overview, window.tiles): "lanes"
    — the set's own lanes (its sections) as tiles, lists and tags rows under their
    titles; "all" — every section; "none", "list" — rows only (None: the phone's)."""
    mode = mode or (cfg.get("phone") or {}).get("overview", "lanes")
    out = []
    for g, names in groups(view, cfg):
        if not names:
            continue
        tiles = mode == "all" or (mode == "lanes" and g not in ("lists", "tags"))
        out.append({"key": g or "", "title": group_title(g) or "", "names": list(names),
                    "tiles": tiles})
    return out


def tile_text(view, name):
    """A tile's words: (title, count — "" for none)."""
    title = view.lane_title(name)
    n = count(view, name)
    return title, (str(n) if n else "")


def hub_kind(view, name):
    """The section of the phone's overview a lane stands in, by what its rule takes —
    never its name: "you" (addressed to me: private, replies, mentions — Core.lane_rank —
    and a lane of events only), "browse" (browsed, or one's own posts: nothing to catch up
    on), "lists", else "reading"."""
    lane = view.lane_by_name.get(name)
    if lane is None:
        return "browse"
    if getattr(lane, "events", False) and not lane.source:
        return "you"
    sources = {lane.source, *(getattr(lane, "feeds", ()) or ())} - {None}
    if lane.lazy or not lane.source or sources == {"mine"}:
        return "browse"
    if lanes_mod.is_list(name):
        return "lists"
    rank = view.lane_rank(name) if hasattr(view, "lane_rank") else 4
    return "you" if rank in (0, 1, 2) else "reading"


def peek(view, name, n=90):
    """"Who: the first words" of a lane's first unread post (oldest first), "" — none."""
    from ...model import real
    from ...model.text import snippet
    try:
        entries = view.entries(name)
        unread = view.unread(entries)
    except Exception:  # noqa: BLE001 — a lane not made yet: no peek, the count still shows
        return ""
    for _item, e in entries:
        if e.id not in unread:
            continue
        p = real(e)
        who = p.author.name or p.author.username or ""
        words = snippet(p, n)
        return f"{who}: {words}" if who else words
    return ""


def group_title(group):
    """A section's heading, None for the plain list's lanes: the sets' word for it
    (the config's [lanes.sections]), a roster's own group (people, threads, talks), else the
    word itself — a section of one's own is called as its lanes' `group` says."""
    if not group:
        return None
    from ...core import presets
    said = presets.section_title(group)
    if said:
        return said
    key = "grp_" + group
    return _(key) if _(key) != key else group


def start_lane(view, names, closable=True):
    """The lane every interface opens first (ui.start_lane), or None: "none" — every lane
    closed behind the curtain, nothing read by just starting (every interface draws it,
    curtain(); closable=False — Enter on the curtain, the phone, the columns — takes the
    lane of last time); "last" — the lane of last time; or a lane by
    name. A lane not there (the first start, a lane off) gives the set's own (its rule's
    `start = true`, the config's [lanes.sets]), else the sidebar's first — no lane's name assumed.
    names: the lanes the sidebar has."""
    want = view.cfg["ui"].get("start_lane") or "none"
    if want == "none" and closable:
        return None
    name = want if want not in ("none", "last") else view.get_state("lane")
    if name in names:
        return name
    return next((x.name for x in view.lanes if getattr(x, "start", False) and x.name in names),
                names[0] if names else None)


def curtain(view, names, tiles=False):
    """The words of the curtain — every lane closed (ui.start_lane = "none", or Esc):
    (title, what piles up behind it, how to open). Every interface draws these: the
    terminal and the web page opened the lane of last time instead (29.10). tiles
    (window.tiles): the counts are on the tiles, and a tile opens a lane."""
    if tiles:
        return _("curtain_title"), _("curtain_empty_tiles"), _("curtain_hint_tiles")
    waiting = [(view.lane_title(n), count(view, n)) for n in names]
    waiting = [(t, c) for t, c in waiting if c]
    info = _("curtain_waiting", items=", ".join(f"{t} — {c}" for t, c in waiting)) \
        if waiting else _("curtain_empty")
    return _("curtain_title"), info, _("curtain_hint")


NUMBER_KEYS = {"alt": ("Alt",), "ctrl": ("Ctrl",), "both": ("Alt", "Ctrl")}


def lane_tip(name, number=0, cfg=None, what=None):
    """What a lane's row says when asked (a tooltip): what the lane is, the keys that
    open it — its number in the sidebar with ui.number_keys' modifier, for the first
    nine, where the interface has such keys (number 0: it has none) — and, for a
    built-in lane, the word to find it by in the config. One text for every window:
    Qt named Alt whatever the key was, GTK said neither key nor word (23.11).
    what: what the lane is, as the core says it (Core.lane_tip: its rule's `tip`, else
    the sets' word for its name)."""
    if what is None:  # no core's word given (Core.lane_tip): the sets' for the name
        from ...core import presets
        what = "" if name.startswith("list:") else presets.tip(name)
    keys = ""
    if 0 < number <= 9:
        mods = NUMBER_KEYS.get(((cfg or {}).get("ui") or {}).get("number_keys", "alt"),
                               NUMBER_KEYS["alt"])
        keys = "(" + ", ".join(f"{m}+{number}" for m in mods) + ")"
    tip = " ".join(x for x in (what, keys) if x)
    word = _("lane_codeword", name=name) if name in lanes_mod.LANES else ""
    return "\n".join(x for x in (tip, word) if x)


def lane_label(view, name, width=22):
    """(title, number) of a lane's row, cut to width: the terminal's and the web page's
    sidebar. The number is the core's for every lane alike (count)."""
    title = view.lane_title(name)
    n = count(view, name)
    number = f" {n}" if n else ""
    room = max(4, width - len(number))
    if len(title) > room:
        title = title[:room - 1] + "…"
    return title, n


def count(view, name, quick=False):
    """The number on a lane's row: unread posts — events not seen, in a lane of events
    (the core counts both); nothing for browse lanes (no "unread" there) or before
    login. quick: asked from a window's drawing thread — the count as it is made, a
    stale one made in the background and brought by "counts_ready" (no lane worked out
    between two frames); the web page and the phone ask off any drawing thread."""
    try:
        if not view.me:
            return 0
        if getattr(view.lane_by_name.get(name), "lazy", False):
            return 0
        now = getattr(view, "unread_count_now", None) if quick else None
        return int((now(name) if now is not None else view.unread_count(name)) or 0)
    except Exception:  # noqa: BLE001 — a lane the core doesn't count
        return 0


def _ui_on(view, key):
    """A ui switch that is on unless the config says false (a view that has no config: on)."""
    try:
        return bool(view.cfg["ui"].get(key, True))
    except (AttributeError, KeyError, TypeError):
        return True


def fresh(view, name):
    """"Of them new": how many of the lane's unread came with the last update that
    brought anything (core.fresh_count); 0 when it can't tell."""
    try:
        if not _ui_on(view, "fresh_counts"):
            return 0
        if not view.me or getattr(view.lane_by_name.get(name), "lazy", False):
            return 0
        return int(view.fresh_count(name) or 0)
    except Exception:  # noqa: BLE001 — a lane the core doesn't count
        return 0


def fresh_words(n):
    """The words under (or after) a count: "of them new 56" — "" for none."""
    from ...i18n import _
    return _("fresh_of_them", n=n) if n else ""


def slow_words(view):
    """Slow mode on: "slow · next at 14:30" for a status line; "" when off (or unknown)."""
    import time
    try:
        nxt = view.next_round() if view.slow_minutes() else None
    except Exception:  # noqa: BLE001 — a core without slow mode (an old fake)
        return ""
    if not nxt:
        return ""
    from ...i18n import _
    return _("slow_on_short", time=time.strftime("%H:%M", time.localtime(nxt)))


def poll_words(view, now=None):
    """How fresh the lanes are, for a status line: "⟳ updating the lanes…" while a
    round goes on, "⚠ no answer from the server since 14:20" when rounds fail,
    "updated 14:32" otherwise; "" before the first round or without a core that says."""
    import time
    try:
        if not _ui_on(view, "poll_state"):
            return ""
        st = view.poll_state() or {}
    except Exception:  # noqa: BLE001 — a core without it (an old fake)
        return ""
    if not isinstance(st, dict):
        return ""
    from ...i18n import _
    ok = st.get("ok_at")
    if not isinstance(ok, (int, float)):
        ok = None
    at = time.strftime("%H:%M", time.localtime(ok)) if ok else ""
    if st.get("failing"):
        return _("poll_failing", time=at) if ok else _("poll_failing_never")
    if st.get("busy"):
        return _("poll_busy")
    return _("poll_ok", time=at) if ok else ""


def polling(view):
    """A poll round on right now (the curtain's opossum swings)."""
    try:
        st = view.poll_state() or {}
    except Exception:  # noqa: BLE001 — a core that doesn't say
        return False
    return bool(isinstance(st, dict) and st.get("busy"))


def status_words(view):
    """The status line's freshness and slow mode together: "updated 14:32 · slow ·
    next at 14:45"."""
    return " · ".join(x for x in (poll_words(view), slow_words(view)) if x)


def counts(view, names, quick=False):
    return {name: count(view, name, quick) for name in names}


def icon_total(view, cfg, numbers):
    """What the tray / launcher icon says: the lanes ui.icon_count chose."""
    return sum(n for name, n in numbers.items()
               if view.lane_chosen(name, cfg["ui"]["icon_count"],
                                   cfg["ui"].get("icon_count_except", []), "icon_count"))


def badge_kind(view, name):
    """The colour of a lane's count, by its rule (`badge`): "hot" — to answer (replies
    to me), "quiet" — no hurry (bots, activity), "normal". Every interface's sidebar:
    the windows kept it by the lanes' names, twice, and the web page had none (29.10)."""
    lane = view.lane_by_name.get(name)
    return getattr(lane, "badge", "") or "normal"


def badge_text(n):
    return str(n) if n < 1000 else "999+"


def folded(view):
    """The sections folded away."""
    return set(view.get_state("folded_groups") or [])


def fold(view, group, on=None):
    """Fold a section (on=None: the other way round); returns whether it is folded."""
    now = folded(view)
    on = (group not in now) if on is None else bool(on)
    (now.add if on else now.discard)(group)
    view.set_state("folded_groups", sorted(now))
    return on


def strip(view, cfg, names, unread):
    """The phone's strip of lanes over a lane (phone.lane_strip): [{"name", "icon",
    "main"}] in order — first the main ones: your tiles (phone's pinned, sync.tiles) in
    their order, or, none pinned, the set's lanes that have a picture of their own (Home,
    mentions, replies, threads… — iconpack.lane_picture), in the set's order; then, after
    a line, every other lane read through that has news now. names: every lane in the
    set's order; unread: {name: count}. One rule for the strip, the tiles and the counts
    (09.11: tags in sight, Home a few gestures away). Browsed lanes stay out (nothing to
    catch up on), except a tile you pinned."""
    from .. import iconpack
    pinned = [n for n in (view.pinned_tiles() if hasattr(view, "pinned_tiles") else ())
              if n in names]

    def picture(name):
        icon = view.lane_icon(name) if hasattr(view, "lane_icon") else None
        return iconpack.lane_picture(name, icon) or ""
    if pinned:
        main = pinned
    else:
        main = [n for n in names if hub_kind(view, n) != "browse"
                and picture(n) not in ("", "list")]
    shown = set(main)
    rest = [n for n in names if n not in shown and hub_kind(view, n) != "browse"
            and (unread.get(n) or 0) > 0]
    return ([{"name": n, "icon": picture(n), "main": True} for n in main] +
            [{"name": n, "icon": picture(n), "main": False} for n in rest])


def width(view, cfg):
    """The sidebar's width: ui.sidebar_width, or the width it was dragged to while the
    config said the same (the windows remember it; GTK stood at 272 whatever it said)."""
    want = max(180, int((cfg.get("ui") or {}).get("sidebar_width", 272) or 272))
    got = view.get_state("sidebar_width")
    if isinstance(got, dict) and got.get("cfg") == want and isinstance(got.get("width"), int):
        return got["width"]
    return want


def width_dragged(view, cfg, px):
    """The sidebar's edge dragged to px: kept for the next start, while ui.sidebar_width
    stays what it is."""
    want = max(180, int((cfg.get("ui") or {}).get("sidebar_width", 272) or 272))
    view.set_state("sidebar_width", {"cfg": want, "width": int(px)})
