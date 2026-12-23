---
name: npm-publish-automation
description: "How the automated release of Youcisla Swarm works. Use when the release workflow fails, or before changing it."
version: 0.2.0
author: Youcisla Swarm Contributors
---

# npm-publish-automation

One workflow, `.github/workflows/release.yml`, builds each file once and publishes
it to npm, GitHub Packages, PyPI, the MCP registry and a GitHub release.

- Pull requests run `.github/workflows/quality.yml`. They never publish.
- npm and PyPI use trusted publishing. There is no `NPM_TOKEN` to create, renew
  or leak. If one exists from an earlier setup, delete it.
- A release that stopped halfway can be run again. Channels that already have the
  version are skipped.

Setup, the release steps and recovery are in
[docs/releasing.md](../../releasing.md). Details about the GitHub Packages copy
are in `references/ci-pipeline.md`.
