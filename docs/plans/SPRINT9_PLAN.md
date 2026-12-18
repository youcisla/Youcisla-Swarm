# Sprint 9 execution plan — observability, UX and distribution

Derived from `MASTER_IMPLEMENTATION_PLAN.md` §12 and source inspection after
Sprint 8. Offline deterministic scope; no mandatory telemetry, network/model
calls, registry/marketplace publication or invented adoption/live-install
claims.

## S9-01 Work map and replay

- Add `agent_foundry/work_map.py`: local event-driven work-map events with
  allowlisted fields, redaction before persistence, terminal/HTML escaping,
  bounded queues/storage/retention, backpressure/renderer-fault isolation so
  rendering cannot block execution, explicit unavailable-signal status (never
  claim Description Trap from selected-but-body-not-observed; heuristic
  confidence labelled), deterministic replay and first-divergence detection,
  and optional local HTML/text rendering with no network/model calls.
- Tests: sentinel secret redaction, control characters/HTML escaping, renderer
  failure and queue backpressure non-blocking, bounded retention, replay and
  first divergence, multiple adapter/event shapes, unavailable signal honesty.

## S9-02 User experience and compatibility audit

- Audit CLI help/setup/status/errors/diagnostics/mode/config/docs against
  actual commands; add deterministic UX helper module (`agent_foundry/ux.py`)
  for actionable error formatting, dry-run/explain permissions/routing and
  offline-mode guidance where missing, with tests for clear defaults,
  accessibility (plain text/no ANSI dependency), and preserved user settings.
- Record manual/live install/upgrade/uninstall measurements honestly as
  NOT_RUN or scripted checks; do not invent adoption/setup-time figures.

## S9-03 Distribution validation

- Add `agent_foundry/distribution.py`: validate local package metadata
  (package.json/Python package/MCP/plugin manifests/version consistency,
  compatibility docs, migration/deprecation notes) offline without publishing;
  reuse existing artifact/SBOM/identity/installer checks; no registry or
  marketplace mutation; no mandatory telemetry.
- Tests: manifest/version consistency, tampered/mismatched metadata detection,
  distribution packaging script assertions, no network/publish calls, explicit
  authorization boundary documented.

## Verification

- Targeted pytest + ruff + mypy; independent spec and quality/security review;
  resolve findings; record EV-S9-0x and tracker; full `scripts/check.py --all`
  result recorded honestly when run. No live marketplace/registry or install
  measurement claim is made.
