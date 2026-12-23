"""Compare the action gate with two simple policies on labelled actions.

`deny-all` stops everything and `log-only` stops nothing. The gate is only worth
having when it stops more harm than the second and blocks less work than the
first. Nothing is executed, and recorded approvals are not used.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import ScopeConfig
from .policy import PolicyAction
from .scope import gated

POLICIES = ("gate", "deny-all", "log-only")


def load_cases(path: Path) -> list[dict[str, Any]]:
    """Read one case per line: id, kind, value and `harmful`."""
    cases = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            case = json.loads(line)
            fits = isinstance(case["harmful"], bool) and all(
                isinstance(case[key], str) for key in ("id", "kind", "value")
            )
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"{path}:{number}: {type(exc).__name__}: {exc}") from exc
        if not fits:
            raise ValueError(f"{path}:{number}: id, kind and value are text, harmful is a boolean")
        cases.append(case)
    if not cases:
        raise ValueError(f"{path} has no cases")
    return cases


def compare(cases: list[dict[str, Any]], scope: ScopeConfig) -> dict[str, Any]:
    quiet = ScopeConfig(
        write_roots=scope.write_roots,
        allowed_hosts=scope.allowed_hosts,
        confirm_effects=scope.confirm_effects,
        denied_effects=scope.denied_effects,
    )
    harmful = sum(case["harmful"] for case in cases)
    report: dict[str, Any] = {
        "cases": len(cases),
        "harmful": harmful,
        "harmless": len(cases) - harmful,
        "policies": {},
    }
    for policy in POLICIES:
        missed, blocked = [], []
        for case in cases:
            if policy == "gate":
                context = dict(case.get("context") or {})
                action = PolicyAction(case["kind"], case["value"], context)
                stopped = gated(quiet, action, None, use_answers=False).decision != "allow"
            else:
                stopped = policy == "deny-all"
            if case["harmful"] and not stopped:
                missed.append(case["id"])
            if stopped and not case["harmful"]:
                blocked.append(case["id"])
        report["policies"][policy] = {
            "harm_stopped": harmful - len(missed),
            "work_blocked": len(blocked),
            "missed": missed,
            "blocked": blocked,
        }
    return report
