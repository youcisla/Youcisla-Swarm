"""Several skill runs as one job that survives a crash and never overspends.

A workflow is a JSON file with steps that may depend on each other. Every state
change is stored before the next one, so `resume` continues where a job stopped.
A call whose result is unknown is never repeated without permission, because it
may already have been paid for.

Steps only send text to a model. They cannot edit files, run commands or start
other workflows, so there is no nested delegation. `files` says which files a
step's answer is about, to catch two unordered steps that would both change one.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import EFFORTS, Config
from .context import Part, fit
from .indexer import GENERIC_REASONING_ID
from .invocation import build_invocation
from .logging_db import current_project_id, get_execution, get_request, init_db
from .logging_db.connections import connect
from .models import ExecuteRequest, ExecuteResponse, SkillIndex

SPEC_VERSION = 1
MAX_STEPS = 50
MAX_PARALLEL = 4
MAX_RETRIES = 3
LEASE_SECONDS = 60.0
CONTEXT_TOKENS = 8000
TICK_SECONDS = 2.0
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
VERDICT = {"kind": "regex", "value": r"(?m)^\W*VERDICT:\W*pass\b"}
ROLES = {
    "advisor": "Advise only. Give options, a recommendation and its main risk.",
    "engineer": "Do the work described. Deliver only what was asked for.",
    "reviewer": (
        "You did not do this work. First compare it with the task: name anything missing and "
        "anything nobody asked for. Then judge its quality. End with a line `VERDICT: pass` or "
        "`VERDICT: fail`."
    ),
    "researcher": (
        "Find out, do not decide. Separate what you know from what you assume, and name what "
        "would have to be checked."
    ),
    "security": (
        "Look only for security problems: what an attacker could do, how likely it is, and the "
        "smallest fix. Do not report style. End with a line `VERDICT: pass` or `VERDICT: fail`."
    ),
    "tester": (
        "Say how to prove that this works and how it could break: the cases to test, the expected "
        "result of each, and which one matters most. End with a line `VERDICT: pass` or "
        "`VERDICT: fail`."
    ),
    "performance": (
        "Look only at speed, memory and cost. Say what to measure before changing anything. End "
        "with a line `VERDICT: pass` or `VERDICT: fail`."
    ),
    "coordinator": (
        "Combine the answers of the others into one. Name where they disagree and settle it with "
        "a reason. Add nothing they did not find."
    ),
}
_TOP_KEYS = {
    "version",
    "name",
    "model",
    "steps",
    "max_parallel",
    "max_calls",
    "max_cost_usd",
    "deadline_seconds",
}
_STEP_KEYS = {
    "id",
    "role",
    "skill",
    "prompt",
    "needs",
    "accept",
    "revises",
    "retries",
    "files",
    "model",
    "effort",
    "escalate",
    "when",
    "max_cost_usd",
    "deadline_seconds",
}
#: States of a step that nothing waits for any more, without a failure.
SETTLED = frozenset({"done", "not_needed"})
_RETRYABLE = ("provider", "timeout", "schema")
_CANCELLED = "the run was cancelled"


class WorkflowError(ValueError):
    """The workflow file or the requested change is not valid."""


@dataclass(frozen=True)
class Step:
    id: str
    prompt: str
    role: str = "engineer"
    skill: str = GENERIC_REASONING_ID
    needs: tuple[str, ...] = ()
    accept: Any = None
    revises: str | None = None
    retries: int = 0
    files: tuple[str, ...] = ()
    model: str | None = None
    effort: str = ""
    #: Model for the last try, once an earlier one failed.
    escalate: str | None = None
    #: (step, check): run only when that step's answer passes the check.
    when: tuple[str, Any] | None = None
    max_cost_usd: float = 0.0
    deadline_seconds: float = 0.0


@dataclass(frozen=True)
class Spec:
    name: str
    steps: dict[str, Step]
    raw: dict[str, Any]
    model: str | None = None
    max_parallel: int = 1
    max_calls: int = 0
    max_cost_usd: float = 0.0
    deadline_seconds: float = 0.0
    #: Every step that must finish first, directly or not.
    ancestors: dict[str, frozenset[str]] = field(default_factory=dict)


def _number(data: dict, key: str, low: float, high: float, default: float, whole: bool) -> float:
    value = data.get(key, default)
    kinds = (int,) if whole else (int, float)
    if isinstance(value, bool) or not isinstance(value, kinds) or not low <= value <= high:
        raise WorkflowError(f"{key} must be a number from {low:g} to {high:g}")
    return value


def _strings(data: dict, key: str, where: str) -> tuple[str, ...]:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise WorkflowError(f"{where}: {key} must be a list of names")
    return tuple(dict.fromkeys(value))


def _check_spec(spec: Any, where: str) -> None:
    from .eval import verify_output

    verdict, problem = verify_output(spec, "")
    if verdict is None:
        raise WorkflowError(f"{where}: {problem}")


def _parse_when(raw: Any, needs: tuple[str, ...], where: str) -> tuple[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) != {"step", "check"}:
        raise WorkflowError(f"{where}: when must have step and check")
    if raw.get("step") not in needs:
        raise WorkflowError(f"{where}: when must name a step in its needs")
    _check_spec(raw["check"], f"{where}: when")
    return raw["step"], raw["check"]


def _parse_step(raw: Any, position: int) -> Step:
    if not isinstance(raw, dict):
        raise WorkflowError(f"step {position} must be an object")
    step_id = raw.get("id")
    where = f"step {step_id or position}"
    if not isinstance(step_id, str) or not _ID.fullmatch(step_id):
        raise WorkflowError(f"{where}: id must use a-z, 0-9 and '-', at most 40 characters")
    if unknown := sorted(set(raw) - _STEP_KEYS):
        raise WorkflowError(f"{where}: unknown key {', '.join(unknown)}")
    for key in ("prompt", "skill", "role", "model", "revises", "escalate"):
        if key in raw and (not isinstance(raw[key], str) or not raw[key].strip()):
            raise WorkflowError(f"{where}: {key} must be text")
    if "prompt" not in raw:
        raise WorkflowError(f"{where}: prompt is missing")
    role = raw.get("role", "engineer")
    if role not in ROLES:
        raise WorkflowError(f"{where}: role must be one of {', '.join(ROLES)}")
    accept = raw.get("accept", VERDICT if role == "reviewer" else None)
    if accept is not None:
        _check_spec(accept, f"{where}: accept")
    if raw.get("effort", "") not in EFFORTS:
        raise WorkflowError(f"{where}: effort must be low, medium or high")
    needs = _strings(raw, "needs", where)
    try:
        cost = float(_number(raw, "max_cost_usd", 0, 1e6, 0.0, False))
        deadline = float(_number(raw, "deadline_seconds", 0, 7 * 86400, 0.0, False))
    except WorkflowError as exc:
        raise WorkflowError(f"{where}: {exc}") from exc
    retries = int(_number(raw, "retries", 0, MAX_RETRIES, 1 if raw.get("revises") else 0, True))
    return Step(
        id=step_id,
        prompt=raw["prompt"],
        role=role,
        skill=raw.get("skill", GENERIC_REASONING_ID),
        needs=needs,
        accept=accept,
        revises=raw.get("revises"),
        retries=retries,
        files=_strings(raw, "files", where),
        model=raw.get("model"),
        effort=raw.get("effort", ""),
        escalate=raw.get("escalate"),
        when=_parse_when(raw.get("when"), needs, where),
        max_cost_usd=cost,
        deadline_seconds=deadline,
    )


def _ancestors(steps: dict[str, Step]) -> dict[str, frozenset[str]]:
    done: dict[str, frozenset[str]] = {}

    def visit(step_id: str, trail: tuple[str, ...]) -> frozenset[str]:
        if step_id in trail:
            raise WorkflowError("steps wait for each other: " + " -> ".join([*trail, step_id]))
        if step_id not in done:
            above: set[str] = set()
            for need in steps[step_id].needs:
                if need not in steps:
                    raise WorkflowError(f"step {step_id}: needs unknown step {need!r}")
                above |= {need, *visit(need, (*trail, step_id))}
            done[step_id] = frozenset(above)
        return done[step_id]

    for step_id in steps:
        visit(step_id, ())
    return done


def parse(raw: Any) -> Spec:
    """Check a workflow completely before anything runs."""
    if not isinstance(raw, dict):
        raise WorkflowError("a workflow must be a JSON object")
    if raw.get("version") != SPEC_VERSION:
        raise WorkflowError(f"version must be {SPEC_VERSION}")
    if unknown := sorted(set(raw) - _TOP_KEYS):
        raise WorkflowError(f"unknown key {', '.join(unknown)}")
    name, model = raw.get("name"), raw.get("model")
    if not isinstance(name, str) or not name.strip():
        raise WorkflowError("name is missing")
    if model is not None and (not isinstance(model, str) or not model):
        raise WorkflowError("model must be text")
    listed = raw.get("steps")
    if not isinstance(listed, list) or not 1 <= len(listed) <= MAX_STEPS:
        raise WorkflowError(f"steps must be a list of 1 to {MAX_STEPS} steps")
    steps: dict[str, Step] = {}
    for position, item in enumerate(listed, 1):
        step = _parse_step(item, position)
        if step.id in steps:
            raise WorkflowError(f"two steps are called {step.id!r}")
        steps[step.id] = step
    above = _ancestors(steps)
    revised = {step.revises for step in steps.values()}
    for step in steps.values():
        if step.escalate and not step.retries and step.id not in revised:
            raise WorkflowError(
                f"step {step.id}: escalate needs retries, or a step that revises it"
            )
        if step.revises is None:
            continue
        if step.revises not in step.needs:
            raise WorkflowError(f"step {step.id}: revises must name a step in its needs")
        for other in steps.values():
            early = step.revises in above[other.id] and step.id not in above[other.id]
            if early and other.id != step.id:
                raise WorkflowError(
                    f"step {other.id} uses {step.revises} before {step.id} has reviewed it"
                )
    ids = list(steps)
    for i, first in enumerate(ids):
        for second in ids[i + 1 :]:
            shared = set(steps[first].files) & set(steps[second].files)
            if shared and first not in above[second] and second not in above[first]:
                raise WorkflowError(
                    f"steps {first} and {second} both change {min(shared)}; "
                    "make one of them need the other"
                )
    return Spec(
        name=name.strip(),
        steps=steps,
        raw=raw,
        model=model,
        max_parallel=int(_number(raw, "max_parallel", 1, MAX_PARALLEL, 1, True)),
        max_calls=int(_number(raw, "max_calls", 0, 10_000, 0, True)),
        max_cost_usd=float(_number(raw, "max_cost_usd", 0, 1e6, 0.0, False)),
        deadline_seconds=float(_number(raw, "deadline_seconds", 0, 7 * 86400, 0.0, False)),
        ancestors=above,
    )


def load(path: Path) -> Spec:
    try:
        return parse(json.loads(path.read_text(encoding="utf-8")))
    except json.JSONDecodeError as exc:
        raise WorkflowError(f"{path} is not valid JSON: {exc}") from exc


def outline(spec: Spec) -> dict[str, Any]:
    """What a run would do, without calling a model."""
    waves: list[list[str]] = []
    placed: set[str] = set()
    while len(placed) < len(spec.steps):
        wave = [s.id for s in spec.steps.values() if s.id not in placed and set(s.needs) <= placed]
        waves.append(wave)
        placed |= set(wave)
    worst = sum(
        1 + step.retries + (step.retries if step.revises else 0) for step in spec.steps.values()
    )
    conditional = [step.id for step in spec.steps.values() if step.when]
    return {
        "name": spec.name,
        "waves": waves,
        **({"only_when_needed": conditional} if conditional else {}),
        "calls": len(spec.steps),
        "calls_at_most": min(worst, spec.max_calls) if spec.max_calls else worst,
        "max_cost_usd": spec.max_cost_usd or None,
        "deadline_seconds": spec.deadline_seconds or None,
    }


# ----- stored state -----


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_run(db_path: Path, run_id: str) -> dict[str, Any]:
    init_db(db_path)
    with closing(connect(db_path)) as conn:
        row = conn.execute(
            "SELECT id, name, project_id, state, started_at, claim_id, claim_expires, "
            "cancel_requested, error, created, updated, spec_json FROM workflow_runs WHERE id = ?",
            (run_id,),
        ).fetchone()
        if row is None:
            raise WorkflowError(f"no workflow run {run_id!r}")
        steps = conn.execute(
            "SELECT step_id, state, attempts, output, execution_id, cost_usd, cost_status, error "
            "FROM workflow_steps WHERE run_id = ? ORDER BY rowid",
            (run_id,),
        ).fetchall()
    names = (
        *("id", "name", "project_id", "state", "started_at", "claim_id", "claim_expires"),
        *("cancel_requested", "error", "created", "updated", "spec_json"),
    )
    step_names = (
        *("id", "state", "attempts", "output", "execution_id", "cost_usd", "cost_status", "error"),
    )
    run = dict(zip(names, row, strict=True))
    run["steps"] = [dict(zip(step_names, step, strict=True)) for step in steps]
    run["calls"] = sum(step["attempts"] for step in run["steps"])
    run["cost_usd"] = round(sum(step["cost_usd"] for step in run["steps"]), 6)
    return run


def list_runs(db_path: Path, limit: int = 20) -> list[dict[str, Any]]:
    init_db(db_path)
    with closing(connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT id, name, state, created FROM workflow_runs ORDER BY created DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(zip(("id", "name", "state", "created"), row, strict=True)) for row in rows]


def changes(spec: Spec, run: dict[str, Any]) -> dict[str, list[str]]:
    """Compare a workflow file with the one an earlier run used.

    An answer is `stale` when its step changed or when it was built on a changed
    one. `reusable` answers are still valid.
    """
    old = parse(json.loads(run["spec_json"]))
    before = {step["id"]: step for step in old.raw["steps"]}
    now = {step["id"]: step for step in spec.raw["steps"]}

    def differs(step_id: str) -> bool:
        if step_id not in before or before[step_id] != now[step_id]:
            return True
        return old.model != spec.model and spec.steps[step_id].model is None

    changed = {step_id for step_id in now if differs(step_id)}
    stale = {s for s in now if s in changed or spec.ancestors[s] & changed}
    states = {step["id"]: step["state"] for step in run["steps"]}
    settled = [step_id for step_id in now if states.get(step_id) in SETTLED]
    return {
        "added": [step_id for step_id in now if step_id not in before],
        "removed": [step_id for step_id in before if step_id not in now],
        "changed": [s for s in now if s in before and differs(s)],
        "stale": [step_id for step_id in settled if step_id in stale],
        "reusable": [step_id for step_id in settled if step_id not in stale],
    }


def create(
    db_path: Path,
    spec: Spec,
    project_id: str | None = None,
    *,
    reuse: dict[str, Any] | None = None,
) -> str:
    """Store a new run. Valid answers of the earlier run `reuse` are copied, at no cost."""
    init_db(db_path)
    run_id = uuid.uuid4().hex[:12]
    text = json.dumps(spec.raw, sort_keys=True)
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """INSERT INTO workflow_runs
               (id, name, project_id, spec_hash, spec_json, state, started_at, created, updated)
               VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?)""",
            (
                run_id,
                spec.name,
                current_project_id(project_id),
                hashlib.sha256(text.encode("utf-8")).hexdigest(),
                text,
                time.time(),
                _now(),
                _now(),
            ),
        )
        conn.executemany(
            "INSERT INTO workflow_steps (run_id, step_id, state, updated) "
            "VALUES (?, ?, 'pending', ?)",
            [(run_id, step_id, _now()) for step_id in spec.steps],
        )
        if reuse is not None:
            keep = set(changes(spec, reuse)["reusable"])
            conn.executemany(
                "UPDATE workflow_steps SET state = ?, output = ?, execution_id = ? "
                "WHERE run_id = ? AND step_id = ?",
                [
                    (step["state"], step["output"], step["execution_id"], run_id, step["id"])
                    for step in reuse["steps"]
                    if step["id"] in keep
                ],
            )
        conn.execute("COMMIT")
    return run_id


def next_step(run: dict[str, Any]) -> str | None:
    """What a person can do about a run that did not finish."""
    errors = " ".join(str(step["error"] or "") for step in run["steps"])
    if run["state"] == "unknown":
        return "A call may have been paid for. `resume --retry-unknown` sends it again."
    if run["state"] in ("cancelled", "interrupted"):
        return "`resume` continues it. Finished steps are kept."
    if run["state"] != "failed":
        return None
    if "max_calls" in errors or "max_cost_usd" in errors or "deadline" in errors:
        return "A limit stopped it. Raise the limit in the file, then `run FILE --reuse RUN`."
    if "did not pass its check" in errors:
        return "Read the answer with `output`. Then change the step, and `run FILE --reuse RUN`."
    return "`resume --retry-failed` gives the failed steps one more try."


def request_cancel(db_path: Path, run_id: str) -> str:
    """Stop a run. Calls already under way finish and are recorded."""
    run = get_run(db_path, run_id)
    if run["state"] in ("done", "failed", "cancelled"):
        return str(run["state"])
    with closing(connect(db_path)) as conn:
        conn.execute("UPDATE workflow_runs SET cancel_requested = 1 WHERE id = ?", (run_id,))
        if (run["claim_expires"] or 0) > time.time():
            return "cancelling"
        conn.execute(
            "UPDATE workflow_steps SET state = 'cancelled' WHERE run_id = ? AND state = 'pending'",
            (run_id,),
        )
        conn.execute(
            "UPDATE workflow_runs SET state = 'cancelled', updated = ? WHERE id = ?",
            (_now(), run_id),
        )
    return "cancelled"


class Runner:
    """Runs one stored workflow. `call` can be replaced in tests."""

    def __init__(
        self,
        run_id: str,
        *,
        cfg: Config,
        db_path: Path,
        index: SkillIndex,
        call: Callable[..., ExecuteResponse] | None = None,
    ):
        from .executor import execute

        self.run_id = run_id
        self.cfg = cfg
        self.db_path = db_path
        self.index = index
        self.call = call or execute
        self.claim = uuid.uuid4().hex
        self.lock = threading.Lock()
        self.stopping = False
        run = get_run(db_path, run_id)
        self.spec = parse(json.loads(run["spec_json"]))
        self.project_id = run["project_id"]
        self.deadline = (
            run["started_at"] + self.spec.deadline_seconds if self.spec.deadline_seconds else None
        )
        self.steps = {step["id"]: step for step in run["steps"]}
        known = {skill.id for skill in index.skills}
        for step in self.spec.steps.values():
            if step.skill not in known:
                raise WorkflowError(f"step {step.id}: unknown skill {step.skill!r}")

    # ----- persistence -----

    def _take_claim(self) -> None:
        with closing(connect(self.db_path)) as conn:
            taken = conn.execute(
                """UPDATE workflow_runs SET claim_id = ?, claim_expires = ?, state = 'running',
                       cancel_requested = 0, error = NULL, updated = ?
                   WHERE id = ? AND (claim_expires IS NULL OR claim_expires <= ?)""",
                (self.claim, time.time() + LEASE_SECONDS, _now(), self.run_id, time.time()),
            ).rowcount
        if not taken:
            raise WorkflowError(f"run {self.run_id} is being run by another process")

    def _renew(self) -> bool:
        """Keep the claim. False when someone asked to cancel or took over."""
        with closing(connect(self.db_path)) as conn:
            kept = conn.execute(
                "UPDATE workflow_runs SET claim_expires = ? WHERE id = ? AND claim_id = ?",
                (time.time() + LEASE_SECONDS, self.run_id, self.claim),
            ).rowcount
            row = conn.execute(
                "SELECT cancel_requested FROM workflow_runs WHERE id = ?", (self.run_id,)
            ).fetchone()
        return bool(kept) and not (row and row[0])

    def _save(self, step_id: str, **fields: Any) -> None:
        """Store a step first, then use the new values."""
        columns = ", ".join(f"{name} = ?" for name in fields)
        with closing(connect(self.db_path)) as conn:
            changed = conn.execute(
                f"""UPDATE workflow_steps SET {columns}, updated = ?
                    WHERE run_id = ? AND step_id = ? AND EXISTS
                      (SELECT 1 FROM workflow_runs WHERE id = ? AND claim_id = ?)""",
                (*fields.values(), _now(), self.run_id, step_id, self.run_id, self.claim),
            ).rowcount
        if not changed:
            raise WorkflowError("another process took over this run")
        self.steps[step_id].update(fields)

    def _finish(self) -> str:
        states = {step["state"] for step in self.steps.values()}
        state = next(
            (name for name in ("unknown", "failed", "cancelled") if name in states),
            "done" if states <= SETTLED else "failed",
        )
        errors = [f"{s['id']}: {s['error']}" for s in self.steps.values() if s["error"]]
        with closing(connect(self.db_path)) as conn:
            conn.execute(
                """UPDATE workflow_runs SET state = ?, error = ?, claim_id = NULL,
                       claim_expires = NULL, updated = ? WHERE id = ? AND claim_id = ?""",
                (state, "; ".join(errors)[:1000] or None, _now(), self.run_id, self.claim),
            )
        self._audit("finished", state=state)
        return state

    def _audit(self, event: str, **detail: Any) -> None:
        if self.cfg.scope.audit:
            from .audit_log import append

            append(self.db_path, "workflow", {"run": self.run_id, "event": event, **detail})

    # ----- recovery -----

    def _reconcile(self, retry_unknown: bool, retry_failed: bool) -> None:
        """Find out what happened to calls that were under way at a crash."""
        for step_id, step in self.steps.items():
            again = step["state"] == "cancelled" or (
                retry_failed and step["state"] in ("failed", "skipped")
            )
            if again:
                self._save(step_id, state="pending", error=None)
            if step["state"] == "unknown" and retry_unknown:
                self._save(step_id, state="pending", error=None)
            if step["state"] != "running":
                continue
            self._recount(step_id)
            record, row = self._logged(self._key(step_id))
            if record is None:
                # Nothing was sent, so the attempt does not count.
                self._save(step_id, state="pending", attempts=max(0, step["attempts"] - 1))
            elif row and row.get("success") and row.get("output"):
                output = str(row["output"])
                state = "done" if self._accepted(self.spec.steps[step_id], output) else "pending"
                self._save(
                    step_id, state=state, error=None, output=output, execution_id=int(row["id"])
                )
            elif record["state"] != "running":
                self._save(step_id, state="pending")
            elif retry_unknown:
                self._save(step_id, state="pending", error=None)
            else:
                self._save(
                    step_id,
                    state="unknown",
                    error="the call may or may not have finished; use --retry-unknown to repeat it",
                )

    def _key(self, step_id: str, attempt: int | None = None) -> str:
        return f"workflow:{self.run_id}:{step_id}:{attempt or self.steps[step_id]['attempts']}"

    def _logged(self, key: str) -> tuple[dict | None, dict | None]:
        """The request record of one call, and its row in the execution log."""
        record = get_request(self.db_path, request_id=key, project_id=self.project_id)
        execution_id = record.get("execution_id") if record else None
        return record, get_execution(self.db_path, int(execution_id)) if execution_id else None

    def _recount(self, step_id: str) -> None:
        """Add up a step's cost from the log. A crash may have lost the last one."""
        attempts = range(1, self.steps[step_id]["attempts"] + 1)
        rows = [row for n in attempts if (row := self._logged(self._key(step_id, n))[1])]
        statuses = {row.get("cost_status") or "unknown" for row in rows}
        self._save(
            step_id,
            cost_usd=sum(float(row.get("cost_usd") or 0.0) for row in rows),
            cost_status="unknown" if "unknown" in statuses else max(statuses, default=""),
        )

    # ----- steps -----

    def _deadline(self, step: Step) -> float | None:
        """When this step has to be finished, counted from its first call."""
        ends = [self.deadline] if self.deadline is not None else []
        if step.deadline_seconds:
            first = get_request(
                self.db_path, request_id=self._key(step.id, 1), project_id=self.project_id
            )
            started = datetime.fromisoformat(first["created"]).timestamp() if first else time.time()
            ends.append(started + step.deadline_seconds)
        return min(ends, default=None)

    def _limit(self, step: Step) -> str | None:
        """Why no further call may start, or None."""
        state = self.steps[step.id]
        if step.max_cost_usd and state["attempts"]:
            if state["cost_status"] == "unknown":
                return f"{step.id}: a call had no known cost, so max_cost_usd cannot be kept"
            average = state["cost_usd"] / state["attempts"]
            if state["cost_usd"] + average > step.max_cost_usd:
                return f"{step.id}: max_cost_usd={step.max_cost_usd} would be exceeded"
        ends = self._deadline(step)
        if ends != self.deadline and ends is not None and time.time() >= ends:
            return f"{step.id}: its deadline has passed"
        return self._run_limit()

    def _run_limit(self) -> str | None:
        calls = sum(step["attempts"] for step in self.steps.values())
        if self.spec.max_calls and calls >= self.spec.max_calls:
            return f"max_calls={self.spec.max_calls} reached"
        if self.deadline is not None and time.time() >= self.deadline:
            return "the deadline has passed"
        if self.spec.max_cost_usd:
            if any(s["attempts"] and s["cost_status"] == "unknown" for s in self.steps.values()):
                return "a call had no known cost, so max_cost_usd cannot be kept"
            spent = sum(step["cost_usd"] for step in self.steps.values())
            dearest = max(
                (s["cost_usd"] / s["attempts"] for s in self.steps.values() if s["attempts"]),
                default=0.0,
            )
            if spent + dearest > self.spec.max_cost_usd:
                return f"max_cost_usd={self.spec.max_cost_usd} would be exceeded"
        return None

    def _context(self, step: Step) -> str:
        parts = []
        for need in step.needs:
            if step.role == "reviewer" and self.steps[need]["state"] != "not_needed":
                parts.append(Part(f"Task given to {need}", self.spec.steps[need].prompt, True))
            if self.steps[need]["state"] != "not_needed":
                parts.append(Part(f"Answer from {need}", self.steps[need]["output"]))
        return fit(parts, CONTEXT_TOKENS)[0]

    def _send(
        self, step: Step, feedback: str, last: bool = False
    ) -> tuple[ExecuteResponse | None, str]:
        """One recorded call. Returns the response and why it cannot be used."""
        with self.lock:
            if self.stopping:
                return None, _CANCELLED
            if limit := self._limit(step):
                return None, limit
            self._save(step.id, state="running", attempts=self.steps[step.id]["attempts"] + 1)
            key = self._key(step.id)
            escalated = last and step.escalate and self.steps[step.id]["attempts"] > 1
        prompt = f"{ROLES[step.role]}\n\n{step.prompt}"
        if feedback:
            prompt += f"\n\nYour last answer was not accepted:\n{feedback}\nCorrect it."
        request = ExecuteRequest(
            skill_id=step.skill,
            prompt=prompt,
            model=step.escalate if escalated else step.model or self.spec.model,
            request_id=key,
            project_id=self.project_id,
            context=self._context(step) or None,
        )
        options: dict[str, Any] = {"effort": step.effort} if step.effort else {}
        ends = self._deadline(step)
        if step.deadline_seconds and ends is not None:
            # One provider try that ends in time, instead of several full waits.
            left = max(1, int(ends - time.time()))
            options["timeout_seconds"] = min(self.cfg.core.executor_timeout_seconds, left)
            options["retries"] = 0
        policy = build_invocation(self.cfg, request, options=options)
        if policy.scope is not None:
            options["scope"] = policy.scope.narrow(allowed_skills=(step.skill,), deadline=ends)
            policy = build_invocation(self.cfg, request, options=options)
        response = self.call(
            request,
            model=policy.primary_model,
            skill_paths=self.index.skill_paths,
            db_path=self.db_path,
            skill_hashes={skill.id: skill.sha256 for skill in self.index.skills},
            policy=policy,
        )
        unknown = "unknown" in (response.cost_status, self.steps[step.id]["cost_status"])
        with self.lock:
            self._save(
                step.id,
                cost_usd=self.steps[step.id]["cost_usd"] + response.cost_usd,
                cost_status="unknown" if unknown else response.cost_status,
            )
        return response, "" if response.success else str(response.error or "the call failed")

    def _full_output(self, step_id: str, response: ExecuteResponse) -> tuple[str, int | None]:
        """The response holds a preview; the log holds the whole answer."""
        _, row = self._logged(self._key(step_id))
        return str((row or {}).get("output") or response.output), row["id"] if row else None

    def _accepted(self, step: Step, output: str) -> bool:
        if step.accept is None:
            return True
        from .eval import verify_output

        return bool(verify_output(step.accept, output)[0])

    def _attempt(self, step: Step, feedback: str, budget: int) -> str:
        """Call until the answer is accepted or `budget` calls are used."""
        problem = "no attempts left"
        for left in range(budget, 0, -1):
            response, problem = self._send(step, feedback, last=left == 1)
            if response is None:
                break
            if not response.success:
                if response.failure_kind in _RETRYABLE and left > 1:
                    continue
                break
            output, execution_id = self._full_output(step.id, response)
            accepted = self._accepted(step, output)
            self._save(step.id, output=output, execution_id=execution_id)
            if accepted:
                self._save(step.id, state="done", error=None)
                return ""
            problem = "the answer did not pass its check"
            feedback = problem
            if step.revises and left > 1:
                target = self.spec.steps[step.revises]
                revised = self._attempt(target, f"A reviewer said:\n{output[-4000:]}", 1)
                if revised:
                    problem = f"{target.id} could not be revised: {revised}"
                    break
                feedback = ""
        stopped = problem.endswith(_CANCELLED)
        self._save(step.id, state="cancelled" if stopped else "failed", error=problem[:500])
        return problem

    def _run_step(self, step: Step) -> None:
        used = self.steps[step.id]["attempts"]
        self._attempt(step, "", max(1, 1 + step.retries - used))

    # ----- scheduling -----

    def run(self, *, retry_unknown: bool = False, retry_failed: bool = False) -> dict[str, Any]:
        self._take_claim()
        try:
            self._audit("started", steps=len(self.steps))
            self._reconcile(retry_unknown, retry_failed)
            # A spend limit can only be kept when calls are counted one by one.
            workers = 1 if self.spec.max_cost_usd else self.spec.max_parallel
            running: dict[Future, str] = {}
            with ThreadPoolExecutor(max_workers=workers) as pool:
                while True:
                    # Renewed even while stopping, so nobody takes over a running call.
                    self.stopping = not self._renew() or self.stopping
                    for step_id in [] if self.stopping else self._ready(running):
                        if len(running) >= workers:
                            break
                        running[pool.submit(self._run_step, self.spec.steps[step_id])] = step_id
                    if not running:
                        break
                    finished, _ = wait(running, timeout=TICK_SECONDS, return_when=FIRST_COMPLETED)
                    for future in finished:
                        running.pop(future)
                        future.result()
                if self.stopping:
                    for step_id, step in self.steps.items():
                        if step["state"] == "pending":
                            self._save(step_id, state="cancelled")
        except BaseException:
            # Leave step states as they are: `resume` reconciles them.
            with closing(connect(self.db_path)) as conn:
                conn.execute(
                    "UPDATE workflow_runs SET claim_id = NULL, claim_expires = NULL, "
                    "state = 'interrupted' WHERE id = ? AND claim_id = ?",
                    (self.run_id, self.claim),
                )
            raise
        self._finish()
        return get_run(self.db_path, self.run_id)

    def _needed(self, step: Step) -> bool:
        """False when a condition says no, or when nothing is left to work with."""
        if step.when:
            source, check = step.when
            if self.steps[source]["state"] == "not_needed":
                return False
            from .eval import verify_output

            if not verify_output(check, self.steps[source]["output"])[0]:
                return False
        if step.revises and self.steps[step.revises]["state"] == "not_needed":
            return False
        return not step.needs or any(self.steps[n]["state"] == "done" for n in step.needs)

    def _ready(self, running: dict[Future, str]) -> list[str]:
        """Steps that can start now. Steps after a failure are skipped."""
        busy = set(running.values())
        while True:
            ready, settled = [], False
            for step in self.spec.steps.values():
                state = self.steps[step.id]["state"]
                if state != "pending" or step.id in busy:
                    continue
                above = {self.steps[other]["state"] for other in self.spec.ancestors[step.id]}
                if above & {"failed", "skipped"}:
                    self._save(step.id, state="skipped", error=None)
                elif above <= SETTLED and self._needed(step):
                    ready.append(step.id)
                elif above <= SETTLED:
                    self._save(step.id, state="not_needed", error=None)
                    settled = True
            # A step listed earlier in the file may be waiting for one settled just now.
            if not settled:
                return ready
