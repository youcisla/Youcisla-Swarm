# Releasing Youcisla Swarm

This is the maintainer runbook for versioning, tagging, and publishing. The
release workflow is the only supported publish path. The local
`scripts/publish.sh` is an emergency fallback, not the default.

Last verified: 2026-12-23 against `scripts/check.py`, `scripts/check_artifacts.py`,
`scripts/package-release.py` and `.github/workflows/release.yml`.

## Release model

- `package.json` is the single version source.
- `python scripts/sync-version.py` copies that version into every surfaced file.
- `python scripts/sync-version.py --check` is a release gate.
- A release is an annotated `vMAJOR.MINOR.PATCH` tag plus a GitHub Release.
- Tags and releases are created by `.github/workflows/release.yml`.
- Publishing happens in the same workflow run that creates the tag. A tag
  pushed with the workflow `GITHUB_TOKEN` does not trigger another workflow, so
  splitting creation and publishing would create a tag with no publish.
- A push to `main` releases nothing unless [release on push](#release-on-push) is on. It
  is off.
- Files are built once, signed and stored before the first registry gets anything.
- The CI matrix does not run on tag pushes (`push` lists branches only), so a tag starts
  only `release.yml`; run `python scripts/check.py --all` before tagging.

## Prerequisites

Complete these once, before the first real release.

### 1. PyPI trusted publishers

Two projects are published, each with the same settings: owner `youcisla`,
repository `Youcisla-Swarm`, workflow `release.yml`, environment `pypi`.

- `youcisla-swarm`: does not exist before the first release. Add a *pending*
  publisher on <https://pypi.org/manage/account/publishing/>. The first release
  then creates the project. PyPI has no API for this, and a pending publisher
  does not reserve the name.
- `agent-foundry-runtime`: the old name. Its publisher already exists and is used
  once more, for 0.8.0 from `compat/agent-foundry-runtime`.

### 2. npm trusted publisher

npm can only trust a workflow for a package that exists, so the first version is
published by hand. Use a pre-release, and restore `package.json` afterwards:

```bash
git switch main && git pull
npm pkg get name        # must print "@youcisla/youcisla-swarm"
npm login
npm version 0.8.0-rc.0 --no-git-tag-version
npm publish --access public --ignore-scripts --tag next
git checkout -- package.json
npm trust github "@youcisla/youcisla-swarm" --repo youcisla/Youcisla-Swarm --file release.yml --allow-publish
```

The quotes around package names are needed in PowerShell. `npm trust` needs npm 11.15 or later and two-factor authentication. The trusted
publisher expires when it is not used within 2 days, so run the release soon.
Every field is case-sensitive, and `repository.url` in `package.json` must match
the repository exactly, or npm rejects the publish. A dry run cannot verify
either registry's publisher settings: only a real publish does.

After the first release, point users of the old package to the new one:

```bash
npm deprecate "@youcisla/agent-foundry" "Renamed to @youcisla/youcisla-swarm"
```

Do not create an `NPM_TOKEN` secret. The workflow uses OIDC. GitHub Packages is
a separate target and uses the workflow-scoped `GITHUB_TOKEN`.

### 3. GitHub Packages

The first release creates the package at:

`https://github.com/youcisla/Youcisla-Swarm/pkgs/npm/youcisla-swarm`

The `npm-github` job needs `packages: write`. Confirm the package settings
allow the repository workflow to publish. This job does not use a personal npm
token.

### 4. Environments and approvals

Create or confirm:

- `pypi`: required reviewers enabled.
- `release`: optional, but recommended if npm is configured to require it.

A tag push by a collaborator must not publish without human approval.

### 5. Branch and tag rules

Protect `main`:

- Require a pull request before merging.
- Require the CI checks.
- Block force pushes.
- Block deletion.
- Allow the release identity to push the version commit, or switch to a
  version pull request if branch protection does not allow a bypass.

Protect `v*` tags:

- Restrict creation to the release workflow or maintainers.
- Block updates and deletion.

### 6. No long-lived registry tokens

Required repository secrets: none for npm or PyPI. `GITHUB_TOKEN` is provided
by Actions. If a workflow asks for `NPM_TOKEN`, the workflow is wrong.

## Version policy

- Patch: fixes, documentation, security pins that do not change the public API.
- Minor: new skills, new commands, new optional behavior.
- Major: removed commands, changed configuration keys, incompatible schema.
- The project is pre-1.0. A minor release may still contain a breaking change;
  call it out explicitly in `CHANGELOG.md`.
- Do not hand-edit version strings outside `package.json`. Run
  `python scripts/sync-version.py` after every bump, then
  `python scripts/gen-metrics.py`.
- With `bump` set to `patch`, `minor` or `major`, the workflow does all of this
  and moves the waiting changes (`changes/*.md` and the changelog's `Unreleased`
  section) below the new version. With `bump=none`, run
  `python scripts/release_plan.py collect --version X.Y.Z` yourself first. A dry run does the same bump in its own
  checkout and commits nothing.

## Dry run

Run this before a real release, with the same `bump`:

```bash
gh workflow run release.yml \
  -f bump=minor \
  -f dry_run=true
```

The dry run must:

- run every gate through the single entry point (`python scripts/check.py --all`),
- build the Python sdist and wheel and run `twine check`,
- run `npm pack --dry-run` and `npm publish --dry-run`,
- run `python scripts/check-package.py --require-npm` and fail the build on a
  payload violation,
- create no commit, tag, registry version, or GitHub Release.

Inspect the run log. The npm package is an **installer distribution**: it must
contain the installer entry point and wrappers, `skills/`, `agents/`, the
adapter assets the installer reads (`.claude-plugin`, `.codex`, `.cursor`,
`.gemini`, `.opencode`, `.antigravity`, `.codebuddy`, `.joycode`),
`AGENTS.md`, `docs/harness-compatibility.md`, and the legal/user files. It must
**not** contain `youcisla_swarm/` Python sources, `skills/index.json`, the
maintainer `hooks/` directory, or any `__pycache__`/`.pyc` artifact. The
contract, including the file-count and byte budget, lives in
`scripts/check-package.py`; a violation is a release blocker, not a warning.
The wheel and sdist are built from `youcisla_swarm/` only; their expected
contents are asserted by the packaging gate, not by hand inspection.

## Emergency local publish

The workflow above is the only supported release path. As a last resort,
`scripts/publish.sh` can publish locally, in two explicit phases:

```bash
bash scripts/publish.sh                     # gates + npm dry-run only
bash scripts/publish.sh --publish           # bump, commit, publish, tag, push
bash scripts/publish.sh --publish --no-bump # publish the current version
```

The default (or `--dry-run`) runs `python scripts/check.py --all` plus
`python scripts/check_artifacts.py` and `npm publish --dry-run`, but creates no
version bump, commit, tag, index change, or remote write. `--publish` is
required for any mutation. It refuses a dirty tree, stages only the known
version surfaces (never `git add -u`), and stops on the first failed gate.
It then creates the tag locally before publishing and pushes the tag only after
a successful npm publish; if the push or a later channel fails, it prints an
explicit npm-only recovery banner. PyPI, GitHub Packages, the MCP registry and
the GitHub Release are completed by the tag-triggered `release.yml` run.

## Real release

The version comes from `package.json`; never restate it here. A release with
`bump=none` publishes the version already committed there.

```bash
gh workflow run release.yml \
  -f bump=none \
  -f dry_run=false
```

For a version already set in `package.json`, use `bump=none`. The workflow
creates the tag at `HEAD` if it does not exist. If it does, the workflow resumes
that release: every job builds from the tag, and versions a registry already
has are skipped. A tag that is not part of `main` stops the run.

The workflow performs these jobs in order:

1. `prepare`: verify or create the version, run `python scripts/check.py --all`
   plus the hashed audit, commit the version surfaces, create and push the tag.
2. `build`: build every file from the tag with `scripts/build-release.sh`, or take
   the files an earlier run stored for this version.
3. `store`: sign `release-manifest.json` and put all files in a draft GitHub release.
4. `npm`: publish the stored package to public npm with trusted publishing and
   provenance.
5. `npm-github`: publish the same file to GitHub Packages with `GITHUB_TOKEN`.
6. `pypi`: publish the stored wheel and sdist to PyPI with attestations.
7. `pypi-old-name`: publish `agent-foundry-runtime` 0.8.0 once, then skip.
8. `mcp`: publish `server.json` to the MCP Registry after PyPI succeeds, and mark
   the entry under the old name as deprecated.
9. `github-release`: make the draft public. So a public release means that every
   registry has the version.

Public npm, GitHub Packages and PyPI run in parallel. MCP waits for PyPI. The
GitHub Release waits for all of them.

The version commit names its workflow run (`Release-Run:`). When you start the
same run again, it continues that version instead of making another one.

## Release on push

`.github/workflows/release-on-push.yml` can start `release.yml` after a push to
`main` has passed CI. It is off. To turn it on, set the repository variable
`RELEASE_ON_PUSH` to `true` under Settings > Secrets and variables > Actions >
Variables. Any other value, or deleting it, turns it off. Before you turn it on, run
one dry run and one real release by hand with the current workflow.

`scripts/release_plan.py` decides from the files in `changes/` and the changelog's
`Unreleased` section:

| The waiting changes have | Release |
|---|---|
| nothing | none |
| `Added`, `Changed` or `Deprecated` | minor |
| only `Fixed`, `Security` or others | patch |
| `Removed`, or the word "breaking" | none: choose the version yourself |

It also waits while a release is running or the last version is not public yet.
The next push then takes all waiting changes in one version. The `pypi`
environment still asks for its reviewers.

## Release assets

The GitHub Release carries:

- the wheel and sdist built from the tag by the pinned backend;
- `youcisla-swarm-core-skills.zip` (31 skills, each at `<skill>/SKILL.md`)
- `youcisla-swarm-optional-skills.zip` (11 skills)
- `youcisla-swarm-agents.zip` (3 agents)
- the npm package, the SBOM and the release notes;
- `SHA256SUMS`, covering all of these;
- `release-manifest.json`, with the commit and the size, hash and use of every file,
  and `release-manifest.json.sigstore.json`, its signature.

The signature proves that this repository's `release.yml` made the list. Check it,
then compare the hashes. For a release from a pushed tag, the identity ends in
`refs/tags/<tag>`:

```bash
pip install sigstore
sigstore verify github release-manifest.json \
  --cert-identity https://github.com/youcisla/Youcisla-Swarm/.github/workflows/release.yml@refs/heads/main
sha256sum --check SHA256SUMS
```

`scripts/package-release.py` writes the ZIPs with fixed entry metadata derived
from the commit time, so two builds of the same revision produce identical
bytes and identical `SHA256SUMS`. The archives contain only tracked skill,
agent, and license files. They must not contain `docs/research/`, `plans/`,
local paths, or generated caches. `python scripts/check_artifacts.py` is the
separate gate for the Python artifacts themselves (build, twine check, wheel
manifest, install).

There is no committed `uv.lock`: the enforced lock is
`requirements-ci.txt`, installed with `--require-hashes` in the `audit` job.
A local `uv.lock` is ignored and must never be attached to a release.

## Recovery

| Failure point | What exists | Recovery |
|---|---|---|
| `prepare` fails | Nothing published | Fix the cause and rerun |
| `build` or `store` fails | Tag exists, nothing published | Rerun the failed jobs |
| `npm` fails | Tag exists, PyPI maybe pending | Check the npm page first: npm can accept a version and list it minutes later. Then rerun with `bump=none`, `dry_run=false` |
| `npm-github` fails | Public npm and PyPI may exist | Rerun the failed job; the other jobs skip existing versions |
| `pypi` fails | npm may exist | Rerun with `bump=none`; npm skips the existing version |
| `mcp` fails | npm and PyPI exist | Rerun the MCP job, or rerun with `bump=none` and let the registries skip |
| `github-release` fails | All registries exist | Rerun the release job; it only makes the draft public |

Every recovery publishes the files stored in the draft release, not new ones. Do not
delete the draft before the release is finished.

Do not delete and recreate a published version. Registries treat that as a
supply-chain event. Publish a new patch instead.

## Verification

```bash
npm view @youcisla/youcisla-swarm version
curl -fsSL https://pypi.org/pypi/youcisla-swarm/json | jq -r .info.version
gh release view "v$VERSION"
python scripts/check-published-install.py  # installs from npm and PyPI, then plans
```

Also check:

- GitHub Packages package version.
- MCP Registry entry `io.github.youcisla/youcisla-swarm`.
- npm provenance on the package page.
- PyPI attestations on the project page.
- `SHA256SUMS` matches the downloaded release assets.
- `npm audit signatures` passes in a clean directory.
- `pip-audit` passes in a clean environment.

## Security checklist

Recent compromises in npm, PyPI, and Packagist mean a green publish is not
enough. Before and after a release:

- Confirm `pyproject.toml` pins `litellm==1.114.2` or a later reviewed version.
  LiteLLM 1.107.0 was compromised on 2026-10-21, and 1.114.0 still has the proxy
  flaws published on 2026-12-18.
- Run `pip-audit` and review the result. CI installs it from the hashed
  `requirements-ci.txt`; update that lock deliberately, do not use `latest`.
- Confirm no workflow uses a floating action tag.
- Confirm no workflow references `NPM_TOKEN` or a PyPI token.
- Confirm the MCP publisher download is pinned and its SHA-256 is verified
  against the checksum committed in the workflow.
- Confirm the release assets have `SHA256SUMS`.
- If any contributor installed a compromised package, rotate npm tokens, PyPI
  tokens, GitHub PATs, SSH keys, cloud keys, and any `.env` secrets. Check
  `.claude/` and `.vscode/` for injected hooks. Uninstalling the package is not
  enough; some attacks install `.pth` or editor persistence.

## Branch cleanup

Current branches:

- `main`: release branch.
- `dev`: currently points at the same commit as `main`; keep only if it is
  actively used.
- `backup-before-rewrite`: older history not on `main`.

To archive the backup branch without losing it:

```bash
git tag -a archive/backup-before-rewrite-2026-10-24 \
  backup-before-rewrite -m "Archive backup-before-rewrite"
git push origin archive/backup-before-rewrite-2026-10-24
git push origin --delete backup-before-rewrite
```

Do this only after confirming the tag exists on the remote. Deleting a branch
is reversible through the tag, but do it deliberately.

## First release notes

`0.6.0` closes the gap from the published `0.4.2`:

- 31 core skills and the first optional ones, 41 together.
- 3 agents.
- The 0.6.0 evidence and cache-integrity changes.
- The LiteLLM security pin.
- Release archives and checksums.
- Correct package metadata for public npm, GitHub Packages, and PyPI.

After the release, update the GitHub repository description, topics, social
preview, and latest release. Add the registry links to the site and README.
After the first PyPI release, change the runtime and MCP commands in `README.md`
from the GitHub address to `youcisla-swarm`.
Upload `web/social-preview.png` in GitHub repository Settings > Social preview;
the REST endpoint returned 404 during setup, so use the web UI.
