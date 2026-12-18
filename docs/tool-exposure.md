# Tool exposure

`agent_foundry/tool_exposure.py` provides deterministic progressive tool
disclosure, bounded tool results and sandboxed experiment plans (S5-04).

- `ToolSpec` carries name, description, JSON-like input schema, server and
  availability; `schema_digest()` hashes canonical name/description/schema and
  the rendered schema includes the server when set so exposure and index token
  accounting reconcile. `ToolExposurePolicy` bounds inline tools, schema
  tokens and result tokens.
- `plan_tool_exposure(tools, task_text=..., policy=..., ...)` excludes
  unavailable tools (`SERVER_UNAVAILABLE:<tool>`) and ranks available tools by
  lexical overlap with `task_text`, then name. Inline exposure is bounded by
  `max_inline_tools` and `max_schema_tokens`; trimmed tools are reported with
  reasons. When progressive disclosure is enabled, hidden tools remain in a
  compact `discovery_index` (name/server/description truncated at 120 chars
  with `DESCRIPTION_TRUNCATED:<tool>` diagnostic/digest) whose token cost is
  reported separately; the plan reports full-schema tokens, exposed tokens,
  index tokens and token savings. If every tool is unavailable and
  `native_fallback` is enabled, it reports `NATIVE_FALLBACK`.
- `bound_tool_result` reuses `bound_output` to return text within
  `max_result_tokens` with a recoverable reference, truncation flag and
  optional `reference_store` retention status.
- `plan_batching` is allowed only when both `allow_batching=True` and
  `sandboxed=True`; it groups consecutive same-server calls into deterministic
  batches and reports call savings without executing anything. `plan_code_mode`
  is allowed only when both `allow_code_mode=True` and `sandboxed=True`; it is
  a planning verdict only (`executed=False`) and no generated code is executed
  by this module. Defaults disable both experiments.
- `summarize_exposure` reports schema overhead and visible-call counts against
  full exposure/native baseline metadata.

Limits: no live MCP server discovery, call execution or native CLI benchmark
is performed; lexical task/tool relevance is a simple deterministic heuristic;
call/schema savings are fixture metadata, not live native-tool call
measurements. No arbitrary code execution occurs inside or outside a sandbox
in this module.
