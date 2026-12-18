# Optional activation adapters

`agent_foundry/activation.py` implements the S2-04 activation surface. All
features are optional and reversible; existing hook scripts and installer
entry points are unchanged.

## Action mappings

`action_mappings(harness)` returns deterministic `discover`, `plan`, `execute`,
`verify` and `status` entries. Only the documented Claude Code `/skills`
discovery command is marked native; plan/execute/verify/status and all other
harnesses (including unknown harnesses) use explicit CLI commands from the
runtime. There is no host-name inference. The separate `claude_code_plugin.json`
command file is not advertised by `.claude-plugin/plugin.json`, so it is not
claimed as a verified native action here.

## Compact bootstrap

`bootstrap_text(root, mode="compact")` renders the existing committed compact
index wrapped in the SessionStart guidance (full mode is available explicitly)
and raises if the compact wrapper exceeds the ~1200 approximate-token ceiling.
`bootstrap_enabled(config, env)` honours the rollback switch:
`AGENT_FOUNDRY_NO_BOOTSTRAP=1` disables injection regardless of config;
`activation.bootstrap = false` or `bootstrap_enabled = false` in config also
disables it. Metadata overhead is bounded (measured by
`tests/test_activation_sprint2.py`).

## Hook coexistence and rollback

`merge_hook_settings(settings, harness=..., event=..., command=...)` adds one
managed hook entry only when no managed entry exists, updating the command in
place if it changes; it preserves all third-party hooks and unrelated settings
(management is identified by the explicit `agent_foundry_managed` marker or the
exact managed command, never a substring). `remove_managed_hooks(settings)`
removes only managed entries for rollback. Cursor entries use the flat shape.
Installer markers remain at manifest version 3 and the existing v2-to-v3
upgrade path in `scripts/test-install.js` remains intact; reverting adapter
configuration (`AGENT_FOUNDRY_NO_BOOTSTRAP=1` or config switch) plus
`remove_managed_hooks` restores the prior setup (host-manifest rollback beyond
the installer's v2 upgrade path is not automated).

## Activation planning

`activation_plan(prompt, registry, max_skills=2, min_score=0.15)` ranks skills
on the deterministic lexical planner, skips the generic fallback and weak
matches below `min_score`, loads at most `max_skills` selected bodies, verifies
the body *after frontmatter* is non-empty, and returns the body text plus
availability/character counts and a metadata-token estimate. If metadata
overhead exceeds the budget it fails closed (no selections). It does not log
raw prompts or call a provider; weak prompts select nothing.
