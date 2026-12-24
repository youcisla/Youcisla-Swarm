---
name: prove-the-speedup
description: "Prove that a performance change really is faster: try it in a separate copy, alternate old and new runs, compare the output, and report the time saved with the memory cost. Use when a speedup needs proof, or when a faster version is ready to compare with the old one."
version: 0.1.0
license: MIT
author: Youcisla Swarm Contributors
status: active
source: local
category: optional
tags: [youcisla-swarm, performance, benchmark, speedup, profiling]
platforms: [linux, macos, windows]
effects: [read, write, run]
prerequisites: [command:git, command:python|python3]
---

# Prove the Speedup

A change is faster only when repeated runs show it, the output is the same, and
the difference is larger than the noise of the machine.

## Procedure

### 1 - Choose the command

Pick one command that shows the slowness and ends by itself, with real input.
Aim for 0.2 to 10 seconds. It must give the same output every time, touch only
data you can lose, and make no paid calls.

### 2 - Find where the time goes

Profile the command with the tool of its language, for example
`python -m cProfile -s cumtime bench.py` or `node --cpu-prof bench.js`. Name the
function that costs the most. Do not guess from reading the code.

### 3 - Make a separate copy

```bash
git worktree add --detach ../speed-copy HEAD
```

The copy holds committed files only. If the project has uncommitted changes,
ask before you commit or stash them. Give the copy the same dependencies,
settings and data as the project.

### 4 - Change one thing in the copy

Leave the project as it is. Then check that the copy runs its own code: print
the path of the changed module from inside the copy. An installed package or an
absolute path can load the old code without a warning.

### 5 - Compare

The script `prove_speedup.py` is in the `scripts` folder next to this file.
Run it with its full path:

```bash
python <skill folder>/scripts/prove_speedup.py --old . --new ../speed-copy -- python bench.py
```

It runs the old code, the new code and the old code again in turn, and compares
their output. The second old run shows the noise.

### 6 - Test and report

Run the project's tests in the copy. Then report the diff, the command, and the
whole result of the script. Name the inputs that were not tried. Ask before you
apply the change to the project.

Afterwards, remove the copy you made with `git worktree remove ../speed-copy`.
If git refuses because of changed files, save the diff first and ask.

## Reading the verdict

| Verdict | Exit | What to do |
|---|---|---|
| `faster` | 0 | Report it, with the memory cost |
| `not proven` | 1 | Say so. Keep the old code, or find a larger cost |
| `rejected` | 1 | The new version failed or its output changed. Fix it first |
| `cannot compare` | 2 | The old version failed or varies. Fix the command |

`not proven` is a normal result. Do not repeat the run until it passes, and do
not lower the limits after you have seen the numbers.

## Example

The same program copied twice, with no change at all:

```
Verdict: not proven (the difference is not larger than the noise)
Time:    692.67 ms before, 633.48 ms after
Saved:   8.2% (95% range -18.2% to 15.5%)
Noise:   32% between two runs of the same old code
Memory:  +0% at the peak
```

One quick before-and-after run could have reported this as 8% faster.

## Anti-patterns

- Timing the old version once, then the new one once.
- Running all old runs first. The machine may be warmer or busier by then.
- Calling a version faster when its output changed.
- Ignoring part of the output to get a pass. `--ignore` is for text such as
  times and dates, and the report shows it.
- Reporting the time saved without the memory it costs.

## Composes With

- `measure-first` finds out what is worth making faster.
- `verify-first` checks claims that are not about speed.

## References

- [options and limits](references/details.md)

## Verification Checklist

- [ ] A profile names the function that was changed.
- [ ] The copy was shown to run its own code.
- [ ] The report has the diff, command, verdict, time, noise and memory.
- [ ] The tests pass in the copy.
- [ ] The project was not changed before the user agreed.
