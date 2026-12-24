---
name: explain-the-code
description: "Explain what code really does, with the files and lines that prove it. Use when asked how a function, file, module or codebase works or what it does."
version: 0.1.0
license: MIT
author: Youcisla Swarm Contributors
status: active
source: local
effects: [read]
---

# Explain the Code

Explain what the code does, not what its names promise.

## Procedure

### 1 - Find out who asks and why

A new colleague needs the overview. Someone who is about to change a line needs
the details around it. If you cannot tell, give a short overview and offer more.

### 2 - Follow one real path

Start where it begins: a route, a command, a button or a test. Follow one normal
request to its end and note the files on the way. Then look at what happens when
something goes wrong.

### 3 - Check names and comments against the code

`validate_user` may also save the user. When a comment and the code disagree, the
code is right. Say that they disagree.

### 4 - Explain from the outside in

1. One sentence: what it is for.
2. The path, in three to six steps, each with its file and line.
3. What it stores, and what it calls outside the project.
4. What is surprising, or easy to break.

Use the project's own words and explain each one once. Mark what you inferred.

## Example

```text
This job emails customers whose card expires soon.

1. A timer starts it every night          jobs/schedule.py:12
2. It finds cards that expire in 30 days  jobs/cards.py:40
3. It skips customers already told        jobs/cards.py:55
4. It sends through the mail service      mail/client.py:20

Surprising: step 3 looks at the last 7 days only, so a customer can get
several emails before the card expires.
Not sure: I did not find where the timer is turned off for tests.
```

## Anti-patterns

- Going through the file line by line.
- Explaining a well-known library and not this project's use of it.
- Hiding a gap behind "it handles the data".
- Suggesting a rewrite when the question was how it works.

## Composes With

- `verify-first` when a claim about the code will decide something.

## Verification Checklist

- [ ] The first sentence says what it is for.
- [ ] Each step names a file and line that was opened.
- [ ] Guesses are marked as guesses.
