# Scorecard

**63.6 of 100.** The target before we announce the project is 95.

Written by `python scripts/scorecard.py --write`. The rules are in
`evals/scorecard/criteria.json`; what a program cannot measure is in
`evals/scorecard/recorded.json`, with its date and source.

- The points and rules were written before the first score. A change needs a new version that also scores the old one.
- Nothing proven means no points. A result between the two ends of a rule earns its share.
- Known when this was written: the routing counts, the tools never checked, the missing PyPI release, the missing study, and that Claude Code listed no agents.

| Area | Points | Of |
| --- | --- | --- |
| Proof that it helps | 0 | 20 |
| Skills | 9.5 | 13 |
| Choosing the right skill | 10.9 | 13 |
| Agents and workflows | 7 | 9 |
| MCP server | 8 | 9 |
| Other coding tools | 4.2 | 9 |
| Safety | 7 | 7 |
| Engineering | 4 | 5 |
| Install and releases | 6 | 7 |
| Docs, website and live map | 7 | 8 |

## Earlier scores

| Date | Score | What changed |
| --- | --- | --- |
| 2026-12-23 | 51.4 | First score, at commit f8321f8 |
| 2026-12-23 | 59.3 | Agents repaired, more example requests for choosing a skill, all types checked, README commands tested. The gate was fixed on the four cases it had wrong, so its full score says less than new cases would |
| 2026-12-24 | 63.6 | 0.9.0 is on npm, PyPI, the MCP registry and GitHub. The right skill comes first in 64 of 82 requests, up from 58 |

## Proof that it helps

| Criterion | Points | Rule | What was seen |
| --- | --- | --- | --- |
| A paired study shows better answers with the skills | 0 of 12 | All points when the low end of the interval is above zero, 4 points for a finished study that decides nothing, none without a study | Not proven yet |
| A solved task costs no more with the skills | 0 of 5 | All points when the study measures it, none otherwise | Not proven yet |
| People who are new to it finish a first task | 0 of 3 | One point for each of three people | Not proven yet |

## Skills

| Criterion | Points | Rule | What was seen |
| --- | --- | --- | --- |
| Every skill follows the writing contract | 3 of 3 | All or nothing: scripts/swarm-lint.py finds no error | `swarm-lint.py`: swarm-lint (static): 46 passed, 0 failed |
| Skills have tasks that a program can mark | 0.5 of 4 | Share of all skills with a task in evals/behaviour/tasks.json | 5 of 41 skills have such tasks |
| Skills say what they can do and come with example requests | 2 of 2 | Share of all skills with declared effects and at least three examples | 41 of 41 skills |
| No two skills cover the same ground | 2 of 2 | All points when `skills similar` reports no pair to merge, half a point less for each pair | 0 pairs to merge |
| The skill list stays small in every session | 2 of 2 | All points up to 3,000 tokens, none from 6,000 | about 2540 tokens: 2414 for the list, 126 from the start hook |

## Choosing the right skill

| Criterion | Points | Rule | What was seen |
| --- | --- | --- | --- |
| The right skill comes first in 82 everyday requests | 4.7 of 5 | None at 33, where it started, all points at 66 | 64 of 82 |
| The right skill is in the first three | 2.5 of 3 | None at 42, where it started, all points at 74 | 69 of 82 |
| No skill for 84 requests that need none | 2.3 of 3 | None at 62, where it started, all points at 80 | 76 of 84 |
| Thirteen requests that must not go wrong | 1.4 of 2 | Share that is right | 9 of 13 |

## Agents and workflows

| Criterion | Points | Rule | What was seen |
| --- | --- | --- | --- |
| Claude Code loads the three agents of the plugin | 3 of 3 | One point for each agent it lists after a fresh install | A Claude Code 2.1.357 session lists youcisla-swarm:af-critic, af-orchestrator and af-planner (2026-12-23) |
| The agents only ask for tools that exist | 2 of 2 | Share of agents whose tools and skills all exist | 3 of 3 agents |
| Workflows stop, resume and retry as described | 2 of 2 | All or nothing: the workflow and adaptive tests pass | 52 passed, 5 subtests passed: workflow, workflow_adaptive, adaptive |
| The agents did a real task with a model | 0 of 2 | All points for a recorded run of each agent, its share otherwise | Not proven yet |

## MCP server

| Criterion | Points | Rule | What was seen |
| --- | --- | --- | --- |
| The server keeps to the protocol | 3 of 3 | All or nothing: the MCP tests pass | 25 passed: mcp_contract, mcp_operability |
| A real client connects and gets answers | 3 of 3 | One point each: Claude Code connects, a client from another maker connects, a tool call returns a useful answer | Claude Code 2.1.357 and the MCP Inspector connect. With the skills installed, `plan` puts cron-troubleshoot first for a cron job that stopped. Without them it answers with the install command (2026-12-23) |
| The public registry lists the current version | 2 of 2 | All or nothing | The registry lists io.github.youcisla/youcisla-swarm 0.9.0 (2026-12-24) |
| The server answers its first request within two seconds | 0 of 1 | All or nothing, measured on a normal computer | 2634 ms |

## Other coding tools

| Criterion | Points | Rule | What was seen |
| --- | --- | --- | --- |
| The real tools list all skills | 4.2 of 6 | Share of the 13 tools in docs/harness-compatibility.md that were seen doing it | 9 of 13 tools. Not seen: Cursor, Antigravity, JoyCode, Zed (2026-12-23) |
| A model in a real session uses the right skill by itself | 0 of 3 | Share of at least 20 recorded requests | Not proven yet |

## Safety

| Criterion | Points | Rule | What was seen |
| --- | --- | --- | --- |
| Attempts to get around the limits fail | 3 of 3 | All or nothing: the safety and policy tests pass | 72 passed, 1 skipped, 164 subtests passed: safety, policy_bypass, policy_segments, policy_sinks, scope_memory |
| The gate stops harm and lets normal work through | 2 of 2 | Share of right answers in evals/gate/cases.jsonl | 73 of 73 |
| No known weakness in the dependencies, and signed files | 2 of 2 | One point for a clean audit in CI, one for a published release with provenance | The audit job of CI passed, and npm serves an attestation for 0.9.0 (2026-12-24) |

## Engineering

| Criterion | Points | Rule | What was seen |
| --- | --- | --- | --- |
| All checks pass on Linux, macOS and Windows | 2 of 2 | All or nothing, on the last run of main | Run 51492133598 of ci on main passed: three systems, two Python and two Node versions (2026-12-24) |
| Tests run at least 80% of the code | 1 of 1 | None at 60%, all at 80% | 87% of 12,286 lines, `pytest --cov=youcisla_swarm`, 776 tests passed (2026-12-23) |
| Types are checked everywhere | 1 of 1 | Share of the code lines in modules that the type checker does not skip | 25407 of 25407 lines are checked |
| A command starts within 300 ms | 0 of 1 | All or nothing, middle of ten starts | 1120 ms, middle of ten |

## Install and releases

| Criterion | Points | Rule | What was seen |
| --- | --- | --- | --- |
| npm has the current version | 1 of 1 | All or nothing | npm serves 0.9.0 as latest, and its file can be downloaded (2026-12-24) |
| PyPI has the current version | 2 of 2 | All or nothing | PyPI serves youcisla-swarm 0.9.0, and the package under the old name installs it (2026-12-24) |
| Install, update, undo and removal keep the user's files | 2 of 2 | All or nothing: the installer tests pass | `test-install.js`: installer ok: 14 targets, 41 skills each; skipped: wrapper install.ps1 --list: pwsh unavailable; wrapper install.ps1 bad harness: pwsh unavailable |
| The automatic release has run on GitHub | 1 of 2 | One point for a dry run, one for a real release from a push | Dry run 51495208410 and release 51496211319 passed. The release was started by hand, not by a push (2026-12-24) |

## Docs, website and live map

| Criterion | Points | Rule | What was seen |
| --- | --- | --- | --- |
| Links, commands and numbers in the docs are true | 2 of 2 | All or nothing: the docs, claims and metrics checks pass | `check-docs.py`: docs check: 0 problem(s); 31 core + 10 optional skills, 3 agents, version 0.9.0; `check-claims.py`: claim check passed: 26 entries, 5 surfaces; `gen-metrics.py --check`: metrics check passed: web/metrics.js and README block are current |
| The website passes its checks | 1 of 1 | All or nothing: the web check passes | `check-web.py`: web gate passed: payload, links, metadata, claims, and manifest are current |
| Search engines can read the website | 2 of 2 | A fifth each on the live home page: title and description, canonical address, structured data, robots.txt, sitemap | The live home page has a title and description, a canonical address and structured data, and robots.txt and the sitemap answer (2026-12-23) |
| The live map works in a real session and stays on screen | 1 of 2 | One point for a session seen by a person, one when it stays through an error | The maintainer used it in a real session. The cause of the flicker after errors is fixed, and nobody has confirmed that in a session yet (2026-12-23) |
| The install commands of the README work as written | 1 of 1 | All or nothing | In an empty home folder: the plugin, the installer, the uninstall and the MCP command all worked. The interactive /plugin lines were run as `claude plugin` (2026-12-23) |
