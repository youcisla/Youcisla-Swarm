"""How often skills really fire, counted from Claude Code's own session files.

A skill that is installed but never loaded helps nobody, and the model decides
that alone. This counts it per model. Only the names of our skills, the names of
models and numbers leave the files: no prompt, path or other skill is shown.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

PREFIX = "youcisla-swarm:"
#: Sessions with fewer tool calls are too small to say anything about skills.
MIN_STEPS = 5
#: Both signs that a session had our skills contain this name.
NAME = b"youcisla-swarm"
#: Every tool call is stored in a row with this text.
CALL = b'"tool_use"'


def sessions_folder() -> Path:
    import os

    root = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(root) if root else Path.home() / ".claude") / "projects"


def _mentions_us(path: Path) -> bool:
    with path.open("rb") as lines:
        return any(NAME in line for line in lines)


def _records(path: Path) -> Iterator[dict[str, Any]]:
    """The rows that can change a count. Decoding the others takes minutes."""
    with path.open("rb") as lines:
        for line in lines:
            if NAME not in line and CALL not in line:
                continue
            try:
                row = json.loads(line.decode("utf-8", errors="replace"))
            except ValueError:
                continue  # An open session can end in half a line.
            if isinstance(row, dict):
                yield row


def _session(path: Path) -> dict[str, Any]:
    """Counts for one session. `offered` is False when our skills were not listed."""
    offered = False
    steps: dict[str, str] = {}
    loaded: dict[str, tuple[str, str]] = {}
    if not _mentions_us(path):
        return {"offered": False, "steps": steps, "loaded": loaded}
    for row in _records(path):
        attachment = row.get("attachment")
        if isinstance(attachment, dict):
            # The list of skills, or the text of our start hook.
            told = str(attachment.get("content") or "")
            offered = offered or PREFIX in told or "<youcisla-swarm>" in told
        message = row.get("message")
        if not isinstance(message, dict) or message.get("role") != "assistant":
            continue
        model = str(message.get("model") or "unknown")
        content = message.get("content")
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            # A message can be stored in several rows, so a call is counted by its id.
            call = str(block.get("id") or len(steps))
            steps[call] = model
            given = block.get("input")
            if block.get("name") == "Skill" and isinstance(given, dict):
                name = str(given.get("skill") or given.get("command") or "").lstrip("/")
                loaded[call] = (model, name.split(" ")[0])
    return {"offered": offered, "steps": steps, "loaded": loaded}


def usage(folder: Path, days: int = 30, now: float | None = None) -> dict[str, Any]:
    """Count skill use per model in the sessions of the last `days` days."""
    since = (time.time() if now is None else now) - days * 86400
    models: dict[str, Counter[str]] = {}
    skills: Counter[str] = Counter()
    small = without = unreadable = 0
    # Sessions lie one level down. Deeper files belong to the agents of a session.
    for path in sorted(folder.glob("*/*.jsonl")):
        try:
            if path.stat().st_mtime < since:
                continue
            seen = _session(path)
        except OSError:
            unreadable += 1
            continue
        if not seen["offered"]:
            without += 1
            continue
        if len(seen["steps"]) < MIN_STEPS:
            small += 1
            continue
        # A session can change model. It counts for the one that did most of it.
        model = Counter(seen["steps"].values()).most_common(1)[0][0]
        row = models.setdefault(model, Counter())
        ours = [name for _, name in seen["loaded"].values() if name.startswith(PREFIX)]
        row["sessions"] += 1
        row["steps"] += len(seen["steps"])
        row["with_a_skill"] += bool(ours)
        row["skills_loaded"] += len(ours)
        row["other_skills_loaded"] += len(seen["loaded"]) - len(ours)
        skills.update(name.removeprefix(PREFIX) for name in ours)
    names = ("sessions", "with_a_skill", "skills_loaded", "other_skills_loaded", "steps")
    return {
        "days": days,
        "models": {
            model: {name: row[name] for name in names}
            for model, row in sorted(models.items(), key=lambda m: (-m[1]["sessions"], m[0]))
        },
        "skills": dict(sorted(skills.items(), key=lambda s: (-s[1], s[0]))),
        "left_out": {"without_the_plugin": without, "too_small": small, "unreadable": unreadable},
    }
