"""Which of the post editor's own controls are drawn, and when its character counter is,
without a toolkit: post.editor_parts lists the controls (📎 ☺ 📊 ⚠, who sees it, the
language, the title strip of the inline editor, ⋯, the general tips under the text),
post.char_counter says when the count by the text shows. Every interface asks here, so a
word left out is gone from all of them; dropping a file into the text, ":name:" completion
and Esc are not controls and stay.

    if editorparts.part_on(cfg, "poll"): ...
    if editorparts.counter_shown(cfg, c): ...
    warning = editorparts.over_warning(cfg, c)
"""

from __future__ import annotations

from ...i18n import _

NEAR = 0.8  # post.char_counter = "near": the count shows from this share of the limit


def part_words(cfg):
    """The words post.editor_parts lists, in its order; unknown ones left out."""
    from ...core.config import EDITOR_PARTS
    return [w for w in (cfg.get("post") or {}).get("editor_parts", EDITOR_PARTS)
            if w in EDITOR_PARTS]


def part_on(cfg, name):
    """Is this control of the editor drawn?"""
    return name in part_words(cfg)


def counter_shown(cfg, c):
    """Is the count (120 / 500) drawn? c: compose.count()'s Count. "always": yes; "near":
    from 80 % of the limit, over it, and when a chain splits the text into parts; "off":
    never (over_warning says when the text is too long)."""
    mode = (cfg.get("post") or {}).get("char_counter", "always")
    if mode == "off":
        return False
    if mode == "near":
        return c.over or c.parts > 1 or c.n >= NEAR * c.limit
    return True


def over_warning(cfg, c):
    """The line about a text over the server's limit, for when the count itself is not
    drawn ("" — nothing to say: it is in range, or the count is there to say it)."""
    if not c.over or counter_shown(cfg, c):
        return ""
    return _("over_limit", extra=c.n - c.limit, n=c.n, limit=c.limit)
