"""Tests for the offline routing evaluation (N15).

The corpus is original work. These tests are offline: they build the real
index from the repository and exercise the lexical ranking path only.
"""

import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "foundry-route-eval.py"
SPEC = importlib.util.spec_from_file_location("foundry_route_eval", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def run_cli(*args: str, timeout: int = 180) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("PYTHONPATH", str(ROOT))
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
        check=False,
    )


class RoutingCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = MODULE.build_index(MODULE.DEFAULT_SKILLS)
        cls.cases = MODULE.load_prompts(MODULE.DEFAULT_PROMPTS)
        cls.errors, cls.stats = MODULE.validate_corpus(cls.cases, cls.index)
        cls.skills = MODULE.skill_ids(cls.index)

    def test_corpus_schema_is_valid(self):
        self.assertEqual(self.errors, [])

    def test_corpus_coverage_and_holdout(self):
        self.assertGreaterEqual(self.stats["cases"], 100)
        self.assertEqual(self.stats["skills_covered"], len(self.skills))
        core = [sid for sid, meta in self.skills.items() if meta["category"] == "core"]
        self.assertEqual(self.stats["core_skills_covered"], len(core))
        fraction = self.stats["holdout_fraction"]
        self.assertGreaterEqual(fraction, 0.25)
        self.assertLessEqual(fraction, 0.30)

    def test_every_core_skill_has_two_cases(self):
        counts: dict[str, int] = {}
        for case in self.cases:
            counts[case["expected_skill"]] = counts.get(case["expected_skill"], 0) + 1
        core = [sid for sid, meta in self.skills.items() if meta["category"] == "core"]
        for skill_id in core:
            self.assertGreaterEqual(
                counts.get(skill_id, 0), 2, f"core skill {skill_id} needs 2 cases"
            )

    def test_prompts_are_original_strings(self):
        import re

        url = re.compile(r"https?://", re.IGNORECASE)
        for case in self.cases:
            self.assertTrue(case["prompt"].strip())
            self.assertTrue(case["notes"].strip())
            self.assertIsNone(url.search(case["prompt"]))


class RoutingMetricTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = MODULE.build_index(MODULE.DEFAULT_SKILLS)
        cls.cases = MODULE.load_prompts(MODULE.DEFAULT_PROMPTS)
        cls.cfg = MODULE.PlannerConfig(semantic_enabled=False, rerank_enabled=False)
        cls.result = MODULE.evaluate(cls.cases, cls.index, cls.cfg)
        cls.digest = MODULE.corpus_digest(MODULE.DEFAULT_PROMPTS)
        cls.result["corpus"] = {"sha256": cls.digest}

    def test_metrics_are_deterministic(self):
        again = MODULE.evaluate(self.cases, self.index, self.cfg)
        self.assertEqual(again["metrics"], self.result["metrics"])
        self.assertEqual(again["per_skill"], self.result["per_skill"])

    def test_committed_baseline_passes_the_gate(self):
        baseline = json.loads(MODULE.DEFAULT_BASELINE.read_text(encoding="utf-8"))
        thresholds = MODULE.load_thresholds(MODULE.DEFAULT_THRESHOLDS)
        self.assertEqual(MODULE.gate_check(self.result, baseline, thresholds), [])

    def test_baseline_matches_current_metrics(self):
        baseline = json.loads(MODULE.DEFAULT_BASELINE.read_text(encoding="utf-8"))
        for split in MODULE.SPLITS:
            for key in ("cases", "top1", "top3", "top3_strict", "mrr"):
                self.assertEqual(
                    baseline["metrics"][split][key],
                    self.result["metrics"][split][key],
                    f"baseline {split}.{key} is stale; re-run --update-baseline",
                )
        self.assertEqual(baseline["corpus"]["sha256"], self.digest)

    def test_gate_detects_regression(self):
        thresholds = MODULE.default_thresholds()
        baseline = {
            "corpus": {"sha256": self.digest},
            "metrics": {
                split: {
                    "top1_rate": self.result["metrics"][split]["top1_rate"] + 0.1,
                    "top3_rate": self.result["metrics"][split]["top3_rate"] + 0.1,
                    "mrr": self.result["metrics"][split]["mrr"] + 0.1,
                }
                for split in MODULE.SPLITS
            },
            "per_skill": {},
        }
        failures = MODULE.gate_check(self.result, baseline, thresholds)
        self.assertTrue(any("regressed" in failure for failure in failures))
        self.assertTrue(any("top1_rate" in failure for failure in failures))

    def test_gate_detects_per_skill_floor_drop(self):
        thresholds = MODULE.default_thresholds()
        per_skill = {
            skill_id: {"cases": row["cases"], "top1": row["top1"]}
            for skill_id, row in self.result["per_skill"].items()
        }
        victim = next(skill_id for skill_id, row in per_skill.items() if row["cases"] >= 2)
        # Inflate the baseline by three top-1 hits: more than the allowed drop.
        per_skill[victim] = {
            "cases": per_skill[victim]["cases"] + 3,
            "top1": per_skill[victim]["top1"] + 3,
        }
        baseline = {
            "corpus": {"sha256": self.digest},
            "metrics": self.result["metrics"],
            "per_skill": per_skill,
        }
        failures = MODULE.gate_check(self.result, baseline, thresholds)
        self.assertTrue(
            any("per-skill floor" in failure and victim in failure for failure in failures)
        )

    def test_gate_detects_corpus_hash_change(self):
        thresholds = MODULE.default_thresholds()
        baseline = {
            "corpus": {"sha256": "0" * 64},
            "metrics": self.result["metrics"],
            "per_skill": {},
        }
        failures = MODULE.gate_check(self.result, baseline, thresholds)
        self.assertTrue(any("corpus changed" in failure for failure in failures))

    def test_gate_allows_improvement(self):
        thresholds = MODULE.default_thresholds()
        baseline = {
            "corpus": {"sha256": self.digest},
            "metrics": {
                split: {
                    "top1_rate": max(0.0, self.result["metrics"][split]["top1_rate"] - 0.2),
                    "top3_rate": max(0.0, self.result["metrics"][split]["top3_rate"] - 0.2),
                    "mrr": max(0.0, self.result["metrics"][split]["mrr"] - 0.2),
                }
                for split in MODULE.SPLITS
            },
            "per_skill": {},
        }
        self.assertEqual(MODULE.gate_check(self.result, baseline, thresholds), [])


class RoutingCliTests(unittest.TestCase):
    def test_check_mode_passes_end_to_end(self):
        proc = run_cli("--check")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("GATE PASSED", proc.stdout)

    def test_json_mode_is_deterministic(self):
        first = run_cli("--json")
        second = run_cli("--json")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        payload = json.loads(first.stdout)
        self.assertEqual(payload["corpus"]["skills_covered"], 41)
        self.assertIn("all", payload["metrics"])
        self.assertIn("holdout", payload["metrics"])

    def test_check_mode_fails_on_inflated_baseline(self):
        baseline = json.loads(MODULE.DEFAULT_BASELINE.read_text(encoding="utf-8"))
        for split in MODULE.SPLITS:
            baseline["metrics"][split]["top1_rate"] = baseline["metrics"][split]["top1_rate"] + 0.1
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "baseline.json"
            path.write_text(json.dumps(baseline), encoding="utf-8")
            proc = run_cli("--check", "--baseline", str(path))
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("GATE FAILED", proc.stdout)
        self.assertIn("regressed", proc.stdout)

    def test_invalid_corpus_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp) / "prompts.jsonl"
            corpus.write_text(
                json.dumps(
                    {
                        "id": "bad-case",
                        "prompt": "too short",
                        "expected_skill": "does-not-exist",
                        "acceptable_top3": [],
                        "hard_negatives": [],
                        "split": "dev",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            proc = run_cli("--prompts", str(corpus))
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("corpus validation failed", proc.stderr)


BENCHMARK = ROOT / "evals" / "routing" / "benchmark.json"
BENCHMARK_BASELINE = ROOT / "evals" / "routing" / "baseline_results.json"
BENCHMARK_GATES = ROOT / "evals" / "routing" / "gates.json"


def _benchmark_result():
    benchmark = MODULE.load_benchmark(BENCHMARK)
    index = MODULE.build_index(MODULE.DEFAULT_SKILLS)
    cfg = MODULE.PlannerConfig(semantic_enabled=False, rerank_enabled=False)
    result = MODULE.evaluate_benchmark(benchmark, index, cfg)
    result["fixture_sha256"] = MODULE._normalized_sha256(BENCHMARK)
    return result, benchmark


def _recompute_split(result: dict, split: str) -> dict:
    rows = [p for p in result["predictions"] if result["case_splits"][p["id"]] == split]
    return MODULE._benchmark_metrics(rows)


def _stable_latency(result: dict, baseline: dict) -> dict:
    """Pin latency to the baseline for deterministic gate tests."""
    stable = copy.deepcopy(result)
    for split in ("all", "dev", "holdout"):
        stable["latency_ms"][split]["p95_ms"] = baseline["latency_ms"]["p95_ms"]
    return stable


class BenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result, cls.benchmark = _benchmark_result()
        cls.baseline = json.loads(BENCHMARK_BASELINE.read_text(encoding="utf-8"))
        cls.gates = json.loads(BENCHMARK_GATES.read_text(encoding="utf-8"))

    def test_benchmark_validates_and_reproduces_frozen_baseline(self):
        index = MODULE.build_index(MODULE.DEFAULT_SKILLS)
        errors, stats = MODULE.validate_benchmark(self.benchmark, index)
        self.assertEqual(errors, [])
        self.assertEqual(stats["cases"], 166)
        self.assertEqual(stats["protected_cases"], 33)
        built = MODULE.build_benchmark_baseline(self.result, BENCHMARK, BENCHMARK_GATES)
        for key in (
            "benchmark_id",
            "benchmark_version",
            "fixture_sha256",
            "gates_sha256",
            "config",
            "router_source_sha256",
            "predictions",
            "metrics",
            "confusions",
            "qualification_on_dev",
        ):
            self.assertEqual(built[key], self.baseline[key], key)

    def test_validation_rejects_malformed_cases(self):
        index = MODULE.build_index(MODULE.DEFAULT_SKILLS)
        bad = copy.deepcopy(self.benchmark)
        bad["cases"][0]["kind"] = "negative"
        bad["cases"][0]["expected_skill"] = "anti-slop"
        bad["cases"][1]["id"] = bad["cases"][0]["id"]
        bad["cases"][2]["prompt"] = bad["cases"][0]["prompt"]
        bad["cases"][3]["split"] = "elsewhere"
        bad["cases"][4]["protected"] = True
        bad["cases"][4]["protected_reason"] = ""
        errors, _ = MODULE.validate_benchmark(bad, index)
        joined = "\n".join(errors)
        self.assertIn("negative case must have null expected_skill", joined)
        self.assertIn("duplicate id", joined)
        self.assertIn("duplicate prompt", joined)
        self.assertIn("split must be dev or holdout", joined)
        self.assertIn("protected case needs protected_reason", joined)

    def test_gate_passes_frozen_baseline_and_detects_injected_routing_error(self):
        stable = _stable_latency(self.result, self.baseline)
        self.assertEqual(MODULE.benchmark_gate_check(stable, self.baseline, self.gates), [])
        mutated = copy.deepcopy(stable)
        target = next(p for p in mutated["predictions"] if p["id"] == "budget-guard-1")
        self.assertEqual(target["predicted"], "budget-guard")
        target["predicted"] = "anti-slop"
        target["top1_correct"] = False
        target["missed_activation"] = True
        target["protected_failure"] = True
        target["rank"] = None
        mutated["metrics"]["dev"] = _recompute_split(mutated, "dev")
        failures = MODULE.benchmark_gate_check(mutated, self.baseline, self.gates)
        self.assertTrue(any("top1_correct regressed" in f for f in failures))
        self.assertTrue(any("protected-subset regression" in f for f in failures))
        # Revert the injected defect: the gate passes again.
        reverted = copy.deepcopy(stable)
        self.assertEqual(MODULE.benchmark_gate_check(reverted, self.baseline, self.gates), [])

    def test_protected_subset_misroute_alone_fails_gate(self):
        stable = _stable_latency(self.result, self.baseline)
        mutated = copy.deepcopy(stable)
        target = next(
            p
            for p in mutated["predictions"]
            if p["protected"] and p["top1_correct"] and p["expected_skill"]
        )
        self.assertTrue(target["top1_correct"])
        target["predicted"] = "agent-memory-vault"
        if target["expected_skill"] == "agent-memory-vault":
            target["predicted"] = "anti-slop"
        target["top1_correct"] = False
        target["missed_activation"] = True
        target["protected_failure"] = True
        mutated["metrics"]["dev"] = _recompute_split(mutated, "dev")
        failures = MODULE.benchmark_gate_check(mutated, self.baseline, self.gates)
        self.assertTrue(any("protected-subset regression" in f for f in failures))
        self.assertIn(target["id"], " ".join(failures))

    def test_qualification_reports_improved_unqualified(self):
        baseline = {"metrics": {"dev": {"top1_rate": 0.70}}}
        result = {
            "metrics": {
                "all": {
                    "top1_rate": 0.85,
                    "top3_rate": 0.99,
                    "false_activation_rate": 0.0,
                    "missed_activation_rate": 0.15,
                    "correct_abstention_rate": 1.0,
                    "protected_failures": 0,
                    "exact_abstain_all": False,
                    "top1_correct": 85,
                },
                "dev": {"top1_rate": 0.85},
            }
        }
        gates = {
            "qualification_gate": {
                "primary_split": "all",
                "top1_min": 0.95,
                "top3_min": 0.95,
                "false_activation_max": 0.05,
                "missed_activation_max": 0.10,
                "correct_abstention_min": 0.90,
                "protected_failures_max": 0,
                "abstain_all_fails": True,
            }
        }
        qualification = MODULE.benchmark_qualification(result, baseline, gates)
        self.assertEqual(qualification["trend"], "IMPROVED")
        self.assertEqual(qualification["status"], "UNQUALIFIED")
        self.assertEqual(qualification["label"], "IMPROVED, UNQUALIFIED")

    def test_abstain_all_fails_both_gates(self):
        stable = _stable_latency(self.result, self.baseline)
        abstained = copy.deepcopy(stable)
        for row in abstained["predictions"]:
            row["predicted"] = None
            if row["kind"] == "negative":
                row["false_activation"] = False
                row["correct_abstention"] = True
            else:
                row["top1_correct"] = False
                row["missed_activation"] = True
                row["top3_correct"] = False
                row["protected_failure"] = bool(row["protected"])
        abstained["metrics"]["dev"] = _recompute_split(abstained, "dev")
        abstained["metrics"]["all"] = MODULE._benchmark_metrics(abstained["predictions"])
        abstained["metrics"]["holdout"] = _recompute_split(abstained, "holdout")
        failures = MODULE.benchmark_gate_check(abstained, self.baseline, self.gates)
        self.assertTrue(any("abstain-all" in f for f in failures))
        qualification = MODULE.benchmark_qualification(abstained, self.baseline, self.gates)
        self.assertEqual(qualification["status"], "UNQUALIFIED")
        self.assertTrue(any("abstain-all" in f for f in qualification["failures"]))

    def test_latency_tolerance_is_declared_and_enforced(self):
        stable = _stable_latency(self.result, self.baseline)
        slow = copy.deepcopy(stable)
        base = self.baseline["latency_ms"]["p95_ms"]
        allowance = max(base * 3.0, base + 50.0)
        slow["latency_ms"]["dev"]["p95_ms"] = allowance + 1.0
        failures = MODULE.benchmark_gate_check(slow, self.baseline, self.gates)
        self.assertTrue(any("p95_latency regressed" in f for f in failures))

    def test_wilson_intervals_and_sample_size(self):
        interval = MODULE.wilson_interval(80, 100)
        self.assertLess(interval["lower"], 0.80)
        self.assertGreater(interval["upper"], 0.80)
        self.assertIsNone(MODULE.wilson_interval(0, 0))
        self.assertEqual(MODULE.sample_size_for_proportion(0.5, 0.05), 385)
        self.assertEqual(MODULE.sample_size_for_proportion(0.5, 0.10), 97)
        with self.assertRaises(ValueError):
            MODULE.sample_size_for_proportion(0.0, 0.05)
        # A minimum coverage floor (e.g. 0.90) is not a sample-size calculation.
        self.assertNotEqual(MODULE.sample_size_for_proportion(0.9, 0.10), 0)

    def test_false_activation_token_cost_is_measured(self):
        for split in ("all", "dev", "holdout"):
            cost = self.result["false_activation_token_cost"][split]
            metrics = self.result["metrics"][split]
            self.assertEqual(cost["false_activation_count"], metrics["false_activations"])
            self.assertEqual(len(cost["events"]), cost["false_activation_count"])
            self.assertIn("APPROXIMATE", cost["method"])
            if cost["events"]:
                self.assertGreater(cost["total_body_tokens"], 0)

    def test_required_combinations_exclusions_and_ambiguous_semantics(self):
        benchmark = copy.deepcopy(self.benchmark)
        base_case = next(c for c in benchmark["cases"] if c["kind"] == "positive")
        base_case["required_skills"] = ["agent-memory-vault"]
        base_case["id"] = "synthetic-required"
        exclusion_case = next(
            c for c in benchmark["cases"] if c["kind"] == "positive" and c["id"] != base_case["id"]
        )
        exclusion_case["exclusions"] = [exclusion_case["expected_skill"]]
        exclusion_case["id"] = "synthetic-exclusion"
        ambiguous_case = next(c for c in benchmark["cases"] if c["kind"] == "ambiguous")
        index = MODULE.build_index(MODULE.DEFAULT_SKILLS)
        cfg = MODULE.PlannerConfig(semantic_enabled=False, rerank_enabled=False)
        result = MODULE.evaluate_benchmark(benchmark, index, cfg)
        by_id = {row["id"]: row for row in result["predictions"]}
        self.assertTrue(by_id["synthetic-required"].get("constraint_failure", False))
        self.assertFalse(by_id["synthetic-required"]["top3_correct"])
        self.assertTrue(by_id["synthetic-exclusion"].get("constraint_failure", False))
        self.assertFalse(by_id["synthetic-exclusion"]["top3_correct"])
        self.assertIn("top1_correct", by_id[ambiguous_case["id"]])
        # A no-overlap prompt abstains (empty ranking) rather than returning a random skill.
        self.assertEqual(MODULE.rank_skills("zzzzq qqqqz", index, cfg), [])

    def test_near_duplicate_tie_breaking_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "skills"
            for name in ("alpha-skill", "beta-skill"):
                folder = root / "core" / name
                folder.mkdir(parents=True)
                (folder / "SKILL.md").write_text(
                    "---\n"
                    f"name: {name}\n"
                    "description: Use when the same duplicated trigger phrase appears in the prompt.\n"
                    "---\nbody\n",
                    encoding="utf-8",
                )
            index = MODULE.build_index(root)
            cfg = MODULE.PlannerConfig(semantic_enabled=False, rerank_enabled=False)
            prompt = "the same duplicated trigger phrase appears in the prompt"
            first = [r.skill_id for r in MODULE.rank_skills(prompt, index, cfg)]
            for _ in range(5):
                self.assertEqual(
                    [r.skill_id for r in MODULE.rank_skills(prompt, index, cfg)], first
                )
            self.assertEqual(first[:2], ["alpha-skill", "beta-skill"])

    def test_benchmark_cli_check_json_and_update_reason(self):
        proc = run_cli("--benchmark", str(BENCHMARK), "--check")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("GATE PASSED", proc.stdout)
        self.assertIn("Qualification:", proc.stdout)
        payload = run_cli("--benchmark", str(BENCHMARK), "--json")
        self.assertEqual(payload.returncode, 0, payload.stderr)
        data = json.loads(payload.stdout)
        for key in (
            "metrics",
            "wilson",
            "predictions",
            "false_activation_token_cost",
            "latency_ms",
        ):
            self.assertIn(key, data)
        self.assertIn("dev", data["metrics"])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "baseline_results.json"
            missing = run_cli(
                "--benchmark", str(BENCHMARK), "--update-baseline", "--baseline", str(out)
            )
            self.assertEqual(missing.returncode, 2, missing.stdout + missing.stderr)
            self.assertIn("--reason", missing.stderr)
            updated = run_cli(
                "--benchmark",
                str(BENCHMARK),
                "--update-baseline",
                "--baseline",
                str(out),
                "--reason",
                "synthetic test update",
            )
            self.assertEqual(updated.returncode, 0, updated.stdout + updated.stderr)
            self.assertTrue(out.is_file())
            document = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(document["update_reason"], "synthetic test update")
