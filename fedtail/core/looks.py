"""The looks: a name for a set of the config's keys that say how much of the window is
drawn. "full" is every key at its default (what the author likes); "standard" is what
Mastodon's web page and Tusky show (a post's reply, boost, like and ⋯, no thread button, no
hover tools, a plain editor); "minimal" hides what
can be hidden by the keys of principles item 5 and leaves the cards, the lanes and the
editor with the least. A look is nothing of its own: choosing one writes ordinary keys
into the user's config.toml (core/config_edit.py), each of which can be changed after,
and the look is read back from the keys — there is no key for "the look".

    looks.apply(path, "minimal")      # → the keys that changed ("ui.post_buttons"…)
    looks.current(cfg)                # "full", "standard", "minimal", or "" (a custom mix)
"""

from __future__ import annotations

import tomllib

from . import config, config_edit

NAMES = ("full", "standard", "minimal")

# the keys a look sets, as the program names them (section, key); "full" is these at
# their defaults, read from config.DEFAULTS, not copied
KEYS = (
    ("ui", "post_buttons"), ("ui", "post_counts"), ("ui", "post_parts"),
    ("ui", "visibility_mark"), ("ui", "hover_tools"), ("ui", "bookmark_button"),
    ("ui", "lane_tools"), ("ui", "sidebar_parts"), ("ui", "status_bar"),
    ("ui", "tab_close"),
    ("post", "editor_parts"), ("post", "char_counter"), ("post", "format_bar"),
    ("tui", "key_hints"), ("tv", "shadows"), ("tv", "desk"),
    ("feed", "older_ahead"),
)

# What Mastodon's web page and Tusky draw: under a post reply, boost, favourite and ⋯ with
# the bookmark beside, the counters, the avatar, name and time; a mark of who sees the post
# only where it is not public; no hover tools; the lane's refresh and filters; the editor
# with attach, emoji, poll, warning, visibility and language and a character counter.
STANDARD = {
    ("ui", "post_buttons"): ["reply", "boost", "like", "more"],
    ("ui", "post_counts"): True,
    ("ui", "post_parts"): ["avatar", "handle", "time", "reactions"],
    ("ui", "visibility_mark"): "private",
    ("ui", "hover_tools"): [],
    ("ui", "bookmark_button"): True,
    ("ui", "lane_tools"): ["filters", "refresh"],
    ("ui", "sidebar_parts"): ["account", "write", "search", "counts"],
    ("ui", "status_bar"): "messages",
    ("ui", "tab_close"): True,
    ("post", "editor_parts"): ["attach", "emoji", "poll", "cw", "visibility", "language"],
    ("post", "char_counter"): "always",
    ("post", "format_bar"): "off",
    ("tui", "key_hints"): config.DEFAULTS["tui"]["key_hints"],
    ("tv", "shadows"): config.DEFAULTS["tv"]["shadows"],
    ("tv", "desk"): config.DEFAULTS["tv"]["desk"],
    ("feed", "older_ahead"): True,
}

MINIMAL = {
    ("ui", "post_buttons"): [],
    ("ui", "post_counts"): False,
    ("ui", "post_parts"): ["time"],
    ("ui", "visibility_mark"): "private",
    ("ui", "hover_tools"): [],
    ("ui", "bookmark_button"): False,
    ("ui", "lane_tools"): ["filters"],
    ("ui", "sidebar_parts"): ["counts"],
    ("ui", "status_bar"): "messages",
    ("ui", "tab_close"): False,
    ("post", "editor_parts"): ["visibility"],
    ("post", "char_counter"): "near",
    ("post", "format_bar"): "off",
    ("tui", "key_hints"): False,
    ("tv", "shadows"): False,
    ("tv", "desk"): False,
    # "Older" leaves the lane tools: the older posts come by themselves
    ("feed", "older_ahead"): True,
}


def keys_of(name):
    """{(section, key): value} the look sets; KeyError for a name that isn't a look."""
    if name == "full":
        return {(s, k): config.DEFAULTS[s][k] for s, k in KEYS}
    if name == "standard":
        return dict(STANDARD)
    if name == "minimal":
        return dict(MINIMAL)
    raise KeyError(name)


def current(cfg):
    """The look the config's keys make: a name, or "" when they match none."""
    for name in NAMES:
        if all(cfg.get(s, {}).get(k, config.DEFAULTS[s][k]) == v
               for (s, k), v in keys_of(name).items()):
            return name
    return ""


def current_of_text(text):
    """current() of a config.toml's text ("" for one that doesn't read)."""
    try:
        return current(config.validate(tomllib.loads(text))[0])
    except (tomllib.TOMLDecodeError, config.ConfigError):
        return ""


def apply(path, name):
    """Write the look's keys into the config at `path`: one line each, the comments and
    the rest as they were ("full" puts the defaults back: the lines commented out).
    → ["section.key"] of the keys whose value changed; config_edit.SaveError if the
    file would come out wrong (it stays as it was)."""
    want = keys_of(name)
    try:
        with open(path, encoding="utf-8") as f:
            before = config.validate(tomllib.loads(f.read()))[0]
    except (OSError, tomllib.TOMLDecodeError, config.ConfigError):
        before = config.DEFAULTS
    changes = {k: (config_edit.UNSET if name == "full" else v) for k, v in want.items()}
    config_edit.save(path, changes)
    return [f"{s}.{k}" for (s, k), v in want.items()
            if before.get(s, {}).get(k, config.DEFAULTS[s][k]) != v]
