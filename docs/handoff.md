# Implementation handoff

This handoff summarizes the offline implementation program from Sprint 1
through Sprint 10 on branch `sprint/1-foundation`. Nothing was pushed to
`main`; no production publishing, registry setting change, trusted-publisher
rebinding, branch-protection change or live/paid model evaluation was performed.

## Current outcome

- **Offline implementation:** Sprints 1–9 are complete and committed; Sprint 10
  qualification tooling, matrix, tests and handoff docs are included in the
  final closure commit.
- **Qualification:** `evals/qualification/matrix.json` is **`BLOCKED`**
  (`qualified=false`, `release_authorized=false`): 5 `PARTIAL_OFFLINE`,
  1 `BLOCKED` (G13 human/release actions), 8 `NOT_RUN` (live/OS/artifact
  evidence), 0 `PASS`, 0 `FAIL`, 0 `INCONCLUSIVE`. This is intentional and
  honest: offline fixtures cannot qualify live gates.
- **Release:** `RELEASE_ENABLED` is unset; AF-009 trusted-publisher and GitHub
  environment actions remain human-owned; live release is `NOT_RUN`.
- **Claims:** no live task efficacy, setup-time, adoption, OS-matrix, model or
  marketplace publication result is claimed. Offline findings remain scoped to
  their fixtures/tests.

## Commits (oldest to newest)

| Commit | Summary |
|---|---|
| `dd5c8ac` | AF-000 reproducible offline baseline measurement |
| `429d284`, `6edd90a` | AF-001 frozen activation fixtures, routing benchmark, gates and baseline |
| `acf928e` | AF-008 repository identity migration |
| `54a0826`, `11faea0` | AF-003 routing regression framework; AF-002 trigger-only descriptions |
| `0f30933`, `845359d` | AF-004 provenance register; AF-009 trusted-publisher runbook evidence |
| `34f2e1d`, `5e11ad4` | AF-010 source-first release workflow gate; AF-005 Sprint 1 closure |
| `d0ab541` … `7ff83ae` | Sprint 2: portable packaging, capabilities, layered registry, activation and review fixes |
| `5d358e3` … `52da92c` | Sprint 3: catalog audit, routing-mode comparison, composition, task assessment and review fixes |
| `e2503da` | Sprint 4: strategy, workflow, delegation and verification |
| `7e52546` | Sprint 5: context budget, retrieval, cache policy and tool exposure |
| `1fafc6a` | Sprint 6: governance, adversarial fixtures, durable state and audit chain (schema v11) |
| `f025de0` | Sprint 7: scoped memory, confidence evolution, retrieval and promotion gates (schema v12) |
| `e85c8cb` | Sprint 8: paired evaluation, candidate optimization and skill efficacy |
| `f4cfe8c` | Sprint 9: work map, UX helpers and distribution validation |
| S10 closure commits | Sprint 10 qualification profile/matrix tooling, docs, handoff and matrix artifact (latest two commits) |

## Verification

Passed (offline, deterministic):

- Sprint tests: `tests/test_sprint10.py` 4 passed, 1 skipped (Windows symlink); `tests/test_sprint9.py`
  8 passed; combined S6/S7/S9 33 passed. Earlier sprint closure runs recorded
  in `docs/plans/EVIDENCE_REGISTER.md` (EV-011–EV-022).
- Static checks: `ruff check agent_foundry tests scripts` clean;
  `ruff format --check agent_foundry tests scripts` clean (173 files);
  `mypy agent_foundry` clean (69 files).
- Qualification CLI offline probe: overall `BLOCKED`, counts as above;
  `scripts/qualification.py --check --revision <recorded-revision>` verified
  after matrix generation.
- Site data regenerated with `python scripts/gen-site-data.py` after docs
  changes.

Fast gate run:

- `python scripts/check.py --fast --json`: 10 of 11 fast gates passed (`version`,
  `catalog`, `identity`, `encoding`, `content-lint`, `route-eval`,
  `route-benchmark`, `metrics`, `claims`, `web`); only `docs` failed, with the
  single `AGENTS.md:39` privacy-path warning noted above.

Full gate run:

- `python scripts/check.py --all --json` (completed 16-minute run): `ok=false`
  with 2 failed gates, both load-sensitive/flaky:
  - `pytest`: 1 failed, 621 passed, 11 skipped in 325 s —
    `tests/test_bench_tools.py::BenchHarnessTests::test_baseline_comparison_on_identical_environment`
    failed under host load; targeted rerun `pytest tests/test_bench_tools.py -q`
    passed 9/9.
  - `coverage`: 1 failed, 621 passed, 11 skipped, total coverage 83.87%
    (required 65%) in 472 s — `tests/test_portable_packaging.py::PortablePackagingTests::test_bundle_is_deterministic_flat_and_runtime_free`
    failed under instrumentation/load; targeted rerun (with `--cov=agent_foundry`)
    passed.
  - All other `--all` gates passed: `ruff`, `ruff-format`, `mypy`,
    `installer`, `bench`, `package`, `generated`.
  - A later retry hit host clock/sleep stalls and both long-running gates
    exceeded their 600 s timeout without reporting a test failure; it is not
    counted as a pass.
- Targeted post-fix verification: `python -m pytest
  tests/test_baseline_measurement.py tests/test_catalog_audit.py -q` 11
  passed; `python -m pytest tests/test_bench_tools.py -q` 9 passed;
  `python -m pytest tests/test_sprint10.py -q` 4 passed, 1 skipped; combined
  S6-S10 + baseline/catalog/portable-packaging target `69 passed, 3 skipped`;
  catalog audit artifact regenerated and `--check` current; `python
  scripts/gen-site-data.py --check` current; qualification matrix `--check`
  current.

Known notes:

- Pre-existing documentation references in `CONTRIBUTING.md`, `SECURITY.md`,
  `docs/architecture.md`, `docs/retrieval.md`, `docs/composition.md` and
  `docs/catalog-audit.md` were corrected without changing privacy/layout rules.
  `AGENTS.md` keeps its original privacy wording byte-for-byte because the
  committed AF-000 baseline measurement pins its bytes/tokens; `check-docs.py`
  therefore still reports that single pre-existing inline-path warning.
- `tests/test_bench_tools.py::test_baseline_comparison_on_identical_environment`
  is load-sensitive; a targeted rerun previously passed when it failed under
  heavy parallel load.

Not run / not claimed:

- Clean npm/PyPI artifact build/install and hash verification (G0); live
  harness/MCP/OS compatibility matrix (G1, G2, G8); live provider/model paired
  efficacy/efficiency/routing evaluation (G5, G6, G10); full release SBOM,
  dependency-scan and provenance verification (G9); real OS lifecycle
  install/upgrade/uninstall and rollback matrix (G11); first-task UX audit
  (G12); registry/marketplace publication or OIDC release (G13).
- No live paid model calls, no network publication, no changes to registry
  settings, trusted publishers or branch protection.

## Remaining blockers and human actions

1. Complete AF-009 trusted-publisher actions and GitHub `release`/`pypi`
   environment protections; keep `RELEASE_ENABLED` unset until explicit
   authorization.
2. Execute and evidence the live/OS/artifact/runtime gates listed above
   against the exact candidate recorded in `evals/qualification/matrix.json`.
3. Complete release-scope security/operational recovery/host-governance
   reviews (G3, G4, G7) and record artifact hashes, commands and reviewers.
4. Only after every mandatory gate has complete `PASS` evidence and a human
   authorizes it, perform controlled release/reconciliation and update the
   matrix and release notes.

## Safe rollback order

All sprint additions are additive modules, tests, docs and generated site data;
schema changes (v11, v12) are additive tables. To roll back, revert in reverse
order starting with the final S10 commit, then `f4cfe8c` (S9), `e85c8cb` (S8),
`f025de0` (S7), `1fafc6a` (S6), `7e52546` (S5), `e2503da` (S4), Sprint 3
closure commits, `7ff83ae` (S2 review), Sprint 2 commits, and Sprint 1
commits as needed. Do not rewrite published history or push to `main`; keep
`RELEASE_ENABLED` unset. For a bad release-automation change, follow
`docs/releasing.md` safe rollback order and never reuse published versions.

## Safe next steps

1. Review `docs/qualification.md` and the `G0–G13` table; assign human owners
   for blocked/live gates.
2. Run the exact-candidate checks listed under each gate and update evidence
   through the matrix input only with real command output, artifact hashes and
   reviewer identity.
3. Keep offline CI deterministic; run live lanes only with explicit
   authorization and budget. Do not relax mandatory gates or substitute
   synthetic evidence for live evidence.
