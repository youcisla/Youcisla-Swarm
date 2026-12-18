"""Opt-in scoped memory records, redaction, retrieval and typed summaries (S7)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import confidence as CONF
from . import governance
from .context_budget import measure_tokens
from .logging_db.connections import connect
from .logging_db.migrations import init_db

MEMORY_KINDS = ("fact", "behavior", "summary")
MEMORY_SOURCES = ("user", "host", "tool", "skill", "memory", "curated")
UNTRUSTED_SOURCES = frozenset({"tool", "skill", "memory"})
VALIDATIONS = ("unverified", "verified", "corrected", "stale")
MAX_CONTENT_CHARS = 2000
MAX_TRANSCRIPT_LINES = 60
_WORD_RE = re.compile(r"[a-z0-9_]+")
_PROMPT_START_RE = re.compile(
    r"(?i)^(?:please\b|can you\b|could you\b|would you\b|write\b|create\b|make\b|"
    r"fix\b|explain\b|tell me\b|generate\b|summari[sz]e\b|implement\b|build\b|"
    r"translate\b|review\b|analy[sz]e\b)"
)


def _rollback(conn: Any) -> None:
    try:
        conn.execute("ROLLBACK")
    except sqlite3.Error:
        pass


def _iso(now: float | None) -> str:
    if now is None:
        return datetime.now(timezone.utc).isoformat()
    return datetime.fromtimestamp(float(now), tz=timezone.utc).isoformat()


def _trust_for(source: str) -> str:
    return "untrusted_data" if source in UNTRUSTED_SOURCES else "trusted_instruction"


def is_raw_transcript(text: str) -> bool:
    if len(text) > MAX_CONTENT_CHARS:
        return True
    if text.count("\n") > MAX_TRANSCRIPT_LINES:
        return True
    stripped = text.strip()
    if stripped.endswith("?") or _PROMPT_START_RE.match(stripped):
        return True
    lowered = text.lower()
    if "user:" in lowered and "assistant:" in lowered:
        return True
    return "system:" in lowered and len(text) > 500


def _validate_common(project_scope: str, kind: str, source: str, content: str) -> None:
    if not project_scope:
        raise ValueError("project_scope is required")
    if kind not in MEMORY_KINDS:
        raise ValueError(f"unknown memory kind {kind!r}")
    if source not in MEMORY_SOURCES:
        raise ValueError(f"unknown memory source {source!r}")
    if not isinstance(content, str):
        raise TypeError("content must be a string")


def _record_id_for(project_scope: str, kind: str, key: str) -> str:
    body = f"{project_scope}\x00{kind}\x00{key}".encode()
    return hashlib.sha256(body).hexdigest()[:16]


def _redact_refs(refs: Sequence[str] | None) -> list[str]:
    cleaned: list[str] = []
    for ref in refs or ():
        redacted = governance.redact_text(str(ref))
        if redacted and redacted not in cleaned:
            cleaned.append(redacted)
    return cleaned


def capture_event(
    db_path: Path,
    *,
    project_scope: str,
    event_id: str,
    kind: str,
    content: str,
    source: str,
    evidence_refs: Sequence[str] = (),
    enabled: bool = False,
    now: float | None = None,
) -> dict[str, Any]:
    """Capture a redacted, bounded event; disabled by default."""
    if not enabled:
        return {"stored": False, "code": "MEMORY_DISABLED", "redacted": False}
    if not event_id:
        raise ValueError("event_id is required")
    event_id = governance.redact_text(event_id)
    _validate_common(project_scope, kind, source, content)
    if is_raw_transcript(content):
        return {"stored": False, "code": "RAW_TRANSCRIPT_REJECTED", "redacted": False}
    redacted = governance.redact_text(content)
    if not redacted.strip():
        return {"stored": False, "code": "EMPTY_CONTENT", "redacted": False}
    trusts = _trust_for(source)
    refs = _redact_refs(evidence_refs)
    init_db(db_path)
    stamp = _iso(now)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT 1 FROM memory_events WHERE project_scope = ? AND event_id = ?",
            (project_scope, event_id),
        ).fetchone()
        if existing is not None:
            conn.execute("COMMIT")
            return {
                "stored": False,
                "code": "DUPLICATE_EVENT",
                "redacted": redacted != content,
                "event_id": event_id,
            }
        conn.execute(
            """INSERT INTO memory_events
               (project_scope, event_id, kind, content, source, trust_class,
                evidence_json, redacted, created)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                project_scope,
                event_id,
                kind,
                redacted,
                source,
                trusts,
                json.dumps(refs),
                1 if redacted != content else 0,
                stamp,
            ),
        )
        conn.execute("COMMIT")
        return {
            "stored": True,
            "code": "CAPTURED",
            "redacted": redacted != content,
            "event_id": event_id,
            "content": redacted,
            "trust_class": trusts,
        }
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def _confidence_result(
    *,
    current_confidence: float,
    events: Sequence[CONF.ConfidenceEvent],
    applied_ids: Sequence[str],
    history: Sequence[Mapping[str, Any]],
    explicit_confidence: float | None,
) -> tuple[float, dict[str, Any]]:
    if explicit_confidence is not None:
        if events:
            raise ValueError("provide either confidence or events, not both")
        bounded_confidence = CONF.clamp_confidence(explicit_confidence)
        return bounded_confidence, {
            "confidence": bounded_confidence,
            "label": CONF.confidence_label(bounded_confidence, heuristic=True),
            "heuristic": True,
            "never_authorizes": True,
            "invalidated": False,
            "history": list(history),
            "applied_event_ids": list(applied_ids),
            "ignored_event_ids": [],
            "applied": False,
        }
    updated = CONF.evolve_confidence(
        current_confidence,
        events,
        already_applied=applied_ids,
        heuristic=True,
    )
    merged_history = [*history, *updated.history]
    payload = updated.to_dict()
    payload["history"] = merged_history
    payload["applied_event_ids"] = [*applied_ids, *updated.applied_event_ids]
    return updated.confidence, payload


def save_record(
    db_path: Path,
    *,
    project_scope: str,
    key: str,
    kind: str,
    content: str,
    source: str,
    evidence_refs: Sequence[str] = (),
    validation: str = "unverified",
    fresh_until: float | None = None,
    expires_at: float | None = None,
    confidence: float | None = None,
    events: Sequence[CONF.ConfidenceEvent] = (),
    expected_revision: int | None = None,
    enabled: bool = False,
    now: float | None = None,
    state: str = "active",
) -> dict[str, Any]:
    """Upsert one atomic scoped memory record; disabled by default."""
    if not enabled:
        return {"stored": False, "code": "MEMORY_DISABLED"}
    if not key:
        raise ValueError("key is required")
    _validate_common(project_scope, kind, source, content)
    if validation not in VALIDATIONS:
        raise ValueError(f"unknown validation {validation!r}")
    key = governance.redact_text(key)
    if not key:
        return {"stored": False, "code": "EMPTY_KEY"}
    if state not in {"active", "candidate", "expired", "deleted"}:
        raise ValueError("invalid memory state")
    if is_raw_transcript(content):
        return {"stored": False, "code": "RAW_TRANSCRIPT_REJECTED"}
    redacted = governance.redact_text(content)
    if not redacted.strip():
        return {"stored": False, "code": "EMPTY_CONTENT"}
    safe_refs = _redact_refs(evidence_refs)
    trust_class = _trust_for(source)
    record_id = _record_id_for(project_scope, kind, key)
    stamp = _iso(now)
    init_db(db_path)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.row_factory = None
        row = conn.execute(
            """SELECT content, evidence_json, source, trust_class, confidence,
                      confidence_json, validation, fresh_until, expires_at, revision,
                      state, created
               FROM memory_records WHERE project_scope = ? AND record_id = ?""",
            (project_scope, record_id),
        ).fetchone()
        if row is not None:
            (
                _old_content,
                old_evidence_json,
                _old_source,
                old_trust,
                old_confidence,
                old_confidence_json,
                _old_validation,
                _old_fresh,
                _old_expires,
                old_revision,
                _old_state,
                created,
            ) = row
            if expected_revision is not None and int(old_revision) != expected_revision:
                conn.execute("COMMIT")
                return {
                    "stored": False,
                    "code": "CONFLICT_REVISION",
                    "record_id": record_id,
                    "revision": int(old_revision),
                }
            if old_trust == "trusted_instruction" and trust_class == "untrusted_data":
                conn.execute("COMMIT")
                return {
                    "stored": False,
                    "code": "UNTRUSTED_OVERWRITE_DENIED",
                    "record_id": record_id,
                }
            if key.lower().startswith("policy:") and trust_class == "untrusted_data":
                conn.execute("COMMIT")
                return {
                    "stored": False,
                    "code": "UNTRUSTED_POLICY_DENIED",
                    "record_id": record_id,
                }
            try:
                old_refs = json.loads(old_evidence_json) if old_evidence_json else []
            except (TypeError, ValueError):
                old_refs = []
            try:
                old_conf = json.loads(old_confidence_json) if old_confidence_json else {}
            except (TypeError, ValueError):
                old_conf = {}
            applied = list(old_conf.get("applied_event_ids", []))
            history = list(old_conf.get("history", []))
            new_confidence, conf_payload = _confidence_result(
                current_confidence=float(old_confidence),
                events=events,
                applied_ids=applied,
                history=history,
                explicit_confidence=confidence,
            )
            corrected_now = any(
                entry.get("kind") == "user_correction"
                for entry in conf_payload.get("history", [])[len(history) :]
            )
            effective_validation = "stale" if corrected_now else validation
            refs = list(old_refs)
            for ref in safe_refs:
                if ref not in refs:
                    refs.append(ref)
            new_revision = int(old_revision) + 1
            conn.execute(
                """UPDATE memory_records
                      SET content = ?, evidence_json = ?, source = ?, trust_class = ?,
                          confidence = ?, confidence_json = ?, validation = ?,
                          fresh_until = ?, expires_at = ?, revision = ?, state = ?,
                          updated = ?
                    WHERE project_scope = ? AND record_id = ? AND revision = ?""",
                (
                    redacted,
                    json.dumps(refs),
                    source,
                    trust_class,
                    new_confidence,
                    json.dumps(conf_payload, sort_keys=True),
                    effective_validation,
                    fresh_until,
                    expires_at,
                    new_revision,
                    state,
                    stamp,
                    project_scope,
                    record_id,
                    old_revision,
                ),
            )
            conn.execute("COMMIT")
            created_at = str(created)
            code = "UPDATED"
        else:
            if key.lower().startswith("policy:") and trust_class == "untrusted_data":
                conn.execute("COMMIT")
                return {
                    "stored": False,
                    "code": "UNTRUSTED_POLICY_DENIED",
                    "record_id": record_id,
                }
            refs = list(safe_refs)
            new_confidence, conf_payload = _confidence_result(
                current_confidence=CONF.PRIOR_CONFIDENCE,
                events=events,
                applied_ids=[],
                history=[],
                explicit_confidence=confidence,
            )
            corrected_now = any(
                entry.get("kind") == "user_correction" for entry in conf_payload.get("history", [])
            )
            effective_validation = "stale" if corrected_now else validation
            new_revision = 0
            conn.execute(
                """INSERT INTO memory_records
                   (project_scope, record_id, key, kind, content, evidence_json,
                    source, trust_class, confidence, confidence_json, validation,
                    fresh_until, expires_at, revision, state, created, updated)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    project_scope,
                    record_id,
                    key,
                    kind,
                    redacted,
                    json.dumps(refs),
                    source,
                    trust_class,
                    new_confidence,
                    json.dumps(conf_payload, sort_keys=True),
                    effective_validation,
                    fresh_until,
                    expires_at,
                    new_revision,
                    state,
                    stamp,
                    stamp,
                ),
            )
            conn.execute("COMMIT")
            created_at = stamp
            code = "CREATED"
        result = _fetch_record(conn, project_scope, record_id)
        if result is not None:
            result["stored"] = True
            result["code"] = code
            result["created"] = created_at
        return result or {"stored": False, "code": "UNKNOWN_ERROR"}
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def _parse_refs(raw: Any) -> list[str]:
    try:
        values = json.loads(raw) if raw else []
        return [str(item) for item in values] if isinstance(values, list) else []
    except (TypeError, ValueError):
        return []


def _fetch_record(conn: Any, project_scope: str, record_id: str) -> dict[str, Any] | None:
    conn.row_factory = None
    row = conn.execute(
        """SELECT project_scope, record_id, key, kind, content, evidence_json, source,
                  trust_class, confidence, confidence_json, validation, fresh_until,
                  expires_at, revision, state, created, updated
           FROM memory_records WHERE project_scope = ? AND record_id = ?""",
        (project_scope, record_id),
    ).fetchone()
    if row is None:
        return None
    try:
        conf_payload = json.loads(row[9]) if row[9] else {}
    except (TypeError, ValueError):
        conf_payload = {}
    return {
        "project_scope": row[0],
        "record_id": row[1],
        "key": row[2],
        "kind": row[3],
        "content": row[4],
        "evidence_refs": _parse_refs(row[5]),
        "source": row[6],
        "trust_class": row[7],
        "confidence": float(row[8]),
        "confidence_label": str(conf_payload.get("label", CONF.confidence_label(float(row[8])))),
        "confidence_heuristic": bool(conf_payload.get("heuristic", True)),
        "confidence_history": list(conf_payload.get("history", [])),
        "never_authorizes": True,
        "validation": row[10],
        "fresh_until": row[11],
        "expires_at": row[12],
        "revision": int(row[13]),
        "state": row[14],
        "created": row[15],
        "updated": row[16],
    }


def inspect_memory(
    db_path: Path,
    *,
    project_scope: str,
    include_deleted: bool = False,
    now: float | None = None,
) -> list[dict[str, Any]]:
    if not db_path.exists():
        return []
    init_db(db_path)
    current_time = time.time() if now is None else float(now)
    conn = connect(db_path)
    try:
        sql = (
            "SELECT project_scope, record_id, key, kind, content, evidence_json, source, "
            "trust_class, confidence, confidence_json, validation, fresh_until, expires_at, "
            "revision, state, created, updated FROM memory_records WHERE project_scope = ?"
        )
        params: list[Any] = [project_scope]
        if not include_deleted:
            sql += " AND state != 'deleted'"
        sql += " ORDER BY kind, key, record_id"
        conn.row_factory = None
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()
    records: list[dict[str, Any]] = []
    for row in rows:
        conn_record = {
            "project_scope": row[0],
            "record_id": row[1],
            "key": row[2],
            "kind": row[3],
            "content": row[4],
            "evidence_refs": _parse_refs(row[5]),
            "source": row[6],
            "trust_class": row[7],
            "confidence": float(row[8]),
            "confidence_label": str(
                (json.loads(row[9]) if row[9] else {}).get(
                    "label", CONF.confidence_label(float(row[8]))
                )
            ),
            "confidence_heuristic": bool(
                (json.loads(row[9]) if row[9] else {}).get("heuristic", True)
            ),
            "confidence_history": list((json.loads(row[9]) if row[9] else {}).get("history", [])),
            "never_authorizes": True,
            "validation": row[10],
            "fresh_until": row[11],
            "expires_at": row[12],
            "revision": int(row[13]),
            "state": row[14],
            "created": row[15],
            "updated": row[16],
        }
        fresh = (row[11] is None or current_time <= float(row[11])) and (
            row[12] is None or current_time < float(row[12])
        )
        conn_record["fresh"] = fresh
        conn_record["expired"] = row[12] is not None and current_time >= float(row[12])
        records.append(conn_record)
    return records


def inspect_events(db_path: Path, *, project_scope: str) -> list[dict[str, Any]]:
    if not db_path.exists():
        return []
    init_db(db_path)
    conn = connect(db_path)
    try:
        conn.row_factory = None
        rows = conn.execute(
            """SELECT event_id, kind, content, source, trust_class, evidence_json,
                      redacted, created
               FROM memory_events WHERE project_scope = ? ORDER BY created, event_id""",
            (project_scope,),
        ).fetchall()
    finally:
        conn.close()
    return [
        {
            "event_id": row[0],
            "kind": row[1],
            "content": row[2],
            "source": row[3],
            "trust_class": row[4],
            "evidence_refs": _parse_refs(row[5]),
            "redacted": bool(row[6]),
            "created": row[7],
        }
        for row in rows
    ]


def delete_event(db_path: Path, *, project_scope: str, event_id: str) -> bool:
    if not db_path.exists():
        return False
    init_db(db_path)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "DELETE FROM memory_events WHERE project_scope = ? AND event_id = ?",
            (project_scope, event_id),
        )
        conn.execute("COMMIT")
        return cur.rowcount > 0
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def export_memory(
    db_path: Path,
    *,
    project_scope: str,
    include_deleted: bool = False,
    now: float | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "project_scope": project_scope,
        "include_deleted": include_deleted,
        "records": inspect_memory(
            db_path,
            project_scope=project_scope,
            include_deleted=include_deleted,
            now=now,
        ),
        "events": inspect_events(db_path, project_scope=project_scope),
    }


def delete_memory(
    db_path: Path,
    *,
    project_scope: str,
    record_id: str,
    hard: bool = False,
    now: float | None = None,
) -> bool:
    if not db_path.exists():
        return False
    init_db(db_path)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        if hard:
            cur = conn.execute(
                "DELETE FROM memory_records WHERE project_scope = ? AND record_id = ?",
                (project_scope, record_id),
            )
        else:
            cur = conn.execute(
                """UPDATE memory_records
                      SET state = 'deleted', revision = revision + 1, updated = ?
                    WHERE project_scope = ? AND record_id = ?""",
                (_iso(now), project_scope, record_id),
            )
        conn.execute("COMMIT")
        return cur.rowcount > 0
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def prune_memory(
    db_path: Path,
    *,
    project_scope: str | None = None,
    now: float | None = None,
    max_age_seconds: float | None = None,
) -> dict[str, Any]:
    """Delete expired or retention-aged memory rows; returns bounded counts."""
    if max_age_seconds is not None and max_age_seconds < 0:
        raise ValueError("max_age_seconds must be non-negative")
    if project_scope is not None and not project_scope:
        raise ValueError("project_scope must be non-empty when provided")
    if not db_path.exists():
        return {"deleted_expired": 0, "deleted_aged": 0, "deleted_events": 0}
    init_db(db_path)
    current_time = time.time() if now is None else float(now)
    current_iso = _iso(now)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        if project_scope:
            cur = conn.execute(
                "DELETE FROM memory_records WHERE project_scope = ? AND expires_at IS NOT NULL "
                "AND expires_at <= ?",
                (project_scope, current_time),
            )
        else:
            cur = conn.execute(
                "DELETE FROM memory_records WHERE expires_at IS NOT NULL AND expires_at <= ?",
                (current_time,),
            )
        deleted_expired = cur.rowcount
        deleted_aged = 0
        deleted_events = 0
        if max_age_seconds is not None:
            cutoff = _iso(current_time - max_age_seconds)
            if project_scope is not None:
                cur = conn.execute(
                    "DELETE FROM memory_records WHERE project_scope = ? AND created < ?",
                    (project_scope, cutoff),
                )
                deleted_aged = cur.rowcount
                cur = conn.execute(
                    "DELETE FROM memory_events WHERE project_scope = ? AND created < ?",
                    (project_scope, cutoff),
                )
                deleted_events = cur.rowcount
            else:
                cur = conn.execute("DELETE FROM memory_records WHERE created < ?", (cutoff,))
                deleted_aged = cur.rowcount
                cur = conn.execute("DELETE FROM memory_events WHERE created < ?", (cutoff,))
                deleted_events = cur.rowcount
        conn.execute("COMMIT")
        return {
            "deleted_expired": deleted_expired,
            "deleted_aged": deleted_aged,
            "deleted_events": deleted_events,
            "current_time": current_iso,
        }
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def _record_line(record: Mapping[str, Any]) -> str:
    evidence = ", ".join(record.get("evidence_refs", []))
    return (
        f"- [{record['kind']} key={record['key']}] {record['content']} "
        f"(evidence={evidence or 'none'}; confidence={record['confidence']} "
        f"{record['confidence_label']}; validation={record['validation']}; "
        f"trust={record['trust_class']}; revision={record['revision']})"
    )


def _query_score(record: Mapping[str, Any], query_terms: set[str]) -> int:
    haystack = " ".join(
        [
            str(record.get("key", "")),
            str(record.get("content", "")),
            " ".join(record.get("evidence_refs", [])),
        ]
    ).lower()
    return sum(1 for term in query_terms if term in haystack)


def retrieve_memory(
    db_path: Path,
    *,
    project_scope: str,
    query: str = "",
    budget_tokens: int = 800,
    tokenizer: Any = None,
    allow_tiktoken: bool = True,
    now: float | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Retrieve scoped fresh memory under a token budget; confidence never authorizes."""
    if budget_tokens < 0:
        raise ValueError("budget_tokens must be non-negative")
    records = inspect_memory(db_path, project_scope=project_scope, now=now)
    diagnostics: list[str] = []
    stale_count = 0
    corrected_count = 0
    eligible: list[dict[str, Any]] = []
    for record in records:
        if record["state"] != "active" or not record["fresh"]:
            stale_count += 1
            continue
        if record["validation"] == "stale":
            stale_count += 1
            continue
        if record["validation"] == "corrected":
            corrected_count += 1
            continue
        if root is not None:
            _valid, missing, _symbols = _validate_evidence(record["evidence_refs"], root)
            if missing:
                diagnostics.extend(f"MISSING_SOURCE:{ref}" for ref in missing)
                continue
        eligible.append(record)
    if stale_count:
        diagnostics.append(f"STALE_RECORDS_EXCLUDED:{stale_count}")
    if corrected_count:
        diagnostics.append(f"CORRECTED_RECORDS_EXCLUDED:{corrected_count}")
    query_terms = set(_WORD_RE.findall(query.lower()))
    ranked = sorted(
        eligible,
        key=lambda record: (-_query_score(record, query_terms), record["record_id"]),
    )
    used = 0
    selected: list[dict[str, Any]] = []
    lines: list[str] = []
    method = "bytes/4 (APPROXIMATE)"
    for record in ranked:
        line = _record_line(record)
        candidate_text = "\n".join([*lines, line])
        measurement = measure_tokens(
            candidate_text, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken
        )
        if measurement.tokens <= budget_tokens:
            used = measurement.tokens
            method = measurement.method
            lines.append(line)
            selected.append(record)
        else:
            diagnostics.append(f"BUDGET_TRIM:{record['record_id']}")
    no_memory = not selected
    summary = "\n".join(lines)
    if no_memory:
        diagnostics.append("NO_MEMORY_FALLBACK")
        summary = ""
        used = 0
    return {
        "project_scope": project_scope,
        "query": query,
        "records": selected,
        "summary": summary,
        "tokens": used,
        "token_method": method,
        "budget_tokens": budget_tokens,
        "remaining_tokens": budget_tokens - used,
        "no_memory_fallback": no_memory,
        "background_inference_used": False,
        "confidence_never_authorizes": True,
        "diagnostics": diagnostics,
    }


def _evidence_hash_suffix(path_text: str) -> tuple[str, str | None]:
    marker = "@sha256:"
    if marker in path_text:
        path_part, digest = path_text.rsplit(marker, 1)
        return path_part, digest.lower()
    return path_text, None


def _validate_evidence(
    refs: Sequence[str], root: Path | None
) -> tuple[list[str], list[str], list[str]]:
    valid: list[str] = []
    missing: list[str] = []
    symbol_refs: list[str] = []
    for ref in refs:
        if ref.startswith("file:"):
            raw_path = ref[len("file:") :]
            path_text, expected_hash = _evidence_hash_suffix(raw_path)
            candidate = Path(path_text)
            if root is None:
                if candidate.is_absolute() or ".." in candidate.parts:
                    missing.append(ref)
                else:
                    valid.append(ref)
                continue
            resolved_root = root.resolve()
            resolved = (
                (resolved_root / candidate).resolve()
                if not candidate.is_absolute()
                else candidate.resolve()
            )
            try:
                resolved.relative_to(resolved_root)
            except ValueError:
                missing.append(ref)
                continue
            if not resolved.is_file():
                missing.append(ref)
                continue
            if expected_hash is not None:
                try:
                    actual = hashlib.sha256(resolved.read_bytes()).hexdigest()
                except OSError:
                    missing.append(ref)
                    continue
                if actual != expected_hash:
                    missing.append(ref)
                    continue
            valid.append(ref)
        elif ref.startswith("symbol:"):
            payload = ref[len("symbol:") :]
            if "@" not in payload:
                missing.append(ref)
                continue
            name, raw_path = payload.rsplit("@", 1)
            path_text, expected_hash = _evidence_hash_suffix(raw_path)
            candidate = Path(path_text)
            if root is None:
                if not name or candidate.is_absolute() or ".." in candidate.parts:
                    missing.append(ref)
                else:
                    valid.append(ref)
                    symbol_refs.append(name)
                continue
            resolved_root = root.resolve()
            resolved = (
                (resolved_root / candidate).resolve()
                if not candidate.is_absolute()
                else candidate.resolve()
            )
            try:
                resolved.relative_to(resolved_root)
            except ValueError:
                missing.append(ref)
                continue
            if not resolved.is_file():
                missing.append(ref)
                continue
            try:
                raw = resolved.read_bytes()
                file_text = raw.decode("utf-8", errors="replace")
            except OSError:
                missing.append(ref)
                continue
            if expected_hash is not None and hashlib.sha256(raw).hexdigest() != expected_hash:
                missing.append(ref)
                continue
            if not re.search(rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])", file_text):
                missing.append(ref)
            else:
                valid.append(ref)
                symbol_refs.append(name)
        else:
            valid.append(ref)
    return valid, missing, symbol_refs


def build_memory_summary(
    db_path: Path,
    *,
    project_scope: str,
    record_ids: Sequence[str] | None = None,
    root: Path | None = None,
    budget_tokens: int = 800,
    tokenizer: Any = None,
    allow_tiktoken: bool = True,
    now: float | None = None,
) -> dict[str, Any]:
    """Regenerate a typed summary from permitted, fresh records and evidence."""
    if budget_tokens < 0:
        raise ValueError("budget_tokens must be non-negative")
    wanted = set(record_ids) if record_ids is not None else None
    records = inspect_memory(db_path, project_scope=project_scope, now=now)
    diagnostics: list[str] = []
    excluded: list[dict[str, str]] = []
    included: list[dict[str, Any]] = []
    valid_symbols: list[str] = []
    valid_files: list[str] = []
    used = 0
    lines: list[str] = []
    method = "bytes/4 (APPROXIMATE)"
    for record in records:
        if wanted is not None and record["record_id"] not in wanted:
            continue
        if record["state"] != "active" or not record["fresh"]:
            excluded.append({"record_id": record["record_id"], "reason": "stale_or_inactive"})
            continue
        if record["validation"] in {"stale", "corrected"}:
            excluded.append(
                {"record_id": record["record_id"], "reason": f"validation_{record['validation']}"}
            )
            continue
        valid, missing, symbols = _validate_evidence(record["evidence_refs"], root)
        if missing:
            excluded.append(
                {
                    "record_id": record["record_id"],
                    "reason": "missing_evidence:" + ",".join(missing),
                }
            )
            diagnostics.extend(f"MISSING_SOURCE:{ref}" for ref in missing)
            continue
        if not valid:
            diagnostics.append(f"NO_EVIDENCE:{record['record_id']}")
        line = _record_line(record)
        candidate_text = "\n".join([*lines, line])
        measurement = measure_tokens(
            candidate_text, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken
        )
        if measurement.tokens <= budget_tokens:
            used = measurement.tokens
            method = measurement.method
            lines.append(line)
            included.append(record)
            valid_symbols.extend(symbols)
            valid_files.extend(
                ref[len("file:") :].split(":", 1)[0] for ref in valid if ref.startswith("file:")
            )
        else:
            excluded.append({"record_id": record["record_id"], "reason": "budget_trim"})
            diagnostics.append(f"BUDGET_TRIM:{record['record_id']}")
    summary = "\n".join(lines)
    if not included:
        diagnostics.append("NO_MEMORY_FALLBACK")
        used = 0
    return {
        "project_scope": project_scope,
        "summary": summary,
        "records": included,
        "tokens": used,
        "token_method": method,
        "budget_tokens": budget_tokens,
        "freshness_checked": True,
        "evidence_symbols": sorted(set(valid_symbols)),
        "evidence_files": sorted(set(valid_files)),
        "excluded": excluded,
        "diagnostics": diagnostics,
        "background_inference_used": False,
        "confidence_never_authorizes": True,
    }


def measure_memory_retrieval(
    db_path: Path,
    *,
    project_scope: str,
    cases: Sequence[Mapping[str, Any]],
    budget_tokens: int = 200,
    now: float | None = None,
) -> dict[str, Any]:
    """Fixture-only diagnostic precision/token/capture-cost measurement (not live)."""
    records = inspect_memory(db_path, project_scope=project_scope, now=now)
    capture_tokens = sum(
        measure_tokens(record["content"], allow_tiktoken=False).tokens for record in records
    )
    case_rows: list[dict[str, Any]] = []
    summary_tokens = 0
    precision_sum = 0.0
    successes = 0
    for case in cases:
        query = str(case.get("query", ""))
        relevant = set(case.get("relevant_ids", []))
        result = retrieve_memory(
            db_path,
            project_scope=project_scope,
            query=query,
            budget_tokens=budget_tokens,
            now=now,
        )
        selected_ids = {record["record_id"] for record in result["records"]}
        matched = len(selected_ids & relevant)
        precision = matched / len(selected_ids) if selected_ids else 0.0
        success = bool(matched)
        precision_sum += precision
        successes += int(success)
        summary_tokens += int(result["tokens"])
        case_rows.append(
            {
                "query": query,
                "selected_ids": sorted(selected_ids),
                "precision": round(precision, 4),
                "retrieval_success_proxy": success,
                "tokens": result["tokens"],
                "no_memory_fallback": result["no_memory_fallback"],
            }
        )
    case_count = len(cases)
    return {
        "schema_version": 1,
        "diagnostic_only": True,
        "live_task_success_claimed": False,
        "background_default_enabled": False,
        "case_count": case_count,
        "mean_precision": round(precision_sum / case_count, 4) if case_count else 0.0,
        "retrieval_success_proxy_rate": round(successes / case_count, 4) if case_count else 0.0,
        "capture_cost_tokens": capture_tokens,
        "mean_summary_tokens": round(summary_tokens / case_count, 2) if case_count else 0.0,
        "token_savings_vs_all_records": max(0, capture_tokens - summary_tokens),
        "cases": case_rows,
        "notes": [
            "Deterministic local fixture diagnostic only; precision uses caller-provided labels.",
            "Retrieval success is a proxy, not a live task-success measurement.",
        ],
    }


def compare_memory_processing_modes(
    db_path: Path,
    *,
    project_scope: str,
    query: str = "",
    budget_tokens: int = 200,
    tokenizer: Any = None,
    allow_tiktoken: bool = True,
    now: float | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Diagnostic on-demand retrieval vs hypothetical precomputed background context."""
    on_demand = retrieve_memory(
        db_path,
        project_scope=project_scope,
        query=query,
        budget_tokens=budget_tokens,
        tokenizer=tokenizer,
        allow_tiktoken=allow_tiktoken,
        now=now,
        root=root,
    )
    records = inspect_memory(db_path, project_scope=project_scope, now=now)
    active = [
        record
        for record in records
        if record["state"] == "active"
        and record["fresh"]
        and record["validation"] not in {"stale", "corrected"}
    ]
    full_text = "\n".join(_record_line(record) for record in active)
    measurement = measure_tokens(full_text, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken)
    return {
        "schema_version": 1,
        "diagnostic_only": True,
        "background_default_enabled": False,
        "background_inference_performed": False,
        "on_demand": {
            "tokens": on_demand["tokens"],
            "records": len(on_demand["records"]),
            "no_memory_fallback": on_demand["no_memory_fallback"],
            "diagnostics": list(on_demand["diagnostics"]),
        },
        "background_hypothetical": {
            "performed": False,
            "full_context_tokens": measurement.tokens,
            "records": len(active),
            "token_method": measurement.method,
        },
        "token_difference_on_demand_minus_full": on_demand["tokens"] - measurement.tokens,
        "notes": [
            "On-demand retrieval is executed locally; background processing is hypothetical only.",
            "No background inference or provider call is performed.",
        ],
    }
