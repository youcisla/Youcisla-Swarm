"""Layered skill registry with trust-separated protected namespace (S2-03).

Layer precedence is deterministic: session > project > user > global. Skill
names resolve independently from trust: the reserved ``policy`` namespace may
only be supplied by a trusted layer, so untrusted project content cannot
provide or shadow policy skills. Bodies load lazily and caches invalidate when
files are added, removed or changed. ``to_index()`` keeps the public
``SkillIndex`` lookup contract used by planner/executor/MCP callers.
"""

from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import catalog
from .indexer import GENERIC_REASONING_ID, GENERIC_REASONING_MANIFEST
from .models import SkillIndex, SkillManifest

SCOPES = ("session", "project", "user", "global")
SCOPE_RANK = {scope: rank for rank, scope in enumerate(SCOPES)}
PROTECTED_NAMESPACE = "policy"
PROTECTED_PREFIX = "policy-"


def is_protected_skill(skill_id: str, frontmatter: dict[str, Any]) -> bool:
    namespace = str(frontmatter.get("namespace") or "").strip().lower()
    return (
        namespace == PROTECTED_NAMESPACE
        or skill_id == PROTECTED_NAMESPACE
        or skill_id.startswith(PROTECTED_PREFIX)
    )


@dataclass(frozen=True)
class RegistryLayer:
    scope: str
    root: str | Path
    trusted: bool = False
    label: str = ""

    def __post_init__(self) -> None:
        if self.scope not in SCOPE_RANK:
            raise ValueError(f"scope must be one of {SCOPES}, got {self.scope!r}")

    @property
    def root_path(self) -> Path:
        return Path(self.root).expanduser().resolve()


@dataclass(frozen=True)
class RegistryDiagnostic:
    code: str
    message: str
    skill_id: str = ""
    scope: str = ""
    qualified_id: str = ""
    paths: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "skill_id": self.skill_id,
            "scope": self.scope,
            "qualified_id": self.qualified_id,
            "paths": list(self.paths),
        }


@dataclass(frozen=True)
class ResolvedSkill:
    qualified_id: str
    skill_id: str
    name: str
    scope: str
    trusted: bool
    manifest: SkillManifest
    path: str
    root: str
    protected: bool = False

    def load_body(self) -> str:
        return Path(self.path).read_text(encoding="utf-8")


@dataclass
class _Candidate:
    skill: ResolvedSkill
    layer_index: int
    raw_name: str
    folder_name: str


@dataclass
class _ScanRecord:
    stat_key: tuple[int, int]
    candidate: _Candidate | None
    diagnostics: list[RegistryDiagnostic] = field(default_factory=list)
    digest: str = ""


def _stat_key(path: Path) -> tuple[int, int]:
    stat = path.stat()
    return (int(stat.st_size), int(stat.st_mtime_ns))


class LayeredSkillRegistry:
    """Registry over ordered skill layers with deterministic precedence."""

    def __init__(self, layers: list[RegistryLayer] | tuple[RegistryLayer, ...]) -> None:
        self.layers = sorted(
            layers,
            key=lambda layer: (SCOPE_RANK[layer.scope], layer.label, str(layer.root)),
        )
        self._lock = threading.RLock()
        self._initialized = False
        self._path_set: tuple[str, ...] = ()
        self._scans: dict[str, _ScanRecord] = {}
        self._candidates: dict[str, _Candidate] = {}
        self._winners: dict[str, ResolvedSkill] = {}
        self._diagnostics: tuple[RegistryDiagnostic, ...] = ()
        self._body_cache: dict[str, tuple[tuple[int, int], str, str]] = {}

    def _scan_layer_paths(
        self, layer: RegistryLayer
    ) -> tuple[list[Path], list[RegistryDiagnostic]]:
        root = layer.root_path
        diagnostics: list[RegistryDiagnostic] = []
        if not root.is_dir():
            diagnostics.append(
                RegistryDiagnostic(
                    code="LAYER_MISSING",
                    message=f"layer root does not exist: {root}",
                    scope=layer.scope,
                    paths=(str(root),),
                )
            )
            return [], diagnostics
        paths = list(catalog.iter_skill_paths(root))
        return paths, diagnostics

    def _diagnostic_for_path(
        self, layer: RegistryLayer, path: Path, code: str, message: str, skill_id: str = ""
    ) -> RegistryDiagnostic:
        return RegistryDiagnostic(
            code=code,
            message=message,
            skill_id=skill_id,
            scope=layer.scope,
            paths=(str(path),),
        )

    def _load_candidate(self, layer: RegistryLayer, layer_index: int, path: Path) -> _ScanRecord:
        diagnostics: list[RegistryDiagnostic] = []
        root = layer.root_path
        try:
            resolved = path.resolve()
            resolved.relative_to(root)
        except ValueError:
            diagnostics.append(
                self._diagnostic_for_path(
                    layer, path, "PATH_ESCAPE", f"skill path escapes layer root: {path}"
                )
            )
            return _ScanRecord((0, 0), None, diagnostics)
        except OSError as exc:
            diagnostics.append(
                self._diagnostic_for_path(layer, path, "UNREADABLE", f"{path}: {exc}")
            )
            return _ScanRecord((0, 0), None, diagnostics)
        try:
            stat_key = _stat_key(resolved)
            raw_bytes = resolved.read_bytes()
            digest = hashlib.sha256(raw_bytes).hexdigest()
        except OSError as exc:
            diagnostics.append(
                self._diagnostic_for_path(layer, path, "UNREADABLE", f"{path}: {exc}")
            )
            return _ScanRecord((0, 0), None, diagnostics)
        folder_name = path.parent.name
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            diagnostics.append(
                self._diagnostic_for_path(layer, path, "UNREADABLE", f"{path}: {exc}")
            )
            return _ScanRecord(stat_key, None, diagnostics, digest)
        fm = catalog.parse_frontmatter(text)
        if not fm:
            diagnostics.append(
                self._diagnostic_for_path(
                    layer, path, "INVALID_SKILL", f"{path}: missing frontmatter"
                )
            )
            return _ScanRecord(stat_key, None, diagnostics, digest)
        skill_id = catalog.derive_id(folder_name)
        raw_name = str(fm.get("name") or folder_name)
        normalized_name = catalog.derive_id(raw_name)
        if normalized_name != skill_id:
            diagnostics.append(
                self._diagnostic_for_path(
                    layer,
                    path,
                    "INVALID_SKILL",
                    f"frontmatter name {raw_name!r} does not match folder id {folder_name!r}",
                    skill_id=skill_id,
                )
            )
            return _ScanRecord(stat_key, None, diagnostics, digest)
        if raw_name != folder_name:
            diagnostics.append(
                self._diagnostic_for_path(
                    layer,
                    path,
                    "CASE_VARIANT",
                    f"case/path variant: frontmatter name {raw_name!r} differs from folder {folder_name!r}",
                    skill_id=skill_id,
                )
            )
        description = catalog.clean_description(fm.get("description"))
        if not description:
            diagnostics.append(
                self._diagnostic_for_path(
                    layer, path, "INVALID_SKILL", f"{path}: description is required", skill_id
                )
            )
            return _ScanRecord(stat_key, None, diagnostics, digest)
        manifest_dict = catalog.build_manifest(fm, path, sha256=digest)
        manifest_dict["sha256"] = digest
        try:
            manifest = SkillManifest(**manifest_dict)
        except Exception as exc:
            diagnostics.append(
                self._diagnostic_for_path(
                    layer, path, "INVALID_SKILL", f"{path}: invalid metadata ({exc})", skill_id
                )
            )
            return _ScanRecord(stat_key, None, diagnostics, digest)
        protected = is_protected_skill(skill_id, fm)
        if protected and not layer.trusted:
            diagnostics.append(
                RegistryDiagnostic(
                    code="PROTECTED_NAMESPACE_VIOLATION",
                    message=(
                        f"untrusted {layer.scope} layer may not provide protected "
                        f"namespace skill {skill_id!r}: {path}"
                    ),
                    skill_id=skill_id,
                    scope=layer.scope,
                    qualified_id=f"{layer.scope}:{skill_id}",
                    paths=(str(path),),
                )
            )
            return _ScanRecord(stat_key, None, diagnostics, digest)
        candidate = _Candidate(
            skill=ResolvedSkill(
                qualified_id=f"{layer.scope}:{skill_id}",
                skill_id=skill_id,
                name=raw_name,
                scope=layer.scope,
                trusted=layer.trusted,
                manifest=manifest,
                path=str(resolved),
                root=str(root),
                protected=protected,
            ),
            layer_index=layer_index,
            raw_name=raw_name,
            folder_name=folder_name,
        )
        return _ScanRecord(stat_key, candidate, diagnostics, digest)

    def _resolve_candidates(
        self, candidates: dict[str, _Candidate], diagnostics: list[RegistryDiagnostic]
    ) -> tuple[dict[str, ResolvedSkill], tuple[RegistryDiagnostic, ...]]:
        by_id: dict[str, list[_Candidate]] = {}
        for candidate in candidates.values():
            by_id.setdefault(candidate.skill.skill_id, []).append(candidate)
        winners: dict[str, ResolvedSkill] = {}
        for skill_id in sorted(by_id):
            group = sorted(
                by_id[skill_id],
                key=lambda item: (
                    0 if item.skill.protected and item.skill.trusted else 1,
                    SCOPE_RANK[item.skill.scope],
                    item.skill.path,
                ),
            )
            winner = group[0]
            winners[skill_id] = winner.skill
            same_scope = [item for item in group[1:] if item.skill.scope == winner.skill.scope]
            if same_scope:
                paths = tuple(sorted([winner.skill.path, *(c.skill.path for c in same_scope)]))
                variant = (
                    any(
                        c.folder_name != winner.folder_name or c.raw_name != winner.raw_name
                        for c in same_scope
                    )
                    or len({item.folder_name for item in [winner, *same_scope]}) > 1
                )
                diagnostics.append(
                    RegistryDiagnostic(
                        code="DUPLICATE_ID",
                        message=(
                            f"duplicate skill id {skill_id!r} in {winner.skill.scope} scope"
                            + (" (case/path variant)" if variant else "")
                            + f": kept {winner.skill.path}"
                        ),
                        skill_id=skill_id,
                        scope=winner.skill.scope,
                        qualified_id=winner.skill.qualified_id,
                        paths=paths,
                    )
                )
            for item in group[1:]:
                if item.skill.scope == winner.skill.scope:
                    continue
                diagnostics.append(
                    RegistryDiagnostic(
                        code="SHADOWED",
                        message=(
                            f"skill {skill_id!r} from {item.skill.scope}:{item.skill.path} "
                            f"shadowed by {winner.skill.qualified_id}"
                        ),
                        skill_id=skill_id,
                        scope=item.skill.scope,
                        qualified_id=item.skill.qualified_id,
                        paths=(item.skill.path, winner.skill.path),
                    )
                )
        diagnostics.sort(key=lambda d: (d.code, d.skill_id, d.scope, d.qualified_id, d.message))
        return winners, tuple(diagnostics)

    def refresh(self, *, force: bool = False) -> bool:
        """Scan layers; returns True when the registry content changed."""
        with self._lock:
            layer_paths: list[tuple[int, RegistryLayer, list[Path], list[RegistryDiagnostic]]] = []
            path_set: list[str] = []
            diagnostics: list[RegistryDiagnostic] = []
            for index, layer in enumerate(self.layers):
                paths, layer_diags = self._scan_layer_paths(layer)
                diagnostics.extend(layer_diags)
                layer_paths.append((index, layer, paths, []))
                path_set.extend(
                    str(path.resolve()) if path.exists() else str(path) for path in paths
                )
            signature = tuple(sorted(path_set))
            if not force and self._initialized and signature == self._path_set:
                unchanged = True
                for _, _, paths, _ in layer_paths:
                    for path in paths:
                        key = str(path.resolve()) if path.exists() else str(path)
                        record = self._scans.get(key)
                        if record is None:
                            unchanged = False
                            break
                        try:
                            resolved = path.resolve()
                            current_stat = _stat_key(resolved)
                            current_digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
                        except OSError:
                            unchanged = False
                            break
                        if current_stat != record.stat_key or current_digest != record.digest:
                            unchanged = False
                            break
                    if not unchanged:
                        break
                if unchanged and not diagnostics:
                    return False
            scans: dict[str, _ScanRecord] = {}
            candidates: dict[str, _Candidate] = {}
            for index, layer, paths, _ in layer_paths:
                for path in paths:
                    key = str(path.resolve()) if path.exists() else str(path)
                    record = self._load_candidate(layer, index, path)
                    diagnostics.extend(record.diagnostics)
                    scans[key] = record
                    if record.candidate is None:
                        continue
                    candidate = record.candidate
                    qualified_key = candidate.skill.qualified_id
                    existing = candidates.get(qualified_key)
                    if existing is not None:
                        variant = (
                            existing.folder_name != candidate.folder_name
                            or existing.raw_name != candidate.raw_name
                            or existing.skill.path != candidate.skill.path
                        )
                        diagnostics.append(
                            RegistryDiagnostic(
                                code="DUPLICATE_ID",
                                message=(
                                    f"duplicate skill id {candidate.skill.skill_id!r} in "
                                    f"{layer.scope} scope"
                                    + (" (case/path variant)" if variant else "")
                                    + f": {existing.skill.path} and {candidate.skill.path}"
                                ),
                                skill_id=candidate.skill.skill_id,
                                scope=layer.scope,
                                qualified_id=qualified_key,
                                paths=tuple(sorted([existing.skill.path, candidate.skill.path])),
                            )
                        )
                        # Deterministic winner by path.
                        if candidate.skill.path >= existing.skill.path:
                            continue
                    candidates[qualified_key] = candidate
            winners, combined = self._resolve_candidates(candidates, diagnostics)
            current_digests = {
                key: (skill.path, skill.manifest.sha256, skill.manifest.version)
                for key, skill in winners.items()
            }
            previous_digests = {
                key: (skill.path, skill.manifest.sha256, skill.manifest.version)
                for key, skill in self._winners.items()
            }
            changed = (
                not self._initialized
                or current_digests != previous_digests
                or signature != self._path_set
                or tuple(diagnostics) != self._diagnostics
            )
            self._path_set = signature
            self._scans = scans
            self._candidates = candidates
            self._winners = winners
            self._diagnostics = combined
            self._initialized = True
            # Drop body cache entries for changed/removed files.
            for key in list(self._body_cache):
                if key not in scans:
                    self._body_cache.pop(key, None)
            return changed

    def invalidate(self) -> None:
        with self._lock:
            self._initialized = False
            self._scans.clear()
            self._body_cache.clear()

    def diagnostics(self) -> tuple[RegistryDiagnostic, ...]:
        self.refresh()
        with self._lock:
            return self._diagnostics

    def list_skills(self) -> list[ResolvedSkill]:
        self.refresh()
        with self._lock:
            return sorted(self._winners.values(), key=lambda skill: skill.qualified_id)

    def resolve(self, name: str) -> ResolvedSkill | None:
        self.refresh()
        with self._lock:
            if ":" in name:
                scope, _, skill_id = name.partition(":")
                candidate = self._candidates.get(f"{scope}:{skill_id}")
                return candidate.skill if candidate else None
            return self._winners.get(name)

    def get_body(self, name: str) -> str:
        skill = self.resolve(name)
        if skill is None:
            raise KeyError(name)
        with self._lock:
            path = Path(skill.path)
            key = str(path)
            try:
                stat_key = _stat_key(path)
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError as exc:
                raise KeyError(name) from exc
            cached = self._body_cache.get(key)
            if cached is not None and cached[0] == stat_key and cached[1] == digest:
                return cached[2]
            text = path.read_text(encoding="utf-8")
            self._body_cache[key] = (stat_key, digest, text)
            return text

    def to_index(self) -> SkillIndex:
        """Return a SkillIndex compatible with existing planner/executor lookups."""
        skills = self.list_skills()
        manifests: list[SkillManifest] = []
        skill_paths: dict[str, str] = {}
        for resolved in skills:
            manifests.append(resolved.manifest)
            skill_paths[resolved.skill_id] = resolved.path
        fallback = SkillManifest(**GENERIC_REASONING_MANIFEST)
        manifests.append(fallback)
        skill_paths[fallback.id] = "__virtual__:" + GENERIC_REASONING_ID
        warnings = [diagnostic.message for diagnostic in self.diagnostics()]
        return SkillIndex(
            version="1",
            generated_at=datetime.now(timezone.utc),
            skills=manifests,
            skill_paths=skill_paths,
            skill_stats={},
            root="registry",
            root_mtime_ns=0,
            warnings=warnings,
        )
