"""Where the sealed batches meet: a sync server, or a folder every device sees.

A backend knows two things: put a blob (`push`, → its place in the journal) and give the
blobs other devices put since a cursor (`pull`) — and, where it can, drops a device's own
blobs older than a place (`can_compact`, `compact`: the device has just sent a snapshot of
all it knows) and keeps the pictures of drafts by name beside them (`media_kb`,
`media_put`, `media_get`, `media_delete`). It never opens a blob —
they are sealed (crypto.py) — so any dumb store will do; adding one is a class here and
an option in `[sync]` that says where it is (as `url` and `folder` do).

* `HttpBackend` — fedtail-sync (its own repository, fedtail-syncserver), protocol 2: the
  journal is the key's — the device names it by an id derived from the key and proves it
  has the key by a secret derived from it too (the key never goes there); a journal not
  there yet is made with the invite code the server's admin gave. No fediverse account
  is asked anything.
* `FolderBackend` — a folder: a mounted NAS share, WebDAV through davfs/rclone, a
  Syncthing folder. Each device writes only into its own subfolder, so two devices
  never write the same file.

The sync server is a service of its own, apart from the fediverse server: the user
names it in `sync.url`; nothing is looked up.
"""

import base64
import contextlib
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, ClassVar

import requests

from ... import version
from .. import conns, xmlsafe

log = logging.getLogger(__name__)

TIMEOUT = (10, 30)
PAGE = 200  # blobs per pull
SCAN_PAGE = 500  # …per page of a whole journal looked through (the most the server gives)
FOLDER_MEDIA_KB = 4096  # a picture a folder takes (the server says its own)
_MEDIA_NAME = re.compile(r"^[0-9a-f]{32,64}\Z")


class BackendError(Exception):
    """kind: "auth" (the token is refused), "full" (over the quota), "big" (one blob
    over what the server takes), "gone" (no such server or folder), "net" (no answer:
    no network, no name, a timeout), "other"."""

    def __init__(self, kind, text):
        super().__init__(text)
        self.kind = kind


PROTOCOL = 2  # what fedtail-sync speaks with this fedtail (PROTOCOL.md)
# the most a sync server's answer may be: a page of blobs (PAGE of max_blob_kb, base64)
# or a picture — far more than either; beyond it the server isn't one to believe
ANSWER_MAX = 64 * 1024 * 1024


def _capped(r, most=ANSWER_MAX):
    """The answer's bytes, read once and kept on it; more than `most` — refused."""
    got = getattr(r, "_fedtail_body", None)
    if got is not None:
        return got
    chunks, size = [], 0
    for chunk in r.iter_content(64 * 1024):
        size += len(chunk)
        if size > most:
            r.close()
            raise BackendError("other", "sync: an answer bigger than any it should give")
        chunks.append(chunk)
    r._fedtail_body = got = b"".join(chunks)
    r._content = got  # r.json() and r.content read what was read
    r._content_consumed = True
    return got


class HttpBackend:
    """key None: only what needs no journal — the server's hello, the key under a
    password (escrow_get)."""

    def __init__(self, url, key=None, invite="", session=None):
        from . import crypto
        self.url = url.rstrip("/")
        self.where = f"server {self.url}"
        self.s = conns.fresh(session)  # (core/conns.py)
        self.s.headers["User-Agent"] = version.USER_AGENT
        if key is not None:
            self.s.headers["Authorization"] = f"Bearer {crypto.journal_secret(key)}"
            self.s.headers["X-Fedtail-Journal"] = crypto.journal_id(key)
            self.where = f"server {self.url} {crypto.journal_id(key)}"
        if invite:
            self.s.headers["X-Fedtail-Invite"] = str(invite).strip()

    def _net(self, e):
        """Not got through: in words — no such name, refused, no answer, a bad
        certificate (core/neterr.py), naming the host, not "ConnectionError"."""
        from urllib.parse import urlsplit

        from .. import neterr
        log.info("sync server %s: %s: %s", self.url, e.__class__.__name__, e)
        return neterr.words(e, urlsplit(self.url).hostname or self.url)

    def _check(self, r):
        if r.status_code == 401:
            raise BackendError("auth", "sync server: 401 (not this journal's key)")
        if r.status_code == 403:
            raise BackendError("invite", "sync server: 403 (an invite code is needed, or "
                                         "it was taken back)")
        if r.status_code == 413:  # one blob over max_blob_kb: smaller ones go (engine)
            raise BackendError("big", "sync server: 413 (a blob too big)")
        if r.status_code == 507:
            raise BackendError("full", "sync server: 507 (quota)")
        if r.status_code == 404:
            raise BackendError("gone", "sync server: 404 (not a fedtail-sync 0.22 here?)")
        if r.status_code >= 400:
            raise BackendError("other", f"sync server: HTTP {r.status_code}")
        if r.status_code >= 300:  # not followed (_call): sync.url should be where it points
            raise BackendError("other", f"sync server: HTTP {r.status_code} to "
                                        f"{r.headers.get('Location', '?')} — put that "
                                        "address in sync.url")

    def _call(self, method, path, **kw):
        """One request to the server — never followed elsewhere: a redirect would carry
        the journal's id and the invite code to another host (requests drops only
        Authorization); the answer read at most ANSWER_MAX (the store is not trusted)."""
        self.ready()
        try:
            r = self.s.request(method, f"{self.url}/v2{path}", timeout=TIMEOUT,
                               allow_redirects=False, stream=True, **kw)
            _capped(r)  # read (capped) while the error can still say why
            return r
        except requests.RequestException as e:
            raise BackendError("net", f"sync server: {self._net(e)}") from e

    def _hello(self):
        """GET /v2, asked once: what this server does ({} when it couldn't say — asked
        again next time)."""
        if getattr(self, "_said", None) is None:
            try:
                r = self.s.get(f"{self.url}/v2", timeout=TIMEOUT, allow_redirects=False,
                               stream=True)
                _capped(r)
                said = r.json() if r.ok else {}
            except (requests.RequestException, ValueError, BackendError):
                return {}
            self._said = said if isinstance(said, dict) else {}
        return self._said

    def ready(self):
        """A server that speaks another protocol is told, not talked to: an older
        fedtail-sync (1) files journals by fediverse accounts."""
        said = self._hello()
        got = said.get("fedtail-sync")
        if said and got != PROTOCOL:
            raise BackendError("gone", f"sync server: protocol {got}, this fedtail speaks "
                                       f"{PROTOCOL} — the server needs fedtail-sync 0.22+")

    def push(self, blob, device):
        """→ the blob's seq: its place in the journal (0 if not said)."""
        r = self._call("POST", "/blobs", data=blob,
                       headers={"Content-Type": "application/octet-stream",
                                "X-Fedtail-Device": device})
        self._check(r)
        try:
            return int(r.json().get("seq") or 0)
        except (ValueError, AttributeError, TypeError):
            return 0

    def pull(self, cursor, device):
        """→ (blobs, new cursor, more). The cursor is the server's last sequence seen."""
        after = int(cursor or 0)
        r = self._call("GET", "/blobs",
                       params={"after": after, "limit": PAGE, "exclude": device})
        self._check(r)
        try:
            data = r.json()
            got = [(int(b["seq"]), base64.b64decode(b["data"])) for b in data["blobs"]]
        except (ValueError, KeyError, TypeError) as e:
            raise BackendError("other", "sync server: an answer not understood") from e
        last = max([seq for seq, _ in got] + [int(data.get("last") or 0), after])
        return [b for _, b in got], last, bool(data.get("more"))

    def scan(self, after):
        """The whole journal, every device's blobs this one's too: → ([(seq, device,
        blob)], last, more). What a full journal is made of (engine._drop_silent)."""
        r = self._call("GET", "/blobs", params={"after": int(after or 0), "limit": SCAN_PAGE,
                                                "exclude": ""})
        self._check(r)
        try:
            data = r.json()
            got = [(int(b["seq"]), str(b.get("device") or ""), base64.b64decode(b["data"]))
                   for b in data["blobs"]]
        except (ValueError, KeyError, TypeError) as e:
            raise BackendError("other", "sync server: an answer not understood") from e
        last = max([seq for seq, _d, _b in got] + [int(data.get("last") or 0), int(after or 0)])
        return got, last, bool(data.get("more"))

    def can_compact(self):
        return bool(self._hello().get("compact"))

    def compact(self, device, before):
        """This device's blobs older than `before` (a seq) gone (PROTOCOL.md). → how many."""
        if not _DEVICE.match(device) or not self.can_compact():
            return 0
        r = self._call("DELETE", f"/devices/{device}", params={"before": int(before)})
        self._check(r)
        try:
            return int(r.json().get("deleted") or 0)
        except (ValueError, AttributeError, TypeError):
            return 0

    # ---- the key under a password: /v2/escrow, its id in a header -------------------
    # (the id is a password's stretch: in a URL it would sit in every log of a request)
    def escrow_put(self, eid, blob):
        r = self._call("PUT", "/escrow", data=blob,
                       headers={"Content-Type": "application/octet-stream",
                                "X-Fedtail-Escrow": eid})
        if r.status_code == 409:
            raise BackendError("other", "sync server: 409 (another journal's key is kept "
                                        "under this password: choose another)")
        self._check(r)

    def escrow_get(self, eid):
        """The sealed key, or None — none under this id (the password is another)."""
        r = self._call("GET", "/escrow", headers={"X-Fedtail-Escrow": eid})
        if r.status_code == 404:
            return None
        self._check(r)
        return _capped(r)

    # ---- the pictures of drafts (PROTOCOL.md: /v2/media) ---------------------------
    def media_kb(self):
        """The biggest picture the server keeps, in KB; 0 — it keeps none (an older one,
        or turned off)."""
        try:
            return int(self._hello().get("media_kb") or 0)
        except (ValueError, TypeError):
            return 0

    def _media(self, method, name, **kw):
        if not _MEDIA_NAME.match(name):
            raise ValueError(name)
        return self._call(method, f"/media/{name}", **kw)

    def media_put(self, name, blob):
        r = self._media("PUT", name, data=blob,
                        headers={"Content-Type": "application/octet-stream"})
        self._check(r)

    def media_get(self, name):
        """The sealed bytes, or None — gone (the server drops the least used)."""
        r = self._media("GET", name)
        if r.status_code == 404:
            return None
        self._check(r)
        return r.content

    def media_delete(self, name):
        r = self._media("DELETE", name)
        if r.status_code != 404:
            self._check(r)


_NAME = re.compile(r"^(\d{12})\.fts$")
GAPS_MOST = 1000  # runs of missing numbers of one device looked out for, the newest
GAP_DAYS = 30    # …for so long
PART_OLD = 86400  # seconds: a half-written file so old is nobody's any more
_DEVICE = re.compile(r"^[0-9a-f]{8,32}$")


class TreeBackend:
    """A journal kept as files in a tree: <root>/<device>/<number>.fts, each device
    writing only into its own folder (so two devices never write the same file), the
    drafts' pictures in <root>/media/. What the tree is — a folder here, a WebDAV
    folder over the net — is its `tree` (LocalTree, DavTree): the same few calls."""

    def __init__(self, tree, where):
        self.tree = tree
        self.where = where

    def _numbers(self, device):
        # one that can't be read yet stays in: the reading stops at it, not past it
        return sorted(int(m.group(1)) for name, _is_dir in self.tree.list(device) or ()
                      if (m := _NAME.match(name)))

    def push(self, blob, device):
        """→ the blob's number in this device's folder."""
        self.tree.ready()
        self.tree.mkdir(device)
        last = (self._numbers(device) or [0])[-1]
        # one device may send twice at once (the window, `fedtail sync now` beside it): a
        # number taken since the listing is not written over
        for n in range(last + 1, last + 100):
            if self.tree.create(f"{device}/{n:012d}.fts", blob):
                return n
        raise BackendError("other", f"sync: no free number for a file in {device}")

    def pull(self, cursor, device):
        """The cursor: {device: the last number read from its folder}, and "gaps":
        {device: [[from, to, since when]]} — numbers below it that weren't there: a folder
        synced by another program (Syncthing) brings files in any order. They are read
        when they come (every op can be taken late, or twice); GAP_DAYS on they are let go
        of: gone for good, a journal packed leaves such."""
        self.tree.ready()
        cursor = dict(cursor or {})
        now = int(time.time())
        gaps = {d: [g for g in v if now - g[2] < GAP_DAYS * 86400]
                for d, v in (cursor.pop("gaps", None) or {}).items()}
        out, more = [], False
        for sub, is_dir in sorted(self.tree.list("") or ()):
            if not is_dir or sub == device or not _DEVICE.match(sub):
                continue
            seen = int(cursor.get(sub, 0))
            holes = gaps.setdefault(sub, [])
            numbers = self._numbers(sub)
            if numbers and numbers[-1] < seen:  # (packing leaves the newest: numbers only
                log.info("sync: device %s's files begun anew: read from the start", sub)
                seen = cursor[sub] = 0          # grow, unless the folder was emptied)
                holes.clear()
            for n in [n for n in numbers
                      if n > seen or any(a <= n <= b for a, b, _at in holes)]:
                if len(out) >= PAGE:
                    more = True
                    break
                blob = self.tree.read(f"{sub}/{n:012d}.fts")
                if blob is None:  # being synced in right now: the next round
                    if n <= seen:
                        continue
                    break
                out.append(blob)
                if n <= seen:
                    a, b, at = hole = next(g for g in holes if g[0] <= n <= g[1])
                    holes.remove(hole)
                    holes += [g for g in ([a, n - 1, at], [n + 1, b, at]) if g[0] <= g[1]]
                    continue
                last = int(cursor.get(sub, 0))
                if n > last + 1:
                    holes.append([last + 1, n - 1, now])
                cursor[sub] = n
        left = {d: sorted(v)[-GAPS_MOST:] for d, v in gaps.items() if v}
        if left:
            cursor["gaps"] = left
        return out, cursor, more

    def can_compact(self):
        return True

    def compact(self, device, before):
        """This device's files numbered below `before` gone. The newest stays always, so
        the numbers go on from it. → how many."""
        self.tree.ready()
        if not _DEVICE.match(device):
            return 0
        old = [n for n in self._numbers(device)[:-1] if n < int(before)]
        for n in old:
            self.tree.delete(f"{device}/{n:012d}.fts")
        return len(old)

    # ---- the pictures of drafts: <root>/media/<name> -------------------------------
    def media_kb(self):
        return FOLDER_MEDIA_KB

    def _media(self, name):
        if not _MEDIA_NAME.match(name):
            raise ValueError(name)
        self.tree.ready()
        return f"media/{name}"

    def media_put(self, name, blob):
        path = self._media(name)
        if self.tree.read(path) is not None:
            return
        self.tree.mkdir("media")
        self.tree.write(path, blob)

    def media_get(self, name):
        return self.tree.read(self._media(name))

    def media_delete(self, name):
        self.tree.delete(self._media(name))


class LocalTree:
    """A folder on this computer: a mounted share, a Syncthing folder."""

    def __init__(self, root):
        self.root = root

    def _failed(self, path, e):
        """A folder that can't be read or written (no rights, a full disk): in words, as
        any store's trouble — the round says it, what wasn't sent waits."""
        return BackendError("other", f"sync folder {self.root / path}: {e.strerror or e}")

    def ready(self):
        try:
            there = self.root.is_dir()
        except OSError as e:
            raise self._failed("", e) from e
        if not there:
            raise BackendError("gone", f"sync folder {self.root}: not there")

    def list(self, sub):
        try:
            return [(p.name, p.is_dir()) for p in (self.root / sub).iterdir()]
        except (FileNotFoundError, NotADirectoryError):
            return None
        except OSError as e:
            raise self._failed(sub, e) from e

    def read(self, path):
        try:
            return (self.root / path).read_bytes()
        except OSError as e:  # gone, or a file still arriving
            log.debug("sync folder: %s: %s", path, e)
            return None

    def write(self, path, blob):
        self._write(path, blob, os.replace)

    def create(self, path, blob):
        """→ False: there is such a file already, left as it is."""
        def link(tmp, f):
            try:
                os.link(tmp, f)
            except FileExistsError:
                raise
            except (OSError, AttributeError):  # no hard links (FAT, some shares, a phone)
                if f.exists():
                    raise FileExistsError(str(f)) from None
                os.replace(tmp, f)
        try:
            self._write(path, blob, link)
        except FileExistsError:
            return False
        return True

    def _write(self, path, blob, put):
        """Under another name first: a half-written file is never seen by the others."""
        f = self.root / path
        # (a name of this writer's own: two may write one file at once)
        tmp = f.with_name(f".{f.name}.{os.getpid()}-{threading.get_ident()}.part")
        try:
            try:
                tmp.write_bytes(blob)
                put(tmp, f)
            finally:
                with contextlib.suppress(OSError):
                    tmp.unlink(missing_ok=True)
        except FileExistsError:
            raise
        except OSError as e:
            raise self._failed(path, e) from e
        self._sweep(f.parent)

    _swept: ClassVar[dict] = {}  # folder → when it was looked through (monotonic)

    def _sweep(self, folder):
        """Half-written files of a program killed while writing go, looked for once a day.
        The file asked for is in its place already: nothing here is a failure."""
        now = time.monotonic()
        if now - self._swept.get(folder, -PART_OLD) < PART_OLD:
            return
        self._swept[folder] = now
        try:
            for old in folder.glob(".*.part"):
                try:
                    if time.time() - old.stat().st_mtime > PART_OLD:
                        old.unlink(missing_ok=True)
                except OSError as e:
                    log.debug("sync folder: %s not removed: %s", old, e)
        except OSError as e:
            log.debug("sync folder: %s not looked through: %s", folder, e)

    def mkdir(self, sub):
        try:
            (self.root / sub).mkdir(exist_ok=True)
        except OSError as e:
            raise self._failed(sub, e) from e

    def delete(self, path):
        try:
            (self.root / path).unlink(missing_ok=True)
        except OSError as e:
            raise self._failed(path, e) from e


class _NotHere:
    """A phone's folder (content://) where there is no phone: said as gone, every call."""

    def __init__(self, root):
        self.root = root

    def ready(self):
        raise BackendError("gone", f"sync folder {self.root}: only the phone reads it")

    list = read = write = create = mkdir = delete = lambda self, *_a: self.ready()


# a folder the phone's system picker gave (Android 11+: an app may not read a path it
# typed, 11.11): a content:// address, read through this — the phone's bridge sets it
# (fedtail_android/bridge.py, SafTree.kt); elsewhere such an address is said as gone
CONTENT_TREE = None


class FolderBackend(TreeBackend):
    def __init__(self, root):
        if str(root).startswith("content://"):
            self.root: Any = str(root)  # (a content:// address here, a Path below)
            tree = CONTENT_TREE(self.root) if CONTENT_TREE is not None else _NotHere(root)
            super().__init__(tree, "folder (chosen on the phone)")
            return
        self.root = Path(os.path.expanduser(str(root)))
        super().__init__(LocalTree(self.root), f"folder {self.root}")


DAV_LIST_MAX = 8 * 1024 * 1024  # the most a folder's listing may be: it's someone's server
_DAV = "{DAV:}"


def _xml(body):
    """A WebDAV answer's XML, without a DTD (core/xmlsafe)."""
    return xmlsafe.fromstring(body)


class DavTree:
    """A WebDAV folder (Nextcloud, ownCloud, a NAS, Apache's mod_dav, rclone serve
    webdav…) spoken directly: PROPFIND to list, GET, PUT, DELETE, MKCOL. The password is
    sent only to that address (Basic, so https:// — or a plain address on one's own
    network, the user's choice)."""

    def __init__(self, url, user, password, session=None):
        from urllib.parse import urlsplit
        self.url = url.rstrip("/") + "/"
        self.base = urlsplit(self.url).path
        self.s = conns.fresh(session)  # (core/conns.py)
        self.s.headers["User-Agent"] = version.USER_AGENT
        self.s.auth = (user, password)
        self._made = set()

    def _call(self, method, path="", **kw):
        from urllib.parse import quote
        try:
            most = kw.pop("most", ANSWER_MAX)
            sent = len(kw.get("data") or b"")
            began = time.monotonic()
            r = self.s.request(method, self.url + quote(path), timeout=TIMEOUT,
                               allow_redirects=False, stream=True, **kw)
            _capped(r, most)  # someone's server: no answer bigger than it should be
            # each exchange, as the API's lines (no password: it is in the session's auth)
            # — WebDAV stalled at work with nothing in the log to say how (26.11)
            log.debug("webdav %s /%s -> %s %.2f s, sent %d B, got %d B", method, path,
                      r.status_code, time.monotonic() - began, sent, len(r.content))
            return r
        except requests.RequestException as e:
            from urllib.parse import urlsplit

            from .. import neterr
            log.info("sync webdav %s: %s: %s", self.url, e.__class__.__name__, e)
            host = urlsplit(self.url).hostname or self.url
            raise BackendError("net", f"WebDAV: {neterr.words(e, host)}") from e

    def _check(self, r, path):
        if r.status_code in (401, 403):
            raise BackendError("auth", f"WebDAV: {r.status_code} (the user or the password)")
        if r.status_code == 507:
            raise BackendError("full", "WebDAV: 507 (no room)")
        if r.status_code >= 400 or 300 <= r.status_code < 400:
            raise BackendError("other", f"WebDAV {path or '/'}: HTTP {r.status_code}")

    def ready(self):
        if "" in self._made:
            return
        r = self._call("PROPFIND", headers={"Depth": "0"})
        if r.status_code == 404:  # the folder isn't there yet: made (its parent must be)
            r = self._call("MKCOL")
            if r.status_code == 409:
                raise BackendError("gone", f"WebDAV {self.url}: no such folder above it")
        self._check(r, "")
        self._made.add("")

    def list(self, sub):
        """[(name, is a folder)], or None — no such folder."""
        import xml.etree.ElementTree as ET
        from urllib.parse import unquote, urlsplit
        path = f"{sub}/" if sub else ""
        r = self._call("PROPFIND", path, headers={"Depth": "1", "Content-Type": "text/xml"},
                       data=b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop>'
                            b'<d:resourcetype/></d:prop></d:propfind>', most=DAV_LIST_MAX)
        if r.status_code == 404:
            return None
        self._check(r, path)
        body = _capped(r)
        try:
            root = _xml(body)
        except (ET.ParseError, ValueError) as e:
            raise BackendError("other", f"WebDAV {path}: an answer not understood") from e
        here = (self.base + path).rstrip("/")
        out = []
        for resp in root.iter(f"{_DAV}response"):
            href = unquote(urlsplit((resp.findtext(f"{_DAV}href") or "").strip()).path)
            name = href.rstrip("/").rsplit("/", 1)[-1]
            if href.rstrip("/") == here or not name:
                continue
            out.append((name, resp.find(f".//{_DAV}collection") is not None))
        return out

    def read(self, path):
        r = self._call("GET", path)
        if r.status_code == 404:
            return None
        self._check(r, path)
        return r.content

    def write(self, path, blob):
        self._check(self._call("PUT", path, data=blob,
                               headers={"Content-Type": "application/octet-stream"}), path)

    def create(self, path, blob):
        """→ False: there is such a file already, left as it is (a server that knows no
        If-None-Match writes over it)."""
        r = self._call("PUT", path, data=blob,
                       headers={"Content-Type": "application/octet-stream",
                                "If-None-Match": "*"})
        if r.status_code == 412:
            return False
        self._check(r, path)
        return True

    def mkdir(self, sub):
        if sub in self._made:
            return
        # asked first: a new backend each round would MKCOL a folder that is there, and
        # a server's log fills with "File exists" (nginx logs every such 405 as an error)
        r = self._call("PROPFIND", f"{sub}/", headers={"Depth": "0"})
        if r.status_code == 404:
            r = self._call("MKCOL", f"{sub}/")
            if r.status_code != 405:  # 405: it is there already (made meanwhile)
                self._check(r, sub)
        else:
            self._check(r, sub)
        self._made.add(sub)

    def delete(self, path):
        r = self._call("DELETE", path)
        if r.status_code != 404:
            self._check(r, path)


class WebDavBackend(TreeBackend):
    def __init__(self, url, user, password, session=None):
        super().__init__(DavTree(url, user, password, session), f"webdav {url}")
