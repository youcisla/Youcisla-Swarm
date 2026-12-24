#!/usr/bin/env python3
"""Run one command in an old and a new copy of a project, and say if the new one is faster.

Every round runs the command three times: in the old copy, in the new copy, and
in the old copy again as a control. The two old runs should take the same time,
so their difference shows how noisy this machine is. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import median

ARMS = ("old", "new", "control")
MIN_RUNS = 6  # fewer rounds cannot give a 95% range
MIN_SAVED_MS = 0.8

FASTER, NOT_PROVEN, REJECTED, CANNOT_COMPARE = (
    "faster",
    "not proven",
    "rejected",
    "cannot compare",
)
EXIT_CODES = {FASTER: 0, NOT_PROVEN: 1, REJECTED: 1, CANNOT_COMPARE: 2}


@dataclass(frozen=True)
class Run:
    seconds: float
    exit_code: int
    output: str  # a hash of standard output and the result files
    peak_bytes: int | None = None
    error: str = ""


@dataclass(frozen=True)
class Verdict:
    status: str
    reason: str
    old_ms: float | None = None
    new_ms: float | None = None
    saved_percent: float | None = None
    saved_range_percent: tuple[float, float] | None = None
    noise_percent: float | None = None
    memory_change_percent: float | None = None


# --- The decision ---------------------------------------------------------


def median_range(values: list[float]) -> tuple[float, float]:
    """The range that holds the true median with at least 95% confidence.

    It counts how often a fair coin lands so unevenly, so it needs no assumption
    about how run times are spread.
    """
    ordered, n = sorted(values), len(values)
    drop, tail = 0, 0.0
    for k in range(n // 2):
        tail += math.comb(n, k) / 2**n
        if 2 * tail > 0.05:
            break
        drop = k + 1
    if not drop:
        raise ValueError(f"at least {MIN_RUNS} rounds are needed")
    return ordered[drop - 1], ordered[n - drop]


def judge(runs: dict[str, list[Run]], min_gain: float = 5.0, max_memory: float = 10.0) -> Verdict:
    """Check that the runs worked, then the output, then the time, then the memory."""
    for arm in ("old", "control", "new"):
        for run in runs[arm]:
            if run.exit_code or run.error:
                why = run.error or f"exit code {run.exit_code}"
                if arm == "new":
                    return Verdict(REJECTED, f"the new version failed: {why}")
                return Verdict(CANNOT_COMPARE, f"the old version failed: {why}")

    old_outputs = {run.output for arm in ("old", "control") for run in runs[arm]}
    if len(old_outputs) > 1:
        return Verdict(CANNOT_COMPARE, "the old version gives a different output on each run")
    if {run.output for run in runs["new"]} != old_outputs:
        return Verdict(REJECTED, "the new version gives a different output")

    old, new, control = ([run.seconds for run in runs[arm]] for arm in ARMS)
    # Each new run is compared with the average of the two old runs of its round.
    base = [(a + b) / 2 for a, b in zip(old, control)]
    ratios = [n / b for n, b in zip(new, base)]
    low, high = median_range(ratios)
    noise = max(abs(edge - 1) for edge in median_range([c / o for c, o in zip(control, old)]))
    saved = 1 - median(ratios)
    memory = _memory_change(runs)
    numbers = {
        "old_ms": round(median(base) * 1000, 2),
        "new_ms": round(median(new) * 1000, 2),
        "saved_percent": round(saved * 100, 1),
        "saved_range_percent": (round((1 - high) * 100, 1), round((1 - low) * 100, 1)),
        "noise_percent": round(noise * 100, 1),
        "memory_change_percent": None if memory is None else round(memory, 1),
    }

    if low > 1 and -saved > noise:
        return Verdict(NOT_PROVEN, "the new version is slower", **numbers)
    if saved <= noise:
        return Verdict(NOT_PROVEN, "the difference is not larger than the noise", **numbers)
    if (1 - high) * 100 < min_gain:
        reason = f"the runs do not show a saving of at least {min_gain:g}%"
        return Verdict(NOT_PROVEN, reason, **numbers)
    if (median(base) - median(new)) * 1000 < MIN_SAVED_MS:
        return Verdict(NOT_PROVEN, f"it saves less than {MIN_SAVED_MS} ms", **numbers)
    if memory is not None and memory > max_memory:
        reason = f"it is faster, but uses more than {max_memory:g}% extra memory"
        return Verdict(NOT_PROVEN, reason, **numbers)
    return Verdict(FASTER, "same output, and faster than the noise can explain", **numbers)


def _memory_change(runs: dict[str, list[Run]]) -> float | None:
    old = [run.peak_bytes for arm in ("old", "control") for run in runs[arm]]
    new = [run.peak_bytes for run in runs["new"]]
    if not all(old) or not all(new):
        return None
    return (median(new) / median(old) - 1) * 100


# --- Running the command --------------------------------------------------


def run_once(
    command: list[str],
    folder: Path,
    files: list[str],
    ignore: list[re.Pattern[bytes]],
    timeout: float,
) -> Run:
    before = {name: _written_at(folder / name) for name in files}
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        run_process = _run_windows if os.name == "nt" else _run_posix
        seconds, code, peak, timed_out = run_process(command, folder, out, err, timeout)
        out.seek(0)
        err.seek(0)
        stdout, stderr = out.read(), err.read()

    error = ""
    if timed_out:
        error = f"no result within {timeout:g} seconds"
    elif code:
        last = stderr.decode("utf-8", "replace").strip().splitlines()[-1:]
        error = f"exit code {code}" + (f", {last[0][:200]}" if last else "")

    digest = hashlib.sha256(_masked(stdout, ignore))
    for name in files:
        written = _written_at(folder / name)
        if not error and (written is None or written == before[name]):
            error = f"the command did not write {name}"
        if written is not None:
            content = _masked((folder / name).read_bytes(), ignore)
            digest.update(hashlib.sha256(content).digest())
    return Run(seconds, code, digest.hexdigest(), peak, error)


def _written_at(path: Path) -> int | None:
    return path.stat().st_mtime_ns if path.is_file() else None


def _masked(data: bytes, ignore: list[re.Pattern[bytes]]) -> bytes:
    for pattern in ignore:
        data = pattern.sub(b"", data)
    return data


def _run_posix(command, folder, out, err, timeout):
    """Peak memory is that of the largest single process of the command."""
    start = time.perf_counter()
    process = subprocess.Popen(
        command,
        cwd=folder,
        stdin=subprocess.DEVNULL,
        stdout=out,
        stderr=err,
        start_new_session=True,
    )
    timed_out = threading.Event()

    def stop() -> None:
        timed_out.set()
        _kill_group(process.pid)

    timer = threading.Timer(timeout, stop)
    timer.start()
    try:
        # wait4 reports this child alone. getrusage would keep the highest
        # value of all earlier runs.
        _, status, usage = os.wait4(process.pid, 0)
        seconds = time.perf_counter() - start
    except BaseException:
        _kill_group(process.pid)
        raise
    finally:
        timer.cancel()
    process.returncode = os.waitstatus_to_exitcode(status)
    peak = usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    return seconds, process.returncode, peak, timed_out.is_set()


def _kill_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _run_windows(command, folder, out, err, timeout):
    """Peak memory is that of the command and every process it starts."""
    import ctypes
    from ctypes import wintypes

    class Limits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [
            ("times", ctypes.c_int64 * 2),
            ("flags", wintypes.DWORD),
            ("working_set", ctypes.c_size_t * 2),
            ("active_processes", wintypes.DWORD),
            ("affinity", ctypes.c_size_t),
            ("classes", wintypes.DWORD * 2),
            ("io_counters", ctypes.c_uint64 * 6),
            ("memory_limits", ctypes.c_size_t * 2),
            ("peak_process", ctypes.c_size_t),
            ("peak_job", ctypes.c_size_t),
        ]

    extended, kill_on_close, suspended = 9, 0x2000, 0x4
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    job = wintypes.HANDLE(kernel.CreateJobObjectW(None, None))
    limits = Limits(flags=kill_on_close)
    size = ctypes.sizeof(limits)
    process = None
    try:
        kernel.SetInformationJobObject(job, extended, ctypes.byref(limits), size)
        start = time.perf_counter()
        # Started paused, so that no child can begin outside the job.
        process = subprocess.Popen(
            command,
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            creationflags=suspended,
        )
        handle = wintypes.HANDLE(int(process._handle))
        in_job = kernel.AssignProcessToJobObject(job, handle)
        ctypes.WinDLL("ntdll").NtResumeProcess(handle)
        timed_out = False
        try:
            process.wait(timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
        seconds = time.perf_counter() - start
        read = kernel.QueryInformationJobObject(job, extended, ctypes.byref(limits), size, None)
        peak = limits.peak_job if in_job and read else None
    finally:
        kernel.CloseHandle(job)  # also stops whatever the command left running
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
    return seconds, process.returncode, peak, timed_out


def measure(
    command: list[str],
    old: Path,
    new: Path,
    runs: int,
    files: list[str],
    ignore: list[re.Pattern[bytes]],
    timeout: float,
) -> dict[str, list[Run]]:
    folders = {"old": old, "new": new, "control": old}
    results: dict[str, list[Run]] = {arm: [] for arm in ARMS}
    # Round 0 warms up the caches and is not counted.
    for number in range(runs + 1):
        turn = number % len(ARMS)
        for arm in ARMS[turn:] + ARMS[:turn]:
            run = run_once(command, folders[arm], files, ignore, timeout)
            if run.exit_code or run.error:
                # A failure settles the result, so the remaining runs are not needed.
                return {name: [run] if name == arm else [] for name in ARMS}
            if number:
                results[arm].append(run)
    return results


# --- Command line ---------------------------------------------------------


def report(verdict: Verdict, ignored: list[str]) -> str:
    lines = [f"Verdict: {verdict.status} ({verdict.reason})"]
    if verdict.old_ms is not None:
        low, high = verdict.saved_range_percent
        memory = verdict.memory_change_percent
        lines += [
            f"Time:    {verdict.old_ms:g} ms before, {verdict.new_ms:g} ms after",
            f"Saved:   {verdict.saved_percent:g}% (95% range {low:g}% to {high:g}%)",
            f"Noise:   {verdict.noise_percent:g}% between two runs of the same old code",
            "Memory:  " + ("not measured" if memory is None else f"{memory:+g}% at the peak"),
        ]
    lines += [f"Ignored: output matching {pattern!r}" for pattern in ignored]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        usage="%(prog)s --old DIR --new DIR [options] -- COMMAND [ARGS...]",
    )
    parser.add_argument("--old", type=Path, required=True, help="folder without the change")
    parser.add_argument("--new", type=Path, required=True, help="folder with the change")
    parser.add_argument("--runs", type=int, default=11, help="rounds to count (default 11)")
    parser.add_argument("--min-gain", type=float, default=5.0, help="percent of time to save")
    parser.add_argument("--max-memory", type=float, default=10.0, help="percent of extra memory")
    parser.add_argument("--timeout", type=float, default=300.0, help="seconds for one run")
    parser.add_argument("--file", action="append", default=[], help="result file to compare too")
    parser.add_argument("--ignore", action="append", default=[], help="regex to leave out")
    parser.add_argument("--json", action="store_true", help="print JSON, with every run")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)

    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    old, new = args.old.resolve(), args.new.resolve()
    if not command:
        parser.error("put the command to time after --")
    if args.runs < MIN_RUNS:
        parser.error(f"--runs must be at least {MIN_RUNS}")
    for folder in (old, new):
        if not folder.is_dir():
            parser.error(f"{folder} is not a folder")
    if old == new:
        parser.error("--old and --new are the same folder")
    for part in command:
        for folder in (old, new):
            if str(folder).lower() in part.replace("/", os.sep).lower():
                parser.error(f"{part} points into one copy, so both would run the same code")
    program = shutil.which(command[0])
    if program:
        command = [program, *command[1:]]
    try:
        ignore = [re.compile(pattern.encode()) for pattern in args.ignore]
    except re.error as error:
        parser.error(f"--ignore is not a valid regex: {error}")

    try:
        runs = measure(command, old, new, args.runs, args.file, ignore, args.timeout)
    except OSError as error:
        parser.error(f"cannot start {command[0]}: {error}")
    verdict = judge(runs, args.min_gain, args.max_memory)
    if args.json:
        details = {arm: [asdict(run) for run in runs[arm]] for arm in ARMS}
        print(json.dumps({**asdict(verdict), "ignored": args.ignore, "runs": details}, indent=2))
    else:
        print(report(verdict, args.ignore))
    return EXIT_CODES[verdict.status]


if __name__ == "__main__":
    raise SystemExit(main())
