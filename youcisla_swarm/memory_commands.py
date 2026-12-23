"""The `memory` commands. Modules are imported inside each command."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import click

from .commands import _database, fail, json_option, show


@click.group("memory")
def memory_group():
    """Short project notes that you approve before they are used."""


def _note_line(note: dict[str, Any]) -> str:
    where = "every project" if note["project_id"] == "*" else "this project"
    state = "expired" if note["expired"] else note["state"]
    return f"{note['id']:>4}  {state:<9} {note['confidence']:.2f}  {note['text']}  [{where}]"


def _describe(relation: str, note: dict[str, Any]) -> str:
    words = "says nearly the same" if relation == "same" else "may contradict this"
    return f"Note {note['id']} ({note['state']}) {words}: {note['text']}"


def _enabled(ctx: click.Context) -> Any:
    cfg = ctx.obj["cfg"].memory
    if not cfg.enabled:
        raise fail("Memory is off. Set `enabled = true` under [memory] in config.toml.")
    return cfg


def _audit(ctx: click.Context, event: str, note_id: int | None = None, **detail: Any) -> None:
    if ctx.obj["cfg"].scope.audit:
        from .audit_log import append

        append(_database(), "memory", {"event": event, "note": note_id, **detail})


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

    cfg = _enabled(ctx)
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
    for relation, other in memory.related(_database(), _project(), text, skip=(note["id"],)):
        click.echo(_describe(relation, other))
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
    """Print one note with its outcomes and what it said before."""
    from . import memory

    try:
        show(memory.get(_database(), note_id))
    except memory.MemoryRefused as exc:
        raise fail(str(exc), "not_found") from exc


@memory_group.command("approve")
@click.argument("note_id", type=int)
@click.option("--all-projects", is_flag=True, help="Use the note in every project")
@click.option("--replace", "replaces", type=int, help="Retire this note, which said otherwise")
@click.option("--keep-both", is_flag=True, help="Approve although another note seems to disagree")
@click.pass_context
def memory_approve(ctx, note_id, all_projects, replaces, keep_both):
    """Allow a note to be added to prompts."""
    from . import memory

    try:
        note = memory.approve(
            _database(),
            note_id,
            for_all_projects=all_projects,
            replaces=replaces,
            keep_both=keep_both,
        )
    except memory.MemoryRefused as exc:
        raise fail(str(exc)) from exc
    detail = {"replaces": replaces} if replaces is not None else {}
    _audit(ctx, "approved", note_id, shared=all_projects, **detail)
    click.echo(_note_line(note))


@memory_group.command("reject")
@click.argument("note_id", type=int)
@click.pass_context
def memory_reject(ctx, note_id):
    """Refuse a note, and do not propose it again."""
    from . import memory

    try:
        note = memory.reject(_database(), note_id)
    except memory.MemoryRefused as exc:
        raise fail(str(exc)) from exc
    _audit(ctx, "rejected", note_id)
    click.echo(_note_line(note))


@memory_group.command("edit")
@click.argument("note_id", type=int)
@click.argument("text")
@click.pass_context
def memory_edit(ctx, note_id, text):
    """Change the TEXT of a note. It needs your approval again."""
    from . import memory

    _enabled(ctx)
    try:
        note = memory.edit(_database(), note_id, text)
    except memory.MemoryRefused as exc:
        raise fail(str(exc)) from exc
    _audit(ctx, "edited", note_id)
    click.echo(_note_line(note))


@memory_group.command("merge")
@click.argument("keep", type=int)
@click.argument("other", type=int)
@click.option("--text", default=None, help="New wording. It needs your approval again")
@click.pass_context
def memory_merge(ctx, keep, other, text):
    """Join note OTHER into note KEEP."""
    from . import memory

    _enabled(ctx)
    try:
        note = memory.merge(_database(), keep, other, text=text)
    except memory.MemoryRefused as exc:
        raise fail(str(exc)) from exc
    _audit(ctx, "merged", keep, other=other)
    click.echo(_note_line(note))


@memory_group.command("undo")
@click.argument("note_id", type=int)
@click.pass_context
def memory_undo(ctx, note_id):
    """Take back the last change of a note. Repeat it to go further back."""
    from . import memory

    try:
        action, note = memory.undo(_database(), note_id)
    except memory.MemoryRefused as exc:
        raise fail(str(exc)) from exc
    _audit(ctx, "undone", note_id, action=action)
    click.echo(f"Undone: {action}")
    click.echo(_note_line(note))


@memory_group.command("outcome")
@click.argument("note_id", type=int)
@click.argument("result", type=click.Choice(["success", "failure", "correction"]))
@click.option("--event", required=True, help="What showed it, such as a run id. Counted once")
@click.option(
    "--basis",
    type=click.Choice(["check", "person", "judge", "self"]),
    default="person",
    show_default=True,
    help="Who saw it: a check that ran, you, a judge model, or the model itself",
)
@click.option("--reason", default="")
def memory_outcome(note_id, result, event, basis, reason):
    """Raise or lower confidence. A correction retires the note."""
    from . import memory

    try:
        note = memory.record_outcome(
            _database(), note_id, result, event_key=event, reason=reason, basis=basis
        )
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


# ----- proposals, checks and summaries -----

session_option = click.option(
    "--from",
    "paths",
    type=click.Path(exists=True, path_type=Path),
    multiple=True,
    help="A session file of your coding tool, or a folder with them. Repeatable",
)


def _sessions(paths: tuple[Path, ...]) -> list[Any]:
    from .transcripts import TranscriptError, read_all

    try:
        return read_all(paths)
    except TranscriptError as exc:
        raise fail(str(exc)) from exc


@memory_group.command("propose")
@session_option
@click.option("--save", is_flag=True, help="Store them, still waiting for your approval")
@json_option
@click.pass_context
def memory_propose(ctx, paths, save, as_json):
    """Suggest notes from recorded runs, or from session files.

    Finds rules and corrections you wrote, requests you repeated, commands that
    needed another form, and results that repeat. Calls no model.
    """
    from . import lessons, memory

    cfg = _enabled(ctx) if save else None
    project = _project()
    notes = memory.list_notes(_database(), project)
    found = (
        lessons.from_sessions(_sessions(paths))
        if paths
        else lessons.from_history(_database(), project)
    )
    proposals = lessons.fresh(found, notes)
    if cfg is not None:
        fields = ("text", "kind", "source", "evidence")
        for proposal in proposals:
            values = {name: proposal[name] for name in fields}
            note = memory.add(_database(), project, ttl_days=cfg.ttl_days, **values)
            proposal["id"] = note["id"]
    if as_json:
        show(proposals)
        return
    for proposal in proposals:
        number = f"{proposal['id']:>4}  " if save else "- "
        click.echo(f"{number}{proposal['text']}")
        click.echo(f"      {proposal['source']}: {proposal['evidence']}")
        for clash in proposal["conflicts_with"]:
            click.echo(f"      may contradict note {clash}")
    if not proposals:
        click.echo("Nothing new to propose.")
    elif save:
        click.echo("Approve or refuse each one: youcisla-swarm memory approve ID, or reject ID")
    else:
        click.echo("Nothing was stored. Add --save to keep these for approval.")


@memory_group.command("check")
@json_option
def memory_check(as_json):
    """Find notes that repeat or contradict each other, or name missing files.

    Run it in the main folder of the project. It changes nothing.
    """
    from . import lessons, memory

    problems = lessons.check(memory.list_notes(_database(), _project()), Path.cwd())
    if as_json:
        show(problems)
        return
    for problem in problems:
        click.echo(problem)
    if not problems:
        click.echo("No problems found.")


@memory_group.command("summary")
@session_option
@click.option("--days", type=click.IntRange(1, 365), default=1, show_default=True)
def memory_summary(paths, days):
    """Summarise recorded runs, or session files, without a model."""
    from . import lessons, transcripts

    if not paths:
        click.echo(lessons.recorded_summary(_database(), _project(), days))
        return
    for session in _sessions(paths):
        rules = list(dict.fromkeys(text for text, _, _ in lessons.rules_in(session)))
        click.echo(transcripts.summary(session, rules) + "\n")


# ----- moving notes -----


@memory_group.command("export")
@click.option("--all-projects", is_flag=True)
@click.option("--out", type=click.Path(dir_okay=False, path_type=Path), help="Write a file")
def memory_export(all_projects, out):
    """Print the notes as JSON."""
    from . import memory

    data = memory.export_notes(_database(), None if all_projects else _project())
    if out is None:
        show(data)
        return
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    try:
        with out.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    except FileExistsError as exc:
        raise fail(f"{out} already exists", "conflict") from exc
    except OSError as exc:
        raise fail(f"cannot write {out}: {exc.strerror}") from exc
    click.echo(f"Wrote {len(data['notes'])} note(s) to {out}")


@memory_group.command("import")
@click.argument("file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.pass_context
def memory_import(ctx, file):
    """Add the notes of FILE to this project. Each one needs your approval."""
    from . import memory

    cfg = _enabled(ctx)
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        result = memory.import_notes(_database(), _project(), data, ttl_days=cfg.ttl_days)
    except memory.MemoryRefused as exc:
        raise fail(str(exc)) from exc
    except (OSError, ValueError) as exc:
        raise fail(f"{file} is not valid JSON") from exc
    _audit(ctx, "imported", count=len(result["added"]))
    click.echo(f"Added {len(result['added'])}, skipped {len(result['skipped'])}.")
    for reason in result["refused"]:
        click.echo(f"Refused {reason}")


@memory_group.command("draft-skill")
@click.argument("name")
@click.option("--when", required=True, help="Completes the sentence: Use when ...")
@click.option("--note", "note_ids", type=int, multiple=True, help="Only this note. Repeatable")
@click.option(
    "--out",
    type=click.Path(file_okay=False, path_type=Path),
    default=Path(".youcisla-swarm-drafts"),
    show_default=True,
)
@click.pass_context
def memory_draft_skill(ctx, name, when, note_ids, out):
    """Start a skill from approved notes. You finish and install it yourself."""
    from . import lessons, memory

    core, layers = ctx.obj["cfg"].core, ctx.obj["cfg"].layers
    used = [core.skills_dir, layers.user_skills_dir, ".youcisla-swarm/skills"]
    target = out.expanduser().resolve()
    for folder in filter(None, used):
        if target.is_relative_to(Path(folder).expanduser().resolve()):
            raise fail("That folder holds skills in use. Choose another one for a draft.")
    try:
        if note_ids:
            notes = [memory.get(_database(), note_id) for note_id in dict.fromkeys(note_ids)]
        else:
            notes = [
                note
                for note in memory.list_notes(_database(), _project())
                if note["state"] == "active" and not note["expired"]
            ]
        path = lessons.draft_skill(notes, name, when, target)
    except memory.MemoryRefused as exc:
        raise fail(str(exc)) from exc
    except OSError as exc:
        raise fail(f"cannot write the draft: {exc.strerror}") from exc
    click.echo(f"Wrote {path}")
    click.echo("It is a draft. Replace the TODO lines before you use it.")
