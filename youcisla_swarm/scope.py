"""Limits on what the runtime may do, checked before every model call.

The runtime sends text to models. It never runs shell commands or edits files
for a skill, so the limits here cover models, skills, spend and call rate.
`write_roots`, `allowed_hosts` and the effect limits narrow the action gate, which tells a host
agent what is allowed. The gate cannot stop a host that ignores its answer.
"""

from __future__ import annotations

import fnmatch
import time
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .config import ScopeConfig
    from .policy import Decision, PolicyAction, PolicyDecision

_ANYTHING = ("*",)


class ScopeDenied(ValueError):
    """The configured scope does not allow this call."""


def _allowed(name: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)


@dataclass(frozen=True)
class ExecutionScope:
    model_calls: bool = True
    allowed_models: tuple[str, ...] = _ANYTHING
    allowed_skills: tuple[str, ...] = _ANYTHING
    denied_skills: tuple[str, ...] = ()
    max_cost_usd_per_day: float = 0.0
    max_calls_per_hour: int = 0
    deadline: float | None = None
    audit: bool = False
    #: Limits of the scope this one was derived from. Every level must agree.
    parent: ExecutionScope | None = None

    @classmethod
    def from_config(cls, cfg: ScopeConfig) -> ExecutionScope:
        return cls(
            model_calls=cfg.model_calls,
            allowed_models=tuple(cfg.allowed_models) or _ANYTHING,
            allowed_skills=tuple(cfg.allowed_skills) or _ANYTHING,
            denied_skills=tuple(cfg.denied_skills),
            max_cost_usd_per_day=cfg.max_cost_usd_per_day,
            max_calls_per_hour=cfg.max_calls_per_hour,
            audit=cfg.audit,
        )

    def narrow(self, **limits: Any) -> ExecutionScope:
        """Derive a scope for delegated work. It can only be stricter."""
        return replace(ExecutionScope(audit=self.audit), parent=self, **limits)

    def denial(
        self, skill_id: str | None, models: list[str], db_path: Path | None = None
    ) -> str | None:
        """Why this call is not allowed, or None."""
        if self.parent is not None:
            reason = self.parent.denial(skill_id, models, db_path)
            if reason:
                return reason
        if not self.model_calls:
            return "scope: model calls are off. Turn them on with `setup --mode managed`"
        for model in models:
            if not _allowed(model, self.allowed_models):
                return f"scope: model {model!r} is not in allowed_models"
        if skill_id is not None:
            if _allowed(skill_id, self.denied_skills):
                return f"scope: skill {skill_id!r} is in denied_skills"
            if not _allowed(skill_id, self.allowed_skills):
                return f"scope: skill {skill_id!r} is not in allowed_skills"
        if self.deadline is not None and time.time() >= self.deadline:
            return "scope: the deadline has passed"
        if not (self.max_calls_per_hour or self.max_cost_usd_per_day):
            return None
        if db_path is None:
            return "scope: a spend or rate limit is set, but there is no execution log to check"
        if self.max_calls_per_hour:
            calls, _, _ = _usage(db_path, timedelta(hours=1))
            if calls >= self.max_calls_per_hour:
                return f"scope: max_calls_per_hour={self.max_calls_per_hour} reached"
        if self.max_cost_usd_per_day:
            _, spent, unpriced = _usage(db_path, timedelta(days=1))
            if spent >= self.max_cost_usd_per_day:
                return (
                    f"scope: max_cost_usd_per_day={self.max_cost_usd_per_day} reached "
                    f"(spent ${spent:.4f})"
                )
            if unpriced:
                return (
                    f"scope: {unpriced} call(s) in the last day have no known cost, so "
                    "max_cost_usd_per_day cannot be kept"
                )
        return None


def _usage(db_path: Path, window: timedelta) -> tuple[int, float, int]:
    """(calls, cost, successful calls without a known cost) in the window."""
    from .logging_db import init_db
    from .logging_db.connections import connect

    init_db(db_path)
    since = (datetime.now(timezone.utc) - window).isoformat()
    with closing(connect(db_path)) as conn:
        row = conn.execute(
            """SELECT COUNT(*), COALESCE(SUM(cost_usd), 0),
                      COALESCE(SUM(success = 1 AND COALESCE(cost_status, 'unknown') = 'unknown'), 0)
               FROM executions
               WHERE timestamp >= ? AND COALESCE(failure_kind, '') NOT IN ('policy', 'budget')""",
            (since,),
        ).fetchone()
    return int(row[0]), float(row[1]), int(row[2])


def check(
    scope: ExecutionScope | None, skill_id: str | None, models: list[str], db_path: Path | None
) -> str | None:
    """Decide, record the decision when auditing is on, and return any refusal.

    A decision that cannot be recorded is a refusal.
    """
    if scope is None:
        return None
    reason = scope.denial(skill_id, models, db_path)
    if scope.audit:
        from .audit_log import append

        try:
            append(
                db_path,
                "model_call",
                {
                    "decision": "deny" if reason else "allow",
                    "skill": skill_id,
                    "models": models,
                    "reason": reason or "",
                },
            )
        except Exception as exc:
            return f"scope: the audit log cannot be written ({type(exc).__name__}: {exc})"
    return reason


def gate_denial(cfg: ScopeConfig, kind: str, value: str, workspace: Path) -> str | None:
    """Extra limits for the action gate. None when the scope has no objection."""
    if kind == "file_write" and cfg.write_roots:
        target = (workspace / Path(value).expanduser()).resolve()
        roots = [Path(root).expanduser().resolve() for root in cfg.write_roots]
        if not any(target.is_relative_to(root) for root in roots):
            return "path is outside write_roots"
    if kind == "network" and cfg.allowed_hosts:
        urls = [word.strip("'\"") for word in value.split() if "://" in word]
        hosts = [urlsplit(url).hostname or "" for url in urls]
        if not hosts:
            return "no URL with a host found, so allowed_hosts cannot be checked"
        for host in hosts:
            if not _allowed(host.lower(), tuple(h.lower() for h in cfg.allowed_hosts)):
                return f"host {host or '(none)'} is not in allowed_hosts"
    return None


def _effect_limit(cfg: ScopeConfig, effects: tuple[str, ...]) -> tuple[Decision, str] | None:
    """What `denied_effects` and `confirm_effects` say about an action."""
    from .policy import EFFECTS

    limits = {*cfg.denied_effects, *cfg.confirm_effects}
    if not limits or not effects:
        return None
    if wrong := sorted(limits - set(EFFECTS)):
        # A misspelled limit must not look like no limit.
        return "deny", f"unknown effect in the configuration: {', '.join(wrong)}"
    if denied := [name for name in effects if name in cfg.denied_effects]:
        return "deny", f"denied_effects does not allow: {', '.join(denied)}"
    if asked := [name for name in effects if name in cfg.confirm_effects]:
        return "confirm", f"confirm_effects asks about: {', '.join(asked)}"
    if "unknown" in effects:
        return "confirm", "it is not known what this command does, and effects are limited"
    return None


def gated(
    cfg: ScopeConfig, action: PolicyAction, db_path: Path | None, *, use_answers: bool = True
) -> PolicyDecision:
    """The action gate: built-in rules, configured limits, then recorded answers.

    An answer can only settle a `confirm`. A `deny` always stands.
    """
    from .policy import decide, effects_of, evaluate

    effects = effects_of(action)
    decision = evaluate(action)
    if decision.decision != "deny":
        workspace = Path(str(action.context.get("workspace") or Path.cwd())).expanduser()
        reason = gate_denial(cfg, action.kind, action.value, workspace)
        if reason:
            decision = decide(action, "deny", "scope", reason)
    limit = _effect_limit(cfg, effects)
    if limit and decision.decision != "deny":
        verdict, reason = limit
        if verdict == "deny" or decision.decision == "allow":
            decision = decide(action, verdict, "effects", reason)
    if use_answers and decision.decision == "confirm" and db_path is not None:
        from .approvals import settle

        decision = settle(db_path, action, decision)
    decision = replace(decision, effects=effects)
    if cfg.audit:
        from .audit_log import append

        detail: dict[str, Any] = {
            "decision": decision.decision,
            "kind": action.kind,
            "rule": decision.rule_id,
        }
        detail |= {"effects": list(effects), "approval": decision.approval}
        try:
            append(db_path, "action", {**detail, "receipt": decision.receipt_hash})
        except Exception as exc:
            refusal = f"the audit log cannot be written: {exc}"
            decision = replace(decide(action, "deny", "audit", refusal), effects=effects)
    return decision
