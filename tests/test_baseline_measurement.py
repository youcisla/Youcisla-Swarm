"""Offline checks for the AF-000 baseline measurement script."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "foundry-baseline.py"
SPEC = importlib.util.spec_from_file_location("foundry_baseline", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class BaselineMeasurementTests(unittest.TestCase):
    def test_skill_inventory_matches_disk_without_hardcoding(self):
        counter = MODULE.TokenCounter()
        inventory = MODULE.skill_inventory(counter)
        on_disk = sorted(p.parent.name for p in (ROOT / "skills").rglob("SKILL.md"))
        self.assertEqual(inventory["count"], len(on_disk))
        self.assertEqual(sorted(row["id"] for row in inventory["skills"]), on_disk)
        self.assertGreater(inventory["count"], 0)
        self.assertEqual(inventory["core_count"] + inventory["optional_count"], inventory["count"])

    def test_mcp_schema_count_matches_server_tools(self):
        from agent_foundry import mcp_server

        counter = MODULE.TokenCounter()
        result = MODULE.mcp_schema(counter)
        self.assertEqual(result["status"], "PRESENT")
        self.assertEqual(result["tools_count"], len(mcp_server.TOOLS))
        self.assertEqual(
            [row["name"] for row in result["per_tool"]],
            [tool["name"] for tool in mcp_server.TOOLS],
        )
        if counter.tokens("hello world") is not None:
            self.assertGreater(result["tools_list_payload"]["tokens"], 0)

    def test_check_detects_a_changed_measurement(self):
        counter = MODULE.TokenCounter()
        inventory = MODULE.skill_inventory(counter)
        report = {
            "tokenizer": counter.details,
            "skills": inventory,
            "session_context": MODULE.session_context(counter, inventory),
            "mcp_schema": MODULE.mcp_schema(counter),
            "routing": {"stub": True},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "baseline.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(MODULE.check(report, path), [])
            report["skills"]["count"] += 1
            problems = MODULE.check(report, path)
            self.assertTrue(any("skills.count" in problem for problem in problems))

    def test_byte_estimate_is_monotonic(self):
        counter = MODULE.TokenCounter()
        self.assertLess(counter.byte_estimate("short"), counter.byte_estimate("a" * 400))
        self.assertEqual(counter.byte_estimate("abcd"), 1)

    def test_committed_baseline_passes_check_cli(self):
        import subprocess
        import sys

        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("baseline check passed", proc.stdout)

    def test_committed_baseline_is_sanitized(self):
        path = ROOT / "evals" / "baseline" / "af-000-baseline.json"
        raw = path.read_text(encoding="utf-8")
        self.assertNotIn("ANTHROPIC_BASE_URL", raw)
        self.assertNotIn("C:\\\\Users\\\\", raw)
        self.assertNotIn("PERSONAL__DO_NOT_TOUCH", raw)
        data = json.loads(raw)
        executable = data["environment"]["python"]["executable"]
        self.assertNotIn("/", executable)
        self.assertNotIn("\\\\", executable)


if __name__ == "__main__":
    unittest.main()
