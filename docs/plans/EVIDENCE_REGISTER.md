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
- **Implementation status:** complete (commit `dd5c8ac`).
- **Qualification status:** offline measurements reproducible via `--check`
  (`PASS`); test suite baseline recorded with one pre-existing `FAIL`.

## EV-001 — AF-001 frozen fixtures, gates and router baseline

- **Task:** AF-001 (Sprint 1)
- **Date:** 2026-12-18
- **Base commit:** `dd5c8ac` (AF-000); frozen data files uncommitted at measurement time
- **Artifacts:**
  - `evals/activation/fixtures.json` (schema 1, 246 fixtures = 41 skills ×
    3 positive / 2 negative / 1 borderline-positive), SHA-256 `2a933eec…`
    (hashes over LF-normalized UTF-8), author/independence
    `SELF_AUTHORED_DEVELOPMENT_VISIBLE`.
  - `evals/activation/baseline_results.json` — `status: NOT_RUN`,
    `qualification_status: BLOCKED`; live activation lane not executed.
  - `evals/routing/benchmark.json` (schema 2, 166 cases; 130 dev / 36 holdout =
    21.7%; 89 positive, 33 ambiguous, 44 negative; 33 protected; holdout
    isolation `DEVELOPMENT-VISIBLE`), SHA-256 `68313d6b…`.
  - `evals/routing/gates.json` — regression: deterministic tolerance 0,
    latency allowance `max(baseline_p95 × 3, baseline_p95 + 50 ms)`, abstain-all
    fails; qualification: top-1 ≥ 0.80, top-3 ≥ 0.95, false activation ≤ 0.05,
    missed activation ≤ 0.10, correct abstention ≥ 0.90, protected failures 0.
  - `evals/routing/baseline_results.json` — unmodified `planner.rank_skills`
    lexical path on the dev split (130 cases); fixture SHA `68313d6b…`, gates
    SHA `57aae193…`, router source SHA-256 recorded.
    All frozen JSON is LF-normalized; manifest hashes are computed over LF
    bytes so a fresh clone reproduces them.
  - `evals/routing/frozen_manifest.json` — SHA-256 for 8 frozen files.
- **Measured baseline (dev split, unmodified router):** top-1 87.9% (80/91),
  top-3 97.8% (89/91), missed activation 12.1% (11/91), false activation 79.5%
  (31/39), correct abstention 20.5% (8/39), protected failures 9/22. Latency
  p50 3.57 ms, p95 6.48 ms. Qualification on dev: `UNQUALIFIED` (false
  activation, missed activation, abstention, protected failures).
- **Tests:** `tests/test_af001_fixtures.py` 10 passed (schema, uniqueness,
  name leak, coverage, split, protected subset, gate constants, manifest hashes,
  baseline consistency, honest `NOT_RUN`). Ruff check/format pass.
- **Independence disclosure:** fixtures authored by the implementing agent and
  same-model subagents; holdout readable by the tuning agent; no blind or
  independent authoring is claimed.
- **Implementation status:** complete (pending commit).
- **Qualification status:** frozen inputs `PASS`; routing qualification
  baseline `UNQUALIFIED`; live activation `NOT_RUN`/`BLOCKED`.
