"""Deterministic orchestration strategy selection (S4-01).

Selects the simplest suitable strategy for a task from its assessment, host
capability availability, budget and depth. No provider call or host mutation is
performed here; simple/low-risk tasks never request extra calls.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from . import capabilities as CAP
from .task_assessment import assess_task

STRATEGIES = (
    "direct",
    "skill",
    "plan_execute",
    "parallel_independent",
    "review",
    "managed",
)
DEFAULT_MAX_DEPTH = 2
PARALLEL_HINT_RE = (
    "independently",
    "in parallel",
    "parallel tasks",
    "multiple independent",
    "separate branches",
    "worktrees",
)


def _is_cancelled(cancelled: bool | Callable[[], bool] | Any) -> bool:
    if isinstance(cancelled, bool):
        return cancelled
    if callable(cancelled):
        try:
            return bool(cancelled())
        except Exception:
            return True
    is_set = getattr(cancelled, "is_set", None)
    if callable(is_set):
        try:
            return bool(is_set())
        except Exception:
            return True
    return bool(cancelled)


def _capability_available(
    capabilities: Mapping[str, Any] | CAP.CapabilityDescriptor | None, name: str
) -> bool:
    if capabilities is None:
        return False
    if isinstance(capabilities, CAP.CapabilityDescriptor):
        return capabilities.is_available(name)
    descriptor = capabilities.get("descriptor") if "descriptor" in capabilities else capabilities
    if not isinstance(descriptor, Mapping):
        return False
    raw = descriptor.get("capabilities") if "capabilities" in descriptor else descriptor
    if not isinstance(raw, Mapping):
        return False
    state = raw.get(name, "unknown")
    return state in CAP.SUPPORTED_STATES


def _budget_calls(budget_tokens: int) -> int:
    if budget_tokens <= 0:
        return 0
    return max(1, min(8, budget_tokens // 1000))


def select_strategy(
    prompt: str,
    *,
    assessment: Mapping[str, Any] | None = None,
    capabilities: Mapping[str, Any] | CAP.CapabilityDescriptor | None = None,
    budget_tokens: int = 0,
    depth: int = 0,
    max_depth: int = DEFAULT_MAX_DEPTH,
    allow_managed: bool = False,
    native_planning: bool | None = None,
    cancelled: bool | Callable[[], bool] | Any = False,
    fanout_requested: int = 1,
) -> dict[str, Any]:
    """Return a deterministic strategy decision with reasoning and bounds."""
    if budget_tokens < 0:
        raise ValueError("budget_tokens must be non-negative")
    if depth < 0 or max_depth < 0:
        raise ValueError("depth and max_depth must be non-negative")
    base = assessment if isinstance(assessment, Mapping) else assess_task(prompt)
    diagnostics: list[str] = []
    planning_source = (
        "native"
        if native_planning is True
        else "foundry"
        if native_planning is False
        else "unspecified"
    )
    if _is_cancelled(cancelled):
        return {
            "strategy": "direct",
            "cancelled": True,
            "extra_call_budget": 0,
            "reason_codes": ["cancelled"],
            "fallback_used": False,
            "diagnostics": ["CANCELLED"],
            "bounded": True,
            "planning_source": planning_source,
        }
    raw_strategy = str(base.get("strategy") or "skill")
    risk = str(base.get("risk") or "low")
    complexity = str(base.get("complexity") or "moderate")
    needs_clarification = bool(base.get("needs_clarification"))
    lowered = (prompt or "").lower()
    parallel_requested = fanout_requested > 1 or any(hint in lowered for hint in PARALLEL_HINT_RE)
    fallback_used = False
    reason_codes: list[str] = []
    strategy = raw_strategy
    if raw_strategy not in {*STRATEGIES, "clarify"}:
        fallback_used = True
        diagnostics.append(f"UNKNOWN_ASSESSMENT_STRATEGY:{raw_strategy[:40]}")
        strategy = "skill"
    if strategy == "managed" and not allow_managed:
        fallback_used = True
        diagnostics.append("MANAGED_NOT_ALLOWED")
        strategy = "plan_execute" if risk == "high" or complexity == "complex" else "skill"
    if strategy == "direct" and not (risk == "low" and complexity == "simple"):
        fallback_used = True
        diagnostics.append("DIRECT_UNSAFE_ASSESSMENT")
        strategy = "plan_execute" if risk == "high" or complexity == "complex" else "skill"

    if strategy == "direct" and risk == "low" and complexity == "simple":
        return {
            "strategy": "direct",
            "cancelled": False,
            "extra_call_budget": 0,
            "reason_codes": ["simple-low-risk-bypass"],
            "fallback_used": False,
            "diagnostics": [],
            "bounded": True,
            "planning_source": planning_source,
        }
    if needs_clarification or strategy == "clarify":
        reason_codes.append("clarify-before-execution")
        return {
            "strategy": "direct",
            "cancelled": False,
            "extra_call_budget": 0,
            "reason_codes": reason_codes,
            "fallback_used": False,
            "diagnostics": ["CLARIFICATION_REQUIRED"],
            "bounded": True,
            "planning_source": planning_source,
        }

    capability_names = {
        "parallel_independent": "agents",
        "review": "agents",
        "managed": "agents",
    }
    desired = strategy
    if allow_managed and complexity == "complex" and risk == "high":
        desired = "managed"
    elif parallel_requested and risk != "high":
        desired = "parallel_independent"
    elif strategy == "skill" and complexity in {"moderate", "complex"} and risk != "low":
        desired = "review" if base.get("intent") == "review" else "plan_execute"

    required_capability = capability_names.get(desired)
    if required_capability and not _capability_available(capabilities, required_capability):
        fallback_used = True
        diagnostics.append(f"HOST_CAPABILITY_FALLBACK:{required_capability}")
        desired = "plan_execute" if risk == "high" or complexity == "complex" else "skill"
        reason_codes.append("capability-fallback")

    if depth >= max_depth and desired in {"parallel_independent", "managed", "review"}:
        fallback_used = True
        diagnostics.append("DEPTH_BOUND_FALLBACK")
        desired = "plan_execute"
    if native_planning is False and desired in {"plan_execute", "managed"}:
        reason_codes.append("native-planning-unavailable")

    max_calls = _budget_calls(budget_tokens)
    if desired == "direct":
        extra_calls = 0
    elif desired == "skill":
        extra_calls = 0
        desired = "skill"
    elif desired == "plan_execute":
        if native_planning is True:
            extra_calls = 0
            reason_codes.append("native-planning-preferred")
        else:
            extra_calls = min(max_calls, 1)
            if max_calls == 0:
                reason_codes.append("zero-extra-call-budget")
    elif desired == "review":
        extra_calls = min(max_calls, 2)
        if max_calls == 0:
            reason_codes.append("zero-extra-call-budget")
    elif desired == "parallel_independent":
        extra_calls = min(max_calls, max(1, min(fanout_requested, 4)))
        if max_calls == 0:
            reason_codes.append("zero-extra-call-budget")
    else:  # managed
        extra_calls = min(max_calls, 4)
        if max_calls == 0:
            reason_codes.append("zero-extra-call-budget")
    if not reason_codes:
        reason_codes.append(f"assessment:{desired}")
    if risk == "high":
        reason_codes.append("high-risk")
    if complexity == "complex":
        reason_codes.append("complex-task")
    return {
        "strategy": desired,
        "cancelled": False,
        "extra_call_budget": extra_calls if desired != "skill" else 0,
        "reason_codes": sorted(set(reason_codes)),
        "fallback_used": fallback_used,
        "diagnostics": sorted(set(diagnostics)),
        "bounded": True,
        "native_planning": native_planning,
        "planning_source": planning_source,
    }


def describe_decision(decision: Mapping[str, Any]) -> str:
    """Format a compact human explanation for CLI/UI use."""
    strategy = decision.get("strategy", "direct")
    calls = decision.get("extra_call_budget", 0)
    reasons = ", ".join(decision.get("reason_codes") or [])
    return f"strategy={strategy} extra_call_budget={calls} reasons=[{reasons}]"
