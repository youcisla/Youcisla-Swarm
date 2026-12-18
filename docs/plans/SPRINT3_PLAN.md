# Sprint 3 execution plan — skills, agents and intelligent routing

Derived from `MASTER_IMPLEMENTATION_PLAN.md` §6 and repository inspection after
Sprint 2. Offline deterministic scope; no provider calls or live model routing.

## S3-01 Catalog audit

- Add `agent_foundry/catalog_audit.py` and `scripts/catalog-audit.py`
  (`--check`, `--json`, `--out`), plus generated `evals/catalog/audit.json`.
- Inventory every skill, agent, hook, workflow, reference and executable
  resource with deterministic fields: id/kind/path/purpose, trigger clause,
  token footprint, dependencies/tags, overlapping skills/conflicts, source/
  trust, maturity (`core`/`verified`/`experimental`/`deprecated`), evidence
  tier/hash, harness compatibility and recommendation
  (`retain`/`improve`/`merge`/`split`/`deprecate`).
- Detect broken relative references, untracked executable resources, duplicate
  capabilities/triggers and stale evidence; lint/frontmatter remains owned by
  existing checks.
- Tests: full repo counts (41 skills, 3 agents), deterministic output,
  `--check` drift, fixture mutations for broken reference/invalid skill/
  duplicate capability/deprecated tier.

## S3-02 Routing

- Add `agent_foundry/router_variants.py` with deterministic lexical, word
  N-gram, rule-trigger and negative-aware first-pass scorers, optional
  body-aware reranking disabled by default, abstain thresholds and no always-on
  LLM router. Compare modes via `scripts/routing-compare.py` on the existing
  frozen benchmark without altering frozen inputs; write
  `evals/routing/mode-comparison.json` with precision/recall/top-1/top-3/
  false/missed activation/multi-label coverage/abstention/latency/false-load
  tokens and regression/qualification separation.
- Tests: deterministic scorers, abstention/clarification on ambiguity, negative
  handling, synthetic near-duplicate catalog, frozen benchmark comparison
  reproducibility, no provider call.

## S3-03 Skill composition

- Add `agent_foundry/composition.py` to select a minimal compatible skill set
  under a context budget from declared dependencies, exclusions, effects and
  capability tags; detect unknown skills, cycles, contradictory instructions,
  duplicate capabilities, budget exhaustion and protected policy precedence;
  deterministic topological order with lexical tie-breaks and single-skill
  fallback.
- Tests cover every failure mode and deterministic ordering; no change to
  existing planner/routing contracts.

## S3-04 Task assessment

- Add `agent_foundry/task_assessment.py` and calibration artifact
  `evals/assessment/calibration.json` (self-authored, development-visible
  disclosed): cheap deterministic intent/complexity/uncertainty/risk signals,
  ambiguity/clarification detection, risk-keyword escalation, strategy
  recommendation and heuristic confidence explicitly separated from
  probabilities. Model-assisted escalation only behind an explicit opt-in flag
  and budget; unsupported controls fall back deterministically; decisions
  persist no raw prompt text.
- Tests: simple bypass, risky short request, ambiguous multi-step request,
  malformed/empty prompt, calibration accuracy/diagnostics, unsupported
  reasoning controls, opt-in budget gate, rollback flag, no raw prompt stored.

## Verification

- Targeted pytest + ruff + mypy + fast gates; independent review after
  implementation; evidence register EV-S3-0x and tracker update; final
  `scripts/check.py --all` before closing Sprint 3.
