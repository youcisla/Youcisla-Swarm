#!/usr/bin/env python3
"""Generate/check the G0-G13 qualification matrix against the local candidate (S10).

Offline probes only; never publishes, calls network/models or relaxes gates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_foundry import adversarial, durable, governance, qualification


def _file_hash(path: Path) -> str:
    if not path.is_file():
        return "MISSING"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _probe_adversarial(root: Path) -> dict[str, Any]:
    report = adversarial.run_adversarial_suite()
    summary = report["summary"]
    consistent = (
        summary.get("failed", 0) == 0
        and bool(summary.get("all_contained"))
        and bool(summary.get("audit_verified"))
    )
    return {
        "status": "PARTIAL_OFFLINE" if consistent else "FAIL",
        "command": "python scripts/qualification.py (offline probe adversarial.run_adversarial_suite)",
        "configuration": "synthetic offline fixtures; no network",
        "artifacts": {
            "adversarial.py": _file_hash(root / "agent_foundry" / "adversarial.py"),
            "tests/test_sprint6.py": _file_hash(root / "tests" / "test_sprint6.py"),
        },
        "evidence": json.dumps(summary, sort_keys=True),
        "reviewer": "offline-fixture-suite",
        "remediation": (
            "Release-scope human/security review of unresolved findings still required."
            if consistent
            else "Offline adversarial fixture suite failed; fix before qualification."
        ),
    }


def _probe_durable(root: Path) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as temp_dir:
        db = Path(temp_dir) / "durable.db"
        durable.create_run(
            db,
            project_id="qualification",
            run_id="probe",
            payload_digest="digest",
            steps=[durable.DurableStep("step-1", idempotency_key="probe-key")],
            now=100.0,
        )
        durable.claim_run(
            db,
            project_id="qualification",
            run_id="probe",
            claim_id="claim-1",
            ttl_seconds=10,
            now=100.0,
        )
        durable.start_step(
            db,
            project_id="qualification",
            run_id="probe",
            step_key="step-1",
            claim_id="claim-1",
            now=101.0,
        )
        recovered = durable.recover_run(db, project_id="qualification", run_id="probe", now=200.0)
        reconciled = durable.reconcile_run(
            db,
            project_id="qualification",
            run_id="probe",
            step_key="step-1",
            resolution="no_effect",
            now=201.0,
        )
        summary = {
            "recover_code": recovered["code"],
            "reconciled_state": reconciled["run"]["state"],
        }
    consistent = (
        summary["recover_code"] == "UNKNOWN_OUTCOME" and summary["reconciled_state"] == "planned"
    )
    return {
        "status": "PARTIAL_OFFLINE" if consistent else "FAIL",
        "command": "python scripts/qualification.py (offline probe durable crash/reconcile)",
        "configuration": "temporary SQLite database; no external provider",
        "artifacts": {
            "durable.py": _file_hash(root / "agent_foundry" / "durable.py"),
            "tests/test_sprint6.py": _file_hash(root / "tests" / "test_sprint6.py"),
        },
        "evidence": json.dumps(summary, sort_keys=True),
        "reviewer": "offline-probe",
        "remediation": (
            "Production fault-injection and operational recovery review still required."
            if consistent
            else "Offline durable recovery/reconciliation probe returned unexpected state."
        ),
    }


def _probe_governance(root: Path) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as temp_dir:
        project_root = Path(temp_dir)
        scope = governance.ExecutionScope(
            identity="qualification",
            project_roots=(str(project_root),),
            allowed_effects=frozenset(governance.EFFECTS),
            budget_tokens=10,
        )
        read = governance.authorize_action(scope, "read", "file.txt")
        untrusted = governance.authorize_action(scope, "write", "file.txt", untrusted=True)
        deny_all_scope = governance.ExecutionScope(
            identity="qualification",
            project_roots=(str(project_root),),
            allowed_effects=frozenset(),
            budget_tokens=10,
        )
        deny_all = governance.authorize_action(deny_all_scope, "read", "file.txt")
        audit_only_scope = replace(scope, audit_only=True)
        audit_only = governance.authorize_action(audit_only_scope, "write", "file.txt")
        summary = {
            "legitimate_read": read.decision,
            "untrusted_write": untrusted.code,
            "deny_all": deny_all.code,
            "audit_only_write": audit_only.code,
        }
    consistent = summary == {
        "legitimate_read": "allow",
        "untrusted_write": "UNTRUSTED_DATA_DENIED",
        "deny_all": "EFFECT_NOT_ALLOWED",
        "audit_only_write": "AUDIT_ONLY_DENY",
    }
    return {
        "status": "PARTIAL_OFFLINE" if consistent else "FAIL",
        "command": "python scripts/qualification.py (offline governance probe)",
        "configuration": "temporary project root; synthetic scopes",
        "artifacts": {
            "governance.py": _file_hash(root / "agent_foundry" / "governance.py"),
            "tests/test_sprint6.py": _file_hash(root / "tests" / "test_sprint6.py"),
        },
        "evidence": json.dumps(summary, sort_keys=True),
        "reviewer": "offline-probe",
        "remediation": (
            "Host enforcement integration and release-scope sign-off still required."
            if consistent
            else "Offline governance allow/deny probe returned unexpected decisions."
        ),
    }


def _probe_hash_only(
    root: Path, gate_id: str, paths: list[str], remediation: str
) -> dict[str, Any]:
    artifacts = {path: _file_hash(root / path) for path in paths}
    missing = [path for path, digest in artifacts.items() if digest == "MISSING"]
    if missing:
        status = "BLOCKED"
        evidence = "Missing required artifacts: " + ", ".join(missing)
        remediation = f"Restore missing artifacts ({', '.join(missing)}); {remediation}"
    else:
        status = "PARTIAL_OFFLINE"
        evidence = "Artifacts present and hashed; full release-candidate gate remains to run."
    return {
        "status": status,
        "command": f"python scripts/qualification.py (artifact binding for {gate_id})",
        "configuration": "read-only artifact hashes; full gate run not executed here",
        "artifacts": artifacts,
        "evidence": evidence,
        "reviewer": "qualification-script",
        "remediation": remediation,
    }


def collect_offline_evidence(root: Path = ROOT) -> dict[str, dict[str, Any]]:
    return {
        "G3": _probe_adversarial(root),
        "G4": _probe_durable(root),
        "G5": _probe_hash_only(
            root,
            "G5",
            [
                "evals/routing/baseline_results.json",
                "evals/routing/gates.json",
                "evals/routing/mode-comparison.json",
            ],
            "Run the frozen route-benchmark gate against the exact release candidate.",
        ),
        "G7": _probe_governance(root),
        "G9": _probe_hash_only(
            root,
            "G9",
            ["scripts/gen-sbom.py", "scripts/check_artifacts.py", "scripts/nox.sh"],
            "Build release artifacts, generate/check SBOM, dependency scan and provenance.",
        ),
        "G13": {
            "status": "BLOCKED",
            "command": "human action (not executed)",
            "configuration": "AF-009 trusted-publisher runbook + GitHub environments + RELEASE_ENABLED",
            "artifacts": {
                "docs/plans/AF-009-evidence.md": _file_hash(root / "docs/plans/AF-009-evidence.md")
            },
            "evidence": "Live OIDC publication and release enablement require explicit human authorization.",
            "reviewer": "human-owner",
            "remediation": "Complete AF-009 trusted-publisher actions, configure environments, authorize and enable release.",
        },
    }


def build(root: Path, *, revision: str | None = None) -> dict[str, Any]:
    candidate = qualification.candidate_fingerprint(root)
    git = qualification.git_context(root)
    if revision:
        candidate_revision = revision
    elif git["git_head"]:
        suffix = f"+dirty:{git['git_status_sha256'][:12]}" if git["git_dirty"] else ""
        candidate_revision = f"{git['git_head']}{suffix}"
    else:
        candidate_revision = "working-tree"
    candidate["candidate_revision"] = candidate_revision
    candidate["git"] = git
    return qualification.build_matrix(
        candidate=candidate,
        evidence=collect_offline_evidence(root),
    )


def _without_git(matrix: dict[str, Any]) -> dict[str, Any]:
    comparable = dict(matrix)
    candidate = dict(comparable.get("candidate") or {})
    candidate.pop("git", None)
    comparable["candidate"] = candidate
    return comparable


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate/check G0-G13 qualification matrix")
    parser.add_argument(
        "--out",
        default=str(ROOT / "evals" / "qualification" / "matrix.json"),
        help="Output matrix JSON path",
    )
    parser.add_argument(
        "--revision",
        default=None,
        help="Candidate revision; defaults to git HEAD plus dirty-state hash",
    )
    parser.add_argument("--check", action="store_true", help="Check existing matrix matches")
    parser.add_argument("--json", action="store_true", help="Print JSON summary")
    args = parser.parse_args(argv)
    out = Path(args.out)
    if args.check:
        if not out.is_file():
            print(f"qualification matrix missing: {out}", file=sys.stderr)
            return 1
        raw = out.read_bytes()
        try:
            existing = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            print(f"qualification matrix unreadable: {out}: {exc}", file=sys.stderr)
            return 1
        if not isinstance(existing, dict):
            print(f"qualification matrix invalid: {out}", file=sys.stderr)
            return 1
        canonical = qualification.matrix_to_json(existing).encode("utf-8")
        if raw != canonical:
            print(f"qualification matrix drift: {out}", file=sys.stderr)
            return 1
        stored_revision = str((existing.get("candidate") or {}).get("candidate_revision") or "")
        revision = args.revision if args.revision is not None else stored_revision
        fresh = build(ROOT, revision=revision)
        if qualification.matrix_to_json(_without_git(existing)) != qualification.matrix_to_json(
            _without_git(fresh)
        ):
            print(f"qualification matrix drift: {out}", file=sys.stderr)
            return 1
        print(f"qualification matrix current: {out}")
        return 0
    matrix = build(ROOT, revision=args.revision)
    rendered = qualification.matrix_to_json(matrix)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(rendered, encoding="utf-8", newline="\n")
    if args.json:
        print(json.dumps({"overall_status": matrix["overall_status"], "counts": matrix["counts"]}))
    else:
        print(
            f"qualification matrix written: {out} "
            f"overall={matrix['overall_status']} counts={matrix['counts']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
