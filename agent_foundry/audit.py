"""Tamper-evident local audit chain and fail-closed governed authorization (S6-04).

The chain, anchor/head metadata and revocation list are authenticated with a
local HMAC key. This detects local tampering/truncation by parties without the
key; it is not publisher authentication or a replacement for release
provenance/registry trust.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import attest, governance
from .logging_db.connections import connect
from .logging_db.migrations import init_db

MIN_KEY_BYTES = 16
GENESIS_HMAC = "GENESIS"
ANCHOR_KEY = "audit_anchor_hmac"
ANCHOR_SEQUENCE_KEY = "audit_anchor_sequence"
HEAD_KEY = "audit_head_hmac"
HEAD_SEQUENCE_KEY = "audit_head_sequence"
META_KEY_ID = "audit_meta_key_id"
META_MAC_KEY = "audit_meta_mac"
REVOKED_KEYS_KEY = "audit_revoked_keys"


class AuditError(RuntimeError):
    """Audit persistence or integrity failure."""


def _canonical(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def _sign(key: bytes, payload: Mapping[str, Any]) -> str:
    return hmac.new(key, _canonical(payload), hashlib.sha256).hexdigest()


def _validate_key(key: bytes) -> None:
    if not isinstance(key, (bytes, bytearray)) or len(key) < MIN_KEY_BYTES:
        raise AuditError("audit key must be at least 16 bytes")


def _iso(now: float | None) -> str:
    if now is None:
        return datetime.now(timezone.utc).isoformat()
    return datetime.fromtimestamp(float(now), tz=timezone.utc).isoformat()


def _entry_body(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "sequence": row["sequence"],
        "timestamp": row["timestamp"],
        "key_id": row["key_id"],
        "scope_digest": row["scope_digest"],
        "action_digest": row["action_digest"],
        "effect": row["effect"],
        "decision": row["decision"],
        "code": row["code"],
        "policy_rule": row["policy_rule"],
        "redacted_value": row["redacted_value"],
        "redacted_detail": row["redacted_detail"],
        "prev_hmac": row["prev_hmac"],
    }


def _meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM audit_meta WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row else None


def _set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO audit_meta(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def _meta_state(conn: sqlite3.Connection) -> dict[str, Any]:
    revoked_raw = _meta(conn, REVOKED_KEYS_KEY) or "[]"
    try:
        revoked = json.loads(revoked_raw)
        if not isinstance(revoked, list):
            revoked = []
    except (TypeError, ValueError):
        revoked = []
    return {
        "anchor_hmac": _meta(conn, ANCHOR_KEY) or GENESIS_HMAC,
        "anchor_sequence": int(_meta(conn, ANCHOR_SEQUENCE_KEY) or 0),
        "head_hmac": _meta(conn, HEAD_KEY),
        "head_sequence": _meta(conn, HEAD_SEQUENCE_KEY),
        "meta_key_id": _meta(conn, META_KEY_ID),
        "meta_mac": _meta(conn, META_MAC_KEY),
        "revoked_keys": sorted({str(item) for item in revoked}),
    }


def _meta_body(state: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "anchor_hmac": state["anchor_hmac"],
        "anchor_sequence": state["anchor_sequence"],
        "head_hmac": state["head_hmac"],
        "head_sequence": state["head_sequence"],
        "meta_key_id": state["meta_key_id"],
        "revoked_keys": list(state["revoked_keys"]),
    }


def _write_meta(conn: sqlite3.Connection, state: dict[str, Any], key_id: str, key: bytes) -> None:
    state["meta_key_id"] = key_id
    mac_body = _meta_body(state)
    state["meta_mac"] = _sign(key, mac_body)
    _set_meta(conn, ANCHOR_KEY, state["anchor_hmac"])
    _set_meta(conn, ANCHOR_SEQUENCE_KEY, str(state["anchor_sequence"]))
    _set_meta(conn, HEAD_KEY, state["head_hmac"] or "")
    _set_meta(conn, HEAD_SEQUENCE_KEY, str(state["head_sequence"] or 0))
    _set_meta(conn, META_KEY_ID, key_id)
    _set_meta(conn, REVOKED_KEYS_KEY, json.dumps(sorted(state["revoked_keys"])))
    _set_meta(conn, META_MAC_KEY, state["meta_mac"])


def _verify_meta_state(
    state: Mapping[str, Any], keys: Mapping[str, bytes], revoked: frozenset[str]
) -> tuple[str | None, str | None]:
    if not state.get("meta_mac") or not state.get("meta_key_id"):
        return "META_MISSING", "audit metadata MAC is missing"
    key_id = str(state["meta_key_id"])
    if key_id in revoked or key_id in state.get("revoked_keys", []):
        return "KEY_REVOKED", f"audit metadata key {key_id!r} is revoked"
    key = keys.get(key_id)
    if key is None:
        return "UNKNOWN_KEY", f"audit metadata key {key_id!r} is not provided"
    try:
        _validate_key(key)
    except AuditError:
        return "INVALID_KEY", "audit metadata key is invalid"
    expected = _sign(key, _meta_body(state))
    if not hmac.compare_digest(str(state["meta_mac"]), expected):
        return "META_TAMPERED", "audit metadata MAC mismatch"
    return None, None


def append_decision(
    db_path: Path,
    decision: governance.GovernanceDecision,
    *,
    key_id: str,
    key: bytes,
    detail: str = "",
    now: float | None = None,
) -> dict[str, Any]:
    """Append one redacted, HMAC-chained decision. Raises AuditError on failure."""
    if not key_id:
        raise AuditError("key_id is required")
    _validate_key(key)
    stamp = _iso(now)
    redacted_value = governance.redact_text(decision.redacted_value)[:200]
    redacted_detail = governance.redact_text(detail)[:1000]
    try:
        init_db(db_path)
        conn = connect(db_path, isolation_level=None)
    except (OSError, sqlite3.Error) as exc:
        raise AuditError(f"audit database unavailable: {type(exc).__name__}") from exc
    try:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit_entries'"
        ).fetchone():
            raise AuditError("audit schema unavailable")
        state = _meta_state(conn)
        if key_id in state["revoked_keys"]:
            raise AuditError("audit key is revoked")
        if state["meta_mac"] and state["meta_key_id"] == key_id:
            error, message = _verify_meta_state(state, {key_id: key}, frozenset())
            if error:
                raise AuditError(f"cannot append to tampered metadata: {error}: {message}")
        if state["head_hmac"]:
            prev_hmac = str(state["head_hmac"])
            sequence = int(state["head_sequence"] or 0) + 1
        else:
            anchor_hmac = state["anchor_hmac"]
            anchor_seq = int(state["anchor_sequence"] or 0)
            last = conn.execute(
                "SELECT sequence, entry_hmac FROM audit_entries ORDER BY sequence DESC, id DESC LIMIT 1"
            ).fetchone()
            if last is not None:
                prev_hmac = str(last[1])
                sequence = int(last[0]) + 1
            else:
                prev_hmac = anchor_hmac
                sequence = anchor_seq + 1
        body = {
            "sequence": sequence,
            "timestamp": stamp,
            "key_id": key_id,
            "scope_digest": decision.scope_digest,
            "action_digest": decision.action_digest,
            "effect": decision.effect,
            "decision": decision.decision,
            "code": decision.code,
            "policy_rule": decision.policy_rule,
            "redacted_value": redacted_value,
            "redacted_detail": redacted_detail,
            "prev_hmac": prev_hmac,
        }
        entry_hmac = _sign(key, body)
        conn.execute(
            """INSERT INTO audit_entries
               (sequence, timestamp, key_id, scope_digest, action_digest, effect,
                decision, code, policy_rule, redacted_value, redacted_detail,
                prev_hmac, entry_hmac)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                sequence,
                stamp,
                key_id,
                decision.scope_digest,
                decision.action_digest,
                decision.effect,
                decision.decision,
                decision.code,
                decision.policy_rule,
                redacted_value,
                redacted_detail,
                prev_hmac,
                entry_hmac,
            ),
        )
        state["head_hmac"] = entry_hmac
        state["head_sequence"] = str(sequence)
        _write_meta(conn, state, key_id, key)
        conn.execute("COMMIT")
        return {**body, "entry_hmac": entry_hmac, "meta_mac": state["meta_mac"]}
    except AuditError:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    except (OSError, sqlite3.Error) as exc:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise AuditError(f"audit write failed: {type(exc).__name__}") from exc
    finally:
        conn.close()


def revoke_audit_key(
    db_path: Path,
    *,
    key_id_to_revoke: str,
    signer_key_id: str,
    signer_key: bytes,
) -> dict[str, Any]:
    """Durably revoke a key id; signed by the current active audit key."""
    _validate_key(signer_key)
    init_db(db_path)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        state = _meta_state(conn)
        if state["meta_mac"]:
            error, _message = _verify_meta_state(state, {signer_key_id: signer_key}, frozenset())
            if error:
                raise AuditError(f"cannot revoke with invalid metadata signature: {error}")
        elif signer_key_id != state["meta_key_id"] and state["meta_key_id"] is not None:
            raise AuditError("signer key does not match audit metadata key")
        state["revoked_keys"] = sorted({*state["revoked_keys"], key_id_to_revoke})
        _write_meta(conn, state, signer_key_id, signer_key)
        conn.execute("COMMIT")
        return {"revoked_keys": state["revoked_keys"], "meta_mac": state["meta_mac"]}
    except AuditError:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def governed_authorize(
    db_path: Path,
    scope: governance.ExecutionScope,
    effect: str,
    value: str,
    *,
    key_id: str,
    key: bytes,
    audit_required: bool = True,
    detail: str = "",
    now: float | None = None,
    cost_tokens: int = 0,
    untrusted: bool = False,
    workspace: str | None = None,
) -> dict[str, Any]:
    """Authorize and audit at the boundary; fail closed if protected audit fails."""
    current_now = time.time() if now is None else float(now)
    decision = governance.authorize_action(
        scope,
        effect,
        value,
        now=current_now,
        cost_tokens=cost_tokens,
        untrusted=untrusted,
        workspace=workspace,
    )
    audit_written = False
    audit_error: str | None = None
    if audit_required:
        try:
            append_decision(
                db_path, decision, key_id=key_id, key=key, detail=detail, now=current_now
            )
            audit_written = True
        except AuditError as exc:
            audit_error = str(exc)
    protected = effect in governance.RISKY_EFFECTS
    if audit_required and not audit_written and protected:
        return {
            "allowed": False,
            "decision": "deny",
            "code": "AUDIT_UNAVAILABLE",
            "reason": "protected action denied because audit could not be written",
            "effect": effect,
            "audit_written": False,
            "audit_error": audit_error,
            "decision_detail": decision.to_dict(),
        }
    return {
        "allowed": decision.allowed,
        "decision": decision.decision,
        "code": decision.code,
        "reason": decision.reason,
        "effect": effect,
        "audit_written": audit_written,
        "audit_error": audit_error,
        "decision_detail": decision.to_dict(),
    }


def verify_audit_chain(
    db_path: Path,
    *,
    keys: Mapping[str, bytes],
    revoked: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Verify authenticated metadata, sequence chain, keys and tail completeness."""
    if not db_path.exists():
        return {
            "ok": False,
            "checked": 0,
            "errors": ["AUDIT_DB_MISSING"],
            "first_bad_sequence": None,
        }
    try:
        conn = connect(db_path)
    except sqlite3.Error:
        return {
            "ok": False,
            "checked": 0,
            "errors": ["AUDIT_DB_UNREADABLE"],
            "first_bad_sequence": None,
        }
    try:
        tables = {
            str(row[0])
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if "audit_entries" not in tables or "audit_meta" not in tables:
            return {
                "ok": False,
                "checked": 0,
                "errors": ["AUDIT_SCHEMA_MISSING"],
                "first_bad_sequence": None,
            }
        conn.row_factory = sqlite3.Row
        state = _meta_state(conn)
        rows = conn.execute("SELECT * FROM audit_entries ORDER BY sequence, id").fetchall()
    except sqlite3.Error:
        return {
            "ok": False,
            "checked": 0,
            "errors": ["AUDIT_DB_UNREADABLE"],
            "first_bad_sequence": None,
        }
    finally:
        conn.close()
    if not state["meta_mac"]:
        if rows:
            return {
                "ok": False,
                "checked": 0,
                "errors": ["META_MISSING"],
                "first_bad_sequence": None,
            }
        return {
            "ok": False,
            "checked": 0,
            "errors": ["AUDIT_EMPTY"],
            "first_bad_sequence": None,
        }
    meta_revoked = frozenset(set(state.get("revoked_keys", [])) | set(revoked))
    error, _message = _verify_meta_state(state, keys, meta_revoked)
    if error:
        return {
            "ok": False,
            "checked": 0,
            "errors": [error],
            "first_bad_sequence": None,
        }
    expected_prev = str(state["anchor_hmac"])
    expected_seq = int(state["anchor_sequence"]) + 1
    checked = 0
    for row in rows:
        data = dict(row)
        sequence = int(data["sequence"])
        key_id = str(data["key_id"])
        errors: list[str] = []
        if sequence != expected_seq:
            errors.append("SEQUENCE_GAP")
        if data["prev_hmac"] != expected_prev:
            errors.append("CHAIN_BROKEN")
        if key_id in meta_revoked:
            errors.append("KEY_REVOKED")
        key = keys.get(key_id)
        if key is None:
            errors.append("UNKNOWN_KEY")
        else:
            try:
                _validate_key(key)
            except AuditError:
                errors.append("INVALID_KEY")
            else:
                expected = _sign(key, _entry_body(data))
                if not hmac.compare_digest(str(data["entry_hmac"]), expected):
                    errors.append("TAMPERED")
        if errors:
            return {
                "ok": False,
                "checked": checked,
                "errors": sorted(set(errors)),
                "first_bad_sequence": sequence,
            }
        expected_prev = str(data["entry_hmac"])
        expected_seq = sequence + 1
        checked += 1
    expected_head_seq = expected_seq - 1
    stored_head_hmac = str(state.get("head_hmac") or "")
    stored_head_seq = int(state.get("head_sequence") or 0)
    if stored_head_hmac != expected_prev or stored_head_seq != expected_head_seq:
        return {
            "ok": False,
            "checked": checked,
            "errors": ["TAIL_TRUNCATED"],
            "first_bad_sequence": expected_seq,
        }
    return {"ok": True, "checked": checked, "errors": [], "first_bad_sequence": None}


def prune_audit(db_path: Path, *, max_entries: int, key_id: str, key: bytes) -> dict[str, Any]:
    """Bound retention with an authenticated anchor; requires the active key."""
    if max_entries < 0:
        raise ValueError("max_entries must be non-negative")
    _validate_key(key)
    init_db(db_path)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        state = _meta_state(conn)
        if not state["meta_mac"] or not state["meta_key_id"]:
            raise AuditError("audit chain is not initialized")
        if state["meta_key_id"] != key_id:
            raise AuditError("prune key_id does not match active audit metadata key")
        error, message = _verify_meta_state(state, {key_id: key}, frozenset())
        if error:
            raise AuditError(f"cannot prune with invalid metadata signature: {error}: {message}")
        rows = conn.execute(
            "SELECT sequence, entry_hmac FROM audit_entries ORDER BY sequence, id"
        ).fetchall()
        count = len(rows)
        if count <= max_entries:
            conn.execute("COMMIT")
            return {"deleted": 0, "remaining": count, "anchor_sequence": None}
        delete_count = count - max_entries
        to_delete = rows[:delete_count]
        anchor_seq = int(to_delete[-1][0])
        anchor_hmac = str(to_delete[-1][1])
        conn.execute("DELETE FROM audit_entries WHERE sequence <= ?", (anchor_seq,))
        state["anchor_hmac"] = anchor_hmac
        state["anchor_sequence"] = anchor_seq
        if max_entries == 0:
            state["head_hmac"] = anchor_hmac
            state["head_sequence"] = str(anchor_seq)
        _write_meta(conn, state, key_id, key)
        conn.execute("COMMIT")
        return {
            "deleted": delete_count,
            "remaining": max_entries,
            "anchor_sequence": anchor_seq,
            "anchor_hmac": anchor_hmac,
        }
    except AuditError:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def verify_local_artifact(
    manifest_path: Path, key_path: Path, *, root: Path | None = None
) -> dict[str, Any]:
    """Verify a locally HMAC-attested skill manifest; not publisher authentication."""
    result = attest.verify_manifest(manifest_path, key_path, root=root)
    payload = result.to_dict()
    payload["local_hmac_only"] = True
    payload["publisher_authenticated"] = False
    return payload
