# Youcisla-Swarm — Complete transformation master plan

**Version:** 1.0, consolidated engineering proposal. **Approval:** Sprint 1 v6.1 alone received both reviewers' 100/100 planning scores. Sprints 2–10 below are newly consolidated proposals, not independently approved or implemented. Do not represent the master plan as jointly certified.

## 1. Mission and product boundaries

Transform `youcisla/Youcisla-Swarm` (formerly Agent-Foundry) into a portable, adaptive agent-harness optimization layer that improves task success per unit of time, tokens and cost. Learn from real upstream implementations, not popularity or feature counts. Preserve existing working capabilities and package identities (`@youcisla/agent-foundry`, `agent-foundry-runtime`); preserve MCP identity unless a separately approved migration requires otherwise. Repository rename does not imply product or package rename.

Native mode: host loads portable skills without requiring Foundry Python, daemon, MCP or additional Foundry inference. Host metadata still consumes context. Enhanced mode: opt-in deterministic routing, registry, context and host integrations; model-assisted features separately budgeted. Managed mode: opt-in execution, delegation, durable records, policy and recovery within Foundry's actual authority. Never claim control over native host actions that bypass its enforcement boundary. Prefer native capabilities and graceful degradation; no mandatory new service, vector store, distributed bus, Rust rewrite or model router without measured justification.

```mermaid
flowchart TD
  U[User request] --> H[Host capability and trust detection]
  H --> R[Intent, risk, complexity and routing]
  R -->|Simple| N[Native execution]
  R -->|Needs assistance| E[Enhanced context and skills]
  R -->|Explicit opt-in| M[Managed workflow]
  E --> V[Evidence-based verification]
  M --> V
  N --> V
  V --> O[Result]
  V --> L[Optional validated learning]
  L --> P[Offline candidate optimization]
  P -->|Qualified and approved| R
```

These are logical responsibilities, not independent microservices.

## 2. Evidence and upstream adoption contract

The local checkout, its actual revision, executable behavior and released artifacts are authoritative. The supplied research is a hypothesis register, not certification. Disambiguate Arghya Mukherjee's namesake Agent Foundry and AgentGovBench; never attribute their scores or architecture to this project. The previously supplied archive contains modules such as `catalog.py`, `indexer.py`, `planner.py`, `executor.py`, `loop.py`, `invocation.py`, `policy.py`, `replay.py`, `eval.py`, `calibration.py`, `attest.py`, `perf_cache.py`, `spill.py` and tests for project scope, concurrency, retention, routing, policy sinks and package contracts. These are inspection anchors under `agent_foundry/` and `tests/`, not assertions of correct behavior or current paths. Reconfirm in the current checkout.

| Upstream candidate | Mechanism to inspect and adapt | Target sprint |
|---|---|---|
| github.com/obra/superpowers | Trigger-only descriptions, bootstrap, harness mappings, spec then quality review | 1, 2, 4 |
| github.com/affaan-m/ECC | Atomic scoped instincts, confidence and promotion; verify reported missing confidence updates and hook gaps | 7 |
| github.com/deepseek-ai/deepseek-harness | Layered registry, lazy loading, plugin composition | 2 |
| github.com/zhaoxuya520/reverse-skill | Structured positive/negative rules and versioned regression fixtures | 1, 3 |
| github.com/yjh051108/dsh-routing-suite | Task grading and reasoning protocols, if available | 3, 4 |
| github.com/badlogic/pi-mono | Thin loop and explicit extension boundaries | 2, 4 |
| github.com/thedotmack/claude-mem | Separate capture, summarize, retrieve; progressive disclosure | 5, 7 |
| github.com/oraios/serena | Symbol-level retrieval, accuracy and fallback | 5 |
| github.com/stanfordnlp/dspy | Non-mutating metric-driven optimization | 8 |
| lot-map; fast-anything | Resolve exact upstream URLs and commits; event map, replay, A/A controls | 1, 8, 9 |
| github.com/openai/codex; github.com/anomalyco/opencode; github.com/google-gemini/gemini-cli; github.com/cline/cline; github.com/block/goose | Native loaders, permissions, context and extension interfaces | 2, 4, 5, 6 |
| github.com/Aider-AI/aider; github.com/yamadashy/repomix; github.com/upstash/context7; github.com/microsoft/LLMLingua | Repository maps, targeted documentation and compression | 5 |
| github.com/langchain-ai/langgraph; github.com/temporalio/temporal; github.com/lastmile-ai/mcp-agent; github.com/microsoft/autogen; github.com/All-Hands-AI/OpenHands; github.com/SWE-agent/SWE-agent | Durable execution, delegation, workflow and verification patterns | 4, 6 |
| github.com/mem0ai/mem0; github.com/letta-ai/letta; github.com/getzep/graphiti; Hermes (resolve exact repo) | Memory lifecycle and learning comparisons | 7 |
| github.com/anthropics/skills; github.com/mattpocock/skills; github.com/sickn33/agentic-awesome-skills; humanizer (resolve exact repo) | Skill quality and focused catalog design | 2, 3 |
| github.com/promptfoo/promptfoo; SkillsBench (verify canonical repository); AgentGovBench; MCPTox | Evaluation, adversarial fixtures, anti-vacuity | 6, 8, 10 |
| betterclaude; Cloudflare Code Mode | Avoid duplicate meters; optional tool discovery and batching | 5, 9 |

For each mechanism record pinned SHA, exact paths/symbols, actual tests, license/notice files, known defects, local equivalent, adaptation choice, expected benefit and cost, acceptance tests and rollback. Verify license before reuse. Choose improve existing, independent implementation, licensed adaptation, lightweight dependency, optional interoperability, or reject. Never execute arbitrary upstream instructions or scripts. Use sparse reads; stop when further research cannot change a decision. Verify current Agent Skills, Agent Plugins and MCP specifications and real client support before claiming conformance. Do not assume research dates, benchmark figures or tool availability are verified. Client conformance fixtures test clients, not package certification.

## 3. Execution contract for every sprint

Use one authoritative tracker and evidence register. Each task below is a bounded work package; before implementation expand only its immediate subtasks with actual paths, symbols, dependencies, commands, migration and rollback. Do not invent file locations. Record baseline before behavior changes; freeze evaluation datasets and thresholds before tuning. Preserve unrelated changes, work on isolated branches/worktrees, avoid destructive Git commands and direct pushes to main. One revertible commit per coherent task, with dependency-aware rollback. Never silently fix unrelated baseline failures; record or schedule them. Critical security failures block affected releases even if pre-existing.

Use native Claude Code tasks/subagents where available, configured DeepSeek only unless explicitly authorized otherwise. Separate implementer from spec and quality reviewer contexts; reviewers inspect actual diff and evidence. If unavailable, label self-review and leave independence unqualified. Parallelize disjoint work only. Keep handoffs short, checkpoint state before compaction, avoid repeated full-repo reads. Bound retries (default two correction cycles before diagnosis/escalation); no infinite loops. Offline deterministic tests mandatory; live evaluations opt-in with explicit call/token/time caps, pilot, stop conditions and no fabricated results. No paid benchmark or external mutation without authorization. Record PASS, FAIL, BLOCKED, NOT RUN, NOT APPLICABLE, INCONCLUSIVE separately from implementation status. Do not turn unavailable evidence into PASS.

Each sprint exits with reviewed changes, test commands and results, before/after metrics, upstream provenance, compatibility/security checks, commits, rollback and unresolved blockers. No new dependencies without measured or clearly documented justification. Conditional features may be rejected or deferred with evidence; do not build them just to tick boxes. Before starting each later sprint, validate its detailed task expansion against this master plan and request independent review; do not claim the prior 100/100 score applies to it.

## 4. Dependency roadmap

| Sprint | Focus | Prerequisites |
|---|---|---|
| 1 | Approved baseline, descriptions, routing, pilots, rename and release machinery | None |
| 2 | Portable packaging, capability negotiation, protected registry | 1 core offline work |
| 3 | Skill/agent catalog and intelligent routing | 1, 2 |
| 4 | Adaptive workflows, delegation, independent verification | 2, 3; policy boundary from 6 before risky managed execution |
| 5 | Context, retrieval and resource efficiency | 2, 3; can overlap 4 on disjoint interfaces |
| 6 | Governance, security and durable managed execution | 2; start security work early; integrate 4 |
| 7 | Persistent memory and genuine learning | 5, 6 |
| 8 | Offline optimization and evaluation platform | 3–7 as relevant |
| 9 | Work map, UX, installation and adoption | 2, 5, 6; optional pilot from 1 |
| 10 | Integrated qualification, migration and controlled release | All applicable prior gates |

Sprint 1 release automation remains disabled until its own required review and authorization. A Sprint 1 release, if authorized, must not claim completion of later sprints. Human registry work need not block unrelated offline engineering.

## 5. Sprint 2 — Portable foundation and protected capability registry

**S2-01 Packaging:** inspect existing manifests, installer, catalog and packaging tests. Validate normative schemas and actual client loaders; produce a canonical portable skills package plus generated client-specific adapters where necessary. Test missing components, invalid skill, malformed MCP entry, failed server startup, path containment and native skill loading without Python/daemon/MCP. Preserve existing installer entry points and verify documented legacy alias deadline before changing it. Compare built npm/PyPI artifacts with source manifests. No runtime requirement for Native.

**S2-02 Capability negotiation:** define versioned host capability descriptor for discovery, tools, hooks, agents, model/effort controls, context, approvals and recovery. Detect capabilities through supported interfaces, not guessed host names. Unknown means unsupported until verified. Test mocked and real host loaders separately, absent tools, changed versions, graceful fallback and no provider call on inactive paths. Publish a per-version support matrix (native/adapter/partial/unsupported).

**S2-03 Registry:** inspect `catalog.py`, `indexer.py`, project-scope tests. Implement or extend layered global/user/project/session registry with stable qualified IDs, deterministic precedence and conflict diagnostics. Separate name resolution from trust: protected policy namespace cannot be shadowed by untrusted project content. Lazy-load bodies; invalidate cache on content/version change. Test duplicate names, case/path variants, symlinks, malicious overrides, stale indexes and concurrent reads. Preserve public lookup contracts or provide migration adapter.

**S2-04 Activation:** optional compact bootstrap and per-harness action mappings inspired by Superpowers; avoid duplicate hooks and forced session-start injection. Test natural prompts, actual body availability, metadata overhead, missing native activation and coexistence with other plugins. Use Sprint 1 statistical and missing-data rules. Roll back via adapter/config switch and prior manifest version.

## 6. Sprint 3 — Skills, agents and intelligent routing

**S3-01 Catalog audit:** inventory every skill, agent, hook, workflow, references and scripts. Record purpose, trigger, token footprint, dependencies, overlap, trust, maturity, compatibility and evidence. Retain/improve/merge/split/deprecate with migration notes; preserve user-facing IDs unless approved. Core/verified/experimental/deprecated tiers; promotion requires evidence, not popularity. Lint frontmatter, broken references, executable resources and conflicting instructions. Test focused skills versus broad bundles.

**S3-02 Routing:** extend Sprint 1 benchmark and existing router; compare lexical/N-gram/rule retrieval, negative triggers, metadata recall and optional body-aware reranking. Use deterministic first pass; abstain or ask for clarification when ambiguous. Measure precision, recall, top-1/top-3, false/missed activation, multi-label coverage, abstention, latency and false-load tokens. Test actual catalog and synthetic near-duplicates at 1,000 only if informative; 80K deferred absent need. No always-on LLM router. Freeze splits and protected cases; use Sprint 1 regression and qualification separation.

**S3-03 Composition:** declare prerequisites, exclusions, ordering, effects and context costs for skills; select a minimal compatible set under budget. Detect contradictory instructions, cyclic dependencies and duplicate capabilities. Test deterministic ordering, budget exhaustion, unknown skill, protected policy precedence and single-skill fallback.

**S3-04 Task assessment:** classify intent, complexity, uncertainty and risk using cheap signals first; model-assisted escalation only opt-in and budgeted. Calibrate on independently labeled tasks; distinguish confidence from arbitrary scores. Test simple bypass, risky short requests, ambiguous multi-step requests and unsupported reasoning controls. Record policy decisions without raw prompts. Roll back to existing routing path by feature flag.

## 7. Sprint 4 — Adaptive orchestration and agents

**S4-01 Strategy selection:** inspect planner, executor, loop, model catalog and retry policies. Define direct, skill-assisted, plan/execute, parallel independent work, review and managed strategies. Select simplest suitable strategy by task/risk/budget; native host planning and delegation preferred. Test no additional calls for simple tasks, bounded escalation, unsupported host fallback and cancellation.

**S4-02 Workflow contract:** versioned DAG/task state with dependencies, acceptance criteria, ownership, deadlines, budgets, cancellation, retry and terminal states. Validate cycles, missing prerequisites, shared-file conflicts, stale work and partial results. Reuse existing loop/session structures rather than rewrite. Use native worktrees for independent coding where supported; merge only reviewed changes. Persist compact checkpoints, not entire repeated contexts.

**S4-03 Delegation:** advisor/engineer/reviewer roles, model capability and cost policy, bounded fan-out/depth, no recursive uncontrolled agents. Only dispatch independent tasks with explicit input/output contracts. Propagate authority and budgets through actual enforcement interfaces; if unavailable, mark advisory and deny risky delegation. Test cancellation, duplicate completion, child budget exhaustion and unauthorized escalation.

**S4-04 Verification:** spec compliance first (missing requirements and overbuilding), quality review second, independent context for risky/complex changes. Deterministic tests and external verifiers before model judges. Bound fix/review loops; record unresolved defects. Test reviewer disagreement, failed verifier, fabricated success and trivial-task bypass. Measure task success and cost against host-only and existing Foundry.

## 8. Sprint 5 — Context and resource efficiency

**S5-01 Context budget:** measure host metadata, body, MCP schemas, system/project instructions, memory, tool output and additional calls separately. Use actual tokenizer where available, labeled approximation otherwise. Introduce explicit per-task context budget, lazy disclosure, deduplication, bounded output and recoverable references. Preserve critical instructions and provenance; do not silently truncate policy or required evidence. Test large files, Unicode, repeated content and budget exhaustion.

**S5-02 Retrieval:** prefer host symbol/search tools; evaluate Aider-style repo maps and Serena-style optional LSP adapter only if native capability insufficient. Validate references, language coverage, stale index and fallback to text search. Measure tokens and task success on navigation/edit tasks. No mandatory LSP service or vector database.

**S5-03 Cache and compression:** inspect `perf_cache.py`, `spill.py`, timing and import tests. Cache by content hash, configuration, model and trust scope; invalidate on changes; prevent cross-project leakage. Compare on-demand summarization, deterministic truncation with retrieval pointers, and optional compression. Measure cold/warm startup, memory, CPU, p50/p95 latency, token and cost per successful task; A/A noise controls. Preserve original evidence under retention policy, not raw secrets. Do not assume prefix caching behavior is identical across hosts.

**S5-04 Tool exposure:** optional MCP, progressive tool discovery where supported, bounded results and batching/code-mode experiments only in sandboxed opt-in mode. Compare schema overhead and call savings against native CLI/tool usage. No arbitrary generated code execution outside enforced boundary. Test unavailable server, tool schema change and fallback. Roll back each optimization independently.

## 9. Sprint 6 — Governance, security and durable execution

**S6-01 Threat model and enforcement:** inspect invocation, policy, local auth, attestation, policy sinks and budget accounting. Define execution scope with identity, project, permissions/effects, deadline, budget, approval and delegation attenuation. Enforce at actual execution boundary; advisory host instructions labeled advisory. Deny unauthorized mutation/network, protect secrets, classify untrusted tool/skill/memory data. Use least privilege, sandbox where supported, fail safely when policy unavailable. Test legitimate allowed actions and denied actions; deny-all and audit-only baselines prevent vacuous success.

**S6-02 Adversarial fixtures:** test tool poisoning, prompt injection, memory poisoning, cross-tool interference, malicious hooks, path traversal, symlinks, secret exfiltration, approval forgery, budget exhaustion and dependency compromise in isolated fixtures with synthetic secrets. Static scanners supplement dynamic tests, never certify safety. Record exact policy decision and redacted audit evidence. No attack against real third-party systems.

**S6-03 Durable state:** inspect existing SQLite/session concurrency, migrations, replay and retry code. Use transactional claims, revision checks, durable execution records, idempotency keys and explicit unknown-outcome states. Test crash before plan, during call, after external effect before commit, concurrent resume, expired claim, stale replay, corruption and provider interruption. Reconcile non-idempotent effects before retry; never promise exactly-once without external support. Prefer existing DB and coordinator; MCP Tasks only if verified supported and beneficial.

**S6-04 Audit and supply chain:** one auditable decision per governed call where durable storage is available; if audit cannot be written, fail closed for protected actions and report the limitation. Redact before persistence, bound retention, protect logs from unauthorized modification. Distinguish local HMAC integrity from publisher authentication. Generate SBOM, dependency/secret scans, signed provenance and verify released artifacts. Test tampered artifacts, key rotation, revoked trust and offline fallback. Migration: backup/test schema upgrades and restore in disposable environment; no destructive migration without approval.

## 10. Sprint 7 — Persistent intelligence and learning

**S7-01 Memory model:** reuse existing persistence where appropriate. Separate event capture, redaction, typed summaries, retrieval and promotion. Store atomic fact/behavior, evidence reference, project scope, source, confidence, validation, freshness, expiry and revision. Default opt-in; no raw transcript or secret persistence. Provide inspect/export/delete controls and retention. Test cross-project isolation, deletion, stale facts, poisoned inputs and concurrent updates.

**S7-02 Genuine confidence evolution:** investigate ECC's reported read-only confidence defect. Define bounded update rule from verified success/failure, explicit user correction and evidence reliability; record before/after and reason. Do not equate frequency with correctness. Test positive evidence raises score, contradictory evidence lowers it, duplicate events do not inflate it, correction invalidates stale behavior, and untrusted data cannot promote policy. Calibrate confidence on held-out outcomes or label heuristic. Confidence alone never authorizes action.

**S7-03 Retrieval and summaries:** retrieve only relevant scoped knowledge under token budget; typed summary with file/symbol evidence and freshness checks. Compare on-demand vs background processing, default no background inference. Test regeneration from permitted evidence, missing sources, redaction and no-memory fallback. Measure retrieval precision, task success, token savings and capture cost.

**S7-04 Promotion:** candidate learned behaviors stay separate from trusted instructions. Require provenance, validation, conflict/security checks, independent evaluation and explicit approval for global promotion or executable skill changes. Cross-project recurrence is evidence, not authorization. Version, audit and roll back promotions. No uncontrolled self-modification.

## 11. Sprint 8 — Evaluation-driven optimization

**S8-01 Evaluation platform:** extend existing eval/calibration/verifier modules. Separate routing, activation, task efficacy, governance, security, recovery and resource evaluations. Paired host-only/current/new comparisons with identical model/harness/task settings; deterministic verifiers, held-out tasks, negative controls and appropriate sample sizes. Record model IDs, configs, seeds where supported, raw redacted evidence and uncertainty. Use independent dataset custody; development-visible is not held-out.

**S8-02 Candidate optimization:** expand AF-007 only if pilot evidence supports it. DSPy/fast-anything-inspired offline candidates for descriptions, skills, rules and workflow templates; no mandatory DSPy dependency. Separate train/validation/final test; immutable active artifact, one bounded change at a time, A/A noise control. Predeclare quality non-inferiority margin and minimum meaningful cost/latency gain. Paired/cluster-aware confidence bounds; deterministic critical tests must pass. ACCEPT only with evidence for quality preservation and benefit; otherwise REJECT/INCONCLUSIVE. No automatic promotion; explicit approval and rollback. Test worsened candidate, holdout failure, A/A false win and budget exhaustion.

**S8-03 Skill efficacy and calibration:** compare curated skills with no-skill baseline, report negative deltas, per-domain/harness outcomes and cost per success. Do not import SkillsBench aggregate results as Foundry results. Evaluate judge agreement against deterministic or human labels. Keep qualification gates distinct from diagnostics. Publish reproducible commands and evidence, not self-assessed 95/100 scores.

## 12. Sprint 9 — Observability, UX and distribution

**S9-01 Work map:** extend AF-006 only if justified. Local event-driven terminal view and optional HTML view; router decisions, skills, tools, agents, context, memory, verification, errors and concurrency. Display unavailable signals honestly; selected-but-body-not-observed is not proof of Description Trap. Calibrated confidence only. Deterministic replay and first divergence; bounded queues, redraw, CPU, storage and retention. Allowlisted fields, redact before persistence, escape terminal/HTML, no network/model calls by default, renderer faults/backpressure cannot block execution. Test sentinel secrets, control characters, renderer kill, replay and multiple supported adapters. Do not duplicate host context meters.

**S9-02 User experience:** audit CLI help, setup, status, errors, diagnostics, mode selection, configuration and documentation. Clear defaults, actionable errors, dry-run, explain routing and permissions, accessible terminal output. Test fresh install, first task, upgrade, uninstall, offline mode, rollback and preserved user settings on supported OS. Measure setup time and success; no invented adoption figures.

**S9-03 Distribution:** validate actual npm/PyPI artifacts, native plugin manifests, optional marketplace/index submissions and compatibility docs. Registry or marketplace publication requires explicit authorization. Preserve package IDs and notices. Use verified discovery channels; popularity is not technical evidence. Document migration and deprecation windows, release notes and troubleshooting. Avoid mandatory telemetry; opt-in aggregate metrics only with consent and privacy review.

## 13. Sprint 10 — Integrated qualification and controlled release

Run the following gate matrix against the exact release candidate, not merely the working tree. Each gate records command, configuration, artifact hashes, evidence, status, reviewer and remediation. A failed mandatory gate blocks release; missing live evidence blocks corresponding behavioral claims, not necessarily offline implementation completion. Define release profile and mandatory gates before execution; do not silently relax them.

| Gate | Required evidence |
|---|---|
| G0 Identity | Clean install from built npm/PyPI artifacts; version, entry points and hashes match |
| G1 Portability | Verified schemas and real client load/failure isolation; Native without runtime |
| G2 MCP | Negotiated supported protocol, JSON-RPC/error traces, optional server failure isolation |
| G3 Security | No unresolved critical findings in release scope; adversarial allowed/denied fixtures |
| G4 Recovery | Fault injection, durable records, duplicate resume and unknown-effect reconciliation |
| G5 Routing | Frozen regression gate, protected subset, absolute qualification reported separately |
| G6 Efficacy | Paired task outcomes with uncertainty; negative results and resource costs |
| G7 Governance | Legitimate actions succeed, unauthorized actions denied, deny-all/audit-only comparisons |
| G8 Compatibility | Real supported harness/version and OS matrix; partial support explicitly labeled |
| G9 Supply chain | SBOM, dependency scan, provenance verification, artifact integrity |
| G10 Efficiency | Zero extra Foundry inference in Native; measured metadata/schema overhead; no unapproved regressions |
| G11 Lifecycle | Idempotent install/update/uninstall, migration/rollback, preserved settings |
| G12 UX | First-task success, actionable diagnostics, documented limitations |
| G13 Release | Sprint 1 source-first reservation, durable artifacts, reconciliation, OIDC and explicit enablement |

Qualification targets: retain Sprint 1 routing and activation targets; predeclare meaningful resource and task-quality targets for later features from baseline/pilot before tuning. For deterministic critical security and recovery scenarios require all applicable cases pass; for stochastic outcomes use appropriate paired confidence bounds and report insufficient evidence. No universal claims from limited samples. Compare host-only, original Foundry and candidate on identical conditions; report cost per successful task, not just tokens per call. Independent reproduction instructions must work from signed artifacts where available.

Release workflow: preserve Sprint 1 v6.1 constraints; latest-wins coalescing is proposed default, not strict every-push publication. Verify current official registry and GitHub requirements, tag protection, artifact retention, version allocation, exact artifact provenance and partial release recovery. Test mocked registry scenarios before controlled real publish. Do not enable production publishing, alter trusted publishers, publish packages or bypass branch protection without human authorization. Emergency disable and registry-specific corrective release/yank/deprecation runbook required. Never automatically delete public packages.

## 14. Deliverables and completion

Maintain `docs/plans/MASTER_IMPLEMENTATION_PLAN.md` (this document), the approved Sprint 1 appendix, a compact implementation tracker, evidence register, adoption/provenance register, qualification matrix, architecture decisions, compatibility matrix and release/recovery runbook. Reuse existing paths and conventions; avoid duplicate documents. Every accepted upstream adaptation maps to a task and test; every rejection records why. Report actual results, unresolved blockers, optional deferrals, commits, safe rollback order and human actions. The project is complete only to the extent its declared scope and gates are satisfied; do not equate plan scores with software certification.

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
