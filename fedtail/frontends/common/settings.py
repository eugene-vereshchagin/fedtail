"""The settings window, without a toolkit: what it shows and what saving does. Qt and
GTK draw it as a window (chapters on the left, options on the right), the web page and
the terminal as a place (common/places.py, "settings").

Two levels. "Main" is the ready sets (the lanes as in another client, a look) and the
options BASIC names, chapter by chapter; "Advanced" is everything else: the own sets of lanes,
the detailed choice of what is on the screen, and every other option in its chapter. The
search looks through both and marks what is advanced.

The config file stays the one place the settings live. Everything here is read from it
and from the reference next to it (config.example.<lang>.toml: the chapters, the
explanations, what each choice means); saving writes the changed lines back into it
(core/config_edit.py) and nowhere else. Most options are read once, at start: the
window says so and offers to restart.

    chapters = settings.model(view)            # [Chapter(title, [Option…])], every option
    shown = settings.levels(chapters, "main")  # or "advanced": what one level draws
    o = shown[0].options[0]                    # o.section, o.key, o.kind, o.value…
    settings.save(view, {("ui", "theme"): "paper"})
    settings.save(view, {("ui", "theme"): settings.UNSET})   # the default again
"""

from __future__ import annotations

import dataclasses
import re
import tomllib
from dataclasses import dataclass, field

from ...core import config
from ...core.config_edit import UNSET, SaveError, is_set
from ...i18n import _

# list options whose items come from a known set: shown as ticks, not a line to type
_LANE_LISTS = set(config.LANE_LISTS)
_ITEMS = {("activity", "types"): config.ACTIVITY_TYPES, ("subs", "auto"): config.SUBS_AUTO,
          ("ui", "post_buttons"): config.POST_WORDS,
          ("ui", "post_parts"): config.POST_PARTS,
          ("ui", "sidebar_parts"): config.SIDEBAR_PARTS,
          ("ui", "lane_tools"): config.LANE_TOOLS,
          ("ui", "thread_tools"): config.THREAD_TOOLS,
          ("ui", "profile_tools"): config.PROFILE_TOOLS,
          ("post", "editor_parts"): config.EDITOR_PARTS}
_LANE_CHOICE = {("ui", "start_lane")}
# what is drawn on the screen, gathered in one place: a chapter of its own, after
# "Appearance", whichever chapter of the file each key is in (the author, 08.12: "one page of
# what can be hidden"); the file keeps them where they are. As the program names them,
# in reading order: a post, a lane and the window, the editor, the terminal, the phone
SHOWN = (
    ("ui", "post_buttons"), ("ui", "bookmark_button"), ("ui", "post_counts"),
    ("ui", "post_parts"), ("ui", "visibility_mark"), ("ui", "hover_tools"),
    ("ui", "far_mark"), ("feed", "older_ahead"),
    ("ui", "lane_tools"), ("ui", "sidebar_parts"), ("ui", "sidebar_groups"),
    ("ui", "sidebar_footer"), ("ui", "status_bar"), ("ui", "tab_bar"), ("ui", "tab_close"),
    ("ui", "command_line"), ("ui", "thread_tools"), ("ui", "profile_tools"),
    ("ui", "poll_state"), ("ui", "fresh_counts"), ("ui", "dm_newcomer"), ("ui", "explain_empty"),
    ("post", "editor_parts"), ("post", "char_counter"), ("post", "format_bar"),
    ("post", "picture_edit_button"),
    ("tui", "key_hints"), ("tv", "shadows"), ("tv", "desk"), ("tv", "frames"),
    ("phone", "lane_strip"), ("phone", "thread_reply_bar"),
)
# arrays of tables ([[lanes.custom]], [[lanes.tag_groups]]): no line to type them in — a
# list's field would show them as text and write them back broken; the file is their place
TABLES = {("lanes", "custom"), ("lanes", "tag_groups")}

# The main level: the options (as the file names them: table, key) most people want. Every
# other option is advanced. The sets of lanes (lanes.preset) and the looks are the "Presets"
# block above them, not options of a chapter.
BASIC = (
    ("appearance", "language"), ("appearance", "theme"), ("appearance", "font_size"),
    ("appearance", "line_spacing"), ("appearance", "font"), ("appearance", "max_width"),
    ("appearance", "accessibility"), ("appearance", "custom_emoji"),
    ("window", "frontend"), ("window", "layout"), ("window", "start_lane"),
    ("window", "tray"), ("window", "close_to_tray"),
    ("reading", "order"), ("reading", "start_at"), ("reading", "on_new"),
    ("reading", "mark_read"), ("reading", "replied_is_read"),
    ("card", "show_reply_context"), ("card", "sensitive_media"), ("card", "expand_cw"),
    ("card", "link_cards"), ("card", "quotes"), ("card", "translate"), ("card", "arts_mode"),
    ("card", "links_in_app"),
    ("threads", "thread_layout"), ("threads", "open_at"), ("threads", "highlight_new"),
    ("threads", "auto"),
    ("people", "remote_profiles"),
    ("media", "image_height"), ("media", "alt_text"), ("media", "gifv"), ("media", "save_dir"),
    ("post", "default_visibility"), ("post", "reply_never_wider"), ("post", "reply_mentions"),
    ("post", "language"),
    ("post", "spellcheck"), ("post", "markdown"), ("post", "alt_reminder"),
    ("post", "resize_images"), ("post", "quote_policy"), ("post", "drafts_autosave"),
    ("notify", "enabled"), ("notify", "lanes"), ("notify", "privacy"),
    ("notify", "when_focused"),
    ("sound", "enabled"), ("sound", "lanes"), ("sound", "scheme"), ("sound", "volume"),
    ("activity", "types"),
    ("accounts", "merge"), ("accounts", "account_colors"),
    ("sync", "url"), ("sync", "webdav"), ("sync", "device_name"),
    ("server", "interval_seconds"), ("server", "stream"), ("server", "proxy"),
    ("updates", "check"), ("backup", "days"), ("backup", "dir"),
    # what my server has beyond Mastodon: what is seen on every post and in the editor
    ("servers", "dislike_button"), ("servers", "post_title"), ("servers", "circles"),
    ("servers", "antennas"),
    ("storage", "max_mb"),
    ("tui", "theme"), ("tui", "mouse"), ("tui", "pictures"), ("tv", "theme"),
    ("web", "host"), ("web", "port"), ("web", "open_browser"),
    ("phone", "layout"), ("phone", "push"),
    ("lists", "enabled"),
)
# the set of lanes chosen in the Presets block (an option of its own kind, see presets_of)
PRESET = ("lanes", "preset")
# the tables whose advanced options make the chapter "Own lane sets": the lanes' rules
OWN_SETS = ("lanes", "lists")


def _pair(section, key):
    """(the program's section, key) of an option named as the file names it."""
    return config.internal_place(section, key)[0], key


def basic_pairs():
    """BASIC as the program names the options: {(section, key)}."""
    return {_pair(s, k) for s, k in BASIC}


@dataclass
class Option:
    """One option. kind: "bool", "int", "text", "choice" (choices: [(value, words)]),
    "checks" (a list of choices: value is a list), "list" (a list typed as a line)."""
    section: str
    key: str
    kind: str
    value: object
    default: object
    title: str = ""
    about: str = ""                  # the explanation, without the lines about choices
    choices: list = field(default_factory=list)
    minimum: int | None = None
    in_file: bool = False            # set in the file (not left to the default)
    group: str = ""                  # the sub-heading of the reference it is under
    advanced: bool = False           # not in BASIC: shown at the advanced level only
    origin: str = ""                 # for a switch of SHOWN: the chapter it comes from

    @property
    def changed(self):
        """Set in the file to something other than the default."""
        return self.in_file and self.value != self.default

    @property
    def name(self):
        return f"{self.section}.{self.key}"

    def words_of(self, value):
        return next((w for v, w in self.choices if v == value), str(value))

    def matches(self, query):
        q = query.strip().lower()
        return not q or any(q in s.lower() for s in (self.name, self.title, self.about))

    def parse(self, text):
        """What a typed line means for this option: a value, or ValueError."""
        if self.kind == "int":
            try:
                v = int(str(text).strip())
            except ValueError:
                raise ValueError(_("settings_need_number")) from None
            if self.minimum is not None and v < self.minimum:
                raise ValueError(_("settings_at_least", n=self.minimum))
            return v
        if self.kind in ("list", "checks"):
            if isinstance(text, (list, tuple)):
                return list(text)
            return [x.strip().strip('"') for x in str(text).split(",") if x.strip()]
        if self.kind == "bool":
            if isinstance(text, bool):
                return text
            return str(text).strip().lower() in ("1", "true", "on", "yes", "да")
        return str(text)

    def shown(self, value=None):
        """The value as a line: what a field to type in starts with."""
        value = self.value if value is None else value
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, list):
            return ", ".join(str(x) for x in value) or "—"
        return str(value) if value != "" else '""'

    def line(self):
        """The value as a field to type in holds it (a list: items with commas)."""
        if isinstance(self.value, list):
            return ", ".join(str(x) for x in self.value)
        return str(self.value)

    def default_shown(self):
        return self.shown(self.default)


@dataclass
class Chapter:
    number: int
    title: str
    sections: list = field(default_factory=list)
    options: list = field(default_factory=list)

    @property
    def key(self):
        return self.sections[0] if self.sections else str(self.number)

    @property
    def label(self):
        """"5. Card" as the file's banner numbers it."""
        return f"{self.number}. {self.title}" if self.number else self.title


_BANNER = re.compile(r"^#\s+(\d+)\.\s+(.+?)\s*$")
_RULE = re.compile(r"^#\s*══")
_SUB = re.compile(r"^#\s*──\s*(.+?)\s*─+\s*$")
_HEAD = re.compile(r"^\[([A-Za-z0-9_]+)\]\s*$")
_OPT = re.compile(r"^#?\s*([A-Za-z0-9_]+)\s*=")
_CHOICE = re.compile(r'^\s{0,6}((?:"[^"]*",?\s*)+)—\s*(.*)$')


def _doc(lines):
    """The comment lines as text: "# " off, ordinary lines run together into
    paragraphs, indented ones (lists, examples) kept as they are."""
    out = []
    for raw in lines:
        t = raw.lstrip()
        t = t[1:] if t.startswith("#") else t
        t = t[1:] if t.startswith(" ") else t
        if out and t and not t[0].isspace() and out[-1] and \
                not out[-1].endswith((":", ".")) and not t.startswith(("-", "*", '"')):
            out[-1] += " " + t
        else:
            out.append(t)
    return "\n".join(out).strip()


def _choices_in(lines):
    """[(value, words)] the explanation gives for the choices (`"value" — words`, or
    several values sharing the words), and the explanation without those lines."""
    found, rest, words = [], [], None
    for raw in lines:
        t = raw.lstrip()[1:] if raw.lstrip().startswith("#") else raw
        m = _CHOICE.match(t)
        if m:
            words = [m.group(2).strip()]
            found += [(v, words) for v in re.findall(r'"([^"]*)"', m.group(1))]
            continue
        if words is not None and t.startswith("     ") and t.strip():
            words[0] += " " + t.strip()  # the choice's words go on
            continue
        words = None
        rest.append(raw)
    return [(v, w[0].rstrip(";.").strip()) for v, w in found], rest


_IF = re.compile(r'^(При|With|If|When)\s+[\w.]+\s*=\s*"[^"]*"\s*(—|:|,)\s*', re.I)


def _title(about, key):
    """A short name for the option: the first words of its explanation."""
    first = _IF.sub("", about.split("\n", 1)[0]).strip()
    cuts = [i for i in (first.find(s) for s in (" — ", ": ", ". ", " (", "; ")) if i > 0]
    if first.endswith((":", ".")):
        cuts.append(len(first) - 1)
    if cuts:
        first = first[:min(cuts)]
    if len(first) > 48 and ", " in first[12:]:
        first = first[:12 + first[12:].index(", ")]
    if len(first) > 64:
        first = first[:60].rsplit(" ", 1)[0] + "…"
    first = first.strip().rstrip(".:,")
    if not first:
        return key.replace("_", " ")
    return first[0].upper() + first[1:]


def reference(lang):
    """[(chapter number, title, section, group, key, comment lines)] in file order."""
    out, chapter, title, section, group, pending = [], 0, "", None, "", []
    # (the sets of lanes are tables, not options: the lane editor is their window)
    from ...core.config_update import cut_sets
    lines = cut_sets(config.example_text(lang))[0].splitlines()
    for i, line in enumerate(lines):
        m = _BANNER.match(line)
        if m and i > 0 and _RULE.match(lines[i - 1]):
            chapter, title, pending = int(m.group(1)), m.group(2), []
            continue
        if _RULE.match(line):
            pending = []
            continue
        m = _HEAD.match(line)
        if m:
            section, group, pending = m.group(1), "", []
            continue
        if section is None:
            continue
        m = _SUB.match(line)
        if m:
            group, pending = m.group(1), []
            continue
        m = _OPT.match(line)
        if m and not line.startswith("# "):
            out.append((chapter, title, section, group, m.group(1), pending))
            pending = []
        elif line.startswith("#"):
            pending.append(line)
        else:
            pending = []
    return out


def _lane_words(view):
    """A lane's name in words: the view's (a lane's own title, a list's, a lane of
    tags'), else the sets' word for the name (the config's [lanes.sets]), else the name itself."""
    from ...core import presets
    title = getattr(view, "lane_title", None)

    def words(name):
        if name == config.MARKED:
            return _("lanes_marked")
        try:
            got = title(name) if title else None
        except Exception:  # noqa: BLE001 — a name the core doesn't know: as it is
            got = None
        return got or presets.title(name)
    return words


def _theme_names():
    from .. import themefile
    try:
        return list(themefile.available())
    except Exception:  # noqa: BLE001
        return []


def config_file(view):
    """The file the settings live in: the profile's config.toml (-c's file, if given);
    with every account in one window, the main profile's."""
    core = getattr(view, "_core", view)
    core = getattr(core, "primary", core)
    paths = getattr(core, "paths", None) or view.paths
    return paths.config_file


def user_text(view):
    path = config_file(view)
    try:
        return path.read_text("utf-8")
    except FileNotFoundError:
        return ""


def model(view, lang=None, text=None):
    """[Chapter] of every option the reference has, with the values of the file."""
    from ...i18n import current_language as current
    text = user_text(view) if text is None else text
    lang = lang or (current() if current() in config.EXAMPLE_LANGS else "en")
    try:
        cfg, _w = config.validate(tomllib.loads(text))
    except (tomllib.TOMLDecodeError, config.ConfigError):
        cfg = config.DEFAULTS  # a broken file: the window still shows the defaults
    lane = _lane_words(view)
    basic = basic_pairs()
    chapters = {}
    for number, title, table, group, key, lines in reference(lang):
        # named as the file names it (window.layout); the program keeps it in its own
        # section (ui.layout): the value, the default and what it may be come from there
        section = config.internal_place(table, key)[0]
        if section not in config.DEFAULTS or key not in config.DEFAULTS[section] or \
                (section, key) in TABLES:
            continue
        default = config.DEFAULTS[section][key]
        value = cfg.get(section, {}).get(key, default)
        listed, rest = _choices_in(lines)
        about = _doc(rest)
        o = Option(table, key, "text", value, default, title=_title(about, key),
                   about=about, in_file=is_set(text, table, key), group=group,
                   minimum=config.MINIMUM.get((section, key)),
                   advanced=(section, key) not in basic)
        known = config.CHOICES.get((section, key))
        if (section, key) == ("lanes", "preset"):  # the sets this config has
            from ...core import presets
            known = set(presets.names(cfg))
        if isinstance(default, bool):
            o.kind = "bool"
        elif isinstance(default, int):
            o.kind = "int"
        elif isinstance(default, list):
            items = None
            if (section, key) in _LANE_LISTS:  # the sets' lanes and the ones shown now —
                # one's own and the lanes of tags too (a list goes by its title, as it was)
                items = sorted(config.LANE_NAMES | {
                    x.name for x in (getattr(view, "lanes", None) or ())
                    if not str(x.name).startswith("list:")})
                if (section, key) in config.MARK_OF:  # "the lanes whose rules say so"
                    items.insert(0, config.MARKED)
            elif (section, key) in _ITEMS:
                items = sorted(_ITEMS[(section, key)])
            if items is not None:
                o.kind = "checks"
                words = dict(listed)
                o.choices = [(v, words.get(v) or (lane(v) if (section, key) in _LANE_LISTS
                                                  else v)) for v in items]
                o.choices += [(v, v) for v in value if v not in items]  # lists, tags…
            else:
                o.kind = "list"
        elif known or (section, key) in _LANE_CHOICE or (section, key) == ("ui", "theme"):
            o.kind = "choice"
            words = dict(listed)
            if (section, key) == ("ui", "theme"):
                values = _theme_names()
            elif (section, key) in _LANE_CHOICE:
                values = sorted(config.LANE_NAMES)
            else:
                # in the reference's order where it gives one, then the rest
                values = [v for v, _w in listed if v in known] + \
                    sorted(v for v in known if v not in words)
            for v in [*values, value, default]:
                if v not in [c for c, _w in o.choices]:
                    o.choices.append((v, words.get(v) or (lane(v) if (section, key)
                                                          in _LANE_CHOICE else v)))
        if (section, key) == PRESET:
            o.advanced = False
            o.title = _("settings_lanes_as")
            from ...core import presets
            # each set by the words the config has of it ([lanes.about]), as the editor says them
            o.choices = [(n, presets.about(n, cfg) or n) for n in presets.names(cfg)]
            if value not in dict(o.choices):
                o.choices.append((value, value))
        ch = chapters.get(number)
        if ch is None:
            ch = chapters[number] = Chapter(number, title)
        if table not in ch.sections:
            ch.sections.append(table)
            if len(ch.sections) > 1 and not group:
                o.group = f"[{table}]"
        ch.options.append(o)
    return _gather_shown([chapters[n] for n in sorted(chapters)])


def _gather_shown(chapters):
    """SHOWN's options taken out of their chapters to the end of "Appearance", each under
    "What is on the screen · <the chapter it came from>": every switch of what is drawn on
    one page, and the window's chapters stay the file's, numbered as its banners."""
    home = next((c for c in chapters if "appearance" in c.sections), None)
    if home is None:
        return chapters
    found = {}
    for ch in chapters:
        if ch is home:
            continue
        keep = []
        for o in ch.options:
            pair = (config.internal_place(o.section, o.key)[0], o.key)
            if pair in SHOWN and pair not in found:
                o.group = f"{_('settings_shown')} · {ch.title}"
                o.origin = ch.title
                found[pair] = o
            else:
                keep.append(o)
        ch.options = keep
    home.options += [found[p] for p in SHOWN if p in found]
    return [c for c in chapters if c.options]


def preset(chapters):
    """The option of the set of lanes (lanes.preset) — the "Lanes as in:" of the Presets block."""
    return option(chapters, "lanes.preset")


def levels(chapters, level="all"):
    """The chapters one level draws, from model()'s: "main" — the Presets block (the set of
    lanes: a chapter of its own, first) and the chapters with their BASIC options only;
    "advanced" — "What is on the screen" (gathered from many chapters: unnumbered, as
    Presets), "1. Own lane sets" (chapter 1's advanced part: the numbers go on without a
    gap), then every chapter with the options BASIC leaves out; "all" — as they are."""
    if level == "all":
        return chapters
    own = [o for ch in chapters for o in ch.options if o.advanced and o.section in OWN_SETS
           and (o.section, o.key) != PRESET]
    on_screen = [o for ch in chapters for o in ch.options if o.origin]
    moved = {id(o) for o in own + on_screen}
    out = []
    if level == "main":
        p = preset(chapters)
        if p is not None:
            out.append(Chapter(0, _("settings_presets"), ["presets"], [p]))
        for ch in chapters:
            keep = [o for o in ch.options if not o.advanced and o is not p]
            if keep:
                out.append(Chapter(ch.number, ch.title, ch.sections, keep))
        return out
    if on_screen:
        shown = [dataclasses.replace(o, group=o.origin) for o in on_screen]
        out.append(Chapter(0, _("settings_shown"), ["shown"], shown))
    if own:  # the Presets' other half too: a level switched there comes here
        first = next((c.number for c in chapters if c.number and set(c.sections) & set(
            OWN_SETS)), 0)
        out.append(Chapter(first, _("settings_own_sets"), ["lane_sets", "presets"], own))
    for ch in chapters:
        keep = [o for o in ch.options
                if o.advanced and id(o) not in moved and (o.section, o.key) != PRESET]
        if keep:
            out.append(Chapter(ch.number, ch.title, ch.sections, keep))
    return out


def where(chapters, key):
    """(level, the chapter's key) that `key` names — a chapter's key, else a table's name of
    one — looked for at "main" first; ("main", "") when there is none."""
    for exact in (True, False):
        for level in ("main", "advanced"):
            for ch in levels(chapters, level):
                if ch.key == key or (not exact and key in ch.sections):
                    return level, ch.key
    return "main", ""


def level_of(chapters, key):
    """The level a chapter (its key, or a table's name) is drawn at: "main" or "advanced"."""
    return where(chapters, key)[0]


def chapter_key(chapters, key, level):
    """The key of the chapter at `level` that `key` names (as the same chapter of the other
    level: "5. The post card" is one at both); "" — it has none there."""
    return next((c.key for c in levels(chapters, level)
                 if c.key == key or key in c.sections), "")


def opens_advanced(cfg):
    """ui.settings_advanced: the level a settings window opens at."""
    return bool(((cfg or {}).get("ui") or {}).get("settings_advanced", False))


def level_names():
    """[(level, words)]: the switch at the top of every settings window."""
    return [("main", _("settings_level_main")), ("advanced", _("settings_level_advanced"))]


def found(chapters, query):
    """[(label, [options matching])] in both levels: the Presets block, the main chapters,
    then the advanced ones under "Advanced · <chapter>" — each option once, where it is drawn."""
    out = []
    for level in ("main", "advanced"):
        mark = "" if level == "main" else _("settings_advanced_mark") + " · "
        for ch in levels(chapters, level):
            hits = [o for o in ch.options if o.matches(query)]
            if hits:
                out.append((mark + ch.label, hits))
    return out


def find(chapters, query):
    """[(chapter, [options matching])] with at least one match."""
    out = []
    for ch in chapters:
        hits = [o for o in ch.options if o.matches(query)]
        if hits:
            out.append((ch, hits))
    return out


def option(chapters, name):
    return next((o for ch in chapters for o in ch.options if o.name == name), None)


def save(view, changes):
    """Write the changes {(section, key): value or UNSET} into the file. Returns the
    words to show ("Saved in …: restart for it to take effect"); SaveError (its words
    are for the person) if the file would come out wrong — it stays as it was then."""
    from ...core import config_edit
    if not changes:
        return ""
    path = config_file(view)
    _cfg, warnings = config_edit.save(path, changes)
    names = ", ".join(f"{s}.{k}" for s, k in changes)
    words = _("settings_saved", names=names, file=path.name) + " · " + _("settings_after_restart")
    if warnings:
        words += " · " + "; ".join(warnings[:2])
    return words


def looks_shown(level, chapter, query=""):
    """Whether the looks ("Look: Full / Standard / Minimal") are drawn: at the main level, over
    the Presets chapter, and not while searching (the one rule of every interface)."""
    return not (query or "").strip() and level == "main" and chapter == "presets"


def chapter_action(chapter):
    """The button a chapter carries above its options: (kind, label key, tip key) or None.
    "lane_sets" gets "Edit the lanes…" (kind "lanes": the lane editor's window or place)."""
    if chapter == "lane_sets":
        return ("lanes", "settings_edit_lanes", "settings_edit_lanes_tip")
    return None


def look_names():
    """[(name, words)] of the looks (core/looks): the buttons of every settings window."""
    return [("full", _("look_full")), ("standard", _("look_standard")),
            ("minimal", _("look_minimal"))]


def look_now(view):
    """The look the file's keys make now: "full", "minimal" or "" (own mix)."""
    from ...core import looks
    return looks.current_of_text(user_text(view))


def look_words(view):
    """"Look:" and, when the keys make none of the looks, "custom" after it."""
    return _("look_label") + ("" if look_now(view) else " " + _("look_custom"))


def apply_look(view, name):
    """Write a look's keys into the file (core/looks): ordinary keys, each changed apart
    after. → the words to show; SaveError (its words for the person) leaves the file as
    it was. Like every setting these are read at the start: the words say so."""
    from ...core import looks
    path = config_file(view)
    changed = looks.apply(path, name)
    words = dict(look_names())[name]
    return _("look_applied", look=words, n=len(changed), file=path.name) + " · " + \
        _("settings_after_restart")


def by_double_click(cfg):
    """ui.settings_edit: an option changed only after a double click on it, and written by
    its own Save — scrolling the window or a stray click changed settings unnoticed (a
    tester, 01.12). "direct": every control at once, written at once."""
    return ((cfg or {}).get("ui") or {}).get("settings_edit", "double_click") != "direct"


def news(view):
    """The options of this version the file doesn't mention yet ("section.key"): a new
    version brought them. Every window shows "Add the new options (N)" while there are."""
    from ...core import config_edit
    try:
        return config_edit.news(config_file(view))
    except (OSError, ValueError):
        return []


def bring_up_to_date(view):
    """"Add the new options": --update-config without a terminal (core/config_edit). →
    the words to show; SaveError (its words for the person) — the file left as it was."""
    from ...core import config_edit
    path = config_file(view)
    try:
        report = config_edit.bring_up_to_date(path)
    except OSError as e:
        raise config_edit.SaveError(str(e)) from None
    if not report:
        return _("settings_up_to_date", file=path.name)
    return _("settings_updated", n=len(report.get("added") or ()), file=path.name)


def news_button(n):
    """The button's words: "Add the new options (N)"."""
    return _("settings_update", n=n)


def changes_of(chapters, values, shown=None, elsewhere=None):
    """{(section, key): value} of what the person changed in a form: values is
    {"section.key": what the form holds}. shown: {"section.key": the value the form was
    drawn with} — then only a field changed from that is written, so a field left alone
    never puts back what was changed elsewhere since (another chapter, a look, another
    window: 08.12); without it — each field against the file. elsewhere: a list given
    gets the names changed by the person here that the file had changed meanwhile (the
    person's value is written). ValueError (with the option's name) for what doesn't read."""
    out = {}
    for name, raw in values.items():
        o = option(chapters, name)
        if o is None:
            continue
        try:
            v = o.parse(raw)
        except ValueError as e:
            raise ValueError(f"{o.title} ({o.name}): {e}") from None
        base = shown[name] if shown is not None and name in shown else o.value
        if v == base or v == o.value:
            continue
        if base != o.value and elsewhere is not None:
            elsewhere.append(name)
        out[(o.section, o.key)] = v
    return out


__all__ = ["BASIC", "UNSET", "Chapter", "Option", "SaveError", "basic_pairs", "changes_of",
           "chapter_key", "config_file", "find", "found", "level_names", "level_of", "levels",
           "where",
           "model", "opens_advanced", "preset",
           "option", "reference", "save", "user_text"]
