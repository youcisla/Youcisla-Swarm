"""Write changed copies of a skill or a workflow, and test routing without a model.

Nothing here calls a model or touches the original. Each candidate makes one
change, so a verdict from `compare` says what that change did. Most candidates
leave something out: text that nobody misses is the cheapest gain there is.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .catalog import (
    SENTENCE_SPLIT_RE,
    TRIGGER_SENTENCE_RE,
    iter_skill_paths,
    parse_frontmatter,
    split_document,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .models import SkillIndex

PARTS = ("description", "sections", "rules")
#: Text about these is never proposed for removal, whatever it costs.
_GUARDED = re.compile(
    r"\b(?:never|must not|do not|don't|safety|secur\w*|secrets?|credentials?|permissions?|"
    r"privacy|private|destructive|irreversible|approval|confirm\w*|rollback|backups?)\b",
    re.IGNORECASE,
)
_RULE_HEADING = re.compile(
    r"\b(?:rules?|principles?|guidelines?|checklists?|pitfalls?|anti-?patterns?|constraints?)\b",
    re.IGNORECASE,
)


class CandidateError(ValueError):
    """A candidate cannot be made from this input."""


@dataclass(frozen=True)
class Candidate:
    name: str
    change: str
    text: str
    tokens_saved: int


def _tokens(text: str) -> int:
    from .executor import estimate_prompt_tokens

    return estimate_prompt_tokens(text) if text else 0


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40].strip("-") or "part"


def _outside_code(lines: list[str]) -> Iterator[tuple[int, str]]:
    """Lines that are not inside a fenced code block, with their number."""
    fence = ""
    for number, line in enumerate(lines):
        mark = re.match(r"\s*(`{3,}|~{3,})", line)
        if mark and not fence:
            fence = mark[1]
        elif mark and mark[1].startswith(fence):
            fence = ""
        elif not fence:
            yield number, line


def _sections(body: str) -> list[tuple[str, int, int]]:
    """Second-level sections as (heading, first line, line after the last)."""
    lines = body.splitlines()
    marks = [(number, line) for number, line in _outside_code(lines) if re.match(r"#{1,2}\s", line)]
    ends = [number for number, _ in marks[1:]] + [len(lines)]
    return [
        (line.lstrip("#").strip(), start, end)
        for (start, line), end in zip(marks, ends, strict=True)
        if line.startswith("## ")
    ]


def _without(body: str, start: int, end: int) -> tuple[str, str]:
    lines = body.splitlines()
    kept = "\n".join([*lines[:start], *lines[end:]]).rstrip() + "\n"
    return kept, "\n".join(lines[start:end])


def _with_description(text: str, description: str) -> str:
    quoted = "'" + description.replace("'", "''") + "'"
    head, body = split_document(text)
    changed = re.sub(
        r"^description:.*(?:\n[ \t]+.*)*",
        lambda _: f"description: {quoted}",
        head or "",
        count=1,
        flags=re.MULTILINE,
    )
    return f"---\n{changed.strip()}\n---\n{body}"


def _description_candidates(text: str) -> Iterator[Candidate]:
    """Say only when to use the skill, with and without the one-line summary."""
    description = str((parse_frontmatter(text) or {}).get("description") or "")
    when = " ".join(
        sentence.rstrip(".") + "."
        for sentence in SENTENCE_SPLIT_RE.split(description)
        if TRIGGER_SENTENCE_RE.match(sentence)
    )
    if not when:
        return
    first = re.split(r"(?<=[.!?])\s+|:\s", description, maxsplit=1)[0].rstrip(".:") + "."
    seen = {description}
    for name, change, wanted in (
        ("description-when-only", "the description says only when to use the skill", when),
        ("description-short", "the description keeps one short summary", f"{first} {when}"),
    ):
        if wanted in seen or (name.endswith("short") and first in when):
            continue
        seen.add(wanted)
        updated = _with_description(text, wanted)
        if str((parse_frontmatter(updated) or {}).get("description")) == wanted:
            yield Candidate(name, change, updated, _tokens(description) - _tokens(wanted))


def _section_candidates(text: str) -> Iterator[Candidate]:
    head, body = split_document(text)
    sections = _sections(body)
    if len(sections) < 2:
        return
    for heading, start, end in sections:
        kept, removed = _without(body, start, end)
        if not _GUARDED.search(removed):
            yield Candidate(
                f"without-{_slug(heading)}",
                f"the section {heading!r} is left out",
                f"---\n{(head or '').strip()}\n---\n{kept}",
                _tokens(removed),
            )


def _rule_candidates(text: str) -> Iterator[Candidate]:
    head, body = split_document(text)
    lines = body.splitlines()
    plain = dict(_outside_code(lines))
    for heading, start, end in _sections(body):
        if not _RULE_HEADING.search(heading):
            continue
        rules = [n for n in range(start, end) if re.match(r"(?:[-*]|\d+\.)\s", plain.get(n, ""))]
        if len(rules) < 2:
            continue
        for position, first in enumerate(rules, 1):
            last = first + 1
            while last < end and re.match(r"\s+\S", plain.get(last, "")):
                last += 1
            kept, removed = _without(body, first, last)
            if not _GUARDED.search(removed):
                yield Candidate(
                    f"without-{_slug(heading)}-rule-{position}",
                    f"rule {position} of {heading!r} is left out: {removed.strip()[:80]}",
                    f"---\n{(head or '').strip()}\n---\n{kept}",
                    _tokens(removed),
                )


_MAKERS = {
    "description": _description_candidates,
    "sections": _section_candidates,
    "rules": _rule_candidates,
}


def for_skill(text: str, parts: tuple[str, ...] = PARTS, limit: int = 5) -> list[Candidate]:
    """Candidates for one SKILL.md, at most `limit` per part, largest saving first."""
    found: list[Candidate] = []
    for part in parts:
        made = sorted(_MAKERS[part](text), key=lambda c: (-c.tokens_saved, c.name))
        found += made[:limit]
    return list({candidate.name: candidate for candidate in found}.values())


def _empty_target(out: Path, source: Path) -> None:
    if out.exists() and any(out.iterdir()):
        raise CandidateError(f"{out} is not empty")
    if out.resolve().is_relative_to(source.resolve()):
        raise CandidateError("candidates inside the skills folder would be used as real skills")


def write_skill_candidates(
    skills_dir: Path, skill_id: str, out: Path, *, parts: tuple[str, ...] = PARTS, limit: int = 5
) -> list[dict[str, Any]]:
    """Write each candidate as `out/<name>/<skill>/`, ready for `compare --candidate`."""
    source = next((p for p in iter_skill_paths(skills_dir) if p.parent.name == skill_id), None)
    if source is None:
        raise CandidateError(f"no skill {skill_id!r} in {skills_dir}")
    _empty_target(out, skills_dir)
    written = []
    for candidate in for_skill(source.read_text(encoding="utf-8"), parts, limit):
        folder = out / candidate.name / skill_id
        shutil.copytree(source.parent, folder)
        (folder / "SKILL.md").write_text(candidate.text, encoding="utf-8", newline="\n")
        written.append(
            {
                "name": candidate.name,
                "change": candidate.change,
                "tokens_saved": candidate.tokens_saved,
                "path": str(out / candidate.name),
            }
        )
    return written


def write_workflow_candidates(path: Path, out: Path) -> list[dict[str, Any]]:
    """Write the workflow once without each step that others can do without."""
    from .workflow import WorkflowError, outline, parse

    raw = json.loads(path.read_text(encoding="utf-8"))
    spec = parse(raw)
    _empty_target(out, path)
    written = []
    for step in spec.steps.values():
        changed = json.loads(json.dumps(raw))
        changed["name"] = f"{spec.name} (without {step.id})"
        changed["steps"] = [item for item in changed["steps"] if item["id"] != step.id]
        for item in changed["steps"]:
            if step.id in item.get("needs", []):
                needs = [n for n in item["needs"] if n != step.id] + list(step.needs)
                item["needs"] = list(dict.fromkeys(needs))
        try:
            calls = outline(parse(changed))["calls"]
        except WorkflowError:
            continue
        out.mkdir(parents=True, exist_ok=True)
        target = out / f"without-{step.id}.json"
        target.write_text(json.dumps(changed, indent=2) + "\n", encoding="utf-8")
        written.append(
            {
                "name": changed["name"],
                "change": f"step {step.id} is left out",
                "calls": calls,
                "path": str(target),
            }
        )
    return written


# ----- routing, without a model -----


def _acceptable(row: dict[str, Any]) -> list[str]:
    if "acceptable" in row:
        return list(row["acceptable"])
    return [row["expected_skill"]] if row.get("expected_skill") else []


def load_prompts(paths: list[Path]) -> list[dict[str, Any]]:
    rows = []
    for path in paths:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                rows.append(
                    {"id": str(row["id"]), "prompt": str(row["prompt"]), "right": _acceptable(row)}
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise CandidateError(f"{path}:{number}: not a routing prompt ({exc})") from exc
    if not rows:
        raise CandidateError("no prompts to test with")
    return rows


def _replaced(current: SkillIndex, candidate: SkillIndex) -> SkillIndex:
    changed = {skill.id: skill for skill in candidate.skills if not skill.is_fallback}
    if unknown := sorted(set(changed) - {skill.id for skill in current.skills}):
        raise CandidateError(f"not in the current skills: {', '.join(unknown)}")
    # Category follows the folder a skill sits in, which a candidate does not have.
    skills = [
        changed[s.id].model_copy(update={"category": s.category}) if s.id in changed else s
        for s in current.skills
    ]
    return current.model_copy(update={"skills": skills})


def compare_routes(
    skills_dir: Path, candidate_dir: Path, prompts: list[dict[str, Any]]
) -> dict[str, Any]:
    """Rank the same prompts with the current and the changed skill."""
    from .config import PlannerConfig
    from .indexer import build_index
    from .planner import rank_skills

    current = build_index(skills_dir)
    changed = _replaced(current, build_index(candidate_dir))

    def first(index: SkillIndex, prompt: str) -> str | None:
        ranked = rank_skills(prompt, index, PlannerConfig())
        return ranked[0].skill_id if ranked else None

    def right(answer: str | None, wanted: list[str]) -> bool:
        return answer in wanted if wanted else answer is None

    fixed: list[dict[str, Any]] = []
    broken: list[dict[str, Any]] = []
    totals = [0, 0]
    for row in prompts:
        before, after = first(current, row["prompt"]), first(changed, row["prompt"])
        was, now = right(before, row["right"]), right(after, row["right"])
        totals = [totals[0] + was, totals[1] + now]
        if was != now:
            (fixed if now else broken).append({"id": row["id"], "before": before, "after": after})
    return {
        "prompts": len(prompts),
        "right_before": totals[0],
        "right_after": totals[1],
        "fixed": fixed,
        "broken": broken,
    }
