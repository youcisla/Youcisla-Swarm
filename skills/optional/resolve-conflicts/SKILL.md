---
name: resolve-conflicts
description: "Resolve git merge conflicts by keeping what both sides meant, and test the result. Use when a merge, rebase or cherry-pick stops with conflicts, or a branch no longer merges."
version: 0.1.0
license: MIT
author: Youcisla Swarm Contributors
status: active
source: local
effects: [read, write, run]
---

# Resolve Conflicts

A conflict means two people changed the same place for two reasons. Find both
reasons before you choose any lines.

## Procedure

### 1 - See where you are

```bash
git status
git diff --name-only --diff-filter=U
git log --merge --oneline -p -- path/to/file
```

In a merge, "ours" is your branch. In a rebase it is the other way round: "ours"
is the branch you are moving onto.

### 2 - Say what each side wanted

For each conflict, say in a few words what each side changed compared with the
common version, and why. Commit messages and tickets help. When both reasons
cannot be true together, ask the user. That is a product decision.

### 3 - Combine the reasons

Build a version that does both. It is often neither side as it stands. Never take
one whole side for a file unless the other side's change is no longer needed.

- **Lock files and built files:** solve the source, then build them again.
- **Deleted here, changed there:** find where the code went, and apply the change
  there.

### 4 - Look past the markers

Git merges without a conflict when one side renames a function and the other adds
a call to the old name. Search for names that either side renamed or removed.

### 5 - Check and finish

Search for left-over markers, build, and run the tests of both sides. Then
continue the merge. To start again, use `git merge --abort` or
`git rebase --abort`. Do not force a push without agreement.

## Example

```text
Ours:    total() rounds to 2 decimals     (invoices showed 3)
Theirs:  total() subtracts the discount   (new feature)
Result:  subtract the discount, then round
Checked: both sides' tests pass, 21 in all; no markers left
```

## Anti-patterns

- Taking all of one side to make the message go away.
- Keeping both blocks one after the other, so the work is done twice.
- Mixing in other changes. They hide inside the merge.

## Composes With

- `test-that-can-fail` when no test covers the combined behaviour.

## Verification Checklist

- [ ] Both sides' reasons are named for each conflict.
- [ ] No conflict markers are left.
- [ ] Built files were made again and not merged by hand.
- [ ] The tests of both sides pass.
