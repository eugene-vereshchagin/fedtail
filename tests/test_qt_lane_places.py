"""The Qt lane's places stay true while pictures come in and new posts arrive: no card
over another, no gap between them (a lane of pictures under warnings, 29.10)."""

import unittest

from . import test_qt_smoke as smoke
from .fakes import BOB, status

HAVE_QT = smoke.HAVE_QT


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class LanePlacesTest(unittest.TestCase):
    setUpClass = smoke.QtSmokeTest.__dict__["setUpClass"]
    setUp = smoke.QtSmokeTest.setUp
    tearDown = smoke.QtSmokeTest.tearDown
    pump = smoke.QtSmokeTest.pump

    @property
    def app(self):
        from PySide6.QtWidgets import QApplication
        return QApplication.instance()

    def _pictures(self, n, start):
        sizes = [(1200, 900), (800, 1400), (1600, 700), (600, 600), (1000, 1500)]
        for i in range(n):
            sid = f"{start + i:03d}"
            st = status(sid, BOB, minute=(start + i) % 60, vis="public",
                        text="Every angle " * (3 + i % 7))
            w, h = sizes[i % len(sizes)]
            st["media_attachments"] = [
                {"type": "image", "url": f"https://pics.test/{sid}-{k}.jpg",
                 "preview_url": f"https://pics.test/{sid}-{k}_s.jpg",
                 "meta": {"small": {"width": w // 4, "height": h // 4},
                          "original": {"width": w, "height": h}}}
                for k in range(1 + i % 3)]
            st["sensitive"] = True
            if i % 2:
                st["spoiler_text"] = "NSFW 18+"
            self.world.add(st, home=True)

    def _overlaps(self, view):
        stray = [c for c in view.body.children() if hasattr(c, "spec") and c.isVisible()
                 and view.rows.get(c.spec.key) is not c]
        bad = [("stray", c.spec.key, c.geometry().getRect()) for c in stray]
        keys = [k for k in view.order if k in view.rows]
        for a, b in zip(keys, keys[1:], strict=False):
            ra, rb = view.rows[a], view.rows[b]
            need = view._measure(ra, view._width)
            if ra.geometry().bottom() >= rb.geometry().top() or ra.height() < need:
                bad.append((a, ra.geometry().getRect(), need, b, rb.geometry().getRect()))
        for k in keys:  # a card made again shows one body: the old one is gone from sight
            row = view.rows[k]
            body = getattr(row, "body", None)
            if body is None:
                continue
            seen = [c for c in row.children() if isinstance(c, type(body)) and c.isVisible()
                    and c is not body and c.objectName() == body.objectName()]
            if seen:
                bad.append(("two bodies", k))
        return bad

    def test_pictures_and_new_posts_keep_the_places(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QColor, QPixmap

        self._pictures(30, 100)

        def get(url, cb, *a, **k):  # pictures come a little later, as from the network
            def give():
                pm = QPixmap(900, 700)
                pm.fill(QColor("#c08080"))
                try:
                    cb(pm)
                except RuntimeError:
                    pass
            if url.endswith("0.jpg") or url.endswith("_s.jpg") and hash(url) % 2:
                give()  # in the cache already: at once, inside the card's building
            else:
                QTimer.singleShot(30, give)
        self.win.images.get = get
        self.win.ctx.cfg["feed"]["sensitive_media"] = "show"
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("home")
        lane = self.win.lane_widgets["home"]
        view = lane.view
        self.pump(until=lambda: len(view.rows) > 3 and not view._pending)
        self.pump(0.5)
        self.assertEqual(self._overlaps(view), [])
        sb = view.verticalScrollBar()
        sb.setValue(sb.maximum() // 2)
        self.pump(0.5)
        self.assertEqual(self._overlaps(view), [])
        for n in range(3):  # new posts come in on top, again and again
            self._pictures(2, 200 + 2 * n)
            self.core.poll_once()
            lane.refresh()
            self.pump(0.6)
            self.assertEqual(self._overlaps(view), [], f"after new posts #{n}")
            sb.setValue(0 if n % 2 else sb.maximum())
            self.pump(0.4)
            self.assertEqual(self._overlaps(view), [], f"after a jump #{n}")

        # likes and boosts counted anew on a refresh: only the row of buttons is made
        # again, the card (its pictures) stays — and never shows two of itself
        bodies = {k: view.rows[k].body for k in view.order if hasattr(view.rows[k], "body")}
        for st in self.world.statuses.values():
            st["favourites_count"] = st.get("favourites_count", 0) + 5
        self.core.poll_once()
        lane.refresh()
        for _ in range(3):
            self.app.processEvents()
        self.assertEqual(self._overlaps(view), [])
        kept = [k for k in bodies if k in view.rows]
        self.assertTrue(kept)
        self.assertTrue(all(view.rows[k].body is bodies[k] for k in kept))
        from PySide6.QtWidgets import QToolButton
        texts = [b.text() for k in kept
                 for b in view.rows[k].actions_box.findChildren(QToolButton)]
        self.assertTrue(any(t.endswith("5") for t in texts), texts[:8])


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class LaneHoleTest(unittest.TestCase):
    setUpClass = smoke.QtSmokeTest.__dict__["setUpClass"]
    setUp = smoke.QtSmokeTest.setUp
    tearDown = smoke.QtSmokeTest.tearDown
    pump = smoke.QtSmokeTest.pump
    _pictures = LanePlacesTest._pictures

    def test_a_hole_is_mended(self):
        """The screen empty with cards to show there (a lane opened blank at its end, the
        read posts above, 29.10): the lane says so in the log and builds them."""
        self._pictures(30, 100)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("home")
        view = self.win.lane_widgets["home"].view
        self.pump(until=lambda: len(view.rows) > 3 and not view._pending)
        for key in list(view.rows):  # lost, as if never built
            view._let_go(key)
        with self.assertLogs("fedtail", "WARNING") as said:
            view._check_holes()
        self.assertIn("hole in a lane", said.output[0])
        self.assertTrue(view.rows)

    def test_one_cards_room_left_blank_is_mended(self):
        """Not only a screen mostly empty: one card's room left blank (the last post at
        the lane's end, then a post's height of nothing, 29.10) is a hole too; a lane
        whose places are true has none."""
        self._pictures(30, 100)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("home")
        view = self.win.lane_widgets["home"].view
        self.pump(until=lambda: len(view.rows) > 3 and not view._pending)
        self.pump(0.3)
        view._hole_said = 0
        with self.assertNoLogs("fedtail.frontends.qt.feedview", "WARNING"):
            view._check_holes()
        sb = view.verticalScrollBar()
        vt, vh = sb.value(), view.viewport().height()
        key = next(k for k in view.order if view._ys[k] > vt + 20
                   and view._ys[k] + view.rows[k].height() < vt + vh)
        view._let_go(key)  # its room on screen, nothing in it
        with self.assertLogs("fedtail.frontends.qt.feedview", "WARNING") as said:
            view._check_holes()
        self.assertIn("empty", said.output[0])
        self.assertIn(key, view.rows)  # built again where it stands

    def test_a_layout_inside_a_layout_leaves_no_card_at_old_places(self):
        """The body's new size moves the scroll, the scroll builds cards, and they lay
        the lane out again inside the first layout: the first must not put the cards
        back at its old places after (all drawn lower by a card, 29.10)."""
        self._pictures(30, 100)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("home")
        view = self.win.lane_widgets["home"].view
        self.pump(until=lambda: len(view.rows) > 3 and not view._pending)
        self.pump(0.3)
        first = view.order[0]
        real = view.body.setFixedSize
        inner = []

        def resized(*a):
            real(*a)
            if not inner:  # once: a card above grew meanwhile, the lane laid out again
                inner.append(1)
                view._h[first] = (view._width, view._h[first][1] + 300)
                view._lay_out()
        view.body.setFixedSize = resized
        try:
            view._lay_out()
        finally:
            view.body.setFixedSize = real
        for k in view.order:
            self.assertEqual(view.rows[k].y(), view._ys[k], k)

    def test_a_card_drawn_elsewhere_or_hidden_is_a_hole(self):
        """The check looks at what Qt draws, not at the places as they should be: the
        last card hidden, or left where it stood, is a blank (under the last post after
        a new one came, 29.10 — the log said nothing); mended, it is back in place."""
        self._pictures(30, 100)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("home")
        view = self.win.lane_widgets["home"].view
        self.pump(until=lambda: len(view.rows) > 3 and not view._pending)
        self.pump(0.3)
        sb = view.verticalScrollBar()
        vt, vh = sb.value(), view.viewport().height()
        key = next(k for k in view.order if view._ys[k] > vt + 20
                   and view._ys[k] + view.rows[k].height() < vt + vh)
        row = view.rows[key]
        row.hide()
        view._hole_said = 0
        with self.assertLogs("fedtail.frontends.qt.feedview", "WARNING") as said:
            view._check_holes()
        self.assertIn("empty", said.output[0])
        self.assertTrue(view.rows[key].isVisibleTo(view.body))
        view.rows[key].move(row.x(), row.y() + 5000)  # left elsewhere
        view._hole_said, view._mended_at = 0, None
        with self.assertLogs("fedtail.frontends.qt.feedview", "WARNING"):
            view._check_holes()
        self.assertEqual(view.rows[key].y(), view._ys[key])


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class LaneStoodTest(unittest.TestCase):
    setUpClass = smoke.QtSmokeTest.__dict__["setUpClass"]
    setUp = smoke.QtSmokeTest.setUp
    tearDown = smoke.QtSmokeTest.tearDown
    pump = smoke.QtSmokeTest.pump
    _pictures = LanePlacesTest._pictures

    def test_opens_where_the_reader_stood_and_says_where_it_stands(self):
        """The lane opens on the card the reader read last, in whatever interface
        (LaneModel.stood) — at the bottom as it was read; new posts under it since: the
        first of them on top (13.11); read on, the last card seen whole goes back
        to the core (not the one on top: the place crept up with every opening, 29.10)."""
        self._pictures(20, 100)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.core.set_state("stood.home", "110")
        self.win.select_lane("home")
        view = self.win.lane_widgets["home"].view
        self.pump(until=lambda: "110" in view.rows and not view._pending)
        self.pump(0.5)
        top = view.verticalScrollBar().value()
        lm = self.win.lane_widgets["home"].lm
        key, where = lm.start(lm.build(positioned=True).specs)
        if where == "top":  # the first new one under the place read: on top
            self.assertNotEqual(key, "110")
            self.assertLessEqual(abs(view._ys[key] - 6 - top), 2)
        else:
            bottom = top + view.viewport().height()
            self.assertLessEqual(abs(view._ys["110"] + view.strip.height("110") - bottom), 12)
        view._touched_at = __import__("time").monotonic()  # read by hand, as a reader
        view._target = None
        # 116 whole at the screen's bottom, the one over it cut by the top
        # the layout settled first (a picture's height coming in moves the cards under
        # the scroll: measured mid-way, the card read was off by one under load)
        for _ in range(20):
            view.verticalScrollBar().setValue(view._ys["116"] + view.strip.height("116")
                                              - view.viewport().height() + 4)
            self.pump(0.1)
            self.pump(until=lambda: not view._pending)
            want = view._ys["116"] + view.strip.height("116") - view.viewport().height() + 4
            if view.verticalScrollBar().value() == want:
                break
        vtop, vh = view.verticalScrollBar().value(), view.viewport().height()
        view._emit_seen()
        got = self.core.get_state("stood.home")
        # the last card seen whole, not the one on top, cut: what was read last
        self.assertGreaterEqual(view._ys[got], vtop - 2)
        self.assertLessEqual(view._ys[got] + view.strip.height(got), vtop + vh + 2)
        after = view.order[view.order.index(got) + 1]
        self.assertGreater(view._ys[after] + view.strip.height(after), vtop + vh + 2)
        sb = view.verticalScrollBar()  # read to the end: no place kept, it opens as ever
        for _ in range(20):  # the end settled: cards built near it grow it (CI, 18.11)
            sb.setValue(sb.maximum())
            self.pump(0.1)
            self.pump(until=lambda: not view._pending)
            if sb.value() == sb.maximum():
                break
        view._target = None
        view._emit_seen()
        self.assertEqual(self.core.get_state("stood.home"), "")


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class LaneStrayTest(unittest.TestCase):
    setUpClass = smoke.QtSmokeTest.__dict__["setUpClass"]
    setUp = smoke.QtSmokeTest.setUp
    tearDown = smoke.QtSmokeTest.tearDown
    pump = smoke.QtSmokeTest.pump
    _pictures = LanePlacesTest._pictures

    def test_no_card_stands_unowned_and_no_key_twice(self):
        """A card on the lane that the lane doesn't own goes, said in the log (two posts
        drawn in one place, 29.10); the same card twice in the specs takes one place."""
        from fedtail.frontends.qt.card import row_class
        self._pictures(12, 100)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("home")
        view = self.win.lane_widgets["home"].view
        self.pump(until=lambda: len(view.rows) > 3 and not view._pending)
        key = view.order[0]
        spec = view.model[view._index[key]]
        stray = row_class(spec)(spec, view.ctx)
        stray.setParent(view.body)
        stray.show()
        with self.assertLogs("fedtail.frontends.qt.feedview", "WARNING") as said:
            self.assertEqual(view._strays(), 1)
        self.assertIn("no one owns", said.output[0])
        self.assertTrue(stray.isHidden())
        self.assertEqual(view._strays(), 0)  # the lane's own cards stay
        before = view._total
        view.set_specs(list(view.model) + [view.model[-1]])
        self.assertEqual(view._total, before)
        self.assertEqual(len(view.strip.keys), len(set(view.strip.keys)))

    def test_the_card_on_top_going_keeps_the_place(self):
        """A follow request answered: its row, on top of the screen, goes — the lane
        jumped up to its start (02.11); the next card holds the place now."""
        self._pictures(12, 100)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("home")
        view = self.win.lane_widgets["home"].view
        self.pump(until=lambda: len(view.rows) > 3 and not view._pending)
        keys = [s.key for s in view.model]
        mid = keys[len(keys) // 2]
        sb = view.verticalScrollBar()
        sb.setValue(view._ys[mid])
        self.pump()
        top = view._anchor()[0]
        below = keys[keys.index(top) + 1]
        where = view._ys[below] - sb.value()
        view.set_specs([s for s in view.model if s.key != top])
        self.pump()
        self.assertGreater(sb.value(), 0)
        self.assertAlmostEqual(view._ys[below] - sb.value(), where, delta=4)


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class HoverTest(unittest.TestCase):
    setUpClass = smoke.QtSmokeTest.__dict__["setUpClass"]
    setUp = smoke.QtSmokeTest.setUp
    tearDown = smoke.QtSmokeTest.tearDown
    pump = smoke.QtSmokeTest.pump

    def test_the_tools_alike_in_every_theme(self):
        """08.11: point puts #abc under the post, and the tools moved left of it — over
        the name and the face. In every built-in theme: the tools seen, at the top right,
        over neither the #abc, nor the name, nor the face."""
        from pathlib import Path

        from PySide6.QtCore import QEvent, QPointF, QRect
        from PySide6.QtGui import QEnterEvent
        from PySide6.QtWidgets import QLabel

        from fedtail.frontends.qt.card import ClickLabel
        self.win.resize(1100, 800)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("home")
        view = self.win.lane_widgets["home"].view
        names = sorted(f.stem for f in (Path(__file__).resolve().parent.parent /
                                        "fedtail" / "data" / "themes").glob("*.toml"))
        self.assertIn("point", names)
        p = QPointF(5, 5)
        for name in names:
            self.win.try_theme(name)
            self.pump(until=lambda: "011" in view.rows)
            self.pump(0.05)
            row = view.rows["011"]
            row.enterEvent(QEnterEvent(p, p, p))
            box = row.own_tools
            self.assertIsNotNone(box, name)
            self.assertTrue(box.isVisible(), name)
            host = box.parentWidget()
            tools = box.geometry()
            self.assertGreater(tools.left(), host.width() // 2, name)  # the right half
            self.assertLessEqual(tools.right(), host.width(), name)

            def place(w, host=host):
                return QRect(w.mapTo(host, w.rect().topLeft()), w.size())
            others = [w for w in host.findChildren(QLabel)
                      if w.isVisible() and (w.objectName() in ("shortId", "name")
                                            or isinstance(w, ClickLabel))
                      and not box.isAncestorOf(w)]
            for w in others:
                self.assertFalse(tools.intersects(place(w)),
                                 f"{name}: the tools over {w.objectName() or 'the face'}")
            row.leaveEvent(QEvent(QEvent.Type.Leave))
        self.win.try_theme("system")

    def test_the_post_under_the_mouse_is_lit(self):
        """ui.additional_highlight (point.im): the post under the mouse has its buttons lit;
        its tools (ui.hover_tools) at the top right — someone's: open, copy…; my own one's
        ✎ ✕ too — and out of its ⋯ menu (08.11); off the mouse, gone."""
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QEnterEvent

        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("home")
        view = self.win.lane_widgets["home"].view
        self.pump(until=lambda: "010" in view.rows and "011" in view.rows)
        self.assertTrue(view.ctx.cfg["ui"]["additional_highlight"])  # on by default
        mine, theirs = view.rows["010"], view.rows["011"]
        p = QPointF(5, 5)
        from PySide6.QtWidgets import QToolButton
        theirs.enterEvent(QEnterEvent(p, p, p))
        tools = [b.property("tool") for b in theirs.own_tools.findChildren(QToolButton)]
        self.assertEqual(tools[:2], ["open", "copy_link"])
        self.assertNotIn("edit", tools)
        self.assertTrue(theirs.own_tools.isVisible())
        self.assertEqual(theirs.actions_box.property("hover"), "true")
        menu = [a.text() for a in smoke.every_action(theirs.ensure_menu())]
        from fedtail import i18n
        self.assertNotIn(i18n._("open_browser"), menu)  # it's over the post now
        self.assertIn(i18n._("why_here"), menu)
        theirs.leaveEvent(QEvent(QEvent.Type.Leave))
        mine.enterEvent(QEnterEvent(p, p, p))
        self.assertTrue(mine.own_tools.isVisible())
        self.assertIn("delete", [b.property("tool")
                                 for b in mine.own_tools.findChildren(QToolButton)])
        self.assertEqual(mine.actions_box.property("hover"), "true")
        mine.leaveEvent(QEvent(QEvent.Type.Leave))
        self.assertFalse(mine.own_tools.isVisible())
        self.assertEqual(mine.actions_box.property("hover"), "false")
        # a theme tried from the menu whose card has no rich header — chat (QIP, MRA,
        # Psi), compact (juick, terminal): the tools all the same, over the corner (08.11)
        for name in ("psi", "juick"):
            self.win.try_theme(name)
            self.pump(until=lambda: "011" in view.rows)
            row = view.rows["011"]
            row.enterEvent(QEnterEvent(p, p, p))
            self.assertIsNotNone(row.own_tools, name)
            self.assertTrue(row.own_tools.isVisible(), name)
            self.assertNotIn(i18n._("open_browser"),
                             [a.text() for a in smoke.every_action(row.ensure_menu())])
            row.leaveEvent(QEvent(QEvent.Type.Leave))
        self.win.try_theme("system")
        self.pump(until=lambda: "011" in view.rows)
        theirs = view.rows["011"]
        view.ctx.cfg["ui"]["additional_highlight"] = False  # off: nothing lit
        theirs.enterEvent(QEnterEvent(p, p, p))
        self.assertNotEqual(theirs.actions_box.property("hover"), "true")
        view.ctx.cfg["ui"]["additional_highlight"] = True


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class QuietFfmpegTest(unittest.TestCase):
    def test_every_player_quiets_ffmpeg(self):
        """FFmpeg says only its errors: a looping gif of an old pixel format printed a
        "[swscaler] deprecated pixel format" line every frame (29.10). Qt resets the level
        when its plugin loads, so each player made sets it again."""
        from unittest import mock

        from PySide6.QtCore import QObject
        from PySide6.QtWidgets import QApplication
        try:
            import PySide6.QtMultimedia  # noqa: F401
        except ImportError:  # Debian's python3-pyside6 without its multimedia part
            self.skipTest("no QtMultimedia")

        from fedtail.frontends.qt import player
        QApplication.instance() or QApplication([])
        said = []
        with mock.patch.object(player, "_avutils", lambda: (said.append,)):
            player.new_player(QObject())
        self.assertEqual(said, [player.AV_LOG_FATAL])
        with mock.patch.dict("os.environ", {"FEDTAIL_FFMPEG_LOG": "1"}):
            self.assertFalse(player.quiet_ffmpeg())


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class LaneEventHeightsTest(unittest.TestCase):
    setUpClass = smoke.QtSmokeTest.__dict__["setUpClass"]
    setUp = smoke.QtSmokeTest.setUp
    tearDown = smoke.QtSmokeTest.tearDown
    pump = smoke.QtSmokeTest.pump

    def test_a_lane_drawn_again_keeps_the_event_rows_heights(self):
        """The author's logs, 10-12.12: "the screen moved +486 px by itself", held by an
        event row. A lane drawn again made its event rows anew and measured them at once —
        4 px, the new card not shown yet (Qt shows it at the next turn): every place of the
        lane shrank by 76 px a row, the screen went with them, and back a moment later."""
        import dataclasses

        from PySide6.QtCore import QTimer

        from .fakes import ME, NEWS
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        for i in range(60):
            n = self.world.act(f"f{i:02d}", "favourite", NEWS,
                               status(f"3{i:02d}", ME, minute=i % 50, vis="public"))
            n["created_at"] = f"2026-12-01T10:{i:02d}:00.000Z"
        self.core.poll_once()
        self.pump(0.2)
        self.win.select_lane("activity")
        view = self.win.lane_widgets["activity"].view
        self.pump(until=lambda: len(view.keys()) > 30)
        self.pump(0.5)
        view.scroll_to(view.keys()[-30], "top")
        self.pump(0.5)
        view._touched()
        sb = view.verticalScrollBar()
        sb.setValue(sb.value() + 10)
        self.pump(0.5)
        before = {k: v[1] for k, v in view.strip.h.items()}
        held, value = view._anchor(), sb.value()
        self.assertGreater(len(view.rows), 10)
        QTimer.singleShot(0, lambda: None)
        view.set_specs([dataclasses.replace(sp) for sp in view.model], keep_position=True)
        # at once, before the event loop turns: the heights the rows will have, the screen
        # where it was
        after = {k: v[1] for k, v in view.strip.h.items()}
        self.assertEqual([(k, before[k], after[k]) for k in before if before[k] != after.get(k)],
                         [])
        self.assertEqual((view._anchor(), sb.value()), (held, value))


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class LaneFilterKeepsPlaceTest(unittest.TestCase):
    setUpClass = smoke.QtSmokeTest.__dict__["setUpClass"]
    setUp = smoke.QtSmokeTest.setUp
    tearDown = smoke.QtSmokeTest.tearDown
    pump = smoke.QtSmokeTest.pump

    def test_switching_a_kind_off_keeps_the_reading_place(self):
        """The author, 12.12: pictures switched off in a lane, the screen stood among old
        read gifs. The reader's place is the nearest card that stays."""
        for i in range(60):
            st = status(f"{600 + i:03d}", BOB, minute=i % 60, vis="public", text=f"post {i}")
            kind = "image" if i % 3 else "gifv"  # two pictures, then a gif
            st["media_attachments"] = [{"type": kind, "url": f"https://pics.test/{i}.jpg",
                                       "preview_url": f"https://pics.test/{i}_s.jpg",
                                       "meta": {"small": {"width": 100, "height": 100}}}]
            self.world.add(st, home=True)
        self.win.start()
        self.pump(until=lambda: self.core.me is not None)
        self.core.poll_once()
        self.win.select_lane("home")
        lane = self.win.lane_widgets["home"]
        view = lane.view
        self.pump(1.0)
        self.assertGreater(len(view.model), 30)
        keys = [s.key for s in view.model]
        target = keys[len(keys) // 2]
        view._touched()
        sb = view.verticalScrollBar()
        sb.setValue(view._ys[target] - 10)
        self.pump(0.5)
        view._touched()
        here = view._anchor()[0]
        pos = {k: i for i, k in enumerate(keys)}
        with self.assertLogs("fedtail.frontends.qt.feed", "INFO") as said:
            lane.media_filter._toggle("image", False)
        self.assertIn("funnel on", said.output[0])  # said in the log, with the places
        self.pump(1.0)
        after = view._anchor()[0]
        now = [s.key for s in view.model]
        self.assertLess(len(now), len(keys))
        # the first card at or below the old place that stays (or the old one)
        stays = next(k for k in keys[pos[here]:] if k in now)
        self.assertIn(after, (stays, now[max(0, now.index(stays) - 1)]), (here, after, stays))
