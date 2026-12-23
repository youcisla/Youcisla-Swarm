"""What a skill declares about itself, and what is known about it.

Effects are advice for the reader. They grant nothing: `policy.py`, `scope.py`
and the coding tool still decide what may happen.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from functools import lru_cache
from pathlib import Path

from .lexical import stems
from .models import SkillIndex, SkillManifest

#: What following a skill can make an agent do, in the order it is shown.
EFFECTS = {
    "read": "reads files",
    "write": "changes files",
    "run": "runs commands",
    "network": "uses the network",
    "spend": "makes paid calls",
}
#: Declared by a skill that only gives advice.
NO_EFFECT = "none"

MATURITY = {
    "verified": "a scored run with and without the skill found it better",
    "core": "in the default set, structure and routing checked, no scored run yet",
    "experimental": "no proof yet that this text helps",
    "deprecated": "kept for old references only",
}

_PREREQUISITE_KINDS = ("command", "env", "mcp", "os", "runtime")
_OS_NAMES = {"linux": "linux", "macos": "darwin", "windows": "win32"}


def describe_effects(skill: SkillManifest) -> str:
    if not skill.effects:
        return "not declared"
    return ", ".join(EFFECTS.get(name, name) for name in skill.effects if name != NO_EFFECT) or (
        "advice only"
    )


# ----- phrases that rule a skill in or out -----


def phrase_matches(rule: str, prompt: str) -> bool:
    """True when every part of `rule` is in the prompt. Parts are joined by " + ".

    The words of a part must stand next to each other. Word endings are folded,
    so "memory leak" also finds "memory leaks".
    """
    text = f" {' '.join(stems(prompt))} "
    parts = [stems(part) for part in rule.split(" + ")]
    return all(part and f" {' '.join(part)} " in text for part in parts)


def rule_problem(rule: str) -> str | None:
    if all(stems(part) for part in rule.split(" + ")):
        return None
    return f"{rule!r} has a part without words"


def _names(skill: SkillManifest, prompt: str) -> bool:
    return bool(skill.name) and skill.name.lower() in prompt.lower()


def left_out(prompt: str, skills: list[SkillManifest]) -> dict[str, str]:
    """Skills the router must not pick for this prompt, with the reason.

    A prompt that names a skill always gets it.
    """
    known = {skill.id: skill for skill in skills}
    found: dict[str, str] = {}
    for skill in skills:
        if skill.is_fallback or _names(skill, prompt):
            continue
        hit = next((rule for rule in skill.avoid_when if phrase_matches(rule, prompt)), None)
        replacement = known.get(skill.replaced_by)
        if hit:
            found[skill.id] = f"not meant for {hit!r}"
        elif skill.only_with and not any(phrase_matches(r, prompt) for r in skill.only_with):
            found[skill.id] = "needs one of: " + "; ".join(skill.only_with)
        elif skill.status == "deprecated" and replacement and replacement.status == "active":
            found[skill.id] = f"replaced by {skill.replaced_by}"
        elif skill.status == "inactive":
            found[skill.id] = "still a draft"
    return found


# ----- prerequisites -----


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", text)[:3])


def prerequisite_problem(entry: str) -> str | None:
    """A mistake in a declaration, or None. Free text without a kind is allowed."""
    kind, colon, value = entry.partition(":")
    if not colon or " " in kind:
        return None
    if kind not in _PREREQUISITE_KINDS:
        return f"{entry!r}: unknown kind, use one of {', '.join(_PREREQUISITE_KINDS)}"
    if not value.strip():
        return f"{entry!r} names nothing"
    if kind == "os" and not set(value.split("|")) <= set(_OS_NAMES):
        return f"{entry!r}: use {', '.join(_OS_NAMES)}"
    if kind == "runtime" and not _version(value):
        return f"{entry!r} needs a version number"
    return None


def check_prerequisite(entry: str) -> str:
    """`met`, `missing`, or `unknown` when this machine cannot tell."""
    kind, colon, value = entry.partition(":")
    if not colon or prerequisite_problem(entry):
        return "unknown"
    options = value.strip().split("|")
    if kind == "command":
        return "met" if any(shutil.which(name) for name in options) else "missing"
    if kind == "env":
        return "met" if any(os.environ.get(name) for name in options) else "missing"
    if kind == "os":
        return "met" if any(sys.platform == _OS_NAMES[name] for name in options) else "missing"
    if kind == "runtime":
        from . import __version__

        return "met" if _version(__version__) >= _version(value) else "missing"
    return "unknown"


def missing_prerequisites(skill: SkillManifest) -> list[str]:
    return [entry for entry in skill.prerequisites if check_prerequisite(entry) == "missing"]


# ----- maturity -----


@lru_cache(maxsize=1)
def _evidence() -> dict[str, dict[str, str]]:
    path = Path(__file__).with_name("skill_evidence.json")
    return json.loads(path.read_text(encoding="utf-8"))["skills"]


def maturity(skill: SkillManifest) -> str:
    """The level earned by this exact text. An edited or replaced skill starts again."""
    if skill.status == "deprecated":
        return "deprecated"
    record = _evidence().get(skill.id)
    if skill.status != "active" or not record or record["sha256"] != skill.sha256:
        return "experimental"
    return record["maturity"]


# ----- names -----


def qualified_id(skill: SkillManifest) -> str:
    return f"{skill.layer}:{skill.id}"


def find(index: SkillIndex, name: str) -> SkillManifest:
    """The skill called `name`, or `layer:name` to insist on where it comes from."""
    layer, colon, skill_id = name.rpartition(":")
    for skill in index.skills:
        if skill.id != skill_id or skill.is_fallback:
            continue
        if colon and skill.layer != layer:
            raise LookupError(f"{skill_id} in use comes from {skill.layer}, not from {layer}")
        return skill
    raise LookupError(f"no skill is called {skill_id!r}")
