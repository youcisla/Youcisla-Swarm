# Youcisla Swarm — Gemini CLI / Antigravity CLI Guide

Youcisla Swarm installs as an agent-skills bundle. A small Gemini extension adds
these instructions.

## Skill discovery

| Scope | Path |
| --- | --- |
| Gemini CLI user | `~/.gemini/skills/<skill>/SKILL.md` |
| Cross-tool user | `~/.agents/skills/<skill>/SKILL.md` |
| Workspace | `.gemini/skills/` or `.agents/skills/` |

Skills must be **direct children** of the skills root. Do not nest a shared
parent folder: the scanner reads `<root>/<skill>/SKILL.md`.

## Install

```bash
node scripts/install.js --harness=gemini-cli
```

This writes 54 skill links and prepares the extension. Gemini CLI only loads
extensions that it installed itself, so add it with the command that the
installer prints:

```bash
gemini extensions install ~/.config/youcisla-swarm/gemini-extension
```

Restart the CLI, then run `/skills` and `/extensions list` to verify.

## Antigravity

The installer fills two global roots:

| Product | Global skills |
| --- | --- |
| App / IDE / CLI | `~/.gemini/config/skills/` |
| Shared by npx skills | `~/.agents/skills/` |

```bash
node scripts/install.js --harness=antigravity
```

Workspace skills live in `.agents/skills/`; legacy `.agent/skills/` is still
read but should not be used for new installs. Legacy workflows are deprecated;
use skills.
