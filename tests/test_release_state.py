"""Offline acceptance tests for AF-010 release reservation and reconcile (A-H)."""

import copy
import importlib.util
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "release_state.py"
SPEC = importlib.util.spec_from_file_location("release_state", SCRIPT)
RS = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules["release_state"] = RS
SPEC.loader.exec_module(RS)


def _published(manifest, *, npm=True, pypi=True):
    state = {}
    if npm:
        state["npm"] = {
            "present": True,
            "integrity": RS.sha512_hex_to_ssri(manifest["artifacts"]["npm_tarball_sha512"]),
        }
    if pypi:
        state["pypi"] = {
            "present": True,
            "sha256": [
                manifest["artifacts"]["wheel_sha256"],
                manifest["artifacts"]["sdist_sha256"],
            ],
        }
    return state


class FakeRegistry:
    def __init__(self, kind):
        self.kind = kind
        self.states = {}
        self.publish_calls = []
        self.fail_next = False

    def seed(self, version, state):
        self.states[version] = state

    def probe(self, version):
        return copy.deepcopy(self.states.get(version, {"present": False}))

    def publish(self, version, manifest):
        self.publish_calls.append(version)
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError(f"{self.kind} publish failed")
        if self.kind == "npm":
            self.states[version] = {
                "present": True,
                "integrity": RS.sha512_hex_to_ssri(manifest["artifacts"]["npm_tarball_sha512"]),
            }
        else:
            self.states[version] = {
                "present": True,
                "sha256": [
                    manifest["artifacts"]["wheel_sha256"],
                    manifest["artifacts"]["sdist_sha256"],
                ],
            }


def _reconcile(manifest, npm, pypi):
    return RS.reconcile_release(
        manifest,
        npm_probe=npm.probe,
        npm_publish=lambda version: npm.publish(version, manifest),
        pypi_probe=pypi.probe,
        pypi_publish=lambda version: pypi.publish(version, manifest),
    )


def _make_manifest(version="0.6.1", source_sha="a" * 40, release_commit="b" * 40):
    artifacts = {
        "npm_tarball_sha512": RS.sha512_bytes(b"npm-" + version.encode()),
        "npm_tarball_sha256": RS.sha256_bytes(b"npm-" + version.encode()),
        "wheel_sha256": RS.sha256_bytes(b"wheel-" + version.encode()),
        "sdist_sha256": RS.sha256_bytes(b"sdist-" + version.encode()),
    }
    filenames = {
        "npm_tarball": f"youcisla-agent-foundry-{version}.tgz",
        "wheel": f"agent_foundry_runtime-{version}-py3-none-any.whl",
        "sdist": f"agent_foundry_runtime-{version}.tar.gz",
    }
    return RS.build_manifest(
        source_sha=source_sha,
        version=version,
        artifacts=artifacts,
        filenames=filenames,
        workflow_run_id="123",
        workflow_ref="refs/heads/main",
        release_commit_sha=release_commit,
    )


def _built_files(version):
    return {
        f"youcisla-agent-foundry-{version}.tgz": b"npm-" + version.encode(),
        f"agent_foundry_runtime-{version}-py3-none-any.whl": b"wheel-" + version.encode(),
        f"agent_foundry_runtime-{version}.tar.gz": b"sdist-" + version.encode(),
    }


class FakeTagStore:
    def __init__(self):
        self.tags = {}
        self.lock = threading.Lock()
        self.reserve_delay = 0.0

    def get_tags(self):
        with self.lock:
            return copy.deepcopy(self.tags)

    def reserve(self, version, manifest):
        if self.reserve_delay:
            time.sleep(self.reserve_delay)
        with self.lock:
            if version in self.tags:
                return False
            self.tags[version] = RS.TagEntry(
                commit=manifest["release_commit_sha"],
                message=RS.format_tag_message(manifest),
            )
            return True


def _build_for(version, source_sha):
    return {
        "artifacts": {
            "npm_tarball_sha512": RS.sha512_bytes(b"npm-" + version.encode()),
            "npm_tarball_sha256": RS.sha256_bytes(b"npm-" + version.encode()),
            "wheel_sha256": RS.sha256_bytes(b"wheel-" + version.encode()),
            "sdist_sha256": RS.sha256_bytes(b"sdist-" + version.encode()),
        },
        "filenames": {
            "npm_tarball": f"youcisla-agent-foundry-{version}.tgz",
            "wheel": f"agent_foundry_runtime-{version}-py3-none-any.whl",
            "sdist": f"agent_foundry_runtime-{version}.tar.gz",
        },
        "release_commit_sha": f"release-{version}-{source_sha[:6]}",
    }


class ReservationTests(unittest.TestCase):
    def test_resolve_builds_and_reserves_new_version(self):
        store = FakeTagStore()
        result = RS.resolve_release(
            source_sha="a" * 40,
            declared="0.6.0",
            get_tags=store.get_tags,
            get_published_versions=lambda: {"0.6.0"},
            build=lambda version: _build_for(version, "a" * 40),
            reserve=store.reserve,
            workflow_run_id="1",
            workflow_ref="refs/heads/main",
        )
        self.assertEqual(result["action"], "reserved")
        self.assertEqual(result["version"], "0.6.1")
        self.assertIn("0.6.1", store.tags)
        manifest = RS.parse_tag_message(store.tags["0.6.1"].message)
        self.assertEqual(manifest["source_sha"], "a" * 40)
        self.assertEqual(manifest["version"], "0.6.1")

    def test_retry_reuses_existing_reservation(self):
        store = FakeTagStore()
        first = RS.resolve_release(
            source_sha="a" * 40,
            declared="0.6.0",
            get_tags=store.get_tags,
            get_published_versions=lambda: {"0.6.0"},
            build=lambda version: _build_for(version, "a" * 40),
            reserve=store.reserve,
            workflow_run_id="1",
            workflow_ref="refs/heads/main",
        )
        second = RS.resolve_release(
            source_sha="a" * 40,
            declared="0.6.0",
            get_tags=store.get_tags,
            get_published_versions=lambda: {"0.6.1"},
            build=lambda version: (_ for _ in ()).throw(AssertionError("should not rebuild")),
            reserve=store.reserve,
            workflow_run_id="2",
            workflow_ref="refs/heads/main",
        )
        self.assertEqual(second["action"], "reuse")
        self.assertEqual(second["version"], first["version"])
        self.assertEqual(second["manifest"], first["manifest"])

    def test_conflicting_reservations_fail_safely(self):
        store = FakeTagStore()
        m1 = _make_manifest("0.6.1", "a" * 40)
        m2 = _make_manifest("0.6.2", "a" * 40)
        store.tags["0.6.1"] = RS.TagEntry(m1["release_commit_sha"], RS.format_tag_message(m1))
        store.tags["0.6.2"] = RS.TagEntry(m2["release_commit_sha"], RS.format_tag_message(m2))
        with self.assertRaises(RS.ReleaseError) as ctx:
            RS.plan_decision(
                source_sha="a" * 40,
                declared="0.6.0",
                tags=store.get_tags(),
                published_versions=set(),
            )
        self.assertEqual(ctx.exception.code, "CONFLICTING_RESERVATIONS")

    def test_concurrent_reservations_cannot_share_a_version_across_sources(self):
        store = FakeTagStore()
        store.reserve_delay = 0.05
        results = {}

        def worker(name, source_sha):
            results[name] = RS.resolve_release(
                source_sha=source_sha,
                declared="0.6.0",
                get_tags=store.get_tags,
                get_published_versions=lambda: set(),
                build=lambda version: _build_for(version, source_sha),
                reserve=store.reserve,
                workflow_run_id=name,
                workflow_ref="refs/heads/main",
            )

        t1 = threading.Thread(target=worker, args=("one", "1" * 40))
        t2 = threading.Thread(target=worker, args=("two", "2" * 40))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        self.assertEqual({results["one"]["version"], results["two"]["version"]}, {"0.6.0", "0.6.1"})
        self.assertNotEqual(results["one"]["version"], results["two"]["version"])
        for version, entry in store.tags.items():
            manifest = RS.parse_tag_message(entry.message)
            self.assertEqual(manifest["version"], version)
            self.assertIn(manifest["source_sha"], {"1" * 40, "2" * 40})
            owner = "one" if manifest["source_sha"] == "1" * 40 else "two"
            self.assertEqual(results[owner]["version"], version)

    def test_tag_message_roundtrip_and_tamper_detection(self):
        manifest = _make_manifest()
        message = RS.format_tag_message(manifest)
        self.assertEqual(RS.parse_tag_message(message), manifest)
        tampered = message.replace(manifest["version"], "9.9.9")
        with self.assertRaises(RS.ReleaseError) as ctx:
            RS.parse_tag_message(tampered)
        self.assertEqual(ctx.exception.code, "INVALID_TAG_MANIFEST")
        self.assertIsNone(RS.parse_tag_message("Release v0.6.0\n"))

    def test_declared_version_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "package.json").write_text(json.dumps({"version": "0.6.0"}), encoding="utf-8")
            (repo / "pyproject.toml").write_text(
                '[project]\nname = "x"\nversion = "0.6.1"\n', encoding="utf-8"
            )
            with self.assertRaises(RS.ReleaseError) as ctx:
                RS.declared_version(repo)
            self.assertEqual(ctx.exception.code, "VERSION_SYNC_MISMATCH")


class PublishReconcileTests(unittest.TestCase):
    def test_a_npm_succeeds_pypi_fails_then_retry_resumes_same_version(self):
        manifest = _make_manifest()
        npm, pypi = FakeRegistry("npm"), FakeRegistry("pypi")
        pypi.fail_next = True
        first = _reconcile(manifest, npm, pypi)
        self.assertEqual(first["npm"]["status"], "PUBLISHED")
        self.assertEqual(first["pypi"]["status"], "FAILED")
        self.assertEqual(first["overall"], "INCOMPLETE")
        second = _reconcile(manifest, npm, pypi)
        self.assertEqual(second["npm"]["status"], "SKIP_PRESENT")
        self.assertEqual(second["pypi"]["status"], "PUBLISHED")
        self.assertEqual(second["overall"], "COMPLETE")
        self.assertEqual(second["version"], manifest["version"])
        self.assertEqual(npm.publish_calls, ["0.6.1"])
        self.assertEqual(pypi.publish_calls, ["0.6.1", "0.6.1"])

    def test_b_pypi_succeeds_npm_fails_then_retry_resumes_same_version(self):
        manifest = _make_manifest()
        npm, pypi = FakeRegistry("npm"), FakeRegistry("pypi")
        npm.fail_next = True
        first = _reconcile(manifest, npm, pypi)
        self.assertEqual(first["pypi"]["status"], "PUBLISHED")
        self.assertEqual(first["npm"]["status"], "FAILED")
        second = _reconcile(manifest, npm, pypi)
        self.assertEqual(second["pypi"]["status"], "SKIP_PRESENT")
        self.assertEqual(second["npm"]["status"], "PUBLISHED")
        self.assertEqual(second["overall"], "COMPLETE")
        self.assertEqual(pypi.publish_calls, ["0.6.1"])
        self.assertEqual(npm.publish_calls, ["0.6.1", "0.6.1"])

    def test_c_newer_release_does_not_block_older_reservation_retry(self):
        store = FakeTagStore()
        old_source = "a" * 40
        old_manifest = _make_manifest("0.6.1", old_source)
        new_manifest = _make_manifest("0.6.2", "c" * 40)
        store.tags["0.6.1"] = RS.TagEntry("b" * 40, RS.format_tag_message(old_manifest))
        store.tags["0.6.2"] = RS.TagEntry("d" * 40, RS.format_tag_message(new_manifest))
        resolved = RS.resolve_release(
            source_sha=old_source,
            declared="0.6.0",
            get_tags=store.get_tags,
            get_published_versions=lambda: {"0.6.2"},
            build=lambda version: (_ for _ in ()).throw(AssertionError("must not rebuild")),
            reserve=store.reserve,
            workflow_run_id="3",
            workflow_ref="refs/heads/main",
        )
        self.assertEqual(resolved["action"], "reuse")
        self.assertEqual(resolved["version"], "0.6.1")
        self.assertEqual(resolved["manifest"], old_manifest)

    def test_collision_is_reported_not_overwritten(self):
        manifest = _make_manifest()
        npm, pypi = FakeRegistry("npm"), FakeRegistry("pypi")
        npm.seed("0.6.1", {"present": True, "integrity": "sha512-wrong"})
        pypi.seed("0.6.1", {"present": True, "sha256": [manifest["artifacts"]["wheel_sha256"]]})
        result = _reconcile(manifest, npm, pypi)
        self.assertEqual(result["npm"]["status"], "COLLISION")
        self.assertEqual(result["pypi"]["status"], "NOT_ATTEMPTED")
        self.assertFalse(result["complete"])
        self.assertEqual(npm.publish_calls, [])
        self.assertEqual(pypi.publish_calls, [])

    def test_h_repeated_completed_release_is_noop(self):
        manifest = _make_manifest()
        npm, pypi = FakeRegistry("npm"), FakeRegistry("pypi")
        npm.seed("0.6.1", _published(manifest)["npm"])
        pypi.seed("0.6.1", _published(manifest)["pypi"])
        result = _reconcile(manifest, npm, pypi)
        self.assertEqual(result["npm"]["status"], "SKIP_PRESENT")
        self.assertEqual(result["pypi"]["status"], "SKIP_PRESENT")
        self.assertEqual(result["overall"], "NO_CHANGE")
        self.assertEqual(npm.publish_calls, [])
        self.assertEqual(pypi.publish_calls, [])

    def test_publish_failure_does_not_block_other_registry_attempt(self):
        manifest = _make_manifest()
        npm, pypi = FakeRegistry("npm"), FakeRegistry("pypi")
        npm.fail_next = True
        result = _reconcile(manifest, npm, pypi)
        self.assertEqual(result["npm"]["status"], "FAILED")
        self.assertEqual(result["pypi"]["status"], "PUBLISHED")


class AssetDurabilityTests(unittest.TestCase):
    class Store:
        def __init__(self, assets=None):
            self.assets = dict(assets or {})
            self.draft = None
            self.uploads = []

        def ensure_draft_release(self, tag):
            self.draft = tag

        def list_assets(self, tag):
            return dict(self.assets)

        def upload_asset(self, tag, name, data):
            self.uploads.append(name)
            self.assets[name] = data

    def test_d_release_assets_survive_expired_workflow_artifacts(self):
        manifest = _make_manifest()
        store = self.Store()
        first = RS.ensure_durable_assets(
            manifest, store, built_files=_built_files(manifest["version"])
        )
        self.assertTrue(first["verified"])
        self.assertEqual(set(first["uploaded"]), set(RS.expected_asset_hashes(manifest)))
        # A fresh run with no workflow artifacts and no rebuild uses the draft assets.
        preserved = self.Store(copy.deepcopy(store.assets))
        second = RS.ensure_durable_assets(manifest, preserved)
        self.assertEqual(second["uploaded"], [])
        self.assertTrue(second["verified"])

    def test_e_rebuild_with_different_hash_stops_safely(self):
        manifest = _make_manifest()
        store = self.Store()
        wrong = {
            name: data + b"-different" for name, data in _built_files(manifest["version"]).items()
        }
        with self.assertRaises(RS.ReleaseError) as ctx:
            RS.ensure_durable_assets(manifest, store, rebuild_fn=lambda: wrong)
        self.assertEqual(ctx.exception.code, "BLOCKED_ARTIFACT_RECOVERY")
        self.assertEqual(store.uploads, [])
        self.assertEqual(store.assets, {})

    def test_rebuild_with_matching_hash_recovers_missing_assets(self):
        manifest = _make_manifest()
        store = self.Store()
        result = RS.ensure_durable_assets(
            manifest, store, rebuild_fn=lambda: _built_files(manifest["version"])
        )
        self.assertTrue(result["verified"])
        self.assertIn(manifest["filenames"]["wheel"], result["uploaded"])

    def test_corrupted_existing_asset_blocks(self):
        manifest = _make_manifest()
        expected = RS.expected_asset_hashes(manifest)
        name = manifest["filenames"]["wheel"]
        store = self.Store({name: b"corrupt"})
        with self.assertRaises(RS.ReleaseError) as ctx:
            RS.ensure_durable_assets(manifest, store)
        self.assertEqual(ctx.exception.code, "BLOCKED_ARTIFACT_RECOVERY")
        self.assertIn(f"digest mismatch: {name}", RS.verify_assets(manifest, {name: b"corrupt"}))
        self.assertTrue(expected)


class CliTests(unittest.TestCase):
    def test_manifest_and_parse_tag_roundtrip_is_canonical(self):
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            npm = base / "x.tgz"
            wheel = base / "x.whl"
            sdist = base / "x.tar.gz"
            npm.write_bytes(b"npm-bytes")
            wheel.write_bytes(b"wheel-bytes")
            sdist.write_bytes(b"sdist-bytes")
            manifest_path = base / "manifest.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "manifest",
                    "--source-sha",
                    "a" * 40,
                    "--version",
                    "0.6.1",
                    "--release-commit-sha",
                    "b" * 40,
                    "--workflow-run-id",
                    "7",
                    "--workflow-ref",
                    "refs/heads/main",
                    "--npm-tarball",
                    str(npm),
                    "--wheel",
                    str(wheel),
                    "--sdist",
                    str(sdist),
                    "--out",
                    str(manifest_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest_path.read_bytes(), RS.canonical_json(manifest))
            message_path = base / "msg.txt"
            msg_proc = subprocess.run(
                [sys.executable, str(SCRIPT), "tag-message", "--manifest-file", str(manifest_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(msg_proc.returncode, 0, msg_proc.stderr)
            message_path.write_text(msg_proc.stdout, encoding="utf-8", newline="\n")
            parse_proc = subprocess.run(
                [sys.executable, str(SCRIPT), "parse-tag", "--message-file", str(message_path)],
                capture_output=True,
                check=False,
            )
            self.assertEqual(parse_proc.returncode, 0, parse_proc.stderr)
            self.assertEqual(parse_proc.stdout, RS.canonical_json(manifest))
            status = RS.asset_status(
                manifest,
                {
                    manifest["filenames"]["npm_tarball"]: b"npm-bytes",
                    manifest["filenames"]["wheel"]: b"wrong",
                },
            )
            self.assertEqual(status["ok"], [manifest["filenames"]["npm_tarball"]])
            self.assertEqual(status["mismatched"], [manifest["filenames"]["wheel"]])
            self.assertIn(manifest["filenames"]["sdist"], status["missing"])
            self.assertIn(RS.MANIFEST_ASSET_NAME, status["missing"])
            directory = base / "assets"
            directory.mkdir()
            (directory / npm.name).write_bytes(b"npm-bytes")
            (directory / wheel.name).write_bytes(b"wheel-bytes")
            (directory / sdist.name).write_bytes(b"sdist-bytes")
            (directory / RS.MANIFEST_ASSET_NAME).write_bytes(manifest_path.read_bytes())
            verify_proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "verify-assets",
                    "--manifest-file",
                    str(manifest_path),
                    "--dir",
                    str(directory),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(verify_proc.returncode, 0, verify_proc.stdout + verify_proc.stderr)
            self.assertTrue(json.loads(verify_proc.stdout)["ok"])

    def test_traversal_filenames_are_rejected(self):
        manifest = _make_manifest()
        manifest["filenames"]["wheel"] = "../outside.whl"
        with self.assertRaises(RS.ReleaseError) as ctx:
            RS.expected_asset_hashes(manifest)
        self.assertEqual(ctx.exception.code, "INVALID_MANIFEST")
        with self.assertRaises(RS.ReleaseError):
            RS.verify_assets(manifest, {})

    def test_for_each_ref_parser_preserves_multiline_messages(self):
        manifest = _make_manifest()
        message = RS.format_tag_message(manifest)
        output = (
            f"v0.6.1\x1f{'b' * 40}\x1f{message}\x1e\nv0.6.2\x1f{'c' * 40}\x1fshort message\x1e\n"
        )
        tags = RS.parse_for_each_ref(output)
        self.assertEqual(tags["0.6.1"]["commit"], "b" * 40)
        self.assertEqual(tags["0.6.1"]["message"], message)
        parsed = RS._reservations(
            {
                version: RS.TagEntry(entry["commit"], entry["message"])
                for version, entry in tags.items()
            },
            "a" * 40,
        )
        self.assertEqual([version for version, _, _ in parsed], ["0.6.1"])
        with self.assertRaises(RS.ReleaseError) as ctx:
            RS.parse_for_each_ref("malformed\x1fonly-two")
        self.assertEqual(ctx.exception.code, "INVALID_TAG_LIST")


class WorkflowContractTests(unittest.TestCase):
    def setUp(self):
        import yaml

        self.raw = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.doc = yaml.safe_load(self.raw)
        self.on = self.doc.get(True) or self.doc.get("on")

    def test_triggers_concurrency_and_activation_gate(self):
        self.assertIn("main", self.on["push"]["branches"])
        self.assertIn("v*", self.on["push"]["tags"])
        self.assertIn("workflow_dispatch", self.on)
        self.assertEqual(self.doc["concurrency"]["group"], "release-${{ github.repository }}")
        self.assertFalse(self.doc["concurrency"]["cancel-in-progress"])
        release_job = self.doc["jobs"]["release"]
        self.assertIn("vars.RELEASE_ENABLED == 'true'", release_job["if"])
        self.assertIn("inputs.dry_run == false", release_job["if"])
        self.assertNotIn("git push origin HEAD:main", self.raw)

    def test_least_privilege_permissions_and_no_tokens(self):
        for job in self.doc["jobs"].values():
            self.assertNotIn("write-all", job.get("permissions", {}))
        publish_jobs = ("npm-publish", "pypi-publish", "mcp")
        for name in publish_jobs:
            self.assertEqual(self.doc["jobs"][name]["permissions"].get("id-token"), "write", name)
        self.assertEqual(self.doc["jobs"]["npm-github"]["permissions"].get("packages"), "write")
        for name, job in self.doc["jobs"].items():
            if name not in ("release", "finalize-release"):
                self.assertNotEqual(job.get("permissions", {}).get("contents"), "write", name)
        self.assertNotIn("NPM_TOKEN", self.raw)
        self.assertNotIn("PYPI_API_TOKEN", self.raw)
        self.assertNotIn("secrets.", self.raw.replace("secrets.GITHUB_TOKEN", ""))

    def test_source_first_and_reconcile_steps_are_wired(self):
        self.assertIn("release_state.py plan", self.raw)
        self.assertIn("RESERVATION_RETRY_EXHAUSTED", self.raw)
        self.assertIn("BLOCKED_ARTIFACT_RECOVERY", self.raw)
        self.assertIn("SKIP_PRESENT", self.raw)
        self.assertIn("COLLISION", self.raw)
        self.assertIn("release-manifest.json", self.raw)
        self.assertIn("tags-json --out tags.json", self.raw)
        self.assertNotIn("out.splitlines()", self.raw)
        self.assertIn('grep -Eq \'"version"', self.raw)
        for job in (
            "release",
            "npm-publish",
            "npm-github",
            "pypi-publish",
            "mcp",
            "finalize-release",
        ):
            self.assertIn("environment", self.doc["jobs"][job], job)
        self.assertNotIn("web/demo/af-demo/index.html", self.raw)
        self.assertIn("git add -A --", self.raw)
        self.assertIn("--is-ancestor", self.raw)
        self.assertIn("E404|404 Not Found", self.raw)
        self.assertIn("HTTP_CODE", self.raw)
        self.assertIn("steps.registry.outputs.skip != 'true'", self.raw)
        self.assertIn("ref: ${{ needs.release.outputs.tag }}", self.raw)
        self.assertIn('data.get("integrity") or dist.get("integrity")', self.raw)
        self.assertIn("AF-009-evidence.md", self.raw)
        evidence = (ROOT / "docs" / "plans" / "AF-009-evidence.md").read_text(encoding="utf-8")
        self.assertIn("status: PENDING_HUMAN", evidence)
        self.assertIn("npm trust github @youcisla/agent-foundry", evidence)
        self.assertIn("agent-foundry-runtime", evidence)


if __name__ == "__main__":
    unittest.main()
