"""Deciding on a release, and the list of its files."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import release_files
import release_notes
import release_plan


def changelog(*entries: str) -> str:
    waiting = "".join(f"- {entry}\n" for entry in entries)
    return f"# Changelog\n\n## Unreleased\n\n{waiting}\n## 1.0.0 - 2026-01-01\n\n- Removed: old.\n"


class PlanTests(unittest.TestCase):
    def bump(self, *entries, released=True):
        return release_plan.decide(changelog(*entries), released=released)[0]

    def test_the_kind_of_change_decides(self):
        self.assertEqual(self.bump("Fixed: a.", "Security: b."), "patch")
        self.assertEqual(self.bump("Fixed: a.", "Added: b\n  over two lines."), "minor")
        self.assertEqual(self.bump("Changed: a."), "minor")

    def test_no_release_without_notes_or_when_a_person_must_decide(self):
        self.assertEqual(self.bump(), "none")
        self.assertEqual(self.bump("Removed: a.", "Added: b."), "none")
        self.assertEqual(self.bump("Changed: a. This is a breaking\n  change."), "none")
        self.assertEqual(release_plan.decide("## 1.0.0\n- Added: a", released=True)[0], "none")

    def test_change_files_are_collected_into_the_changelog(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "changes").mkdir()
            for name, text in (("README", "How to"), ("a", "- Added: a."), ("b", "- Fixed: b.\n")):
                (root / "changes" / f"{name}.md").write_text(text, encoding="utf-8")
            old = changelog("Fixed: c.")
            waiting = [file.read_text(encoding="utf-8") for file in release_plan.change_files(root)]
            merged = release_plan.with_changes(old, waiting)
            self.assertEqual(
                release_plan.unreleased(merged), ["Added: a.", "Fixed: b.", "Fixed: c."]
            )
            self.assertEqual(release_plan.decide(merged, released=True)[0], "minor")
            (root / "CHANGELOG.md").write_text(old, encoding="utf-8")
            release_plan.collect("1.1.0", root)
            text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
            self.assertEqual([p.name for p in (root / "changes").iterdir()], ["README.md"])
            self.assertNotIn("Unreleased", text)
            notes = release_notes.notes(text, "1.1.0")
            self.assertTrue(notes.endswith("\n\n- Added: a.\n- Fixed: b.\n- Fixed: c.\n"), notes)
            later = release_plan.with_changes(text, ["- Fixed: d."])
            self.assertEqual(release_plan.unreleased(later), ["Fixed: d."])

    def test_an_unfinished_version_comes_first(self):
        self.assertEqual(self.bump("Added: a.", released=False), "none")

    def test_a_run_finds_the_version_it_made(self):
        with tempfile.TemporaryDirectory() as temp:

            def git(*args):
                subprocess.run(
                    ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                    cwd=temp,
                    check=True,
                    capture_output=True,
                )

            git("init")
            for version, run in (("1.0.0", "11"), ("1.0.1", "111")):
                git("commit", "--allow-empty", "-m", "release", "-m", f"Release-Run: {run}")
                git("tag", "-a", f"v{version}", "-m", "x")
            self.assertEqual(release_plan.reserved("11", Path(temp)), "v1.0.0")
            self.assertEqual(release_plan.reserved("111", Path(temp)), "v1.0.1")
            self.assertIsNone(release_plan.reserved("1", Path(temp)))

    def test_notes_are_those_of_the_exact_version(self):
        text = "## 1.0.0-rc.1\n\n- no\n\n## 1.0.0 - today\n\n- yes\n\n## 0.9.0\n\n- no\n"
        self.assertEqual(release_notes.notes(text, "1.0.0"), "# Youcisla Swarm 1.0.0\n\n- yes\n")


class ArchiveTests(unittest.TestCase):
    def test_a_build_date_before_1980_still_makes_the_same_archive(self):
        path = ROOT / "scripts" / "package-release.py"
        spec = importlib.util.spec_from_file_location("package_release", path)
        package = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(package)
        with tempfile.TemporaryDirectory() as temp:
            built = []
            for name, date in (("a.zip", "0"), ("b.zip", "315532800")):
                with mock.patch.dict(os.environ, {"SOURCE_DATE_EPOCH": date}):
                    epoch = package._archive_epoch()
                groups = {"one": [("one/SKILL.md", ROOT / "LICENSE")]}
                package.write_zip(Path(temp) / name, groups, ROOT / "LICENSE", epoch)
                built.append((Path(temp) / name).read_bytes())
        self.assertEqual(built[0], built[1])


class FileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        for name in (
            "youcisla-youcisla-swarm-1.0.0.tgz",
            "youcisla_swarm-1.0.0-py3-none-any.whl",
            "youcisla_swarm-1.0.0.tar.gz",
            "youcisla-swarm.cdx.json",
            "SHA256SUMS",
        ):
            (self.folder / name).write_text(name, encoding="utf-8")

    def verify(self, tag="v1.0.0"):
        return release_files.verify(self.folder, tag[1:], tag)

    def test_a_complete_folder_passes_and_any_change_is_found(self):
        self.assertEqual(release_files.write(self.folder, "1.0.0", "v1.0.0", "abc"), [])
        (self.folder / release_files.SIGNATURE).write_text("{}", encoding="utf-8")
        self.assertEqual(self.verify(), [])
        self.assertIn("the manifest is for v1.0.0, not v2.0.0", self.verify("v2.0.0"))
        listed = json.loads((self.folder / release_files.MANIFEST).read_text(encoding="utf-8"))
        uses = {entry["name"]: entry["used_for"] for entry in listed["files"]}
        self.assertIn("npm", uses["youcisla-youcisla-swarm-1.0.0.tgz"])
        self.assertIn("pypi", uses["youcisla_swarm-1.0.0.tar.gz"])
        (self.folder / "SHA256SUMS").write_text("other", encoding="utf-8")
        (self.folder / "extra").write_text("", encoding="utf-8")
        (self.folder / "youcisla-swarm.cdx.json").unlink()
        self.assertEqual(
            self.verify()[:3],
            [
                "youcisla-swarm.cdx.json is missing",
                "extra is not in the manifest",
                "SHA256SUMS was changed",
            ],
        )

    def test_an_incomplete_folder_gets_no_manifest(self):
        (self.folder / "youcisla_swarm-1.0.0.tar.gz").unlink()
        self.assertEqual(
            release_files.write(self.folder, "1.0.0", "v1.0.0", "abc"),
            ["no source package for 1.0.0"],
        )
        self.assertTrue(self.verify()[0].startswith("release-manifest.json cannot be read"))


class WorkflowTests(unittest.TestCase):
    """What the registries and the off switch depend on."""

    def load(self, name):
        path = ROOT / ".github" / "workflows" / name
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return data, data[True]  # YAML reads the key `on` as true.

    def test_the_names_that_the_registries_trust(self):
        data, events = self.load("release.yml")
        self.assertEqual(set(events), {"push", "workflow_dispatch"})
        self.assertEqual(events["push"], {"tags": ["v*"]})
        for job in ("pypi", "pypi-old-name"):
            self.assertEqual(data["jobs"][job]["environment"], "pypi")
        for job in ("npm", "pypi", "pypi-old-name", "mcp"):
            self.assertEqual(data["jobs"][job]["permissions"]["id-token"], "write")

    def test_nothing_is_published_before_the_files_are_stored(self):
        jobs = self.load("release.yml")[0]["jobs"]
        for job in ("npm", "npm-github", "pypi", "github-release"):
            self.assertIn("store", jobs[job]["needs"])
        self.assertNotIn("id-token", jobs["build"]["permissions"])

    def test_release_on_push_is_off_until_a_variable_is_set(self):
        data, events = self.load("release-on-push.yml")
        self.assertEqual(set(events), {"workflow_run"})
        (job,) = data["jobs"].values()
        self.assertTrue(job["if"].startswith("vars.RELEASE_ON_PUSH == 'true' &&"))
        self.assertIn("conclusion == 'success'", job["if"])
        self.assertNotIn("id-token", job["permissions"])


if __name__ == "__main__":
    unittest.main()
