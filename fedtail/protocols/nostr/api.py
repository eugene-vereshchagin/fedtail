"""The Nostr client: relays asked, their events laid out the way the core takes a
server's answers (events.py) — the methods the core calls (protocols/base.CLIENT) under
their names, a home timeline built by fedtail itself from whom the account follows.

Stage N1 (docs/en/dev/protocols.md, "Nostr"): reading. An account is a public key (an
npub, an nprofile, a NIP-05 name) or none at all; whom it follows is its contact list
(NIP-02) plus what is followed here without a key — kept in the profile's store
(``nostr.follows``), never published (that needs a signature: stage N2). The relays asked
are the configured ones (``nostr.relays``), the account's own (NIP-65) and — outbox —
each followed person's write relays. Events are checked (id and signature), deletions
(NIP-09) and expiry (NIP-40) applied. Mutes are fedtail's own (client-side moderation),
mentions from people not followed are left out unless ``nostr.mentions_from = "all"``.

Every other method of the Mastodon client the core may call answers "no such thing here"
(404), so the core hides the feature (Capabilities); writing answers 501 until stage N2."""

import contextlib
import hashlib
import json
import logging
import re
import threading
import time
from typing import Any

from ...core import remote
from ..base import CLIENT, CLIENT_EXTRA, AskFirst, Budget, Capabilities
from ..mastodon.api import ApiError
from ..mastodon.stream import StreamError
from . import bech32, events, keystore, nip06
from . import dm as dm_mod
from . import media as media_mod
from . import signer as signer_mod
from . import zaps as zaps_mod
from .channels import ChannelsMixin
from .relay import Pool
from .relay import info as relay_info
from .sets import SetsMixin, in_turn

log = logging.getLogger(__name__)
_UNSET = object()

PROTO = "nostr"
SCHEME = "nostr:"
ANON = "nostr"  # the id of "me" with no key at all: a reader of relays
PROFILE_TTL = 3600
RELAYS_TTL = 3600
RELAY_LISTS_AGAIN_S = 600  # my relay lists not published (a relay silent): tried again
MINE_RELAYS = 20     # of my write relays, so many asked for my lists
ASK_AGAIN_S = 60  # no relay answered about someone: asked again so soon, not in an hour
CONTACTS_TTL = 300
ABSENT_S = 600  # an event the relays didn't have: "no such thing" for so long, not asked
NIP05 = re.compile(r"^(?:nostr:)?([\w.+-]+@)?([a-z0-9-]+(?:\.[a-z0-9-]+)+)$", re.I)

DEFAULTS: dict = {"relays": [], "verify": True, "web_checks": True, "publish_relays": True,
                  "outbox": True, "max_relays": 12,
                  "timeout_seconds": 8, "mentions_from": "followed", "search_relays": [],
                  "counts": True, "keyring": "auto", "media_servers": [],
                  "private_lists": True, "relay_auth": True, "community_unapproved": False,
                  "zaps": False, "zap_sats": 21}
KEEP_AHEAD_S = 600   # an event of mine dated later than now and this isn't kept
WEB_OK_TTL = 86400   # a site's confirmation (NIP-05, a zapper's key) — asked after a day
WEB_BAD_TTL = 3600   # no confirmation (or the site down) — after an hour
WEB_QUEUE_MAX = 500  # sites waiting to be asked at most (more: asked at a later look)
WEB_KEEP = 5000      # answers kept in the profile's store, of each sort
INVOICE_S = 3600  # a Lightning invoice lives an hour unless it says otherwise (BOLT-11)
NIPS_TTL = 86400      # what a relay says it can (NIP-11) — asked again after a day
SUGGEST_TTL = 600     # suggestions worked out — kept so long
COUNT_TTL = 120       # a note's replies, reposts, likes — counted again after so long
INTERACTIONS = (events.NOTE, events.REPOST, events.REACTION, events.GENERIC_REPOST,
                events.ZAP_RECEIPT)

MAX_MEDIA = 4  # pictures in a note: as a Mastodon server's (they are links in the text)

# what a Nostr account has none of (the core's feature words: Core.supports)
MISSING = frozenset("""announcement_reactions cancel_scheduled collections delivery_report directory
    dismiss dismiss_announcement dismiss_one domain_blocks endorse familiar
    featured_tags featured_tag_suggestions filter_status followers_counted friend_requests
    grouped
    interactions link_timeline notification_policy notify_posts preferences
    push_subscribe push_unsubscribe remove_follower scheduled set_note
    set_notification_policy status_history thread_follow translate
    translation_languages trends_tags trends_statuses trends_links markers""".split())


# a report's category (Mastodon's) as NIP-56's type
REPORT_TYPES = {"spam": "spam", "legal": "illegal", "violation": "other", "other": "other"}


def _newest_versions(evs):
    """Of an article's versions (one address, NIP-23), the newest only; the rest as given."""
    best = {}
    for e in evs:
        a = events.address(e)
        if a and (a not in best or e["created_at"] > best[a]["created_at"]):
            best[a] = e
    return [e for e in evs if not events.address(e) or best[events.address(e)] is e]


# a kind 0's own fields, as the profile editor shows them: (the field's name, the key),
# and the names a person may type for each
PROFILE_FIELDS = (("Website", "website"), ("⚡", "lud16"), ("NIP-05", "nip05"))
_FIELD_NAMES = {"website": "website", "web": "website", "site": "website", "url": "website",
                "сайт": "website", "⚡": "lud16", "lightning": "lud16", "lud16": "lud16",
                "ln": "lud16", "nip-05": "nip05", "nip05": "nip05"}


def capabilities(inst=None, v2=None):
    """What a Nostr account can do here (stage N3): read, and write with a signer."""
    caps = Capabilities(software="nostr", software_sure=True, version="N3",
                        max_characters=100000, max_media=MAX_MEDIA, max_poll_options=10,
                        max_profile_fields=len(PROFILE_FIELDS))
    caps.missing |= set(MISSING)
    return caps


def wants(text):
    """Does what a person typed at login name a Nostr account (npub, nprofile, a key in
    hex, nostr:…, a relay's wss:// address, the word "nostr", a seed phrase)?"""
    words, phrase = _phrase_apart(_words(text))
    if phrase:
        return all(_is_ours(w) for w in words)
    return bool(words) and all(_is_ours(w) for w in words) and any(
        w.lower() in ("nostr", "nostr:") or w.lower().startswith(
            ("npub1", "nprofile1", "nostr:", "wss://", "ws://", "nsec1", "bunker://"))
        or events._HEX.match(w) for w in words)


def _words(text):
    return [w for w in re.split(r"[\s,;]+", (text or "").strip()) if w]


def _phrase_apart(words):
    """(the other words, a seed phrase's words — NIP-06 — or []): the plain lowercase
    words typed, when there are 12–24 of them."""
    plain = [w for w in words if w.isascii() and w.isalpha() and w.lower() != "nostr"]
    if nip06.looks_like(plain):
        return [w for w in words if w not in plain], plain
    return words, []


def _is_ours(word):
    low = word.lower()
    return low in ("nostr", "nostr:") or low.startswith(("npub1", "nprofile1", "nostr:",
                                                         "wss://", "ws://", "nsec1",
                                                         "bunker://",
                                                         "nostr+walletconnect://")) or \
        bool(events._HEX.match(low))


def parse_login(text, session=None):
    """What was typed → (the account's address "nostr:npub1…" — "nostr:" with no key —,
    the relays it names). ValueError if it names nothing Nostr can read. An nsec1… names
    its own account (the key itself goes to the client: NostrApi.login_with); a
    bunker://… names none until its signer says whose key it holds."""
    who, relays = None, []
    words, phrase = _phrase_apart(_words(text))
    if phrase:
        try:
            who = signer_mod.pubkey_of(nip06.secret_from(" ".join(phrase)).hex())
        except ValueError:
            raise ValueError("phrase") from None
    for w in words:
        low = w.lower()
        if low in ("nostr", "nostr:"):
            continue
        if low.startswith("bunker://"):
            try:
                signer_mod.parse_bunker(w)
            except ValueError:
                raise ValueError("bunker") from None
            continue
        if low.startswith("nostr+walletconnect://"):  # a wallet for zaps (N6): no account
            try:
                zaps_mod.parse_wallet(w)
            except ValueError:
                raise ValueError("wallet") from None
            continue
        if low.startswith("nsec1"):
            try:
                who = signer_mod.pubkey_of(signer_mod.secret_of(w) or "")
            except ValueError:
                raise ValueError("nsec") from None
            continue
        if low.startswith(("wss://", "ws://")):
            r = events.norm_relay(w)
            if not r:
                raise ValueError(w)
            relays.append(r)
            continue
        if events._HEX.match(low):
            who = low
            continue
        if low.startswith("nostr:") and "@" in low:
            pk, more = nip05(w[6:], session)
            if not pk:
                raise ValueError(w)
            who = pk
            relays += more
            continue
        try:
            ref = bech32.parse(w)
        except ValueError:
            raise ValueError(w) from None
        if ref["type"] != "pubkey":
            raise ValueError(w)
        who = ref["pubkey"]
        relays += ref["relays"]
    relays = [r for r in dict.fromkeys(events.norm_relay(r) for r in relays) if r]
    return SCHEME + (bech32.npub(who) if who else ""), relays


def address(text):
    """The login's address (Protocol.address): "nostr:npub1…" or "nostr:"."""
    return parse_login(text)[0]


def login_settings(text):
    """Settings a login typed brings: the relays it names go into nostr.relays."""
    return {("nostr", "relays"): parse_login(text)[1]}


def nip05(name, session=None, timeout=10):
    """NIP-05: name@domain → (pubkey, [relays]) from the domain's nostr.json; (None, [])."""
    import requests
    m = NIP05.match((name or "").strip())
    if not m:
        return None, []
    local = (m.group(1) or "_@")[:-1].lower()
    domain = m.group(2).lower()
    try:
        r = (session or requests).get(f"https://{domain}/.well-known/nostr.json",
                                      params={"name": local}, timeout=timeout,
                                      allow_redirects=False,
                                      headers={"User-Agent": "fedtail"})
        got = r.json() if r.ok else {}
    except Exception as e:  # noqa: BLE001 — no such site, not JSON
        log.info("nip05 %s: %s", domain, type(e).__name__)
        return None, []
    got = got if isinstance(got, dict) else {}
    names = got.get("names")
    pk = names.get(local) if isinstance(names, dict) else None
    if not isinstance(pk, str) or not events._HEX.match(pk.lower()):
        return None, []
    pk = pk.lower()
    lists = got.get("relays")
    relays = lists.get(pk) if isinstance(lists, dict) else None
    relays = relays if isinstance(relays, list) else []
    return pk, [r for r in (events.norm_relay(x) for x in relays if isinstance(x, str)) if r]


def _option_id(i):
    """A poll option's id (NIP-88: any short word): random, so two polls differ."""
    import secrets
    return f"{i}{secrets.token_hex(3)}"


def _no(name):
    def method(*_a, **_kw):
        raise ApiError(404, f"Nostr: no {name}")
    method.__name__ = name
    return method


POW_MAX = 28  # NIP-13: past this the work takes too long here


def _pow_asked(words):
    """The difficulty a relay's refusal asks; 0. The largest number said: "pow: difficulty
    20 is required", NIP-01's "pow: difficulty 26 is less than 30" (30, not 26)."""
    text = str(words or "")
    if not text.startswith("pow:"):
        return 0
    return max((int(n) for n in re.findall(r"\d+", text) if len(n) < 4), default=0)


def _read_only(*_a, **_kw):
    raise ApiError(501, "Nostr: this account reads only — writing comes with a key "
                        "(stage N2)")


class NostrApi(ChannelsMixin, SetsMixin):
    """The client the core talks to for a Nostr account (see the module's words)."""

    proto = PROTO
    has_stream = False  # no server's stream: live() keeps the relays' subscriptions

    web_background = True  # sites asked in a thread of their own (tests: _web_drain)

    def __init__(self, server=SCHEME, token=None, session=None, pool=None):
        self.base = (server or SCHEME).strip()
        if not self.base.startswith(SCHEME):
            self.base = SCHEME + self.base
        self.host = "nostr"
        self.budget = Budget()
        self.requests = 0
        self.session = session
        key = self.base[len(SCHEME):]
        self.me_key = None
        if key:
            try:
                ref = bech32.parse(key)
                self.me_key = ref.get("pubkey")
            except ValueError:
                self.me_key = key if events._HEX.match(key) else None
        if token and events._HEX.match(str(token)):
            self.me_key = str(token)
        self.cfg: dict = dict(DEFAULTS)
        self.pool = pool or Pool(verify=True, timeout=DEFAULTS["timeout_seconds"])
        self.pool.authenticator = self._auth_sign  # NIP-42, when a relay asks
        self.pool.me = lambda: self.me_key
        self.pool.own = self._own_relay  # others only at public addresses
        self._zapping = set()  # the zaps being paid now ("whom post msats")
        self._gaps = {}    # what _back got of a long gap: {question: (since, when, events)}
        self.store = None
        self._kv = {}
        self._kept = None  # my lists' newest versions seen: _keep_mine
        self._relay_lists_done = False  # my 10002/10050 looked at: _publish_relay_lists
        self._web = {}  # what sites said: {"nip05"|"zapper": {key: [when, answer]}}
        self._web_queue = []
        self._web_busy = False
        self._web_dirty = set()
        self._lock = threading.RLock()
        self._profiles = {}   # pubkey -> (when asked, kind 0 event or None)
        self._relay_lists = {}  # pubkey -> (write, read, when asked)
        self._mine_lock = threading.RLock()  # sets.in_turn
        self._turn_depth = 0  # how deep in one change (_turn)
        self._mine_got: Any = None  # (my key, what _mine_round got): this change's
        # (my key, when, the settings' relays, my write relays or None): surely read
        self._mine_home: Any = (None, 0.0, [], None)
        self._relay_lists_again = 0.0  # not published yet: not tried before this time
        self._contacts = {}   # pubkey -> (when asked, [pubkeys], created_at)
        self._events = {}     # id -> event (bounded)
        self._deleted = {}    # id -> {pubkeys whose deletion names it} (NIP-09)
        self._deleted_at = {}  # an address -> the time of its author's deletion of it
        self._absent = {}     # id -> when the relays (and its hints) had no such event
        self._suggested = (0.0, [])  # (when, [(pubkey, source)])
        self._counted = {}    # note id -> (when, (replies, reposts, likes, mine x2, emoji))
        self.data_dir = None  # the profile's data folder (the remote signer's file)
        self._signer: Any = _UNSET
        self._poll_counts = {}  # poll id -> (when, ({option: votes}, voters, [mine]))
        self._uploads = {}    # media id (the file's sha256) -> {url, type, sha256, dim, alt}
        self._dms: dict | None = None  # message id -> the message (a rumor, opened): dm.py
        self._dm_wraps = set()  # wraps (and kind 4s) opened or given up: not again
        self._dm_asked = 0.0
        # messages, by (me, relay): how far read, the page it manages, read now, too slow
        # to wait for, and what came: _letters_to_me
        self._dm_places: dict = {}
        self._dm_limit: dict = {}
        self._dm_calm: dict = {}
        self._dm_good: dict = {}
        self._dm_reading: set = set()
        self._dm_slow: set = set()
        self._dm_heard: set = set()
        self._dm_late: dict = {}
        self._dm_waiting = 0
        self._dm_turn = threading.Condition()
        self._dm_lock = threading.RLock()  # a message sent while others are fetched

    # ---- what the core gives the client --------------------------------------------------
    def use(self, store=None, cfg=None, data_dir=None):
        """The profile's store (where follows without a key are kept), its settings and
        its data folder (where a remote signer's address is kept)."""
        if data_dir is not None:
            self.data_dir = str(data_dir)
        if store is not None:
            self.store = store
        if cfg is not None:
            got = dict(DEFAULTS)
            got.update(cfg.get("nostr") or {})
            self.cfg = got
            keystore.choose(str(got.get("keyring") or "auto"))
            self.pool.verify = bool(got["verify"])
            self.pool.timeout = float(got["timeout_seconds"])
        return self

    def _get(self, key, default=None):
        if self.store is not None:
            return self.store.kv_get("nostr." + key, default)
        return self._kv.get(key, default)

    def _set(self, key, value):
        if self.store is not None:
            self.store.kv_set("nostr." + key, value)
        else:
            self._kv[key] = value

    def __getattr__(self, name):
        if name in CLIENT or name in CLIENT_EXTRA:
            return _no(name)
        raise AttributeError(name)

    # ---- login: no server to allow fedtail, nothing to paste -----------------------------
    def register_app(self, *_a, **_kw):
        return {"client_id": "nostr", "client_secret": ""}

    def authorize_url(self, *_a, **_kw):
        return ""  # no browser step: the login is done at once (Core.login_without_code)

    def get_token(self, *_a, **_kw):
        return self.me_key or ANON

    def revoke(self, *_a, **_kw):
        return None

    # ---- relays -----------------------------------------------------------------------------
    def _base_relays(self):
        """The configured relays and my own (NIP-65), as written."""
        out = [r for r in (events.norm_relay(x) for x in self.cfg.get("relays") or ()) if r]
        if self.me_key:
            w, r, _t = self._relays_of([self.me_key]).get(self.me_key, ((), (), 0))
            out += list(w) + list(r)
        return list(dict.fromkeys(out))

    def _own_relay(self, url):
        """Is it the reader's own choice — the settings' or their own list's — and not a
        stranger's word? (asks nothing: a connection being made waits for it)"""
        conf = [*(self.cfg.get("relays") or ()), *(self.cfg.get("search_relays") or ())]
        w, r, _t = self._relay_lists.get(self.me_key, ((), (), 0))
        return url in {events.norm_relay(x) for x in conf} | set(w) | set(r)

    def _web_session(self):
        """What sites strangers name (NIP-05, a Lightning address) are asked with: public
        addresses only (core.remote). Not on self.session: media servers are asked with
        it, and those may be at home."""
        import requests
        s = self.session
        return remote.pinned(None if isinstance(s, requests.Session) else s)

    def _ask(self, filters, relays=None, timeout=None, answered=None, patient=False,
             raw=None):
        relays = relays if relays is not None else self._base_relays()
        if not relays:
            raise ApiError(503, "Nostr: no relay to ask — add one (nostr.relays)")
        # a question with strangers' hints goes to so many of them at most
        cap = max(1, int(self.cfg.get("max_relays") or 12))
        relays = list(dict.fromkeys(relays))
        over = [u for u in relays if u not in self.pool.mine and not self._own_relay(u)][cap:]
        relays = [u for u in relays if u not in over]
        self.requests += 1
        try:
            got = self.pool.query(filters, relays, timeout=timeout, answered=answered,
                                  patient=patient, **({} if raw is None else {"raw": raw})) \
                if answered is not None or patient \
                else self.pool.query(filters, relays, timeout=timeout)
        except StreamError as e:
            raise ApiError(503, f"Nostr: {e}") from None
        now = time.time()
        out = []
        with self._lock:
            for ev in got:
                if ev["kind"] == events.DELETION:
                    for d in events.deleted_ids(ev):
                        self._deleted.setdefault(d, set()).add(ev["pubkey"])
                    for a in events.deleted_addresses(ev):
                        self._deleted_at[a] = max(self._deleted_at.get(a, 0),
                                                  ev["created_at"])
            if len(self._deleted) > 50000:
                self._deleted.clear()
            for ev in got:
                if self._gone(ev) or events.expired(ev, now):
                    continue
                if len(self._events) > 20000:
                    self._events.clear()
                self._events[ev["id"]] = ev
                out.append(ev)
        for ev in got:
            if ev["pubkey"] == self.me_key and ev["kind"] == events.DELETION:
                self._tomb_mine(ev)
        for ev in out:
            if ev["pubkey"] == self.me_key and events.kept_kind(ev["kind"]):
                self._keep_mine(ev)
        return out

    # ---- my replaceable events: never built anew from a partial answer -----------------
    def _kept_all(self):
        if self._kept is None:
            got = self._get("mine")
            self._kept = dict(got) if isinstance(got, dict) else {}
        return self._kept

    def _keep_mine(self, ev, sent=False):
        """The newest version of a list (or the profile, the follow list) of mine seen,
        kept in the profile's store: a relay that answers late, or with an older one, then
        can't make a change here drop what was there. Only what is surely mine: signed by
        my key (checked here whatever nostr.verify says) and not from the future — what is
        kept is what I sign anew."""
        if not sent and (ev["created_at"] > time.time() + KEEP_AHEAD_S
                         or not events.valid(ev, True)):
            return
        key = f"{ev['kind']}:{events.tag_value(ev, 'd') or '' if ev['kind'] >= 30000 else ''}"
        self._kept_put(key, {k: v for k, v in ev.items() if not k.startswith("_")}, sent)

    def _kept_put(self, key, ev, sent=False):
        with self._lock:
            kept = self._kept_all()
            old = kept.get(key)
            if old and old.get("pubkey") == ev["pubkey"] and (
                    old.get("created_at", 0) > ev["created_at"]
                    or old.get("created_at", 0) == ev["created_at"] and not sent):
                return
            kept[key] = ev
            self._set("mine", dict(kept))

    def _tomb_mine(self, ev, sent=False):
        """A deletion of a set of mine (NIP-09, by its address): kept as its newest
        "version", so the copy kept before doesn't bring the set back."""
        if not sent and (ev["created_at"] > time.time() + KEEP_AHEAD_S
                         or not events.valid(ev, True)):
            return
        for a in events.deleted_addresses(ev):
            kind, _pk, d = (a.split(":", 2) + ["", ""])[:3]
            if events.number(kind, 65535) is not None and events.kept_kind(int(kind)):
                self._kept_put(f"{int(kind)}:{d}", {"pubkey": ev["pubkey"], "tomb": True,
                                                    "created_at": ev["created_at"]}, sent)

    def _kept_mine(self, kind, d=""):
        with self._lock:
            ev = self._kept_all().get(f"{kind}:{d if kind >= 30000 else ''}")
        return None if ev is None or ev.get("tomb") or ev.get("pubkey") != self.me_key \
            or self._gone(ev) else dict(ev)

    # asked together: one change needs most of them, and a silent relay is waited for once
    MINE = (events.PROFILE, events.CONTACTS, events.RELAYS, dm_mod.DM_RELAYS)

    @contextlib.contextmanager
    def _turn(self):
        """One change of what is mine, from reading to publishing: alone (sets.in_turn),
        what the relays said at its start good for all of it."""
        with self._mine_lock:
            if not self._turn_depth:
                self._mine_got = None
            self._turn_depth += 1
            try:
                yield
            finally:
                self._turn_depth -= 1

    def _mine_round(self):
        """What my relays say of me (MINE) → (events, relays asked, those that answered in
        full, the settings' relays, my write relays — kind 10002, None: not found). The
        settings' are asked first, then those my list names. Without nostr.gone_relays."""
        if self._mine_got is not None and self._mine_got[0] == self.me_key:
            return self._mine_got[1]
        gone = {events.norm_relay(x) for x in self.cfg.get("gone_relays") or ()}
        base = [r for r in dict.fromkeys(events.norm_relay(x) for x in
                                         self.cfg.get("relays") or ()) if r and r not in gone]
        got: list = []
        asked: list = []
        answered: list = []
        home = None
        for _again in range(3):  # (a newer list on the relays the older one names)
            newest = max([e for e in got if e["kind"] == events.RELAYS
                          and e["pubkey"] == self.me_key]
                         + [e for e in [self._kept_mine(events.RELAYS)] if e],
                         key=lambda e: e["created_at"], default=None)
            if newest is not None:
                w, r = events.relay_list(newest)
                home = [u for u in w if u not in gone][:MINE_RELAYS]
                with self._lock:
                    self._relay_lists[self.me_key] = (w, r, time.time())
            rest = [u for u in dict.fromkeys(base + (home or [])) if u not in asked]
            if not rest:
                break
            asked += rest
            try:
                got += self._ask([{"kinds": list(self.MINE), "authors": [self.me_key],
                                   "limit": 200}], rest, answered=answered, patient=True)
            except ApiError as e:
                log.info("nostr: my lists: %s", e)
        out = (got, asked, set(answered), base, home)
        if self._turn_depth:
            self._mine_got = (self.me_key, out)
        if home is not None or base and set(base) <= out[2]:  # surely read
            self._mine_home = (self.me_key, time.time(), base, home)
        return out

    def _ask_mine(self, kind, extra=(), what="list", full=False):
        """My events of this kind, asked to be built anew on — or 503, nothing changed. A
        list published again from "none" or an old answer replaces the real one
        everywhere, so: every relay my own list of relays names (with no such list found —
        every one of the settings) must have answered — or some, if they have a version
        no older than the newest known here since all of them did (_sure). full: with
        nothing found, those of the settings in any case. A relay that is no more is named in
        nostr.gone_relays — by the reader, not guessed."""
        me, at, base, home = self._mine_home
        if kind in self.MINE or me != self.me_key or time.time() - at > RELAYS_TTL:
            got, asked, answered, base, home = self._mine_round()
        else:
            got, asked, answered = [], base + [u for u in home or () if u not in base], None
        if kind not in self.MINE:
            said: list = []
            relays = [u for u in asked if answered is None or u in answered]
            try:
                got = self._ask([{"kinds": [kind], "authors": [self.me_key], "limit": 200},
                                 *extra], relays, answered=said, patient=True) if relays else []
            except ApiError as e:
                log.info("nostr: my %s: %s", what, e)
                got = []
            answered = set(said)
        with self._lock:
            found = any(e["kind"] == kind and e["pubkey"] == self.me_key for e in got) or \
                any(k.startswith(f"{kind}:") and v.get("pubkey") == self.me_key
                    for k, v in self._kept_all().items())
        whole = found or set(base) <= answered
        newest = max((e["created_at"] for e in got if e["kind"] == kind
                      and e["pubkey"] == self.me_key), default=0)
        all_of = set(home or base) <= answered
        known = self._sure().get(str(kind))
        # (known 0 — "there was none" — says nothing of a relay that is silent now)
        some_of = bool(set(home or base) & answered and known and newest >= known)
        if answered and all_of:
            self._sure_put(kind, newest)
        if not answered or not (all_of or some_of) or full and not whole:
            silent = [u for u in (home or base) + base if u not in answered]
            raise ApiError(503, f"Nostr: your {what} couldn't be read in full — nothing "
                                "changed, so nothing of it is lost; try again. No answer: "
                                f"{', '.join(dict.fromkeys(silent)) or 'no relay is set'} (one "
                                "gone for good: name it in nostr.gone_relays)")
        return got

    def _sure(self):
        """{kind: the date of my newest event of it when all my relays had answered, or of
        one published here since} (0: there was none), kept in the profile."""
        got = self._get("mine_sure")
        return got.get("kinds") or {} if isinstance(got, dict) and \
            got.get("me") == self.me_key else {}

    def _sure_put(self, kind, at):
        with self._lock:
            was = self._sure()
            if at > was.get(str(kind), -1):
                self._set("mine_sure", {"me": self.me_key, "kinds": {**was, str(kind): at}})

    def _base_for(self, kind, what, full=False):
        """The newest of my replaceable event (kind 0, 3, 1xxxx), a new version built on:
        the relays' answer or the one kept here, whichever is newer."""
        got = self._ask_mine(kind, what=what, full=full)
        newest = max((e for e in got if e["kind"] == kind and e["pubkey"] == self.me_key),
                     key=lambda e: e["created_at"], default=None)
        kept = self._kept_mine(kind)
        if kept and (newest is None or kept["created_at"] > newest["created_at"]):
            log.info("nostr: kind %d: the relays had an older version than the one seen here",
                     kind)
            newest = kept
        return newest

    def _gone(self, ev):
        """Deleted (NIP-09) — by its own author: anyone else's deletion is nothing; an
        article, by its address too (every version not newer than the deletion)."""
        if ev["pubkey"] in self._deleted.get(ev["id"], ()):
            return True
        addr = events.address(ev)
        return bool(addr) and ev["created_at"] <= self._deleted_at.get(addr, -1)

    def _relays_of(self, pubkeys):
        """{pubkey: (write, read, asked)} — NIP-65 lists, asked for those not known."""
        now = time.time()
        with self._lock:
            want = [p for p in pubkeys if p not in self._relay_lists or
                    now - self._relay_lists[p][2] > RELAYS_TTL]
        base = [r for r in (events.norm_relay(x) for x in self.cfg.get("relays") or ()) if r]
        for i in range(0, len(want) if base else 0, 500):
            some = want[i:i + 500]
            answered: list = []
            try:
                got = self._ask([{"kinds": [events.RELAYS], "authors": some}], base,
                                answered=answered)
            except ApiError as e:
                log.info("nostr: relay lists: %s", e)
                got = []
            newest = {}
            for ev in got:
                if ev["kind"] == events.RELAYS and \
                        ev["created_at"] >= newest.get(ev["pubkey"], {}).get("created_at", -1):
                    newest[ev["pubkey"]] = ev
            with self._lock:
                for p in some:
                    if p in newest:
                        w, r = events.relay_list(newest[p])
                    else:  # (not found now: what was known stays)
                        w, r, _t = self._relay_lists.get(p, ([], [], 0))
                    known = p in newest or answered
                    self._relay_lists[p] = (w, r, now if known else
                                            now - RELAYS_TTL + ASK_AGAIN_S)
        with self._lock:
            return {p: self._relay_lists.get(p, ((), (), 0)) for p in pubkeys}

    def _relays_for(self, authors, read=False):
        """Where to ask for these people's posts (outbox): the base relays and up to two
        of each one's write relays (their read relays — read=True: where answers to them
        go), at most nostr.max_relays."""
        out = self._base_relays()
        if self.cfg.get("outbox", True) and authors:
            lists = self._relays_of(list(authors))
            count = {}
            for p in authors:
                w, r, _t = lists.get(p, ((), (), 0))
                for url in list(r if read else w)[:2]:
                    count[url] = count.get(url, 0) + 1
            out += [u for u, _n in sorted(count.items(), key=lambda x: -x[1])]
        cap = max(1, int(self.cfg.get("max_relays") or 12))
        return list(dict.fromkeys(out))[:max(cap, len(self._base_relays()))]

    # ---- people --------------------------------------------------------------------------
    def _profiles_of(self, pubkeys):
        """{pubkey: profile dict} — kind 0, asked for those not known (an hour)."""
        pubkeys = [p for p in dict.fromkeys(pubkeys) if p and events._HEX.match(p)]
        now = time.time()
        with self._lock:
            want = [p for p in pubkeys if p not in self._profiles or
                    now - self._profiles[p][0] > PROFILE_TTL]
        if want:
            newest, unheard = {}, set()
            for chunk in (want[i:i + 300] for i in range(0, len(want), 300)):
                answered: list = []
                try:
                    got = self._ask([{"kinds": [events.PROFILE], "authors": chunk}],
                                    self._relays_for(chunk), answered=answered)
                except ApiError as e:
                    log.info("nostr: profiles: %s", e)
                    got = []
                for ev in got:
                    if ev["kind"] == events.PROFILE and \
                            ev["created_at"] >= newest.get(ev["pubkey"], {}).get("created_at", -1):
                        newest[ev["pubkey"]] = ev
                if not answered:
                    unheard.update(chunk)
            with self._lock:
                for p in want:  # (not found now: the name known stays)
                    ev = newest.get(p) or self._profiles.get(p, (0, None))[1]
                    self._profiles[p] = (now if p in newest or p not in unheard else
                                         now - PROFILE_TTL + ASK_AGAIN_S, ev)
        with self._lock:
            out = {p: events.profile(self._profiles[p][1]) if self._profiles.get(p, (0, None))[1]
                   else {} for p in pubkeys}
        return {p: self._nip05_mark(p, prof) for p, prof in out.items()}

    # ---- what only a site can confirm (nostr.web_checks), asked in the background -----
    def _web_known(self, what):
        if what not in self._web:
            got = self._get(what)
            self._web[what] = dict(got) if isinstance(got, dict) else {}
        return self._web[what]

    def _web_said(self, what, key, ask):
        """What a site said about key (kept a day; a refusal or no answer an hour), or
        None: not known yet — ask() is called in the background, the next look has it."""
        if not self.cfg.get("web_checks", True):
            return None
        with self._lock:
            got = self._web_known(what).get(key)
            fresh = got and time.time() - got[0] < (WEB_OK_TTL if got[1] else WEB_BAD_TTL)
            start = False
            if not fresh and len(self._web_queue) < WEB_QUEUE_MAX and \
                    (what, key) not in [q[:2] for q in self._web_queue]:
                self._web_queue.append((what, key, ask))
                start = self.web_background and not self._web_busy
                if start:
                    self._web_busy = True
        if start:
            threading.Thread(target=self._web_drain, daemon=True,
                             name="fedtail-nostr-web").start()
        return got[1] if got else None

    def _web_drain(self):
        """The sites in the queue asked, one by one."""
        try:
            while True:
                with self._lock:
                    if not self._web_queue:
                        self._web_busy = False
                        for what in self._web_dirty:  # written once the queue is empty
                            self._set(what, dict(self._web_known(what)))
                        self._web_dirty.clear()
                        return
                    what, key, ask = self._web_queue.pop(0)
                try:
                    answer = ask()
                except Exception as e:  # noqa: BLE001 — a site's odd answer: not confirmed
                    log.info("nostr: a site's check failed: %s", type(e).__name__)
                    answer = False
                with self._lock:
                    known = self._web_known(what)
                    known[key] = [time.time(), answer]
                    if len(known) > WEB_KEEP:
                        for k in sorted(known, key=lambda k: known[k][0])[:len(known) // 5]:
                            known.pop(k, None)
                    self._web_dirty.add(what)
        except BaseException:
            with self._lock:
                self._web_busy = False
            raise

    def _nip05_mark(self, pubkey, prof):
        """The profile with "_nip05_ok" when its name@domain (NIP-05) is the domain's word
        for this key: events.account shows the name then, else the npub — anyone can write
        any name into a profile."""
        name = str(prof.get("nip05") or "").strip().lower()
        if not name:
            return prof
        ok = self._web_said("nip05", f"{pubkey} {name}",
                            lambda: nip05(name, self._web_session(), timeout=5)[0] == pubkey)
        return dict(prof, _nip05_ok=True) if ok else prof

    def _zapper(self, pubkey):
        """The key the wallet service of this person signs zap receipts with (their
        Lightning address's nostrPubkey), or None while not known: a receipt counts only
        when it is theirs — anyone can publish a 9735 (NIP-57, appendix F)."""
        endpoint = zaps_mod.lnurl_of(self._profiles_of([pubkey]).get(pubkey) or {})
        if endpoint is None:
            return None
        return self._web_said("zapper", endpoint, lambda: zaps_mod.lnurl_pubkey(
            self._web_session(), endpoint)) or None

    def _name(self, pubkey):
        with self._lock:
            ev = self._profiles.get(pubkey, (0, None))[1]
        if ev is None:
            return None
        prof = events.profile(ev)
        return prof.get("name") or prof.get("display_name") or None

    def _account(self, pubkey, prof=None):
        if prof is None:
            prof = self._profiles_of([pubkey]).get(pubkey, {})
        return events.account(pubkey, prof)

    def _contacts_of(self, pubkey):
        """Whom this person follows (their newest kind 3), asked again after 5 minutes."""
        now = time.time()
        with self._lock:
            got = self._contacts.get(pubkey)
        if got and now - got[0] < CONTACTS_TTL:
            return list(got[1])
        try:
            evs = self._ask([{"kinds": [events.CONTACTS], "authors": [pubkey], "limit": 1}],
                            self._relays_for([pubkey]))
        except ApiError as e:
            log.info("nostr: contacts: %s", e)
            return list(got[1]) if got else []
        newest = max((e for e in evs if e["kind"] == events.CONTACTS
                      and e["pubkey"] == pubkey),
                     key=lambda e: e["created_at"], default=None)
        follows = events.follows(newest) if newest else []
        with self._lock:
            self._contacts[pubkey] = (now, follows, newest["created_at"] if newest else 0)
        return follows

    def my_follows(self):
        """Whom I follow: my contact list (NIP-02) and what was followed here, less what
        was let go here."""
        local = self._get("follows", {}) or {}
        add, drop = list(local.get("add") or []), set(local.get("drop") or [])
        mine = self._contacts_of(self.me_key) if self.me_key else []
        return [p for p in dict.fromkeys(mine + add) if p not in drop]

    def _muted(self):
        """Whom I don't see: muted or blocked here, and my mute list (NIP-51)."""
        return set(self._get("mutes", []) or []) | set(self._get("blocks", []) or []) | \
            self._muted_on_relays()

    # ---- events → statuses -----------------------------------------------------------------
    def _event(self, eid, relays=()):
        with self._lock:
            ev = self._events.get(eid)
            gone = time.time() - self._absent.get(eid, -1e9) < ABSENT_S
        if ev is not None:
            return ev
        if gone and not relays:  # asked a moment ago, with its hints: not asked again
            return None
        got = self._ask([{"ids": [eid]}], list(dict.fromkeys(list(relays) +
                                                            self._base_relays())))
        found = next((e for e in got if e["id"] == eid), None)
        if found is None:
            self._note_absent([eid])
        return found

    def _note_absent(self, ids):
        now = time.time()
        with self._lock:
            if len(self._absent) > 20000:
                self._absent.clear()
            for i in ids:
                self._absent[i] = now

    def _events_by_id(self, ids, relays=()):
        ids = [i for i in dict.fromkeys(ids) if i]
        with self._lock:
            have = {i: self._events[i] for i in ids if i in self._events}
        want = [i for i in ids if i not in have]
        if want:
            try:
                for ev in self._ask([{"ids": want[:500]}],
                                    list(dict.fromkeys(list(relays) + self._base_relays()))):
                    have[ev["id"]] = ev
                self._note_absent([i for i in want[:500] if i not in have])
            except ApiError as e:
                log.info("nostr: events by id: %s", e)
        return have

    def _statuses(self, evs, quotes=True, parents=True, counts=True, alt=False):
        """Events → statuses, newest first: notes and reposts; profiles asked for every
        author and every person named, the reposted and quoted notes fetched. parents:
        the notes these answer fetched too, in the same question, with their authors —
        the core asks for each parent by itself (status()), and is answered from memory
        then, not with a question to the relays each (19 s of a first round, 17.12)."""
        evs = _newest_versions([e for e in evs if (e["kind"] in events.SHOWN or
                                                   alt and events.alt_shown(e))
                                and not self._gone(e)])
        muted = self._muted()
        inner, want = {}, []
        for ev in evs:
            if ev["kind"] in (events.REPOST, events.GENERIC_REPOST):
                got, rid = events.reposted(ev)
                if got is not None and self.pool.ok(got):
                    inner[ev["id"]] = got
                elif rid:
                    want.append((ev["id"], rid, events.relay_hints(ev)))
        if want:
            found = self._events_by_id([w[1] for w in want],
                                       [h for w in want for h in w[2]])
            for rep, rid, _h in want:
                if rid in found:
                    inner[rep] = found[rid]
        notes = [e for e in evs if e["kind"] in events.NOTES or events.alt_shown(e)] + \
            [e for e in inner.values() if e["kind"] in events.NOTES]
        qids = {events.quoted(e) for e in notes if quotes and events.quoted(e)}
        pids = {events.thread_refs(e)[1] for e in notes if parents} - {None}
        hints = [h for e in notes for h in events.relay_hints(e)][:6]
        more = self._events_by_id(list(qids | pids), hints) if qids or pids else {}
        quoted = {i: more[i] for i in qids if i in more}
        people = {e["pubkey"] for e in evs} | {e["pubkey"] for e in inner.values()} | \
            {e["pubkey"] for e in more.values()}
        for e in notes + list(quoted.values()):
            for m in bech32.FOUND.finditer(e.get("content") or ""):
                try:
                    ref = bech32.parse(m.group(1))
                except ValueError:
                    continue
                if ref["type"] == "pubkey":
                    people.add(ref["pubkey"])
        profiles = self._profiles_of(list(people))

        def acc(p):
            return events.account(p, profiles.get(p) or {})

        def note(e, depth=0):
            q = None
            qid = events.quoted(e)
            if qid and qid in quoted and depth < 1 and quoted[qid]["kind"] in events.NOTES:
                try:
                    q = note(quoted[qid], depth + 1)
                except Exception:  # noqa: BLE001 — the post is shown without it
                    log.exception("nostr: a quoted event not shown: %s", qid)
            return events.status(e, acc(e["pubkey"]), self._name, quote=q,
                                 relays=[e["_relay"]] if e.get("_relay") else ())

        out = []
        for ev in evs:
            if ev["pubkey"] in muted:
                continue
            try:
                if ev["kind"] in events.NOTES or events.alt_shown(ev):
                    out.append(note(ev))
                    continue
                got = inner.get(ev["id"])
                if got is None or got["kind"] not in events.NOTES or self._gone(got) \
                        or got["pubkey"] in muted:
                    continue
                out.append(events.status(ev, acc(ev["pubkey"]), reblog=note(got)))
            except Exception:  # noqa: BLE001 — one odd event, anyone's, stops no page
                log.exception("nostr: an event not shown: %s", ev["id"])
        out.sort(key=lambda s: (s["created_at"], s["id"]), reverse=True)
        if counts and out and self.cfg.get("counts", True):
            self._count(out, also=[e["id"] for e in more.values()
                                   if e["kind"] in events.NOTES])
        if any((s.get("reblog") or s).get("poll") for s in out):
            self._polls(out)
        if self.me_key and any((s.get("reblog") or s).get("event") for s in out):
            self._rsvps(out)
        if out and self.me_key:
            self._filtered(out)
        marked = self._bookmarked_ids() if out and self.me_key else set()
        for st in out:
            t = st.get("reblog") or st
            if t["id"] in marked:
                t["bookmarked"] = True
        return out

    # ---- direct messages (stage N4): NIP-17, NIP-04 read; dm.py ------------------------
    DM_TTL = 30          # the relays asked again for messages after so long
    DM_KEEP = 3000       # messages kept (the profile's store), the newest: of my talks
    DM_PAGE = 1000       # messages to me asked of a relay at once
    DM_PAGES = 5         # at most so many times at one fetch
    DM_WAIT_S = 3.0      # the slower relays waited for so long at least
    DM_SHORT = 20        # fewer than so many: all it has (no relay's own limit is so low)
    DM_CALM = 4          # readings with no failure before a smaller page grows again

    def _dm_load(self):
        with self._dm_lock:
            if self._dms is None:
                got = self._get("dms") or {}
                self._dm_wraps = set(got.get("opened") or ())
                self._dms = {r["id"]: dm_mod.kept(r) for r in got.get("messages") or ()
                             if dm_mod.readable(r) and r.get("id")}
            return self._dms

    def _dm_add(self, rums, opened=()):
        """Messages come or sent, and the wraps opened for them, kept: put into what is
        there now — one sent while others were fetched made them go to a list of before."""
        with self._dm_lock:
            self._dms = {**self._dm_load(), **{r["id"]: r for r in rums}}
            self._dm_wraps = self._dm_wraps | set(opened)
            self._dm_save()

    def _dm_save(self):
        keep = self._dm_newest(list(self._dm_load().values()))
        self._dms = {r["id"]: r for r in keep}
        opened = list(self._dm_wraps)[-self.DM_KEEP * 3:]
        self._dm_wraps = set(opened)
        self._set("dms", {"messages": keep, "opened": opened})

    def _dm_newest(self, rums):
        """The messages kept: the DM_KEEP newest of my talks, every talk in its turn, and
        those of strangers I never answered in the room left, a third of DM_KEEP at least
        — thousands of one stranger's push nobody else's out."""
        rums.sort(key=lambda r: r["created_at"])
        if len(rums) <= self.DM_KEEP:
            return rums
        mine = {self._dm_key(r) for r in rums if r["pubkey"] == self.me_key}
        parts, nth = ([], []), {}
        for r in reversed(rums):
            k = self._dm_key(r)
            nth[k] = nth.get(k, 0) + 1
            parts[k not in mine].append((nth[k], -r["created_at"], r["id"], r))
        known, strange = (sorted(p, key=lambda x: x[:3]) for p in parts)
        strange = strange[:max(self.DM_KEEP // 3, self.DM_KEEP - len(known))]
        return sorted((x[3] for x in known[:self.DM_KEEP] + strange),
                      key=lambda r: r["created_at"])

    def _dm_relays(self, pk):
        """Where messages to someone go (their kind 10050); else their read relays; else
        mine (the configured ones: where we both are, likely)."""
        try:
            got = self._ask([{"kinds": [dm_mod.DM_RELAYS], "authors": [pk], "limit": 3}],
                            self._relays_for([pk]))
        except ApiError:
            got = []
        if got:
            relays = dm_mod.relays_of(max(got, key=lambda e: e["created_at"]))
            if relays:
                return relays[:4]
        _w, r, _t = self._relays_of([pk]).get(pk, ((), (), 0))
        return list(r)[:3] or self._write_relays()[:3]

    def _has_inbox(self, pk):
        """Has someone said where their NIP-17 messages go (kind 10050)?"""
        try:
            got = self._ask([{"kinds": [dm_mod.DM_RELAYS], "authors": [pk], "limit": 1}],
                            self._relays_for([pk]))
        except ApiError:
            return True  # not known: NIP-17, the sealed way
        return bool(got)

    def _send_legacy_dm(self, s, pk, text, parent):
        """NIP-04 (nostr.dm_legacy), to one with no NIP-17 inbox: kind 4, the text sealed
        to them, sent to their read relays and mine."""
        try:
            content = s.nip04_encrypt(pk, text)
        except signer_mod.SignerError as e:
            raise ApiError(502, f"Nostr: {e}") from None
        tags = [["p", pk]] + ([["e", parent["id"]]] if parent else [])
        _w, reads, _t = self._relays_of([pk]).get(pk, ((), (), 0))
        signed = self._publish({"kind": dm_mod.LEGACY, "content": content, "tags": tags},
                               relays=list(reads)[:3], only=False)
        rum = dm_mod.legacy(signed, self.me_key, s)
        self._dm_add([rum])
        log.info("nostr: a message sent the old way (NIP-04)")
        return self._dm_statuses([rum])[0]

    def _fetch_dms(self, fresh=False):
        """My messages: the wraps to me (and NIP-04's kind 4s, to and from me) asked
        and opened by the signer — each once; those opened kept."""
        msgs = self._dm_load()
        s = self.signer()
        if not self.me_key or s is None:
            return msgs
        if not fresh and time.time() - self._dm_asked < self.DM_TTL:
            return msgs
        self._dm_asked = time.time()
        me = self.me_key
        relays = list(dict.fromkeys(self._dm_relays(me) + self._base_relays()))
        got, places = self._letters_to_me(relays)
        new: list = []
        opened: list = []
        for ev in sorted(got, key=lambda e: e["created_at"]):
            if ev["id"] in self._dm_wraps:
                continue
            try:
                rum = dm_mod.unwrap(ev, s, self.pool.verify) if ev["kind"] == \
                    dm_mod.GIFT_WRAP else dm_mod.legacy(ev, me, s)
            except dm_mod.DmError as e:
                log.info("nostr: a message not opened: %s", e)
                if e.away:  # the signer is away: these are read and opened next time
                    places = {}
                    break
                opened.append(ev["id"])
                continue
            except Exception:  # noqa: BLE001 — one stranger's message stops no other
                log.exception("nostr: a message not opened")
                continue
            opened.append(ev["id"])
            if me in dm_mod.people(rum):
                new.append(rum)
        self._dm_places.update(places)
        if new or opened:
            self._dm_add(new, opened)
        log.info("nostr: messages: %d new of %d asked", len(new), len(got))
        return self._dm_load()

    def _letters_to_me(self, relays):
        """The wraps (NIP-59) and kind 4s to me, and the kind 4s I sent → ([events],
        {reading: how far}, for _dm_places once they are opened). Each relay is read by a
        thread of its own (_read_letters). One known to be slow isn't waited for: its
        thread reads on, and what it brings is taken by the next call (_dm_late)."""
        me = self.me_key
        jobs = [(me, u) for u in relays] + [(me, "")]  # "": what I sent, of all of them
        turn = self._dm_turn
        start = time.monotonic()
        with turn:
            new = [j for j in jobs if j not in self._dm_reading and j not in self._dm_late]
            self._dm_reading.update(new)
            self._dm_heard.difference_update(new)
            self._dm_waiting += 1
        for j in new:
            threading.Thread(target=self._read_letters, args=(j, relays), daemon=True,
                             name="fedtail-nostr-letters").start()
        with turn:
            turn.wait_for(lambda: not self._dm_heard.isdisjoint(jobs) or
                          self._dm_reading.isdisjoint(jobs),
                          self.pool.timeout * self.DM_PAGES)
            taken = time.monotonic() - start
            turn.wait_for(lambda: (self._dm_reading - self._dm_slow).isdisjoint(jobs),
                          max(0.0, max(self.DM_WAIT_S, 2 * taken) - taken))
            self._dm_slow |= self._dm_reading & set(jobs)
            self._dm_waiting -= 1
            came = {j: self._dm_late.pop(j) for j in jobs if j in self._dm_late}
        got = {e["id"]: e for evs, _place in came.values() for e in evs}
        return list(got.values()), {j: p for j, (_evs, p) in came.items() if p is not None}

    def _read_letters(self, job, relays):
        """One relay's messages to me into _dm_late, in pages: from now back to three days
        before its last full reading began (a wrap's date is up to two days older than its
        message); DM_PAGES at a time, the next reading goes on from there — a stranger's
        thousands, dated now, hid every other's. What a page was is told by all the relay
        sent, the events of no use too (expired, of the future). (Where more than its limit
        are of one second, the rest of that second can't be asked for.)"""
        me, url = job
        start, out, kept, whole = time.monotonic(), {}, None, False
        try:
            if not url:
                out = {e["id"]: e for e in self._ask(
                    [{"kinds": [dm_mod.LEGACY], "authors": [me], "limit": 500}], relays)}
                return
            now = int(time.time())
            place = {"since": 0, "until": None, "began": now, **self._dm_places.get(job, {})}
            top = place["until"] is not None  # going on: what came since is looked at too
            for _n in range(self.DM_PAGES):
                limit = min(self._dm_limit.get(job, self.DM_PAGE), self.DM_PAGE)
                until = now + events.AHEAD_S if top or place["until"] is None else \
                    place["until"]
                said: list = []
                raw: dict = {}
                page = self._ask([{"kinds": [dm_mod.GIFT_WRAP, dm_mod.LEGACY], "#p": [me],
                                   "limit": limit, "until": until}], [url],
                                 answered=said, raw=raw)
                out.update((e["id"], e) for e in page)
                n, oldest = raw.get(url, (0, 0))
                if url not in said and n < limit:  # not all of the page: a smaller one next
                    good = self._dm_good.get(job, limit)  # the last page that came whole
                    if n or good < limit:
                        self._dm_limit[job] = max(min(self.DM_SHORT, limit), limit // 2,
                                                  0 if n else good)
                        self._dm_calm[job] = self.DM_CALM
                    whole = False
                    break
                whole, self._dm_good[job] = True, limit
                with self._dm_turn:
                    self._dm_heard.add(job)
                    self._dm_turn.notify_all()
                if top:
                    top = False
                    continue
                if n < min(self.DM_SHORT, limit) or oldest < place["since"]:
                    kept = {"since": max(0, place["began"] - 3 * 86400)}
                    break
                place["until"] = oldest if oldest < until else until - 1
                kept = dict(place)
        except ApiError as e:
            whole = False
            log.info("nostr: messages: %s", e)
        finally:
            if whole and self._dm_limit.get(job, self.DM_PAGE) < self.DM_PAGE:
                # the pages made smaller by a bad hour grow again, a little later: a relay
                # that can't give more would lose a reading to every try
                if self._dm_calm.get(job, 0) > 0:
                    self._dm_calm[job] -= 1
                else:
                    self._dm_limit[job] = min(2 * self._dm_limit[job], self.DM_PAGE)
            with self._dm_turn:
                self._dm_reading.discard(job)
                if out or kept:
                    self._dm_late[job] = (list(out.values()), kept)
                    if not self._dm_waiting:
                        self._dm_asked = 0.0  # nobody took it: the next look does, at once
                if time.monotonic() - start < self.DM_WAIT_S:
                    self._dm_slow.discard(job)
                self._dm_turn.notify_all()

    @staticmethod
    def _dm_key(rum):
        return "dm" + hashlib.sha256(",".join(dm_mod.people(rum)).encode()).hexdigest()[:20]

    def _dm_groups(self):
        """{talk: its messages}, all gone through once."""
        out = {}
        for r in list(self._dm_load().values()):
            out.setdefault(self._dm_key(r), []).append(r)
        return out

    @staticmethod
    def _dm_talk(rums):
        """A talk's messages (_dm_groups), oldest first — an answer after what it
        answers, though both came in one second."""
        talk = {r["id"]: r for r in rums}

        up = {i: next((t[1] for t in r.get("tags") or () if len(t) > 1 and t[0] == "e"
                       and t[1] in talk and t[1] != i), None) for i, r in talk.items()}
        depth = {}
        for i in talk:  # (a loop, not a recursion: a stranger can make a chain of any length)
            path: dict = {}
            while i is not None and i not in depth and i not in path:
                path[i] = True
                i = up[i]
            n = depth.get(i, -1)
            for j in reversed(path):
                n += 1
                depth[j] = n
        return sorted(talk.values(), key=lambda r: (r["created_at"], depth[r["id"]], r["id"]))

    def _dm_statuses(self, rums):
        """Messages → statuses (direct): each answers the one it names, else the one
        before it in its talk — a talk reads as a chain."""
        if not rums:
            return []
        groups = self._dm_groups()
        talks = {k: self._dm_talk(groups.get(k, ())) for k in map(self._dm_key, rums)}
        names = {p for r in rums for p in dm_mod.people(r)}
        profiles = self._profiles_of(list(names))
        out = []
        for r in rums:
            talk = talks[self._dm_key(r)]
            ids = [m["id"] for m in talk]
            st = events.status(dict(r, sig=""), events.account(
                r["pubkey"], profiles.get(r["pubkey"]) or {}), self._name)
            said = next((t[1] for t in r.get("tags") or ()
                         if len(t) > 1 and t[0] == "e" and t[1] in ids), None)
            i = ids.index(r["id"]) if r["id"] in ids else 0
            parent = said or (ids[i - 1] if i > 0 else None)
            by = {m["id"]: m["pubkey"] for m in talk}
            st.update(visibility="direct", in_reply_to_id=parent,
                      in_reply_to_account_id=by.get(parent) if parent else None,
                      mentions=[{"id": p, "username": self._name(p) or events.short_npub(p),
                                 "acct": bech32.npub(p), "url": "nostr:" + bech32.npub(p)}
                                for p in dm_mod.people(r) if p != r["pubkey"]])
            st["nostr"] = dict(st.get("nostr") or {}, dm=True)
            out.append(st)
        return out

    def _dm_read(self):
        return self._get("dm_read") or {}

    def conversations(self, limit=40):
        """My talks, newest first: [{id, unread, accounts, last_status}] — as Mastodon's."""
        if not self.me_key:
            return []
        self._fetch_dms()
        # each one's last: in the talk's own order
        talks = {k: self._dm_talk(rums)[-1] for k, rums in self._dm_groups().items()}
        read = self._dm_read()
        last = sorted(talks.items(), key=lambda kv: kv[1]["created_at"], reverse=True)[:limit]
        sts = {st["id"]: st for st in self._dm_statuses([r for _k, r in last])}
        out = []
        for k, r in last:
            others = [p for p in dm_mod.people(r) if p != self.me_key] or [self.me_key]
            profiles = self._profiles_of(others)
            out.append({"id": k, "last_status": sts[r["id"]],
                        "accounts": [events.account(p, profiles.get(p) or {})
                                     for p in others],
                        "unread": r["pubkey"] != self.me_key and
                        r["created_at"] > int(read.get(k, 0))})
        return out

    def read_conversation(self, cid):
        """A talk read here (kept in the profile: Nostr keeps no such thing)."""
        talk = [r for r in self._dm_load().values() if self._dm_key(r) == cid]
        read = self._dm_read()
        read[cid] = max([r["created_at"] for r in talk] + [int(read.get(cid, 0))])
        self._set("dm_read", read)
        return {"id": cid, "unread": False}

    def _send_dm(self, text, in_reply_to_id=None):
        """A direct message (NIP-17): to whom the text names (nostr:npub…) and, for an
        answer, everyone in that talk; gift-wrapped to each one's relays for messages
        and to mine."""
        s = self.signer()
        if s is None:
            self._publish({})  # says how to write, as for a post
        text = re.sub(r"(?<![\w:/])@?((?:npub1|nprofile1)[02-9ac-hj-np-z]+)", r"nostr:\1",
                      str(text or ""))
        to, parent = [], None
        if in_reply_to_id:
            parent = self._fetch_dms().get(str(in_reply_to_id))
            if parent is None:
                raise ApiError(422, "Nostr: answer a message in its talk — or name whom "
                                    "it is for (nostr:npub…)")
            to = dm_mod.people(parent)
        for m in bech32.FOUND.finditer(text):
            try:
                ref = bech32.parse(m.group(1))
            except ValueError:
                continue
            if ref["type"] == "pubkey":
                to.append(ref["pubkey"])
        to = [p for p in dict.fromkeys(to) if p != self.me_key]
        if not to:
            raise ApiError(422, "Nostr: whom is it for? Name them (nostr:npub…)")
        if len(to) == 1 and self.cfg.get("dm_legacy", False) and not self._has_inbox(to[0]):
            return self._send_legacy_dm(s, to[0], text, parent)
        try:
            rum, wraps = dm_mod.gift_wraps(self.me_key, s, text, to,
                                           parent["id"] if parent else None)
        except signer_mod.SignerError as e:
            raise ApiError(502, f"Nostr: {e}") from None
        failed = []
        for pk, w in wraps:
            relays = self._dm_relays(pk) if pk != self.me_key else \
                list(dict.fromkeys(self._dm_relays(pk) + self._write_relays()))[:6]
            said = self.pool.publish(w, relays) if relays else {}
            if not any(ok for ok, _w in said.values()):
                failed.append(pk)
        if any(p in failed for p in to):
            raise ApiError(502, "Nostr: the message reached no relay of " + ", ".join(
                self._name(p) or events.short_npub(p) for p in failed if p != self.me_key))
        log.info("nostr: a message sent to %d (wrapped %d)", len(to), len(wraps))
        self._dm_add([rum])
        return self._dm_statuses([rum])[0]

    # ---- calendar events (NIP-52) -------------------------------------------------------
    def _my_rsvps(self, addrs):
        """{address: my newest answer to it (kind 31925)} — at my relays."""
        got = self._ask([{"kinds": [events.RSVP], "authors": [self.me_key],
                          "#a": list(addrs), "limit": 500}],
                        self._relays_for([self.me_key]))
        newest = {}
        for e in got:
            addr, _status = events.rsvp_of(e)
            if addr in addrs and (addr not in newest or
                                  e["created_at"] > newest[addr]["created_at"]):
                newest[addr] = e
        return newest

    def _rsvps(self, statuses):
        """My answer to each calendar event among these, as GtS++ says it
        (event_participation: accepted, tentative, declined)."""
        by_addr = {}
        for st in statuses:
            t = st.get("reblog") or st
            addr = (t.get("nostr") or {}).get("address")
            if t.get("event") and addr:
                by_addr.setdefault(addr, []).append(t)
        try:
            mine = self._my_rsvps(set(by_addr))
        except ApiError as e:
            log.info("nostr: my answers to events: %s", e)
            return
        for addr, sts in by_addr.items():
            got = events.rsvp_of(mine[addr])[1] if addr in mine else None
            for t in sts:
                t["event_participation"] = got

    def event_answer(self, sid, answer):
        """My answer to a calendar event: "going", "maybe", "declined" — an answer
        (kind 31925, one per event: a newer replaces it) — or "none": mine deleted.
        → the event as it is now."""
        ev = self._target(sid)
        cal = events.calendar_of(ev)
        if cal is None:
            raise ApiError(422, "Nostr: not a calendar event")
        addr = cal["address"]
        old = self._my_rsvps({addr}).get(addr)
        if answer == "none":
            if old is not None:
                sent = self._publish({"kind": events.DELETION, "content": "", "tags": [
                    ["e", old["id"]], ["a", events.address(old)],
                    ["k", str(events.RSVP)]]})
                with self._lock:
                    self._deleted.setdefault(old["id"], set()).add(self.me_key)
                    self._deleted_at[events.address(old)] = sent["created_at"]
        else:
            status = {"going": "accepted", "maybe": "tentative",
                      "declined": "declined"}.get(answer)
            if status is None:
                raise ApiError(422, f"Nostr: no such answer: {answer}")
            d = hashlib.sha256(addr.encode()).hexdigest()[:16]
            with self._lock:  # newer than my last answer, and than its deletion
                after = max(old["created_at"] if old else 0,
                            self._deleted_at.get(f"{events.RSVP}:{self.me_key}:{d}", 0))
            self._publish({"kind": events.RSVP, "content": "", "tags": [
                ["a", addr, self._hint(ev)], ["e", ev["id"], self._hint(ev)], ["d", d],
                ["status", status], ["p", ev["pubkey"]]]}, [ev["pubkey"]], after=after)
        return self.status(ev["id"])

    # ---- polls (NIP-88, stage N3) ----------------------------------------------------------
    def _polls(self, statuses, fresh=False):
        """Each poll's votes (kind 1018 naming it, until it ends — a person's newest vote
        counts), at its own relays and mine; what was counted a moment ago not asked
        again (COUNT_TTL) unless fresh."""
        polls = {}
        for st in statuses:
            t = st.get("reblog") or st
            if t.get("poll"):
                polls[t["id"]] = t
        now = time.time()
        with self._lock:
            want = [i for i in polls if fresh or
                    now - self._poll_counts.get(i, (0, None))[0] >= COUNT_TTL]
        if want:
            evs = {i: self._events.get(i) for i in want}
            relays = list(self._base_relays())
            for ev in evs.values():
                relays += [t[1] for t in events.tags_of(ev or {}, "relay") if len(t) > 1]
            try:
                got = self._ask([{"kinds": [events.POLL_ANSWER], "#e": want, "limit": 5000}],
                                list(dict.fromkeys(r for r in (events.norm_relay(x)
                                                               for x in relays) if r)))
            except ApiError as e:
                log.info("nostr: poll votes: %s", e)
                got = []
            newest = {}  # (poll, pubkey) -> the vote
            for v in got:
                answers, pid = events.poll_answers(v)
                ev = evs.get(pid)
                ends = events.poll_of(ev)["ends"] if ev else None
                if pid not in evs or (ends and v["created_at"] > ends):
                    continue
                k = (pid, v["pubkey"])
                if k not in newest or v["created_at"] > newest[k]["created_at"]:
                    newest[k] = v
            with self._lock:
                for i in want:
                    ev = evs.get(i)
                    if ev is None:
                        continue
                    multiple = events.poll_of(ev)["multiple"]
                    votes, voters, mine = {}, 0, []
                    for (pid, pk), v in newest.items():
                        if pid != i:
                            continue
                        answers = list(dict.fromkeys(events.poll_answers(v)[0]))
                        answers = answers if multiple else answers[:1]
                        if not answers:
                            continue
                        voters += 1
                        for a in answers:
                            votes[a] = votes.get(a, 0) + 1
                        if pk == self.me_key:
                            mine = answers
                    self._poll_counts[i] = (now, (votes, voters, mine))
        with self._lock:
            for i, t in polls.items():
                ev = self._events.get(i)
                got = self._poll_counts.get(i, (0, None))[1]
                if ev is not None and got is not None:
                    t["poll"] = events.poll_dict(ev, *got)

    def poll(self, pid):
        """A poll as it stands now (refresh_poll)."""
        st = self.status(pid)
        self._polls([st], fresh=True)
        if not st.get("poll"):
            raise ApiError(404, "Nostr: not a poll")
        return st["poll"]

    def vote(self, pid, choices):
        """A vote (kind 1018): the options chosen by their indexes → the poll now."""
        ev = self._target(pid)
        if ev["kind"] != events.POLL:
            raise ApiError(404, "Nostr: not a poll")
        p = events.poll_of(ev)
        if p["ends"] and p["ends"] <= time.time():
            raise ApiError(422, "Nostr: the poll has ended")
        ids = [p["options"][i][0] for i in choices
               if isinstance(i, int) and 0 <= i < len(p["options"])]
        if not ids:
            raise ApiError(422, "Nostr: no such option")
        if not p["multiple"]:
            ids = ids[:1]
        here = [r for r in (events.norm_relay(t[1]) for t in events.tags_of(ev, "relay")
                            if len(t) > 1) if r]  # NIP-88: where the poll counts votes
        self._publish({"kind": events.POLL_ANSWER, "content": "",
                       "tags": [["e", ev["id"]]] + [["response", i] for i in ids]},
                      [ev["pubkey"]], relays=here[:4])
        return self.poll(ev["id"])

    def _count(self, statuses, also=()):
        """Replies, reposts and likes of these notes (nostr.counts): one question for the
        page — what answers them, at their authors' read relays (where the answers go,
        NIP-65) — and whether I liked or reposted each. Likes are kind 7 but "-"; each
        person counted once. also: more notes counted in the same question (the parents
        fetched with a page: the core asks for each of them next, answered from memory);
        what was counted a moment ago (COUNT_TTL) isn't asked again."""
        notes = {}
        for st in statuses:
            t = st.get("reblog") or st
            notes[t["id"]] = t
        now = time.time()
        with self._lock:
            fresh = {i for i in list(notes) + list(also)
                     if now - self._counted.get(i, (0, None))[0] < COUNT_TTL}
        want = set([i for i in notes if i not in fresh][:200] +
                   [i for i in also if i not in fresh and i not in notes][:100])
        if want:
            authors = list({notes[i]["account"]["id"] for i in want if i in notes})
            try:
                got = self._ask([{"kinds": list(INTERACTIONS), "#e": list(want),
                                  "limit": min(100 * len(want), 3000)}],
                                self._relays_for(authors, read=True))
            except ApiError as e:
                log.info("nostr: counts: %s", e)
                got = None
            if got is not None:
                self._tally(got, want, now)
        with self._lock:
            for i, t in notes.items():
                c = self._counted.get(i, (0, None))[1]
                if c is None:
                    continue
                t["replies_count"], t["reblogs_count"], t["favourites_count"] = c[:3]
                if self.me_key:
                    t["reblogged"], t["favourited"] = c[3], c[4]
                if c[5]:
                    t["emoji_reactions"] = c[5]
                if len(c) > 7:  # NIP-25's "-": the dialect's dislikes (Friendica's)
                    t["friendica"] = dict(t.get("friendica") or {}, dislikes_count=c[6],
                                          disliked=bool(self.me_key and c[7]))

    def _tally(self, got, want, now):
        replies, reposts, likes, emoji, zaps, dislikes = {}, {}, {}, {}, {}, {}
        pics = {}  # a custom emoji's picture (NIP-30: the reaction's emoji tag)
        for ev in got:
            k = ev["kind"]
            if k == events.ZAP_RECEIPT:  # NIP-57: who paid how much (its invoice says),
                got_zap = zaps_mod.receipt(ev, self.pool.verify)  # signed by their wallet
                if got_zap and got_zap["e"] in want and \
                        self._zapper(got_zap["p"]) == ev["pubkey"]:
                    zaps.setdefault(got_zap["e"], {})[ev["id"]] = got_zap
                continue
            if k == events.NOTE:
                parent = events.thread_refs(ev)[1]
                if parent in want:
                    replies.setdefault(parent, set()).add(ev["id"])
            elif k in (events.REPOST, events.GENERIC_REPOST):
                _inner, rid = events.reposted(ev)
                if rid in want:
                    reposts.setdefault(rid, set()).add(ev["pubkey"])
            elif k == events.REACTION and (ev.get("content") or "+").strip() == "-":
                rid = events.reacted(ev)  # NIP-25's "-": a dislike
                if rid in want:
                    dislikes.setdefault(rid, set()).add(ev["pubkey"])
            elif k == events.REACTION:
                rid = events.reacted(ev)
                if rid not in want:
                    continue
                c = (ev.get("content") or "+").strip()
                if c == "+":
                    likes.setdefault(rid, set()).add(ev["pubkey"])
                else:  # an emoji (a custom one: :name: and its emoji tag, NIP-30)
                    emoji.setdefault(rid, {}).setdefault(c, set()).add(ev["pubkey"])
                    if len(c) > 2 and c[0] == c[-1] == ":" and c not in pics:
                        url = next((t[2] for t in events.tags_of(ev, "emoji")
                                    if len(t) > 2 and t[1] == c[1:-1]), "")
                        if events._web(url):
                            pics[c] = events._web(url)
        with self._lock:
            if len(self._counted) > 20000:
                self._counted.clear()
            for i in want:
                self._counted[i] = (now, (len(replies.get(i, ())), len(reposts.get(i, ())),
                                          len(likes.get(i, ())),
                                          self.me_key in reposts.get(i, ()),
                                          self.me_key in likes.get(i, ()),
                                          [dict({"name": e.strip(":"), "count": len(who),
                                                 "me": self.me_key in who},
                                                **({"url": pics[e], "static_url": pics[e]}
                                                   if e in pics else {}))
                                           for e, who in sorted(
                                               emoji.get(i, {}).items(),
                                               key=lambda x: -len(x[1]))][:20] +
                                          zaps_mod.chip(zaps.get(i, {}), self.me_key),
                                          len(dislikes.get(i, ())),
                                          self.me_key in dislikes.get(i, ())))

    def _time(self, sid):
        with self._lock:
            ev = self._events.get(sid)
        if ev is None:
            try:
                ev = self._event(sid)
            except ApiError:
                ev = None
        return ev["created_at"] if ev else None

    BACK_PAGES = 20    # questions one gap is filled with at most, 500 events each
    MAYBE_CUT = 30     # a relay that gave so many may have more: its own limit is unknown
    GAP_KEPT_S = 120   # what a long gap brought: kept for the pages that follow

    def _back(self, filters, relays, since):
        """The answer to filters naming since, whole: a relay gives the newest `limit`
        only (or fewer: its own limit), so a longer gap is asked back page by page — else
        the posts between were never seen, the next question starting after the newest."""
        key = json.dumps([[{k: v for k, v in f.items() if k not in ("since", "limit")}
                           for f in filters], list(relays)], sort_keys=True)
        from_, when, kept = self._gaps.pop(key, (0, 0.0, []))
        if kept and from_ <= since and time.monotonic() - when < self.GAP_KEPT_S:
            left = [e for e in kept if e["created_at"] >= since and not self._gone(e)]
            if any(e["created_at"] > since for e in left):  # (nothing after it: asked anew)
                self._gaps[key] = (from_, when, kept)
                return left
        whole, asking, pages = {}, [[dict(f) for f in filters]], 0
        while asking:
            now, more = asking.pop(0), []
            raw: dict = {}
            for e in self._ask(now, relays, answered=[], raw=raw):
                whole[e["id"]] = e
            pages += 1
            # how far back each relay that may have been cut short went: the newest of these
            cut = [at for n, at in raw.values()
                   if n >= min(self.MAYBE_CUT, *(f["limit"] for f in now))]
            if cut and len(now) > 1:  # which of the questions was cut isn't told: one by one
                more = [[dict(f, limit=500)] for f in now]
            elif cut:
                f, until = now[0], max(cut)
                if until >= f.get("until", until + 1):
                    until = f["until"] - 1  # a page of one second: past it
                if until >= since:
                    more = [[dict(f, until=until, limit=500)]]
            asking += more
            if asking and pages >= self.BACK_PAGES:
                log.warning("nostr: a gap too long, its oldest posts left out (%d events)",
                            len(whole))
                break
        out = list(whole.values())
        if pages > 1:
            if len(self._gaps) >= 4:
                self._gaps.clear()
            self._gaps[key] = (since, time.monotonic(), out)
        return out

    def _window(self, flt, relays, limit=40, max_id=None, min_id=None, keep=None,
                deletions_of=None):
        """A page as the Mastodon API gives it: newest first; before max_id, or after
        min_id (the `limit` right after it — the core catches up forward). flt: a filter,
        or a list of them (one page of what any of them asks)."""
        until = self._time(max_id) if max_id else None
        since = self._time(min_id) if min_id else None
        if max_id and until is None:
            return []
        filters = []
        for one in (flt if isinstance(flt, list) else [flt]):
            f = dict(one)
            if until is not None:
                f["until"] = until
            if since is not None:
                f["since"] = since
            f["limit"] = min(limit * 5, 500) if since is not None else limit + 10
            filters.append(f)
        if deletions_of:
            d = {"kinds": [events.DELETION], "authors": list(deletions_of)[:500],
                 "limit": 200}  # (someone who deletes a lot: a thousand of them, 17.12)
            if since is not None:
                d["since"] = since
            if until is not None:
                d["until"] = until + 86400
            filters.append(d)
        page = self._statuses(self._ask(filters, relays) if since is None
                              else self._back(filters, relays, since))
        if keep is not None:
            page = [s for s in page if keep(s)]
        key = (lambda s: (s["created_at"], s["id"]))
        if max_id:
            edge = (events.iso(until), max_id)
            page = [s for s in page if key(s) < edge]
        if min_id and since is not None:
            edge = (events.iso(since), min_id)
            page = [s for s in page if key(s) > edge]
            return page[-limit:]
        return page[:limit]

    # ---- who I am, what this is -------------------------------------------------------------
    def me(self):
        if not self.me_key:
            acc = events.account("0" * 64, {"display_name": "Nostr", "name": "nostr"})
            acc.update(id=ANON, acct="nostr", username="nostr", url="", uri="")
            return acc
        try:
            acc = self._account(self.me_key)
        except ApiError:
            return events.account(self.me_key)
        with self._lock:  # the profile editor's: what was typed, not the HTML shown
            ev = self._profiles.get(self.me_key, (0, None))[1]
        prof = events.profile(ev) if ev else {}
        acc["source"] = {"note": str(prof.get("about") or ""), "fields": [
            {"name": name, "value": str(prof.get(key) or "")}
            for name, key in PROFILE_FIELDS if prof.get(key)]}
        return acc

    verify_credentials = me

    def instance(self):
        return {"title": "Nostr", "version": "nostr", "uri": "nostr",
                "description": "Nostr relays", "relays": self._base_relays()}

    def instance_v2(self):
        return None

    # ---- timelines -----------------------------------------------------------------------
    def home(self, limit=40, max_id=None, min_id=None):
        """Whom I follow, me, and the notes of the hashtags I follow (interests, 10015)."""
        authors = self.my_follows()
        if self.me_key:
            authors = [self.me_key] + authors
        tags = self._interests()
        if not authors and not tags:
            return []
        out = []
        if tags:  # as a server does with followed hashtags: their posts in Home
            out += self._window({"kinds": list(events.OWN), "#t": tags[:100]},
                                self._base_relays(), limit, max_id, min_id)
        chunks = [authors[i:i + 400] for i in range(0, len(authors), 400)]
        for chunk in chunks:
            out += self._window({"kinds": list(events.POSTS), "authors": chunk},
                                self._relays_for(chunk), limit, max_id, min_id,
                                deletions_of=chunk)
        out.sort(key=lambda s: (s["created_at"], s["id"]), reverse=True)
        return out[:limit] if not min_id else out[-limit:]

    def federated(self, limit=40, max_id=None, min_id=None):
        """What the configured relays carry, everyone's."""
        return self._window({"kinds": list(events.OWN)}, self._base_relays(), limit, max_id,
                            min_id)

    def account_statuses(self, acc_id, limit=40, max_id=None, min_id=None,
                         exclude_replies=False, only_media=False, tagged=None,
                         exclude_reblogs=False):
        pk = self._pubkey(acc_id)
        if not pk:
            return []
        kinds = list(events.OWN if exclude_reblogs else events.POSTS)
        flt = {"kinds": kinds, "authors": [pk]}
        if tagged:
            flt["#t"] = [tagged.lstrip("#").lower()]

        def keep(s):
            if exclude_replies and s.get("in_reply_to_id") and not s.get("reblog"):
                return False
            return not only_media or bool((s.get("reblog") or s).get("media_attachments"))
        return self._window(flt, self._relays_for([pk]), limit, max_id, min_id, keep,
                            deletions_of=[pk])

    def tag_timeline(self, tag, limit=40, max_id=None, min_id=None, **_more):
        return self._window({"kinds": list(events.OWN), "#t": [tag.lstrip("#").lower()]},
                            self._base_relays(), limit, max_id, min_id)

    def mentions(self, limit=40, max_id=None, min_id=None):
        return self.notifications(["mention"], limit, max_id, min_id)

    def notifications(self, types, limit=40, max_id=None, min_id=None):
        """Mentions (notes naming me), reposts, reactions and zaps of my notes, as
        notifications (their ids the events'; a zap is a reaction "⚡<sats>" by its sender,
        its receipt checked as a post's are). Strangers' mentions only with
        nostr.mentions_from = all."""
        if not self.me_key:
            return []
        types = set(types or ())
        kinds = (list(events.NOTES) if "mention" in types else []) + \
            ([events.REPOST, events.GENERIC_REPOST] if "reblog" in types else []) + \
            ([events.REACTION, events.ZAP_RECEIPT] if "favourite" in types else [])
        if not kinds:
            return []
        f: dict = {"kinds": kinds, "#p": [self.me_key]}
        until = self._time(max_id) if max_id else None
        since = self._time(min_id) if min_id else None
        if max_id and until is None:
            return []
        if until is not None:
            f["until"] = until
        if since is not None:
            f["since"] = since
        f["limit"] = min(limit * 3, 300)
        relays = self._relays_for([self.me_key], read=True)
        got = [e for e in (self._ask([f], relays) if since is None
                           else self._back([f], relays, since)) if e["pubkey"] != self.me_key]
        zapped = {}  # a receipt's id → what it says (NIP-57): the sender, the sats, the post
        for e in got:
            if e["kind"] == events.ZAP_RECEIPT:
                z = zaps_mod.receipt(e, self.pool.verify)
                if z and z["p"] == self.me_key and self._zapper(self.me_key) == e["pubkey"]:
                    zapped[e["id"]] = z
        got = [dict(e, pubkey=zapped[e["id"]]["sender"]) if e["id"] in zapped else e
               for e in got if e["kind"] != events.ZAP_RECEIPT or e["id"] in zapped]
        follows = set(self.my_follows())
        strangers = self.cfg.get("mentions_from", "followed") == "all"
        muted = self._muted()
        quiet = self._mute_words()[2]  # threads in my mute list: no mentions from them
        got = [e for e in got if e["pubkey"] not in muted and
               (strangers or e["kind"] not in events.NOTES or e["pubkey"] in follows) and
               not (quiet and e["kind"] in events.NOTES and
                    (events.thread_refs(e)[0] or e["id"]) in quiet)]
        notes = {s["id"]: s for s in self._statuses([e for e in got
                                                      if e["kind"] in events.NOTES])}
        targets = {}
        for e in got:
            if e["kind"] == events.REACTION:
                targets[e["id"]] = events.reacted(e)
            elif e["kind"] == events.ZAP_RECEIPT:
                targets[e["id"]] = zapped[e["id"]]["e"]
            elif e["kind"] not in events.NOTES:
                targets[e["id"]] = events.reposted(e)[1]
        mine = {s["id"]: s for s in self._statuses(
            list(self._events_by_id([t for t in targets.values() if t]).values()))}
        profiles = self._profiles_of([e["pubkey"] for e in got])
        out = []
        for e in got:
            n = {"id": e["id"], "created_at": events.iso(e["created_at"]),
                 "account": events.account(e["pubkey"], profiles.get(e["pubkey"]) or {})}
            if e["kind"] in events.NOTES:
                if e["id"] not in notes:
                    continue
                n.update(type="mention", status=notes[e["id"]])
            else:
                st = mine.get(targets.get(e["id"]))
                if st is None or st["account"]["id"] != self.me_key:
                    continue
                if e["kind"] == events.REACTION:
                    n["type"] = "favourite"
                    if e.get("content") not in ("", "+"):
                        n["emoji"] = e["content"][:32]
                elif e["kind"] == events.ZAP_RECEIPT:
                    n.update(type="favourite", emoji=zaps_mod.ZAP + zaps_mod.short(
                        zapped[e["id"]]["sats"]))
                else:
                    n["type"] = "reblog"
                n["status"] = st
            out.append(n)
        out.sort(key=lambda n: (n["created_at"], n["id"]), reverse=True)
        if min_id and since is not None:
            edge = (events.iso(since), min_id)
            out = [n for n in out if (n["created_at"], n["id"]) > edge]
            return out[-limit:]
        if max_id:
            edge = (events.iso(until), max_id)
            out = [n for n in out if (n["created_at"], n["id"]) < edge]
        return out[:limit]

    # ---- posts and threads -------------------------------------------------------------------
    def status(self, sid):
        msgs = self._dm_load()
        if str(sid) in msgs:
            return self._dm_statuses([msgs[str(sid)]])[0]
        ev = self._by_ref(sid)
        if ev is None and self.signer() is not None and \
                str(sid) in self._fetch_dms(fresh=True):  # a message come since
            return self._dm_statuses([self._dm_load()[str(sid)]])[0]
        if ev is None or self._gone(ev):
            raise ApiError(404, "Nostr: no such event on the relays asked")
        got = self._statuses([ev], parents=False, alt=True)  # (a parent: its own not yet;
        # a kind not known here shown by its alt, NIP-31, when opened by a link to it)
        if not got:
            raise ApiError(404, "Nostr: not a note")
        return got[0]

    def statuses(self, ids):
        found = self._events_by_id([i for i in ids if events._HEX.match(str(i))])
        return self._statuses(list(found.values()))

    def context(self, sid):
        """{ancestors, descendants}: the chain up to the thread's top (NIP-10), and every
        answer below this note the relays know — asked of my relays and the author's
        read relays (where answers to them go). A direct message's: its talk."""
        msgs = self._dm_load()
        if str(sid) not in msgs and self.signer() is not None and \
                str(sid) not in self._events and events._HEX.match(str(sid)):
            msgs = self._fetch_dms()  # a message come since (as status() asks)
        if str(sid) in msgs:
            talk = self._dm_talk(self._dm_groups()[self._dm_key(msgs[str(sid)])])
            sts = self._dm_statuses(talk)
            i = next(n for n, st in enumerate(sts) if st["id"] == str(sid))
            return {"ancestors": sts[:i], "descendants": sts[i + 1:]}
        ev = self._event(sid)
        if ev is None:
            raise ApiError(404, "Nostr: no such event")
        up, cur = [], ev
        for _ in range(30):
            _root, parent = events.thread_refs(cur)
            if not parent:
                break
            p = self._event(parent, events.relay_hints(cur))
            if p is None:
                break
            up.insert(0, p)
            cur = p
        top = up[0] if up else ev
        root = events.thread_refs(ev)[0] or top["id"]
        authors = {ev["pubkey"]} | {e["pubkey"] for e in up}
        relays = self._relays_for(list(authors), read=True) + events.relay_hints(ev)
        answers = [events.NOTE, events.COMMENT, events.VOICE_REPLY]
        filters = [{"kinds": answers, "#e": list({root, ev["id"]}), "limit": 500},
                   {"kinds": answers, "#E": [root], "limit": 500}]
        addr = events.address(top)  # an article's thread: answers by its address too
        if addr:
            filters += [{"kinds": answers, "#a": [addr], "limit": 500},
                        {"kinds": answers, "#A": [addr], "limit": 500}]
        got = self._ask(filters, list(dict.fromkeys(relays)))
        kids, by_address = {}, {}
        for e in {g["id"]: g for g in got}.values():
            _r, parent = events.thread_refs(e)
            if not parent and addr and events.address_answered(e) == addr:
                parent = by_address[e["id"]] = top["id"]
            if parent:
                kids.setdefault(parent, []).append(e)
        below, todo, seen = [], [ev["id"]], {ev["id"]}
        while todo:
            for k in kids.get(todo.pop(), ()):
                if k["id"] not in seen:
                    seen.add(k["id"])
                    below.append(k)
                    todo.append(k["id"])
        anc = self._statuses(up)
        desc = self._statuses(below)
        for st in desc:  # answered by the article's address only: under the article
            if st["id"] in by_address:
                st["in_reply_to_id"] = by_address[st["id"]]
                st["in_reply_to_account_id"] = top["pubkey"]
        anc.sort(key=lambda s: (s["created_at"], s["id"]))
        desc.sort(key=lambda s: (s["created_at"], s["id"]))
        return {"ancestors": anc, "descendants": desc}

    # ---- people ----------------------------------------------------------------------------
    def _pubkey(self, acc_id):
        s = str(acc_id or "").strip()
        if events._HEX.match(s):
            return s
        try:
            ref = bech32.parse(s)
        except ValueError:
            return None
        return ref.get("pubkey")

    def _ref(self, sid):
        s = str(sid or "").strip()
        if events._HEX.match(s):
            return {"id": s, "relays": []}
        try:
            ref = bech32.parse(s)
        except ValueError:
            return None
        if ref["type"] == "address" and ref["kind"] in events.ADDRESSABLE:
            return ref
        return ref if ref["type"] == "event" else None

    def _addressed(self, kind, author, d, relays=()):
        """The newest event at an address (an article: kind, author, d tag); None."""
        want = list(dict.fromkeys(list(relays) + self._relays_for([author])))
        got = [e for e in self._ask([{"kinds": [kind], "authors": [author], "#d": [d],
                                      "limit": 5}], want)
               if events.tag_value(e, "d") == d and not self._gone(e)]
        return max(got, key=lambda e: e["created_at"]) if got else None

    def account(self, acc_id):
        if acc_id == ANON:
            return self.me()
        pk = self._pubkey(acc_id)
        if not pk:
            raise ApiError(404, "Nostr: not a public key")
        acc = self._account(pk)
        acc["following_count"] = len(self._contacts_of(pk))
        acc["fields"] = acc["fields"] + self._profile_extras(pk)
        return acc

    def _profile_extras(self, pk):
        """A profile opened: its status (NIP-38), accounts elsewhere (NIP-39: kind 10011,
        or the old kind 0's i tags) and badges (NIP-58: those its awards really give) —
        one question to its relays, the badges' definitions and awards a second."""
        relays = self._relays_for([pk])
        try:
            got = self._ask([{"kinds": [events.USER_STATUS], "authors": [pk], "limit": 6},
                             {"kinds": [events.IDENTITIES, events.PROFILE_BADGES],
                              "authors": [pk], "limit": 4}], relays)
        except ApiError as e:
            log.info("nostr: a profile's extras: %s", e)
            return []
        with self._lock:
            kind0 = (self._profiles.get(pk) or (0, None))[1]
        ids = [e for e in got if e["kind"] == events.IDENTITIES]
        ids = sorted(ids, key=lambda e: e["created_at"])[-1:] or ([kind0] if kind0 else [])
        shelf = max((e for e in got if e["kind"] == events.PROFILE_BADGES and
                     events.tag_value(e, "d") == "profile_badges"),
                    key=lambda e: e["created_at"], default=None)
        names = self._badges(pk, events.badge_refs(shelf)[:12]) if shelf else []
        return events.extra_fields(events.user_status(got), events.identities(ids), names)

    def _badges(self, pk, refs):
        """The names of the badges given to pk: a definition's award (kind 8) by its
        issuer, naming pk and that definition — no award, no badge."""
        if not refs:
            return []
        defs = {}
        for addr, _e in refs:
            _k, issuer, d = addr.split(":", 2)
            defs.setdefault(issuer, set()).add(d)
        filters = [{"kinds": [events.BADGE_DEFINITION], "authors": [i], "#d": sorted(ds)}
                   for i, ds in defs.items()][:6]
        filters.append({"ids": [e for _a, e in refs if events._HEX.match(e)]})
        try:
            got = self._ask(filters, self._relays_for([pk] + list(defs)))
        except ApiError:
            return []
        by_addr = {events.address(e): e for e in got if e["kind"] == events.BADGE_DEFINITION}
        awards = {e["id"]: e for e in got if e["kind"] == events.BADGE_AWARD}
        out = []
        for addr, aid in refs:
            award, badge = awards.get(aid), by_addr.get(addr)
            if award is None or badge is None or award["pubkey"] != addr.split(":")[1]:
                continue
            if events.tag_value(award, "a") != addr or \
                    pk not in {t[1] for t in events.tags_of(award, "p") if len(t) > 1}:
                continue
            out.append((events.tag_value(badge, "name") or addr.split(":", 2)[2])[:60])
        return out

    def lookup(self, acct):
        return self.account(acct)

    def _relationship(self, pk, follows=None):
        follows = set(self.my_follows()) if follows is None else follows
        return {"id": pk, "following": pk in follows, "followed_by": False,
                "requested": False, "muting": pk in set(self._get("mutes", []) or []) or
                pk in self._muted_on_relays(),
                "blocking": pk in set(self._get("blocks", []) or []),
                "showing_reblogs": True, "notifying": False, "domain_blocking": False,
                "endorsed": False, "note": ""}

    def relationships(self, ids):
        follows = set(self.my_follows())
        return [self._relationship(i, follows) for i in ids]

    def relationship(self, acc_id):
        return self._relationship(acc_id)

    def follow(self, acc_id, on=True, begin=False):
        """With a signer: my contact list published with them in or out. Without one:
        followed here — kept in the profile's store, my home lane takes their posts, the
        relays' list not changed."""
        pk = self._pubkey(acc_id)
        if not pk:
            raise ApiError(404, "Nostr: not a public key")
        if self.me_key and self.signer() is not None:
            self._publish_follow(pk, on, begin)
        with self._lock:
            local = dict(self._get("follows", {}) or {})
            add = [p for p in local.get("add") or [] if p != pk]
            drop = [p for p in local.get("drop") or [] if p != pk]
            if on:
                add.append(pk)
            else:
                drop.append(pk)
            self._set("follows", {"add": add, "drop": drop})
        if self._signer is None or not self.me_key:
            log.info("nostr: %s here (not published: no key)",
                     "followed" if on else "let go")
        return self._relationship(pk)

    def following(self, acc_id, max_id=None):
        pk = self._pubkey(acc_id) if acc_id != ANON else None
        if max_id:
            return [], None
        keys = self.my_follows() if acc_id in (ANON, self.me_key) else \
            (self._contacts_of(pk) if pk else [])
        keys = keys[:200]
        profiles = self._profiles_of(keys)
        return [events.account(p, profiles.get(p) or {}) for p in keys], None

    def followers(self, acc_id, max_id=None, limit=40):
        pk = self._pubkey(acc_id)
        if not pk or max_id:
            return [], None
        got = self._ask([{"kinds": [events.CONTACTS], "#p": [pk], "limit": 200}],
                        self._relays_for([pk], read=True))
        keys = list(dict.fromkeys(e["pubkey"] for e in got))[:200]
        profiles = self._profiles_of(keys)
        return [events.account(p, profiles.get(p) or {}) for p in keys], None

    def mute(self, acc_id, on=True, duration=0, notifications=True):
        return self._silence("mutes", acc_id, on)

    def block(self, acc_id, on=True):
        return self._silence("blocks", acc_id, on)

    def _silence(self, which, acc_id, on):
        pk = self._pubkey(acc_id)
        if not pk:
            raise ApiError(404, "Nostr: not a public key")
        with self._lock:
            got = [p for p in self._get(which, []) or [] if p != pk]
            if on:
                got.append(pk)
            self._set(which, got)
        if which == "mutes":  # (Nostr has no blocks: a block is mine alone)
            self._mute_published(pk, on)
        return self._relationship(pk)

    def mutes(self):
        keys = list(dict.fromkeys(list(self._get("mutes", []) or []) +
                                  sorted(self._muted_on_relays())))
        profiles = self._profiles_of(keys) if keys else {}
        return [events.account(p, profiles.get(p) or {}) for p in keys]

    def blocks(self):
        keys = list(self._get("blocks", []) or [])
        profiles = self._profiles_of(keys) if keys else {}
        return [events.account(p, profiles.get(p) or {}) for p in keys]

    # ---- search --------------------------------------------------------------------------
    # ---- whom to read --------------------------------------------------------------------
    def suggestions(self, limit=40):
        """Whom to follow: the people my follows follow most (friends of friends); with
        few follows, the people most followed by the contact lists the relays carry.
        Only people with a profile; those dismissed here left out. [{source, account}]"""
        now = time.time()
        with self._lock:
            when, ranked = self._suggested
        if now - when > SUGGEST_TTL or not ranked:
            ranked = self._rank_suggestions()
            with self._lock:
                self._suggested = (now, ranked)
        gone = set(self._get("dismissed", []) or []) | set(self.my_follows()) | \
            {self.me_key} | self._muted()
        ranked = [(p, src) for p, src in ranked if p not in gone]
        profiles = self._profiles_of([p for p, _s in ranked[:limit * 2]])
        out = []
        for p, src in ranked[:limit * 2]:
            if profiles.get(p):
                out.append({"source": src, "sources": [src],
                            "account": events.account(p, profiles[p])})
        return out[:limit]

    def _rank_suggestions(self):
        follows = self.my_follows()
        tally, source = {}, "friends_of_friends"
        evs = []
        if len(follows) >= 3:
            sample = follows[:80]
            try:
                evs = self._ask([{"kinds": [events.CONTACTS], "authors": sample}],
                                self._relays_for(sample))
            except ApiError as e:
                log.info("nostr: suggestions: %s", e)
        if len({e["pubkey"] for e in evs}) < 3:  # few follows: what the relays' people read
            source = "global"
            try:
                evs = self._ask([{"kinds": [events.CONTACTS], "limit": 100}])
            except ApiError as e:
                log.info("nostr: suggestions: %s", e)
                evs = []
        newest = {}
        for ev in evs:
            if ev["kind"] == events.CONTACTS and \
                    ev["created_at"] >= newest.get(ev["pubkey"], {}).get("created_at", -1):
                newest[ev["pubkey"]] = ev
        for ev in newest.values():
            for p in set(events.follows(ev)):
                tally[p] = tally.get(p, 0) + 1
        ranked = sorted((p for p, n in tally.items() if n > 1), key=lambda p: -tally[p])
        return [(p, source) for p in ranked[:200]]

    def dismiss_suggestion(self, acc_id):
        pk = self._pubkey(acc_id)
        if pk:
            got = list(self._get("dismissed", []) or [])
            if pk not in got:
                self._set("dismissed", (got + [pk])[-2000:])
        return {}

    # ---- search by words (NIP-50) ---------------------------------------------------------
    def _search_relays(self):
        """The relays asked words: nostr.search_relays, or those of mine that say (NIP-11)
        they search — a relay that doesn't would answer anything at all."""
        conf = [r for r in (events.norm_relay(x) for x in
                            self.cfg.get("search_relays") or ()) if r]
        if conf:
            return conf
        return [u for u in self._base_relays() if 50 in self._nips(u)]

    def _nips(self, url):
        now = time.time()
        known = dict(self._get("nips", {}) or {})
        got = known.get(url)
        if got and now - got[0] < NIPS_TTL:
            return set(got[1])
        nips = [n for n in (relay_info(url, timeout=5).get("supported_nips")
                            or []) if isinstance(n, int)]
        known[url] = [now, nips]
        self._set("nips", dict(list(known.items())[-200:]))
        return set(nips)

    def search_statuses(self, q, limit=40, max_id=None, min_id=None):
        """Notes found by words (a lane's search:<words>): the search relays (NIP-50)."""
        relays = self._search_relays()
        if not relays or not (q or "").strip():
            return []
        return self._window({"kinds": list(events.OWN), "search": q.strip()}, relays, limit,
                            max_id, min_id)

    def _search_words(self, q, kind, limit, out):
        relays = self._search_relays()
        if not relays:
            return
        if kind in (None, "accounts"):
            try:
                got = self._ask([{"kinds": [events.PROFILE], "search": q, "limit": limit}],
                                relays)
            except ApiError as e:
                log.info("nostr: search: %s", e)
                got = []
            seen = {a["id"] for a in out["accounts"]}
            for ev in got:
                if ev["kind"] == events.PROFILE and ev["pubkey"] not in seen:
                    seen.add(ev["pubkey"])
                    with self._lock:
                        old = self._profiles.get(ev["pubkey"], (0, None))[1]
                        if old is None or old["created_at"] <= ev["created_at"]:
                            self._profiles[ev["pubkey"]] = (time.time(), ev)
                    out["accounts"].append(events.account(
                        ev["pubkey"], self._nip05_mark(ev["pubkey"], events.profile(ev))))
            out["accounts"] = out["accounts"][:max(limit, 5)]
        if kind in (None, "statuses"):
            try:
                got = self._ask([{"kinds": [events.NOTE], "search": q, "limit": 20}], relays)
            except ApiError as e:
                log.info("nostr: search: %s", e)
                got = []
            out["statuses"] = self._statuses(got)[:20]

    # ---- the live stream: subscriptions kept open on the relays ---------------------------
    def live(self, on_wake):
        """What the core starts as the live stream: new posts of whom I follow and what
        answers me, as they come — on_wake() then (the core polls soon); the follows
        looked at again every LIVE_RENEW_S."""
        return _Live(self, on_wake)

    def search(self, q, kind=None, resolve=True, limit=5):
        """A name (npub, nprofile, note, nevent, nostr:…, an address holding one), a key
        or an event id in hex, a NIP-05 name (name@domain), #tag; other words — the
        people already met whose names hold them."""
        q = (q or "").strip()
        out = {"accounts": [], "statuses": [], "hashtags": []}
        if not q:
            return out
        ref = bech32.find(q)
        if ref is None and events._HEX.match(q.lower()):
            ref = {"type": "hex", "id": q.lower()}
        if ref is not None:
            if ref["type"] in ("event", "hex") and kind in (None, "statuses"):
                try:
                    ev = self._event(ref["id"], ref.get("relays") or ())
                except ApiError:
                    ev = None
                if ev is not None:
                    out["statuses"] = self._statuses([ev])
            if ref["type"] in ("pubkey", "hex") and kind in (None, "accounts") \
                    and not out["statuses"]:
                pk = ref.get("pubkey") or ref["id"]
                out["accounts"] = [self._account(pk)]
            return out
        word = q.lstrip("#")
        if q.startswith("#") and word:
            out["hashtags"] = [{"name": word, "url": "nostr:t/" + word, "history": []}]
            return out
        if "@" in q and not q.startswith("@") and kind in (None, "accounts"):
            pk, more = nip05(q, self._web_session())
            if pk:  # the domain has just said so: the name is confirmed
                with self._lock:
                    self._web_known("nip05")[f"{pk} {q.strip().lower().removeprefix('nostr:')}"] \
                        = [time.time(), True]
                    self._set("nip05", dict(self._web_known("nip05")))
                acc = self._account(pk)
                if more and pk != self.me_key:  # mine are what I wrote, not what a site says
                    with self._lock:
                        w, r, t = self._relay_lists.get(pk, ([], [], 0))
                        self._relay_lists[pk] = (list(dict.fromkeys(list(w) + more)), r, t)
                out["accounts"] = [acc]
            return out
        if kind in (None, "accounts"):
            low = q.lower()
            with self._lock:
                known = [(p, events.profile(ev)) for p, (_t, ev) in self._profiles.items()
                         if ev is not None]
            out["accounts"] = [events.account(p, self._nip05_mark(p, pr)) for p, pr in known
                               if low in (pr.get("name") or "").lower()
                               or low in (pr.get("display_name") or "").lower()][:limit]
        if resolve:
            self._search_words(q, kind, limit, out)
        if kind in (None, "hashtags") and re.fullmatch(r"\w+", word):
            out["hashtags"] = [{"name": word, "url": "nostr:t/" + word, "history": []}]
        return out

    def tag(self, name):
        return {"name": name, "url": "nostr:t/" + name, "history": [], "following": False}

    def get(self, path, params=None, timeout=30):
        """A server's path (the probe of "What it can do"): there is no server."""
        raise ApiError(404, "Nostr: no server paths")

    # ---- what a round asks that Nostr has none of: nothing, not an error ------------------
    def follow_requests(self):
        return []

    def announcements(self):
        return []

    def custom_emojis(self):
        return []

    def preferences(self):
        return {}

    def translation_languages(self):
        return {}

    def featured_tags(self, acc_id):
        return []

    def instance_rules(self):
        return []

    # ---- writing (stage N2): signed by the account's key or its remote signer -----------
    def _auth_sign(self, ev):
        """A relay's sign-in (NIP-42) signed as me — when nostr.relay_auth lets, and not
        to a remote signer's own relays (it would be asked over the very relay)."""
        s = self.signer()
        relay = events.tag_value(ev, "relay")
        if not self.cfg.get("relay_auth", True) or s is None or \
                relay in (getattr(s, "relays", None) or ()):
            raise signer_mod.SignerError("not signing in to relays")
        return s.sign(ev)

    def signer(self):
        """Who signs for this account (signer.load), or None: reading only."""
        if self._signer is _UNSET:
            self._signer = signer_mod.load(self.data_dir, self.pool, self.me_key) \
                if self.me_key else None
        return self._signer

    def login_with(self, text, on_auth_url=None):
        """What the login field holds, read for its secrets (Core.begin_login): an nsec1…
        goes into the keyring, a bunker://… is connected to and kept. ValueError(code):
        bad_key, no_keyring, bad_bunker, signer (+ its words). Nothing secret is logged.
        A wallet's nostr+walletconnect://… (zaps, N6) is kept beside the signer's file."""
        for w in _words(text):
            if w.lower().startswith("nostr+walletconnect://") and self.data_dir:
                try:
                    zaps_mod.save_wallet(self.data_dir, zaps_mod.parse_wallet(w))
                except ValueError:
                    raise ValueError("bad_wallet") from None
                log.info("nostr: a wallet kept for zaps")
        words, phrase = _phrase_apart(_words(text))
        if phrase:  # NIP-06: the key it gives kept as an nsec1's; the words nowhere
            try:
                words = [bech32.encode("nsec", nip06.secret_from(" ".join(phrase)))]
            except ValueError:
                raise ValueError("bad_phrase") from None
        for w in words:
            low = w.lower()
            if low.startswith("nsec1"):
                try:
                    sk = signer_mod.secret_of(w)
                except ValueError:
                    raise ValueError("bad_key") from None
                try:
                    self._signer = signer_mod.LocalSigner.keep(sk, self.data_dir)
                except keystore.NoKeyring as e:
                    log.info("nostr: no keyring for the key: %s", e)
                    raise ValueError("no_keyring") from None
                self.me_key = self._signer.pubkey
                return
            if low.startswith("bunker://"):
                try:
                    remote, relays, secret = signer_mod.parse_bunker(w)
                except ValueError:
                    raise ValueError("bad_bunker") from None
                b = signer_mod.BunkerSigner(self.pool, remote, relays)
                b.on_auth_url = on_auth_url
                try:
                    pk = b.connect(secret)
                except signer_mod.SignerError as e:
                    raise ValueError("signer", str(e)) from None
                if self.data_dir:
                    signer_mod.save(self.data_dir, b)
                self._signer, self.me_key = b, pk
                log.info("nostr: a remote signer for %s…", pk[:12])
                return

    def key_here(self):
        """Is my secret key on this device (in its keyring), not with a remote signer?"""
        s = self.signer()
        return isinstance(s, signer_mod.LocalSigner) and s.available()

    def key_backup(self, password):
        """N7: my secret key under a password (NIP-49) → {"npub", "ncryptsec": "ncryptsec1…"},
        to travel with sync. ValueError("no_local_key"): the key isn't here (a remote
        signer holds it, or reading only)."""
        from . import nip49
        s = self.signer()
        if not isinstance(s, signer_mod.LocalSigner):
            raise ValueError("no_local_key")
        try:
            sk = s._secret()
        except signer_mod.SignerError:
            raise ValueError("no_local_key") from None
        return {"npub": bech32.npub(self.me_key), "ncryptsec": nip49.encrypt(sk, password)}

    def key_restore(self, ncryptsec, password):
        """N7: the key back from its backup into this device's keyring — only this
        account's. ValueError(code): wrong_password, not_this_account, no_keyring,
        bad_backup."""
        from . import nip49
        try:
            sk = nip49.decrypt(ncryptsec, password)
        except nip49.BadPassword:
            raise ValueError("wrong_password") from None
        except ValueError:
            raise ValueError("bad_backup") from None
        pk = signer_mod.pubkey_of(sk)
        if self.me_key and pk != self.me_key:
            raise ValueError("not_this_account")
        try:
            self._signer = signer_mod.LocalSigner.keep(sk, self.data_dir)
        except keystore.NoKeyring:
            raise ValueError("no_keyring") from None
        self.me_key = pk
        log.info("nostr: the key taken back from its backup")
        return pk

    def _write_relays(self):
        """Where my events go: my write relays (NIP-65) and the configured ones."""
        base = [r for r in (events.norm_relay(x) for x in self.cfg.get("relays") or ()) if r]
        mine = list(self._relays_of([self.me_key]).get(self.me_key, ((), (), 0))[0]) \
            if self.me_key else []
        return list(dict.fromkeys(mine + base))

    def _publish(self, ev, to=(), after=0, relays=None, only=False):
        """Sign and send → the signed event. to: people whose read relays get it too
        (whom it answers or names: outbox). after: a time it must be newer than (a
        replaceable event's last version, made the same second). relays: a place's own
        (a community's, a chat's) besides mine; only: those alone (a group's relay: what
        is said there stays there, NIP-29)."""
        s = self.signer()
        if s is None:
            raise ApiError(403, "Nostr: reading only — log in with your nsec1… (kept in "
                                "the system's keyring) or a bunker://… to write")
        if not self._relay_lists_done and ev.get("kind") not in (
                events.RELAYS, dm_mod.DM_RELAYS) and \
                time.time() >= self._relay_lists_again:
            self._relay_lists_done = True
            with self._turn():
                self._publish_relay_lists()
        ev = dict(ev, created_at=max(int(time.time()), int(after) + 1 if after else 0))
        bits = min(int(self.cfg.get("pow", 0) or 0), POW_MAX)
        if bits and ev.get("kind") not in (events.DELETION,):
            ev = self._mine(ev, bits)
        try:
            signed = s.sign(ev)
        except signer_mod.SignerError as e:
            raise ApiError(502, f"Nostr: {e}") from None
        if only:
            relays = list(dict.fromkeys(relays or ()))
            to = ()
        else:
            relays = list(relays or ()) + self._write_relays()
        people = [p for p in dict.fromkeys(to) if p and p != self.me_key][:10]
        if people:
            lists = self._relays_of(people)
            for p in people:
                relays += list(lists.get(p, ((), (), 0))[1])[:2]
        relays = list(dict.fromkeys(relays))[:max(12, len(self._write_relays()))]
        if not relays:
            raise ApiError(503, "Nostr: no relay to write to — add one (nostr.relays)")
        said = self.pool.publish(signed, relays)
        took = [u for u, (ok, _w) in said.items() if ok]
        asked = [_pow_asked(w) for u, (ok, w) in said.items() if not ok]
        need = max([b for b in asked if b] or [0])
        if not took and need and need <= POW_MAX:  # NIP-13: the relay wants work done
            log.info("nostr: the relays ask %d bits of work: done, sent again", need)
            ev = self._mine({k: v for k, v in ev.items()}, need)
            try:
                signed = s.sign(ev)
            except signer_mod.SignerError as e:
                raise ApiError(502, f"Nostr: {e}") from None
            said = self.pool.publish(signed, relays)
            took = [u for u, (ok, _w) in said.items() if ok]
        log.info("nostr: kind %d sent: %d of %d relays took it", signed["kind"], len(took),
                 len(said))
        if not took:
            raise ApiError(502, "Nostr: no relay took it — " + "; ".join(
                f"{u}: {w}" for u, (_ok, w) in list(said.items())[:4]))
        with self._lock:
            self._events[signed["id"]] = dict(signed, _relay=took[0])
        if events.kept_kind(signed["kind"]):
            self._keep_mine(signed, sent=True)
            self._sure_put(signed["kind"], signed["created_at"])
        elif signed["kind"] == events.DELETION:
            self._tomb_mine(signed, sent=True)
        return signed

    def _publish_relay_lists(self):
        """Before my first event: where I write and read (NIP-65, kind 10002) and where my
        messages go (NIP-17, kind 10050) published — the configured relays — when I have
        none anywhere (nostr.publish_relays): else no one finds my posts' replies or can
        write to me. Never over one that exists: only when every relay of the settings
        said there is none."""
        relays = [r for r in (events.norm_relay(x) for x in self.cfg.get("relays") or ()) if r]
        if not relays or not self.cfg.get("publish_relays", True) or not self.me_key:
            return
        if self._get("relay_lists_seen") == self.me_key:
            return
        for kind, tag in ((events.RELAYS, "r"), (dm_mod.DM_RELAYS, "relay")):
            try:
                if self._base_for(kind, "relay list", full=True) is not None:
                    continue
                if kind == events.RELAYS and (  # only a new account's: one with a past may
                        self._base_for(events.PROFILE, "profile", full=True) is not None
                        or self._base_for(events.CONTACTS, "follow list", full=True)
                        is not None):  # have its list
                    continue  # on relays not asked here — a new one would replace it
                self._publish({"kind": kind, "content": "",
                               "tags": [[tag, r] for r in relays[:8]]})
                log.info("nostr: kind %d published: I had none", kind)
                with self._lock:
                    if kind == events.RELAYS:
                        self._relay_lists.pop(self.me_key, None)
            except ApiError as e:  # asked again with an event of mine, some time later
                self._relay_lists_done = False
                self._relay_lists_again = time.time() + RELAY_LISTS_AGAIN_S
                log.info("nostr: kind %d not published: %s", kind, e)
        if self._relay_lists_done:  # looked at in full: not asked again for this key
            self._set("relay_lists_seen", self.me_key)

    def _mine(self, ev, bits):
        got = events.mined(ev, self.me_key, bits)
        if got is None:
            raise ApiError(503, f"Nostr: {bits} bits of work not found in time")
        return got

    def _by_ref(self, sid):
        ref = self._ref(sid)
        if ref and ref.get("type") == "address":  # an article named by its naddr
            return self._addressed(ref["kind"], ref["author"], ref["d"], ref["relays"])
        return self._event(ref["id"], ref.get("relays") or ()) if ref else None

    def _target(self, sid):
        """The note a status id names (a repost's own id → the note inside)."""
        ev = self._by_ref(sid)
        if ev is None:
            raise ApiError(404, "Nostr: no such note")
        if ev["kind"] in (events.REPOST, events.GENERIC_REPOST):
            got, rid = events.reposted(ev)
            ev = got if got is not None and self.pool.ok(got) else self._event(rid)
            if ev is None:
                raise ApiError(404, "Nostr: no such note")
        return ev

    def _hint(self, ev):
        return ev.get("_relay") or (self._write_relays() or [""])[0]

    def _after_change(self, eid):
        with self._lock:
            self._counted.pop(eid, None)
        return self.status(eid)

    def post_status(self, text, visibility="public", in_reply_to_id=None, spoiler_text="",
                    media_ids=(), markdown=False, language="", sensitive=False, poll=None,
                    quoted_status_id=None, quote_policy="", interaction_policy=None,
                    scheduled_at=None, idempotency_key=None, timeout=30, body_extra=None,
                    title="", circle=None, event=None):
        """A note (kind 1): a reply (NIP-10 marked tags), a quote (q tag, NIP-18), people
        named (nostr:npub…, NIP-27) and #tags as tags, a content warning (NIP-36); with
        a title, an article (NIP-23, kind 30023: the text its Markdown). Everything on
        Nostr is public: "followers only" and "direct" are refused, not published to
        all. circle: a place of mine (channels.py) the post goes into instead — a
        community, a group (with a title: a thread), a public chat. An answer to anything
        but a note keeps its place (channels._answer_tags)."""
        if event is not None:
            return self._make_event(str(title or "").strip(), str(text or ""), event,
                                    media_ids)
        if circle and in_reply_to_id:
            circle = None  # a chain's next part: the answer keeps the place by itself
        if circle:
            visibility = "public"
        if visibility == "direct":
            if poll or media_ids or quoted_status_id or str(title or "").strip():
                raise ApiError(422, "Nostr: a direct message is words only")
            return self._send_dm(text, in_reply_to_id)
        if visibility == "private":
            raise ApiError(422, "Nostr: there is no \"followers only\" — a post is public, "
                                "or a direct message")
        if scheduled_at:
            raise ApiError(501, "Nostr: no scheduled posts — the relays keep none")
        if poll and media_ids:
            raise ApiError(422, "Nostr: a poll or pictures, not both")
        title = str(title or "").strip()
        if title and (poll or in_reply_to_id) and not circle:
            raise ApiError(422, "Nostr: an article is neither a poll nor an answer")
        if circle and poll:
            raise ApiError(422, "Nostr: into a place goes a post of words and pictures")
        files = []
        for mid in media_ids or ():
            m = self._uploads.get(str(mid))
            if m is None:
                raise ApiError(422, "Nostr: a picture not uploaded here — attach it again")
            files.append(m)
        text = re.sub(r"(?<![\w:/])@?((?:npub1|nprofile1|note1|nevent1|naddr1)"
                      r"[02-9ac-hj-np-z]+)", r"nostr:\1", str(text or ""))
        tags, to = [], []
        place = None  # (kind, its tags, its relays or None, only those)
        if in_reply_to_id:
            parent = self._target(in_reply_to_id)
            got = self._answer_tags(parent)
            if got is not None:
                place = (got[0], got[1], got[2], got[2] is not None)
                to = [parent["pubkey"]]
        if in_reply_to_id and place is None:
            root = events.thread_refs(parent)[0] or parent["id"]
            if root == parent["id"]:
                tags.append(["e", root, self._hint(parent), "root", parent["pubkey"]])
            else:
                tags.append(["e", root, "", "root"])
                tags.append(["e", parent["id"], self._hint(parent), "reply",
                             parent["pubkey"]])
            to = [parent["pubkey"]] + [t[1] for t in events.tags_of(parent, "p")
                                       if len(t) > 1]
            addr = events.address(parent) or next(
                (t[1] for t in events.tags_of(parent, "a") if len(t) > 1), None)
            if addr:  # an article answered (or a thread under one): its address said
                tags.append(["a", addr, self._hint(parent)])
        if quoted_status_id:
            q = self._target(quoted_status_id)
            tags.append(["q", q["id"], self._hint(q), q["pubkey"]])
            to.append(q["pubkey"])
            text = text.rstrip() + "\n\nnostr:" + bech32.nevent(q["id"], [self._hint(q)],
                                                                   q["pubkey"])
        for m in bech32.FOUND.finditer(text):
            try:
                ref = bech32.parse(m.group(1))
            except ValueError:
                continue
            if ref["type"] == "pubkey":
                to.append(ref["pubkey"])
        to = [p for p in dict.fromkeys(to) if p and events._HEX.match(p)]
        named = {t[1] for t in (place[1] if place else ()) if t[0] == "p" and len(t) > 1}
        tags += [["p", p] for p in to if p != self.me_key and p not in named]
        for tag in dict.fromkeys(t.lower() for t in re.findall(r"(?<![\w&/])#(\w+)", text)):
            tags.append(["t", tag])
        if spoiler_text or sensitive:
            tags.append(["content-warning", str(spoiler_text or "")])
        kind = events.NOTE
        if poll:  # NIP-88: the text is the question, each option a tag
            opts = [str(o).strip() for o in poll.get("options") or () if str(o).strip()]
            if len(opts) < 2:
                raise ApiError(422, "Nostr: a poll needs two options at least")
            kind = events.POLL
            tags += [["option", _option_id(i), o] for i, o in enumerate(opts)]
            tags.append(["polltype", "multiplechoice" if poll.get("multiple")
                         else "singlechoice"])
            if poll.get("expires_in"):
                tags.append(["endsAt", str(int(time.time()) + int(poll["expires_in"]))])
            tags += [["relay", r] for r in self._write_relays()[:3]]
        if files and title:  # an article's pictures: Markdown's own
            text = (text.rstrip() + "\n\n" if text.strip() else "") + "\n\n".join(
                "![" + (m.get("alt") or "").replace("]", " ") + "](" + m["url"] + ")"
                for m in files)
            tags += [media_mod.imeta_tag(m, m.get("alt", "")) for m in files]
        elif files:  # NIP-92: the addresses in the text, what they are in imeta tags
            text = (text.rstrip() + "\n\n" if text.strip() else "") + \
                "\n".join(m["url"] for m in files)
            tags += [media_mod.imeta_tag(m, m.get("alt", "")) for m in files]
        if circle:
            kind, head, relays = self._place_post(circle, text, [], title)
            place = (kind, head, relays, kind in (events.GROUP_CHAT, events.GROUP_THREAD))
            title = ""
        if place is not None:
            signed = self._publish({"kind": place[0], "content": text,
                                    "tags": place[1] + tags}, to, relays=place[2],
                                   only=place[3])
            return self._statuses([signed], counts=False)[0]
        if title:  # NIP-23: addressed by a d tag of its own, never replaced by another
            kind = events.ARTICLE
            now = int(time.time())
            slug = re.sub(r"[^\w]+", "-", title.lower()).strip("-")[:48]
            tags = [["d", f"{slug}-{now:x}" if slug else f"{now:x}"], ["title", title],
                    ["published_at", str(now)]] + tags
        signed = self._publish({"kind": kind, "content": text, "tags": tags}, to)
        return self._statuses([signed], counts=False)[0]

    def _make_event(self, title, text, event, media_ids=()):
        """A calendar event of mine (NIP-52): a day's (kind 31922: dates, the end exclusive
        — the day after the last one) or a timed one (31923: unix times, its D tags, the
        time zone). event: core.writing.event_times()'s, with "location"."""
        if not title:
            raise ApiError(422, "Nostr: an event needs a title")
        now = int(time.time())
        slug = re.sub(r"[^\w]+", "-", title.lower()).strip("-")[:40]
        tags = [["d", f"{slug}-{now:x}" if slug else f"{now:x}"], ["title", title]]
        start, end = event.get("start"), event.get("end")
        if event.get("all_day"):
            from datetime import date, timedelta
            kind = events.DATE_EVENT
            tags.append(["start", str(start)])
            if end and end != start:
                tags.append(["end", (date.fromisoformat(str(end)) + timedelta(days=1))
                             .isoformat()])
        else:
            kind = events.TIME_EVENT
            start = int(start)
            tags.append(["start", str(start)])
            if end:
                tags.append(["end", str(int(end))])
            last = int(end) - 1 if end and int(end) > start else start
            tags += [["D", str(d)] for d in range(start // 86400, last // 86400 + 1)][:60]
            if event.get("tz"):
                tags.append(["start_tzid", str(event["tz"])])
        if event.get("location"):
            tags.append(["location", str(event["location"])])
        for mid in media_ids or ():
            m = self._uploads.get(str(mid))
            if m is not None:
                tags.append(["image", m["url"]])
                break
        for tag in dict.fromkeys(t.lower() for t in re.findall(r"(?<![\w&/])#(\w+)", text)):
            tags.append(["t", tag])
        signed = self._publish({"kind": kind, "content": text, "tags": tags})
        return self._statuses([signed], counts=False)[0]

    def edit_status(self, sid, text, spoiler_text="", media_ids=(), markdown=False,
                    media_attributes=None, sensitive=None, poll=None):
        """My article or calendar event changed: published anew under its address (the
        same d, kind and the tags it had, the text and warning new) — a newer version
        replaces it everywhere. A note can't be changed (no edits in Nostr): refused."""
        ev = self._target(sid)
        if ev["pubkey"] != self.me_key:
            raise ApiError(403, "Nostr: not your post")
        if events.address(ev) is None or ev["kind"] not in events.EDITABLE:
            raise ApiError(422, "Nostr: a note can't be changed — delete it and post anew")
        tags = [list(t) for t in ev.get("tags") or ()
                if t and t[0] not in ("content-warning", "t")]
        if spoiler_text or sensitive:
            tags.append(["content-warning", str(spoiler_text or "")])
        for tag in dict.fromkeys(t.lower() for t in re.findall(r"(?<![\w&/])#(\w+)",
                                                                str(text or ""))):
            tags.append(["t", tag])
        if ev["kind"] == events.ARTICLE and not events.tag_value(ev, "published_at"):
            tags.append(["published_at", str(ev["created_at"])])
        signed = self._publish({"kind": ev["kind"], "content": str(text or ""),
                                "tags": tags}, after=ev["created_at"])
        return self._statuses([signed], counts=False)[0]

    def status_source(self, sid):
        """{text, spoiler_text} of a post of mine as I wrote it (an article's Markdown)."""
        ev = self._target(sid)
        return {"id": ev["id"], "text": ev.get("content") or "",
                "spoiler_text": events.tag_value(ev, "content-warning") or ""}

    def report(self, acc_id, status_ids=(), comment="", forward=False, category="other",
               rule_ids=()):
        """A report (NIP-56, kind 1984) — public, on my relays and the author's: the
        person (``p``) and each post (``e``), each with its type; the words its content.
        Mastodon's categories as NIP-56's types; no server, so no rules, no forwarding."""
        pk = self._pubkey(acc_id)
        if not pk:
            raise ApiError(422, "Nostr: whom to report?")
        kind = REPORT_TYPES.get(category, "other")
        tags = [["p", pk, kind]]
        for sid in status_ids or ():
            ev = self._by_ref(sid)
            if ev is not None:
                tags.append(["e", ev["id"], kind])
                if events.address(ev):
                    tags.append(["a", events.address(ev), kind])
        self._publish({"kind": events.REPORT, "content": str(comment or ""), "tags": tags},
                      [pk])
        return {"id": "", "category": category}

    # ---- pictures (stage N3): Blossom or NIP-96, protocols/nostr/media.py ----------------
    def _sign_only(self, ev):
        """An event signed and not sent (an upload's authorization)."""
        s = self.signer()
        if s is None:
            raise ApiError(403, "Nostr: reading only — log in with your nsec1… or a "
                                "bunker://… to write")
        try:
            return s.sign(dict(ev, created_at=int(time.time())))
        except signer_mod.SignerError as e:
            raise ApiError(502, f"Nostr: {e}") from None

    def _media_servers(self):
        """Where files go: my own list (BUD-03, kind 10063), then nostr.media_servers."""
        mine = []
        if self.me_key:
            got = self._ask([{"kinds": [media_mod.SERVER_LIST], "authors": [self.me_key],
                              "limit": 1}])
            if got:
                mine = media_mod.servers_of(max(got, key=lambda e: e["created_at"]))
        conf = [s for s in (media_mod._norm(x) for x in self.cfg.get("media_servers") or ())
                if s]
        return list(dict.fromkeys(mine + conf))

    def upload_media(self, path, description="", focus=None, thumbnail=None):
        """A picture (a video, a sound) put on a media server → the core's media dict;
        its id is the file's hash, the note made with it names the address (post_status)."""
        import mimetypes

        import requests
        mime = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if self.signer() is None:  # said before the file goes anywhere
            self._sign_only({})
        servers = self._media_servers()
        if not servers:
            raise ApiError(422, "Nostr: no media server to put the file on — publish your "
                                "list (kind 10063) or name one in nostr.media_servers")
        try:
            m = media_mod.upload(self.session or requests, servers, str(path), mime,
                                 self._sign_only, description or "")
        except media_mod.UploadError as e:
            raise ApiError(502, f"Nostr: no media server took the file — {e.args[-1]}") \
                from None
        m["alt"] = description or ""
        self._uploads[m["sha256"]] = m
        return self._media_dict(m)

    def _media_dict(self, m):
        w, _x, h = (m.get("dim") or "").partition("x")
        meta = {"original": {"width": int(w), "height": int(h)}} \
            if w.isdigit() and h.isdigit() else {}
        return {"id": m["sha256"], "type": events.media_kind(m["url"], m.get("type", ""))
                or "unknown", "url": m["url"], "preview_url": m["url"],
                "description": m.get("alt") or None, "meta": meta}

    def update_media(self, media_id, description=None, focus=None, thumbnail=None):
        """The description of a file not yet posted: kept here, said in its imeta."""
        m = self._uploads.get(str(media_id))
        if m is None:
            raise ApiError(404, "Nostr: no such file")
        if description is not None:
            m["alt"] = description
        return self._media_dict(m)

    def delete_status(self, sid):
        """A deletion (NIP-09) of my note → the note as it was (for "delete and redraft")."""
        ev = self._by_ref(sid)
        if ev is None or ev["pubkey"] != self.me_key:
            raise ApiError(403, "Nostr: only your own posts can be deleted")
        before = self._statuses([ev], counts=False)
        tags = [["e", ev["id"]], ["k", str(ev["kind"])]]
        if events.address(ev):  # an article: every version of it, by its address
            tags.insert(1, ["a", events.address(ev)])
        sent = self._publish({"kind": events.DELETION, "content": "", "tags": tags},
                             after=ev["created_at"])  # an article: after its last version
        if events.address(ev):
            with self._lock:
                self._deleted_at[events.address(ev)] = sent["created_at"]
        with self._lock:
            self._deleted.setdefault(ev["id"], set()).add(self.me_key)
        out = before[0] if before else {"id": ev["id"]}
        return dict(out, text=ev.get("content") or "")

    def _mine_to(self, kinds, eid, content=None):
        """My events of these kinds that point at a note (my likes, reposts of it)."""
        if not self.me_key:
            return []
        got = self._ask([{"kinds": list(kinds), "authors": [self.me_key], "#e": [eid]}],
                        self._write_relays() or None)
        return [e for e in got if (content is None or (e.get("content") or "") in content)
                and (events.reacted(e) == eid if e["kind"] == events.REACTION
                     else events.reposted(e)[1] == eid)]

    def _undo(self, kinds, eid, content=None):
        """Mine of these kinds pointing at the note deleted (NIP-09); content: only those
        saying one of these (a like's "+" or "", one emoji) — not every reaction of mine."""
        mine = self._mine_to(kinds, eid, content)
        if mine:
            self._publish({"kind": events.DELETION, "content": "",
                           "tags": [["e", e["id"]] for e in mine] +
                                   [["k", str(k)] for k in sorted({e["kind"] for e in mine})]})
            with self._lock:
                for e in mine:
                    self._deleted.setdefault(e["id"], set()).add(self.me_key)

    def favourite(self, sid, on=True):
        """A like: kind 7 "+" (NIP-25); off — my likes of it deleted."""
        return self.react_status(sid, "+", on)

    def dislike(self, sid, on=True):
        """A dislike: kind 7 "-" (NIP-25); off — mine deleted. → the post."""
        return self.react_status(sid, "-", on)

    def disliked_by(self, sid, max_id=None):
        """Who disliked a post: (accounts, None)."""
        ev = self._target(sid)
        got = self._ask([{"kinds": [events.REACTION], "#e": [ev["id"]], "limit": 500}],
                        self._relays_for([ev["pubkey"]], read=True))
        who = list(dict.fromkeys(e["pubkey"] for e in got
                                 if (e.get("content") or "").strip() == "-"
                                 and events.reacted(e) == ev["id"]))
        profiles = self._profiles_of(who) if who else {}
        return [events.account(p, profiles.get(p) or {}) for p in who], None

    favourites_next = None

    def favourites(self, limit=40, max_id=None, min_id=None):
        """What I liked (my kind 7 "+"), the last liked first; pages by my likes' times
        (favourites_next: the next page's cursor, "t<time>")."""
        if not self.me_key or min_id:
            self.favourites_next = None
            return []
        flt = {"kinds": [events.REACTION], "authors": [self.me_key], "limit": limit * 2}
        if max_id and str(max_id).startswith("t") and str(max_id)[1:].isdigit():
            flt["until"] = int(str(max_id)[1:]) - 1
        mine = [e for e in self._ask([flt], self._relays_for([self.me_key]) +
                                     self._write_relays())
                if (e.get("content") or "+").strip() in ("+", "")]
        mine.sort(key=lambda e: e["created_at"], reverse=True)
        mine = mine[:limit]
        self.favourites_next = f"t{mine[-1]['created_at']}" if len(mine) == limit else None
        order = list(dict.fromkeys(events.reacted(e) for e in mine if events.reacted(e)))
        found = self._events_by_id(order)
        sts = {s["id"]: dict(s, favourited=True)
               for s in self._statuses([found[i] for i in order if i in found])}
        return [sts[i] for i in order if i in sts]

    def quotes(self, sid, max_id=None):
        """Posts quoting this one (their q tag, NIP-18): (statuses, None)."""
        ev = self._target(sid)
        got = self._ask([{"kinds": list(events.NOTES), "#q": [ev["id"]], "limit": 100}],
                        self._relays_for([ev["pubkey"]], read=True))
        return self._statuses([e for e in got if events.quoted(e) == ev["id"]]), None

    def react_status(self, sid, name, on=True, style="pleroma"):
        """A reaction (NIP-25): "+" a like, an emoji any other; off — mine deleted. "⚡"
        (or the zaps' own reaction) is a zap (N6): nostr.zap_sats sent, when on."""
        if zaps_mod.is_zap(name):
            if not on:
                raise ApiError(422, "Nostr: a zap is paid — it can't be taken back")
            sum_named = str(name)[len(zaps_mod.ZAP):]  # "⚡100": that sum; "⚡2.1k": the usual
            return self.zap(sid, int(sum_named) if sum_named.isdigit() else
                            int(self.cfg.get("zap_sats") or 21))
        ev = self._target(sid)
        if on:
            tags = [["e", ev["id"], self._hint(ev), ev["pubkey"]], ["p", ev["pubkey"]],
                    ["k", str(ev["kind"])]]
            if events.address(ev):  # NIP-25: an article's address too (every version)
                tags.append(["a", events.address(ev), self._hint(ev), ev["pubkey"]])
            self._publish({"kind": events.REACTION, "content": name, "tags": tags},
                          [ev["pubkey"]])
        else:  # NIP-25: a like is "+" or nothing; only the reaction taken back goes
            self._undo([events.REACTION], ev["id"], content={"+", ""} if name == "+"
                       else {name})
        return self._after_change(ev["id"])

    def zap(self, sid, sats):
        """A zap (NIP-57) of so many sats to a post's author: an invoice asked of their
        Lightning address with my zap request in it, paid by my wallet (NIP-47) — only
        with nostr.zaps on and a wallet given at login. → the post."""
        ev = self._target(sid)
        self._zap_to(ev["pubkey"], sats, ev)
        log.info("nostr: a zap of %d sats paid", int(sats))
        return self._after_change(ev["id"])

    def zap_account(self, acc_id, sats):
        """A zap to a person, no post named (NIP-57's zap request without an e tag)."""
        pk = self._pubkey(acc_id)
        if not pk:
            raise ApiError(404, "Nostr: not a public key")
        self._zap_to(pk, sats, None)
        log.info("nostr: a zap of %d sats paid to a person", int(sats))
        return {}

    def _zap_to(self, pk, sats, ev):
        if not self.cfg.get("zaps", False):
            raise ApiError(403, "Nostr: zaps are off — nostr.zaps = true turns them on")
        wallet = zaps_mod.load_wallet(self.data_dir)
        if wallet is None:
            raise ApiError(422, "Nostr: no wallet — log in again with your key and a "
                                "nostr+walletconnect://… address after it")
        if self.signer() is None:
            self._publish({})  # says how to write
        prof = self._profiles_of([pk]).get(pk) or {}
        endpoint = zaps_mod.lnurl_of(prof)
        if endpoint is None:
            raise ApiError(422, "Nostr: they have no Lightning address to zap")
        msats = int(sats) * 1000
        relays = list(dict.fromkeys(self._relays_for([self.me_key], read=True) +
                                    self._relays_for([pk], read=True)))[:6]
        tags = [["relays", *relays], ["amount", str(msats)],  # NIP-57: and the address
                ["lnurl", bech32.encode("lnurl", endpoint.encode())], ["p", pk]]
        if ev is not None:
            tags += [["e", ev["id"]], ["k", str(ev["kind"])]]
            if events.address(ev):
                tags.append(["a", events.address(ev)])
        try:
            req = self.signer().sign({"kind": events.ZAP_REQUEST, "content": "",
                                      "tags": tags, "created_at": int(time.time())})
        except signer_mod.SignerError as e:
            raise ApiError(502, f"Nostr: {e}") from None
        self.pool.mine.update(wallet["relays"])
        what = f"{pk} {ev['id'] if ev else ''} {msats}"
        with self._lock:
            if what in self._zapping:
                raise ApiError(409, "Nostr: this very zap is being paid now")
            self._zapping.add(what)
        try:
            self._pay_once(what, wallet, lambda: zaps_mod.invoice(
                self._web_session(), endpoint, msats, req))
        except zaps_mod.ZapError as e:
            raise ApiError(502, f"Nostr: no zap — {e}") from None
        finally:
            with self._lock:
                self._zapping.discard(what)

    def _pay_once(self, what, wallet, new_invoice):
        """An invoice paid, and no second one while the first may have been: noted before
        the wallet is asked (in the store: a restart knows it too), it is forgotten once
        paid, or refused at the very first try. Whatever ended without a word — silence, a
        connection lost — the next try is for the same invoice, which is paid once."""
        def noted(entry=None):
            with self._lock:
                got = self._get("unpaid")
                left = {k: v for k, v in (got if isinstance(got, dict) else {}).items()
                        if k != what and v[1] > time.time()}
                if entry:
                    left[what] = entry
                self._set("unpaid", left)
        kept = self._get("unpaid")
        kept = kept.get(what) if isinstance(kept, dict) else None
        if not kept or kept[1] <= time.time():
            kept = None
        again = kept is not None
        pr = kept[0] if kept else new_invoice()
        if not again:
            noted([pr, time.time() + INVOICE_S])
        try:
            zaps_mod.pay(self.pool, wallet, pr)
        except zaps_mod.ZapUnsure:
            raise
        except zaps_mod.ZapError as e:
            if again and zaps_mod.already_paid(e):
                log.info("nostr: the zap had gone the first time")
            elif again:  # says nothing of the first try: that one may have gone
                raise
            else:
                noted()
                raise
        noted()

    def reblog(self, sid, on=True):
        """A repost (NIP-18): kind 6 with the note inside; off — mine deleted."""
        ev = self._target(sid)
        if on:  # NIP-18: kind 6 for a note, 16 (with k, a) for anything else; NIP-70: a
            inner = {k: v for k, v in ev.items() if not k.startswith("_")}  # protected one
            note = ev["kind"] == events.NOTE  # isn't carried inside
            tags = [["e", ev["id"], self._hint(ev)], ["p", ev["pubkey"]]]
            if not note:
                tags.append(["k", str(ev["kind"])])
                if events.address(ev):
                    tags.append(["a", events.address(ev), self._hint(ev)])
            self._publish({"kind": events.REPOST if note else events.GENERIC_REPOST,
                           "content": "" if events.protected(ev) else json.dumps(inner),
                           "tags": tags}, [ev["pubkey"]])
        else:
            self._undo([events.REPOST, events.GENERIC_REPOST], ev["id"])
        return self._after_change(ev["id"])

    def update_credentials(self, display_name=None, note=None, fields=None, locked=None,
                           bot=None, discoverable=None, avatar=None, header=None,
                           hide_collections=None, indexable=None, attribution_domains=None):
        """My profile (kind 0): the newest one's fields kept, these changed. fields: the
        kind 0's own — Website, ⚡ (a Lightning address), NIP-05; a picture or a banner
        (a path) is put on my media server first (Blossom, NIP-96)."""
        typed = {}
        for name, value in fields or ():
            name, value = str(name or "").strip(), str(value or "").strip()
            if not name and not value:
                continue
            key = _FIELD_NAMES.get(name.lower())
            if key is None:
                raise ApiError(422, "Nostr: a profile has only these fields — " +
                               ", ".join(n for n, _k in PROFILE_FIELDS))
            typed[key] = value
        pictures = {k: self.upload_media(p)["url"] for k, p in
                    (("picture", avatar), ("banner", header)) if p}
        with self._turn():  # (the pictures are up by now)
            newest = self._base_for(events.PROFILE, "profile") if self.me_key else None
            try:
                prof = json.loads(newest["content"]) if newest else {}
            except ValueError:
                prof = {}
            prof = prof if isinstance(prof, dict) else {}
            if display_name is not None:
                prof["display_name"] = display_name
                prof.setdefault("name", display_name)
            if note is not None:
                prof["about"] = note
            if bot is not None:
                prof["bot"] = bool(bot)
            if fields is not None:
                for _name, key in PROFILE_FIELDS:
                    if typed.get(key):
                        prof[key] = typed[key]
                    else:
                        prof.pop(key, None)
            prof.update(pictures)
            signed = self._publish({"kind": events.PROFILE, "content": json.dumps(
                prof, ensure_ascii=False), "tags": [list(t) for t in (newest or {}).get("tags")
                                                    or ()]},
                after=(newest or {}).get("created_at", 0))
            with self._lock:
                self._profiles[self.me_key] = (time.time(), signed)
        return self._account(self.me_key)

    def begin_follow_list(self, acc_id):
        """Follow them; the reader said that this account has no follow list yet, so one may
        be begun. (Said of this one time: nothing sent — asked again.)"""
        return self.follow(acc_id, begin=True)

    @in_turn
    def _publish_follow(self, pk, on, begin=False):
        """My contact list (NIP-02) with one person more or less: the newest one asked
        afresh, every other tag and its content kept. Not sent when the relays can't be
        asked, or have no list though one was seen: a list rebuilt from nothing would
        drop every follow."""
        newest = self._base_for(events.CONTACTS, "follow list")
        with self._lock:
            seen = self._contacts.get(self.me_key, (0, [], 0))[2]
        if newest is None and seen:
            raise ApiError(503, "Nostr: your follow list wasn't found on the relays now; "
                                "not changed, try again")
        if newest is None and not on:
            return  # no list, so nobody to take out of it
        if newest is None and not begin:
            # a new account — or an old one whose list is on relays not asked: a new list
            # would replace it everywhere
            raise AskFirst("follow_list", "Nostr: none of your relays has a follow list of "
                                          "yours; nothing changed")
        tags = [list(t) for t in (newest or {}).get("tags") or ()]
        tags = [t for t in tags if not (t and t[0] == "p" and len(t) > 1 and t[1] == pk)]
        if on:
            tags.append(["p", pk])
        signed = self._publish({"kind": events.CONTACTS,
                                "content": (newest or {}).get("content") or "", "tags": tags},
                               after=(newest or {}).get("created_at", 0))
        with self._lock:
            self._contacts[self.me_key] = (time.time(), events.follows(signed),
                                           signed["created_at"])


LIVE_RENEW_S = 600  # the live subscription made anew (whom I follow may have changed)


class _Live(threading.Thread):
    """The live stream of a Nostr account (NostrApi.live): stop() ends it."""

    def __init__(self, api, on_wake):
        super().__init__(daemon=True, name="fedtail-nostr-live")
        self.api, self.on_wake = api, on_wake
        self.done = threading.Event()
        self.watch = None

    def _filters(self):
        api = self.api
        now = int(time.time())
        authors = ([api.me_key] if api.me_key else []) + api.my_follows()
        filters, relays = [], []
        if authors:
            filters.append({"kinds": list(events.POSTS), "authors": authors[:1000],
                            "since": now})
            relays += api._relays_for(authors)
        if api.me_key:  # what answers me, where it is sent: my read relays
            filters.append({"kinds": list(INTERACTIONS), "#p": [api.me_key], "since": now})
            relays += api._relays_for([api.me_key], read=True)
        return filters, list(dict.fromkeys(relays))

    def run(self):
        while not self.done.is_set():
            try:
                filters, relays = self._filters()
            except ApiError as e:
                log.info("nostr live: %s", e)
                filters, relays = [], []
            if filters and relays:
                log.info("nostr live: %d relays", len(relays))
                self.watch = self.api.pool.watch(filters, relays,
                                                 lambda _ev: self.on_wake())
                self.watch.start()
            self.done.wait(LIVE_RENEW_S if filters else 120)
            if self.watch is not None:
                self.watch.stop()
                self.watch = None

    def stop(self):
        self.done.set()
        if self.watch is not None:
            self.watch.stop()
