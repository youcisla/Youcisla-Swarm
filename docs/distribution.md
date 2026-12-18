# Distribution validation

`agent_foundry/distribution.py` validates local package/plugin/MCP metadata
and compatibility docs offline without publishing or network access (S9-03).

- `validate_local_distribution(root)` parses `package.json`, `pyproject.toml`,
  `claude_code_plugin.json`, `server.json` and required docs
  (`docs/harness-compatibility.md`, `docs/releasing.md`, `CHANGELOG.md`,
  `LICENSE`). It reports structured issues for missing/invalid files or
  fields (including required versions and MIT license on package and plugin),
  malformed/Unicode/non-table TOML, version mismatches across manifests,
  repository identity mismatch, package/server/plugin ID mismatches, native
  `.claude-plugin`/`.codex-plugin`/`.cursor-plugin` manifests when present,
  `server.json` package versions/identifiers and repository URL, missing/empty
  docs or required sections in `docs/releasing.md` (migration/deprecation
  windows, troubleshooting), non-dict scripts, and telemetry/analytics scripts
  or required telemetry fields (`MANDATORY_TELEMETRY`; benign strings like
  "telemetry disabled" are not flagged). Reports list manifest versions and
  checked files with `network_used=False`, `published=False`.
- `publish_preconditions(env, explicit_authorization=False,
  release_state_confirmed=False, distribution_report_ok=False)` is a
  default-deny boundary helper: it allows only when `RELEASE_ENABLED` is the
  exact string `"true"`, explicit human authorization is the literal `True`,
  release state is the literal `True`, and local distribution validation
  passed (`distribution_report_ok=True`); it never publishes, touches the
  network, or changes registry/marketplace state. Existing release workflow/
  AF-009 trusted-publisher human runbook remains authoritative for actual
  release.
- Existing package IDs and notices are preserved; tests verify the current
  repository manifests are consistent and exercise temp-fixture mutations
  (version mismatch, missing doc, telemetry script, invalid JSON, license
  mismatch).

Limits: validation is metadata/static only and does not replace npm/PyPI/
marketplace publication controls, signed provenance/SBOM artifact gates, or
live install/upgrade testing; no registry/marketplace publication is
authorized or performed here.
