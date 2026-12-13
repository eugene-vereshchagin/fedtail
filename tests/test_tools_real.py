"""tools/real.py, the dev tools' --real: the copy of your profile they run on."""

import unittest

from .test_core import TmpDir


class RealCopyTest(TmpDir):
    def test_the_copy_never_syncs(self):
        """13.12: the sync key is never copied (AGENTS.md), so a profile with sync on
        filled every --real report with "no key on this device" over the problems worth
        reading. The copy's settings have no sync place; the rest is the profile's."""
        from tools import real
        (self.tmp / "config.toml").write_text(
            '[sync]\nurl = "https://sync.example"\n'
            '[ui]\ntheme = "point"\n', "utf-8")
        cfg = real.config({"dir": self.tmp, "profile": ""}, ui={"layout": "single"})
        self.assertEqual((cfg["sync"]["url"], cfg["sync"]["folder"], cfg["sync"]["webdav"]),
                         ("", "", ""))
        self.assertEqual(cfg["ui"]["theme"], "point")
        self.assertEqual(cfg["ui"]["layout"], "single")


if __name__ == "__main__":
    unittest.main()
