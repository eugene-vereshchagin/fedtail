"""Sync with the account's other devices, the Core's side (the engine is core/sync): the
key, where they meet, a round now; what travels besides read marks — the lanes' rules
and the threads' state."""

import logging

from . import remote, subs
from .state import CoreState

log = logging.getLogger("fedtail.core.app")  # the Core's log: one name for all its parts


class SyncMixin(CoreState):
    """A part of Core (core/app.py): see the module's words."""

    def sync_key(self):
        from .sync import engine
        return engine.shown_key(self)

    def sync_key_link(self):
        """What the key's QR code carries: the key, and the server's address when the
        devices meet at a sync server (a folder's or a WebDAV folder's place is this
        device's own business: a path here, a login there) — the new device scanning it
        needs nothing else. None — no key yet."""
        from .sync import crypto
        key = self.sync_key()
        if not key:
            return None
        server = str(self.cfg["sync"].get("url") or "").strip()
        if not server or self.sync is None or self.sync.kind() != "server":
            return key  # nothing to bring along: the key as it always was
        return crypto.key_link(key, server)

    def sync_join(self, text):
        """Take the account's key from another device: its text, or what its QR code
        carries — then with the server's address, set up here first when it differs.
        → the key's id. ValueError: not a key (nothing changed)."""
        from .sync import crypto, engine
        key, server = crypto.read_key_link(text)
        crypto.key_from_text(key)  # a bad key: refused before anything is changed
        if server and server != str(self.cfg["sync"].get("url") or "").strip():
            self.sync_setup(url=server, folder="", webdav="")
        return engine.join(self, key)

    def sync_put_escrow(self, password):
        """This device's key into the journal under a password: another device takes it
        with the password alone (sync_take_escrow)."""
        if self.sync is None:
            raise RuntimeError("sync is off")
        self.sync.put_escrow(password)

    # ---- a Nostr key's backup (N7, NIP-49): travels as a setting, sealed by its password
    def nostr_backup_state(self):
        """None — not a Nostr account here (nothing to show); else {"there": a backup in
        the journal, "here": this device holds the key itself (it can put one)}."""
        api = self.api
        if api is None or getattr(type(api), "key_backup", None) is None:
            return None
        return {"there": bool((self.store.kv_get("nostr_backup") or {}).get("ncryptsec")),
                "here": bool(api.key_here())}

    def nostr_backup_put(self, password):
        """This device's Nostr key into the journal under the password. ValueError(code):
        no_local_key; RuntimeError: sync is off."""
        if self.sync is None:
            raise RuntimeError("sync is off")
        api = self._api_or_wait()
        if getattr(type(api), "key_backup", None) is None:
            raise ValueError("no_local_key")
        self.store.kv_set("nostr_backup", api.key_backup(password))
        self.sync.record_setting("nostr_backup")

    def nostr_backup_take(self, password):
        """The Nostr key back from the journal into this device's keyring → its pubkey.
        ValueError(code): no_backup, wrong_password, bad_backup, not_this_account,
        no_keyring."""
        api = self._api_or_wait()
        kept = (self.store.kv_get("nostr_backup") or {}).get("ncryptsec")
        if not kept or getattr(type(api), "key_restore", None) is None:
            raise ValueError("no_backup")
        return api.key_restore(kept, password)

    def sync_take_escrow(self, password):
        from .sync import engine
        return engine.take_escrow(self, password)

    def sync_first_key(self):
        from .sync import engine
        return engine.first_key(self)

    def sync_journal_there(self):
        """Has another device written into the store already? (None — can't tell now; a
        server can't ever: its journals are found by their keys.)"""
        from .sync import crypto
        if self.sync is None or self.sync.kind() == "server":
            return None
        try:
            backend = self.sync.backend()
            if backend is None:
                return None
            blobs, _c, _m = backend.pull(None, self.sync.device)
        except Exception as e:  # noqa: BLE001 — the store away: not known
            log.info("sync: looking at the journal: %s", e)
            return None
        return any(not crypto.is_escrow(b) for b in blobs)

    def sync_fresh_key(self):
        from .sync import engine
        return engine.fresh_key(self)

    def sync_has_escrow(self, look=True):
        """Is the key in the journal under a password (seen, or found there now)? None:
        can't be told — a server keeps it under what the password makes. look=False:
        only what the rounds have seen (they keep it as they pull it), nothing asked of
        the store — a journal without one was read from its start at every look, the sync
        page waited minutes on a slow WebDAV folder (26.11, the phone's spinner)."""
        if self.sync is not None and self.sync.kind() == "server":
            return None
        if not look:
            return self.sync is not None and bool(self.store.kv_get("sync.escrow"))
        try:
            return self.sync is not None and self.sync.find_escrow() is not None
        except Exception as e:  # noqa: BLE001 — the store away: not known, so no
            log.info("sync: looking for the key in the journal: %s", e)
            return False

    def sync_setup(self, url=None, folder=None, webdav=None, invite=None):
        """Where the devices meet, from the window: written into config.toml (sync.url,
        sync.folder, sync.webdav) and used at once — sync started, moved or stopped
        without a restart; the server's invite code into the data folder (not the
        config: it makes journals). None — that one unchanged."""
        from ..i18n import _
        from . import config_edit
        from .sync.engine import save_invite, wanted
        for where in (url, webdav):  # a secret goes there: never in clear across the net
            where = str(where or "").strip()
            if where and not (where.startswith(("https://", "http://")) and
                              remote.cleartext_ok(where)):
                raise ValueError(_("sync_cleartext", where=where))
        if invite is not None:
            save_invite(self.paths, invite)
        changes = {}
        for key, value in (("url", url), ("folder", folder), ("webdav", webdav)):
            if value is not None and str(value).strip() != str(self.cfg["sync"].get(key) or ""):
                changes[("sync", key)] = str(value).strip()
        if changes:
            config_edit.save(self.paths.config_file, changes)
            for (_s, key), value in changes.items():
                self.cfg["sync"][key] = value
        if self.sync is not None:
            self.sync.stop()
            self.sync = None
        if wanted(self.cfg):
            from .sync import Sync
            self.sync = Sync(self)
            if self._poller is not None:
                self.sync.start()
        self.emit("sync_changed", None)
        return self.sync is not None

    def sync_webdav_login(self, user, password):
        """The WebDAV folder's user (config.toml) and password (the data folder, never the
        config), checked there at once: → None, or what's wrong in words (nothing kept)."""
        from ..i18n import _
        from .sync import backends, engine
        user = str(user or "").strip()
        if not user or not password:
            return _("sync_webdav_need")
        tree = backends.DavTree(self.cfg["sync"]["webdav"], user, password)
        try:
            tree.ready()
        except backends.BackendError as e:
            return _("sync_webdav_refused") if e.kind == "auth" else str(e)
        engine.save_webdav(self.paths, password)
        if user != self.cfg["sync"].get("webdav_user"):
            from . import config_edit
            config_edit.save(self.paths.config_file, {("sync", "webdav_user"): user})
            self.cfg["sync"]["webdav_user"] = user
        self.sync_setup()  # the engine anew, with it
        return None

    def sync_now(self):
        """One round at once: (sent, got), or None (sync.last says why)."""
        return self.sync.step() if self.sync else None

    def sync_status(self):
        return self.sync.status() if self.sync else None

    # the lanes' settings that travel with sync.lane_rules (core/sync): which lanes, and
    # what makes their content and their counts — two devices with the same lanes but
    # other languages or another window counted differently (08.11). (section, key);
    # named in the value by key alone for [lanes] (as fedtail 0.22 sent them, which
    # takes those and leaves the rest), "<section>.<key>" for the others
    LANE_RULE_KEYS = (("lanes", "preset"), ("lanes", "enabled"), ("lanes", "hidden"),
                      ("lanes", "custom"),
                      ("lanes", "posts_only"), ("lanes", "languages"),
                      ("lanes", "languages_in"), ("lanes", "detect_language"),
                      ("lanes", "section_order"),
                      ("feed", "repeat_boosts"), ("feed", "repeat_across_lanes"),
                      ("feed", "render_limit"),
                      ("feed", "count_filtered"))
    LANE_RULES = tuple(k for s, k in LANE_RULE_KEYS if s == "lanes")

    @staticmethod
    def _rule_name(section, key):
        return key if section == "lanes" else f"{section}.{key}"

    def _lane_rules(self):
        """What travels: the lanes' settings — and, when the set at work is one of my own
        (not one fedtail comes with), its lanes too ("set"): the other device has no
        such set to choose otherwise."""
        from . import presets
        out = {self._rule_name(s, k): self.cfg[s].get(k) for s, k in self.LANE_RULE_KEYS}
        name = self.cfg["lanes"].get("preset")
        if name not in presets.shipped():
            out["set"] = presets.lanes_of(name, self.cfg)
        return out

    def push_lane_rules(self):
        """"Send my lanes to the other devices" (≡ → Sync): this device's lanes go out as
        a change, the newest — they win on every device with sync.lane_rules, the way an
        edit would. Without the switch here: False (nothing goes)."""
        if not self.sync or not self.cfg["sync"].get("lane_rules", False):
            return False
        self.store.kv_set("lane_rules", self._lane_rules())
        self.sync.record_setting("lane_rules")
        log.info("sync: my lanes sent to the other devices")
        return True

    def sync_lane_rules_on(self):
        """sync.lane_rules turned on from ≡ → Sync: into config.toml, and sync goes on
        with it at once (no restart)."""
        from . import config_edit
        config_edit.save(self.paths.config_file, {("sync", "lane_rules"): True})
        self.cfg["sync"]["lane_rules"] = True
        if self.sync is not None:
            self.sync.what.add("lane_rules")
        log.info("sync: the lanes travel now (sync.lane_rules)")

    def sync_devices(self):
        """The other devices of this key, as the journal met them: [{"id", "name", "at",
        "lane_rules": True / False / None (an older fedtail: not said)}]."""
        known = self.store.kv_get("sync.devices") or {}
        out = []
        for dev, v in sorted(known.items(), key=lambda kv: str(kv[1].get("name") or "")):
            what = v.get("what")
            out.append({"id": dev, "name": v.get("name") or "", "at": v.get("at") or "",
                        "lane_rules": None if what is None else "lane_rules" in what})
        return out

    def _note_lane_rules(self):
        """The lanes as config.toml has them now, kept (kv "lane_rules"); changed since
        last time (edited by hand, in the lane editor) — they go to the other devices."""
        now = self._lane_rules()
        before = self.store.kv_get("lane_rules")
        if before == now:
            return
        self.store.kv_set("lane_rules", now)
        # the first time (a new device, a store started anew) is where it starts, not a
        # change: sent, it would win over the lanes the other devices have
        if self.sync and before is not None:
            self.sync.record_setting("lane_rules")

    def lanes_saved(self, cfg):
        """The lanes were written into config.toml here (the lane editor): this run takes
        them at once, and they travel (sync.lane_rules)."""
        for s, k in self.LANE_RULE_KEYS:
            self.cfg[s][k] = cfg[s][k]
        # …and the sets themselves, their words and the sections' order: the file's
        from . import presets
        for k in (*presets.TABLES, "section_order"):
            if k in cfg["lanes"]:
                self.cfg["lanes"][k] = cfg["lanes"][k]
        presets.use(self.cfg)
        self._note_lane_rules()
        self._apply_lists(list(self.lists), self.list_members)

    def _take_lane_rules(self):
        """Another device's lanes (sync.lane_rules): into this config.toml, then shown."""
        from . import config_edit
        got = self.store.kv_get("lane_rules")
        if not isinstance(got, dict):
            return
        changes = {}
        for s, k in self.LANE_RULE_KEYS:
            name = self._rule_name(s, k)
            if name in got:  # (an older device sends [lanes]' own only: the rest stays)
                changes[(s, k)] = got[name] if got[name] is not None else config_edit.UNSET
        from . import presets
        theirs = got.get("preset")
        if isinstance(theirs, str) and theirs not in presets.shipped() and \
                isinstance(got.get("set"), list) and theirs.replace("_", "").isalnum():
            # a set of the other device's own: its lanes come with its name
            changes[("lanes", config_edit.SET + theirs)] = got["set"]
        cfg, _w = config_edit.save(self.paths.config_file, changes)
        for s, k in self.LANE_RULE_KEYS:
            self.cfg[s][k] = cfg[s][k]
        for k in presets.TABLES:
            self.cfg["lanes"][k] = cfg["lanes"][k]
        presets.use(self.cfg)
        self._lane_cache.clear()  # other languages, another window: every lane anew
        self.store.kv_set("lane_rules", self._lane_rules())  # as this file reads them

    def apply_lanes_state(self, keys):
        """Another device rearranged my lanes (core/sync: the order of lists, saved tag
        lanes; with sync.lane_rules the lanes themselves) — the new values are in the
        store already: the sidebar follows."""
        log.info("sync: %s from another device", ", ".join(keys))
        if "lane_rules" in keys:
            self._take_lane_rules()
        self._apply_lists(list(self.lists), self.list_members)

    def apply_thread_state(self, root, state):
        """Another device set this thread's state (core/sync): do the same here, without
        recording it again. Blocking (asks the server for the thread)."""
        post = {"id": root}
        if state == "sub":
            subs.subscribe(self.store, self.api, post)
        else:
            subs.leave(self.store, self.api, post, quiet=state == "muted")
            if state == "left":
                self.store.quiet_set(root, False)
            self._silence_seen = {}
        log.info("sync: thread %s → %s (another device)", root, state)
        self.emit("subs_changed", root)
        self.redraw("subs", "mentions")
