#!/usr/bin/env bash
# SessionStart bootstrap: inject a compact skill index so the agent knows what
# exists without loading every skill body. Opt out with YOUCISLA_SWARM_NO_BOOTSTRAP=1.
set -euo pipefail

if [ "${YOUCISLA_SWARM_NO_BOOTSTRAP:-${AGENT_FOUNDRY_NO_BOOTSTRAP:-0}}" = "1" ]; then
  exit 0
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INDEX="$ROOT/hooks/skill-index.txt"

cat <<'EOF'
<youcisla-swarm>
Youcisla Swarm skills are listed below. Routing guidance: scan this index and
load at most the one or two skill bodies whose trigger matches the task. Prefer
loading none over a weak match; do not load a skill just because it exists.
EOF

if [ -f "$INDEX" ]; then
  cat "$INDEX"
else
  echo "(skill index missing: run scripts/gen-skill-index.py)"
fi

cat <<'EOF'
</youcisla-swarm>
EOF
