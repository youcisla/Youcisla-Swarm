# Youcisla-Swarm evidence register

Companion to `docs/plans/IMPLEMENTATION_TRACKER.md`. One entry per bounded work
package or qualification check. Implementation status and qualification status
are recorded separately. Evidence is offline unless explicitly marked live and
authorized. `NOT_RUN` / `BLOCKED` / `UNAVAILABLE` are never converted to `PASS`.

Status vocabulary for qualification: `PASS`, `FAIL`, `BLOCKED`, `NOT_RUN`,
`NOT_APPLICABLE`, `INCONCLUSIVE`.

## EV-000 — AF-000 baseline

- **Task:** AF-000 (Sprint 1)
- **Date:** 2026-12-18 (sanitized refresh during AF-005)
- **Base commit:** `df72df80a8423a72584ce90c1d9988b33fdfc8b8`; sanitized refresh
  measured from working tree based on `34f2e1d`
- **Branch:** `sprint/1-foundation`
- **Command:** `python scripts/foundry-baseline.py --reason "AF-005: sanitize
  environment (remove local path/provider endpoint), refresh measured
  descriptions/indexes after reviewed AF-002 rewrite; --check reproducible"`
- **Reproduce:** `python scripts/foundry-baseline.py --check`
- **Artifact:** `evals/baseline/af-000-baseline.json` (schema v1; `update_reason`
  recorded; `tests.status = NOT_RUN` for the sanitized refresh)
- **Script:** `scripts/foundry-baseline.py`
- **Environment (sanitized in AF-005):** Python 3.12.13 CPython (interpreter
  basename `python.exe`), Node v26.12.1, npm `UNAVAILABLE` in the baseline
  subprocess, Windows 11 10.0.26300; harness `claude-desktop-3p`, SDK 0.3.347,
  models `claude-sonnet-5-5` / `claude-sonnet-5[1m]`; no local absolute paths,
  working-tree file list, or provider endpoint value recorded; no provider key
  used.
- **Tokenizer:** `tiktoken:cl100k_base` (tiktoken 0.14.0), labelled `APPROXIMATE`
  (Claude's tokenizer is not exposed to the host); byte/4 estimate recorded
  alongside.
- **Measured (sanitized refresh after natural trigger-only descriptions):**
  - Skills: 41 total (31 core, 10 optional), discovered from disk, not hardcoded.
  - Skill metadata at session start: 1,802 tokens (1,615 description-only);
    all skill bodies: 25,919 tokens; metadata + body: 27,721 tokens.
  - Hook compact index: 847 tokens (41 lines); full index: 1,839 tokens;
    SessionStart bootstrap block + compact index: 907 tokens.
  - MCP server (`agent-foundry`, 10 tools): `tools/list` payload 2,154 tokens
    (compact JSON, 9,614 bytes); prefixed tool names 88 tokens. Largest tools:
    `execute` 857, `plan` 438.
  - Routing (existing 113-case corpus, lexical path): top-1 100.0%, top-3
    100.0%, MRR 1.000; committed regression gate PASS (baseline refreshed with
    reason under AF-003 policy; original AF-001 numbers preserved in
    `frozen_manifest.json` refresh history and EV-002).
  - Tests: the sanitized refresh omitted `--run-tests` (`tests.status =
    NOT_RUN`); the historical AF-000 run recorded 405 collected / 399 passed /
    1 failed / 5 skipped. Latest full-suite results are recorded in EV-005.
- **Resolved historical failure:** `tests/test_skill_evidence.py::test_committed_records_are_current`
  was pre-existing at AF-000. At AF-005 the machine-derived records were
  regenerated from the updated corpus/lint with empty human review fields (no
  L4 or fabricated human sign-off), and the test passes.
- **Live lane:** `NOT_RUN` — no paid/provider calls authorized.
- **Implementation status:** complete (commit `dd5c8ac`; sanitized refresh in the
  AF-005 review commit).
- **Qualification status:** offline measurements reproducible via `--check`
  (`PASS`); latest full-suite result recorded in EV-005.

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
  - `evals/routing/frozen_manifest.json` — SHA-256 and byte size for 8 frozen
    files, `holdout.sha256` over the canonical holdout split (minor review
    finding), `hash_normalization`, policy, and `refresh_history`. Reviewed
    baseline refreshes are permitted by policy only with a one-line reason +
    manifest refresh (recorded in the AF-005 commit).
- **Measured baseline (dev split, unmodified router, AF-001):** top-1 87.9%
  (80/91), top-3 97.8% (89/91), missed activation 12.1% (11/91), false
  activation 79.5% (31/39), correct abstention 20.5% (8/39), protected failures
  9/22. Latency p50 3.57 ms, p95 6.48 ms. Qualification on dev: `UNQUALIFIED`.
  After the reviewed AF-002/AF-005 description rewrite, `baseline_results.json`
  and legacy `baseline.json` were refreshed with a reason and manifest refresh
  record; original values remain recorded here and in `refresh_history`.
- **Tests:** `tests/test_af001_fixtures.py` 10 passed (schema, uniqueness,
  name leak, coverage, split, protected subset, gate constants, manifest hashes,
  baseline consistency, honest `NOT_RUN`). Ruff check/format pass.
- **Independence disclosure:** fixtures authored by the implementing agent and
  same-model subagents; holdout readable by the tuning agent; no blind or
  independent authoring is claimed.
- **Disclosed limitation (review minor):** the evaluator supports synthetic
  `required_skills` / `exclusions` / `near_duplicate_of`; the frozen benchmark
  contains zero cases using those fields and was intentionally not mutated.
- **Implementation status:** complete (commits `429d284`, LF/hash fix `6edd90a`).
- **Qualification status:** frozen inputs `PASS`; routing qualification
  baseline `UNQUALIFIED`; live activation `NOT_RUN`/`BLOCKED`.

## EV-002 — AF-002 Description Trap audit, corrections and activation statistics

- **Task:** AF-002 (Sprint 1) — initial implementation commit `11faea0`;
  description-quality corrections in AF-005 review commit
- **Artifacts:** `scripts/foundry-lint.py` (`description-trap` check,
  `TRAP_EXCEPTIONS` empty), `docs/authoring.md` rule, 41 natural-language
  trigger-only descriptions, regenerated `hooks/skill-index*.txt`, `docs/testing.md`
  section, `scripts/foundry-activation-eval.py`, `tests/test_activation_eval.py`,
  `evals/activation/description-audit-before.json` / `-after.json`,
  regenerated `data/skills/*.json` and prompt snapshots.
- **Description quality correction (AF-005 review):** the first AF-002 pass used
  quoted keyword fragments. Independent review flagged this as benchmark gaming
  and observed the lint could be bypassed with quotes. AF-005 re-authored all 41
  descriptions as unquoted natural-language trigger conditions with a second
  capability summary sentence, restored the unintended `knowledge-extract`
  template edit, added quoted-phrase-list rejection plus quote-stripped
  imperative detection to the lint, and refreshed indexes/web/snapshots. Audit
  remains 41/41 flagged before → 0/41 after; lint 46 passed / 0 failed.
- **Live activation lane:** `NOT_RUN` / `BLOCKED` (no authorized provider budget).
- **Statistical acceptance tests:** `tests/test_activation_eval.py` 11 passed:
  T-NEG-1 conservative negative 15% → UNQUALIFIED; T-POS-1 conservative
  positive 80% and 0 pp difference; T-POS-2 borderline follows positive rule,
  reports 5 regressions and blocks; T-COVERAGE-1 < 0.90 → INCONCLUSIVE; plus
  cached/missing states, margin, borderline blocking, CLI tests. Paired cluster
  bootstrap over harness × skill; δQ = δB = 0.05; conservative missing-data
  directionality implemented.
- **Offline routing evidence after final natural-language descriptions:**
  - Legacy routing `--check`: top-1/top-3/MRR 100.0% / 100.0% / 1.000 (original
    AF-001 baseline 85.8% / 99.1% / 0.921), gate PASS.
  - AF-001 benchmark dev: top-1 94.5% (original baseline 87.9%), top-3 98.9%
    (97.8%), missed 5.5% (12.1%), false activation 66.7% (79.5%), correct
    abstention 33.3% (20.5%), protected failures 8/22 (9/22); gate PASS.
    Relative to the original AF-001 baseline: `IMPROVED, UNQUALIFIED`. Reviewed
    baselines were refreshed with a reason (`refresh_history`), so the routine
    qualification against refreshed baselines reports `UNCHANGED, UNQUALIFIED`;
    targets (false activation ≤ 5%, abstention ≥ 90%, protected failures 0) are
    not met and no live body-load qualification is claimed.
  - Holdout `DEVELOPMENT-VISIBLE`; descriptions were tuned with visible labels —
    claims limited accordingly.
- **Skill evidence:** regenerated with `scripts/gen-skill-evidence.py --write`
  from the updated corpus/lint: 41 records at machine-derived L2, reviewer
  fields empty, no L4/field claims, no fabricated human sign-off;
  `tests/test_skill_evidence.py` 18 passed.
- **Review:** independent AF-005 spec-compliance and code-quality/security
  reviews completed; findings resolved in EV-005.

## EV-003 — AF-003 routing regression framework

- **Task:** AF-003 (Sprint 1) — commit `54a0826`
- **Artifacts:** extended `scripts/foundry-route-eval.py` (benchmark mode,
  validation, predictions, protected subset, Wilson 95% intervals, cluster
  paired helper note, false-activation token cost with tiktoken APPROXIMATE,
  latency, zero-tolerance regression gate, qualification label with trend,
  `--reason` required for baseline updates, `sample_size_for_proportion`),
  `tests/test_route_eval.py` extended, `scripts/check.py` `route-benchmark`
  fast gate, `docs/testing.md` section + gate list, regenerated metrics
  (`README.md`, `web/metrics.js`).
- **Acceptance tests:** 27 passed in `tests/test_route_eval.py` (plus 6 in
  `test_skill_index.py`): frozen baseline reproduced exactly; malformed cases
  rejected; injected error fails gate, revert passes; protected-only misroute
  fails; `70%→85%` against `95%` report `IMPROVED, UNQUALIFIED`; abstain-all
  fails both gates; latency tolerance enforced; Wilson/sample-size helpers;
  false-activation token cost measured; required-combination/exclusion/
  ambiguous semantics; near-duplicate deterministic tie-breaking; CLI
  check/json/update-reason.
- **Baseline update rule:** benchmark `--update-baseline` without `--reason`
  exits 2; frozen inputs (benchmark, gates, fixtures, corpus) remain untouched;
  the two reviewed baseline result files were refreshed during AF-005 with
  `--reason` and `frozen_manifest.json` refresh history. Frozen manifest now
  also records the canonical holdout split hash. Tests were made robust to
  100% saturation and to the declared latency allowance.
- **Review:** self-review; independent AF-005 spec-compliance and
  code-quality/security reviews completed; findings resolved in EV-005.

## EV-004 — AF-004 upstream provenance

- **Task:** AF-004 (Sprint 1) — commit `0f30933`
- **Artifact:** `docs/provenance/upstream.yaml` (schema 1, 6 mechanisms, all
  `verified`, `reused_code: false`): superpowers `obra/superpowers@522986d…`
  MIT; reverse-skill `zhaoxuya520/reverse-skill@b972ad0…` MIT; lot-map
  `alexeyw/lot-map@55768fe…` MIT; fast-anything
  `EL4CTEO/fast-anything@1a92c86…` MIT OR Apache-2.0 (`LICENSE-APACHE`,
  `LICENSE-MIT`); ECC `affaan-m/ECC@f9e4626…` MIT; deepseek-harness
  `deepseek-ai/deepseek-harness@9e7a095…` MIT. Verified from raw LICENSE files
  at pinned SHAs (deepseek-harness via GitHub API tree/raw due monorepo size).
  YAML validated with PyYAML; no code copied.
- **Review:** subagent research verified; AF-005 spec-compliance reviewer checked fields, pins and licenses (network not independently rechecked).

## EV-005 — AF-005 independent review and final verification

- **Task:** AF-005 (Sprint 1)
- **Reviewers:** two fresh independent subagent contexts reviewed the committed
  diff `df72df8..34f2e1d` plus working-tree corrections: (a) spec compliance,
  (b) code quality and security. Findings below were verified against source,
  tests, and runtime behavior; no reviewer approved any live external action.
- **Spec-compliance findings → resolutions:**
  1. **B1 stale AF-001/AF-003 baselines and tests** — refreshed legacy and
     benchmark dev baselines with one-line reasons and `frozen_manifest.json`
     refresh history; updated saturation/latency/protected-case tests; PASS.
  2. **B2 canonical manifest hash vs pretty upload** — manifest, tag reuse, and
     durable upload all use canonical JSON bytes; CLI `verify-assets` workflow
     path test added; PASS.
  3. **B3 version-bump commit `git add` named nonexistent path** — replaced with
     existing version/site paths via `git add -A -- ...`; contract test; PASS.
  4. **B4 npm flat integrity parse** — workflow accepts flat `integrity` and
     nested `dist.integrity`; contract checks; live npm NOT_RUN.
  5. **B5 AF-000 baseline PII/staleness** — sanitized environment (no absolute
     path, working-tree list, or endpoint), refreshed with `--reason`, added
     `--check` CLI test and sanitization test; PASS.
  6. **M6 unintended `knowledge-extract` template edit** — restored original
     placeholder; PASS.
  7. **M7 manual tag branch bypassed source-first lookup** — tag events validate
     tag shape, annotated tag, ancestry/parent, and run the same `tags.json` +
     published probe + `plan_decision` conflict lookup; contract test; live
     NOT_RUN.
  8. **M8 docs/workflow mismatches, approval, MCP repeat** — removed
     archive/SHA256SUMS release-asset claims from `docs/releasing.md`; added
     `environment: release` to release/npm/npm-github/mcp/finalize jobs and
     documented required reviewers on both `release` and `pypi`; MCP job checks
     out the release tag, skips already-present version, verifies with
     whitespace-tolerant JSON match; PASS offline.
  9. **M9 committed tracker/evidence** — this commit records AF-002–AF-010,
     deferred outcomes/prerequisites, reviews, and resolutions; PASS.
  10. **m10 missing holdout hash** — added canonical `holdout.sha256` and method
      to `frozen_manifest.json`; PASS.
  11. **m11 synthetic constraint cases absent from frozen benchmark** —
      evaluator tests cover required/exclusions/ambiguous/near-duplicate;
      frozen benchmark not mutated; disclosed limitation.
  12. **m12 Python 3.10 tomllib** — `tomli` fallback present; runtime tested on
      3.12 only; disclosed.
  13. **m13 evidence/artifact mismatches** — corrected EV-000 environment,
      bytes/tokens, and npm/endpoint claims against the artifact; PASS.
- **Code-quality/security findings → resolutions:**
  - Multiline tag messages truncated by line-splitting parser — added
    unit-separator `parse_for_each_ref` + `tags-json` CLI and multiline test;
    workflow no longer splits `%(contents)` by lines; PASS.
  - Quoted keyword-bag descriptions/gaming — natural-language trigger-only
    rewrite, new lint rejection, refreshed metrics; tuning with visible labels
    remains disclosed.
  - Workflow lacked approval, interpolated expressions in shell, and overwrote
    remote manifest before verification — approval environments, all step
    outputs through `env:` (no `${{ }}` in `run`), and remote manifest status
    checked before any write; contract tests; PASS offline.
  - Fail-open npm/PyPI probes — npm treats only E404/404 as absent, PyPI
    distinguishes 404 from transport errors, published-version parser raises on
    malformed data; PASS offline.
  - `reconcile_release` continued after npm COLLISION; asset filenames allowed
    traversal — npm COLLISION short-circuits PyPI to `NOT_ATTEMPTED`; manifest
    validation enforces safe distinct basenames before path reads; tests added.
  - MCP version verification failed on compact JSON/tag commits — tag checkout
    and whitespace-tolerant regex/Python check; skip-present path.
  - Identity scanner followed symlinks outside repo and ignored overly broad
    `@` / `io.github.` prefixes — realpath containment guard, narrow npm/MCP
    identifier contexts, 2 tests added (symlink test skipped where OS symlink
    creation is unavailable); identity check exit 0 with 26 allowlisted hits.
  - Race test assumed thread ordering; latency/inflated-baseline tests assumed
    headroom — tests now assert unordered distinct ownership and declared
    tolerances.
  - Site `--check` depended on volatile HEAD revision — `committed_revision_info`
    reuses manifest revision/generated during `--check`; verify job uses
    `gen-skill-index.py --full --check` and `gen-site-data.py --check`; tests
    added.
- **Final verification (recorded at end of AF-005):**
  - Full offline pytest: 473 passed, 6 skipped, 0 failed in 225.18 s (479
    collected; one third-party deprecation warning).
  - `scripts/check.py --fast`: 10/11 gates passed; only the pre-existing `docs`
    gate fails four missing-path references (`AGENTS.md:39`,
    `CONTRIBUTING.md:13`, `SECURITY.md:24` point at private/excluded
    `docs/research/`; `docs/architecture.md:80` points at generated
    `skills/index.json`). These were present before Sprint 1 and are recorded,
    not hidden; no new doc path failures were introduced.
  - `scripts/foundry-baseline.py --check`: PASS (sanitized artifact current);
    `scripts/gen-site-data.py --check`: PASS; `gen-skill-index.py --full --check`:
    PASS; identity exit 0; routing legacy/benchmark gates PASS; lint 46/0.
  - Workflow YAML parses; all 19 shell blocks pass `bash -n`; no `${{ }}`
    expressions inside `run` scripts; `RELEASE_ENABLED` remains false/unset.
  - `check.py --all` first run: 8/9 gates passed (ruff, ruff-format, mypy,
    coverage, installer, bench, package, generated all PASS); the pytest gate
    failed only on the known load-sensitive startup-timing test
    `tests/test_import_budget.py::test_help_is_usable_and_reports_its_time`
    (4476 ms under concurrent load vs 2500 ms ceiling; passed standalone). The
    test now uses the minimum of three warm runs, preserving the ceiling while
    removing transient-load flake. Rerun after hardening: **9/9 gates passed**
    (ruff, ruff-format, mypy, pytest 250 s, coverage 211 s, installer, bench,
    package, generated; 0 failed).
- **Checks not run / residual uncertainty:** no live GitHub Actions release,
  OIDC, npm/PyPI/MCP registry writes, or GitHub Release publication (explicitly
  out of bounds: live/paid and irreversible external actions require human
  authorization); AF-009 human runbook still `PENDING_HUMAN`; AF-006/AF-007
  deferred (prerequisites recorded in EV-006/EV-007); holdout is
  development-visible; Python 3.10 runtime not executed.

## EV-006 — AF-006 real-time work map (pilot)

- **Outcome:** `DEFERRED`
- **Reason:** entry conditions not met. Native host routing and skill-body
  loading run outside Foundry's execution boundary; there is no station-level
  event source for router decisions, body-load observations, registry
  shadowing, or memory recall, and adding those emitters would introduce a new
  tracing subsystem rather than reuse an existing one. Existing
  `logging_db`/`reporting.py` execution records cover only Foundry-managed
  calls (model/skill/cost/trace_digest), not Native-host stations; registry and
  memory stations arrive in Sprints 2 and 7. Revisit in Sprint 9 using the
  unified event map requirements once Sprints 2/5/6/7 exist.
- **Review:** AF-005 reviewers assessed the deferral rationale and missing
  prerequisites as valid; no tracing subsystem was fabricated.

## EV-007 — AF-007 verification-gated optimization (pilot)

- **Outcome:** `DEFERRED`
- **Reason:** entry conditions not met: no authorized live budget/call cap is
  granted for a paid optimization run (AF-000 confirmed no provider key/session
  authorization), and the reusable task set/verifier metric evidence is not
  yet assembled. `foundry check --runs N` was therefore not built merely to
  tick the box; revisit when Sprint 8 evaluation platform and explicit budget
  authorization exist.
- **Review:** AF-005 reviewers assessed the deferral rationale and missing
  budget/verifier prerequisite as valid; no unverified optimization was
  claimed.

## EV-008 — AF-008 repository identity migration

- **Task:** AF-008 (Sprint 1) — commit `acf928e`; AF-005 review hardening in
  review commit (implemented by delegated integration/release engineer; reviewed
  by coordinator)
- **Artifacts:** new `scripts/check-identity.py`, `docs/identity-migration.md`,
  `tests/test_identity_migration.py`; live operational slug updated in
  `package.json`, `pyproject.toml`, `server.json`, README/INSTALL/SECURITY,
  docs, plugin manifests, dot-directory skill entrypoints, site generator and
  regenerated web; `identity` fast gate added in `scripts/check.py`; metrics
  regenerated (21 gates at that commit). Package names, MCP name
  `io.github.youcisla/agent-foundry`, and display name unchanged.
- **Allowlist (path + reason):** `docs/identity-migration.md`,
  `docs/plans/MASTER_IMPLEMENTATION_PLAN.md`, `scripts/check-identity.py`,
  `tests/test_identity_migration.py`; live operational paths cannot be
  allowlisted; stale allowlist fails.
- **Verification:** `scripts/check-identity.py` exit 0 (26 allowlisted hits in
  4 files, 0 unallowlisted, 0 stale); `tests/test_identity_migration.py` 10
  collected, 9 passed + 1 skipped (OS symlink creation unavailable on this
  runner); `npm pack --dry-run` exit 0; `python -m build` exit 0 (`build`
  installed in `.venv` only); ruff check/format pass. AF-005 tightened the
  ignore rule for npm/MCP identifiers and refused symlink reads escaping the
  repository.
- **Review:** coordinator reviewed scanner allowlist/live-path guard and URL
  diffs; independent AF-005 code-quality/security review resolved; residual
  symlink test skip noted.

## EV-009 — AF-009 trusted publisher rebind runbook

- **Task:** AF-009 (Sprint 1) — commit `845359d`
- **Artifact:** `docs/plans/AF-009-evidence.md` (status `PENDING_HUMAN`,
  operator fields unfilled), plus `docs/releasing.md` runbook in AF-010 commit.
- **Human actions pending:** npm `trust list/revoke/github --repo
  youcisla/Youcisla-Swarm --file release.yml --allow-publish` (npm >= 11.15.0
  for trust; 2FA); PyPI trusted publisher add for `agent-foundry-runtime`
  (owner youcisla, repo Youcisla-Swarm, workflow release.yml, env pypi) then
  remove old publisher; confirm MCP `mcp-publisher login github-oidc` resolves
  `io.github.youcisla`. Dry run does not verify OIDC; first publish must be
  controlled and explicitly authorized.
- **Blocking:** release workflow refuses to reserve/publish unless evidence
  `status: CONFIRMED`; `RELEASE_ENABLED` remains unset/false.
- **Review:** AF-005 reviewer verified runbook contains no secrets/tokens and the gate is wired; human execution remains pending.

## EV-010 — AF-010 automatic gated release workflow

- **Task:** AF-010 (Sprint 1) — commit `34f2e1d`; AF-005 review corrections in
  the AF-005 review commit
- **Artifacts:** rewritten `.github/workflows/release.yml`;
  `scripts/release_state.py`; `tests/test_release_state.py`; updated
  `docs/releasing.md` with recovery runbook.
- **Implementation:** triggers push `main`/`v*` + `workflow_dispatch`;
  concurrency `release-${{ github.repository }}` cancel false; latest-wins
  coalescing documented; source-first tag reservation with manifest in
  annotated tag; version selection V0 vs highest npm/PyPI, patch bump, atomic
  tag push retry; release commit parent source SHA, main never pushed;
  durable draft Release assets verified before publish; reconcile-only
  npm/PyPI (SKIP_PRESENT/COLLISION/PUBLISH, NO_CHANGE); publish draft release
  only after verification; activation gate `vars.RELEASE_ENABLED == 'true'`
  plus AF-009 `status: CONFIRMED`; least-privilege permissions; no
  NPM_TOKEN/PyPI token; pinned action SHAs.
- **Acceptance A–H tests:** `tests/test_release_state.py` 22 passed: A
  npm-success/PyPI-fail retry same version; B reverse; C newer release does not
  block older retry; D release assets survive workflow artifact expiry; E
  rebuild hash mismatch → `BLOCKED_ARTIFACT_RECOVERY`; F conflicting
  reservations fail; G concurrent different-source reservations get distinct
  versions; H repeated complete release → `NO_CHANGE`; plus npm COLLISION
  short-circuit (`NOT_ATTEMPTED`), tag tamper, multiline `parse_for_each_ref`,
  filename traversal rejection, CLI canonical manifest + verify-assets path,
  and workflow contract tests (approval environments, env-only outputs, flat
  npm integrity parsing, fail-closed probes, MCP tag checkout/skip-present,
  tag ancestry/conflict lookup). All shell blocks pass `bash -n`; YAML parses.
- **Not verified:** no live registry publish, OIDC, or real GitHub Actions run
  was executed; `RELEASE_ENABLED` not enabled. Settings for approval
  environments (`release`, `pypi`) and branch/tag protection are human
  prerequisites in docs/releasing.md.
- **Review:** independent AF-005 spec-compliance and code-quality/security
  reviews completed; all blockers resolved; residual live-execution uncertainty
  disclosed.

## EV-011 — S2-01 portable packaging validation and canonical bundle

- **Task:** S2-01 (Sprint 2) — initial commit `d0ab541`; review fixes in the
  Sprint 2 review commit
- **Artifacts:** `agent_foundry/packaging.py`, `scripts/portable-package.py`,
  `tests/test_portable_packaging.py`, regenerated site.
- **Acceptance:** `portable-package.py --check` validates current repository
  (`41` skills, `3` agents, version `0.6.0`); deterministic tracked-only flat
  bundle (repeat builds identical, SOURCE_DATE_EPOCH honored and clamped to ZIP
  range); pre-1980 epoch no longer crashes; manifest schema v1 includes package,
  layout, adapter targets, skills/agents with hashes; manifest validation checks
  version parity (`package.json`, `pyproject.toml`, `server.json`, plugin
  manifests), MCP stdio package shape, normative skill schema, LICENSE,
  installer entry points, tracked-only inputs and rejects nested/untracked/
  symlinked/private-path inputs; output path symlink rejected and unique temp
  file avoids races; native Node extraction check reads direct-child
  `skills/<id>/SKILL.md` frontmatter without Python/daemon/MCP; failed MCP
  startup (malformed strict config) exits cleanly without traceback; built
  npm/PyPI artifact metadata compared with source manifests.
- **Tests:** `tests/test_portable_packaging.py` 13 passed, 2 skipped (OS symlink
  creation unavailable on this Windows runner; code path covered by inspection
  and private-symlink fixture where available).
- **Not verified:** live npm/PyPI publish, real vendor client loading beyond
  Node frontmatter parse/layout checks; historical alias deadline remains
  documented and entry points preserved.
- **Review:** independent Sprint 2 reviewers found symlink/private bundle
  escape, non-portable layout/manifest mismatch, missing artifact comparison,
  failed-startup/native tests, gap/epoch/temp races; all fixed in review commit.

## EV-012 — S2-02 versioned host capability negotiation

- **Task:** S2-02 (Sprint 2) — initial commit `1c2d2f1`; review fixes in Sprint 2
  review commit
- **Artifacts:** `agent_foundry/capabilities.py`,
  `scripts/host-capabilities.py`, `docs/host-capabilities.md`,
  `tests/test_capabilities.py`.
- **Acceptance:** schema v1 descriptor for discovery, tools, hooks, agents,
  model/effort, context, approvals, recovery with states
  native/adapter/partial/unsupported/unknown; strict parser; malformed/future
  descriptor schemas and JSON arrays fall back conservatively to
  all-unsupported with warnings; detection uses only explicit declarations and
  probes (never host names); unknown -> effective unsupported; partial is not
  available for hard requirements; matrix doc matches rendered constant; adapter
  version comes from `agent_foundry.__version__` (one version source); 14
  installer targets match matrix; no network/provider call under patched socket.
- **Review correction:** earlier matrix overclaimed tools/context adapter and
  baseline states for all hosts/versions; now only claude-code/codex/cursor
  smoke-tested hosts get adapter for tools/context (cursor hooks partial), other
  hosts partial/unsupported, and any host version other than
  `documented-2026-10-18` returns all-unknown (effective unsupported).
- **Tests:** `tests/test_capabilities.py` 9 passed.
- **Not verified:** vendor host behavior beyond documented 2026-10-18 baseline;
  no live host probes or provider calls.

## EV-013 — S2-03 layered protected skill registry

- **Task:** S2-03 (Sprint 2) — initial commit `0f49bfe`; review fixes in Sprint 2
  review commit
- **Artifacts:** `agent_foundry/registry.py`, `docs/registry.md`,
  `tests/test_registry.py`.
- **Acceptance:** deterministic scope precedence
  `session > project > user > global` with `<scope>:<id>` qualified IDs;
  protected `policy` namespace cannot be supplied/shadowed by untrusted layers
  (including frontmatter `namespace: policy`); cross-scope shadows emit only
  `SHADOWED` (reviewer-found false `DUPLICATE_ID` fixed); same-scope duplicate,
  case/path variant, invalid skill and symlink-escape diagnostics; metadata scan
  hashes content and body cache is keyed by size/mtime + content digest so
  same-size/mtime-preserving edits invalidate refresh and cached bodies; lazy
  bodies decoded only on `get_body` (scan avoids duplicate read via
  `catalog.build_manifest(..., sha256=...)`); lock-protected concurrent reads;
  `to_index()` preserves `SkillIndex` + generic fallback + `skill_paths`.
- **Tests:** `tests/test_registry.py` 10 passed.
- **Not verified:** Windows symlink-escape test skipped where symlink creation is
  unavailable; behavior verified by logic and temp fixture where available.

## EV-014 — S2-04 optional activation adapters and bootstrap

- **Task:** S2-04 (Sprint 2) — initial commit `d2a490a`; review fixes in Sprint 2
  review commit
- **Artifacts:** `agent_foundry/activation.py`, `docs/activation.md`,
  `tests/test_activation_sprint2.py`.
- **Acceptance:** deterministic per-harness action mappings; only documented
  Claude Code `/skills` discovery marked native (reviewer-found unverified
  `/plan`/`/af` native claims removed), all other actions/harnesses use
  explicit CLI fallback; compact bootstrap ceiling (~1200 approximate tokens)
  enforced and `AGENT_FOUNDRY_NO_BOOTSTRAP=1`/config switch disable injection;
  hook merge is idempotent, updates a changed managed command in place, uses
  explicit marker/exact managed command (never substring) so third-party hooks
  such as `/opt/other/hooks/session-start.sh` are preserved; cursor flat hook
  shape supported; `activation_plan` enforces `min_score` (weak matches
  omitted), metadata budget fail-closed (no selection when exceeded), returns
  actual body text only after verifying post-frontmatter body is non-empty;
  natural prompt selects anti-slop with body; empty/frontmatter-only/weak prompts
  do not claim body availability.
- **Tests:** `tests/test_activation_sprint2.py` 11 passed.
- **Rollback/limits:** env/config switch + `remove_managed_hooks` verified;
  prior installer marker v2→v3 forward upgrade is covered by the existing
  `scripts/test-install.js` installer gate; automated rollback to a previous
  host manifest version is not provided and is documented as a limitation.

## EV-015 — Sprint 2 independent review and dispositions

- **Reviewers:** two fresh independent contexts (spec compliance; code quality
  and security) reviewed commits `5e11ad4..d2a490a`.
- **Blockers resolved:** registry same-size/mtime cache staleness (content
  digest in scan/body cache); capability matrix version/overclaim and
  non-baseline host-version overclaim (conservative per-host matrix, version
  from `__version__`, non-baseline unknown); activation hook rollback deleting
  third-party hooks (explicit marker/exact command, slot update, regression
  test); portable bundle symlink escape into private content (lexical path vs
  resolved path containment); cross-scope false `DUPLICATE_ID`; SOURCE_DATE_EPOCH
  pre-1980 crash (clamp); unverified native action claims removed; hardcoded
  capability version replaced.
- **Majors/minors resolved:** activation body delivery/budget/weak-match
  threshold; packaging nested/untracked-agent/layout mismatch, LICENSE/entry
  point validation, adapter targets, output symlink/temp race, artifact
  metadata comparison, failed MCP startup test, native Node frontmatter loader
  test; lazy-body test strengthened; capability `to_dict` partial safety and
  JSON-array parsing; registry cache/body digest; activation changed-command
  idempotence, cursor shape, compact ceiling; docs aligned.
- **Residual limitations (explicit):** two Windows symlink tests skipped where
  OS symlink creation is unavailable; no live vendor host smoke beyond
  documented 2026-10-18 baseline; no automated rollback to previous host
  manifest version; live provider/registry actions NOT_RUN. Targeted Sprint 2
  tests 43 passed / 2 skipped; ruff and mypy clean; full `check.py --all` is
  rerun at the Sprint 3 checkpoint after these review fixes.


## EV-016 — Sprint 3 (S3-01–S3-04) independent review fixes and offline closure

- **Tasks:** S3-01 catalog audit (`5d358e3`, `4d41f6f`, `e1485be`);
  S3-02 routing mode comparison; S3-03 composition; S3-04 task assessment;
  review fixes in this closure commit.
- **Independent review:** one fresh reviewer over `7ff83ae..e1485be`
  (spec + quality/security disposition). Findings and resolution:
  - **Blocker — composition prerequisite invariant:** trimming/exclusions,
    duplicate capabilities and conflicts could leave a dependent selected
    without its prerequisite. Fixed with a final closure cascade that drops
    dependents (`PREREQUISITE_DROPPED`) and fails closed when a protected
    prerequisite cannot be satisfied (`PROTECTED_PREREQUISITE_UNSATISFIED`);
    new regression tests cover budget/exclusion/duplicate cascade and
    protected fail-closed.
  - **Major — calibration independence:** labels had been self-authored. A fresh
    subagent labeler (prompt + rubric only, no repo/code access) re-labeled all
    12 cases (`INDEPENDENT_SUBAGENT_LABELER`, same family; not human/blind).
    Complexity/uncertainty are now scored. Honest accuracies reported without
    tuning away: intent 66.7%, complexity 75.0%, uncertainty 66.7%, risk 83.3%,
    strategy 100%; docs/tests thresholds updated to honest values.
  - **Major — task-assessment escalation state:** rejected empty/invalid
    overrides (`ESCALATION_EMPTY_OR_INVALID`), over-budget token reports
    (`ESCALATION_BUDGET_EXCEEDED`) and recognized-key validation; accepted
    overrides recompute clarification/strategy/heuristic confidence; records
    `escalation_tokens_used`; tests added.
  - **Major — S3-02 missing signals/artifacts:** added negative-trigger config
    (`evals/routing/negative-triggers.json`, 4 diagnostic skills), metadata
    recall, ambiguous clarification/abstention rates, false-load events and
    positive-miss tokens; committed opt-in body-rerank experiment
    (`default_enabled: false`) and regenerated
    `evals/routing/mode-comparison.json`.
  - **Minor — catalog audit:** reference-style link definitions now scanned
    (with placeholder-guard so prompt metric templates are not links),
    reference Markdown files included, policy split recommended for 6+
    reference files; artifact regenerated and `--check` passes.
  - **Minor — docs:** `docs/testing.md` records S3-01/S3-03/S3-04 artifacts
    and commands; S3-02 metric additions documented.
- **Verification (offline):** S3 targeted suites: routing variants 8 passed
  (63.55s), combined catalog-audit/composition/task-assessment 21 passed;
  `scripts/catalog-audit.py --check` current;
  `scripts/routing-compare.py --check` current (latency excluded by design);
  `ruff check` clean; formatted; `mypy agent_foundry` 51 files clean.
- **Residual limitations / NOT_RUN:** calibration is 12 dev-visible cases with
  independent same-family subagent labels, not human qualification or a
  general accuracy claim; S3-02 remains diagnostic only (no mode qualified);
  no live provider calls, no external routing, no production data; S3-02
  latency nondeterministic and excluded from drift check; full
  `scripts/check.py --all` result recorded at the Sprint 4 checkpoint.


## EV-017 — Sprint 4 orchestration, delegation, verification and review closure

- **Tasks:** S4-01 strategy selection (`agent_foundry/strategy.py`);
  S4-02 workflow contract/checkpoints (`agent_foundry/workflow.py`);
  S4-03 delegation planning (`agent_foundry/delegation.py`);
  S4-04 verification (`agent_foundry/verification.py`); docs
  `docs/strategy.md`, `docs/workflow.md`, `docs/delegation.md`,
  `docs/verification.md`; tests `tests/test_sprint4.py`.
- **Independent review:** two fresh reviewers (spec compliance; quality and
  security) reviewed the uncommitted Sprint 4 files. No blocker findings;
  majors/minors resolved in this commit:
  - **verification:** per-attempt unresolved defects now clear after a
    successful fix/review (no fabricated/disagreement flags on succeeded
    results; attempt history retains failed-attempt flags); strict verdict
    coercion rejects truthy strings/malformed dicts/tuples; fix exceptions
    after model-judge failure record `FIX_FAILED`; deterministic synthetic
    baseline fixture report added (`deterministic_baseline_report`) alongside
    `compare_with_baseline`.
  - **delegation:** unknown or non-boolean authority keys/values are rejected
    (`UNAUTHORIZED_ESCALATION`) and never forwarded; duplicate task IDs are
    tracked even if the first instance was rejected; tests cover both.
  - **strategy:** omitted/unknown capabilities now fail closed for
    review/parallel/managed; unknown/malicious assessment strategies are
    validated fail-closed (`managed` gated by `allow_managed`, unsafe `direct`
    escalated); `native_planning=True` prefers native planning with zero extra
    planning calls and `planning_source="native"`.
  - **workflow:** nonzero per-task budgets and workflow budgets fail closed;
    partial completions accumulate cost; `retry_task`/`fail_task` honor
    workflow cancellation and `cancel_workflow` is idempotent; failed
    `start_task` deadline/budget attempts increment attempts so retry limits
    apply; checkpoint restore validates task-definition digest/task set,
    rejects stale older revisions, missing runs, malformed attempts/cost/
    flags/timestamps; pluggable `CheckpointStore`/`InMemoryCheckpointStore` with
    save/load wrappers added; task-checkpoint fields include cost/timestamps.
  - **tests/docs:** regression tests added (20 passed); docs align with
    post-review semantics, including ordered shared-file chains and synthetic
    baseline limits.
- **Verification (offline):** `tests/test_sprint4.py` 20 passed; `ruff check`
  and format clean; `mypy agent_foundry` clean; site data regenerated; catalog
  audit `--check` current. First full `scripts/check.py --all` run at this
  checkpoint: 7/9 gates passed; `pytest`/`coverage` failed only on a stale
  frozen routing source hash for `catalog.py` (refreshed in this commit with
  manifest history and verified by the frozen benchmark test) and a
  load-sensitive bench identical-environment test that passed on targeted
  rerun. Full rerun is scheduled at the Sprint 5 checkpoint and will be
  recorded there; no full green is claimed yet.
- **NOT_RUN / limits:** no provider/model call, no real subagent/process spawn,
  no host worktree mutation or merge, no durable crash recovery/test (S6-03),
  baseline fixture numbers are synthetic deterministic placeholders, not a
  live task-success/cost benchmark. S4 components remain offline planning/
  state/verification helpers not wired into executor/loop.


## EV-018 — Sprint 5 context/retrieval/cache/tool exposure and review closure

- **Tasks:** S5-01 context budget (`agent_foundry/context_budget.py`);
  S5-02 retrieval (`agent_foundry/retrieval.py`); S5-03 cache/compression
  (`agent_foundry/cache_policy.py`, reuse of `spill.py` via new `output_path`);
  S5-04 tool exposure (`agent_foundry/tool_exposure.py`); docs
  `docs/context-budget.md`, `docs/retrieval.md`, `docs/resource-cache.md`,
  `docs/tool-exposure.md`; tests `tests/test_sprint5.py`.
- **Independent review:** two fresh reviewers (spec compliance; quality and
  security); no blockers. Majors/minors fixed in this commit:
  - **recoverable evidence retention:** added `ReferenceStore` /
    `SpillReferenceStore` backed by `spill.py` (`save_output`/`output_path`/
    `read_output`) with secret-pattern refusal (`refused_secret`), `retained`
    and `retention_status` fields; `plan_context`/`bound_output`/
    `compare_context_strategies`/`bound_tool_result` pass through optional
    stores and flag unretained refs; docs now state opt-in persistence and
    secret refusal honestly.
  - **retrieval privacy/caps:** case-insensitive private/excluded filtering;
    `validate_repo_map` rejects `EXCLUDED_PATH` before reading/hashing;
    `max_files=0` returns nothing; exact cap no longer false-positive; file-cap
    exceeded emits `FILE_LIMIT_REACHED` in maps/search; binary NUL detection
    scans whole file; symbol cap emits `SYMBOLS_TRUNCATED:<path>`.
  - **cache/measurement/markers:** cache lookup+copy measured inside cold/warm
    window; empty-text success counted correctly; `canonical_digest` now
    type-preserving (tuple != list); `invalidate_matching` handles config/model
    rollovers; summary uses non-misleading omission marker or ellipsis fallback
    and reports `omitted_chars`; `compare_context_strategies` reports actual
    retention status.
  - **tool exposure:** server included in rendered schema so full-schema token
    accounting reconciles (no false negative savings); long discovery
    description truncation emits `DESCRIPTION_TRUNCATED:<tool>`; bounded result
    exposes retention status.
  - **tests/docs strengthened:** retention recovery/refusal, case-variant
    privacy, caps/exact cap/binary/symbols, tiny-budget markers, lazy
    component reconciliation, config rollover invalidation, non-consecutive
    batching, and search token-limit semantics (13 passed, 1 skipped where
    Windows symlink unavailable).
- **Verification (offline):** `tests/test_sprint5.py` 13 passed / 1 skipped;
  `tests/test_sprint4.py` 20 passed; `ruff check`/format clean; `mypy
  agent_foundry` clean (56 files); `scripts/catalog-audit.py --check` current;
  site data regenerated. Attempted full `scripts/check.py --all` run at this
  checkpoint was stopped before completion (no result); full gate rerun is
  scheduled and will be recorded honestly, not claimed here.
- **NOT_RUN / limits:** no live provider/model/LSP/MCP server execution, no
  generated code execution/sandbox, no live navigation/edit or native CLI
  benchmark; cold/warm latency and memory are environment-dependent diagnostic
  measurements; no raw secret persistence in reference store, but inline
  truncated previews are not redacted (governance layer owns that).


## EV-019 — Sprint 6 governance, adversarial, durable state, audit and review closure

- **Tasks:** S6-01 governance (`agent_foundry/governance.py`); S6-02
  adversarial (`agent_foundry/adversarial.py`); S6-03 durable state
  (`agent_foundry/durable.py`, schema v11 tables); S6-04 audit/supply chain
  (`agent_foundry/audit.py`, schema v11 tables); docs `docs/governance.md`,
  `docs/adversarial.md`, `docs/durable-state.md`, `docs/audit.md`; tests
  `tests/test_sprint6.py`; `tests/test_retention.py` schema expectation.
- **Independent review:** two fresh reviewers (spec compliance; quality and
  security). No blocker persisted after fixes; findings resolved in this
  commit:
  - **audit fail-closed/integrity:** added authenticated metadata MAC over
    anchor/head/revocation list; verify no longer calls `init_db` before
    schema check; missing DB/schema, empty chain, tail deletion and forged
    front anchor fail closed; append updates authenticated head; prune requires
    active key and re-signs anchor/head; durable `revoke_audit_key` prevents
    revoked-key appends and is verified; `governed_authorize` uses current
    clock (not epoch 0); `verify_local_artifact` wrapper distinguishes local
    HMAC from publisher auth.
  - **durable safety/idempotency:** corrupt rows fail closed in cancel/
    reconcile/interrupt as well as claim/start/record/commit/recover;
    `recover_run` refuses live claims for `effect_recorded`, resets explicit
    `idempotent=True` started steps safely (`RECOVERED_IDEMPOTENT_RETRY`) and
    marks non-idempotent (new default) unknown; idempotency keys unique per
    project with `IDEMPOTENCY_KEY_CONFLICT` and `lookup_idempotency`;
    `reconcile_run` supports `resolution="idempotency"` via external lookup;
    `cancel_run` refuses in-flight/effect-recorded unknown work; rollback
    helper avoids masking BEGIN/COMMIT errors.
  - **governance boundary:** read actions enforce project-root/workspace
    containment; approvals bound to scoped action digest (base scope excluding
    approval set, effect, value, workspace); network exfiltration checks both
    policy and governance secret patterns (short/generic synthetic secrets);
    allowed reads expose `advisory_only` when policy unavailable; attenuation
    allows nested child roots inside parent roots.
  - **adversarial fixtures:** every non-skipped fixture now appends redacted
    decision evidence to a temporary HMAC audit chain (verified at end), `ok`
    requires expected code and classification checks, malicious hooks tests
    policy confirmation (`APPROVAL_REQUIRED`), and dependency compromise uses
    `verify_local_artifact`.
  - **schema/tests/docs:** durable idempotency unique constraint in v11 DDL;
    regression tests expanded to 17 S6 tests (combined db/retention/identity
    suite 46 passed, 1 skipped where Windows symlink unavailable); docs align.
- **Verification (offline):** `tests/test_sprint6.py` 17 passed; combined S6 +
  db lifecycle/migrations/retention/layout/request identity 46 passed, 1
  skipped; `ruff check`/format clean; `mypy agent_foundry` clean; schema v11
  additive migration/backup/restore covered in temp fixtures. Full
  `scripts/check.py --all` has not been completed since Sprint 1 and will be
  run/recorded at a later checkpoint; not claimed here.
- **NOT_RUN / limits:** no live provider, external attack, real subagent,
  publish, signing/provenance verification beyond local HMAC attestation, or
  destructive production migration. `policy.py` remains a heuristic speed
  bump; governance/durable/audit are offline modules not wired into executor/
  loop or host sandbox enforcement.


## EV-020 — Sprint 7 persistent memory, confidence, retrieval, promotion and review closure

- **Tasks:** S7-01 memory model (`agent_foundry/memory.py`, schema v12
  `memory_events`/`memory_records`); S7-02 confidence
  (`agent_foundry/confidence.py`); S7-03 retrieval/summaries (`memory.py`);
  S7-04 promotion (`agent_foundry/promotion.py`, schema v12
  `memory_promotions`); docs `docs/memory.md`, `docs/confidence.md`,
  `docs/memory-retrieval.md`, `docs/promotion.md`; tests
  `tests/test_sprint7.py`; `tests/test_retention.py` schema expectation.
- **Independent review:** two fresh reviewers (spec compliance; quality and
  security); findings resolved in this commit:
  - **staleness/corrections:** `user_correction` events now make records
    `validation="stale"`; retrieval and summaries exclude stale/corrected
    records with explicit diagnostics; explicit confidence clamped into
    bounds.
  - **privacy/redaction:** prompt-like/transcript content rejected; key,
    event_id, evidence refs, provenance and confidence notes/content are
    redacted before persistence; promotion rejects secret-like or
    injection-poisoned content regardless of caller flags.
  - **promotion integrity:** digest-bound validation/security/conflict/
    evaluation reports required; built-in security scan; global/policy/skill/
    executable approvals require HMAC-signed approval tokens bound to trusted
    approver keys and digest; redacted storage; rollback requires matching
    scope + trusted approver recorded in `rollback_approver`; export/delete/
    prune controls added.
  - **retrieval/summaries:** exact joined-summary token measurement includes
    newline separators; evidence validation with optional root does not oracle
    existence when root absent; word-boundary symbol matching and optional
    sha256 suffix; evidence metadata only from accepted records;
    `compare_memory_processing_modes` added with background processing
    explicitly hypothetical/disabled.
  - **confidence robustness:** `ConfidenceEvent` defaults untrusted/unverified;
    `heuristic=False` calibrated labels rejected (no held-out calibration
    procedure); initial bounds clamped; notes redacted.
  - **controls/migrations:** memory events inspect/export/delete/prune;
    export excludes soft-deleted records by default; promotion
    export/delete/prune; rollback helper prevents masking begin/commit errors;
    v11->v12 additive migration backup/restore test; tests expanded to 8.
- **Verification (offline):** `tests/test_sprint7.py` 8 passed; combined S7 +
  S6 + DB/migration/retention/layout/request-identity suites 54 passed, 1
  skipped (Windows symlink); `ruff check`/format clean; `mypy agent_foundry`
  clean. Full `scripts/check.py --all` remains pending; not claimed.
- **NOT_RUN / limits:** no live provider, background inference, external
  evaluator/approver identity verification or skill/global-config mutation;
  confidence remains heuristic; reports/approver keys are caller-provided
  offline evidence; no live task-success or capture-cost measurement claimed.


## EV-021 — Sprint 8 evaluation platform, optimization, skill efficacy and review closure

- **Tasks:** S8-01 evaluation platform (`agent_foundry/evaluation_platform.py`);
  S8-02 candidate optimization (`agent_foundry/candidate_optimization.py`);
  S8-03 skill efficacy/judge agreement (`agent_foundry/skill_efficacy.py`);
  docs `docs/evaluation-platform.md`, `docs/candidate-optimization.md`,
  `docs/skill-efficacy.md`; tests `tests/test_sprint8.py`.
- **Independent review:** two fresh reviewers (spec compliance; quality and
  security); findings resolved in this commit:
  - **held-out/arm separation:** arms now receive only `ArmInput` (case id,
    category, public input), never expected labels/split/negative-control
    metadata; negative controls are reported separately and validate the
    verifier without inflating arm success rates or rewarding exceptions.
  - **evaluation evidence:** added `registry_verifier` adapter over existing
    `verifiers.py`; output previews/hashes are computed over redacted output
    and governance redaction covers bearer/authorization tokens.
  - **candidate gates:** case-weighted cluster bootstrap fixes unequal-cluster
    quality/cost/latency estimates; same-metric benefit must clear thresholds
    on validation and final splits; zero-baseline cost regressions are
    negative; `max_changes` fixed to 1; positive benefit threshold required;
    deterministic critical check callables are mandatory on both splits;
    duplicate observations/split manifests rejected; train observations/splits
    validated; budget sums validation+final and validates splits first; A/A
    compares observations (false-win vs no-difference) instead of a flag.
  - **artifact approvals:** `artifact_digest` now binds version and parent
    version preventing replay across versions; rollback/activation approval
    tests strengthened.
  - **skill efficacy/judge:** exact-count negative-delta comparison avoids
    rounding/tiny-rate errors; duplicate case IDs rejected; `judge_agreement`
    computes kappa over the full observed label union, reports
    diagnostic/qualification flags and reference provenance.
- **Verification (offline):** `tests/test_sprint8.py` 8 passed; combined
  S8+S7+S6 targeted 25 passed earlier in review cycle; `ruff check`/format
  clean; `mypy agent_foundry` clean. Full `scripts/check.py --all` remains
  pending/not claimed.
- **NOT_RUN / limits:** no live provider/model/harness, no external benchmark
  aggregate import, no automatic promotion/global config mutation; observations
  and critical check callables remain caller-provided fixtures.

## EV-022 — Sprint 9 work map, UX and distribution validation with review closure

- **Tasks:** S9-01 work map (`agent_foundry/work_map.py`, `docs/work-map.md`);
  S9-02 UX helpers and offline CLI/settings audit (`agent_foundry/ux.py`,
  `docs/ux.md`); S9-03 distribution metadata validation and default-deny
  publish boundary (`agent_foundry/distribution.py`, `docs/distribution.md`,
  `claude_code_plugin.json` license field, `docs/releasing.md` migration/
  troubleshooting sections); tests `tests/test_sprint9.py`; plan
  `docs/plans/SPRINT9_PLAN.md`.
- **Independent review:** two fresh reviewers (quality/security; spec
  compliance); findings resolved in this commit:
  - **work map:** ANSI stripped before redaction for actor/adapter/strings/
    field names; nested payload mapping keys sanitized/redacted; payloads
    recursively frozen on storage and deep-copied on export; retention age-checks
    all events (out-of-order safe) and keeps newest max_events; unknown ingest
    fields sanitized/dropped; replay sanitizes actor/adapter; missing key vs
    None divergence; `_terminal_safe` thaws nested mappings and sanitizes keys;
    confidence values must be finite numbers in [0,1], calibrated requests raise
    even without values; async renderer with bounded queue/backpressure drops
    and failure isolation latch.
  - **UX:** ANSI-before-redaction and newline/tab/control flattening prevent
    forged output lines; all explanation fields sanitized/redacted; dry-run
    explicitly `executed=False`; offline guidance honest; added preserved-user-
    settings test confirming `init_config(force=False)` leaves existing config
    byte-for-byte untouched; documented CLI/offline audit limits.
  - **distribution:** required versions and MIT license on package/plugin,
    manifest ID/version checks across root and native plugin manifests when
    present, server repository URL and package identifier/version/registry checks,
    graceful malformed/Unicode/non-table TOML, non-dict script handling,
    telemetry detection avoids "telemetry disabled" false positives, required
    releasing doc sections validated, publish preconditions require exact
    `RELEASE_ENABLED == "true"`, literal booleans and validated report; never
    publishes or uses network.
  - **formatting/typing:** S8 mypy typing fixes included; ruff format applied
    to previously unformatted S6/S7 files so format gate is clean.
- **Verification (offline):** `tests/test_sprint9.py` 8 passed;
  `tests/test_sprint9.py tests/test_sprint6.py tests/test_sprint7.py` 33 passed;
  `ruff check` clean; `ruff format --check` clean (173 files); `mypy
  agent_foundry` clean (69 files). Full `scripts/check.py --all` remains
  pending/not claimed at S9 closure; live install/upgrade/uninstall and
  registry/marketplace publication are NOT_RUN.
- **NOT_RUN / limits:** no live harness hooks/terminal UI process, no live
  fresh-install/upgrade/uninstall on supported OS, no registry/marketplace
  publication, no model calls; UX helpers are library APIs not wired into every
  CLI subcommand; distribution validation is static metadata only.

## EV-023 — Sprint 10 qualification matrix, handoff and final verification

- **Tasks:** S10-01 qualification profile/matrix
  (`agent_foundry/qualification.py`, `scripts/qualification.py`,
  `evals/qualification/matrix.json`, `docs/qualification.md`); S10-02 final
  handoff/verification (`docs/handoff.md`, `docs/testing.md` S10 section,
  tracker closure); tests `tests/test_sprint10.py`; plan
  `docs/plans/SPRINT10_PLAN.md`.
- **Independent review:** fresh spec/quality/security reviewer; findings
  resolved in this commit:
  - **G7 artifact hashing:** probe temp project root no longer shadows the
    candidate root, so governance durable artifact hashes are actual digests
    (tests assert non-MISSING for G5/G7/G9 artifacts).
  - **exact candidate binding:** fingerprint now covers tracked root files and
    include/requirements manifests, harness adapter directories, assets, bench,
    community, data, product docs (excluding private `docs/research`, internal
    `docs/plans` and `docs/handoff.md`), evals and workflows; symlinked files
    and paths resolving outside the candidate root are excluded; local git
    HEAD/branch/tracked-dirty status hash is captured and `--revision` defaults
    to git HEAD(+dirty) instead of an unverified working-tree label.
  - **PASS gate integrity:** `build_matrix` requires a 64-hex candidate
    fingerprint and non-empty candidate revision; PASS gates require
    command/configuration/evidence/reviewer plus non-empty artifact mappings
    whose values are 64-hex or `sha256:`-prefixed digests; mixed artifact key
    types normalize deterministically; unused `prefix` parameter removed.
  - **drift checks:** `--check` verifies canonical bytes (CRLF/format drift
    rejected), JSON readability, revision and source drift while comparing
    historical git capture separately; offline probes return FAIL on unexpected
    allow/deny/recovery/adversarial states and BLOCKED if required artifacts are
    missing.
- **Verification (offline):** `tests/test_sprint10.py` 4 passed, 1 skipped
  (Windows symlink creation unavailable); `ruff check`/format and
  `mypy agent_foundry` clean; qualification script output
  `overall_status=BLOCKED` with counts PASS=0, PARTIAL_OFFLINE=5, FAIL=0,
  BLOCKED=1, NOT_RUN=8, INCONCLUSIVE=0; generated
  `evals/qualification/matrix.json` verified with `--check --revision
  <recorded-revision>`. Full `scripts/check.py --all` outcome and exact failed
  gates are recorded in `docs/handoff.md`; outputs are not upgraded to PASS
  without live/human evidence.
- **NOT_RUN / limits:** no live artifact install, harness/MCP/OS matrix, model
  efficacy/efficiency/routing evaluation, SBOM/provenance verification, live
  release/OIDC or registry publication; overall qualification remains BLOCKED
  and `release_authorized=false`.
