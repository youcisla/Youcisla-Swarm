"""Durable execution records, claims and unknown-outcome reconciliation (S6-03).

Uses additive tables in the existing logging SQLite database. Claims are local
coordination for one writer; external side effects are never assumed to be
exactly-once without external idempotency or reconciliation.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .logging_db.connections import connect
from .logging_db.migrations import init_db

RUN_STATES = (
    "planned",
    "running",
    "effect_recorded",
    "committed",
    "failed",
    "unknown_outcome",
    "cancelled",
)
STEP_STATES = (
    "pending",
    "started",
    "effect_observed",
    "committed",
    "failed",
    "unknown_outcome",
)
TERMINAL_RUN_STATES = frozenset({"committed", "cancelled"})
REQUIRED_SCHEMA_VERSION = 11


@dataclass(frozen=True)
class DurableStep:
    step_key: str
    idempotency_key: str = ""
    idempotent: bool = False

    def __post_init__(self) -> None:
        if not self.step_key:
            raise ValueError("step_key is required")
        if not self.idempotency_key:
            object.__setattr__(self, "idempotency_key", self.step_key)


def _iso(now: float | None) -> str:
    if now is None:
        return datetime.now(timezone.utc).isoformat()
    return datetime.fromtimestamp(float(now), tz=timezone.utc).isoformat()


def _expiry(now: float | None, ttl_seconds: int) -> str:
    base = (
        datetime.now(timezone.utc)
        if now is None
        else datetime.fromtimestamp(float(now), tz=timezone.utc)
    )
    return (base + timedelta(seconds=max(1, ttl_seconds))).isoformat()


def _rollback(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("ROLLBACK")
    except sqlite3.Error:
        pass


def _require_schema(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='durable_runs'"
    ).fetchone()
    return row is not None


def _fetch_run(conn: sqlite3.Connection, project_id: str, run_id: str) -> dict[str, Any] | None:
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT * FROM durable_runs WHERE project_id = ? AND run_id = ?",
        (project_id, run_id),
    ).fetchone()
    if row is None:
        return None
    steps_rows = conn.execute(
        "SELECT * FROM durable_steps WHERE project_id = ? AND run_id = ? ORDER BY id",
        (project_id, run_id),
    ).fetchall()
    steps: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    state = str(row["state"])
    if state not in RUN_STATES:
        errors.append(f"invalid run state {state!r}")
    for step_row in steps_rows:
        step_state = str(step_row["state"])
        step_key = str(step_row["step_key"])
        if step_state not in STEP_STATES:
            errors.append(f"invalid step state for {step_key!r}: {step_state!r}")
        steps[step_key] = {
            "step_key": step_key,
            "idempotency_key": str(step_row["idempotency_key"]),
            "idempotent": bool(step_row["idempotent"]),
            "state": step_state,
            "effect_result": step_row["effect_result"],
            "revision": int(step_row["revision"]),
            "updated": step_row["updated"],
        }
    return {
        "project_id": str(row["project_id"]),
        "run_id": str(row["run_id"]),
        "payload_digest": str(row["payload_digest"]),
        "state": state,
        "claim_id": row["claim_id"],
        "claim_expires": row["claim_expires"],
        "revision": int(row["revision"]),
        "error": row["error"],
        "created": row["created"],
        "updated": row["updated"],
        "steps": steps,
        "corrupt": bool(errors),
        "errors": errors,
    }


def _result(conn: sqlite3.Connection, project_id: str, run_id: str, **extra: Any) -> dict[str, Any]:
    snapshot = _fetch_run(conn, project_id, run_id)
    payload: dict[str, Any] = {"run": snapshot}
    if snapshot is not None:
        payload["state"] = snapshot["state"]
        payload["revision"] = snapshot["revision"]
    payload.update(extra)
    return payload


def create_run(
    db_path: Path,
    *,
    project_id: str,
    run_id: str,
    payload_digest: str,
    steps: Sequence[DurableStep],
    now: float | None = None,
) -> dict[str, Any]:
    """Create one planned durable run; same digest replays existing state."""
    if not project_id or not run_id or not payload_digest:
        raise ValueError("project_id, run_id and payload_digest are required")
    if not steps:
        raise ValueError("at least one step is required")
    keys = [step.step_key for step in steps]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate step_key")
    init_db(db_path)
    stamp = _iso(now)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        existing = _fetch_run(conn, project_id, run_id)
        if existing is not None:
            conn.execute("COMMIT")
            if existing["payload_digest"] != payload_digest:
                return {"ok": False, "code": "CONFLICT", "state": "conflict", "run": existing}
            return {"ok": True, "code": "EXISTING", "state": existing["state"], "run": existing}
        for step in steps:
            clash = conn.execute(
                "SELECT run_id, step_key FROM durable_steps "
                "WHERE project_id = ? AND idempotency_key = ?",
                (project_id, step.idempotency_key),
            ).fetchone()
            if clash is not None:
                conn.execute("COMMIT")
                return {
                    "ok": False,
                    "code": "IDEMPOTENCY_KEY_CONFLICT",
                    "state": "conflict",
                    "idempotency_key": step.idempotency_key,
                    "existing_run_id": clash[0],
                    "existing_step_key": clash[1],
                }
        conn.execute(
            """INSERT INTO durable_runs
               (project_id, run_id, payload_digest, state, claim_id, claim_expires,
                revision, error, created, updated)
               VALUES (?, ?, ?, 'planned', NULL, NULL, 0, NULL, ?, ?)""",
            (project_id, run_id, payload_digest, stamp, stamp),
        )
        for step in steps:
            conn.execute(
                """INSERT INTO durable_steps
                   (project_id, run_id, step_key, idempotent, idempotency_key,
                    state, effect_result, revision, updated)
                   VALUES (?, ?, ?, ?, ?, 'pending', NULL, 0, ?)""",
                (
                    project_id,
                    run_id,
                    step.step_key,
                    1 if step.idempotent else 0,
                    step.idempotency_key,
                    stamp,
                ),
            )
        conn.execute("COMMIT")
        return {
            "ok": True,
            "code": "CREATED",
            "state": "planned",
            **_result(conn, project_id, run_id),
        }
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def lookup_idempotency(
    db_path: Path, *, project_id: str, idempotency_key: str
) -> dict[str, Any] | None:
    if not db_path.exists():
        return None
    init_db(db_path)
    conn = connect(db_path)
    try:
        conn.row_factory = None
        row = conn.execute(
            """SELECT run_id, step_key, state, effect_result, revision, updated
               FROM durable_steps WHERE project_id = ? AND idempotency_key = ?""",
            (project_id, idempotency_key),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return {
        "run_id": row[0],
        "step_key": row[1],
        "state": row[2],
        "effect_result": row[3],
        "revision": int(row[4]),
        "updated": row[5],
    }


def get_run(db_path: Path, *, project_id: str, run_id: str) -> dict[str, Any] | None:
    if not db_path.exists():
        return None
    init_db(db_path)
    conn = connect(db_path)
    try:
        return _fetch_run(conn, project_id, run_id)
    finally:
        conn.close()


def claim_run(
    db_path: Path,
    *,
    project_id: str,
    run_id: str,
    claim_id: str,
    ttl_seconds: int = 300,
    expected_revision: int | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Atomically claim a planned/retryable run for one local worker."""
    if not claim_id:
        raise ValueError("claim_id is required")
    init_db(db_path)
    stamp = _iso(now)
    expires = _expiry(now, ttl_seconds)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        run = _fetch_run(conn, project_id, run_id)
        if run is None:
            conn.execute("COMMIT")
            return {"ok": False, "code": "RUN_NOT_FOUND", "state": "not_found"}
        if run["corrupt"]:
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "CORRUPT_RECORD",
                "state": "corrupt",
                "errors": run["errors"],
            }
        if run["state"] in TERMINAL_RUN_STATES:
            conn.execute("COMMIT")
            return {"ok": False, "code": "TERMINAL", "state": run["state"], "run": run}
        if run["state"] == "unknown_outcome":
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "UNKNOWN_OUTCOME_BLOCKED",
                "state": "unknown_outcome",
                "run": run,
            }
        if run["state"] == "effect_recorded":
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "RECOVERY_REQUIRED",
                "state": "effect_recorded",
                "run": run,
            }
        if run["state"] == "running":
            if run["claim_expires"] and run["claim_expires"] >= stamp:
                conn.execute("COMMIT")
                return {
                    "ok": False,
                    "code": "CLAIM_ACTIVE",
                    "state": "running",
                    "claim_id": run["claim_id"],
                }
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "STALE_CLAIM_RECOVERY_REQUIRED",
                "state": "running",
                "run": run,
            }
        if expected_revision is not None and run["revision"] != expected_revision:
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "STALE_REVISION",
                "state": run["state"],
                "revision": run["revision"],
            }
        new_revision = run["revision"] + 1
        conn.execute(
            """UPDATE durable_runs
                  SET state = 'running', claim_id = ?, claim_expires = ?,
                      revision = ?, updated = ?
                WHERE project_id = ? AND run_id = ? AND revision = ?""",
            (claim_id, expires, new_revision, stamp, project_id, run_id, run["revision"]),
        )
        conn.execute("COMMIT")
        return {
            "ok": True,
            "code": "CLAIMED",
            "state": "running",
            "claim_id": claim_id,
            "claim_expires": expires,
            "revision": new_revision,
            **_result(conn, project_id, run_id),
        }
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def _claim_error(run: dict[str, Any], claim_id: str, stamp: str) -> tuple[str, str] | None:
    if run["state"] not in {"running", "effect_recorded"}:
        return "INVALID_RUN_STATE", f"run state is {run['state']!r}"
    if run["claim_id"] != claim_id:
        return "STALE_CLAIM", "claim_id does not hold this run"
    if run["claim_expires"] and run["claim_expires"] < stamp:
        return "CLAIM_EXPIRED", "claim has expired; recover or reconcile first"
    return None


def start_step(
    db_path: Path,
    *,
    project_id: str,
    run_id: str,
    step_key: str,
    claim_id: str,
    now: float | None = None,
) -> dict[str, Any]:
    init_db(db_path)
    stamp = _iso(now)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        run = _fetch_run(conn, project_id, run_id)
        if run is None:
            conn.execute("COMMIT")
            return {"ok": False, "code": "RUN_NOT_FOUND", "state": "not_found"}
        if run["corrupt"]:
            conn.execute("COMMIT")
            return {"ok": False, "code": "CORRUPT_RECORD", "state": "corrupt"}
        error = _claim_error(run, claim_id, stamp)
        if error:
            conn.execute("COMMIT")
            return {"ok": False, "code": error[0], "state": run["state"], "message": error[1]}
        if run["state"] != "running":
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "INVALID_RUN_STATE",
                "state": run["state"],
                "message": "commit recorded effects before starting another step",
            }
        step = run["steps"].get(step_key)
        if step is None:
            conn.execute("COMMIT")
            return {"ok": False, "code": "UNKNOWN_STEP", "state": run["state"]}
        if step["state"] != "pending":
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "STEP_NOT_PENDING",
                "state": step["state"],
                "step_key": step_key,
            }
        conn.execute(
            """UPDATE durable_steps
                  SET state = 'started', revision = revision + 1, updated = ?
                WHERE project_id = ? AND run_id = ? AND step_key = ?""",
            (stamp, project_id, run_id, step_key),
        )
        conn.execute(
            """UPDATE durable_runs
                  SET revision = revision + 1, updated = ?
                WHERE project_id = ? AND run_id = ?""",
            (stamp, project_id, run_id),
        )
        conn.execute("COMMIT")
        return {
            "ok": True,
            "code": "STARTED",
            "step_key": step_key,
            **_result(conn, project_id, run_id),
        }
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def record_effect(
    db_path: Path,
    *,
    project_id: str,
    run_id: str,
    step_key: str,
    claim_id: str,
    result: str,
    now: float | None = None,
) -> dict[str, Any]:
    """Durably record an external effect outcome before final commit."""
    init_db(db_path)
    stamp = _iso(now)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        run = _fetch_run(conn, project_id, run_id)
        if run is None:
            conn.execute("COMMIT")
            return {"ok": False, "code": "RUN_NOT_FOUND", "state": "not_found"}
        if run["corrupt"]:
            conn.execute("COMMIT")
            return {"ok": False, "code": "CORRUPT_RECORD", "state": "corrupt"}
        error = _claim_error(run, claim_id, stamp)
        if error:
            conn.execute("COMMIT")
            return {"ok": False, "code": error[0], "state": run["state"], "message": error[1]}
        step = run["steps"].get(step_key)
        if step is None:
            conn.execute("COMMIT")
            return {"ok": False, "code": "UNKNOWN_STEP", "state": run["state"]}
        if step["state"] == "effect_observed":
            if step["effect_result"] == result[:2000]:
                conn.execute("COMMIT")
                return {"ok": True, "code": "EFFECT_ALREADY_RECORDED", "step_key": step_key}
            conn.execute("COMMIT")
            return {"ok": False, "code": "EFFECT_MISMATCH", "state": step["state"]}
        if step["state"] != "started":
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "INVALID_STEP_STATE",
                "state": step["state"],
                "step_key": step_key,
            }
        conn.execute(
            """UPDATE durable_steps
                  SET state = 'effect_observed', effect_result = ?,
                      revision = revision + 1, updated = ?
                WHERE project_id = ? AND run_id = ? AND step_key = ?""",
            (result[:2000], stamp, project_id, run_id, step_key),
        )
        conn.execute(
            """UPDATE durable_runs
                  SET state = 'effect_recorded', revision = revision + 1, updated = ?
                WHERE project_id = ? AND run_id = ?""",
            (stamp, project_id, run_id),
        )
        conn.execute("COMMIT")
        return {
            "ok": True,
            "code": "EFFECT_RECORDED",
            "step_key": step_key,
            **_result(conn, project_id, run_id),
        }
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def commit_step(
    db_path: Path,
    *,
    project_id: str,
    run_id: str,
    step_key: str,
    claim_id: str,
    now: float | None = None,
) -> dict[str, Any]:
    """Commit one step whose effect outcome was durably recorded."""
    init_db(db_path)
    stamp = _iso(now)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        run = _fetch_run(conn, project_id, run_id)
        if run is None:
            conn.execute("COMMIT")
            return {"ok": False, "code": "RUN_NOT_FOUND", "state": "not_found"}
        if run["corrupt"]:
            conn.execute("COMMIT")
            return {"ok": False, "code": "CORRUPT_RECORD", "state": "corrupt"}
        error = _claim_error(run, claim_id, stamp)
        if error:
            conn.execute("COMMIT")
            return {"ok": False, "code": error[0], "state": run["state"], "message": error[1]}
        step = run["steps"].get(step_key)
        if step is None:
            conn.execute("COMMIT")
            return {"ok": False, "code": "UNKNOWN_STEP", "state": run["state"]}
        if step["state"] != "effect_observed":
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "EFFECT_NOT_RECORDED",
                "state": step["state"],
                "step_key": step_key,
            }
        conn.execute(
            """UPDATE durable_steps
                  SET state = 'committed', revision = revision + 1, updated = ?
                WHERE project_id = ? AND run_id = ? AND step_key = ?""",
            (stamp, project_id, run_id, step_key),
        )
        step_rows = conn.execute(
            "SELECT state FROM durable_steps WHERE project_id = ? AND run_id = ?",
            (project_id, run_id),
        ).fetchall()
        all_committed = all(str(row[0]) == "committed" for row in step_rows)
        if all_committed:
            conn.execute(
                """UPDATE durable_runs
                      SET state = 'committed', claim_id = NULL, claim_expires = NULL,
                          error = NULL, revision = revision + 1, updated = ?
                    WHERE project_id = ? AND run_id = ?""",
                (stamp, project_id, run_id),
            )
        else:
            conn.execute(
                """UPDATE durable_runs
                      SET state = 'running', revision = revision + 1, updated = ?
                    WHERE project_id = ? AND run_id = ?""",
                (stamp, project_id, run_id),
            )
        conn.execute("COMMIT")
        return {
            "ok": True,
            "code": "COMMITTED",
            "step_key": step_key,
            "all_committed": all_committed,
            **_result(conn, project_id, run_id),
        }
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def interrupt_run(
    db_path: Path,
    *,
    project_id: str,
    run_id: str,
    claim_id: str,
    reason: str = "provider interruption",
    now: float | None = None,
) -> dict[str, Any]:
    """Mark started work as unknown-outcome after a crash/provider interruption."""
    init_db(db_path)
    stamp = _iso(now)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        run = _fetch_run(conn, project_id, run_id)
        if run is None:
            conn.execute("COMMIT")
            return {"ok": False, "code": "RUN_NOT_FOUND", "state": "not_found"}
        if run["corrupt"]:
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "CORRUPT_RECORD",
                "state": "corrupt",
                "errors": run["errors"],
            }
        error = _claim_error(run, claim_id, stamp)
        if error:
            conn.execute("COMMIT")
            return {"ok": False, "code": error[0], "state": run["state"], "message": error[1]}
        started = [key for key, step in run["steps"].items() if step["state"] == "started"]
        if not started:
            conn.execute("COMMIT")
            return {"ok": False, "code": "NO_STARTED_STEP", "state": run["state"]}
        for step_key in started:
            conn.execute(
                """UPDATE durable_steps
                      SET state = 'unknown_outcome', revision = revision + 1, updated = ?
                    WHERE project_id = ? AND run_id = ? AND step_key = ?""",
                (stamp, project_id, run_id, step_key),
            )
        conn.execute(
            """UPDATE durable_runs
                  SET state = 'unknown_outcome', claim_id = NULL, claim_expires = NULL,
                      error = ?, revision = revision + 1, updated = ?
                WHERE project_id = ? AND run_id = ?""",
            (reason[:500], stamp, project_id, run_id),
        )
        conn.execute("COMMIT")
        return {
            "ok": True,
            "code": "UNKNOWN_OUTCOME",
            "unknown_steps": started,
            **_result(conn, project_id, run_id),
        }
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def recover_run(
    db_path: Path,
    *,
    project_id: str,
    run_id: str,
    now: float | None = None,
) -> dict[str, Any]:
    """Recover after a crash/expired claim without blindly repeating effects."""
    init_db(db_path)
    stamp = _iso(now)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        run = _fetch_run(conn, project_id, run_id)
        if run is None:
            conn.execute("COMMIT")
            return {"ok": False, "code": "RUN_NOT_FOUND", "state": "not_found"}
        if run["corrupt"]:
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "CORRUPT_RECORD",
                "state": "corrupt",
                "errors": run["errors"],
            }
        if run["state"] not in {"running", "effect_recorded"}:
            conn.execute("COMMIT")
            return {"ok": True, "code": "NO_RECOVERY_NEEDED", **_result(conn, project_id, run_id)}
        if (
            run["state"] in {"running", "effect_recorded"}
            and run["claim_expires"]
            and run["claim_expires"] >= stamp
        ):
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "CLAIM_ACTIVE",
                "state": run["state"],
                **_result(conn, project_id, run_id),
            }
        started = [key for key, step in run["steps"].items() if step["state"] == "started"]
        if started:
            all_idempotent = all(run["steps"][key]["idempotent"] for key in started)
            if all_idempotent:
                for step_key in started:
                    conn.execute(
                        """UPDATE durable_steps
                              SET state = 'pending', revision = revision + 1, updated = ?
                            WHERE project_id = ? AND run_id = ? AND step_key = ?""",
                        (stamp, project_id, run_id, step_key),
                    )
                conn.execute(
                    """UPDATE durable_runs
                          SET state = 'planned', claim_id = NULL, claim_expires = NULL,
                              error = NULL, revision = revision + 1, updated = ?
                        WHERE project_id = ? AND run_id = ?""",
                    (stamp, project_id, run_id),
                )
                conn.execute("COMMIT")
                return {
                    "ok": True,
                    "code": "RECOVERED_IDEMPOTENT_RETRY",
                    "reset_steps": started,
                    **_result(conn, project_id, run_id),
                }
            for step_key in started:
                conn.execute(
                    """UPDATE durable_steps
                          SET state = 'unknown_outcome', revision = revision + 1, updated = ?
                        WHERE project_id = ? AND run_id = ? AND step_key = ?""",
                    (stamp, project_id, run_id, step_key),
                )
            conn.execute(
                """UPDATE durable_runs
                      SET state = 'unknown_outcome', claim_id = NULL, claim_expires = NULL,
                          error = ?, revision = revision + 1, updated = ?
                    WHERE project_id = ? AND run_id = ?""",
                ("crash during started step; outcome unknown", stamp, project_id, run_id),
            )
            conn.execute("COMMIT")
            return {
                "ok": True,
                "code": "UNKNOWN_OUTCOME",
                "unknown_steps": started,
                **_result(conn, project_id, run_id),
            }
        observed = [key for key, step in run["steps"].items() if step["state"] == "effect_observed"]
        for step_key in observed:
            conn.execute(
                """UPDATE durable_steps
                      SET state = 'committed', revision = revision + 1, updated = ?
                    WHERE project_id = ? AND run_id = ? AND step_key = ?""",
                (stamp, project_id, run_id, step_key),
            )
        step_rows = conn.execute(
            "SELECT state FROM durable_steps WHERE project_id = ? AND run_id = ?",
            (project_id, run_id),
        ).fetchall()
        all_committed = all(str(row[0]) == "committed" for row in step_rows)
        next_state = "committed" if all_committed else "planned"
        conn.execute(
            """UPDATE durable_runs
                  SET state = ?, claim_id = NULL, claim_expires = NULL,
                      error = NULL, revision = revision + 1, updated = ?
                WHERE project_id = ? AND run_id = ?""",
            (next_state, stamp, project_id, run_id),
        )
        conn.execute("COMMIT")
        return {
            "ok": True,
            "code": "RECOVERED_RECORDED_EFFECTS" if observed else "RECOVERED_PLANNED",
            "committed_steps": observed,
            **_result(conn, project_id, run_id),
        }
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def reconcile_run(
    db_path: Path,
    *,
    project_id: str,
    run_id: str,
    step_key: str,
    resolution: str = "idempotency",
    result: str = "",
    external_lookup: Any = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Resolve an unknown-outcome step using external evidence/idempotency lookup."""
    if resolution not in {"effect_confirmed", "no_effect", "idempotency"}:
        raise ValueError("resolution must be effect_confirmed, no_effect or idempotency")
    init_db(db_path)
    stamp = _iso(now)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        run = _fetch_run(conn, project_id, run_id)
        if run is None:
            conn.execute("COMMIT")
            return {"ok": False, "code": "RUN_NOT_FOUND", "state": "not_found"}
        if run["corrupt"]:
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "CORRUPT_RECORD",
                "state": "corrupt",
                "errors": run["errors"],
            }
        if run["state"] != "unknown_outcome":
            conn.execute("COMMIT")
            return {"ok": False, "code": "NOT_UNKNOWN_OUTCOME", "state": run["state"]}
        step = run["steps"].get(step_key)
        if step is None or step["state"] != "unknown_outcome":
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "STEP_NOT_UNKNOWN",
                "step_key": step_key,
                "state": step["state"] if step else "missing",
            }
        idempotency_key = step["idempotency_key"]
        if resolution == "idempotency":
            if external_lookup is None:
                conn.execute("COMMIT")
                return {
                    "ok": False,
                    "code": "IDEMPOTENCY_LOOKUP_REQUIRED",
                    "step_key": step_key,
                }
            try:
                looked_up = external_lookup(idempotency_key)
            except Exception:
                conn.execute("COMMIT")
                return {
                    "ok": False,
                    "code": "IDEMPOTENCY_LOOKUP_FAILED",
                    "step_key": step_key,
                }
            if looked_up is None:
                resolution = "no_effect"
            else:
                resolution = "effect_confirmed"
                result = str(looked_up)
        if resolution == "effect_confirmed":
            conn.execute(
                """UPDATE durable_steps
                      SET state = 'committed', effect_result = ?,
                          revision = revision + 1, updated = ?
                    WHERE project_id = ? AND run_id = ? AND step_key = ?""",
                (result[:2000], stamp, project_id, run_id, step_key),
            )
        else:
            conn.execute(
                """UPDATE durable_steps
                      SET state = 'pending', effect_result = NULL,
                          revision = revision + 1, updated = ?
                    WHERE project_id = ? AND run_id = ? AND step_key = ?""",
                (stamp, project_id, run_id, step_key),
            )
        step_rows = conn.execute(
            "SELECT state FROM durable_steps WHERE project_id = ? AND run_id = ?",
            (project_id, run_id),
        ).fetchall()
        remaining_unknown = any(str(row[0]) == "unknown_outcome" for row in step_rows)
        all_committed = all(str(row[0]) == "committed" for row in step_rows)
        if remaining_unknown:
            next_state = "unknown_outcome"
        elif all_committed:
            next_state = "committed"
        else:
            next_state = "planned"
        conn.execute(
            """UPDATE durable_runs
                  SET state = ?, error = NULL, revision = revision + 1, updated = ?
                WHERE project_id = ? AND run_id = ?""",
            (next_state, stamp, project_id, run_id),
        )
        conn.execute("COMMIT")
        return {
            "ok": True,
            "code": "RECONCILED",
            "resolution": resolution,
            "step_key": step_key,
            "idempotency_key": idempotency_key,
            **_result(conn, project_id, run_id),
        }
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def cancel_run(
    db_path: Path, *, project_id: str, run_id: str, now: float | None = None
) -> dict[str, Any]:
    init_db(db_path)
    stamp = _iso(now)
    conn = connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        run = _fetch_run(conn, project_id, run_id)
        if run is None:
            conn.execute("COMMIT")
            return {"ok": False, "code": "RUN_NOT_FOUND", "state": "not_found"}
        if run["corrupt"]:
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "CORRUPT_RECORD",
                "state": "corrupt",
                "errors": run["errors"],
            }
        if run["state"] in TERMINAL_RUN_STATES:
            conn.execute("COMMIT")
            return {"ok": True, "code": "ALREADY_TERMINAL", "state": run["state"], "run": run}
        if run["state"] == "unknown_outcome":
            conn.execute("COMMIT")
            return {"ok": False, "code": "UNKNOWN_OUTCOME_BLOCKED", "state": "unknown_outcome"}
        risky_steps = [
            key
            for key, step in run["steps"].items()
            if step["state"] in {"started", "effect_observed", "unknown_outcome"}
        ]
        if run["state"] in {"running", "effect_recorded"} or risky_steps:
            conn.execute("COMMIT")
            return {
                "ok": False,
                "code": "IN_FLIGHT_EFFECT_RECOVERY_REQUIRED",
                "state": run["state"],
                "risky_steps": risky_steps,
            }
        conn.execute(
            """UPDATE durable_runs
                  SET state = 'cancelled', claim_id = NULL, claim_expires = NULL,
                      revision = revision + 1, updated = ?
                WHERE project_id = ? AND run_id = ?""",
            (stamp, project_id, run_id),
        )
        conn.execute("COMMIT")
        return {
            "ok": True,
            "code": "CANCELLED",
            "state": "cancelled",
            **_result(conn, project_id, run_id),
        }
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()


def backup_database(db_path: Path, backup_path: Path) -> None:
    """Safe SQLite backup for migration rehearsal/rollback snapshots."""
    if not db_path.exists():
        raise FileNotFoundError(f"database not found: {db_path}")
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    source = connect(db_path)
    target = sqlite3.connect(str(backup_path))
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()


def restore_database(backup_path: Path, target_path: Path) -> None:
    """Restore backup into target via SQLite backup API (disposable targets only)."""
    if not backup_path.exists():
        raise FileNotFoundError(f"backup not found: {backup_path}")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(str(backup_path))
    target = connect(target_path)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()


def serialize_run(run: dict[str, Any]) -> str:
    return json.dumps(run, sort_keys=True, default=str)
