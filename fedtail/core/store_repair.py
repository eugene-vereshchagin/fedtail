"""A damaged state.db: a new one made in its place, what only it held carried over.

The disk full or pulled out, a copy cut short — SQLite then says "malformed" or "not a
database", and fedtail did not start at all until somebody deleted the file by hand, the
drafts and read marks with it. The posts come again from the server; what was made here
doesn't: drafts, read marks, threads followed and left, my names for people, tiles, the
interfaces' own states, what sync has yet to send. Those are read out of the damaged file as
far as it lets, row by row from both ends, and the file stays beside the new one
("state.db.damaged-…") — nothing is deleted.

The new one is made whole under another name (".new"), then called ".ready", and only then
do the files change places: a repair cut short at any step (the disk full still, the
power gone) leaves the old file where it was, or is finished by the next start. Only a
process that has the profile to itself repairs (alone): a window with the same file
open would go on writing into the one set aside.
"""
import json
import logging
import os
import sqlite3
import time
from pathlib import Path

from .store import CHECK, Store, is_damage

log = logging.getLogger(__name__)

NEW, READY, DAMAGED = ".new", ".ready", ".damaged-"
REPAIRED = "store_repaired"   # kv: what was done, till the reader is told (Core.connect)
UNREAD_KEPT = "unread_kept"   # kv: the read marks came along — the first round marks nothing
TAILS = ("-wal", "-shm")
# (SQLite quotes a damaged schema in its message, and Python can't decode it)
UNREAD = (sqlite3.DatabaseError, UnicodeDecodeError)
# table → its columns of JSON (checked); the kv table apart: only the keys below
SAVED = {"drafts": ("data",), "read": (), "read_shared": (), "subs": (), "sub_members": (),
         "unsubs": (), "aliases": (), "quiet_threads": (), "left_members": (),
         "comment_numbers": (), "sync_out": ("op",), "sync_lww": ()}
# made here, nowhere else to be had from; the rest (what the server said, where a round or
# sync stands) belongs to the posts that are gone. Sync's SETTINGS are all here (a test)
KV_PREFIXES = ("ui.", "nostr.")
KV_SAVED = frozenset(("list_order", "tag_groups", "pinned_tiles", "lane_rules",
                      "people_aliases", "people.hidden_home", "people_colors",
                      "people.reply_watch", "people.reply_watch_since", "nostr_backup",
                      "activity_hidden", "activity_hidden_groups", "activity_seen",
                      "list_pending", "followed_at", "thread_visits"))


def open_store(path, alone=True):
    """The store at `path`, repaired first when it is damaged; what was done is in its kv
    (REPAIRED: {"kept", "drafts", "rows"}). alone: this process has the profile to itself
    (a terminal command beside a window hasn't): False — nothing is repaired or moved."""
    ready = Path(f"{path}{READY}")
    if ready.exists():
        if not alone:
            raise sqlite3.DatabaseError(f"{Path(path).name}: a repair isn't finished — "
                                        "start fedtail itself, it goes on")
        try:
            _swap(path, ready)
            _unmark(path)  # that was about the old one
        except (*UNREAD, TypeError, ValueError, KeyError) as e:
            if isinstance(e, sqlite3.DatabaseError) and not _damaged(e, ready) and \
                    "no such table" not in str(e):
                raise  # busy, or the disk for a moment: the next start goes on
            log.error("store: the repaired one can't be read either: %s", e)
            _start_over(path, ready)
    mark = Path(f"{path}{CHECK}")
    if not (alone and mark.exists() and not _sound(path)):
        try:
            store = Store(path)
        except UNREAD as e:
            if not (alone and _damaged(e, path)):
                raise
            log.error("store: %s", e)
        else:
            if alone:
                _unmark(path)
            return store
    _make_new(path, ready)
    _swap(path, ready)
    _unmark(path)
    return Store(path)


def _damaged(e, path):
    """Does this error of an opening mean damage (and not a file busy or closed to us)?
    SQLite calls some of it by other names: a damaged header is an "unsupported format" or
    a "readonly database", damaged words are ones it "could not decode"."""
    if isinstance(e, UnicodeDecodeError) or is_damage(e) or \
            any(w in str(e) for w in ("decode to UTF-8", "unsupported file format")):
        return True
    if "no such column" in str(e):  # kv has had these two since the first version
        db = _read_only(path)
        try:
            return not {"key", "value"} <= {r[1] for r in db.execute("PRAGMA table_info(kv)")}
        except UNREAD:
            return True
        finally:
            db.close()
    try:
        with open(path, "rb") as f:
            head = f.read(20)
    except OSError:
        return False
    # the format's versions, to write and to read: 1, or 2 with a -wal (sqlite.org/fileformat)
    return len(head) == 20 and not {head[18], head[19]} <= {1, 2}


def _start_over(path, ready):
    """The new store itself unreadable (a dying disk): put aside too, and the old one, if
    it had left its place already, back in it — to be looked through and repaired anew.
    Its "-wal" leaves first: one put aside with no file of its own goes back too."""
    here, stamp = Path(path), time.strftime("%Y%m%d-%H%M%S")
    old = [p for p in here.parent.glob(f"{here.name}{DAMAGED}*")
           if not p.name.endswith((*TAILS, READY))]
    if here.exists():
        for tail in TAILS:
            alone = [p for p in here.parent.glob(f"{here.name}{DAMAGED}*{tail}")
                     if not Path(str(p)[:-len(tail)]).exists()]
            if alone and not Path(f"{path}{tail}").exists():
                os.replace(max(alone, key=lambda p: p.stat().st_mtime), f"{path}{tail}")
    elif old:
        last = max(old, key=lambda p: p.stat().st_mtime)
        for tail in (*TAILS, ""):
            try:
                os.replace(f"{last}{tail}", f"{path}{tail}")
            except FileNotFoundError:
                pass
    Path(f"{path}{CHECK}").touch()
    os.replace(ready, f"{path}{DAMAGED}{stamp}{READY}")


def _unmark(path):
    mark = Path(f"{path}{CHECK}")
    try:
        if mark.exists():
            mark.unlink()
    except OSError as e:  # looked through once more at the next start, no more than that
        log.warning("store: %s", e)


def _make_new(path, ready):
    """The new store, whole, under the name `ready`. A failure (no room) leaves the old
    file as it was: the next start tries again."""
    new = Path(f"{path}{NEW}")
    _drop(new)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    aside, n = Path(f"{path}{DAMAGED}{stamp}"), 1
    while aside.exists():
        n += 1
        aside = Path(f"{path}{DAMAGED}{stamp}-{n}")
    try:
        store = Store(new)
        try:
            saved = _carry_over(path, store)
            store.kv_set(REPAIRED, {"kept": str(aside), "drafts": saved.get("drafts", 0),
                                    "rows": sum(saved.values())})
            store.kv_set(UNREAD_KEPT, bool(saved.get("read")))
        finally:
            store.close()
        if Path(f"{new}-wal").exists():  # (its last connection closed, all is in the file)
            raise sqlite3.OperationalError("the new store was not written whole")
        os.replace(new, ready)
    except BaseException:
        _drop(new)
        raise
    log.error("store: damaged, kept as %s; carried over: %s", aside.name, saved)


def _swap(path, ready):
    """The damaged file out, the new one in; done again from any step it was cut at. What
    SQLite keeps beside the old file goes first: a "-wal" of the old left beside the new
    would be read into it."""
    db = sqlite3.connect(str(ready))
    try:
        row = db.execute("SELECT value FROM kv WHERE key = ?", (REPAIRED,)).fetchone()
    finally:
        db.close()
    aside = json.loads(row[0])["kept"]
    for tail in (*TAILS, ""):
        try:
            os.replace(f"{path}{tail}", f"{aside}{tail}")
        except FileNotFoundError:
            pass
    os.replace(ready, path)


def _drop(new):
    """A new store left unfinished by a repair cut short: ours, of no use."""
    for tail in ("", *TAILS):
        Path(f"{new}{tail}").unlink(missing_ok=True)


def _sound(path):
    try:
        db = sqlite3.connect(str(path))
        try:
            return db.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok"
        finally:
            db.close()
    except UNREAD as e:
        return not _damaged(e, path)


def _read_only(path):
    """The damaged file, to be read and left byte for byte as it is."""
    db = sqlite3.connect(Path(path).absolute().as_uri() + "?mode=ro", uri=True)
    try:  # one table's words in the schema damaged: the others are read all the same
        db.execute("PRAGMA writable_schema=ON")
    except UNREAD as e:
        log.info("store: %s", e)
    return db


def _carry_over(path, store):
    """The rows of SAVED that can still be read, into the new store → {table: how many}.
    What can't be read is left; what can't be written fails the repair."""
    saved = {}
    old = _read_only(path)
    try:
        for table, as_json in {**SAVED, "kv": ("value",)}.items():
            try:
                rows = _rows(old, store.db, table, as_json)
            except UNREAD as e:
                log.info("store: %s not read: %s", table, e)
                continue
            if rows:
                names, marks = ", ".join(rows[0]), ", ".join("?" * len(rows[0]))
                with store._tx() as db:
                    db.executemany(f"INSERT OR REPLACE INTO {table} ({names}) VALUES ({marks})",
                                   [tuple(r.values()) for r in rows])
                saved[table] = len(rows)
    finally:
        old.close()
    return saved


def _rows(old, new, table, as_json):
    """A table's readable rows, {column: value}: from the start till the damage, then from
    the end back to it."""
    info = new.execute(f"PRAGMA table_info({table})").fetchall()
    here = {r[1]: r[3] for r in info}  # name → NOT NULL
    names = [r[1] for r in old.execute(f"PRAGMA table_info({table})") if r[1] in here]
    if not names or any((r[5] or r[3] and r[4] is None) and r[1] not in names for r in info):
        return []  # a column's name damaged, and no row is whole without it
    got = {}
    for order in ("ASC", "DESC"):
        try:
            for rowid, *values in old.execute(
                    f"SELECT rowid, {', '.join(names)} FROM {table} ORDER BY rowid {order}"):
                if rowid in got:
                    break
                got[rowid] = dict(zip(names, values, strict=True))
            else:
                break  # read whole
        except UNREAD as e:
            log.info("store: %s read %s up to the damage: %s", table, order, e)
    return [r for _id, r in sorted(got.items()) if _fit(r, table, here, as_json)]


def _fit(row, table, here, as_json):
    """Is a row out of a damaged file what such a row should be?"""
    if any(v is None and here[k] or not isinstance(v, (str, int, type(None)))
           for k, v in row.items()):
        return False
    if table == "kv" and row["key"] not in KV_SAVED and \
            not str(row["key"]).startswith(KV_PREFIXES):
        return False
    try:
        for k in as_json:
            json.loads(row[k])
    except (TypeError, ValueError):
        return False
    return True
