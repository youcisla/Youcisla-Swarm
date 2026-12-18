# Youcisla-Swarm evidence register

Companion to `docs/plans/IMPLEMENTATION_TRACKER.md`. One entry per bounded work
package or qualification check. Implementation status and qualification status
are recorded separately. Evidence is offline unless explicitly marked live and
authorized. `NOT_RUN` / `BLOCKED` / `UNAVAILABLE` are never converted to `PASS`.

Status vocabulary for qualification: `PASS`, `FAIL`, `BLOCKED`, `NOT_RUN`,
`NOT_APPLICABLE`, `INCONCLUSIVE`.

## EV-000 — AF-000 baseline

- **Task:** AF-000 (Sprint 1)
- **Date:** 2026-12-18
- **Base commit:** `df72df80a8423a72584ce90c1d9988b33fdfc8b8`
- **Branch:** `sprint/1-foundation`
- **Command:** `python scripts/foundry-baseline.py --run-tests`
- **Reproduce:** `python scripts/foundry-baseline.py --check`
- **Artifact:** `evals/baseline/af-000-baseline.json` (schema v1)
- **Script:** `scripts/foundry-baseline.py`
- **Environment:** Python 3.12.13 (`.venv`), Node v26.12.1, npm 11.20.0, Windows
  11 10.0.26300; harness `claude-desktop-3p`, SDK 0.3.347; host model routing
  endpoint `https://api.deepseek.com/anthropic`; no provider key used.
- **Tokenizer:** `tiktoken:cl100k_base` (tiktoken 0.14.0), labelled `APPROXIMATE`
  (Claude's tokenizer is not exposed to the host); byte/4 estimate recorded
  alongside.
- **Measured:**
  - Skills: 41 total (31 core, 10 optional), discovered from disk, not hardcoded.
  - Skill metadata at session start: 1,949 tokens (1,762 description-only);
    all skill bodies: 25,919 tokens; metadata + body: 27,868 tokens.
  - Hook compact index: 828 tokens (41 lines); full index: 1,985 tokens;
    SessionStart bootstrap block + compact index: 888 tokens.
  - MCP server (`agent-foundry`, 10 tools): `tools/list` payload 2,154 tokens
    (compact JSON, 19,682 bytes); prefixed tool names 88 tokens. Largest tools:
    `execute` 857, `plan` 438.
  - Routing (existing 113-case corpus, lexical path): top-1 85.8%, top-3 99.1%,
    MRR 0.921; committed regression gate PASS.
  - Tests: 405 collected; 399 passed, 1 failed, 5 skipped; 42 test files;
    duration 560 s (under concurrent registry workflow load).
- **Pre-existing failure (not fixed in Sprint 1):**
  `tests/test_skill_evidence.py::SkillEvidenceRecordTests::test_committed_records_are_current`
  — 12 skill bodies changed since their evidence records were reviewed. See
  baseline `tests.per_file` for exact per-file counts.
- **Live lane:** `NOT_RUN` — no paid/provider calls authorized.
- **Implementation status:** complete (pending commit).
- **Qualification status:** offline measurements reproducible via `--check`
  (`PASS`); test suite baseline recorded with one pre-existing `FAIL`.
