# Workflows, limits and memory

Everything here is optional and off until you use it. Skills work without it.
[cli.md](cli.md) lists every option and [configuration.md](configuration.md)
every setting.

## Before you start a task

```bash
youcisla-swarm plan "migrate the login table" --explain --compose
youcisla-swarm repo-map "login session"
```

The first command says how big and how risky the task looks and which skills to
load. The second lists the files and symbols that match. Neither calls a model.

## Workflows

A workflow is a JSON file. Steps run in the order their `needs` allow:

```json
{
  "version": 1,
  "name": "release notes",
  "max_calls": 6,
  "max_cost_usd": 0.5,
  "steps": [
    {"id": "draft", "prompt": "Write release notes for these changes: ..."},
    {
      "id": "check",
      "role": "reviewer",
      "needs": ["draft"],
      "revises": "draft",
      "prompt": "Every change must be mentioned. No marketing words."
    }
  ]
}
```

```bash
youcisla-swarm workflow validate notes.json
youcisla-swarm workflow run notes.json
youcisla-swarm workflow status
```

| Key of a step | Meaning |
|---|---|
| `role` | `engineer` (default), `advisor` or `reviewer` |
| `skill` | Skill to use. Without it, none |
| `needs` | Steps that must finish first. Their answers are sent along |
| `accept` | A check without a model, as in `eval`: `contains`, `regex`, `json` and others |
| `revises` | For a reviewer: the step to send back when the answer is `VERDICT: fail` |
| `retries` | More tries when a check or a call fails, 0 to 3 |
| `files` | Files the answer is about. Two steps without an order may not share one |

A step sends text to a model and stores the answer. It cannot change files or run
commands: that stays with you or your coding tool.

If the computer stops, `workflow resume RUN` continues. Finished steps are not
repeated. When it is not known whether a call finished, the run stops with
`unknown`, because the call may be paid for already. Repeat it with
`--retry-unknown`. With `max_cost_usd`, steps run one at a time, and a call
without a known price stops the run. The last call can go over the limit when it
costs more than every call before it.

`trace RUN` shows what happened, and `trace RUN --html run.html` writes a page.

## Limits

```toml
[scope]
allowed_models = ["deepseek/*"]
max_cost_usd_per_day = 2.0
write_roots = ["~/code/my-project"]
audit = true
```

Models, skills, spend and call rate are enforced, because the runtime makes those
calls. `write_roots` and `allowed_hosts` change what the `gate` command and the
MCP action check answer. A coding tool that does not ask is not stopped.

With `audit = true` every decision is signed and stored, and a call is refused
when it cannot be stored. `youcisla-swarm audit verify` finds changed or missing
entries. It cannot see that the newest entries were deleted, so keep a copy of the
last signature elsewhere if that matters. [Safety and recovery](safety.md) covers
approvals, keys and backups.

## Memory

Turn it on with `enabled = true` under `[memory]`.

```bash
youcisla-swarm memory add "Deploys need a tag" --source "release checklist"
youcisla-swarm memory approve 1
```

Only notes you approved are used, only in the same project, and only by `run` for
prompts that share words with them. `run` prints which notes it added. Text that
looks like a secret or like an instruction to the model is refused.

[Memory and learning](memory.md) describes how to let the runtime propose notes,
settle contradictions, undo a change, and move notes to another computer.

## Your own skills

```toml
[layers]
user_skills_dir = "~/my-skills"
project_skills = true
```

Your skills win over installed ones. `project_skills` also reads
`.youcisla-swarm/skills` in the current project. Turn it on only when you trust the
projects you work in. A project can never replace the skills that keep an agent
honest. `youcisla-swarm layers` shows what is used and what was refused.

A skill may name others in its front matter:

```yaml
requires: [verify-first]
conflicts: [autonomous-briefing]
```

## Is a changed skill better?

```bash
youcisla-swarm compare tasks.json --candidate drafts/ --max-cost-usd 5
```

`drafts/` holds the changed skill as `<skill>/SKILL.md`. The tasks have the same
form as for `eval`, and some need `"split": "holdout"`. The answer is ACCEPT,
REJECT or INCONCLUSIVE. With few tasks it is usually INCONCLUSIVE. Nothing is
installed. Run it once with `--control` first: comparing a skill with itself must
not find a difference. [Measuring and improving](measurement.md) shows the whole
way, from collecting tasks to undoing a change.
