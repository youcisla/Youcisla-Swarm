#!/usr/bin/env python3
"""Install the published packages the way the homepage says, and use them.

Every other gate tests the checkout. This one tests what a new user gets: it
runs the documented npm and pip commands against the public registries in a
throwaway home, deletes the npx cache, then asks the runtime for a plan.

    python scripts/check-published-install.py
    python scripts/check-published-install.py --npm-spec ./pkg.tgz --pip-spec .

The spec options point the same checks at local artifacts before a release.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NPM_PACKAGE = "@youcisla/youcisla-swarm"
PIP_PACKAGE = "youcisla-swarm"
PORT = 18765


class CheckFailed(Exception):
    pass


def run(argv: list[str], env: dict[str, str], cwd: Path, timeout: int = 600) -> str:
    print("$ " + " ".join(argv), flush=True)
    program = shutil.which(argv[0], path=env["PATH"])
    if program is None:
        raise CheckFailed(f"{argv[0]} not found")
    result = subprocess.run(
        [program, *argv[1:]],
        env=env,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if result.returncode != 0:
        tail = (result.stdout + result.stderr).strip()[-1500:]
        raise CheckFailed(f"exit {result.returncode}: {' '.join(argv)}\n{tail}")
    return result.stdout


def local_spec(spec: str) -> str:
    """Local paths must survive the change of working directory."""
    return str(Path(spec).resolve()) if Path(spec).exists() else spec


def check(npm_spec: str, pip_spec: str, work: Path) -> None:
    home = work / "home"
    (home / ".claude").mkdir(parents=True)
    cache = work / "npm-cache"
    env_dir = work / "venv"
    bin_dir = env_dir / ("Scripts" if os.name == "nt" else "bin")
    env = {
        **os.environ,
        "HOME": str(home),
        "USERPROFILE": str(home),
        "APPDATA": str(home / "AppData" / "Roaming"),
        "LOCALAPPDATA": str(home / "AppData" / "Local"),
        "npm_config_cache": str(cache),
        "npm_config_update_notifier": "false",
        "PYTHONIOENCODING": "utf-8",
        "YOUCISLA_SWARM_CLAUDE": "",
        "PATH": str(bin_dir) + os.pathsep + os.environ["PATH"],
    }
    env.pop("PYTHONPATH", None)

    run(["npx", "--yes", "--package", npm_spec, "youcisla-swarm-install"], env, work)
    shutil.rmtree(cache / "_npx", ignore_errors=True)
    skills = home / ".claude" / "skills"
    installed = [p for p in skills.glob("*") if (p / "SKILL.md").is_file()]
    if not installed:
        raise CheckFailed("no readable skill is left after npx clears its cache")
    print(f"skills installed: {len(installed)}")

    venv.create(env_dir, with_pip=True)
    python = str(bin_dir / ("python.exe" if os.name == "nt" else "python"))
    run([python, "-m", "pip", "install", "--quiet", pip_spec], env, work)
    suffix = ".exe" if os.name == "nt" else ""
    runtime = str(bin_dir / f"youcisla-swarm{suffix}")
    run([runtime, "init"], env, work)

    config = home / ".config" / "youcisla-swarm"
    index = json.loads((config / "skills-index.json").read_text(encoding="utf-8"))
    real = [s for s in index["skills"] if not s.get("is_fallback")]
    if len(real) < len(installed):
        raise CheckFailed(f"the runtime indexed {len(real)} of {len(installed)} skills")
    print(f"skills indexed: {len(real)}")

    # A private port, so a daemon already on this machine is not used.
    config_file = config / "config.toml"
    text = config_file.read_text(encoding="utf-8")
    if "daemon_port = 8765" not in text:
        raise CheckFailed("config.toml has no default daemon_port to override")
    config_file.write_text(
        text.replace("daemon_port = 8765", f"daemon_port = {PORT}"), encoding="utf-8"
    )
    try:
        plan = run([runtime, "plan", "design a REST API endpoint"], env, work, timeout=120)
    finally:
        stop_daemon(config / "daemon.pid")
    if "api-design" not in plan:
        raise CheckFailed(f"plan did not suggest api-design:\n{plan}")
    print("plan works")


def stop_daemon(pid_file: Path) -> None:
    if not pid_file.is_file():
        return
    pid = pid_file.read_text(encoding="utf-8").strip()
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", pid], capture_output=True, check=False)
        return
    try:
        os.kill(int(pid), 15)
    except (OSError, ValueError):
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--npm-spec", default=NPM_PACKAGE, help="npm package or tarball")
    parser.add_argument("--pip-spec", default=PIP_PACKAGE, help="pip requirement or path")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="af-published-", ignore_cleanup_errors=True) as temp:
        try:
            check(local_spec(args.npm_spec), local_spec(args.pip_spec), Path(temp))
        except (CheckFailed, subprocess.TimeoutExpired) as exc:
            print(f"FAIL: {exc}", file=sys.stderr)
            return 1
    print("published install ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
