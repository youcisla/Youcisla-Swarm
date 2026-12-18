# Youcisla-Swarm implementation tracker

Authoritative execution state for the ten-sprint transformation in
`docs/plans/MASTER_IMPLEMENTATION_PLAN.md`. Update this file after every
bounded work package; the evidence register is `docs/plans/EVIDENCE_REGISTER.md`.
Later sprints are expanded immediately before their entry gate, not upfront.

## Execution environment

| Field | Value |
|---|---|
| Repository | `youcisla/Youcisla-Swarm` (remote `origin`) |
| Base revision | `df72df80a8423a72584ce90c1d9988b33fdfc8b8` |
| Working branch | `sprint/1-foundation` (branched from `main`; no push to `main`) |
| Version | `0.6.0` (`package.json` = `pyproject.toml`) |
| Python | managed CPython 3.12.13 in `.venv` (host default 3.14.6) |
| Node / npm | v26.12.1 / 11.20.0 |
| OS | Windows 11 Education 10.0.26300 (MINGW64/Git Bash) |
| Harness | Claude Code desktop (`CLAUDE_CODE_ENTRYPOINT=claude-desktop-3p`, SDK 0.3.347) |
| Model routing | host-managed; `ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic` (DeepSeek endpoint) |
| Unrelated state | untracked `.claude-flow/` local state, left untouched and never committed |

## Status legend

`TODO` not started · `IN_PROGRESS` active · `BLOCKED` external dependency ·
`DONE` implementation + local verification complete · `PARTIAL` implemented
with open acceptance item · `DEFERRED` / `REJECTED` / `NOT_RUN` as defined by
the master plan. Implementation status is independent of qualification status
(`PASS`, `FAIL`, `BLOCKED`, `NOT_RUN`, `NOT_APPLICABLE`, `INCONCLUSIVE`).

## Sprint rollup

| Sprint | Focus | Status | Entry gate |
|---|---|---|---|
| 1 | Baseline, descriptions, routing, provenance, identity, release gating | IN_PROGRESS | approved v6.1 |
| 2 | Portable foundation and protected capability registry | TODO | Sprint 1 core offline work |
| 3 | Skills, agents and intelligent routing | TODO | 1, 2 |
| 4 | Adaptive orchestration and agents | TODO | 2, 3; Sprint 6 policy boundary |
| 5 | Context and resource efficiency | TODO | 2, 3 |
| 6 | Governance, security and durable execution | TODO | 2 |
| 7 | Persistent intelligence and learning | TODO | 5, 6 |
| 8 | Evaluation-driven optimization | TODO | 3–7 |
| 9 | Observability, UX and distribution | TODO | 2, 5, 6 |
| 10 | Integrated qualification and controlled release | TODO | prior gates |

## Sprint 1 — approved v6.1

| ID | Prio | Depends | Role | Status | Commit | Evidence |
|---|---|---|---|---|---|---|
| AF-000 | P0 | — | Testing/benchmark engineer | DONE | dd5c8ac | EV-000 |
| AF-001 | P0 | AF-000 | Testing/benchmark engineer | DONE | pending | EV-001 |
| AF-002 | P0 | AF-001 | Implementation engineer + reviewer | TODO | — | EV-002 |
| AF-003 | P0 | AF-001 | Implementation engineer | TODO | — | EV-003 |
| AF-004 | P1 | — | Upstream researcher | TODO | — | EV-004 |
| AF-005 | P0 | AF-000–AF-004 | Independent reviewer | TODO | — | EV-005 |
| AF-006 | P2 | AF-000–AF-004 | Implementation engineer | TODO | — | EV-006 |
| AF-007 | P2 | AF-000–AF-004 | Testing/benchmark engineer | TODO | — | EV-007 |
| AF-008 | P0 | AF-000 | Integration/release engineer | TODO | — | EV-008 |
| AF-009 | P0 | AF-008 | Human runbook (agent prepares) | TODO | — | EV-009 |
| AF-010 | P0 | AF-005, AF-009 | Integration/release engineer | TODO | — | EV-010 |

### AF-000 — Baseline

- **Responsible role:** testing and benchmark engineer.
- **Source files/interfaces:** `skills/{core,optional}/*/SKILL.md`, `agent_foundry/{catalog,indexer,planner,config,mcp_server}.py`, `scripts/foundry-route-eval.py`, `scripts/check.py`, `hooks/skill-index*.txt`, `tests/`.
- **Upstream references:** none (local baseline).
- **Acceptance:** fresh clone reruns `scripts/foundry-baseline.py` and reproduces the numbers in `evals/baseline/af-000-baseline.json`, or the same `UNAVAILABLE` markers; per-file non-live test outcomes recorded; skill inventory, metadata/body token split, compact/full index tokens and MCP tool schema tokens measured; no catalog size hardcoded.
- **Frozen thresholds:** none yet (AF-001).
- **Test commands/results:**
  - `python scripts/foundry-baseline.py --run-tests` -> 41 skills (31+10); metadata 1,949 tok / descriptions 1,762 tok / bodies 25,919 tok; compact 828 / full 1,985 / bootstrap 888 tok; MCP 10 tools tools/list 2,154 tok + names 88 tok; routing top-1 85.8%, top-3 99.1%, MRR 0.921, gate PASS; tests 405: 399 passed, 1 failed, 5 skipped (560 s under concurrent load).
  - `python scripts/foundry-baseline.py --check` -> `baseline check passed`.
  - `pytest tests/test_baseline_measurement.py -q` -> 4 passed.
  - `ruff check` + `ruff format --check` on new files -> pass.
  - `python scripts/check.py --fast` -> 8 passed, 1 pre-existing FAIL (`docs`: 6 missing-path problems for gitignored `docs/research/` and generated `skills/index.json`); not fixed in Sprint 1.
- **Review findings:** self-review only (pending independent AF-005 review). Pre-existing test failure `test_skill_evidence.py::test_committed_records_are_current` recorded, not fixed; pre-existing `docs` gate failure recorded, not fixed. Independent review pending.
- **Rollback:** delete `scripts/foundry-baseline.py`, `tests/test_baseline_measurement.py`, `evals/baseline/af-000-baseline.json`, `docs/plans/EVIDENCE_REGISTER.md`, `docs/plans/IMPLEMENTATION_TRACKER.md`; revert `docs/testing.md` section; no production behavior changes.

### AF-001 — Frozen fixtures, thresholds, router baseline

- **Responsible role:** testing and benchmark engineer.
- **Source files/interfaces:** `evals/routing/prompts.jsonl`, `evals/routing/baseline.json`, `evals/routing/thresholds.json`, `scripts/foundry-route-eval.py`, `tests/test_route_eval.py`.
- **Upstream references:** reverse-skill (positive/negative rules and regression fixtures); lot-map/fast-anything (event map, replay, A/A controls) — exact pins in AF-004.
- **Acceptance:** per-skill activation fixtures (≥3 positive, 2 negative, 1 borderline, authored and independence recorded); versioned benchmark with protected/security-critical subset; holdout isolation recorded (or `DEVELOPMENT-VISIBLE`); `baseline_results.json` from the unmodified router with predictions, metrics, config, fixture hash and source commit; frozen regression and qualification gates as specified in v6.1; AF-002/AF-003 cannot modify frozen files without a reviewed baseline update.
- **Test commands/results:**
  - `evals/activation/fixtures.json`: 246 fixtures (41 skills × 6), author/independence `SELF_AUTHORED_DEVELOPMENT_VISIBLE`; live baseline `NOT_RUN`/`BLOCKED` (`evals/activation/baseline_results.json`).
  - `evals/routing/benchmark.json`: 166 cases (113 existing + 40 negatives + 13 protected security cases); dev 130 / holdout 36 (21.7%), holdout isolation `DEVELOPMENT-VISIBLE`; protected subset 33 cases (22 dev); 89 positive, 33 ambiguous, 44 negative.
  - Unmodified-router dev baseline (`evals/routing/baseline_results.json`): top-1 87.9% (80/91), top-3 97.8% (89/91), missed 12.1%, false activation 79.5% (31/39), correct abstention 20.5% (8/39), protected failures 9/22; qualification `UNQUALIFIED`; latency p50 3.57 ms / p95 6.48 ms. Fixture/gates hashes and `source_commit=dd5c8ac` recorded.
  - `evals/routing/gates.json` freezes regression (zero tolerance, latency allowance max(3×p95, p95+50 ms)) and qualification thresholds exactly per v6.1.
  - `evals/routing/frozen_manifest.json` records SHA-256 for 8 frozen files.
  - `pytest tests/test_af001_fixtures.py -q` -> 10 passed; ruff check/format pass.
- **Review findings:** self-review only; independent review pending AF-005. False activation is high (79.5%) because the current router has no abstention threshold; recorded honestly, not tuned in AF-001. Holdout is not isolated (`DEVELOPMENT-VISIBLE`) and this is disclosed in the benchmark and evidence.
- **Rollback:** revert the AF-001 commit; frozen files are new data files, no production code changed.

### AF-002 — Description Trap audit and correction

- **Responsible role:** implementation engineer; independent reviewer for activation claims.
- **Source files/interfaces:** `skills/**/SKILL.md` frontmatter descriptions, `scripts/foundry-lint.py`, `scripts/gen-skill-index.py`, activation evaluation harness (live-lane opt-in).
- **Upstream references:** Superpowers trigger-only descriptions; reverse-skill rules.
- **Acceptance:** heuristic flags only (does not auto-fix); rewrite only problematic descriptions preserving capability name and body procedure; lint rule with documented exceptions; paired/cluster-aware non-inferiority statistics with δQ=0.05, borderline stratum protection, coverage ≥0.90, direction-dependent worst-case missing-data sensitivity; T-NEG-1, T-POS-1, T-POS-2, T-COVERAGE-1 pass; live activation evidence is `NOT_RUN`/`BLOCKED` until authorized.
- **Test commands/results:** pending.
- **Review findings:** pending.
- **Rollback:** revert each description change independently; lint rule separately revertible; no router logic change.

### AF-003 — Routing regression framework

- **Responsible role:** implementation engineer.
- **Source files/interfaces:** `scripts/foundry-route-eval.py`, `tests/test_route_eval.py`, `tests/test_skill_index.py`, `evals/routing/thresholds.json`.
- **Upstream references:** reverse-skill regression fixtures; lot-map / fast-anything harness method.
- **Acceptance:** extend existing evaluator (no competing router); positive triggers, required combinations, negative triggers, exclusions, ambiguous, multi-skill, no-skill, near-duplicates, deterministic tie-breaking, abstention, protected subset; deliberate-defect injection fails gate, revert passes; `IMPROVED, UNQUALIFIED` at 70%→85% vs 95%; protected-subset misroute fails; abstain-all fails; gate semantics: regression fails CI, missed qualification reports `UNQUALIFIED` without failing CI.
- **Test commands/results:** pending.
- **Review findings:** pending.
- **Rollback:** revert evaluator/test commit; frozen baseline untouched unless separately reviewed.

### AF-004 — Upstream provenance

- **Responsible role:** upstream source-code researcher.
- **Source files/interfaces:** `docs/provenance/upstream.yaml` (new), `scripts/nox.sh` (original-work gate), `LICENSES.md`.
- **Upstream references:** Superpowers, reverse-skill, lot-map, fast-anything, ECC, DeepSeek Harness (pinned commits/URLs/licenses verified before reuse).
- **Acceptance:** one record per mechanism with `repo`, `url`, `commit`, `paths`, `license_spdx`, `license_file`, `reused_code`, `attribution_required`, `known_limitations`, `verified_by`, `verified_at`; licenses verified from primary sources; no copied code without compatible license + notice; unresolved upstreams recorded as `UNVERIFIED` with reason, not guessed.
- **Test commands/results:** pending.
- **Review findings:** pending.
- **Rollback:** delete `docs/provenance/upstream.yaml`; no runtime effect.

### AF-005 — Final consolidated verification

- **Responsible role:** separate spec-compliance reviewer + independent quality reviewer.
- **Source files/interfaces:** actual diff of AF-000–AF-010; all gates via `scripts/check.py`.
- **Upstream references:** none.
- **Acceptance:** two-stage review (spec compliance then quality) by context that did not implement; findings and resolutions recorded; all tests run vs baseline; backward compatibility and token/latency checks; pre-existing failures reported separately; every task has review record; deferred tasks listed.
- **Test commands/results:** pending.
- **Review findings:** pending.
- **Rollback:** N/A (verification only).

### AF-006 — Real-time work map (pilot, opt-in)

- **Entry conditions:** AF-000–AF-004 complete; existing trace/event source or minimal local event file addable; ≤1 working day; one renderer; otherwise `DEFERRED` with missing prerequisite.
- **Responsible role:** implementation engineer + security reviewer.
- **Source files/interfaces:** existing event/trace sources (`agent_foundry/timing.py`, `agent_foundry/reporting.py`, `agent_foundry/logging_db/*`), terminal renderer + deterministic replay.
- **Acceptance:** stations listed in v6.1; `SKILL_BODY_LOAD_NOT_OBSERVED` with enumerated cause; calibrated confidence only; replay deterministic; first-divergence diff; redaction before persistence (sentinel secret absent); escaping; bounded storage/CPU; renderer fault isolation; no cause asserted without evidence. Outcome: `IMPLEMENTED/DEFERRED/BLOCKED/REJECTED`.
- **Test commands/results:** pending.
- **Review findings:** pending.
- **Rollback:** disable renderer via config switch; revert commit.

### AF-007 — Verification-gated optimization (pilot, opt-in)

- **Entry conditions:** AF-000–AF-004 complete; reusable task set + metric; live budget ≤2 hours and call cap authorized; otherwise `DEFERRED`.
- **Responsible role:** testing/benchmark engineer.
- **Source files/interfaces:** `agent_foundry/eval.py`, `agent_foundry/calibration.py`, `scripts/foundry-eval.py`, `scripts/foundry-bench.py`.
- **Acceptance:** private candidates, redacted recorded tasks, fixed holdout, replay vs original, A/A control, non-inferiority δQ/δC, paired/cluster CIs, never auto-promote; `foundry check --runs N` verdict `ACCEPT/INCONCLUSIVE/REJECT`; acceptance cases per v6.1. Outcome recorded honestly.
- **Test commands/results:** pending.
- **Review findings:** pending.
- **Rollback:** candidate disabled by default; revert commit.

### AF-008 — Repository identity migration (core)

- **Responsible role:** integration and release engineer.
- **Source files/interfaces:** `package.json`, `pyproject.toml`, README/INSTALL/docs install URLs, installers, `server.json`, badges, workflows, plugin manifests, `scripts/check-identity.py` (new), `docs/identity-migration.md` (new).
- **Upstream references:** none.
- **Acceptance:** `scripts/check-identity.py` offline deterministic, matches URL variants, path+reason allowlist only, stale allowlist fails, historical entries cannot cover live operational URLs, reports line + host/path, reads slug from `git remote get-url origin`; identity check passes; install URLs resolve; `npm pack --dry-run` and `python -m build` succeed; provenance dry run shows `repository.url` matching `youcisla/Youcisla-Swarm`; recorded decision on display name, MCP registry name, package names.
- **Test commands/results:** pending.
- **Review findings:** pending.
- **Rollback:** revert commit; re-run identity check on prior tree.

### AF-009 — Trusted publisher rebind (human runbook, blocks publish)

- **Responsible role:** human operator (agent prepares runbook + evidence file).
- **Source files/interfaces:** `docs/plans/AF-009-trusted-publisher-rebind.md` (or `docs/releasing.md` section), `.github/workflows/release.yml`.
- **Acceptance:** runbook with exact npm/PyPI/MCP-registry commands and verification steps committed; evidence file path recorded with human completion status; no long-lived tokens; publish blocked while rebind incomplete.
- **Test commands/results:** pending.
- **Review findings:** pending.
- **Rollback:** not applicable; human reverses trust changes only with authorization.

### AF-010 — Automatic publish on every push to main (core; gated)

- **Responsible role:** integration and release engineer; security review.
- **Source files/interfaces:** `.github/workflows/release.yml`, release scripts, docs.
- **Upstream references:** none.
- **Acceptance:** trigger/concurrency and source-first reservation algorithm exactly as v6.1; durable release assets before publish; reconcile-only publish; activation gate `vars.RELEASE_ENABLED` default false; least-privilege permissions; no NPM_TOKEN/PyPI token; tag/branch protection safety; acceptance A–H covered by mocked/offline tests; `RELEASE_ENABLED` never enabled by agent.
- **Test commands/results:** pending.
- **Review findings:** pending.
- **Rollback:** workflow revert + `RELEASE_ENABLED=false`; registry recovery is not git rollback (deprecate/yank + patch; never auto-delete/unpublish).

## Sprint 2 — portable foundation and protected capability registry (proposed)

| ID | Prio | Depends | Role | Status | Source files/interfaces | Acceptance summary |
|---|---|---|---|---|---|---|
| S2-01 | P0 | S1 offline | Release/implementation engineer | TODO | manifests, `scripts/install.js`, `scripts/check-package.py`, `scripts/install.*`, packaging tests | Canonical portable skills package + generated adapters; native load without Python/daemon/MCP; malformed/missing/containment tests; built artifact parity |
| S2-02 | P0 | S2-01 | Implementation engineer | TODO | new versioned capability descriptor module; host detection; `docs/harness-compatibility.md` | Versioned descriptor; detection via supported interfaces; unknown=unsupported; native/adapter/partial/unsupported matrix |
| S2-03 | P0 | S2-01 | Implementation engineer + security reviewer | TODO | `agent_foundry/catalog.py`, `agent_foundry/indexer.py`, `tests/test_project_scope.py` | Layered global/user/project/session registry; qualified IDs; deterministic precedence; protected policy namespace; lazy load; cache invalidation; duplicate/symlink/malicious-override/stale/concurrency tests |
| S2-04 | P1 | S2-02, S2-03 | Implementation engineer | TODO | hooks/bootstrap, adapters, manifests | Optional compact bootstrap + per-harness mappings; no duplicate hooks/forced injection; statistical/missing-data rules; rollback via adapter/config switch |

## Sprint 3 — skills, agents and intelligent routing (proposed)

| ID | Prio | Depends | Role | Status | Source files/interfaces | Acceptance summary |
|---|---|---|---|---|---|---|
| S3-01 | P0 | S1, S2 | Catalog engineer | TODO | `skills/**`, `agents/**`, `scripts/foundry-lint.py`, `scripts/check-catalog.py` | Full inventory; tiers; lint/frontmatter/reference/executable checks; migration notes; preserve IDs |
| S3-02 | P0 | S1, S2, S3-01 | Testing/benchmark engineer | TODO | `agent_foundry/planner.py`, `scripts/foundry-route-eval.py`, eval corpus | Compare lexical/N-gram/rule/near-duplicate/negative triggers; deterministic first pass; abstention; precision/recall/top-k/false/missed/latency/false-load tokens; protected cases |
| S3-03 | P0 | S3-01, S3-02 | Implementation engineer | TODO | skill dependency/composition metadata; planner | Declared prerequisites/exclusions/ordering/effects/context cost; minimal compatible set under budget; cycle/conflict tests; protected policy precedence; single-skill fallback |
| S3-04 | P1 | S3-02 | Implementation engineer | TODO | routing/assessment module; policy logging | Cheap-signal classification; opt-in budgeted model escalation; calibration vs labels; no raw prompts; feature-flag rollback |

## Sprint 4 — adaptive orchestration and agents (proposed)

| ID | Prio | Depends | Role | Status | Source files/interfaces | Acceptance summary |
|---|---|---|---|---|---|---|
| S4-01 | P0 | S2, S3; S6 policy | Orchestration engineer | TODO | `agent_foundry/planner.py`, `executor.py`, `loop.py`, `model_catalog.py`, `retry_policy.py` | Strategy selection by task/risk/budget; zero extra calls for simple tasks; bounded escalation; host fallback; cancellation |
| S4-02 | P0 | S4-01 | Orchestration engineer | TODO | new versioned workflow contract; `loop.py`, `logging_db/*` | DAG state with dependencies/acceptance/ownership/deadlines/budgets/retry/terminal states; validation; compact checkpoints; worktree merge review |
| S4-03 | P0 | S4-02 | Orchestration engineer + security reviewer | TODO | delegation interfaces; policy enforcement | Advisor/engineer/reviewer roles; bounded fan-out/depth; explicit contracts; authority/budget propagation; advisory vs enforced labeling; cancellation/budget/unauthorized tests |
| S4-04 | P0 | S4-01, S4-02 | Testing + implementation engineer | TODO | verifiers, review loop, judge integration | Spec compliance then quality review; independent context for risky work; deterministic verifiers first; bounded loops; disagreement/fabrication/trivial bypass tests; paired efficacy comparison |

## Sprint 5 — context and resource efficiency (proposed)

| ID | Prio | Depends | Role | Status | Source files/interfaces | Acceptance summary |
|---|---|---|---|---|---|---|
| S5-01 | P0 | S2, S3 | Token-efficiency engineer | TODO | context assembly, `executor.py`, `scripts/gen-skill-index.py` | Separate budget accounting; tokenizer or labelled approximation; explicit per-task budget; lazy disclosure/dedup/bounded output/recoverable refs; preserve critical instructions; large/Unicode/repeat/exhaustion tests |
| S5-02 | P1 | S5-01 | Token-efficiency engineer | TODO | retrieval helpers; host search tools; optional LSP adapter | Native symbol/search first; repo map/LSP only if insufficient; stale index/fallback/language coverage; measure tokens + success; no mandatory service |
| S5-03 | P0 | S5-01 | Performance engineer | TODO | `agent_foundry/perf_cache.py`, `spill.py`, `timing.py`, tests | Content/config/model/trust keyed cache; invalidation/no cross-project leak; compare compression strategies; cold/warm p50/p95, tokens, cost/success; A/A; retention/redaction |
| S5-04 | P1 | S5-01 | Implementation engineer + security reviewer | TODO | MCP tool exposure; optional code-mode sandbox experiment | Progressive discovery/bounded results/batching only sandboxed opt-in; compare schema overhead and call savings; fallback; independent rollback |

## Sprint 6 — governance, security and durable execution (proposed)

| ID | Prio | Depends | Role | Status | Source files/interfaces | Acceptance summary |
|---|---|---|---|---|---|---|
| S6-01 | P0 | S2 | Security/governance reviewer | TODO | `invocation.py`, `policy.py`, `local_auth.py`, `attest.py`, policy sinks, budget accounting | Execution scope identity/project/effects/deadline/budget/approval/attenuation; enforce at boundary; advisory labeling; fail-safe; allow/deny/deny-all/audit-only tests |
| S6-02 | P0 | S6-01 | Security reviewer | TODO | isolated adversarial fixtures; static scans | Tool/skill/memory poisoning, injection, traversal/symlink, exfiltration, approval forgery, budget exhaustion, dependency compromise; synthetic secrets; redacted audit evidence; no third-party attacks |
| S6-03 | P0 | S6-01 | Durable-execution engineer | TODO | `logging_db/*`, `replay.py`, retry/idempotency code | Transactional claims, revisions, durable records, idempotency keys, unknown-outcome; crash/concurrent/expired/corrupt interruption tests; reconcile non-idempotent effects; no exactly-once claim without support |
| S6-04 | P0 | S6-01, S6-03 | Release/security engineer | TODO | audit log, provenance, SBOM scripts, signing | One decision per governed call; fail-closed protected actions when audit unavailable; redaction/retention/tamper protection; SBOM/scans/signed provenance; offline restore/migration tests |

## Sprint 7 — persistent intelligence and learning (proposed)

| ID | Prio | Depends | Role | Status | Source files/interfaces | Acceptance summary |
|---|---|---|---|---|---|---|
| S7-01 | P0 | S5, S6 | Memory engineer + security reviewer | TODO | existing persistence (`logging_db/*`), typed memory model | Separate capture/redaction/summary/retrieval/promotion; atomic scoped facts with provenance/confidence/freshness/revision; opt-in; inspect/export/delete; isolation/deletion/stale/poison/concurrency tests |
| S7-02 | P0 | S7-01 | Learning engineer | TODO | bounded confidence update rule; ECC defect investigation record | Evidence-based bounded updates; no frequency=correctness; duplicate/correction/untrusted tests; held-out calibration; confidence never authorizes action |
| S7-03 | P1 | S7-01 | Retrieval engineer | TODO | scoped memory retrieval + typed summaries | Token-budgeted relevant retrieval; evidence-backed summaries + freshness; no background inference default; regeneration/redaction/no-memory tests; measure precision/success/savings/cost |
| S7-04 | P0 | S7-01, S7-02 | Learning engineer + reviewer | TODO | promotion pipeline, versioning/audit/rollback | Learned behaviors separate from trusted instructions; provenance/validation/conflict/security/independent eval + explicit approval for global/executable; version/audit/rollback; no uncontrolled self-modification |

## Sprint 8 — evaluation-driven optimization (proposed)

| ID | Prio | Depends | Role | Status | Source files/interfaces | Acceptance summary |
|---|---|---|---|---|---|---|
| S8-01 | P0 | S3–S7 | Evaluation engineer | TODO | `agent_foundry/eval.py`, `calibration.py`, `verifiers.py`, eval corpora | Separate evaluation lanes; paired identical-condition comparisons; deterministic verifiers, held-out, negative controls, sample-size justification; redacted raw evidence + uncertainty; dataset custody |
| S8-02 | P1 | S8-01; AF-007 | Optimization engineer | TODO | `foundry check` optimization flow, candidate artifacts | Offline candidates for descriptions/skills/rules/workflows; no mandatory DSPy; train/val/final; immutable active artifact; one bounded change; A/A; predeclared δQ/δC; paired/cluster bounds; no auto-promotion; worsen/holdout/A-A/budget tests |
| S8-03 | P0 | S8-01 | Evaluation engineer | TODO | skill efficacy + judge agreement reports | Curated vs no-skill paired baseline; negative deltas; per-domain/harness; cost/success; judge agreement vs deterministic/human labels; qualification vs diagnostics separate; reproducible commands |

## Sprint 9 — observability, UX and distribution (proposed)

| ID | Prio | Depends | Role | Status | Source files/interfaces | Acceptance summary |
|---|---|---|---|---|---|---|
| S9-01 | P1 | S2, S5, S6; AF-006 | Observability engineer + security reviewer | TODO | local event map + optional HTML view; adapters | Router/skills/tools/agents/context/memory/verification/errors/concurrency; honest unavailable signals; calibrated confidence only; deterministic replay/first divergence; bounded resources/retention; allowlist + redact; escaping; no network/model default; renderer fault isolation; no duplicate host meters |
| S9-02 | P0 | S2, S5, S6 | UX engineer | TODO | CLI help/setup/status/errors/diagnostics/mode/config/docs | Clear defaults, actionable errors, dry-run, explain routing/permissions, accessible output; fresh install/first task/upgrade/uninstall/offline/rollback/preserved settings tests; measured setup time/success |
| S9-03 | P0 | S9-02 | Release engineer | TODO | actual npm/PyPI artifacts, plugin manifests, compatibility docs | Validate built artifacts/manifests/compatibility; publication requires explicit authorization; preserve IDs/notices; verified channels; migration/deprecation/release notes/troubleshooting; no mandatory telemetry |

## Sprint 10 — integrated qualification and controlled release (proposed)

| ID | Prio | Depends | Role | Status | Acceptance summary |
|---|---|---|---|---|---|
| S10-G0..G13 | P0 | all applicable | Independent qualification panel | TODO | Gate matrix G0–G13 against exact release candidate artifacts with command/config/hashes/evidence/status/reviewer/remediation; failed mandatory gate blocks release; missing live evidence blocks behavioral claims only; declare profile/gates before running; no silent relaxation |

## Next action queue

1. Finish AF-000 baseline script/evidence, commit.
2. AF-001 freeze fixtures/thresholds/baseline results.
3. AF-002 audit + corrections; AF-003 gate framework; AF-004 provenance; AF-008 identity (independent offline work can proceed in parallel once AF-000 completes).
4. AF-005 independent review; AF-010 release workflow gated; AF-006/AF-007 entry decisions.
