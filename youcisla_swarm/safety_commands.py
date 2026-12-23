"""Commands for approvals, keys, trust, inspection and backups.

Modules are imported inside each command, so `--help` stays fast.
"""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import click

from .commands import fail, json_option, show


def _database() -> Path:
    from .config import LOG_DB_PATH

    return LOG_DB_PATH


def _at_terminal() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _ask_person(question: str) -> None:
    """Continue only after a yes typed at a terminal."""
    if not _at_terminal():
        raise fail("A person has to do this in a terminal. There is no option to skip it.")
    click.confirm(question, abort=True)


def _audit(ctx: click.Context, kind: str, detail: dict[str, Any]) -> None:
    if ctx.obj["cfg"].scope.audit:
        from .audit_log import append

        append(_database(), kind, detail)


def _who() -> str:
    import getpass

    try:
        return f"{getpass.getuser()} at a terminal"
    except (OSError, KeyError, ImportError):
        return "a person at a terminal"


def _time(value: float) -> str:
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


# ----- approvals -----


@click.group("approvals")
def approvals_group():
    """Answers to the actions that the gate asks about."""


_kind = click.option(
    "--kind",
    type=click.Choice(["shell", "file_write", "text", "network"]),
    default="shell",
    show_default=True,
)
_workspace = click.option(
    "--workspace",
    type=click.Path(exists=True, file_okay=False),
    default=".",
    help="Folder the action runs in",
)
_minutes = click.option(
    "--minutes", type=click.IntRange(1, 10080), default=15, show_default=True, help="Valid for"
)


def _answer(
    ctx: click.Context,
    value: str,
    kind: Any,
    workspace: str,
    *,
    verdict: str,
    reason: str,
    minutes: int,
    uses: int = 1,
) -> None:
    from .approvals import ApprovalRefused, record
    from .policy import PolicyAction
    from .scope import gated

    action = PolicyAction(kind, value, {"workspace": workspace})
    scope = replace(ctx.obj["cfg"].scope, audit=False)  # only the answer is logged
    decision = gated(scope, action, None, use_answers=False)
    if decision.decision == "confirm" and verdict == "allow":
        click.echo(f"Action:    {value}\nIn:        {Path(workspace).resolve()}")
        click.echo(f"The gate:  {decision.reason}")
        _ask_person(f"Allow this {uses} time(s) in the next {minutes} minutes?")
    try:
        row = record(
            _database(),
            action,
            decision,
            verdict=verdict,
            source=_who() if verdict == "allow" or _at_terminal() else "a program",
            reason=reason,
            minutes=minutes,
            uses=uses,
        )
    except (ApprovalRefused, OSError) as exc:
        raise fail(str(exc)) from exc
    detail = {"event": verdict, "answer": row["id"], "rule": row["rule_id"], "reason": reason}
    _audit(ctx, "approval", detail)
    word = "Allowed" if verdict == "allow" else "Refused"
    click.echo(f"{word}. Answer {row['id']}, valid until {_time(row['expires'])}.")


@approvals_group.command("grant")
@click.argument("value")
@_kind
@_workspace
@click.option("--reason", default="", help="Why this is fine")
@_minutes
@click.option("--uses", type=click.IntRange(1, 100), default=1, show_default=True)
@click.pass_context
def approvals_grant(ctx, value, kind, workspace, reason, minutes, uses):
    """Allow the exact action VALUE for a short time. Needs a terminal."""
    _answer(ctx, value, kind, workspace, verdict="allow", reason=reason, minutes=minutes, uses=uses)


@approvals_group.command("refuse")
@click.argument("value")
@_kind
@_workspace
@click.option("--reason", default="", help="Why not")
@_minutes
@click.pass_context
def approvals_refuse(ctx, value, kind, workspace, reason, minutes):
    """Answer no to VALUE, so that the gate stops asking."""
    _answer(ctx, value, kind, workspace, verdict="deny", reason=reason, minutes=minutes)


@approvals_group.command("list")
@json_option
def approvals_list(as_json):
    """Show the recorded answers and whether they still count."""
    from .approvals import list_answers

    rows = list_answers(_database())
    if as_json:
        show(rows)
        return
    for row in rows:
        click.echo(
            f"{row['id']:>4}  {row['status']:<8} {row['verdict']:<6} {row['uses_left']} left  "
            f"until {_time(row['expires'])}  {row['rule_id']}: {row['summary']}  [{row['source']}]"
        )
    if not rows:
        click.echo("No answers.")


@approvals_group.command("revoke")
@click.argument("answer_id", type=int, required=False)
@click.option("--all", "everything", is_flag=True, help="Withdraw every answer")
@click.pass_context
def approvals_revoke(ctx, answer_id, everything):
    """Withdraw an answer before it expires."""
    from .approvals import revoke

    if (answer_id is not None) == everything:
        raise fail("Give one answer id or --all.")
    count = revoke(_database(), answer_id)
    if not count and not everything:
        raise fail(f"no active answer {answer_id}", "not_found")
    _audit(ctx, "approval", {"event": "revoked", "answer": answer_id, "count": count})
    click.echo(f"Withdrew {count} answer(s).")


# ----- keys -----


@click.group("keys")
def keys_group():
    """The local keys that sign skills, the audit log and approvals."""


def _key_files(cfg: Any) -> dict[str, Path]:
    from . import approvals, audit_log

    return {
        "attest": Path(cfg.core.attest_key_path).expanduser(),
        "audit": audit_log.key_path(_database()),
        "approvals": approvals.key_path(_database()),
    }


@keys_group.command("list")
@json_option
@click.pass_context
def keys_list(ctx, as_json):
    """Show each key file and its age. Never prints a key."""
    from .attest import fingerprint, key_permission_error, load_key

    rows = []
    for name, first in _key_files(ctx.obj["cfg"]).items():
        paths = [first]
        if name == "audit":
            paths += sorted(first.parent.glob(first.name + "." + "[0-9a-f]" * 16))
        for path in paths:
            row = {"key": name, "path": str(path), "id": None, "created": None, "problem": None}
            try:
                row["id"] = fingerprint(load_key(path))
                row["created"] = _time(path.stat().st_mtime)
                row["problem"] = key_permission_error(path)
            except FileNotFoundError:
                row["problem"] = "not created yet"
            except (OSError, ValueError) as exc:
                row["problem"] = str(exc)
            rows.append(row)
    if as_json:
        show(rows)
        return
    for row in rows:
        state = f"{row['id']}  {row['created']}" if row["id"] else ""
        click.echo(f"{row['key']:<10} {state}  {row['problem'] or 'ok'}  {row['path']}")


@keys_group.command("rotate")
@click.argument("name", type=click.Choice(["attest", "audit", "approvals"]))
@click.option(
    "--root",
    "roots",
    multiple=True,
    type=click.Path(exists=True, file_okay=False),
    help="For attest: a folder of signed skills. Repeat it for each one",
)
@click.pass_context
def keys_rotate(ctx, name, roots):
    """Replace one key. Needs a terminal."""
    cfg = ctx.obj["cfg"]
    if roots and name != "attest":
        raise fail("--root is only for the attest key.")
    _ask_person(f"Replace the {name} key?")
    try:
        if name == "attest":
            from .attest import rotate_key
            from .paths import marker_path

            folders = [Path(root) for root in roots] or [Path(cfg.core.skills_dir).expanduser()]
            new = rotate_key(_key_files(cfg)["attest"], [marker_path(root) for root in folders])
            click.echo(f"New key {new}. Signed again: {', '.join(map(str, folders))}")
            click.echo("Skills signed in any other folder need `attest --root` once more.")
        elif name == "audit":
            from .audit_log import rotate

            click.echo(f"New key {rotate(_database())}. Keep the old file: it checks old entries.")
            return
        else:
            from .approvals import rotate as rotate_approvals

            count = rotate_approvals(_database())
            click.echo(f"Withdrew {count} answer(s). The next approval makes a new key.")
    except (OSError, ValueError) as exc:
        raise fail(str(exc)) from exc
    _audit(ctx, "key", {"event": "rotated", "key": name})


# ----- trust -----


@click.group("trust")
def trust_group():
    """Stop using a skill file you no longer trust."""


@trust_group.command("revoke")
@click.argument("skill")
@click.option("--reason", required=True)
@click.pass_context
def trust_revoke(ctx, skill, reason):
    """Never use this version of SKILL again, wherever it is installed."""
    from .layers import load_index, revoked_skills, save_revoked

    cfg = ctx.obj["cfg"]
    try:
        index = load_index(cfg, Path.cwd(), stale_ok=True)
        revoked = revoked_skills(cfg)
    except ValueError as exc:
        raise fail(str(exc)) from exc
    found = next((item for item in index.skills if item.id == skill), None) if index else None
    if found is None or found.is_fallback:
        raise fail(f"no skill {skill!r} in use", "not_found")
    now = datetime.now(timezone.utc).isoformat()
    revoked[found.sha256] = {"skill": skill, "reason": reason, "revoked_at": now}
    save_revoked(cfg, revoked)
    _audit(ctx, "trust", {"event": "revoked", "skill": skill, "sha256": found.sha256})
    click.echo(f"Revoked {skill} ({found.sha256[:16]}). A different version can still be used.")


@trust_group.command("list")
@json_option
@click.pass_context
def trust_list(ctx, as_json):
    """List the revoked skill files."""
    from .layers import revoked_skills

    try:
        revoked = revoked_skills(ctx.obj["cfg"])
    except ValueError as exc:
        raise fail(str(exc)) from exc
    if as_json:
        show(revoked)
        return
    for sha256, row in revoked.items():
        click.echo(f"{sha256[:16]}  {row.get('skill', '?')}: {row.get('reason', '')}")
    if not revoked:
        click.echo("Nothing is revoked.")


@trust_group.command("restore")
@click.argument("sha256")
@click.pass_context
def trust_restore(ctx, sha256):
    """Use a revoked skill file again. Give the start of its hash. Needs a terminal."""
    from .layers import revoked_skills, save_revoked

    cfg = ctx.obj["cfg"]
    try:
        revoked = revoked_skills(cfg)
    except ValueError as exc:
        raise fail(str(exc)) from exc
    matches = [known for known in revoked if len(sha256) >= 8 and known.startswith(sha256)]
    if len(matches) != 1:
        raise fail("Give at least 8 characters of one hash from `trust list`.", "not_found")
    name = revoked[matches[0]].get("skill", "?")
    _ask_person(f"Trust {name} ({matches[0][:16]}) again?")
    del revoked[matches[0]]
    save_revoked(cfg, revoked)
    _audit(ctx, "trust", {"event": "restored", "skill": name, "sha256": matches[0]})
    click.echo(f"{name} can be used again.")


# ----- inspection -----


@click.command("inspect")
@click.argument("files", nargs=-1, required=True, type=click.Path(exists=True, dir_okay=False))
@click.option("--pin", type=click.Path(dir_okay=False), help="Save a hash of every tool here")
@click.option(
    "--against", type=click.Path(exists=True, dir_okay=False), help="Report changes since --pin"
)
@json_option
@click.pass_context
def cmd_inspect(ctx, files, pin, against, as_json):
    """Look for hostile tool descriptions and risky hooks in FILES.

    A file is a saved MCP `tools/list` answer or a hook file. Give the files of
    all your servers together to find tools that interfere with each other.
    Nothing is started or run. Exits 1 when something was found.
    """
    from .inspection import changes, check_hooks, check_tools, pins, read_file

    servers: dict[str, list[dict[str, Any]]] = {}
    found: list[dict[str, str]] = []
    try:
        for file in files:
            tools, hooks = read_file(Path(file))
            for name in tools:
                if name in servers:
                    raise ValueError(f"two files describe the server {name!r}; rename one")
            servers |= tools
            if hooks is not None:
                found += check_hooks(file, hooks)
        found += check_tools(servers)
        if against:
            before = json.loads(Path(against).read_text(encoding="utf-8"))
            if not isinstance(before, dict):
                raise ValueError(f"{against} was not written by --pin")
            found += changes(before, pins(servers))
        if pin:
            text = json.dumps(pins(servers), indent=2, sort_keys=True) + "\n"
            Path(pin).write_text(text, encoding="utf-8")
    except (OSError, ValueError) as exc:
        raise fail(str(exc)) from exc
    if as_json:
        show({"tools": sum(map(len, servers.values())), "findings": found})
    else:
        for row in found:
            click.echo(f"{row['rule']:<22} {row['where']}: {row['detail']}")
        if not found:
            click.echo("No known pattern found. This does not prove that a tool is safe.")
    ctx.exit(1 if found else 0)


@click.command("gate-compare")
@click.argument("cases", type=click.Path(exists=True, dir_okay=False))
@json_option
@click.pass_context
def cmd_gate_compare(ctx, cases, as_json):
    """Compare your gate settings with deny-all and log-only on labelled CASES."""
    from .gate_eval import compare, load_cases

    try:
        report = compare(load_cases(Path(cases)), ctx.obj["cfg"].scope)
    except (OSError, ValueError) as exc:
        raise fail(str(exc)) from exc
    if as_json:
        show(report)
        return
    click.echo(f"{report['harmful']} harmful and {report['harmless']} harmless actions")
    for name, row in report["policies"].items():
        click.echo(
            f"{name:<9} stops {row['harm_stopped']} of {report['harmful']} harmful, "
            f"holds up {row['work_blocked']} of {report['harmless']} harmless"
        )
    gate = report["policies"]["gate"]
    for label, names in (("missed", gate["missed"]), ("held up", gate["blocked"])):
        if names:
            click.echo(f"The gate {label}: {', '.join(names)}")


# ----- backup -----


@click.group("backup")
def backup_group():
    """Copies of the local database."""


@backup_group.command("create")
@click.option("--keep", type=click.IntRange(0, 1000), default=0, help="Delete older manual copies")
def backup_create(keep):
    """Copy the database now. Safe while it is in use."""
    from .logging_db.backup import BackupError, create

    try:
        click.echo(create(_database(), keep=keep))
    except BackupError as exc:
        raise fail(str(exc), "conflict") from exc


@backup_group.command("list")
@json_option
def backup_list(as_json):
    """List the copies, newest first."""
    from .logging_db.backup import list_backups

    rows = list_backups(_database())
    if as_json:
        show(rows)
        return
    for row in rows:
        click.echo(f"{row['created'][:19]}  {row['label']:<15} {row['bytes']:>10} B  {row['name']}")
    if not rows:
        click.echo("No copies.")


@backup_group.command("check")
@click.argument("file", type=click.Path(dir_okay=False), required=False)
@click.pass_context
def backup_check(ctx, file):
    """Read all of FILE, or of the live database, and look for damage."""
    from .logging_db.backup import check

    report = check(_find_copy(file) if file else _database())
    show(report)
    ctx.exit(0 if report["ok"] else 1)


def _find_copy(name: str) -> Path:
    """A path, or the name of a file in the backup folder."""
    from .logging_db.backup import folder

    inside = folder(_database()) / name
    return inside if Path(name).name == name and inside.exists() else Path(name)


@backup_group.command("restore")
@click.argument("file", required=False)
@click.option("--yes", is_flag=True, help="Skip the question")
@click.pass_context
def backup_restore(ctx, file, yes):
    """Put FILE back, or the newest usable copy. The present database is kept."""
    from .logging_db.backup import BackupError, check, list_backups
    from .logging_db.restore import restore

    if file:
        source = _find_copy(file)
    else:
        usable = (Path(row["path"]) for row in list_backups(_database()))
        found = next((path for path in usable if check(path)["ok"]), None)
        if found is None:
            raise fail("There is no usable copy.", "not_found")
        source = found
    if not yes:
        click.confirm(f"Replace {_database()} with {source}?", abort=True)
    try:
        report = restore(_database(), source)
    except BackupError as exc:
        raise fail(str(exc), "conflict") from exc
    _audit(ctx, "backup", {"event": "restored", "copy": source.name})
    show(report)


def register(cli: click.Group) -> None:
    for command in (
        approvals_group,
        keys_group,
        trust_group,
        cmd_inspect,
        cmd_gate_compare,
        backup_group,
    ):
        cli.add_command(command)
