"""Recorded answers to the actions the gate asks about.

The gate answers `confirm` for a risky action. A person can record a yes or a no
for that exact action, in that workspace, for a limited time and a limited number
of uses. Every answer is signed with a local key, so a row that was added or
edited without the key does not count.

This does not stop a program that can read the key file. The command that grants
an answer needs a terminal, and the gate refuses an agent that asks to run it.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import Any

from .attest import canonical_json, key_permission_error, load_key, load_or_create_key
from .logging_db import init_db
from .logging_db.connections import connect
from .policy import PolicyAction, PolicyDecision, decide, scan_text

DEFAULT_MINUTES = 15
MAX_MINUTES = 7 * 24 * 60
MAX_USES = 100
_FIELDS = (
    *("id", "digest", "kind", "rule_id", "summary", "verdict", "source", "reason"),
    *("created", "expires", "uses_left", "state"),
)
_CLOCK_SLACK = 60.0


class ApprovalRefused(ValueError):
    """The answer cannot be recorded."""


def key_path(db_path: Path) -> Path:
    return db_path.parent / "approval.key"


def digest(action: PolicyAction, rule_id: str | None) -> str:
    """Identify one action: its exact text, where it runs and the rule it met."""
    where = str(Path(str(action.context.get("workspace") or Path.cwd())).expanduser().resolve())
    direction = str(action.context.get("direction") or "inbound") if action.kind == "text" else ""
    body = [action.kind, action.value, where, direction, rule_id or ""]
    return hashlib.sha256(canonical_json(body)).hexdigest()


def _mac(key: bytes, row: dict[str, Any]) -> str:
    return hmac.new(
        key, canonical_json([row[name] for name in _FIELDS]), hashlib.sha256
    ).hexdigest()


def _summary(value: str) -> str:
    if scan_text(value, "outbound"):
        return "(not shown: it looks like it contains a secret)"
    line = " ".join(value.split())
    return line if len(line) <= 200 else line[:197] + "..."


def record(
    db_path: Path,
    action: PolicyAction,
    decision: PolicyDecision,
    *,
    verdict: str,
    source: str,
    reason: str = "",
    minutes: int = DEFAULT_MINUTES,
    uses: int = 1,
) -> dict[str, Any]:
    """Store a yes (`allow`) or a no (`deny`) for one action the gate asks about."""
    if verdict not in ("allow", "deny"):
        raise ApprovalRefused("an answer is allow or deny")
    if decision.decision != "confirm":
        raise ApprovalRefused(
            f"the gate answers {decision.decision} for this action, so there is nothing to approve"
        )
    if not source.strip():
        raise ApprovalRefused("say who or what gave this answer")
    if not 1 <= minutes <= MAX_MINUTES:
        raise ApprovalRefused(f"minutes must be between 1 and {MAX_MINUTES}")
    if not 1 <= uses <= MAX_USES:
        raise ApprovalRefused(f"uses must be between 1 and {MAX_USES}")
    init_db(db_path)
    key = load_or_create_key(key_path(db_path))
    now = time.time()
    row: dict[str, Any] = {
        "digest": digest(action, decision.rule_id),
        "kind": action.kind,
        "rule_id": decision.rule_id or "",
        "summary": _summary(action.value),
        "verdict": verdict,
        "source": source.strip(),
        "reason": reason.strip(),
        "created": now,
        "expires": now + minutes * 60,
        "uses_left": uses,
        "state": "active",
    }
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            names = ", ".join(row)
            marks = ", ".join("?" * len(row))
            cursor = conn.execute(
                f"INSERT INTO approvals ({names}, mac) VALUES ({marks}, '')", tuple(row.values())
            )
            row["id"] = cursor.lastrowid
            conn.execute("UPDATE approvals SET mac = ? WHERE id = ?", (_mac(key, row), row["id"]))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    return row


def _rows(conn: Any, where: str = "", values: tuple = ()) -> list[dict[str, Any]]:
    names = (*_FIELDS, "mac")
    found = conn.execute(f"SELECT {', '.join(names)} FROM approvals {where} ORDER BY id", values)
    return [dict(zip(names, row, strict=True)) for row in found.fetchall()]


def _status(row: dict[str, Any], key: bytes | None, now: float) -> str:
    """`active`, or why this answer does not count."""
    if row["state"] == "revoked":
        return "revoked"
    if key is None or not hmac.compare_digest(str(row["mac"]), _mac(key, row)):
        return "invalid"
    if row["state"] != "active":
        return "invalid"
    if row["uses_left"] < 1:
        return "used"
    if now >= row["expires"] or row["created"] > now + _CLOCK_SLACK:
        return "expired"
    return "active"


def _key(db_path: Path) -> bytes | None:
    """The signing key, or None when it is missing, damaged or readable by others."""
    path = key_path(db_path)
    try:
        key = load_key(path)
    except (OSError, ValueError):
        return None
    return None if key_permission_error(path) else key


def settle(db_path: Path, action: PolicyAction, decision: PolicyDecision) -> PolicyDecision:
    """Replace a `confirm` by a recorded answer. A yes is used up here.

    Any problem leaves the `confirm` in place.
    """
    key = _key(db_path) if db_path.exists() else None
    if key is None:
        return decision
    now = time.time()
    try:
        init_db(db_path)
        with closing(connect(db_path)) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                rows = _rows(conn, "WHERE digest = ?", (digest(action, decision.rule_id),))
                live = [row for row in rows if _status(row, key, now) == "active"]
                chosen = next((row for row in live if row["verdict"] == "deny"), None)
                if chosen is None and live:
                    chosen = live[0]
                    used = {**chosen, "uses_left": chosen["uses_left"] - 1}
                    conn.execute(
                        "UPDATE approvals SET uses_left = ?, mac = ? WHERE id = ?",
                        (used["uses_left"], _mac(key, used), used["id"]),
                    )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
    except Exception as exc:
        return replace(decision, reason=f"{decision.reason} (answers cannot be read: {exc})")
    if chosen is None:
        return decision
    word = "approved" if chosen["verdict"] == "allow" else "refused"
    settled = decide(
        action,
        chosen["verdict"],
        decision.rule_id,
        f"{word} by {chosen['source']} (answer {chosen['id']})",
        segments=decision.segments,
        scope=decision.scope,
    )
    return replace(settled, approval=int(chosen["id"]))


def list_answers(db_path: Path) -> list[dict[str, Any]]:
    """Every stored answer with its present status, without the signature."""
    init_db(db_path)
    key, now = _key(db_path), time.time()
    with closing(connect(db_path)) as conn:
        rows = _rows(conn)
    return [
        {**{name: row[name] for name in _FIELDS}, "status": _status(row, key, now)} for row in rows
    ]


def revoke(db_path: Path, answer_id: int | None = None) -> int:
    """Withdraw one answer, or all of them. Returns how many were withdrawn."""
    init_db(db_path)
    where, values = ("AND id = ?", (answer_id,)) if answer_id is not None else ("", ())
    with closing(connect(db_path)) as conn:
        # The old signature no longer fits the row, so it cannot come back to life.
        return conn.execute(
            f"UPDATE approvals SET state = 'revoked', mac = '' WHERE state = 'active' {where}",
            values,
        ).rowcount


def rotate(db_path: Path) -> int:
    """Withdraw every answer and forget the key. The next answer makes a new one."""
    count = revoke(db_path)
    key_path(db_path).unlink(missing_ok=True)
    return count
