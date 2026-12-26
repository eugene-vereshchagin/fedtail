"""The sync of one account between its devices: a journal out, the others' journals in.

What travels — a switch for each in `[sync]`:

* "read" — read marks the user made (scrolling, opening, "mark read"). Not the ones
  fedtail makes by itself: the first run's "everything is read", older history, my own
  posts — each device decides those, and a new phone must not mark the desktop's unread
  lanes read. A mark is never taken back, so marks merge by union: no conflicts.
* "threads" — a thread's state set by hand: followed ("sub"), left ("left"), muted
  ("muted"). The newest setting wins (time in ms, the device's id breaking a tie);
  automatic subscriptions to my own posts aren't sent — every device makes them itself.
* "lanes" — my own lanes as I arranged them: the order of lists (servers keep none, so
  each device would show them as they came) and the tag lanes saved from a search. Each
  is one value, the newest wins.
* "drafts" — unsent posts, one per draft key ("new", "reply:<id>", "quote:<id>": post
  ids are the account's, the same everywhere); the newest version wins, a sent or
  emptied draft goes everywhere. Its pictures travel beside the journal where the store
  keeps them (a fedtail-sync that says `media_kb`, or a folder): each sealed, named by a
  keyed hash (sent once, however often the draft is saved), fetched by the other devices
  into `sync_media/` of their profile; a sent or emptied draft takes its pictures off the
  store. Too big for the store, or one it dropped (it keeps the least used) — that
  picture stays on its own device, the rest goes.
* "activity" — notifications I dismissed from Activity (the server can't always forget
  them): hidden on every device. Like read marks, they only add up. And how far events
  are seen (kv "activity_seen", the sort of the newest seen — the server's time and id,
  the same on every device): it only goes forward, the furthest wins.
* "tiles" — which lanes the phone pins as tiles (kv "pinned_tiles", set through
  `Core.set_pinned_tiles`): one value, the newest wins.
* "lane_rules" (off by default: it writes config.toml) — the lanes themselves: which set
  (`lanes.preset`), which lanes and in what order (`lanes.enabled`), one's own lanes
  (`[[lanes.custom]]`), `lanes.posts_only`. One value (kv "lane_rules"), the newest wins;
  a device that gets it writes it into its config.toml and shows the lanes anew.

A journal only grows, so each device packs its own now and then (`_compact`): when what it
has sent since the last time is past COMPACT_BYTES and several times what a snapshot of it
all would be, it sends that snapshot — every newest-wins value with its own time and device,
the user's read marks, how far events are seen, what was dismissed (in a folder also the
key under a password, when this device put it there) — and has
the store drop its older blobs (a folder: its older files; a fedtail-sync that says
`compact`). A device that was away reads the snapshot instead of what it replaced: the
same state. The read marks in it are all the user's (read_shared, up to SNAPSHOT_READ, the
latest made first) — not only those of the newest posts this device keeps: 5000 of those
were a week of reading, and a device away longer (or one that joined after the packing)
never learnt what was read before it (25.11: hundreds unread on the phone, read on the
desktops).

What a device already knows when it first syncs under a key goes out once too (`_snapshot`):
the settings carried whole (not `lane_rules`), stamped SNAPSHOT_AT, a time long gone, so
any real change anywhere beats them; how
far events are seen; the user's read marks (the store's read_shared:
made here by hand or got from another device — never the first run's "all read", which
made a new phone mark the desktop's lanes read, 31.10). A device that joins later
gets the state, not only what changed after it came.

Sync is on when it has a place to meet: `sync.url` (a fedtail-sync server: the journal
is the key's — an id and a secret derived from it; the first device makes the journal with
the invite code the server's admin gave, kept in the data folder, `sync_invite.json`),
`sync.folder`, or `sync.webdav` (a WebDAV folder spoken directly — `sync.webdav_user`, the
password in the profile's data folder, `sync_webdav.json`, never in the config). Nothing
set — no sync, and nothing is recorded.

Recording works without the sync thread (`fedtail read …` in a terminal, the window
closed): the journal is in the store; whichever process of the profile runs the thread
sends it. The thread (`fedtail-sync`, started with polling) sends and fetches every
`sync.interval_seconds`, and a few seconds after something was recorded.

The key: in a folder or WebDAV the first device makes one when the store is empty, and
says so in the log; a device without a key facing someone's journal stops and asks for
`fedtail sync join`. On a server the journal is found by the key, so there is nothing to
look at without one: the key is made only when asked (`fedtail sync first`, the window's
"this is my first device") or taken (`join`, the password).
"""

import json
import logging
import os
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from ...i18n import _
from .. import auth
from ..proto import raw
from ..store import now_iso
from . import backends, crypto

log = logging.getLogger(__name__)

THREAD_STATES = ("sub", "left", "muted")
# the drafts' pictures that travel: what a fediverse server takes as an attachment
MEDIA_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".heic", ".mp4", ".webm",
              ".mov", ".mp3", ".ogg", ".oga", ".opus", ".wav", ".flac", ".m4a")
WHAT = ("read", "threads", "lanes", "drafts", "activity", "tiles",
        "lane_rules", "people", "nostr_key")  # = config.SYNC_WHAT
# kv values carried whole (the newest wins) → the switch that lets them travel; app.py
# records them where they change
SETTINGS = {"list_order": "lanes", "tag_groups": "lanes", "pinned_tiles": "tiles",
            "lane_rules": "lane_rules",
            # my own names for people, those kept out of Home (sync.people)
            "people_aliases": "people", "people.hidden_home": "people",
            "people_colors": "people",
            # a Nostr key under its password (NIP-49), put by hand (sync.nostr_key)
            "nostr_backup": "nostr_key"}
PEOPLE_KEYS = tuple(k for k, w in SETTINGS.items() if w == "people")
LANE_KEYS = tuple(k for k, w in SETTINGS.items() if w in ("lanes", "lane_rules"))
READ_CHUNK = 1000   # ids in one recorded op
BATCH_OPS = 400     # ops in one sealed blob
DEBOUNCE = 3        # seconds after a mark before sending: scrolling marks in bursts
COMPACT_BYTES = 1024 * 1024  # this device's journal past this → packed into a snapshot
COMPACT_GAIN = 4    # … and only when it is this many times the snapshot
MAX_BLOB = 256 * 1024  # a sealed blob at most this (fedtail-sync takes 512 KB by default):
# 400 ops of a snapshot's read marks sealed into 640 KB, the server said 413, and no device
# packed its journal again until the quota was full (20.12); a 413 still splits a blob
SEND_GAP = 30       # seconds: marks coming on and on (scrolling) go out at most this often
SILENT_DAYS = 30    # a full journal: a device not heard from this long loses its blobs
THREADS_TODO = 500  # other devices' thread states the server didn't let be done here yet…
THREADS_DAYS = 30   # …tried again each round for so long
SCAN_PAGES = 40     # …looked for through at most this many pages a round (the rest next)


def wanted(cfg):
    """Is sync on? It is when it has somewhere to go."""
    s = cfg.get("sync") or {}
    return bool(s.get("url") or s.get("folder") or s.get("webdav"))


def now_ms():
    return int(time.time() * 1000)


def _iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def key_path(paths):
    return paths.data_dir / "sync.key"


def invite_path(paths):
    return paths.data_dir / "sync_invite.json"


def load_invite(paths):
    """The sync server's invite code kept here, or ""."""
    try:
        data = json.loads(invite_path(paths).read_text("utf-8"))
    except (OSError, ValueError):
        return ""
    return data.get("code") if isinstance(data, dict) and isinstance(data.get("code"), str) \
        else ""


def save_invite(paths, code):
    code = str(code or "").strip()
    if not code:
        invite_path(paths).unlink(missing_ok=True)
        return
    auth.save(invite_path(paths), {"code": code})


def webdav_path(paths):
    return paths.data_dir / "sync_webdav.json"


def load_webdav(paths):
    """The WebDAV password kept here, or ""."""
    try:
        data = json.loads(webdav_path(paths).read_text("utf-8"))
    except (OSError, ValueError):
        return ""
    return data.get("password") if isinstance(data, dict) and \
        isinstance(data.get("password"), str) else ""


def save_webdav(paths, password):
    """Readable by its owner only, as auth.json; "" — forgotten."""
    f = webdav_path(paths)
    if not password:
        f.unlink(missing_ok=True)
        return
    auth.save(f, {"password": password})  # the one way a secret file is written here


def media_dir(paths):
    """Where the other devices' pictures of drafts are kept here."""
    return Path(paths.data_dir) / "sync_media"


class Sync:
    def __init__(self, core):
        self.core = core
        self.store = core.store
        self.cfg = core.cfg["sync"]
        self.paths = core.paths
        self.what = {k for k in WHAT if self.cfg.get(k)}
        self.device = self._device()
        self.name = device_name(self.cfg)  # in every batch it sends (the others' lists)
        self._wake = threading.Event()
        self._stop = threading.Event()
        # a round, and every change of the key: a round mustn't make a key of its own
        # while the window takes or makes one (two keys, one kept, the other sealing)
        self._lock = threading.RLock()
        self._thread = None
        self._said = set()  # problems shown to the user this run (each once)
        self._net_since = None  # no network since then (monotonic), for sync.net_quiet_minutes
        self._trouble = ""
        self._last_at = 0  # stamps strictly rise: two changes in one ms keep their order
        self._drafts = {}  # draft key → when it changed: sent at the next round, once
        self._moves = []   # [(draft key, its new one, when)]: draft_moved, the same way
        self._draft_fails = {}  # draft key → (its version's time, rounds it failed in)
        self._media_missed = 0  # pictures of drafts the store didn't take (_put_anew)
        self._media_at = None  # (backend, key) while a round runs: the drafts' pictures
        self._lock_at = threading.Lock()  # guards these
        was = self.store.kv_get("sync.what")
        if was != sorted(self.what):
            if was is not None and self.what - set(was):
                # what the others said of it was passed by while the switch was off
                log.info("sync: %s turned on: the journal read from its start",
                         ", ".join(sorted(self.what - set(was))))
                self.store.kv_set("sync.cursor", None)
                self.store.kv_set("sync.reading_back", True)  # its old "joined": no news
            self.store.kv_set("sync.what", sorted(self.what))
        if "drafts" in self.what:  # not sent yet when the program ended, or was killed
            left = self.store.kv_get("sync.drafts_dirty") or {}
            self._drafts = dict(left.get("drafts") or {})
            self._moves = [tuple(m) for m in left.get("moves") or ()]
        try:
            self._pics_from_before()
        except (OSError, ValueError):
            log.exception("sync: the drafts' pictures not looked through")

    def _device(self):
        """This device's id in the journal. It is bound to where it was made (the
        machine's name and the profile's folder): a profile copied to another computer
        (28.10: Linux's onto a Windows VM) makes an id of its own there — two devices
        under one id take each other's journal for their own and never see it."""
        d = self.store.kv_get("sync.device")
        here = self._here()
        # an id from before 0.22 has no place of its own yet: made anew once (cheap — the
        # journal is read again from its start, every op in it can be taken twice)
        if d and self.store.kv_get("sync.device_at") != here:
            log.info("sync: a new device id here (the profile was made elsewhere, or by an "
                     "older fedtail); the journal read from its start")
            d = None
            self.store.kv_set("sync.cursor", None)
            self.store.kv_set("sync.snapshot", None)  # what this one knows goes out too
        if not d:
            d = uuid.uuid4().hex[:16]
            self.store.kv_set("sync.device", d)
        self.store.kv_set("sync.device_at", here)
        return d

    def _here(self):
        import hashlib
        import platform
        where = f"{platform.node()}\0{Path(self.paths.data_dir).resolve()}"
        return hashlib.sha256(where.encode()).hexdigest()[:16]

    # ---- recording (any thread; the core calls these) ----------------------------
    def record_read(self, status_ids):
        if "read" not in self.what:
            return
        ids = [str(i) for i in status_ids if i]
        for i in range(0, len(ids), READ_CHUNK):
            self.store.sync_record({"r": ids[i:i + READ_CHUNK]})
        if ids:
            self._wake.set()

    def record_setting(self, key):
        """A setting carried whole (SETTINGS) changed here: its new value goes out."""
        if SETTINGS.get(key) not in self.what:
            return
        value = self.store.kv_get(key)
        at = self._stamp()
        self.store.sync_newer(f"k:{key}", at, self.device, json.dumps(value))
        self.store.sync_record({"k": key, "v": value, "at": at})
        self._wake.set()

    record_lanes = record_setting  # the order of lists, saved tag lanes

    def record_draft(self, key):
        """A draft saved or gone here. Typing saves often: only the last version of each
        goes out, at the next round (time stamped now, so the newest still wins)."""
        if "drafts" not in self.what or not key:
            return
        with self._lock_at:
            self._drafts[key] = self._stamp_locked()
            self._keep_dirty()
        self._wake.set()

    def _keep_dirty(self):
        """The drafts still to be sent, kept (under _lock_at): a program killed before the
        next round left the draft of a post that is out on the other devices. By the
        background: a draft is saved as one types, in the window's thread."""
        self.store.kv_set_soon("sync.drafts_dirty",
                               {"drafts": self._drafts, "moves": self._moves}
                               if self._drafts or self._moves else None)

    def _draft_told(self, dkey, at):
        """This version of a draft needs no sending any more."""
        with self._lock_at:
            if self._drafts.get(dkey) == at:  # (else changed again meanwhile)
                del self._drafts[dkey]
                self._keep_dirty()

    def draft_moved(self, key, to):
        """A draft goes on under another key (set aside, on its way out, come back): what
        is known of its pictures that aren't here goes with it."""
        if "drafts" in self.what and key and key != to:
            with self._lock_at:
                self._moves.append((key, to, self._stamp_locked()))
                self._keep_dirty()

    def draft_done(self, key):
        """A post is out, and the draft it had on its way (send_begins) with it: nobody
        else heard of that key, only its pictures are to be let go of."""
        if "drafts" in self.what and key:
            with self._lock_at:
                self._moves.append((key, None, self._stamp_locked()))
                self._keep_dirty()

    def record_activity_seen(self, mark):
        """Events seen here up to this sort (Core.mark_activity_seen)."""
        if "activity" in self.what and mark:
            self.store.sync_record({"as": str(mark)})
            self._wake.set()

    def record_activity(self, hidden):
        """Notifications dismissed here: [(id, sort, group key or "")]."""
        if "activity" not in self.what:
            return
        rows = [[str(i), str(s or ""), str(g or "")] for i, s, g in hidden if i]
        if rows:
            self.store.sync_record({"h": rows})
            self._wake.set()

    def _flush_drafts(self, backend=None, key=None):
        with self._lock_at:
            dirty, moves = dict(self._drafts), list(self._moves)
        for a, b, at in moves:
            if b is not None:
                self._draft_try(a, None, self._move_pics, a, b, at)
        done = [m for m in moves if m[1] is None]
        if moves:
            with self._lock_at:  # (new ones are put at the end)
                self._moves[:len(moves)] = done
                self._keep_dirty()
        found = [(dkey, at, self.store.get_draft(dkey)) for dkey, at in dirty.items()]
        # those there before those gone: a draft set aside takes its pictures to another
        # key, and the old one, gone first, would have them wiped
        for dkey, at, d in sorted(found, key=lambda x: not x[2]):
            if self._draft_try(dkey, at, self._flush_draft, backend, key, dkey, d, at):
                self._draft_told(dkey, at)
        for a, _b, at in done:
            if self.store.get_draft(a) is None:
                self._draft_try(a, None, self._draft_gone, backend, a, at)
        if done:
            with self._lock_at:
                del self._moves[:len(done)]
                self._keep_dirty()

    DRAFT_TRIES = 3  # rounds a draft that can't be sent is tried in, then let go of

    def _draft_try(self, dkey, at, fn, *args):
        """One draft's part of a round: one that fails, whatever the reason, must stop
        neither the others nor the round. → is it done with?"""
        try:
            fn(*args)
        except crypto.CryptoMissing:  # nothing of this draft's: the round says it
            raise
        except Exception:  # noqa: BLE001 — said in the log
            was, n = self._draft_fails.get(dkey, (at, 0))
            n = n + 1 if was == at else 1
            self._draft_fails[dkey] = (at, n)
            log.exception("sync: draft %s not sent (try %d)", dkey, n)
            if n < self.DRAFT_TRIES:
                return False
        self._draft_fails.pop(dkey, None)
        return True

    def _move_pics(self, a, b, at):
        """What is known of the pictures of draft a that aren't here goes on to b."""
        was, to = self._pics(a), self._pics(b)
        if not was["more"]:
            return
        there = {r["ref"] for r, _at in to["more"]} | set(to["held"])
        to["more"] += [m for m in was["more"] if m[0]["ref"] not in there]
        self._pics_set(b, **to)
        # on the store they are b's now: a, gone, mustn't take them off it
        had = (self.store.kv_get("sync.draft_media") or {}).get(b) or []
        self._draft_refs(b, list(dict.fromkeys([*had, *(r["ref"] for r, _at in to["more"])])))
        was["out"].update({r["ref"]: at for r, _at in was["more"]})
        self._pics_set(a, was["held"], was["out"], [])

    def _flush_draft(self, backend, key, dkey, d, at):
        """One draft's version of `at` (d None: gone) into what is to be sent."""
        value = None
        if d:
            value = {k: v for k, v in d.items() if k not in ("media", *self.PICS)}
            refs, out, less = self._draft_out(backend, key, dkey, d.get("media") or (), at)
            if not refs and not less and \
                    not any(value.get(k) for k in ("text", "cw", "poll")):
                return  # only pictures that can't travel: nothing for another device
            value["media_refs"] = refs
            if out:
                value["media_out"] = out
        else:
            self._draft_gone(backend, dkey, at)
        self.store.sync_newer(f"d:{dkey}", at, self.device, json.dumps(value))
        self.store.sync_record({"dr": dkey, "v": value, "at": at})

    # what a draft's version says of its pictures: "media_refs" — those on the store, also
    # one this device couldn't fetch (another may have it); "media_out" — {name: when} of
    # those taken out by hand. A picture in neither is just not known to the sender (too
    # big to travel, an older fedtail): nobody takes it for gone; nor one put in since.
    PICS = ("media_refs", "media_out")
    PICS_KEEP = 200     # drafts no longer there whose pictures are remembered
    PICS_OUT = 50       # names taken out remembered for a draft (it says them each time)…
    PICS_OUT_DAYS = 30  # …for so long

    def _pics(self, dkey):
        """What is known here of a draft's pictures (kv "sync.draft_pics"): "held" — {name:
        [path, since when]} of those in the draft here; "out" — {name: when} of those taken
        out, here or elsewhere (kept past the draft's end: a device away sees only the last
        version under its key); "more" — [[ref, since when]] of those that couldn't be
        fetched here."""
        got = (self.store.kv_get("sync.draft_pics") or {}).get(dkey) or {}
        return {"held": dict(got.get("held") or {}), "out": dict(got.get("out") or {}),
                "more": list(got.get("more") or ())}

    def _pics_set(self, dkey, held, out, more):
        table = dict(self.store.kv_get("sync.draft_pics") or {})
        table.pop(dkey, None)  # (put last: the oldest are let go of)
        old = now_ms() - self.PICS_OUT_DAYS * 86_400_000
        out = dict(sorted(((n, at) for n, at in out.items() if at > old),
                          key=lambda x: x[1])[-self.PICS_OUT:])
        if held or out or more:
            table[dkey] = {"held": held, "out": out, "more": more}
        there = {k for k, _d, _at in self.store.list_drafts()} | {dkey}
        idle = [k for k in table if k not in there]
        for k in idle[:-self.PICS_KEEP]:
            del table[k]
        self.store.kv_set("sync.draft_pics", table)
        return out

    def _pics_from_before(self):
        """Once, the first start of a fedtail that keeps "sync.draft_pics": which pictures
        the drafts synced already hold — or one taken out next would be taken out nowhere
        else. A copy's name is its file's, one's own file is read for it."""
        if self.store.kv_get("sync.draft_pics") is not None:
            return
        synced = self.store.kv_get("sync.draft_media") or {}
        key = crypto.load_key(key_path(self.paths)) if synced else None
        table = {}
        for dkey, names in synced.items():
            held = {}
            for m in (self.store.get_draft(dkey) or {}).get("media") or ():
                f = Path(str(m[0])) if isinstance(m, (list, tuple)) and m else None
                if f is None:
                    continue
                name = f.stem if f.parent == media_dir(self.paths) else ""
                try:
                    if not name and key and \
                            f.stat().st_size <= backends.FOLDER_MEDIA_KB * 1024:
                        name = crypto.media_name(key, f.read_bytes())
                except OSError:
                    continue
                if name in names:
                    held[name] = [str(m[0]), 0]
            if held:
                table[dkey] = {"held": held, "out": {}, "more": []}
        self.store.kv_set("sync.draft_pics", table)

    def _draft_out(self, backend, key, dkey, media, at):
        """A draft's pictures as its new version (of `at`) says them: (refs, those taken
        out, was one taken out in this very version)."""
        was = self._pics(dkey)
        sent = self._send_media(backend, key, media)  # [(path, ref)]
        since = {n: t for n, (_path, t) in was["held"].items()}
        held = {r["ref"]: [path, since.get(r["ref"], at)] for path, r in sent}
        paths = {str(m[0]) if isinstance(m, (list, tuple)) and m else str(m) for m in media}
        anew = {path for path, _r in sent}
        for name, (path, t) in was["held"].items():
            if path in paths and path not in anew:  # in the draft, only not read or sent now
                held.setdefault(name, [path, t])
        more = [m for m in was["more"] if m[0]["ref"] not in held]
        refs = [r for _path, r in sent] + [r for r, _t in more]
        names = {r["ref"] for r in refs} | set(held)
        out = {n: t for n, t in was["out"].items() if n not in names}
        less = {n: at for n in was["held"] if n not in names}
        out.update(less)
        kept = self._pics_set(dkey, held, out, more)
        had = (self.store.kv_get("sync.draft_media") or {}).get(dkey) or []
        self._drop_media(backend, self._draft_refs(
            dkey, [*names, *(n for n in had if n not in names and n not in out)]))
        return refs, kept, bool(less)

    def _draft_gone(self, backend, dkey, at):
        """A draft sent or emptied: its pictures off the store (when a backend is given)
        and the copies here."""
        was = self._pics(dkey)
        self._pics_set(dkey, {}, {**was["out"], **dict.fromkeys(was["held"], at)}, [])
        self._drop_media(backend, self._draft_refs(dkey, []))

    SNAPSHOT_READ = 50000  # the user's read marks sent with a snapshot (~0.7 MB sealed)
    # what a snapshot carries changed: each device sends its own once more (0.24.1: all
    # the user's read marks, not the 5000 newest posts' — those lost before come back;
    # 3: the settings from before sync, kept by the devices that send them too)
    SNAPSHOT_VERSION = 3
    # when those settings are said to be of: older than any real change, newer than the 0
    # of version 2 — it left two devices each with the other's value
    SNAPSHOT_AT = 1

    def _snapshot(self, key, where=""):
        """Once per key: what this device knows already goes into the journal — so a
        device joining later gets the state, not only the changes made after it came."""
        # once per key and per store: a journal moved (another server, protocol 2's
        # journals by key) gets what this device knows again
        kid = crypto.key_id(key).hex() + (f" {where}" if where else "") + \
            f" v{self.SNAPSHOT_VERSION}"
        if self.store.kv_get("sync.snapshot") == kid:
            return
        for k, switch in SETTINGS.items():
            value = self.store.kv_get(k)
            # not the lanes themselves: they write the other device's config.toml, and a
            # device joining mustn't have its lanes replaced by what it merely met there
            if k != "lane_rules" and switch in self.what and value not in (None, [], {}):
                # any device's real change beats it; between snapshots alone the device id
                # decides, the same everywhere — here too: kept as what this one has (and
                # so in the packed journal, state_ops)
                self.store.sync_newer(f"k:{k}", self.SNAPSHOT_AT, self.device,
                                      json.dumps(value))
                self.store.sync_record({"k": k, "v": value, "at": self.SNAPSHOT_AT})
        if "activity" in self.what:
            self.record_activity_seen(self.store.kv_get("activity_seen"))
        if "read" in self.what:
            going = {i for _seq, op in self.store.sync_pending(10 ** 6)
                     for i in op.get("r") or ()}  # recorded already: not twice
            self.record_read([i for i in self.store.shared_read(self.SNAPSHOT_READ)
                              if i not in going])
        self.store.kv_set("sync.snapshot", kid)
        log.info("sync: what this device knows sent once for key %s", kid)

    # ---- the drafts' pictures ------------------------------------------------------
    MEDIA_SENT_KEEP = 500  # names this device put on the store: not put again…
    MEDIA_AGAIN = 86_400_000  # …for a day: a server short of room drops pictures

    def _media_sent(self, backend):
        """{name: when} of the pictures put on this very store (kv "sync.media_put")."""
        kept = self.store.kv_get("sync.media_put") or {}
        return dict(kept.get("names") or {}) if kept.get("where") == backend.where else {}

    def _media_sent_set(self, backend, names):
        names = dict(sorted(names.items(), key=lambda x: x[1])[-self.MEDIA_SENT_KEEP:])
        self.store.kv_set("sync.media_put", {"where": backend.where, "names": names})

    def _send_media(self, backend, key, media):
        """This device's pictures of a draft onto the store (each once) → [(path, ref)], a
        ref {"ref", "ext", "desc", "focus"} — the ones that can't go (too big, gone from
        the disk, a store without pictures) are left out."""
        if backend is None or key is None or not media:
            return []
        try:
            kb = backend.media_kb()
        except backends.BackendError:
            kb = 0
        if not kb:  # it keeps none, or couldn't say
            self._media_missed += 1
            return []
        sent = self._media_sent(backend)
        refs = []
        for m in media:
            m = list(m) if isinstance(m, (list, tuple)) else [m]
            path = Path(str(m[0])) if m else None
            ext = path.suffix.lower() if path else ""
            try:
                if path is None or ext not in MEDIA_EXTS or path.stat().st_size > kb * 1024:
                    continue
                data = path.read_bytes()
            except (OSError, ValueError):  # (ValueError: no path at all, a NUL in it)
                continue
            name = crypto.media_name(key, data)
            if now_ms() - sent.get(name, 0) >= self.MEDIA_AGAIN:
                try:
                    backend.media_put(name, crypto.seal_media(key, data))
                except backends.BackendError as e:
                    self._media_missed += e.kind != "big"
                    log.info("sync: a picture of a draft not sent: %s", e)
                    continue
                sent[name] = now_ms()
                self._media_sent_set(backend, sent)  # (each: the next one may fail)
            refs.append((str(m[0]), {
                "ref": name, "ext": ext, "desc": str(m[1] if len(m) > 1 else ""),
                "focus": m[2] if len(m) > 2 else None}))
        return refs

    def _draft_refs(self, dkey, names):
        """The pictures a draft has on the store now (kv "sync.draft_media"); → the ones it
        had before that no draft has any more (to take off the store)."""
        table = dict(self.store.kv_get("sync.draft_media") or {})
        before = set(table.get(dkey) or ())
        if names:
            table[dkey] = list(names)
        else:
            table.pop(dkey, None)
        self.store.kv_set("sync.draft_media", table)
        still = {n for v in table.values() for n in v}
        return sorted(before - still)

    def _drop_media(self, backend, names):
        names = [n for n in names if backends._MEDIA_NAME.match(n)]
        if not names:
            return
        # a copy here some draft still shows stays, whatever was said of it
        shown = {Path(str(m[0])).name for _k, d, _at in self.store.list_drafts()
                 for m in (d or {}).get("media") or () if isinstance(m, (list, tuple)) and m}
        kept = self.store.kv_get("sync.media_put") or {}
        self.store.kv_set("sync.media_put", {**kept, "names": {
            n: at for n, at in (kept.get("names") or {}).items() if n not in names}})
        for name in names:
            f = next(media_dir(self.paths).glob(name + ".*"), None) \
                if media_dir(self.paths).is_dir() else None
            if f is not None and f.name not in shown:
                f.unlink(missing_ok=True)
            if backend is not None:
                try:
                    backend.media_delete(name)
                except (backends.BackendError, ValueError) as e:
                    log.info("sync: a picture not taken off the store: %s", e)

    @staticmethod
    def _refs_ok(refs):
        """Another device's refs, only the well-formed ones, each picture once: a name is a
        file's name here."""
        out = {}
        for r in refs if isinstance(refs, list) else ():
            if isinstance(r, dict) and isinstance(r.get("ref"), str) and \
                    backends._MEDIA_NAME.match(r["ref"]) and r.get("ext") in MEDIA_EXTS:
                out.setdefault(r["ref"], r)
        return list(out.values())

    def _fetch_media(self, name, ext):
        """Another device's picture of a draft → its path here (fetched into sync_media/
        once), or None: the store no longer has it, or it doesn't open, or no network."""
        backend, key = self._media_at or (None, None)
        folder = media_dir(self.paths)
        f = folder / (name + ext)
        if f.exists():
            return str(f)
        if backend is None:
            return None
        try:
            blob = backend.media_get(name)
            data = crypto.unseal_media(key, blob) if blob else None
        except (backends.BackendError, crypto.BadBlob) as e:
            log.info("sync: a picture of a draft not fetched: %s", e)
            return None
        if data is None or crypto.media_name(key, data) != name:
            return None  # gone from the store, or not the picture its name says
        folder.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name("." + f.name + ".part")
        tmp.write_bytes(data)
        os.replace(tmp, f)
        return str(f)

    def record_thread(self, root, state):
        if "threads" not in self.what or not root or state not in THREAD_STATES:
            return
        at = self._stamp()
        self.store.sync_newer(f"t:{root}", at, self.device, state)
        self.store.sync_record({"t": str(root), "s": state, "at": at})
        self._wake.set()

    def _stamp(self):
        """Now in ms, never twice the same here: two moves in one millisecond must stay
        in order (the newest wins, and equal times would leave the second unapplied)."""
        with self._lock_at:
            return self._stamp_locked()

    def _stamp_locked(self):
        self._last_at = max(now_ms(), self._last_at + 1)
        return self._last_at

    # ---- the thread ----------------------------------------------------------------
    def start(self):
        if self._thread:
            return
        self._thread = threading.Thread(target=self._loop, name="fedtail-sync", daemon=True)
        self._thread.start()

    def wake(self):
        """A round soon (after DEBOUNCE), not at the next interval: the phone's app back in
        sight — what the other devices read meanwhile shows at once."""
        self._wake.set()

    def stop(self, wait=5):
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(wait)

    def _loop(self):
        while not self._stop.is_set():
            self._round()
            woke = self._wake.wait(self.cfg["interval_seconds"])
            if self._stop.is_set():
                break
            if woke:
                self._wake.clear()
                # quiet for DEBOUNCE, or SEND_GAP since the first mark: one reading by
                # scrolling marks a post every second or two, and each mark sent a blob
                # of its own — 15 a minute, the journal grew by megabytes a day (20.12)
                begun = time.monotonic()
                while not self._stop.wait(DEBOUNCE):
                    if not self._wake.is_set() or time.monotonic() - begun >= SEND_GAP:
                        break
                    self._wake.clear()
        self._round(pull=False)  # what was marked last goes out before the exit

    def _round(self, pull=True):
        try:
            self.step(pull=pull)
        except Exception:  # noqa: BLE001 — sync must never take the window down
            log.exception("sync round failed")

    def step(self, pull=True):
        """One round: send this device's journal, take the others'. → (sent, got),
        or None when sync can't run (the reason is shown once and kept for status)."""
        with self._lock:
            self._trouble = ""  # a problem met this round (the round may go on past it)
            try:
                if self.kind() == "server":  # the journal is found by the key
                    key = crypto.load_key(key_path(self.paths))
                    if key is None:
                        self._problem("key", _("sync_need_key_server"))
                        return None
                    backend = self.backend(key)
                else:
                    backend = self.backend()
                    if backend is None:
                        return None
                    key = self._key(backend)
                    if key is None:
                        return None
                self._snapshot(key, backend.where)
                self._media_at = (backend, key)  # for the drafts' pictures, this round
                self._flush_drafts(backend, key)
                full = None
                try:
                    if self.store.kv_get("sync.snapshot_due"):
                        self._put_snapshot(backend, key)
                    sent = self._push(backend, key)
                    if self.store.kv_get("sync.snapshot_due"):  # the store is new (_send)
                        self._put_snapshot(backend, key)
                    self._put_anew(backend, key)
                except backends.BackendError as e:
                    if e.kind != "full":
                        raise
                    full, sent = e, 0  # the others' marks come in all the same
                if pull:
                    self._threads_again()
                got = self._pull(backend, key) if pull else 0
                if full is not None:
                    # a full journal is never left so: it packs itself, or nothing moves
                    # again (20.12: two days of nothing sent, nothing got)
                    if not pull or not self._make_room(backend, key):
                        raise full
                    sent = self._push(backend, key)
                elif pull:
                    self._compact(backend, key)
            except backends.BackendError as e:
                text = {"auth": _("sync_auth_refused"), "full": _("sync_full"),
                        "invite": _("sync_invite_needed")}.get(
                    e.kind, _("sync_failed", why=str(e)))
                self._problem(e.kind, text)
                return None
            except crypto.CryptoMissing:
                self._problem("crypto", _("sync_no_crypto"))
                return None
            finally:
                self._media_at = None
            self.store.kv_set("sync.last", {"at": _iso(), "sent": sent, "got": got,
                                            "error": self._trouble})
            self.core.emit("sync_changed", None)
            if sent or got:
                log.info("sync: sent %d, got %d", sent, got)
            if not self._trouble:
                self._said.clear()  # working again: a new trouble is worth telling
                self._net_since = None
            return sent, got

    def _problem(self, kind, text):
        self._trouble = text
        last = self.store.kv_get("sync.last") or {}
        # its kind too: the window's place goes back to the step that mends it (an invite
        # code wanted → "where", where the code is typed)
        self.store.kv_set("sync.last", {**last, "error": text, "error_at": _iso(),
                                        "error_kind": kind})
        self.core.emit("sync_changed", None)
        if kind == "net" and not self._net_long():
            log.info("sync: %s", text)  # a blip: the sync place shows it, nothing pops up
            return
        if kind not in self._said:
            self._said.add(kind)
            log.warning("sync: %s", text)
            self.core.emit("error", text)

    def _net_long(self):
        """No network for sync.net_quiet_minutes in a row already? A phone loses it for
        a moment again and again (a lift, a tunnel, another cell): each time "Sync
        failed: cannot find the server" popped up, all else working (a tester, 01.12).
        The trouble is kept for the sync place all the same; said once it lasts."""
        now = time.monotonic()
        if self._net_since is None:
            self._net_since = now
        quiet = float((self.core.cfg.get("sync") or {}).get("net_quiet_minutes", 15) or 0)
        return now - self._net_since >= quiet * 60

    # ---- where, and with what key ----------------------------------------------------
    def kind(self):
        return "folder" if self.cfg["folder"] else (
            "webdav" if self.cfg.get("webdav") else "server")

    def where(self):
        return self.cfg["folder"] or self.cfg.get("webdav") or self.cfg["url"]

    def backend(self, key=None):
        """Where the journal is. A server: the journal of `key` (this device's when None),
        or — no key here — one that answers only what needs no journal (the key under a
        password)."""
        if self.cfg["folder"]:
            return backends.FolderBackend(self.cfg["folder"])
        if self.cfg.get("webdav"):
            password = load_webdav(self.paths)
            if not password or not self.cfg.get("webdav_user"):
                self._problem("login", _("sync_webdav_login_first"))
                return None
            return backends.WebDavBackend(self.cfg["webdav"], self.cfg["webdav_user"],
                                          password)
        key = key or crypto.load_key(key_path(self.paths))
        return backends.HttpBackend(self.cfg["url"], key, load_invite(self.paths))

    def _key(self, backend):
        key = crypto.load_key(key_path(self.paths))
        if key:
            return key
        if not crypto.available():  # said before anything is made
            raise crypto.CryptoMissing("no cryptography")
        others, _cur, _more = backend.pull(None, self.device)
        for blob in others:
            if crypto.is_escrow(blob):
                self._keep_escrow(blob)
        if [b for b in others if not crypto.is_escrow(b)]:
            # someone's journal is there already: its key, not a new one — from another
            # device, or out of the journal with the password if it was put there
            self._problem("key", _("sync_need_key_pass") if self.store.kv_get("sync.escrow")
                          else _("sync_need_key"))
            return None
        key = crypto.new_key()
        crypto.save_key(key_path(self.paths), key)
        log.info("sync: a new key made (id %s): carry it to the other devices with "
                 "`fedtail sync key` → `fedtail sync join`", crypto.key_id(key).hex())
        joined(self.core, self.device, self.name)  # the first device: sync begins here
        return key

    def _who(self):
        """The fediverse account, "user@host": what makes the key under a password one
        person's on a server (crypto.escrow_id). ValueError before a login."""
        from ..merged import full_handle
        who = full_handle(self.core).lstrip("@")
        if "@" not in who:
            raise ValueError("log in to the account first")
        return who

    def _keep_escrow(self, blob):
        """A key-under-a-password blob seen in the journal, or put there: the last one, and
        the last few (each device may have put its own)."""
        import base64
        text = base64.b64encode(bytes(blob)).decode()
        with self._lock_at:  # a round and the window asking for a password at once
            seen = [b for b in self.store.kv_get("sync.escrows") or () if b != text]
            self.store.kv_set("sync.escrows", [*seen, text][-self.ESCROWS:])
        self.store.kv_set("sync.escrow", base64.b64encode(bytes(blob)).decode())

    def find_escrow(self):
        """A key-under-a-password blob: the last one seen, else looked for in the journal
        (not on a server: there it is asked for by the password). → bytes or None."""
        import base64
        if self.kind() == "server":
            return None
        if not self.store.kv_get("sync.escrow"):
            self._look_for_escrows()
        got = self.store.kv_get("sync.escrow")
        return base64.b64decode(got) if got else None

    ESCROWS = 8  # kept to be tried with a password (opening one is slow)

    def _look_for_escrows(self):
        """The journal read through for such blobs (_keep_escrow), on from where the last
        look ended: a password mistyped mustn't cost the whole journal each time."""
        backend = self.backend()
        if backend is None:
            return
        where, cursor = self.store.kv_get("sync.escrow_looked") or (None, None)
        if where != backend.where:
            cursor = None
        for _round in range(200):
            blobs, cursor, more = backend.pull(cursor, self.device)
            for b in blobs:
                if crypto.is_escrow(b):
                    self._keep_escrow(b)
            self.store.kv_set("sync.escrow_looked", [backend.where, cursor])
            if not more:
                break

    def open_escrow(self, password):
        """The key out of the journal with its password. ValueError — no such blob there;
        BadBlob — none opens with it. Those seen already are tried first, with no
        network; only then the journal is looked through. One password may open several: a
        key that is here already, or was let go of, is given only when no other opens."""
        import base64
        if self.kind() == "server":
            blob = backends.HttpBackend(self.cfg["url"]).escrow_get(
                crypto.escrow_id(password, self.cfg["url"], self._who())) if password else None
            if blob is None:
                raise ValueError("no key in the journal")
            return crypto.escrow_open(blob, password)
        tried, wrong, spare = set(), None, None
        had = {self._kid(), *(self.store.kv_get("sync.left_keys") or ())}

        def known():
            kv = self.store.kv_get
            return [b for b in dict.fromkeys([
                *reversed(kv("sync.escrows") or ()), kv("sync.escrow"),
                (kv("sync.escrow_own") or ["", ""])[1]]) if b and b not in tried]
        for looked in (False, True):
            if looked:
                try:
                    self._look_for_escrows()
                except backends.BackendError:
                    if wrong is None and spare is None:
                        raise
                    break
            for text in known():
                tried.add(text)
                try:
                    key = crypto.escrow_open(base64.b64decode(text), password)
                except crypto.BadBlob as e:
                    wrong = e
                    continue
                kid = crypto.key_id(key).hex()
                if kid not in had:
                    return key
                if spare is None or kid == self._kid():  # the one here before one let go of
                    spare = key
        if spare is not None:
            return spare
        if wrong is None:
            raise ValueError("no key in the journal")
        raise wrong

    def put_escrow(self, password):
        """This device's key into the journal, sealed by the password."""
        key = crypto.load_key(key_path(self.paths))
        if key is None:
            raise ValueError("no key")
        backend = self.backend()
        if backend is None:
            raise RuntimeError(_("sync_webdav_login_first"))
        blob = crypto.escrow_seal(key, password)
        if self.kind() == "server":  # under an id the password makes: found by it alone
            backend.escrow_put(crypto.escrow_id(password, self.cfg["url"], self._who()), blob)
        else:
            import base64
            with self._lock:  # not in the middle of a round: it may be packing the journal
                self._send(backend, blob)
                # the devices are told which password is the newest ("e"): blobs come in any
                # order, and each packs its own away only when another's is the one that
                # counts
                kid = crypto.key_id(key).hex()
                self.store.kv_set("sync.escrow_own", [kid, base64.b64encode(blob).decode()])
                at, mark = self._stamp(), self._escrow_mark(blob)
                self.store.sync_newer(f"e:{kid}", at, self.device, mark)
                self.store.sync_record({"e": mark, "kid": kid, "at": at})
            self._wake.set()
        self._keep_escrow(blob)

    def _kid(self):
        """This device's key's id, or "": whose password a mark is of — one of a key let go
        of says nothing of this key's."""
        key = crypto.load_key(key_path(self.paths))
        return crypto.key_id(key).hex() if key else ""

    @staticmethod
    def _escrow_mark(blob):
        import hashlib
        return hashlib.sha256(bytes(blob)).hexdigest()[:32]

    # ---- out and in -----------------------------------------------------------------
    def _push(self, backend, key):
        sent = 0
        new = bool(self.store.kv_get("sync.say_joined"))  # just joined: the others say so
        for _round in range(20):
            rows = self.store.sync_pending(BATCH_OPS)
            if not rows and not new:
                break
            # every batch names its device ("n"): the others' list of devices (_met)
            # …and what it syncs ("w"): the others show it — lanes travel only between
            # devices that both have sync.lane_rules (08.11); an older one sends none
            head = {"v": 1, "d": self.device, "n": self.name, "at": now_ms(),
                    "w": sorted(self.what)}
            if new:
                head["new"] = True
            self._put(backend, key, head, [op for _, op in rows])
            if new:
                self.store.kv_set("sync.say_joined", None)
                new = False
            if not rows:
                break
            self.store.sync_sent(rows[-1][0])
            sent += len(rows)
        return sent

    def _sealed(self, key, head, ops):
        """ops sealed, head (the payload but its ops) in each: [(blob, ops)], every blob
        at most MAX_BLOB — a batch that seals bigger is halved until it fits."""
        blob = crypto.seal(key, {**head, "ops": ops})
        if len(blob) <= MAX_BLOB or len(ops) < 2:
            return [(blob, ops)]
        half = len(ops) // 2
        return self._sealed(key, head, ops[:half]) + self._sealed(key, head, ops[half:])

    def _put(self, backend, key, head, ops, sealed=None):
        """ops into the journal, as few blobs as fit (MAX_BLOB; a server that takes less
        says 413: that blob halved). → the first one's place (its seq), or 0."""
        first = None
        for blob, part in sealed or self._sealed(key, head, ops):
            try:
                at = self._send(backend, blob)
                self._grew(len(blob))
            except backends.BackendError as e:
                if e.kind != "big" or len(part) < 2:
                    raise
                half = len(part) // 2
                at = self._put(backend, key, head, part[:half])
                self._put(backend, key, head, part[half:])
            first = at if first is None else first
            head = {k: v for k, v in head.items() if k != "new"}  # "joined" said once
        return first or 0

    def _send(self, backend, blob):
        """One blob of this device's into the journal. → its place (0 — not said). Places
        only grow (a server's are one row for all, packing leaves a folder's newest file):
        one not above those known before — the store was begun anew at the same address. It
        is read from its start then, and what this device knows goes in again (step)."""
        me = [backend.where, self.device]
        # [where, device, the last place, the one before it was begun anew or 0]
        mine = self.store.kv_get("sync.mine_last") or []
        last, before = mine[2:4] if mine[:2] == me else (0, 0)
        known = last
        cursor = self.store.kv_get("sync.cursor")
        rows = isinstance(cursor, int) and self.store.kv_get("sync.where") == backend.where
        if rows:  # a server
            known = max(known, cursor)
        at = backend.push(blob, self.device)
        if not at:
            return 0
        if at > known:
            # (another process of this profile may have sent and said so meanwhile)
            now = self.store.kv_get("sync.mine_last") or []
            self.store.kv_set("sync.mine_last", [
                *me, max(at, now[2] if now[:2] == me else 0), before if at <= before else 0])
            if before and at > before and at > last + 1 and not rows:
                # the numbers of before are back: a share that was away, and what was sent
                # meanwhile went into its empty mount point
                log.info("sync: number %d after %d here: all sent again", at, last)
                self._all_again()
            return at
        log.info("sync: the store was begun anew (place %d, %d known): all sent again", at,
                 known)
        self.store.kv_set("sync.mine_last", [*me, at, known])
        self.store.kv_set("sync.cursor", None)
        self.store.kv_set("sync.room_scan", None)
        self._all_again()
        return at

    ANEW_TRIES = 5  # rounds the drafts' pictures are put into a new store in

    def _put_anew(self, backend, key):
        """What a store begun anew lacks besides the snapshot (kv "sync.anew"): the key
        under its password, tried each round till it is there, and the drafts' pictures,
        ANEW_TRIES times. What fails waits for the next round: the others' news come."""
        due = self.store.kv_get("sync.anew")
        if not due:
            return
        if due["escrow"]:
            try:
                self._put_escrow_again(backend)
                due["escrow"] = False
            except backends.BackendError as e:
                if e.kind == "full":
                    raise
                log.info("sync: the key under its password not put again: %s", e)
        if due["pictures"]:
            self._media_missed = 0
            for _k, d, _at in self.store.list_drafts():
                self._send_media(backend, key, (d or {}).get("media") or ())
            due["pictures"] = due["pictures"] - 1 if self._media_missed else 0
        self.store.kv_set("sync.anew", due if due["escrow"] or due["pictures"] else None)

    def _all_again(self):
        """Everything this device knows is to go into the store once more (step)."""
        self.store.kv_set("sync.media_put", None)
        self.store.kv_set("sync.snapshot_due", True)
        self.store.kv_set("sync.anew", {"escrow": True, "pictures": self.ANEW_TRIES})

    def _grew(self, n):
        """How much this device has put into the journal since it was last packed."""
        self.store.kv_set("sync.mine_bytes", int(self.store.kv_get("sync.mine_bytes") or 0) + n)

    def state_ops(self):
        """Everything this device knows that travels, as ops — the snapshot a packed
        journal is replaced by. Each newest-wins value keeps its own time and the device
        that set it ("by"), so the snapshot never beats a newer change anywhere."""
        ops = []
        kinds = {"t": "threads", "d": "drafts"}
        for k, at, dev, value in self.store.sync_lww_rows():
            kind, _sep, name = k.partition(":")
            try:
                v = json.loads(value) if kind in ("k", "d") else value
            except ValueError:
                continue
            if kind == "k":
                if SETTINGS.get(name) in self.what:
                    ops.append({"k": name, "v": v, "at": at, "by": dev})
            elif kinds.get(kind) in self.what:
                ops.append({"t": name, "s": v, "at": at, "by": dev} if kind == "t" else
                           {"dr": name, "v": v, "at": at, "by": dev})
            elif kind == "e" and name == self._kid():
                ops.append({"e": v, "kid": name, "at": at, "by": dev})
        if "activity" in self.what:
            if self.store.kv_get("activity_seen"):
                ops.append({"as": str(self.store.kv_get("activity_seen"))})
            rows = [list(r) for r in self.store.activity_hidden_rows()]
            ops += [{"h": rows[i:i + READ_CHUNK]} for i in range(0, len(rows), READ_CHUNK)]
        if "read" in self.what:
            ids = [str(i) for i in self.store.shared_read(self.SNAPSHOT_READ)]
            ops += [{"r": ids[i:i + READ_CHUNK]} for i in range(0, len(ids), READ_CHUNK)]
        return ops

    def _compact(self, backend, key):
        """This device's journal packed, when that is worth it (see the top). → how many
        old blobs went, or 0."""
        mine = int(self.store.kv_get("sync.mine_bytes") or 0)
        can = getattr(backend, "can_compact", None)
        if mine < COMPACT_BYTES or not can or not can():
            return 0
        head, sealed = self._snapshot_blobs(key)
        size = sum(len(b) for b, _ in sealed)
        if not sealed or mine < size * COMPACT_GAIN:
            return 0
        first = self._put(backend, key, head, None, sealed)
        self.store.kv_set("sync.mine_bytes", size)
        if not first:  # the store didn't say where it went: the old ones stay
            return 0
        self._put_escrow_again(backend)
        gone = backend.compact(self.device, first)
        log.info("sync: this device's journal packed: %d old blobs gone, %d KB → %d KB",
                 gone, mine // 1024, size // 1024)
        return gone

    def _put_escrow_again(self, backend):
        """In a folder the key under a password is one of this device's files: before the
        old ones go it is put in anew, or a new device's password opens nothing — unless
        another device's password is known to be newer. (On a server it has a place of its
        own.) One put by an older fedtail, by which device nobody knows, is kept too."""
        import base64
        if self.kind() == "server":
            return
        newest = next((v for k, _at, _dev, v in self.store.sync_lww_rows()
                       if k == f"e:{self._kid()}"), None)
        kept = self.store.kv_get("sync.escrow_own")  # [the id of the key in it, the blob]
        if kept is None:
            own = self.store.kv_get("sync.escrow") if newest is None else None
        else:  # (of a key this device has no more: not put back)
            own = kept[1] if kept and kept[0] == self._kid() else None
        if not own:
            return
        blob = base64.b64decode(own)
        if newest in (None, self._escrow_mark(blob)):
            self._send(backend, blob)
        else:
            self.store.kv_set("sync.escrow_own", "")

    def _put_snapshot(self, backend, key):
        """Everything this device knows into the journal, whatever is there already."""
        head, sealed = self._snapshot_blobs(key)
        self._put(backend, key, head, None, sealed)
        self.store.kv_set("sync.mine_bytes", sum(len(b) for b, _ in sealed))
        self.store.kv_set("sync.snapshot_due", None)

    def _snapshot_blobs(self, key):
        """Everything this device knows (state_ops), sealed: (head, [(blob, ops)])."""
        head = {"v": 1, "d": self.device, "at": now_ms()}
        ops = self.state_ops()
        return head, [x for i in range(0, len(ops), BATCH_OPS)
                      for x in self._sealed(key, head, ops[i:i + BATCH_OPS])]

    def _make_room(self, backend, key):
        """The journal is full: the store said 507. Just read through (every blob of
        the others is in this store now), this device packs it — the devices silent for
        SILENT_DAYS lose their blobs (what they said is here, and in the snapshot), and
        this one's own older blobs go, its snapshot in their place. → True when the
        snapshot went in; False — a store that can't drop blobs (no `compact`)."""
        can = getattr(backend, "can_compact", None)
        cursor = self.store.kv_get("sync.cursor")
        if not can or not can() or not isinstance(cursor, int):
            return False
        self._drop_silent(backend, key, cursor)
        head, sealed = self._snapshot_blobs(key)
        try:
            first = self._put(backend, key, head, None, sealed)
        except backends.BackendError as e:
            if e.kind != "full":
                raise
            # no room even for the snapshot: this device's own blobs first — everything
            # in them is in this store, and goes back in at once — or, should that fail
            # now, at the next round (step): nobody else may have it
            self.store.kv_set("sync.snapshot_due", True)
            gone = backend.compact(self.device, cursor + 1)
            log.info("sync: the journal full: this device's %d blobs gone before its "
                     "snapshot", gone)
            self._put(backend, key, head, None, sealed)
        else:
            if first:
                backend.compact(self.device, first)
        size = sum(len(b) for b, _ in sealed)
        self.store.kv_set("sync.mine_bytes", size)
        self.store.kv_set("sync.snapshot_due", None)
        log.info("sync: the journal was full: packed, this device's part %d KB now",
                 size // 1024)
        return True

    def _has(self, op, rows):
        """Is what another device's op says in this one's snapshots (state_ops)? Not when
        its [sync] switch is off here, or was when the op came. rows: {sync_lww key: its
        time}."""
        if not isinstance(op, dict):
            return True
        for name, prefix, what in (("t", "t", "threads"), ("dr", "d", "drafts"),
                                   ("k", "k", SETTINGS.get(str(op.get("k"))))):
            if name in op:
                return what in self.what and \
                    rows.get(f"{prefix}:{op[name]}", -1) >= int(op.get("at") or 0)
        if isinstance(op.get("r"), list):
            ids = {str(i) for i in op["r"]}
            return "read" in self.what and self.store.read_set(ids) >= ids
        if "as" in op or "h" in op:
            return "activity" in self.what
        return "e" in op  # a word of a newer fedtail's isn't known here

    def _drop_silent(self, backend, key, cursor):
        """A full journal looked through (SCAN_PAGES a round, kv "sync.room_scan" keeps
        how far): a device whose newest blob is older than SILENT_DAYS and read here
        already loses its blobs — a phone set up anew is a new device, and the old one's
        journal stayed on the quota for ever. → the bytes freed."""
        scan = getattr(backend, "scan", None)
        if scan is None:
            return 0
        kept = self.store.kv_get("sync.room_scan") or {}
        after, seen = int(kept.get("after") or 0), dict(kept.get("seen") or {})
        if any(len(rec) < 4 for rec in seen.values()):  # begun by an older fedtail
            after, seen = 0, {}
        rows = {k: at for k, at, _dev, _v in self.store.sync_lww_rows()}
        more = True
        for _page in range(SCAN_PAGES):
            blobs, after, more = scan(after)
            for seq, dev, blob in blobs:
                rec = seen.setdefault(dev, [0, 0, 0, False])
                rec[0] += len(blob)
                rec[1] = max(rec[1], seq)
                try:
                    payload = crypto.unseal(key, blob)
                    at = int(payload.get("at") or 0) if isinstance(payload, dict) else 0
                    # something in it this device doesn't keep: it may be nowhere else
                    rec[3] = rec[3] or not all(self._has(op, rows)
                                               for op in payload.get("ops") or ())
                except (crypto.BadBlob, ValueError, TypeError, AttributeError):
                    at = 0  # not ours to judge: its device is never taken for silent
                rec[2] = max(rec[2], at)
            self.store.kv_set("sync.room_scan", {"after": after, "seen": seen})
            if not more:
                break
        if more:
            return 0  # the rest next round
        self.store.kv_set("sync.room_scan", None)
        cutoff = now_ms() - SILENT_DAYS * 86400 * 1000
        freed = 0
        for dev, (size, last, at, only) in seen.items():
            if dev == self.device or not dev or not at or at >= cutoff or last > cursor:
                continue
            if only:
                log.info("sync: device %s silent, but its blobs hold what isn't kept here "
                         "(a [sync] switch is off): they stay", dev)
                continue
            self.store.kv_set("sync.snapshot_due", True)  # what it said is only here now
            gone = backend.compact(dev, last + 1)
            freed += size
            log.info("sync: device %s silent since %s: its %d blobs (%d KB) gone",
                     dev, time.strftime("%Y-%m-%d", time.gmtime(at / 1000)), gone,
                     size // 1024)
        return freed

    def _pull(self, backend, key):
        if self.store.kv_get("sync.where") != backend.where:  # another store: from its start
            self.store.kv_set("sync.cursor", None)
            self.store.kv_set("sync.where", backend.where)
        cursor = self.store.kv_get("sync.cursor")
        mine = crypto.key_id(key)
        got = 0
        for _round in range(50):
            blobs, cursor, more = backend.pull(cursor, self.device)
            left = set(self.store.kv_get("sync.left_keys") or ())
            for blob in blobs:
                if crypto.is_escrow(blob):  # the key under a password: kept, for a new device
                    self._keep_escrow(blob)
                    continue
                try:
                    kid = crypto.blob_key_id(blob)
                    if kid != mine:
                        if kid.hex() not in left:  # a key let go of on purpose: silent
                            self._problem("other_key", _("sync_other_key"))
                        continue
                    payload = crypto.unseal(key, blob)
                except crypto.BadBlob as e:
                    log.warning("sync: a blob skipped: %s", e)
                    continue
                if isinstance(payload, dict) and payload.get("d") != self.device:
                    got += self.apply(payload)
            self.store.kv_set("sync.cursor", cursor)
            if not more:
                self.store.kv_set("sync.reading_back", None)  # read through: news from now
                break
        return got

    def apply(self, payload):
        """Another device's batch → this store. → how many ops it carried."""
        reads, threads, lanes, hidden, drafts, tiles = [], [], [], [], [], False
        people = False
        seen_to = None  # how far events are seen elsewhere, when further than here
        sender = str(payload.get("d") or "")
        self._met(sender, payload.get("n"), payload.get("new") is True, payload.get("w"))
        seen = 0
        for op in payload.get("ops") or []:
            if not isinstance(op, dict):
                continue
            try:
                seen = max(seen, int(op.get("at") or 0))
            except (TypeError, ValueError):
                op["at"] = 0
            # a snapshot carries values other devices set: each with its own
            by = op.get("by")
            device = by if isinstance(by, str) and by else sender
            if isinstance(op.get("r"), list):
                if "read" in self.what:
                    reads += [str(i) for i in op["r"] if isinstance(i, (str, int))]
            elif isinstance(op.get("t"), str) and op.get("s") in THREAD_STATES:
                if "threads" in self.what and self.store.sync_newer(
                        f"t:{op['t']}", int(op.get("at") or 0), device, op["s"]):
                    threads.append((op["t"], op["s"], int(op.get("at") or 0)))
            elif op.get("k") in SETTINGS and "v" in op:
                if SETTINGS[op["k"]] in self.what and self._setting_ok(op["k"], op["v"]) and \
                        self.store.sync_newer(f"k:{op['k']}", int(op.get("at") or 0), device,
                                              json.dumps(op["v"])):
                    self.store.kv_set(op["k"], op["v"])
                    if op["k"] in LANE_KEYS:
                        lanes.append(op["k"])
                    elif op["k"] in PEOPLE_KEYS:
                        people = True
                    elif op["k"] == "pinned_tiles":
                        tiles = True
            elif isinstance(op.get("e"), str):  # whose password is the newest
                kid = self._kid()
                if kid and op.get("kid") == kid:
                    self.store.sync_newer(f"e:{kid}", int(op.get("at") or 0), device,
                                          op["e"][:64])
            elif isinstance(op.get("as"), str):
                if "activity" in self.what and op["as"] > (self.store.kv_get("activity_seen")
                                                           or ""):
                    self.store.kv_set("activity_seen", op["as"])
                    seen_to = op["as"]
            elif isinstance(op.get("h"), list):
                if "activity" in self.what:
                    hidden += [tuple(str(x) for x in r) for r in op["h"]
                               if isinstance(r, list) and len(r) == 3]
            elif isinstance(op.get("dr"), str) and "v" in op:
                v = op["v"]
                if "drafts" in self.what and (v is None or isinstance(v, dict)) and \
                        self.store.sync_newer(f"d:{op['dr']}", int(op.get("at") or 0), device,
                                              json.dumps(v)):
                    self._apply_draft(op["dr"], v, int(op.get("at") or 0))
                    drafts.append(op["dr"])
        if reads:
            fresh = list(set(reads) - self.store.read_set(reads))
            # every one of them the user's (somewhere): carried on in this device's
            # snapshots too, even the ones read here already by fedtail itself
            self.store.mark_read(reads, shared=True)
            if fresh:
                shares = getattr(self.core, "with_shares", None)  # their boosts' cards too
                self.core.emit("read_changed", shares(fresh) if shares else fresh)
        for root, state, at in threads:
            if not self._apply_thread(root, state):
                self._thread_todo(root, state, at)
        if seen:  # what I do from now on is newer than anything I've seen, whatever
            with self._lock_at:  # the clocks of the devices say (a logical clock)
                self._last_at = max(self._last_at, min(seen, now_ms() + 86_400_000))
        if lanes:
            try:
                self.core.apply_lanes_state(lanes)
            except Exception as e:  # noqa: BLE001 — the rest of the batch is applied
                log.warning("sync: lanes %s: %s", lanes, e)
        if tiles:
            self.core.emit("tiles_changed", self.store.kv_get("pinned_tiles", []))
        if people:
            changed = getattr(self.core, "_people_changed", None)
            if changed is not None:
                changed()
        if hidden and self.store.activity_hide_known(hidden):
            self.core.emit("activity_updated", None)
        if drafts:
            self.core.emit("drafts_changed", drafts)
        if seen_to:
            self.core.emit("activity_seen", seen_to)
        return len(reads) + len(threads) + len(lanes) + int(tiles) + len(hidden) + \
            len(drafts) + int(bool(seen_to))

    def _apply_thread(self, root, state):
        """Another device's state of a thread done here. → False: not now (no network, the
        server busy) — to be tried again; a thread the server no longer has is done with."""
        try:
            self.core.apply_thread_state(root, state)
        except Exception as e:  # noqa: BLE001 — one thread mustn't stop the rest
            log.warning("sync: thread %s → %s: %s", root, state, e)
            return getattr(e, "status", None) in (404, 410)
        return True

    def _thread_todo(self, root, state, at):
        todo = [t for t in self.store.kv_get("sync.threads_todo") or () if t[0] != root]
        todo.append([root, state, at, now_ms()])
        self.store.kv_set("sync.threads_todo", todo[-THREADS_TODO:])

    def _threads_again(self):
        """The thread states that couldn't be done when they came, once more — unless
        something newer was said of the thread since, here or elsewhere. The first that
        fails again ends it till the next round, and waits behind the others then."""
        todo = self.store.kv_get("sync.threads_todo") or []
        if not todo:
            return
        if "threads" not in self.what:  # turned off since: what is set here isn't recorded
            self.store.kv_set("sync.threads_todo", [])
            return
        now = {k: (at, value) for k, at, _dev, value in self.store.sync_lww_rows()
               if k.startswith("t:")}
        while todo:
            root, state, at, since = todo.pop(0)
            if now.get(f"t:{root}") != (at, state) or \
                    now_ms() - since > THREADS_DAYS * 86_400_000:
                continue
            if not self._apply_thread(root, state):
                todo.append([root, state, at, since])
                break
        self.store.kv_set("sync.threads_todo", todo)

    def _apply_draft(self, key, value, at):
        """Another device's version (of `at`) of a draft, with its pictures fetched. Those
        it says were taken out leave the draft here too, unless put in here later; any
        other this device has in it stays."""
        if value is None:
            self.store.delete_draft(key)
            self._draft_gone(None, key, at)  # our copies of its pictures
            return
        value = dict(value)
        refs, said = self._refs_ok(value.pop("media_refs", None)), value.pop("media_out", None)
        names = {r["ref"] for r in refs}
        said = {n: min(t, at) for n, t in list(said.items())[:self.PICS_KEEP]
                if backends._MEDIA_NAME.match(n) and type(t) is int and n not in names} \
            if isinstance(said, dict) else {}
        mine = [list(m) for m in (self.store.get_draft(key) or {}).get("media") or ()
                if isinstance(m, (list, tuple)) and m]
        was = self._pics(key)
        paths = {str(m[0]) for m in mine}
        held = {n: v for n, v in was["held"].items() if v[0] in paths}
        since = {**{r["ref"]: t for r, t in was["more"]}, **{n: v[1] for n, v in held.items()}}
        gone = {n for n, t in said.items() if t > since.get(n, -1)}
        media, more = [], []
        for r in refs:
            path = held[r["ref"]][0] if r["ref"] in held else \
                self._fetch_media(r["ref"], r["ext"])
            if path is None:
                more.append([r, since.get(r["ref"], at)])
                continue
            held.setdefault(r["ref"], [path, at])
            item = [path, str(r.get("desc") or "")]
            if r.get("focus") is not None:
                item.append(r["focus"])
            media.append(item)
        out = {held.pop(n)[0] for n in gone if n in held} - {v[0] for v in held.values()}
        there = {m[0] for m in media}
        media += [m for m in mine if str(m[0]) not in there | out]
        self.store.save_draft(key, {**value, "media": media})
        more += [m for m in was["more"] if m[0]["ref"] not in {*names, *gone, *held}]
        stay = {*names, *held, *(m[0]["ref"] for m in more)}
        outs = {**was["out"], **{n: max(t, was["out"].get(n, 0)) for n, t in said.items()}}
        self._pics_set(key, held, {n: t for n, t in outs.items() if n not in stay}, more)
        had = (self.store.kv_get("sync.draft_media") or {}).get(key) or []
        self._drop_media(None, self._draft_refs(  # our copies of those taken out
            key, [n for n in dict.fromkeys([*names, *had]) if n not in gone]))

    @staticmethod
    def _setting_ok(key, value):
        """Only the shapes app.py keeps: lists of ids or names; a list of tag groups;
        the lanes' settings (Core.LANE_RULES: a table of them)."""
        if key == "lane_rules":
            return isinstance(value, dict) and isinstance(value.get("custom", []), list) \
                and isinstance(value.get("enabled", []), list)
        if key == "nostr_backup":  # {"npub": …, "ncryptsec": …}, or None (taken off)
            return value is None or (isinstance(value, dict) and str(
                value.get("ncryptsec", "")).startswith("ncryptsec1"))
        if key in ("people_aliases", "people_colors"):
            return isinstance(value, dict) and all(isinstance(k, str) and isinstance(v, str)
                                                   for k, v in value.items())
        if not isinstance(value, list):
            return False
        if key == "tag_groups":
            return all(isinstance(g, dict) for g in value)
        return all(isinstance(x, str) for x in value)

    # ---- for `fedtail sync status` ---------------------------------------------------
    def _met(self, device, name, new, what=None):
        """Another device's batch: kept among the known ones with its name (an older
        fedtail sends none) and what it syncs (`what`, WHAT's words; None — not said);
        one that says it has just joined — said in Activity, unless this is the journal
        read from its start (a join: old news)."""
        if not device or device == self.device:
            return
        known = dict(self.store.kv_get("sync.devices") or {})
        name = str(name or "").strip()[:60] if isinstance(name, str) else ""
        what = sorted(w for w in what if w in WHAT) if isinstance(what, list) else None
        had = known.get(device)
        if had is not None and (not name or had.get("name") == name) and not new and \
                (what is None or had.get("what") == what):
            return
        known[device] = {"name": name or (had or {}).get("name", ""),
                         "at": (had or {}).get("at") or now_iso()}
        if what is not None or (had or {}).get("what") is not None:
            known[device]["what"] = what if what is not None else (had or {}).get("what")
        self.store.kv_set("sync.devices", known)
        # the journal read from its start after a key was taken: the others' "joined"
        # there is old news
        if new and not self.store.kv_get("sync.reading_back"):
            joined(self.core, device, known[device]["name"])

    def status(self):
        key = crypto.load_key(key_path(self.paths))
        login = "invite" if load_invite(self.paths) else ""
        if self.kind() == "webdav":
            login = self.cfg.get("webdav_user", "") if load_webdav(self.paths) else ""
        return {"backend": self.kind(),
                "where": self.where(),
                "login": login,
                "device": self.device,
                "key": crypto.key_id(key).hex() if key else "",
                "pending": self.store.sync_pending_count(),
                "last": self.store.kv_get("sync.last") or {}}


# ---- what `fedtail sync …` asks of a Core (app.py passes these through) -----------------

def shown_key(core):
    """The key as text, or None (not made yet)."""
    key = crypto.load_key(key_path(core.paths))
    return crypto.key_text(key) if key else None


def _key_lock(core):
    """The lock a round holds (Sync._lock): changing the key waits for the round."""
    import contextlib
    sync = getattr(core, "sync", None)
    return sync._lock if sync is not None else contextlib.nullcontext()


def _take(core, key):
    """This device's key from now on: the journal read from its start with it; the key
    it had before (if any) let go of — its old blobs pass silently."""
    with _key_lock(core):
        return _take_locked(core, key)


def _take_locked(core, key):
    old = crypto.load_key(key_path(core.paths))
    if old is not None and old != key:
        left = list(core.store.kv_get("sync.left_keys") or [])
        if crypto.key_id(old).hex() not in left:
            core.store.kv_set("sync.left_keys", (left + [crypto.key_id(old).hex()])[-20:])
    if old is not None and old != key:  # what lies under a password here is the old key
        core.store.kv_set("sync.escrow_own", "")
    crypto.save_key(key_path(core.paths), key)
    core.store.kv_set("sync.cursor", None)  # the journal from its start, with this key
    core.store.kv_set("sync.reading_back", True)  # …its old "joined" are no news
    if old != key:  # joined (or started) sync: said here, and to the others by its hello
        sync = getattr(core, "sync", None)
        core.store.kv_set("sync.say_joined", True)  # the next batch tells the others
        if sync is not None:
            joined(core, sync.device, sync.name)
    return crypto.key_id(key).hex()


# ---- the devices: their names, and "joined" in Activity -------------------------------

def device_name(cfg):
    """This device's name for the others: sync.device_name, else the system and the
    machine's name — a phone's model (diag knows it from the app)."""
    name = str(cfg.get("device_name") or "").strip()
    if name:
        return name[:60]
    import platform

    from ... import diag
    phone = diag.device().get("device")
    if phone:
        return f"Android · {phone}"[:60]
    system = {"Darwin": "macOS"}.get(platform.system(), platform.system()) or "?"
    return f"{system} · {platform.node() or '?'}"[:60]


def joined(core, device, name):
    """A device joined sync — this one or another: a row of Activity, "<name> — joined
    sync". Two of one name: a bit of the id after it. No switch to keep it quiet, on
    purpose (the author's word, 02.11): a device nobody expected reading the journal is
    exactly what it must tell."""
    from ..store import LOCAL_EVENT
    store = core.store
    known = store.kv_get("sync.devices") or {}
    sync = getattr(core, "sync", None)
    names = [v.get("name") for d, v in known.items() if d != device]
    if sync is not None and sync.device != device:
        names.append(sync.name)
    shown = name or _("sync_device_unnamed")
    if name and name in names:
        shown = f"{name} ({device[:4]})"
    row = {"id": f"{LOCAL_EVENT}device:{device}", "type": "fedtail.device",
           "account": raw.account(f"device:{device}", "", shown, shown),
           "created_at": now_iso()}
    if store.activity_put([row]):
        log.info("sync: a device joined: %s", shown)
        core.emit("activity_updated", 1)
        lanes_in = {c.name: [] for c in core._event_lanes()}
        if lanes_in:
            core.emit("lanes_updated", lanes_in)


def join(core, text):
    """Take the account's key from another device. → its id (hex). ValueError: not one."""
    return _take(core, crypto.key_from_text(text))


def take_escrow(core, password):
    """The key out of the journal with its password. → its id. ValueError: no such
    blob in the journal; BadBlob: the password is wrong."""
    sync = core.sync
    if sync is None:
        raise ValueError("no key in the journal")
    return _take(core, sync.open_escrow(password))


def first_key(core):
    """The first device of the account: its key made now. ValueError when the journal
    holds another device's entries already (then this one joins, it doesn't start)."""
    sync = core.sync
    if sync is None:
        raise RuntimeError("sync is off")
    with sync._lock:  # the round can't make its own meanwhile
        return _first_key_locked(core, sync)


def _first_key_locked(core, sync):
    if crypto.load_key(key_path(core.paths)) is not None:
        return crypto.key_id(crypto.load_key(key_path(core.paths))).hex()
    if not crypto.available():
        raise crypto.CryptoMissing("no cryptography")
    if sync.kind() != "server":  # a server's journals are found by their keys: nothing
        backend = sync.backend()  # to look at before there is one
        if backend is None:
            raise RuntimeError(_("sync_webdav_login_first"))
        blobs, _cur, _more = backend.pull(None, sync.device)
        if [b for b in blobs if not crypto.is_escrow(b)]:
            raise ValueError("a journal is there already")
    return _take(core, crypto.new_key())


def fresh_key(core):
    """A new key for the account (the old one isn't at hand): the journal's blobs of the
    other key are let go of — they pass silently from now on. → the new key's id."""
    sync = core.sync
    left = list(core.store.kv_get("sync.left_keys") or [])
    if sync is not None and sync.kind() != "server":  # a server: a new key, a new journal
        backend = sync.backend()
        cursor = None
        for _round in range(200) if backend is not None else ():
            blobs, cursor, more = backend.pull(cursor, sync.device)
            for b in blobs:
                if not crypto.is_escrow(b):
                    try:
                        kid = crypto.blob_key_id(b).hex()
                    except crypto.BadBlob:
                        continue
                    if kid not in left:
                        left.append(kid)
            if not more:
                break
    core.store.kv_set("sync.left_keys", left[-20:])
    core.store.kv_set("sync.escrow", None)  # it held the old key
    core.store.kv_set("sync.escrows", None)
    core.store.kv_set("sync.escrow_own", "")
    return _take(core, crypto.new_key())
