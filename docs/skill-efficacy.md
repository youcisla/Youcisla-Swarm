# Skill efficacy and judge agreement

`agent_foundry/skill_efficacy.py` provides diagnostic fixture comparisons of
curated skills against a no-skill baseline and judge-label agreement statistics
(S8-03).

- `EfficacyObservation(case_id, skill_id, domain, harness, baseline_success,
  skill_success, baseline_cost_tokens, skill_cost_tokens)` feeds
  `evaluate_skill_efficacy(observations)`. Observations must have unique case
  IDs. Reports
  include overall, per-skill, per-domain, per-harness and per-skill-domain-
  harness case counts, baseline vs with-skill success rates, success deltas
  computed from unrounded rates, explicit `negative_delta` flags based on
  exact success counts (so tiny rates or large samples are not rounded away)
  and `negative_deltas` listing, token totals and cost per success (`None`
  when there are no successes). Reports set `diagnostic_only=True`,
  `qualification_gates_evaluated=False`, `qualification_claim=False` and
  `external_aggregates_imported=False`.
- `judge_agreement(judge_labels, reference_labels, labels=...,
  reference_provenance="deterministic"|"human"|"unspecified")` reports
  sample count, accuracy, per-label precision/recall/counts and Cohen's kappa
  over the full observed label union (a `labels` list only adds categories, it
  never drops observed labels), plus the same diagnostic/qualification flags
  and reference provenance.

Limits: inputs are deterministic fixture outcomes; no live model/harness or
external skill benchmark aggregate (including SkillsBench or similar) is
imported as Foundry evidence. These diagnostics are kept separate from
qualification gates and from self-assessed quality scores.
