---
name: safe-refactor
description: "Refactor working code in small steps while its behaviour stays the same. Use when asked to clean up, tidy, split, extract, move, rename or simplify code or a module that already works."
version: 0.1.0
license: MIT
author: Youcisla Swarm Contributors
status: active
source: local
effects: [read, write, run]
---

# Safe Refactor

A refactor changes the shape of the code and nothing that anyone can notice.

## Procedure

### 1 - Agree on the goal

Say what will be easier afterwards, such as "adding a payment type touches one
file". Without such a reason, leave the code alone.

### 2 - Pin down today's behaviour

Run the tests of that part and note the result. Where tests are missing, add some
that record what the code does today, odd results included. Report a bug that you
find. Do not fix it in the same step.

### 3 - Find everyone who uses it

Search for the name in code, settings, templates and docs. Look for names built
from text too. A public name needs its old form to keep working, or the user's
agreement to break it.

### 4 - Take one small step at a time

Do one kind of change: rename, move, extract, inline or delete. Run the tests.
Commit if the user wants commits. When a test fails, undo the step and take a
smaller one.

### 5 - Compare the ends

Run the same tests as in step 2. Look at the whole diff for changes in messages,
order, defaults, errors or speed. Any of these is a change in behaviour.

## Example

```text
Goal:    report.py builds and sends in one function. Split it, to test it alone.
Before:  14 passed, plus 2 new tests that record the current text
Step 1:  extract build_report()      16 passed
Step 2:  move it to builder.py       16 passed
Step 3:  delete the unused helper    16 passed
After:   the same text, byte for byte
```

## Anti-patterns

- Mixing a refactor with a new feature or a bug fix.
- Changing the tests to fit the new code. They are the proof.
- A rewrite in one go, with nothing that runs until the end.
- A new layer for a second case that does not exist yet.

## Composes With

- `test-that-can-fail` for the missing tests.
- `prompt-discipline` keeps the change to what was asked.

## Verification Checklist

- [ ] The goal is stated and reached.
- [ ] The same tests passed before and after.
- [ ] Every user of a changed name was found and updated.
- [ ] The diff holds no change in behaviour, or names each one.
