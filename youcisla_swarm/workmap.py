"""What happened in one recorded run, as a timeline.

Read from the execution log after the fact, so showing it can never slow down
or break a run. It holds names, numbers and statuses, never prompts or answers.
Anything the log does not cover is listed as not recorded instead of guessed.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

NOT_RECORDED = (
    "host tool calls",
    "host context window",
    "whether the host loaded a skill by itself",
)
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069]")


def clean(value: Any, limit: int = 200) -> str:
    """One safe line: no control, bidirectional or escape characters."""
    return _CONTROL.sub(" ", str(value))[:limit]


def _json(raw: Any, default: Any) -> Any:
    try:
        return json.loads(raw) if raw else default
    except (TypeError, ValueError):
        return default


def _event(station: str, status: str, detail: str = "", seconds: float | None = None) -> dict:
    return {
        "station": clean(station, 60),
        "status": clean(status, 40),
        "detail": clean(detail),
        "seconds": None if seconds is None else round(float(seconds), 3),
    }


def execution_events(row: dict[str, Any]) -> list[dict[str, Any]]:
    """Stations of one `executions` row, in the order the runtime works."""
    score = row.get("planner_score")
    if row.get("was_fallback"):
        events = [_event("router", "no skill", "used the general fallback")]
    elif score is None:
        events = [_event("router", "not used", f"{row.get('skill_id')} was requested by name")]
    else:
        events = [_event("router", "skill", f"{row.get('skill_id')} (score {float(score):.3f})")]
    calls = _json(row.get("calls_json"), [])
    for name, seconds in (_json(row.get("phases_json"), {}) or {}).items():
        # Model calls are listed one by one below, with their own times.
        if not (calls and name in ("complete", "execute", "judge")):
            events.append(_event(f"phase {name}", "done", seconds=seconds))
    for call in calls:
        tokens = int(call.get("prompt_tokens") or 0) + int(call.get("completion_tokens") or 0)
        cost = (
            f"${float(call.get('cost_usd') or 0):.4f}"
            if call.get("cost_status") != "unknown"
            else "cost unknown"
        )
        events.append(
            _event(
                f"model call ({call.get('role')})",
                str(call.get("status")),
                f"{call.get('model') or call.get('requested_model')}, {tokens} tokens, {cost}",
                call.get("duration_seconds"),
            )
        )
    if row.get("judge_status"):
        events.append(
            _event("judge", str(row["judge_status"]), str(row.get("judge_verdict") or ""))
        )
    kind = row.get("failure_kind")
    outcome = "ok" if row.get("success") else str(kind or "failed")
    events.append(
        _event("result", outcome, str(row.get("error") or ""), row.get("duration_seconds"))
    )
    return events


def workflow_events(run: dict[str, Any]) -> list[dict[str, Any]]:
    events = [
        _event(
            f"step {step['id']}", step["state"], step.get("error") or f"{step['attempts']} call(s)"
        )
        for step in run["steps"]
    ]
    return [*events, _event("workflow", run["state"], run.get("error") or "")]


def first_difference(a: list[dict], b: list[dict]) -> str | None:
    """Where two runs first part ways. Times are ignored."""
    for index in range(max(len(a), len(b))):
        left = a[index] if index < len(a) else None
        right = b[index] if index < len(b) else None
        if left is None or right is None:
            only = left or right or {}
            return f"only one run has station {index + 1}: {only.get('station')}"
        for field in ("station", "status", "detail"):
            if left[field] != right[field]:
                return (
                    f"station {index + 1} ({left['station']}): {left[field]!r} / {right[field]!r}"
                )
    return None


def as_text(title: str, events: list[dict[str, Any]]) -> str:
    lines = [clean(title)]
    for event in events:
        seconds = "" if event["seconds"] is None else f"  {event['seconds']:.3f}s"
        detail = f"  {event['detail']}" if event["detail"] else ""
        lines.append(f"  {event['station']:<24} {event['status']:<12}{seconds}{detail}")
    lines.append("  not recorded: " + "; ".join(NOT_RECORDED))
    return "\n".join(lines)


def as_html(title: str, events: list[dict[str, Any]]) -> str:
    """One self-contained page without scripts or remote files."""
    rows = "".join(
        "<tr>"
        + "".join(
            f"<td>{html.escape('' if event[key] is None else str(event[key]))}</td>"
            for key in ("station", "status", "seconds", "detail")
        )
        + "</tr>\n"
        for event in events
    )
    safe = html.escape(clean(title))
    missing = html.escape("; ".join(NOT_RECORDED))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{safe}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root {{ color-scheme: light dark; }}
body {{ font: 16px/1.5 system-ui, sans-serif; margin: 2rem auto; max-width: 60rem; padding: 0 1rem; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border-bottom: 1px solid #8886; padding: .4rem .6rem; text-align: left; vertical-align: top; }}
td:nth-child(3) {{ font-variant-numeric: tabular-nums; }}
</style></head><body><h1>{safe}</h1>
<table><thead><tr><th>Station</th><th>Status</th><th>Seconds</th><th>Detail</th></tr></thead>
<tbody>
{rows}</tbody></table>
<p>Not recorded: {missing}.</p></body></html>
"""


def write_html(path: Path, title: str, events: list[dict[str, Any]]) -> Path:
    path.write_text(as_html(title, events), encoding="utf-8")
    return path
