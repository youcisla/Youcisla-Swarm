"""MCP tools about the current project. Off unless `core.mcp_project_tools` is on.

They read files and approved notes, call no model and change nothing. Each tool
costs tokens in every session, so a person turns them on.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .config import Config
    from .models import SkillIndex

MAX_TOKENS = 20_000


def _tool(
    name: str, title: str, description: str, properties: dict, required: list[str]
) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "annotations": {
            "title": title,
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    }


PROJECT_TOOLS = [
    _tool(
        "code_search",
        "Search code",
        "Use when: you need to know where a name is defined or used, what a file contains, or "
        "which files fit a topic, without reading whole files. Do not use when: searching plain "
        "text. Returns: paths and line numbers, matched by name, not by type.",
        {
            "action": {
                "type": "string",
                "enum": ["find", "source", "uses", "outline", "map"],
                "description": "find or source: a definition. uses: where a name is used. "
                "outline: one file. map: files for some words",
            },
            "query": {"type": "string", "description": "A name, a file path, or words for map"},
            "max_tokens": {"type": "integer", "default": 1500},
        },
        ["action", "query"],
    ),
    _tool(
        "task_advice",
        "Task advice",
        "Use when: starting a task and unsure how much planning or which skills it needs. Do not "
        "use when: the approach is clear. Returns: size, risk and unclear points by simple word "
        "rules, advice, and a small set of skills that fit together.",
        {"prompt": {"type": "string"}},
        ["prompt"],
    ),
    _tool(
        "project_notes",
        "Project notes",
        "Use when: earlier decisions or facts about this project may matter. Do not use when: the "
        "answer is in the code. Returns: notes a person approved that share words with the prompt, "
        "each with its source.",
        {"prompt": {"type": "string"}},
        ["prompt"],
    ),
]
NAMES = frozenset(tool["name"] for tool in PROJECT_TOOLS)


def code_answer(root: Path, action: str, query: str, max_tokens: int = 1500) -> str:
    from . import codesearch
    from .context import repo_map

    max_tokens = max(100, min(max_tokens, MAX_TOKENS))
    if action in ("find", "source"):
        return codesearch.find_text(root, query, source=action == "source", max_tokens=max_tokens)
    if action == "uses":
        return codesearch.uses_text(root, query, max_tokens=max_tokens)
    if action == "outline":
        return codesearch.outline_text(root, query, max_tokens=max_tokens)
    return repo_map(root, query, max_tokens) or "No matching files."


def call(
    name: str,
    arguments: dict[str, Any],
    *,
    cfg: Config,
    db_path: Path,
    root: Path,
    load_index: Callable[[], SkillIndex],
) -> dict[str, Any]:
    if name == "code_search":
        answer = code_answer(
            root,
            str(arguments["action"]),
            str(arguments["query"]),
            int(arguments.get("max_tokens", 1500)),
        )
        return {"answer": answer}
    prompt = str(arguments["prompt"])
    if name == "task_advice":
        from .assessment import STRATEGIES, assess
        from .composition import compose
        from .planner import rank_skills

        found = assess(prompt)
        index = load_index()
        chosen = compose(prompt, index, rank_skills(prompt, index, cfg.planner))
        return {
            **found.to_dict(),
            "advice": STRATEGIES[found.strategy],
            "skills": chosen["skills"],
            "skill_tokens": chosen["tokens"],
        }
    if not cfg.memory.enabled:
        return {"notes": [], "message": "Project notes are off (memory.enabled)."}
    from . import memory
    from .logging_db import current_project_id

    notes = memory.relevant(
        db_path,
        current_project_id(None),
        prompt,
        max_tokens=cfg.memory.max_tokens,
        min_confidence=cfg.memory.min_confidence,
    )
    return {"notes": [{key: note[key] for key in ("id", "text", "source")} for note in notes]}
