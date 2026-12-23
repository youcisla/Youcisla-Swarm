"""Workflow conditions, limits per step, escalation, reuse and drafts."""

import dataclasses
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_workflow import INDEX, WorkflowCase, spec, step

from youcisla_swarm import templates, workflow
from youcisla_swarm.config import AdaptiveConfig, Config
from youcisla_swarm.workflow import (
    WorkflowError,
    changes,
    create,
    next_step,
    outline,
    parse,
)

YES = {"kind": "contains", "value": "yes"}
NO = {"kind": "not", "value": YES}


def when(source, check=YES):
    return {"step": source, "check": check}


class NewKeysTests(unittest.TestCase):
    def assertRefused(self, pattern, raw):
        with self.assertRaisesRegex(WorkflowError, pattern):
            parse(raw)

    def test_bad_values_are_refused(self):
        self.assertRefused("in its needs", spec(step("a"), step("b", when=when("a"))))
        self.assertRefused("step and check", spec(step("a"), step("b", "a", when={"step": "a"})))
        bad = {"step": "a", "check": {"kind": "regex", "value": "("}}
        self.assertRefused("invalid regex", spec(step("a"), step("b", "a", when=bad)))
        self.assertRefused("effort", spec(step("a", effort="huge")))
        self.assertRefused("escalate needs retries", spec(step("a", escalate="x/y")))
        self.assertRefused("step a: deadline_seconds", spec(step("a", deadline_seconds=-1)))

    def test_outline_names_conditional_steps(self):
        plan = outline(parse(spec(step("a"), step("b", "a", when=when("a")))))
        self.assertEqual(plan["only_when_needed"], ["b"])


class AdaptiveWorkflowTests(WorkflowCase):
    def _complete(self, messages, **kwargs):
        self.calls.append(kwargs)
        return super()._complete(messages, **kwargs)

    def setUp(self):
        super().setUp()
        self.calls: list[dict] = []

    def test_a_condition_picks_one_of_two_branches(self):
        # `join` is listed first, so it has to wait for a step settled later.
        raw = spec(
            step("join", "left", "right"),
            step("left", "ask", when=when("ask")),
            step("right", "ask", when=when("ask", NO)),
            step("after", "right"),
            step("ask"),
        )
        self.answers = ["yes", "left answer", "joined"]
        run = self._run(raw)
        self.assertEqual(run["state"], "done")
        self.assertEqual(
            self._states(run),
            {
                "ask": "done",
                "left": "done",
                "right": "not_needed",
                "after": "not_needed",
                "join": "done",
            },
        )
        self.assertIn("left answer", self.prompts[2])
        self.assertNotIn("Answer from right", self.prompts[2])
        self.assertEqual(run["calls"], 3)

    def test_the_last_try_uses_the_stronger_model(self):
        self.answers = ["no", "no", "yes"]
        run = self._run(spec(step("a", accept=YES, retries=2, escalate="big/one", effort="low")))
        self.assertEqual(run["state"], "done")
        self.assertEqual([c["model"] for c in self.calls], ["test/model", "test/model", "big/one"])
        self.assertEqual(self.calls[0]["effort"], "low")

    def test_a_revision_uses_the_stronger_model(self):
        self.answers = ["draft", "VERDICT: fail", "better", "VERDICT: pass"]
        raw = spec(step("a", escalate="big/one"), step("check", "a", role="reviewer", revises="a"))
        self.assertEqual(self._run(raw)["state"], "done")
        self.assertEqual(self.calls[2]["model"], "big/one")

    def test_a_step_has_its_own_cost_limit(self):
        self.answers = ["no", "no", "no"]
        raw = spec(step("a", accept=YES, retries=3, max_cost_usd=0.02), step("b"))
        run = self._run(raw)
        self.assertEqual(self._states(run), {"a": "failed", "b": "done"})
        self.assertEqual(run["steps"][0]["attempts"], 2)
        self.assertIn("max_cost_usd=0.02", run["steps"][0]["error"])
        self.assertIn("limit", next_step(run))

    def test_a_step_deadline_counts_from_its_first_call(self):
        real, late = workflow.time.time, [0.0]
        original = self._complete

        def slow(messages, **kwargs):
            late[0] += 20
            return original(messages, **kwargs)

        self._complete = slow
        self.answers = ["no", "no"]
        raw = spec(step("a", accept=YES, retries=3, deadline_seconds=30), step("b"))
        with patch.object(workflow.time, "time", lambda: real() + late[0]):
            run = self._run(raw)
        self.assertEqual(run["steps"][0]["attempts"], 2)
        self.assertIn("deadline", run["steps"][0]["error"])
        self.assertEqual(self._states(run)["b"], "done")
        self.assertLessEqual(self.calls[0]["timeout_seconds"], 30)
        self.assertEqual(self.calls[0]["retries"], 0)

    def test_answers_that_are_still_valid_are_reused(self):
        raw = spec(step("a"), step("b", "a"), step("c"), step("old"))
        self.answers = ["one", "two", "three", "four"]
        first = self._run(raw)
        edited = spec(step("a"), step("b", "a", files=["x"]), step("c"), step("d", "b"))
        found = changes(parse(edited), first)
        self.assertEqual(
            found,
            {
                "added": ["d"],
                "removed": ["old"],
                "changed": ["b"],
                "stale": ["b"],
                "reusable": ["a", "c"],
            },
        )
        self.prompts.clear()
        self.answers = ["new two", "five"]
        run = self._run(run_id=create(self.db, parse(edited), reuse=first))
        self.assertEqual((run["state"], run["calls"], len(self.prompts)), ("done", 2, 2))
        self.assertIn("one", self.prompts[0])
        self.assertEqual(run["steps"][0]["output"], "one")
        # Another default model makes every answer old.
        other = {**raw, "model": "x/y"}
        self.assertEqual(changes(parse(other), first)["reusable"], [])

    def test_a_failed_run_says_what_to_do(self):
        self.answers = ["no"]
        run = self._run(spec(step("a", accept=YES)))
        self.assertIn("--reuse", next_step(run))
        self.assertIsNone(next_step({**run, "state": "done"}))


class DraftTests(unittest.TestCase):
    def _draft(self, task, cfg=None, **options):
        return templates.draft(task, cfg or Config(), INDEX, **options)

    def test_every_form_is_valid(self):
        for name in templates.TEMPLATES:
            for task in ("compare two queues", "migrate every production table, and the api"):
                raw, _ = self._draft(task, template=name)
                parse(raw)
                self.assertNotIn(templates.TASK, json.dumps(raw))
                self.assertFalse([k for s in raw["steps"] for k in s if k.startswith("_")])

    def test_roles_follow_the_task(self):
        def ids(task):
            return {s["id"] for s in self._draft(task)[0]["steps"]}

        self.assertEqual(ids("add a button to the page"), {"plan", "work", "review"})
        risky = ids("implement password reset across every service, with emails")
        self.assertLessEqual({"security", "secure", "tests"}, risky)
        self.assertIn("runbook", ids("deploy the new release to production"))
        self.assertIn("collect", ids("compare three message queues for our jobs"))

    def test_the_cost_limit_removes_optional_steps_first(self):
        task = "implement password reset across every service, with emails"
        with patch("youcisla_swarm.providers.token_cost", return_value=0.1):
            raw, notes = self._draft(task, max_cost_usd=0.4)
            self.assertEqual(
                {s["id"] for s in raw["steps"]}, {"plan", "work", "review", "security"}
            )
            self.assertEqual(raw["max_cost_usd"], 0.4)
            self.assertIn("left out to stay under", " ".join(notes))
            raw, notes = self._draft(task, max_cost_usd=0.1)
            self.assertEqual(len(raw["steps"]), 3)
            self.assertIn("more than the limit", " ".join(notes))

    def test_the_deep_model_is_used_only_when_adaptive_is_on(self):
        task = "migrate the production users table"
        self.assertNotIn("model", json.dumps(self._draft(task)[0]))
        cfg = dataclasses.replace(
            Config(), adaptive=AdaptiveConfig(enabled=True, deep_model="big/one")
        )
        steps = {s["id"]: s for s in self._draft(task, cfg, template="ops")[0]["steps"]}
        self.assertEqual(steps["review"]["model"], "big/one")
        self.assertEqual(steps["runbook"]["escalate"], "big/one")

    def test_your_own_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "mine.json"
            path.write_text(json.dumps(spec(step("a", prompt="Do {{task}}"))), encoding="utf-8")
            raw, _ = self._draft('say "hi"\nnow', template=str(path))
            self.assertEqual(raw["steps"][0]["prompt"], 'Do say "hi"\nnow')
            path.write_text(json.dumps(spec(step("a"))), encoding="utf-8")
            with self.assertRaisesRegex(WorkflowError, "task"):
                self._draft("x", template=str(path))
        with self.assertRaisesRegex(WorkflowError, "no template"):
            self._draft("x", template="nope")


if __name__ == "__main__":
    unittest.main()
