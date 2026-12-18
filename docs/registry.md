# Layered skill registry

`agent_foundry/registry.py` resolves skills from ordered layers with stable
qualified IDs and explicit trust separation (S2-03).

## Precedence and IDs

- Scope precedence is deterministic: `session` > `project` > `user` > `global`.
  Layers with the same scope are ordered by label then root path.
- A skill's normalized ID comes from its folder/frontmatter name (lowercase
  kebab-case); qualified IDs are `<scope>:<skill-id>` (for example
  `project:alpha`).
- Shadows are always reported as `SHADOWED` diagnostics naming the winner and
  shadowed path; duplicates within one scope are reported as `DUPLICATE_ID`
  (case/path variants included) and resolve deterministically by path.

## Trust boundary

- Skills in the protected `policy` namespace (`policy` / `policy-*` IDs or
  frontmatter `namespace: policy`) may only come from a layer marked
  `trusted=True`. Untrusted project content attempting to declare or shadow
  them is skipped with `PROTECTED_NAMESPACE_VIOLATION`.
- Normal skill names are still separated from trust: an untrusted project
  override of a trusted skill is allowed only with a visible `SHADOWED`
  diagnostic, and resolved records carry `trusted` and `protected` flags.
- Symlink/junction targets resolving outside a layer root are refused with
  `PATH_ESCAPE`; malformed skills are diagnosed (`INVALID_SKILL`) rather than
  silently dropped.

## Lazy bodies and cache

Metadata scanning reads frontmatter/files without exposing bodies; `get_body()`
reads and caches a body on demand, keyed by size/mtime, and reloads when the
file changes. `refresh()` re-scans when files are added, removed, or modified;
`invalidate()` clears caches explicitly. Registry reads are protected by a
re-entrant lock so concurrent readers observe consistent snapshots.

## Compatibility

`LayeredSkillRegistry.to_index()` returns the existing `SkillIndex` shape
(including the `generic-reasoning` fallback and `skill_paths` map) so planner,
executor and MCP lookups continue to work without a migration adapter. The
single-root `indexer.build_index`/`get_index_cached` contracts remain unchanged.
