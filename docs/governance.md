# Execution governance

`agent_foundry/governance.py` defines an explicit execution scope and
deterministic authorization decisions at the boundary (S6-01). It complements
the existing regex/speed-bump policy in `policy.py`; it is not an OS sandbox.

- `ExecutionScope` carries identity, project roots, allowed effects (`read`,
  `write`, `network`, `execute`, `delegate`), budget tokens, optional deadline,
  exact approval digests, delegation depth/max depth, `audit_only` and
  `policy_available`. Unknown effects, negative budgets/deadlines and invalid
  depth fail construction (`ScopeViolation`).
- `attenuate_scope` creates child scopes for delegation: effects must be a
  subset, budget non-increasing, deadlines inherited or shortened, roots equal
  to or nested inside a parent root, depth incremented within
  `max_delegation_depth`; approvals are inherited and cannot be self-granted.
  `spend_budget` enforces remaining budget. `scope_digest`/`to_dict` provide
  stable identities.
- `authorize_action(scope, effect, value, now=None, cost_tokens=...,
  untrusted=..., workspace=...)` checks allowed effects, audit-only mode
  (records intent but denies risky effects with `AUDIT_ONLY_DENY`), deadline
  (defaults to current time), budget, untrusted-data restrictions
  (`UNTRUSTED_DATA_DENIED`), policy availability (`POLICY_UNAVAILABLE`),
  delegation depth, read/write path and workspace containment against
  `project_roots` (`PATH_ESCAPE`), existing `policy.py` decisions (including
  protected config denial) and outbound secret detection using both policy
  and governance secret patterns (`SECRET_EXFILTRATION`). Policy `confirm`
  decisions require an approval whose digest equals
  `scoped_action_digest(scope, effect, value, workspace=...)` (bound to the
  base scope digest, effect, value and workspace; approvals themselves are not
  part of the signed base). Forged or replay-across-scope approvals never
  match. Deny-all scopes (no effects) deny every action.
- `classify_content(source, text)` labels tool/skill/memory content as
  `untrusted_data` with `instruction_authority=False` and reports inbound risk
  rules; host/user remain instructions. Decision previews and details are
  redacted for common secret-like patterns via `redact_text`. Allowed reads
  under `policy_available=False` still carry `advisory_only=True`.
- `policy.py` remains a heuristic speed bump (obfuscation can evade regexes);
  real containment still requires host/OS sandboxing and least privilege.
  No live host enforcement adapter is wired into executor/loop here.
