"""Deterministic minimal compatible skill-set composition (S3-03)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

PROTECTED_PREFIXES = ("policy-",)
PROTECTED_NAMES = ("policy",)


@dataclass(frozen=True)
class SkillCompositionSpec:
    skill_id: str
    requires: tuple[str, ...] = ()
    excludes: tuple[str, ...] = ()
    provides: tuple[str, ...] = ()
    effects: tuple[str, ...] = ()
    context_cost: int = 0
    order_after: tuple[str, ...] = ()
    protected: bool = False
    rank: int = 0


@dataclass(frozen=True)
class CompositionDiagnostic:
    code: str
    message: str
    skill_id: str = ""
    related: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "skill_id": self.skill_id,
            "related": list(self.related),
        }


@dataclass(frozen=True)
class CompositionResult:
    ordered_skills: tuple[str, ...]
    total_context_cost: int
    complete: bool
    dropped: tuple[str, ...] = ()
    diagnostics: tuple[CompositionDiagnostic, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ordered_skills": list(self.ordered_skills),
            "total_context_cost": self.total_context_cost,
            "complete": self.complete,
            "dropped": list(self.dropped),
            "diagnostics": [item.to_dict() for item in self.diagnostics],
        }


def _tuple_of(value: Any) -> tuple[str, ...]:
    if not value:
        return ()
    if isinstance(value, str):
        return (value,)
    return tuple(str(item) for item in value)


def spec_from_manifest(
    manifest: Any, *, extra: Mapping[str, Any] | None = None, rank: int = 0
) -> SkillCompositionSpec:
    """Build a composition spec from a SkillManifest or mapping."""
    if isinstance(manifest, Mapping):
        data = manifest
        skill_id = str(data.get("id") or data.get("skill_id") or "")
        requires = _tuple_of(data.get("requires") or data.get("dependencies"))
        tags = _tuple_of(data.get("provides") or data.get("tags"))
        cost_map = data.get("estimated_token_cost") or {}
        base_cost = (
            int(cost_map.get("input", 0) or 0) + int(cost_map.get("output", 0) or 0)
            if isinstance(cost_map, Mapping)
            else 0
        )
        protected = bool(data.get("protected"))
        excludes = _tuple_of(data.get("excludes"))
        effects = _tuple_of(data.get("effects"))
        order_after = _tuple_of(data.get("order_after"))
    else:
        skill_id = str(getattr(manifest, "id", ""))
        requires = _tuple_of(getattr(manifest, "dependencies", ()))
        tags = _tuple_of(getattr(manifest, "tags", ()))
        cost_map = getattr(manifest, "estimated_token_cost", {}) or {}
        base_cost = (
            int(cost_map.get("input", 0) or 0) + int(cost_map.get("output", 0) or 0)
            if isinstance(cost_map, Mapping)
            else 0
        )
        protected = bool(getattr(manifest, "protected", False))
        excludes = _tuple_of(getattr(manifest, "excludes", ()))
        effects = _tuple_of(getattr(manifest, "effects", ()))
        order_after = _tuple_of(getattr(manifest, "order_after", ()))
    if extra:
        requires = requires + _tuple_of(extra.get("requires"))
        excludes = excludes + _tuple_of(extra.get("excludes"))
        tags = _tuple_of(extra.get("provides")) or tags
        effects = effects + _tuple_of(extra.get("effects"))
        order_after = order_after + _tuple_of(extra.get("order_after"))
        if "context_cost" in extra:
            base_cost = int(extra.get("context_cost") or 0)
        protected = protected or bool(extra.get("protected"))
    protected = protected or skill_id in PROTECTED_NAMES or skill_id.startswith(PROTECTED_PREFIXES)
    return SkillCompositionSpec(
        skill_id=skill_id,
        requires=tuple(dict.fromkeys(requires)),
        excludes=tuple(dict.fromkeys(excludes)),
        provides=tuple(dict.fromkeys(tags)),
        effects=tuple(dict.fromkeys(effects)),
        context_cost=max(0, base_cost),
        order_after=tuple(dict.fromkeys(order_after)),
        protected=protected,
        rank=rank,
    )


def _topological_order(
    ids: set[str],
    specs: dict[str, SkillCompositionSpec],
    selected_order: dict[str, int],
) -> tuple[list[str], list[list[str]]]:
    edges: dict[str, set[str]] = {skill_id: set() for skill_id in ids}
    for skill_id in ids:
        spec = specs[skill_id]
        for dep in (*spec.requires, *spec.order_after):
            if dep in ids:
                edges[skill_id].add(dep)
    cycles: list[list[str]] = []
    ordered: list[str] = []
    remaining = set(ids)
    while remaining:
        ready = [skill_id for skill_id in remaining if not (edges[skill_id] & remaining)]
        if not ready:
            # Deterministic cycle extraction from the lexicographically first node.
            start = sorted(remaining)[0]
            path = [start]
            seen = {start: 0}
            current = start
            while True:
                nexts = sorted(dep for dep in edges[current] if dep in remaining)
                if not nexts:
                    break
                nxt = nexts[0]
                if nxt in seen:
                    cycles.append([*path[seen[nxt] :], nxt])
                    break
                seen[nxt] = len(path)
                path.append(nxt)
                current = nxt
            for node in path:
                remaining.discard(node)
            continue
        ready.sort(
            key=lambda skill_id: (
                0 if specs[skill_id].protected else 1,
                selected_order.get(skill_id, specs[skill_id].rank),
                skill_id,
            )
        )
        chosen = ready[0]
        ordered.append(chosen)
        remaining.remove(chosen)
    return ordered, cycles


def compose_skills(
    selected_ids: Sequence[str],
    specs: Iterable[SkillCompositionSpec],
    *,
    budget: int | None = None,
    max_skills: int | None = None,
) -> CompositionResult:
    """Compose a deterministic minimal compatible skill set under optional limits."""
    if budget is not None and budget < 0:
        raise ValueError("budget must be non-negative")
    if max_skills is not None and max_skills < 0:
        raise ValueError("max_skills must be non-negative")
    spec_map: dict[str, SkillCompositionSpec] = {}
    for spec in specs:
        if spec.skill_id:
            existing = spec_map.get(spec.skill_id)
            if existing is None or (spec.protected and not existing.protected):
                spec_map[spec.skill_id] = spec
    diagnostics: list[CompositionDiagnostic] = []
    dropped: list[str] = []
    selected_order: dict[str, int] = {}
    for index, raw in enumerate(selected_ids):
        skill_id = str(raw)
        if skill_id in selected_order:
            diagnostics.append(
                CompositionDiagnostic(
                    "DUPLICATE_REQUEST",
                    f"duplicate requested skill {skill_id!r} ignored",
                    skill_id,
                )
            )
            continue
        if skill_id not in spec_map:
            diagnostics.append(
                CompositionDiagnostic(
                    "UNKNOWN_SKILL", f"requested skill {skill_id!r} is not known", skill_id
                )
            )
            dropped.append(skill_id)
            continue
        selected_order[skill_id] = index

    # Expand prerequisites; unknown requirements make the dependent unusable.
    included: set[str] = set()
    invalid: set[str] = set()
    queue = list(selected_order)
    while queue:
        skill_id = queue.pop(0)
        if skill_id in included or skill_id in invalid:
            continue
        spec = spec_map[skill_id]
        missing = [dep for dep in spec.requires if dep not in spec_map]
        if missing:
            diagnostics.append(
                CompositionDiagnostic(
                    "UNKNOWN_REQUIREMENT",
                    f"skill {skill_id!r} requires unknown skills: {', '.join(missing)}",
                    skill_id,
                    tuple(missing),
                )
            )
            invalid.add(skill_id)
            dropped.append(skill_id)
            continue
        included.add(skill_id)
        for dep in spec.requires:
            if dep not in included and dep not in invalid:
                selected_order.setdefault(dep, len(selected_order) + len(spec_map))
                queue.append(dep)
    # Drop anything depending on invalid skills.
    changed = True
    while changed:
        changed = False
        for skill_id in sorted(included):
            if any(dep in invalid for dep in spec_map[skill_id].requires):
                included.remove(skill_id)
                invalid.add(skill_id)
                dropped.append(skill_id)
                diagnostics.append(
                    CompositionDiagnostic(
                        "UNKNOWN_REQUIREMENT",
                        f"skill {skill_id!r} dropped because a prerequisite is invalid",
                        skill_id,
                    )
                )
                changed = True
                break

    # Cycle detection over the included graph.
    ordered, cycles = _topological_order(included, spec_map, selected_order)
    if cycles:
        cycle_nodes = {node for cycle in cycles for node in cycle}
        for cycle in cycles:
            diagnostics.append(
                CompositionDiagnostic(
                    "CYCLIC_DEPENDENCY",
                    "cyclic skill ordering: " + " -> ".join(cycle),
                    cycle[0],
                    tuple(cycle),
                )
            )
        for node in sorted(cycle_nodes):
            if node in included:
                included.remove(node)
                if node not in dropped:
                    dropped.append(node)
        changed = True
        while changed:
            changed = False
            for skill_id in sorted(included):
                if any(
                    dep in cycle_nodes or dep not in included for dep in spec_map[skill_id].requires
                ):
                    included.remove(skill_id)
                    if skill_id not in dropped:
                        dropped.append(skill_id)
                    diagnostics.append(
                        CompositionDiagnostic(
                            "CYCLIC_DEPENDENCY",
                            f"skill {skill_id!r} dropped because a prerequisite is cyclic",
                            skill_id,
                        )
                    )
                    changed = True
        ordered, _ = _topological_order(included, spec_map, selected_order)

    # Exclusion / contradictory-instruction conflicts: protected wins, otherwise
    # earlier selection/rank ordering wins deterministically.
    def priority(skill_id: str) -> tuple[int, int, str]:
        return (
            0 if spec_map[skill_id].protected else 1,
            selected_order.get(skill_id, spec_map[skill_id].rank),
            skill_id,
        )

    conflict_resolved = False
    for skill_id in sorted(included, key=priority):
        if skill_id not in included:
            continue
        for other in sorted(included):
            if other == skill_id:
                continue
            excluded_pair = (
                other in spec_map[skill_id].excludes or skill_id in spec_map[other].excludes
            )
            if not excluded_pair:
                continue
            loser = other if priority(skill_id) <= priority(other) else skill_id
            winner = other if loser == skill_id else skill_id
            if loser in included:
                included.remove(loser)
                if loser not in dropped:
                    dropped.append(loser)
                diagnostics.append(
                    CompositionDiagnostic(
                        "EXCLUSION_CONFLICT",
                        f"skills {winner!r} and {loser!r} conflict; kept {winner!r}",
                        loser,
                        (winner,),
                    )
                )
                conflict_resolved = True

    # Duplicate capabilities: keep one provider deterministically (protected wins).
    providers: dict[str, list[str]] = {}
    for skill_id in sorted(included):
        for capability in spec_map[skill_id].provides:
            providers.setdefault(capability, []).append(skill_id)
    for capability in sorted(providers):
        candidates = sorted(
            (item for item in providers[capability] if item in included), key=priority
        )
        if len(candidates) <= 1:
            continue
        winner = candidates[0]
        for loser in candidates[1:]:
            if loser in included:
                included.remove(loser)
                if loser not in dropped:
                    dropped.append(loser)
                diagnostics.append(
                    CompositionDiagnostic(
                        "DUPLICATE_CAPABILITY",
                        f"capability {capability!r} provided by multiple skills; kept {winner!r}",
                        loser,
                        (winner,),
                    )
                )
                conflict_resolved = True

    ordered, _ = _topological_order(included, spec_map, selected_order)

    # Budget and max_skills limits; protected policy skills are mandatory and
    # are never silently dropped.
    mandatory: set[str] = {skill_id for skill_id in included if spec_map[skill_id].protected}
    # Required closure of protected skills is mandatory too.
    queue = list(mandatory)
    while queue:
        skill_id = queue.pop()
        for dep in spec_map[skill_id].requires:
            if dep in included and dep not in mandatory:
                mandatory.add(dep)
                queue.append(dep)

    def total_cost(items: Iterable[str]) -> int:
        return sum(spec_map[item].context_cost for item in items)

    limit_failure = False
    if budget is not None and total_cost(included) > budget:
        mandatory_cost = total_cost(mandatory)
        if mandatory_cost > budget:
            diagnostics.append(
                CompositionDiagnostic(
                    "BUDGET_EXHAUSTED",
                    f"mandatory protected skills cost {mandatory_cost} > budget {budget}",
                )
            )
            included = set()
            ordered = []
            limit_failure = True
        else:
            droppable = sorted(
                (item for item in included if item not in mandatory),
                key=lambda item: (
                    -priority(item)[0],
                    -selected_order.get(item, spec_map[item].rank),
                    item,
                ),
            )
            for loser in droppable:
                if total_cost(included) <= budget:
                    break
                included.remove(loser)
                if loser not in dropped:
                    dropped.append(loser)
                diagnostics.append(
                    CompositionDiagnostic(
                        "BUDGET_DROP",
                        f"skill {loser!r} dropped to stay within context budget {budget}",
                        loser,
                    )
                )
                limit_failure = True
            ordered, _ = _topological_order(included, spec_map, selected_order)
    if max_skills is not None and len(included) > max_skills:
        mandatory_count = len(mandatory & included)
        if mandatory_count > max_skills:
            diagnostics.append(
                CompositionDiagnostic(
                    "MAX_SKILLS_EXCEEDED",
                    f"mandatory protected skills ({mandatory_count}) exceed max_skills {max_skills}",
                )
            )
            included = set()
            ordered = []
            limit_failure = True
        else:
            droppable = sorted(
                (item for item in included if item not in mandatory),
                key=lambda item: (
                    -priority(item)[0],
                    -selected_order.get(item, spec_map[item].rank),
                    item,
                ),
            )
            excess = len(included) - max_skills
            for loser in droppable[:excess]:
                included.remove(loser)
                if loser not in dropped:
                    dropped.append(loser)
                diagnostics.append(
                    CompositionDiagnostic(
                        "MAX_SKILLS_DROP",
                        f"skill {loser!r} dropped to satisfy max_skills {max_skills}",
                        loser,
                    )
                )
                limit_failure = True
            ordered, _ = _topological_order(included, spec_map, selected_order)

    # Invariant: no kept skill may require a skill that was dropped by budget,
    # exclusion, duplicate-capability or count resolution. Cascade-drop
    # dependents; if a protected skill's prerequisite is missing, fail closed.
    changed = True
    while changed:
        changed = False
        broken = {
            skill_id: [dep for dep in spec_map[skill_id].requires if dep not in included]
            for skill_id in sorted(included)
        }
        broken = {key: value for key, value in broken.items() if value}
        if not broken:
            break
        protected_broken = sorted(skill_id for skill_id in broken if spec_map[skill_id].protected)
        if protected_broken:
            diagnostics.append(
                CompositionDiagnostic(
                    "PROTECTED_PREREQUISITE_UNSATISFIED",
                    "protected skill prerequisites could not be satisfied: "
                    + ", ".join(protected_broken),
                    protected_broken[0],
                    tuple(protected_broken),
                )
            )
            included = set()
            ordered = []
            break
        for skill_id, missing_deps in broken.items():
            included.remove(skill_id)
            if skill_id not in dropped:
                dropped.append(skill_id)
            diagnostics.append(
                CompositionDiagnostic(
                    "PREREQUISITE_DROPPED",
                    f"skill {skill_id!r} dropped because prerequisites were removed: "
                    + ", ".join(missing_deps),
                    skill_id,
                    tuple(missing_deps),
                )
            )
            changed = True
    ordered, _ = _topological_order(included, spec_map, selected_order)
    diagnostics.sort(key=lambda item: (item.code, item.skill_id, item.message, item.related))
    blocking = {
        "UNKNOWN_SKILL",
        "UNKNOWN_REQUIREMENT",
        "CYCLIC_DEPENDENCY",
        "EXCLUSION_CONFLICT",
        "DUPLICATE_CAPABILITY",
        "BUDGET_EXHAUSTED",
        "MAX_SKILLS_EXCEEDED",
        "BUDGET_DROP",
        "MAX_SKILLS_DROP",
        "PREREQUISITE_DROPPED",
        "PROTECTED_PREREQUISITE_UNSATISFIED",
    }
    complete = not any(item.code in blocking for item in diagnostics) and not conflict_resolved
    if limit_failure:
        complete = False
    return CompositionResult(
        ordered_skills=tuple(ordered),
        total_context_cost=total_cost(ordered),
        complete=complete,
        dropped=tuple(sorted(set(dropped))),
        diagnostics=tuple(diagnostics),
    )
