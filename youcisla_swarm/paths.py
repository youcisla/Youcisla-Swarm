"""Where the runtime keeps its files, and how the old product name still works.

The product was called Agent Foundry until 0.8. An existing
`~/.config/agent-foundry` keeps being used until `youcisla-swarm migrate` moves
it, and the old environment variable prefix is read when the new one is unset.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

ENV_PREFIX = "YOUCISLA_SWARM_"
LEGACY_ENV_PREFIX = "AGENT_FOUNDRY_"
DIR_NAME = "youcisla-swarm"
LEGACY_DIR_NAME = "agent-foundry"


def env(name: str, default: str | None = None) -> str | None:
    """Read `YOUCISLA_SWARM_<name>`, then the old `AGENT_FOUNDRY_<name>`."""
    for prefix in (ENV_PREFIX, LEGACY_ENV_PREFIX):
        value = os.environ.get(prefix + name)
        if value is not None:
            return value
    return default


def new_dir(home: Path | None = None) -> Path:
    return (home or Path.home()) / ".config" / DIR_NAME


def legacy_dir(home: Path | None = None) -> Path:
    return (home or Path.home()) / ".config" / LEGACY_DIR_NAME


def config_dir(home: Path | None = None) -> Path:
    """The active config directory: the new one, or an old one not yet moved."""
    new, old = new_dir(home), legacy_dir(home)
    return old if old.is_dir() and not new.exists() else new


def default_path(name: str) -> str:
    """A default config value in `~` form, inside the active directory."""
    return f"~/.config/{config_dir().name}/{name}"


def marker_path(root: Path) -> Path:
    """The installer's manifest in a skills root, under its new or old name."""
    marker = root / ".youcisla-swarm-installed.json"
    legacy = root / ".agent-foundry-installed.json"
    return legacy if legacy.exists() and not marker.exists() else marker


class MigrationError(Exception):
    """The old directory cannot be moved safely."""


def _daemon_running(root: Path) -> bool:
    try:
        pid = int((root / "daemon.pid").read_text(encoding="utf-8").strip())
        if os.name == "nt":
            # os.kill() would end the process on Windows, so only trust the file.
            return True
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (OSError, ValueError):
        return False
    return True


def migrate(home: Path | None = None, *, dry_run: bool = False) -> list[str]:
    """Move the old config directory to the new name. Returns the steps taken.

    Nothing is deleted or merged: the call refuses when the new directory
    exists or the old daemon may still be running.
    """
    old, new = legacy_dir(home), new_dir(home)
    if not old.is_dir():
        return []
    if new.exists():
        raise MigrationError(f"{new} already exists. Review both directories and keep one.")
    if _daemon_running(old):
        raise MigrationError(
            f"a daemon may be running ({old / 'daemon.pid'}). Stop it, delete that file and retry."
        )
    steps = [f"move {old} -> {new}"]
    config = old / "config.toml"
    replacements = {
        f"~/.config/{LEGACY_DIR_NAME}": f"~/.config/{DIR_NAME}",
        str(old): str(new),
        str(old).replace("\\", "\\\\"): str(new).replace("\\", "\\\\"),
    }
    text = config.read_text(encoding="utf-8") if config.is_file() else ""
    updated = text
    for before, after in replacements.items():
        updated = updated.replace(before, after)
    if updated != text:
        steps.append("point config.toml at the new directory")
    if (old / "executions.db").is_file():
        steps.append("update stored output paths in executions.db")
    if (old / "skills-index.json").is_file():
        steps.append("rebuild the skill index")
    if dry_run:
        return steps

    shutil.move(str(old), str(new))
    if updated != text:
        (new / "config.toml").write_text(updated, encoding="utf-8")
    database = new / "executions.db"
    if database.is_file():
        with closing(sqlite3.connect(str(database))) as conn, conn:
            has_ref = any(
                row[1] == "output_ref" for row in conn.execute("PRAGMA table_info(executions)")
            )
            if has_ref:
                conn.execute(
                    "UPDATE executions SET output_ref = ? || substr(output_ref, ?) "
                    "WHERE substr(output_ref, 1, ?) = ?",
                    (str(new), len(str(old)) + 1, len(str(old)), str(old)),
                )
    # The index stores absolute paths, so the caller has to build it again.
    (new / "skills-index.json").unlink(missing_ok=True)
    return steps
