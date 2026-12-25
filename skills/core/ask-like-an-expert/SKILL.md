---
name: ask-like-an-expert
description: "Sharpen a request with four questions a top professional would ask: what is missing, the rawest source, the method, and the proof. Use when a task is large, vague or costly to get wrong, or when someone asks to improve a prompt."
version: 0.1.0
license: MIT
author: Youcisla Swarm Contributors
status: active
source: local
effects: [read]
---

# Ask Like an Expert

A request says what its author thought of. An expert also sees what is missing.
Spend a minute on that before the work, not an hour after it.

## When to Use

- The task is large, vague, or hard to undo.
- The result will be shown to others, or something will be decided with it.
- Someone asks for a better prompt.

Leave it out for small and clear tasks, such as a rename, a typo or a quick
fact. Do those at once, and say nothing about these questions.

## Procedure

### 1 - Answer four questions, one line each

1. **Missing:** what would a top professional in this field do here that was not
   asked for? Keep only what changes the result.
2. **Raw source:** what would they start from, instead of what was already
   summarised? Think of logs, code, data, recordings or the original text.
3. **Method:** which named method or tool would they use, and is it available
   here?
4. **Proof:** what, other than the user or you, would show that the result is
   right? For example a test, a count from another source, or a real user.

"Nothing to add" is a good answer. Do not invent a tool, a source or a check to
fill a line. If there is no independent proof, say so.

### 2 - Sharpen the request

Put the answers into the request, in the user's own words where you can. Keep
their goal, their limits and their tone. It should be about as short as before.

### 3 - Separate the task from the ideas

What the goal needs to work belongs to the task. Everything else is an offer:
name it in one line and do not do it. Ask first when an answer would change the
goal, the cost or the risk.

### 4 - Work from the sharper request

Say in one or two sentences what you added, and begin. If the user only wanted a
better prompt, show it and stop there.

### 5 - Use the proof

At the end, run the check from question 4 and report what it showed. If you could
not run it, say what is still unproven.

## Example

```text
Asked:      "Find out why sign-ups dropped last week."

Missing:    check that the counting did not change before blaming the product
Raw source: the sign-up table and the release log, not the dashboard
Method:     compare each step of the funnel by day, device and country
Proof:      the payment provider counts new customers on its own

Sharper:    "Find out why sign-ups dropped last week. Start from the sign-up table
            and the release log. First rule out a change in the tracking. Compare
            the funnel by day, device and country, and check the total against
            the payment provider."
Offered:    an alert for the next drop
```

## Anti-patterns

- Asking these questions about a one-line change.
- Playing a famous expert instead of naming what an expert would do.
- Building the extra ideas without asking.
- Showing a long analysis when the user wanted the work.

## Composes With

- `quality-protocol` lists the limits and picks the way of working.
- `measure-first` for questions that numbers can answer.
- `verify-first` for a single claim that must be checked.

## Verification Checklist

- [ ] Each of the four answers is one line, or "nothing to add".
- [ ] The user's goal and limits are unchanged.
- [ ] Extra ideas were offered and not done.
- [ ] The report says what the independent check showed, or that there was none.
