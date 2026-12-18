"""Nostr events (NIP-01) read: checked, taken apart by what they are, and laid into the
shape the core keeps — the Mastodon dialect every protocol of fedtail speaks to it
(docs/en/dev/protocols.md, "Nostr"): a note (kind 1) is a status, a repost (6, 16) a
boost, a reaction (7) a like, a profile (0) an account.

What each NIP gives here: 10 — which post a note answers and the thread's top; 18 —
reposts and quotes (a ``q`` tag); 19, 21, 27 — ``nostr:`` names in the text made links
(people and posts inside fedtail); 30 — the author's own emoji; 36 — the content warning;
40 — an event past its expiry is no more; 92 — a picture's description and size
(``imeta``); 09 — deletions are applied by the client (api.py); 23 — an article, its
Markdown made HTML (markdown.py), its title the post's; 22 — a comment under one;
52 — a calendar event, its time and place said over its description, and the answers."""

import hashlib
import html
import json
import re
import time
from datetime import UTC, datetime

from . import bech32, markdown, schnorr

PROFILE, NOTE, CONTACTS, DELETION, REPOST, REACTION, GENERIC_REPOST = 0, 1, 3, 5, 6, 7, 16
RELAYS = 10002  # NIP-65: where a person writes and reads
POLL, POLL_ANSWER = 1068, 1018  # NIP-88: a poll, a vote in it
ARTICLE, COMMENT = 30023, 1111  # NIP-23: a long article; NIP-22: a comment (under one)
REPORT = 1984  # NIP-56: a report, public
ZAP_REQUEST, ZAP_RECEIPT = 9734, 9735  # NIP-57: a zap asked for, a zap paid (zaps.py)
DATE_EVENT, TIME_EVENT, RSVP = 31922, 31923, 31925  # NIP-52: a day's event, a timed one
CALENDAR = (DATE_EVENT, TIME_EVENT)
ADDRESSABLE = (ARTICLE,) + CALENDAR  # replaced by a newer one: same author, kind, d tag
FOLLOW_SET = 30000  # NIP-51: a list of people of mine (sets.py)
REPLACEABLE_AT = ADDRESSABLE + (RSVP, FOLLOW_SET, 30002, 30003)  # deleted by address too
GROUP_CHAT, GROUP_THREAD = 9, 11  # NIP-29: a group's message, a thread in it (channels.py)
CHAT_CREATE, CHAT_META, CHAT_MSG = 40, 41, 42  # NIP-28: a public chat made, renamed, said in
NOTES = (NOTE, POLL, ARTICLE, COMMENT, GROUP_CHAT, GROUP_THREAD, CHAT_MSG) + CALENDAR
OWN = (NOTE, POLL, ARTICLE) + CALENDAR  # one's own posts (a comment answers another's)
POSTS = OWN + (REPOST, GENERIC_REPOST)  # what a lane asks for
SHOWN = NOTES + (REPOST, GENERIC_REPOST)
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".heic", ".jxl")
VIDEO_EXT = (".mp4", ".webm", ".mov", ".m4v", ".mkv", ".ogv")
AUDIO_EXT = (".mp3", ".ogg", ".oga", ".opus", ".m4a", ".flac", ".wav")
_HEX = re.compile(r"^[0-9a-f]{64}$")
_SIG = re.compile(r"^[0-9a-f]{128}$")


def event_id(ev):
    """NIP-01: sha256 of [0, pubkey, created_at, kind, tags, content], compact JSON."""
    data = json.dumps([0, ev["pubkey"], ev["created_at"], ev["kind"], ev["tags"],
                       ev["content"]], separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def well_formed(ev):
    """Has the fields an event must, of the right types."""
    return isinstance(ev, dict) and isinstance(ev.get("id"), str) and \
        bool(_HEX.match(ev["id"])) and isinstance(ev.get("pubkey"), str) and \
        bool(_HEX.match(ev["pubkey"])) and isinstance(ev.get("created_at"), int) and \
        isinstance(ev.get("kind"), int) and isinstance(ev.get("tags"), list) and \
        all(isinstance(t, list) and all(isinstance(x, str) for x in t) for t in ev["tags"]) \
        and isinstance(ev.get("content"), str) and isinstance(ev.get("sig"), str) and \
        bool(_SIG.match(ev["sig"]))


def valid(ev, check_sig=True):
    """The event is what it says: its id is its contents' hash, and (check_sig) signed by
    its author (BIP-340)."""
    if not well_formed(ev) or event_id(ev) != ev["id"]:
        return False
    if not check_sig:
        return True
    return schnorr.verify(bytes.fromhex(ev["pubkey"]), bytes.fromhex(ev["id"]),
                          bytes.fromhex(ev["sig"]))


def make(secret_hex, kind, content, tags=(), created_at=None):
    """A signed event — the tests' (fedtail signs nothing before stage N2)."""
    sk = bytes.fromhex(secret_hex)
    ev = {"pubkey": schnorr.pubkey_of(sk).hex(),
          "created_at": int(created_at if created_at is not None else time.time()),
          "kind": kind, "tags": [list(t) for t in tags], "content": content}
    ev["id"] = event_id(ev)
    ev["sig"] = schnorr.sign(sk, bytes.fromhex(ev["id"])).hex()
    return ev


def tags_of(ev, name):
    return [t for t in ev.get("tags") or () if t and t[0] == name]


def tag_value(ev, name):
    for t in tags_of(ev, name):
        if len(t) > 1:
            return t[1]
    return None


def expired(ev, now=None):
    """NIP-40: past its expiration, the event is no more."""
    exp = tag_value(ev, "expiration")
    try:
        return exp is not None and int(exp) <= (now if now is not None else time.time())
    except ValueError:
        return False


def iso(ts):
    """A unix time → the ISO form statuses carry."""
    return datetime.fromtimestamp(int(ts), UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def unix(iso_text):
    """The ISO form back → a unix time; None."""
    try:
        return int(datetime.fromisoformat(str(iso_text).replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError):
        return None


# ---- NIP-10: which post a note answers ---------------------------------------------------
def thread_refs(ev):
    """(root id, the id it answers) of a note — NIP-10's marked e tags, or the old
    positional ones (the first the root, the last the parent); (None, None) for a post
    that answers nothing. A ``mention`` e tag is no answer. A comment (NIP-22) names
    its thread's top in ``E`` and what it answers in ``e``; under an article only
    (``a``), it answers nothing known by id here — address_answered() says which."""
    if ev.get("kind") == COMMENT:
        root = tag_value(ev, "E")
        parent = tag_value(ev, "e")
        root = root if root and _HEX.match(root) else None
        parent = parent if parent and _HEX.match(parent) else None
        return root or parent, parent or root
    es = [t for t in tags_of(ev, "e") if len(t) > 1 and _HEX.match(t[1])]
    root = reply = None
    marked = [t for t in es if len(t) > 3 and t[3] in ("root", "reply")]
    if marked:
        for t in marked:
            if t[3] == "root":
                root = t[1]
            else:
                reply = t[1]
        return root, reply or root
    plain = [t for t in es if len(t) <= 3 or t[3] not in ("mention",)]
    if not plain:
        return None, None
    return plain[0][1], plain[-1][1]


def address(ev):
    """An addressable event's address, "<kind>:<pubkey>:<d>"; None for others."""
    if ev.get("kind") not in REPLACEABLE_AT:
        return None
    return f"{ev['kind']}:{ev['pubkey']}:{tag_value(ev, 'd') or ''}"


def address_answered(ev):
    """The address (an article's) a note or comment answers by its ``a`` tag (NIP-22's
    ``a``/``A``, a note's ``a``), when no ``e`` tag says which event; None."""
    if thread_refs(ev)[1]:
        return None
    for name in ("a", "A"):
        for t in tags_of(ev, name):
            if len(t) > 1 and str(t[1]).startswith(tuple(f"{k}:" for k in ADDRESSABLE)):
                return t[1]
    return None


def parent_author(ev, parent):
    """Whom a reply answers: the e tag's fourth (pubkey) field, or the p tags' last."""
    for t in tags_of(ev, "e"):
        if len(t) > 4 and t[1] == parent and _HEX.match(t[4]):
            return t[4]
    ps = [t[1] for t in tags_of(ev, "p") if len(t) > 1 and _HEX.match(t[1])]
    return ps[-1] if ps else None


def relay_hints(ev):
    """Relays the event's own tags name (e, p, q hints)."""
    out = []
    for t in ev.get("tags") or ():
        if len(t) > 2 and t[0] in ("e", "p", "q", "a") and t[2].startswith(("wss://", "ws://")):
            out.append(t[2])
    return out


def quoted(ev):
    """NIP-18: the event a note quotes (its ``q`` tag), else None."""
    for t in tags_of(ev, "q"):
        if len(t) > 1 and _HEX.match(t[1]):
            return t[1]
    return None


def reposted(ev):
    """(the reposted event as given inside, its id) of a repost (kind 6, 16)."""
    inner = None
    if ev.get("content"):
        try:
            got = json.loads(ev["content"])
            if isinstance(got, dict) and well_formed(got):
                inner = got
        except ValueError:
            pass
    rid = None
    for t in tags_of(ev, "e"):
        if len(t) > 1 and _HEX.match(t[1]):
            rid = t[1]
    if inner is not None and rid is None:
        rid = inner["id"]
    return inner, rid


def reacted(ev):
    """The event a reaction (kind 7) is to: its last e tag."""
    rid = None
    for t in tags_of(ev, "e"):
        if len(t) > 1 and _HEX.match(t[1]):
            rid = t[1]
    return rid


def deleted_ids(ev):
    """NIP-09: what a deletion (kind 5) takes away — its e tags."""
    return {t[1] for t in tags_of(ev, "e") if len(t) > 1 and _HEX.match(t[1])}


def deleted_addresses(ev):
    """NIP-09: the addresses a deletion takes away (its a tags) — its own author's only:
    every version of the article up to the deletion's time."""
    return {t[1] for t in tags_of(ev, "a") if len(t) > 1 and
            str(t[1]).split(":")[1:2] == [ev.get("pubkey")]}


def calendar_of(ev):
    """NIP-52: a calendar event's {title, start, end (unix seconds, or a date's
    "YYYY-MM-DD"), all_day, tz, location, address}; None for any other event."""
    if ev.get("kind") not in CALENDAR:
        return None
    day = ev["kind"] == DATE_EVENT
    start, end = tag_value(ev, "start") or "", tag_value(ev, "end") or ""

    def when(v):
        if day:
            return v if re.match(r"^\d{4}-\d{2}-\d{2}$", v) else None
        return int(v) if v.isdigit() else None
    places = [str(t[1]) for t in tags_of(ev, "location") if len(t) > 1 and t[1]]
    return {"title": (tag_value(ev, "title") or tag_value(ev, "name") or "").strip(),
            "start": when(start), "end": when(end), "all_day": day,
            "tz": tag_value(ev, "start_tzid") or "", "location": " · ".join(places),
            "address": address(ev)}


def calendar_line(cal):
    """The event's time and place, as said over its description: dates as numbers (the
    reader's own clock for a timed one), so in no language of its own."""
    if cal["all_day"]:  # NIP-52: a day's end date is exclusive — shown as its last day
        span = cal["start"] or "?"
        last = last_day(cal["end"]) if cal["end"] else None
        if last and cal["start"] and last > cal["start"]:
            span += " – " + last
    else:
        def at(ts):
            return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
        span = at(cal["start"]) if cal["start"] else "?"
        if cal["end"] and cal["start"] and cal["end"] > cal["start"]:
            same = time.localtime(cal["end"])[:3] == time.localtime(cal["start"])[:3]
            span += " – " + (time.strftime("%H:%M", time.localtime(cal["end"])) if same
                             else at(cal["end"]))
    out = "🗓 " + span
    if cal["location"]:
        out += "\n📍 " + cal["location"]
    return out


def last_day(end):
    """A day's event's exclusive end date (NIP-52) → its last day, "YYYY-MM-DD"."""
    from datetime import date, timedelta
    try:
        return (date.fromisoformat(end) - timedelta(days=1)).isoformat()
    except (TypeError, ValueError):
        return None


RSVP_STATUS = {"accepted": "accepted", "tentative": "tentative", "declined": "declined"}


def rsvp_of(ev):
    """NIP-52: (the address an answer is for, its status — accepted | tentative |
    declined, also the older ``l … status`` label); (None, None) for a bad one."""
    addr = tag_value(ev, "a")
    status = tag_value(ev, "status")
    if not status:
        for t in tags_of(ev, "l"):
            if len(t) > 2 and t[2] == "status":
                status = t[1]
    status = RSVP_STATUS.get(str(status or "").lower())
    if not addr or not status:
        return None, None
    return addr, status


def follows(ev):
    """NIP-02: whom a contact list (kind 3) follows — pubkeys in order."""
    seen, out = set(), []
    for t in tags_of(ev, "p"):
        if len(t) > 1 and _HEX.match(t[1]) and t[1] not in seen:
            seen.add(t[1])
            out.append(t[1])
    return out


def relay_list(ev):
    """NIP-65: (write relays, read relays) of a kind 10002."""
    write, read = [], []
    for t in tags_of(ev, "r"):
        if len(t) < 2 or not t[1].startswith(("wss://", "ws://")):
            continue
        url = norm_relay(t[1])
        if not url:
            continue
        mode = t[2] if len(t) > 2 else ""
        if mode in ("", "write"):
            write.append(url)
        if mode in ("", "read"):
            read.append(url)
    return write, read


def norm_relay(url):
    """wss://Relay.Example/ → wss://relay.example; "" if it isn't a relay's address."""
    from urllib.parse import urlsplit
    url = (url or "").strip()
    if not url.lower().startswith(("wss://", "ws://")):
        return ""
    try:
        u = urlsplit(url)
        host = (u.hostname or "").lower()
        port = f":{u.port}" if u.port else ""
    except ValueError:
        return ""
    if not host or any(c in host for c in " /\\"):
        return ""
    path = u.path.rstrip("/")
    return f"{u.scheme.lower()}://{host}{port}{path}"


# ---- profiles (kind 0) ---------------------------------------------------------------------
def profile(ev):
    """A kind 0's content: {name, display_name, about, picture, banner, nip05, lud16,
    website, bot} (strings, bot a bool); {} if it isn't JSON."""
    try:
        got = json.loads(ev.get("content") or "")
    except ValueError:
        return {}
    if not isinstance(got, dict):
        return {}
    out: dict = {k: str(got.get(k) or "")[:2000] for k in
           ("name", "display_name", "displayName", "about", "picture", "banner", "nip05",
            "lud16", "website")}
    out["display_name"] = out["display_name"] or out.pop("displayName", "")
    out.pop("displayName", None)
    out["bot"] = got.get("bot") is True
    return out


def short_npub(pubkey):
    n = bech32.npub(pubkey)
    return n[:12] + "…" + n[-4:]


def account(pubkey, prof=None, created=None, counts=None):
    """An account in the core's shape for a pubkey and its profile (or none known)."""
    prof = prof or {}
    npub = bech32.npub(pubkey)
    name = prof.get("name") or ""
    shown = prof.get("display_name") or name
    nip05 = prof.get("nip05") or ""
    acct = nip05[2:] if nip05.startswith("_@") else nip05
    note = _text_html(prof.get("about") or "", {}, lambda _p: None)[0]
    fields = []
    for key, label in (("website", "Website"), ("lud16", "⚡")):
        v = prof.get(key) or ""
        if v:
            href = v if v.startswith(("http://", "https://")) else ""
            val = f'<a href="{html.escape(href)}">{html.escape(v)}</a>' if href else \
                html.escape(v)
            fields.append({"name": label, "value": val, "verified_at": None})
    counts = counts or {}
    return {
        "id": pubkey,
        "username": name or short_npub(pubkey),
        "acct": acct or npub,
        "display_name": shown,
        "note": note,
        "avatar": _web(prof.get("picture")),
        "avatar_static": _web(prof.get("picture")),
        "header": _web(prof.get("banner")),
        "header_static": _web(prof.get("banner")),
        "url": "nostr:" + npub,
        "uri": "nostr:" + npub,
        "bot": bool(prof.get("bot")),
        "locked": False,
        "fields": fields,
        "emojis": [],
        "created_at": iso(created) if created else iso(0),
        "statuses_count": counts.get("posts", 0),
        "followers_count": counts.get("followers", 0),
        "following_count": counts.get("following", 0),
        "nostr": {"npub": npub, "nip05": nip05, "lud16": prof.get("lud16") or ""},
    }


def _web(url):
    url = (url or "").strip()
    return url if url.startswith(("https://", "http://")) else ""


# ---- the text ----------------------------------------------------------------------------
_TOKEN = re.compile(
    r"(?P<url>https?://[^\s<>\"']+)"
    r"|(?P<nostr>(?:nostr:)?(?:npub|nprofile|note|nevent|naddr)1[" + bech32.CHARSET +
    r"]{6,})"
    r"|(?P<legacy>#\[(?P<n>\d+)\])"
    r"|(?P<tag>(?<![\w&/])#(?P<tagname>[^\s#.,;:!?()\[\]{}<>\"'`]+))"
    r"|(?P<emoji>:(?P<short>[A-Za-z0-9_+-]{1,64}):)", re.I)
_TRAIL = ".,;:!?)]}'\""


def media_kind(url, mime=""):
    low = url.lower().split("?", 1)[0].split("#", 1)[0]
    mime = (mime or "").lower()
    if mime.startswith("image/") or low.endswith(IMAGE_EXT):
        return "image"
    if mime.startswith("video/") or low.endswith(VIDEO_EXT):
        return "video"
    if mime.startswith("audio/") or low.endswith(AUDIO_EXT):
        return "audio"
    return ""


def imeta(ev):
    """NIP-92: {url: {"m", "alt", "dim", "blurhash"}} of the event's imeta tags."""
    out = {}
    for t in tags_of(ev, "imeta"):
        fields = {}
        for part in t[1:]:
            k, _s, v = part.partition(" ")
            fields.setdefault(k, v)
        if fields.get("url"):
            out[fields["url"]] = fields
    return out


def poll_of(ev):
    """NIP-88: a poll's {"options": [(id, label)], "multiple": bool, "ends": unix or None}."""
    opts = [(str(t[1]), str(t[2])) for t in tags_of(ev, "option") if len(t) > 2 and t[1]]
    ends = tag_value(ev, "endsAt")
    return {"options": opts, "multiple": tag_value(ev, "polltype") == "multiplechoice",
            "ends": int(ends) if ends and str(ends).isdigit() else None}


def poll_answers(ev):
    """NIP-88: the option ids a vote (kind 1018) names, and the poll it is for."""
    return ([str(t[1]) for t in tags_of(ev, "response") if len(t) > 1],
            tag_value(ev, "e"))


def poll_dict(ev, votes=None, voters=0, mine=(), now=None):
    """A poll in the core's (Mastodon's) shape. votes: {option id: count}, voters: how
    many people voted, mine: the option ids I chose."""
    p = poll_of(ev)
    now = time.time() if now is None else now
    votes = votes or {}
    ids = [o[0] for o in p["options"]]
    return {"id": ev["id"], "multiple": p["multiple"],
            "expires_at": iso(p["ends"]) if p["ends"] else None,
            "expired": bool(p["ends"] and p["ends"] <= now),
            "votes_count": sum(votes.values()), "voters_count": voters,
            "voted": bool(mine), "own_votes": [ids.index(m) for m in mine if m in ids],
            "options": [{"title": label, "votes_count": votes.get(oid, 0)}
                        for oid, label in p["options"]], "emojis": []}


def _text_html(text, emojis, name_of, quote_id=None):
    """A note's plain text → (HTML, mentions {pubkey: name}, tags [names], media
    [(url, kind)], note ids linked). URLs made links, pictures taken out to be
    attachments, nostr: names made links inside fedtail, #tags, :emoji: kept for the
    custom emoji list, paragraphs and line breaks."""
    linked, mentions, tags, media, notes = _linker(emojis, name_of, quote_id)
    body = linked(text).strip()
    paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    content = "".join("<p>" + p.replace("\n", "<br>") + "</p>" for p in paras)
    return content, mentions, tags, media, notes


def _linker(emojis, name_of, quote_id=None):
    """(linked(text) → its HTML, and what it found as it went: mentions, tags, media,
    notes) — the note's own way with a run of text, the article's too (markdown.py)."""
    mentions, tags, media, notes = {}, [], [], []

    def one(m):
        if m.group("url"):
            url = m.group("url")
            tail = ""
            while url and url[-1] in _TRAIL:
                tail = url[-1] + tail
                url = url[:-1]
            kind = media_kind(url)
            if kind:
                media.append((url, kind))
                return html.escape(tail)
            shown = html.escape(url)
            return f'<a href="{shown}" rel="nofollow noopener" target="_blank">{shown}</a>' + \
                html.escape(tail)
        if m.group("nostr"):
            word = m.group("nostr")
            try:
                ref = bech32.parse(word)
            except ValueError:
                return html.escape(word)
            if ref["type"] == "pubkey":
                pk = ref["pubkey"]
                name = name_of(pk) or short_npub(pk)
                mentions[pk] = name
                return (f'<span class="h-card"><a href="nostr:{bech32.npub(pk)}" '
                        f'class="u-url mention">@<span>{html.escape(name)}</span></a></span>')
            if ref["type"] == "event":
                if ref["id"] == quote_id:
                    return ""  # the quoted post comes as a quote under the text
                notes.append(ref["id"])
                shown = html.escape(word.split(":", 1)[-1][:14] + "…")
                return f'<a href="fedtail:thread/{ref["id"]}">{shown}</a>'
            if ref["type"] == "address" and ref["kind"] in ADDRESSABLE:
                name = word.split(":", 1)[-1]  # opened by its address (api.status)
                return f'<a href="fedtail:thread/{name}">{html.escape(name[:14] + "…")}</a>'
            return html.escape(word)
        if m.group("tag"):
            name = m.group("tagname")
            tags.append(name)
            return (f'<a href="nostr:t/{html.escape(name)}" class="mention hashtag" '
                    f'rel="tag">#<span>{html.escape(name)}</span></a>')
        if m.group("emoji"):
            return html.escape(m.group(0))
        return html.escape(m.group(0))

    def linked(text):
        out, pos = [], 0
        for m in _TOKEN.finditer(text):
            out.append(html.escape(text[pos:m.start()]))
            out.append(one(m))
            pos = m.end()
        out.append(html.escape(text[pos:]))
        return "".join(out)

    return linked, mentions, tags, media, notes


def status(ev, author, name_of=lambda _p: None, reblog=None, quote=None, relays=()):
    """A note (kind 1) — or a repost (6, 16), with `reblog` the status inside — in the
    core's shape. author: its account (account()). name_of(pubkey): a known person's
    name, for mentions in the text. quote: the quoted note's status, when known."""
    ts = ev["created_at"]
    nevent = bech32.nevent(ev["id"], list(relays)[:2], ev["pubkey"], ev["kind"])
    base = {
        "id": ev["id"], "uri": "nostr:" + nevent, "url": "nostr:" + nevent,
        "created_at": iso(ts), "account": author, "visibility": "public",
        "sensitive": False, "spoiler_text": "", "language": None,
        "replies_count": 0, "reblogs_count": 0, "favourites_count": 0,
        "favourited": False, "reblogged": False, "bookmarked": False,
        "in_reply_to_id": None, "in_reply_to_account_id": None,
        "media_attachments": [], "mentions": [], "tags": [], "emojis": [],
        "card": None, "poll": None, "edited_at": None,
        "application": {"name": "nostr"},
        "friendica": {"platform": "nostr"},  # where it comes from (dislikes: NIP-25's "-")
    }
    if reblog is not None:
        base.update(content="", reblog=reblog)
        return base
    emojis = {t[1]: t[2] for t in tags_of(ev, "emoji") if len(t) > 2 and _web(t[2])}
    qid = quoted(ev)
    meta = imeta(ev)
    if ev["kind"] == ARTICLE:  # NIP-23: Markdown; its pictures are the attachments
        linked, mentions, tags, found, _notes = _linker(emojis, name_of, quote_id=qid)
        content, pics = markdown.render(ev.get("content") or "", linked)
        for url, alt in pics:
            if url not in {f[0] for f in found}:
                found.append((url, media_kind(url) or "image"))
            if alt and not (meta.get(url) or {}).get("alt"):
                meta[url] = dict(meta.get(url) or {}, alt=alt)
        title = (tag_value(ev, "title") or "").strip()
        if title:
            base["friendica"]["title"] = title  # the dialect's title (adapter.py)
        name = bech32.naddr(ARTICLE, ev["pubkey"], tag_value(ev, "d") or "",
                            list(relays)[:2])
        base.update(uri="nostr:" + name, url="nostr:" + name)
        published = tag_value(ev, "published_at")  # its first version's time: this one
        if published and str(published).isdigit() and int(published) < ts - 60:
            base["edited_at"] = iso(ts)  # is an edit (the lanes keep the event's time)
    else:
        text = ev.get("content") or ""
        cal = calendar_of(ev)
        if cal is not None:  # NIP-52: when and where, over the description
            text = calendar_line(cal) + ("\n\n" + text if text.strip() else "")
            if cal["title"]:
                base["friendica"]["title"] = cal["title"]
            name = bech32.naddr(ev["kind"], ev["pubkey"], tag_value(ev, "d") or "",
                                list(relays)[:2])
            base.update(uri="nostr:" + name, url="nostr:" + name,
                        event={k: cal[k] for k in ("start", "end", "all_day", "tz",
                                                   "location")})
        if ev["kind"] == GROUP_THREAD and (tag_value(ev, "title") or "").strip():
            base["friendica"]["title"] = tag_value(ev, "title").strip()
        content, mentions, tags, found, _notes = _text_html(text, emojis, name_of,
                                                           quote_id=qid)
    media = []
    for i, (url, kind) in enumerate(found):
        info = meta.get(url) or {}
        kind = media_kind(url, info.get("m", "")) or kind
        att = {"id": f"{ev['id'][:16]}-{i}", "type": kind, "url": url,
               "preview_url": url if kind == "image" else None,
               "remote_url": url, "description": info.get("alt") or None,
               "blurhash": info.get("blurhash") or None, "meta": {}}
        dim = info.get("dim") or ""
        if "x" in dim:
            w, _s, h = dim.partition("x")
            if w.isdigit() and h.isdigit():
                att["meta"] = {"original": {"width": int(w), "height": int(h)}}
        media.append(att)
    root, parent = thread_refs(ev)
    cw = None
    for t in tags_of(ev, "content-warning"):
        cw = t[1] if len(t) > 1 and t[1] else "⚠"
    for t in tags_of(ev, "t"):
        if len(t) > 1 and t[1] and t[1].lower() not in {x.lower() for x in tags}:
            tags.append(t[1])
    mention_list = []
    for pk, name in mentions.items():
        mention_list.append({"id": pk, "username": name, "acct": bech32.npub(pk),
                             "url": "nostr:" + bech32.npub(pk)})
    base.update(
        content=content,
        spoiler_text=cw or "",
        sensitive=cw is not None,
        in_reply_to_id=parent,
        in_reply_to_account_id=parent_author(ev, parent) if parent else None,
        media_attachments=media,
        mentions=mention_list,
        tags=[{"name": t, "url": "nostr:t/" + t} for t in tags],
        emojis=[{"shortcode": k, "url": v, "static_url": v, "visible_in_picker": False}
                for k, v in emojis.items()],
        nostr={"root": root, "kind": ev["kind"], "address": address(ev)},
        editable=ev["kind"] in ADDRESSABLE,  # replaced by a newer version; a note can't be
    )
    if ev["kind"] == POLL:
        base["poll"] = poll_dict(ev)
    if qid:
        base["quote"] = {"state": "accepted", "quoted_status": quote} if quote else \
            {"state": "accepted", "quoted_status_id": qid}
    return base


# ---- NIP-13: proof of work --------------------------------------------------------------
def pow_bits(event_id_hex):
    """How many leading zero bits an event id has (NIP-13's difficulty)."""
    n = int(event_id_hex, 16)
    return 256 - n.bit_length() if n else 256


def mined(ev, pubkey, bits, limit=1 << 26):
    """The event (unsigned) with a nonce tag that makes its id start with `bits` zero bits
    (NIP-13; the nonce tag says the target). created_at kept; None past `limit` tries."""
    base = dict(ev, pubkey=pubkey,
                tags=[t for t in ev.get("tags") or () if t[:1] != ["nonce"]])
    for n in range(limit):
        cand = dict(base, tags=base["tags"] + [["nonce", str(n), str(bits)]])
        if pow_bits(event_id(cand)) >= bits:
            return {k: v for k, v in cand.items() if k != "pubkey"}
    return None


def protected(ev):
    """NIP-70: may only its author publish it (a ``-`` tag)?"""
    return any(t == ["-"] for t in ev.get("tags") or ())

