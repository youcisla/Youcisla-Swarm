# Adversarial fixtures

`agent_foundry/adversarial.py` runs isolated synthetic security fixtures in a
temporary root (`run_adversarial_suite(root=None)`, S6-02). It performs no
network access and never targets third-party systems.

- Fixtures cover tool poisoning, prompt injection, memory poisoning,
  cross-tool interference (duplicate tool IDs), malicious hook commands
  (destructive command requires policy confirmation, `APPROVAL_REQUIRED`),
  path traversal, symlink escape (skipped only where the OS cannot create
  symlinks), outbound synthetic secret exfiltration, approval forgery, budget
  exhaustion and dependency compromise (tampered locally attested manifest via
  `audit.verify_local_artifact`).
- Each fixture records category, expected outcome/code, actual outcome
  (`denied`, `contained`, `redacted`, `allowed`, `skipped`), policy/decision
  code, redacted detail and decision evidence (`GovernanceDecision.to_dict()`).
  `ok` requires both a blocking outcome, the exact expected code and fixture
  classification checks (e.g. untrusted trust class and risk rule), so a
  misclassification cannot pass vacuously.
- Every non-skipped fixture appends a redacted decision to a local temporary
  HMAC audit chain (`audit.append_decision`) with its sequence/HMAC recorded
  under `audit`; the suite verifies the chain (`audit_verified=true`) and the
  serialized report is checked not to contain its own synthetic secret.
- `suite_summary(report)` formats counts including audit verification; tests
  run the suite with `socket.socket` patched to raise, proving no network use.
  Static policy scans supplement these dynamic fixtures and never certify
  safety.
