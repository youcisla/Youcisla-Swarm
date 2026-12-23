"""Opt-in project memory: short facts with a source, a confidence and an expiry.

Nothing is captured automatically and no model is called. A new note is a
candidate. It is used only after someone approves it, and only while its
confidence stays above the configured minimum. Confidence is a heuristic that
moves with reported outcomes. It is not a probability and never grants
permission for anything.

Every change keeps the note as it was before, so the last change can be undone.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
from collections.abc import Iterable, Iterator
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .lexical import terms
from .logging_db import init_db
from .logging_db.connections import connect

KINDS = ("fact", "preference", "procedure")
STATES = ("candidate", "active", "rejected", "replaced")
OUTCOMES = ("success", "failure", "correction")
#: Who or what showed an outcome, and how far it moves the confidence.
BASES = {"check": 1.0, "person": 1.0, "judge": 0.5, "self": 0.25}
GLOBAL = "*"
MAX_CHARS = 1000
START_CONFIDENCE = 0.5
EXPORT_FORMAT = "youcisla-swarm-notes"
MAX_IMPORT = 5000
_COLUMNS = (
    "id, project_id, kind, text, source, evidence, confidence, state, revision, expires, created"
)
_RESTORED = (
    *("project_id", "kind", "text", "source", "evidence"),
    *("confidence", "state", "revision", "expires"),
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


def _read(conn: sqlite3.Connection, memory_id: int) -> dict[str, Any]:
    row = conn.execute(f"SELECT {_COLUMNS} FROM memories WHERE id = ?", (memory_id,)).fetchone()
    if row is None:
        raise MemoryRefused(f"no note with id {memory_id}")
    return _row(row)


@contextmanager
def _transaction(db_path: Path) -> Iterator[sqlite3.Connection]:
    init_db(db_path)
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.execute("COMMIT")
        except BaseException as exc:
            conn.execute("ROLLBACK")
            if isinstance(exc, sqlite3.IntegrityError):
                raise MemoryRefused("another note already says exactly this") from exc
            raise


def _keep_old(conn: sqlite3.Connection, action: str, notes: Iterable[dict], detail: str) -> str:
    """Store the notes as they are now, under one new change id."""
    change = uuid.uuid4().hex
    for note in notes:
        snapshot = json.dumps({name: note[name] for name in _RESTORED}, ensure_ascii=False)
        conn.execute(
            """INSERT INTO memory_revisions (memory_id, change_id, action, detail, snapshot, created)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (note["id"], change, action, detail, snapshot, _now()),
        )
    return change


def _write(conn: sqlite3.Connection, note: dict[str, Any], **values: Any) -> None:
    values = {"revision": note["revision"] + 1, **values, "updated": _now()}
    names = ", ".join(f"{name} = ?" for name in values)
    conn.execute(f"UPDATE memories SET {names} WHERE id = ?", (*values.values(), note["id"]))


def _checked(text: str, *others: str) -> str:
    """The text on one line. Secrets and instruction-like text are refused."""
    from .policy import scan_text, worst

    text = " ".join(text.split())
    if not text or len(text) > MAX_CHARS:
        raise MemoryRefused(f"a note must have 1 to {MAX_CHARS} characters")
    # Outbound rules find secrets, inbound rules find injected instructions.
    for value in (text, *others):
        found = worst([*scan_text(value, "outbound"), *scan_text(value, "inbound")])
        if found is not None and found.decision != "allow":
            raise MemoryRefused(f"refused by the {found.rule_id} rule")
    return text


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
    """Store a candidate note. A note that already exists is returned unchanged."""
    text = _checked(text, source, evidence)
    if kind not in KINDS:
        raise MemoryRefused(f"kind must be one of {', '.join(KINDS)}")
    if not source.strip():
        raise MemoryRefused("a note needs a source")
    now = _now()
    expires = time.time() + ttl_days * 86400 if ttl_days else None
    with _transaction(db_path) as conn:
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
    """One note with its outcomes and what it said before each change."""
    init_db(db_path)
    with closing(connect(db_path)) as conn:
        note = _read(conn, memory_id)
        events = conn.execute(
            "SELECT event_key, outcome, basis, before, after, reason, created FROM memory_events "
            "WHERE memory_id = ? ORDER BY id",
            (memory_id,),
        ).fetchall()
        changes = conn.execute(
            "SELECT action, detail, snapshot, created FROM memory_revisions "
            "WHERE memory_id = ? ORDER BY id",
            (memory_id,),
        ).fetchall()
    names = ("event", "outcome", "basis", "before", "after", "reason", "created")
    return {
        **note,
        "history": [dict(zip(names, event, strict=True)) for event in events],
        "changes": [
            {"action": action, "detail": detail, "created": created, "before": json.loads(before)}
            for action, detail, before, created in changes
        ],
    }


def list_notes(db_path: Path, project_id: str | None) -> list[dict[str, Any]]:
    """Notes of one project plus global ones; every project when None."""
    init_db(db_path)
    where, params = ("WHERE project_id IN (?, ?)", (project_id, GLOBAL)) if project_id else ("", ())
    with closing(connect(db_path)) as conn:
        rows = conn.execute(
            f"SELECT {_COLUMNS} FROM memories {where} ORDER BY id", params
        ).fetchall()
    return [_row(row) for row in rows]


# ----- comparing notes -----

_NEGATIVE = frozenset({"not", "never", "no", "dont", "cannot", "cant", "avoid", "without", "stop"})


def _content(text: str) -> tuple[list[str], bool]:
    """The words that carry meaning, in order, and whether the text says no."""
    words = re.findall(
        r"[^\W_]+(?:[._/-][^\W_]+)*", text.lower().replace("'", "").replace("\u2019", "")
    )
    found: list[str] = []
    for word in words:
        if word in _NEGATIVE:
            continue
        # Versions, paths and words with accents are compared as they are.
        found += terms(word) if word.isascii() and word.isalpha() else [word]
    return found, any(word in _NEGATIVE for word in words)


def compare(one: str, other: str) -> str | None:
    """`same`, `conflict` or None, from the words alone.

    A hint for a person, not a judgement: it finds a rule and its opposite, and
    two notes that differ in one value. It misses conflicts in other words.
    """
    (first, first_no), (second, second_no) = _content(one), _content(other)
    a, b = set(first), set(second)
    shared = a & b
    if not shared:
        return None
    overlap = len(shared) / max(len(a), len(b))
    if first_no != second_no:
        return "conflict" if overlap >= 0.6 else None
    if a == b:
        # "pnpm, not npm" and "npm, not pnpm" have the same words.
        return "conflict" if first_no and first != second else "same"
    if a < b or b < a:
        return "same" if overlap >= 0.75 else None
    one_value = max(len(a - b), len(b - a)) <= 2
    return "conflict" if one_value and len(shared) >= 2 and overlap >= 0.5 else None


def related(
    db_path: Path,
    project_id: str,
    text: str,
    *,
    states: tuple[str, ...] = ("candidate", "active"),
    skip: tuple[int, ...] = (),
) -> list[tuple[str, dict[str, Any]]]:
    """Notes that seem to say the same as `text`, or something else about it."""
    found = []
    for note in list_notes(db_path, project_id):
        if note["state"] in states and not note["expired"] and note["id"] not in skip:
            relation = compare(text, note["text"])
            if relation:
                found.append((relation, note))
    return found


# ----- changing notes -----


def updated_confidence(current: float, outcome: str, strength: float = 1.0) -> float:
    """Success closes a fifth of the gap to 1; failure removes two fifths."""
    if outcome == "success":
        return round(current + (1 - current) * 0.2 * strength, 4)
    if outcome == "failure":
        return round(current * (1 - 0.4 * strength), 4)
    return 0.0


def record_outcome(
    db_path: Path,
    memory_id: int,
    outcome: str,
    *,
    event_key: str,
    reason: str = "",
    basis: str = "person",
) -> dict[str, Any]:
    """Move confidence once per event. A correction rejects the note.

    `basis` says who or what saw it. A model's opinion counts less than a check
    that ran or a person, and cannot retire a note.
    """
    if outcome not in OUTCOMES:
        raise MemoryRefused(f"outcome must be one of {', '.join(OUTCOMES)}")
    if basis not in BASES:
        raise MemoryRefused(f"basis must be one of {', '.join(BASES)}")
    if outcome == "correction" and BASES[basis] < 1:
        raise MemoryRefused("only a person or a check can correct a note")
    if not event_key:
        raise MemoryRefused("an outcome needs an event key, such as an execution id")
    with _transaction(db_path) as conn:
        note = _read(conn, memory_id)
        known = conn.execute(
            "SELECT 1 FROM memory_events WHERE memory_id = ? AND event_key = ?",
            (memory_id, event_key),
        ).fetchone()
        if not known:
            change = _keep_old(conn, outcome, [note], event_key)
            after = updated_confidence(note["confidence"], outcome, BASES[basis])
            conn.execute(
                """INSERT INTO memory_events
                   (memory_id, event_key, outcome, before, after, reason, created, change_id, basis)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    *(memory_id, event_key, outcome, note["confidence"], after),
                    *(reason, _now(), change, basis),
                ),
            )
            state = "rejected" if outcome == "correction" else note["state"]
            _write(conn, note, confidence=after, state=state)
    return get(db_path, memory_id)


def approve(
    db_path: Path,
    memory_id: int,
    *,
    for_all_projects: bool = False,
    replaces: int | None = None,
    keep_both: bool = False,
) -> dict[str, Any]:
    """Allow a note to be used. Someone who read it has to ask for this.

    A note that seems to contradict one in use is refused, unless the caller
    says that it replaces that note or that both are right.
    """
    note = get(db_path, memory_id)
    if note["state"] == "rejected":
        raise MemoryRefused("a corrected note cannot be approved; add the right one instead")
    if note["state"] == "replaced":
        raise MemoryRefused("this note was replaced by another one; undo that first")
    if replaces == memory_id:
        raise MemoryRefused("a note cannot replace itself")
    if not keep_both:
        for relation, other in related(
            db_path, note["project_id"], note["text"], states=("active",), skip=(memory_id,)
        ):
            if relation == "conflict" and other["id"] != replaces:
                raise MemoryRefused(
                    f"note {other['id']} may say the opposite: {other['text']!r}. "
                    "Replace that note, or keep both"
                )
    project = GLOBAL if for_all_projects else note["project_id"]
    with _transaction(db_path) as conn:
        note = _read(conn, memory_id)
        clash = conn.execute(
            "SELECT id FROM memories WHERE project_id = ? AND text = ? AND id != ?",
            (project, note["text"], memory_id),
        ).fetchone()
        if clash:
            raise MemoryRefused(f"note {clash[0]} already says this for every project")
        old = [_read(conn, replaces)] if replaces is not None else []
        if old and old[0]["project_id"] not in (note["project_id"], GLOBAL):
            raise MemoryRefused(f"note {replaces} belongs to another project")
        detail = f"replaces note {replaces}" if old else ""
        _keep_old(conn, "approve", [note, *old], detail)
        _write(conn, note, state="active", project_id=project)
        for other in old:
            _write(conn, other, state="replaced")
    return get(db_path, memory_id)


def reject(db_path: Path, memory_id: int) -> dict[str, Any]:
    """Refuse a note for good, so that it is not proposed again."""
    with _transaction(db_path) as conn:
        note = _read(conn, memory_id)
        _keep_old(conn, "reject", [note], "")
        _write(conn, note, state="rejected")
    return get(db_path, memory_id)


def edit(db_path: Path, memory_id: int, text: str) -> dict[str, Any]:
    """Change what a note says. The new text needs approval and earns its own confidence."""
    with _transaction(db_path) as conn:
        note = _read(conn, memory_id)
        text = _checked(text)
        if text != note["text"]:
            _keep_old(conn, "edit", [note], "")
            _write(conn, note, text=text, state="candidate", confidence=START_CONFIDENCE)
    return get(db_path, memory_id)


def _joined(one: str, other: str) -> str:
    return "; ".join(dict.fromkeys(part for part in (one, other) if part))


def merge(db_path: Path, keep_id: int, other_id: int, *, text: str | None = None) -> dict[str, Any]:
    """Join two notes of one project. Each event still counts once."""
    if keep_id == other_id:
        raise MemoryRefused("give two different notes")
    with _transaction(db_path) as conn:
        kept, other = _read(conn, keep_id), _read(conn, other_id)
        if kept["project_id"] != other["project_id"]:
            raise MemoryRefused("the notes belong to different projects")
        for note in (kept, other):
            if note["state"] not in ("candidate", "active"):
                raise MemoryRefused(f"note {note['id']} is {note['state']}")
        text = _checked(text) if text else kept["text"]
        change = _keep_old(conn, "merge", [kept, other], f"note {other_id} into note {keep_id}")
        conn.execute(
            """INSERT OR IGNORE INTO memory_events
               (memory_id, event_key, outcome, before, after, reason, created, change_id, basis)
               SELECT ?, event_key, outcome, before, after, reason, created, ?, basis
               FROM memory_events WHERE memory_id = ?""",
            (keep_id, change, other_id),
        )
        confidence, state = START_CONFIDENCE, "candidate"
        if text == kept["text"]:
            state = kept["state"]
            for outcome, basis in conn.execute(
                "SELECT outcome, basis FROM memory_events WHERE memory_id = ? ORDER BY created, id",
                (keep_id,),
            ):
                confidence = updated_confidence(confidence, outcome, BASES[basis])
        _write(conn, other, state="replaced")
        _write(
            conn,
            kept,
            text=text,
            state=state,
            confidence=confidence,
            source=_joined(kept["source"], other["source"]),
            evidence=_joined(kept["evidence"], other["evidence"]),
        )
    return get(db_path, keep_id)


def undo(db_path: Path, memory_id: int) -> tuple[str, dict[str, Any]]:
    """Take back the last change of a note, and of the notes changed with it."""
    with _transaction(db_path) as conn:
        _read(conn, memory_id)
        last = "SELECT change_id, action FROM memory_revisions WHERE memory_id = ? ORDER BY id DESC"
        row = conn.execute(last, (memory_id,)).fetchone()
        if row is None:
            raise MemoryRefused(f"note {memory_id} has no change to undo")
        change, action = row
        together = conn.execute(
            "SELECT memory_id, snapshot FROM memory_revisions WHERE change_id = ?", (change,)
        ).fetchall()
        for other_id, _ in together:
            if conn.execute(last, (other_id,)).fetchone()[0] != change:
                raise MemoryRefused(f"note {other_id} was changed later; undo that first")
        for other_id, snapshot in together:
            _write(conn, {"id": other_id, "revision": 0}, **json.loads(snapshot))
        conn.execute("DELETE FROM memory_events WHERE change_id = ?", (change,))
        conn.execute("DELETE FROM memory_revisions WHERE change_id = ?", (change,))
    return action, get(db_path, memory_id)


def forget(
    db_path: Path,
    memory_id: int | None = None,
    *,
    project_id: str | None = None,
    expired: bool = False,
) -> int:
    """Delete one note, one project's notes, or every expired note, with their history."""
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


# ----- export and import -----


def export_notes(db_path: Path, project_id: str | None) -> dict[str, Any]:
    """Every note as plain data. Outcomes and old texts stay here."""
    fields = ("kind", "text", "source", "evidence", "state", "confidence", "expires", "created")
    notes = [
        {**{name: note[name] for name in fields}, "shared": note["project_id"] == GLOBAL}
        for note in list_notes(db_path, project_id)
    ]
    return {"format": EXPORT_FORMAT, "version": 1, "notes": notes}


def import_notes(
    db_path: Path, project_id: str, data: Any, *, ttl_days: int = 0
) -> dict[str, list[str]]:
    """Add exported notes to one project as candidates.

    Someone else may have written the file, so approval and confidence do not
    come with it, and every note passes the same checks as a new one.
    """
    if not isinstance(data, dict) or data.get("format") != EXPORT_FORMAT:
        raise MemoryRefused("this is not a file made by `memory export`")
    if data.get("version") != 1:
        raise MemoryRefused("this file comes from a newer version")
    rows = data.get("notes")
    if not isinstance(rows, list) or len(rows) > MAX_IMPORT:
        raise MemoryRefused(f"the file must have a list of at most {MAX_IMPORT} notes")
    known = {note["text"] for note in list_notes(db_path, project_id)}
    result: dict[str, list[str]] = {"added": [], "skipped": [], "refused": []}
    for number, row in enumerate(rows, 1):
        fields = ("text", "kind", "source", "evidence")
        if not isinstance(row, dict) or not all(isinstance(row.get(f), str) for f in fields):
            result["refused"].append(f"note {number}: a field is missing")
            continue
        text, expires = " ".join(row["text"].split()), row.get("expires")
        gone = isinstance(expires, (int, float)) and expires <= time.time()
        if text in known or gone or row.get("state") not in ("candidate", "active"):
            result["skipped"].append(text)
            continue
        source = row["source"].removesuffix(" (imported)") + " (imported)"
        try:
            add(
                db_path,
                project_id,
                text,
                kind=row["kind"],
                source=source,
                evidence=row["evidence"],
                ttl_days=ttl_days,
            )
        except MemoryRefused as exc:
            result["refused"].append(f"note {number}: {exc}")
            continue
        known.add(text)
        result["added"].append(text)
    return result


# ----- using notes -----

# A path inside the project: at least one folder, and a file ending. The first
# part has no dot in the middle, so web addresses are left alone.
_PATH = re.compile(r"(?<![\w./:~@\\-])(?:\./)?(\.?[\w-]+/(?:[\w.-]+/)*[\w.-]*\.[A-Za-z]\w{0,7})\b")


def missing_files(note: dict[str, Any], root: Path) -> list[str]:
    """Files a project note names that are no longer in the project."""
    if note["project_id"] == GLOBAL:
        return []
    named = dict.fromkeys(_PATH.findall(f"{note['text']}\n{note['evidence']}"))
    return [name for name in named if ".." not in name and not (root / name).exists()]


def relevant(
    db_path: Path,
    project_id: str,
    prompt: str,
    *,
    max_tokens: int,
    min_confidence: float,
    root: Path | None = None,
) -> list[dict[str, Any]]:
    """Approved, current notes that share words with the prompt, best first.

    The limit covers the lines that `as_context` writes with the same `root`.
    """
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
    chosen: list[dict[str, Any]] = []
    written = ""
    for _, _, note in sorted(scored, key=lambda item: item[:2], reverse=True):
        longer = written + as_context([note], root) + "\n"
        fits = estimate_prompt_tokens(longer) <= max_tokens
        if fits and not any(compare(note["text"], c["text"]) == "same" for c in chosen):
            chosen.append(note)
            written = longer
    return chosen


def as_context(notes: list[dict[str, Any]], root: Path | None = None) -> str:
    """One line per note. With `root`, say which notes name files that are gone."""
    lines = []
    for note in notes:
        gone = missing_files(note, root) if root else []
        warning = f"; may be out of date, {', '.join(gone)} is gone" if gone else ""
        lines.append(f"- {note['text']} (source: {note['source']}{warning})")
    return "\n".join(lines)
