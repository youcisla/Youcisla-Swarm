"""S2-01 portable packaging validation and deterministic bundle tests."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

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
            self.assertIn("skill file is not Git-tracked", str(ctx.exception))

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

    def test_symlink_to_private_repo_content_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _fixture_repo(repo)
            private = repo / "docs" / "research" / "private.md"
            _write(private, "not for publication\n")
            link = repo / "skills" / "core" / "alpha" / "references" / "leak.md"
            link.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.symlink(private, link)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation not available")
            _git(repo, "add", "-f", str(link))
            with self.assertRaises(packaging.PackagingError) as ctx:
                packaging.build_portable_package(repo, Path(tmp) / "out")
            self.assertIn("symlink or path alias", str(ctx.exception))

    def test_nested_skill_and_untracked_agent_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _fixture_repo(repo)
            nested = repo / "skills" / "core" / "alpha" / "nested" / "SKILL.md"
            _write(nested, SKILL_TEMPLATE.format(name="nested"))
            _git(repo, "add", "-f", str(nested))
            problems = packaging.validate_manifests(repo)
            self.assertTrue(any("skill layout must be" in problem for problem in problems))
            with self.assertRaises(packaging.PackagingError):
                packaging.build_portable_package(repo, Path(tmp) / "out")
            repo2 = Path(tmp) / "repo2"
            _fixture_repo(repo2)
            _write(
                repo2 / "agents" / "ghost" / "AGENT.md",
                "---\nname: ghost\ndescription: Ghost.\n---\n",
            )
            problems2 = packaging.validate_manifests(repo2)
            self.assertTrue(any("not Git-tracked" in problem for problem in problems2))

    def test_license_and_entry_point_contract_are_validated(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _fixture_repo(repo)
            (repo / "LICENSE").unlink()
            package = json.loads((repo / "package.json").read_text(encoding="utf-8"))
            del package["bin"]["agent-foundry-install"]
            _write(repo / "package.json", json.dumps(package))
            problems = packaging.validate_manifests(repo)
            self.assertTrue(any("LICENSE is missing" in problem for problem in problems))
            self.assertTrue(any("agent-foundry-install" in problem for problem in problems))

    def test_pre_1980_source_date_epoch_is_clamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _fixture_repo(repo)
            with mock.patch.dict(os.environ, {"SOURCE_DATE_EPOCH": "0"}):
                result = packaging.build_portable_package(repo, Path(tmp) / "out")
            with zipfile.ZipFile(result["path"]) as archive:
                info = archive.getinfo("manifest.json")
                self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))
            self.assertEqual(result["manifest"]["adapters"]["default_layout"], "flat-per-skill")
            self.assertEqual(len(result["manifest"]["adapters"]["targets"]), 14)

    def test_built_artifact_metadata_compared_with_source(self):
        import tarfile

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _fixture_repo(repo)
            artifacts = Path(tmp) / "artifacts"
            artifacts.mkdir()
            npm = artifacts / "agent-foundry-1.2.3.tgz"
            with tarfile.open(npm, "w:gz") as archive:
                pkg = Path(tmp) / "package.json"
                pkg.write_text(
                    json.dumps({"name": "@youcisla/agent-foundry", "version": "1.2.3"}),
                    encoding="utf-8",
                )
                archive.add(pkg, arcname="package/package.json")
            wheel = artifacts / "agent_foundry_runtime-1.2.3-py3-none-any.whl"
            with zipfile.ZipFile(wheel, "w") as archive:
                archive.writestr(
                    "agent_foundry_runtime-1.2.3.dist-info/METADATA",
                    "Metadata-Version: 2.1\nName: agent-foundry-runtime\nVersion: 1.2.3\n",
                )
            sdist = artifacts / "agent_foundry_runtime-1.2.3.tar.gz"
            with tarfile.open(sdist, "w:gz") as archive:
                pkg_info = Path(tmp) / "PKG-INFO"
                pkg_info.write_text(
                    "Metadata-Version: 2.1\nName: agent-foundry-runtime\nVersion: 1.2.3\n",
                    encoding="utf-8",
                )
                archive.add(pkg_info, arcname="agent_foundry_runtime-1.2.3/PKG-INFO")
            self.assertEqual(packaging.compare_source_artifacts(repo, artifacts), [])
            bad_wheel = artifacts / "bad-9.9.9-py3-none-any.whl"
            with zipfile.ZipFile(bad_wheel, "w") as archive:
                archive.writestr(
                    "bad-9.9.9.dist-info/METADATA",
                    "Metadata-Version: 2.1\nName: other-package\nVersion: 9.9.9\n",
                )
            problems = packaging.compare_source_artifacts(repo, artifacts)
            self.assertTrue(any("bad-9.9.9" in problem for problem in problems))
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--root",
                    str(repo),
                    "--check-artifacts",
                    str(artifacts),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertFalse(json.loads(proc.stdout)["ok"])

    def test_native_loader_reads_extracted_frontmatter_without_python_runtime(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _fixture_repo(repo)
            result = packaging.build_portable_package(
                repo, Path(tmp) / "out", epoch=(2024, 1, 2, 0, 0, 0)
            )
            extracted = Path(tmp) / "extracted"
            with zipfile.ZipFile(result["path"]) as archive:
                archive.extractall(extracted)
            script = (
                "const fs=require('fs');const t=fs.readFileSync(process.argv[1],'utf8');"
                "const m=t.match(/^---\\r?\\n([\\s\\S]*?)\\r?\\n---/);"
                "if(!m)process.exit(2);const d=Object.fromEntries(m[1].split(/\\r?\\n/)"
                ".map(l=>l.split(/:(.*)/s).slice(0,2)).map(([k,v])=>[k.trim(),v.trim()]));"
                "console.log(JSON.stringify({name:d.name,description:d.description}));"
            )
            proc = subprocess.run(
                [node, "-e", script, str(extracted / "skills" / "alpha" / "SKILL.md")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["name"], "alpha")
            self.assertIn("Use when", payload["description"])

    def test_mcp_server_startup_failure_is_reported_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.toml"
            bad.write_text("core = [unterminated\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-m", "agent_foundry.cli", "--config", str(bad), "mcp"],
                cwd=str(ROOT),
                input="",
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
                env={**os.environ, "AGENT_FOUNDRY_STRICT_CONFIG": "1"},
            )
            combined = proc.stdout + proc.stderr
            self.assertNotEqual(proc.returncode, 0, combined)
            self.assertNotIn("Traceback", combined)
            self.assertIn("failed to parse", combined)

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
