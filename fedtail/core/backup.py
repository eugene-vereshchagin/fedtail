"""A backup of the account's lists, from the server into a folder of this machine: whom I
follow, who follows me, whom I muted and blocked, the servers blocked, the bookmarks, my
lists with their members, the hashtags I follow and the server's filters.

The people and posts go as CSV in Mastodon's own export formats (Settings → Import and
export → Data export gives the same), so each file can be imported back on any Mastodon
server; what Mastodon doesn't export as CSV (the followed tags, the filters) goes as JSON.
One run makes one dated folder, ``<who>_<date>_<time>``, in ``backup.dir`` (empty — the
profile's data folder, ``backups``); it is written beside as ``….part`` and renamed whole,
so a folder with that name is a finished backup and a cut one is never taken for it. The
lists are read page by page (the Link headers), a pause between the requests
(``backup.pause_ms``), the rate limit's wait waited out. ``backup.days`` makes it by itself
(the poll asks, ``backup_due``), ``backup.keep`` says how many of its own folders stay: only
the folders of this account with a ``backup.json`` in them are ever taken away.

By hand: ≡ → "Back up my lists…" in every interface, ``fedtail --backup [DIR]``.
"""

import csv
import io
import json
import logging
import os
import re
import shutil
import time
from datetime import datetime
from pathlib import Path

from .proto import RateLimited, ServerError, raw
from .state import CoreState

log = logging.getLogger("fedtail.core.app")  # the Core's log: one name for all its parts

MANIFEST = "backup.json"
RATE_FLOOR = 1.0       # least seconds to wait out a "slow down" (a test sets it to 0)
RATE_CEIL = 900.0      # …and the most: a longer wait is a failed backup, said so
PAGES = 5000           # pages of one list at most (80 each): a runaway server's stop
UNSUPPORTED = (403, 404, 405, 410, 501)  # "not here": the file is left out, the rest goes on
BATCH = 40             # accounts asked about at once (their relationships)
_STAMP = r"\d{4}-\d{2}-\d{2}_\d{6}"


class Stopped(Exception):
    """The program is closing: the backup is dropped."""


def _acct(account, host):
    """user@server, as Mastodon's CSVs write it (my own server's people too)."""
    acct = str(raw.handle(account)).lstrip("@")
    if not acct:
        return ""
    return acct if "@" in acct else f"{acct}@{host}"


def _csv(rows, header=None):
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    if header:
        w.writerow(header)
    w.writerows(rows)
    return out.getvalue()


def _flag(value):
    return "true" if value else "false"


def who_of(me, host):
    """A name for the folders of this account: user@server, safe in a file name."""
    return re.sub(r"[^A-Za-z0-9._@-]", "_", _acct(me, host) or f"account@{host}")


class Run:
    """One backup: reads the server's lists with a pause and writes them into a folder."""

    def __init__(self, api, me, host, stop, pause=0.5, step=None):
        self.api, self.me, self.stop = api, me, stop
        self.pause = max(0.0, float(pause))
        self.host = host
        self.step = step or (lambda text: None)
        self.files = {}    # file name -> text
        self.counts = {}   # file name -> entries
        self.skipped = {}  # file name -> why

    # ---- the server -------------------------------------------------------------------
    def _wait(self, seconds):
        if self.stop.wait(seconds):
            raise Stopped()

    def _call(self, fn, *args):
        for attempt in range(4):
            if self.stop.is_set():
                raise Stopped()
            try:
                return fn(*args)
            except RateLimited as e:
                wait = max(RATE_FLOOR, float(e.until) - time.time())
                if attempt == 3 or wait > RATE_CEIL:
                    raise
                log.info("backup: rate limit, waiting %.0f s", wait)
                self._wait(wait)
        raise AssertionError("unreachable")  # pragma: no cover

    def paged(self, kind, owner=None):
        """Everything a list holds, page after page (the server's cursor)."""
        out, cursor = [], None
        for _page in range(PAGES):
            items, cursor = self._call(self.api.export_page, kind, cursor, owner)
            out += items or []
            if not cursor or not items:
                break
            self._wait(self.pause)
        return out

    def relationships(self, accounts):
        """{account id: relationship} for these people, a batch at a time."""
        got = {}
        ids = [a["id"] for a in accounts if a.get("id")]
        for i in range(0, len(ids), BATCH):
            self._wait(self.pause)
            for rel in self._call(self.api.relationships, ids[i:i + BATCH]) or ():
                got[rel.get("id")] = rel
        return got

    # ---- what is made ------------------------------------------------------------------
    def make(self, name, build):
        """One file: build() → (text, entries). "Not on this server" leaves it out."""
        self.step(name)
        try:
            text, entries = build()
        except ServerError as e:
            if isinstance(e, RateLimited) or e.status not in UNSUPPORTED:
                raise
            self.skipped[name] = f"HTTP {e.status}"
            log.info("backup: %s is left out: %s", name, e)
            return
        self.files[name], self.counts[name] = text, entries
        self._wait(self.pause)

    def people(self, kind, owner=None):
        rows = [_acct(a, self.host) for a in self.paged(kind, owner)]
        return [r for r in rows if r]

    def run(self):
        me_id = self.me["id"]
        self.make("following_accounts.csv", self.following(me_id))
        self.make("followers_accounts.csv", lambda: self.single("followers", me_id))
        self.make("mutes_accounts.csv", self.mutes)
        self.make("blocked_accounts.csv", lambda: self.single("blocks"))
        self.make("domain_blocks.csv", self.domains)
        self.make("bookmarks.csv", self.bookmarks)
        self.make("lists.csv", self.lists)
        self.make("followed_tags.json", self.tags)
        self.make("filters.json", self.filters)

    def single(self, kind, owner=None):
        rows = self.people(kind, owner)
        return _csv([[r] for r in rows]), len(rows)

    def following(self, me_id):
        def build():
            accounts = self.paged("following", me_id)
            rel = self.relationships(accounts)
            rows = []
            for a in accounts:
                if not _acct(a, self.host):
                    continue
                r = rel.get(a.get("id")) or {}
                rows.append([_acct(a, self.host), _flag(r.get("showing_reblogs", True)),
                             _flag(r.get("notifying")), ", ".join(r.get("languages") or ())])
            return _csv(rows, ["Account address", "Show boosts", "Notify on new posts",
                               "Languages"]), len(rows)
        return build

    def mutes(self):
        accounts = self.paged("mutes")
        rel = self.relationships(accounts)
        rows = [[_acct(a, self.host),
                 _flag((rel.get(a.get("id")) or {}).get("muting_notifications", True))]
                for a in accounts if _acct(a, self.host)]
        return _csv(rows, ["Account address", "Hide notifications"]), len(rows)

    def domains(self):
        rows = [[str(d)] for d in self.paged("domain_blocks") if d]
        return _csv(rows), len(rows)

    def bookmarks(self):
        rows = []
        for st in self.paged("bookmarks"):
            uri = st.get("uri") or st.get("url")
            if uri:
                rows.append([uri])
        return _csv(rows), len(rows)

    def lists(self):
        """Mastodon's lists.csv: a row for each member, the list's title and his address;
        a list nobody is in keeps a row of its own (the title alone)."""
        rows = []
        for lst in self._call(self.api.lists) or ():
            self._wait(self.pause)
            members = [_acct(a, self.host) for a in
                       self.paged("list_members", lst["id"])]
            members = [m for m in members if m]
            rows += [[lst.get("title", ""), m] for m in members] or [[lst.get("title", "")]]
        return _csv(rows), len(rows)

    def tags(self):
        tags = self.paged("followed_tags")
        return json.dumps(tags, ensure_ascii=False, indent=2) + "\n", len(tags)

    def filters(self):
        got = self._call(self.api.filters) or []
        return json.dumps(got, ensure_ascii=False, indent=2) + "\n", len(got)


def writable(root):
    """OSError when no folder can be made in root."""
    root.mkdir(parents=True, exist_ok=True)
    probe = root / f".fedtail-{os.getpid()}.part"
    probe.mkdir(exist_ok=True)
    probe.rmdir()


def write_folder(root, name, files, manifest):
    """The files into ``<root>/<name>.part``, then the folder renamed to ``<name>``
    (a second with the same name: ``-2``…) → its path. A failure takes the part away."""
    root.mkdir(parents=True, exist_ok=True)
    part = root / (name + ".part")
    if part.exists():  # a cut one of ours from before: this name is made anew
        shutil.rmtree(part)
    part.mkdir()
    try:
        for fname, text in {**files, MANIFEST: manifest}.items():
            with open(part / fname, "w", encoding="utf-8", newline="") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
        final, n = root / name, 1
        while final.exists():
            n += 1
            final = root / f"{name}-{n}"
        os.replace(part, final)
    except BaseException:
        shutil.rmtree(part, ignore_errors=True)
        raise
    return final


def prune(root, who, keep, spare):
    """Of this account's finished backups in root keep the newest ``keep`` (0 — all):
    only folders named ``<who>_<date>_<time>`` with a backup.json in them go. → the paths
    taken away. ``spare`` — the one just made, never among them."""
    if keep <= 0 or not root.is_dir():
        return []
    mine = re.compile(re.escape(who) + "_" + _STAMP + r"(-\d+)?")
    folders = sorted((p for p in root.iterdir() if p.is_dir() and mine.fullmatch(p.name)
                      and (p / MANIFEST).is_file()), key=lambda p: p.name)
    gone = []
    for old in folders[:max(0, len(folders) - keep)]:
        if old != spare:
            shutil.rmtree(old, ignore_errors=True)
            gone.append(str(old))
    return gone


class BackupMixin(CoreState):
    """A part of Core (core/app.py): see the module's words."""

    def backup_dir(self):
        text = str(self.cfg["backup"].get("dir") or "").strip()
        return Path(text).expanduser() if text else self.paths.data_dir / "backups"

    def backup_due(self):
        """backup.days passed since the last good one (and none going on, I am signed in)."""
        days = int(self.cfg["backup"].get("days") or 0)
        if days <= 0 or self._backup_running or self.api is None or not self.me:
            return False
        if time.time() - float(self.store.kv_get("backup.at") or 0) < days * 86400:
            return False
        failed = self.store.kv_get("backup.failed") or {}  # {"at": when, "times": in a row}
        wait = min(24, 2 ** (min(int(failed.get("times") or 0), 6) - 1)) * 3600  # 1, 2, 4… h
        return not 0 <= time.time() - float(failed.get("at") or 0) < wait

    def backup_status(self):
        """Plain data: {"running", "step" (the file being read), "at" (the last good one,
        epoch seconds, 0 — none), "path" (its folder), "dir" (where they go)}."""
        kv = self.store.kv_get
        return {"running": self._backup_running, "step": self._backup_step,
                "at": float(kv("backup.at") or 0), "path": str(kv("backup.path") or ""),
                "dir": str(self.backup_dir())}

    def backup_run(self, dest=None):
        """The backup, now (the poll and the menus call it in the background; the command
        line, in its own thread) → {"ok", "path", "files": {name: entries}, "entries",
        "skipped": {name: why}, "pruned": [paths], "error", "busy"}."""
        if self._backup_running:
            return {"ok": False, "busy": True, "error": "a backup is going on already"}
        if self.api is None or not self.me:
            return {"ok": False, "error": "not signed in"}
        self._backup_running = True
        try:
            return self._backup(Path(dest).expanduser() if dest else self.backup_dir())
        finally:
            self._backup_running = False
            self._backup_step = ""

    def _backup(self, root):
        cfg = self.cfg["backup"]
        host = next(iter(self._own_hosts()), "")
        who = who_of(self.me, host)
        log.info("backup: into %s", root)

        def step(name):
            self._backup_step = name
        run = Run(self.api, self.me, host, self._stop, pause=int(cfg.get("pause_ms") or 0) / 1000,
                  step=step)
        try:
            writable(root)  # known before hundreds of requests are spent
            run.run()
            now = datetime.now().astimezone()
            manifest = json.dumps({
                "fedtail": "backup", "format": 1, "account": _acct(self.me, host),
                "server": host, "made": now.isoformat(timespec="seconds"),
                "files": run.counts, "skipped": run.skipped}, indent=2) + "\n"
            path = write_folder(root, f"{who}_{now:%Y-%m-%d_%H%M%S}", run.files, manifest)
            pruned = prune(root, who, int(cfg.get("keep") or 0), path)
        except Stopped:
            return {"ok": False, "error": "stopped: the program is closing"}
        except (ServerError, OSError, ValueError) as e:
            log.warning("backup failed: %s: %s", e.__class__.__name__, e)
            times = int((self.store.kv_get("backup.failed") or {}).get("times") or 0) + 1
            self.store.kv_set("backup.failed", {"at": time.time(), "times": times})
            return {"ok": False, "error": str(e)}
        self.store.kv_set("backup.at", time.time())
        self.store.kv_set("backup.failed", None)
        self.store.kv_set("backup.path", str(path))
        log.info("backup: %s, %d entries", path, sum(run.counts.values()))
        return {"ok": True, "path": str(path), "files": dict(run.counts),
                "entries": sum(run.counts.values()), "skipped": dict(run.skipped),
                "pruned": pruned}

    def backup_start(self):
        """From a menu: the backup in the background → a future of backup_run()'s answer."""
        return self.bg.submit(self.backup_run)
