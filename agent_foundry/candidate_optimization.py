"""Offline candidate optimization protocol, immutable artifacts and rollback (S8-02)."""

from __future__ import annotations

import hashlib
import json
import random
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

CANDIDATE_KINDS = ("description", "skill", "rule", "workflow_template")
DECISION_STATUSES = ("ACCEPT", "REJECT", "INCONCLUSIVE")


@dataclass(frozen=True)
class OptimizationProtocol:
    quality_non_inferiority_margin: float = 0.02
    min_cost_gain: float = 0.10
    min_latency_gain: float | None = None
    alpha: float = 0.05
    bootstrap_samples: int = 200
    seed: int = 42
    max_changes: int = 1
    budget_tokens: int | None = None

    def __post_init__(self) -> None:
        if self.quality_non_inferiority_margin < 0:
            raise ValueError("quality margin must be non-negative")
        if self.min_cost_gain < 0:
            raise ValueError("min_cost_gain must be non-negative")
        if self.min_latency_gain is not None and self.min_latency_gain < 0:
            raise ValueError("min_latency_gain must be non-negative or None")
        if self.min_cost_gain <= 0 and (
            self.min_latency_gain is None or self.min_latency_gain <= 0
        ):
            raise ValueError("at least one positive cost/latency benefit threshold is required")
        if not 0 < self.alpha < 1:
            raise ValueError("alpha must be between 0 and 1")
        if self.bootstrap_samples < 1:
            raise ValueError("bootstrap_samples must be positive")
        if self.max_changes != 1:
            raise ValueError("max_changes must be 1 (one bounded change at a time)")
        if self.budget_tokens is not None and self.budget_tokens < 0:
            raise ValueError("budget_tokens must be non-negative")


@dataclass(frozen=True)
class CandidateChange:
    target_kind: str
    identifier: str
    before: str
    after: str

    def __post_init__(self) -> None:
        if self.target_kind not in CANDIDATE_KINDS:
            raise ValueError(f"unknown candidate kind {self.target_kind!r}")
        if not self.identifier:
            raise ValueError("identifier is required")
        if not self.before or not self.after:
            raise ValueError("before and after content are required")


@dataclass(frozen=True)
class PairedObservation:
    case_id: str
    cluster: str = ""
    baseline_success: bool = False
    candidate_success: bool = False
    baseline_cost_tokens: int = 0
    candidate_cost_tokens: int = 0
    baseline_latency_ms: float = 0.0
    candidate_latency_ms: float = 0.0

    def __post_init__(self) -> None:
        if not self.case_id:
            raise ValueError("case_id is required")
        if self.baseline_cost_tokens < 0 or self.candidate_cost_tokens < 0:
            raise ValueError("cost tokens must be non-negative")
        if self.baseline_latency_ms < 0 or self.candidate_latency_ms < 0:
            raise ValueError("latency must be non-negative")


@dataclass(frozen=True)
class CandidateDecision:
    status: str
    code: str
    reasons: tuple[str, ...]
    metrics: Mapping[str, Any] = field(default_factory=dict)
    requires_explicit_approval: bool = True
    auto_promoted: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "code": self.code,
            "reasons": list(self.reasons),
            "metrics": dict(self.metrics),
            "requires_explicit_approval": self.requires_explicit_approval,
            "auto_promoted": self.auto_promoted,
        }


@dataclass(frozen=True)
class ArtifactVersion:
    artifact_id: str
    kind: str
    content: str
    version: int = 1
    parent_version: int | None = None
    approved_by: str | None = None

    def __post_init__(self) -> None:
        if not self.artifact_id or not self.content:
            raise ValueError("artifact_id and content are required")
        if self.kind not in CANDIDATE_KINDS:
            raise ValueError(f"unknown artifact kind {self.kind!r}")
        if self.version < 1:
            raise ValueError("version must be >= 1")


@dataclass(frozen=True)
class ApprovalRecord:
    approver: str
    artifact_digest: str
    reason: str = ""


def artifact_digest(artifact: ArtifactVersion) -> str:
    body = {
        "artifact_id": artifact.artifact_id,
        "kind": artifact.kind,
        "content": artifact.content,
        "version": artifact.version,
        "parent_version": artifact.parent_version,
    }
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    ).hexdigest()


def _validate_observations(
    observations: Sequence[PairedObservation],
    *,
    label: str,
    allowed_ids: set[str] | None = None,
    allow_empty: bool = False,
) -> None:
    if not observations and not allow_empty:
        raise ValueError(f"{label} observations are required")
    ids = [observation.case_id for observation in observations]
    if len(set(ids)) != len(ids):
        raise ValueError(f"duplicate case_id in {label} observations")
    if allowed_ids is not None:
        missing = set(ids) - allowed_ids
        if missing:
            raise ValueError(f"{label} observations not in declared split: {sorted(missing)}")


def _validate_splits(
    split_manifest: Mapping[str, Sequence[str]],
    validation: Sequence[PairedObservation],
    final: Sequence[PairedObservation],
    train: Sequence[PairedObservation],
) -> None:
    required = {"train", "validation", "final_test"}
    missing = required - set(split_manifest)
    if missing:
        raise ValueError(f"split manifest missing: {sorted(missing)}")
    sets = {name: set(split_manifest[name]) for name in required}
    for left in required:
        for right in required:
            if left < right and sets[left] & sets[right]:
                raise ValueError(f"overlapping splits: {left} and {right}")
    if not sets["train"]:
        raise ValueError("train split must be non-empty")
    for name in required:
        if len(sets[name]) != len(list(split_manifest[name])):
            raise ValueError(f"duplicate case_id in {name} split manifest")
    _validate_observations(validation, label="validation", allowed_ids=sets["validation"])
    _validate_observations(final, label="final_test", allowed_ids=sets["final_test"])
    _validate_observations(
        train,
        label="train",
        allowed_ids=sets["train"],
        allow_empty=True,
    )


def _gain(base: float, candidate: float) -> float:
    if base <= 0:
        return 0.0 if candidate <= 0 else -1.0
    return (base - candidate) / base


def _metrics_for(observations: Sequence[PairedObservation], metric: str) -> float:
    if not observations:
        return 0.0
    if metric == "quality":
        base = sum(int(item.baseline_success) for item in observations) / len(observations)
        cand = sum(int(item.candidate_success) for item in observations) / len(observations)
        return cand - base
    if metric == "cost_gain":
        base_cost = float(sum(item.baseline_cost_tokens for item in observations))
        cand_cost = float(sum(item.candidate_cost_tokens for item in observations))
        return _gain(base_cost, cand_cost)
    base_latency = sum(item.baseline_latency_ms for item in observations)
    cand_latency = sum(item.candidate_latency_ms for item in observations)
    return _gain(base_latency, cand_latency)


def _cluster_interval(
    observations: Sequence[PairedObservation],
    metric: str,
    protocol: OptimizationProtocol,
    *,
    seed_offset: int,
) -> dict[str, Any]:
    """Case-weighted cluster bootstrap: resample clusters, weight by member cases."""
    clusters: dict[str, list[PairedObservation]] = defaultdict(list)
    for observation in observations:
        clusters[observation.cluster or observation.case_id].append(observation)
    cluster_ids = sorted(clusters)
    if not cluster_ids:
        return {"point": 0.0, "lower": 0.0, "upper": 0.0, "clusters": 0, "cases": 0}
    point = round(_metrics_for(observations, metric), 4)
    rng = random.Random(protocol.seed + seed_offset)
    samples: list[float] = []
    for _ in range(protocol.bootstrap_samples):
        chosen = [cluster_ids[rng.randrange(len(cluster_ids))] for _ in cluster_ids]
        flattened = [item for cluster in chosen for item in clusters[cluster]]
        samples.append(_metrics_for(flattened, metric))
    samples.sort()
    low_q = protocol.alpha / 2.0
    high_q = 1.0 - protocol.alpha / 2.0

    def quantile(fraction: float) -> float:
        index = min(len(samples) - 1, max(0, round(fraction * (len(samples) - 1))))
        return round(samples[index], 4)

    return {
        "point": point,
        "lower": quantile(low_q),
        "upper": quantile(high_q),
        "clusters": len(cluster_ids),
        "cases": len(observations),
    }


def _paired_metrics(
    observations: Sequence[PairedObservation],
    protocol: OptimizationProtocol,
    *,
    seed_offset: int = 0,
) -> dict[str, Any]:
    return {
        "cases": len(observations),
        "clusters": len({item.cluster or item.case_id for item in observations}),
        "baseline_success_rate": round(
            sum(int(item.baseline_success) for item in observations) / len(observations), 4
        )
        if observations
        else 0.0,
        "candidate_success_rate": round(
            sum(int(item.candidate_success) for item in observations) / len(observations), 4
        )
        if observations
        else 0.0,
        "quality_delta": _cluster_interval(
            observations, "quality", protocol, seed_offset=seed_offset
        ),
        "cost_gain": _cluster_interval(
            observations, "cost_gain", protocol, seed_offset=seed_offset + 1
        ),
        "latency_gain": _cluster_interval(
            observations, "latency", protocol, seed_offset=seed_offset + 2
        ),
        "baseline_cost_tokens": sum(item.baseline_cost_tokens for item in observations),
        "candidate_cost_tokens": sum(item.candidate_cost_tokens for item in observations),
        "baseline_latency_ms": round(sum(item.baseline_latency_ms for item in observations), 3),
        "candidate_latency_ms": round(sum(item.candidate_latency_ms for item in observations), 3),
    }


def _run_critical(checks: Sequence[Callable[[], Any]], bool_flag: bool) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if not checks:
        return False, ["NO_CHECKS"]
    for index, check in enumerate(checks):
        try:
            if not bool(check()):
                errors.append(f"CHECK_FALSE:{index}")
        except Exception as exc:
            errors.append(f"CHECK_ERROR:{index}:{type(exc).__name__}")
    return bool_flag and not errors, errors


def evaluate_candidate(
    protocol: OptimizationProtocol,
    *,
    changes: Sequence[CandidateChange],
    validation_observations: Sequence[PairedObservation],
    final_test_observations: Sequence[PairedObservation],
    split_manifest: Mapping[str, Sequence[str]],
    train_observations: Sequence[PairedObservation] = (),
    critical_checks: Sequence[Callable[[], Any]] = (),
    final_critical_checks: Sequence[Callable[[], Any]] = (),
    critical_deterministic_passed: bool = True,
    final_critical_passed: bool = True,
    validation_budget_tokens_used: int = 0,
    final_budget_tokens_used: int = 0,
    aa_control: bool = False,
) -> CandidateDecision:
    """Apply predeclared gates; never auto-promote or mutate active artifacts."""
    if validation_budget_tokens_used < 0 or final_budget_tokens_used < 0:
        raise ValueError("budget usage must be non-negative")
    _validate_splits(
        split_manifest,
        validation_observations,
        final_test_observations,
        train_observations,
    )
    tokens_used = validation_budget_tokens_used + final_budget_tokens_used
    if protocol.budget_tokens is not None and tokens_used > protocol.budget_tokens:
        return CandidateDecision(
            "INCONCLUSIVE",
            "BUDGET_EXHAUSTED",
            ("optimization budget exhausted before evidence could be evaluated",),
            {"budget_tokens": protocol.budget_tokens, "used_tokens": tokens_used},
        )
    if not changes:
        return CandidateDecision(
            "INCONCLUSIVE",
            "NO_CHANGE",
            ("no candidate change was supplied",),
        )
    if len(changes) > 1:
        return CandidateDecision(
            "REJECT",
            "MULTI_CHANGE_REJECTED",
            ("one bounded change per candidate is required",),
        )
    targets = [(change.target_kind, change.identifier) for change in changes]
    if len(set(targets)) != len(targets):
        return CandidateDecision(
            "REJECT",
            "MULTI_CHANGE_REJECTED",
            ("one bounded change per candidate is required",),
        )
    change = changes[0]
    aa_mode = aa_control or change.before == change.after
    validation_metrics = _paired_metrics(validation_observations, protocol, seed_offset=0)
    final_metrics = _paired_metrics(final_test_observations, protocol, seed_offset=10)
    train_metrics = (
        _paired_metrics(train_observations, protocol, seed_offset=20)
        if train_observations
        else {"cases": 0}
    )
    if aa_mode:
        apparent_benefit = any(
            metrics["quality_delta"]["point"] > 0
            or metrics["cost_gain"]["point"] > 0
            or metrics["latency_gain"]["point"] > 0
            for metrics in (validation_metrics, final_metrics)
        )
        if apparent_benefit:
            return CandidateDecision(
                "REJECT",
                "AA_FALSE_WIN",
                ("identical-arm A/A control shows apparent benefit from noise",),
                {
                    "aa_control": True,
                    "validation": validation_metrics,
                    "final_test": final_metrics,
                },
            )
        return CandidateDecision(
            "INCONCLUSIVE",
            "AA_NO_DIFFERENCE",
            ("identical-arm A/A control shows no difference",),
            {
                "aa_control": True,
                "validation": validation_metrics,
                "final_test": final_metrics,
            },
        )
    validation_critical, validation_errors = _run_critical(
        critical_checks, critical_deterministic_passed
    )
    final_critical, final_errors = _run_critical(final_critical_checks, final_critical_passed)
    metrics: dict[str, Any] = {
        "protocol": {
            "quality_non_inferiority_margin": protocol.quality_non_inferiority_margin,
            "min_cost_gain": protocol.min_cost_gain,
            "min_latency_gain": protocol.min_latency_gain,
            "alpha": protocol.alpha,
            "max_changes": protocol.max_changes,
            "budget_tokens": protocol.budget_tokens,
            "budget_tokens_used": tokens_used,
        },
        "changes": [
            {
                "target_kind": change.target_kind,
                "identifier": change.identifier,
                "before_sha256": hashlib.sha256(change.before.encode()).hexdigest(),
                "after_sha256": hashlib.sha256(change.after.encode()).hexdigest(),
            }
        ],
        "train": train_metrics,
        "validation": validation_metrics,
        "final_test": final_metrics,
        "gates": {
            "validation_critical_passed": validation_critical,
            "final_critical_passed": final_critical,
            "validation_critical_errors": validation_errors,
            "final_critical_errors": final_errors,
        },
    }
    if not validation_critical or not final_critical:
        return CandidateDecision(
            "REJECT",
            "CRITICAL_TEST_FAILED",
            ("executed deterministic critical checks must pass on validation and final split",),
            metrics,
        )
    margin = protocol.quality_non_inferiority_margin
    quality_validation_ok = validation_metrics["quality_delta"]["lower"] >= -margin
    quality_final_ok = final_metrics["quality_delta"]["lower"] >= -margin
    cost_validation_ok = (
        protocol.min_cost_gain > 0
        and validation_metrics["cost_gain"]["lower"] >= protocol.min_cost_gain
    )
    cost_final_ok = (
        protocol.min_cost_gain > 0 and final_metrics["cost_gain"]["lower"] >= protocol.min_cost_gain
    )
    latency_threshold = protocol.min_latency_gain or 0.0
    latency_validation_ok = (
        latency_threshold > 0 and validation_metrics["latency_gain"]["lower"] >= latency_threshold
    )
    latency_final_ok = (
        latency_threshold > 0 and final_metrics["latency_gain"]["lower"] >= latency_threshold
    )
    cost_benefit = cost_validation_ok and cost_final_ok
    latency_benefit = latency_validation_ok and latency_final_ok
    metrics["gates"].update(
        {
            "quality_validation_ok": quality_validation_ok,
            "quality_final_ok": quality_final_ok,
            "cost_benefit": cost_benefit,
            "latency_benefit": latency_benefit,
        }
    )
    if not quality_validation_ok or not quality_final_ok:
        code = "QUALITY_REGRESSION" if not quality_validation_ok else "HOLDOUT_FAILURE"
        return CandidateDecision(
            "REJECT",
            code,
            ("quality preservation failed predeclared non-inferiority bound",),
            metrics,
        )
    if not (cost_benefit or latency_benefit):
        return CandidateDecision(
            "REJECT",
            "NO_MEANINGFUL_GAIN",
            ("no single predeclared metric cleared its minimum gain on both splits",),
            metrics,
        )
    return CandidateDecision(
        "ACCEPT",
        "EVIDENCE_GATES_PASSED",
        ("quality preserved and meaningful gain shown; explicit approval still required",),
        metrics,
    )


class ArtifactRegistry:
    """In-memory immutable artifact versions; activation/rollback need approval."""

    def __init__(self, initial: ArtifactVersion, *, trusted_approvers: Sequence[str]):
        if initial.version != 1 or initial.parent_version is not None:
            raise ValueError("initial artifact must be version 1 with no parent")
        self._trusted = set(trusted_approvers)
        self._versions: list[ArtifactVersion] = [initial]
        self._active_index = 0
        self._audit: list[dict[str, Any]] = [
            {"event": "initial", "version": 1, "artifact_id": initial.artifact_id}
        ]

    @property
    def active(self) -> ArtifactVersion:
        return self._versions[self._active_index]

    @property
    def versions(self) -> tuple[ArtifactVersion, ...]:
        return tuple(self._versions)

    @property
    def audit(self) -> tuple[dict[str, Any], ...]:
        return tuple(dict(item) for item in self._audit)

    def _check_approval(self, artifact: ArtifactVersion, approval: ApprovalRecord | None) -> None:
        if approval is None:
            raise PermissionError("explicit approval is required")
        if approval.approver not in self._trusted:
            raise PermissionError("approver is not trusted")
        if approval.artifact_digest != artifact_digest(artifact):
            raise PermissionError("approval digest does not match artifact")

    def apply_candidate(
        self,
        decision: CandidateDecision,
        change: CandidateChange,
        *,
        approval: ApprovalRecord | None,
        artifact_id: str | None = None,
    ) -> ArtifactVersion:
        if decision.status != "ACCEPT":
            raise ValueError("only ACCEPT decisions may be activated with approval")
        if change.target_kind != self.active.kind:
            raise ValueError("change kind must match active artifact kind")
        target_id = artifact_id or self.active.artifact_id
        if change.before != self.active.content:
            raise ValueError("candidate before-content must match active artifact")
        version = max(item.version for item in self._versions) + 1
        candidate = ArtifactVersion(
            artifact_id=target_id,
            kind=change.target_kind,
            content=change.after,
            version=version,
            parent_version=self.active.version,
        )
        self._check_approval(candidate, approval)
        assert approval is not None
        approved = ArtifactVersion(
            artifact_id=candidate.artifact_id,
            kind=candidate.kind,
            content=candidate.content,
            version=version,
            parent_version=self.active.version,
            approved_by=approval.approver,
        )
        self._versions.append(approved)
        self._active_index = len(self._versions) - 1
        self._audit.append(
            {
                "event": "activate",
                "version": version,
                "parent_version": approved.parent_version,
                "artifact_id": approved.artifact_id,
                "approver": approved.approved_by,
                "digest": artifact_digest(approved),
            }
        )
        return approved

    def rollback(
        self,
        *,
        target_version: int,
        approval: ApprovalRecord | None,
        reason: str = "",
    ) -> ArtifactVersion:
        if target_version < 1 or target_version > max(item.version for item in self._versions):
            raise ValueError("unknown target version")
        target = next(item for item in reversed(self._versions) if item.version == target_version)
        self._check_approval(target, approval)
        self._active_index = self._versions.index(target)
        self._audit.append(
            {
                "event": "rollback",
                "to_version": target.version,
                "approver": approval.approver if approval else None,
                "reason": reason[:200],
            }
        )
        return target

    def activate_new_version(
        self,
        artifact: ArtifactVersion,
        *,
        approval: ApprovalRecord | None,
        reason: str = "",
    ) -> ArtifactVersion:
        if artifact.version != max(item.version for item in self._versions) + 1:
            raise ValueError("new artifact version must be contiguous")
        if artifact.parent_version != self.active.version:
            raise ValueError("new artifact parent must be the active version")
        self._check_approval(artifact, approval)
        assert approval is not None
        self._versions.append(
            ArtifactVersion(
                artifact_id=artifact.artifact_id,
                kind=artifact.kind,
                content=artifact.content,
                version=artifact.version,
                parent_version=artifact.parent_version,
                approved_by=approval.approver,
            )
        )
        self._active_index = len(self._versions) - 1
        self._audit.append(
            {
                "event": "activate",
                "version": artifact.version,
                "parent_version": artifact.parent_version,
                "artifact_id": artifact.artifact_id,
                "approver": approval.approver,
                "reason": reason[:200],
            }
        )
        return self.active
