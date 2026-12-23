#!/usr/bin/env python3
"""Run the release gates G0 to G13 from the master plan and print the result.

A gate that needs a real coding tool, a paid model or a registry is NOT RUN,
with the reason and the step that would settle it. NOT RUN is never a pass: no
claim that depends on it may be made. The command fails when a gate that can run
here fails.

    python scripts/qualify.py
    python scripts/qualify.py --json > qualification.json
    python scripts/qualify.py --gate G3 --gate G4
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def tests(*names: str) -> list[str]:
    files = [f"tests/test_{name}.py" for name in names]
    return [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *files]


def script(name: str, *args: str) -> list[str]:
    return [sys.executable, f"scripts/{name}", *args]


#: id -> (title, commands that run here, what is still open)
GATES: dict[str, tuple[str, list[list[str]], str]] = {
    "G0": ("Identity", [script("check_artifacts.py"), script("sync-version.py", "--check")], ""),
    "G1": (
        "Portability",
        [["node", "scripts/test-install.js"], tests("assist")],
        "Whether each coding tool loads the files. Install in the tool and list its skills.",
    ),
    "G2": ("MCP", [tests("mcp_contract", "mcp_operability")], ""),
    "G3": (
        "Security",
        [tests("policy_bypass", "policy_segments", "policy_sinks", "scope_memory", "assist")],
        "",
    ),
    "G4": ("Recovery", [tests("workflow", "session_concurrency", "request_identity")], ""),
    "G5": (
        "Routing",
        [script("swarm-route-eval.py", "--check"), tests("routing_paraphrases")],
        "The targets of the plan. The known misses are listed in the test.",
    ),
    "G6": (
        "Efficacy",
        [],
        "No task results with a real model. Run `youcisla-swarm eval` on "
        "evals/behaviour/tasks.json; docs/testing.md has the command.",
    ),
    "G7": ("Governance", [tests("scope_memory", "invocation_policy")], ""),
    "G8": (
        "Compatibility",
        [],
        "CI covers Linux, macOS and Windows. Real versions of each coding tool are not covered.",
    ),
    "G9": (
        "Supply chain",
        [script("gen-sbom.py", "--check"), tests("attest_contract")],
        "Provenance of the published files exists only after a release.",
    ),
    "G10": ("Efficiency", [tests("import_budget", "timing_spill", "perf_cache")], ""),
    "G11": ("Lifecycle", [["node", "scripts/test-install.js"], tests("rename", "migrations")], ""),
    "G12": (
        "User experience",
        [tests("new_commands", "daemon_autostart", "outcome_contract"), script("check-docs.py")],
        "First-task success of real users.",
    ),
    "G13": (
        "Release",
        [script("check-package.py"), tests("package_contract")],
        "A release needs a maintainer. After it, run scripts/check-published-install.py.",
    ),
}


def run_gate(gate: str) -> dict[str, object]:
    title, commands, still_open = GATES[gate]
    started, failed = time.monotonic(), []
    for command in commands:
        done = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, check=False, timeout=900
        )
        if done.returncode:
            tail = (done.stdout + done.stderr).strip().splitlines()[-5:]
            failed.append({"command": " ".join(command[1:]), "output": tail})
    status = "FAIL" if failed else "PASS" if commands else "NOT RUN"
    return {
        "gate": gate,
        "title": title,
        "status": status,
        "open": still_open,
        "commands": [
            " ".join(["python", *c[1:]] if c[0] == sys.executable else c) for c in commands
        ],
        "failed": failed,
        "seconds": round(time.monotonic() - started, 1),
    }


def revision() -> str:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
        ).stdout.strip()

    return git("rev-parse", "HEAD") + ("-dirty" if git("status", "--porcelain") else "")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--gate", action="append", choices=list(GATES))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    before = revision()
    with ThreadPoolExecutor(max_workers=max(1, min(4, (os.cpu_count() or 2) - 1))) as pool:
        results = list(pool.map(run_gate, args.gate or GATES))
    if args.json:
        print(json.dumps({"revision": before, "gates": results}, indent=2))
    else:
        print(f"revision {before}")
        for result in results:
            print(f"{result['gate']:<4} {result['title']:<16} {result['status']}")
            if result["open"]:
                print(f"     open: {result['open']}")
            for failure in result["failed"]:  # type: ignore[attr-defined]
                print(f"     {failure['command']}\n       " + "\n       ".join(failure["output"]))
    return 1 if any(result["status"] == "FAIL" for result in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
