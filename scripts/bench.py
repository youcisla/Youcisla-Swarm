#!/usr/bin/env python3
"""Benchmark harness: startup, planning, indexing, MCP, storage and overheads.

Every metric is reported as p50/p95 milliseconds with the environment that
produced it, and the whole report is JSON so a release tag can attach one
artifact. Nothing here is a claim until it is measured on the runner that will
be quoted: use --out to store the artifact and --baseline to compare against a
previous artifact from the same environment.

Usage:
  python scripts/bench.py --json
  python scripts/bench.py --iterations 10 --out bench/current.json
  python scripts/bench.py --baseline bench/previous.json --json
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import json
import os
import platform
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
REPORT_VERSION = 1
DEFAULT_ITERATIONS = 5
# A baseline comparison only fails beyond this generous multiple: benchmark
# noise and loaded runners are real, and a gate must not be flaky.
REGRESSION_MULTIPLE = 2.0
# A ratio alone is meaningless for sub-millisecond metrics, so a regression also
# needs this absolute increase (same idea as the perf_stats gate).
REGRESSION_MIN_DELTA_MS = 25.0


def _now_ms() -> float:
    return time.perf_counter() * 1000.0


def _workdir(prefix: str = "af-bench-") -> Path:
    """A throwaway directory that confined Windows hosts can also manage.

    tempfile.TemporaryDirectory creates mode 0o700 directories, which some
    confined environments translate into an ACL the process cannot write to.
    Honor YOUCISLA_SWARM_TMP (set by scripts/check.py) and create the directory
    with platform-default permissions instead.
    """
    base = Path(os.environ.get("YOUCISLA_SWARM_TMP") or tempfile.gettempdir())
    base.mkdir(parents=True, exist_ok=True)
    for _ in range(100):
        candidate = base / f"{prefix}{os.getpid()}-{uuid.uuid4().hex[:8]}"
        try:
            candidate.mkdir()
            return candidate
        except FileExistsError:  # pragma: no cover - collision is near impossible
            continue
    raise RuntimeError(f"could not create a benchmark directory under {base}")


def _cleanup(directory: Path) -> None:
    with contextlib.suppress(OSError):
        shutil.rmtree(directory, ignore_errors=True)


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = round((percentile / 100.0) * (len(ordered) - 1))
    index = min(max(index, 0), len(ordered) - 1)
    return round(ordered[index], 2)


def _distribution(samples: list[float]) -> dict[str, float | None]:
    return {
        "p50_ms": _percentile(samples, 50),
        "p95_ms": _percentile(samples, 95),
        "mean_ms": round(statistics.fmean(samples), 2) if samples else None,
        "samples": len(samples),
    }


def _loop(fn, iterations: int) -> list[float]:
    samples = []
    for _ in range(max(1, iterations)):
        start = _now_ms()
        fn()
        samples.append(_now_ms() - start)
    return samples


def _subprocess_ms(command: list[str]) -> float:
    start = _now_ms()
    subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        check=False,
        timeout=180,
    )
    return _now_ms() - start


def bench_cli_help(iterations: int) -> dict:
    command = [sys.executable, "-m", "youcisla_swarm.cli", "--help"]
    cold = _subprocess_ms(command)
    warm = _loop(lambda: _subprocess_ms(command), iterations)
    result = _distribution(warm)
    result["cold_ms"] = round(cold, 2)
    return result


def _temp_index(workdir: Path) -> Path:
    from youcisla_swarm.indexer import build_index, write_index

    index_path = workdir / "skills-index.json"
    write_index(build_index(ROOT / "skills"), index_path)
    return index_path


def bench_plan(index_path: Path, iterations: int) -> dict:
    from youcisla_swarm.config import Config
    from youcisla_swarm.indexer import read_index
    from youcisla_swarm.models import PlanRequest
    from youcisla_swarm.planner import plan as planner_run

    index = read_index(index_path)
    if index is None:
        raise RuntimeError("bench index could not be read")
    config = Config()
    prompts = [
        "design a REST API for payments",
        "verify this migration is safe",
        "write a launch post for the catalog",
        "audit this pull request for security issues",
    ]
    counter = {"i": 0}

    def one_plan() -> None:
        prompt = prompts[counter["i"] % len(prompts)]
        counter["i"] += 1
        planner_run(PlanRequest(prompt=prompt), index, config.planner)

    return _distribution(_loop(one_plan, iterations))


def bench_index(iterations: int) -> dict:
    from youcisla_swarm.indexer import build_index

    return _distribution(_loop(lambda: build_index(ROOT / "skills"), iterations))


def bench_mcp_roundtrip(index_path: Path, iterations: int) -> dict:
    from youcisla_swarm.config import Config
    from youcisla_swarm.mcp_server import McpServer

    config = Config()
    config = dataclasses.replace(
        config,
        core=dataclasses.replace(config.core, index_path=str(index_path)),
    )
    server = McpServer(config, db_path=index_path.parent / "bench-log.db")
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    return _distribution(_loop(lambda: server.handle(message), iterations))


def bench_db_growth(rows: int) -> dict:
    from youcisla_swarm.logging_db import init_db, log_execution

    directory = _workdir("af-bench-db-")
    try:
        db_path = directory / "bench.db"
        init_db(db_path)
        start = db_path.stat().st_size
        for _row in range(max(1, rows)):
            log_execution(
                db_path,
                skill_id="bench",
                prompt="bench",
                output="",
                tokens_used=1,
                duration_seconds=0.001,
                success=True,
            )
        size = db_path.stat().st_size
    finally:
        _cleanup(directory)
    return {
        "rows": rows,
        "db_bytes": size,
        "bytes_per_row": round((size - start) / max(1, rows), 1),
    }


def _stub_answer(request, **kwargs):
    """An instant model, so that only this program's own work is timed."""
    from youcisla_swarm.executor import execute

    def complete(messages, **options):
        usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2, "cost": 0.0}
        return "ok", 2, 0.0, usage

    with mock.patch("youcisla_swarm.executor.complete", complete):
        return execute(request, **kwargs)


def _stub_config(directory: Path):
    from youcisla_swarm.config import Config

    config = Config()
    core = dataclasses.replace(
        config.core, default_llm="test/stub", fallback_llms=[], spill_root=str(directory / "spill")
    )
    return dataclasses.replace(config, core=core)


def _chain(steps: int) -> dict:
    return {
        "version": 1,
        "name": "bench",
        "steps": [
            {"id": f"s{n}", "prompt": "bench", "needs": [f"s{n - 1}"] if n else []}
            for n in range(steps)
        ],
    }


def bench_delegation(index_path: Path, iterations: int, steps: int = 4) -> dict:
    """Time that a workflow adds to each call, against the same calls made directly."""
    from youcisla_swarm.indexer import read_index
    from youcisla_swarm.invocation import build_invocation
    from youcisla_swarm.logging_db import init_db
    from youcisla_swarm.models import ExecuteRequest
    from youcisla_swarm.workflow import Runner, create, parse

    index = read_index(index_path)
    directory = _workdir("af-bench-flow-")
    try:
        database = directory / "flow.db"
        init_db(database)
        config = _stub_config(directory)

        def direct() -> None:
            for _ in range(steps):
                request = ExecuteRequest(skill_id="generic-reasoning", prompt="bench")
                policy = build_invocation(config, request)
                _stub_answer(
                    request,
                    model=policy.primary_model,
                    skill_paths=index.skill_paths,
                    db_path=database,
                    policy=policy,
                )

        def delegated() -> None:
            run_id = create(database, parse(_chain(steps)), "bench")
            runner = Runner(run_id, cfg=config, db_path=database, index=index, call=_stub_answer)
            if runner.run()["state"] != "done":
                raise RuntimeError("the benchmark workflow did not finish")

        direct()  # the first call loads the provider library
        plain, flow = _loop(direct, iterations), _loop(delegated, iterations)
    finally:
        _cleanup(directory)
    extra = (statistics.median(flow) - statistics.median(plain)) / steps
    return {**_distribution(flow), "steps": steps, "added_ms_per_step": round(extra, 2)}


def bench_recovery(index_path: Path, iterations: int) -> dict:
    """Time to continue a workflow that broke off in its second step."""
    from youcisla_swarm.indexer import read_index
    from youcisla_swarm.logging_db import init_db
    from youcisla_swarm.workflow import Runner, create, parse

    index = read_index(index_path)
    directory = _workdir("af-bench-recover-")
    samples = []
    try:
        database = directory / "recover.db"
        init_db(database)
        config = _stub_config(directory)
        options = {"cfg": config, "db_path": database, "index": index}
        for _ in range(max(1, iterations)):
            run_id = create(database, parse(_chain(2)), "bench")
            calls = []

            def breaks(request, calls=calls, **kwargs):
                calls.append(1)
                if len(calls) == 2:
                    raise KeyboardInterrupt
                return _stub_answer(request, **kwargs)

            with contextlib.suppress(KeyboardInterrupt):
                Runner(run_id, call=breaks, **options).run()
            start = _now_ms()
            state = Runner(run_id, call=_stub_answer, **options).run()["state"]
            samples.append(_now_ms() - start)
            if state != "done":
                raise RuntimeError(f"the broken workflow ended as {state}")
    finally:
        _cleanup(directory)
    return _distribution(samples)


def bench_memory_notes(iterations: int, notes: int = 200) -> dict:
    """Time and tokens that approved project notes add to one prompt."""
    from youcisla_swarm import memory
    from youcisla_swarm.config import Config
    from youcisla_swarm.executor import estimate_prompt_tokens

    settings = Config().memory
    directory = _workdir("af-bench-memory-")
    try:
        database = directory / "memory.db"
        for number in range(notes):
            text = f"Service {number} deploys from branch release-{number}"
            note = memory.add(database, "bench", text, source="bench")
            # The notes differ only in their numbers, which looks like a contradiction.
            memory.approve(database, note["id"], keep_both=True)
        found: list = []

        def look_up() -> None:
            found[:] = memory.relevant(
                database,
                "bench",
                "which branch does service 7 deploy from",
                max_tokens=settings.max_tokens,
                min_confidence=0.0,
            )

        result = _distribution(_loop(look_up, iterations))
    finally:
        _cleanup(directory)
    return {
        **result,
        "notes_stored": notes,
        "notes_added": len(found),
        "tokens_added": estimate_prompt_tokens(memory.as_context(found)),
        "token_limit": settings.max_tokens,
    }


_USAGE_PROBE = """
import json, resource, runpy, sys
sys.argv = ["youcisla-swarm", *sys.argv[1:]]
try:
    runpy.run_module("youcisla_swarm.cli", run_name="__main__")
except SystemExit:
    pass
used = resource.getrusage(resource.RUSAGE_SELF)
peak = used.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
try:
    # On Linux ru_maxrss also counts the parent before this program started.
    with open("/proc/self/status") as status:
        peak = next(int(row.split()[1]) * 1024 for row in status if row.startswith("VmHWM"))
except (OSError, StopIteration):
    pass
print("USAGE" + json.dumps([peak, used.ru_utime + used.ru_stime]))
"""


def _stop_daemon(home: Path) -> None:
    """End the daemon that `plan` started for this folder, so none is left on the port."""
    pid_file = home / ".config" / "youcisla-swarm" / "daemon.pid"
    with contextlib.suppress(OSError, ValueError):
        os.kill(int(pid_file.read_text(encoding="utf-8")), signal.SIGTERM)


def bench_process_use(index_path: Path) -> dict:
    """Peak memory and processor time of single commands. Not available on Windows."""
    if sys.platform == "win32":
        return {"status": "not available on Windows"}
    env = {**os.environ, "HOME": str(index_path.parent)}
    skills = str(ROOT / "skills")
    commands = {
        "help": ["--help"],
        "init": ["init", "--skills-dir", skills, "--force"],
        "plan": ["plan", "design a REST API for payments"],
    }
    report = {}
    for name, arguments in commands.items():
        done = subprocess.run(
            [sys.executable, "-c", _USAGE_PROBE, *arguments],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=180,
        )
        found = [line for line in done.stdout.splitlines() if line.startswith("USAGE")]
        if not found:
            report[name] = {"status": "failed", "detail": done.stderr[-300:]}
            continue
        peak, seconds = json.loads(found[-1][5:])
        report[name] = {
            "peak_memory_mb": round(peak / 1e6, 1),
            "cpu_ms": round(seconds * 1000, 1),
        }
    _stop_daemon(index_path.parent)
    return report


def _tree_bytes(root: Path) -> int:
    return sum(
        path.stat().st_size
        for path in root.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    )


def bench_disk(index_path: Path) -> dict:
    return {
        "package_bytes": _tree_bytes(ROOT / "youcisla_swarm"),
        "skills_bytes": _tree_bytes(ROOT / "skills"),
        "index_bytes": index_path.stat().st_size,
    }


def bench_idle(index_path: Path, seconds: float = 2.0) -> dict:
    """What an installed but unused setup costs: tokens per session, and the MCP server."""
    from youcisla_swarm.context import overhead
    from youcisla_swarm.indexer import read_index

    index = read_index(index_path)
    tokens = overhead(index.skills, index.skill_paths)
    report = {
        "skill_list_tokens_per_session": tokens["skill_list_tokens"],
        "mcp_tools_tokens_per_session": tokens["mcp_tools_tokens"],
        "background_processes_by_default": 0,
    }
    if not Path("/proc/self/stat").exists():
        return {**report, "mcp_server": {"status": "measured on Linux only"}}

    def ticks(pid: int) -> int:
        fields = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rpartition(")")[2].split()
        return int(fields[11]) + int(fields[12])

    server = subprocess.Popen(
        [sys.executable, "-m", "youcisla_swarm.cli", "mcp"],
        cwd=ROOT,
        env={**os.environ, "HOME": str(index_path.parent)},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    try:
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        server.stdin.write(json.dumps(message) + "\n")
        server.stdin.flush()
        if not server.stdout.readline():
            return {**report, "mcp_server": {"status": "did not answer"}}
        before = ticks(server.pid)
        time.sleep(seconds)
        used = (ticks(server.pid) - before) / os.sysconf("SC_CLK_TCK")
        status = Path(f"/proc/{server.pid}/status").read_text(encoding="utf-8")
        resident = next(line for line in status.splitlines() if line.startswith("VmRSS"))
        report["mcp_server"] = {
            "memory_mb": round(int(resident.split()[1]) * 1024 / 1e6, 1),
            "cpu_percent": round(100 * used / seconds, 2),
            "watched_seconds": seconds,
        }
    finally:
        server.stdin.close()
        server.terminate()
        server.wait(timeout=10)
        server.stdout.close()
    return report


def bench_index_cache(index_path: Path, iterations: int) -> dict:
    """Loading the stored index against building it again."""
    from youcisla_swarm.indexer import build_index, get_index_cached, invalidate_cache

    def cold() -> None:
        invalidate_cache()
        get_index_cached(index_path)

    get_index_cached(index_path)
    return {
        "build": _distribution(_loop(lambda: build_index(ROOT / "skills"), iterations)),
        "from_disk": _distribution(_loop(cold, iterations)),
        "from_memory": _distribution(_loop(lambda: get_index_cached(index_path), iterations)),
    }


def environment() -> dict:
    return {
        "python": platform.python_version(),
        "platform": sys.platform,
        "machine": platform.machine(),
        "processor": platform.processor() or "unknown",
        "node_used": False,
    }


def measure(iterations: int, db_rows: int) -> dict:
    directory = _workdir("af-bench-index-")
    try:
        index_path = _temp_index(directory)
        metrics = {
            "cli_help": bench_cli_help(iterations),
            "plan": bench_plan(index_path, max(iterations, 10)),
            "index_build": bench_index(iterations),
            "mcp_roundtrip": bench_mcp_roundtrip(index_path, max(iterations * 4, 20)),
            "db_growth": bench_db_growth(db_rows),
            "index_cache": bench_index_cache(index_path, iterations),
            "delegation": bench_delegation(index_path, iterations),
            "recovery": bench_recovery(index_path, iterations),
            "memory_notes": bench_memory_notes(iterations),
            "process_use": bench_process_use(index_path),
            "disk": bench_disk(index_path),
            "idle": bench_idle(index_path),
        }
    finally:
        _cleanup(directory)
    return {
        "report_version": REPORT_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "environment": environment(),
        "iterations": iterations,
        "metrics": metrics,
    }


def compare_with_baseline(report: dict, baseline: dict) -> tuple[list[dict], list[str]]:
    """Return (regressions, notes) for identical environments only."""
    notes: list[str] = []
    if report.get("environment") != baseline.get("environment"):
        notes.append("environment differs; not comparing")
        return [], notes
    regressions = []
    for group, baseline_metrics in (baseline.get("metrics") or {}).items():
        current_metrics = (report.get("metrics") or {}).get(group) or {}
        for metric in ("p50_ms", "p95_ms", "cold_ms"):
            before = baseline_metrics.get(metric)
            after = current_metrics.get(metric)
            if not before or not after:
                continue
            ratio = float(after) / float(before)
            delta = float(after) - float(before)
            if ratio > REGRESSION_MULTIPLE and delta >= REGRESSION_MIN_DELTA_MS:
                regressions.append(
                    {
                        "metric": f"{group}.{metric}",
                        "baseline": before,
                        "current": after,
                        "ratio": round(ratio, 3),
                        "delta_ms": round(delta, 2),
                    }
                )
    return regressions, notes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Youcisla Swarm benchmark harness")
    parser.add_argument(
        "--iterations", type=int, default=DEFAULT_ITERATIONS, help="Repeats per metric"
    )
    parser.add_argument(
        "--db-rows", type=int, default=200, help="Rows written for the DB growth metric"
    )
    parser.add_argument("--json", action="store_true", help="JSON output (default)")
    parser.add_argument("--out", default=None, help="Write the report artifact here")
    parser.add_argument(
        "--baseline", default=None, help="Compare against a previous report artifact"
    )
    args = parser.parse_args(argv)

    report = measure(max(1, args.iterations), max(1, args.db_rows))

    exit_code = 0
    if args.baseline:
        baseline_path = Path(args.baseline)
        try:
            baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            report["baseline"] = {
                "status": "invalid",
                "reason": f"{baseline_path}: {exc}",
            }
            exit_code = 2
        else:
            regressions, notes = compare_with_baseline(report, baseline)
            report["baseline"] = {
                "path": str(baseline_path),
                "status": "regressions" if regressions else "pass",
                "regressions": regressions,
                "notes": notes,
            }
            if regressions:
                exit_code = 1

    text = json.dumps(report, indent=2, sort_keys=True)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    print(text)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
