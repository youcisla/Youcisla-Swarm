"""Well-formedness and integrity checks for the frozen AF-001 fixtures."""

import hashlib
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACTIVATION = ROOT / "evals" / "activation" / "fixtures.json"
ACT_BASELINE = ROOT / "evals" / "activation" / "baseline_results.json"
BENCHMARK = ROOT / "evals" / "routing" / "benchmark.json"
GATES = ROOT / "evals" / "routing" / "gates.json"
BASELINE = ROOT / "evals" / "routing" / "baseline_results.json"
MANIFEST = ROOT / "evals" / "routing" / "frozen_manifest.json"


def _sha(path: Path) -> str:
    # Hash UTF-8 content with CRLF normalized to LF so manifests are
    # reproducible across fresh clones regardless of checkout line endings.
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _skills_on_disk() -> set[str]:
    return {p.parent.name for p in (ROOT / "skills").rglob("SKILL.md")}


class ActivationFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(ACTIVATION.read_text(encoding="utf-8"))
        cls.fixtures = cls.doc["fixtures"]
        cls.skills = _skills_on_disk()

    def test_schema_and_counts(self):
        self.assertEqual(self.doc["schema_version"], 1)
        self.assertTrue(self.doc["frozen"])
        self.assertEqual(self.doc["total_fixtures"], len(self.fixtures))
        self.assertEqual(set(self.doc["skills"]), self.skills)
        self.assertEqual(len(self.fixtures), len(self.skills) * 6)
        by_skill: dict[str, dict[str, int]] = {}
        for fixture in self.fixtures:
            counts = by_skill.setdefault(
                fixture["skill_id"], {"positive": 0, "negative": 0, "borderline": 0}
            )
            counts[fixture["kind"]] += 1
        self.assertEqual(set(by_skill), self.skills)
        for skill_id, counts in by_skill.items():
            self.assertEqual(counts, {"positive": 3, "negative": 2, "borderline": 1}, skill_id)

    def test_prompts_are_natural_unique_and_do_not_name_the_skill(self):
        prompts = [" ".join(f["prompt"].lower().split()) for f in self.fixtures]
        self.assertEqual(len(prompts), len(set(prompts)))
        for fixture in self.fixtures:
            prompt = fixture["prompt"]
            self.assertTrue(15 <= len(prompt) <= 500, fixture["id"])
            self.assertNotRegex(prompt, r"https?://")
            sid = fixture["skill_id"]
            pattern = re.compile(
                r"\b"
                + re.escape(sid)
                + r"\b|\b"
                + r"\s+".join(map(re.escape, sid.split("-")))
                + r"\b",
                re.IGNORECASE,
            )
            self.assertIsNone(pattern.search(prompt), f"{fixture['id']} leaks skill name")

    def test_expected_activation_flags(self):
        for fixture in self.fixtures:
            expected = fixture["kind"] in {"positive", "borderline"}
            self.assertEqual(fixture["expected_activation"], expected, fixture["id"])
            if fixture["kind"] == "borderline":
                self.assertEqual(fixture["stratum"], "borderline_positive")

    def test_author_and_independence_are_recorded_honestly(self):
        text = json.dumps(self.doc).lower()
        self.assertIn("self_authored_development_visible", text)
        self.assertNotIn("independent_author", text)
        self.assertNotIn("blind", text.replace("blind holdout", ""))


class RoutingBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(BENCHMARK.read_text(encoding="utf-8"))
        cls.cases = cls.doc["cases"]
        cls.gates = json.loads(GATES.read_text(encoding="utf-8"))
        cls.baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
        cls.skills = _skills_on_disk()

    def test_benchmark_is_versioned_and_well_formed(self):
        self.assertEqual(self.doc["schema_version"], 2)
        self.assertTrue(self.doc["frozen"])
        self.assertEqual(self.doc["independence"], "DEVELOPMENT-VISIBLE")
        ids = [c["id"] for c in self.cases]
        self.assertEqual(len(ids), len(set(ids)))
        prompts = [" ".join(c["prompt"].lower().split()) for c in self.cases]
        self.assertEqual(len(prompts), len(set(prompts)))
        for case in self.cases:
            self.assertRegex(case["id"], r"^[a-z0-9][a-z0-9-]*$")
            self.assertTrue(15 <= len(case["prompt"]) <= 500, case["id"])
            self.assertIn(case["kind"], {"positive", "ambiguous", "negative"})
            self.assertIn(case["split"], {"dev", "holdout"})
            self.assertTrue(case["acceptable_outcomes"])
            if case["kind"] == "negative":
                self.assertIsNone(case["expected_skill"])
                self.assertEqual(case["acceptable_outcomes"], ["ABSTAIN"])
            else:
                self.assertIn(case["expected_skill"], self.skills)
                self.assertIn(case["expected_skill"], case["acceptable_top3"])
                self.assertIn(case["expected_skill"], case["acceptable_outcomes"])
            for sid in case["acceptable_top3"] + case["hard_negatives"]:
                self.assertIn(sid, self.skills)

    def test_coverage_split_and_protected_subset(self):
        covered = {c["expected_skill"] for c in self.cases if c["expected_skill"]}
        self.assertEqual(covered, self.skills)
        dev = [c for c in self.cases if c["split"] == "dev"]
        holdout = [c for c in self.cases if c["split"] == "holdout"]
        fraction = len(holdout) / len(self.cases)
        self.assertGreaterEqual(fraction, 0.20)
        self.assertLessEqual(fraction, 0.30)
        self.assertEqual(self.doc["holdout"]["dev_cases"], len(dev))
        self.assertEqual(self.doc["holdout"]["holdout_cases"], len(holdout))
        self.assertEqual(self.doc["holdout"]["isolation"], "DEVELOPMENT-VISIBLE")
        protected = [c for c in self.cases if c["protected"]]
        self.assertGreater(len(protected), 0)
        self.assertEqual(self.doc["protected_subset"]["case_ids"], [c["id"] for c in protected])
        for case in protected:
            self.assertTrue(case.get("protected_reason"), case["id"])
        for case in self.cases:
            if case["protected"]:
                continue
            self.assertIsNone(case.get("protected_reason"))

    def test_frozen_gates_match_spec(self):
        regression = self.gates["regression_gate"]
        self.assertEqual(regression["deterministic_tolerance"], 0)
        for metric in (
            "top1_correct",
            "top3_correct",
            "missed_activations",
            "false_activations",
            "correct_abstentions",
            "protected_failures",
        ):
            self.assertEqual(regression["metrics"][metric]["tolerance"], 0)
        self.assertGreater(regression["latency"]["p95_allowance_factor"], 0)
        self.assertTrue(regression["abstain_all_fails"])
        qualification = self.gates["qualification_gate"]
        self.assertEqual(qualification["top1_min"], 0.80)
        self.assertEqual(qualification["top3_min"], 0.95)
        self.assertEqual(qualification["false_activation_max"], 0.05)
        self.assertEqual(qualification["missed_activation_max"], 0.10)
        self.assertEqual(qualification["correct_abstention_min"], 0.90)
        self.assertEqual(qualification["protected_failures_max"], 0)
        self.assertTrue(qualification["abstain_all_fails"])


class BaselineAndManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.benchmark = json.loads(BENCHMARK.read_text(encoding="utf-8"))
        cls.baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
        cls.manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        cls.act_baseline = json.loads(ACT_BASELINE.read_text(encoding="utf-8"))

    def test_manifest_hashes_match_frozen_files(self):
        self.assertTrue(self.manifest["frozen"])
        for rel, meta in self.manifest["files"].items():
            path = ROOT / rel
            self.assertTrue(path.is_file(), rel)
            self.assertEqual(_sha(path), meta["sha256"], f"frozen file modified: {rel}")
            self.assertEqual(path.stat().st_size, meta["bytes"], rel)

    def test_dev_baseline_is_consistent_with_predictions(self):
        self.assertTrue(self.baseline["fixture_sha256"] == _sha(BENCHMARK))
        self.assertEqual(self.baseline["split"], "dev")
        dev = [c for c in self.benchmark["cases"] if c["split"] == "dev"]
        self.assertEqual([p["id"] for p in self.baseline["predictions"]], [c["id"] for c in dev])
        metrics = self.baseline["metrics"]["dev"]
        preds = self.baseline["predictions"]
        skill_bearing = [p for p in preds if p["kind"] != "negative"]
        negatives = [p for p in preds if p["kind"] == "negative"]
        self.assertEqual(
            metrics["top1_correct"], sum(1 for p in skill_bearing if p["top1_correct"])
        )
        self.assertEqual(
            metrics["top3_correct"], sum(1 for p in skill_bearing if p["top3_correct"])
        )
        self.assertEqual(
            metrics["missed_activations"], sum(1 for p in skill_bearing if p["missed_activation"])
        )
        self.assertEqual(
            metrics["false_activations"], sum(1 for p in negatives if p["false_activation"])
        )
        self.assertEqual(
            metrics["correct_abstentions"],
            sum(1 for p in negatives if p["correct_abstention"]),
        )
        protected = [p for p in preds if p["protected"]]
        self.assertEqual(
            metrics["protected_failures"], sum(1 for p in protected if p["protected_failure"])
        )
        self.assertFalse(metrics["exact_abstain_all"])
        self.assertFalse(self.baseline["config"]["semantic_enabled"])
        self.assertFalse(self.baseline["config"]["rerank_enabled"])
        self.assertIn(self.baseline["qualification_on_dev"]["status"], {"QUALIFIED", "UNQUALIFIED"})

    def test_activation_live_baseline_is_not_fabricated(self):
        self.assertEqual(self.act_baseline["status"], "NOT_RUN")
        self.assertEqual(self.act_baseline["qualification_status"], "BLOCKED")
        self.assertIsNone(self.act_baseline["metrics"])
        self.assertEqual(self.act_baseline["fixture_sha256"], _sha(ACTIVATION))


if __name__ == "__main__":
    unittest.main()
