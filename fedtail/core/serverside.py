"""What my server does beyond Mastodon's API, for my account (GtS++, protocols/gtspp): my
answer to an event, where a post of mine went (its delivery report), a thread followed on
the server itself, friend requests. One decision for every interface: whether each is
offered is a capability (Capabilities.has) — said by the server or learned from its first
"no such thing here" — and a server without it says NotSupported."""

import logging

from .model import real
from .proto import Error as ApiError
from .proto import raw
from .social import NotSupported
from .state import CoreState

log = logging.getLogger("fedtail.core.app")

# my answers to an event, as the model says them (Post.event) — "none": taken back
EVENT_ANSWERS = ("going", "maybe", "declined", "none")

# a feature of my server → the switch of [servers] that turns it off for me: switched off,
# the core says the server hasn't it (Core.supports), so no interface offers it
SWITCHES = {
    "title": "post_title",
    "circle_visibility": "circles",
    "circles": "circles",
    "thread_follow": "thread_follow",
    "events": "event_answers",
    "delivery_report": "delivery_report",
}


# a feature that is off until the user turns it on: (section, key) of its switch
OFF_UNTIL_ON = {"zaps": ("nostr", "zaps")}  # money sent: nostr.zaps


def zap_sums(cfg):
    """nostr.zap_amounts cleaned: whole positive numbers, six at most."""
    got = (cfg.get("nostr") or {}).get("zap_amounts") or []
    return [x for x in got if type(x) is int and x > 0][:6]


def switched_off(cfg, feature):
    """Has the user turned this feature of the server off ([servers], SWITCHES) — or not
    on, for one that waits for a yes (OFF_UNTIL_ON)?"""
    if feature in OFF_UNTIL_ON:
        section, name = OFF_UNTIL_ON[feature]
        return not (cfg.get(section) or {}).get(name, False)
    key = SWITCHES.get(feature)
    return bool(key) and not (cfg.get("servers") or {}).get(key, True)


class ServerSideMixin(CoreState):
    """A part of Core (core/app.py): see the module's words."""

    def _extra(self, feature, method):
        """The client's method of a server's own feature, or NotSupported."""
        fn = getattr(self.api, method, None)
        if fn is None or not self.supports(feature):
            raise NotSupported(feature)
        return fn

    # ---- zaps (Nostr's NIP-57; sent only with nostr.zaps on) ---------------------------
    def zap_amounts(self, status):
        """The sums offered to zap this post with ([] — none: zaps off, not a Nostr
        post, or my own)."""
        s = real(status)
        if not self.supports("zaps") or raw.platform(s) != "nostr" or \
                (s.get("account") or {}).get("id") == (self.me or {}).get("id"):
            return []
        return zap_sums(self.cfg)

    def zap_account(self, acc_id, sats):
        """Zap a person (not a post): Future → None. Off — NotSupported."""
        def job():
            fn = self._extra("zaps", "zap_account")
            self._api("zaps", fn, acc_id, int(sats))
        return self.submit(job)

    # ---- events -----------------------------------------------------------------------
    def event_answer(self, status, answer):
        """My answer to an event (a post from Mobilizon, Friendica, Hubzilla…): "going",
        "maybe", "declined", "none" (taken back). Future: the post as it is now. A post
        that isn't an event, or a server with answers off, refuses (an error said)."""
        if answer not in EVENT_ANSWERS:
            raise ValueError(f"event answer: {answer!r}")
        s = real(status)
        self._on_server(s)

        def job():
            fn = self._extra("events", "event_answer")
            got = self._act_on(s, lambda sid: self._api("events", fn, sid, answer))
            return self._update(got if isinstance(got, dict) and got.get("id") else s)
        return self.submit(job)

    # ---- a post's delivery ----------------------------------------------------------
    def delivery_report(self, status):
        """Where a post of mine went: future of {servers, delivered, pending, failed,
        skipped, enabled, hosts: [{host, delivered, failed, pending, skipped, error}]}."""
        s = real(status)

        def job():
            fn = self._extra("delivery_report", "delivery_report")
            got = self._api("delivery_report", fn, s["id"]) or {}
            return raw.delivery(got)
        return self.submit(job)

    # ---- a thread followed on the server --------------------------------------------
    def follow_thread_on_server(self, status, on=True):
        """servers.thread_follow: a thread I follow here is followed on my server too (its
        new posts come as notifications, wherever I read them). Quietly nothing where the
        server can't."""
        if not self.supports("thread_follow") or not hasattr(self.api, "follow_thread"):
            return None
        s = real(status)
        if not s.get("id") or str(s["id"]).startswith(("rss:", "event:")):
            return None

        def job():
            try:
                self._act_on(s, lambda sid: self._api("thread_follow", self.api.follow_thread,
                                                      sid, on))
            except (ApiError, NotSupported) as e:
                log.info("thread on the server: %s", e)
        return self.bg.submit(job)

    # ---- friend requests ------------------------------------------------------------
    def friend_requests(self):
        """Friend requests waiting (GtS++, Smithereen's): future of [{id, account,
        message, created_at}]."""
        def job():
            fn = self._extra("friend_requests", "friend_requests")
            return list(self._api("friend_requests", fn) or ())
        return self.submit(job)

    def answer_friend_request(self, rid, accept):
        """Yes (I follow them back) or no to a friend request."""
        return self.submit(self._answer_friend, rid, accept)

    def _answer_friend(self, rid, accept):
        """…in the calling thread (Core._answer_follow says why)."""
        fn = self._extra("friend_requests", "answer_friend_request")
        return self._api("friend_requests", fn, rid, bool(accept))
