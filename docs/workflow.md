# Workflow contract

`agent_foundry/workflow.py` defines versioned (`schema_version: 1`) task-DAG
state with compact checkpoints (S4-02). It is a pure state machine and never
spawns workers, modifies workspaces or persists transcripts.

- `TaskSpec` declares `id`, title, `depends_on`, `acceptance`, `owner`,
  `deadline`, `budget_tokens`, `max_retries`, `files` and optional `workspace`
  metadata (never created implicitly). `TaskRun` tracks status (`pending`,
  `running`, `succeeded`, `failed`, `cancelled`, `blocked`), attempts,
  timestamps, result/error truncation, cost, partial flag and completion key.
- `validate_tasks` rejects duplicate IDs, missing dependencies, dependency
  cycles (`WORKFLOW_CYCLE`), negative budgets/retries and unordered tasks
  sharing files (`SHARED_FILE_CONFLICT`); ordered dependency chains may share
  files by design.
- `create_workflow`, `start_task`, `complete_task`, `fail_task`, `retry_task`
  and `cancel_workflow` are deterministic immutable transitions returning
  `TransitionResult` with diagnostics. Completion is idempotent for a repeated
  `completion_key` (`DUPLICATE_COMPLETION_IGNORED`); partial completion stays
  `running`, accumulates cost, and blocks dependents
  (`PARTIAL_RESULT_RECORDED`); failures retry up to `max_retries`
  (`RETRY_SCHEDULED`) then `RETRY_LIMIT_EXCEEDED`; workflow and nonzero
  per-task budgets and deadlines fail closed (task `budget_tokens=0` means no
  per-task cap while workflow budget still applies); cancellation blocks
  start/complete/fail/retry and is idempotent (`changed=False` on repeat).
- `checkpoint_to_dict` / `checkpoint` persist compact runs (status, attempts,
  bounded result/error, partial/completion key, cost, timestamps) and a task
  definition digest, without raw prompts or transcripts. `restore_checkpoint`
  validates schema, workflow name, task definitions/digest, task set, revision
  (stale older or mismatched revisions rejected with `STALE_CHECKPOINT`),
  statuses/attempts/cost/timestamps and returns `INVALID_CHECKPOINT` on
  malformed data. `CheckpointStore` is a minimal pluggable persistence
  protocol; `InMemoryCheckpointStore` copies snapshots, and
  `save_checkpoint`/`load_checkpoint` wrap it (`CHECKPOINT_NOT_FOUND` on
  missing data).

Limits: store atomicity/durability and crash recovery belong to the caller
and a future durable-state task (S6-03); no real worktree creation, merge or
executor integration is performed here.
