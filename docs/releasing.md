# Releasing Agent Foundry

This is the maintainer runbook for versioning, reserving, building, and
publishing. The release workflow is the only supported publish path. The local
`scripts/publish.sh` is an emergency fallback, not the default.

Last verified: 2026-12-18 against `scripts/release_state.py`,
`scripts/check.py`, `scripts/check_artifacts.py`, `scripts/package-release.py`
and `.github/workflows/release.yml`.

## Release model

- `package.json` is the single version source. `python scripts/sync-version.py`
  copies it to every surfaced file and `python scripts/sync-version.py --check`
  is a release gate.
- Releases run on every push to `main`, on `v*` tag pushes, and by manual
  `workflow_dispatch`. The concurrency group is `release-${{ github.repository }}`
  with `cancel-in-progress: false`.
- **Latest-wins coalescing:** GitHub's concurrency queue keeps one running and
  one pending run; a newer pending run replaces the older pending one. The
  newest pending run releases; superseded commits are recorded as `COALESCED`
  through the Actions run history and the commit range in the release notes.
  Strict per-commit release would need an external queue and is out of scope.
- **Source-first reservation:** the annotated tag `vV` whose message embeds the
  release manifest (`release-source-sha`, version, artifact hashes, workflow
  run/ref, release commit SHA, manifest hash) is the immutable reservation.
  `scripts/release_state.py` looks up reservations for the source SHA first.
  A retry reads the existing tag and reuses its version and manifest; it never
  recomputes and bumps. If no reservation exists, the version is chosen from
  the declared version and the highest npm/PyPI version, built on a release
  commit whose parent is the source commit, and reserved with an atomic
  `git push origin refs/tags/vV`. `main` is never pushed to.
- **Durable assets before publication:** the workflow creates or reuses a draft
  GitHub Release, uploads the exact npm tarball, wheel, sdist, and
  `release-manifest.json`, downloads them again, and verifies every digest.
  If assets are missing it rebuilds at the same version from the source commit;
  matching hashes are uploaded, a mismatch stops with
  `BLOCKED_ARTIFACT_RECOVERY`. Actions workflow artifacts are an ephemeral
  handoff only, never the recovery source.
- **Reconcile-only publish:** npm compares `dist.integrity` (SSRI SHA-512) and
  PyPI compares `urls[].digests.sha256` against the manifest. Present and
  matching is `SKIP_PRESENT`; present and mismatching is `COLLISION` (fail);
  absent is published and re-verified. Retry publishes only the missing
  registry at the same version. Both present and verified is `NO_CHANGE`.
- The draft GitHub Release is published only after both registries verify, or
  kept as draft while incomplete.
- **Activation gate:** publishing is gated by `vars.RELEASE_ENABLED` (default
  unset/false) and by the AF-009 evidence file `docs/plans/AF-009-evidence.md`
  having `status: CONFIRMED`. While disabled, the workflow only verifies,
  builds, runs `npm publish --dry-run` and `twine check`, prints digests, and
  stops. Enable only after AF-005 review, AF-009 evidence, independent review
  of workflow permissions, and explicit human authorization. Emergency disable:
  set `RELEASE_ENABLED` to `false`.
- The CI matrix does not run on tag pushes, so a tag starts only `release.yml`.
  Run `python scripts/check.py --all` before tagging.

## Prerequisites

Complete these once, before the first real release.

### 1. AF-009 trusted publisher rebind

Follow `docs/plans/AF-009-evidence.md` exactly. Summary (human, 2FA):

- npm (`npm trust` needs >= 11.15.0; publish needs >= 11.5.1):
  `npm trust list @youcisla/agent-foundry` →
  `npm trust revoke @youcisla/agent-foundry --id=<OLD_TRUST_ID>` →
  `npm trust github @youcisla/agent-foundry --repo youcisla/Youcisla-Swarm --file release.yml --allow-publish`
  → `npm trust list @youcisla/agent-foundry`.
- PyPI (web UI): add trusted publisher for `agent-foundry-runtime`, owner
  `youcisla`, repository `Youcisla-Swarm`, workflow `release.yml`, environment
  `pypi`; verify it, then remove the old-repository publisher.
- MCP registry: confirm `mcp-publisher login github-oidc` resolves the
  `io.github.youcisla` namespace.

A dry run does not verify OIDC; only a controlled, authorized first publish
does. Record the evidence and change `status` to `CONFIRMED` only then. Publish
stays blocked while the rebind is incomplete.

### 2. GitHub Packages

The package is published at
`https://github.com/youcisla/Youcisla-Swarm/pkgs/npm/agent-foundry`. The
`npm-github` job needs `packages: write` and uses the workflow-scoped
`GITHUB_TOKEN`; no personal npm token is used.

### 3. Environments and approvals

Create or confirm both `release` and `pypi` environments with required
reviewers. The `release`, `npm-publish`, `npm-github`, `mcp`, and
`finalize-release` jobs use `environment: release`; `pypi-publish` uses
`environment: pypi`. The `release` job also requires
`vars.RELEASE_ENABLED == 'true'` and a `CONFIRMED` AF-009 evidence file. With
required reviewers configured on `release` and `pypi`, a tag push by a
collaborator cannot publish without human approval.

### 4. Branch and tag rules

Protect `main`: require pull requests and CI checks, block force pushes and
deletion. The release workflow never pushes to `main`; it creates a local
release commit whose parent is the source SHA and pushes only
`refs/tags/vV`. Protect `v*` tags: restrict creation to the release workflow
or maintainers, block updates and deletion. If a ruleset blocks the workflow
actor, the workflow fails safely; it must not force-push or bypass protection.

### 5. No long-lived registry tokens

Required repository secrets: none for npm or PyPI. `GITHUB_TOKEN` is provided
by Actions. `npm-github` uses `GITHUB_TOKEN` as a registry auth token for
GitHub Packages only. If a workflow asks for `NPM_TOKEN` or a PyPI API token,
the workflow is wrong.

## Attestation boundary

Local HMAC signatures and manifests (`foundry attest`) provide local integrity
only. They are not publisher authentication. Publisher identity comes from npm
OIDC/provenance, PyPI trusted publishing attestations, and the MCP registry
GitHub OIDC login.

## Version policy

- Patch: fixes, documentation, security pins that do not change the public API.
- Minor: new skills, new commands, new optional behavior.
- Major: removed commands, changed configuration keys, incompatible schema.
- Pre-1.0 minor releases may contain breaking changes; call them out in
  `CHANGELOG.md`. Never hand-edit version strings outside `package.json`.
- Never reuse a published version; a version is immutable once published.

## Dry run

Pushing to `main` runs the verification job and stops while publishing is
disabled. A manual dry run:

```bash
gh workflow run release.yml -f dry_run=true
```

The dry run must:

- run every gate through `python scripts/check.py --all`, `nox.sh`, and
  generated-output drift checks;
- build the Python sdist and wheel and run `twine check`;
- run `npm pack --dry-run`, `npm publish --dry-run`,
  `python scripts/check-package.py --require-npm`, and
  `python scripts/check_artifacts.py`;
- print artifact digests and create no commit, tag, registry version, or
  GitHub Release.

The npm package is an **installer distribution**: it must contain the installer
entry point and wrappers, `skills/`, `agents/`, the adapter assets the
installer reads, `AGENTS.md`, `docs/harness-compatibility.md`, and legal/user
files. It must not contain `agent_foundry/` Python sources, the maintainer
`hooks/` directory, or any `__pycache__`/`.pyc` artifact. The contract lives in
`scripts/check-package.py`; a violation blocks release. The wheel and sdist are
built from `agent_foundry/` only and asserted by the packaging gate.

## Real release

After prerequisites and authorization:

```bash
gh variable set RELEASE_ENABLED --body true
# push to main, or trigger manually:
gh workflow run release.yml -f dry_run=false
```

Jobs:

1. `verify`: gates and dry-run build (no mutations).
2. `release`: source-first reservation, version build, draft Release, durable
   assets, manifest verification. This is the only job with `contents: write`
   besides `finalize-release`.
3. `npm-publish`: reconcile-only npm publish (`id-token: write`, `release`
   environment).
4. `npm-github`: exact tarball to GitHub Packages (`packages: write`, `release`
   environment).
5. `pypi-publish`: reconcile-only trusted publishing (`id-token: write`, `pypi`
   environment).
6. `mcp`: MCP registry reconcile after PyPI (`id-token: write`, `release`
   environment; skips publish when the version is already present).
7. `finalize-release`: re-verifies npm and PyPI digests and publishes the draft
   GitHub Release only when both match (`release` environment).

## Inputs and artifacts

- `scripts/release_state.py` computes manifest/tag messages, resolves
  reservations, verifies assets, and produces npm/PyPI reconcile decisions.
- The release workflow's release assets are the npm tarball, wheel, sdist,
  `release-manifest.json`, and `release-notes.md`. Integrity comes from the
  hashes embedded in the manifest; the workflow does not upload `SHA256SUMS` or
  skill/agent archives. `scripts/package-release.py` can still build
  deterministic local archives (`agent-foundry-core-skills.zip`,
  `agent-foundry-optional-skills.zip`, `agent-foundry-agents.zip`) for manual
  distribution; they contain tracked skill, agent, and license files.
- There is no committed `uv.lock`; the enforced lock is `requirements-ci.txt`
  installed with `--require-hashes`. A local `uv.lock` is ignored and must
  never be attached to a release.

## Recovery

| Failure point | What exists | Recovery |
|---|---|---|
| `verify` fails | Nothing published | Fix and push again |
| `release` fails before tag push | Nothing published | Fix and push again |
| Reservation retry exhausted / conflicting reservations | No registry version | Inspect `v*` tags; `CONFLICTING_RESERVATIONS` needs manual resolution; never force-update a tag |
| npm succeeds, PyPI fails (A) | Reservation tag + durable assets + npm version | Rerun; npm reports `SKIP_PRESENT`, PyPI publishes the same version |
| PyPI succeeds, npm fails (B) | Reservation tag + durable assets + PyPI version | Rerun; PyPI reports `SKIP_PRESENT`, npm publishes the same version |
| A newer release exists while an older one is incomplete (C) | Both tags | Retry the older source; its existing reservation is reused, never bumped |
| Actions workflow artifacts expired (D) | Draft GitHub Release assets + tag | Rerun downloads the preserved assets and verifies against the manifest |
| Assets missing and rebuild differs (E) | Reservation tag only | Stops with `BLOCKED_ARTIFACT_RECOVERY`; manual recovery required, never substitute hashes |
| Two reservations for one source SHA (F) | Both tags | Stops with `CONFLICTING_RESERVATIONS`; human resolves |
| Duplicate execution after completion (H) | Published version | Both registries `SKIP_PRESENT`, draft already published -> `NO_CHANGE` |
| npm/PyPI digest mismatch | Existing version | `COLLISION`; stop and investigate. Never overwrite |

**Registry recovery is not Git rollback.** `git revert` restores source and
workflow only. For a defective published release: npm `deprecate` plus a patch
release (unpublish only within roughly 72 hours and only with low dependent
impact; a version can never be reused); PyPI `yank` plus a patch release
(deletion is permanent; PEP 763 limits deletion to ~72 hours). Never
auto-unpublish or auto-delete. Partial releases are resumed by rerunning the
same version through reconciliation.

Safe rollback order for a bad release-automation change:

1. revert the source/workflow commits;
2. set `RELEASE_ENABLED=false`;
3. complete any trusted-publisher rollback by hand if required;
4. rerun an incomplete release at the same version to reconcile missing
   registries;
5. for a defective artifact, deprecate/yank and publish a patch.

## Migration and deprecation windows

- Skill and plugin layouts stay backwards compatible within a minor release;
  breaking renames require a deprecation note in `CHANGELOG.md` and at least
  one minor release with the old path documented before removal.
- Registry deprecations (`npm deprecate` / PyPI yank) are applied only by a
  human with explicit authorization; they are never automatic in CI.
- A deprecated install path remains usable until the next major release; users
  are directed to the replacement in release notes and compatibility docs.
- Migration steps for existing installs must state what is preserved
  (`config.toml`, unmanaged skill directories, third-party hooks) and how to
  roll back to the previous released version.

## Troubleshooting

- **Install conflicts:** run `node scripts/install.js --dry-run` to inspect
  targets; modified or unmanaged skill directories are preserved, not deleted.
- **Config parse errors:** check `config.toml` against strict validation or
  rerun `agent-foundry init --force` after backing up custom settings.
- **Offline environments:** local CLI, router, work-map and validation helpers
  make no required network/model calls; set `RELEASE_ENABLED=false` to keep
  publishing disabled.
- **Release recovery:** use the table above and the safe rollback order; never
  reuse a published version or substitute artifact hashes.

## Verification

```bash
npm view @youcisla/agent-foundry version
curl -fsSL https://pypi.org/pypi/agent-foundry-runtime/json | jq -r .info.version
gh release view "v$VERSION"
```

Also check GitHub Packages version, MCP Registry entry
`io.github.youcisla/agent-foundry`, npm provenance, PyPI attestations,
`release-manifest.json` hashes against downloaded assets, `npm audit
signatures` in a clean directory, and `pip-audit` in a clean environment.

## Security checklist

- Confirm `pyproject.toml` pins `litellm==1.106.2` or a later reviewed version
  (1.107.0 was compromised on 2026-10-21).
- Run `pip-audit`; update the hashed lock deliberately, never with `latest`.
- Confirm no workflow uses a floating action tag and all actions are pinned to
  full SHAs.
- Confirm no workflow references `NPM_TOKEN` or a PyPI API token.
- Confirm third-party installers are pinned and checksum-verified (the MCP
  publisher download is SHA-256 pinned in the workflow).
- Confirm release assets include `release-manifest.json` (with npm tarball,
  wheel, and sdist hashes); `SHA256SUMS` is not published by this workflow.
- If a contributor installed a compromised package, rotate npm tokens, PyPI
  tokens, GitHub PATs, SSH keys, cloud keys, and `.env` secrets; check
  `.claude/` and `.vscode/` for injected hooks and remove `.pth` persistence.

## Branch cleanup

- `main`: release branch; receives source pushes and runs the gated release.
- `dev`: keep only if actively used.
- Older backup branches: archive with an annotated tag before deleting; confirm
  the tag exists on the remote first.

## First release notes

`0.6.0` closed the gap from the published `0.4.2`: 41 skills (31 core, 10
optional), 3 agents, evidence and cache-integrity changes, the LiteLLM security
pin, and package metadata for npm, GitHub Packages, and PyPI. After a release,
update repository description, topics, social preview, and latest release, and
add registry links to the site/README.
