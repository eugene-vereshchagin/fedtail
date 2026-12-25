"""Friendica in the GTK window: the dislike button beside the like, the software's word in
a card's head, a post's title over its text, the editor's title field and circles."""

import unittest

from fedtail import i18n
from fedtail.frontends.common.cardtext import origin_bit
from fedtail.model import real

from .fakes import BOB, FakeApi, FakeFriendicaApi, status
from .test_friendica import friendica_status
from .test_gtk_smoke import HAVE_GTK, _GtkBase, _walk, pump

if HAVE_GTK:  # the module loads where GTK isn't (Windows, the Debian job without it)
    from gi.repository import Gtk


def _card(test, sid):
    lane = test._lane("home")
    return next(c for c in lane.rows.values() if c.post.id == sid)


def _labels(widget):
    return [w.get_label() for w in _walk(widget) if isinstance(w, Gtk.Label)]


def _thumbs(card):
    return [b for b in _walk(card.actions) if isinstance(b, Gtk.Button)
            and "👎" in "".join(_labels(b))]


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkFriendicaTest(_GtkBase):
    API = FakeFriendicaApi

    def extra_posts(self, w):
        w.add(friendica_status("020", BOB, minute=20, text="<p>из Friendica</p>", dislikes=2,
                               title="Мой заголовок"), home=True)
        w.lists["7"] = {"id": "7", "title": "Друзья", "exclusive": False, "members": set()}

    def test_dislike_button_toggles(self):
        card = _card(self, "020")
        self.assertEqual(len(_thumbs(card)), 1)
        self.assertIn("2", "".join(_labels(_thumbs(card)[0])))
        self.win.on_link("fedtail:dislike/020")
        self.assertTrue(pump(lambda: card.post.disliked, 5))
        self.assertEqual(self.world.dislike_calls[-1], ("020", True))
        self.assertTrue(any("ft-active" in b.get_css_classes() for b in _thumbs(card)))
        self.win.on_link("fedtail:dislike/020")
        self.assertTrue(pump(lambda: not card.post.disliked, 5))
        self.assertEqual(self.world.dislike_calls[-1], ("020", False))

    def test_origin_and_title(self):
        card = _card(self, "020")
        self.assertTrue(card.origin_label.get_text().endswith("Friendica"))
        self.assertIn("Friendica", card.origin_label._ft_tip)
        self.assertEqual(card.title_label.get_text(), "Мой заголовок")
        self.assertIn("<b>", card.title_label.get_label())
        self.win.cfg["ui"]["origin_mark"] = False  # the switch
        self.assertIsNone(origin_bit(real(card.entry), self.win.cfg))

    def test_the_editor_has_title_and_circles(self):
        dlg = self.win.compose()
        self.assertTrue(dlg.title_entry.get_visible())
        circle = i18n._("circle_choice", name="Друзья")
        model = dlg.vis.get_model()
        self.assertEqual([model.get_string(i) for i in range(model.get_n_items())][-1], circle)
        dlg.title_entry.set_text("Заголовок")
        dlg.buffer.insert_at_cursor("пост в круг")
        dlg.vis.set_selected(model.get_n_items() - 1)
        dlg.send()
        self.assertTrue(pump(lambda: self.world.friendica_posts, 5))
        self.assertEqual(self.world.friendica_posts[-1], ("Заголовок", "7"))

    def test_a_draft_to_a_circle_comes_back_to_it(self):
        self.core.save_draft("new", {"text": "в круг", "visibility": "circle:7"}, keep=True)
        self.assertEqual(self.win.compose().visibility(), "circle:7")

    def test_a_draft_to_a_circle_that_is_gone(self):
        self.core.save_draft("new", {"text": "в круг", "visibility": "circle:9"}, keep=True)
        self.assertEqual(self.win.compose().visibility(), "direct")

    def test_the_line_goes_no_wider_than_the_post_answered(self):
        from fedtail.frontends.gtk.split import InputDock
        self.world.add(status("021", BOB, minute=21, text="личное", vis="direct"),
                       home=True)
        self.core.poll_once()
        dock = InputDock(self.win)
        dock.set_visibility("public")
        dock._set_text("уже набрано")
        dock.set_target(self.win.view.by_id("021"))
        self.assertEqual(dock._text(), "уже набрано")
        self.assertEqual(dock.visibility, "direct")


@unittest.skipUnless(HAVE_GTK, "no GTK 4 or no display")
class GtkMastodonTest(_GtkBase):
    API = FakeApi

    def test_nothing_of_it_on_mastodon(self):
        card = _card(self, "011")
        self.assertEqual(_thumbs(card), [])
        self.assertFalse(hasattr(card, "title_label"))
        dlg = self.win.compose()
        self.assertFalse(dlg.title_entry.get_visible())
        self.assertEqual(dlg.vis.get_model().get_n_items(), 4)
        dlg.discard()


if __name__ == "__main__":
    unittest.main()
