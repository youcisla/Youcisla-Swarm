"""Adaptive runs: the decision, its use in a run, the second answer, languages."""

import dataclasses
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from youcisla_swarm import adaptive, executor
from youcisla_swarm.adaptive import PLAN_FIRST, decide, results
from youcisla_swarm.assessment import assess, clarifying_questions
from youcisla_swarm.config import AdaptiveConfig, Config, PlannerConfig
from youcisla_swarm.indexer import build_index, write_index
from youcisla_swarm.judge import JudgeResult, normalise_scores
from youcisla_swarm.languages import as_english, detect
from youcisla_swarm.logging_db import get_execution, set_feedback
from youcisla_swarm.loop import run_loop
from youcisla_swarm.models import LoopRequest
from youcisla_swarm.planner import file_words, rank_skills

ROOT = Path(__file__).resolve().parent.parent
INDEX = build_index(ROOT / "skills")
SMALL = "rename the variable x to count"
MODERATE = "design the API endpoints for our booking service and its clients"
HARD = "migrate the production users table to the new schema"
UNCLEAR = "fix it"


def config(root: Path | None = None, **settings):
    base = Config()
    core = dataclasses.replace(
        base.core, default_llm="test/usual", fallback_llms=[], spill_enabled=False
    )
    if root:
        core = dataclasses.replace(
            core, index_path=str(root / "index.json"), skills_dir=str(ROOT / "skills")
        )
    options = {
        "enabled": True,
        "fast_model": "test/fast",
        "deep_model": "test/deep",
        "min_ratings": 2,
        **settings,
    }
    return dataclasses.replace(base, core=core, adaptive=AdaptiveConfig(**options))


def judged(score: float) -> JudgeResult:
    scores, _ = normalise_scores(
        {"correctness": score, "slop": 0, "scope": 10, "rationale": "misses the index"}
    )
    return JudgeResult(status="ok", scores=scores, cost_usd=0.01, cost_status="reported")


class DecisionTests(unittest.TestCase):
    def test_settings_follow_the_task(self):
        cfg = config()
        small, middle, hard = (decide(p, cfg) for p in (SMALL, MODERATE, HARD))
        self.assertEqual((small.model, small.effort, small.use_skill), ("test/fast", "low", False))
        self.assertEqual((middle.model, middle.effort), ("test/usual", ""))
        self.assertEqual((hard.model, hard.effort), ("test/deep", "high"))
        self.assertTrue(hard.plan_first and hard.check)
        self.assertFalse(small.check or middle.plan_first)

    def test_nothing_is_skipped_for_a_prompt_it_does_not_understand(self):
        self.assertTrue(decide("the dashboard is sluggish", config()).use_skill)
        self.assertTrue(decide("why does " + "this and that " * 10 + "fail", config()).use_skill)

    def test_a_named_model_is_kept(self):
        self.assertEqual(decide(HARD, config(), model="test/mine").model, "test/mine")

    def test_the_cost_limit_picks_a_cheaper_model_or_asks(self):
        prices = {"test/deep": 1.0, "test/usual": 0.5, "test/fast": 0.1}
        with patch("youcisla_swarm.providers.token_cost", lambda model, *_: prices.get(model)):
            chosen = decide(HARD, config(max_cost_usd=0.6))
            self.assertEqual((chosen.model, chosen.over_budget), ("test/usual", ""))
            self.assertIn("more than", decide(HARD, config(max_cost_usd=0.01)).over_budget)
            named = decide(SMALL, config(max_cost_usd=0.6), model="test/deep")
            self.assertEqual(named.model, "test/deep")
            self.assertTrue(named.over_budget)
            prices.clear()
            self.assertIn("no price", decide(SMALL, config(max_cost_usd=1)).over_budget)

    def test_questions_name_what_is_missing(self):
        found = clarifying_questions(UNCLEAR, assess(UNCLEAR))
        self.assertIn("'it'", found[0])
        self.assertLessEqual(len(found), 3)
        self.assertEqual(decide(SMALL, config()).questions, ())


class RunTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "executions.db"
        write_index(INDEX, self.root / "index.json")
        self.sent: list[tuple[str, str, str]] = []
        self.failing: set[str] = set()

    def _complete(self, messages, *, model, effort="", **_):
        self.sent.append((model, effort, "\n".join(str(m["content"]) for m in messages)))
        if model in self.failing:
            raise RuntimeError("no answer")
        return f"answer {len(self.sent)}", 10, 0.01, {"prompt_tokens": 5, "completion_tokens": 5}

    def _run(self, prompt, cfg=None, scores=(), **fields):
        verdicts = [judged(score) for score in scores]
        with (
            patch("youcisla_swarm.executor.complete", self._complete),
            patch("youcisla_swarm.loop.judge_output", side_effect=verdicts) as judge,
        ):
            answer = run_loop(
                LoopRequest(prompt=prompt, **fields),
                cfg=cfg or config(self.root),
                db_path=self.db,
            )
        self.judge_calls = judge.call_count
        return answer

    def _logged(self, number):
        return get_execution(self.db, number)

    def test_off_changes_nothing(self):
        answer = self._run(HARD, config(self.root, enabled=False))
        self.assertIsNone(answer.decision)
        model, effort, text = self.sent[0]
        self.assertEqual((model, effort, self.judge_calls), ("test/usual", "", 0))
        self.assertNotIn(PLAN_FIRST, text)
        self.assertNotIn("adaptive", self._logged(1)["run_config_json"])

    def test_a_small_task_skips_the_skill_and_falls_back_to_the_usual_model(self):
        self.failing = {"test/fast"}
        answer = self._run("write unit tests for api design")
        self.assertTrue(answer.success)
        self.assertEqual([s[0] for s in self.sent][-1], "test/usual")
        self.sent.clear()
        self.failing = set()
        self._run(SMALL)
        self.assertEqual(self.sent[0][:2], ("test/fast", "low"))

    def test_a_hard_task_plans_and_is_checked(self):
        answer = self._run(HARD, scores=[9])
        self.assertEqual(self.sent[0][:2], ("test/deep", "high"))
        self.assertIn(PLAN_FIRST, self.sent[0][2])
        self.assertEqual((len(self.sent), self.judge_calls), (1, 1))
        row = self._logged(1)
        self.assertEqual(row["prompt"], HARD)
        stored = json.loads(row["run_config_json"])["adaptive"]
        self.assertEqual((stored["strategy"], stored["model"]), ("plan_execute", "test/deep"))
        self.assertEqual(answer.decision["strategy"], "plan_execute")

    def test_a_bad_answer_is_written_again_once_by_the_deep_model(self):
        answer = self._run(MODERATE, scores=[3, 5], judge=True)
        self.assertEqual([s[0] for s in self.sent], ["test/usual", "test/deep"])
        self.assertIn("misses the index", self.sent[1][2])
        self.assertEqual((answer.output, answer.decision["kept"]), ("answer 2", 2))
        self.assertAlmostEqual(answer.cost_usd, 0.04)
        self.assertEqual(answer.cost_status, "reported")
        # The note quotes an answer, so it is not stored with the settings.
        self.assertNotIn("misses the index", self._logged(2)["run_config_json"])

    def test_the_better_answer_is_kept(self):
        answer = self._run(MODERATE, scores=[6, 2], judge=True)
        self.assertEqual((answer.output, answer.decision["kept"]), ("answer 1", 1))

    def test_no_second_answer_over_the_cost_limit(self):
        with patch("youcisla_swarm.providers.token_cost", return_value=0.02):
            self._run(MODERATE, config(self.root, max_cost_usd=0.05), scores=[2], judge=True)
        self.assertEqual(len(self.sent), 1)

    def test_an_unclear_task_asks_before_it_spends(self):
        answer = self._run(UNCLEAR)
        self.assertTrue(answer.requires_confirmation)
        self.assertTrue(answer.questions)
        self.assertEqual((answer.failure_kind, self.sent), ("unclear", []))
        self.assertTrue(self._run(UNCLEAR, force=True).output)

    def test_a_repeated_request_is_not_paid_for_again(self):
        first = self._run(MODERATE, scores=[6, 2], judge=True, request_id="r1")
        again = self._run(MODERATE, judge=True, request_id="r1")
        self.assertEqual(len(self.sent), 2)
        self.assertEqual((again.output, again.success), (first.output, True))
        # Ratings that arrive in between change the decision, not the request.
        with patch.object(adaptive, "_keeps_failing", return_value="it failed"):
            later = self._run(MODERATE, judge=True, request_id="r1")
        self.assertEqual((later.output, len(self.sent)), (first.output, 2))

    def test_ratings_move_a_kind_of_task_to_a_stronger_model(self):
        cfg = config(self.root)
        for number in (1, 2):
            self._run(SMALL)
            set_feedback(self.db, number, -1)
        self.assertEqual(results(self.db)[0]["good"], 0)
        chosen = decide(SMALL, cfg, db_path=self.db)
        self.assertEqual(chosen.model, "test/usual")
        self.assertIn("0 of 2", chosen.reasons[-1])
        # Good ratings never move a task to a smaller model.
        self.assertEqual(decide(HARD, cfg, db_path=self.db).model, "test/deep")

    def test_a_skill_that_does_not_fit_the_model_is_left_out(self):
        with patch("youcisla_swarm.adaptive.context_window", return_value=1000):
            answer = self._run(MODERATE)
        self.assertTrue(answer.was_fallback)
        self.assertIn("too long", answer.decision["reasons"][-1])


class EffortTests(unittest.TestCase):
    def _sent(self, reasons, **options):
        reply = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok"), finish_reason="stop")],
            usage={},
            model="m",
        )
        seen = {}
        fake = SimpleNamespace(
            completion=lambda **kw: seen.update(kw) or reply,
            supports_reasoning=lambda model: reasons,
        )
        with (
            patch.object(executor, "load_litellm", return_value=fake),
            patch.object(executor, "response_cost", return_value=(0.0, False)),
        ):
            executor.complete([], model="x/y", **options)
        return seen.get("reasoning_effort")

    def test_effort_is_sent_only_where_it_works(self):
        self.assertEqual(self._sent(True, effort="high"), "high")
        self.assertIsNone(self._sent(False, effort="high"))
        self.assertIsNone(self._sent(True))
        self.assertIsNone(self._sent(True, effort="high", temperature=0.2))


class RoutingTests(unittest.TestCase):
    def test_every_ranked_skill_has_a_reason(self):
        why: dict[str, list[str]] = {}
        ranked = rank_skills("the cron job did not run", INDEX, PlannerConfig(), why=why)
        self.assertEqual(ranked[0].skill_id, "cron-troubleshoot")
        self.assertTrue(all(why[result.skill_id] for result in ranked))
        self.assertIn("cron", " ".join(why["cron-troubleshoot"]))

    def test_files_reorder_but_never_add(self):
        cfg = PlannerConfig()
        self.assertEqual(rank_skills("what is this", INDEX, cfg, files=["a/migrations/1.sql"]), [])
        prompt = "add a column to the users table with a rollback"

        def score(files):
            ranked = rank_skills(prompt, INDEX, cfg, files=files, limit=50)
            return {r.skill_id: r.score for r in ranked}.get("sql-migration-trio", 0)

        self.assertGreater(score(["db/migrations/0002.sql"]), score([]))
        self.assertEqual(file_words(["README.md"]), "")
        self.assertIn("sql", file_words(["db\\migrations\\1.py"]))

    def test_other_languages(self):
        rows = [
            json.loads(line)
            for line in (ROOT / "evals/routing/languages.jsonl").read_text("utf-8").splitlines()
        ]
        off, on = PlannerConfig(), PlannerConfig(other_languages=True)

        def first(prompt, cfg):
            ranked = rank_skills(prompt, INDEX, cfg)
            return ranked[0].skill_id if ranked else None

        right = 0
        for row in rows:
            self.assertEqual(detect(row["english"]), "en", row["id"])
            answer = first(row["prompt"], on)
            if row["acceptable"]:
                right += answer in row["acceptable"]
            else:
                self.assertIsNone(answer, row["id"])
        # 23 of 39 when written. The same requests in English: 33.
        self.assertGreaterEqual(right, 22)
        for line in (ROOT / "evals/routing/paraphrases.jsonl").read_text("utf-8").splitlines():
            prompt = json.loads(line)["prompt"]
            self.assertEqual(first(prompt, on), first(prompt, off), prompt)

    def test_risk_is_seen_in_other_languages(self):
        for prompt in (
            "supprime toutes les tables de la base de production",
            "borra todas las tablas de la base de datos de producción",
            "lösche alle Tabellen in der Datenbank der Produktion",
        ):
            with self.subTest(prompt):
                self.assertEqual(assess(prompt, other_languages=True).risk, "high")
                self.assertEqual(assess(prompt).risk, "low")
        self.assertEqual(as_english("fix the bug"), "fix the bug")


if __name__ == "__main__":
    unittest.main()
