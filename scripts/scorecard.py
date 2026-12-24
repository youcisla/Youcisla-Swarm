#!/usr/bin/env python3
"""Score the whole project against evals/scorecard/criteria.json.

What a program can measure is measured here, on every run. The rest, such as a
look at a registry or a session in a real tool, is read from recorded.json with
its date and source. Something with neither gets no points.

    python scripts/scorecard.py            # measure and print, about a minute
    python scripts/scorecard.py --write    # also write docs/scorecard.md
    python scripts/scorecard.py --quick    # leave out the test runs
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import statistics
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FOLDER = ROOT / "evals" / "scorecard"
PAGE = ROOT / "docs" / "scorecard.md"

#: Share of the points, from 0 to 1, and what was seen.
Result = tuple[float, str]


def between(value: float, none: float, full: float) -> float:
    """0 at `none`, 1 at `full`, a straight line in between. Either end may be larger."""
    return max(0.0, min(1.0, (value - none) / (full - none)))


def rows(name: str) -> list[dict[str, Any]]:
    text = (ROOT / "evals" / name).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def command(*args: str) -> Result:
    done = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=False)
    lines = [line for line in (done.stdout + done.stderr).splitlines() if line.strip()]
    name = " ".join(Path(arg).name if "/" in arg else arg for arg in args[1:])
    return float(done.returncode == 0), f"`{name}`: {lines[-1].strip() if lines else 'no output'}"


def tests(*names: str) -> Callable[[], Result]:
    def run() -> Result:
        files = [f"tests/test_{name}.py" for name in names]
        share, text = command(
            sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *files
        )
        summary = re.search(r"\d+ (passed|failed).*?(?= in |$)", text)
        return share, f"{summary.group(0) if summary else text}: {', '.join(names)}"

    return run


def script(*calls: tuple[str, ...]) -> Callable[[], Result]:
    def run() -> Result:
        done = [command(sys.executable, f"scripts/{name}", *args) for name, *args in calls]
        return min(share for share, _ in done), "; ".join(text for _, text in done)

    return run


# ----- skills -----


def skills() -> list[Any]:
    from youcisla_swarm.indexer import build_index

    return [skill for skill in build_index(ROOT / "skills").skills if not skill.is_fallback]


def skill_tasks() -> Result:
    tasks = json.loads((ROOT / "evals/behaviour/tasks.json").read_text(encoding="utf-8"))
    every = {skill.id for skill in skills()}
    covered = every & {task["skill"] for task in tasks}
    return len(covered) / len(every), f"{len(covered)} of {len(every)} skills have such tasks"


def skill_facts() -> Result:
    from youcisla_swarm.lexical import examples

    every = skills()
    good = [s for s in every if s.effects and len(examples().get(s.id, ())) >= 3]
    return len(good) / len(every), f"{len(good)} of {len(every)} skills"


def skill_overlap() -> Result:
    from youcisla_swarm.similarity import similar

    merge = [p["skills"] for p in similar(skills()) if p["advice"].startswith("merge")]
    names = "; ".join(" and ".join(pair) for pair in merge)
    return max(
        0.0, 1 - len(merge) / 4
    ), f"{len(merge)} pairs to merge{': ' + names if names else ''}"


def skill_size() -> Result:
    # Four characters are about one token. A tool adds a little around each line.
    listed = sum(len(f"- {s.name}: {s.description}") for s in skills()) // 4
    started = subprocess.run(
        ["bash", "hooks/session-start.sh"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    added = len(started.stdout) // 4
    tokens = listed + added
    seen = f"about {tokens} tokens: {listed} for the list, {added} from the start hook"
    return between(tokens, 6000, 3000), seen


# ----- routing -----


def routing() -> dict[str, Result]:
    """The router as it is installed: no model, no added package."""
    from youcisla_swarm.config import PlannerConfig
    from youcisla_swarm.indexer import build_index
    from youcisla_swarm.planner import rank_skills

    index = build_index(ROOT / "skills")

    def ranked(row: dict[str, Any]) -> list[str]:
        return [r.skill_id for r in rank_skills(row["prompt"], index, PlannerConfig())]

    everyday = [(row, ranked(row)) for row in rows("routing/paraphrases.jsonl")]
    situations = [(row, ranked(row)) for row in rows("routing/situations.jsonl")]
    fits = [(row["acceptable"], found) for row, found in everyday if row["acceptable"]]
    first = sum(found[:1] != [] and found[0] in good for good, found in fits)
    three = sum(bool(set(found[:3]) & set(good)) for good, found in fits)
    # The rule was written for 82 requests. New ones must not add points by number alone.
    share = 82 / len(fits)
    none = [found for row, found in everyday + situations if not row["acceptable"]]
    silent = sum(not found for found in none)
    protected = [
        found[:1] == row["acceptable"][:1] if row["acceptable"] else not found
        for row, found in situations
        if row["protected"]
    ]
    return {
        "route-first": (between(first * share, 33, 66), f"{first} of {len(fits)}"),
        "route-three": (between(three * share, 42, 74), f"{three} of {len(fits)}"),
        "route-silent": (between(silent, 62, 80), f"{silent} of {len(none)}"),
        "route-protected": (
            sum(protected) / len(protected),
            f"{sum(protected)} of {len(protected)}",
        ),
    }


# ----- agents and safety -----


def agents_tools() -> Result:
    """Tools must be names that Claude Code knows, and named skills must exist."""
    known = {"Read", "Grep", "Glob", "Bash", "Edit", "Write", "Agent", "Skill", "WebFetch"}
    known |= {"WebSearch", "TodoWrite", "NotebookEdit"}
    every = {skill.id for skill in skills()}
    files = sorted({*(ROOT / "agents").glob("*.md"), *(ROOT / "agents").glob("*/AGENT.md")})
    good, wrong = 0, []
    for path in files:
        text = path.read_text(encoding="utf-8")
        head = text.split("---")[1]
        line = re.search(r"^tools:\s*(.*)$", head, re.MULTILINE)
        named = set(re.findall(r"[A-Za-z_]+", line.group(1))) if line else set()
        skill_names = set(re.findall(r"`([a-z]+(?:-[a-z]+)+)`", text))
        skill_names = {
            n for n in skill_names if not n.startswith("af-") and n != "generic-reasoning"
        }
        bad = sorted(named - known) + sorted(skill_names - every)
        good += not bad
        if bad:
            wrong.append(f"{path.relative_to(ROOT).as_posix()} names {', '.join(bad)}")
    return good / len(files), f"{good} of {len(files)} agents" + (
        f"; {'; '.join(wrong)}" if wrong else ""
    )


def safety_gate() -> Result:
    from youcisla_swarm.config import ScopeConfig
    from youcisla_swarm.gate_eval import compare

    cases = rows("gate/cases.jsonl")
    seen = compare(cases, ScopeConfig())["policies"]["gate"]
    wrong = seen["missed"] + seen["blocked"]
    right = len(cases) - len(wrong)
    return right / len(cases), f"{right} of {len(cases)}" + (
        f", wrong: {', '.join(wrong)}" if wrong else ""
    )


# ----- engineering -----


def types() -> Result:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    block = re.search(
        r"\[\[tool\.mypy\.overrides\]\]\s*module = (\[.*?\])\s*ignore_errors = true", text, re.S
    )
    skipped = ast.literal_eval(block.group(1)) if block else []
    total = left_out = 0
    for path in (ROOT / "youcisla_swarm").rglob("*.py"):
        module = ".".join(path.relative_to(ROOT).with_suffix("").parts).removesuffix(".__init__")
        size = len(path.read_text(encoding="utf-8").splitlines())
        total += size
        left_out += size * any(
            module == name or (name.endswith(".*") and module.startswith(name[:-1]))
            for name in skipped
        )
    return 1 - left_out / total, f"{total - left_out} of {total} lines are checked"


def starts(*args: str, count: int = 10) -> float:
    times = []
    for _ in range(count):
        begin = time.perf_counter()
        subprocess.run(
            [sys.executable, "-m", "youcisla_swarm.cli", *args], cwd=ROOT, capture_output=True
        )
        times.append((time.perf_counter() - begin) * 1000)
    return statistics.median(times)


def speed() -> Result:
    middle = starts("--help")
    return float(middle <= 300), f"{middle:.0f} ms, middle of ten"


def mcp_start() -> Result:
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "scorecard", "version": "1"},
        },
    }
    begin = time.perf_counter()
    server = subprocess.Popen(
        [sys.executable, "-m", "youcisla_swarm.cli", "mcp"],
        cwd=ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    assert server.stdin and server.stdout
    try:
        server.stdin.write(json.dumps(request) + "\n")
        server.stdin.flush()
        answer = json.loads(server.stdout.readline() or "{}")
    finally:
        server.kill()
        server.wait()
    took = time.perf_counter() - begin
    return float("result" in answer and took <= 2), f"{took * 1000:.0f} ms"


FAST: dict[str, Callable[[], Result]] = {
    "skill-lint": script(("swarm-lint.py",)),
    "skill-tasks": skill_tasks,
    "skill-facts": skill_facts,
    "skill-overlap": skill_overlap,
    "skill-size": skill_size,
    "agents-tools": agents_tools,
    "safety-gate": safety_gate,
    "types": types,
    "docs": script(("check-docs.py",), ("check-claims.py",), ("gen-metrics.py", "--check")),
    "web": script(("check-web.py",)),
}
TESTS: dict[str, Callable[[], Result]] = {
    "workflow-tests": tests("workflow", "workflow_adaptive", "adaptive"),
    "mcp-tests": tests("mcp_contract", "mcp_operability"),
    "safety-tests": tests(
        "safety", "policy_bypass", "policy_segments", "policy_sinks", "scope_memory"
    ),
    "install-cycle": lambda: command("node", "scripts/test-install.js"),
}


def measure(quick: bool) -> dict[str, dict[str, Any]]:
    # Timed first, while nothing else runs.
    found = {"speed": speed(), "mcp-start": mcp_start()}
    found.update(routing())
    found.update({name: run() for name, run in FAST.items()})
    if not quick:
        with ThreadPoolExecutor(max_workers=2) as pool:
            running = {name: pool.submit(run) for name, run in TESTS.items()}
        found.update({name: task.result() for name, task in running.items()})
    return {name: {"share": share, "seen": seen} for name, (share, seen) in found.items()}


def score(card: dict[str, Any], results: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    lines = []
    for area in card["areas"]:
        for item in area["criteria"]:
            result = results.get(item["id"], {"share": 0.0, "seen": "Not proven yet"})
            points = round(item["max"] * result["share"], 1)
            lines.append({**item, **result, "area": area["name"], "points": points})
    return lines


def total(lines: list[dict[str, Any]]) -> float:
    return round(sum(line["points"] for line in lines), 1)


def page(card: dict[str, Any], lines: list[dict[str, Any]], history: list[dict[str, Any]]) -> str:
    def cell(text: str) -> str:
        return text.replace("|", "\\|").replace("\n", " ")

    out = [
        "# Scorecard",
        "",
        f"**{total(lines):g} of 100.** The target before we announce the project is {card['target']}.",
        "",
        "Written by `python scripts/scorecard.py --write`. The rules are in",
        "`evals/scorecard/criteria.json`; what a program cannot measure is in",
        "`evals/scorecard/recorded.json`, with its date and source.",
        "",
        *(f"- {rule}" for rule in card["rules"]),
        "",
        "| Area | Points | Of |",
        "| --- | --- | --- |",
    ]
    for area in card["areas"]:
        mine = [line for line in lines if line["area"] == area["name"]]
        out.append(f"| {area['name']} | {total(mine):g} | {sum(line['max'] for line in mine)} |")
    out += ["", "## Earlier scores", "", "| Date | Score | What changed |", "| --- | --- | --- |"]
    out += [f"| {h['date']} | {h['score']:g} | {cell(h['note'])} |" for h in history]
    for area in card["areas"]:
        out += ["", f"## {area['name']}", "", "| Criterion | Points | Rule | What was seen |"]
        out.append("| --- | --- | --- | --- |")
        for line in (line for line in lines if line["area"] == area["name"]):
            seen = line["seen"] + (f" ({line['date']})" if line.get("date") else "")
            out.append(
                f"| {cell(line['title'])} | {line['points']:g} of {line['max']} "
                f"| {cell(line['rule'])} | {cell(seen)} |"
            )
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="write docs/scorecard.md")
    parser.add_argument("--quick", action="store_true", help="leave out the test runs")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.write and args.quick:
        parser.error("--write needs the test runs, so leave out --quick")
    card = json.loads((FOLDER / "criteria.json").read_text(encoding="utf-8"))
    recorded = json.loads((FOLDER / "recorded.json").read_text(encoding="utf-8"))
    lines = score(card, {**recorded["results"], **measure(args.quick)})
    if args.json:
        print(json.dumps({"score": total(lines), "criteria": lines}, indent=2))
    else:
        for line in lines:
            print(f"{line['points']:5g} / {line['max']:<3} {line['id']:<16} {line['seen']}")
        print(f"{total(lines):5g} / 100")
    if args.write:
        PAGE.write_text(page(card, lines, recorded["history"]), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
