"""N19: honest paired efficacy harness.

Offline fake-provider only. Tests cover missing verifiers, asymmetric arm
failures, order alternation, insufficient-evidence refusal and artifact
provenance/stability.
"""

from __future__ import annotations

import dataclasses
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from youcisla_swarm.config import Config
from youcisla_swarm.eval import (
    build_artifact,
    estimate_run,
    paired_statistics,
    run_eval,
    sign_test_p,
    verify_output,
)
from youcisla_swarm.indexer import build_index, write_index

ROOT = Path(__file__).resolve().parent.parent
GENERIC_MARKER = "You are a helpful assistant"


def _cfg(tmp: Path) -> Config:
    index_path = tmp / "index.json"
    write_index(build_index(ROOT / "skills"), index_path)
    base = Config()
    core = dataclasses.replace(
        base.core, index_path=str(index_path), skills_dir=str(ROOT / "skills")
    )
    return dataclasses.replace(base, core=core)


def _tasks(tmp: Path, tasks: list[dict]) -> Path:
    path = tmp / "tasks.json"
    path.write_text(json.dumps(tasks), encoding="utf-8")
    return path


def _is_with_arm(messages: list[dict]) -> bool:
    joined = " ".join(str(m.get("content", "")) for m in messages)
    return GENERIC_MARKER not in joined


def _provider(text_with: str, text_without: str):
    calls: list[str] = []

    def completion(messages, **kwargs):
        arm = "with_skill" if _is_with_arm(messages) else "no_skill"
        calls.append(arm)
        text = text_with if arm == "with_skill" else text_without
        return (text, 12, 0.001, {"prompt_tokens": 5, "completion_tokens": 7})

    completion.calls = calls  # type: ignore[attr-defined]
    return completion


class HarnessEvidenceTests(unittest.TestCase):
    def test_missing_verifier_is_unscored_and_lift_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            cfg = _cfg(tmp)
            tasks = _tasks(
                tmp,
                [{"id": "t1", "prompt": "hello", "skill": "api-design"}],
            )
            with patch("youcisla_swarm.executor.complete", _provider("ok", "ok")):
                result = run_eval(
                    tasks,
                    cfg=cfg,
                    min_paired_sample=1,
                    write_artifact=False,
                )
            self.assertEqual(result["status"], "insufficient_evidence")
            self.assertIsNone(result["skill_lift"])
            self.assertIsNone(result["tasks"][0]["with_skill_pass"])
            self.assertIsNone(result["tasks"][0]["no_skill_pass"])
            self.assertEqual(result["counters"]["with_skill"]["unscored"], 1)
            self.assertIn("sample_below_minimum", result["reasons"])

    def test_invalid_verifier_never_becomes_a_failure_score(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            cfg = _cfg(tmp)
            tasks = _tasks(
                tmp,
                [
                    {
                        "id": "t1",
                        "prompt": "hello",
                        "skill": "api-design",
                        "expect": {"kind": "nonsense", "value": "x"},
                    }
                ],
            )
            with patch("youcisla_swarm.executor.complete", _provider("ok", "ok")):
                result = run_eval(tasks, cfg=cfg, min_paired_sample=1, write_artifact=False)
            self.assertIsNone(result["tasks"][0]["with_skill_pass"])
            self.assertIn("invalid_verifier", result["reasons"])
            self.assertIsNone(result["skill_lift"])

    def test_asymmetric_arm_failure_is_not_counted_as_failure(self):
        def completion(messages, **kwargs):
            if _is_with_arm(messages):
                raise RuntimeError("provider down for the skill arm")
            return ("pagination answer", 12, 0.001, {"prompt_tokens": 5})

        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            cfg = _cfg(tmp)
            tasks = _tasks(
                tmp,
                [
                    {
                        "id": "t1",
                        "prompt": "hello",
                        "skill": "api-design",
                        "expect": {"kind": "contains", "value": "pagination"},
                    }
                ],
            )
            with patch("youcisla_swarm.executor.complete", completion):
                result = run_eval(tasks, cfg=cfg, min_paired_sample=1, write_artifact=False)
            task = result["tasks"][0]
            self.assertEqual(task["with_skill"]["state"], "provider_failure")
            self.assertEqual(task["no_skill"]["state"], "pass")
            self.assertIsNone(task["with_skill_pass"])
            self.assertFalse(task["scored"])
            self.assertEqual(result["counters"]["with_skill"]["provider_failure"], 1)
            self.assertEqual(result["counters"]["with_skill"]["fail"], 0)
            self.assertEqual(result["status"], "insufficient_evidence")
            self.assertIn("provider_failure_in_arm", result["reasons"])
            self.assertIsNone(result["skill_lift"])

    def test_alternating_arm_order(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            cfg = _cfg(tmp)
            tasks = _tasks(
                tmp,
                [
                    {
                        "id": "a",
                        "prompt": "first",
                        "skill": "api-design",
                        "expect": {"kind": "contains", "value": "ok"},
                    },
                    {
                        "id": "b",
                        "prompt": "second",
                        "skill": "api-design",
                        "expect": {"kind": "contains", "value": "ok"},
                    },
                ],
            )
            provider = _provider("ok", "ok")
            with patch("youcisla_swarm.executor.complete", provider):
                result = run_eval(tasks, cfg=cfg, min_paired_sample=1, write_artifact=False)
            self.assertEqual(result["tasks"][0]["order"], ["with_skill", "no_skill"])
            self.assertEqual(result["tasks"][1]["order"], ["no_skill", "with_skill"])
            # Simulation order as actually dispatched follows the recorded order.
            self.assertEqual(provider.calls, ["with_skill", "no_skill", "no_skill", "with_skill"])

    def test_insufficient_sample_refuses_lift(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            cfg = _cfg(tmp)
            tasks = _tasks(
                tmp,
                [
                    {
                        "id": "a",
                        "prompt": "one",
                        "skill": "api-design",
                        "expect": {"kind": "contains", "value": "pagination"},
                    },
                    {
                        "id": "b",
                        "prompt": "two",
                        "skill": "api-design",
                        "expect": {"kind": "contains", "value": "pagination"},
                    },
                ],
            )
            with patch(
                "youcisla_swarm.executor.complete",
                _provider("pagination", "pagination"),
            ):
                result = run_eval(tasks, cfg=cfg, min_paired_sample=8, write_artifact=False)
            self.assertEqual(result["status"], "insufficient_evidence")
            self.assertEqual(result["scored"], 2)
            self.assertIsNone(result["skill_lift"])
            self.assertIn("sample_below_minimum", result["reasons"])

    def test_valid_run_reports_symmetric_lift(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            cfg = _cfg(tmp)
            tasks = _tasks(
                tmp,
                [
                    {
                        "id": f"t{i}",
                        "prompt": f"task {i}",
                        "skill": "api-design",
                        "expect": {"kind": "contains", "value": "pagination"},
                    }
                    for i in range(3)
                ],
            )
            with patch(
                "youcisla_swarm.executor.complete",
                _provider("pagination cursor", "nothing useful"),
            ):
                result = run_eval(tasks, cfg=cfg, min_paired_sample=3, write_artifact=False)
            self.assertEqual(result["status"], "valid")
            self.assertEqual(result["scored"], 3)
            self.assertEqual(result["pairs"]["with_only"], 3)
            self.assertEqual(result["with_skill_pass_rate"], 1.0)
            self.assertEqual(result["no_skill_pass_rate"], 0.0)
            self.assertEqual(result["skill_lift"], 1.0)
            self.assertEqual(result["cost"]["cost_status"], "reported")
            self.assertGreater(result["cost"]["total_usd"], 0)


def _ok_tasks(count: int, skill: str = "api-design") -> list[dict]:
    return [
        {
            "id": f"t{i}",
            "prompt": f"question {i}",
            "skill": skill,
            "expect": {"kind": "contains", "value": "yes"},
        }
        for i in range(count)
    ]


class StudyRunTests(unittest.TestCase):
    def _run(self, count: int, provider, **kwargs):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            tasks = _tasks(tmp, _ok_tasks(count))
            with patch("youcisla_swarm.executor.complete", provider):
                return run_eval(tasks, cfg=_cfg(tmp), write_artifact=False, **kwargs)

    def test_repeats_do_not_inflate_the_sample(self):
        result = self._run(2, _provider("yes", "no"), repeats=5)
        self.assertEqual(result["scored"], 10)
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["reasons"], ["sample_below_minimum"])

    def test_repeats_alternate_the_order_of_each_task(self):
        result = self._run(1, _provider("yes", "no"), repeats=2, min_paired_sample=1)
        first, second = (row["order"] for row in result["tasks"])
        self.assertEqual(first, second[::-1])

    def test_consistent_win_is_reported_per_skill(self):
        result = self._run(8, _provider("yes", "no"))
        for stats in (result["statistics"], result["per_skill"]["api-design"]):
            self.assertEqual(stats["verdict"], "skill_better")
            self.assertEqual(stats["tasks_better"], 8)
            self.assertIsNone(stats["interval_95"])

    def test_no_difference_is_inconclusive(self):
        result = self._run(8, _provider("yes", "yes"))
        self.assertEqual(result["statistics"]["verdict"], "inconclusive")

    def test_cost_cap_stops_before_the_next_pair(self):
        provider = _provider("yes", "no")  # 0.001 per call, 0.002 per pair
        result = self._run(8, provider, max_cost_usd=0.005)
        self.assertEqual(len(provider.calls), 4)
        self.assertLessEqual(result["total_cost_usd"], 0.005)
        self.assertIn("cost_cap_reached", result["reasons"])
        self.assertIsNone(result["skill_lift"])

    def test_capped_run_stops_when_cost_is_not_reported(self):
        calls = []

        def unpriced(messages, **kwargs):
            calls.append(1)
            return ("yes", 12, 0.0, {"prompt_tokens": 5, "completion_tokens": 7})

        result = self._run(8, unpriced, max_cost_usd=1.0)
        self.assertEqual(len(calls), 2)
        self.assertIn("cost_unknown_under_cap", result["reasons"])

    def test_unknown_skill_is_rejected_before_any_call(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            tasks = _tasks(tmp, _ok_tasks(1, skill="no-such-skill"))
            provider = _provider("yes", "no")
            with (
                patch("youcisla_swarm.executor.complete", provider),
                self.assertRaisesRegex(ValueError, "no-such-skill"),
            ):
                run_eval(tasks, cfg=_cfg(tmp), write_artifact=False)
            self.assertEqual(provider.calls, [])

    def _failing(self, *failing_calls):
        good, calls = _provider("yes", "no"), []

        def provider(messages, **kwargs):
            calls.append(1)
            if len(calls) in failing_calls:
                raise RuntimeError("Missing key sk-ant-SYNTHETIC-VALUE-1234567890")
            return good(messages, **kwargs)

        provider.calls = calls
        return provider

    def test_run_stops_when_the_first_pair_fails(self):
        provider = self._failing(*range(1, 100))
        result = self._run(8, provider, max_cost_usd=1.0)
        self.assertEqual(len(result["tasks"]), 1)
        self.assertIn("stopped_after_provider_failure", result["reasons"])
        self.assertNotIn("cost_unknown_under_cap", result["reasons"])
        error = result["tasks"][0]["with_skill"]["error"]
        self.assertEqual(error, "error detail withheld by outbound policy")

    def test_one_failed_call_is_tried_again(self):
        with patch("youcisla_swarm.eval.RETRY_PAUSE_SECONDS", 0):
            result = self._run(8, self._failing(4), max_cost_usd=1.0)
        self.assertEqual(result["status"], "valid")
        self.assertEqual(result["statistics"]["tasks_better"], 8)

    def test_skills_dir_needs_no_installed_index(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            base = Config()
            core = dataclasses.replace(base.core, index_path=str(tmp / "none.json"))
            cfg = dataclasses.replace(base, core=core)
            tasks = _tasks(tmp, _ok_tasks(1))
            with self.assertRaisesRegex(RuntimeError, "--skills-dir"):
                run_eval(tasks, cfg=cfg, write_artifact=False)
            with patch("youcisla_swarm.executor.complete", _provider("yes", "no")):
                result = run_eval(tasks, cfg=cfg, write_artifact=False, skills_dir=ROOT / "skills")
        self.assertTrue(result["tasks"][0]["with_skill_pass"])

    def test_outputs_are_stored_only_on_request(self):
        plain = self._run(1, _provider("yes", "no"))
        self.assertNotIn("output", plain["tasks"][0]["with_skill"])
        saved = self._run(1, _provider("yes", "no"), save_outputs=True)
        self.assertEqual(saved["tasks"][0]["with_skill"]["output"], "yes")

    def test_estimate_makes_no_model_call(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            provider = _provider("yes", "no")
            with patch("youcisla_swarm.executor.complete", provider):
                sized = estimate_run(
                    _tasks(tmp, _ok_tasks(3)), cfg=_cfg(tmp), model="no-such/model", repeats=2
                )
            self.assertEqual(provider.calls, [])
            self.assertEqual(sized["calls"], 12)
            self.assertGreater(sized["prompt_tokens"], 0)
            self.assertIsNone(sized["cost_usd"])
            self.assertEqual(sized["output_tokens"], 12000)
            self.assertIn("assumed", sized["output_basis"])

    def test_estimate_prices_each_call_by_its_own_size(self):
        # Like models that cost more above a prompt size: only the sum of all calls is that long.
        def price(model, prompt, reply):
            return prompt * (1.0 if prompt < 5_000 else 100.0)

        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            tasks = _tasks(tmp, _ok_tasks(3))
            with patch("youcisla_swarm.eval.token_cost", price):
                sized = estimate_run(tasks, cfg=_cfg(tmp), model="tiered/model", repeats=200)
        self.assertGreater(sized["prompt_tokens"], 5_000)
        self.assertEqual(sized["cost_usd"], sized["prompt_tokens"])


class StatisticsTests(unittest.TestCase):
    def test_sign_test_matches_exact_values(self):
        self.assertEqual(sign_test_p(0, 0), 1.0)
        self.assertAlmostEqual(sign_test_p(5, 0), 0.0625)
        self.assertAlmostEqual(sign_test_p(6, 0), 0.03125)
        self.assertAlmostEqual(sign_test_p(1, 7), 0.0703125)
        self.assertEqual(sign_test_p(4, 4), 1.0)

    def test_interval_contains_the_mean_and_is_repeatable(self):
        def row(i, with_state, without_state):
            return {
                "id": str(i),
                "scored": True,
                "with_skill": {"state": with_state},
                "no_skill": {"state": without_state},
            }

        rows = [row(i, "pass", "fail" if i < 4 else "pass") for i in range(10)]
        stats = paired_statistics(rows)
        low, high = stats["interval_95"]
        self.assertTrue(low <= stats["mean_difference"] <= high)
        self.assertEqual(stats, paired_statistics(rows))


class CombinedVerifierTests(unittest.TestCase):
    def test_broken_child_is_unscored_not_failed(self):
        broken = {"kind": "regex", "value": "("}
        good = {"kind": "contains", "value": "a"}
        for spec in (
            {"kind": "all", "value": [good, broken]},
            {"kind": "any", "value": [good, broken]},
            {"kind": "not", "value": broken},
            {"kind": "all", "value": []},
            {"kind": "not"},
            {"kind": "max_words", "value": "5"},
            {"kind": "json_schema", "value": {"type": "nonsense"}},
        ):
            with self.subTest(spec=spec):
                passed, error = verify_output(spec, "a")
                self.assertIsNone(passed)
                self.assertTrue(error)


class ArtifactTests(unittest.TestCase):
    def _run(self, tmp: Path, **kwargs):
        cfg = _cfg(tmp)
        tasks = _tasks(
            tmp,
            [
                {
                    "id": "t1",
                    "prompt": "hello",
                    "skill": "api-design",
                    "expect": {"kind": "contains", "value": "ok"},
                }
            ],
        )
        # Call times are measured, so the clock is fixed like the run id and the date.
        clock = types.SimpleNamespace(time=lambda: 0.0)
        with (
            patch("youcisla_swarm.executor.complete", _provider("ok", "ok")),
            patch("youcisla_swarm.executor.time", clock),
        ):
            return run_eval(tasks, cfg=cfg, min_paired_sample=1, **kwargs)

    def test_artifact_is_written_and_stable(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            out = tmp / "evals"
            kwargs = {
                "artifact_dir": out,
                "run_id": "run-fixed",
                "revision": "rev-fixed",
                "created_at": "2026-01-01T00:00:00+00:00",
            }
            first = self._run(tmp, **kwargs)
            path = Path(first["artifact_path"])
            self.assertTrue(path.is_file())
            raw_first = path.read_bytes()
            self._run(tmp, **kwargs)
            self.assertEqual(raw_first, path.read_bytes())
            artifact = json.loads(raw_first)
            for key in (
                "schema_version",
                "run_id",
                "created_at",
                "revision",
                "settings",
                "arms",
                "counters",
                "paired",
                "cost",
                "results",
            ):
                self.assertIn(key, artifact)
            self.assertEqual(artifact["revision"], "rev-fixed")
            self.assertEqual(artifact["run_id"], "run-fixed")
            self.assertEqual(artifact["schema_version"], 1)
            self.assertEqual(
                artifact["arms"]["with_skill"]["hash"] != artifact["arms"]["no_skill"]["hash"],
                True,
            )
            self.assertEqual(artifact["settings"]["min_paired_sample"], 1)
            self.assertEqual(artifact["results"][0]["order"], ["with_skill", "no_skill"])

    def test_build_artifact_is_pure(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            result = self._run(tmp, write_artifact=False)
            settings = result["settings"]
            with_skill_ids = [
                r["skill"] for r in result["tasks"] if r["skill"] != "generic-reasoning"
            ]
            common = {
                "results": result["tasks"],
                "with_counters": result["counters"]["with_skill"],
                "without_counters": result["counters"]["no_skill"],
                "paired_count": result["scored"],
                "with_pass": result["pairs"]["with_only"] + result["pairs"]["both_pass"],
                "without_pass": result["pairs"]["without_only"] + result["pairs"]["both_pass"],
                "cost": result["cost"],
                "status": result["status"],
                "reasons": result["reasons"],
                "settings": settings,
                "run_id": "fixed",
                "revision": "rev",
                "created_at": "2026-01-01T00:00:00+00:00",
                "tasks_path": "tasks.json",
                "task_ids": [r["id"] for r in result["tasks"]],
                "with_skill_ids": with_skill_ids,
                "hashes": {"api-design": "sha"},
            }
            first = build_artifact(**common)
            second = build_artifact(**common)
            self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
