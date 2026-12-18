# Sprint 7 execution plan — persistent intelligence and learning

Derived from `MASTER_IMPLEMENTATION_PLAN.md` §10 and source inspection after
Sprint 6. Offline deterministic scope; no provider call, background inference,
self-modification or production promotion.

## S7-01 Memory model

- Add additive schema v12 memory tables in `logging_db` and
  `agent_foundry/memory.py`: opt-in (default disabled) event capture for
  atomic `fact`/`behavior`/`summary` records with project scope, source/trust,
  evidence references, confidence/label, validation, freshness, expiry,
  revision and lifecycle state. Redact before persistence; bounded size; never
  persist raw transcripts, prompts or secrets. Provide inspect/export/delete
  controls and retention pruning.
- Tests: disabled default no-op, secret redaction, raw transcript rejection,
  duplicate evidence dedup, cross-project isolation, inspect/export/delete,
  stale/expired records excluded, concurrent update/revision conflict,
  poisoned/untrusted source cannot overwrite policy or trusted scope.

## S7-02 Confidence evolution

- Add `agent_foundry/confidence.py`: bounded deterministic update from
  verified successes/failures, explicit user corrections and evidence
  reliability; record before/after/reason/event IDs; duplicates ignored;
  untrusted/unverified frequency does not raise confidence; correction
  invalidates stale behavior; confidence labelled heuristic/calibrated only
  with held-out evidence and never authorizes action. Note the upstream ECC
  read-only confidence defect is not locally reproducible (no ECC module in
  repo); implement defensively with immutable update history.
- Tests: raises on verified success, lowers on failure/correction, duplicates
  no inflation, untrusted event ignored, bounded range, correction invalidates
  stale record, before/after reason recorded, confidence never authorizes.

## S7-03 Retrieval and summaries

- Add scoped deterministic memory retrieval/summary in `memory.py` (or
  `memory_retrieval.py`): query within project scope under token budget,
  freshness/expiry validation, evidence provenance, redaction; typed summary
  with file/symbol evidence and regeneration from permitted evidence; missing
  source/no-memory fallback; on-demand default vs optional background
  processing comparison (no background inference default).
- Tests: cross-project/no-memory/expired excluded, budget bound, deterministic
  ranking, summary freshness/evidence, regeneration, redaction; diagnostic
  precision/token-savings/capture-cost report clearly labelled fixture-only.

## S7-04 Promotion

- Add `agent_foundry/promotion.py`: candidates remain separate from trusted
  instructions; promotion requires provenance, validation/security/conflict
  checks, independent evaluation, and explicit trusted approval for global
  promotion or executable skill changes (cross-project recurrence is evidence,
  not authorization). Version, audit and roll back promotions via additive
  storage; untrusted/poisoned content cannot promote policy or executable
  behavior; no uncontrolled self-modification.
- Tests: rejected missing approval/provenance/evaluation/conflict/security;
  untrusted and recurrence-only rejected; trusted local/project promotion with
  approval succeeds; executable/global require explicit approval; versioning,
  audit trail and rollback restore previous active state.

## Verification

- Targeted pytest + ruff + mypy; independent spec and quality/security review;
  resolve findings; record EV-S7-0x and tracker; full `scripts/check.py --all`
  result recorded honestly (rerun when feasible); no live provider/background
  inference or self-modification claimed.
