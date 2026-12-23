"""What each host can do with this project, and what was actually checked.

`features` is what the installer writes for a host. `verified` says how far that
was tested. Installing files says nothing about whether the host loads them, so
only a host that was seen listing the skills is called `loaded`, together with
the version that did it.

A connected MCP client describes itself during `initialize`. That is the only
live capability negotiation: host names never switch features on.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Mapping
from typing import Any

#: Installer layout is covered by `scripts/test-install.js` for every host.
FILES_TESTED = "files"
#: The host itself listed every skill, on Linux. The table is in
#: `docs/harness-compatibility.md`.
LOAD_TESTED = "loaded"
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

#: The command of each host, and the version that was seen loading the skills.
#: Hosts without an entry have no command, or were never checked.
COMMANDS: dict[str, tuple[str, str]] = {
    "claude-code": ("claude", "2.1.357"),
    "claude-project": ("claude", "2.1.357"),
    "codex": ("codex", "0.180.0"),
    "gemini-cli": ("gemini", "0.74.1"),
    "opencode": ("opencode", "1.19.6"),
    "hermes": ("hermes", "0.19.0"),
    "openclaw": ("openclaw", "2026.9.2"),
    "qwen": ("qwen", "0.31.0"),
    "kimi": ("kimi", "2.9.1"),
    "codebuddy": ("codebuddy", "2.191.6"),
}


def installed_version(name: str, timeout: float = 15) -> str | None:
    """Ask the host's own command for its version. None when that fails."""
    if name not in COMMANDS or not (path := shutil.which(COMMANDS[name][0])):
        return None
    try:
        done = subprocess.run(
            [path, "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.search(r"\d+(?:\.\d+)+", done.stdout or done.stderr or "")
    return found.group() if done.returncode == 0 and found else None


def host(name: str) -> dict[str, Any]:
    """One host's descriptor. A feature we ship nothing for is `not provided`."""
    known = HOSTS.get(name, {})
    return {
        "host": name,
        "label": known.get("label", name),
        "features": {feature: known.get(feature, "not provided") for feature in FEATURES},
        "verified": LOAD_TESTED if name in COMMANDS else FILES_TESTED if known else "none",
        "loaded_with": COMMANDS[name][1] if name in COMMANDS else None,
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
