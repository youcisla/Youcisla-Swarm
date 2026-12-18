"""S2-01 portable packaging validation and deterministic bundle tests."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "portable-package.py"
SPEC = importlib.util.spec_from_file_location("portable_packaging_script", SCRIPT)
SCRIPT_MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(SCRIPT_MODULE)

from agent_foundry import packaging

SKILL_TEMPLATE = """---
name: {name}
description: "Use when testing portable packaging for {name}."
version: 0.1.0
license: MIT
author: Agent Foundry Contributors
status: active
source: local
execution_type: prompt
trigger_patterns: ["portable {name}"]
estimated_token_cost:
  input: 10
  output: 20
estimated_time_seconds: 1
---

# {name}
"""


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def _fixture_repo(root: Path, *, version: str = "1.2.3", skill_name: str = "alpha") -> None:
    _write(
        root / "package.json",
        json.dumps(
            {
                "name": "@youcisla/agent-foundry",
                "version": version,
                "main": "scripts/install.js",
                "bin": {
                    "agent-foundry": "scripts/install.js",
                    "agent-foundry-install": "scripts/install.js",
                },
            }
        ),
    )
    _write(
        root / "pyproject.toml",
        f'[project]\nname = "agent-foundry-runtime"\nversion = "{version}"\n',
    )
    _write(
        root / "server.json",
        json.dumps(
            {
                "name": "io.github.youcisla/agent-foundry",
                "version": version,
                "repository": {"url": "https://github.com/youcisla/Youcisla-Swarm"},
                "packages": [
                    {
                        "registryType": "pypi",
                        "identifier": "agent-foundry-runtime",
                        "version": version,
                        "transport": {"type": "stdio"},
                    }
                ],
            }
        ),
    )
    for rel in packaging.PLUGIN_MANIFESTS:
        _write(root / rel, json.dumps({"name": "agent-foundry", "version": version}))
    _write(
        root / "schemas" / "skill-manifest.schema.json",
        (ROOT / "schemas" / "skill-manifest.schema.json").read_text(encoding="utf-8"),
    )
    _write(
        root / "skills" / "core" / skill_name / "SKILL.md",
        SKILL_TEMPLATE.format(name=skill_name),
    )
    _write(
        root / "agents" / "af-test" / "AGENT.md",
        "---\nname: af-test\ndescription: Fixture agent.\n---\n\n# af-test\n",
    )
    _write(root / "LICENSE", "MIT License\n")
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "fixture@example.invalid")
    _git(root, "config", "user.name", "Fixture")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", "fixture")


class PortablePackagingTests(unittest.TestCase):
    def test_real_repository_manifests_are_valid_and_entry_points_preserved(self):
        self.assertEqual(packaging.validate_manifests(ROOT), [])
        manifest = packaging.canonical_portable_manifest(ROOT)
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(len(manifest["skills"]), 41)
        self.assertEqual(len(manifest["agents"]), 3)
        self.assertEqual(manifest["layout"], "flat-per-skill")
        package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(
            package["bin"],
            {
                "agent-foundry": "scripts/install.js",
                "agent-foundry-install": "scripts/install.js",
            },
        )
        compatibility = (ROOT / "docs" / "harness-compatibility.md").read_text(encoding="utf-8")
        self.assertIn("2027-06-30", compatibility)

    def test_bundle_is_deterministic_flat_and_runtime_free(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _fixture_repo(repo)
            out = Path(tmp) / "out"
            first = packaging.build_portable_package(repo, out, epoch=(2024, 1, 2, 0, 0, 0))
            second = packaging.build_portable_package(repo, out, epoch=(2024, 1, 2, 0, 0, 0))
            self.assertEqual(first["sha256"], second["sha256"])
            self.assertRegex(first["filename"], r"^agent-foundry-portable-1\.2\.3\.zip$")
            with zipfile.ZipFile(first["path"]) as archive:
                names = archive.namelist()
                self.assertIn("skills/alpha/SKILL.md", names)
                self.assertIn("agents/af-test/AGENT.md", names)
                self.assertIn("manifest.json", names)
                self.assertIn("LICENSE", names)
                self.assertFalse(any(name.startswith("agent_foundry/") for name in names))
                built = json.loads(archive.read("manifest.json"))
                self.assertEqual(built["schema_version"], 1)
                self.assertEqual(built["package"]["version"], "1.2.3")
                self.assertEqual([skill["id"] for skill in built["skills"]], ["alpha"])
                skill_text = archive.read("skills/alpha/SKILL.md").decode("utf-8")
                self.assertTrue(skill_text.replace("\r\n", "\n").startswith("---\nname: alpha\n"))

    def test_untracked_local_files_are_not_bundled(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _fixture_repo(repo)
            _write(repo / "skills" / "core" / "alpha" / "local-note.md", "private\n")
            result = packaging.build_portable_package(
                repo, Path(tmp) / "out", epoch=(2024, 1, 2, 0, 0, 0)
            )
            with zipfile.ZipFile(result["path"]) as archive:
                self.assertNotIn("skills/alpha/local-note.md", archive.namelist())

    def test_missing_component_and_version_mismatch_fail_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _fixture_repo(repo)
            (repo / "agents" / "af-test" / "AGENT.md").unlink()
            problems = packaging.validate_manifests(repo)
            self.assertTrue(any("no agents found" in problem for problem in problems))
            _fixture_repo(repo)
            plugin = repo / ".claude-plugin" / "plugin.json"
            plugin.write_text(
                json.dumps({"name": "agent-foundry", "version": "9.9.9"}), encoding="utf-8"
            )
            problems = packaging.validate_manifests(repo)
            self.assertTrue(any(".claude-plugin/plugin.json" in problem for problem in problems))
            with self.assertRaises(packaging.PackagingError):
                packaging.canonical_portable_manifest(repo)

    def test_invalid_skill_and_malformed_mcp_entry_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _fixture_repo(repo)
            skill = repo / "skills" / "core" / "alpha" / "SKILL.md"
            skill.write_text(
                SKILL_TEMPLATE.format(name="alpha").replace("name: alpha", "name: wrong"),
                encoding="utf-8",
            )
            problems = packaging.validate_manifests(repo)
            self.assertTrue(any("must match folder" in problem for problem in problems))
            _fixture_repo(repo)
            server = json.loads((repo / "server.json").read_text(encoding="utf-8"))
            server["packages"][0]["transport"] = {"type": "http"}
            del server["packages"][0]["identifier"]
            (repo / "server.json").write_text(json.dumps(server), encoding="utf-8")
            problems = packaging.validate_manifests(repo)
            self.assertTrue(any("stdio transport is required" in problem for problem in problems))
            self.assertTrue(any("identifier is required" in problem for problem in problems))

    def test_tracked_cache_and_untracked_skill_are_rejected_at_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _fixture_repo(repo)
            cache = repo / "skills" / "core" / "alpha" / "__pycache__" / "x.pyc"
            cache.parent.mkdir()
            cache.write_bytes(b"compiled")
            _git(repo, "add", "-f", str(cache))
            with self.assertRaises(packaging.PackagingError) as ctx:
                packaging.build_portable_package(repo, Path(tmp) / "out")
            self.assertIn("cache/compiled", str(ctx.exception))
            repo2 = Path(tmp) / "repo2"
            _fixture_repo(repo2)
            extra = repo2 / "skills" / "core" / "beta" / "SKILL.md"
            _write(extra, SKILL_TEMPLATE.format(name="beta"))
            with self.assertRaises(packaging.PackagingError) as ctx:
                packaging.build_portable_package(repo2, Path(tmp) / "out2")
            self.assertIn("tracked skill input missing", str(ctx.exception))

    def test_symlink_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _fixture_repo(repo)
            outside = Path(tmp) / "outside.txt"
            outside.write_text("secret\n", encoding="utf-8")
            link = repo / "skills" / "core" / "alpha" / "escape.txt"
            try:
                os.symlink(outside, link)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation not available")
            _git(repo, "add", "-f", str(link))
            with self.assertRaises(packaging.PackagingError) as ctx:
                packaging.build_portable_package(repo, Path(tmp) / "out")
            self.assertIn("escapes repository", str(ctx.exception))

    def test_cli_check_and_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _fixture_repo(repo)
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(repo), "--check", "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["skills"], 1)
            out = Path(tmp) / "out"
            build = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--root",
                    str(repo),
                    "--out",
                    str(out),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            built = json.loads(build.stdout)
            self.assertTrue(Path(built["path"]).is_file())


if __name__ == "__main__":
    unittest.main()
