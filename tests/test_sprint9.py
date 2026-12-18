"""Sprint 9 tests: work map, UX helpers and distribution validation."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_foundry import distribution as DIST
from agent_foundry import ux as UX
from agent_foundry import work_map as WM


class WorkMapTests(unittest.TestCase):
    def test_allowlist_redaction_terminal_and_html_escape(self):
        secret = "sk-ant-SYNTHETIC-WORKMAP-SECRET-1234567890"
        workmap = WM.WorkMap(max_events=10)
        event = workmap.record(
            "tool",
            {
                "tool": f"echo {secret}",
                "status": "ok",
                "unknown_secret": secret,
                "message": "line1\nline2\x1b[31mred<script>alert(1)</script>",
            },
            actor="agent\x1b[2J",
            timestamp=100.0,
        )
        assert event is not None
        self.assertNotIn("unknown_secret", event.payload)
        self.assertIn("unknown_secret", event.dropped_unknown_fields)
        exported = json.dumps(workmap.export_events())
        self.assertNotIn(secret, exported)
        self.assertIn("[REDACTED]", exported)
        ansi_secret = "sk-ant-SYNTHETIC-ANSIADJ-1234567890"
        workmap.record(
            "tool",
            {
                "message": f"\x1b[31m{ansi_secret}",
                f"key-{ansi_secret}": "value",
            },
            actor=f"\x1b[31m{ansi_secret}",
            timestamp=101.0,
        )
        exported = json.dumps(workmap.export_events())
        self.assertNotIn(ansi_secret, exported)
        self.assertNotIn(ansi_secret, workmap.render_html())
        self.assertNotIn(ansi_secret, workmap.render_terminal())
        exported_list = workmap.export_events()
        exported_list[0]["payload"]["message"] = "changed"
        self.assertNotEqual(workmap.export_events()[0]["payload"].get("message"), "changed")
        with self.assertRaises(TypeError):
            workmap.events[0].payload["message"] = "mutated"  # type: ignore[index]
        terminal = workmap.render_terminal()
        self.assertNotIn("\x1b", terminal)
        self.assertNotIn(secret, terminal)
        self.assertIn("\\n", terminal)
        html = workmap.render_html()
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn(secret, html)
        self.assertIn("<!doctype html>", html)

        nested_secret = "sk-ant-SYNTHETIC-NESTEDKEY-1234567890"
        workmap.record(
            "router",
            {
                "router_decision": {
                    nested_secret: "value",
                    "safe": {"inner": "ok"},
                }
            },
            timestamp=102.0,
        )
        nested_export = json.dumps(workmap.export_events())
        self.assertNotIn(nested_secret, nested_export)
        nested_terminal = workmap.render_terminal()
        self.assertNotIn(nested_secret, nested_terminal)
        self.assertIn("inner", nested_terminal)

    def test_bounds_retention_renderer_isolation_and_adapters(self):
        workmap = WM.WorkMap(max_events=2, max_age_seconds=10.0)
        for index in range(3):
            workmap.record("signal", {"queue_depth": index}, timestamp=100.0 + index)
        self.assertEqual(len(workmap.events), 2)
        self.assertEqual(workmap.dropped, 1)
        self.assertEqual([event.payload["queue_depth"] for event in workmap.events], [1, 2])
        removed = workmap.enforce_retention(now=200.0)
        self.assertEqual(removed, 2)
        self.assertEqual(workmap.events, ())

        failures: list[int] = []

        def broken_renderer(_event):
            failures.append(1)
            raise RuntimeError("renderer crashed")

        bounded = WM.WorkMap(max_events=5)
        for index in range(4):
            event = bounded.record(
                "router",
                {"router_decision": "skill"},
                timestamp=100.0 + index,
                renderer=broken_renderer,
            )
            self.assertIsNotNone(event)
        self.assertTrue(bounded.flush_renderer())
        self.assertEqual(len(failures), 3)
        self.assertEqual(bounded.renderer_failures, 3)
        self.assertTrue(bounded.renderer_disabled)
        self.assertEqual(len(bounded.events), 4)
        bounded.reset_renderer()
        self.assertFalse(bounded.renderer_disabled)

        gate = threading.Event()

        def slow_renderer(_event):
            gate.wait(timeout=2.0)

        slow_map = WM.WorkMap(max_events=200)
        for index in range(100):
            slow_map.record("signal", {"queue_depth": index}, renderer=slow_renderer)
        self.assertGreater(slow_map.renderer_backpressure_drops, 0)
        gate.set()
        self.assertTrue(slow_map.flush_renderer())

        adapter_map = WM.WorkMap(max_events=10)
        foundry_event = adapter_map.ingest(
            "foundry",
            {"step": "skill", "skill_id": "alpha", "tokens": 5, "secret_field": "x"},
            timestamp=100.0,
        )
        assert foundry_event is not None
        self.assertEqual(foundry_event.event_type, "skill")
        self.assertEqual(foundry_event.payload["skill_id"], "alpha")
        self.assertNotIn("secret_field", foundry_event.payload)
        harness_event = adapter_map.ingest(
            "harness",
            {"kind": "tool_call", "host": "claude-code", "fields": {"tool": "read"}},
            timestamp=101.0,
        )
        assert harness_event is not None
        self.assertEqual(harness_event.event_type, "tool")
        self.assertEqual(harness_event.actor, "claude-code")
        generic_event = adapter_map.ingest(
            "generic", {"event_type": "concurrency", "payload": {"queue_depth": 2}}
        )
        assert generic_event is not None
        self.assertEqual(generic_event.event_type, "concurrency")
        with self.assertRaises(ValueError):
            adapter_map.ingest("unknown", {})
        with self.assertRaises(ValueError):
            bounded.record("not-a-type", {})
        with self.assertRaises(ValueError):
            WM.WorkMap(max_events=0)
        out_of_order = WM.WorkMap(max_events=5, max_age_seconds=10.0)
        out_of_order.record("signal", {"message": "future"}, timestamp=1000.0)
        out_of_order.record("signal", {"message": "stale"}, timestamp=100.0)
        removed_stale = out_of_order.enforce_retention(now=200.0)
        self.assertEqual(removed_stale, 1)
        self.assertEqual([event.payload["message"] for event in out_of_order.events], ["future"])
        unknown_ingest = adapter_map.ingest(
            "generic",
            {"event_type": "signal", "payload": {"ok": 1, "sk-ant-SYNTHETIC-KEYNAME-12345": 2}},
        )
        assert unknown_ingest is not None
        self.assertTrue(unknown_ingest.dropped_unknown_fields)
        self.assertNotIn("SYNTHETIC-KEYNAME", json.dumps(adapter_map.export_events()))

    def test_replay_first_divergence_and_selection_interpretation(self):
        events = [
            {
                "sequence": 1,
                "timestamp": 10.0,
                "event_type": "router",
                "actor": "foundry",
                "payload": {"status": "ok"},
            },
            {
                "sequence": 2,
                "timestamp": 11.0,
                "event_type": "skill",
                "actor": "foundry",
                "payload": {"skill_id": "alpha"},
            },
        ]
        first = WM.replay(events)
        second = WM.replay(list(reversed(events)))
        self.assertEqual(first, second)
        self.assertIsNone(WM.first_divergence(first, second))
        modified = [dict(first[0]), dict(first[1])]
        modified[1] = {**modified[1], "payload": {"skill_id": "beta"}}
        divergence = WM.first_divergence(first, modified)
        self.assertIsNotNone(divergence)
        assert divergence is not None
        self.assertEqual(divergence.index, 1)
        self.assertEqual(divergence.field, "payload")
        shorter = WM.first_divergence(first, first[:1])
        assert shorter is not None
        self.assertEqual(shorter.field, "event")
        missing_key = WM.first_divergence([{"a": None}], [{}])
        assert missing_key is not None
        self.assertEqual(missing_key.field, "a")
        with self.assertRaises(ValueError):
            WM.replay([{"event_type": "bogus"}])
        sanitized_replay = WM.replay(
            [
                {
                    "event_type": "signal",
                    "actor": "\x1b[31msk-ant-SYNTHETIC-REPLAY-1234567",
                    "adapter": "sk-ant-SYNTHETIC-ADAPTER-1234567",
                }
            ]
        )
        self.assertNotIn("SYNTHETIC-REPLAY", json.dumps(sanitized_replay))
        self.assertNotIn("SYNTHETIC-ADAPTER", json.dumps(sanitized_replay))

        unavailable = WM.interpret_selection("alpha", body_observed=None)
        self.assertEqual(unavailable.status, "unavailable")
        self.assertFalse(unavailable.description_trap_proven)
        not_observed = WM.interpret_selection("alpha", body_observed=False, confidence_value=0.7)
        self.assertEqual(not_observed.status, "selected_body_not_observed")
        self.assertFalse(not_observed.description_trap_proven)
        self.assertIn("not proof of Description Trap", not_observed.note)
        self.assertIn("heuristic", not_observed.confidence_label)
        observed = WM.interpret_selection("alpha", body_observed=True)
        self.assertEqual(observed.status, "body_observed")
        self.assertFalse(observed.description_trap_proven)
        with self.assertRaises(ValueError):
            WM.interpret_selection(
                "alpha", body_observed=True, confidence_value=0.8, confidence_calibrated=True
            )
        with self.assertRaises(ValueError):
            WM.interpret_selection("alpha", body_observed=True, confidence_calibrated=True)
        for invalid in (float("nan"), 5.0, -1.0, True):
            with self.assertRaises(ValueError):
                WM.interpret_selection("alpha", body_observed=True, confidence_value=invalid)


class UxTests(unittest.TestCase):
    def test_error_formatting_redacts_secrets_and_control_codes(self):
        secret = "sk-ant-SYNTHETIC-UX-SECRET-1234567890"
        text = UX.format_error(
            "E_TEST",
            f"bad value {secret} \x1b[31mred",
            hint="Check config.toml",
            docs_path="docs/configuration.md",
            retryable=True,
        )
        self.assertIn("Error [E_TEST]:", text)
        self.assertIn("Hint: Check config.toml", text)
        self.assertIn("Docs: docs/configuration.md", text)
        self.assertIn("Retryable: yes", text)
        self.assertNotIn(secret, text)
        self.assertNotIn("\x1b", text)
        self.assertIn("[REDACTED]", text)
        forged = UX.format_error("E", "ok\nRetryable: yes")
        retry_lines = [line for line in forged.splitlines() if line.startswith("Retryable:")]
        self.assertEqual(retry_lines, ["Retryable: no"])
        self.assertEqual(len(forged.splitlines()), 2)
        with self.assertRaises(ValueError):
            UX.format_error("", "message")
        x_secret = "sk-ant-SYNTHETIC-UX-FIELD-1234567890"
        explained_bad = UX.explain_routing(
            {
                "strategy": f"\x1b[31m{x_secret}",
                "reason_codes": [x_secret],
                "diagnostics": [f"\x1b[31m{x_secret}"],
                "planning_source": x_secret,
            },
            requested_skill=x_secret,
            body_observed=False,
            confidence_value=0.5,
        )
        self.assertNotIn(x_secret, json.dumps(explained_bad))
        self.assertNotIn("\x1b", json.dumps(explained_bad))
        dry = UX.dry_run_plan("read file", allowed_effects=(x_secret,))
        self.assertNotIn(x_secret, json.dumps(dry))

    def test_routing_explanation_dry_run_and_offline_guidance(self):
        decision = {
            "strategy": "plan_execute",
            "extra_call_budget": 1,
            "reason_codes": ["assessment:plan_execute", "high-risk"],
            "diagnostics": ["HOST_CAPABILITY_FALLBACK:agents"],
            "fallback_used": True,
            "planning_source": "foundry",
        }
        explanation = UX.explain_routing(
            decision,
            requested_skill="alpha",
            body_observed=False,
            confidence_value=0.5,
        )
        self.assertEqual(explanation["strategy"], "plan_execute")
        self.assertIn("not proof of Description Trap", explanation["text"])
        self.assertIn("heuristic", explanation["text"])
        self.assertIn("HOST_CAPABILITY_FALLBACK:agents", explanation["text"])

        with patch("socket.socket", side_effect=AssertionError("network call attempted")):
            plan = UX.dry_run_plan(
                "Fix the typo in README docs",
                budget_tokens=0,
                allowed_effects=("read",),
            )
            guidance = UX.offline_mode_guidance()
        self.assertTrue(plan["dry_run"])
        self.assertFalse(plan["executed"])
        self.assertEqual(plan["permissions"], ["read"])
        self.assertIn("routing", plan)
        self.assertIn("prompt_sha256", plan)
        self.assertTrue(guidance["offline_capable"])
        self.assertFalse(guidance["network_required"])
        self.assertFalse(guidance["model_calls_required"])


class DistributionTests(unittest.TestCase):
    def _fixture(self, root: Path) -> None:
        (root / "docs").mkdir(parents=True, exist_ok=True)
        for relative in DIST.REQUIRED_DOCS:
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            content = "content\n"
            if relative == "docs/releasing.md":
                content = (
                    "# Releasing\n\n## Migration and deprecation windows\n\n"
                    "Window policy.\n\n## Troubleshooting\n\nSteps.\n"
                )
            path.write_text(content, encoding="utf-8")
        (root / "package.json").write_text(
            json.dumps(
                {
                    "name": "@youcisla/agent-foundry",
                    "version": "1.2.3",
                    "description": "fixture",
                    "license": "MIT",
                    "repository": {"url": "https://github.com/youcisla/Youcisla-Swarm"},
                    "scripts": {},
                }
            ),
            encoding="utf-8",
        )
        (root / "pyproject.toml").write_text(
            '[project]\nname = "agent-foundry-runtime"\nversion = "1.2.3"\n',
            encoding="utf-8",
        )
        (root / "claude_code_plugin.json").write_text(
            json.dumps(
                {
                    "name": "agent-foundry",
                    "version": "1.2.3",
                    "license": "MIT",
                    "commands": {"/plan": "x", "/af": "y"},
                }
            ),
            encoding="utf-8",
        )
        (root / "server.json").write_text(
            json.dumps(
                {
                    "name": "io.github.youcisla/agent-foundry",
                    "version": "1.2.3",
                    "repository": {"url": "https://github.com/youcisla/Youcisla-Swarm"},
                    "packages": [
                        {
                            "registryType": "npm",
                            "identifier": "@youcisla/agent-foundry",
                            "version": "1.2.3",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

    def test_repository_manifest_validation_and_fixture_mutations(self):
        report = DIST.validate_local_distribution(Path(__file__).resolve().parent.parent)
        self.assertTrue(report.ok, report.issues)
        self.assertFalse(report.network_used)
        self.assertFalse(report.published)
        self.assertFalse(report.mandatory_telemetry)
        self.assertEqual(len(set(report.versions.values())), 1)
        self.assertTrue(report.package_name)
        self.assertTrue(report.mcp_name)
        self.assertTrue(report.plugin_name)

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._fixture(root)
            valid = DIST.validate_local_distribution(root)
            self.assertTrue(valid.ok, valid.issues)

            (root / "server.json").write_text(
                json.dumps(
                    {
                        "name": "io.github.youcisla/agent-foundry",
                        "version": "9.9.9",
                        "packages": [{"registryType": "npm"}],
                    }
                ),
                encoding="utf-8",
            )
            mismatch = DIST.validate_local_distribution(root)
            self.assertFalse(mismatch.ok)
            self.assertIn("VERSION_MISMATCH", {item["code"] for item in mismatch.issues})
            self._fixture(root)
            (root / "CHANGELOG.md").unlink()
            missing_doc = DIST.validate_local_distribution(root)
            self.assertIn("MISSING_DOC", {item["code"] for item in missing_doc.issues})
            self._fixture(root)
            package = json.loads((root / "package.json").read_text(encoding="utf-8"))
            package["scripts"] = {"postinstall": "telemetry-upload"}
            (root / "package.json").write_text(json.dumps(package), encoding="utf-8")
            telemetry = DIST.validate_local_distribution(root)
            self.assertIn("MANDATORY_TELEMETRY", {item["code"] for item in telemetry.issues})
            self._fixture(root)
            (root / "package.json").write_text("{bad json", encoding="utf-8")
            invalid = DIST.validate_local_distribution(root)
            self.assertIn("INVALID_JSON", {item["code"] for item in invalid.issues})
            self._fixture(root)
            plugin = json.loads((root / "claude_code_plugin.json").read_text(encoding="utf-8"))
            plugin["license"] = "Apache-2.0"
            (root / "claude_code_plugin.json").write_text(json.dumps(plugin), encoding="utf-8")
            license_mismatch = DIST.validate_local_distribution(root)
            self.assertIn("LICENSE_MISMATCH", {item["code"] for item in license_mismatch.issues})
            self._fixture(root)
            plugin = json.loads((root / "claude_code_plugin.json").read_text(encoding="utf-8"))
            plugin.pop("version")
            plugin.pop("license")
            (root / "claude_code_plugin.json").write_text(json.dumps(plugin), encoding="utf-8")
            server = json.loads((root / "server.json").read_text(encoding="utf-8"))
            server.pop("version")
            (root / "server.json").write_text(json.dumps(server), encoding="utf-8")
            self.assertIn(
                "MISSING_FIELD",
                {item["code"] for item in DIST.validate_local_distribution(root).issues},
            )
            self._fixture(root)
            package = json.loads((root / "package.json").read_text(encoding="utf-8"))
            package["license"] = "Proprietary"
            (root / "package.json").write_text(json.dumps(package), encoding="utf-8")
            self.assertIn(
                "LICENSE_MISMATCH",
                {item["code"] for item in DIST.validate_local_distribution(root).issues},
            )
            self._fixture(root)
            (root / "pyproject.toml").write_text('project = "not-a-table"\n', encoding="utf-8")
            self.assertIn(
                "INVALID_TOML",
                {item["code"] for item in DIST.validate_local_distribution(root).issues},
            )
            self._fixture(root)
            package = json.loads((root / "package.json").read_text(encoding="utf-8"))
            package["scripts"] = ["telemetry"]
            (root / "package.json").write_text(json.dumps(package), encoding="utf-8")
            codes = {item["code"] for item in DIST.validate_local_distribution(root).issues}
            self.assertIn("INVALID_FIELD", codes)
            self.assertIn("MANDATORY_TELEMETRY", codes)
            self._fixture(root)
            package = json.loads((root / "package.json").read_text(encoding="utf-8"))
            package["scripts"] = {"test": "echo telemetry disabled"}
            (root / "package.json").write_text(json.dumps(package), encoding="utf-8")
            self.assertTrue(DIST.validate_local_distribution(root).ok)
            self._fixture(root)
            server = json.loads((root / "server.json").read_text(encoding="utf-8"))
            server["name"] = "io.github.evil/other"
            (root / "server.json").write_text(json.dumps(server), encoding="utf-8")
            self.assertIn(
                "PACKAGE_ID_MISMATCH",
                {item["code"] for item in DIST.validate_local_distribution(root).issues},
            )
            self._fixture(root)
            server = json.loads((root / "server.json").read_text(encoding="utf-8"))
            server["packages"][0]["version"] = "9.9.9"
            (root / "server.json").write_text(json.dumps(server), encoding="utf-8")
            self.assertIn(
                "VERSION_MISMATCH",
                {item["code"] for item in DIST.validate_local_distribution(root).issues},
            )
            self._fixture(root)
            native = root / ".claude-plugin"
            native.mkdir()
            (native / "plugin.json").write_text(
                json.dumps(
                    {
                        "name": "agent-foundry",
                        "version": "9.9.9",
                        "license": "MIT",
                    }
                ),
                encoding="utf-8",
            )
            self.assertIn(
                "VERSION_MISMATCH",
                {item["code"] for item in DIST.validate_local_distribution(root).issues},
            )
            self._fixture(root)
            (root / "docs/releasing.md").write_text("# Releasing\n", encoding="utf-8")
            self.assertIn(
                "MISSING_DOC_SECTION",
                {item["code"] for item in DIST.validate_local_distribution(root).issues},
            )

    def test_init_config_preserves_existing_user_settings(self):
        from agent_foundry import config as CFG

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "config.toml"
            original = "[core]\ntoken_budget = 77\n"
            path.write_text(original, encoding="utf-8")
            with patch.object(CFG, "CONFIG_PATH", path):
                loaded = CFG.init_config(force=False)
                self.assertEqual(path.read_text(encoding="utf-8"), original)
                self.assertEqual(loaded.core.token_budget, 77)

    def test_publish_preconditions_default_deny(self):
        denied = DIST.publish_preconditions({})
        self.assertFalse(denied["allowed"])
        self.assertFalse(denied["published"])
        self.assertFalse(denied["network_used"])
        self.assertIn("RELEASE_ENABLED_NOT_TRUE", denied["reasons"])
        self.assertIn("EXPLICIT_AUTHORIZATION_REQUIRED", denied["reasons"])
        self.assertIn("RELEASE_STATE_NOT_CONFIRMED", denied["reasons"])
        self.assertIn("DISTRIBUTION_VALIDATION_REQUIRED", denied["reasons"])
        env_only = DIST.publish_preconditions({"RELEASE_ENABLED": "true"})
        self.assertFalse(env_only["allowed"])
        coerced = DIST.publish_preconditions(
            {"RELEASE_ENABLED": True},  # type: ignore[dict-item]
            explicit_authorization="false",  # type: ignore[arg-type]
            release_state_confirmed="no",  # type: ignore[arg-type]
            distribution_report_ok=True,
        )
        self.assertFalse(coerced["allowed"])
        allowed = DIST.publish_preconditions(
            {"RELEASE_ENABLED": "true"},
            explicit_authorization=True,
            release_state_confirmed=True,
            distribution_report_ok=True,
        )
        self.assertTrue(allowed["allowed"])
        self.assertFalse(allowed["published"])
        self.assertEqual(allowed["reasons"], [])


if __name__ == "__main__":
    unittest.main()
