"""Small helpers over Mastodon status/account dicts. No I/O."""

import re

from ..model.text import (  # noqa: F401 — they live with the model now
    FOLLOWED_RE,
    chain_parts,
    collapse_tag_stuffing,
    full_handle,
    hard_breaks,
    html_to_text,
    note_followed,
    note_text,
    note_with_followed,
    without_quote_fallback,
)
from .proto import raw

# from most open to most closed
VISIBILITIES = ["public", "unlisted", "private", "direct"]


def real(st):
    """The status itself, or the one it boosts."""
    return raw.real(st)


def id_after(a, b):
    """Is id a newer than id b? Mastodon ids are numbers in text, GoToSocial's are ULIDs
    of one length: both compare as numbers or as text of equal length."""
    if a.isdigit() and b.isdigit():
        return int(a) > int(b)
    if len(a) != len(b):
        return len(a) > len(b)
    return a > b


_WHO = {"everyone": ["public"], "followers": ["author", "followers", "mentioned"],
        "following": ["author", "following", "mentioned"], "mentioned": ["author", "mentioned"],
        "me": ["author"]}


def interaction_policy(post_cfg):
    """GoToSocial's interaction policy for a new post from post.who_can_reply / _boost /
    _like; None when all three are left to the account's settings."""
    out = {}
    for key, field in (("who_can_reply", "can_reply"), ("who_can_boost", "can_reblog"),
                       ("who_can_like", "can_favourite")):
        who = post_cfg.get(key) or ""
        if who in _WHO:
            out[field] = {"always": list(_WHO[who]), "with_approval": []}
    return out or None


def snippet(st, n=160):
    st = real(st)
    t = re.sub(r"\s+", " ", html_to_text(st.get("content", "")))
    if not t and raw.warning(st):
        t = raw.warning(st)
    if not t and raw.media(st):
        t = f"[{len(raw.media(st))} × media]"
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"





def norm_acct(acct):
    return (acct or "").lower().lstrip("@")


def is_bot(account, extra_bots=()):
    if account.get("bot"):
        return True
    return norm_acct(raw.handle(account)) in {norm_acct(b) for b in extra_bots}


def is_comment_to_me(st, me_id):
    """A reply to my post or my comment, written by somebody else."""
    return bool(st) and raw.reply_to_author(st) == me_id \
        and st["account"]["id"] != me_id


def narrower(a, b):
    """The more restrictive of two visibilities."""
    ia = VISIBILITIES.index(a) if a in VISIBILITIES else 2
    ib = VISIBILITIES.index(b) if b in VISIBILITIES else 2
    return VISIBILITIES[max(ia, ib)]


def reply_mentions(parent, my_acct):
    """'@author @others ' prefix for a reply: no me, no duplicates."""
    me = norm_acct(my_acct)
    seen, out = set(), []
    accts = [raw.handle(parent["account"])] + [raw.handle(m)
                                               for m in parent.get("mentions", [])]
    for acct in accts:
        a = norm_acct(acct)
        if a == me or a in seen:
            continue
        seen.add(a)
        out.append("@" + acct)
    return " ".join(out) + " " if out else ""


LONG_TYPES = ("Article", "Page", "Event", "Note", "Question", "Video")


def long_form_of(obj):
    """The whole of an ActivityPub object as its server keeps it (an Article, a Page, an
    Event): {"type", "name", "summary", "content", "url", "start", "end", "location"},
    or None when it isn't one. Your server may show only a title and a link of it."""
    if not isinstance(obj, dict):
        return None
    if obj.get("type") in ("Create", "Update") and isinstance(obj.get("object"), dict):
        obj = obj["object"]
    kind = obj.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k in LONG_TYPES), kind[0] if kind else None)
    if kind not in LONG_TYPES:
        return None

    def text(key):
        v = obj.get(key)
        if not v and isinstance(obj.get(key + "Map"), dict):
            v = next(iter(obj[key + "Map"].values()), "")
        return v if isinstance(v, str) else ""

    url = obj.get("url")
    if isinstance(url, list):
        url = next((u.get("href") if isinstance(u, dict) else u for u in url
                    if (u.get("mediaType", "text/html") if isinstance(u, dict) else True)
                    == "text/html"), None) or (url[0] if url else None)
    if isinstance(url, dict):
        url = url.get("href")
    place = obj.get("location")
    if isinstance(place, list):
        place = place[0] if place else None
    where = ""
    if isinstance(place, dict):
        addr = place.get("address")
        if isinstance(addr, dict):
            addr = ", ".join(str(addr[k]) for k in ("streetAddress", "postalCode",
                                                    "addressLocality", "addressCountry")
                             if addr.get(k))
        where = ", ".join(x for x in (place.get("name"), addr) if isinstance(x, str) and x)
    elif isinstance(place, str):
        where = place
    return {"type": kind, "name": text("name"), "summary": text("summary"),
            "content": text("content"), "url": url or obj.get("id") or "",
            "start": obj.get("startTime") or "", "end": obj.get("endTime") or "",
            "location": where}


def send_key(me_id, text, reply_to, visibility, spoiler, more=""):
    """The Idempotency-Key of a post: the same post to the same place gives the same key,
    so sending it again after a lost answer gives back the post already made (Mastodon
    keeps keys for an hour) rather than a second one. `more`: what else makes it the same
    post — its pictures as files (uploaded anew, with new ids, on every try), poll,
    sensitive, quote, language: the same words with another picture are another post,
    not the one made before (21.11: a redraft to change a picture got "sent", nothing)."""
    import hashlib
    joined = "\x1f".join(str(x or "") for x in (me_id, reply_to, visibility, spoiler, text,
                                                 more))
    return "fedtail-" + hashlib.sha256(joined.encode("utf-8")).hexdigest()[:40]


_WORD = re.compile(r"\w{3,}")


def looks_sent(status, text, reply_to, since, slack_s=120, media=None, cw=None):
    """Is this (one of my latest posts) the one I just tried to send: the same parent,
    made since then (give or take the clocks), with the words of the text? The server
    turns markdown and mentions into HTML, so words are compared, not the text; a short
    text word for word. media, cw: how many pictures it had, its warning (None: not
    compared). In doubt it isn't: a post taken for another is lost with its draft."""
    from datetime import datetime
    st = status or {}
    if raw.boosted(st) or (raw.reply_to(st) or None) != (reply_to or None):
        return False
    try:
        made = datetime.fromisoformat(st.get("created_at", "").replace("Z", "+00:00"))
    except ValueError:
        return False
    if made.timestamp() < since - slack_s:
        return False
    if media is not None and len(raw.media(st)) != media:
        return False

    def fold(s):
        return (s or "").casefold().replace("ё", "е")

    def bare(s):  # without names and links: the server writes those its own way
        return re.sub(r"(@\S+|https?://\S+|\b[\w.-]+\.\w+/\S*)", " ", s)
    if cw is not None and fold(raw.warning(st)).split() != fold(cw).split():
        return False
    hay = fold(html_to_text(st.get("content", "")))
    links = re.findall(r"https?://([^\s)\]>]+)", fold(text))
    if any(x[:20] not in hay for x in links):
        return False
    mine, theirs = (re.findall(r"\w+", bare(x)) for x in (fold(text), hay))
    if len(mine) < 4:
        if mine or theirs:
            return mine == theirs
        return "".join(bare(fold(text)).split()) == "".join(bare(hay).split())  # emoji alone

    def share(a, b):
        return sum(w in b for w in a) / max(1, len(a))
    return share(mine, set(theirs)) >= 0.8 and share(theirs, set(mine)) >= 0.8
