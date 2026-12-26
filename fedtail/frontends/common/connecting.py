"""A connect that failed, as every interface says it and does about it: a token the
server no longer takes — log in anew; anything else (a server slow to answer, no network)
— said, and tried again in a while. The phone showed "the core didn't start" for one slow
answer and stayed there (23.11); the windows tried again in 20 s — server.retry_seconds
now."""

from __future__ import annotations

from ...core.auth import refuses_token
from ...i18n import _

AGAIN_SECONDS = 20


def trouble(err, cfg=None):
    """What a failed Core.connect() means. err: the exception or its text; cfg: the
    config (server.retry_seconds — how long till the next try; without it AGAIN_SECONDS).

    Returns:
        {"relogin": True, "text": …} — the token is refused (Core.token_refused asked
        again and again): the login from scratch; or {"relogin": False, "text": …,
        "again": seconds} — said, and connected again after that many seconds.
    """
    err = str(err)
    if refuses_token(err):
        return {"relogin": True, "text": _("auth_failed"), "again": 0}
    again = ((cfg or {}).get("net") or {}).get("retry_seconds", AGAIN_SECONDS)
    # (the config's check keeps it at 5 s and more: core/config.py MINIMUM)
    return {"relogin": False, "text": _("server_down", err=err),
            "again": again or AGAIN_SECONDS}


def start_words(core):
    """What a start waits for now, in words, for a starting screen (the phone's opossum):
    the core being made, the server connected to, the lanes' first round — which source
    it asks, of how many ("Getting the lanes: Home (3 of 12)…"). core: None while it is
    being made. 13.12, the author: one "loading the lanes…" stood over all of it."""
    if core is None:
        return _("start_core")
    if getattr(core, "me", None) is None:
        server = (getattr(core, "auth", None) or {}).get("server", "")
        return _("start_connect", server=server.split("://", 1)[-1].rstrip("/") or "…")
    try:
        at = (core.poll_state() or {}).get("at")
    except Exception:  # noqa: BLE001 — a core that doesn't say: the plain words
        at = None
    if not at or not at.get("of"):
        return _("first_poll")
    source = str(at.get("source") or "")
    lane = next((x for x in getattr(core, "lanes", ()) if x.source == source), None)
    title = ""
    if lane is not None:
        try:
            title = core.lane_title(lane.name)
        except Exception:  # noqa: BLE001 — a lane without a title: no name then
            title = ""
    n, of = int(at.get("done", 0)) + 1, int(at["of"])
    return _("start_lanes", lane=title, n=n, of=of) if title and title != lane.name \
        else _("start_lanes_plain", n=n, of=of)
