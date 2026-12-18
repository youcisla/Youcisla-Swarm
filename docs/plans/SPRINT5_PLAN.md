# Sprint 5 execution plan — context and resource efficiency

Derived from `MASTER_IMPLEMENTATION_PLAN.md` §8 and source inspection after
Sprint 4. Offline deterministic scope; no provider calls, no mandatory LSP or
vector database, no generated-code execution.

## S5-01 Context budget

- Add `agent_foundry/context_budget.py`: separate accounting for host
  metadata, skill bodies, MCP schemas, system/project instructions, memory,
  tool output and additional calls. Use `tiktoken cl100k_base` when installed
  and label counts `APPROXIMATE`, otherwise deterministic bytes/4 labelled
  approximation.
- Per-task `ContextBudget` with explicit limits; deduplicate repeated content
  by content hash while preserving provenance; lazy-disclose large bodies via
  recoverable references; bound tool output without discarding it; never
  silently truncate critical/policy instructions or required evidence — fail
  closed on budget exhaustion when critical content cannot fit.
- Tests: large files, Unicode, repeated content, dedup provenance, lazy
  disclosure, bounded output pointer, critical preservation, budget exhaustion,
  tokenizer/approximation labels.

## S5-02 Retrieval

- Add `agent_foundry/retrieval.py`: host symbol/search backend preference,
  deterministic Aider-style repo map with language-aware symbol extraction and
  token budget, reference validation (root containment/symlink escape, stale
  manifest by size/mtime/sha256), language-coverage reporting, and fallback to
  bounded text search. Exclude private and generated paths (`.git`,
  `docs/research`, `plans`, caches).
- Evaluate optional LSP only as an unimplemented adapter decision; no
  mandatory service or vector DB. Tests: fixture symbol extraction, token
  budget truncation, stale/missing reference, symlink/path escape, unknown
  language fallback, text search fallback, native preference.

## S5-03 Cache and compression

- Inspect `perf_cache.py`, `spill.py`, timing/import tests; add
  `agent_foundry/cache_policy.py` (without changing existing cache schema):
  content-addressed keys including content/config digest, model and trust
  scope; invalidation on content/config change; strict cross-project/scope
  isolation; bounded entries; hit/miss/invalidation counters.
- Deterministic comparison of on-demand summarization, truncation with
  retrieval pointer, and optional gzip compression: report token/size/retention
  and lossless pointer metadata; preserve original evidence under retention
  policy and never persist secrets by default. Do not assume prefix-caching
  behavior across hosts.
- Tests: key sensitivity to every field, change invalidation, cross-project
  isolation, bounded eviction, deterministic summaries/truncation pointers,
  optional compression roundtrip and retention metadata, no secret defaults.

## S5-04 Tool exposure

- Add `agent_foundry/tool_exposure.py`: optional MCP tool schemas with
  progressive disclosure, bounded results with recoverable references,
  batching experiment metadata only, unavailable-server exclusion/fallback to
  native tools, schema-change detection via digest, independent per-feature
  rollback flags, and opt-in code mode allowed only in an explicitly sandboxed
  boundary (planning/validation only, never executes generated code).
- Compare schema overhead/call savings deterministically on fixtures; tests:
  unavailable server, schema change, fallback, bounded result, progressive
  selection, batching/code-mode denial outside sandbox, opt-in rollback.

## Verification

- Targeted pytest + ruff + mypy + fast gates; independent review after
  implementation; evidence register EV-S5-0x and tracker update; final
  `scripts/check.py --all` before closing Sprint 5. No live provider/host/LSP
  or sandboxed code execution is claimed.
