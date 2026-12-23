"""Commands for runs that follow the task: `strategy`, and more of `workflow`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import click

from .commands import _database, _index, fail, json_option, show, workflow_group


def describe_decision(decision: dict[str, Any]) -> str:
    """One line about the settings that a run used."""
    parts = [f"{decision['strategy']}, {decision['complexity']}, risk {decision['risk']}"]
    parts.append(f"model {decision['model']}")
    if decision.get("effort"):
        parts.append(f"effort {decision['effort']}")
    if decision.get("check"):
        parts.append("checked")
    if decision.get("answers"):
        parts.append(f"answered twice, kept answer {decision['kept']}")
    return "Adaptive: " + "; ".join(parts)


@click.group("strategy")
def strategy_group():
    """How `run` adapts to a task when [adaptive] is on. Calls no model."""


@strategy_group.command("show")
@click.argument("prompt")
@click.option("--model", default=None, help="The model you would pass to `run`")
@json_option
@click.pass_context
def strategy_show(ctx, prompt, model, as_json):
    """Show the model, effort and checks that PROMPT would get."""
    from .adaptive import decide

    cfg = ctx.obj["cfg"]
    decision = decide(prompt, cfg, model=model, db_path=_database()).to_dict()
    if as_json:
        show({"enabled": cfg.adaptive.enabled, **decision})
        return
    click.echo(describe_decision(decision))
    click.echo(f"Skill text: {'the best match' if decision['use_skill'] else 'only if named'}")
    if decision["plan_first"]:
        click.echo("Asks for a plan before the work.")
    for question in decision["questions"]:
        click.echo(f"Would ask: {question}")
    if decision["over_budget"]:
        click.echo(f"Would ask first: {decision['over_budget']}")
    if decision["reasons"]:
        click.echo(f"Because: {'; '.join(decision['reasons'])}")
    if not cfg.adaptive.enabled:
        click.echo("Not in use. Set `enabled = true` under [adaptive] in config.toml.")


@strategy_group.command("results")
@json_option
def strategy_results(as_json):
    """Show how adaptive runs were rated, per kind of task and model."""
    from .adaptive import results

    rows = results(_database())
    if as_json:
        show(rows)
        return
    for row in rows:
        unknown = f" + {row['unknown_cost']} without a price" if row["unknown_cost"] else ""
        click.echo(
            f"{row['complexity']:<9} {row['model']:<28} {row['runs']:>4} runs  "
            f"{row['good']} of {row['rated']} rated good  ${row['cost_usd']:.4f}{unknown}"
        )
    if not rows:
        click.echo("No adaptive runs yet.")
    else:
        click.echo("Rated means scored by --judge or an automatic check, or by `feedback`.")


@workflow_group.command("templates")
def workflow_templates():
    """List the forms that `workflow draft` can use."""
    from .templates import TEMPLATES

    for name, template in TEMPLATES.items():
        click.echo(f"{name:<16} {template['about']}")


@workflow_group.command("draft")
@click.argument("task")
@click.option("--template", default=None, help="A form from `workflow templates`, or your own file")
@click.option("--max-cost-usd", type=click.FloatRange(min=0), default=0.0, help="Limit for the run")
@click.option("--output", type=click.Path(dir_okay=False), help="Write here instead of printing")
@click.pass_context
def workflow_draft(ctx, task, template, max_cost_usd, output):
    """Build a workflow file for TASK. Calls no model and runs nothing.

    Your own file is a workflow with {{task}} where the task goes.
    """
    from .templates import draft
    from .workflow import WorkflowError

    cfg = ctx.obj["cfg"]
    try:
        raw, notes = draft(task, cfg, _index(cfg), template=template, max_cost_usd=max_cost_usd)
    except (WorkflowError, OSError) as exc:
        raise fail(str(exc)) from exc
    text = json.dumps(raw, indent=2, ensure_ascii=False) + "\n"
    if output:
        path = Path(output)
        if path.exists():
            raise fail(f"{path} exists. Choose another name.", "conflict")
        path.write_text(text, encoding="utf-8")
        click.echo(f"Wrote {path}. Read it, then: youcisla-swarm workflow run {path}")
    else:
        click.echo(text, nl=False)
    for note in notes:
        click.echo(f"  {note}", err=True)


@workflow_group.command("changes")
@click.argument("run_id")
@click.argument("file", type=click.Path(exists=True, dir_okay=False))
@json_option
def workflow_changes(run_id, file, as_json):
    """Compare FILE with the version that RUN_ID used, and find old answers."""
    from .workflow import WorkflowError, changes, get_run, load

    try:
        found = changes(load(Path(file)), get_run(_database(), run_id))
    except WorkflowError as exc:
        raise fail(str(exc)) from exc
    if as_json:
        show(found)
        return
    for name, steps in found.items():
        click.echo(f"{name:<9} {', '.join(steps) or '-'}")
    if found["reusable"]:
        click.echo(f"Keep the reusable answers with: workflow run {file} --reuse {run_id}")


def register(cli: click.Group) -> None:
    cli.add_command(strategy_group)
