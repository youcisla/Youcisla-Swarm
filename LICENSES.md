# License ledger

Youcisla Swarm is MIT-licensed. This ledger records the license status of each
artifact class so a bundled asset never inherits a repository-level assumption.

| Artifact class | License | Notes |
|---|---|---|
| Python package (`youcisla_swarm/`) | MIT | original work |
| Skills (`skills/`) | MIT, except two optional skills | core and most optional skills are original MIT text, except `prompt-discipline`, see below; `persistent-memory` and `chrome-devtools-mcp-bridge` are Apache-2.0 as declared in their frontmatter. No other copied third-party skill text is known. |
| Agents (`agents/`) | MIT | original work |
| Web site and generated data (`web/`) | MIT, except the fonts | generated from this repository |
| Web fonts (`web/fonts/`) | SIL OFL 1.1 | Instrument Sans, unmodified; license text in `web/fonts/OFL.txt` |
| Vendored code | none | no third-party source code is vendored |
| Python dependencies | their own licenses | not vendored; installed by pip from PyPI. `python scripts/gen-sbom.py` records the resolved versions and licenses for a release in `dist/sbom/youcisla-swarm.cdx.json`; the policy and review records are in [docs/dependencies.md](docs/dependencies.md). |
| Model weights | not distributed | providers serve models under their own terms |

## Adapted text

| Skill | Adapted from | License | What |
|---|---|---|---|
| `prompt-discipline` | [multica-ai/andrej-karpathy-skills](https://github.com/multica-ai/andrej-karpathy-skills) | MIT, as its README states | The four rules, some sentences word for word |

Rule: when a future skill or asset is adapted from an external source, record
its upstream license and attribution in this table before merging.
