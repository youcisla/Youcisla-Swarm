"""AF-002 activation statistical contract tests (T-NEG-1, T-POS-1, T-POS-2, T-COVERAGE-1)."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "foundry-activation-eval.py"
SPEC = importlib.util.spec_from_file_location("foundry_activation_eval", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def _records(kind, n, harness, baseline, candidate, *, skills=10, prefix=""):
    rows = []
    for i in range(n):
        rows.append(
            {
                "id": f"{prefix}{kind}-{i}",
                "skill_id": f"skill-{i % skills}",
                "harness": harness,
                "kind": kind,
                "baseline": baseline(i) if callable(baseline) else baseline,
                "candidate": candidate(i) if callable(candidate) else candidate,
            }
        )
    return rows


def _perfect_context(harness="harness-a"):
    return _records("positive", 100, harness, "LOADED", "LOADED", prefix="ctx-") + _records(
        "borderline", 25, harness, "LOADED", "LOADED", prefix="ctx-"
    )


def _perfect_negative(harness="harness-a"):
    return _records("negative", 100, harness, "NOT_LOADED", "NOT_LOADED", prefix="ctx-")


def _run(rows, **kwargs):
    kwargs.setdefault("samples", 400)
    return MODULE.analyze_observations(rows, **kwargs)


class AcceptanceTests(unittest.TestCase):
    def test_t_neg_1_conservative_negative_rate_is_15_percent_and_unqualified(self):
        def candidate(i):
            if i < 5:
                return "LOADED"
            if i < 15:
                return "UNOBSERVED"
            return "NOT_LOADED"

        rows = (
            _records(
                "negative",
                100,
                "harness-a",
                lambda i: "LOADED" if i < 5 else "NOT_LOADED",
                candidate,
            )
            + _perfect_context()
        )
        result = _run(rows)
        harness = result["harnesses"]["harness-a"]
        negative = harness["sets"]["negative"]
        self.assertEqual(harness["coverage"]["negative"]["candidate"]["rate"], 0.9)
        self.assertEqual(negative["conservative"]["candidate"]["conservative_rate"], 0.15)
        self.assertEqual(negative["conservative"]["baseline"]["conservative_rate"], 0.05)
        self.assertEqual(negative["conservative"]["difference"], 0.10)
        # Primary analysis is observed-only (5/90), never used for qualification.
        self.assertEqual(negative["primary"]["candidate"]["primary_rate"], round(5 / 90, 6))
        self.assertNotEqual(
            negative["primary"]["candidate"]["primary_rate"],
            negative["conservative"]["candidate"]["conservative_rate"],
        )
        self.assertFalse(negative["absolute"]["pass"])
        self.assertEqual(harness["status"], "UNQUALIFIED")
        self.assertEqual(result["overall"]["status"], "UNQUALIFIED")
        self.assertTrue(any("negative conservative rate" in f for f in harness["failures"]))

    def test_t_pos_1_conservative_positive_rate_80_and_zero_difference(self):
        def candidate(i):
            if i < 80:
                return "LOADED"
            if i < 90:
                return "UNOBSERVED"
            return "NOT_LOADED"

        rows = (
            _records(
                "positive",
                100,
                "harness-a",
                lambda i: "LOADED" if i < 80 else "NOT_LOADED",
                candidate,
            )
            + _perfect_negative()
            + _records("borderline", 25, "harness-a", "LOADED", "LOADED", prefix="ctx-")
        )
        result = _run(rows)
        positive = result["harnesses"]["harness-a"]["sets"]["positive"]
        self.assertEqual(positive["conservative"]["candidate"]["conservative_rate"], 0.80)
        self.assertEqual(positive["conservative"]["baseline"]["conservative_rate"], 0.80)
        self.assertEqual(positive["conservative"]["difference"], 0.0)
        # Observed-only candidate rate is 80/90 (~88.9%), not 90%; reported only as primary.
        self.assertEqual(positive["primary"]["candidate"]["primary_rate"], round(80 / 90, 6))
        self.assertGreater(positive["primary"]["difference"], 0.05)
        self.assertTrue(positive["absolute"]["pass"])
        self.assertTrue(positive["non_inferiority"]["point_pass"])
        self.assertEqual(result["overall"]["status"], "QUALIFIED")

    def test_t_pos_2_borderline_missing_follows_positive_rule_and_blocks(self):
        rows = _perfect_negative() + _records(
            "positive", 100, "harness-a", "LOADED", "LOADED", prefix="ctx-"
        )
        # 20 baseline-loaded borderline cases: 15 candidate LOADED, 5 UNOBSERVED;
        # 5 baseline-NOT_LOADED cases stay NOT_LOADED.
        for i in range(25):
            if i < 20:
                base = "LOADED"
                cand = "LOADED" if i < 15 else "UNOBSERVED"
            else:
                base = "NOT_LOADED"
                cand = "NOT_LOADED"
            rows.append(
                {
                    "id": f"borderline-{i}",
                    "skill_id": f"skill-{i % 10}",
                    "harness": "harness-a",
                    "kind": "borderline",
                    "baseline": base,
                    "candidate": cand,
                }
            )
        result = _run(rows)
        harness = result["harnesses"]["harness-a"]
        borderline = harness["sets"]["borderline"]
        self.assertEqual(borderline["conservative"]["candidate"]["conservative_rate"], 0.60)
        self.assertEqual(borderline["conservative"]["baseline"]["conservative_rate"], 0.80)
        self.assertLessEqual(borderline["conservative"]["difference"], 0.0)
        self.assertFalse(borderline["absolute"]["pass"])
        self.assertEqual(len(harness["borderline_regressions"]), 5)
        self.assertTrue(harness["blocked_pending_review"])
        self.assertEqual(harness["status"], "UNQUALIFIED")

    def test_t_coverage_1_below_90_is_inconclusive_regardless_of_estimates(self):
        rows = (
            _records("positive", 100, "harness-a", "LOADED", "LOADED", prefix="ctx-")
            + _records("borderline", 25, "harness-a", "LOADED", "LOADED", prefix="ctx-")
            + _records(
                "negative",
                100,
                "harness-a",
                "NOT_LOADED",
                lambda i: "NOT_LOADED" if i < 89 else "UNOBSERVED",
            )
        )
        result = _run(rows)
        harness = result["harnesses"]["harness-a"]
        self.assertEqual(harness["coverage"]["negative"]["candidate"]["rate"], 0.89)
        self.assertEqual(harness["status"], "INCONCLUSIVE_INSUFFICIENT_COVERAGE")
        self.assertEqual(result["overall"]["status"], "INCONCLUSIVE_INSUFFICIENT_COVERAGE")
        self.assertTrue(any("coverage" in f for f in harness["failures"]))

    def test_coverage_below_90_in_any_harness_is_inconclusive(self):
        rows = (
            _records("positive", 100, "harness-a", "LOADED", "LOADED", prefix="a-")
            + _records("negative", 100, "harness-a", "NOT_LOADED", "NOT_LOADED", prefix="a-")
            + _records("borderline", 25, "harness-a", "LOADED", "LOADED", prefix="a-")
            + _records("positive", 100, "harness-b", "LOADED", "LOADED", prefix="b-")
            + _records(
                "negative",
                100,
                "harness-b",
                "NOT_LOADED",
                lambda i: "NOT_LOADED" if i < 89 else "UNOBSERVED",
            )
            + _records("borderline", 25, "harness-b", "LOADED", "LOADED", prefix="b-")
        )
        result = _run(rows)
        self.assertEqual(result["harnesses"]["harness-a"]["status"], "QUALIFIED")
        self.assertEqual(
            result["harnesses"]["harness-b"]["status"], "INCONCLUSIVE_INSUFFICIENT_COVERAGE"
        )
        self.assertEqual(result["overall"]["status"], "INCONCLUSIVE_INSUFFICIENT_COVERAGE")


class ContractDetailTests(unittest.TestCase):
    def test_eligible_and_missing_states(self):
        rows = [
            {
                "id": "p1",
                "skill_id": "s1",
                "harness": "h",
                "kind": "positive",
                "baseline": "CACHED_AVAILABLE",
                "candidate": "CACHED_AVAILABLE",
            },
            {
                "id": "p2",
                "skill_id": "s1",
                "harness": "h",
                "kind": "positive",
                "baseline": "UNOBSERVED",
                "candidate": "CACHED_UNVERIFIED",
            },
            {
                "id": "p3",
                "skill_id": "s1",
                "harness": "h",
                "kind": "positive",
                "baseline": "LOADED",
                "candidate": "NOT_LOADED",
            },
            {
                "id": "n1",
                "skill_id": "s2",
                "harness": "h",
                "kind": "negative",
                "baseline": "NOT_LOADED",
                "candidate": "UNOBSERVED",
            },
        ]
        parsed = MODULE._validate_records(rows)
        self.assertEqual(parsed[0]["baseline"], True)
        self.assertIsNone(parsed[1]["baseline"])
        self.assertIsNone(parsed[1]["candidate"])
        self.assertEqual(MODULE.conservative_value("positive", "candidate", None), False)
        self.assertEqual(MODULE.conservative_value("positive", "baseline", None), True)
        self.assertEqual(MODULE.conservative_value("negative", "candidate", None), True)
        self.assertEqual(MODULE.conservative_value("negative", "baseline", None), False)
        with self.assertRaises(ValueError):
            MODULE.parse_state("MAYBE")

    def test_invalid_input_is_rejected(self):
        with self.assertRaises(ValueError):
            MODULE.analyze_observations([])
        with self.assertRaises(ValueError):
            MODULE.analyze_observations(
                [
                    {
                        "id": "x",
                        "skill_id": "s",
                        "harness": "h",
                        "kind": "negative",
                        "baseline": "BAD",
                        "candidate": "LOADED",
                    }
                ]
            )
        with self.assertRaises(ValueError):
            MODULE.analyze_observations(
                [
                    {
                        "id": "x",
                        "skill_id": "s",
                        "harness": "h",
                        "kind": "weird",
                        "baseline": "LOADED",
                        "candidate": "LOADED",
                    }
                ]
            )

    def test_negative_non_inferiority_margin_can_fail_independently(self):
        rows = (
            _records(
                "negative",
                100,
                "harness-a",
                "NOT_LOADED",
                lambda i: "LOADED" if i < 8 else "NOT_LOADED",
            )
            + _perfect_context()
        )
        result = _run(rows)
        negative = result["harnesses"]["harness-a"]["sets"]["negative"]
        self.assertTrue(negative["absolute"]["pass"])  # 8% <= 10%
        self.assertFalse(negative["non_inferiority"]["point_pass"])
        self.assertEqual(result["overall"]["status"], "UNQUALIFIED")

    def test_borderline_regression_blocks_even_when_main_sets_pass(self):
        rows = (
            _perfect_context()
            + _perfect_negative()
            + _records(
                "borderline",
                25,
                "harness-a",
                "LOADED",
                lambda i: "NOT_LOADED" if i == 0 else "LOADED",
                prefix="border-reg-",
            )
        )
        result = _run(rows)
        harness = result["harnesses"]["harness-a"]
        self.assertTrue(harness["sets"]["positive"]["absolute"]["pass"])
        self.assertTrue(harness["sets"]["negative"]["absolute"]["pass"])
        self.assertEqual(len(harness["borderline_regressions"]), 1)
        self.assertTrue(harness["blocked_pending_review"])
        self.assertEqual(harness["status"], "UNQUALIFIED")

    def test_missing_instrumentation_cannot_produce_qualified(self):
        rows = (
            _records("positive", 100, "harness-a", "LOADED", "UNOBSERVED", prefix="ctx-")
            + _records("negative", 100, "harness-a", "NOT_LOADED", "UNOBSERVED", prefix="ctx-")
            + _records("borderline", 25, "harness-a", "LOADED", "UNOBSERVED", prefix="ctx-")
        )
        result = _run(rows)
        self.assertEqual(result["overall"]["status"], "INCONCLUSIVE_INSUFFICIENT_COVERAGE")

    def test_cli_json_output(self):
        rows = _perfect_context() + _perfect_negative()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "obs.json"
            path.write_text(json.dumps({"records": rows}), encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--observations",
                    str(path),
                    "--json",
                    "--bootstrap-samples",
                    "50",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["overall"]["status"], "QUALIFIED")
        self.assertEqual(data["contract"]["delta_Q"], 0.05)
        self.assertEqual(data["contract"]["delta_B"], 0.05)


if __name__ == "__main__":
    unittest.main()
