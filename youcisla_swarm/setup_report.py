"""What is set up on this computer: tools, switches, clashes and the next step.

Everything here reads local files. Nothing is changed and no model is called.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import __version__
from .capabilities import COMMANDS, HOSTS
from .paths import config_dir, marker_path

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .config import Config

#: Where the installer puts the skills of each host, below the home folder. The
#: first folder that exists counts. `tests/test_setup.py` compares it with the
#: installer.
SKILL_DIRS: dict[str, tuple[str, ...]] = {
    "claude-code": (".claude/skills",),
    "codex": (".agents/skills",),
    "cursor": (".cursor/skills",),
    "hermes": (".hermes/skills/youcisla-swarm", "AppData/Local/hermes/skills/youcisla-swarm"),
    "gemini-cli": (".gemini/skills",),
    "opencode": (".config/opencode/skills",),
    "antigravity": (".gemini/config/skills",),
    "codebuddy": (".codebuddy/skills",),
    "joycode": (".joycode/skills",),
    "qwen": (".qwen/skills",),
    "kimi": (".kimi-code/skills", ".kimi/skills"),
    "openclaw": (".openclaw/skills/youcisla-swarm",),
    "zed": (".agents/skills",),
}
#: Other folders a host reads, from the table in `docs/harness-compatibility.md`.
ALSO_READS: dict[str, tuple[str, ...]] = {
    "cursor": (".agents/skills",),
    "gemini-cli": (".agents/skills",),
    "opencode": (".agents/skills", ".claude/skills"),
    "hermes": (".hermes/skills",),
    "kimi": (".agents/skills", ".claude/skills", ".codex/skills"),
    "openclaw": (".agents/skills", ".openclaw/skills"),
}
#: Folders inside a project. They exist once per checkout.
PROJECT_DIRS: dict[str, tuple[str, ...]] = {
    "claude-code": (".claude/skills",),
    "cursor": (".cursor/skills", ".agents/skills"),
    "gemini-cli": (".gemini/skills", ".agents/skills"),
    "opencode": (".opencode/skills", ".agents/skills", ".claude/skills"),
    "hermes": (".hermes/skills", ".agents/skills"),
    "codebuddy": (".codebuddy/skills",),
    "joycode": (".joycode/skills",),
    "qwen": (".qwen/skills",),
    "kimi": (".kimi-code/skills", ".agents/skills"),
}
FIRST_TASK = ("Design the endpoints of a REST API for orders", "api-design")
INSTALLER = "npx --yes --package @youcisla/youcisla-swarm youcisla-swarm-install"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _skills_in(root: Path) -> dict[str, Path]:
    try:
        return {path.name: path for path in root.iterdir() if (path / "SKILL.md").is_file()}
    except OSError:
        return {}


def _content(skill: Path) -> str:
    try:
        return hashlib.sha256((skill / "SKILL.md").read_bytes()).hexdigest()
    except OSError:
        return ""


def _own_dir(host: str, home: Path) -> Path:
    places = [home / place for place in SKILL_DIRS[host]]
    return next((place for place in places if marker_path(place).is_file()), places[0])


def tools(home: Path) -> list[dict[str, Any]]:
    """Every tool that is on this computer or has our skills."""
    state = _read_json(config_dir(home) / "install-state.json")
    recorded = state.get("roots") if isinstance(state.get("roots"), dict) else {}
    rows = []
    for host, places in SKILL_DIRS.items():
        root = _own_dir(host, home)
        marker = _read_json(marker_path(root))
        command = COMMANDS.get(host, ("", ""))[0]
        # Several tools read the shared folder, so ask the record who set it up.
        users = (recorded or {}).get(str(root))
        shared = isinstance(users, list) and places == (".agents/skills",) and host not in users
        found = bool(command and shutil.which(command))
        if not found and (not marker or shared):
            continue
        skills = marker.get("skills")
        rows.append(
            {
                "tool": host,
                "label": HOSTS[host]["label"],
                "command_found": found,
                "folder": str(root),
                "skills": len(skills) if isinstance(skills, list) else 0,
                "version": marker.get("version"),
                "current": marker.get("version") == __version__ if marker else None,
            }
        )
    return rows


def _claude_plugins(home: Path) -> dict[str, list[Path]]:
    """Skill folders of each plugin that Claude Code has installed."""
    listed = _read_json(home / ".claude" / "plugins" / "installed_plugins.json").get("plugins")
    found: dict[str, list[Path]] = {}
    for name, installs in (listed if isinstance(listed, dict) else {}).items():
        for install in installs if isinstance(installs, list) else [installs]:
            place = install.get("installPath") if isinstance(install, dict) else None
            if not isinstance(place, str):
                continue
            root = Path(place)
            extra = _read_json(root / ".claude-plugin" / "plugin.json").get("skills")
            extra = [extra] if isinstance(extra, str) else extra if isinstance(extra, list) else []
            found[str(name)] = [root / "skills", *(root / str(part) for part in extra)]
    return found


def clashes(home: Path, project: Path, hosts: list[str]) -> list[dict[str, Any]]:
    """Skills of ours that a tool also finds elsewhere with a different text.

    An identical copy in a second folder does no harm, so it is not reported. A
    Claude Code plugin is the exception: its skills are listed next to the
    others, so even an identical copy costs tokens twice.
    """
    found: list[dict[str, Any]] = []
    for host in hosts:
        own = _own_dir(host, home)
        marker = _read_json(marker_path(own))
        listed = marker.get("skills")
        ours = {str(name) for name in listed} if isinstance(listed, list) else set()
        if not ours:
            continue
        here = _skills_in(own)
        places = [home / place for place in ALSO_READS.get(host, ())]
        places += [project / place for place in PROJECT_DIRS.get(host, ())]
        for place in dict.fromkeys(places):
            if place.resolve() == own.resolve():
                continue
            names = sorted(
                name
                for name, path in _skills_in(place).items()
                if name in ours and name in here and _content(path) != _content(here[name])
            )
            if names:
                found.append(
                    {"tool": host, "where": str(place), "skills": names, "kind": "differs"}
                )
        if host != "claude-code":
            continue
        for plugin, folders in _claude_plugins(home).items():
            names = sorted({name for folder in folders for name in _skills_in(folder)} & ours)
            if names:
                found.append(
                    {"tool": host, "where": f"plugin {plugin}", "skills": names, "kind": "twice"}
                )
    return found


def switches(cfg: Config) -> dict[str, Any]:
    """Every on/off setting, and every other setting that is not the default."""
    from .config import Config as Defaults

    base = Defaults()
    on: list[str] = []
    off: list[str] = []
    changed: dict[str, Any] = {}
    for section in dataclasses.fields(cfg):
        values, defaults = getattr(cfg, section.name), getattr(base, section.name)
        if not dataclasses.is_dataclass(values):
            continue
        for field in dataclasses.fields(values):
            key, value = f"{section.name}.{field.name}", getattr(values, field.name)
            if isinstance(value, bool):
                (on if value else off).append(key)
            elif value != getattr(defaults, field.name):
                changed[key] = value
    return {"on": on, "off": off, "changed": changed}


def mode(cfg: Config, has_index: bool) -> str:
    if not has_index:
        return "skills-only"
    return "managed" if cfg.scope.model_calls else "assisted"


def first_task(cfg: Config, project: Path) -> dict[str, Any]:
    """Whether an example request finds its skill and the skill can be read."""
    from .layers import load_index
    from .planner import rank_skills

    prompt, expected = FIRST_TASK
    index = load_index(cfg, project, stale_ok=True)
    ranked = rank_skills(prompt, index, cfg.planner, limit=3) if index else []
    names = [result.skill_id for result in ranked]
    path = index.skill_paths.get(expected) if index else None
    readable = bool(path) and Path(str(path)).is_file()
    return {"prompt": prompt, "found": names, "ok": expected in names and readable}


def report(cfg: Config, home: Path, project: Path) -> dict[str, Any]:
    rows = tools(home)
    index_path = Path(cfg.core.index_path).expanduser()
    task = first_task(cfg, project)
    result: dict[str, Any] = {
        "version": __version__,
        "mode": mode(cfg, index_path.is_file()),
        "tools": rows,
        "clashes": clashes(home, project, [row["tool"] for row in rows]),
        "switches": switches(cfg),
        "first_task": task,
    }
    result["next"] = _next_step(cfg, result, index_path)
    return result


def _next_step(cfg: Config, result: dict[str, Any], index_path: Path) -> str | None:
    rows = result["tools"]
    if any(row["command_found"] and not row["skills"] for row in rows) or not rows:
        return f"Install the skills for every tool found here: {INSTALLER} --all"
    if any(row["skills"] and not row["current"] for row in rows):
        return f"Update the skills to {__version__}: {INSTALLER} --all"
    if not cfg.config_path.exists() or not index_path.is_file():
        return "Finish the setup: youcisla-swarm init"
    if not result["first_task"]["ok"]:
        return "The example request did not find its skill. Rebuild the index: youcisla-swarm index"
    return None


class ModeError(ValueError):
    """The configuration file cannot be changed safely."""


def set_model_calls(cfg: Config, allowed: bool) -> Path:
    """Change one line of config.toml and keep the rest, comments included."""
    from .config import tomllib

    path = cfg.config_path
    if not path.exists():
        scope = dataclasses.replace(cfg.scope, model_calls=allowed)
        return dataclasses.replace(cfg, scope=scope).save()
    text = path.read_text(encoding="utf-8")
    line = f"model_calls = {'true' if allowed else 'false'}"
    head = re.search(r"^\[scope\][ \t]*(?:#.*)?$", text, re.MULTILINE)
    if head is None:
        updated = f"{text.rstrip()}\n\n[scope]\n{line}\n"
    else:
        after = re.search(r"^\[", text[head.end() :], re.MULTILINE)
        end = head.end() + after.start() if after else len(text)
        body, count = re.subn(
            r"^model_calls[ \t]*=.*$", line, text[head.end() : end], flags=re.MULTILINE
        )
        body = body if count else f"\n{line}{body}"
        updated = text[: head.end()] + body + text[end:]
    try:
        written = tomllib.loads(updated)["scope"]["model_calls"]
    except (tomllib.TOMLDecodeError, KeyError, TypeError) as exc:
        raise ModeError(f"{path} cannot be read, so it was not changed: {exc}") from exc
    if written is not allowed:
        raise ModeError(f"{path} was not changed: set `{line}` under [scope] yourself")
    path.write_text(updated, encoding="utf-8")
    return path
