"""S3-01 deterministic catalog audit tests."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agent_foundry import catalog_audit as AUDIT

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "catalog-audit.py"
SPEC = importlib.util.spec_from_file_location("catalog_audit_script", SCRIPT)
SCRIPT_MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(SCRIPT_MODULE)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _skill_text(
    name: str,
    *,
    description: str = "Use when auditing shared catalog fixture behavior.",
    status: str = "active",
    tags: str = "[]",
    body: str = "# Skill\n",
) -> str:
    return (
        "---\n"
        f"name: {name}\n"
        f"description: {description}\n"
        "version: 0.1.0\n"
        "license: MIT\n"
        "author: Agent Foundry Contributors\n"
        f"status: {status}\n"
        "source: local\n"
        f"tags: {tags}\n"
        "---\n\n"
        f"{body}"
    )


class CatalogAuditFixtureTests(unittest.TestCase):
    def _fixture(self, root: Path) -> None:
        _write(
            root / "skills" / "core" / "alpha" / "SKILL.md",
            _skill_text(
                "alpha",
                tags="[shared-capability]",
                body="# Alpha\n\nSee [guide](references/guide.md).\n",
            ),
        )
        _write(root / "skills" / "core" / "alpha" / "references" / "guide.md", "guide\n")
        _write(
            root / "skills" / "core" / "beta" / "SKILL.md",
            _skill_text(
                "beta",
                tags="[shared-capability]",
                body="# Beta\n\nBroken [missing](references/missing.md).\n",
            ),
        )
        _write(root / "skills" / "core" / "beta" / "tools" / "run.py", "print('x')\n")
        _write(
            root / "skills" / "optional" / "gamma" / "SKILL.md",
            _skill_text(
                "gamma", description="Use when retiring legacy gamma behavior.", status="deprecated"
            ),
        )
        _write(
            root / "agents" / "af-test" / "AGENT.md",
            "---\nname: af-test\ndescription: Fixture agent.\nversion: 0.1.0\n---\n",
        )
        _write(root / "hooks" / "session-start.sh", "#!/usr/bin/env bash\necho hi\n")
        _write(root / ".github" / "workflows" / "ci.yml", "name: ci\n")
        _write(root / "scripts" / "helper.py", "print('helper')\n")
        alpha_sha = AUDIT.catalog.file_sha256(root / "skills" / "core" / "alpha" / "SKILL.md")
        _write(
            root / "data" / "skills" / "alpha.json",
            json.dumps({"skill": "alpha", "tier": 2, "body_sha256": alpha_sha}),
        )
        _write(
            root / "data" / "skills" / "beta.json",
            json.dumps({"skill": "beta", "tier": 2, "body_sha256": "0" * 64}),
        )

    def test_fixture_audit_findings_and_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._fixture(root)
            audit = AUDIT.audit_repository(root)
        summary = audit["summary"]
        self.assertEqual(summary["skills"], 3)
        self.assertEqual(summary["core_skills"], 2)
        self.assertEqual(summary["optional_skills"], 1)
        self.assertEqual(summary["agents"], 1)
        self.assertEqual(summary["hooks"], 1)
        self.assertEqual(summary["workflows"], 1)
        self.assertEqual(summary["scripts"], 1)
        self.assertEqual(summary["references"], 2)
        self.assertEqual(summary["broken_references"], 1)
        self.assertEqual(summary["executable_resources"], 1)
        by_id = {record["id"]: record for record in audit["skills"]}
        self.assertEqual(by_id["alpha"]["maturity"], "core")
        self.assertEqual(by_id["beta"]["maturity"], "experimental")
        self.assertEqual(by_id["gamma"]["maturity"], "deprecated")
        self.assertIn("broken_references", by_id["beta"]["flags"])
        self.assertIn("executable_resources", by_id["beta"]["flags"])
        self.assertIn("stale_evidence", by_id["beta"]["flags"])
        self.assertIn("missing_evidence", by_id["gamma"]["flags"])
        self.assertEqual(by_id["alpha"]["recommendation"], "merge")
        self.assertEqual(by_id["gamma"]["recommendation"], "deprecate")
        self.assertEqual(by_id["alpha"]["references"], ["references/guide.md"])
        kinds = {conflict["kind"] for conflict in audit["conflicts"]}
        self.assertIn("overlap", kinds)
        self.assertIn("duplicate_capability", kinds)
        self.assertGreater(by_id["alpha"]["tokens"]["total"], 0)
        self.assertEqual(by_id["alpha"]["compatibility"]["adapter_version"], "0.6.0")

    def test_reference_style_and_reference_file_links_are_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root / "skills" / "core" / "alpha" / "SKILL.md",
                _skill_text(
                    "alpha",
                    body=("# Alpha\n\nSee [ref][r].\n\n[r]: references/missing.md\n"),
                ),
            )
            _write(
                root / "skills" / "core" / "alpha" / "references" / "guide.md",
                "See [dead](missing-in-guide.md).\n",
            )
            audit = AUDIT.audit_repository(root)
        record = audit["skills"][0]
        self.assertEqual(len(record["broken_references"]), 2)
        self.assertTrue(
            any("references/missing.md" in item for item in record["broken_references"])
        )
        self.assertTrue(
            any(
                "references/guide.md:missing-in-guide.md" in item
                for item in record["broken_references"]
            )
        )
        self.assertIn("broken_references", record["flags"])
        self.assertEqual(record["recommendation"], "improve")

    def test_large_reference_set_recommends_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root / "skills" / "core" / "alpha" / "SKILL.md",
                _skill_text(
                    "alpha", description="Use when splitting a broad fixture skill bundle."
                ),
            )
            for index in range(6):
                _write(
                    root / "skills" / "core" / "alpha" / "references" / f"ref-{index}.md",
                    f"reference {index}\n",
                )
            audit = AUDIT.audit_repository(root)
        record = audit["skills"][0]
        self.assertEqual(record["recommendation"], "split")
        self.assertEqual(len(record["references"]), 6)

    def test_real_repository_audit_is_current_and_deterministic(self):
        first = AUDIT.audit_repository(ROOT)
        second = AUDIT.audit_repository(ROOT)
        self.assertEqual(first, second)
        self.assertEqual(first["schema_version"], 1)
        self.assertEqual(first["summary"]["skills"], 41)
        self.assertEqual(first["summary"]["agents"], 3)
        self.assertGreaterEqual(first["summary"]["workflows"], 1)
        self.assertGreaterEqual(first["summary"]["scripts"], 1)
        self.assertEqual(first["summary"]["broken_references"], 0)
        for skill in first["skills"]:
            self.assertGreaterEqual(len(skill["trigger_clauses"]), 1, skill["id"])
            self.assertGreater(skill["tokens"]["total"], 0)
        committed = json.loads(
            (ROOT / "evals" / "catalog" / "audit.json").read_text(encoding="utf-8")
        )
        self.assertEqual(committed, first)

    def test_cli_writes_and_checks_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._fixture(root)
            out = root / "audit.json"
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--out", str(out), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(
                json.loads(out.read_text(encoding="utf-8")),
                AUDIT.audit_repository(root),
            )
            check = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--check", "--out", str(out)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(check.returncode, 0, check.stderr)
            out.write_text(out.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            stale = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--check", "--out", str(out)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(stale.returncode, 1)
            missing = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--root",
                    str(root),
                    "--check",
                    "--out",
                    str(root / "missing.json"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(missing.returncode, 2)


if __name__ == "__main__":
    unittest.main()
