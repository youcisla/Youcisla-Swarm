# Optional activation adapters

`agent_foundry/activation.py` implements the S2-04 activation surface. All
features are optional and reversible; existing hook scripts and installer
entry points are unchanged.

## Action mappings

`action_mappings(harness)` returns deterministic `discover`, `plan`, `execute`,
`verify` and `status` entries. Only `claude-code` has verified native plugin
commands (`/skills`, `/plan`, `/af`); every other harness (including unknown
harnesses) falls back to explicit CLI commands from the runtime. There is no
host-name inference.

## Compact bootstrap

`bootstrap_text(root, mode="compact")` renders the existing committed compact
index wrapped in the SessionStart guidance (full mode is available explicitly).
`bootstrap_enabled(config, env)` honours the rollback switch:
`AGENT_FOUNDRY_NO_BOOTSTRAP=1` disables injection regardless of config;
`activation.bootstrap = false` or `bootstrap_enabled = false` in config also
disables it. Metadata overhead is bounded (compact wrapper ≤ ~1200 approximate
tokens; measured by `tests/test_activation_sprint2.py`).

## Hook coexistence and rollback

`merge_hook_settings(settings, harness=..., event=..., command=...)` adds one
managed hook entry only when the same command is absent; it preserves all
third-party hooks and unrelated settings. `remove_managed_hooks(settings)`
removes only managed entries for rollback. Installer markers remain at manifest
version 3 and the existing v2-to-v3 upgrade path in `scripts/test-install.js`
remains intact; reverting adapter configuration (`AGENT_FOUNDRY_NO_BOOTSTRAP=1`
or config switch) plus `remove_managed_hooks` restores the prior setup.

## Activation planning

`activation_plan(prompt, registry, max_skills=2)` ranks skills on the
deterministic lexical planner, skips the generic fallback and weak matches
(zero score), returns at most `max_skills` selections with observed body
availability/character counts and a metadata-token estimate. It does not log
raw prompts or call a provider; weak prompts select nothing.
