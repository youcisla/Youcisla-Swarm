# Confidence evolution

`agent_foundry/confidence.py` defines bounded, auditable confidence updates
for learned memory (S7-02). Confidence is a heuristic signal and never
authorizes an action (`never_authorizes=True`).

- `evolve_confidence(current, events, already_applied=(), heuristic=True)`
  clamps the starting/current value to `[0.05, 0.95]` and applies
  `verified_success`, `verified_failure` and `user_correction` events once
  each, weighted by `reliability` in `[0, 1]` (success +0.12 × reliability;
  failure -0.20 × reliability; explicit correction -0.35 × reliability and
  marks `invalidated=True`). All results stay clamped to `[0.05, 0.95]`.
- `ConfidenceEvent` defaults `trusted=False` and `verified=False` for safety.
  Only trusted events are applied; success/failure events also require
  `verified=True`; unverified frequency, untrusted events and unknown kinds
  are ignored. Duplicate event IDs (within a batch or `already_applied`) are
  ignored, so repeated evidence cannot inflate confidence. Every applied
  event records `before`, `after`, `reason`, `reliability`, redacted `note`
  and `event_id` in history; notes matching secret patterns are redacted.
- `confidence_label` and `evolve_confidence` always label results heuristic;
  passing `heuristic=False` raises `ValueError` because no calibrated
  held-out calibration procedure is implemented (no free calibrated label).
  `new_confidence` starts from prior 0.5 clamped into bounds.
- Upstream ECC read-only confidence defect note: no ECC module exists in this
  repository and the reported defect was not locally reproducible; this
  implementation avoids read-only/immutable-state traps by always returning a
  new immutable `ConfidenceResult` with explicit before/after history.
