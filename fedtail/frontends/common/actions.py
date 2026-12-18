"""Which actions a post offers — the buttons under it and its ⋯ menu — and the link
each one follows (common/links.py). The card of either toolkit lays them out; what is
offered, when, and in which order is decided here.

`Ctx` is what the decisions need to know about the window: the config, who I am,
what the server can do, and the optional abilities (lists, other accounts, the whole
text from the author's server, translation…) a frontend may not have yet.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote as urlquote

from ...i18n import _, current_language
from ...model import Share, real
from .links import make, thread_url

MUTE_TAGS_SHOWN = 3  # feed.mute_tags_shown's default: a post's hashtags offered for muting

# words for a visibility in i18n: vis_public, vis_private (followers), vis_direct…
VIS_KEY = {"followers": "private"}


def vis_word(vis):
    return _("vis_" + VIS_KEY.get(vis, vis))


# fedtail's own pictures (frontends/iconpack.py) for a post's buttons and who sees it
ACTION_PICTURE = {"reply": "reply", "fav": "star", "boost": "boost", "thread": "thread",
                  "bookmark": "bookmark", "open": "open"}  # a dislike: the glyph 👎 only


def action_picture(action, active=False):
    """The picture of a button under a post (a done favourite: a full star), or None."""
    pic = ACTION_PICTURE.get(action)
    return "star_full" if pic == "star" and active else pic


def vis_picture(vis):
    return {"followers": "private"}.get(vis, vis)


@dataclass
class Ctx:
    cfg: dict
    me_id: str | None
    supports: Callable[[str], bool] = lambda _what: False
    subscribed: Callable | None = None      # fn(entry) -> bool, or None: no subscriptions
    thread_quiet: Callable | None = None    # fn(entry) -> bool, or None
    lists: bool = False                     # "Add to list" submenus
    act_as: Callable | None = None          # fn(entry) -> [(tag, label)] other accounts
    long_form: bool = False                 # "the whole text" from the author's server
    translate: bool = False
    translates: dict | None = None          # {from: [into]} the server's translator; None — ?
    quote_reply: bool = False               # "Reply with a quote" (needs an editor)
    in_thread: bool = False
    can_dislike: Callable | None = None     # fn(entry) -> bool (View.can_dislike), or None
    # the buttons the card's lane names, in order (its rule's `buttons`: CardSpec.buttons),
    # or None — by what the post is (button_words)
    buttons: tuple | None = None


# where an event's page lives on the servers that publish events (Mobilizon, Friendica,
# Hubzilla, Gancio…): a post there is offered the answers (going, maybe, not going)
EVENT_PATHS = ("/events/", "/event/", "/display/event", "/cal/")


def looks_like_event(p):
    """Is this post an event I could answer? Answered already (its .event), or its page an
    event's; never my own nor a post of my server (GtS++ answers remote events only).
    One its protocol says is an event (a Nostr calendar event) is, wherever it is."""
    if p.event or p.is_event:
        return True
    if "@" not in (p.author.handle or ""):
        return False
    page = (p.url or p.uri or "").lower()
    return any(x in page for x in EVENT_PATHS)


def can_translate(translates, lang, into=None):
    """Can the server's translator turn lang into mine (into)? Yes when it didn't say
    what it can (translates None or empty) or the post's language isn't known."""
    if not translates or not lang:
        return True
    into = (into or current_language()).split("-")[0]
    return any(t.split("-")[0] == into for t in translates.get(lang) or ())


@dataclass(frozen=True)
class Button:
    """One button under a post. action: what its link does (fedtail:<action>/<id>);
    icons: freedesktop icon names to try; glyph: when there is no icon; count: "" or
    " · 3"; who: the link a right click follows (who liked / boosted), or ""."""
    action: str
    icons: tuple
    glyph: str
    label: str
    count: str = ""
    active: bool = False
    url: str = ""
    who: str = ""


REPORT_REASONS = ("spam", "legal", "violation", "other")


def report_public(p):
    """Is a report of this post published for all to see, not told to moderators? A
    Nostr post's (NIP-56: a signed event on the relays, under my name)."""
    return (real(p).url or "").startswith("nostr:")


def report_reasons(p):
    """The kinds of report a post can get: no "breaks the server's rules" where there is
    no server (Nostr)."""
    return tuple(r for r in REPORT_REASONS if r != "violation" or not report_public(p))


def report_note(p):
    """What a report form says over it, or None: that a Nostr report is public."""
    return _("report_public") if report_public(p) else None


def report_forward(cfg, handle, post=None):
    """A report's "forward to their moderators too": (its words, ticked) for someone of
    another server — ticked as post.report_forward says; None for my own server's (no
    one else to forward to), and for a Nostr post (no moderators to forward to). Every
    window's report form asks this (the terminal's and the web page's said "{host}",
    unticked, for anyone: 21.11)."""
    if "@" not in (handle or "") or (post is not None and report_public(post)):
        return None
    return (_("report_forward", host=handle.split("@")[-1]),
            bool((cfg.get("post") or {}).get("report_forward", True)))


def can_boost(p):
    """Can this post be boosted? Public and quiet public only: a followers' or a direct
    post the server refuses — every interface asks this (the phone offered it on every
    post, 31.10)."""
    return p.visibility in ("public", "unlisted")


def char_count(entry, cfg):
    """card.char_count: how many characters the post's text has, as the row under it
    says it on the left ("312 chars"); "" — off, or no text."""
    if not (cfg.get("ui") or {}).get("char_count", False):
        return ""
    from ...model.text import html_to_text
    n = len(html_to_text(real(entry).text))
    return _("char_count", n=n) if n else ""


def act_as_of(view, cfg):
    """What Ctx.act_as takes — fn(entry) → [(tag, "@acct")], the accounts that could
    act on a post — or None: only with all accounts in one window (the merged core says
    who else is there) and ui.act_as on. The one rule of every interface: each had its
    own copy of it, the terminal none ("one account a terminal", though it merges them
    too — 23.11)."""
    if not (cfg.get("ui") or {}).get("act_as", True):
        return None
    try:
        if not view.others:
            return None
        fn = view.act_accounts
    except AttributeError:  # one account: nobody else to act as
        return None
    return lambda entry: fn(entry)


def thread_count(entry):
    """The Thread button's number: the whole thread's comments when the core learned
    them (feed.thread_size_minutes, core/threadsize.py), else the post's direct replies
    — all Mastodon says (a boosted comment in a busy thread showed none, 23.11)."""
    c = real(entry).counts
    return max(c.thread, c.replies)


# a lane's word for a button (atoms.CARD_BUTTONS) → the action of its link
BUTTON_ACTION = {"reply": "reply", "like": "fav", "dislike": "dislike", "boost": "boost",
                 "thread": "thread", "bookmark": "bookmark", "read": "readone", "open": "open"}
# what a post of a server offers when its lane names nothing, and what a post no server
# knows does (an RSS feed's item, core/rss.py: nobody to answer, like or boost it)
POST_BUTTONS = ("reply", "like", "boost", "thread", "bookmark", "read")
LOCAL_BUTTONS = ("open", "bookmark", "read")


def local_only(p):
    """Is this a post no server knows — an RSS feed's item (core/rss.py)?"""
    from ...core.rss import is_rss
    return is_rss(str(p.id))


def _can(word, p, ctx, unread):
    """Can this post take this button now? Whatever a lane asks, a button that would
    only be refused isn't drawn."""
    if word in ("reply", "like"):
        return not local_only(p)
    if word == "dislike":  # Friendica's: the core decides where (core/dislikes.py)
        return bool(ctx.can_dislike and not local_only(p) and ctx.can_dislike(p))
    if word == "boost":
        return not local_only(p) and can_boost(p)
    if word == "thread":
        return not ctx.in_thread and not local_only(p)
    if word == "read":
        return bool(unread)
    if word == "open":
        return bool(p.url or p.uri)
    return word == "bookmark"


def button_words(entry, ctx, unread=False):
    """Which buttons stand under this post, in order (atoms.CARD_BUTTONS' words) — the
    one answer of every interface (the page and the phone had lists of their own, each
    in its own order: 24.11). The lane's own `buttons` when its rule names them
    (ctx.buttons); else by what the post is — a server's post: reply, like, boost,
    thread, bookmark (ui.bookmark_button), read (read.read_button); an RSS item: open,
    bookmark, read. Either way only what this post can take (_can)."""
    p = real(entry)
    words = ctx.buttons
    if words is None:
        words = LOCAL_BUTTONS if local_only(p) else POST_BUTTONS
        if not ctx.cfg["ui"].get("bookmark_button", True):
            words = tuple(w for w in words if w != "bookmark")
        if not ctx.cfg["read"].get("read_button", False):
            words = tuple(w for w in words if w != "read")
    shown = post_words(ctx.cfg)  # ui.post_buttons: a word it leaves out is gone everywhere
    out = [w for w in words if w in BUTTON_ACTION and _can(w, p, ctx, unread)
           and (w in shown or w not in LISTED)]
    if "like" in out and _can("dislike", p, ctx, unread):  # 👎 stands next to the 👍
        out.insert(out.index("like") + 1, "dislike")
    return out


# the words ui.post_buttons governs; bookmark, read and open have keys of their own
LISTED = ("reply", "boost", "like", "thread")


def post_words(cfg):
    """The words ui.post_buttons lists (the buttons, and "more": the ⋯), in its order."""
    from ...core.config import POST_WORDS
    return [w for w in (cfg.get("ui") or {}).get("post_buttons", POST_WORDS)
            if w in POST_WORDS]


def more_button(cfg):
    """Is the ⋯ button under a post on (ui.post_buttons lists "more")? Off, the post's
    menu stays where a gesture opens it: a right click, a long press."""
    return "more" in post_words(cfg)


def post_counts(cfg):
    """Do the buttons carry their numbers (ui.post_counts)?"""
    return bool((cfg.get("ui") or {}).get("post_counts", True))


def _who_supported(ctx, kind):
    """Can the server list who reacted this way? Dislikes: Friendica's `dislike` feature."""
    return ctx.supports("dislike" if kind == "disliked_by" else kind)


def buttons(entry, ctx, unread=False, open_at="post"):
    """The buttons under a post, in order (button_words decides which). open_at: where
    its thread opens (the card's CardSpec.open_at)."""
    p = real(entry)
    sid = entry.id  # a boost: its own id (the window finds the post in it)
    counts = post_counts(ctx.cfg)
    n = lambda x: f" · {x}" if x and counts else ""  # noqa: E731
    fav, boosted, marked = p.mine.liked, p.mine.shared, p.mine.bookmarked
    down = p.disliked
    made = {
        "reply": lambda: Button("reply", ("mail-reply-sender",), "↩", _("reply")),
        "like": lambda: Button("fav", ("rating", "starred-symbolic") if fav else
                               ("rating-unrated", "non-starred-symbolic"),
                               "★" if fav else "☆", _("faved") if fav else _("fav"),
                               n(p.counts.likes), fav),
        "dislike": lambda: Button("dislike", (), "👎", _("disliked") if down else _("dislike"),
                                  n(p.dislikes), down),
        "boost": lambda: Button("boost", ("media-playlist-repeat", "retweet"), "♻",
                                _("boosted") if boosted else _("boost"),
                                n(p.counts.shares), boosted),
        "thread": lambda: Button("thread", ("view-list-tree", "format-indent-more"), "⤷",
                                 _("thread"), n(thread_count(p))),
        "bookmark": lambda: Button("bookmark", ("bookmark-new", "bookmarks"), "🔖",
                                   _("unbookmark") if marked else _("bookmark"), "",
                                   marked),
        "read": lambda: Button("readone", ("mail-mark-read", "object-select-symbolic"),
                               "✓", _("mark_one_read")),
        "open": lambda: Button("open", ("internet-web-browser", "web-browser-symbolic"),
                               "↗", _("open_browser")),
    }
    done = []
    for word in button_words(entry, ctx, unread):
        b = made[word]()
        who = {"fav": ("favourited_by", p.counts.likes),
               "dislike": ("disliked_by", p.dislikes),
               "boost": ("reblogged_by", p.counts.shares)}.get(b.action)
        right = make(who[0], sid) if who and who[1] and _who_supported(ctx, who[0]) else ""
        url = thread_url(sid, open_at) if b.action == "thread" else \
            (p.url or p.uri) if b.action == "open" else make(b.action, sid)
        done.append(Button(b.action, b.icons, b.glyph, b.label, b.count, b.active, url,
                           right))
    return done


@dataclass(frozen=True)
class Item:
    """One line of a post's menu. kind:
      link        follow url (a fedtail: link, through the window's on_link)
      open        open url outside (the browser)
      copy        put text on the clipboard
      lists       a submenu "Add to list" for the account in data
      act_as      a submenu: data = [(label, entry, tag, action)] — do it as another account
      long_form   the whole text from the author's server (data: the entry)
      translate   translate the post
      quote_reply reply quoting the post's text
      separator   a line
    """
    kind: str
    label: str = ""
    url: str = ""
    text: str = ""
    data: object = None
    tool: str = ""    # its name among the tools over a post (TOOLS), "" — the menu's only
    on: bool = False  # a toggle's state (a thread followed, muted): the tool's look
    group: str = ""   # its submenu (GROUPS) with ui.menu_groups; "" — the menu's top


# the tools over a post (ui.hover_tools): seen while the mouse is on it, at its top
# right, each one of the ⋯ menu's items — out of the menu then, where they show (the
# windows); name → (the picture, iconpack's name; the glyph without pictures)
TOOLS = {"open": ("open", "↗"), "copy_link": ("copy", "⧉"), "translate": ("translate", "文"),
         "quote": ("quote", "❝"), "reply_quote": ("reply_quote", "↩❝"),
         "sub_thread": ("follow_thread", "⚑"), "mute_thread": ("mute", "🔇"),
         "read_upto": ("mark_read", "✓"), "edit": ("edit", "✎"), "delete": ("delete", "✕")}


SEP = Item("separator")


def code_to_line(cfg):
    """Does a click on a post's #abc put it into the command line (ui.code_click "line",
    or "auto" with point.im's command line on: ui.command_line) — or open its thread?"""
    ui = cfg.get("ui") or {}
    how = ui.get("code_click", "auto")
    return how == "line" or (how == "auto" and bool(ui.get("command_line", False)))


def short_id_tip(cfg):
    """What a post's #abc says under the mouse: what a click on it does (ui.code_click)."""
    return _("short_id_tip_line" if code_to_line(cfg) else "short_id_tip")


def hover_tools(cfg):
    """The tools over a post the config asks for (ui.hover_tools), in its order."""
    return [t for t in (cfg.get("ui") or {}).get("hover_tools") or () if t in TOOLS]


def tools(entry, ctx, short_id=None, unread=False):
    """The tools over a post (ui.hover_tools), in the config's order: [(item, picture,
    glyph)] — the menu's own items (what each does, when it's offered: the menu's
    rules), only those this post has now."""
    wanted = hover_tools(ctx.cfg)
    if not wanted:
        return []
    have = {it.tool: it for it in _menu(entry, ctx, short_id, unread) if it.tool}
    return [(have[t], *TOOLS[t]) for t in wanted if t in have]


# the submenus of a post's menu (ui.menu_groups), in this order, after its top items
GROUPS = ("author", "thread", "more")


def _group_label(group, entry):
    if group == "author":
        return _("menu_author", acct="@" + real(entry).author.handle)
    return _("menu_" + group)


def menu(entry, ctx, short_id=None, unread=False, without_tools=False, nested=False):
    """The ⋯ menu of a post, top to bottom. without_tools: the window shows the tools
    over the post (ui.hover_tools) — those items are there, not here (08.11: a menu of
    thirty lines). nested: the window draws submenus — with ui.menu_groups the items
    about the author, the thread and the rest go into "Author ▸", "Thread ▸", "More ▸"
    (Item kind "submenu", its items in data); a group of one stays in the top."""
    out = _menu(entry, ctx, short_id, unread)
    if without_tools:
        shown = set(hover_tools(ctx.cfg))
        out = [it for it in out if it.tool not in shown]
    if nested and (ctx.cfg.get("ui") or {}).get("menu_groups", True):
        groups = {g: [it for it in out if it.group == g] for g in GROUPS}
        top = [it for it in out if it.group not in groups or len(groups[it.group]) < 2]
        subs = [Item("submenu", _group_label(g, entry), data=_tidy(groups[g]))
                for g in GROUPS if len(groups[g]) >= 2]
        out = top + ([SEP] if subs else []) + subs
    return _tidy(out)


def media_items(cfg, m):
    """A picture's own menu (a right click on it; a long press on the phone): save it,
    open it, copy its link — and look it up elsewhere (media.image_search,
    core/lookup.py). Item kinds: "save" (the window's own saving), "open", "copy"."""
    from ...core.lookup import image_search
    url = m.url or m.remote_url or m.preview
    out = [Item("save", _("save_image") if m.kind == "image" else _("save_media")),
           Item("open", _("open_browser"), url=url),
           Item("copy", _("copy_link"), text=url)]
    found = image_search(cfg, m)
    if found:
        out.append(SEP)
        out += [Item("open", _("image_search_in", name=name), url=link)
                for name, link in found]
    return out


def _tidy(out):
    tidy = []  # no line first, last or twice
    for it in out:
        if it.kind == "separator" and (not tidy or tidy[-1].kind == "separator"):
            continue
        tidy.append(it)
    while tidy and tidy[-1].kind == "separator":
        tidy.pop()
    return tidy


def post_text(p):
    """A post's words as plain text for the clipboard: the warning, a blank line, the
    text; "" when it has none (pictures only)."""
    from ...model.text import html_to_text
    return "\n\n".join(t for t in (p.warning.strip(), html_to_text(p.text)) if t)


def _menu(entry, ctx, short_id=None, unread=False):
    p = real(entry)
    sid = entry.id
    url = p.url or p.uri
    out = [Item("open", _("open_browser"), url=url, tool="open"),
           Item("copy", _("copy_link"), text=url, tool="copy_link")]
    words = post_text(p)
    if words:  # what it says, as plain text (its warning first): to paste anywhere
        out.append(Item("copy", _("copy_text"), text=words))
    # (#abc to copy: not here — a click on the code opens the thread or puts it into
    # the command line, ui.code_click; 08.11)
    author = p.author
    booster = entry.by if isinstance(entry, Share) and entry.by.id != author.id else None
    # @user@server of who wrote it (and who boosted it): to call them anywhere
    for acc in [author] + ([booster] if booster else []):
        out.append(Item("link", _("copy_handle_of", acct="@" + acc.handle),
                        url="fedtail:copyhandle/" + urlquote(acc.handle, safe=""),
                        group="author"))
    # the author's display name and the time it was delivered: to paste anywhere (06.12)
    from .cardtext import name_of
    out.append(Item("copy", _("copy_name_of", name=name_of(author)), text=name_of(author),
                    group="author"))
    if p.created:
        stamp = p.created.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        out.append(Item("copy", _("copy_time_of", time=stamp), text=stamp, group="more"))
    if ctx.lists and (ctx.cfg.get("lists") or {}).get("enabled", True):  # lists.enabled
        # a boost has two people: the one who wrote it and the one who boosted it (a
        # relay bot, say) — each by name, so it's clear who goes into the list
        who = [(author, "add_to_list_author")]
        if booster:
            who.append((booster, "add_to_list_booster"))
        for acc, key in who:
            if acc.id == ctx.me_id:
                continue
            out.append(Item("lists", _(key, acct="@" + acc.handle) if len(who) > 1
                            else _("add_to_list"), data=acc, group="author"))
    approval = p.policy.can_quote if p.policy else ""
    if ctx.cfg["post"].get("quote_action", True) and approval in ("automatic", "manual"):
        out.append(Item("link", _("quote") if approval == "automatic" else _("quote_ask"),
                        url=make("quote", p.id), tool="quote"))
    elif ctx.cfg["post"].get("quote_link", True) and p.visibility in ("public", "unlisted") \
            and (p.url or p.uri):
        # no quoting here (the author, or a server without it: GoToSocial, before 4.5):
        # a post of mine with its address under my words
        out.append(Item("link", _("quote_link"), url=make("quotelink", p.id), tool="quote"))
    if ctx.act_as is not None:
        others = ctx.act_as(entry)
        if others:
            out.append(Item("act_as", _("act_as"), data=[
                (_(key, acct=label), entry, tag, action) for tag, label in others
                for action, key in (("fav", "act_as_fav"), ("boost", "act_as_boost"),
                                    ("reply", "act_as_reply"))]))
    if ctx.long_form and "@" in author.handle and p.uri:
        out.append(Item("long_form", _("long_form"), data=entry))
    lang = p.lang.split("-")[0]
    every = ctx.cfg.get("feed", {}).get("translate_all", False)  # Fedilab's way: any post at all
    if ctx.translate and p.text and (every or (lang and lang != current_language())) and \
            can_translate(ctx.translates, lang):
        out.append(Item("translate", _("translate"), tool="translate"))
    if ctx.quote_reply and ctx.me_id:
        out.append(Item("quote_reply", _("reply_quote"), tool="reply_quote"))
    # what it says, in a fact-checker (card.fact_check; core/lookup.py decides)
    from ...core.lookup import fact_check
    for name, link in fact_check(ctx.cfg, entry):
        out.append(Item("open", _("fact_check_in", name=name), url=link))
    if ctx.cfg["post"].get("invite", True):
        out.append(Item("link", _("invite"), url=make("invite", sid), group="thread"))
    # what the row under the post doesn't offer here (the lane's `buttons`,
    # ui.bookmark_button) and this post can take: in the menu, so nothing is lost — and
    # never twice
    row = button_words(entry, ctx, unread)
    for word, label in (("reply", _("reply")),
                        ("like", _("faved") if p.mine.liked else _("fav")),
                        ("boost", _("boosted") if p.mine.shared else _("boost")),
                        ("thread", _("thread")),
                        ("bookmark", _("unbookmark") if p.mine.bookmarked
                         else _("bookmark"))):
        if word not in row and _can(word, p, ctx, unread):
            out.append(Item("link", label, url=make(BUTTON_ACTION[word], sid)))
    if unread:  # by hand, whatever read.mark_read says
        out.append(Item("link", _("mark_one_read"), url=make("readone", sid)))
        out.append(Item("link", _("mark_read_upto"), url=make("readupto", sid),
                        tool="read_upto", group="thread"))
    # who liked, who boosted; quotes of my post; my post out of someone's quote
    sup = ctx.supports
    if sup("reactions") or p.reactions:  # an emoji of mine on it (Akkoma, Misskey…)
        out.append(Item("link", _("react_menu") + "…", url=make("react", sid)))
    for kind, count in (("favourited_by", p.counts.likes), ("disliked_by", p.dislikes),
                        ("reblogged_by", p.counts.shares)):
        if _who_supported(ctx, kind) and count:
            out.append(Item("link", _("who_" + kind + "_n", n=count), url=make(kind, sid),
                            group="more"))
    if p.card and p.card.url.startswith("https://") and sup("link_timeline"):
        out.append(Item("link", _("link_posts"), url=make("linkposts", sid), group="more"))
    post_cfg = ctx.cfg.get("post") or {}
    # GtS++: an answer to an event (core/serverside.py), where the post is one
    if sup("events") and looks_like_event(p):  # servers.event_answers: the core's say
        for answer in ("going", "maybe", "declined"):
            now = p.event == answer or (answer == "going" and p.event == "pending")
            out.append(Item("link", _("event_" + answer), url=make("rsvp" + answer, sid),
                            on=now, group="more"))
        if p.event:
            out.append(Item("link", _("event_none"), url=make("rsvpnone", sid), group="more"))
    # bookmark folders (Pleroma, Akkoma, GtS++): into one, or a new one
    if post_cfg.get("bookmark_folders", True) and sup("bookmark_folders"):
        out.append(Item("link", _("bookmark_folder"), url=make("bmfolder", sid), group="more"))
    if author.id == ctx.me_id and sup("delivery_report") and \
            p.visibility != "direct" and not local_only(p):
        out.append(Item("link", _("delivery") + "…", url=make("delivery", sid), group="more"))
    if author.id == ctx.me_id and sup("quotes") and p.visibility in ("public", "unlisted"):
        out.append(Item("link", _("quotes_of"), url=make("quotes", sid), group="more"))
    quoted_post = p.quote.post if p.quote else None
    if quoted_post is not None and quoted_post.author.id == ctx.me_id and \
            sup("quotes") and author.id != ctx.me_id:
        out.append(Item("link", _("revoke_quote"), url=make("revokequote", sid),
                        group="more"))
    # always offered: a server that can't mute a thread (GoToSocial) gets it done here
    if ctx.thread_quiet is not None or sup("mute_thread"):
        muted = bool(p.mine.muted) or bool(ctx.thread_quiet and ctx.thread_quiet(entry))
        out.append(Item("link", _("unmute_thread" if muted else "mute_thread"),
                        url=make("unmutethread" if muted else "mutethread", sid),
                        tool="mute_thread", on=muted, group="thread"))
    if ctx.subscribed is not None:
        out.append(SEP)
        on = ctx.subscribed(entry)
        out.append(Item("link", _("unsub_thread" if on else "sub_thread"),
                        url=make("unsub" if on else "sub", sid), tool="sub_thread", on=on,
                        group="thread"))
    if sup("filter_status"):
        out.append(Item("link", _("hide_post"), url=make("hidepost", sid), group="more"))
    if ctx.cfg.get("lanes") is not None:  # which lanes take it, and by which rule
        out.append(Item("link", _("why_here"), url=make("why", sid), group="more"))
    if (ctx.cfg.get("debug") or {}).get("raw_json"):  # the post as the server gave it
        out.append(Item("link", _("raw_json"), url=make("raw", sid), group="more"))
    if (ctx.cfg.get("feed") or {}).get("around_post"):  # what came just before and after it
        out.append(Item("link", _("around_post"), url=make("around", sid), group="more"))
    if author.id != ctx.me_id:
        out.append(SEP)
        out.append(Item("link", _("mute_acct", acct=author.handle) + "…", url=make("mute", sid),
                        group="author"))
        # its hashtags, each muted in one click (into the filter of muted hashtags)
        most = int((ctx.cfg.get("feed") or {}).get("mute_tags_shown", MUTE_TAGS_SHOWN))
        tags = list(dict.fromkeys(t.lower() for t in p.tags or ()))
        for tag in tags[:most]:
            out.append(Item("link", _("tag_mute", tag=tag), url=make("mutetag", urlquote(tag)),
                            group="author"))
        if tags[most:]:  # the rest: a list to choose from (links.py "tagsrest")
            out.append(Item("link", _("tags_rest", n=len(tags) - most),
                            url=make("tagsrest", urlquote(" ".join(tags[most:]), safe="")),
                            group="author"))
        out.append(Item("link", _("block_acct", acct=author.handle), url=make("block", sid),
                        group="author"))
        domain = author.handle.partition("@")[2]
        if domain:
            out.append(Item("link", _("block_domain", domain=domain),
                            url=make("blockdomain", sid), group="author"))
        if not ctx.cfg["ui"]["arts_mode"]:
            out.append(Item("link", _("report"), url=make("report", sid), group="author"))
    mine = (entry.by if isinstance(entry, Share) else author).id == ctx.me_id
    if mine:
        out.append(SEP)
        if p.editable:
            out.append(Item("link", _("edit"), url=make("edit", sid), tool="edit"))
        if p.visibility in ("public", "unlisted"):
            out.append(Item("link", _("unpin") if p.mine.pinned else _("pin"),
                            url=make("unpin" if p.mine.pinned else "pin", p.id)))
        out.append(Item("link", _("delete"), url=make("delete", sid), tool="delete"))
        if ctx.cfg["post"].get("redraft", True):
            out.append(Item("link", _("redraft"), url=make("redraft", sid)))
    return out


__all__ = ["Button", "Ctx", "Item", "SEP", "VIS_KEY", "button_words", "buttons",
           "can_translate", "looks_like_event",
           "media_items", "menu", "vis_word"]
