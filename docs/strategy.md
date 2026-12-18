# Strategy selection

`agent_foundry/strategy.py` deterministically chooses the simplest suitable
orchestration strategy from task assessment, host capabilities, token budget
and nesting depth (S4-01). It performs no provider call or host mutation.

- `select_strategy(prompt, *, assessment=None, capabilities=None,
  budget_tokens=0, depth=0, max_depth=2, allow_managed=False,
  native_planning=None, cancelled=False, fanout_requested=1)` returns the
  strategies `direct`, `skill`, `plan_execute`, `parallel_independent`,
  `review` or `managed`, plus `extra_call_budget`, `reason_codes`, diagnostics,
  `fallback_used`, `bounded` and cancelled state.
- Simple low-risk tasks and clarification-required tasks return `direct` with
  zero extra calls. High-risk/complex tasks escalate only when
  `allow_managed=True`; `parallel_independent` requires an explicit parallel
  hint or `fanout_requested > 1` and is avoided at high risk.
- Assessment input is validated fail-closed: unknown strategy names fall back
  to `skill` (`UNKNOWN_ASSESSMENT_STRATEGY`), `managed` requires
  `allow_managed=True` (`MANAGED_NOT_ALLOWED`), and a `direct` assessment is
  only honored for low-risk/simple tasks (`DIRECT_UNSAFE_ASSESSMENT`).
- Non-zero budgets allow `max(1, min(8, budget_tokens // 1000))` extra calls;
  each strategy's request is capped (plan 1, review 2, parallel fan-out up to
  4, managed 4). A zero budget records `zero-extra-call-budget` and requests
  none.
- Host capability checks treat omitted or unknown descriptors as unsupported
  (`agents` capability for review/parallel/managed) and fall back to
  `plan_execute`/`skill` with `HOST_CAPABILITY_FALLBACK:<capability>`;
  reaching `max_depth` drops parallel/review/managed to `plan_execute` with
  `DEPTH_BOUND_FALLBACK`.
- Native planning is preferred when `native_planning=True`: `plan_execute`
  requests zero extra planning calls and records `native-planning-preferred`
  with `planning_source="native"`; `False` records
  `native-planning-unavailable`; `None` leaves planning source unspecified.
- Cancellation accepts a bool, callable or event-like object; a cancelled
  decision returns `direct`, zero calls and `CANCELLED`. `describe_decision`
  formats a compact explanation.

Limits: selection is advisory planning data only; it does not dispatch skills,
agents or workflows and is not wired into the executor/loop. No live
provider, host or worktree behavior is verified.
