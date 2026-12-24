---
name: keep-secrets-out
description: "Find passwords, tokens, API keys and other sensitive data in code, logs or git history, and handle a leak without spreading it. Use when a secret was pushed or shared, or before a repository becomes public or open source."
version: 0.1.0
license: MIT
author: Youcisla Swarm Contributors
status: active
source: local
effects: [read, write, run]
---

# Keep Secrets Out

A secret that left your computer is no longer secret. Deleting it does not help.
Only a new one does.

## Procedure

### 1 - Search without showing

List the files, never the values. What you print can end up in a log:

```bash
git grep -lIE 'PRIVATE KEY-----|(api[_-]?key|secret|password|token) *[:=]'
git log --all --oneline -- .env '*.pem' '*.key'
```

If the project has a secret scanner, use it with its option that hides values.
Look in settings, test data, notebooks, CI logs and built files too.

### 2 - Sort what you found

An example value, a public key or a variable name is not a leak. For a real one,
note the kind, the place, who could see it, and since when. Refer to it by place,
such as `settings.py:14`. Never repeat it, and never try it out.

### 3 - Replace it first

Tell the user at once. Its owner makes a new secret at the service, puts it in
place, and turns the old one off. Then they check the service's log for use by
others. You cannot do this for them, and you do not need to see the new value.

### 4 - Take it out of the code

Load the value from the environment or the project's secret store. Stop with a
clear message when it is missing. Add the file to `.gitignore`, and keep an
example file with names and no values.

### 5 - Decide about the history

Cleaning the history rewrites every commit, and copies stay with others. Do it
only after step 3, and only if the user agrees to exactly that.

## Example

```text
Found:    a mail service key, settings.py:14, pushed 9 days ago, public repository
Now:      ask the owner to create a new key and turn off this one
In code:  MAIL_KEY comes from the environment; .env is ignored
History:  not rewritten. The old key no longer works.
```

## Anti-patterns

- Showing the secret in the answer, a commit message or a ticket.
- Deleting the line, committing, and calling it solved.
- Rewriting history first, while the key still works.

## Composes With

- `clear-commits` for a last look before each commit.

## Verification Checklist

- [ ] No secret value appears in the answer or in any output.
- [ ] The owner was told to replace each real leak.
- [ ] The code no longer holds the value and fails clearly without it.
- [ ] The history was changed only with the user's agreement.
