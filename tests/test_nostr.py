"""Nostr, stage N1 (protocols/nostr): NIP-19 names, BIP-340 signatures, events laid out
as the core takes them, the client over in-memory relays, and a whole account — logged in
with an npub and a relay, someone followed without a key, their posts in Home."""

import json
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from fedtail.protocols.mastodon.api import ApiError
from fedtail.protocols.nostr import bech32, events, relay, schnorr, sets
from fedtail.protocols.nostr import signer as signer_mod
from fedtail.protocols.nostr.api import ANON, NostrApi, parse_login, wants
from tests.nostr_fakes import (
    T0,
    FakeBunker,
    FakeMediaHttp,
    FakePool,
    MemKeys,
    pubkey,
    secret,
)

ALICE, BOB, CAROL, MALLORY = 11, 12, 13, 14
RELAY = "wss://relay.test"


def bytes_of(path, wait=10.0):
    """What is in a file of a running core's profile. On Windows a part of the base's
    -shm locked by a write going on in the background can't be read at that moment: tried
    again till it can be — never skipped, an error when it stays locked."""
    until = time.monotonic() + wait
    while True:
        try:
            return path.read_bytes()
        except PermissionError:
            if time.monotonic() >= until:
                raise
            time.sleep(0.05)


class Bech32Test(unittest.TestCase):
    def test_nip19_examples(self):
        # NIP-19's own examples
        hexkey = "3bf0c63fcb93463407af97a5e5ee64fa883d107ef9e558472c4eb9aaaefa459d"
        self.assertEqual(bech32.npub(hexkey),
                         "npub180cvv07tjdrrgpa0j7j7tmnyl2yr6yr7l8j4s3evf6u64th6gkwsyjh6w6")
        got = bech32.parse("nprofile1qqsrhuxx8l9ex335q7he0f09aej04zpazpl0ne2cgukyawd24mayt8gpp4"
                           "mhxue69uhhytnc9e3k7mgpz4mhxue69uhkg6nzv9ejuumpv34kytnrdaksjlyr9p")
        self.assertEqual(got, {"type": "pubkey", "pubkey": hexkey,
                               "relays": ["wss://r.x.com", "wss://djbas.sadkb.com"]})

    def test_round_trips_and_refusals(self):
        eid = "ab" * 32
        ne = bech32.nevent(eid, ["wss://relay.test"], pubkey(ALICE), 1)
        got = bech32.parse("nostr:" + ne)
        self.assertEqual((got["id"], got["relays"], got["author"], got["kind"]),
                         (eid, ["wss://relay.test"], pubkey(ALICE), 1))
        self.assertEqual(bech32.parse(bech32.note(eid))["id"], eid)
        self.assertEqual(bech32.find("see https://example.org/" + bech32.note(eid))["id"], eid)
        with self.assertRaises(ValueError):  # a typo: the checksum says so
            bech32.parse(bech32.npub(pubkey(ALICE))[:-1] + "q")
        nsec = bech32.encode("nsec", bytes.fromhex(secret(ALICE)))
        with self.assertRaises(ValueError):  # a secret key is never taken this way
            bech32.parse(nsec)


class SchnorrTest(unittest.TestCase):
    def test_bip340_vectors(self):
        pk = bytes.fromhex("F9308A019258C31049344F85F89D5229B531C845836F99B08601F113BCE036F9")
        sig = bytes.fromhex("E907831F80848D1069A5371B402410364BDF1C5F8307B0084C55F1CE2DCA8215"
                            "25F66A4A85EA8B71E482A74F382D2CE5EBEEE8FDB2172F477DF4900D310536C0")
        self.assertEqual(schnorr.pubkey_of((3).to_bytes(32, "big")), pk)
        self.assertEqual(schnorr.sign((3).to_bytes(32, "big"), bytes(32)), sig)
        self.assertTrue(schnorr.verify(pk, bytes(32), sig))
        pk1 = bytes.fromhex("DFF1D77F2A671C5F36183726DB2341BE58FEAE1DA2DECED843240F7B502BA659")
        m1 = bytes.fromhex("243F6A8885A308D313198A2E03707344A4093822299F31D0082EFA98EC4E6C89")
        s1 = bytes.fromhex("6896BD60EEAE296DB48A229FF71DFE071BDE413E6D43F917DC8DCF8C78DE3341"
                           "8906D11AC976ABCCB20B091292BFF4EA897EFCB639EA871CFA95F6DE339E4B0A")
        self.assertTrue(schnorr.verify(pk1, m1, s1))
        self.assertFalse(schnorr.verify(pk1, m1, s1[:-1] + b"\x0b"))  # one bit off
        self.assertFalse(schnorr.verify(pk, m1, s1))  # someone else's key


class EventsTest(unittest.TestCase):
    def test_a_forged_event_is_not_valid(self):
        ev = events.make(secret(ALICE), 1, "hello", created_at=T0)
        self.assertTrue(events.valid(ev))
        self.assertFalse(events.valid(dict(ev, content="hello!")))  # the id no longer fits
        forged = dict(ev, pubkey=pubkey(BOB))
        forged["id"] = events.event_id(forged)
        self.assertFalse(events.valid(forged))  # Bob's name, Alice's signature
        self.assertTrue(events.valid(forged, check_sig=False))  # (verify = false)

    def test_nip10_roots_and_parents(self):
        root, mid = "aa" * 32, "bb" * 32
        marked = {"tags": [["e", root, "", "root"], ["e", mid, "", "reply", pubkey(BOB)]]}
        self.assertEqual(events.thread_refs(marked), (root, mid))
        self.assertEqual(events.parent_author(marked, mid), pubkey(BOB))
        self.assertEqual(events.thread_refs({"tags": [["e", root, "", "root"]]}), (root, root))
        self.assertEqual(events.thread_refs({"tags": [["e", root], ["e", mid]]}), (root, mid))
        self.assertEqual(events.thread_refs({"tags": [["e", root, "", "mention"]]}),
                         (None, None))

    def test_a_note_as_a_status(self):
        eid = "cd" * 32
        ev = events.make(secret(ALICE), 1,
                         "Hi nostr:" + bech32.npub(pubkey(BOB)) + " #Nostr\n\n"
                         "https://pics.example/cat.jpg see https://site.example/a.\n"
                         "nostr:" + bech32.note(eid),
                         [["content-warning", "spoilers"], ["q", eid],
                          ["imeta", "url https://pics.example/cat.jpg", "alt a cat",
                           "dim 640x480"]], created_at=T0)
        st = events.status(ev, events.account(pubkey(ALICE), {"name": "alice"}),
                           name_of=lambda p: "bob" if p == pubkey(BOB) else None)
        self.assertEqual(st["spoiler_text"], "spoilers")
        self.assertIn('href="nostr:' + bech32.npub(pubkey(BOB)) + '"', st["content"])
        self.assertIn("@<span>bob</span>", st["content"])
        self.assertEqual(st["mentions"][0]["id"], pubkey(BOB))
        self.assertEqual([t["name"] for t in st["tags"]], ["Nostr"])
        self.assertNotIn("cat.jpg", st["content"])  # the picture is an attachment
        att = st["media_attachments"][0]
        self.assertEqual((att["type"], att["description"], att["meta"]["original"]["width"]),
                         ("image", "a cat", 640))
        self.assertIn('href="https://site.example/a"', st["content"])  # the dot left out
        self.assertNotIn(bech32.note(eid), st["content"])  # the quote goes under the text
        self.assertEqual(st["quote"]["quoted_status_id"], eid)
        self.assertEqual(st["created_at"], events.iso(T0))

    def test_expiry_and_a_profile(self):
        ev = events.make(secret(ALICE), 1, "gone", [["expiration", str(T0)]], created_at=T0 - 9)
        self.assertTrue(events.expired(ev, now=T0))
        self.assertFalse(events.expired(ev, now=T0 - 1))
        prof = events.make(secret(ALICE), 0, json.dumps({
            "name": "alice", "display_name": "Alice", "about": "hi <b>x</b>",
            "picture": "javascript:alert(1)", "nip05": "_@alice.example"}), created_at=T0)
        acc = events.account(pubkey(ALICE), dict(events.profile(prof), _nip05_ok=True))
        self.assertEqual((acc["display_name"], acc["acct"], acc["avatar"]),
                         ("Alice", "alice.example", ""))  # no script for a picture
        self.assertTrue(events.account(pubkey(ALICE), events.profile(prof))["acct"]
                        .startswith("npub1"))  # a name not confirmed isn't shown
        self.assertIn("&lt;b&gt;", acc["note"])  # the about is text, not HTML


def world():
    """Alice posts, Bob boosts her and answers, Mallory forges and spams."""
    pool = FakePool()
    pool.note(ALICE, json.dumps({"name": "alice"}), T0 - 500, kind=events.PROFILE)
    pool.note(BOB, json.dumps({"name": "bob"}), T0 - 500, kind=events.PROFILE)
    a1 = pool.note(ALICE, "first", T0 - 300)
    a2 = pool.note(ALICE, "second", T0 - 200)
    gone = pool.note(ALICE, "regret", T0 - 150)
    pool.note(ALICE, "", T0 - 140, tags=[["e", gone["id"]]], kind=events.DELETION)
    pool.note(BOB, json.dumps(a1), T0 - 100, tags=[["e", a1["id"]], ["p", pubkey(ALICE)]],
              kind=events.REPOST)
    b1 = pool.note(BOB, "reply to second", T0 - 90,
                   tags=[["e", a2["id"], "", "root"], ["p", pubkey(ALICE)]])
    c1 = pool.note(CAROL, "deeper", T0 - 80,
                   tags=[["e", a2["id"], "", "root"], ["e", b1["id"], "", "reply"]])
    forged = events.make(secret(MALLORY), 1, "I am Alice", created_at=T0 - 50)
    forged = dict(forged, pubkey=pubkey(ALICE))
    forged["id"] = events.event_id(forged)
    pool.put(forged)
    # Alice deletes Bob's post: not hers to delete
    pool.note(ALICE, "", T0 - 40, tags=[["e", b1["id"]]], kind=events.DELETION)
    return pool, {"a1": a1, "a2": a2, "gone": gone, "b1": b1, "c1": c1, "forged": forged}


def client(pool, me=None, **cfg):
    api = NostrApi("nostr:" + (bech32.npub(me) if me else ""), pool=pool)
    return api.use(cfg={"nostr": dict({"relays": [RELAY]}, **cfg)})


class ClientTest(unittest.TestCase):
    def test_home_is_whom_i_follow(self):
        pool, ev = world()
        api = client(pool)
        self.assertEqual(api.me()["id"], ANON)
        self.assertEqual(api.home(), [])  # nobody followed yet
        rel = api.follow(bech32.npub(pubkey(ALICE)))
        self.assertTrue(rel["following"])
        self.assertTrue(api.relationships([pubkey(ALICE)])[0]["following"])
        home = api.home()
        texts = [(s.get("reblog") or s)["content"] for s in home]
        self.assertEqual(texts, ["<p>second</p>", "<p>first</p>"])  # newest first
        self.assertNotIn("I am Alice", json.dumps(home))  # forged: dropped
        self.assertNotIn("regret", json.dumps(home))      # deleted by her
        self.assertEqual(home[0]["account"]["username"], "alice")
        api.follow(pubkey(BOB))
        home = api.home()
        boost = next(s for s in home if s.get("reblog"))
        self.assertEqual((boost["account"]["id"], boost["reblog"]["id"]),
                         (pubkey(BOB), ev["a1"]["id"]))
        self.assertIn("reply to second", json.dumps(home))  # not hers to delete
        api.follow(pubkey(BOB), on=False)
        self.assertNotIn("reply to second", json.dumps(api.home()))

    def test_paging_back_and_forward(self):
        pool, ev = world()
        api = client(pool)
        api.follow(pubkey(ALICE))
        first = api.home(limit=1)
        self.assertEqual([s["id"] for s in first], [ev["a2"]["id"]])
        older = api.home(limit=1, max_id=first[0]["id"])
        self.assertEqual([s["id"] for s in older], [ev["a1"]["id"]])
        self.assertEqual(api.home(limit=1, max_id=older[0]["id"]), [])
        newer = api.home(limit=5, min_id=ev["a1"]["id"])
        self.assertEqual([s["id"] for s in newer], [ev["a2"]["id"]])

    def test_a_thread(self):
        pool, ev = world()
        api = client(pool)
        ctx = api.context(ev["a2"]["id"])
        self.assertEqual(ctx["ancestors"], [])
        self.assertEqual([s["id"] for s in ctx["descendants"]],
                         [ev["b1"]["id"], ev["c1"]["id"]])
        self.assertEqual(ctx["descendants"][1]["in_reply_to_id"], ev["b1"]["id"])
        up = api.context(ev["c1"]["id"])
        self.assertEqual([s["id"] for s in up["ancestors"]], [ev["a2"]["id"], ev["b1"]["id"]])
        self.assertEqual(api.status(bech32.note(ev["a2"]["id"]))["id"], ev["a2"]["id"])

    def test_a_parent_comes_with_its_reply(self):
        # the core asks for each parent by itself: answered from memory, not a question
        # to the relays each; one the relays haven't is not asked again at once
        pool, ev = world()
        api = client(pool)
        api.follow(pubkey(CAROL))
        api.home()
        before = len(pool.asked)
        self.assertEqual(api.status(ev["b1"]["id"])["id"], ev["b1"]["id"])
        self.assertEqual(len(pool.asked), before)
        from fedtail.protocols.mastodon.api import ApiError
        for _ in range(2):
            with self.assertRaises(ApiError):
                api.status("ef" * 32)
        self.assertEqual(len(pool.asked), before + 1)

    def test_mentions_from_strangers_wait(self):
        pool, ev = world()
        pool.note(MALLORY, "buy now", T0 - 10, tags=[["p", pubkey(ALICE)]])
        pool.note(BOB, json.dumps({}), T0 - 5, tags=[["e", ev["a2"]["id"]],
                                                      ["p", pubkey(ALICE)]],
                  kind=events.REACTION)
        api = client(pool, me=pubkey(ALICE))
        api.follow(pubkey(BOB))
        got = api.notifications(["mention", "favourite", "reblog"])
        kinds = {(n["type"], n["account"]["id"]) for n in got}
        self.assertIn(("mention", pubkey(BOB)), kinds)
        self.assertIn(("reblog", pubkey(BOB)), kinds)
        self.assertIn(("favourite", pubkey(BOB)), kinds)
        self.assertNotIn("buy now", json.dumps(got))  # a stranger: not by default
        api.use(cfg={"nostr": {"relays": [RELAY], "mentions_from": "all"}})
        self.assertIn("buy now", json.dumps(api.mentions()))
        api.mute(pubkey(MALLORY))
        self.assertNotIn("buy now", json.dumps(api.mentions()))  # muted here

    def test_outbox_asks_their_own_relays(self):
        pool = FakePool()
        theirs = "wss://bobs.relay"
        pool.note(BOB, "", T0 - 999, tags=[["r", theirs, "write"]], kind=events.RELAYS)
        pool.note(BOB, "only on my relay", T0 - 10, relays=(theirs,))
        api = client(pool)
        api.follow(pubkey(BOB))
        self.assertIn("only on my relay", json.dumps(api.home()))
        api.use(cfg={"nostr": {"relays": [RELAY], "outbox": False}})
        api._events.clear()
        self.assertNotIn("only on my relay", json.dumps(api.home()))

    def test_search_finds_names_and_the_rest_is_not_here(self):
        pool, ev = world()
        api = client(pool)
        got = api.search("nostr:" + bech32.npub(pubkey(ALICE)))
        self.assertEqual(got["accounts"][0]["username"], "alice")
        got = api.search("https://some.site/e/" + bech32.nevent(ev["a2"]["id"]))
        self.assertEqual(got["statuses"][0]["id"], ev["a2"]["id"])
        self.assertEqual(api.search("ali")["accounts"][0]["id"], pubkey(ALICE))  # met before
        self.assertEqual(api.search("#nostr")["hashtags"][0]["name"], "nostr")
        from fedtail.protocols.mastodon.api import ApiError
        with self.assertRaises(ApiError) as e:
            api.markers()
        self.assertEqual(e.exception.status, 404)  # the core hides the feature
        with self.assertRaises(ApiError) as e:
            api.post_status("hello")
        self.assertEqual(e.exception.status, 403)  # no key, no signer: reading only

    def test_the_login_words(self):
        npub = bech32.npub(pubkey(ALICE))
        self.assertTrue(wants(npub + " wss://Relay.Test/"))
        self.assertTrue(wants("nostr"))
        self.assertFalse(wants("social.example"))
        self.assertFalse(wants("@me@social.example"))
        self.assertEqual(parse_login(npub + ", wss://Relay.Test/"),
                         ("nostr:" + npub, ["wss://relay.test"]))
        self.assertEqual(parse_login("nostr wss://a.test"), ("nostr:", ["wss://a.test"]))
        with self.assertRaises(ValueError):
            parse_login("nsec1qqqq")

    def test_a_seed_phrase(self):
        """NIP-06: a seed phrase gives the key of its test vectors (BIP-39, path
        m/44'/1237'/0'/0/0); a mistyped or reordered one is refused by its checksum, and
        what is shown or logged of the login never holds its words."""
        from fedtail.core import proto
        from fedtail.protocols.nostr import nip06
        words = "leader monkey parrot ring guide accident before fence cannon height naive bean"
        self.assertEqual(nip06.secret_from(words).hex(),
                         "7f7ff03d123792d6ac594bfa67bf6d0c0ab55b6b1fdb6249303fe861f1ccba9a")
        long = ("what bleak badge arrange retreat wolf trade produce cricket blur garlic "
                "valid proud rude strong choose busy staff weather area salt hollow arm fade")
        self.assertEqual(nip06.secret_from(long).hex(),
                         "c15d739894c81a2fcfd3a2df85a0d2c0dbc47a280d092799f144d73d7ae78add")
        self.assertTrue(wants(words))
        self.assertTrue(wants(words + " " + RELAY))
        self.assertFalse(wants("leader monkey parrot"))  # three words: no phrase
        pk = signer_mod.pubkey_of(nip06.secret_from(words).hex())
        self.assertEqual(parse_login(words + " " + RELAY),
                         ("nostr:" + bech32.npub(pk), [RELAY]))
        for bad in (words.replace("bean", "beam"),  # a typo: another word, wrong sum
                    words.replace("leader monkey", "monkey leader"),  # out of order
                    words.replace("bean", "beanz")):  # no such word
            with self.assertRaises(ValueError):
                parse_login(bad)
        self.assertEqual(proto.login_shown(words + " " + RELAY), "…")
        self.assertNotIn("monkey", proto.login_shown(words.replace("bean", "beam")))
        for off_by_one in (words + " extra", words.rsplit(" ", 1)[0]):  # 13, 11 words
            self.assertEqual(proto.login_shown(off_by_one), "…")
        self.assertEqual(proto.login_shown("nostr wss://a.test"), "nostr wss://a.test")


class ReadingTest(unittest.TestCase):
    """Reading made whole: counts, whom to read, words, the live stream."""

    def test_replies_reposts_and_likes_counted(self):
        pool, ev = world()
        a2 = ev["a2"]["id"]
        like = [["e", a2], ["p", pubkey(ALICE)]]
        pool.note(BOB, "+", T0 - 70, tags=like, kind=events.REACTION)
        pool.note(BOB, "🤙", T0 - 69, tags=like, kind=events.REACTION)  # Bob once
        pool.note(CAROL, "-", T0 - 68, tags=like, kind=events.REACTION)  # a dislike
        pool.note(MALLORY, "+", T0 - 67, tags=like, kind=events.REACTION)
        pool.note(CAROL, "", T0 - 66, tags=like, kind=events.REPOST)
        api = client(pool, me=pubkey(MALLORY))
        st = api.status(a2)
        # b1 answers it; c1 answers b1, not it
        self.assertEqual((st["replies_count"], st["reblogs_count"], st["favourites_count"]),
                         (1, 1, 2))
        self.assertTrue(st["favourited"])  # Mallory is me
        self.assertFalse(st["reblogged"])
        asked = len(pool.asked)
        api.status(a2)  # counted a moment ago: not asked again
        self.assertEqual(len(pool.asked), asked)
        off = client(pool, counts=False).status(a2)
        self.assertEqual(off["favourites_count"], 0)

    def test_whom_to_read(self):
        pool = FakePool()
        x, y, z = 21, 22, 23
        for n, name in ((x, "xena"), (y, "yuri")):  # z has no profile: left out
            pool.note(n, json.dumps({"name": name}), T0 - 900, kind=events.PROFILE)
        lists = {ALICE: [x, y, z], BOB: [x, y], CAROL: [x, z]}
        for who, whom in lists.items():
            pool.note(who, "", T0 - 800, kind=events.CONTACTS,
                      tags=[["p", pubkey(n)] for n in whom])
        api = client(pool)
        # nobody followed: what the relays' contact lists follow most
        got = api.suggestions()
        self.assertEqual([s["account"]["username"] for s in got], ["xena", "yuri"])
        self.assertEqual(got[0]["source"], "global")
        for who in lists:
            api.follow(pubkey(who))
        api._suggested = (0.0, [])
        got = api.suggestions()
        self.assertEqual([s["account"]["username"] for s in got], ["xena", "yuri"])
        self.assertEqual(got[0]["source"], "friends_of_friends")
        api.dismiss_suggestion(pubkey(x))
        self.assertEqual([s["account"]["username"] for s in api.suggestions()], ["yuri"])
        api.follow(pubkey(y))
        self.assertEqual(api.suggestions(), [])  # followed: not suggested

    def test_words_on_a_relay_that_searches(self):
        pool, _ev = world()
        api = client(pool)
        self.assertEqual(api.search("second")["statuses"], [])  # no search relay
        api = client(pool, search_relays=[RELAY])
        found = api.search("second")
        self.assertEqual([s["content"] for s in found["statuses"]],
                         ["<p>reply to second</p>", "<p>second</p>"])
        self.assertIn("reply to second", json.dumps(api.search_statuses("reply second")))
        # a relay says what it can (NIP-11): asked once a day
        from unittest import mock
        api = client(pool)
        with mock.patch("fedtail.protocols.nostr.api.relay_info",
                        return_value={"supported_nips": [1, 50]}) as info:
            self.assertTrue(api.search("second")["statuses"])
            api.search("first")
        self.assertEqual(info.call_count, 1)

    def test_live_wakes_on_what_comes(self):
        pool, _ev = world()
        api = client(pool, me=pubkey(CAROL))
        api.follow(pubkey(ALICE))
        woke = threading.Event()
        live = api.live(woke.set)
        live.start()
        self.addCleanup(live.stop)
        _wait(lambda: pool.watches and pool.watches[-1].started)
        w = pool.watches[-1]
        authors = w.filters[0]["authors"]
        self.assertEqual(set(authors), {pubkey(CAROL), pubkey(ALICE)})
        self.assertEqual(w.filters[1]["#p"], [pubkey(CAROL)])  # what answers me
        w.deliver(events.make(secret(BOB), 1, "unrelated", created_at=int(time.time()) + 5))
        self.assertFalse(woke.is_set())
        w.deliver(events.make(secret(ALICE), 1, "new", created_at=int(time.time()) + 5))
        self.assertTrue(woke.wait(2))
        live.stop()
        self.assertTrue(w.stopped)


def nsec(n):
    return bech32.encode("nsec", bytes.fromhex(secret(n)))


class WritingTest(unittest.TestCase):
    """Stage N2: a key in the keyring or a remote signer; notes, answers, likes, reposts,
    deletions, the profile and the follow list published."""

    def setUp(self):
        from fedtail.protocols.nostr import keystore
        self.keys = MemKeys()
        keystore.use(self.keys)
        self.addCleanup(keystore._chosen.clear)

    def logged_in(self, pool, who=ALICE):
        api = client(pool)
        api.login_with(nsec(who) + " " + RELAY)
        return api

    def test_no_follow_list_anywhere_is_asked_about(self):
        """No relay knows a list of mine: a new account, or one whose list is on relays not
        asked — a new list would replace that one, so the reader says which."""
        from fedtail.protocols.base import AskFirst
        pool, _ev = world()
        api = client(pool)
        api.login_with(nsec(CAROL) + " " + RELAY)
        me, sent = pubkey(CAROL), []

        def mine():
            return [e for e in pool.query([{"kinds": [3], "authors": [me]}], [RELAY])]
        with self.assertRaises(AskFirst) as got:
            api.follow(pubkey(BOB))
        self.assertEqual((got.exception.what, mine()), ("follow_list", sent))
        self.assertNotIn(pubkey(BOB), api.my_follows())
        api.follow(pubkey(BOB), on=False)  # nobody to take out: no empty list sent
        self.assertEqual(mine(), [])
        pool.silent.add(RELAY)
        with self.assertRaises(ApiError):  # "yes", but nothing could be sent
            api.begin_follow_list(pubkey(BOB))
        pool.silent.clear()
        with self.assertRaises(AskFirst):  # it was said of that one time
            api.follow(pubkey(BOB))
        api.begin_follow_list(pubkey(BOB))
        self.assertEqual(events.follows(mine()[0]), [pubkey(BOB)])
        api.follow(pubkey(ALICE))  # there is one now
        self.assertEqual(len(events.follows(max(mine(), key=lambda e: e["created_at"]))), 2)

    def test_a_relay_added_and_silent_is_no_none(self):
        """Asked, the reader said no and named the relay that has the list; it is silent
        now: that isn't "none of your relays has one"."""
        from fedtail.protocols.base import AskFirst
        b1, far = "wss://b1.test", "wss://far.test"
        pool, _ev = world()
        pool.on.clear()
        pool.note(ALICE, "", T0, [["p", pubkey(BOB)]], kind=events.CONTACTS, relays=[far])
        api = self.settled(pool, b1)
        with self.assertRaises(AskFirst):
            api.follow(pubkey(CAROL))
        api.cfg["relays"] = [b1, far]
        api._mine_home = (None, 0, [], None)
        pool.silent = {far}
        for go in (api.follow, api.begin_follow_list):
            with self.assertRaises(ApiError) as e:
                go(pubkey(CAROL))
            self.assertNotIsInstance(e.exception, AskFirst)
            self.assertIn(far, str(e.exception))
        self.assertEqual(self.follows_out(pool), [])
        pool.silent = set()
        api.follow(pubkey(CAROL))
        self.assertEqual(self.follows_out(pool)[-1], [pubkey(BOB), pubkey(CAROL)])

    def test_a_stranger_s_messages_spoil_no_talks(self):
        """Any depth of junk in one, thousands of another's from the year 9999: my talks
        stay, and can be kept."""
        from unittest import mock

        from fedtail.protocols.nostr import dm
        pool, _ev = world()
        api = self.logged_in(pool)
        me, now = pubkey(ALICE), int(time.time())

        def rum(who, n, at, to=me, **more):
            return dict({"id": f"{n:064x}", "pubkey": who, "created_at": at, "kind": 14,
                         "tags": [["p", to]], "content": "hi"}, **more)
        got = dm.kept(rum(pubkey(MALLORY), 1, now + 10**8, x=[[]]))
        self.assertNotIn("x", got)
        self.assertLess(got["created_at"], now + 60)
        api._dm_load()
        with mock.patch.object(api, "DM_KEEP", 30):
            for who, to, first, count, at in (
                    (pubkey(MALLORY), me, 1000, 100, now), (pubkey(BOB), me, 1, 5, now - 900),
                    (me, pubkey(BOB), 10, 5, now - 800)):
                for n in range(first, first + count):
                    api._dms[f"{n:064x}"] = rum(who, n, at, to)
            api._dm_save()
        kept = [int(i, 16) for i in api._dms]
        self.assertEqual(len(kept), 30)
        self.assertEqual(sorted(n for n in kept if n < 1000), [*range(1, 6), *range(10, 15)])
        self.assertEqual(len(api._dm_groups()), 2)

    def far_list(self):
        """Alice's follow list, and it alone, on a relay only her kind 10002 names."""
        pool, _ev = world()
        far = "wss://far.test"
        pool.note(ALICE, "", T0, [["r", far]], kind=events.RELAYS)
        pool.note(ALICE, "", T0, [["p", pubkey(n)] for n in (BOB, CAROL, MALLORY)],
                  kind=events.CONTACTS, relays=[far])
        return pool, far

    def follows_out(self, pool):
        return [[t[1] for t in e["tags"]] for e in pool.published
                if e["kind"] == events.CONTACTS]

    def test_a_follow_list_is_not_made_anew_when_the_relays_failed(self):
        """The question where my relays are failed once, and for an hour I had none: the
        settings' relay had no list of mine, and one of one person was published."""
        from unittest import mock

        from fedtail.protocols.nostr import relay
        pool, far = self.far_list()
        api, new = self.logged_in(pool), pubkey(77)
        api._relay_lists_done = True
        pool.published.clear()
        with mock.patch.object(pool, "query", side_effect=relay.StreamError("no net")):
            api._relays_of([api.me_key, new])
            with self.assertRaises(ApiError):
                api.follow(new)
        self.assertEqual(self.follows_out(pool), [])
        api.follow(new)
        self.assertEqual(self.follows_out(pool)[-1],
                         [pubkey(BOB), pubkey(CAROL), pubkey(MALLORY), new])
        # where the list is said nothing: another relay's "none" isn't the answer
        pool, far = self.far_list()
        api = self.logged_in(pool)
        api._relay_lists_done = True
        pool.published.clear()
        pool.silent.add(far)
        with self.assertRaises(ApiError):
            api.follow(new)
        self.assertEqual(self.follows_out(pool), [])

    def settled(self, pool, *relays, **cfg):
        api = self.logged_in(pool)
        api.cfg.update(relays=list(relays), **cfg)
        pool.published.clear()
        return api

    def test_none_said_by_some_is_not_none(self):
        """My list of relays is on one that is silent, my follows on a third: "none" of
        the one that answered published a follow list of one and a relay list over mine."""
        b1, b2, far = "wss://b1.test", "wss://b2.test", "wss://far.test"
        for silent in ({b1, far}, {b1}, {far}):
            for outbox in (True, False):
                pool, _ev = world()
                pool.on.clear()
                pool.note(ALICE, "", T0, [["r", far]], kind=events.RELAYS, relays=[b1, far])
                pool.note(ALICE, "", T0, [["p", pubkey(BOB)]], kind=events.CONTACTS,
                          relays=[far])
                pool.silent = set(silent)
                api = self.settled(pool, b1, b2, outbox=outbox)
                with self.assertRaises(ApiError) as e:
                    api.follow(pubkey(CAROL))
                self.assertIn(min(silent), str(e.exception))
                api.post_status("hello", visibility="public")
                self.assertEqual([e["kind"] for e in pool.published
                                  if e["kind"] != events.NOTE], [])
                pool.silent.clear()  # back: at once, not in an hour
                api.follow(pubkey(CAROL))
                self.assertEqual(self.follows_out(pool)[-1], [pubkey(BOB), pubkey(CAROL)])

    def test_a_relay_gone_for_good_is_named_by_the_reader(self):
        b1, b2, dead = "wss://b1.test", "wss://b2.test", "wss://dead.test"
        pool, _ev = world()
        pool.on.clear()
        pool.note(ALICE, "", T0, [["r", dead]], kind=events.RELAYS, relays=[b1])
        pool.note(ALICE, "", T0, [["p", pubkey(BOB)]], kind=events.CONTACTS, relays=[b1])
        pool.silent = {dead}
        api = self.settled(pool, b1, b2)
        with self.assertRaises(ApiError) as e:
            api.follow(pubkey(CAROL))
        self.assertIn("nostr.gone_relays", str(e.exception))
        self.assertIn(dead, str(e.exception))
        api.cfg["gone_relays"] = [dead + "/"]
        api.follow(pubkey(CAROL))
        self.assertEqual(self.follows_out(pool)[-1], [pubkey(BOB), pubkey(CAROL)])
        api.bookmark(pool.note(BOB, "x", T0, relays=[b1])["id"])

    def test_a_silent_relay_is_waited_for_once(self):
        from unittest import mock
        b1, b2 = "wss://b1.test", "wss://b2.test"
        pool, _ev = world()
        pool.on.clear()
        pool.note(ALICE, "", T0, [["p", pubkey(BOB)]], kind=events.CONTACTS, relays=[b1])
        pool.note(ALICE, "", T0, [["r", b1]], kind=events.RELAYS, relays=[b1])
        pool.silent = {b2}
        api, waits, real = self.settled(pool, b1, b2), [], pool.query

        def query(filters, relays, **k):
            if k.get("patient") and b2 in relays:
                waits.append(filters)
            return real(filters, relays, **k)
        with mock.patch.object(pool, "query", query):
            api.follow(pubkey(CAROL))
            self.assertEqual(len(waits), 1)

    def test_everyone_s_relays_are_asked(self):
        pool, _ev = world()
        api = self.logged_in(pool)
        people = [f"{n:064x}" for n in range(1, 700)] + [pubkey(BOB)]
        pool.note(BOB, "", T0, [["r", "wss://bob.test"]], kind=events.RELAYS)
        api._relay_lists.clear()
        self.assertEqual(api._relays_of(people)[pubkey(BOB)][0], ["wss://bob.test"])

    def wrapped(self, text, n=BOB):
        from fedtail.protocols.nostr import dm, keystore, signer
        keystore.backend().put(signer._account(pubkey(n)), secret(n))
        _rum, wraps = dm.gift_wraps(pubkey(n), signer.LocalSigner(pubkey(n)), text,
                                    [pubkey(ALICE)])
        return next(w for pk, w in wraps if pk == pubkey(ALICE))

    def test_a_message_come_while_one_is_sent(self):
        from unittest import mock
        pool, _ev = world()
        api, real = self.logged_in(pool), pool.query
        pool.put(self.wrapped("important"))

        def query(filters, relays, **k):
            got = real(filters, relays, **k)
            if any(1059 in f.get("kinds", ()) for f in filters):
                api._dm_add([{"id": "5" * 64, "pubkey": api.me_key, "created_at": T0,
                              "kind": 14, "tags": [["p", pubkey(BOB)]], "content": "sent"}])
            return got
        with mock.patch.object(pool, "query", query):
            api._fetch_dms(fresh=True)
        self.assertEqual({r["content"] for r in api._dm_load().values()},
                         {"important", "sent"})

    def test_a_flood_of_wraps_hides_no_message(self):
        from unittest import mock
        pool, _ev = world()
        api, now = self.logged_in(pool), int(time.time())
        pool.put(self.wrapped("from bob"))
        for i in range(25):  # (three of one second at a page's end)
            pool.put(events.make(secret(MALLORY), 1059, f"junk {i}", [["p", api.me_key]],
                                 created_at=now + 900 - i // 3))
        with mock.patch.multiple(api, DM_PAGE=10, DM_SHORT=3):
            api._fetch_dms(fresh=True)
        self.assertEqual([r["content"] for r in api._dm_load().values()], ["from bob"])

    def flooded(self, junk, **sizes):
        """An account whose relay gives 7 events at most, whatever is asked; its messages
        from Bob under `junk` strangers' wraps."""
        from unittest import mock
        pool, _ev = world()
        api, now, real = self.logged_in(pool), int(time.time()), pool.query
        pool.put(self.wrapped("from bob"))
        for i in range(junk):
            pool.put(events.make(secret(MALLORY), 1059, f"junk {i}", [["p", api.me_key]],
                                 created_at=now + 900 - i))
        asked = []

        def query(filters, relays, **k):
            if any("#p" in f and 1059 in f["kinds"] for f in filters):
                asked.append(filters)
                filters = [dict(f, limit=min(7, f["limit"])) for f in filters]
            return real(filters, relays, **k)
        for p in (mock.patch.object(pool, "query", query),
                  mock.patch.multiple(api, DM_SHORT=3, **sizes)):
            p.start()
            self.addCleanup(p.stop)
        return api, asked

    def words(self, api):
        return [r["content"] for r in api._dm_load().values()]

    def test_a_relay_s_own_limit_ends_no_reading(self):
        api, _asked = self.flooded(20)
        api._fetch_dms(fresh=True)
        self.assertEqual(self.words(api), ["from bob"])

    def test_a_greater_flood_is_read_further_each_time(self):
        api, asked = self.flooded(50)
        for _n in range(3):
            asked.clear()
            api._fetch_dms(fresh=True)
            self.assertLessEqual(len(asked), api.DM_PAGES * len(set(api._base_relays())))
        self.assertEqual(self.words(api), ["from bob"])
        for _n in range(3):
            api._fetch_dms(fresh=True)
        self.assertTrue(all(p["since"] for p in api._dm_places.values()))

    def test_the_signer_away_loses_no_place(self):
        from unittest import mock

        from fedtail.protocols.nostr import dm
        api, _asked = self.flooded(20)
        away = dm.DmError("away")
        away.away = True
        with mock.patch.object(dm, "unwrap", side_effect=away):
            api._fetch_dms(fresh=True)
        self.assertEqual((self.words(api), api._dm_places), ([], {}))
        api._fetch_dms(fresh=True)
        self.assertEqual(self.words(api), ["from bob"])

    def test_wraps_of_no_use_end_no_reading(self):
        """Expired ones (NIP-40) and those of the future fill a relay's page as well."""
        pool, _ev = world()
        api, now = self.logged_in(pool), int(time.time())
        pool.put(self.wrapped("from bob"))
        for i in range(30):
            pool.put(events.make(secret(MALLORY), 1059, f"junk {i}",
                                 [["p", api.me_key], ["expiration", str(now - 5)]],
                                 created_at=now - i))
            pool.put(events.make(secret(MALLORY), 1059, f"junk {i}", [["p", api.me_key]],
                                 created_at=now + 90000 + i))
        from unittest import mock
        with mock.patch.multiple(api, DM_PAGE=10, DM_SHORT=10):
            api._fetch_dms(fresh=True)
        self.assertEqual(self.words(api), ["from bob"])

    def test_a_slow_relay_s_messages_come_the_next_time(self):
        from unittest import mock
        a, b = "wss://a.test", "wss://b.test"
        pool, _ev = world()
        api, real, go = self.settled(pool, a, b), pool.query, threading.Event()
        pool.put(self.wrapped("from bob"), b)

        def query(filters, relays, **k):
            if relays == [b]:
                go.wait(20)
            return real(filters, relays, **k)
        with mock.patch.object(pool, "query", query), \
                mock.patch.object(api, "DM_WAIT_S", 0.2):
            start = time.monotonic()
            api._fetch_dms(fresh=True)
            api._fetch_dms(fresh=True)  # still read: neither asked again nor waited for
            self.assertLess(time.monotonic() - start, 2)
            self.assertEqual(self.words(api), [])
            go.set()
            _wait(lambda: not api._dm_reading)
            api._fetch_dms()  # at once, not after DM_TTL
            self.assertEqual(self.words(api), ["from bob"])

    def test_a_silent_relay_is_not_waited_for_when_another_s_messages_are_here(self):
        from unittest import mock
        a, b = "wss://a.test", "wss://b.test"
        pool, _ev = world()
        api, real, go = self.settled(pool, a, b), pool.query, threading.Event()
        pool.put(self.wrapped("from bob"), a)

        def query(filters, relays, **k):
            if relays == [b]:
                go.wait(20)
                return []
            return real(filters, relays, **k)
        with mock.patch.object(pool, "query", query), \
                mock.patch.object(api, "DM_WAIT_S", 0.2):
            api._fetch_dms(fresh=True)  # B is known to be slow from now on
            api._read_letters((api.me_key, a), [a, b])  # read after its call was over
            start = time.monotonic()
            api._fetch_dms(fresh=True)
            calls = [threading.Thread(target=api._fetch_dms, args=(True,)) for _n in range(3)]
            for t in calls:
                t.start()
            for t in calls:
                t.join()
            self.assertLess(time.monotonic() - start, 2)
            self.assertEqual(self.words(api), ["from bob"])
            api._dm_asked = asked = time.time()
            go.set()
            _wait(lambda: not api._dm_reading)
            self.assertEqual(api._dm_asked, asked)  # it brought nothing: DM_TTL holds

    def test_a_page_made_smaller_grows_again(self):
        api, _asked = self.flooded(40)
        jobs = [(api.me_key, u) for u in api._dm_relays(api.me_key)]
        api._dm_limit.update(dict.fromkeys(jobs, 5))
        sizes = []
        for _n in range(12):
            api._dm_places.clear()
            api._fetch_dms(fresh=True)
            sizes.append(api._dm_limit.get(jobs[0], api.DM_PAGE))
        self.assertEqual(sizes[:3], [10, 20, 40])  # once a reading
        self.assertEqual(sizes[-1], api.DM_PAGE)

    def test_a_page_grown_too_great_goes_back(self):
        """A relay that says nothing at all to a page of the full size, any more."""
        from unittest import mock
        api, _asked = self.flooded(3)
        jobs = [(api.me_key, u) for u in api._dm_relays(api.me_key)]
        api._dm_limit.update(dict.fromkeys(jobs, api.DM_PAGE // 2))
        real, sizes = api.pool.query, []

        def query(filters, relays, answered=None, **k):
            if any("#p" in f and 1059 in f["kinds"] for f in filters):
                sizes.append(filters[0]["limit"])
                if sizes[-1] == api.DM_PAGE:
                    return []
            return real(filters, relays, answered=answered, **k)
        with mock.patch.object(api.pool, "query", query):
            for _n in range(7):
                api._fetch_dms(fresh=True)
        self.assertIn(api.DM_PAGE, sizes)
        self.assertLess(sizes.count(api.DM_PAGE), 3 * len(jobs))
        self.assertEqual(sizes[-1], api.DM_PAGE // 2)

    def test_a_page_too_great_for_a_relay_is_made_smaller(self):
        from unittest import mock
        api, _asked = self.flooded(40)
        real = api.pool.query

        def query(filters, relays, answered=None, **k):
            if any("#p" in f for f in filters) and filters[0]["limit"] > 7:
                filters = [dict(f, limit=5) for f in filters]
                answered = None  # cut by the time: no EOSE
            return real(filters, relays, answered=answered, **k)
        with mock.patch.object(api.pool, "query", query), \
                mock.patch.multiple(api, DM_PAGE=50):
            for _n in range(8):
                api._fetch_dms(fresh=True)
        self.assertEqual(self.words(api), ["from bob"])

    def test_the_relay_that_knows_my_relays_is_silent(self):
        a, b = "wss://a.test", "wss://b.test"
        for tag in ((), ("read",)):
            pool, _ev = world()
            pool.on.clear()
            pool.note(ALICE, "", T0, [["r", a, *tag], ["r", b, *tag]], kind=events.RELAYS,
                      relays=[a, b] if tag else [b])
            pool.note(ALICE, "", T0 - 9, [["p", pubkey(BOB)]], kind=events.CONTACTS, relays=[a])
            pool.note(ALICE, "", T0, [["p", pubkey(BOB)], ["p", pubkey(MALLORY)]],
                      kind=events.CONTACTS, relays=[b])
            pool.silent = {b}
            api = self.settled(pool, a, b)
            with self.assertRaises(ApiError) as e:
                api.follow(pubkey(CAROL))
            self.assertIn(b, str(e.exception))
            self.assertEqual(pool.published, [])
            pool.silent.clear()
            api.follow(pubkey(CAROL))
            self.assertEqual(self.follows_out(pool)[-1],
                             [pubkey(BOB), pubkey(MALLORY), pubkey(CAROL)])

    def test_one_of_my_relays_silent(self):
        """A says "none", or an old version; B, where the list is, says nothing. Once all
        of them have been read, one silent is no hindrance."""
        a, b = "wss://a.test", "wss://b.test"
        for old in (False, True):
            pool, _ev = world()
            pool.on.clear()
            pool.note(ALICE, "", T0, [["r", a], ["r", b]], kind=events.RELAYS, relays=[a, b])
            pool.note(ALICE, "", T0, [["p", pubkey(BOB)], ["p", pubkey(MALLORY)]],
                      kind=events.CONTACTS, relays=[b])
            if old:
                pool.note(ALICE, "", T0 - 9, [["p", pubkey(BOB)]], kind=events.CONTACTS,
                          relays=[a])
            note = pool.note(BOB, "x", T0, relays=[a])["id"]
            pool.silent = {b}
            api = self.settled(pool, a)
            for change in (lambda api=api: api.follow(pubkey(CAROL)),
                           lambda api=api, note=note: api.bookmark(note)):
                with self.assertRaises(ApiError) as e:
                    change()
                self.assertIn(b, str(e.exception))
            self.assertEqual([e for e in pool.published if e["kind"] != events.NOTE], [])
            pool.silent.clear()
            api.follow(pubkey(CAROL))
            pool.silent = {b}  # known by now, and A has the newest too
            api.follow(pubkey(BOB), False)
            self.assertEqual(self.follows_out(pool)[-1], [pubkey(MALLORY), pubkey(CAROL)])

    def test_strangers_take_no_room_of_my_talks(self):
        from unittest import mock
        pool, _ev = world()
        api, me, now = self.logged_in(pool), pubkey(ALICE), int(time.time())

        def rum(n, who, to, at):
            return {"id": f"{n:064x}", "pubkey": who, "created_at": at, "kind": 14,
                    "tags": [["p", to]], "content": "hi"}
        with mock.patch.object(api, "DM_KEEP", 30):
            api._dm_add([rum(n, *((me, pubkey(BOB)) if n % 2 else (pubkey(BOB), me)), now - 99)
                         for n in range(30)])
            api._dm_add([rum(n, pubkey(MALLORY), me, now) for n in range(100, 200)])
        kept = [int(i, 16) for i in api._dms]
        self.assertEqual((sum(n < 30 for n in kept), sum(n >= 100 for n in kept)), (30, 10))

    def test_a_failure_forgets_no_name(self):
        from unittest import mock

        from fedtail.protocols.nostr import api as api_mod
        from fedtail.protocols.nostr import relay
        pool, _ev = world()
        api, bob = client(pool), pubkey(BOB)
        self.assertEqual(api._profiles_of([bob])[bob]["name"], "bob")
        api._profiles[bob] = (0, api._profiles[bob][1])  # an hour later
        with mock.patch.object(pool, "query", side_effect=relay.StreamError("no net")):
            self.assertEqual(api._profiles_of([bob])[bob]["name"], "bob")
        self.assertLess(api._profiles[bob][0], time.time() - api_mod.PROFILE_TTL + 90)

    def test_two_quick_changes_of_one_list(self):
        """Read at the same time, published one after the other: the first was lost."""
        from unittest import mock
        pool, ev = world()
        api = self.logged_in(pool)
        ids = [e["id"] for es in pool.on.values() for e in es if e["kind"] == 1
               and events.valid(e)][:2]
        for i in ids:
            api.status(i)
        pool.note(ALICE, "", T0, kind=events.CONTACTS)
        real = pool.query

        def slow(*a, **k):
            got = real(*a, **k)
            time.sleep(0.05)
            return got
        with mock.patch.object(pool, "query", slow):
            for change in (api.bookmark, None):
                todo = [(api.bookmark, i) for i in ids] if change else \
                    [(api.follow, pubkey(n)) for n in (BOB, CAROL)]
                ts = [threading.Thread(target=f, args=(x,)) for f, x in todo]
                for t in ts:
                    t.start()
                for t in ts:
                    t.join(20)
        self.assertEqual({r for _k, r in api._bookmark_refs()}, set(ids))
        self.assertEqual(set(self.follows_out(pool)[-1]), {pubkey(BOB), pubkey(CAROL)})

    def test_my_deleted_profile_stays_deleted(self):
        pool, _ev = world()
        api = self.logged_in(pool)
        me, now = pubkey(ALICE), int(time.time())
        api._kept_put("0:", events.make(secret(ALICE), 0, "{}", created_at=now - 9), True)
        self.assertTrue(api._kept_mine(0))
        api._tomb_mine(events.make(secret(ALICE), 5, "", [["a", f"0:{me}:"]], created_at=now))
        self.assertIsNone(api._kept_mine(0))

    def test_nip44_and_chacha20(self):
        from fedtail.protocols.nostr import nip44
        key, nonce = bytes(range(32)), bytes.fromhex("000000000000004a00000000")
        ct = nip44.chacha20_py(key, nonce, b"Ladies and Gentlemen of the class of '99",
                               counter=1)
        self.assertEqual(ct[:16].hex(), "6e2e359a2568f98041ba0728dd0d6981")  # RFC 8439
        ck = nip44.conversation_key(secret(1), pubkey(2))  # NIP-44's first vector
        self.assertEqual(ck.hex(),
                         "c41c775356fd92eadc63ff5a0dc1da211b268cbea22316767095b2871ea1412d")
        p = nip44.encrypt("a", ck, nonce=bytes(31) + b"\x01")
        self.assertEqual(p, "AgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABee0G5VSK0/9YypIObAtDKf"
                            "YEAjD35uVkHyB0F4DwrcNaCXlCWZKaArsGrY6M9wnuTMxWfp1RTN9Xga8no+kF5Vsb")
        self.assertEqual(nip44.decrypt(nip44.encrypt("привет " * 50, ck), ck), "привет " * 50)
        with self.assertRaises(nip44.Nip44Error):
            nip44.decrypt(p[:-4] + "AAAA", ck)

    def test_the_key_goes_to_the_keyring_only(self):
        pool, _ev = world()
        api = self.logged_in(pool)
        self.assertEqual(api.me_key, pubkey(ALICE))
        self.assertEqual(self.keys.keys, {"nostr:" + pubkey(ALICE): secret(ALICE)})
        self.assertEqual(parse_login(nsec(ALICE)), ("nostr:" + bech32.npub(pubkey(ALICE)), []))
        from fedtail.core import proto
        self.assertNotIn(nsec(ALICE)[5:], proto.login_shown("x " + nsec(ALICE)))
        from fedtail.protocols.nostr import keystore
        keystore.use(None)
        with self.assertRaises(ValueError) as e:
            client(pool).login_with(nsec(BOB))
        self.assertEqual(e.exception.args[0], "no_keyring")
        with self.assertRaises(ApiError):  # reading only: no key, no signer
            client(pool, me=pubkey(BOB)).post_status("hi", visibility="public")

    def test_kwallet_last_or_not_at_all(self):
        from fedtail.protocols.nostr import keystore

        def fake(name, ok=True):
            return type(name, (), {"name": name, "usable": staticmethod(lambda: ok)})
        real = keystore.BACKENDS
        self.addCleanup(setattr, keystore, "BACKENDS", real)
        self.addCleanup(keystore.choose, "auto")
        keystore.BACKENDS = [fake("kwallet"), fake("keyring"), fake("secret-tool", False),
                             fake("secretstorage")]
        for which, got in (("auto", "secretstorage"), ("keyring", "keyring"),
                           ("kwallet", "kwallet"), ("secret-service", "secretstorage")):
            keystore.choose(which)
            keystore._chosen.clear()
            self.assertEqual(keystore.backend().name, got, which)
        keystore.BACKENDS = [fake("kwallet"), fake("secretstorage", False)]
        keystore.choose("secret-service")
        keystore._chosen.clear()
        self.assertIsNone(keystore.backend())  # KWallet not asked: none, the key refused

    def test_a_key_in_a_file_of_the_profile(self):
        from fedtail.protocols.nostr import keystore
        keystore._chosen.clear()
        keystore.choose("file")
        self.addCleanup(keystore.choose, "auto")
        pool, _ev = world()
        with tempfile.TemporaryDirectory() as d:
            api = client(pool, keyring="file")
            api.use(data_dir=d)
            api.login_with(nsec(ALICE))
            f = Path(d, "nostr_key.json")
            if os.name != "nt":  # Windows has no such mode bits
                self.assertEqual(f.stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads(f.read_text()), {"nostr:" + pubkey(ALICE): secret(ALICE)})
            again = NostrApi("nostr:" + bech32.npub(pubkey(ALICE)), pool=pool).use(
                cfg={"nostr": {"relays": [RELAY], "keyring": "file"}}, data_dir=d)
            again.post_status("from a file", visibility="public")
            self.assertEqual(pool.published[-1]["pubkey"], pubkey(ALICE))
        from fedtail import diag
        self.assertIn("nostr_key.json", diag.REPORT_SKIP)

    def test_notes_answers_and_quotes(self):
        pool, ev = world()
        api = self.logged_in(pool)
        st = api.post_status("hello #Nostr npub" + bech32.npub(pubkey(BOB))[4:],
                             visibility="public")
        sent = pool.published[-1]
        self.assertTrue(events.valid(sent, True))
        self.assertEqual(sent["pubkey"], pubkey(ALICE))
        self.assertIn(["t", "nostr"], sent["tags"])
        self.assertIn(["p", pubkey(BOB)], sent["tags"])
        self.assertIn("nostr:npub1", sent["content"])  # NIP-27
        self.assertEqual(st["id"], sent["id"])
        api.post_status("deeper still", visibility="public", in_reply_to_id=ev["b1"]["id"])
        reply = pool.published[-1]
        self.assertEqual(events.thread_refs(reply), (ev["a2"]["id"], ev["b1"]["id"]))
        self.assertIn(["p", pubkey(BOB)], reply["tags"])
        api.post_status("look", visibility="public", quoted_status_id=ev["a1"]["id"])
        self.assertEqual(events.quoted(pool.published[-1]), ev["a1"]["id"])
        for v in ("private", "direct"):  # everything on Nostr is public: refused
            with self.assertRaises(ApiError):
                api.post_status("secret", visibility=v)
        self.assertNotIn("secret", json.dumps(pool.published))
        api.post_status("cw", visibility="public", spoiler_text="spoilers")
        self.assertIn(["content-warning", "spoilers"], pool.published[-1]["tags"])

    def test_likes_reactions_reposts_and_deletions(self):
        pool, ev = world()
        api = self.logged_in(pool, CAROL)
        a2 = ev["a2"]["id"]
        st = api.favourite(a2)
        self.assertEqual(pool.published[-1]["kind"], events.REACTION)
        self.assertTrue(st["favourited"])
        self.assertEqual(st["favourites_count"], 1)
        st = api.favourite(a2, on=False)
        self.assertEqual(pool.published[-1]["kind"], events.DELETION)
        self.assertFalse(st["favourited"])
        st = api.react_status(a2, "🔥")
        self.assertEqual(st["emoji_reactions"], [{"name": "🔥", "count": 1, "me": True}])
        st = api.reblog(a2)
        rep = pool.published[-1]
        self.assertEqual((rep["kind"], events.reposted(rep)[1]), (events.REPOST, a2))
        self.assertTrue(st["reblogged"])
        self.assertFalse(api.reblog(a2, on=False)["reblogged"])
        mine = api.post_status("oops", visibility="public")
        gone = api.delete_status(mine["id"])
        self.assertEqual(gone["text"], "oops")
        self.assertEqual(set(events.deleted_ids(pool.published[-1])), {mine["id"]})
        with self.assertRaises(ApiError):
            api.delete_status(a2)  # Alice's
        api.update_credentials(display_name="Carol C.", note="hi")
        prof = json.loads(pool.published[-1]["content"])
        self.assertEqual((prof["display_name"], prof["about"]), ("Carol C.", "hi"))

    def test_pictures_go_to_a_media_server(self):
        """Stage N3: a file put on a Blossom server (or a NIP-96 one when it isn't),
        authorized by a signed event; the note names its address and an imeta tag."""
        import base64
        import hashlib
        pool, _ev = world()
        api = self.logged_in(pool)
        http = FakeMediaHttp()
        api.session = http
        api.cfg["media_servers"] = ["https://nip96.test", "https://blossom.test"]
        # my own list (BUD-03) comes first
        pool.note(ALICE, "", T0 - 10, kind=10063, tags=[["server", "https://blossom.test"]])
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "cat.png"
            from PIL import Image
            Image.new("RGB", (3, 2), "red").save(path)
            data = path.read_bytes()
            m = api.upload_media(str(path), "a red cat")
        x = hashlib.sha256(data).hexdigest()
        self.assertEqual((m["id"], m["type"], m["description"]), (x, "image", "a red cat"))
        self.assertEqual(m["meta"]["original"], {"width": 3, "height": 2})
        method, url, headers = http.calls[0]
        self.assertEqual((method, url), ("PUT", "https://blossom.test/upload"))
        auth = json.loads(base64.b64decode(headers["Authorization"].split()[1]))
        self.assertTrue(events.valid(auth, True))
        self.assertEqual((auth["kind"], auth["pubkey"]), (24242, pubkey(ALICE)))
        self.assertIn(["x", x], auth["tags"])
        api.update_media(m["id"], description="a cat, red")
        api.post_status("look", visibility="public", media_ids=[m["id"]])
        sent = pool.published[-1]
        self.assertTrue(sent["content"].endswith("https://blossom.test/" + x + ".png"))
        meta = events.imeta(sent)["https://blossom.test/" + x + ".png"]
        self.assertEqual((meta["m"], meta["x"], meta["dim"], meta["alt"]),
                         ("image/png", x, "3x2", "a cat, red"))
        st = api.status(sent["id"])
        self.assertEqual([a["type"] for a in st["media_attachments"]], ["image"])
        # no Blossom here: NIP-96, its own address back
        http.calls.clear()
        api.cfg["media_servers"] = ["https://nip96.test"]
        pool.on[RELAY] = [e for e in pool.on[RELAY] if e["kind"] != 10063]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.png"
            Image.new("RGB", (1, 1)).save(path)
            m = api.upload_media(str(path))
        self.assertEqual(m["url"], "https://cdn.nip96.test/file.png")
        self.assertEqual([c[:2] for c in http.calls],
                         [("PUT", "https://nip96.test/upload"),
                          ("GET", "https://nip96.test/.well-known/nostr/nip96.json"),
                          ("POST", "https://nip96.test/api/upload")])
        auth = json.loads(base64.b64decode(http.calls[-1][2]["Authorization"].split()[1]))
        self.assertEqual(auth["kind"], 27235)
        self.assertIn(["method", "POST"], auth["tags"])
        with self.assertRaises(ApiError):  # a file never uploaded here
            api.post_status("x", visibility="public", media_ids=["nope"])
        api.cfg["media_servers"] = ["https://down.test"]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.png"
            Image.new("RGB", (1, 1)).save(path)
            with self.assertRaises(ApiError) as e:
                api.upload_media(str(path))
        self.assertIn("down.test", str(e.exception))
        api.cfg["media_servers"] = []  # none named, no list of my own: said, nothing sent
        http.calls.clear()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.png"
            Image.new("RGB", (1, 1)).save(path)
            with self.assertRaises(ApiError) as e:
                api.upload_media(str(path))
        self.assertIn("media_servers", str(e.exception))
        self.assertEqual(http.calls, [])

    def test_markdown_of_an_article(self):
        """Stage N3: an article's Markdown made the HTML a post may hold — no raw HTML,
        headings as bold paragraphs, pictures taken out with their descriptions."""
        from fedtail.protocols.nostr import markdown
        md = ("Title\n=====\n\n## Part *one*\n\nSome **bold**, _em_, ~~old~~ and `a<b>`\n"
              "on two lines, a [link](https://x.test/a_b_) and https://y.test/_z_.\n\n"
              "> quoted\n> still\n\n- one\n- two\n\n3. three\n4. four\n\n"
              "```\n<script>x</script>\n```\n\n![a cat](https://p.test/cat.png)\n\n"
              "[bad](javascript:alert(1)) <b>raw</b>\n\n---\n")
        out, pics = markdown.render(md)
        self.assertIn("<p><strong>Title</strong></p>", out)
        self.assertIn("<p><strong>Part <em>one</em></strong></p>", out)
        self.assertIn("Some <strong>bold</strong>, <em>em</em>, <del>old</del> and "
                      "<code>a&lt;b&gt;</code> on two lines", out)
        self.assertIn('<a href="https://x.test/a_b_" rel="nofollow noopener" '
                      'target="_blank">link</a>', out)
        self.assertIn("https://y.test/_z_.", out)  # an address is never emphasis
        self.assertIn("<blockquote><p>quoted still</p></blockquote>", out)
        self.assertIn("<ul><li>one</li><li>two</li></ul>", out)
        self.assertIn('<ol start="3"><li>three</li><li>four</li></ol>', out)
        self.assertIn("<pre><code>&lt;script&gt;x&lt;/script&gt;</code></pre>", out)
        self.assertEqual(pics, [("https://p.test/cat.png", "a cat")])
        self.assertNotIn("javascript", out)
        self.assertIn("bad &lt;b&gt;raw&lt;/b&gt;", out)
        self.assertTrue(out.endswith("<p>⁂</p>"))

    def test_the_filter_only_hides(self):
        """Nostr's mute list hides, everywhere, for good: asked to warn, to work in some
        places only or to end, the filter is refused with words, not changed silently."""
        from fedtail.core.serverside import zap_sums
        pool, _ev = world()
        api = self.logged_in(pool)
        for kw in ({"action": "warn"}, {"action": "hide", "contexts": ["home"]},
                   {"action": "hide", "expires_in": 3600}):
            with self.assertRaises(ApiError) as e:
                api.create_filter("x", ["word"], **kw)
            self.assertEqual(e.exception.status, 422)
        got = api.create_filter("x", ["word"], "hide",
                                ["home", "notifications", "public", "thread", "account"])
        self.assertEqual([k["keyword"] for k in got["keywords"]], ["word"])
        with self.assertRaises(ApiError):
            api.update_filter(got["id"], action="warn")
        self.assertEqual(zap_sums({"nostr": {"zap_amounts": [True, 0, "21", 21, 5]}}),
                         [21, 5])

    def test_more_kinds_read(self):
        """Pictures (NIP-68), video (NIP-71), voice (NIP-A0, an answer to one under it),
        highlights (NIP-84), wiki (NIP-54), ads (NIP-99), live streams (NIP-53), web
        bookmarks (NIP-B0) read as posts with their media and titles; a note's subject
        (NIP-14) its title; a kind not known here shown by its alt (NIP-31)."""
        from fedtail.protocols.nostr import bech32 as b32
        pool, _ev = world()
        pic = pool.note(BOB, "sunset", T0 - 70, kind=events.PICTURE,
                        tags=[["title", "Evening"], ["imeta", "url https://p.test/s.jpg",
                                                     "m image/jpeg", "alt the sea",
                                                     "dim 800x600"]])
        vid = pool.note(BOB, "a walk", T0 - 69, kind=events.VIDEO_AT[0],
                        tags=[["d", "w"], ["title", "Walk"],
                              ["imeta", "url https://p.test/w", "m video/mp4"]])
        voice = pool.note(BOB, "https://p.test/v.ogg", T0 - 68, kind=events.VOICE)
        answer = pool.note(CAROL, "https://p.test/r.ogg", T0 - 67, kind=events.VOICE_REPLY,
                           tags=[["E", voice["id"]], ["e", voice["id"]], ["K", "1222"],
                                 ["k", "1222"], ["P", pubkey(BOB)], ["p", pubkey(BOB)]])
        hl = pool.note(BOB, "to be or not", T0 - 66, kind=events.HIGHLIGHT,
                       tags=[["r", "https://books.test/hamlet", "source"],
                             ["comment", "still true"], ["e", _ev["a1"]["id"]]])
        wiki = pool.note(BOB, "= Tea\nA drink.", T0 - 65, kind=events.WIKI,
                         tags=[["d", "tea"], ["title", "Tea"]])
        ad = pool.note(BOB, "Barely used.", T0 - 64, kind=events.CLASSIFIED,
                       tags=[["d", "bike"], ["title", "A bike"], ["price", "50", "EUR"],
                             ["location", "Riga"], ["summary", "red, fast"],
                             ["image", "https://p.test/bike.jpg"]])
        live = pool.note(BOB, "", T0 - 63, kind=events.LIVE,
                         tags=[["d", "s1"], ["title", "Coding"], ["status", "live"],
                               ["summary", "we write a client"],
                               ["streaming", "https://tv.test/s1.m3u8"]])
        mark = pool.note(BOB, "a good read", T0 - 62, kind=events.WEB_BOOKMARK,
                         tags=[["d", "blog.test/post"], ["title", "Post"], ["t", "reading"]])
        subj = pool.note(BOB, "body", T0 - 61, tags=[["subject", "Hello there"]])
        odd = pool.note(BOB, "{}", T0 - 60, kind=31337, tags=[["alt", "a song: Tea"]])
        thread = pool.note(BOB, "what do you drink?", T0 - 59, kind=events.GROUP_THREAD,
                           tags=[["title", "Tea or coffee"]])
        old = pool.note(BOB, "hi #[0], see #[1]", T0 - 58,
                        tags=[["p", pubkey(CAROL)], ["e", _ev["a1"]["id"], "", "mention"]])
        shared = pool.note(BOB, "the map", T0 - 57, kind=events.FILE,
                           tags=[["url", "https://p.test/map.png"], ["m", "image/png"],
                                 ["alt", "a map"], ["dim", "100x50"]])
        code = pool.note(BOB, "print('hi')", T0 - 56, kind=events.CODE,
                         tags=[["l", "python"], ["name", "hi.py"],
                               ["description", "says hi"]])
        api = self.logged_in(pool)
        got = {s["id"]: s for s in api.account_statuses(pubkey(BOB), limit=40)}
        st = got[pic["id"]]
        self.assertEqual(st["friendica"]["title"], "Evening")
        self.assertEqual([(m["type"], m["description"], m["meta"]["original"]["width"])
                          for m in st["media_attachments"]], [("image", "the sea", 800)])
        st = got[vid["id"]]
        self.assertEqual([m["type"] for m in st["media_attachments"]], ["video"])
        self.assertTrue(st["url"].startswith("nostr:naddr1"))
        self.assertTrue(st["editable"])
        st = got[voice["id"]]
        self.assertEqual([(m["type"], m["url"]) for m in st["media_attachments"]],
                         [("audio", "https://p.test/v.ogg")])
        self.assertNotIn("v.ogg", st["content"])
        talk = api.context(voice["id"])
        self.assertEqual([s["id"] for s in talk["descendants"]], [answer["id"]])
        st = got[hl["id"]]
        self.assertIsNone(st["in_reply_to_id"])  # its e names the source, not a thread
        self.assertIn("still true", st["content"])
        self.assertIn("❝to be or not❞", st["content"])
        self.assertIn("https://books.test/hamlet", st["content"])
        self.assertEqual(got[wiki["id"]]["friendica"]["title"], "Tea")
        st = got[ad["id"]]
        self.assertEqual(st["friendica"]["title"], "A bike")
        self.assertIn("💰 50 EUR", st["content"])
        self.assertIn("📍 Riga", st["content"])
        self.assertIn("<em>red, fast</em>", st["content"])
        self.assertEqual([m["url"] for m in st["media_attachments"]],
                         ["https://p.test/bike.jpg"])
        st = got[live["id"]]
        self.assertIn("🔴", st["content"])
        self.assertIn("https://tv.test/s1.m3u8", st["content"])
        self.assertFalse(st["editable"])
        self.assertIn("https://blog.test/post", got[mark["id"]]["content"])
        self.assertEqual(got[subj["id"]]["friendica"]["title"], "Hello there")
        self.assertIsNone(b32.parse(got[pic["id"]]["url"][6:]).get("kind") and None)
        st = got[thread["id"]]  # NIP-7D
        self.assertEqual(st["friendica"]["title"], "Tea or coffee")
        api.post_status("tea", in_reply_to_id=thread["id"])
        self.assertEqual(pool.published[-1]["kind"], events.COMMENT)
        st = got[old["id"]]  # NIP-08: the old #[n] mentions
        self.assertNotIn("#[0]", st["content"])
        self.assertEqual([m["id"] for m in st["mentions"]], [pubkey(CAROL)])
        st = got[shared["id"]]  # NIP-94
        self.assertEqual([(m["type"], m["description"], m["meta"]["original"]["height"])
                          for m in st["media_attachments"]], [("image", "a map", 50)])
        st = got[code["id"]]  # NIP-C0
        self.assertEqual(st["friendica"]["title"], "hi.py")
        self.assertIn("<pre><code>print(&#x27;hi&#x27;)</code></pre>", st["content"])
        self.assertIn("says hi", st["content"])
        self.assertNotIn(odd["id"], got)  # not asked for in a lane...
        shown = api.status(odd["id"])  # ...but opened (a link to it): its alt said
        self.assertIn("a song: Tea", shown["content"])

    def test_profile_extras_and_bridged(self):
        """A profile opened shows its status (NIP-38, the expired gone), accounts
        elsewhere (NIP-39) and only the badges an award really gives (NIP-58); a bridged
        note (NIP-48) opens its original's address."""
        pool, _ev = world()
        pool.note(BOB, "reading", T0 - 30, kind=events.USER_STATUS, tags=[["d", "general"]])
        pool.note(BOB, "old song", T0 - 30, kind=events.USER_STATUS,
                  tags=[["d", "music"], ["expiration", str(T0 - 10)]])
        pool.note(BOB, "", T0 - 30, kind=events.IDENTITIES,
                  tags=[["i", "github:bob", "proof"], ["i", "mastodon:m.test/@bob", "p"]])
        badge = pool.note(CAROL, "", T0 - 40, kind=events.BADGE_DEFINITION,
                          tags=[["d", "early"], ["name", "Early bird"]])
        fake = pool.note(MALLORY, "", T0 - 40, kind=events.BADGE_DEFINITION,
                         tags=[["d", "vip"], ["name", "VIP"]])
        award = pool.note(CAROL, "", T0 - 35, kind=events.BADGE_AWARD,
                          tags=[["a", f"30009:{pubkey(CAROL)}:early"], ["p", pubkey(BOB)]])
        pool.note(BOB, "", T0 - 20, kind=events.PROFILE_BADGES,
                  tags=[["d", "profile_badges"],
                        ["a", events.address(badge)], ["e", award["id"]],
                        ["a", events.address(fake)], ["e", award["id"]]])  # no award: out
        bridged = pool.note(BOB, "from afar", T0 - 15,
                            tags=[["proxy", "https://m.test/@bob/1", "activitypub"]])
        api = self.logged_in(pool)
        fields = {f["name"]: f["value"] for f in api.account(pubkey(BOB))["fields"]}
        self.assertEqual(fields["💬"], "reading")
        self.assertNotIn("🎵", fields)
        self.assertIn('href="https://github.com/bob"', fields["Github"])
        self.assertIn('href="https://m.test/@bob"', fields["Mastodon"])
        self.assertEqual(fields["🏅"], "Early bird")
        st = api.status(bridged["id"])
        self.assertEqual(st["url"], "https://m.test/@bob/1")
        self.assertTrue(st["uri"].startswith("nostr:"))

    def test_articles(self):
        """Stage N3: an article (NIP-23, kind 30023) read with its title and Markdown,
        its newest version only, opened by its naddr, answered (by id and by address);
        a post with a title is one; deleting it takes every version away."""
        from fedtail.protocols.mastodon import adapter
        pool, _ev = world()
        addr = f"30023:{pubkey(BOB)}:tea"
        pool.note(BOB, "old text", T0 - 70, kind=events.ARTICLE,
                  tags=[["d", "tea"], ["title", "On tea"], ["published_at", str(T0 - 700)]])
        art = pool.note(BOB, "# Tea\n\nIt is **good**. ![leaves](https://p.test/l.jpg)",
                        T0 - 60, kind=events.ARTICLE,
                        tags=[["d", "tea"], ["title", "On tea"],
                              ["published_at", str(T0 - 700)]])
        by_id = pool.note(CAROL, "nice", T0 - 50, tags=[["e", art["id"], "", "root"],
                                                        ["a", addr]])
        by_addr = pool.note(ALICE, "agreed", T0 - 40, kind=events.COMMENT,
                            tags=[["A", addr], ["a", addr], ["K", "30023"], ["k", "30023"],
                                  ["P", pubkey(BOB)]])
        api = self.logged_in(pool)
        got = api.account_statuses(pubkey(BOB))
        arts = [s for s in got if (s.get("friendica") or {}).get("title")]
        self.assertEqual([s["id"] for s in arts], [art["id"]])  # the newer version only
        st = arts[0]
        self.assertEqual(st["friendica"]["title"], "On tea")
        self.assertIn("It is <strong>good</strong>.", st["content"])
        self.assertEqual([(a["url"], a["description"]) for a in st["media_attachments"]],
                         [("https://p.test/l.jpg", "leaves")])
        self.assertTrue(st["url"].startswith("nostr:naddr1"))
        self.assertIsNotNone(st["edited_at"])
        post = adapter.post(st)
        self.assertEqual(post.title, "On tea")
        # opened by its address, as a nostr:naddr link in a note leads
        name = bech32.naddr(events.ARTICLE, pubkey(BOB), "tea")
        self.assertEqual(api.status(name)["id"], art["id"])
        note = pool.note(CAROL, "read nostr:" + name, T0 - 30)
        shown = api.status(note["id"])["content"]
        self.assertIn(f'href="fedtail:thread/{name}"', shown)
        ctx = api.context(art["id"])
        below = {s["id"]: s["in_reply_to_id"] for s in ctx["descendants"]}
        self.assertEqual(below, {by_id["id"]: art["id"], by_addr["id"]: art["id"]})
        # answering it names its address
        api.post_status("me too", in_reply_to_id=art["id"])
        sent = pool.published[-1]
        self.assertIn(["a", addr], [t[:2] for t in sent["tags"]])
        # writing one
        from fedtail.protocols.nostr.api import capabilities
        self.assertTrue(capabilities().has("title"))
        mine = api.post_status("Some *words*", title="My Day")
        sent = pool.published[-1]
        self.assertEqual(sent["kind"], events.ARTICLE)
        self.assertEqual(events.tag_value(sent, "title"), "My Day")
        self.assertTrue(events.tag_value(sent, "d").startswith("my-day-"))
        self.assertEqual(mine["friendica"]["title"], "My Day")
        with self.assertRaises(ApiError):
            api.post_status("x", title="T", in_reply_to_id=art["id"])
        api.delete_status(mine["id"])
        gone = pool.published[-1]
        myaddr = events.address(sent)
        self.assertIn(["a", myaddr], gone["tags"])
        older = pool.note(ALICE, "v0", sent["created_at"] - 5, kind=events.ARTICLE,
                          tags=[["d", events.tag_value(sent, "d")]])
        self.assertTrue(api._gone(older))

    def test_calendar_events(self):
        """Stage N3: calendar events (NIP-52, kinds 31922/31923) read as posts with their
        title, time and place; answered going / maybe / not going (kind 31925, one per
        event), the answer taken back (deleted); the menu offers the answers."""
        from fedtail.frontends.common import actions
        from fedtail.protocols.mastodon import adapter
        from fedtail.protocols.nostr.api import capabilities
        pool, _ev = world()
        start = T0 + 86400
        meet = pool.note(BOB, "Bring a cup.", T0 - 30, kind=events.TIME_EVENT,
                         tags=[["d", "tea-1"], ["title", "Tea party"], ["start", str(start)],
                               ["end", str(start + 7200)], ["location", "The garden"]])
        fair = pool.note(BOB, "", T0 - 20, kind=events.DATE_EVENT,
                         tags=[["d", "fair"], ["name", "Fair"], ["start", "2027-01-03"],
                               ["end", "2027-01-05"]])
        api = self.logged_in(pool)
        got = {s["id"]: s for s in api.account_statuses(pubkey(BOB))}
        st = got[meet["id"]]
        self.assertEqual(st["friendica"]["title"], "Tea party")
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(start))
        self.assertIn("🗓 " + when + " – ", st["content"])
        self.assertIn("📍 The garden", st["content"])
        self.assertIn("Bring a cup.", st["content"])
        # NIP-52: the end date is exclusive — the 5th is the day after the last
        self.assertIn("🗓 2027-01-03 – 2027-01-04", got[fair["id"]]["content"])
        self.assertEqual(got[fair["id"]]["friendica"]["title"], "Fair")
        post = adapter.post(st)
        self.assertTrue(post.is_event)
        self.assertEqual(post.event, "")
        self.assertTrue(actions.looks_like_event(post))
        self.assertTrue(capabilities().has("events"))
        # answering
        st = api.event_answer(meet["id"], "maybe")
        sent = pool.published[-1]
        self.assertEqual(sent["kind"], events.RSVP)
        self.assertIn(["status", "tentative"], sent["tags"])
        addr = f"{events.TIME_EVENT}:{pubkey(BOB)}:tea-1"
        self.assertEqual(events.tag_value(sent, "a"), addr)
        self.assertEqual(adapter.post(st).event, "maybe")
        st = api.event_answer(meet["id"], "going")  # a newer answer, the same d
        self.assertEqual(events.tag_value(pool.published[-1], "d"),
                         events.tag_value(sent, "d"))
        self.assertEqual(adapter.post(st).event, "going")
        st = api.event_answer(meet["id"], "none")
        gone = pool.published[-1]
        self.assertEqual(gone["kind"], events.DELETION)
        self.assertIn(f"{events.RSVP}:{pubkey(ALICE)}:", events.tag_value(gone, "a"))
        self.assertEqual(adapter.post(st).event, "")
        st = api.event_answer(meet["id"], "declined")  # again, after the deletion
        self.assertEqual(adapter.post(st).event, "declined")
        with self.assertRaises(ApiError):
            api.event_answer(_ev["a1"]["id"], "going")  # a note is no event

    def test_reports(self):
        """Stage N3: a report (NIP-56) is a public kind 1984 naming the person and the
        post with its type; the report forms say it is public and offer no rules nor
        forwarding for a Nostr post."""
        from fedtail import i18n
        from fedtail.frontends.common import actions
        from fedtail.protocols.mastodon import adapter
        from fedtail.protocols.nostr.api import capabilities
        i18n.setup("en")
        pool, ev = world()
        api = self.logged_in(pool)
        self.assertTrue(capabilities().has("report"))
        api.report(pubkey(BOB), [ev["b1"]["id"]], "buy now", False, "spam")
        sent = pool.published[-1]
        self.assertEqual((sent["kind"], sent["content"]), (events.REPORT, "buy now"))
        self.assertIn(["p", pubkey(BOB), "spam"], sent["tags"])
        self.assertIn(["e", ev["b1"]["id"], "spam"], sent["tags"])
        api.report(pubkey(BOB), [], "", False, "legal")
        self.assertIn(["p", pubkey(BOB), "illegal"], pool.published[-1]["tags"])
        post = adapter.post(api.status(ev["b1"]["id"]))
        self.assertTrue(actions.report_public(post))
        self.assertIn("public", actions.report_note(post))
        self.assertNotIn("violation", actions.report_reasons(post))
        self.assertIsNone(actions.report_forward({}, "bob@example.org", post))

    def test_direct_messages(self):
        """Stage N4: a direct message (NIP-17) gift-wrapped to each receiver's relays
        for messages (kind 10050) and to mine — nothing of who, when or what open on the
        relays; read as Mastodon's conversations, answered in the talk, read marks kept
        here; a seal not matching its rumor refused; NIP-04's kind 4 read."""
        from fedtail.protocols.nostr import dm, nip04
        pool, _ev = world()
        pool.note(BOB, "", T0 - 400, kind=dm.DM_RELAYS, tags=[["relay", "wss://dm.test"]])
        alice = self.logged_in(pool)
        bob = self.logged_in(pool, BOB)
        with self.assertRaises(ApiError):
            alice.post_status("x", visibility="private")
        with self.assertRaises(ApiError):  # to nobody
            alice.post_status("hello?", visibility="direct")
        st = alice.post_status("psst nostr:" + bech32.npub(pubkey(BOB)), visibility="direct")
        self.assertEqual(st["visibility"], "direct")
        wraps = [e for e in pool.published if e["kind"] == dm.GIFT_WRAP]
        self.assertEqual(len(wraps), 2)  # Bob's and mine
        for w in wraps:
            self.assertNotEqual(w["pubkey"], pubkey(ALICE))  # a throwaway key signs
            self.assertNotIn("psst", w["content"])
            self.assertEqual([t[0] for t in w["tags"]], ["p"])
        to_bob = next(w for w in wraps if w["tags"] == [["p", pubkey(BOB)]])
        self.assertIn(to_bob, pool.on["wss://dm.test"])
        real = bob.signer().nip44_decrypt

        def away(*_a):  # a remote signer that doesn't answer now: nothing given up
            raise signer_mod.SignerAway("the signer didn't answer")
        bob.signer().nip44_decrypt = away
        self.assertEqual(bob.conversations(), [])
        bob.signer().nip44_decrypt = real
        bob._dm_asked = 0
        convs = bob.conversations()
        self.assertEqual(len(convs), 1)
        c = convs[0]
        self.assertTrue(c["unread"])
        self.assertEqual([a["id"] for a in c["accounts"]], [pubkey(ALICE)])
        self.assertIn("psst", c["last_status"]["content"])
        self.assertEqual(c["last_status"]["visibility"], "direct")
        bob.read_conversation(c["id"])
        self.assertFalse(bob.conversations()[0]["unread"])
        first = c["last_status"]["id"]
        self.assertEqual(bob.status(first)["id"], first)
        back = bob.post_status("hi Alice", visibility="direct", in_reply_to_id=first)
        alice._dm_asked = 0
        talk = alice.context(back["id"])
        self.assertEqual([s["id"] for s in talk["ancestors"]], [first])
        self.assertEqual(alice.status(back["id"])["in_reply_to_id"], first)
        mine = alice.conversations()[0]
        self.assertEqual(mine["last_status"]["id"], back["id"])
        self.assertTrue(mine["unread"])
        # a seal by Mallory around a rumor saying it is Alice's: not opened
        rum = dm.rumor(pubkey(ALICE), "forged", [pubkey(BOB)])

        class Mal:
            def sign(self, ev):
                return events.make(secret(MALLORY), ev["kind"], ev["content"], ev["tags"],
                                   created_at=ev["created_at"])

            def nip44_encrypt(self, peer, text):
                from fedtail.protocols.nostr import nip44
                return nip44.encrypt(text, nip44.conversation_key(secret(MALLORY), peer))
        pool.put(dm.wrap(dm.seal(rum, pubkey(BOB), Mal()), pubkey(BOB)), "wss://dm.test")
        # NIP-04, from Carol to Bob
        pool.note(CAROL, nip04.encrypt("old style", secret(CAROL), pubkey(BOB)), T0 - 5,
                  kind=dm.LEGACY, tags=[["p", pubkey(BOB)]])
        bob._dm_asked = 0
        texts = [c["last_status"]["content"] for c in bob.conversations()]
        self.assertFalse(any("forged" in t for t in texts))
        self.assertTrue(any("old style" in t for t in texts))
        # kept in the profile: a new client has them without opening again
        again = NostrApi("nostr:", pubkey(BOB), pool=pool)
        again._kv = bob._kv
        self.assertIn(first, again._dm_load())
        # nostr.dm_legacy: to one with no NIP-17 inbox (Carol), the old way (NIP-04)
        alice.post_status("still NIP-17 nostr:" + bech32.npub(pubkey(CAROL)),
                          visibility="direct")
        self.assertNotEqual(pool.published[-1]["kind"], dm.LEGACY)  # off: sealed anyway
        alice.cfg["dm_legacy"] = True
        alice.post_status("old way nostr:" + bech32.npub(pubkey(CAROL)), visibility="direct")
        old = pool.published[-1]
        self.assertEqual((old["kind"], old["tags"]), (dm.LEGACY, [["p", pubkey(CAROL)]]))
        self.assertEqual(nip04.decrypt(old["content"], secret(CAROL), pubkey(ALICE)),
                         "old way nostr:" + bech32.npub(pubkey(CAROL)))
        alice.post_status("bob has an inbox nostr:" + bech32.npub(pubkey(BOB)),
                          visibility="direct")
        self.assertEqual(pool.published[-1]["kind"], dm.GIFT_WRAP)  # Bob: NIP-17

    def test_direct_messages_through_a_remote_signer(self):
        """Stage N4: the seal made and the wraps opened by the remote signer (NIP-46's
        nip44_encrypt / nip44_decrypt): the key never comes to fedtail."""
        pool, _ev = world()
        bunker = FakeBunker(pool, user=ALICE, remote=21)
        bob = self.logged_in(pool, BOB)
        with tempfile.TemporaryDirectory() as d:
            api = client(pool)
            api.use(data_dir=d)
            api.login_with(bunker.url)
            api.post_status("via bunker nostr:" + bech32.npub(pubkey(BOB)),
                            visibility="direct")
            self.assertIn("nip44_encrypt", bunker.calls)
            got = bob.conversations()
            self.assertIn("via bunker", got[0]["last_status"]["content"])
            bob.post_status("ok", visibility="direct",
                            in_reply_to_id=got[0]["last_status"]["id"])
            api._dm_asked = 0
            api._dms, api._dm_wraps = {}, set()
            texts = [c["last_status"]["content"] for c in api.conversations()]
            self.assertIn("nip44_decrypt", bunker.calls)
            self.assertTrue(any("ok" in t for t in texts))

    def test_my_lists_on_the_relays(self):
        """Stage N5 (NIP-51): mutes (10000), bookmarks (10003), follow sets (30000) as
        lists — new entries private (encrypted to me), public ones read too; with
        nostr.private_lists = false they go as public tags."""
        from fedtail.protocols.nostr import nip44, sets
        pool, ev = world()
        api = self.logged_in(pool)

        def mine(kind):
            return [e for e in pool.published if e["kind"] == kind][-1]

        def private(e):
            ck = nip44.conversation_key(secret(ALICE), pubkey(ALICE))
            return json.loads(nip44.decrypt(e["content"], ck)) if e["content"] else []
        # a mute: kept here and in my list, privately
        api.mute(pubkey(BOB))
        m = mine(sets.MUTES)
        self.assertNotIn(["p", pubkey(BOB)], m["tags"])
        self.assertIn(["p", pubkey(BOB)], private(m))
        api.mute(pubkey(BOB), on=False)
        self.assertEqual(private(mine(sets.MUTES)), [])
        # a mute another client of mine published, publicly: Carol hidden here too
        pool.note(ALICE, "", int(time.time()) + 5, kind=sets.MUTES,
                  tags=[["p", pubkey(CAROL)]])
        api._set_cache().clear()
        self.assertTrue(api.relationship(pubkey(CAROL))["muting"])
        ctx = api.context(ev["a2"]["id"])
        self.assertNotIn(ev["c1"]["id"], [s["id"] for s in ctx["descendants"]])
        self.assertIn(pubkey(CAROL), [a["id"] for a in api.mutes()])
        api.mute(pubkey(CAROL), on=False)  # out of the public part too
        self.assertNotIn(["p", pubkey(CAROL)], mine(sets.MUTES)["tags"])
        # bookmarks
        st = api.bookmark(ev["a1"]["id"])
        self.assertTrue(st["bookmarked"])
        api.bookmark(ev["a2"]["id"])
        self.assertIn("e", [t[0] for t in private(mine(sets.BOOKMARKS))])
        self.assertEqual([s["id"] for s in api.bookmarks()], [ev["a2"]["id"], ev["a1"]["id"]])
        self.assertEqual([s["id"] for s in api.bookmarks(max_id=ev["a2"]["id"])],
                         [ev["a1"]["id"]])
        self.assertTrue(api.status(ev["a1"]["id"])["bookmarked"])
        api.bookmark(ev["a1"]["id"], on=False)
        self.assertEqual([s["id"] for s in api.bookmarks()], [ev["a2"]["id"]])
        # lists
        lst = api.create_list("Friends")
        self.assertEqual([x["title"] for x in api.lists()], ["Friends"])
        api.list_add(lst["id"], pubkey(BOB))
        self.assertEqual([a["id"] for a in api.list_accounts(lst["id"])], [pubkey(BOB)])
        s30000 = mine(sets.FOLLOW_SET)
        self.assertEqual(events.tag_value(s30000, "title"), "Friends")
        self.assertIn(["p", pubkey(BOB)], private(s30000))
        got = api.list_timeline(lst["id"])
        self.assertTrue(got and all((x.get("reblog") or x)["account"]["id"] == pubkey(BOB)
                                    or x["account"]["id"] == pubkey(BOB) for x in got))
        api.update_list(lst["id"], "Pals", False)
        self.assertEqual([x["title"] for x in api.lists()], ["Pals"])
        self.assertEqual([a["id"] for a in api.list_accounts(lst["id"])], [pubkey(BOB)])
        api.list_remove(lst["id"], pubkey(BOB))
        self.assertEqual(api.list_accounts(lst["id"]), [])
        api.delete_list(lst["id"])
        api._set_cache().clear()
        self.assertEqual(api.lists(), [])
        # public, when asked so
        api.cfg["private_lists"] = False
        api.bookmark(ev["a1"]["id"])
        self.assertIn(ev["a1"]["id"], [t[1] for t in mine(sets.BOOKMARKS)["tags"]])

    def test_channels(self):
        """Stage N5: lanes that live somewhere — a relay's feed, my relay set (NIP-51),
        a community's approved posts (NIP-72), a group (NIP-29) — through the core's
        channel:<name> source (a list's timeline)."""
        from fedtail.core import sources
        from fedtail.protocols.nostr import bech32 as b32
        from fedtail.protocols.nostr import channels
        pool, _ev = world()
        other = "wss://other.test"
        far = pool.note(CAROL, "on the other relay", T0 - 10, relays=(other,))
        api = self.logged_in(pool)
        got = api.list_timeline("channel:relay:" + other)
        self.assertEqual([s["id"] for s in got], [far["id"]])
        src = sources.prefixed_source(api, "channel:relay:" + other)
        self.assertEqual([s["id"] for s in src.fetch(limit=10)], [far["id"]])
        # my relay set
        pool.note(ALICE, "", int(time.time()) + 3, kind=channels.RELAY_SET,
                  tags=[["d", "far"], ["title", "Far away"], ["relay", other]])
        self.assertEqual([s["id"] for s in api.list_timeline("channel:relays:far")],
                         [far["id"]])
        self.assertEqual(api.relay_sets()[0]["relays"], [other])
        # a community: Bob owns it, Carol moderates
        addr = f"34550:{pubkey(BOB)}:tea"
        pool.note(BOB, "", T0 - 300, kind=channels.COMMUNITY,
                  tags=[["d", "tea"], ["p", pubkey(CAROL), "", "moderator"]])
        ok = pool.note(ALICE, "approved post", T0 - 50, kind=events.COMMENT,
                       tags=[["A", addr], ["a", addr], ["K", "34550"], ["k", "34550"]])
        meh = pool.note(MALLORY, "spam", T0 - 40, tags=[["a", addr]])
        pool.note(CAROL, json.dumps(ok), T0 - 30, kind=channels.APPROVAL,
                  tags=[["a", addr], ["e", ok["id"]], ["p", pubkey(ALICE)]])
        name = b32.naddr(channels.COMMUNITY, pubkey(BOB), "tea")
        for arg in (addr, name):
            got = api.list_timeline("channel:community:" + arg)
            self.assertEqual([s["id"] for s in got], [ok["id"]])
        api.cfg["community_unapproved"] = True
        got = api.list_timeline("channel:community:" + addr)
        self.assertEqual({s["id"] for s in got}, {ok["id"], meh["id"]})
        # a group on its relay
        g = "wss://groups.test"
        chat = pool.note(BOB, "hi group", T0 - 20, kind=events.GROUP_CHAT,
                         tags=[["h", "tea-club"]], relays=(g,))
        thread = pool.note(CAROL, "long talk", T0 - 15, kind=events.GROUP_THREAD,
                           tags=[["h", "tea-club"], ["title", "Oolong"]], relays=(g,))
        pool.note(CAROL, "elsewhere", T0 - 14, kind=events.GROUP_CHAT,
                  tags=[["h", "coffee"]], relays=(g,))
        got = api.list_timeline(f"channel:group:{g}'tea-club")
        self.assertEqual([s["id"] for s in got], [thread["id"], chat["id"]])
        self.assertEqual(got[0]["friendica"]["title"], "Oolong")
        with self.assertRaises(ApiError):
            api.list_timeline("channel:nothing:x")

    def test_places(self):
        """The places I belong to (NIP-51 10004, 10009, 10005) as lists and circles:
        joined by a list named with the address, left by deleting it; a post into a
        community (NIP-22 scope), a group (only on its relay; a title: a thread) or a
        public chat (NIP-28); answers that keep their place; a comment under an
        article (NIP-22, not a kind 1)."""
        from fedtail.protocols.nostr import bech32 as b32
        from fedtail.protocols.nostr import channels
        pool, ev = world()
        api = self.logged_in(pool)
        addr = f"34550:{pubkey(BOB)}:tea"
        pool.note(BOB, "", T0 - 300, kind=channels.COMMUNITY,
                  tags=[["d", "tea"], ["name", "Tea lovers"], ["relay", "wss://tea.test"]])
        g = "wss://groups.test"
        made = pool.note(CAROL, json.dumps({"name": "first"}), T0 - 300,
                         kind=events.CHAT_CREATE)
        pool.note(CAROL, json.dumps({"name": "Night owls"}), T0 - 200, kind=events.CHAT_META,
                  tags=[["e", made["id"]]])
        pool.note(MALLORY, json.dumps({"name": "hijacked"}), T0 - 100,
                  kind=events.CHAT_META, tags=[["e", made["id"]]])
        # joined: by a list named with each one's address
        api.create_list(b32.naddr(channels.COMMUNITY, pubkey(BOB), "tea"))
        api.create_list("groups.test'tea-club")
        api.create_list(b32.nevent(made["id"], [RELAY], pubkey(CAROL)))
        api.create_list("Friends")  # a list as before
        titles = {x["id"]: x["title"] for x in api.lists()}
        self.assertEqual(titles["channel:community:" + addr], "🏘 Tea lovers")
        self.assertEqual(titles[f"channel:group:{g}'tea-club"], "👥 tea-club")
        self.assertEqual(titles["channel:chat:" + made["id"]], "💬 Night owls")
        self.assertIn("Friends", titles.values())
        self.assertEqual(len(api.circles()), 3)
        from fedtail.protocols.nostr.api import capabilities
        self.assertTrue(capabilities().has("circle_visibility"))
        self.assertTrue(capabilities().has("circles"))
        # into the community: a comment scoped to it, on its relay too
        st = api.post_status("hello tea", circle="channel:community:" + addr)
        top = api._by_ref(st["id"])
        self.assertEqual(top["kind"], events.COMMENT)
        self.assertIn(["A", addr, "wss://tea.test"], top["tags"])
        self.assertIn(["K", "34550"], top["tags"])
        self.assertIn(top["id"], {e["id"] for e in pool.on["wss://tea.test"]})
        self.assertEqual([s["id"] for s in api.list_timeline("channel:community:" + addr)],
                         [top["id"]])  # mine: shown while it waits for approval
        # an answer in it keeps the community as its root
        ans = api._by_ref(api.post_status("me too", in_reply_to_id=top["id"])["id"])
        self.assertEqual(ans["kind"], events.COMMENT)
        self.assertIn(["A", addr, "wss://tea.test"], ans["tags"])
        self.assertIn(["e", top["id"], top["_relay"], pubkey(ALICE)], ans["tags"])
        self.assertIn(["k", "1111"], ans["tags"])
        # into the group: on its relay only
        chat = api._by_ref(api.post_status("hi all",
                                           circle=f"channel:group:{g}'tea-club")["id"])
        self.assertEqual((chat["kind"], events.tag_value(chat, "h")),
                         (events.GROUP_CHAT, "tea-club"))
        where = [r for r, evs in pool.on.items() if chat["id"] in {e["id"] for e in evs}]
        self.assertEqual(where, [g])
        thread = api._by_ref(api.post_status("long words", title="Oolong",
                                             circle=f"channel:group:{g}'tea-club")["id"])
        self.assertEqual((thread["kind"], events.tag_value(thread, "title")),
                         (events.GROUP_THREAD, "Oolong"))
        under = api._by_ref(api.post_status("answer", in_reply_to_id=thread["id"])["id"])
        self.assertEqual((under["kind"], events.tag_value(under, "h")),
                         (events.COMMENT, "tea-club"))
        self.assertEqual([r for r, evs in pool.on.items()
                          if under["id"] in {e["id"] for e in evs}], [g])
        quoted = api._by_ref(api.post_status("yes", in_reply_to_id=chat["id"])["id"])
        self.assertEqual(quoted["kind"], events.GROUP_CHAT)
        self.assertIn(["q", chat["id"], g, pubkey(ALICE)], quoted["tags"])
        # into the public chat, and an answer there
        said = api._by_ref(api.post_status("hoot", circle="channel:chat:" + made["id"])["id"])
        self.assertEqual(said["kind"], events.CHAT_MSG)
        self.assertEqual(events.thread_refs(said)[0], made["id"])
        got = api.list_timeline("channel:chat:" + made["id"])
        self.assertEqual([s["id"] for s in got], [said["id"]])
        back = api._by_ref(api.post_status("hoot hoot", in_reply_to_id=said["id"])["id"])
        self.assertEqual(back["kind"], events.CHAT_MSG)
        self.assertEqual(events.thread_refs(back), (made["id"], said["id"]))
        # a comment under an article, not a note
        art = pool.note(BOB, "# Long", T0 - 90, kind=events.ARTICLE,
                        tags=[["d", "long"], ["title", "Long"]])
        c = api._by_ref(api.post_status("nice", in_reply_to_id=art["id"])["id"])
        a_addr = f"30023:{pubkey(BOB)}:long"
        self.assertEqual(c["kind"], events.COMMENT)
        self.assertIn(["A", a_addr, RELAY], c["tags"])
        self.assertIn(["K", "30023"], c["tags"])
        self.assertIn(["e", art["id"], RELAY, pubkey(BOB)], c["tags"])
        # a note still answered by a note
        n = api._by_ref(api.post_status("ok", in_reply_to_id=ev["a1"]["id"])["id"])
        self.assertEqual(n["kind"], events.NOTE)
        # the editor's chooser names them as places, not circles
        from types import SimpleNamespace as NS

        from fedtail.frontends.common import compose
        view = NS(supports=lambda f: True, circles=[
            NS(ref=NS(id=c["id"]), title=c["title"]) for c in api.circles()])
        self.assertIn(("circle:channel:community:" + addr, "Into 🏘 Tea lovers"),
                      compose.circle_choices(view))
        # left
        api.delete_list(f"channel:group:{g}'tea-club")
        api.delete_list("channel:chat:" + made["id"])
        self.assertEqual([x["id"] for x in api.circles()], ["channel:community:" + addr])

    def test_pow_reposts_and_protected(self):
        """NIP-13: work of nostr.pow bits on what I publish, and the work a refusing relay
        asks (\"pow: …\") done and sent again; NIP-18: an article reposted as kind 16
        with k and a; NIP-70: a protected event's repost carries no copy of it."""
        pool, ev = world()
        api = self.logged_in(pool)
        self.assertEqual(events.pow_bits("0" * 4 + "f" * 60), 16)
        self.assertEqual(events.pow_bits("1" + "0" * 63), 3)
        from fedtail.protocols.nostr.api import _pow_asked
        self.assertEqual(_pow_asked("pow: difficulty 26 is less than 30"), 30)  # NIP-01's
        self.assertEqual(_pow_asked("pow: difficulty 10 is required"), 10)
        self.assertEqual(_pow_asked("blocked: 30 posts a minute"), 0)
        api.cfg["pow"] = 8
        api.post_status("worked for")
        got = pool.published[-1]
        self.assertGreaterEqual(events.pow_bits(got["id"]), 8)
        self.assertEqual(events.tags_of(got, "nonce")[0][2], "8")
        api.cfg["pow"] = 0
        real_ok = pool.ok
        pool.ok = lambda e: real_ok(e) and events.pow_bits(e["id"]) >= 10
        real_publish = pool.publish

        def asking(e, relays, timeout=None):
            said = real_publish(e, relays, timeout)
            return {r: (ok, w if ok else "pow: difficulty 10 is required")
                    for r, (ok, w) in said.items()}
        pool.publish = asking
        api.post_status("asked for")
        self.assertGreaterEqual(events.pow_bits(pool.published[-1]["id"]), 10)
        pool.ok, pool.publish = real_ok, real_publish
        art = api.post_status("an essay", title="Essay")
        api.reblog(art["id"])
        rep = pool.published[-1]
        self.assertEqual(rep["kind"], events.GENERIC_REPOST)
        self.assertEqual(events.tag_value(rep, "k"), str(events.ARTICLE))
        self.assertTrue(events.tag_value(rep, "a").startswith(f"{events.ARTICLE}:"))
        secret_note = events.make(secret(BOB), events.NOTE, "members only", [["-"]],
                                  created_at=T0)
        pool.put(secret_note)
        api.reblog(secret_note["id"])
        rep = pool.published[-1]
        self.assertEqual((rep["kind"], rep["content"]), (events.REPOST, ""))

    def test_edit_articles_not_notes(self):
        """An article (or event) of mine changed: published anew under its address; a
        note can't be (no edits in Nostr) — refused, and its menu offers no Edit."""
        from fedtail.protocols.mastodon import adapter
        pool, _ev = world()
        api = self.logged_in(pool)
        art = api.post_status("first words", title="My essay")
        note = api.post_status("a note")
        self.assertFalse(note["editable"])
        self.assertTrue(art["editable"])
        self.assertFalse(adapter.post(note).editable)
        self.assertEqual(api.status_source(art["id"])["text"], "first words")
        old = api._by_ref(art["id"])
        new = api.edit_status(art["id"], "better words #essay", "spoilers")
        ev = api._by_ref(new["id"])
        self.assertEqual(events.address(ev), events.address(old))
        self.assertGreater(ev["created_at"], old["created_at"])
        self.assertEqual(ev["content"], "better words #essay")
        self.assertIn(["content-warning", "spoilers"], ev["tags"])
        self.assertEqual(events.tag_value(ev, "title"), "My essay")
        self.assertEqual(events.tag_value(ev, "published_at"),
                         events.tag_value(old, "published_at"))
        with self.assertRaises(ApiError):
            api.edit_status(note["id"], "changed")

    def test_more_lists_and_reactions(self):
        """NIP-51's pins (10001), interests (10015), the mute list's words and threads
        (10000) as a filter and muted threads, bookmark sets (30003) as folders; NIP-25's
        "-" as a dislike; what I liked; who quoted a post (NIP-18)."""
        from fedtail.protocols.mastodon import adapter
        from fedtail.protocols.nostr import sets
        pool, ev = world()
        api = self.logged_in(pool)
        pool.note(ALICE, "", T0, kind=events.CONTACTS)
        mine = api.post_status("pin me")
        # pins: public, on my profile
        self.assertTrue(api.pin(mine["id"])["pinned"])
        self.assertEqual([s["id"] for s in api.pinned(pubkey(ALICE))], [mine["id"]])
        pins = [e for e in pool.published if e["kind"] == sets.PINS][-1]
        self.assertIn(mine["id"], [t[1] for t in pins["tags"]])  # public: others see it
        with self.assertRaises(ApiError):
            api.pin(ev["b1"]["id"])  # not mine
        api.pin(mine["id"], False)
        self.assertEqual(api.pinned(pubkey(ALICE)), [])
        # interests: a followed hashtag's notes come into Home
        tagged = pool.note(MALLORY, "about #oolong", int(time.time()) - 5,
                           tags=[["t", "oolong"]])
        self.assertNotIn(tagged["id"], [s["id"] for s in api.home()])
        api.follow_tag("#Oolong")
        self.assertEqual([t["name"] for t in api.followed_tags()], ["oolong"])
        self.assertIn(tagged["id"], [s["id"] for s in api.home()])
        api.follow_tag("oolong", False)
        self.assertEqual(api.followed_tags(), [])
        # the mute list's words and hashtags: one filter that hides
        self.assertEqual(api.filters(), [])
        f = api.create_filter("x", ["Spam", "#ads"])
        self.assertEqual(f["filter_action"], "hide")
        self.assertEqual({k["keyword"] for k in f["keywords"]}, {"spam", "#ads"})
        loud = pool.note(BOB, "buy SPAM now", int(time.time()) - 4)
        ad = pool.note(BOB, "nice #ads", int(time.time()) - 3, tags=[["t", "ads"]])
        fine = pool.note(BOB, "spammy is a word of its own", int(time.time()) - 2)
        got = {s["id"]: adapter.post(s) for s in api.account_statuses(pubkey(BOB))}
        self.assertTrue(got[loud["id"]].hidden)
        self.assertTrue(got[ad["id"]].hidden)
        self.assertFalse(got[fine["id"]].hidden)
        api.update_filter(sets.WORDS_FILTER, remove=["spam"])
        self.assertEqual([k["keyword"] for k in api.filters()[0]["keywords"]], ["#ads"])
        api.delete_filter(sets.WORDS_FILTER)
        self.assertEqual(api.filters(), [])
        # a muted thread: in the mute list, its mentions quiet
        hey = pool.note(BOB, "hey nostr:" + bech32.npub(pubkey(ALICE)), int(time.time()) - 1,
                        tags=[["p", pubkey(ALICE)]])
        api.follow(pubkey(BOB))
        self.assertIn(hey["id"], [n["status"]["id"] for n in api.notifications(["mention"])])
        self.assertTrue(api.mute_conversation(hey["id"])["muted"])
        self.assertNotIn(hey["id"],
                         [n["status"]["id"] for n in api.notifications(["mention"])])
        # bookmark sets as folders
        folder = api.create_bookmark_folder("Recipes")
        self.assertEqual(api.bookmark_folders(), [{"id": folder["id"], "name": "Recipes",
                                                   "emoji": None}])
        api.bookmark(ev["a1"]["id"], True, folder=folder["id"])
        api.bookmark(ev["a2"]["id"], True)
        self.assertEqual([s["id"] for s in api.bookmarks(folder=folder["id"])],
                         [ev["a1"]["id"]])
        self.assertEqual(len(api.bookmarks()), 2)
        api.bookmark(ev["a1"]["id"], False)
        self.assertEqual(api.bookmarks(folder=folder["id"]), [])
        api.delete_bookmark_folder(folder["id"])
        self.assertEqual(api.bookmark_folders(), [])
        # a dislike, counted; who disliked
        st = api.dislike(ev["b1"]["id"])
        p = adapter.post(st)
        self.assertEqual((p.dislikes, p.disliked), (1, True))
        self.assertEqual([a["id"] for a in api.disliked_by(ev["b1"]["id"])[0]],
                         [pubkey(ALICE)])
        st = api.dislike(ev["b1"]["id"], False)
        self.assertEqual(adapter.post(st).dislikes, 0)
        # what I liked, the last first, page by page
        api.favourite(ev["a1"]["id"])
        pool.note(ALICE, "+", int(time.time()) + 5, kind=events.REACTION,  # a later one
                  tags=[["e", ev["a2"]["id"]], ["p", pubkey(ALICE)]])
        self.assertEqual([s["id"] for s in api.favourites(limit=1)], [ev["a2"]["id"]])
        nxt = api.favourites_next
        self.assertEqual([s["id"] for s in api.favourites(limit=1, max_id=nxt)],
                         [ev["a1"]["id"]])
        # who quoted a post
        q = api.post_status("look", quoted_status_id=ev["a1"]["id"])
        self.assertEqual([s["id"] for s in api.quotes(ev["a1"]["id"])[0]], [q["id"]])

    def test_zaps(self):
        """Stage N6: zap receipts (NIP-57) counted into one "⚡<sats>" reaction; a zap
        sent (nostr.zaps) by reacting ⚡ — an invoice from the author's Lightning
        address with my zap request in it, paid by my wallet over NIP-47; the wallet's
        address kept in a file of the profile's, never in the log."""
        import logging

        from fedtail.protocols.nostr import nip04, zaps
        pool, ev = world()
        pool.note(BOB, json.dumps({"name": "bob", "lud16": "bob@ln.test"}), T0 - 400,
                  kind=events.PROFILE)
        req = events.make(secret(CAROL), events.ZAP_REQUEST, "",
                          [["e", ev["a2"]["id"]], ["p", pubkey(ALICE)], ["amount", "2100000"]])
        pool.note(40, "", T0 - 10, kind=events.ZAP_RECEIPT,
                  tags=[["e", ev["a2"]["id"]], ["p", pubkey(ALICE)],
                        ["bolt11", "lnbc21u1pjunk"], ["description", json.dumps(req)]])
        pool.note(40, "", T0 - 9, kind=events.ZAP_RECEIPT,  # no zap request in it
                  tags=[["e", ev["a2"]["id"]], ["p", pubkey(ALICE)], ["bolt11", "lnbc100n1pj"]])
        pool.note(40, "", T0 - 8, kind=events.ZAP_RECEIPT,  # not the sum asked
                  tags=[["e", ev["a2"]["id"]], ["p", pubkey(ALICE)],
                        ["bolt11", "lnbc99u1pjunk"], ["description", json.dumps(req)]])
        pool.note(MALLORY, "", T0 - 7, kind=events.ZAP_RECEIPT,  # not her wallet's
                  tags=[["e", ev["a2"]["id"]], ["p", pubkey(ALICE)],
                        ["bolt11", "lnbc21u1pjunk"], ["description", json.dumps(req)]])
        pool.note(ALICE, json.dumps({"name": "alice", "lud16": "alice@ln.test"}), T0 - 400,
                  kind=events.PROFILE)

        class Wallet:  # her Lightning address: its receipts are signed by key 40
            def get(self, u, timeout=None):
                assert u == "https://ln.test/.well-known/lnurlp/alice", u
                return _Json({"allowsNostr": True, "nostrPubkey": pubkey(40)})
        api = self.logged_in(pool)
        api.session, api.web_background = Wallet(), False
        st = api.status(ev["a2"]["id"])  # her wallet's key not known yet: none counted
        self.assertFalse([r for r in st.get("emoji_reactions") or ()
                          if r["name"].startswith("⚡")])
        api._web_drain()
        api._counted.clear()
        st = api.status(ev["a2"]["id"])
        chip = [r for r in st.get("emoji_reactions") or () if r["name"].startswith("⚡")]
        self.assertEqual(chip, [{"name": "⚡2.1k", "count": 1, "me": False,
                                 "zap_sats": 2100}])
        zapped = [n for n in api.notifications(["favourite"]) if n.get("emoji", "")[:1] == "⚡"]
        self.assertEqual([(n["account"]["id"], n["emoji"], n["status"]["id"]) for n in zapped],
                         [(pubkey(CAROL), "⚡2.1k", ev["a2"]["id"])])  # the checked one
        self.assertEqual(zaps.invoice_sats("lnbc2500u1pvjluezpp5"), 250000)
        # sending: off by default
        with self.assertRaises(ApiError):
            api.react_status(ev["b1"]["id"], "⚡")
        api.cfg["zaps"] = True
        wallet_key = 41
        url = (f"nostr+walletconnect://{pubkey(wallet_key)}?relay=wss://wallet.test"
               f"&secret={secret(42)}")
        paid = []

        def wallet(e):  # the wallet service: pays and answers
            if e["kind"] != zaps.NWC_REQUEST:
                return
            body = json.loads(nip04.decrypt(e["content"], secret(wallet_key), e["pubkey"]))
            paid.append(body["params"]["invoice"])
            answer = events.make(secret(wallet_key), zaps.NWC_RESPONSE, nip04.encrypt(
                json.dumps({"result_type": "pay_invoice", "result": {"preimage": "ab"}}),
                secret(wallet_key), e["pubkey"]), [["p", e["pubkey"]], ["e", e["id"]]])
            pool.put(answer, "wss://wallet.test")
            for w in list(pool.watches):
                w.deliver(answer)
        pool.on_publish.append(wallet)
        asked = []

        class Ln:
            def get(self, u, timeout=None):
                asked.append(u)
                if u == "https://ln.test/.well-known/lnurlp/bob":
                    return _Json({"callback": "https://ln.test/cb", "allowsNostr": True,
                                  "nostrPubkey": pubkey(40), "minSendable": 1000,
                                  "maxSendable": 10 ** 9})
                if u.startswith("https://ln.test/cb?"):  # an invoice for the sum asked
                    from urllib.parse import parse_qs, urlsplit
                    msats = int(parse_qs(urlsplit(u).query)["amount"][0])
                    return _Json({"pr": f"lnbc{msats // 100}n1pjunk"})
                raise AssertionError(u)
        api.session = Ln()
        with tempfile.TemporaryDirectory() as d:
            api.use(data_dir=d)
            with self.assertRaises(ApiError):  # no wallet yet
                api.react_status(ev["b1"]["id"], "⚡")
            with self.assertLogs(level=logging.DEBUG) as logs:
                api.login_with(nsec(ALICE) + " " + url)
            kept = Path(d, zaps.WALLET_FILE)
            if os.name != "nt":  # Windows has no such mode bits
                self.assertEqual(kept.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(secret(42), "\n".join(logs.output))
            api.react_status(ev["b1"]["id"], "⚡")
        self.assertEqual(paid, ["lnbc210n1pjunk"])  # 21 sats
        from urllib.parse import parse_qs, urlsplit
        q = parse_qs(urlsplit(asked[-1]).query)
        self.assertEqual(q["amount"], ["21000"])
        zr = json.loads(q["nostr"][0])
        self.assertTrue(events.valid(zr, True))
        self.assertEqual((zr["kind"], zr["pubkey"]), (events.ZAP_REQUEST, pubkey(ALICE)))
        self.assertIn(["e", ev["b1"]["id"]], zr["tags"])
        lnurl = events.tag_value(zr, "lnurl")  # NIP-57: the address it was asked at
        self.assertEqual(bech32.decode(lnurl), ("lnurl", b"https://ln.test/.well-known/lnurlp/bob"))
        with self.assertRaises(ApiError):
            api.react_status(ev["b1"]["id"], "⚡", on=False)
        # a sum chosen (⚡100: the reaction page's button), a zap to a person
        with tempfile.TemporaryDirectory() as d2:
            api.use(data_dir=d2)
            zaps.save_wallet(d2, zaps.parse_wallet(url))
            api.react_status(ev["b1"]["id"], "⚡100")
            self.assertEqual(parse_qs(urlsplit(asked[-1]).query)["amount"], ["100000"])
            asked.clear()
            api.zap_account(pubkey(BOB), 21)
        zr = json.loads(parse_qs(urlsplit(asked[-1]).query)["nostr"][0])
        self.assertEqual([t[0] for t in zr["tags"] if t[0] in ("e", "p")], ["p"])
        self.assertEqual(len(paid), 3)

    def test_a_long_gap_is_filled_whole(self):
        """A relay gives the newest 500 only: the older posts of a longer gap were never
        seen, the next question starting after the newest."""
        pool, _ev = world()
        first = pool.note(ALICE, "the last seen", T0 + 1000)
        made = [pool.note(ALICE, f"n{i}", T0 + 1001 + i // 3) for i in range(700)]
        api = self.logged_in(pool)
        page = api.home(limit=1000, min_id=first["id"])
        self.assertLessEqual({e["id"] for e in made}, {s["id"] for s in page})
        got, at = [], first["id"]  # …and by pages, as the core goes, without gaps
        while True:
            n = len(pool.asked)
            page = api.home(limit=200, min_id=at)
            if not page:
                break
            got += page
            at = page[0]["id"]
        self.assertEqual({s["id"] for s in got}, {e["id"] for e in made})
        self.assertLess(n, 60)

    def test_a_long_gap_at_a_relay_with_a_limit_of_its_own(self):
        """It gives 100 at most, whatever is asked, and says nothing of it."""
        pool, _ev = world()
        first = pool.note(ALICE, "the last seen", T0 + 1000)
        made = [pool.note(ALICE, f"n{i}", T0 + 1001 + i // 3) for i in range(700)]
        api, real = self.logged_in(pool), pool.query
        with mock.patch.object(pool, "query", lambda fs, relays, **k: real(
                [dict(f, limit=min(100, f.get("limit", 100))) for f in fs], relays, **k)):
            page = api.home(limit=1000, min_id=first["id"])
        self.assertLessEqual({e["id"] for e in made}, {s["id"] for s in page})

    def test_a_site_names_no_relay_of_mine(self):
        """nostr.json of a stranger's site names my key and an address at home: it isn't
        my relay for that (mine are asked at any address)."""
        pool, _ev = world()
        api = self.logged_in(pool)
        with mock.patch("fedtail.protocols.nostr.api.nip05",
                        return_value=(api.me_key, ["ws://192.168.1.1"])):
            api.search("x@evil.example")
        self.assertFalse(api._own_relay("ws://192.168.1.1"))

    def test_a_long_gap_of_mentions(self):
        pool, _ev = world()
        first = pool.note(BOB, "hi", T0 + 1000, [["p", pubkey(ALICE)]])
        made = [pool.note(BOB, f"m{i}", T0 + 1001 + i, [["p", pubkey(ALICE)]])
                for i in range(400)]
        api = self.logged_in(pool)
        api.cfg["mentions_from"] = "all"
        got = api.notifications(["mention"], limit=500, min_id=first["id"])
        self.assertEqual({n["id"] for n in got}, {e["id"] for e in made})

    def test_a_wallets_silence_pays_no_second_time(self):
        """No answer isn't "not paid": said so, the request expires, and the next try is
        for the same invoice, which a wallet pays once."""
        pool, ev = world()
        pool.note(BOB, json.dumps({"name": "bob", "lud16": "bob@ln.test"}), T0 - 400,
                  kind=events.PROFILE)
        api, invoices, paid, answers = self.with_a_wallet(pool)
        for _n in range(2):
            with self.assertRaisesRegex(ApiError, "may have gone"):
                api.zap(ev["b1"]["id"], 21)
        api._zapping.add(f"{pubkey(BOB)} {ev['b1']['id']} 21000")  # pressed twice at once
        with self.assertRaisesRegex(ApiError, "being paid now"):
            api.zap(ev["b1"]["id"], 21)
        api._zapping.clear()
        answers.append({"error": {"message": "no route"}})  # not a word of the first try
        with self.assertRaisesRegex(ApiError, "no route"):
            api.zap(ev["b1"]["id"], 21)
        self.assertEqual(len(invoices), 1)
        answers[:] = [{"error": {"code": "OTHER", "message": "invoice already paid"}}]
        api.zap(ev["b1"]["id"], 21)  # it had gone: done, no second invoice
        self.assertEqual(paid, [invoices[0]] * 4)
        answers[:] = [{"error": {"message": "no money"}}]
        for _n in range(2):  # refused at the first try: nothing went, a new one each time
            with self.assertRaisesRegex(ApiError, "no money"):
                api.zap(ev["b1"]["id"], 21)
        self.assertEqual(paid[4:], invoices[1:])
        answers[:] = [{"result": {"preimage": "ab"}}]
        api.zap(ev["b1"]["id"], 21)
        api.zap(ev["b1"]["id"], 21)  # paid: one more is one more
        self.assertEqual(paid[6:], invoices[3:])
        self.assertEqual(len(invoices), 5)

    def test_what_already_paid_is(self):
        from fedtail.protocols.nostr.zaps import already_paid
        for text, want in (("invoice already paid", True), ("Invoice is already paid.", True),
                           ("ALREADY_PAID: it has already been paid", True),
                           ("already being paid", False), ("payment in progress", False),
                           ("not paid", False)):
            self.assertEqual(already_paid(ValueError(text)), want, text)

    def with_a_wallet(self, pool):
        """(api, the invoices asked, those paid, [what the wallet answers] — silent)."""
        from fedtail.protocols.nostr import nip04, zaps
        invoices, paid, answers = [], [], []

        class Ln:
            def get(self, u, timeout=None):
                if "/cb?" not in u:
                    return _Json({"callback": "https://ln.test/cb", "allowsNostr": True,
                                  "nostrPubkey": pubkey(40)})
                invoices.append(f"lnbc210n1p{'q' * (len(invoices) + 1)}")
                return _Json({"pr": invoices[-1]})

        def wallet(e):
            if e["kind"] != zaps.NWC_REQUEST:
                return
            self.assertGreater(int(events.tag_value(e, "expiration")), 0)
            paid.append(json.loads(nip04.decrypt(e["content"], secret(41),
                                                 e["pubkey"]))["params"]["invoice"])
            if answers:
                a = events.make(secret(41), zaps.NWC_RESPONSE, nip04.encrypt(
                    json.dumps(answers[0]), secret(41), e["pubkey"]),
                    [["p", e["pubkey"]], ["e", e["id"]]])
                for w in list(pool.watches):
                    w.deliver(a)
        pool.on_publish.append(wallet)
        api = self.logged_in(pool)
        api.session, api.cfg["zaps"] = Ln(), True
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        quick = mock.patch.object(zaps.pay, "__defaults__", (0.1,))
        quick.start()
        self.addCleanup(quick.stop)
        api.use(data_dir=d.name)
        zaps.save_wallet(d.name, zaps.parse_wallet(
            f"nostr+walletconnect://{pubkey(41)}?relay=wss://wallet.test"
            f"&secret={secret(42)}"))
        return api, invoices, paid, answers

    def test_polls(self):
        """Stage N3: a poll (NIP-88, kind 1068) made, read and voted in (kind 1018); a
        person's newest vote counts, a vote after the end doesn't."""
        pool, _ev = world()
        api = self.logged_in(pool)
        st = api.post_status("tea or coffee?", visibility="public",
                             poll={"options": ["tea", "coffee", " "], "expires_in": 3600})
        sent = pool.published[-1]
        self.assertEqual(sent["kind"], events.POLL)
        opts = events.poll_of(sent)["options"]
        self.assertEqual([o[1] for o in opts], ["tea", "coffee"])
        self.assertEqual(st["poll"]["options"][0], {"title": "tea", "votes_count": 0})
        self.assertFalse(st["poll"]["multiple"])
        self.assertTrue(st["poll"]["expires_at"])
        ends = events.poll_of(sent)["ends"]
        tea, coffee = opts[0][0], opts[1][0]
        # Bob votes tea, then changes his mind; Carol votes after the end
        pool.note(BOB, "", ends - 100, kind=events.POLL_ANSWER,
                  tags=[["e", sent["id"]], ["response", tea]])
        pool.note(BOB, "", ends - 50, kind=events.POLL_ANSWER,
                  tags=[["e", sent["id"]], ["response", coffee], ["response", tea]])
        pool.note(CAROL, "", ends + 10, kind=events.POLL_ANSWER,
                  tags=[["e", sent["id"]], ["response", tea]])
        p = api.poll(sent["id"])
        self.assertEqual([o["votes_count"] for o in p["options"]], [0, 1])  # single choice
        self.assertEqual((p["voters_count"], p["voted"]), (1, False))
        p = api.vote(sent["id"], [0])
        vote = pool.published[-1]
        self.assertEqual((vote["kind"], events.poll_answers(vote)),
                         (events.POLL_ANSWER, ([tea], sent["id"])))
        self.assertEqual((p["voted"], p["own_votes"], p["voters_count"]), (True, [0], 2))
        home = client(pool, pubkey(ALICE))
        got = home.account_statuses(pubkey(ALICE))
        self.assertTrue(any(s.get("poll") for s in got))  # polls come with the posts
        with self.assertRaises(ApiError):
            api.vote(sent["id"], [7])
        with self.assertRaises(ApiError):
            api.post_status("one?", visibility="public", poll={"options": ["only"]})
        # a poll counting on relays of its own (NIP-88's relay tags): the vote goes there
        theirs = pool.note(BOB, "where?", T0 - 30, kind=events.POLL,
                           tags=[["option", "a1", "here"], ["option", "b2", "there"],
                                 ["relay", "wss://polls.test"], ["endsAt", str(ends)]])
        api.vote(theirs["id"], [1])
        self.assertIn(pool.published[-1], pool.on["wss://polls.test"])

    def test_the_follow_list_keeps_everyone_else(self):
        pool, _ev = world()
        pool.note(ALICE, '{"wss://relay.test":{"read":true,"write":true}}', T0 - 1000,
                  kind=events.CONTACTS, tags=[["p", pubkey(BOB), "", "bob"]])
        api = self.logged_in(pool)
        self.assertEqual(api.my_follows(), [pubkey(BOB)])
        api.follow(pubkey(CAROL))
        sent = pool.published[-1]
        self.assertEqual(sent["kind"], events.CONTACTS)
        self.assertEqual(events.follows(sent), [pubkey(BOB), pubkey(CAROL)])
        self.assertIn(["p", pubkey(BOB), "", "bob"], sent["tags"])  # its petname kept
        self.assertIn("relay.test", sent["content"])
        api.follow(pubkey(BOB), on=False)
        self.assertEqual(events.follows(pool.published[-1]), [pubkey(CAROL)])
        # the relays have no list of mine now, or an older one: the one seen here is
        # built on, nobody dropped
        newest = pool.published[-1]
        pool.on["wss://relay.test"] = [e for e in pool.on["wss://relay.test"]
                                       if e["kind"] != events.CONTACTS]
        api.follow(pubkey(MALLORY))
        self.assertEqual(events.follows(pool.published[-1]), [pubkey(CAROL), pubkey(MALLORY)])
        pool.on["wss://relay.test"] = [e for e in pool.on["wss://relay.test"]
                                       if e["kind"] != events.CONTACTS] + [newest]
        api.follow(pubkey(BOB))
        self.assertEqual(events.follows(pool.published[-1]),
                         [pubkey(CAROL), pubkey(MALLORY), pubkey(BOB)])
        # no relay answers in full (silent, cut off): nothing sent
        pool.silent.add("wss://relay.test")
        n = len(pool.published)
        with self.assertRaises(ApiError):
            api.follow(pubkey(15))
        self.assertEqual(len(pool.published), n)

    def test_a_name_at_a_domain_shown_once_the_domain_confirms_it(self):
        pool, _ev = world()
        pool.note(BOB, json.dumps({"name": "bob", "nip05": "bob@bob.test"}), T0 - 400,
                  kind=events.PROFILE)
        pool.note(MALLORY, json.dumps({"name": "x", "nip05": "bob@bob.test"}), T0 - 400,
                  kind=events.PROFILE)
        asked = []

        class Site:
            def get(self, url, params=None, **_kw):
                asked.append((url, params))
                names = {"bob": pubkey(BOB)} if url.startswith("https://bob.test/") else {}

                class R:
                    ok = True

                    def json(self):
                        return {"names": names}
                return R()
        api = client(pool)
        api.session = Site()
        api.web_background = False
        for who in (BOB, MALLORY):  # before the domain is asked: the npub, for both
            self.assertTrue(api.account(pubkey(who))["acct"].startswith("npub1"))
        api._web_drain()
        self.assertEqual(asked[0], ("https://bob.test/.well-known/nostr.json", {"name": "bob"}))
        self.assertEqual(api.account(pubkey(BOB))["acct"], "bob@bob.test")
        self.assertTrue(api.account(pubkey(MALLORY))["acct"].startswith("npub1"))  # a claim
        n = len(asked)
        api.account(pubkey(BOB))
        api._web_drain()
        self.assertEqual(len(asked), n)  # kept a day: not asked again
        off = client(pool).use(cfg={"nostr": {"web_checks": False}})
        off.session, off.web_background = Site(), False
        self.assertTrue(off.account(pubkey(BOB))["acct"].startswith("npub1"))
        off._web_drain()
        self.assertEqual(len(asked), n)  # switched off: no site asked

    def test_my_relays_published_when_i_have_none(self):
        from fedtail.protocols.nostr import dm
        pool, _ev = world()
        pool.note(BOB, "", T0 - 400, kind=events.RELAYS, tags=[["r", RELAY]])
        new = self.logged_in(pool, 31)  # a new account: no profile, no follows, no lists
        new.post_status("hello", visibility="public")
        kinds = [e["kind"] for e in pool.published]
        self.assertEqual(kinds, [events.RELAYS, dm.DM_RELAYS, events.NOTE])
        self.assertEqual(pool.published[0]["tags"], [["r", RELAY]])
        self.assertEqual(pool.published[1]["tags"], [["relay", RELAY]])
        new.post_status("again", visibility="public")
        self.assertEqual(pool.published[-1]["kind"], events.NOTE)
        self.assertEqual(len(pool.published), 4)  # once
        bob = self.logged_in(pool, BOB)  # has a 10002: only the inbox comes
        bob.post_status("hi", visibility="public")
        self.assertEqual([e["kind"] for e in pool.published[4:]], [dm.DM_RELAYS, events.NOTE])
        # Alice has a past (a profile) but no 10002 on these relays: hers may be on
        # others — never replaced; the inbox is harmless
        alice = self.logged_in(pool)
        alice.post_status("hey", visibility="public")
        self.assertEqual([e["kind"] for e in pool.published[6:]], [dm.DM_RELAYS, events.NOTE])
        carol = self.logged_in(pool, CAROL)  # switched off: nothing but the post
        carol.cfg["publish_relays"] = False
        carol.post_status("hey", visibility="public")
        self.assertEqual([e["kind"] for e in pool.published[8:]], [events.NOTE])

    def test_taking_a_like_back_leaves_other_reactions(self):
        pool, ev = world()
        api = self.logged_in(pool)
        sid = ev["b1"]["id"]
        api.favourite(sid)
        like = pool.published[-1]
        api.react_status(sid, "🔥")
        fire = pool.published[-1]
        api.dislike(sid)
        api.favourite(sid, on=False)
        gone = pool.published[-1]
        self.assertEqual(gone["kind"], events.DELETION)
        self.assertEqual([t[1] for t in gone["tags"] if t[0] == "e"], [like["id"]])
        api.react_status(sid, "🔥", on=False)
        self.assertEqual([t[1] for t in pool.published[-1]["tags"] if t[0] == "e"],
                         [fire["id"]])

    def test_a_deleted_list_stays_deleted_and_only_signed_ones_are_kept(self):
        pool, _ev = world()
        api = self.logged_in(pool)
        lst = api.create_list("friends")
        api.list_add(lst["id"], pubkey(BOB))
        old = [e for e in pool.published if e["kind"] == sets.FOLLOW_SET][-1]
        api.delete_list(lst["id"])
        # a relay without the deletion still has the list; a new start, the same store
        pool.on["wss://relay.test"] = [e for e in pool.on["wss://relay.test"]
                                       if e["kind"] != events.DELETION]
        again = self.logged_in(pool)
        again._kv = api._kv
        self.assertNotIn(events.tag_value(old, "d"), again._my_sets(sets.FOLLOW_SET,
                                                                    strict=True))
        # with nostr.verify off a relay's unsigned "list of mine" isn't kept to sign anew
        loose = self.logged_in(pool)
        loose.pool.verify = False
        forged = dict(events.make(secret(ALICE), sets.MUTES, "", [["p", pubkey(CAROL)]],
                                  created_at=int(time.time()) + 10 ** 6), sig="00" * 64)
        pool.put(forged)
        loose._my_sets(sets.MUTES, fresh=True)
        self.assertIsNone(loose._kept_mine(sets.MUTES))
        pool.verify = True

    def test_the_profile_edited_whole(self):
        pool, _ev = world()
        api = self.logged_in(pool)
        put = []
        api.upload_media = lambda path, *a, **k: put.append(path) or {
            "url": f"https://media.test/{Path(path).name}"}
        api.update_credentials(avatar="/x/me.png", header="/x/sky.jpg", fields=[
            ("Website", "https://alice.test"), ("⚡", "alice@ln.test"), ("", "")])
        prof = json.loads(pool.published[-1]["content"])
        self.assertEqual(put, ["/x/me.png", "/x/sky.jpg"])
        self.assertEqual((prof["picture"], prof["banner"], prof["website"], prof["lud16"]),
                         ("https://media.test/me.png", "https://media.test/sky.jpg",
                          "https://alice.test", "alice@ln.test"))
        src = api.me()["source"]  # the editor gets what was typed, not the HTML shown
        self.assertEqual(src["fields"], [{"name": "Website", "value": "https://alice.test"},
                                         {"name": "⚡", "value": "alice@ln.test"}])
        api.update_credentials(fields=[("Website", "https://alice.test")])
        self.assertNotIn("lud16", json.loads(pool.published[-1]["content"]))  # taken out
        n = len(pool.published)
        with self.assertRaises(ApiError):  # Nostr has no such field: said, nothing sent
            api.update_credentials(fields=[("Pronouns", "she")])
        self.assertEqual(len(pool.published), n)

    def test_reactions_to_articles_and_custom_emoji(self):
        pool, _ev = world()
        art = pool.note(BOB, "# long", T0 - 50, kind=events.ARTICLE, tags=[["d", "essay"]])
        pool.note(CAROL, ":party:", T0 - 40, kind=events.REACTION,
                  tags=[["e", art["id"]], ["p", pubkey(BOB)],
                        ["emoji", "party", "https://emoji.test/party.png"]])
        api = self.logged_in(pool)
        st = api.status(art["id"])
        party = [r for r in st.get("emoji_reactions") or () if r["name"] == "party"]
        self.assertEqual(party[0].get("url"), "https://emoji.test/party.png")
        api.favourite(art["id"])
        like = pool.published[-1]
        self.assertIn(f"{events.ARTICLE}:{pubkey(BOB)}:essay",
                      [t[1] for t in like["tags"] if t[0] == "a"])

    def test_a_site_with_an_odd_answer(self):
        from fedtail.protocols.nostr.api import nip05

        class Odd:
            def get(self, *_a, **_k):
                class R:
                    ok = True

                    def json(self):
                        return {"names": ["not", "a", "dict"], "relays": 5}
                return R()
        self.assertEqual(nip05("bob@bob.test", Odd()), (None, []))

    def test_lists_and_profile_never_rebuilt_from_a_partial_answer(self):
        pool, _ev = world()
        pool.note(ALICE, json.dumps({"name": "alice", "picture": "https://pic.test/a.png",
                                     "lud16": "a@ln.test"}), T0 - 400, kind=events.PROFILE)
        pool.note(ALICE, "", T0 - 800, kind=sets.MUTES,
                  tags=[["p", pubkey(BOB)], ["word", "spoiler"]])
        api = self.logged_in(pool)
        api.account(pubkey(ALICE))  # (the app shows my own at the start)
        self.assertEqual(api._people_in(sets.MUTES), [pubkey(BOB)])
        # the relays forget both: the versions seen here are built on
        pool.on["wss://relay.test"] = [e for e in pool.on["wss://relay.test"]
                                       if e["kind"] not in (events.PROFILE, sets.MUTES)]
        api.mute(pubkey(CAROL))
        mutes = pool.published[-1]
        self.assertEqual(mutes["kind"], sets.MUTES)
        self.assertIn(["word", "spoiler"], mutes["tags"] + (api._private(mutes) or []))
        self.assertEqual(set(api._people_in(sets.MUTES)), {pubkey(BOB), pubkey(CAROL)})
        pool.on["wss://relay.test"] = [e for e in pool.on["wss://relay.test"]
                                       if e["kind"] != events.PROFILE]
        api.update_credentials(note="hello")
        prof = json.loads(pool.published[-1]["content"])
        self.assertEqual((prof["picture"], prof["lud16"], prof["about"]),
                         ("https://pic.test/a.png", "a@ln.test", "hello"))
        # silent relays: nothing at all is sent
        pool.silent.add("wss://relay.test")
        api._set_cache().clear()
        n = len(pool.published)
        for change in (lambda: api.update_credentials(note="x"),
                       lambda: api._toggle(sets.MUTES, "", ["p", pubkey(MALLORY)], True)):
            with self.assertRaises(ApiError):
                change()
        self.assertEqual(len(pool.published), n)

    def test_a_remote_signer(self):
        pool, ev = world()
        bunker = FakeBunker(pool, user=ALICE, remote=21)
        with tempfile.TemporaryDirectory() as d:
            api = client(pool)
            api.use(data_dir=d)
            api.login_with(bunker.url)
            self.assertEqual(api.me_key, pubkey(ALICE))
            self.assertEqual(bunker.calls, ["connect", "get_public_key"])
            kept = Path(d, "nostr_signer.json")
            if os.name != "nt":  # Windows has no such mode bits
                self.assertEqual(kept.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(secret(ALICE), kept.read_text())  # her key stays there
            self.assertEqual(self.keys.keys, {})
            again = NostrApi("nostr:", pubkey(ALICE), pool=pool).use(
                cfg={"nostr": {"relays": [RELAY]}}, data_dir=d)
            self.assertEqual(again.signer().kind, "bunker")
            again.post_status("signed afar", visibility="public",
                              in_reply_to_id=ev["a2"]["id"])
            sent = pool.published[-1]
            self.assertEqual((sent["pubkey"], sent["content"]), (pubkey(ALICE), "signed afar"))
            self.assertTrue(events.valid(sent, True))
        with self.assertRaises(ValueError) as e:
            client(pool).login_with(bunker.url.replace("s3cret", "wrong"))
        self.assertEqual(e.exception.args[0], "signer")


class AddAccountTest(unittest.TestCase):
    """ "Add an account…" takes an address as well as a name: a relay typed there
    ("wss://relay.zclan.net" — "won't do", 17.12) makes a profile and goes on."""

    def test_an_address_or_a_name(self):
        from fedtail.core.profiles import new_profile
        npub = bech32.npub(pubkey(ALICE))
        self.assertEqual(new_profile("work", taken=()), ("work", ""))
        self.assertEqual(new_profile("wss://relay.zclan.net", taken=()),
                         ("nostr", "wss://relay.zclan.net"))
        self.assertEqual(new_profile(npub + " wss://a.test", taken={"nostr"}),
                         ("nostr2", npub + " wss://a.test"))
        self.assertEqual(new_profile("social.example", taken=()),
                         ("social", "social.example"))
        for bad in ("", "work", "две слова"):
            with self.assertRaises(ValueError):
                new_profile(bad, taken={"work"})

    def test_the_address_waits_for_the_login_window(self):
        import os
        from unittest import mock

        from fedtail.core import paths, profiles
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"XDG_DATA_HOME": d, "XDG_CONFIG_HOME": d}):
            profiles.put_login_address("nostr", "nostr wss://a.test")
            where = paths.resolve("nostr")
            self.assertEqual(profiles.take_login_address(where), "nostr wss://a.test")
            self.assertEqual(profiles.take_login_address(where), "")  # once
            # a seed phrase (and a wallet's secret after it) is never written down
            words = ("leader monkey parrot ring guide accident before fence cannon height "
                     "naive bean")
            for secret_text in (words, words + " nostr+walletconnect://" + "a" * 64 +
                                "?relay=wss://w.test&secret=" + "b" * 64,
                                "nostr+walletconnect://x?relay=wss://w.test&secret=s"):
                profiles.put_login_address("nostr", secret_text)
                self.assertEqual(profiles.take_login_address(where), "", secret_text)


class AccountTest(unittest.TestCase):
    """A whole Nostr account through the core: logged in with an npub and a relay, a
    person followed without a key, their posts in Home after a round."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_login_follow_read(self):
        from fedtail.core import config, paths
        from fedtail.core.app import Core
        pool, ev = world()
        pool.note(CAROL, json.dumps({"name": "carol"}), T0 - 500, kind=events.PROFILE)
        cfg, _ = config.load(self.tmp / "c.toml")
        cfg["feed"]["first_run_mark_read"] = False
        p = paths.resolve("n", config=str(self.tmp / "c.toml"), data=str(self.tmp / "d"))
        core = Core(cfg, p)  # no test's client: the account's own, by its address
        from fedtail.core import proto
        real = proto.client_at
        proto.client_at = lambda server: (NostrApi if not str(server).startswith("nostr:")
                                          else _Bound(pool))
        self.addCleanup(setattr, proto, "client_at", real)
        self.addCleanup(core.shutdown)
        me = pubkey(CAROL)
        url = core.begin_login(bech32.npub(me) + " " + RELAY).result(10)
        self.assertEqual(url, "")  # nothing to allow in a browser
        self.assertIn(RELAY, config.load(p.config_file)[0]["nostr"]["relays"])  # kept
        got = core.finish_login(core.NO_CODE).result(10)
        self.assertEqual(got["id"], me)
        self.assertEqual(core.auth["server"], "nostr:" + bech32.npub(me))
        core.connect().result(10)
        self.assertEqual(core.caps.software, "nostr")
        self.assertFalse(core.supports("directory"))  # no such thing: its buttons go
        found = core.search("nostr:" + bech32.npub(pubkey(ALICE))).result(10)
        alice = found["accounts"][0]
        self.assertEqual(alice["username"], "alice")
        core.follow(alice["id"]).result(10)
        core.poll_once()
        texts = json.dumps([st for _i, st in core.lane_entries("home")])
        self.assertIn("second", texts)
        self.assertIn("first", texts)
        self.assertNotIn("I am Alice", texts)
        # the follow outlives the run: it is the profile's (its store)
        self.assertIn(pubkey(ALICE), core.store.kv_get("nostr.follows")["add"])
        thread = core.thread(ev["a2"]["id"]).result(10)
        self.assertTrue(thread)
        # no ActivityPub object behind a nostr: address: nothing asked of the web for it
        asked = []
        core._origin_json = lambda url: asked.append(url)
        root = {"id": ev["a2"]["id"], "visibility": "public", "uri": "nostr:" +
                bech32.nevent(ev["a2"]["id"])}
        self.assertEqual(core._complete_thread(root, set()), [])
        self.assertEqual(asked, [])


    def test_login_with_a_seed_phrase(self):
        """NIP-06 through the core: the key a phrase gives kept as an nsec's is; the words
        in no file of the profile and no log line; a phrase not adding up refused with
        words of its own, not shown back."""
        import logging

        from fedtail.core import config, paths, proto
        from fedtail.core.app import Core
        from fedtail.i18n import _
        from fedtail.protocols.nostr import keystore, nip06
        words = "leader monkey parrot ring guide accident before fence cannon height naive bean"
        sk = nip06.secret_from(words).hex()
        keys = MemKeys()
        keystore.use(keys)
        self.addCleanup(keystore._chosen.clear)
        pool, _ev = world()
        cfg, _c = config.load(self.tmp / "c.toml")
        p = paths.resolve("n", config=str(self.tmp / "c.toml"), data=str(self.tmp / "d"))
        core = Core(cfg, p)
        real = proto.client_at
        proto.client_at = lambda server: _Bound(pool)
        self.addCleanup(setattr, proto, "client_at", real)
        self.addCleanup(core.shutdown)
        with self.assertRaises(ValueError) as e:
            core.begin_login(words.replace("bean", "beam")).result(10)
        self.assertEqual(str(e.exception), _("login_nostr_bad_phrase"))
        with self.assertLogs(level=logging.DEBUG) as logs:
            core.begin_login(words + " " + RELAY).result(10)
            core.finish_login(core.NO_CODE).result(10)
        pk = signer_mod.pubkey_of(sk)
        self.assertEqual(core.auth["server"], "nostr:" + bech32.npub(pk))
        self.assertEqual(keys.keys, {"nostr:" + pk: sk})
        for f in Path(self.tmp).rglob("*"):
            if f.is_file():
                self.assertNotIn(b"monkey parrot", bytes_of(f), f)
        self.assertNotIn("monkey", "\n".join(logs.output))

    def test_login_with_a_key_and_write(self):
        import logging

        from fedtail.core import config, paths, proto
        from fedtail.core.app import Core
        from fedtail.protocols.nostr import keystore
        keys = MemKeys()
        keystore.use(keys)
        self.addCleanup(keystore._chosen.clear)
        pool, ev = world()
        cfg, _ = config.load(self.tmp / "c.toml")
        p = paths.resolve("n", config=str(self.tmp / "c.toml"), data=str(self.tmp / "d"))
        core = Core(cfg, p)
        real = proto.client_at
        proto.client_at = lambda server: _Bound(pool)
        self.addCleanup(setattr, proto, "client_at", real)
        self.addCleanup(core.shutdown)
        with self.assertLogs(level=logging.DEBUG) as logs:
            core.begin_login(nsec(CAROL) + " " + RELAY).result(10)
            core.finish_login(core.NO_CODE).result(10)
            core.connect().result(10)
            st = core.post("from fedtail", "public", reply_to=ev["a2"]["id"]).result(10)
        self.assertEqual(core.auth["server"], "nostr:" + bech32.npub(pubkey(CAROL)))
        sent = pool.published[-1]
        self.assertEqual((sent["pubkey"], sent["content"]), (pubkey(CAROL), "from fedtail"))
        self.assertTrue(st)
        hidden = secret(CAROL), nsec(CAROL)
        core.store.flush() if hasattr(core.store, "flush") else None
        for f in Path(self.tmp).rglob("*"):  # nowhere in the profile's files and base…
            if f.is_file():
                text = bytes_of(f)
                self.assertFalse(any(h.encode() in text for h in hidden), f)
        self.assertFalse(any(h in "\n".join(logs.output) for h in hidden))  # …nor the log
        self.assertEqual(keys.keys, {"nostr:" + pubkey(CAROL): secret(CAROL)})
        self.assertTrue(core.can_dislike(st))  # NIP-25's "-": 👎 offered on Nostr posts
        # zaps offered only with nostr.zaps on, on others' Nostr posts and profiles
        from fedtail.core.view import View as _View
        from fedtail.frontends.common import profile
        from fedtail.frontends.common.places import Places as _Places
        theirs = core.api.status(ev["a2"]["id"])  # Alice's post, answered above
        core.store.put_statuses([theirs])
        self.assertEqual(core.zap_amounts(theirs), [])
        self.assertFalse(core.supports("zaps"))
        core.cfg["nostr"]["zaps"] = True
        self.assertTrue(core.supports("zaps"))
        self.assertEqual(core.zap_amounts(theirs), [21, 100, 1000])
        self.assertEqual(core.zap_amounts(st), [])  # my own
        page = _Places(_View(core)).page("react", ev["a2"]["id"])
        labels = [b.label for r in page.rows for b in r.buttons]
        self.assertIn("⚡100", labels)
        from fedtail.model import Account, Ref
        alice = Account(Ref("n", "", pubkey(ALICE)), "alice", "alice")
        acts = profile.actions(alice, None, False, core.cfg, core.supports)
        self.assertIn("zap", [a.key for a in acts])
        # a calendar event of mine, from ≡ → New event (every interface draws it)
        from fedtail.core.view import View
        from fedtail.core.writing import event_times
        from fedtail.frontends.common.places import Places
        places = Places(View(core))
        self.assertIn("new_event", [n for n, _w in places.menu()])
        self.assertEqual([f.name for f in places.page("new_event").form],
                         ["title", "start", "end", "location", "text"])
        self.assertTrue(places.act("new_event", "make", "", {"title": "",
                                                             "start": "2026-12-24"}).error)
        self.assertTrue(places.act("new_event", "make", "", {"title": "X",
                                                             "start": "soon"}).error)
        out = places.act("new_event", "make", "", {
            "title": "Tea party", "start": "2026-12-24 19:00", "end": "21:00",
            "location": "Old town", "text": "bring cups #tea"})
        self.assertFalse(out.error, out.error)
        ev_made = pool.published[-1]
        self.assertEqual(ev_made["kind"], events.TIME_EVENT)
        when = event_times("2026-12-24 19:00", "21:00")
        self.assertEqual(events.tag_value(ev_made, "start"), str(when["start"]))
        self.assertEqual(events.tag_value(ev_made, "end"), str(when["start"] + 7200))
        self.assertEqual(events.tag_value(ev_made, "D"), str(when["start"] // 86400))
        self.assertIn(["location", "Old town"], ev_made["tags"])
        self.assertIn(["t", "tea"], ev_made["tags"])
        self.assertEqual(out.open, {"thread": ev_made["id"]})
        # a day's: NIP-52's end is the day after the last
        places.act("new_event", "make", "", {"title": "Holidays", "start": "2026-12-31",
                                             "end": "2027-01-02"})
        day = pool.published[-1]
        self.assertEqual(day["kind"], events.DATE_EVENT)
        self.assertEqual((events.tag_value(day, "start"), events.tag_value(day, "end")),
                         ("2026-12-31", "2027-01-03"))
        cal = events.calendar_of(day)
        self.assertIn("2026-12-31 – 2027-01-02", events.calendar_line(cal))
        with self.assertRaises(ValueError):
            event_times("2026-12-24 19:00", "18:00")


class _Json:
    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


class _Bound:
    """NostrApi as a class over one in-memory pool (what proto.client_at gives)."""

    def __init__(self, pool):
        self.pool = pool

    def __call__(self, server, token=None):
        return NostrApi(server, token, pool=self.pool)


class RelayTest(unittest.TestCase):
    """relay.Pool over a real WebSocket to a tiny relay on localhost."""

    def test_query_gathers_checks_and_closes(self):
        from fedtail.protocols.nostr import relay
        good = events.make(secret(ALICE), 1, "hello", created_at=T0)
        bad = dict(events.make(secret(BOB), 1, "x", created_at=T0), content="changed")
        server = _TinyRelay([good, bad])
        self.addCleanup(server.close)
        pool = relay.Pool(timeout=5)
        self.addCleanup(pool.close)
        got = pool.query([{"kinds": [1]}], [server.url])
        self.assertEqual([e["id"] for e in got], [good["id"]])  # the changed one dropped
        self.assertEqual(got[0]["_relay"], server.url)
        _wait(lambda: server.closed)
        self.assertEqual(server.closed[0], server.reqs[0])  # its subscription closed
        with self.assertRaises(relay.StreamError):
            pool.query([{"kinds": [1]}], ["ws://127.0.0.1:9"])  # nobody there

    def test_a_checked_id_vouches_for_no_other_words(self):
        """The check is of what the event holds, not of the id it claims: a repost may
        carry anyone's words under the id of a real post seen before."""
        from fedtail.protocols.nostr import relay
        good = events.make(secret(ALICE), 1, "hello", created_at=T0)
        forged = dict(good, content="forged")
        stolen = dict(good, pubkey=events.make(secret(BOB), 1, "x")["pubkey"])
        badly_signed = dict(good, sig="0" * 128)
        for first in (good, forged, stolen, badly_signed):  # whichever came first
            pool = relay.Pool()
            pool.ok(first)
            self.assertTrue(pool.ok(good))
            for ev in (forged, stolen, badly_signed):
                self.assertFalse(pool.ok(ev))

    def test_words_no_utf8_holds_are_no_event(self):
        from fedtail.protocols.nostr import relay
        good = events.make(secret(ALICE), 1, "hello", created_at=T0)
        self.assertFalse(relay.Pool().ok(dict(good, content="\ud800")))
        self.assertFalse(events.valid(dict(good, tags=[["t", "\ud800"]])))

    def test_a_forged_event_hides_no_real_one(self):
        """A relay's fake under a real post's id, come first: the real one still shows."""
        from fedtail.protocols.nostr import relay
        good = events.make(secret(ALICE), 1, "hello", created_at=T0)
        for fake in (dict(good, content="forged"), dict(good, sig="0" * 128)):
            server = _TinyRelay([fake, good, good])
            self.addCleanup(server.close)
            pool = relay.Pool(timeout=5)
            self.addCleanup(pool.close)
            got = pool.query([{"kinds": [1]}], [server.url])
            self.assertEqual([e["content"] for e in got], ["hello"])

    def test_a_flood_of_bad_signatures_hides_nothing(self):
        """One relay sends the real event under thousands of made-up signatures; another,
        slower, sends it as it is."""
        from fedtail.protocols.nostr import relay
        good = events.make(secret(ALICE), 1, "hello", created_at=T0)
        flood = _TinyRelay([dict(good, sig=f"{i:0128x}") for i in range(300)])
        honest = _TinyRelay([good])
        pool = relay.Pool(timeout=5)
        for x in (flood, honest, pool):
            self.addCleanup(x.close)
        t = time.monotonic()
        got = pool.query([{"kinds": [1]}], [flood.url, honest.url], limit=50)
        self.assertEqual([e["content"] for e in got], ["hello"])
        self.assertLess(len(pool._checked), 10)  # (each check is slow)
        self.assertLess(time.monotonic() - t, 4)

    def test_absurd_events_are_no_events(self):
        """Signed by their author all right: what no date, no reader can take."""
        sk = secret(ALICE)
        for ev in (events.make(sk, 1, "x", created_at=10**12),
                   events.make(sk, 1, "x", created_at=-1),
                   events.make(sk, 1, "x", created_at=10**30), events.make(sk, 10**6, "x")):
            self.assertFalse(events.valid(ev))
        deep = "[" * 200000
        self.assertEqual(events.reposted(events.make(sk, 6, deep)), (None, None))
        self.assertEqual(events.profile(events.make(sk, 0, deep)), {})
        inner = dict(events.make(secret(BOB), 1, "hi"), _relay={"x": 1})
        got, rid = events.reposted(events.make(sk, 6, json.dumps(inner)))
        self.assertEqual((got["content"], rid), ("hi", inner["id"]))
        self.assertNotIn("_relay", got)  # our own word: never a stranger's

    def test_a_relay_answers_only_what_was_asked(self):
        """Someone else's list, signed by them all right, isn't mine; a watch takes
        neither that nor one event twice."""
        from fedtail.protocols.nostr import relay
        mine = events.make(secret(ALICE), 3, "", [["p", pubkey(BOB)]], created_at=T0)
        theirs = events.make(secret(MALLORY), 3, "", [["p", pubkey(MALLORY)]],
                             created_at=T0 + 9)
        ask = [{"kinds": [3], "authors": [pubkey(ALICE)]}]
        for watched in (False, True):
            server = _TinyRelay([theirs, mine, mine])
            pool, got = relay.Pool(timeout=5), []
            for x in (server, pool):
                self.addCleanup(x.close)
            if watched:
                w = pool.watch(ask, [server.url], got.append).start()
                self.addCleanup(w.stop)
                _wait(lambda got=got: got)
                time.sleep(0.2)
            else:
                got = pool.query(ask, [server.url])
            self.assertEqual([e["id"] for e in got], [mine["id"]])
        ev = events.make(secret(ALICE), 1, "x", [["p", "b"], ["t", "a"]], created_at=T0)
        for flt, yes in (({"#p": ["b"], "#t": ["a", "z"]}, True), ({"#p": ["c"]}, False),
                         ({"since": T0 + 1}, False), ({"until": T0 - 1}, False),
                         ({"ids": [ev["id"]]}, True), ({"search": "y", "kinds": [1]}, True),
                         ({}, True)):
            self.assertEqual(events.matches(ev, [flt]), yes, flt)

    def test_a_relay_that_closes_at_once_is_asked_again(self):
        from fedtail.protocols.nostr import relay
        pool = relay.Pool()
        w = pool.watch([{"kinds": [1]}], ["wss://x.test"], lambda _e: None)

        class Shut:
            subs: dict = {}

            def send(self, msg):
                if held:  # all it had was said: what comes from now on is missed
                    self.subs[msg[1]](["EOSE", msg[1]])
                self.subs[msg[1]](["CLOSED", msg[1], "no"])
        pool.relay = lambda _u: Shut()
        for held in (False, True):
            w._subscribe("wss://x.test")
            self.assertEqual((w.active, list(w.lost)), ({}, ["wss://x.test"] * held))

    def test_a_dead_or_slow_relay_holds_no_watch(self):
        """Its connection was waited for by stop() — and by the relays after it."""
        from fedtail.protocols.mastodon.stream import WebSocket
        from fedtail.protocols.nostr import relay
        good = events.make(secret(ALICE), 1, "hello", created_at=T0)
        server, go = _TinyRelay([good]), threading.Event()

        def opener(url):
            if url == server.url:
                return WebSocket(url, {}, timeout=30)
            go.wait(20)
            raise OSError("dead")
        pool, got = relay.Pool(opener), []
        for x in (go.set, pool.close, server.close):
            self.addCleanup(x)
        w = pool.watch([{"kinds": [1]}], ["ws://dead.test", server.url], got.append).start()
        _wait(lambda: got)
        self.assertEqual(len(got), 1)
        t = time.monotonic()
        w.stop()
        self.assertLess(time.monotonic() - t, 0.5)
        _wait(lambda: server.closed)

    def test_no_more_than_asked_is_looked_at(self):
        from fedtail.protocols.nostr import relay
        evs = [events.make(secret(BOB), 1, f"n {i}", created_at=T0 + i) for i in range(30)]
        server, pool = _TinyRelay(evs), relay.Pool(timeout=5)
        self.addCleanup(server.close)
        self.addCleanup(pool.close)
        self.assertEqual(len(pool.query([{"kinds": [1], "limit": 10}], [server.url])), 10)

    def test_what_a_relay_says_of_itself_has_an_end(self):
        import http.server

        from fedtail.protocols.nostr import relay
        sent = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                try:
                    if self.path == "/good":
                        self.wfile.write(b'{"supported_nips": [1, 50]}')
                        return
                    while self.path == "/endless":
                        sent.append(self.wfile.write(b" " * 65536))
                    for _i in range(100):  # /slow
                        self.wfile.write(b" ")
                        time.sleep(0.1)
                except OSError:
                    pass

            def log_message(self, *_a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        url = f"ws://127.0.0.1:{srv.server_address[1]}"
        self.assertEqual(relay.info(url + "/good", timeout=5), {"supported_nips": [1, 50]})
        self.assertEqual(relay.info(url + "/endless", timeout=5), {})
        self.assertLess(sum(sent), 32 * 1024 * 1024)
        t = time.monotonic()
        self.assertEqual(relay.info(url + "/slow", timeout=1), {})
        self.assertLess(time.monotonic() - t, 3)

    def raw_answer(self, *pieces, pause=0.0, end=True):
        """A server that sends these bytes as they are (the last again and again, if no
        end) → its address, [bytes sent]."""
        srv, sent = socket.create_server(("127.0.0.1", 0)), []
        self.addCleanup(srv.close)

        def go():
            try:
                c, _a = srv.accept()
                c.recv(4096)
                for p in pieces:
                    c.sendall(p)
                    sent.append(len(p))
                while not end:
                    c.sendall(pieces[-1])
                    sent.append(len(pieces[-1]))
                    time.sleep(pause)
                c.close()
            except OSError:
                pass
        threading.Thread(target=go, daemon=True).start()
        return f"ws://127.0.0.1:{srv.getsockname()[1]}", sent

    def test_whatever_has_no_end_is_cut(self):
        from fedtail.protocols.nostr import relay
        ok = b"HTTP/1.1 200 OK\r\n"
        for pieces, pause in (((ok, b"X"), 0.02), ((ok + b"\r\n", b" "), 0.02),
                              ((ok + b"Transfer-Encoding: chunked\r\n\r\n1;", b"x" * 65536), 0)):
            url, sent = self.raw_answer(*pieces, pause=pause, end=False)
            t = time.monotonic()
            self.assertEqual(relay.info(url, timeout=1), {})
            self.assertLess(time.monotonic() - t, 2)
            self.assertLess(sum(sent), 16 * 1024 * 1024)
        url, _s = self.raw_answer(ok + b"Transfer-Encoding: chunked\r\n\r\n5\r\n{\"a\":"
                                  b"\r\n", b"2;x\r\n1}\r\n0\r\n\r\n")
        self.assertEqual(relay.info(url), {"a": 1})
        url, _s = self.raw_answer(ok + b"Content-Length: 7\r\n\r\n{\"a\"", b":1}")
        self.assertEqual(relay.info(url), {"a": 1})
        url, _s = self.raw_answer(b"HTTP/1.1 103 Early\r\nLink: x\r\n\r\n" + ok +
                                  b"\r\n{\"a\":1}")
        self.assertEqual(relay.info(url), {"a": 1})
        to, _s = self.raw_answer(ok + b"\r\n{\"a\":2}")
        url, _s = self.raw_answer(b"HTTP/1.1 301 Moved\r\nLocation: " +
                                  to.replace("ws:", "http:").encode() + b"/\r\n\r\n")
        self.assertEqual(relay.info(url), {"a": 2})
        for where in (b"http://localhost:1/", b"file:///etc/passwd", b""):
            url, _s = self.raw_answer(b"HTTP/1.1 302 Found\r\nLocation: " + where +
                                      b"\r\n\r\n")
            self.assertEqual(relay.info(url, timeout=1), {})
        url, _s = self.raw_answer(b"HTTP/1.1 404 No\r\n\r\n{\"a\":1}")
        self.assertEqual(relay.info(url), {})

    def test_a_relay_that_reads_nothing_holds_no_answer(self):
        from fedtail.protocols.nostr import relay
        r = relay.Relay("wss://x.test")
        go = threading.Event()
        self.addCleanup(go.set)

        class Ws:
            def send(self, *_a):
                go.wait(20)
        r.ws = Ws()
        t = time.monotonic()
        r.hang_up("s")
        self.assertLess(time.monotonic() - t, 0.5)

    def test_only_what_is_signed_is_taken(self):
        """A relay's own fields beside an event's went on, into my reposts even; one of
        empty tags by the million weighed nothing; one of the year 9999 stopped a lane."""
        from fedtail.protocols.nostr import relay
        now = int(time.time())
        good = events.make(secret(ALICE), 1, "hello", created_at=now)
        far = events.make(secret(ALICE), 1, "far", created_at=now + 10**6)
        mine = events.make(secret(BOB), 3, "my clock is wrong", created_at=now + 10**6)
        note = events.make(secret(BOB), 1, "it stops my lane too", created_at=now + 10**6)
        profile = events.make(secret(ALICE), 0, "{}", created_at=now + 10**6)
        evs = [dict(good, note="forged", _mine=True), far, mine, note, profile]
        want = {good["id"], mine["id"], profile["id"]}
        for watched in (False, True):
            server, pool, got = _TinyRelay(evs), relay.Pool(timeout=5), []
            pool.me = lambda: pubkey(BOB)
            for x in (server, pool):
                self.addCleanup(x.close)
            if watched:
                w = pool.watch([{"kinds": [0, 1, 3]}], [server.url], got.append).start()
                self.addCleanup(w.stop)
                _wait(lambda got=got: len(got) > 2)
            else:
                got = pool.query([{"kinds": [0, 1, 3]}], [server.url])
            self.assertEqual({e["id"] for e in got}, want)
            self.assertEqual({k for e in got for k in e}, {*events.FIELDS, "_relay"})
        self.assertGreater(events.weight(dict(good, tags=[[]] * 10**6)), relay.ANSWER_MOST)

    def test_the_socket_s_own_limits(self):
        from unittest import mock

        from fedtail.protocols.mastodon import stream
        ws = stream.WebSocket.__new__(stream.WebSocket)
        ws._read = lambda n: bytes([0x89, 126]) if n == 2 and not ws.__dict__.update(
            _read=lambda n: b"\x01\x00" if n == 2 else b"x" * n) else b""
        with self.assertRaisesRegex(stream.StreamError, "ping"):
            ws.frame()
        ws._read = lambda _n: bytes([0x01, 0]) if _n == 2 else b""  # empty pieces, no end
        with mock.patch.object(stream, "FRAME_MOST", 5000), \
                self.assertRaisesRegex(stream.StreamError, "too big"):
            ws.frame()
        a, b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        ws.sock, ws.buf = a, b""

        def drip():
            try:
                while True:
                    b.sendall(b"x")
                    time.sleep(0.05)
            except OSError:
                pass
        threading.Thread(target=drip, daemon=True).start()
        t = time.monotonic()
        with mock.patch.object(stream, "HANDSHAKE_S", 0.5), \
                self.assertRaises((stream.StreamError, TimeoutError)):
            ws._read_until(b"\r\n\r\n")
        self.assertLess(time.monotonic() - t, 2)
        ws._send_lock = threading.Lock()
        with ws._send_lock:  # another thread is stuck sending
            t = time.monotonic()
            ws.close()
        self.assertLess(time.monotonic() - t, 1)

    @unittest.skipUnless(hasattr(time, "tzset"), "no time.tzset (Windows)")
    def test_the_last_date_there_is(self):
        import os

        from fedtail.frontends import palette
        old = os.environ.get("TZ")
        self.addCleanup(time.tzset)
        self.addCleanup(lambda: os.environ.update(TZ=old) if old else os.environ.pop("TZ"))
        os.environ["TZ"] = "Pacific/Kiritimati"  # 14 hours ahead
        time.tzset()
        ev = events.make(secret(ALICE), events.POLL, "?", [["option", "a", "A"],
                         ["endsAt", str(events.LAST_TIME)]], created_at=events.LAST_TIME)
        st = events.status(ev, events.account(ev["pubkey"], {}))
        for when in (st["created_at"], events.poll_dict(ev)["expires_at"]):
            self.assertTrue(palette.date({"date": "{day} {yyyy}"}, when))
        self.assertFalse(events.well_formed(dict(ev, created_at=events.LAST_TIME + 1)))

    def test_badges_of_odd_addresses(self):
        ok = f"30009:{pubkey(BOB)}:d"
        tags = [["a", "30009:x"], ["e", "1"], ["a", ok], ["e", "2"], ["a", "30009:y:z"],
                ["e", "3"]]
        self.assertEqual(events.badge_refs({"tags": tags}), [(ok, "2")])

    def test_bad_signatures_end_the_looking(self):
        from unittest import mock

        from fedtail.protocols.nostr import relay
        fakes = [dict(events.make(secret(BOB), 1, str(i), created_at=T0), sig="0" * 128)
                 for i in range(60)]
        good = events.make(secret(ALICE), 1, "hello", created_at=T0)
        flood, honest = _TinyRelay(fakes), _TinyRelay([good])
        pool, real, n = relay.Pool(timeout=5), relay.Pool.ok, []
        for x in (flood, honest, pool):
            self.addCleanup(x.close)
        with mock.patch.object(relay.Pool, "ok", lambda s, e: n.append(1) or real(s, e)):
            got = pool.query([{"kinds": [1]}], [flood.url, honest.url])
        self.assertEqual([e["content"] for e in got], ["hello"])
        self.assertLessEqual(len(n), relay.BAD_MOST + 1)

    def test_a_message_in_endless_pieces(self):
        from unittest import mock

        from fedtail.protocols.mastodon import stream
        cls = next(c for c in vars(stream).values() if isinstance(c, type)
                   and "frame" in vars(c))
        ws = cls.__new__(cls)
        ws._read = lambda n: bytes([0x01, 100]) if n == 2 else b"x" * n
        with mock.patch.object(stream, "FRAME_MOST", 5000), \
                self.assertRaises(stream.StreamError):
            ws.frame()

    def test_numbers_no_reader_takes(self):
        from fedtail.protocols.nostr import dm, zaps
        sk = secret(ALICE)
        for n in ("\u00b2", "9" * 30, "9" * 5000, "-1", "x"):
            for kind, tags in (
                    (events.POLL, [["option", "a", "A"], ["endsAt", n]]),
                    (1, [["imeta", "url https://x.test/a.png", f"dim {n}x{n}"]]),
                    (events.ARTICLE, [["d", "a"], ["title", "T"], ["published_at", n]]),
                    (events.LIVE, [["d", "a"], ["starts", n]]),
                    (events.HIGHLIGHT, [["a", f"{n}:{pubkey(BOB)}:d"]]),
                    (events.CALENDAR[-1], [["d", "a"], ["start", n], ["end", n]])):
                ev = events.make(sk, kind, "https://x.test/a.png", tags, created_at=T0)
                st = events.status(ev, events.account(ev["pubkey"], {}))
                self.assertTrue(st["id"], (kind, n[:9]))
                if kind == events.POLL:
                    self.assertIsNone(events.poll_dict(ev)["expires_at"])
            self.assertIsNone(zaps.invoice_sats(f"lnbc{n}n1qqq"))
        self.assertEqual([zaps.invoice_sats(f"lnbc{x}1pjunk") for x in
                          ("21u", "100n", "1m", "9n", "20000p")], [2100, 10, 100000, 0, 2])
        self.assertIsNone(events.last_day("0001-01-01"))
        name = events.profile(events.make(sk, 0, '{"name": "a\\ud800b"}'))["name"]
        self.assertEqual(name, "ab")
        rum = {"id": "0" * 64, "pubkey": pubkey(BOB), "created_at": T0, "kind": 14,
               "tags": [], "content": "hi"}
        self.assertTrue(dm.readable(rum))
        for bad in ({"content": "\ud800"}, {"created_at": 10**30}, {"created_at": -1},
                    {"tags": [5]}, {"tags": [["p", 5]]}, {"content": None}):
            self.assertFalse(dm.readable(dict(rum, **bad)), bad)

    def test_an_odd_frame_ends_no_reading(self):
        from fedtail.protocols.nostr import relay
        frames = [(1, b'["EVENT",[],{}]'), (1, b"[" * 200000), (1, b'["EOSE","s"]'), (8, b"")]

        class Ws:
            def frame(self):
                return frames.pop(0)

            def close(self):
                pass
        r, got = relay.Relay("wss://x.test"), []
        r.subs["s"] = got.append
        r._read(Ws())
        self.assertEqual(got[0], ["EOSE", "s"])

    def test_a_silent_relay_holds_no_question(self):
        from fedtail.protocols.nostr import relay
        good = events.make(secret(ALICE), 1, "hello", created_at=T0)
        quick, silent = _TinyRelay([good]), _TinyRelay([], eose=False)
        for r in (quick, silent):
            self.addCleanup(r.close)
        pool = relay.Pool(timeout=20)
        self.addCleanup(pool.close)
        t = time.monotonic()
        got = pool.query([{"kinds": [1]}], [quick.url, silent.url])
        self.assertEqual([e["id"] for e in got], [good["id"]])
        self.assertLess(time.monotonic() - t, 6)  # not the 20 s of the timeout

    def test_a_watch_stays_open_and_closes(self):
        from fedtail.protocols.nostr import relay
        good = events.make(secret(ALICE), 1, "hello", created_at=T0)
        server = _TinyRelay([good])
        self.addCleanup(server.close)
        pool = relay.Pool(timeout=5)
        self.addCleanup(pool.close)
        got = []
        w = pool.watch([{"kinds": [1], "since": T0}], [server.url], got.append).start()
        _wait(lambda: got)
        self.assertEqual([e["id"] for e in got], [good["id"]])
        self.assertEqual(server.closed, [])  # kept open past EOSE
        w.stop()
        _wait(lambda: server.closed)
        self.assertEqual(server.closed, server.reqs)


class StrangersRelayTest(unittest.TestCase):
    """A post's hints are a stranger's words: they led to any address, and to any number."""

    def test_no_connection_to_this_machine_by_a_hint(self):
        good = events.make(secret(ALICE), 1, "x", created_at=T0)
        server = _TinyRelay([good])
        self.addCleanup(server.close)
        pool = relay.Pool(timeout=2)
        pool.own = lambda url: False
        for url in (server.url, server.url.replace("127.0.0.1", "localhost")):
            with self.assertRaises(relay.StreamError):
                pool.query([{"ids": [good["id"]]}], [url])
        self.assertEqual(server.reqs, [])
        pool = relay.Pool(timeout=5)
        pool.own = lambda url: url == server.url  # the reader's own: at home is fine
        self.addCleanup(pool.close)
        self.assertEqual(len(pool.query([{"ids": [good["id"]]}], [server.url])), 1)

    def test_whose_relay_it_is(self):
        api = NostrApi("nostr:" + pubkey(ALICE))
        api.cfg["relays"] = ["ws://127.0.0.1:7777/"]
        self.assertTrue(api.pool.own("ws://127.0.0.1:7777"))
        self.assertFalse(api.pool.own("ws://127.0.0.1:1"))

    def test_so_many_hints_and_no_more(self):
        ev = events.make(secret(ALICE), 1, "x", [["p", "a" * 64, f"wss://r{i}.test/"]
                                                 for i in range(1000)] + [["e", "b", 5]])
        self.assertEqual(events.relay_hints(ev), [f"wss://r{i}.test" for i in range(4)])
        pool = relay.Pool(opener=mock.Mock(side_effect=OSError))
        for i in range(relay.RELAYS_MOST * 3):
            pool.relay(f"wss://r{i}.test")
        self.assertLessEqual(len(pool.relays), relay.RELAYS_MOST)


class RelayAuthTest(unittest.TestCase):
    """NIP-42: a relay that asks to sign in is signed in to — with the account's key,
    only when it refused for want of it — and the question or the event goes again."""

    def test_signed_in_when_asked(self):
        from fedtail.protocols.nostr import relay
        good = events.make(secret(ALICE), 1, "hello", created_at=T0)
        server = _TinyRelay([good], auth=True)
        self.addCleanup(server.close)
        pool = relay.Pool(timeout=5)
        self.addCleanup(pool.close)
        self.assertEqual(pool.query([{"kinds": [1]}], [server.url]), [])  # nobody to sign
        signed = []

        def sign(ev):
            signed.append(ev)
            return events.make(secret(BOB), ev["kind"], ev["content"], ev["tags"],
                               created_at=ev["created_at"])
        pool.authenticator = sign
        got = pool.query([{"kinds": [1]}], [server.url])
        self.assertEqual([e["id"] for e in got], [good["id"]])
        self.assertEqual(server.authed, pubkey(BOB))
        self.assertEqual(len(signed), 1)
        note = events.make(secret(BOB), 1, "mine", created_at=T0)
        self.assertEqual(pool.publish(note, [server.url])[server.url][0], True)
        self.assertEqual(len(signed), 1)  # signed in once, for the connection

    def test_an_event_refused_for_want_of_signing_in_goes_again(self):
        from fedtail.protocols.nostr import relay
        server = _TinyRelay([], auth=True)
        self.addCleanup(server.close)
        pool = relay.Pool(timeout=5)
        self.addCleanup(pool.close)
        note = events.make(secret(BOB), 1, "mine", created_at=T0)
        self.assertFalse(pool.publish(note, [server.url])[server.url][0])
        pool.authenticator = lambda ev: events.make(secret(BOB), ev["kind"], ev["content"],
                                                    ev["tags"], created_at=ev["created_at"])
        note2 = events.make(secret(BOB), 1, "again", created_at=T0)
        self.assertTrue(pool.publish(note2, [server.url])[server.url][0])
        self.assertEqual([e["id"] for e in server.stored], [note2["id"]])

    def test_the_account_signs_in_only_when_allowed(self):
        from fedtail.protocols.nostr import keystore
        keys = MemKeys()
        keystore.use(keys)
        self.addCleanup(keystore._chosen.clear)
        pool, _ev = world()
        api = client(pool)
        api.login_with(nsec(ALICE) + " " + RELAY)
        ev = {"kind": 22242, "content": "", "created_at": T0,
              "tags": [["relay", "wss://r.test"], ["challenge", "c"]]}
        self.assertEqual(pool.authenticator(ev)["pubkey"], pubkey(ALICE))
        api.cfg["relay_auth"] = False
        from fedtail.protocols.nostr.signer import SignerError
        with self.assertRaises(SignerError):
            pool.authenticator(ev)


class _TinyRelay(threading.Thread):
    """A relay of one connection: every REQ answered with its events and EOSE."""

    def __init__(self, evs, eose=True, auth=False):
        super().__init__(daemon=True)
        self.evs, self.eose, self.auth = evs, eose, auth
        self.authed, self.stored = None, []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.url = f"ws://127.0.0.1:{self.sock.getsockname()[1]}"
        self.reqs, self.closed = [], []
        self.start()

    def run(self):
        import base64
        import hashlib

        from fedtail.protocols.mastodon.stream import GUID
        try:
            conn, _a = self.sock.accept()
        except OSError:
            return
        head = b""
        while b"\r\n\r\n" not in head:
            head += conn.recv(4096)
        key = next(line.split(":", 1)[1].strip() for line in head.decode().split("\r\n")
                   if line.lower().startswith("sec-websocket-key"))
        accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        conn.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                      f"Connection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n").encode())
        buf = b""
        if self.auth:  # NIP-42: a challenge at once; nothing without signing in
            self._send(conn, ["AUTH", "chal-1"])

        def read(n):
            nonlocal buf
            while len(buf) < n:
                chunk = conn.recv(65536)
                if not chunk:
                    raise OSError("closed")
                buf += chunk
            out, buf = buf[:n], buf[n:]
            return out
        try:
            while True:
                b0, b1 = read(2)
                n = b1 & 0x7F
                if n == 126:
                    n = int.from_bytes(read(2), "big")
                elif n == 127:
                    n = int.from_bytes(read(8), "big")
                mask = read(4)
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(read(n)))
                if b0 & 0x0F != 1:
                    continue
                msg = json.loads(data)
                if msg[0] == "AUTH":
                    ev = msg[1]
                    ok = events.valid(ev, True) and ev["kind"] == 22242 and \
                        ["challenge", "chal-1"] in ev["tags"] and \
                        ["relay", self.url] in ev["tags"]
                    self.authed = ev["pubkey"] if ok else None
                    self._send(conn, ["OK", ev["id"], ok, "" if ok else "bad auth"])
                    continue
                if msg[0] == "EVENT":
                    if self.auth and not self.authed:
                        self._send(conn, ["OK", msg[1]["id"], False, "auth-required: sign in"])
                    else:
                        self.stored.append(msg[1])
                        self._send(conn, ["OK", msg[1]["id"], True, ""])
                    continue
                if msg[0] == "REQ" and self.auth and not self.authed:
                    self.reqs.append(msg[1])
                    self._send(conn, ["CLOSED", msg[1], "auth-required: sign in"])
                    continue
                if msg[0] == "REQ":
                    self.reqs.append(msg[1])
                    for e in self.evs:
                        self._send(conn, ["EVENT", msg[1], e])
                    if self.eose:
                        self._send(conn, ["EOSE", msg[1]])
                elif msg[0] == "CLOSE":
                    self.closed.append(msg[1])
        except OSError:
            pass

    @staticmethod
    def _send(conn, msg):
        data = json.dumps(msg).encode()
        n = len(data)
        head = bytes([0x81]) + (bytes([n]) if n < 126 else bytes([126]) + n.to_bytes(2, "big"))
        conn.sendall(head + data)

    def close(self):
        self.sock.close()


def _wait(cond, timeout=5):
    end = time.time() + timeout
    while time.time() < end and not cond():
        time.sleep(0.01)
    return cond()


if __name__ == "__main__":
    unittest.main()
