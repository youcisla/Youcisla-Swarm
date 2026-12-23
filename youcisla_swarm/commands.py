"""Commands added in 0.8, registered on the main CLI by `register`.

Modules are imported inside each command, so `--help` stays fast.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

import click

from . import errors

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .config import Config


def fail(message: str, kind: str = "invalid_request") -> click.ClickException:
    from .cli import CliFailure

    return CliFailure(message, exit_code=errors.exit_code_for(kind), failure_kind=kind)


def show(data: Any) -> None:
    click.echo(json.dumps(data, indent=2, ensure_ascii=False))


json_option = click.option("--json", "as_json", is_flag=True, help="Machine-readable output")


def _database() -> Path:
    from .config import LOG_DB_PATH

    return LOG_DB_PATH


def _index(cfg: Config) -> Any:
    from .layers import load_index

    index = load_index(cfg, Path.cwd(), stale_ok=True)
    if index is None:
        raise fail("No skill index. Run `youcisla-swarm index` first.", "index_missing")
    return index


def run_context(cfg: Config, prompt: str, with_map: bool) -> str | None:
    """Approved memory and, on request, a repository map for one run."""
    parts = []
    if cfg.memory.enabled:
        from . import memory
        from .logging_db import current_project_id

        notes = memory.relevant(
            _database(),
            current_project_id(None),
            prompt,
            max_tokens=cfg.memory.max_tokens,
            min_confidence=cfg.memory.min_confidence,
        )
        if notes:
            ids = ", ".join(str(note["id"]) for note in notes)
            click.echo(f"Using memory notes: {ids}", err=True)
            parts.append("Notes from earlier work:\n" + memory.as_context(notes))
    if with_map:
        from .context import repo_map

        if found := repo_map(Path.cwd(), prompt):
            parts.append("Files and symbols (line numbers in brackets):\n" + found)
    return "\n\n".join(parts) or None


def explain_plan(
    cfg: Config, prompt: str, compose: bool, max_tokens: int, ranked: list, files: Sequence[str]
) -> dict:
    """The local part of `plan --explain` and `plan --compose`."""
    from .assessment import STRATEGIES, assess, clarifying_questions
    from .composition import compose as pick
    from .logging_db import get_skill_weights
    from .models import PlanResult
    from .planner import rank_skills

    found = assess(prompt, other_languages=cfg.planner.other_languages)
    index = _index(cfg)
    why: dict[str, list[str]] = {}
    rank_skills(
        prompt, index, cfg.planner, weights=get_skill_weights(_database()), files=files, why=why
    )
    report: dict[str, Any] = {
        "assessment": {**found.to_dict(), "advice": STRATEGIES[found.strategy]},
        "questions": clarifying_questions(prompt, found) if found.strategy == "clarify" else (),
        "reasons": why,
    }
    if compose:
        known = {skill.id for skill in index.skills}
        results = [PlanResult(**row) for row in ranked if row["skill_id"] in known]
        report["composition"] = pick(prompt, index, results, max_tokens=max_tokens)
    return report


def print_explanation(report: dict[str, Any], *, explain: bool) -> None:
    if explain:
        found = report["assessment"]
        click.echo(
            f"Task: {found['intent']}, {found['complexity']}, "
            f"uncertainty {found['uncertainty']}, risk {found['risk']}"
        )
        click.echo(f"Advice: {found['advice']}")
        for question in report["questions"]:
            click.echo(f"  - {question}")
        if found["review"]:
            click.echo("Have the result checked separately.")
        if found["reasons"]:
            click.echo(f"Because: {'; '.join(found['reasons'])}")
    if "composition" in report:
        chosen = report["composition"]
        click.echo(f"Load: {', '.join(chosen['skills']) or 'nothing'} ({chosen['tokens']} tokens)")
        for skill_id, reason in chosen["skipped"].items():
            click.echo(f"  not {skill_id}: {reason}")


# ----- setup and catalog -----


@click.command("migrate")
@click.option("--dry-run", is_flag=True, help="Show the steps without changing anything")
def cmd_migrate(dry_run):
    """Move settings and history from the old Agent Foundry folder."""
    from .config import Config
    from .indexer import build_index, invalidate_cache, write_index
    from .paths import MigrationError, legacy_dir, migrate, new_dir

    try:
        steps = migrate(dry_run=dry_run)
    except MigrationError as exc:
        raise fail(str(exc), "conflict") from exc
    if not steps:
        click.echo(f"Nothing to move: {legacy_dir()} does not exist.")
        return
    if not dry_run:
        cfg = Config.load(new_dir() / "config.toml")
        skills = Path(cfg.core.skills_dir).expanduser()
        if skills.is_dir():
            write_index(build_index(skills), Path(cfg.core.index_path).expanduser())
            invalidate_cache()
    click.echo("Would do:" if dry_run else "Done:")
    for step in steps:
        click.echo(f"  {step}")


@click.command("layers")
@json_option
@click.pass_context
def cmd_layers(ctx, as_json):
    """Show where skills come from, and which ones were replaced or refused."""
    from .composition import problems
    from .layers import describe

    cfg = ctx.obj["cfg"]
    report = describe(cfg, Path.cwd())
    report["messages"] += problems(_index(cfg))
    if as_json:
        show(report)
        return
    for layer in report["layers"]:
        click.echo(f"{layer['name']:<10} {layer['path']}")
    click.echo(f"{report['skills']} skills in use")
    if report["attested_only"]:
        click.echo("attest_strict is on, so only the installed skills are used.")
    for message in report["messages"]:
        click.echo(f"  {message}")


@click.command("hosts")
@click.argument("name", required=False)
@json_option
def cmd_hosts(name, as_json):
    """Show what the installer provides for each coding tool."""
    from .capabilities import FEATURES, HOSTS, host

    if name and name not in HOSTS:
        raise fail(f"unknown host {name!r}. Known: {', '.join(HOSTS)}", "not_found")
    rows = [host(known) for known in ([name] if name else HOSTS)]
    if as_json:
        show(rows)
        return
    for row in rows:
        provided = [
            f"{feature} ({row['features'][feature]})"
            for feature in FEATURES
            if row["features"][feature] != "not provided"
        ]
        click.echo(f"{row['host']:<15} {', '.join(provided)}")
        if name and row["note"]:
            click.echo(f"  {row['note']}")
    click.echo(
        "\nTested: that the installer writes these files. Not tested: that each tool loads them."
    )


# ----- context -----


@click.command("repo-map")
@click.argument("query", default="")
@click.option("--max-tokens", type=click.IntRange(100, 100_000), default=1500, show_default=True)
@click.option("--path", "root", type=click.Path(exists=True, file_okay=False), default=".")
def cmd_repo_map(query, max_tokens, root):
    """List the files and symbols that match QUERY, within a token limit."""
    from .context import repo_map

    found = repo_map(Path(root).resolve(), query, max_tokens)
    click.echo(found or "No matching files.")


@click.command("overhead")
@json_option
@click.pass_context
def cmd_overhead(ctx, as_json):
    """Estimate the tokens that skills and MCP tools add to a session."""
    from .context import overhead

    index = _index(ctx.obj["cfg"])
    report = overhead(index.skills, index.skill_paths)
    if as_json:
        show(report)
        return
    for name, value in report.items():
        click.echo(f"{name.replace('_', ' '):<24} {value}")
    click.echo("Token counts are estimates (four characters per token).")


# ----- memory -----


@click.group("memory")
def memory_group():
    """Short project notes that you approve before they are used."""


def _note_line(note: dict[str, Any]) -> str:
    where = "every project" if note["project_id"] == "*" else "this project"
    state = "expired" if note["expired"] else note["state"]
    return f"{note['id']:>4}  {state:<9} {note['confidence']:.2f}  {note['text']}  [{where}]"


def _project() -> str:
    from .logging_db import current_project_id

    return current_project_id(None)


@memory_group.command("add")
@click.argument("text")
@click.option("--source", required=True, help="Where this comes from")
@click.option("--evidence", default="", help="A file, commit or run that shows it")
@click.option(
    "--kind",
    type=click.Choice(["fact", "preference", "procedure"]),
    default="fact",
    show_default=True,
)
@click.pass_context
def memory_add(ctx, text, source, evidence, kind):
    """Store a note. It is not used until you approve it."""
    from . import memory

    cfg = ctx.obj["cfg"].memory
    if not cfg.enabled:
        raise fail("Memory is off. Set `enabled = true` under [memory] in config.toml.")
    try:
        note = memory.add(
            _database(),
            _project(),
            text,
            kind=kind,
            source=source,
            evidence=evidence,
            ttl_days=cfg.ttl_days,
        )
    except memory.MemoryRefused as exc:
        raise fail(str(exc)) from exc
    click.echo(_note_line(note))
    if note["state"] == "candidate":
        click.echo(f"Approve it with: youcisla-swarm memory approve {note['id']}")


@memory_group.command("list")
@click.option("--all-projects", is_flag=True)
@json_option
def memory_list(all_projects, as_json):
    """List the notes of this project and the shared ones."""
    from . import memory

    notes = memory.list_notes(_database(), None if all_projects else _project())
    if as_json:
        show(notes)
        return
    for note in notes:
        click.echo(_note_line(note))
    if not notes:
        click.echo("No notes.")


@memory_group.command("show")
@click.argument("note_id", type=int)
def memory_show(note_id):
    """Print one note with its history."""
    from . import memory

    try:
        show(memory.get(_database(), note_id))
    except memory.MemoryRefused as exc:
        raise fail(str(exc), "not_found") from exc


@memory_group.command("approve")
@click.argument("note_id", type=int)
@click.option("--all-projects", is_flag=True, help="Use the note in every project")
@click.pass_context
def memory_approve(ctx, note_id, all_projects):
    """Allow a note to be added to prompts."""
    from . import memory

    try:
        note = memory.approve(_database(), note_id, for_all_projects=all_projects)
    except memory.MemoryRefused as exc:
        raise fail(str(exc)) from exc
    if ctx.obj["cfg"].scope.audit:
        from .audit_log import append

        append(
            _database(), "memory", {"event": "approved", "note": note_id, "shared": all_projects}
        )
    click.echo(_note_line(note))


@memory_group.command("outcome")
@click.argument("note_id", type=int)
@click.argument("result", type=click.Choice(["success", "failure", "correction"]))
@click.option("--event", required=True, help="What showed it, such as a run id. Counted once")
@click.option("--reason", default="")
def memory_outcome(note_id, result, event, reason):
    """Raise or lower confidence. A correction retires the note."""
    from . import memory

    try:
        note = memory.record_outcome(_database(), note_id, result, event_key=event, reason=reason)
    except memory.MemoryRefused as exc:
        raise fail(str(exc)) from exc
    click.echo(_note_line(note))


@memory_group.command("forget")
@click.argument("note_id", type=int, required=False)
@click.option("--project", is_flag=True, help="Delete every note of this project")
@click.option("--expired", is_flag=True, help="Delete every expired note")
@click.option("--yes", is_flag=True, help="Skip the question")
def memory_forget(note_id, project, expired, yes):
    """Delete notes for good."""
    from . import memory

    if sum([note_id is not None, project, expired]) != 1:
        raise fail("Give one note id, --project or --expired.")
    if project and not yes:
        click.confirm("Delete every note of this project?", abort=True)
    count = memory.forget(
        _database(), note_id, project_id=_project() if project else None, expired=expired
    )
    click.echo(f"Deleted {count} note(s).")


# ----- audit -----


@click.group("audit")
def audit_group():
    """The signed log of allowed and refused calls."""


@audit_group.command("verify")
@json_option
@click.pass_context
def audit_verify(ctx, as_json):
    """Check that no entry was changed, moved or removed from the middle."""
    from .audit_log import verify

    report = verify(_database())
    if as_json:
        show(report)
    elif report["ok"]:
        click.echo(f"OK: {report['entries']} entries, last signature {report['head'][:16]}")
        if not report["entries"] and not ctx.obj["cfg"].scope.audit:
            click.echo("Logging is off. Set `audit = true` under [scope] in config.toml.")
    else:
        click.echo(f"FAILED: {report['error']}", err=True)
    ctx.exit(0 if report["ok"] else 1)


@audit_group.command("export")
def audit_export():
    """Print every entry as one JSON object per line."""
    from .audit_log import entries

    for entry in entries(_database()):
        click.echo(json.dumps(entry, ensure_ascii=False))


# ----- workflows -----


@click.group("workflow")
def workflow_group():
    """Run several steps as one job that can be stopped and resumed."""


def _print_run(run: dict[str, Any]) -> None:
    from .workflow import next_step

    click.echo(f"{run['id']}  {run['name']}: {run['state']}")
    for step in run["steps"]:
        note = f"  {step['error']}" if step["error"] else ""
        click.echo(f"  {step['id']:<20} {step['state']:<10} {step['attempts']} call(s){note}")
    click.echo(f"  total {run['calls']} call(s), ${run['cost_usd']:.4f} known cost")
    if advice := next_step(run):
        click.echo(f"  next: {advice}")


def _run_workflow(
    cfg: Config, run_id: str, *, retry_unknown: bool = False, retry_failed: bool = False
) -> None:
    from .workflow import Runner, WorkflowError

    try:
        runner = Runner(run_id, cfg=cfg, db_path=_database(), index=_index(cfg))
        run = runner.run(retry_unknown=retry_unknown, retry_failed=retry_failed)
    except WorkflowError as exc:
        raise fail(str(exc)) from exc
    _print_run(run)
    if run["state"] == "done":
        click.echo(f"Read an answer with: youcisla-swarm workflow output {run_id} STEP", err=True)
    else:
        raise fail(f"workflow {run['state']}", "provider")


@workflow_group.command("validate")
@click.argument("file", type=click.Path(exists=True, dir_okay=False))
def workflow_validate(file):
    """Check FILE and show the order of its steps. Calls no model."""
    from .workflow import WorkflowError, load, outline

    try:
        show(outline(load(Path(file))))
    except WorkflowError as exc:
        raise fail(str(exc)) from exc


@workflow_group.command("run")
@click.argument("file", type=click.Path(exists=True, dir_okay=False))
@click.option("--reuse", default=None, help="Keep the answers of this run that are still valid")
@click.pass_context
def workflow_run(ctx, file, reuse):
    """Run FILE from the start. This calls the model for every step."""
    from .workflow import WorkflowError, create, get_run, load

    cfg = ctx.obj["cfg"]
    _index(cfg)
    try:
        earlier = get_run(_database(), reuse) if reuse else None
        run_id = create(_database(), load(Path(file)), reuse=earlier)
    except WorkflowError as exc:
        raise fail(str(exc)) from exc
    click.echo(f"run {run_id}", err=True)
    _run_workflow(cfg, run_id)


@workflow_group.command("resume")
@click.argument("run_id")
@click.option(
    "--retry-unknown", is_flag=True, help="Repeat calls that may already have been paid for"
)
@click.option("--retry-failed", is_flag=True, help="Give failed steps one more try")
@click.pass_context
def workflow_resume(ctx, run_id, retry_unknown, retry_failed):
    """Continue a run that stopped. Finished steps are not repeated."""
    _run_workflow(ctx.obj["cfg"], run_id, retry_unknown=retry_unknown, retry_failed=retry_failed)


@workflow_group.command("status")
@click.argument("run_id", required=False)
@json_option
def workflow_status(run_id, as_json):
    """Show one run, or list the latest ones."""
    from .workflow import WorkflowError, get_run, list_runs

    try:
        data: Any = get_run(_database(), run_id) if run_id else list_runs(_database())
    except WorkflowError as exc:
        raise fail(str(exc), "not_found") from exc
    if as_json:
        show(data)
    elif run_id:
        _print_run(data)
    else:
        for run in data:
            click.echo(f"{run['id']}  {run['state']:<12} {run['created'][:19]}  {run['name']}")
        if not data:
            click.echo("No workflow runs.")


@workflow_group.command("output")
@click.argument("run_id")
@click.argument("step_id")
def workflow_output(run_id, step_id):
    """Print the answer of one step."""
    from .workflow import WorkflowError, get_run

    try:
        steps = {step["id"]: step for step in get_run(_database(), run_id)["steps"]}
    except WorkflowError as exc:
        raise fail(str(exc), "not_found") from exc
    if step_id not in steps:
        raise fail(f"no step {step_id!r}. Steps: {', '.join(steps)}", "not_found")
    click.echo(steps[step_id]["output"])


@workflow_group.command("cancel")
@click.argument("run_id")
def workflow_cancel(run_id):
    """Stop a run. A call that is under way still finishes."""
    from .workflow import WorkflowError, request_cancel

    try:
        click.echo(request_cancel(_database(), run_id))
    except WorkflowError as exc:
        raise fail(str(exc), "not_found") from exc


# ----- inspection and comparison -----


def _events(target: str) -> tuple[str, list[dict[str, Any]]]:
    from .workmap import execution_events, workflow_events

    if target.isdigit():
        from .logging_db import get_execution

        row = get_execution(_database(), int(target))
        if row is not None:
            return f"run {target}", execution_events(row)
    from .workflow import WorkflowError, get_run

    try:
        run = get_run(_database(), target)
    except WorkflowError as exc:
        raise fail(f"no run or workflow {target!r}", "not_found") from exc
    return f"workflow {target}: {run['name']}", workflow_events(run)


@click.command("trace")
@click.argument("run")
@click.option("--compare", "other", default=None, help="Show where another run first differs")
@click.option("--html", "html_path", type=click.Path(dir_okay=False), help="Write a page here")
@json_option
def cmd_trace(run, other, html_path, as_json):
    """Show what happened in RUN (an execution id or a workflow id)."""
    from .workmap import as_text, first_difference, write_html

    title, events = _events(run)
    if other is not None:
        difference = first_difference(events, _events(other)[1])
        click.echo(
            f"First difference: {difference}" if difference else "Same stations and results."
        )
        return
    if html_path:
        click.echo(f"Wrote {write_html(Path(html_path), title, events)}")
    elif as_json:
        show(events)
    else:
        click.echo(as_text(title, events))


@click.command("compare")
@click.argument("tasks", type=click.Path(exists=True, dir_okay=False))
@click.option(
    "--candidate",
    type=click.Path(exists=True, file_okay=False),
    help="Directory with the changed skill, as <skill>/SKILL.md",
)
@click.option("--control", is_flag=True, help="Compare the current skill with itself")
@click.option("--model", default=None)
@click.option("--repeats", type=click.IntRange(1, 20), default=1, show_default=True)
@click.option("--max-cost-usd", type=float, required=True, help="Stop before spending more")
@click.option("--quality-margin", type=click.FloatRange(0.01, 0.5), default=0.1, show_default=True)
@click.option("--min-saving", type=click.FloatRange(0.0, 0.9), default=0.05, show_default=True)
@click.option(
    "--skills-dir", type=click.Path(exists=True, file_okay=False), help="The current skills"
)
@json_option
@click.pass_context
def cmd_compare(
    ctx,
    tasks,
    candidate,
    control,
    model,
    repeats,
    max_cost_usd,
    quality_margin,
    min_saving,
    skills_dir,
    as_json,
):
    """Test a changed skill against the current one. This calls the model.

    Prints ACCEPT, REJECT or INCONCLUSIVE and never installs anything. Some
    tasks need `"split": "holdout"`. Do not look at those while you edit.
    """
    from .eval import NoSkillIndex
    from .optimize import compare

    if bool(candidate) == control:
        raise fail("Give either --candidate or --control.")
    try:
        result = compare(
            Path(tasks),
            Path(candidate) if candidate else None,
            quality_margin=quality_margin,
            min_saving=min_saving,
            cfg=ctx.obj["cfg"],
            model=model,
            db_path=_database(),
            repeats=repeats,
            max_cost_usd=max_cost_usd,
            skills_dir=Path(skills_dir) if skills_dir else None,
        )
    except (NoSkillIndex, ValueError) as exc:
        raise fail(str(exc)) from exc
    if as_json:
        show(result)
    else:
        click.echo(f"{result['verdict']}: {'; '.join(result['reasons'])}")
        for name, quality in result["quality"].items():
            if quality:
                click.echo(
                    f"  {name}: {quality['tasks']} tasks, pass-rate difference "
                    f"{quality['difference']:+.3f}, 95% {quality['interval_95']}"
                )
        if saving := result["saving"]:
            click.echo(
                f"  {saving['unit']} saved: {saving['saving']:+.1%}, 95% {saving['interval_95']}"
            )
        if result["run_reasons"]:
            click.echo(f"  evidence: {', '.join(result['run_reasons'])}")
    if control and not result["control_passed"]:
        raise fail("the control found a difference between identical skills", "conflict")


def register(cli: click.Group) -> None:
    for command in (
        cmd_migrate,
        cmd_layers,
        cmd_hosts,
        cmd_repo_map,
        cmd_overhead,
        memory_group,
        audit_group,
        workflow_group,
        cmd_trace,
        cmd_compare,
    ):
        cli.add_command(command)
    from . import adaptive_commands

    adaptive_commands.register(cli)
