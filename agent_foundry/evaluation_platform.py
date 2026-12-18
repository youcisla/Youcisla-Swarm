"""Offline paired evaluation platform with uncertainty and redacted evidence (S8-01)."""

from __future__ import annotations

import hashlib
import math
import random
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from . import governance, verifiers

SUITE_KINDS = (
    "routing",
    "activation",
    "task_efficacy",
    "governance",
    "security",
    "recovery",
    "resource",
)
SPLITS = ("development-visible", "held-out")
REQUIRED_ARMS = ("host_only", "current", "new")


@dataclass(frozen=True)
class EvaluationCase:
    case_id: str
    category: str
    input: Any
    expected_pass: bool | None = None
    split: str = "development-visible"
    negative_control: bool = False
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.case_id:
            raise ValueError("case_id is required")
        if self.category not in SUITE_KINDS:
            raise ValueError(f"unknown suite category {self.category!r}")
        if self.split not in SPLITS:
            raise ValueError(f"unknown split {self.split!r}")

    @property
    def should_pass(self) -> bool:
        if self.expected_pass is not None:
            return bool(self.expected_pass)
        return not self.negative_control


@dataclass(frozen=True)
class ArmInput:
    """Only public fields visible to an evaluated arm (no labels/split/expected)."""

    case_id: str
    category: str
    input: Any


def registry_verifier(name: str, spec: dict[str, Any]) -> Callable[[Any, EvaluationCase], bool]:
    """Adapt the existing deterministic verifier registry to evaluation verifiers."""

    def check(value: Any, _case: EvaluationCase) -> bool:
        return verifiers.run(name, value, spec) == "pass"

    return check


@dataclass(frozen=True)
class ArmResult:
    value: Any
    cost_tokens: int = 0
    latency_ms: float = 0.0

    def __post_init__(self) -> None:
        if self.cost_tokens < 0:
            raise ValueError("cost_tokens must be non-negative")
        if self.latency_ms < 0:
            raise ValueError("latency_ms must be non-negative")


def _normalize_result(raw: Any) -> ArmResult:
    if isinstance(raw, ArmResult):
        return raw
    if (
        isinstance(raw, Mapping)
        and "value" in raw
        and set(raw)
        <= {
            "value",
            "cost_tokens",
            "latency_ms",
        }
    ):
        return ArmResult(
            value=raw["value"],
            cost_tokens=int(raw.get("cost_tokens", 0)),
            latency_ms=float(raw.get("latency_ms", 0.0)),
        )
    return ArmResult(raw)


def _wilson(successes: int, total: int, z: float = 1.96) -> list[float]:
    if total <= 0:
        return [0.0, 0.0]
    p = successes / total
    denominator = 1.0 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * total)) / total) / denominator
    return [round(max(0.0, center - margin), 4), round(min(1.0, center + margin), 4)]


def _metric_summary(successes: int, total: int, cost_tokens: int) -> dict[str, Any]:
    return {
        "cases": total,
        "successes": successes,
        "success_rate": round(successes / total, 4) if total else 0.0,
        "success_rate_wilson_95": _wilson(successes, total),
        "cost_tokens": cost_tokens,
        "cost_per_success": round(cost_tokens / successes, 2) if successes else None,
    }


def _cluster_bootstrap_delta(
    pairs: Sequence[tuple[str, bool, bool]],
    *,
    seed: int,
    samples: int,
) -> dict[str, Any]:
    """Paired cluster bootstrap interval for treatment - baseline success rate."""
    clusters: dict[str, list[tuple[bool, bool]]] = defaultdict(list)
    for cluster, base, candidate in pairs:
        clusters[cluster].append((base, candidate))
    cluster_ids = sorted(clusters)
    if not cluster_ids:
        return {"delta": 0.0, "ci_low": 0.0, "ci_high": 0.0, "clusters": 0}
    total_cases = sum(len(clusters[cluster]) for cluster in cluster_ids)
    base_total = sum(1 for cluster in cluster_ids for base, _ in clusters[cluster] if base)
    cand_total = sum(1 for cluster in cluster_ids for _, cand in clusters[cluster] if cand)
    point_delta = round((cand_total - base_total) / total_cases, 4)
    rng = random.Random(seed)
    deltas: list[float] = []
    for _ in range(max(1, samples)):
        chosen = [cluster_ids[rng.randrange(len(cluster_ids))] for _ in cluster_ids]
        n = 0
        base_success = 0
        cand_success = 0
        for cluster in chosen:
            for base, cand in clusters[cluster]:
                n += 1
                base_success += int(base)
                cand_success += int(cand)
        if n:
            deltas.append((cand_success - base_success) / n)
    deltas.sort()

    def quantile(fraction: float) -> float:
        if not deltas:
            return 0.0
        index = min(len(deltas) - 1, max(0, round(fraction * (len(deltas) - 1))))
        return round(deltas[index], 4)

    return {
        "delta": point_delta,
        "ci_low": quantile(0.025),
        "ci_high": quantile(0.975),
        "clusters": len(cluster_ids),
        "interval_method": "paired cluster bootstrap (seeded)",
    }


def run_paired_evaluation(
    cases: Sequence[EvaluationCase],
    arms: Mapping[str, Callable[[ArmInput], Any]],
    *,
    verifier: Callable[[Any, EvaluationCase], bool],
    model_id: str,
    harness: str,
    config: Mapping[str, Any] | None = None,
    seeds: Sequence[int] = (0,),
    dataset_custody: str = "local-fixture",
    bootstrap_samples: int = 200,
    bootstrap_seed: int = 42,
) -> dict[str, Any]:
    """Evaluate paired arms deterministically on identical cases/settings."""
    if not cases:
        raise ValueError("at least one evaluation case is required")
    if len({case.case_id for case in cases}) != len(cases):
        raise ValueError("duplicate evaluation case_id")
    if not model_id or not harness:
        raise ValueError("model_id and harness metadata are required")
    if not dataset_custody:
        raise ValueError("dataset_custody metadata is required")
    if bootstrap_samples < 1:
        raise ValueError("bootstrap_samples must be positive")
    if not seeds:
        raise ValueError("at least one seed must be recorded")
    missing_arms = [name for name in REQUIRED_ARMS if name not in arms]
    if missing_arms:
        raise ValueError(f"missing required arms: {missing_arms}")
    if any(not callable(arms[name]) for name in REQUIRED_ARMS):
        raise ValueError("arms must be callables")

    evidence: list[dict[str, Any]] = []
    outcomes: dict[str, dict[str, bool]] = {name: {} for name in REQUIRED_ARMS}
    controls: dict[str, list[bool]] = {name: [] for name in REQUIRED_ARMS}
    costs: dict[str, int] = {name: 0 for name in REQUIRED_ARMS}
    latencies: dict[str, float] = {name: 0.0 for name in REQUIRED_ARMS}
    errors: dict[str, int] = {name: 0 for name in REQUIRED_ARMS}
    normal_cases = [case for case in cases if not case.negative_control]

    for case in cases:
        arm_input = ArmInput(case_id=case.case_id, category=case.category, input=case.input)
        for arm_name in REQUIRED_ARMS:
            try:
                raw = arms[arm_name](arm_input)
                result = _normalize_result(raw)
                verified = bool(verifier(result.value, case))
                error_type: str | None = None
            except Exception as exc:  # arms are untrusted callables; record type only
                result = ArmResult(value=None)
                verified = False
                error_type = type(exc).__name__
                errors[arm_name] += 1
            if case.negative_control:
                success: bool | None = None
                control_validated = not verified
                controls[arm_name].append(control_validated)
            else:
                expected = True if case.expected_pass is None else bool(case.expected_pass)
                success = verified == expected
                control_validated = False
                outcomes[arm_name][case.case_id] = success
            costs[arm_name] += result.cost_tokens
            latencies[arm_name] += result.latency_ms
            redacted_output = governance.redact_text(str(result.value))
            preview = redacted_output[:240]
            evidence.append(
                {
                    "case_id": case.case_id,
                    "category": case.category,
                    "split": case.split,
                    "negative_control": case.negative_control,
                    "counted_in_success": not case.negative_control,
                    "arm": arm_name,
                    "success": success,
                    "negative_control_validated": control_validated
                    if case.negative_control
                    else None,
                    "verified": verified,
                    "error_type": error_type,
                    "cost_tokens": result.cost_tokens,
                    "latency_ms": round(result.latency_ms, 3),
                    "output_sha256": hashlib.sha256(
                        redacted_output.encode("utf-8", errors="replace")
                    ).hexdigest(),
                    "output_preview_redacted": preview,
                }
            )

    arm_metrics: dict[str, Any] = {}
    for arm_name in REQUIRED_ARMS:
        total = len(normal_cases)
        successes = sum(1 for value in outcomes[arm_name].values() if value)
        per_category: dict[str, Any] = {}
        for category in SUITE_KINDS:
            cat_cases = [case for case in normal_cases if case.category == category]
            if not cat_cases:
                continue
            cat_success = sum(int(outcomes[arm_name][case.case_id]) for case in cat_cases)
            cat_cost = sum(
                entry["cost_tokens"]
                for entry in evidence
                if entry["arm"] == arm_name and entry["category"] == category
            )
            per_category[category] = _metric_summary(cat_success, len(cat_cases), cat_cost)
        control_total = len(controls[arm_name])
        control_validated_count = sum(1 for item in controls[arm_name] if item)
        arm_metrics[arm_name] = {
            **_metric_summary(successes, total, costs[arm_name]),
            "latency_ms_total": round(latencies[arm_name], 3),
            "errors": errors[arm_name],
            "negative_controls": {
                "cases": control_total,
                "validated": control_validated_count,
                "validation_rate": round(control_validated_count / control_total, 4)
                if control_total
                else None,
            },
            "per_category": per_category,
        }

    deltas: dict[str, Any] = {}
    for base_name in ("host_only", "current"):
        comparison: dict[str, Any] = {}
        for category in ["all", *SUITE_KINDS]:
            selected = [
                case for case in normal_cases if category == "all" or case.category == category
            ]
            if not selected:
                continue
            pairs = []
            for case in selected:
                cluster = str(case.metadata.get("cluster", case.case_id))
                pairs.append(
                    (
                        cluster,
                        outcomes[base_name][case.case_id],
                        outcomes["new"][case.case_id],
                    )
                )
            comparison[category] = _cluster_bootstrap_delta(
                pairs, seed=bootstrap_seed, samples=bootstrap_samples
            )
            base_rate = sum(int(outcomes[base_name][case.case_id]) for case in selected) / len(
                selected
            )
            new_rate = sum(int(outcomes["new"][case.case_id]) for case in selected) / len(selected)
            comparison[category]["base_success_rate"] = round(base_rate, 4)
            comparison[category]["new_success_rate"] = round(new_rate, 4)
        deltas[f"new_vs_{base_name}"] = comparison

    split_counts = {split: sum(1 for case in cases if case.split == split) for split in SPLITS}
    negative_controls = sum(1 for case in cases if case.negative_control)
    return {
        "schema_version": 1,
        "diagnostic_only": True,
        "qualification_claim": False,
        "settings": {
            "model_id": model_id,
            "harness": harness,
            "config": dict(config or {}),
            "seeds": list(seeds),
            "bootstrap_samples": bootstrap_samples,
            "bootstrap_seed": bootstrap_seed,
            "dataset_custody": dataset_custody,
            "paired_identical_inputs": True,
            "split_counts": split_counts,
            "negative_control_cases": negative_controls,
            "categories": sorted({case.category for case in cases}),
        },
        "arms": arm_metrics,
        "deltas": deltas,
        "evidence": evidence,
    }
