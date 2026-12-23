"""Pick the smallest set of skills that covers a task and works together.

A skill may declare `requires` and `conflicts` in its front matter. Both hold
skill ids. A second skill is added only when it covers words of the prompt that
the first one does not, so near-duplicates never load twice.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .lexical import model_for
from .models import PlanResult, SkillIndex, SkillManifest

MAX_SKILLS = 3
#: Prompt share a further skill has to add, and how close to the best it must score.
MIN_GAIN = 0.1
MIN_RELATIVE_SCORE = 0.5


class CompositionError(ValueError):
    """The declared requirements of a skill cannot be met."""


def _with_requirements(
    skill_id: str, skills: dict[str, SkillManifest], trail: tuple[str, ...] = ()
) -> list[str]:
    """The skill after everything it requires, in load order."""
    if skill_id in trail:
        raise CompositionError("requires itself: " + " -> ".join([*trail, skill_id]))
    if skill_id not in skills:
        raise CompositionError(f"requires unknown skill {skill_id!r}")
    ordered: list[str] = []
    for needed in sorted(skills[skill_id].requires):
        ordered += [
            s for s in _with_requirements(needed, skills, (*trail, skill_id)) if s not in ordered
        ]
    return [*ordered, skill_id]


def _conflict(ids: list[str], skills: dict[str, SkillManifest]) -> str | None:
    for i, first in enumerate(ids):
        for second in ids[i + 1 :]:
            if second in skills[first].conflicts or first in skills[second].conflicts:
                return f"{first} conflicts with {second}"
    return None


def problems(index: SkillIndex) -> list[str]:
    """Bad declarations in a catalog: unknown ids, cycles, self-contradictions."""
    skills = {skill.id: skill for skill in index.skills}
    found = []
    for skill in index.skills:
        found += [
            f"{skill.id}: conflicts with unknown skill {other!r}"
            for other in skill.conflicts
            if other not in skills
        ]
        try:
            clash = _conflict(_with_requirements(skill.id, skills), skills)
        except CompositionError as exc:
            clash = str(exc)
        if clash:
            found.append(f"{skill.id}: {clash}")
    return found


def _tokens(path: str) -> int:
    try:
        return max(1, Path(path).stat().st_size // 4)
    except OSError:
        return 0


def compose(
    prompt: str,
    index: SkillIndex,
    ranked: list[PlanResult],
    *,
    max_tokens: int = 6000,
    max_skills: int = MAX_SKILLS,
) -> dict[str, Any]:
    """`ranked` is the planner's answer, best first. Returns ids in load order."""
    skills = {skill.id: skill for skill in index.skills}
    model = model_for([skill for skill in index.skills if not skill.is_fallback])
    chosen: list[str] = []
    skipped: dict[str, str] = {}
    used = 0
    for result in ranked:
        skill_id = result.skill_id
        if skill_id in chosen:
            continue
        if chosen:
            gain = model.coverage(prompt, *chosen, skill_id) - model.coverage(prompt, *chosen)
            if gain < MIN_GAIN or result.score < ranked[0].score * MIN_RELATIVE_SCORE:
                skipped[skill_id] = "adds little to the skills already chosen"
                continue
        try:
            wanted = [s for s in _with_requirements(skill_id, skills) if s not in chosen]
        except CompositionError as exc:
            skipped[skill_id] = str(exc)
            continue
        clash = _conflict([*chosen, *wanted], skills)
        cost = sum(_tokens(index.skill_paths[s]) for s in wanted)
        if clash:
            skipped[skill_id] = clash
        elif len(chosen) + len(wanted) > max_skills:
            skipped[skill_id] = f"more than {max_skills} skills"
        elif used + cost > max_tokens:
            skipped[skill_id] = f"needs {cost} tokens, {max_tokens - used} left"
        else:
            chosen += wanted
            used += cost
    return {"skills": chosen, "tokens": used, "max_tokens": max_tokens, "skipped": skipped}
