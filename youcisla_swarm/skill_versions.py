"""Earlier texts of the installed skills, so that an update can be undone.

`youcisla-swarm index` keeps a copy of every skill whose files changed since the
last copy. The copies live beside the index and are never routed or loaded.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from .models import SkillIndex

#: A skill is text. A folder larger than this is not copied.
MAX_BYTES = 2_000_000
_IGNORED = shutil.ignore_patterns("__pycache__", "*.pyc")


class VersionError(ValueError):
    """The skill cannot be copied or restored."""


def store_for(index_path: Path) -> Path:
    return index_path.parent / "skill-versions"


def _files(folder: Path) -> list[Path]:
    """Every file that belongs to the skill. Refuses what a copy could not hold."""
    found = []
    size = 0
    for path in sorted(folder.rglob("*")):
        if "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        if path.is_symlink():
            raise VersionError(f"{path} is a link")
        if path.is_file():
            found.append(path)
            size += path.stat().st_size
    if size > MAX_BYTES:
        raise VersionError(f"{folder} is larger than {MAX_BYTES} bytes")
    return found


def digest(folder: Path) -> str:
    """One short hash over the names and contents of the skill's files."""
    total = hashlib.sha256()
    for path in _files(folder):
        name = path.relative_to(folder).as_posix().encode()
        content = path.read_bytes()
        total.update(b"%d:%s%d:" % (len(name), name, len(content)) + content)
    return total.hexdigest()[:16]


def _copy(source: Path, target: Path) -> None:
    """Copy a folder so that `target` is either complete or absent."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".copy-", dir=target.parent))
    try:
        shutil.copytree(source, temporary / "skill", ignore=_IGNORED)
        os.replace(temporary / "skill", target)
    except OSError:
        if not target.is_dir():  # another process may have stored the same text first
            raise
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


def _stored(store: Path, skill_id: str) -> list[Path]:
    """Stored copies, newest first."""
    folder = store / skill_id
    if not folder.is_dir():
        return []
    copies = [path for path in folder.iterdir() if not path.name.startswith(".")]
    return sorted(copies, key=lambda path: (path.stat().st_mtime_ns, path.name), reverse=True)


def save(store: Path, skill_id: str, folder: Path, keep: int) -> str:
    """Store the current text if it is new, and return its version."""
    version = digest(folder)
    target = store / skill_id / version
    if not target.is_dir():
        _copy(folder, target)
    os.utime(target)
    for old in _stored(store, skill_id)[max(1, keep) :]:
        shutil.rmtree(old, ignore_errors=True)
    return version


def save_all(index: SkillIndex, store: Path, keep: int) -> list[str]:
    """Store every installed skill. Returns what could not be stored, and why."""
    problems = []
    for skill in index.skills:
        if skill.is_fallback or keep < 1:
            continue
        try:
            save(store, skill.id, Path(index.skill_paths[skill.id]).parent, keep)
        except (OSError, VersionError) as exc:
            problems.append(f"{skill.id}: no copy kept ({exc})")
    return problems


def history(store: Path, skill_id: str, folder: Path) -> list[dict[str, Any]]:
    from .catalog import parse_frontmatter

    current = digest(folder)
    rows = []
    for path in _stored(store, skill_id):
        front = parse_frontmatter((path / "SKILL.md").read_text(encoding="utf-8")) or {}
        rows.append(
            {
                "version": path.name,
                "declared": str(front.get("version", "")),
                "saved_at": path.stat().st_mtime,
                "current": path.name == current,
            }
        )
    return rows


def restore(
    store: Path, skill_id: str, folder: Path, skills_dir: Path, version: str | None, keep: int
) -> str:
    """Put a stored text back. The text it replaces is stored first."""
    root = skills_dir.resolve()
    if folder.is_symlink() or not folder.resolve().is_relative_to(root):
        raise VersionError(f"{folder} is a link, so change the folder it points to")
    before = digest(folder)
    others = [path for path in _stored(store, skill_id) if path.name != before]
    if version:
        others = [path for path in others if path.name.startswith(version)]
    if not others or (version and len(others) > 1):
        wanted = f"version {version!r}" if version else "an earlier version"
        raise VersionError(f"no single match for {wanted} of {skill_id}")
    chosen = others[0]
    if digest(chosen) != chosen.name:
        raise VersionError(f"the stored copy {chosen.name} was changed or is damaged")
    # One more than usual, so that storing the current text cannot push out the chosen one.
    save(store, skill_id, folder, keep + 1)
    old = folder.with_name(f".{skill_id}.old")
    if old.exists():
        raise VersionError(f"{old} is left from an interrupted restore. Check it, then remove it")
    os.replace(folder, old)
    try:
        _copy(chosen, folder)
    except OSError:
        os.replace(old, folder)
        raise
    shutil.rmtree(old)
    os.utime(chosen)
    return chosen.name
