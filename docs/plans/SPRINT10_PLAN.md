# Sprint 10 execution plan — integrated qualification and controlled release

Derived from `MASTER_IMPLEMENTATION_PLAN.md` §13–§14 and source/evidence state
after Sprint 9. Offline deterministic scope; no production publish, OIDC
enablement, trusted-publisher changes, branch-protection bypass or fabricated
qualification claims.

## G0–G13 qualification matrix

- Add `agent_foundry/qualification.py` and `scripts/qualification.py` that
  predeclare the release profile (`offline-implementation-audit-v1`) and all
  mandatory gates G0–G13 before execution, bind results to an exact candidate
  fingerprint (tracked source/test/docs/skill/agent/workflow/script digest plus
  git revision/dirty context), and record for each gate command,
  configuration, artifact hashes, evidence, status, reviewer and remediation.
- Allowed statuses: `PASS`, `PARTIAL_OFFLINE`, `FAIL`, `BLOCKED`, `NOT_RUN`,
  `INCONCLUSIVE`. Only gates with their full required evidence may be `PASS`;
  offline fixture evidence without release/live/human sign-off is
  `PARTIAL_OFFLINE`; live/human gates not executed are `NOT_RUN`/`BLOCKED`.
  Missing live evidence blocks behavioral/release claims and overall
  qualification, never fabricated as PASS.
- Generate `evals/qualification/matrix.json` and `docs/qualification.md` with
  honest overall status (`NOT_QUALIFIED` absent complete mandatory evidence),
  human actions (AF-009 trusted publishers, GitHub environments, authorized
  OIDC publish, real harness/OS/live task matrix), and retention/repro
  commands.
- Tests: gate definitions/status validation, exact candidate fingerprint
  changes on file change, matrix requires all mandatory gates for qualified,
  missing/failed/partial/live-not-run statuses handled honestly, no network/
  publish action, deterministic output, CLI `--check` drift.

## Handoff and final verification

- Update evidence register (EV-S10 / final summary), implementation tracker
  closure, `docs/handoff.md` with commits, actual checks run/passed/failed/not
  run, blockers/human actions, rollback order and safe next steps.
- Run affordable deterministic targeted suites, ruff, mypy, artifact/script
  checks; attempt full `scripts/check.py --all` and record its exact result
  honestly if it completes, otherwise report timed-out/stopped status and
  individual gate evidence. Do not claim release qualification or live lanes.
