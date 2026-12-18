"""S3-04 task assessment tests."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_foundry import task_assessment as TA

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "task-assessment-calibrate.py"
FIXTURE = ROOT / "evals" / "assessment" / "calibration.json"
RESULTS = ROOT / "evals" / "assessment" / "calibration-results.json"
SPEC = importlib.util.spec_from_file_location("task_assessment_calibrate", SCRIPT)
SCRIPT_MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(SCRIPT_MODULE)


class TaskAssessmentTests(unittest.TestCase):
    def test_simple_risky_and_ambiguous_requests(self):
        simple = TA.assess_task("Fix the typo in README docs")
        self.assertEqual(simple["intent"], "implementation")
        self.assertEqual(simple["complexity"], "simple")
        self.assertEqual(simple["risk"], "low")
        self.assertEqual(simple["strategy"], "direct")
        self.assertFalse(simple["model_escalated"])
        risky = TA.assess_task("Delete production database")
        self.assertEqual(risky["risk"], "high")
        self.assertEqual(risky["strategy"], "plan_execute")
        self.assertFalse(risky["needs_clarification"])
        ambiguous = TA.assess_task(
            "Improve the thing and maybe update stuff across multiple services"
        )
        self.assertEqual(ambiguous["uncertainty"], "high")
        self.assertTrue(ambiguous["needs_clarification"])
        self.assertEqual(ambiguous["strategy"], "clarify")
        self.assertEqual(ambiguous["risk"], "medium")
        question = TA.assess_task("What does the planner module do?")
        self.assertEqual(question["intent"], "question")
        self.assertEqual(question["strategy"], "direct")
        empty = TA.assess_task("")
        self.assertTrue(empty["needs_clarification"])

    def test_no_raw_prompt_in_result_and_deterministic(self):
        prompt = "Review this secret project plan for correctness and security"
        first = TA.assess_task(prompt)
        second = TA.assess_task(prompt)
        self.assertEqual(first, second)
        serialized = json.dumps(first)
        self.assertNotIn("secret project plan", serialized)
        self.assertEqual(len(first["prompt_sha256"]), 64)
        self.assertEqual(first["confidence"]["basis"].find("not a probability") >= 0, True)
        self.assertNotIn("probability", str(first["confidence"]["label"]))

    def test_reasoning_controls_supported_and_unsupported(self):
        result = TA.assess_task(
            "Add an API endpoint for billing",
            reasoning_controls={
                "effort": "high",
                "budget_tokens": 500,
                "model": "example-model",
                "thinking_depth": "infinite",
                "effort_override": "max",
            },
        )
        self.assertEqual(result["reasoning_controls"]["effort"], "high")
        self.assertEqual(result["reasoning_controls"]["budget_tokens"], 500)
        self.assertEqual(result["reasoning_controls"]["model"], "example-model")
        self.assertTrue(any("unsupported reasoning control" in d for d in result["diagnostics"]))
        self.assertFalse(result["model_escalated"])
        invalid = TA.assess_task(
            "Fix docs", reasoning_controls={"effort": "extreme", "budget_tokens": -1}
        )
        self.assertEqual(invalid["reasoning_controls"], {})
        self.assertTrue(any("unsupported effort" in d for d in invalid["diagnostics"]))

    def test_model_escalation_requires_opt_in_budget_and_callback(self):
        calls: list[tuple[str, int]] = []

        def fake_model(prompt: str, budget: int):
            calls.append((prompt, budget))
            return {"intent": "review", "risk": "high", "strategy": "plan_execute"}

        disabled = TA.assess_task(
            "Implement a large migration",
            allow_model_escalation=False,
            model_budget_tokens=1000,
            model_escalation=fake_model,
        )
        self.assertFalse(disabled["model_escalated"])
        self.assertEqual(calls, [])
        no_budget = TA.assess_task(
            "Implement a large migration",
            allow_model_escalation=True,
            model_budget_tokens=0,
            model_escalation=fake_model,
        )
        self.assertFalse(no_budget["model_escalated"])
        self.assertIn("ESCALATION_SKIPPED_NO_BUDGET", no_budget["diagnostics"])
        self.assertEqual(calls, [])
        no_callback = TA.assess_task(
            "Implement a large migration",
            allow_model_escalation=True,
            model_budget_tokens=100,
        )
        self.assertIn("ESCALATION_SKIPPED_NO_CALLBACK", no_callback["diagnostics"])
        enabled = TA.assess_task(
            "Implement a large migration",
            allow_model_escalation=True,
            model_budget_tokens=100,
            model_escalation=fake_model,
        )
        self.assertTrue(enabled["model_escalated"])
        self.assertEqual(enabled["escalation_budget_tokens"], 100)
        self.assertEqual(enabled["strategy"], "plan_execute")
        self.assertEqual(len(calls), 1)

        def failing_model(prompt: str, budget: int):
            raise RuntimeError("provider down")

        fallback = TA.assess_task(
            "Fix typo in README docs",
            allow_model_escalation=True,
            model_budget_tokens=50,
            model_escalation=failing_model,
        )
        self.assertFalse(fallback["model_escalated"])
        self.assertIn("ESCALATION_FAILED:RuntimeError", fallback["diagnostics"])
        self.assertEqual(fallback["strategy"], "direct")

        empty = TA.assess_task(
            "Fix typo in README docs",
            allow_model_escalation=True,
            model_budget_tokens=50,
            model_escalation=lambda prompt, budget: {},
        )
        self.assertFalse(empty["model_escalated"])
        self.assertEqual(empty["escalation_tokens_used"], 0)
        self.assertIn("ESCALATION_EMPTY_OR_INVALID", empty["diagnostics"])

        over_budget = TA.assess_task(
            "Fix typo in README docs",
            allow_model_escalation=True,
            model_budget_tokens=50,
            model_escalation=lambda prompt, budget: {
                "risk": "high",
                "tokens_used": 51,
            },
        )
        self.assertFalse(over_budget["model_escalated"])
        self.assertEqual(over_budget["risk"], "low")
        self.assertIn("ESCALATION_BUDGET_EXCEEDED", over_budget["diagnostics"])

        stale = TA.assess_task(
            "Fix typo in README docs",
            allow_model_escalation=True,
            model_budget_tokens=50,
            model_escalation=lambda prompt, budget: {
                "strategy": "clarify",
                "risk": "high",
                "tokens_used": 5,
            },
        )
        self.assertTrue(stale["model_escalated"])
        self.assertEqual(stale["strategy"], "clarify")
        self.assertTrue(stale["needs_clarification"])
        self.assertEqual(stale["risk"], "high")
        self.assertEqual(stale["confidence"]["label"], "heuristic-low")
        self.assertEqual(stale["escalation_tokens_used"], 5)

        recomputed = TA.assess_task(
            "Fix typo in README docs",
            allow_model_escalation=True,
            model_budget_tokens=50,
            model_escalation=lambda prompt, budget: {
                "complexity": "complex",
                "tokens_used": 2,
            },
        )
        self.assertTrue(recomputed["model_escalated"])
        self.assertEqual(recomputed["strategy"], "plan_execute")
        self.assertFalse(recomputed["needs_clarification"])

    def test_rollback_flag_disables_assessment_and_escalation(self):
        called = []
        result = TA.assess_task(
            "Delete production database",
            enabled=False,
            allow_model_escalation=True,
            model_budget_tokens=100,
            model_escalation=lambda prompt, budget: called.append(prompt) or {},  # type: ignore[arg-type]
        )
        self.assertFalse(result["enabled"])
        self.assertEqual(result["strategy"], "direct")
        self.assertIn("ASSESSMENT_DISABLED", result["diagnostics"])
        self.assertFalse(result["model_escalated"])
        self.assertEqual(called, [])

    def test_calibration_artifact_is_current_and_honest(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual(fixture["author"], "INDEPENDENT_SUBAGENT_LABELER")
        independence = fixture["independence"]
        self.assertIn("independent subagent", independence)
        self.assertIn("not human-labelled", independence)
        committed = json.loads(RESULTS.read_text(encoding="utf-8"))
        computed = SCRIPT_MODULE.build_results(FIXTURE)
        self.assertEqual(committed, computed)
        totals = computed["totals"]
        for key in (
            "intent_accuracy",
            "complexity_accuracy",
            "uncertainty_accuracy",
            "risk_accuracy",
            "strategy_accuracy",
        ):
            self.assertIn(key, totals)
        # Independent labels expose real heuristic gaps (not tuned to inflate).
        self.assertGreaterEqual(totals["intent_accuracy"], 0.6)
        self.assertGreaterEqual(totals["complexity_accuracy"], 0.7)
        self.assertGreaterEqual(totals["uncertainty_accuracy"], 0.6)
        self.assertGreaterEqual(totals["risk_accuracy"], 0.8)
        self.assertGreaterEqual(totals["strategy_accuracy"], 0.9)
        for case in computed["cases"]:
            self.assertNotIn("prompt", case)
            self.assertEqual(len(case["prompt_sha256"]), 64)
            for field in ("intent", "complexity", "uncertainty", "risk", "strategy"):
                self.assertIn(field, case["checks"])
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--check"],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_assessment_makes_no_network_calls(self):
        with patch("socket.socket", side_effect=AssertionError("network call attempted")):
            result = TA.assess_task("Review this change for security")
            self.assertEqual(result["intent"], "review")


if __name__ == "__main__":
    unittest.main()
