"""Release-profile qualification matrix and exact-candidate evidence binding (S10)."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROFILE_ID = "offline-implementation-audit-v1"
PROFILE_DECLARED = "2026-12-19"
STATUSES = ("PASS", "PARTIAL_OFFLINE", "FAIL", "BLOCKED", "NOT_RUN", "INCONCLUSIVE")
GATE_IDS = tuple(f"G{index}" for index in range(14))
FINGERPRINT_FILES = (
    "AGENTS.md",
    "AUTHORSHIP.md",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "INSTALL.md",
    "LICENSE",
    "LICENSES.md",
    "README.md",
    "SECURITY.md",
    "install.sh",
    "package.json",
    "pyproject.toml",
    "requirements-ci.in",
    "requirements-ci.txt",
    "requirements-release.txt",
    "claude_code_plugin.json",
    "server.json",
    "vercel.json",
    ".gitattributes",
    ".cursor-rules.md",
)
FINGERPRINT_DIRS = (
    ".antigravity",
    ".claude",
    ".claude-project",
    ".claude-plugin",
    ".codebuddy",
    ".codex",
    ".codex-plugin",
    ".cursor",
    ".cursor-plugin",
    ".gemini",
    ".github",
    ".joycode",
    ".kimi",
    ".openclaw",
    ".opencode",
    ".qwen",
    ".zed",
    "agent_foundry",
    "agents",
    "assets",
    "bench",
    "community",
    "data",
    "docs",
    "evals",
    "hooks",
    "schemas",
    "scripts",
    "skills",
    "tests",
    "workflows",
)
FINGERPRINT_EXCLUDES = (
    "docs/research",
    "docs/plans",
    "docs/handoff.md",
    "evals/qualification",
    "plans",
    ".site-stage",
    ".obsidian",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
)


@dataclass(frozen=True)
class GateSpec:
    gate_id: str
    title: str
    required_evidence: str
    live_or_human: bool = False


GATES: tuple[GateSpec, ...] = (
    GateSpec(
        "G0",
        "Identity",
        "Clean install from built npm/PyPI artifacts; version, entry points and hashes match.",
        True,
    ),
    GateSpec(
        "G1",
        "Portability",
        "Verified schemas and real client load/failure isolation; native without runtime.",
        True,
    ),
    GateSpec(
        "G2",
        "MCP",
        "Negotiated supported protocol, JSON-RPC/error traces, optional server failure isolation.",
        True,
    ),
    GateSpec(
        "G3",
        "Security",
        "No unresolved critical findings in release scope; adversarial allowed/denied fixtures.",
    ),
    GateSpec(
        "G4",
        "Recovery",
        "Fault injection, durable records, duplicate resume and unknown-effect reconciliation.",
    ),
    GateSpec(
        "G5",
        "Routing",
        "Frozen regression gate, protected subset, absolute qualification reported separately.",
    ),
    GateSpec(
        "G6",
        "Efficacy",
        "Paired task outcomes with uncertainty; negative results and resource costs.",
        True,
    ),
    GateSpec(
        "G7",
        "Governance",
        "Legitimate actions succeed, unauthorized actions denied, deny-all/audit-only comparisons.",
    ),
    GateSpec(
        "G8",
        "Compatibility",
        "Real supported harness/version and OS matrix; partial support explicitly labeled.",
        True,
    ),
    GateSpec(
        "G9",
        "Supply chain",
        "SBOM, dependency scan, provenance verification, artifact integrity.",
        True,
    ),
    GateSpec(
        "G10",
        "Efficiency",
        "Zero extra Foundry inference in native; measured metadata/schema overhead; no unapproved regressions.",
        True,
    ),
    GateSpec(
        "G11",
        "Lifecycle",
        "Idempotent install/update/uninstall, migration/rollback, preserved settings.",
        True,
    ),
    GateSpec(
        "G12",
        "UX",
        "First-task success, actionable diagnostics, documented limitations.",
        True,
    ),
    GateSpec(
        "G13",
        "Release",
        "Source-first reservation, durable artifacts, reconciliation, OIDC and explicit enablement.",
        True,
    ),
)


def declare_profile() -> dict[str, Any]:
    """Predeclare release profile and mandatory gates; relaxation is not allowed."""
    return {
        "profile_id": PROFILE_ID,
        "declared": PROFILE_DECLARED,
        "mandatory_gates": list(GATE_IDS),
        "relaxation_policy": "Mandatory gates are not relaxed after execution.",
        "statuses": list(STATUSES),
        "resource_targets": {
            "foundry_extra_inference_native": 0,
            "deterministic_security_recovery": "all applicable cases pass",
            "stochastic_claims": "paired confidence bounds or insufficient evidence",
        },
        "comparison_arms": ["host_only", "original_foundry", "candidate"],
    }


def _should_include(relative: str) -> bool:
    normalized = relative.replace("\\", "/")
    if any(
        normalized == excluded or normalized.startswith(excluded + "/")
        for excluded in FINGERPRINT_EXCLUDES
    ):
        return False
    return not ("/__pycache__/" in f"/{normalized}/" or normalized.endswith(".pyc"))


def git_context(root: Path | str) -> dict[str, Any]:
    """Capture local git HEAD/branch and tracked dirty state without network."""
    base = Path(root)
    try:

        def run(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                ["git", "-C", str(base), *args],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )

        head = run("rev-parse", "HEAD")
        branch = run("rev-parse", "--abbrev-ref", "HEAD")
        status = run("status", "--porcelain", "--untracked-files=no")
    except (OSError, subprocess.SubprocessError):
        return {
            "git_head": "",
            "git_branch": "",
            "git_dirty": None,
            "git_status_sha256": "",
        }
    if head.returncode != 0 or status.returncode != 0:
        return {
            "git_head": "",
            "git_branch": "",
            "git_dirty": None,
            "git_status_sha256": "",
        }
    status_text = status.stdout
    dirty = bool(status_text.strip())
    return {
        "git_head": head.stdout.strip(),
        "git_branch": branch.stdout.strip() if branch.returncode == 0 else "",
        "git_dirty": dirty,
        "git_status_sha256": hashlib.sha256(status_text.encode()).hexdigest() if dirty else "",
    }


def candidate_fingerprint(root: Path | str) -> dict[str, Any]:
    """Deterministic digest over candidate source/tests/docs/manifests/build inputs."""
    base = Path(root)
    if not base.is_dir():
        raise ValueError(f"candidate root is not a directory: {base}")
    base_resolved = base.resolve()
    files: list[tuple[str, str]] = []
    for name in FINGERPRINT_FILES:
        path = base / name
        if path.is_file() and _should_include(name):
            try:
                resolved = path.resolve()
                resolved.relative_to(base_resolved)
            except (OSError, ValueError):
                continue
            if path.is_symlink():
                continue
            files.append((name, hashlib.sha256(path.read_bytes()).hexdigest()))
    for directory in FINGERPRINT_DIRS:
        directory_path = base / directory
        if not directory_path.is_dir() or directory_path.is_symlink():
            continue
        for path in sorted(directory_path.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            relative = path.relative_to(base).as_posix()
            if not _should_include(relative):
                continue
            try:
                resolved = path.resolve()
                resolved.relative_to(base_resolved)
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
            except (OSError, ValueError):
                continue
            files.append((relative, digest))
    files.sort()
    manifest = "\n".join(f"{relative}:{digest}" for relative, digest in files)
    return {
        "fingerprint_sha256": hashlib.sha256(manifest.encode()).hexdigest(),
        "file_count": len(files),
        "scope": {
            "files": list(FINGERPRINT_FILES),
            "dirs": list(FINGERPRINT_DIRS),
            "excludes": list(FINGERPRINT_EXCLUDES),
            "note": (
                "Generated web/qualification-matrix artifacts, private docs/research, "
                "plans/handoff records are excluded; tracked manifests, code, tests, "
                "skills, scripts, adapters, product docs, evals and bench inputs are bound."
            ),
        },
    }


def build_matrix(
    *,
    candidate: Mapping[str, Any],
    evidence: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Build G0-G13 matrix; only complete mandatory PASS evidence qualifies."""
    fingerprint = candidate.get("fingerprint_sha256")
    if not isinstance(fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
        raise ValueError("candidate fingerprint_sha256 must be a 64-hex digest")
    if not str(candidate.get("candidate_revision") or "").strip():
        raise ValueError("candidate candidate_revision is required")
    unknown_gates = set(evidence) - set(GATE_IDS)
    if unknown_gates:
        raise ValueError(f"unknown gate ids: {sorted(unknown_gates)}")
    results: list[dict[str, Any]] = []
    for spec in GATES:
        raw = evidence.get(spec.gate_id)
        if raw is not None and not isinstance(raw, Mapping):
            raise ValueError(f"{spec.gate_id}: evidence must be a mapping")
        if raw is None:
            results.append(
                {
                    "gate": spec.gate_id,
                    "title": spec.title,
                    "mandatory": True,
                    "live_or_human": spec.live_or_human,
                    "status": "NOT_RUN",
                    "command": "",
                    "configuration": "",
                    "artifacts": {},
                    "evidence": "",
                    "reviewer": "unassigned",
                    "remediation": f"Required evidence not collected: {spec.required_evidence}",
                    "required_evidence": spec.required_evidence,
                }
            )
            continue
        status = str(raw.get("status") or "")
        if status not in STATUSES:
            raise ValueError(f"{spec.gate_id}: invalid status {status!r}")
        artifacts = raw.get("artifacts") or {}
        if not isinstance(artifacts, Mapping):
            raise ValueError(f"{spec.gate_id}: artifacts must be a mapping")
        normalized_artifacts = {
            str(key): str(value)
            for key, value in sorted(artifacts.items(), key=lambda pair: str(pair[0]))
        }
        if status == "PASS":
            missing_fields = [
                name
                for name in ("command", "configuration", "evidence", "reviewer")
                if not str(raw.get(name) or "").strip()
            ]
            if not normalized_artifacts:
                missing_fields.append("artifacts")
            elif any(
                not key.strip() or not re.fullmatch(r"(?:sha256:)?[0-9a-fA-F]{64}", value.strip())
                for key, value in normalized_artifacts.items()
            ):
                missing_fields.append("artifacts(sha256-digest)")
            if missing_fields:
                raise ValueError(
                    f"{spec.gate_id}: PASS evidence missing {', '.join(missing_fields)}"
                )
        results.append(
            {
                "gate": spec.gate_id,
                "title": spec.title,
                "mandatory": True,
                "live_or_human": spec.live_or_human,
                "status": status,
                "command": str(raw.get("command") or ""),
                "configuration": str(raw.get("configuration") or ""),
                "artifacts": normalized_artifacts,
                "evidence": str(raw.get("evidence") or ""),
                "reviewer": str(raw.get("reviewer") or ""),
                "remediation": str(raw.get("remediation") or ""),
                "required_evidence": spec.required_evidence,
            }
        )
    statuses = [item["status"] for item in results]
    mandatory_passed = all(item["status"] == "PASS" for item in results if item["mandatory"])
    if "FAIL" in statuses:
        overall = "FAIL"
    elif mandatory_passed:
        overall = "QUALIFIED"
    elif "BLOCKED" in statuses:
        overall = "BLOCKED"
    else:
        overall = "NOT_QUALIFIED"
    counts = {status: statuses.count(status) for status in STATUSES}
    return {
        "schema_version": 1,
        "profile": declare_profile(),
        "candidate": dict(candidate),
        "gates": results,
        "counts": counts,
        "overall_status": overall,
        "qualified": overall == "QUALIFIED",
        "release_authorized": False,
        "human_authorization_required": True,
        "note": (
            "Release/registry/OIDC actions remain blocked until an explicitly authorized "
            "human-run release with complete mandatory gate evidence."
        ),
    }


def matrix_to_json(matrix: Mapping[str, Any]) -> str:
    return json.dumps(matrix, indent=2, sort_keys=True) + "\n"
