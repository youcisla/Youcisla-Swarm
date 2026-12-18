# AF-009 trusted publisher rebind — human runbook and evidence

status: PENDING_HUMAN
verified_at: null
operator: null

This file is the machine-checked evidence marker for AF-009. The release
workflow refuses to reserve or publish until the operator completes every
rebind below, records the redacted evidence, and changes `status` to
`CONFIRMED`. Do not flip the status based on a dry run: a dry run does not
verify OIDC claims. Only a controlled, explicitly authorized first publish
verifies the new configuration.

## npm (human, 2FA required)

Tools: `npm trust` requires npm >= 11.15.0; publishing requires npm >= 11.5.1.
Run locally as a maintainer with 2FA; never from CI and never with a long-lived
`NPM_TOKEN`.

```bash
npm --version
npm trust list @youcisla/agent-foundry
# Revoke the old-repository trusted publisher entries recorded above:
npm trust revoke @youcisla/agent-foundry --id=<OLD_TRUST_ID>
npm trust github @youcisla/agent-foundry \
  --repo youcisla/Youcisla-Swarm \
  --file release.yml \
  --allow-publish
npm trust list @youcisla/agent-foundry
```

Record in this file:

- `npm.old_trust_ids_revoked`: list of revoked IDs (redacted not needed; trust IDs are public metadata)
- `npm.new_publisher`: `youcisla/Youcisla-Swarm`, workflow `release.yml`, `--allow-publish`
- `npm.trust_list_verified_repo`: `youcisla/Youcisla-Swarm`
- `npm.evidence`: sanitized `npm trust list` excerpt or link to the run record

## PyPI (web UI)

1. Open the `agent-foundry-runtime` project's Publishing settings.
2. Add a trusted publisher: owner `youcisla`, repository `Youcisla-Swarm`,
   workflow `release.yml`, environment `pypi`.
3. Verify the new publisher is listed, then remove the old-repository
   publisher (PyPI matches the literal `owner/repo` and does not follow a
   repository rename).
4. Record the PyPI page URL showing `GitHub Actions publisher` for
   `youcisla/Youcisla-Swarm` and the date verified.

## MCP registry

Confirm `mcp-publisher login github-oidc` resolves the `io.github.youcisla`
namespace for this repository. Record the observed output (no tokens). The
registry name remains `io.github.youcisla/agent-foundry`.

## Release gate

- `vars.RELEASE_ENABLED` remains unset/`false` until AF-005 review, this
  evidence file is `CONFIRMED`, workflow permissions have an independent
  review, and a human explicitly authorizes publishing.
- No `NPM_TOKEN`, PyPI API token, or other long-lived registry token exists in
  repository secrets or workflow files.
- Emergency disable: set the `RELEASE_ENABLED` repository variable to `false`.

## Recorded evidence (fill before changing status to CONFIRMED)

```yaml
npm:
  old_trust_ids_revoked: []
  new_publisher_repo: youcisla/Youcisla-Swarm
  workflow_file: release.yml
  trust_list_shows_new_repo: false
  verified_at: null
pypi:
  project: agent-foundry-runtime
  publisher_owner: youcisla
  publisher_repo: Youcisla-Swarm
  workflow: release.yml
  environment: pypi
  old_publisher_removed: false
  verified_at: null
mcp:
  namespace: io.github.youcisla
  oidc_login_checked: false
  verified_at: null
release_enabled: false
```

## Rollback

Trusted-publisher changes are reversed only by a human with authorization:
re-add the previous publisher, then remove the new one if it must be rolled
back. Never delete or unpublish a published package to undo a publisher
change; use deprecate/yank plus a patch release as described in
`docs/releasing.md`.
