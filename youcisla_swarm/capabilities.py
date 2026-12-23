"""What each host can do with this project, and what was actually checked.

`installed` is what the installer writes for a host. `verified` says how far
that was tested. Installing files says nothing about whether the host loads
them, so a host without a real load test is never called verified.

A connected MCP client describes itself during `initialize`. That is the only
live capability negotiation: host names never switch features on.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

#: Installer layout is covered by `scripts/test-install.js` for every host.
FILES_TESTED = "files"
#: What this project ships for a host. Its MCP server works with any MCP client.
FEATURES = ("skills", "rules", "commands", "hooks", "agents")

HOSTS: dict[str, dict[str, Any]] = {
    "claude-code": {
        "label": "Claude Code",
        "skills": "native",
        "hooks": "plugin",
        "agents": "plugin",
        "note": "The installer copies skills; hooks and agents need the plugin.",
    },
    "claude-project": {
        "label": "Claude Code (one project)",
        "skills": "native",
    },
    "codex": {
        "label": "Codex CLI",
        "skills": "native",
        "rules": "AGENTS.md",
    },
    "cursor": {
        "label": "Cursor",
        "skills": "native",
        "rules": "2 rule files",
        "hooks": "hooks.json",
    },
    "hermes": {"label": "Hermes", "skills": "native"},
    "gemini-cli": {
        "label": "Gemini CLI / Antigravity CLI",
        "skills": "native",
        "rules": "extension context file, added with `gemini extensions install`",
    },
    "opencode": {"label": "OpenCode", "skills": "native", "rules": "2 instruction files"},
    "antigravity": {"label": "Antigravity", "skills": "native", "rules": "1 rule file"},
    "codebuddy": {"label": "CodeBuddy", "skills": "native", "commands": "installed"},
    "joycode": {"label": "JoyCode", "skills": "native", "commands": "installed"},
    "qwen": {"label": "Qwen Code", "skills": "native"},
    "kimi": {"label": "Kimi CLI", "skills": "native"},
    "openclaw": {"label": "OpenClaw", "skills": "native"},
    "zed": {"label": "Zed", "skills": "native"},
}


def host(name: str) -> dict[str, Any]:
    """One host's descriptor. A feature we ship nothing for is `not provided`."""
    known = HOSTS.get(name, {})
    return {
        "host": name,
        "label": known.get("label", name),
        "features": {feature: known.get(feature, "not provided") for feature in FEATURES},
        "verified": FILES_TESTED if known else "none",
        "note": known.get("note", ""),
    }


def describe_client(params: Mapping[str, Any]) -> dict[str, Any]:
    """What an MCP client said about itself. Anything missing counts as absent."""
    info = params.get("clientInfo")
    info = info if isinstance(info, Mapping) else {}
    offered = params.get("capabilities")
    offered = offered if isinstance(offered, Mapping) else {}
    return {
        "name": str(info.get("name") or "unknown")[:100],
        "version": str(info.get("version") or "unknown")[:100],
        "protocol": str(params.get("protocolVersion") or "unknown")[:40],
        "capabilities": sorted(str(name)[:60] for name in offered)[:20],
    }
