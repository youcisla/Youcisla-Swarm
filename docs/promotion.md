# Learned behavior promotion

`agent_foundry/promotion.py` keeps learned candidates separate from trusted
instructions and gates promotion through structured evidence, security
scanning and signed approval where required (S7-04). Storage uses additive
`memory_promotions` table (schema v12, including rollback approver audit).

- `PromotionRequest` carries candidate id, project/target scope
  (`project`/`global`), kind (`fact`, `behavior`, `policy`, `skill`), content,
  provenance, evidence refs, validation/security/conflict/independent-
  evaluation flags and digest-bound report mappings (`validation_report`,
  `security_report`, `conflict_report`, `evaluation_report`), source trust,
  executable-skill flag, optional approved_by/approval_digest/
  approval_signature, and cross-project recurrence count (evidence only).
- `evaluate_promotion(request, trusted_approver_keys=...)` rejects missing
  provenance/evidence, untrusted source and runs a built-in scan that rejects
  secret-like content (`SECRET_CONTENT_DENIED`) or injection/poisoning
  patterns (`POISONED_CONTENT_DENIED`) regardless of flags. Boolean gates must
  pass and every report must be a mapping with `passed=True`,
  `subject_digest == promotion_digest(request)` and kind-appropriate empty
  risks/conflicts, non-empty validation checks and positive evaluation samples
  (`VALIDATION_REPORT_REQUIRED`, `SECURITY_REPORT_REQUIRED`,
  `CONFLICT_REPORT_REQUIRED`, `EVALUATION_REPORT_REQUIRED`).
- Global promotion, policy/skill kinds and executable skill changes require
  explicit signed approval: `approved_by` must map to a key in
  `trusted_approver_keys`, `approval_digest` must equal the request digest and
  `approval_signature` must match `sign_promotion_approval(request, approver,
  key)` (HMAC over approver + digest), preventing unsigned/self-minted or
  replay-across-approver tokens. Cross-project recurrence never substitutes
  for approval. This local HMAC is key-custody separation for offline tests,
  not a human identity provider.
- `promote_candidate` redacts content/provenance/evidence before persistence,
  rejects raw transcripts, writes versioned promotion rows, deactivates
  previous active versions for the same scope/candidate and records approver,
  digest and approval requirement metadata.
- `list_promotions`, `export_promotions`, `delete_promotion` (scope-checked),
  `prune_promotions`, `promotion_audit_summary` and `rollback_promotion`
  provide audit/export/delete/retention controls. Rollback requires matching
  `scope`, a trusted `approved_by`, records `rollback_approver` and restores
  the previous non-rolled-back version if present (`SCOPE_MISMATCH`,
  `APPROVAL_UNTRUSTED`, `NOT_ACTIVE`/`NOT_FOUND` otherwise).

Limits: promotion does not edit `skills/`, global instructions or host config;
there is no uncontrolled self-modification or automatic global promotion.
Reports and trusted approver keys are caller-provided offline evidence; this
module cannot certify external evaluator identity or independently re-run
external evaluation suites.
