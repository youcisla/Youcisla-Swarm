"""Local bounded event work map, replay and safe rendering (S9-01)."""

from __future__ import annotations

import html
import json
import math
import queue
import re
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from . import confidence as CONF
from . import governance

EVENT_TYPES = (
    "router",
    "skill",
    "tool",
    "agent",
    "context",
    "memory",
    "verification",
    "error",
    "concurrency",
    "signal",
)
ALLOWED_PAYLOAD_KEYS = frozenset(
    {
        "skill_id",
        "skill_ids",
        "tool",
        "model",
        "router_decision",
        "reason_codes",
        "tokens",
        "duration_ms",
        "status",
        "error_type",
        "body_observed",
        "context_source",
        "memory_id",
        "verification_status",
        "concurrency",
        "confidence",
        "confidence_calibrated",
        "adapter",
        "step",
        "queue_depth",
        "signal",
        "available",
        "message",
    }
)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


@dataclass(frozen=True)
class WorkEvent:
    sequence: int
    timestamp: float
    event_type: str
    actor: str
    adapter: str
    payload: Mapping[str, Any]
    dropped_unknown_fields: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "sequence": self.sequence,
            "timestamp": self.timestamp,
            "event_type": self.event_type,
            "actor": self.actor,
            "adapter": self.adapter,
            "payload": _thaw(self.payload),
            "dropped_unknown_fields": list(self.dropped_unknown_fields),
        }


@dataclass(frozen=True)
class SignalInterpretation:
    selected_skill: str
    status: str
    description_trap_proven: bool
    confidence_label: str
    note: str


@dataclass(frozen=True)
class ReplayDivergence:
    index: int
    field: str
    expected: Any
    actual: Any


def _sanitize_text(value: Any, max_chars: int = 400) -> str:
    cleaned = _ANSI_RE.sub("", str(value))
    cleaned = _CONTROL_RE.sub("?", cleaned)
    return governance.redact_text(cleaned)[:max_chars]


def _freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({str(key): _freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    return value


def _thaw(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _thaw(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_thaw(item) for item in value]
    return value


def _redact_and_limit(value: Any, max_chars: int = 400) -> Any:
    if isinstance(value, str):
        return _sanitize_text(value, max_chars)
    if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
        return value
    if isinstance(value, (list, tuple)):
        return [_redact_and_limit(item, max_chars) for item in list(value)[:50]]
    if isinstance(value, Mapping):
        return {
            _sanitize_text(key, min(max_chars, 80)): _redact_and_limit(item, max_chars)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        }
    return _redact_and_limit(str(value), max_chars)


def sanitize_payload(
    payload: Mapping[str, Any], *, max_chars: int = 400
) -> tuple[dict[str, Any], tuple[str, ...]]:
    kept: dict[str, Any] = {}
    dropped: list[str] = []
    for key in sorted(payload):
        if key not in ALLOWED_PAYLOAD_KEYS:
            dropped.append(_sanitize_text(key, max_chars=80))
            continue
        kept[str(key)] = _redact_and_limit(payload[key], max_chars)
    return kept, tuple(dropped)


def normalize_event(
    adapter: str, raw: Mapping[str, Any], *, max_chars: int = 400
) -> tuple[str, str, dict[str, Any], tuple[str, ...]]:
    """Normalize generic/foundry/harness event shapes into allowlisted fields."""
    if adapter == "generic":
        event_type = str(raw.get("event_type") or raw.get("type") or "signal")
        actor = str(raw.get("actor") or "generic")
        candidate_payload = raw.get("payload")
        payload_raw: Mapping[str, Any] = (
            candidate_payload if isinstance(candidate_payload, Mapping) else {}
        )
    elif adapter == "foundry":
        event_type = str(raw.get("step") or raw.get("event_type") or "signal")
        actor = str(raw.get("actor") or "foundry")
        payload_raw = {
            str(key): value
            for key, value in raw.items()
            if key not in {"actor", "timestamp", "event_id"}
        }
    elif adapter == "harness":
        mapping = {
            "route": "router",
            "skill_load": "skill",
            "tool_call": "tool",
            "agent_spawn": "agent",
            "error": "error",
        }
        event_type = mapping.get(str(raw.get("kind") or raw.get("event_type")), "signal")
        actor = str(raw.get("host") or raw.get("actor") or "harness")
        candidate_fields = raw.get("fields")
        payload_raw = candidate_fields if isinstance(candidate_fields, Mapping) else {}
    else:
        raise ValueError(f"unknown work map adapter {adapter!r}")
    if event_type not in EVENT_TYPES:
        event_type = "signal"
    payload, dropped = sanitize_payload(payload_raw, max_chars=max_chars)
    return event_type, _sanitize_text(actor, 80), payload, dropped


@dataclass
class WorkMap:
    """Bounded in-memory event queue; rendering/failures never block recording."""

    max_events: int = 500
    max_age_seconds: float | None = None
    max_payload_chars: int = 400
    _events: deque[WorkEvent] = field(default_factory=deque)
    _sequence: int = 0
    _dropped: int = 0
    _renderer_failures: int = 0
    _renderer_disabled: bool = False
    _renderer_backpressure_drops: int = 0
    _render_queue: queue.Queue[tuple[WorkEvent, Callable[[WorkEvent], Any]]] | None = None
    _render_thread: threading.Thread | None = None

    def __post_init__(self) -> None:
        if self.max_events < 1:
            raise ValueError("max_events must be >= 1")
        if self.max_age_seconds is not None and self.max_age_seconds < 0:
            raise ValueError("max_age_seconds must be non-negative")
        if self.max_payload_chars < 1:
            raise ValueError("max_payload_chars must be >= 1")

    @property
    def events(self) -> tuple[WorkEvent, ...]:
        return tuple(self._events)

    @property
    def dropped(self) -> int:
        return self._dropped

    @property
    def renderer_failures(self) -> int:
        return self._renderer_failures

    @property
    def renderer_disabled(self) -> bool:
        return self._renderer_disabled

    @property
    def renderer_backpressure_drops(self) -> int:
        return self._renderer_backpressure_drops

    def _start_renderer_worker(self) -> None:
        if self._render_queue is not None:
            return
        work_queue: queue.Queue[tuple[WorkEvent, Callable[[WorkEvent], Any]]] = queue.Queue(
            maxsize=64
        )
        self._render_queue = work_queue

        def worker() -> None:
            while True:
                event, callback = work_queue.get()
                try:
                    if not self._renderer_disabled:
                        callback(event)
                except Exception:
                    self._renderer_failures += 1
                    if self._renderer_failures >= 3:
                        self._renderer_disabled = True
                finally:
                    work_queue.task_done()

        thread = threading.Thread(target=worker, daemon=True, name="work-map-renderer")
        self._render_thread = thread
        thread.start()

    def flush_renderer(self, timeout: float = 2.0) -> bool:
        if self._render_queue is None:
            return True
        deadline = time.monotonic() + timeout
        while self._render_queue.unfinished_tasks > 0 and time.monotonic() < deadline:
            time.sleep(0.005)
        return self._render_queue.unfinished_tasks == 0

    def reset_renderer(self) -> None:
        self._renderer_failures = 0
        self._renderer_disabled = False

    def _enforce_retention(self, now: float) -> None:
        events = list(self._events)
        if self.max_age_seconds is not None:
            kept = [event for event in events if now - event.timestamp <= self.max_age_seconds]
            self._dropped += len(events) - len(kept)
            events = kept
        if len(events) > self.max_events:
            keep_ids = {
                id(event)
                for event in sorted(events, key=lambda item: (item.timestamp, item.sequence))[
                    -self.max_events :
                ]
            }
            self._dropped += len(events) - len(keep_ids)
            events = [event for event in events if id(event) in keep_ids]
        self._events = deque(events)

    def record(
        self,
        event_type: str,
        payload: Mapping[str, Any],
        *,
        actor: str = "foundry",
        adapter: str = "generic",
        timestamp: float | None = None,
        renderer: Callable[[WorkEvent], Any] | None = None,
        dropped_unknown_fields: Sequence[str] = (),
    ) -> WorkEvent | None:
        if event_type not in EVENT_TYPES:
            raise ValueError(f"unknown event type {event_type!r}")
        if not isinstance(payload, Mapping):
            raise TypeError("payload must be a mapping")
        now = time.time() if timestamp is None else float(timestamp)
        clean_payload, dropped = sanitize_payload(payload, max_chars=self.max_payload_chars)
        clean_actor = _sanitize_text(actor, 80)
        self._sequence += 1
        all_dropped = tuple(
            dict.fromkeys(
                [
                    *(_sanitize_text(item, 80) for item in dropped_unknown_fields if item),
                    *dropped,
                ]
            )
        )
        event = WorkEvent(
            sequence=self._sequence,
            timestamp=now,
            event_type=event_type,
            actor=clean_actor,
            adapter=_sanitize_text(adapter, 40),
            payload=_freeze(clean_payload),
            dropped_unknown_fields=all_dropped,
        )
        self._events.append(event)
        self._enforce_retention(now)
        if renderer is not None and not self._renderer_disabled:
            self._start_renderer_worker()
            assert self._render_queue is not None
            try:
                self._render_queue.put_nowait((event, renderer))
            except queue.Full:
                self._renderer_backpressure_drops += 1
        return event

    def ingest(
        self,
        adapter: str,
        raw: Mapping[str, Any],
        *,
        timestamp: float | None = None,
        renderer: Callable[[WorkEvent], Any] | None = None,
    ) -> WorkEvent | None:
        event_type, actor, payload, dropped = normalize_event(
            adapter, raw, max_chars=self.max_payload_chars
        )
        return self.record(
            event_type,
            payload,
            actor=actor,
            adapter=adapter,
            timestamp=timestamp,
            renderer=renderer,
            dropped_unknown_fields=dropped,
        )

    def enforce_retention(self, *, now: float) -> int:
        before = len(self._events)
        self._enforce_retention(now)
        return before - len(self._events)

    def export_events(self) -> list[dict[str, Any]]:
        return [event.to_dict() for event in self._events]

    def render_terminal(self) -> str:
        lines: list[str] = []
        for event in self._events:
            payload = " ".join(
                f"{_terminal_safe(key)}={_terminal_safe(value)}"
                for key, value in sorted(event.payload.items())
            )
            lines.append(
                f"{event.sequence:04d} {event.event_type:12s} {_terminal_safe(event.actor)} "
                f"{payload}".rstrip()
            )
        return "\n".join(lines)

    def render_html(self) -> str:
        rows = []
        for event in self._events:
            payload = json.dumps(_thaw(event.payload), sort_keys=True, ensure_ascii=True)
            rows.append(
                "<tr>"
                f"<td>{event.sequence}</td>"
                f"<td>{html.escape(event.event_type)}</td>"
                f"<td>{html.escape(event.actor)}</td>"
                f"<td>{html.escape(payload)}</td>"
                "</tr>"
            )
        body = "\n".join(rows)
        return (
            '<!doctype html><html><head><meta charset="utf-8">'
            "<title>Agent Foundry work map</title></head><body>"
            "<h1>Work map (local, offline)</h1>"
            "<table><thead><tr><th>#</th><th>Type</th><th>Actor</th><th>Payload</th>"
            f"</tr></thead><tbody>{body}</tbody></table></body></html>"
        )


def _terminal_safe(value: Any) -> str:
    value = _thaw(value)
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
    text = _ANSI_RE.sub("", text)
    text = _CONTROL_RE.sub("?", text.replace("\r", "\\r").replace("\n", "\\n"))
    return text


def interpret_selection(
    selected_skill: str,
    *,
    body_observed: bool | None,
    confidence_value: float | None = None,
    confidence_calibrated: bool = False,
) -> SignalInterpretation:
    """Honest signal interpretation: selection alone never proves Description Trap."""
    if body_observed is True:
        status = "body_observed"
        trap = False
        note = "skill body was observed"
    elif body_observed is False:
        status = "selected_body_not_observed"
        trap = False
        note = "body unavailable in local signals; selection alone is not proof of Description Trap"
    else:
        status = "unavailable"
        trap = False
        note = "body-observation signal unavailable; no Description Trap conclusion"
    if confidence_calibrated:
        raise ValueError(
            "calibrated confidence is unavailable; only heuristic labels are supported"
        )
    if confidence_value is None:
        label = "unavailable"
    else:
        if (
            isinstance(confidence_value, bool)
            or not isinstance(confidence_value, (int, float))
            or not math.isfinite(confidence_value)
            or not 0.0 <= confidence_value <= 1.0
        ):
            raise ValueError("confidence_value must be a finite number between 0 and 1")
        label = CONF.confidence_label(float(confidence_value), heuristic=True)
    return SignalInterpretation(selected_skill, status, trap, label, note)


def replay(events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Deterministic normalized replay from exported/event mappings."""
    replayed: list[dict[str, Any]] = []
    for index, raw in enumerate(events):
        event_type = str(raw.get("event_type") or raw.get("type") or "")
        if event_type not in EVENT_TYPES:
            raise ValueError(f"invalid replayed event type at index {index}: {event_type!r}")
        actor = _sanitize_text(raw.get("actor") or "foundry", 80)
        candidate_replay = raw.get("payload")
        payload_raw: Mapping[str, Any] = (
            candidate_replay if isinstance(candidate_replay, Mapping) else {}
        )
        payload, _dropped = sanitize_payload(payload_raw)
        replayed.append(
            {
                "sequence": int(raw.get("sequence", index + 1)),
                "timestamp": float(raw.get("timestamp", 0.0)),
                "event_type": event_type,
                "actor": actor,
                "adapter": _sanitize_text(raw.get("adapter") or "generic", 40),
                "payload": payload,
            }
        )
    return sorted(replayed, key=lambda item: (item["sequence"], item["timestamp"]))


def first_divergence(
    expected: Sequence[Mapping[str, Any]], actual: Sequence[Mapping[str, Any]]
) -> ReplayDivergence | None:
    """Return first differing field/event between two replayed traces."""
    limit = max(len(expected), len(actual))
    for index in range(limit):
        if index >= len(expected):
            return ReplayDivergence(index, "event", None, dict(actual[index]))
        if index >= len(actual):
            return ReplayDivergence(index, "event", dict(expected[index]), None)
        exp = expected[index]
        act = actual[index]
        sentinel = object()
        for field_name in sorted(set(exp) | set(act)):
            left = exp.get(field_name, sentinel)
            right = act.get(field_name, sentinel)
            if left != right:
                return ReplayDivergence(
                    index,
                    field_name,
                    None if left is sentinel else left,
                    None if right is sentinel else right,
                )
    return None
