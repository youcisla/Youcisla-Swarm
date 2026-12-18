"""Diagnostic skill efficacy and judge-agreement reporting (S8-03)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class EfficacyObservation:
    case_id: str
    skill_id: str
    domain: str
    harness: str
    baseline_success: bool
    skill_success: bool
    baseline_cost_tokens: int = 0
    skill_cost_tokens: int = 0

    def __post_init__(self) -> None:
        if not self.case_id or not self.skill_id or not self.domain or not self.harness:
            raise ValueError("case_id, skill_id, domain and harness are required")
        if self.baseline_cost_tokens < 0 or self.skill_cost_tokens < 0:
            raise ValueError("cost tokens must be non-negative")


def _summary(rows: Sequence[EfficacyObservation]) -> dict[str, Any]:
    total = len(rows)
    base_success = sum(int(row.baseline_success) for row in rows)
    skill_success = sum(int(row.skill_success) for row in rows)
    base_cost = sum(row.baseline_cost_tokens for row in rows)
    skill_cost = sum(row.skill_cost_tokens for row in rows)
    base_rate = base_success / total if total else 0.0
    skill_rate = skill_success / total if total else 0.0
    return {
        "cases": total,
        "baseline_success_rate": round(base_rate, 4),
        "with_skill_success_rate": round(skill_rate, 4),
        "success_delta": round(skill_rate - base_rate, 4),
        "negative_delta": skill_success < base_success,
        "baseline_cost_tokens": base_cost,
        "with_skill_cost_tokens": skill_cost,
        "baseline_cost_per_success": round(base_cost / base_success, 2) if base_success else None,
        "with_skill_cost_per_success": round(skill_cost / skill_success, 2)
        if skill_success
        else None,
    }


def evaluate_skill_efficacy(observations: Sequence[EfficacyObservation]) -> dict[str, Any]:
    """Compare curated skill vs no-skill arms on deterministic fixture outcomes."""
    if not observations:
        raise ValueError("at least one observation is required")
    case_ids = [row.case_id for row in observations]
    if len(set(case_ids)) != len(case_ids):
        raise ValueError("duplicate case_id in efficacy observations")
    by_skill: dict[str, list[EfficacyObservation]] = defaultdict(list)
    by_domain: dict[str, list[EfficacyObservation]] = defaultdict(list)
    by_harness: dict[str, list[EfficacyObservation]] = defaultdict(list)
    by_skill_domain_harness: dict[tuple[str, str, str], list[EfficacyObservation]] = defaultdict(
        list
    )
    for row in observations:
        by_skill[row.skill_id].append(row)
        by_domain[row.domain].append(row)
        by_harness[row.harness].append(row)
        by_skill_domain_harness[(row.skill_id, row.domain, row.harness)].append(row)
    overall = _summary(observations)
    per_skill = {key: _summary(value) for key, value in sorted(by_skill.items())}
    per_domain = {key: _summary(value) for key, value in sorted(by_domain.items())}
    per_harness = {key: _summary(value) for key, value in sorted(by_harness.items())}
    per_combination = [
        {
            "skill_id": key[0],
            "domain": key[1],
            "harness": key[2],
            **_summary(value),
        }
        for key, value in sorted(by_skill_domain_harness.items())
    ]
    negative: list[dict[str, Any]] = []
    for skill_id, summary in per_skill.items():
        if summary["negative_delta"]:
            negative.append({"scope": "skill", "id": skill_id, **summary})
    for domain, summary in per_domain.items():
        if summary["negative_delta"]:
            negative.append({"scope": "domain", "id": domain, **summary})
    for harness, summary in per_harness.items():
        if summary["negative_delta"]:
            negative.append({"scope": "harness", "id": harness, **summary})
    return {
        "schema_version": 1,
        "diagnostic_only": True,
        "qualification_gates_evaluated": False,
        "qualification_claim": False,
        "external_aggregates_imported": False,
        "overall": overall,
        "per_skill": per_skill,
        "per_domain": per_domain,
        "per_harness": per_harness,
        "per_skill_domain_harness": per_combination,
        "negative_deltas": negative,
        "notes": [
            "Deterministic fixture diagnostic only; not a qualification gate.",
            "External benchmark aggregate scores are never imported as Foundry results.",
        ],
    }


def judge_agreement(
    judge_labels: Sequence[str],
    reference_labels: Sequence[str],
    *,
    labels: Sequence[str] | None = None,
    reference_provenance: str = "unspecified",
) -> dict[str, Any]:
    """Accuracy, per-label counts and Cohen's kappa against reference labels."""
    if len(judge_labels) != len(reference_labels):
        raise ValueError("label sequences must have equal length")
    if not judge_labels:
        raise ValueError("at least one label pair is required")
    if reference_provenance not in {"deterministic", "human", "unspecified"}:
        raise ValueError("reference_provenance must be deterministic, human or unspecified")
    categories = sorted(
        set(judge_labels) | set(reference_labels) | (set(labels) if labels is not None else set())
    )
    total = len(judge_labels)
    correct = sum(
        1 for judged, ref in zip(judge_labels, reference_labels, strict=True) if judged == ref
    )
    per_label: dict[str, dict[str, Any]] = {}
    for label in categories:
        support = sum(1 for ref in reference_labels if ref == label)
        predicted = sum(1 for judged in judge_labels if judged == label)
        true_positive = sum(
            1
            for judged, ref in zip(judge_labels, reference_labels, strict=True)
            if judged == label and ref == label
        )
        per_label[label] = {
            "reference_count": support,
            "judge_count": predicted,
            "true_positive": true_positive,
            "recall": round(true_positive / support, 4) if support else None,
            "precision": round(true_positive / predicted, 4) if predicted else None,
        }
    expected = 0.0
    for label in categories:
        judge_rate = sum(1 for judged in judge_labels if judged == label) / total
        ref_rate = sum(1 for ref in reference_labels if ref == label) / total
        expected += judge_rate * ref_rate
    observed = correct / total
    if expected >= 1.0:
        kappa = 1.0 if observed >= 1.0 else 0.0
    else:
        kappa = round((observed - expected) / (1.0 - expected), 4)
    return {
        "schema_version": 1,
        "diagnostic_only": True,
        "qualification_gates_evaluated": False,
        "qualification_claim": False,
        "external_aggregates_imported": False,
        "reference_provenance": reference_provenance,
        "samples": total,
        "accuracy": round(observed, 4),
        "cohen_kappa": kappa,
        "per_label": per_label,
    }
