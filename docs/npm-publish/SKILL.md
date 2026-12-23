---
name: npm-publish
description: "Release Youcisla Swarm. Use when a finished change should ship in a new version, when a release stopped halfway, or when checking what the npm package contains."
version: 0.2.0
author: Youcisla Swarm Contributors
---

# npm-publish

The release workflow publishes every channel. [docs/releasing.md](../releasing.md)
describes it. The local script is for recovery only.

## Before a release

```bash
python scripts/check.py --all
bash scripts/publish.sh        # gates and a dry run, changes nothing
```

Read the file list in the dry run. It must have no `__pycache__/`, `plans/` or
rendered media.

## Version

| Change | Bump |
|---|---|
| Fixes, wording, a new skill or agent | patch |
| New features, or an install that behaves differently | minor |
| Something people rely on stops working | major |

`package.json` holds the version. `python scripts/sync-version.py` copies it
everywhere else.

## Release

Follow [docs/releasing.md](../releasing.md). No npm or PyPI token is needed: both
registries trust the workflow itself.

## Recovery

When the workflow cannot run, `bash scripts/publish.sh --publish` publishes to
npm only. It asks for a one-time code when two-factor login is on. See
`references/2fa-setup.md` and `references/troubleshooting.md`.

## Avoid

- Publishing from a tree with uncommitted changes.
- Skipping a failed gate.
- Reusing a published version. npm refuses it.
- Putting a one-time code or token into a file or into shell history.
