# Work map

A pane beside the Claude Code chat that shows what Claude is doing right now.
It is part of the Claude Code plugin. Other tools do not have it, and the npm
installer copies only the skills. To install the plugin, type in Claude Code:

```text
/plugin marketplace add youcisla/Youcisla-Swarm
/plugin install youcisla-swarm
```

Then:

```text
/work-map
```

The command opens the map, and the same command closes it. If you leave it
open, it opens again in your next session. In a terminal, the map then needs at
least 110 columns, or 144 if you never opened it there.

## What it shows

Ten cells, one for each kind of work: Plan, Think, Skills, Read, Edit, Shell,
Checks, Agents, Web and Apps (MCP servers).

| You see | It means |
|---|---|
| A yellow cell | This work is happening now |
| A number | How often it happened in this conversation |
| A lighter purple | It happened more often than the rest |
| A yellow outline | One of the last three places Claude worked. The thickest is the latest |
| A red outline | Something failed or was refused since your last message |

The lines below name what is running and for how long, the skills used, and the
last five results. Time spent waiting for your permission counts as running.

**Edits since the last passing check** counts file edits that no test, linter or
type checker has covered yet. Common check commands are recognised by name, so
a check inside your own script counts as Shell. The number says that a check
passed after the edits, not that the check covered them.

**Skill text not seen loading** appears when Claude asked for a skill and its
text never arrived. The reason is either that the call failed or was refused, or
that Claude Code did not report the text. **More than one skill is named …**
appears when a skill that was just loaded shares its name with another command
or skill you can run. Claude Code lists only what it can run, so a skill that is
already hidden by another may not be found.

## Record, replay and compare

Recording is off until you turn it on, and then stays on for new sessions until
you turn it off. The pane shows "● Recording" meanwhile.

| Command | What it does |
|---|---|
| `/work-map record on` | Start recording, `record off` stops it |
| `/work-map list` | List recordings, newest first |
| `/work-map replay 1` | Open recording 1 in the pane and step through it |
| `/work-map compare 2 1` | Find the first step where two recordings differ, and compare counts |
| `/work-map delete 1` | Delete one recording, `delete all` deletes them all |

A recording holds the order, time, area, name and result of each step. It is
saved at the end of each turn, so a crash can lose the last one. Each recording
keeps 2,000 events and says so when it was cut. The ten newest are kept.

Comparing ignores times. It follows the main conversation, because steps inside
agents that run side by side finish in a different order each time.

## Speed

- Closed, it draws nothing and starts no timer.
- Idle, it draws nothing. There is no animation.
- Working, it draws at most five times a second in total: changes are grouped
  into four drawings, and one more a second keeps the clock moving.
- It does not touch Claude's streamed answer.

## Privacy

The map runs on your computer. It makes no network request, reads no file and
calls no model. It keeps names in memory until the conversation ends: a file's
name without its folder, a website's host, a program's name, a skill's name, and
the short description Claude writes for a command or an agent.

Without recording, it saves only whether the map was open. A recording never
holds those descriptions, a command's arguments, a prompt, an answer or a
file's content. Names that look like a key, a token or an email address are
hidden, first by the map and then by Claude Code's own masking. If that masking
fails, all new names are hidden. This is a best effort: an unusual secret used as
a file name could stay readable. Recordings live in Claude Code's plugin storage
on your computer. The text a `/work-map` command prints can be read by Claude.

## Where it works

You need Claude Code 2.1.299 or later: in the terminal, in the Code tab of the
Claude desktop app, or in the VS Code extension. The desktop app and VS Code draw
the honeycomb as a picture. The terminal draws it with bordered tiles, and a
small terminal shows one line of counts instead.

If `/work-map` is missing, mods may be turned off. `disableAllHooks` in your
settings or a rule from your organization does that.

## Tests

```bash
python scripts/check.py --gate workmap   # logic and speed, needs only Node
claude plugin test                       # the same code inside Claude Code's test kit
```
