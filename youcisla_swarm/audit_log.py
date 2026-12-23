"""Signed, append-only log of what the runtime allowed and refused.

Every entry signs its content and the signature before it, so a changed,
reordered or removed entry breaks the chain. The key is local: this detects
edits by someone without the key and says nothing about who published a skill.
Deleting the newest entries leaves a valid shorter chain, so compare the entry
count and last signature with a copy kept elsewhere (`audit export`).

A new key can take over with `rotate`. The last entry under the old key names the
new one, and the old key is kept to check the entries it signed. Someone who has
only the old key cannot change those entries, because the new key signs what
follows them.

Entries hold ids, decisions and reasons. Prompts and outputs are never stored.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .attest import (
    KEY_BYTES,
    canonical_json,
    fingerprint,
    load_key,
    load_or_create_key,
    write_key,
)
from .logging_db import init_db
from .logging_db.connections import connect

GENESIS = "0" * 64
KEY_CHANGE = "key_change"


def key_path(db_path: Path) -> Path:
    return db_path.parent / "audit.key"


def _mac(key: bytes, row: tuple[int, str, str, str, str]) -> str:
    return hmac.new(key, canonical_json(list(row)), hashlib.sha256).hexdigest()


def _keys(db_path: Path) -> dict[str, tuple[Path, bytes]]:
    """The first key and every later one, by fingerprint."""
    first = key_path(db_path)
    paths = [first, *sorted(first.parent.glob(first.name + "." + "[0-9a-f]" * 16))]
    return {fingerprint(key): (path, key) for path in paths for key in (load_key(path),)}


def _active_key(conn: sqlite3.Connection, db_path: Path) -> bytes:
    """The key named by the newest change of key, or the first key."""
    row = conn.execute(
        "SELECT detail FROM audit_log WHERE kind = ? ORDER BY id DESC LIMIT 1", (KEY_CHANGE,)
    ).fetchone()
    if row is None:
        return load_or_create_key(key_path(db_path))
    name = str(json.loads(row[0]).get("new_key"))
    found = _keys(db_path).get(name)
    if found is None:
        raise ValueError(f"the audit key {name} is missing")
    return found[1]


def _insert(conn: sqlite3.Connection, key: bytes, kind: str, detail: dict[str, Any]) -> str:
    now = datetime.now(timezone.utc).isoformat()
    body = json.dumps(detail, sort_keys=True, ensure_ascii=False)
    last = conn.execute("SELECT id, mac FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    entry_id, previous = (int(last[0]) + 1, str(last[1])) if last else (1, GENESIS)
    mac = _mac(key, (entry_id, now, kind, body, previous))
    conn.execute(
        "INSERT INTO audit_log (id, timestamp, kind, detail, previous, mac) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (entry_id, now, kind, body, previous, mac),
    )
    return mac


def append(db_path: Path | None, kind: str, detail: dict[str, Any]) -> str:
    """Add one entry and return its signature. Raises when it cannot be stored."""
    if db_path is None:
        raise ValueError("no database for the audit log")
    if kind == KEY_CHANGE:
        raise ValueError("only rotate may write a change of key")
    init_db(db_path)
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            mac = _insert(conn, _active_key(conn, db_path), kind, detail)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    return mac


def rotate(db_path: Path) -> str:
    """Continue the log under a new key and return that key's fingerprint."""
    report = verify(db_path)
    if not report["ok"]:
        raise ValueError(f"the log does not verify, so its key was not changed: {report['error']}")
    key = secrets.token_bytes(KEY_BYTES)
    name = fingerprint(key)
    path = key_path(db_path).with_name(f"{key_path(db_path).name}.{name}")
    write_key(path, key)
    try:
        with closing(connect(db_path)) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                _insert(conn, _active_key(conn, db_path), KEY_CHANGE, {"new_key": name})
                _insert(conn, key, "key_in_use", {"key": name})
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return name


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
        keys = _keys(db_path)
    except (OSError, ValueError) as exc:
        return {**result, "error": str(exc)}
    unused = set(keys) - {fingerprint(key)}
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
        if row["kind"] == KEY_CHANGE:
            name = str(json.loads(row["detail"]).get("new_key"))
            if name not in keys:
                return {**result, "error": f"the audit key {name} is missing"}
            key = keys[name][1]
            unused.discard(name)
    if unused:
        files = ", ".join(keys[name][0].name for name in sorted(unused))
        return {
            **result,
            "error": f"no entry names the key in {files}. Entries after a change of key were "
            "removed, an older database was put back, or the change was interrupted",
        }
    return {**result, "ok": True, "error": None}
