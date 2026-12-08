"""Which parts of a post's card are drawn, without a toolkit: ui.post_parts lists them
(the author's picture, the @handle, the time, the unread mark, the #abc, the "→ account",
the emoji reactions, "you replied" and the conversation line), ui.visibility_mark says on
which posts the mark of who sees one stands. Every interface asks here, so a part left
out is gone from all of them; where a theme also has a say (its [shape] card_avatars,
unread_mark, short_id) a part is drawn when both allow.

    if cardparts.part_on(cfg, "handle"): ...
    if cardparts.visibility_shown(cfg, post.visibility): ...
"""

from __future__ import annotations


def part_words(cfg):
    """The words ui.post_parts lists, in its order; unknown ones left out."""
    from ...core.config import POST_PARTS
    return [w for w in (cfg.get("ui") or {}).get("post_parts", POST_PARTS)
            if w in POST_PARTS]


def part_on(cfg, name, shape=None):
    """Is this part of the card drawn? shape: the theme's [shape], for the part a theme
    can also leave out (the avatar: card_avatars false or a size of 0)."""
    if name not in part_words(cfg):
        return False
    if name == "avatar" and shape is not None:
        return bool(shape.get("card_avatars", True)) and bool(shape.get("avatar", 40))
    return True


def visibility_shown(cfg, visibility):
    """Is the mark of who sees the post (the icon or the word) drawn on a post of this
    visibility (ui.visibility_mark: "always", "private" — all but "public", "off")?"""
    want = (cfg.get("ui") or {}).get("visibility_mark", "always")
    if want == "off":
        return False
    return want != "private" or visibility != "public"


def far_note(cfg, m):
    """The words for an attachment my server didn't fetch (GoToSocial: too big), which plays
    from the author's server (media.far_mark); "" when it is on mine or the mark is off."""
    if not getattr(m, "far", "") or not (cfg.get("ui") or {}).get("far_mark", True):
        return ""
    from ...i18n import _
    why = m.far.lower()
    big = any(w in why for w in ("size", "too large", "too big", "limit"))
    return _("media_far_big" if big else "media_far")


def size_words(n):
    """A file's size in words: "340 KB", "12 MB", "1.4 GB"; "" - not known."""
    from ...i18n import _
    if not n or n < 0:
        return ""
    if n < 1 << 20:
        return f"{max(round(n / 1024), 1)} {_('size_kb')}"
    if n < 1 << 30:
        mb = n / (1 << 20)
        return f"{mb:.1f} {_('size_mb')}" if mb < 10 else f"{round(mb)} {_('size_mb')}"
    return f"{n / (1 << 30):.1f} {_('size_gb')}"


def stand_in_words(cfg, m):
    """The words of the grey stand-in of a video with no picture: "▶ video · 12 MB" and
    what a click does under it; every interface says the same."""
    from ...i18n import _
    size = size_words(getattr(m, "bytes", 0))
    return ("▶ " + _("media_" + m.kind) + (" · " + size if size else "") + "\n"
            + click_words(cfg))


def click_words(cfg):
    """What a click on a video without a still frame does, under its "▶ video": plays it
    here (ui.video_player = "internal") or opens it in the browser."""
    from ...i18n import _
    internal = (cfg.get("ui") or {}).get("video_player", "internal") == "internal"
    return _("media_click_play" if internal else "media_click")
