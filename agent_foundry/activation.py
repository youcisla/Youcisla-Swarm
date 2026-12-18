"""Optional activation adapters, compact bootstrap and rollback helpers (S2-04).

Activation is opt-in/configurable: the compact bootstrap honours
``AGENT_FOUNDRY_NO_BOOTSTRAP=1`` and a config switch, hook merging never
duplicates a managed hook or removes third-party hooks, and per-harness action
mappings declare native vs CLI fallback explicitly.
"""

from __future__ import annotations

import copy
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import PlannerConfig
from .planner import rank_skills
from .registry import LayeredSkillRegistry

ACTIVATION_SCHEMA_VERSION = 1
BOOTSTRAP_ENV = "AGENT_FOUNDRY_NO_BOOTSTRAP"
BOOTSTRAP_TOKEN_CEILING_APPROX = 1200
MANAGED_HOOK_MARKER = "hooks/session-start.sh"
GENERIC_REASONING_ID = "generic-reasoning"
ACTION_NAMES = ("discover", "plan", "execute", "verify", "status")


@dataclass(frozen=True)
class ActionMapping:
    action: str
    command: str
    interface: str  # "native" | "cli"
    notes: str = ""


def _cli(action: str) -> ActionMapping:
    commands = {
        "discover": "agent-foundry-runtime plan",
        "plan": "agent-foundry-runtime plan",
        "execute": "agent-foundry-runtime run",
        "verify": "agent-foundry-runtime verify",
        "status": "agent-foundry-runtime status",
    }
    return ActionMapping(action=action, command=commands[action], interface="cli")


HARNESS_ACTION_OVERRIDES: dict[str, dict[str, ActionMapping]] = {
    "claude-code": {
        "discover": ActionMapping("discover", "/skills", "native", "Claude Code skills panel"),
        "plan": ActionMapping("plan", "/plan <prompt>", "native", "Plugin command"),
        "execute": ActionMapping("execute", "/af <prompt>", "native", "Plugin command"),
    },
}

HARNESS_HOOK_COMMANDS: dict[str, str] = {
    "claude-code": 'bash "${CLAUDE_PLUGIN_ROOT}/hooks/session-start.sh"',
}


def action_mappings(harness: str) -> dict[str, ActionMapping]:
    """Return deterministic action mappings; unknown harnesses use CLI fallback."""
    overrides = HARNESS_ACTION_OVERRIDES.get(harness, {})
    return {action: overrides.get(action, _cli(action)) for action in ACTION_NAMES}


def native_actions(harness: str) -> tuple[str, ...]:
    return tuple(
        action
        for action, mapping in action_mappings(harness).items()
        if mapping.interface == "native"
    )


def bootstrap_enabled(
    config: Mapping[str, Any] | None = None, env: Mapping[str, str] | None = None
) -> bool:
    """Config/env switch for rollback; env opt-out always wins."""
    environment = os.environ if env is None else env
    if environment.get(BOOTSTRAP_ENV) == "1":
        return False
    if config is not None:
        activation = config.get("activation")
        if isinstance(activation, Mapping) and activation.get("bootstrap") is False:
            return False
        if config.get("bootstrap_enabled") is False:
            return False
    return True


def bootstrap_text(root: str | Path, *, mode: str = "compact") -> str:
    """Render the optional compact/full bootstrap wrapper from committed indexes."""
    root = Path(root)
    filename = "hooks/skill-index-full.txt" if mode == "full" else "hooks/skill-index.txt"
    index_path = root / filename
    if not index_path.is_file():
        raise FileNotFoundError(f"activation index missing: {index_path}")
    body = index_path.read_text(encoding="utf-8")
    return (
        "<agent-foundry>\n"
        "Agent Foundry skills are listed below. Routing guidance: scan this index and\n"
        "load at most the one or two skill bodies whose trigger matches the task. Prefer\n"
        "loading none over a weak match; do not load a skill just because it exists.\n"
        f"{body}\n"
        "</agent-foundry>\n"
    )


def approximate_tokens(text: str) -> int:
    return max(0, (len(text.encode("utf-8")) + 3) // 4)


def is_managed_hook(entry: Any) -> bool:
    if not isinstance(entry, Mapping):
        return False
    if entry.get("agent_foundry_managed") is True:
        return True
    command = entry.get("command")
    return isinstance(command, str) and MANAGED_HOOK_MARKER in command


def _contains_managed_hook(settings: Mapping[str, Any], event: str, command: str) -> bool:
    hooks = settings.get("hooks")
    if not isinstance(hooks, Mapping):
        return False
    entries = hooks.get(event)
    if not isinstance(entries, list):
        return False
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        if is_managed_hook(entry) and entry.get("command") == command:
            return True
        nested = entry.get("hooks")
        if isinstance(nested, list):
            for child in nested:
                if (
                    isinstance(child, Mapping)
                    and is_managed_hook(child)
                    and child.get("command") == command
                ):
                    return True
    return False


def merge_hook_settings(
    settings: Mapping[str, Any] | None,
    *,
    harness: str,
    event: str = "SessionStart",
    command: str | None = None,
) -> tuple[dict[str, Any], bool]:
    """Return (settings, changed) adding one managed SessionStart hook idempotently.

    Third-party hooks are preserved byte-for-byte in structure. Unsupported
    harnesses return the input unchanged.
    """
    updated: dict[str, Any] = copy.deepcopy(dict(settings or {}))
    managed_command = command if command is not None else HARNESS_HOOK_COMMANDS.get(harness)
    if not managed_command:
        return updated, False
    if _contains_managed_hook(updated, event, managed_command):
        return updated, False
    hooks = updated.get("hooks")
    if hooks is None:
        hooks = {}
        updated["hooks"] = hooks
    if not isinstance(hooks, dict):
        raise ValueError("settings.hooks must be an object")
    entries = hooks.get(event)
    if entries is None:
        entries = []
        hooks[event] = entries
    if not isinstance(entries, list):
        raise ValueError(f"settings.hooks.{event} must be a list")
    entries.append(
        {
            "matcher": "startup|clear|compact",
            "agent_foundry_managed": True,
            "hooks": [
                {
                    "type": "command",
                    "command": managed_command,
                    "agent_foundry_managed": True,
                }
            ],
        }
    )
    return updated, True


def remove_managed_hooks(
    settings: Mapping[str, Any] | None, *, event: str = "SessionStart"
) -> tuple[dict[str, Any], int]:
    """Remove only managed hook entries, preserving third-party hooks."""
    updated: dict[str, Any] = copy.deepcopy(dict(settings or {}))
    hooks = updated.get("hooks")
    if not isinstance(hooks, dict):
        return updated, 0
    entries = hooks.get(event)
    if not isinstance(entries, list):
        return updated, 0
    removed = 0
    kept: list[Any] = []
    for entry in entries:
        if is_managed_hook(entry):
            removed += 1
            continue
        if isinstance(entry, Mapping) and isinstance(entry.get("hooks"), list):
            children = entry["hooks"]
            remaining = [child for child in children if not is_managed_hook(child)]
            if len(remaining) != len(children):
                removed += len(children) - len(remaining)
                if not remaining:
                    continue
                new_entry = copy.deepcopy(dict(entry))
                new_entry["hooks"] = remaining
                kept.append(new_entry)
                continue
        kept.append(entry)
    if kept:
        hooks[event] = kept
    else:
        hooks.pop(event, None)
    if not hooks:
        updated.pop("hooks", None)
    return updated, removed


@dataclass(frozen=True)
class ActivationSelection:
    skill_id: str
    qualified_id: str
    score: float
    body_available: bool
    body_chars: int


def activation_plan(
    prompt: str,
    registry: LayeredSkillRegistry,
    *,
    max_skills: int = 2,
    metadata_budget_tokens: int = 2500,
) -> dict[str, Any]:
    """Select at most ``max_skills`` bodies for a natural prompt (weak match -> none)."""
    if max_skills < 0:
        raise ValueError("max_skills must be non-negative")
    index = registry.to_index()
    ranked = (
        rank_skills(
            prompt,
            index,
            PlannerConfig(semantic_enabled=False, rerank_enabled=False),
        )
        if max_skills > 0
        else []
    )
    selected: list[ActivationSelection] = []
    for result in ranked:
        if result.skill_id == GENERIC_REASONING_ID:
            continue
        if result.score <= 0:
            continue
        resolved = registry.resolve(result.skill_id)
        if resolved is None:
            continue
        body_available = False
        body_chars = 0
        try:
            body = registry.get_body(resolved.qualified_id)
            body_available = bool(body.strip())
            body_chars = len(body)
        except (OSError, KeyError):
            body_available = False
        selected.append(
            ActivationSelection(
                skill_id=resolved.skill_id,
                qualified_id=resolved.qualified_id,
                score=float(result.score),
                body_available=body_available,
                body_chars=body_chars,
            )
        )
        if len(selected) >= max_skills:
            break
    metadata_bytes = sum(
        len(skill.name.encode("utf-8")) + len(skill.description.encode("utf-8")) + 2
        for skill in index.skills
    )
    return {
        "schema_version": ACTIVATION_SCHEMA_VERSION,
        "selected": [selection.__dict__ for selection in selected],
        "metadata_tokens_estimate": max(0, (metadata_bytes + 3) // 4),
        "within_metadata_budget": max(0, (metadata_bytes + 3) // 4) <= metadata_budget_tokens,
    }
