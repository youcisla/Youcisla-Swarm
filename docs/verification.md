# Verification workflow

`agent_foundry/verification.py` provides phased verification with bounded fix
loops (S4-04) and wraps existing deterministic verifiers through
`registry_check`.

- `verify_change(target, *, spec_checks, deterministic_checks, quality_checks,
  independent_reviewers, model_judge, fix, max_fix_iterations=2, risk="low",
  complexity="simple", trivial=False, claim_complete=True,
  baseline_cost_tokens=0)` runs phases in order: spec compliance, deterministic
  checks, optional quality checks, independent reviewers for risky/complex
  changes, then an opt-in model judge. Deterministic checks are mandatory
  unless the change is explicitly trivial and low-risk/simple (`bypass_used`).
- Missing deterministic evidence fails with `NO_DETERMINISTIC_EVIDENCE`;
  claiming completion without it adds `FABRICATED_SUCCESS` (and is flagged when
  checks fail despite a success claim). Failed deterministic checks never reach
  or are overridden by a model judge; judge failures are recorded as
  `MODEL_JUDGE_FAILED`.
- Risky or complex changes require independent reviewers
  (`INDEPENDENT_REVIEW_REQUIRED`); reviewer disagreement blocks the result
  (`REVIEWER_DISAGREEMENT`, status `blocked`). Other failures leave bounded
  `unresolved_defects` with status `failed`.
- `fix` runs at most `max_fix_iterations` times after failed checks or a failed
  judge, then phases are re-run; a failed fix records `FIX_FAILED` in both
  paths. Defects/fabrication/disagreement flags are per-attempt: a later
  successful attempt clears them from the final result while `attempts` keeps
  the history. Verdicts are strict: only `CheckResult`, booleans or a boolean
  `passed` field/tuple are accepted; truthy strings or malformed verdicts fail
  closed (`invalid-check-verdict`).
- Results include attempts, phase outcomes, defects, reviewer disagreement,
  judge/fabrication flags and token/call cost with baseline delta.
  `compare_with_baseline` compares candidate vs. baseline success/cost
  deterministically, and `deterministic_baseline_report` runs three synthetic
  deterministic fixtures (trivial bypass, passing check, failing check)
  against recorded synthetic host-only and existing-Foundry baselines.

Limits: model judges and independent reviewers are caller-supplied callables;
no live model or network call is made by this module. Baseline fixture numbers
are synthetic deterministic placeholders, not a live task-success/cost
benchmark; cost comparison uses caller-reported tokens, not provider billing.
