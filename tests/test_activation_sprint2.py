"""S2-04 optional activation adapters and bootstrap tests."""

from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path

from agent_foundry import activation as ACT
from agent_foundry import capabilities as CAP
from agent_foundry.registry import LayeredSkillRegistry, RegistryLayer

ROOT = Path(__file__).resolve().parent.parent
SESSION_START = ROOT / "hooks" / "session-start.sh"


class ActivationMappingTests(unittest.TestCase):
    def test_action_mappings_native_and_cli_fallback(self):
        claude = ACT.action_mappings("claude-code")
        self.assertEqual(claude["plan"].interface, "native")
        self.assertEqual(claude["plan"].command, "/plan <prompt>")
        self.assertEqual(claude["execute"].interface, "native")
        self.assertEqual(claude["verify"].interface, "cli")
        self.assertEqual(ACT.native_actions("claude-code"), ("discover", "plan", "execute"))
        codex = ACT.action_mappings("codex")
        self.assertTrue(all(mapping.interface == "cli" for mapping in codex.values()))
        self.assertEqual(ACT.native_actions("codex"), ())
        unknown = ACT.action_mappings("not-a-real-harness")
        self.assertEqual(set(unknown), set(ACT.ACTION_NAMES))
        self.assertTrue(all(mapping.interface == "cli" for mapping in unknown.values()))
        for row in CAP.SUPPORT_MATRIX:
            self.assertEqual(set(ACT.action_mappings(row["harness"])), set(ACT.ACTION_NAMES))


class BootstrapTests(unittest.TestCase):
    def test_switch_and_bootstrap_overhead(self):
        self.assertTrue(ACT.bootstrap_enabled({}, {}))
        self.assertFalse(ACT.bootstrap_enabled({}, {ACT.BOOTSTRAP_ENV: "1"}))
        self.assertFalse(ACT.bootstrap_enabled({"activation": {"bootstrap": False}}, {}))
        self.assertFalse(ACT.bootstrap_enabled({"bootstrap_enabled": False}, {}))
        self.assertTrue(ACT.bootstrap_enabled({"activation": {"bootstrap": True}}, {}))
        compact = ACT.bootstrap_text(ROOT, mode="compact")
        full = ACT.bootstrap_text(ROOT, mode="full")
        self.assertIn("<agent-foundry>", compact)
        self.assertIn("anti-slop", compact)
        self.assertLessEqual(ACT.approximate_tokens(compact), ACT.BOOTSTRAP_TOKEN_CEILING_APPROX)
        self.assertGreater(len(full), len(compact))
        with self.assertRaises(FileNotFoundError):
            ACT.bootstrap_text(ROOT / "does-not-exist")

    def test_session_start_opt_out_is_a_clean_rollback(self):
        import shutil

        bash = shutil.which("bash")
        if not bash:
            self.skipTest("bash unavailable")
        enabled = subprocess.run(
            [bash, "hooks/session-start.sh"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
            env={**os.environ, ACT.BOOTSTRAP_ENV: "0"},
        )
        self.assertEqual(enabled.returncode, 0, enabled.stderr)
        self.assertIn("<agent-foundry>", enabled.stdout)
        disabled = subprocess.run(
            [bash, "hooks/session-start.sh"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
            env={**os.environ, ACT.BOOTSTRAP_ENV: "1"},
        )
        self.assertEqual(disabled.returncode, 0, disabled.stderr)
        self.assertEqual(disabled.stdout, "")


class HookMergeTests(unittest.TestCase):
    def test_merge_is_idempotent_and_preserves_third_party_hooks(self):
        settings = {
            "hooks": {
                "SessionStart": [
                    {
                        "matcher": "startup",
                        "hooks": [{"type": "command", "command": "other-plugin-hook"}],
                    }
                ],
                "Stop": [{"hooks": [{"type": "command", "command": "stop-hook"}]}],
            },
            "other_setting": True,
        }
        merged, changed = ACT.merge_hook_settings(settings, harness="claude-code")
        self.assertTrue(changed)
        self.assertIn(ACT.MANAGED_HOOK_MARKER, str(merged))
        self.assertIn("other-plugin-hook", str(merged))
        self.assertIn("stop-hook", str(merged))
        self.assertTrue(merged["other_setting"])
        self.assertEqual(
            len(merged["hooks"]["SessionStart"]), len(settings["hooks"]["SessionStart"]) + 1
        )
        again, changed_again = ACT.merge_hook_settings(merged, harness="claude-code")
        self.assertFalse(changed_again)
        self.assertEqual(again, merged)

        rolled_back, removed = ACT.remove_managed_hooks(merged)
        self.assertEqual(removed, 1)
        self.assertNotIn(ACT.MANAGED_HOOK_MARKER, str(rolled_back))
        self.assertIn("other-plugin-hook", str(rolled_back))
        self.assertIn("stop-hook", str(rolled_back))
        self.assertEqual(rolled_back["other_setting"], True)
        rolled_again, removed_again = ACT.remove_managed_hooks(rolled_back)
        self.assertEqual(removed_again, 0)
        self.assertEqual(rolled_again, rolled_back)

    def test_unsupported_harness_and_custom_command(self):
        original = {"hooks": {"SessionStart": []}}
        unchanged, changed = ACT.merge_hook_settings(original, harness="codex")
        self.assertFalse(changed)
        self.assertEqual(unchanged, original)
        custom, changed_custom = ACT.merge_hook_settings(
            None, harness="cursor", event="sessionStart", command="bash hooks/session-start.sh"
        )
        self.assertTrue(changed_custom)
        self.assertEqual(custom["hooks"]["sessionStart"][0]["agent_foundry_managed"], True)
        removed, count = ACT.remove_managed_hooks(custom, event="sessionStart")
        self.assertEqual(count, 1)
        self.assertEqual(removed, {})


class ActivationPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = LayeredSkillRegistry(
            [RegistryLayer(scope="global", root=ROOT / "skills", trusted=True)]
        )

    def test_natural_prompt_selects_available_bodies_within_budget(self):
        plan = ACT.activation_plan(
            "Run an anti-slop pass and kill generic patterns in this landing copy",
            self.registry,
            max_skills=2,
        )
        self.assertEqual(plan["schema_version"], 1)
        self.assertLessEqual(len(plan["selected"]), 2)
        self.assertGreaterEqual(len(plan["selected"]), 1)
        top = plan["selected"][0]
        self.assertEqual(top["skill_id"], "anti-slop")
        self.assertTrue(top["body_available"])
        self.assertGreater(top["body_chars"], 100)
        self.assertTrue(plan["within_metadata_budget"])
        self.assertLessEqual(plan["metadata_tokens_estimate"], 2500)

    def test_weak_or_empty_prompt_loads_no_body(self):
        weak = ACT.activation_plan("zzzzq qqqqz", self.registry, max_skills=2)
        self.assertEqual(weak["selected"], [])
        limited = ACT.activation_plan(
            "Run an anti-slop pass and kill generic patterns", self.registry, max_skills=0
        )
        self.assertEqual(limited["selected"], [])
        with self.assertRaises(ValueError):
            ACT.activation_plan("x", self.registry, max_skills=-1)


if __name__ == "__main__":
    unittest.main()
