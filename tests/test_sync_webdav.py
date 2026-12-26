"""Sync through a WebDAV folder spoken directly (core/sync/backends.py DavTree): the
journal's files, the pictures of drafts and packing the journal as in a folder; the
password asked once and kept in the data folder, never in the config; the place's
steps; a wrong password, a folder without a parent."""

import os
import stat
from unittest import mock

from fedtail import i18n
from fedtail.core.sync import backends, crypto, engine
from fedtail.core.view import View
from fedtail.frontends.common.places import Places

from .davserver import Dav
from .test_sync import Devices, need_crypto

PASSWORD = "dav-pass-7q"  # a word no config says by itself (secret-service does: "secret")


class DavBackendTest(Devices):
    def setUp(self):
        super().setUp()
        (self.tmp / "dav").mkdir()
        self.dav = Dav(self.tmp / "dav")
        self.addCleanup(self.dav.close)

    def backend(self, folder="fed tail", password=PASSWORD):
        return backends.WebDavBackend(self.dav.url + folder, "me", password)

    def test_the_journal_as_files(self):
        b = self.backend()
        a, other = "a" * 16, "b" * 16
        self.assertEqual([b.push(f"blob{i}".encode(), a) for i in range(3)], [1, 2, 3])
        self.assertTrue((self.tmp / "dav" / "fed tail" / a / "000000000003.fts").is_file())
        b.push(b"theirs", other)
        got, cursor, more = self.backend().pull(None, other)  # a new round: a new backend
        self.assertEqual((got, cursor, more), ([b"blob0", b"blob1", b"blob2"], {a: 3}, False))
        self.assertEqual(b.pull(cursor, other)[0], [])
        self.assertEqual(b.pull(None, a)[0], [b"theirs"])
        self.assertEqual(b.compact(a, 3), 2)  # its own older files go, the newest stays
        self.assertEqual(b.pull(None, other)[0], [b"blob2"])
        self.assertEqual(b.compact(a, 99), 0)  # never the last one
        name = "c" * 48
        self.assertIsNone(b.media_get(name))
        b.media_put(name, b"picture")
        b.media_put(name, b"picture")  # there already: not put again
        self.assertEqual(b.media_get(name), b"picture")
        b.media_delete(name)
        b.media_delete(name)
        self.assertIsNone(b.media_get(name))
        puts = [c for c in self.dav.calls if c[0] == "PUT" and "/media/" in c[1]]
        self.assertEqual(len(puts), 1)

    def test_a_number_taken_is_not_written_over(self):
        one, two, me = self.backend(), self.backend(), "a" * 16
        one.push(b"first", me)
        with mock.patch.object(two, "_numbers", return_value=[]):
            self.assertEqual(two.push(b"second", me), 2)
        self.assertEqual(one.pull(None, "b" * 16)[0], [b"first", b"second"])

    def test_each_exchange_in_the_log(self):
        """26.11: WebDAV stalled at work and the log had nothing to show: each request
        has its line now — method, path, status, time, sizes; never the password."""
        with self.assertLogs("fedtail.core.sync.backends", "DEBUG") as logs:
            self.backend().push(b"blob", "a" * 16)
        text = "\n".join(logs.output)
        self.assertIn("webdav PUT /", text)
        self.assertIn("-> 201", text)
        self.assertIn("sent 4 B", text)
        self.assertNotIn(PASSWORD, text)

    def test_no_mkcol_for_a_folder_that_is_there(self):
        """Every round has a new backend: a folder that is there is asked about, not made
        again (nginx logs each MKCOL of an existing folder as an error)."""
        a = "a" * 16
        for i in range(3):
            self.backend().push(f"blob{i}".encode(), a)
            self.backend().media_put("c" * 48 if i else "d" * 48, b"pic")
        mkcols = [c[1] for c in self.dav.calls if c[0] == "MKCOL"]
        self.assertEqual(len(mkcols), 3, mkcols)  # the folder, the device's, media — once

    def test_no_dtd_in_an_answer(self):
        """Someone's server's XML: a DTD (the billion laughs, an entity to a file) is
        refused, not expanded."""
        import xml.etree.ElementTree as ET

        from fedtail.core.sync.backends import _xml
        with self.assertRaises(ET.ParseError):
            _xml(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>')
        self.assertEqual(_xml(b'<d:multistatus xmlns:d="DAV:"/>').tag, "{DAV:}multistatus")

    def test_refused_and_gone(self):
        with self.assertRaises(backends.BackendError) as e:
            self.backend(password="wrong").pull(None, "a" * 16)
        self.assertEqual(e.exception.kind, "auth")
        with self.assertRaises(backends.BackendError) as e:
            self.backend(folder="no/such/place").push(b"x", "a" * 16)
        self.assertEqual(e.exception.kind, "gone")
        self.dav.close()
        with self.assertRaises(backends.BackendError) as e:
            self.backend().pull(None, "a" * 16)
        self.assertEqual(e.exception.kind, "net")  # no answer: the network's, said later
        self.assertIn("WebDAV", str(e.exception))

    @need_crypto
    def test_no_network_for_a_moment_pops_nothing_up(self):
        """A phone losing the network for a moment again and again: each time "Sync
        failed: cannot find the server" popped up, all else working (a tester, 01.12).
        The sync place shows it at once; a message only once it lasts
        sync.net_quiet_minutes."""
        core = self.desk
        core.cfg["sync"]["folder"] = ""
        core.sync_setup(webdav=self.dav.url + "fedtail")
        self.assertIsNone(core.sync_webdav_login("me", PASSWORD))
        core.sync_now()
        self.dav.close()
        core.events_seen.clear()
        self.assertIsNone(core.sync_now())
        self.assertIn("WebDAV", core.sync_status()["last"]["error"])
        self.assertFalse(any(n == "error" for n, _ in core.events_seen))
        core.cfg["sync"]["net_quiet_minutes"] = 0  # lasting long enough: said, once
        core.sync_now()
        core.sync_now()
        self.assertEqual(sum(n == "error" for n, _ in core.events_seen), 1)

    @need_crypto
    def test_two_devices_and_the_password_kept_apart(self):
        for core in (self.desk, self.phone):
            core.cfg["sync"]["folder"] = ""
            core.sync_setup(webdav=self.dav.url + "fedtail")
            self.assertIsNone(core.sync_now())  # no password yet: says so
            self.assertIn("WebDAV", core.sync_status()["last"]["error"])
            self.assertEqual(core.sync_status()["login"], "")
        self.assertIn("won't let in", self.desk.sync_webdav_login("me", "nope"))
        self.assertFalse(engine.webdav_path(self.desk.paths).exists())  # nothing kept
        self.assertIsNone(self.desk.sync_webdav_login("me", PASSWORD))
        f = engine.webdav_path(self.desk.paths)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)
        text = self.desk.paths.config_file.read_text("utf-8")
        self.assertNotIn(PASSWORD, text)
        self.assertIn('webdav_user = "me"', text)
        self.assertEqual(self.desk.sync_status()["backend"], "webdav")
        self.assertEqual(self.desk.sync_status()["login"], "me")
        self.desk.mark_read(["101", "102"])
        self.assertEqual(self.desk.sync_now()[0], 1)
        self.phone.sync_webdav_login("me", PASSWORD)
        self.phone.sync_join(self.desk.sync_key())
        self.phone.sync_now()
        self.assertEqual(self.phone.store.read_set(["101", "102"]), {"101", "102"})
        self.assertTrue(crypto.blob_key_id(next(
            (self.tmp / "dav" / "fedtail" / self.desk.sync.device).iterdir()).read_bytes()))

    @need_crypto
    def test_the_sync_page_asks_nothing_of_the_folder(self):
        """26.11: the phone's Sync page spun for minutes — at every opening it read the
        whole journal from its start (twice) looking for the key under a password, which
        nobody had put there. The page says what the rounds saw; a round that meets the
        sealed key keeps it, and the page says so then."""
        core = self.desk
        core.cfg["sync"]["folder"] = ""
        core.sync_setup(webdav=self.dav.url + "fedtail")
        core.sync_webdav_login("me", PASSWORD)
        for i in range(5):
            core.mark_read([f"10{i}"])
            core.sync_now()
        p = Places(View(core))
        before = len(self.dav.calls)
        page = p.page("sync")
        self.assertEqual(page.tab, "done")
        self.assertEqual(self.dav.calls[before:], [])
        self.assertIn(i18n._("sync_escrow_line"), [r.line for r in page.rows])
        core.sync_put_escrow("long enough password 1")
        self.assertIn(i18n._("sync_escrow_set"), [r.line for r in p.page("sync").rows])

    @need_crypto
    def test_the_place_asks_the_user_and_password(self):
        core = self.desk
        core.cfg["sync"]["folder"] = ""
        p = Places(View(core))
        out = p.act("sync", "where", "", {"url": "", "folder": "",
                                           "webdav": self.dav.url + "fedtail"})
        self.assertFalse(out.error, out.error)
        page = p.page("sync")
        self.assertEqual(page.tab, "login")
        self.assertEqual([f.name for f in page.form], ["user", "password"])
        self.assertEqual(page.form[1].kind, "secret")
        self.assertIn("won't let in", p.act("sync", "dav", "", {"user": "me",
                                                                "password": "x"}).error)
        self.assertTrue(p.act("sync", "dav", "", {"user": "", "password": ""}).error)
        out = p.act("sync", "dav", "", {"user": "me", "password": PASSWORD})
        self.assertFalse(out.error, out.error)
        self.assertEqual(p.page("sync").tab, "key")  # on to the key, as a folder does

    def test_no_secret_in_clear_across_the_net(self):
        """http:// only to this computer or one at home: a WebDAV password or a server's
        invite code would go in clear otherwise — refused with words, nothing kept. The
        host as parsed: "localhost.evil.example" is not localhost."""
        core = self.desk
        p = Places(View(core))
        for url in ("http://dav.example/fedtail", "http://localhost.evil.example/x",
                    "http://127.0.0.1.nip.io/x"):
            out = p.act("sync", "where", "", {"url": "", "folder": "", "webdav": url})
            self.assertIn("https://", out.error, url)
            self.assertNotEqual(core.cfg["sync"]["webdav"], url)
        with self.assertRaises(ValueError):
            core.sync_setup(url="http://sync.example")
        self.assertTrue(core.sync_setup(webdav=self.dav.url + "fedtail") is not None)
