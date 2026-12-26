"""fedtail's core against living servers: a person's day on every server of a test lab.

    python3 tools/lab_check.py lab.toml [OUT] [--only gts,masto] [--hard]

The tests talk to a made-up server (tests/fakes.py), which answers as we think a server
does; this asks the real software. For each server, all at once: a login through the
server's own page (the code coming back to an app's address, as on the phone), posts of
every visibility, a poll, pictures (one more than allowed too), too long and hostile text,
edits, a follow of a person on the next server, their post arriving, an answer going back,
likes, boosts, lists, filters, mutes, blocks, a post scheduled and called off, the log out.
What came back is compared with what was sent. OUT/report.md says what failed where, and
what fedtail's own log complained of.

--hard, another day, for accounts of their own (Mastodon gives a person 300 requests in 5
minutes): a long chain, a session of pictures, a crowd of posts at once, following and
unfollowing over and over, buttons pressed all at once, edits in a row, a redraft, input that
makes no sense, fedtail closed and started again.

It WRITES to the servers: only for a lab, with accounts made for it. lab.toml (keep it
0600, it holds their password):

    zone = "lab.test"             # the servers are https://<name>.<zone>
    address = "172.30.0.3"        # where every name of the zone lives (no DNS needed)
    ca = "/path/to/root.crt"      # the lab's certificate authority
    servers = ["gts", "masto"]    # a person follows the next server's
    users = ["one", "two"]        # the same two on each server
    password = "…"

The profiles are made in a temporary folder: your own is neither read nor written."""

from __future__ import annotations

import argparse
import html
import logging
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
import tomllib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

BACK = "fedtail://oauth"
ANSWER_S = 60     # one call of the core
ARRIVES_S = 100    # a post from one server to another
HOSTILE = ("<script>alert(1)</script> '; DROP TABLE statuses; -- \" OR 1=1 -- "
           "%s %n {{7*7}} ../../etc/passwd \u202eabc\ufeff &amp; <b>not bold</b>")


class Skip(Exception):
    """The server hasn't this (its capabilities say so): not a failure."""


# ---- the lab ----------------------------------------------------------------------------

def into_the_lab(lab):
    """This process only: the zone's names lead to the lab, its authority is trusted, and
    its address counts as public (core/remote.py refuses private ones, as it should)."""
    os.environ["REQUESTS_CA_BUNDLE"] = os.environ["SSL_CERT_FILE"] = lab["ca"]
    for name in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        os.environ.pop(name, None)
    real = socket.getaddrinfo

    def getaddrinfo(host, *a, **kw):
        name = host.decode() if isinstance(host, bytes) else str(host or "")
        inside = name == lab["zone"] or name.endswith("." + lab["zone"])
        return real(lab["address"] if inside else host, *a, **kw)
    socket.getaddrinfo = getaddrinfo
    from fedtail.core import remote
    public = remote._public_ip
    remote._public_ip = lambda text: str(text) == lab["address"] or public(text)


class Forms(HTMLParser):
    """The forms of a page: [(action, [(field, value)], [names of all inputs])]."""

    def __init__(self, page):
        super().__init__()
        self.forms = []
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.forms.append((a.get("action") or "", [], []))
        elif tag in ("input", "button") and a.get("name") and self.forms:
            self.forms[-1][2].append(a["name"])
            off = a.get("type") in ("checkbox", "radio") and "checked" not in a
            if not off and a.get("type") != "submit":
                self.forms[-1][1].append((a["name"], a.get("value") or ""))


def allow_in_browser(url, user, email, password):
    """What a person does at the server's page: sign in, allow. → the address the browser
    is sent back to (fedtail://oauth?…)."""
    import requests
    s = requests.Session()
    method, data, start, signed = "GET", None, url, False
    for _step in range(12):
        r = s.request(method, url, data=data, timeout=30, allow_redirects=False)
        where = r.headers.get("Location")
        if where:
            url, method, data = urljoin(url, where), "GET", None
            if url.startswith(BACK):
                return url
            continue
        forms = [f for f in Forms(r.text).forms
                 if not any(k == "_method" and v == "delete" for k, v in f[1])]
        # the page's own: signing in, else allowing
        ask = next((f for f in forms if any("password" in n for n in f[2])), None)
        form = ask or next((f for f in forms if "authorize" in f[0]
                            or "/oauth/acknowledge" in url), None)
        if form is None and signed:  # signed in and left at its front page: asked again
            url, method, data, signed = start, "GET", None, False
            continue
        if form is None:
            raise RuntimeError(f"no form to go on with at {urlsplit(url).path} "
                               f"(HTTP {r.status_code})")
        data = [(k, v) for k, v in form[1] if "password" not in k]
        if ask is None and "/oauth/acknowledge" in url:  # Friendica: a button, "yes"
            data, form = [("yes", "Yes")], ("", [], [])
        if ask:
            signed = True
            who = next(n for n in form[2] if re.search(r"user\[email\]|username|\[name\]", n))
            data = [(k, v) for k, v in data if k != who]
            data += [(who, user if "[name]" in who else email),
                     (next(n for n in form[2] if "password" in n), password)]
        url, method = urljoin(url, form[0]), "POST"
    raise RuntimeError("the login page goes round in circles")


# ---- a person ---------------------------------------------------------------------------

class Person:
    """One account in one fedtail: a core with a profile of its own."""

    def __init__(self, lab, server, user):
        from fedtail.core import config, paths
        from fedtail.core.app import Core
        self.lab, self.server, self.user = lab, server, user
        self.base = f"https://{server}.{lab['zone']}"
        self.handle = f"@{user}@{server}.{lab['zone']}"
        cfg, _warnings = config.validate({})
        cfg["post"]["language"] = "en"
        self.core = Core(cfg, paths.resolve(f"{server}-{user}"))
        self.errors = []
        self.core.events.on("error", lambda _n, p: self.errors.append(str(p)))

    def login(self):
        url = self.core.begin_login(self.base, redirect=BACK).result(ANSWER_S)
        back = allow_in_browser(url, self.user, f"{self.user}@{self.lab['zone']}",
                                self.lab["password"])
        q = {k: v[0] for k, v in parse_qs(urlsplit(back).query).items()}
        try:
            self.core.finish_login(q["code"], state="another login's").result(ANSWER_S)
        except ValueError:
            pass
        else:
            raise AssertionError("a code with another login's state was taken")
        self.core.finish_login(q["code"], state=q.get("state", "")).result(ANSWER_S)
        self.core.connect().result(ANSWER_S)
        # from here on as in a window: the live stream wakes the rounds, the core paces them
        self.core.start_polling()

    def sees(self, lane, text, wait=ARRIVES_S):
        """The post with this text in the lane, waited for as a person does: the core's
        own stream and rounds bring it."""
        until = time.monotonic() + wait
        while True:
            for _id, st in reversed(self.core.lane_entries(lane)):
                if text in plain(st):
                    return st
            if time.monotonic() > until:
                raise AssertionError(f"“{text}” didn't come into {lane} in {wait} s; "
                                     + self.whose_fault(text))
            time.sleep(0.3)

    def whose_fault(self, text):
        """Where a post that didn't come is: the client's lanes, the server's own home."""
        at = [x.name for x in self.core.lanes
              if any(text in plain(st) for _i, st in self.core.lane_entries(x.name))]
        there = any(text in plain(st) for st in self.core.api.home(limit=40))
        return (f"here in: {', '.join(at) or 'no lane'}; the server's home "
                + ("HAS it" if there else "hasn't it either"))

    def lets_in(self, who, wait=ARRIVES_S):
        """Whoever asks to follow a closed account (GoToSocial's new ones are) is let in."""
        until = time.monotonic() + wait
        while time.monotonic() < until:
            for a in list(self.core.follow_requests or ()):
                if a["acct"].split("@")[0] == who.user:
                    self.core.answer_follow(a["id"], True).result(ANSWER_S)
                    return
            time.sleep(0.3)
        me = who.core.find_user(self.handle).result(ANSWER_S)
        if not who.core.api.relationship(me["id"])["following"]:  # let in before, it may be
            raise AssertionError(f"no request of @{who.user}'s came")


def plain(st):
    """A post's words, without its HTML."""
    text = re.sub(r"<br\s*/?>|</p>\s*<p>", "\n", st.get("content") or "")
    return html.unescape(re.sub(r"<[^>]+>", "", text))


def same(got, want, what):
    if got != want:
        raise AssertionError(f"{what}: {str(got)[:160]!r}, not {str(want)[:160]!r}")


def png(path, tint=0, size=64):
    import struct
    import zlib

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    rows = (b"\0" + bytes((x * 4 + tint) % 256 for x in range(size * 3))) * size
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(
        ">IIBBBBB", size, size, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b""))
    return str(path)


# ---- the day ----------------------------------------------------------------------------

class Day:
    """One server's day. Each step apart: one failed, the next still goes."""

    def __init__(self, me, friend, far, tmp, mark, hard=False):
        self.hard = hard
        self.me, self.friend, self.far, self.tmp, self.mark = me, friend, far, tmp, mark
        self.core = me.core
        self.api = None
        self.rows = []  # (step, "ok" | "FAIL" | "skip", seconds, why)
        self.first = None

    def step(self, name, fn):
        from fedtail.core.proto import RateLimited
        from fedtail.core.social import NotSupported
        t = time.monotonic()
        try:
            try:
                fn()
            except RateLimited:  # (Mastodon's 300 in 5 minutes: a person would wait too)
                budgets = [p.core.api.budget for p in (self.me, self.far) if p.core.api]
                time.sleep(min(310, max(0, *(b.reset - time.time() for b in budgets)) + 6))
                fn()
            said, why = "ok", ""
        except (Skip, NotSupported) as e:  # (the interfaces don't offer it then)
            said, why = "skip", str(e) or type(e).__name__
        except Exception as e:  # noqa: BLE001 — written down, the day goes on
            said, why = "FAIL", f"{type(e).__name__}: {e}"[:400]
        self.rows.append((name, said, time.monotonic() - t, why))
        return said != "FAIL"

    def wait(self, future):
        got = future.result(ANSWER_S)
        settled = getattr(future, "settled", None)
        if settled is not None:
            settled.result(ANSWER_S)
        return got

    def needs_not(self, software, what):
        from fedtail.core.social import NotSupported
        if self.core.caps.software == software:
            raise NotSupported(what)

    def needs(self, feature):
        if not self.core.supports(feature):
            raise Skip(f"no {feature} here")

    def drawn(self, st):
        """What the interfaces do with a post: the model, the clean HTML."""
        from fedtail.frontends.richtext import clean
        post = self.core.proto.adapter.post(st)
        if re.search(r"<script|onerror|javascript:", clean(post.text), re.I):
            raise AssertionError("a script in what is shown")
        return post

    def becomes(self, what, get, want=True):
        """What the server does behind its answer (a queue), waited for."""
        until = time.monotonic() + ARRIVES_S
        while bool(get()) != want:
            if time.monotonic() > until:
                raise AssertionError(f"{what}: not {want} in {ARRIVES_S} s")
            time.sleep(1)

    def refused(self, call, what):
        """It must fail with words, and leave the client working."""
        from fedtail.protocols.mastodon.api import ApiError
        try:
            self.wait(call())
        except (ApiError, ValueError) as e:
            if not str(e).strip():
                raise AssertionError(f"{what}: refused without a word") from None
            return
        raise AssertionError(f"{what}: taken")

    def go(self):
        if not self.step("login", self.me.login):
            return self
        self.api = self.core.api
        for name in [n for n in dir(self) if n.startswith("do_") and self.is_today(n)]:
            self.step(name[3:].split("_", 1)[1].replace("_", " "), getattr(self, name))
        return self

    def is_today(self, name):
        """The hard day's steps are the 70s, after a follow; the plain day has the rest."""
        n = int(name.split("_")[1])
        return n in (1, 20, 90) or (70 <= n < 90) == self.hard and (self.hard or n != 1)

    # (the numbers put them in order)
    def do_01_first_round(self):
        self.core.poll_once()

    def do_02_every_visibility(self):
        for vis in ("public", "unlisted", "private", "direct"):
            text = f"{self.mark} {vis}"
            st = self.wait(self.core.post(text, vis))
            back = self.api.status(st["id"])
            same(plain(back).strip(), text, vis)
            if (vis, self.core.caps.software) != ("direct", "friendica"):  # (its "private")
                same(back["visibility"], vis, "visibility")
            if vis == "public":
                self.first = st

    def do_03_hostile_text(self):
        st = self.wait(self.core.post(f"{self.mark} {HOSTILE}", "unlisted"))
        self.drawn(self.api.status(st["id"]))

    def do_04_warning_and_language(self):
        st = self.wait(self.core.post(f"{self.mark} hidden", "unlisted", spoiler="Beware & 'co'",
                                      language="de"))
        lines = self.wait(self.core.post("one\ntwo\n\nthree", "unlisted"))
        same(plain(self.api.status(lines["id"])).split(), ["one", "two", "three"], "words")
        same("two" in plain(self.api.status(lines["id"])).split("\n")[1], True, "line breaks")
        back = self.api.status(st["id"])
        same(html.unescape(back["spoiler_text"]), "Beware & 'co'", "warning")
        same(back["language"], "de", "language")

    def do_05_length_at_the_edge(self):
        most = min(self.core.caps.max_characters, 60000)
        text = (self.mark + " " + "я" * most)[:most]
        st = self.wait(self.core.post(text, "unlisted"))
        same(len(plain(self.api.status(st["id"])).strip()), most, "length")
        if most == self.core.caps.max_characters:
            self.refused(lambda: self.core.post(text + "яя", "unlisted"), "a post over the limit")

    def do_06_pictures_up_to_the_limit(self):
        most = min(self.core.caps.max_media, 8)
        files = [(png(self.tmp / f"{self.me.server}{i}.png", i * 20), f"picture {i} <&>")
                 for i in range(most + 1)]
        st = self.wait(self.core.post(f"{self.mark} pictures", "unlisted", media=files[:most]))
        back = self.api.status(st["id"])
        same([html.unescape(m["description"] or "") for m in back["media_attachments"]],
             [d for _p, d in files[:most]], "descriptions")
        if self.core.caps.software in ("akkoma", "pleroma", "friendica"):
            return  # they name no limit and take any number: ours is the windows' word
        self.refused(lambda: self.core.post(f"{self.mark} one more", "unlisted", media=files),
                     f"{most + 1} pictures")

    def do_07_not_a_picture(self):
        bad = self.tmp / f"{self.me.server}-bad.png"
        bad.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 300)
        from fedtail.protocols.mastodon.api import ApiError
        try:  # some servers take it (a file, not a picture): what's drawn must not break
            st = self.wait(self.core.post(f"{self.mark} broken", "unlisted",
                                          media=[(str(bad), "")]))
        except ApiError as e:
            if not str(e).strip():
                raise AssertionError("refused without a word") from None
            return
        self.drawn(self.api.status(st["id"]))

    def do_08_poll_made_and_voted(self):
        self.needs("polls")
        st = self.wait(self.core.post(f"{self.mark} poll", "public", poll={
            "options": ["yes", "no"], "expires_in": 3600, "multiple": False}))
        same([html.unescape(o["title"]) for o in st["poll"]["options"]], ["yes", "no"], "options")
        found = self.friend.core.resolve(st["uri"]).result(ANSWER_S)
        if not found:
            raise AssertionError("the poll isn't found by its address")
        self.friend.core.vote(found[1], [0]).result(ANSWER_S)
        same(self.api.status(st["id"])["poll"]["votes_count"], 1, "votes")

    def do_09_edit_and_its_history(self):
        st = self.wait(self.core.post(f"{self.mark} before", "unlisted"))
        self.wait(self.core.edit(st, f"{self.mark} after"))
        same(plain(self.api.status(st["id"])).strip(), f"{self.mark} after", "text")
        if not self.core.supports("status_history"):
            return
        if len(self.wait(self.core.history(st))) < 2:
            raise AssertionError("the history has no earlier text")

    def do_10_delete(self):
        from fedtail.protocols.mastodon.api import ApiError
        st = self.wait(self.core.post(f"{self.mark} gone", "unlisted"))
        self.wait(self.core.delete(st))

        def there():
            if self.core.caps.software == "friendica":  # (its queue takes it away later)
                return st["id"] in [x["id"] for x in self.api.account_statuses(
                    self.core.me["id"], limit=20)]
            try:
                return bool(self.api.status(st["id"]))
            except ApiError as e:
                same(e.status in (404, 410), True, f"HTTP {e.status}")
                return False
        self.becomes("the post there", there, False)
        time.sleep(3)  # a round on its way meanwhile brings nothing back
        for lane in self.core.lanes:
            if st["id"] in [i for i, _s in self.core.lane_entries(lane.name)]:
                raise AssertionError(f"still in {lane.name}; "
                                     + self.me.whose_fault(f"{self.mark} gone"))

    def do_11_like_bookmark_pin_on_and_off(self):
        st = self.first
        for what, key in (("favourite", "favourited"), ("bookmark", "bookmarked"),
                          ("pin", "pinned")):
            for on in (True, False):
                now = self.api.status(st["id"])
                self.wait(self.core.pin(now, on) if what == "pin"
                          else getattr(self.core, what)(now))
                self.becomes(what, lambda k=key: self.api.status(st["id"]).get(k), on)

    def do_12_schedule_and_call_off(self):
        self.needs("scheduled")
        from datetime import UTC, datetime, timedelta
        at = datetime.now(UTC) + timedelta(hours=2)
        self.wait(self.core.post(f"{self.mark} later", "unlisted",
                                 scheduled_at=at.strftime("%Y-%m-%dT%H:%M:%S.000Z")))
        mine = self.wait(self.core.scheduled())
        same(len(mine), 1, "scheduled")
        self.wait(self.core.cancel_scheduled(mine[0]["id"]))
        same(len(self.wait(self.core.scheduled())), 0, "scheduled after")

    def follow_far(self):
        self.wait(self.core.follow(self.far_id))
        if self.far.core.me.get("locked"):
            self.far.lets_in(self.me)
        try:
            self.becomes("followed", lambda: self.api.relationship(self.far_id)["following"])
        except AssertionError as e:
            rel = self.api.relationship(self.far_id)
            raise AssertionError(f"{e}; the server says requested={rel.get('requested')}, their "
                                 f"requests: {len(self.far.core.follow_requests or ())}") from None

    def do_20_follow_across_servers(self):
        who = self.wait(self.core.find_user(self.far.handle))
        self.far_id = who["id"]
        self.follow_far()

    def do_21_their_post_arrives(self):
        text = f"{self.mark} from {self.far.server} to {self.me.server}"
        self.wait(self.far.core.post(text, "public"))
        self.theirs = self.me.sees("home", text)

    def do_22_my_answer_goes_back(self):
        text = f"{self.mark} an answer from {self.me.server}"
        self.wait(self.core.post(f"{self.far.handle} {text}", "public", reply_to=self.theirs["id"]))
        self.far.sees("to_me", text)

    def do_23_the_thread(self):
        got = self.wait(self.core.thread(self.theirs["id"]))
        if not got:
            raise AssertionError("an empty thread")

    def do_24_like_and_boost_reach_them(self):
        self.wait(self.core.favourite(self.theirs))
        self.wait(self.core.boost(self.api.status(self.theirs["id"])))
        want, until = {"favourite", "reblog"}, time.monotonic() + ARRIVES_S
        while want:
            for e in self.far.core.event_items(300):
                n = e[1] if isinstance(e, tuple) else e
                if (n.get("account") or {}).get("acct", "").split("@")[0] == self.me.user:
                    want.discard(n.get("type"))
            if want and time.monotonic() > until:
                raise AssertionError(f"their Activity hasn't my {', '.join(sorted(want))}")
            time.sleep(0.3)

    def do_25_note_mute_block_on_and_off(self):
        self.wait(self.core.set_note(self.far_id, "a note <&>"))
        for what, key in (("mute", "muting"), ("block", "blocking")):
            for on in (True, False):
                self.wait(getattr(self.core, what)(self.far_id, on))
                same(bool(self.api.relationship(self.far_id)[key]), on, what)

    def do_26_lists(self):
        self.follow_far()  # a block ended the follow
        new = self.wait(self.core.create_list(f"{self.mark} list"))
        self.wait(self.core.set_in_list(new["id"], self.far_id, True))
        same(len(self.wait(self.core.list_people(new["id"]))[0]["accounts"]), 1, "people in it")
        self.wait(self.core.set_in_list(new["id"], self.far_id, False))
        self.wait(self.core.delete_list(new["id"]))

    def do_27_filters(self):
        self.needs("filters")
        self.wait(self.core.add_filter(f"{self.mark}", ["spoilerword"], "hide", ["home"]))
        mine = [f for f in self.wait(self.core.filters()) if f.get("title") == self.mark]
        same(len(mine), 1, "filters with this title")
        self.wait(self.core.delete_filter(mine[0]["id"]))

    def do_28_tags(self):
        self.wait(self.core.post(f"{self.mark} #fedtaillab", "public"))
        self.wait(self.core.follow_tag("fedtaillab", True))
        same(bool(self.wait(self.core.tag_info("fedtaillab")).get("following")), True, "followed")
        self.wait(self.core.follow_tag("fedtaillab", False))

    def do_29_search(self):
        self.wait(self.core.search(self.far.handle))
        self.wait(self.core.search("' OR 1=1 -- %"))
        self.wait(self.core.search("#fedtaillab"))

    def do_30_profile(self):
        self.wait(self.core.update_profile(display_name="Lab & 'Co'", note=self.mark))
        same(html.unescape(self.api.me()["display_name"]), "Lab & 'Co'", "name")

    def do_31_pages(self):
        from fedtail.core.social import NotSupported
        for name in ("server_info", "probe_server", "trends", "directory", "suggestions",
                     "announcements", "filtered", "silenced_people", "federation_status"):
            try:
                got = getattr(self.core, name)()
                if hasattr(got, "result"):
                    got.result(ANSWER_S)
            except NotSupported:
                continue
            except Exception as e:
                raise AssertionError(f"{name}: {type(e).__name__}: {e}") from e

    def do_32_older_posts(self):
        self.wait(self.core.load_older("home"))
        self.wait(self.core.account_statuses(self.core.me["id"]))

    def do_40_the_live_stream(self):
        """A post of the next server's comes by the stream, no round asked for."""
        self.needs_not("friendica", "live stream")
        until = time.monotonic() + 20
        while self.core._stream is None or not self.core._stream.connected.is_set():
            if time.monotonic() > until:
                raise AssertionError("the stream didn't open")
            time.sleep(0.2)
        text = f"{self.mark} live from {self.far.server}"
        self.wait(self.far.core.post(text, "public"))
        until = time.monotonic() + 25  # (less than between two rounds without the stream)
        while not any(text in plain(st) for _i, st in self.core.lane_entries("home")):
            if time.monotonic() > until:
                raise AssertionError("it didn't come in 25 s; " + self.me.whose_fault(text))
            time.sleep(0.2)

    # ---- GtS++ (the fork with the most of its own) ---------------------------------
    def gtspp(self):
        if (self.core.caps.software or "").lower() != "gtspp":
            raise Skip("not GtS++")

    def do_50_title(self):
        self.needs("title")
        st = self.wait(self.core.post(f"{self.mark} an article", "public",
                                      title="A title & 'co'"))
        same(self.drawn(self.api.status(st["id"])).title, "A title & 'co'", "title")

    def do_51_circle(self):
        self.needs("circle_visibility")
        if self.core.supports("circles"):  # GtS++'s own
            made = self.wait(self.core.create_circle(f"{self.mark} circle"))
            new = {"id": made["id"].removeprefix("circle:")}
            same(new["id"] in [c["id"] for c in self.core.circles], True, "a circle of mine")
            self.wait(self.core.set_in_list(made["id"], self.far_id, True))
            same(self.wait(self.core.circles_of(self.far_id)), {new["id"]}, "who is in it")
            self.wait(self.core.update_list(made["id"], f"{self.mark} circle 2", False))
            same([c["title"] for c in self.core.circles if c["id"] == new["id"]],
                 [f"{self.mark} circle 2"], "its new name")
        else:  # Friendica's are its lists
            new = self.wait(self.core.create_list(f"{self.mark} circle"))
            self.wait(self.core.set_in_list(new["id"], self.far_id, True))
        me = self.wait(self.far.core.find_user(self.me.handle))  # (a home is of the followed)
        self.wait(self.far.core.follow(me["id"]))
        if self.core.me.get("locked"):
            self.me.lets_in(self.far)
        text = f"{self.mark} to a circle"
        st = self.wait(self.core.post(text, "public", circle=new["id"]))
        back = self.api.status(st["id"])
        same(back["visibility"] not in ("public", "unlisted"), True, back["visibility"])
        self.drawn(back)
        self.far.sees("home", text)
        if self.core.supports("circles"):
            self.wait(self.core.set_in_list(made["id"], self.far_id, False))
            same(self.wait(self.core.circles_of(self.far_id)), set(), "taken out")
            self.wait(self.core.delete_list(made["id"]))
            same(new["id"] in [c["id"] for c in self.core.circles], False, "deleted")
        else:
            self.wait(self.core.delete_list(new["id"]))

    def do_52_antenna(self):
        self.gtspp()
        word = f"{self.mark}antenna"
        lid = self.wait(self.core.create_antenna(word, [word]))["id"]
        same(self.wait(self.core.antenna_words(lid)), [word], "its words")
        two = [word, f"{word}, «ещё»"]
        same(self.wait(self.core.antenna_words(lid, two)), two, "the words changed")
        same(lid in [x["id"] for x in self.api.lists()], True, "among the lists")
        self.wait(self.core.set_in_list(lid, self.far_id, True))
        self.wait(self.core.set_in_list(lid, self.far_id, False))
        self.wait(self.core.update_list(lid, f"{word}2", False))
        self.wait(self.core.delete_list(lid))
        same(lid in [x["id"] for x in self.api.lists()], False, "after it was deleted")

    def do_53_bookmark_folder(self):
        self.gtspp()
        fid = self.wait(self.core.create_bookmark_folder(f"{self.mark} <f>"))
        self.wait(self.core.bookmark(self.api.status(self.first["id"]), folder=fid))
        got = self.api.get("/api/v1/bookmarks", {"folder_id": fid})
        same([x["id"] for x in got], [self.first["id"]], "the folder's posts")

    def do_54_reaction_on_and_off(self):
        self.gtspp()
        self.needs("reactions")
        for on in (True, False):
            st = self.wait(self.core.react(self.theirs, "🐾", on))
            post = self.drawn(st)
            mine = [r for r in post.reactions if r.me]
            same(bool(mine), on, "my reaction")

    def do_55_dislike_on_and_off(self):
        self.needs("dislike")
        now = self.api.status(self.theirs["id"])
        if not self.core.can_dislike(now):
            raise Skip(f"not on a post from {self.far.server}")
        same(self.drawn(self.wait(self.core.dislike(now))).disliked, True, "disliked")
        same(self.drawn(self.wait(self.core.undislike(now))).disliked, False, "taken back")

    def do_56_event_answers(self):
        self.gtspp()
        self.needs("events")
        from datetime import datetime, timedelta
        at = datetime.now() + timedelta(days=3)
        made = {}
        for start, end in ((f"{at:%Y-%m-%d}", ""), (f"{at:%Y-%m-%d} 19:00", "21:00")):
            made = self.wait(self.far.core.post(
                f"{self.mark} a party", "public", title="Party",
                event={"start": start, "end": end, "location": "Here & «there»"}))
            print("event:", {k: v for k, v in made.items() if v and (
                "event" in k or k in ("location", "title"))})
        _kind, st = self.wait(self.core.resolve(made["uri"]))
        for answer in ("going", "maybe", "declined", "none"):
            st = self.wait(self.core.event_answer(st, answer))
            self.drawn(st)

    def do_57_delivery_report(self):
        self.gtspp()
        self.needs("delivery_report")
        got = self.wait(self.core.delivery_report(self.first))
        same("servers" in got, True, f"the report {got}")

    def do_58_thread_followed_there_too(self):
        self.gtspp()
        self.needs("thread_follow")
        self.wait(self.core.subscribe(self.theirs))
        self.wait(self.core.unsubscribe(self.theirs))

    def do_59_friend_requests(self):
        self.gtspp()
        self.wait(self.core.friend_requests())  # (other software sends them: only read)

    def do_60_the_servers_bubble(self):
        self.gtspp()
        for st in self.core._api("server_bubble", self.api.bubble_timeline, limit=40):
            self.drawn(st)

    def do_61_what_others_wrote(self):
        """The living world's posts, all kinds of them, as the interfaces take them."""
        bad, n, last = [], 0, None
        for _page in range(5):
            got = self.api.federated(limit=40, max_id=last)
            if not got:
                break
            for st in got:
                n += 1
                try:
                    self.drawn(st)
                    self.core.why_plain(st["id"])
                except Exception as e:  # noqa: BLE001 — every one of them named
                    bad.append(f"{st.get('uri')}: {type(e).__name__}: {e}")
            last = got[-1]["id"]
        if bad:
            raise AssertionError(f"{len(bad)} of {n}: " + "; ".join(bad[:4]))

    # ---- the hard day ------------------------------------------------------------------
    def all_at_once(self, calls):
        """Called side by side, as fast as fingers never are; what failed, named."""
        bad = []
        for f in [c() for c in calls]:
            try:
                self.wait(f)
            except Exception as e:  # noqa: BLE001 — counted
                bad.append(f"{type(e).__name__}: {e}"[:120])
        if bad:
            raise AssertionError(f"{len(bad)} of {len(calls)} failed: {bad[0]}")

    def do_70_a_long_chain(self):
        """Twelve long parts: links, tags, emoji of several code points, two scripts."""
        most = min(self.core.caps.max_characters, 5000) - 40
        body = ("Слово, a word, 漢字, 👩‍👩‍👧‍👦 é — "
                "https://example.org/a?b=1&c=2 #fedtaillab\n\n") * 200
        parts = [f"{self.mark} part{i:02d}\n{body}"[:most] for i in range(12)]
        st = self.core.post("\n---\n".join(parts), "unlisted").result(400)
        same(st.get("chain"), 12, "parts sent")
        got = self.api.context(st["id"])["descendants"]
        want = [f"{self.mark} part{i:02d}" for i in range(1, 12)]
        same([plain(x).split("\n")[0].strip() for x in got], want, "the thread's order")
        for x in got:
            self.drawn(x)
        same(len(self.wait(self.core.thread(st["id"]))) > 0, True, "the thread here")

    def do_71_a_session_of_pictures(self):
        """Six posts of pictures sent at once: a dot, a wide one, a big one, long words."""
        most = min(self.core.caps.max_media, 4)
        words = "Описание, words & ‘co’ " * 20  # (GoToSocial takes tags out of these)
        sizes = (1, 64, 300, 1600)
        posts = [[(png(self.tmp / f"{self.me.server}-{n}-{i}.png", n * 9 + i, sizes[i % 4]),
                   f"{n}/{i} {words}".strip()) for i in range(most)] for n in range(6)]
        self.all_at_once([lambda n=n, p=p: self.core.post(f"{self.mark} session {n}", "unlisted",
                                                          media=p, sensitive=bool(n % 2))
                          for n, p in enumerate(posts)])
        back = [st for st in self.api.account_statuses(self.core.me["id"], limit=40)
                if f"{self.mark} session" in plain(st)]
        same(sorted(plain(st).strip()[-1] for st in back), list("012345"), "the posts there")
        for st in back:
            n = int(plain(st).strip()[-1])
            same([html.unescape(m["description"] or "").strip()
                  for m in st["media_attachments"]], [d for _p, d in posts[n]], f"words of {n}")
            same(len(self.drawn(st).media), most, "pictures drawn")

    def do_72_a_crowd_of_posts(self):
        """Fifteen of theirs while five of mine go out: all come, each once, none skipped."""
        theirs = [f"{self.mark} crowd {i:02d}." for i in range(15)]
        mine = [f"{self.mark} mine {i:02d}." for i in range(5)]
        sent = [self.far.core.post(t, "public") for t in theirs[:8]]
        sent += [self.core.post(t, "public") for t in mine]
        sent += [self.far.core.post(t, "public") for t in theirs[8:]]
        for f in sent:
            f.result(ANSWER_S)
        until = time.monotonic() + ARRIVES_S
        while True:
            words = [plain(st) for _i, st in self.core.lane_entries("home")]
            count = {t: sum(t in w for w in words) for t in theirs + mine}
            if set(count.values()) == {1}:
                return
            if time.monotonic() > until:
                off = [t for t, n in count.items() if n != 1]
                raise AssertionError(f"{len(off)} not there once: {off[0]} ×{count[off[0]]}; "
                                     + self.me.whose_fault(off[0]))
            time.sleep(0.5)

    def do_73_buttons_all_at_once(self):
        """The same post liked, kept and un-liked by many presses: the last word stands."""
        st = self.wait(self.core.post(f"{self.mark} pressed", "public"))
        for _ in range(3):
            self.all_at_once([lambda: self.core.favourite(self.api.status(st["id"])),
                              lambda: self.core.bookmark(self.api.status(st["id"]))])
        time.sleep(2)
        now = self.api.status(st["id"])
        same((bool(now["favourited"]), bool(now["bookmarked"])), (True, True), "after 3 presses")

    def do_74_followed_and_unfollowed(self):
        """Four times over; unfollowed, their posts leave Home, followed anew they come."""
        for _ in range(4):
            self.wait(self.core.follow(self.far_id, False))
            self.becomes("followed", lambda: self.api.relationship(self.far_id)["following"],
                         False)
            left = [1 for _i, st in self.core.lane_entries("home")
                    if (st.get("account") or {}).get("id") == self.far_id]
            same(left, [], "their posts in Home after I unfollowed")
            if self.core.caps.software == "friendica":
                time.sleep(8)  # (its queue is still letting them go: 404 meanwhile)
            self.follow_far()
        text = f"{self.mark} after it all"
        self.wait(self.far.core.post(text, "public"))
        self.me.sees("home", text)

    def do_75_edited_ten_times(self):
        st = self.wait(self.core.post(f"{self.mark} edit 0", "unlisted"))
        for i in range(1, 11):
            self.wait(self.core.edit(st, f"{self.mark} edit {i}", spoiler=f"w{i}" * (i % 2)))
        back = self.api.status(st["id"])
        same((plain(back).strip(), back["spoiler_text"]), (f"{self.mark} edit 10", ""), "text")

    def do_76_deleted_and_written_anew(self):
        me = "me" if self.core.caps.software == "friendica" else "<me>"  # (it drops tags)
        st = self.wait(self.core.post(f"{self.mark} redraft {me}", "unlisted", spoiler="cw",
                                      language="de"))
        was = self.wait(self.core.redraft(st))
        same((was["text"].strip(), was["cw"], was["visibility"]),
             (f"{self.mark} redraft {me}", "cw", "unlisted"), "what came back")

    def do_77_what_makes_no_sense(self):
        """Refused in words or taken — the client goes on either way."""
        from fedtail.protocols.mastodon.api import ApiError
        gone = self.wait(self.core.post(f"{self.mark} x", "unlisted"))
        self.wait(self.core.delete(gone))
        ten = {"options": ["one"] * 2, "expires_in": 1}
        for what, call in {
                "nothing in it": lambda: self.core.post("", "public"),
                "only spaces": lambda: self.core.post(" \n\u200b ", "public"),
                "no such visibility": lambda: self.core.post(f"{self.mark} v", "everyone'--"),
                "no such language": lambda: self.core.post(f"{self.mark} l", "unlisted",
                                                           language="xx-нет"),
                "an answer to a post gone": lambda: self.core.post(
                    f"{self.mark} r", "unlisted", reply_to=gone["id"]),
                "an answer to nonsense": lambda: self.core.post(
                    f"{self.mark} n", "unlisted", reply_to="../../accounts/1?x=' OR 1=1"),
                "a poll of twins, a second long": lambda: self.core.post(
                    f"{self.mark} p", "unlisted", poll=ten),
                "scheduled in the past": lambda: self.core.post(
                    f"{self.mark} s", "unlisted", scheduled_at="2001-01-01T00:00:00.000Z"),
                "a like of a post gone": lambda: self.core.favourite(gone),
                "an edit of a post gone": lambda: self.core.edit(gone, "x"),
                "a person who isn't": lambda: self.core.find_user("@no'body@nowhere.invalid"),
                "follow nobody": lambda: self.core.follow("0'; DROP TABLE users;--"),
                "a file that isn't": lambda: self.core.post("f", "public", media=[("/no", "")]),
        }.items():
            try:
                self.wait(call())
            except (ApiError, ValueError, OSError, LookupError) as e:
                if not str(e).strip():
                    raise AssertionError(f"{what}: refused without a word") from None
            except Exception as e:
                raise AssertionError(f"{what}: {type(e).__name__}: {e}") from e
        for st in self.api.account_statuses(self.core.me["id"], limit=40):
            self.drawn(st)
        for x in self.wait(self.core.scheduled()) if self.core.supports("scheduled") else ():
            self.wait(self.core.cancel_scheduled(x["id"]))

    def do_78_threads_muted_followed_and_a_follower_let_go(self):
        st = self.wait(self.core.post(f"{self.mark} thread", "public"))
        for on in (True, False):
            self.wait(self.core.mute_thread(st, on))
        self.wait(self.core.subscribe(st))
        self.wait(self.core.unsubscribe(st))
        me = self.wait(self.far.core.find_user(self.me.handle))
        self.wait(self.far.core.follow(me["id"]))
        if self.core.me.get("locked"):
            self.me.lets_in(self.far)
        self.becomes("they follow me", lambda: self.api.relationship(self.far_id)["followed_by"])
        self.wait(self.core.remove_follower(self.far_id))
        self.becomes("they follow me", lambda: self.api.relationship(self.far_id)["followed_by"],
                     False)

    def do_79_closed_and_started_again(self):
        """The same profile's next start: the lanes and what was read are as they were."""
        from fedtail.core.app import Core
        self.core.poll_once()
        entries = self.core.lane_entries("home")
        read = [st["id"] for _i, st in entries[::2]]
        self.core.mark_read(read)
        was, unread = [i for i, _s in entries], self.core.unread_ids(entries)
        cfg, where = self.core.cfg, self.core.paths
        self.core.shutdown()
        self.core = self.me.core = Core(cfg, where)
        self.core.events.on("error", lambda _n, p: self.me.errors.append(str(p)))
        self.wait(self.core.connect())
        self.api = self.core.api
        now = self.core.lane_entries("home")
        same([i for i, _s in now if i in set(was)], was, "Home")
        same(self.core.unread_ids(now) & set(unread), set(unread), "unread")
        self.core.start_polling()

    def do_90_log_out(self):
        from fedtail.protocols.mastodon.api import ApiError
        api = self.api
        self.core.logout()
        until = time.monotonic() + 15
        while time.monotonic() < until:
            try:
                api.me()
            except ApiError as e:
                same(e.status in (401, 403), True, f"the old token, HTTP {e.status}")
                return
            time.sleep(0.5)
        raise AssertionError("the token still opens the account")


# ---- the report -------------------------------------------------------------------------

class Complaints(logging.Handler):
    """What fedtail's own log says at WARNING and above, the same lines counted."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.said = Counter()

    def emit(self, record):
        text = record.getMessage()
        if record.exc_info and record.exc_info[1] is not None:
            text += f" [{type(record.exc_info[1]).__name__}: {record.exc_info[1]}]"
        self.said[f"{record.name}: " + re.sub(r"\d{4,}|[0-9A-HJKMNP-TV-Z]{26}", "…",
                                             text)[:220]] += 1


def report(days, said):
    names = []
    for d in days:
        names += [r[0] for r in d.rows if r[0] not in names]
    out = ["# fedtail against the lab\n", "| step | " + " | ".join(d.me.server for d in days)
           + " |", "|---|" + "---|" * len(days)]
    for n in names:
        cells = [next((f"{s} {t:.1f} s" if s != "skip" else s
                       for m, s, t, _w in d.rows if m == n), "—") for d in days]
        out.append(f"| {n} | " + " | ".join(cells) + " |")
    for title, kind in (("Failed", "FAIL"), ("Not there", "skip")):
        out.append(f"\n## {title}\n")
        out += [f"* **{d.me.server}**, {n}: {w}" for d in days
                for n, s, _t, w in d.rows if s == kind and w != "not GtS++"] or ["nothing"]
    out.append("\n## Requests\n")
    out += [f"* **{d.me.server}**: {getattr(d.api, 'requests', 0)}" for d in days]
    out.append("\n## Errors shown to the user\n")
    out += [f"* **{p.server}** ×{c}: {e[:300]}" for d in days for p in (d.me,)
            for e, c in Counter(p.errors).items()] or ["none"]
    out.append("\n## fedtail's log, WARNING and above\n")
    out += [f"* ×{c} {line}" for line, c in said.most_common(60)] or ["nothing"]
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("lab", type=Path)
    ap.add_argument("out", nargs="?", type=Path, default=Path("lab-out"))
    ap.add_argument("--only", default="", help="servers, by comma")
    ap.add_argument("--hard", action="store_true", help="the other day: much, at once, wrong")
    a = ap.parse_args()
    lab = tomllib.loads(a.lab.read_text("utf-8"))
    servers = [s for s in lab["servers"] if not a.only or s in a.only.split(",")]
    tmp = Path(tempfile.mkdtemp(prefix="fedtail-lab-"))
    for var in ("CONFIG", "DATA", "CACHE", "STATE"):
        os.environ[f"XDG_{var}_HOME"] = str(tmp / var.lower())
    into_the_lab(lab)
    complaints = Complaints()
    logging.getLogger().addHandler(complaints)
    logging.getLogger("fedtail").setLevel(logging.INFO)
    people = {}
    try:
        for s in servers:
            for u in lab["users"][:2]:
                people[s, u] = Person(lab, s, u)
        one, two = lab["users"][:2]
        with ThreadPoolExecutor(len(servers)) as pool:
            # the second ones only answer: logged in first, all of them
            list(pool.map(lambda s: people[s, two].login(), servers))
            mark = f"lab{int(time.time()) % 10 ** 6}"
            days = [Day(people[s, one], people[s, two],
                        people[servers[(i + 1) % len(servers)], two], tmp, f"{mark}{s}",
                        a.hard)
                    for i, s in enumerate(servers)]
            days = list(pool.map(lambda d: d.go(), days))
        text = report(days, complaints.said)
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "report.md").write_text(text, "utf-8")
        print(text)
        return int(any(r[1] == "FAIL" for d in days for r in d.rows))
    finally:
        closing = [threading.Thread(target=p.core.shutdown) for p in people.values()]
        for t in closing:
            t.start()
        for t in closing:
            t.join(20)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
