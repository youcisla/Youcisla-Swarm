"""The scorecard adds up, and nothing earns points without a source."""

import importlib.util
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("scorecard", ROOT / "scripts" / "scorecard.py")
CARD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CARD)


class ScorecardTests(unittest.TestCase):
    def setUp(self):
        self.card = json.loads((CARD.FOLDER / "criteria.json").read_text(encoding="utf-8"))
        self.recorded = json.loads((CARD.FOLDER / "recorded.json").read_text(encoding="utf-8"))
        self.items = [item for area in self.card["areas"] for item in area["criteria"]]

    def test_the_points_add_up_to_100(self):
        self.assertEqual(sum(item["max"] for item in self.items), 100)
        self.assertEqual(len({item["id"] for item in self.items}), len(self.items))

    def test_recorded_results_have_a_source_and_measured_ones_are_not_typed_in(self):
        measured = {*CARD.FAST, *CARD.TESTS, *CARD.routing(), "speed", "mcp-start"}
        known = {item["id"] for item in self.items}
        self.assertLessEqual(measured, known)
        for name, result in self.recorded["results"].items():
            with self.subTest(criterion=name):
                self.assertIn(name, known - measured)
                self.assertTrue(0 <= result["share"] <= 1)
                self.assertTrue(result["seen"] and result["date"])

    def test_no_proof_means_no_points(self):
        lines = CARD.score(self.card, {})
        self.assertEqual(CARD.total(lines), 0)
        self.assertEqual({line["seen"] for line in lines}, {"Not proven yet"})

    def test_the_page_shows_the_last_score(self):
        page = CARD.PAGE.read_text(encoding="utf-8")
        shown = re.search(r"\*\*([\d.]+) of 100\.\*\*", page)
        self.assertEqual(float(shown.group(1)), self.recorded["history"][-1]["score"])


if __name__ == "__main__":
    unittest.main()
