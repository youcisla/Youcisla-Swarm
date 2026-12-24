---
name: update-a-dependency
description: "Upgrade a package, framework or language version with its breaking changes known, the result tested and a way back. Use when asked to update or bump a dependency, move to a new version, or fix a vulnerable package."
version: 0.1.0
license: MIT
author: Youcisla Swarm Contributors
status: active
source: local
effects: [read, write, run, network]
---

# Update a Dependency

An update is a change to your code that somebody else made. Look at it first.

## Procedure

### 1 - Know where you are

Find the version that is really installed, from the lock file and not from memory.
See who needs it: your code, or another package. Run the tests now, so that old
failures are not blamed on the update.

### 2 - Find out what changed

Look at the project's own changelog and upgrade guide, for every version between
yours and the new one. List the breaking changes that touch code you use. For a
security fix, find the lowest version that has it.

### 3 - Update one thing

Use the package manager, so the lock file changes too:

```bash
npm install express@5.1.0
python -m pip install "django==5.2.4"
```

Update packages together only when they must match. Look at the lock file's diff.
A new package, or one with a new install script, needs a closer look.

### 4 - Adapt and test

Fix what the guide names, and search for the old names. Run tests, type checks and
the build. Start the program, and use the part that depends on the library.
Look for new warnings: they are the next breaking change.

### 5 - Keep a way back

Keep the update in its own commit. Say how to undo it, and what cannot be undone,
such as a changed database.

## Example

```text
Package:  a PDF library, 3.1.0 to 4.0.2, used in invoices/render.py only
Breaking: render() is now async (4.0.0); Node 18 support dropped (4.0.0)
Changed:  2 calls now use await
Checked:  38 tests pass; one invoice opened and compared by eye
Undo:     revert this commit
```

## Anti-patterns

- Updating everything at once and searching for the one that broke.
- Forcing the install past a conflict without knowing what conflicts.
- Trusting that a small version number means a small change.
- Changing the lock file by hand.

## Composes With

- `find-the-cause` when something breaks after the update.
- `clear-commits` for a commit that is easy to undo.

## Verification Checklist

- [ ] The old and new versions are named, from the lock file.
- [ ] The breaking changes that apply are listed with their source.
- [ ] Tests ran before and after.
- [ ] The way back is written down.
