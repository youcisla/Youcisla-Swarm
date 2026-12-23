"""Skills from more than one place, with a fixed order and no silent takeover.

Order, strongest first: session, project, user, installed. A project's skills
come with a checkout, so they are off by default and may never replace a
protected skill. Every replacement or refusal is reported in `warnings`.
"""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path
from typing import Any

from .config import Config
from .indexer import GENERIC_REASONING_ID, build_index, get_index_cached, read_index
from .models import SkillIndex
from .paths import env

PROJECT_SKILLS = Path(".youcisla-swarm") / "skills"
#: Skills that keep an agent honest. A checkout must not be able to weaken them.
PROTECTED = frozenset(
    {
        GENERIC_REASONING_ID,
        "budget-guard",
        "judge-integrity",
        "prompt-discipline",
        "pushback-when-wrong",
        "re-verify-findings",
        "read-before-build",
        "verify-first",
    }
)
_UNTRUSTED = ("project",)


def layer_dirs(cfg: Config, project_root: Path | None) -> list[tuple[str, Path]]:
    """Existing extra layers, weakest first."""
    candidates: list[tuple[str, Path]] = []
    if cfg.layers.user_skills_dir:
        candidates.append(("user", Path(cfg.layers.user_skills_dir).expanduser()))
    if cfg.layers.project_skills and project_root is not None:
        candidates.append(("project", project_root / PROJECT_SKILLS))
    session = env("SESSION_SKILLS")
    if session:
        candidates.append(("session", Path(session).expanduser()))
    return [(name, path) for name, path in candidates if path.is_dir()]


def _refusal(
    layer: str, skill_id: str, path: Path, root: Path, protected: Collection[str]
) -> str | None:
    if layer not in _UNTRUSTED:
        return None
    if skill_id in protected:
        return "it would replace a protected skill"
    if not path.resolve().is_relative_to(root.resolve()):
        return "it links to a file outside the project's skills"
    from .policy import scan_text, worst

    decision = worst(scan_text(path.read_text(encoding="utf-8", errors="replace"), "inbound"))
    if decision is not None and decision.decision != "allow":
        return f"its text matches the {decision.rule_id} rule"
    return None


def overlay(
    base: SkillIndex, layers: list[tuple[str, Path]], protected: Collection[str]
) -> SkillIndex:
    skills = {skill.id: skill for skill in base.skills}
    paths = dict(base.skill_paths)
    origin = dict.fromkeys(skills, "installed")
    warnings = list(base.warnings)
    for layer, root in layers:
        extra = build_index(root)
        warnings += [f"{layer}: {warning}" for warning in extra.warnings]
        for skill in extra.skills:
            if skill.is_fallback:
                continue
            path = Path(extra.skill_paths[skill.id])
            reason = _refusal(layer, skill.id, path, root, protected)
            if reason:
                warnings.append(f"{layer}:{skill.id} ignored: {reason}")
                continue
            if skill.id in skills:
                warnings.append(f"{layer}:{skill.id} is used instead of {origin[skill.id]}")
            skills[skill.id] = skill.model_copy(update={"layer": layer})
            paths[skill.id] = str(path)
            origin[skill.id] = layer
    # The fallback stays last, as in a plain index.
    fallback = skills.pop(GENERIC_REASONING_ID, None)
    ordered = [*skills.values(), *([fallback] if fallback else [])]
    return base.model_copy(update={"skills": ordered, "skill_paths": paths, "warnings": warnings})


def load_index(
    cfg: Config, project_root: str | Path | None = None, *, stale_ok: bool = False
) -> SkillIndex | None:
    """The installed index plus any configured layers. None without an index."""
    index_path = Path(cfg.core.index_path).expanduser()
    base = get_index_cached(index_path, ttl_seconds=cfg.core.index_cache_ttl_seconds)
    if base is None and stale_ok:
        base = read_index(index_path)
    if base is None or cfg.core.attest_strict:
        # Only the installed skills are covered by the signed manifest.
        return base
    layers = layer_dirs(cfg, Path(project_root) if project_root else None)
    if not layers:
        return base
    return overlay(base, layers, PROTECTED | set(cfg.layers.protected_skills))


def describe(cfg: Config, project_root: Path) -> dict[str, Any]:
    """What each layer contributes, for `youcisla-swarm layers`."""
    index = load_index(cfg, project_root, stale_ok=True)
    layers = [("installed", Path(cfg.core.skills_dir).expanduser())]
    if not cfg.core.attest_strict:
        layers += layer_dirs(cfg, project_root)
    return {
        "layers": [{"name": name, "path": str(path)} for name, path in layers],
        "skills": len(index.skills) - 1 if index else 0,
        "messages": list(index.warnings) if index else ["No skill index."],
        "attested_only": cfg.core.attest_strict,
    }
