"""Plain-text UX helpers: actionable errors, routing explanation, dry-run (S9-02)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from . import governance, strategy, task_assessment, work_map

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _plain(text: str) -> str:
    cleaned = _ANSI_RE.sub("", str(text))
    cleaned = cleaned.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    cleaned = _CONTROL_RE.sub("?", cleaned)
    return governance.redact_text(cleaned)


def format_error(
    code: str,
    message: str,
    *,
    hint: str = "",
    docs_path: str = "",
    retryable: bool = False,
) -> str:
    """Deterministic accessible error text (no ANSI/color dependency, secrets redacted)."""
    if not code:
        raise ValueError("error code is required")
    lines = [f"Error [{_plain(code)}]: {_plain(message)}"]
    if hint:
        lines.append(f"Hint: {_plain(hint)}")
    if docs_path:
        lines.append(f"Docs: {_plain(docs_path)}")
    lines.append(f"Retryable: {'yes' if retryable else 'no'}")
    return "\n".join(lines)


def explain_routing(
    decision: Mapping[str, Any],
    *,
    requested_skill: str | None = None,
    body_observed: bool | None = None,
    confidence_value: float | None = None,
    confidence_calibrated: bool = False,
) -> dict[str, Any]:
    """Explain a strategy/routing decision with honest unavailable-signal handling."""
    selected = _plain(str(decision.get("strategy") or "unknown"))
    reasons = sorted({_plain(str(item)) for item in decision.get("reason_codes", [])})
    diagnostics = sorted({_plain(str(item)) for item in decision.get("diagnostics", [])})
    interpretation: dict[str, Any] | None = None
    if requested_skill is not None:
        raw_interpretation = work_map.interpret_selection(
            _plain(requested_skill)[:80],
            body_observed=body_observed,
            confidence_value=confidence_value,
            confidence_calibrated=confidence_calibrated,
        )
        interpretation = {
            "selected_skill": _plain(raw_interpretation.selected_skill),
            "status": raw_interpretation.status,
            "description_trap_proven": raw_interpretation.description_trap_proven,
            "confidence_label": _plain(raw_interpretation.confidence_label),
            "note": _plain(raw_interpretation.note),
        }
    planning_source = _plain(str(decision.get("planning_source", "unspecified")))
    lines = [
        f"Strategy: {selected}",
        f"Extra call budget: {int(decision.get('extra_call_budget', 0))}",
        "Reasons: " + (", ".join(reasons) or "none"),
        "Diagnostics: " + (", ".join(diagnostics) or "none"),
    ]
    if interpretation is not None:
        lines.append("Selection: " + interpretation["status"] + " (" + interpretation["note"] + ")")
        lines.append("Confidence: " + str(interpretation["confidence_label"]))
    return {
        "strategy": selected,
        "reasons": reasons,
        "diagnostics": diagnostics,
        "fallback_used": bool(decision.get("fallback_used", False)),
        "planning_source": planning_source,
        "selection": interpretation,
        "text": "\n".join(lines),
    }


def dry_run_plan(
    prompt: str,
    *,
    budget_tokens: int = 0,
    allowed_effects: Sequence[str] = ("read",),
    capabilities: Mapping[str, Any] | None = None,
    allow_managed: bool = False,
) -> dict[str, Any]:
    """Offline dry-run explanation; never executes skills/tools or mutates state."""
    assessment = task_assessment.assess_task(prompt)
    decision = strategy.select_strategy(
        prompt,
        assessment=assessment,
        capabilities=capabilities,
        budget_tokens=budget_tokens,
        allow_managed=allow_managed,
    )
    explanation = explain_routing(decision)
    return {
        "dry_run": True,
        "executed": False,
        "prompt_sha256": assessment.get("prompt_sha256"),
        "intent": assessment.get("intent"),
        "risk": assessment.get("risk"),
        "complexity": assessment.get("complexity"),
        "needs_clarification": assessment.get("needs_clarification"),
        "permissions": sorted({_plain(item) for item in allowed_effects}),
        "assessment_confidence": assessment.get("confidence"),
        "routing": explanation,
        "notes": [
            "Dry-run only: no skill, tool, agent, provider or filesystem mutation occurred.",
            "Host instructions remain advisory unless enforced by governance scope.",
        ],
    }


def offline_mode_guidance() -> dict[str, Any]:
    return {
        "offline_capable": True,
        "network_required": False,
        "model_calls_required": False,
        "summary": (
            "Agent Foundry gates, routing evaluation, memory, governance, audit and "
            "release validation run locally without network or model calls. Live "
            "provider and publishing lanes remain explicit opt-ins."
        ),
        "rollback_controls": [
            "AGENT_FOUNDRY_NO_BOOTSTRAP=1 disables bootstrap injection",
            "RELEASE_ENABLED defaults false and must remain false until authorized",
            "User config and rules are user-owned and not overwritten by adapters",
        ],
        "accessibility": "Errors/explanations are plain text without ANSI color dependence.",
    }
