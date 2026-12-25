"""Setting one option in the user's config.toml, the way a person would: that one line
changes and nothing else — the comments, the order, the user's own notes, the other
values stay as they are. The file stays the one place the settings live: the settings
window (frontends/common/settings.py) only reads it and writes it through here.

    text = set_value(text, "ui", "theme", "paper")   # `theme = "paper"`
    text = unset(text, "ui", "theme")                # `#theme = …`: the default again
    save(path, {("ui", "theme"): "paper", ("ui", "font_size"): UNSET})

Where the option is:
* set (`key = …`, maybe over several lines for a list) — its value is replaced;
* commented out (`#key = …`, as --update-config leaves new ones) — that line becomes
  `key = …`, the explanation above it stays;
* not mentioned — it goes at the end of its section, with the reference's explanation
  above it; a section the file doesn't have goes at the end of the file.

save() checks the new text reads back to the very values asked for and passes
config.validate, keeps the old file as config.toml.bak and replaces the file in one
step (a crash halfway leaves the old one).
"""

from __future__ import annotations

import copy
import functools
import os
import re
import tomllib

from . import toml_keys

# `[ui]`, and a sub-table — `[[lanes.custom]]`, `[lanes.x]` — as a section of its own
# ("lanes.custom"): a section's options end where its sub-tables begin
_HEADER = toml_keys.Headers()


class _Unset:
    def __repr__(self):
        return "UNSET"


UNSET = _Unset()  # save(): back to the default (the line commented out)


def toml_value(v):
    """A value as TOML writes it: true, 12, "text", ["a", "b"]."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, str):
        return toml_keys.string(v)  # TOML basic strings escape as JSON does
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(toml_value(x) for x in v) + "]"
    raise TypeError(f"can't write {type(v).__name__} to the config")


def _option(key):
    return re.compile(r"^(\s*)(#\s*)?" + re.escape(key) + r"\s*=")


def _value_end(lines, i):
    """The last line of the option starting at lines[i]: a list may go on for several
    lines, until its brackets close (strings and comments don't count)."""
    depth, j = 0, i
    while j < len(lines):
        line = lines[j]
        body = line.split("=", 1)[1] if j == i and "=" in line else line
        if j > i:
            body = body.lstrip("#") if lines[i].lstrip().startswith("#") else body
        in_str = None
        k = 0
        while k < len(body):
            c = body[k]
            if in_str:
                if c == "\\" and in_str == '"':
                    k += 2
                    continue
                if c == in_str:
                    in_str = None
            elif c in "\"'":
                in_str = c
            elif c == "#":
                break
            elif c == "[":
                depth += 1
            elif c == "]":
                depth -= 1
            k += 1
        if depth <= 0:
            return j
        j += 1
    return i  # brackets never closed: the one line, as the file is broken anyway


def _sections(lines):
    """{section: (header line, end line exclusive)} of the real (not commented) headers."""
    out, cur, start = {}, None, 0
    for i, line in enumerate(lines):
        m = _HEADER.match(line)
        if m:
            if cur is not None:
                out.setdefault(cur, (start, i))
            cur, start = m.group(1), i
    if cur is not None:
        out.setdefault(cur, (start, len(lines)))
    return out


def _find(lines, section, key, sections=None):
    """(first, last, commented) of the option inside its section, or None. A set line
    wins over a commented-out one. sections: _sections(lines), when made already."""
    span = (_sections(lines) if sections is None else sections).get(section)
    if span is None:
        return None
    pat = _option(key)
    commented = None
    i = span[0] + 1
    while i < span[1]:
        m = pat.match(lines[i])
        if m:
            end = _value_end(lines, i)
            if not m.group(2):
                return i, end, False
            if commented is None:
                commented = (i, end, True)
            i = end + 1
            continue
        i += 1
    return commented


def _doc_of(section, key, example_text):
    if not example_text:
        return []
    from .config_update import parse_example
    for k, block in parse_example(example_text).get(section, []):
        if k == key:
            return block[:-1]
    return []


def set_value(text, section, key, value, example_text=""):
    """The text with section.key set to value (see the module's docstring)."""
    lines = toml_keys.lines(text)
    line = f"{key} = {toml_value(value)}"
    found = _find(lines, section, key)
    if found is not None:
        first, last, _c = found
        indent = lines[first][:len(lines[first]) - len(lines[first].lstrip())]
        lines[first:last + 1] = [indent + line]
    else:
        span = _sections(lines).get(section)
        block = _doc_of(section, key, example_text) + [line]
        if span is None:
            while lines and not lines[-1].strip():
                lines.pop()
            lines += ["", f"[{section}]"] + block
        else:
            from .config_update import _is_comment
            end = span[1]
            # above the blank lines and the next chapter's banner, under the last option
            while end > span[0] + 1 and (not lines[end - 1].strip()
                                         or _is_comment(lines[end - 1])):
                end -= 1
            lines[end:end] = [""] + block if lines[end - 1].strip() else block
    return "\n".join(lines) + "\n"


def unset(text, section, key, default=None):
    """The text with section.key commented out — the program's default from then on.
    `default` (when given) is written in the commented line, as the reference has it."""
    lines = toml_keys.lines(text)
    found = _find(lines, section, key)
    if found is None or found[2]:
        return text if text.endswith("\n") else text + "\n"
    first, last, _c = found
    indent = lines[first][:len(lines[first]) - len(lines[first].lstrip())]
    shown = toml_value(default) if default is not None else \
        lines[first].split("=", 1)[1].strip()
    lines[first:last + 1] = [f"{indent}#{key} = {shown}"]
    return "\n".join(lines) + "\n"


@functools.lru_cache(maxsize=4)
def _read_only(text):
    """(lines, _sections) of a file's text, made once for many questions: the settings
    window asks is_set of every option (443) and split the whole file each time — 0.4 s
    frozen on opening it (16.12)."""
    lines = tuple(toml_keys.lines(text))
    return lines, _sections(lines)


def is_set(text, section, key):
    """Set in the file — where its layout keeps it, or where 0.20 and before did."""
    from .config import file_place, older_places
    lines, sections = _read_only(text)
    for place in (file_place(section, key), *older_places(section, key)):
        found = _find(lines, place[0], place[1], sections)
        if found is not None and not found[2]:
            return True
    return False


def _drop(text, section, key):
    """The line (and its value's lines) of section.key gone — an option written in its
    new place leaves the older one (its explanation above stays, `--rebuild-config`
    tidies the whole file)."""
    lines = toml_keys.lines(text)
    found = _find(lines, section, key)
    if found is None:
        return text
    first, last, _c = found
    del lines[first:last + 1]
    return "\n".join(lines) + "\n"


# options that are arrays of tables: written as [[section.key]] blocks, not a line
TABLES = {("lanes", "custom"), ("lanes", "tag_groups")}


def set_tables(text, section, key, tables):
    """The text with every [[section.key]] block replaced by these tables (a list of
    dicts; [] — none left): where the first one stood, else at the end. The comments
    above a block and between blocks stay; `key = […]` in [section], if set, is
    commented out (TOML won't have both)."""
    from .config_update import _is_comment, _lane_table, _toml
    lines = text.rstrip("\n").split("\n") if text.strip() else []
    # (a set's name may want quotes: lanes.sets."мой набор")
    name = f"{section}.{SET}{toml_keys.key(key[len(SET):])}" if key.startswith(SET) else \
        f"{section}.{key}"
    out, at, i = [], None, 0
    while i < len(lines):
        m = _HEADER.match(lines[i])
        if m and lines[i].lstrip().startswith("[[") and m.group(1) == name:
            at = len(out) if at is None else at
            j = i + 1
            while j < len(lines):  # to the next header, its own tables' ones apart:
                h = _HEADER.match(lines[j])  # [[lanes.custom.any]] is part of the lane
                if h and not h.group(1).startswith(name + "."):
                    break
                j += 1
            # what stands just above the next header (its comments, blank lines) is its
            k = j
            while k > i + 1 and (not lines[k - 1].strip() or _is_comment(lines[k - 1])):
                k -= 1
            out += lines[k:j]
            i = j
            continue
        out.append(lines[i])
        i += 1
    if tables:
        sect = None
        for n, line in enumerate(out):
            m = _HEADER.match(line)
            if m and not line.lstrip().startswith("#"):
                sect = m.group(1)
            elif sect == section and re.match(rf"^\s*{re.escape(key)}\s*=", line):
                out[n] = "#" + line.lstrip()
    block = []
    for t in tables:
        if key == "custom" or key.startswith(SET):  # a lane: its keys in a readable order
            block += [f"[[{name}]]"] + _lane_table(t)[1:] + [""]
        else:
            block += [f"[[{name}]]"] + [f"{toml_keys.key(k)} = {_toml(v)}"
                                     for k, v in t.items()] + [""]
    if at is None and key.startswith(SET) and block:
        # a new set: after the last set the file has (before whatever follows it, with
        # the comments above that), not at the far end of the file
        found = ((n, _HEADER.match(x)) for n, x in enumerate(out)
                 if not x.lstrip().startswith("#"))
        heads = [(n, m.group(1)) for n, m in found if m]
        last = max((i for i, (_n, h) in enumerate(heads) if h.startswith("lanes." + SET)),
                   default=None)
        if last is not None and last + 1 < len(heads):
            at = heads[last + 1][0]
            while at > 0 and (not out[at - 1].strip() or _is_comment(out[at - 1])):
                at -= 1
            block = block + [""]
    if at is None:
        while out and not out[-1].strip():
            out.pop()
        out += ([""] if out and block else []) + block
    else:
        out[at:at] = block
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out) + "\n"


def apply(text, changes, example_text=""):
    """Every change {(section, key): value or UNSET} put in the text."""
    from .config import DEFAULTS, file_place, internal_place, older_places
    for (named, key), value in changes.items():
        if named == "lanes" and key.startswith(SET):  # a set of lanes: its tables, whole
            text = set_tables(text, named, key, [] if value is UNSET else list(value))
            continue
        # where the file's layout keeps it; its line in an older place goes
        section, _k = file_place(named, key)
        for older in older_places(named, key):
            text = _drop(text, *older)
        if (section, key) in TABLES:
            text = set_tables(text, section, key, [] if value is UNSET else list(value))
        elif value is UNSET:
            inner = internal_place(section, key)
            text = unset(text, section, key, DEFAULTS.get(inner[0], {}).get(key))
        else:
            text = set_value(text, section, key, value, example_text)
    return text


# a change's key for a whole set of lanes: ("lanes", "sets.<name>") → [[lanes.sets.<name>]]
SET = "sets."


class SaveError(Exception):
    pass


def _others(table, changes):
    """The file's table without what the changes are about, wherever it stands."""
    from . import config
    table = copy.deepcopy(table)
    for named, key in changes:
        for section, k in ((named, key), config.file_place(named, key),
                           *config.older_places(named, key)):
            at = table.get(section)
            if named == "lanes" and key.startswith(SET):
                at, k = (at or {}).get("sets"), key[len(SET):]
            if isinstance(at, dict):
                at.pop(k, None)
    if table.get("lanes", {}).get("sets") == {}:
        del table["lanes"]["sets"]
    return {k: _comparable(v) for k, v in table.items() if v != {}}


def _comparable(v):
    """nan is nan here: as itself it is never equal, and no change could be saved."""
    if isinstance(v, dict):
        return {k: _comparable(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_comparable(x) for x in v]
    return "nan" if isinstance(v, float) and v != v else v  # noqa: PLR0124


def check(new_text, changes, old_text=None):
    """(config, warnings) of the new text; SaveError if it doesn't read, doesn't pass
    validate, or doesn't say what was asked — or (old_text, the file before) says
    anything else otherwise than it did."""
    from . import config
    try:
        user = tomllib.loads(new_text)
    except tomllib.TOMLDecodeError as e:
        raise SaveError(f"the file wouldn't read: {e}") from None
    for (named, key), value in changes.items():
        if named == "lanes" and key.startswith(SET):
            got = ((user.get("lanes") or {}).get("sets") or {}).get(key[len(SET):], [])
            if got != ([] if value is UNSET else list(value)):
                raise SaveError(f"lanes.{key}: the set reads back otherwise")
            continue
        section = config.file_place(named, key)[0]
        got = user.get(section, {}).get(key, UNSET)
        want = UNSET if value is UNSET else (list(value) if isinstance(value, tuple)
                                             else value)
        if (section, key) in TABLES:
            got = [] if got is UNSET else got
            want = [] if want is UNSET else want
        if got != want and not (value is UNSET and got is UNSET):
            raise SaveError(f"{section}.{key}: wrote {want!r}, reads back {got!r}")
    if old_text is not None:
        try:
            before = _others(tomllib.loads(old_text), changes)
        except tomllib.TOMLDecodeError:
            before = None  # broken before: nothing to compare with
        after = _others(user, changes)
        if before is not None and after != before:
            lost = sorted(k for k in {*before, *after} if before.get(k) != after.get(k))
            raise SaveError(f"other settings would change too ({', '.join(lost)}): "
                            "the file is left as it was")
    try:
        return config.validate(user)
    except config.ConfigError as e:
        raise SaveError(str(e)) from None


# the files backed up by this run: config.toml.bak keeps the file as it was before the
# run's first change — the settings window saves at every tick and every step of a
# number, and a .bak written each time held only the step before (25.10)
_backed_up = set()


def save(path, changes, example_text=None):
    """Put the changes into the file at path. Returns (config, warnings) of the new
    file; SaveError and the file untouched if the result isn't right. The file as it
    was before this run's first change stays in <file>.bak; a symlinked config (one
    kept with the dotfiles) is written through the link, the link stays."""
    from . import config
    path = os.path.realpath(os.fspath(path))
    try:
        with open(path, encoding="utf-8") as f:
            old = f.read()
    except FileNotFoundError:
        old = config.example_text(config.default_language())
    if example_text is None:
        example_text = config.example_text(config.language_of(old))
    new = apply(old, changes, example_text)
    result = check(new, changes, old)
    if new == old:
        return result
    _write(path, old, new)
    return result


def _read(path):
    from . import config
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return config.example_text(config.default_language())


def news(path):
    """The options of this version the file at path doesn't mention yet (by name,
    "section.key"): a new version brought them, the file was written before it."""
    from . import config, config_update
    text = _read(os.path.realpath(os.fspath(path)))
    return config_update.missing(text, config.example_text(config.language_of(text)))


def bring_up_to_date(path):
    """--update-config, for the windows, the page and the phone too (a tester, 01.12: no
    way to it without a terminal, and none at all on the phone): the options this version
    brought written into the file at path — each in its chapter, at its default, with its
    explanation; the explanations of the others refreshed, options of older versions
    renamed or dropped. The person's values and notes stay as they are: the file reads
    as the same config before and after, or nothing is written (SaveError). The file as
    it was goes to <file>.bak. → the report ({"added", "renamed", "refreshed",
    "dropped"}), or {} when the file was up to date."""
    from . import config, config_update
    path = os.path.realpath(os.fspath(path))
    old = _read(path)
    report = {}
    new = config_update.update(old, config.example_text(config.language_of(old)), report)
    if new == old:
        return {}
    same_settings(old, new, report)
    _write(path, old, new, always_backup=True)
    return report


def same_settings(old, new, report):
    """SaveError unless the file rewritten whole (config_update.update, rebuild) reads as
    the same config; report: what the rewriting said of itself."""
    from . import config
    try:
        before = config.validate(tomllib.loads(old))[0]
    except (tomllib.TOMLDecodeError, config.ConfigError) as e:
        raise SaveError(f"the file doesn't read as it is: {e}") from None
    after = check(new, {})[0]
    # an option of an older name is put under its new one, its value the new way: that
    # one may read otherwise (as --update-config always did); nothing else may
    for line in report.get("renamed") or ():
        name = line.split("→")[-1].strip()
        sec, _dot, key = name.partition(".")
        sec = config.internal_place(sec, key)[0]
        for cfg in (before, after):
            cfg.get(sec, {}).pop(key, None)
    if after != before:
        raise SaveError("the file would read otherwise after the update: left as it is")


def _write(path, old, new, always_backup=False):
    """new into the file at path in one step; the file as it was in <file>.bak (once a
    run for the settings' every tick; each time when always_backup)."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if os.path.exists(path) and (always_backup or path not in _backed_up):
        with open(path + ".bak", "w", encoding="utf-8") as f:
            f.write(old)
        _backed_up.add(path)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(new)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


__all__ = ["UNSET", "SaveError", "apply", "bring_up_to_date", "check", "is_set", "news",
           "save", "set_value", "toml_value", "unset"]
