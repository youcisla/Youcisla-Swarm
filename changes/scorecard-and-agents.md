- Added: [a scorecard](docs/scorecard.md) for the whole project, with rules that were
  fixed before the first score.
- Fixed: the three agents had doubled names in Claude Code, and `af-orchestrator`
  asked for tools that do not exist there. The critic and the planner can now open
  the files they judge or plan for.
- Added: `/youcisla-swarm:af` does a task with the skill that fits and has the result
  checked. `/youcisla-swarm:skills-for` names the skills that fit. The README promised
  such commands, but the plugin had none.
- Added: `youcisla-swarm skills usage` counts how often each model loaded a skill in
  your Claude Code sessions. It shows no prompt and no file name, and sends nothing.
- Changed: the plugin no longer repeats the skill list when a session starts, which
  saves about 900 tokens. The text now says when to load a skill. Before, it mostly
  said when not to.
- Changed: the right skill comes first in 58 of 82 everyday requests, up from 44.
- Fixed: the gate now stops lost database tables, folders deleted from inside a
  script and uploads of `.env` files, and no longer stops "show the instructions".
