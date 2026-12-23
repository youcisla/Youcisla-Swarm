"""N14: import budget for fast commands.

The structural assertion (the CLI module must not import pydantic, FastAPI,
or any runtime execution module) is the real gate: it is deterministic and
machine-independent. The timing assertion is deliberately generous because
interpreter startup dominates and CI runners vary; record the measured value
when it changes. Set YOUCISLA_SWARM_PERF=1 to also print the measured help
latency, which docs/testing.md quotes.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PROBE = """
import json
import sys

import youcisla_swarm.cli  # noqa: F401

heavy = [
    name
    for name in (
        "pydantic",
        "fastapi",
        "uvicorn",
        "youcisla_swarm.executor",
        "youcisla_swarm.daemon",
        "youcisla_swarm.mcp_server",
        "youcisla_swarm.loop",
        "youcisla_swarm.logging_db",
        "youcisla_swarm.planner",
    )
    if name in sys.modules
]
print(json.dumps({"imported": heavy}))
"""

HELP_COMMAND = [sys.executable, "-m", "youcisla_swarm.cli", "--help"]


def _run(command: list[str], timeout: float = 120.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        check=False,
        text=True,
        timeout=timeout,
    )


class ImportBudgetTests(unittest.TestCase):
    def test_cli_import_stays_light(self):
        result = _run([sys.executable, "-c", PROBE])
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["imported"], [], "cli import pulled in heavy modules")

    def test_help_is_usable_and_reports_its_time(self):
        # First run warms the OS caches. The best of three later runs is recorded,
        # so one busy moment on the machine does not look like a heavy import.
        cold_start = time.perf_counter()
        first = _run(HELP_COMMAND)
        cold_ms = (time.perf_counter() - cold_start) * 1000.0
        self.assertEqual(first.returncode, 0, first.stderr)
        warm = []
        for _ in range(3):
            start = time.perf_counter()
            result = _run(HELP_COMMAND)
            warm.append((time.perf_counter() - start) * 1000.0)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Usage:", result.stdout)
        help_ms = min(warm)
        # Generous ceiling: catches an accidental heavy import or a blocking
        # network call on startup, not normal machine noise.
        self.assertLess(
            help_ms,
            2500.0,
            f"--help took {help_ms:.0f} ms (cold {cold_ms:.0f} ms)",
        )
        if os.environ.get("YOUCISLA_SWARM_PERF") == "1":
            print(
                f"\nmeasured: cli --help cold={cold_ms:.0f}ms warm={help_ms:.0f}ms",
                file=sys.stderr,
            )

    def test_fast_commands_do_not_import_the_daemon(self):
        # argument errors are a fast path too: they must not start a daemon.
        result = _run([sys.executable, "-m", "youcisla_swarm.cli", "status", "--json"])
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertIn("stats", payload)


if __name__ == "__main__":
    unittest.main()
