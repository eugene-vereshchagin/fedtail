"""Mastodon API JSON → fedtail.model.

The only place that knows what a status, an account or a notification looks like on
the wire. Servers differ: GoToSocial, Akkoma, Pleroma, glitch-soc and Mastodon of
various versions add, rename or leave out fields — every lookup here is forgiving, and
an odd value turns into an empty one, never an exception.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from ...model import (
    Account,
    Activity,
    Announcement,
    Block,
    Card,
    Counts,
    Emoji,
    Field,
    HeldBack,
    Media,
    Mention,
    Mine,
    MyProfile,
    Notice,
    Place,
    Policy,
    Poll,
    PollOption,
    Post,
    Quote,
    Reaction,
    Ref,
    Relationship,
    ServerInfo,
    Share,
    Silenced,
    Tag,
    UserList,
    WordFilter,
    real,
)
from . import PROTO

# Mastodon's visibility → ours; "local" is Akkoma/Pleroma's public-but-not-federated
VISIBILITY = {"public": "public", "unlisted": "unlisted", "private": "followers",
              "direct": "direct", "limited": "followers", "local": "public"}

MEDIA_KIND = {"image": "image", "gifv": "gifv", "video": "video", "audio": "audio"}

ACTIVITY_KIND = {
    "mention": "mention", "status": "post", "reblog": "share", "favourite": "like",
    "follow": "follow", "follow_request": "request", "poll": "poll",
    "update": "update", "quote": "quote", "quoted_update": "update",
    "pleroma:emoji_reaction": "reaction", "reaction": "reaction",
    "admin.sign_up": "notice", "admin.report": "notice",
    # GoToSocial's interaction requests, as fedtail keeps them
    "pending.reply": "request", "pending.favourite": "request", "pending.reblog": "request",
    "severed_relationships": "notice", "moderation_warning": "notice",
    # GtS++'s own, given to a client that names them (servers.own_notifications)
    "gtspp:dislike": "dislike", "gtspp:friend_request": "request",
    "gtspp:emoji_request": "notice",
    # what I did myself, written into Activity by fedtail (core: Core.MY_FOLLOW)
    "fedtail.followed": "my_follow",
    # what fedtail derived itself, comparing snapshots (core/derived.py)
    "fedtail.unfollow": "unfollow", "fedtail.gone": "gone", "fedtail.lost_domain": "lost",
    "fedtail.moved": "moved", "fedtail.unliked": "unliked",
    # a device of mine joined sync (core/sync/engine.py: its hello)
    "fedtail.device": "device",
    # a newer fedtail is out (core/updates.py)
    "fedtail.release": "release",
}

def _event_when(event):
    """When a GtS++ event is, as a line over its text ("" — not an event): dates as
    numbers, by the reader's clock, as Nostr's calendar events say it. A day's event is
    a date: whichever midnight the server keeps (UTC's, its author's), the same day."""
    event = _dict(event)

    def at(key):
        try:
            got = datetime.fromisoformat(_str(event.get(key)).replace("Z", "+00:00"))
            return got.replace(tzinfo=got.tzinfo or UTC).astimezone(UTC)
        except (ValueError, OverflowError):
            return None
    try:
        start, end = at("start_time"), at("end_time")
        if start is None:
            return ""
        if event.get("all_day") is True:
            half = timedelta(hours=12)
            first = f"{start + half:%Y-%m-%d}"
            last = f"{end - half:%Y-%m-%d}" if end else first
        else:
            start, end = start.astimezone(), end.astimezone() if end else None
            first = f"{start:%Y-%m-%d %H:%M}"
            last = first if end is None or end <= start else \
                f"{end:%H:%M}" if end.date() == start.date() else f"{end:%Y-%m-%d %H:%M}"
            if last != first:
                return f"<p>🗓 {first} – {last}</p>"
        return f"<p>🗓 {first}{' – ' + last if last > first else ''}</p>"
    except (ValueError, OverflowError, OSError):  # a year no clock has
        return ""


# GtS++'s event_participation → my answer as the model says it (Post.event)
EVENT_ANSWER = {"accepted": "going", "pending": "pending", "tentative": "maybe",
                "declined": "declined", "rejected": "rejected"}

QUOTE_DEPTH = 2  # a quote inside a quote inside a post — no deeper


def sort_key(created_at, item_id):
    """Chronological text key that works across id formats (ULID, snowflake): the time,
    then the id left-padded. Same as Store.sort_key, which will move here (stage 3)."""
    return f"{created_at or ''}|{str(item_id).rjust(32, '0')}"


def when(value):
    """An ISO time (or date) from the server as an aware datetime in UTC; None when
    missing or unreadable."""
    if not value or not isinstance(value, str):
        return None
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)
    except (ValueError, OverflowError):  # (the year 1 in a zone east of here)
        return None


def _str(v):
    return v if isinstance(v, str) else ""


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):  # (1e999 is infinity)
        return 0


def _list(v):
    return v if isinstance(v, list) else []


def _dict(v):
    return v if isinstance(v, dict) else {}


def _ref(profile, oid):
    return Ref(PROTO, profile, str(oid or ""))


def emojis(raw):
    return tuple(Emoji(_str(e.get("shortcode")), _str(e.get("url")),
                       _str(e.get("static_url")))
                 for e in _list(raw) if isinstance(e, dict) and e.get("shortcode"))


def _header(url):
    """A profile's header picture; Mastodon's "no header" placeholder is none."""
    url = _str(url)
    return "" if "/missing" in url else url


def account(raw, profile=""):
    """An account (a Person, a Service, a Group)."""
    raw = _dict(raw)
    moved = raw.get("moved")
    return Account(
        ref=_ref(profile, raw.get("id")),
        handle=_str(raw.get("acct")),
        username=_str(raw.get("username")) or _str(raw.get("acct")).split("@")[0],
        name=_str(raw.get("display_name")),
        url=_str(raw.get("url")),
        uri=_str(raw.get("uri")),
        avatar=_str(raw.get("avatar")),
        avatar_static=_str(raw.get("avatar_static")) or _str(raw.get("avatar")),
        header=_header(raw.get("header")),
        header_static=_header(raw.get("header_static")) or _header(raw.get("header")),
        note=_str(raw.get("note")),
        fields=tuple(Field(_str(f.get("name")), _str(f.get("value")),
                           when(f.get("verified_at")))
                     for f in _list(raw.get("fields")) if isinstance(f, dict)),
        emojis=emojis(raw.get("emojis")),
        bot=bool(raw.get("bot")),
        group=bool(raw.get("group")),
        locked=bool(raw.get("locked")),
        discoverable=raw.get("discoverable") if isinstance(raw.get("discoverable"), bool)
        else None,
        created=when(raw.get("created_at")),
        last_post=when(raw.get("last_status_at")),
        posts=_int(raw.get("statuses_count")),
        followers=_int(raw.get("followers_count")),
        following=_int(raw.get("following_count")),
        moved=account(moved, profile) if isinstance(moved, dict) and moved.get("id")
        else None,
        color=_str(raw.get("_fedtail_color")),
        pronouns=tuple((_str(k).lower()[:20], _str(v).strip()[:100])
                       for k, v in _dict(_dict(raw.get("gtspp")).get("pronouns")).items()
                       if _str(v).strip())[:20],
    )


AV_EXT = (".webm", ".mp4", ".m4v", ".mov", ".mkv", ".ogv", ".ogg", ".oga", ".opus",
          ".mp3", ".m4a", ".flac", ".wav", ".aac")


def _is_av_file(link):
    if link.endswith("#fedtail-frame"):  # a frame fedtail took itself (core/videoframe.py)
        return False
    path = link.split("?", 1)[0].split("#", 1)[0].lower()
    return path.endswith(AV_EXT)


def media(raw, profile=""):
    raw = _dict(raw)
    meta = _dict(raw.get("meta"))
    size = _dict(meta.get("original")) or _dict(meta.get("small"))
    focus = _dict(meta.get("focus"))
    try:
        point = (float(focus["x"]), float(focus["y"])) if focus else None
    except (KeyError, TypeError, ValueError, OverflowError):
        point = None
    try:
        duration = float(size.get("duration") or meta.get("duration") or 0)
        if not math.isfinite(duration):
            duration = 0.0
    except (TypeError, ValueError, OverflowError):
        duration = 0.0
    kind = MEDIA_KIND.get(_str(raw.get("type")), "unknown")
    url = _str(raw.get("url")) or _str(raw.get("remote_url"))
    preview = _str(raw.get("preview_url"))
    if kind != "image" and preview and (preview in (url, _str(raw.get("remote_url")))
                                        or _is_av_file(preview)):
        # a server without thumbnails for video gives the video itself as the preview
        # (Akkoma, suya.place: a 3 MB webm fetched to be shown as a picture, and failed);
        # no preview then: the card draws its stand-in (the blurhash, ▶)
        preview = ""
    return Media(
        ref=_ref(profile, raw.get("id")),
        kind=kind,
        url=url,
        preview=preview,
        remote_url=_str(raw.get("remote_url")),
        alt=_str(raw.get("description")),
        width=_int(size.get("width")),
        height=_int(size.get("height")),
        duration=duration,
        focus=point,
        blurhash=_str(raw.get("blurhash")),
        far=_str(raw.get("_fedtail_far")),
        bytes=_int(raw.get("_fedtail_bytes")),
    )


def blocks(raw, pictures, profile=""):
    """The text laid out as its author wrote it (core/inline.py kept it with the post as
    `fedtail_inline`): Blocks, () — none. `pictures`: the post's Media."""
    inline = _dict(_dict(raw).get("fedtail_inline"))
    by_id = {m.ref.id: m for m in pictures}
    out = []
    for b in _list(inline.get("blocks")):
        b = _dict(b)
        if b.get("kind") == "text" and _str(b.get("html")):
            out.append(Block("text", html=_str(b["html"])))
        elif b.get("kind") == "image" and _str(b.get("src")):
            src = _str(b["src"])
            m = by_id.get(_str(b.get("media_id")))
            if m is None:
                m = Media(ref=_ref(profile, ""), kind="image", url=src, remote_url=src,
                          alt=_str(b.get("alt")))
            out.append(Block("image", media=m, alt=_str(b.get("alt")), link=_str(b.get("link"))))
    return tuple(out) if any(b.kind == "image" for b in out) else ()


def poll(raw, profile=""):
    if not isinstance(raw, dict) or not isinstance(raw.get("options"), list) \
            or not raw["options"]:
        return None
    voters = raw.get("voters_count")
    return Poll(
        ref=_ref(profile, raw.get("id")),
        options=tuple(PollOption(_str(o.get("title")),
                                 o["votes_count"] if isinstance(o.get("votes_count"), int)
                                 else None,
                                 emojis(raw.get("emojis")))
                      for o in _list(raw.get("options")) if isinstance(o, dict)),
        multiple=bool(raw.get("multiple")),
        expires=when(raw.get("expires_at")),
        expired=bool(raw.get("expired")),
        votes=_int(raw.get("votes_count")),
        voters=voters if isinstance(voters, int) else None,
        voted=bool(raw.get("voted")),
        my_votes=tuple(v for v in _list(raw.get("own_votes")) if isinstance(v, int)),
    )


def card(raw):
    if not isinstance(raw, dict) or not raw.get("url"):
        return None
    return Card(url=_str(raw.get("url")), title=_str(raw.get("title")),
                description=_str(raw.get("description")), image=_str(raw.get("image")),
                image_alt=_str(raw.get("image_description")),
                provider=_str(raw.get("provider_name")), kind=_str(raw.get("type")) or "link",
                author=_str(raw.get("author_name")), width=_int(raw.get("width")),
                height=_int(raw.get("height")))


def quote(raw, profile="", depth=0, software=None):
    """The quoted post, in whichever shape the server gives it: Mastodon 4.5+
    {"state", "quoted_status" | "quoted_status_id"}; Akkoma, Fedibird — the whole status
    in "quote" (or pleroma.quote); older ones — just "quote_id"."""
    q = raw.get("quote") or _dict(raw.get("pleroma")).get("quote")
    if not isinstance(q, dict):
        qid = raw.get("quote_id") or _dict(raw.get("pleroma")).get("quote_id")
        return Quote("accepted", None, str(qid)) if qid else None
    inner: Any
    if "account" in q and "content" in q:  # a whole status
        inner, state, qid = q, "accepted", q.get("id")
    else:
        inner = q.get("quoted_status")
        state = _str(q.get("state")) or "accepted"
        qid = _dict(inner).get("id") or q.get("quoted_status_id")
    got = post(inner, profile, depth + 1, software) if isinstance(inner, dict) and inner.get("id") \
        and depth < QUOTE_DEPTH else None
    if isinstance(got, Share):
        got = got.post
    return Quote(state, got, str(qid) if qid else None)


def reactions(raw):
    lst = raw.get("emoji_reactions")
    if not isinstance(lst, list):
        lst = _dict(raw.get("pleroma")).get("emoji_reactions")
    return tuple(Reaction(_str(r.get("name")), _int(r.get("count")), bool(r.get("me")),
                          _str(r.get("url")))
                 for r in _list(lst) if isinstance(r, dict) and r.get("name"))


def _audience(rule):
    rule = _dict(rule)
    return (tuple(str(x) for x in _list(rule.get("always")) or _list(rule.get("automatic"))),
            tuple(str(x) for x in _list(rule.get("with_approval")) or _list(rule.get("manual"))))


def policy(raw):
    """GoToSocial's interaction_policy and Mastodon's quote_approval, together."""
    ip, qa = raw.get("interaction_policy"), raw.get("quote_approval")
    if not isinstance(ip, dict) and not isinstance(qa, dict):
        return None
    ip = _dict(ip)
    reply, reply_a = _audience(ip.get("can_reply"))
    share, share_a = _audience(ip.get("can_reblog"))
    like, like_a = _audience(ip.get("can_favourite"))
    quote_, quote_a = _audience(qa)
    return Policy(reply=reply, reply_approval=reply_a, share=share, share_approval=share_a,
                  like=like, like_approval=like_a, quote=quote_, quote_approval=quote_a,
                  can_quote=_str(_dict(qa).get("current_user")))


def _filters(raw):
    warn, hide = [], False
    for f in _list(raw.get("filtered")):
        flt = _dict(_dict(f).get("filter"))
        if flt.get("filter_action") == "hide":
            hide = True
        elif flt:
            warn.append(_str(flt.get("title")) or "?")
    return tuple(warn), hide


def _num(v):
    try:
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    except OverflowError:  # a whole number of 400 digits
        return None


def place(raw):
    """Where a post was written: GtS++'s status.location {name, latitude, longitude}."""
    loc = raw.get("location")
    if not isinstance(loc, dict):
        return None
    lat, lon = _num(loc.get("latitude")), _num(loc.get("longitude"))
    if lat is not None and not -90 <= lat <= 90 or lon is not None and not -180 <= lon <= 180:
        lat = lon = None
    name = _str(loc.get("name")).strip()[:200]
    if not name and (lat is None or lon is None):
        return None
    return Place(name=name, latitude=lat if lon is not None else None,
                 longitude=lon if lat is not None else None)


def _origin(raw, software):
    """The software of the server a post comes from, one lower-case word, or "": what
    Friendica says of its posts ("friendica.platform"), else what is known of the author's
    host — software(host) → "gotosocial 0.19" / "gotosocial" / None, the core's nodeinfo
    cache (the adapter asks nothing itself)."""
    said = _str(_dict(raw.get("friendica")).get("platform")).split()
    if said:
        return said[0].lower()
    if software is None:
        return ""
    acc = _dict(raw.get("account"))
    host = (urlsplit(_str(acc.get("url"))).hostname or "").lower()
    if not host and "@" in _str(acc.get("acct")):
        host = _str(acc["acct"]).rsplit("@", 1)[1].lower()
    got = software(host) if host else None
    word = _str(got).split()
    return word[0].lower() if word else ""


def post(raw, profile="", _depth=0, software=None):
    """A status: a Post, or a Share when it is a boost (the post inside). software: a
    function host → what its server runs (the core's cache), for the post's origin."""
    raw = _dict(raw)
    created_at = raw.get("created_at")
    sort = sort_key(created_at, raw.get("id"))
    vis_raw = _str(raw.get("visibility"))
    visibility = visibility_in(vis_raw)
    if isinstance(raw.get("reblog"), dict) and raw["reblog"].get("id"):
        inner = post(raw["reblog"], profile, _depth, software)
        return Share(ref=_ref(profile, raw.get("id")), by=account(raw.get("account"), profile),
                     post=inner.post if isinstance(inner, Share) else inner,
                     created=when(created_at), sort=sort, visibility=visibility)
    pleroma = _dict(raw.get("pleroma"))
    friendica = _dict(raw.get("friendica"))  # Friendica's own object on a status
    warn, hide = _filters(raw)
    pictures = tuple(media(m, profile) for m in _list(raw.get("media_attachments"))
                     if isinstance(m, dict))
    return Post(
        ref=_ref(profile, raw.get("id")),
        author=account(raw.get("account"), profile),
        created=when(created_at),
        sort=sort,
        text=_event_when(raw.get("gtspp_event")) + _str(raw.get("content")),
        source=_str(raw.get("text")),
        source_type=_str(raw.get("content_type")),
        # Friendica gives a post's title as its spoiler_text too: that is a title, not a
        # warning to fold the post behind
        warning="" if _str(friendica.get("title")) and
        _str(raw.get("spoiler_text")) == _str(friendica.get("title"))
        else _str(raw.get("spoiler_text")),
        sensitive=bool(raw.get("sensitive")),
        visibility=visibility,
        local_only=vis_raw == "local" or bool(raw.get("local_only"))
        or bool(pleroma.get("local")),
        lang=_str(raw.get("language")),
        url=_str(raw.get("url")) or _str(raw.get("uri")),
        uri=_str(raw.get("uri")),
        reply_to=str(raw["in_reply_to_id"]) if raw.get("in_reply_to_id") else None,
        reply_to_author=str(raw["in_reply_to_account_id"])
        if raw.get("in_reply_to_account_id") else None,
        edited=when(raw.get("edited_at")),
        media=pictures,
        blocks=blocks(raw, pictures, profile),
        poll=poll(raw.get("poll"), profile),
        card=card(raw.get("card")),
        quote=quote(raw, profile, _depth, software),
        mentions=tuple(Mention(_ref(profile, m.get("id")), _str(m.get("acct")),
                               _str(m.get("username")), _str(m.get("url")),
                               _str(m.get("uri")))
                       for m in _list(raw.get("mentions")) if isinstance(m, dict)),
        tags=tuple(_str(t.get("name")) for t in _list(raw.get("tags"))
                   if isinstance(t, dict) and t.get("name")),
        emojis=emojis(raw.get("emojis")),
        reactions=reactions(raw),
        counts=Counts(replies=_int(raw.get("replies_count")),
                      shares=_int(raw.get("reblogs_count")),
                      likes=_int(raw.get("favourites_count")),
                      quotes=_int(raw.get("quotes_count")),
                      thread=_int(raw.get("fedtail_thread_size"))),
        mine=Mine(liked=bool(raw.get("favourited")), shared=bool(raw.get("reblogged")),
                  bookmarked=bool(raw.get("bookmarked")),
                  muted=raw["muted"] if isinstance(raw.get("muted"), bool) else None,
                  pinned=bool(raw.get("pinned"))),
        policy=policy(raw),
        app=_str(_dict(raw.get("application")).get("name")),
        filtered=warn,
        hidden=hide,
        title=_str(friendica.get("title")),
        dislikes=_int(friendica.get("dislikes_count")),
        disliked=bool(friendica.get("disliked")),
        origin=_origin(raw, software),
        place=place(raw),
        event=EVENT_ANSWER.get(_str(raw.get("event_participation")), ""),
        is_event=isinstance(raw.get("event"), dict),  # its when and where (Nostr's)
        editable=raw.get("editable") is not False,  # a Nostr note: never
        folder=_str(pleroma.get("bookmark_folder")),
    )


def _notice(raw):
    """What a server's own notice says, in a line."""
    if raw.get("moderation_warning"):
        w = _dict(raw["moderation_warning"])
        return " ".join(x for x in (_str(w.get("action")), _str(w.get("text"))) if x)
    ev = raw.get("event") or raw.get("relationship_severance_event")
    if isinstance(ev, dict):
        return " ".join(x for x in (_str(ev.get("type")), _str(ev.get("target_name"))) if x)
    if raw.get("report"):
        return _str(_dict(raw["report"]).get("comment"))
    if raw.get("gtspp_friend_request"):  # the words that came with a friend request
        return _str(_dict(raw["gtspp_friend_request"]).get("message"))
    return ""


ASKS = {"pending.reply": "reply", "pending.favourite": "like", "pending.reblog": "share",
        "follow_request": "follow", "gtspp:friend_request": "friend"}


def _details(raw):
    w = raw.get("moderation_warning")
    if isinstance(w, dict):
        return Notice("warning", action=_str(w.get("action")) or "none", text=_str(w.get("text")))
    ev = raw.get("event") or raw.get("relationship_severance_event")
    if isinstance(ev, dict):
        return Notice("severed", target=_str(ev.get("target_name")),
                      lost=_int(ev.get("followers_count")) + _int(ev.get("following_count")),
                      reason=_str(ev.get("type")) or "domain_block")
    if raw.get("type") == "gtspp:emoji_request":  # GtS++: my request of a custom emoji
        er = _dict(raw.get("gtspp_emoji_request"))
        return Notice("emoji_request", target=_str(er.get("shortcode")),
                      action=_str(er.get("status")) or "pending", text=_str(er.get("reason")))
    # a moderator's own: someone signed up, someone reported someone (admin.sign_up,
    # admin.report — the server gives them to those it lets moderate)
    if raw.get("type") == "admin.sign_up":
        return Notice("sign_up")
    if raw.get("type") == "admin.report":
        rep = _dict(raw.get("report"))
        about = _dict(rep.get("target_account"))
        return Notice("report", target=_str(about.get("acct")), text=_str(rep.get("comment")),
                      reason=_str(rep.get("category")))
    return None


def activity(raw, profile=""):
    """A notification."""
    raw = _dict(raw)
    st = raw.get("status")
    p = post(st, profile) if isinstance(st, dict) and st.get("id") else None
    if isinstance(p, Share):
        p = p.post
    who = raw.get("account")
    group = raw.get("_group") or (who.get("_group") if isinstance(who, dict) else None)
    group = group if isinstance(group, dict) else {}
    people = tuple(account(a, profile) for a in group.get("accounts") or ()
                   if isinstance(a, dict) and a.get("id"))
    return Activity(
        ref=_ref(profile, raw.get("id")),
        kind=ACTIVITY_KIND.get(_str(raw.get("type")), "other"),
        who=account(who, profile) if isinstance(who, dict) and who.get("id") else None,
        created=when(raw.get("created_at")),
        sort=sort_key(raw.get("created_at"), raw.get("id")),
        post=p,
        emoji=_str(raw.get("emoji")),
        notice=_notice(raw),
        details=_details(raw),
        asks=ASKS.get(_str(raw.get("type")), ""),
        group_key=_str(raw.get("group_key") or group.get("key")),
        count=max(1, _int(group.get("count")) or 1),
        people=people,
    )


def relationship(raw):
    raw = _dict(raw)
    return Relationship(
        following=bool(raw.get("following")), followed_by=bool(raw.get("followed_by")),
        requested=bool(raw.get("requested")), requested_by=bool(raw.get("requested_by")),
        muting=bool(raw.get("muting")), blocking=bool(raw.get("blocking")),
        blocked_by=bool(raw.get("blocked_by")), notifying=bool(raw.get("notifying")),
        showing_shares=raw.get("showing_reblogs") is not False,
        endorsed=bool(raw.get("endorsed")), note=_str(raw.get("note")),
        languages=tuple(str(x) for x in raw["languages"])
        if isinstance(raw.get("languages"), list) else None)


# ours → the API's, for what fedtail sends
VISIBILITY_OUT = {"public": "public", "unlisted": "unlisted", "followers": "private",
                  "direct": "direct"}


def visibility_out(v):
    """Our visibility as the API names it; the API's own names pass as they are.
    One nobody knows never goes out as public."""
    return VISIBILITY_OUT.get(v, v if v in VISIBILITY else "private")


def visibility_in(v):
    """The API's visibility as ours; one we don't know (Akkoma's "list") is not public:
    an answer to it must not be."""
    if not v:
        return "public"
    return VISIBILITY.get(v, v if v in VISIBILITY_OUT else "followers")


# ---- the way back: the model → the server's shape, for what the core takes -------------

def account_out(a):
    """An Account as the server would have given it: rebuilt, when what came isn't kept."""
    return {"id": a.id, "acct": a.handle, "username": a.username,
            "display_name": a.name, "url": a.url, "uri": a.uri,
            "avatar": a.avatar, "avatar_static": a.avatar_static, "bot": a.bot,
            "locked": a.locked, "note": a.note, "statuses_count": a.posts,
            "followers_count": a.followers, "following_count": a.following}


def post_out(p):
    """As much of a Post as an action on it needs, when the store no longer has it: which
    post, whose, what it answers, who sees it, my marks on it."""
    return {"id": p.id, "favourited": p.mine.liked, "reblogged": p.mine.shared,
            "bookmarked": p.mine.bookmarked, "visibility": visibility_out(p.visibility),
            "in_reply_to_id": p.reply_to,
            "friendica": {"disliked": p.disliked, "dislikes_count": p.dislikes},
            "account": {"id": p.author.id, "acct": p.author.handle}}


def boost_out(boost_id, post_id):
    """A boost as little as says which post it is of."""
    return {"id": boost_id, "reblog": {"id": post_id}}


def reply_out(entry_id, reply_to):
    """An entry as little as says what it answers."""
    return {"id": entry_id, "in_reply_to_id": reply_to}


def shape(d):
    """What an object from the server is, by its keys: "status", "account",
    "relationship", "activity" (a notification or a stored activity entry), "tag",
    "list", or None."""
    if "name" in d and not ("acct" in d or "account" in d or "count" in d or
                            "shortcode" in d) and \
            ("url" in d or "history" in d or "statuses_count" in d or "following" in d):
        return "tag"  # (an emoji reaction has a count, an emoji a shortcode: not tags)
    if "id" not in d:
        return None
    if "title" in d and ("exclusive" in d or "replies_policy" in d) and "account" not in d:
        return "list"
    if "account" in d and ("content" in d or "reblog" in d or "media_attachments" in d):
        return "status"
    if "acct" in d and "username" in d:
        return "account"
    if "following" in d and "followed_by" in d:
        return "relationship"
    if "type" in d and "account" in d and ("status" in d or "created_at" in d):
        return "activity"
    return None


def tag(raw):
    """A hashtag (Tag) or a featured one (on a profile: with its count of posts)."""
    raw = _dict(raw)
    hist = [h for h in _list(raw.get("history")) if isinstance(h, dict)]
    following = raw.get("following")
    return Tag(name=_str(raw.get("name")), url=_str(raw.get("url")),
               following=following if isinstance(following, bool) else None,
               posts=_int(raw.get("statuses_count")),
               uses=sum(_int(h.get("uses")) for h in hist),
               people=sum(_int(h.get("accounts")) for h in hist),
               last_post=when(raw.get("last_status_at")))


def held_back(raw, profile=""):
    """A notification request → HeldBack."""
    raw = _dict(raw)
    acc, last = raw.get("account"), raw.get("last_status")
    return HeldBack(_ref(profile, raw.get("id")),
                    account(acc, profile) if isinstance(acc, dict) else None,
                    _int(raw.get("notifications_count")),
                    real(post(last, profile)) if isinstance(last, dict) and last.get("id")
                    else None)


def my_profile(raw, profile=""):
    """verify_credentials → MyProfile (the source: what I typed)."""
    raw = _dict(raw)
    src = _dict(raw.get("source"))
    def flag(key):
        v = raw.get(key, src.get(key))
        return v if isinstance(v, bool) else None
    return MyProfile(account(raw, profile), _str(src.get("note")),
                     tuple((_str(f.get("name")), _str(f.get("value")))
                           for f in _list(src.get("fields")) if isinstance(f, dict)),
                     discoverable=flag("discoverable"),
                     hide_collections=flag("hide_collections"), indexable=flag("indexable"),
                     attribution_domains=tuple(_str(d) for d in
                                               _list(src.get("attribution_domains")) if d))


# what MyProfile's editor changes → the names update_credentials takes
PROFILE_KEYS = {"name": "display_name", "bio": "note", "fields": "fields", "locked": "locked",
                "bot": "bot", "discoverable": "discoverable", "avatar": "avatar",
                "header": "header", "hide_collections": "hide_collections",
                "indexable": "indexable", "attribution_domains": "attribution_domains"}


def user_list(raw, profile=""):
    """A list of mine → UserList."""
    raw = _dict(raw)
    return UserList(_ref(profile, raw.get("id")), _str(raw.get("title")),
                    exclusive=raw.get("exclusive") is True,
                    replies=_str(raw.get("replies_policy")))


def word_filter(raw):
    """A filter of mine (v2) → WordFilter."""
    raw = _dict(raw)
    words = tuple(_str(_dict(k).get("keyword")) for k in _list(raw.get("keywords"))
                  if _dict(k).get("keyword"))
    return WordFilter(_str(raw.get("id")), _str(raw.get("title")), words,
                      "hide" if raw.get("filter_action") == "hide" else "warn",
                      contexts=tuple(_str(c) for c in _list(raw.get("context")) if c),
                      expires=when(raw.get("expires_at")),
                      posts=len(_list(raw.get("statuses"))))


def silenced(raw, profile=""):
    """{"muted": [accounts], "blocked": [accounts], "domains": [names]} → Silenced."""
    raw = _dict(raw)
    return Silenced(tuple(account(a, profile) for a in _list(raw.get("muted"))
                          if isinstance(a, dict)),
                    tuple(account(a, profile) for a in _list(raw.get("blocked"))
                          if isinstance(a, dict)),
                    tuple(_str(d) for d in _list(raw.get("domains"))))


def announcement(raw):
    """One of the server's announcements → Announcement."""
    raw = _dict(raw)
    rs = tuple(Reaction(_str(r.get("name")), _int(r.get("count")), bool(r.get("me")),
                        _str(r.get("url")))
               for r in _list(raw.get("reactions")) if isinstance(r, dict) and r.get("name"))
    return Announcement(_str(raw.get("id")), _str(raw.get("content")),
                        when(raw.get("published_at")), rs)


def server_info(raw, profile=""):
    """{instance, rules, about, privacy} as the core gathers them → ServerInfo."""
    raw = _dict(raw)
    inst = _dict(raw.get("instance"))
    contact = _dict(inst.get("contact"))
    acc = contact.get("account") or inst.get("contact_account")
    return ServerInfo(
        title=_str(inst.get("title")), domain=_str(inst.get("domain")),
        description=_str(inst.get("description")) or _str(inst.get("short_description")),
        contact=account(acc, profile) if isinstance(acc, dict) and acc.get("id") else None,
        email=_str(contact.get("email")) or _str(inst.get("email")),
        rules=tuple((_str(r.get("text")), _str(r.get("hint")))
                    for r in _list(raw.get("rules")) if isinstance(r, dict)),
        rule_ids=tuple(_str(r.get("id")) for r in _list(raw.get("rules"))
                       if isinstance(r, dict)),
        about=_str(raw.get("about")), privacy=_str(raw.get("privacy")),
        terms=_str(raw.get("terms")),
        blocks=tuple((_str(b.get("domain")), _str(b.get("severity")), _str(b.get("comment")))
                     for b in _list(raw.get("blocks")) if isinstance(b, dict)),
        translates=tuple((_str(k), tuple(_str(t) for t in _list(v)))
                         for k, v in _dict(raw.get("translates")).items()))
