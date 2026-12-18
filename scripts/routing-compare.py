#!/usr/bin/env python3
"""Compare deterministic routing modes on the frozen benchmark (S3-02)."""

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

from agent_foundry import catalog
from agent_foundry.router_variants import MODES, evaluate_benchmark_modes

DEFAULT_BENCHMARK = ROOT / "evals" / "routing" / "benchmark.json"
DEFAULT_OUT = ROOT / "evals" / "routing" / "mode-comparison.json"
NEGATIVE_TRIGGERS = ROOT / "evals" / "routing" / "negative-triggers.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _load_negative_triggers(root: Path) -> tuple[dict[str, list[str]], dict[str, Any]]:
    path = root / "evals" / "routing" / "negative-triggers.json"
    if not path.is_file():
        return {}, {"path": None, "sha256": None, "skills": 0}
    data = json.loads(path.read_text(encoding="utf-8"))
    raw = data.get("triggers") if isinstance(data, dict) else None
    triggers = {
        str(skill_id): [str(pattern) for pattern in patterns]
        for skill_id, patterns in (raw or {}).items()
        if isinstance(patterns, list)
    }
    return triggers, {
        "path": "evals/routing/negative-triggers.json",
        "sha256": _sha256(path),
        "skills": len(triggers),
        "author": data.get("author") if isinstance(data, dict) else None,
    }


def _skills_payload(
    root: Path,
) -> tuple[list[dict[str, Any]], dict[str, int], dict[str, str], dict[str, Any]]:
    skills: list[dict[str, Any]] = []
    body_tokens: dict[str, int] = {}
    bodies: dict[str, str] = {}
    negative_config, trigger_meta = _load_negative_triggers(root)
    for entry in catalog.iter_skills(root / "skills", repo_root=root):
        manifest = entry.manifest
        negative = entry.frontmatter.get("negative_triggers")
        if not isinstance(negative, list):
            negative = []
        negative = [str(item) for item in negative] + negative_config.get(manifest["id"], [])
        skills.append(
            {
                "id": manifest["id"],
                "name": manifest["name"],
                "description": manifest["description"],
                "trigger_patterns": manifest["trigger_patterns"],
                "estimated_token_cost": manifest["estimated_token_cost"],
                "negative_triggers": negative,
            }
        )
        body_tokens[manifest["id"]] = max(1, (len(entry.body.encode("utf-8")) + 3) // 4)
        bodies[manifest["id"]] = entry.body
    return skills, body_tokens, bodies, trigger_meta


def strip_latency(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: strip_latency(v) for k, v in value.items() if k != "latency_ms"}
    if isinstance(value, list):
        return [strip_latency(item) for item in value]
    return value


def build_comparison(root: Path, benchmark_path: Path) -> dict[str, Any]:
    benchmark = json.loads(benchmark_path.read_text(encoding="utf-8"))
    skills, body_tokens, bodies, trigger_meta = _skills_payload(root)
    comparison = evaluate_benchmark_modes(benchmark, skills, body_tokens=body_tokens)
    experiment = evaluate_benchmark_modes(
        benchmark,
        skills,
        modes=("lexical",),
        body_tokens=body_tokens,
        allow_body_rerank=True,
        bodies=bodies,
    )
    comparison["body_rerank_experiment"] = {
        "default_enabled": False,
        "mode": "lexical",
        "metrics": {
            split: experiment["modes"]["lexical"][split]["metrics"]
            for split in ("all", "dev", "holdout")
        },
        "note": "Opt-in deterministic body-overlap bonus evaluated separately; default comparison remains body-rerank off.",
    }
    comparison["negative_trigger_config"] = trigger_meta
    comparison["benchmark"] = {
        "id": benchmark.get("benchmark_id"),
        "version": benchmark.get("version"),
        "fixture_sha256": _sha256(benchmark_path),
        "cases": len(benchmark.get("cases") or []),
    }
    return comparison


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--benchmark", type=Path, default=DEFAULT_BENCHMARK)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    comparison = build_comparison(root, args.benchmark.resolve())
    rendered = json.dumps(comparison, indent=2, sort_keys=True) + "\n"
    if args.check:
        path = (
            args.out
            if args.out is not None
            else root / "evals" / "routing" / "mode-comparison.json"
        )
        if not path.is_file():
            print(f"mode comparison missing: {path}", file=sys.stderr)
            return 2
        committed = json.loads(path.read_text(encoding="utf-8"))
        if strip_latency(committed) != strip_latency(comparison):
            print(f"mode comparison deterministic fields are stale: {path}", file=sys.stderr)
            return 1
        print(f"mode comparison current (latency excluded): {path}")
        return 0
    out = args.out if args.out is not None else root / "evals" / "routing" / "mode-comparison.json"
    if args.out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(rendered, encoding="utf-8", newline="\n")
        print(f"mode comparison written: {out}")
    if args.json:
        summary = {
            mode: {
                split: comparison["modes"][mode][split]["metrics"]
                for split in ("all", "dev", "holdout")
            }
            for mode in MODES
        }
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        print(
            "mode      split   top-1   top-3   precision recall  false-act  abstain  protected-fail"
        )
        for mode in MODES:
            for split in ("all", "dev", "holdout"):
                m = comparison["modes"][mode][split]["metrics"]
                print(
                    f"{mode:<9} {split:<7} {m['top1_rate']:>5.1%}   {m['top3_rate']:>5.1%}   "
                    f"{m['precision']:>5.1%}    {m['recall']:>5.1%}   "
                    f"{m['false_activation_rate']:>6.1%}    {m['correct_abstention_rate']:>5.1%}   "
                    f"{m['protected_failures']}/{m['protected_cases']}"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
