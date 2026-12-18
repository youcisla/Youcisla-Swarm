# Skill composition

`agent_foundry/composition.py` turns ranked skill selections into a minimal,
ordered, compatible set under optional context and count limits (S3-03).

- `SkillCompositionSpec` declares `requires`, `excludes`, `provides`
  capabilities, `effects`, `context_cost`, `order_after`, `protected` and
  selection `rank`. `spec_from_manifest()` derives defaults from
  `SkillManifest` (`dependencies`, `tags`, token cost estimate) and accepts
  optional extra metadata.
- `compose_skills(selected_ids, specs, budget=..., max_skills=...)` resolves
  prerequisite closures deterministically (selection order, then id), detects
  unknown skills/requirements, cycles (including dependents of cyclic skills),
  exclusions/contradictory instructions and duplicate capability providers.
- Protected `policy`/`policy-*` skills (or specs marked protected) cannot be
  dropped by exclusions, duplicate-capability resolution or budget/count
  trimming; when mandatory protected skills alone exceed a limit, composition
  fails closed with `BUDGET_EXHAUSTED`/`MAX_SKILLS_EXCEEDED` and returns no set.
- Other conflicts keep the protected or earlier-selected skill with an explicit
  diagnostic (`EXCLUSION_CONFLICT`, `DUPLICATE_CAPABILITY`); budget/count trims
  drop later-selected non-protected skills (`BUDGET_DROP`, `MAX_SKILLS_DROP`).
- A valid single selected skill is a complete composition (single-skill
  fallback); no planner/executor contract is changed by this module.
