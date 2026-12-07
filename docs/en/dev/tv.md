# fedtail: the Turbo Vision-like interface

Status: **the plan of 30 Nov 2026; batches 1–3 are done** but for the gallery (not released
yet). `fedtail --ui tv`,
or `window.frontend = "tv"`.

## Why and for whom

The author's reference (NOTES/21): Borland's Turbo Vision — a grey desk, blue windows in
double frames with a number in the corner and a black shadow, a menu bar with red letters,
a status line with the keys, dialogs with buttons and drop-down lists — and AmigaOS / AROS
(grey windows, a blue-grey choice). For those who live in a terminal and miss the
programs of the nineties: the same fedtail, dressed so.

## The stack

| what | choice | why |
|---|---|---|
| toolkit | **Textual**, the terminal interface's own | Turbo Vision itself (magiblot/tvision) is C++ with no living Python binding; Textual has double frames, layers, the mouse, and fedtail already ships it |
| code | `fedtail/frontends/tv/` over `frontends/tui/` | `TvApp` is `FedtailApp` with another `compose()`: every lane, key, place, command and screen is the terminal's |
| windows | **tiled only** (the author's choice, 30.11) | side by side, never free; F5 zooms the active one over the desk |
| themes | `turbo`, `amiga` in `frontends/tui/themes.py` | Textual themes with the chrome's `tv-*` variables; the plain terminal takes them too (`tui.theme`) |

## What it is made of

| piece | where | what it does |
|---|---|---|
| `Desk`, `Pattern`, `Shade` | `tv/chrome.py` | the desk's ░ (`Desk` is the plain piece, `tv.desk` off); a shadow, two columns at the right and a line under (`tv.shadows`; `tv.frames` off leaves a window without `TitleBar`, a dialog keeps its frame — `chrome.tv_on` decides, `desk_piece()` makes the piece) |
| `TitleBar`, `TvWindow` | `tv/chrome.py` | `╔═[■]═══ Title ═══ 2 ═╗`, double when active, single when not; the window's inside in three edges |
| `Slot` | `tv/chrome.py` | a window with its shadow, as Turbo Vision drew it |
| `MenuBar`, `DropMenu` | `tv/chrome.py` | the menus' names with their letters; a menu dropped under its name, ← → to the next |
| `menus()` | `tv/app.py` | the menus: File, Lane, Post, Places, Window, Help — each item an action the terminal already has, or an item of its ≡ |
| `frame()` | `tv/app.py` | a screen of the terminal (a thread, a profile, a place, the editor) as a closable window under the menu bar; a thread and a profile docked at the right, beside the lane (`tv.beside`) |
| `Gap`, `TvButton`, `dress()` | `tv/chrome.py`, `tv/dialogs.py` | the dialogs (a question, a line, a choice, the ≡ and ⋯ menus) in a grey box with a double frame and a shadow, buttons with their own shadows doing what the dialog's keys do |

## Parity

The tv interface is the terminal interface: the same app, the same actions, only drawn
otherwise. So it has no column of its own in `docs/src/parity.toml`: what the terminal has,
tv has. A function added to tv alone (none so far — the menus only reach what the keys
do) would get its line there, as for any interface. tv is held against the terminal only,
never against the Qt and GTK windows: it is a terminal interface, and what the terminal
lacks next to the windows it lacks too — full parity with them isn't the aim.

How that is checked: `tests/test_tv_as_tui.py` runs every test of the terminal once more
with `TvApp` in `FedtailApp`'s place (what only the terminal's layout makes true is skipped
there, with the reason); `tests/drivers.py`'s `Tv` drives the shared scenario
(`tools/behaviour.py`, `tests/test_behaviour.py`) as the terminal's driver does, with the
same keys. The first such run (30.11) found two bugs of tv's own — its start ran twice
(every core event heard twice), a window beside the lane lay over the menu bar — and one of
the terminal's (a screen closed while it was being built took the app down).

## Order (in batches)

| batch | what | how we check |
|---|---|---|
| 1 ✓ | the desk, the menu bar (F10, Alt+letter, clicks, ← →), the status line, the lanes' and the lane's windows tiled, F6 / Alt+1…9 / F5, a thread, a profile, a place, the editor framed as a window with [■]; `tv.theme` turbo / amiga, both in `tui.theme` too | `tests/test_tv.py`: real keys and clicks through the pilot; shots in xterm under Xvfb |
| 2 ✓ | a thread and a profile as a third tile beside the lane (`tv.beside`, per cent of the lane's room; 0 — over the desk): their screen is see-through, the window docked at the right, the lane's window giving the same columns; a click on the lane under it, Alt+1 / Alt+2 — back. Dialogs as Turbo Vision's, buttons with a shadow | `tests/test_tv.py`; shots |
| 3 ◐ | ✓ `tools/tui_check.py --ui tv` (the whole terminal walk, then the menus, the windows beside, the dialogs, amiga), in the self-check as the step `tv`; ✓ the deb's `fedtail-tui` and the help name tv. Not yet: the gallery — Textual's SVG, turned into PNG by Chromium, loses the first stretch of an idle frame's top line (a real terminal draws it whole), so the site would show broken frames | the walk: 0 problems |

## Decisions (30 Nov 2026)

1. A separate `--ui tv`, not a theme of `--ui tui`: the layout differs, not only the colours.
2. Windows are tiled, never free; so no Cascade either — F5 zooms one and back.
3. The AROS look is a theme in both: `tv.theme = "amiga"` and `tui.theme = "amiga"`.
4. F1 stays free (AGENTS.md): no "F1 Help" in the status line, help is in the Help menu.
5. A window beside the lane closes when the lane or the lanes are made active: the terminal's
   screens are a stack, the one in front holds the keys.
