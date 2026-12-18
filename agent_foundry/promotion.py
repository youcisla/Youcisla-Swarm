"""Requirement-gated, versioned and reversible learned-behavior promotion (S7-04)."""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import time
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import governance, policy
from .logging_db.connections import connect
from .logging_db.migrations import init_db
from .memory import is_raw_transcript

TARGET_SCOPES = ("project", "global")
PROMOTION_KINDS = ("fact", "behavior", "policy", "skill")
MIN_APPROVAL_KEY_BYTES = 16


@dataclass(frozen=True)
class PromotionRequest:
    candidate_id: str
    project_scope: str
    target_scope: str
    kind: str
    content: str
    provenance: tuple[str, ...]
    evidence_refs: tuple[str, ...] = ()
    validation_passed: bool = False
    security_passed: bool = False
    conflict_check_passed: bool = False
    independent_evaluation_passed: bool = False
    source_trusted: bool = False
    executable_skill_change: bool = False
    approved_by: str | None = None
    approval_digest: str | None = None
    approval_signature: str | None = None
    cross_project_recurrence: int = 0
    validation_report: Mapping[str, Any] | None = None
    security_report: Mapping[str, Any] | None = None
    conflict_report: Mapping[str, Any] | None = None
    evaluation_report: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        if not self.candidate_id or not self.project_scope or not self.content:
            raise ValueError("candidate_id, project_scope and content are required")
        if self.target_scope not in TARGET_SCOPES:
            raise ValueError(f"unknown target_scope {self.target_scope!r}")
        if self.kind not in PROMOTION_KINDS:
            raise ValueError(f"unknown promotion kind {self.kind!r}")
        if self.cross_project_recurrence < 0:
            raise ValueError("cross_project_recurrence must be non-negative")


def promotion_digest(request: PromotionRequest) -> str:
    body = {
        "candidate_id": request.candidate_id,
        "project_scope": request.project_scope,
        "target_scope": request.target_scope,
        "kind": request.kind,
        "content": request.content,
        "provenance": list(request.provenance),
        "evidence_refs": list(request.evidence_refs),
        "executable_skill_change": request.executable_skill_change,
    }
    rendered = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(rendered.encode()).hexdigest()


def _approval_message(digest: str, approved_by: str) -> bytes:
    return f"{approved_by}:{digest}".encode()


def sign_promotion_approval(request: PromotionRequest, approver: str, key: bytes) -> str:
    """Create an approver-signed HMAC approval token bound to approver + digest."""
    if not approver:
        raise ValueError("approver is required")
    if not isinstance(key, (bytes, bytearray)) or len(key) < MIN_APPROVAL_KEY_BYTES:
        raise ValueError("approval key must be at least 16 bytes")
    return hmac.new(
        bytes(key), _approval_message(promotion_digest(request), approver), hashlib.sha256
    ).hexdigest()


def requires_explicit_approval(request: PromotionRequest) -> bool:
    return (
        request.target_scope == "global"
        or request.executable_skill_change
        or request.kind in {"policy", "skill"}
    )


@dataclass(frozen=True)
class PromotionDecision:
    allowed: bool
    code: str
    reason: str
    digest: str
    approval_required: bool
    approval_used: bool
    cross_project_recurrence_used_as_authorization: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "code": self.code,
            "reason": self.reason,
            "digest": self.digest,
            "approval_required": self.approval_required,
            "approval_used": self.approval_used,
            "cross_project_recurrence_used_as_authorization": (
                self.cross_project_recurrence_used_as_authorization
            ),
        }


def _security_scan(request: PromotionRequest) -> tuple[list[str], bool]:
    combined = "\n".join([request.content, *request.provenance, *request.evidence_refs])
    risk_rules = list(governance.classify_content("tool", combined)["risk_rules"])
    outbound = policy.scan_text(combined, "outbound")
    has_secret = any(item.decision == "deny" for item in outbound)
    return risk_rules, has_secret


def _report_valid(report: Mapping[str, Any] | None, digest: str, kind: str) -> bool:
    if not isinstance(report, Mapping):
        return False
    if report.get("passed") is not True or report.get("subject_digest") != digest:
        return False
    if kind == "validation":
        checks = report.get("checks")
        if not isinstance(checks, list) or not checks:
            return False
    if kind == "security":
        rules = report.get("risk_rules", [])
        if not isinstance(rules, list) or rules:
            return False
    if kind == "conflict":
        conflicts = report.get("conflicts", [])
        if not isinstance(conflicts, list) or conflicts:
            return False
    if kind == "evaluation":
        samples = report.get("samples", 0)
        if not isinstance(samples, int) or isinstance(samples, bool) or samples < 1:
            return False
    return True


def evaluate_promotion(
    request: PromotionRequest,
    *,
    trusted_approver_keys: Mapping[str, bytes] | None = None,
) -> PromotionDecision:
    digest = promotion_digest(request)
    approval_required = requires_explicit_approval(request)

    def reject(code: str, reason: str) -> PromotionDecision:
        return PromotionDecision(False, code, reason, digest, approval_required, False)

    if not request.provenance:
        return reject("MISSING_PROVENANCE", "promotion requires explicit provenance")
    if not request.evidence_refs:
        return reject("MISSING_EVIDENCE", "promotion requires evidence references")
    if not request.source_trusted:
        return reject(
            "UNTRUSTED_SOURCE_DENIED",
            "untrusted content cannot be promoted to trusted instructions or behavior",
        )
    risk_rules, has_secret = _security_scan(request)
    if has_secret:
        return reject("SECRET_CONTENT_DENIED", "secret-like content cannot be promoted")
    if risk_rules:
        return reject(
            "POISONED_CONTENT_DENIED",
            "injection-like content cannot be promoted: " + ", ".join(risk_rules),
        )
    if not request.validation_passed:
        return reject("VALIDATION_FAILED", "candidate validation must pass")
    if not request.security_passed:
        return reject("SECURITY_CHECK_FAILED", "security check must pass before promotion")
    if not request.conflict_check_passed:
        return reject("CONFLICT_CHECK_FAILED", "conflict check against trusted rules must pass")
    if not request.independent_evaluation_passed:
        return reject("EVALUATION_FAILED", "independent evaluation must pass before promotion")
    if not _report_valid(request.validation_report, digest, "validation"):
        return reject("VALIDATION_REPORT_REQUIRED", "digest-bound validation report is required")
    if not _report_valid(request.security_report, digest, "security"):
        return reject("SECURITY_REPORT_REQUIRED", "digest-bound security report is required")
    if not _report_valid(request.conflict_report, digest, "conflict"):
        return reject("CONFLICT_REPORT_REQUIRED", "digest-bound conflict report is required")
    if not _report_valid(request.evaluation_report, digest, "evaluation"):
        return reject("EVALUATION_REPORT_REQUIRED", "digest-bound evaluation report is required")
    if approval_required:
        keys = trusted_approver_keys or {}
        if not request.approved_by or not request.approval_digest:
            return reject(
                "APPROVAL_REQUIRED",
                "explicit trusted approval is required for global, policy or executable promotions",
            )
        key = keys.get(request.approved_by)
        if key is None:
            return reject("APPROVAL_UNTRUSTED", "approver is not in the trusted approver key set")
        if len(key) < MIN_APPROVAL_KEY_BYTES:
            return reject("APPROVAL_INVALID", "approval key is too short")
        if request.approval_digest != digest:
            return reject("APPROVAL_INVALID", "approval digest does not match this promotion")
        if not request.approval_signature:
            return reject("APPROVAL_INVALID", "approval signature is required")
        expected = hmac.new(
            bytes(key), _approval_message(digest, request.approved_by), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(request.approval_signature, expected):
            return reject("APPROVAL_INVALID", "approval signature is invalid")
        return PromotionDecision(
            True,
            "APPROVED_GLOBAL_OR_EXECUTABLE",
            "all gates and explicit signed approval passed",
            digest,
            True,
            True,
        )
    return PromotionDecision(
        True,
        "PROJECT_PROMOTION_ALLOWED",
        "all local validation/security/conflict/evaluation gates passed",
        digest,
        False,
        False,
    )


def _iso(now: float | None) -> str:
    if now is None:
        return datetime.now(timezone.utc).isoformat()
    return datetime.fromtimestamp(float(now), tz=timezone.utc).isoformat()


def _rollback(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("ROLLBACK")
    except sqlite3.Error:
        pass


def _row_to_promotion(row: Sequence[Any]) -> dict[str, Any]:
    return {
        "promotion_id": row[0],
        "scope": row[1],
        "target_scope": row[2],
        "candidate_id": row[3],
        "kind": row[4],
        "content": row[5],
        "evidence_refs": json.loads(row[6]) if row[6] else [],
        "provenance": json.loads(row[7]) if row[7] else [],
        "approver": row[8],
        "approval_digest": row[9],
        "version": int(row[10]),
        "active": bool(row[11]),
        "created": row[12],
        "rolled_back_at": row[13],
        "rollback_reason": row[14],
        "approval_required": row[15] == 1 if len(row) > 15 else False,
        "rollback_approver": row[16] if len(row) > 16 else None,
    }


def promote_candidate(
    db_path: Path,
    request: PromotionRequest,
    *,
    trusted_approver_keys: Mapping[str, bytes] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    decision = evaluate_promotion(request, trusted_approver_keys=trusted_approver_keys)
    if not decision.allowed:
        return {"promoted": False, "decision": decision.to_dict()}
    if is_raw_transcript(request.content):
        return {
            "promoted": False,
            "decision": {
                **decision.to_dict(),
                "allowed": False,
                "code": "RAW_TRANSCRIPT_REJECTED",
            },
        }
    redacted = governance.redact_text(request.content)
    provenance = [governance.redact_text(item) for item in request.provenance]
    evidence = [governance.redact_text(item) for item in request.evidence_refs]
    scope = "global" if request.target_scope == "global" else request.project_scope
    stamp = _iso(now)
    init_db(db_path)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT MAX(version) FROM memory_promotions "
            "WHERE scope = ? AND target_scope = ? AND candidate_id = ?",
            (scope, request.target_scope, request.candidate_id),
        ).fetchone()
        version = int(row[0] or 0) + 1
        promotion_id = hashlib.sha256(
            f"{scope}\x00{request.target_scope}\x00{request.candidate_id}\x00{version}".encode()
        ).hexdigest()[:16]
        conn.execute(
            """UPDATE memory_promotions SET active = 0
                WHERE scope = ? AND target_scope = ? AND candidate_id = ? AND active = 1""",
            (scope, request.target_scope, request.candidate_id),
        )
        conn.execute(
            """INSERT INTO memory_promotions
               (promotion_id, scope, target_scope, candidate_id, kind, content,
                evidence_json, provenance_json, approver, approval_digest, version,
                active, created, rolled_back_at, rollback_reason, approval_required,
                rollback_approver)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, NULL, NULL, ?, NULL)""",
            (
                promotion_id,
                scope,
                request.target_scope,
                request.candidate_id,
                request.kind,
                redacted,
                json.dumps(evidence),
                json.dumps(provenance),
                request.approved_by,
                request.approval_digest,
                version,
                stamp,
                1 if decision.approval_required else 0,
            ),
        )
        conn.execute("COMMIT")
        stored = conn.execute(
            "SELECT * FROM memory_promotions WHERE promotion_id = ?", (promotion_id,)
        ).fetchone()
        result = _row_to_promotion(stored) if stored else None
        return {
            "promoted": True,
            "decision": decision.to_dict(),
            "promotion": result,
            "redacted": redacted != request.content,
        }
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def list_promotions(
    db_path: Path,
    *,
    scope: str | None = None,
    target_scope: str | None = None,
    candidate_id: str | None = None,
    active_only: bool = False,
) -> list[dict[str, Any]]:
    if not db_path.exists():
        return []
    init_db(db_path)
    clauses: list[str] = []
    params: list[Any] = []
    for column, value in (
        ("scope", scope),
        ("target_scope", target_scope),
        ("candidate_id", candidate_id),
    ):
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    if active_only:
        clauses.append("active = 1")
    sql = "SELECT * FROM memory_promotions"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY version, promotion_id"
    conn = connect(db_path)
    try:
        conn.row_factory = None
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()
    return [_row_to_promotion(row) for row in rows]


def export_promotions(db_path: Path, *, scope: str | None = None) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "scope": scope,
        "promotions": list_promotions(db_path, scope=scope),
    }


def delete_promotion(db_path: Path, *, promotion_id: str, scope: str, hard: bool = True) -> bool:
    if not db_path.exists():
        return False
    init_db(db_path)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        if hard:
            cur = conn.execute(
                "DELETE FROM memory_promotions WHERE promotion_id = ? AND scope = ?",
                (promotion_id, scope),
            )
        else:
            cur = conn.execute(
                """UPDATE memory_promotions
                      SET active = 0, rolled_back_at = ?, rollback_reason = 'deleted'
                    WHERE promotion_id = ? AND scope = ?""",
                (_iso(None), promotion_id, scope),
            )
        conn.execute("COMMIT")
        return cur.rowcount > 0
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def prune_promotions(
    db_path: Path, *, max_age_seconds: float, now: float | None = None
) -> dict[str, Any]:
    if max_age_seconds < 0:
        raise ValueError("max_age_seconds must be non-negative")
    if not db_path.exists():
        return {"deleted": 0}
    init_db(db_path)
    current_time = time.time() if now is None else float(now)
    cutoff = _iso(current_time - max_age_seconds)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute("DELETE FROM memory_promotions WHERE created < ?", (cutoff,))
        conn.execute("COMMIT")
        return {"deleted": cur.rowcount, "cutoff": cutoff}
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def rollback_promotion(
    db_path: Path,
    *,
    promotion_id: str,
    scope: str,
    approved_by: str,
    trusted_approvers: Collection[str],
    reason: str = "",
    now: float | None = None,
) -> dict[str, Any]:
    if not scope or not approved_by:
        raise ValueError("scope and approved_by are required for rollback")
    if approved_by not in set(trusted_approvers):
        return {"ok": False, "code": "APPROVAL_UNTRUSTED"}
    if not db_path.exists():
        return {"ok": False, "code": "NOT_FOUND"}
    init_db(db_path)
    stamp = _iso(now)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.row_factory = None
        row = conn.execute(
            "SELECT * FROM memory_promotions WHERE promotion_id = ?", (promotion_id,)
        ).fetchone()
        if row is None:
            conn.execute("COMMIT")
            return {"ok": False, "code": "NOT_FOUND"}
        current = _row_to_promotion(row)
        if current["scope"] != scope:
            conn.execute("COMMIT")
            return {"ok": False, "code": "SCOPE_MISMATCH"}
        if not current["active"]:
            conn.execute("COMMIT")
            return {"ok": False, "code": "NOT_ACTIVE", "promotion": current}
        conn.execute(
            """UPDATE memory_promotions
                  SET active = 0, rolled_back_at = ?, rollback_reason = ?,
                      rollback_approver = ?
                WHERE promotion_id = ?""",
            (stamp, reason[:500], approved_by, promotion_id),
        )
        previous = conn.execute(
            """SELECT * FROM memory_promotions
                WHERE scope = ? AND target_scope = ? AND candidate_id = ?
                  AND version < ? AND active = 0 AND rolled_back_at IS NULL
                ORDER BY version DESC LIMIT 1""",
            (
                current["scope"],
                current["target_scope"],
                current["candidate_id"],
                current["version"],
            ),
        ).fetchone()
        restored: dict[str, Any] | None = None
        if previous is not None:
            conn.execute(
                "UPDATE memory_promotions SET active = 1 WHERE promotion_id = ?",
                (previous[0],),
            )
            restored = _row_to_promotion(previous)
            restored["active"] = True
        conn.execute("COMMIT")
        rolled = conn.execute(
            "SELECT * FROM memory_promotions WHERE promotion_id = ?", (promotion_id,)
        ).fetchone()
        return {
            "ok": True,
            "code": "ROLLED_BACK",
            "rolled_back": _row_to_promotion(rolled) if rolled else current,
            "restored": restored,
        }
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def promotion_audit_summary(db_path: Path, *, scope: str | None = None) -> dict[str, Any]:
    rows = list_promotions(db_path, scope=scope)
    return {
        "total_versions": len(rows),
        "active": [row for row in rows if row["active"]],
        "rolled_back": [row for row in rows if row["rolled_back_at"]],
        "entries": rows,
    }
