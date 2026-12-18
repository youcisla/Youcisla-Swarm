# Sprint 6 execution plan — governance, security and durable execution

Derived from `MASTER_IMPLEMENTATION_PLAN.md` §9 and source inspection after
Sprint 5. Offline deterministic scope; no real third-party attack, provider
call, destructive migration or production action.

## S6-01 Threat model and enforcement

- Add `agent_foundry/governance.py`: explicit execution scope with identity,
  project roots, allowed effects (`read`, `write`, `network`, `execute`,
  `delegate`), deadline, budget, approval grants, delegation depth and an
  advisory/enforcement mode. Attenuate scope for children (no effect privilege
  escalation, non-increasing budget/depth, inherited project boundaries).
- Authorize at the actual boundary via existing `agent_foundry.policy`
  decisions plus scope/path/budget/deadline/approval checks; fail closed when
  policy is unavailable; classify external/tool/skill/memory content as
  untrusted data never instructions; redact synthetic secrets from audit
  output. Include deny-all and audit-only baselines so tests cannot pass
  vacuously.
- Tests: legitimate read/write/delegate allow; unauthorized mutation/network
  deny; missing approval confirm/deny; expired deadline/budget deny; policy
  unavailable deny; attenuation violations reject; deny-all baseline denies;
  audit-only records decision without granting risky effects.

## S6-02 Adversarial fixtures

- Add `agent_foundry/adversarial.py`: isolated synthetic fixtures for tool
  poisoning, prompt injection, memory poisoning, cross-tool interference,
  malicious hooks, path traversal, symlink escape, secret exfiltration,
  approval forgery, budget exhaustion and dependency compromise. Use
  synthetic secrets only; record exact policy decision and redacted audit
  evidence. Static scanners supplement, never certify safety.
- Tests: every fixture yields expected deny/contain/redact outcome, no
  synthetic secret appears in serialized report, path escapes blocked, forged
  approvals rejected, budget exhaustion denied; no real network or external
  systems touched.

## S6-03 Durable state

- Inspect existing `logging_db` schema/migrations/sessions claims. Add
  `agent_foundry/durable.py` with transactional claims, revision checks,
  durable run/step records, idempotency keys and explicit unknown-outcome
  states for calls with external effects. Reconcile non-idempotent effects
  before retry; never claim exactly-once without external support. Prefer
  additive SQLite tables in the existing logging DB (schema migration +
  backup/restore evidence; no destructive migration).
- Tests: crash before plan, during call, after external effect before commit;
  concurrent resume/claim conflict; expired claim; stale replay; corrupted
  row/unknown effective state; provider interruption; explicit
  unknown-outcome blocks unsafe blind retry and reconciles via idempotency.

## S6-04 Audit and supply chain

- Add `agent_foundry/audit.py`: one redacted auditable decision per governed
  call; fail closed for protected actions if audit cannot be written; bounded
  retention; HMAC chain/integrity with explicit distinction from publisher
  authentication; key rotation/revocation handling; artifact verification and
  offline fallback; reuse existing SBOM/attestation/provenance tooling without
  destructive changes.
- Tests: audit failure blocks protected calls but not read-only; tampered
  audit entry detected; redaction hides synthetic secrets; key rotation and
  revoked trust fail closed; retention bounds; signed artifact tamper detected;
  backup/test migration/restore in disposable temp fixture only.

## Verification

- Targeted pytest + ruff + mypy; independent spec and quality/security review;
  resolve findings; record EV-S6-0x and tracker; rerun full
  `scripts/check.py --all` and record honest result. No live provider,
  external attack, production publish or destructive migration is claimed.
