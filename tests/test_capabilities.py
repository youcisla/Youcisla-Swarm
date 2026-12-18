"""S2-02 versioned host capability negotiation tests."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_foundry import capabilities as CAP

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "host-capabilities.py"
SPEC = importlib.util.spec_from_file_location("host_capabilities_script", SCRIPT)
SCRIPT_MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(SCRIPT_MODULE)


class CapabilityDescriptorTests(unittest.TestCase):
    def _valid(self, **capabilities):
        return {
            "schema_version": 1,
            "adapter": "example-host",
            "host_version": "2.4",
            "capabilities": capabilities
            or {"discovery": "native", "tools": "adapter", "hooks": "partial"},
        }

    def test_parse_roundtrip_and_effective_states(self):
        descriptor = CAP.parse_descriptor(self._valid())
        self.assertEqual(descriptor.state("discovery"), "native")
        self.assertTrue(descriptor.is_available("discovery"))
        self.assertTrue(descriptor.is_native("discovery"))
        self.assertTrue(descriptor.is_available("tools"))
        self.assertFalse(descriptor.is_available("hooks"))
        self.assertTrue(descriptor.is_available("hooks", allow_partial=True))
        self.assertEqual(descriptor.state("recovery"), "unknown")
        self.assertEqual(descriptor.effective_state("recovery"), "unsupported")
        self.assertFalse(descriptor.is_available("recovery"))
        self.assertEqual(CAP.parse_descriptor(descriptor.to_dict()), descriptor)

    def test_parse_rejects_malformed_shapes(self):
        bad_version = self._valid()
        bad_version["schema_version"] = 2
        with self.assertRaises(CAP.CapabilityError):
            CAP.parse_descriptor(bad_version)
        bad_state = self._valid(discovery="maybe")
        with self.assertRaises(CAP.CapabilityError):
            CAP.parse_descriptor(bad_state)
        unknown_name = self._valid(telepathy="native")
        with self.assertRaises(CAP.CapabilityError):
            CAP.parse_descriptor(unknown_name)
        with self.assertRaises(CAP.CapabilityError):
            CAP.parse_descriptor(["not", "a", "dict"])
        with self.assertRaises(CAP.CapabilityError):
            CAP.parse_descriptor({"schema_version": 1, "adapter": "", "capabilities": {}})

    def test_load_falls_back_conservatively_for_newer_or_malformed_descriptors(self):
        future = self._valid(discovery="native")
        future["schema_version"] = 2
        resolution = CAP.load_descriptor(future)
        self.assertTrue(resolution.fallback_used)
        self.assertTrue(resolution.warnings)
        self.assertTrue(
            all(value == "unsupported" for value in resolution.descriptor.capabilities.values())
        )
        self.assertEqual(resolution.descriptor.adapter, "example-host")
        malformed = CAP.load_descriptor("{not json")
        self.assertTrue(malformed.fallback_used)
        self.assertEqual(malformed.descriptor.effective_state("discovery"), "unsupported")
        json_array = CAP.load_descriptor("[1]")
        self.assertTrue(json_array.fallback_used)
        self.assertTrue(
            any("JSON" in warning or "object" in warning for warning in json_array.warnings)
        )
        missing = CAP.load_descriptor(ROOT / "missing-capabilities-descriptor.json")
        self.assertTrue(missing.fallback_used)
        self.assertTrue(missing.warnings)

    def test_detect_never_guesses_from_host_name_and_handles_absent_tools(self):
        assumed = CAP.detect_capabilities(adapter="claude-code", host_version="9.9")
        self.assertFalse(assumed.descriptor.is_available("discovery"))
        self.assertEqual(assumed.descriptor.effective_state("tools"), "unsupported")
        self.assertTrue(
            all(value == "unknown" for value in assumed.descriptor.capabilities.values())
        )
        probed = CAP.detect_capabilities(
            adapter="claude-code",
            probes={"discovery": True, "tools": False, "hooks": {"state": "partial"}},
            declared={"context": "adapter"},
        )
        self.assertTrue(probed.descriptor.is_native("discovery"))
        self.assertFalse(probed.descriptor.is_available("tools"))
        self.assertFalse(probed.descriptor.is_available("hooks"))
        self.assertTrue(probed.descriptor.is_available("context"))
        self.assertEqual(probed.descriptor.effective_state("approvals"), "unsupported")
        with self.assertRaises(CAP.CapabilityError):
            CAP.detect_capabilities(adapter="x", probes={"tools": "sometimes"})

    def test_real_adapter_descriptors_come_from_verified_matrix(self):
        claude = CAP.descriptor_from_matrix("claude-code")
        self.assertEqual(claude.effective_state("discovery"), "native")
        self.assertEqual(claude.effective_state("hooks"), "adapter")
        self.assertTrue(claude.is_available("hooks"))
        codex = CAP.descriptor_from_matrix("codex")
        self.assertEqual(codex.effective_state("hooks"), "unsupported")
        self.assertFalse(codex.is_available("hooks"))
        self.assertEqual(codex.effective_state("model_effort"), "partial")
        self.assertFalse(codex.is_available("model_effort"))
        hermes = CAP.descriptor_from_matrix("hermes")
        self.assertEqual(hermes.effective_state("tools"), "partial")
        self.assertEqual(hermes.effective_state("hooks"), "unsupported")
        cursor = CAP.descriptor_from_matrix("cursor")
        self.assertEqual(cursor.effective_state("hooks"), "partial")
        future = CAP.descriptor_from_matrix("claude-code", host_version="9.9")
        self.assertTrue(all(state == "unknown" for state in future.capabilities.values()))
        self.assertFalse(future.is_available("discovery"))
        unversioned = CAP.descriptor_from_matrix("claude-code", host_version="")
        self.assertFalse(unversioned.is_available("discovery"))
        with self.assertRaises(CAP.CapabilityError):
            CAP.descriptor_from_matrix("unknown-harness")

        # Documented support rows agree with the published matrix document.
        rendered = CAP.render_support_matrix_markdown()
        doc = (ROOT / "docs" / "host-capabilities.md").read_text(encoding="utf-8")
        for line in rendered.splitlines():
            self.assertIn(line, doc)
        self.assertEqual(
            {row["harness"] for row in CAP.SUPPORT_MATRIX},
            {
                "claude-code",
                "claude-project",
                "codex",
                "cursor",
                "gemini-cli",
                "opencode",
                "hermes",
                "antigravity",
                "codebuddy",
                "joycode",
                "qwen",
                "kimi",
                "openclaw",
                "zed",
            },
        )
        package_version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
        for row in CAP.SUPPORT_MATRIX:
            self.assertEqual(row["adapter_version"], package_version)
            for name in CAP.CAPABILITY_NAMES:
                self.assertIn(row[name], CAP.CAPABILITY_STATES)

    def test_manual_partial_descriptor_to_dict_is_safe(self):
        partial = CAP.CapabilityDescriptor(
            schema_version=1,
            adapter="manual",
            host_version="",
            capabilities={"discovery": "native"},
        )
        payload = partial.to_dict()
        self.assertEqual(payload["capabilities"]["discovery"], "native")
        self.assertEqual(payload["capabilities"]["tools"], "unknown")
        self.assertEqual(len(payload["capabilities"]), len(CAP.CAPABILITY_NAMES))

    def test_real_installer_target_list_matches_matrix(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        proc = subprocess.run(
            [node, str(ROOT / "scripts" / "install.js"), "--list"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        targets = set()
        for line in proc.stdout.splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and parts[1] == "✓":
                targets.add(parts[0])
        self.assertEqual(targets, {row["harness"] for row in CAP.SUPPORT_MATRIX})

    def test_capability_paths_make_no_network_calls(self):
        with patch("socket.socket", side_effect=AssertionError("network call attempted")):
            descriptor = CAP.parse_descriptor(self._valid())
            descriptor.effective_state("tools")
            CAP.load_descriptor(json.dumps(self._valid()))
            CAP.detect_capabilities(adapter="x", probes={"tools": True})
            CAP.render_support_matrix_markdown()

    def test_cli_matrix_and_descriptor_fallback(self):
        matrix = subprocess.run(
            [sys.executable, str(SCRIPT), "--matrix", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(matrix.returncode, 0, matrix.stderr)
        rows = json.loads(matrix.stdout)
        self.assertEqual(len(rows), 14)
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "descriptor.json"
            good.write_text(json.dumps(self._valid()), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--descriptor", str(good), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(json.loads(proc.stdout)["ok"])
            bad = Path(tmp) / "future.json"
            bad.write_text(json.dumps({"schema_version": 2, "adapter": "x"}), encoding="utf-8")
            failed = subprocess.run(
                [sys.executable, str(SCRIPT), "--descriptor", str(bad), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(failed.returncode, 1)
            payload = json.loads(failed.stdout)
            self.assertTrue(payload["fallback_used"])
            self.assertTrue(all(state == "unsupported" for state in payload["effective"].values()))


if __name__ == "__main__":
    unittest.main()
