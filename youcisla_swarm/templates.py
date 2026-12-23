"""Workflow files built from a task.

The first look at the task picks the form, and the form names the roles. Steps
marked optional are left out when the task is not risky or when the expected
cost is over the limit. The result is a file to read and change: nothing runs.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from .assessment import assess
from .config import Config
from .models import SkillIndex
from .workflow import ROLES, SPEC_VERSION, WorkflowError, parse

TASK = "{{task}}"
_FAILED = {"kind": "regex", "value": r"VERDICT:\W*fail\b"}
#: Rough size of one answer and of the text a step adds, for the cost estimate.
_ANSWER_TOKENS = 1500
_STEP_TOKENS = 300

#: `_optional` steps can be left out. `_skill` is used when it is installed.
TEMPLATES: dict[str, dict[str, Any]] = {
    "implementation": {
        "about": "Plan, do, review, then look for security and test gaps",
        "steps": [
            {
                "id": "plan",
                "role": "advisor",
                "_skill": "plan-before-code",
                "prompt": f"{TASK}\n\nWrite a short plan: the steps, what could go wrong, and how "
                "to see that it worked. Do not do the work yet.",
            },
            {
                "id": "work",
                "needs": ["plan"],
                "_skill": "*",
                "prompt": f"{TASK}\n\nFollow the plan.",
            },
            {
                "id": "review",
                "role": "reviewer",
                "needs": ["plan", "work"],
                "revises": "work",
                "prompt": f"The task was: {TASK}\n\nCheck the work against the task and the plan.",
            },
            {
                "id": "security",
                "role": "security",
                "needs": ["work", "review"],
                "_optional": "risk",
                "prompt": f"The task was: {TASK}\n\nCheck the work for security problems.",
            },
            {
                "id": "tests",
                "role": "tester",
                "needs": ["work", "review"],
                "_optional": "size",
                "prompt": f"The task was: {TASK}\n\nSay how to test the work.",
            },
            {
                "id": "secure",
                "needs": ["work", "security"],
                "when": {"step": "security", "check": _FAILED},
                "_optional": "risk",
                "prompt": f"The task was: {TASK}\n\nRepair the security problems. Return the whole "
                "corrected work.",
            },
        ],
    },
    "review": {
        "about": "Several specialists look at the same thing, then one combined answer",
        "max_parallel": 3,
        "steps": [
            {
                "id": "quality",
                "role": "reviewer",
                "accept": {"kind": "regex", "value": r"VERDICT:"},
                "prompt": f"{TASK}\n\nLook for mistakes and missing parts.",
            },
            {
                "id": "security",
                "role": "security",
                "_optional": "risk",
                "prompt": f"{TASK}\n\nLook for security problems.",
            },
            {
                "id": "performance",
                "role": "performance",
                "_optional": "size",
                "prompt": f"{TASK}\n\nLook for speed and cost problems.",
            },
            {
                "id": "summary",
                "role": "coordinator",
                "needs": ["quality", "security", "performance"],
                "prompt": f"{TASK}\n\nList the findings by importance. Merge duplicates.",
            },
        ],
    },
    "research": {
        "about": "Collect, question the result, then recommend",
        "steps": [
            {
                "id": "collect",
                "role": "researcher",
                "_skill": "landscape-first",
                "prompt": f"{TASK}\n\nList the options and what is known about each.",
            },
            {
                "id": "question",
                "role": "researcher",
                "needs": ["collect"],
                "_optional": "size",
                "prompt": f"{TASK}\n\nName what the first answer missed or only assumed.",
            },
            {
                "id": "recommend",
                "role": "coordinator",
                "needs": ["collect", "question"],
                "prompt": f"{TASK}\n\nRecommend one option, with the main risk and what to check.",
            },
        ],
    },
    "ops": {
        "about": "Write a runbook with a way back, and have it checked",
        "steps": [
            {
                "id": "plan",
                "role": "advisor",
                "_skill": "plan-then-act",
                "prompt": f"{TASK}\n\nName what is affected, what can go wrong, and what has to be "
                "backed up first.",
            },
            {
                "id": "runbook",
                "needs": ["plan"],
                "_skill": "*",
                "prompt": f"{TASK}\n\nWrite the exact steps in order. After each one, say how to "
                "check it and how to undo it.",
            },
            {
                "id": "review",
                "role": "reviewer",
                "needs": ["plan", "runbook"],
                "revises": "runbook",
                "prompt": f"The task was: {TASK}\n\nFail the runbook when a step cannot be checked "
                "or undone and does not say so.",
            },
            {
                "id": "security",
                "role": "security",
                "needs": ["runbook", "review"],
                "_optional": "risk",
                "prompt": f"The task was: {TASK}\n\nCheck the runbook for security problems.",
            },
        ],
    },
}


def _fill(value: Any, task: str) -> Any:
    if isinstance(value, str):
        return value.replace(TASK, task)
    if isinstance(value, list):
        return [_fill(item, task) for item in value]
    if isinstance(value, dict):
        return {key: _fill(item, task) for key, item in value.items()}
    return value


def _without(steps: list[dict], dropped: set[str]) -> list[dict]:
    """Remove steps, and those that exist only because of them."""
    dropped = dropped | {s["id"] for s in steps if s.get("when", {}).get("step") in dropped}
    kept = [step for step in steps if step["id"] not in dropped]
    for step in kept:
        if "needs" in step:
            step["needs"] = [need for need in step["needs"] if need not in dropped]
    return kept


def expected_cost(raw: dict[str, Any], cfg: Config) -> float | None:
    """List price of every step running once, or None when a price is not known."""
    from .providers import token_cost

    total = 0.0
    for step in raw["steps"]:
        tokens = len(step["prompt"]) // 4 + _STEP_TOKENS
        tokens += _ANSWER_TOKENS * len(step.get("needs", []))
        model = step.get("model") or raw.get("model") or cfg.core.default_llm
        try:
            cost = token_cost(model, tokens, _ANSWER_TOKENS)
        except ValueError:
            cost = None
        if cost is None:
            return None
        total += cost
    return total


def _own_template(path: Path, task: str) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if TASK not in text:
        raise WorkflowError(f"{path} has no {TASK} to put the task in")
    try:
        raw = _fill(json.loads(text), task)
    except json.JSONDecodeError as exc:
        raise WorkflowError(f"{path} is not valid JSON: {exc}") from exc
    parse(raw)
    return raw


def draft(
    task: str,
    cfg: Config,
    index: SkillIndex,
    *,
    template: str | None = None,
    max_cost_usd: float = 0.0,
) -> tuple[dict[str, Any], list[str]]:
    """A workflow for `task`, and notes about how it was put together."""
    if not task.strip():
        raise WorkflowError("the task is empty")
    if template and template not in TEMPLATES:
        path = Path(template)
        if not path.is_file():
            raise WorkflowError(f"no template or file {template!r}. Known: {', '.join(TEMPLATES)}")
        return _own_template(path, task), [f"used {path}"]

    found = assess(task, other_languages=cfg.planner.other_languages)
    name = template or (found.intent if found.intent in TEMPLATES else "research")
    notes = [f"form: {name} ({TEMPLATES[name]['about'].lower()})"]
    if found.strategy == "direct" and not template:
        notes.append("this looks like a small task; `run` does it with one call")
    if found.strategy == "clarify":
        notes.append("the task is unclear; name the file, page or feature first")

    from .planner import rank_skills

    ranked = rank_skills(task, index, cfg.planner)
    best = ranked[0].skill_id if ranked else None
    known = {skill.id for skill in index.skills}
    steps = copy.deepcopy(TEMPLATES[name]["steps"])

    wanted = {"risk": found.risk != "low", "size": found.complexity == "complex"}
    unneeded = {s["id"] for s in steps if not wanted.get(s.get("_optional", ""), True)}
    if unneeded:
        notes.append(f"left out, not needed for this task: {', '.join(sorted(unneeded))}")
    steps = _without(steps, unneeded)

    settings = cfg.adaptive
    optional = [step["id"] for step in steps if step.get("_optional")]
    for step in steps:
        skill = step.pop("_skill", None)
        skill = best if skill == "*" else skill
        if skill in known:
            step["skill"] = skill
        step.pop("_optional", None)
        if settings.enabled and settings.deep_model:
            if found.risk == "high" and step.get("role") in ("advisor", "reviewer", "security"):
                step["model"] = settings.deep_model
            if any(other.get("revises") == step["id"] for other in steps):
                step["escalate"] = settings.deep_model

    raw: dict[str, Any] = {
        "version": SPEC_VERSION,
        "name": " ".join(task.split())[:60],
        "steps": _fill(steps, task),
    }
    if parallel := TEMPLATES[name].get("max_parallel"):
        raw["max_parallel"] = parallel
    if max_cost_usd:
        raw["max_cost_usd"] = max_cost_usd
        cost = expected_cost(raw, cfg)
        # The last optional step is the least important one.
        while cost is not None and cost > max_cost_usd and optional:
            gone = optional.pop()
            if any(step["id"] == gone for step in raw["steps"]):
                raw["steps"] = _without(raw["steps"], {gone})
                notes.append(f"left out to stay under the cost limit: {gone}")
                cost = expected_cost(raw, cfg)
        if cost is None:
            notes.append("no price is known for the model, so a run would stop after one call")
        elif cost > max_cost_usd:
            notes.append(f"about ${cost:.4f} expected, more than the limit; it may stop early")
        else:
            notes.append(f"about ${cost:.4f} expected when every step runs once")
    roles = {step.get("role", "engineer") for step in raw["steps"]}
    notes.append(f"roles: {', '.join(role for role in ROLES if role in roles)}")
    parse(raw)
    return raw, notes
