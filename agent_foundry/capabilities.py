"""Versioned host capability negotiation (S2-02).

Capabilities are accepted only from explicit adapter declarations or supported
interface probes. Host names never imply capabilities: an absent capability is
``unknown`` and resolves to ``unsupported`` until verified. Descriptor schema
changes degrade conservatively instead of enabling unverified behaviour.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import __version__

CAPABILITY_SCHEMA_VERSION = 1
CAPABILITY_NAMES = (
    "discovery",
    "tools",
    "hooks",
    "agents",
    "model_effort",
    "context",
    "approvals",
    "recovery",
)
CAPABILITY_STATES = ("native", "adapter", "partial", "unsupported", "unknown")
SUPPORTED_STATES = frozenset({"native", "adapter"})

# Verified harness baseline from docs/harness-compatibility.md (2026-10-18)
# and the installer layout matrix in scripts/test-install.js. States are
# deliberately conservative: only documented/verified paths are native or
# adapter; everything not verified is unknown, partial or unsupported.
VERIFIED_HOST_BASELINE = "documented-2026-10-18"
SUPPORT_MATRIX_VERSION = 1


def _row(
    harness: str,
    *,
    hooks: str = "unsupported",
    agents: str = "unknown",
    approvals: str = "partial",
    recovery: str = "partial",
    verified_host_integration: bool = False,
) -> dict[str, str]:
    integrated = "adapter" if verified_host_integration else "partial"
    return {
        "harness": harness,
        "adapter_version": __version__,
        "host_baseline": VERIFIED_HOST_BASELINE,
        "discovery": "native",
        "tools": integrated,
        "hooks": hooks,
        "agents": agents,
        "model_effort": "partial",
        "context": integrated,
        "approvals": approvals,
        "recovery": recovery,
    }


SUPPORT_MATRIX: tuple[dict[str, str], ...] = (
    _row("claude-code", hooks="adapter", verified_host_integration=True),
    _row("claude-project"),
    _row("codex", verified_host_integration=True),
    _row("cursor", hooks="partial", verified_host_integration=True),
    _row("gemini-cli"),
    _row("opencode"),
    _row("hermes"),
    _row("antigravity"),
    _row("codebuddy"),
    _row("joycode"),
    _row("qwen"),
    _row("kimi"),
    _row("openclaw"),
    _row("zed"),
)


class CapabilityError(ValueError):
    """Raised for a malformed capability descriptor or probe payload."""


@dataclass(frozen=True)
class CapabilityDescriptor:
    schema_version: int
    adapter: str
    host_version: str
    capabilities: dict[str, str]

    def state(self, name: str) -> str:
        if name not in CAPABILITY_NAMES:
            raise CapabilityError(f"unknown capability {name!r}")
        return self.capabilities.get(name, "unknown")

    def effective_state(self, name: str) -> str:
        state = self.state(name)
        return "unsupported" if state == "unknown" else state

    def is_available(self, name: str, *, allow_partial: bool = False) -> bool:
        state = self.effective_state(name)
        if state in SUPPORTED_STATES:
            return True
        return allow_partial and state == "partial"

    def is_native(self, name: str) -> bool:
        return self.effective_state(name) == "native"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "adapter": self.adapter,
            "host_version": self.host_version,
            "capabilities": {
                name: self.capabilities.get(name, "unknown") for name in CAPABILITY_NAMES
            },
        }


@dataclass(frozen=True)
class CapabilityResolution:
    descriptor: CapabilityDescriptor
    warnings: tuple[str, ...] = ()
    fallback_used: bool = False


def _conservative_descriptor(
    adapter: str = "unknown", host_version: str = ""
) -> CapabilityDescriptor:
    return CapabilityDescriptor(
        schema_version=CAPABILITY_SCHEMA_VERSION,
        adapter=adapter or "unknown",
        host_version=host_version if isinstance(host_version, str) else "",
        capabilities={name: "unsupported" for name in CAPABILITY_NAMES},
    )


def parse_descriptor(data: Any) -> CapabilityDescriptor:
    """Strictly parse a schema-v1 descriptor; raise CapabilityError on defects."""
    if not isinstance(data, Mapping):
        raise CapabilityError("capability descriptor must be a JSON object")
    version = data.get("schema_version")
    if version != CAPABILITY_SCHEMA_VERSION:
        raise CapabilityError(
            f"unsupported capability schema_version {version!r}; expected {CAPABILITY_SCHEMA_VERSION}"
        )
    adapter = data.get("adapter")
    if not isinstance(adapter, str) or not adapter.strip():
        raise CapabilityError("capability descriptor requires a non-empty adapter")
    host_version = data.get("host_version", "")
    if not isinstance(host_version, str):
        raise CapabilityError("host_version must be a string")
    raw = data.get("capabilities", {})
    if not isinstance(raw, Mapping):
        raise CapabilityError("capabilities must be an object")
    unknown = sorted(set(raw) - set(CAPABILITY_NAMES))
    if unknown:
        raise CapabilityError(f"unknown capability names: {', '.join(unknown)}")
    capabilities: dict[str, str] = {}
    for name in CAPABILITY_NAMES:
        state = raw.get(name, "unknown")
        if state not in CAPABILITY_STATES:
            raise CapabilityError(f"invalid state for {name}: {state!r}")
        capabilities[name] = state
    return CapabilityDescriptor(
        schema_version=CAPABILITY_SCHEMA_VERSION,
        adapter=adapter.strip(),
        host_version=host_version,
        capabilities=capabilities,
    )


def load_descriptor(source: Any) -> CapabilityResolution:
    """Load a descriptor from dict/JSON text/path with conservative fallback."""
    adapter = "unknown"
    host_version = ""
    payload: Any = source
    if isinstance(source, str):
        stripped = source.lstrip()
        looks_like_json = stripped.startswith(("{", "[", '"')) or stripped.lstrip("-").isdigit()
        if looks_like_json:
            try:
                payload = json.loads(source)
            except json.JSONDecodeError as exc:
                return CapabilityResolution(
                    descriptor=_conservative_descriptor(),
                    warnings=(f"capability descriptor is not valid JSON: {exc}",),
                    fallback_used=True,
                )
        else:
            try:
                text = Path(source).read_text(encoding="utf-8")
            except OSError as exc:
                return CapabilityResolution(
                    descriptor=_conservative_descriptor(),
                    warnings=(f"capability descriptor unreadable: {exc}",),
                    fallback_used=True,
                )
            try:
                payload = json.loads(text)
            except json.JSONDecodeError as exc:
                return CapabilityResolution(
                    descriptor=_conservative_descriptor(),
                    warnings=(f"capability descriptor is not valid JSON: {exc}",),
                    fallback_used=True,
                )
    elif isinstance(source, Path):
        try:
            text = Path(source).read_text(encoding="utf-8")
        except OSError as exc:
            return CapabilityResolution(
                descriptor=_conservative_descriptor(),
                warnings=(f"capability descriptor unreadable: {exc}",),
                fallback_used=True,
            )
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            return CapabilityResolution(
                descriptor=_conservative_descriptor(),
                warnings=(f"capability descriptor is not valid JSON: {exc}",),
                fallback_used=True,
            )
    if isinstance(payload, Mapping):
        if isinstance(payload.get("adapter"), str):
            adapter = payload["adapter"]
        if isinstance(payload.get("host_version"), str):
            host_version = payload["host_version"]
    try:
        descriptor = parse_descriptor(payload)
    except CapabilityError as exc:
        return CapabilityResolution(
            descriptor=_conservative_descriptor(adapter, host_version),
            warnings=(str(exc),),
            fallback_used=True,
        )
    return CapabilityResolution(descriptor=descriptor)


def _probe_state(value: Any) -> str:
    if isinstance(value, bool):
        return "native" if value else "unsupported"
    if isinstance(value, Mapping):
        value = value.get("state")
    if isinstance(value, str) and value in CAPABILITY_STATES:
        return value
    raise CapabilityError(f"invalid probe result: {value!r}")


def detect_capabilities(
    *,
    adapter: str,
    host_version: str = "",
    declared: Mapping[str, Any] | None = None,
    probes: Mapping[str, Any] | None = None,
) -> CapabilityResolution:
    """Detect capabilities from explicit declarations and interface probes only.

    The adapter label is metadata; it is never used as a capability heuristic.
    """
    if not isinstance(adapter, str) or not adapter.strip():
        raise CapabilityError("adapter must be a non-empty string")
    if not isinstance(host_version, str):
        raise CapabilityError("host_version must be a string")
    states = {name: "unknown" for name in CAPABILITY_NAMES}
    warnings: list[str] = []
    if declared is not None:
        if not isinstance(declared, Mapping):
            raise CapabilityError("declared capabilities must be a mapping")
        raw_declared = declared.get("capabilities", declared)
        if not isinstance(raw_declared, Mapping):
            raise CapabilityError("declared capabilities must be an object")
        for name, state in raw_declared.items():
            if name not in CAPABILITY_NAMES:
                warnings.append(f"ignored unknown declared capability {name!r}")
                continue
            if state not in CAPABILITY_STATES:
                raise CapabilityError(f"invalid state for {name}: {state!r}")
            states[name] = state
    if probes is not None:
        if not isinstance(probes, Mapping):
            raise CapabilityError("probes must be a mapping")
        for name, value in probes.items():
            if name not in CAPABILITY_NAMES:
                warnings.append(f"ignored unknown probed capability {name!r}")
                continue
            states[name] = _probe_state(value)
    descriptor = CapabilityDescriptor(
        schema_version=CAPABILITY_SCHEMA_VERSION,
        adapter=adapter.strip(),
        host_version=host_version,
        capabilities=states,
    )
    return CapabilityResolution(descriptor=descriptor, warnings=tuple(warnings))


def descriptor_from_matrix(
    harness: str, host_version: str = VERIFIED_HOST_BASELINE
) -> CapabilityDescriptor:
    """Build a descriptor from the verified matrix only for the verified baseline.

    Any other host version stays unknown (effective unsupported) until that
    version is explicitly probed or declared.
    """
    for row in SUPPORT_MATRIX:
        if row["harness"] == harness:
            if host_version != VERIFIED_HOST_BASELINE:
                return CapabilityDescriptor(
                    schema_version=CAPABILITY_SCHEMA_VERSION,
                    adapter=harness,
                    host_version=host_version,
                    capabilities={name: "unknown" for name in CAPABILITY_NAMES},
                )
            return CapabilityDescriptor(
                schema_version=CAPABILITY_SCHEMA_VERSION,
                adapter=harness,
                host_version=host_version,
                capabilities={name: row[name] for name in CAPABILITY_NAMES},
            )
    raise CapabilityError(f"no verified capability matrix entry for {harness!r}")


def render_support_matrix_markdown() -> str:
    headers = (
        "Harness",
        "Adapter",
        "Host baseline",
        *(name.replace("_", "/") for name in CAPABILITY_NAMES),
    )
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in SUPPORT_MATRIX:
        cells = (
            row["harness"],
            row["adapter_version"],
            row["host_baseline"],
            *(row[name] for name in CAPABILITY_NAMES),
        )
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)
