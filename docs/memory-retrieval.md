# Memory retrieval and typed summaries

`agent_foundry/memory.py` provides scoped, budget-bounded retrieval and typed
evidence summaries (S7-03).

- `retrieve_memory(db_path, project_scope=..., query=..., budget_tokens=800,
  now=..., root=...)` ranks active, fresh records with non-stale/non-corrected
  validation in the requested project scope by deterministic lexical overlap
  then record id. Typed summary lines include evidence refs, confidence label/
  history, validation/trust/revision metadata. The exact joined summary
  (including newline separators) is re-measured after each addition so reported
  tokens equal the final summary token count and never exceed the budget;
  trimmed records emit `BUDGET_TRIM`. Stale/expired/inactive/corrected records
  are excluded (`STALE_RECORDS_EXCLUDED`, `CORRECTED_RECORDS_EXCLUDED`). When
  `root` is supplied, file/symbol evidence is validated and missing sources
  excluded (`MISSING_SOURCE`); without `root`, only path syntax/containment
  (no absolute or `..` paths) is checked. Missing results return
  `no_memory_fallback=True` (`NO_MEMORY_FALLBACK`). Results state
  `background_inference_used=False` and `confidence_never_authorizes=True`.
- `build_memory_summary(db_path, project_scope=..., record_ids=..., root=...,
  budget_tokens=...)` regenerates a typed summary from permitted active/fresh
  records with evidence validation. `file:<path>` and `symbol:<name>@<path>`
  refs support an optional `@sha256:<hex>` suffix for content-change detection;
  paths are checked inside `root` (escape/missing excluded with
  `MISSING_SOURCE`), symbols must match on word boundaries in the source file,
  and deleted/stale/corrected records are excluded. Evidence metadata
  (`evidence_files`, `evidence_symbols`) and token counts include only accepted
  records under the exact joined-summary budget.
- `compare_memory_processing_modes(...)` reports executed on-demand retrieval
  versus a hypothetical full-context background baseline
  (`background_default_enabled=False`, `background_inference_performed=False`);
  no background inference is executed.
- `measure_memory_retrieval(..., cases=[{"query", "relevant_ids"}])` produces a
  fixture-only diagnostic report: caller-labelled mean precision, retrieval
  success proxy rate, capture-cost tokens, mean summary tokens and token
  savings, with `diagnostic_only=True`, `live_task_success_claimed=False` and
  `background_default_enabled=False`.

Limits: retrieval is lexical (no vector database or embeddings); the metrics
are deterministic fixture diagnostics, not live task-success or cost evidence.
Background processing is not implemented or enabled by default.
