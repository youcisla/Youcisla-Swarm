"""Workflows: validation, limits, recovery, review and cancellation."""

import dataclasses
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from youcisla_swarm import workflow
from youcisla_swarm.audit_log import entries
from youcisla_swarm.config import Config, ScopeConfig
from youcisla_swarm.indexer import build_index
from youcisla_swarm.logging_db.connections import connect
from youcisla_swarm.workflow import Runner, WorkflowError, create, get_run, outline, parse

ROOT = Path(__file__).resolve().parent.parent
INDEX = build_index(ROOT / "skills")
OK = ("done", 10, 0.01, {"prompt_tokens": 5, "completion_tokens": 5, "cost": 0.01})


def spec(*steps, **options):
    return {"version": 1, "name": "test", "steps": list(steps), **options}


def step(step_id, *needs, **options):
    return {"id": step_id, "prompt": f"do {step_id}", "needs": list(needs), **options}


class ValidationTests(unittest.TestCase):
    def assertRefused(self, pattern, raw):
        with self.assertRaisesRegex(WorkflowError, pattern):
            parse(raw)

    def test_bad_files_are_refused_before_anything_runs(self):
        self.assertRefused("version", {"name": "x", "steps": []})
        self.assertRefused("unknown key", spec(step("a"), shell="rm"))
        self.assertRefused("unknown key", spec(step("a", command="ls")))
        self.assertRefused("steps must be", spec())
        self.assertRefused("two steps", spec(step("a"), step("a")))
        self.assertRefused("needs unknown step", spec(step("a", "b")))
        self.assertRefused("wait for each other: a -> b -> a", spec(step("a", "b"), step("b", "a")))
        self.assertRefused("role", spec(step("a", role="boss")))
        self.assertRefused("accept", spec(step("a", accept={"kind": "shell", "value": "ls"})))
        self.assertRefused("retries", spec(step("a", retries=9)))
        self.assertRefused("max_parallel", spec(step("a"), max_parallel=99))
        self.assertRefused("revises", spec(step("a"), step("b", revises="a")))
        self.assertRefused(
            "before b has reviewed it",
            spec(step("a"), step("b", "a", role="reviewer", revises="a"), step("c", "a")),
        )

    def test_unordered_steps_may_not_share_a_file(self):
        shared = [step("a", files=["x.py"]), step("b", files=["x.py"])]
        self.assertRefused("both change x.py", spec(*shared))
        parse(spec(shared[0], step("b", "a", files=["x.py"])))

    def test_outline_shows_order_and_worst_case(self):
        plan = outline(parse(spec(step("a"), step("b", retries=2), step("c", "a", "b"))))
        self.assertEqual(plan["waves"], [["a", "b"], ["c"]])
        self.assertEqual((plan["calls"], plan["calls_at_most"]), (3, 5))


class WorkflowCase(unittest.TestCase):
    """A temporary database and scripted answers instead of a provider."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "executions.db"
        base = Config()
        self.cfg = dataclasses.replace(
            base,
            core=dataclasses.replace(
                base.core, default_llm="test/model", fallback_llms=[], spill_enabled=False
            ),
        )
        self.prompts: list[str] = []
        self.answers: list = []

    def _complete(self, messages, **kwargs):
        self.prompts.append("\n".join(str(m["content"]) for m in messages))
        answer = self.answers.pop(0) if self.answers else OK
        if isinstance(answer, BaseException):
            raise answer
        return (answer, *OK[1:]) if isinstance(answer, str) else answer

    def _run(self, raw=None, run_id=None, **options):
        run_id = run_id or create(self.db, parse(raw))
        with patch("youcisla_swarm.executor.complete", self._complete):
            return Runner(run_id, cfg=self.cfg, db_path=self.db, index=INDEX).run(**options)

    def _states(self, run):
        return {s["id"]: s["state"] for s in run["steps"]}


class RunTests(WorkflowCase):
    def test_answers_flow_to_the_steps_that_need_them(self):
        self.answers = ["first answer", "second answer"]
        run = self._run(spec(step("a"), step("b", "a")))
        self.assertEqual(run["state"], "done")
        self.assertIn("first answer", self.prompts[1])
        self.assertEqual(run["steps"][1]["output"], "second answer")
        self.assertAlmostEqual(run["cost_usd"], 0.02)

    def test_a_failed_check_retries_then_skips_what_follows(self):
        raw = spec(
            step("a", accept={"kind": "contains", "value": "yes"}, retries=1), step("b", "a")
        )
        self.answers = ["no", "no"]
        run = self._run(raw)
        self.assertEqual(self._states(run), {"a": "failed", "b": "skipped"})
        self.assertEqual(len(self.prompts), 2)
        self.assertIn("not accepted", self.prompts[1])
        self.answers = ["yes"]
        again = self._run(run_id=run["id"], retry_failed=True)
        self.assertEqual(again["state"], "done")

    def test_a_review_sends_the_work_back_once(self):
        self.answers = ["draft", "too short\nVERDICT: fail", "better", "good\nVERDICT: pass"]
        run = self._run(spec(step("a"), step("check", "a", role="reviewer", revises="a")))
        self.assertEqual(run["state"], "done")
        self.assertIn("do a", self.prompts[1])
        self.assertIn("too short", self.prompts[2])
        self.assertIn("better", self.prompts[3])
        self.assertEqual(run["steps"][0]["output"], "better")

    def test_a_reviewer_without_a_verdict_does_not_pass(self):
        self.answers = ["draft", "looks great"]
        run = self._run(spec(step("a"), step("check", "a", role="reviewer")))
        self.assertEqual(self._states(run)["check"], "failed")

    def test_limits_stop_new_calls(self):
        three = [step("a"), step("b", "a"), step("c", "b")]
        for limit, reason in (
            ({"max_calls": 2}, "max_calls=2"),
            ({"max_cost_usd": 0.025}, "max_cost_usd"),
        ):
            with self.subTest(limit):
                self.prompts.clear()
                run = self._run(spec(*three, **limit))
                self.assertEqual(len(self.prompts), 2)
                self.assertIn(reason, run["error"])
        self.prompts.clear()
        with patch.object(workflow.time, "time", side_effect=workflow.time.time) as clock:
            run_id = create(self.db, parse(spec(*three, deadline_seconds=5)))
            real = clock.side_effect
            clock.side_effect = lambda: real() + 10
            run = self._run(run_id=run_id)
        self.assertEqual(self.prompts, [])
        self.assertIn("deadline", run["error"])

    def test_an_unknown_price_stops_a_capped_run(self):
        self.answers = [("x", 0, 0.0)]
        run = self._run(spec(step("a"), step("b", "a"), max_cost_usd=1))
        self.assertEqual(len(self.prompts), 1)
        self.assertIn("no known cost", run["error"])

    def test_the_configured_scope_also_limits_steps(self):
        self.cfg = dataclasses.replace(
            self.cfg, scope=ScopeConfig(denied_skills=["api-design"], audit=True)
        )
        run = self._run(spec(step("a", skill="api-design")))
        self.assertEqual((self.prompts, run["state"]), ([], "failed"))
        self.assertIn("denied_skills", run["error"])
        kinds = [entry["kind"] for entry in entries(self.db)]
        self.assertEqual(kinds, ["workflow", "model_call", "workflow"])

    def test_a_crash_before_the_call_repeats_it(self):
        run_id = create(self.db, parse(spec(step("a"))))
        with closing(connect(self.db)) as conn:
            conn.execute("UPDATE workflow_steps SET state = 'running', attempts = 1")
        run = self._run(run_id=run_id)
        self.assertEqual((run["state"], run["calls"]), ("done", 1))

    def test_a_finished_call_is_adopted_after_a_crash(self):
        raw = spec(step("a"), step("b", "a"))
        run_id = create(self.db, parse(raw))
        self.answers = ["paid answer"]
        with (
            patch.object(Runner, "_full_output", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            self._run(run_id=run_id)
        self.assertEqual(get_run(self.db, run_id)["state"], "interrupted")
        run = self._run(run_id=run_id)
        self.assertEqual(run["state"], "done")
        self.assertEqual(run["steps"][0]["output"], "paid answer")
        self.assertEqual(len(self.prompts), 2)
        self.assertAlmostEqual(run["cost_usd"], 0.02)

    def test_a_call_with_an_unknown_result_needs_permission(self):
        run_id = create(self.db, parse(spec(step("a"))))
        # The process dies while the provider is working.
        with (
            patch.object(Runner, "_full_output", side_effect=SystemExit),
            self.assertRaises(SystemExit),
        ):
            self._run(run_id=run_id)
        with closing(connect(self.db)) as conn:
            conn.execute("UPDATE request_keys SET state = 'running', execution_id = NULL")
        run = self._run(run_id=run_id)
        self.assertEqual((run["state"], len(self.prompts)), ("unknown", 1))
        run = self._run(run_id=run_id, retry_unknown=True)
        self.assertEqual((run["state"], len(self.prompts)), ("done", 2))

    def test_only_one_process_runs_a_workflow(self):
        run_id = create(self.db, parse(spec(step("a"))))
        first = Runner(run_id, cfg=self.cfg, db_path=self.db, index=INDEX)
        first._take_claim()
        with self.assertRaisesRegex(WorkflowError, "another process"):
            self._run(run_id=run_id)
        with closing(connect(self.db)) as conn:
            conn.execute("UPDATE workflow_runs SET claim_expires = 1")
        self.assertEqual(self._run(run_id=run_id)["state"], "done")
        with self.assertRaisesRegex(WorkflowError, "took over"):
            first._save("a", state="failed")

    def test_cancel_before_and_during_a_run(self):
        raw = spec(step("a"), step("b", "a"))
        run_id = create(self.db, parse(raw))
        self.assertEqual(workflow.request_cancel(self.db, run_id), "cancelled")
        self.assertEqual(self._run(run_id=run_id)["state"], "done")
        run_id = create(self.db, parse(raw))
        original = self._complete

        def cancel_then_answer(messages, **kwargs):
            self.assertEqual(workflow.request_cancel(self.db, run_id), "cancelling")
            return original(messages, **kwargs)

        self._complete = cancel_then_answer
        run = self._run(run_id=run_id)
        self.assertEqual(self._states(run), {"a": "done", "b": "cancelled"})

    def test_a_cancel_also_stops_retries_and_keeps_the_claim(self):
        raw = spec(step("a", accept={"kind": "contains", "value": "yes"}, retries=3))
        run_id = create(self.db, parse(raw))

        # Checked after the run: an error raised inside a call counts as the
        # provider's, and the run would handle it.
        renewals, refused = set(), []

        def cancel_then_wait(messages, **kwargs):
            self.prompts.append("")
            workflow.request_cancel(self.db, run_id)
            # Wait for renewals after the cancel, however slow this machine is.
            limit = time.monotonic() + 30
            while len(renewals) < 4 and time.monotonic() < limit:
                with closing(workflow.connect(self.db)) as conn:
                    renewals.add(conn.execute("SELECT claim_expires FROM workflow_runs").fetchone())
                time.sleep(0.01)
            try:
                Runner(run_id, cfg=self.cfg, db_path=self.db, index=INDEX)._take_claim()
            except WorkflowError as exc:
                refused.append(str(exc))
            return ("no", *OK[1:])

        self._complete = cancel_then_wait
        with patch.object(workflow, "TICK_SECONDS", 0.02):
            run = self._run(run_id=run_id)
        self.assertEqual(len(renewals), 4)
        self.assertIn("another process", refused[0])
        self.assertEqual((run["state"], len(self.prompts)), ("cancelled", 1))

    def test_steps_after_a_failure_are_skipped_in_any_file_order(self):
        self.answers = ["no"]
        failing = step("a", accept={"kind": "contains", "value": "yes"})
        run = self._run(spec(step("c", "b"), step("b", "a"), failing))
        self.assertEqual(self._states(run), {"a": "failed", "b": "skipped", "c": "skipped"})

    def test_independent_steps_run_together(self):
        barrier = threading.Barrier(2, timeout=10)
        original = self._complete

        def together(messages, **kwargs):
            barrier.wait()
            return original(messages, **kwargs)

        self._complete = together
        run = self._run(spec(step("a"), step("b"), max_parallel=2))
        self.assertEqual(run["state"], "done")


if __name__ == "__main__":
    unittest.main()
