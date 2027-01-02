---
description: Do a task with the skills that fit it, then have the result checked
argument-hint: <task>
disable-model-invocation: true
---

Do this task:

$ARGUMENTS

1. If the task is large, vague or costly to get wrong, first sharpen it with the
   `ask-like-an-expert` skill. Skip this for a small, clear task.
2. Look through the installed `youcisla-swarm` skills. Load the one that fits
   best, and a second only if it covers a different part. If none fits, say so in
   one line and go on without.
3. Do the task the way the skill describes. Run the check it asks for, by itself
   and without a pipe, so that its result is clear.
4. Passing checks are not the end. Name what proves each part of the task. Then try
   to break the result: a bad or empty input, a stop half-way, a second run. Use it
   from the outside, the way a user does.
5. If the result is more than a small change, give the task and the names of the
   changed files to the `af-critic` agent. Fix what a `revise` or `reject` points
   out, once.
6. End with what you did, which skill you used, what the check showed, and what you
   could not check.
