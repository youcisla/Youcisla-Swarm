"""Deterministic catalog audit for skills, agents, hooks and supporting assets (S3-01)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import catalog
from .capabilities import SUPPORT_MATRIX

AUDIT_SCHEMA_VERSION = 1
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
REFERENCE_DEF_RE = re.compile(r"^\s*\[[^\]]+\]:\s*(\S+)", re.MULTILINE)
EXECUTABLE_SUFFIXES = frozenset(
    {".py", ".sh", ".js", ".mjs", ".cjs", ".ts", ".bat", ".ps1", ".cmd"}
)
TOKEN_METHOD = "bytes/4 (APPROXIMATE)"
OVERLAP_THRESHOLD = 0.45


def _approx_tokens(text: str) -> int:
    return max(0, (len(text.encode("utf-8")) + 3) // 4)


def _purpose(description: str) -> str:
    first = re.split(r"(?<=[.!?])\s+", (description or "").strip(), maxsplit=1)[0]
    return first[:160]


def _description_tokens(description: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9][a-z0-9-]{3,}", description.lower())}


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _relative_links(text: str) -> list[str]:
    targets: list[str] = []
    inline_targets = LINK_RE.findall(text)
    reference_targets = [
        target
        for target in REFERENCE_DEF_RE.findall(text)
        if any(c.isalnum() for c in target)
        and ("/" in target or "." in target or "#" in target or "://" in target)
    ]
    for raw in [*inline_targets, *reference_targets]:
        target = raw.strip().split()[0].strip("<>")
        if not target or target.startswith(("#", "http://", "https://", "mailto:")):
            continue
        target = target.split("#", 1)[0].split("?", 1)[0]
        if target:
            targets.append(target)
    return targets


def _evidence_for(root: Path, skill_id: str) -> dict[str, Any] | None:
    path = root / "data" / "skills" / f"{skill_id}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def _maturity(status: str, category: str, tier: int | None) -> str:
    if status == "deprecated":
        return "deprecated"
    if tier is not None and tier >= 2:
        return "core" if category == "core" else "verified"
    return "experimental"


def _audit_skill(
    root: Path, entry: catalog.CatalogEntry
) -> tuple[dict[str, Any], set[str], list[str]]:
    path = entry.path.resolve()
    rel = path.relative_to(root).as_posix()
    skill_id = entry.manifest["id"]
    text = path.read_text(encoding="utf-8")
    parsed_frontmatter, body = catalog.parse_document(text)
    frontmatter = parsed_frontmatter or {}
    description = catalog.clean_description(frontmatter.get("description"))
    skill_root = path.parent
    broken: list[str] = []
    markdown_files = [path]
    markdown_files.extend(
        item
        for item in sorted(skill_root.rglob("*.md"))
        if item.resolve() != path
        and not any(part in {"__pycache__", ".pytest_cache"} for part in item.parts)
    )
    for md_file in markdown_files:
        try:
            raw_text = md_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        link_text = (
            (catalog.parse_document(raw_text)[1] or "") if md_file.resolve() == path else raw_text
        )
        for target in sorted(set(_relative_links(link_text))):
            candidate = (md_file.parent / target).resolve()
            try:
                candidate.relative_to(root)
            except ValueError:
                broken.append(f"{md_file.relative_to(skill_root).as_posix()}:{target}")
                continue
            if not candidate.exists():
                broken.append(f"{md_file.relative_to(skill_root).as_posix()}:{target}")
    references: list[str] = []
    executables: list[str] = []
    for file_path in sorted(skill_root.rglob("*")):
        if not file_path.is_file() or file_path == path:
            continue
        if any(part in {"__pycache__", ".pytest_cache"} for part in file_path.parts):
            continue
        rel_file = file_path.relative_to(skill_root).as_posix()
        references.append(rel_file)
        if file_path.suffix.lower() in EXECUTABLE_SUFFIXES or bool(
            file_path.stat().st_mode & 0o111
        ):
            executables.append(rel_file)
    evidence = _evidence_for(root, skill_id)
    tier = evidence.get("tier") if evidence is not None else None
    evidence_hash = evidence.get("body_sha256") if evidence is not None else None
    current_sha = entry.manifest.get("sha256", "")
    stale_evidence = bool(evidence and evidence_hash and evidence_hash != current_sha)
    effective_tier = None if stale_evidence else tier
    flags: list[str] = []
    if broken:
        flags.append("broken_references")
    if executables:
        flags.append("executable_resources")
    if evidence is None:
        flags.append("missing_evidence")
    elif stale_evidence:
        flags.append("stale_evidence")
    frontmatter_text = text.split("---", 2)[1] if text.startswith("---") else ""
    record = {
        "id": skill_id,
        "kind": "skill",
        "path": rel,
        "purpose": _purpose(description),
        "trigger_clauses": catalog.trigger_clauses(description),
        "category": entry.manifest["category"],
        "version": entry.manifest["version"],
        "source": entry.manifest["source"],
        "status": entry.manifest["status"],
        "trust": "trusted-local"
        if entry.manifest["source"] == "local"
        else entry.manifest["source"],
        "tokens": {
            "method": TOKEN_METHOD,
            "frontmatter": _approx_tokens(frontmatter_text),
            "body": _approx_tokens(body),
            "total": _approx_tokens(text),
        },
        "dependencies": list(entry.manifest.get("dependencies") or []),
        "tags": list(entry.manifest.get("tags") or []),
        "references": references,
        "executable_resources": executables,
        "broken_references": broken,
        "evidence": {
            "tier": tier,
            "body_sha256": evidence_hash,
            "stale": stale_evidence,
            "present": evidence is not None,
        },
        "maturity": _maturity(entry.manifest["status"], entry.manifest["category"], effective_tier),
        "compatibility": {
            "adapter_version": SUPPORT_MATRIX[0]["adapter_version"],
            "native_discovery_targets": sorted(
                row["harness"] for row in SUPPORT_MATRIX if row["discovery"] == "native"
            ),
        },
        "flags": flags,
        "overlap_with": [],
        "recommendation": "retain",
    }
    return (
        record,
        _description_tokens(description),
        catalog.trigger_pieces(
            catalog.trigger_clauses(description)[0] if catalog.trigger_clauses(description) else ""
        ),
    )


def audit_repository(root: str | Path) -> dict[str, Any]:
    """Build the deterministic audit document for ``root``."""
    root = Path(root).resolve()
    skills_dir = root / "skills"
    entries = list(catalog.iter_skills(skills_dir, repo_root=root)) if skills_dir.is_dir() else []
    skill_records: list[dict[str, Any]] = []
    description_tokens: dict[str, set[str]] = {}
    trigger_pieces: dict[str, list[str]] = {}
    for entry in entries:
        record, tokens, pieces = _audit_skill(root, entry)
        skill_records.append(record)
        description_tokens[record["id"]] = tokens
        trigger_pieces[record["id"]] = pieces
    skill_records.sort(key=lambda item: item["id"])

    # Overlap/conflict diagnostics.
    conflicts: list[dict[str, Any]] = []
    by_id = {record["id"]: record for record in skill_records}
    ids = sorted(by_id)
    for index, left_id in enumerate(ids):
        for right_id in ids[index + 1 :]:
            jaccard = _jaccard(description_tokens[left_id], description_tokens[right_id])
            shared_triggers = sorted(set(trigger_pieces[left_id]) & set(trigger_pieces[right_id]))
            if jaccard >= OVERLAP_THRESHOLD or shared_triggers:
                left = by_id[left_id]
                right = by_id[right_id]
                left["overlap_with"].append(right_id)
                right["overlap_with"].append(left_id)
                conflicts.append(
                    {
                        "kind": "overlap",
                        "skills": [left_id, right_id],
                        "jaccard": round(jaccard, 4),
                        "shared_triggers": shared_triggers,
                    }
                )
            if (
                by_id[left_id]["purpose"]
                and by_id[left_id]["purpose"] == by_id[right_id]["purpose"]
                and by_id[left_id]["purpose"] != "Use when"
            ):
                conflicts.append(
                    {
                        "kind": "duplicate_purpose",
                        "skills": [left_id, right_id],
                        "purpose": by_id[left_id]["purpose"],
                    }
                )
            shared_tags = sorted(set(by_id[left_id]["tags"]) & set(by_id[right_id]["tags"]))
            if shared_tags:
                conflicts.append(
                    {
                        "kind": "duplicate_capability",
                        "skills": [left_id, right_id],
                        "tags": shared_tags,
                    }
                )
    for record in skill_records:
        record["overlap_with"] = sorted(record["overlap_with"])
        flags = set(record["flags"])
        if record["maturity"] == "deprecated":
            recommendation = "deprecate"
        elif flags & {"broken_references", "executable_resources", "stale_evidence"}:
            recommendation = "improve"
        elif len(record["references"]) >= 6:
            recommendation = "split"
        elif record["overlap_with"]:
            recommendation = "merge"
        elif "missing_evidence" in flags:
            recommendation = "improve"
        else:
            recommendation = "retain"
        record["recommendation"] = recommendation

    agents: list[dict[str, Any]] = []
    for path in sorted((root / "agents").glob("*/AGENT.md")):
        resolved = path.resolve()
        fm = catalog.parse_frontmatter(resolved.read_text(encoding="utf-8")) or {}
        agents.append(
            {
                "id": path.parent.name,
                "kind": "agent",
                "path": resolved.relative_to(root).as_posix(),
                "purpose": _purpose(str(fm.get("description") or "")),
                "version": str(fm.get("version") or ""),
                "model": str(fm.get("model") or ""),
                "tools": fm.get("tools") if isinstance(fm.get("tools"), list) else [],
                "status": str(fm.get("status") or "active"),
                "tokens": {
                    "method": TOKEN_METHOD,
                    "total": _approx_tokens(resolved.read_text(encoding="utf-8")),
                },
            }
        )
    hooks: list[dict[str, Any]] = []
    hooks_dir = root / "hooks"
    if hooks_dir.is_dir():
        for path in sorted(item for item in hooks_dir.rglob("*") if item.is_file()):
            resolved = path.resolve()
            hooks.append(
                {
                    "id": resolved.name,
                    "kind": "hook",
                    "path": resolved.relative_to(root).as_posix(),
                    "tokens": {
                        "method": TOKEN_METHOD,
                        "total": _approx_tokens(
                            resolved.read_text(encoding="utf-8", errors="replace")
                        ),
                    },
                }
            )
    workflows: list[dict[str, Any]] = []
    for path in sorted((root / ".github" / "workflows").glob("*.yml")):
        resolved = path.resolve()
        workflows.append(
            {
                "id": resolved.stem,
                "kind": "workflow",
                "path": resolved.relative_to(root).as_posix(),
                "tokens": {
                    "method": TOKEN_METHOD,
                    "total": _approx_tokens(resolved.read_text(encoding="utf-8")),
                },
            }
        )
    scripts: list[dict[str, Any]] = []
    scripts_dir = root / "scripts"
    if scripts_dir.is_dir():
        for path in sorted(item for item in scripts_dir.iterdir() if item.is_file()):
            resolved = path.resolve()
            scripts.append(
                {
                    "id": resolved.name,
                    "kind": "script",
                    "path": resolved.relative_to(root).as_posix(),
                    "tokens": {
                        "method": TOKEN_METHOD,
                        "total": _approx_tokens(
                            resolved.read_text(encoding="utf-8", errors="replace")
                        ),
                    },
                }
            )
    references = [
        {"skill": record["id"], "path": f"{Path(record['path']).parent.as_posix()}/{ref}"}
        for record in skill_records
        for ref in record["references"]
    ]
    maturity_counts: dict[str, int] = {}
    for record in skill_records:
        maturity_counts[record["maturity"]] = maturity_counts.get(record["maturity"], 0) + 1
    summary = {
        "skills": len(skill_records),
        "core_skills": sum(1 for record in skill_records if record["category"] == "core"),
        "optional_skills": sum(1 for record in skill_records if record["category"] == "optional"),
        "agents": len(agents),
        "hooks": len(hooks),
        "workflows": len(workflows),
        "scripts": len(scripts),
        "references": len(references),
        "executable_resources": sum(
            len(record["executable_resources"]) for record in skill_records
        ),
        "broken_references": sum(len(record["broken_references"]) for record in skill_records),
        "overlapping_pairs": len([c for c in conflicts if c["kind"] == "overlap"]),
        "conflicts": len(conflicts),
        "flagged_skills": sorted(record["id"] for record in skill_records if record["flags"]),
        "maturity": dict(sorted(maturity_counts.items())),
        "recommendations": {
            label: sorted(
                record["id"] for record in skill_records if record["recommendation"] == label
            )
            for label in ("retain", "improve", "merge", "split", "deprecate")
        },
        "token_method": TOKEN_METHOD,
    }
    return {
        "schema_version": AUDIT_SCHEMA_VERSION,
        "token_note": "Token counts are byte/4 approximations; see foundry-baseline for cl100k_base APPROXIMATE counts.",
        "summary": summary,
        "skills": skill_records,
        "agents": agents,
        "hooks": hooks,
        "workflows": workflows,
        "scripts": scripts,
        "references": references,
        "conflicts": sorted(conflicts, key=lambda item: (item["kind"], tuple(item["skills"]))),
    }
