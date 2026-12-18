"""Markdown of a Nostr article (NIP-23, kind 30023) made into the HTML a post may hold.

A small renderer of its own, the standard library only: what articles use — headings
(drawn as bold paragraphs: a post holds no headings), paragraphs, emphasis, strikes,
inline code and fenced code blocks, links, bare addresses, block quotes, lists, rules.
Pictures (``![alt](url)``) are taken out to be the post's attachments, as a note's are.
No raw HTML passes: everything is escaped first. The text between the Markdown —
addresses, ``nostr:`` names, #tags, :emoji: — goes to ``plain``, the note's own linker
(events.py), so an article's mentions and tags are the same as a note's."""

import html
import re

_FENCE = re.compile(r"^\s{0,3}(```|~~~)")
_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_RULE = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
_QUOTE = re.compile(r"^\s{0,3}>\s?(.*)$")
_BULLET = re.compile(r"^\s*([-*+])\s+(.*)$")
_NUMBER = re.compile(r"^\s*(\d{1,9})[.)]\s+(.*)$")
_SETEXT = re.compile(r"^\s{0,3}(=+|-+)\s*$")

# inline: what is atomic — code spans, pictures, links, bare addresses, nostr names
_ATOM = re.compile(
    r"(?P<code>`+)(?P<codetext>.+?)(?P=code)"
    r"|!\[(?P<alt>[^\]]*)\]\((?P<src>(?:[^()\s]|\([^()\s]*\))+)(?:\s+\"[^\"]*\")?\)"
    r"|\[(?P<label>[^\]]+)\]\((?P<href>(?:[^()\s]|\([^()\s]*\))+)(?:\s+\"[^\"]*\")?\)"
    r"|<(?P<auto>https?://[^>\s]+)>"
    r"|(?P<bare>https?://[^\s<>\"']+|(?:nostr:)?(?:npub|nprofile|note|nevent|naddr)1"
    r"[02-9ac-hj-np-z]{6,})", re.I)
_EMPH = re.compile(
    r"\*\*(?P<b1>\S(?:.*?\S)?)\*\*|__(?P<b2>\S(?:.*?\S)?)__(?!\w)"
    r"|~~(?P<s>\S(?:.*?\S)?)~~"
    r"|\*(?P<i1>[^\s*](?:[^*]*?[^\s*])?)\*|(?<!\w)_(?P<i2>[^\s_](?:[^_]*?[^\s_])?)_(?!\w)")
_SAFE_LINK = ("http://", "https://", "nostr:")


def render(text, plain=html.escape):
    """Markdown → (HTML, pictures [(url, alt)]). plain(text): the HTML of a run of text
    with no Markdown in it (escaped; the note's linker gives links, mentions, tags)."""
    pics = []
    out = _blocks(str(text or "").replace("\r\n", "\n").split("\n"), plain, pics)
    return out, pics


def _blocks(lines, plain, pics):
    out, para, i = [], [], 0

    def flush():
        if para:
            got = _inline(" ".join(x.strip() for x in para), plain, pics).strip()
            if got:
                out.append("<p>" + got + "</p>")
            para.clear()

    while i < len(lines):
        line = lines[i]
        fence = _FENCE.match(line)
        if fence:
            flush()
            mark, code = fence.group(1), []
            i += 1
            while i < len(lines) and not lines[i].lstrip().startswith(mark):
                code.append(lines[i])
                i += 1
            i += 1
            out.append("<pre><code>" + html.escape("\n".join(code)) + "</code></pre>")
            continue
        if not line.strip():
            flush()
            i += 1
            continue
        head = _HEADING.match(line)
        if head:
            flush()
            out.append(_heading(head.group(2), plain, pics))
            i += 1
            continue
        if para and _SETEXT.match(line):  # a paragraph underlined: a heading
            out.append(_heading(" ".join(x.strip() for x in para), plain, pics))
            para.clear()
            i += 1
            continue
        if _RULE.match(line):
            flush()
            out.append("<p>⁂</p>")
            i += 1
            continue
        if _QUOTE.match(line):
            flush()
            inner = []
            while i < len(lines) and lines[i].strip():
                q = _QUOTE.match(lines[i])
                if q is None:
                    break
                inner.append(q.group(1))
                i += 1
            out.append("<blockquote>" + _blocks(inner, plain, pics) + "</blockquote>")
            continue
        listed = _BULLET.match(line) or _NUMBER.match(line)
        if listed and not para:
            tag = "ul" if _BULLET.match(line) else "ol"
            items = []
            while i < len(lines):
                cur = lines[i]
                m = _BULLET.match(cur) if tag == "ul" else _NUMBER.match(cur)
                if m:
                    items.append([m.group(2)])
                elif cur.strip() and items and (cur.startswith((" ", "\t")) or
                                                not (_BULLET.match(cur) or
                                                     _NUMBER.match(cur))):
                    if not cur.startswith((" ", "\t")) and _HEADING.match(cur):
                        break
                    items[-1].append(cur.strip())
                else:
                    break
                i += 1
            start = ""
            if tag == "ol":
                first = int(listed.group(1))
                start = f' start="{first}"' if first != 1 else ""
            out.append(f"<{tag}{start}>" + "".join(
                "<li>" + _inline(" ".join(x.strip() for x in it), plain, pics) + "</li>"
                for it in items) + f"</{tag}>")
            continue
        para.append(line)
        i += 1
    flush()
    return "".join(out)


def _heading(words, plain, pics):
    return "<p><strong>" + _inline(words.strip(), plain, pics) + "</strong></p>"


def _inline(s, plain, pics):
    out, pos = [], 0
    for m in _ATOM.finditer(s):
        out.append(_emphasis(s[pos:m.start()], plain, pics))
        out.append(_atom(m, plain, pics))
        pos = m.end()
    out.append(_emphasis(s[pos:], plain, pics))
    return "".join(out)


def _atom(m, plain, pics):
    if m.group("code"):
        return "<code>" + html.escape(m.group("codetext").strip()) + "</code>"
    if m.group("src") is not None:
        src = m.group("src")
        if src.lower().startswith(("http://", "https://")):
            pics.append((src, m.group("alt") or ""))
        return ""
    if m.group("href") is not None:
        href, label = m.group("href"), m.group("label")
        inner = _emphasis(label, html.escape, pics)
        if href.lower().startswith(("nostr:", "npub1", "nprofile1", "note1", "nevent1",
                                    "naddr1")) and label.strip() in (href, href[6:]):
            return plain(href)
        if not href.lower().startswith(_SAFE_LINK):
            return inner
        if href.lower().startswith("nostr:"):
            got = plain(href)  # inside fedtail, as a note's nostr: name is
            link = re.search(r'href="([^"]+)"', got)
            href = html.unescape(link.group(1)) if link else href
        shown = html.escape(href, quote=True)
        return f'<a href="{shown}" rel="nofollow noopener" target="_blank">{inner}</a>'
    if m.group("auto"):
        return plain(m.group("auto"))
    return plain(m.group("bare"))


def _emphasis(s, plain, pics):
    if not s:
        return ""
    out, pos = [], 0
    for m in _EMPH.finditer(s):
        out.append(plain(s[pos:m.start()]))
        if m.group("b1") or m.group("b2"):
            out.append("<strong>" + _emphasis(m.group("b1") or m.group("b2"), plain, pics)
                       + "</strong>")
        elif m.group("s"):
            out.append("<del>" + _emphasis(m.group("s"), plain, pics) + "</del>")
        else:
            out.append("<em>" + _emphasis(m.group("i1") or m.group("i2"), plain, pics)
                       + "</em>")
        pos = m.end()
    out.append(plain(s[pos:]))
    return "".join(out)
