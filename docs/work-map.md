# Work map, replay and safe rendering

`agent_foundry/work_map.py` implements a local, bounded, event-driven work map
with replay and first-divergence diagnostics (S9-01). It makes no network or
model calls.

- `WorkMap(max_events=500, max_age_seconds=None, max_payload_chars=400)` holds
  allowlisted events (`router`, `skill`, `tool`, `agent`, `context`, `memory`,
  `verification`, `error`, `concurrency`, `signal`). `record` and `ingest`
  accept generic/foundry/harness adapter shapes; unknown payload field names
  are sanitized/dropped and listed in `dropped_unknown_fields`. ANSI/control
  sequences are stripped before redaction (`governance.redact_text`) for
  actor, adapter, payload strings and field names; payloads are recursively
  frozen/immutable in storage and deep-copied on export.
- Bounded retention removes any event older than `max_age_seconds` regardless
  of insertion/timestamp order, and keeps the newest `max_events` by
  `(timestamp, sequence)` (`dropped` count). Renderer callbacks are dispatched
  through a bounded background queue (`maxsize=64`, `flush_renderer`,
  `renderer_backpressure_drops`), so renderer exceptions/slowness never block
  `record`; three exceptions disable the renderer (`reset_renderer` clears the
  latch) and queue overflow drops render notifications only.
- `export_events()` returns independent sanitized allowlisted copies.
  `render_terminal()` outputs plain text with ANSI/control characters removed
  and newlines escaped; `render_html()` HTML-escapes all dynamic fields and
  emits no scripts. Neither renderer duplicates host context meters or makes
  network calls.
- `replay(events)` normalizes/sorts events deterministically;
  `first_divergence(expected, actual)` returns the first differing index/field.
- `interpret_selection(selected_skill, body_observed=..., confidence_value=...,
  confidence_calibrated=...)` reports `body_observed`,
  `selected_body_not_observed` or `unavailable`; selection alone never proves
  a Description Trap (`description_trap_proven=False`). Confidence labels are
  heuristic only; `confidence_value` must be a finite number in `[0, 1]`, and
  requesting calibrated confidence raises (even when no value is supplied)
  because no calibrated procedure is implemented.

Limits: the work map is in-memory (no durable event store or terminal UI
process); host adapters are normalized shapes only, not live harness hooks.
