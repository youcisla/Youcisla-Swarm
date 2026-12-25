# Changelog

All notable changes to Youcisla Swarm, called Agent Foundry until 0.8. Everything here is original work by the Youcisla Swarm contributors, released under MIT.

## 0.22.0 - 2026-12-25

- Changed: what is under the work map in the desktop app and VS Code now looks like
  the map: a card in its colors, with tiles, colored buttons and a bar for each time.
- Changed: a terminal draws the work map as a real circle with colored arcs and an
  arrow for the last move. In `youcisla-swarm-map` the timeline and the last steps
  stand beside it when the window is wide, and the drawing always fits the window.
  `list`, `agents`, `recap` and `help` have colors too.

## 0.21.1 - 2026-12-25

- Security: the work map now hides secrets in the task of an agent, as the docs
  said. A name or an answer is checked for secrets before it is shortened, so a
  key that is cut in the middle no longer shows its first part.
- Fixed: a short replay takes about 20 seconds, as a long one does, and no
  longer ends after two or three.

## 0.21.0 - 2026-12-25

- Changed: `youcisla-swarm skills usage` is faster on a computer with many
  sessions. It now decodes only the lines that can change a count.

## 0.20.0 - 2026-12-25

- Changed: `plan-before-code` now looks for existing code, the standard library and installed packages
  before it writes new code, and names what must never be left out.
- Changed: `anti-slop` puts the answer first, and keeps every "not", number and warning.

## 0.19.0 - 2026-12-25

- Added: the home page shows how the plugin works as a small machine, from a request to a checked result.

## 0.18.1 - 2026-12-25

- Fixed: `eval --estimate` priced a whole study as one long prompt, so some
  models looked up to five times too expensive. It now prices each call.

## 0.18.0 - 2026-12-25

- Added: when a request matches a skill, Claude gets a short hint with up to three names and what they
  do, and decides itself. Before, it rarely noticed them among many skills. The matching runs on your
  computer. `/work-map hints off` stops it.

## 0.17.0 - 2026-12-25

- Added: the work map suggests lessons from your session, such as a rule you typed, a correction or a
  command that needed another form. One click keeps it in this project's `CLAUDE.md` or in your own.
  Nothing is stored before that. See `/work-map lessons`.
- Added: "Ask Claude" under the lessons looks for more of them in what you typed, in any language.
  It runs only on a click, uses the small Haiku model and shows how many tokens it used.

## 0.16.0 - 2026-12-25

- Added: the `ask-like-an-expert` skill. For large or vague tasks it asks what is missing, which raw
  source to use, which method, and what would prove the result. Small tasks are left alone.
- Added: `/sharpen` shows a sharper version of your request and waits. `/af` does the same step first
  for big tasks.

## 0.15.0 - 2026-12-24

- Added: the installer now gives Codex, Cursor and Gemini CLI the three agents and the work map too,
  and OpenCode the agents. Before, they got only the skills. `--skills-only` keeps it that way.

## 0.14.0 - 2026-12-24

- Added: click a kind of work under the map, such as Checks or Agents, to list its steps and what
  is known about them. Problems lists every failed step in one place.
- Fixed: the map jumped back to the top while you scrolled. It now stays in place, and the list under it
  scrolls or has pages.

## 0.13.0 - 2026-12-24

- Added: ten skills for everyday work: `find-the-cause`, `review-a-change`, `test-that-can-fail`,
  `safe-refactor`, `explain-the-code`, `clear-commits`, `update-a-dependency`, `keep-secrets-out`,
  `resolve-conflicts` and `usable-by-everyone`.
- Added: the optional `rattle` skill. It says when the Rattle proof language fits, and states first
  that Rattle is unmaintained, not security audited and for x86-64 Linux only.

## 0.12.0 - 2026-12-24

- Added: three moving scenes on the home page for the work map: the session recap, the agents
  view and the GIF. The page also points to `youcisla-swarm tour`.

## 0.11.0 - 2026-12-24

- Added: the `prove-the-speedup` skill. It tries a performance change in a separate copy,
  runs old and new code in turn, and says "faster" only when the output is the same and the
  saving is larger than the noise of the machine. It reports the memory cost too.

## 0.10.0 - 2026-12-24

- Fixed: on Windows, writing the skill index could fail with "Access is denied" while
  another program was reading or writing it. It now waits up to ten seconds for a free moment.
- Added: one command installs or updates everything. In Claude Code, the npm installer now
  sets up the whole plugin with the agents and the work map. It updates an older version,
  replaces the plugin under its old name, and removes skills copied before. `--skills-only`
  copies the skills alone.
- Fixed: the installer can update what its first version installed.
- Changed: the npm package no longer holds the changelog, which is on GitHub.

## 0.9.1 - 2026-12-24

- Fixed: `prompt-discipline` credits the MIT project its four rules come from, and the
  license page no longer says that no skill text was copied.

## 0.9.0 - 2026-12-24

- Changed: the router finds the right skill more often for short, everyday requests:
  first in 64 of 82 test requests, up from 58, with no more false matches.
- Added: [a scorecard](docs/scorecard.md) for the whole project, with rules that were
  fixed before the first score.
- Fixed: the three agents had doubled names in Claude Code, and `af-orchestrator`
  asked for tools that do not exist there. The critic and the planner can now open
  the files they judge or plan for.
- Added: `/youcisla-swarm:af` does a task with the skill that fits and has the result
  checked. `/youcisla-swarm:skills-for` names the skills that fit. The README promised
  such commands, but the plugin had none.
- Added: `youcisla-swarm skills usage` counts how often each model loaded a skill in
  your Claude Code sessions. It shows no prompt and no file name, and sends nothing.
- Changed: the plugin no longer repeats the skill list when a session starts, which
  saves about 900 tokens. The text now says when to load a skill. Before, it mostly
  said when not to.
- Changed: the right skill comes first in 58 of 82 everyday requests, up from 44.
- Fixed: the gate now stops lost database tables, folders deleted from inside a
  script and uploads of `.env` files, and no longer stops "show the instructions".
- Added: `/work-map recap` says what a session changed, what was checked, what is not proven yet and what it cost. `recap save` writes it as Markdown for a pull request.
- Added: `/work-map agents` shows Claude and its agents side by side, with each one's task, steps and answer.
- Added: `/work-map gif` saves a session as a GIF that plays forever. It holds counts and times, never names.
- Added: `/work-map demo` plays a made-up session. The terminal map has the same four commands.
- Added: `youcisla-swarm tour` shows eight features with their real output. It works in a throwaway folder, changes nothing and calls no model.
- Added: the home page shows twelve features as short looping scenes, in the four
  groups of the work map: Guidance, Changes, Proof and Finding out.
- Changed: the film, the 3D map and the work map demo on the website start again by
  themselves, and pause when they are off screen.
- Fixed: names on the website's 3D map no longer cover each other.
- Fixed: the website showed `pip install youcisla-swarm`, which does not work yet. It
  now installs the runtime from GitHub.
- Fixed: on Windows, an updated skill with the same size and file time as the old
  one was still not noticed.
- Changed: the work map is a clear, flat circle. It names its four groups, Guidance,
  Changes, Proof and Finding out, and arrows no longer cross names or Claude in the
  middle. A wide panel shows the timeline beside the map.
- Changed: a terminal shows the same circle in color instead of boxes, in fewer rows,
  with the last moves in words.
- Security: `litellm` moved from 1.106.12 to 1.114.2, which has the fixes for five
  proxy flaws published on 2026-12-18. The runtime never starts that proxy.
- Fixed: an updated skill with the same size and file time as the old one was not
  noticed, so routing kept using the old text. npm gives all files the same time.
- Fixed: building the release archives with `SOURCE_DATE_EPOCH=0` failed.
- Changed: the website has a new home page. A 3D map shows one bird per agent, a
  demo plays four sample sessions through the plugin's own work map, and a short
  film, made with HyperFrames, shows a request from start to finish.
- Added: install guides for Claude Code, Codex, Cursor, Gemini CLI and OpenCode on
  the website.
- Changed: website titles, descriptions, structured data, the sitemap and
  `llms.txt` now say what each page holds, so search engines and assistants can
  find it. Package descriptions and keywords name the tools we support.
- Changed: the work map is a new drawing. Claude sits in the middle with the time
  and context use, the arrows show the path between kinds of work, and a timeline
  shows how long each step took, what ran side by side and what failed.
- Changed: the work map opens by itself when a session starts. `/work-map auto off`
  keeps it closed, and is remembered.
- Changed: the work map can no longer approve, refuse or change a tool call. It
  reads calls from the conversation, up to half a second later. Claude Code still
  shows its install warning, because it cannot check a plugin that contains code.
- Added: the work map names its four groups, Guidance, Changes, Proof and Finding
  out, and says what each one is for.
- Added: click a result on the work map to see what ran and why it failed. The map
  also says when Claude repeats the same step and may be stuck, a replay has a Play
  button, and `/work-map share` makes a picture of the session without any names.
- Changed: failures stay in the work map's list until your next message, stand out in
  the timeline, and steps that ran side by side get more room.
- Fixed: in the first second of a step the work map disappeared from the desktop
  app and came back.
- Added: `code find`, `code uses` and `code outline` show where a name is
  defined and used, and what a file holds. See `docs/code-search.md`.
- Added: optional MCP tools `code_search`, `task_advice` and `project_notes`. Turn
  them on with `mcp_project_tools = true` under `[core]`.
- Changed: `repo-map` counts rare words more, reads the text at the top of a
  file, and puts tests after the code they test.
- Added: `youcisla-swarm-install --uninstall` removes what the installer wrote.
  Files you made or edited stay, and so does a folder another tool still uses.
- Added: `--rollback` puts back the skills that the last update replaced, `--all`
  sets up every tool found on the computer, and `--status` shows what is installed.
- Added: `youcisla-swarm setup` shows the tools, the switches, skills that clash
  with other plugins, and the next step. `setup --mode assisted` stops every model
  call of the runtime.
- Added: `hosts --versions` shows the version of each tool, next to the version
  that was seen loading the skills.
- Added: releases store their files, with a signed list of hashes, before
  publishing. A release that stopped half way continues with the same files.
- Added: an optional release after each push to `main`. It is off.
- Changed: the installer prints one line for each tool, not one for each skill. Use
  `--verbose` for all of them.
- Fixed: an update no longer overwrites OpenCode instruction files that you edited.
- Fixed: Gemini CLI ignored the extension with our instructions, because it only
  loads extensions that it installed itself. The installer now prepares the
  extension, prints the `gemini extensions install` command, and removes the copy
  that was ignored. The skills always loaded.
- Fixed: the installer no longer fills `~/.gemini/antigravity-cli/`, which kept
  Antigravity CLI from moving that folder to its new place. Skills and rules that
  earlier versions put there are removed; your own files stay.
- Added: `youcisla-swarm skills` shows what each skill can do (change files, run
  commands, use the network, spend money), what it needs, and how well it is
  proven. `skills check` finds missing prerequisites, and `skills similar` finds
  skills that overlap.
- Added: `skills restore` puts back the text a skill had before an update.
  `index` keeps the last five texts of each skill (`skill_versions_kept`).
- Added: a skill can name phrases it is not meant for. "Memory leak" no longer
  suggests the agent memory skills. `plan --compose` says which skills were left
  out and what the chosen ones can do.
- Changed: drafts and deprecated skills with a replacement are no longer chosen
  unless you name them.
- Fixed: two processes that write the skill index at once no longer break it.
- Added: `gate` names what an action does (read, change, network or unknown), and
  `confirm_effects` and `denied_effects` limit it. See `docs/safety.md`.
- Added: `approvals` records your yes or no to an action the gate asks about. A
  yes is signed, expires, and counts once unless you say otherwise.
- Added: `keys rotate` replaces the key for skills, the audit log or approvals.
- Added: `trust revoke` stops one version of a skill from being used.
- Added: `inspect` looks for hostile tool descriptions, tools that interfere with
  each other, and risky hooks. `gate-compare` compares the gate with refusing
  everything and with only logging.
- Added: `backup` copies, checks and restores the local database. A copy is made
  before each database upgrade. A damaged database is reported as such.
- Changed: the gate asks about more actions, such as deleting a remote branch, and
  no longer asks when a command only searches for or prints a risky command.
- Changed: more kinds of secrets are recognised.
- Added: `measure runs` shows how long your runs take and what one successful run
  costs, failures included. Calls made by `eval` and `compare` are left out.
- Added: `measure sample-size` says how many tasks a study needs, and what it
  would cost. `measure report` turns a result file into a page with a chart.
- Added: `optimize propose` writes copies of a skill with one change each,
  `optimize routes` checks them without a model, and `optimize adopt` uses one
  that `compare` accepted. `optimize restore` undoes it. See `docs/measurement.md`.
- Added: `optimize tasks` turns your own prompts into test tasks, with secrets
  and contact details removed.
- Added: `eval` records the time of each call and says how far missing pairs
  could move the result. `calibrate` shows how often you and the judge agree.
- Changed: `compare` refuses tasks without a check before it calls the model.
- Added: `run` can follow the task. With `[adaptive] enabled = true` it picks the
  model and the reasoning effort, plans hard tasks first, checks risky answers, and
  writes a bad answer again once. It asks you when a task is unclear. Off by
  default. `strategy show` prints the choice without a model call.
- Added: `workflow draft` builds a workflow from a task, with research, security,
  test and performance roles when the task needs them.
- Added: workflow steps can depend on an answer (`when`), have their own cost and
  time limit, and use a stronger model for the last try (`escalate`).
- Added: `workflow run --reuse` keeps the answers of an earlier run that are still
  valid. `workflow changes` shows which ones are not.
- Added: `plan --explain` says why each skill was chosen and what to answer first
  when a task is unclear. `--file` tells `plan` and `run` which file it is about.
- Added: `other_languages` makes routing understand common French, Spanish and
  German words. Off by default.
- Added: a live work map for Claude Code. `/work-map` opens a pane beside the
  chat that shows what Claude is doing, which skills it used, what failed, and
  how many edits no check has covered yet. It draws nothing while idle or
  closed. See `docs/work-map.md`.
- Added: the work map can record a session, replay it step by step and find
  where two sessions first differ. Recording is off by default, holds names and
  results only, hides secrets, and is limited in size. `/work-map delete all`
  removes everything.
- Added: the work map shows the router's choice or that no skill fits, permission
  prompts, memory, hooks, Claude's task list, and what the last turn added to
  context and cost. It says "not reported" where Claude Code tells it nothing.
  `/work-map export` saves a recording as a web page.
- Added: the work map for Codex, Cursor and Gemini CLI, in a second terminal:
  `youcisla-swarm-map`. `youcisla-swarm-map setup codex` prints the hooks to add.
- Added: the work map says when a skill's text was not seen loading and when two
  skills share a name.
- Changed: routing understands everyday wording better. Each skill now has
  example requests, and a single word from a description, such as "cron", no
  longer decides alone. The right skill comes first for 44 of 82 everyday
  requests, up from 33.
- Changed: `semantic_enabled` compares your prompt with those examples by
  meaning, on your machine: 53 of 82. It stays off by default and needs the
  `semantic` extra.
- Changed: a new website. Describe a task on the home page and it shows the
  skills that fit, with what each one does, avoids and checks. The matching runs
  in the page and sends nothing. The catalog search works the same way and is
  grouped by the help you need. The page also shows the plugin's work map.

- Added: `memory propose` suggests notes from recorded runs, or from a session
  file of your coding tool: rules and corrections you wrote, requests you
  repeated, commands that needed another form. It calls no model, and nothing is
  used before you approve it. See `docs/memory.md`.
- Added: `memory summary` lists what a session asked for, changed and left
  failing, without a model.
- Added: `memory approve` stops when a note seems to contradict one in use. You
  choose `--replace` or `--keep-both`. `memory check` lists contradictions,
  near copies and notes that name missing files.
- Added: `memory edit`, `merge`, `reject` and `undo`. The old text of a changed
  note is kept until you delete the note.
- Added: `memory export` and `import`. Imported notes need your approval again.
- Added: `memory draft-skill` starts a skill from approved notes. It is written
  to a separate folder and never installed.
- Added: `memory outcome --basis` counts a model's opinion less than a check that
  ran or a person.
- Changed: `learn --scope` uses your feedback and the judge's verdict. A reply
  that nobody checked counts half, so confidence built only on such replies is
  lower than before.
- Added: `instinct-approve --revoke`, and a message when two approved patterns
  send similar prompts to different skills.

## 0.8.0 - 2026-12-23

- Changed: Agent Foundry is now called Youcisla Swarm everywhere: commands,
  Python package, settings folder, environment variables, plugin and docs. The
  old variables and the old folder keep working, and `youcisla-swarm migrate`
  moves your settings.
- Changed: new package names. npm: `@youcisla/youcisla-swarm`. PyPI:
  `youcisla-swarm`. MCP registry: `io.github.youcisla/youcisla-swarm`. The last
  version of `agent-foundry-runtime` installs the new package and keeps the old
  commands and `import agent_foundry` working until at least 2027-06-30.
- Added: `workflow` runs several steps as one job with limits on calls, cost and
  time. A stopped job continues with `workflow resume`, and a call that may
  already be paid for is never repeated without your permission.
- Added: `plan --explain` shows the kind, size and risk of a task.
  `plan --compose` picks the smallest set of skills that fits a token limit.
- Added: `[scope]` in `config.toml` limits models, skills, daily cost, hourly
  calls, writable folders and hosts. `audit verify` checks a signed log.
- Added: optional project memory. Notes expire and are used only after you
  approve them.
- Added: skills from your own folder or from the project, with a fixed order and
  a list of skills a project cannot replace. `layers` shows the result.
- Added: `repo-map`, `overhead`, `hosts` and `trace`.
- Added: `compare` tests a changed skill against the current one and answers
  ACCEPT, REJECT or INCONCLUSIVE.
- Changed: routing stays silent more often when no skill covers the prompt.
- Fixed: the cost of judge calls inside a loop is recorded.
- Added: the runtime works with the provider you already use. With no model
  configured it follows the model and endpoint Claude Code is set to use, such
  as DeepSeek. `docs/models.md` lists the setup for each provider.
- Fixed: a config file written by 0.1 no longer pins a retired Claude model.
- Fixed: replies from a gateway that reports another model name are priced.
  When no price is known the cost is `unknown` instead of a reported zero.
- Added: `eval --price` for models without a list price. Local models can run
  under a spending cap. Results record who answered and through which host.
- Fixed: a model name without a provider, and a reply cut off before any answer,
  give an error that says what to change.
- Changed: `doctor` checks the credential of the configured provider and no
  longer fails when it is missing, because skills do not need one. It does fail
  when the installed packages do not match this version; `eval` refuses to start.
- Changed: the bundled agents use your session's model (`inherit`) instead of
  `opus`, and the OpenCode example no longer names Claude models.

## 0.7.1 - 2026-12-23

- Fixed: failed model calls are retried. The library that does this needs
  `tenacity`, which was never installed, so one temporary provider error failed
  the call and hid the real message, including a missing API key.
- Added: `eval --skills-dir` tests the skills in a directory without installing
  or indexing them first.
- Fixed: `eval` reports provider errors, tries a failed call once more, and
  stops a run that can no longer be valid instead of blaming the spending cap.
  A missing index is a normal error message, not a traceback.
- Fixed: the release workflow waits for npm to list a new version, no longer
  corrupts the GitHub Packages settings, recognises its MCP Registry entry, and
  can resume a release that was only partly published.

## 0.7.0 - 2026-12-23

- Fixed: the runtime index now includes skills the installer linked. Before,
  a normal Linux or macOS install indexed no real skills.
- Fixed: package metadata, install links and the release guide name the renamed
  repository, `youcisla/Youcisla-Swarm`. npm rejects a trusted publish when
  they differ. A new `identity` gate keeps the old name out.
- Fixed: the release workflow. The dry run installs what its artifact check
  needs, and a version bump refreshes the generated files its gates compare.
- Fixed: commands that start the daemon on demand passed `--config` in the
  wrong place, so the daemon never started.
- Fixed: running the installer through npx copies skills instead of linking
  into a cache that npx later deletes. Re-running it repairs dead links.
- Added: `eval` options `--repeats`, `--max-cost-usd`, `--save-outputs` and
  `--estimate`; task-level statistics with a verdict per skill; verifiers
  `all`, `any`, `not`, `max_words` and `json_schema`; and a 40-task
  behavioural set in `evals/behaviour/`.
- Fixed: skill evidence records now read the artifact `eval` writes. The formats
  differed, so a real run could never count.
- Changed: the router scores prompts by lexical relevance to each skill's name,
  description and body instead of counting shared words, and returns no skill
  when the evidence is weak. It picks the right skill first more often and
  skips unrelated prompts more often, but also returns nothing for more
  loosely worded requests. Measurements are in `docs/testing.md`.
- Fixed: a loop's cost now includes the optional LLM rerank call.
- Fixed: `/loop/resume` now counts against `daemon_max_concurrency`.
- Security: the shell policy check parses arguments. It now asks before
  `curl ... | bash`, `rm -r -f`, `git push origin +main`, `find -delete`, reads
  of common credential files, and the same commands run through `sudo` or
  `sh -c`. It remains advisory, not a sandbox.
- Changed: mentioning "developer mode" no longer counts as prompt injection on
  its own; an instruction to act in it still does.
- Security: `litellm` pin moved to 1.106.12, which allows the patched
  `filelock`.

## 0.6.0 — 2026-10-24

Evidence and cache-integrity release. All changes are additive; both new
feature flags default off.

- Deterministic trace identity: `trace_digest` over canonical messages, model
  chain, seed, temperature, schema, skill hash, runtime version, and output.
  Request metadata and run config are stored beside it.
- Prompt snapshots: byte-exact fixtures for a real skill, the fallback, and a
  schema-augmented request.
- Judge integrity: `judge_status` distinguishes `ok`, `unparseable`,
  `call_failed`, and `timeout`; judge timeout and transport retry; balanced
  JSON extraction; re-score stored output with `agent-foundry rejudge`.
- Schema versioning: `schema_meta` records a monotonic version; migrations are
  numbered; a future version refuses to open; only duplicate-column errors are
  ignored on replay.
- Full-output spill: the inline preview stays bounded, the full text is stored
  in a private artifact and referenced by `output_ref`.
- Context compaction: resume keeps the newest turns under
  `max_history_tokens` and reports `compacted_turns`.
- Engram routing: Unicode normalization, ordered trigrams, three hash heads
  matched two-of-three, a sample floor for project rows, and a gate score.
- Skill weights: per-axis sums over real denominators; feedback is weighted by
  feedback rows only.
- Model capabilities: context window, system-prompt support, temperature, and
  stop tokens; preflight rejects over-context requests.
- Perf stats in SQLite: success/failure latency split, load buckets, prompt and
  cached token means; `scripts/foundry-bench.py` gates regressions on ratio
  and absolute delta.
- Retention: `agent-foundry prune` with dry run and confirmation; stale
  `running` sessions repaired at daemon start.
- Two new core skills: `cache-identity` and `judge-integrity` (catalog 39 → 41).
- Capability boundary published in the README.

### Portable governance

Portable governance changes included in 0.6.0.

- Skill attestation: `agent-foundry attest` writes a signed manifest v2 with a
  per-file SHA-256 and a frontmatter digest for every skill. `agent-foundry
  verify` checks the manifest, HMAC signature, and file hashes; `--strict`
  fails on mismatches, missing files, or unsigned entries. The signing key
  lives at `~/.config/agent-foundry/attest.key` with mode `0600`.
  `attest_strict` in config enforces verification before every execution.
- Policy gate: `agent-foundry gate` and the `check_action` MCP tool classify
  shell, file-write, text, and network actions as `allow`, `confirm`, or
  `deny`, with a SHA-256 decision receipt. Execution checks inbound prompts and
  outbound text when `policy_mode` is `warn` or `enforce`. The gate is a
  deterministic classifier, not a sandbox.
- Scoped instincts: observations are stored without prompts (hash only) and
  learned as project- or global-scope instincts with a Beta posterior
  confidence. `learn --scope` and `instincts --explain` expose the evidence;
  `instincts --proposals` writes review-only skill proposals outside the repo.
- MCP server now exposes ten tools: `plan`, `execute`, `list_skills`,
  `search_skills`, `get_skill`, `verify_skills`, `check_action`,
  `runtime_status`, `execution_history`, and `list_models`. Each tool carries
  standard MCP annotations (`readOnlyHint`, `destructiveHint`,
  `idempotentHint`, `openWorldHint`).
- Model catalog: `claude-fable-5-1`, `claude-opus-5-5`, `claude-sonnet-5-5`,
  and `claude-haiku-5-5`, with the `fable`, `opus`, `sonnet`, and `haiku`
  aliases. `claude-sonnet-5-5` is the new default; the stale
  `claude-3-7-sonnet-20250219` default is gone.
- Fallback routing: `fallback_llms` in config, `fallback_models` per request,
  and a bounded chain that retries the primary, then walks fallbacks once.
  Auth errors stop the chain. Responses report the model that answered.
- Structured output: `output_schema` on execute requests. The executor parses
  JSON (tolerating fences), validates type, required fields, properties, and
  items, allows one repair attempt, and fails closed with `schema_valid=false`.
- Execution history: `list_executions` and the `execution_history` MCP tool
  return bounded metadata without full output bodies.
- Four new original skills: `structured-output-contract`,
  `fallback-model-routing`, `budget-guard`, and `execution-observability`.
  The catalog now ships 39 skills (29 core, 10 optional).
- CLI grows to 22 commands with `attest`, `verify`, and `gate`.
- Attestation fails closed: `attest_strict` without a manifest is an error,
  and daemon `/execute` now propagates `policy_mode` and attestation settings.
- Knowledge graph regenerated from the current tree: 911 nodes, 1,860
  edges, 71 communities. The site, architecture page, and embedded file
  browser reflect the new graph and the 22-command / 10-tool surface.
- Security: pin `litellm==1.106.2`. LiteLLM 1.107.0 was compromised on
  2026-10-21; 1.106.2 is the version named safe in the incident reporting.
  The previous `>=1.40` range accepted the compromised 1.82.7 and 1.82.8
  releases in March 2026 and would have accepted 1.107.0 while it was live.
  Review the next LiteLLM release before widening the pin.
- Release automation: one tag-or-dispatch workflow publishes public npm,
  GitHub Packages, PyPI, the MCP Registry, and a GitHub Release. npm and PyPI
  use OIDC trusted publishing; no long-lived registry tokens. Release archives
  carry SHA-256 checksums.
- Discoverability: static catalog fallback, canonical and social metadata,
  JSON-LD, `robots.txt`, `sitemap.xml`, `llms.txt`, and package metadata for
  npm and PyPI.
- Text integrity: repair legacy mojibake, preserve full multiline frontmatter
  descriptions, mark compact skill-index truncation with `…`, and add
  `hooks/skill-index-full.txt`.
- Runtime floor: Node `>=22.14`; Python `>=3.10,<3.15` while LiteLLM requires
  the Python ceiling.
- Executions now log `cost_usd` on success and record an observation for both
  success and error outcomes.

## 0.5.0 - 2026-10-18

UI, distribution, and architecture release.

- Site refresh: all 14 harness adapters marked tested, current graph counts
  (766 nodes, 1,394 edges, 75 communities), a full 19-command surface, and
  npm / PyPI / MCP install tabs.
- New interactive architecture page (`/architecture`) generated with Archify:
  distribution channels, local runtime, skill/agent/graph data, and SQLite.
- PyPI documented everywhere: `pip install agent-foundry-runtime` and
  `uvx agent-foundry-runtime mcp`.
- Graph regenerated from the current repository; god-node and architecture
  diagrams updated to the new degrees and distribution nodes.
- Adapter status is uniform: every target passes the installer + indexer smoke
  test; Claude Code, Hermes, and OpenClaw are live-verified.

## 0.4.3 - 2026-10-18

Harness portability release.

- The installer now links each of the 39 skills as a direct child of the
  harness's documented skills root. The previous nested
  `skills/agent-foundry/core/...` layout was invisible to Claude Code and most
  other harnesses.
- Corrected roots: Codex `~/.agents/skills`, Cursor `~/.cursor/skills`, Gemini
  `~/.gemini/skills` plus a real `gemini-extension.json`, Antigravity App/IDE and
  CLI roots, Kimi `~/.kimi-code/skills`, Hermes `~/.hermes/skills`, Zed
  `~/.agents/skills`, CodeBuddy/JoyCode/Qwen/OpenClaw per-skill installs.
- The installer records managed skills in `.agent-foundry-installed.json`; it
  refreshes only its own entries, removes stale ones, and never deletes
  user-authored skills. `--copy` selects a portable copy instead of links.
- Windows uses directory junctions, so linking no longer needs admin rights.
- `agent_foundry/config.py` now defaults `skills_dir` to the dedicated
  `~/.config/agent-foundry/skills` index root, so CLI routing does not rank
  third-party harness skills.
- Claude plugin manifest declares `./skills/core` and `./skills/optional`.
- Added `docs/harness-compatibility.md` with the path matrix and dos/don'ts,
  root `AGENTS.md` as the canonical cross-tool instruction file, and
  `scripts/test-install.js` to verify every target in CI.

## 0.4.2 - 2026-10-17

Packaging release for PyPI and the MCP registry.

- PyPI distribution is `agent-foundry-runtime` (the name `agent-foundry` is blocked by PyPI's similarity rule). Adds an `agent-foundry-runtime` console-script alias so `uvx agent-foundry-runtime mcp` works.
- MCP `serverInfo.version` and the FastAPI version now derive from `agent_foundry.__version__`; `sync-version.py` keeps it aligned.
- `server.json` updated for `agent-foundry-runtime`; registry listing `io.github.youcisla/agent-foundry@0.4.2`.

## 0.4.0 - 2026-10-17

The evidence and distribution release. Fixes a catalog bug that silently dropped four skills and a planner bug that broke `plan()` outright, adds an MCP server, learned routing weights, reliable execution, paired evaluation, and a session-start bootstrap.

**Added**

- `agent-foundry mcp`: MCP stdio server exposing `plan`, `execute`, `list_skills`, and `get_skill`. No new dependencies.
- `agent-foundry resume <session_id> "<prompt>"` and `agent-foundry session <id>`: multi-turn loop sessions, persisted in SQLite; daemon routes `POST /loop/resume` and `GET /loop/{id}`.
- `agent-foundry browse`: terminal catalog browser with `--search` and `--read`.
- `agent-foundry eval`: paired evaluation (same task with and without a skill) with a deterministic verifier and skill-lift reporting.
- SessionStart bootstrap hook (`hooks/hooks.json`, `hooks/session-start.sh`) injecting a ~733-token skill index, opt-out via `AGENT_FOUNDRY_NO_BOOTSTRAP=1`.
- Codex and Cursor plugin manifests alongside the Claude Code manifest.
- `mcpName` in `package.json` and `server.json` for official MCP registry publication; `scripts/publish-mcp.sh` validates versions and publishes.
- CI workflow: version drift check, generated-artifact check, unit tests.
- `scripts/sync-version.py`, `scripts/gen-site-data.py`, `scripts/gen-skill-index.py`.

**Changed**

- Planner: keyword-overlap fallback when triggers miss, learned skill weights from judge scores, two-hop graph boost, cached graph adjacency, optional semantic fallback (`[semantic]` extra), optional LLM rerank of the top candidates (`planner.rerank_enabled`).
- Graph path input is restricted to JSON files inside the repo or working directory.
- Executor: timeout, max-token cap, retries, cost reporting, full output stored in the log DB (display truncation only), skill integrity verification via SHA-256.
- Loop uses the shared completion path instead of duplicating LiteLLM logic.
- Version is now 0.4.0 across every manifest; `sync-version.py --check` enforces it.

**Fixed**

- Inline YAML lists (`tags: [a, b]`) were parsed as strings, silently dropping four optional skills from the index. The catalog now indexes all 35.
- `PlanRequest` lacked `graph_path`, so `plan()` and the `/plan` endpoint raised `AttributeError`.
- Trigger derivation produced malformed regexes containing quote characters and literal `\s`, so most prompts matched nothing.
- `agent-foundry status` referenced a nonexistent `cfg.log_path`.
- Hosted site no longer opens an SSE connection to `127.0.0.1:8765` (the production console `ERR_CONNECTION_REFUSED`).
- Site counts (skills, agents, CLI commands, endpoints, graph nodes/edges/communities) now match generated data; testimonials with no source were removed.
- Accessibility: contrast tokens raised to WCAG AA, `<main>` landmark added, inline links underlined.
- Graph page header statistics now populate instead of showing placeholders; initial view fits hub nodes so labels are readable.


## 0.3.2 - 2026-07-21

Maintenance release after the npm packaging cycle.

**Changed**

- Moved the npm-publish skills under `docs/` so they stay private and are not shipped to the npm tarball.
- Reconciled version strings across `pyproject.toml`, `package.json`, and the README badge (all now read 0.3.2).
- Humanizer pass on docs and manifests: removed em-dash usage and other AI-writing patterns from README, INSTALL, CHANGELOG, and `pyproject.toml`.

## 0.3.1 - 2026-07-21

Patch release for the npm install path.

**Fixed**

- Install tabs on the web app threw `ReferenceError: counts is not defined` (a scope bug in the adapter-strip renderer). The stat counters and adapter strip are now fully driven by the live `AFStore` feed.
- Hero stats and adapter strip no longer carry stale hardcoded values.

## 0.3.0 - 2026-07-20

The routing and packaging release. Adds O(1) prompt routing, a third agent, a published npm package, and cross-platform install.

**Added**

- **`engram-routing`** skill: Engram-style conditional memory. N-gram keyed lookup table gives O(1) prompt matching instead of a linear scan over the skill index. Backed by SQLite, so hot prompts plan and execute in microseconds once the pattern is recognized.
- **`af-orchestrator`** agent: dispatches subtasks to specialized agents and skills, then merges the results. Joins `af-planner` and `af-critic` as the third agent role.
- **npm package** `@youcisla/agent-foundry`. Published with a cross-platform `scripts/install.js` Node entry point (Node 18+, zero runtime dependencies). Thin `.sh` / `.bat` / `.ps1` wrappers delegate to it.
- **Cross-platform install**: Windows support via `install.ps1` and `install.bat`, both routing through `install.js`. Symlink, then hard-link, then recursive copy fallback chain (the ECC pattern).
- **13 harness adapters** in `install.js`: Claude Code, Codex, Hermes (tested end-to-end), plus Cursor, Gemini CLI, OpenCode, Antigravity, Codebuddy, JoyCode, Qwen, Kimi, OpenClaw, Zed (beta or coming-soon). Each has a `--harness=NAME` install path and a `--list` discovery command.
- GitHub Action for npm publish automation on tag push.

**Changed**

- Renamed the npm package to `@youcisla/agent-foundry` after an npm name conflict on the unscoped handle.
- `.npmignore` and `package.json` `files[]` now exclude `__pycache__` and `.pyc` from the tarball.
- Vercel `installCommand` skips npm install (this repo has no npm runtime dependencies).

**Fixed**

- Claude Code venv activation error on Windows caused by PowerShell execution policy.

---

## 0.2.0 - 2026-07-20

Structure to support agents, quality evaluation, and multiple harnesses. Tracked in `docs/launch-plan.md`.

**Added**

- **`agents/`**: the agent layer (roles the orchestrator can dispatch), distinct from skills (disciplines the model applies):
  - `af-planner` decomposes a request into an ordered plan naming skills/agents. Returns JSON.
  - `af-critic` is the judge. Scores a completed output on correctness, slop, and scope. Returns JSON.
- **`agent_foundry/judge.py`** plus the `--judge` flag on `run`, `LoopRequest.judge` / `LoopResponse.judge_score`, and judge columns in the SQLite `executions` table.
- **`scripts/foundry-eval.py`**: the static quality gate (trigger phrase, body size, tool-vocabulary/action-verb check, anti-patterns section, verification checklist, `references/` split, agent-name uniqueness). Replaces `validate.sh` as the CI gate.
- **`docs/architecture.md`**: the skill-vs-agent taxonomy.
- **`docs/authoring.md`**: portability rules (action verbs over tool names, 8 KB / 150 lines max, exactly one `Use when...` trigger, plugin-scoped agent names).
- **`hooks/session-end.sh`**: real distillation via the daemon when reachable, fillable placeholder otherwise.
- **`.gitattributes`**: enforces LF line endings so shell scripts run under `curl | bash` on macOS/Linux.

**Changed**

- Every skill now carries a single `author: Agent Foundry Contributors` field. Original-authorship attestation lives in `AUTHORSHIP.md`; the skill manifest schema requires `author`.
- Normalized all shell/Python line endings to LF (shell scripts were silently broken on Linux).
- Author strings unified across the catalog.

**Also added this cycle**

- Lifecycle CLI: `agent-foundry doctor` (health-check config/index/daemon/API key), `status` (routing accuracy, fallback rate, average cost), `consult` (recommend skills for a need).
- Selective install profiles: `AF_PROFILE=minimal|core|full ./install.sh`.

**Not yet implemented (planned)**

- Multi-harness adapter framework (Codex, Gemini, OpenCode, ...). Shipped in 0.3.0.

---

## 0.1.0 - 2026-07-20

Public launch (Option C: plan, execute, return).

A working Python package that orchestrates 30 skills via a FastAPI daemon. A thin Claude Code plugin (`claude_code_plugin.json`) exposes `/plan` and `/af` slash commands that POST to the daemon.

**Package** (`agent-foundry`, `pip install -e .`):

- CLI: `init`, `index`, `cost-report`, `plan`, `execute`, `run`, `serve` (Click).
- `~/.config/agent-foundry/config.toml` with `[core]` and `[planner]` sections. Scoring weights are tunable without code edits.
- Pydantic data models. LiteLLM as the unified client (any model). Pure-Python YAML frontmatter parser (no PyYAML dependency).

**Daemon**: `/health`, `/index`, `/plan`, `/execute`, `/loop`:

- Lazy-started by the CLI (no systemd, no launchd).
- In-memory index cache with configurable TTL (default 60s).
- Token-budget guard returns `requires_confirmation`, the CLI prompts `y/n`, then re-sends with `force=true`. Zero tokens spent on a decline.
- Virtual `generic-reasoning` fallback skill runs when nothing matches (configurable system prompt).

**Logging**: SQLite at `~/.config/agent-foundry/executions.db` with `planner_score` and `was_fallback` columns for accuracy analysis.

**Skill catalog: 30 skills (all original disciplines).**

24 core (`skills/core/`): `prompt-discipline`, `context-optimization`, `anti-slop`, `plan-before-code`, `plan-then-act`, `constraint-then-solve`, `quality-protocol`, `verify-first`, `re-verify-findings`, `measure-first`, `bottleneck-gating`, `pushback-when-wrong`, `read-before-build`, `show-your-work`, `landscape-first`, `session-closeout`, `session-distill`, `knowledge-extract`, `api-design`, `cron-troubleshoot`, `e2e-test-strategy`, `feedback-loop`, `workflow-decompose`, `automation-pick`.

6 optional (`skills/optional/`): `design-language`, `chrome-devtools-mcp-bridge`, `persistent-memory`, `token-compression`, `funnel-pr-guard`, `sql-migration-trio`.

**Workflow runbooks (4 in `workflows/`)**: copy-and-adapt guides, not auto-triggering skills: `ci-cd-vercel`, `e2e-on-pr`, `release-train`, `session-to-skill`.

**Hooks / scripts**: `session-closeout.sh`, `session-end.sh`; `install.sh`, `validate.sh`.
