#!/usr/bin/env python3
"""Offline routing evaluation for the Agent Foundry skill corpus.

Builds the real skill index from disk and ranks it with ``planner.rank_skills``
on the pure lexical path: no provider call, no semantic model, no graph file,
and no LLM rerank. It reports top-1, top-3 (acceptable top-3), strict top-3 and
MRR, prints every per-skill top-1 miss and the most common confusions, and can
gate a committed baseline for regressions.

Modes:
  (default)          human-readable report, exit 0
  --check            regression gate against evals/routing/baseline.json
  --update-baseline  rewrite the committed baseline after a reviewed change
  --json             machine-readable result on stdout (combines with --check)
  --self-test        offline checks: corpus schema, determinism, gate logic
  --benchmark PATH   AF-001 benchmark mode (benchmark.json + gates.json +
                     baseline_results.json): top-1/top-3, false/missed
                     activation, abstention, protected subset, Wilson
                     intervals, false-activation token cost, latency.

Exit codes: 0 ok, 1 gate/corpus failure, 2 usage or configuration error.

Routing evidence proves *selection*, not task outcome. It is not an efficacy
claim and must never be presented as one.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import re
import statistics
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent_foundry.config import PlannerConfig
from agent_foundry.indexer import build_index
from agent_foundry.models import SkillIndex
from agent_foundry.planner import rank_skills

DEFAULT_PROMPTS = REPO_ROOT / "evals" / "routing" / "prompts.jsonl"
DEFAULT_BASELINE = REPO_ROOT / "evals" / "routing" / "baseline.json"
DEFAULT_THRESHOLDS = REPO_ROOT / "evals" / "routing" / "thresholds.json"
DEFAULT_SKILLS = REPO_ROOT / "skills"
DEFAULT_BENCHMARK = REPO_ROOT / "evals" / "routing" / "benchmark.json"
DEFAULT_BENCHMARK_BASELINE = REPO_ROOT / "evals" / "routing" / "baseline_results.json"
DEFAULT_BENCHMARK_GATES = REPO_ROOT / "evals" / "routing" / "gates.json"
BENCHMARK_SCHEMA_VERSION = 2
BENCHMARK_KINDS = ("positive", "ambiguous", "negative")
BENCHMARK_MIN_HOLDOUT = 0.20
BENCHMARK_MAX_HOLDOUT = 0.35
WILSON_Z = 1.959963984540054

SCHEMA_VERSION = 1
SPLITS = ("all", "dev", "holdout")
REQUIRED_FIELDS = (
    "id",
    "prompt",
    "expected_skill",
    "acceptable_top3",
    "hard_negatives",
    "split",
)
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
MIN_CASES = 100
MIN_HOLDOUT_FRACTION = 0.20
MAX_HOLDOUT_FRACTION = 0.35
MRR_DIGITS = 6


def _round(value: float) -> float:
    return round(float(value), MRR_DIGITS)


def load_prompts(path: Path) -> list[dict]:
    """Read and parse the JSONL corpus. Raises SystemExit(2) on syntax errors."""
    if not path.is_file():
        print(f"error: prompt corpus not found: {path}", file=sys.stderr)
        raise SystemExit(2)
    cases: list[dict] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            print(f"error: {path.name}:{lineno}: invalid JSON: {exc}", file=sys.stderr)
            raise SystemExit(2) from exc
        if not isinstance(item, dict):
            print(f"error: {path.name}:{lineno}: row is not an object", file=sys.stderr)
            raise SystemExit(2)
        cases.append(item)
    return cases


def corpus_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def skill_ids(index: SkillIndex) -> dict[str, dict]:
    """Map skill id -> {category, license} for real skills."""
    out: dict[str, dict] = {}
    for skill in index.skills:
        if skill.is_fallback:
            continue
        out[skill.id] = {"category": skill.category, "license": skill.license}
    return out


def validate_corpus(
    cases: list[dict],
    index: SkillIndex,
    *,
    source: str = "prompts.jsonl",
) -> tuple[list[str], dict]:
    """Validate the corpus contract against the live index. Returns errors and stats."""
    errors: list[str] = []
    skills = skill_ids(index)
    core = sorted(sid for sid, meta in skills.items() if meta["category"] == "core")
    optional = sorted(sid for sid, meta in skills.items() if meta["category"] == "optional")
    seen_ids: set[str] = set()
    seen_prompts: set[str] = set()
    split_counts: Counter = Counter()
    expected_counts: Counter = Counter()

    for position, case in enumerate(cases, 1):
        where = f"{source}:row {position}"
        missing = [field for field in REQUIRED_FIELDS if field not in case]
        if missing:
            errors.append(f"{where}: missing fields: {', '.join(missing)}")
            continue
        case_id = case["id"]
        if not isinstance(case_id, str) or not ID_RE.match(case_id):
            errors.append(f"{where}: invalid id {case_id!r} (lowercase kebab-case)")
            continue
        if case_id in seen_ids:
            errors.append(f"{where}: duplicate id {case_id!r}")
        seen_ids.add(case_id)
        where = f"{source}:{case_id}"

        prompt = case["prompt"]
        if not isinstance(prompt, str) or not 15 <= len(prompt.strip()) <= 500:
            errors.append(f"{where}: prompt must be a string of 15-500 characters")
            continue
        normalized = " ".join(prompt.lower().split())
        if normalized in seen_prompts:
            errors.append(f"{where}: duplicate prompt text")
        seen_prompts.add(normalized)

        expected = case["expected_skill"]
        if not isinstance(expected, str) or expected not in skills:
            errors.append(f"{where}: expected_skill {expected!r} is not a real skill")
            continue
        accepted = case["acceptable_top3"]
        if not isinstance(accepted, list) or not accepted:
            errors.append(f"{where}: acceptable_top3 must be a non-empty list")
            continue
        bad = [sid for sid in accepted if not isinstance(sid, str) or sid not in skills]
        if bad:
            errors.append(f"{where}: acceptable_top3 has unknown ids {bad}")
        if expected not in accepted:
            errors.append(f"{where}: acceptable_top3 must include expected_skill")
        negatives = case["hard_negatives"]
        if not isinstance(negatives, list):
            errors.append(f"{where}: hard_negatives must be a list")
        else:
            bad_neg = [sid for sid in negatives if not isinstance(sid, str) or sid not in skills]
            if bad_neg:
                errors.append(f"{where}: hard_negatives has unknown ids {bad_neg}")
            # A hard negative may also be an acceptable top-3 alternative: it is
            # the "tempting but wrong for top-1" pick that disambiguation tests.
            if expected in negatives:
                errors.append(f"{where}: hard_negatives must not include expected_skill")

        split = case["split"]
        if split not in ("dev", "holdout"):
            errors.append(f"{where}: split must be 'dev' or 'holdout', got {split!r}")
        else:
            split_counts[split] += 1
        expected_counts[expected] += 1
        if not isinstance(case.get("notes"), str) or not case.get("notes", "").strip():
            errors.append(f"{where}: notes must be a non-empty string")

    total = len(cases)
    if total < MIN_CASES:
        errors.append(f"{source}: {total} cases; at least {MIN_CASES} are required")
    covered = set(expected_counts)
    uncovered = sorted(set(skills) - covered)
    if uncovered:
        errors.append(f"{source}: no labelled case covers: {', '.join(uncovered)}")
    for skill_id in core:
        if expected_counts[skill_id] < 2:
            errors.append(
                f"{source}: core skill {skill_id!r} has {expected_counts[skill_id]} "
                "case(s); at least 2 are required"
            )
    holdout = split_counts.get("holdout", 0)
    fraction = holdout / total if total else 0.0
    if total and not MIN_HOLDOUT_FRACTION <= fraction <= MAX_HOLDOUT_FRACTION:
        errors.append(
            f"{source}: holdout fraction {fraction:.3f} outside "
            f"[{MIN_HOLDOUT_FRACTION}, {MAX_HOLDOUT_FRACTION}]"
        )

    stats = {
        "path": source,
        "sha256": "",
        "cases": total,
        "splits": {split: split_counts.get(split, 0) for split in ("dev", "holdout")},
        "holdout_fraction": _round(fraction),
        "skills_covered": len(covered),
        "core_skills_covered": len(set(core) & covered),
        "optional_skills_covered": len(set(optional) & covered),
    }
    return errors, stats


def _ranked_ids(prompt: str, index: SkillIndex, cfg: PlannerConfig) -> list[str]:
    ranked = rank_skills(
        prompt,
        index,
        cfg,
        graph_path=None,
        weights=None,
        rerank_model=None,
        limit=max(len(index.skills), 1),
    )
    return [item.skill_id for item in ranked]


def evaluate(cases: list[dict], index: SkillIndex, cfg: PlannerConfig) -> dict:
    """Score every case once. No timestamps: the metrics block is deterministic."""
    rows: list[dict] = []
    for case in cases:
        ranked = _ranked_ids(case["prompt"], index, cfg)
        expected = case["expected_skill"]
        top3 = ranked[:3]
        rank = ranked.index(expected) + 1 if expected in ranked else None
        rr = 1.0 / rank if rank else 0.0
        rows.append(
            {
                "id": case["id"],
                "split": case["split"],
                "prompt": case["prompt"],
                "expected": expected,
                "acceptable_top3": list(case["acceptable_top3"]),
                "hard_negatives": list(case["hard_negatives"]),
                "predicted": ranked[0] if ranked else None,
                "ranked_top3": top3,
                "rank": rank,
                "rr": rr,
                "top1": bool(ranked) and ranked[0] == expected,
                "top3": any(sid in top3 for sid in case["acceptable_top3"]),
                "top3_strict": expected in top3,
                "hard_negative_hit": bool(ranked) and ranked[0] in case["hard_negatives"],
            }
        )

    def metrics(subset: list[dict]) -> dict:
        count = len(subset)
        if count == 0:
            return {
                "cases": 0,
                "top1": 0,
                "top1_rate": 0.0,
                "top3": 0,
                "top3_rate": 0.0,
                "top3_strict": 0,
                "top3_strict_rate": 0.0,
                "mrr": 0.0,
            }
        top1 = sum(1 for row in subset if row["top1"])
        top3 = sum(1 for row in subset if row["top3"])
        strict = sum(1 for row in subset if row["top3_strict"])
        mrr = sum(row["rr"] for row in subset) / count
        return {
            "cases": count,
            "top1": top1,
            "top1_rate": _round(top1 / count),
            "top3": top3,
            "top3_rate": _round(top3 / count),
            "top3_strict": strict,
            "top3_strict_rate": _round(strict / count),
            "mrr": _round(mrr),
        }

    split_metrics = {"all": metrics(rows)}
    for split in ("dev", "holdout"):
        split_metrics[split] = metrics([row for row in rows if row["split"] == split])

    per_skill: dict[str, dict] = {}
    for skill_id in sorted(skill_ids(index)):
        own = [row for row in rows if row["expected"] == skill_id]
        per_skill[skill_id] = {
            "cases": len(own),
            "top1": sum(1 for row in own if row["top1"]),
            "top3": sum(1 for row in own if row["top3"]),
            "failures": [row["id"] for row in own if not row["top1"]],
        }

    confusion_counter: Counter = Counter(
        (row["expected"], row["predicted"])
        for row in rows
        if row["predicted"] is not None and row["predicted"] != row["expected"]
    )
    confusions = [
        [expected, predicted, count]
        for (expected, predicted), count in sorted(
            confusion_counter.items(), key=lambda item: (-item[1], item[0])
        )[:10]
    ]

    failures = [
        {
            "id": row["id"],
            "prompt": row["prompt"],
            "expected": row["expected"],
            "acceptable_top3": row["acceptable_top3"],
            "predicted": row["predicted"],
            "rank": row["rank"],
            "ranked_top3": row["ranked_top3"],
            "hard_negative_hit": row["hard_negative_hit"],
        }
        for row in rows
        if not row["top1"]
    ]
    hard_negative_hits = [
        {"id": row["id"], "expected": row["expected"], "predicted": row["predicted"]}
        for row in rows
        if row["hard_negative_hit"]
    ]

    config = {
        "semantic_enabled": bool(cfg.semantic_enabled),
        "rerank_enabled": bool(cfg.rerank_enabled),
        "graph_path": None,
        "pattern_match_weight": cfg.pattern_match_weight,
        "name_in_prompt_boost": cfg.name_in_prompt_boost,
        "cost_penalty_divisor": cfg.cost_penalty_divisor,
    }
    return {
        "metrics": split_metrics,
        "per_skill": per_skill,
        "confusions": confusions,
        "failures": failures,
        "hard_negative_hits": hard_negative_hits,
        "config": config,
    }


def default_thresholds() -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "global_drop_allowance": 0.05,
        "mrr_drop_allowance": 0.05,
        "per_skill_min_cases": 2,
        "per_skill_floor_drop": 1,
        "splits_gated": ["all", "dev", "holdout"],
        "absolute_top1_min": 0.0,
        "absolute_top3_min": 0.0,
    }


def load_thresholds(path: Path) -> dict:
    if not path.is_file():
        print(f"error: thresholds file not found: {path}", file=sys.stderr)
        raise SystemExit(2)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"error: invalid thresholds JSON: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    if data.get("schema_version") != SCHEMA_VERSION:
        print(
            "error: thresholds schema_version must be "
            f"{SCHEMA_VERSION}, got {data.get('schema_version')!r}",
            file=sys.stderr,
        )
        raise SystemExit(2)
    merged = default_thresholds()
    merged.update({key: data[key] for key in data if key in merged})
    return merged


def gate_check(result: dict, baseline: dict, thresholds: dict) -> list[str]:
    """Return human-readable gate failures. Empty list means the gate passes."""
    failures: list[str] = []
    baseline_corpus = baseline.get("corpus", {})
    current_corpus = result.get("corpus", {})
    if baseline_corpus.get("sha256") != current_corpus.get("sha256"):
        failures.append(
            "corpus changed: "
            f"{str(current_corpus.get('sha256', '?'))[:12]} != baseline "
            f"{str(baseline_corpus.get('sha256', '?'))[:12]}; review the diff and "
            "re-run --update-baseline"
        )
    baseline_metrics = baseline.get("metrics", {})
    for split in thresholds.get("splits_gated", []):
        base = baseline_metrics.get(split)
        now = result["metrics"].get(split)
        if not isinstance(base, dict) or not isinstance(now, dict):
            failures.append(f"baseline is missing metrics for split {split!r}")
            continue
        for key, allowance_key in (
            ("top1_rate", "global_drop_allowance"),
            ("top3_rate", "global_drop_allowance"),
            ("mrr", "mrr_drop_allowance"),
        ):
            allowance = float(thresholds[allowance_key])
            drop = float(base.get(key, 0.0)) - float(now.get(key, 0.0))
            if drop > allowance + 1e-9:
                failures.append(
                    f"{split}.{key} regressed by {drop:.3f} "
                    f"(baseline {base.get(key):.3f} -> {now.get(key):.3f}; "
                    f"allowed drop {allowance:.3f})"
                )

    base_per_skill = baseline.get("per_skill", {})
    current_per_skill = result["per_skill"]
    min_cases = int(thresholds.get("per_skill_min_cases", 2))
    floor_drop = int(thresholds.get("per_skill_floor_drop", 1))
    for skill_id in sorted(base_per_skill):
        base = base_per_skill[skill_id]
        now = current_per_skill.get(skill_id)
        if now is None:
            failures.append(f"per-skill floor: {skill_id} disappeared from the index")
            continue
        if int(base.get("cases", 0)) < min_cases:
            continue
        drop = int(base.get("top1", 0)) - int(now.get("top1", 0))
        if drop > floor_drop:
            failures.append(
                f"per-skill floor: {skill_id} lost {drop} top-1 hit(s) "
                f"(baseline {base.get('top1')}/{base.get('cases')} -> "
                f"{now.get('top1')}/{now.get('cases')}; allowed drop {floor_drop})"
            )

    absolute_top1 = float(thresholds.get("absolute_top1_min", 0.0))
    absolute_top3 = float(thresholds.get("absolute_top3_min", 0.0))
    all_metrics = result["metrics"]["all"]
    if absolute_top1 and all_metrics["top1_rate"] < absolute_top1:
        failures.append(
            f"absolute floor: top-1 rate {all_metrics['top1_rate']:.3f} < {absolute_top1:.3f}"
        )
    if absolute_top3 and all_metrics["top3_rate"] < absolute_top3:
        failures.append(
            f"absolute floor: top-3 rate {all_metrics['top3_rate']:.3f} < {absolute_top3:.3f}"
        )
    return failures


def _git_revision() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    revision = proc.stdout.strip()
    return revision or "unknown"


def build_baseline(result: dict) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": "foundry-route-eval",
        "corpus": result["corpus"],
        "config": result["config"],
        "metrics": result["metrics"],
        "per_skill": {
            skill_id: {
                "cases": row["cases"],
                "top1": row["top1"],
                "top3": row["top3"],
            }
            for skill_id, row in result["per_skill"].items()
        },
        "confusions": result["confusions"],
        "measured_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "revision": _git_revision(),
        "environment": {
            "python": f"{sys.version_info.major}.{sys.version_info.minor}",
            "platform": platform.system().lower() or "unknown",
        },
    }


def write_baseline(path: Path, baseline: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _print_run_header(result: dict) -> None:
    corpus = result["corpus"]
    splits = corpus["splits"]
    print("Routing evaluation (offline, lexical path only: no provider, no rerank)")
    print(
        f"corpus: {corpus['cases']} cases "
        f"(dev {splits['dev']}, holdout {splits['holdout']}; "
        f"holdout {corpus['holdout_fraction']:.1%})"
    )
    print(
        f"skills: {corpus['skills_covered']} covered "
        f"({corpus['core_skills_covered']} core, "
        f"{corpus['optional_skills_covered']} optional)"
    )
    print(f"corpus sha256: {corpus['sha256']}")
    print("split   cases   top-1   top-3   strict-3   MRR")


def _print_metrics(result: dict) -> None:
    for split in SPLITS:
        row = result["metrics"][split]
        print(
            f"{split:<7} {row['cases']:>5}   {row['top1_rate']:>5.1%}   "
            f"{row['top3_rate']:>5.1%}   {row['top3_strict_rate']:>6.1%}   "
            f"{row['mrr']:>5.3f}"
        )


def _print_failures(result: dict) -> None:
    failures = result["failures"]
    print()
    print(f"Per-skill top-1 misses ({len(failures)} cases):")
    by_skill: dict[str, list[dict]] = {}
    for row in failures:
        by_skill.setdefault(row["expected"], []).append(row)
    for skill_id in sorted(by_skill, key=lambda sid: (-len(by_skill[sid]), sid)):
        rows = by_skill[skill_id]
        detail = "; ".join(
            f"{row['id']} -> {row['predicted']} (rank {row['rank']})" for row in rows
        )
        print(f"  [{skill_id}] {len(rows)} miss(es): {detail}")
    if result["confusions"]:
        print()
        print("Top confusions (expected -> predicted):")
        for expected, predicted, count in result["confusions"]:
            print(f"  {count}x {expected} -> {predicted}")
    if result["hard_negative_hits"]:
        print()
        print("Hard negatives taken as top-1:")
        for row in result["hard_negative_hits"]:
            print(f"  {row['id']}: expected {row['expected']}, got {row['predicted']}")


def _corpus_result(prompts_path: Path, skills_path: Path) -> tuple[dict, list[str]]:
    cases = load_prompts(prompts_path)
    index = build_index(skills_path, strict=False)
    errors, stats = validate_corpus(cases, index, source=str(prompts_path.name))
    stats["sha256"] = corpus_digest(prompts_path)
    try:
        stats["path"] = prompts_path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        stats["path"] = prompts_path.name
    cfg = PlannerConfig(semantic_enabled=False, rerank_enabled=False)
    result = evaluate(cases, index, cfg)
    result["corpus"] = stats
    return result, errors + [f"index warning: {warn}" for warn in index.warnings]


def _print_gate(failures: list[str]) -> None:
    print()
    if failures:
        print("GATE FAILED:")
        for failure in failures:
            print(f"  - {failure}")
    else:
        print("GATE PASSED: routing metrics meet the regression thresholds.")


def _self_test(prompts_path: Path, skills_path: Path) -> int:
    checks: list[str] = []
    cases = load_prompts(prompts_path)
    index = build_index(skills_path, strict=False)
    errors, stats = validate_corpus(cases, index)
    if errors:
        print("self-test failed: corpus validation")
        for error in errors:
            print(f"  - {error}")
        return 1
    checks.append(f"corpus contract ({stats['cases']} cases)")

    cfg = PlannerConfig(semantic_enabled=False, rerank_enabled=False)
    first = evaluate(cases, index, cfg)
    second = evaluate(cases, index, cfg)
    if first["metrics"] != second["metrics"]:
        print("self-test failed: evaluation is not deterministic")
        return 1
    checks.append("deterministic metrics across two runs")

    if json.dumps(first, sort_keys=True) != json.dumps(second, sort_keys=True):
        print("self-test failed: JSON serialisation is not stable")
        return 1
    checks.append("stable JSON serialisation")

    if "litellm" in sys.modules or "sentence_transformers" in sys.modules:
        print("self-test failed: a provider or semantic module was imported")
        return 1
    checks.append("no provider or semantic import")

    digest = corpus_digest(prompts_path)
    first["corpus"] = {"sha256": digest}
    perfect = {
        "corpus": {"sha256": digest},
        "metrics": {split: {"top1_rate": 1.0, "top3_rate": 1.0, "mrr": 1.0} for split in SPLITS},
        "per_skill": {skill_id: {"cases": 2, "top1": 2} for skill_id in skill_ids(index)},
    }
    thresholds = default_thresholds()
    failing = gate_check(first, perfect, thresholds)
    if not any("regressed" in failure for failure in failing):
        print("self-test failed: gate did not detect a simulated regression")
        return 1
    checks.append("gate detects a simulated regression")

    matching = {
        "corpus": {"sha256": digest},
        "metrics": first["metrics"],
        "per_skill": {
            skill_id: {"cases": row["cases"], "top1": row["top1"]}
            for skill_id, row in first["per_skill"].items()
        },
    }
    if gate_check(first, matching, thresholds):
        print("self-test failed: gate rejected an unchanged baseline")
        return 1
    checks.append("gate passes an unchanged baseline")

    stale = dict(matching)
    stale["corpus"] = {"sha256": "0" * 64}
    if not gate_check(first, stale, thresholds):
        print("self-test failed: gate ignored a corpus hash change")
        return 1
    checks.append("gate detects a corpus hash change")

    print("self-test ok:")
    for check in checks:
        print(f"  - {check}")
    return 0


# ---------------------------------------------------------------------------
# AF-001 benchmark mode (schema v2): activation/abstention/protected metrics
# ---------------------------------------------------------------------------

BASE_METRIC_KEYS = (
    "cases",
    "positive_cases",
    "ambiguous_cases",
    "negative_cases",
    "skill_bearing_cases",
    "top1_correct",
    "top1_rate",
    "top3_correct",
    "top3_rate",
    "missed_activations",
    "missed_activation_rate",
    "false_activations",
    "false_activation_rate",
    "correct_abstentions",
    "correct_abstention_rate",
    "protected_cases",
    "protected_failures",
    "protected_failure_ids",
    "exact_abstain_all",
)
ROUTER_SOURCE_FILES = (
    "agent_foundry/planner.py",
    "agent_foundry/catalog.py",
    "agent_foundry/indexer.py",
    "agent_foundry/models.py",
    "agent_foundry/config.py",
)


def _normalized_sha256(path: Path) -> str:
    """SHA-256 over UTF-8 bytes with CRLF normalized to LF (fresh-clone stable)."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load_benchmark(path: Path) -> dict:
    if not path.is_file():
        print(f"error: benchmark not found: {path}", file=sys.stderr)
        raise SystemExit(2)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"error: invalid benchmark JSON: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    if not isinstance(data, dict) or data.get("schema_version") != BENCHMARK_SCHEMA_VERSION:
        print(
            f"error: benchmark must be a schema_version {BENCHMARK_SCHEMA_VERSION} object",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return data


def validate_benchmark(benchmark: dict, index: SkillIndex) -> tuple[list[str], dict]:
    errors: list[str] = []
    cases = benchmark.get("cases")
    if not isinstance(cases, list) or not cases:
        return ["benchmark has no cases"], {}
    skills = skill_ids(index)
    seen_ids: set[str] = set()
    seen_prompts: set[str] = set()
    split_counts: Counter = Counter()
    kind_counts: Counter = Counter()
    protected_ids: list[str] = []
    for position, case in enumerate(cases, 1):
        where = f"case row {position}"
        if not isinstance(case, dict):
            errors.append(f"{where}: not an object")
            continue
        for field in (
            "id",
            "prompt",
            "kind",
            "expected_skill",
            "acceptable_top3",
            "acceptable_outcomes",
            "split",
        ):
            if field not in case:
                errors.append(f"{where}: missing field {field}")
                break
        else:
            case_id = case["id"]
            if not isinstance(case_id, str) or not ID_RE.match(case_id):
                errors.append(f"{where}: invalid id {case_id!r}")
                continue
            if case_id in seen_ids:
                errors.append(f"{where}: duplicate id {case_id!r}")
            seen_ids.add(case_id)
            where = case_id
            prompt = case["prompt"]
            if not isinstance(prompt, str) or not 15 <= len(prompt.strip()) <= 500:
                errors.append(f"{where}: prompt must be 15-500 characters")
                continue
            normalized = " ".join(prompt.lower().split())
            if normalized in seen_prompts:
                errors.append(f"{where}: duplicate prompt text")
            seen_prompts.add(normalized)
            kind = case["kind"]
            if kind not in BENCHMARK_KINDS:
                errors.append(f"{where}: invalid kind {kind!r}")
                continue
            kind_counts[kind] += 1
            split = case["split"]
            if split not in ("dev", "holdout"):
                errors.append(f"{where}: split must be dev or holdout")
            else:
                split_counts[split] += 1
            expected = case["expected_skill"]
            accepted = case["acceptable_top3"]
            outcomes = case["acceptable_outcomes"]
            if not isinstance(accepted, list):
                errors.append(f"{where}: acceptable_top3 must be a list")
                continue
            if not isinstance(outcomes, list) or not outcomes:
                errors.append(f"{where}: acceptable_outcomes must be a non-empty list")
                continue
            bad = [sid for sid in accepted if sid not in skills]
            if bad:
                errors.append(f"{where}: acceptable_top3 has unknown ids {bad}")
            for sid in case.get("required_skills") or []:
                if sid not in skills:
                    errors.append(f"{where}: required_skills has unknown id {sid!r}")
            for sid in case.get("exclusions") or []:
                if sid not in skills:
                    errors.append(f"{where}: exclusions has unknown id {sid!r}")
            if kind == "negative":
                if expected is not None:
                    errors.append(f"{where}: negative case must have null expected_skill")
                if accepted:
                    errors.append(f"{where}: negative case must have empty acceptable_top3")
                if outcomes != ["ABSTAIN"]:
                    errors.append(f"{where}: negative case outcomes must be ['ABSTAIN']")
            else:
                if expected not in skills:
                    errors.append(f"{where}: expected_skill {expected!r} is not a real skill")
                elif expected not in accepted:
                    errors.append(f"{where}: acceptable_top3 must include expected_skill")
                elif expected not in outcomes:
                    errors.append(f"{where}: acceptable_outcomes must include expected_skill")
                if kind == "ambiguous" and "ABSTAIN" not in outcomes:
                    errors.append(f"{where}: ambiguous outcomes must include ABSTAIN")
            if case.get("protected"):
                if (
                    not isinstance(case.get("protected_reason"), str)
                    or not case["protected_reason"].strip()
                ):
                    errors.append(f"{where}: protected case needs protected_reason")
                protected_ids.append(case_id)
        del where
    total = len(cases)
    held = split_counts.get("holdout", 0)
    fraction = held / total if total else 0.0
    if total and not BENCHMARK_MIN_HOLDOUT <= fraction <= BENCHMARK_MAX_HOLDOUT:
        errors.append(
            f"holdout fraction {fraction:.3f} outside "
            f"[{BENCHMARK_MIN_HOLDOUT}, {BENCHMARK_MAX_HOLDOUT}]"
        )
    covered = {c.get("expected_skill") for c in cases if isinstance(c, dict)} - {None}
    uncovered = sorted(set(skills) - covered)
    if uncovered:
        errors.append(f"no labelled case covers: {', '.join(uncovered)}")
    for case in cases:
        if (
            isinstance(case, dict)
            and case.get("near_duplicate_of")
            and case["near_duplicate_of"] not in seen_ids
        ):
            errors.append(
                f"{case.get('id', '?')}: near_duplicate_of unknown case "
                f"{case['near_duplicate_of']!r}"
            )
    ids = {c.get("id") for c in cases if isinstance(c, dict)}
    declared_protected = benchmark.get("protected_subset", {}).get("case_ids")
    if declared_protected is not None and list(declared_protected) != protected_ids:
        errors.append("benchmark protected_subset.case_ids does not match protected cases")
    stats = {
        "cases": total,
        "splits": {split: split_counts.get(split, 0) for split in ("dev", "holdout")},
        "holdout_fraction": _round(fraction),
        "kinds": {kind: kind_counts.get(kind, 0) for kind in BENCHMARK_KINDS},
        "protected_cases": len(protected_ids),
        "unique_ids": len(ids),
    }
    return errors, stats


def _benchmark_tokenizer() -> tuple[object | None, str]:
    try:
        import tiktoken

        encoding = tiktoken.get_encoding("cl100k_base")

        def _encode(text: str) -> int:
            return len(encoding.encode(text))

        return _encode, "tiktoken:cl100k_base (APPROXIMATE)"
    except Exception:
        return None, "byte/4 (APPROXIMATE)"


def _skill_body_tokens(index: SkillIndex, skill_id: str, encode, cache: dict) -> int:
    if skill_id in cache:
        return cache[skill_id]
    raw_path = index.skill_paths.get(skill_id, "")
    tokens = 0
    if raw_path and not raw_path.startswith("__virtual__"):
        try:
            text = Path(raw_path).read_text(encoding="utf-8")
        except OSError:
            text = ""
        if text:
            from agent_foundry.catalog import split_document

            _, body = split_document(text)
            tokens = encode(body) if encode is not None else (len(body.encode("utf-8")) + 3) // 4
    cache[skill_id] = tokens
    return tokens


def wilson_interval(successes: int, total: int, z: float = WILSON_Z) -> dict | None:
    """95% Wilson score interval for a proportion; None when the denominator is zero."""
    if total <= 0:
        return None
    p = successes / total
    denom = 1.0 + z * z / total
    center = (p + z * z / (2.0 * total)) / denom
    half = (z / denom) * math.sqrt(p * (1.0 - p) / total + z * z / (4.0 * total * total))
    return {
        "lower": _round(max(0.0, center - half)),
        "upper": _round(min(1.0, center + half)),
    }


def sample_size_for_proportion(p: float, margin: float, confidence: float = 0.95) -> int:
    """Approximate sample size from desired precision; coverage floors are separate."""
    z_table = {0.90: 1.6448536269514722, 0.95: WILSON_Z, 0.99: 2.5758293035489004}
    if confidence not in z_table:
        raise ValueError(f"unsupported confidence {confidence!r}")
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0, 1)")
    if not 0.0 < margin < 1.0:
        raise ValueError("margin must be in (0, 1)")
    z = z_table[confidence]
    return math.ceil((z * z * p * (1.0 - p)) / (margin * margin))


def _percentile_ms(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = round((percentile / 100.0) * (len(ordered) - 1))
    return round(ordered[min(max(index, 0), len(ordered) - 1)], 3)


def _latency_summary(values: list[float]) -> dict:
    return {
        "cases": len(values),
        "total_ms": round(sum(values), 3),
        "mean_ms": round(statistics.fmean(values), 3) if values else None,
        "p50_ms": _percentile_ms(values, 50),
        "p95_ms": _percentile_ms(values, 95),
    }


def _rate(numerator: int, denominator: int) -> float | None:
    return _round(numerator / denominator) if denominator else None


def _exact_abstain_all(predictions: list[dict]) -> bool:
    return bool(predictions) and all(row["predicted"] is None for row in predictions)


def _benchmark_metrics(predictions: list[dict]) -> dict:
    skill_bearing = [row for row in predictions if row["kind"] != "negative"]
    negatives = [row for row in predictions if row["kind"] == "negative"]
    protected = [row for row in predictions if row["protected"]]
    top1 = sum(1 for row in skill_bearing if row["top1_correct"])
    top3 = sum(1 for row in skill_bearing if row["top3_correct"])
    missed = sum(1 for row in skill_bearing if row["missed_activation"])
    false_act = sum(1 for row in negatives if row["false_activation"])
    abstain = sum(1 for row in negatives if row["correct_abstention"])
    protected_failures = [row["id"] for row in protected if row["protected_failure"]]
    constraint_failures = [row["id"] for row in predictions if row.get("constraint_failure")]
    metrics = {
        "cases": len(predictions),
        "positive_cases": sum(1 for row in predictions if row["kind"] == "positive"),
        "ambiguous_cases": sum(1 for row in predictions if row["kind"] == "ambiguous"),
        "negative_cases": len(negatives),
        "skill_bearing_cases": len(skill_bearing),
        "top1_correct": top1,
        "top1_rate": _rate(top1, len(skill_bearing)),
        "top3_correct": top3,
        "top3_rate": _rate(top3, len(skill_bearing)),
        "missed_activations": missed,
        "missed_activation_rate": _rate(missed, len(skill_bearing)),
        "false_activations": false_act,
        "false_activation_rate": _rate(false_act, len(negatives)),
        "correct_abstentions": abstain,
        "correct_abstention_rate": _rate(abstain, len(negatives)),
        "protected_cases": len(protected),
        "protected_failures": len(protected_failures),
        "protected_failure_ids": protected_failures,
        "exact_abstain_all": _exact_abstain_all(predictions),
    }
    if constraint_failures:
        metrics["constraint_failures"] = len(constraint_failures)
        metrics["constraint_failure_ids"] = constraint_failures
    return metrics


def _benchmark_wilson(predictions: list[dict]) -> dict:
    metrics = _benchmark_metrics(predictions)
    return {
        "top1_rate": wilson_interval(metrics["top1_correct"], metrics["skill_bearing_cases"]),
        "top3_rate": wilson_interval(metrics["top3_correct"], metrics["skill_bearing_cases"]),
        "missed_activation_rate": wilson_interval(
            metrics["missed_activations"], metrics["skill_bearing_cases"]
        ),
        "false_activation_rate": wilson_interval(
            metrics["false_activations"], metrics["negative_cases"]
        ),
        "correct_abstention_rate": wilson_interval(
            metrics["correct_abstentions"], metrics["negative_cases"]
        ),
    }


def _benchmark_confusions(predictions: list[dict]) -> list[list]:
    counter: Counter = Counter()
    for row in predictions:
        if row["kind"] != "positive" or not row["predicted"]:
            continue
        if row["predicted"] != row["expected_skill"]:
            counter[f"{row['expected_skill']} -> {row['predicted']}"] += 1
    return [
        [key, count] for key, count in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[:15]
    ]


def evaluate_benchmark(benchmark: dict, index: SkillIndex, cfg: PlannerConfig) -> dict:
    """Score benchmark cases with the unmodified lexical router (deterministic)."""
    limit = max(len(index.skills), 1)
    predictions: list[dict] = []
    case_splits: dict[str, str] = {}
    latencies: dict[str, list[float]] = {"all": [], "dev": [], "holdout": []}
    for case in benchmark["cases"]:
        started = time.perf_counter_ns()
        ranked = [
            item.skill_id
            for item in rank_skills(
                case["prompt"],
                index,
                cfg,
                graph_path=None,
                weights=None,
                rerank_model=None,
                limit=limit,
            )
        ]
        elapsed = (time.perf_counter_ns() - started) / 1e6
        split = case["split"]
        case_splits[case["id"]] = split
        latencies["all"].append(elapsed)
        latencies[split].append(elapsed)
        predicted = ranked[0] if ranked else None
        top3 = ranked[:3]
        kind = case["kind"]
        expected = case["expected_skill"]
        acceptable = list(case["acceptable_top3"])
        required = list(case.get("required_skills") or [])
        exclusions = list(case.get("exclusions") or [])
        has_constraints = bool(required or exclusions)
        constraints_ok = all(skill in top3 for skill in required) and not any(
            skill in top3 for skill in exclusions
        )
        if kind == "negative":
            top1_ok = None
            top3_ok = None
            missed = None
            rank_pos = None
            false_act = predicted is not None
            corr_abs = predicted is None
        else:
            rank_pos = ranked.index(expected) + 1 if expected in ranked else None
            if kind == "positive":
                top1_ok = predicted == expected
                top3_ok = any(skill in top3 for skill in acceptable)
            else:
                top1_ok = (predicted is None) or (predicted in acceptable)
                top3_ok = (predicted is None) or any(skill in top3 for skill in acceptable)
            if has_constraints:
                top3_ok = bool(top3_ok and constraints_ok)
            missed = not top1_ok
            false_act = None
            corr_abs = None
        if case.get("protected"):
            protected_fail = predicted is not None if kind == "negative" else not top1_ok
        else:
            protected_fail = False
        row = {
            "id": case["id"],
            "kind": kind,
            "protected": bool(case.get("protected")),
            "expected_skill": expected,
            "acceptable_top3": acceptable,
            "acceptable_outcomes": list(case["acceptable_outcomes"]),
            "predicted": predicted,
            "ranked_top3": top3,
            "rank": rank_pos,
            "top1_correct": top1_ok,
            "top3_correct": top3_ok,
            "missed_activation": missed,
            "false_activation": false_act,
            "correct_abstention": corr_abs,
            "protected_failure": protected_fail,
        }
        if has_constraints:
            row["constraint_failure"] = not constraints_ok
        predictions.append(row)

    by_split = {
        split: [row for row in predictions if case_splits[row["id"]] == split]
        for split in ("dev", "holdout")
    }
    all_groups = {"all": predictions, **by_split}
    encode, token_method = _benchmark_tokenizer()
    token_cache: dict[str, int] = {}
    token_costs: dict[str, dict] = {}
    for split, rows in all_groups.items():
        events = []
        for row in rows:
            if row["kind"] == "negative" and row["false_activation"] and row["predicted"]:
                tokens = _skill_body_tokens(index, row["predicted"], encode, token_cache)
                events.append(
                    {"id": row["id"], "predicted": row["predicted"], "body_tokens": tokens}
                )
        total_tokens = sum(event["body_tokens"] for event in events)
        token_costs[split] = {
            "method": token_method,
            "events": events,
            "false_activation_count": len(events),
            "total_body_tokens": total_tokens,
            "mean_body_tokens": _round(total_tokens / len(events)) if events else 0.0,
        }

    result = {
        "schema_version": BENCHMARK_SCHEMA_VERSION,
        "tool": "foundry-route-eval-benchmark",
        "benchmark_id": benchmark.get("benchmark_id"),
        "benchmark_version": benchmark.get("version"),
        "fixture_sha256": "",
        "config": {
            "semantic_enabled": bool(cfg.semantic_enabled),
            "rerank_enabled": bool(cfg.rerank_enabled),
            "graph_path": None,
            "weights": None,
            "rerank_model": None,
            "limit": limit,
            "pattern_match_weight": cfg.pattern_match_weight,
            "name_in_prompt_boost": cfg.name_in_prompt_boost,
            "cost_penalty_divisor": cfg.cost_penalty_divisor,
        },
        "predictions": predictions,
        "case_splits": case_splits,
        "metrics": {split: _benchmark_metrics(rows) for split, rows in all_groups.items()},
        "wilson": {split: _benchmark_wilson(rows) for split, rows in all_groups.items()},
        "confusions": _benchmark_confusions(by_split["dev"]),
        "confusions_by_split": {
            split: _benchmark_confusions(rows) for split, rows in all_groups.items()
        },
        "failures": [
            {
                "id": row["id"],
                "kind": row["kind"],
                "expected_skill": row["expected_skill"],
                "acceptable_top3": row["acceptable_top3"],
                "predicted": row["predicted"],
                "rank": row["rank"],
                "protected": row["protected"],
            }
            for row in predictions
            if row["kind"] != "negative" and not row["top1_correct"]
        ],
        "latency_ms": {split: _latency_summary(values) for split, values in latencies.items()},
        "false_activation_token_cost": token_costs,
    }
    return result


def benchmark_gate_check(result: dict, baseline: dict, gates: dict) -> list[str]:
    """Regression gate: zero tolerance on deterministic metrics, declared latency tolerance."""
    failures: list[str] = []
    regression = gates.get("regression_gate", {})
    if baseline.get("benchmark_id") != result.get("benchmark_id"):
        failures.append(
            f"benchmark id mismatch: baseline {baseline.get('benchmark_id')!r} != "
            f"current {result.get('benchmark_id')!r}"
        )
    if baseline.get("benchmark_version") != result.get("benchmark_version"):
        failures.append(
            f"benchmark version mismatch: baseline {baseline.get('benchmark_version')!r} != "
            f"current {result.get('benchmark_version')!r}"
        )
    if regression.get("fixture_hash_must_match", True) and baseline.get(
        "fixture_sha256"
    ) != result.get("fixture_sha256"):
        failures.append(
            "benchmark fixture changed: "
            f"{str(result.get('fixture_sha256', '?'))[:12]} != baseline "
            f"{str(baseline.get('fixture_sha256', '?'))[:12]}; review the diff and use a "
            "reviewed baseline update with --reason"
        )
    split = regression.get("split", "dev")
    base_metrics = baseline.get("metrics", {}).get(split)
    current_metrics = result.get("metrics", {}).get(split)
    if not isinstance(base_metrics, dict) or not isinstance(current_metrics, dict):
        failures.append(f"baseline is missing metrics for split {split!r}")
    else:
        for metric, spec in regression.get("metrics", {}).items():
            base_value = base_metrics.get(metric)
            current_value = current_metrics.get(metric)
            if base_value is None or current_value is None:
                failures.append(f"metric {split}.{metric} missing from baseline or current result")
                continue
            tolerance = float(spec.get("tolerance", 0))
            direction = spec.get("direction", "higher_is_better")
            regressed = (
                direction == "higher_is_better" and current_value < base_value - tolerance - 1e-9
            ) or (direction == "lower_is_better" and current_value > base_value + tolerance + 1e-9)
            if regressed:
                failures.append(
                    f"{split}.{metric} regressed: {base_value} -> {current_value} "
                    f"(tolerance {tolerance})"
                )
        new_protected = sorted(
            set(current_metrics.get("protected_failure_ids", []))
            - set(base_metrics.get("protected_failure_ids", []))
        )
        if new_protected:
            failures.append(f"protected-subset regression: new failures {new_protected}")
        if current_metrics.get("exact_abstain_all"):
            failures.append("abstain-all router: every case abstained")
        if current_metrics.get("top1_correct") == 0 and current_metrics.get(
            "skill_bearing_cases", 0
        ):
            failures.append("abstain-all router: zero top-1 hits on skill-bearing cases")
    base_latency = baseline.get("latency_ms", {}).get("p95_ms")
    current_latency = result.get("latency_ms", {}).get(split, {}).get("p95_ms")
    if base_latency is None or current_latency is None:
        failures.append(f"p95 latency missing for split {split!r} in baseline or current result")
    else:
        latency_cfg = regression.get("latency", {})
        factor = float(latency_cfg.get("p95_allowance_factor", 3.0))
        absolute = float(latency_cfg.get("p95_allowance_abs_ms", 50.0))
        allowance = max(float(base_latency) * factor, float(base_latency) + absolute)
        if float(current_latency) > allowance + 1e-9:
            failures.append(
                f"{split}.p95_latency regressed: baseline {base_latency} ms -> "
                f"{current_latency} ms (allowed <= {allowance:.2f} ms)"
            )
    return failures


def benchmark_qualification(result: dict, baseline: dict, gates: dict) -> dict:
    """Qualification gate: reported separately as QUALIFIED/UNQUALIFIED; never fails CI alone."""
    qualification = gates.get("qualification_gate", {})
    split = qualification.get("primary_split", "all")
    metrics = result.get("metrics", {}).get(split, {})
    failures: list[str] = []

    def _below(key: str, threshold_key: str) -> None:
        threshold = qualification.get(threshold_key)
        value = metrics.get(key)
        if threshold is not None and (value is None or float(value) < float(threshold) - 1e-9):
            failures.append(f"{split}.{key} {value} < {threshold}")

    def _above(key: str, threshold_key: str) -> None:
        threshold = qualification.get(threshold_key)
        value = metrics.get(key)
        if threshold is not None and (value is None or float(value) > float(threshold) + 1e-9):
            failures.append(f"{split}.{key} {value} > {threshold}")

    _below("top1_rate", "top1_min")
    _below("top3_rate", "top3_min")
    _above("false_activation_rate", "false_activation_max")
    _above("missed_activation_rate", "missed_activation_max")
    _below("correct_abstention_rate", "correct_abstention_min")
    _above("protected_failures", "protected_failures_max")
    if qualification.get("abstain_all_fails", True) and (
        metrics.get("exact_abstain_all") or metrics.get("top1_correct") == 0
    ):
        failures.append("abstain-all fails qualification")

    base_dev = baseline.get("metrics", {}).get("dev", {}) if baseline else {}
    cur_dev = result.get("metrics", {}).get("dev", {})
    base_top1 = base_dev.get("top1_rate")
    cur_top1 = cur_dev.get("top1_rate")
    if base_top1 is None or cur_top1 is None:
        trend = "UNKNOWN"
    elif cur_top1 > base_top1 + 1e-9:
        trend = "IMPROVED"
    elif cur_top1 < base_top1 - 1e-9:
        trend = "REGRESSED"
    else:
        trend = "UNCHANGED"
    status = "QUALIFIED" if not failures else "UNQUALIFIED"
    return {
        "status": status,
        "trend": trend,
        "label": f"{trend}, {status}",
        "primary_split": split,
        "failures": failures,
        "thresholds": qualification,
    }


def _benchmark_qualification_on_dev(metrics: dict, gates: dict) -> dict:
    qualification = gates.get("qualification_gate", {})
    failures: list[str] = []
    if metrics.get("top1_rate") is None or metrics["top1_rate"] < qualification.get("top1_min", 0):
        failures.append(f"top1_rate < {float(qualification.get('top1_min', 0)):.2f}")
    if metrics.get("top3_rate") is None or metrics["top3_rate"] < qualification.get("top3_min", 0):
        failures.append(f"top3_rate < {float(qualification.get('top3_min', 0)):.2f}")
    if metrics.get("false_activation_rate") is None or metrics["false_activation_rate"] > (
        qualification.get("false_activation_max", 1)
    ):
        failures.append(
            f"false_activation_rate > {float(qualification.get('false_activation_max', 1)):.2f}"
        )
    if metrics.get("missed_activation_rate") is None or metrics["missed_activation_rate"] > (
        qualification.get("missed_activation_max", 1)
    ):
        failures.append(
            f"missed_activation_rate > {float(qualification.get('missed_activation_max', 1)):.2f}"
        )
    if metrics.get("correct_abstention_rate") is None or metrics[
        "correct_abstention_rate"
    ] < qualification.get("correct_abstention_min", 0):
        failures.append(
            f"correct_abstention_rate < {float(qualification.get('correct_abstention_min', 0)):.2f}"
        )
    if metrics.get("protected_failures", 0) > qualification.get("protected_failures_max", 0):
        failures.append(f"protected_failures > {qualification.get('protected_failures_max')}")
    if qualification.get("abstain_all_fails", True) and metrics.get("exact_abstain_all"):
        failures.append("abstain-all fails")
    return {
        "status": "UNQUALIFIED" if failures else "QUALIFIED",
        "failures": failures,
        "targets": qualification,
        "note": "Development split only; holdout split is not scored in the AF-001 development baseline.",
    }


def _git_value(args: list[str]) -> str:
    try:
        proc = subprocess.run(
            args,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "UNKNOWN"
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else "UNKNOWN"


def build_benchmark_baseline(
    result: dict,
    benchmark_path: Path,
    gates_path: Path,
    *,
    reason: str | None = None,
) -> dict:
    splits = result.get("case_splits", {})
    dev_predictions = [row for row in result["predictions"] if splits.get(row["id"]) == "dev"]
    gates = json.loads(gates_path.read_text(encoding="utf-8"))
    dev_metrics = {key: result["metrics"]["dev"].get(key) for key in BASE_METRIC_KEYS}
    document = {
        "schema_version": BENCHMARK_SCHEMA_VERSION,
        "tool": "af-001-routing-baseline",
        "benchmark_id": result.get("benchmark_id"),
        "benchmark_version": result.get("benchmark_version"),
        "split": "dev",
        "fixture_sha256": result.get("fixture_sha256") or _normalized_sha256(benchmark_path),
        "gates_sha256": _normalized_sha256(gates_path),
        "source_commit": _git_value(["git", "rev-parse", "HEAD"]),
        "source_branch": _git_value(["git", "rev-parse", "--abbrev-ref", "HEAD"]),
        "measured_at": datetime.now(timezone.utc).date().isoformat(),
        "author": "Claude (implementer), AF-001",
        "independence": "DEVELOPMENT-VISIBLE",
        "config": {key: value for key, value in result.get("config", {}).items()},
        "router_source_sha256": {
            rel: f"{_normalized_sha256(REPO_ROOT / rel)}" for rel in ROUTER_SOURCE_FILES
        },
        "predictions": dev_predictions,
        "metrics": {"dev": dev_metrics},
        "confusions": _benchmark_confusions(dev_predictions),
        "latency_ms": {
            key: result["latency_ms"]["dev"].get(key)
            for key in ("cases", "total_ms", "mean_ms", "p50_ms", "p95_ms")
        },
        "qualification_on_dev": _benchmark_qualification_on_dev(dev_metrics, gates),
        "notes": [
            "Generated with the unmodified planner.rank_skills lexical path; no provider or semantic model called.",
            "Metrics per request; ambiguous cases accept abstention or declared acceptable set; negatives require abstention.",
            "Latency is machine-dependent diagnostic evidence; regression gate uses the declared tolerance in gates.json.",
        ],
    }
    if reason:
        document["update_reason"] = reason
    return document


def _print_benchmark_report(
    result: dict,
    qualification: dict | None,
    gate_ran: bool,
    gate_failures: list[str],
    baseline_path: Path,
) -> None:
    print(
        f"Routing benchmark: {result['benchmark_id']} v{result['benchmark_version']} "
        f"({result['metrics']['all']['cases']} cases; dev "
        f"{result['metrics']['dev']['cases']}, holdout {result['metrics']['holdout']['cases']})"
    )
    print("split   cases  top-1   top-3   missed  false-act  abstain  protected-fail")
    for split in SPLITS:
        row = result["metrics"][split]

        def _fmt(value: float | None) -> str:
            return f"{value:.1%}" if value is not None else "n/a"

        print(
            f"{split:<7} {row['cases']:>5}   {_fmt(row['top1_rate']):>5}   "
            f"{_fmt(row['top3_rate']):>5}   {_fmt(row['missed_activation_rate']):>6}   "
            f"{_fmt(row['false_activation_rate']):>9}   {_fmt(row['correct_abstention_rate']):>7}   "
            f"{row['protected_failures']}/{row['protected_cases']}"
        )
    cost = result["false_activation_token_cost"]["all"]
    print(
        f"false-activation token cost ({cost['method']}): "
        f"{cost['total_body_tokens']} tokens over {cost['false_activation_count']} events"
    )
    latency = result["latency_ms"]["all"]
    print(
        f"latency: p50 {latency['p50_ms']} ms  p95 {latency['p95_ms']} ms  "
        f"({latency['cases']} cases)"
    )
    if qualification:
        print(f"Qualification: {qualification['label']}")
        for failure in qualification["failures"]:
            print(f"  - {failure}")
    if gate_ran:
        if gate_failures:
            print(f"GATE FAILED against {baseline_path.name}:")
            for failure in gate_failures:
                print(f"  - {failure}")
        else:
            print(
                "GATE PASSED: no deterministic regression against "
                f"{baseline_path.name}; metrics meet frozen tolerances."
            )


def _run_benchmark_mode(args: argparse.Namespace) -> int:
    benchmark_path: Path = args.benchmark
    gates_path: Path = args.thresholds
    baseline_path: Path = args.baseline
    benchmark = load_benchmark(benchmark_path)
    index = build_index(args.skills, strict=False)
    errors, stats = validate_benchmark(benchmark, index)
    if errors:
        print("benchmark validation failed:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 2
    if index.warnings and args.strict_corpus:
        print("index warnings:", file=sys.stderr)
        for warning in index.warnings:
            print(f"  - {warning}", file=sys.stderr)
        return 2
    cfg = PlannerConfig(semantic_enabled=False, rerank_enabled=False)
    result = evaluate_benchmark(benchmark, index, cfg)
    result["fixture_sha256"] = _normalized_sha256(benchmark_path)
    result["validation_stats"] = stats
    result["index_warnings"] = list(index.warnings)

    gate_failures: list[str] = []
    gate_ran = False
    baseline: dict | None = None
    gates: dict | None = None
    qualification: dict | None = None
    if args.check:
        gate_ran = True
        if not baseline_path.is_file():
            print(f"error: baseline not found: {baseline_path}", file=sys.stderr)
            return 2
        try:
            baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            print(f"error: invalid baseline JSON: {exc}", file=sys.stderr)
            return 2
        if not gates_path.is_file():
            print(f"error: gates file not found: {gates_path}", file=sys.stderr)
            return 2
        gates = json.loads(gates_path.read_text(encoding="utf-8"))
        gate_failures = benchmark_gate_check(result, baseline, gates)
        qualification = benchmark_qualification(result, baseline, gates)
    elif gates_path.is_file():
        gates = json.loads(gates_path.read_text(encoding="utf-8"))
        qualification = benchmark_qualification(result, baseline or {}, gates)

    if args.update_baseline:
        reason = (args.reason or "").strip()
        if not reason:
            print(
                "error: benchmark baseline updates require --reason '<one-line reason>'",
                file=sys.stderr,
            )
            return 2
        if not gates_path.is_file():
            print(f"error: gates file not found: {gates_path}", file=sys.stderr)
            return 2
        document = build_benchmark_baseline(result, benchmark_path, gates_path, reason=reason)
        write_baseline(baseline_path, document)

    if args.json:
        payload = dict(result)
        payload["qualification"] = qualification
        if gate_ran:
            payload["gate"] = {
                "passed": not gate_failures,
                "failures": gate_failures,
                "baseline": baseline_path.name,
                "gates": gates_path.name,
            }
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        _print_benchmark_report(result, qualification, gate_ran, gate_failures, baseline_path)
        if args.update_baseline:
            print()
            print(f"baseline written: {baseline_path}")
        if result["index_warnings"]:
            print()
            print(f"index warnings: {len(result['index_warnings'])}")
            for warning in result["index_warnings"][:10]:
                print(f"  - {warning}")
    if gate_ran and gate_failures:
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline routing evaluation for the skill corpus.",
    )
    parser.add_argument("--prompts", type=Path, default=DEFAULT_PROMPTS)
    parser.add_argument("--skills", type=Path, default=DEFAULT_SKILLS)
    parser.add_argument("--baseline", type=Path, default=None)
    parser.add_argument("--thresholds", type=Path, default=None)
    parser.add_argument(
        "--benchmark",
        type=Path,
        default=None,
        help="evaluate the versioned AF-001 benchmark JSON (schema v2)",
    )
    parser.add_argument(
        "--reason",
        default="",
        help="one-line reason required when updating the benchmark baseline",
    )
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    parser.add_argument("--check", action="store_true", help="fail on a metric regression")
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="rewrite the committed baseline from this run",
    )
    parser.add_argument("--self-test", action="store_true", help="run offline self-checks")
    parser.add_argument("--strict-corpus", action="store_true", help="exit 2 on any index warning")
    args = parser.parse_args(argv)

    if args.baseline is None:
        args.baseline = DEFAULT_BENCHMARK_BASELINE if args.benchmark else DEFAULT_BASELINE
    if args.thresholds is None:
        args.thresholds = DEFAULT_BENCHMARK_GATES if args.benchmark else DEFAULT_THRESHOLDS

    if args.self_test:
        return _self_test(args.prompts, args.skills)

    if args.update_baseline and args.check:
        print("error: --update-baseline cannot be combined with --check", file=sys.stderr)
        return 2

    if args.benchmark:
        return _run_benchmark_mode(args)

    result, warnings = _corpus_result(args.prompts, args.skills)
    corpus_errors = [w for w in warnings if not w.startswith("index warning:")]
    index_warnings = [w for w in warnings if w.startswith("index warning:")]
    if corpus_errors:
        print("corpus validation failed:", file=sys.stderr)
        for error in corpus_errors:
            print(f"  - {error}", file=sys.stderr)
        return 2
    if index_warnings and args.strict_corpus:
        print("index warnings:", file=sys.stderr)
        for warning in index_warnings:
            print(f"  - {warning}", file=sys.stderr)
        return 2

    gate_failures: list[str] = []
    gate_ran = False
    if args.check:
        gate_ran = True
        if not args.baseline.is_file():
            print(f"error: baseline not found: {args.baseline}", file=sys.stderr)
            return 2
        try:
            baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            print(f"error: invalid baseline JSON: {exc}", file=sys.stderr)
            return 2
        thresholds = load_thresholds(args.thresholds)
        gate_failures = gate_check(result, baseline, thresholds)

    if args.update_baseline:
        write_baseline(args.baseline, build_baseline(result))

    if args.json:
        payload = dict(result)
        if gate_ran:
            payload["gate"] = {
                "passed": not gate_failures,
                "failures": gate_failures,
                "baseline": args.baseline.name,
            }
        print(json.dumps(payload, indent=2))
    else:
        _print_run_header(result)
        _print_metrics(result)
        _print_failures(result)
        if gate_ran:
            _print_gate(gate_failures)
        if index_warnings:
            print()
            print(f"index warnings: {len(index_warnings)}")
            for warning in index_warnings[:10]:
                print(f"  - {warning}")
        if args.update_baseline:
            print()
            print(f"baseline written: {args.baseline}")

    if gate_ran and gate_failures:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
