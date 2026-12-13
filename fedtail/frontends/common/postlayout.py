"""A post's body as its author laid it out, without a toolkit (feed.inline_images).

`Post.blocks` holds the text cut at the pictures the author put between paragraphs
(core/inline.py). Every interface draws the same thing from here: the parts in order
(a stretch of text, a picture), the media the blocks did not place (the grid under them),
and the list the viewer pages through — the pictures in reading order, so a click on any
of them opens it at its own place among all.

    lay = postlayout.layout(post, translated=False)
    if lay is None: ...             # no blocks: the text and the grid, as ever
    for part in lay.parts: ...      # Part.kind "text" (html) or "image" (media)
    grid = lay.loose                # what is left for the grid
    show_images(lay.viewer, lay.viewer.index(media))
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ...model import loose_media
from .lane import true_kind


@dataclass(frozen=True, slots=True)
class Part:
    kind: str            # "text" | "image"
    html: str = ""       # text
    media: object = None  # image: a Media, the author's alt in it, its kind told true


@dataclass(frozen=True, slots=True)
class Layout:
    parts: tuple
    loose: tuple         # the media the grid still draws
    viewer: tuple        # the pictures to page through: the blocks' in order, then the grid's


def layout(post, translated=False):
    """The post's parts, or None when it is drawn the old way: no blocks, or a translation
    shown (it replaces the whole text, so the author's layout can't stand)."""
    if translated or not post.blocks:
        return None
    parts = []
    for b in post.blocks:
        if b.kind == "text":
            if b.html.strip():
                parts.append(Part("text", html=b.html))
        elif b.kind == "image" and b.media is not None:
            m = true_kind(b.media)
            if b.alt and b.alt != m.alt:  # the author's words over the server's
                m = replace(m, alt=b.alt)
            parts.append(Part("image", media=m))
    if not any(p.kind == "image" for p in parts):
        return None
    loose = tuple(true_kind(m) for m in loose_media(post))
    viewer = tuple(p.media for p in parts if p.kind == "image" and p.media.kind == "image") + \
        tuple(m for m in loose if m.kind == "image")
    return Layout(tuple(parts), loose, viewer)
