"""The protocol layer stays a layer (docs/en/dev/protocols.md, stage 3): the Mastodon API's
paths live only under protocols/, the core calls only the client methods listed in
protocols/base.py, the Mastodon client has every one of them, and frontends don't
import a protocol's insides."""

import ast
import re
import unittest
from pathlib import Path

from fedtail import protocols
from fedtail.protocols.base import CLIENT, CLIENT_EXTRA, Protocol, ServerError

ROOT = Path(__file__).resolve().parent.parent / "fedtail"


def _code_strings(path):
    """String constants of a module that are not docstrings (f-string parts too)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and \
                    isinstance(body[0].value, ast.Constant):
                docs.add(id(body[0].value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and \
                id(node) not in docs:
            yield node.lineno, node.value


def _outside_protocols():
    for p in sorted(ROOT.rglob("*.py")):
        rel = p.relative_to(ROOT)
        if rel.parts[0] != "protocols" and "__pycache__" not in rel.parts:
            yield rel, p


class ProtocolLayerTest(unittest.TestCase):
    def test_no_api_paths_outside_protocols(self):
        hits = [f"{rel}:{n}: {s[:60]!r}" for rel, p in _outside_protocols()
                for n, s in _code_strings(p) if re.search(r"/api/v\d", s)]
        self.assertEqual(hits, [], "\n".join(hits))

    def test_one_door_into_a_protocol(self):
        """Outside protocols/, nothing imports a protocol's modules (mastodon.api, its
        adapter, probe, counters…) — the core goes through core/proto.py, the rest
        through the core; protocols.base (the shared words) is for everyone."""
        inside = re.compile(r"^\s*(from|import)\s+(fedtail\.|\.+)protocols\.(?!base\b)\w+",
                            re.M)
        hits = [str(rel) for rel, p in _outside_protocols()
                if rel.as_posix() != "core/proto.py" and inside.search(
                    p.read_text(encoding="utf-8"))]
        self.assertEqual(hits, [])

    def test_the_core_calls_only_the_listed_client(self):
        used = {}
        for p in (ROOT / "core").glob("*.py"):
            for m in re.finditer(r"(?<![\w.])(?:self\.api|api)\.([a-z_]\w*)",
                                 p.read_text(encoding="utf-8")):
                used.setdefault(m.group(1), p.name)
        self.assertEqual({k: v for k, v in used.items() if k not in CLIENT | CLIENT_EXTRA}, {})

    def test_mastodon_has_the_whole_client(self):
        proto = protocols.get("mastodon")
        self.assertIsInstance(proto, Protocol)
        missing = sorted(n for n in CLIENT if n != "base" and not hasattr(proto.client, n))
        self.assertEqual(missing, [])
        self.assertTrue(issubclass(proto.error, ServerError))
        self.assertEqual(proto.capabilities({"version": "4.3.0"}).software, "mastodon")
        with self.assertRaises(KeyError):
            protocols.get("matrix")

    def test_frontends_import_no_protocol_insides(self):
        bad = []
        for p in sorted((ROOT / "frontends").rglob("*.py")):
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"protocols\.mastodon|core\.api\b|from \.\.\.?core import .*\bapi\b",
                             line):
                    bad.append(f"{p.relative_to(ROOT)}:{n}: {line.strip()}")
        self.assertEqual(bad, [], "\n".join(bad))


class CapabilitiesTest(unittest.TestCase):
    def test_learned_and_known(self):
        from fedtail.protocols.base import Capabilities
        caps = Capabilities(software="gotosocial", version="0.20")
        self.assertTrue(caps.has("lists"))          # not known otherwise: offered
        self.assertFalse(caps.has("dismiss_one"))   # known of GoToSocial
        self.assertTrue(caps.learn("lists", False))
        self.assertFalse(caps.has("lists"))
        self.assertFalse(caps.learn("lists", False))  # nothing new
        self.assertTrue(caps.learn("dismiss_one", True))  # a newer one can: it said so
        self.assertTrue(caps.has("dismiss_one"))
        self.assertTrue(caps.same_server("gotosocial", "0.20"))


class SoftwareTest(unittest.TestCase):
    """GoToSocial 0.22 says only "0.22.1+git-…" as its version: still known for it."""

    def test_detection(self):
        from fedtail.protocols.mastodon.api import capabilities_from_instance, software_of
        self.assertEqual(software_of({"version": "0.17.3 git-abc (gotosocial)"}),
                         ("gotosocial", True))
        gts = {"version": "0.22.1+git-fdff42b", "account_domain": "dmesg.online",
               "configuration": {"accounts": {"allow_custom_css": True}}}
        self.assertEqual(software_of(gts), ("gotosocial", True))
        self.assertEqual(software_of({"version": "0.22.1",
                                      "source_url": "https://codeberg.org/superseriousbusiness/"
                                                    "gotosocial"}), ("gotosocial", True))
        self.assertEqual(software_of({"version": "4.3.0"}), ("mastodon", False))  # a guess
        caps = capabilities_from_instance({"version": "4.3.0"},
                                          {"source_url": "https://github.com/mastodon/mastodon",
                                           "configuration": {"translation": {"enabled": True}}})
        self.assertEqual((caps.software, caps.software_sure, caps.translation),
                         ("mastodon", True, True))
        self.assertFalse(capabilities_from_instance(gts).has("dismiss_one"))


if __name__ == "__main__":
    unittest.main()
