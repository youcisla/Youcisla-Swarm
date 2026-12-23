# Feature inventory, checked against the code

The maintainer's full list of intended features, compared with the code and tests at commit
`c44679d` (2026-12-23, version 0.8.0). The [master plan](MASTER_IMPLEMENTATION_PLAN.md) keeps the
rules and the release gates. This file says what is built and what is next.

The seven work areas at the end were built after that check, and the rows below include them. No
model call was made for either, so nothing here says that a feature makes an agent better.

## How to read it

| Status | Meaning |
|---|---|
| Done | Built, with a test or a gate in CI |
| Partly | Something is built. The last column says what is not |
| Missing | Not built |
| Outside | Needs a real tool, a paid run, a registry or a person |
| Rejected | Left out on purpose. The reason is given |

Items with the same evidence share a row and are separated by semicolons. The last column names the
[work area](#work-areas) it belongs to. Module names are in `youcisla_swarm/`
unless a path is given.

## Where the list contradicts itself or the code

| Topic | The two sides | Recommended |
|---|---|---|
| Package names | Keep the old names, or use the new ones | **New names.** 0.8.0 already uses them, and [the old ones still work](../identity-migration.md) |
| Release on every push to `main` | Sprint item AF-010 and section 19 want it. The master plan rejected it | **Build it, off by default.** A repository variable turns it on, which only the maintainer does |
| Learning from finished work | Sections 9 and 10 want it. The master plan rejected notes written automatically | **On request only.** A command proposes notes from recorded results. A person approves each one. Nothing runs in the background |
| Background summaries | "Optional" in section 9, rejected in section I | **Rejected.** On-request summaries cover the need |
| Creating skills automatically | "Optional" in section 3, rejected in section I | **Drafts only.** A command may write a draft to a separate folder. It never installs one |
| Marketplace listing | "Optional" in section 18, rejected in section I | **Prepare the files, do not publish** |
| Language server | Wanted in sections 8 and C, deferred in the master plan | **Text and syntax search first.** A language server only if the measured accuracy is too low |
| Code mode and tool batching | "Optional" in section 8, rejected in the master plan | **Rejected.** Running generated code adds a risk that nothing here needs |
| Credits for outside projects | AF-004 wants a register of them. The repository rules forbid their names in published content | **No register while nothing is copied.** [LICENSES.md](../../LICENSES.md) already requires an entry before any reuse |
| Vector database, message bus, required services | Asked for nowhere, rejected in section I | **Rejected** |
| Worktrees and agents that edit files | Section 6 wants them. The master plan leaves them to the coding tool | **Rejected in the runtime.** A workflow step only sends text, so it has no files to isolate |

## First sprint

| Item | Status | Evidence, or what is missing |
|---|---|---|
| AF-000 Baseline | Done | `scripts/baseline.py` records versions, tests, tokens, routing and speed together |
| AF-001 Frozen test sets | Partly | `evals/routing/` has a holdout split, a baseline and a protected set. `evals/activation/` is now what the router learns from, so it no longer measures it |
| AF-002 Descriptions that only say when | Partly | The content lint refuses steps in a description. Proof that a rewrite helps is Outside |
| AF-003 Routing regression | Done | `scripts/swarm-route-eval.py` with a tested gate, decoy skills, and tokens lost to wrong skills |
| AF-004 Provenance register | Rejected | See the contradictions above |
| AF-005 Separate final review | Outside | A working method, not a feature |
| AF-006 Live work map | Done | `/work-map`, `trace`, and `youcisla-swarm-map` for other tools. Nobody has seen it in a real session yet |
| AF-007 Tested optimization | Partly | `optimize`, `compare`, `measure report`. `compare` does not test workflow candidates |
| AF-008 New repository identity | Done | `scripts/check-identity.py`, `tests/test_identity_migration.py` |
| AF-009 Trusted publishers | Outside | npm published 0.8.0. PyPI waits for the maintainer |
| AF-010 Release on every push | Partly | `release-on-push.yml` is built and off. The changed release files have not run on GitHub yet |

## 1. Portability

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Standard skill packaging; standard plugin manifests; optional hooks; optional MCP server; optional Python runtime; optional daemon; working without the optional parts; names that do not collide; compatibility with old installs; Windows, macOS and Linux; offline use; skills-only, assisted and managed modes | Installer tests, `tests/test_rename.py`, CI on three systems, `layers.py` |
| Partly | One architecture for every tool; adapters per tool; tool detection; starting skill list; native discovery and activation; isolation of failures; working beside other plugins | Files are tested for 14 tools and loading was seen in 10 |
| Done | Capability negotiation; host version; detection of conflicts with other plugins | `capabilities.py`, `hosts --versions`, `setup_report.py`, `tests/test_setup.py` |
| Rejected | Tool-name mapping per host | The content lint keeps tool names out of the skills, so there is nothing to map |

## 2. Routing

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Intent; complexity; uncertainty; risk; deterministic routing; word patterns; keywords; lexical search; metadata; optional meaning-based routing; body terms; optional model reranking; triggers; near-duplicates; fixed order on ties; abstention; no-skill requests; fallback; several skills; regression benchmark; regression detection; versioned configuration | `planner.py`, `lexical.py`, `composition.py`, `assessment.py`, `tests/test_routing_paraphrases.py` |
| Partly | Protected routing rules; missed and unneeded skills measured | Counted in tests. Four protected prompts are still wrong and listed there |
| Done | Clarifying questions; explained decisions; exclusions per skill; negative triggers; required trigger words; tokens lost to wrong skills; routing by the file a task is about; model choice by task | `plan --explain`, `plan --file`, `skill_facts.py`, `adaptive.py`, `tests/test_skill_catalog.py`, `tests/test_adaptive.py` |
| Partly | Other languages | Common French, Spanish and German words, off by default. 23 of 39 test requests get the right skill first |
| Missing | Routing by the coding tool in use; calibrated confidence | No skill depends on one tool. Calibration needs recorded results |

## 3. Skills

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Audit; description lint; front matter checks; loading on demand; progressive disclosure; extra files on demand; dependencies; exclusions between skills; load order; broken links; script checks; compatibility and conflicts; duplicate ids; version field; hashes and origin | `scripts/swarm-lint.py`, `gen-skill-evidence.py`, `composition.py`, `attest.py` |
| Done | Effects per skill; prerequisites; maturity levels; replacement of a deprecated skill; similar-skill report; merge and split advice; rollback of a skill; drafts from approved notes | `skill_commands.py`, `skill_facts.py`, `similarity.py`, `skill_versions.py`, `memory draft-skill`. Effects are information and give no permission |
| Partly | Token cost per skill; quality evidence; promotion on evidence; life cycle; provenance | Costs are estimates. No skill is `verified`, because no scored run exists |
| Partly | Natural activation | `skills usage` counts it in real sessions. No numbers from users yet |
| Outside | Proof that the text reaches the model; proof that a skill helps | Needs live runs. The study is ready and waits for the maintainer |

## 4. Capability registry

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Layers; installed, user, project and session scopes; fixed order; duplicates; shadowing messages; protected names; rules a project cannot replace; origin of a skill; loading on demand; cache; cache refresh; stale index detection; refusal of hostile replacements; path and link checks; choosing a skill gives it no permission | `layers.py`, `indexer.py`, `tests/test_assist.py`, `tests/test_skill_index.py` |
| Partly | Qualified ids; compatibility contracts | Ids are plain |
| Done | Use by several processes | Two processes can write the index at once, `tests/test_skill_catalog.py` |

## 5. Adaptive decisions

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Strategy advice; risk in the advice; small sets of skills; token-limited sets; sets without conflicts; reuse of the coding tool's own abilities; direct work when nothing more is needed | `assessment.py`, `composition.py` |
| Done | Adaptive retries; model abilities and cost; escalation; acting on the strategy; fast path; reasoning effort; model choice by task and cost; adaptive checks | `adaptive.py`, `strategy show`, `tests/test_adaptive.py`. Off by default |
| Partly | Calibration from results; simpler treatment of easy tasks | Ratings can move a kind of task to a stronger model, never to a smaller one |
| Outside | Proof that following the strategy saves money or helps | Needs paid runs |

## 6. Agents

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Advisor, engineer and reviewer; spec check before quality check; fresh context for a reviewer; parallel and ordered steps; model per step; input and output rules; short handoffs; shared state; dependencies; cancellation; time limit; budget; limits that only get stricter; limit on parallel steps; no nesting; no two steps on one file; duplicate calls stopped; the host's own delegation first | `workflow.py`, `scope.py`, `tests/test_workflow.py` |
| Done | Coordinator and specialist roles; choosing roles by task | `templates.py`, `workflow draft`, `tests/test_workflow_adaptive.py` |
| Partly | Delegation by cost | Steps and runs have cost limits. Cost does not decide whether to delegate |
| Rejected | Worktrees; merging agents' edits | Steps never edit files |

## 7. Workflows

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Graph of steps; order and parallel runs; stored progress; acceptance checks; limits per run; cancel; retry rules; checkpoints; partial results; resume; cycle, missing step and conflict detection; end states; bounded correction and review loops; retest after a correction; no endless loops | `workflow.py`, `loop.py`, `tests/test_workflow.py` |
| Done | Versioned files; stale work; failure diagnosis; templates; conditional steps; limits and deadline per step; escalation after repeated failure; workflows built from a task | `workflow changes`, `workflow run --reuse`, `workflow draft`, `tests/test_workflow_adaptive.py` |
| Partly | Ownership | A run belongs to one process at a time, not to a person |

## 8. Context and tokens

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Budgets; required text never cut; deduplication; priorities; notes about what was cut; pointers to full output; bounded output; large-file limit; repository map; function and class discovery; text fallback; content hashes; cache per project and configuration; lazy imports; fast start; shorter MCP tool list; MCP cost measured | `context.py`, `spill.py`, `perf_cache.py`, `tests/test_import_budget.py` |
| Done | Finding one symbol; outline of a file; references; accuracy of retrieval; reading only the needed lines; approved notes and task advice for coding tools; relevant context on demand | `codesearch.py`, `project_tools.py`, `tests/test_codesearch.py`, [measured](../code-search.md). Off by default over MCP |
| Missing | Implementations of an interface | Needs types, so a language server. Not planned without a measured need |
| Partly | History compression; prompt caching | Old turns are dropped, not summarized. Cached tokens are counted |
| Done | Memory and processor use | `scripts/bench.py` |
| Outside | Language server; model-written compression; documentation from the web | Only if measurements show a need |
| Rejected | Code mode; tool batching | See the contradictions above |

## 9. Memory

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Project notes; use across sessions; types; source and evidence; project and shared scope; confidence; approval state; expiry; revision count; exact duplicates; ranking; token limit; inspection; deletion; retention; separation of projects; working without memory; secrets refused; injected instructions refused | `memory.py`, `tests/test_scope_memory.py` |
| Done | Execution history; notes proposed from fixes, corrections and repeated requests; conflict detection; near-duplicates and merging; old text of a changed note; stale file references; summaries on request; export and import | `memory_commands.py`, `lessons.py`, `transcripts.py`, `tests/test_memory_learning.py`. English word rules, so they miss a lot |
| Partly | Memory of routing and strategy results | In the execution log and `instincts`, not in notes |
| Rejected | Background summaries | See the contradictions above |

## 10. Learning

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Learned patterns; confidence that moves both ways; one count per event; scope; candidates kept apart; approval before use; approval before sharing; security check; no change to itself | `logging_db/learning.py`, `memory.py` |
| Done | Learning from successes and failures; clusters of patterns into proposals; calibration; candidate lessons; user corrections; weight by quality of evidence; conflicts; history and rollback; skill drafts from approved notes | `learn`, `instincts --proposals`, `calibrate`, `memory propose`, `memory undo`, `tests/test_memory_learning.py` |

## 11. Optimization

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Isolated candidates; comparison with the original; held-out tasks; paired runs; control run; margin against losses; intervals; smallest useful gain; rejection; inconclusive result; approval before use; verdict as JSON; cost limit; original stays in place | `optimize.py`, `eval.py`, `tests/test_assist.py` |
| Done | Candidates for descriptions, bodies and rules; redacted real tasks; offline routing comparison; latency; Markdown and SVG reports; history of verdicts; restore command | `candidates.py`, `studies.py`, `optimize`, `measure report`, `tests/test_measurement.py` |
| Partly | Candidates for workflows | They are written, but `compare` does not test them. `measure runs` can compare their results |

## 12. Live work map

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Live tools, skills, agents, durations and errors; router decisions; permission decisions; memory; hooks; task list; context and cost of a turn; recording, replay, comparison and first difference; web page export; "not reported" for what a tool does not say; a map in a second terminal for Codex, Cursor and Gemini CLI | `hooks/workmap/`, `trace`, `tests/workmap.test.mjs`, `tests/workmap-cli.test.mjs` |
| Outside | Seeing it in real sessions of each tool | Tested with messages made from the vendors' documentation |
| Rejected | Radial drawing | Replaced by a honeycomb |

## 13. Safety

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Enforced rules; identity per call; project scope; permission limits; stricter limits for delegated work; protected names; deadlines; call, token, cost and rate limits; file and network limits as advice; secrets; injected instructions; hostile skills; notes as an attack; path and link attacks; failure means refusal; signed log without prompts; local signatures; dependency audit; supply chain checks | `policy.py`, `scope.py`, `audit_log.py`, `attest.py`, `layers.py` |
| Done | Human approval with a source, an expiry and protection against forgery; read, change and network classes; revoked trust; key rotation; hostile hooks; hostile tool descriptions; interference between tools; deny-all and log-only comparison | `approvals.py`, `inspection.py`, `gate_eval.py`, `safety_commands.py`, `tests/test_safety.py`, [described](../safety.md) |
| Partly | Least privilege; secret scanning | Limits are empty by default. Scanning knows a fixed list of secret formats |
| Outside | A sandbox | The runtime runs no commands. The coding tool owns this. Verifier commands in `eval` are the exception and need a trusted task file |

## 14. Recovery

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Stored sessions; claims; revisions; two processes at once; checkpoints; resume; crash before, during and after a call; expired claims; duplicate requests; one key per call; stale replay; unknown results; safe retry; approval before a repeat; refused future database | `workflow.py`, `logging_db/`, `tests/test_workflow.py`, `tests/test_request_identity.py` |
| Done | Fault injection; upgrade safety; database backup and restore; damaged database; recovery time | `logging_db/backup.py`, `logging_db/restore.py`, `tests/test_backup.py`, `scripts/bench.py` |
| Partly | Replay | Run records can be compared, not run again |
| Missing | MCP tasks | They belong to a newer protocol version than the server speaks. The server has to move first |

## 15. Evaluation

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Skill inventory; token estimates for metadata, bodies and MCP; positive, negative and borderline prompts; routing benchmark; paired runs with and without a skill; checks without a model; intervals; independent split; stop on missing data; sample minimum; injected faults in the gates; CI gates; protected set; cost limit; negative results shown; reproducible runs | `eval.py`, `evals/`, `tests/test_eval_harness.py`, `scripts/qualify.py` |
| Done | Judge against human ratings; missing-data analysis; sample-size planning; larger catalog with decoy skills; delegation, retrieval, memory and governance benchmarks | `measure sample-size`, `calibrate`, `scripts/bench.py`, `swarm-route-eval.py --decoys`, `gate-compare`, `scripts/measure-code-search.py`, `tests/test_measurement.py` |
| Outside | Efficacy; several tools and models; independent repetition | Needs paid runs |

Gates G0 to G13 are in `scripts/qualify.py`. G6 and G8 cannot run without real tools or a model.

## 16. Performance

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | Start, import, cold and warm time; routing time; middle and slow-end times of the benchmark; input, output and cached tokens; cost; calls; success; MCP cost; regression check | `scripts/bench.py`, `reporting.py`, `timing.py` |
| Done | Middle and slow-end times of real runs; cost per successful task; cost per run rated good; memory, processor and disk use; note and delegation overhead; tokens lost to wrong skills; cache share; recovery time; cost when idle | `measure runs`, `scripts/bench.py`, `tests/test_measurement.py` |

## 17. Usability

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | One-command install; repeatable install; settings kept; clear defaults; opt-in switches; help; status; diagnosis; permission check; notes: show and delete; dry runs; clear errors; moved settings; install check; offline use; developer, architecture and compatibility pages | `doctor`, `status`, `gate`, `memory`, `scripts/install.js`, `docs/` |
| Done | Choice of mode; automatic setup; safe upgrade; uninstall; rollback of an install; one view of what is switched on; first-task example; export of notes | `setup`, `youcisla-swarm-install --uninstall`, `--rollback`, `--status`, `memory export`, `tests/test_setup.py` |
| Partly | Accessible output | Plain text everywhere. Not checked with a screen reader |
| Outside | Usage tracking with consent | Needs a server and a privacy policy, so the maintainer decides. Until then nothing is sent |

## 18. Distribution

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | npm; GitHub; GitHub Packages; plugin package; install steps for every tool; adapters; compatibility page; release notes; migration guide; security limits; old command names; end date for old names | `release.yml`, `docs/` |
| Outside | PyPI; MCP registry; marketplaces; published efficacy results; GitHub topics | Wait for the maintainer |

## 19. Release

| Status | Items | Evidence, or what is missing |
|---|---|---|
| Done | New repository, package, installer, docs, badge, plugin and registry addresses; old-name check with an exception list; stale exceptions; publishing without tokens; manual and tag releases; one version source; packages checked before release; repeatable publish; separate recovery per registry; one release at a time; SBOM; provenance from npm and PyPI; dry run | `release.yml`, `check-identity.py`, `check_artifacts.py`, `docs/releasing.md` |
| Partly | Release on push with an off switch; version reserved by commit; release manifest with hashes; files stored before publishing; recovery from stored files; signed GitHub files; combining waiting releases | Built, and the scripts are tested in `tests/test_release.py`. The workflow has not run on GitHub yet. Start a dry run before the next release |
| Outside | Turning it on | The maintainer sets the variable |

## 20. Learning from other projects

A working method, not a product feature. Pinning, licences, credits and comparison apply when code
is reused. None is. The mechanisms are listed in the master plan, section 4.

## Work areas

All seven areas are built. The table says which modules belong to which area.

| Order | Area | Builds | Owns |
|---|---|---|---|
| 1 | **Code context** | Find a symbol, outline a file, find uses, measured accuracy. The map, task advice and approved notes over MCP | `context.py`, a new code search module, `mcp_server.py`, `evals/retrieval/` |
| 2 | **Memory and learning** | Notes proposed from results and corrections, conflicts, merging, history and undo, export, session summaries, skill drafts | `memory.py`, `logging_db/learning.py`, `logging_db/instincts.py` |
| 3 | **Safety and recovery** | Action classes, recorded approvals, key rotation, hostile tool tests, comparison runs, backup and restore | `policy.py`, `scope.py`, `audit_log.py`, `attest.py`, `logging_db/migrations.py` |
| 4 | **Adaptive runs** | Strategy that is applied, model and effort by task, escalation, templates, conditions and limits per step | `assessment.py`, `executor.py`, `loop.py`, `workflow.py`, `planner.py` |
| 5 | **Measurement** | Real-run times and cost per success, footprint, baseline script, candidates, reports, larger benchmarks | `reporting.py`, `optimize.py`, `eval.py`, `scripts/bench.py`, `scripts/swarm-route-eval.py` |
| 6 | **Setup and release** | Uninstall and rollback, switches in one view, plugin conflicts, gated release on push, release manifest | `scripts/install.js`, `capabilities.py`, `.github/workflows/release.yml` |
| 7 | **Catalog** | Effects, prerequisites, maturity, replacements, exclusions, similar-skill report, stricter description lint | `skills/`, `catalog.py`, `composition.py`, `scripts/swarm-lint.py` |

What is left needs something outside the code: a paid study of whether skills help, a release dry run
on GitHub, the PyPI release, and real sessions in more tools.

Shared files are `config.py`, `commands.py`, `logging_db/schema.py`, `CHANGELOG.md` and the generated
pages. Put new commands in a module of their own and register them in one line. Take the next free
database version when merging, and regenerate pages after merging `main`.

Rules for every area: no paid model call in tests, no new required dependency, and anything whose
value is unproven is optional and off by default.
