"""Sprint 10 tests: qualification profile, matrix statuses, fingerprint and CLI."""

from __future__ import annotations

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from agent_foundry import qualification as QUAL

ROOT = Path(__file__).resolve().parent.parent


class QualificationMatrixTests(unittest.TestCase):
    def _candidate(self):
        return {"fingerprint_sha256": "a" * 64, "file_count": 1, "candidate_revision": "test"}

    def test_profile_declared_and_status_to_overall(self):
        profile = QUAL.declare_profile()
        self.assertEqual(profile["profile_id"], QUAL.PROFILE_ID)
        self.assertEqual(profile["mandatory_gates"], list(QUAL.GATE_IDS))
        self.assertIn("not relaxed", profile["relaxation_policy"])
        self.assertEqual([gate.gate_id for gate in QUAL.GATES], list(QUAL.GATE_IDS))

        missing = QUAL.build_matrix(candidate=self._candidate(), evidence={})
        self.assertEqual(missing["overall_status"], "NOT_QUALIFIED")
        self.assertFalse(missing["qualified"])
        self.assertFalse(missing["release_authorized"])
        self.assertTrue(missing["human_authorization_required"])
        self.assertEqual(missing["counts"]["NOT_RUN"], 14)
        self.assertTrue(all(gate["remediation"] for gate in missing["gates"]))

        all_pass = {
            gate: {
                "status": "PASS",
                "command": "pytest tests",
                "configuration": "offline",
                "artifacts": {"report": "sha256:" + "a" * 64},
                "reviewer": "tester",
                "evidence": "ok",
            }
            for gate in QUAL.GATE_IDS
        }
        qualified = QUAL.build_matrix(candidate=self._candidate(), evidence=all_pass)
        self.assertEqual(qualified["overall_status"], "QUALIFIED")
        self.assertTrue(qualified["qualified"])
        self.assertFalse(qualified["release_authorized"])
        self.assertTrue(qualified["human_authorization_required"])

        failed = dict(all_pass)
        failed["G3"] = {"status": "FAIL", "remediation": "fix critical"}
        fail_matrix = QUAL.build_matrix(candidate=self._candidate(), evidence=failed)
        self.assertEqual(fail_matrix["overall_status"], "FAIL")
        self.assertFalse(fail_matrix["qualified"])

        blocked = dict(all_pass)
        blocked["G13"] = {"status": "BLOCKED", "reviewer": "human"}
        blocked_matrix = QUAL.build_matrix(candidate=self._candidate(), evidence=blocked)
        self.assertEqual(blocked_matrix["overall_status"], "BLOCKED")

        partial = dict(all_pass)
        partial["G3"] = {"status": "PARTIAL_OFFLINE", "reviewer": "offline"}
        partial_matrix = QUAL.build_matrix(candidate=self._candidate(), evidence=partial)
        self.assertEqual(partial_matrix["overall_status"], "NOT_QUALIFIED")

        with self.assertRaises(ValueError):
            QUAL.build_matrix(candidate=self._candidate(), evidence={"G99": {"status": "PASS"}})
        with self.assertRaises(ValueError):
            QUAL.build_matrix(candidate=self._candidate(), evidence={"G3": {"status": "UNKNOWN"}})
        with self.assertRaises(ValueError):
            QUAL.build_matrix(
                candidate=self._candidate(),
                evidence={"G3": {"status": "PASS", "artifacts": ["bad"]}},
            )
        incomplete_pass = dict(all_pass)
        incomplete_pass["G3"] = {"status": "PASS", "reviewer": "tester"}
        with self.assertRaises(ValueError):
            QUAL.build_matrix(candidate=self._candidate(), evidence=incomplete_pass)
        bad_artifact = dict(all_pass)
        bad_artifact["G3"] = {**all_pass["G3"], "artifacts": {"report": "MISSING"}}
        with self.assertRaises(ValueError):
            QUAL.build_matrix(candidate=self._candidate(), evidence=bad_artifact)
        mixed_keys = dict(all_pass)
        mixed_keys["G3"] = {
            **all_pass["G3"],
            "artifacts": {1: "a" * 64, "b": "b" * 64},
        }
        mixed_matrix = QUAL.build_matrix(candidate=self._candidate(), evidence=mixed_keys)
        self.assertEqual(list(mixed_matrix["gates"][3]["artifacts"]), ["1", "b"])
        with self.assertRaises(ValueError):
            QUAL.build_matrix(
                candidate={"fingerprint_sha256": "not-a-digest", "candidate_revision": "test"},
                evidence={},
            )
        with self.assertRaises(ValueError):
            QUAL.build_matrix(
                candidate={"fingerprint_sha256": "a" * 64, "candidate_revision": ""},
                evidence={},
            )

    def test_fingerprint_changes_with_source_and_ignores_generated_excludes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "agent_foundry").mkdir()
            (root / "tests").mkdir()
            (root / "evals" / "qualification").mkdir(parents=True)
            (root / "agent_foundry" / "a.py").write_text("VALUE = 1\n", encoding="utf-8")
            (root / "tests" / "test_a.py").write_text("def test_a(): pass\n", encoding="utf-8")
            (root / "package.json").write_text('{"name":"x","version":"1"}\n', encoding="utf-8")
            first = QUAL.candidate_fingerprint(root)
            self.assertEqual(len(first["fingerprint_sha256"]), 64)
            self.assertEqual(first["file_count"], 3)
            (root / "evals" / "qualification" / "matrix.json").write_text("{}", encoding="utf-8")
            (root / "web").mkdir()
            (root / "web" / "index.html").write_text("generated", encoding="utf-8")
            ignored = QUAL.candidate_fingerprint(root)
            self.assertEqual(first["fingerprint_sha256"], ignored["fingerprint_sha256"])
            (root / "agent_foundry" / "a.py").write_text("VALUE = 2\n", encoding="utf-8")
            changed = QUAL.candidate_fingerprint(root)
            self.assertNotEqual(first["fingerprint_sha256"], changed["fingerprint_sha256"])

    def test_fingerprint_ignores_symlinked_file(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "candidate"
            (root / "agent_foundry").mkdir(parents=True)
            (root / "agent_foundry" / "a.py").write_text("VALUE = 1\n", encoding="utf-8")
            first = QUAL.candidate_fingerprint(root)
            outside = Path(d) / "outside.py"
            outside.write_text("SECRET = 1\n", encoding="utf-8")
            link = root / "agent_foundry" / "link.py"
            try:
                link.symlink_to(outside)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation unavailable on this platform")
            linked = QUAL.candidate_fingerprint(root)
            self.assertEqual(first["fingerprint_sha256"], linked["fingerprint_sha256"])

    def test_json_rendering_is_deterministic(self):
        matrix = QUAL.build_matrix(candidate=self._candidate(), evidence={})
        first = QUAL.matrix_to_json(matrix)
        second = QUAL.matrix_to_json(matrix)
        self.assertEqual(first, second)
        self.assertEqual(json.loads(first)["schema_version"], 1)


class QualificationScriptTests(unittest.TestCase):
    def _load_script(self):
        path = ROOT / "scripts" / "qualification.py"
        spec = importlib.util.spec_from_file_location("qualification_script", path)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        return module

    def test_offline_cli_matrix_statuses_and_drift_check_without_network(self):
        script = self._load_script()
        self.assertEqual(script.ROOT, ROOT)
        with (
            tempfile.TemporaryDirectory() as d,
            patch("socket.socket", side_effect=AssertionError("network call attempted")),
        ):
            out = Path(d) / "matrix.json"
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = script.main(["--out", str(out), "--revision", "test-rev"])
            self.assertEqual(code, 0)
            matrix = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(matrix["overall_status"], "BLOCKED")
            self.assertFalse(matrix["qualified"])
            self.assertFalse(matrix["release_authorized"])
            self.assertEqual(matrix["candidate"]["candidate_revision"], "test-rev")
            gates = {gate["gate"]: gate for gate in matrix["gates"]}
            self.assertEqual(gates["G3"]["status"], "PARTIAL_OFFLINE")
            self.assertEqual(gates["G4"]["status"], "PARTIAL_OFFLINE")
            self.assertEqual(gates["G7"]["status"], "PARTIAL_OFFLINE")
            self.assertEqual(gates["G13"]["status"], "BLOCKED")
            self.assertEqual(gates["G0"]["status"], "NOT_RUN")
            self.assertEqual(gates["G1"]["status"], "NOT_RUN")
            self.assertEqual(gates["G2"]["status"], "NOT_RUN")
            self.assertIn("recover_code", gates["G4"]["evidence"])
            self.assertIn("UNTRUSTED_DATA_DENIED", gates["G7"]["evidence"])
            self.assertNotIn("MISSING", gates["G7"]["artifacts"].values())
            self.assertNotIn("MISSING", gates["G5"]["artifacts"].values())
            self.assertNotIn("MISSING", gates["G9"]["artifacts"].values())
            self.assertTrue(all(gate["required_evidence"] for gate in matrix["gates"]))
            self.assertIn("git_head", matrix["candidate"]["git"])
            # Same input/revision reproduces identical matrix and passes --check.
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                check_code = script.main(["--out", str(out), "--revision", "test-rev", "--check"])
            self.assertEqual(check_code, 0)
            with redirect_stdout(io.StringIO()):
                modified_code = script.main(
                    ["--out", str(out), "--revision", "different-rev", "--check"]
                )
            self.assertEqual(modified_code, 1)
            with redirect_stdout(io.StringIO()):
                missing_code = script.main(["--out", str(Path(d) / "missing.json"), "--check"])
            self.assertEqual(missing_code, 1)
            canonical = out.read_bytes()
            try:
                out.write_bytes(canonical.replace(b"\n", b"\r\n"))
                with redirect_stdout(io.StringIO()):
                    crlf_code = script.main(
                        ["--out", str(out), "--revision", "test-rev", "--check"]
                    )
                self.assertEqual(crlf_code, 1)
            finally:
                out.write_bytes(canonical)


if __name__ == "__main__":
    unittest.main()
