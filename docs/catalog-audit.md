# Catalog audit

`agent_foundry/catalog_audit.py` and `scripts/catalog-audit.py` build the
deterministic S3-01 inventory at `evals/catalog/audit.json`:

```bash
python scripts/catalog-audit.py --out evals/catalog/audit.json
python scripts/catalog-audit.py --check
```

The audit covers every skill, agent, hook, workflow, script and skill reference:
purpose, trigger clauses, byte/4 token footprint (labelled approximate;
`foundry-baseline.py` remains the cl100k_base reference), dependencies/tags,
source/trust, maturity (`core`, `verified`, `experimental`, `deprecated` from
category/status/evidence tier), evidence tier and body-hash staleness, harness
compatibility, broken relative links (inline and reference-style links across `SKILL.md` and
reference Markdown files), executable resources, overlapping
descriptions/triggers, duplicate capability tags, and recommendations
(`retain`, `improve`, `merge`, `split` for skills with 6+ reference files,
`deprecate`). Stale evidence does not count toward verified maturity.

Current repository audit: 41 skills (31 core, 10 optional), 3 agents, 0 broken
references, 4 skill packages with executable sample resources (flagged for review),
1 overlapping pair (`verify-first` / `re-verify-findings`) and 7 recorded
conflict diagnostics. The audit is advisory evidence; promotion/deprecation
still requires explicit human or reviewed change.
