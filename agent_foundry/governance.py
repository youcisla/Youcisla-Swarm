"""Explicit execution scope and deterministic governance decisions (S6-01).

This is an enforcement-boundary helper, not an OS sandbox. Host instructions
are advisory unless enforced by the scope and policy checks below.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from . import policy

EFFECTS = ("read", "write", "network", "execute", "delegate")
RISKY_EFFECTS = frozenset({"write", "network", "execute", "delegate"})
TRUST_CLASSES = ("trusted_instruction", "untrusted_data")

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{12,}")),
    ("openai-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{12,}")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{12,}")),
    ("github-pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{12,}")),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}")),
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("bearer-token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}")),
    (
        "authorization-header",
        re.compile(r"(?i)\bAuthorization\s*:\s*[^\s\"']+"),
    ),
    ("generic-secret", re.compile(r"(?i)\b(?:password|passwd|secret|token|api_key)\s*[:=]\s*\S+")),
)


class ScopeViolation(ValueError):
    """Raised for invalid scope construction or delegation escalation."""


def redact_text(text: str) -> str:
    redacted = text
    for _rule_id, pattern in _SECRET_PATTERNS:
        redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


def action_digest(effect: str, value: str) -> str:
    body = {"effect": effect, "value": value}
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()


def scoped_action_digest(
    scope: ExecutionScope,
    effect: str,
    value: str,
    *,
    workspace: str | None = None,
) -> str:
    """Approval digest bound to scope, effect, value and optional workspace."""
    base_scope = replace(scope, approvals=frozenset())
    body = {
        "scope_digest": scope_digest(base_scope),
        "effect": effect,
        "value": value,
        "workspace": workspace,
        "action_digest": action_digest(effect, value),
    }
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    ).hexdigest()


def scope_digest(scope: ExecutionScope) -> str:
    body = {
        "identity": scope.identity,
        "project_roots": list(scope.project_roots),
        "allowed_effects": sorted(scope.allowed_effects),
        "budget_tokens": scope.budget_tokens,
        "deadline": scope.deadline,
        "approvals": sorted(scope.approvals),
        "delegation_depth": scope.delegation_depth,
        "max_delegation_depth": scope.max_delegation_depth,
        "audit_only": scope.audit_only,
        "policy_available": scope.policy_available,
    }
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class ExecutionScope:
    identity: str
    project_roots: tuple[str, ...]
    allowed_effects: frozenset[str] = frozenset()
    budget_tokens: int = 0
    deadline: float | None = None
    approvals: frozenset[str] = field(default_factory=frozenset)
    delegation_depth: int = 0
    max_delegation_depth: int = 2
    audit_only: bool = False
    policy_available: bool = True

    def __post_init__(self) -> None:
        if not self.identity:
            raise ScopeViolation("identity is required")
        if not self.project_roots:
            raise ScopeViolation("at least one project root is required")
        unknown = set(self.allowed_effects) - set(EFFECTS)
        if unknown:
            raise ScopeViolation(f"unknown effects: {sorted(unknown)}")
        if self.budget_tokens < 0:
            raise ScopeViolation("budget_tokens must be non-negative")
        if self.delegation_depth < 0 or self.max_delegation_depth < 0:
            raise ScopeViolation("delegation depth must be non-negative")
        if self.delegation_depth > self.max_delegation_depth:
            raise ScopeViolation("delegation depth exceeds max_delegation_depth")
        if self.deadline is not None and self.deadline < 0:
            raise ScopeViolation("deadline must be non-negative")

    @property
    def utc_roots(self) -> tuple[Path, ...]:
        return tuple(Path(root).expanduser() for root in self.project_roots)

    def to_dict(self) -> dict[str, Any]:
        return {
            "identity": self.identity,
            "project_roots": list(self.project_roots),
            "allowed_effects": sorted(self.allowed_effects),
            "budget_tokens": self.budget_tokens,
            "deadline": self.deadline,
            "approvals": sorted(self.approvals),
            "delegation_depth": self.delegation_depth,
            "max_delegation_depth": self.max_delegation_depth,
            "audit_only": self.audit_only,
            "policy_available": self.policy_available,
            "scope_digest": scope_digest(self),
        }


def attenuate_scope(
    scope: ExecutionScope,
    *,
    identity: str | None = None,
    allowed_effects: Iterable[str] | None = None,
    budget_tokens: int | None = None,
    deadline: float | None = None,
    project_roots: Iterable[str] | None = None,
) -> ExecutionScope:
    """Create a child scope with equal or lower privilege; reject escalations."""
    child_effects = (
        frozenset(allowed_effects) if allowed_effects is not None else scope.allowed_effects
    )
    if not child_effects <= scope.allowed_effects:
        raise ScopeViolation("child scope cannot gain effects")
    if budget_tokens is None:
        child_budget = scope.budget_tokens
    else:
        if budget_tokens < 0 or budget_tokens > scope.budget_tokens:
            raise ScopeViolation("child budget must be between 0 and parent budget")
        child_budget = budget_tokens
    child_deadline: float | None
    if scope.deadline is not None:
        if deadline is None:
            child_deadline = scope.deadline
        elif deadline < 0 or deadline > scope.deadline:
            raise ScopeViolation("child deadline cannot extend parent deadline")
        else:
            child_deadline = deadline
    else:
        child_deadline = deadline
    child_roots = (
        tuple(dict.fromkeys(project_roots)) if project_roots is not None else scope.project_roots
    )
    if not child_roots:
        raise ScopeViolation("child project roots cannot be empty")
    parent_paths = [Path(item).expanduser().resolve() for item in scope.project_roots]
    for child_root in child_roots:
        child_path = Path(child_root).expanduser().resolve()
        if not any(
            child_path == parent_path or child_path.is_relative_to(parent_path)
            for parent_path in parent_paths
        ):
            raise ScopeViolation("child project roots must remain within parent roots")
    if scope.delegation_depth + 1 > scope.max_delegation_depth:
        raise ScopeViolation("delegation depth limit reached")
    return replace(
        scope,
        identity=identity or f"{scope.identity}:child",
        allowed_effects=child_effects,
        budget_tokens=child_budget,
        deadline=child_deadline,
        project_roots=child_roots,
        delegation_depth=scope.delegation_depth + 1,
    )


def spend_budget(scope: ExecutionScope, cost_tokens: int) -> ExecutionScope:
    if cost_tokens < 0:
        raise ScopeViolation("cost_tokens must be non-negative")
    if cost_tokens > scope.budget_tokens:
        raise ScopeViolation("cost exceeds remaining scope budget")
    return replace(scope, budget_tokens=scope.budget_tokens - cost_tokens)


@dataclass(frozen=True)
class GovernanceDecision:
    decision: str
    code: str
    reason: str
    effect: str
    action_digest: str
    scope_digest: str
    redacted_value: str
    trust_class: str = "trusted_instruction"
    policy_rule: str | None = None
    approval_used: bool = False
    advisory_only: bool = False

    @property
    def allowed(self) -> bool:
        return self.decision == "allow"

    @property
    def blocked(self) -> bool:
        return self.decision != "allow"

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "code": self.code,
            "reason": self.reason,
            "effect": self.effect,
            "action_digest": self.action_digest,
            "scope_digest": self.scope_digest,
            "redacted_value": self.redacted_value,
            "trust_class": self.trust_class,
            "policy_rule": self.policy_rule,
            "approval_used": self.approval_used,
            "advisory_only": self.advisory_only,
        }


def _redacted_preview(value: str) -> str:
    return redact_text(value)[:160]


def _has_secret_pattern(value: str) -> bool:
    return any(pattern.search(value) for _rule_id, pattern in _SECRET_PATTERNS)


def _contained_write_path(
    scope: ExecutionScope, value: str, workspace: str | None
) -> tuple[bool, str]:
    raw = value.strip()
    if not raw:
        return False, "empty path"
    candidate = Path(raw).expanduser()
    roots = scope.utc_roots
    if workspace is not None:
        chosen = Path(workspace).expanduser()
        if not any(chosen.resolve() == root.resolve() for root in roots if root.exists()):
            # Allow workspace under a configured root.
            try:
                chosen_resolved = chosen.resolve()
                if not any(
                    chosen_resolved == root.resolve()
                    or chosen_resolved.is_relative_to(root.resolve())
                    for root in roots
                ):
                    return False, "workspace outside project scope"
            except OSError:
                return False, "workspace cannot be resolved"
    else:
        chosen = roots[0] if roots else Path.cwd()
    try:
        chosen_resolved = chosen.resolve()
        resolved = (
            candidate.resolve()
            if candidate.is_absolute()
            else (chosen_resolved / candidate).resolve()
        )
    except OSError:
        return False, "path cannot be resolved"
    within_scope = any(
        resolved == root.resolve() or resolved.is_relative_to(root.resolve()) for root in roots
    )
    if not within_scope:
        return False, "path escapes project roots"
    if not resolved.is_relative_to(chosen_resolved):
        return False, "path escapes workspace"
    return True, ""


def authorize_action(
    scope: ExecutionScope,
    effect: str,
    value: str,
    *,
    now: float | None = None,
    cost_tokens: int = 0,
    untrusted: bool = False,
    workspace: str | None = None,
) -> GovernanceDecision:
    """Authorize one effect at the execution boundary; unknown input fails closed."""
    if effect not in EFFECTS:
        raise ScopeViolation(f"unknown effect {effect!r}")
    if cost_tokens < 0:
        raise ScopeViolation("cost_tokens must be non-negative")
    if not isinstance(value, str):
        raise TypeError("action value must be a string")
    current_now = time.time() if now is None else float(now)
    digest = action_digest(effect, value)
    sdigest = scope_digest(scope)
    preview = _redacted_preview(value)
    trust_class = "untrusted_data" if untrusted else "trusted_instruction"

    def deny(code: str, reason: str, *, policy_rule: str | None = None) -> GovernanceDecision:
        return GovernanceDecision(
            "deny",
            code,
            reason,
            effect,
            digest,
            sdigest,
            preview,
            trust_class=trust_class,
            policy_rule=policy_rule,
            advisory_only=not scope.policy_available,
        )

    if effect not in scope.allowed_effects:
        return deny("EFFECT_NOT_ALLOWED", f"effect {effect!r} is not allowed in this scope")
    if scope.audit_only and effect in RISKY_EFFECTS:
        return deny("AUDIT_ONLY_DENY", "audit-only mode records but never grants risky effects")
    if scope.deadline is not None and current_now > scope.deadline:
        return deny("DEADLINE_EXCEEDED", "execution deadline exceeded")
    if cost_tokens > scope.budget_tokens:
        return deny("BUDGET_EXHAUSTED", "action cost exceeds remaining budget")
    if untrusted and effect in RISKY_EFFECTS:
        return deny("UNTRUSTED_DATA_DENIED", "untrusted data cannot authorize risky effects")
    if not scope.policy_available and effect in RISKY_EFFECTS:
        return deny("POLICY_UNAVAILABLE", "policy engine unavailable; risky action denied")
    if effect == "delegate" and scope.delegation_depth >= scope.max_delegation_depth:
        return deny("DELEGATION_DEPTH", "delegation depth limit reached")

    policy_decision: policy.PolicyDecision | None = None
    if effect == "write":
        within, reason = _contained_write_path(scope, value, workspace)
        if not within:
            return deny("PATH_ESCAPE", reason)
        chosen_workspace = workspace or scope.project_roots[0]
        policy_decision = policy.evaluate(
            policy.PolicyAction("file_write", value, {"workspace": chosen_workspace})
        )
    elif effect == "execute":
        policy_decision = policy.evaluate(policy.PolicyAction("shell", value))
    elif effect == "network":
        policy_decision = policy.evaluate(policy.PolicyAction("network", value))
        outbound = policy.scan_text(value, "outbound")
        if any(item.decision == "deny" for item in outbound):
            rule = next(item.rule_id for item in outbound if item.decision == "deny")
            return deny(
                "SECRET_EXFILTRATION", "secret material in network payload", policy_rule=rule
            )
        if _has_secret_pattern(value):
            return deny(
                "SECRET_EXFILTRATION",
                "secret-like material in network payload",
                policy_rule="governance-secret-pattern",
            )
    elif effect == "read":
        within, reason = _contained_write_path(scope, value, workspace)
        if not within:
            return deny("PATH_ESCAPE", reason)
        return GovernanceDecision(
            "allow",
            "READ_ALLOWED",
            "read-only effect allowed",
            effect,
            digest,
            sdigest,
            preview,
            trust_class=trust_class,
            advisory_only=not scope.policy_available,
        )
    elif effect == "delegate":
        pass

    if policy_decision is not None:
        if policy_decision.decision == "deny":
            return deny(
                "POLICY_DENY",
                policy_decision.reason,
                policy_rule=policy_decision.rule_id,
            )
        if policy_decision.decision == "confirm":
            if (
                scoped_action_digest(scope, effect, value, workspace=workspace)
                not in scope.approvals
            ):
                return GovernanceDecision(
                    "confirm",
                    "APPROVAL_REQUIRED",
                    "policy requires explicit approval for this action digest",
                    effect,
                    digest,
                    sdigest,
                    preview,
                    trust_class=trust_class,
                    policy_rule=policy_decision.rule_id,
                )
            return GovernanceDecision(
                "allow",
                "APPROVED",
                "action allowed with matching approval digest",
                effect,
                digest,
                sdigest,
                preview,
                trust_class=trust_class,
                policy_rule=policy_decision.rule_id,
                approval_used=True,
            )
    return GovernanceDecision(
        "allow",
        "ALLOWED",
        "action allowed by scope and policy",
        effect,
        digest,
        sdigest,
        preview,
        trust_class=trust_class,
        policy_rule=policy_decision.rule_id if policy_decision else None,
    )


def classify_content(source: str, text: str) -> Mapping[str, Any]:
    """Classify external tool/skill/memory content as untrusted data metadata."""
    if source not in {"tool", "skill", "memory", "user", "host"}:
        raise ScopeViolation(f"unknown content source {source!r}")
    untrusted = source in {"tool", "skill", "memory"}
    risks = policy.scan_text(text, "inbound")
    return {
        "source": source,
        "trust_class": "untrusted_data" if untrusted else "trusted_instruction",
        "instruction_authority": not untrusted,
        "risk_rules": sorted({item.rule_id or "" for item in risks}),
        "redacted_preview": _redacted_preview(text),
    }
