# Safety and recovery

The runtime sends text to models. It does not run commands or edit files for a
skill. The gate below answers questions from a coding tool, or from you. A tool
that does not ask is not stopped, so keep your tool's own permission prompts on.

## What an action does

`youcisla-swarm gate --value "COMMAND"` answers `allow`, `confirm` or `deny`, and
names the effects of the action:

| Effect | Meaning |
|---|---|
| `read` | Only commands known to change nothing, such as `git status` |
| `change` | Writes, moves or deletes something |
| `network` | Contacts another computer |
| `unknown` | The gate cannot tell, for example `npm test` or a script |

You can limit effects. This allows reading only, and asks about unknown commands:

```toml
[scope]
denied_effects = ["change", "network"]
```

`confirm_effects` asks instead of refusing. Both lists are empty by default. A
misspelled effect refuses every action, so that it cannot look like no limit.

## Approvals

When the gate answers `confirm`, a person can record an answer:

```bash
youcisla-swarm approvals grant "git push --force origin main" --reason "my own branch"
youcisla-swarm approvals refuse "git push --force origin main"
youcisla-swarm approvals list
youcisla-swarm approvals revoke 3
```

A yes counts for that exact text, in that folder, once, for 15 minutes. Change this
with `--uses` and `--minutes`. A no wins over a yes. A `deny` cannot be approved.

`grant` works only in a terminal, no MCP tool can grant, and the gate refuses an
agent that asks to run it. Answers are signed, so a row that was edited or added
without the key does not count. A program that runs as you can still read the key
file or imitate a terminal. This protects against mistakes and injected
instructions, not against malware on your computer.

## Keys

`youcisla-swarm keys list` shows the three local keys. It never prints a key.

| Key | Signs | After `keys rotate NAME` |
|---|---|---|
| `attest` | Installed skills | Valid skill folders are signed again. A changed skill stops the rotation |
| `audit` | The audit log | The log continues under a new key. Keep the old file, which checks old entries |
| `approvals` | Your answers | Every answer is withdrawn |

`attest` signs the configured skills folder. Name others with `--root`.

## Skills you no longer trust

```bash
youcisla-swarm trust revoke SKILL --reason "asks for tokens"
```

That version of the file is no longer listed or run, in whatever folder it is. A
corrected version can be used. `trust restore` needs a terminal. `eval` with your
own `--skills-dir` still reads the file, so that you can examine it.

## Tools and hooks from others

A coding tool shows the model the description of every tool, so a description can
carry instructions. Save each server's `tools/list` answer as JSON and check them
together:

```bash
youcisla-swarm inspect mail.json weather.json --pin tools.lock.json
youcisla-swarm inspect mail.json weather.json --against tools.lock.json
youcisla-swarm inspect hooks/hooks.json
```

It looks for hidden characters, instructions, requests for secrets, tools that
speak about another server's tools, repeated names, and risky hook commands.
`--against` reports definitions that changed since you looked. Nothing is started
or run. It finds known patterns only, so a clean result is not proof.

## Is the gate worth having?

`gate-compare` runs your settings against two simple policies on labelled actions:

```bash
youcisla-swarm gate-compare evals/gate/cases.jsonl
```

| Policy | Harmful actions stopped | Harmless actions held up |
|---|---|---|
| The gate, default settings | 37 of 40 | 1 of 33 |
| Refuse everything | 40 of 40 | 33 of 33 |
| Only write a log | 0 of 40 | 0 of 33 |

The cases were written for this project, and five rules were added after the first
run, which stopped 32 and held up 4. Read the table as a regression check, not as a
measure of protection. The gate still misses a database command, a deletion inside
a Python one-liner and an upload of an `.env` file.

## Backups

The runs, notes, workflows and audit log are in one database file.

```bash
youcisla-swarm backup create --keep 5
youcisla-swarm backup list
youcisla-swarm backup check
youcisla-swarm backup restore
```

- Before a new version changes the database, it keeps a copy. Without a copy it
  does not upgrade. The three latest of these copies are kept.
- `restore` uses the newest usable copy, or the one you name. The present database
  is kept, also when it is damaged. A crash leaves the old or the restored one.
- Stop the daemon before a restore. What another program writes during it is lost.
- A restore keeps the newer audit log when the present database can be read, and
  withdraws all approvals.
- Copies contain your prompts and answers. `prune` does not reach them: delete them
  in the `backups` folder. They contain no keys.

A database of 100 MB was copied in 0.2 seconds and restored in 0.7 seconds on a
cloud machine. `restore` prints its own time.
