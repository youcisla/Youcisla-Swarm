# Work map

A pane beside the Claude Code chat that shows what Claude is doing right now.
It is part of the Claude Code plugin. For Codex, Cursor and Gemini CLI the same map runs
[in a second terminal](#codex-cursor-and-gemini-cli). To install the plugin, run this
in a terminal and restart Claude Code:

```text
npx --yes --package @youcisla/youcisla-swarm@latest youcisla-swarm-install --harness=claude-code
```

Or type in Claude Code:

```text
/plugin marketplace add youcisla/Youcisla-Swarm
/plugin install youcisla-swarm
```

While it installs, Claude Code says that a hook may approve or rewrite tool calls.
It says so because it cannot check a plugin that contains code, and the map is
code. The map has [no such hook](#privacy).

The map opens by itself when a session starts, in the desktop app, VS Code and
the terminal. A terminal needs at least 144 columns for that, or 110 once you
opened the map there yourself.

| Command | What it does |
|---|---|
| `/work-map` | Close the map for this session, or open it |
| `/work-map hints off` | Stop [naming skills to Claude](#hints) that may fit what you type. `hints on` brings it back |
| `/work-map finish on` | [Send Claude back](#finish-check) when it stops without proof that its edits work. `finish off` stops it, for `/af` too |
| `/work-map lessons` | Show [what this session taught](#lessons), to keep for the next one |
| `/work-map recap` | Say [what the session changed, checked and left open](#session-recap) |
| `/work-map agents` | Show [who is working on what](#agents) |
| `/work-map gif` | Save the session as a [GIF that plays forever](#share-a-gif) |
| `/work-map share` | Save a [picture of the session](#share-a-picture) to post |
| `/work-map demo` | Play a made-up session, to see the map before you have one of your own |
| `/work-map auto off` | Do not open it by itself any more. It is remembered, and `auto on` brings it back |

## What it shows

**The map.** Claude is in the middle, with the time since your message and, on the
ring around it, how full the context is. Around it is a circle in four quarters, with
three kinds of work on each:

| Quarter | What it tells you | Kinds of work |
|---|---|---|
| Guidance | How Claude should work | Plan, Skills, Memory |
| Finding out | What Claude looks up | Read, Web, Agents |
| Changes | What Claude does | Edit, Shell, Apps (MCP servers) |
| Proof | Whether it is right | Checks, Safety, Hooks |

The desktop app and VS Code show a picture, and a terminal draws the same circle with
dots, in the same colors. In a wide panel the timeline stands beside the map.

| You see | It means |
|---|---|
| Yellow | This work is happening now, with how long it has been running. `×3` means three at once |
| A filled circle and a number | How often it happened in this conversation. Larger means more often |
| A dark, small circle | Not used yet |
| `?` | Claude Code tells the map nothing about this here. It does not mean that nothing happened |
| Arrows | The last four moves from one kind of work to the next. The yellow one is the latest |
| A red number | How many failed or were refused since your last message |

**The timeline** under it covers your last message. Each kind of work has a line,
and each bar is one step: its length is the time it took, red means it failed, and
bars above each other ran at the same time. Think is the time when no tool was
running. A short tick is something that happened at once, such as a hook's note.
A terminal shows the timeline when it is at least 34 rows high.

The card below names what is running and for how long, the skills used, and the
last eight results, with what failed since your last message first. The small bar
of a result compares its time with the longest one in the list. In the apps, edits
that no check has passed since, the task list and the cost of the last turn have a
tile each. A step can appear half a second late, because the map reads the
conversation instead of standing between Claude and its tools. Steps that ran while
the map was closed and not recording show no duration. Time spent waiting for your permission counts
as running.

**Click a kind of work** in the row of buttons under the map to list its steps: how
many, how many failed, the longest one, what is running, and the last 40 with their
times. Agents also show their task and what they handed back. **Problems** lists every
failed step that is still kept, of all kinds. Click the button again to close the list.

**Click a result** to see what ran and, if it failed, the answer. Click it again to
close it. This works in a live session, not in a replay.

The map stays in place. In a terminal, from Claude Code 2.1.357 on, only the list under
it scrolls. The apps can scroll only the whole pane, so there the list is cut to fit,
and **Older** and **Newer** show the rest.

**Claude may be stuck** appears when the same call failed three times in a row, or
gave the same answer six times in a row, with no other call in between. A short
message says so once. Waiting for something to finish can look the same, so it is a
hint and stops nothing.

**Edits since the last passing check** counts file edits that no test, linter or
type checker has covered yet. Common check commands are recognised by name, so
a check inside your own script counts as Shell. The number says that a check
passed after the edits, not that the check covered them.

**Skill text not seen loading** appears when Claude asked for a skill and its
text was not seen. The reason is one of three: the call failed or was refused,
Claude Code did not report the text, or this app has not reported any skill text
at all. **More than one skill is named …**
appears when a skill that was just loaded shares its name with another command
or skill you can run. Claude Code lists only what it can run, so a skill that is
already hidden by another may not be found.

| Line or cell | Where it comes from |
|---|---|
| Router | The skill the Youcisla Swarm router put first, or that no skill fits. Shown when Claude asks the router through `youcisla-swarm plan` or the MCP server. A skill Claude picks by itself leaves no trace of the others |
| Safety | That Claude Code told you it waits for your approval. A refused call shows as failed in its own cell. Also the Youcisla Swarm safety check, skill file check and skill evaluation |
| Memory | Instruction files and notes added for Claude, memory files it read, and memory tools |
| Hooks | Text a hook added for Claude. A hook that adds nothing is not reported |
| Task list | How many items of Claude's own list are done |
| Last turn | Tokens added to the context and the estimated cost. How full the context is, Claude Code shows itself |

`/work-map sources` lists what this app has reported so far. An organization can
keep hooks, memory notes and skill text from plugins, and the map then shows
`?` for hooks and memory after the first turn instead of nothing.

## Hints

Claude has to notice by itself that a skill fits. With many skills installed it may see only
their names, and then it rarely does. So when words in your request match a skill, the
plugin gives Claude up to three names, each with one line on what it does. Claude loads one
if it really fits, and otherwise goes on.

- It is about 100 tokens, and only when something matches: about once in a session. A skill
  is named once in a conversation, and not while Claude is working or when it is loaded.
- The matching runs on your computer, without a model. It cannot choose: in our test
  requests the right skill was on the list 93% of the time when there was a list, but by
  reading real requests we saw that the first name alone is often wrong.
- Your text is never changed. The hint goes beside it, holds only our own words, and the map
  shows which skills it named.
- It knows English words only.
- `/work-map hints off` stops it. `youcisla-swarm skills usage` counts how often Claude
  loads a skill by itself.

## Finish check

Claude sometimes says "done" when nothing has shown that its edits work, or when the tests
pass and a part of the request is still missing. The finish check looks at that moment only:

| When Claude wants to stop | What happens |
|---|---|
| No check has passed since it edited code, or a check failed when last run | Claude is sent back to run one and fix what it finds. If no check exists or it cannot run, Claude may say so and stop |
| The checks passed after three or more edits | Claude is sent back once for a second look: what proves each part of the request, can it be broken, does it work from the outside, can the tests fail |
| Anything else | Nothing. It costs no tokens |

- It runs for tasks you give with `/af`. `/work-map finish on` runs it for every message,
  `finish off` never, and `finish af` goes back. The choice is remembered.
- One message is held at most three times: twice for an open check and once for the second
  look. Each time Claude goes on working, which uses tokens like any other work.
- It knows common check commands by name and sees edits made with Claude's edit tools, not
  files that a shell command changed. Text files such as Markdown need no check.
- A failed check is settled when the same check, or one that covers more, passes. A pass by an
  agent settles only that agent's own edits.
- A check that runs in a pipe, such as `pytest | tail`, counts only when its output shows the
  totals, because the command itself reports success even when tests failed.
- It calls no other model and makes no network request. We have not measured yet how much it helps.
- Claude Code may keep this hook from running where an organization manages plugins.

Other tools have no such hook from us. There the same four questions are in the `plan-then-act`
skill, for any agent and any model.

## Lessons

So that you need not explain the same thing in every session. When Claude has finished,
the map may offer lessons. A short message says so once, and once more before a long
conversation is shortened. **★ Lessons** under the map or `/work-map lessons` shows up
to three at a time:

| It offers | Example of what you typed or Claude ran |
|---|---|
| A rule | "Always use pnpm here" |
| A correction | "No, use the session helper" |
| A request you made twice | "Run the linter first", in two messages |
| A command that needed another form | `npm test` failed, then `pnpm test` worked |

| Button | What it does |
|---|---|
| This project | Adds it to `CLAUDE.md` in the current folder. In a shared repository, others get it too once you commit |
| All projects | Adds it to your own `~/.claude/CLAUDE.md` |
| Edit | Lets you reword it first. The mobile app may not show this |
| Never | Does not offer it again |

- **Nothing is stored before you click.** A kept lesson goes into the section "Lessons
  from sessions". To take it back, delete the line. "Never" keeps a mark, not the words.
- By itself it calls no model. It knows plain English wording and exact repetition, so it
  misses much, and may offer something you meant only once.
- It reads what you typed yourself and the commands Claude ran. Pasted blocks, code,
  quotes, notices, other sessions and what tools printed are never a source, because
  someone could plant a rule there. A lesson with a secret in it is dropped.
- **Ask Claude** finds more, in any language. It appears once you typed three sentences, and
  runs only when you click it. It sends the sentences you typed in this conversation, at
  most 12,000 characters, to the small Haiku model with your own account, and then shows how
  many tokens that used. Sentences with a secret stay out. The model answers with numbers
  from that list and cannot write a lesson, so you always see and keep your own words.
- A message over 1,500 characters is ignored, because it is most likely pasted.
- `/work-map lessons off` stops it, and `lessons on` brings it back.

## Session recap

`/work-map recap` answers four questions about this conversation: what changed, what
was checked, what is not proven yet, and what it cost.

```text
Session recap: 2 messages, 43s of work, about $0.31

Changed
  3 files: test_cart.py, cart.py ×2, README.md

Checked
  ✓ pytest passed on the last of 4 runs
  ✓ ruff passed

Not proven
  1 edit with no passing check afterwards: README.md
```

`/work-map recap save` writes it as a Markdown file in the current folder, to paste
into a pull request. It names the files that changed, so read it before you post it.
`/work-map recap 1` does the same for recording 1, and `recap demo` for the made-up session.

- It works without recording and while the map is closed. It covers what happened
  since this conversation was opened, so a resumed one starts empty.
- It sees edits made with Claude's edit tools, not files that a shell command changed.
- The cost is Claude Code's own estimate.

## Agents

`/work-map agents` shows Claude and its agents side by side on one time line. A dotted
line goes down when Claude hands out work, and an arrow goes up when the answer comes
back. Under it you see each agent's task, what it did, what it is doing now and how
its answer starts. **Show the map** goes back.

It covers the last message that used agents, and at most ten of them. Tasks and
answers stay in memory, are masked like step details, and are never recorded.

## Record, replay and compare

Recording is off until you turn it on, and then stays on for new sessions until
you turn it off. The pane shows "● Recording" meanwhile.

| Command | What it does |
|---|---|
| `/work-map record on` | Start recording, `record off` stops it |
| `/work-map list` | List recordings, newest first |
| `/work-map replay 1` | Open recording 1 in the pane. Play runs through it in about 20 seconds, less for fewer than ten events, or step through it |
| `/work-map compare 2 1` | Find the first step where two recordings differ, and compare counts |
| `/work-map export 1` | Save recording 1 as a web page in the current folder. It has no scripts and loads nothing |
| `/work-map delete 1` | Delete one recording, `delete all` deletes them all |

A recording holds the order, time, area, name and result of each step. It is
saved at the end of each turn, so a crash can lose the last one. Each recording
keeps 2,000 events and says so when it was cut. The ten newest are kept.

Comparing ignores times. It follows the main conversation, because steps inside
agents that run side by side finish in a different order each time.

## Share a picture

`/work-map share` saves a web page in the current folder. Open it and press **Save
picture** to get a PNG that fits X and LinkedIn. `/work-map share 1` does the same
for recording 1. The picture holds counts, times and the kinds of work, and never a
file name, a command, a skill or a prompt. The page loads nothing and sends nothing.

## Share a GIF

`/work-map gif` saves a web page that plays the session. Press **Save GIF** to get a
file that plays forever in slides, chats and posts. `/work-map gif 1` uses recording 1,
and `gif demo` the made-up session. Like the picture, it holds counts, times and the
kinds of work, and never a file name, a command, a skill or a prompt. A long session
takes only ten seconds or so, and waiting is left out.

A small line says that it was made with Youcisla Swarm. Clear the box under the picture to leave it out.

## Speed

- Closed and not recording, it draws nothing and starts no timer. It reads the conversation
  when the first turn starts, when a turn ends and when a skill loads.
- Idle, it draws nothing. There is no animation.
- Working, it draws at most five times a second in total: changes are grouped
  into four drawings, and one more a second keeps the clock moving.
- Open or recording, it reads the newest part of the conversation twice a second
  while Claude works.
- It does not touch Claude's streamed answer.

## Privacy

The map runs on your computer. It makes no network request and
calls no model, except when you click [Ask Claude](#lessons). For [lessons](#lessons) it reads the two `CLAUDE.md` files, to see what they say
already, and listens to what you type. It writes a file only when you use `/work-map export`,
`share`, `gif` or `recap save`, or click where to keep a lesson. It keeps the lessons it found, names in memory until the conversation ends: a file's
name without its folder, a website's host, a program's name, a skill's name, and
the short description Claude writes for a command or an agent. For the last 300
steps it also keeps what ran and why it failed, so that you can click them. That is
shown after Claude Code's masking of secrets, and is never recorded.

It cannot approve, refuse or change a tool call: it has no hook on tool calls or
permission decisions, and reads calls from the conversation after Claude Code has
written them down. The map does listen when your prompts, skills, notes and turns pass by, and never changes them. Beside a prompt it may
put a [hint](#hints), and the [finish check](#finish-check) may ask Claude to go on when it stops.

Without recording, it saves only whether the map opens by itself, whether recording, lessons and hints are
off, when the finish check runs, whether it told you how to keep it closed, and marks of the lessons you refused. A recording never
holds those descriptions, a command's arguments, a prompt, an answer or a
file's content. Names that look like a key, a token or an email address are
hidden, first by the map and then by Claude Code's own masking. If that masking
fails, all new names are hidden. This is a best effort: an unusual secret used as
a file name could stay readable. Recordings live in Claude Code's plugin storage
on your computer. The text a `/work-map` command prints can be read by Claude.

## Where it works

You need Claude Code 2.1.299 or later: in the terminal, in the Code tab of the
Claude desktop app, or in the VS Code extension. The desktop app and VS Code draw
the map as a picture. The terminal draws it as a circle of dots, larger where
there is room, and a small terminal shows one line of counts instead.

If `/work-map` is missing, mods may be turned off. `disableAllHooks` in your
settings or a rule from your organization does that.

## Codex, Cursor and Gemini CLI

These tools report their work through hooks. The map reads those hooks and draws
in a terminal of its own. The command is new after version 0.8.0.

```bash
npx --yes --package @youcisla/youcisla-swarm@latest youcisla-swarm-install --harness=codex   # or cursor, or gemini-cli
npx --yes --package @youcisla/youcisla-swarm@latest youcisla-swarm-map                       # in a second terminal
```

The installer copies the map to `~/.config/youcisla-swarm/workmap` and adds its hooks to
the tool's settings, next to your own. Recording starts then. Codex first asks you to trust
the hooks: type `/hooks`. A settings file that is not plain JSON, for example one with
comments, is left alone. `--uninstall` takes the hooks out, and `--skills-only` never adds
them. To add them by hand, `youcisla-swarm-map setup codex` prints the lines.
`list`, `compare`, `export`, `recap`, `gif` and `delete` work as they do
in Claude Code, but `recap --markdown` prints what `recap save` would write. `show 1` prints one
session's map, and `agents 1` its agents without their tasks, steps and answers. `youcisla-swarm-map demo` plays a made-up session and needs no setup.

| Tool | What it does not report |
|---|---|
| Codex | Whether a shell command worked, web searches, hooks, memory, context and cost |
| Cursor | What is running right now, hooks, memory, context and cost. A step appears when it finishes |
| Gemini CLI | Agents as a group, other hooks, context and cost |

A `•` marks a step whose result the tool did not report. A check like that does
not reset the count of unchecked edits. When a turn ends, steps still open are
closed the same way, because a refused call never reports its end.

- Each hook starts one short Node process and gives no answer to the tool, so it
  cannot allow, refuse or change anything. In Cursor, only events that come after
  a step are used.
- The files are in `~/.local/state/youcisla-swarm-map`, readable by you only. They
  hold the same names as a recording, with the same masks except Claude Code's
  own. The ten latest sessions are kept, each up to 2,000 events.
- The hook formats follow each vendor's documentation of 2026-12-23 and are
  tested with messages made from it, not inside the tools themselves.

## Tests

```bash
python scripts/check.py --gate workmap   # logic, speed and the other tools, needs only Node
claude plugin test                       # the same code inside Claude Code's test kit
```
