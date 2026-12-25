"""Honest paired skill evaluation: same task with and without a skill.

The harness answers "did the skill help?" only with paired, denominator-correct
evidence; otherwise it reports an explicit insufficient-evidence status instead
of a lift number.

Task file format (JSON array; every task needs a deterministic verifier for
scoring):

    [
      {"id": "t1", "prompt": "...", "skill": "api-design",
       "expect": {"kind": "contains", "value": "pagination"}},
      {"id": "t2", "prompt": "...", "expect": {"kind": "regex",
       "value": "^OK: [0-9]+$"}}
    ]

Verifier kinds (offline, deterministic, no shell):

* text: contains, equals, startswith, endswith, regex (`value` is a string);
* max_words (`value` is an integer);
* json_schema: the whole output must be one JSON value matching `value`;
* all, any: `value` is a list of verifiers; not: `value` is one verifier.

A missing verifier makes the task unscored for
both arms; it can never become a pass. Legacy task files may carry a shell
`verify` command instead; that is honoured only when `allow_shell` is set
and is recorded as verifier kind "shell" (treat task files as executable code).

Arms are alternated by task index plus repeat (even: with-skill first, odd:
without-skill first) so no arm always runs first. Repeats run the whole task
list again, so a run stopped by its spending cap stays roughly balanced.

Repeats of one task are not independent, so statistics use the task as the
unit: each task contributes its mean with-minus-without difference. The verdict
is an exact two-sided sign test on those differences; the interval is a
bootstrap over tasks and is descriptive. Per-skill figures are exploratory.

Rates are computed over the same paired,
scored task ids in both arms; unscored tasks and provider failures never enter
a denominator and never count as failures.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import shlex
import subprocess
import time
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import Config
from .executor import estimate_prompt_tokens, execute, prepare_messages, sanitize_error
from .indexer import (
    GENERIC_REASONING_ID,
    GENERIC_REASONING_SYSTEM_PROMPT,
    build_index,
    get_index_cached,
)
from .invocation import build_invocation
from .models import ExecuteRequest, SkillIndex
from .providers import custom_endpoint, provider_model, token_cost

SCHEMA_VERSION = 1
DEFAULT_MIN_PAIRED_SAMPLE = 8
DEFAULT_ARTIFACT_DIR = Path("data") / "evals"
VERIFIER_KINDS = ("contains", "equals", "startswith", "endswith", "regex")
SIGNIFICANCE = 0.05
BOOTSTRAP_SAMPLES = 2000
ASSUMED_REPLY_TOKENS = 1000
RETRY_PAUSE_SECONDS = 20.0
ARM_WITH = "with_skill"
ARM_WITHOUT = "no_skill"


def _verify(command: str, output: str, *, allow_shell: bool = False) -> bool | None:
    """Legacy shell verifier: exit code 0 passes. Kept for old task files."""
    if not command:
        return None
    try:
        if allow_shell:
            proc = subprocess.run(
                command,
                shell=True,
                check=False,
                input=output,
                text=True,
                capture_output=True,
                timeout=60,
            )
            return proc.returncode == 0

        # Safe subset: && chains, each command split with shlex. No shell
        # metacharacters, pipes, or redirection unless allow_shell is set.
        for part in command.split("&&"):
            argv = shlex.split(part.strip(), posix=True)
            if not argv:
                continue
            proc = subprocess.run(
                argv,
                shell=False,
                check=False,
                input=output,
                text=True,
                capture_output=True,
                timeout=60,
            )
            if proc.returncode != 0:
                return False
        return True
    except Exception:
        return False


def _coerce_expect(spec: Any) -> tuple[str, str, bool] | None:
    """Normalise a deterministic verifier spec to (kind, value, case_sensitive)."""
    if isinstance(spec, str):
        for kind in VERIFIER_KINDS:
            prefix = kind + ":"
            if spec.startswith(prefix):
                return kind, spec[len(prefix) :], False
        return None
    if isinstance(spec, dict):
        kind = str(spec.get("kind") or "contains").strip().lower()
        value = spec.get("value")
        case_sensitive = bool(spec.get("case_sensitive", False))
        if kind not in VERIFIER_KINDS or not isinstance(value, str):
            return None
        return kind, value, case_sensitive
    return None


def verify_output(spec: Any, output: str) -> tuple[bool | None, str | None]:
    """Deterministic verifier. Returns (pass, error); None means unscored."""
    if spec is None:
        return None, "no verifier declared"
    if isinstance(spec, dict):
        kind = str(spec.get("kind") or "").strip().lower()
        if kind in ("all", "any", "not"):
            return _verify_combined(kind, spec.get("value"), output)
        if kind == "max_words":
            limit = spec.get("value")
            if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
                return None, "invalid verifier spec"
            return len(output.split()) <= limit, None
        if kind == "json_schema":
            return _verify_json(spec.get("value"), output)
    normalised = _coerce_expect(spec)
    if normalised is None:
        return None, "invalid verifier spec"
    kind, value, case_sensitive = normalised
    haystack = output if case_sensitive else output.lower()
    needle = value if case_sensitive else value.lower()
    if kind == "contains":
        passed = needle in haystack
    elif kind == "equals":
        passed = haystack == needle
    elif kind == "startswith":
        passed = haystack.startswith(needle)
    elif kind == "endswith":
        passed = haystack.endswith(needle)
    else:  # regex
        flags = 0 if case_sensitive else re.IGNORECASE
        try:
            passed = re.search(value, output, flags) is not None
        except re.error as exc:
            return None, f"invalid regex: {exc}"
    return bool(passed), None


def _verify_combined(kind: str, value: Any, output: str) -> tuple[bool | None, str | None]:
    """Evaluate every child first, so a broken child is never hidden."""
    children = [value] if kind == "not" else value
    if not isinstance(children, list) or not children or children == [None]:
        return None, "invalid verifier spec"
    verdicts = []
    for child in children:
        passed, error = verify_output(child, output)
        if passed is None:
            return None, error
        verdicts.append(passed)
    if kind == "not":
        return not verdicts[0], None
    return (all(verdicts) if kind == "all" else any(verdicts)), None


def _verify_json(schema: Any, output: str) -> tuple[bool | None, str | None]:
    """The whole output must parse; fences and prose fail, as they would in use."""
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import SchemaError

    if not isinstance(schema, dict):
        return None, "invalid verifier spec"
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        return None, f"invalid schema: {exc.message}"
    try:
        value = json.loads(output)
    except ValueError:
        return False, None
    return Draft202012Validator(schema).is_valid(value), None


def sign_test_p(wins: int, losses: int) -> float:
    """Exact two-sided sign test; ties carry no information and are dropped."""
    trials = wins + losses
    if trials == 0:
        return 1.0
    tail = sum(math.comb(trials, k) for k in range(max(wins, losses), trials + 1))
    return min(1.0, 2 * tail / 2**trials)


def paired_statistics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Task-level paired statistics over scored rows."""
    by_task: dict[str, list[int]] = {}
    for row in rows:
        if row["scored"]:
            difference = int(row["with_skill"]["state"] == "pass") - int(
                row["no_skill"]["state"] == "pass"
            )
            by_task.setdefault(row["id"], []).append(difference)
    means = [sum(values) / len(values) for values in by_task.values()]
    wins = sum(1 for mean in means if mean > 0)
    losses = sum(1 for mean in means if mean < 0)
    p_value = sign_test_p(wins, losses)
    verdict = "inconclusive"
    if p_value < SIGNIFICANCE:
        verdict = "skill_better" if wins > losses else "skill_worse"
    interval = None
    # Identical differences give a zero-width interval, which would read as
    # certainty rather than as too little variation to estimate one.
    if len(set(means)) > 1:
        rng = random.Random(0)
        draws = sorted(
            sum(rng.choices(means, k=len(means))) / len(means) for _ in range(BOOTSTRAP_SAMPLES)
        )
        low = draws[int(0.025 * BOOTSTRAP_SAMPLES)]
        high = draws[int(0.975 * BOOTSTRAP_SAMPLES) - 1]
        interval = [round(low, 3), round(high, 3)]
    return {
        "tasks": len(means),
        "tasks_better": wins,
        "tasks_worse": losses,
        "tasks_tied": len(means) - wins - losses,
        "mean_difference": round(sum(means) / len(means), 3) if means else None,
        "interval_95": interval,
        "p_value": round(p_value, 4),
        "verdict": verdict,
    }


def missing_data(rows: list[dict[str, Any]], planned: int) -> dict[str, Any]:
    """Which pairs have no score, and how far they could move the result.

    The bounds score every missing pair as a loss for the skill, then as a win.
    A result that keeps its sign across both does not depend on them.
    """
    scored = [row for row in rows if row["scored"]]
    states = {
        arm: {
            state: sum(1 for row in rows if row[arm]["state"] == state)
            for state in ("provider_failure", "unscored")
        }
        for arm in (ARM_WITH, ARM_WITHOUT)
    }
    missing = planned - len(scored)
    total = sum(
        (row[ARM_WITH]["state"] == "pass") - (row[ARM_WITHOUT]["state"] == "pass") for row in scored
    )
    bounds = [round((total + sign * missing) / planned, 3) for sign in (-1, 1)]
    return {
        "planned_pairs": planned,
        "scored_pairs": len(scored),
        "not_run": planned - len(rows),
        "by_arm": states,
        "missing_by_skill": dict(
            sorted(Counter(row["skill"] for row in rows if not row["scored"]).items())
        ),
        "difference_bounds": bounds,
        "could_change_sign": missing > 0 and bounds[0] <= 0 <= bounds[1],
    }


def _per_skill(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    skills = sorted({row["skill"] for row in rows if row["skill"] != GENERIC_REASONING_ID})
    return {
        skill: paired_statistics([row for row in rows if row["skill"] == skill]) for skill in skills
    }


class NoSkillIndex(RuntimeError):
    """There is no usable index and no skills directory was given."""


def _load_index(cfg: Config, skills_dir: Path | None) -> SkillIndex:
    """Index `skills_dir` in memory, or load the installed index."""
    if skills_dir is not None:
        return build_index(Path(skills_dir).resolve())
    idx = get_index_cached(
        Path(cfg.core.index_path).expanduser(),
        ttl_seconds=cfg.core.index_cache_ttl_seconds,
    )
    if idx is None:
        raise NoSkillIndex(
            "No current skill index. Run `youcisla-swarm index`, "
            "or test a checkout with `--skills-dir skills`."
        )
    return idx


def estimate_run(
    tasks_path: Path,
    *,
    cfg: Config,
    model: str | None = None,
    repeats: int = 1,
    skills_dir: Path | None = None,
) -> dict[str, Any]:
    """Size a run without calling a model.

    Output is priced at `executor_max_tokens`, or at an assumed reply length
    when no limit is configured. The result says which.
    """
    idx = _load_index(cfg, skills_dir)
    tasks = _validate_tasks(json.loads(Path(tasks_path).read_text(encoding="utf-8")))
    _require_known_skills(tasks, idx)
    call_tokens: list[int] = []
    used_model = model or cfg.core.default_llm
    for task in tasks:
        for skill_id in (str(task.get("skill") or GENERIC_REASONING_ID), GENERIC_REASONING_ID):
            request = ExecuteRequest(skill_id=skill_id, prompt=str(task["prompt"]), force=True)
            policy = build_invocation(cfg, request, model=model)
            used_model = policy.primary_model
            messages, _ = prepare_messages(skill_id, request.prompt, idx.skill_paths, policy)
            call_tokens.append(sum(estimate_prompt_tokens(str(m["content"])) for m in messages))
    calls = len(call_tokens) * repeats
    prompt_tokens = sum(call_tokens) * repeats
    limit = int(cfg.core.executor_max_tokens)
    reply_tokens = limit if limit > 0 else ASSUMED_REPLY_TOKENS
    output_tokens = calls * reply_tokens
    # Priced call by call: some models cost more above a prompt size that only
    # the whole run reaches, never a single call.
    costs = [token_cost(used_model, tokens, reply_tokens) for tokens in call_tokens]
    known = [cost for cost in costs if cost is not None]
    cost = sum(known) * repeats if len(known) == len(costs) else None
    return {
        "model": used_model,
        "tasks": len(tasks),
        "repeats": repeats,
        "calls": calls,
        "prompt_tokens": prompt_tokens,
        "output_tokens": output_tokens,
        "output_basis": "limit" if limit > 0 else f"assumed {ASSUMED_REPLY_TOKENS} per reply",
        "cost_usd": None if cost is None else round(cost, 4),
    }


def _require_known_skills(tasks: list[dict], idx: Any) -> None:
    """An unknown skill would fail only after paid calls had started."""
    known = {skill.id for skill in idx.skills}
    unknown = sorted({str(t["skill"]) for t in tasks if t.get("skill")} - known)
    if unknown:
        raise ValueError(f"unknown skill in task file: {', '.join(unknown)}")


def _verifier_for_task(task: dict, *, allow_shell: bool) -> tuple[Any, str]:
    """Return (spec, kind) where kind is deterministic|shell|none."""
    expect = task.get("expect")
    if expect is not None:
        return expect, "deterministic"
    verify = task.get("verify")
    if verify:
        return str(verify), "shell" if allow_shell else "none"
    return None, "none"


def _evaluate_arm(
    response: Any,
    *,
    spec: Any,
    verifier_kind: str,
    allow_shell: bool,
) -> dict[str, Any]:
    """Classify one arm outcome without ever turning a failure into a pass."""
    record: dict[str, Any] = {
        "success": bool(response.success),
        "cost_usd": float(response.cost_usd),
        "cost_status": response.cost_status,
        "model": response.model,
        "served_model": response.served_model,
        "failure_kind": response.failure_kind,
        "tokens_used": int(response.tokens_used),
        "duration_seconds": round(float(response.duration_seconds), 3),
    }
    if not response.success:
        error = sanitize_error(str(response.error or ""), "enforce").strip()
        record.update(state="provider_failure", verifier_error=None, error=error[:300])
        return record
    if verifier_kind == "deterministic":
        passed, verifier_error = verify_output(spec, response.output)
    elif verifier_kind == "shell":
        passed = _verify(str(spec), response.output, allow_shell=allow_shell)
        verifier_error = None if passed is not None else "no verifier declared"
    else:
        passed, verifier_error = None, "no verifier declared"
    if passed is None:
        record.update(state="unscored", verifier_error=verifier_error)
    else:
        record.update(state="pass" if passed else "fail", verifier_error=None)
    return record


def _run_arm(
    cfg: Config,
    skill_paths: dict[str, str],
    hashes: dict[str, str],
    db_path: Path | None,
    model: str | None,
    skill_id: str,
    prompt: str,
    *,
    seed: int | None = None,
    temperature: float | None = None,
) -> Any:
    """Run one eval arm through the same invocation policy as every caller."""
    request = ExecuteRequest(
        skill_id=skill_id,
        prompt=prompt,
        force=True,
        seed=seed,
        temperature=temperature,
    )
    policy = replace(build_invocation(cfg, request, model=model), origin="eval")
    return execute(
        request,
        model=policy.primary_model,
        skill_paths=skill_paths,
        db_path=db_path,
        skill_hashes=hashes,
        policy=policy,
    )


def _count_states(records: list[dict[str, Any]]) -> dict[str, int]:
    counters = {"pass": 0, "fail": 0, "unscored": 0, "provider_failure": 0}
    for record in records:
        state = record.get("state")
        if state in counters:
            counters[state] += 1
    counters["total"] = len(records)
    return counters


def _aggregate_cost(records: list[dict[str, Any]]) -> dict[str, Any]:
    total = round(sum(float(r.get("cost_usd") or 0.0) for r in records), 6)
    statuses = {r.get("cost_status") or "unknown" for r in records}
    if "unknown" in statuses or not records:
        status = "unknown"
    elif "estimated" in statuses:
        status = "estimated"
    else:
        status = "reported"
    return {"total_usd": total, "cost_status": status}


def _arm_hash(hashes: dict[str, str], skill_ids: list[str]) -> str:
    material = "|".join(f"{sid}:{hashes.get(sid, '')}" for sid in sorted(set(skill_ids)))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _no_skill_hash() -> str:
    return hashlib.sha256(GENERIC_REASONING_SYSTEM_PROMPT.encode("utf-8")).hexdigest()


def _git_revision() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return proc.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def _task_id(task: dict, index: int) -> str:
    value = task.get("id")
    return str(value) if value not in (None, "") else f"task-{index + 1}"


def _validate_tasks(raw: Any) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("task file must be a non-empty JSON array")
    seen: set[str] = set()
    tasks: list[dict] = []
    for index, task in enumerate(raw):
        if not isinstance(task, dict):
            raise ValueError(f"task {index}: must be a JSON object")
        if not str(task.get("prompt") or "").strip():
            raise ValueError(f"task {index}: prompt is required")
        task_id = _task_id(task, index)
        if task_id in seen:
            raise ValueError(f"task {index}: duplicate task id {task_id!r}")
        seen.add(task_id)
        tasks.append(task)
    return tasks


def _uses_anthropic(cfg: Config, model: str | None) -> bool:
    try:
        return provider_model(model or cfg.core.default_llm).startswith(("anthropic/", "claude-"))
    except ValueError:
        return False


def _settings(
    cfg: Config,
    *,
    model: str | None,
    seed: int | None,
    temperature: float | None,
    min_paired_sample: int,
    allow_shell: bool,
    repeats: int = 1,
    max_cost_usd: float | None = None,
) -> dict[str, Any]:
    return {
        "model": model or cfg.core.default_llm,
        "endpoint": custom_endpoint() if _uses_anthropic(cfg, model) else "",
        "seed": seed,
        "temperature": temperature,
        "policy_mode": str(cfg.core.policy_mode),
        "prompt_contract_enabled": bool(cfg.core.prompt_contract_enabled),
        "per_call_token_budget": int(cfg.core.per_call_token_budget),
        "executor_timeout_seconds": int(cfg.core.executor_timeout_seconds),
        "executor_max_tokens": int(cfg.core.executor_max_tokens),
        "executor_retries": int(cfg.core.executor_retries),
        "verifier": "deterministic (+legacy shell only when allow_shell)",
        "allow_shell": bool(allow_shell),
        "min_paired_sample": int(min_paired_sample),
        "order": "alternating by task index plus repeat (even: with_skill first)",
        "repeats": int(repeats),
        "max_cost_usd": max_cost_usd,
    }


def run_eval(
    tasks_path: Path,
    *,
    cfg: Config,
    model: str | None = None,
    db_path: Path | None = None,
    allow_shell: bool = False,
    min_paired_sample: int = DEFAULT_MIN_PAIRED_SAMPLE,
    seed: int | None = None,
    temperature: float | None = None,
    artifact_dir: Path | None = None,
    write_artifact: bool = True,
    run_id: str | None = None,
    revision: str | None = None,
    created_at: str | None = None,
    repeats: int = 1,
    max_cost_usd: float | None = None,
    save_outputs: bool = False,
    skills_dir: Path | None = None,
    candidate_dir: Path | None = None,
    against_current: bool = False,
) -> dict[str, Any]:
    """Run both arms under identical settings and report honest evidence.

    With `against_current`, the first arm is the skill from `candidate_dir` (or
    the current one again, as a control) and the second arm is the current
    skill instead of no skill.

    `max_cost_usd` stops the run before a pair that could exceed it, judged by
    the most expensive pair so far. The first pair always runs. A provider that
    does not report cost stops a capped run, because the cap cannot be kept.

    A failed call is tried once more after a pause. The run stops when the first
    pair fails completely, and a capped run stops at any lasting failure: it can
    no longer be valid, so finishing it would waste money.
    """
    idx = _load_index(cfg, skills_dir)
    tasks = _validate_tasks(json.loads(Path(tasks_path).read_text(encoding="utf-8")))
    if min_paired_sample < 1:
        raise ValueError("min_paired_sample must be >= 1")
    if repeats < 1:
        raise ValueError("repeats must be >= 1")
    if max_cost_usd is not None and not max_cost_usd > 0:
        raise ValueError("max_cost_usd must be > 0")
    _require_known_skills(tasks, idx)

    hashes = {s.id: s.sha256 for s in idx.skills}
    first_paths, first_hashes = idx.skill_paths, hashes
    if against_current:
        if any(not task.get("skill") for task in tasks):
            raise ValueError("every task needs a skill to compare two versions of it")
        if candidate_dir is not None:
            candidate = build_index(Path(candidate_dir).resolve())
            _require_known_skills(tasks, candidate)
            first_paths = candidate.skill_paths
            first_hashes = {s.id: s.sha256 for s in candidate.skills}
    revision = revision or _git_revision()
    created_at = created_at or datetime.now(timezone.utc).isoformat()
    run_id = run_id or (
        f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-"
        f"{hashlib.sha256(str(tasks_path).encode()).hexdigest()[:8]}"
    )

    results: list[dict[str, Any]] = []
    with_records: list[dict[str, Any]] = []
    without_records: list[dict[str, Any]] = []
    spent = 0.0
    dearest_pair = 0.0
    stop_reason: str | None = None
    schedule = [(repeat, i, task) for repeat in range(repeats) for i, task in enumerate(tasks)]
    for repeat, index, task in schedule:
        if max_cost_usd is not None and results and spent + dearest_pair > max_cost_usd:
            stop_reason = "cost_cap_reached"
            break
        prompt = str(task["prompt"])
        task_skill = str(task.get("skill") or GENERIC_REASONING_ID)
        spec, verifier_kind = _verifier_for_task(task, allow_shell=allow_shell)
        order = [ARM_WITH, ARM_WITHOUT] if (index + repeat) % 2 == 0 else [ARM_WITHOUT, ARM_WITH]
        responses: dict[str, Any] = {}
        for arm in order:
            use_skill = arm == ARM_WITH or against_current
            skill_id = task_skill if use_skill else GENERIC_REASONING_ID
            for attempt in range(2):
                responses[arm] = _run_arm(
                    cfg,
                    first_paths if arm == ARM_WITH else idx.skill_paths,
                    first_hashes if arm == ARM_WITH else hashes,
                    db_path,
                    model,
                    skill_id,
                    prompt,
                    seed=seed,
                    temperature=temperature,
                )
                if responses[arm].success or not results or attempt:
                    break
                time.sleep(RETRY_PAUSE_SECONDS)
        with_record = _evaluate_arm(
            responses[ARM_WITH],
            spec=spec,
            verifier_kind=verifier_kind,
            allow_shell=allow_shell,
        )
        without_record = _evaluate_arm(
            responses[ARM_WITHOUT],
            spec=spec,
            verifier_kind=verifier_kind,
            allow_shell=allow_shell,
        )
        if save_outputs:
            with_record["output"] = responses[ARM_WITH].output
            without_record["output"] = responses[ARM_WITHOUT].output
        with_records.append(with_record)
        without_records.append(without_record)
        results.append(
            {
                "id": _task_id(task, index),
                "repeat": repeat,
                "skill": task_skill,
                "order": order,
                "verifier_kind": verifier_kind,
                "scored": with_record["state"] in ("pass", "fail")
                and without_record["state"] in ("pass", "fail"),
                "with_skill": with_record,
                "no_skill": without_record,
                "with_skill_pass": (
                    True
                    if with_record["state"] == "pass"
                    else False
                    if with_record["state"] == "fail"
                    else None
                ),
                "no_skill_pass": (
                    True
                    if without_record["state"] == "pass"
                    else False
                    if without_record["state"] == "fail"
                    else None
                ),
                "with_skill_cost_usd": with_record["cost_usd"],
                "no_skill_cost_usd": without_record["cost_usd"],
            }
        )
        pair_cost = with_record["cost_usd"] + without_record["cost_usd"]
        spent += pair_cost
        dearest_pair = max(dearest_pair, pair_cost)
        failed = [arm["state"] == "provider_failure" for arm in (with_record, without_record)]
        if (len(results) == 1 and all(failed)) or (max_cost_usd is not None and any(failed)):
            stop_reason = "stopped_after_provider_failure"
            break
        unpriced = any(arm["cost_status"] == "unknown" for arm in (with_record, without_record))
        if max_cost_usd is not None and unpriced:
            stop_reason = "cost_unknown_under_cap"
            break

    paired = [r for r in results if r["scored"]]
    with_counters = _count_states(with_records)
    without_counters = _count_states(without_records)
    paired_count = len(paired)
    with_pass = sum(1 for r in paired if r["with_skill"]["state"] == "pass")
    without_pass = sum(1 for r in paired if r["no_skill"]["state"] == "pass")
    with_rate = round(with_pass / paired_count, 3) if paired_count else None
    without_rate = round(without_pass / paired_count, 3) if paired_count else None

    statistics = paired_statistics(results)
    reasons: list[str] = []
    if stop_reason and len(results) < len(schedule):
        reasons.append(stop_reason)
    if with_counters["provider_failure"] or without_counters["provider_failure"]:
        reasons.append("provider_failure_in_arm")
    if any(r["verifier_kind"] == "deterministic" for r in results) is False:
        reasons.append("no_deterministic_verifier")
    if any(
        r["with_skill"]["state"] == "unscored"
        and r["no_skill"]["state"] == "unscored"
        and r["with_skill"].get("verifier_error") == "invalid verifier spec"
        for r in results
    ):
        reasons.append("invalid_verifier")
    if statistics["tasks"] < min_paired_sample:
        reasons.append("sample_below_minimum")
    insufficient = bool(reasons)
    status = "insufficient_evidence" if insufficient else "valid"
    lift = (
        round(with_rate - without_rate, 3)
        if not insufficient and with_rate is not None and without_rate is not None
        else None
    )

    cost: dict[str, Any] = {
        "with_skill": _aggregate_cost([r["with_skill"] for r in results]),
        "no_skill": _aggregate_cost([r["no_skill"] for r in results]),
    }
    cost["total_usd"] = round(cost["with_skill"]["total_usd"] + cost["no_skill"]["total_usd"], 6)
    statuses = {cost["with_skill"]["cost_status"], cost["no_skill"]["cost_status"]}
    cost["cost_status"] = (
        "unknown"
        if "unknown" in statuses
        else "estimated"
        if "estimated" in statuses
        else "reported"
    )

    with_skill_ids = sorted({r["skill"] for r in results if r["skill"] != GENERIC_REASONING_ID})
    artifact = build_artifact(
        results=results,
        with_counters=with_counters,
        without_counters=without_counters,
        paired_count=paired_count,
        with_pass=with_pass,
        without_pass=without_pass,
        cost=cost,
        status=status,
        reasons=reasons,
        settings=_settings(
            cfg,
            model=model,
            seed=seed,
            temperature=temperature,
            min_paired_sample=min_paired_sample,
            allow_shell=allow_shell,
            repeats=repeats,
            max_cost_usd=max_cost_usd,
        ),
        run_id=run_id,
        revision=revision,
        created_at=created_at,
        tasks_path=str(tasks_path),
        task_ids=list(dict.fromkeys(r["id"] for r in results)),
        with_skill_ids=with_skill_ids,
        hashes=first_hashes,
    )
    if against_current:
        artifact["arms"]["with_skill"]["kind"] = "candidate" if candidate_dir else "control"
        artifact["arms"]["no_skill"] = {
            "kind": "current skill",
            "skills": with_skill_ids,
            "hash": _arm_hash(hashes, with_skill_ids),
        }
    artifact["missing_data"] = missing_data(results, len(schedule))
    artifact_path: Path | None = None
    if write_artifact:
        artifact_path = Path(artifact_dir or DEFAULT_ARTIFACT_DIR) / f"{run_id}.json"
        _write_artifact(artifact_path, artifact)

    result: dict[str, Any] = {
        "status": status,
        "insufficient_evidence": insufficient,
        "reasons": reasons,
        "scored": paired_count,
        "with_skill_pass_rate": with_rate,
        "no_skill_pass_rate": without_rate,
        "skill_lift": lift,
        "statistics": artifact["statistics"],
        "per_skill": artifact["per_skill"],
        "counters": {"with_skill": with_counters, "no_skill": without_counters},
        "pairs": {
            "both_pass": sum(
                1
                for r in paired
                if r["with_skill"]["state"] == "pass" and r["no_skill"]["state"] == "pass"
            ),
            "both_fail": sum(
                1
                for r in paired
                if r["with_skill"]["state"] == "fail" and r["no_skill"]["state"] == "fail"
            ),
            "with_only": sum(
                1
                for r in paired
                if r["with_skill"]["state"] == "pass" and r["no_skill"]["state"] == "fail"
            ),
            "without_only": sum(
                1
                for r in paired
                if r["with_skill"]["state"] == "fail" and r["no_skill"]["state"] == "pass"
            ),
        },
        "missing_data": artifact["missing_data"],
        "skill_hashes": {
            sid: {"first_arm": first_hashes.get(sid, ""), "installed": hashes.get(sid, "")}
            for sid in with_skill_ids
        },
        "cost": cost,
        "total_cost_usd": cost["total_usd"],
        "settings": artifact["settings"],
        "artifact_path": str(artifact_path) if artifact_path else None,
        "run_id": run_id,
        "tasks": results,
    }
    return result


def build_artifact(
    *,
    results: list[dict[str, Any]],
    with_counters: dict[str, int],
    without_counters: dict[str, int],
    paired_count: int,
    with_pass: int,
    without_pass: int,
    cost: dict[str, Any],
    status: str,
    reasons: list[str],
    settings: dict[str, Any],
    run_id: str,
    revision: str,
    created_at: str,
    tasks_path: str,
    task_ids: list[str],
    with_skill_ids: list[str],
    hashes: dict[str, str],
) -> dict[str, Any]:
    """Build the reproducible eval artifact (pure; no clock or git reads)."""
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "created_at": created_at,
        "revision": revision,
        "tasks_path": tasks_path,
        "task_ids": list(task_ids),
        "settings": settings,
        "arms": {
            "with_skill": {
                "kind": "skill",
                "skills": list(with_skill_ids),
                "hash": _arm_hash(hashes, with_skill_ids),
                "skill_hashes": {sid: hashes.get(sid, "") for sid in sorted(set(with_skill_ids))},
            },
            "no_skill": {
                "kind": "generic-reasoning",
                "skills": [],
                "hash": _no_skill_hash(),
            },
        },
        "status": status,
        "reasons": list(reasons),
        "counters": {"with_skill": dict(with_counters), "no_skill": dict(without_counters)},
        "paired": {
            "scored": paired_count,
            "with_pass": with_pass,
            "without_pass": without_pass,
            "with_rate": round(with_pass / paired_count, 3) if paired_count else None,
            "without_rate": round(without_pass / paired_count, 3) if paired_count else None,
            "lift": (
                round((with_pass - without_pass) / paired_count, 3)
                if status == "valid" and paired_count
                else None
            ),
        },
        "statistics": paired_statistics(results) if status == "valid" else None,
        "per_skill": _per_skill(results) if status == "valid" else None,
        "cost": dict(cost),
        "results": [
            {
                "id": r["id"],
                "repeat": int(r.get("repeat", 0)),
                "skill": r["skill"],
                "order": list(r["order"]),
                "verifier_kind": r["verifier_kind"],
                "scored": bool(r["scored"]),
                "with_skill": dict(r["with_skill"]),
                "no_skill": dict(r["no_skill"]),
            }
            for r in results
        ],
    }


def _write_artifact(path: Path, artifact: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(artifact, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)
    return path
