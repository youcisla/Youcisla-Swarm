# Sprint 8 execution plan — evaluation-driven optimization

Derived from `MASTER_IMPLEMENTATION_PLAN.md` §11 and source inspection after
Sprint 7. Offline deterministic scope; no live provider/model calls, external
benchmark import, automatic promotion or claimed qualification from synthetic
fixtures.

## S8-01 Evaluation platform

- Add `agent_foundry/evaluation_platform.py`: suite categories (`routing`,
  `activation`, `task_efficacy`, `governance`, `security`, `recovery`,
  `resource`) with paired host-only/current/new arms evaluated on identical
  case/model/harness/config/seed metadata; deterministic verifier and
  negative controls; held-out vs development-visible labels, independent
  dataset custody metadata, redacted raw evidence; Wilson intervals and seeded
  paired cluster/bootstrap difference intervals; sample-size and uncertainty
  reporting. No aggregate external benchmark import.
- Tests: paired matching, per-category metrics, negative controls, deterministic
  reproducibility, redacted evidence, held-out labeling, malformed arm
  rejection, uncertainty bounds.

## S8-02 Candidate optimization

- Expand AF-007 only as offline deterministic candidate proposal/evaluation
  (no mandatory DSPy dependency): immutable candidate artifact, one bounded
  change at a time for description/skill/rule/workflow templates, separate
  train/validation/final-test splits, A/A noise control, predeclared quality
  non-inferiority margin and minimum meaningful cost/latency gain, seeded
  paired/uncertainty bounds, deterministic critical tests mandatory, ACCEPT
  only when quality preserved and benefit shown (otherwise REJECT/INCONCLUSIVE),
  budget exhaustion inconclusive, explicit approval required for activation,
  versioned active artifact with rollback. No automatic promotion.
- Tests: worsened candidate, holdout/final failure, A/A false win, budget
  exhaustion, missing critical test, approval required, version/rollback,
  malformed/multi-change rejection.

## S8-03 Skill efficacy and calibration

- Add `agent_foundry/skill_efficacy.py`: compare curated skill arms with
  no-skill baseline on deterministic fixture suites, report success deltas
  including negative deltas, per-domain/per-harness outcomes, cost per success;
  judge agreement against deterministic/human labels (accuracy, per-label and
  Cohen's kappa). Keep qualification gates separate from diagnostic results and
  never import external benchmark aggregates as Foundry results.
- Tests: negative delta visible, domain/harness breakdown, cost per success,
  judge agreement high/low, diagnostics separated from gates, no external
  aggregate claims.

## Verification

- Targeted pytest + ruff + mypy; independent spec and quality/security review;
  resolve findings; record EV-S8-0x and tracker; full `scripts/check.py --all`
  result recorded honestly when run. No live provider, external benchmark,
  automatic promotion or released-artifact claim is made.
