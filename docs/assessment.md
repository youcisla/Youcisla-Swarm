# Task assessment

`agent_foundry/task_assessment.py` provides cheap deterministic intent,
complexity, uncertainty, risk, clarification and strategy signals (S3-04).

- `assess_task(prompt, ...)` returns schema-v1 labels (`intent`, `complexity`,
  `uncertainty`, `risk`, `strategy`, `needs_clarification`), deterministic
  `signals`, validated reasoning controls, diagnostics and a confidence
  `label`/`basis` explicitly marked heuristic (not a calibrated probability).
  Only a SHA-256 prompt digest and character count are returned; raw prompt
  text is never persisted in the result.
- Risk detection escalates destructive/auth/credential/production requests to
  `plan_execute` even when short; complex requests without acceptance criteria
  or vague ambiguous requests recommend `clarify`.
- Supported reasoning controls are `model`, `effort` (`low|medium|high`) and
  `budget_tokens` (non-negative integer); unsupported controls are ignored with
  diagnostics and never guessed.
- Model-assisted escalation is off by default. It runs only when
  `allow_model_escalation=True`, a positive budget is available (argument or
  control), and a callback is supplied. Callback results must contain at least
  one recognized label and `tokens_used` (defaults to the reserved budget) no
  greater than the budget; empty/invalid or over-budget results fall back with
  `ESCALATION_EMPTY_OR_INVALID`/`ESCALATION_BUDGET_EXCEEDED`. Clarification,
  strategy and heuristic confidence are recomputed after accepted overrides so
  state cannot go stale. Callback failures fall back with
  `ESCALATION_FAILED:<Type>`; no raw prompt is stored.
- `enabled=False` is the rollback switch returning a direct decision with
  `ASSESSMENT_DISABLED` and no callback invocation.
- Calibration fixture `evals/assessment/calibration.json` and results
  `evals/assessment/calibration-results.json` use labels from a fresh
  independent subagent context (prompts + rubric only; no repository/code
  access), `INDEPENDENT_SUBAGENT_LABELER`; same model family, not human-labelled
  or blind qualification data. `scripts/task-assessment-calibrate.py`
  reproduces/checks all five label fields. Current honest accuracy on these 12
  cases: intent 66.7%, complexity 75.0%, uncertainty 66.7%, risk 83.3%, strategy
  100%. The gaps are reported rather than tuned away; this is a small
  dev-visible calibration set, not a general accuracy claim.
