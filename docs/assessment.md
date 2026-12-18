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
  control), and a callback is supplied. Callback failures fall back to the
  deterministic result with `ESCALATION_FAILED:<Type>`; no raw prompt is stored.
- `enabled=False` is the rollback switch returning a direct decision with
  `ASSESSMENT_DISABLED` and no callback invocation.
- Calibration fixture `evals/assessment/calibration.json` and results
  `evals/assessment/calibration-results.json` are self-authored and
  development-visible (`SELF_AUTHORED_DEVELOPMENT_VISIBLE`), not independently
  labelled or blind qualification data. `scripts/task-assessment-calibrate.py`
  reproduces/checks the results; 12/12 self-authored cases currently match the
  declared labels, which validates rule consistency only, not real-world
  accuracy.
