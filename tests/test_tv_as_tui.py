"""The terminal's own tests once more, with --ui tv's app in its place.

tv is the terminal's app (frontends/tui) in other clothes: it has to do everything the
terminal does, the same way. So every test of the terminal runs here again with TvApp
where FedtailApp was (the tests import it inside themselves, so a patch reaches them).
What only the terminal's layout makes true is skipped in SKIP, with the reason.
tv's own (the menus, the windows, the dialogs) is tests/test_tv.py.

tv is held against the terminal only — not against the Qt and GTK windows: it is a
terminal interface, and what the terminal lacks next to the windows it lacks too
(docs/src/parity.toml)."""

import importlib
import unittest
from unittest import mock

MODULES = (
    "tests.test_tui", "tests.test_cov_tui_app", "tests.test_cov_tui_host",
    "tests.test_cov_tui_screens", "tests.test_parity_tui", "tests.test_parity_tui_bits",
    "tests.test_parity_common", "tests.test_tui_accounts", "tests.test_tui_api",
    "tests.test_tui_emoji_drafts", "tests.test_tui_media", "tests.test_tui_places",
    "tests.test_tui_timed", "tests.test_tui_pictures", "tests.test_merged",
)

# test id (module.Class.test) → why it doesn't hold for tv
SKIP = {
    "tests.test_tui.TuiTest.test_lane_keys_profile_activity_requests":
        "the profile's header at the screen's row 0 is the terminal's layout; tv's is under "
        "the menu bar and its window's frame (tests/test_tv.py checks it there)",
}


def as_tv(cls, tv_app):
    """A subclass of a terminal's test case whose every test runs with TvApp."""
    def setUp(self):
        patcher = mock.patch("fedtail.frontends.tui.app.FedtailApp", tv_app)
        patcher.start()
        self.addCleanup(patcher.stop)
        cls.setUp(self)
    return type(f"Tv{cls.__name__}", (cls,), {"setUp": setUp, "__module__": __name__,
                                               "__qualname__": f"Tv{cls.__name__}"})


def load_tests(loader, _standard, _pattern):
    suite = unittest.TestSuite()
    try:
        from fedtail.frontends.tv.app import TvApp
    except ImportError:  # no Textual: the terminal's own tests skip themselves too
        return suite
    for name in MODULES:
        module = importlib.import_module(name)
        for cls in list(vars(module).values()):
            if not (isinstance(cls, type) and issubclass(cls, unittest.TestCase)
                    and cls.__module__ == name):
                continue
            sub = as_tv(cls, TvApp)
            for test_name in loader.getTestCaseNames(sub):
                why = SKIP.get(f"{name}.{cls.__name__}.{test_name}")
                if why:
                    setattr(sub, test_name, unittest.skip(why)(getattr(cls, test_name)))
            suite.addTests(loader.loadTestsFromTestCase(sub))
    return suite
