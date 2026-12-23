# From Agent Foundry to Youcisla Swarm

The product was called Agent Foundry until version 0.8. The repository moved from
`youcisla/Agent-Foundry` to `youcisla/Youcisla-Swarm` first; since 0.8 the
product, commands, Python package and settings use the new name too.

## What changed

| Part | Old | New | Old name still works |
| --- | --- | --- | --- |
| Runtime command | `agent-foundry-runtime`, `agent-foundry` | `youcisla-swarm` | until at least 2027-06-30 |
| Installer command | `agent-foundry-install` | `youcisla-swarm-install` | until at least 2027-06-30 |
| Python import | `agent_foundry` | `youcisla_swarm` | until at least 2027-06-30 |
| Settings folder | `~/.config/agent-foundry` | `~/.config/youcisla-swarm` | yes, until you run `migrate` |
| Environment variables | `AGENT_FOUNDRY_*` | `YOUCISLA_SWARM_*` | yes, when the new one is not set |
| Installer record | `.agent-foundry-installed.json` | `.youcisla-swarm-installed.json` | read once, then replaced |
| Claude Code plugin | `agent-foundry` | `youcisla-swarm` | renamed through the marketplace file |

## What did not change yet

A registry cannot rename a package in place, so these keep their old names until
the new ones are registered:

- npm: `@youcisla/agent-foundry`
- PyPI: `agent-foundry-runtime`
- MCP registry: `io.github.youcisla/agent-foundry`
- Claude Code marketplace id: `agent-foundry`

Before switching, a maintainer has to register the new names and set up trusted
publishing for each of them. The old packages should then get one last version
that points to the new ones.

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
- the old product name appears in a file that is not on its list. The registry
  names above are always allowed.

A file may be on a list only with a reason, and an entry that is no longer needed
fails too. Links to the old repository are never allowed in manifests, installers,
workflows, `README.md`, `INSTALL.md`, `SECURITY.md` or `web/`. Fix a new hit by
using the new name, not by adding an entry.
