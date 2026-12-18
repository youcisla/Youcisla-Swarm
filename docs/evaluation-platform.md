# Evaluation platform

`agent_foundry/evaluation_platform.py` provides offline paired evaluation with
deterministic uncertainty and redacted evidence (S8-01).

- `EvaluationCase(case_id, category, input, expected_pass=None,
  split="development-visible", negative_control=False, metadata={})`
  validates suite kinds (`routing`, `activation`, `task_efficacy`,
  `governance`, `security`, `recovery`, `resource`) and splits
  (`development-visible`, `held-out`).
- `run_paired_evaluation(cases, arms, verifier=..., model_id=..., harness=...,
  config=..., seeds=..., dataset_custody=..., bootstrap_samples=...,
  bootstrap_seed=...)` requires `host_only`, `current` and `new` callables and
  evaluates every arm on identical inputs. Arms receive only `ArmInput`
  (`case_id`, `category`, `input`) — never `expected_pass`, split,
  negative-control flag or metadata — preventing held-out label leakage.
  Arm outputs may be raw values or `ArmResult(value, cost_tokens,
  latency_ms)`; arm/verifier exceptions are recorded by type only, count as
  failures for normal cases and cannot validate a negative control.
- Normal-case success compares the deterministic verifier result with the
  expected pass outcome. Negative-control cases validate the verifier
  instrument (`negative_control_validated = not verified`) and are excluded
  from arm success rates/cost-per-success; they are reported separately per
  arm (`negative_controls` counts/rate). `registry_verifier(name, spec)`
  adapts the existing deterministic `verifiers.py` registry.
- Metrics per arm (overall and per category) report normal cases, successes,
  success rate, Wilson 95% interval, cost tokens and cost per success.
  `deltas` compare `new` against `host_only` and `current` per category/all
  using seeded paired cluster bootstrap intervals (cluster from
  `metadata["cluster"]`, default case id) plus point deltas/rates.
- Evidence records case/arm identity, counted/control flags, pass/verify/error
  info, cost, latency, output SHA-256 over the redacted output and a redacted
  preview (`governance.redact_text`, including bearer/authorization patterns),
  never raw secret-bearing output. Reports include model/harness/config/
  seeds/custody/split counts, `diagnostic_only=True` and
  `qualification_claim=False`.

Limits: arms and verifiers are deterministic offline callables; no provider,
model or live harness is invoked. Bootstraps are seeded deterministic
diagnostics, not qualification gates, and dataset custody is caller metadata
only (this module does not enforce external custody).
