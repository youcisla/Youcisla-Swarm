---
name: find-the-cause
description: "Debug an error, crash or wrong result: reproduce the bug and prove its cause before changing code. Use when something fails, breaks or stops working, or when asked to fix a bug."
version: 0.1.0
license: MIT
author: Youcisla Swarm Contributors
status: active
source: local
effects: [read, write, run]
---

# Find the Cause

A fix without a proven cause is a guess. It can hide the bug and add another one.

## Procedure

### 1 - Make it fail on demand

Find the smallest command or input that shows the bug. Note the exact message,
what was expected, and what happened. If it fails only sometimes, run it in a
loop and note how often. If you cannot make it fail, say so and collect more
facts. Do not fix it blind.

### 2 - Look at the first wrong thing

Go through the whole error, not only its last line. Follow the bad value back to
the place where it was still right. The cause sits between those two points.

### 3 - Narrow it down

Halve the distance each time. Check the value in the middle, remove half of the
input, or let git search the commits:

```bash
git bisect start HEAD v1.4.0      # bad first, good second
git bisect run python -m pytest -q tests/test_total.py
git bisect reset
```

Bisecting switches commits, so save or stash the user's open changes with their
agreement first.

### 4 - Prove one idea at a time

Say it as "X causes this, so if I change Y, Z will happen". Test that one
prediction. When it is wrong, undo the change before you try the next idea.
After three wrong ideas, stop and question what you took for granted.

### 5 - Fix the cause, and keep the proof

Turn the failing case into a test. See it fail, make the smallest fix, and see it
pass. Then look for the same mistake in other places and report what you find.

## Example

```text
Seen:     the invoice total is 0.00 for one customer
Guess 1:  the tax rate is missing. Predicted: rate is None. Found: 0.2. Wrong.
Guess 2:  the items are filtered out. Predicted: an empty list. Found: []. Right.
Cause:    the filter compares "EUR" with "eur" (billing/filter.py:18)
Proof:    test_total_ignores_case fails before the fix and passes after it
```

## Anti-patterns

- Changing several things at once, so nobody knows which one helped.
- Catching the error or adding a retry to make the message go away.
- Calling it fixed because the error did not come back once.
- Blaming the library, the network or the cache without a test that shows it.

## Composes With

- `test-that-can-fail` for the test that keeps the bug away.
- `re-verify-findings` when the bug comes from an old report.

## Verification Checklist

- [ ] The bug was reproduced, or the report says that it was not.
- [ ] The cause is named with a file and line, and a test of it.
- [ ] The failing case is now a test that failed before the fix.
- [ ] Changes from wrong ideas are gone.
