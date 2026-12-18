# Sprint 4 execution plan — adaptive orchestration, delegation and verification

Derived from `MASTER_IMPLEMENTATION_PLAN.md` §7 and source inspection after
Sprint 3. Offline deterministic scope; no provider calls, no real host
delegation/worktree mutation without explicit authorization.

## S4-01 Strategy selection

- Add `agent_foundry/strategy.py`: deterministic selection of `direct`,
  `skill`, `plan_execute`, `parallel_independent`, `review` and `managed`
  strategies from task assessment, host capability descriptor, budget and
  nesting depth. Simplest suitable strategy wins; simple/low-risk tasks never
  request extra calls; escalation is bounded by budget/depth; unsupported host
  capabilities fall back to a documented safe strategy; cancellation state is
  represented; native planning preferred when available. No provider call.
- Tests: simple bypass (0 extra calls), risky/complex escalation, capability
  fallback, budget/depth bounds, cancellation, determinism.

## S4-02 Workflow contract

- Add `agent_foundry/workflow.py`: versioned (`schema_version: 1`) task DAG
  state with dependencies, acceptance criteria, ownership, deadlines, budgets,
  cancellation, retry and terminal states (`pending/running/succeeded/failed/
  cancelled/blocked`). Validate cycles, missing prerequisites, shared-file
  conflicts, stale work/checkpoint revision, partial results; persist compact
  checkpoints via a pluggable store (in-memory default; no raw transcript) and
  expose deterministic state transitions/idempotent retry. Reuse existing
  retry/loop concepts; native worktrees are represented as optional workspace
  metadata, not created implicitly.
- Tests: cycle/missing dependency/shared-file/stale/partial/cancellation/retry/
  budget/deadline state transitions and checkpoint roundtrip.

## S4-03 Delegation

- Add `agent_foundry/delegation.py`: roles `advisor`, `engineer`, `reviewer`
  with explicit input/output contracts, model capability/cost policy, bounded
  fan-out and depth, no uncontrolled recursive agents. Dispatch only independent
  tasks; propagate authority/budgets through an enforcement hook; if host
  enforcement is unavailable mark delegation advisory and deny risky delegation.
  Cancellation, duplicate completion, child budget exhaustion and unauthorized
  escalation are rejected deterministically. No real subagent/process is spawned.
- Tests cover each failure and successful bounded plan.

## S4-04 Verification

- Add `agent_foundry/verification.py`: spec-compliance phase then quality
  review phase, deterministic verifier/test checks before optional model judge,
  independent review required for risky/complex changes, bounded fix/review
  loops with unresolved-defect records, detection of fabricated success claims
  when deterministic checks fail, reviewer disagreement handling, trivial-task
  bypass. Compare outcomes/cost against a host-only baseline using deterministic
  task fixtures; model judges stay opt-in and never override failed deterministic
  checks.
- Tests cover all required cases; no live model call.

## Verification

- Targeted pytest + ruff + mypy + fast gates; independent review after
  implementation; evidence register EV-S4-0x and tracker update; final
  `scripts/check.py --all` before closing Sprint 4.
