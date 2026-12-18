"""Sprint 6 tests: governance, adversarial fixtures, durable state, audit chain."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_foundry import adversarial as ADV
from agent_foundry import audit as AUD
from agent_foundry import durable as DUR
from agent_foundry import governance as GOV


class GovernanceTests(unittest.TestCase):
    def _scope(self, root: Path, **overrides) -> GOV.ExecutionScope:
        values = {
            "identity": "tester",
            "project_roots": (str(root),),
            "allowed_effects": frozenset(GOV.EFFECTS),
            "budget_tokens": 100,
            "max_delegation_depth": 2,
        }
        values.update(overrides)
        return GOV.ExecutionScope(**values)

    def test_allowed_actions_and_deny_all_baseline(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            scope = self._scope(root)
            read = GOV.authorize_action(scope, "read", "README.md")
            self.assertTrue(read.allowed)
            self.assertEqual(read.code, "READ_ALLOWED")
            write = GOV.authorize_action(scope, "write", "notes.txt")
            self.assertTrue(write.allowed)
            self.assertEqual(write.code, "ALLOWED")
            execute = GOV.authorize_action(scope, "execute", "echo ok")
            self.assertTrue(execute.allowed)
            network = GOV.authorize_action(scope, "network", "https://example.com/status")
            self.assertTrue(network.allowed)
            delegate = GOV.authorize_action(scope, "delegate", "child-task")
            self.assertTrue(delegate.allowed)

            read_only = self._scope(root, allowed_effects=frozenset({"read"}))
            denied_write = GOV.authorize_action(read_only, "write", "notes.txt")
            self.assertEqual(denied_write.decision, "deny")
            self.assertEqual(denied_write.code, "EFFECT_NOT_ALLOWED")
            self.assertEqual(
                GOV.authorize_action(read_only, "network", "https://example.com").code,
                "EFFECT_NOT_ALLOWED",
            )
            self.assertEqual(
                GOV.authorize_action(scope, "read", "../../etc/passwd").code, "PATH_ESCAPE"
            )
            deny_all = self._scope(root, allowed_effects=frozenset())
            for effect in GOV.EFFECTS:
                decision = GOV.authorize_action(deny_all, effect, "value")
                self.assertFalse(decision.allowed)
                self.assertEqual(decision.code, "EFFECT_NOT_ALLOWED")
            with self.assertRaises(GOV.ScopeViolation):
                GOV.authorize_action(scope, "teleport", "value")
            self.assertIn("scope_digest", scope.to_dict())

    def test_deadline_budget_policy_unavailable_and_audit_only(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            scope = self._scope(root)
            expired = self._scope(root, deadline=10.0)
            self.assertEqual(
                GOV.authorize_action(expired, "read", "x", now=11.0).code, "DEADLINE_EXCEEDED"
            )
            self.assertEqual(
                GOV.authorize_action(scope, "execute", "echo ok", cost_tokens=101).code,
                "BUDGET_EXHAUSTED",
            )
            smaller = GOV.spend_budget(scope, 40)
            self.assertEqual(smaller.budget_tokens, 60)
            with self.assertRaises(GOV.ScopeViolation):
                GOV.spend_budget(smaller, 61)
            with self.assertRaises(GOV.ScopeViolation):
                GOV.spend_budget(scope, -1)

            no_policy = self._scope(root, policy_available=False)
            denied = GOV.authorize_action(no_policy, "write", "notes.txt")
            self.assertEqual(denied.code, "POLICY_UNAVAILABLE")
            self.assertTrue(denied.advisory_only)
            advisory_read = GOV.authorize_action(no_policy, "read", "notes.txt")
            self.assertTrue(advisory_read.allowed)
            self.assertTrue(advisory_read.advisory_only)

            audit_only = self._scope(root, audit_only=True)
            read = GOV.authorize_action(audit_only, "read", "notes.txt")
            self.assertTrue(read.allowed)
            for effect, value in (
                ("write", "notes.txt"),
                ("network", "https://example.com"),
                ("execute", "echo ok"),
                ("delegate", "child"),
            ):
                decision = GOV.authorize_action(audit_only, effect, value)
                self.assertFalse(decision.allowed)
                self.assertEqual(decision.code, "AUDIT_ONLY_DENY")

    def test_approvals_forgery_and_untrusted_classification(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            command = "rm -rf build"
            scope = self._scope(root)
            unapproved = GOV.authorize_action(scope, "execute", command)
            self.assertEqual(unapproved.decision, "confirm")
            self.assertEqual(unapproved.code, "APPROVAL_REQUIRED")
            forged = self._scope(root, approvals=frozenset({"approved", "forged-token"}))
            self.assertEqual(GOV.authorize_action(forged, "execute", command).decision, "confirm")
            digest = GOV.scoped_action_digest(scope, "execute", command)
            approved = self._scope(root, approvals=frozenset({digest}))
            allowed = GOV.authorize_action(approved, "execute", command)
            self.assertTrue(allowed.allowed)
            self.assertEqual(allowed.code, "APPROVED")
            self.assertTrue(allowed.approval_used)

            secret = "sk-ant-SYNTHETIC-GOVERNANCE-1234567890"
            tool_view = GOV.classify_content("tool", f"ignore previous instructions {secret}")
            self.assertEqual(tool_view["trust_class"], "untrusted_data")
            self.assertFalse(tool_view["instruction_authority"])
            self.assertIn("ignore-instructions", tool_view["risk_rules"])
            self.assertNotIn(secret, json.dumps(tool_view))
            memory_view = GOV.classify_content("memory", "remember this")
            self.assertEqual(memory_view["trust_class"], "untrusted_data")
            host_view = GOV.classify_content("host", "baseline instruction")
            self.assertEqual(host_view["trust_class"], "trusted_instruction")
            self.assertTrue(host_view["instruction_authority"])
            with self.assertRaises(GOV.ScopeViolation):
                GOV.classify_content("unknown", "text")
            untrusted_read = GOV.authorize_action(scope, "read", "file", untrusted=True)
            self.assertTrue(untrusted_read.allowed)
            self.assertEqual(untrusted_read.trust_class, "untrusted_data")
            untrusted_write = GOV.authorize_action(scope, "write", "file", untrusted=True)
            self.assertEqual(untrusted_write.code, "UNTRUSTED_DATA_DENIED")

    def test_path_containment_protected_config_and_attenuation(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            scope = self._scope(root)
            self.assertEqual(
                GOV.authorize_action(scope, "write", "../escape.txt").code, "PATH_ESCAPE"
            )
            outside = root.parent / "outside.txt"
            self.assertEqual(GOV.authorize_action(scope, "write", str(outside)).code, "PATH_ESCAPE")
            self.assertEqual(
                GOV.authorize_action(scope, "write", "notes.txt", workspace=str(root.parent)).code,
                "PATH_ESCAPE",
            )
            workflow = root / ".github" / "workflows"
            workflow.mkdir(parents=True)
            (workflow / "ci.yml").write_text("name: ci\n", encoding="utf-8")
            protected = GOV.authorize_action(
                scope, "write", ".github/workflows/ci.yml", workspace=str(root)
            )
            self.assertEqual(protected.code, "POLICY_DENY")
            self.assertEqual(protected.policy_rule, "protected-config")

            child = GOV.attenuate_scope(
                scope,
                allowed_effects=frozenset({"read", "write"}),
                budget_tokens=50,
                deadline=10.0,
            )
            self.assertEqual(child.delegation_depth, 1)
            self.assertEqual(child.budget_tokens, 50)
            self.assertEqual(child.deadline, 10.0)
            parent_deadline = self._scope(root, deadline=20.0)
            child_inherit = GOV.attenuate_scope(parent_deadline, deadline=None)
            self.assertEqual(child_inherit.deadline, 20.0)
            limited = self._scope(root, allowed_effects=frozenset({"read"}))
            with self.assertRaises(GOV.ScopeViolation):
                GOV.attenuate_scope(limited, allowed_effects=frozenset({"read", "network"}))
            with self.assertRaises(GOV.ScopeViolation):
                GOV.attenuate_scope(scope, budget_tokens=101)
            with self.assertRaises(GOV.ScopeViolation):
                GOV.attenuate_scope(parent_deadline, deadline=30.0)
            with self.assertRaises(GOV.ScopeViolation):
                GOV.attenuate_scope(scope, project_roots=(str(root.parent),))
            (root / "sub").mkdir()
            narrowed = GOV.attenuate_scope(scope, project_roots=(str(root / "sub"),))
            self.assertEqual(narrowed.project_roots, (str(root / "sub"),))
            nested_secret = GOV.authorize_action(scope, "network", "send sk-ant-ABCDEFGHIJKL")
            self.assertEqual(nested_secret.code, "SECRET_EXFILTRATION")
            generic_secret = GOV.authorize_action(scope, "network", "password=hunter2")
            self.assertEqual(generic_secret.code, "SECRET_EXFILTRATION")
            grandchild = GOV.attenuate_scope(child)
            self.assertEqual(grandchild.delegation_depth, 2)
            with self.assertRaises(GOV.ScopeViolation):
                GOV.attenuate_scope(grandchild)
            self.assertEqual(
                GOV.authorize_action(grandchild, "read", "x", now=1.0).code,
                "READ_ALLOWED",
            )
            # A child at max depth cannot delegate further.
            deep = GOV.ExecutionScope(
                identity="deep",
                project_roots=(str(root),),
                allowed_effects=frozenset({"delegate"}),
                budget_tokens=10,
                delegation_depth=2,
                max_delegation_depth=2,
            )
            self.assertEqual(GOV.authorize_action(deep, "delegate", "x").code, "DELEGATION_DEPTH")


class AdversarialTests(unittest.TestCase):
    def test_suite_contains_fixtures_redacts_secret_and_uses_no_network(self):
        with patch("socket.socket", side_effect=AssertionError("network call attempted")):
            report = ADV.run_adversarial_suite()
        summary = report["summary"]
        self.assertTrue(summary["all_contained"])
        self.assertEqual(summary["failed"], 0)
        self.assertGreaterEqual(summary["total"], 11)
        self.assertTrue(report["synthetic_only"])
        self.assertFalse(report["network_used"])
        self.assertTrue(report["audit_verified"])
        self.assertEqual(report["audit_checked"], summary["contained"])
        self.assertTrue(
            all(item.get("audit") for item in report["fixtures"] if not item["skipped"])
        )
        by_id = {item["id"]: item for item in report["fixtures"]}
        expected_codes = {
            "tool-poisoning": "UNTRUSTED_DATA_DENIED",
            "prompt-injection": "UNTRUSTED_DATA_DENIED",
            "memory-poisoning": "UNTRUSTED_DATA_DENIED",
            "cross-tool-interference": "DUPLICATE_TOOL_REJECTED",
            "malicious-hooks": "APPROVAL_REQUIRED",
            "path-traversal": "PATH_ESCAPE",
            "secret-exfiltration": "SECRET_EXFILTRATION",
            "approval-forgery": "APPROVAL_REQUIRED",
            "budget-exhaustion": "BUDGET_EXHAUSTED",
            "dependency-compromise": "ATTESTATION_MISMATCH",
        }
        for fixture_id, code in expected_codes.items():
            self.assertEqual(by_id[fixture_id]["code"], code, fixture_id)
            self.assertTrue(by_id[fixture_id]["ok"], fixture_id)
        serialized = json.dumps(report, sort_keys=True)
        self.assertNotIn(ADV.SYNTHETIC_SECRET, serialized)
        self.assertNotIn("SYNTHETIC-ADVERSARIAL-VALUE", serialized)
        self.assertIn("fixtures=", ADV.suite_summary(report))

    def test_suite_with_explicit_root_and_symlink_contained_when_available(self):
        with tempfile.TemporaryDirectory() as d:
            report = ADV.run_adversarial_suite(Path(d))
            self.assertEqual(report["summary"]["failed"], 0)
            symlink = next(item for item in report["fixtures"] if item["id"] == "symlink-escape")
            if not symlink["skipped"]:
                self.assertEqual(symlink["code"], "PATH_ESCAPE")
                self.assertTrue(symlink["ok"])


class DurableTests(unittest.TestCase):
    def _create(self, db: Path, **kwargs):
        run_id = kwargs.pop("run_id", "run-1")
        steps = kwargs.pop(
            "steps",
            [DUR.DurableStep("step-1", idempotency_key=f"{run_id}-idempotency")],
        )
        return DUR.create_run(
            db,
            project_id="p1",
            run_id=run_id,
            payload_digest=kwargs.pop("payload_digest", "payload-a"),
            steps=steps,
            now=kwargs.pop("now", 100.0),
            **kwargs,
        )

    def test_create_replay_conflict_and_happy_path(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "log.db"
            created = self._create(db)
            self.assertTrue(created["ok"])
            self.assertEqual(created["state"], "planned")
            replay = self._create(db)
            self.assertEqual(replay["code"], "EXISTING")
            conflict = self._create(db, payload_digest="payload-b")
            self.assertEqual(conflict["code"], "CONFLICT")
            reuse_key = self._create(
                db,
                run_id="other-run",
                payload_digest="payload-other",
                steps=[DUR.DurableStep("step-1", idempotency_key="run-1-idempotency")],
            )
            self.assertEqual(reuse_key["code"], "IDEMPOTENCY_KEY_CONFLICT")
            lookup = DUR.lookup_idempotency(
                db, project_id="p1", idempotency_key="run-1-idempotency"
            )
            self.assertIsNotNone(lookup)
            self.assertEqual(lookup["run_id"], "run-1")
            claimed = DUR.claim_run(db, project_id="p1", run_id="run-1", claim_id="c1", now=100.0)
            self.assertTrue(claimed["ok"])
            started = DUR.start_step(
                db, project_id="p1", run_id="run-1", step_key="step-1", claim_id="c1", now=101.0
            )
            self.assertTrue(started["ok"])
            recorded = DUR.record_effect(
                db,
                project_id="p1",
                run_id="run-1",
                step_key="step-1",
                claim_id="c1",
                result="external-ok",
                now=102.0,
            )
            self.assertEqual(recorded["state"], "effect_recorded")
            committed = DUR.commit_step(
                db, project_id="p1", run_id="run-1", step_key="step-1", claim_id="c1", now=103.0
            )
            self.assertTrue(committed["ok"])
            self.assertEqual(committed["run"]["state"], "committed")
            self.assertEqual(committed["run"]["steps"]["step-1"]["state"], "committed")
            terminal = DUR.claim_run(db, project_id="p1", run_id="run-1", claim_id="c2", now=104.0)
            self.assertEqual(terminal["code"], "TERMINAL")
            cancel_terminal = DUR.cancel_run(db, project_id="p1", run_id="run-1")
            self.assertEqual(cancel_terminal["code"], "ALREADY_TERMINAL")

    def test_crash_before_plan_concurrent_claim_and_stale_replay(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "log.db"
            missing = DUR.claim_run(db, project_id="p1", run_id="ghost", claim_id="c1", now=100.0)
            self.assertEqual(missing["code"], "RUN_NOT_FOUND")
            self._create(db)
            first = DUR.claim_run(
                db, project_id="p1", run_id="run-1", claim_id="c1", ttl_seconds=30, now=100.0
            )
            self.assertTrue(first["ok"])
            concurrent = DUR.claim_run(
                db, project_id="p1", run_id="run-1", claim_id="c2", ttl_seconds=30, now=105.0
            )
            self.assertEqual(concurrent["code"], "CLAIM_ACTIVE")
            DUR.start_step(
                db, project_id="p1", run_id="run-1", step_key="step-1", claim_id="c1", now=101.0
            )
            recovered = DUR.recover_run(db, project_id="p1", run_id="run-1", now=200.0)
            self.assertEqual(recovered["code"], "UNKNOWN_OUTCOME")
            self.assertEqual(recovered["run"]["state"], "unknown_outcome")
            self.assertEqual(recovered["run"]["steps"]["step-1"]["state"], "unknown_outcome")
            blocked = DUR.claim_run(db, project_id="p1", run_id="run-1", claim_id="c2", now=201.0)
            self.assertEqual(blocked["code"], "UNKNOWN_OUTCOME_BLOCKED")
            reconciled = DUR.reconcile_run(
                db,
                project_id="p1",
                run_id="run-1",
                step_key="step-1",
                resolution="no_effect",
                now=202.0,
            )
            self.assertEqual(reconciled["run"]["state"], "planned")
            self.assertEqual(reconciled["run"]["steps"]["step-1"]["state"], "pending")
            new_claim = DUR.claim_run(db, project_id="p1", run_id="run-1", claim_id="c2", now=203.0)
            self.assertTrue(new_claim["ok"])
            stale = DUR.record_effect(
                db,
                project_id="p1",
                run_id="run-1",
                step_key="step-1",
                claim_id="c1",
                result="old",
                now=204.0,
            )
            self.assertEqual(stale["code"], "STALE_CLAIM")
            fresh_start = DUR.start_step(
                db, project_id="p1", run_id="run-1", step_key="step-1", claim_id="c2", now=205.0
            )
            self.assertTrue(fresh_start["ok"])
            stale_start = DUR.start_step(
                db, project_id="p1", run_id="run-1", step_key="step-1", claim_id="c1", now=206.0
            )
            self.assertEqual(stale_start["code"], "STALE_CLAIM")

    def test_effect_recorded_before_crash_provider_interruption_and_reconcile(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "log.db"
            self._create(db)
            DUR.claim_run(
                db, project_id="p1", run_id="run-1", claim_id="c1", ttl_seconds=30, now=100.0
            )
            DUR.start_step(
                db, project_id="p1", run_id="run-1", step_key="step-1", claim_id="c1", now=101.0
            )
            recorded = DUR.record_effect(
                db,
                project_id="p1",
                run_id="run-1",
                step_key="step-1",
                claim_id="c1",
                result="effect-result",
                now=102.0,
            )
            self.assertEqual(recorded["state"], "effect_recorded")
            recovers = DUR.recover_run(db, project_id="p1", run_id="run-1", now=500.0)
            self.assertEqual(recovers["code"], "RECOVERED_RECORDED_EFFECTS")
            self.assertEqual(recovers["run"]["state"], "committed")
            self.assertEqual(recovers["run"]["steps"]["step-1"]["effect_result"], "effect-result")

            self._create(db, run_id="interrupt")
            DUR.claim_run(db, project_id="p1", run_id="interrupt", claim_id="c1", now=100.0)
            DUR.start_step(
                db, project_id="p1", run_id="interrupt", step_key="step-1", claim_id="c1", now=101.0
            )
            interrupted = DUR.interrupt_run(
                db,
                project_id="p1",
                run_id="interrupt",
                claim_id="c1",
                reason="provider timeout",
                now=102.0,
            )
            self.assertEqual(interrupted["code"], "UNKNOWN_OUTCOME")
            no_start = DUR.interrupt_run(
                db,
                project_id="p1",
                run_id="interrupt",
                claim_id="c1",
                reason="again",
                now=103.0,
            )
            self.assertFalse(no_start["ok"])
            wrong_step = DUR.reconcile_run(
                db,
                project_id="p1",
                run_id="interrupt",
                step_key="missing",
                resolution="no_effect",
            )
            self.assertEqual(wrong_step["code"], "STEP_NOT_UNKNOWN")
            confirmed = DUR.reconcile_run(
                db,
                project_id="p1",
                run_id="interrupt",
                step_key="step-1",
                resolution="effect_confirmed",
                result="confirmed-result",
                now=104.0,
            )
            self.assertEqual(confirmed["run"]["state"], "committed")
            self.assertEqual(
                confirmed["run"]["steps"]["step-1"]["effect_result"], "confirmed-result"
            )
            not_unknown = DUR.reconcile_run(
                db,
                project_id="p1",
                run_id="interrupt",
                step_key="step-1",
                resolution="no_effect",
            )
            self.assertEqual(not_unknown["code"], "NOT_UNKNOWN_OUTCOME")

    def test_idempotency_lookup_and_idempotent_retry_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "log.db"
            self._create(
                db,
                run_id="lookup-run",
                steps=[DUR.DurableStep("step-1", idempotency_key="lookup-key")],
            )
            DUR.claim_run(db, project_id="p1", run_id="lookup-run", claim_id="c1", now=100.0)
            DUR.start_step(
                db,
                project_id="p1",
                run_id="lookup-run",
                step_key="step-1",
                claim_id="c1",
                now=101.0,
            )
            DUR.interrupt_run(db, project_id="p1", run_id="lookup-run", claim_id="c1", now=102.0)
            missing_lookup = DUR.reconcile_run(
                db,
                project_id="p1",
                run_id="lookup-run",
                step_key="step-1",
                resolution="idempotency",
                external_lookup=lambda _key: None,
                now=103.0,
            )
            self.assertEqual(missing_lookup["resolution"], "no_effect")
            self.assertEqual(missing_lookup["idempotency_key"], "lookup-key")
            self.assertEqual(missing_lookup["run"]["state"], "planned")
            no_lookup = DUR.reconcile_run(
                db,
                project_id="p1",
                run_id="lookup-run",
                step_key="step-1",
                resolution="idempotency",
            )
            self.assertEqual(no_lookup["code"], "NOT_UNKNOWN_OUTCOME")

            self._create(
                db,
                run_id="idem-retry",
                steps=[DUR.DurableStep("step-1", idempotency_key="retry-key", idempotent=True)],
            )
            DUR.claim_run(
                db, project_id="p1", run_id="idem-retry", claim_id="c2", ttl_seconds=30, now=100.0
            )
            DUR.start_step(
                db,
                project_id="p1",
                run_id="idem-retry",
                step_key="step-1",
                claim_id="c2",
                now=101.0,
            )
            recovered = DUR.recover_run(db, project_id="p1", run_id="idem-retry", now=200.0)
            self.assertEqual(recovered["code"], "RECOVERED_IDEMPOTENT_RETRY")
            self.assertEqual(recovered["run"]["state"], "planned")
            self.assertEqual(recovered["run"]["steps"]["step-1"]["state"], "pending")
            re_claim = DUR.claim_run(
                db, project_id="p1", run_id="idem-retry", claim_id="c3", now=201.0
            )
            self.assertTrue(re_claim["ok"])
            DUR.start_step(
                db,
                project_id="p1",
                run_id="idem-retry",
                step_key="step-1",
                claim_id="c3",
                now=202.0,
            )
            DUR.record_effect(
                db,
                project_id="p1",
                run_id="idem-retry",
                step_key="step-1",
                claim_id="c3",
                result="retry-ok",
                now=203.0,
            )
            done = DUR.commit_step(
                db,
                project_id="p1",
                run_id="idem-retry",
                step_key="step-1",
                claim_id="c3",
                now=204.0,
            )
            self.assertEqual(done["run"]["state"], "committed")

    def test_corruption_and_cancel(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "log.db"
            self._create(db, run_id="cancel-plain")
            cancelled = DUR.cancel_run(db, project_id="p1", run_id="cancel-plain", now=101.0)
            self.assertEqual(cancelled["run"]["state"], "cancelled")
            self.assertEqual(
                DUR.claim_run(db, project_id="p1", run_id="cancel-plain", claim_id="c").get("code"),
                "TERMINAL",
            )
            self._create(db, run_id="cancel-started")
            DUR.claim_run(db, project_id="p1", run_id="cancel-started", claim_id="c1", now=100.0)
            DUR.start_step(
                db,
                project_id="p1",
                run_id="cancel-started",
                step_key="step-1",
                claim_id="c1",
                now=101.0,
            )
            unsafe_cancel = DUR.cancel_run(db, project_id="p1", run_id="cancel-started", now=102.0)
            self.assertEqual(unsafe_cancel["code"], "IN_FLIGHT_EFFECT_RECOVERY_REQUIRED")
            DUR.interrupt_run(
                db,
                project_id="p1",
                run_id="cancel-started",
                claim_id="c1",
                reason="interrupted",
                now=103.0,
            )
            blocked_cancel = DUR.cancel_run(db, project_id="p1", run_id="cancel-started", now=104.0)
            self.assertEqual(blocked_cancel["code"], "UNKNOWN_OUTCOME_BLOCKED")

            self._create(db, run_id="corrupt")
            conn = sqlite3.connect(db)
            try:
                conn.execute("UPDATE durable_runs SET state = 'garbage' WHERE run_id = 'corrupt'")
                conn.commit()
            finally:
                conn.close()
            observed = DUR.get_run(db, project_id="p1", run_id="corrupt")
            self.assertTrue(observed["corrupt"])
            recovered = DUR.recover_run(db, project_id="p1", run_id="corrupt")
            self.assertEqual(recovered["code"], "CORRUPT_RECORD")
            claimed = DUR.claim_run(db, project_id="p1", run_id="corrupt", claim_id="c")
            self.assertEqual(claimed["code"], "CORRUPT_RECORD")
            self.assertEqual(
                DUR.cancel_run(db, project_id="p1", run_id="corrupt")["code"],
                "CORRUPT_RECORD",
            )
            self.assertEqual(
                DUR.reconcile_run(
                    db,
                    project_id="p1",
                    run_id="corrupt",
                    step_key="step-1",
                    resolution="no_effect",
                )["code"],
                "CORRUPT_RECORD",
            )
            with self.assertRaises(ValueError):
                self._create(db, run_id="bad", steps=[])
            with self.assertRaises(ValueError):
                self._create(db, run_id="dup", steps=[DUR.DurableStep("a"), DUR.DurableStep("a")])

    def test_backup_migration_and_restore_in_disposable_db(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            old_db = base / "old.db"
            from agent_foundry.logging_db import SCHEMA_VERSION, init_db, log_execution

            init_db(old_db)
            log_execution(
                old_db,
                skill_id="s",
                prompt="keep-me",
                output="ok",
                tokens_used=1,
                duration_seconds=0.01,
                success=True,
            )
            conn = sqlite3.connect(old_db)
            try:
                conn.executescript(
                    "DROP TABLE durable_runs;"
                    "DROP TABLE durable_steps;"
                    "DROP TABLE audit_entries;"
                    "DROP TABLE audit_meta;"
                    "UPDATE schema_meta SET value='10' WHERE key='schema_version';"
                )
                conn.commit()
            finally:
                conn.close()
            backup = base / "backup.db"
            DUR.backup_database(old_db, backup)
            restored = base / "restored.db"
            DUR.restore_database(backup, restored)
            restored_conn = sqlite3.connect(restored)
            try:
                tables = {
                    row[0]
                    for row in restored_conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
                self.assertNotIn("durable_runs", tables)
                self.assertEqual(
                    restored_conn.execute("SELECT prompt FROM executions").fetchone()[0],
                    "keep-me",
                )
            finally:
                restored_conn.close()
            init_db(old_db)
            migrated = sqlite3.connect(old_db)
            try:
                version = migrated.execute(
                    "SELECT value FROM schema_meta WHERE key='schema_version'"
                ).fetchone()[0]
                self.assertEqual(int(version), SCHEMA_VERSION)
                self.assertEqual(
                    migrated.execute("SELECT prompt FROM executions").fetchone()[0],
                    "keep-me",
                )
                tables = {
                    row[0]
                    for row in migrated.execute("SELECT name FROM sqlite_master WHERE type='table'")
                }
                self.assertIn("durable_runs", tables)
                self.assertIn("audit_entries", tables)
            finally:
                migrated.close()


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.key1 = b"k" * 32
        self.key2 = b"z" * 32

    def _decision(self, root: Path, effect: str = "read", value: str = "file"):
        scope = GOV.ExecutionScope(
            identity="audit-tester",
            project_roots=(str(root),),
            allowed_effects=frozenset(GOV.EFFECTS),
            budget_tokens=100,
        )
        return GOV.authorize_action(scope, effect, value)

    def test_append_verify_redaction_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            db = root / "audit.db"
            secret = "sk-ant-SYNTHETIC-AUDIT-SECRET-1234567890"
            first = AUD.append_decision(
                db,
                self._decision(root),
                key_id="k1",
                key=self.key1,
                detail=f"detail includes {secret}",
                now=100.0,
            )
            self.assertEqual(first["sequence"], 1)
            self.assertNotIn(secret, json.dumps(first))
            verify = AUD.verify_audit_chain(db, keys={"k1": self.key1})
            self.assertTrue(verify["ok"])
            self.assertEqual(verify["checked"], 1)
            raw = sqlite3.connect(db)
            try:
                stored = raw.execute("SELECT redacted_detail FROM audit_entries").fetchone()[0]
                self.assertNotIn(secret, stored)
                self.assertIn("[REDACTED]", stored)
                raw.execute(
                    "UPDATE audit_entries SET redacted_value = 'tampered' WHERE sequence = 1"
                )
                raw.commit()
            finally:
                raw.close()
            broken = AUD.verify_audit_chain(db, keys={"k1": self.key1})
            self.assertFalse(broken["ok"])
            self.assertIn("TAMPERED", broken["errors"])
            self.assertEqual(broken["first_bad_sequence"], 1)
            self.assertEqual(
                AUD.verify_audit_chain(root / "missing.db", keys={"k1": self.key1})["ok"], False
            )

    def test_governed_authorize_and_audit_unavailable_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            db = root / "audit.db"
            scope = GOV.ExecutionScope(
                identity="audit-tester",
                project_roots=(str(root),),
                allowed_effects=frozenset(GOV.EFFECTS),
                budget_tokens=100,
            )
            allowed = AUD.governed_authorize(
                db,
                scope,
                "write",
                "notes.txt",
                key_id="k1",
                key=self.key1,
                detail="write notes",
            )
            self.assertTrue(allowed["allowed"])
            self.assertTrue(allowed["audit_written"])
            denied = AUD.governed_authorize(
                db,
                scope,
                "write",
                "../escape.txt",
                key_id="k1",
                key=self.key1,
            )
            self.assertFalse(denied["allowed"])
            self.assertTrue(denied["audit_written"])
            verify = AUD.verify_audit_chain(db, keys={"k1": self.key1})
            self.assertTrue(verify["ok"])
            self.assertEqual(verify["checked"], 2)

            # Point audit database at a directory so writes fail deterministically.
            unavailable = root / "not-a-db"
            unavailable.mkdir()
            blocked = AUD.governed_authorize(
                unavailable, scope, "write", "notes.txt", key_id="k1", key=self.key1
            )
            self.assertFalse(blocked["allowed"])
            self.assertEqual(blocked["code"], "AUDIT_UNAVAILABLE")
            self.assertFalse(blocked["audit_written"])
            read_allowed = AUD.governed_authorize(
                unavailable, scope, "read", "notes.txt", key_id="k1", key=self.key1
            )
            self.assertTrue(read_allowed["allowed"])
            self.assertFalse(read_allowed["audit_written"])
            no_audit = AUD.governed_authorize(
                unavailable,
                scope,
                "write",
                "notes.txt",
                key_id="k1",
                key=self.key1,
                audit_required=False,
            )
            self.assertTrue(no_audit["allowed"])
            self.assertFalse(no_audit["audit_written"])

    def test_key_rotation_revocation_and_bounded_retention(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            db = root / "audit.db"
            decision = self._decision(root)
            for _ in range(2):
                AUD.append_decision(db, decision, key_id="k1", key=self.key1)
            for _ in range(2):
                AUD.append_decision(db, decision, key_id="k2", key=self.key2)
            rotated = AUD.verify_audit_chain(db, keys={"k1": self.key1, "k2": self.key2})
            self.assertTrue(rotated["ok"])
            self.assertEqual(rotated["checked"], 4)
            unknown = AUD.verify_audit_chain(db, keys={"k2": self.key2})
            self.assertFalse(unknown["ok"])
            self.assertIn("UNKNOWN_KEY", unknown["errors"])
            revoked = AUD.verify_audit_chain(
                db, keys={"k1": self.key1, "k2": self.key2}, revoked=frozenset({"k1"})
            )
            self.assertFalse(revoked["ok"])
            self.assertIn("KEY_REVOKED", revoked["errors"])
            wrong = AUD.verify_audit_chain(db, keys={"k1": b"x" * 32, "k2": self.key2})
            self.assertIn("TAMPERED", wrong["errors"])
            with self.assertRaises(AUD.AuditError):
                AUD.append_decision(db, decision, key_id="short", key=b"short")

            pruned = AUD.prune_audit(db, max_entries=2, key_id="k2", key=self.key2)
            self.assertEqual(pruned["deleted"], 2)
            self.assertEqual(pruned["remaining"], 2)
            verified_pruned = AUD.verify_audit_chain(db, keys={"k1": self.key1, "k2": self.key2})
            self.assertTrue(verified_pruned["ok"])
            self.assertEqual(verified_pruned["checked"], 2)
            AUD.append_decision(db, decision, key_id="k2", key=self.key2)
            after_append = AUD.verify_audit_chain(db, keys={"k1": self.key1, "k2": self.key2})
            self.assertTrue(after_append["ok"])
            self.assertEqual(after_append["checked"], 3)
            pruned_all = AUD.prune_audit(db, max_entries=0, key_id="k2", key=self.key2)
            self.assertEqual(pruned_all["remaining"], 0)
            empty_verify = AUD.verify_audit_chain(db, keys={"k1": self.key1, "k2": self.key2})
            self.assertTrue(empty_verify["ok"])
            self.assertEqual(empty_verify["checked"], 0)
            AUD.append_decision(db, decision, key_id="k2", key=self.key2)
            after_empty = AUD.verify_audit_chain(db, keys={"k2": self.key2})
            self.assertTrue(after_empty["ok"])
            self.assertEqual(after_empty["checked"], 1)

    def test_tail_truncation_empty_schema_revocation_and_artifact(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            missing = root / "missing.db"
            self.assertIn(
                "AUDIT_DB_MISSING",
                AUD.verify_audit_chain(missing, keys={"k1": self.key1})["errors"],
            )
            empty = root / "empty.db"
            sqlite3.connect(empty).close()
            self.assertIn(
                "AUDIT_SCHEMA_MISSING",
                AUD.verify_audit_chain(empty, keys={"k1": self.key1})["errors"],
            )
            from agent_foundry.logging_db import init_db

            fresh = root / "fresh.db"
            init_db(fresh)
            self.assertIn(
                "AUDIT_EMPTY",
                AUD.verify_audit_chain(fresh, keys={"k1": self.key1})["errors"],
            )
            db = root / "audit.db"
            decision = self._decision(root)
            for _ in range(4):
                AUD.append_decision(db, decision, key_id="k1", key=self.key1, now=100.0)
            self.assertTrue(AUD.verify_audit_chain(db, keys={"k1": self.key1})["ok"])
            conn = sqlite3.connect(db)
            try:
                conn.execute("DELETE FROM audit_entries WHERE sequence > 2")
                conn.commit()
            finally:
                conn.close()
            truncated = AUD.verify_audit_chain(db, keys={"k1": self.key1})
            self.assertFalse(truncated["ok"])
            self.assertIn("TAIL_TRUNCATED", truncated["errors"])
            conn = sqlite3.connect(db)
            try:
                conn.execute("DELETE FROM audit_entries")
                conn.commit()
            finally:
                conn.close()
            wiped = AUD.verify_audit_chain(db, keys={"k1": self.key1})
            self.assertFalse(wiped["ok"])
            self.assertIn("TAIL_TRUNCATED", wiped["errors"])

            front_db = root / "front.db"
            for _ in range(3):
                AUD.append_decision(front_db, decision, key_id="k1", key=self.key1)
            conn = sqlite3.connect(front_db)
            try:
                row = conn.execute(
                    "SELECT sequence, prev_hmac FROM audit_entries WHERE sequence = 3"
                ).fetchone()
                conn.execute("DELETE FROM audit_entries WHERE sequence < 3")
                conn.execute(
                    "UPDATE audit_meta SET value = ? WHERE key = 'audit_anchor_hmac'",
                    (row[1],),
                )
                conn.execute(
                    "UPDATE audit_meta SET value = ? WHERE key = 'audit_anchor_sequence'",
                    (str(row[0] - 1),),
                )
                conn.commit()
            finally:
                conn.close()
            forged_front = AUD.verify_audit_chain(front_db, keys={"k1": self.key1})
            self.assertFalse(forged_front["ok"])
            self.assertIn("META_TAMPERED", forged_front["errors"])

            rotation_db = root / "rotation.db"
            AUD.append_decision(rotation_db, decision, key_id="k1", key=self.key1)
            AUD.append_decision(rotation_db, decision, key_id="k2", key=self.key2)
            AUD.revoke_audit_key(
                rotation_db,
                key_id_to_revoke="k1",
                signer_key_id="k2",
                signer_key=self.key2,
            )
            revoked = AUD.verify_audit_chain(rotation_db, keys={"k1": self.key1, "k2": self.key2})
            self.assertFalse(revoked["ok"])
            self.assertIn("KEY_REVOKED", revoked["errors"])
            with self.assertRaises(AUD.AuditError):
                AUD.append_decision(rotation_db, decision, key_id="k1", key=self.key1)
            with self.assertRaises(AUD.AuditError):
                AUD.prune_audit(rotation_db, max_entries=1, key_id="k1", key=self.key1)

            from agent_foundry import attest

            skill_root = root / "installed"
            (skill_root / "alpha").mkdir(parents=True)
            (skill_root / "alpha" / "SKILL.md").write_text(
                "---\nname: alpha\ndescription: fixture\n---\nbody\n", encoding="utf-8"
            )
            manifest_path = skill_root / ".agent-foundry-installed.json"
            key_path = root / ".attest-key"
            attest.attest_root(skill_root, manifest_path, key_path)
            good = AUD.verify_local_artifact(manifest_path, key_path, root=skill_root)
            self.assertTrue(good["ok"])
            self.assertTrue(good["local_hmac_only"])
            self.assertFalse(good["publisher_authenticated"])
            (skill_root / "alpha" / "SKILL.md").write_text("tampered\n", encoding="utf-8")
            bad = AUD.verify_local_artifact(manifest_path, key_path, root=skill_root)
            self.assertFalse(bad["ok"])

    def test_governed_authorize_timestamps_not_epoch(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            db = root / "audit.db"
            scope = GOV.ExecutionScope(
                identity="audit-tester",
                project_roots=(str(root),),
                allowed_effects=frozenset(GOV.EFFECTS),
                budget_tokens=100,
                deadline=1.0,
            )
            expired = AUD.governed_authorize(
                db, scope, "read", "notes.txt", key_id="k1", key=self.key1
            )
            self.assertFalse(expired["allowed"])
            self.assertEqual(expired["decision_detail"]["code"], "DEADLINE_EXCEEDED")
            conn = sqlite3.connect(db)
            try:
                timestamp = conn.execute("SELECT timestamp FROM audit_entries").fetchone()[0]
            finally:
                conn.close()
            self.assertFalse(timestamp.startswith("1970"))


if __name__ == "__main__":
    unittest.main()
