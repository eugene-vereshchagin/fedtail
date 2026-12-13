"""The starting screen's words (common/connecting.start_words): what the start waits for
now — the core, the server, which lane of the first round (13.12, the author: one
"loading the lanes…" stood over all of it)."""

import types
import unittest

from fedtail import i18n
from fedtail.frontends.common.connecting import start_words


class Core:
    def __init__(self, me=None, at=None):
        self.me, self.auth = me, {"server": "https://social.example/"}
        self.lanes = [types.SimpleNamespace(name="home", source="home"),
                      types.SimpleNamespace(name="list:7", source="list:7")]
        self._at = at

    def poll_state(self):
        out = {"busy": True}
        if self._at:
            out["at"] = self._at
        return out

    def lane_title(self, name):
        return {"home": "Home", "list:7": "Friends"}[name]


class StartWordsTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.setup, i18n.current_language())
        i18n.setup("en")

    def test_each_step_says_what_it_waits_for(self):
        self.assertEqual(start_words(None), "Starting fedtail…")
        self.assertEqual(start_words(Core()), "Connecting to social.example…")
        self.assertEqual(start_words(Core(me={"id": "1"})),
                         "Getting the lanes from the server…")
        self.assertEqual(
            start_words(Core(me={"id": "1"}, at={"done": 2, "of": 12, "source": "list:7"})),
            "Getting the lanes: Friends (3 of 12)…")
        self.assertEqual(  # a source no lane shows (a watched account): the count only
            start_words(Core(me={"id": "1"}, at={"done": 4, "of": 12, "source": "x"})),
            "Getting the lanes: 5 of 12…")

    def test_the_core_says_how_far_its_round_is(self):
        from fedtail.core.poll import PollMixin
        c = types.SimpleNamespace(_last_poll_ok=None, _polling=True, _starting=False,
                                  _fails_in_row=0, _round_at=(1, 5, "home"))
        self.assertEqual(PollMixin.poll_state(c)["at"], {"done": 1, "of": 5, "source": "home"})
        c._polling, c._round_at = False, None
        self.assertNotIn("at", PollMixin.poll_state(c))


if __name__ == "__main__":
    unittest.main()
