# Workflows, limits and memory

Everything here is optional and off until you use it. Skills work without it.
[cli.md](cli.md) lists every option and [configuration.md](configuration.md)
every setting.

## Before you start a task

```bash
youcisla-swarm plan "migrate the login table" --explain --compose
youcisla-swarm repo-map "login session"
```

The first command says how big and how risky the task looks, which skills to
load and why. If the task is unclear, it lists what to answer first. The second
lists the files and symbols that match. Neither calls a model.

`--file db/migrations/7.sql` tells `plan` and `run` which file the task is about.
Only its name is used, to order skills that already fit.

`other_languages = true` under `[planner]` makes routing understand common French,
Spanish and German words. It is a word list, so it misses more than English does:
on 39 test requests the right skill came first for 23, and for 33 in English.

## Runs that follow the task

`[adaptive]` lets `run` choose its settings by the task. It is off, because no test
has shown yet that it saves money or improves answers.

```toml
[adaptive]
enabled = true
fast_model = "claude-haiku-5-5"
deep_model = "claude-opus-5-5"
max_cost_usd = 0.5
```

| Task | What `run` does |
|---|---|
| Small, no risk | Uses `fast_model` with low effort. Loads a skill only if you name it |
| Usual | Works as without `[adaptive]` |
| Hard or risky | Asks for a plan first, with `deep_model` and high effort. Has a risky answer checked |
| Unclear | Asks you up to three questions before it spends anything. `--force` skips them |

When a check (`--judge`, or the automatic one) finds an answer bad, it is written
again once by `deep_model`, and the better of the two is kept. That can cost up to
two answers and two checks. A run that is expected to cost more than `max_cost_usd`
uses a cheaper model or asks first. This is an estimate, not a hard stop: use
`[scope]` for that. A model you name with `--model` is never replaced.

`strategy show "your task"` prints the choice without calling a model. `strategy
results` shows how past runs were rated. After ten ratings, a model that does badly
at a kind of task is replaced by the next stronger one. It never goes the other way.
`resume` keeps the usual settings.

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
| `role` | `engineer` (default), `advisor`, `reviewer`, `researcher`, `security`, `tester`, `performance` or `coordinator` |
| `skill` | Skill to use. Without it, none |
| `needs` | Steps that must finish first. Their answers are sent along |
| `accept` | A check without a model, as in `eval`: `contains`, `regex`, `json` and others |
| `revises` | For a reviewer: the step to send back when the answer is `VERDICT: fail` |
| `retries` | More tries when a check or a call fails, 0 to 3 |
| `files` | Files the answer is about. Two steps without an order may not share one |
| `model`, `effort` | Model and reasoning effort (`low`, `medium`, `high`) of this step |
| `escalate` | Model for the last try, after an earlier one failed |
| `when` | Run only if an answer passes a check: `{"step": "check", "check": {"kind": "regex", "value": "VERDICT: fail"}}` |
| `max_cost_usd`, `deadline_seconds` | Limits for this step, all its tries together |

A step whose `when` says no is `not_needed`. Steps after it still run if another
step they need has an answer. With `deadline_seconds`, a call gets the time that is
left and is not repeated by the provider library.

A step sends text to a model and stores the answer. It cannot change files or run
commands: that stays with you or your coding tool.

If the computer stops, `workflow resume RUN` continues. Finished steps are not
repeated. When it is not known whether a call finished, the run stops with
`unknown`, because the call may be paid for already. Repeat it with
`--retry-unknown`. With `max_cost_usd`, steps run one at a time, and a call
without a known price stops the run. The last call can go over the limit when it
costs more than every call before it.

### Start from a task

```bash
youcisla-swarm workflow draft "add password reset by email" --output reset.json
```

This picks a form (`workflow templates` lists them), leaves out the security, test
and speed roles that the task does not need, and writes a file for you to read. With
`--max-cost-usd` it drops optional steps until the expected cost fits. Your own file
works too: `--template mine.json`, with `{{task}}` where the task goes. Steps see only
the text in the file, so put what they should work on into the task.

### Change a file after a run

```bash
youcisla-swarm workflow changes RUN reset.json
youcisla-swarm workflow run reset.json --reuse RUN
```

The first command shows which answers are out of date. The second keeps the others, so
they are not paid for again. It compares workflow files only, not the skills they use.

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
