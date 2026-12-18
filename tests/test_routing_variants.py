"""S3-02 deterministic routing variant comparison tests."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_foundry import router_variants as RV

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "routing-compare.py"
BENCHMARK = ROOT / "evals" / "routing" / "benchmark.json"
ARTIFACT = ROOT / "evals" / "routing" / "mode-comparison.json"
SPEC = importlib.util.spec_from_file_location("routing_compare_script", SCRIPT)
SCRIPT_MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(SCRIPT_MODULE)


def _skills() -> list[dict]:
    return [
        {
            "id": "api-design",
            "name": "api-design",
            "description": "Use when designing REST API endpoints, error contracts and versioning.",
            "trigger_patterns": [r"\bnew API endpoint", r"\bAPI consistency"],
            "estimated_token_cost": {"input": 100, "output": 100},
        },
        {
            "id": "sql-migration",
            "name": "sql-migration",
            "description": "Use when planning SQL migration forward DDL, down scripts and schema sync.",
            "trigger_patterns": [r"\bSQL migration", r"\bschema\.sql sync"],
            "estimated_token_cost": {"input": 100, "output": 100},
        },
        {
            "id": "anti-slop",
            "name": "anti-slop",
            "description": "Use when removing filler prose, emoji headers and generic patterns.",
            "trigger_patterns": [r"\bgeneric patterns", r"\bfiller prose"],
            "estimated_token_cost": {"input": 100, "output": 100},
            "negative_triggers": [r"\bdo not use anti-slop\b", r"\bpolicy\b"],
        },
    ]


class VariantScoringTests(unittest.TestCase):
    def test_modes_rank_deterministically_and_abstain_on_low_signal(self):
        skills = _skills()
        prompt = "Design a new API endpoint with consistent error contracts"
        for mode in RV.MODES:
            first = RV.rank_variant(prompt, skills, mode)
            second = RV.rank_variant(prompt, skills, mode)
            self.assertEqual(first, second)
            self.assertTrue(first, f"{mode} should produce a ranked candidate")
        self.assertEqual(RV.rank_variant(prompt, skills, "rule")[0].skill_id, "api-design")
        self.assertEqual(RV.rank_variant(prompt, skills, "lexical")[0].skill_id, "api-design")
        self.assertEqual(RV.rank_variant("zzzzq qqqqz wwww", skills, "lexical"), [])
        self.assertEqual(RV.rank_variant("zzzzq qqqqz wwww", skills, "ngram"), [])
        with self.assertRaises(ValueError):
            RV.rank_variant(prompt, skills, "not-a-mode")

    def test_tie_breaking_and_clarification_margin(self):
        skills = [
            {
                "id": "beta",
                "name": "beta",
                "description": "Use when shared duplicate routing prompt appears.",
                "trigger_patterns": [r"\bshared prompt"],
            },
            {
                "id": "alpha",
                "name": "alpha",
                "description": "Use when shared duplicate routing prompt appears.",
                "trigger_patterns": [r"\bshared prompt"],
            },
        ]
        ranked = RV.rank_variant("shared prompt", skills, "rule")
        self.assertEqual([item.skill_id for item in ranked], ["alpha", "beta"])
        self.assertTrue(RV.needs_clarification("shared prompt", skills, "rule"))
        distinct = [
            {
                "id": "a",
                "name": "a",
                "description": "Use when alpha exact phrase appears.",
                "trigger_patterns": [r"\balpha exact phrase"],
            },
            {
                "id": "b",
                "name": "b",
                "description": "Use when other thing appears.",
                "trigger_patterns": [r"\bunrelated"],
            },
        ]
        self.assertFalse(RV.needs_clarification("alpha exact phrase", distinct, "rule"))

    def test_negative_triggers_penalize_in_negative_aware_mode(self):
        skills = [
            {
                "id": "plain",
                "name": "plain",
                "description": "Use when policy review for endpoint delivery happens.",
                "trigger_patterns": [r"\bpolicy review"],
            },
            {
                "id": "blocked",
                "name": "blocked",
                "description": "Use when policy review for endpoint delivery happens.",
                "trigger_patterns": [r"\bpolicy review"],
                "negative_triggers": [r"\bpolicy\b"],
            },
        ]
        prompt = "policy review for endpoint delivery"
        self.assertEqual(RV.rank_variant(prompt, skills, "rule")[0].skill_id, "blocked")
        ranked = RV.rank_variant(prompt, skills, "negative_aware")
        self.assertTrue(ranked)
        self.assertEqual(ranked[0].skill_id, "plain")
        blocked = [item for item in ranked if item.skill_id == "blocked"]
        # The 0.6 penalty suppresses the blocked skill below the score floor.
        self.assertEqual(blocked, [])
        self.assertEqual([item.skill_id for item in ranked], ["plain"])

    def test_optional_body_rerank_is_disabled_by_default_and_deterministic(self):
        skills = [
            {
                "id": "alpha",
                "name": "alpha",
                "description": "Use when inspecting similar modules for audit parity.",
                "trigger_patterns": [r"\bsimilar modules"],
            },
            {
                "id": "beta",
                "name": "beta",
                "description": "Use when inspecting similar modules for audit parity.",
                "trigger_patterns": [r"\bsimilar modules"],
            },
        ]
        prompt = "similar modules audit parity"
        bodies = {"alpha": "unrelated words only", "beta": "similar modules audit parity details"}
        default_ranked = RV.rank_variant(prompt, skills, "rule")
        explicit_off = RV.rank_variant(
            prompt, skills, "rule", allow_body_rerank=False, bodies=bodies
        )
        self.assertEqual(default_ranked, explicit_off)
        reranked = RV.rank_variant(prompt, skills, "rule", allow_body_rerank=True, bodies=bodies)
        self.assertEqual(reranked[0].skill_id, "beta")
        self.assertEqual(
            reranked,
            RV.rank_variant(prompt, skills, "rule", allow_body_rerank=True, bodies=bodies),
        )

    def test_metrics_and_false_load_tokens(self):
        cases = [
            {
                "id": "pos",
                "kind": "positive",
                "split": "dev",
                "prompt": "Design a new API endpoint",
                "expected_skill": "api-design",
                "acceptable_top3": ["api-design"],
            },
            {
                "id": "amb",
                "kind": "ambiguous",
                "split": "dev",
                "prompt": "ambiguous request with no signals",
                "expected_skill": "api-design",
                "acceptable_top3": ["api-design"],
            },
            {
                "id": "neg",
                "kind": "negative",
                "split": "dev",
                "prompt": "nonsense zzzzq qqqqz",
                "expected_skill": None,
                "acceptable_top3": [],
            },
        ]
        evaluated = RV.evaluate_mode_cases(
            cases,
            _skills(),
            mode="rule",
            body_tokens={"api-design": 500},
        )
        metrics = evaluated["metrics"]
        self.assertEqual(metrics["cases"], 3)
        self.assertGreaterEqual(metrics["top1_rate"], 0.0)
        self.assertLessEqual(metrics["precision"], 1.0)
        self.assertLessEqual(metrics["recall"], 1.0)
        self.assertEqual(metrics["false_load_tokens_approx"], 0)
        json.dumps(evaluated)

    def test_frozen_benchmark_comparison_matches_committed_deterministic_fields(self):
        committed = json.loads(ARTIFACT.read_text(encoding="utf-8"))
        computed = SCRIPT_MODULE.build_comparison(ROOT, BENCHMARK)
        self.assertEqual(
            SCRIPT_MODULE.strip_latency(computed),
            SCRIPT_MODULE.strip_latency(committed),
        )
        for mode in RV.MODES:
            result = computed["modes"][mode]
            self.assertEqual(len(result["predictions"]), 166)
            for split in ("all", "dev", "holdout"):
                metrics = result[split]["metrics"]
                for key in (
                    "top1_rate",
                    "top3_rate",
                    "precision",
                    "recall",
                    "metadata_recall_rate",
                    "multi_label_coverage",
                    "false_activation_rate",
                    "missed_activation_rate",
                    "correct_abstention_rate",
                    "ambiguous_clarification_rate",
                    "ambiguous_abstention_rate",
                    "protected_failures",
                    "false_load_tokens_approx",
                    "false_load_events",
                ):
                    self.assertIn(key, metrics, f"{mode}.{split}.{key}")
                self.assertLessEqual(metrics["precision"], 1.0)
                self.assertLessEqual(metrics["metadata_recall_rate"], 1.0)
        self.assertEqual(computed["negative_trigger_config"]["skills"], 4)
        self.assertIn("body_rerank_experiment", computed)
        self.assertFalse(computed["body_rerank_experiment"]["default_enabled"])
        for split in ("all", "dev", "holdout"):
            self.assertIn("top1_rate", computed["body_rerank_experiment"]["metrics"][split])
        self.assertNotEqual(
            computed["modes"]["negative_aware"]["dev"]["metrics"],
            computed["modes"]["rule"]["dev"]["metrics"],
        )
        check = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(ROOT), "--check"],
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

    def test_near_duplicate_catalog_scale_is_deterministic(self):
        # 1,000 synthetic near-duplicates provide tie-breaking evidence; 80K is
        # deferred because it adds no routing information for this local catalog.
        skills = [
            {
                "id": f"skill-{index:04d}",
                "name": f"skill-{index:04d}",
                "description": f"Use when near duplicate routing task variant {index % 10} appears.",
                "trigger_patterns": [r"\bnear duplicate routing task\b"],
            }
            for index in range(1000)
        ]
        ranked = RV.rank_variant(
            "near duplicate routing task", skills, "rule", limit=5, min_score=0.0
        )
        self.assertEqual([item.skill_id for item in ranked], [f"skill-{i:04d}" for i in range(5)])
        self.assertEqual(
            ranked,
            RV.rank_variant("near duplicate routing task", skills, "rule", limit=5, min_score=0.0),
        )

    def test_modes_make_no_network_calls(self):
        with patch("socket.socket", side_effect=AssertionError("network call attempted")):
            RV.rank_variant("Design a new API endpoint", _skills(), "ngram")
            RV.evaluate_benchmark_modes(
                {"cases": []}, _skills(), modes=("rule", "lexical", "ngram", "negative_aware")
            )


if __name__ == "__main__":
    unittest.main()
