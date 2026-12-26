"""GtS++: GoToSocial's fork, the Mastodon client API plus what GtS++ adds to it.

A thin protocol on top of ``protocols.mastodon``, as Friendica's is: the same adapter (it
reads what GtS++ puts on a status — the ``friendica`` object, ``location``, the attachments
marked ``gtspp_inline``, ``event_participation``), the same probe, counters and stream; the
client is the Mastodon one with GtS++'s own routes:

* Friendica's dislikes (``/api/friendica/statuses/…``) and a post's title (``title``);
* circles — a post to a circle is ``visibility=circle`` with its ``circle_id``;
* antennas (Fedibird's): they come among my lists, their ids ``antenna:<id>`` — a lane
  each, people put in and taken out as a list's (the antenna's ``account_ids``);
* an answer to an event (going, maybe, not going, none), a post's delivery report, a
  thread followed on the server (its new posts come as notifications), friend requests.

The bubble timeline and bookmark folders are Akkoma's and Pleroma's API as well: they are
in the Mastodon client. What the admin has on, the server says in ``gtspp_capabilities``
(Capabilities.extensions); what it doesn't say (circles, antennas…) is learned from a 404.
The core picks this client once the server says it is GtS++ (docs/en/dev/protocols.md,
"GtS++")."""

from dataclasses import replace
from datetime import UTC, datetime

from ..friendica import DislikeRoutes
from ..mastodon import api as mastodon_api
from ..mastodon import protocol as mastodon_protocol
from ..mastodon import raw

PROTO = "gtspp"
SOFTWARE = "gtspp"
ANTENNA = raw.ANTENNA  # ours: an antenna among the lists, by its id
CIRCLE = "circle:"  # ours: a circle where a list's id is asked (its people, its name)
ANTENNA_MARK = "📡 "  # ours: its title among the lists
NO_SUCH = (403, 404, 405, 410, 422, 501)
# an answer to an event → its route (and "maybe" its flag)
EVENT_ROUTES = {"going": ("join", False), "maybe": ("join", True),
                "declined": ("decline", False), "none": ("leave", False)}


def antenna_id(list_id):
    """The antenna's own id when this list id names one, else None."""
    s = str(list_id or "")
    return s[len(ANTENNA):] if s.startswith(ANTENNA) else None


def circle_id(list_id):
    """The circle's own id when this list id names one ("circle:<id>"), else None."""
    s = str(list_id or "")
    return s[len(CIRCLE):] if s.startswith(CIRCLE) else None


def _utc(unix):
    return datetime.fromtimestamp(unix, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def event_body(event):
    """core.writing.event_times()'s event as GtS++ takes it (gtspp_event). A day's event:
    its dates by UTC, the last day to its end, so that no reader's clock moves them. It
    has no field for a place (the lab, 26.12): that is in the text."""
    start, end = event["start"], event.get("end")
    if event.get("all_day"):
        return {"start_time": f"{start}T00:00:00Z", "end_time": f"{end or start}T23:59:00Z",
                "all_day": True}
    out = {"start_time": _utc(start)}
    if end is not None:
        out["end_time"] = _utc(end)
    return out


class GtsppApi(DislikeRoutes):
    """The Mastodon client plus GtS++'s routes."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.no_antennas = False  # the server said it has none (404): not asked again

    # ---- writing: a title, a circle --------------------------------------------------
    def post_status(self, *args, title="", circle=None, event=None, **kw):
        """As the Mastodon client's, with the post's title (an Article: `title`) and a
        circle to send it to (`visibility=circle`, `circle_id`); event: the post is an
        event of mine (core.writing.event_times)."""
        extra = dict(kw.get("body_extra") or {})
        if title:
            extra["title"] = title
        if event:
            extra["gtspp_event"] = event_body(event)
        if circle:
            extra.update(visibility="circle", circle_id=str(circle))
        if extra:
            kw["body_extra"] = extra
        return super().post_status(*args, **kw)

    def circles(self):
        """My circles: [{id, title}]."""
        return self.get("/api/v1/circles") or []

    def create_circle(self, title):
        """→ {id: "circle:<id>", title}: its people are put in as a list's."""
        got = self.post("/api/v1/circles", data={"title": title}) or {}
        return dict(got, id=CIRCLE + str(got["id"]))

    def create_antenna(self, title, words=()):
        """→ {id: "antenna:<id>", title}: catches posts with any of these words, and of
        the people put into it."""
        data = {"title": title}
        if words:
            data["keywords[]"] = list(words)
        got = self.post("/api/v1/antennas", data=data) or {}
        self.no_antennas = False
        return dict(got, id=ANTENNA + str(got["id"]))

    def antenna_words(self, list_id, words=None):
        """An antenna's words; given — set anew."""
        path = f"/api/v1/antennas/{mastodon_api.seg(antenna_id(list_id))}"
        got = (self.get(path) if words is None else
               self.put(path, data={"keywords[]": list(words) or [""]})) or {}
        return [str(w) for w in got.get("keywords") or ()]

    # ---- antennas among the lists ----------------------------------------------------
    def _antennas(self):
        if self.no_antennas:
            return []
        try:
            got = self.get("/api/v1/antennas") or []
        except mastodon_api.ApiError as e:
            if e.status not in NO_SUCH:
                raise
            self.no_antennas = True
            return []
        return [{"id": ANTENNA + str(a["id"]), "title": ANTENNA_MARK + str(a.get("title") or ""),
                 "exclusive": False, "replies_policy": "", "fedtail_antenna": True}
                for a in got if isinstance(a, dict) and a.get("id")]

    def lists(self):
        """My lists, then my antennas (ids ANTENNA + the antenna's)."""
        return list(super().lists()) + self._antennas()

    def antenna(self, aid):
        return self.get(f"/api/v1/antennas/{mastodon_api.seg(aid)}") or {}

    def list_timeline(self, list_id, limit=40, max_id=None, min_id=None):
        aid = antenna_id(list_id)
        if aid is None:
            return super().list_timeline(list_id, limit, max_id, min_id)
        return self.get(f"/api/v1/timelines/antenna/{mastodon_api.seg(aid)}",
                        self._page(limit, max_id, min_id))

    def list_accounts(self, list_id):
        cid = circle_id(list_id)
        if cid is not None:
            return self.get(f"/api/v1/circles/{mastodon_api.seg(cid)}/accounts",
                            {"limit": 0}) or []
        aid = antenna_id(list_id)
        if aid is None:
            return super().list_accounts(list_id)
        ids = [str(i) for i in self.antenna(aid).get("account_ids") or ()][:200]
        return self.accounts_of(ids)

    def accounts_of(self, ids):
        """These accounts, by id: at once where the server takes id[] (Mastodon 4.3),
        else one by one."""
        if not ids:
            return []
        try:
            got = self.get("/api/v1/accounts", {"id[]": list(ids)[:40]}) or []
            if len(ids) <= 40 and got:
                return got
        except mastodon_api.ApiError:
            pass
        out = []
        for i in ids:
            try:
                out.append(self.account(i))
            except mastodon_api.ApiError:
                continue
        return out

    def _antenna_people(self, aid, change):
        have = [str(i) for i in self.antenna(aid).get("account_ids") or ()]
        now = change(have)
        # an array sent with one empty value clears it (GtS++'s PUT keeps what isn't sent)
        return self.put(f"/api/v1/antennas/{mastodon_api.seg(aid)}",
                        data={"account_ids[]": now or [""]})

    def _circle_person(self, method, cid, acc_id):
        # in the address: a DELETE's form is not read there ("no account_ids given")
        return self._req(method, f"/api/v1/circles/{mastodon_api.seg(cid)}/accounts",
                         params={"account_ids[]": [acc_id]})

    def list_add(self, list_id, acc_id):
        cid = circle_id(list_id)
        if cid is not None:
            return self._circle_person("POST", cid, acc_id)
        aid = antenna_id(list_id)
        if aid is None:
            return super().list_add(list_id, acc_id)
        return self._antenna_people(aid, lambda have: have + [str(acc_id)]
                                    if str(acc_id) not in have else have)

    def list_remove(self, list_id, acc_id):
        cid = circle_id(list_id)
        if cid is not None:
            return self._circle_person("DELETE", cid, acc_id)
        aid = antenna_id(list_id)
        if aid is None:
            return super().list_remove(list_id, acc_id)
        return self._antenna_people(aid, lambda have: [i for i in have if i != str(acc_id)])

    def update_list(self, list_id, title, exclusive, replies_policy=None):
        cid = circle_id(list_id)
        if cid is not None:
            return self.put(f"/api/v1/circles/{mastodon_api.seg(cid)}", data={"title": title})
        aid = antenna_id(list_id)
        if aid is None:
            return super().update_list(list_id, title, exclusive, replies_policy)
        title = str(title or "")
        if title.startswith(ANTENNA_MARK):
            title = title[len(ANTENNA_MARK):]
        return self.put(f"/api/v1/antennas/{mastodon_api.seg(aid)}", data={"title": title})

    def delete_list(self, list_id):
        cid = circle_id(list_id)
        if cid is not None:
            return self.delete(f"/api/v1/circles/{mastodon_api.seg(cid)}")
        aid = antenna_id(list_id)
        if aid is None:
            return super().delete_list(list_id)
        return self.delete(f"/api/v1/antennas/{mastodon_api.seg(aid)}")

    # ---- GtS++'s own -----------------------------------------------------------------
    def event_answer(self, sid, answer):
        """My answer to an event: "going", "maybe", "declined", or "none" (taken back) →
        the post as it is now (its event_participation)."""
        route, maybe = EVENT_ROUTES[answer]
        path = f"/api/v1/gtspp/statuses/{mastodon_api.seg(sid)}/{route}"
        return self.post(path, data={"tentative": "true"} if maybe else None)

    def delivery_report(self, sid):
        """Where my post went: {enabled, servers, delivered, pending, failed, skipped,
        hosts: [{host, delivered, failed, pending, skipped, last_error…}]}."""
        return self.get(f"/api/v1/statuses/{mastodon_api.seg(sid)}/gtspp_delivery_report") or {}

    def follow_thread(self, sid, on=True):
        """The thread followed on the server (its new posts come as notifications), or
        not → the post."""
        verb = "follow_thread" if on else "unfollow_thread"
        return self.post(f"/api/v1/statuses/{mastodon_api.seg(sid)}/{verb}")

    def friend_requests(self):
        """Friend requests waiting: [{id, account, message, created_at}]."""
        return self.get("/api/v1/gtspp/friend_requests") or []

    def answer_friend_request(self, rid, accept):
        verb = "accept" if accept else "reject"
        return self.post(f"/api/v1/gtspp/friend_requests/{mastodon_api.seg(rid)}/{verb}")


def protocol():
    """This protocol for the core (fedtail.protocols.base.Protocol): the Mastodon one with
    GtS++'s client."""
    return replace(mastodon_protocol(), name=PROTO, client=GtsppApi)
