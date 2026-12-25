"""Pictures inside a post's text, as the author wrote them (feed.inline_images).

Friendica, Hubzilla and Akkoma let an author put pictures between paragraphs. A
Mastodon-compatible server (Mastodon, GoToSocial) passes such a post on with the
pictures taken out of `content` and only listed in `media_attachments` — a grid at the
end. The author's server still has the whole text: Friendica's ActivityPub object keeps
the unmodified HTML in `contentMap` (its `content` is the "minimized" one, for Mastodon's
sake), Hubzilla and Akkoma put the pictures in `content` itself.

For a post of a server named in `feed.inline_images` that has pictures, the author's
object is asked once (no token, the same way as `long_form`), its HTML made safe and cut
at every picture into blocks: pieces of text (valid HTML each) and pictures {src, alt,
link, media_id}; a picture is matched to the attachment of my own server's copy of the
post (by address — a size suffix `-0`/`-1` in the file's name is not told apart), which
is what the interfaces draw. The result is kept inside the stored post as `fedtail_inline`
(store.set_inline; an edit drops it, store.put_statuses keeps it otherwise) and the post
is told as changed (`status_updated`). What is not there is remembered too: "none", asked
again after a day at the earliest (an error: the same).

The functions at the top are pure (no I/O, no state): `pick_html`, `split_blocks`,
`match_media`, `blocks_of`. `InlineMixin` is the Core's part of it.
"""

import html
import logging
import re
import time
from html.parser import HTMLParser
from urllib.parse import urlsplit

from ..model.text import short_refs, unescape
from .proto import raw
from .state import CoreState

log = logging.getLogger(__name__)

VERSION = 1
RETRY_S = 86400          # nothing came: asked again after this
PER_ROUND = 20           # posts asked after one round of new ones, at most

# What a post's text may hold: the lists of frontends/richtext, which the core can't import
# (links: the web's and mail only, pictures: https only).
ALLOWED_TAGS = {"p", "br", "a", "span", "b", "strong", "i", "em", "u", "s", "del",
                "code", "pre", "blockquote", "ul", "ol", "li", "small"}
VOID_TAGS = {"br"}
DROP_WITH_CONTENT = {"script", "style", "iframe", "object", "embed", "template", "noscript",
                     "svg", "math", "head", "title", "textarea", "select"}
AS_PARAGRAPH = {"h1", "h2", "h3", "h4", "h5", "h6", "div", "section", "article", "header",
                "footer", "aside", "table", "figure", "figcaption", "details", "summary"}
AS_BREAK = {"tr", "hr", "dt", "dd"}
AS_SPACE = {"td", "th"}
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_TAGS = re.compile(r"<[^>]*>")
_NESTED_P = re.compile(r"((?:<p>)|(?:</p>))(?:\1)+")
_EDGE_BR = re.compile(r"^(?:\s|<br>)+|(?:\s|<br>)+$")
_SIZE_SUFFIX = re.compile(r"-\d+(\.[A-Za-z0-9]{1,5})?$")


def safe_link(href):
    """An address a post's link may keep: the web's or mail's, else ""."""
    href = (href or "").strip()
    if not href or _CONTROL.search(href):
        return ""
    return href if href.lower().startswith(("http://", "https://", "mailto:")) else ""


def safe_src(src):
    """A picture's address: https only, else ""."""
    src = (src or "").strip()
    return src if src.lower().startswith("https://") and not _CONTROL.search(src) else ""


class _Splitter(HTMLParser):
    """HTML → blocks. Tags are written lazily: an element's start tag goes out with the
    first thing inside it, so a <p> or an <a> that held only a picture is never there."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self.out = []      # the pieces of the text block being made
        self.stack = []    # open elements: [name, start, end, written, href]
        self.skip = 0

    def _open(self):
        """The start tags of the open elements not written in this block yet."""
        for el in self.stack:
            if not el[3]:
                self.out.append(el[1])
                el[3] = True

    def _flush(self):
        """The block made so far: closed, kept when it says anything."""
        for el in reversed(self.stack):
            if el[3]:
                self.out.append(el[2])
            el[3] = False
        text = _NESTED_P.sub(r"\1", "".join(self.out))  # a <div> holding <p>s: one level
        self.out = []
        if unescape(_TAGS.sub("", text)).replace("\xa0", " ").strip():
            self.blocks.append({"kind": "text", "html": _EDGE_BR.sub("", text)})

    def _text(self, text):
        if text.strip():
            self._open()
            self.out.append(html.escape(text, quote=False))
        elif self.out and text:
            self.out.append(" ")

    def _break(self):
        if self.out:
            self._open()
            self.out.append("<br>")

    def handle_starttag(self, tag, attrs):
        if tag in DROP_WITH_CONTENT:
            self.skip += 1
            return
        if self.skip:
            return
        a = dict(attrs)
        if tag == "img":
            src = safe_src(a.get("src"))
            if src:
                link = next((el[4] for el in reversed(self.stack) if el[0] == "a" and el[4]),
                            "")
                self._flush()
                self.blocks.append({"kind": "image", "src": src,
                                    "alt": (a.get("alt") or a.get("title") or "").strip(),
                                    "link": link, "media_id": ""})
        elif tag in AS_BREAK or tag in VOID_TAGS:
            self._break()
        elif tag in AS_SPACE:
            self._text(" ")
        elif tag in AS_PARAGRAPH:
            self.stack.append(["p", "<p>", "</p>", False, ""])
        elif tag == "a":
            href = safe_link(a.get("href"))
            if href:
                self.stack.append(["a", f'<a href="{html.escape(href, quote=True)}">', "</a>",
                                   False, href])
            else:  # a link to nowhere safe: its words stay
                self.stack.append(["a", "", "", False, ""])
        elif tag in ALLOWED_TAGS:
            self.stack.append([tag, f"<{tag}>", f"</{tag}>", False, ""])

    def handle_startendtag(self, tag, attrs):
        if tag in VOID_TAGS or tag in AS_BREAK or tag == "img":
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in DROP_WITH_CONTENT:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        name = "p" if tag in AS_PARAGRAPH else tag
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == name:
                for el in reversed(self.stack[i:]):
                    if el[3]:
                        self.out.append(el[2])
                del self.stack[i:]
                return

    def handle_data(self, data):
        if not self.skip:
            self._text(data)

    def done(self):
        self.close()
        self._flush()
        return self.blocks


def split_blocks(html_text):
    """Server HTML → [{"kind": "text", "html"} | {"kind": "image", "src", "alt", "link",
    "media_id": ""}]: made safe (the allowed tags only, no scripts, links to the web and
    mail, pictures over https) and cut at every picture; the text pieces are valid HTML
    (what a cut opened is closed and not reopened for nothing), empty ones are gone."""
    p = _Splitter()
    p.feed(short_refs(html_text or ""))
    return p.done()


def _plain(url):
    """An address without its query and fragment, to be compared."""
    return str(url or "").split("#", 1)[0].split("?", 1)[0]


def _normal(url):
    """…and without the size suffix Friendica puts in a file's name (-0, -1: the same
    photo in another size)."""
    return _SIZE_SUFFIX.sub(r"\1", _plain(url))


def match_media(blocks, attachments):
    """Each picture of the blocks gets the id of the attachment it is, among `attachments`
    (the post's media as the server gave them): by an address — exactly, then without the
    size suffix of the file's name; one attachment is taken by one picture, unless there
    are no others left. Returns the blocks (new dicts)."""
    pics = [(raw.media_id(m), raw.media_urls(m)) for m in attachments
            if isinstance(m, dict) and raw.media_is_image(m) and raw.media_id(m)]
    used, out = set(), []
    for b in blocks:
        b = dict(b)
        if b["kind"] == "image":
            found = ""
            for norm in (_plain, _normal):
                want = norm(b["src"])
                hits = [i for i, urls in pics if want in {norm(u) for u in urls}]
                found = next((i for i in hits if i not in used), hits[0] if hits else "")
                if found:
                    break
            b["media_id"] = found
            used.add(found)
        out.append(b)
    return out


def _lang_of(key):
    return str(key).lower().replace("_", "-").split("-")[0]


def pick_html(obj, lang=""):
    """The HTML of an ActivityPub object with the pictures in it: a `contentMap` value (the
    post's language first) holding an <img>, else `content` holding one; "" — none."""
    if isinstance(obj, dict) and obj.get("type") in ("Create", "Update") \
            and isinstance(obj.get("object"), dict):
        obj = obj["object"]
    if not isinstance(obj, dict):
        return ""
    cmap = obj.get("contentMap")
    if isinstance(cmap, dict):
        have = [(k, v) for k, v in cmap.items() if isinstance(v, str) and "<img" in v.lower()]
        want = _lang_of(lang) if lang else ""
        for k, v in have:
            if want and _lang_of(k) == want:
                return v
        if have:
            return have[0][1]
    content = obj.get("content")
    return content if isinstance(content, str) and "<img" in content.lower() else ""


def blocks_of(obj, attachments, lang=""):
    """What an author's object makes: the blocks (pictures matched), [] — nothing to show
    in it (no pictures, or none that are safe)."""
    blocks = split_blocks(pick_html(obj, lang))
    if not any(b["kind"] == "image" for b in blocks):
        return []
    return match_media(blocks, attachments)


def software_word(name):
    """What a server runs as one word, lower case: "Friendica 2024.12" → "friendica"."""
    parts = str(name or "").split()
    return parts[0].lower() if parts else ""


class InlineMixin(CoreState):
    """The Core's part: asking the authors' servers (feed.inline_images)."""

    def inline_wanted(self, st):
        """Is this post (a status, or a boost of one) one to ask its author's server for the
        pictures in the text? Cheap: no network (the software is asked later)."""
        if not self.cfg["feed"].get("inline_images"):
            return False
        p = raw.real(st)
        uri = p.get("uri") or ""
        if not isinstance(uri, str) or not uri.startswith("https://") or not p.get("id"):
            return False
        if self.me and (p.get("account") or {}).get("id") == self.me.get("id"):
            return False
        if not any(raw.media_is_image(m) for m in raw.media(p)):
            return False
        inl = raw.inline(p)
        if inl is None or inl.get("edited") != raw.edited_at(p):
            return True
        # asked and nothing: again after a day
        return bool(inl.get("none")) and time.time() - float(inl.get("at") or 0) > RETRY_S

    def _inline_software_ok(self, p):
        """False when the author's server is known (nodeinfo, kept) to run something else:
        no job for it, and no place taken from the ones that qualify."""
        host = (urlsplit(p.get("uri") or "").hostname or "").lower()
        name = self.software_cached(host)
        if name is None:
            return True  # not known yet: the job asks
        wanted = {str(x).lower() for x in self.cfg["feed"].get("inline_images") or ()}
        return software_word(name) in wanted

    def own_inline(self, st):
        """A post whose pictures my server already put into its text (GtS++, the
        attachments marked; servers.server_inline_images): its blocks made from the text
        itself, no request anywhere, kept and told as fetch_inline's are. → the blocks,
        or None (not such a post, or done before)."""
        if not self.cfg["servers"].get("server_inline_images", True):
            return None
        p = raw.real(st)
        if not p.get("id") or not raw.inline_marked(p):
            return None
        inl = raw.inline(p)
        if inl is not None and inl.get("edited") == raw.edited_at(p) and inl.get("own"):
            return None
        blocks = blocks_of({"content": raw.content(p)}, raw.media(p), p.get("language") or "")
        if not blocks:
            return None
        data = {"v": VERSION, "blocks": blocks, "edited": raw.edited_at(p), "own": True}
        if self.store.set_inline(p["id"], data):
            got = self.store.get_status(p["id"])
            if got is not None:
                self.emit("status_updated", got)
        return blocks

    def ask_inline(self, statuses):
        """After a round (or a thread) stored these: the ones that qualify are asked about,
        in the background, at most PER_ROUND, never one twice at once. The ones my server
        laid out itself (GtS++) are made here at once (own_inline)."""
        rest = []
        for st in statuses:
            try:
                if self.own_inline(st) is None:
                    rest.append(st)
            except Exception as e:  # noqa: BLE001 — a picture in the text is a nicety
                log.debug("own inline: %s", e)
                rest.append(st)
        statuses = rest
        if not self.cfg["feed"].get("inline_images"):
            return
        todo = {}
        for st in statuses:
            p = raw.real(st)
            if p.get("id") in todo or p.get("id") in self._inline_inflight:
                continue
            if self.inline_wanted(p) and self._inline_software_ok(p):
                todo[p["id"]] = p
            if len(todo) >= PER_ROUND:
                break
        for sid, p in todo.items():
            self._inline_inflight.add(sid)
            self.bg.submit(self._inline_job, p)

    def _inline_job(self, st):
        try:
            self.fetch_inline(st)
        except Exception as e:  # noqa: BLE001 — their server, anything goes
            log.debug("inline %s: %s", st.get("id"), e)
        finally:
            self._inline_inflight.discard(st.get("id"))

    def fetch_inline(self, st):
        """Fetch, keep and tell one post's pictures-in-text; the blocks, or None. Blocking:
        the background's job (ask_inline), or a test's."""
        p = raw.real(st)
        sid, uri = p["id"], p.get("uri") or ""
        host = (urlsplit(uri).hostname or "").lower()
        wanted = {str(x).lower() for x in self.cfg["feed"].get("inline_images") or ()}
        if not host or software_word(self.server_software_now(host)) not in wanted:
            return None  # not asked, so not remembered: what it runs may be learned later
        blocks = None
        try:
            blocks = blocks_of(self._origin_json(uri), raw.media(p), p.get("language") or "")
        except Exception as e:  # noqa: BLE001 — a timeout, a refusal, not JSON
            log.debug("inline %s: %s", sid, e)
        edited = raw.edited_at(p)
        data = {"v": VERSION, "blocks": blocks, "edited": edited} if blocks else \
            {"v": VERSION, "none": True, "at": time.time(), "edited": edited}
        if self.store.set_inline(sid, data):
            got = self.store.get_status(sid)
            if got is not None:
                self.emit("status_updated", got)
        return blocks or None
