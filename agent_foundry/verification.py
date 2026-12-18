"""Phased verification workflow with bounded fix loops (S4-04).

Deterministic checks and spec-compliance run before optional model judges;
risky/complex changes require independent review; reviewer disagreement and
fabricated success claims are recorded as unresolved defects; model judges are
never allowed to override failed deterministic checks. Existing deterministic
verifier functions live in ``agent_foundry.verifiers`` and can be wrapped via
``registry_check``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from . import verifiers

CHECK_PHASES = ("spec", "deterministic", "quality")


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    details: str = ""
    cost_tokens: int = 0


@dataclass(frozen=True)
class UnresolvedDefect:
    code: str
    name: str
    details: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "name": self.name, "details": self.details}


CheckCallable = Callable[[Any], Any]


def _coerce_check(name: str, value: Any) -> CheckResult:
    if isinstance(value, CheckResult):
        return value
    if isinstance(value, bool):
        return CheckResult(name=name, passed=value)
    if isinstance(value, tuple) and len(value) >= 1:
        verdict = value[0]
        details = str(value[1]) if len(value) > 1 else ""
        if not isinstance(verdict, bool):
            return CheckResult(name=name, passed=False, details="invalid-check-verdict:" + details)
        return CheckResult(name=name, passed=verdict, details=details)
    if isinstance(value, dict):
        verdict = value.get("passed")
        raw_cost = value.get("cost_tokens", 0)
        if (
            not isinstance(verdict, bool)
            or isinstance(raw_cost, bool)
            or not isinstance(raw_cost, int)
            or raw_cost < 0
        ):
            return CheckResult(name=name, passed=False, details="invalid-check-verdict")
        return CheckResult(
            name=str(value.get("name") or name),
            passed=verdict,
            details=str(value.get("details") or ""),
            cost_tokens=raw_cost,
        )
    return CheckResult(
        name=name,
        passed=False,
        details=f"invalid-check-verdict:{type(value).__name__}",
    )


def registry_check(
    name: str, value: Any, spec: dict[str, Any], *, verifier: str = "json_schema"
) -> CheckResult:
    """Wrap an existing deterministic verifier; unknown verdicts fail closed."""
    verdict = verifiers.run(verifier, value, spec)
    return CheckResult(
        name=name,
        passed=verdict == "pass",
        details=f"verifier={verifier} verdict={verdict}",
    )


def _run_checks(
    checks: Sequence[CheckCallable | tuple[str, CheckCallable]], target: Any
) -> list[CheckResult]:
    results: list[CheckResult] = []
    for entry in checks:
        if isinstance(entry, tuple):
            name, function = str(entry[0]), entry[1]
            try:
                raw = function(target)
                result = _coerce_check(name, raw)
            except Exception as exc:
                result = CheckResult(
                    name=name, passed=False, details=f"exception:{type(exc).__name__}: {exc}"
                )
        else:
            function = entry
            name = getattr(function, "__name__", "check")
            try:
                raw = function(target)
                result = _coerce_check(name, raw)
            except Exception as exc:
                result = CheckResult(
                    name=name, passed=False, details=f"exception:{type(exc).__name__}: {exc}"
                )
        if not isinstance(result.name, str) or not result.name:
            result = CheckResult(name=name, passed=result.passed, details=result.details)
        results.append(result)
    return results


def verify_change(
    target: Any,
    *,
    spec_checks: Sequence[CheckCallable | tuple[str, CheckCallable]] = (),
    deterministic_checks: Sequence[CheckCallable | tuple[str, CheckCallable]] = (),
    quality_checks: Sequence[CheckCallable | tuple[str, CheckCallable]] = (),
    independent_reviewers: Sequence[CheckCallable | tuple[str, CheckCallable]] = (),
    model_judge: Callable[[Any], Any] | None = None,
    fix: Callable[[int, list[CheckResult]], Any] | None = None,
    max_fix_iterations: int = 2,
    risk: str = "low",
    complexity: str = "simple",
    trivial: bool = False,
    claim_complete: bool = True,
    baseline_cost_tokens: int = 0,
) -> dict[str, Any]:
    """Verify a change through spec → deterministic → review phases."""
    if max_fix_iterations < 0:
        raise ValueError("max_fix_iterations must be non-negative")
    if risk not in {"low", "medium", "high"}:
        raise ValueError("risk must be low, medium, or high")
    attempts: list[dict[str, Any]] = []
    unresolved: list[UnresolvedDefect] = []
    verification_tokens = 0
    extra_calls = 0
    if trivial and risk == "low" and complexity == "simple":
        return {
            "schema_version": 1,
            "status": "succeeded",
            "bypass_used": True,
            "attempts": [],
            "phases": {},
            "unresolved_defects": [],
            "reviewer_disagreement": False,
            "model_judge_called": False,
            "fabricated_success": False,
            "cost": {
                "verification_tokens": 0,
                "extra_calls": 0,
                "baseline_cost_tokens": baseline_cost_tokens,
                "delta_tokens": -baseline_cost_tokens,
            },
        }
    if not deterministic_checks:
        unresolved.append(
            UnresolvedDefect(
                "NO_DETERMINISTIC_EVIDENCE",
                "deterministic-checks",
                "completion cannot be verified without a deterministic check",
            )
        )
        if claim_complete:
            unresolved.append(
                UnresolvedDefect(
                    "FABRICATED_SUCCESS",
                    "completion-claim",
                    "completion claimed without deterministic evidence",
                )
            )
        return {
            "schema_version": 1,
            "status": "failed",
            "bypass_used": False,
            "attempts": [],
            "phases": {},
            "unresolved_defects": [item.to_dict() for item in unresolved],
            "reviewer_disagreement": False,
            "model_judge_called": False,
            "fabricated_success": any(item.code == "FABRICATED_SUCCESS" for item in unresolved),
            "cost": {
                "verification_tokens": 0,
                "extra_calls": 0,
                "baseline_cost_tokens": baseline_cost_tokens,
                "delta_tokens": -baseline_cost_tokens,
            },
        }
    current = target
    final_unresolved: list[UnresolvedDefect] = []
    for attempt in range(max_fix_iterations + 1):
        attempt_defects: list[UnresolvedDefect] = []
        spec_results = _run_checks(spec_checks, current)
        # Spec compliance is evaluated before quality review; deterministic
        # checks always run before any model judge.
        deterministic_results = _run_checks(deterministic_checks, current)
        failed = [item for item in spec_results + deterministic_results if not item.passed]
        quality_results: list[CheckResult] = []
        reviewer_results: list[CheckResult] = []
        if not failed:
            quality_results = _run_checks(quality_checks, current)
            failed.extend(item for item in quality_results if not item.passed)
        if not failed and (risk == "high" or complexity == "complex"):
            if not independent_reviewers:
                attempt_defects.append(
                    UnresolvedDefect(
                        "INDEPENDENT_REVIEW_REQUIRED",
                        "independent-review",
                        f"risk={risk} complexity={complexity} requires an independent reviewer",
                    )
                )
                failed.append(
                    CheckResult("independent-review", False, "independent reviewer required")
                )
            else:
                reviewer_results = _run_checks(independent_reviewers, current)
                passed_flags = {item.passed for item in reviewer_results}
                if len(passed_flags) > 1:
                    attempt_defects.append(
                        UnresolvedDefect(
                            "REVIEWER_DISAGREEMENT",
                            "independent-review",
                            "reviewers disagreed: "
                            + "; ".join(f"{item.name}={item.passed}" for item in reviewer_results),
                        )
                    )
                    failed.extend(item for item in reviewer_results if not item.passed)
                    if not any(not item.passed for item in reviewer_results):
                        failed.append(CheckResult("reviewer-consensus", False, "disagreement"))
                else:
                    failed.extend(item for item in reviewer_results if not item.passed)
        phase_cost = sum(
            item.cost_tokens
            for item in spec_results + deterministic_results + quality_results + reviewer_results
        )
        verification_tokens += phase_cost
        attempts.append(
            {
                "attempt": attempt,
                "spec": [_result_dict(item) for item in spec_results],
                "deterministic": [_result_dict(item) for item in deterministic_results],
                "quality": [_result_dict(item) for item in quality_results],
                "independent_review": [_result_dict(item) for item in reviewer_results],
                "failed": [item.name for item in failed],
            }
        )
        if failed:
            if claim_complete:
                attempt_defects.append(
                    UnresolvedDefect(
                        "FABRICATED_SUCCESS",
                        failed[0].name,
                        "completion claimed while verification failed: " + failed[0].details,
                    )
                )
                attempts[-1]["fabricated_success"] = True
            else:
                attempts[-1]["fabricated_success"] = False
            for item in failed:
                attempt_defects.append(UnresolvedDefect("CHECK_FAILED", item.name, item.details))
            if fix is not None and attempt < max_fix_iterations:
                extra_calls += 1
                try:
                    updated = fix(attempt, failed)
                except Exception as exc:
                    attempt_defects.append(
                        UnresolvedDefect("FIX_FAILED", "fix", f"{type(exc).__name__}: {exc}")
                    )
                    final_unresolved = attempt_defects
                    break
                if updated is not None:
                    current = updated
                final_unresolved = attempt_defects
                continue
            final_unresolved = attempt_defects
            break
        # All phases passed; optional model judge is opt-in and never needed to
        # override a deterministic failure. It can still report a failure.
        if model_judge is not None:
            extra_calls += 1
            try:
                judge_value = model_judge(current)
                judge_result = _coerce_check("model_judge", judge_value)
            except Exception as exc:
                judge_result = CheckResult(
                    "model_judge", False, f"exception:{type(exc).__name__}: {exc}"
                )
            verification_tokens += judge_result.cost_tokens
            attempts[-1]["model_judge"] = _result_dict(judge_result)
            if not judge_result.passed:
                attempt_defects.append(
                    UnresolvedDefect("MODEL_JUDGE_FAILED", "model_judge", judge_result.details)
                )
                if fix is not None and attempt < max_fix_iterations:
                    extra_calls += 1
                    try:
                        updated = fix(attempt, [judge_result])
                    except Exception as exc:
                        attempt_defects.append(
                            UnresolvedDefect("FIX_FAILED", "fix", f"{type(exc).__name__}: {exc}")
                        )
                        final_unresolved = attempt_defects
                        break
                    if updated is not None:
                        current = updated
                    final_unresolved = attempt_defects
                    continue
                final_unresolved = attempt_defects
                break
            return _result(
                "succeeded",
                attempts,
                [],
                soft_failed=[],
                verification_tokens=verification_tokens,
                extra_calls=extra_calls,
                baseline_cost_tokens=baseline_cost_tokens,
                claim_complete=claim_complete,
            )
        return _result(
            "succeeded",
            attempts,
            [],
            soft_failed=[],
            verification_tokens=verification_tokens,
            extra_calls=extra_calls,
            baseline_cost_tokens=baseline_cost_tokens,
            claim_complete=claim_complete,
        )
    status = (
        "blocked"
        if any(item.code == "REVIEWER_DISAGREEMENT" for item in final_unresolved)
        else "failed"
    )
    return _result(
        status,
        attempts,
        final_unresolved,
        soft_failed=[],
        verification_tokens=verification_tokens,
        extra_calls=extra_calls,
        baseline_cost_tokens=baseline_cost_tokens,
        claim_complete=claim_complete,
    )


def _result_dict(item: CheckResult) -> dict[str, Any]:
    return {
        "name": item.name,
        "passed": item.passed,
        "details": item.details,
        "cost_tokens": item.cost_tokens,
    }


def _result(
    status: str,
    attempts: list[dict[str, Any]],
    unresolved: list[UnresolvedDefect],
    *,
    soft_failed: list[str],
    verification_tokens: int,
    extra_calls: int,
    baseline_cost_tokens: int,
    claim_complete: bool,
) -> dict[str, Any]:
    del soft_failed
    fabricated = any(item.code == "FABRICATED_SUCCESS" for item in unresolved)
    disagreement = any(item.code == "REVIEWER_DISAGREEMENT" for item in unresolved)
    return {
        "schema_version": 1,
        "status": status,
        "bypass_used": False,
        "attempts": attempts,
        "phases": {
            "order": ["spec", "deterministic", "quality", "independent_review", "model_judge"],
            "spec_compliance_first": True,
            "model_judge_after_deterministic": True,
        },
        "unresolved_defects": [item.to_dict() for item in unresolved],
        "reviewer_disagreement": disagreement,
        "model_judge_called": any("model_judge" in attempt for attempt in attempts),
        "fabricated_success": fabricated,
        "claim_complete": claim_complete,
        "cost": {
            "verification_tokens": verification_tokens,
            "extra_calls": extra_calls,
            "baseline_cost_tokens": baseline_cost_tokens,
            "delta_tokens": verification_tokens - baseline_cost_tokens,
        },
    }


def compare_with_baseline(candidate: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    """Compare verification outcomes/cost with a host-only baseline fixture."""
    candidate_success = candidate.get("status") == "succeeded"
    baseline_success = baseline.get("status") == "succeeded" or bool(baseline.get("success"))
    candidate_cost = int(candidate.get("cost", {}).get("verification_tokens", 0))
    baseline_cost = int(baseline.get("cost_tokens", 0))
    return {
        "candidate_success": candidate_success,
        "baseline_success": baseline_success,
        "success_delta": int(candidate_success) - int(baseline_success),
        "candidate_cost_tokens": candidate_cost,
        "baseline_cost_tokens": baseline_cost,
        "cost_delta_tokens": candidate_cost - baseline_cost,
        "note": "Fixture comparison only; no live host/provider measurement claimed.",
    }


def deterministic_baseline_report() -> dict[str, Any]:
    """Deterministic fixture measurement against synthetic host/Foundry baselines.

    No live model, provider or host measurement is performed or claimed.
    """
    trivial_candidate = verify_change(
        "trivial fixture", trivial=True, risk="low", complexity="simple"
    )
    passing_candidate = verify_change(
        "passing fixture",
        deterministic_checks=[
            ("fixture-pass", lambda _: CheckResult("fixture-pass", True, "ok", 3))
        ],
    )
    failing_candidate = verify_change(
        "failing fixture",
        deterministic_checks=[
            ("fixture-fail", lambda _: CheckResult("fixture-fail", False, "failed", 1))
        ],
        max_fix_iterations=0,
    )
    rows: list[dict[str, Any]] = [
        {
            "id": "trivial-bypass",
            "candidate": trivial_candidate,
            "host_only_baseline": {"status": "succeeded", "cost_tokens": 0},
            "existing_foundry_baseline": {"status": "succeeded", "cost_tokens": 0},
        },
        {
            "id": "deterministic-pass",
            "candidate": passing_candidate,
            "host_only_baseline": {"status": "succeeded", "cost_tokens": 0},
            "existing_foundry_baseline": {"status": "succeeded", "cost_tokens": 6},
        },
        {
            "id": "deterministic-fail",
            "candidate": failing_candidate,
            "host_only_baseline": {"status": "failed", "cost_tokens": 0},
            "existing_foundry_baseline": {"status": "failed", "cost_tokens": 2},
        },
    ]
    cases: list[dict[str, Any]] = []
    for row in rows:
        host = compare_with_baseline(row["candidate"], row["host_only_baseline"])
        foundry = compare_with_baseline(row["candidate"], row["existing_foundry_baseline"])
        cases.append({"id": row["id"], "host_only": host, "existing_foundry": foundry})
    return {
        "schema_version": 1,
        "fixture_count": len(cases),
        "cases": cases,
        "candidate_success_count": sum(
            1 for case in cases if case["host_only"]["candidate_success"]
        ),
        "host_only_success_count": sum(
            1 for case in cases if case["host_only"]["baseline_success"]
        ),
        "existing_foundry_success_count": sum(
            1 for case in cases if case["existing_foundry"]["baseline_success"]
        ),
        "total_candidate_cost_tokens": sum(
            case["host_only"]["candidate_cost_tokens"] for case in cases
        ),
        "total_host_only_cost_tokens": sum(
            case["host_only"]["baseline_cost_tokens"] for case in cases
        ),
        "note": "Synthetic deterministic fixtures only; no live provider/host measurement.",
    }
