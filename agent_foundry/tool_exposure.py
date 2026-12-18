"""Progressive tool exposure, bounded results and sandboxed experiment plans (S5-04)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .cache_policy import canonical_digest
from .context_budget import bound_output, measure_tokens

_WORD_RE = re.compile(r"[a-z0-9_]+")


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: Mapping[str, Any] = field(default_factory=dict)
    server: str = ""
    available: bool = True
    keywords: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("tool name is required")

    def schema_digest(self) -> str:
        return canonical_digest(
            {
                "name": self.name,
                "description": self.description,
                "schema": dict(self.schema),
            }
        )

    def rendered_schema(self) -> str:
        payload = {
            "name": self.name,
            "description": self.description,
            "input_schema": dict(self.schema),
        }
        if self.server:
            payload["server"] = self.server
        return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


@dataclass(frozen=True)
class ToolExposurePolicy:
    progressive: bool = True
    max_inline_tools: int = 8
    max_schema_tokens: int = 2000
    allow_batching: bool = False
    allow_code_mode: bool = False
    sandboxed: bool = False
    native_fallback: bool = True
    max_result_tokens: int = 1000

    def __post_init__(self) -> None:
        for name in (
            "max_inline_tools",
            "max_schema_tokens",
            "max_result_tokens",
        ):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be non-negative")


@dataclass(frozen=True)
class ToolIndexEntry:
    name: str
    server: str
    description: str
    schema_digest: str


@dataclass(frozen=True)
class ToolExposurePlan:
    exposed: tuple[ToolSpec, ...]
    hidden: tuple[str, ...]
    discovery_index: tuple[ToolIndexEntry, ...]
    excluded_unavailable: tuple[str, ...]
    full_schema_tokens: int
    exposed_schema_tokens: int
    index_tokens: int
    saved_schema_tokens: int
    token_method: str
    diagnostics: tuple[str, ...]
    native_fallback: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "exposed": [
                {
                    "name": item.name,
                    "server": item.server,
                    "schema_digest": item.schema_digest(),
                }
                for item in self.exposed
            ],
            "hidden": list(self.hidden),
            "discovery_index": [
                {
                    "name": item.name,
                    "server": item.server,
                    "description": item.description,
                    "schema_digest": item.schema_digest,
                }
                for item in self.discovery_index
            ],
            "excluded_unavailable": list(self.excluded_unavailable),
            "full_schema_tokens": self.full_schema_tokens,
            "exposed_schema_tokens": self.exposed_schema_tokens,
            "index_tokens": self.index_tokens,
            "saved_schema_tokens": self.saved_schema_tokens,
            "token_method": self.token_method,
            "diagnostics": list(self.diagnostics),
            "native_fallback": self.native_fallback,
        }


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    server: str
    tool: str


@dataclass(frozen=True)
class BatchingPlan:
    allowed: bool
    batches: tuple[tuple[str, ...], ...]
    input_calls: int
    batched_calls: int
    saved_calls: int
    diagnostics: tuple[str, ...]
    executed: bool = False


@dataclass(frozen=True)
class CodeModePlan:
    allowed: bool
    sandbox_required: bool
    diagnostics: tuple[str, ...]
    executed: bool = False


def _keywords(tool: ToolSpec) -> set[str]:
    words = set(_WORD_RE.findall(tool.name.lower()))
    words.update(_WORD_RE.findall(tool.description.lower()))
    words.update(word.lower() for word in tool.keywords)
    return words


def _rank_tools(tools: Sequence[ToolSpec], task_text: str) -> list[ToolSpec]:
    query = set(_WORD_RE.findall(task_text.lower()))
    scores: list[tuple[int, str, ToolSpec]] = []
    for tool in tools:
        overlap = len(query & (_keywords(tool) | {tool.name.lower(), tool.server.lower()}))
        scores.append((-overlap, tool.name, tool))
    return [item[2] for item in sorted(scores, key=lambda entry: (entry[0], entry[1]))]


def plan_tool_exposure(
    tools: Sequence[ToolSpec],
    *,
    task_text: str = "",
    policy: ToolExposurePolicy | None = None,
    tokenizer: Any = None,
    allow_tiktoken: bool = True,
) -> ToolExposurePlan:
    policy = policy or ToolExposurePolicy()
    names = [tool.name for tool in tools]
    if len(names) != len(set(names)):
        raise ValueError("tool names must be unique")
    diagnostics: list[str] = []
    excluded = tuple(sorted(tool.name for tool in tools if not tool.available))
    for name in excluded:
        diagnostics.append(f"SERVER_UNAVAILABLE:{name}")
    available = [tool for tool in tools if tool.available]
    full_tokens = 0
    measurements: dict[str, int] = {}
    method = "bytes/4 (APPROXIMATE)"
    for tool in available:
        measurement = measure_tokens(
            tool.rendered_schema(),
            tokenizer=tokenizer,
            allow_tiktoken=allow_tiktoken,
        )
        measurements[tool.name] = measurement.tokens
        method = measurement.method
        full_tokens += measurement.tokens
    ranked = _rank_tools(available, task_text)
    if not policy.progressive:
        diagnostics.append("PROGRESSIVE_DISABLED")
    exposed: list[ToolSpec] = []
    hidden: list[ToolSpec] = []
    exposed_tokens = 0
    for tool in ranked:
        token_cost = measurements[tool.name]
        tool_limit_ok = len(exposed) < policy.max_inline_tools
        budget_ok = exposed_tokens + token_cost <= policy.max_schema_tokens
        if tool_limit_ok and budget_ok:
            exposed.append(tool)
            exposed_tokens += token_cost
        else:
            hidden.append(tool)
            if not budget_ok:
                diagnostics.append(f"SCHEMA_BUDGET_TRIM:{tool.name}")
            else:
                diagnostics.append(f"MAX_INLINE_TOOLS_TRIM:{tool.name}")
    discovery: tuple[ToolIndexEntry, ...] = ()
    index_tokens = 0
    if policy.progressive:
        ordered_hidden = sorted(hidden, key=lambda item: item.name)
        for tool in ordered_hidden:
            if len(tool.description) > 120:
                diagnostics.append(f"DESCRIPTION_TRUNCATED:{tool.name}")
        entries = [
            ToolIndexEntry(
                name=tool.name,
                server=tool.server,
                description=tool.description[:120],
                schema_digest=tool.schema_digest(),
            )
            for tool in ordered_hidden
        ]
        discovery = tuple(entries)
        index_rendered = "\n".join(
            f"{entry.name}@{entry.server}: {entry.description}" for entry in entries
        )
        if entries:
            index_tokens = measure_tokens(
                index_rendered,
                tokenizer=tokenizer,
                allow_tiktoken=allow_tiktoken,
            ).tokens
    total_exposed_cost = exposed_tokens + index_tokens
    native_fallback = policy.native_fallback and not available and bool(excluded) and not exposed
    if native_fallback:
        diagnostics.append("NATIVE_FALLBACK")
    return ToolExposurePlan(
        exposed=tuple(sorted(exposed, key=lambda item: item.name)),
        hidden=tuple(sorted(tool.name for tool in hidden)),
        discovery_index=discovery,
        excluded_unavailable=excluded,
        full_schema_tokens=full_tokens,
        exposed_schema_tokens=exposed_tokens,
        index_tokens=index_tokens,
        saved_schema_tokens=full_tokens - total_exposed_cost,
        token_method=method,
        diagnostics=tuple(diagnostics),
        native_fallback=native_fallback,
    )


def bound_tool_result(
    text: str,
    *,
    policy: ToolExposurePolicy | None = None,
    max_tokens: int | None = None,
    reference: str | None = None,
    tokenizer: Any = None,
    allow_tiktoken: bool = True,
    reference_store: Any = None,
) -> dict[str, Any]:
    policy = policy or ToolExposurePolicy()
    limit = policy.max_result_tokens if max_tokens is None else max_tokens
    bounded = bound_output(
        text,
        max_tokens=limit,
        reference=reference,
        tokenizer=tokenizer,
        allow_tiktoken=allow_tiktoken,
        reference_store=reference_store,
    )
    return {
        "text": bounded.text,
        "truncated": bounded.truncated,
        "reference": bounded.reference,
        "original_tokens": bounded.original_tokens,
        "returned_tokens": bounded.returned_tokens,
        "token_method": bounded.method,
        "retained": bounded.retained,
        "retention_status": bounded.retention_status,
    }


def schema_digests(tools: Sequence[ToolSpec]) -> dict[str, str]:
    return {tool.name: tool.schema_digest() for tool in sorted(tools, key=lambda item: item.name)}


def diff_schema_digests(previous: Mapping[str, str], current: Mapping[str, str]) -> tuple[str, ...]:
    changes: list[str] = []
    for name in sorted(set(previous) | set(current)):
        if name not in current:
            changes.append(f"SCHEMA_REMOVED:{name}")
        elif name not in previous:
            changes.append(f"SCHEMA_ADDED:{name}")
        elif previous[name] != current[name]:
            changes.append(f"SCHEMA_CHANGED:{name}")
    return tuple(changes)


def plan_batching(
    calls: Sequence[ToolCall],
    *,
    policy: ToolExposurePolicy | None = None,
) -> BatchingPlan:
    policy = policy or ToolExposurePolicy()
    if not policy.allow_batching:
        return BatchingPlan(
            False,
            (),
            len(calls),
            len(calls),
            0,
            ("BATCHING_NOT_ENABLED",),
        )
    if not policy.sandboxed:
        return BatchingPlan(
            False,
            (),
            len(calls),
            len(calls),
            0,
            ("BATCHING_REQUIRES_SANDBOX",),
        )
    groups: list[tuple[str, ...]] = []
    current: list[str] = []
    current_server = ""
    for call in calls:
        if call.server != current_server and current:
            groups.append(tuple(current))
            current = []
        current_server = call.server
        current.append(call.call_id)
    if current:
        groups.append(tuple(current))
    batched = len(groups)
    return BatchingPlan(
        True,
        tuple(groups),
        len(calls),
        batched,
        max(0, len(calls) - batched),
        ("BATCHING_PLAN_ONLY",),
    )


def plan_code_mode(policy: ToolExposurePolicy | None = None) -> CodeModePlan:
    policy = policy or ToolExposurePolicy()
    if not policy.allow_code_mode:
        return CodeModePlan(False, True, ("CODE_MODE_NOT_ENABLED",))
    if not policy.sandboxed:
        return CodeModePlan(False, True, ("CODE_MODE_REQUIRES_SANDBOX",))
    return CodeModePlan(True, True, ("CODE_MODE_PLAN_ONLY",))


def summarize_exposure(plan: ToolExposurePlan) -> dict[str, Any]:
    """Compact comparison against full schema exposure and a native baseline."""
    baseline_calls = len(plan.exposed) + len(plan.hidden)
    return {
        "full_schema_tokens": plan.full_schema_tokens,
        "shown_tokens": plan.exposed_schema_tokens + plan.index_tokens,
        "saved_schema_tokens": plan.saved_schema_tokens,
        "baseline_tool_calls": baseline_calls,
        "visible_tool_calls": len(plan.exposed),
        "native_fallback": plan.native_fallback,
        "token_method": plan.token_method,
    }
