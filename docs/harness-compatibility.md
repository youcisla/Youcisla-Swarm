# Harness compatibility

Verified against vendor documentation on 2026-10-18. Youcisla Swarm ships one
canonical skill set; adapters only translate discovery paths.

Last verified: 2026-10-25 with `node scripts/test-install.js` (layout matrix for
all 14 targets) and `python scripts/smoke-test.py <root>` for claude-code,
codex and cursor (real indexer run).

The skill installer (`youcisla-swarm-install`, Node 22.14+) never installs the
Python runtime. Install it separately with `pip install youcisla-swarm`;
runtime commands use the `youcisla-swarm` command. The old command names from
before 0.8 work until at least 2027-06-30.

`youcisla-swarm hosts` prints which files the installer writes for each tool.
`hosts --versions` adds the version on this computer and the version that was
seen loading the skills, from the [table below](#loading-in-the-real-tools).
`youcisla-swarm setup` looks for skills with the same name from other sources.

## Discovery matrix

| Harness | Global skills root | Project skills root | Instructions | Other |
| --- | --- | --- | --- | --- |
| Claude Code | `~/.claude/skills/` | `.claude/skills/` | `CLAUDE.md`, `AGENTS.md` | Plugin: `.claude-plugin/plugin.json` with a `skills` path list |
| Codex CLI | `~/.agents/skills/` | `.agents/skills/` at any repo level | `~/.codex/AGENTS.md`, repo `AGENTS.md` | `~/.codex/config.toml`; symlinked skill folders supported |
| Cursor | `~/.cursor/skills/`, `~/.agents/skills/` | `.cursor/skills/`, `.agents/skills/` | `AGENTS.md`; `.cursor/rules/*.mdc` | Global file rules `~/.cursor/rules/`; commands `.cursor/commands/` |
| Gemini CLI | `~/.gemini/skills/`, `~/.agents/skills/` | `.gemini/skills/`, `.agents/skills/` | `GEMINI.md` | Extension: added with `gemini extensions install <folder>` |
| Antigravity App / IDE / CLI | `~/.gemini/config/skills/` | `.agents/skills/` | `~/.gemini/AGENTS.md`, `.agents/rules/*.md` | Legacy `.agent/skills/` read-only |
| OpenCode | `~/.config/opencode/skills/`, `~/.agents/skills/`, `~/.claude/skills/` | `.opencode/skills/`, `.agents/skills/`, `.claude/skills/` | `AGENTS.md`, configured `instructions` | Config `~/.config/opencode/opencode.json` |
| Hermes | `~/.hermes/skills/` (category folders) | `.hermes/skills/`, `.agents/skills/` | `AGENTS.md` | Extra roots via `skills.external_dirs` |
| Kimi CLI | `~/.kimi-code/skills/`, `~/.agents/skills/` | `.kimi-code/skills/`, `.agents/skills/` | `AGENTS.md` | Legacy `~/.kimi/skills/`, `~/.claude/skills/`, `~/.codex/skills/` |
| Qwen Code | `~/.qwen/skills/` | `.qwen/skills/` | `QWEN.md`, `AGENTS.md` | Commands in `.qwen/commands/` |
| OpenClaw | `~/.agents/skills/`, `~/.openclaw/skills/` | `skills/`, `.agents/skills/` | `AGENTS.md` | Grouped skills scanned recursively (max depth 6) |
| CodeBuddy | `~/.codebuddy/skills/` | `.codebuddy/skills/` | `AGENTS.md` | Commands `~/.codebuddy/commands/`; files in `.codebuddy/rules/` |
| JoyCode | `~/.joycode/skills/` | `.joycode/skills/` | `.joycode/rules/` | Commands `.joycode/commands/` |
| Zed | `~/.agents/skills/` | `.agents/skills/` | `~/.config/zed/AGENTS.md` (Windows `%APPDATA%\Zed\AGENTS.md`) | Project instructions: `.rules`, `AGENTS.md`, etc. |

## Instruction-only harnesses

Some tools (Windsurf, Cline, Copilot, Aider, Continue) consume rules or
`AGENTS.md` but have no skill loader. Do not invent a skills root for them:
point their native rule file at this repo's `AGENTS.md`, or copy the relevant
block into `.windsurfrules`, `.clinerules`, `.github/copilot-instructions.md`,
or the tool's documented rule directory. Skills remain available through the
CLI (`youcisla-swarm run`) and MCP, even when the harness cannot load
them natively.

## Dos

1. **Install direct children by default.** Every skill goes to
   `<root>/<skill>/SKILL.md`. The repo's `core/` and `optional/` grouping is an
   authoring detail, not an install layout. The only exceptions are harnesses
   that define category folders themselves (Hermes and OpenClaw); those adapters
   group under `youcisla-swarm/` inside the harness's own root.
2. **Use the shared root when possible.** `~/.agents/skills/` is read by
   Codex, Cursor, Gemini CLI, Kimi, Zed, OpenCode, OpenClaw, jcode, and Hermes
   (when configured), so one install reaches many harnesses.
3. **Prefer links.** Directory symlinks stay current; on Windows use
   junctions, which do not need administrator rights. Offer `--copy` for
   portable installs.
4. **Record what you installed.** `.youcisla-swarm-installed.json` lets a
   re-run refresh its own entries and delete only skills that disappeared
   upstream. `--uninstall` and `--rollback` read it too. Which tools share a
   folder is in `~/.config/youcisla-swarm/install-state.json`.
5. **Preserve user files.** Copy global instructions only when the target does
   not exist; print a merge command otherwise. Never overwrite
   `config.toml`, `opencode.json`, or user rules.
6. **Put `name` and `description` in frontmatter.** Names must be lowercase
   alphanumerics with single hyphens, and should match the folder name.
7. **Keep one canonical instruction file.** Repo `AGENTS.md` is the source;
   harness files (`GEMINI.md`, `QWEN.md`, rules) should be thin pointers.
8. **Verify with the harness's own command** after install (`/skills`,
   `/extensions list`, `codex`, `hermes skills list`, Zed's Skills panel).

## Don'ts

1. **Don't nest a parent skill folder.** Most harnesses scan one level only.
   A `~/.claude/skills/youcisla-swarm/core/api-design/SKILL.md` layout is
   invisible. Do not add a grouping layer on a harness that expects direct
   children; only Hermes and OpenClaw define category folders themselves.
2. **Don't assume plugin format portability.** Claude plugins, Gemini
   extensions, Codex plugins, and OpenCode configs are different formats.
3. **Don't copy a repo's `.codex/`, `.gemini/`, or `.opencode/` directory into
   a config path and call it installed.** Those directories are not loaded
   from arbitrary locations; the skill folders and manifest files must land in
   the documented discovery roots.
4. **Don't install legacy Antigravity workflows.** They are deprecated in
   favor of skills; migrate standalone workflow `.md` files to
   `SKILL.md` bundles.
5. **Don't duplicate divergent rules.** Two copies of the same policy drift.
   Point adapters at one source.
6. **Don't claim a harness is tested without running the smoke test.**
   Vendor docs and path checks alone do not prove the install lands.
7. **Don't write global instructions silently.** A user's `AGENTS.md` may
   contain personal policy.
8. **Don't use `.agent/skills/` for new installs.** It is a legacy
   Antigravity alias; use `.agents/skills/`.

## Adapter status

Two claims are kept separate because two different tests back them.

| Status | What is executed |
| --- | --- |
| `tested` | `scripts/test-install.js` installs the target into a throwaway home and asserts the documented root holds 54 managed skills with a valid v3 manifest. For claude-code, codex and cursor it also runs the real Python indexer (`scripts/smoke-test.py`) and asserts the installed root indexes to 41 + 1 fallback skills. A deliberately malformed installed `SKILL.md` must make that smoke fail. |
| `coming-soon` | No adapter; the target does not expose a stable discovery path. |

All 14 adapters are `tested` in the first sense. The indexer smoke runs for the
three representative roots on Linux and Windows CI (and locally when a Python
interpreter with the package dependencies is available); the remaining targets
are layout-tested only. `scripts/smoke-test.py` can be pointed at any installed root to
reproduce the indexer part.

### Loading in the real tools

Checked by hand on Linux on 2026-12-23. Each tool ran after a fresh install and
listed every skill itself (41 then), or put them in the request it builds for the model.
No model was called. This does not show that a model picks the right skill.
macOS was not checked, and Windows only for Antigravity: its `agy acp` server announced
the skills when a session opened.

| Tool | Version | Skills listed |
| --- | --- | --- |
| Claude Code (user and project) | 2.1.357 | 41 |
| Codex CLI | 0.180.0 | 41 |
| Gemini CLI | 0.74.1 | 41 |
| OpenCode | 1.19.6 | 41 |
| Hermes | 0.19.0 | 41 |
| OpenClaw | 2026.9.2 | 41 |
| Qwen Code | 0.31.0 | 41 |
| Kimi Code | 2.9.1 | 41 |
| CodeBuddy Code | 2.191.6 | 41 |
| Antigravity CLI | 1.5.26 | 41, on Windows on 2026-12-25 |
| Cursor, JoyCode, Zed | | Not checked: they need an account or a desktop |
