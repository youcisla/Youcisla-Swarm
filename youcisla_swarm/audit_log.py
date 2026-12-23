"""Signed, append-only log of what the runtime allowed and refused.

Every entry signs its content and the signature before it, so a changed,
reordered or removed entry breaks the chain. The key is local: this detects
edits by someone without the key and says nothing about who published a skill.
Deleting the newest entries leaves a valid shorter chain, so compare the entry
count and last signature with a copy kept elsewhere (`audit export`).

Entries hold ids, decisions and reasons. Prompts and outputs are never stored.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .attest import canonical_json, load_key, load_or_create_key
from .logging_db import init_db
from .logging_db.connections import connect

GENESIS = "0" * 64


def key_path(db_path: Path) -> Path:
    return db_path.parent / "audit.key"


def _mac(key: bytes, row: tuple[int, str, str, str, str]) -> str:
    return hmac.new(key, canonical_json(list(row)), hashlib.sha256).hexdigest()


def append(db_path: Path | None, kind: str, detail: dict[str, Any]) -> str:
    """Add one entry and return its signature. Raises when it cannot be stored."""
    if db_path is None:
        raise ValueError("no database for the audit log")
    init_db(db_path)
    key = load_or_create_key(key_path(db_path))
    now = datetime.now(timezone.utc).isoformat()
    body = json.dumps(detail, sort_keys=True, ensure_ascii=False)
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            last = conn.execute("SELECT id, mac FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
            entry_id, previous = (int(last[0]) + 1, str(last[1])) if last else (1, GENESIS)
            mac = _mac(key, (entry_id, now, kind, body, previous))
            conn.execute(
                "INSERT INTO audit_log (id, timestamp, kind, detail, previous, mac) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (entry_id, now, kind, body, previous, mac),
            )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    return mac


def entries(db_path: Path) -> list[dict[str, Any]]:
    init_db(db_path)
    with closing(connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT id, timestamp, kind, detail, previous, mac FROM audit_log ORDER BY id"
        ).fetchall()
    names = ("id", "timestamp", "kind", "detail", "previous", "mac")
    return [dict(zip(names, row, strict=True)) for row in rows]


def verify(db_path: Path) -> dict[str, Any]:
    """Check the whole chain. `head` is the last signature."""
    rows = entries(db_path)
    if not rows:
        return {"ok": True, "entries": 0, "head": GENESIS, "error": None}
    result: dict[str, Any] = {"ok": False, "entries": len(rows), "head": rows[-1]["mac"]}
    try:
        key = load_key(key_path(db_path))
    except (OSError, ValueError) as exc:
        return {**result, "error": str(exc)}
    previous = GENESIS
    for expected_id, row in enumerate(rows, 1):
        signed = (row["id"], row["timestamp"], row["kind"], row["detail"], row["previous"])
        if (
            row["id"] != expected_id
            or row["previous"] != previous
            or not hmac.compare_digest(row["mac"], _mac(key, signed))
        ):
            return {**result, "error": f"entry {row['id']} was changed, moved or follows a gap"}
        previous = row["mac"]
    return {**result, "ok": True, "error": None}
