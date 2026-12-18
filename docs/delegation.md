# Delegation planning

`agent_foundry/delegation.py` validates bounded delegation plans for
`advisor`, `engineer` and `reviewer` roles (S4-03). It never spawns agents,
processes or host tasks.

- `DelegationPolicy` sets `max_fanout`, `max_depth`, allowed model aliases per
  role (resolved through `model_catalog`, active models only) and whether
  unknown models are allowed. `DelegationTask` requires a role, objective,
  expected outputs, model, budget, authority map and optional files/inputs.
- `plan_delegation` rejects cancelled requests, depth limits, incomplete
  contracts, unknown roles, duplicate tasks, already-completed task IDs,
  non-independent tasks sharing files, disallowed/unavailable models,
  unauthorized authority escalation beyond `parent_authority`, unknown or
  non-boolean authority keys/values (rejected with
  `UNAUTHORIZED_ESCALATION`, never forwarded), and parent or per-task budget
  overruns. Authority keys are `write_files`, `network`, `execute` and
  `delegate`. Duplicate IDs are tracked even when the first instance was
  rejected, so later instances are also rejected.
- When `host_enforcement_available` is false, risky authority (any of those
  keys) is denied with `ADVISORY_ONLY_RISKY_DENIED`; read-only work may be
  accepted but is marked `advisory` with `ADVISORY_ONLY`. Accepted items carry
  model ID, child depth and enforcement mode.
- `complete_delegation` tracks completion deterministically: unknown tasks,
  duplicate completions, cancelled states, budget overruns and advisory
  results are recorded; `cancel_delegation` marks the state cancelled.

Limits: the host enforcement flag and authority attrs are trusted caller
inputs; this module is planning/accounting only and is not connected to an
actual subagent runtime. Recursive delegation is bounded by `max_depth` in
planning but cannot be enforced without a host runtime.
