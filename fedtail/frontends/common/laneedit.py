"""The lane editor, without a toolkit: the lanes as config.toml and the chosen set make
them (lanes.preset, lanes.enabled, [[lanes.custom]]), and the changes to them — the order,
shown or not, a lane's title, picture, sources and conditions — written back into the
file at once (core/config_edit.py) and taken by the running program (Core.lanes_saved).
common/lanesplace.py draws it as a place, so every interface has it.

    ed = Editor.load(view)                  # the lanes as the file has them now
    ed.move("bots", -1); ed.toggle("local")
    ed.put("pics", {"name": "pics", "any": [{"has": "image"}]})
    ed.save(view)                           # → the words to show ("Saved: …")

A condition is typed as one line, the keys with their words:

    author: me, followed; kind: post            (a comma: any of them)
    text: grúzia + tbilisi, georgia             (a "+": all of them in one group)
    text: "C++", "a, b"                         (a word with those signs: in quotes)

A set's lane changed here becomes one's own ([[lanes.custom]] of its name, in its
place); "Back to the set's" takes that away again.
"""

from __future__ import annotations

import copy
import re
import tomllib

from ...core import atoms, config, config_edit, custom, presets
from ...i18n import _, current_language
from . import settings

# the slots, not lanes: where the lists' and tag groups' lanes stand — moved, nothing more
NOT_RULES = custom.SLOTS
SOURCES = tuple(sorted(custom.FEEDS))
READS = ("through", "browse")
SORTS = ("arrival", "post_time", "replies", "likes", "boosts", "density")
FILTER_CONTEXTS = ("home", "public", "notifications", "thread", "account")
# the keys a condition's line may have, with the words each takes (None: anything)
KEYS = {k: (sorted(v) if v else None) for k, v in atoms._SET_KEYS.items()} | \
    {k: None for k in atoms._COUNT_KEYS} | \
    {"age": None, "age_of": ["post", "original"], "text": None,
     "text_in": sorted(atoms.TEXT_IN), "text_case": ["true", "false"],
     "text_regex": ["true", "false"], "apart": None, "until": None}
_BOOLS = {"text_case", "text_regex"}
_INTS = {"priority"}
_OWN_FIELDS = ("switch", "shown")  # a condition's fields of their own, not in its line
EVERYTHING = "*"  # the line of a condition that asks nothing (`{}`): every post


def cond_line(cond):
    """A condition (a table) as one line to type — without switch / shown (fields of
    their own)."""
    parts = []
    for k, v in cond.items():
        if k in _OWN_FIELDS:
            continue
        if k == "any" and isinstance(v, (list, tuple)):
            words = " ".join(f"[{cond_line(t)}]" for t in v if isinstance(t, dict))
        elif k == "text":
            groups = [[v]] if isinstance(v, str) else [[g] if isinstance(g, str) else g
                                                        for g in v]
            words = ", ".join(" + ".join(map(quoted, g)) for g in groups)
        elif isinstance(v, bool):
            words = "true" if v else "false"
        elif isinstance(v, (list, tuple)):
            words = ", ".join(map(quoted, v))
        else:
            words = quoted(v)
        parts.append(f"{k}: {words}")
    return "; ".join(parts) or EVERYTHING


def _word(key, fallback):
    got = _(key)
    return fallback if got == key else got


def key_words(key):
    """A condition's key in words ("author" → "The author"); the key itself if none."""
    return _word("lk_" + key, key)


def value_words(key, value):
    """One value of a key in words ("author", "followed" → "I follow"); a value the list
    hasn't ("@bob@x.org", ">10") as it is."""
    return _word(f"lv_{key}_{value}", str(value))


def cond_words(cond):
    """A condition in words, for a row: "The author: I follow, a bot · Kind: a reply"."""
    parts = []
    for k, v in (cond or {}).items():
        if k in _OWN_FIELDS:
            continue
        if k == "any" and isinstance(v, (list, tuple)):
            words = " | ".join(cond_words(t) for t in v if isinstance(t, dict))
        elif k == "text":
            words = cond_line({"text": v}).partition(": ")[2]
        elif isinstance(v, (list, tuple)):
            words = ", ".join(value_words(k, x) for x in v)
        else:
            words = value_words(k, "true" if v is True else "false" if v is False else v)
        parts.append(f"{key_words(k)}: {words}")
    return " · ".join(parts) or _("le_cond_every")


def part_words(cond, key):
    """What a condition asks of one key, as the values to tick: [str]."""
    v = (cond or {}).get(key)
    if v is None:
        return []
    if isinstance(v, bool):
        return ["true" if v else "false"]
    return [str(x) for x in v] if isinstance(v, (list, tuple)) else [str(v)]


def part_value(key, ticked, typed):
    """The ticked values and the typed words of one key → what the condition keeps under
    it (None: nothing — the key leaves the condition). ValueError with what is wrong."""
    if key == "text":
        got = parse_line("text: " + typed) if str(typed or "").strip() else {}
        return got.get("text") or None
    words = [str(w) for w in ticked or () if str(w).strip()]
    words += _words(str(typed or ""))
    words = list(dict.fromkeys(words))
    if not words:
        return None
    if key in _BOOLS:
        return words[0] in ("true", "yes", "1", "да")
    if key in _INTS:
        try:
            return int(words[0])
        except ValueError:
            raise ValueError(_("le_bad_part", part=f"{key}: {words[0]}")) from None
    return words[0] if len(words) == 1 else words


SINGLE = {"age_of", "text_case", "text_regex"}  # one value, chosen: not ticks


def parse_line(line):
    """A typed line → a condition (a table). ValueError with what is wrong."""
    out = {}
    if str(line or "").strip() == EVERYTHING:
        return out
    for part in [p.strip() for p in _split(str(line or ""), ";") if p.strip()]:
        key, sep, words = part.partition(":")
        key = key.strip()
        if not sep or not key:
            raise ValueError(_("le_bad_part", part=part))
        if key == "any":  # an inner OR: [a: x; b: y] [c: z]
            groups = _groups(words)
            if not groups:
                raise ValueError(_("le_bad_part", part=part))
            out[key] = [parse_line(g) for g in groups]
            continue
        if key not in KEYS and key not in _INTS:
            raise ValueError(_("le_bad_key", word=key, keys=", ".join(sorted(KEYS))))
        words = words.strip()
        if key == "text":
            out[key] = [_words(g, "+") for g in _split(words, ",", brackets=False)
                        if g.strip()]
        elif key in _BOOLS:
            out[key] = words.lower() in ("true", "yes", "1", "да")
        elif key in _INTS:
            try:
                out[key] = int(words)
            except ValueError:
                raise ValueError(_("le_bad_part", part=part)) from None
        else:
            items = _words(words)
            if not items:
                raise ValueError(_("le_bad_part", part=part))
            out[key] = items[0] if len(items) == 1 else items
    return out


# a word in quotes: the line's own signs inside it are only words ("" is a quote)
_QUOTED = re.compile(r'"(?:[^"]|"")+"(?=\s*(?:[,+;\]]|\Z))')
_SIGNS = re.compile(r'[,+;\[\]"]|^\s|\s\Z')


def quoted(word):
    """A word for a condition's line: in quotes when it has the line's own signs."""
    word = str(word)
    return '"' + word.replace('"', '""') + '"' if _SIGNS.search(word) else word


def _word_of(typed):
    """One typed word → what it says (its quotes gone); "" — nothing."""
    typed = typed.strip()
    return typed[1:-1].replace('""', '"') if _QUOTED.fullmatch(typed) else typed


def _pieces(line, keyed=True):
    """The line sign by sign, a word in quotes as one piece. Quotes open only where a word
    begins — after the key (keyed: the line has them), a comma, a "+", a bracket;
    elsewhere they are plain signs."""
    i, begins, part = 0, True, ""
    while i < len(line):
        m = _QUOTED.match(line, i) if begins else None
        piece = m.group() if m else line[i]
        i += len(piece)
        if piece in (";", "["):
            part = ""
        begins = not m and (piece in ",+;[" or begins and piece.isspace() or
                            keyed and piece == ":" and part.strip().isidentifier())
        if piece not in (";", "["):
            part += piece
        yield piece


def _split(line, sep, brackets=True):
    """`line` split at `sep` outside quotes and (brackets) outside […]."""
    out, depth, cur = [], 0, []
    for piece in _pieces(line, brackets):
        depth += (piece == "[") - (piece == "]") if brackets else 0
        if piece == sep and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(piece)
    out.append("".join(cur))
    return out


def _words(typed, sep=","):
    """Words with `sep` between them, each as it says; empty ones left out."""
    return [w for w in map(_word_of, _split(typed, sep, brackets=False)) if w.strip()]


def _groups(words):
    """"[a: x; b: y] [c: z]" → ["a: x; b: y", "c: z"]; None when the brackets don't pair."""
    out, depth, cur = [], 0, []
    for ch in _pieces(words.strip()):
        if ch == "[":
            depth += 1
            if depth == 1:
                cur = []
                continue
        elif ch == "]":
            depth -= 1
            if depth < 0:
                return None
            if depth == 0:
                out.append("".join(cur).strip())
                continue
        elif depth == 0:
            if ch.strip():
                return None
            continue
        cur.append(ch)
    return out if depth == 0 else None


def problems(table):
    """What the rule's parser says against a lane (a table): [] — it reads. A slot
    (lists, tags: `slot`) has nothing to parse."""
    if custom.slot_of(table) or custom._name(table) in custom.SLOTS:
        return []
    slot = table.get("slot") if isinstance(table, dict) else None
    if slot is not None:
        return [f"slot: {slot!r} — one of {', '.join(sorted(custom.SLOTS))}"]
    return list(atoms.Rule.parse({k: v for k, v in table.items() if k != "kind"}).warnings)


class Editor:
    """The lanes of one config.toml (text): their order, which are shown, each one's
    table, and which of them the file has as its own."""

    def __init__(self, text):
        self.text = text
        try:
            user = tomllib.loads(text) if text.strip() else {}
            cfg, _w = config.validate(user)
        except (tomllib.TOMLDecodeError, config.ConfigError):
            cfg = copy.deepcopy(config.DEFAULTS)
        self.cfg = cfg
        # the sets this file writes itself ([[lanes.sets.<name>]]), not the reference's
        try:
            wrote = (tomllib.loads(text).get("lanes") or {}).get("sets") or {}
        except tomllib.TOMLDecodeError:
            wrote = {}
        self.file_sets = [n for n in wrote if n != presets.EXTRA]
        self.preset = cfg["lanes"]["preset"]
        defs = custom.definitions(cfg)
        self.base = {custom._name(t): t for t in presets.lanes_of(self.preset, cfg)}
        self.base.update({custom._name(t): t for t in presets.extra(cfg)
                          if custom._name(t) not in self.base})
        self.tables = {n: copy.deepcopy(t) for n, t, _own in defs}
        self.own = [n for n, _t, own in defs if own]  # the file's, in its order
        shown = custom.shown_names(cfg)
        self.shown = set(shown)
        self.order = shown + [n for n in self.tables if n not in self.shown]
        self.enabled_set = bool(cfg["lanes"].get("enabled"))

    @classmethod
    def load(cls, view):
        return cls(settings.user_text(view))

    # ---- what a lane is ------------------------------------------------------------------
    def kind(self, name):
        """"rule", or the slot it is: "lists", "tags"."""
        if name in custom.SLOTS:
            return name
        return custom.slot_of(self.tables.get(name) or {}) or "rule"

    def is_own(self, name):
        return name in self.own

    def from_set(self, name):
        return name in self.base

    def changed(self, name):
        """A set's lane the file has a lane of its own for — other than the set's."""
        return self.from_set(name) and self.is_own(name) and not self._as_set(name)

    def _as_set(self, name):
        """Its table is the set's own, word for word (a copy written into the file)."""
        base = self.base.get(name)
        t = self.tables.get(name)
        if base is None or t is None:
            return False
        if custom.slot_of(t) and custom.slot_of(t) == custom.slot_of(base):
            return True  # a slot, written `kind = …` before 0.22 or `slot = …`
        if "switches" not in t:  # a copy of before 0.22: the switches came by themselves
            base = {k: v for k, v in base.items() if k != "switches"}
        return dict(t, name=name) == dict(base, name=name)

    def title(self, name):
        t = (self.tables.get(name) or {}).get("title")
        if isinstance(t, dict):
            return t.get(current_language()) or t.get("en") or next(iter(t.values()), "")
        if t:
            return str(t)
        if name in ("lists", "tags"):
            return presets.section_title(name) or name
        return presets.title(name)

    # ---- changes -------------------------------------------------------------------------
    def move(self, name, step):
        """One place up (-1) or down (+1) among the lanes shown."""
        shown = [n for n in self.order if n in self.shown]
        if name not in shown:
            return False
        i = shown.index(name)
        j = max(0, min(len(shown) - 1, i + step))
        if i == j:
            return False
        shown[i], shown[j] = shown[j], shown[i]
        self.order = shown + [n for n in self.order if n not in self.shown]
        self.enabled_set = True
        return True

    def toggle(self, name, on=None):
        on = (name not in self.shown) if on is None else bool(on)
        if on:
            self.shown.add(name)
            shown = [n for n in self.order if n in self.shown and n != name] + [name]
            self.order = shown + [n for n in self.order if n not in self.shown]
        else:
            self.shown.discard(name)
            self.order = [n for n in self.order if n in self.shown] + \
                [n for n in self.order if n not in self.shown]
        self.enabled_set = True
        return on

    def put(self, name, table):
        """A lane's new table: one's own from now on (a set's lane: its own of that name)."""
        table = dict(table, name=name)
        self.tables[name] = table
        if name not in self.own:
            self.own.append(name)
        if name not in self.order:
            self.order.append(name)
            self.shown.add(name)
            self.order = [n for n in self.order if n in self.shown] + \
                [n for n in self.order if n not in self.shown]

    def new(self, name):
        """A new lane of one's own: a word not taken; ValueError otherwise."""
        name = str(name or "").strip()
        if not name or not all(c.isalnum() or c in "_-" for c in name):
            raise ValueError(_("le_bad_name"))
        if name in self.tables or name in ("lists", "tags", "unsorted"):
            raise ValueError(_("le_name_taken", name=name))
        self.put(name, {"name": name, "any": [{"author": "me"}]})
        self.enabled_set = True
        return name

    def reset(self, name):
        """A set's lane back to the set's: one's own of its name goes."""
        if name in self.own:
            self.own.remove(name)
        if name in self.base:
            self.tables[name] = copy.deepcopy(self.base[name])

    def delete(self, name):
        """One's own lane gone (a set's lane is only hidden: the set has it)."""
        if self.from_set(name):
            self.reset(name)
            self.toggle(name, False)
            return
        if name in self.own:
            self.own.remove(name)
        self.tables.pop(name, None)
        self.shown.discard(name)
        self.order = [n for n in self.order if n != name]

    # ---- writing -------------------------------------------------------------------------
    def as_set(self, name):
        """{(section, key): value} that make the lanes shown now a set called `name`
        and choose it: the lanes in their order, each whole (a set's lane with one's own
        changes, one's own lanes), the lists' and the tags' places among them — and
        nothing over it: no [[lanes.custom]] but the hidden ones, no lanes.enabled.
        ValueError: a name that won't do."""
        name = str(name or "").strip().lower()
        if not name.replace("_", "").isalnum() or not name.isascii() or \
                name in presets.TABLES or name == presets.EXTRA:
            raise ValueError(_("le_set_name_bad"))
        if name in presets.shipped():  # fedtail's own stay as they come
            raise ValueError(_("le_set_name_taken", name=name))
        tables = []
        for n in self.order:
            if n not in self.shown:
                continue
            t = copy.deepcopy(self.tables.get(n) or {})
            tables.append({"name": n, "slot": n} if n in NOT_RULES and not t.get("any")
                          else dict(t, name=n))
        if not tables:
            raise ValueError(_("le_set_empty"))
        # one's own lanes hidden now aren't in the set: their rules stay here, hidden
        rest = [self.tables[n] for n in self.own if n in self.tables and n not in self.shown
                and not self._as_set(n)]
        return {("lanes", config_edit.SET + name): tables, ("lanes", "preset"): name,
                ("lanes", "custom"): rest, ("lanes", "enabled"): config_edit.UNSET,
                ("lanes", "hidden"): [custom._name(t) for t in rest] or config_edit.UNSET}

    def drop_set(self, name):
        """{(section, key): value} that take a set of the file's own away (the set at
        work: back to the default one)."""
        if name not in self.file_sets or name in presets.shipped():
            raise ValueError(name)
        out = {("lanes", config_edit.SET + name): config_edit.UNSET}
        if self.preset == name:
            out[("lanes", "preset")] = config_edit.UNSET
        return out

    def changes(self):
        """{(section, key): value} for config_edit.save."""
        # a set's lane copied into the file as it is isn't one's own: left to the set
        own = [self.tables[n] for n in self.own if n in self.tables and not self._as_set(n)]
        shown = [n for n in self.order if n in self.shown]
        # (one's own lane is shown even unnamed: hidden, it is named so)
        hidden = [n for n in (custom._name(t) for t in own) if n not in self.shown]
        out = {("lanes", "custom"): own, ("lanes", "hidden"): hidden or config_edit.UNSET}
        probe = copy.deepcopy(self.cfg)
        probe["lanes"]["enabled"] = []
        probe["lanes"]["hidden"] = hidden
        probe["lanes"]["custom"] = own
        default = custom.shown_names(probe)
        # the set's own order, untouched: lanes.enabled stays unset (the set may grow)
        out[("lanes", "enabled")] = config_edit.UNSET if shown == default and \
            not self.cfg["lanes"].get("enabled") else shown
        return out

    def save(self, view):
        """Into the file, and into the running program. → the words to say."""
        for n in self.own:
            bad = problems(self.tables[n])
            if bad:
                raise settings.SaveError(f"{n}: " + "; ".join(bad))
        cfg, warnings = config_edit.save(settings.config_file(view), self.changes())
        saved = getattr(view, "lanes_saved", None)
        if saved is not None:
            saved(cfg)
            notes = getattr(view, "lane_notes", None)
            warnings = list(warnings) + (notes() if notes is not None else [])
        return _("le_saved") + (" · " + "; ".join(warnings) if warnings else "")


__all__ = ["Editor", "KEYS", "cond_line", "cond_words", "key_words", "parse_line",
           "part_value", "part_words", "problems", "value_words"]
