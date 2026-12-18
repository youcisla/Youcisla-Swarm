"""Bounded, auditable confidence updates for learned memory (S7-02)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from . import governance

PRIOR_CONFIDENCE = 0.5
MIN_CONFIDENCE = 0.05
MAX_CONFIDENCE = 0.95
EVENT_KINDS = ("verified_success", "verified_failure", "user_correction")
SUCCESS_STEP = 0.12
FAILURE_STEP = 0.20
CORRECTION_STEP = 0.35


@dataclass(frozen=True)
class ConfidenceEvent:
    event_id: str
    kind: str
    trusted: bool = False
    verified: bool = False
    reliability: float = 1.0
    note: str = ""

    def __post_init__(self) -> None:
        if not self.event_id:
            raise ValueError("event_id is required")
        if not 0.0 <= self.reliability <= 1.0:
            raise ValueError("reliability must be between 0 and 1")


@dataclass(frozen=True)
class ConfidenceResult:
    confidence: float
    label: str
    heuristic: bool = True
    never_authorizes: bool = True
    invalidated: bool = False
    history: tuple[dict[str, Any], ...] = ()
    applied_event_ids: tuple[str, ...] = ()
    ignored_event_ids: tuple[str, ...] = ()
    applied: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "confidence": self.confidence,
            "label": self.label,
            "heuristic": self.heuristic,
            "never_authorizes": self.never_authorizes,
            "invalidated": self.invalidated,
            "history": list(self.history),
            "applied_event_ids": list(self.applied_event_ids),
            "ignored_event_ids": list(self.ignored_event_ids),
            "applied": self.applied,
        }


def confidence_label(confidence: float, *, heuristic: bool = True) -> str:
    if not heuristic:
        raise ValueError("calibrated confidence requires held-out calibration evidence")
    if confidence < 0.35:
        band = "low"
    elif confidence < 0.7:
        band = "medium"
    else:
        band = "high"
    return f"{band} ({'heuristic' if heuristic else 'calibrated'})"


def _clamp(value: float) -> float:
    return round(max(MIN_CONFIDENCE, min(MAX_CONFIDENCE, value)), 4)


def clamp_confidence(value: float) -> float:
    if not 0.0 <= value <= 1.0:
        raise ValueError("confidence must be between 0 and 1")
    return _clamp(value)


def evolve_confidence(
    current: float,
    events: Sequence[ConfidenceEvent],
    *,
    already_applied: Iterable[str] = (),
    heuristic: bool = True,
) -> ConfidenceResult:
    """Apply bounded evidence events once; frequency and untrusted data never raise it."""
    if not 0.0 <= current <= 1.0:
        raise ValueError("current confidence must be between 0 and 1")
    if not heuristic:
        raise ValueError("calibrated confidence requires held-out calibration evidence")
    seen = set(already_applied)
    applied_ids: list[str] = []
    ignored_ids: list[str] = []
    history: list[dict[str, Any]] = []
    confidence = clamp_confidence(current)
    invalidated = False
    for event in events:
        if event.event_id in seen:
            ignored_ids.append(event.event_id)
            continue
        seen.add(event.event_id)
        if not event.trusted:
            ignored_ids.append(event.event_id)
            continue
        if event.kind not in EVENT_KINDS:
            ignored_ids.append(event.event_id)
            continue
        if event.kind in {"verified_success", "verified_failure"} and not event.verified:
            ignored_ids.append(event.event_id)
            continue
        before = confidence
        if event.kind == "verified_success":
            after = _clamp(confidence + SUCCESS_STEP * event.reliability)
            reason = "verified success evidence"
            applied_kind = event.kind
        elif event.kind == "verified_failure":
            after = _clamp(confidence - FAILURE_STEP * event.reliability)
            reason = "verified failure evidence"
            applied_kind = event.kind
        else:
            after = _clamp(confidence - CORRECTION_STEP * event.reliability)
            reason = "explicit user correction invalidates stale behavior"
            applied_kind = event.kind
            invalidated = True
        confidence = after
        applied_ids.append(event.event_id)
        history.append(
            {
                "event_id": event.event_id,
                "kind": applied_kind,
                "before": before,
                "after": after,
                "reason": reason,
                "reliability": event.reliability,
                "note": governance.redact_text(event.note)[:200],
            }
        )
    return ConfidenceResult(
        confidence=confidence,
        label=confidence_label(confidence, heuristic=heuristic),
        heuristic=heuristic,
        invalidated=invalidated,
        history=tuple(history),
        applied_event_ids=tuple(applied_ids),
        ignored_event_ids=tuple(ignored_ids),
        applied=bool(applied_ids),
    )


def new_confidence(events: Sequence[ConfidenceEvent] = ()) -> ConfidenceResult:
    return evolve_confidence(PRIOR_CONFIDENCE, events)
