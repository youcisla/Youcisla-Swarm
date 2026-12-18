# Candidate optimization

`agent_foundry/candidate_optimization.py` provides a deterministic,
offline candidate gate and immutable artifact registry inspired by
evaluation-driven optimization (S8-02). It has no DSPy dependency and never
promotes automatically.

- `OptimizationProtocol` predeclares `quality_non_inferiority_margin`,
  `min_cost_gain`, optional `min_latency_gain`, `alpha`, seeded
  `bootstrap_samples`, `max_changes` (must be exactly 1 for one bounded change
  at a time) and optional `budget_tokens`; at least one positive benefit
  threshold is required and invalid values fail construction.
- `CandidateChange(target_kind, identifier, before, after)` supports
  `description`, `skill`, `rule`, `workflow_template`.
- `evaluate_candidate(protocol, changes=..., validation_observations=...,
  final_test_observations=..., split_manifest={"train","validation",
  "final_test"}, train_observations=..., critical_checks=...,
  final_critical_checks=..., validation_budget_tokens_used=...,
  final_budget_tokens_used=..., aa_control=False)` validates non-overlapping,
  duplicate-free splits and observation membership/duplicates, counts total
  validation+final budget against the predeclared budget
  (`INCONCLUSIVE`/`BUDGET_EXHAUSTED`), rejects no/multiple changes, executes
  non-empty deterministic critical check callables on both splits (missing or
  failing checks -> `CRITICAL_TEST_FAILED`), rejects quality regression/final
  holdout failure (`QUALITY_REGRESSION`, `HOLDOUT_FAILURE`) and missing
  meaningful gain (`NO_MEANINGFUL_GAIN`).
- Quality/cost/latency intervals use a seeded paired **case-weighted**
  cluster bootstrap (resampling clusters then weighting by member cases; zero
  baseline cost/latency with positive candidate cost is a negative gain).
  Benefit requires the same single metric (cost or latency) to clear its
  threshold on both validation and final splits. A/A mode (explicit
  `aa_control=True` or identical `before == after`) rejects apparent benefit
  from noise (`AA_FALSE_WIN`) and returns `INCONCLUSIVE`/`AA_NO_DIFFERENCE`
  when there is no difference; it never accepts. Only `ACCEPT`
  (`EVIDENCE_GATES_PASSED`) requires explicit approval and reports
  `auto_promoted=False`.
- `ArtifactVersion`/`ArtifactRegistry` keep immutable versions with audit
  events. `artifact_digest` binds artifact id, kind, content, version and
  parent version, so approvals cannot be replayed to a different version or
  parent. `apply_candidate` requires an `ACCEPT` decision, matching active
  content/kind and a trusted `ApprovalRecord` with matching digest;
  `activate_new_version` enforces contiguous versions and active parent;
  `rollback` requires explicit approved target version and appends an audit
  event without mutating history.

Limits: registry is in-memory for this offline task (no automatic file/host
edits); observations and critical check callables are caller-provided fixtures;
no live provider/model/latency/quality measurement is claimed.
