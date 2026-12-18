"""What the terminal interface shows and does, without Textual: posts turned into
lines, the Point-style command line carried out. Tested on its own."""

import textwrap
from dataclasses import dataclass, field
from datetime import datetime

from ...core import config
from ...i18n import _
from ...model import Share, real
from ...model.text import html_to_text, snippet
from ..common import actions
from ..common.cardtext import context_on, fold, link_card
from ..common.commands import Commands  # noqa: F401 — the TUI's, now shared


@dataclass
class Shown:
    """One post as lines: head (who, when, #alias), context (what it answers),
    body (the text, wrapped), foot (media, counters). kind: for colouring."""
    head: list = field(default_factory=list)   # [(kind, text)]
    context: str = ""
    body: list = field(default_factory=list)   # [str]
    cw: str = ""
    title: str = ""                            # a post's title (Friendica): bold over the text
    foot: str = ""
    above: list = field(default_factory=list)  # [(kind, text)] over the head: boosted
    colors: dict = field(default_factory=dict)  # {kind: "#rrggbb"}: my colour for a name
    pics: list = field(default_factory=list)   # [(line, Media)]: the body's lines that stand
    #                                            for a picture the author put in the text
    below: list = field(default_factory=list)  # [(kind, text)] under the text: a quote,
    #                                            reactions, "you replied", a conversation


def when(t):
    if t is None:
        return ""
    dt = t.astimezone()
    today = datetime.now().astimezone().date()
    return dt.strftime("%H:%M") if dt.date() == today else dt.strftime("%d.%m %H:%M")


def picture_line(n, alt=""):
    """The line that stands for a post's n-th picture inside its text (feed.inline_images):
    where the terminal draws it, or, with tui.pictures off / key, all there is of it."""
    alt = " ".join((alt or "").split())
    return _("tui_inline_pic_alt", n=n, alt=alt) if alt else _("tui_inline_pic", n=n)


def inline_pictures(post):
    """[(line, Media)] of the pictures a post holds between its paragraphs, in order."""
    out, n = [], 0
    for b in post.blocks:
        if b.kind == "image" and b.media is not None:
            n += 1
            out.append((picture_line(n, b.alt or b.media.alt), b.media))
    return out


def poll_line(poll, date=None):
    """A poll in words, as the windows' card says it: how many (people or votes), closed
    or until when, several may be picked."""
    date = date or when
    people = getattr(poll, "people", poll.voters)
    n = people if people is not None else poll.votes
    parts = [_("poll_people" if people is not None else "poll_votes", n=n)]
    if poll.expired:
        parts.append(_("poll_closed"))
    elif poll.expires is not None:
        parts.append(_("poll_until", when=date(poll.expires)))
    if poll.multiple and not poll.expired:
        parts.append(_("poll_multiple"))
    return " · ".join(parts)


def show_post(core, entry, alias=None, unread=False, number=None, width=80, parent=None,
              spec=None, open_cw=False, lane_private=False, answers=0):
    """entry: a Post or a Share (core.view). parent: the Post this one answers (for the
    context line), "missing", or None. spec: its CardSpec (common/lane.py) — the card's
    words then are the windows' (common/cardtext.py): who boosted it and when, edited,
    old, the warning a filter folds, the quote, reactions, "you replied", the
    conversation. open_cw: the text under a warning shown too (a thread's "open every
    CW"). lane_private: its lane or thread is private messages only (none marked out).
    answers: in a thread, the number of the comment it answers (threads.reply_to_number:
    "in reply to /12"; ^ goes there), 0 — not said."""
    p = real(entry)
    acc = p.author
    out = Shown()
    words = None
    if spec is not None:
        from ..common.cardtext import card_words
        words = card_words(spec, core.cfg, when, in_thread=number is not None)
    if number is not None:
        out.head.append(("num", f"/{number}" if number else "#"))
        if number and answers:
            out.head.append(("reply", f"{_('reply_to_words')} /{answers}"))
    from ..common.cardparts import part_on, visibility_shown
    from ..common.cardtext import number_alias
    # a numbered comment's #id (a3f/13) is its number and the thread's #id: said once
    if alias and part_on(core.cfg, "alias") and not number_alias(number, alias):
        out.head.append(("alias", f"#{alias}"))
    name = acc.name.strip()
    if name:  # feed.emoji off: the name without them (common/cardtext), as the windows
        from html import escape, unescape

        from ..common.cardtext import emoji_cut
        name = unescape(emoji_cut(core.cfg, escape(name), acc.emojis)).strip()
    # ui.post_parts: the @handle goes, the name stays (a name that is only the handle: kept)
    named = bool(name and name != acc.username)
    if part_on(core.cfg, "handle") or not named:
        out.head.append(("who", "@" + (acc.handle or "?")))
    if named:
        out.head.append(("name", name))
    if acc.color:  # people.nick_colors: who in my colour for them
        out.colors["who"] = out.colors["name"] = acc.color
    if part_on(core.cfg, "time"):
        out.head.append(("time", when(p.created)))
    if words is not None:
        if words.boosted is not None:
            out.above.append(("boost", words.boosted.text))
        if words.newcomer is not None:  # someone new in a private talk
            out.above.append(("newcomer", words.newcomer.text))
        for b in words.meta:
            # origin: a quiet word; place: where it was written (GtS++)
            if b.kind in ("edited", "old", "deleted", "late", "origin", "place"):
                out.head.append(("muted", b.text))
    elif isinstance(entry, Share):
        out.head.append(("boost", "♻ @" + (entry.by.handle or "?")))
    show_vis = visibility_shown(core.cfg, p.visibility)  # ui.visibility_mark
    if p.visibility == "direct":
        if show_vis:
            out.head.append(("direct", "✉"))
        from ..common.cardtext import direct_mark
        private = lane_private or spec is not None and spec.extra.get("lane_private", False)
        if direct_mark(core.cfg, None, p, private) == "badge":  # a red plate (frame, fill: row's)
            out.head.append(("dm_badge", f" {_('direct_badge')} "))
    elif p.visibility == "followers" and show_vis:
        out.head.append(("muted", "🔒"))
    if unread and part_on(core.cfg, "unread"):
        out.head.append(("unread", "●"))
    # feed.show_reply_context, for every interface
    if p.reply_to and context_on(core.cfg) and number is None:
        if parent == "missing":
            out.context = "↳ " + _("tui_parent_gone")
        elif parent is not None:
            out.context = "↳ @" + (parent.author.handle or "?") + ": " + \
                snippet(parent, max(20, width - 20))
        else:
            out.context = "↳ …"
    if words is not None and words.warning:
        out.cw = words.warning
    elif p.warning:
        out.cw = "⚠ " + p.warning
    if words is not None:
        out.title = words.title
    folded = words is not None and words.folded
    if (not p.warning and not folded) or ((config.expand_cw(core.cfg) or open_cw)
                                          and not folded):
        # feed.fold_chars: a long post's beginning in a lane; Enter opens the whole thread
        text = p.text
        if core.cfg["feed"].get("collapse_tags", True):  # a tail of #tags: "… +N",
            from ...model.text import collapse_tag_stuffing  # as the windows and the page
            text = collapse_tag_stuffing(text, full=number is not None)
        long = fold(text, core.cfg, in_thread=number is not None)
        from ..common.cardtext import emoji_cut  # feed.emoji off: none, as the windows
        shown = emoji_cut(core.cfg, long[0] if long else text, p.emojis)
        if p.blocks and not long:
            _blocks_body(core, p, out, width)  # the text as its author laid it out
        else:
            for para in html_to_text(shown).split("\n"):
                out.body += textwrap.wrap(para, max(20, width)) or [""]
        while out.body and not out.body[-1]:
            out.body.pop()
        if long:
            out.below.append(("muted", "▾ " + long[1] + " — Enter"))
    chars = actions.char_count(entry, core.cfg)
    foot = [chars] if chars else []  # card.char_count: first, on the left
    if p.media:
        foot.append(_("cli_media", n=len(p.media)))
        # what is in it, and how to see it: a video didn't look like one (29.10)
        if any(m.kind in ("video", "gifv", "audio") for m in p.media):
            foot.append("▶ " + _("tui_play_mark"))
        elif any(m.kind == "image" for m in p.media):
            foot.append("🖼 " + _("tui_view_mark"))
        from ..common.links import file_link
        files = [file_link(m)[0] for m in p.media if m.kind == "unknown"]
        if files:  # files attached: their names; v reads a text one (or opens the file)
            foot.append(", ".join(files) + " — v")
        from ..common.cardparts import far_note
        # not fetched by my server (too big): it plays from the author's (media.far_mark)
        for note in dict.fromkeys(n for n in (far_note(core.cfg, m) for m in p.media) if n):
            foot.append("↗ " + note)
    if p.poll:
        foot.append("📊 " + _("tui_poll") + ": " + poll_line(p.poll))
    from ..common.actions import post_counts, post_words, thread_count
    # the counters of the buttons ui.post_buttons lists; ui.post_counts off, without the
    # numbers — what's left is my own marks (★ liked, ♻ boosted), and none: no counters
    shown, counts = post_words(core.cfg), post_counts(core.cfg)
    for word, n, mark, mine in (("thread", thread_count(p), "⤷", False),
                                ("boost", p.counts.shares, "♻", p.mine.shared),
                                ("like", p.counts.likes, "★" if p.mine.liked else "☆",
                                 p.mine.liked)):
        if word not in shown:
            continue
        if counts:
            if n:
                foot.append(f"{mark} {n}")
        elif mine:
            foot.append(mark)
    if "like" in shown and (p.dislikes or p.disliked):  # Friendica's 👎, after the ☆
        if counts and p.dislikes:
            foot.append(f"👎 {p.dislikes}")
        elif p.disliked:
            foot.append("👎")
    if p.mine.bookmarked:
        foot.append("🔖")
    via = _via(core, entry)
    # every account in one window: the one that got it (and acts on it)
    if via and part_on(core.cfg, "via"):
        foot.append("⇄ " + via)
    out.foot = "  ".join(foot)
    # the page a post links to (feed.link_cards, "full" and "text" alike: a terminal
    # has no picture for it) — its title and site, as the windows' card says
    card = link_card(p, core.cfg)  # common/cardtext decides, for every interface
    if card is not None:
        site = card.provider or (card.url.split("/")[2] if "//" in card.url else "")
        out.below.append(("link", "🔗 " + " · ".join(x for x in (card.title, site) if x)))
    if words is not None:
        if words.quote is not None:
            out.below.append(("quote", words.quote.text))
        if words.quote_inner is not None:  # the quote quotes too: one more line
            out.below.append(("quote", "  " + words.quote_inner.text))
        if words.reactions:
            out.below.append(("muted", words.reactions))
        for b in words.my_replies:
            out.below.append(("myreply", b.text))
        if words.conversation is not None:
            out.below.append(("conv", words.conversation.text))
        if words.thread_news is not None:
            out.below.append(("newcomer", words.thread_news.text))
    return out


def _blocks_body(core, p, out, width):
    """out.body of a post with a layout (Post.blocks): its pieces of text as the text is
    shown, a line in the place of each picture (out.pics says which)."""
    from ..common.cardtext import emoji_cut
    n = 0
    for b in p.blocks:
        if b.kind == "text":
            for para in html_to_text(emoji_cut(core.cfg, b.html, p.emojis)).split("\n"):
                out.body += textwrap.wrap(para, max(20, width)) or [""]
        elif b.media is not None:
            n += 1
            line = picture_line(n, b.alt or b.media.alt)
            out.body.append(line)
            out.pics.append((line, b.media))


def _via(core, entry):
    try:
        return core.via(entry) or ""
    except (AttributeError, TypeError):  # a core without accounts merged (a fake)
        return ""


class DeleteGuard:
    """D #id deletes when it is said twice in a row about the same post, within a
    little while: the first time only asks (Enter again — gone)."""
    WINDOW = 30  # s

    def __init__(self, clock=None):
        import time
        self.clock = clock or time.monotonic
        self.asked = None  # (status id, when)

    def confirmed(self, sid):
        now = self.clock()
        if self.asked and self.asked[0] == sid and now - self.asked[1] <= self.WINDOW:
            self.asked = None
            return True
        self.asked = (sid, now)
        return False


def event_lines(parts):
    """An event's row (common/activity.EventParts) as lines of (kind, text, link):
    who (each name opens the person) — what · when, × (hides the row), a request's
    yes / no, the post it is about (opens its thread). Every link is a fedtail: one
    (common/links.py); link None — just words. The same parts the windows draw."""
    from ..common.activity import ANSWER_WORDS
    top = []
    if parts.notice:  # from the server itself: what happened, not who did it
        top.append(("notice", "⚠ " + parts.notice, None))
    else:
        for i, (who, link) in enumerate(parts.people):
            if i:
                top.append(("muted", ", ", None))
            top.append(("who", who, link))
        if parts.more:
            top.append(("name", " " + parts.more, None))
    top.append(("muted", " — " + parts.what + (f" · {parts.when}" if parts.when else ""),
                None))
    if parts.unread:
        top.append(("unread", " ●", None))
    top.append(("hide", "  [×]", parts.hide))
    lines = [top]
    for yes, no in parts.answers:  # waiting for my yes: answered right here
        line = []
        for url, (words, _tip) in zip((yes, no), ANSWER_WORDS, strict=True):
            if line:
                line.append(("muted", " ", None))
            line.append(("yes" if url == yes else "no", f"[{_(words)}]", url))
        lines.append(line)
    if parts.post:
        lines.append([("event_post", parts.post, parts.post_link)])
    if parts.answers:
        lines.append([("muted", _("tui_request_keys"), None)])
    return lines


