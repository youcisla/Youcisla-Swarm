#!/usr/bin/env python3
"""Offline statistical evaluator for AF-002 description activation results.

Implements the AF-002 paired non-inferiority contract without calling a model:

* eligible observations: LOADED, NOT_LOADED, CACHED_AVAILABLE;
  missing: UNOBSERVED, CACHED_UNVERIFIED (never silently dropped);
* primary analysis over observed outcomes, paired/cluster-aware 95% bootstrap
  CI over requests clustered by skill and harness;
* conservative direction-dependent worst-case sensitivity analysis:
  - positive and borderline: missing baseline = LOADED, missing candidate = NOT_LOADED;
  - negative: missing baseline = NOT_LOADED, missing candidate = LOADED;
* absolute targets (positive conservative rate >= 0.80, negative <= 0.10),
  non-inferiority margins delta_Q = 0.05 and delta_B = 0.05;
* coverage floor 0.90 on positive and negative sets per harness and arm;
* borderline regression reporting and qualification blocking pending review.

Usage:
  python scripts/foundry-activation-eval.py --observations observations.json
  python scripts/foundry-activation-eval.py --observations observations.json --json

Exit codes: 0 analysis produced (status is in the output), 2 invalid input.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ELIGIBLE_STATES = {"LOADED": True, "CACHED_AVAILABLE": True, "NOT_LOADED": False}
MISSING_STATES = {"UNOBSERVED", "CACHED_UNVERIFIED"}
VALID_STATES = set(ELIGIBLE_STATES) | MISSING_STATES
KINDS = ("positive", "borderline", "negative")
DELTA_Q_DEFAULT = 0.05
DELTA_B_DEFAULT = 0.05
POSITIVE_ABS_MIN = 0.80
NEGATIVE_ABS_MAX = 0.10
COVERAGE_MIN_DEFAULT = 0.90
BOOTSTRAP_SAMPLES_DEFAULT = 2000
BOOTSTRAP_SEED_DEFAULT = 20261218
INCONCLUSIVE = "INCONCLUSIVE_INSUFFICIENT_COVERAGE"
UNQUALIFIED = "UNQUALIFIED"
QUALIFIED = "QUALIFIED"


def _round(value: float | None) -> float | None:
    return None if value is None else round(float(value), 6)


def parse_state(state: str) -> bool | None:
    """Return True/False for observed outcomes and None for missing states."""
    if state in ELIGIBLE_STATES:
        return ELIGIBLE_STATES[state]
    if state in MISSING_STATES:
        return None
    raise ValueError(f"unknown observation state {state!r}; expected one of {sorted(VALID_STATES)}")


def conservative_value(kind: str, arm: str, value: bool | None) -> bool:
    """Impute a missing value in the direction unfavorable to the candidate."""
    if value is not None:
        return value
    if kind in ("positive", "borderline"):
        return arm == "baseline"
    if kind == "negative":
        return arm != "baseline"
    raise ValueError(f"unknown kind {kind!r}")


def _validate_records(records: list[dict]) -> list[dict]:
    if not isinstance(records, list) or not records:
        raise ValueError("records must be a non-empty list")
    seen: set[str] = set()
    parsed: list[dict] = []
    for index, record in enumerate(records, 1):
        if not isinstance(record, dict):
            raise ValueError(f"record {index}: not an object")
        for field in ("id", "skill_id", "harness", "kind", "baseline", "candidate"):
            if field not in record:
                raise ValueError(f"record {index}: missing field {field!r}")
        if record["id"] in seen:
            raise ValueError(f"duplicate record id {record['id']!r}")
        seen.add(record["id"])
        kind = record["kind"]
        if kind not in KINDS:
            raise ValueError(f"record {record['id']}: unknown kind {kind!r}")
        try:
            base = parse_state(record["baseline"])
            cand = parse_state(record["candidate"])
        except ValueError as exc:
            raise ValueError(f"record {record['id']}: {exc}") from exc
        parsed.append(
            {
                "id": str(record["id"]),
                "skill_id": str(record["skill_id"]),
                "harness": str(record["harness"]),
                "kind": kind,
                "baseline": base,
                "candidate": cand,
            }
        )
    return parsed


def _percentile(sorted_values: list[float], fraction: float) -> float | None:
    if not sorted_values:
        return None
    index = round(fraction * (len(sorted_values) - 1))
    return sorted_values[min(max(index, 0), len(sorted_values) - 1)]


def cluster_bootstrap_ci(
    records: list[dict],
    *,
    samples: int = BOOTSTRAP_SAMPLES_DEFAULT,
    seed: int = BOOTSTRAP_SEED_DEFAULT,
) -> dict | None:
    """95% percentile CI for mean paired difference, clustered by (harness, skill)."""
    clusters: dict[tuple[str, str], list[float]] = {}
    for record in records:
        diff = float(record["candidate"]) - float(record["baseline"])
        clusters.setdefault((record["harness"], record["skill_id"]), []).append(diff)
    if not clusters:
        return None
    keys = sorted(clusters)
    rng = random.Random(seed)
    stats: list[float] = []
    for _ in range(max(1, samples)):
        chosen = [keys[rng.randrange(len(keys))] for _ in range(len(keys))]
        total = 0.0
        count = 0
        for key in chosen:
            values = clusters[key]
            total += sum(values)
            count += len(values)
        stats.append(total / count)
    stats.sort()
    return {
        "lower": _round(_percentile(stats, 0.025)),
        "upper": _round(_percentile(stats, 0.975)),
        "samples": max(1, samples),
        "confidence": 0.95,
        "method": "paired cluster bootstrap (cluster = harness x skill)",
    }


def _arm_rate(records: list[dict], arm: str, *, conservative: bool, kind: str) -> dict:
    observed = [record[arm] for record in records if record[arm] is not None]
    loaded = sum(1 for value in observed if value)
    primary_rate = loaded / len(observed) if observed else None
    if conservative:
        values = [conservative_value(kind, arm, record[arm]) for record in records]
    else:
        values = observed
    cons_rate = sum(1 for value in values if value) / len(values) if values else None
    return {
        "total": len(records),
        "observed": len(observed),
        "coverage": _round(len(observed) / len(records)) if records else None,
        "primary_loaded": loaded,
        "primary_rate": _round(primary_rate),
        "conservative_loaded": sum(1 for value in values if value),
        "conservative_rate": _round(cons_rate),
    }


def _analyze_stratum(
    records: list[dict],
    *,
    kind: str,
    delta: float,
    absolute: dict,
    seed: int,
    samples: int,
) -> dict:
    base = _arm_rate(records, "baseline", conservative=False, kind=kind)
    cand = _arm_rate(records, "candidate", conservative=False, kind=kind)
    base_cons = _arm_rate(records, "baseline", conservative=True, kind=kind)
    cand_cons = _arm_rate(records, "candidate", conservative=True, kind=kind)
    paired = [
        {
            "harness": record["harness"],
            "skill_id": record["skill_id"],
            "baseline": conservative_value(kind, "baseline", record["baseline"]),
            "candidate": conservative_value(kind, "candidate", record["candidate"]),
        }
        for record in records
    ]
    ci = cluster_bootstrap_ci(paired, samples=samples, seed=seed)
    conservative_diff = (
        cand_cons["conservative_rate"] - base_cons["conservative_rate"]
        if cand_cons["conservative_rate"] is not None and base_cons["conservative_rate"] is not None
        else None
    )
    primary_diff = (
        cand["primary_rate"] - base["primary_rate"]
        if cand["primary_rate"] is not None and base["primary_rate"] is not None
        else None
    )
    target = absolute["value"]
    direction = absolute["direction"]
    if direction == "higher":
        non_inferior = ci is not None and ci["lower"] is not None and ci["lower"] > -delta
    else:
        non_inferior = ci is not None and ci["upper"] is not None and ci["upper"] < delta
    absolute_pass = cand_cons["conservative_rate"] is not None and (
        cand_cons["conservative_rate"] >= target
        if direction == "higher"
        else cand_cons["conservative_rate"] <= target
    )
    return {
        "kind": kind,
        "records": len(records),
        "primary": {"baseline": base, "candidate": cand, "difference": _round(primary_diff)},
        "conservative": {
            "baseline": base_cons,
            "candidate": cand_cons,
            "difference": _round(conservative_diff),
            "paired_ci95": ci,
        },
        "non_inferiority": {
            "delta": delta,
            "direction": "lower_bound > -delta" if direction == "higher" else "upper_bound < delta",
            "point_pass": non_inferior,
        },
        "absolute": {
            "metric": absolute["metric"],
            "target": target,
            "direction": direction,
            "pass": bool(absolute_pass),
        },
    }


def _coverage(records: list[dict]) -> dict:
    out: dict[str, dict] = {}
    by_kind = {kind: [r for r in records if r["kind"] == kind] for kind in KINDS}
    for kind, rows in by_kind.items():
        total = len(rows)
        base_obs = sum(1 for row in rows if row["baseline"] is not None)
        cand_obs = sum(1 for row in rows if row["candidate"] is not None)
        out[kind] = {
            "total": total,
            "baseline": {
                "observed": base_obs,
                "rate": _round(base_obs / total) if total else None,
            },
            "candidate": {
                "observed": cand_obs,
                "rate": _round(cand_obs / total) if total else None,
            },
            "required_for_qualification": kind in ("positive", "negative"),
        }
    return out


def analyze_harness(
    records: list[dict],
    *,
    harness: str,
    delta_q: float = DELTA_Q_DEFAULT,
    delta_b: float = DELTA_B_DEFAULT,
    coverage_min: float = COVERAGE_MIN_DEFAULT,
    seed: int = BOOTSTRAP_SEED_DEFAULT,
    samples: int = BOOTSTRAP_SAMPLES_DEFAULT,
) -> dict:
    coverage = _coverage(records)
    coverage_failures: list[str] = []
    for kind in ("positive", "negative"):
        for arm in ("baseline", "candidate"):
            rate = coverage[kind][arm]["rate"]
            if rate is None or rate < coverage_min:
                coverage_failures.append(
                    f"{harness}: {kind} {arm} coverage "
                    f"{coverage[kind][arm]['observed']}/{coverage[kind]['total']} < {coverage_min}"
                )

    strata: dict[str, dict] = {}
    for offset, kind in enumerate(KINDS):
        rows = [record for record in records if record["kind"] == kind]
        if kind == "positive":
            delta = delta_q
            absolute = {
                "metric": "positive_rate_min",
                "value": POSITIVE_ABS_MIN,
                "direction": "higher",
            }
        elif kind == "negative":
            delta = delta_q
            absolute = {
                "metric": "false_activation_rate_max",
                "value": NEGATIVE_ABS_MAX,
                "direction": "lower",
            }
        else:
            delta = delta_b
            absolute = {
                "metric": "borderline_rate_min",
                "value": POSITIVE_ABS_MIN,
                "direction": "higher",
            }
        if rows:
            strata[kind] = _analyze_stratum(
                rows,
                kind=kind,
                delta=delta,
                absolute=absolute,
                seed=seed + offset,
                samples=samples,
            )
        else:
            strata[kind] = {
                "kind": kind,
                "records": 0,
                "primary": None,
                "conservative": None,
                "non_inferiority": {"delta": delta, "point_pass": False},
                "absolute": {
                    "metric": absolute["metric"],
                    "target": absolute["value"],
                    "pass": False,
                },
            }

    borderline_regressions = []
    for record in records:
        if record["kind"] != "borderline":
            continue
        base_value = conservative_value("borderline", "baseline", record["baseline"])
        cand_value = conservative_value("borderline", "candidate", record["candidate"])
        if base_value and not cand_value:
            borderline_regressions.append(
                {
                    "id": record["id"],
                    "skill_id": record["skill_id"],
                    "reason": "observed_not_loaded"
                    if record["candidate"] is False
                    else "missing_candidate_imputed_not_loaded",
                }
            )

    failures: list[str] = []
    if coverage_failures:
        status = INCONCLUSIVE
        failures.extend(coverage_failures)
    else:
        pos = strata["positive"]
        neg = strata["negative"]
        border = strata["borderline"]
        if not pos["absolute"]["pass"]:
            failures.append(
                f"{harness}: positive conservative rate {pos['conservative']['candidate']['conservative_rate']} < {POSITIVE_ABS_MIN}"
            )
        if not pos["non_inferiority"]["point_pass"]:
            failures.append(
                f"{harness}: positive non-inferiority bound failed (lower CI <= -{delta_q})"
            )
        if not neg["absolute"]["pass"]:
            failures.append(
                f"{harness}: negative conservative rate {neg['conservative']['candidate']['conservative_rate']} > {NEGATIVE_ABS_MAX}"
            )
        if not neg["non_inferiority"]["point_pass"]:
            failures.append(
                f"{harness}: negative non-inferiority bound failed (upper CI >= {delta_q})"
            )
        if not border["absolute"]["pass"]:
            failures.append(
                f"{harness}: borderline conservative rate {border['conservative']['candidate']['conservative_rate']} < {POSITIVE_ABS_MIN}"
            )
        if not border["non_inferiority"]["point_pass"]:
            failures.append(
                f"{harness}: borderline non-inferiority bound failed (lower CI <= -{delta_b})"
            )
        if borderline_regressions:
            failures.append(
                f"{harness}: borderline regression pending review: "
                + ", ".join(item["id"] for item in borderline_regressions)
            )
        status = UNQUALIFIED if failures else QUALIFIED

    return {
        "harness": harness,
        "records": len(records),
        "coverage": coverage,
        "sets": strata,
        "borderline_regressions": borderline_regressions,
        "blocked_pending_review": bool(borderline_regressions),
        "failures": failures,
        "status": status,
    }


def analyze_observations(
    records: list[dict],
    *,
    delta_q: float = DELTA_Q_DEFAULT,
    delta_b: float = DELTA_B_DEFAULT,
    coverage_min: float = COVERAGE_MIN_DEFAULT,
    seed: int = BOOTSTRAP_SEED_DEFAULT,
    samples: int = BOOTSTRAP_SAMPLES_DEFAULT,
) -> dict:
    parsed = _validate_records(records)
    harnesses = sorted({record["harness"] for record in parsed})
    per_harness = {}
    for index, harness in enumerate(harnesses):
        subset = [record for record in parsed if record["harness"] == harness]
        per_harness[harness] = analyze_harness(
            subset,
            harness=harness,
            delta_q=delta_q,
            delta_b=delta_b,
            coverage_min=coverage_min,
            seed=seed + index * 100,
            samples=samples,
        )
    if not per_harness or any(item["status"] == INCONCLUSIVE for item in per_harness.values()):
        overall_status = INCONCLUSIVE
    elif any(item["status"] == UNQUALIFIED for item in per_harness.values()):
        overall_status = UNQUALIFIED
    else:
        overall_status = QUALIFIED
    return {
        "schema_version": 1,
        "contract": {
            "eligible_states": sorted(ELIGIBLE_STATES),
            "missing_states": sorted(MISSING_STATES),
            "positive_missing_rule": "baseline=LOADED, candidate=NOT_LOADED",
            "negative_missing_rule": "baseline=NOT_LOADED, candidate=LOADED",
            "delta_Q": delta_q,
            "delta_B": delta_b,
            "positive_abs_min": POSITIVE_ABS_MIN,
            "negative_abs_max": NEGATIVE_ABS_MAX,
            "borderline_abs_min": POSITIVE_ABS_MIN,
            "coverage_min": coverage_min,
            "qualification_uses": "conservative analysis",
            "paired_method": "paired cluster bootstrap over requests, clustered by harness and skill",
            "seed": seed,
            "bootstrap_samples": samples,
        },
        "harnesses": per_harness,
        "overall": {
            "status": overall_status,
            "harnesses": harnesses,
            "records": len(parsed),
        },
    }


def _summary_line(result: dict) -> str:
    parts = [f"overall: {result['overall']['status']}"]
    for harness, data in result["harnesses"].items():
        parts.append(f"{harness}: {data['status']} (records={data['records']})")
    return " | ".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AF-002 activation statistical evaluator.")
    parser.add_argument("--observations", type=Path, required=True)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--delta-q", type=float, default=DELTA_Q_DEFAULT)
    parser.add_argument("--delta-b", type=float, default=DELTA_B_DEFAULT)
    parser.add_argument("--coverage-min", type=float, default=COVERAGE_MIN_DEFAULT)
    parser.add_argument("--seed", type=int, default=BOOTSTRAP_SEED_DEFAULT)
    parser.add_argument("--bootstrap-samples", type=int, default=BOOTSTRAP_SAMPLES_DEFAULT)
    args = parser.parse_args(argv)
    if not args.observations.is_file():
        print(f"error: observations file not found: {args.observations}", file=sys.stderr)
        return 2
    try:
        payload = json.loads(args.observations.read_text(encoding="utf-8"))
        records = payload["records"] if isinstance(payload, dict) else payload
        result = analyze_observations(
            records,
            delta_q=args.delta_q,
            delta_b=args.delta_b,
            coverage_min=args.coverage_min,
            seed=args.seed,
            samples=args.bootstrap_samples,
        )
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        print(f"error: invalid observations: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(_summary_line(result))
        for _harness, data in result["harnesses"].items():
            for failure in data["failures"]:
                print(f"  - {failure}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
