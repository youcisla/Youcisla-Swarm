# Durable execution state

`agent_foundry/durable.py` adds additive SQLite tables (`durable_runs`,
`durable_steps`, schema v11) to the existing logging database for transactional
claims, revision checks, idempotency keys and explicit unknown-outcome handling
(S6-03). Local claims coordinate one writer for a run; they are not a
distributed lock or an exactly-once guarantee for external side effects.

- `DurableStep` declares a step key, an idempotency key (defaults to step key)
  and `idempotent` (default `False` for safety). Idempotency keys are unique
  per project across runs; `create_run` returns `IDEMPOTENCY_KEY_CONFLICT` on
  reuse, and `lookup_idempotency` exposes the recorded step identity.
  `create_run` requires project/run/digest and at least one unique step; same
  digest replays `EXISTING`, a different digest returns `CONFLICT`.
- `claim_run` atomically claims a `planned` (or retryable) run with a TTL,
  optional `expected_revision`, and returns `RUN_NOT_FOUND`, `CLAIM_ACTIVE`,
  `TERMINAL`, `UNKNOWN_OUTCOME_BLOCKED`, `STALE_CLAIM_RECOVERY_REQUIRED`,
  `RECOVERY_REQUIRED` or `CORRUPT_RECORD` instead of double dispatch.
- `start_step` -> `record_effect` -> `commit_step` separates external effect
  outcome persistence from final commit (run states `planned`, `running`,
  `effect_recorded`, `committed`, `failed`, `unknown_outcome`, `cancelled`;
  step states `pending`, `started`, `effect_observed`, `committed`, `failed`,
  `unknown_outcome`). Stale claim IDs are rejected (`STALE_CLAIM`); expired
  claims require recovery.
- `interrupt_run` marks a started step/run `unknown_outcome` on provider
  interruption. `recover_run` refuses a live claim (including while
  `effect_recorded`), resets started `idempotent=True` steps to `pending` for
  safe retry (`RECOVERED_IDEMPOTENT_RETRY`), marks started non-idempotent work
  `unknown_outcome` (no blind retry), commits durably recorded effects
  (`effect_observed`) without replay, and resets untouched plans to `planned`.
  `reconcile_run` requires external evidence (`effect_confirmed`, `no_effect`)
  or `resolution="idempotency"` with an `external_lookup(idempotency_key)`
  callback; unknown steps never become retryable without reconciliation.
  `cancel_run` refuses in-flight/effect-recorded/unknown runs
  (`IN_FLIGHT_EFFECT_RECOVERY_REQUIRED`/`UNKNOWN_OUTCOME_BLOCKED`) rather than
  orphaning effects.
- Corrupted run/step states fail closed (`CORRUPT_RECORD`) across claim,
  recover, reconcile, interrupt, commit/record, and cancel. `backup_database`
  and `restore_database` use the SQLite backup API for disposable
  migration/rehearsal snapshots; tests cover v10->v11 additive migration and
  restore preserving existing rows. No destructive migration is performed.
