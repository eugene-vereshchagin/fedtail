"""TOML's names, for the two modules that write config.toml line by line
(core/config_edit.py, core/config_update.py): a table's header with whatever name TOML
allows — `[lanes.words."друзья"]`, `[lanes.words.my-lane]` — and a key written back as
TOML takes it. A header not recognised was taken for the lines of the table before it,
and went with that."""

import json
import re
import tomllib

_BARE = re.compile(r"[A-Za-z0-9_-]+\Z")
_KEY = r"""(?:[A-Za-z0-9_-]+|"(?:[^"\\]|\\.)*"|'[^']*')"""
# the first name is always a bare one: `["a"]` and `[1]` are lines of a list's value
_FIRST = r"[A-Za-z_][A-Za-z0-9_-]*"
_LINE = re.compile(rf"\s*\[\[?\s*({_FIRST}(?:\s*\.\s*{_KEY})*)\s*\]\]?\s*(#.*)?\Z")
_COMMENTED = re.compile(r"\s*#\s*\[([A-Za-z0-9_]+)\]\s*\Z")
_NAME = re.compile(_KEY)


def lines(text):
    """The text's lines as TOML counts them: "\\n" alone ends one — str.splitlines() broke
    a comment or a value at U+2028, U+0085 and the like."""
    got = text.replace("\r\n", "\n").split("\n")
    return got if got[-1] else got[:-1]


def string(value):
    """A text as TOML writes it: JSON's escapes, and DEL, which only TOML forbids bare."""
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def key(name):
    """A key as TOML writes it: bare when it may be, else in quotes."""
    name = str(name)
    return name if _BARE.match(name) else string(name)


def _plain(name):
    """A name of a header's (bare or in quotes) → as key() writes it."""
    if name[0] not in "\"'":
        return name
    try:
        return key(next(iter(tomllib.loads(f"{name} = 0"))))
    except tomllib.TOMLDecodeError:
        return name


class Headers:
    """match(line) → a match whose group(1) is the table's name, `lanes.words."друзья"`,
    its spaces and needless quotes gone; None — not a header. commented: `#[ui]`, a whole
    section commented out, is one too."""

    def __init__(self, commented=False):
        self.commented = commented

    def match(self, line):
        m = _LINE.match(line)
        if m:
            return _LINE.match("[" + ".".join(map(_plain, _NAME.findall(m.group(1)))) + "]")
        return _COMMENTED.match(line) if self.commented else None
