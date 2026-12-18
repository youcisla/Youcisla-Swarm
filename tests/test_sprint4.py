"""Sprint 4 tests: strategy selection, workflow, delegation, verification."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from agent_foundry import delegation as DEL
from agent_foundry import strategy as STRAT
from agent_foundry import verification as VER
from agent_foundry import workflow as WF


class StrategyTests(unittest.TestCase):
    def test_simple_low_risk_bypass_requests_no_extra_calls(self):
        decision = STRAT.select_strategy("Fix the typo in README docs", budget_tokens=1000)
        self.assertEqual(decision["strategy"], "direct")
        self.assertEqual(decision["extra_call_budget"], 0)
        self.assertFalse(decision["fallback_used"])
        self.assertTrue(decision["bounded"])
        self.assertIn("simple-low-risk-bypass", decision["reason_codes"])

    def test_risky_complex_and_clarify_selection(self):
        risky = STRAT.select_strategy("Delete production database", budget_tokens=3000)
        self.assertEqual(risky["strategy"], "plan_execute")
        self.assertEqual(risky["extra_call_budget"], 1)
        self.assertIn("high-risk", risky["reason_codes"])
        no_budget = STRAT.select_strategy("Delete production database", budget_tokens=0)
        self.assertEqual(no_budget["extra_call_budget"], 0)
        self.assertIn("zero-extra-call-budget", no_budget["reason_codes"])
        vague = STRAT.select_strategy("Fix it", budget_tokens=1000)
        self.assertEqual(vague["strategy"], "direct")
        self.assertIn("CLARIFICATION_REQUIRED", vague["diagnostics"])
        cancelled = STRAT.select_strategy("Delete production database", cancelled=True)
        self.assertTrue(cancelled["cancelled"])
        self.assertEqual(cancelled["extra_call_budget"], 0)
        cancelled_cb = STRAT.select_strategy("x", cancelled=lambda: True)
        self.assertTrue(cancelled_cb["cancelled"])

    def test_capability_fallback_and_bounded_escalation(self):
        review_assessment = {
            "strategy": "skill",
            "risk": "medium",
            "complexity": "moderate",
            "intent": "review",
            "needs_clarification": False,
        }
        unavailable = STRAT.select_strategy(
            "Review this pull request",
            assessment=review_assessment,
            capabilities={"capabilities": {"agents": "unsupported"}},
            budget_tokens=5000,
        )
        self.assertEqual(unavailable["strategy"], "skill")
        self.assertTrue(unavailable["fallback_used"])
        self.assertIn("HOST_CAPABILITY_FALLBACK:agents", unavailable["diagnostics"])
        available = STRAT.select_strategy(
            "Review this pull request",
            assessment=review_assessment,
            capabilities={"capabilities": {"agents": "adapter"}},
            budget_tokens=5000,
        )
        self.assertEqual(available["strategy"], "review")
        self.assertEqual(available["extra_call_budget"], 2)
        managed = STRAT.select_strategy(
            "Handle production auth change",
            assessment={
                "strategy": "skill",
                "risk": "high",
                "complexity": "complex",
                "needs_clarification": False,
            },
            capabilities={"capabilities": {"agents": "adapter"}},
            budget_tokens=5000,
            allow_managed=True,
        )
        self.assertEqual(managed["strategy"], "managed")
        self.assertLessEqual(managed["extra_call_budget"], 4)
        depth_limited = STRAT.select_strategy(
            "Review this pull request",
            assessment={
                "strategy": "skill",
                "risk": "medium",
                "complexity": "moderate",
                "intent": "review",
                "needs_clarification": False,
            },
            capabilities={"capabilities": {"agents": "adapter"}},
            budget_tokens=5000,
            depth=2,
            max_depth=2,
        )
        self.assertEqual(depth_limited["strategy"], "plan_execute")
        self.assertIn("DEPTH_BOUND_FALLBACK", depth_limited["diagnostics"])

    def test_parallel_independent_request_and_native_planning_fallback(self):
        assessment = {
            "strategy": "skill",
            "risk": "medium",
            "complexity": "moderate",
            "needs_clarification": False,
        }
        parallel = STRAT.select_strategy(
            "Run these checks in parallel independently",
            assessment=assessment,
            capabilities={"capabilities": {"agents": "adapter"}},
            budget_tokens=6000,
            fanout_requested=3,
        )
        self.assertEqual(parallel["strategy"], "parallel_independent")
        self.assertEqual(parallel["extra_call_budget"], 3)
        fallback = STRAT.select_strategy(
            "Run these checks in parallel independently",
            assessment=assessment,
            capabilities={"capabilities": {"agents": "unknown"}},
            budget_tokens=6000,
            fanout_requested=3,
        )
        self.assertTrue(fallback["fallback_used"])
        native = STRAT.select_strategy(
            "Delete production database",
            budget_tokens=1000,
            native_planning=False,
        )
        self.assertIn("native-planning-unavailable", native["reason_codes"])
        self.assertIn("strategy=", STRAT.describe_decision(native))

    def test_unknown_assessment_managed_gate_and_native_planning(self):
        omitted = STRAT.select_strategy(
            "Review this pull request",
            assessment={
                "strategy": "skill",
                "risk": "medium",
                "complexity": "moderate",
                "intent": "review",
                "needs_clarification": False,
            },
            budget_tokens=5000,
        )
        self.assertEqual(omitted["strategy"], "skill")
        self.assertTrue(omitted["fallback_used"])
        self.assertIn("HOST_CAPABILITY_FALLBACK:agents", omitted["diagnostics"])
        unknown = STRAT.select_strategy(
            "x",
            assessment={"strategy": "teleport", "risk": "low", "complexity": "simple"},
            budget_tokens=5000,
        )
        self.assertEqual(unknown["strategy"], "skill")
        self.assertTrue(unknown["fallback_used"])
        self.assertEqual(unknown["extra_call_budget"], 0)
        self.assertTrue(
            any(code.startswith("UNKNOWN_ASSESSMENT_STRATEGY:") for code in unknown["diagnostics"])
        )
        managed = STRAT.select_strategy(
            "x",
            assessment={"strategy": "managed", "risk": "high", "complexity": "complex"},
            capabilities={"capabilities": {"agents": "adapter"}},
            budget_tokens=5000,
        )
        self.assertEqual(managed["strategy"], "plan_execute")
        self.assertTrue(managed["fallback_used"])
        self.assertIn("MANAGED_NOT_ALLOWED", managed["diagnostics"])
        unsafe_direct = STRAT.select_strategy(
            "Delete production database",
            assessment={"strategy": "direct", "risk": "high", "complexity": "complex"},
            budget_tokens=5000,
        )
        self.assertEqual(unsafe_direct["strategy"], "plan_execute")
        self.assertTrue(unsafe_direct["fallback_used"])
        self.assertIn("DIRECT_UNSAFE_ASSESSMENT", unsafe_direct["diagnostics"])
        native = STRAT.select_strategy(
            "Delete production database",
            assessment={"strategy": "plan_execute", "risk": "high", "complexity": "moderate"},
            budget_tokens=5000,
            native_planning=True,
        )
        self.assertEqual(native["strategy"], "plan_execute")
        self.assertEqual(native["extra_call_budget"], 0)
        self.assertEqual(native["planning_source"], "native")
        self.assertIn("native-planning-preferred", native["reason_codes"])
        first = STRAT.select_strategy("Delete production database", budget_tokens=3000)
        second = STRAT.select_strategy("Delete production database", budget_tokens=3000)
        self.assertEqual(first, second)


class WorkflowTests(unittest.TestCase):
    def _workflow(self, **kwargs):
        tasks = [
            WF.TaskSpec("build", depends_on=("lint",), files=("src/a.py",), budget_tokens=10),
            WF.TaskSpec("lint", max_retries=1, budget_tokens=5),
            WF.TaskSpec("docs", files=("README.md",), budget_tokens=5),
        ]
        return tasks

    def test_dag_validation_and_transitions(self):
        tasks = self._workflow()
        self.assertEqual(WF.validate_tasks(tasks), [])
        state = WF.create_workflow("release", tasks, budget_tokens=20)
        self.assertEqual(WF.runnable_tasks(state), ["docs", "lint"])
        blocked = WF.start_task(state, "build")
        self.assertEqual(blocked.diagnostics[0].code, "PREREQUISITES_INCOMPLETE")
        stale_start = WF.start_task(state, "lint", expected_revision=99)
        self.assertEqual(stale_start.diagnostics[0].code, "STALE_WORKFLOW_REVISION")
        lint = WF.start_task(state, "lint", now=1.0).state
        self.assertEqual(lint.runs["lint"].status, "running")
        self.assertEqual(lint.runs["lint"].attempts, 1)
        done_lint = WF.complete_task(lint, "lint", result="ok", cost_tokens=2, now=2.0).state
        self.assertEqual(done_lint.runs["lint"].status, "succeeded")
        duplicate = WF.complete_task(done_lint, "lint", result="ok")
        self.assertIn("DUPLICATE_COMPLETION", duplicate.diagnostics[0].code)
        self.assertFalse(duplicate.changed)
        self.assertEqual(WF.runnable_tasks(done_lint), ["build", "docs"])
        build = WF.start_task(done_lint, "build", now=3.0).state
        done_build = WF.complete_task(build, "build", result="built", cost_tokens=3, now=4.0).state
        self.assertEqual(WF.workflow_terminal_state(done_build), "pending")
        docs = WF.start_task(done_build, "docs", now=4.0).state
        complete = WF.complete_task(docs, "docs", result="docs", cost_tokens=1, now=5.0).state
        self.assertEqual(WF.workflow_terminal_state(complete), "succeeded")
        self.assertEqual(complete.revision, 2 * len(complete.runs))  # starts + completions

    def test_invalid_graphs_cycles_missing_and_shared_files(self):
        cycle = [WF.TaskSpec("a", depends_on=("b",)), WF.TaskSpec("b", depends_on=("a",))]
        codes = [item.code for item in WF.validate_tasks(cycle)]
        self.assertIn("WORKFLOW_CYCLE", codes)
        missing = [WF.TaskSpec("a", depends_on=("ghost",))]
        self.assertIn("MISSING_DEPENDENCY", [i.code for i in WF.validate_tasks(missing)])
        conflict = [WF.TaskSpec("a", files=("x.py",)), WF.TaskSpec("b", files=("x.py",))]
        self.assertIn("SHARED_FILE_CONFLICT", [i.code for i in WF.validate_tasks(conflict)])
        ordered = [
            WF.TaskSpec("a", files=("x.py",)),
            WF.TaskSpec("b", depends_on=("a",), files=("x.py",)),
        ]
        self.assertEqual(WF.validate_tasks(ordered), [])
        duplicate = [WF.TaskSpec("a"), WF.TaskSpec("a")]
        self.assertIn("DUPLICATE_TASK", [i.code for i in WF.validate_tasks(duplicate)])
        with self.assertRaises(ValueError):
            WF.create_workflow("bad", cycle)
        with self.assertRaises(ValueError):
            WF.TaskSpec("negative", budget_tokens=-1)

    def test_checkpoint_restore_stale_and_partial_result(self):
        tasks = [
            WF.TaskSpec("a", files=("a.py",), budget_tokens=5),
            WF.TaskSpec("b", depends_on=("a",), budget_tokens=5),
        ]
        state = WF.create_workflow("flow", tasks)
        state = WF.start_task(state, "a").state
        partial = WF.complete_task(state, "a", result="draft", partial=True)
        self.assertEqual(partial.diagnostics[0].code, "PARTIAL_RESULT_RECORDED")
        self.assertEqual(partial.state.runs["a"].status, "running")
        self.assertEqual(WF.runnable_tasks(partial.state), [])
        saved = WF.checkpoint(partial.state)
        self.assertNotIn("prompt", str(saved))
        restored = WF.restore_checkpoint(WF.create_workflow("flow", tasks), saved)
        self.assertTrue(restored.changed)
        self.assertEqual(restored.state.runs["a"].partial, True)
        stale = WF.restore_checkpoint(WF.create_workflow("flow", tasks), saved, expected_revision=0)
        self.assertEqual(stale.diagnostics[0].code, "STALE_CHECKPOINT")
        wrong = dict(saved)
        wrong["schema_version"] = 99
        self.assertEqual(
            WF.restore_checkpoint(WF.create_workflow("flow", tasks), wrong).diagnostics[0].code,
            "UNSUPPORTED_CHECKPOINT",
        )
        store = WF.InMemoryCheckpointStore()
        WF.save_checkpoint(partial.state, store)
        from_store = WF.load_checkpoint(WF.create_workflow("flow", tasks), store)
        self.assertTrue(from_store.changed)
        self.assertEqual(from_store.state.runs["a"].partial, True)
        self.assertEqual(
            WF.load_checkpoint(WF.create_workflow("flow", tasks), store, expected_revision=0)
            .diagnostics[0]
            .code,
            "STALE_CHECKPOINT",
        )
        self.assertEqual(
            WF.load_checkpoint(WF.create_workflow("flow", tasks), WF.InMemoryCheckpointStore())
            .diagnostics[0]
            .code,
            "CHECKPOINT_NOT_FOUND",
        )
        started = WF.start_task(from_store.state, "a").state
        completed = WF.complete_task(
            started, "a", result="done", cost_tokens=3, completion_key="key-a"
        ).state
        restored_cost = WF.restore_checkpoint(
            WF.create_workflow("flow", tasks), WF.checkpoint(completed)
        ).state
        self.assertEqual(restored_cost.runs["a"].cost_tokens, 3)
        self.assertEqual(restored_cost.runs["a"].completion_key, "key-a")
        self.assertIsNotNone(restored_cost.runs["a"].started_at)
        bad_cost = WF.checkpoint(completed)
        bad_cost["runs"]["a"]["cost_tokens"] = -1
        self.assertEqual(
            WF.restore_checkpoint(WF.create_workflow("flow", tasks), bad_cost).diagnostics[0].code,
            "INVALID_CHECKPOINT",
        )
        bad_attempts = WF.checkpoint(completed)
        bad_attempts["runs"]["a"]["attempts"] = "bad"
        self.assertEqual(
            WF.restore_checkpoint(WF.create_workflow("flow", tasks), bad_attempts)
            .diagnostics[0]
            .code,
            "INVALID_CHECKPOINT",
        )
        missing_runs = WF.checkpoint(completed)
        missing_runs["runs"] = {}
        self.assertEqual(
            WF.restore_checkpoint(WF.create_workflow("flow", tasks), missing_runs)
            .diagnostics[0]
            .code,
            "INVALID_CHECKPOINT",
        )
        changed_tasks = [WF.TaskSpec("a", files=("a.py",), budget_tokens=6), tasks[1]]
        self.assertEqual(
            WF.restore_checkpoint(WF.create_workflow("flow", changed_tasks), saved)
            .diagnostics[0]
            .code,
            "CHECKPOINT_MISMATCH",
        )
        newer_state = WF.start_task(completed, "b").state
        self.assertEqual(
            WF.restore_checkpoint(newer_state, WF.checkpoint(completed)).diagnostics[0].code,
            "STALE_CHECKPOINT",
        )

    def test_retry_budget_deadline_and_cancellation(self):
        retry_state = WF.create_workflow(
            "retry", [WF.TaskSpec("a", max_retries=1, budget_tokens=5)]
        )
        started = WF.start_task(retry_state, "a").state
        failed = WF.fail_task(started, "a", error="boom")
        self.assertEqual(failed.diagnostics[0].code, "RETRY_SCHEDULED")
        self.assertEqual(failed.state.runs["a"].status, "pending")
        second = WF.start_task(failed.state, "a").state
        self.assertEqual(second.runs["a"].attempts, 2)
        final_fail = WF.fail_task(second, "a", error="boom again")
        self.assertEqual(final_fail.state.runs["a"].status, "failed")
        retry_denied = WF.retry_task(final_fail.state, "a")
        self.assertEqual(retry_denied.diagnostics[0].code, "RETRY_LIMIT_EXCEEDED")

        budget_state = WF.create_workflow(
            "budget",
            [WF.TaskSpec("a", budget_tokens=10), WF.TaskSpec("b", budget_tokens=10)],
            budget_tokens=15,
        )
        first = WF.start_task(budget_state, "a").state
        blocked_b = WF.start_task(first, "b")
        self.assertEqual(blocked_b.diagnostics[0].code, "BUDGET_EXHAUSTED")
        self.assertEqual(blocked_b.state.runs["b"].status, "blocked")
        overrun = WF.complete_task(
            WF.start_task(
                WF.create_workflow("small", [WF.TaskSpec("a", budget_tokens=5)], budget_tokens=5),
                "a",
            ).state,
            "a",
            cost_tokens=6,
        )
        self.assertEqual(overrun.diagnostics[0].code, "BUDGET_EXHAUSTED")
        self.assertEqual(overrun.state.runs["a"].status, "failed")

        deadline_state = WF.create_workflow(
            "deadline", [WF.TaskSpec("a", deadline=5.0, budget_tokens=1)]
        )
        late = WF.start_task(deadline_state, "a", now=6.0)
        self.assertEqual(late.diagnostics[0].code, "DEADLINE_EXCEEDED")
        self.assertEqual(late.state.runs["a"].status, "failed")
        self.assertEqual(late.state.runs["a"].attempts, 1)
        self.assertEqual(WF.retry_task(late.state, "a").diagnostics[0].code, "RETRY_LIMIT_EXCEEDED")
        started_in_time = WF.start_task(deadline_state, "a", now=1.0).state
        late_done = WF.complete_task(started_in_time, "a", now=9.0)
        self.assertEqual(late_done.diagnostics[0].code, "DEADLINE_EXCEEDED")

        task_budget = WF.create_workflow(
            "task-budget", [WF.TaskSpec("a", budget_tokens=5)], budget_tokens=100
        )
        task_overrun = WF.complete_task(WF.start_task(task_budget, "a").state, "a", cost_tokens=50)
        self.assertEqual(task_overrun.diagnostics[0].code, "BUDGET_EXHAUSTED")
        self.assertEqual(task_overrun.state.runs["a"].status, "failed")
        partial_state = WF.create_workflow("partial-budget", [WF.TaskSpec("a", budget_tokens=10)])
        partial_running = WF.start_task(partial_state, "a").state
        partial = WF.complete_task(
            partial_running, "a", result="draft", cost_tokens=4, partial=True
        )
        self.assertEqual(partial.state.runs["a"].cost_tokens, 4)
        finished = WF.complete_task(partial.state, "a", result="done", cost_tokens=5)
        self.assertEqual(finished.state.runs["a"].status, "succeeded")
        self.assertEqual(finished.state.runs["a"].cost_tokens, 9)
        partial_overrun = WF.complete_task(partial.state, "a", result="done", cost_tokens=7)
        self.assertEqual(partial_overrun.diagnostics[0].code, "BUDGET_EXHAUSTED")
        self.assertEqual(partial_overrun.state.runs["a"].cost_tokens, 10)

        running = WF.start_task(
            WF.create_workflow("cancel", [WF.TaskSpec("a", max_retries=1, budget_tokens=1)]), "a"
        ).state
        failed_running = WF.fail_task(running, "a", error="boom", allow_retry=False).state
        cancelled = WF.cancel_workflow(failed_running, now=2.0)
        self.assertEqual(cancelled.state.runs["a"].status, "failed")
        self.assertEqual(WF.workflow_terminal_state(cancelled.state), "cancelled")
        after_cancel = WF.start_task(cancelled.state, "a")
        self.assertEqual(after_cancel.diagnostics[0].code, "WORKFLOW_CANCELLED")
        retry_cancelled = WF.retry_task(cancelled.state, "a")
        self.assertEqual(retry_cancelled.diagnostics[0].code, "WORKFLOW_CANCELLED")
        self.assertFalse(retry_cancelled.changed)
        fail_cancelled = WF.fail_task(cancelled.state, "a")
        self.assertEqual(fail_cancelled.diagnostics[0].code, "WORKFLOW_CANCELLED")
        cancelled_again = WF.cancel_workflow(cancelled.state, now=3.0)
        self.assertFalse(cancelled_again.changed)
        self.assertEqual(cancelled_again.state.revision, cancelled.state.revision)
        self.assertEqual(WF.cancel_workflow(running, now=2.0).state.runs["a"].status, "cancelled")


class DelegationTests(unittest.TestCase):
    def _task(self, **overrides):
        values = {
            "task_id": "t1",
            "role": "engineer",
            "objective": "Implement bounded feature",
            "expected_outputs": ("patch", "tests"),
            "model": "sonnet",
            "budget_tokens": 500,
            "authority": {"write_files": True},
            "files": ("src/a.py",),
        }
        values.update(overrides)
        return DEL.DelegationTask(**values)

    def test_valid_plan_role_model_and_bounds(self):
        plan = DEL.plan_delegation(
            [
                self._task(),
                self._task(
                    task_id="t2",
                    role="reviewer",
                    model="opus",
                    budget_tokens=300,
                    authority={"write_files": False},
                    files=("src/b.py",),
                ),
            ],
            parent_budget_tokens=1000,
            parent_authority={"write_files": True},
            host_enforcement_available=True,
        )
        self.assertEqual(len(plan.accepted), 2)
        self.assertEqual(plan.accepted[0].model_id, "claude-sonnet-5-5")
        self.assertEqual(plan.accepted[0].child_depth, 1)
        self.assertEqual(plan.accepted[0].enforcement, "host")
        self.assertEqual(plan.rejected_task_ids, ())
        self.assertEqual(plan.diagnostics, ())

    def test_rejections_for_role_contract_model_and_fanout(self):
        tasks = [
            self._task(task_id="role", role="unknown"),
            self._task(task_id="contract", objective=""),
            self._task(task_id="model", model="opus"),
            self._task(task_id="unknown-model", model="mystery-model"),
            self._task(task_id="zero", budget_tokens=0),
            self._task(task_id="dup"),
            self._task(task_id="dup"),
            self._task(task_id="dup", authority={"write_files": False}, files=("z.py",)),
        ]
        plan = DEL.plan_delegation(
            tasks,
            parent_budget_tokens=1000,
            parent_authority={"write_files": True},
            host_enforcement_available=True,
            completed_task_ids=("dup",),
        )
        codes = {item.code for item in plan.diagnostics}
        self.assertNotIn("dup", [item.task.task_id for item in plan.accepted])
        self.assertIn("DUPLICATE_COMPLETION", codes)
        self.assertIn("UNKNOWN_ROLE", codes)
        self.assertIn("INCOMPLETE_CONTRACT", codes)
        self.assertIn("MODEL_NOT_ALLOWED", codes)
        self.assertIn("INVALID_BUDGET", codes)
        unknown_model = DEL.plan_delegation(
            [self._task(task_id="unknown-model", model="mystery-model")],
            policy=DEL.DelegationPolicy(allowed_models={"engineer": ("mystery-model",)}),
            parent_budget_tokens=1000,
            parent_authority={"write_files": True},
            host_enforcement_available=True,
        )
        self.assertIn("MODEL_UNAVAILABLE", {d.code for d in unknown_model.diagnostics})
        self.assertIn("DUPLICATE_TASK", codes)
        policy = DEL.DelegationPolicy(max_fanout=1)
        limited = DEL.plan_delegation(
            [self._task(), self._task(task_id="t2", files=("src/b.py",))],
            policy=policy,
            parent_budget_tokens=1000,
            parent_authority={"write_files": True},
            host_enforcement_available=True,
        )
        self.assertEqual(len(limited.accepted), 1)
        self.assertEqual(limited.rejected_task_ids, ("t2",))
        self.assertIn("FANOUT_LIMIT", {item.code for item in limited.diagnostics})
        depth = DEL.plan_delegation(
            [self._task()],
            parent_budget_tokens=1000,
            parent_authority={"write_files": True},
            depth=2,
            host_enforcement_available=True,
        )
        self.assertIn("DEPTH_LIMIT", {item.code for item in depth.diagnostics})

    def test_authority_attenuation_independence_budget_and_advisory_denial(self):
        escalation = DEL.plan_delegation(
            [self._task(authority={"write_files": True, "network": True})],
            parent_budget_tokens=1000,
            parent_authority={"write_files": True},
            host_enforcement_available=True,
        )
        self.assertIn("UNAUTHORIZED_ESCALATION", {d.code for d in escalation.diagnostics})
        shared = DEL.plan_delegation(
            [self._task(), self._task(task_id="t2", files=("src/a.py",))],
            parent_budget_tokens=1000,
            parent_authority={"write_files": True},
            host_enforcement_available=True,
        )
        self.assertIn("NON_INDEPENDENT_TASKS", {d.code for d in shared.diagnostics})
        budget = DEL.plan_delegation(
            [
                self._task(task_id="a", budget_tokens=600, files=("a.py",)),
                self._task(task_id="b", budget_tokens=600, files=("b.py",)),
            ],
            parent_budget_tokens=1000,
            parent_authority={"write_files": True},
            host_enforcement_available=True,
        )
        self.assertEqual([a.task.task_id for a in budget.accepted], ["a"])
        self.assertIn("CHILD_BUDGET_EXHAUSTED", {d.code for d in budget.diagnostics})
        advisory = DEL.plan_delegation(
            [
                self._task(task_id="read", authority={}, files=("read.py",)),
                self._task(task_id="write", files=("write.py",)),
            ],
            parent_budget_tokens=1000,
            parent_authority={"write_files": True},
            host_enforcement_available=False,
        )
        self.assertEqual([a.task.task_id for a in advisory.accepted], ["read"])
        self.assertTrue(advisory.accepted[0].advisory)
        self.assertIn("ADVISORY_ONLY", {d.code for d in advisory.diagnostics})
        self.assertIn("ADVISORY_ONLY_RISKY_DENIED", {d.code for d in advisory.diagnostics})
        unknown_authority = DEL.plan_delegation(
            [self._task(authority={"write_files": False, "shell": True})],
            parent_budget_tokens=1000,
            parent_authority={"write_files": True},
            host_enforcement_available=False,
        )
        self.assertEqual(unknown_authority.accepted, ())
        self.assertIn("UNAUTHORIZED_ESCALATION", {d.code for d in unknown_authority.diagnostics})
        non_bool_authority = DEL.plan_delegation(
            [self._task(authority={"write_files": "yes"})],
            parent_budget_tokens=1000,
            parent_authority={"write_files": True},
            host_enforcement_available=True,
        )
        self.assertEqual(non_bool_authority.accepted, ())
        cancelled = DEL.plan_delegation([self._task()], parent_budget_tokens=1000, cancelled=True)
        self.assertEqual(cancelled.accepted, ())
        self.assertIn("CANCELLED", {d.code for d in cancelled.diagnostics})

    def test_completion_tracking_cancellation_duplicate_and_budget(self):
        plan = DEL.plan_delegation(
            [
                self._task(task_id="a", budget_tokens=100),
                self._task(task_id="b", files=("b.py",), budget_tokens=100),
            ],
            parent_budget_tokens=1000,
            parent_authority={"write_files": True},
            host_enforcement_available=True,
        )
        state = DEL.DelegationState(plan)
        state, diags = DEL.complete_delegation(state, "a", cost_tokens=50, summary="done")
        self.assertEqual(diags, [])
        self.assertEqual(state.outcomes["a"]["status"], "succeeded")
        state2, duplicate = DEL.complete_delegation(state, "a", cost_tokens=0)
        self.assertEqual(duplicate[0].code, "DUPLICATE_COMPLETION")
        self.assertIs(state2, state)
        state3, overrun = DEL.complete_delegation(state, "b", cost_tokens=101)
        self.assertEqual(overrun[0].code, "CHILD_BUDGET_EXHAUSTED")
        self.assertEqual(state3.outcomes["b"]["status"], "failed")
        _state4, unknown = DEL.complete_delegation(state, "ghost")
        self.assertEqual(unknown[0].code, "UNKNOWN_TASK")
        cancelled = DEL.cancel_delegation(state)
        state5, cancelled_diag = DEL.complete_delegation(cancelled, "b")
        self.assertEqual(cancelled_diag[0].code, "CANCELLED")
        self.assertIs(state5, cancelled)


class VerificationTests(unittest.TestCase):
    def test_trivial_bypass_and_no_deterministic_evidence(self):
        bypass = VER.verify_change(
            "x",
            deterministic_checks=[lambda _: False],
            trivial=True,
            risk="low",
            complexity="simple",
        )
        self.assertEqual(bypass["status"], "succeeded")
        self.assertTrue(bypass["bypass_used"])
        self.assertFalse(bypass["model_judge_called"])
        missing = VER.verify_change("x", claim_complete=True)
        self.assertEqual(missing["status"], "failed")
        self.assertTrue(missing["fabricated_success"])
        codes = {item["code"] for item in missing["unresolved_defects"]}
        self.assertIn("NO_DETERMINISTIC_EVIDENCE", codes)
        self.assertIn("FABRICATED_SUCCESS", codes)

    def test_phase_order_fix_loop_bounded_and_model_judge_never_overrides_failure(self):
        order: list[str] = []
        fixed: list[str] = ["bad"]

        def spec_check(_target):
            order.append("spec")
            return True

        def deterministic_check(_target):
            order.append("det")
            return fixed[0] == "good"

        def quality_check(_target):
            order.append("quality")
            return True

        def fix(attempt, failed):
            fixed[0] = "good"
            return "good"

        judge_calls: list[str] = []

        def judge(_target):
            judge_calls.append("called")
            return True

        result = VER.verify_change(
            "bad",
            spec_checks=[spec_check],
            deterministic_checks=[deterministic_check],
            quality_checks=[quality_check],
            model_judge=judge,
            fix=fix,
            max_fix_iterations=2,
            claim_complete=True,
        )
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(order, ["spec", "det", "spec", "det", "quality"])
        self.assertEqual(len(result["attempts"]), 2)
        self.assertEqual(result["attempts"][0]["fabricated_success"], True)
        self.assertEqual(result["unresolved_defects"], [])
        self.assertFalse(result["fabricated_success"])
        self.assertFalse(result["reviewer_disagreement"])
        self.assertEqual(result["cost"]["extra_calls"], 2)  # fix + judge

        never_called: list[str] = []

        def failing_judge(_target):
            never_called.append("called")
            return True

        failed = VER.verify_change(
            "still bad",
            deterministic_checks=[lambda _: (False, "test failed")],
            model_judge=failing_judge,
            max_fix_iterations=2,
            claim_complete=True,
        )
        self.assertEqual(failed["status"], "failed")
        self.assertTrue(failed["fabricated_success"])
        self.assertEqual(len(failed["attempts"]), 1)
        self.assertEqual(never_called, [])
        self.assertFalse(failed["model_judge_called"])
        self.assertEqual(failed["cost"]["extra_calls"], 0)

    def test_spec_failure_skips_quality_and_registry_verifier_integration(self):
        quality_calls: list[str] = []
        result = VER.verify_change(
            {"ok": True},
            spec_checks=[("spec", lambda _: (False, "missing requirement"))],
            deterministic_checks=[
                (
                    "schema",
                    lambda t: VER.registry_check("schema", t, {"schema": {"type": "object"}}),
                )
            ],
            quality_checks=[lambda _: quality_calls.append("quality") or True],
            max_fix_iterations=0,
        )
        self.assertEqual(result["status"], "failed")
        self.assertEqual(quality_calls, [])
        self.assertIn("missing requirement", str(result["unresolved_defects"]))
        passing_schema = VER.verify_change(
            {"ok": True},
            deterministic_checks=[
                (
                    "schema",
                    lambda t: VER.registry_check("schema", t, {"schema": {"type": "object"}}),
                )
            ],
        )
        self.assertEqual(passing_schema["status"], "succeeded")
        failing_schema = VER.verify_change(
            [1, 2],
            deterministic_checks=[
                (
                    "schema",
                    lambda t: VER.registry_check("schema", t, {"schema": {"type": "object"}}),
                )
            ],
        )
        self.assertEqual(failing_schema["status"], "failed")

    def test_risky_requires_independent_review_and_disagreement_blocks(self):
        no_review = VER.verify_change(
            "x",
            deterministic_checks=[lambda _: True],
            risk="high",
            complexity="complex",
        )
        self.assertEqual(no_review["status"], "failed")
        self.assertIn(
            "INDEPENDENT_REVIEW_REQUIRED",
            {item["code"] for item in no_review["unresolved_defects"]},
        )
        disagree = VER.verify_change(
            "x",
            deterministic_checks=[lambda _: True],
            independent_reviewers=[("r1", lambda _: True), ("r2", lambda _: False)],
            risk="high",
            complexity="complex",
        )
        self.assertEqual(disagree["status"], "blocked")
        self.assertTrue(disagree["reviewer_disagreement"])
        self.assertIn(
            "REVIEWER_DISAGREEMENT",
            {item["code"] for item in disagree["unresolved_defects"]},
        )
        consensus = VER.verify_change(
            "x",
            deterministic_checks=[lambda _: True],
            independent_reviewers=[("r1", lambda _: True), ("r2", lambda _: True)],
            risk="high",
            complexity="complex",
        )
        self.assertEqual(consensus["status"], "succeeded")

    def test_model_judge_failure_and_exception_and_baseline_comparison(self):
        judge_fail = VER.verify_change(
            "x",
            deterministic_checks=[lambda _: True],
            model_judge=lambda _: (False, "quality concern"),
            max_fix_iterations=0,
        )
        self.assertEqual(judge_fail["status"], "failed")
        self.assertTrue(judge_fail["model_judge_called"])

        def broken(_target):
            raise RuntimeError("judge offline")

        judge_error = VER.verify_change(
            "x",
            deterministic_checks=[lambda _: True],
            model_judge=broken,
            max_fix_iterations=0,
        )
        self.assertEqual(judge_error["status"], "failed")
        self.assertIn(
            "MODEL_JUDGE_FAILED",
            {item["code"] for item in judge_error["unresolved_defects"]},
        )
        comparison = VER.compare_with_baseline(
            {"status": "succeeded", "cost": {"verification_tokens": 10}},
            {"status": "succeeded", "cost_tokens": 4},
        )
        self.assertEqual(comparison["success_delta"], 0)
        self.assertEqual(comparison["cost_delta_tokens"], 6)
        worse = VER.compare_with_baseline(
            {"status": "failed", "cost": {"verification_tokens": 10}},
            {"success": True, "cost_tokens": 4},
        )
        self.assertEqual(worse["success_delta"], -1)

    def test_verification_paths_make_no_network_calls(self):
        with patch("socket.socket", side_effect=AssertionError("network call attempted")):
            result = VER.verify_change("x", deterministic_checks=[lambda _: True])
            self.assertEqual(result["status"], "succeeded")

    def test_fix_after_judge_failure_coercion_and_disagreement_clear(self):
        fixed = ["bad"]
        judge_calls: list[str] = []

        def judge(_target):
            judge_calls.append(fixed[0])
            return (fixed[0] == "good", "quality")

        def fix(_attempt, _failed):
            fixed[0] = "good"
            return "good"

        repaired = VER.verify_change(
            "bad",
            deterministic_checks=[lambda _: True],
            model_judge=judge,
            fix=fix,
            max_fix_iterations=1,
        )
        self.assertEqual(repaired["status"], "succeeded")
        self.assertEqual(judge_calls, ["bad", "good"])
        self.assertEqual(repaired["unresolved_defects"], [])
        self.assertEqual(len(repaired["attempts"]), 2)
        self.assertFalse(repaired["fabricated_success"])

        for invalid_verdict in ("fail", {"passed": "false"}, 1):
            bad_judge = VER.verify_change(
                "x",
                deterministic_checks=[lambda _: True],
                model_judge=lambda _t, v=invalid_verdict: v,
                max_fix_iterations=0,
            )
            self.assertEqual(bad_judge["status"], "failed")
            self.assertIn(
                "MODEL_JUDGE_FAILED",
                {item["code"] for item in bad_judge["unresolved_defects"]},
            )
        truthy_det = VER.verify_change("x", deterministic_checks=[lambda _: "pass"])
        self.assertEqual(truthy_det["status"], "failed")

        def broken_fix(_attempt, _failed):
            raise RuntimeError("fix failed")

        judge_fix_error = VER.verify_change(
            "x",
            deterministic_checks=[lambda _: True],
            model_judge=lambda _: False,
            fix=broken_fix,
            max_fix_iterations=1,
        )
        self.assertEqual(judge_fix_error["status"], "failed")
        codes = {item["code"] for item in judge_fix_error["unresolved_defects"]}
        self.assertIn("MODEL_JUDGE_FAILED", codes)
        self.assertIn("FIX_FAILED", codes)

        split = ["split"]

        def fix_split(_attempt, _failed):
            split[0] = "good"
            return "good"

        review_repair = VER.verify_change(
            "x",
            deterministic_checks=[lambda _: True],
            independent_reviewers=[
                ("r1", lambda _t: split[0] in {"split", "good"}),
                ("r2", lambda _t: split[0] == "good"),
            ],
            fix=fix_split,
            max_fix_iterations=1,
            risk="high",
            complexity="complex",
        )
        self.assertEqual(review_repair["status"], "succeeded")
        self.assertEqual(review_repair["unresolved_defects"], [])
        self.assertFalse(review_repair["reviewer_disagreement"])

        first = VER.deterministic_baseline_report()
        second = VER.deterministic_baseline_report()
        self.assertEqual(first, second)
        self.assertEqual(first["fixture_count"], 3)
        self.assertEqual(first["candidate_success_count"], 2)
        self.assertEqual(first["host_only_success_count"], 2)
        self.assertEqual(first["existing_foundry_success_count"], 2)
        self.assertEqual(first["total_candidate_cost_tokens"], 4)
        self.assertEqual(first["total_host_only_cost_tokens"], 0)


if __name__ == "__main__":
    unittest.main()
