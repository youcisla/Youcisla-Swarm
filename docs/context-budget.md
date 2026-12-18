# Context budget

`agent_foundry/context_budget.py` provides deterministic per-task context
accounting, deduplication, lazy disclosure and bounded tool output (S5-01).

- `measure_tokens(text, tokenizer=None, allow_tiktoken=True)` uses
  `tiktoken cl100k_base` when installed (labelled `APPROXIMATE`), a supplied
  tokenizer (`custom (APPROXIMATE)`), or deterministic bytes/4
  (`bytes/4 (APPROXIMATE)`). Empty text measures zero; Unicode is measured as
  UTF-8 bytes.
- `ContextItem` classifies content as `host_metadata`, `skill_body`,
  `mcp_schema`, `system_instructions`, `project_instructions`, `memory`,
  `tool_output` or `additional_calls`, with provenance, `critical`, `lazy` and
  optional `source_ref`. Identical content is deduplicated by SHA-256; merged
  items keep all IDs and provenance, and duplicates are reported.
- `plan_context(items, budget_tokens=..., lazy_threshold_tokens=...,
  reference_store=...)` returns inline `selected` items, `lazy_references`
  (body omitted; reference, original token count and `retained` flag),
  duplicate drops, per-component token maps, diagnostics and token methods.
  Lazy items cost only their reference metadata; non-critical items that do
  not fit are trimmed (`BUDGET_TRIM:<id>`, `PARTIAL_CONTEXT`).
  `used_tokens = sum(component_tokens.values()) + lazy_tokens_reserved`.
- Critical items are never lazy or trimmed: capacity for all critical content
  is reserved before non-critical items are admitted. If critical content
  alone exceeds the budget, planning fails closed with `budget_exhausted`,
  `blocked=True`, `BUDGET_EXHAUSTED_CRITICAL` and no selected items.
- `bound_output(text, max_tokens=..., reference=..., reference_store=...)`
  returns complete text or a character-boundary prefix within the token limit
  with a truncation marker (falling back to a minimal ellipsis when the full
  marker cannot fit) and a recoverable reference; it always reports original
  and returned counts plus `retained`/`retention_status`. `ContextPlan.to_dict()`
  is serializable.
- `ReferenceStore` is a minimal recoverable-storage protocol.
  `SpillReferenceStore(root, session_id=...)` reuses `spill.save_output`/
  `output_path`/`read_output` to persist omitted content privately and refuses
  content matching secret-like policy rules (`refused_secret`), so raw secrets
  are not written. Without a store, references are recorded with
  `retained=False` and `REFERENCE_NOT_RETAINED:<id>` (or `not_requested`)
  instead of pretending recoverability.

Limits: token methods are approximations, not Claude's tokenizer; persistence
is opt-in via a caller-supplied store (no disk writes by default) and no
provider call is made. Inline truncated previews are not secret-redacted;
callers handling sensitive tool output should use the governance/redaction
layer before echoing/logging it.
