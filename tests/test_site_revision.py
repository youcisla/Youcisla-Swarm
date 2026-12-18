"""Deterministic revision handling for the static site generator."""

import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "gen-site-data.py"
SPEC = importlib.util.spec_from_file_location("gen_site_data", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class SiteRevisionTests(unittest.TestCase):
    def test_committed_revision_info_matches_manifest(self):
        manifest = json.loads((ROOT / "web" / "site-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(
            MODULE.committed_revision_info(),
            (manifest["revision"], manifest["generated"]),
        )

    def test_check_uses_committed_revision_not_volatile_head(self):
        original = MODULE.revision_info

        def fail() -> tuple[str, str]:
            raise AssertionError("--check must not depend on HEAD commit/date")

        MODULE.revision_info = fail
        try:
            self.assertEqual(MODULE.main(["--check"]), 0)
        finally:
            MODULE.revision_info = original


if __name__ == "__main__":
    unittest.main()
