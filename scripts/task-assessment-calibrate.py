#!/usr/bin/env python3
"""Evaluate/check deterministic task-assessment calibration labels (S3-04)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_foundry.task_assessment import evaluate_calibration

DEFAULT_FIXTURE = ROOT / "evals" / "assessment" / "calibration.json"
DEFAULT_RESULTS = ROOT / "evals" / "assessment" / "calibration-results.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def build_results(fixture_path: Path) -> dict[str, Any]:
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    cases = list(fixture.get("cases") or [])
    evaluation = evaluate_calibration(cases)
    return {
        "schema_version": 1,
        "fixture_sha256": _sha256(fixture_path),
        "author": fixture.get("author"),
        "independence": fixture.get("independence"),
        "confidence_note": "Heuristic labels only; not calibrated probabilities.",
        "totals": evaluation["totals"],
        "cases": evaluation["cases"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    results = build_results(args.fixture.resolve())
    rendered = json.dumps(results, indent=2, sort_keys=True) + "\n"
    if args.check:
        path = args.out if args.out is not None else DEFAULT_RESULTS
        if not path.is_file():
            print(f"calibration results missing: {path}", file=sys.stderr)
            return 2
        if path.read_text(encoding="utf-8") != rendered:
            print(f"calibration results stale: {path}", file=sys.stderr)
            return 1
        print(f"calibration results current: {path}")
        return 0
    out = args.out if args.out is not None else DEFAULT_RESULTS
    if args.out is not None or not args.json:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(rendered, encoding="utf-8", newline="\n")
        print(f"calibration results written: {out}")
    if args.json:
        print(json.dumps(results["totals"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
