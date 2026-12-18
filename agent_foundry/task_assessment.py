"""Cheap deterministic task assessment with opt-in budgeted escalation (S3-04).

Result confidence is explicitly heuristic (label/basis), not a calibrated
probability. Decisions never include the raw prompt; only a SHA-256 digest and
derived signals are returned. Model-assisted escalation is off by default and
requires both an explicit enable flag and a positive token budget.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from typing import Any

ASSESSMENT_SCHEMA_VERSION = 1
INTENTS = ("question", "implementation", "review", "ops", "research", "general")
COMPLEXITIES = ("simple", "moderate", "complex")
LEVELS = ("low", "medium", "high")
STRATEGIES = ("direct", "skill", "plan_execute", "clarify")
SUPPORTED_CONTROLS = frozenset({"model", "effort", "budget_tokens"})
EFFORT_VALUES = frozenset({"low", "medium", "high"})

QUESTION_RE = re.compile(
    r"^(?:what|why|how|when|where|who|which|is|are|does|do|can|could|should)\b|\?\s*$",
    re.IGNORECASE,
)
IMPLEMENT_RE = re.compile(
    r"\b(implement|build|add|create|fix|refactor|rewrite|update|write|patch|develop)\b",
    re.IGNORECASE,
)
REVIEW_RE = re.compile(
    r"\b(review|audit|verify|check|inspect|validate|assess|critique)\b", re.IGNORECASE
)
OPS_RE = re.compile(
    r"\b(deploy|release|migrate|migration|install|configure|provision|rollback|publish|upgrade)\b",
    re.IGNORECASE,
)
RESEARCH_RE = re.compile(
    r"\b(research|compare|evaluate|investigate|explore|survey|benchmark|analy[sz]e)\b",
    re.IGNORECASE,
)
HIGH_RISK_RE = re.compile(
    r"\b(delete|drop|destroy|force|revoke|rotate|secret|credential|password|token|"
    r"production|prod|auth|authentication|authorization|payment|firewall|rm\s+-rf|"
    r"truncate|wipe|irreversible)\b",
    re.IGNORECASE,
)
MEDIUM_RISK_RE = re.compile(
    r"\b(database|schema|config|infrastructure|network|permission|dependency|"
    r"dependencies|release|deploy|migration|apis?|services?)\b",
    re.IGNORECASE,
)
MULTI_STEP_RE = re.compile(
    r"\b(and|then|also|after|before|first|second|finally|multiple|across|steps?)\b",
    re.IGNORECASE,
)
VAGUE_RE = re.compile(
    r"\b(maybe|perhaps|somehow|something|things?|stuff|somewhere|unclear|"
    r"as needed|best|improve|better|nice|properly)\b",
    re.IGNORECASE,
)
DEFAULT_CALIBRATION = "evals/assessment/calibration.json"


def _matches(pattern: re.Pattern[str], text: str) -> list[str]:
    found: list[str] = []
    for match in pattern.finditer(text):
        token = match.group(0).strip().lower()
        if token and token not in found:
            found.append(token)
    return found


def _classify_intent(text: str, words: int) -> tuple[str, list[str]]:
    scores = {
        "implementation": len(_matches(IMPLEMENT_RE, text)),
        "review": len(_matches(REVIEW_RE, text)),
        "ops": len(_matches(OPS_RE, text)),
        "research": len(_matches(RESEARCH_RE, text)),
    }
    if QUESTION_RE.search(text.strip()) and not any(scores.values()):
        return "question", ["question-form"]
    best = max(scores.values())
    if best == 0:
        return "general", ["no-intent-keywords"]
    winners = [name for name, value in scores.items() if value == best]
    order = ["ops", "review", "research", "implementation"]
    intent = sorted(winners, key=lambda name: (order.index(name), name))[0]
    return intent, [f"intent:{intent}", f"intent-keyword-count:{best}"]


def _classify_complexity(text: str, words: int, intent: str) -> tuple[str, list[str]]:
    signals: list[str] = []
    multi = _matches(MULTI_STEP_RE, text)
    sentences = [part for part in re.split(r"[.!?]+", text) if part.strip()]
    if multi:
        signals.append("multi-step-connectors")
    if len(sentences) > 1:
        signals.append("multiple-sentences")
    if words >= 80:
        signals.append("long-prompt")
    if intent in {"implementation", "ops"} and (multi or len(sentences) > 1 or words >= 35):
        complexity = "complex"
    elif words >= 35 or multi or len(sentences) > 1:
        complexity = "moderate"
    elif words <= 12 and not multi:
        complexity = "simple"
    else:
        complexity = "moderate"
    signals.append(f"complexity:{complexity}")
    return complexity, signals


def _classify_uncertainty(
    text: str, words: int, intent: str, complexity: str
) -> tuple[str, list[str]]:
    signals: list[str] = []
    vague = _matches(VAGUE_RE, text)
    if vague:
        signals.append("vague-terms")
    if words < 3:
        signals.append("underspecified-short")
    if intent in {"implementation"} and len(_matches(IMPLEMENT_RE, text)) >= 2:
        signals.append("multiple-action-verbs")
    if complexity == "complex" and not re.search(
        r"\b(acceptance|spec|criteria|tests?|constraints?)\b", text, re.I
    ):
        signals.append("complex-without-acceptance-criteria")
    if "underspecified-short" in signals or "complex-without-acceptance-criteria" in signals:
        uncertainty = "high"
    elif vague or complexity == "complex":
        uncertainty = "medium"
    else:
        uncertainty = "low"
    signals.append(f"uncertainty:{uncertainty}")
    return uncertainty, signals


def _classify_risk(text: str) -> tuple[str, list[str]]:
    high = _matches(HIGH_RISK_RE, text)
    medium = _matches(MEDIUM_RISK_RE, text)
    if high:
        return "high", ["risk:high", f"high-risk-terms:{len(high)}"]
    if medium:
        return "medium", ["risk:medium", f"medium-risk-terms:{len(medium)}"]
    return "low", ["risk:low"]


def _needs_clarification(
    words: int, complexity: str, uncertainty: str, risk: str, prompt: str
) -> bool:
    if words < 3:
        return True
    if complexity == "complex" and uncertainty == "high":
        return True
    if risk == "high" and _matches(VAGUE_RE, prompt) and complexity != "simple":
        return True
    return len(_matches(VAGUE_RE, prompt)) >= 2


def _validate_controls(
    controls: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], list[str]]:
    accepted: dict[str, Any] = {}
    warnings: list[str] = []
    if controls is None:
        return accepted, warnings
    if not isinstance(controls, Mapping):
        return accepted, ["reasoning_controls must be a mapping; ignored"]
    for key, value in controls.items():
        if key not in SUPPORTED_CONTROLS:
            warnings.append(f"unsupported reasoning control {key!r} ignored")
            continue
        if key == "effort" and value not in EFFORT_VALUES:
            warnings.append(f"unsupported effort value {value!r} ignored")
            continue
        if key == "budget_tokens" and (
            isinstance(value, bool) or not isinstance(value, int) or value < 0
        ):
            warnings.append(f"invalid budget_tokens {value!r} ignored")
            continue
        accepted[str(key)] = value
    return accepted, warnings


ModelEscalator = Callable[[str, int], Mapping[str, Any] | None]


def assess_task(
    prompt: str,
    *,
    enabled: bool = True,
    reasoning_controls: Mapping[str, Any] | None = None,
    allow_model_escalation: bool = False,
    model_budget_tokens: int = 0,
    model_escalation: ModelEscalator | None = None,
) -> dict[str, Any]:
    """Return a deterministic policy assessment with no raw prompt content."""
    if not isinstance(prompt, str):
        prompt = str(prompt or "")
    prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    if not enabled:
        return {
            "schema_version": ASSESSMENT_SCHEMA_VERSION,
            "enabled": False,
            "prompt_sha256": prompt_hash,
            "strategy": "direct",
            "confidence": {"label": "heuristic-low", "basis": "assessment-disabled"},
            "diagnostics": ["ASSESSMENT_DISABLED"],
            "model_escalated": False,
            "escalation_budget_tokens": 0,
            "escalation_tokens_used": 0,
        }
    text = prompt.strip()
    words = len(re.findall(r"[A-Za-z0-9][A-Za-z0-9-]*", text))
    signals: list[str] = []
    diagnostics: list[str] = []
    accepted_controls, control_warnings = _validate_controls(reasoning_controls)
    diagnostics.extend(control_warnings)
    intent, intent_signals = _classify_intent(text, words)
    complexity, complexity_signals = _classify_complexity(text, words, intent)
    uncertainty, uncertainty_signals = _classify_uncertainty(text, words, intent, complexity)
    risk, risk_signals = _classify_risk(text)
    signals.extend(intent_signals + complexity_signals + uncertainty_signals + risk_signals)
    model_escalated = False
    escalation_tokens = 0
    override_strategy: str | None = None
    if allow_model_escalation:
        budget = accepted_controls.get("budget_tokens", model_budget_tokens)
        if not isinstance(budget, int) or budget <= 0:
            diagnostics.append("ESCALATION_SKIPPED_NO_BUDGET")
        elif model_escalation is None:
            diagnostics.append("ESCALATION_SKIPPED_NO_CALLBACK")
        else:
            try:
                override = model_escalation(text, int(budget))
            except Exception as exc:
                diagnostics.append(f"ESCALATION_FAILED:{type(exc).__name__}")
                override = None
            if not isinstance(override, Mapping):
                if override is not None:
                    diagnostics.append("ESCALATION_EMPTY_OR_INVALID")
            else:
                recognized = False
                candidate_intent = intent
                candidate_complexity = complexity
                candidate_uncertainty = uncertainty
                candidate_risk = risk
                candidate_strategy: str | None = None
                if override.get("intent") in INTENTS:
                    candidate_intent = str(override["intent"])
                    recognized = True
                if override.get("complexity") in COMPLEXITIES:
                    candidate_complexity = str(override["complexity"])
                    recognized = True
                if override.get("uncertainty") in LEVELS:
                    candidate_uncertainty = str(override["uncertainty"])
                    recognized = True
                if override.get("risk") in LEVELS:
                    candidate_risk = str(override["risk"])
                    recognized = True
                if override.get("strategy") in STRATEGIES:
                    candidate_strategy = str(override["strategy"])
                    recognized = True
                raw_used = override.get("tokens_used", budget)
                valid_usage = (
                    not isinstance(raw_used, bool)
                    and isinstance(raw_used, int)
                    and 0 <= raw_used <= int(budget)
                )
                if not valid_usage:
                    diagnostics.append("ESCALATION_BUDGET_EXCEEDED")
                elif not recognized:
                    diagnostics.append("ESCALATION_EMPTY_OR_INVALID")
                else:
                    intent = candidate_intent
                    complexity = candidate_complexity
                    uncertainty = candidate_uncertainty
                    risk = candidate_risk
                    override_strategy = candidate_strategy
                    model_escalated = True
                    escalation_tokens = int(raw_used)
                    signals.append("model-escalation")
    if override_strategy is not None:
        clarify = override_strategy == "clarify"
        strategy = override_strategy
    else:
        clarify = _needs_clarification(words, complexity, uncertainty, risk, text)
        if clarify:
            strategy = "clarify"
        elif risk == "high" or complexity == "complex":
            strategy = "plan_execute"
        elif complexity == "simple" and risk == "low":
            strategy = "direct"
        else:
            strategy = "skill"
    if clarify and "clarify-requested" not in signals:
        signals.append("clarify-requested")
        diagnostics.append("CLARIFICATION_RECOMMENDED")
    confidence_label = (
        "heuristic-high"
        if intent != "general" and complexity != "complex" and not clarify
        else "heuristic-low"
        if intent == "general" or clarify
        else "heuristic-medium"
    )
    result: dict[str, Any] = {
        "schema_version": ASSESSMENT_SCHEMA_VERSION,
        "enabled": True,
        "prompt_sha256": prompt_hash,
        "prompt_chars": len(prompt),
        "intent": intent,
        "complexity": complexity,
        "uncertainty": uncertainty,
        "risk": risk,
        "strategy": strategy,
        "needs_clarification": clarify,
        "confidence": {
            "label": confidence_label,
            "basis": "deterministic-signal-count; not a probability",
        },
        "signals": sorted(set(signals)),
        "reasoning_controls": accepted_controls,
        "diagnostics": sorted(set(diagnostics)),
        "model_escalated": model_escalated,
        "escalation_budget_tokens": escalation_tokens,
        "escalation_tokens_used": escalation_tokens,
    }
    return result


def evaluate_calibration(cases: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Score deterministic assessment labels on a calibration fixture."""
    fields = ("intent", "complexity", "uncertainty", "risk", "strategy")
    totals: dict[str, Any] = {"cases": len(cases), **{f"{field}_correct": 0 for field in fields}}
    per_case: list[dict[str, Any]] = []
    for case in cases:
        result = assess_task(str(case.get("prompt", "")))
        expected = case.get("expected") or {}
        checks: dict[str, bool | None] = {}
        for field in fields:
            if field in expected:
                matched = result[field] == expected.get(field)
                checks[field] = matched
                totals[f"{field}_correct"] += int(matched)
            else:
                checks[field] = None
        checks["intent"] = (
            result["intent"] == expected.get("intent") if "intent" in expected else None
        )
        per_case.append(
            {
                "id": str(case.get("id")),
                "prompt_sha256": result["prompt_sha256"],
                "actual": {
                    "intent": result["intent"],
                    "complexity": result["complexity"],
                    "uncertainty": result["uncertainty"],
                    "risk": result["risk"],
                    "strategy": result["strategy"],
                },
                "expected": expected,
                "checks": checks,
            }
        )
    count = totals["cases"] or 1
    for field in fields:
        labeled = sum(1 for case in cases if field in (case.get("expected") or {}))
        denominator = labeled or count
        totals[f"{field}_accuracy"] = round(totals[f"{field}_correct"] / denominator, 4)
    return {"totals": totals, "cases": per_case}
