"""Propose notes from what already happened, on request and without a model.

Sources: recorded runs of this project, and session files the user names. Every
proposal says where it comes from. Nothing is stored here, and a stored proposal
is a candidate like any other note, so it is used only after approval.

The rules look for plain English wording and for exact repetition. They miss a
lot, and that is the intended direction: a wrong proposal costs a person time.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from .logging_db import init_db
from .logging_db.connections import connect
from .memory import MAX_CHARS, MemoryRefused, compare, missing_files
from .transcripts import Command, Session, safe

MIN_REPEATS = 3
RECENT_RUNS = 500
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

_RULE = re.compile(
    r"^(?:please )?(?:always|never|from now on|"
    r"in this (?:repo|repository|project|codebase)\b|"
    r"we (?:always|never|only|use|do not use|don'?t use)\b)",
    re.IGNORECASE,
)
_CORRECTION = re.compile(
    r"^(?:no|nope|wrong|that'?s wrong|that is wrong|not like that)\s*[,.:;!-]+\s*", re.IGNORECASE
)
_IMPERATIVE = re.compile(
    r"^(?:please )?(?:use|run|write|keep|put|prefer|avoid|do not|don'?t|stop|make sure)\b",
    re.IGNORECASE,
)


def _proposal(text: str, kind: str, source: str, evidence: str) -> dict[str, str]:
    return {"text": text, "kind": kind, "source": source, "evidence": evidence}


# ----- what the person said -----


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    parts = [re.sub(r"^\s*(?:[-*>]|\d+[.)])\s+", "", part).strip() for part in parts]
    return [p for p in parts if p and not p.endswith("?") and len(p.split()) <= 30]


def _tidy(text: str) -> str:
    text = re.sub(r"^please\s+", "", text.strip(), flags=re.IGNORECASE).rstrip(" .!")
    return text[:1].upper() + text[1:]


def rules_in(session: Session) -> list[tuple[str, str, str]]:
    """(text, reason, place) for each standing rule and correction the person wrote."""
    found = []
    for message in session.messages:
        place = f"{session.name} line {message.line}"
        sentences = _sentences(message.text)
        for number, sentence in enumerate(sentences):
            corrected = _CORRECTION.match(sentence)
            if message.is_reply and corrected:
                rest = sentence[corrected.end() :]
                # "No." can stand alone, with the right way in the next sentence.
                if _IMPERATIVE.match(rest) or _RULE.match(rest):
                    found.append((_tidy(rest), "your correction", place))
            elif _RULE.match(sentence) and len(sentence.split()) >= 3:
                found.append((_tidy(sentence), "your rule", place))
            elif (
                message.is_reply
                and number
                and _IMPERATIVE.match(sentence)
                and re.fullmatch(_CORRECTION, sentences[number - 1] + " ")
            ):
                found.append((_tidy(sentence), "your correction", place))
    return found


def _repeated(sessions: list[Session]) -> list[dict[str, str]]:
    """Requests the person had to make in more than one session."""
    groups: list[tuple[str, dict[str, str]]] = []
    for session in sessions:
        for message in session.messages:
            for sentence in _sentences(message.text):
                if not _IMPERATIVE.match(sentence) or len(sentence.split()) < 3:
                    continue
                text, place = _tidy(sentence), f"{session.name} line {message.line}"
                for known, places in groups:
                    if compare(known, text) == "same":
                        places.setdefault(session.name, place)
                        break
                else:
                    groups.append((text, {session.name: place}))
    return [
        _proposal(
            text,
            "preference",
            f"you asked for this in {len(places)} sessions",
            ", ".join(list(places.values())[:5]),
        )
        for text, places in groups
        if len(places) > 1
    ]


# ----- commands that needed another form -----


def _alternative(failed: Command, worked: Command) -> bool:
    """True when `worked` is the same command, started another way."""
    first, second = failed.text.split(), worked.text.split()
    if first == second or "\n" in failed.text + worked.text or max(len(first), len(second)) > 12:
        return False
    if not set(first[1:]) <= set(second):
        return False
    program, other = first[0], second[0]
    if program == other:
        return False
    similar = SequenceMatcher(None, program, other).ratio() >= 0.7
    return program in second or (similar and len(first) == len(second))


def _command_fixes(session: Session) -> list[dict[str, str]]:
    ever_ok = {command.text for command in session.commands if command.ok}
    found = []
    for index, failed in enumerate(session.commands):
        if failed.ok is not False or failed.text in ever_ok:
            continue
        for worked in session.commands[index + 1 : index + 6]:
            # An edit in between could be what fixed it.
            if worked.edits_before != failed.edits_before:
                break
            if worked.ok and _alternative(failed, worked):
                found.append(
                    _proposal(
                        f"Run `{worked.text}`, because `{failed.text}` fails here",
                        "procedure",
                        "a command that failed and its working form",
                        f"{session.name} lines {failed.line} and {worked.line}",
                    )
                )
                break
    return found


def from_sessions(sessions: list[Session]) -> list[dict[str, str]]:
    found = []
    for session in sessions:
        found += [
            _proposal(text, "preference", reason, place)
            for text, reason, place in rules_in(session)
        ]
        found += _command_fixes(session)
    return found + _repeated(sessions)


# ----- recorded runs -----


def _runs(db_path: Path, project_id: str) -> list[dict[str, Any]]:
    """Recent runs of the project, oldest first.

    The execution log has no project, so a run belongs to the project when the
    observation of the same skill and prompt does.
    """
    init_db(db_path)
    names = ("id", "skill", "prompt", "model", "success", "kind", "verdict", "feedback")
    with closing(connect(db_path)) as conn:
        ours = set(
            conn.execute(
                "SELECT DISTINCT skill_id, prompt_hash FROM observations WHERE project_id = ?",
                (project_id,),
            )
        )
        rows = conn.execute(
            """SELECT id, skill_id, prompt, model, success, failure_kind, judge_verdict, feedback
               FROM executions WHERE prompt != '' ORDER BY id DESC LIMIT ?""",
            (RECENT_RUNS,),
        ).fetchall()
    runs = [dict(zip(names, row, strict=True)) for row in reversed(rows)]
    return [
        run
        for run in runs
        if (run["skill"], hashlib.sha256(run["prompt"].encode("utf-8")).hexdigest()) in ours
    ]


def _judged(run: dict[str, Any]) -> bool | None:
    """Good, bad, or None when nobody looked. The person outranks the judge."""
    if run["feedback"] in (1, -1):
        return bool(run["feedback"] == 1)
    if not run["success"]:
        return False
    return {"pass": True, "reject": False}.get(run["verdict"])


def _ids(runs: list[dict[str, Any]]) -> str:
    shown = ", ".join(str(run["id"]) for run in runs[-10:])
    return f"runs {shown}" + (f" and {len(runs) - 10} more" if len(runs) > 10 else "")


def from_history(db_path: Path, project_id: str) -> list[dict[str, str]]:
    """Fixes, repeated failures and skill results in the recorded runs."""
    runs = _runs(db_path, project_id)
    found = []
    by_prompt: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_model: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_skill: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        by_prompt[run["prompt"]].append(run)
        by_model[run["model"] or "the default model"].append(run)
        if run["success"] and _judged(run) is not None:
            by_skill[run["skill"]].append(run)

    for prompt, tries in by_prompt.items():
        last = tries[-1]
        bad = [t for t in tries[:-1] if _judged(t) is False and t["skill"] != last["skill"]]
        if bad and _judged(last):
            short = " ".join(prompt.split())[:120]
            found.append(
                _proposal(
                    f'For "{short}", {last["skill"]} worked and {bad[-1]["skill"]} did not',
                    "fact",
                    "a failed run and a later good one",
                    _ids([bad[-1], last]),
                )
            )
    for model, tries in by_model.items():
        kinds: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for run in tries:
            if not run["success"] and run["kind"]:
                kinds[run["kind"]].append(run)
        for kind, failed in kinds.items():
            if len(failed) >= MIN_REPEATS and len(failed) * 2 >= len(tries):
                found.append(
                    _proposal(
                        f"Calls to {model} often fail with: {kind}",
                        "fact",
                        "repeated failures",
                        _ids(failed),
                    )
                )
    for skill, tries in by_skill.items():
        good = sum(bool(_judged(run)) for run in tries)
        if len(tries) < MIN_REPEATS or 0.25 < good / len(tries) < 0.8:
            continue
        result = "good" if good * 2 > len(tries) else "poor"
        found.append(
            _proposal(
                f"The skill {skill} usually gives {result} results in this project",
                "fact",
                "checked results of a skill",
                f"{good} of {len(tries)} good, {_ids(tries)}",
            )
        )
    return found


def fresh(proposals: list[dict[str, str]], notes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop what is known, refused before or unsafe; mark what contradicts a note."""
    kept: list[dict[str, Any]] = []
    for proposal in proposals:
        text = proposal["text"]
        if len(text) > MAX_CHARS or not all(safe(value) for value in proposal.values()):
            continue
        relations = [(compare(text, note["text"]), note) for note in notes]
        if any(relation == "same" for relation, _ in relations):
            continue
        if any(compare(text, other["text"]) == "same" for other in kept):
            continue
        clashes = [
            note["id"]
            for relation, note in relations
            if relation == "conflict" and note["state"] in ("candidate", "active")
        ]
        kept.append({**proposal, "conflicts_with": clashes})
    return kept


# ----- summary of recorded runs -----


def recorded_summary(db_path: Path, project_id: str, days: int) -> str:
    """What this project's log shows for the last days, as Markdown."""
    init_db(db_path)
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with closing(connect(db_path)) as conn:
        rows = conn.execute(
            """SELECT skill_id, COUNT(*), SUM(outcome = 'success'), SUM(cost_usd)
               FROM observations WHERE project_id = ? AND timestamp >= ?
               GROUP BY skill_id ORDER BY COUNT(*) DESC, skill_id""",
            (project_id, since),
        ).fetchall()
        flows = conn.execute(
            """SELECT id, name, state FROM workflow_runs
               WHERE project_id = ? AND created >= ? ORDER BY created""",
            (project_id, since),
        ).fetchall()
    lines = [f"# Recorded work, last {days} day(s)", ""]
    if not rows and not flows:
        return "\n".join([*lines, "Nothing was recorded for this project."])
    total, answered = sum(row[1] for row in rows), sum(row[2] for row in rows)
    cost = sum(row[3] for row in rows)
    lines.append(f"{total} runs, {answered} answered, ${cost:.4f} known cost.")
    if rows:
        lines += ["", "## Skills", ""]
        lines += [f"- {skill}: {ok} of {count} answered" for skill, count, ok, _ in rows]
    if flows:
        lines += ["", "## Workflows", ""]
        lines += [f"- {name} ({run_id}): {state}" for run_id, name, state in flows]
    lines += ["", "Answered means that a reply came back, not that it was right."]
    return "\n".join(lines)


# ----- skill drafts -----


def draft_skill(notes: list[dict[str, Any]], name: str, when: str, folder: Path) -> Path:
    """Write approved notes as an unfinished skill. It is never installed.

    The open TODO lines are there on purpose: notes hold no example and no
    checks, so the skill lint fails until a person adds them.
    """
    if not _NAME.fullmatch(name) or len(name) > 64:
        raise MemoryRefused("a skill name has lowercase letters, digits and single hyphens")
    when = " ".join(when.split()).rstrip(".")
    if not when or not safe(when):
        raise MemoryRefused("say when the skill applies")
    unusable = [n["id"] for n in notes if n["state"] != "active" or n["expired"]]
    if unusable:
        raise MemoryRefused(f"not approved or expired: note {', '.join(map(str, unusable))}")
    if not notes:
        raise MemoryRefused("no approved notes to write from")
    avoid = [n for n in notes if re.match(r"(?:never|avoid|do not|don'?t)\b", n["text"], re.I)]
    steps = [n for n in notes if n["kind"] != "fact" and n not in avoid]
    facts = [n for n in notes if n["kind"] == "fact" and n not in avoid]
    quoted = f"Use when {when}.".replace("'", "''")
    lines = [
        *("---", f"name: {name}", f"description: '{quoted}'", "version: 0.1.0"),
        *("source: local", "status: draft", "---", "", f"# {name.replace('-', ' ').title()}", ""),
        "TODO: one sentence on what this skill is for.",
        *("", "## Procedure", ""),
        *(f"{number}. {note['text']}" for number, note in enumerate(steps, 1)),
        f"{len(steps) + 1}. TODO: add the missing steps, in order.",
    ]
    if facts:
        lines += ["", "## Good to know", "", *(f"- {note['text']}" for note in facts)]
    lines += ["", "## Anti-patterns", "", *(f"- {note['text']}" for note in avoid)]
    lines += ["", "TODO: list at least two mistakes to avoid."] if len(avoid) < 2 else []
    lines += ["", "TODO: add one real example.", "", "## Verification Checklist", ""]
    lines += ["TODO: list what to check before the work is done.", "", "<!-- Written from notes:"]
    # A source is free text, so it must not be able to close the comment.
    lines += [f"{n['id']}: {n['source'].replace('--', '- -')}" for n in notes] + ["-->", ""]
    path = folder / name / "SKILL.md"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(lines))
    except FileExistsError as exc:
        raise MemoryRefused(f"{path} already exists") from exc
    return path


def check(notes: list[dict[str, Any]], root: Path) -> list[str]:
    """Problems in the notes that someone should look at."""
    found = []
    live = [n for n in notes if n["state"] in ("candidate", "active") and not n["expired"]]
    for index, note in enumerate(live):
        gone = missing_files(note, root)
        if gone:
            found.append(f"note {note['id']} names {', '.join(gone)}, which is not in this folder")
        for other in live[index + 1 :]:
            relation = compare(note["text"], other["text"])
            if relation == "same":
                found.append(f"notes {note['id']} and {other['id']} say nearly the same")
            elif relation:
                found.append(f"notes {note['id']} and {other['id']} may contradict each other")
    expired = [str(n["id"]) for n in notes if n["expired"]]
    if expired:
        found.append(f"expired: note {', '.join(expired)}")
    return found
