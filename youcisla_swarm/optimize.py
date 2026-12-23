"""Compare a changed skill with the current one and say whether to adopt it.

The candidate lives in its own directory and is never installed by this code.
ACCEPT needs held-out tasks, no loss of quality beyond the margin, and a real
gain. Anything else is REJECT or INCONCLUSIVE.
"""

from __future__ import annotations

import json
import random
import statistics
from pathlib import Path
from typing import Any

QUALITY_MARGIN = 0.1
MIN_SAVING = 0.05
_SAMPLES = 2000


def _interval(values: list[float]) -> tuple[float, float]:
    """95% bootstrap interval of the mean.

    Identical values would give a zero-width interval, which reads as certainty.
    With n equal results, up to 3/n of future ones may still differ.
    """
    n = len(values)
    if len(set(values)) == 1:
        return values[0] - 3 / n, values[0] + 3 / n
    rng = random.Random(0)
    means = sorted(sum(rng.choices(values, k=n)) / n for _ in range(_SAMPLES))
    return means[int(0.025 * _SAMPLES)], means[int(0.975 * _SAMPLES) - 1]


def _by_task(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row["scored"]:
            grouped.setdefault(row["id"], []).append(row)
    return grouped


def _quality(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    differences = [
        sum(
            (r["with_skill"]["state"] == "pass") - (r["no_skill"]["state"] == "pass") for r in group
        )
        / len(group)
        for group in _by_task(rows).values()
    ]
    if not differences:
        return None
    low, high = _interval(differences)
    return {
        "tasks": len(differences),
        "difference": round(sum(differences) / len(differences), 4),
        "interval_95": [round(low, 4), round(high, 4)],
    }


def _saving(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Relative saving per task, in money when every price is known, else tokens."""
    arms = [row[arm] for row in rows if row["scored"] for arm in ("with_skill", "no_skill")]
    priced = bool(arms) and all(a["cost_status"] != "unknown" and a["cost_usd"] > 0 for a in arms)
    key = "cost_usd" if priced else "tokens_used"
    savings = []
    for group in _by_task(rows).values():
        before = sum(row["no_skill"][key] for row in group)
        after = sum(row["with_skill"][key] for row in group)
        if before > 0:
            savings.append(1 - after / before)
    if len(savings) < 2:
        return None
    low, high = _interval(savings)
    return {
        "unit": "cost" if priced else "tokens",
        "saving": round(sum(savings) / len(savings), 4),
        "interval_95": [round(low, 4), round(high, 4)],
    }


def decide(
    rows: list[dict[str, Any]],
    holdout_ids: set[str],
    *,
    valid: bool,
    quality_margin: float = QUALITY_MARGIN,
    min_saving: float = MIN_SAVING,
) -> dict[str, Any]:
    """Verdict over eval rows where `with_skill` is the candidate."""
    held = [row for row in rows if row["id"] in holdout_ids]
    visible = [row for row in rows if row["id"] not in holdout_ids]
    quality = {"visible": _quality(visible), "holdout": _quality(held)}
    saving = _saving(rows)
    verdict, reasons = "INCONCLUSIVE", []
    if any(q and q["interval_95"][1] < 0 for q in quality.values()):
        verdict = "REJECT"
        reasons.append("the candidate is worse")
    elif not valid:
        reasons.append("the run is incomplete or too small")
    elif quality["visible"] is None or quality["holdout"] is None:
        reasons.append('tasks marked "split": "holdout" and others are both needed')
    elif any(q and q["interval_95"][0] <= -quality_margin for q in quality.values()):
        reasons.append(f"a quality loss of {quality_margin} or more cannot be ruled out")
    elif saving is not None and saving["interval_95"][0] > min_saving:
        verdict = "ACCEPT"
        reasons.append(f"same quality, at least {min_saving:.0%} less {saving['unit']}")
    elif all(q and q["interval_95"][0] > 0 for q in quality.values()):
        verdict = "ACCEPT"
        reasons.append("better quality on visible and held-out tasks")
    else:
        reasons.append("no clear gain in quality or cost")
    return {
        "verdict": verdict,
        "reasons": reasons,
        "quality": quality,
        "saving": saving,
        "quality_margin": quality_margin,
        "min_saving": min_saving,
    }


def _times(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Middle reply time per arm. Shown, but never part of the verdict."""
    result = {}
    for name, arm in (("candidate", "with_skill"), ("current", "no_skill")):
        seconds = [
            row[arm]["duration_seconds"]
            for row in rows
            if row["scored"] and row[arm].get("duration_seconds") is not None
        ]
        if not seconds:
            return None
        result[f"{name}_p50_seconds"] = round(statistics.median(seconds), 3)
    return result


def compare(
    tasks_path: Path,
    candidate_dir: Path | None,
    *,
    quality_margin: float = QUALITY_MARGIN,
    min_saving: float = MIN_SAVING,
    **run: Any,
) -> dict[str, Any]:
    """Run the paired evaluation and decide. No candidate means a control run:
    the current skill against itself, where any verdict but INCONCLUSIVE shows
    that the setup finds differences that are not there.
    """
    from .eval import run_eval

    tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
    holdout = {
        str(t.get("id")) for t in tasks if isinstance(t, dict) and t.get("split") == "holdout"
    }
    unchecked = [
        t for t in tasks if isinstance(t, dict) and not (t.get("expect") or t.get("verify"))
    ]
    if unchecked:
        raise ValueError(
            f"{len(unchecked)} task(s) have no check in `expect`, so the calls would be wasted"
        )
    result = run_eval(tasks_path, candidate_dir=candidate_dir, against_current=True, **run)
    decision = decide(
        result["tasks"],
        holdout,
        valid=result["status"] == "valid",
        quality_margin=quality_margin,
        min_saving=min_saving,
    )
    if candidate_dir is None:
        decision["control_passed"] = decision["verdict"] == "INCONCLUSIVE"
    decision["skills"] = {
        skill: {"candidate": found["first_arm"], "current": found["installed"]}
        for skill, found in result["skill_hashes"].items()
    }
    decision["candidate_dir"] = str(candidate_dir) if candidate_dir else None
    decision["model"] = result["settings"]["model"]
    decision["run_id"] = result["run_id"]
    decision["times"] = _times(result["tasks"])
    decision["missing_data"] = result["missing_data"]
    decision["run_reasons"] = result["reasons"]
    decision["cost_usd"] = result["total_cost_usd"]
    decision["artifact_path"] = result["artifact_path"]
    if result["artifact_path"]:
        verdict_path = Path(result["artifact_path"]).with_suffix(".verdict.json")
        verdict_path.write_text(json.dumps(decision, indent=2) + "\n", encoding="utf-8")
        decision["verdict_path"] = str(verdict_path)
    return decision
