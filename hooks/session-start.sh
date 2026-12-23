#!/usr/bin/env bash
# SessionStart: say when to use the skills. Claude Code already lists their names
# and descriptions, so the list is not repeated here.
# Opt out with YOUCISLA_SWARM_NO_BOOTSTRAP=1.
set -euo pipefail

if [ "${YOUCISLA_SWARM_NO_BOOTSTRAP:-${AGENT_FOUNDRY_NO_BOOTSTRAP:-0}}" = "1" ]; then
  exit 0
fi

cat <<'EOF'
<youcisla-swarm>
The skills named youcisla-swarm:* describe ways of working, for writing and
research as much as for code. When a new task starts, compare it with their
descriptions. If one fits, load it with the Skill tool before the first change,
and follow it. One is usually enough, two at most. If none fits, go on without.
</youcisla-swarm>
EOF
