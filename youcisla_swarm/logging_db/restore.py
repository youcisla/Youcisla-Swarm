"""Put a copy of the database back without losing the present one."""

from __future__ import annotations

import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .backup import BackupError, check, copy_into, create, folder
from .connections import connect
from .migrations import upgrade_copy


def _keep_newer_audit_log(prepared: sqlite3.Connection, current: Path) -> bool:
    """Carry over the present audit log when it continues the one in the copy.

    Going back to old data must not remove the record of what happened since.
    """
    with closing(connect(current)) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'audit_log'").fetchone():
            return False
        rows = conn.execute(
            "SELECT id, timestamp, kind, detail, previous, mac FROM audit_log ORDER BY id"
        ).fetchall()
    last = prepared.execute("SELECT id, mac FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    if last is not None and (last[0], last[1]) not in {(row[0], row[5]) for row in rows}:
        return False
    prepared.execute("DELETE FROM audit_log")
    prepared.executemany("INSERT INTO audit_log VALUES (?, ?, ?, ?, ?, ?)", rows)
    return True


def restore(db_path: Path, source: Path) -> dict[str, Any]:
    """Put a copy back. The present database is kept beside it.

    Everything is prepared in a separate file first, so a crash leaves either
    the old database or the restored one. Recorded approvals are withdrawn: one
    that was used since the copy must not become usable again.
    """
    started = time.perf_counter()
    report = check(source)
    if not report["ok"]:
        raise BackupError(f"{source} cannot be restored: {report['error']}")
    present = check(db_path) if db_path.exists() else None
    healthy = bool(present and present["ok"])
    if present and not healthy and "locked" in str(present["error"]):
        raise BackupError("the database is in use; stop the daemon and try again")
    if present and not healthy and "newer version" in str(present["error"]):
        raise BackupError(f"the present database is fine, but {present['error']}")
    kept: Path | None = create(db_path, "before-restore") if healthy else None

    target_dir = folder(db_path)
    target_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    prepared = target_dir / f"restore-{os.getpid()}.partial"
    try:
        prepared.unlink(missing_ok=True)
        os.close(os.open(str(prepared), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        with closing(connect(source)) as old, closing(connect(prepared)) as new:
            copy_into(old, new)
            new.execute("PRAGMA journal_mode = DELETE")
        upgrade_copy(prepared)
        with closing(connect(prepared)) as new:
            new.execute("BEGIN IMMEDIATE")
            new.execute("UPDATE approvals SET state = 'revoked', mac = '' WHERE state = 'active'")
            audit_kept = bool(kept and _keep_newer_audit_log(new, kept))
            new.execute("COMMIT")
        final = check(prepared)
        if not final["ok"]:
            raise BackupError(f"the restored database is not usable: {final['error']}")
        if healthy:
            with closing(connect(prepared)) as new, closing(connect(db_path)) as live:
                copy_into(new, live)
        else:
            kept = _set_aside(db_path)
            os.replace(prepared, db_path)
    except (OSError, sqlite3.Error) as exc:
        raise BackupError(f"cannot restore {source}: {exc}") from exc
    finally:
        prepared.unlink(missing_ok=True)
    return {
        "restored": str(source),
        "previous": str(kept) if kept else None,
        "previous_was_damaged": bool(present) and not healthy,
        "audit_log_kept": audit_kept,
        "executions": final["executions"],
        "schema_version": final["schema_version"],
        "seconds": round(time.perf_counter() - started, 3),
    }


def _set_aside(db_path: Path) -> Path | None:
    """Move a damaged database and its side files away. Nothing is deleted."""
    if not db_path.exists():
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    kept = db_path.with_name(f"{db_path.name}.damaged-{stamp}")
    # Side files first: an old write-ahead log must never meet the restored file.
    for suffix in ("-wal", "-shm", "-journal"):
        side = db_path.with_name(db_path.name + suffix)
        if side.exists():
            os.replace(side, kept.with_name(kept.name + suffix))
    os.replace(db_path, kept)
    return kept
