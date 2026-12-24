---
name: review-a-change
description: "Review code changes, a diff or a pull request (PR), and report the problems that matter, most serious first, each with proof. Use when asked for a code review, or to check changes before they are merged."
version: 0.1.0
license: MIT
author: Youcisla Swarm Contributors
status: active
source: local
effects: [read, run]
---

# Review a Change

A review finds what would hurt users. It is not a list of everything you would
have done differently.

## Procedure

### 1 - Learn what it should do

Look at the request, the ticket and the description. Say in one sentence what the
change should do. If the code does something else, that is the first finding.

### 2 - Look at the whole change

```bash
git diff --stat main...HEAD
git diff main...HEAD
```

Open the changed functions in full, and the places that call them. A diff hides
the line that should have changed and did not.

### 3 - Go through it in this order

1. **Wrong results:** empty, missing, very large or repeated input; errors that
   disappear; two runs at the same time.
2. **Safety:** who may call it, where outside input goes, secrets, deleted data.
3. **Broken promises:** changed names, formats or defaults that others rely on.
4. **Tests:** would they fail without the change?
5. **Upkeep:** only what will confuse or cost the next person.

### 4 - Prove each finding

Name the input and the wrong result it gives. Run it when you can. If you cannot
say how it fails, ask a question and do not report a bug.

### 5 - Report

Most serious first. For each one give the place, the failure and a possible fix.
Keep matters of taste out, or put them last under one heading. If you found
nothing, say so and name what you did not check.

## Example

```text
1. Must fix  api/orders.py:42
   Two requests at once can both take the last item. The stock is checked
   before the lock. Shown with two parallel calls: stock ends at -1.
   Fix: check it inside the lock.
2. Question  api/orders.py:60
   Is a price of 0 allowed? The old code refused it.

Not checked: the mobile client that calls this.
```

## Anti-patterns

- Ten notes on naming and none on the bug.
- "This might be a problem" without an input that shows it.
- Approving because the tests are green, without looking at what they test.
- Changing the code during a review nobody asked you to fix.

## Composes With

- `re-verify-findings` before you act on somebody else's review.
- `keep-secrets-out` when the change touches keys or settings.

## Verification Checklist

- [ ] The purpose of the change is stated.
- [ ] Every bug names a place, an input and a wrong result.
- [ ] Findings are in order of harm.
- [ ] The parts that were not checked are listed.
