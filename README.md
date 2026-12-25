<!-- mcp-name: io.github.youcisla/youcisla-swarm -->
<div align="center">

# Youcisla Swarm

**Agent skills for Claude Code, Codex, Cursor, Gemini CLI and 9 more AI coding tools,<br>with a live map that shows what Claude is doing.**

54 original skills, 3 agents, and an optional local runtime with an MCP server.
Free, open source, and on your own computer.

[![npm](https://img.shields.io/npm/v/%40youcisla%2Fyoucisla-swarm?label=npm&color=6496ff)](https://www.npmjs.com/package/@youcisla/youcisla-swarm)
[![Version](https://img.shields.io/badge/version-0.15.0-4ade80.svg)](https://github.com/youcisla/Youcisla-Swarm/blob/main/CHANGELOG.md)
[![Skills](https://img.shields.io/badge/skills-54-f5a623.svg)](#the-skills)
[![Python 3.10-3.14](https://img.shields.io/badge/python-3.10%20%7C%203.14-6496ff.svg)](https://www.python.org)
[![MIT License](https://img.shields.io/badge/License-MIT-f5a623.svg)](https://github.com/youcisla/Youcisla-Swarm/blob/main/LICENSE)

[**Install**](#install) · [**Work map**](#watch-claude-work) · [**Skills**](#the-skills) · [**Runtime**](#the-optional-runtime) · [**Website**](https://youcisla-agents.vercel.app)

<a href="https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/work-map.md"><img src="https://raw.githubusercontent.com/youcisla/Youcisla-Swarm/main/web/work-map.svg" width="480" alt="The work map: Claude in the middle, twelve kinds of work around it, and a timeline of the steps below. A test run is in progress after three edits."></a>

<sub>The work map, drawn by the plugin itself. The activity in this picture is made up.</sub>

</div>

---

## What you get

A coding assistant can edit before it has read the code, or say "done" without running
the tests. Youcisla Swarm gives it written working habits, and shows you what it does.

| | What it does for you |
|---|---|
| **Skills** | Short instructions your tool loads when a task fits, such as [`read-before-build`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/read-before-build/SKILL.md), [`plan-before-code`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/plan-before-code/SKILL.md) and [`verify-first`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/verify-first/SKILL.md) |
| **Live work map** | A pane beside the Claude Code chat: what is running, what failed, and how many edits no check has covered yet |
| **Code search** | Finds where a name is defined and used without reading whole files |
| **Project memory** | Suggests notes from your past sessions. A note is used only after you approve it |
| **Safety and recovery** | Sorts an action into allow, confirm or deny, and keeps backups of the local database that you can restore |
| **Cost measurement** | Time and cost per successful run, from your own log |
| **Adaptive runs** | Picks the model and effort by the size and risk of a task |

The skills and the map need no Python and no API key. The other rows belong to the
[optional runtime](#the-optional-runtime). Memory and adaptive runs are off until you
turn them on.

## Install

### Claude Code: the plugin, with skills and work map

You need Node 22.14+. Run this in a terminal, then restart Claude Code:

```bash
npx --yes --package @youcisla/youcisla-swarm@latest youcisla-swarm-install --harness=claude-code
```

It installs the skills, the agents and the map. Run it again to update. It also replaces the
plugin under the project's old name, and skills that were copied without the plugin.

Or type these in Claude Code:

```text
/plugin marketplace add youcisla/Youcisla-Swarm
/plugin install youcisla-swarm@agent-foundry
```

Start a new session. The map opens by itself when the window is wide enough, and
`/work-map` opens or closes it. (`agent-foundry` is the project's old name, which the
marketplace keeps.)

While it installs, Claude Code warns that a hook may approve or rewrite tool calls. It says
so because it cannot check a plugin that contains code. The map
[has no such hook](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/work-map.md#privacy).

### Every tool on your computer

You need Node 22.14+. This finds your tools and gives each one all it can use:

```bash
npx --yes --package @youcisla/youcisla-swarm@latest youcisla-swarm-install --all
```

| Tool | Skills | 3 agents | Work map |
|---|---|---|---|
| Claude Code | ✓ | ✓ | ✓ in the app |
| Codex, Cursor, Gemini CLI | ✓ | ✓ | ✓ in a second terminal |
| OpenCode | ✓ | ✓ | |
| The other tools | ✓ | | |

Choose one tool with `--harness=codex`, or see all of them with `--list`. For the map, the
installer adds hooks next to your own settings. `--skills-only` leaves out the agents and
the map, and `--uninstall` takes out only what was added.

<details>
<summary>All supported tools, and how to uninstall</summary>

<br>

Claude Code, Codex CLI, Cursor, Gemini CLI, Antigravity, OpenCode, Hermes, Qwen Code,
Kimi, OpenClaw, CodeBuddy, JoyCode and Zed. The installer has 14 adapters, because Claude Code
has one for you and one for a single project, and each is tested. Nine of these tools were also
[seen loading the skills](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/harness-compatibility.md#loading-in-the-real-tools). Cursor,
Antigravity, JoyCode and Zed were not, because they need an account or a desktop.

To remove what the installer wrote and keep your own files:

```bash
npx --yes --package github:youcisla/Youcisla-Swarm youcisla-swarm-install --uninstall
```

To remove the Claude Code plugin, type `/plugin uninstall youcisla-swarm@agent-foundry`.

</details>

**Step-by-step guides:** [Claude Code](https://youcisla-agents.vercel.app/guides/claude-code) · [Codex](https://youcisla-agents.vercel.app/guides/codex) ·
[Cursor](https://youcisla-agents.vercel.app/guides/cursor) · [Gemini CLI](https://youcisla-agents.vercel.app/guides/gemini-cli) · [OpenCode](https://youcisla-agents.vercel.app/guides/opencode)

More ways to install are in [INSTALL.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/INSTALL.md). Coming from Agent Foundry, the name
until 0.8? See [how to move](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/identity-migration.md).

## Use it

Work as usual. In Claude Code, the plugin lists the skills at the start of a session, and
Claude loads one when the task fits. You can also ask for one by name:

```text
Use the plan-before-code skill, then add a discount to the cart.
Use the verify-first skill before you tell me it is fixed.
```

The Claude Code plugin also has commands:

| Command | What it does |
|---|---|
| `/sharpen <request>` | Shows a sharper version of your request, with what an expert would add, and waits |
| `/af <task>` | Does a task with the skills that fit, then has the result checked |
| `/skills-for <task>` | Names the skills that fit, without starting |
| `/work-map` | Opens or closes the map |
| `/work-map lessons` | Shows what this session taught, so that you need not explain it again |

## Watch Claude work

The [work map](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/work-map.md) puts Claude in the middle and twelve kinds of work around it.

- **Yellow** is happening now, with how long it has been running.
- **Arrows** show the last moves, for example from an edit to a test and back.
- **A red number** counts what failed or was refused since your last message.
- **The timeline** shows how long each step took and what ran at the same time.
- **Edits since the last passing check** tells you when "done" has not been tested.
- **Claude may be stuck** appears when the same call keeps failing or repeating.

You can record a session, replay it, compare two, or save one as a web page.
`/work-map share` makes a picture to post, without file names or prompts. The map
cannot approve or change what Claude does, and sends nothing over the network. It
needs a [recent Claude Code](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/work-map.md#where-it-works), in the terminal, the desktop app or VS Code. Codex, Cursor and
Gemini CLI can show it [in a second terminal](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/work-map.md#codex-cursor-and-gemini-cli).

## The skills

**54 skills, 3 agents.** Each skill is one Markdown file of ≤150 lines and ≤8 KB. It says when
to use it, what to do, what to avoid, and how to check the result. Search them on the
[website](https://youcisla-agents.vercel.app/catalog), or open the lists here.

<details>
<summary><b>36 core skills</b>: planning, checking, reviewing, debugging, testing, spending</summary>

### Core skills (36)

| Skill | Trigger |
|---|---|
| [`anti-slop`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/anti-slop/SKILL.md) | Kill generic AI patterns before they ship |
| [`api-design`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/api-design/SKILL.md) | Use when creating a new API endpoint or reviewing API consistency |
| [`ask-like-an-expert`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/ask-like-an-expert/SKILL.md) | Four questions that make a big or vague request sharper |
| [`automation-pick`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/automation-pick/SKILL.md) | Decide whether to automate a task before automating |
| [`bottleneck-gating`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/bottleneck-gating/SKILL.md) | Phase a project by measured bottleneck, not intuition |
| [`budget-guard`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/budget-guard/SKILL.md) | Set and enforce a hard spend ceiling for paid loops |
| [`cache-identity`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/cache-identity/SKILL.md) | Version and bound caches; publish atomically |
| [`constraint-then-solve`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/constraint-then-solve/SKILL.md) | Restate the problem, catalog constraints, then solve |
| [`context-optimization`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/context-optimization/SKILL.md) | Use on any task with >2K-token outputs, big files, or repeated reads |
| [`cron-troubleshoot`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/cron-troubleshoot/SKILL.md) | Debug a missing or wrong cron job |
| [`e2e-test-strategy`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/e2e-test-strategy/SKILL.md) | Use when designing test coverage for a web app or API |
| [`engram-routing`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/engram-routing/SKILL.md) | Route prompts via O(1) N-gram lookup when trigger patterns should match fast |
| [`execution-observability`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/execution-observability/SKILL.md) | Log model, cost, latency, and outcome for every run |
| [`fallback-model-routing`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/fallback-model-routing/SKILL.md) | Route around provider failures and report which model answered |
| [`feedback-loop`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/feedback-loop/SKILL.md) | After shipping, instrument → measure → iterate |
| [`find-the-cause`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/find-the-cause/SKILL.md) | Reproduce a bug and prove its cause before fixing it |
| [`judge-integrity`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/judge-integrity/SKILL.md) | Separate judge failure from a low score |
| [`knowledge-extract`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/knowledge-extract/SKILL.md) | Turn a session into a skill draft |
| [`landscape-first`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/landscape-first/SKILL.md) | Research the space before building |
| [`measure-first`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/measure-first/SKILL.md) | Use when about to optimize, refactor, or claim a system is slow |
| [`plan-before-code`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/plan-before-code/SKILL.md) | Use before writing any non-trivial code change |
| [`plan-then-act`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/plan-then-act/SKILL.md) | Use when a task has multiple steps and the order matters |
| [`prompt-discipline`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/prompt-discipline/SKILL.md) | Use on every non-trivial task: think, simplify, edit surgical, stay goal-driven |
| [`pushback-when-wrong`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/pushback-when-wrong/SKILL.md) | Use when reviewing an assertion that smells off |
| [`quality-protocol`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/quality-protocol/SKILL.md) | Use before declaring a task complete |
| [`re-verify-findings`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/re-verify-findings/SKILL.md) | Use after any prior verification claimed a finding |
| [`read-before-build`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/read-before-build/SKILL.md) | Read source files before writing code |
| [`review-a-change`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/review-a-change/SKILL.md) | Review a diff for real problems, most serious first |
| [`safe-refactor`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/safe-refactor/SKILL.md) | Restructure code in small steps, same behaviour |
| [`session-closeout`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/session-closeout/SKILL.md) | Apply at the end of any multi-step project |
| [`session-distill`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/session-distill/SKILL.md) | Extract patterns from every session |
| [`show-your-work`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/show-your-work/SKILL.md) | Output a thinking trace after complex tasks |
| [`structured-output-contract`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/structured-output-contract/SKILL.md) | Enforce a JSON Schema for machine-read output |
| [`test-that-can-fail`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/test-that-can-fail/SKILL.md) | See a new test fail before you trust it |
| [`verify-first`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/verify-first/SKILL.md) | Apply before committing to any claim |
| [`workflow-decompose`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/core/workflow-decompose/SKILL.md) | Use when designing or debugging an automation |

</details>

<details>
<summary><b>18 optional skills</b>: git, updates, secrets, accessibility, memory, browser, design, databases, speed, teams</summary>

### Optional skills (18)

| Skill | Trigger |
|---|---|
| [`agent-memory-vault`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/agent-memory-vault/SKILL.md) | Shared structured memory that survives agent sessions |
| [`agent-team-standards`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/agent-team-standards/SKILL.md) | Per-project locked agent skill set with version pins |
| [`autonomous-briefing`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/autonomous-briefing/SKILL.md) | Run a fully autonomous morning briefing |
| [`book-to-skill`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/book-to-skill/SKILL.md) | Convert book chapters or long articles into a runnable skill |
| [`chrome-devtools-mcp-bridge`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/chrome-devtools-mcp-bridge/SKILL.md) | Drive Chrome DevTools from an agent |
| [`clear-commits`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/clear-commits/SKILL.md) | One reason per commit, and a useful pull request text |
| [`design-language`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/design-language/SKILL.md) | Apply Apple-grade UI polish |
| [`explain-the-code`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/explain-the-code/SKILL.md) | Explain code from what it really does |
| [`funnel-pr-guard`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/funnel-pr-guard/SKILL.md) | Guard conversion-critical paths from breaking |
| [`keep-secrets-out`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/keep-secrets-out/SKILL.md) | Find leaked keys and handle them safely |
| [`persistent-memory`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/persistent-memory/SKILL.md) | Use when persisting context across sessions or threading memory across agents |
| [`prove-the-speedup`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/prove-the-speedup/SKILL.md) | Prove a speedup with repeated runs, the same output and the memory cost |
| [`rattle`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/rattle/SKILL.md) | Decide if the Rattle proof language fits, limits first |
| [`resolve-conflicts`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/resolve-conflicts/SKILL.md) | Keep what both sides of a merge conflict meant |
| [`sql-migration-trio`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/sql-migration-trio/SKILL.md) | Three-file migration pattern (up/down/schema) |
| [`token-compression`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/token-compression/SKILL.md) | Compress tool outputs before they consume context |
| [`update-a-dependency`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/update-a-dependency/SKILL.md) | Upgrade a package with its breaking changes known |
| [`usable-by-everyone`](https://github.com/youcisla/Youcisla-Swarm/blob/main/skills/optional/usable-by-everyone/SKILL.md) | Check keyboard, screen reader, zoom and contrast |

</details>

<details>
<summary><b>3 agents</b>: planner, critic, orchestrator</summary>

### Agents (3)

| Agent | Model | Job |
|---|---|---|
| [`af-critic`](https://github.com/youcisla/Youcisla-Swarm/blob/main/agents/af-critic/AGENT.md) | your current model | Score output on correctness, slop, scope. Returns JSON. |
| [`af-planner`](https://github.com/youcisla/Youcisla-Swarm/blob/main/agents/af-planner/AGENT.md) | your current model | Decompose a request into a skill/agent plan. Returns JSON. |
| [`af-orchestrator`](https://github.com/youcisla/Youcisla-Swarm/blob/main/agents/af-orchestrator/AGENT.md) | your current model | Dispatch subtasks to specialized agents and skills, then merge results. |

</details>

## The optional runtime

A Python program for your terminal that adds code search, memory, safety checks, cost
reports, workflows and an MCP server. It needs Python 3.10-3.14 and the skills from the
installer above.

```bash
pip install "git+https://github.com/youcisla/Youcisla-Swarm"
youcisla-swarm init
youcisla-swarm doctor
```

This installs from GitHub. The Python package will be at
[pypi.org/project/youcisla-swarm](https://pypi.org/project/youcisla-swarm/). Once that page
opens, `pip install youcisla-swarm` does the same.

These commands call no model and need no API key:

| Command | What it does |
|---|---|
| `youcisla-swarm plan "<task>"` | Ranks the skills that fit a task |
| `youcisla-swarm code find <name>` | Shows where a name is defined. `code uses` shows where it is used |
| `youcisla-swarm memory propose` | Suggests project notes for you to approve |
| `youcisla-swarm gate --value "<command>"` | Says whether an action is allowed, needs a person, or is refused |
| `youcisla-swarm backup create` | Copies the local database. `backup restore` puts it back |
| `youcisla-swarm measure runs` | Time and cost per successful run |
| `youcisla-swarm setup` | Shows what is installed, what clashes, and the next step |

`run`, `execute`, `workflow run` and `eval` call a model. They work with Claude, OpenAI,
Gemini, DeepSeek, OpenRouter and local servers, and [docs/models.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/models.md) says which key
each one needs. Every command is in [docs/cli.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/cli.md).

### Connect over MCP

For Claude Code, with [uv](https://docs.astral.sh/uv/) installed:

```bash
claude mcp add youcisla-swarm -- uvx --from "git+https://github.com/youcisla/Youcisla-Swarm" youcisla-swarm mcp
```

Other tools use the same command, from `uvx` on. The server can plan, search and load skills, check an action and
show past runs. See [docs/mcp.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/mcp.md) for its tools.

## What it does not do

- **No proof yet that the skills improve answers.** No study has measured it. The tool to
  test it is included: `youcisla-swarm eval` runs each task with and without a skill, and
  reports losses too.
- **No sandbox.** The safety gate answers when a tool or a person asks it. It does not stop a tool that
  never asks, so keep your tool's own permission prompts on.
- **No hosted service.** Runs, notes and logs stay in a database on your computer. Commands that call a
  model send your prompt to the provider you chose.
- **One user, one computer.** The daemon listens on localhost, has no user accounts, and loses requests
  in progress when it stops.

## Documentation

| Topic | Page |
|---|---|
| Install, update, uninstall | [INSTALL.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/INSTALL.md), [tool compatibility](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/harness-compatibility.md) |
| Work map | [docs/work-map.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/work-map.md) |
| Code search | [docs/code-search.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/code-search.md) |
| Memory and learning | [docs/memory.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/memory.md) |
| Safety, approvals, backups | [docs/safety.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/safety.md) |
| Cost, studies, improving a skill | [docs/measurement.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/measurement.md) |
| Workflows and adaptive runs | [docs/workflows.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/workflows.md) |
| Settings | [docs/configuration.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/configuration.md) |
| How it is built | [docs/architecture.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/architecture.md) |
| What is built and what is left | [feature inventory](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/plans/FEATURE_INVENTORY.md) |
| How good it is today, with the proof for each point | [scorecard](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/scorecard.md) |

**Packages:** [npm](https://www.npmjs.com/package/@youcisla/youcisla-swarm) for the skills,
[PyPI](https://pypi.org/project/youcisla-swarm/) for the runtime (the page opens with its first
release), and an npm copy on
[GitHub Packages](https://github.com/youcisla/Youcisla-Swarm/pkgs/npm/youcisla-swarm). GitHub
Packages has no registry for Python, so the sidebar here lists only the npm one.

<details>
<summary>Project numbers, generated from the code</summary>

<br>

<!-- metrics:start -->
<!-- Generated by scripts/gen-metrics.py - do not edit by hand. -->

| Metric | Value | Source |
|---|---|---|
| Version | 0.15.0 | `package.json` |
| Skills | 54 (36 core + 18 optional) | `skills/ (filesystem)` |
| Agents | 3 | `agents/ (filesystem)` |
| Supported install targets | 14 | `scripts/install.js` |
| Commands | 48 | `youcisla_swarm/cli.py (Click tree)` |
| HTTP endpoints | 15 | `youcisla_swarm/daemon.py (routes)` |
| Routing test, right skill first | 98.7% (prompts echo skill wording; see docs/testing.md) | `evals/routing/baseline.json` |
| Routing test, right skill in the top three | 100.0% | `evals/routing/baseline.json` |
| Checks | 22 named gates | `scripts/check.py` |

**36 core + 18 optional = 54 skills**
<!-- metrics:end -->

</details>

## Contribute

Skills, fixes and [bug reports](https://github.com/youcisla/Youcisla-Swarm/issues) are welcome.
Start with [CONTRIBUTING.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/CONTRIBUTING.md) and [how to write a skill](https://github.com/youcisla/Youcisla-Swarm/blob/main/docs/authoring.md). One command runs
the checks:

```bash
python scripts/check.py --fast
```

Report a security problem privately, as [SECURITY.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/SECURITY.md) describes.

## License

MIT, except two optional skills (`chrome-devtools-mcp-bridge` and `persistent-memory`) under
Apache-2.0. It is original work, except that `prompt-discipline` adapts rules from another MIT project: see [LICENSES.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/LICENSES.md) and
[AUTHORSHIP.md](https://github.com/youcisla/Youcisla-Swarm/blob/main/AUTHORSHIP.md).
