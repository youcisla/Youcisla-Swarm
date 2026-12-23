# Memory and learning

Short notes about a project: how its tests run, what you prefer, what failed
before. Everything here is off until you set `enabled = true` under `[memory]` in
`config.toml`. Nothing runs in the background and no command on this page calls a
model.

A note has three steps: it is proposed or written, you approve it, and from then
on `youcisla-swarm run` adds it to prompts that share words with it.

## Let it propose notes

```bash
youcisla-swarm memory propose --from session.jsonl
youcisla-swarm memory propose --from session.jsonl --save
youcisla-swarm memory approve 3
youcisla-swarm memory reject 4
```

Without `--save` nothing is stored. A note you rejected is not proposed again.

With `--from`, it reads a session file of your coding tool, or the 20 newest
`.jsonl` files of a folder. Claude Code keeps them in a folder per project under
`~/.claude/projects`. It looks for:

| Found | Example |
|---|---|
| A rule you wrote | "Always use pnpm in this repo" |
| A correction | "No, use the session helper instead" |
| A request you made in two sessions | "Run the linter before you commit" |
| A command that needed another form | `npm test` failed, then `pnpm test` worked |

Without `--from`, it reads the recorded runs of this project: a skill that worked
where another did not, a model that keeps failing the same way, and skills whose
checked results are mostly good or mostly poor.

Limits you should know:

- It recognises plain English wording and repetition. It misses much, and it can
  pick up a sentence that was meant for one task only. Read before you approve.
- It uses your own messages, the commands and the names of changed files. It never
  reads what a tool printed, because a web page or a file could plant text there.
- The session formats are tested with small samples in the test suite, not with
  every version of every tool.

## Contradictions

`approve` stops when a note in use seems to say something else:

```bash
youcisla-swarm memory approve 5 --replace 2
youcisla-swarm memory approve 5 --keep-both
```

`youcisla-swarm memory check` lists notes that contradict or repeat each other, and notes
that name a file which is gone. Run it in the main folder of the project. The
comparison looks at words, so it finds "tests run with pytest" against "tests run
with unittest", and misses a contradiction in entirely different words.

## Change, merge and undo

```bash
youcisla-swarm memory edit 5 "Tests run with pytest -q"
youcisla-swarm memory merge 5 7
youcisla-swarm memory undo 5
```

A new wording needs your approval again. `show` prints what a note said before each
change. `undo` takes back the last change, and the notes changed together with it.
`forget` deletes a note with all its old texts and cannot be undone.

## Confidence

```bash
youcisla-swarm memory outcome 5 success --event run-41 --basis check
```

A success raises confidence and a failure lowers it more. Each event counts once.
`--basis` says who saw it: `check` and `person` count fully, `judge` half and `self`
a quarter. Only a check or a person can retire a note with `correction`.

`learn --scope project` weighs its evidence the same way: your feedback and the
judge's verdict count fully, and a reply that nobody checked counts half.

## Summaries

```bash
youcisla-swarm memory summary --from session.jsonl
youcisla-swarm memory summary --days 7
```

The first lists what you asked for, the changed files, and the commands whose last
run failed. The second counts the recorded runs of this project. Both state what
happened, not whether it was right.

## Move notes, or turn them into a skill

```bash
youcisla-swarm memory export --out notes.json
youcisla-swarm memory import notes.json
youcisla-swarm memory draft-skill release-steps --when "preparing a release"
```

Imported notes start again as candidates, because someone else may have written the
file. The export holds your notes as plain text, so read it before you share it.

`draft-skill` writes approved notes to `.youcisla-swarm-drafts/` in the current
folder. It is a start, with TODO lines where notes cannot help. It is never
installed for you.
