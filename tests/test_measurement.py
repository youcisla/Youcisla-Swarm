"""Real-run reports, study planning, candidates, adoption and the baseline record."""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from click.testing import CliRunner

from youcisla_swarm import adoption, candidates, memory, studies
from youcisla_swarm.calibration import agreement
from youcisla_swarm.catalog import file_sha256, parse_frontmatter
from youcisla_swarm.cli import cli
from youcisla_swarm.config import Config
from youcisla_swarm.eval import missing_data, run_eval, sign_test_p
from youcisla_swarm.indexer import build_index
from youcisla_swarm.logging_db import log_execution
from youcisla_swarm.reporting import MIN_SLOW_END_SAMPLES, percentile, performance_report

ROOT = Path(__file__).resolve().parent.parent
SKILL = """---
name: greet
description: 'Write greetings: tone and length. Use when greeting a customer.'
---

# Greet

## Tone

Warm and short.

## Examples

```
## Not a heading
- not a rule
```

## Rules

- Say hello first.
- Use the name.
- Never share a password.
"""


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_"), ROOT / f"scripts/{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def write_skill(root: Path, text: str = SKILL) -> Path:
    path = root / "greet" / "SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def stub_config() -> Config:
    core = dataclasses.replace(Config().core, default_llm="test/m", fallback_llms=[])
    return dataclasses.replace(Config(), core=core)


class TempCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "log.db"

    def log(self, **fields):
        values = {
            "skill_id": "greet",
            "prompt": "p",
            "output": "o",
            "tokens_used": 10,
            "duration_seconds": 1.0,
            "success": True,
            "cost_usd": 0.01,
            "cost_status": "reported",
            "model": "m",
        }
        return log_execution(self.db, **{**values, **fields})


class PerformanceTests(TempCase):
    def test_failed_runs_are_part_of_the_cost_of_a_success(self):
        self.log(duration_seconds=1)
        self.log(duration_seconds=3)
        self.log(success=False, cost_usd=0.04, duration_seconds=60)
        self.log(cost_usd=0.0, cost_status="unknown", duration_seconds=2)
        report = performance_report(self.db)
        overall = report["overall"]
        self.assertEqual(overall["cost_per_success"]["cost_per_result_usd"], 0.03)
        self.assertEqual(overall["runs_without_price"], 1)
        self.assertEqual(overall["times"]["p50_seconds"], 2)
        self.assertIsNone(overall["times"]["p95_seconds"])
        self.assertEqual(report["failed_runs"]["known_cost_usd"], 0.04)

    def test_no_success_gives_no_price_rather_than_zero(self):
        self.log(success=False)
        cost = performance_report(self.db)["overall"]["cost_per_success"]
        self.assertIsNone(cost["cost_per_result_usd"])

    def test_the_slow_end_appears_with_enough_runs(self):
        for second in range(1, MIN_SLOW_END_SAMPLES + 1):
            self.log(duration_seconds=second)
        self.assertEqual(performance_report(self.db)["overall"]["times"]["p95_seconds"], 19)
        self.assertEqual(percentile([3, 1, 2], 50), 2)
        self.assertIsNone(percentile([], 50))

    def test_a_person_outranks_the_judge(self):
        liked = self.log(judge_verdict="reject")
        self.log(judge_verdict="pass")
        self.log(judge_verdict="revise")
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE executions SET feedback = 1 WHERE id = ?", (liked,))
        conn.close()
        good = performance_report(self.db)["overall"]["cost_per_good_result"]
        self.assertEqual((good["runs"], good["good"]), (3, 2))
        self.assertEqual(good["cost_per_result_usd"], 0.015)

    def test_cache_and_extra_calls(self):
        call = {"prompt_tokens": 80, "completion_tokens": 20, "cost_status": "reported"}
        self.log(
            prompt_tokens=100,
            cached_tokens=50,
            calls=[
                {**call, "role": "primary", "cost_usd": 0.01, "status": "ok"},
                {**call, "role": "judge", "cost_usd": 0.002, "status": "ok"},
            ],
        )
        self.log(prompt_tokens=100, duration_seconds=5)
        report = performance_report(self.db)
        self.assertEqual(report["cache"]["cached_share"], 0.25)
        self.assertEqual(report["cache"]["times_without"]["p50_seconds"], 5)
        self.assertEqual(report["calls_by_role"]["judge"]["tokens"], 100)

    def test_studies_are_left_out_unless_asked_for(self):
        self.log()
        self.log(request_meta={"origin": "eval"})
        self.assertEqual(performance_report(self.db)["overall"]["runs"], 1)
        self.assertEqual(performance_report(self.db)["study_calls_left_out"], 1)
        everything = performance_report(self.db, include_studies=True)
        self.assertEqual(everything["overall"]["runs"], 2)

    def test_a_missing_log_is_not_created(self):
        report = performance_report(self.db)
        self.assertFalse(report["db_readable"])
        self.assertFalse(self.db.exists())

    def test_the_command_prints_both_prices(self):
        self.log()
        with patch("youcisla_swarm.config.LOG_DB_PATH", self.db):
            shown = CliRunner().invoke(cli, ["measure", "runs"])
            data = CliRunner().invoke(cli, ["measure", "runs", "--json"])
        self.assertEqual(shown.exit_code, 0, shown.output)
        self.assertIn("$0.0100", shown.output)
        self.assertEqual(json.loads(data.output)["overall"]["runs"], 1)


class StudyCommandTests(TempCase):
    """The documented study command, with a stand-in for the model."""

    def test_the_documented_command_writes_a_result_that_can_be_reported(self):
        def answer(messages, **kwargs):
            usage = {"prompt_tokens": 5, "completion_tokens": 5, "cost": 0.001}
            return "{}", 10, 0.001, usage

        arguments = [
            *("eval", "--tasks", str(ROOT / "evals/behaviour/tasks.json"), "--repeats", "3"),
            *("--skills-dir", str(ROOT / "skills"), "--max-cost-usd", "10", "--save-outputs"),
            *("--model", "deepseek/deepseek-flash", "--artifact-dir", str(self.root)),
        ]
        with (
            patch("youcisla_swarm.executor.complete", answer),
            patch("youcisla_swarm.config.LOG_DB_PATH", self.db),
            patch("youcisla_swarm.providers.dependency_problems", return_value=[]),
        ):
            result = CliRunner().invoke(cli, arguments)
        self.assertEqual(result.exit_code, 0, result.output)
        path = next(self.root.glob("*.json"))
        artifact = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(artifact["schema_version"], 1)
        tasks = json.loads((ROOT / "evals/behaviour/tasks.json").read_text(encoding="utf-8"))
        self.assertEqual(len(artifact["results"]), len(tasks) * 3)
        self.assertEqual(artifact["missing_data"]["scored_pairs"], len(tasks) * 3)
        self.assertIn("output", artifact["results"][0]["with_skill"])
        self.assertIn("duration_seconds", artifact["results"][0]["no_skill"])
        self.assertEqual(performance_report(self.db)["study_calls_left_out"], len(tasks) * 6)
        page, chart = self.root / "r.md", self.root / "r.svg"
        report = CliRunner().invoke(
            cli, ["measure", "report", str(path), "--out", str(page), "--svg", str(chart)]
        )
        self.assertEqual(report.exit_code, 0, report.output)
        self.assertIn("](r.svg)", page.read_text(encoding="utf-8"))
        ElementTree.fromstring(chart.read_text(encoding="utf-8"))


def pair(task: str, first: str, second: str, skill: str = "greet") -> dict:
    def arm(state):
        return {"state": state, "cost_usd": 0.01, "cost_status": "reported", "tokens_used": 5}

    return {
        "id": task,
        "skill": skill,
        "scored": {first, second} <= {"pass", "fail"},
        "with_skill": arm(first),
        "no_skill": arm(second),
    }


class PlanningTests(unittest.TestCase):
    def test_a_sure_gain_needs_exactly_what_the_sign_test_needs(self):
        needed = studies.sample_size(1.0, 0.0)["tasks"]
        self.assertLess(sign_test_p(needed, 0), 0.05)
        self.assertGreaterEqual(sign_test_p(needed - 1, 0), 0.05)

    def test_smaller_gains_and_more_power_need_more_tasks(self):
        base = studies.sample_size(0.3, 0.05)["tasks"]
        self.assertGreater(studies.sample_size(0.2, 0.05)["tasks"], base)
        self.assertGreater(studies.sample_size(0.3, 0.05, power=0.9)["tasks"], base)
        self.assertIsNone(studies.sample_size(0.02, 0.019)["tasks"])

    def test_impossible_shares_are_refused(self):
        for better, worse in ((0.1, 0.1), (0.8, 0.3), (0.2, -0.1)):
            with self.assertRaises(ValueError):
                studies.sample_size(better, worse)

    def test_a_pilot_is_priced_and_not_taken_at_its_word(self):
        rows = [pair(f"t{n}", "pass", "fail" if n < 4 else "pass") for n in range(8)]
        plan = studies.plan_from({"results": rows, "settings": {"repeats": 2}})
        self.assertGreater(plan["worse"], 0)
        self.assertAlmostEqual(plan["estimated_cost_usd"], plan["tasks"] * 2 * 0.02)
        with self.assertRaises(ValueError):
            studies.plan_from({"results": [pair("t", "pass", "pass")]})

    def test_missing_pairs_give_bounds(self):
        rows = [pair("a", "pass", "fail"), pair("b", "provider_failure", "pass")]
        found = missing_data(rows, 4)
        self.assertEqual(found["difference_bounds"], [-0.5, 1.0])
        self.assertEqual(found["not_run"], 2)
        self.assertEqual(found["missing_by_skill"], {"greet": 1})
        self.assertTrue(found["could_change_sign"])
        self.assertFalse(missing_data(rows[:1], 1)["could_change_sign"])

    def test_judge_agreement(self):
        found = agreement([(True, True)] * 4 + [(False, False)] * 4 + [(True, False)] * 2)
        self.assertEqual((found["agreement"], found["passed_but_disliked"]), (0.8, 2))
        self.assertAlmostEqual(found["kappa"], 0.6154)
        self.assertIsNone(agreement([(True, True)])["kappa"])


class ReportTests(unittest.TestCase):
    def test_an_insufficient_study_shows_no_result_and_no_chart(self):
        artifact = {
            "run_id": "r",
            "status": "insufficient_evidence",
            "reasons": ["cost_cap_reached"],
            "arms": {"with_skill": {"kind": "skill"}},
            "results": [pair("a", "pass", "fail")],
            "statistics": None,
            "missing_data": missing_data([pair("a", "pass", "fail")], 9),
        }
        page = studies.markdown(artifact)
        self.assertIn("**No result.**", page)
        self.assertIn("8 of 9 pairs have no score", page)
        self.assertIsNone(studies.svg(artifact))

    def test_text_from_a_result_file_cannot_break_the_page(self):
        self.assertEqual(studies._cell("a|b\n<c>"), "a\\|b \\<c\\>")


class RealTaskTests(TempCase):
    def test_secrets_and_contacts_are_removed(self):
        token = "ghp_" + "a1B2" * 8
        text = f"mail ana@example.com, key {token}, see https://x.example/a in /home/ana/app"
        safe = studies.redact(text + " or call +33 6 12 34 56 78, password=hunter2")
        for private in ("ana", token, "x.example", "12 34", "hunter2"):
            self.assertNotIn(private, safe)
        self.assertIn("<home>/app", safe)

    def test_only_successful_real_runs_with_a_skill_are_copied_once(self):
        for prompt in ("one", "one", "two"):
            self.log(prompt=prompt)
        self.log(prompt="failed", success=False)
        self.log(prompt="study", request_meta={"origin": "eval"})
        self.log(prompt="plain", skill_id="generic-reasoning")
        tasks, skipped = studies.tasks_from_log(self.db)
        self.assertEqual([task["prompt"] for task in tasks], ["two", "one"])
        self.assertEqual(skipped, 0)
        self.assertTrue(all(task["expect"] is None for task in tasks))

    def test_compare_refuses_tasks_without_a_check(self):
        from youcisla_swarm.optimize import compare

        path = self.root / "tasks.json"
        path.write_text(json.dumps([{"id": "a", "prompt": "p", "skill": "greet"}]), "utf-8")
        with self.assertRaisesRegex(ValueError, "no check"):
            compare(path, None, cfg=stub_config())


class CandidateTests(TempCase):
    def names(self, *parts):
        return {c.name: c for c in candidates.for_skill(SKILL, parts or candidates.PARTS, 9)}

    def test_each_candidate_makes_one_change_and_stays_a_skill(self):
        found = self.names()
        self.assertEqual(
            parse_frontmatter(found["description-when-only"].text)["description"],
            "Use when greeting a customer.",
        )
        self.assertNotIn("Warm and short", found["without-tone"].text)
        self.assertIn("## Rules", found["without-tone"].text)
        self.assertNotIn("Use the name", found["without-rules-rule-2"].text)
        self.assertIn("Say hello", found["without-rules-rule-2"].text)

    def test_safety_text_is_never_left_out(self):
        for candidate in self.names("sections", "rules").values():
            self.assertIn("Never share a password", candidate.text)

    def test_code_is_not_read_as_headings_or_rules(self):
        self.assertFalse([name for name in self.names() if "not-a" in name])
        self.assertIn("without-examples", self.names())

    def test_every_real_skill_gives_candidates_that_load(self):
        out = self.root / "out"
        made = candidates.write_skill_candidates(ROOT / "skills", "api-design", out, limit=2)
        self.assertTrue(made)
        for row in made:
            index = build_index(Path(row["path"]))
            self.assertEqual((index.skills[0].id, index.warnings), ("api-design", []))
        with self.assertRaises(candidates.CandidateError):
            candidates.write_skill_candidates(ROOT / "skills", "api-design", out)
        inside = ROOT / "skills" / "never-written"
        with self.assertRaises(candidates.CandidateError):
            candidates.write_skill_candidates(ROOT / "skills", "api-design", inside)

    def test_a_workflow_keeps_its_order_when_a_step_is_left_out(self):
        steps = [
            {"id": "a", "prompt": "x"},
            {"id": "b", "prompt": "y", "needs": ["a"]},
            {"id": "c", "prompt": "z", "needs": ["b"]},
        ]
        path = self.root / "flow.json"
        path.write_text(json.dumps({"version": 1, "name": "f", "steps": steps}), "utf-8")
        made = candidates.write_workflow_candidates(path, self.root / "out")
        self.assertEqual(len(made), 3)
        changed = json.loads((self.root / "out/without-b.json").read_text("utf-8"))
        self.assertEqual(changed["steps"][1]["needs"], ["a"])

    def test_routing_shows_what_a_worse_description_breaks(self):
        text = (ROOT / "skills/core/api-design/SKILL.md").read_text("utf-8")
        head = "---\nname: api-design\ndescription: 'Use when baking bread.'\n---\n"
        path = self.root / "api-design" / "SKILL.md"
        path.parent.mkdir()
        path.write_text(head + "Bake.\n", "utf-8")
        prompt = "design a REST API with pagination and error contracts"
        rows = [{"id": "p", "prompt": prompt, "right": ["api-design"]}]
        worse = candidates.compare_routes(ROOT / "skills", self.root, rows)
        path.write_text(text, "utf-8")
        same = candidates.compare_routes(ROOT / "skills", self.root, rows)
        self.assertEqual((worse["right_before"], same["broken"]), (1, []))
        self.assertLessEqual(worse["right_after"], 1)


class AdoptionTests(TempCase):
    def setUp(self):
        super().setUp()
        self.skills, self.next = self.root / "now", self.root / "next"
        self.history = self.root / "history"
        self.target = write_skill(self.skills)
        self.source = write_skill(self.next, SKILL.replace("Warm and short.", "Short."))
        self.verdict = self.root / "x.verdict.json"
        self.write_verdict()

    def write_verdict(self, verdict="ACCEPT"):
        hashes = {"candidate": file_sha256(self.source), "current": file_sha256(self.target)}
        data = {"verdict": verdict, "candidate_dir": str(self.next), "skills": {"greet": hashes}}
        self.verdict.write_text(json.dumps(data), "utf-8")

    def adopt(self):
        return adoption.adopt("greet", self.verdict, self.skills, self.history)

    def test_adopt_then_restore_gives_back_every_byte(self):
        before = self.target.read_bytes()
        self.adopt()
        self.assertEqual(self.target.read_bytes(), self.source.read_bytes())
        adoption.restore("greet", self.skills, self.history)
        self.assertEqual(self.target.read_bytes(), before)
        adoption.restore("greet", self.skills, self.history, file_sha256(self.source)[:8])
        self.assertEqual(self.target.read_bytes(), self.source.read_bytes())
        actions = [entry["action"] for entry in adoption.log(self.history)]
        self.assertEqual(actions, ["adopt", "restore", "restore"])

    def test_anything_but_the_tested_texts_is_refused(self):
        before = self.target.read_bytes()
        for verdict in ("REJECT", "INCONCLUSIVE"):
            self.write_verdict(verdict)
            with self.assertRaisesRegex(adoption.AdoptionError, verdict):
                self.adopt()
        self.write_verdict()
        self.source.write_text(SKILL + "more", "utf-8")
        with self.assertRaisesRegex(adoption.AdoptionError, "candidate changed"):
            self.adopt()
        self.assertEqual(self.target.read_bytes(), before)
        self.write_verdict()
        self.target.write_text(SKILL + "edited", "utf-8")
        with self.assertRaisesRegex(adoption.AdoptionError, "current skill changed"):
            self.adopt()
        self.assertFalse(self.history.exists())

    def test_nothing_stored_means_nothing_to_restore(self):
        with self.assertRaises(adoption.AdoptionError):
            adoption.restore("greet", self.skills, self.history)

    def test_rejected_verdicts_stay_in_the_history(self):
        self.write_verdict("REJECT")
        (self.root / "bad.verdict.json").write_text("[]", "utf-8")
        found = [row["verdict"] for row in adoption.verdicts(self.root)]
        self.assertEqual(found, ["UNREADABLE", "REJECT"])


class OptimizeCommandTests(TempCase):
    def run_cli(self, *arguments, code=0):
        result = CliRunner().invoke(cli, ["--config", str(self.root / "config.toml"), *arguments])
        self.assertEqual(result.exit_code, code, result.output)
        return result.output

    def test_propose_check_adopt_and_restore(self):
        target = write_skill(self.root / "skills")
        original = target.read_text("utf-8")
        skills, index = (self.root / "skills").as_posix(), (self.root / "index.json").as_posix()
        (self.root / "config.toml").write_text(
            f'[core]\nskills_dir = "{skills}"\nindex_path = "{index}"\n', "utf-8"
        )
        out = self.root / "drafts"
        shown = self.run_cli("optimize", "propose", "greet", "--out", str(out))
        self.assertIn("description-when-only", shown)
        candidate = out / "description-when-only"
        prompts = self.root / "p.jsonl"
        prompts.write_text(
            json.dumps({"id": "a", "prompt": "greeting a customer", "acceptable": ["greet"]}),
            "utf-8",
        )
        routes = self.run_cli("optimize", "routes", str(candidate), "--prompts", str(prompts))
        self.assertIn("Right for 1 of 1 prompts before, 1 after", routes)
        tested = {
            "candidate": file_sha256(candidate / "greet" / "SKILL.md"),
            "current": file_sha256(target),
        }
        verdict = self.root / "x.verdict.json"
        data = {
            "verdict": "ACCEPT",
            "candidate_dir": str(candidate),
            "skills": {"greet": tested},
        }
        verdict.write_text(json.dumps(data), "utf-8")
        with patch("youcisla_swarm.paths.config_dir", return_value=self.root / "home"):
            self.run_cli("optimize", "adopt", "greet", str(verdict), "--yes")
            self.assertNotIn("tone and length", (self.root / "index.json").read_text("utf-8"))
            history = self.run_cli("optimize", "history", "--artifact-dir", str(self.root))
            self.assertIn("ACCEPT", history)
            self.run_cli("optimize", "restore", "greet")
        self.assertEqual(target.read_text("utf-8"), original)
        self.assertIn("tone and length", (self.root / "index.json").read_text("utf-8"))

    def test_tasks_are_never_written_over_a_file(self):
        self.log()
        out = self.root / "tasks.json"
        with patch("youcisla_swarm.config.LOG_DB_PATH", self.db):
            self.run_cli("optimize", "tasks", "--out", str(out))
            self.assertEqual(json.loads(out.read_text("utf-8"))[0]["skill"], "greet")
            self.assertNotEqual(
                CliRunner().invoke(cli, ["optimize", "tasks", "--out", str(out)]).exit_code, 0
            )

    def test_sample_size_needs_one_source(self):
        self.assertIn("tasks, if 30%", self.run_cli("measure", "sample-size", "--better", "0.3"))
        self.assertNotEqual(CliRunner().invoke(cli, ["measure", "sample-size"]).exit_code, 0)


class EvalRecordTests(TempCase):
    def test_a_stopped_run_counts_the_pairs_it_never_started(self):
        write_skill(self.root / "skills")
        tasks = [
            {"id": f"t{n}", "prompt": "p", "skill": "greet", "expect": "contains:ok"}
            for n in range(4)
        ]
        path = self.root / "tasks.json"
        path.write_text(json.dumps(tasks), "utf-8")

        def answer(messages, **kwargs):
            return "ok", 2, 1.0, {"prompt_tokens": 1, "completion_tokens": 1, "cost": 1.0}

        with patch("youcisla_swarm.executor.complete", answer):
            result = run_eval(
                path,
                cfg=stub_config(),
                skills_dir=self.root / "skills",
                write_artifact=False,
                max_cost_usd=4.5,
            )
        self.assertEqual(result["missing_data"]["not_run"], 2)
        self.assertEqual(result["missing_data"]["difference_bounds"], [-0.5, 0.5])


class BenchmarkTests(TempCase):
    def test_decoys_never_replace_a_real_skill(self):
        route = load_script("swarm-route-eval")
        index = build_index(ROOT / "skills")
        larger = route.with_decoys(index, 200)
        ids = [skill.id for skill in larger.skills]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids[: len(index.skills)], [skill.id for skill in index.skills])

    def test_everyday_counts_add_up(self):
        route = load_script("swarm-route-eval")
        rows = route.load_everyday()
        found = route.everyday_report(rows, build_index(ROOT / "skills"), route.PlannerConfig())
        self.assertEqual(found["right"] + found["wrong"] + found["missed"], found["needed"])
        self.assertEqual(found["silent"] + found["unneeded"], found["not_needed"])
        self.assertEqual(found["needed"] + found["not_needed"], len(rows))

    def test_recovery_and_delegation_run_without_a_model(self):
        bench = load_script("bench")
        index_path = bench._temp_index(self.root)
        self.assertEqual(bench.bench_recovery(index_path, 1)["samples"], 1)
        self.assertEqual(bench.bench_delegation(index_path, 1, steps=2)["steps"], 2)

    def test_the_baseline_compares_only_what_is_comparable(self):
        baseline = load_script("baseline")
        old = {
            "record_version": 1,
            "tokens": {"skills": 41},
            "tests": None,
            "test_sets": {"a": "1"},
            "routing": {"right": 1},
            "environment": {"platform": "linux"},
            "speed": {"plan": {"p50_ms": 1.0}},
        }
        new = {**old, "tokens": {"skills": 42}, "test_sets": {"a": "2"}, "routing": {"right": 2}}
        changes, notes = baseline.differences(old, new)
        self.assertEqual(changes, [{"name": "tokens.skills", "before": 41, "after": 42}])
        self.assertEqual(len(notes), 2)

    def test_notes_are_found_for_the_questions_that_need_them(self):
        data = json.loads((ROOT / "evals/memory/notes.json").read_text("utf-8"))
        ids = []
        for text in data["notes"]:
            note = memory.add(self.db, "p", text, source="test")
            ids.append(memory.approve(self.db, note["id"])["id"])
        first = silent = 0
        for question in data["questions"]:
            found = memory.relevant(
                self.db, "p", question["ask"], max_tokens=400, min_confidence=0.0
            )
            right = [ids[number] for number in question["right"]]
            first += bool(right) and bool(found) and found[0]["id"] in right
            silent += not right and not found
        # Raise after an improvement. There are 14 questions with a note and 4 without.
        self.assertGreaterEqual(first, 12)
        self.assertGreaterEqual(silent, 3)


if __name__ == "__main__":
    unittest.main()
