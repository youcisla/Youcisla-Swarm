"""Deterministic per-task context accounting and budget planning (S5-01)."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from . import policy, spill

COMPONENT_KINDS = (
    "host_metadata",
    "skill_body",
    "mcp_schema",
    "system_instructions",
    "project_instructions",
    "memory",
    "tool_output",
    "additional_calls",
)
APPROX_METHOD = "bytes/4 (APPROXIMATE)"
TIKTOKEN_METHOD = "tiktoken:cl100k_base (APPROXIMATE)"
CUSTOM_METHOD = "custom (APPROXIMATE)"
DEFAULT_LAZY_THRESHOLD = 1500


@dataclass(frozen=True)
class TokenMeasurement:
    tokens: int
    method: str


class ReferenceStore(Protocol):
    """Recoverable storage for omitted/lazy content."""

    def put(self, reference: str, content: str) -> bool: ...

    def get(self, reference: str) -> str | None: ...


class SpillReferenceStore:
    """Private spill-backed reference store; refuses content with secret-like data."""

    def __init__(self, root: Path | str, *, session_id: str = "context"):
        self.root = Path(root)
        self.session_id = session_id

    def _execution_id(self, reference: str) -> str:
        return hashlib.sha256(reference.encode("utf-8")).hexdigest()[:32]

    def put(self, reference: str, content: str) -> bool:
        if not reference or not isinstance(content, str) or not content:
            return False
        if policy.scan_text(content, "outbound"):
            return False
        path = spill.save_output(
            self.root,
            session_id=self.session_id,
            execution_id=self._execution_id(reference),
            text=content,
        )
        return path is not None

    def get(self, reference: str) -> str | None:
        if not reference:
            return None
        try:
            path = spill.output_path(
                self.root,
                session_id=self.session_id,
                execution_id=self._execution_id(reference),
            )
        except OSError:
            return None
        return spill.read_output(str(path))


@lru_cache(maxsize=1)
def _tiktoken_encoder() -> Callable[[str], Any] | None:
    try:
        import tiktoken

        encoding = tiktoken.get_encoding("cl100k_base")
        return lambda text: encoding.encode(text, disallowed_special=())
    except Exception:
        return None


def _normalize_count(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("tokenizer returned a boolean")
    if isinstance(value, int):
        if value < 0:
            raise ValueError("tokenizer returned a negative count")
        return value
    if isinstance(value, (list, tuple)):
        return len(value)
    count = int(value)
    if count < 0:
        raise ValueError("tokenizer returned a negative count")
    return count


def measure_tokens(
    text: str, *, tokenizer: Any = None, allow_tiktoken: bool = True
) -> TokenMeasurement:
    """Measure text tokens with an optional tokenizer, labelled APPROXIMATE."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    if tokenizer is not None:
        if callable(tokenizer):
            return TokenMeasurement(_normalize_count(tokenizer(text)), CUSTOM_METHOD)
        encode = getattr(tokenizer, "encode", None)
        if callable(encode):
            return TokenMeasurement(_normalize_count(encode(text)), CUSTOM_METHOD)
        raise TypeError("tokenizer must be callable or expose encode()")
    if allow_tiktoken:
        encode = _tiktoken_encoder()
        if encode is not None:
            return TokenMeasurement(_normalize_count(encode(text)), TIKTOKEN_METHOD)
    approximate = max(0, (len(text.encode("utf-8")) + 3) // 4)
    return TokenMeasurement(approximate, APPROX_METHOD)


@dataclass(frozen=True)
class ContextItem:
    id: str
    kind: str
    content: str
    provenance: tuple[str, ...] = ()
    critical: bool = False
    lazy: bool = False
    source_ref: str | None = None

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("context item id is required")
        if self.kind not in COMPONENT_KINDS:
            raise ValueError(
                f"unknown context component kind {self.kind!r}; expected one of {COMPONENT_KINDS}"
            )


@dataclass(frozen=True)
class SelectedItem:
    id: str
    kind: str
    content: str
    tokens: int
    method: str
    provenance: tuple[str, ...]
    merged_ids: tuple[str, ...]
    content_digest: str


@dataclass(frozen=True)
class LazyReference:
    id: str
    kind: str
    reference: str
    content_digest: str
    original_tokens: int
    provenance: tuple[str, ...]
    merged_ids: tuple[str, ...]
    retained: bool = False


@dataclass(frozen=True)
class DuplicateDrop:
    id: str
    duplicate_of: str
    digest: str
    provenance: tuple[str, ...]


@dataclass(frozen=True)
class ContextPlan:
    status: str
    budget_tokens: int
    used_tokens: int
    remaining_tokens: int
    selected: tuple[SelectedItem, ...]
    lazy_references: tuple[LazyReference, ...]
    duplicates: tuple[DuplicateDrop, ...]
    component_tokens: Mapping[str, int]
    original_component_tokens: Mapping[str, int]
    diagnostics: tuple[str, ...]
    token_methods: tuple[str, ...]
    lazy_tokens_reserved: int = 0

    @property
    def blocked(self) -> bool:
        return self.status == "budget_exhausted"

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "budget_tokens": self.budget_tokens,
            "used_tokens": self.used_tokens,
            "remaining_tokens": self.remaining_tokens,
            "selected": [
                {
                    "id": item.id,
                    "kind": item.kind,
                    "tokens": item.tokens,
                    "method": item.method,
                    "provenance": list(item.provenance),
                    "merged_ids": list(item.merged_ids),
                    "content_digest": item.content_digest,
                }
                for item in self.selected
            ],
            "lazy_references": [
                {
                    "id": item.id,
                    "kind": item.kind,
                    "reference": item.reference,
                    "content_digest": item.content_digest,
                    "original_tokens": item.original_tokens,
                    "provenance": list(item.provenance),
                    "merged_ids": list(item.merged_ids),
                    "retained": item.retained,
                }
                for item in self.lazy_references
            ],
            "duplicates": [
                {
                    "id": item.id,
                    "duplicate_of": item.duplicate_of,
                    "digest": item.digest,
                    "provenance": list(item.provenance),
                }
                for item in self.duplicates
            ],
            "component_tokens": dict(self.component_tokens),
            "original_component_tokens": dict(self.original_component_tokens),
            "diagnostics": list(self.diagnostics),
            "token_methods": list(self.token_methods),
            "lazy_tokens_reserved": self.lazy_tokens_reserved,
        }


@dataclass(frozen=True)
class _MergedItem:
    first: ContextItem
    digest: str
    provenance: tuple[str, ...]
    merged_ids: tuple[str, ...]
    critical: bool
    lazy: bool


@dataclass(frozen=True)
class BoundedOutput:
    text: str
    truncated: bool
    reference: str
    original_tokens: int
    returned_tokens: int
    method: str
    retained: bool = False
    retention_status: str = "not_requested"

    @property
    def complete(self) -> bool:
        return not self.truncated


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _unique(values: Sequence[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            ordered.append(value)
    return tuple(ordered)


def _merge_items(items: Sequence[ContextItem]) -> tuple[list[_MergedItem], list[DuplicateDrop]]:
    merged: dict[str, _MergedItem] = {}
    order: list[str] = []
    duplicates: list[DuplicateDrop] = []
    for item in items:
        digest = _digest(item.content)
        existing = merged.get(digest)
        if existing is None:
            merged[digest] = _MergedItem(
                first=item,
                digest=digest,
                provenance=_unique(item.provenance),
                merged_ids=(item.id,),
                critical=item.critical,
                lazy=item.lazy,
            )
            order.append(digest)
            continue
        merged[digest] = _MergedItem(
            first=existing.first,
            digest=digest,
            provenance=_unique((*existing.provenance, *item.provenance)),
            merged_ids=(*existing.merged_ids, item.id),
            critical=existing.critical or item.critical,
            lazy=existing.lazy and item.lazy,
        )
        duplicates.append(
            DuplicateDrop(
                id=item.id,
                duplicate_of=existing.first.id,
                digest=digest,
                provenance=_unique(item.provenance),
            )
        )
    return [merged[digest] for digest in order], duplicates


def plan_context(
    items: Sequence[ContextItem],
    *,
    budget_tokens: int,
    tokenizer: Any = None,
    allow_tiktoken: bool = True,
    lazy_threshold_tokens: int = DEFAULT_LAZY_THRESHOLD,
    reference_store: ReferenceStore | None = None,
) -> ContextPlan:
    """Plan inline/lazy context under a budget without truncating critical data."""
    if budget_tokens < 0:
        raise ValueError("budget_tokens must be non-negative")
    if lazy_threshold_tokens < 0:
        raise ValueError("lazy_threshold_tokens must be non-negative")
    ids = [item.id for item in items]
    if len(ids) != len(set(ids)):
        raise ValueError("context item ids must be unique")
    merged_items, duplicates = _merge_items(items)

    original_component: dict[str, int] = {}
    measured: list[tuple[_MergedItem, TokenMeasurement]] = []
    methods: list[str] = []
    for item in merged_items:
        measurement = measure_tokens(
            item.first.content, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken
        )
        measured.append((item, measurement))
        methods.append(measurement.method)
        original_component[item.first.kind] = (
            original_component.get(item.first.kind, 0) + measurement.tokens
        )

    critical_required = sum(measurement.tokens for item, measurement in measured if item.critical)
    if critical_required > budget_tokens:
        return ContextPlan(
            status="budget_exhausted",
            budget_tokens=budget_tokens,
            used_tokens=0,
            remaining_tokens=0,
            selected=(),
            lazy_references=(),
            duplicates=tuple(duplicates),
            component_tokens={},
            original_component_tokens=original_component,
            diagnostics=("BUDGET_EXHAUSTED_CRITICAL",),
            token_methods=tuple(_unique(methods)),
            lazy_tokens_reserved=0,
        )

    used = 0
    component: dict[str, int] = {}
    selected: list[SelectedItem] = []
    lazy_refs: list[LazyReference] = []
    diagnostics: list[str] = []
    reserved = 0
    future_critical = critical_required
    trimmed = False

    for item, measurement in measured:
        first = item.first
        if item.critical:
            future_critical -= measurement.tokens
            used += measurement.tokens
            component[first.kind] = component.get(first.kind, 0) + measurement.tokens
            selected.append(
                SelectedItem(
                    id=first.id,
                    kind=first.kind,
                    content=first.content,
                    tokens=measurement.tokens,
                    method=measurement.method,
                    provenance=item.provenance,
                    merged_ids=item.merged_ids,
                    content_digest=item.digest,
                )
            )
            continue
        is_lazy = item.lazy or measurement.tokens > lazy_threshold_tokens
        if is_lazy:
            reference = first.source_ref or f"context://{item.digest[:16]}"
            ref_measurement = measure_tokens(
                reference, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken
            )
            if used + reserved + ref_measurement.tokens + future_critical <= budget_tokens:
                retained = False
                if reference_store is None:
                    diagnostics.append(f"REFERENCE_NOT_RETAINED:{first.id}")
                elif policy.scan_text(first.content, "outbound"):
                    diagnostics.append(f"RETENTION_REFUSED_SECRET:{first.id}")
                else:
                    try:
                        retained = bool(reference_store.put(reference, first.content))
                    except Exception:
                        retained = False
                    if not retained:
                        diagnostics.append(f"RETENTION_FAILED:{first.id}")
                reserved += ref_measurement.tokens
                lazy_refs.append(
                    LazyReference(
                        id=first.id,
                        kind=first.kind,
                        reference=reference,
                        content_digest=item.digest,
                        original_tokens=measurement.tokens,
                        provenance=item.provenance,
                        merged_ids=item.merged_ids,
                        retained=retained,
                    )
                )
                methods.append(ref_measurement.method)
            else:
                trimmed = True
                diagnostics.append(f"BUDGET_TRIM:{first.id}")
            continue
        if used + reserved + measurement.tokens + future_critical <= budget_tokens:
            used += measurement.tokens
            component[first.kind] = component.get(first.kind, 0) + measurement.tokens
            selected.append(
                SelectedItem(
                    id=first.id,
                    kind=first.kind,
                    content=first.content,
                    tokens=measurement.tokens,
                    method=measurement.method,
                    provenance=item.provenance,
                    merged_ids=item.merged_ids,
                    content_digest=item.digest,
                )
            )
        else:
            trimmed = True
            diagnostics.append(f"BUDGET_TRIM:{first.id}")

    if duplicates:
        diagnostics.append(f"DUPLICATES_DEDUPED:{len(duplicates)}")
    if trimmed:
        diagnostics.append("PARTIAL_CONTEXT")
    return ContextPlan(
        status="ok",
        budget_tokens=budget_tokens,
        used_tokens=used + reserved,
        remaining_tokens=budget_tokens - used - reserved,
        selected=tuple(selected),
        lazy_references=tuple(lazy_refs),
        duplicates=tuple(duplicates),
        component_tokens=component,
        original_component_tokens=original_component,
        diagnostics=tuple(diagnostics),
        token_methods=tuple(_unique(methods)),
        lazy_tokens_reserved=reserved,
    )


def _marker_fit(
    full_marker: str,
    max_tokens: int,
    *,
    tokenizer: Any,
    allow_tiktoken: bool,
) -> tuple[str, int]:
    marker = full_marker
    count = measure_tokens(marker, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken).tokens
    if count <= max_tokens:
        return marker, count
    ellipsis = "…"
    count = measure_tokens(ellipsis, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken).tokens
    if count <= max_tokens:
        return ellipsis, count
    return "", 0


def _retain_if_possible(
    text: str,
    reference: str,
    store: ReferenceStore | None,
) -> tuple[bool, str]:
    if store is None:
        return False, "not_requested"
    if policy.scan_text(text, "outbound"):
        return False, "refused_secret"
    try:
        if bool(store.put(reference, text)):
            return True, "retained"
    except Exception:
        return False, "failed"
    return False, "failed"


def bound_output(
    text: str,
    *,
    max_tokens: int,
    reference: str | None = None,
    tokenizer: Any = None,
    allow_tiktoken: bool = True,
    reference_store: ReferenceStore | None = None,
) -> BoundedOutput:
    """Bound text to a token budget with a reference and optional retention."""
    if max_tokens < 0:
        raise ValueError("max_tokens must be non-negative")
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    ref = reference or f"spill://{_digest(text)[:16]}"
    original = measure_tokens(text, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken)
    method = original.method
    if original.tokens <= max_tokens:
        return BoundedOutput(
            text=text,
            truncated=False,
            reference=ref,
            original_tokens=original.tokens,
            returned_tokens=original.tokens,
            method=method,
            retention_status="not_needed",
        )
    retained, retention_status = _retain_if_possible(text, ref, reference_store)
    if max_tokens == 0:
        return BoundedOutput(
            text="",
            truncated=True,
            reference=ref,
            original_tokens=original.tokens,
            returned_tokens=0,
            method=method,
            retained=retained,
            retention_status=retention_status,
        )
    marker, marker_tokens = _marker_fit(
        f"\n...[truncated; full output: {ref}]",
        max_tokens,
        tokenizer=tokenizer,
        allow_tiktoken=allow_tiktoken,
    )
    allowance = max_tokens - marker_tokens
    low, high = 0, len(text)
    best = ""
    while low <= high:
        mid = (low + high) // 2
        candidate = text[:mid]
        count = measure_tokens(candidate, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken).tokens
        if count <= allowance:
            best = candidate
            low = mid + 1
        else:
            high = mid - 1
    bounded = best + marker if marker else best
    returned = measure_tokens(bounded, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken).tokens
    return BoundedOutput(
        text=bounded,
        truncated=True,
        reference=ref,
        original_tokens=original.tokens,
        returned_tokens=returned,
        method=method,
        retained=retained,
        retention_status=retention_status,
    )
