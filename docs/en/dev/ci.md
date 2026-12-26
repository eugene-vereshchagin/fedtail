# CI and releases

Everything that runs on GitHub Actions, and how a release is made. A test checks that every job
of `.github/workflows/ci.yml`, `site.yml` and `vendor.yml` is in these tables, in both languages.

## `ci.yml`: on every push

Work goes to the `dev` branch; `main` holds what was released and gets `dev` merged in for a release.
A push to `main` runs all of it: about an hour with the builds, so push in batches, not after every small change.
A push to `dev` runs the checks and the tests, without the builds.
A commit with `[skip ci]` in its message runs nothing.

| job | when | what it does |
|---|---|---|
| `lint` | every push and PR | `ruff check .` (line length 100) |
| `types` | every push and PR | `mypy` over `fedtail/model`, `fedtail/core` and `fedtail/protocols` (pyproject's `[tool.mypy]`), lenient: a function without annotations is looked into, none has to be annotated; warnings only, it never holds a release. Clean since 24.11 — keep it so: `~/.cache/fedtail/devenv/bin/python3 -m mypy` before a commit that touches the core |
| `security` | every push and PR | the sync code faces the internet: `bandit` and ruff's bandit rules over `fedtail/core/sync`; the client against the real server (a checkout of fedtail-syncserver's branch of the same name — `dev` with `dev` — or else its main; its version must be fedtail's), on Python 3.11 and 3.13 — the server's own tests run in its repository |
| `audit` | every push and PR | known vulnerabilities in what fedtail runs on (`pip-audit`): warnings only, a new CVE upstream never holds a release |
| `test` | every push and PR | all the tests on Python 3.11, 3.12, 3.13 and 3.14 with Qt from pip, offscreen; then fedtail installed as a package and started |
| `web-check` | every push and PR | the web page in Chromium (Playwright): `tools/web_check.py` — every lane, the ≡ and ⋯ menus, the editor, a thread, the viewer, a phone's width, holding the opening card, a column's reading; its screenshots kept when it fails; `release` waits for it |
| `budgets` | every push and PR | the memory bench (`tools/membench.py`: 2000 posts, 20 lanes, an hour of polling) — the core alone and the Qt window — against ceilings of memory, time, widgets and the picture cache (`tests/test_budgets.py`, docs/en/dev/memory.md, step 8); `release` waits for it |
| `debian` | every push and PR | all the tests on Debian 13 with Qt and GTK 4 from apt, under Xvfb — the real target; then `tests.test_qt_by_hand` alone, Qt on X11 (xcb) |
| `windows` | every push and PR | all the tests on Windows with Qt from pip (docs/en/dev/windows.md uses the same packages and command, a test checks) |
| `windows-build` | a push to `main` | `fedtail.exe` as one file (PyInstaller, `packaging/build.py`) with Qt 6.9, as the Linux one (6.10 and later need SSE4.2), started once; the installer `fedtail-setup.exe` (Inno Setup, `packaging/windows/fedtail.iss`); both signed when the code-signing certificate is there (secrets `WINDOWS_CERT_PFX` — the .pfx in base64 — and `WINDOWS_CERT_PASSWORD`), unsigned otherwise |
| `linux-build` | a push to `main` | `fedtail` for Linux as one file, built on Debian 12 so it runs on older systems too, with Qt 6.9 (6.10 and later need SSE4.2) and checked under an emulated Phenom-era CPU |
| `deb` | every push and PR | the `.deb`s for Debian 13, one per interface (`packaging/deb.py`): `fedtail-common` (the program), `fedtail-qt`, `fedtail-gtk`, `fedtail-tui` (each a toolkit), `fedtail` (common and a window) |
| `deb-install` | after `deb` | each way of installing them in a clean Debian with apt — the usual (`fedtail`), GTK alone, the terminal, the program alone: it starts, `ui.frontend = "auto"` takes the window it brought, GTK's never pulls Qt, the program alone no toolkit |
| `pypi` | every push and PR | the Python package (`python -m build`: the sdist and the wheel), `twine check --strict`, installed into a clean venv and started; every file under `fedtail/data/` must be in the wheel (`tests/test_packaging.py` holds `pyproject.toml`'s patterns to it) |
| `arch` | every push and PR | the Arch Linux package (`packaging/arch.py`: a PKGBUILD from `fedtail/deps.py`'s `arch` names) built with `makepkg` from `packaging/source.py`'s archive in a clean Arch, namcap, installed with pacman and started; `fedtail --check` says `pacman -S` there |
| `rpm` | every push and PR | the Fedora RPM (`packaging/rpm.py`: a spec from the same table's `rpm` names, Fedora's pyproject macros) built in a clean Fedora, rpmlint (said, not held to), installed with dnf, its menu entry and AppStream file validated, started; `fedtail --check` says `dnf install` there |
| `appimage` | a push to `main` (and by hand) | the AppImage (`packaging/appimage.py`): the PyInstaller folder (`packaging/build.py --onedir`) built on Debian 12, appimagetool pinned by its sha256, the image and its `.zsync`; started from the image |
| `flatpak` | a push to `main` (and by hand) | the Flatpak bundle from `packaging/flatpak/online.dmesg.fedtail.yml` (KDE's runtime, PySide6's BaseApp; the Python packages pinned by sha256) in flathub-infra's builder image |
| `nix` | a push to `main` (and by hand) | `nix build` of the flake (`flake.nix`, `packaging/nix/package.nix`) from nixpkgs as `flake.lock` holds it; started |
| `docker` | every push and PR | the web interface's image (`packaging/docker/`; `.dockerignore` lets only the package in) built and started: the page answers 403 without the key, the login link is in the log |
| `apk` | a push to `main` | only when `fedtail/__init__.py` holds a release version not published yet: the Android APK built and signed with the release key (secrets `ANDROID_KEYSTORE`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`; android/README.md, "Releases"); without the key — a warning, the release goes without it |
| `screenshots` | by hand (Actions → CI → Run workflow), `main` only | every theme rendered with made-up data, the PNGs force-pushed to the `screenshots` branch |
| `release` | a push to `main`, once everything above is green | if `fedtail/__init__.py` holds a release version not published yet: prepares every file, and only then tags the commit `vX.Y.Z` and publishes a GitHub release (a draft until its files are up; a run that fell after the tag is finished by running it again on the same commit, a tag on another commit without a release is an error) with the CHANGELOG section as notes and the files — Windows (the .exe and the installer), Linux (the one file, the AppImage and its `.zsync`, the Flatpak), Debian, Arch, Fedora, the wheel, the source archive with the AUR's `PKGBUILD` and the `fedtail.spec` naming it, Android (when signed), `SHA256SUMS` |
| `pypi-publish` | after `release` published one | the release's sdist and wheel to PyPI by trusted publishing (PyPI → the project → Publishing: this repository, `ci.yml`, environment `pypi`); until the repository's variable `PYPI_PUBLISH` is `true` — a warning, nothing sent |
| `docker-publish` | after `release` published one | the image of the release's tag to `ghcr.io/eugene-vereshchagin/fedtail` as `X.Y.Z` and `latest`, with the repository's own token |
| `apt` | after `release` published one | the release's `.deb` into the apt repository: the `apt` branch (GitHub Pages serves it), its indexes made anew and signed with the repository's key (secret `APT_GPG_KEY`, an armored private key without a passphrase; `packaging/apt_repo.py`); without the key — a warning, nothing published; by hand for a release already out — `apt.yml` (Actions → apt → Run workflow, the version) |
| `site` | after `release` published one (and after `apt`) | `site.yml` for the new version: the site rebuilt and waited for until it shows that release (below) |

`android.yml` builds the phone's dev APK (its own id, `online.dmesg.fedtail.dev`, the dev key) on a push to `main` or `dev`
touching `android/` or the core, starts it on an emulator — screenshots and the UI tests (`android/app/src/androidTest`),
pushed to the `android-shots` branch — and attaches the APK to the run (android/README.md). With the release key in
the secrets it also builds the same commit signed with it, `online.dmesg.fedtail`
(`fedtail-android-update-N`): that one installs over the released app, its login and data kept.

When a test fails, `.github/annotate.py` turns the failures into annotations on the run (job logs
can't always be downloaded).

## `site.yml`: the website

| job | when | what it does |
|---|---|---|
| `rebuild` | every night at 05:37 Tbilisi time, after a release (ci.yml's `site`) and by hand | calls the site's deploy hook (secret `SITE_DEPLOY_HOOK` or `DOCS_UPDATE`), so "coming next" follows `main`; then waits up to 20 minutes for the live site's `/version.txt` to name the release (the given one, else the latest tag) and its front page to link the release's apk and Linux binary, and fails otherwise (a site built before the files were up said there was no such file) — the site's build refused something and Cloudflare kept the old version; the run's summary names the Cloudflare build to look at |

The site lives in a repo of its own and builds itself from this one: the docs of the latest release,
the developer docs from `main`, the release files' links. A release rebuilds it at once. Its build
checks itself (`tools/check_site.py` there): a broken page fails the build and the old site stays
online, which `rebuild` turns into a red run. The docs taken from here only warn there: their
RU/EN twins are checked here, by the tests.

## `vendor.yml`: the packages fedtail carries

| job | when | what it does |
|---|---|---|
| `vendored` | every night at 06:17 Tbilisi time and by hand | `tools/vendor.py --check`: is a newer version of a package in `fedtail/_vendor/` (textual-image) on PyPI? Then red, and the annotation names the command that brings it in (`tools/vendor.py --update`) |

What Debian doesn't have and fedtail needs is carried inside it: the PyPI wheel as it is, its
checksum checked, listed in `fedtail/_vendor/VENDORED.toml`; a copy in the system or from pip wins.

## Making a release

1. On `dev` (both repositories, fedtail-syncserver too): the `## What's next` section of `CHANGELOG.md` has everything user-visible since the last release.
2. In one commit on `dev`: `fedtail/__init__.py` says `X.Y.Z`, the CHANGELOG heading becomes `## X.Y.Z — <date>`,
   the features that came in it have `since = "X.Y.Z"` instead of `"next"` in `docs/src/features/`, `python3 tools/docs_build.py`,
   `python3 tools/stats.py` (the READMEs' numbers counted anew, `docs/src/tokens.json` with them).
3. `dev` merged into `main` (a fast-forward), in both repositories; the server pushed first, then fedtail. When CI is green, the `release` job tags and publishes; the site follows.
4. Right after, on `dev`, in both: bump to `X.Y.Z+1.dev0` with a new `## What's next` section — no number in it: which one comes next is decided at the release.

Releases are made only on the author's word.
