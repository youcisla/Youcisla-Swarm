"""Judge calibration: compare stored judge scores with human feedback."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .logging_db import init_db


def agreement(pairs: list[tuple[bool, bool]]) -> dict:
    """How often the judge and a person agree, beyond what chance would give.

    Each pair is (judge passed it, person liked it). Kappa is None when either
    side always gives the same answer, because chance agreement is then total.
    """
    n = len(pairs)
    if not n:
        return {"samples": 0}
    same = sum(judge == person for judge, person in pairs) / n
    judge_yes = sum(judge for judge, _ in pairs) / n
    person_yes = sum(person for _, person in pairs) / n
    chance = judge_yes * person_yes + (1 - judge_yes) * (1 - person_yes)
    varied = 0 < judge_yes < 1 and 0 < person_yes < 1
    return {
        "samples": n,
        "agreement": round(same, 4),
        "kappa": round((same - chance) / (1 - chance), 4) if varied else None,
        "passed_but_disliked": sum(judge and not person for judge, person in pairs),
        "rejected_but_liked": sum(person and not judge for judge, person in pairs),
    }


def calibration_report(db_path: Path, *, bins: int = 5) -> dict:
    """Bin judge correctness against thumbs up/down.

    Returns counts and mean feedback per score bin. Rows without both a judge
    score and feedback are excluded; they cannot calibrate anything.
    """
    if not db_path.exists():
        return {"bins": [], "samples": 0}
    init_db(db_path)
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            """SELECT judge_corr, feedback, judge_verdict FROM executions
               WHERE judge_corr IS NOT NULL AND feedback IS NOT NULL"""
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        return {"bins": [], "samples": 0}
    width = 10.0 / max(1, bins)
    buckets: list[dict] = []
    for index in range(max(1, bins)):
        low = index * width
        high = low + width
        values = [
            float(feedback)
            for score, feedback, _ in rows
            if low <= float(score) < high or (index == bins - 1 and float(score) == 10.0)
        ]
        buckets.append(
            {
                "low": round(low, 2),
                "high": round(high, 2),
                "samples": len(values),
                "mean_feedback": round(sum(values) / len(values), 4) if values else None,
            }
        )
    verdicts = [(row[2] == "pass", float(row[1]) > 0) for row in rows if row[2]]
    return {"bins": buckets, "samples": len(rows), "agreement": agreement(verdicts)}
