# Qualification matrix (Sprint 10)

`agent_foundry/qualification.py` and `scripts/qualification.py` implement the
offline declaration and evidence matrix for the G0–G13 release gates. The
profile is `offline-implementation-audit-v1`, declared `2026-12-19`, with all
fourteen gates mandatory and a no-relaxation policy. Every gate records its
command, configuration, artifact hashes, evidence, status, reviewer,
remediation and required evidence. Only complete mandatory `PASS` evidence with
a bound candidate fingerprint qualifies; a `FAIL` blocks qualification, and a
`BLOCKED` gate keeps overall status `BLOCKED`.

The machine-readable artifact is `evals/qualification/matrix.json`. It binds
the exact candidate fingerprint over tracked root files/adapters, manifests,
product docs (excluding private research notes, internal plan records and
`docs/handoff.md` records), code, tests, skills, agents, hooks, workflows,
scripts, schemas, data, evals and bench inputs, and records local git
HEAD/branch/dirty-state context plus the candidate revision.
`--revision` defaults to git HEAD (with a dirty-state hash suffix when tracked
files are modified); `--check` verifies canonical bytes, revision and source
drift while ignoring only the historical `candidate.git` capture. The matrix
never authorizes a release (`release_authorized=false`,
`human_authorization_required=true`) and makes no network, provider or registry
calls.

## Current result

The committed matrix is **`BLOCKED`** (not qualified) because live/human gates
have no evidence yet. Offline probes are deliberately reported as
`PARTIAL_OFFLINE`, never `PASS`.

| Gate | Title | Status | Evidence / gap |
|---|---|---|---|
| G0 | Identity | NOT_RUN | Built npm/PyPI clean-install and hash check not run |
| G1 | Portability | NOT_RUN | Real client load/failure-isolation matrix not run |
| G2 | MCP | NOT_RUN | Negotiated protocol/JSON-RPC traces not collected |
| G3 | Security | PARTIAL_OFFLINE | Synthetic adversarial fixtures pass; release-scope human/security review pending |
| G4 | Recovery | PARTIAL_OFFLINE | Temp SQLite crash/reconcile probe demonstrates `UNKNOWN_OUTCOME` recovery; operational fault injection pending |
| G5 | Routing | PARTIAL_OFFLINE | Frozen routing artifacts hashed; exact-candidate benchmark gate not run in this script |
| G6 | Efficacy | NOT_RUN | Paired task-outcome evaluation with live/harness conditions not run |
| G7 | Governance | PARTIAL_OFFLINE | Synthetic scope probe proves legitimate allow, untrusted deny, deny-all and audit-only deny; host integration/sign-off pending |
| G8 | Compatibility | NOT_RUN | Supported harness/version and OS matrix not run |
| G9 | Supply chain | PARTIAL_OFFLINE | Supply-chain tooling artifacts hashed; built-artifact SBOM, dependency scan and provenance verification pending |
| G10 | Efficiency | NOT_RUN | Metadata/schema overhead and zero-extra-inference measurements for candidate matrix not run |
| G11 | Lifecycle | NOT_RUN | Install/update/uninstall, migration/rollback and preserved-settings OS matrix not run |
| G12 | UX | NOT_RUN | First-task success/diagnostics live audit not run; offline helpers tested in S9 |
| G13 | Release | BLOCKED | AF-009 trusted-publisher actions, environment protections and explicit enablement require the human owner |

Counts: `PASS=0`, `PARTIAL_OFFLINE=5`, `FAIL=0`, `BLOCKED=1`, `NOT_RUN=8`,
`INCONCLUSIVE=0`. Overall: `BLOCKED`; `qualified=false`;
`release_authorized=false`.

## Reproduce

```bash
python -m pytest tests/test_sprint10.py -q
python scripts/qualification.py --out evals/qualification/matrix.json --revision <revision>
python scripts/qualification.py --check --out evals/qualification/matrix.json --revision <revision>
```

To recheck the committed artifact, omit `--revision` or pass the value in
`candidate.candidate_revision` from `evals/qualification/matrix.json`;
`--check` fails on any source/manifest drift, revision mismatch, non-canonical
line endings/formatting or missing artifact. Generating or checking the matrix
performs only offline probes (synthetic adversarial fixtures, temp SQLite
recovery, synthetic governance scopes and file hashes).

## Human actions required for qualification

1. Complete AF-009 trusted-publisher runbook actions and configure GitHub
   `release`/`pypi` environment protections; keep `RELEASE_ENABLED` unset until
   explicitly authorized.
2. Run clean npm/PyPI artifact install checks and record artifact hashes (G0),
   real harness/MCP/OS compatibility and failure-isolation checks (G1, G2, G8),
   lifecycle install/upgrade/uninstall and preserved-settings checks (G11), and
   UX first-task audit (G12).
3. Authorize and run opt-in paired model/harness efficacy, efficiency and
   routing evaluation against the exact candidate (G5, G6, G10); record raw
   redacted evidence and uncertainty; keep negative/insufficient results.
4. Build artifacts, generate/verify SBOM and provenance, run dependency scan
   (G9); complete release-scope security review (G3) and operational recovery
   review (G4); complete host governance integration review (G7).
5. Only after all mandatory gates pass and a human explicitly authorizes it,
   perform the controlled release and reconcile registry state (G13).

No live, registry, marketplace or production publishing operation is performed
by this repository's offline qualification tooling.
