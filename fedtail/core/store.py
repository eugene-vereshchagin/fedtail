"""Per-profile SQLite state: cached statuses, lane items, read marks, drafts.

One connection shared by all threads, serialised with a lock. Every
method is a short transaction, so contention is negligible.
"""

import contextlib
import copy
import hashlib
import json
import logging
import sqlite3
import threading
import time
import weakref
from datetime import UTC, datetime
from pathlib import Path

from .proto import raw

log = logging.getLogger(__name__)
# the ids of the events fedtail writes into Activity itself (what I did: "I followed…"),
# never the server's: no fetch goes on from them, they count as nothing new
LOCAL_EVENT = "fedtail:"
# …and of those among them that are what I did myself: no unread number for them
MINE_EVENT = LOCAL_EVENT + "mine:"

SCHEMA_VERSION = 6
GC_CHUNK = 2000  # rows deleted, pages freed per short step of Store.gc
# first_seen's source for fedtail as a whole: where a post came first into any lane
# (feed.repeat_across_lanes)
EVERYWHERE = "*"

SCHEMA = """
CREATE TABLE IF NOT EXISTS statuses (
    id         TEXT PRIMARY KEY,
    data       TEXT NOT NULL,
    created_at TEXT NOT NULL
);
-- an entry of a source: home/local/mine use status ids, mentions use notification ids
CREATE TABLE IF NOT EXISTS items (
    source    TEXT NOT NULL,
    item_id   TEXT NOT NULL,
    status_id TEXT NOT NULL,
    sort      TEXT NOT NULL,
    PRIMARY KEY (source, item_id)
);
CREATE INDEX IF NOT EXISTS items_sort ON items (source, sort);
CREATE INDEX IF NOT EXISTS items_status ON items (status_id);
CREATE TABLE IF NOT EXISTS read (
    status_id TEXT PRIMARY KEY
);
-- the read marks that travel (sync): made by the user here or another device's — not
-- the ones fedtail makes itself (the first run's "all read", history, my own posts)
CREATE TABLE IF NOT EXISTS read_shared (
    status_id TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS missing (
    status_id TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS drafts (
    key     TEXT PRIMARY KEY,
    data    TEXT NOT NULL,
    updated TEXT NOT NULL
);
-- short names for posts, like #k7q on Point. Before 0.18 a counter of this profile
-- (kept: names already given stay theirs); since, derived from the post's id
-- (short_ids: the full 8-character code, shown cut to 5 or more) — the same post has
-- the same name on every device of the account, without asking anyone
CREATE TABLE IF NOT EXISTS aliases (
    n         INTEGER PRIMARY KEY AUTOINCREMENT,
    status_id TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS short_ids (
    code      TEXT PRIMARY KEY,
    status_id TEXT NOT NULL
);
-- sync between devices (core/sync): what this device did and hasn't sent yet, and
-- when each thread's state was last set (and by which device) — the newest wins
CREATE TABLE IF NOT EXISTS sync_out (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    op  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_lww (
    key    TEXT PRIMARY KEY,
    at     INTEGER NOT NULL,
    device TEXT NOT NULL,
    value  TEXT NOT NULL
);
-- threads followed like on Point: new comments anywhere in them come to "Subscriptions"
CREATE TABLE IF NOT EXISTS subs (
    root_id       TEXT PRIMARY KEY,
    since         TEXT NOT NULL,     -- only comments newer than this are news
    last_activity TEXT NOT NULL,     -- quiet threads stop being checked after a while
    checked       TEXT NOT NULL DEFAULT '',
    auto          INTEGER NOT NULL DEFAULT 0
);
-- posts already known in a followed thread
CREATE TABLE IF NOT EXISTS sub_members (
    status_id TEXT PRIMARY KEY,
    root_id   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sub_members_root ON sub_members (root_id);
-- a comment's number in its thread, as on Point (#post/N): given once, kept — the order
-- the comments were first seen in (a whole thread's first look: by their time)
CREATE TABLE IF NOT EXISTS comment_numbers (
    status_id TEXT PRIMARY KEY,
    root_id   TEXT NOT NULL,
    n         INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS comment_numbers_root ON comment_numbers (root_id);
-- threads the user left: automatic subscription never brings them back
CREATE TABLE IF NOT EXISTS unsubs (
    root_id TEXT PRIMARY KEY
);
-- threads muted here because the server can't (or as well): their mentions never come
CREATE TABLE IF NOT EXISTS quiet_threads (
    root_id TEXT PRIMARY KEY
);
-- posts known to be in a left or muted thread, to tell its new mentions by their parent
CREATE TABLE IF NOT EXISTS left_members (
    status_id TEXT PRIMARY KEY,
    root_id   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS left_members_root ON left_members (root_id);
-- favourites, boosts, new followers: who did what to which of my posts
CREATE TABLE IF NOT EXISTS activity (
    id         TEXT PRIMARY KEY,   -- notification id
    type       TEXT NOT NULL,
    account    TEXT NOT NULL,      -- JSON of who did it
    status_id  TEXT,
    sort       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS activity_sort ON activity (sort);
-- where a post first came into a source, as itself or boosted: a later boost of it is a
-- repeat (feed.repeat_boosts). item_id "" — it came boosted when already read. Source "*"
-- (EVERYWHERE): where it came first into fedtail at all (feed.repeat_across_lanes).
CREATE TABLE IF NOT EXISTS first_seen (
    source  TEXT NOT NULL,
    real_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    PRIMARY KEY (source, real_id)
);
CREATE TABLE IF NOT EXISTS kv (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


_B36 = "0123456789abcdefghijklmnopqrstuvwxyz"
_LETTERS = "abcdefghijklmnopqrstuvwxyz"


def alias_text(n):
    """1 → 'a00', 2 → 'a01', … 'zzz', then 'a000' …: a letter, then base-36."""
    k, length = n - 1, 3
    while k >= 26 * 36 ** (length - 1):
        k -= 26 * 36 ** (length - 1)
        length += 1
    head, rest = divmod(k, 36 ** (length - 1))
    tail = ""
    for _ in range(length - 1):
        rest, r = divmod(rest, 36)
        tail = _B36[r] + tail
    return _LETTERS[head] + tail


def alias_number(text):
    text = (text or "").lower().lstrip("#")
    if len(text) < 3 or text[0] not in _LETTERS or any(c not in _B36 for c in text):
        return None
    k = sum(26 * 36 ** (length - 1) for length in range(3, len(text)))
    v = _LETTERS.index(text[0])
    for c in text[1:]:
        v = v * 36 + _B36.index(c)
    return k + v + 1


SHORT_LEN = 5  # a derived name shows this many characters (more when two would clash)
CODE_LEN = 8   # what is kept: a letter and seven base-36 digits, 2·10¹² names
ALIAS_CACHE_MAX = 50000  # aliases kept in memory for drawing; past it, made anew


def short_code(status_id):
    """The post's derived name, full length: a letter, then base-36 digits of a hash of
    its id. Every device of an account knows a post by the same id, so by the same name.
    Its first SHORT_LEN characters are what a card shows; 5 is already longer than the
    counter's 3–4 ever reached, so old and new names never mix up."""
    v = int.from_bytes(hashlib.sha256(str(status_id).encode()).digest()[:12], "big")
    v, head = divmod(v, 26)
    tail = ""
    for _ in range(CODE_LEN - 1):
        v, r = divmod(v, 36)
        tail += _B36[r]
    return _LETTERS[head] + tail


def now_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def sort_key(created_at, item_id):
    """Chronological key that also works across id formats (ULID / snowflake)."""
    return f"{created_at or ''}|{str(item_id).rjust(32, '0')}"


LATE = "|late"  # a sort key's tail: placed by when it came, not when it was written


def late_key(arrived, item_id, end=None):
    """The sort key of a post that came late (feed.late_at_end): right after `end` — the
    sort key of what was last in the lane when it came — not hours back among what was
    read (27.11). Placed by when it came instead, a post written after it but delivered
    later (the same held-up server's next boosts, brought by "newer than the newest")
    stood above it, by its own time: the lane jumbled. `arrived` (ISO) rides along for
    its card ("came late, at …"). The tail keeps it out of the server's place to page
    from (newest_item, oldest_item)."""
    place = (end or arrived or "").split("|")[0]
    # "~" after every id's and time's character: it follows what it came after, and of
    # two placed after the same post the one that came later goes below
    return f"{place}|~{arrived or ''}|{str(item_id).rjust(32, '0')}{LATE}"


def late_arrival(key):
    """When a late post came (ISO), from its sort key (late_key; the 27.11 one-day form
    "came|~id|late" too)."""
    parts = key.split("|")
    return parts[1][1:] if len(parts) == 4 else parts[0]


HIDDEN_KEEP = 2000  # notifications hidden by hand, remembered
GROUPS_KEEP = 2000  # the server's notification groups: key → the row standing for it



class Frozen(dict):
    """A stored status as parsed once and shared by every lane, thread and card that
    reads it (Store._parse: one object per post for the whole program, not one per lane).
    Shared, so read-only: whoever wants to change one copies it first — `dict(st)`,
    `{**st, …}`, `copy.deepcopy(st)` give plain dicts."""

    __slots__ = ()

    def _readonly(self, *_a, **_k):
        raise TypeError("a stored status is shared: copy it (dict(st)) to change it")

    __setitem__ = __delitem__ = __ior__ = _readonly
    update = setdefault = pop = popitem = clear = _readonly

    def __copy__(self):
        return dict(self)

    def __deepcopy__(self, memo):
        return copy.deepcopy(dict(self), memo)

    def __reduce__(self):
        return (dict, (dict(self),))


class Stored(Frozen):
    """The top of a stored status (Store._parse): weakly mapped by its id, with the hash
    of the text it was parsed from."""

    __slots__ = ("__weakref__", "_text_hash")


CORRUPT, NOTADB = 11, 26  # SQLite's primary result codes
CHECK = ".check"  # state.db.check: damage met while running, looked for at the next start


def is_damage(e):
    """Does this error say the file itself is damaged (not locked, not a full disk)?"""
    return isinstance(e, sqlite3.DatabaseError) and \
        (getattr(e, "sqlite_errorcode", None) or 0) & 0xff in (CORRUPT, NOTADB)


class Store:
    def note_damage(self, e):
        """Damage met while running, in any thread: the next start checks the whole file
        and repairs it (core/store_repair.py)."""
        if self._damage_noted or not is_damage(e):
            return
        self._damage_noted = True
        log.error("store: the file is damaged (%s): repaired at the next start", e)
        try:
            Path(f"{self.path}{CHECK}").touch()
        except OSError as err:
            log.warning("store: %s", err)

    def __init__(self, path):
        self._damage_noted = False
        try:
            self._open(path)
        except BaseException:  # a damaged file (store_repair.py): let go of, to be moved
            for db in (getattr(self, "db", None), getattr(self, "_rdb", None)):
                if db is not None:
                    db.close()
            raise

    def _open(self, path):
        self.me_id = None  # set once connected: my own posts go in as read
        self.own_read = True  # read.own_posts: false — they come in unread like any other
        self.path = path
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA busy_timeout=5000")
        # before WAL: switching the journal writes the file's header, and a new file's
        # vacuum mode is fixed then — every new state.db was VACUUMed at once (13.12)
        self.db.execute("PRAGMA auto_vacuum=INCREMENTAL")
        self.db.execute("PRAGMA journal_mode=WAL")
        # bumped on every change, so callers can cache what they derive from the store
        self.items_version = {}
        self.status_version = 0
        self._posts_version = {}  # source → bumped when a post in it changed (posts_version)
        self._posts_all = 0  # …and this one when any may have (a post deleted, gc…)
        self._around = 0  # …and this one when what stands over a stored post did (around_version)
        # status id → its Stored form, while anyone holds it (weak: a post no lane, thread
        # or card keeps goes with the last of them)
        self._parsed = weakref.WeakValueDictionary()
        # posts I deleted in this run: a round, a thread asked for before that may still
        # bring one, and put it back into every lane for good (the lab of 26.12)
        self._gone = set()
        self.quiet_version = 0  # …and this by every thread muted here or let speak
        self.read_version = 0  # bumped by every read mark (Core caches unread counts by it)
        # every read mark, in memory: the sidebar counts every lane after each read mark
        # and asking SQLite for thousands of ids each time froze the window (413 ms on a
        # real profile); None — read from the table at the next question
        self._read = None
        self._data_version = None  # SQLite's count of others' commits, as last seen
        self._tags = None  # {lowercase name: [name as seen, how often]}, built on demand
        self._people = None  # {lowercase acct: [acct, display name, how often]}, the same way
        # reads have a connection of their own: WAL lets them go on while a poll writes, so
        # the window asking for a lane's posts never waits for a round's transaction (the
        # freezes on the store's lock); a read inside a write stays on the writer's own
        self._rdb = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._rdb.execute("PRAGMA busy_timeout=5000")
        self._rlock = threading.RLock()
        self.db.execute("PRAGMA synchronous=NORMAL")
        # the WAL goes into the file in the background (_behind), not by whichever
        # commit crosses SQLite's 1000 pages: that one waits for the disk's fsync, and it
        # was the window's — 21 s frozen on a lane's place saved while the disk was busy
        # (29.10)
        self.db.execute("PRAGMA wal_autocheckpoint=0")
        self._soon = {}  # kv to write, by the background (kv_set_soon)
        # short codes given to posts on screen and not in the file yet: written by the
        # background too — the window drew cards waiting for the store's lock to note
        # them (6.6 s behind a clean-up, 02.12); status id → code
        self._codes_soon = {}
        # status id → alias given in this run: a lane drawn again asks the file only for
        # posts new to it (a lane of bots read its whole length between two frames,
        # 0.3 s, 16.12); an entry goes when a new code begins as it does (it grows then)
        self._alias_cache = {}
        self._alias_gen = 0
        self.kv_changes = {}  # key → times kv_set: who caches by a kv value knows it moved
        # drafts saved (or deleted: None) while a write held the lock: key → (json, time)
        self._drafts_soon = {}
        self._wake = threading.Event()
        self._behind_thread = None
        # a new file frees its pages as it goes (an old one is converted in _migrate)
        self.db.execute("PRAGMA auto_vacuum=INCREMENTAL")
        with self.lock:
            self.db.executescript(SCHEMA)
            self._migrate()
        self._private(path)
        self.behind()  # the WAL is checkpointed only there now: from the start

    @staticmethod
    def _private(path):
        """The database holds direct messages and what was read: the owner's only, like
        auth.json — not left to the umask (0644) and the folder's 0700 alone."""
        import os
        if os.name == "nt":
            return
        for p in (str(path), f"{path}-wal", f"{path}-shm"):
            try:
                os.chmod(p, 0o600)
            except OSError:
                pass

    def _migrate(self):
        """Bring an older state.db up to date in place; never loses data."""
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(statuses)")}
        if "reply_to" not in cols:  # v2: who answers whom, for "you replied"
            self.db.execute("ALTER TABLE statuses ADD COLUMN reply_to TEXT")
            self.db.execute("ALTER TABLE statuses ADD COLUMN author TEXT")
            self.db.execute(
                f"UPDATE statuses SET reply_to = json_extract(data, '{raw.SQL_REPLY_TO}'), "
                f"author = json_extract(data, '{raw.SQL_AUTHOR_ID}')")
        self.db.execute("CREATE INDEX IF NOT EXISTS statuses_reply_to ON statuses (reply_to)")
        # my own posts, found fast: my direct messages go into "Direct" (app._carry_my_direct)
        self.db.execute("CREATE INDEX IF NOT EXISTS statuses_author ON statuses (author)")
        if "touched" not in cols:  # v5: when a post was last stored, for gc()'s grace time
            self.db.execute("ALTER TABLE statuses ADD COLUMN touched TEXT NOT NULL DEFAULT ''")
            self.db.execute("UPDATE statuses SET touched=?", (now_iso(),))
        schema = self.kv_get("schema") or SCHEMA_VERSION
        if schema < 3:
            self._rename_lanes()
        if schema < 4:
            self._fill_first_seen()
        if schema < 6:
            self._fill_first_seen_everywhere()
        self.kv_set("schema", SCHEMA_VERSION)
        cur = self.db.execute("PRAGMA auto_vacuum")
        mode = cur.fetchone()[0]
        cur.close()  # done with now: not when the cursor happens to be freed
        if mode != 2:
            # once: an older file learns to give freed pages back (gc() → incremental_vacuum)
            log.info("store: converting to incremental vacuum (once; may take a while)")
            self.db.execute("PRAGMA auto_vacuum=INCREMENTAL")
            try:
                self.db.execute("VACUUM")
            except sqlite3.OperationalError as e:
                # "SQL statements in progress": a cursor still held somewhere (13.12: the
                # leaks census held every object for a moment — the start failed and the
                # phone showed its error screen); the conversion waits for the next start
                log.warning("store: vacuum put off to the next start: %s", e)

    def _fill_first_seen(self):
        """v4: for what is stored already, the oldest entry of each post in a source
        is its first coming (inserted oldest first: OR IGNORE keeps that one)."""
        self.db.execute(
            "INSERT OR IGNORE INTO first_seen (source, real_id, item_id) "
            f"SELECT i.source, COALESCE(json_extract(s.data, '{raw.SQL_BOOSTED_ID}'), s.id), "
            "i.item_id "
            "FROM items i JOIN statuses s ON s.id = i.status_id ORDER BY i.sort ASC")

    def _fill_first_seen_everywhere(self):
        """v6: where each stored post came first into fedtail as a whole — its oldest
        entry in any source."""
        self.db.execute(
            "INSERT OR IGNORE INTO first_seen (source, real_id, item_id) "
            f"SELECT ?, COALESCE(json_extract(s.data, '{raw.SQL_BOOSTED_ID}'), s.id), "
            "i.item_id FROM items i JOIN statuses s ON s.id = i.status_id "
            "ORDER BY i.sort ASC", (EVERYWHERE,))

    def _rename_lanes(self):
        """v3: lanes got the names they show ("people" is "home"…); what the window
        remembered about them — the lane open, the columns, the choices over a lane —
        follows them."""
        from .lanes import RENAMED, canonical
        lane = self.kv_get("ui.lane")
        if lane in RENAMED:
            self.kv_set("ui.lane", canonical(lane))
        cols = self.kv_get("ui.columns")
        if isinstance(cols, list):
            self.kv_set("ui.columns", [canonical(x) for x in cols])
        for kind in ("unread_only", "conversations", "posts_only"):
            for old, new in RENAMED.items():
                value = self.kv_get(f"ui.{kind}.{old}")
                if value is not None:
                    self.kv_set(f"ui.{kind}.{new}", value)
                    self.db.execute("DELETE FROM kv WHERE key=?", (f"ui.{kind}.{old}",))

    closed = False  # after close(): what still comes (a late event) knows to stop

    def close(self):
        t = self._behind_thread
        self.closed = True
        self._wake.set()
        if t is not None and t is not threading.current_thread():
            t.join(5)
        with self.lock, self._rlock:
            try:
                self._write_soon()
            except sqlite3.Error as e:
                log.warning("store: the last states not written: %s", e)
            self.db.close()
            self._rdb.close()

    # ---- the background: kv written soon, the WAL checkpointed --------------------
    BEHIND_S = 20  # the WAL into the file this often, at most

    def _behind(self):
        """Its own thread, started by the first kv_set_soon or the poll (behind()):
        the pending kv written, the WAL checkpointed — on a connection of its own, so
        the disk's fsync keeps no one else waiting."""
        ckpt = None
        try:
            while not self.closed:
                self._wake.wait(self.BEHIND_S)
                self._wake.clear()
                if self.closed:
                    break
                with self.lock:
                    if self.closed:
                        break
                    try:
                        self._write_soon()
                    except sqlite3.Error as e:  # a full disk: kept, the next turn's
                        log.warning("store: not written yet: %s", e)
                if ckpt is None:
                    try:
                        ckpt = sqlite3.connect(str(self.path), check_same_thread=False,
                                               isolation_level=None)
                        ckpt.execute("PRAGMA busy_timeout=5000")
                    except sqlite3.Error as e:  # the file gone (its folder removed): wait
                        log.debug("store: checkpoint connection: %s", e)
                        if ckpt is not None:
                            ckpt.close()
                        ckpt = None
                        continue
                try:
                    ckpt.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchall()
                except sqlite3.Error as e:  # busy: next time
                    log.debug("store: checkpoint: %s", e)
        finally:
            if ckpt is not None:
                ckpt.close()

    def behind(self):
        """The background thread running (idempotent)."""
        t = self._behind_thread
        if (t is None or not t.is_alive()) and not self.closed:
            self._behind_thread = threading.Thread(target=self._behind, daemon=True,
                                                   name="fedtail-store")
            self._behind_thread.start()

    def _write_soon(self):
        # each kept pending till it is in the file: kv_get finds it one place or the other
        for key, value in list(self._soon.items()):
            self.db.execute("INSERT OR REPLACE INTO kv VALUES (?, ?)", (key, value))
            if self._soon.get(key) == value:
                self._soon.pop(key, None)
        for key, row in list(self._drafts_soon.items()):
            self._draft_write(key, *row)
            if self._drafts_soon.get(key) == row:
                self._drafts_soon.pop(key, None)
        codes = list(self._codes_soon.items())
        if codes:
            own = not self.db.in_transaction
            if own:
                self.db.execute("BEGIN")
            try:
                self.db.executemany("INSERT OR IGNORE INTO short_ids VALUES (?, ?)",
                                    [(c, sid) for sid, c in codes])
            except BaseException:
                if own:
                    self.db.execute("ROLLBACK")
                raise
            if own:
                self.db.execute("COMMIT")
            for sid, c in codes:  # (aliases and by_alias find them one place or the other)
                if self._codes_soon.get(sid) == c:
                    self._codes_soon.pop(sid, None)

    def _tx(self):
        return _Tx(self)

    @contextlib.contextmanager
    def _reading(self):
        """The connection to read from: the writer's own inside its lock (its rows not
        committed yet), else the readers' — no waiting for a write going on."""
        try:
            if self.lock._is_owned():  # type: ignore[attr-defined]  # RLock's own, CPython
                yield self.db
                return
            with self._rlock:
                yield self._rdb
        except sqlite3.DatabaseError as e:
            self.note_damage(e)
            raise

    def has_items(self):
        """Anything in the lanes kept from before (the first start after a login: no)."""
        with self.lock:
            return self.db.execute("SELECT 1 FROM items LIMIT 1").fetchone() is not None

    def diag_counts(self):
        """Row counts and the file size, for the stats line."""
        with self.lock:
            q = self.db.execute
            out = {"statuses": q("SELECT COUNT(*) FROM statuses").fetchone()[0],
                   "items": q("SELECT COUNT(*) FROM items").fetchone()[0],
                   "read": q("SELECT COUNT(*) FROM read").fetchone()[0],
                   "activity": q("SELECT COUNT(*) FROM activity").fetchone()[0],
                   "subs": q("SELECT COUNT(*) FROM subs").fetchone()[0]}
            page = q("PRAGMA page_count").fetchone()[0] * q("PRAGMA page_size").fetchone()[0]
        out["db_mb"] = round(page / 1024 / 1024, 1)
        return out

    def size_mb(self):
        """What the data takes in the file, MB (free pages not counted)."""
        with self.lock:
            q = self.db.execute
            pages = q("PRAGMA page_count").fetchone()[0] - q("PRAGMA freelist_count").fetchone()[0]
            return pages * q("PRAGMA page_size").fetchone()[0] / 1024 / 1024

    def item_sources(self):
        with self._reading() as db:
            return [r[0] for r in db.execute("SELECT DISTINCT source FROM items")]

    def gc(self, keep_activity=3000, grace_hours=48, drop_read=False):
        """Forget what nothing points at any more, so the file doesn't grow for ever.

        A post stays while a lane, a followed thread, an activity entry or a reply
        draft points at it, while it is mine, while a kept post boosts, quotes or answers
        it (up the whole thread), and for grace_hours after it was last stored (a thread
        or a profile open on screen). A post that goes is fetched again when needed.
        drop_read: also read marks of posts no longer stored (under size pressure only:
        an old post boosted again then shows as unread). Short ids are never forgotten.
        Returns {what: rows removed}."""
        cutoff = datetime.fromtimestamp(datetime.now(UTC).timestamp() - grace_hours * 3600,
                                        UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        out = {}
        with self._tx() as db:
            out["activity"] = db.execute(
                "DELETE FROM activity WHERE id NOT IN "
                "(SELECT id FROM activity ORDER BY sort DESC LIMIT ?)",
                (max(0, keep_activity),)).rowcount
            out["sub_members"] = db.execute(
                "DELETE FROM sub_members WHERE root_id NOT IN (SELECT root_id FROM subs)"
            ).rowcount
            out["left_members"] = db.execute(
                "DELETE FROM left_members WHERE root_id NOT IN (SELECT root_id FROM unsubs "
                "UNION SELECT root_id FROM quiet_threads)").rowcount
        # what stays is worked out on a connection of its own, outside the lock: up a
        # thread level by level through every post's JSON took 22 s on a real profile,
        # and the window waited for the lock all that while (01.12). WAL: it reads a
        # snapshot while others write; what is stored meanwhile is newer than the cutoff
        keep = self._gc_keep(cutoff)
        with self._tx() as db:
            db.execute("CREATE TEMP TABLE IF NOT EXISTS gc_keep (id TEXT PRIMARY KEY)")
            db.execute("CREATE TEMP TABLE IF NOT EXISTS gc_front (id TEXT PRIMARY KEY)")
            db.execute("DELETE FROM gc_keep")
            db.executemany("INSERT OR IGNORE INTO gc_keep VALUES (?)", [(i,) for i in keep])
            # what came to point at an old post while the list was made stays too
            for q in ("SELECT status_id FROM items", "SELECT status_id FROM sub_members",
                      "SELECT root_id FROM subs"):
                db.execute(f"INSERT OR IGNORE INTO gc_keep {q}")
        return self._gc_sweep(cutoff, out, drop_read)

    def _gc_keep(self, cutoff):
        """The ids of every post gc keeps (see gc), read on a connection of its own."""
        if str(self.path) == ":memory:":  # nothing to open beside it: the writer's own
            with self.lock:
                return self._gc_keep_on(self.db, cutoff)
        own = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None)
        try:
            own.execute("PRAGMA busy_timeout=5000")
            return self._gc_keep_on(own, cutoff)
        finally:
            own.close()

    def _gc_keep_on(self, db, cutoff):
        """The marking of gc on `db`: one read transaction (one snapshot of the file;
        the temp tables are the connection's own, the file is not written)."""
        own = not db.in_transaction
        if own:
            db.execute("BEGIN")
        try:
            return self._gc_mark(db, cutoff)
        finally:
            if own and db.in_transaction:
                db.execute("COMMIT")

    def _gc_mark(self, db, cutoff):
        db.execute("CREATE TEMP TABLE IF NOT EXISTS gc_keep (id TEXT PRIMARY KEY)")
        db.execute("DELETE FROM gc_keep")
        for q, args in (
                ("SELECT status_id FROM items", ()),
                ("SELECT status_id FROM sub_members", ()),
                ("SELECT root_id FROM subs", ()),
                ("SELECT status_id FROM activity WHERE status_id IS NOT NULL", ()),
                ("SELECT substr(key, 7) FROM drafts WHERE key LIKE 'reply:%'", ()),
                ("SELECT id FROM statuses WHERE author = ?", (self.me_id or "",)),
                ("SELECT id FROM statuses WHERE touched >= ?", (cutoff,))):
            db.execute(f"INSERT OR IGNORE INTO gc_keep {q}", args)
        # what kept posts lead to: the boosted post, the quoted one, the parent —
        # level by level (a whole thread up), each level from the posts the last one
        # added only; each post's JSON parsed once per level (one row, five columns)
        db.execute("CREATE TEMP TABLE IF NOT EXISTS gc_front (id TEXT PRIMARY KEY)")
        db.execute("DELETE FROM gc_front")
        db.execute("INSERT INTO gc_front SELECT id FROM gc_keep")
        paths = ", ".join(f"'{p}'" for p in raw.SQL_LEADS)  # the boosted, the quoted
        leads = (f"WITH f AS MATERIALIZED (SELECT json_extract(s.data, {paths}) "
                 "AS j, s.reply_to AS r FROM statuses s JOIN gc_front g ON g.id = s.id) "
                 "SELECT DISTINCT v FROM (SELECT r AS v FROM f UNION ALL "
                 "SELECT e.value FROM f, json_each(f.j) AS e) "
                 "WHERE v IS NOT NULL AND v NOT IN (SELECT id FROM gc_keep)")
        while True:
            found = [r[0] for r in db.execute(leads).fetchall()]
            if not found:
                break
            db.execute("DELETE FROM gc_front")
            db.executemany("INSERT OR IGNORE INTO gc_front VALUES (?)", [(i,) for i in found])
            db.executemany("INSERT OR IGNORE INTO gc_keep VALUES (?)", [(i,) for i in found])
        keep = [r[0] for r in db.execute("SELECT id FROM gc_keep")]
        db.execute("DELETE FROM gc_keep")
        db.execute("DELETE FROM gc_front")
        return keep

    def _gc_sweep(self, cutoff, out, drop_read):
        """gc's second half: away what isn't kept (the temp gc_keep), in short steps."""
        # then away in short transactions: a first gc on a year-old file deletes
        # hundreds of MB, and the window must not wait for all of it. A post stored
        # meanwhile is newer than the cutoff, so it stays.
        out["statuses"] = 0
        while True:
            with self._tx() as db:
                n = db.execute(
                    "DELETE FROM statuses WHERE rowid IN (SELECT rowid FROM statuses "
                    "WHERE touched < ? AND id NOT IN (SELECT id FROM gc_keep) LIMIT ?)",
                    (cutoff, GC_CHUNK)).rowcount
            out["statuses"] += n
            if n < GC_CHUNK:
                break
            time.sleep(0.005)  # the lock isn't fair: let a waiting reader in between
        with self._tx() as db:
            db.execute("DELETE FROM gc_keep")
            db.execute("DELETE FROM gc_front")
            out["missing"] = db.execute(
                "DELETE FROM missing WHERE status_id NOT IN "
                "(SELECT reply_to FROM statuses WHERE reply_to IS NOT NULL)").rowcount
            # fedtail's own memory of where a post came first goes with the last
            # source's: no lane remembers it any more
            out["first_seen"] = db.execute(
                "DELETE FROM first_seen WHERE source=? AND real_id NOT IN "
                "(SELECT real_id FROM first_seen WHERE source!=?)",
                (EVERYWHERE, EVERYWHERE)).rowcount
            out["kv"] = db.execute(
                "DELETE FROM kv WHERE key LIKE 'replies_checked:%' AND substr(key, 17) "
                "NOT IN (SELECT id FROM statuses)").rowcount
            # what the authors' servers said of a post's video (origin_media.py), a month on
            out["kv"] += db.execute(
                "DELETE FROM kv WHERE key LIKE 'origin_media:%' AND "
                "json_extract(value, '$.at') < ?", (time.time() - 30 * 86400,)).rowcount
            if drop_read:
                out["read"] = db.execute(
                    "DELETE FROM read WHERE status_id NOT IN (SELECT id FROM statuses)"
                ).rowcount
                db.execute("DELETE FROM read_shared WHERE status_id NOT IN "
                           "(SELECT id FROM statuses)")
                self._read = None
            if out["activity"]:
                self._bump("activity")
        if out["statuses"]:
            self._posts_changed()
        left = None
        while True:  # freed pages back to the system, a slice at a time
            with self.lock:
                was, left = left, self.db.execute("PRAGMA freelist_count").fetchone()[0]
                # (none freed by the last slice: a file not converted yet, _migrate's VACUUM
                # put off to the next start — it went on for ever)
                if not left or (was is not None and left >= was):
                    break
                # one page per row stepped: fetchall(), or it frees just the first
                self.db.execute(f"PRAGMA incremental_vacuum({GC_CHUNK // 4})").fetchall()
            time.sleep(0.005)
        with self.lock:
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return out

    # ---- kv -------------------------------------------------------------------
    def kv_get(self, key, default=None):
        soon = self._soon.get(key)
        if soon is not None:
            return json.loads(soon)
        with self._reading() as db:
            row = db.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def kv_set(self, key, value):
        self.kv_changes[key] = self.kv_changes.get(key, 0) + 1
        with self.lock:
            self._soon.pop(key, None)
            self.db.execute("INSERT OR REPLACE INTO kv VALUES (?, ?)", (key, json.dumps(value)))

    def kv_set_soon(self, key, value):
        """kv_set by the background, a moment later: for the interfaces' small states
        (where a lane stands, what's open), set from their own threads — never waiting
        for the store's lock or the disk there. kv_get sees it at once."""
        self._soon[key] = json.dumps(value)
        self.kv_changes[key] = self.kv_changes.get(key, 0) + 1
        self.behind()
        self._wake.set()

    # ---- statuses -------------------------------------------------------------
    def posts_version(self, source):
        """What changes when a post in this source does — status_version for one source:
        a lane that looks at nothing but its own posts holds good while others' change
        (every page of the federated lane, every like counted made every lane anew)."""
        return self._posts_all, self._posts_version.get(source, 0)

    def around_version(self):
        """What changes when a rule may answer otherwise about a post by the others around
        it — its parents, its thread, my own posts there: a post came that a stored one
        answers, or one of mine, or who answers whom changed. Not when anybody's new post
        came: nothing stored hangs on it."""
        return self._posts_all, self._around, self.items_version.get("subs", 0)

    def _moves_others(self, db, rows, old, changed):
        """Do these stored rows change what is around other posts (around_version)?"""
        new = [r[0] for r in rows if r[0] not in old]
        for r in rows:
            if r[0] not in changed:
                continue
            if self.me_id is None or r[4] == self.me_id:
                return True
            if r[0] in old and tuple(old[r[0]][1:]) != (r[3], r[4]):
                return True
        fresh = set(new)
        for i in range(0, len(new), 500):
            part = new[i:i + 500]
            if any(c[0] not in fresh for c in db.execute(
                    f"SELECT id FROM statuses WHERE reply_to IN ({','.join('?' * len(part))})",
                    part)):
                return True
        return False

    def _posts_changed(self, ids=None, around=False):
        """The stored posts changed: these (ids), or any (None); around: _moves_others.
        Called once they are committed: a lane made between the bump and the commit would
        keep the old text under the new version."""
        with self.lock:
            if around:
                self._around += 1
            if ids is None:
                self._posts_all += 1
            else:
                ids, sources = list(ids), set()
                for i in range(0, len(ids), 500):
                    part = ids[i:i + 500]
                    sources.update(r[0] for r in self.db.execute(
                        "SELECT DISTINCT source FROM items WHERE status_id IN "
                        f"({','.join('?' * len(part))})", part))
                for s in sources:
                    self._posts_version[s] = self._posts_version.get(s, 0) + 1
            self.status_version += 1

    def put_statuses(self, statuses):
        rows = []
        touched = now_iso()
        for st in statuses:
            for s in ([raw.boosted(st)] if raw.boosted(st) else []) + [st]:
                rows.append((s["id"], json.dumps(s), s.get("created_at", ""),
                             raw.reply_to(s), (s.get("account") or {}).get("id"),
                             touched))
        # a post of mine is read: I wrote it — from this client or any other, come by a
        # lane, a thread, a catch-up after a restart
        mine = [r[0] for r in rows if self.own_read and self.me_id and r[4] == self.me_id]
        with self._tx() as db:
            if self._gone:
                out = {x["id"] for x in statuses if self._is_gone(x)} | self._gone
                rows = [r for r in rows if r[0] not in out]
            # the same posts as stored (a followed thread read again, a lane's overlap):
            # no new version — every lane's cache (app.lane_entries) keys on it, and
            # dropping them each round made the sidebar's counts read the store in the
            # GUI thread, waiting on the poll's lock (the night of 22.10: 0.3–0.6 s)
            old = {}
            for i in range(0, len(rows), 500):
                part = [r[0] for r in rows[i:i + 500]]
                marks = ",".join("?" * len(part))
                old.update((r[0], r[1:]) for r in db.execute(
                    f"SELECT id, data, reply_to, author FROM statuses WHERE id IN ({marks})",
                    part))
            if any(raw.INLINE in v[0] for v in old.values()):
                texts = {k: v[0] for k, v in old.items()}
                rows = [self._keep_inline(r, texts) for r in rows]
            changed = {r[0] for r in rows if r[0] not in old or old[r[0]][0] != r[1]}
            around = bool(changed) and self._moves_others(db, rows, old, changed)
            db.executemany("INSERT OR REPLACE INTO statuses (id, data, created_at, reply_to, "
                           "author, touched) VALUES (?, ?, ?, ?, ?, ?)", rows)
            if mine:
                db.executemany("INSERT OR IGNORE INTO read VALUES (?)", [(i,) for i in mine])
                if self._read is not None:
                    self._read.update(mine)
            if self._tags is not None:
                for st in statuses:
                    for t in raw.real(st).get("tags") or ():
                        self._count_tag(t.get("name"))
            if self._people is not None:
                for st in statuses:
                    self._count_people(raw.real(st))
        if changed:
            self._posts_changed(changed, around)

    @staticmethod
    def _keep_inline(row, old):
        """A row about to replace a stored one: what fedtail fetched of the post's pictures
        in its text (core/inline.py) stays, unless the post was edited since — then it is
        fetched anew. The server's own copy never has it. A boost's post is kept too."""
        st = json.loads(row[1])
        inner = raw.boosted(st)
        mine = inner if isinstance(inner, dict) else st
        if raw.inline(mine) is not None or mine.get("id") not in old:
            return row
        kept = json.loads(old[mine["id"]])
        got = raw.inline(kept)
        if got is None or raw.edited_at(kept) != raw.edited_at(mine):
            return row
        mine = raw.with_inline(mine, got)
        st = raw.with_boosted(st, mine) if isinstance(inner, dict) else mine
        return (row[0], json.dumps(st)) + tuple(row[2:])

    def set_inline(self, sid, data):
        """Keep what core/inline.py made of this post (None: take it away) inside the post
        — and inside the boosts of it stored, which hold a copy of their own. True when
        something changed."""
        like = raw.boost_like(sid)
        changed = set()
        with self._tx() as db:
            row = db.execute("SELECT data FROM statuses WHERE id=?", (sid,)).fetchone()
            if row is None:
                return False
            st = json.loads(row[0])
            if raw.inline(st) != data:
                db.execute("UPDATE statuses SET data=? WHERE id=?",
                           (json.dumps(raw.with_inline(st, data)), sid))
                changed.add(sid)
            for wid, text in db.execute(
                    "SELECT id, data FROM statuses WHERE data LIKE ? ESCAPE '\\' AND id != ?",
                    (like, sid)).fetchall():
                w = json.loads(text)
                inner = raw.boosted(w)
                if isinstance(inner, dict) and str(inner.get("id")) == str(sid) \
                        and raw.inline(inner) != data:
                    db.execute("UPDATE statuses SET data=? WHERE id=?", (
                        json.dumps(raw.with_boosted(w, raw.with_inline(inner, data))), wid))
                    changed.add(wid)
        if changed:
            self._posts_changed(changed)
        return bool(changed)

    def _count_tag(self, name):
        if not name or self._tags is None:
            return
        seen = self._tags.setdefault(name.casefold(), [name, 0])
        seen[1] += 1
        if seen[0] == seen[0].lower() and name != name.lower():
            seen[0] = name  # #GeorgiaNews over #georgianews when somebody wrote it so

    def _count_people(self, s):
        acc = s.get("account") or {}
        self._count_person(raw.handle(acc) or None, raw.name(acc) or None)
        for m in s.get("mentions") or ():
            self._count_person(raw.handle(m) or None, None)

    def _count_person(self, acct, name):
        if not acct or self._people is None:
            return
        seen = self._people.setdefault(acct.casefold(), [acct, "", 0])
        seen[2] += 1
        if name:
            seen[1] = name

    def people_counts(self, compute=True):
        """Who posts and who gets mentioned in the stored posts, how often — for
        completing @names while writing. Built once, then kept up to date."""
        with self.lock:
            if self._people is None and compute:
                self._people = {}
                q = (f"SELECT json_extract(data, '{raw.SQL_HANDLE}'), "
                     f"json_extract(data, '{raw.SQL_NAME}'), "
                     "json_extract(data, '$.mentions') FROM statuses")
                for acct, name, mentions in self.db.execute(q):
                    self._count_person(acct, name)
                    for m in json.loads(mentions or "[]") or ():
                        self._count_person(raw.handle(m) or None, None)
            return self._people

    def tag_counts(self, compute=True):
        """Hashtags of every stored post, how often each is used — for completing
        a tag while writing. Built once (one pass over the store), then kept up
        to date as posts come. compute=False: None until it's built."""
        with self.lock:
            if self._tags is None and compute:
                self._tags = {}
                q = ("SELECT json_extract(t.value, '$.name') FROM statuses, "
                     "json_each(statuses.data, '$.tags') AS t")
                for (name,) in self.db.execute(q):
                    self._count_tag(name)
            return self._tags

    def _parse(self, sid, text):
        """The status of this stored text, parsed once: the same object while the text
        doesn't change and someone holds it (the identity map of docs/en/dev/memory.md,
        step 1)."""
        h = hash(text)
        hit = self._parsed.get(sid)
        if hit is not None and hit._text_hash == h:
            return hit
        body = text
        if "not downloaded" in text:  # kept before the server's note was taken out
            body = json.dumps(raw.cleaned(json.loads(text)))
        st = Stored(json.loads(body, object_hook=Frozen))
        object.__setattr__(st, "_text_hash", h)
        self._parsed[sid] = st
        return st

    def recent_read(self, limit):
        """Ids of the newest stored posts marked read by the user (here or on another
        device: read_shared — what sync may carry), at most `limit`."""
        with self._reading() as db:
            return [r[0] for r in db.execute(
                "SELECT r.status_id FROM read_shared r JOIN statuses s ON s.id = r.status_id "
                "ORDER BY s.created_at DESC LIMIT ?", (int(limit),))]

    def shared_read(self, limit):
        """Every read mark sync may carry (read_shared), the latest made first, at most
        `limit` — posts this store no longer keeps (or never had) too: another device
        may still show them."""
        with self._reading() as db:
            return [r[0] for r in db.execute(
                "SELECT status_id FROM read_shared ORDER BY rowid DESC LIMIT ?",
                (int(limit),))]

    def get_status(self, sid):
        with self._reading() as db:
            row = db.execute("SELECT data FROM statuses WHERE id=?", (sid,)).fetchone()
        return self._parse(sid, row[0]) if row else None

    def climb(self, sid, most):
        """[(id, the id it answers, its author's id)] from this post up its stored parents,
        at most `most` of them: who answers whom is in columns of their own — a rule asks
        this of every reply in a lane, and each step parsed a whole post for two ids."""
        with self._reading() as db:
            return db.execute(
                "WITH RECURSIVE up(n, id, reply_to, author) AS ("
                "SELECT 1, id, reply_to, author FROM statuses WHERE id=? UNION ALL "
                "SELECT up.n + 1, s.id, s.reply_to, s.author FROM up "
                "JOIN statuses s ON s.id = up.reply_to WHERE up.n < ?) "
                "SELECT id, reply_to, author FROM up ORDER BY n", (sid, int(most))).fetchall()

    def get_statuses(self, ids):
        ids = list(ids)
        out = {}
        with self._reading() as db:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                marks = ",".join("?" * len(chunk))
                q = f"SELECT id, data FROM statuses WHERE id IN ({marks})"
                out.update({r[0]: self._parse(r[0], r[1]) for r in db.execute(q, chunk)})
        return out

    def _is_gone(self, st):
        """Deleted by me in this run — the post, or what a boost holds."""
        return bool(self._gone) and (st["id"] in self._gone or raw.real(st)["id"] in self._gone)

    def delete_status(self, sid):
        with self._tx() as db:
            self._gone.add(sid)
            # and the boosts of it: each holds the whole post (its text stayed in the
            # lanes after the post was deleted, 21.11)
            boosts = [r[0] for r in db.execute(
                "SELECT id FROM statuses WHERE "
                f"json_extract(data, '{raw.SQL_BOOSTED_ID}') = ?", (sid,))]
            for x in [sid, *boosts]:
                db.execute("DELETE FROM statuses WHERE id=?", (x,))
                db.execute("DELETE FROM items WHERE status_id=?", (x,))
                self._parsed.pop(x, None)
        self._posts_changed()

    def mark_missing(self, sid):
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO missing VALUES (?)", (sid,))

    def replied_to_by(self, author_id):
        """[parent id] of every stored reply by author_id: the threads they wrote in."""
        with self._reading() as db:
            return [r[0] for r in db.execute(
                "SELECT DISTINCT reply_to FROM statuses WHERE author = ? AND reply_to IS NOT "
                "NULL AND reply_to <> ''", (author_id,))]

    def in_stream(self, source, status_ids):
        """Those of status_ids some item of this stream holds."""
        ids = list(dict.fromkeys(status_ids))
        out = set()
        with self._reading() as db:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                marks = ",".join("?" * len(chunk))
                out |= {r[0] for r in db.execute(
                    f"SELECT status_id FROM items WHERE source=? AND status_id IN ({marks})",
                    [source, *chunk])}
        return out

    def drop_twins(self, source, status_ids):
        """The items fedtail put in itself ("mine:" + id) for these posts, now that the
        server's stream has them as its own: one card a post. → the ids dropped."""
        ids = [i for i in dict.fromkeys(status_ids) if i]
        if not ids:
            return []
        gone = []
        with self._tx() as db:
            for sid in ids:
                cur = db.execute("DELETE FROM items WHERE source=? AND item_id=? AND EXISTS "
                                 "(SELECT 1 FROM items WHERE source=? AND status_id=? AND "
                                 "item_id NOT LIKE 'mine:%')",
                                 (source, "mine:" + sid, source, sid))
                if cur.rowcount:
                    gone.append(sid)
            if gone:
                self._bump(source)
        return gone

    def replies_to(self, parent_ids):
        """[reply] of every stored reply to these posts, whoever wrote it."""
        ids = list(parent_ids)
        out = []
        with self._reading() as db:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                marks = ",".join("?" * len(chunk))
                out += [self._parse(sid, data) for sid, data in db.execute(
                    f"SELECT id, data FROM statuses WHERE reply_to IN ({marks})", chunk)]
        return out

    def replies_by(self, parent_ids, author_id):
        """{parent id: [replies by author, oldest first]}"""
        ids = list(parent_ids)
        out = {}
        with self._reading() as db:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                marks = ",".join("?" * len(chunk))
                q = (f"SELECT reply_to, id, data FROM statuses WHERE reply_to IN ({marks}) "
                     f"AND author = ? ORDER BY created_at")
                for pid, sid, data in db.execute(q, chunk + [author_id]):
                    out.setdefault(pid, []).append(self._parse(sid, data))
        return out

    def aliases(self, status_ids):
        """{status id: short alias}. A post named by the old counter keeps that name;
        any other gets its derived one (short_code), remembered so it can be looked up
        — cut to SHORT_LEN, or longer while another known post shares the beginning."""
        cache, gen = self._alias_cache, self._alias_gen
        known = {}
        ids = []
        for sid in dict.fromkeys(status_ids):
            if sid in cache:
                known[sid] = cache[sid]
            else:
                ids.append(sid)
        if not ids:
            return known
        out, noted = {}, set()
        # read only, never waiting for a write going on: the window draws cards with
        # these; the codes new to the file are written by the background (_write_soon)
        with self._reading() as db:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                marks = ",".join("?" * len(chunk))
                for sid, n in db.execute(
                        f"SELECT status_id, n FROM aliases WHERE status_id IN ({marks})", chunk):
                    out[sid] = alias_text(n)
                noted.update(r[0] for r in db.execute(
                    f"SELECT status_id FROM short_ids WHERE status_id IN ({marks})", chunk))
            codes = {sid: short_code(sid) for sid in ids if sid not in out}
            fresh = {sid: c for sid, c in codes.items() if sid not in noted}
            self._codes_soon.update(fresh)
            waiting = dict(self._codes_soon)
            for sid, code in codes.items():
                n = SHORT_LEN
                while n < CODE_LEN and self._code_shared(db, code[:n], sid, waiting):
                    n += 1
                out[sid] = code[:n]
        if fresh:
            self._alias_gen += 1  # an alias a new code begins as grows: asked anew
            gen += 1
            cache = self._alias_cache = {
                s: a for s, a in cache.items()
                if not any(c.startswith(a) for c in fresh.values())}
            self.behind()
            self._wake.set()
        if gen == self._alias_gen:  # no other new code came meanwhile: these hold
            if len(cache) > ALIAS_CACHE_MAX:
                cache.clear()
            cache.update(out)
        out.update(known)
        return out

    @staticmethod
    def _code_shared(db, prefix, sid, waiting):
        """Another known post's code begins so too — in the file or waiting for it."""
        if any(c.startswith(prefix) for s, c in waiting.items() if s != sid):
            return True
        return db.execute("SELECT 1 FROM short_ids WHERE code >= ? AND code < ? AND "
                          "status_id != ? LIMIT 1", (prefix, prefix + "~", sid)).fetchone() \
            is not None

    def number_comments(self, root_id, statuses):
        """Give the comments of root_id's thread their numbers (/1, /2… as on Point):
        those numbered keep theirs, the new ones come after, by their time — so a
        number once said never moves, whatever comes later (a reply from another server
        older than the ones seen). → {status id: n} of the thread's numbered ones."""
        new = sorted((st for st in statuses if st.get("id") and st["id"] != root_id),
                     key=lambda st: (st.get("created_at") or "", st["id"]))
        with self._tx() as db:
            have = dict(db.execute("SELECT status_id, n FROM comment_numbers WHERE root_id=?",
                                   (root_id,)))
            top = max(have.values(), default=0)
            for st in new:
                if st["id"] in have:
                    continue
                if db.execute("SELECT 1 FROM comment_numbers WHERE status_id=?",
                              (st["id"],)).fetchone():
                    continue  # numbered in another thread (a root seen wrong once): kept
                top += 1
                have[st["id"]] = top
                db.execute("INSERT INTO comment_numbers VALUES (?, ?, ?)",
                           (st["id"], root_id, top))
        return have

    def numbered_root(self, root_id):
        """Has this post's thread numbered comments (it is their root)?"""
        with self._reading() as db:
            return db.execute("SELECT 1 FROM comment_numbers WHERE root_id=? LIMIT 1",
                              (root_id,)).fetchone() is not None

    def comment_numbers(self, status_ids):
        """{status id: (root id, n)} of those of status_ids that are numbered comments."""
        ids = list(dict.fromkeys(status_ids))
        out = {}
        with self._reading() as db:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                marks = ",".join("?" * len(chunk))
                for sid, root, n in db.execute(
                        "SELECT status_id, root_id, n FROM comment_numbers "
                        f"WHERE status_id IN ({marks})", chunk):
                    out[sid] = (root, n)
        return out

    def by_alias(self, alias):
        """The post behind a name: an old counter name (3–4 characters) or the beginning
        of a derived one (5 and more). Where a beginning fits several posts, the newest
        stored one — the card itself shows them longer."""
        text = (alias or "").lower().lstrip("#")
        if len(text) < SHORT_LEN:
            n = alias_number(text)
            if n is None:
                return None
            with self._reading() as db:
                row = db.execute("SELECT status_id FROM aliases WHERE n=?", (n,)).fetchone()
            return row[0] if row else None
        if len(text) > CODE_LEN or any(c not in _B36 for c in text):
            return None
        # what waits, taken before the file is asked: the background takes a code off
        # only once it is in the file — so it is in one or the other, whichever moment
        # (asked the other way round, one written in between was in neither: CI, 02.12)
        waiting = [sid for sid, c in list(self._codes_soon.items()) if c.startswith(text)]
        with self._reading() as db:
            row = db.execute(
                "SELECT k.status_id FROM short_ids k LEFT JOIN statuses s ON s.id = k.status_id "
                "WHERE k.code >= ? AND k.code < ? ORDER BY s.created_at DESC LIMIT 1",
                (text, text + "~")).fetchone()
        if row:
            return row[0]
        return max(waiting) if waiting else None  # a card's code not in the file yet

    def missing_set(self, ids):
        ids = list(ids)
        out = set()
        with self._reading() as db:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                marks = ",".join("?" * len(chunk))
                q = f"SELECT status_id FROM missing WHERE status_id IN ({marks})"
                out.update(r[0] for r in db.execute(q, chunk))
        return out

    def is_missing(self, sid):
        with self._reading() as db:
            return db.execute("SELECT 1 FROM missing WHERE status_id=?",
                                   (sid,)).fetchone() is not None

    # ---- source items ---------------------------------------------------------
    def put_items(self, source, entries, arrived=None, end=None):
        """entries: [(item_id, status, created_at)]. Returns ids that were new. arrived
        (ISO): they came late — placed after `end`, the lane's last sort key then
        (late_key), not by when written."""
        if not entries:
            return []
        self.put_statuses([st for _, st, _ in entries])
        return self.link_items(source, entries, arrived, end)

    def link_items(self, source, entries, arrived=None, end=None):
        """put_items for posts stored already (a free lane takes them from its feeds,
        core/custom.py): only the items, the posts aren't written again. Each entry's
        status needs no more than its "id" and its boost's "id" (light_status). Rewriting
        what was just read held every post three times over at once — parsed, its stored
        text to compare, its text anew — 25 MB at a new lane's fill of 3000 posts, kept by
        the process after (docs/en/dev/memory.md, "a new lane's fill")."""
        if not entries:
            return []
        new = []
        with self._tx() as db:
            # oldest first: where a post came in first is where it stays
            for item_id, st, created in sorted(entries, key=lambda e: sort_key(e[2], e[0])):
                if self._is_gone(st):
                    continue
                key = late_key(arrived, item_id, end) if arrived else sort_key(created, item_id)
                cur = db.execute("INSERT OR IGNORE INTO items VALUES (?, ?, ?, ?)",
                                 (source, item_id, st["id"], key))
                if cur.rowcount:
                    new.append(item_id)
                self._first_seen(db, source, item_id, st)
            if new:
                self._bump(source)
        return new

    @staticmethod
    def light_status(st):
        """As much of a status as link_items needs: its id and its boost's."""
        return raw.light(st)

    @staticmethod
    def _first_seen(db, source, item_id, st):
        real_id = raw.real(st)["id"]
        if raw.boosted(st) and db.execute("SELECT 1 FROM read WHERE status_id=?",
                                           (real_id,)).fetchone():
            item_id = ""  # read already (in a thread, another lane): a boost brings it again
        db.executemany("INSERT OR IGNORE INTO first_seen VALUES (?, ?, ?)",
                       ((source, real_id, item_id), (EVERYWHERE, real_id, item_id)))

    def first_seen(self, source, real_ids):
        """{real id: the item it first came as in this source ("" — read already)};
        source EVERYWHERE — into fedtail at all, in any source."""
        ids = list(dict.fromkeys(real_ids))
        out = {}
        with self._reading() as db:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                q = (f"SELECT real_id, item_id FROM first_seen WHERE source=? AND real_id IN "
                     f"({','.join('?' * len(chunk))})")
                out.update(db.execute(q, [source, *chunk]).fetchall())
        return out

    def _bump(self, source):
        self.items_version[source] = self.items_version.get(source, 0) + 1

    # items put in by fedtail itself (my direct messages in the mentions stream: "mine:"
    # + the post's id) are no place in the server's list to page from
    LOCAL_ITEM = "mine:%"

    # the server's own order: a late one (late_key) stands by when it came, an id older
    # than its neighbours — no place to page from
    SERVER_ORDER = "AND item_id NOT LIKE ? AND sort NOT LIKE ? "

    def newest_item(self, source):
        """The server's id to ask for newer ones from (None — nothing of its yet)."""
        with self._reading() as db:
            row = db.execute("SELECT item_id FROM items WHERE source=? " + self.SERVER_ORDER
                             + "ORDER BY sort DESC LIMIT 1",
                             (source, self.LOCAL_ITEM, "%" + LATE)).fetchone()
        return row[0] if row else None

    def newest_sort(self, source):
        """The sort key of a source's newest item in the server's order, or None."""
        with self._reading() as db:
            row = db.execute("SELECT MAX(sort) FROM items WHERE source=? " + self.SERVER_ORDER,
                             (source, self.LOCAL_ITEM, "%" + LATE)).fetchone()
        return row[0] if row else None

    def last_sort(self, source):
        """The sort key of what stands last in a source's lane — a late one too (None:
        empty). A late post is placed after it (late_key)."""
        with self._reading() as db:
            row = db.execute("SELECT MAX(sort) FROM items WHERE source=?",
                             (source,)).fetchone()
        return row[0] if row else None

    def oldest_sort(self, source):
        """The sort key (sort_key) of a source's oldest stored item, or None."""
        with self._reading() as db:
            row = db.execute("SELECT MIN(sort) FROM items WHERE source=? " + self.SERVER_ORDER,
                             (source, self.LOCAL_ITEM, "%" + LATE)).fetchone()
        return row[0] if row else None

    def oldest_item(self, source):
        with self._reading() as db:
            row = db.execute("SELECT item_id FROM items WHERE source=? " + self.SERVER_ORDER
                             + "ORDER BY sort ASC LIMIT 1",
                             (source, self.LOCAL_ITEM, "%" + LATE)).fetchone()
        return row[0] if row else None

    def late_items(self, source):
        """{item id: when it came (ISO)} — a source's posts that came late, placed at
        its end (late_key)."""
        with self._reading() as db:
            return {r[0]: late_arrival(r[1]) for r in db.execute(
                "SELECT item_id, sort FROM items WHERE source=? AND sort LIKE ?",
                (source, "%" + LATE))}

    def threads_with_news(self):
        """Roots of followed threads with an unread reply in them (the Subscriptions
        stream): for "threads with news"."""
        with self._reading() as db:
            return {r[0] for r in db.execute(
                "SELECT DISTINCT m.root_id FROM items i JOIN sub_members m "
                "ON m.status_id = i.status_id WHERE i.source = 'subs' "
                "AND i.status_id NOT IN (SELECT status_id FROM read)")}

    def thread_news_counts(self):
        """{root id: how many unread replies} of the followed threads with news."""
        with self._reading() as db:
            return {r[0]: r[1] for r in db.execute(
                "SELECT m.root_id, COUNT(DISTINCT i.status_id) FROM items i JOIN sub_members m "
                "ON m.status_id = i.status_id WHERE i.source = 'subs' "
                "AND i.status_id NOT IN (SELECT status_id FROM read) GROUP BY m.root_id")}

    DELETED_KEEP = 2000

    def mark_deleted(self, status_id):
        """Its server no longer has this post (404/410 when fetched again): kept here,
        marked — a card says so, a rule may ask (state = "deleted")."""
        with self.lock:  # read and written as one: two at once lost one
            got = list(self.kv_get("deleted", []) or ())
            if status_id not in got:
                self.kv_set("deleted", (got + [status_id])[-self.DELETED_KEEP:])
                return True
            return False

    def deleted_set(self):
        return set(self.kv_get("deleted", []) or ())

    def sources_of(self, status_id):
        """The streams that hold this status (as an item, or a boost of it)."""
        with self._reading() as db:
            return {r[0] for r in db.execute(
                "SELECT DISTINCT source FROM items WHERE status_id = ? OR item_id = ?",
                (status_id, status_id))}

    def held_in(self, sources, status_ids):
        """Which of these statuses one of these streams holds."""
        ids, sources = list(dict.fromkeys(status_ids)), sorted(set(sources))
        if not ids or not sources:
            return set()
        out = set()
        with self._reading() as db:
            for i in range(0, len(ids), 400):
                part = ids[i:i + 400]
                out |= {r[0] for r in db.execute(
                    f"SELECT DISTINCT status_id FROM items WHERE source IN "
                    f"({','.join('?' * len(sources))}) AND status_id IN "
                    f"({','.join('?' * len(part))})", [*sources, *part])}
        return out

    def all_held_in(self, sources):
        """Every status these streams hold (a list's lane: what its timeline brought)."""
        sources = sorted(set(sources))
        if not sources:
            return set()
        with self._reading() as db:
            return {r[0] for r in db.execute(
                f"SELECT DISTINCT status_id FROM items WHERE source IN "
                f"({','.join('?' * len(sources))})", sources)}

    def drop_held(self, source, others):
        """Take out of `source` what one of `others` holds (Unsorted, once a lane has it)."""
        others = sorted(set(others) - {source})
        if not others:
            return 0
        with self._tx() as db:
            cur = db.execute(
                f"DELETE FROM items WHERE source=? AND status_id IN (SELECT status_id FROM "
                f"items WHERE source IN ({','.join('?' * len(others))}))", [source, *others])
            if cur.rowcount:
                self._bump(source)
            return cur.rowcount

    def drop_older(self, source, sort):
        """Take out of `source` what sorts before `sort` (a browse lane's stale part, past
        a hole: lanes.browse_hole). Returns how many went."""
        with self._tx() as db:
            cur = db.execute("DELETE FROM items WHERE source=? AND sort<?", (source, sort))
            if cur.rowcount:
                self._bump(source)
            return cur.rowcount

    def held_by(self, prefix, status_ids):
        """Which of these statuses some stream whose name starts with `prefix` holds."""
        ids = list(dict.fromkeys(status_ids))
        if not ids:
            return set()
        out = set()
        with self._reading() as db:
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                marks = ",".join("?" * len(part))
                out |= {r[0] for r in db.execute(
                    f"SELECT DISTINCT status_id FROM items WHERE source LIKE ? "
                    f"AND status_id IN ({marks})", [prefix + "%", *part])}
        return out

    def count_items(self, source):
        with self._reading() as db:
            return db.execute("SELECT COUNT(*) FROM items WHERE source=?",
                                   (source,)).fetchone()[0]

    def iter_items(self, source, chunk=200, max_rows=None):
        """Items newest → oldest, parsed lazily chunk by chunk. Each chunk starts where
        the last one ended (sort, item_id), not at an OFFSET: going deep into a big
        source stays linear instead of re-walking everything before each chunk."""
        done, last = 0, None
        base = ("SELECT i.item_id, s.data, i.sort, s.id FROM items i JOIN statuses s "
                "ON s.id = i.status_id WHERE i.source=? ")
        order = "ORDER BY i.sort DESC, i.item_id DESC LIMIT ?"
        while max_rows is None or done < max_rows:
            with self._reading() as db:
                if last is None:
                    rows = db.execute(base + order, (source, chunk)).fetchall()
                else:
                    rows = db.execute(base + "AND (i.sort, i.item_id) < (?, ?) " + order,
                                           (source, last[0], last[1], chunk)).fetchall()
            for r in rows:
                yield r[0], self._parse(r[3], r[1])
            if len(rows) < chunk:
                return
            done += chunk
            last = (rows[-1][2], rows[-1][0])

    def items(self, source, limit):
        """Newest `limit` items of a source, returned oldest → newest."""
        with self._reading() as db:
            rows = db.execute(
                "SELECT i.item_id, s.data, s.id FROM items i JOIN statuses s "
                "ON s.id = i.status_id WHERE i.source=? ORDER BY i.sort DESC LIMIT ?",
                (source, limit)).fetchall()
        return [(r[0], self._parse(r[2], r[1])) for r in reversed(rows)]

    def items_by_id(self, source, item_ids):
        """These items of a source, wherever in it they sit, oldest → newest (as items).
        The newest "how many + 50" missed a post that came late deep in a busy lane."""
        ids = list(dict.fromkeys(item_ids))
        rows = []
        with self._reading() as db:
            for i in range(0, len(ids), 500):  # SQLite's limit of parameters
                part = ids[i:i + 500]
                rows += db.execute(
                    "SELECT i.item_id, s.data, s.id, i.sort FROM items i JOIN statuses s "
                    f"ON s.id = i.status_id WHERE i.source=? AND i.item_id IN "
                    f"({','.join('?' * len(part))})", (source, *part)).fetchall()
        rows.sort(key=lambda r: r[3])
        return [(r[0], self._parse(r[2], r[1])) for r in rows]

    def prune(self, source, keep):
        with self._tx() as db:
            cur = db.execute(
                "DELETE FROM items WHERE source=? AND item_id NOT IN "
                "(SELECT item_id FROM items WHERE source=? ORDER BY sort DESC LIMIT ?)",
                (source, source, keep))
            if cur.rowcount:
                self._bump(source)
            # what came is remembered far longer than the lane is kept: an old post
            # boosted again a month later is still a repeat
            db.execute("DELETE FROM first_seen WHERE source=? AND rowid NOT IN "
                       "(SELECT rowid FROM first_seen WHERE source=? "
                       "ORDER BY rowid DESC LIMIT ?)", (source, source, keep * 10))

    # ---- thread subscriptions ----------------------------------------------------
    def sub_add(self, root_id, since, last_activity, auto, members):
        with self._tx() as db:
            if not auto:
                db.execute("DELETE FROM unsubs WHERE root_id=?", (root_id,))
                db.execute("DELETE FROM quiet_threads WHERE root_id=?", (root_id,))
                db.execute("DELETE FROM left_members WHERE root_id=?", (root_id,))
                self.quiet_version += 1
            db.execute("INSERT OR IGNORE INTO subs (root_id, since, last_activity, checked, auto)"
                       " VALUES (?, ?, ?, '', ?)", (root_id, since, last_activity, int(auto)))
            db.executemany("INSERT OR IGNORE INTO sub_members VALUES (?, ?)",
                           [(m, root_id) for m in members])
        self._around += 1  # its posts are "in a followed thread" now

    def sub_remove(self, root_id, remember=True, members=()):
        """Leave a thread: its comments vanish from the lane, and (remember)
        automatic subscription won't come back to it; its posts (those followed and
        `members`) are kept as the left thread's, to know its later mentions."""
        with self._tx() as db:
            if remember:
                db.execute("INSERT OR REPLACE INTO left_members SELECT status_id, root_id "
                           "FROM sub_members WHERE root_id=?", (root_id,))
                db.executemany("INSERT OR REPLACE INTO left_members VALUES (?, ?)",
                               [(m, root_id) for m in {root_id, *members}])
            cur = db.execute("DELETE FROM items WHERE source='subs' AND status_id IN "
                             "(SELECT status_id FROM sub_members WHERE root_id=?)", (root_id,))
            if cur.rowcount:
                self._bump("subs")
            db.execute("DELETE FROM sub_members WHERE root_id=?", (root_id,))
            db.execute("DELETE FROM subs WHERE root_id=?", (root_id,))
            if remember:
                db.execute("INSERT OR IGNORE INTO unsubs VALUES (?)", (root_id,))
        self._around += 1

    def sub_root_of(self, status_id):
        """The followed thread a post belongs to, or None."""
        with self._reading() as db:
            row = db.execute("SELECT root_id FROM subs WHERE root_id=?",
                                  (status_id,)).fetchone() or \
                db.execute("SELECT m.root_id FROM sub_members m JOIN subs s "
                                "ON s.root_id = m.root_id WHERE m.status_id=?",
                                (status_id,)).fetchone()
        return row[0] if row else None

    def quiet_set(self, root_id, on=True):
        """Mute a thread here (its mentions are dropped), or let it speak again."""
        with self._tx() as db:
            if on:
                db.execute("INSERT OR IGNORE INTO quiet_threads VALUES (?)", (root_id,))
            else:
                db.execute("DELETE FROM quiet_threads WHERE root_id=?", (root_id,))
        self.quiet_version += 1

    def quiet_roots(self, left_too=False):
        """Roots of threads whose mentions don't come: muted here, and (left_too) left."""
        q = "SELECT root_id FROM quiet_threads"
        if left_too:
            q += " UNION SELECT root_id FROM unsubs"
        with self._reading() as db:
            return {r[0] for r in db.execute(q)}

    def left_root_of(self, status_ids):
        """The left or muted thread one of these posts is known to be in, or None."""
        ids = [i for i in status_ids if i]
        if not ids:
            return None
        marks = ",".join("?" * len(ids))
        with self._reading() as db:
            row = db.execute(
                f"SELECT root_id FROM left_members WHERE status_id IN ({marks})", ids
            ).fetchone()
        return row[0] if row else None

    def left_add(self, root_id, status_ids):
        with self._tx() as db:
            db.executemany("INSERT OR REPLACE INTO left_members VALUES (?, ?)",
                           [(i, root_id) for i in status_ids if i])

    def held_ids(self, source):
        """The ids of every post a stream holds."""
        with self._reading() as db:
            return [r[0] for r in db.execute("SELECT status_id FROM items WHERE source=?",
                                             (source,))]

    def drop_items(self, source, item_ids):
        """Take these items out of a lane's stream (the posts stay)."""
        ids = list(item_ids)
        if not ids:
            return
        with self._tx() as db:
            db.executemany("DELETE FROM items WHERE source=? AND item_id=?",
                           [(source, i) for i in ids])
            self._bump(source)

    def drop_items_by(self, source, author_id):
        """Take someone's posts and boosts out of a lane's source (Home, after I stop
        following them: the server's Home forgets them too). → how many went."""
        with self._tx() as db:
            cur = db.execute("DELETE FROM items WHERE source=? AND status_id IN "
                             "(SELECT id FROM statuses WHERE author=?)", (source, author_id))
            if cur.rowcount:
                self._bump(source)
            return cur.rowcount

    def authors_in(self, source, limit=2000):
        """Whose posts (or boosts) a source holds, the freshest first."""
        with self._reading() as db:
            return [r[0] for r in db.execute(
                "SELECT s.author FROM items i JOIN statuses s ON s.id = i.status_id "
                "WHERE i.source = ? AND s.author IS NOT NULL GROUP BY s.author "
                "ORDER BY MAX(i.sort) DESC LIMIT ?", (source, limit))]

    def drop_items_of_thread(self, source, root_id):
        """Take a muted thread's posts out of a lane (mentions: they came before)."""
        with self._tx() as db:
            cur = db.execute("DELETE FROM items WHERE source=? AND status_id IN "
                             "(SELECT status_id FROM left_members WHERE root_id=?)",
                             (source, root_id))
            if cur.rowcount:
                self._bump(source)
            return cur.rowcount

    def sub_left(self, root_id):
        with self._reading() as db:
            return db.execute("SELECT 1 FROM unsubs WHERE root_id=?",
                                   (root_id,)).fetchone() is not None

    def subs_due(self, active_after, checked_before, limit):
        """Followed threads to look at now: alive lately, longest unchecked first."""
        with self._reading() as db:
            rows = db.execute(
                "SELECT root_id, since, last_activity, checked FROM subs WHERE last_activity > ? "
                "AND checked < ? ORDER BY checked ASC LIMIT ?",
                (active_after, checked_before, limit)).fetchall()
        return rows

    def sub_members(self, root_id):
        with self._reading() as db:
            return {r[0] for r in db.execute(
                "SELECT status_id FROM sub_members WHERE root_id=?", (root_id,))}

    def sub_size(self, root_id):
        """How many comments a followed thread has under its root, as its last check found
        (the whole thread's /context, not only what came after following it); 0 — not
        followed, or not checked yet."""
        with self._reading() as db:
            return db.execute("SELECT COUNT(*) FROM sub_members WHERE root_id=? "
                              "AND status_id<>?", (root_id, root_id)).fetchone()[0]

    def sub_add_members(self, root_id, members):
        """Posts known to belong to a followed thread (found up their parents)."""
        with self._tx() as db:
            db.executemany("INSERT OR IGNORE INTO sub_members VALUES (?, ?)",
                           [(m, root_id) for m in members])

    def sub_checked(self, root_id, checked, last_activity, members):
        with self._tx() as db:
            db.execute("UPDATE subs SET checked=?, last_activity=MAX(last_activity, ?) "
                       "WHERE root_id=?", (checked, last_activity, root_id))
            more = db.executemany("INSERT OR IGNORE INTO sub_members VALUES (?, ?)",
                                  [(m, root_id) for m in members]).rowcount
        if more > 0:
            self._around += 1

    def sub_wake(self, root_id, now):
        """A followed thread asked about at the next round, however quiet it was: its
        post on screen says it has more replies (core/counts.py)."""
        with self._tx() as db:
            db.execute("UPDATE subs SET checked='', last_activity=MAX(last_activity, ?) "
                       "WHERE root_id=?", (now, root_id))

    def subs_count(self):
        with self._reading() as db:
            return db.execute("SELECT COUNT(*) FROM subs").fetchone()[0]

    # ---- activity (favourites, boosts, follows) ------------------------------------
    def activity_put(self, notifications):
        """Returns the notifications that were new."""
        sts = [n["status"] for n in notifications if n.get("status")]
        if sts:
            self.put_statuses(sts)
        new = []
        hidden = self.kv_get("activity_hidden", {}) or {}
        hidden_groups = self.kv_get("activity_hidden_groups", {}) or {}
        groups = self.kv_get("activity_groups", {}) or {}
        groups_before = dict(groups)
        with self._tx() as db:
            for n in notifications:
                if n["id"] in hidden:  # hidden here by hand: it stays hidden
                    continue
                group = n.get("_group")
                key = (group or {}).get("key") or ""
                if key and key in hidden_groups:  # …and so does a hidden group
                    continue
                acc = n.get("account") or {}
                if group:
                    # the server's group: one row, the newest; the row it had before goes
                    acc = dict(acc, _group=group)
                    old = groups.get(key)
                    if old and old != n["id"]:
                        db.execute("DELETE FROM activity WHERE id = ?", (old,))
                    if key:
                        groups[key] = n["id"]
                # the server's own notices carry their details: kept with the account
                notice = n.get("event") or n.get("relationship_severance_event") or \
                    n.get("moderation_warning")
                if notice:
                    acc = dict(acc, _notice=notice)
                cur = db.execute(
                    "INSERT OR IGNORE INTO activity VALUES (?, ?, ?, ?, ?)",
                    (n["id"], n["type"], json.dumps(acc),
                     (n.get("status") or {}).get("id"), sort_key(n.get("created_at"), n["id"])))
                if cur.rowcount:
                    new.append(n)
            if new:
                self._bump("activity")
        if groups != groups_before:
            if len(groups) > GROUPS_KEEP:  # the oldest groups are long gone from the screen
                groups = dict(list(groups.items())[-GROUPS_KEEP:])
            self.kv_set("activity_groups", groups)
        return new

    def activity_group_of(self, nid):
        """The server's group key of this Activity row, or "" (not a group)."""
        with self._reading() as db:
            row = db.execute("SELECT account FROM activity WHERE id = ?",
                                  (nid,)).fetchone()
        if not row:
            return ""
        try:
            return ((json.loads(row[0]) or {}).get("_group") or {}).get("key") or ""
        except (ValueError, AttributeError):
            return ""

    def followed_me_since(self, when):
        """{account id: (when, is it their own time, the event's id)} of the "follow"
        events since then (ISO), the newest of each. A server's group is one row with its
        newest time: the others in it followed by then — when exactly, it doesn't say."""
        with self._reading() as db:
            rows = db.execute("SELECT account, sort, id FROM activity WHERE type = 'follow' "
                              "AND sort >= ? ORDER BY sort", (when,)).fetchall()
        out = {}
        for text, sort, n in rows:
            acc = json.loads(text) or {}
            for a in (acc.get("_group") or {}).get("accounts") or ():
                if a.get("id") and a["id"] != acc.get("id"):
                    out[a["id"]] = (sort, False, n)
            if acc.get("id"):
                out[acc["id"]] = (sort, True, n)
        return out

    def activity_there(self, ids):
        """Those of ids that Activity still has."""
        ids, out = list(ids), set()
        with self._reading() as db:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                out |= {r[0] for r in db.execute(
                    f"SELECT id FROM activity WHERE id IN ({','.join('?' * len(chunk))})",
                    chunk)}
        return out

    def activity_delete(self, ids=None):
        """Some notifications gone from Activity (ids), or all of them (None)."""
        with self._tx() as db:
            if ids is None:
                db.execute("DELETE FROM activity")
                db.execute("DELETE FROM kv WHERE key = 'activity_groups'")
            else:
                db.executemany("DELETE FROM activity WHERE id = ?", [(i,) for i in ids])
            self._bump("activity")

    def activity_hide(self, ids):
        """Notifications gone from Activity for good, while the server keeps them (it can't
        dismiss one): remembered, so the next fetch doesn't bring them back.
        → [(id, sort, group key or "")] of the ones that were here (for sync)."""
        with self._reading() as db:
            rows = db.execute(
                f"SELECT id, sort FROM activity WHERE id IN ({','.join('?' * len(ids))})",
                list(ids)).fetchall() if ids else []
        hidden = self.kv_get("activity_hidden", {}) or {}
        hidden.update(dict(rows))
        # a server's group comes back under a new id with its next notification: hidden
        # by its key too
        keys = {k: sort for k, sort in ((self.activity_group_of(i), sort) for i, sort in rows)
                if k}
        if keys:
            hg = self.kv_get("activity_hidden_groups", {}) or {}
            hg.update(keys)
            if len(hg) > HIDDEN_KEEP:
                hg = dict(sorted(hg.items(), key=lambda kv: kv[1])[-HIDDEN_KEEP:])
            self.kv_set("activity_hidden_groups", hg)
        if len(hidden) > HIDDEN_KEEP:  # the oldest go: the server won't send them again
            hidden = dict(sorted(hidden.items(), key=lambda kv: kv[1])[-HIDDEN_KEEP:])
        self.kv_set("activity_hidden", hidden)
        groups = {i: self.activity_group_of(i) for i, _sort in rows}
        self.activity_delete(ids)
        return [(i, sort, groups.get(i, "")) for i, sort in rows]

    def activity_hide_known(self, items):
        """Notifications another device dismissed (core/sync): [(id, sort, group key)] —
        remembered as hidden here too, and gone from Activity if they are in it.
        → whether anything was here to go."""
        if not items:
            return False
        hidden = self.kv_get("activity_hidden", {}) or {}
        hg = self.kv_get("activity_hidden_groups", {}) or {}
        keys = set()
        for nid, sort, key in items:
            if nid:  # a snapshot's row may carry a group alone
                hidden[nid] = max(hidden.get(nid, ""), sort)
            if key:
                hg[key] = max(hg.get(key, ""), sort)
                keys.add(key)
        if len(hidden) > HIDDEN_KEEP:
            hidden = dict(sorted(hidden.items(), key=lambda kv: kv[1])[-HIDDEN_KEEP:])
        if len(hg) > HIDDEN_KEEP:
            hg = dict(sorted(hg.items(), key=lambda kv: kv[1])[-HIDDEN_KEEP:])
        self.kv_set("activity_hidden", hidden)
        self.kv_set("activity_hidden_groups", hg)
        ids = {nid for nid, _s, _k in items}
        with self._reading() as db:
            rows = db.execute("SELECT id, account FROM activity").fetchall()
        gone = []
        for nid, acc in rows:
            if nid in ids:
                gone.append(nid)
            elif keys:
                try:
                    k = ((json.loads(acc) or {}).get("_group") or {}).get("key")
                except (ValueError, AttributeError):
                    k = None
                if k in keys:
                    gone.append(nid)
        if gone:
            self.activity_delete(gone)
        return bool(gone)

    def activity_newest(self, server=False):
        """(id, sort) of the newest notification fetched — hidden ones count: the next
        fetch goes on from there. server: the server's own only — not the events fedtail
        writes itself (LOCAL_EVENT ids: "I followed…"), no cursor for the server."""
        where = f"WHERE id NOT LIKE '{LOCAL_EVENT}%' " if server else ""
        with self._reading() as db:
            row = db.execute(f"SELECT id, sort FROM activity {where}ORDER BY sort DESC "
                             "LIMIT 1").fetchone()
        best = (row[0], row[1]) if row else (None, "")
        for nid, sort in (self.kv_get("activity_hidden", {}) or {}).items():
            if sort > best[1] and not (server and str(nid).startswith(LOCAL_EVENT)):
                best = (nid, sort)
        return best

    def activity_recent(self, limit):
        """Newest first: [{id, type, account, status, created_at, sort}]."""
        with self._reading() as db:
            rows = db.execute(
                "SELECT a.id, a.type, a.account, s.data, a.sort FROM activity a LEFT JOIN "
                "statuses s ON s.id = a.status_id ORDER BY a.sort DESC LIMIT ?",
                (limit,)).fetchall()
        return [{"id": r[0], "type": r[1], "account": json.loads(r[2]),
                 "status": json.loads(r[3]) if r[3] else None, "sort": r[4],
                 "created_at": r[4].split("|")[0]} for r in rows]

    def activity_count_after(self, sort):
        """Notifications after this sort — what I did myself (MINE_EVENT) isn't news."""
        with self._reading() as db:
            return db.execute("SELECT COUNT(*) FROM activity WHERE sort > ? AND id NOT LIKE ?",
                              (sort, MINE_EVENT + "%")).fetchone()[0]

    # ---- read marks -----------------------------------------------------------
    def mark_read(self, status_ids, shared=False):
        """shared: the user's marks (or another device's), which sync may carry again
        (recent_read); not the ones fedtail makes by itself."""
        with self._tx() as db:
            ids = list(status_ids)
            db.executemany("INSERT OR IGNORE INTO read VALUES (?)", [(i,) for i in ids])
            if shared:
                db.executemany("INSERT OR IGNORE INTO read_shared VALUES (?)",
                               [(i,) for i in ids])
            if self._read is not None:
                self._read.update(ids)
            self.read_version += 1

    def my_direct_outside(self, source, limit=200):
        """My direct messages stored (however they came: sent from here, a thread, my
        posts, a conversation) that the source has no item of yet: [status], newest
        first."""
        if not self.me_id:
            return []
        with self._reading() as db:
            rows = db.execute(
                "SELECT data FROM statuses s WHERE s.author = ? "
                "AND json_extract(s.data, '$.visibility') = 'direct' "
                "AND NOT EXISTS (SELECT 1 FROM items i WHERE i.source = ? "
                "AND i.status_id = s.id) ORDER BY s.created_at DESC LIMIT ?",
                (self.me_id, source, limit)).fetchall()
        return [json.loads(r[0]) for r in rows]

    def mark_mine_read(self):
        """Every stored post of mine read (ones stored before this rule). How many."""
        if not self.me_id or not self.own_read:
            return 0
        with self._tx() as db:
            cur = db.execute("INSERT OR IGNORE INTO read SELECT id FROM statuses "
                             "WHERE author = ?", (self.me_id,))
            self._read = None
            self.read_version += 1
            return cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0

    def account_of(self, acc_id):
        """Someone's account as one of their stored posts has it (None: no post of
        theirs here)."""
        with self._reading() as db:
            row = db.execute("SELECT data FROM statuses WHERE author=? LIMIT 1",
                                  (acc_id,)).fetchone()
        return json.loads(row[0]).get("account") if row else None

    def others_wrote(self):
        """Did another process write to this profile's database since the last look —
        the window in the tray, the web page, the terminal on one profile at once
        (SQLite's data_version: it counts the commits of other connections only, and
        this process writes through this one)? What it read then is read here too: the
        marks in memory are read again (29.10: read in the window and the browser,
        unread in the terminal started beside them)."""
        with self.lock:
            v = self.db.execute("PRAGMA data_version").fetchone()[0]
            if v == self._data_version:
                return False
            first = self._data_version is None
            self._data_version = v
            if first:
                return False
            self._read = None
            self.read_version += 1
            self._posts_changed()
            return True

    def read_set(self, status_ids):
        """Which of these posts are read (from memory: the table once a run, and again
        when another process wrote: others_wrote). The marks in memory and the writer
        busy (a poll's gc held it 23 s): answered from memory at once, another process's
        marks looked at next time — the window's badges waited for the lock, frozen
        (01.12, the log: "GUI froze 27353 ms … read_set")."""
        known = self._read
        if known is not None and not self.lock.acquire(blocking=False):
            return {i for i in status_ids if i in known}
        if known is not None:
            try:
                return self._read_set_locked(status_ids)
            finally:
                self.lock.release()
        with self.lock:
            return self._read_set_locked(status_ids)

    def _read_set_locked(self, status_ids):
        self.others_wrote()
        if self._read is None:
            self._read = {r[0] for r in self.db.execute("SELECT status_id FROM read")}
        known = self._read
        return {i for i in status_ids if i in known}

    # ---- drafts ---------------------------------------------------------------
    # The editor saves its draft as one types (post.autosave_ms), from the window's
    # thread: written at once when the store is free, else by the background a moment
    # later (_write_soon) — the window never waits for a clean-up's write to keep a
    # draft. get_draft and list_drafts see it either way.
    def save_draft(self, key, data):
        self._draft_soon(key, json.dumps(data))

    def delete_draft(self, key):
        self._draft_soon(key, None)

    def _draft_soon(self, key, text):
        row = (text, now_iso())
        if self.lock.acquire(blocking=False):
            try:
                self._drafts_soon.pop(key, None)  # (this one is newer)
                self._draft_write(key, *row)
            finally:
                self.lock.release()
            return
        self._drafts_soon[key] = row
        self.behind()
        self._wake.set()

    def _draft_write(self, key, text, updated):
        if text is None:
            self.db.execute("DELETE FROM drafts WHERE key=?", (key,))
        else:
            self.db.execute("INSERT OR REPLACE INTO drafts VALUES (?, ?, ?)",
                            (key, text, updated))

    def get_draft(self, key):
        waiting = self._drafts_soon.get(key)
        if waiting is not None:
            return json.loads(waiting[0]) if waiting[0] is not None else None
        with self._reading() as db:
            row = db.execute("SELECT data FROM drafts WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def list_drafts(self):
        waiting = list(self._drafts_soon.items())  # (before the file: see by_alias)
        with self._reading() as db:
            rows = {k: (d, u) for k, d, u in db.execute(
                "SELECT key, data, updated FROM drafts")}
        for key, (text, updated) in waiting:
            if text is None:
                rows.pop(key, None)
            else:
                rows[key] = (text, updated)
        return [(k, json.loads(d), u) for k, (d, u)
                in sorted(rows.items(), key=lambda kv: kv[1][1], reverse=True)]

    # ---- "Statistics" (feed.stats): what came and what I did, by day ------------------
    def stats_since(self, since, me_id, source="home", top=5):
        """{"home": [created_at…], "mine": […], "activity": […], "authors": [(acct, n)]}
        — the posts that came into the source, my own posts, the notifications, since
        an ISO time; who filled the source the most."""
        with self._reading() as db:
            home = [r[0].split("|", 1)[0] for r in db.execute(
                "SELECT sort FROM items WHERE source = ? AND sort >= ?", (source, since))]
            mine = [r[0] for r in db.execute(
                "SELECT created_at FROM statuses WHERE created_at >= ? AND "
                "json_extract(data, '$.account.id') = ?", (since, str(me_id or "")))]
            act = [r[0].split("|", 1)[0] for r in db.execute(
                "SELECT sort FROM activity WHERE sort >= ?", (since,))]
            authors = db.execute(
                "SELECT json_extract(s.data, '$.account.acct') AS who, COUNT(*) AS n "
                "FROM items i JOIN statuses s ON s.id = i.status_id "
                "WHERE i.source = ? AND i.sort >= ? GROUP BY who ORDER BY n DESC LIMIT ?",
                (source, since, top)).fetchall()
            links = db.execute(
                "SELECT COALESCE(" + ", ".join(
                    f"json_extract(s.data, '{p}')" for p in raw.SQL_CARD_URL) + ") AS link, "
                "COALESCE(" + ", ".join(
                    f"json_extract(s.data, '{p}')" for p in raw.SQL_CARD_TITLE) + ") AS title, "
                "COUNT(*) AS n "
                "FROM items i JOIN statuses s ON s.id = i.status_id "
                "WHERE i.source = ? AND i.sort >= ? AND link IS NOT NULL "
                "GROUP BY link ORDER BY n DESC, link LIMIT ?",
                (source, since, top)).fetchall()
        return {"home": home, "mine": mine, "activity": act,
                "authors": [(w or "?", n) for w, n in authors],
                "links": [(u, t or "", n) for u, t, n in links]}

    # ---- sync between devices (core/sync) ------------------------------------------
    def sync_record(self, op):
        """One thing this device did, to be sent to the others."""
        with self.lock:
            self.db.execute("INSERT INTO sync_out (op) VALUES (?)",
                            (json.dumps(op, separators=(",", ":")),))

    def sync_pending(self, limit=500):
        """[(seq, op)] not sent yet, oldest first."""
        with self._reading() as db:
            rows = db.execute("SELECT seq, op FROM sync_out ORDER BY seq LIMIT ?",
                                   (limit,)).fetchall()
        return [(seq, json.loads(op)) for seq, op in rows]

    def sync_sent(self, upto):
        with self.lock:
            self.db.execute("DELETE FROM sync_out WHERE seq <= ?", (upto,))

    def sync_pending_count(self):
        with self._reading() as db:
            return db.execute("SELECT COUNT(*) FROM sync_out").fetchone()[0]

    def sync_newer(self, key, at, device, value):
        """Last-writer-wins: keep (at, device, value) under `key` if it is newer than
        what is there. True when it was (the caller then applies `value`)."""
        with self._tx() as db:
            row = db.execute("SELECT at, device FROM sync_lww WHERE key=?", (key,)).fetchone()
            if row and (row[0], row[1]) >= (at, device):
                return False
            db.execute("INSERT OR REPLACE INTO sync_lww VALUES (?, ?, ?, ?)",
                       (key, at, device, value))
            return True


    def sync_lww_rows(self):
        """[(key, at, device, value)] — every newest-wins value known here (a thread's
        state, a setting, a draft), as the journal's snapshot carries them."""
        with self._reading() as db:
            return db.execute("SELECT key, at, device, value FROM sync_lww "
                              "ORDER BY key").fetchall()

    def activity_hidden_rows(self):
        """[(id, sort, group key)] of what was dismissed from Activity by hand: the
        notifications ("", for a group key) and the groups ("" for the id)."""
        rows = [(i, s, "") for i, s in (self.kv_get("activity_hidden", {}) or {}).items()]
        rows += [("", s, k) for k, s in
                 (self.kv_get("activity_hidden_groups", {}) or {}).items()]
        return rows


class _Tx:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        self.store.lock.acquire()
        try:
            self.store.db.execute("BEGIN")
        except BaseException as e:
            self.store.lock.release()  # never leave the lock held on a failed BEGIN
            self.store.note_damage(e)
            raise
        return self.store.db

    def __exit__(self, exc_type, exc, _tb):
        try:
            self.store.note_damage(exc)
            self.store.db.execute("ROLLBACK" if exc_type else "COMMIT")
        except sqlite3.DatabaseError as e:
            self.store.note_damage(e)
            raise
        finally:
            self.store.lock.release()
