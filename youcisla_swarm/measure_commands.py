"""The `measure` and `optimize` commands. Only `compare`, elsewhere, calls a model."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

import click

from .commands import _database, fail, json_option, show

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .config import Config

_ARTIFACTS = Path("data") / "evals"


def _money(value: float | None) -> str:
    return "unknown" if value is None else f"${value:.4f}"


def _seconds(times: dict[str, Any], key: str) -> str:
    if times[key] is not None:
        return f"{times[key]:.2f}s"
    return "none" if not times["samples"] else "too few"


# ----- measure -----


@click.group("measure")
def measure_group():
    """Times, cost per result and study reports from your own runs."""


def _print_results(label: str, row: dict[str, Any]) -> None:
    times = row["times"]
    click.echo(
        f"  {label[:28]:<28} {row['runs']:>5} {row['successes']:>5} "
        f"{_seconds(times, 'p50_seconds'):>9} {_seconds(times, 'p95_seconds'):>9} "
        f"{_money(row['cost_per_success']['cost_per_result_usd']):>12} "
        f"{_money(row['cost_per_good_result']['cost_per_result_usd']):>12}"
    )


@measure_group.command("runs")
@click.option("--since", default=None, help="Only runs from this date on (YYYY-MM-DD)")
@click.option("--skill", "skill_id", default=None, help="Only runs of one skill")
@click.option("--include-studies", is_flag=True, help="Count calls made by eval and compare too")
@json_option
def measure_runs(since, skill_id, include_studies, as_json):
    """Show how long your runs took and what one successful run costs."""
    from .reporting import MIN_SLOW_END_SAMPLES, performance_report

    try:
        report = performance_report(
            _database(), since=since, skill_id=skill_id, include_studies=include_studies
        )
    except ValueError as exc:
        raise fail(str(exc)) from exc
    if as_json:
        show(report)
        return
    if left_out := report["study_calls_left_out"]:
        click.echo(f"{left_out} study call(s) left out. Add --include-studies to count them.")
    overall = report["overall"]
    if not overall["runs"]:
        click.echo("No runs recorded.")
        return
    click.echo(
        f"  {'':<28} {'runs':>5} {'ok':>5} {'middle':>9} {'slow end':>9} "
        f"{'$/success':>12} {'$/good':>12}"
    )
    _print_results("all runs", overall)
    for title, key, name in (
        ("By model", "by_model", "model"),
        ("By skill", "by_skill", "skill_id"),
    ):
        click.echo(f"{title}:")
        for row in report[key]:
            _print_results(row[name], row)
    failed = report["failed_runs"]
    click.echo(
        f"Failed runs: {failed['runs']}, {failed['tokens']} tokens, "
        f"{_money(failed['known_cost_usd'])} known cost"
    )
    for role, entry in report["calls_by_role"].items():
        if role != "primary":
            click.echo(
                f"Extra {role} calls: {entry['calls']}, {entry['tokens']} tokens, "
                f"{_money(entry['known_cost_usd'])} known cost"
            )
    cache = report["cache"]
    if cache["cached_share"] is not None:
        click.echo(
            f"Prompt tokens read from the provider's cache: {cache['cached_share']:.0%} "
            f"(middle time {_seconds(cache['times_with_cached_tokens'], 'p50_seconds')} with, "
            f"{_seconds(cache['times_without'], 'p50_seconds')} without)"
        )
    for row in (report["workflows"] or {}).get("by_name", []):
        click.echo(
            f"Workflow {row['name']}: {row['done']} of {row['runs']} finished, "
            f"{row['calls']} calls, {_money(row['cost_per_finished_run_usd'])} per finished run"
        )
    if overall["runs_without_price"]:
        click.echo(f"{overall['runs_without_price']} run(s) have no known price and are not in $.")
    click.echo(
        "$/success divides all spend, failures included, by the runs that worked. $/good uses "
        "only runs that you or the judge rated.\n"
        f"The slow end is the 95th percentile and needs {MIN_SLOW_END_SAMPLES} runs."
    )


@measure_group.command("sample-size")
@click.option("--better", type=click.FloatRange(0, 1), help="Share of tasks you expect to improve")
@click.option(
    "--worse", type=click.FloatRange(0, 1), default=0.0, help="Share you expect to get worse"
)
@click.option(
    "--pilot", type=click.Path(exists=True, dir_okay=False), help="Take both from a result file"
)
@click.option("--power", type=click.FloatRange(0.5, 0.99), default=0.8, show_default=True)
@json_option
def measure_sample_size(better, worse, pilot, power, as_json):
    """Say how many tasks a study needs before you pay for it."""
    from .studies import load_artifact, plan_from, sample_size

    if (better is None) == (pilot is None):
        raise fail("Give either --better or --pilot.")
    try:
        plan = (
            plan_from(load_artifact(Path(pilot)), power=power)
            if pilot
            else sample_size(better, worse, power=power)
        )
    except ValueError as exc:
        raise fail(str(exc)) from exc
    if as_json:
        show(plan)
        return
    if plan["tasks"] is None:
        click.echo(
            f"More than {plan['searched_up_to']} tasks. This difference is too small to show."
        )
        return
    click.echo(
        f"{plan['tasks']} tasks, if {plan['better']:.0%} of them get better and "
        f"{plan['worse']:.0%} get worse (chance to show it: {plan['chance_reached']:.0%})."
    )
    if pilot:
        click.echo(
            f"Estimated cost at {plan['repeats']} repeat(s): {_money(plan['estimated_cost_usd'])}"
        )
    click.echo("Repeats do not count as extra tasks.")


@measure_group.command("report")
@click.argument("result", type=click.Path(exists=True, dir_okay=False))
@click.option(
    "--out", type=click.Path(dir_okay=False), help="Write the page here, not to the screen"
)
@click.option("--svg", "svg_path", type=click.Path(dir_okay=False), help="Also write a chart here")
def measure_report(result, out, svg_path):
    """Turn a result file of eval or compare into a readable page."""
    from .studies import load_artifact, markdown, svg

    try:
        artifact = load_artifact(Path(result))
    except ValueError as exc:
        raise fail(str(exc)) from exc
    chart = svg(artifact) if svg_path else None
    link = None
    if chart:
        Path(svg_path).write_text(chart, encoding="utf-8")
        base = Path(out).resolve().parent if out else Path.cwd()
        try:
            link = Path(os.path.relpath(Path(svg_path).resolve(), base)).as_posix()
        except ValueError:  # another drive on Windows
            link = Path(svg_path).resolve().as_uri()
        click.echo(f"Wrote {svg_path}", err=True)
    elif svg_path:
        click.echo("No chart: the study has no valid result to draw.", err=True)
    page = markdown(artifact, link)
    if out:
        Path(out).write_text(page, encoding="utf-8")
        click.echo(f"Wrote {out}", err=True)
    else:
        click.echo(page)


# ----- optimize -----


@click.group("optimize")
def optimize_group():
    """Make changed copies of a skill, test them, and use or undo one."""


def _skills_dir(cfg: Config, given: str | None) -> Path:
    return Path(given or cfg.core.skills_dir).expanduser()


def _history() -> Path:
    from .paths import config_dir

    return config_dir() / "skill-history"


skills_dir_option = click.option(
    "--skills-dir",
    type=click.Path(exists=True, file_okay=False),
    help="The current skills, if not the installed ones",
)


@optimize_group.command("propose")
@click.argument("skill", required=False)
@click.option(
    "--workflow", type=click.Path(exists=True, dir_okay=False), help="Change this workflow instead"
)
@click.option("--out", required=True, type=click.Path(file_okay=False), help="A new folder")
@click.option(
    "--part",
    "parts",
    multiple=True,
    type=click.Choice(["description", "sections", "rules"]),
    help="What to change. Repeat for several; the default is all",
)
@click.option("--limit", type=click.IntRange(1, 50), default=5, show_default=True, help="Per part")
@skills_dir_option
@json_option
@click.pass_context
def optimize_propose(ctx, skill, workflow, out, parts, limit, skills_dir, as_json):
    """Write copies of SKILL with one change each. Calls no model.

    Text about safety, secrets or approval is never left out.
    """
    from .candidates import PARTS, CandidateError, write_skill_candidates, write_workflow_candidates
    from .workflow import WorkflowError

    if bool(skill) == bool(workflow):
        raise fail("Give either a skill or --workflow.")
    try:
        if workflow:
            made = write_workflow_candidates(Path(workflow), Path(out))
        else:
            made = write_skill_candidates(
                _skills_dir(ctx.obj["cfg"], skills_dir),
                skill,
                Path(out),
                parts=parts or PARTS,
                limit=limit,
            )
    except (CandidateError, WorkflowError, ValueError) as exc:
        raise fail(str(exc)) from exc
    if as_json:
        show(made)
        return
    for row in made:
        size = f"{row['calls']} calls" if workflow else f"{row['tokens_saved']} tokens less"
        click.echo(f"{row['path']}\n  {row['change']} ({size})")
    if not made:
        click.echo("Nothing to propose.")
    elif workflow:
        click.echo("Run each one, then see `measure runs` for the cost per finished run.")
    else:
        click.echo(
            "Test one with: youcisla-swarm compare TASKS --candidate FOLDER --max-cost-usd N"
        )


@optimize_group.command("routes")
@click.argument("candidate", type=click.Path(exists=True, file_okay=False))
@click.option(
    "--prompts",
    required=True,
    multiple=True,
    type=click.Path(exists=True, dir_okay=False),
    help="JSON lines with id, prompt and acceptable (a list, empty for no skill)",
)
@skills_dir_option
@json_option
@click.pass_context
def optimize_routes(ctx, candidate, prompts, skills_dir, as_json):
    """Check which prompts find the right skill before and after. Calls no model."""
    from .candidates import CandidateError, compare_routes, load_prompts

    try:
        report = compare_routes(
            _skills_dir(ctx.obj["cfg"], skills_dir),
            Path(candidate),
            load_prompts([Path(path) for path in prompts]),
        )
    except CandidateError as exc:
        raise fail(str(exc)) from exc
    if as_json:
        show(report)
        return
    click.echo(
        f"Right for {report['right_before']} of {report['prompts']} prompts before, "
        f"{report['right_after']} after"
    )
    for title in ("fixed", "broken"):
        for row in report[title]:
            before, after = (row[key] or "no skill" for key in ("before", "after"))
            click.echo(f"  {title} {row['id']}: {before} -> {after}")


@optimize_group.command("tasks")
@click.option("--out", required=True, type=click.Path(dir_okay=False), help="A new file")
@click.option("--skill", "skill_id", default=None, help="Only runs of one skill")
@click.option("--limit", type=click.IntRange(1, 1000), default=50, show_default=True)
def optimize_tasks(out, skill_id, limit):
    """Copy your own prompts into a task file, with secrets and contacts removed."""
    import json

    from .studies import tasks_from_log

    tasks, skipped = tasks_from_log(_database(), skill_id=skill_id, limit=limit)
    if skipped:
        click.echo(f"{skipped} prompt(s) skipped: they still looked like they hold a secret.")
    if not tasks:
        click.echo("No usable runs in the log.")
        return
    try:
        handle = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise fail(f"{out} already exists") from exc
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        file.write(json.dumps(tasks, indent=2, ensure_ascii=False) + "\n")
    click.echo(f"Wrote {len(tasks)} task(s) to {out}")
    click.echo(
        "Read every line before you share it: names of people and companies are not found.\n"
        "Then fill in `expect` for each task. See docs/measurement.md."
    )


@optimize_group.command("history")
@click.option(
    "--artifact-dir", type=click.Path(file_okay=False), default=str(_ARTIFACTS), show_default=True
)
@json_option
def optimize_history(artifact_dir, as_json):
    """List every verdict, the rejected ones too, and every change made."""
    from .adoption import log, verdicts

    report = {"verdicts": verdicts(Path(artifact_dir)), "changes": log(_history())}
    if as_json:
        show(report)
        return
    for row in report["verdicts"]:
        skills = ", ".join(row["skills"])
        click.echo(f"{row['verdict']:<13} {row.get('candidate', '')}  {skills}")
        click.echo(f"  {'; '.join(row['reasons'])}\n  {row['path']}")
    for row in report["changes"]:
        click.echo(
            f"{row['time'][:19]} {row['action']} {row['skill']}: "
            f"{row['before'][:12]} -> {row['after'][:12]}"
        )
    if not report["verdicts"] and not report["changes"]:
        click.echo("No verdicts and no changes.")


def _after_change(cfg: Config, skills_dir: Path, entry: dict[str, Any]) -> None:
    from .indexer import build_index, invalidate_cache, write_index

    click.echo(f"{entry['skill']}: {entry['before'][:12]} -> {entry['after'][:12]}")
    click.echo(f"The replaced text is in {entry['saved']}")
    installed = Path(cfg.core.skills_dir).expanduser()
    if skills_dir.resolve() == installed.resolve():
        write_index(build_index(installed), Path(cfg.core.index_path).expanduser())
        invalidate_cache()
        if cfg.core.attest_strict:
            click.echo("attest_strict is on: run `youcisla-swarm attest` to sign the new text.")


@optimize_group.command("adopt")
@click.argument("skill")
@click.argument("verdict", type=click.Path(exists=True, dir_okay=False))
@click.option("--yes", is_flag=True, help="Skip the question")
@skills_dir_option
@click.pass_context
def optimize_adopt(ctx, skill, verdict, yes, skills_dir):
    """Use the tested text of SKILL. VERDICT must be an ACCEPT for both exact texts."""
    from .adoption import AdoptionError, adopt

    cfg = ctx.obj["cfg"]
    target = _skills_dir(cfg, skills_dir)
    if not yes:
        click.confirm(f"Replace {skill} in {target}?", abort=True)
    try:
        entry = adopt(skill, Path(verdict), target, _history())
    except AdoptionError as exc:
        raise fail(str(exc), "conflict") from exc
    _after_change(cfg, target, entry)


@optimize_group.command("restore")
@click.argument("skill")
@click.option("--version", default=None, help="Start of a hash from `optimize history`")
@skills_dir_option
@click.pass_context
def optimize_restore(ctx, skill, version, skills_dir):
    """Put back the text that SKILL had before the last change."""
    from .adoption import AdoptionError, restore

    cfg = ctx.obj["cfg"]
    target = _skills_dir(cfg, skills_dir)
    try:
        entry = restore(skill, target, _history(), version)
    except AdoptionError as exc:
        raise fail(str(exc), "not_found") from exc
    _after_change(cfg, target, entry)


def register(cli: click.Group) -> None:
    cli.add_command(measure_group)
    cli.add_command(optimize_group)
