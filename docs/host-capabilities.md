# Host capability support matrix

Capability negotiation is explicit and conservative (S2-02). The runtime reads
only declared descriptors or results from supported interface probes; it never
infers capabilities from a host name. `unknown` is treated as `unsupported`
until verified.

States:

- `native` — the host interface itself provides the capability.
- `adapter` — Agent Foundry's installer/CLI/MCP hook provides it for the host.
- `partial` — only part of the capability is available; callers must not assume
  hard requirements are met.
- `unsupported` — no verified path.
- `unknown` — not verified; resolves to `unsupported` for enforcement.

Descriptor schema is version 1 (`agent_foundry.capabilities`); a newer or
changed descriptor schema degrades to all-unsupported with a warning.

The baseline below is the documented harness compatibility matrix verified on
2026-10-18 (layout matrix in `scripts/test-install.js`; real indexer smoke tests
for claude-code, codex and cursor only). Native discovery is verified for all 14
targets; `adapter` for tools/context is claimed only for the three smoke-tested
hosts, other hosts have `partial` (runtime CLI fallback, host integration not
verified). `model/effort`, `approvals` and `recovery` are runtime CLI features
available wherever the runtime runs, so they stay `partial` for every host
rather than claiming host-native controls. Host versions other than
`documented-2026-10-18` are `unknown` (effective `unsupported`) in
`descriptor_from_matrix` until an adapter declares/probes them.

| Harness | Adapter | Host baseline | discovery | tools | hooks | agents | model/effort | context | approvals | recovery |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| claude-code | 0.6.0 | documented-2026-10-18 | native | adapter | adapter | unknown | partial | adapter | partial | partial |
| claude-project | 0.6.0 | documented-2026-10-18 | native | partial | unsupported | unknown | partial | partial | partial | partial |
| codex | 0.6.0 | documented-2026-10-18 | native | adapter | unsupported | unknown | partial | adapter | partial | partial |
| cursor | 0.6.0 | documented-2026-10-18 | native | adapter | partial | unknown | partial | adapter | partial | partial |
| gemini-cli | 0.6.0 | documented-2026-10-18 | native | partial | unsupported | unknown | partial | partial | partial | partial |
| opencode | 0.6.0 | documented-2026-10-18 | native | partial | unsupported | unknown | partial | partial | partial | partial |
| hermes | 0.6.0 | documented-2026-10-18 | native | partial | unsupported | unknown | partial | partial | partial | partial |
| antigravity | 0.6.0 | documented-2026-10-18 | native | partial | unsupported | unknown | partial | partial | partial | partial |
| codebuddy | 0.6.0 | documented-2026-10-18 | native | partial | unsupported | unknown | partial | partial | partial | partial |
| joycode | 0.6.0 | documented-2026-10-18 | native | partial | unsupported | unknown | partial | partial | partial | partial |
| qwen | 0.6.0 | documented-2026-10-18 | native | partial | unsupported | unknown | partial | partial | partial | partial |
| kimi | 0.6.0 | documented-2026-10-18 | native | partial | unsupported | unknown | partial | partial | partial | partial |
| openclaw | 0.6.0 | documented-2026-10-18 | native | partial | unsupported | unknown | partial | partial | partial | partial |
| zed | 0.6.0 | documented-2026-10-18 | native | partial | unsupported | unknown | partial | partial | partial | partial |

## Probing contract

`detect_capabilities(adapter=..., host_version=..., declared=..., probes=...)`
accepts only explicit state maps or probe results (`True` -> native, `False` ->
unsupported, or a declared state string). Absent entries stay `unknown`.
`load_descriptor()` returns a conservative all-unsupported descriptor with
warnings for unknown schema versions or malformed JSON. No provider/network call
is made on this path. `scripts/host-capabilities.py --matrix` prints this matrix
and `--descriptor FILE` validates/loads a descriptor.
