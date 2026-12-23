# From Agent Foundry to Youcisla Swarm

The product was called Agent Foundry until version 0.8. The repository moved from
`youcisla/Agent-Foundry` to `youcisla/Youcisla-Swarm` first; since 0.8 the
product, commands, Python package and settings use the new name too.

## What changed

| Part | Old | New | Old name still works |
| --- | --- | --- | --- |
| npm package | `@youcisla/agent-foundry` | `@youcisla/youcisla-swarm` | stays at 0.7.1, marked as deprecated |
| PyPI package | `agent-foundry-runtime` | `youcisla-swarm` | 0.8.0 installs the new package |
| MCP registry | `io.github.youcisla/agent-foundry` | `io.github.youcisla/youcisla-swarm` | listed as deprecated |
| Runtime command | `agent-foundry-runtime`, `agent-foundry` | `youcisla-swarm` | with `agent-foundry-runtime` 0.8.0, until at least 2027-06-30 |
| Python import | `agent_foundry` | `youcisla_swarm` | with `agent-foundry-runtime` 0.8.0, until at least 2027-06-30 |
| Installer command | `agent-foundry-install` | `youcisla-swarm-install` | only in the old npm package |
| Settings folder | `~/.config/agent-foundry` | `~/.config/youcisla-swarm` | yes, until you run `migrate` |
| Environment variables | `AGENT_FOUNDRY_*` | `YOUCISLA_SWARM_*` | yes, when the new one is not set |
| Installer record | `.agent-foundry-installed.json` | `.youcisla-swarm-installed.json` | read once, then replaced |
| Claude Code plugin | `agent-foundry` | `youcisla-swarm` | renamed through the marketplace file |

The Claude Code marketplace keeps the id `agent-foundry`. Claude Code can move
users to a renamed plugin, but not to a renamed marketplace.

## Why there are new packages

npm, PyPI and the MCP registry cannot rename an entry, so each name is a new
entry. The new packages contain nothing under the old name. Two installed Python
packages that own the same files break each other when one is removed.
`compat/agent-foundry-runtime` is the last version under the old PyPI name. It
holds only the old import and commands and depends on `youcisla-swarm`, so
`pip install -U agent-foundry-runtime` moves a user over.

npm compares `repository.url` in `package.json` with the repository that the
release workflow runs in, and a mismatch fails with E422. `repository.url` and
`bugs.url` must keep pointing at `youcisla/Youcisla-Swarm`.

## Moving your settings

```bash
youcisla-swarm migrate --dry-run
youcisla-swarm migrate
```

The command moves the folder, updates the paths in `config.toml` and in the
history database, and rebuilds the skill index. It stops without changing
anything when both folders exist or when an old daemon may still be running. Run
`youcisla-swarm-install` again to update the installed skills. It replaces only
files that it wrote itself and keeps the ones you edited.

## The check

`scripts/check-identity.py` is part of `scripts/check.py`. It fails when

- a tracked file links to the old repository, or
- the old product name, or an old registry name, appears in a file that is not on
  its list.

A file may be on a list only with a reason, and an entry that is no longer needed
fails too. Links to the old repository are never allowed in manifests, installers,
workflows, `README.md`, `INSTALL.md`, `SECURITY.md` or `web/`. Fix a new hit by
using the new name, not by adding an entry.
