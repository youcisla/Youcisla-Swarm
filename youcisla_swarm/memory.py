"""Opt-in project memory: short facts with a source, a confidence and an expiry.

Nothing is captured automatically and no model is called. A new note is a
candidate. It is used only after someone approves it, and only while its
confidence stays above the configured minimum. Confidence is a heuristic that
moves with reported outcomes. It is not a probability and never grants
permission for anything.
"""

from __future__ import annotations

import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .lexical import terms
from .logging_db import init_db
from .logging_db.connections import connect

KINDS = ("fact", "preference", "procedure")
STATES = ("candidate", "active", "rejected")
OUTCOMES = ("success", "failure", "correction")
GLOBAL = "*"
MAX_CHARS = 1000
START_CONFIDENCE = 0.5
_COLUMNS = (
    "id, project_id, kind, text, source, evidence, confidence, state, revision, expires, created"
)


class MemoryRefused(ValueError):
    """The note cannot be stored or changed."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row(row: tuple) -> dict[str, Any]:
    record = dict(zip(_COLUMNS.split(", "), row, strict=True))
    expires = record["expires"]
    record["expired"] = expires is not None and expires <= time.time()
    return record


def add(
    db_path: Path,
    project_id: str,
    text: str,
    *,
    kind: str = "fact",
    source: str,
    evidence: str = "",
    ttl_days: int = 0,
) -> dict[str, Any]:
    """Store a candidate note. Secrets and instruction-like text are refused."""
    from .policy import scan_text, worst

    text = " ".join(text.split())
    if not text or len(text) > MAX_CHARS:
        raise MemoryRefused(f"a note must have 1 to {MAX_CHARS} characters")
    if kind not in KINDS:
        raise MemoryRefused(f"kind must be one of {', '.join(KINDS)}")
    if not source.strip():
        raise MemoryRefused("a note needs a source")
    # Outbound rules find secrets, inbound rules find injected instructions.
    for value in (text, source, evidence):
        found = worst([*scan_text(value, "outbound"), *scan_text(value, "inbound")])
        if found is not None and found.decision != "allow":
            raise MemoryRefused(f"refused by the {found.rule_id} rule")
    init_db(db_path)
    now = _now()
    expires = time.time() + ttl_days * 86400 if ttl_days else None
    with closing(connect(db_path)) as conn:
        conn.execute(
            """INSERT INTO memories
               (project_id, kind, text, source, evidence, confidence, state, expires, created, updated)
               VALUES (?, ?, ?, ?, ?, ?, 'candidate', ?, ?, ?)
               ON CONFLICT(project_id, text) DO NOTHING""",
            (project_id, kind, text, source, evidence, START_CONFIDENCE, expires, now, now),
        )
        row = conn.execute(
            f"SELECT {_COLUMNS} FROM memories WHERE project_id = ? AND text = ?",
            (project_id, text),
        ).fetchone()
    return _row(row)


def get(db_path: Path, memory_id: int) -> dict[str, Any]:
    init_db(db_path)
    with closing(connect(db_path)) as conn:
        row = conn.execute(f"SELECT {_COLUMNS} FROM memories WHERE id = ?", (memory_id,)).fetchone()
        if row is None:
            raise MemoryRefused(f"no note with id {memory_id}")
        events = conn.execute(
            "SELECT event_key, outcome, before, after, reason, created FROM memory_events "
            "WHERE memory_id = ? ORDER BY id",
            (memory_id,),
        ).fetchall()
    names = ("event", "outcome", "before", "after", "reason", "created")
    return {**_row(row), "history": [dict(zip(names, event, strict=True)) for event in events]}


def list_notes(db_path: Path, project_id: str | None) -> list[dict[str, Any]]:
    """Notes of one project plus global ones; every project when None."""
    init_db(db_path)
    where, params = ("WHERE project_id IN (?, ?)", (project_id, GLOBAL)) if project_id else ("", ())
    with closing(connect(db_path)) as conn:
        rows = conn.execute(
            f"SELECT {_COLUMNS} FROM memories {where} ORDER BY id", params
        ).fetchall()
    return [_row(row) for row in rows]


def updated_confidence(current: float, outcome: str) -> float:
    """Success closes a fifth of the gap to 1; failure removes two fifths."""
    if outcome == "success":
        return round(current + (1 - current) * 0.2, 4)
    if outcome == "failure":
        return round(current * 0.6, 4)
    return 0.0


def record_outcome(
    db_path: Path, memory_id: int, outcome: str, *, event_key: str, reason: str = ""
) -> dict[str, Any]:
    """Move confidence once per event. A correction rejects the note."""
    if outcome not in OUTCOMES:
        raise MemoryRefused(f"outcome must be one of {', '.join(OUTCOMES)}")
    if not event_key:
        raise MemoryRefused("an outcome needs an event key, such as an execution id")
    init_db(db_path)
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                "SELECT confidence FROM memories WHERE id = ?", (memory_id,)
            ).fetchone()
            if row is None:
                raise MemoryRefused(f"no note with id {memory_id}")
            before, after = float(row[0]), updated_confidence(float(row[0]), outcome)
            added = conn.execute(
                """INSERT INTO memory_events
                   (memory_id, event_key, outcome, before, after, reason, created)
                   VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(memory_id, event_key) DO NOTHING""",
                (memory_id, event_key, outcome, before, after, reason, _now()),
            ).rowcount
            if added:
                conn.execute(
                    """UPDATE memories SET confidence = ?, revision = revision + 1, updated = ?,
                       state = CASE WHEN ? = 'correction' THEN 'rejected' ELSE state END
                       WHERE id = ?""",
                    (after, _now(), outcome, memory_id),
                )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    return get(db_path, memory_id)


def approve(db_path: Path, memory_id: int, *, for_all_projects: bool = False) -> dict[str, Any]:
    """Allow a note to be used. Someone who read it has to ask for this."""
    note = get(db_path, memory_id)
    if note["state"] == "rejected":
        raise MemoryRefused("a corrected note cannot be approved; add the right one instead")
    project = GLOBAL if for_all_projects else note["project_id"]
    with closing(connect(db_path)) as conn:
        clash = conn.execute(
            "SELECT id FROM memories WHERE project_id = ? AND text = ? AND id != ?",
            (project, note["text"], memory_id),
        ).fetchone()
        if clash:
            raise MemoryRefused(f"note {clash[0]} already says this for every project")
        conn.execute(
            """UPDATE memories SET state = 'active', project_id = ?, revision = revision + 1,
               updated = ? WHERE id = ?""",
            (project, _now(), memory_id),
        )
    return get(db_path, memory_id)


def forget(
    db_path: Path,
    memory_id: int | None = None,
    *,
    project_id: str | None = None,
    expired: bool = False,
) -> int:
    """Delete one note, one project's notes, or every expired note."""
    init_db(db_path)
    if memory_id is not None:
        where, value = "id = ?", memory_id
    elif project_id is not None:
        where, value = "project_id = ?", project_id  # type: ignore[assignment]
    elif expired:
        where, value = "expires IS NOT NULL AND expires <= ?", time.time()  # type: ignore[assignment]
    else:
        raise MemoryRefused("say which notes to delete")
    with closing(connect(db_path)) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        return conn.execute(f"DELETE FROM memories WHERE {where}", (value,)).rowcount


def relevant(
    db_path: Path, project_id: str, prompt: str, *, max_tokens: int, min_confidence: float
) -> list[dict[str, Any]]:
    """Approved, current notes that share words with the prompt, best first."""
    from .executor import estimate_prompt_tokens

    wanted = set(terms(prompt))
    scored = []
    for note in list_notes(db_path, project_id):
        usable = note["state"] == "active" and not note["expired"]
        if not usable or note["confidence"] < min_confidence:
            continue
        found = set(terms(note["text"]))
        shared = len(wanted & found)
        if shared:
            scored.append((shared / len(found) * note["confidence"], -note["id"], note))
    chosen, left = [], max_tokens
    for _, _, note in sorted(scored, key=lambda item: item[:2], reverse=True):
        size = estimate_prompt_tokens(note["text"])
        if size <= left:
            chosen.append(note)
            left -= size
    return chosen


def as_context(notes: list[dict[str, Any]]) -> str:
    return "\n".join(f"- {note['text']} (source: {note['source']})" for note in notes)
