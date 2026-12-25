"""One post on screen, and the "new below" divider."""

from dataclasses import replace
from urllib.parse import quote, unquote

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...core import config
from ...i18n import _
from ...model import Share
from ...model.text import (
    collapse_tag_stuffing,
    html_to_text,
    is_bot,
    snippet,
    without_quote_fallback,
)
from ..common import actions, cardparts, postlayout
from ..common.cardtext import (
    context_chars,
    direct_mark,
    emoji_cut,
    emoji_look,
    fold,
    indent_of,
    inner_quote_bit,
    late_bit,
    link_card,
    newcomer_bit,
    number_alias,
    only_counts_differ,
    origin_bit,
    place_bit,
    post_title,
    shown_text,
    thread_news_bit,
)
from ..common.lane import (  # noqa: F401  (Qt's names)
    VIDEO_EXT,
    CardSpec,
    conversation_line,
    decode_side,
    make_spec,
    thumb_box,
)
from ..common.lane import true_kind as _true_kind
from ..common.links import THREAD_AT, file_link
from ..richtext import link_chars, plain_tip, spaced
from .gone import drop
from .text import clean, display_name, emojify, esc, link

RAIL_W = 20
THUMB_H = 170
THUMB_MAX_W = 380
# fedtail's own pictures for a post's buttons (frontends/qt/icons.py)
VIS_WORD = {"public": "pub", "unlisted": "unl", "followers": "priv", "direct": "dm"}
VIS_KEY = {"followers": "private"}  # the words for it in i18n: vis_private
QUOTE_SHOWN = {"accepted"}


class ClickLabel(QLabel):
    clicked = Signal()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(e)


class ClickFrame(QFrame):
    clicked = Signal()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(e)


def _host(url):
    from urllib.parse import urlsplit
    host = urlsplit(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def _fill_html(fmt, **parts):
    """A theme's words with HTML put in: the words' own letters escaped ("<{name}>" in
    the psi theme stays angle brackets), the parts as they are."""
    from string import Formatter
    out = []
    for literal, key, _spec, _conv in Formatter().parse(fmt):
        out.append(esc(literal))
        if key is not None:
            out.append(parts.get(key, ""))
    return "".join(out)


def emoji_reactions(post):
    """[(name, count)] — emoji reactions where the server passes them on (Akkoma,
    Pleroma, Fedibird, Iceshrimp and kin), the most given first."""
    return sorted(((r.name, r.count) for r in post.reactions if r.count > 0),
                  key=lambda r: -r[1])


def _set_prop(w, name, value):
    if w.property(name) != value:
        w.setProperty(name, value)
        w.style().unpolish(w)
        w.style().polish(w)


class WrapLabel(QLabel):
    """A word-wrapped label that always takes the height its text needs at the
    width it actually got. Plain QLabel, deep in nested layouts, sometimes gets
    a height computed for another width, and the last lines get cut off."""

    _fit_for = None  # (width, text) the minimum height was last worked out for

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not self.wordWrap():
            return
        # laying out rich text is the costly part, and a resize that only changes the
        # height (the one setMinimumHeight itself causes) can't change the answer
        key = (self.width(), self.text())
        if key == self._fit_for:
            return
        self._fit_for = key
        h = self.heightForWidth(self.width())
        if h > 0 and h != self.minimumHeight():
            self.setMinimumHeight(h)


class SeparatorRow(QWidget):
    """'new below · 12' between what was read and what wasn't."""

    def __init__(self, spec, ctx):
        super().__init__()
        self.spec = spec
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 6, 0, 6)
        h.setSpacing(12)
        lines = ctx.theme.shape["card_style"] == "card"
        if lines:
            left = QFrame()
            left.setObjectName("sepLine")
            h.addWidget(left, 1)
        self.label = QLabel(spec.extra["separator"])
        self.label.setObjectName("sepText")
        h.addWidget(self.label, 0 if lines else 1)
        if lines:
            right = QFrame()
            right.setObjectName("sepLine")
            h.addWidget(right, 1)

    status_id = None
    real_id = None

    def update_spec(self, spec):
        self.spec = spec
        self.label.setText(spec.extra["separator"])

    def set_unread(self, _unread):
        pass


class EventRow(QWidget):
    """An event's row in any lane that takes events — Activity, Requests, a lane of
    one's own (common/activity.EventParts, the same parts every interface draws): who —
    what · when, the post it is about, × and a request's yes / no. Every button is a
    fedtail: link (common/links.py). Unread until seen on screen, as a post is; seen
    here is seen everywhere (its key goes to LaneModel.read)."""

    def _names_emoji(self, lab, html, emojis):
        """:blobcat: in the names: the server's pictures, as on a card (PostRow's
        _emoji_label; feed.emoji, feed.custom_emoji) — they stood as :code: (30.10)."""
        if not emojis:
            return
        look = emoji_look(self.ctx.cfg)  # common/cardtext: one rule for every interface
        if look == "none":
            lab.setText(emoji_cut(self.ctx.cfg, html, emojis))
            return
        if look == "text" or getattr(self.ctx, "images", None) is None:
            return
        lab.ensurePolished()
        px = max(14, lab.fontMetrics().height())

        _emoji_into(lab, html, emojis, px, self.ctx.images)


    real_id = None

    def __init__(self, spec, ctx):
        super().__init__()
        self.ctx = ctx
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 2, 0, 2)
        self.card = None
        self.update_spec(spec)

    @property
    def status_id(self):
        return self.spec.key  # "event:<id>": what LaneModel.read marks seen

    def update_spec(self, spec):
        from ..common.activity import ANSWER_WORDS, event_parts
        self.spec = spec
        if self.card is not None:
            drop(self.card, self.lay)
        theme, link = self.ctx.theme, self.ctx.on_link
        dismiss_one = bool(self.ctx.supports("dismiss_one")) if self.ctx.supports else True
        parts = event_parts(spec.extra["row"], theme.date, dismiss_one)
        card = self.card = QFrame()
        card.setObjectName("card")
        card.setProperty("kind", parts.kind)  # what it is about: tests, stylesheets
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 10, 16, 10)
        v.setSpacing(4)
        text, muted = theme.c["text"].name(), theme.c["muted"].name()
        if parts.notice:  # from the server itself: what happened, not who did it
            who = f"<b>⚠ {esc(parts.notice)}</b>"
        else:
            who = ", ".join(f'<a href="{esc(u)}" style="text-decoration:none;color:{text};">'
                            f"<b>{esc(n)}</b></a>" for n, u in parts.people)
            who += (" " + esc(parts.more)) if parts.more else ""
        html = (f'{who} <span style="color:{muted};">— {esc(parts.what)}'
                + (f" · {esc(parts.when)}" if parts.when else "") + "</span>")
        top = WrapLabel(html)
        top.setTextFormat(Qt.TextFormat.RichText)
        self._names_emoji(top, html, [e for es in parts.emojis for e in es])
        top.setWordWrap(True)
        top.setToolTip(plain_tip(parts.tip))  # names in it: not ours
        top.linkActivated.connect(link)
        line = QHBoxLayout()
        line.addWidget(top, 1)
        x = QPushButton("×")
        x.setObjectName("tool")  # as wide as the theme's padding needs (a fixed 28 px cut the
        # cross down to a dot in a roomy theme)
        x.setToolTip(parts.hide_tip)
        x.clicked.connect(lambda _c=False, u=parts.hide: link(u))
        line.addWidget(x, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(line)
        for yes, no in parts.answers:  # waiting for my yes: answered right here
            row = QHBoxLayout()
            row.addStretch(1)
            for url, (words, tip) in zip((yes, no), ANSWER_WORDS, strict=True):
                b = QPushButton(_(words))
                b.setObjectName("primary" if url == yes else "tool")
                b.setToolTip(_(tip))
                b.clicked.connect(lambda _c=False, u=url: link(u))
                row.addWidget(b)
            v.addLayout(row)
        if parts.post:
            post = WrapLabel(f'<a href="{esc(parts.post_link)}" style="text-decoration:none;'
                          f'color:{muted};">{esc(parts.post)}</a>')
            post.setTextFormat(Qt.TextFormat.RichText)
            post.setWordWrap(True)
            post.setCursor(Qt.CursorShape.PointingHandCursor)
            post.linkActivated.connect(link)
            v.addWidget(post)
        self.lay.addWidget(card)
        # a card added to a row on screen is shown at the next turn of the event loop (Qt
        # queues it): till then the row measured 4 px, the places of the whole lane
        # shrank by 76 px a row and the screen went with them, then back (the author's
        # logs, 10.12–12.12: "moved +486 px by itself", held by an event row)
        card.show()
        self.set_unread(spec.unread)

    def set_unread(self, unread):
        self.spec.unread = unread
        _set_prop(self.card, "unread", "true" if unread else "false")


def row_class(spec):
    """The row a spec makes in a FeedView: the divider, an event, or a post."""
    if spec.extra.get("separator"):
        return SeparatorRow
    return EventRow if spec.extra.get("event") else PostRow


class PostRow(QWidget):
    """Thread rails + the card itself."""

    def __init__(self, spec, ctx):
        super().__init__()
        self.ctx = ctx
        self.spec = spec
        self.theme = ctx.theme
        self.cw_open = config.expand_cw(ctx.cfg)
        self.unfolded = False  # feed.fold_chars: "Show all" pressed
        self.translation = None
        self.show_translation = False
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        for _i in range(indent_of(ctx.cfg, spec.depth)):
            rail_box = QWidget()
            rail_box.setFixedWidth(RAIL_W)
            rb = QHBoxLayout(rail_box)
            rb.setContentsMargins(0, 0, 0, 0)
            rail = QFrame()
            rail.setObjectName("rail")
            rail.setFixedWidth(2)
            rb.addWidget(rail, 0, Qt.AlignmentFlag.AlignHCenter)
            row.addWidget(rail_box)
        if spec.depth:
            row.addSpacing(6)
        self.card = QFrame()
        self.card.setObjectName("card")
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        # a right click anywhere on the card opens the post's ⋯ menu; connected once,
        # the menu itself is rebuilt with the card
        self._menu = None
        self._has_menu = False  # a ⋯ button was made (_more_button)
        self.card.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.card.customContextMenuRequested.connect(self._card_menu)
        # a private message stands out (ui.direct_highlight / the theme's shape.direct)
        self.direct = direct_mark(ctx.cfg, self.theme.shape, spec.entry,
                                  spec.extra.get("lane_private", False))
        if self.direct in ("frame", "fill"):
            self.card.setProperty("direct", self.direct)
        row.addWidget(self.card)
        self.lay = QVBoxLayout(self.card)
        if self.theme.shape["card_style"] == "rule":
            self.lay.setContentsMargins(6, 10, 6, 14)
        else:
            self.lay.setContentsMargins(18, 14, 18, 12)
        self.lay.setSpacing(0)
        self.body = None
        self.mark = None
        self._build()
        self._flags()

    def _edited_mark(self, p):
        """"· edited", a link to the versions."""
        mark = link("history", p.id, _("edited_mark"), self.theme.css("muted"))
        lab = self._label("· " + mark, "meta", wrap=False)
        lab.setToolTip(_("edited_tip", when=self.theme.date(p.edited)))
        return lab

    def _card_menu(self, pos):
        menu = self._menu_now()
        if menu is not None:
            menu.exec(self.card.mapToGlobal(pos))

    def _text_menu(self, lab, pos):
        """A right click on the post's text: the post's menu too (a long post is all
        text, and its own menu used to stand in the way), with Copy on top when
        something is selected."""
        if self.ensure_menu() is None:
            return
        menu = QMenu(lab)
        from ..common.links import tag_menu
        tags = tag_menu(getattr(lab, "_hovered", "") or "", self.ctx.view)
        for words, url in tags:  # a right click on a tag: by its author, everywhere, mute
            menu.addAction(words, lambda u=url: self.ctx.on_link(u))
        if tags:
            menu.addSeparator()
        if lab.hasSelectedText():
            sel = lab.selectedText()
            if self._can_quote():
                menu.addAction(_("quote_in_reply"), lambda: self._quote_reply(sel))
            menu.addAction(_("copy"), lambda: QGuiApplication.clipboard().setText(sel))
            menu.addSeparator()
        menu.addActions(self._menu.actions())
        menu.exec(lab.mapToGlobal(pos))

    def _can_quote(self):
        return self.ctx.quote_reply is not None and \
            bool(self.ctx.cfg["post"].get("quote_prefix", "> "))

    def _selected_text(self):
        """What is selected in the post's text, if anything."""
        if self.body is None:
            return ""
        for lab in self.body.findChildren(QLabel):
            if lab.hasSelectedText():
                return lab.selectedText()
        return ""

    def _quote_reply(self, text=None):
        """↩ with a quote: the text given, what is selected in the post, or all of it."""
        p = self.spec.post
        whole = text is None and not self._selected_text()
        text = text or self._selected_text() or html_to_text(without_quote_fallback(p.text))
        self.ctx.quote_reply(self.spec.entry, text, whole)

    def _route_text_menus(self):
        for lab in self.body.findChildren(QLabel):
            if lab.contextMenuPolicy() == Qt.ContextMenuPolicy.DefaultContextMenu:
                # the link under the mouse, for the menu (a tag's: common/links.tag_menu)
                lab.linkHovered.connect(lambda u, w=lab: setattr(w, "_hovered", u))
                lab.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                lab.customContextMenuRequested.connect(
                    lambda pos, w=lab: self._text_menu(w, pos))

    # ---- public -----------------------------------------------------------------
    @property
    def status_id(self):
        return self.spec.entry.id

    @property
    def real_id(self):
        return self.spec.post.id

    def update_spec(self, spec):
        old = self.spec
        self.spec = spec
        counts_only = only_counts_differ(old.entry, spec.entry)
        if (old.entry is not spec.entry and old.entry != spec.entry and not counts_only) \
                or _parent_key(old.parent) != _parent_key(spec.parent) \
                or old.number != spec.number or old.focus != spec.focus \
                or old.extra.get("short_id") != spec.extra.get("short_id") \
                or _ids(old.extra.get("my_replies")) != _ids(spec.extra.get("my_replies")) \
                or _conv_key(old) != _conv_key(spec) \
                or old.extra.get("thread_news") != spec.extra.get("thread_news") \
                or old.extra.get("deleted") != spec.extra.get("deleted") \
                or old.extra.get("late") != spec.extra.get("late"):
            self._build()
        elif counts_only:
            self._new_actions()
        self._flags()

    def _new_actions(self):
        """Only the row of buttons made again (new counts, a like of mine): the rest of
        the card, its pictures with it, stays as it is."""
        old = getattr(self, "actions_box", None)
        lay = old.parentWidget().layout() if old is not None and old.parentWidget() else None
        if lay is None:
            self._build()
            return
        new = self._actions(self.spec.post)
        lay.replaceWidget(old, new)
        drop(old)
        self.actions_box = new

    def set_unread(self, unread):
        self.spec.unread = unread
        self._flags()

    # ---- building ---------------------------------------------------------------
    def _flags(self):
        _set_prop(self.card, "unread", "true" if self.spec.unread else "false")
        # a thread's comment new as it opened: lit till the thread closes (extra "fresh")
        _set_prop(self.card, "fresh", "true" if self.spec.extra.get("fresh") else "false")
        _set_prop(self.card, "focus", "true" if self.spec.focus else "false")
        if self.mark is not None:
            self.mark.setVisible(self.spec.unread)

    def _label(self, html="", name=None, selectable=False, wrap=True):
        lab = WrapLabel(html)
        lab.setTextFormat(Qt.TextFormat.RichText)
        lab.setWordWrap(wrap)
        lab.setOpenExternalLinks(False)
        flags = Qt.TextInteractionFlag.LinksAccessibleByMouse
        if selectable:
            flags |= Qt.TextInteractionFlag.TextSelectableByMouse
        lab.setTextInteractionFlags(flags)
        lab.linkActivated.connect(self.ctx.on_link)
        # shortened links show the whole address on hover
        lab.linkHovered.connect(lambda url: lab.setToolTip(plain_tip(_hover_text(url))))
        if name:
            lab.setObjectName(name)
        return lab

    def _emoji_label(self, html, emojis, name=None, selectable=False, wrap=True,
                     fallback=None):
        """A label whose :shortcodes: become the server's emoji pictures; the ones not
        downloaded yet are fetched and put in when they come (feed.custom_emoji).
        feed.emoji = false: no emoji at all, neither pictures nor Unicode ones; a name
        that was nothing but emoji falls back to the html given as fallback."""
        look = emoji_look(self.ctx.cfg)  # common/cardtext: one rule for every interface
        if look == "none":
            return self._label(emoji_cut(self.ctx.cfg, html, emojis, fallback), name,
                               selectable, wrap)
        lab = self._label(html, name, selectable, wrap)
        if not emojis or look == "text":
            return lab
        lab.ensurePolished()
        px = max(14, lab.fontMetrics().height())

        _emoji_into(lab, html, emojis, px, self.ctx.images)
        return lab

    def _unfold(self, text, button, html, emojis):
        """"Show all" (feed.fold_chars): the whole text in the folded one's place."""
        self.unfolded = True
        mk = self.ctx.cfg["feed"].get("text_markup", True)
        whole = self._emoji_label(spaced(clean(html, self.theme.css("link"), mk,
                                               link_chars(self.ctx.cfg)),
                                         self.ctx.cfg["ui"]["line_spacing"]), emojis, "postText",
                                  selectable=True)
        box = text.parentWidget().layout()
        box.replaceWidget(text, whole)
        text.deleteLater()
        button.deleteLater()
        self._route_text_menus()

    def _build(self):
        self._build_body()
        self._route_text_menus()  # every time: a rebuilt card has new labels

    def _build_body(self):
        self.own_tools = None  # the card is made anew: its tools with it
        if self.body is not None:
            drop(self.body, self.lay)
        self.body = QWidget()
        v = QVBoxLayout(self.body)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(9)
        self.lay.addWidget(self.body)

        spec = self.spec
        entry = spec.entry
        p = spec.post

        if isinstance(entry, Share):
            # the booster's name opens their profile (a relay bot: who is behind it)
            booster = entry.by
            # the line's own colour, said: Qt's rich text knows no "inherit" — it drew
            # the name black, on a dark theme too (27.11)
            name = (f'<a href="fedtail:account/{esc(booster.id)}" '
                    f'style="color:{self.theme.css("muted")};text-decoration:none;">'
                    f'{display_name(booster)}</a>')
            line = self._emoji_label(
                _("boosted_by", name=name) + " · " +
                _("boost_time", when=self.theme.date(entry.created)),
                booster.emojis, "boost")
            # right click: the booster's profile, or into a list (a relay bot into
            # "Morning", say)
            line.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            line.customContextMenuRequested.connect(
                lambda pos, w=line, a=booster: self._booster_menu(w, a, pos))
            v.addWidget(line)

        if self.theme.shape["card_header"] == "compact":
            v.addLayout(self._header_compact(p))
        elif self.theme.shape["card_header"] == "chat":
            v.addLayout(self._header_chat(p))
        else:
            v.addLayout(self._header_rich(p))

        if not spec.in_thread and p.reply_to and self.ctx.cfg["feed"]["show_reply_context"]:
            v.addWidget(self._label(self._context_html(p), "ctx"))
        if spec.extra.get("deleted"):  # gone from its server, kept here
            gone = self._label("🗑 " + esc(_("deleted_mark")), "newcomer")
            gone.setToolTip(_("deleted_mark_tip"))
            v.addWidget(gone)
        late = late_bit(spec, self.theme.date)  # came late, put at the lane's end
        if late is not None:
            lab = self._label(esc(late.text), "newcomer")
            lab.setToolTip(late.tip)
            v.addWidget(lab)
        new = newcomer_bit(p, spec.parent, self.ctx.cfg)  # someone new in a private talk
        if new is not None:
            lab = self._label(esc(new.text), "newcomer")
            lab.setToolTip(new.tip)
            v.addWidget(lab)

        # with its parent from the start: a widget without one becomes a window of its own
        # when shown — the CW switch below shows or hides it before it goes into the
        # layout, and every card under a CW made (and threw away) a native window: tens
        # of milliseconds each, 16 s for a lane of 300 such posts
        content = QWidget(self.body)
        cv = QVBoxLayout(content)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(8)
        quote_mode = self.ctx.cfg["feed"].get("quotes", "card")
        quote = p.quote if quote_mode != "off" else None
        title = post_title(p)  # Friendica: a bold line over the text
        if title:
            tl = self._emoji_label("<b>" + esc(title) + "</b>", p.emojis, "postTitle",
                                   selectable=True)
            cv.addWidget(tl)
        tr = getattr(self, "translation", None)
        if tr and self.show_translation:
            row = QHBoxLayout()
            row.addWidget(self._label(esc(_("translated_from", lang=tr.get("lang") or "?",
                                               provider=tr.get("provider") or "")),
                                      "quoteNote"), 1)
            back = QPushButton(_("show_original"))
            back.setObjectName("tool")
            back.clicked.connect(self._translate)
            row.addWidget(back)
            cv.addLayout(row)
        # the author's layout (feed.inline_images): text and pictures in order, the grid
        # keeps what no block placed; a shown translation replaces the whole text
        lay = postlayout.layout(p, bool(tr and self.show_translation))
        if lay is not None:
            for part in lay.parts:
                if part.kind == "text":
                    self._text_part(cv, replace(p, text=part.html), None)
                else:
                    cv.addWidget(self._media(p, [part.media], lay.viewer))
        elif p.text:
            html = tr["html"] if tr and self.show_translation and tr.get("html") else None
            self._text_part(cv, p, html)
        media = self._media(p, lay.loose, lay.viewer) if lay is not None else self._media(p)
        if media:
            cv.addWidget(media)
        if quote:
            cv.addWidget(self._quote(quote, quote_mode))
        card = self._link_card(p)  # common/cardtext.link_card decides, for every one
        if card:
            cv.addWidget(card)
        if p.poll:
            cv.addWidget(self._poll(p))
        reacted = emoji_reactions(p) if self.ctx.cfg["feed"].get("emoji", True) \
            and self._part("reactions") else []
        if reacted:
            line = self._label(" ".join(
                (esc(name) if len(name) <= 4 else ":" + esc(name.strip(":")) + ":")
                + f" {count}" for name, count in reacted[:12]), "reactions")
            line.setToolTip(_("reactions_tip"))
            cv.addWidget(line)

        # a server filter that says "warn": folded like a content warning, closed
        warned = list(p.filtered) if not self.ctx.cfg["ui"]["arts_mode"] else []
        if warned:
            self.cw_open = False
        if p.warning or warned:
            cw_row = QHBoxLayout()
            label = " · ".join(([_("filtered_by", title=", ".join(warned))] if warned else []) +
                               (["⚠ " + p.warning] if p.warning else []))
            cw_row.addWidget(self._emoji_label(esc(label), p.emojis, "cw"), 1)
            btn = QPushButton()
            btn.setObjectName("tool")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            cw_row.addWidget(btn, 0, Qt.AlignmentFlag.AlignTop)
            v.addLayout(cw_row)

            def sync():
                content.setVisible(self.cw_open)
                btn.setText(_("cw_hide") if self.cw_open else _("cw_show"))

            def toggle():
                self.cw_open = not self.cw_open
                sync()
            btn.clicked.connect(toggle)
            sync()

            def set_cw(on):  # a thread's "open every CW"
                self.cw_open = bool(on)
                sync()
            self.set_cw = set_cw
        v.addWidget(content)
        self.actions_box = self._actions(p)
        v.addWidget(self.actions_box)
        answers = (spec.extra.get("my_replies") or []) if self._part("replied") else []
        if answers:
            last = answers[-1]
            more = f" (+{len(answers) - 1})" if len(answers) > 1 else ""
            v.addWidget(self._label(link("thread", last.id, "↳ " + _(
                "you_replied", when=self.theme.date(last.created),
                text=esc(snippet(last, 120))) + more, self.theme.css("on_myreply")),
                "myreply"))
        line = conversation_line(spec) if self._part("replied") else None
        if line:
            text, last_id = line
            from . import icons as pictures
            lab = self._label("", "ctx")
            lab.ensurePolished()
            pic = pictures.inline("thread", self.theme, max(12, lab.fontMetrics().height() - 2))
            lab.setText(pic + link(self._thread_at(), last_id, esc(text), self.theme.css("link")))
            v.addWidget(lab)
        news = thread_news_bit(spec)  # a followed thread with new replies
        if news is not None:
            lab = self._label(link("threadnew", p.id, esc(news.text), self.theme.css("accent"),
                                   bold=True), "threadNews")
            lab.setToolTip(news.tip)
            v.addWidget(lab)

    def _add_number(self, row):
        """/N inside a thread, and which comment it answers — "in reply to /12", a click
        goes there (threads.reply_to_number: the core says when)."""
        if not self.spec.number:
            return
        # its #id (a3f/13) said by the number alone, a click on it the #id's
        alias = number_alias(self.spec.number, self.spec.extra.get("short_id"))
        num = QLabel(f"/{self.spec.number}" if not alias else
                     link("alias", alias, f"/{self.spec.number}", self.theme.css("link")))
        num.setObjectName("num")
        if alias:
            num.setToolTip(f"#{alias} — " + actions.short_id_tip(self.ctx.cfg))
            num.setCursor(Qt.CursorShape.PointingHandCursor)
            num.linkActivated.connect(self.ctx.on_link)
        row.addWidget(num)
        answers, to = self.spec.extra.get("answers"), self.spec.extra.get("answers_id")
        if answers and to:
            muted = self.theme.css("muted")
            lab = QLabel(f'<span style="color:{muted};">{esc(_("reply_to_words"))}</span> '
                         + link("comment", to, f"/{answers}", self.theme.css("link")))
            lab.setObjectName("replyTo")
            lab.setToolTip(_("reply_to_num_tip"))
            lab.setCursor(Qt.CursorShape.PointingHandCursor)
            lab.linkActivated.connect(self.ctx.on_link)
            row.addWidget(lab)

    def _thread_at(self):
        """The link kind opening this card's thread where its lane says (the lane's
        open_at, else threads.open_at — common/links.py THREAD_AT), as the other
        interfaces' cards do: the Qt card always opened at the post, so "Commented
        posts" opened a thread at its first post, not its first new comment (NOTES/15)."""
        return THREAD_AT.get(getattr(self.spec, "open_at", "post"), "thread")

    # ---- header -------------------------------------------------------------------
    def _part(self, name):
        """Is this part of the card drawn (ui.post_parts; common/cardparts)?"""
        return cardparts.part_on(self.ctx.cfg, name, self.theme.shape)

    def _vis_shown(self, p):
        return cardparts.visibility_shown(self.ctx.cfg, p.visibility)

    def _short_id(self, h, replies=None, where="header"):
        """#a3f: in the header (where="header") or under the post with the number of
        replies (shape.short_id = "footer", point.im). Called from both places: each
        puts it only where the theme wants it."""
        place = where
        if (self.theme.shape.get("short_id") or "header") != place or not self._part("alias"):
            return
        sid = self.spec.extra.get("short_id")
        if sid and number_alias(self.spec.number, sid):  # the number says it (18.12)
            return
        if sid:
            text = link("alias", sid, "#" + sid, self.theme.css("muted"))
            if place == "footer" and replies:
                text += f' <span style="color:{self.theme.css("muted")};">| {int(replies)}</span>'
            lab = QLabel(text)
            lab.setObjectName("shortId")
            lab.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
            lab.setCursor(Qt.CursorShape.PointingHandCursor)
            lab.setToolTip(actions.short_id_tip(self.ctx.cfg))
            lab.linkActivated.connect(self.ctx.on_link)
            h.addWidget(lab, 0, Qt.AlignmentFlag.AlignTop if place == "header"
                        else Qt.AlignmentFlag.AlignVCenter)

    own_tools = None  # the tools over the post, under the mouse (ui.hover_tools)
    # (named so since ✎ ✕ on my own post were all it had)


    def _own_tools(self):
        """The tools over the post (ui.hover_tools; common/actions.tools): at its top
        right, seen only while the mouse is over it — items of its ⋯ menu, out of the
        menu then (08.11: thirty lines of menu). Made anew at each hover: whether the
        thread is followed, the post read, may have changed meanwhile."""
        if self.card is None or self.spec.entry is None:  # (a separator, an event)
            return
        got = actions.tools(self.spec.entry, self._actions_ctx(),
                            short_id=self.spec.extra.get("short_id"), unread=self.spec.unread)
        if self.own_tools is not None:
            drop(self.own_tools)
            self.own_tools = None
        if not got:
            return
        # over the card's top right corner, not in its row: in the row, kept room for
        # nine pictures squeezed the name and the time away even while hidden
        host = self.card if self.card is not None else self
        box = QWidget(host)
        box.setObjectName("ownTools")
        box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        from . import icons as pictures
        for it, picture, glyph in got:
            b = QToolButton()
            b.setAutoRaise(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(plain_tip(it.label))
            b.setAccessibleName(it.label)
            b.setProperty("tool", it.tool)  # (tests, stylesheets)
            b.setProperty("on", "true" if it.on else "false")
            ic = pictures.icon(picture, self.theme)
            if ic.isNull():
                b.setText(glyph)
            else:
                b.setIcon(ic)
            b.clicked.connect(lambda _c=False, i=it: self._do_item(i))
            lay.addWidget(b)
        box.setVisible(False)
        self.own_tools = box

    def _place_tools(self):
        box = self.own_tools
        host = box.parentWidget() if box is not None else None
        if host is None:
            return
        box.adjustSize()
        # the top right corner; left of the post's #abc when it stands in that row, not
        # over it: it stays to be clicked (08.11). Under the post (point's footer) the
        # #abc is no matter: the corner stays — measured, not by the theme's name: a
        # move to the left of a #abc down there put the tools over the name and face
        right = host.width() - 6
        code = host.findChild(QLabel, "shortId")
        if code is not None and code.isVisible():
            from PySide6.QtCore import QPoint
            at = code.mapTo(host, QPoint(0, 0))
            if at.y() < box.height() + 12:  # in the top row
                right = at.x() - 4
        box.move(max(0, right - box.width()), 4)
        box.raise_()

    _hovered = False  # the mouse is over it: its tools made for this visit
    _lighting = False  # inside _lit: what Qt says meanwhile is its own doing

    def enterEvent(self, e):  # noqa: N802 — Qt's name
        super().enterEvent(e)
        if not self._hovered and not self._lighting:
            self._lit(True)

    def leaveEvent(self, e):  # noqa: N802 — Qt's name
        super().leaveEvent(e)
        if not self._lighting:
            self._lit(False)

    def _lit(self, on):
        """The post under the mouse: its tools seen (ui.hover_tools) and, with
        ui.additional_highlight, its buttons brighter (the stylesheet's [hover="true"]).
        The tools made once a visit: shown under the cursor, Qt says "the mouse came in"
        again — along the whole chain, the tools it was over just gone — and the post
        made them anew, showed them… without end (27.11: Windows' stack overflowed)."""
        self._lighting = True
        try:
            self._hovered = on
            self._lit_now(on)
        finally:
            self._lighting = False

    def _lit_now(self, on):
        if on:
            self._own_tools()
        if self.own_tools is not None:
            try:
                if on:
                    self._place_tools()
                self.own_tools.setVisible(on)
            except RuntimeError:
                self.own_tools = None
        if not self.ctx.cfg["ui"].get("additional_highlight", True):
            return
        box = getattr(self, "actions_box", None)
        if box is not None:
            try:
                _set_prop(box, "hover", "true" if on else "false")
            except RuntimeError:
                return
            for b in box.findChildren(QToolButton):  # their colour is the box's: anew
                b.style().unpolish(b)
                b.style().polish(b)

    def _unread_mark(self):
        """The unread mark and the private message's plate after it; None when neither is
        drawn (ui.post_parts without "unread", the plate has its own key)."""
        m = None
        if self._part("unread"):
            if self.theme.shape["unread_mark"] == "star":
                m = QLabel("*")
                m.setObjectName("star")
            else:
                m = QLabel()
                m.setObjectName("dot")
                m.setFixedSize(8, 8)
            m.setToolTip(_("unread_tip"))
        self.mark = m
        if getattr(self, "direct", "none") != "badge":
            return m
        box = QWidget()  # the unread mark, and the private message's plate after it
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        if m is not None:
            h.addWidget(m, 0, Qt.AlignmentFlag.AlignVCenter)
        plate = QLabel(_("direct_badge"))
        plate.setObjectName("directBadge")
        plate.setToolTip(_("direct_badge_tip"))
        h.addWidget(plate, 0, Qt.AlignmentFlag.AlignVCenter)
        return box

    def _add_mark(self, row):
        mark = self._unread_mark()
        if mark is not None:
            row.addWidget(mark)

    def _here(self, acc):
        """This person's own profile is where the card is (spec.extra "profile_of"): their
        name and face lead nowhere new — no link, no hand (08.11: a link that did
        nothing)."""
        return acc is not None and acc.id == self.spec.extra.get("profile_of")

    def _who(self, acc, label, color, bold=True):
        """A person's name as a link to their profile — or plain, on their own profile."""
        if self._here(acc):
            weight = "font-weight:700;" if bold else ""
            return f'<span style="color:{color};{weight}">{label}</span>'
        return link("account", acc.id, label, color, bold=bold)

    def _head_text(self, lab):
        """A header's name or time label: its words are selected with the mouse (to copy
        the display name, the time) while a click on its link still acts, and a right
        click is the card's own menu, not the label's Copy / Select all."""
        lab.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        lab.customContextMenuRequested.connect(
            lambda pos, w=lab: self._card_menu(w.mapTo(self.card, pos)))
        return lab

    def _face_click(self, avatar, acc):
        if self._here(acc):
            return
        avatar.setCursor(Qt.CursorShape.PointingHandCursor)
        avatar.clicked.connect(lambda a=acc.id: self.ctx.on_link(f"fedtail:account/{a}"))

    def _header_rich(self, p):
        acc = p.author
        h = QHBoxLayout()
        h.setSpacing(12)
        size = int(self.theme.shape["avatar"])
        if self._part("avatar") and size:
            avatar = ClickLabel()
            avatar.setFixedSize(QSize(size, size))
            avatar.setToolTip(plain_tip("@" + acc.handle))
            avatar.setAccessibleName(_("a11y_avatar", acct=acc.handle))
            self._face_click(avatar, acc)
            h.addWidget(avatar, 0, Qt.AlignmentFlag.AlignTop)
            self.ctx.images.face(acc.avatar_static, size,
                                 lambda pm, w=avatar, s=size: w.setPixmap(_round(pm, s)),
                                 owner=avatar)
        line = QHBoxLayout()
        line.setSpacing(6)
        # "stacked" (point.im): the name alone on top, @address · time · … under it
        stacked = self.theme.shape["card_header"] == "stacked"
        top = line
        if stacked:
            top = QHBoxLayout()
            top.setSpacing(6)
        self._add_number(top)
        named = acc.color or self.theme.css("name")  # people.nick_colors: mine for them
        top.addWidget(self._head_text(self._emoji_label(
            self._who(acc, display_name(acc), named), acc.emojis, "name", wrap=False,
            selectable=True,
            fallback=self._who(acc, esc(acc.username or acc.handle), named))))
        bot = f" [{_('bot')}]" if is_bot(acc, self.ctx.cfg["lanes"]["extra_bots"]) else ""
        facts = ([f'@{esc(acc.handle)}{esc(bot)}'] if self._part("handle") else []) + (
            [link(self._thread_at(), p.id, self.theme.date(p.created),
                  self.theme.css("muted"))] if self._part("time") else [])
        if facts:
            line.addWidget(self._head_text(
                self._label(" · ".join(facts), "meta", wrap=False, selectable=True)))
        vis = p.visibility
        if self._vis_shown(p):
            from . import icons as pictures
            icon = pictures.icon(actions.vis_picture(vis), self.theme)
            vis_label = QLabel()
            vis_label.setToolTip(_("vis_" + VIS_KEY.get(vis, vis)))
            if icon.isNull():
                vis_label.setText("· " + VIS_WORD.get(vis, vis))
                vis_label.setObjectName("meta")
            else:
                vis_label.setPixmap(icon.pixmap(14, 14))
            line.addWidget(vis_label)
        mark = origin_bit(p, self.ctx.cfg)  # which software the post's server runs
        if mark is not None:
            ol = QLabel("· " + mark.text)
            ol.setObjectName("meta")
            ol.setToolTip(plain_tip(mark.tip))
            line.addWidget(ol)
        where = place_bit(p, self.ctx.cfg)  # where it was written (GtS++): the map
        if where is not None:
            words = esc(where.text)
            if where.link:
                words = (f'<a href="{esc(where.link)}" style="text-decoration:none;'
                         f'color:{self.theme.css("muted")}">{words}</a>')
            pl = self._label("· " + words, "meta", wrap=False)
            pl.setToolTip(plain_tip(where.tip))
            line.addWidget(pl)
        if p.edited:
            line.addWidget(self._edited_mark(p))
        old = self._old_mark(p)
        if old:
            line.addWidget(old)
        self._via_mark(line)
        mark = self._unread_mark()
        if mark is not None:
            top.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
        self._pinned_mark(top)
        top.addStretch(1)
        if self.spec.focus and self.spec.in_thread:
            came = QLabel(_("came_from"))
            came.setObjectName("cameFrom")
            top.addWidget(came)
        if stacked:
            line.addStretch(1)
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addLayout(top)
            col.addLayout(line)
            h.addLayout(col, 1)
        else:
            h.addLayout(line, 1)
        self._short_id(h)
        return h

    def _old_mark(self, p):
        """An old post (feed.old_days): pulled from someone's outbox, or a thread from
        long ago — "old" in the header, so it isn't read as news."""
        days = _age_days(p, self.ctx.cfg)
        if not days:
            return None
        lab = QLabel(_("old_post", n=days))
        lab.setObjectName("meta")
        lab.setToolTip(_("old_post_tip"))
        return lab

    def _header_chat(self, p):
        """As in ICQ clients: "Name (15:25:43 23/06/2007)" bold, mine in one colour,
        the others' in another; a click on the name — the profile, on the time — the
        thread."""
        acc = p.author
        h = QHBoxLayout()
        h.setSpacing(6)
        self._add_mark(h)
        self._add_number(h)
        mine = acc.id == self.ctx.me_id
        color = self.theme.css("chat_me" if mine else "chat_them")
        when = self.theme.date(p.created, self.theme.words.get("chat_date")) \
            if p.created else ""
        name = self._who(acc, display_name(acc), acc.color or color)
        stamp = link(self._thread_at(), p.id, esc(when), color, bold=True) \
            if self._part("time") else ""
        line = _fill_html(self.theme.words.get("chat", "{name} ({when})"),
                          name=name, when=stamp)
        if not stamp:  # no time: the name alone, not "Name ()"
            line = name
        # one line, as in the originals: a narrow window cuts the name, never wraps it
        head = self._emoji_label(line, acc.emojis, "chatName", wrap=False)
        head.setMinimumWidth(60)  # below its width: cut at the edge
        h.addWidget(head, 0)
        if p.edited:
            h.addWidget(self._edited_mark(p))
        self._via_mark(h)
        self._pinned_mark(h)
        h.addStretch(1)
        if self.spec.focus and self.spec.in_thread:
            came = QLabel(_("came_from"))
            came.setObjectName("cameFrom")
            h.addWidget(came)
        self._short_id(h)
        return h

    def _header_compact(self, p):
        acc = p.author
        h = QHBoxLayout()
        h.setSpacing(8)
        self._add_mark(h)
        self._add_number(h)
        size = min(int(self.theme.shape["avatar"]), 28)  # one line: a small face
        if self._part("avatar") and size:
            avatar = ClickLabel()
            avatar.setFixedSize(QSize(size, size))
            avatar.setToolTip(plain_tip("@" + acc.handle))
            self._face_click(avatar, acc)
            h.addWidget(avatar)
            self.ctx.images.face(acc.avatar_static, size,
                                 lambda pm, w=avatar, s=size: w.setPixmap(_round(pm, s)),
                                 owner=avatar)
        user, _sep, host = acc.handle.partition("@")
        h.addWidget(self._head_text(self._label(
            self._who(acc, "@" + esc(user), acc.color or self.theme.css("text")),
            "name", wrap=False, selectable=True)))
        vis = p.visibility
        bot = f" [{_('bot')}]" if is_bot(acc, self.ctx.cfg["lanes"]["extra_bots"]) else ""
        days = _age_days(p, self.ctx.cfg)
        meta = " · ".join(x for x in (esc(host) + esc(bot) if self._part("handle") else "",
                                      link(self._thread_at(), p.id,
                                           self.theme.date(p.created),
                                           self.theme.css("muted"))
                                      if self._part("time") else "",
                                      VIS_WORD.get(vis, vis) if self._vis_shown(p) else "",
                                      _("old_post", n=days) if days else "") if x)
        if meta:
            h.addWidget(self._head_text(self._label(meta, "meta", wrap=False, selectable=True)))
        if p.edited:
            h.addWidget(self._edited_mark(p))
        self._via_mark(h)
        self._pinned_mark(h)
        h.addStretch(1)
        if self.spec.focus and self.spec.in_thread:
            came = QLabel(_("came_from"))
            came.setObjectName("cameFrom")
            h.addWidget(came)
        self._short_id(h)
        return h

    def _pinned_mark(self, row):
        if self.spec.extra.get("pinned"):
            pin = QLabel("📌 " + _("pinned"))
            pin.setObjectName("cameFrom")
            row.addWidget(pin)

    def _via_mark(self, row):
        """All accounts in one window: which of mine got this post (and acts on it)."""
        via = self.spec.extra.get("via")
        if via and self._part("via"):
            lab = QLabel("→ " + via)
            lab.setObjectName("via")
            lab.setToolTip(_("via_tip", acct=via))
            if self.ctx.cfg["ui"].get("account_colors", True):
                # one colour per account of mine, the same every time: whose it is at a
                # glance, without reading "→ @nick"
                color = account_color(via)
                lab.setStyleSheet(f"QLabel {{ color: white; background: {color}; "
                                  "border-radius: 6px; padding: 0 6px; }")
            row.addWidget(lab)

    def _context_html(self, p):
        parent = self.spec.parent
        if parent is None:
            body = _("ctx_loading")
        elif parent == "missing":
            body = _("ctx_missing")
        else:
            body = _("ctx_reply", name="<b>" + display_name(parent.author) + "</b>",
                     text=esc(snippet(parent, context_chars(self.ctx.cfg))))
        return link("thread", p.id, f"↑ {body}", self.theme.css("muted"))

    # ---- actions ------------------------------------------------------------------
    def _actions(self, p):
        """Flat buttons under a post: icon, text or both (ui.actions)."""
        style = self.ctx.cfg["ui"]["actions"]
        box = _ActionsBox()
        box.setObjectName("actions")
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(2)
        if self.theme.shape.get("short_id") == "footer":  # point.im: #a3f | 4, left
            self._short_id(h, replies=actions.thread_count(p), where="footer")
        chars = actions.char_count(self.spec.entry, self.ctx.cfg)
        if chars:  # card.char_count: on the left, before Reply
            lab = QLabel(chars)
            lab.setObjectName("meta")  # the time's look: muted
            lab.setAccessibleName(chars)
            lab.setToolTip(_("char_count_tip"))
            h.addWidget(lab)
            h.addSpacing(6)
        if self.theme.shape.get("actions_align") == "right":
            h.addStretch(1)
        buttons = actions.buttons(self.spec.entry, self._actions_ctx(),
                                  unread=self.spec.unread, open_at=self.spec.open_at)
        from . import icons as pictures
        own = pictures.wanted(self.theme)  # the messengers' look (split, "additional")
        if own and style == "text":
            style = "both"  # the split layout has pictures by the words, as messengers did
        for bt in buttons:
            action, glyph, label, count, active = (bt.action, bt.glyph, bt.label, bt.count,
                                                   bt.active)
            b = QToolButton()
            b.setAutoRaise(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(label)
            b.setAccessibleName(label + count)
            ic = pictures.icon(actions.action_picture(action, active) or action, self.theme)
            # the short form, for when the row doesn't fit: the icon (or the glyph) and
            # the count — never a label cut in half ("В избран…")
            short = count.replace(" · ", "")
            box.short.append((b, (glyph + (" " + short if short else "")) if ic.isNull()
                              else short, ic))
            if style == "text" or ic.isNull():
                b.setText((glyph if style == "icons" else label) + count)
                b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            else:
                b.setIcon(ic)
                if style == "icons":
                    b.setText(count.replace(" · ", ""))
                    b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon
                                         if count else Qt.ToolButtonStyle.ToolButtonIconOnly)
                else:
                    b.setText(label + count)
                    b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            if active:
                b.setProperty("active", "true")
            b.clicked.connect(lambda _c=False, u=bt.url: self.ctx.on_link(u))
            # a right click on the like or the boost: who did it
            if bt.who:
                b.setToolTip(label + "\n" + _("who_right_click"))
                b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                b.customContextMenuRequested.connect(
                    lambda _p, u=bt.who: self.ctx.on_link(u))
            h.addWidget(b)
        if self.theme.shape.get("actions_align") != "right":
            h.addStretch(1)
        # the post's menu stays on a right click, with ⋯ or without it (ui.post_buttons)
        self._has_menu = True
        if self._menu is not None:
            self._menu.clear()  # the card was rebuilt: what was in it may be stale
        if actions.more_button(self.ctx.cfg):
            h.addWidget(self._more_button())
        if not any(h.itemAt(i).widget() for i in range(h.count())):
            box.hide()  # nothing in the row: no strip, no padding under the post
        return box

    def _booster_menu(self, lab, acc, pos):
        menu = QMenu(lab)
        menu.addAction(_("open_profile"),
                       lambda a=acc.id: self.ctx.on_link(f"fedtail:account/{a}"))
        link = "fedtail:copyhandle/" + quote(acc.handle, safe="")
        menu.addAction(_("copy_handle"), lambda u=link: self.ctx.on_link(u))
        if self.ctx.fill_list_menu is not None and acc.id != self.ctx.me_id:
            lists = menu.addMenu(_("add_to_list"))
            lists.aboutToShow.connect(lambda m=lists, a=acc: self.ctx.fill_list_menu(m, a))
        menu.exec(lab.mapToGlobal(pos))

    def _more_button(self):
        b = QToolButton()
        b.setAutoRaise(True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setToolTip(_("more"))
        b.setAccessibleName(_("more"))
        from . import icons as pictures
        ic = pictures.icon("more", self.theme)
        if ic.isNull():
            b.setText("⋯")
        else:
            b.setIcon(ic)
        # the menu is made and filled when it opens, not with every card: two dozen
        # actions and submenus per card were most of the widgets a lane held, and even an
        # empty QMenu per card (a window of its own) added up when a lane opened; what it
        # reads then — unread, subscribed, pinned — is how things are now
        self._has_menu = True  # also shown on a right click on the card (see __init__)
        if self._menu is not None:
            self._menu.clear()  # the card was rebuilt: what was in it may be stale
        b.clicked.connect(lambda _c=False, w=b: self._pop_more(w))
        return b

    def _menu_now(self):
        """The post's ⋯ menu, made the first time it's needed (filled as it shows)."""
        if self._menu is None and self._has_menu:
            menu = QMenu(self.card)
            menu.aboutToShow.connect(lambda m=menu: self._fill_more(m, self.spec.entry))
            self._menu = menu
        return self._menu

    def _pop_more(self, b):
        menu = self._menu_now()
        if menu is not None:
            menu.exec(b.mapToGlobal(QPoint(0, b.height())))

    def ensure_menu(self):
        """The post's menu with its actions in it (a right click on the text copies
        them before the menu has ever opened)."""
        menu = self._menu_now()
        if menu is not None and not menu.actions():
            self._fill_more(menu, self.spec.entry)
        return menu

    def _actions_ctx(self):
        """What common/actions.py needs to know about this window."""
        c = self.ctx
        return actions.Ctx(
            cfg=c.cfg, me_id=c.me_id, supports=c.supports, subscribed=c.subscribed,
            thread_quiet=c.thread_quiet, lists=c.fill_list_menu is not None,
            act_as=c.act_as, long_form=bool(c.long_form), translate=bool(c.translate),
            translates=getattr(getattr(c, "view", None), "translation_languages", None),
            quote_reply=self._can_quote(), in_thread=self.spec.in_thread,
            can_dislike=getattr(getattr(c, "view", None), "can_dislike", None),
            buttons=getattr(self.spec, "buttons", None))

    def _fill_more(self, menu, entry):
        """The post's ⋯ menu: what's in it comes from common/actions.py."""
        menu.clear()
        # the tools over the post (ui.hover_tools) are there, not here — in every
        # theme's card: they float over its corner, whatever its header (the chat and
        # compact ones had no row for them, and the tools never showed: 08.11)
        self._fill_items(menu, actions.menu(entry, self._actions_ctx(),
                                            short_id=self.spec.extra.get("short_id"),
                                            unread=self.spec.unread,
                                            without_tools=self.card is not None,
                                            nested=True))

    def _fill_items(self, menu, items):
        for it in items:
            if it.kind == "separator":
                menu.addSeparator()
            elif it.kind in ("link", "open", "copy", "translate", "quote_reply",
                             "long_form"):
                menu.addAction(it.label, lambda i=it: self._do_item(i))
            elif it.kind == "lists":
                lists = menu.addMenu(it.label)
                lists.aboutToShow.connect(lambda m=lists, a=it.data:
                                          self.ctx.fill_list_menu(m, a))
            elif it.kind == "act_as":
                sub = menu.addMenu(it.label)
                for label, e, tag, action in it.data:
                    sub.addAction(label, lambda e=e, t=tag, a=action:
                                  self.ctx.do_act_as(e, t, a))
            elif it.kind == "submenu":  # Author ▸, Thread ▸, More ▸ (ui.menu_groups)
                self._fill_items(menu.addMenu(it.label), it.data)

    def _do_item(self, it):
        """One item of the post's menu (or a tool over it) done: common/actions.Item."""
        if it.kind == "link":
            self.ctx.on_link(it.url)
        elif it.kind == "open":
            from .opener import open_link
            open_link(it.url)
        elif it.kind == "copy":
            QGuiApplication.clipboard().setText(it.text)
        elif it.kind == "long_form":
            self.ctx.long_form(it.data)
        elif it.kind == "translate":
            self._translate()
        elif it.kind == "quote_reply":
            self._quote_reply()

    # ---- media --------------------------------------------------------------------
    # ---- polls --------------------------------------------------------------------
    def _poll(self, p):
        """Options to pick and a Vote button; or the results — after voting, when
        it's over, on my own post, or when asked."""
        poll = p.poll
        box = QFrame()
        box.setObjectName("poll")
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 2, 0, 2)
        v.setSpacing(6)
        mine = p.author.id == self.ctx.me_id
        results = poll.voted or poll.expired or mine or \
            getattr(self, "poll_results", False) or self.ctx.vote is None
        options = poll.options
        if results:
            total = poll.total
            own = set(poll.my_votes)
            top = max((o.votes or 0 for o in options), default=0)
            for i, o in enumerate(options):
                n = o.votes
                pct = round(100 * (n or 0) / total) if total and n is not None else 0
                row = QHBoxLayout()
                title = esc(o.title)
                if i in own:
                    title = "✓ " + title
                if n is not None and n == top and top > 0:
                    title = f"<b>{title}</b>"
                row.addWidget(self._label(title, "pollOption"), 1)
                row.addWidget(self._label(f"{pct}%" if n is not None else "?", "meta"))
                v.addLayout(row)
                bar = QProgressBar()
                bar.setObjectName("pollBar")
                bar.setRange(0, 100)
                bar.setValue(pct)
                bar.setTextVisible(False)
                bar.setProperty("mine", "true" if i in own else "false")
                v.addWidget(bar)
        else:
            group = QButtonGroup(box)
            group.setExclusive(not poll.multiple)
            for i, o in enumerate(options):
                b = (QCheckBox if poll.multiple else QRadioButton)(o.title)
                b.setObjectName("pollChoice")
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                group.addButton(b, i)
                v.addWidget(b)
            row = QHBoxLayout()
            vote = QPushButton(_("poll_vote"))
            vote.setObjectName("tool")
            vote.setEnabled(False)
            vote.setCursor(Qt.CursorShape.PointingHandCursor)

            def picked():
                return [group.id(b) for b in group.buttons() if b.isChecked()]
            group.buttonToggled.connect(lambda *_a: vote.setEnabled(bool(picked())))

            def send():
                vote.setEnabled(False)
                vote.setText(_("poll_sending"))
                self.ctx.vote(p, picked())
            vote.clicked.connect(send)
            row.addWidget(vote)
            peek = QPushButton(_("poll_results"))
            peek.setObjectName("tool")
            peek.setCursor(Qt.CursorShape.PointingHandCursor)

            def show_results():
                self.poll_results = True
                self._build()
            peek.clicked.connect(show_results)
            row.addWidget(peek)
            row.addStretch(1)
            v.addLayout(row)
        v.addWidget(self._label(self._poll_footer(p), "meta"))
        return box

    def _poll_footer(self, p):
        poll = p.poll
        voters = poll.people
        n = voters if voters is not None else poll.votes
        parts = [_("poll_people" if voters is not None else "poll_votes", n=n)]
        if poll.expired:
            parts.append(_("poll_closed"))
        elif poll.expires:
            parts.append(_("poll_until", when=self.theme.date(poll.expires)))
        if poll.multiple:
            parts.append(_("poll_multiple"))
        if self.ctx.refresh_poll is not None and not poll.expired:
            parts.append(link("poll", p.id, _("poll_refresh")))
        return " · ".join(parts)

    def _text_part(self, cv, p, translated):
        """The post's text (or one block of it) into `cv`: links, mentions, tags, emoji,
        selection and the fold rule — the same for the whole text and for a block."""
        html = translated or shown_text(p, self.ctx.cfg)  # without "RE:", the quote drawn
        if self.ctx.cfg["feed"].get("collapse_tags", True):
            html = collapse_tag_stuffing(html, full=bool(self.spec.in_thread))
        if self.ctx.cfg["ui"]["links_in_app"]:
            # @mentions, #tags, fediverse links stay inside
            html = self.ctx.view.in_app(replace(p, text=html))
        mk = self.ctx.cfg["feed"].get("text_markup", True)
        folded = None if self.unfolded else \
            fold(html, self.ctx.cfg, bool(self.spec.in_thread))
        shown = clean(folded[0] if folded else html, self.theme.css("link"), mk,
                      link_chars(self.ctx.cfg))
        shown = spaced(shown, self.ctx.cfg["ui"]["line_spacing"])  # appearance.line_spacing
        text = self._emoji_label(shown, p.emojis, "postText", selectable=True)
        cv.addWidget(text)
        if folded:  # feed.fold_chars: the beginning, and the rest on a press
            more = QPushButton(folded[1])
            more.setObjectName("tool")
            more.setCursor(Qt.CursorShape.PointingHandCursor)
            more.clicked.connect(lambda _c=False, t=text, b=more, full=html, e=p.emojis:
                                 self._unfold(t, b, full, e))
            cv.addWidget(more, 0, Qt.AlignmentFlag.AlignLeft)

    def _media(self, p, items=None, viewer=None):
        """The pictures grid of the post: its media, or `items` (the ones the author's
        layout did not place; one for a picture inside the text); `viewer`: the pictures a
        click pages through (postlayout), by default the grid's own."""
        atts = [_true_kind(m) for m in (p.media if items is None else items)]
        if not atts:
            return None
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        visual = [m for m in atts if m.kind in ("image", "gifv", "video")
                  and (m.preview or m.url)]
        images = list(viewer) if viewer else [x for x in visual if x.kind == "image"]
        moving = [x for x in visual if x.kind in ("gifv", "video")]
        single = len(visual) == 1
        big_h = self.ctx.cfg["ui"]["image_height"]
        big_w = max(200, (self.ctx.cfg["ui"]["max_width"] or 900) - 60)
        pos = 0
        # marked sensitive by the author, with no warning text to hide behind: covered
        # until clicked (feed.sensitive_media); under a CW the whole post is folded anyway
        covered = p.sensitive and not p.warning and \
            not getattr(self, "media_revealed", False) and \
            config.sensitive_media(self.ctx.cfg) == "hide"
        for m in atts:
            full = m.url or m.remote_url
            if m in visual and covered:
                lab = ClickLabel("⚠ " + _("sensitive_media") + "\n" + _("sensitive_click"))
                lab.setObjectName("media")
                lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lab.setWordWrap(True)
                lab.setCursor(Qt.CursorShape.PointingHandCursor)
                w, h = _dims(m)
                lab.setFixedSize(*_thumb_box(w, h, *((big_h, big_w) if single else (150, 230))))
                lab.setToolTip(plain_tip(m.alt))
                lab.clicked.connect(self._reveal_media)
                grid.addWidget(lab, pos // 3, pos % 3)
                pos += 1
                continue
            if m in visual:
                cell = (pos // 3, pos % 3)
                pos += 1
                lab = ClickLabel(_("image_loading"))
                lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lab.setToolTip(plain_tip(m.alt))
                lab.setAccessibleName(_("media_" + m.kind))
                lab.setAccessibleDescription(m.alt or _("a11y_no_alt"))
                lab.setCursor(Qt.CursorShape.PointingHandCursor)
                lab.setObjectName("media")
                # reserve the final size now, so loading never shifts the text below
                w, h = _dims(m)
                tw, th = _thumb_box(w, h, *((big_h, big_w) if single else (150, 230)))
                focus = None
                if not single and self.ctx.cfg["ui"].get("media_grid") == "square":
                    tw = th = 150
                    focus = _focus(m)
                lab.setFixedSize(tw, th)
                radius = min(10, int(self.theme.shape["radius"]))
                # right click: save it, open it
                lab.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                lab.customContextMenuRequested.connect(
                    lambda pos, w=lab, mm=m: self._media_menu(w, mm, pos))
                if m.kind == "image":
                    if m not in images:  # not in the pages asked for: itself alone
                        images = [*images, m]
                    idx = images.index(m)
                    lab.clicked.connect(lambda i=idx, im=images: self.ctx.show_images(
                        list(im), i))
                    # the preview first, at once; a single big picture then gets the full
                    # file, which may take a while (a big photo, a slow server)
                    src = m.preview or full
                    upgrade = full if single and full and full != src else None
                else:  # gifv / video: a still frame here, played over the window on a click
                    upgrade = None
                    lab.setToolTip(plain_tip(
                        # ui.gifv = "click": a gif waits for it (the same words everywhere)
                        _("gif_click_play") + " " + m.alt
                        if m.kind == "gifv" and self.ctx.loop_gifv is None
                        else _("media_" + m.kind) + " ▶ " + m.alt))
                    lab.clicked.connect(lambda mm=m: self.ctx.play_video(mm, moving))
                    src = m.preview
                    if m.kind == "gifv" and self.ctx.loop_gifv is not None:
                        self.ctx.loop_gifv(lab, m, lambda pm, a=tw, b=th, r=radius, f=focus:
                                           _fit(pm, a, b, r, f))
                if src:
                    self._load_media(lab, src, full if src != full else None, tw, th, radius,
                                     kind=m.kind, upgrade=upgrade, focus=focus,
                                     side=_decode_side(lab, tw, th, w, h, self.ctx.cfg),
                                     elsewhere=m.remote_url,
                                     words=cardparts.stand_in_words(self.ctx.cfg, m))
                elif m.kind != "image":  # a video without a still frame: say what it is
                    lab.setText(cardparts.stand_in_words(self.ctx.cfg, m))
                grid.addWidget(lab, *cell)
            elif m.kind == "audio" and self.ctx.audio_bar is not None and \
                    (bar := self.ctx.audio_bar(m)) is not None:
                row = -(-pos // 3)  # a row of its own, under the pictures
                grid.addWidget(bar, row, 0, 1, 3)
                pos = (row + 1) * 3
            elif m.kind == "unknown":  # a file: "📄 notes.txt" — text read here
                said, where = file_link(m)
                grid.addWidget(self._label(f'<a href="{esc(where)}">{esc(said)}</a>'),
                               pos // 3, pos % 3)
                pos += 1
            else:
                kind = _("media_" + (m.kind or "unknown"))
                grid.addWidget(self._label(f'<a href="{esc(full)}">[{kind}]</a>'),
                               pos // 3, pos % 3)
                pos += 1
        if self.ctx.cfg["ui"].get("alt_text") == "caption" and not covered:
            row = (pos + 2) // 3
            for i, m in enumerate(visual):
                desc = m.alt.strip()
                if desc:
                    num = f"{i + 1}. " if len(visual) > 1 else ""
                    cap = self._label(esc(num + desc[:400]), "altCaption")
                    grid.addWidget(cap, row, 0, 1, 4)
                    row += 1
        # an attachment my server didn't fetch: where it plays from (media.far_mark)
        said = list(dict.fromkeys(n for n in (cardparts.far_note(self.ctx.cfg, m)
                                              for m in atts) if n))
        for note in said:
            grid.addWidget(self._label("↗ " + esc(note), "altCaption"),
                           grid.rowCount(), 0, 1, 4)
        grid.setColumnStretch(3, 1)
        return box

    def _quote(self, quote, mode):
        """The quoted post, framed inside this one (feed.quotes = "card"), or a line
        with a link to it ("link"); a quote that can't be shown says why."""
        state, q, qid = quote.state, quote.post, quote.id
        if state not in QUOTE_SHOWN or (q is None and not qid):
            why = _("quote_" + state) if _("quote_" + state) != "quote_" + state \
                else _("quote_unavailable")
            line = "❝ " + why
            if qid and state in ("blocked_account", "blocked_domain", "muted_account"):
                line += " · " + link("thread", qid, _("quote_show_anyway"),
                                     self.theme.css("link"))
            return self._label(line, "quoteNote")
        if q is None or mode == "link":
            who = ""
            if q is not None:
                who = " " + _("quote_by", name=display_name(q.author)) + ": " + \
                    esc(snippet(q, 90))
            return self._label(link("thread", qid, "❝" + who if who else "❝ " +
                                    _("quote_open"), self.theme.css("link")), "quoteNote")
        box = ClickFrame()
        box.setObjectName("quoteBox")
        box.setCursor(Qt.CursorShape.PointingHandCursor)
        box.clicked.connect(lambda: self.ctx.on_link(f"fedtail:thread/{qid}"))
        v = QVBoxLayout(box)
        v.setContentsMargins(12, 8, 12, 10)
        v.setSpacing(4)
        acc = q.author
        v.addWidget(self._emoji_label(
            f"<b>{display_name(acc)}</b> @{esc(acc.handle)} · " + esc(self.theme.date(q.created)),
            acc.emojis, "quoteHead", wrap=False))
        if q.warning:
            v.addWidget(self._emoji_label("⚠ " + esc(q.warning), q.emojis, "cw"))
        else:
            html = self.ctx.view.in_app(q) if self.ctx.cfg["ui"]["links_in_app"] else q.text
            mk = self.ctx.cfg["feed"].get("text_markup", True)
            shown = clean(html, self.theme.css("link"), mk, link_chars(self.ctx.cfg))
            v.addWidget(self._emoji_label(shown, q.emojis, "quoteText", selectable=True))
            if q.media:
                v.addWidget(self._label("🖼 " + _("quote_media", n=len(q.media)), "quoteHead"))
        inner = inner_quote_bit(q, mode)  # it quotes too: a line, as Mastodon's page
        if inner is not None:
            v.addWidget(self._label(link("thread", inner.link.rsplit("/", 1)[1], inner.text,
                                         self.theme.css("link")), "quoteNote"))
        return box

    def _link_card(self, p):
        """The page a post links to, as the server saw it: title, a line or two of
        description, the site, a picture (feed.link_cards)."""
        mode = self.ctx.cfg["feed"].get("link_cards", "full")
        c = link_card(p, self.ctx.cfg)
        if c is None:
            return None
        url = c.url
        box = ClickFrame()
        box.setObjectName("linkCard")
        box.setCursor(Qt.CursorShape.PointingHandCursor)
        box.setToolTip(plain_tip(_hover_text(url)))
        box.clicked.connect(lambda: self.ctx.on_link(url))
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 10, 0)
        h.setSpacing(12)
        side = 96
        if mode == "full" and c.image:
            pic = QLabel()
            pic.setObjectName("linkCardImage")
            pic.setFixedSize(side, side)
            pic.setToolTip(plain_tip(c.image_alt))

            def got(pm, lab=pic):
                _set(lab, _fit(pm, side, side, 0))
            self.ctx.images.get(c.image, got, owner=pic)
            h.addWidget(pic, 0, Qt.AlignmentFlag.AlignTop)
        else:
            h.setContentsMargins(10, 0, 10, 0)
        col = QVBoxLayout()
        col.setContentsMargins(0, 8, 0, 8)
        col.setSpacing(2)
        site = c.provider or _host(url)
        col.addWidget(self._label(esc(site), "linkCardSite", wrap=False))
        if c.title:
            col.addWidget(self._label("<b>" + esc(c.title[:200]) + "</b>", "linkCardTitle"))
        desc = c.description.strip()
        if desc and mode == "full":
            col.addWidget(self._label(esc(desc[:220] + ("…" if len(desc) > 220 else "")),
                                      "linkCardText"))
        col.addStretch(1)
        h.addLayout(col, 1)
        return box

    def _translate(self):
        p = self.spec.post

        def done(result):
            self.translation = result or {}
            self.show_translation = True
            try:
                self._build()
            except RuntimeError:
                pass
        if getattr(self, "translation", None):
            self.show_translation = not self.show_translation
            self._build()
        elif self.ctx.translate:
            self.ctx.translate(p, done)

    def _reveal_media(self):
        self.media_revealed = True
        self._build()

    def _media_menu(self, lab, m, pos):
        """Save it, open it, copy its link, look it up elsewhere (common/actions)."""
        from ..common.actions import media_items
        menu = QMenu(lab)
        for it in media_items(self.ctx.cfg, m):
            if it.kind == "separator":
                menu.addSeparator()
            elif it.kind == "save":
                if self.ctx.save_image:
                    menu.addAction(it.label, lambda: self.ctx.save_image(m))
            elif it.kind == "open":
                menu.addAction(it.label, lambda u=it.url: self.ctx.open_url(u))
            elif it.kind == "copy":
                menu.addAction(it.label,
                               lambda t=it.text: QGuiApplication.clipboard().setText(t))
        menu.exec(lab.mapToGlobal(pos))

    def _load_media(self, lab, src, fallback, tw, th, radius, kind="image", upgrade=None,
                    focus=None, big=False, side=None, elsewhere="", words=""):
        """The picture into its box; if it won't come, the fallback; if nothing comes,
        say so (a click still opens it). upgrade: a sharper file to put in once this
        one is shown — if it fails, the one shown stays. A video's still frame gets a
        ▶ on it; a video without one says it's a video, not a broken picture."""
        def show(pm):
            pm = _fit(pm, tw, th, radius, focus)
            if kind != "image":
                pm = _play_mark(pm)
            try:
                lab.setPixmap(pm)
            except RuntimeError:  # the card was rebuilt meanwhile
                return
            if upgrade:
                self.ctx.images.get(upgrade, lambda big: _set(lab, _fit(big, tw, th, radius)),
                                    big=True, owner=lab,
                                    **({"max_side": side} if side else {}))

        def failed():
            if fallback and fallback != src:
                self._load_media(lab, fallback, None, tw, th, radius, kind, focus=focus,
                                 big=True, side=side, elsewhere=elsewhere, words=words)
            else:
                lab.setText(_("image_failed") if kind == "image" else
                            words or "▶ " + _("media_" + kind) + "\n"
                            + cardparts.click_words(self.ctx.cfg))
                lab.setWordWrap(True)
        # the original named: once it comes (opened in the viewer), a preview that gave up
        # is asked again instead of staying broken
        # gone from my server (404): its author's server's copy, once (Images.elsewhere)
        self.ctx.images.get(src, show, failed=failed, original=fallback or upgrade, big=big,
                            owner=lab, elsewhere=elsewhere if src != elsewhere else "",
                            **({"max_side": side} if side else {}))


def _emoji_into(lab, html, emojis, px, images):
    """The label's text with the custom emoji as pictures: those on disk at once, the
    others standing as a transparent picture of their size till they come (the text
    keeps its height: the lane jumped as they came, 18.12) — or as their :code: again
    when they won't come."""
    gave_up = set()
    make = getattr(images, "blank", None)

    def blank(url):
        return None if url in gave_up or make is None else make()

    def render():
        out, missing = emojify(html, emojis, px, images.local, blank)
        try:
            lab.setText(out)
        except RuntimeError:  # the card was rebuilt meanwhile
            return []
        return missing

    def failed(url):
        gave_up.add(url)
        render()
    for url in set(render()):
        images.get(url, lambda _pm: render(), 128, failed=lambda u=url: failed(u),
                   owner=lab)


def _set(lab, pm):
    try:
        lab.setPixmap(pm)
    except RuntimeError:  # gone meanwhile
        pass


def _play_mark(pm):
    """A round ▶ in the middle of a still frame."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QPolygonF
    out = QPixmap(pm)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    side = max(28, min(out.width(), out.height()) // 4)
    dpr = out.devicePixelRatio() or 1
    cx, cy = out.width() / dpr / 2, out.height() / dpr / 2
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 140))
    p.drawEllipse(QPointF(cx, cy), side / 2, side / 2)
    p.setBrush(QColor(255, 255, 255, 230))
    r = side / 4
    p.drawPolygon(QPolygonF([QPointF(cx - r * 0.7, cy - r), QPointF(cx - r * 0.7, cy + r),
                             QPointF(cx + r, cy)]))
    p.end()
    return out


def _conv_key(spec):
    c = spec.extra.get("conversation")
    return (len(c["members"]), c["unread"], c["last"].id) if c else None


def _hover_text(url):
    """What a link's tooltip says: the web address, also for in-app links that
    were made from one (fedtail:resolve/…)."""
    if url.startswith("http"):
        return url
    if url.startswith("fedtail:resolve/"):
        return unquote(url[len("fedtail:resolve/"):])
    if url.startswith("fedtail:tag/"):
        return "#" + unquote(url[len("fedtail:tag/"):]).partition(" by:")[0]
    return ""


def _decode_side(lab, tw, th, w, h, cfg):
    """common/lane.py decode_side, on this label's screen."""
    from .images import FEED_SIDE
    try:
        dpr = max(1.0, float(lab.devicePixelRatioF()))
    except (AttributeError, RuntimeError):
        dpr = 1.0
    return decode_side(tw, th, w, h, cfg, dpr, FEED_SIDE)



_HINTS = {}  # (words, style, has a picture, font, stylesheet's id) → width


def _hint_width(b):
    """A button's width as Qt would ask it — once for each kind of button: every card
    has the same few ("Reply", "Like · 3"…), and asking each of them its size hint
    styled them all one by one (0.4 s when a lane opened, 23.10)."""
    key = (b.text(), int(b.toolButtonStyle().value) if hasattr(b, "toolButtonStyle")
           else 0, not b.icon().isNull(), b.font().key(), b.objectName(),
           id(b.style()))
    w = _HINTS.get(key)
    if w is None:
        if len(_HINTS) > 2000:
            _HINTS.clear()
        w = _HINTS[key] = b.sizeHint().width()
    return w


class _ActionsBox(QWidget):
    """The row of buttons under a post. Too narrow for the labels (a narrow window, a
    long word in a translation): the buttons go short — icon or glyph and the count —
    instead of Qt cutting the words; wide again, the labels come back."""

    def __init__(self):
        super().__init__()
        self.short = []   # (button, short text, icon)
        self.full = None  # (text, style) of each button as built
        self.is_short = False

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.full is None:
            # measured once: asking every button its size on every resize of every card
            # froze the window for a second when a lane opened
            self.full = [(b.text(), b.toolButtonStyle()) for b, _t, _i in self.short]
            lay = self.layout()
            self._full_width = sum(_hint_width(b) for b, _t, _i in self.short) + \
                lay.spacing() * (lay.count() + 1) + 40  # the ⋯ button and some air
        go_short = self._full_width > self.width()
        if go_short == self.is_short:
            return
        for (b, text, ic), (full_text, full_style) in zip(self.short, self.full,
                                                          strict=False):
            if go_short:
                b.setText(text)
                b.setToolButtonStyle(
                    Qt.ToolButtonStyle.ToolButtonTextOnly if ic.isNull() else
                    (Qt.ToolButtonStyle.ToolButtonTextBesideIcon if text
                     else Qt.ToolButtonStyle.ToolButtonIconOnly))
                if not ic.isNull():
                    b.setIcon(ic)
            else:
                b.setText(full_text)
                b.setToolButtonStyle(full_style)
        self.is_short = go_short




def account_color(name):
    """A colour of its own for each account, from its name (common/lane.py's)."""
    from ..common.lane import account_color as color
    return color(name)


def _age_days(p, cfg):
    """How many days old a post is, when that's more than feed.old_days; else 0."""
    limit = int(cfg["feed"].get("old_days", 30) or 0)
    if not limit or p.created is None:
        return 0
    from datetime import UTC, datetime
    days = (datetime.now(UTC) - p.created).days
    return days if days > limit else 0

def _dims(m):
    return (m.width, m.height) if m.width and m.height else (None, None)


def _thumb_box(w, h, height=THUMB_H, max_w=THUMB_MAX_W):
    return thumb_box(w, h, height, max_w)


def _focus(m):
    """The author's focus point (x, y in -1…1, y up), (0, 0) if none."""
    if not m.focus:
        return 0.0, 0.0
    x, y = m.focus
    return max(-1.0, min(1.0, x)), max(-1.0, min(1.0, y))


def _crop_rect(sw, sh, w, h, focus):
    """Where a w×h window over a picture scaled to sw×sh goes, centred on the focus."""
    fx, fy = focus
    cx, cy = (fx + 1) / 2 * sw, (1 - fy) / 2 * sh
    x = int(min(max(cx - w / 2, 0), max(sw - w, 0)))
    y = int(min(max(cy - h / 2, 0), max(sh - h, 0)))
    return x, y


def _fit(pm: QPixmap, w, h, radius=0, focus=None):
    """Into w×h: whole (focus None), or filling it, cut around the focus point."""
    if focus is None:
        scaled = pm.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
    else:
        big = pm.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation)
        x, y = _crop_rect(big.width(), big.height(), w, h, focus)
        scaled = big.copy(x, y, min(w, big.width()), min(h, big.height()))
    if not radius:
        return scaled
    out = QPixmap(scaled.size())
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(out.rect()), radius, radius)
    p.setClipPath(path)
    p.drawPixmap(0, 0, scaled)
    p.end()
    return out


AVATAR_RADIUS = -1  # shape.avatar_radius of the theme in use (set by the window)


def _round(pm: QPixmap, size, radius=None):
    """An avatar cut to the theme's shape: a circle (-1), a square (0), rounded corners."""
    radius = AVATAR_RADIUS if radius is None else radius
    scaled = pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                       Qt.TransformationMode.SmoothTransformation)
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    if radius is None or radius < 0:
        path.addEllipse(QRectF(0, 0, size, size))
    else:
        path.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    p.setClipPath(path)
    p.drawPixmap((size - scaled.width()) // 2, (size - scaled.height()) // 2, scaled)
    p.end()
    return out


def _ids(posts):
    return [p.id for p in posts or ()]


def _parent_key(p):
    if p is None or p == "missing":
        return p
    return (p.id, p.text)
