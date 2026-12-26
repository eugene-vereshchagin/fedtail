"""The rounds: the poll loop and one round of it (every source caught up, the lanes'
rules, notifications), its pace — slow mode, "notify at most every N minutes", the
server's request budget, backing off — and the live stream that wakes it."""

import contextlib
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import requests

from ..i18n import _
from ..version import USER_AGENT
from . import (
    lanes,
    neterr,
    sources,
    store_repair,
    subs,
)
from .model import real
from .proto import Error as ApiError  # the protocol's error answer (core/proto.py)
from .proto import RateLimited, raw
from .state import CoreState
from .store import sort_key

log = logging.getLogger("fedtail.core.app")  # the Core's log: one name for all its parts


def _iso_ago(seconds):
    """A moment `seconds` ago as the store writes times (store.now_iso)."""
    from datetime import UTC, datetime, timedelta
    return (datetime.now(UTC) - timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


PARENTS_FIRST = 20  # parents fetched before the rules sort a round's replies


@contextlib.contextmanager
def _taking(new_by_source, name):
    """A list for a source's new ids: what it holds is among the round's news also when
    the fetch fails on a later page (stored, no later round brings it)."""
    got: list = []
    try:
        yield got
    finally:
        new_by_source[name] = _join(got, new_by_source.get(name))


def _join(fresh, more):
    """A source's new ids, then those of `more` not among them."""
    fresh = list(fresh or ())
    seen = set(fresh)
    return fresh + [i for i in more or () if i not in seen]


class Offline(Exception):
    """The account's own server out of reach at all — no network, its name not resolved,
    the connection refused: the round stops at the first such answer instead of asking
    every source in turn (each failing alike, each said to the user), and counts as a
    failed one, so the next waits longer (backoff)."""


def _due(last, every):
    """Time to do it again? (last: monotonic seconds, None = never done). Not
    "last = 0": monotonic time starts near zero at boot, so that would wait."""
    return last is None or time.monotonic() - last > every


class PollMixin(CoreState):
    """A part of Core (core/app.py): see the module's words."""

    # may the live stream run on the network there is now (stream_allowed: the phone's)
    _stream_ok = True

    def start_polling(self):
        if self._poller:
            return
        self._start_stream()
        self._poller = threading.Thread(target=self._poll_loop, name="fedtail-poll", daemon=True)
        self._poller.start()
        if self.sync:
            self.sync.start()

    def poll_now(self):
        self._urgent = True  # asked for (Refresh, a post sent): no waiting
        self._wake.set()

    hand_refreshes = 0  # "Refresh" pressed: the lanes holding new posts let them in

    def refresh_by_hand(self):
        """The interface's Refresh (⟳, F5): a round at once, and feed.on_new = "hold"
        lets the new posts it held into the lanes. → a future of how it went (and the
        event "refreshed", the same): {"new": n} | {"error": words} | {"wait_until": t}
        — a press that brought nothing looked like a button that does nothing (30.10);
        common/results.refresh_text says it."""
        from concurrent.futures import Future
        self.hand_refreshes += 1
        fut = Future()
        until = self._quiet_until or 0
        if until > time.time():  # the server's budget waited out: the round comes then
            self._refreshed([fut], {"wait_until": until})
        else:
            with self._hand_lock:
                self._hand_waiting.append(fut)
        self.poll_now()
        return fut

    def _refreshed(self, futs, result):
        for f in futs:
            if not f.done():
                f.set_result(result)
        if futs:
            self.emit("refreshed", result)

    def _poll_soon(self):
        """The live stream says something came: a poll, but not more often than
        poll.stream_gap_seconds — a busy server sends events many times a minute, and
        every poll asks each lane (a dozen requests and some CPU each time). In slow
        mode the stream wakes nothing: the news waits for its round."""
        if self.slow_minutes():
            return
        self._wake.set()

    def slow_minutes(self):
        """poll.slow_minutes: 0 — news as it comes; N — a round every N minutes only
        (Refresh still asks at once), so nothing stirs between them."""
        try:
            return max(0, int(self.cfg["poll"].get("slow_minutes", 0) or 0))
        except (TypeError, ValueError):
            return 0

    def set_slow(self, minutes):
        """Slow mode for this run, at once (the place saves it in the file too)."""
        self.cfg["poll"]["slow_minutes"] = max(0, int(minutes or 0))
        self._wake.set()  # the poller works out its next round anew

    def next_round(self):
        """Slow mode: when the next round comes (time.time()), or None."""
        return self._next_round if self.slow_minutes() else None

    def slow_due(self):
        """A round now keeps to slow mode: off, or its minutes have passed since the last
        (a phone's round from the system or a push asks this first)."""
        slow = self.slow_minutes()
        last = self._last_poll_ok
        return not slow or last is None or time.time() - last >= slow * 60 - 5

    def calm(self, name):
        """Minutes a lane's notifications and sound wait after its last (0: as they come)."""
        try:
            return max(0, int(self.get_state(f"calm.{name}", 0) or 0))
        except (TypeError, ValueError):
            return 0

    def set_calm(self, name, minutes):
        self.set_state(f"calm.{name}", max(0, int(minutes or 0)) or None)
        if not minutes:
            self._calm_last.pop(name, None)

    def _start_stream(self):
        """poll.stream: the server's live stream wakes the poller when something
        arrives. The stream itself fetches nothing: the poll does, as always."""
        if self.cfg["poll"].get("stream", "auto") == "off" or not self.auth or \
                not self._stream_ok or self._stream is not None:
            return
        if callable(getattr(type(self.api), "live", None)):  # its own (Nostr's relays)
            self._stream = self.api.live(self._poll_soon)
            self._stream.start()
            return
        if not getattr(self.api, "has_stream", False):  # a test's fake API has none
            return
        stream = self.proto.stream
        base = self._stream_url()
        if not base:
            return

        def on_event(name):
            if name in stream.WAKE_ON:
                log.debug("stream: %s", name)
                self._poll_soon()
        self._stream = stream.Stream(base, self.auth["token"], on_event,
                                     user_agent=USER_AGENT, on_change=self.post_changed,
                                     on_post=self._told_of)
        self._stream.start()

    TOLD_KEPT = 200  # posts said by the stream and not looked for yet, at most

    def _told_of(self, item_id, created):
        """The stream's thread: Home got this post (for _told_behind)."""
        with self._told_lock:
            self._told_posts[item_id] = created
            while len(self._told_posts) > self.TOLD_KEPT:
                del self._told_posts[next(iter(self._told_posts))]

    def _told_behind(self):
        """When the oldest post was written which the stream told of and "newer than the
        newest I have" will never bring, or None. A server numbers a post by when it was
        written: another's, written a moment before mine and delivered a moment after,
        stands behind mine — and Home had it only with the next look for late posts, up
        to feed.late_minutes later (the lab of 26.12). Each is looked for once; one newer
        than all stored waits for the next round, which brings it as ever."""
        with self._told_lock:
            told = dict(self._told_posts)
        if not told:
            return None
        newest = self.store.newest_sort("home")
        if newest is None:
            return None
        behind = {i: at for i, at in told.items() if sort_key(at, i) <= newest}
        with self._told_lock:
            for i in behind:
                self._told_posts.pop(i, None)
        # (one dated further back than late posts are looked for: whoever wrote it chose
        # that date, and it is worth no pages)
        far = _iso_ago(float(self.cfg["feed"].get("late_hours", 12)) * 3600)
        return min((at for i, at in behind.items()
                    if at > far and "home" not in self.store.sources_of(i)), default=None)

    def stream_allowed(self, on):
        """The phone's phone.stream ("wifi": on Wi-Fi only): the live stream stopped
        on a metered network, started again on Wi-Fi. Polling goes on either way. Said
        before start_polling: the stream isn't started at all."""
        self._stream_ok = bool(on)
        running = self._stream
        if not on and running is not None:
            running.stop()
            self._stream = None
            log.info("stream: off (phone.stream)")
        elif on and running is None and self.auth and self.me is not None:
            self._start_stream()

    def _stream_url(self):
        """Where the stream is, with the token: my server's own (or the host it names
        for it, on the same site), over TLS only. None: no stream, polling does it."""
        stream = self.proto.stream
        server = self.auth["server"]
        if not server.startswith("https://"):  # the token in the clear: polling only
            log.warning("stream: off, the server is not https")
            return None
        base = self.caps.streaming or server
        if not stream.same_site(base, server):  # the token goes to my server only
            log.warning("stream: the server names another site for it; using its own")
            base = server
        base = base.replace("https://", "wss://", 1)
        if not base.startswith("wss://"):  # http://, ws://, no scheme: never in the clear
            base = "wss://" + base.split("://")[-1]
        return base

    def pause_polling(self, on=True):
        """Out of sight (a phone's app in the background): no rounds until resumed; a
        resume polls at once, and syncs: the read marks of the other devices came while
        the app was away (25.11: up to a minute of their counts before). Going out of
        sight, what was read here goes out at once, not after the debounce: the phone
        put away right after reading may be frozen before it — and the office's desktop
        showed it all unread again. The desktop never pauses."""
        self._paused = on
        sync = getattr(self, "sync", None)
        if not on:
            self.poll_now()
            if sync is not None:
                sync.wake()
        elif sync is not None:
            try:
                self.bg.submit(sync.step, False)  # out only: no need to read back now
            except RuntimeError:  # shut down: its last round sends it
                pass

    def _poll_loop(self):
        while not self._stop.is_set():
            if self._paused and not self._hand_waiting:
                self._wake.wait(60)
                self._wake.clear()
                if not self._hand_waiting:  # a Refresh pressed: its round all the same
                    continue
            try:
                self._loop_round()
            except RateLimited as e:  # the server says wait: _pace() waits, said once
                log.info("poll: the server's limit is spent (%s) — the round cut short", e)
            except Exception as e:  # never let the poller die silently
                if self._stop.is_set():
                    return
                if self.api is None:
                    log.info("poll: %s, logged out in the middle of a round", type(e).__name__)
                    continue
                self.store.note_damage(e)
                log.exception("poll failed")
                self._poll_failures += 1
                self._last_poll_error = f"{time.strftime('%H:%M')} {e.__class__.__name__}"
                self.emit("error", str(e))
            quiet = self._pace()
            self._quiet_until = time.time() + quiet if quiet > 0 else 0
            if quiet > 0:
                # the server's budget is nearly spent: nothing until its window starts
                # anew — a Refresh doesn't cut it short (it would only earn a 429)
                self._stop.wait(quiet)
                continue
            done = time.monotonic()
            back = self.backoff()
            if back:  # failing round after round: wait longer each time (Refresh still asks)
                self._wake.wait(back)
                self._wake.clear()
                self._urgent = False
                continue
            if self.slow_minutes():
                self._slow_wait(done)
                continue
            self._next_round = None
            if self._nap(float(self.cfg["poll"]["interval_seconds"])):
                self._urgent = True  # back from sleep: what came meanwhile, at once
            self._wake.clear()
            gap = float(self.cfg["poll"].get("stream_gap_seconds", 10))
            left = gap - (time.monotonic() - done)
            if not self._urgent and left > 0 and not self._stop.is_set():
                # woken by the stream right after a poll: gather what else comes meanwhile
                self._wake.wait(left)  # Refresh still cuts it short
                self._wake.clear()
            self._urgent = False

    def _slow_wait(self, done):
        """Slow mode: sleep till the round is due — the stream doesn't wake it, Refresh
        does; slow mode changed meanwhile: the wait worked out anew."""
        while not self._stop.is_set():
            slow = self.slow_minutes()
            if not slow:
                break
            end = done + slow * 60
            self._next_round = time.time() + max(0.0, end - time.monotonic())
            left = end - time.monotonic()
            if left <= 0:
                break
            self._wake.wait(left)
            self._wake.clear()
            if self._urgent:
                break
        self._urgent = False

    NAP_STEP = 30  # s: how often a wait looks whether the computer slept meanwhile

    def _nap(self, seconds, clock=time.time, mono=time.monotonic):
        """Wait for the next round (a wake — Refresh, the stream — ends it early). True:
        the computer slept meanwhile (the wall clock went on far more than the monotonic
        one, which stands still in a suspend) — the wait ends then too: the news of the
        night comes on waking, not a round later."""
        end = mono() + seconds
        while True:
            left = end - mono()
            if left <= 0:
                return False
            w0, m0 = clock(), mono()
            if self._wake.wait(min(left, self.NAP_STEP)):
                return False
            if (clock() - w0) - (mono() - m0) > self.NAP_STEP:
                log.info("poll: the computer slept — a round now")
                return True

    BACKOFF_MAX = 15 * 60  # s: the longest wait between failing rounds

    def _loop_round(self):
        """A round of the loop: the server out of reach is said once an outage; the
        Refresh presses made before it began are told how it went."""
        with self._hand_lock:
            asked, self._hand_waiting = self._hand_waiting, []
        self._round_new = 0
        # the first round shows what is new before it looks for late posts (in slow mode the
        # next round is far off: all in one, as ever)
        first = self._poll_count == 0 and not self.slow_minutes()
        for name in self._late_later or ():  # put off by a round that was cut short: due still
            self._late_checked.pop(name, None)
        self._late_later = [] if first else None
        try:
            self.poll_once()  # counts the rounds failing in a row itself
        except Offline as e:
            self._went_offline(e.__cause__ or e)
            self._refreshed(asked, {"error": neterr.words(e.__cause__ or e,
                                                          getattr(self.api, "host", "?"))})
            return
        except RateLimited:
            budget = getattr(self.api, "budget", None)
            self._refreshed(asked, {"wait_until": getattr(budget, "reset", 0) or time.time()})
            raise
        except Exception as e:
            self._refreshed(asked, {"error": str(e)[:200]})
            raise
        self._back_online()
        self._refreshed(asked, {"new": int(self._round_new or 0)})
        self._after_round()
        self._reading_moment()  # marks stopped a while: "reading ended" (diag.moment)

    def _cut_off(self, e):
        """Is e the own server out of reach (not one source's other server: an RSS
        site, another server's lane)?"""
        if not isinstance(e, requests.ConnectionError):
            return False
        url = getattr(getattr(e, "request", None), "url", None) or ""
        host = (urlsplit(url).hostname or "").lower()
        return not host or host == getattr(self.api, "host", host)

    def _round_error(self, where, e):
        """A source's failure in a round: the server out of reach stops the round
        (Offline); anything else is said and the round goes on."""
        if self.api is None:  # logged out meanwhile: what fails now is no news
            log.info("%s: %s, logged out in the middle of a round", where, type(e).__name__)
            return
        if self._cut_off(e):
            raise Offline(str(e)) from e
        if where.removeprefix("list:") in self._lists_gone and \
                getattr(e, "status", None):  # (404; GoToSocial behind a proxy also 502)
            log.info("%s: deleted by me while the round asked for it", where)
            return
        if isinstance(e, RateLimited):
            # the server asks to wait: said once by rate_limited (_pace), not lane by
            # lane — told by what it is, here; Core.emit's look at the words is only the
            # net under whoever else says an error
            log.info("rate limited at %s: %s", where, str(e)[:200])
            return
        self.store.note_damage(e)
        self.emit("error", f"{where}: {e}")

    def _went_offline(self, e):
        """Said once an outage: the first round that couldn't reach the server; the
        status line says "no answer since…" meanwhile (common/sidebar.poll_words)."""
        self._poll_failures += 1
        self._last_poll_error = f"{time.strftime('%H:%M')} {e.__class__.__name__}"
        if self._offline_since:
            log.info("poll: still out of reach (%s), next in %.0f s",
                     neterr.kind(e) or "down", self.backoff())
            return
        self._offline_since = time.time()
        host = getattr(self.api, "host", "") or "?"
        log.warning("poll: %s out of reach (%s) — the rounds wait, longer each time",
                    host, neterr.kind(e) or "down")
        self.emit("error", _("poll_offline", why=neterr.words(e, host)))

    def _back_online(self):
        since = self._offline_since
        if since:
            self._offline_since = None
            log.info("poll: the server answers again (out of reach %.0f s)", time.time() - since)

    def backoff(self):
        """Seconds to wait before the next round after rounds failed in a row (the server
        down, no network): the interval doubled each time — 90 s, 3, 6, 12 min — up to
        BACKOFF_MAX; 0 when the last round went through."""
        n = self._fails_in_row
        if n < 2:
            return 0
        base = float(self.cfg["poll"]["interval_seconds"])
        return min(self.BACKOFF_MAX, base * 2 ** min(n - 1, 10))

    RESERVE = 20  # requests kept for what I do by hand (a like, a reply), besides a round

    RESET_MARGIN = 5  # seconds after the server's window ends before asking again

    def _pace(self):
        """Seconds to keep quiet before the next round: the server's rate limit (its
        X-RateLimit headers) nearly spent — fewer left than two rounds and RESERVE — or
        spent. 0: go on as usual. Says so once a window (event rate_limited)."""
        budget = getattr(self.api, "budget", None)
        if budget is None:
            return 0
        # the dearest of the last rounds: a round cut short by a 429 cost 1 and let a
        # whole one start with 9 left (the night of 22.10: 429 again three minutes on)
        per_round = max(self._round_costs or [0])
        if not (budget.spent() or budget.low(2 * per_round + self.RESERVE)):
            return 0
        # the server's window ends a little after its X-RateLimit-Reset says: it still
        # answered 429 right at it
        wait = max(0.0, budget.reset - time.time() + self.RESET_MARGIN)
        if wait and self._quiet_said != budget.reset:
            self._quiet_said = budget.reset
            log.info("rate limit: %d of %d left, a round takes %d — quiet for %.0f s",
                     budget.remaining, budget.limit, per_round, wait)
            self.emit("rate_limited", {"until": budget.reset, "left": budget.remaining,
                                       "limit": budget.limit})
        return min(wait, 15 * 60)  # a clock gone wrong never stops polling for good

    def poll_once(self):
        """One round: catch every source up, check subscriptions, lists, activity,
        follow requests; then tell the frontend. Logged with its timing."""
        if not self.api:
            return
        before = getattr(self.api, "requests", 0)
        t = time.monotonic()
        self._steps = {}
        self._step_at = t
        self._round_thread = threading.current_thread()  # whose steps are the round's
        self._polling = True
        self.emit("poll_state", True)  # "updating the lanes…" where the window shows it
        try:
            got = self._poll_once()
            self._last_poll_ok = time.time()
            self._fails_in_row = 0
            if self._poll_count == 0:  # the first round came through: once at start
                self._filtered_waiting()
            return got
        except RateLimited:  # the server asks to wait: not a failure of the network
            raise
        except Exception:
            self._fails_in_row = self._fails_in_row + 1
            raise
        finally:
            self._polling = False
            self._round_at = None
            self._starting = False  # the first round is over, however it went
            self.emit("poll_state", False)
            took = time.monotonic() - t
            self._round_requests = getattr(self.api, "requests", 0) - before
            costs = self._round_costs
            if costs is None:
                costs = self._round_costs = []
            costs.append(self._round_requests)
            del costs[:-6]  # the last six rounds
            self._poll_count += 1
            self._last_poll_s = round(took, 2)
            self._poll_max_s = max(self._poll_max_s, took)
            slow = float(self.cfg.get("debug", {}).get("slow_request_seconds", 5) or 5)
            # a slow poll says where the time went: which source, the store, markers…
            steps = ", ".join(f"{k} {v:.2f}" for k, v in
                              sorted(self._steps.items(), key=lambda kv: -kv[1])[:6]
                              if v >= 0.05)
            level = logging.WARNING if took > 60 else logging.INFO if took > slow \
                else logging.DEBUG
            log.log(level, "poll #%d took %.2f s%s", self._poll_count, took,
                    f" ({steps})" if steps and took > slow else "")
            if self._poll_count == 1:  # the window said "getting the lanes…": done now
                self.emit("first_poll_done", None)

    def _filtered_waiting(self):
        """notify.filtered = "remind": once, after the first round that came through,
        whether the server holds someone's notifications back — an event every interface
        says in its own line (Qt alone asked, on a timer of its own: 21.11). Asked here,
        in the round: one request, none when offline."""
        if (self.cfg.get("notify") or {}).get("filtered", "remind") != "remind":
            return
        try:
            if not self.supports("notification_policy"):
                return
            # asked as is: a 404 here (an older server) marks nothing unsupported — the
            # place asks for itself when opened
            policy = self.api.notification_policy() or {}
            n = (policy.get("summary") or {}).get("pending_requests_count")
            if n is None:
                n = len(self.api.notification_requests() or ())
        except Exception as e:  # noqa: BLE001 — a reminder is never worth an error
            log.debug("filtered at start: %s", e)
            return
        if n:
            self.emit("filtered_waiting", int(n))

    def poll_state(self):
        """Is a round going on, when did the last one come through, how many failed in
        a row since: what the window says of the lanes' freshness (common/sidebar.py
        poll_words) — so an empty lane reads as "nothing new", not "is it broken?"."""
        ok = self._last_poll_ok
        busy = self._polling or self._starting
        out: dict = {"busy": bool(busy), "ok_at": ok, "failing": int(self._fails_in_row or 0)}
        at = self._round_at
        if busy and at:  # how far the round is: the source asked now, of how many
            out["at"] = {"done": at[0], "of": at[1], "source": at[2]}
        return out

    # lanes looked through for late posts (sources.late_arrivals): Home and those read
    # through like it — lists, tags (by name: "list:<id>", "tags:<spec>")
    LATE_SOURCES = ("list:", "tags:")

    def _late_due(self, name):
        """Is it time to look `name` through for posts that came late (feed.late_minutes)?"""
        every = float(self.cfg["feed"].get("late_minutes", 10) or 0) * 60
        if every <= 0 or not (name == "home" or name.startswith(self.LATE_SOURCES)):
            return False
        done = self._late_checked
        now = time.monotonic()
        if name not in done:  # not in this run: the last one's time counts (LATE_KEPT)
            ago = time.time() - float((self.store.kv_get(self.LATE_KEPT) or {}).get(name, 0))
            if 0 <= ago < every:  # (a clock set back since: looked through)
                done[name] = now - ago
        if now - done.get(name, now - every - 1) < every:
            return False
        done[name] = now
        return True

    # {source: when it was last looked through for late posts} (unix time), over restarts:
    # a phone's app is started many times a day, and each start fetched Home's last twelve
    # hours again before it showed what was new
    LATE_KEPT = "late_checked"
    LATE_FOUND = "late_found"  # {source: item ids} found so and not yet sorted into lanes

    TOLD_LATE_S = 60  # behind by less: put by its time, not at the end as "came late"

    def _look_for_told(self, late):
        """Home looked through as far back as the posts the stream told of and the round
        didn't bring (_told_behind): a page, as a rule. feed.late_minutes = 0: never."""
        since = self._told_behind()
        if since is not None and float(self.cfg["feed"].get("late_minutes", 10) or 0) > 0:
            self._look_for_late("home", late, since)

    def _look_for_late(self, name, late=None, since=None):
        """`name` looked through for posts that came late → their item ids, stored. late:
        the list they are put into, page by page (sources.catch_up's `new`). since: only
        so far back (_look_for_told) — the whole look stays due when it was."""
        fc = self.cfg["feed"]
        late = [] if late is None else late
        at_end = bool(fc.get("late_at_end", True)) and \
            (since is None or since < _iso_ago(self.TOLD_LATE_S))
        try:
            sources.late_arrivals(
                self.store, self.sources[name], fc["page_size"],
                since or _iso_ago(float(fc.get("late_hours", 12)) * 3600),
                max_pages=10 if since is None else 2, at_end=at_end, new=late)
        finally:  # a look cut short too:
            if late:  # stored, and by no lane of rules known yet: sorted there by this round
                # or the next — or by the next run, the program closed in between
                found = self.store.kv_get(self.LATE_FOUND) or {}
                self.store.kv_set(self.LATE_FOUND,
                                  {**found, name: _join(late, found.get(name))})
        if since is None:
            now = time.time()  # done whole: a look cut short is no look, the next start's again
            kept = self.store.kv_get(self.LATE_KEPT) or {}
            self.store.kv_set(self.LATE_KEPT, {
                **{k: at for k, at in kept.items() if now - at < 86400}, name: now})
        if late:
            log.info("%s: %d came late (numbered back among the fetched)", name, len(late))
        return late

    def _after_round(self):
        """What the loop's first round put off (_late_later): the lanes are on screen by
        now, "updating the lanes…" is gone. My lists asked of the server (the round went by
        those kept from the last run), and whom I muted, had that failed beside the posts;
        the look for late posts, the store tidied up. What brings news is told by the next
        round, asked for at once."""
        names, self._late_later = self._late_later, None
        if names is None:
            return
        every = self.cfg["lists"]["refresh_minutes"] * 60
        if _due(self._silence_checked, every):
            self._put_off("silence", self._refresh_silence)
        if self.cfg["lists"]["enabled"] and _due(self._lists_checked, every):
            had = self._lists_version
            self._put_off("lists", self._refresh_lists)
            if self._lists_version != had:  # a list made elsewhere: its posts
                self.poll_now()
        for name in names:
            if not self._put_off(name, lambda name=name: self._late_put_off(name)):
                self._late_checked.pop(name, None)  # not looked through: due still
        if self._gc_due():
            self._put_off("gc", self.collect_garbage)

    def _put_off(self, what, job):
        """One of _after_round's jobs → was it done. The program put away or closing: not;
        a later round does it, for it is due still."""
        if self._stop.is_set() or self._paused:
            return False
        try:
            with self._poll_lock:
                job()
            return True
        except Exception as e:  # noqa: BLE001 — the rounds say what's wrong, not this
            log.info("after the first round: %s: %s", what, e)
            return False

    def _late_put_off(self, name):
        if name not in self.sources:  # its lane gone meanwhile
            return
        waiting = self._unrouted = self._unrouted or {}
        late = []
        try:
            self._look_for_late(name, late)
        finally:
            if late:
                waiting[name] = _join(late, waiting.get(name))
                self.poll_now()

    GC_KEPT = "gc_at"  # when the store was last tidied up (unix time), over restarts

    def _gc_due(self):
        """storage.gc_hours, by the clock of all runs: a phone's app, made anew every
        twenty minutes for a round in the background, tidied up in every one of them (4–15 s
        each), and at every start before it said the lanes were in."""
        every = max(1, self.cfg["storage"]["gc_hours"]) * 3600
        if self._gc_done is not None:
            return _due(self._gc_done, every)
        ago = time.time() - float(self.store.kv_get(self.GC_KEPT) or 0)
        return not 0 <= ago < every

    ASK_AT_ONCE = 4  # requests side by side: the server is somebody's small machine

    @contextlib.contextmanager
    def _asking_ahead(self):
        """A round's requests made side by side (_ask_ahead), dropped with its end."""
        self._ahead, self._silence_ahead = {}, None
        try:
            yield
        finally:
            for _cursor, page in self._ahead.values():  # a round cut short: not needed
                page.cancel()
            self._ahead, self._silence_ahead = None, None

    def _ask_ahead(self, names, page_size, silence=False):
        """The first page of each source asked side by side (_ahead): one after another,
        a dozen lanes were a dozen waits for the server. Only the asking: what came is
        stored in the round's own thread, source by source, as ever. silence: whom I muted
        asked beside them (_silence_ahead) — known before the round tells of anything."""
        asks = {}
        for name in names:
            source = self.sources.get(name)
            cursor = self.store.newest_item(name) if source is not None else None
            if cursor is not None and source.ahead:  # (nothing stored: catch_up's own way)
                asks[name] = (cursor, source)
        if len(asks) < 2 and not silence:
            return
        pool = ThreadPoolExecutor(self.ASK_AT_ONCE, thread_name_prefix="fedtail-ask")
        if silence:
            self._silence_ahead = pool.submit(self._ask_silence)
        self._ahead = {name: (cursor, pool.submit(source.fetch, limit=page_size, min_id=cursor))
                       for name, (cursor, source) in asks.items()}
        pool.shutdown(wait=False)

    def _step(self, name):
        """Poll timing: the time since the last step goes to name (summed). The round's
        own thread only: _warm_lanes after a read mark (another thread) stepped too, and
        took the round's slow request for itself ("warm lanes 21.77 s", 31.10)."""
        if threading.current_thread() is not self._round_thread:
            return
        now = time.monotonic()
        steps = self._steps
        if steps is not None:
            since = self._step_at if self._step_at is not None else now
            steps[name] = steps.get(name, 0.0) + now - since
        self._step_at = now

    def _fill_browse(self, name):
        """lanes.browse_fill_pages: an open browse lane (Federated, Local) the languages
        filter left short of a page — a relay pours in, nearly all of it in other
        languages, and the lane showed one post of two hundred (30.10) — asks pages
        older till it has one, at most so many pages while it stays open; what they
        brought is kept beyond browse_keep. → the posts kept so, for the prune."""
        pages = int(self.cfg["lanes"].get("browse_fill_pages", 5))
        extra, asked = self._browse_extra.get(name, (0, 0))
        page = self.cfg["feed"]["page_size"]
        here = [x.name for x in self.lanes if x.source == name]
        while asked < pages:
            # the languages filter or the funnel ("only video") left it short
            short = [n for n in here if len(self.lane_entries(n)) < page
                     and (self.language_hidden(n) or self._funnel(n))]
            if not short:
                break
            got = sources.fetch_older(self.store, self.sources[name], page)
            asked += 1
            extra += len(got)
            if not got:  # the server has nothing older: no more asking
                asked = pages
        self._browse_extra[name] = (extra, asked)
        return extra

    def _poll_once(self):
        with self._poll_lock, self._asking_ahead():
            first_run = not self.store.kv_get("initialized", False)
            fc = self.cfg["feed"]
            # what a round cut short (out of reach, the token refused) had stored but not
            # yet sorted into lanes nor told: this one takes it up — stored, a source's
            # catch_up never brings it again (a free lane missed it for good, 21.11)
            new_by_source = {k: list(v) for k, v in (self._unrouted or {}).items()
                             if k in self.sources or k == "subs"}
            if self._poll_count == 0:  # …and what the last run found late, cut off before it
                for k, ids in (self.store.kv_get(self.LATE_FOUND) or {}).items():
                    if k in self.sources:
                        new_by_source[k] = _join(ids, new_by_source.get(k))
            self._unrouted = new_by_source
            browse_changed = set()  # browse sources that turned empty or stopped being so
            every = self.cfg["lists"]["refresh_minutes"] * 60
            self._step("start")
            self.retry_caps()  # the server's limits, when the connection missed them
            later = self._late_later is not None  # the start: the lanes first (_after_round)
            if _due(self._silence_checked, every) and not (later and self._silence_kept):
                try:
                    self._refresh_silence()
                except Exception as e:  # an old server without mutes/blocks: never mind
                    if self._cut_off(e):
                        raise Offline(str(e)) from e
                    self._silence_checked = time.monotonic()
                    log.warning("silence: %s", e)
            ann = int(self.cfg["poll"].get("announcements_minutes", 30)) * 60
            # 0: once, at the start (the example config's word), never again
            if self.cfg["ui"]["announcements"] != "off" and \
                    (_due(self._announced_at, ann) if ann else self._announced_at is None):
                self._announced_at = time.monotonic()
                try:
                    self._check_announcements()
                except Exception as e:  # noqa: BLE001 — a banner is never worth a round
                    log.debug("announcements: %s", e)
            if self.cfg["lists"]["enabled"] and _due(self._lists_checked, every) and \
                    not (later and self._lists_kept):
                try:
                    self._refresh_lists()
                except Exception as e:  # noqa: BLE001 — try again next round, not every poll
                    self._lists_checked = time.monotonic()
                    self._round_error("lists", e)
            # not in the first rounds (a start asks enough); the time kept in the store,
            # so short sessions still get to it
            if self.cfg["feed"].get("forget_unfollowed", True) and self._poll_count >= 2 \
                    and time.time() - float(self.store.kv_get("home_followed_at", 0) or 0) \
                    > self.UNFOLLOW_CHECK_S:
                self.store.kv_set("home_followed_at", time.time())
                try:
                    self._forget_unfollowed_elsewhere()
                except Exception as e:  # noqa: BLE001 — next time; never the round
                    log.info("unfollowed elsewhere: %s", e)
            self._step("silence+lists")
            if self.private_lanes():
                self.sync_conversations()  # read here = read on the server (social.py)
                self._step("conversations")
            # followed threads: for their lane, and for Home's "threads with news"
            if self._follows_threads() or self._needs_threads():
                try:
                    sc = self.cfg["subs"]
                    with _taking(new_by_source, "subs") as got:
                        subs.check(self.store, self.api, self.me["id"],
                                   sc["interval_minutes"], sc["active_days"],
                                   sc["max_threads"], new=got)
                # a source's failure is said and the round goes on (_round_error)
                except Exception as e:  # noqa: BLE001
                    self._round_error("subs", e)
                self._step("subs")
            if self._opened_threads:  # feed.thread_recheck_minutes: open threads grow
                self.recheck_threads()
            try:  # feed.counts_minutes: the posts on screen, their numbers asked again
                self.refresh_counts()
            except Exception as e:  # noqa: BLE001 — the next round
                log.debug("counts: %s", e)
            self._step("counts")
            lazy = {lane.source for lane in self.lanes if lane.lazy}
            # a lane read through needs its sources caught up, even Local's
            lazy -= {lane.source for lane in self.lanes if not lane.lazy} | \
                {f for lane in self.lanes if lane.feeds and not lane.lazy for f in lane.feeds}
            open_names = [n for n in {self._active_lane, *self._active_lanes}
                          if n in self.lane_by_name]
            open_sources = {self.lane_by_name[n].source for n in open_names} | \
                {f for n in open_names for f in self.lane_by_name[n].feeds}
            # people.watch_replies: their posts asked each round, each one's thread followed
            watched = sorted(self.reply_watched()) if self.cfg["feed"].get(
                "watch_replies") and self._follows_threads() else []
            watch_sources = [f"account:{a}/posts" for a in watched]
            needed = list(dict.fromkeys(lanes.sources_needed(self.lanes) +
                                        self._waiting_sources() + watch_sources))
            self._ask_ahead([n for n in needed if n not in lazy], fc["page_size"],
                            silence=later and _due(self._silence_checked, every))
            for i, name in enumerate(needed):
                self._round_at = (i, len(needed), name)  # poll_state's "at": how far
                if name not in self.sources and self.api is not None:
                    # a stream named by a lane's rule (account:, link:, quotes:, remote:)
                    src = sources.prefixed_source(self.api, name, remote=self.wider.remote_lane,
                                                  rss=self.wider.rss_feed)
                    if src is not None:
                        self.sources[name] = src
                if name not in self.sources:
                    continue
                if name in lazy:  # browse lanes: only while open, newest page only
                    if name not in open_sources:
                        self._browse_extra.pop(name, None)  # closed: back to browse_keep
                        continue
                    # an opening this round's fetch began after: it answers that one
                    opened = self._browse_opened.get(name, 0)
                    try:
                        keep = int(self.cfg["lanes"].get("browse_keep", 200))
                        with _taking(new_by_source, name) as got:
                            sources.refresh_top(self.store, self.sources[name],
                                                fc["page_size"], keep, new=got)
                        # opened again after a while: what is stored lies days back past a
                        # hole and read as if it went on into today (29.11: Federated, a
                        # post of the 19th right above the 29th's) — it goes. Only as the
                        # lane opens: one being read keeps what it shows.
                        hole = getattr(self.sources[name], "hole_below", None)
                        if hole and name in self._browse_waiting and \
                                self.cfg["lanes"].get("browse_hole", "drop") == "drop":
                            gone = self.store.drop_older(name, hole)
                            log.info("browse %s: a hole at the top, %d older posts dropped",
                                     name, gone)
                        # the newest `keep`, and what "Older" brought into an open lane
                        shown = max((self._limits.get(x.name, 0) for x in self.lanes
                                     if x.source == name), default=0)
                        extra = self._fill_browse(name)
                        self.store.prune(name, max(keep, shown - fc["render_limit"] + keep)
                                         + extra)
                        # the server answered, and with nothing: its live feeds are off
                        # (mastodon.social and others do that) — the lane says so
                        empty = getattr(self.sources[name], "last_count", 1) == 0
                        if empty != (name in self.browse_empty):
                            (self.browse_empty.add if empty else self.browse_empty.discard)(name)
                            browse_changed.add(name)  # its lane says so (see below)
                    # a source's failure is said and the round goes on (_round_error)
                    except Exception as e:  # noqa: BLE001
                        self._round_error(name, e)
                    # answered (or failed): drawn anew — unless the lane was opened again
                    # while this round fetched: what it got may be older than that
                    # opening, and the next round (poll_now) answers it, dropping what
                    # lies past a hole (29.11: a round begun before the reopening took
                    # the "loading…" off, and the lane opened on the stale posts)
                    if name in self._browse_waiting and \
                            self._browse_opened.get(name, 0) == opened:
                        self._browse_waiting.discard(name)
                        browse_changed.add(name)
                    continue
                try:
                    with _taking(new_by_source, name) as got:
                        sources.catch_up(
                            self.store, self.sources[name], fc["page_size"],
                            fc["catch_up_limit"], ahead=(self._ahead or {}).get(name),
                            new=got)
                    if not first_run and self._late_due(name):
                        if self._late_later is not None:
                            self._late_later.append(name)
                        else:
                            with _taking(new_by_source, name) as got:
                                self._look_for_late(name, got)
                    if name == "home" and not first_run and self._late_later is None:
                        with _taking(new_by_source, name) as got:
                            self._look_for_told(got)
                    self._step(name)
                    self.store.prune(name, self.keep_per_lane())
                    self._step("prune")
                except ApiError as e:
                    # the token refused — only when "who am I?" says so again and again
                    # (Core.token_refused): one 401 / 403 was a server coming up, or a
                    # lane of its own refused
                    if e.status in (401, 403) and self.token_refused():
                        self.emit("auth_failed", str(e))
                        for n in self._late_later or ():  # nothing to ask with (_after_round)
                            self._late_checked.pop(n, None)
                        self._late_later = None
                        return
                    self._round_error(name, e)
                except Exception as e:  # noqa: BLE001 — network down etc.
                    self._round_error(name, e)

            if self._silence_ahead is not None:  # before anyone is told of anything
                try:
                    if not self._apply_silence(self._silence_ahead.result()):
                        self._refresh_silence()
                except Exception as e:  # noqa: BLE001 — by those kept; asked after the round
                    log.info("silence at the start: %s", e)
                self._step("silence+lists")
            since = self.store.kv_get("people.reply_watch_since", {}) or {}
            for acc, name in zip(watched, watch_sources, strict=True):  # their new posts: followed
                if new_by_source.get(name):
                    self._watch_threads([self.store.get_status(i) or {}
                                         for i in new_by_source[name]], since.get(acc, ""))
            self._step("sources")
            # other servers' public lanes and tags (lanes.federated_extra, tags_extra)
            fed_open = "federated" in open_sources
            if self.wider.due(fed_open):
                self.bg.submit(self.wider.run, fed_open)
            if self._carry_my_direct():  # read already: no news, no sound
                self.emit("lanes_updated", {n: [] for n in self.private_lanes()})
            self._step("my direct")
            # filled in place: a round cut short leaves them to the next, as _unrouted
            new_requests, new_activity = self._untold = self._untold or ([], [])
            if self._wants_event("follow_request"):
                try:
                    self.follow_requests = self.api.follow_requests() or []
                    self.note_requests(self.follow_requests)
                    ids = {a["id"] for a in self.follow_requests}
                    # (one answered since the cut round is no news)
                    new_requests[:] = [a for a in new_requests if a["id"] in ids]
                    fresh = [] if self._known_requests is None else \
                        [a for a in self.follow_requests if a["id"] not in self._known_requests]
                    new_requests += fresh
                    changed = ids != self._known_requests
                    self._known_requests = ids
                    if changed:  # not every poll: the tab would be rebuilt for nothing
                        self._warm_lanes()  # the window counts every lane on this too
                        self.emit("requests_updated", self.follow_requests)
                        self.emit("activity_updated", len(fresh))
                        events_in = {c.name: [] for c in self._event_lanes()
                                     if c.wants_event("follow_request")}
                        if events_in:
                            self.emit("lanes_updated", events_in)
                except Exception as e:  # noqa: BLE001 — said and the round goes on (_round_error)
                    self._round_error("requests", e)

            if new_activity:  # (one dismissed since the cut round is no news)
                still = self.store.activity_there([n["id"] for n in new_activity])
                new_activity[:] = [n for n in new_activity if n["id"] in still]
            if self._event_lanes():
                events: list = []
                try:
                    try:
                        self._poll_activity(events)
                    finally:  # those stored before a failure are news too
                        new_activity += events
                        if any(n.get("type") == "follow" for n in events) and \
                                self.rules_ask(self.FOLLOWER_WORDS):
                            self._rules_know(self.FOLLOWER_WORDS)
                        if events:
                            self._warm_lanes()  # the window counts every lane on this event
                            self.emit("activity_updated", len(events))
                            events_in = {c.name: [] for c in self._event_lanes()}
                            if events_in:  # lanes showing likes, follows…: they look again
                                self.emit("lanes_updated", events_in)
                except Exception as e:  # noqa: BLE001 — said and the round goes on (_round_error)
                    self._round_error("activity", e)

            if self.derived.due():  # a snapshot of my followers, in the background
                self.bg.submit(self.derived.run)
            if self.follow_marks_due():  # bells, hidden boosts: a rule asks for them
                self.ask_follow_marks()
            if self.derived.likes_due():  # who liked my recent posts (activity.unlikes)
                self.bg.submit(self.derived.run_likes)
            if self.updates_due():  # a newer fedtail out? (updates.check, once a day)
                self.bg.submit(self.check_updates)
            if self.backup_due():  # the lists copied into a folder (backup.days)
                self.bg.submit(self.backup_run)
            self._step("requests+activity")
            self._warm_lanes()  # before the window hears: it finds them made
            new_statuses = self._new_statuses(new_by_source)
            self._ask_prefetch(new_statuses)
            try:  # ui.origin_mark: what the authors' servers run (software.py)
                self.ask_origins(new_statuses)
            except Exception as e:  # noqa: BLE001 — never worth a round
                log.debug("origins: %s", e)
            try:  # feed.inline_images: pictures where the author put them (inline.py)
                self.ask_inline(new_statuses)
            except Exception as e:  # noqa: BLE001 — never worth a round
                log.debug("inline: %s", e)
            mine = [st["id"] for st in new_statuses if st["account"]["id"] == self.me["id"]]
            if first_run and fc["first_run_mark_read"] and \
                    not self.store.kv_get(store_repair.UNREAD_KEPT):  # (new, but the marks came)
                # what another client (fedtail on another machine, the server's web) has
                # left unread stays unread: everything read was this machine's first start
                # telling the server "all read" with its next marker (22.10: a new Windows
                # install moved the Linux one's place by fifty posts)
                keep = self._unread_by_marker(new_statuses)
                self.store.mark_read([st["id"] for st in new_statuses if st["id"] not in keep])
            elif mine:
                self.store.mark_read(mine)
            # a post I replied to (from any client) counts as read
            answered = [raw.reply_to(st) for st in new_statuses
                        if st["account"]["id"] == self.me["id"] and raw.reply_to(st)]
            if answered and not first_run and self.cfg["read"].get("replied_is_read", True):
                self.mark_read(answered)
            if first_run:
                self.store.kv_set("initialized", True)
            else:
                self._auto_subscribe([st for st in new_statuses
                                      if st["account"]["id"] == self.me["id"]])

            self._step("read marks")
            # rules that ask about the parent (a reply to my post or to a comment, whose
            # reply it is) sort a reply only once its parent is known: fetched first
            # (feeds.md §8, "atoms known late"), a few at most — the rest come after
            # (and "state" — "subscribed" is known up a reply's parents)
            replies = [st for st in new_statuses if raw.reply_to(real(st))]
            if self._parents_first():  # whole: shown with their parents (feed.parents_first)
                self._fetch_parents(replies, tell=False, budget=self.PARENTS_WAIT)
            elif any(c.routed and {"parent", "me", "state"} & set(c.needs)
                     for c in self.customs):
                self._fetch_parents(replies[:PARENTS_FIRST], tell=False)
            new_by_source.update(self._route_custom(new_by_source))
            self._show_important()  # after routing: Unsorted may have got its first
            per_lane = self._split_by_lane(new_by_source)
            if not first_run:
                self._note_fresh(per_lane, new_requests, new_activity)
            if any(per_lane.values()):
                self.emit("lanes_updated", per_lane)
            if browse_changed:  # an empty answer brings no news, but the lane must say why
                self.emit("lanes_updated", {lane.name: [] for lane in self.lanes
                                            if lane.source in browse_changed})
            if new_statuses and not first_run:
                pairs = [(real(st)["id"], raw.reply_to(real(st)))
                         for st in new_statuses]
                self.emit("arrived", pairs)
                self._answers_in_open_threads(pairs)
            self._step("lanes")
            if not first_run:
                self._notify(per_lane, new_requests, new_activity)
                self._step("notify")
            # sorted and told: nothing left for the next (before what may still fail)
            self._unrouted = self._untold = None
            if not first_run:
                self._sync_markers()
                self._step("markers")
            if self.store.kv_get(self.LATE_FOUND):
                self.store.kv_set(self.LATE_FOUND, {})
            self._fetch_parents(new_statuses)
            self._step("parents")
            if not later and self._gc_due():
                self.collect_garbage()
                self._step("gc")
            self._round_new = len(new_statuses) + len(new_activity) + len(new_requests)
            got = {k: len(v) for k, v in new_by_source.items() if v}
            if got or new_activity or new_requests:
                log.info("new: %s%s%s", got or "-",
                         f" activity+{len(new_activity)}" if new_activity else "",
                         f" requests+{len(new_requests)}" if new_requests else "")
