"""Plan a study, take tasks from real runs, and write a result people can read."""

from __future__ import annotations

import hashlib
import html
import json
import math
import re
import sqlite3
from pathlib import Path
from typing import Any

from .reporting import percentile

MAX_TASKS = 1000

# ----- how many tasks -----


def _binomial(n: int, k: int, p: float) -> float:
    if p <= 0:
        return float(k == 0)
    if p >= 1:
        return float(k == n)
    log = math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
    return math.exp(log + k * math.log(p) + (n - k) * math.log1p(-p))


def _wins_needed(trials: int, alpha: float) -> int:
    """Fewest wins that make the two-sided sign test significant."""
    tail, wins = 0.0, trials + 1
    while wins > 0:
        more = tail + _binomial(trials, wins - 1, 0.5)
        if 2 * more >= alpha:
            break
        tail, wins = more, wins - 1
    return wins


def _chances(better: float, worse: float, alpha: float) -> list[float]:
    """Chance of a significant win for 0, 1, 2 ... tasks that are not ties."""
    share = better / (better + worse)
    return [
        sum(_binomial(m, k, share) for k in range(_wins_needed(m, alpha), m + 1))
        for m in range(MAX_TASKS + 1)
    ]


def sample_size(
    better: float, worse: float, *, power: float = 0.8, alpha: float = 0.05
) -> dict[str, Any]:
    """Tasks needed to show a difference with the sign test that `eval` uses.

    `better` and `worse` are the shares of tasks that change in each direction.
    The rest are ties, which carry no information.
    """
    if better < 0 or worse < 0 or better + worse > 1:
        raise ValueError("the shares must be 0 or more and add up to at most 1")
    if better <= worse:
        raise ValueError("more tasks must get better than worse, or there is nothing to show")
    chances = _chances(better, worse, alpha)
    needed = reached = None
    for n in range(1, MAX_TASKS + 1):
        chance = sum(_binomial(n, m, better + worse) * chances[m] for m in range(n + 1))
        if chance >= power:
            needed, reached = n, round(chance, 3)
            break
    return {
        "better": round(better, 4),
        "worse": round(worse, 4),
        "power": power,
        "alpha": alpha,
        "tasks": needed,
        "chance_reached": reached,
        "searched_up_to": MAX_TASKS,
    }


def plan_from(artifact: dict[str, Any], *, power: float = 0.8) -> dict[str, Any]:
    """Size the next study from a finished one, and price it.

    One imaginary task is added to each outcome. Without that, a small pilot
    with no losses would promise a result from six tasks.
    """
    from .eval import paired_statistics

    rows = artifact["results"]
    seen = paired_statistics(rows)
    if not seen["tasks"]:
        raise ValueError("the pilot has no scored task")
    total = seen["tasks"] + 3
    better, worse = (seen["tasks_better"] + 1) / total, (seen["tasks_worse"] + 1) / total
    if better <= worse:
        raise ValueError(
            f"the pilot shows no gain to confirm: {seen['tasks_better']} tasks better, "
            f"{seen['tasks_worse']} worse"
        )
    plan = sample_size(better, worse, power=power)
    arms = [row[arm] for row in rows for arm in ("with_skill", "no_skill")]
    repeats = int((artifact.get("settings") or {}).get("repeats") or 1)
    cost = None
    if plan["tasks"] and all(arm["cost_status"] != "unknown" for arm in arms):
        pair = sum(float(arm["cost_usd"]) for arm in arms) / len(rows)
        cost = round(pair * plan["tasks"] * repeats, 4)
    return {**plan, "pilot_tasks": seen["tasks"], "repeats": repeats, "estimated_cost_usd": cost}


# ----- tasks from real runs -----

_PERSONAL = (
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "<email>"),
    (re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s<>\"')]+", re.IGNORECASE), "<url>"),
    (re.compile(r"(?:/home/|/Users/|[A-Za-z]:\\+Users\\+)[^\s/\\\"']+"), "<home>"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "<address>"),
    (re.compile(r"\+?\d[\d ().-]{7,}\d"), "<number>"),
)


def redact(text: str) -> str | None:
    """Replace secrets and contact details. None when something still looks secret."""
    from .policy import _SECRET_PATTERNS, _looks_like_secret, scan_text

    text = re.sub(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)",
        "<secret>",
        text,
        flags=re.DOTALL,
    )
    for _, pattern in _SECRET_PATTERNS:
        text = pattern.sub("<secret>", text)
    text = re.sub(
        r"(?i)\b(password|passwd|secret|token|api[_-]?key)(\s*[=:]\s*)\S+", r"\1\2<secret>", text
    )
    for pattern, label in _PERSONAL:
        text = pattern.sub(label, text)
    text = re.sub(
        r"[A-Za-z0-9_\-]{32,}",
        lambda found: "<secret>" if _looks_like_secret(found[0]) else found[0],
        text,
    )
    return None if scan_text(text, "outbound") else text


def tasks_from_log(
    db_path: Path, *, skill_id: str | None = None, limit: int = 50
) -> tuple[list[dict[str, Any]], int]:
    """Redacted prompts of successful real runs, newest first, and how many were skipped.

    `expect` is empty on purpose: only a person can say what a right answer is.
    The split depends on the text alone, so nobody chooses what is held out.
    """
    from contextlib import closing

    from .indexer import GENERIC_REASONING_ID

    if not db_path.exists():
        return [], 0
    uri = f"file:{db_path.resolve().as_posix()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=2.0)) as conn:
        rows = conn.execute(
            """SELECT skill_id, prompt FROM executions
               WHERE success = 1 AND prompt != '' AND skill_id != ?
                 AND (? IS NULL OR skill_id = ?)
                 AND COALESCE(request_meta_json, '') NOT LIKE '%"origin": "eval"%'
               ORDER BY id DESC""",
            (GENERIC_REASONING_ID, skill_id, skill_id),
        )
        tasks: dict[str, dict[str, Any]] = {}
        skipped = 0
        for skill, prompt in rows:
            if len(tasks) >= limit:
                break
            safe = redact(prompt)
            if safe is None:
                skipped += 1
                continue
            digest = hashlib.sha256(f"{skill}\n{safe}".encode()).hexdigest()
            tasks.setdefault(
                digest,
                {
                    "id": f"real-{digest[:10]}",
                    "skill": skill,
                    "prompt": safe,
                    "split": "holdout" if int(digest[:8], 16) % 3 == 0 else "dev",
                    "expect": None,
                },
            )
    return list(tasks.values()), skipped


# ----- reports -----

_NAMES = {
    "skill": ("With skill", "Without skill"),
    "candidate": ("Changed skill", "Current skill"),
    "control": ("Current skill, first copy", "Current skill, second copy"),
}


def _cell(value: Any) -> str:
    text = " ".join(str(value).split())
    return re.sub(r"([\\|<>`*_\[\]])", r"\\\1", text)


def _table(head: list[str], rows: list[list[Any]]) -> list[str]:
    return [
        "| " + " | ".join(head) + " |",
        "|" + " --- |" * len(head),
        *("| " + " | ".join(_cell(value) for value in row) + " |" for row in rows),
        "",
    ]


def _arm(rows: list[dict[str, Any]], arm: str) -> dict[str, Any]:
    records = [row[arm] for row in rows]
    passed = sum(record["state"] == "pass" for record in records)
    priced = bool(records) and all(record["cost_status"] != "unknown" for record in records)
    cost = sum(float(record["cost_usd"]) for record in records)
    seconds = [
        float(record["duration_seconds"])
        for record in records
        if record.get("duration_seconds") is not None and record["state"] != "provider_failure"
    ]
    return {
        "answers": len(records),
        "passed": passed,
        "cost": cost if priced else None,
        "cost_per_pass": cost / passed if priced and passed else None,
        "p50": percentile(seconds, 50),
        "p95": percentile(seconds, 95),
        "tokens": sum(int(record.get("tokens_used") or 0) for record in records),
    }


def _money(value: float | None) -> str:
    return "unknown" if value is None else f"${value:.4f}"


def _seconds(value: float | None) -> str:
    return "not recorded" if value is None else f"{value:.1f} s"


def _groups(artifact: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    overall = artifact.get("statistics")
    if not overall:
        return []
    return [("All tasks", overall), *sorted((artifact.get("per_skill") or {}).items())]


def markdown(artifact: dict[str, Any], chart: str | None = None) -> str:
    """One page about an `eval` or `compare` result file. States what is missing."""
    settings = artifact.get("settings") or {}
    rows = artifact["results"]
    kind = artifact["arms"]["with_skill"].get("kind", "skill")
    first, second = _NAMES.get(kind, _NAMES["skill"])
    missing = artifact.get("missing_data") or {}
    lines = [
        f"# Study {_cell(artifact.get('run_id', ''))}",
        "",
        f"- Model: {_cell(settings.get('model', 'unknown'))}",
        f"- Date: {_cell(str(artifact.get('created_at', ''))[:10])}",
        f"- Tasks: {len({row['id'] for row in rows})}, each run up to "
        f"{settings.get('repeats', 1)} time(s)",
        f"- Evidence: {_cell(artifact.get('status', 'unknown'))}",
        "",
    ]
    groups = _groups(artifact)
    if groups:
        overall = groups[0][1]
        verdict = {
            "skill_better": f"{first} did better.",
            "skill_worse": f"{first} did worse.",
        }.get(overall["verdict"], "The study does not show a difference.")
        lines += [f"**{verdict}** The sign test gives p = {overall['p_value']}.", ""]
        if chart:
            lines += [f"![Difference in pass rate, with 95% intervals]({chart})", ""]
        lines += _table(
            ["Group", "Tasks", "Better", "Worse", "Same", "Difference", "95% interval"],
            [
                [
                    name,
                    s["tasks"],
                    s["tasks_better"],
                    s["tasks_worse"],
                    s["tasks_tied"],
                    f"{s['mean_difference']:+.3f}",
                    "too alike to estimate"
                    if s["interval_95"] is None
                    else f"{s['interval_95'][0]:+.3f} to {s['interval_95'][1]:+.3f}",
                ]
                for name, s in groups
                if s["tasks"]
            ],
        )
        if len(groups) > 2:
            lines += ["Rows for one skill are exploratory. The first row is the result.", ""]
    else:
        reasons = ", ".join(artifact.get("reasons") or ["not stated"])
        lines += [f"**No result.** The evidence is not sufficient: {_cell(reasons)}.", ""]
    arms = [(first, _arm(rows, "with_skill")), (second, _arm(rows, "no_skill"))]
    lines += ["## Cost and time", ""]
    lines += _table(
        ["", "Passed", "Tokens", "Cost", "Cost per passed task", "Middle time", "Slow end (95%)"],
        [
            [
                name,
                f"{a['passed']} of {a['answers']}",
                a["tokens"],
                _money(a["cost"]),
                _money(a["cost_per_pass"]),
                _seconds(a["p50"]),
                _seconds(a["p95"]),
            ]
            for name, a in arms
        ],
    )
    if missing:
        lines += ["## Missing data", ""]
        absent = missing["planned_pairs"] - missing["scored_pairs"]
        if absent:
            low, high = missing["difference_bounds"]
            lines += [
                f"{absent} of {missing['planned_pairs']} pairs have no score "
                f"({missing['not_run']} were never run). Had they all gone one way, the "
                f"difference per pair would lie between {low:+.3f} and {high:+.3f}"
                + (", so they could change the result." if missing["could_change_sign"] else "."),
                "",
            ]
        else:
            lines += ["Every planned pair has a score.", ""]
    lines += [
        "The checks are narrow and automatic. Read the saved answers before you quote this.",
        "",
    ]
    return "\n".join(lines)


def svg(artifact: dict[str, Any]) -> str | None:
    """Differences in pass rate with their intervals. None without a valid result."""
    groups = [(name, s) for name, s in _groups(artifact) if s["tasks"]]
    if not groups:
        return None
    left, plot, right, top, step = 210, 380, 190, 64, 34
    width, height = left + plot + right, top + step * len(groups) + 44
    reach = max(
        0.1,
        *(
            abs(value)
            for _, s in groups
            for value in (s["mean_difference"], *(s["interval_95"] or ()))
        ),
    )
    limit = min(1.0, math.ceil(reach * 10) / 10)

    def x(value: float) -> float:
        return round(left + plot * (value + limit) / (2 * limit), 1)

    kind = artifact["arms"]["with_skill"].get("kind", "skill")
    first, second = _NAMES.get(kind, _NAMES["skill"])
    bottom = top + step * len(groups)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" aria-labelledby="t">',
        '<title id="t">Difference in pass rate with 95% intervals</title>',
        "<style>text{font:13px system-ui,sans-serif;fill:#191919}.m{fill:#5c5c5c}"
        ".b{fill:#ffffff}.g{stroke:#d9d9d9}.z{stroke:#8a8a8a}.i{stroke:#257de0;stroke-width:2;"
        "stroke-linecap:round}.d{fill:#257de0;stroke:#ffffff;stroke-width:2}"
        "@media(prefers-color-scheme:dark){text{fill:#efefef}.m{fill:#a8a8a8}.b{fill:#191919}"
        ".g{stroke:#383838}.z{stroke:#8a8a8a}.i{stroke:#338ced}"
        ".d{fill:#338ced;stroke:#191919}}</style>",
        f'<rect class="b" width="{width}" height="{height}"/>',
        '<text x="16" y="24" font-weight="600">Difference in pass rate, in percentage points</text>',
        f'<text class="m" x="{x(0) - 10}" y="48" text-anchor="end">← {second} better</text>',
        f'<text class="m" x="{x(0) + 10}" y="48">{first} better →</text>',
    ]
    for tick in (-limit, -limit / 2, 0.0, limit / 2, limit):
        style = "z" if tick == 0 else "g"
        parts.append(
            f'<line class="{style}" x1="{x(tick)}" x2="{x(tick)}" y1="{top - 8}" y2="{bottom}"/>'
            f'<text class="m" x="{x(tick)}" y="{bottom + 20}" text-anchor="middle">'
            f"{'0' if tick == 0 else format(tick * 100, '+.0f')}</text>"
        )
    for number, (name, s) in enumerate(groups):
        y = top + step * number + step // 2
        label = name if len(name) <= 28 else name[:27] + "…"
        parts.append(f'<text x="16" y="{y + 4}">{html.escape(label)}</text>')
        if s["interval_95"]:
            low, high = s["interval_95"]
            parts.append(f'<line class="i" x1="{x(low)}" x2="{x(high)}" y1="{y}" y2="{y}"/>')
        points = round(s["mean_difference"] * 100)
        note = "" if s["interval_95"] else ", no interval"
        parts.append(
            f'<circle class="d" cx="{x(s["mean_difference"])}" cy="{y}" r="6"/>'
            f'<text x="{left + plot + 16}" y="{y + 4}">{format(points, "+d") if points else 0}'
            f'<tspan class="m"> ({s["tasks"]} tasks{note})</tspan></text>'
        )
    return "\n".join([*parts, "</svg>"]) + "\n"


def load_artifact(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data["results"], list) and data["arms"]["with_skill"]:
            return data
    except (KeyError, TypeError, ValueError):
        pass
    raise ValueError(f"{path} is not a result file of `eval` or `compare`")
