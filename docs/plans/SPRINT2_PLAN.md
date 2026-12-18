# Sprint 2 execution plan — portable foundation and protected capability registry

Derived from `MASTER_IMPLEMENTATION_PLAN.md` §5 and repository inspection after
Sprint 1 closure (`5e11ad4`). Scope is offline, deterministic and reversible; no
provider calls, registry writes, or live releases.

## Baselines and constraints

- Packaging today: `package.json` npm whitelist + `scripts/install.js` (14
  harness targets, direct-child default, Hermes/OpenClaw grouped exceptions),
  `pyproject.toml` wheel/sdist, `server.json` MCP manifest, plugin manifests,
  `schemas/skill-manifest.schema.json`, deterministic tracked-only archives in
  `scripts/package-release.py`, and contract checks in `scripts/check-package.py`
  and `scripts/check_artifacts.py`.
- Catalog today: `catalog.py` is the single frontmatter parser; `indexer.py`
  builds `SkillIndex` with duplicate warnings and mtime/size invalidation;
  executor/MCP load bodies lazily from `skill_paths`.
- Activation today: compact/full indexes in `hooks/`, `hooks/session-start.sh`
  with `AGENT_FOUNDRY_NO_BOOTSTRAP=1` opt-out, `hooks/hooks.json` Claude plugin
  hook, Cursor hook config copied only when missing, and installer markers with
  `manifest_version`.
- Protected constraints: preserve flat-direct-child install default, existing
  installer entry points (`agent-foundry`, `agent-foundry-install`), legacy
  alias deadline `2027-06-30`, package/MCP names, and user-owned global config.

## S2-01 — Portable packaging validation and canonical bundle

- Add `agent_foundry/packaging.py`:
  - `validate_manifests(root)` checks version parity across `package.json`,
    `pyproject.toml`, `server.json`, plugin manifests; validates server.json
    package entry shape (registry, identifier, version, stdio transport) and
    skill manifests against the normative schema + catalog validation.
  - `canonical_portable_manifest(root)` emits a deterministic JSON manifest
    (schema v1) with package/version, 41 skills (id, name, category, version,
    path, sha256, description), agents and target adapters; no timestamps.
  - `build_portable_package(root, out_dir)` writes a deterministic flat bundle
    `skills/<id>/...`, `agents/<agent>/...`, `manifest.json`, `LICENSE` using
    tracked files only, rejecting symlink/path escapes, missing components,
    malformed entries and cache/compiled files. No Python runtime is required
    by a native harness to consume extracted `SKILL.md` files.
- Add `scripts/portable-package.py` (`--check`, `--validate`, `--out`, `--json`).
- Tests (`tests/test_portable_packaging.py`): deterministic bytes across two
  builds, schema/version/name parity, missing/invalid skill rejection, malformed
  MCP server entry rejection, path containment/symlink rejection, extracted
  direct-child layout and native frontmatter readability without runtime,
  installer entry-point/alias deadline preservation, source vs manifest
  comparison.
- Rollback: additive module/script/tests only; no existing entry point removed.

## S2-02 — Versioned host capability negotiation

- Add `agent_foundry/capabilities.py`:
  - Versioned descriptor (`schema_version: 1`) covering `discovery`, `tools`,
    `hooks`, `agents`, `model_effort`, `context`, `approvals`, `recovery`, each
    `supported | partial | unsupported | unknown`.
  - `parse_descriptor` validates shape; `load_descriptor` falls back
    conservatively (`unsupported`) on unknown schema versions or malformed
    payloads with explicit warnings; `detect_capabilities` accepts only explicit
    adapter declarations/probe facts (never guesses from host names); unknown
    resolves to unsupported; `is_supported` treats only `supported` as true.
  - `SUPPORT_MATRIX` + `docs/host-capabilities.md` publish per-harness/version
    native/adapter/partial/unsupported states with verification dates.
- Tests (`tests/test_capabilities.py`): schema roundtrip, mocked and real
  adapter descriptors separately, absent tools, changed/unknown schema version,
  conservative fallback, malformed input rejection, no-host-name-guessing,
  partial != supported, no provider/network call on capability paths, matrix
  doc consistency.
- Rollback: standalone module/doc/tests; no existing call path changes.

## S2-03 — Layered protected skill registry

- Add `agent_foundry/registry.py`:
  - Layers: `session > project > user > global` with deterministic precedence,
    stable qualified IDs `<scope>:<normalized-id>`, and trust flags.
  - Protected `policy` namespace (IDs `policy-*` or frontmatter namespace
    `policy`) may only be supplied by trusted layers; untrusted project content
    cannot supply or shadow it (`PROTECTED_NAMESPACE_VIOLATION`).
  - Duplicate names, case/path variants, symlink escapes, stale indexes and
    conflicts produce deterministic diagnostics; path containment enforced
    before reads; bodies loaded lazily on demand with stat/version cache
    invalidation; thread-safe refresh/resolve; `to_index()` preserves public
    `SkillIndex` lookup contracts.
- Tests (`tests/test_registry.py`): ordering/precedence, qualified IDs,
  duplicate/case/path conflicts, malicious protected override, symlink escape,
  stale cache invalidation, lazy body loading, concurrent reads, index
  compatibility; preserve `indexer.build_index`/`get_index_cached` tests.
- Rollback: additive module; existing indexer/planner untouched.

## S2-04 — Optional activation adapters

- Add `agent_foundry/activation.py`:
  - Per-harness action mapping (`plan`, `execute`, `review`, `verify`,
    `discover`) with explicit supported/unsupported states; generic CLI actions
    for harnesses without native actions.
  - Compact bootstrap planner using the committed compact index/token budget;
    `bootstrap_enabled(config/env)` honors `AGENT_FOUNDRY_NO_BOOTSTRAP=1` and
    config switch; `merge_hook_settings` installs only one managed hook entry,
    preserves third-party hooks/plugins, and `remove_managed_hooks` rolls back.
  - `activation_plan(prompt, registry, ...)` returns at most two selected skill
    bodies with verified body availability and bounded metadata overhead.
- Tests (`tests/test_activation_sprint2.py`): natural prompts, body availability,
  metadata overhead bound, missing native activation fallback, duplicate hook
  prevention, coexistence with third-party plugins, opt-out/rollback and prior
  installer manifest version compatibility.
- Rollback: config/env switch (`AGENT_FOUNDRY_NO_BOOTSTRAP=1`), hook removal
  helper, installer marker v3/v2-upgrade retained; no global user config overwritten.

## Verification and evidence

- Per task: targeted pytest, ruff check/format, mypy on `agent_foundry`, content
  lint, identity, route gates, `scripts/check.py --fast`, final
  `scripts/check.py --all`, evidence register entry EV-S2-0x, tracker update.
- Independent review after implementation against this plan and the master
  plan; resolve findings before closing Sprint 2.
- Live/native host execution remains `NOT_RUN` unless a human authorizes it;
  capability states without verified interface evidence stay `unknown` and
  resolve to `unsupported`.
