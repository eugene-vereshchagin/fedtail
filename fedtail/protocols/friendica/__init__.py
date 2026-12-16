"""Friendica: the Mastodon client API plus what Friendica adds to it.

A thin protocol on top of ``protocols.mastodon``: the same adapter (it reads a status's
``friendica`` object — title, dislikes, the post's origin — next to the Mastodon fields),
the same probe, counters and streamless polling; the client is the Mastodon one with the
three routes of Friendica's own API (``dislike``, ``undislike``, ``disliked_by``) and a
post's title (``friendica[title]``). Circles are Mastodon lists; a post to a circle is a
post whose visibility is the circle's id. The core picks this client once the server says
it is Friendica (docs/en/dev/protocols.md, "Friendica").
"""

from dataclasses import replace

from ..mastodon import api as mastodon_api
from ..mastodon import protocol as mastodon_protocol

PROTO = "friendica"
SOFTWARE = "friendica"


class DislikeRoutes(mastodon_api.Api):
    """Friendica's dislike routes (/api/friendica/statuses/…), on top of a Mastodon client:
    Friendica's own, and GtS++'s, which serves the same three (protocols/gtspp)."""

    def dislike(self, sid, on=True):
        """A dislike on (or off) a post; the post as it is now (or {} when the server
        says no more than that it was done)."""
        seg = mastodon_api.seg
        got = self.post(f"/api/friendica/statuses/{seg(sid)}/{'dislike' if on else 'undislike'}")
        return got if isinstance(got, dict) and got.get("id") else self.status(sid)

    def disliked_by(self, sid, max_id=None):
        """Who disliked a post: (accounts, the next page's cursor)."""
        return self.get_page(f"/api/friendica/statuses/{mastodon_api.seg(sid)}/disliked_by",
                             self._page(80, max_id))


class FriendicaApi(DislikeRoutes):
    """The Mastodon client plus Friendica's dislikes and titles."""

    def lists(self):
        """My circles. Friendica's /api/v1/lists also lists its channels ("channel:foryou",
        "channel:discover"…): timelines, not lists — they have no members (asking them is a
        404 that failed the whole round of lists), so only the numbered circles come; a
        channel is a lane's source of its own (channel:<name>, core/sources.py)."""
        return [x for x in super().lists() if str(x.get("id", "")).isdigit()]

    def post_status(self, *args, title="", circle=None, **kw):
        """As the Mastodon client's, with the post's title (friendica[title]); a circle's
        id goes in place of the visibility."""
        if circle:
            args = (args[0], str(circle), *args[2:]) if len(args) > 1 else args
            if len(args) < 2:
                kw["visibility"] = str(circle)
        if title:
            kw["body_extra"] = dict(kw.get("body_extra") or {}, friendica={"title": title})
        return super().post_status(*args, **kw)


def protocol():
    """This protocol for the core (fedtail.protocols.base.Protocol): the Mastodon one with
    Friendica's client."""
    return replace(mastodon_protocol(), name=PROTO, client=FriendicaApi)
