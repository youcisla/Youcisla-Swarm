---
trigger: always_on
description: "Plan before code, verify before done, and avoid generic AI output when Youcisla Swarm skills are installed."
---

# Youcisla Swarm rules for Antigravity

Apply these rules when Youcisla Swarm skills are installed:

- Skills are direct children of `.agents/skills/` (workspace) or
  `~/.gemini/config/skills/` (global).
- Use `plan-before-code` before non-trivial edits.
- Use `verify-first` before claiming work is done.
- Run `af-critic` when the harness exposes the subagent.
- Quality gates: `swarm-lint`, schema validation, no generic AI slop.
