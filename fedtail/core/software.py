"""What the servers of the posts' authors run — the post's origin (Post.origin).

Friendica says it of its own posts (``friendica.platform``); for any other account the
core knows it from the nodeinfo of the author's host, kept a week (app.py,
``server_software``). Reading the cache happens while a post is drawn, so it is a dict in
memory here, never a store read; hosts not known yet are asked in the background — a few
at a time, without the token — when ``ui.origin_mark`` is on, and the posts of such a host
are said again (``status_updated``) once it is learned. The adapter maps the origin from
what this knows (core/view.py hands it ``origin_word``)."""

import logging
from urllib.parse import urlsplit

from .model import real
from .proto import raw
from .state import CoreState

log = logging.getLogger("fedtail.core.app")

PER_ROUND = 8  # hosts asked after one round of new posts, at most
KEEP_IDS = 12  # posts of a host remembered to be said again


def word_of(name):
    """What a server runs as one word, lower case: "Friendica 2024.12" → "friendica"."""
    parts = str(name or "").split()
    return parts[0].lower() if parts else ""


class SoftwareMixin(CoreState):
    """A part of Core (core/app.py): see the module's words."""

    def origin_word(self, host):
        """What the server of this host runs, one word, from what is known now: None — not
        known yet, "" — it didn't say. Never asks the network or the store's file."""
        host = (host or "").lower()
        if not host:
            return None
        own = (urlsplit(self.auth["server"]).hostname or "").lower() if self.auth else ""
        if host == own and self.caps.software_sure:
            return self.caps.software
        mem = self._software_mem
        if mem is None:
            kept = self.store.kv_get("nodeinfo", {}) or {}
            mem = self._software_mem = {h: word_of(v[1]) for h, v in kept.items()
                                        if isinstance(v, (list, tuple)) and len(v) > 1}
        return mem.get(host)

    def _software_learned(self, host, name):
        """The nodeinfo of a host came (server_software_now): kept in memory too."""
        if self._software_mem is not None:
            self._software_mem[host] = word_of(name)
        self.software_gen += 1

    def ask_origins(self, statuses):
        """After a round (or a thread) stored these: the hosts of their authors not known
        yet are asked what they run, in the background, at most PER_ROUND, never one twice
        at once (ui.origin_mark, feed.server_info)."""
        if not self.cfg["ui"].get("origin_mark", True) or \
                not self.cfg["feed"].get("server_info", True):
            return
        todo = {}
        for st in statuses:
            p = real(st)
            if raw.platform(p):  # Friendica said it
                continue
            host = raw.author_host(p)
            if not host or host in self._software_asking or self.origin_word(host) is not None:
                continue
            ids = todo.setdefault(host, [])
            if len(ids) < KEEP_IDS and p.get("id"):
                ids.append(p["id"])
            if len(todo) >= PER_ROUND:
                break
        for host, ids in todo.items():
            self._software_asking.add(host)
            self.bg.submit(self._origin_job, host, ids)

    def _origin_job(self, host, ids):
        try:
            self.server_software_now(host)
        except Exception as e:  # noqa: BLE001 — their server, anything goes
            log.debug("origin %s: %s", host, e)
            return
        finally:
            self._software_asking.discard(host)
        for sid in ids:  # their posts are drawn again with the origin
            got = self.store.get_status(sid)
            if got is not None:
                self.emit("status_updated", got)
