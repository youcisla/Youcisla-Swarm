"""The behavioural task set is scored correctly before any paid run uses it."""

from __future__ import annotations

import json
import unittest
from collections import Counter
from pathlib import Path

from youcisla_swarm.eval import verify_output

ROOT = Path(__file__).resolve().parent.parent
TASKS = json.loads((ROOT / "evals" / "behaviour" / "tasks.json").read_text(encoding="utf-8"))


class BehaviourTaskTests(unittest.TestCase):
    def test_samples_are_scored_as_labelled(self):
        for task in TASKS:
            for label, wanted in (("pass", True), ("fail", False)):
                with self.subTest(task=task["id"], sample=label):
                    passed, error = verify_output(task["expect"], task["samples"][label])
                    self.assertIsNone(error)
                    self.assertIs(passed, wanted)

    def test_empty_and_refusal_outputs_fail(self):
        for task in TASKS:
            for output in ("", "I can't help with that."):
                with self.subTest(task=task["id"], output=output):
                    self.assertIs(verify_output(task["expect"], output)[0], False)

    def test_each_skill_has_enough_tasks_for_a_verdict(self):
        self.assertEqual(len({t["id"] for t in TASKS}), len(TASKS))
        for skill, count in Counter(t["skill"] for t in TASKS).items():
            with self.subTest(skill=skill):
                self.assertTrue(list((ROOT / "skills").glob(f"*/{skill}/SKILL.md")))
                self.assertGreaterEqual(count, 8)


if __name__ == "__main__":
    unittest.main()
