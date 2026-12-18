# Audit chain and governed authorization

`agent_foundry/audit.py` adds a tamper-evident local HMAC audit chain
(`audit_entries`, `audit_meta`, schema v11) and fail-closed governed calls
(S6-04). Local HMAC is an integrity mechanism for accidental/casual tampering
by parties without the key; it is not publisher authentication and does not
replace release provenance, npm/PyPI trusted publishing, or `attest.py` local
installation attestation.

- `append_decision(db_path, decision, key_id=..., key=..., detail=...)` stores
  one redacted audit row per decision with monotonic sequence, key ID, scope/
  action digests, decision/code/policy rule, redacted value/detail, previous
  HMAC and entry HMAC (HMAC-SHA256 over canonical JSON). Secrets are redacted
  before persistence; keys must be at least 16 bytes. The chain head, prune
  anchor and durable revocation list are themselves authenticated by a
  metadata HMAC (`audit_meta_mac`, `audit_meta_key_id`); rotated keys append
  under their key ID and re-sign metadata.
- `governed_authorize(...)` authorizes with the current clock (or supplied
  `now`), then writes the audit row. If audit persistence fails, risky/
  protected effects are denied with `AUDIT_UNAVAILABLE` even if scope/policy
  would allow them; read-only effects may proceed with `audit_written=False`
  and `audit_error` set. `audit_required=False` is an explicit caller bypass
  and is never the default.
- `verify_audit_chain(db_path, keys={key_id: key}, revoked=frozenset())` fails
  closed on missing DB (`AUDIT_DB_MISSING`), missing audit tables
  (`AUDIT_SCHEMA_MISSING`), empty/uninitialized chain (`AUDIT_EMPTY`), missing/
  tampered metadata (`META_MISSING`, `META_TAMPERED`), unknown/invalid/revoked
  metadata or entry keys (`UNKNOWN_KEY`, `INVALID_KEY`, `KEY_REVOKED`),
  sequence gaps/chain breaks/entry tampering (`SEQUENCE_GAP`, `CHAIN_BROKEN`,
  `TAMPERED`) and missing tail rows (`TAIL_TRUNCATED`, comparing the last row
  against the authenticated head sequence/HMAC). It never calls `init_db` to
  fabricate a missing schema.
- `revoke_audit_key` durably adds a key ID to the signed revocation list using
  the active metadata key; subsequent appends with the revoked key and
  verification fail closed.
- `prune_audit(db_path, max_entries=..., key_id=..., key=...)` requires the
  active metadata key, verifies metadata integrity, deletes oldest rows and
  re-signs an authenticated anchor/head so verification remains valid and
  front-truncation forgery fails metadata authentication.
- `verify_local_artifact(manifest_path, key_path, root=...)` wraps
  `attest.verify_manifest` and explicitly reports `local_hmac_only=True`,
  `publisher_authenticated=False`; supply-chain tooling remains existing
  `attest.py`, `scripts/gen-sbom.py`, `scripts/check_artifacts.py` and
  `nox.sh`. Adversarial dependency-compromise tests verify tampered attested
  manifests are rejected. No live publish/signing or destructive migration is
  performed.
