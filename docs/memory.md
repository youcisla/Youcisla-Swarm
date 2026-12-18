# Persistent memory model

`agent_foundry/memory.py` implements opt-in scoped memory storage backed by
additive SQLite tables (`memory_events`, `memory_records`, schema v12) in the
existing logging database (S7-01). Memory is disabled by default (`enabled`
must be explicitly true); nothing is captured automatically.

- `capture_event(db_path, ..., enabled=False)` records redacted `fact`,
  `behavior` or `summary` events with project scope, source trust class,
  evidence references and duplicate-event rejection (`DUPLICATE_EVENT`).
  Raw transcripts, prompt-like requests/questions and oversized content
  (`is_raw_transcript`) are rejected (`RAW_TRANSCRIPT_REJECTED`); secret-like
  material in content, event IDs and evidence refs is redacted before
  persistence (`redacted=True`).
- `save_record(db_path, ..., key, kind, content, source, evidence_refs,
  validation, fresh_until, expires_at, confidence/events, expected_revision,
  enabled=False, state="active")` upserts one atomic record by project scope +
  record id. It rejects raw transcripts/prompt-like content
  (`RAW_TRANSCRIPT_REJECTED`), redacts key/evidence refs/content/confidence
  history, deduplicates evidence refs, tracks revision/optimistic concurrency
  (`CONFLICT_REVISION`), refuses untrusted overwrites of trusted records
  (`UNTRUSTED_OVERWRITE_DENIED`) and untrusted `policy:*` keys
  (`UNTRUSTED_POLICY_DENIED`), clamps confidence into bounds, and stores
  heuristic label/history (`never_authorizes=True`). An applied
  `user_correction` event automatically marks the record `validation="stale"`
  so stale behavior is not retrieved.
- `inspect_memory`, `export_memory` (excludes soft-deleted records by default,
  includes events), `delete_memory` (soft or explicit hard delete),
  `inspect_events`, `delete_event` and `prune_memory` (expired/age retention
  for records and events; empty `project_scope` rejected) provide
  inspect/export/delete/retention controls. Project scopes are isolated;
  `fresh`/`expired` flags are computed against an injectable clock.
- Trusted sources are `user`, `host`, `curated`; `tool`, `skill`, `memory`
  are `untrusted_data`.

Limits: records are atomic facts/behaviors/summaries, not transcripts; this
module does not automatically capture conversations, run background inference
or promote records into trusted instructions (see `promotion.py`). Redaction
is pattern-based and not a guarantee against all sensitive text; raw secrets
should never be supplied as record content.
