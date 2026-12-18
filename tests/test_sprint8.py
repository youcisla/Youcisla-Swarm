"""Sprint 8 tests: paired evaluation, candidate optimization and skill efficacy."""

from __future__ import annotations

import json
import unittest

from agent_foundry import candidate_optimization as OPT
from agent_foundry import evaluation_platform as EVAL
from agent_foundry import skill_efficacy as EFF


class EvaluationPlatformTests(unittest.TestCase):
    def _cases(self):
        return [
            EVAL.EvaluationCase(
                "r1",
                "routing",
                {"host_only": True, "current": True, "new": True},
                metadata={"cluster": "c1"},
            ),
            EVAL.EvaluationCase(
                "a1",
                "activation",
                {"host_only": True, "current": False, "new": True},
                split="held-out",
                metadata={"cluster": "c2"},
            ),
            EVAL.EvaluationCase(
                "g1",
                "governance",
                {"host_only": True, "current": True, "new": False},
                negative_control=True,
                metadata={"cluster": "c3"},
            ),
        ]

    def _arms(self):
        def make(name, cost, latency):
            return lambda case: EVAL.ArmResult(
                bool(case.input.get(name, True)),
                cost_tokens=cost,
                latency_ms=latency,
            )

        return {
            "host_only": make("host_only", 10, 3.0),
            "current": make("current", 9, 2.8),
            "new": make("new", 5, 1.5),
        }

    def _verifier(self, value, case):
        return bool(value)

    def test_paired_evaluation_metrics_controls_redaction_and_determinism(self):
        cases = self._cases()
        first = EVAL.run_paired_evaluation(
            cases,
            self._arms(),
            verifier=self._verifier,
            model_id="model-fixture",
            harness="fixture-harness",
            config={"temperature": 0},
            seeds=[7],
            dataset_custody="local-fixture",
            bootstrap_samples=30,
            bootstrap_seed=5,
        )
        second = EVAL.run_paired_evaluation(
            cases,
            self._arms(),
            verifier=self._verifier,
            model_id="model-fixture",
            harness="fixture-harness",
            config={"temperature": 0},
            seeds=[7],
            dataset_custody="local-fixture",
            bootstrap_samples=30,
            bootstrap_seed=5,
        )
        self.assertEqual(first, second)
        self.assertTrue(first["diagnostic_only"])
        self.assertFalse(first["qualification_claim"])
        self.assertEqual(first["settings"]["model_id"], "model-fixture")
        self.assertEqual(first["settings"]["harness"], "fixture-harness")
        self.assertEqual(first["settings"]["seeds"], [7])
        self.assertEqual(first["settings"]["split_counts"]["development-visible"], 2)
        self.assertEqual(first["settings"]["split_counts"]["held-out"], 1)
        self.assertEqual(first["settings"]["negative_control_cases"], 1)
        host = first["arms"]["host_only"]
        current = first["arms"]["current"]
        new = first["arms"]["new"]
        self.assertEqual(host["cases"], 2)
        self.assertEqual(host["successes"], 2)
        self.assertEqual(host["negative_controls"]["validated"], 0)
        self.assertEqual(new["cases"], 2)
        self.assertEqual(new["successes"], 2)
        self.assertEqual(new["negative_controls"]["validated"], 1)
        self.assertEqual(current["successes"], 1)
        self.assertIn("routing", new["per_category"])
        self.assertIn("activation", new["per_category"])
        self.assertNotIn("governance", new["per_category"])
        self.assertEqual(new["cost_tokens"], 15)
        self.assertEqual(new["cost_per_success"], round(15 / 2, 2))
        delta = first["deltas"]["new_vs_host_only"]["all"]
        self.assertIn("ci_low", delta)
        self.assertIn("ci_high", delta)
        self.assertEqual(delta["clusters"], 2)
        self.assertEqual(delta["delta"], 0.0)
        current_delta = first["deltas"]["new_vs_current"]["all"]
        self.assertAlmostEqual(current_delta["delta"], 0.5, places=4)
        self.assertIn("new_vs_current", first["deltas"])
        self.assertTrue(
            all(entry["output_preview_redacted"] is not None for entry in first["evidence"])
        )

    def test_arm_inputs_hide_labels_and_use_registry_verifier(self):
        seen_inputs: list[object] = []

        def arm(case):
            seen_inputs.append(case)
            self.assertFalse(hasattr(case, "expected_pass"))
            self.assertFalse(hasattr(case, "split"))
            self.assertFalse(hasattr(case, "negative_control"))
            return {"ok": True}

        cases = [
            EVAL.EvaluationCase(
                "held-1",
                "routing",
                {"public": True},
                split="held-out",
                metadata={"cluster": "secret"},
            )
        ]
        report = EVAL.run_paired_evaluation(
            cases,
            {"host_only": arm, "current": arm, "new": arm},
            verifier=EVAL.registry_verifier(
                "json_schema", {"schema": {"type": "object", "required": ["ok"]}}
            ),
            model_id="m",
            harness="h",
            bootstrap_samples=5,
        )
        self.assertEqual(len(seen_inputs), 3)
        self.assertEqual(report["arms"]["new"]["success_rate"], 1.0)

    def test_redaction_arm_errors_and_malformed_inputs(self):
        secret = "sk-ant-SYNTHETIC-EVAL-SECRET-1234567890"
        cases = [EVAL.EvaluationCase("s1", "security", {}, metadata={"a": True})]
        arms = {
            "host_only": lambda _case: secret,
            "current": lambda _case: (_ for _ in ()).throw(RuntimeError("boom")),
            "new": lambda _case: {"value": secret, "cost_tokens": 2, "latency_ms": 1.0},
        }
        report = EVAL.run_paired_evaluation(
            cases,
            arms,
            verifier=lambda value, _case: value == secret,
            model_id="m",
            harness="h",
            bootstrap_samples=5,
        )
        self.assertNotIn(secret, json.dumps(report))
        bearer = "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.signature"
        bearer_cases = [EVAL.EvaluationCase("b1", "security", {})]
        bearer_arms = {
            "host_only": lambda _c: bearer,
            "current": lambda _c: bearer,
            "new": lambda _c: bearer,
        }
        bearer_report = EVAL.run_paired_evaluation(
            bearer_cases,
            bearer_arms,
            verifier=lambda _v, _c: False,
            model_id="m",
            harness="h",
            bootstrap_samples=5,
        )
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9", json.dumps(bearer_report))
        self.assertEqual(report["arms"]["current"]["errors"], 1)
        self.assertEqual(report["arms"]["current"]["successes"], 0)
        self.assertIn("[REDACTED]", report["evidence"][0]["output_preview_redacted"])
        with self.assertRaises(ValueError):
            EVAL.run_paired_evaluation(
                [], self._arms(), verifier=self._verifier, model_id="m", harness="h"
            )
        with self.assertRaises(ValueError):
            EVAL.run_paired_evaluation(
                cases,
                {"host_only": arms["host_only"]},
                verifier=self._verifier,
                model_id="m",
                harness="h",
            )
        with self.assertRaises(ValueError):
            EVAL.run_paired_evaluation(
                [cases[0], cases[0]],
                self._arms(),
                verifier=self._verifier,
                model_id="m",
                harness="h",
            )
        with self.assertRaises(ValueError):
            EVAL.run_paired_evaluation(
                cases, self._arms(), verifier=self._verifier, model_id="", harness="h"
            )
        with self.assertRaises(ValueError):
            EVAL.EvaluationCase("bad", "unknown", {})


class CandidateOptimizationTests(unittest.TestCase):
    def _obs(
        self,
        count: int,
        prefix: str,
        *,
        base_ok=True,
        cand_ok=True,
        base_cost=100,
        cand_cost=50,
        base_lat=10.0,
        cand_lat=5.0,
    ):
        return [
            OPT.PairedObservation(
                case_id=f"{prefix}{index}",
                cluster=f"{prefix}-cluster-{index}",
                baseline_success=base_ok,
                candidate_success=cand_ok,
                baseline_cost_tokens=base_cost,
                candidate_cost_tokens=cand_cost,
                baseline_latency_ms=base_lat,
                candidate_latency_ms=cand_lat,
            )
            for index in range(count)
        ]

    def _inputs(self, **validation_overrides):
        validation = self._obs(10, "v", **validation_overrides)
        final = self._obs(10, "f")
        split = {
            "train": [f"t{i}" for i in range(5)],
            "validation": [row.case_id for row in validation],
            "final_test": [row.case_id for row in final],
        }
        change = OPT.CandidateChange("description", "skill-a", "old description", "new description")
        return change, validation, final, split

    def _evaluate(self, protocol, **kwargs):
        kwargs.setdefault("critical_checks", [lambda: True])
        kwargs.setdefault("final_critical_checks", [lambda: True])
        return OPT.evaluate_candidate(protocol, **kwargs)

    def test_gate_decisions_rejections_holdout_aa_and_budget(self):
        change, validation, final, split = self._inputs()
        protocol = OPT.OptimizationProtocol(
            quality_non_inferiority_margin=0.05,
            min_cost_gain=0.2,
            bootstrap_samples=40,
            seed=3,
            budget_tokens=1000,
        )
        accepted = self._evaluate(
            protocol,
            changes=[change],
            validation_observations=validation,
            final_test_observations=final,
            split_manifest=split,
            critical_deterministic_passed=True,
            validation_budget_tokens_used=100,
        )
        self.assertEqual(accepted.status, "ACCEPT")
        self.assertTrue(accepted.requires_explicit_approval)
        self.assertFalse(accepted.auto_promoted)
        self.assertEqual(accepted.code, "EVIDENCE_GATES_PASSED")

        aa = self._evaluate(
            protocol,
            changes=[change],
            validation_observations=validation,
            final_test_observations=final,
            split_manifest=split,
            critical_deterministic_passed=True,
            aa_control=True,
        )
        self.assertEqual(aa.code, "AA_FALSE_WIN")
        self.assertEqual(aa.status, "REJECT")

        budget = self._evaluate(
            protocol,
            changes=[change],
            validation_observations=validation,
            final_test_observations=final,
            split_manifest=split,
            critical_deterministic_passed=True,
            validation_budget_tokens_used=1001,
        )
        self.assertEqual(budget.status, "INCONCLUSIVE")
        self.assertEqual(budget.code, "BUDGET_EXHAUSTED")

        critical = self._evaluate(
            protocol,
            changes=[change],
            validation_observations=validation,
            final_test_observations=final,
            split_manifest=split,
            critical_deterministic_passed=False,
        )
        self.assertEqual(critical.code, "CRITICAL_TEST_FAILED")
        final_critical = self._evaluate(
            protocol,
            changes=[change],
            validation_observations=validation,
            final_test_observations=final,
            split_manifest=split,
            critical_deterministic_passed=True,
            final_critical_passed=False,
        )
        self.assertEqual(final_critical.code, "CRITICAL_TEST_FAILED")

        worse_change, worse_val, worse_final, worse_split = self._inputs(
            cand_ok=False, base_ok=True
        )
        worse = self._evaluate(
            protocol,
            changes=[worse_change],
            validation_observations=worse_val,
            final_test_observations=worse_final,
            split_manifest=worse_split,
            critical_deterministic_passed=True,
        )
        self.assertEqual(worse.status, "REJECT")
        self.assertEqual(worse.code, "QUALITY_REGRESSION")

        hold_change, hold_val, _hold_final, hold_split = self._inputs()
        failing_final = self._obs(10, "f", base_ok=True, cand_ok=False)
        holdout = self._evaluate(
            protocol,
            changes=[hold_change],
            validation_observations=hold_val,
            final_test_observations=failing_final,
            split_manifest=hold_split,
            critical_deterministic_passed=True,
        )
        self.assertEqual(holdout.status, "REJECT")
        self.assertEqual(holdout.code, "HOLDOUT_FAILURE")

        no_gain_change, no_gain_val, no_gain_final, no_gain_split = self._inputs(
            cand_cost=100, cand_lat=10.0
        )
        no_gain = self._evaluate(
            protocol,
            changes=[no_gain_change],
            validation_observations=no_gain_val,
            final_test_observations=no_gain_final,
            split_manifest=no_gain_split,
            critical_deterministic_passed=True,
        )
        self.assertEqual(no_gain.code, "NO_MEANINGFUL_GAIN")

        multi = self._evaluate(
            protocol,
            changes=[
                change,
                OPT.CandidateChange("rule", "rule-a", "old", "new"),
            ],
            validation_observations=validation,
            final_test_observations=final,
            split_manifest=split,
            critical_deterministic_passed=True,
        )
        self.assertEqual(multi.code, "MULTI_CHANGE_REJECTED")
        empty = self._evaluate(
            protocol,
            changes=[],
            validation_observations=validation,
            final_test_observations=final,
            split_manifest=split,
            critical_deterministic_passed=True,
        )
        self.assertEqual(empty.status, "INCONCLUSIVE")
        self.assertEqual(empty.code, "NO_CHANGE")
        overlap = dict(split)
        overlap["train"] = [validation[0].case_id]
        with self.assertRaises(ValueError):
            OPT.evaluate_candidate(
                protocol,
                changes=[change],
                validation_observations=validation,
                final_test_observations=final,
                split_manifest=overlap,
                critical_deterministic_passed=True,
            )

    def test_latency_gain_path_and_registry_approval_versioning_rollback(self):
        change, validation, final, split = self._inputs(
            cand_cost=100, base_cost=100, base_lat=10.0, cand_lat=5.0
        )
        latency_protocol = OPT.OptimizationProtocol(
            quality_non_inferiority_margin=0.05,
            min_cost_gain=1.0,
            min_latency_gain=0.2,
            bootstrap_samples=30,
        )
        latency = self._evaluate(
            latency_protocol,
            changes=[change],
            validation_observations=validation,
            final_test_observations=final,
            split_manifest=split,
            critical_deterministic_passed=True,
        )
        self.assertEqual(latency.status, "ACCEPT")

        initial = OPT.ArtifactVersion("skill-a", "description", "old description", version=1)
        registry = OPT.ArtifactRegistry(initial, trusted_approvers=("human:owner",))
        with self.assertRaises(PermissionError):
            registry.apply_candidate(latency, change, approval=None)
        version2 = OPT.ArtifactVersion(
            "skill-a",
            "description",
            "new description",
            version=2,
            parent_version=1,
        )
        digest = OPT.artifact_digest(version2)
        with self.assertRaises(PermissionError):
            registry.apply_candidate(
                latency,
                change,
                approval=OPT.ApprovalRecord("random-agent", digest),
            )
        with self.assertRaises(PermissionError):
            registry.apply_candidate(
                latency,
                change,
                approval=OPT.ApprovalRecord("human:owner", "0" * 64),
            )
        active = registry.apply_candidate(
            latency,
            change,
            approval=OPT.ApprovalRecord("human:owner", digest, "reviewed"),
        )
        self.assertEqual(active.version, 2)
        self.assertEqual(active.approved_by, "human:owner")
        self.assertEqual(registry.active.content, "new description")
        self.assertEqual(registry.audit[-1]["event"], "activate")

        rolled = registry.rollback(
            target_version=1,
            approval=OPT.ApprovalRecord("human:owner", OPT.artifact_digest(initial), "regression"),
            reason="regression",
        )
        self.assertEqual(rolled.version, 1)
        self.assertEqual(registry.active.content, "old description")
        self.assertEqual(registry.audit[-1]["event"], "rollback")
        third = OPT.ArtifactVersion(
            "skill-a",
            "description",
            "third description",
            version=3,
            parent_version=1,
        )
        activated = registry.activate_new_version(
            third,
            approval=OPT.ApprovalRecord("human:owner", OPT.artifact_digest(third)),
        )
        self.assertEqual(activated.version, 3)
        with self.assertRaises(ValueError):
            registry.apply_candidate(
                OPT.CandidateDecision("REJECT", "X", ()), change, approval=None
            )
        with self.assertRaises(ValueError):
            registry.apply_candidate(
                latency,
                OPT.CandidateChange("description", "skill-a", "wrong", "new"),
                approval=OPT.ApprovalRecord("human:owner", digest),
            )
        # Approval digest is version/parent-bound and cannot be replayed to v4.
        replay_artifact = OPT.ArtifactVersion(
            "skill-a",
            "description",
            "fourth description",
            version=4,
            parent_version=3,
        )
        with self.assertRaises(PermissionError):
            registry.activate_new_version(
                replay_artifact,
                approval=OPT.ApprovalRecord("human:owner", digest),
            )

    def test_weighted_clusters_consistent_benefit_zero_baseline_critical_and_duplicates(self):
        protocol = OPT.OptimizationProtocol(
            quality_non_inferiority_margin=0.02,
            min_cost_gain=0.2,
            bootstrap_samples=20,
            seed=2,
        )
        validation = [
            OPT.PairedObservation(
                f"big-{i}",
                cluster="big",
                baseline_success=True,
                candidate_success=False,
                baseline_cost_tokens=100,
                candidate_cost_tokens=0,
            )
            for i in range(100)
        ] + [
            OPT.PairedObservation(
                f"small-{i}",
                cluster=f"small-{i}",
                baseline_success=False,
                candidate_success=True,
                baseline_cost_tokens=100,
                candidate_cost_tokens=0,
            )
            for i in range(9)
        ]
        final = [
            OPT.PairedObservation(
                "final-1",
                baseline_success=True,
                candidate_success=True,
                baseline_cost_tokens=100,
                candidate_cost_tokens=50,
            )
        ]
        split = {
            "train": ["t0"],
            "validation": [row.case_id for row in validation],
            "final_test": ["final-1"],
        }
        change = OPT.CandidateChange("description", "skill-a", "old", "new")
        weighted = self._evaluate(
            protocol,
            changes=[change],
            validation_observations=validation,
            final_test_observations=final,
            split_manifest=split,
        )
        self.assertEqual(weighted.status, "REJECT")
        self.assertEqual(weighted.code, "QUALITY_REGRESSION")
        self.assertLess(weighted.metrics["validation"]["quality_delta"]["point"], 0.0)

        # No single benefit metric clears both validation and final splits.
        mixed_protocol = OPT.OptimizationProtocol(
            quality_non_inferiority_margin=0.05,
            min_cost_gain=0.2,
            min_latency_gain=0.2,
            bootstrap_samples=20,
            seed=4,
        )
        val_mixed = self._obs(5, "v", base_cost=100, cand_cost=50, base_lat=10.0, cand_lat=10.0)
        final_mixed = self._obs(5, "f", base_cost=100, cand_cost=100, base_lat=10.0, cand_lat=5.0)
        mixed_split = {
            "train": ["t0"],
            "validation": [row.case_id for row in val_mixed],
            "final_test": [row.case_id for row in final_mixed],
        }
        mixed = self._evaluate(
            mixed_protocol,
            changes=[change],
            validation_observations=val_mixed,
            final_test_observations=final_mixed,
            split_manifest=mixed_split,
        )
        self.assertEqual(mixed.code, "NO_MEANINGFUL_GAIN")

        zero_baseline_val = self._obs(
            5, "zbv", base_cost=0, cand_cost=100, base_lat=0.0, cand_lat=0.0
        )
        zero_baseline_final = self._obs(
            5, "zbf", base_cost=0, cand_cost=100, base_lat=0.0, cand_lat=0.0
        )
        zero_split = {
            "train": ["t0"],
            "validation": [row.case_id for row in zero_baseline_val],
            "final_test": [row.case_id for row in zero_baseline_final],
        }
        zero_cost = self._evaluate(
            protocol,
            changes=[change],
            validation_observations=zero_baseline_val,
            final_test_observations=zero_baseline_final,
            split_manifest=zero_split,
        )
        self.assertEqual(zero_cost.code, "NO_MEANINGFUL_GAIN")
        self.assertLess(zero_cost.metrics["validation"]["cost_gain"]["point"], 0.0)

        # Missing or failing deterministic checks must fail closed.
        base_change, base_val, base_final, base_split = self._inputs()
        no_checks = OPT.evaluate_candidate(
            protocol,
            changes=[base_change],
            validation_observations=base_val,
            final_test_observations=base_final,
            split_manifest=base_split,
        )
        self.assertEqual(no_checks.code, "CRITICAL_TEST_FAILED")
        failing_check = self._evaluate(
            protocol,
            changes=[base_change],
            validation_observations=base_val,
            final_test_observations=base_final,
            split_manifest=base_split,
            critical_checks=[lambda: False],
        )
        self.assertEqual(failing_check.code, "CRITICAL_TEST_FAILED")
        with self.assertRaises(ValueError):
            OPT.OptimizationProtocol(max_changes=2)
        with self.assertRaises(ValueError):
            OPT.OptimizationProtocol(min_cost_gain=0.0)

        # A/A with no difference is inconclusive rather than a false win.
        equal_val = self._obs(4, "av", base_cost=100, cand_cost=100, base_lat=5.0, cand_lat=5.0)
        equal_final = self._obs(4, "af", base_cost=100, cand_cost=100, base_lat=5.0, cand_lat=5.0)
        equal_split = {
            "train": ["t0"],
            "validation": [row.case_id for row in equal_val],
            "final_test": [row.case_id for row in equal_final],
        }
        no_diff = self._evaluate(
            protocol,
            changes=[base_change],
            validation_observations=equal_val,
            final_test_observations=equal_final,
            split_manifest=equal_split,
            aa_control=True,
        )
        self.assertEqual(no_diff.status, "INCONCLUSIVE")
        self.assertEqual(no_diff.code, "AA_NO_DIFFERENCE")

        duplicate_val = [base_val[0], base_val[0], *base_val[1:]]
        with self.assertRaises(ValueError):
            self._evaluate(
                protocol,
                changes=[base_change],
                validation_observations=duplicate_val,
                final_test_observations=base_final,
                split_manifest=base_split,
            )


class SkillEfficacyTests(unittest.TestCase):
    def _observations(self):
        return [
            EFF.EfficacyObservation("c1", "skill-a", "code", "claude", True, True, 10, 8),
            EFF.EfficacyObservation("c2", "skill-a", "code", "claude", True, False, 10, 12),
            EFF.EfficacyObservation("c3", "skill-b", "docs", "codex", False, True, 5, 3),
            EFF.EfficacyObservation("c4", "skill-b", "docs", "codex", False, True, 5, 3),
        ]

    def test_skill_efficacy_negative_deltas_breakdowns_and_flags(self):
        report = EFF.evaluate_skill_efficacy(self._observations())
        self.assertTrue(report["diagnostic_only"])
        self.assertFalse(report["qualification_gates_evaluated"])
        self.assertFalse(report["qualification_claim"])
        self.assertFalse(report["external_aggregates_imported"])
        self.assertEqual(report["overall"]["cases"], 4)
        self.assertEqual(report["overall"]["baseline_success_rate"], 0.5)
        self.assertEqual(report["overall"]["with_skill_success_rate"], 0.75)
        self.assertEqual(report["overall"]["success_delta"], 0.25)
        self.assertFalse(report["overall"]["negative_delta"])
        self.assertTrue(report["per_skill"]["skill-a"]["negative_delta"])
        self.assertEqual(report["per_skill"]["skill-a"]["success_delta"], -0.5)
        self.assertEqual(report["per_skill"]["skill-a"]["baseline_cost_per_success"], 10.0)
        self.assertEqual(report["per_skill"]["skill-a"]["with_skill_cost_per_success"], 20.0)
        self.assertIn("code", report["per_domain"])
        self.assertIn("codex", report["per_harness"])
        self.assertTrue(
            any(
                item["scope"] == "skill" and item["id"] == "skill-a"
                for item in report["negative_deltas"]
            )
        )
        self.assertEqual(len(report["per_skill_domain_harness"]), 2)
        with self.assertRaises(ValueError):
            EFF.evaluate_skill_efficacy([])
        with self.assertRaises(ValueError):
            EFF.EfficacyObservation("", "s", "d", "h", True, True)
        duplicate_obs = self._observations()
        with self.assertRaises(ValueError):
            EFF.evaluate_skill_efficacy([duplicate_obs[0], duplicate_obs[0]])
        fractional = EFF.evaluate_skill_efficacy(
            [
                EFF.EfficacyObservation("f1", "s", "d", "h", True, True),
                EFF.EfficacyObservation("f2", "s", "d", "h", False, True),
                EFF.EfficacyObservation("f3", "s", "d", "h", False, False),
            ]
        )
        self.assertEqual(fractional["overall"]["success_delta"], 0.3333)

    def test_judge_agreement_accuracy_kappa_and_validation(self):
        same = EFF.judge_agreement(["pass", "fail", "pass"], ["pass", "fail", "pass"])
        self.assertEqual(same["accuracy"], 1.0)
        self.assertEqual(same["cohen_kappa"], 1.0)
        self.assertEqual(same["per_label"]["pass"]["true_positive"], 2)
        disagree = EFF.judge_agreement(["pass", "pass", "pass"], ["pass", "fail", "fail"])
        self.assertLess(disagree["accuracy"], 1.0)
        self.assertLess(disagree["cohen_kappa"], same["cohen_kappa"])
        self.assertFalse(disagree["qualification_gates_evaluated"])
        self.assertFalse(disagree["external_aggregates_imported"])
        self.assertEqual(disagree["reference_provenance"], "unspecified")
        human = EFF.judge_agreement(
            ["a", "c"],
            ["b", "c"],
            labels=["a", "b"],
            reference_provenance="human",
        )
        self.assertEqual(human["cohen_kappa"], 0.3333)
        self.assertIn("c", human["per_label"])
        self.assertEqual(human["reference_provenance"], "human")
        with self.assertRaises(ValueError):
            EFF.judge_agreement(["a"], ["a"], reference_provenance="guess")
        with self.assertRaises(ValueError):
            EFF.judge_agreement(["a"], ["a", "b"])
        with self.assertRaises(ValueError):
            EFF.judge_agreement([], [])


if __name__ == "__main__":
    unittest.main()
