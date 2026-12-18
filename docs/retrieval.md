# Retrieval

`agent_foundry/retrieval.py` provides deterministic, token-bounded repository
maps, reference validation and literal text search fallback (S5-02).

- `scan_repository(root, max_files=500, max_bytes=500_000)` walks the tree in
  sorted order, skipping private paths (`docs/research/`, `plans/`, matched
  case-insensitively), generated directories (`.git`, `node_modules`,
  virtualenvs, caches, build/coverage), symlinks, binary files (any NUL byte),
  oversized files and files beyond the deterministic cap (`max_files=0`
  returns no files). Files are sorted by relative POSIX path and hashed
  (SHA-256).
- `build_repo_map(root, max_tokens=...)` renders per-file language labels and
  symbols (Python, JavaScript/TypeScript, Go, Rust, Java/Kotlin, Shell,
  Markdown headings) in path order, within the token budget. Unknown languages
  are reported in `language_coverage` and rendered as `symbols unavailable; use
  text search`. Truncation emits `BUDGET_TRIM:<path>`; files with more than 24
  symbols emit `SYMBOLS_TRUNCATED:<path>`; tiny budgets fail visibly
  (`BUDGET_EXHAUSTED_HEADER`); exceeding `max_files` (not merely equalling it)
  emits `FILE_LIMIT_REACHED` and marks the map truncated.
- `validate_repo_map(map, root)` rejects private/generated paths before reading
  them (`EXCLUDED_PATH`), absolute/`..` paths and symlink or out-of-root paths
  (`PATH_ESCAPE`), missing files (`MISSING_PATH`) and size/mtime/hash changes
  (`STALE_FILE`).
- `search_text(root, query, ...)` performs bounded case-insensitive literal
  search over the same safe scope, stopping at `max_results`, `max_tokens`,
  file-cap truncation (`FILE_LIMIT_REACHED`), or `NO_MATCHES`/`EMPTY_QUERY`;
  it never follows symlinks or private paths.
- `select_retrieval_backend(native_symbols=..., native_search=...,
  lsp_available=...)` prefers native host symbol/search tools, otherwise the
  repo map plus text search fallback. LSP is optional and not required
  (`OPTIONAL_LSP_NOT_REQUIRED`); no vector database is used.

Limits: this is a deterministic local map/search implementation, not a
semantic index or LSP client. Navigation/edit task success and token savings
are not live-benchmarked; tests use synthetic fixtures only.
