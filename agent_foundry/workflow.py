"""Versioned task DAG workflow state and compact checkpoints (S4-02)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

WORKFLOW_SCHEMA_VERSION = 1
STATUSES = ("pending", "running", "succeeded", "failed", "cancelled", "blocked")
TERMINAL_STATUSES = frozenset({"succeeded", "failed", "cancelled"})


@dataclass(frozen=True)
class TaskSpec:
    id: str
    title: str = ""
    depends_on: tuple[str, ...] = ()
    acceptance: tuple[str, ...] = ()
    owner: str = ""
    deadline: float | None = None
    budget_tokens: int = 0
    max_retries: int = 0
    files: tuple[str, ...] = ()
    workspace: str = ""

    def __post_init__(self) -> None:
        if self.budget_tokens < 0:
            raise ValueError("budget_tokens must be non-negative")
        if self.max_retries < 0:
            raise ValueError("max_retries must be non-negative")


@dataclass(frozen=True)
class TaskRun:
    status: str = "pending"
    attempts: int = 0
    started_at: float | None = None
    finished_at: float | None = None
    result: str = ""
    error: str = ""
    cost_tokens: int = 0
    partial: bool = False
    completion_key: str = ""


@dataclass(frozen=True)
class WorkflowDiagnostic:
    code: str
    message: str
    task_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "task_id": self.task_id}


@dataclass(frozen=True)
class WorkflowState:
    schema_version: int = WORKFLOW_SCHEMA_VERSION
    name: str = ""
    tasks: tuple[TaskSpec, ...] = ()
    runs: Mapping[str, TaskRun] = field(default_factory=dict)
    revision: int = 0
    cancelled: bool = False
    budget_tokens: int | None = None


@dataclass(frozen=True)
class TransitionResult:
    state: WorkflowState
    diagnostics: tuple[WorkflowDiagnostic, ...] = ()
    changed: bool = False

    @property
    def ok(self) -> bool:
        return not any(
            item.code
            not in {
                "DUPLICATE_COMPLETION_IGNORED",
                "PARTIAL_RESULT_RECORDED",
                "RETRY_SCHEDULED",
            }
            for item in self.diagnostics
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": checkpoint_to_dict(self.state),
            "diagnostics": [item.to_dict() for item in self.diagnostics],
            "changed": self.changed,
            "ok": self.ok,
        }


def _spec_map(tasks: Sequence[TaskSpec]) -> dict[str, TaskSpec]:
    return {task.id: task for task in tasks}


def _reachable_dependencies(specs: Mapping[str, TaskSpec], task_id: str) -> set[str]:
    seen: set[str] = set()
    stack = list(specs[task_id].depends_on) if task_id in specs else []
    while stack:
        current = stack.pop()
        if current in seen or current not in specs:
            continue
        seen.add(current)
        stack.extend(specs[current].depends_on)
    return seen


def _find_cycle(specs: Mapping[str, TaskSpec]) -> list[str] | None:
    visiting: set[str] = set()
    visited: set[str] = set()
    path: list[str] = []

    def visit(node: str) -> list[str] | None:
        visiting.add(node)
        path.append(node)
        for dep in sorted(specs[node].depends_on):
            if dep not in specs:
                continue
            if dep in visiting:
                return [*path[path.index(dep) :], dep]
            if dep not in visited:
                found = visit(dep)
                if found:
                    return found
        path.pop()
        visiting.remove(node)
        visited.add(node)
        return None

    for node in sorted(specs):
        if node not in visited:
            found = visit(node)
            if found:
                return found
    return None


def validate_tasks(tasks: Sequence[TaskSpec]) -> list[WorkflowDiagnostic]:
    diagnostics: list[WorkflowDiagnostic] = []
    specs: dict[str, TaskSpec] = {}
    for task in tasks:
        if task.id in specs:
            diagnostics.append(
                WorkflowDiagnostic("DUPLICATE_TASK", f"duplicate task id {task.id!r}", task.id)
            )
        else:
            specs[task.id] = task
    for task in sorted(specs.values(), key=lambda item: item.id):
        for dep in task.depends_on:
            if dep not in specs:
                diagnostics.append(
                    WorkflowDiagnostic(
                        "MISSING_DEPENDENCY",
                        f"task {task.id!r} depends on unknown task {dep!r}",
                        task.id,
                    )
                )
        if task.budget_tokens < 0 or task.max_retries < 0:
            diagnostics.append(
                WorkflowDiagnostic("INVALID_TASK", "negative budget or retries", task.id)
            )
    cycle = _find_cycle(specs)
    if cycle:
        diagnostics.append(
            WorkflowDiagnostic(
                "WORKFLOW_CYCLE", "task dependency cycle: " + " -> ".join(cycle), cycle[0]
            )
        )
    ids = sorted(specs)
    for index, left_id in enumerate(ids):
        left = specs[left_id]
        left_files = set(left.files)
        if not left_files:
            continue
        left_deps = _reachable_dependencies(specs, left_id)
        for right_id in ids[index + 1 :]:
            right = specs[right_id]
            overlap = sorted(left_files & set(right.files))
            if not overlap:
                continue
            right_deps = _reachable_dependencies(specs, right_id)
            ordered = left_id in right_deps or right_id in left_deps
            if not ordered:
                diagnostics.append(
                    WorkflowDiagnostic(
                        "SHARED_FILE_CONFLICT",
                        f"tasks {left_id!r} and {right_id!r} share files without ordering: "
                        + ", ".join(overlap),
                        left_id,
                    )
                )
    diagnostics.sort(key=lambda item: (item.code, item.task_id, item.message))
    return diagnostics


def create_workflow(
    name: str,
    tasks: Sequence[TaskSpec],
    *,
    budget_tokens: int | None = None,
) -> WorkflowState:
    if budget_tokens is not None and budget_tokens < 0:
        raise ValueError("budget_tokens must be non-negative")
    diagnostics = validate_tasks(tasks)
    if diagnostics:
        raise ValueError("; ".join(item.message for item in diagnostics))
    specs = tuple(tasks)
    runs = {task.id: TaskRun() for task in specs}
    return WorkflowState(name=name, tasks=specs, runs=runs, revision=0, budget_tokens=budget_tokens)


def _tasks_digest(tasks: Sequence[TaskSpec]) -> str:
    payload = [
        {
            "id": task.id,
            "title": task.title,
            "depends_on": list(task.depends_on),
            "acceptance": list(task.acceptance),
            "owner": task.owner,
            "deadline": task.deadline,
            "budget_tokens": task.budget_tokens,
            "max_retries": task.max_retries,
            "files": list(task.files),
            "workspace": task.workspace,
        }
        for task in sorted(tasks, key=lambda item: item.id)
    ]
    rendered = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(rendered.encode("utf-8")).hexdigest()


def checkpoint_to_dict(state: WorkflowState) -> dict[str, Any]:
    """Compact checkpoint: statuses/attempts/results only, no raw transcripts."""
    return {
        "schema_version": WORKFLOW_SCHEMA_VERSION,
        "name": state.name,
        "tasks_digest": _tasks_digest(state.tasks),
        "revision": state.revision,
        "cancelled": state.cancelled,
        "runs": {
            task_id: {
                "status": run.status,
                "attempts": run.attempts,
                "result": run.result[:500],
                "error": run.error[:200],
                "partial": run.partial,
                "completion_key": run.completion_key,
                "cost_tokens": run.cost_tokens,
                "started_at": run.started_at,
                "finished_at": run.finished_at,
            }
            for task_id, run in sorted(state.runs.items())
        },
    }


def restore_checkpoint(
    state: WorkflowState,
    checkpoint: Mapping[str, Any],
    *,
    expected_revision: int | None = None,
) -> TransitionResult:
    diagnostics: list[WorkflowDiagnostic] = []
    if checkpoint.get("schema_version") != WORKFLOW_SCHEMA_VERSION:
        diagnostics.append(
            WorkflowDiagnostic("UNSUPPORTED_CHECKPOINT", "checkpoint schema version mismatch")
        )
        return TransitionResult(state, tuple(diagnostics), False)
    if checkpoint.get("name") != state.name:
        diagnostics.append(
            WorkflowDiagnostic("CHECKPOINT_MISMATCH", "checkpoint workflow name mismatch")
        )
        return TransitionResult(state, tuple(diagnostics), False)
    if checkpoint.get("tasks_digest") != _tasks_digest(state.tasks):
        diagnostics.append(
            WorkflowDiagnostic("CHECKPOINT_MISMATCH", "checkpoint task definitions mismatch")
        )
        return TransitionResult(state, tuple(diagnostics), False)
    revision = checkpoint.get("revision")
    if not isinstance(revision, int) or revision < 0:
        diagnostics.append(
            WorkflowDiagnostic("INVALID_CHECKPOINT", "checkpoint revision is invalid")
        )
        return TransitionResult(state, tuple(diagnostics), False)
    if revision < state.revision:
        diagnostics.append(
            WorkflowDiagnostic(
                "STALE_CHECKPOINT",
                f"checkpoint revision {revision} is older than state revision {state.revision}",
            )
        )
        return TransitionResult(state, tuple(diagnostics), False)
    if expected_revision is not None and revision != expected_revision:
        diagnostics.append(
            WorkflowDiagnostic(
                "STALE_CHECKPOINT",
                f"checkpoint revision {revision} != expected revision {expected_revision}",
            )
        )
        return TransitionResult(state, tuple(diagnostics), False)
    raw_runs = checkpoint.get("runs")
    if not isinstance(raw_runs, Mapping):
        diagnostics.append(WorkflowDiagnostic("INVALID_CHECKPOINT", "checkpoint runs missing"))
        return TransitionResult(state, tuple(diagnostics), False)
    expected_ids = {task.id for task in state.tasks}
    if set(raw_runs) != expected_ids:
        diagnostics.append(
            WorkflowDiagnostic("INVALID_CHECKPOINT", "checkpoint task set does not match workflow")
        )
        return TransitionResult(state, tuple(diagnostics), False)
    runs: dict[str, TaskRun] = {}
    for task in state.tasks:
        raw = raw_runs.get(task.id)
        if not isinstance(raw, Mapping):
            diagnostics.append(
                WorkflowDiagnostic(
                    "INVALID_CHECKPOINT", f"checkpoint missing run for task {task.id!r}", task.id
                )
            )
            return TransitionResult(state, tuple(diagnostics), False)
        status = str(raw.get("status", "pending"))
        if status not in STATUSES:
            diagnostics.append(
                WorkflowDiagnostic("INVALID_CHECKPOINT", f"invalid task status {status!r}", task.id)
            )
            return TransitionResult(state, tuple(diagnostics), False)
        raw_attempts = raw.get("attempts", 0)
        if isinstance(raw_attempts, bool) or not isinstance(raw_attempts, int) or raw_attempts < 0:
            diagnostics.append(
                WorkflowDiagnostic("INVALID_CHECKPOINT", "invalid checkpoint attempts", task.id)
            )
            return TransitionResult(state, tuple(diagnostics), False)
        for key in ("result", "error", "completion_key"):
            if key in raw and not isinstance(raw[key], str):
                diagnostics.append(
                    WorkflowDiagnostic("INVALID_CHECKPOINT", f"invalid checkpoint {key}", task.id)
                )
                return TransitionResult(state, tuple(diagnostics), False)
        if "partial" in raw and not isinstance(raw["partial"], bool):
            diagnostics.append(
                WorkflowDiagnostic("INVALID_CHECKPOINT", "invalid checkpoint partial flag", task.id)
            )
            return TransitionResult(state, tuple(diagnostics), False)
        raw_cost = raw.get("cost_tokens", 0)
        if not isinstance(raw_cost, int) or isinstance(raw_cost, bool) or raw_cost < 0:
            diagnostics.append(
                WorkflowDiagnostic("INVALID_CHECKPOINT", "invalid checkpoint cost", task.id)
            )
            return TransitionResult(state, tuple(diagnostics), False)
        timestamps: dict[str, float | None] = {}
        for key in ("started_at", "finished_at"):
            value = raw.get(key)
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0
            ):
                diagnostics.append(
                    WorkflowDiagnostic("INVALID_CHECKPOINT", f"invalid checkpoint {key}", task.id)
                )
                return TransitionResult(state, tuple(diagnostics), False)
            timestamps[key] = None if value is None else float(value)
        runs[task.id] = TaskRun(
            status=status,
            attempts=raw_attempts,
            started_at=timestamps["started_at"],
            finished_at=timestamps["finished_at"],
            result=str(raw.get("result", "")),
            error=str(raw.get("error", "")),
            cost_tokens=raw_cost,
            partial=bool(raw.get("partial", False)),
            completion_key=str(raw.get("completion_key", "")),
        )
    restored = replace(
        state,
        runs=runs,
        revision=revision,
        cancelled=bool(checkpoint.get("cancelled", False)),
    )
    return TransitionResult(restored, (), True)


def checkpoint(state: WorkflowState) -> dict[str, Any]:
    return checkpoint_to_dict(state)


class CheckpointStore(Protocol):
    """Minimal pluggable checkpoint persistence (callers own atomicity)."""

    def save(self, name: str, checkpoint: Mapping[str, Any]) -> None: ...

    def load(self, name: str) -> Mapping[str, Any] | None: ...


class InMemoryCheckpointStore:
    """Default in-memory store; snapshots are copied to avoid aliasing."""

    def __init__(self) -> None:
        self._items: dict[str, dict[str, Any]] = {}

    def save(self, name: str, checkpoint: Mapping[str, Any]) -> None:
        self._items[name] = deepcopy(dict(checkpoint))

    def load(self, name: str) -> Mapping[str, Any] | None:
        item = self._items.get(name)
        return deepcopy(item) if item is not None else None


def save_checkpoint(state: WorkflowState, store: CheckpointStore) -> dict[str, Any]:
    snapshot = checkpoint_to_dict(state)
    store.save(state.name, snapshot)
    return snapshot


def load_checkpoint(
    state: WorkflowState,
    store: CheckpointStore,
    *,
    expected_revision: int | None = None,
) -> TransitionResult:
    snapshot = store.load(state.name)
    if snapshot is None:
        return TransitionResult(
            state,
            (WorkflowDiagnostic("CHECKPOINT_NOT_FOUND", "checkpoint not found"),),
            False,
        )
    return restore_checkpoint(state, snapshot, expected_revision=expected_revision)


def _spent(state: WorkflowState) -> int:
    return sum(run.cost_tokens for run in state.runs.values())


def _reserved(state: WorkflowState) -> int:
    specs = _spec_map(state.tasks)
    return sum(
        specs[task_id].budget_tokens
        for task_id, run in state.runs.items()
        if run.status == "running" and task_id in specs
    )


def runnable_tasks(state: WorkflowState) -> list[str]:
    if state.cancelled:
        return []
    ready: list[str] = []
    for task in sorted(state.tasks, key=lambda item: item.id):
        run = state.runs.get(task.id, TaskRun())
        if run.status != "pending":
            continue
        if all(state.runs.get(dep, TaskRun()).status == "succeeded" for dep in task.depends_on):
            ready.append(task.id)
    return ready


def _bump(state: WorkflowState, task_id: str, run: TaskRun) -> WorkflowState:
    runs = dict(state.runs)
    runs[task_id] = run
    return replace(state, runs=runs, revision=state.revision + 1)


def start_task(
    state: WorkflowState,
    task_id: str,
    *,
    now: float = 0.0,
    expected_revision: int | None = None,
) -> TransitionResult:
    if state.cancelled:
        return TransitionResult(
            state, (WorkflowDiagnostic("WORKFLOW_CANCELLED", "workflow is cancelled", task_id),)
        )
    if expected_revision is not None and state.revision != expected_revision:
        return TransitionResult(
            state,
            (
                WorkflowDiagnostic(
                    "STALE_WORKFLOW_REVISION",
                    f"revision {state.revision} != expected {expected_revision}",
                    task_id,
                ),
            ),
        )
    specs = _spec_map(state.tasks)
    if task_id not in specs:
        return TransitionResult(
            state, (WorkflowDiagnostic("UNKNOWN_TASK", f"unknown task {task_id!r}", task_id),)
        )
    run = state.runs.get(task_id, TaskRun())
    if run.status != "pending":
        return TransitionResult(
            state,
            (
                WorkflowDiagnostic(
                    "INVALID_TRANSITION",
                    f"cannot start task in status {run.status!r}",
                    task_id,
                ),
            ),
        )
    incomplete = [
        dep
        for dep in specs[task_id].depends_on
        if state.runs.get(dep, TaskRun()).status != "succeeded"
    ]
    if incomplete:
        return TransitionResult(
            state,
            (
                WorkflowDiagnostic(
                    "PREREQUISITES_INCOMPLETE",
                    "waiting on: " + ", ".join(sorted(incomplete)),
                    task_id,
                ),
            ),
        )
    spec = specs[task_id]
    if spec.deadline is not None and now > spec.deadline:
        failed = replace(
            run,
            status="failed",
            attempts=run.attempts + 1,
            error="DEADLINE_EXCEEDED",
            finished_at=now,
        )
        return TransitionResult(
            _bump(state, task_id, failed),
            (WorkflowDiagnostic("DEADLINE_EXCEEDED", "task deadline passed", task_id),),
            True,
        )
    if state.budget_tokens is not None and (
        _spent(state) + _reserved(state) + spec.budget_tokens > state.budget_tokens
    ):
        failed = replace(run, status="blocked", attempts=run.attempts + 1, error="BUDGET_EXHAUSTED")
        return TransitionResult(
            _bump(state, task_id, failed),
            (WorkflowDiagnostic("BUDGET_EXHAUSTED", "workflow budget exhausted", task_id),),
            True,
        )
    running = replace(run, status="running", attempts=run.attempts + 1, started_at=now)
    return TransitionResult(_bump(state, task_id, running), (), True)


def complete_task(
    state: WorkflowState,
    task_id: str,
    *,
    result: str = "",
    cost_tokens: int = 0,
    now: float = 0.0,
    completion_key: str = "",
    partial: bool = False,
) -> TransitionResult:
    if state.cancelled:
        return TransitionResult(
            state, (WorkflowDiagnostic("WORKFLOW_CANCELLED", "workflow is cancelled", task_id),)
        )
    if cost_tokens < 0:
        raise ValueError("cost_tokens must be non-negative")
    if task_id not in state.runs:
        return TransitionResult(
            state, (WorkflowDiagnostic("UNKNOWN_TASK", f"unknown task {task_id!r}", task_id),)
        )
    run = state.runs[task_id]
    if completion_key and run.completion_key == completion_key and run.status == "succeeded":
        return TransitionResult(
            state,
            (
                WorkflowDiagnostic(
                    "DUPLICATE_COMPLETION_IGNORED",
                    "duplicate completion with same key ignored",
                    task_id,
                ),
            ),
            False,
        )
    if run.status in TERMINAL_STATUSES:
        return TransitionResult(
            state,
            (
                WorkflowDiagnostic(
                    "DUPLICATE_COMPLETION",
                    f"task already terminal in status {run.status!r}",
                    task_id,
                ),
            ),
            False,
        )
    if run.status != "running":
        return TransitionResult(
            state,
            (
                WorkflowDiagnostic(
                    "INVALID_TRANSITION",
                    f"cannot complete task in status {run.status!r}",
                    task_id,
                ),
            ),
        )
    specs = _spec_map(state.tasks)
    spec = specs[task_id]
    if spec.deadline is not None and now > spec.deadline:
        failed = replace(run, status="failed", error="DEADLINE_EXCEEDED", finished_at=now)
        return TransitionResult(
            _bump(state, task_id, failed),
            (WorkflowDiagnostic("DEADLINE_EXCEEDED", "task deadline passed", task_id),),
            True,
        )
    task_remaining = spec.budget_tokens - run.cost_tokens
    if spec.budget_tokens > 0 and cost_tokens > task_remaining:
        failed = replace(
            run,
            status="failed",
            error="BUDGET_EXHAUSTED",
            cost_tokens=run.cost_tokens + max(0, task_remaining),
            finished_at=now,
        )
        return TransitionResult(
            _bump(state, task_id, failed),
            (
                WorkflowDiagnostic(
                    "BUDGET_EXHAUSTED", "task completion exceeds task budget", task_id
                ),
            ),
            True,
        )
    if state.budget_tokens is not None and _spent(state) + cost_tokens > state.budget_tokens:
        failed = replace(
            run,
            status="failed",
            error="BUDGET_EXHAUSTED",
            cost_tokens=max(0, state.budget_tokens - _spent(state)),
            finished_at=now,
        )
        return TransitionResult(
            _bump(state, task_id, failed),
            (WorkflowDiagnostic("BUDGET_EXHAUSTED", "task completion exceeds budget", task_id),),
            True,
        )
    if partial:
        updated = replace(
            run,
            partial=True,
            result=result[:500],
            cost_tokens=run.cost_tokens + cost_tokens,
        )
        return TransitionResult(
            _bump(state, task_id, updated),
            (
                WorkflowDiagnostic(
                    "PARTIAL_RESULT_RECORDED",
                    "partial result recorded; task remains running",
                    task_id,
                ),
            ),
            True,
        )
    done = replace(
        run,
        status="succeeded",
        result=result[:500],
        partial=False,
        cost_tokens=run.cost_tokens + cost_tokens,
        finished_at=now,
        completion_key=completion_key or run.completion_key,
    )
    return TransitionResult(_bump(state, task_id, done), (), True)


def fail_task(
    state: WorkflowState,
    task_id: str,
    *,
    error: str = "",
    now: float = 0.0,
    allow_retry: bool = True,
) -> TransitionResult:
    if state.cancelled:
        return TransitionResult(
            state, (WorkflowDiagnostic("WORKFLOW_CANCELLED", "workflow is cancelled", task_id),)
        )
    if task_id not in state.runs:
        return TransitionResult(
            state, (WorkflowDiagnostic("UNKNOWN_TASK", f"unknown task {task_id!r}", task_id),)
        )
    specs = _spec_map(state.tasks)
    run = state.runs[task_id]
    if run.status not in {"running", "pending"}:
        return TransitionResult(
            state,
            (
                WorkflowDiagnostic(
                    "INVALID_TRANSITION", f"cannot fail task in status {run.status!r}", task_id
                ),
            ),
        )
    if allow_retry and run.attempts <= specs[task_id].max_retries and run.status == "running":
        retry = replace(run, status="pending", error=error[:200], started_at=None)
        return TransitionResult(
            _bump(state, task_id, retry),
            (WorkflowDiagnostic("RETRY_SCHEDULED", "task scheduled for retry", task_id),),
            True,
        )
    failed = replace(run, status="failed", error=error[:200], finished_at=now)
    return TransitionResult(_bump(state, task_id, failed), (), True)


def retry_task(state: WorkflowState, task_id: str) -> TransitionResult:
    if state.cancelled:
        return TransitionResult(
            state, (WorkflowDiagnostic("WORKFLOW_CANCELLED", "workflow is cancelled", task_id),)
        )
    if task_id not in state.runs:
        return TransitionResult(
            state, (WorkflowDiagnostic("UNKNOWN_TASK", f"unknown task {task_id!r}", task_id),)
        )
    specs = _spec_map(state.tasks)
    run = state.runs[task_id]
    if run.status not in {"failed", "blocked"}:
        return TransitionResult(
            state,
            (
                WorkflowDiagnostic(
                    "INVALID_TRANSITION",
                    f"cannot retry task in status {run.status!r}",
                    task_id,
                ),
            ),
        )
    if run.attempts > specs[task_id].max_retries:
        return TransitionResult(
            state,
            (WorkflowDiagnostic("RETRY_LIMIT_EXCEEDED", "retry budget exhausted", task_id),),
        )
    retried = replace(run, status="pending", error="", started_at=None, finished_at=None)
    return TransitionResult(
        _bump(state, task_id, retried),
        (WorkflowDiagnostic("RETRY_SCHEDULED", "task scheduled for retry", task_id),),
        True,
    )


def cancel_workflow(state: WorkflowState, *, now: float = 0.0) -> TransitionResult:
    if state.cancelled:
        return TransitionResult(
            state,
            (WorkflowDiagnostic("WORKFLOW_CANCELLED", "workflow already cancelled"),),
            False,
        )
    runs = {
        task_id: (
            replace(run, status="cancelled", finished_at=now)
            if run.status in {"pending", "running"}
            else run
        )
        for task_id, run in state.runs.items()
    }
    cancelled = replace(state, runs=runs, cancelled=True, revision=state.revision + 1)
    return TransitionResult(
        cancelled, (WorkflowDiagnostic("WORKFLOW_CANCELLED", "workflow cancelled"),), True
    )


def workflow_terminal_state(state: WorkflowState) -> str:
    if state.cancelled:
        return "cancelled"
    statuses = [run.status for run in state.runs.values()]
    if statuses and all(status == "succeeded" for status in statuses):
        return "succeeded"
    if any(status == "running" for status in statuses):
        return "running"
    if any(status in {"failed", "blocked"} for status in statuses):
        return "failed"
    return "pending"
