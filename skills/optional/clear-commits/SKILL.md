---
name: clear-commits
description: "Group changed files into commits that each do one thing, with clear commit messages and a pull request description that a reviewer can check. Use when asked to commit, clean up a branch's history or open a pull request."
version: 0.1.0
license: MIT
author: Youcisla Swarm Contributors
status: active
source: local
effects: [read, write, run]
---

# Clear Commits

History is for the person who later asks why a line is there.

## Procedure

### 1 - Look at everything that changed

```bash
git status --short
git diff
git log --oneline -10
```

Leave out files you did not mean to change, build output, and anything secret.
Do not commit another person's open changes. Follow the style of the last commits.

### 2 - Group by reason

One commit has one reason, and the project works after it. Keep renames and
formatting apart from changes in behaviour. Use `git add <file>` for each group,
not `git add -A`.

### 3 - Say what and why

First line: what the commit does, in under 72 characters. Leave a blank line, and
then say why, if the diff does not show it. Name a ticket only if there is one.

### 4 - Describe the pull request

Say what changes for users, why, how it was checked, and what is still open.
Report the checks that ran, and say which did not. Point to the part that needs
the closest look.

### 5 - Ask before you publish

Commit and push when the user asked for it. Never rewrite commits that others may
have, and never force a push, unless the user agrees to exactly that.

## Example

```text
Bad:   fix stuff
Good:  Refuse refunds above the payment

       Support could refund twice when the first request timed out. The check
       now runs inside the transaction.
```

## Anti-patterns

- One commit named "updates" with five reasons in it.
- A message that repeats the file names.
- "All tests pass" when only some of them ran.
- Commented-out code kept just in case. Git already keeps it.

## Composes With

- `review-a-change` before the pull request.
- `keep-secrets-out` when settings files changed.

## Verification Checklist

- [ ] Each commit has one reason.
- [ ] No secret, build output or unrelated file is in it.
- [ ] The description names the checks that ran and the ones that did not.
- [ ] Nothing was pushed without the user's request.
