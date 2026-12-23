"""Put an accepted skill text in place, keep the old one, and undo it.

Only SKILL.md is replaced, because that is the only text `compare` tested. The
replaced text is stored first, so every step can be undone.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .catalog import file_sha256, iter_skill_paths


class AdoptionError(ValueError):
    """The change was refused and nothing was written."""


def _skill_file(skills_dir: Path, skill_id: str) -> Path:
    path = next((p for p in iter_skill_paths(skills_dir) if p.parent.name == skill_id), None)
    if path is None:
        raise AdoptionError(f"no skill {skill_id!r} in {skills_dir}")
    if path.is_symlink() or path.parent.is_symlink():
        raise AdoptionError(f"{path} is a link, so change the file it points to instead")
    return path


def _write(path: Path, content: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(content)
    os.replace(temporary, path)


def _swap(target: Path, content: bytes, history: Path, record: dict[str, Any]) -> dict[str, Any]:
    """Store the current text, then replace it. A crash between leaves a spare copy."""
    before = file_sha256(target)
    now = datetime.now(timezone.utc)
    folder = history / record["skill"]
    folder.mkdir(parents=True, exist_ok=True)
    saved = folder / f"{now.strftime('%Y%m%dT%H%M%S%f')}-{before[:12]}.md"
    _write(saved, target.read_bytes())
    _write(target, content)
    entry = {"time": now.isoformat(), **record, "before": before, "after": file_sha256(target)}
    with (history / "log.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps(entry) + "\n")
    return {**entry, "saved": str(saved)}


def adopt(skill_id: str, verdict_path: Path, skills_dir: Path, history: Path) -> dict[str, Any]:
    """Install the candidate of an ACCEPT verdict, if both texts are still the tested ones."""
    try:
        verdict = json.loads(verdict_path.read_text(encoding="utf-8"))
        tested = verdict["skills"][skill_id]
        candidate_dir = Path(verdict["candidate_dir"])
    except (KeyError, TypeError, ValueError) as exc:
        raise AdoptionError(f"{verdict_path} has no candidate for {skill_id!r}") from exc
    if verdict.get("verdict") != "ACCEPT":
        raise AdoptionError(f"the verdict is {verdict.get('verdict')}, not ACCEPT")
    target = _skill_file(skills_dir, skill_id)
    source = _skill_file(candidate_dir, skill_id)
    if file_sha256(source) != tested["candidate"]:
        raise AdoptionError("the candidate changed after the test, so test it again")
    if file_sha256(target) != tested["current"]:
        raise AdoptionError("the current skill changed after the test, so test it again")
    record = {"skill": skill_id, "action": "adopt", "verdict": str(verdict_path)}
    return _swap(target, source.read_bytes(), history, record)


def versions(skill_id: str, history: Path) -> list[Path]:
    """Stored texts of a skill, newest first."""
    folder = history / skill_id
    return sorted(folder.glob("*.md"), reverse=True) if folder.is_dir() else []


def restore(
    skill_id: str, skills_dir: Path, history: Path, version: str | None = None
) -> dict[str, Any]:
    """Put back the last stored text, or the one whose hash starts with `version`."""
    target = _skill_file(skills_dir, skill_id)
    now = file_sha256(target)
    stored = [path for path in versions(skill_id, history) if file_sha256(path) != now]
    if version:
        stored = [path for path in stored if file_sha256(path).startswith(version)]
    if not stored:
        raise AdoptionError(f"no other stored text of {skill_id!r}")
    record = {"skill": skill_id, "action": "restore"}
    return _swap(target, stored[0].read_bytes(), history, record)


def log(history: Path) -> list[dict[str, Any]]:
    path = history / "log.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def verdicts(artifact_dir: Path) -> list[dict[str, Any]]:
    """Every stored verdict, oldest first. Unreadable files are named, not hidden."""
    found = []
    for path in sorted(artifact_dir.glob("*.verdict.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            found.append(
                {
                    "path": str(path),
                    "verdict": data["verdict"],
                    "skills": sorted(data.get("skills") or {}),
                    "candidate": Path(data["candidate_dir"]).name
                    if data.get("candidate_dir")
                    else "control",
                    "model": data.get("model"),
                    "reasons": data.get("reasons") or [],
                    "cost_usd": data.get("cost_usd"),
                }
            )
        except (AttributeError, KeyError, OSError, TypeError, ValueError):
            found.append({"path": str(path), "verdict": "UNREADABLE", "skills": [], "reasons": []})
    return found
