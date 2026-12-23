"""The `code` commands: where a name is defined and used, and what a file holds."""

from __future__ import annotations

from pathlib import Path

import click

_project = click.option(
    "--path", "root", type=click.Path(exists=True, file_okay=False), default=".", help="Project"
)
_limit = click.option(
    "--max-tokens", type=click.IntRange(100, 20_000), default=1500, show_default=True
)


def _answer(action: str, query: str, root: str, max_tokens: int) -> None:
    from .codesearch import SearchRefused
    from .commands import fail
    from .project_tools import code_answer

    try:
        click.echo(code_answer(Path(root).resolve(), action, query, max_tokens))
    except SearchRefused as exc:
        raise fail(str(exc)) from exc


@click.group("code")
def code_group():
    """Find names in a project's code. Matches by name, not by type."""


@code_group.command("find")
@click.argument("name")
@click.option("--source", is_flag=True, help="Print the code of the best match")
@_project
@_limit
def code_find(name, source, root, max_tokens):
    """Show where NAME is defined. `Class.method` works too."""
    _answer("source" if source else "find", name, root, max_tokens)


@code_group.command("uses")
@click.argument("name")
@_project
@_limit
def code_uses(name, root, max_tokens):
    """Show where NAME is used. Comments and strings do not count."""
    _answer("uses", name, root, max_tokens)


@code_group.command("outline")
@click.argument("file")
@_project
@_limit
def code_outline(file, root, max_tokens):
    """List what FILE defines, with line numbers."""
    _answer("outline", file, root, max_tokens)
