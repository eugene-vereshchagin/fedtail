"""The words around a post on its card, without a toolkit: who boosted it and when, the
line of facts under the name (the time, who sees it, "edited", "old"), what it answers,
the content warning (a server's filter folds it too), "you replied", the conversation's
line, someone new in a private talk, the emoji reactions, a quote and why one can't be
shown. The GTK card has them so (gtk/card.py), Qt's alike; the web page and the terminal
take them from here, so all four say the same.

    words = card_words(spec, cfg, date)   # spec: common/lane.py CardSpec

Each bit is plain text and, where it leads somewhere, a fedtail: link (the window's
link handler opens it: a thread, a profile, the versions of an edit).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from ...i18n import _
from ...model import Post, Share, real
from ...model.text import snippet
from . import actions
from .cardparts import part_on, visibility_shown
from .lane import age_days, conversation_line
from .links import thread_url

# how much of the post answered stands over a reply ("↑ Bob: …"), in every interface
CONTEXT_CHARS = 160  # feed.reply_context_chars' default


def number_alias(number, alias):
    """In a thread a numbered comment's #id is its post's and its number ("a3f/13",
    threads.comment_ids = "post"): drawn apart beside the number it says /13 twice
    (18.12) — the number stands for it then, a click on it doing what one on the #id
    does. That alias, or None (the #id drawn as always)."""
    return alias if number and alias and str(alias).endswith(f"/{number}") else None


def context_chars(cfg):
    """feed.reply_context_chars: the answered post's characters over a reply."""
    return int((cfg.get("feed") or {}).get("reply_context_chars", CONTEXT_CHARS))


def bot_mark(acc, cfg):
    """Is the author a bot — its server says so (`bot`), or lanes.extra_bots names it:
    the card's "[bot]". Only Qt's card said so (21.11)."""
    from ...model.text import is_bot
    if not part_on(cfg, "bot"):  # ui.post_parts
        return False
    return acc is not None and is_bot(acc, (cfg.get("lanes") or {}).get("extra_bots", ()))


def context_on(cfg):
    """feed.show_reply_context: over a reply in a lane, a line of what it answers — the
    windows honoured it, the page, the phone and the terminal drew it always (21.11)."""
    return bool((cfg.get("feed") or {}).get("show_reply_context", True))


def link_card(p, cfg):
    """The page a post links to, if its card is drawn (feed.link_cards): not "off", a
    card worth drawing (an address and a title or a picture), and the post has no
    pictures nor a quote shown — the link is to what's quoted, mostly. Qt hid it beside
    a quote, the others drew both (21.11): one rule. → the card, or None."""
    feed = cfg.get("feed") or {}
    c = getattr(p, "card", None)
    if c is None or feed.get("link_cards", "full") == "off" or not c.url or \
            not (c.title or c.image) or p.media:
        return None
    if getattr(p, "quote", None) is not None and feed.get("quotes", "card") != "off":
        return None
    return c


def indent_of(cfg, depth):
    """How many steps in a thread's post of this depth is drawn: feed.thread_indent_max
    at most (the model's INDENT_MAX by default) — one number for every interface."""
    from ...model import INDENT_MAX, indent
    return indent(depth, int((cfg.get("feed") or {}).get("thread_indent_max", INDENT_MAX)))


# what a server runs, as a name: the origin word (Post.origin, one lower-case word) → how
# it is written; any other software is shown as its own word
ORIGIN_NAMES = {
    "friendica": "Friendica", "mastodon": "Mastodon", "gotosocial": "GoToSocial",
    "gtspp": "GtS++", "misskey": "Misskey", "pleroma": "Pleroma", "akkoma": "Akkoma",
    "pixelfed": "Pixelfed",
    "peertube": "PeerTube", "lemmy": "Lemmy", "hubzilla": "Hubzilla", "firefish": "Firefish",
    "sharkey": "Sharkey", "iceshrimp": "Iceshrimp", "calckey": "Calckey", "mbin": "Mbin",
    "kbin": "kbin", "wordpress": "WordPress", "writefreely": "WriteFreely",
    "bookwyrm": "BookWyrm", "funkwhale": "Funkwhale", "mobilizon": "Mobilizon",
    "diaspora": "diaspora*", "hometown": "Hometown", "glitch": "Glitch", "wafrn": "WAFRN",
}


def origin_name(origin):
    """The name of the software a post comes from, as the card's mark says it: the same
    in every interface. Unknown software is its own word as it is."""
    word = (origin or "").strip()
    return ORIGIN_NAMES.get(word.lower(), word)


def origin_host(p):
    """The host of the post's server: its author's, else the one of the post's address."""
    from urllib.parse import urlsplit
    host = (p.author.handle or "").partition("@")[2] if p.author is not None else ""
    return host or (urlsplit(p.url or p.uri or "").hostname or "")


def origin_bit(p, cfg):
    """The quiet word in a card's head naming the software of the post's server
    (ui.origin_mark; Post.origin, "" — not known: none). Its tip says which server."""
    if not (cfg.get("ui") or {}).get("origin_mark", True) or not p.origin:
        return None
    name, host = origin_name(p.origin), origin_host(p)
    tip = _("origin_tip", software=name, host=host) if host else \
        _("origin_tip_nohost", software=name)
    return Bit(name, tip=tip, kind="origin")


def place_link(place):
    """Where a place is on a map (OpenStreetMap), "" — its point isn't known."""
    if place is None or place.latitude is None or place.longitude is None:
        return ""
    lat, lon = f"{place.latitude:.5f}", f"{place.longitude:.5f}"
    return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=14/{lat}/{lon}"


def place_bit(p, cfg):
    """"📍 Berlin" in the card's head: where the post was written, as its author said
    (Post.place; GtS++ passes it on; ui.place_mark). Its link is the map."""
    if not (cfg.get("ui") or {}).get("place_mark", True) or p.place is None:
        return None
    pl = p.place
    words = pl.name or f"{pl.latitude:.3f}, {pl.longitude:.3f}"
    return Bit("📍 " + words, place_link(pl), tip=_("place_tip", place=words), kind="place")


def post_title(p):
    """A post's title (Friendica) as the bold line over its text: "" — it has none, or it
    only repeats the content warning."""
    title = (p.title or "").strip()
    return "" if title == (p.warning or "").strip() else title


def name_of(acc):
    return (acc.name or acc.username or acc.handle) if acc is not None else "?"


def emoji_look(cfg):
    """How emoji are shown: "none" (feed.emoji off: not one — the server's pictures,
    Unicode ones, reactions), "text" (feed.custom_emoji off: :blobcat: stays text) or
    "pictures". The page, the phone and the terminal showed them all with emoji off; GTK
    in names (23.11) — one rule now."""
    feed = cfg.get("feed") or {}
    if not feed.get("emoji", True):
        return "none"
    return "pictures" if feed.get("custom_emoji", True) else "text"


def emoji_cut(cfg, html, emojis=(), fallback=None):
    """html (sanitized HTML or Pango markup) as feed.emoji says: without any emoji when
    it is off. fallback: what a name made of nothing but emoji shows instead (its login)."""
    if emoji_look(cfg) != "none":
        return html
    import re

    from ..richtext import strip_emoji
    out = strip_emoji(html, emojis)
    if fallback is not None and not re.sub(r"<[^>]*>|\s|&nbsp;", "", out):
        return fallback
    return out


@dataclass
class Bit:
    """A piece of words; link: where a click goes (a fedtail: link), or ""; kind: what
    it is ("time", "vis", "edited", "old"…) — a window may draw one its own way (who
    sees it as the theme's picture)."""
    text: str
    link: str = ""
    tip: str = ""
    kind: str = ""


@dataclass
class CardWords:
    boosted: Bit | None = None        # "♻ Bob boosted · 14:20"
    meta: list = field(default_factory=list)    # [Bit]: the time, who sees, edited, old
    context: Bit | None = None        # what it answers ("↑ in reply to …"), or why not
    warning: str = ""                 # "Folded by filter «x» · ⚠ spoilers"; "" — none
    folded: bool = False              # closed whatever ui.expand_cw (a filter's "warn")
    my_replies: list = field(default_factory=list)  # [Bit] "↳ you replied …", newest few
    conversation: Bit | None = None   # "14 comments · 1 new · bob: “…”"
    reactions: str = ""               # "👍 3 :blobcat: 2"
    quote: Bit | None = None          # a quote as a line (or why it can't be shown)
    quote_inner: Bit | None = None    # "❝ quotes Bob's post" under a quote that quotes too
    newcomer: Bit | None = None       # "👤 New in this private talk: @eve" — see newcomers()
    thread_news: Bit | None = None    # "🔔 3 new in the thread": a followed thread's news
    title: str = ""                   # a post's title (Friendica): the bold line over its text


def newcomers(post, parent):
    """Who a private post brings into the talk: its author and those it mentions that the
    private post it answers neither came from nor named — they couldn't read the talk
    before, now they read this one (and what is quoted in it). [handle], in order; [] when
    it isn't a private answer to a private post, or the parent isn't known."""
    if post is None or post.visibility != "direct" or not isinstance(parent, Post) or \
            parent.visibility != "direct":
        return []
    known = {parent.author.id} | {m.id for m in parent.mentions}
    out = []
    for ident, handle in [(post.author.id, post.author.handle)] + \
            [(m.id, m.handle) for m in post.mentions]:
        if ident and ident not in known and handle not in out:
            out.append(handle)
    return out


DIRECT_MARKS = ("frame", "fill", "badge", "none")


def direct_mark(cfg, shape=None, entry=None, lane_private=False):
    """How a private message stands out among the posts, as in Fedilab (ui.direct_highlight,
    "theme" — the theme's [shape] direct): "frame" — a rounded frame in colors.direct with
    a light glow inwards, "fill" — the card tinted, "badge" — a plate "DM" by the name,
    "none". shape: the theme's [shape] (None: an interface without fedtail's themes — the
    terminal — gets the plate). entry given: "none" unless it is a private one.
    lane_private: the lane holds private messages only (Core.only_private) — "none"."""
    if lane_private:
        return "none"
    if entry is not None and getattr(real(entry), "visibility", "") != "direct":
        return "none"
    want = cfg["ui"].get("direct_highlight", "theme")
    if want == "theme":
        want = (shape or {}).get("direct", "frame") if shape is not None else "badge"
    return want if want in DIRECT_MARKS else "frame"


def thread_news_bit(spec):
    """"🔔 3 new in the thread" under a post whose followed thread has new replies."""
    n = spec.extra.get("thread_news") if spec is not None else None
    p = spec.post if spec is not None else None
    if not n or p is None:
        return None
    # it is about the news: always at the first of them (threads.open_at aside)
    return Bit("🔔 " + _("thread_news", n=n), thread_url(p.id, "first_unread"),
               _("thread_news_tip"), kind="thread_news")


def newcomer_bit(post, parent, cfg=None):
    """The "New in this private talk" line (ui.dm_newcomer: off — none)."""
    if cfg is not None and not cfg["ui"].get("dm_newcomer", True):
        return None
    who = newcomers(post, parent)
    if not who:
        return None
    ids = {post.author.handle: post.author.id} | {m.handle: m.id for m in post.mentions}
    return Bit("👤 " + _("dm_newcomer", who=", ".join("@" + h for h in who)),
               f"fedtail:account/{ids[who[0]]}" if ids.get(who[0]) else "",
               _("dm_newcomer_tip"), kind="newcomer")


def shown_text(p, cfg):
    """A post's HTML as a card shows it: without the "RE: <link>" paragraph servers add for
    clients that can't show quotes, when fedtail shows the quote itself (feed.quotes not
    "off") — decided here for every interface: Qt took it out, GTK and the web page showed
    the quote twice."""
    from ...model.text import without_quote_fallback
    mode = (cfg.get("feed") or {}).get("quotes", "card")
    return without_quote_fallback(p.text) if p.quote is not None and mode != "off" else p.text


def fold(html, cfg, in_thread=False):
    """feed.fold_chars: a long post in a lane shows its beginning and a button for the
    rest (an open thread always the whole). None — shown whole; else (the beginning's
    HTML, the button's words "Show all · 2345 chars")."""
    if in_thread:
        return None
    from ...model.text import fold_long
    got = fold_long(html, int((cfg.get("feed") or {}).get("fold_chars", 2000) or 0))
    if got is None:
        return None
    return got[0], _("fold_more", n=got[1])


def inner_quote_bit(quoted, mode="card"):
    """The quoted post's own quote, as Mastodon's page shows it: one line under the quote —
    "❝ quotes Bob's post", a link to its thread — never a card in a card (Mastodon gives
    that level as an id only, Akkoma whole; no client draws it framed). quoted: the Post
    quoted (Quote.post); None — nothing to say, as for a quote not shown (feed.quotes off,
    or pending, rejected…)."""
    if quoted is None or mode == "off":
        return None
    inner = getattr(quoted, "quote", None)
    if inner is None or inner.state != "accepted" or not inner.id:
        return None
    words = _("quote_inner_by", name=name_of(inner.post.author)) if inner.post is not None \
        else _("quote_inner")
    return Bit("❝ " + words, f"fedtail:thread/{inner.id}")


def quote_bit(quote, mode="card"):
    """A quoted post as one line: "❝ Bob's quote: …", or why it isn't shown and, where
    the reader may, a way to it all the same."""
    if quote is None or mode == "off":
        return None
    state, q, qid = quote.state, quote.post, quote.id
    if state != "accepted" or (q is None and not qid):
        key = "quote_" + state
        why = _(key) if _(key) != key else _("quote_unavailable")
        if qid and state in ("blocked_account", "blocked_domain", "muted_account"):
            return Bit("❝ " + why + " · " + _("quote_show_anyway"), f"fedtail:thread/{qid}")
        return Bit("❝ " + why)
    if q is None:
        return Bit("❝ " + _("quote_open"), f"fedtail:thread/{qid}")
    words = _("quote_by", name=name_of(q.author)) + ": " + (
        "⚠ " + q.warning if q.warning else snippet(q, 90))
    if q.media and not q.warning:
        words += " · " + _("quote_media", n=len(q.media))
    return Bit("❝ " + words, f"fedtail:thread/{q.id}")


def late_bit(spec, date):
    """A post that came late, put at the lane's end (feed.late_at_end): when it came;
    the tip says why it isn't where its time would put it. None — not one of those."""
    came = spec.extra.get("late") if spec is not None else None
    if not came:
        return None
    return Bit("⏱ " + _("late_mark", when=date(came)), tip=_("late_mark_tip"), kind="late")


def card_words(spec, cfg, date, in_thread=None):
    """The words of a card (spec: a CardSpec). date: a datetime in the theme's words."""
    entry = spec.entry
    p = real(entry)
    in_thread = spec.in_thread if in_thread is None else in_thread
    w = CardWords()
    if isinstance(entry, Share):
        by = entry.by
        text = "♻ " + _("boosted_by", name=emoji_cut(cfg, name_of(by), by.emojis, by.handle))
        if entry.created:
            text += " · " + _("boost_time", when=date(entry.created))
        w.boosted = Bit(text, f"fedtail:account/{by.id}")
    # ui.post_parts / ui.visibility_mark (common/cardparts): a part left out is not here
    if p.created and part_on(cfg, "time"):
        w.meta.append(Bit(date(p.created), thread_url(p.id, spec.open_at), kind="time"))
    if visibility_shown(cfg, p.visibility):
        w.meta.append(Bit(actions.vis_word(p.visibility), tip=actions.vis_word(p.visibility),
                          kind="vis"))
    mark = origin_bit(p, cfg)  # which software the post's server runs
    if mark is not None:
        w.meta.append(mark)
    where = place_bit(p, cfg)  # where it was written (GtS++)
    if where is not None:
        w.meta.append(where)
    if bot_mark(p.author, cfg):  # a bot, as its server says or lanes.extra_bots
        w.meta.append(Bit(_("bot"), kind="bot"))
    if p.edited and part_on(cfg, "edited"):
        w.meta.append(Bit(_("edited_mark"), f"fedtail:history/{p.id}",
                          _("edited_tip", when=date(p.edited)), kind="edited"))
    if spec.extra.get("via_tag"):  # card.why_home: in Home by a followed tag
        tag = spec.extra["via_tag"]
        w.meta.append(Bit("# " + _("via_tag", tag=tag), f"fedtail:tag/{tag}",
                          _("via_tag_tip", tag=tag), kind="via_tag"))
    if spec.extra.get("late"):  # came late, put at the lane's end (feed.late_at_end)
        w.meta.append(late_bit(spec, date))
    if spec.extra.get("deleted"):  # gone from its server, kept here
        w.meta.append(Bit("🗑 " + _("deleted_mark"), tip=_("deleted_mark_tip"), kind="deleted"))
    days = age_days(p, cfg)
    if days:
        w.meta.append(Bit(_("old_post", n=days), tip=_("old_post_tip"), kind="old"))
    parent = spec.parent
    if not in_thread:
        if parent == "missing":
            w.context = Bit(_("ctx_missing"))
        elif parent is None and p.reply_to and context_on(cfg):
            w.context = Bit(_("ctx_loading"))
        elif isinstance(parent, Post):
            w.context = Bit("↑ " + _("ctx_reply", name=emoji_cut(cfg, name_of(parent.author),
                                                     parent.author.emojis, parent.author.handle),
                                     text=snippet(parent, context_chars(cfg))),
                            f"fedtail:thread/{p.id}")
    warned = list(p.filtered) if not cfg["ui"].get("arts_mode") else []
    if p.warning or warned:
        w.warning = " · ".join(([_("filtered_by", title=", ".join(warned))] if warned else [])
                               + (["⚠ " + p.warning] if p.warning else []))
        w.folded = bool(warned)
    replied = part_on(cfg, "replied")
    for mine in list(spec.extra.get("my_replies") or ())[:3] if replied else ():
        when = date(mine.created) if mine.created else ""
        w.my_replies.append(Bit("↳ " + _("you_replied", when=when, text=snippet(mine, 80)),
                                f"fedtail:thread/{mine.id}"))
    conv = conversation_line(spec) if replied else None
    if conv is not None:
        w.conversation = Bit(conv[0], thread_url(conv[1], spec.open_at))
    if emoji_look(cfg) != "none" and part_on(cfg, "reactions"):
        reacted = sorted(((r.name, r.count) for r in p.reactions if r.count > 0),
                         key=lambda x: -x[1])
        w.reactions = " ".join((name if len(name) <= 4 else ":" + name.strip(":") + ":")
                               + f" {count}" for name, count in reacted[:12])
    w.quote = quote_bit(p.quote, cfg["feed"].get("quotes", "card"))
    if p.quote is not None and p.quote.state == "accepted":
        w.quote_inner = inner_quote_bit(p.quote.post, cfg["feed"].get("quotes", "card"))
    w.newcomer = newcomer_bit(p, parent, cfg)
    w.thread_news = thread_news_bit(spec)
    w.title = post_title(p)
    return w


__all__ = ["Bit", "CardWords", "card_words", "emoji_cut", "emoji_look", "inner_quote_bit",
           "name_of", "newcomer_bit", "origin_bit", "origin_name", "place_bit", "place_link",
           "post_title",
           "newcomers", "quote_bit", "shown_text", "thread_news_bit"]


def only_counts_differ(old, new):
    """Whether two versions of a lane's entry differ only in what the row of buttons
    under a post shows — the counts of replies, boosts, likes, and whether I liked,
    boosted, bookmarked it (and the dislikes). A refresh brings such changes for most posts
    on screen; a whole card rebuilt for each froze the window (551 ms, 29.10) and made its
    pictures load again."""
    if old is new or old == new:
        return False
    if isinstance(old, Share) != isinstance(new, Share):
        return False
    if isinstance(old, Share):
        if replace(old, post=new.post) != new:
            return False
        old, new = old.post, new.post
    if not isinstance(old, Post) or not isinstance(new, Post):
        return False
    return replace(old, counts=new.counts, mine=new.mine, dislikes=new.dislikes,
                   disliked=new.disliked) == new
