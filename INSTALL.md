# Install

Youcisla Swarm has two independent installs. Install one or both, in any order:
the **runtime** (Python CLI, daemon, MCP server) and the **skill content**
(the skill folders and the index the runtime routes over). Installing one does
not install the other.

| Install | Provides | Requires | Command |
| --- | --- | --- | --- |
| Runtime | CLI, local daemon, MCP stdio server | Python 3.10-3.14 | `pip install youcisla-swarm` |
| Content | 42 skill folders for your harness plus the CLI index | Node 22.14+ | `youcisla-swarm-install` |

A content-only install never runs Python. The Python package is deliberately
content-free: after a bare `pip install`, `init` writes config and an index
whose only entry is the virtual fallback and says so, `doctor` reports the
content check as failed, and `plan` refuses with exit code 5 naming the
installer command. Both installs can coexist because they expose different
command names, so PATH order does not matter.

Last verified: 2026-10-25 against the repository gates (`python scripts/check.py --fast`).

## Skills install (Node 22.14+)

macOS / Linux / Git Bash:

```bash
curl -fsSL https://raw.githubusercontent.com/youcisla/Youcisla-Swarm/main/install.sh | bash
```

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/youcisla/Youcisla-Swarm/main/scripts/install.ps1 | iex
```

Or run the installer from npm without a global install (any OS). The explicit
`--package` plus bin form selects the Node installer even when the Python
package is also installed:

```bash
npx --yes --package @youcisla/youcisla-swarm youcisla-swarm-install
npx --yes --package @youcisla/youcisla-swarm youcisla-swarm-install --list
npx --yes --package @youcisla/youcisla-swarm youcisla-swarm-install --harness=codex --dry-run
```

Run this way, the installer copies the skills instead of linking them, because
npx deletes its package cache later. Re-run the command to update.

A global install exposes the same bin:

```bash
npm install -g @youcisla/youcisla-swarm
youcisla-swarm-install --list
```

Every harness gets each skill as a direct child of its real discovery root.
Hermes and OpenClaw are the two documented exceptions: those harnesses define
category folders themselves, so the installer groups their skills under
`youcisla-swarm/` inside their own root (see the table above). See
[docs/harness-compatibility.md](docs/harness-compatibility.md) for the path
matrix and the dos and don'ts.

## Runtime install (Python 3.10-3.14, no Node)

```bash
pip install youcisla-swarm
youcisla-swarm init      # writes config.toml and the first skill index
youcisla-swarm doctor
uvx youcisla-swarm mcp   # MCP stdio server, no install needed
```

This install is runtime only; it ships no skill content. The first `init`
therefore reports `0 real skills` and `plan` refuses (exit code 5) until
content is installed. Add the content with the Node lane above, then rebuild
the runtime index:

```bash
youcisla-swarm-install
youcisla-swarm index      # now indexes the installed skills
youcisla-swarm doctor     # content check passes
```

`youcisla-swarm serve` creates the daemon bearer token at
`~/.config/youcisla-swarm/daemon.token`. Then set an API key:

```bash
export ANTHROPIC_API_KEY=sk-...   # macOS / Linux
$env:ANTHROPIC_API_KEY="sk-..."   # Windows PowerShell
```

## Coming from Agent Foundry

Agent Foundry became Youcisla Swarm in 0.8, and the packages got new names.
Remove the old ones first, then install the new ones:

```bash
npm uninstall -g @youcisla/agent-foundry   # only if you installed it globally
npm install -g @youcisla/youcisla-swarm
youcisla-swarm-install

pip uninstall agent-foundry-runtime
pip install youcisla-swarm

youcisla-swarm migrate --dry-run   # shows the steps
youcisla-swarm migrate
```

`migrate` moves `~/.config/agent-foundry` to `~/.config/youcisla-swarm` and
rebuilds the skill index. Until you run it, the old folder keeps being used, and
so do environment variables that start with `AGENT_FOUNDRY_`.

Do your scripts still use `agent-foundry` or `import agent_foundry`? Then run
`pip install -U agent-foundry-runtime` instead. Its last version installs
`youcisla-swarm` and keeps the old names working until at least 2027-06-30. The
full list is in [docs/identity-migration.md](docs/identity-migration.md).

## Harness install

`scripts/install.js` writes each skill as a direct child of the harness's
documented discovery root. It records what it installed in
`.youcisla-swarm-installed.json` and never deletes user-authored skills.

```bash
npx --yes --package @youcisla/youcisla-swarm youcisla-swarm-install --list
npx --yes --package @youcisla/youcisla-swarm youcisla-swarm-install --harness=codex --dry-run
npx --yes --package @youcisla/youcisla-swarm youcisla-swarm-install --harness=codex
npx --yes --package @youcisla/youcisla-swarm youcisla-swarm-install --harness=cursor --copy
npx --yes --package @youcisla/youcisla-swarm youcisla-swarm-install --all   # every tool found
```

| Target | Skill root |
| --- | --- |
| `claude-code` | `~/.claude/skills/` |
| `claude-project` | `<project>/.claude/skills/` |
| `codex` | `~/.agents/skills/` |
| `cursor` | `~/.cursor/skills/` |
| `hermes` | `~/.hermes/skills/youcisla-swarm/` |
| `gemini-cli` | `~/.gemini/skills/`; instructions with `gemini extensions install` |
| `opencode` | `~/.config/opencode/skills/` |
| `antigravity` | `~/.gemini/config/skills/`, `~/.agents/skills/` |
| `codebuddy` | `~/.codebuddy/skills/` |
| `joycode` | `~/.joycode/skills/` |
| `qwen` | `~/.qwen/skills/` |
| `kimi` | `~/.kimi-code/skills/` + `~/.agents/skills/` |
| `openclaw` | `~/.openclaw/skills/youcisla-swarm/` + `~/.agents/skills/` |
| `zed` | `~/.agents/skills/` |

Every run also refreshes `~/.config/youcisla-swarm/skills/`, the dedicated root
the CLI indexer ranks. Keeping it separate prevents `youcisla-swarm plan`
from matching unrelated skills installed by other packages.

## Manual install

Runtime only (no Node):

```bash
pip install youcisla-swarm
youcisla-swarm init
```

Skills only (no Python), from a checkout:

```bash
git clone https://github.com/youcisla/Youcisla-Swarm.git ~/.youcisla-swarm
cd ~/.youcisla-swarm
node scripts/install.js --harness=claude-code
```

Claude Code: one link per skill, directly under the skills root:

```bash
mkdir -p ~/.claude/skills
for d in "$PWD"/skills/*/*; do
  [ -f "$d/SKILL.md" ] && ln -s "$d" "$HOME/.claude/skills/$(basename "$d")"
done
```

Cross-tool root read by Codex, Zed, Gemini, Kimi, and others:

```bash
mkdir -p ~/.agents/skills
for d in "$PWD"/skills/*/*; do
  [ -f "$d/SKILL.md" ] && ln -s "$d" "$HOME/.agents/skills/$(basename "$d")"
done
```

## Use it

In Claude Code:

```text
/plan "audit this API"          # rank the skills that match
/af   "build a react component" # plan + execute the top skill
```

Or from the CLI (Python runtime):

```bash
youcisla-swarm plan "kill generic AI slop"
youcisla-swarm run  "refactor the API design"
youcisla-swarm doctor            # health-check config, index, daemon, API key
youcisla-swarm --help
```

## Verify the install

```bash
youcisla-swarm doctor        # config / index / daemon / API key
python scripts/check.py --fast      # docs, catalog, content and version gates
```

## See what is installed

```bash
youcisla-swarm setup                       # tools, clashes, switches, next step
youcisla-swarm setup --mode assisted       # the runtime never calls a model
youcisla-swarm setup --mode managed        # it may again, within your limits
youcisla-swarm hosts --versions            # versions of the tools on this computer
npx --yes --package @youcisla/youcisla-swarm youcisla-swarm-install --status   # without Python
```

`setup` reports a skill that a tool also finds elsewhere with another text, and
a Claude Code plugin that brings the same skills a second time.

## Go back one version

```bash
npx --yes --package @youcisla/youcisla-swarm youcisla-swarm-install --rollback
```

An update keeps the skills it replaces, so this puts them back. Only the last
version is kept. Rule and command files are not rolled back. Skills that link to
a checkout change with that checkout: go back there with Git.

## Uninstall

```bash
npx --yes --package @youcisla/youcisla-swarm youcisla-swarm-install --uninstall --dry-run
npx --yes --package @youcisla/youcisla-swarm youcisla-swarm-install --uninstall
```

Add `--harness=<name>` for one tool, or `--all` for every tool that is set up. The
installer removes what it wrote and nothing else. A skill or rule that you made,
edited or added a file to stays, and the output names it. A folder that another
installed tool still reads stays too. Run it in the project folder for a
`claude-project` install.

Then remove the programs and, if you want, your settings and history:

```bash
npm uninstall -g @youcisla/youcisla-swarm  # only if you installed it globally
pip uninstall youcisla-swarm               # if the runtime was installed
rm -rf ~/.config/youcisla-swarm            # config, history, notes, daemon token
rm -rf ~/.config/agent-foundry             # the same from before 0.8, if it exists
rm -rf ~/.youcisla-swarm                   # manual clone, if you made one
```

## Requirements

- Node 22.14+ for the skill installer (skills-only installs need no Python)
- Python 3.10-3.14 for the runtime, daemon, and MCP server (no Node required)
- macOS, Linux, or Windows
- A model provider for runtime commands only; see [docs/models.md](docs/models.md)
