"""A Mastodon server's status and account objects, read by what a thing is rather than
by Mastodon's name for it: the core keeps what the server gave (the store's raw JSON) and
asks it through these — ``raw.reply_to(st)``, not ``st["in_reply_to_id"]`` — so that its
own logic names no field of this protocol (docs/en/dev/protocols.md, stage 7). Another
protocol brings a module of the same functions over its own objects.

Only what Mastodon calls differently from everyone is here; what every protocol has under
one name — an id, the account, the text, who sees it, when — the core reads as it is.
No I/O, no state."""

import re

from ...model.text import unescape as _unescape

# ---- a status ------------------------------------------------------------------------

def scheduled(st):
    """A post waiting for its time → (what an editor holds of it: text, cw, visibility,
    language, sensitive, poll; the post it answers; the one it quotes; how many pictures)."""
    p = st.get("params") or {}
    poll = p.get("poll") if isinstance(p.get("poll"), dict) else None
    reply, quote = p.get("in_reply_to_id"), p.get("quoted_status_id")
    return ({"text": str(p.get("text") or ""), "cw": str(p.get("spoiler_text") or ""),
             "visibility": p.get("visibility") or "", "language": p.get("language") or None,
             "sensitive": bool(p.get("sensitive")),
             "poll": poll and {"options": [str(o) for o in poll.get("options") or ()],
                               "expires_in": int(poll.get("expires_in") or 86400),
                               "multiple": bool(poll.get("multiple"))}},
            str(reply) if reply else None, str(quote) if quote else None,
            len(st.get("media_attachments") or p.get("media_ids") or ()))


def poll_again(st):
    """A post's poll as an editor takes it — options, how long it ran, one or several;
    None without one."""
    p = st.get("poll")
    if not isinstance(p, dict) or not p.get("options"):
        return None
    from datetime import datetime
    try:
        made, ends = (datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp()
                      for t in (st.get("created_at"), p.get("expires_at")))
        lasts = max(300, round(ends - made))
    except ValueError:  # one without an end
        lasts = 86400
    return {"options": [str(o.get("title") or "") for o in p["options"] if isinstance(o, dict)],
            "expires_in": lasts, "multiple": bool(p.get("multiple"))}


def boosted(st):
    """The post this one boosts (the whole object), or None — it is a post itself."""
    return st.get("reblog")


def real(st):
    """The post itself: the boosted one for a boost."""
    return st.get("reblog") or st


def with_boosted(st, inner):
    """The same boost around another copy of its post."""
    return dict(st, reblog=inner)


def reply_to(st):
    """The id of the post this one answers, or None."""
    return st.get("in_reply_to_id")


def reply_to_author(st):
    """The id of the account this one answers, or None."""
    return st.get("in_reply_to_account_id")


def warning(st):
    """The content warning's words ("" — none)."""
    return st.get("spoiler_text") or ""


def says_warning(obj):
    """Does the object say anything of a warning at all (even "none")? A post's source
    from a server that gives no warning with it doesn't."""
    return "spoiler_text" in (obj or {})


def media(st):
    """The attachments, as the server gave them ([] — none)."""
    return st.get("media_attachments") or []


def media_preview(m):
    """An attachment's small picture."""
    return m.get("preview_url")


def media_remote(m):
    """An attachment's address on its author's server."""
    return m.get("remote_url")


VIDEO_EXT = (".mp4", ".webm", ".mov", ".m4v", ".mkv", ".ogv")


def _ext(url):
    path = str(url or "").split("?", 1)[0].split("#", 1)[0].lower().rsplit("/", 1)[-1]
    return "." + path.rsplit(".", 1)[1] if "." in path else ""


def video_name(url):
    """Does the file's name say it is a video?"""
    return _ext(url) in VIDEO_EXT


def media_unseen(m):
    """The address on the author's server of an attachment fedtail can't draw as it is —
    one the server called unknown (a video too big for it, a type it doesn't take; a
    file with a video's name or no extension), or a video with no picture — else ""."""
    remote = (media_remote(m) if isinstance(m, dict) else "") or ""
    if not remote.startswith("https://"):
        return ""
    kind = m.get("type")
    if kind in ("video", "gifv"):
        pic = media_preview(m) or ""
        return remote if not pic or pic in (remote, m.get("url")) else ""
    if kind == "unknown" or not kind:
        return remote if _ext(remote) in VIDEO_EXT + ("",) else ""
    return ""


def media_with(m, info):
    """The attachment as a video with what the author's server told of it (info: kind,
    preview, duration, width, height, blurhash — what is known of it, none of it needed)."""
    out = dict(m)
    if info.get("kind") == "video" and out.get("type") in ("unknown", None, ""):
        out["type"] = "video"
    if not out.get("url"):
        out["url"] = media_remote(m)
    if info.get("preview") and not media_preview(out):
        out["preview_url"] = info["preview"]
    if info.get("blurhash") and not out.get("blurhash"):
        out["blurhash"] = info["blurhash"]
    if info.get("bytes") and not out.get("_fedtail_bytes"):
        out["_fedtail_bytes"] = info["bytes"]  # the file's size, for the stand-in's words
    meta = dict(out.get("meta") or {})
    size = dict(meta.get("original") or {})
    for key in ("duration", "width", "height"):
        if info.get(key) and not size.get(key):
            size[key] = info[key]
    if size:
        meta["original"] = size
        out["meta"] = meta
    return out


def media_urls(m):
    """Every address an attachment is known by: here, on its author's server, its preview."""
    return [u for u in (m.get("url"), m.get("remote_url"), m.get("preview_url"))
            if isinstance(u, str) and u]


def media_id(m):
    """An attachment's id."""
    return str(m.get("id") or "")


def media_is_image(m):
    """Is the attachment a picture?"""
    return m.get("type") in ("image", "gifv")


def edited_at(st):
    """When the post was last edited ("" — never)."""
    return st.get("edited_at") or ""


def boost_like(sid):
    """A LIKE pattern (ESCAPE '\\') for the stored boosts of the post: its text holds the
    boosted post starting with its id, as the server writes it."""
    esc = str(sid).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return '%"reblog": {"id": "' + esc + '"%'


INLINE = "fedtail_inline"  # ours: what fedtail keeps with a post (core/inline.py)


def inline(st):
    """The pictures-in-the-text fedtail fetched for this post, or None."""
    got = st.get(INLINE)
    return got if isinstance(got, dict) else None


CHANNEL = "channel:"  # Friendica's channels among its lists (foryou, discover…)
ANTENNA = "antenna:"  # ours: a GtS++ antenna among my lists, by its id (protocols/gtspp)


def is_antenna(lst):
    """Is this one of my lists an antenna (GtS++: a lane of people, servers, tags and
    words, not a list of people to read apart)?"""
    return isinstance(lst, dict) and str(lst.get("id", "")).startswith(ANTENNA)


def _n(v):
    try:
        return max(0, int(v))
    except (TypeError, ValueError, OverflowError):
        return 0


def delivery(doc):
    """A post's delivery report (GtS++'s gtspp_delivery_report) in fedtail's words:
    {enabled, servers, delivered, pending, failed, skipped, hosts: [{host, delivered,
    pending, failed, skipped, error}]} — the hosts that failed first."""
    doc = doc if isinstance(doc, dict) else {}
    hosts = []
    for h in doc.get("hosts") or ():
        if not isinstance(h, dict) or not h.get("host"):
            continue
        hosts.append({"host": str(h["host"])[:200], "delivered": _n(h.get("delivered")),
                      "pending": _n(h.get("pending")), "failed": _n(h.get("failed")),
                      "skipped": str(h.get("skipped") or ""),
                      "error": str(h.get("last_error") or "")[:300]})
    hosts.sort(key=lambda h: (-h["failed"], -h["pending"], h["host"]))
    return {"enabled": doc.get("enabled") is not False, "servers": _n(doc.get("servers")),
            "delivered": _n(doc.get("delivered")), "pending": _n(doc.get("pending")),
            "failed": _n(doc.get("failed")), "skipped": _n(doc.get("skipped")),
            "hosts": hosts}


def friend_request_id(n):
    """A notification of a friend request (GtS++): the request's own id, or ""."""
    fr = n.get("gtspp_friend_request") if isinstance(n, dict) else None
    return str(fr.get("id") or "") if isinstance(fr, dict) else ""


def inline_marked(st):
    """Does my server show this post's pictures in its text already (GtS++: the content
    holds them as <img>, the attachments shown there are marked `gtspp_inline`)?"""
    return any(isinstance(m, dict) and m.get("gtspp_inline") is True for m in media(st))


def content(st):
    """A post's text as my server gives it (HTML)."""
    got = st.get("content")
    return got if isinstance(got, str) else ""


def with_inline(st, data):
    """The same status with that (None — without)."""
    out = {k: v for k, v in st.items() if k != INLINE}
    if data is not None:
        out[INLINE] = data
    return out


def with_media(st, media):
    """The same status with these attachments."""
    return dict(st, media_attachments=media)


def media_infos(doc):
    """What a post's own server says of its attachments, from the post as its public API
    gives it: [(addresses, info)] — the addresses an attachment goes by (its copy's and
    its original's), and what is known of it (see media_with)."""
    out = []
    for m in (doc or {}).get("media_attachments") or ():
        if not isinstance(m, dict):
            continue
        size = (m.get("meta") or {}).get("original") or {}
        info = {"kind": "video" if m.get("type") in ("video", "gifv") else "",
                "preview": m.get("preview_url") or "", "blurhash": m.get("blurhash") or "",
                "duration": size.get("duration") or 0, "width": size.get("width") or 0,
                "height": size.get("height") or 0}
        out.append(((m.get("url"), m.get("remote_url")), info))
    return out


def liked(st):
    """Did I like it?"""
    return bool(st.get("favourited"))


def shared(st):
    """Did I boost it?"""
    return bool(st.get("reblogged"))


def marked(st, liked=None, shared=None):
    """The same status with my like / boost set (None — as it is)."""
    out = dict(st)
    if liked is not None:
        out["favourited"] = bool(liked)
    if shared is not None:
        out["reblogged"] = bool(shared)
    return out


def disliked(st):
    """Did I dislike it (Friendica)?"""
    return bool((st.get("friendica") or {}).get("disliked"))


def dislikes(st):
    """How many dislikes the server counts (Friendica); 0 — none or not said."""
    f = st.get("friendica")
    return _n(f.get("dislikes_count")) if isinstance(f, dict) else 0


def with_disliked(st, on, count=None):
    """The same status with my dislike set; count — the number of dislikes (None: as it
    is, moved by one when the mark changes)."""
    out = dict(st)
    f = dict(out.get("friendica") or {})
    was = bool(f.get("disliked"))
    n = int(f.get("dislikes_count") or 0) if count is None else int(count)
    if count is None and was != bool(on):
        n = max(0, n + (1 if on else -1))
    f["disliked"], f["dislikes_count"] = bool(on), n
    out["friendica"] = f
    return out


def platform(st):
    """The software the post comes from when the server says (Friendica does: its
    "platform"), one lower-case word; "" — it doesn't."""
    word = str((st.get("friendica") or {}).get("platform") or "").split()
    return word[0].lower() if word else ""


def author_host(st):
    """The host the post's author lives on (from the profile's address, else acct)."""
    from urllib.parse import urlsplit
    acc = st.get("account") or {}
    host = (urlsplit(str(acc.get("url") or "")).hostname or "").lower()
    if not host and "@" in str(acc.get("acct") or ""):
        host = str(acc["acct"]).rsplit("@", 1)[1].lower()
    return host


def replies(st):
    """How many direct replies the server counts (None — it doesn't say)."""
    return st.get("replies_count")


def shares(st):
    """How many boosts the server counts."""
    return st.get("reblogs_count")


def likes(st):
    """How many likes the server counts."""
    return st.get("favourites_count")


def with_counts(st, replies=None, shares=None, likes=None):
    """The same status with these counts set (None — as it is)."""
    out = dict(st)
    for key, value in (("replies_count", replies), ("reblogs_count", shares),
                       ("favourites_count", likes)):
        if value is not None:
            out[key] = value
    return out


# what of a status changes while it stands in a lane: its numbers and my marks on it
COUNTED = ("replies_count", "reblogs_count", "favourites_count", "quotes_count",
           "favourited", "reblogged", "bookmarked", "muted", "pinned", "friendica")


def reactions_of(st):
    """A status's emoji reactions as its server gives them (Fedibird's top-level list,
    else Pleroma's), to compare two copies."""
    got = st.get("emoji_reactions") if isinstance(st, dict) else None
    if not isinstance(got, list):
        got = ((st or {}).get("pleroma") or {}).get("emoji_reactions") \
            if isinstance(st, dict) else None
    return got if isinstance(got, list) else []


# …and the two of them another server's own copy says better
SHARED_AND_LIKED = ("favourites_count", "reblogs_count")

# a status's fields that hold another object's id, besides its own, its account's and
# its mentions' (the window of several accounts marks every id with whose it is)
ID_FIELDS = ("in_reply_to_id", "in_reply_to_account_id")


def light(st):
    """As little of a status as tells which post it is and which it boosts."""
    inner = st.get("reblog")
    return {"id": st["id"], "reblog": {"id": inner["id"]}} if inner else {"id": st["id"]}


def is_account(obj):
    """Is this object an account (not a status, not a relationship)?"""
    return isinstance(obj, dict) and "acct" in obj and "id" in obj


# the same things as SQLite's JSON paths, for the store's own questions
SQL_BOOSTED_ID = "$.reblog.id"
SQL_REPLY_TO = "$.in_reply_to_id"
SQL_AUTHOR_ID = "$.account.id"
SQL_HANDLE = "$.account.acct"
SQL_NAME = "$.account.display_name"
# the posts a post leads to besides its parent: the one it boosts, the one it quotes
SQL_LEADS = ("$.reblog.id", "$.quote.quoted_status_id", "$.quote.quoted_status.id",
             "$.quote_id")
# a link card's address and title: the boosted post's first, else its own
SQL_CARD_URL = ("$.reblog.card.url", "$.card.url")
SQL_CARD_TITLE = ("$.reblog.card.title", "$.card.title")

# ---- an account ----------------------------------------------------------------------


def handle(acc):
    """user, or user@host for someone of another server ("" — unknown)."""
    return (acc or {}).get("acct") or ""


def name(acc):
    """The name they show ("" — none set)."""
    return (acc or {}).get("display_name") or ""


def posts_count(acc):
    return (acc or {}).get("statuses_count")


def followers_count(acc):
    return (acc or {}).get("followers_count")


def following_count(acc):
    return (acc or {}).get("following_count")


# an account as a roster keeps it: who they are, their face, how busy
ROSTER_KEPT = ("id", "username", "acct", "display_name", "avatar", "avatar_static",
               "url", "uri", "emojis", "bot", "note", "locked", "created_at",
               "last_status_at", "statuses_count", "followers_count", "following_count")

# an account as "who went" keeps it between two looks at my followers
FOLLOWER_KEPT = ("id", "acct", "username", "display_name", "url", "avatar",
                 "avatar_static", "bot")


def account(aid, handle="", username="", name="", **more):
    """An account made here, in the server's shape — the one behind a row fedtail tells
    itself (a new release, a device that joined, a server that went) or an RSS feed."""
    return {"id": aid, "acct": handle, "username": username, "display_name": name, **more}


def post(sid, author, content, created_at, url="", uri="", **more):
    """A post made here (an RSS item), in the server's shape: public, nobody's reply, no
    warning, no attachments, every count at nought, nothing of mine on it."""
    return {"id": sid, "account": author, "in_reply_to_id": None,
            "in_reply_to_account_id": None, "created_at": created_at,
            "visibility": "public", "content": content, "spoiler_text": "",
            "sensitive": False, "mentions": [], "tags": [], "media_attachments": [],
            "replies_count": 0, "favourites_count": 0, "reblogs_count": 0,
            "favourited": False, "reblogged": False, "url": url, "uri": uri, **more}


def source(text, warning=""):
    """What I typed for a post, in the shape the server gives its source in."""
    return {"text": text, "spoiler_text": warning}


# ---- a translation (what the server's translator answers, and ours in its shape) --------

def translation(content, warning="", **more):
    """A post's translation: its text and its warning's words, with what else is known
    (the language found, who translated)."""
    return {"content": content, "spoiler_text": warning, **more}


def translated_warning(done):
    """The warning's words in a translation ("" — none, or not translated)."""
    return (done or {}).get("spoiler_text") or ""


def with_translation(st, done):
    """The post with its text (and its warning, when translated) from a translation."""
    out = dict(st, content=done.get("content") or st.get("content") or "")
    if translated_warning(done):
        out["spoiler_text"] = translated_warning(done)
    return out


# ---- a push subscription -----------------------------------------------------------------

# what a push subscription is told about: everything the activity shows
PUSH_ALERTS = {"mention": True, "status": True, "reblog": True, "follow": True,
               "follow_request": True, "favourite": True, "poll": True, "update": True}


# ---- what the rules ask (core/atoms.py) --------------------------------------------------

# the server's notification type (and the types fedtail tells itself) → the rules' event
EVENT_OF = {"favourite": "favourite", "reblog": "reblog", "follow": "follow",
            "follow_request": "follow_request", "poll": "poll", "update": "update",
            "status": "status", "quote": "quote", "quoted_update": "quoted_update",
            "pending.reply": "pending", "pending.favourite": "pending",
            "pending.reblog": "pending", "admin.sign_up": "admin", "admin.report": "admin",
            "severed_relationships": "severed", "moderation_warning": "warning",
            "annual_report": "annual_report", "fedtail.followed": "i_followed",
            "fedtail.unfollow": "unfollow", "fedtail.gone": "gone", "fedtail.lost_domain": "lost",
            "fedtail.moved": "moved", "fedtail.unliked": "unliked",
            "fedtail.device": "device", "fedtail.release": "release"}

# my marks on a post, the rules' word → the server's field: set — the mark is there; said
# and false — it was taken back
MY_MARKS = {"bookmarked": "bookmarked", "liked": "favourited", "boosted": "reblogged"}


# ---- what a server wrote into the text --------------------------------------------------

# GoToSocial: an attachment it would not fetch (too big, say) leaves the status's list and
# comes back as a note at the end of the text — "<hr><p><i>ℹ️ Note from host: 1 attachment
# in this status was not downloaded. Treat the following external link with care:</i></p>
# <ul><li><a href="…/x.mp4">x.mp4</a> (error: file size limit reached)</li></ul>"
# — GoToSocial 0.22 wraps it all in <div class="gts-system-message
# gts-placeholder-attachments">…</div> (seen 08.12: the first rule, made from a guess, never
# matched the real thing)
_NOTE = re.compile(r"(?:<div[^>]*gts-placeholder-attachments[^>]*>\s*)?(?:<hr\s*/?>\s*)*"
                   r"<p>\s*(?:<i[^>]*>)?\s*\u2139\ufe0f?\s*Note from [^<]*not downloaded"
                   r"[^<]*(?:</i>)?\s*</p>\s*(<ul>.*?</ul>)?\s*(?:</div>\s*)?$",
                   re.S | re.I)
_HREF = re.compile(r"""<a\s[^>]*href=["']([^"']+)["']""", re.I)
_ITEM = re.compile(r"<li[^>]*>(.*?)</li>", re.S | re.I)
_REASON = re.compile(r"\(\s*error:\s*([^)]*?)\s*\)", re.I)
_AUDIO = (".ogg", ".oga", ".opus", ".mp3", ".m4a", ".flac", ".wav", ".aac")
_VIDEO = (".webm", ".mp4", ".m4v", ".mov", ".mkv", ".ogv")
_IMAGE = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".bmp")


def _not_downloaded(st):
    """GoToSocial's note taken out of the text, its links put back among the attachments
    (a clip plays in the player, like any other); the status changed in place."""
    text = st.get("content")
    found = _NOTE.search(text) if isinstance(text, str) and "Note from" in text else None
    if not found:
        return
    media = st.get("media_attachments")
    media = list(media) if isinstance(media, list) else []
    have = {u for m in media if isinstance(m, dict)
            for u in (m.get("url"), m.get("remote_url")) if u}
    items = []
    for item in _ITEM.findall(found.group(1) or ""):
        href = _HREF.search(item)
        if href:
            hit = _REASON.search(_unescape(re.sub(r"<[^>]+>", "", item)))
            items.append((href.group(1), (hit.group(1) if hit else "").strip()))
    for i, (link, why) in enumerate(items):
        link = _unescape(link)
        if not link.startswith(("https://", "http://")) or link in have:
            continue
        have.add(link)
        path = link.split("?", 1)[0].split("#", 1)[0].lower()
        kind = "audio" if path.endswith(_AUDIO) else "video" if path.endswith(_VIDEO) \
            else "image" if path.endswith(_IMAGE) else "unknown"
        media.append({"id": f"{st.get('id')}~note{i}", "type": kind, "url": link,
                      "remote_url": link, "preview_url": None, "description": None,
                      "meta": {}, "_fedtail_far": why or "not downloaded"})
    st["content"] = text[:found.start()].rstrip()
    st["media_attachments"] = media


def cleaned(obj):
    """A server's answer with what it wrote into posts' text for people (GoToSocial's note
    on attachments it didn't fetch) put where it belongs; every status inside, in place."""
    if isinstance(obj, dict):
        if "content" in obj and "account" in obj:
            _not_downloaded(obj)
        for v in obj.values():
            if isinstance(v, (dict, list)):
                cleaned(v)
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, (dict, list)):
                cleaned(v)
    return obj
