"""The `setup` command: one page about this installation, and the choice of mode."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import click

from .commands import fail, json_option, show

MODES = {
    "skills-only": "your coding tool loads the skills. The runtime has no index yet",
    "assisted": "plans, notes and maps work. The runtime never calls a model",
    "managed": "the runtime may call a model, within the limits in config.toml",
}


@click.command("setup")
@click.option(
    "--mode",
    "chosen",
    type=click.Choice(["assisted", "managed"]),
    help="Turn the runtime's own model calls off or on",
)
@json_option
@click.pass_context
def cmd_setup(ctx, chosen, as_json):
    """Show what is installed and switched on, what clashes, and what to do next."""
    from .setup_report import ModeError, report, set_model_calls

    obj = ctx.obj or {}
    cfg = obj.get("cfg")
    if cfg is None:
        raise fail(f"The configuration cannot be read: {obj.get('config_error')}")
    if chosen:
        try:
            path = set_model_calls(cfg, chosen == "managed")
        except ModeError as exc:
            raise fail(str(exc), "conflict") from exc
        if as_json:
            show({"mode": chosen, "config": str(path)})
            return
        click.echo(f"Mode: {chosen}: {MODES[chosen]}")
        click.echo("Restart the daemon and your MCP client if they are running.")
        return
    found = report(cfg, Path.home(), Path.cwd())
    if as_json:
        show(found)
        return
    _print(found)


def _print(found: dict[str, Any]) -> None:
    click.echo(f"Mode: {found['mode']}: {MODES[found['mode']]}")
    click.echo("\nTools")
    for row in found["tools"]:
        if not row["skills"]:
            state = "found, skills not installed"
        else:
            version = f"from {row['version']}" if row["version"] else "from an unknown version"
            state = f"{row['skills']} skills {version}"
        click.echo(f"  {row['label']}: {state}")
    if not found["tools"]:
        click.echo("  none found")
    click.echo("\nClashes with other skills and plugins")
    for clash in found["clashes"]:
        names = ", ".join(clash["skills"][:5])
        more = len(clash["skills"]) - 5
        names += f" and {more} more" if more > 0 else ""
        if clash["kind"] == "twice":
            text = f"loads {names} twice, also from {clash['where']}. Keep only one"
        else:
            text = f"also reads another version of {names} in {clash['where']}"
        click.echo(f"  {clash['tool']} {text}")
    if not found["clashes"]:
        click.echo("  none")
    switches = found["switches"]
    click.echo(f"\nSwitched on: {', '.join(switches['on']) or 'nothing'}")
    click.echo(f"Switched off: {', '.join(switches['off']) or 'nothing'}")
    for key, value in switches["changed"].items():
        click.echo(f"Changed: {key} = {value}")
    task = found["first_task"]
    click.echo(f"\nFirst task: {task['prompt']}")
    click.echo(
        f"  {'works' if task['ok'] else 'does not work yet'}: {', '.join(task['found']) or 'no skill'}"
    )
    click.echo(f"\nNext: {found['next'] or 'nothing. Everything is set up.'}")


def register(cli: click.Group) -> None:
    cli.add_command(cmd_setup)
