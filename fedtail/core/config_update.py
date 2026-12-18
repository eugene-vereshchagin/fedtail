"""Keeping the user's config aware of every option.

The app never edits config.toml on its own (the settings window changes the lines the
person changes there, core/config_edit.py). Instead:

* on every start it writes config.example.ru.toml and config.example.en.toml next to
  it — the complete reference for this version, in Russian and in English, in
  chapters, every option set to its default with an explanation (those files are
  ours, not the user's); the one in the language of the user's file (see
  config.language_of) is what the steps below work from;
* it tells which options the user's file doesn't mention yet;
* `python3 -m fedtail --update-config` inserts those options, commented out with their
  explanations, into the right sections of the user's file (a .bak is kept); it also
  brings the explanations of the options already there up to date (new themes, new
  choices) and drops commented-out options this version no longer has. The user's
  values and their own notes stay as they are;
* `python3 -m fedtail --rebuild-config` writes the file anew from the reference, in
  its chapters, with the user's values put in (their own notes don't survive that;
  a .bak is kept).
"""

import difflib
import json
import re


class _Headers:
    """A section's header: `[ui]` (or `#[ui]`), and a sub-table of one — `[[lanes.custom]]`,
    `[lanes.x]`, never commented — as a section of its own, "lanes.custom": the keys under
    it are that table's, and a section's own options go before it, never after."""
    _plain = re.compile(r"^\s*#?\s*\[([A-Za-z0-9_]+)\]\s*$")
    _sub = re.compile(r"^\s*\[\[?([A-Za-z0-9_]+\.[A-Za-z0-9_.]+)\]\]?\s*(?:#.*)?$")

    def match(self, line):
        return self._plain.match(line) or self._sub.match(line)


_HEADER = _Headers()
_OPTION = re.compile(r"^\s*#?\s*([A-Za-z0-9_]+)\s*=")


def parse_example(text):
    """{section: [(key, [lines: comments + the option line])]} in file order."""
    out, section, pending = {}, None, []
    for line in text.splitlines():
        m = _HEADER.match(line)
        if m:
            section, pending = m.group(1), []
            out.setdefault(section, [])
            continue
        if section is None:
            continue
        m = _OPTION.match(line)
        if m and not line.lstrip().startswith("# "):  # "key = …" or "#key = …"
            out[section].append((m.group(1), pending + [line]))
            pending = []
        elif line.lstrip().startswith("#"):
            pending.append(line)
        else:
            pending = []
    return out


def mentioned(text):
    """{section: {keys}} the user's file mentions, commented out or not."""
    out, section = {}, None
    for line in text.splitlines():
        m = _HEADER.match(line)
        if m:
            section = m.group(1)
            out.setdefault(section, set())
            if "." in section:  # [[lanes.custom]]: [lanes] has its "custom"
                parent, key = section.split(".", 1)
                out.setdefault(parent, set()).add(key.split(".")[0])
            continue
        m = _OPTION.match(line)
        if m and section:
            out[section].add(m.group(1))
    return out


def _has(have, sec, key):
    """The file mentions sec.key — where the file keeps it, or in its place of 0.20 and
    before (config.FILE_LAYOUT)."""
    from .config import older_places
    if key in have.get(sec, set()):
        return True
    return any(key in have.get(old[0], set()) for old in older_places(sec, key))


# The sets of lanes and their words ([[lanes.sets.<set>]], [lanes.words.<lane>],
# [lanes.sections.<section>], [lanes.renamed]) are not options: tables read whole. What
# follows adds, refreshes and rebuilds options a line at a time — so the sets are cut out
# first and put back in one piece: the file's own when it has any, else the reference's.
_SETS = re.compile(r"^\s*\[\[?lanes\.(?:sets|words|sections|renamed|about|switches)"
                   r"(?:\.[A-Za-z0-9_.]+)?\]\]?")


def cut_sets(text):
    """(the text without the sets' tables, their lines): each such table with the
    comments above it."""
    lines = text.splitlines()
    heads = [i for i, x in enumerate(lines) if _HEADER.match(x)]
    starts = []
    for n, h in enumerate(heads):
        low = heads[n - 1] + 1 if n else 0
        start = h
        while start > low and (not lines[start - 1].strip() or _is_comment(lines[start - 1])):
            start -= 1
        starts.append(start)
    rest, sets = lines[:starts[0]] if starts else list(lines), []
    for n, h in enumerate(heads):
        part = lines[starts[n]:starts[n + 1] if n + 1 < len(heads) else len(lines)]
        (sets if _SETS.match(lines[h]) else rest).extend(part)
    while sets and not sets[-1].strip():
        sets.pop()
    while sets and not sets[0].strip():
        sets.pop(0)
    return "\n".join(rest) + ("\n" if text.endswith("\n") else ""), sets


def with_sets(text, sets):
    """The text with the sets' tables put in: after the chapter of the lanes ([lanes],
    [lists]) — before whatever section follows them — or at the end."""
    if not sets:
        return text
    lines = text.splitlines()
    plain = [(i, _HEADER.match(x).group(1)) for i, x in enumerate(lines)
             if _HEADER.match(x) and not x.lstrip().startswith("#")
             and "." not in _HEADER.match(x).group(1)]
    last = max((n for n, (_i, name) in enumerate(plain) if name in ("lanes", "lists")),
               default=None)
    at = len(lines)
    if last is not None and last + 1 < len(plain):
        at = plain[last + 1][0]
        while at > 0 and (not lines[at - 1].strip() or _is_comment(lines[at - 1])):
            at -= 1
    while at > 0 and not lines[at - 1].strip():
        at -= 1
    after = lines[at:]
    while after and not after[0].strip():
        after.pop(0)
    out = lines[:at] + ["", ""] + list(sets) + (["", ""] + after if after else [])
    return "\n".join(out).rstrip("\n") + "\n"


def missing(user_text, example_text):
    user_text, example_text = cut_sets(user_text)[0], cut_sets(example_text)[0]
    have = mentioned(user_text)
    return [f"{sec}.{key}" for sec, opts in parse_example(example_text).items()
            for key, _ in opts if not _has(have, sec, key)]


def _is_comment(line):
    t = line.strip()
    return t.startswith("#") and not _OPTION.match(line) and not _HEADER.match(line)


def _ours(block, fresh):
    """Is this comment block an older version of our explanation (and not the
    user's own note)? Then it may be replaced by the fresh one."""
    if not block or not fresh:
        return False
    a, b = "\n".join(block), "\n".join(fresh)
    return block[0][:24] == fresh[0][:24] or \
        difflib.SequenceMatcher(None, a, b).ratio() >= 0.6


# options of older versions under a new name: (section, old) → (new, {old value: new})
RENAMED = {
    ("ui", "button_icons"): ("icons", {"theme": "theme", "on": "additional", "off": "words"}),
    ("ui", "additional_icons"): ("icons", {"layout": "theme", "all": "additional",
                                           "none": "words"}),
}


def renamed(user_text, report=None):
    """Options set under an older name, set under the new one (their value put the new
    way); one already set under the new name wins and the old line goes."""
    lines, section, done = user_text.splitlines(), None, []
    have = mentioned(user_text)
    out = []
    for line in lines:
        m = _HEADER.match(line)
        if m and not line.lstrip().startswith("#"):
            section = m.group(1)
        m = _OPTION.match(line)
        if section and m and not line.lstrip().startswith("#") and \
                (section, m.group(1)) in RENAMED:
            new, values = RENAMED[(section, m.group(1))]
            done.append(f"{section}.{m.group(1)} → {section}.{new}")
            if new in have.get(section, set()):
                continue  # the new one is there already: it wins
            val = line.split("=", 1)[1].strip()
            plain = val.strip('"')
            val = f'"{values[plain]}"' if plain in values else val
            line = f"{new} = {val}"
        out.append(line)
    if report is not None:
        report["renamed"] = done
    return "\n".join(out) + ("\n" if user_text.endswith("\n") else "")


def moved(user_text, example_text="", report=None):
    """Options set in a table they stood in before (config.MOVED_TABLES) put where the
    file keeps them now, their explanation with them; one set in the new place already
    wins and the older line goes."""
    import tomllib

    from . import config_edit
    from .config import MOVED_TABLES, file_place
    docs = {sec: {key: block[:-1] for key, block in opts}
            for sec, opts in parse_example(example_text).items()}
    done = []
    for (inner, key), tables in MOVED_TABLES.items():
        new = file_place(inner, key)[0]
        for old in tables:
            lines = user_text.splitlines()
            found = config_edit._find(lines, old, key)  # noqa: SLF001 — the same module family
            if found is None or found[2]:
                continue  # not there, or only commented out (refresh drops it)
            first, last, _c = found
            try:
                value = tomllib.loads("\n".join(lines[first:last + 1]))[key]
            except (tomllib.TOMLDecodeError, KeyError):
                continue  # left as it is: still read where it stands
            start = first  # its explanation goes along — ours, not the person's note
            while start > 0 and _is_comment(lines[start - 1]):
                start -= 1
            if not _ours(lines[start:first], docs.get(new, {}).get(key)):
                start = first
            del lines[start:last + 1]
            user_text = "\n".join(lines) + ("\n" if user_text.endswith("\n") else "")
            here = config_edit._find(user_text.splitlines(), new, key)  # noqa: SLF001
            if here is None or here[2]:
                user_text = config_edit.set_value(user_text, new, key, value, example_text)
            done.append(f"{old}.{key} → {new}.{key}")
    if report is not None:
        report["moved"] = done
    return user_text


def refresh(user_text, example_text, report=None):
    """Explanations above options brought up to date; commented-out options this
    version doesn't know dropped (with their explanation). Values untouched."""
    example = parse_example(example_text)
    docs = {sec: {key: block[:-1] for key, block in opts} for sec, opts in example.items()}
    head_end = next((i for i, x in enumerate(example_text.splitlines()) if _HEADER.match(x)),
                    0)
    fresh_head = example_text.splitlines()[:head_end]
    lines = user_text.splitlines()
    out, section, refreshed, dropped = [], None, [], []
    first = next((i for i, x in enumerate(lines) if _HEADER.match(x)), len(lines))
    if lines[:first] != fresh_head and _ours([x for x in lines[:first] if x.strip()],
                                             [x for x in fresh_head if x.strip()]):
        out, start = list(fresh_head), first
    else:
        start = 0
    for line in lines[start:]:
        m = _HEADER.match(line)
        if m and not line.lstrip().startswith("#"):
            section = m.group(1)
            out.append(line)
            continue
        m = _OPTION.match(line)
        if section and m and not line.lstrip().startswith("# "):
            key = m.group(1)
            block_start = len(out)
            while block_start > 0 and _is_comment(out[block_start - 1]):
                block_start -= 1
            block = out[block_start:]
            from .config import DEFAULTS, file_place
            # an option in its place of 0.20 and before: the explanation it has now
            known = docs.get(file_place(section, key)[0], {})
            if key in known:
                fresh = known[key]
                if block != fresh and _ours(block, fresh):
                    out[block_start:] = fresh
                    refreshed.append(f"{section}.{key}")
            elif (section in docs or section in DEFAULTS) and line.lstrip().startswith("#"):
                # an option of an older version, never switched on: away with it
                del out[block_start:]  # with the explanation we wrote for it
                dropped.append(f"{section}.{key}")
                continue
        out.append(line)
    if report is not None:
        report["refreshed"], report["dropped"] = refreshed, dropped
    return "\n".join(out) + "\n"


def update(user_text, example_text, report=None):
    """User text with every missing option added (commented) to its section, the
    explanations refreshed and options of older versions dropped (see refresh). The sets
    of lanes: the file's own as they are; a file without them gets the reference's."""
    user_text, own = cut_sets(user_text)
    example_text, theirs = cut_sets(example_text)
    rep = {} if report is None else report
    if not own:
        rep["sets"] = True  # the sets of lanes written into the file
    else:
        own = renew_sets(own, theirs, rep)
    return with_sets(_update(user_text, example_text, rep), own or theirs)


def _set_blocks(lines):
    """The sets' lines (cut_sets) a table each: [(header, lines)], a table's comments
    above it with it; what stands before the first header goes with header None."""
    heads = [i for i, x in enumerate(lines) if _HEADER.match(x)]
    starts = []
    for n, h in enumerate(heads):
        low = heads[n - 1] + 1 if n else 0
        start = h
        while start > low and _is_comment(lines[start - 1]):
            start -= 1
        starts.append(start)
    out = [(None, lines[:starts[0]])] if starts and starts[0] else []
    for n, h in enumerate(heads):
        out.append((lines[h].strip(), lines[starts[n]:starts[n + 1] if n + 1 < len(heads)
                                            else len(lines)]))
    return out or [(None, list(lines))]


_SET_LANE = re.compile(r"^\[\[lanes\.sets\.([A-Za-z0-9_]+)\]\]")


def _lane_of(header, block):
    """(set, its lane's table) of a [[lanes.sets.<set>]] block, or None."""
    import tomllib
    m = _SET_LANE.match(header or "")
    if not m:
        return None
    try:
        got = tomllib.loads("\n".join(block))["lanes"]["sets"][m.group(1)]
    except (tomllib.TOMLDecodeError, KeyError, TypeError):
        return None
    return (m.group(1), got[0]) if isinstance(got, list) and len(got) == 1 else None


def renew_sets(own, theirs, report=None):
    """The file's sets with each lane an older version wrote and nobody changed
    (presets.renewed) put as the reference writes it now, its explanation too; the
    others as they are. report["renewed"]: ["<set>.<lane>"]."""
    from . import presets
    fresh = {}
    for header, block in _set_blocks(theirs):
        lane = _lane_of(header, block)
        if lane:
            fresh[(lane[0], lane[1].get("name"))] = block
    out, done = [], []
    for header, block in _set_blocks(own):
        lane = _lane_of(header, block)
        key = (lane[0], lane[1].get("name")) if lane else None
        if lane and key in fresh and presets.renewed(*lane) is not None:
            new = list(fresh[key])
            while new and not new[-1].strip():
                new.pop()
            blanks = 0
            while blanks < len(block) and not block[len(block) - 1 - blanks].strip():
                blanks += 1
            block = new + [""] * blanks
            done.append(f"{key[0]}.{key[1]}")
        out.extend(block)
    if done and report is not None:
        report["renewed"] = done
    return out


def _update(user_text, example_text, rep):
    user_text = renamed(user_text, rep)
    user_text = moved(user_text, example_text, rep)
    rep["added"] = missing(user_text, example_text)
    user_text = refresh(user_text, example_text, rep)
    have = mentioned(user_text)
    example = parse_example(example_text)
    lines = user_text.splitlines()

    # where each section of the user's file ends (insert point)
    ends, current = {}, None
    for i, line in enumerate(lines):
        m = _HEADER.match(line)
        if m:
            current = m.group(1)
        if current:
            ends[current] = i + 1
    # walk back over trailing blank lines and the comments under the last option — the
    # banner of the next chapter, say: those belong to what follows, additions go above
    for sec, end in ends.items():
        while end > 0 and (not lines[end - 1].strip() or _is_comment(lines[end - 1])):
            end -= 1
        ends[sec] = end

    inserts, appended = {}, []
    for sec, opts in example.items():
        add = [block for key, block in opts if not _has(have, sec, key)]
        if not add:
            continue
        # a blank line between options, as in the reference: one block, one option
        chunk = [line for block in add for line in [""] + block]
        if sec in ends:
            inserts.setdefault(ends[sec], []).extend(chunk)
        else:
            appended += ["", f"[{sec}]"] + chunk
    out = []
    for i, line in enumerate(lines):
        if i in inserts:
            out += inserts[i]
        out.append(line)
    if len(lines) in inserts:
        out += inserts[len(lines)]
    out += appended
    return "\n".join(_spaced(out)) + "\n"


def _spaced(lines):
    """A blank line between an option and whatever comes next (the explanation of the
    next option, a chapter banner, a section header), as in the reference — files of
    older versions had none."""
    out = []
    for line in lines:
        if out and line.strip() and (_is_comment(line) or _HEADER.match(line)):
            prev = out[-1]
            if prev.strip() and _OPTION.match(prev) and not prev.lstrip().startswith("# "):
                out.append("")
        out.append(line)
    return out


def _toml(value):
    """One value written back as TOML (what tomllib gave us: bool, number, text,
    list, table)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ", ".join(_toml(x) for x in value) + "]"
    if isinstance(value, dict):
        if not value:
            return "{}"
        return "{ " + ", ".join(f"{k} = {_toml(v)}" for k, v in value.items()) + " }"
    return json.dumps(str(value), ensure_ascii=False)


def _language(example_text):
    from .config import language_of
    return language_of(example_text)


def _tables(value):
    """An array of tables ([[lanes.custom]]): a non-empty list of dicts."""
    return isinstance(value, list) and bool(value) and all(isinstance(x, dict) for x in value)


def rebuild(user_text, example_text, report=None):
    """The reference file, chapter by chapter, with every value the user set put in
    its place. Options this version doesn't know are kept at the end of their
    section with a note. The user's own comments are not carried over — but the sets of
    lanes are the file's own as they are (the reference's, when it has none)."""
    user_text, own = cut_sets(user_text)
    example_text, theirs = cut_sets(example_text)
    return with_sets(_rebuild(user_text, example_text, report), own or theirs)


def _rebuild(user_text, example_text, report=None):
    import tomllib

    from .config import from_file, to_file
    user_text = renamed(user_text, report)
    # a file of 0.20 and before: its options into the tables the file has now
    inner, _older, _unknown = from_file(tomllib.loads(user_text))
    user = to_file(inner)
    out, section, ends, kept, tables = [], None, {}, [], []
    for line in example_text.splitlines():
        m = _HEADER.match(line)
        if m and not line.lstrip().startswith("#"):
            section = m.group(1)
            out.append(line)
            ends[section] = len(out)
            continue
        m = _OPTION.match(line)
        if section and m and not line.lstrip().startswith("#"):
            key = m.group(1)
            mine = user.get(section, {})
            if isinstance(mine, dict) and key in mine and _tables(mine[key]):
                # [[lanes.custom]] and alike: as tables of their own at the end, readable
                line = f"#{key} = []  # → [[{section}.{key}]]"
                tables.append((f"{section}.{key}", mine[key]))
                kept.append(f"{section}.{key}")
            elif isinstance(mine, dict) and key in mine:
                line = f"{key} = {_toml(mine[key])}"
                kept.append(f"{section}.{key}")
            out.append(line)
            ends[section] = len(out)
            continue
        out.append(line)
    known = parse_example(example_text)
    extra, inserts = [], {}
    for sec, values in user.items():
        if not isinstance(values, dict):
            continue
        names = {k for k, _ in known.get(sec, [])}
        rest = [(k, v) for k, v in values.items() if k not in names]
        if not rest:
            continue
        note = "# не из этой версии — оставлено как было:" \
            if _language(example_text) == "ru" else "# not of this version — kept as it was:"
        lines = [note] + \
            [f"{k} = {_toml(v)}" for k, v in rest]
        extra += [f"{sec}.{k}" for k, _ in rest]
        if sec in ends:
            inserts[ends[sec]] = lines
        else:
            out += ["", f"[{sec}]"] + lines
    for at in sorted(inserts, reverse=True):
        out[at:at] = inserts[at]
    for name, items in tables:
        for item in items:
            out += ["", f"[[{name}]]"] + [f"{k} = {_toml(v)}" for k, v in item.items()]
    if report is not None:
        report["kept"], report["extra"] = kept, extra
    return "\n".join(out) + "\n"


_LANE_KEYS = ("name", "title", "icon", "group", "kind", "source", "sort", "read", "mode", "window",
              "filter_context", "any", "none")


def _lane_table(table):
    """One lane as a [[lanes.custom]] block: its keys in a readable order, a list of
    conditions one per line."""
    keys = [k for k in _LANE_KEYS if k in table] + [k for k in table if k not in _LANE_KEYS]
    out = ["[[lanes.custom]]"]
    for k in keys:
        v = table[k]
        if k in ("any", "none") and isinstance(v, list) and len(v) > 1:
            out += [f"{k} = ["] + [f"  {_toml(x)}," for x in v] + ["]"]
        else:
            out.append(f"{k} = {_toml(v)}")
    return out


def lanes_to_config(user_text, report=None):
    """The chosen set's lanes (lanes.preset) written into the config as [[lanes.custom]] —
    every lane there to read and change; the ones the config has its own of are left as
    they are. `custom = []`, if set, is commented out (TOML won't have both)."""
    import tomllib

    from . import config, presets
    from .lanes import canonical
    user = tomllib.loads(user_text)
    cfg, _w = config.validate(user)
    preset = cfg["lanes"]["preset"]
    mine = {canonical(str(x.get("name"))) for x in cfg["lanes"]["custom"]
            if isinstance(x, dict) and x.get("name")}
    from .custom import shown_names
    shown = set(shown_names(cfg))  # what lanes.enabled hides stays the set's (and hidden)
    todo = [x for x in presets.lanes_of(preset, cfg) if x.get("name") not in mine
            and x.get("name") in shown]
    if report is not None:
        report["written"] = [x["name"] for x in todo]
        report["preset"] = preset
    if not todo:
        return user_text
    lines = user_text.rstrip("\n").split("\n")
    section = None
    for i, line in enumerate(lines):
        m = _HEADER.match(line)
        if m and not line.lstrip().startswith("#"):
            section = m.group(1)
        elif section == "lanes" and re.match(r"^custom\s*=\s*\[\s*\]\s*$", line):
            lines[i] = "#custom = []  # → [[lanes.custom]] below"
    ru = config.language_of(user_text) == "ru"
    head = (f"# ── Ленты набора «{preset}», выписанные сюда (fedtail --lanes-to-config) ──"
            if ru else
            f"# ── The lanes of the set \"{preset}\", written out here "
            f"(fedtail --lanes-to-config) ──")
    note = ("# Каждая встаёт на место ленты набора с тем же именем: меняй что нужно, лишнее —"
            "\n# удали (тогда снова работает лента набора), порядок — lanes.enabled."
            if ru else
            "# Each takes the place of the set's lane of its name: change what you need, delete"
            "\n# what you don't (the set's lane is back then), the order — lanes.enabled.")
    out = lines + ["", "", head, note]
    for x in todo:
        out += [""] + _lane_table(x)
    return "\n".join(out) + "\n"
