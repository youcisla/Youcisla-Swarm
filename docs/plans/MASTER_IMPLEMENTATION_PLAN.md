# Youcisla Swarm: master plan

**Version 2.0.** Version 1.0 described sprints 2 to 10 as open work. This version
keeps their goals and gates, drops rules that only described how an agent should
work, and records for every item what exists, what does not, and why. The full
text of version 1.0 is in the git history of this file.

The product was called Agent Foundry (repository `youcisla/Agent-Foundry`) until
0.8. [docs/identity-migration.md](../identity-migration.md) covers the rename.

## 1. Goal and limits

Help a coding agent finish more tasks per unit of time, tokens and money. Copy
nothing for its popularity.

| Mode | What runs | Needs |
|---|---|---|
| Skills only | The coding tool loads the skills itself | Nothing else. No extra model call |
| Assisted | `plan`, `repo-map`, `memory`, MCP tools | The Python runtime. No model call unless reranking is on |
| Managed | `run`, `loop`, `workflow`, `eval`, `compare` | The runtime and a model provider |

- The runtime controls only its own model calls. It cannot stop a coding tool
  that acts by itself, and never says it can.
- No required service, vector database, message bus or model router.
- An improvement counts when it was measured. A missing result is reported as
  missing.

## 2. What changed in this version

| Version 1.0 | Now | Reason |
|---|---|---|
| Ten sprints in a fixed order | One status table | Most items did not depend on each other |
| Status outside the plan | Status next to each item | The plan and the code had drifted apart |
| About 35 outside projects to study with pinned revisions | Mechanisms built from the need itself | No outside code was copied, so there is nothing to pin or license |
| Token counts by the real tokenizer | Labelled estimates | A tokenizer per provider adds dependencies and downloads |
| 1,000 and 80,000 skill tests | Dropped | The catalog has 41 skills |
| Publish on every push to `main` | Rejected | A tested merge is not a decision to release |
| Language server, prompt compression, code execution | Deferred | No measured need, and each adds a dependency or a risk |

## 3. Status

[FEATURE_INVENTORY.md](FEATURE_INVENTORY.md) checks the maintainer's full feature list against the
code and splits what is missing into work areas. This section covers this plan's own items.

**Done** means built and covered by a test that runs in CI. **Partly** and
**Blocked** say what is missing.

### Foundation

| Item | Status | Where, or what is missing |
|---|---|---|
| S2-01 Packaging | Partly | Installer and package tests for 14 targets. 10 list all skills in the real tool on Linux. Open: Cursor, Antigravity, JoyCode, Zed, Windows and macOS |
| S2-02 Capabilities | Partly | `hosts` lists what is installed; MCP clients are read from their own `initialize` message. A per-version matrix needs the real tools |
| S2-03 Skill layers | Done | `layers.py`: session, project, user, installed. A project cannot replace a protected skill |
| S2-04 Activation | Blocked | A session-start text exists for the plugin and can be turned off. Whether skills fire more often needs live runs |

### Skills and routing

| Item | Status | Where, or what is missing |
|---|---|---|
| S3-01 Catalog audit | Done | `gen-skill-evidence.py` writes one record per skill; the content lint checks form and links |
| Rewriting descriptions as pure triggers | Blocked | Needs proof from live runs that it helps. The draft on the sprint 1 branch was not adopted |
| S3-02 Routing | Partly | Word model with abstention and floors in CI. Below the targets, see section 5 |
| S3-03 Skill sets | Done | `composition.py`, `plan --compose`. No bundled skill declares `requires` or `conflicts` yet |
| S3-04 Task assessment | Done | `assessment.py`, `plan --explain`. English word rules, checked on 12 labelled tasks only |

### Orchestration

| Item | Status | Where, or what is missing |
|---|---|---|
| S4-01 Strategy | Done | Advice in `plan --explain`. It never starts extra calls |
| S4-02 Workflows | Done | `workflow.py`: checked graph, limits, cancel, resume |
| S4-03 Delegation | Done | Three roles, at most four steps at once, no nesting, limits can only get stricter |
| S4-04 Review | Done | A reviewer step sees the task first, then judges quality, and may send work back up to three times |
| Steps that edit files or use worktrees | Rejected | The coding tool does this better and has its own permissions |

### Context

| Item | Status | Where, or what is missing |
|---|---|---|
| S5-01 Budget | Done | `context.py` never cuts required text and says what it left out. `overhead` reports the catalog's own cost |
| S5-02 Retrieval | Done | `repo-map` and [`code`](../code-search.md). A language server is deferred |
| S5-03 Cache and compression | Partly | Cached index and stored full outputs. Model-written summaries are deferred |
| S5-04 Tool exposure | Done | `core.mcp_tools` limits the offered tools, and `core.mcp_project_tools` adds three. Running generated code is rejected |

### Safety and durability

| Item | Status | Where, or what is missing |
|---|---|---|
| S6-01 Limits | Done | `scope.py`: models, skills, spend, rate, deadline. Folder and host limits advise the coding tool |
| S6-02 Hostile inputs | Done | Tests for injected text, secrets, links, paths, protected names and budget |
| S6-03 Durable state | Done | Claims with expiry, one key per call, an explicit `unknown` state |
| S6-04 Audit and supply chain | Done | Signed local log, SBOM, provenance on release, `pip-audit` and Dependabot |

### Memory and learning

| Item | Status | Where, or what is missing |
|---|---|---|
| S7-01 Notes | Done | `memory.py`: off by default, per project, with source and expiry |
| S7-02 Confidence | Done | Moves once per event. It is a rule of thumb, not a probability |
| S7-03 Retrieval | Done | Approved notes that share words with the prompt, within a token limit |
| S7-04 Promotion | Done | Only a person approves or shares a note |
| Notes written automatically | Rejected | It would store unreviewed text and call a model in the background |

### Evaluation

| Item | Status | Where, or what is missing |
|---|---|---|
| S8-01 Evaluation | Done | `eval`: paired runs, checks without a model, cost limits |
| S8-02 Candidates | Done | `compare`: held-out tasks, control run, never installs a candidate |
| S8-03 Do the skills help? | Blocked | Needs a run with a real model and its cost |

### Visibility and distribution

| Item | Status | Where, or what is missing |
|---|---|---|
| S9-01 Timeline | Done | `trace`: text, one HTML page, first difference between two runs |
| S9-02 Usability | Partly | Clear errors, `doctor`, dry runs. No observed first-time users |
| S9-03 Distribution | Blocked | The new npm, PyPI and MCP names must be registered by a maintainer first |

## 4. How outside ideas were used

Skill layers, repository maps, durable steps, scoped notes, roles, comparison
with held-out tasks and run timelines are common patterns. Each was written here
from its description in version 1.0. No outside code, prompt or test was copied.
Results published by other projects are not used as evidence for this one.

## 5. Routing, measured

Measured offline with `evals/routing/`. All these prompts were written by AI
assistants during development and read before tuning, so none is a blind test.
"Local model" is the optional `semantic` extra, off by default.

| Prompts | Before | Now | With local model | Target |
|---|---|---|---|---|
| Unrelated prompts that get no skill (44) | 27 | 34 | 41 | 40 |
| Everyday wording, right skill first (82) | 33 | 44 | 53 | 66 |
| Protected cases missed (13) | 9 | 4 | 2 | 0 |

The 123 skill prompts in `evals/activation/` are now the example requests the
router learns from, so they no longer measure it.

The next step is not another rule tuned on the same prompts. It is prompts from
real use, and a check whether the coding tool's own choice, which reads the
descriptions with a model, is better anyway.

## 6. Release gates

`python scripts/qualify.py` runs what can run without a real tool, a paid model
or a registry. A gate that fails blocks a release. A gate that was not run blocks
only the claims that depend on it.

| Gate | Evidence |
|---|---|
| G0 Identity | Built packages install; versions match |
| G1 Portability | Files for all targets, loading in 10 real tools on Linux. Open: the other 4, Windows and macOS |
| G2 MCP | Protocol and error tests |
| G3 Security | Hostile inputs refused, normal ones allowed |
| G4 Recovery | Crash, repeated resume, unknown result |
| G5 Routing | No regression. Open: the targets above |
| G6 Efficacy | Open: paired results with a real model |
| G7 Governance | Allowed work runs, other work does not |
| G8 Compatibility | Three operating systems in CI. Open: real tool versions |
| G9 Supply chain | SBOM and signed skill list. Open: provenance, after a release |
| G10 Efficiency | Fast start, no model call in skills-only mode |
| G11 Lifecycle | Install, update, rename, database upgrade |
| G12 User experience | Commands and errors. Open: real first-time users |
| G13 Release | Package contents. Open: a maintainer's decision |

## 7. What only a maintainer can do

1. Run the behaviour study with the model they use and share the result (G6).
2. Register the new package names and their trusted publishers, then switch.
3. Install into the real tools and check that the skills are listed (G1, G8).
4. Release.

## 8. Next

In this order, and only when the evidence supports it:

1. Use the behaviour study to remove or rewrite skills that do not help.
2. Collect prompts from real use, with consent, and set routing floors on them.
3. Declare `requires` and `conflicts` where the catalog needs them.
4. Switch the package names.

## Appendix A — Approved Sprint 1 v6.1 (verbatim)

The following is the previously approved plan, preserved unchanged. Its scope and out-of-scope restrictions apply to Sprint 1 only. Later sprints require their own review and entry gates.

# Youcisla-Swarm — Implementation Sprint 1 (v6.1)

You are working on `youcisla/Youcisla-Swarm` (formerly `youcisla/Agent-Foundry`). The external research phase is complete. Implement the first high-value, low-cost improvements inspired by Superpowers, reverse-skill, lot-map and fast-anything, establish the measurement infrastructure, and complete the repository-rename and release-automation migration.

## Environment pin

Record Python, Node, OS, the exact commit, dependency versions, configured model/harness identifiers, and `git remote get-url origin`. Read supported versions from repository configuration; do not invent an environment matrix. Tests requiring a provider key or network are `SKIPPED` with a reason.

## Working rules

Inspect before assuming. Preserve existing behavior and unrelated user changes. Reuse existing infrastructure. No new dependency without a one-line justification. Do not rewrite the orchestrator. The shipped plugin makes **zero Foundry inference calls** in Native mode. The measurement harness may call a model and must be opt-in. Run relevant tests after each task. Never fabricate a measurement: write `UNAVAILABLE` and why. No destructive git commands. Do not push to `main`.

## Evaluation lanes

**Offline lane (mandatory CI):** lint, deterministic routing, schema, identity, privacy, renderer and rollback checks. No network, no provider key.

**Live lane (opt-in, budgeted):** model activation, held-out task evaluation, statistical optimization. Explicit authorization required for paid runs. A live result not run is `BLOCKED` or `NOT RUN`, never `PASS`.

## AF-000 — Baseline (before any edit)

1. Record commit, version, working-tree status, Python/Node/OS, dependencies, model/harness IDs, current remote slug.
2. Discover the actual number of skills; derive fixture counts from that inventory. Never hardcode a catalog size.
3. Run every test under `tests/` that needs no provider key; record pass/fail per file; do not fix pre-existing failures in this sprint.
4. Inventory each skill: path, `name`, `description`, body length, metadata tokens, body tokens, declared triggers, dependencies.
5. Token method: harness tokenizer if exposed, else `tiktoken` `cl100k_base`, labelled `APPROXIMATE`. Report metadata at session start, body on activation, and total separately. Skill descriptions and MCP tool names are part of session-start context in Claude Code; measure that explicitly.
6. Measure MCP tool-schema token cost separately if an MCP server exists.
7. Inspect routing, indexing, activation and evaluation code; record current behavior per skill.
8. Commit a rerunnable script plus its output under the existing eval/benchmark directory.

**Acceptance:** a fresh clone reruns the script and reproduces the numbers, or the same `UNAVAILABLE` markers.

## AF-001 — Freeze fixtures, thresholds and router baseline (no production edits)

Commit:
- Activation fixtures per skill: at least 3 positive natural requests (no skill name), 2 negative, 1 borderline. Record author and actual independence; do not invent blindness.
- A versioned routing benchmark JSON with expected outcome IDs, validated for well-formedness, including a **protected/security-critical subset**.
- A fixed holdout split (default 20%) frozen before tuning; store where the tuning agent cannot read it; record hash and location; if isolation is impossible, label `DEVELOPMENT-VISIBLE`.
- `baseline_results.json`: run the **unmodified** router against the complete frozen development benchmark; record predictions, per-metric values, configuration, fixture hash and source commit SHA.

**Frozen thresholds (never lowered after tuning):**
- **Regression gate (blocking CI):** no regression versus `baseline_results.json`; zero tolerance on deterministic metrics; a declared tolerance on latency.
- **Qualification gate (release claim):** top-1 ≥ 0.80; top-3 ≥ 0.95; false-activation ≤ 0.05; missed-activation ≤ 0.10; correct-abstention ≥ 0.90.
- **Diagnostic:** routing latency, token cost of false activations, per-skill confusion.
- **Denominators:** per request; multi-label uses top-k over the acceptable set; ambiguous requests count as correct only on abstention or the declared multi-skill set; abstain-all fails both gates; the protected subset is scored separately with zero tolerance.

**Acceptance:** hashes recorded; AF-002/AF-003 cannot modify these files; the before-state is traceable to the original revision and the same benchmark version.

## AF-002 — Description Trap audit and correction

**Heuristic (flag, do not auto-fix):** problematic if the description contains (a) imperative workflow verbs in sequence, (b) numbered steps, (c) `then`-clauses describing procedure, (d) more than ~3 sentences of process. Trigger-only means conditions ("Use when X, Y, or Z") plus the capability name; front-load trigger keywords, because long descriptions may be truncated in the router; no procedure.

Before editing: run AF-001 activation fixtures against current descriptions; record whether the model loads the **body**, not just selects the skill.

Then: rewrite only problematic descriptions; preserve the capability name; keep procedure in the body. Add a lint encoding the rule with documented exceptions.

**Acceptance — paired statistical comparison:**
- Positive requests: let `d_pos = candidate body-load rate − baseline body-load rate`. Non-inferiority requires the **lower confidence bound** of `d_pos` to exceed `−δ_Q`, with predeclared `δ_Q = 0.05`. Absolute target: positive rate ≥ 0.80.
- Negative requests: let `d_neg = candidate false body-load rate − baseline false body-load rate`. Non-inferiority requires the **upper confidence bound** of `d_neg` to remain below `+δ_Q`. Absolute target: negative rate ≤ 0.10.
- Use a paired or cluster-aware method (paired bootstrap over requests, clustered by skill and harness, 95% CI); Wilson intervals may be reported for individual proportions only.
- **Borderline positives are a protected stratum:** require the lower bound of `d_borderline` to be ≥ `−δ_B` with `δ_B = 0.05`, and report any borderline case that loaded at baseline but did not load at candidate. Any such regression blocks qualification pending review.
- **Eligible observations:** `LOADED`, `NOT_LOADED`, `CACHED_AVAILABLE`. `UNOBSERVED` and `CACHED_UNVERIFIED` are missing. A cached body counts as loaded only when evidence establishes the relevant skill content was available to the model for that request; absence of a file-read event is not proof it was not loaded.
- **Coverage:** observed / total ≥ 0.90 for positive and negative sets, per harness. Below that, report `INCONCLUSIVE_INSUFFICIENT_COVERAGE` and do not qualify.
- **Missing data cannot improve the result — direction-dependent worst-case sensitivity.**

  Report the primary analysis and, separately, a conservative sensitivity analysis with missing observations imputed in the direction that is unfavorable to the candidate:

  - **Positive requests, including borderline positives:** unobserved **baseline** requests are assumed `LOADED`; unobserved **candidate** requests are assumed `NOT_LOADED`. This minimizes the estimated `candidate − baseline` activation difference.
  - **Negative requests:** unobserved **baseline** requests are assumed `NOT_LOADED`; unobserved **candidate** requests are assumed `LOADED`. This maximizes the estimated `candidate − baseline` false-activation difference.

  Apply the absolute qualification targets and the paired/cluster-aware non-inferiority confidence bounds to the conservative analysis. The minimum observable coverage requirement remains in force. Qualification requires the conservative analysis to satisfy both the absolute target and the non-inferiority bound; otherwise report `INCONCLUSIVE` (coverage) or `UNQUALIFIED` (target or margin) and do not qualify the behavioral claim. Missing instrumentation remains `UNOBSERVED`, never silently dropped.
- Report per harness; `HARNESS-SPECIFIC` allowed; `UNOBSERVED` for missing instrumentation. Offline completion is allowed; behavioral claims remain unqualified.

**Acceptance:** an underpowered evaluation cannot qualify; increased false activation cannot pass merely because positive activation improved; missing instrumentation cannot create an artificial pass; borderline regressions are detected and reported. Lint is not proof of activation.

### Acceptance tests added to AF-002

**T-NEG-1 (must fail qualification).** 100 negative requests; baseline 5 false activations; candidate 5 observed false activations with 10 missing observations. Conservative candidate rate must be reported as **15%**, the apparent 5% rate must appear only as the primary analysis, and the candidate must be reported `UNQUALIFIED` against the 10% absolute target.

**T-POS-1 (direction check).** 100 positive requests; baseline 80 loaded; candidate 80 observed loaded with 10 missing observations. Conservative candidate rate must be **80%** (missing counted as not loaded), not 90%, and the conservative `candidate − baseline` difference must be **0 pp**, not +10 pp.

**T-POS-2 (borderline protection).** Borderline-positive stratum with missing candidate observations must follow the positive rule and must not report an improvement.

**T-COVERAGE-1.** Coverage below 0.90 on either set in either harness must produce `INCONCLUSIVE_INSUFFICIENT_COVERAGE` regardless of the point estimates.

## AF-003 — Routing regression framework

Extend existing `test_route_eval.py` / `test_skill_index.py`; do not create a competing router.

Support positive triggers, required combinations, negative triggers, exclusions, ambiguous requests, multi-skill, no-skill, near-duplicates, deterministic tie-breaking, abstention, and a protected subset. Include deliberate-defect injection as a test of the gate itself.

Metrics: top-1, top-k, false activation, missed activation, correct abstention, routing latency, token cost of false activations. Wilson intervals; paired/cluster-aware methods where prompts repeat. Distinguish minimum coverage from statistical sample size; derive live sample size from desired precision and the authorized budget.

**Gate semantics:** CI compares against `baseline_results.json` and fails on regression. A missed **qualification** target is reported as `UNQUALIFIED` and does not fail CI. A router that abstains on everything fails. Baseline updates need a separate reviewed commit with a one-line reason.

**Acceptance:** inject a routing error → gate fails; revert → passes; 70%→85% against 95% reports `IMPROVED, UNQUALIFIED`; a protected-subset misroute fails.

## AF-004 — Upstream provenance

Commit `docs/provenance/upstream.yaml` per mechanism: `repo`, `url`, `commit`, `paths`, `license_spdx`, `license_file`, `reused_code`, `attribution_required`, `known_limitations`, `verified_by`, `verified_at`. Verify licenses against primary sources before any reuse. lot-map is MIT; fast-anything is MIT OR Apache-2.0; Superpowers MIT; ECC MIT; DeepSeek Harness MIT; reverse-skill MIT. No copied code without a compatible license and preserved notice.

## AF-005 — Final consolidated verification (after all tasks)

Two stages, both reading the actual diff: **spec compliance** (missing requirements and over-building) and **code quality** (lint, tests, no unjustified dependency, no semantic drift in skill bodies). The reviewer must be a separate context that did not implement the change; record findings and resolutions; if none exists, label `SELF-REVIEW` and leave the gate unqualified.

Run all tests; compare to baseline; check backward compatibility and token/latency regressions; fix only what this sprint introduced; report pre-existing failures separately.

**Acceptance:** every task, including pilots and the release workflow, has a review record; deferred tasks are listed with reason.

## AF-006 — Real-time work map (pilot, opt-in, entry conditions)

**Entry conditions:** AF-000–AF-004 complete; an existing trace/event source exists or a minimal local event file can be added without a new tracing subsystem; budget ≤ 1 working day and one renderer. Otherwise `DEFERRED` with the missing prerequisite.

Learn from lot-map, but do not duplicate `/context` or a context meter. Stations: router decision (skill, abstained), `SKILL_BODY_LOAD_NOT_OBSERVED` with an enumerated cause list (`native harness behavior`, `cached content`, `missing instrumentation`, `unavailable skill`, `permission denial`, `deliberate routing decision`, `possible description trap`), registry shadowing, memory recall, qualification gate state. Confidence values only if the router produces calibrated confidence; otherwise omit.

Implement: deterministic replay, run-vs-run diff pointing at the first diverging station, redaction before persistence, escaping of untrusted terminal/HTML content, bounded event storage and renderer resources, renderer-fault isolation, retention/deletion. Start with terminal renderer + replay; add a second renderer or adapter only if the prototype validates the mechanism and the budget allows. A sentinel-secret test is regression evidence, not proof of complete secret detection.

**Outcome:** `IMPLEMENTED / DEFERRED / BLOCKED / REJECTED`.

**Acceptance:** every declared event appears within a stated latency or is marked unavailable per harness; sentinel secret appears nowhere; a renderer exception does not change tool-call success versus a no-map baseline; replay is deterministic; CPU within budget; no cause asserted without evidence.

## AF-007 — Verification-gated optimization (pilot, opt-in, entry conditions)

**Entry conditions:** AF-000–AF-004 complete; a reusable task set and metric exist; live budget ≤ 2 hours and a stated call cap, authorized. Otherwise `DEFERRED`.

Learn from fast-anything's record-replay-holdout-A/A method, applied to skills, routing rules and prompt templates. Candidate in a private copy; redacted recorded tasks; fixed holdout fraction; replay against original; A/A control; **non-inferiority** with predeclared `δ_Q` (quality margin) and `δ_C` (minimum meaningful cost improvement); paired/cluster-aware CIs; nothing enabled until visible and held-out cases pass; never auto-promote.

`foundry check --runs N` emits `ACCEPT / INCONCLUSIVE / REJECT`. `ACCEPT` requires the lower CI bound of the quality difference above `−δ_Q` and the lower CI bound of the cost improvement above `δ_C`. A/A reporting improvement is a failed control. Exit 0 for `INCONCLUSIVE` is allowed, but promotion reads the verdict JSON.

**Outcome:** `IMPLEMENTED / DEFERRED / BLOCKED / REJECTED`.

**Acceptance:** A/A inconclusive or no-improvement; a deliberately worsened candidate rejected and disabled; a holdout failure rejected; every accepted candidate is a separate revertible commit with a verdict JSON; default lane offline.

## AF-008 — Repository identity migration (core)

Update `package.json` `repository.url`/`bugs.url`, `pyproject.toml` `[project.urls]`, README raw/install URLs, installers, `server.json`, docs, badges, workflows, and plugin manifests where a literal slug appears. npm provenance compares `repository.url` with the repository the workflow runs in; a mismatch fails E422.

Add `scripts/check-identity.py` (offline, deterministic) matching URL variants (`http(s)://`, `git+`, `.git`, raw host, case). Allowlist entries are **path + reason** only: migration docs, CHANGELOG history, provenance records, tests with intentional old slug, the scanner's own patterns. CI fails if an allowlisted file no longer contains the slug (stale allowlist). Historical allowlist entries must not cover live operational URLs; the scanner reports the line and URL host/path for each hit. Read the current slug from `git remote get-url origin`.

**Recorded decision:** product display name unchanged by default; repository slug only. Record in `docs/identity-migration.md`; state consequences for the MCP registry name `io.github.youcisla/agent-foundry` and skill bodies. Package names (`@youcisla/agent-foundry`, `agent-foundry-runtime`) stay unchanged.

**Acceptance:** identity check passes; install URLs resolve; `npm pack --dry-run` and `python -m build` succeed; a provenance dry run shows `repository.url` matching `youcisla/Youcisla-Swarm`.

## AF-009 — Trusted publisher rebind (human runbook, blocks publish)

Record the runbook and its evidence; do not attempt it from CI.

npm (human, 2FA, npm ≥ 11.15.0 for `npm trust`; publish needs ≥ 11.5.1):
`npm trust list @youcisla/agent-foundry` → `npm trust revoke … --id=<TRUST_ID>` → `npm trust github @youcisla/agent-foundry --repo youcisla/Youcisla-Swarm --file release.yml --allow-publish` → `npm trust list …` to verify.

PyPI (web UI): add trusted publisher for `agent-foundry-runtime` with owner `youcisla`, repository `Youcisla-Swarm`, workflow `release.yml`, environment `pypi`; then remove the old-repository publisher. PyPI matches the literal owner/repo and does not follow the rename.

MCP registry: confirm `mcp-publisher login github-oidc` resolves the `io.github.youcisla` namespace; update `server.json` in AF-008.

**Note:** a dry run does not verify OIDC. Only a controlled, authorized first publish does. Publish remains disabled until `npm trust list` shows the new repository and the PyPI page shows `Youcisla-Swarm`.

**Acceptance:** evidence file committed; no long-lived tokens; publish blocked while rebind incomplete.

## AF-010 — Automatic publish on every push to `main` (core; gated)

### Trigger and concurrency

`push: branches: [main]`, keep `workflow_dispatch`, keep `v*` tag support. Concurrency group `release-${{ github.repository }}`, `cancel-in-progress: false`.

**Policy — latest-wins coalescing:** GitHub’s default concurrency queue keeps one running and one pending run; a newer pending run replaces the older pending one. The newest pending run releases; superseded commits are recorded as `COALESCED` from the Actions run history and the release notes’ commit range. Strict per-commit release would require an external queue and is out of scope.

### Source-first reservation algorithm

```
release_identity = { source_sha, version, artifacts:
  {npm_tarball_sha512, wheel_sha256, sdist_sha256} }

resolve(source_sha):
  # 1. Look up existing reservations for this source SHA FIRST.
  reservations = all annotated tags v* whose tag message has
                 release-source-sha == source_sha
  if len(reservations) > 1: FAIL CONFLICTING_RESERVATIONS
  if len(reservations) == 1:
      return reservations[0].version, reservations[0].manifest

  # 2. No reservation: calculate a version only now.
  V0 = version declared by source_sha
       (package.json must equal pyproject.toml, else VERSION_SYNC_MISMATCH)
  P  = highest version present on npm or PyPI
  V  = V0 if V0 > P else P + patch
  while tag vV exists:
      if tag vV has release-source-sha != source_sha:
          V = next unpublished version after V
      else:
          return V, manifest_from_tag(vV)   # race loser reuses winner

  # 3. Build at version V on a release branch whose parent is source_sha.
  #    main is never pushed to.
  build npm tarball, wheel, sdist; compute SHA-256/SHA-512.
  manifest = {source_sha, version V, artifact hashes,
              workflow_run_id, workflow_ref, release_commit_sha}

  # 4. Atomic reservation: create annotated tag vV whose message contains
  #    release-source-sha, artifact hashes, manifest hash.
  push refs/tags/vV only. Server rejects if it already exists.
  if push rejected: goto resolve(source_sha)  # another run reserved
  return V, manifest
```

The tag is the immutable reservation. A retry reads the tag and reuses its version. It never recomputes and bumps.

### Artifact durability

Before any registry publication:

1. Create or reuse a **draft GitHub Release** for tag `vV`.
2. Upload the exact npm tarball, wheel and sdist as release assets.
3. Upload `release-manifest.json` containing source SHA, release commit SHA, workflow run ID, artifact hashes.
4. Verify downloaded assets against the manifest.

Release assets are retained with the release; Actions workflow artifacts expire by default. Do not rely on workflow artifacts for recovery. If assets are missing, rebuild at the same `V` from `source_sha`; if rebuilt hashes match the manifest, upload; otherwise `BLOCKED_ARTIFACT_RECOVERY` and require explicit recovery. Do not silently substitute a different hash.

### Publish is reconcile-only

- npm: `npm view <pkg>@<V> version` and `dist.integrity`. Present and matching → `SKIP_PRESENT`. Present and mismatching → `COLLISION`, fail. Absent → publish.
- PyPI: `https://pypi.org/pypi/<name>/<V>/json`; compare `urls[].digests.sha256`. Present and matching → `SKIP_PRESENT`; mismatching → `COLLISION`; absent → publish.
- Both present and verified → `NO_CHANGE`.
- One registry succeeds and the other fails → retry only the missing registry, same `V`.
- Publish the draft release only after both registries verify, or keep it draft while incomplete. A published immutable release cannot have assets changed, so all assets must be in place first.

### Activation gate

`vars.RELEASE_ENABLED` default `false`. While false the workflow builds, runs `npm publish --dry-run`, `twine check`, verifies digests, and stops. Enable only after AF-005, AF-009 evidence, independent review of workflow permissions, and explicit authorization. Emergency disable: set the variable false.

**Permissions:** `contents: write` only in the job that creates the tag/release; `id-token: write` only in publish jobs; `packages: write` only in the GitHub Packages job. npm job pins npm ≥ 11.5.1 (Node 24). No `NPM_TOKEN`, no PyPI API token.

**Tag and branch protection:** the release branch and tag are created by the workflow actor with `contents: write`. If a ruleset blocks the actor, the workflow fails safely; it must not force-push or bypass protection. Manual tag releases follow the same source-first lookup; a tag collision with a different SHA fails.

**Acceptance A–H:**
A. npm succeeds, PyPI fails; retry resumes the original version.
B. PyPI succeeds, npm fails; retry resumes the original version.
C. A newer release exists when an older incomplete release is retried; the original reservation is still recovered.
D. Original workflow artifacts expire; preserved release assets remain retrievable and verifiable.
E. Original artifacts are unavailable and a rebuild produces different hashes; publication stops safely.
F. Two conflicting reservations exist for one source SHA; publication stops safely.
G. Concurrent version reservation attempts cannot associate the same version with different source revisions.
H. Repeated execution of the same completed release is a no-op.

## Rollback

Each task is its own revertible commit. Record dependencies, hashes and safe revert order; provide exact `git revert` commands; verify restore. **Registry recovery is not Git rollback:** (1) source revert, (2) workflow revert, (3) trusted-publisher rebind, (4) partial release → rerun, same version, (5) defective release → npm `deprecate` + patch (unpublish only within ≈72h, low dependents; the version can never be reused), PyPI `yank` + patch (deletion is permanent; PEP 763 limits deletion to 72h). Never auto-unpublish or auto-delete.

## Budget

Pilot before any full run; estimate calls and tokens; configurable cap; explicit authorization for paid runs; early stop; reuse valid baseline evidence. If the budget cannot support qualification, report insufficient evidence — do not shrink samples to manufacture a favorable result.

## Out of scope

Persistent learning or instinct systems; automatic skill generation; background memory compression; vector databases; mandatory MCP infrastructure; distributed orchestration; architectural rewrites; automatic prompt optimization beyond AF-007; large benchmark campaigns; renaming npm or PyPI package names; marketplace publication.

## Completion

Implement, test, review, document. Report exact changes, measured before/after numbers with intervals, tests executed, `UNAVAILABLE`/`BLOCKED` items, pre-existing failures, rollback commands, AF-009 evidence, and the recommended next sprint. Never invent a benchmark result or claim a qualified improvement without live evidence.
