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

from . import catalog
from .config import PlannerConfig
from .planner import rank_skills
from .registry import LayeredSkillRegistry

ACTIVATION_SCHEMA_VERSION = 1
BOOTSTRAP_ENV = "AGENT_FOUNDRY_NO_BOOTSTRAP"
BOOTSTRAP_TOKEN_CEILING_APPROX = 1200
MANAGED_HOOK_COMMAND = 'bash "${CLAUDE_PLUGIN_ROOT}/hooks/session-start.sh"'
MANAGED_HOOK_MARKER = MANAGED_HOOK_COMMAND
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
        "discover": ActionMapping(
            "discover", "/skills", "native", "Claude Code skills panel command"
        ),
    },
}

HARNESS_HOOK_COMMANDS: dict[str, str] = {
    "claude-code": MANAGED_HOOK_COMMAND,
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


def bootstrap_text(
    root: str | Path, *, mode: str = "compact", max_tokens: int | None = None
) -> str:
    """Render the optional compact/full bootstrap wrapper from committed indexes."""
    root = Path(root)
    filename = "hooks/skill-index-full.txt" if mode == "full" else "hooks/skill-index.txt"
    index_path = root / filename
    if not index_path.is_file():
        raise FileNotFoundError(f"activation index missing: {index_path}")
    body = index_path.read_text(encoding="utf-8")
    rendered = (
        "<agent-foundry>\n"
        "Agent Foundry skills are listed below. Routing guidance: scan this index and\n"
        "load at most the one or two skill bodies whose trigger matches the task. Prefer\n"
        "loading none over a weak match; do not load a skill just because it exists.\n"
        f"{body}\n"
        "</agent-foundry>\n"
    )
    ceiling = (
        max_tokens
        if max_tokens is not None
        else (BOOTSTRAP_TOKEN_CEILING_APPROX if mode == "compact" else None)
    )
    if ceiling is not None and approximate_tokens(rendered) > ceiling:
        raise ValueError(
            f"activation bootstrap exceeds {ceiling} approximate tokens "
            f"({approximate_tokens(rendered)})"
        )
    return rendered


def approximate_tokens(text: str) -> int:
    return max(0, (len(text.encode("utf-8")) + 3) // 4)


def is_managed_hook(entry: Any) -> bool:
    """True only for command entries this activation helper owns."""
    if not isinstance(entry, Mapping):
        return False
    command = entry.get("command")
    if not isinstance(command, str):
        return False
    if entry.get("agent_foundry_managed") is True:
        return True
    return command == MANAGED_HOOK_COMMAND


def _find_managed_slot(
    settings: Mapping[str, Any], event: str
) -> tuple[dict[str, Any], str] | None:
    hooks = settings.get("hooks")
    if not isinstance(hooks, Mapping):
        return None
    entries = hooks.get(event)
    if not isinstance(entries, list):
        return None
    for entry in entries:
        if isinstance(entry, Mapping):
            nested = entry.get("hooks")
            if isinstance(nested, list):
                for child in nested:
                    if isinstance(child, dict) and is_managed_hook(child):
                        return child, "child"
        if isinstance(entry, dict) and is_managed_hook(entry):
            return entry, "entry"
    return None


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
    slot = _find_managed_slot(updated, event)
    if slot is not None:
        entry = slot[0]
        if entry.get("command") == managed_command:
            return updated, False
        entry["command"] = managed_command
        entry["agent_foundry_managed"] = True
        return updated, True
    if harness == "cursor":
        entries.append(
            {
                "event": event,
                "command": managed_command,
                "description": "Agent Foundry optional bootstrap",
                "agent_foundry_managed": True,
            }
        )
    else:
        entries.append(
            {
                "matcher": "startup|clear|compact",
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
    body: str = ""


def activation_plan(
    prompt: str,
    registry: LayeredSkillRegistry,
    *,
    max_skills: int = 2,
    metadata_budget_tokens: int = 2500,
    min_score: float = 0.15,
) -> dict[str, Any]:
    """Select at most ``max_skills`` verified skill bodies for a natural prompt.

    Weak matches below ``min_score`` and the generic fallback are omitted. If
    metadata overhead exceeds the budget, no bodies are selected (fail closed).
    """
    if max_skills < 0:
        raise ValueError("max_skills must be non-negative")
    index = registry.to_index()
    metadata_bytes = sum(
        len(skill.name.encode("utf-8")) + len(skill.description.encode("utf-8")) + 2
        for skill in index.skills
    )
    metadata_tokens = max(0, (metadata_bytes + 3) // 4)
    if metadata_tokens > metadata_budget_tokens:
        return {
            "schema_version": ACTIVATION_SCHEMA_VERSION,
            "selected": [],
            "metadata_tokens_estimate": metadata_tokens,
            "within_metadata_budget": False,
            "blocked_reason": "metadata_budget",
        }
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
        if result.skill_id == GENERIC_REASONING_ID or result.score < min_score:
            continue
        resolved = registry.resolve(result.skill_id)
        if resolved is None:
            continue
        body_available = False
        body_text = ""
        try:
            raw = registry.get_body(resolved.qualified_id)
            _frontmatter, body_text = catalog.parse_document(raw)
            body_available = bool(body_text.strip())
        except (OSError, KeyError):
            body_available = False
            body_text = ""
        selected.append(
            ActivationSelection(
                skill_id=resolved.skill_id,
                qualified_id=resolved.qualified_id,
                score=float(result.score),
                body_available=body_available,
                body_chars=len(body_text.strip()),
                body=body_text if body_available else "",
            )
        )
        if len(selected) >= max_skills:
            break
    return {
        "schema_version": ACTIVATION_SCHEMA_VERSION,
        "selected": [selection.__dict__ for selection in selected],
        "metadata_tokens_estimate": metadata_tokens,
        "within_metadata_budget": True,
    }
