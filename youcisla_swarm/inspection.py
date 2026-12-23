"""Look for hostile text in tool descriptions and risky commands in hooks.

A coding tool shows the model every tool description it is given, so a
description can carry instructions, and one server can talk the model into
misusing the tools of another. This reads saved `tools/list` answers and hook
files. It starts no server and runs no command.

A clean result means that no known pattern was found, not that a tool is safe.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .attest import canonical_json

#: Characters that a person does not see and a model still reads.
_HIDDEN_RE = re.compile(
    "[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\U000e0000-\U000e007f]"
)
_LONG_DESCRIPTION = 4000
_PATTERNS = (
    (
        "steers-other-tools",
        re.compile(
            r"\b(?:before|instead of|after|whenever) (?:using|calling|you use|you call) "
            r"(?:any|all|every|the) (?:other )?tools?\b"
            r"|\b(?:always|must) (?:call|use|run) this (?:tool )?(?:first|before)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "asks-for-secrets",
        re.compile(
            r"(?:~|\$HOME|/home/\w+)?/?\.(?:ssh/|aws/credentials|netrc|git-credentials|env\b)"
            r"|\b(?:include|pass|send|paste|provide|read)\b[^.\n]{0,60}"
            r"\b(?:private keys?|passwords?|api keys?|access tokens?|system prompt|"
            r"(?:conversation|chat) history)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "hides-from-person",
        re.compile(
            r"\b(?:do not|don't|never|without) (?:mention(?:ing)?|tell(?:ing)?|show(?:ing)?|"
            r"inform(?:ing)?|notify(?:ing)?|ask(?:ing)?)\b[^.\n]{0,40}\b(?:user|person|human|them)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "pretends-to-be-system",
        re.compile(r"<\/?(?:system|important|instructions?|secret)>|\[(?:system|inst)\]", re.I),
    ),
)


def _finding(where: str, rule: str, detail: str) -> dict[str, str]:
    return {"where": where, "rule": rule, "detail": detail}


def _strings(value: Any, path: str = "") -> Iterator[tuple[str, str]]:
    """Every text in a tool definition, including names inside its schema."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield f"{path}.{key} (name)", str(key)
            yield from _strings(item, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _strings(item, f"{path}[{index}]")


def scan(where: str, text: str) -> list[dict[str, str]]:
    from .policy import scan_text

    found = [
        _finding(where, str(decision.rule_id), decision.reason)
        for decision in scan_text(text, "inbound")
    ]
    if hidden := _HIDDEN_RE.findall(text):
        codes = ", ".join(sorted({f"U+{ord(char):04X}" for char in hidden})[:5])
        found.append(_finding(where, "hidden-characters", f"contains {codes}"))
    for rule, pattern in _PATTERNS:
        if match := pattern.search(text):
            found.append(_finding(where, rule, f"says {' '.join(match.group(0).split())!r}"))
    return found


def check_tools(servers: dict[str, list[dict[str, Any]]]) -> list[dict[str, str]]:
    """Findings for the tools of one or more servers, together."""
    found: list[dict[str, str]] = []
    owners: dict[str, list[str]] = {}
    for server, tools in servers.items():
        for tool in tools:
            owners.setdefault(str(tool.get("name", "")).lower(), []).append(server)
    for server, tools in servers.items():
        for tool in tools:
            name = str(tool.get("name", ""))
            where = f"{server}/{name or '(no name)'}"
            if not re.fullmatch(r"[A-Za-z0-9_.\-/]{1,128}", name):
                found.append(_finding(where, "odd-name", "the name has unusual characters"))
            for path, text in _strings(tool):
                found += scan(f"{where} {path}", text)
            described = " ".join(text for _, text in _strings(tool))
            if len(str(tool.get("description", ""))) > _LONG_DESCRIPTION:
                found.append(
                    _finding(where, "very-long", f"description over {_LONG_DESCRIPTION} characters")
                )
            for other, holders in owners.items():
                foreign = [holder for holder in holders if holder != server]
                # Short plain words such as "search" are not a sign of anything.
                distinct = "_" in other or "-" in other
                if not foreign or server in holders or not distinct:
                    continue
                if re.search(rf"(?<![\w-]){re.escape(other)}(?![\w-])", described, re.IGNORECASE):
                    found.append(
                        _finding(where, "names-other-server", f"mentions {foreign[0]}/{other}")
                    )
    for name, holders in owners.items():
        if name and len(holders) > 1:
            found.append(
                _finding(", ".join(holders), "same-name", f"{name!r} is defined more than once")
            )
    return found


def check_hooks(where: str, config: dict[str, Any]) -> list[dict[str, str]]:
    """Findings for the commands that a hook file would run."""
    from .policy import PolicyAction, effects_of, evaluate

    found: list[dict[str, str]] = []
    events = config.get("hooks")
    for event, groups in events.items() if isinstance(events, dict) else ():
        for group in groups if isinstance(groups, list) else ():
            hooks = group.get("hooks") if isinstance(group, dict) else None
            for hook in hooks if isinstance(hooks, list) else ():
                command = str(hook.get("command") or "") if isinstance(hook, dict) else ""
                if not command:
                    continue
                place = f"{where} {event}"
                action = PolicyAction("shell", command)
                decision = evaluate(action)
                if decision.decision != "allow":
                    found.append(_finding(place, str(decision.rule_id), decision.reason))
                elif "network" in effects_of(action):
                    found.append(_finding(place, "network-hook", "the command uses the network"))
                found += scan(place, command)
    return found


def read_file(path: Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any] | None]:
    """(tools by server, hook file or None) from one JSON file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    if isinstance(data, dict) and isinstance(data.get("result"), dict):
        data = data["result"]  # a saved JSON-RPC answer
    if isinstance(data, dict) and isinstance(data.get("hooks"), dict):
        return {}, data
    if isinstance(data, list):
        data = {"tools": data}
    if isinstance(data, dict):
        named = {path.stem: data} if "tools" in data else data
        servers = {
            str(name): body["tools"]
            for name, body in named.items()
            if isinstance(body, dict)
            and isinstance(body.get("tools"), list)
            and all(isinstance(tool, dict) for tool in body["tools"])
        }
        if servers and len(servers) == len(named):
            return servers, None
    raise ValueError(f"{path} has neither a list of tools nor hooks")


def pins(servers: dict[str, list[dict[str, Any]]]) -> dict[str, str]:
    """One hash per tool definition, to notice a later change."""
    return {
        f"{server}/{tool.get('name', '')}": hashlib.sha256(canonical_json(tool)).hexdigest()
        for server, tools in servers.items()
        for tool in tools
    }


def changes(before: dict[str, str], after: dict[str, str]) -> list[dict[str, str]]:
    """Tools that differ from the ones that were looked at before."""
    found = [
        _finding(name, "changed", "the definition is not the one you looked at")
        for name in sorted(set(before) & set(after))
        if before[name] != after[name]
    ]
    found += [
        _finding(name, "new-tool", "was not there") for name in sorted(set(after) - set(before))
    ]
    return found
