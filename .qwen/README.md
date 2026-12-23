# Youcisla Swarm — Qwen CLI Adapter

**Status:** Beta — adapter structure defined.

Qwen CLI uses `.qwen/` with skills, commands, rules.

## Layout

```
.qwen/
  rules/
    youcisla-swarm.md
  skills/
    youcisla-swarm/
      SKILL.md
  commands/
    af.md
```

## Install

```bash
node scripts/install.js --harness=qwen
```