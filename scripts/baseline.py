#!/usr/bin/env python3
"""One dated record of versions, tests, tokens, routing and speed.

Usage:
  python scripts/baseline.py --out bench/baseline.json   # about a minute
  python scripts/baseline.py --skip-tests --compare bench/baseline.json

`--compare` lists what changed. It compares speed only on the same kind of
machine, and routing only when the prompts are the same. It calls no model.

Exit codes: 0 recorded, 1 the tests failed, 2 the arguments or the old record
cannot be used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RECORD_VERSION = 1
PACKAGES = ("click", "jsonschema", "litellm", "pydantic", "pytest", "sentence-transformers")


def _run(*command: str, timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(
        [*command], cwd=ROOT, capture_output=True, text=True, check=False, timeout=timeout
    )


def _versions() -> dict:
    found = {}
    for name in PACKAGES:
        try:
            found[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            found[name] = None
    package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    commit = _run("git", "rev-parse", "HEAD").stdout.strip() or "unknown"
    changed = _run("git", "status", "--porcelain").stdout.strip()
    return {
        "youcisla-swarm": package["version"],
        "commit": commit,
        "uncommitted_changes": bool(changed),
        "packages": found,
    }


def _test_sets() -> dict:
    """A hash of every test set. A changed hash means older scores do not compare."""
    return {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(
            path.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
        for path in sorted((ROOT / "evals").rglob("*.json*"))
    }


def _tests() -> dict:
    done = _run(sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider")
    lines = done.stdout.strip().splitlines()
    summary = lines[-1] if lines else ""
    counts = {
        word: int(n) for n, word in re.findall(r"(\d+) (passed|failed|skipped|error)", summary)
    }
    return {"exit_code": done.returncode, **counts}


def _tokens() -> dict:
    from youcisla_swarm.context import overhead
    from youcisla_swarm.indexer import build_index

    index = build_index(ROOT / "skills")
    return overhead(index.skills, index.skill_paths)


def _script(name: str, *arguments: str) -> dict:
    done = _run(sys.executable, str(ROOT / "scripts" / name), *arguments)
    try:
        return json.loads(done.stdout)
    except ValueError as exc:
        raise SystemExit(f"error: {name} gave no report: {done.stderr[-500:]}") from exc


def record(*, tests: bool, iterations: int) -> dict:
    routing = _script("swarm-route-eval.py", "--json")
    speed = _script("bench.py", "--iterations", str(iterations), "--json")
    return {
        "record_version": RECORD_VERSION,
        "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "versions": _versions(),
        "environment": speed["environment"],
        "test_sets": _test_sets(),
        "tests": _tests() if tests else None,
        "tokens": _tokens(),
        "routing": {"labelled": routing["metrics"]["all"], "everyday": routing["everyday"]},
        "speed": speed["metrics"],
    }


def _numbers(value: object, name: str = "") -> dict[str, float]:
    """Every number of a nested record under one dotted name."""
    if isinstance(value, dict):
        found = {}
        for key, child in value.items():
            found.update(_numbers(child, f"{name}.{key}" if name else str(key)))
        return found
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return {name: value}
    return {}


def differences(old: dict, new: dict) -> tuple[list[dict], list[str]]:
    """Changed numbers, and the parts that were left out with the reason."""
    if old.get("record_version") != RECORD_VERSION:
        raise ValueError("the old record has another format")
    parts, notes = ["tokens"], []
    if old.get("tests") and new.get("tests"):
        parts.append("tests")
    else:
        notes.append("tests: not run in both records")
    if old["test_sets"] == new["test_sets"]:
        parts.append("routing")
    else:
        notes.append("routing: the test sets changed")
    if old["environment"] == new["environment"]:
        parts.append("speed")
    else:
        notes.append("speed: another kind of machine or Python version")
    changes = []
    for part in parts:
        before, after = _numbers(old[part], part), _numbers(new[part], part)
        for name in sorted(before.keys() & after.keys()):
            if name.endswith((".samples", "mean_ms")) or before[name] == after[name]:
                continue
            changes.append({"name": name, "before": before[name], "after": after[name]})
    return changes, notes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record versions, tests, tokens and speed")
    parser.add_argument("--out", type=Path, help="write the record here")
    parser.add_argument("--compare", type=Path, help="list the changes since this record")
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--iterations", type=int, default=5)
    args = parser.parse_args(argv)
    old = None
    if args.compare:
        try:
            old = json.loads(args.compare.read_text(encoding="utf-8"))
            if old.get("record_version") != RECORD_VERSION:
                raise ValueError("another format")
        except (AttributeError, OSError, ValueError) as exc:
            print(f"error: {args.compare} cannot be used: {exc}", file=sys.stderr)
            return 2
    new = record(tests=not args.skip_tests, iterations=max(1, args.iterations))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(new, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.out}")
    if old is not None:
        changes, notes = differences(old, new)
        for change in changes:
            print(f"{change['name']}: {change['before']} -> {change['after']}")
        for note in notes:
            print(f"not compared: {note}")
    elif not args.out:
        print(json.dumps(new, indent=2))
    return 1 if new["tests"] and new["tests"]["exit_code"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
