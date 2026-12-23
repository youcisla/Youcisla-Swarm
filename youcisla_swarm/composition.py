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
from .skill_facts import (
    EFFECTS,
    left_out,
    missing_prerequisites,
    prerequisite_problem,
    rule_problem,
)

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
        found += [
            f"{skill.id}: requires {other}, which is {skills[other].status}"
            for other in skill.requires
            if other in skills and skills[other].status != "active"
        ]
        found += [f"{skill.id}: {problem}" for problem in _own_problems(skill, skills)]
    return found


def _own_problems(skill: SkillManifest, skills: dict[str, SkillManifest]) -> list[str]:
    found = [prerequisite_problem(entry) for entry in skill.prerequisites]
    found += [rule_problem(rule) for rule in (*skill.avoid_when, *skill.only_with)]
    if skill.replaced_by:
        replacement = skills.get(skill.replaced_by)
        if skill.status != "deprecated":
            found.append("replaced_by is only for a deprecated skill")
        if replacement is None:
            found.append(f"replaced by unknown skill {skill.replaced_by!r}")
        elif replacement.status != "active":
            found.append(f"replaced by {skill.replaced_by}, which is {replacement.status}")
    return [problem for problem in found if problem]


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
    # Naming the ruled-out skills explains a choice that otherwise looks like a miss.
    skipped = {
        skill_id: reason
        for skill_id, reason in left_out(prompt, index.skills).items()
        if skills[skill_id].avoid_when or skills[skill_id].replaced_by
    }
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
        missing = [entry for s in wanted for entry in missing_prerequisites(skills[s])]
        if clash:
            skipped[skill_id] = clash
        elif missing:
            skipped[skill_id] = "not available here: " + ", ".join(missing)
        elif len(chosen) + len(wanted) > max_skills:
            skipped[skill_id] = f"more than {max_skills} skills"
        elif used + cost > max_tokens:
            skipped[skill_id] = f"needs {cost} tokens, {max_tokens - used} left"
        else:
            chosen += wanted
            used += cost
    declared = {effect for skill_id in chosen for effect in skills[skill_id].effects}
    return {
        "skills": chosen,
        "tokens": used,
        "max_tokens": max_tokens,
        "effects": [effect for effect in EFFECTS if effect in declared],
        "skipped": skipped,
    }
