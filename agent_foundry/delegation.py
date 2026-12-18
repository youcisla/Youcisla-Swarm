"""Bounded, authority-attenuated delegation planning (S4-03).

This module never spawns agents or performs side effects. It validates child
task contracts against role/model policy, fan-out, depth, budgets, authority
attenuation and host enforcement availability; when enforcement is unavailable
risky delegation is denied and read-only work is marked advisory.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from . import model_catalog

ROLES = ("advisor", "engineer", "reviewer")
AUTHORITY_KEYS = ("write_files", "network", "execute", "delegate")
RISKY_AUTHORITIES = frozenset({"write_files", "network", "execute", "delegate"})
DEFAULT_ROLE_MODELS: dict[str, tuple[str, ...]] = {
    "advisor": ("fable", "opus", "sonnet"),
    "engineer": ("sonnet", "haiku"),
    "reviewer": ("opus", "fable"),
}


@dataclass(frozen=True)
class DelegationPolicy:
    max_fanout: int = 4
    max_depth: int = 2
    allowed_models: Mapping[str, tuple[str, ...]] = field(
        default_factory=lambda: {role: models for role, models in DEFAULT_ROLE_MODELS.items()}
    )
    allow_unknown_models: bool = False

    def __post_init__(self) -> None:
        if self.max_fanout < 0 or self.max_depth < 0:
            raise ValueError("max_fanout and max_depth must be non-negative")


@dataclass(frozen=True)
class DelegationTask:
    task_id: str
    role: str
    objective: str
    expected_outputs: tuple[str, ...]
    model: str
    budget_tokens: int
    authority: Mapping[str, bool] = field(default_factory=dict)
    files: tuple[str, ...] = ()
    required_inputs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.budget_tokens < 0:
            raise ValueError("budget_tokens must be non-negative")


@dataclass(frozen=True)
class AcceptedDelegation:
    task: DelegationTask
    model_id: str
    child_depth: int
    advisory: bool
    enforcement: str


@dataclass(frozen=True)
class DelegationDiagnostic:
    code: str
    message: str
    task_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "task_id": self.task_id}


@dataclass(frozen=True)
class DelegationPlan:
    accepted: tuple[AcceptedDelegation, ...]
    rejected_task_ids: tuple[str, ...]
    diagnostics: tuple[DelegationDiagnostic, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": [
                {
                    "task_id": item.task.task_id,
                    "role": item.task.role,
                    "model_id": item.model_id,
                    "child_depth": item.child_depth,
                    "advisory": item.advisory,
                    "enforcement": item.enforcement,
                    "budget_tokens": item.task.budget_tokens,
                    "authority": dict(item.task.authority),
                }
                for item in self.accepted
            ],
            "rejected_task_ids": list(self.rejected_task_ids),
            "diagnostics": [item.to_dict() for item in self.diagnostics],
        }


def _model_known(model_id: str) -> bool:
    return any(
        entry["id"] == model_id and entry["status"] == "active"
        for entry in model_catalog.list_models()
    )


def plan_delegation(
    tasks: Sequence[DelegationTask],
    *,
    policy: DelegationPolicy | None = None,
    parent_budget_tokens: int = 0,
    parent_authority: Mapping[str, bool] | None = None,
    depth: int = 0,
    host_enforcement_available: bool = False,
    cancelled: bool = False,
    completed_task_ids: Sequence[str] = (),
) -> DelegationPlan:
    if parent_budget_tokens < 0:
        raise ValueError("parent_budget_tokens must be non-negative")
    if depth < 0:
        raise ValueError("depth must be non-negative")
    policy = policy or DelegationPolicy()
    parent = {key: bool((parent_authority or {}).get(key, False)) for key in AUTHORITY_KEYS}
    diagnostics: list[DelegationDiagnostic] = []
    rejected: list[str] = []
    if cancelled:
        return DelegationPlan(
            (),
            tuple(task.task_id for task in tasks),
            (DelegationDiagnostic("CANCELLED", "delegation cancelled"),),
        )
    if depth >= policy.max_depth:
        return DelegationPlan(
            (),
            tuple(task.task_id for task in tasks),
            (
                DelegationDiagnostic(
                    "DEPTH_LIMIT", f"delegation depth {depth} reached max {policy.max_depth}"
                ),
            ),
        )
    accepted: list[AcceptedDelegation] = []
    seen_ids: set[str] = set()
    seen_completed = set(completed_task_ids)
    claimed_files: dict[str, str] = {}
    remaining_budget = parent_budget_tokens
    for task in tasks:

        def reject(task_id: str, code: str, message: str) -> None:
            diagnostics.append(DelegationDiagnostic(code, message, task_id))
            rejected.append(task_id)

        if task.task_id in seen_ids:
            reject(task.task_id, "DUPLICATE_TASK", f"duplicate delegation task id {task.task_id!r}")
            continue
        seen_ids.add(task.task_id)
        if task.task_id in seen_completed:
            reject(
                task.task_id,
                "DUPLICATE_COMPLETION",
                f"task {task.task_id!r} has already completed",
            )
            continue
        if task.role not in ROLES:
            reject(task.task_id, "UNKNOWN_ROLE", f"unknown role {task.role!r}")
            continue
        if not task.objective.strip() or not task.expected_outputs:
            reject(
                task.task_id,
                "INCOMPLETE_CONTRACT",
                "objective and explicit expected outputs are required",
            )
            continue
        if task.budget_tokens <= 0:
            reject(task.task_id, "INVALID_BUDGET", "child budget_tokens must be positive")
            continue
        if len(accepted) >= policy.max_fanout:
            reject(task.task_id, "FANOUT_LIMIT", f"fanout limit {policy.max_fanout} reached")
            continue
        model_id = model_catalog.resolve_model(task.model)
        allowed = policy.allowed_models.get(task.role)
        if allowed is not None and model_catalog.resolve_model(task.model) not in {
            model_catalog.resolve_model(item) for item in allowed
        }:
            reject(
                task.task_id,
                "MODEL_NOT_ALLOWED",
                f"model {task.model!r} not allowed for role {task.role!r}",
            )
            continue
        if not _model_known(model_id) and not policy.allow_unknown_models:
            reject(
                task.task_id,
                "MODEL_UNAVAILABLE",
                f"model {task.model!r} is not in the active catalog",
            )
            continue
        unknown_keys = sorted(set(task.authority) - set(AUTHORITY_KEYS))
        non_bool_keys = sorted(
            key for key, value in task.authority.items() if not isinstance(value, bool)
        )
        if unknown_keys or non_bool_keys:
            reject(
                task.task_id,
                "UNAUTHORIZED_ESCALATION",
                "invalid authority keys or values: " + ", ".join([*unknown_keys, *non_bool_keys]),
            )
            continue
        requested = {key: bool(task.authority.get(key, False)) for key in AUTHORITY_KEYS}
        escalated = [key for key in AUTHORITY_KEYS if requested[key] and not parent[key]]
        if escalated:
            reject(
                task.task_id,
                "UNAUTHORIZED_ESCALATION",
                "requested authority exceeds parent authority: " + ", ".join(escalated),
            )
            continue
        conflicting_files = sorted(set(task.files) & set(claimed_files))
        if conflicting_files:
            reject(
                task.task_id,
                "NON_INDEPENDENT_TASKS",
                f"task shares files with {claimed_files[conflicting_files[0]]!r}: "
                + ", ".join(conflicting_files),
            )
            continue
        if task.budget_tokens > remaining_budget:
            reject(
                task.task_id,
                "CHILD_BUDGET_EXHAUSTED",
                f"parent remaining budget {remaining_budget} < child {task.budget_tokens}",
            )
            continue
        risky = any(requested[key] for key in RISKY_AUTHORITIES)
        if risky and not host_enforcement_available:
            reject(
                task.task_id,
                "ADVISORY_ONLY_RISKY_DENIED",
                "host enforcement unavailable; risky delegation denied",
            )
            continue
        advisory = not host_enforcement_available
        if advisory:
            diagnostics.append(
                DelegationDiagnostic(
                    "ADVISORY_ONLY",
                    "host enforcement unavailable; read-only delegation is advisory",
                    task.task_id,
                )
            )
        for path in task.files:
            claimed_files[path] = task.task_id
        remaining_budget -= task.budget_tokens
        accepted.append(
            AcceptedDelegation(
                task=task,
                model_id=model_id,
                child_depth=depth + 1,
                advisory=advisory,
                enforcement="host" if host_enforcement_available else "advisory",
            )
        )
    diagnostics.sort(key=lambda item: (item.code, item.task_id, item.message))
    return DelegationPlan(
        tuple(accepted),
        tuple(rejected),
        tuple(diagnostics),
    )


@dataclass(frozen=True)
class DelegationState:
    plan: DelegationPlan
    outcomes: Mapping[str, dict[str, Any]] = field(default_factory=dict)
    cancelled: bool = False


def complete_delegation(
    state: DelegationState,
    task_id: str,
    *,
    succeeded: bool = True,
    cost_tokens: int = 0,
    summary: str = "",
) -> tuple[DelegationState, list[DelegationDiagnostic]]:
    """Record a child completion; rejects duplicates, cancellation and overruns."""
    if state.cancelled:
        return state, [DelegationDiagnostic("CANCELLED", "delegation cancelled", task_id)]
    if cost_tokens < 0:
        raise ValueError("cost_tokens must be non-negative")
    accepted = {item.task.task_id: item for item in state.plan.accepted}
    if task_id not in accepted:
        return state, [
            DelegationDiagnostic("UNKNOWN_TASK", f"task {task_id!r} is not delegated", task_id)
        ]
    if task_id in state.outcomes:
        return state, [
            DelegationDiagnostic(
                "DUPLICATE_COMPLETION", f"task {task_id!r} already completed", task_id
            )
        ]
    item = accepted[task_id]
    if cost_tokens > item.task.budget_tokens:
        outcome = {
            "status": "failed",
            "reason": "CHILD_BUDGET_EXHAUSTED",
            "summary": summary[:500],
            "cost_tokens": cost_tokens,
        }
        outcomes = dict(state.outcomes)
        outcomes[task_id] = outcome
        return replace(state, outcomes=outcomes), [
            DelegationDiagnostic(
                "CHILD_BUDGET_EXHAUSTED",
                f"child cost {cost_tokens} exceeds budget {item.task.budget_tokens}",
                task_id,
            )
        ]
    outcome = {
        "status": "succeeded" if succeeded else "failed",
        "summary": summary[:500],
        "cost_tokens": cost_tokens,
        "advisory": item.advisory,
    }
    outcomes = dict(state.outcomes)
    outcomes[task_id] = outcome
    diagnostics = (
        [
            DelegationDiagnostic(
                "ADVISORY_RESULT",
                "result recorded from advisory (unenforced) delegation",
                task_id,
            )
        ]
        if item.advisory
        else []
    )
    return replace(state, outcomes=outcomes), diagnostics


def cancel_delegation(state: DelegationState) -> DelegationState:
    return replace(state, cancelled=True)
