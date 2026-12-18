# Cache policy and compression

`agent_foundry/cache_policy.py` defines content-addressed cache scoping and
deterministic context strategy comparison (S5-03). Existing `perf_cache.py`
(SQLite performance statistics) and `spill.py` (private full-output spill) are
unchanged and remain the persistence/statistics primitives.

- `CacheKey` includes `project_scope`, `trust_scope`, `model`,
  `config_digest` (canonical JSON SHA-256 of a type-preserving structure so
  tuples and lists differ) and `content_digest` (text SHA-256); `make_cache_key`
  builds keys from config/content. Every field is required; identical content
  in another project, trust scope, model or config is a different entry,
  preventing cross-scope reuse.
- `ScopedCache(max_entries=..., ...)` is a bounded in-memory cache with
  deterministic FIFO eviction, deep-copied values, hit/miss/invalidation/
  eviction stats and `get(..., current_content_digest=...)` invalidation on
  content change. `invalidate_matching(project_scope=..., trust_scope=...,
  model=..., config_digest=...)` removes stale model/config rollovers,
  `invalidate` removes one key, and `clear_scope(project_scope=...,
  trust_scope=...)` removes a scope explicitly.
- `summarize_on_demand` produces a bounded deterministic head summary with an
  omission marker (or minimal ellipsis when the marker cannot fit),
  `omitted_chars` and token counts; `bound_output` is reused for truncation
  with a recoverable pointer. `gzip_compress` is deterministic (`mtime=0`) and
  lossless through `gzip_decompress`. `compare_context_strategies(text,
  max_tokens=..., reference=..., reference_store=...)` compares all three plus
  original token/byte/digest metadata and reports actual retention status
  (`persisted`/`retention_status`); pass a `SpillReferenceStore` to persist the
  original, which refuses secret-like content. Nothing is persisted by
  default and raw secrets are never persisted by that store.
- `measure_cache_effect(text, iterations=..., max_tokens=...)` reports
  cache-disabled vs cache-enabled summary runs (p50/p95 latency, CPU, traced
  Python peak memory, successful fixture tasks, tokens/cost-token proxy per
  success; cache lookup/copy is inside the measured window) plus an A/A
  identical-configuration noise control. Timings and memory vary by
  environment; process-level cold/warm startup remains covered by
  `scripts/bench.py` (`cli_help.cold_ms` etc.). Do not assume prefix-caching
  behavior is identical across hosts.

Limits: the cache is in-memory only (no cross-process persistence or prefix
caching claims); measured timings/memory are diagnostic and must not be used as
stable qualification gates. Retention/redaction of spilled original evidence
belongs to the caller and Sprint 6 governance; the optional spill reference
store refuses secret-like content but does not scan already-spilled files or
delete them automatically.
