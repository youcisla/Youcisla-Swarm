# Testing

Last verified: 2026-10-25 (Round-2 gate migration).

Canonical runner: **pytest**. Existing ``unittest.TestCase`` modules run under it unchanged.
One entry point runs every local gate: `scripts/check.py`.

## One command

```bash
python scripts/check.py --fast          # inner loop, < 90 s target
python scripts/check.py --all           # pre-merge / CI, < 6 min target
python scripts/check.py --contributor   # fast + offline pytest
python scripts/check.py --release       # built artifacts + SBOM
python scripts/check.py --gate coverage # one named gate
python scripts/check.py --list          # gate -> scopes
python scripts/check.py --json          # machine-readable summary
```

Gates are explicit and named: `version`, `catalog`, `encoding`, `content-lint`,
`route-eval`, `metrics`, `claims`, `web`, `docs`, `workmap`, `ruff`, `ruff-format`,
`mypy`, `pytest`, `coverage`, `installer`, `package`, `generated`, `artifacts`,
`sbom`.
The `fast` and `all` scopes never require bash or network. A gate whose script
does not exist yet is reported as `skip` with a reason and is counted in the
summary; a skip never counts as a pass for release.

## Local setup

```bash
python -m pip install -e ".[dev]"
python scripts/check.py --all
```

The dev extra pins `pytest`, `pytest-cov`, `ruff` and `mypy`. On a uv-managed
virtualenv (no pip inside) use `uv pip install --python <venv-python> -e ".[dev]"`.

Run tests with `python -m pytest` from the repository root so the provider stub
resolves; CI runs the same command through `check.py`.

## Temp directories and confined hosts

`tests/conftest.py` installs a sandbox-safe `tempfile.mkdtemp` before any test
collection and redirects pytest's basetemp below the repository
(`.pytest-tmp/`, gitignored). Reason: some confined Windows environments translate
mode `0o700` into an ACL the test process cannot manage, so the default
`TemporaryDirectory` cleanup fails. The same compatibility shim is injected into
child Python processes by `scripts/check.py` and `scripts/check_artifacts.py`.

Consequences:

- No test writes the real user home; `HOME`, `USERPROFILE` and `XDG_CONFIG_HOME`
  point at a throwaway directory for the session.
- A confined/test environment may set `YOUCISLA_SWARM_TMP` to control the root.
- Product code that creates private directories uses mode `0o700` on POSIX only;
  on Windows the platform default ACL is used (the user profile already
  provides the boundary).

## Static analysis

- `ruff check` and `ruff format --check` run over `youcisla_swarm`, `scripts` and
  `tests`. Rule set: `E,F,I,UP,B,SIM,RUF`. `BLE001`/`S110` are not selected:
  best-effort cleanup paths swallow broad exceptions deliberately and are
  reviewed by hand.
- `mypy youcisla_swarm` checks every module. Do not add an override to skip one.
- Coverage floor: `--cov-fail-under=65`. The measured baseline at the Round-2
  start was 66 % (4040 statements). Raise the floor with the measurement, never
  lower it to make a change pass.

## Offline routing evaluation

Routing is measured on an original corpus, not asserted. The evaluator builds the
real skill index and calls `planner.rank_skills` on the pure lexical path: no
provider call, no semantic model, no LLM rerank, and no graph file.

```bash
python scripts/swarm-route-eval.py              # full report, exit 0
python scripts/swarm-route-eval.py --check      # regression gate
python scripts/swarm-route-eval.py --json       # machine-readable result
python scripts/swarm-route-eval.py --self-test  # offline self-checks
python scripts/swarm-route-eval.py --decoys 60 160 460  # with made-up skills added
```

- Corpus: `evals/routing/prompts.jsonl` — 152 original prompts covering all 54
  skills (at least two per core skill) plus disambiguation cases for the memory,
  planning, verification, and model-routing pairs. Every row declares
  `expected_skill`, `acceptable_top3`, `hard_negatives` and `split`.
- Split: 108 dev / 44 holdout (28.9 %). The holdout split is stratified by core
  skill; do not tune labels against it.
- Reported: top-1, acceptable top-3, strict top-3, MRR, every per-skill top-1
  miss, the top confusions, hard negatives taken as top-1, and the corpus hash.
- Gate: `evals/routing/thresholds.json` allows a 5-point global drop and one
  lost top-1 hit per skill (for skills with at least two cases); any corpus edit
  requires a reviewed `--update-baseline` run. The committed baseline is
  `evals/routing/baseline.json`.
- The corpus mostly echoes the skills' own vocabulary, so its rates overstate
  everyday use. `evals/routing/paraphrases.jsonl` holds 108 requests in ordinary
  words and 40 that need no skill, half in a `test` split.
  `tests/test_routing_paraphrases.py` gates it. Result on both splits, 108 and 40
  prompts, and on the 44 unrelated and 13 protected ones in `situations.jsonl`:

  | Prompts | No examples | 3 long examples | 3 and local model | 8 or 9 examples | 12 or 13 examples |
  | --- | --- | --- | --- | --- | --- |
  | Right skill first | 33/82 | 44/82 | 53/82 | 58/82 | 76/108 |
  | Same, `test` split only | 18/41 | 23/41 | 23/41 | 30/41 | 38/54 |
  | Right skill in the top three | 42/82 | 56/82 | 59/82 | 66/82 | 83/108 |
  | No skill returned, though one fits | 23/82 | 19/82 | 20/82 | 13/82 | 19/108 |
  | No skill returned, and none fits (`none-*`) | 35/40 | 37/40 | 40/40 | 40/40 | 40/40 |
  | No skill returned, and none fits (`situations`) | 27/44 | 34/44 | 41/44 | 35/44 | 36/44 |
  | Protected cases missed | 9/13 | 4/13 | 2/13 | 4/13 | 4/13 |

  The last column is what is installed now, without a local model. The others were
  measured with 26 prompts fewer, on a catalog of 41. The local
  model was not measured again with the new examples. Every prompt was written by
  an AI assistant. The authors of the added examples had not read the prompts in
  `paraphrases.jsonl`, apart from its first two lines for the last column, which
  was written once and not changed after measuring. The exceptions are
  `prove-the-speedup` and the twelve skills added after it: one author wrote
  their examples and prompts, and reworded examples and descriptions after a first
  measurement. The two numbers that decide when to stay silent were chosen
  on its `dev` split only.
- Example requests: `youcisla_swarm/routing_examples.jsonl` holds 12 or 13
  requests per skill. Three are long and come from the positive rows of
  `evals/activation/prompts.jsonl`, so those rows can no longer measure routing.
  The others are short, as people type them. A test fails if an example also
  appears in `evals/routing/`.
- `evals/routing/languages.jsonl` holds 39 requests and 12 unrelated prompts in
  French, Spanish and German, each with its English version. With
  `other_languages` on, 23 of 39 get the right skill first and no unrelated
  prompt gets one. The author of the word list wrote these prompts too.
- Local model: `semantic_enabled = true` with the `semantic` extra compares the
  prompt with these examples by meaning. It makes no provider call. Without the
  library or the model file, the word model answers alone. CI uses a stand-in;
  `YOUCISLA_SWARM_RUN_LIVE=1` runs the test with the real model.

  The abstention floor trades missed skills for fewer wrong ones. Do not tune
  against the test split; add new prompts instead, best of all from real use.
- Cost of wrong choices: the report also counts the skill text read for nothing
  on the everyday prompts, `paraphrases.jsonl` and `situations.jsonl` together.
  On 2026-12-23 that was 38% of about 65,000 tokens (estimate).
- Larger catalogs: `--decoys N` adds N made-up skills. Half are off topic, and
  half copy every other word of a real description. On 2026-12-23, Linux:

  | Skills | Right first | Silent when none fits | A decoy first | Middle time |
  | --- | --- | --- | --- | --- |
  | 41 | 52/91 | 71/84 | 0 | 3 ms |
  | 101 | 50/91 | 69/84 | 10 | 3 ms |
  | 201 | 47/91 | 74/84 | 9 | 5 ms |
  | 501 | 46/91 | 75/84 | 8 | 17 ms |

- Project notes: `evals/memory/notes.json` holds 12 notes and 18 questions.
  `tests/test_measurement.py` keeps the number of right first notes from falling.
- Routing evidence proves *selection*, never task outcome. It is not an efficacy
  claim, and it comes from `gen-metrics.py`.

## Public claims and generated metrics

Every public numeric or absolute claim in README and the hand-maintained web
pages is either generated from a live source or listed in `data/claims.json`
with a producer, measurement date, revision, and caveat. Claims that cannot be
produced are marked `remove` and fail while they remain.

```bash
python scripts/gen-metrics.py          # rewrite the README metrics block
python scripts/gen-site-data.py        # build web/, with web/metrics.js
python scripts/gen-metrics.py --check  # fail when the block or web/metrics.js is stale
python scripts/check-claims.py         # validate producers/artifacts/expiry + scan surfaces
python scripts/check-claims.py --list-replacements
```

- Generated values: version (`package.json`), skill/agent counts (filesystem),
  adapter count (installer matrix), Click command count, FastAPI route count,
  routing top-1/top-3 (`evals/routing/baseline.json`), and the named gate list
  from `scripts/check.py`.
- Pages consume `window.AF_METRICS` through `data-metric` spans; the checker
  validates each rendered span against `web/metrics.js`.
- The checker fails on a stale literal, an unregistered number claim, a
  remove-claim that is still present, an expired verified claim, and a
  producer/artifact that no longer exists.
- The README metrics block also carries the generated
  `**36 core + 18 optional = 54 skills**` catalog-parity line.

## Skill evidence records

Each skill has a sidecar record at `data/skills/<id>.json`, generated from the
content lint and the routing corpus. Records are never hand-edited.

```bash
python scripts/gen-skill-evidence.py                       # regenerate records
python scripts/gen-skill-evidence.py --check               # fail on stale records
python scripts/gen-skill-evidence.py --write --reviewed-by "name"
python scripts/gen-skill-evidence.py --json
```

- Tier rules: L0 valid metadata, L1 content lint passes, L2 at least two
  labelled routing cases with a top-1 hit, L3 at least three deterministic-
  verifier tasks with a stored artifact, L4 human field evidence only.
- `--check` fails when the body hash, routing corpus hash, or tier in a
  committed record differs from the regenerated record; a body edit requires
  `--write` plus a new `--reviewed-by` stamp.
- `youcisla_swarm/skill_evidence.json` holds the maturity level and hash of each
  skill for `youcisla-swarm skills`. The same command writes and checks it.
- Behavioural artifacts live in `data/evals/<run-id>.json`:
  `{"run_id", "revision", "provider_stub": true, "results": [{"skill": "<id>",
  "tasks": [{"id", "verifier": "deterministic", "passed"}]}]}`. A skill reaches
  L3 only when at least three deterministic-verifier tasks are stored and the
  artifact path resolves. No paid run is required or implied.

- An artifact written by `youcisla-swarm eval` is read directly. It counts
  only when the run is `valid`, and only while the skill text it tested is
  unchanged. Negative and inconclusive verdicts are recorded too.

## Behavioural study

`evals/behaviour/tasks.json` holds 106 original tasks, at least eight for each
of thirteen skills. Each has a deterministic verifier plus one passing and one failing
sample answer; `tests/test_behaviour_tasks.py` scores the samples offline.

```bash
# Size and price the run. Calls no model.
youcisla-swarm eval --tasks evals/behaviour/tasks.json --repeats 3 \
  --skills-dir skills --estimate
# Paid: runs every task with and without its skill, three times.
youcisla-swarm eval --tasks evals/behaviour/tasks.json --repeats 3 \
  --skills-dir skills --max-cost-usd 10 --save-outputs --model <provider/model>
```

- The cap stops the run before a pair that could exceed it, judged by the most
  expensive pair so far; one unusually long pair can still overshoot. A capped
  run also stops when no price is known; give one with `--price`. Local models
  count as free. A stopped run reports no lift. See [models.md](models.md) for
  the name and key each provider needs.
- The unit is the task: repeats reduce noise but do not add sample. The verdict
  is an exact sign test at 5%, so eight tasks need at least six wins and no
  losses. Per-skill verdicts are exploratory; the overall one is primary.
- Verifiers check the requested outcome, not the skill's wording. They are
  still narrow: read the saved outputs before quoting a result, and publish
  negative results as well.

## Artifacts

`python scripts/check_artifacts.py` builds the sdist and wheel with the pinned
backend (`requirements-release.txt`), runs `twine check`, asserts the wheel
matches `scripts/wheel-contents.txt`, rejects private/generated entries, asserts the
sdist can rebuild, and installs the wheel into a throwaway environment. In CI the
install uses `python -m venv` + `pip`; on confined hosts without a usable
`pip` the script verifies the extracted wheel and the console entry point instead
and prints a `NOTE` saying so. Regenerate the manifest with
`python scripts/check_artifacts.py --print-manifest`.

## Import budget and performance

Two different evidence types answer "is it fast": a deterministic structural
gate in the default suite and a measured harness that is only claimed when
run.

Structural gate (`tests/test_import_budget.py`): importing
`youcisla_swarm.cli` must not import `pydantic`, `fastapi`,
`youcisla_swarm.executor`, `youcisla_swarm.daemon`, `youcisla_swarm.mcp_server`,
`youcisla_swarm.loop`, `youcisla_swarm.logging_db`, or
`youcisla_swarm.planner`. Config, indexer, logging and reporting imports are
deferred into the command that needs them. The help-latency assertion is a
generous 2.5 s ceiling that catches an accidental heavy import or a blocking
network call, not machine noise. `YOUCISLA_SWARM_PERF=1` prints the measured
number.

Measured harness: `python scripts/bench.py --json` reports p50/p95 for
CLI startup, `plan`, index build, an in-process MCP request/response, and DB
bytes per row, for the current environment. `--out bench/current.json` stores
the artifact; `--baseline bench/previous.json` compares only when the recorded
environment matches and fails beyond a 2x multiple. A baseline artifact is
attached to a release tag; the numbers below are a dated snapshot, not a
permanent claim.

The same report holds peak memory and processor time of single commands, disk
use, what an idle setup costs, the time a workflow adds to each call, the time
to continue a broken workflow, and what project notes add to a prompt. Models
are replaced by an instant answer, so these are the program's own costs. Memory
of single commands is not measured on Windows, and the idle MCP server is
measured on Linux only.

`python scripts/baseline.py --out bench/current.json` records versions, tests,
tokens, routing and speed in one file. `--compare` lists what changed since an
older record. It leaves out speed from another kind of machine, and routing
scores from other prompts, and says so.

Snapshot: `bench/baseline-2026-10-25-win-py313.json` (Windows 11 AMD64,
Python 3.13.14, 5 iterations unless noted, machine otherwise idle):

| Metric | Measured |
| --- | --- |
| `import youcisla_swarm.cli` (in-process) | ~330 ms |
| CLI `--help` subprocess, cold | 469 ms |
| CLI `--help` subprocess, warm p50 / p95 | 437 ms / 500 ms |
| `plan` over the installed index, p50 / p95 | 2.4 ms / 15.1 ms |
| Index build (skills: 41), p50 / p95 | 45 ms / 53 ms |
| MCP in-process round-trip (tools/list), p50 | < 1 ms |
| Execution-log growth per row | ~143 B |

The 500 ms warm `--help` target is met in that artifact, at the edge (p50
437 ms, p95 500 ms). Interpreter startup plus click/config import is the floor
(~0.3 s + ~0.3 s); the earlier 2.9 s figure came from importing the execution
stack (pydantic, FastAPI) at CLI import time, which is now gone. An earlier
run on the same machine while other builds were running measured ~0.97 s, so
quote the artifact and its environment, never a single run.

A baseline artifact per release tag is written with
`python scripts/bench.py --iterations 5 --out bench/baseline-<tag>-<env>.json`;
this repository currently carries
[the 2026-10-25 Windows/Python 3.13 snapshot](../bench/baseline-2026-10-25-win-py313.json).
Comparing against it from a different environment reports "environment
differs; not comparing" instead of a false regression.

Benchmark evidence rules (`scripts/swarm-bench.py`) sit next to the
harness: a missing or malformed baseline, an identity mismatch
(environment/revision/model/cohort), or fewer than `--min-samples` samples
(default 3) refuses to pass (exit 2/3) instead of passing silently.

## Live and paid tests

Tests marked `live` or `paid` are opt-in:

```bash
python -m pytest tests -q                    # skips both markers
YOUCISLA_SWARM_RUN_LIVE=1 python -m pytest tests -q -m live
YOUCISLA_SWARM_RUN_PAID=1 python -m pytest tests -q -m paid
```

Markers are registered in `pyproject.toml` under `[tool.pytest.ini_options]`.

## Order independence

Compare collected identities and outcomes across selections:

```bash
python -m pytest tests -q --collect-only | tail -1
python -m pytest tests -q
python -m pytest tests/test_policy_segments.py tests/test_contracts.py tests/test_core.py -q
python -m pytest tests/test_core.py tests/test_contracts.py tests/test_policy_segments.py -q
```

A different collected count or a different pass/fail set means order dependence;
investigate instead of accepting the pass count.

## CI matrix (`.github/workflows/ci.yml`)

- `test`: Ubuntu, Windows, macOS x Python 3.10 and 3.14 x Node 22.14 (engines
  floor) and 24. Installs `-e ".[dev]"`, runs the canonical suite, then the installer
  layout test.
- `intermediate`: Python 3.11-3.13 on Ubuntu, weekly schedule and manual dispatch.
- `audit`: Python 3.14, hashed `requirements-ci.txt`, `pip_audit`.
- `quality`: `check.py --fast`, ruff/format/mypy, coverage, installer, provenance
  (`nox.sh`), generated-artifact drift.
- `package`: Ubuntu and Windows, builds the wheel/sdist with the pinned backend
  and runs `check_artifacts.py`, then installs and uses the packed npm tarball
  and Python package with `check-published-install.py`.

`published-install.yml` runs the same check daily on all three OSes against the
public npm and PyPI packages, using the documented commands.

Tag pushes do not run CI: `push.branches` lists branches only, so a release does not
start a second 12-job matrix.

## Tooling pins

- `pyproject.toml` dev extra: `pytest==9.2.0`, `pytest-cov==7.1.0`,
  `ruff==0.17.7`, `mypy==2.5.0`.
- `requirements-release.txt`: `build==1.6.1`, `twine==7.0.0`,
  `setuptools==84.2.1`, `wheel==0.48.0`.
- `requirements-ci.in` / `requirements-ci.txt`: hashed `pip-audit==2.10.1`,
  `ftfy==6.3.1`, `pytest==9.2.0`. `requirements-ci.txt` is the only committed lock;
  no `uv.lock` is tracked and no workflow consumes one.
- The lock targets Python >=3.11 (its `filelock==4.2.4` pin excludes 3.10); the 3.10 test
  leg installs the `.[dev]` extra instead.

## Supply-chain inventory approach

- **Shipped Python inventory.** In a clean environment run
  `python -m pip install -e .` then `python -m pip list --format=freeze`, and record
  the date and Python version. Compare it with the CI `audit` job resolution; the
  runtime floors in `pyproject.toml` mean the resolved set can move.
- **Advisory review.** `pip_audit` is the recurring scan. Revalidate findings
  against primary sources before changing a pin and record reviewer, reason and
  date. A clean scan is not evidence that a version is safe in general.
- **Action pinning.** Every GitHub Action is pinned to a commit SHA with a version
  comment; Dependabot groups update proposals for review.
- **A pin is not proof of safety.** An exact pin or hashed lock prevents silent
  substitution and drift; it does not prove the artifact is free of
  vulnerabilities. Exceptions need a reason, owner, and expiry.
  `scripts/nox.sh` is a lint heuristic, not authorship or license proof.