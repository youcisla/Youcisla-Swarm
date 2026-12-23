# Youcisla Swarm — Claude Code Project Adapter

**Status:** Beta — installs every skill as a direct child of the project's
`.claude/skills/` directory.

Claude Code scans `<project>/.claude/skills/<skill>/SKILL.md`. Nesting skills
under a shared parent folder is not supported.

## Layout

```text
.claude/
  skills/
    api-design/SKILL.md
    plan-before-code/SKILL.md
    verify-first/SKILL.md
    ... (41 total)
    .youcisla-swarm-installed.json
```

## Install

Run from the target project root:

```bash
node /path/to/Youcisla-Swarm/scripts/install.js --harness=claude-project
```

Re-runs replace only skills recorded in `.youcisla-swarm-installed.json`;
project-specific skills with other names are preserved.
