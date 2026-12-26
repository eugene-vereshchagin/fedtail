# Notes for coding agents (and humans in a hurry)

Read `docs/en/dev/principles.md` first — what fedtail is for (every feature of every client
and more, each switchable, the author's way only a preset) and what it holds to: how it
behaves for the reader, how it is built (the core decides, the interfaces only draw), how
its code is written; every change is checked against it. Then
`docs/en/dev/architecture.md`: it maps every module, the threads, the store schema, the
lanes, the poll cycle, the events and the Qt frontend, with recipes for common changes. `docs/en/dev/design.md` is the product spec and the queue
of planned work; `docs/en/dev/protocols.md` is the agreed plan to make Mastodon one
protocol among others behind fedtail's own data model; `docs/en/dev/gtk.md` is the plan
and the state of the GTK 4 frontend (`fedtail/frontends/gtk/`), `docs/en/dev/tv.md` — of the
Turbo Vision-like interface (`fedtail/frontends/tv/`, `--ui tv`). `docs/en/dev/debugging.md` explains the logs a user can send; `docs/en/dev/testing.md` is the page
for alpha testers (install, what to try, how to report); `docs/en/features.md` (and
`docs/ru/`) is the feature table (have / partly / no / planned, since which version, other
clients, the config switch for each) — generated, see "Docs" below. Every developer doc
is in `docs/en/dev/` and its Russian twin in `docs/ru/dev/` (`index.md` lists them).

## Run, test, lint

```sh
python3 -m fedtail                       # run from the checkout (needs PySide6 + requests)
python3 -m unittest discover -s tests -t .   # all tests; Qt ones skip without PySide6
QT_QPA_PLATFORM=offscreen python3 -m unittest tests.test_qt_smoke
ruff check .                             # line length 100
mypy                                     # types: model, core, protocols (lenient; devenv has it)
python3 tools/screenshots.py out/        # PNGs of every theme with made-up data
xvfb-run -a python3 -m unittest tests.test_gtk_smoke   # the GTK window (python3-gi gir1.2-gtk-4.0)
python3 tools/gtk_screenshots.py out/ system point     # the same for GTK (runs xvfb-run itself)
python3 tools/devenv.py                  # once: Playwright + Chromium in a venv (PEP 668)
python3 tools/selfcheck.py --night      # all below at once (+ your account) → report.md + zip
python3 tools/parity.py out.md           # which interface lacks what (docs/en/dev/testplan.md)
python3 tools/behaviour.py out.md        # one scenario through every interface, compared
python3 tools/lab_check.py lab.toml out/   # a day on real test servers (accounts of a lab)
python3 tools/make_sounds.py             # the themes' sound sets (--check: are they current)
python3 tools/gallery.py out/            # the site's/docs' pictures + gallery.toml (built-in themes)
python3 tools/qt_tour.py out/ --native   # every theme, menu (inventory) and dialog of Qt
python3 tools/qt_bench.py / gtk_bench.py # freezes: start, lanes, scroll, menu, themes
python3 tools/membench.py --ui qt        # memory & speed on one synthetic day (dev/memory.md)
python3 tools/tui_check.py out/          # Textual: every lane, screen and key; SVG shots
python3 tools/web_check.py out/          # the web page in Chromium (Playwright): lanes, menus
# qt_tour, qt_bench, gtk_bench, tui_check, web_check: --real[=PROFILE] — your own account
# (a copy of the profile; only GET goes to the server: tools/real.py); the Qt and GTK
# ones also --maximized, qt_tour --pace N (waits N times longer)
```

Debian 13 packages: `python3-pyside6.qtwidgets python3-pyside6.qtdbus python3-requests python3-pil`
(no QtTest there); at run time also `qt6-image-formats-plugins` (webp/avif pictures) and
`libnotify-bin` (notify-send). The deb package's dependency list is in docs/en/dev/design.md.

## Rules

* The core (`fedtail/core`, `fedtail/diag.py`) never imports Qt. Frontends talk to
  `Core` through futures and events only.
* Qt objects only in the GUI thread; results come back via `Bridge.call`.
* Every behaviour is a flag: add new options to `config.DEFAULTS` **and** both
  `fedtail/data/config.example.ru.toml` and `config.example.en.toml` (set to the default,
  the explanation above in that file's language) — tests check they match `DEFAULTS` and
  each other line for line, comments aside. A default changed gets its line in
  `core/config_defaults.CHANGED` too: configs written before keep the old value otherwise.
* Strings go to both `ru` and `en` in `fedtail/i18n.py` (a test checks).
* Never log or send the token; requests to other servers go without it; the bug
  report excludes `auth.json`, `login.json` and `state.db` (and sync's `sync.key`,
  `sync_invite.json`, `sync_webdav.json`). No token of the account goes to a sync server: there the journal
  is the key's (an id and a secret derived from it, protocol 2, `core/sync`,
  docs/en/sync.md).
* The repository never names the author's own server; nothing is hardcoded. Three
  exceptions, the author's wish: `version.AUTHOR` / `AUTHOR_URL`, his fediverse address
  linked from About — nothing else may use them; `version.APP_ID`
  (`online.dmesg.fedtail`, from the project's website): the desktop entry's name and the
  app id of both toolkits, through `desktop.desktop_id()` only; and `version.SITE`, the
  project's website, as `updates.url`'s default (core/updates.py: once a day, no id).
* Comments and commit messages in English. User-facing docs come in Russian and English:
  README.md / README.ru.md, `docs/en/` / `docs/ru/`, `fedtail/data/help/en|ru/`.
  The developer docs come in both languages too, `docs/ru/dev/` and `docs/en/dev/` (the
  same files): change one, change the other in the same commit — `tests/test_dev_docs.py`
  compares their skeletons, and checks that `tools.md` lists every tool and `ci.md` every
  CI job. CHANGELOG.md is English only.
* Branches: work goes to `dev` (in fedtail-syncserver too, the same name); `main` is what
  was released, `dev` is merged into it (fast-forward) for a release (docs/en/dev/ci.md).
* Versions: releases are tags `vX.Y.Z`; in the tagged commit `fedtail/__init__.py`
  says `X.Y.Z` and CHANGELOG has `## X.Y.Z — <date>`. Right after, bump to the next
  `X.Y.Z+1.dev0` with a section `## What's next` — no number there: whether the next is a
  fix release or a bigger one is decided when it comes out (the author's wish), and the
  features done meanwhile say `since = "next"`. Every user-visible change gets a
  CHANGELOG line in the "What's next" section; cut a release when a batch of
  features has landed: set the release version and CHANGELOG date and push — CI's
  `release` job tags the commit and publishes a GitHub release once tests are green.
* The four interfaces offer the same things. A function added to one interface only (or
  one taken out) gets a line in `docs/src/parity.toml` — which interface lacks it and
  why, in ru and en — in the same commit; `tests/test_parity.py` fails otherwise. The
  docs' "Four interfaces" table is built from it.
* Add a test with every fix (tests/fakes.py is an in-memory Mastodon), and keep
  `CHANGELOG.md` and the docs in step with the code — a new feature or switch also
  gets its entry in `docs/src/features/<chapter>.toml`, in the same commit: status,
  `since` (the version it comes in), config key, API, other clients, `name`/`details`
  in both `ru` and `en`. That list is what fedtail does *now* (not a history: that's the
  CHANGELOG's job) — a changed behaviour rewrites its entry, a removed one goes, a
  planned one becomes "has" with its `since` when done.

## Docs

* `python3 tools/docs_build.py` after any change to `docs/src/`, the example configs or a
  part; it writes `docs/<lang>/features.md`, `comparison.md`, `config.md`, the generated
  parts, and refills every `<!-- include: … -->` block in the READMEs, `docs/` and the
  in-app help. Never edit generated files or the text between include markers by hand —
  a test runs `--check` and fails.
* Reused texts are parts: `docs/<lang>/parts/*.md`, no top heading, links from the repo
  root (`/docs/en/…`), no includes inside. The in-app help is `fedtail/data/help/<lang>/`:
  short pages ending in "Подробно → / In detail →" links into `ref/` (the deep dive,
  copied there by the build). A new button or menu item with a tooltip gets a row in
  both `hints.toml` (key = the tooltip's i18n key) — tests check links, anchors, keys.
* The project's website lives in a repo of its own and is built from this one: at every
  build it takes `docs/<lang>/features.md`, `config.md`, `comparison.md` and CHANGELOG.md
  from the latest `vX.Y.Z` tag (plus the "in progress" CHANGELOG section and
  `docs/<lang>/dev/` from main), and
  links the release files by the names the `release` job gives them. So keep those
  files' places, the `## X.Y.Z — date` headings and the asset names stable, and keep
  links in those docs repo-rooted (`/docs/…`). After a release CI's `site` job runs
  `site.yml` (also nightly and by hand): it pokes the site's deploy hook (secret
  `SITE_DEPLOY_HOOK`) and fails unless the live site's `/version.txt` names the release
  and its front page links the release's apk and Linux binary
  within 20 minutes. The site's own checks only warn about these docs: keep their RU/EN
  twins equal here (tests do).
* No shortcut on F1 or Shift+F1, ever: they sit next to Esc.
* Docstrings: Google style; every module starts with what it is for.

## The sync server

fedtail-sync is a project of its own, in its own repository:
https://github.com/eugene-vereshchagin/fedtail-syncserver — one file (`fedtail_sync.py`, the standard library only, Python 3.11+),
the protocol (`PROTOCOL.md` there — the contract with fedtail: changed only with a new
protocol number), its own tests at 100 % of lines. Its versions are fedtail's: one number,
released together (CI checks `fedtail_sync.__version__` against `fedtail/__init__.py`).
fedtail's side talks to it only through the protocol (`fedtail/core/sync/backends.py`);
`tests/test_sync.py` runs the client against the real server when a checkout of it is
beside this one (`../fedtail-syncserver`) or where `$FEDTAIL_SYNCSERVER` says — CI puts
one inside. A release of fedtail is a release of fedtail-sync under the same number.
