# Measuring and improving

What your runs cost, how to size and read a study, and how to change a skill on
evidence. Only `eval`, `compare` and workflow runs call a model. Everything else on this page
is free and works offline.

## Your own runs

```bash
youcisla-swarm measure runs --since 2026-12-01
```

| Column | Meaning |
| --- | --- |
| middle | Half of the successful runs were faster than this |
| slow end | 95% were faster. Shown from 20 runs on |
| $/success | All spend, failed runs included, divided by the runs that worked |
| $/good | The same, for runs that you or the judge rated. Your rating wins |

- A run without a known price is counted and left out of the money columns. It
  is never treated as free.
- "Worked" means that the call and its checks succeeded. It does not mean that
  the answer was right. Rate runs with `youcisla-swarm feedback` for that.
- Calls made by `eval` and `compare` are left out. Versions before 0.9.0 did
  not mark them, so older studies are still counted. Use `--since` to skip them.
- Runs with and without cached prompt tokens differ in other ways too, so their
  times are not a fair test of the cache.

## Size a study

```bash
youcisla-swarm measure sample-size --better 0.3 --worse 0.05
youcisla-swarm measure sample-size --pilot data/evals/RUN.json
```

The answer is the number of tasks, not of calls. Repeats make each task less
noisy and do not count as extra tasks. With `--pilot`, the shares and the price
come from a finished run, and one imaginary task is added to each outcome so
that a lucky small run does not promise too much.

## Read a study

```bash
youcisla-swarm measure report data/evals/RUN.json --out report.md --svg report.svg
```

The page gives the result, the cost per passed task, the times and the missing
data. A run without enough evidence gets no result and no chart.

## Change a skill

1. **Collect tasks.** `optimize tasks --out tasks.json` copies your own prompts.
   Keys, addresses, links, phone numbers and home folders are replaced. Names of
   people and companies are not found, so read every line. Then write a check in
   `expect` for each task, in place of the `verify` in [the example](eval-tasks.example.json).
2. **Make copies.** `optimize propose SKILL --out drafts` writes copies with one
   change each: a shorter description, or one section or rule left out. Text
   about safety, secrets or approval is never left out.
3. **Check routing.** `optimize routes drafts/NAME --prompts prompts.jsonl` shows
   which prompts find another skill. It calls no model.
4. **Test it.** `compare tasks.json --candidate drafts/NAME --max-cost-usd 5`
   answers ACCEPT, REJECT or INCONCLUSIVE.
5. **Use it.** `optimize adopt SKILL data/evals/RUN.verdict.json` replaces
   `SKILL.md`. It refuses anything but an ACCEPT, and any text that changed after
   the test.
6. **Undo it.** `optimize restore SKILL` puts the last text back.

If you test many copies, some will look better by luck. Test the winner again on
tasks it has not seen. `optimize history` lists every verdict, also the
rejected ones.

For a workflow, `optimize propose --workflow FILE --out drafts` writes it once
without each step that can go. `compare` does not test workflows. Run the copies
and see the cost per finished run in `measure runs`.
