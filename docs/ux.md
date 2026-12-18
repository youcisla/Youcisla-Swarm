# UX helpers

`agent_foundry/ux.py` provides deterministic plain-text UX helpers for
actionable errors, routing explanations, dry-run planning and offline guidance
(S9-02).

- `format_error(code, message, hint="", docs_path="", retryable=False)` emits
  plain text without ANSI/color dependence or control characters; ANSI is
  stripped before redaction (`governance.redact_text`) and newlines/tabs are
  collapsed to spaces so untrusted messages cannot forge extra output lines.
  It includes code, hint, docs reference and retryability.
- `explain_routing(decision, requested_skill=..., body_observed=...,
  confidence_value=...)` explains strategy, extra-call budget, reason codes,
  diagnostics, fallback/native planning source and selection/body-observation
  status. It never claims Description Trap without body observation and only
  emits heuristic confidence labels. All returned fields (`strategy`,
  `reasons`, `diagnostics`, `planning_source`, selection skill/note) are
  sanitized/redacted plain text, not only the formatted `text`.
- `dry_run_plan(prompt, budget_tokens=0, allowed_effects=("read",),
  capabilities=None, allow_managed=False)` composes `task_assessment` +
  `strategy.select_strategy` into an explicitly non-executing plan
  (`dry_run=True`, `executed=False`) with declared permissions, prompt digest
  and notes that host instructions remain advisory unless governed.
- `offline_mode_guidance()` reports offline capability, no required network/
  model calls, rollback controls and plain-text accessibility.

## Offline CLI/UX audit (S9-02)

Audited from source/tests without installing into user homes:

- Help/setup/config: `agent-foundry --help`, `agent-foundry init` and
  `Config.load`/`Config.save` expose documented defaults; `init_config(force=False)`
  leaves an existing `config.toml` byte-for-byte intact (tested in
  `tests/test_sprint9.py`).
- Errors/diagnostics/mode: routing/strategy helpers explain modes and
  fallbacks; `format_error` provides actionable plain-text errors; dry-run
  output declares permissions and never executes.
- Existing installer tests cover dry-run/unchanged-tree behavior and preserve
  unmanaged/modified skill directories; activation preserves third-party hooks.
- UX helpers are library APIs and are not yet wired into every CLI subcommand;
  no live fresh-install/upgrade/uninstall or setup-time figure is claimed.

Limits: these are deterministic helpers, not a full interactive UI or live
installer. Fresh-install/upgrade/uninstall and setup-time measurements were not
run in this offline environment and no adoption/setup-time figures are
claimed; existing installer/CLI tests remain the scripted checks.
