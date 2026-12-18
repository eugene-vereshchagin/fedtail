"""Dislikes: Friendica's (and Hubzilla's) thumbs down, one decision for every interface.

Whether a post may be disliked is decided here, not in each interface: my own account must
be on Friendica or GtS++ (only their client APIs have the routes; GtS++ serves Friendica's),
or a Nostr account (a reaction "-", NIP-25, on a Nostr post), and the post must come from
software that has dislikes at all — a dislike of a Mastodon
post goes nowhere (ActivityPub has no such activity there)."""

import logging

from .model import real
from .proto import Error as ApiError
from .proto import raw
from .social import NotSupported
from .state import CoreState

log = logging.getLogger("fedtail.core.app")

# the software whose posts have dislikes (what a Friendica server delivers one to; GtS++
# takes them too, DECISIONS 1606 there)
DISLIKING = frozenset({"friendica", "hubzilla", "gtspp"})
# the software of my own server whose client API can dislike
DISLIKERS = frozenset({"friendica", "gtspp"})
# a Nostr account dislikes Nostr posts only (a reaction "-", NIP-25), as they do the rest
NOSTR = "nostr"


def can_dislike(caps, origin, cfg=None):
    """May I dislike a post of a server running `origin` (one lower-case word; "" —
    not known)? caps: my server's Capabilities; cfg — mine, its servers.dislike_button
    (off: 👎 nowhere)."""
    if cfg is not None and not (cfg.get("servers") or {}).get("dislike_button", True):
        return False
    mine, theirs = (caps.software or "").lower(), (origin or "").lower()
    if mine == NOSTR:
        return bool(caps.has("dislike") and theirs == NOSTR)
    return bool(caps.has("dislike") and mine in DISLIKERS and theirs in DISLIKING)


class DislikeMixin(CoreState):
    """A part of Core (core/app.py): see the module's words."""

    def can_dislike(self, status):
        """The same for a stored post: its origin from what Friendica said of it, or what
        is known of its author's server."""
        s = real(status)
        origin = raw.platform(s) or self.origin_word(raw.author_host(s)) or ""
        return can_dislike(self.caps, origin, self.cfg)

    def dislike(self, status):
        """Dislike a post. Future: the post as it is now; not supported here (not
        Friendica) → NotSupported."""
        return self._set_dislike(status, True)

    def undislike(self, status):
        """Take the dislike back."""
        return self._set_dislike(status, False)

    def _set_dislike(self, status, on):
        s = real(status)
        self._on_server(s)

        def job():
            if not self.caps.has("dislike") or not hasattr(self.api, "dislike"):
                raise NotSupported("dislike")
            self._update(raw.with_disliked(s, on))  # at once; the server's answer follows
            try:
                got = self._act_on(s, lambda sid: self._api("dislike", self.api.dislike, sid, on))
            except (ApiError, NotSupported):
                self._update(s)  # it didn't happen: the post as it was
                raise
            if not isinstance(got, dict):
                got = s
            # my mark is what I just did; the count moves by one unless the server's has
            mark = raw.with_disliked(got, on)
            was, now = raw.dislikes(s), raw.dislikes(got)
            if on and now <= was:
                mark = raw.with_disliked(got, on, was + 1)
            elif not on and now >= was:
                mark = raw.with_disliked(got, on, max(0, was - 1))
            return self._update(mark)
        return self.submit(job)
