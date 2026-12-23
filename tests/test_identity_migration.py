"""Offline tests for the repository identity migration scanner."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "check-identity.py"
SPEC = importlib.util.spec_from_file_location("check_identity", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

LEGACY_SLUG = "youcisla/Agent-Foundry"
DEFAULT_ALLOWLIST_FILES = {
    "docs/identity-migration.md": f"Legacy slug: {LEGACY_SLUG}\n",
    "docs/plans/MASTER_IMPLEMENTATION_PLAN.md": f"Former slug: {LEGACY_SLUG}\n",
    "scripts/check-identity.py": f"# {LEGACY_SLUG}\n",
    "tests/test_identity_migration.py": f"# {LEGACY_SLUG}\n",
}


def _git_init_repo(root: Path, files: dict[str, str]) -> None:
    subprocess.run(
        ["git", "init", "-q", str(root)],
        check=True,
        capture_output=True,
    )
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    subprocess.run(
        ["git", "-C", str(root), "add", "-A"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "remote",
            "add",
            "origin",
            "https://github.com/youcisla/Youcisla-Swarm.git",
        ],
        check=True,
        capture_output=True,
    )


def _run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=str(cwd) if cwd is not None else None,
        capture_output=True,
        text=True,
        check=False,
    )


class IdentityMigrationTests(unittest.TestCase):
    def test_parse_remote_url_forms(self) -> None:
        cases = {
            "https://github.com/youcisla/Youcisla-Swarm.git": "youcisla/Youcisla-Swarm",
            "https://github.com/youcisla/Youcisla-Swarm": "youcisla/Youcisla-Swarm",
            "git+https://github.com/youcisla/Youcisla-Swarm.git": "youcisla/Youcisla-Swarm",
            "git@github.com:youcisla/Youcisla-Swarm.git": "youcisla/Youcisla-Swarm",
            "ssh://git@github.com/youcisla/Youcisla-Swarm.git": "youcisla/Youcisla-Swarm",
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(MODULE.parse_remote_url(url), expected)
        with self.assertRaises(ValueError):
            MODULE.parse_remote_url("https://example.com/youcisla/Youcisla-Swarm.git")

    def test_reports_variants_host_path_line_and_skips_package_names(self) -> None:
        variants = {
            "https://github.com/Youcisla/AGENT-FOUNDRY/issues": (
                1,
                "https",
                "github.com",
                "/Youcisla/AGENT-FOUNDRY/issues",
                True,
                False,
            ),
            "http://github.com/youcisla/Agent-Foundry": (
                2,
                "http",
                "github.com",
                "/youcisla/Agent-Foundry",
                False,
                False,
            ),
            "git+https://github.com/youcisla/Agent-Foundry.git": (
                3,
                "git+https",
                "github.com",
                "/youcisla/Agent-Foundry.git",
                False,
                True,
            ),
            "git@github.com:youcisla/Agent-Foundry.git": (
                4,
                "ssh",
                "github.com",
                "/youcisla/Agent-Foundry.git",
                False,
                True,
            ),
            "https://raw.githubusercontent.com/youcisla/Agent-Foundry/main/install.sh": (
                5,
                "raw",
                "raw.githubusercontent.com",
                "/youcisla/Agent-Foundry/main/install.sh",
                False,
                False,
            ),
            "https://api.github.com/repos/youcisla/Agent-Foundry": (
                6,
                "api",
                "api.github.com",
                "/repos/youcisla/Agent-Foundry",
                False,
                False,
            ),
            "https://codeload.github.com/youcisla/Agent-Foundry/tar.gz/refs/heads/main": (
                7,
                "codeload",
                "codeload.github.com",
                "/youcisla/Agent-Foundry/tar.gz/refs/heads/main",
                False,
                False,
            ),
            "youcisla/Agent-Foundry": (
                8,
                "bare",
                "",
                "youcisla/Agent-Foundry",
                False,
                False,
            ),
            "@youcisla/agent-foundry": (9, "package", "", "", False, False),
            "io.github.youcisla/agent-foundry": (10, "mcp", "", "", False, False),
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lines = list(variants)
            _git_init_repo(root, {"docs/variants.md": "\n".join(lines) + "\n"})
            result = MODULE.scan_repository(
                root,
                current_slug="youcisla/Youcisla-Swarm",
                allowlist={},
            )
        self.assertFalse(result["ok"])
        hits_by_line = {hit["line"]: hit for hit in result["violations"]}
        self.assertEqual(len(result["violations"]), 8)
        for line_text, (line, variant, host, url_path, case_flag, git_suffix) in variants.items():
            if line >= 9:
                self.assertNotIn(line, hits_by_line)
                continue
            hit = hits_by_line[line]
            self.assertEqual(hit["path"], "docs/variants.md")
            self.assertEqual(hit["line_text"], line_text)
            self.assertEqual(hit["variant"], variant)
            self.assertEqual(hit["host"], host)
            self.assertEqual(hit["url_path"], url_path)
            self.assertEqual("case-insensitive" in hit["flags"], case_flag)
            self.assertEqual("git-suffix" in hit["flags"], git_suffix)
            self.assertIn("column", hit)

    def test_ignored_occurrences_are_narrow(self) -> None:
        content = (
            "Owner email owner@youcisla/agent-foundry\n"
            "Bad path https://github.com/@youcisla/agent-foundry\n"
            "Bad nested github.com/io.github.youcisla/agent-foundry\n"
            "Package @youcisla/agent-foundry and MCP io.github.youcisla/agent-foundry\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _git_init_repo(root, {"docs/review.md": content})
            result = MODULE.scan_repository(
                root,
                current_slug="youcisla/Youcisla-Swarm",
                allowlist={},
            )
        self.assertFalse(result["ok"])
        lines = sorted(hit["line"] for hit in result["violations"])
        self.assertEqual(lines, [1, 2, 3])

    def test_symlink_escaping_repository_is_not_read(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as tmp:
            outer = Path(tmp)
            outside = outer / "outside.md"
            outside.write_text("https://github.com/youcisla/Agent-Foundry\n", encoding="utf-8")
            root = outer / "repo"
            root.mkdir()
            link = root / "docs" / "escape.md"
            link.parent.mkdir()
            try:
                os.symlink(outside, link)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation not available")
            _git_init_repo(root, {"docs/keep.md": "clean\n"})
            result = MODULE.scan_repository(
                root,
                current_slug="youcisla/Youcisla-Swarm",
                allowlist={},
            )
        self.assertFalse(result["ok"])
        self.assertTrue(
            any(
                hit["path"] == "docs/escape.md" and hit["variant"] == "symlink-escape"
                for hit in result["violations"]
            )
        )

    def test_cli_allowlisted_historical_hits_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _git_init_repo(root, dict(DEFAULT_ALLOWLIST_FILES))
            completed = _run_cli("--root", str(root), "--json", cwd=ROOT)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["current_slug"], "youcisla/Youcisla-Swarm")
        self.assertEqual(payload["violations"], [])
        self.assertEqual(payload["stale_allowlist"], [])
        self.assertEqual(payload["allowlist_errors"], [])
        self.assertEqual(len(payload["allowlisted_hits"]), 4)

    def test_cli_unallowlisted_hit_fails(self) -> None:
        files = dict(DEFAULT_ALLOWLIST_FILES)
        files["docs/new-live-note.md"] = (
            "Install: https://github.com/youcisla/Agent-Foundry/issues\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _git_init_repo(root, files)
            completed = _run_cli("--root", str(root), "--json")
        self.assertEqual(completed.returncode, 1, completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(len(payload["violations"]), 1)
        hit = payload["violations"][0]
        self.assertEqual(hit["path"], "docs/new-live-note.md")
        self.assertEqual(hit["line"], 1)
        self.assertEqual(hit["host"], "github.com")
        self.assertEqual(hit["url_path"], "/youcisla/Agent-Foundry/issues")
        self.assertEqual(hit["variant"], "https")

    def test_cli_stale_allowlist_fails(self) -> None:
        files = dict(DEFAULT_ALLOWLIST_FILES)
        files["scripts/check-identity.py"] = "# migrated, no legacy slug here\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _git_init_repo(root, files)
            completed = _run_cli("--root", str(root), "--json")
        self.assertEqual(completed.returncode, 1, completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["violations"], [])
        stale_paths = [entry["path"] for entry in payload["stale_allowlist"]]
        self.assertEqual(stale_paths, ["scripts/check-identity.py"])

    def test_live_operational_path_cannot_be_allowlisted(self) -> None:
        files = {
            "README.md": f"https://github.com/{LEGACY_SLUG}\n",
            "docs/history.md": f"Former: {LEGACY_SLUG}\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _git_init_repo(root, files)
            result = MODULE.scan_repository(
                root,
                current_slug="youcisla/Youcisla-Swarm",
                allowlist={
                    "README.md": "trying to hide a live URL",
                    "docs/history.md": "historical note",
                },
            )
        self.assertFalse(result["ok"])
        self.assertTrue(
            any(
                "README.md" in message and "live operational path" in message
                for message in result["allowlist_errors"]
            )
        )
        self.assertTrue(MODULE.is_live_operational_path("package.json"))
        self.assertTrue(MODULE.is_live_operational_path(".github/workflows/release.yml"))
        self.assertTrue(MODULE.is_live_operational_path("scripts/install.js"))
        self.assertFalse(MODULE.is_live_operational_path("docs/identity-migration.md"))
        self.assertFalse(MODULE.is_live_operational_path("scripts/check-identity.py"))

    def test_cli_missing_remote_is_usage_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(
                ["git", "init", "-q", str(root)],
                check=True,
                capture_output=True,
            )
            completed = _run_cli("--root", str(root), "--json")
        self.assertEqual(completed.returncode, 2)
        payload = json.loads(completed.stdout)
        self.assertFalse(payload["ok"])
        self.assertIn("error", payload)

    def test_real_repository_is_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            completed = _run_cli("--json", cwd=Path(tmp))
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertTrue(payload["ok"])
        manifest = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        # npm compares this case-sensitively with the publishing repository.
        self.assertEqual(
            manifest["repository"]["url"], "git+https://github.com/youcisla/Youcisla-Swarm.git"
        )
        self.assertEqual(payload["violations"], [])
        self.assertEqual(payload["stale_allowlist"], [])
        self.assertEqual(payload["allowlist_errors"], [])


if __name__ == "__main__":
    unittest.main()
