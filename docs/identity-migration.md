# Repository identity migration

The repository slug was renamed from `youcisla/Agent-Foundry` to
`youcisla/Youcisla-Swarm`. Only the repository slug changed.

## Recorded decision

- **Product display name unchanged:** the display name remains "Agent Foundry"
  (and "Youcisla-Swarm" remains the repository name). No display text, skill
  bodies, or product branding was renamed.
- **Repository slug only:** live repository URLs, install URLs, badges, plugin
  manifests, and release documentation now point at
  `https://github.com/youcisla/Youcisla-Swarm`.

## Consequences

- **MCP registry name unchanged:** `io.github.youcisla/agent-foundry` stays the
  registered MCP server name in `server.json` and the package manifest. Only the
  `repository.url` in `server.json` moved to the new repository slug. Existing
  registry consumers continue to resolve the same name; the MCP publisher login
  still targets the `io.github.youcisla` namespace.
- **Skills independent of repository slug:** skill names, descriptions, and
  bodies do not depend on the repository slug; the AF-008 migration itself
  rewrote nothing under `skills/`. Later AF-002 trigger-description rewrites
  are tracked separately.
- **Package names unchanged:** `@youcisla/agent-foundry` on npm and
  `agent-foundry-runtime` on PyPI keep their names. Their trusted publishers
  still need the repository-level rebind tracked separately by the release
  runbook; PyPI matches the literal `owner/repo`.
- **npm provenance:** npm compares `package.json` `repository.url` with the
  repository the release workflow runs in. A mismatch fails publishing with
  E422. `repository.url` and `bugs.url` must keep pointing at
  `youcisla/Youcisla-Swarm`, the repository GitHub Actions checks out.

## Allowlist

Allowlist entries are **path plus reason only**; there are no pattern or line
allowlists. Every allowlisted file is historical documentation, the migration
record, an intentional test fixture, or the scanner itself. Live operational
paths (manifests, README/INSTALL/SECURITY, installers, workflow files, plugin
manifests, generated `web/` output, and live docs) may never be allowlisted; the
scanner rejects such an allowlist entry. The scanner also fails when an
allowlisted file no longer contains the legacy slug, so stale entries are
removed rather than left behind.

| Path | Reason | Why it is historical |
| --- | --- | --- |
| `docs/identity-migration.md` | Migration record: documents the legacy repository slug and its allowlist. | This document intentionally records the old slug and the migration decision. |
| `docs/plans/MASTER_IMPLEMENTATION_PLAN.md` | Historical plan: records the legacy repository slug in the rename context. | The plan records the rename as background; it is not an operational URL source. |
| `scripts/check-identity.py` | Scanner source: contains the legacy slug literal and regex patterns it detects. | The scanner must name the legacy slug and patterns it matches. |
| `tests/test_identity_migration.py` | Identity scanner tests: fixtures intentionally contain the legacy repository slug. | Test fixtures exercise legacy URL variants and allowlist behavior. |

## Migration scope and maintenance

- Live URL references were migrated in `package.json`, `pyproject.toml`,
  `server.json`, `README.md`, `INSTALL.md`, `SECURITY.md`, release/launch/publish
  documentation, plugin manifests, the dot-directory skill entrypoints, and the
  static-site generator. Generated `web/` outputs are rebuilt from the generator
  rather than hand-edited.
- `scripts/check-identity.py` derives the current slug from
  `git remote get-url origin` (accepting `https://`, `git+https://`,
  `git@github.com:`, and `ssh://` forms), scans tracked files offline for all
  legacy URL variants (including case-insensitive, `raw.githubusercontent.com`,
  `api.github.com`, `codeload.github.com`, and bare `owner/repo` forms), and
  reports the file, line, variant, URL host, and path for every hit. It does not
  match the unchanged package name `@youcisla/agent-foundry` or MCP registry name
  `io.github.youcisla/agent-foundry`.
- To fix a new hit, update the operational file to `youcisla/Youcisla-Swarm`
  instead of allowlisting it. Add an allowlist entry only for genuinely
  historical records, tests, or the scanner, with a non-empty reason; remove the
  entry when the legacy slug disappears from that file.
- Run `.venv/Scripts/python.exe scripts/check-identity.py` (or
  `python scripts/check-identity.py --json`) from any directory; it is also part
  of the fast gate set in `scripts/check.py`.
