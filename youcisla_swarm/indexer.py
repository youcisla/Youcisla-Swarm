"""Indexer: scan a skills tree, build the runtime `SkillIndex`.

Frontmatter parsing, trigger derivation, and record normalization live in
`youcisla_swarm.catalog`; this module keeps the runtime index behavior:
discovery order, duplicate handling, the virtual fallback skill, and the
mtime-based cache.
"""

from __future__ import annotations

import json
import os
import random
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .catalog import (
    FRONTMATTER_RE,
    ID_RE,
    build_manifest,
    derive_triggers,
    estimate_cost_from_desc,
    estimate_time_from_name,
    file_sha256,
    iter_skill_paths,
    parse_frontmatter,
    split_document,
    summarize_description,
)
from .lexical import body_terms
from .models import INDEX_VERSION, SkillIndex, SkillManifest

__all__ = [
    "FRONTMATTER_RE",
    "GENERIC_REASONING_ID",
    "GENERIC_REASONING_MANIFEST",
    "GENERIC_REASONING_SYSTEM_PROMPT",
    "ID_RE",
    "build_index",
    "build_manifest_from_frontmatter",
    "derive_triggers",
    "estimate_cost_from_desc",
    "estimate_time_from_name",
    "get_index_cached",
    "invalidate_cache",
    "parse_frontmatter",
    "read_index",
    "summarize_description",
    "write_index",
]

# Virtual fallback skill — injected by the indexer, not loaded from disk.
GENERIC_REASONING_ID = "generic-reasoning"
GENERIC_REASONING_SYSTEM_PROMPT = (
    "You are a helpful assistant. The user's prompt didn't match any specific "
    "skill. Respond thoughtfully and thoroughly."
)
GENERIC_REASONING_MANIFEST: dict[str, Any] = {
    "id": GENERIC_REASONING_ID,
    "name": "Generic Reasoning",
    "description": "Fallback skill for prompts that match no specific skill.",
    "trigger_patterns": [],
    "estimated_token_cost": {"input": 500, "output": 1500},
    "estimated_time_seconds": 5,
    "version": "0.1.0",
    "license": "MIT",
    "category": "core",
    "location": "__virtual__:generic-reasoning",
    "tags": ["fallback", "builtin"],
    "is_fallback": True,
}


def build_manifest_from_frontmatter(fm: dict, location: Path) -> dict:
    """Backward-compatible wrapper around `catalog.build_manifest`."""
    return build_manifest(fm, location)


def _record_stat(skill_stats: dict[str, list[int]], path: Path) -> None:
    try:
        stat = path.stat()
    except OSError:
        skill_stats[str(path)] = [-1, -1, -1]
        return
    skill_stats[str(path)] = [int(stat.st_size), int(stat.st_mtime_ns), int(stat.st_ctime_ns)]


def build_index(skills_dir: Path, *, strict: bool = False) -> SkillIndex:
    """Walk `skills_dir` for SKILL.md files and return a SkillIndex.

    Duplicate IDs are never silently overwritten: lenient builds keep the
    first entry and record a warning; strict builds raise. Malformed skills
    are reported instead of disappearing without a trace. Every discovered
    SKILL.md is recorded in `skill_stats` (including malformed ones) so the
    cache can detect additions and deletions, not only edits.
    """
    skills: list[SkillManifest] = []
    skill_paths: dict[str, str] = {}
    skill_stats: dict[str, list[int]] = {}
    warnings: list[str] = []

    for path in iter_skill_paths(skills_dir):
        _record_stat(skill_stats, path)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            warnings.append(f"{path}: unreadable ({exc})")
            if strict:
                raise ValueError(warnings[-1]) from exc
            continue
        fm = parse_frontmatter(text)
        if not fm:
            warnings.append(f"{path}: no frontmatter")
            if strict:
                raise ValueError(warnings[-1])
            continue
        try:
            _, body = split_document(text)
            manifest = SkillManifest(**build_manifest(fm, path), body_terms=body_terms(body))
        except Exception as exc:
            warnings.append(f"{path}: invalid metadata ({exc})")
            if strict:
                raise ValueError(warnings[-1]) from exc
            continue
        if manifest.id in skill_paths:
            message = f"duplicate skill id {manifest.id!r}: {skill_paths[manifest.id]} and {path}"
            if strict:
                raise ValueError(message)
            warnings.append(message)
            continue
        skills.append(manifest)
        skill_paths[manifest.id] = str(path)

    fallback = SkillManifest(**GENERIC_REASONING_MANIFEST)
    skill_paths[fallback.id] = "__virtual__:" + GENERIC_REASONING_ID
    skills.append(fallback)

    try:
        root_mtime = int(skills_dir.stat().st_mtime_ns)
    except OSError:
        root_mtime = 0

    return SkillIndex(
        generated_at=datetime.now(timezone.utc),
        skills=skills,
        skill_paths=skill_paths,
        skill_stats=skill_stats,
        root=str(skills_dir),
        root_mtime_ns=root_mtime,
        warnings=warnings,
    )


def write_index(index: SkillIndex, out_path: Path) -> Path:
    """Write the index atomically as UTF-8 JSON. Several processes may do so at once."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(index.model_dump(mode="json"), indent=2)
    # A name of its own, so that two writers never share a half-written file.
    tmp = out_path.with_name(f"{out_path.name}.{os.getpid()}-{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        _replace(tmp, out_path)
    finally:
        tmp.unlink(missing_ok=True)
    return out_path


def _replace(source: Path, target: Path) -> None:
    """`os.replace`, retried on Windows while another program has the target open.

    Many short, uneven pauses find a free moment that a few long ones miss.
    """
    deadline = time.monotonic() + 10
    while True:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if os.name != "nt" or time.monotonic() > deadline:
                raise
            time.sleep(random.uniform(0.002, 0.03))


def read_index(path: Path) -> SkillIndex | None:
    """Read the index from JSON. None if missing or invalid."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return SkillIndex(**data)
    except Exception:
        return None


# ----- Module-level cache (TTL) -----

_CACHE: dict[str, tuple] = {}


def _current_skill_paths(root: Path) -> set[str]:
    try:
        return {str(path) for path in iter_skill_paths(root)}
    except OSError:
        return set()


def _stats_match(idx: SkillIndex) -> bool:
    """True when the cached index still describes the current skill tree.

    A new or removed SKILL.md anywhere under the root (including grouped
    nested layouts) invalidates the cache, as does an edited file. Older
    indexes without stats are always treated as stale.

    npm gives every packaged file the same modification time, so an update can
    keep both size and time. A new change time alone only means that the file
    has to be read: moving or restoring a folder changes it too. Windows reports
    the creation time instead, which an edit keeps, so files are always read there.
    """
    if not idx.skill_stats or not idx.root:
        return False
    root = Path(idx.root)
    try:
        if int(root.stat().st_mtime_ns) != int(idx.root_mtime_ns):
            return False
    except OSError:
        return False
    discovered = _current_skill_paths(root)
    if discovered != set(idx.skill_stats):
        return False
    hashes = {str(Path(skill.location)): skill.sha256 for skill in idx.skills}
    for path, expected in idx.skill_stats.items():
        try:
            stat = Path(path).stat()
        except OSError:
            return False
        if [int(stat.st_size), int(stat.st_mtime_ns)] != list(expected[:2]):
            return False
        # An index from an older version has no change time.
        changed = len(expected) > 2 and int(stat.st_ctime_ns) != expected[2]
        if changed or (os.name == "nt" and path in hashes):
            try:
                if file_sha256(Path(path)) != hashes.get(path):
                    return False
            except OSError:
                return False
    return True


#: Fields that index versions after the first one added.
_ADDED_FIELDS = (
    "body_terms",
    "requires",
    "conflicts",
    "effects",
    "prerequisites",
    "avoid_when",
    "only_with",
    "replaced_by",
)


def _upgraded(idx: SkillIndex) -> SkillIndex:
    """Add newer fields to an index written by an older version, in memory.

    Recorded hashes are kept, and a skill whose bytes no longer match its hash
    gets no new fields, so an upgrade never approves changed content.
    """
    if idx.version == INDEX_VERSION:
        return idx
    current = {(s.id, s.sha256): s for s in build_index(Path(idx.root)).skills}
    skills = []
    for skill in idx.skills:
        fresh = current.get((skill.id, skill.sha256))
        source = fresh or SkillManifest(id=skill.id, name="", description="", location="")
        fields = {name: getattr(source, name) for name in _ADDED_FIELDS}
        skills.append(skill.model_copy(update=fields))
    return idx.model_copy(update={"version": INDEX_VERSION, "skills": skills})


def get_index_cached(index_path: Path, ttl_seconds: int = 60) -> SkillIndex | None:
    """Return cached index if fresh; else reload and validate file stats."""
    key = str(index_path.resolve())
    now = time.time()
    if key in _CACHE:
        ts, idx = _CACHE[key]
        if now - ts < ttl_seconds and _stats_match(idx):
            return idx
        _CACHE.pop(key, None)

    idx = read_index(index_path)
    if idx is not None and _stats_match(idx):
        idx = _upgraded(idx)
        _CACHE[key] = (now, idx)
        return idx
    return None


def invalidate_cache(index_path: Path | None = None) -> None:
    if index_path is None:
        _CACHE.clear()
    else:
        _CACHE.pop(str(index_path.resolve()), None)
