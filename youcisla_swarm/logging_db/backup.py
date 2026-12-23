"""Copies of the database: make, check and list. `restore` puts one back.

A copy is written under another name, checked, and only then given its final
name, so a file in the backup folder is always complete. Copies hold the same
prompts and answers as the database, and `prune` does not reach them.

Signing keys are not copied. To check the audit log of a copy on another
computer, move the `audit.key*` files there as well.
"""

from __future__ import annotations

import os
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .connections import connect
from .schema import SCHEMA_VERSION

FOLDER = "backups"
KEEP_AUTOMATIC = 3
LOCK_SECONDS = 10.0
#: SQLITE_BUSY and SQLITE_LOCKED. The module names them only from Python 3.11 on.
_BUSY = (5, 6)
_NAME_RE = re.compile(r"^(?P<stem>.+)-(?P<time>\d{8}T\d{12}Z)-(?P<label>[a-z0-9-]+)\.db$")


class BackupError(RuntimeError):
    """A copy could not be made, checked or put back."""


def folder(db_path: Path) -> Path:
    return db_path.parent / FOLDER


def copy_into(source: sqlite3.Connection, target: sqlite3.Connection) -> None:
    """Copy in one transaction, and give up when the target stays locked."""
    deadline = time.monotonic() + LOCK_SECONDS

    def progress(status: int, remaining: int, _total: int) -> None:
        if status in _BUSY and time.monotonic() > deadline:
            raise BackupError("the database is in use; stop the daemon and try again")

    source.backup(target, pages=-1, progress=progress)


def check(path: Path) -> dict[str, Any]:
    """Read the whole file and report whether it is a usable database."""
    result: dict[str, Any] = {"path": str(path), "ok": False, "schema_version": None, "error": None}
    if not path.is_file():
        return {**result, "error": "no such file"}
    result["bytes"] = path.stat().st_size
    try:
        with closing(connect(path)) as conn:
            conn.execute("PRAGMA query_only = 1")
            found = [str(row[0]) for row in conn.execute("PRAGMA integrity_check(5)")]
            if found != ["ok"]:
                return {**result, "error": "; ".join(found)}
            tables = {
                row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            if "executions" not in tables:
                return {**result, "error": "it is not a Youcisla Swarm database"}
            version = 0
            if "schema_meta" in tables:
                row = conn.execute(
                    "SELECT value FROM schema_meta WHERE key = 'schema_version'"
                ).fetchone()
                version = int(row[0]) if row else 0
            result["schema_version"] = version
            result["executions"] = conn.execute("SELECT COUNT(*) FROM executions").fetchone()[0]
    except (sqlite3.Error, ValueError) as exc:
        return {**result, "error": str(exc)}
    if version > SCHEMA_VERSION:
        return {**result, "error": f"it comes from a newer version (database version {version})"}
    return {**result, "ok": True}


def create(db_path: Path, label: str = "manual", *, keep: int = 0) -> Path:
    """Copy the database while it may be in use. `keep` limits copies per label."""
    if not re.fullmatch(r"[a-z0-9-]+", label):
        raise BackupError("a label has only a-z, 0-9 and hyphens")
    if not db_path.is_file():
        raise BackupError(f"there is no database at {db_path}")
    target_dir = folder(db_path)
    target_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    final = target_dir / f"{db_path.stem}-{stamp}-{label}.db"
    partial = final.with_suffix(f".{os.getpid()}.partial")
    try:
        os.close(os.open(str(partial), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        with closing(connect(db_path)) as source, closing(connect(partial)) as target:
            copy_into(source, target)
            # One file is easier to move than a file and its write-ahead log.
            target.execute("PRAGMA journal_mode = DELETE")
        report = check(partial)
        if not report["ok"]:
            raise BackupError(f"the copy is not usable: {report['error']}")
        os.replace(partial, final)
    except (OSError, sqlite3.Error) as exc:
        raise BackupError(f"cannot copy {db_path}: {exc}") from exc
    finally:
        partial.unlink(missing_ok=True)
    if keep > 0:
        same = [row for row in list_backups(db_path) if row["label"] == label]
        for old in same[keep:]:
            Path(old["path"]).unlink(missing_ok=True)
    return final


def before_upgrade(db_path: Path, version: int) -> Path:
    """The copy made before a new version changes the database."""
    try:
        return create(db_path, "before-upgrade", keep=KEEP_AUTOMATIC)
    except BackupError as exc:
        raise BackupError(
            f"{exc}. The database was not upgraded to version {version}, and nothing was changed"
        ) from exc


def list_backups(db_path: Path) -> list[dict[str, Any]]:
    """Copies of this database, newest first."""
    found = []
    for path in folder(db_path).glob("*.db"):
        match = _NAME_RE.match(path.name)
        if match and match["stem"] == db_path.stem:
            created = datetime.strptime(match["time"], "%Y%m%dT%H%M%S%fZ")
            found.append(
                {
                    "name": path.name,
                    "path": str(path),
                    "label": match["label"],
                    "created": created.replace(tzinfo=timezone.utc).isoformat(),
                    "bytes": path.stat().st_size,
                }
            )
    return sorted(found, key=lambda row: str(row["created"]), reverse=True)
