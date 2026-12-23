"""`youcisla-swarm skills`: what each installed skill does, needs and has proven."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import click

from .commands import _index, fail, json_option, show

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .config import Config
    from .models import SkillManifest

_EFFECT_NAMES = ("read", "write", "run", "network", "spend")
_LEVELS = ("verified", "core", "experimental", "deprecated")


def _find(index: Any, name: str) -> SkillManifest:
    from .skill_facts import find

    try:
        return find(index, name)
    except LookupError as exc:
        raise fail(str(exc), "not_found") from exc


def _tokens(path: Path) -> dict[str, int]:
    """Estimated tokens (four bytes each) of the parts that load at different times."""
    detail = sum(p.stat().st_size for p in (path.parent / "references").rglob("*.md"))
    return {"body": path.stat().st_size // 4, "references": detail // 4}


def _facts(skill: SkillManifest) -> dict[str, Any]:
    from .skill_facts import maturity, qualified_id

    return {
        "id": skill.id,
        "qualified_id": qualified_id(skill),
        "category": skill.category,
        "maturity": maturity(skill),
        "effects": skill.effects,
        "description_tokens": len(skill.description.encode()) // 4,
    }


@click.group("skills")
def skills_group():
    """What each skill can do, what it needs, and how to undo an update."""


@skills_group.command("list")
@click.option("--effect", type=click.Choice(_EFFECT_NAMES), help="Only skills that do this")
@click.option("--maturity", "level", type=click.Choice(_LEVELS), help="Only this level")
@json_option
@click.pass_context
def cmd_list(ctx, effect, level, as_json):
    """List the skills in use with their effects and maturity."""
    from .skill_facts import describe_effects

    skills = [s for s in _index(ctx.obj["cfg"]).skills if not s.is_fallback]
    rows = [
        (skill, facts)
        for skill, facts in ((s, _facts(s)) for s in sorted(skills, key=lambda s: s.id))
        if (not effect or effect in skill.effects) and (not level or facts["maturity"] == level)
    ]
    if as_json:
        show([facts for _, facts in rows])
        return
    for skill, facts in rows:
        click.echo(f"{skill.id:<28} {facts['maturity']:<13} {describe_effects(skill)}")
    click.echo(f"{len(rows)} of {len(skills)} skills")


@skills_group.command("show")
@click.argument("skill")
@json_option
@click.pass_context
def cmd_show(ctx, skill, as_json):
    """Show one skill: effects, needs, limits, origin and size.

    SKILL is an id, or layer:id to insist on where it comes from.
    """
    from .skill_facts import MATURITY, check_prerequisite, describe_effects

    index = _index(ctx.obj["cfg"])
    found = _find(index, skill)
    path = Path(index.skill_paths[found.id])
    needs = {entry: check_prerequisite(entry) for entry in found.prerequisites}
    report = {
        **_facts(found),
        "description": found.description,
        "version": found.version,
        "license": found.license,
        "status": found.status,
        "replaced_by": found.replaced_by or None,
        "source": found.source,
        "path": str(path),
        "sha256": found.sha256,
        "prerequisites": needs,
        "requires": found.requires,
        "conflicts": found.conflicts,
        "avoid_when": found.avoid_when,
        "only_with": found.only_with,
        "tokens": _tokens(path) if path.is_file() else None,
    }
    if as_json:
        show(report)
        return
    click.echo(f"{report['qualified_id']}  {found.version}  {found.license}")
    click.echo(f"  {found.description}")
    level = report["maturity"]
    click.echo(f"Maturity: {level} ({MATURITY[level]})")
    if found.replaced_by:
        click.echo(f"Use instead: {found.replaced_by}")
    click.echo(f"Effects: {describe_effects(found)}")
    for entry, state in needs.items():
        note = "cannot be checked here" if state == "unknown" else state
        click.echo(f"Needs: {entry} ({note})")
    for label, values in (
        ("Loads first", found.requires),
        ("Never with", found.conflicts),
        ("Not for", found.avoid_when),
        ("Only for", found.only_with),
    ):
        if values:
            click.echo(f"{label}: {', '.join(values)}")
    if report["tokens"]:
        click.echo(
            f"Size: about {report['tokens']['body']} tokens, "
            f"plus {report['tokens']['references']} in references"
        )
    click.echo(f"File: {path}")


@skills_group.command("check")
@json_option
@click.pass_context
def cmd_check(ctx, as_json):
    """Report wrong declarations and missing prerequisites."""
    from .composition import problems
    from .skill_facts import missing_prerequisites

    index = _index(ctx.obj["cfg"])
    missing = {s.id: found for s in index.skills if (found := missing_prerequisites(s))}
    wrong = problems(index)
    if as_json:
        show({"problems": wrong, "missing": missing})
    else:
        for problem in wrong:
            click.echo(f"wrong: {problem}")
        for skill_id, entries in missing.items():
            click.echo(f"missing: {skill_id} needs {', '.join(entries)}")
        if not wrong and not missing:
            click.echo("Every declaration is valid and nothing is missing.")
    if wrong:
        raise fail(f"{len(wrong)} wrong declarations")


@skills_group.command("similar")
@json_option
@click.pass_context
def cmd_similar(ctx, as_json):
    """Report skills that overlap or do too much, with advice."""
    from .similarity import oversized, similar

    skills = _index(ctx.obj["cfg"]).skills
    pairs, large = similar(skills), oversized(skills)
    if as_json:
        show({"pairs": pairs, "oversized": large})
        return
    for pair in pairs:
        click.echo(
            f"{' and '.join(pair['skills'])}: descriptions {pair['description']:.0%}, "
            f"bodies {pair['body']:.0%} alike ({', '.join(pair['shared'])})"
        )
        click.echo(f"  {pair['advice']}")
    for row in large:
        click.echo(f"{row['skill']}: {row['words']} words\n  {row['advice']}")
    if not pairs and not large:
        click.echo("No two skills are close, and none is oversized.")
    click.echo("This compares words, not meaning. Read both skills before you change one.")


@skills_group.command("usage")
@click.option("--days", default=30, show_default=True, type=click.IntRange(min=1))
@click.option(
    "--folder",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Session files. Default: where Claude Code keeps them",
)
@json_option
def cmd_usage(days, folder, as_json):
    """Count how often Claude Code loaded a skill by itself, per model.

    Reads the session files on this computer and sends nothing. The result holds
    names of models and of our skills, and numbers. No prompt or file name.
    """
    from .skill_usage import MIN_STEPS, sessions_folder, usage

    place = folder or sessions_folder()
    if not place.is_dir():
        raise fail(f"No Claude Code sessions in {place}", "not_found")
    report = usage(place, days)
    if as_json:
        show(report)
        return
    if not report["models"]:
        click.echo(f"No session of the last {days} days had the plugin and {MIN_STEPS} steps.")
    for model, row in report["models"].items():
        click.echo(
            f"{model}: a skill was used in {row['with_a_skill']} of {row['sessions']} sessions "
            f"({row['skills_loaded']} loaded, {row['steps']} steps)"
        )
    if report["skills"]:
        used = ", ".join(f"{name} {count}" for name, count in report["skills"].items())
        click.echo(f"Skills: {used}")
    left = report["left_out"]
    click.echo(
        f"Left out: {left['without_the_plugin']} sessions without the plugin, "
        f"{left['too_small']} with fewer than {MIN_STEPS} steps."
    )
    click.echo("A session without a skill is not always a miss: some work needs none.")


def _installed(cfg: Config, name: str) -> tuple[str, Path, Path]:
    """The id, folder and version store of an installed skill."""
    from .indexer import read_index
    from .skill_versions import store_for

    index_path = Path(cfg.core.index_path).expanduser()
    index = read_index(index_path)
    if index is None:
        raise fail("No skill index. Run `youcisla-swarm index` first.", "index_missing")
    found = _find(index, name)
    return found.id, Path(index.skill_paths[found.id]).parent, store_for(index_path)


@skills_group.command("versions")
@click.argument("skill")
@json_option
@click.pass_context
def cmd_versions(ctx, skill, as_json):
    """List the stored texts of an installed skill, newest first."""
    from .skill_versions import VersionError, history

    skill_id, folder, store = _installed(ctx.obj["cfg"], skill)
    try:
        rows = history(store, skill_id, folder)
    except (OSError, VersionError) as exc:
        raise fail(str(exc)) from exc
    if as_json:
        show(rows)
        return
    for row in rows:
        saved = datetime.fromtimestamp(row["saved_at"]).strftime("%Y-%m-%d %H:%M")
        mark = "  in use" if row["current"] else ""
        click.echo(f"{row['version']}  {row['declared']:<8} last used {saved}{mark}")
    if not rows:
        click.echo("Nothing stored yet. `youcisla-swarm index` stores each new text.")


@skills_group.command("restore")
@click.argument("skill")
@click.option("--version", help="Start of a version from `skills versions`. Default: the last one")
@click.pass_context
def cmd_restore(ctx, skill, version):
    """Put back an earlier text of an installed skill."""
    from .indexer import build_index, invalidate_cache, write_index
    from .skill_versions import VersionError, restore

    cfg = ctx.obj["cfg"]
    skill_id, folder, store = _installed(cfg, skill)
    skills_dir = Path(cfg.core.skills_dir).expanduser()
    keep = max(1, cfg.core.skill_versions_kept)
    try:
        used = restore(store, skill_id, folder, skills_dir, version, keep)
    except (OSError, VersionError) as exc:
        raise fail(str(exc), "conflict") from exc
    index_path = Path(cfg.core.index_path).expanduser()
    write_index(build_index(skills_dir), index_path)
    invalidate_cache(index_path)
    click.echo(f"{skill_id} is back at {used}. Run the command again to undo this.")
    if cfg.core.attest_strict:
        click.echo("Sign the change with `youcisla-swarm attest`, or strict mode refuses it.")
