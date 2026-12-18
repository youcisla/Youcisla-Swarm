"""Content-addressed cache scoping and context strategy comparison (S5-03)."""

from __future__ import annotations

import gzip
import hashlib
import json
import time
import tracemalloc
from collections import OrderedDict
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from .context_budget import bound_output, measure_tokens


def text_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        pairs = sorted(value.items(), key=lambda item: str(item[0]))
        return {"$dict": [[str(key), _canonical_value(item)] for key, item in pairs]}
    if isinstance(value, tuple):
        return {"$tuple": [_canonical_value(item) for item in value]}
    if isinstance(value, list):
        return {"$list": [_canonical_value(item) for item in value]}
    if isinstance(value, (set, frozenset)):
        normalized = [_canonical_value(item) for item in value]
        normalized.sort(key=lambda item: json.dumps(item, sort_keys=True, separators=(",", ":")))
        return {"$set": normalized}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return {"$repr": repr(value)}


def canonical_digest(config: Any) -> str:
    normalized = _canonical_value(config)
    rendered = json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(rendered.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CacheKey:
    project_scope: str
    trust_scope: str
    model: str
    config_digest: str
    content_digest: str

    def __post_init__(self) -> None:
        for name in (
            "project_scope",
            "trust_scope",
            "model",
            "config_digest",
            "content_digest",
        ):
            if not getattr(self, name):
                raise ValueError(f"cache key {name} is required")


def make_cache_key(
    *,
    project_scope: str,
    trust_scope: str,
    model: str,
    config: Any,
    content: str,
) -> CacheKey:
    return CacheKey(
        project_scope=project_scope,
        trust_scope=trust_scope,
        model=model,
        config_digest=canonical_digest(config),
        content_digest=text_digest(content),
    )


@dataclass(frozen=True)
class CacheStats:
    hits: int
    misses: int
    invalidations: int
    evictions: int
    entries: int


@dataclass
class _Entry:
    value: Any
    content_digest: str
    project_scope: str
    trust_scope: str
    hits: int = 0


@dataclass
class ScopedCache:
    """Bounded in-memory cache keyed by content, config, model and trust scope."""

    max_entries: int = 128
    _entries: OrderedDict[CacheKey, _Entry] = field(default_factory=OrderedDict)
    _hits: int = 0
    _misses: int = 0
    _invalidations: int = 0
    _evictions: int = 0

    def __post_init__(self) -> None:
        if self.max_entries < 0:
            raise ValueError("max_entries must be non-negative")

    def put(
        self,
        key: CacheKey,
        value: Any,
        *,
        current_content_digest: str | None = None,
    ) -> None:
        if current_content_digest is not None and current_content_digest != key.content_digest:
            raise ValueError("current content digest does not match cache key")
        if self.max_entries == 0:
            return
        if key in self._entries:
            existing = self._entries.pop(key)
            existing.value = deepcopy(value)
            existing.content_digest = key.content_digest
            self._entries[key] = existing
            return
        while len(self._entries) >= self.max_entries:
            self._entries.popitem(last=False)
            self._evictions += 1
        self._entries[key] = _Entry(
            value=deepcopy(value),
            content_digest=key.content_digest,
            project_scope=key.project_scope,
            trust_scope=key.trust_scope,
        )

    def get(self, key: CacheKey, *, current_content_digest: str | None = None) -> Any | None:
        entry = self._entries.get(key)
        if entry is None:
            self._misses += 1
            return None
        if current_content_digest is not None and current_content_digest != entry.content_digest:
            del self._entries[key]
            self._invalidations += 1
            self._misses += 1
            return None
        if (
            entry.project_scope != key.project_scope
            or entry.trust_scope != key.trust_scope
            or entry.content_digest != key.content_digest
        ):
            self._misses += 1
            return None
        self._hits += 1
        return deepcopy(entry.value)

    def invalidate(self, key: CacheKey, *, current_content_digest: str | None = None) -> bool:
        entry = self._entries.get(key)
        if entry is None:
            return False
        if current_content_digest is not None and current_content_digest == entry.content_digest:
            return False
        del self._entries[key]
        self._invalidations += 1
        return True

    def invalidate_matching(
        self,
        *,
        project_scope: str,
        trust_scope: str,
        model: str | None = None,
        config_digest: str | None = None,
        content_digest: str | None = None,
    ) -> int:
        keys = [
            key
            for key in list(self._entries)
            if key.project_scope == project_scope
            and key.trust_scope == trust_scope
            and (model is None or key.model == model)
            and (config_digest is None or key.config_digest == config_digest)
            and (content_digest is None or key.content_digest == content_digest)
        ]
        for key in keys:
            del self._entries[key]
        self._invalidations += len(keys)
        return len(keys)

    def clear_scope(self, *, project_scope: str, trust_scope: str | None = None) -> int:
        keys = [
            key
            for key in list(self._entries)
            if key.project_scope == project_scope
            and (trust_scope is None or key.trust_scope == trust_scope)
        ]
        for key in keys:
            del self._entries[key]
        return len(keys)

    def stats(self) -> CacheStats:
        return CacheStats(
            hits=self._hits,
            misses=self._misses,
            invalidations=self._invalidations,
            evictions=self._evictions,
            entries=len(self._entries),
        )


@dataclass(frozen=True)
class GzipResult:
    data: bytes
    original_bytes: int
    compressed_bytes: int
    ratio: float
    sha256: str


def gzip_compress(text: str) -> GzipResult:
    raw = text.encode("utf-8")
    compressed = gzip.compress(raw, compresslevel=9, mtime=0)
    return GzipResult(
        data=compressed,
        original_bytes=len(raw),
        compressed_bytes=len(compressed),
        ratio=round(len(compressed) / max(1, len(raw)), 4),
        sha256=hashlib.sha256(compressed).hexdigest(),
    )


def gzip_decompress(result: GzipResult) -> str:
    return gzip.decompress(result.data).decode("utf-8")


@dataclass(frozen=True)
class SummaryResult:
    text: str
    truncated: bool
    original_tokens: int
    tokens: int
    method: str
    omitted_chars: int = 0


def summarize_on_demand(
    text: str,
    *,
    max_tokens: int,
    tokenizer: Any = None,
    allow_tiktoken: bool = True,
) -> SummaryResult:
    """Deterministic bounded head summary with an omission marker when it fits."""
    if max_tokens < 0:
        raise ValueError("max_tokens must be non-negative")
    original = measure_tokens(text, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken)
    if original.tokens <= max_tokens:
        return SummaryResult(text, False, original.tokens, original.tokens, original.method)
    if max_tokens == 0:
        return SummaryResult("", True, original.tokens, 0, original.method, len(text))
    marker = "\n...[summary omitted]"
    marker_tokens = measure_tokens(
        marker, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken
    ).tokens
    if marker_tokens > max_tokens:
        marker = "…"
        marker_tokens = measure_tokens(
            marker, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken
        ).tokens
    if marker_tokens > max_tokens:
        marker = ""
        marker_tokens = 0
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
    rendered = best + marker
    count = measure_tokens(rendered, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken).tokens
    return SummaryResult(
        rendered,
        True,
        original.tokens,
        count,
        original.method,
        len(text) - len(best),
    )


def compare_context_strategies(
    text: str,
    *,
    max_tokens: int,
    reference: str | None = None,
    tokenizer: Any = None,
    allow_tiktoken: bool = True,
    reference_store: Any = None,
) -> dict[str, Any]:
    """Compare summary, truncation-pointer and optional gzip deterministically."""
    original_measure = measure_tokens(text, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken)
    summary = summarize_on_demand(
        text,
        max_tokens=max_tokens,
        tokenizer=tokenizer,
        allow_tiktoken=allow_tiktoken,
    )
    truncated = bound_output(
        text,
        max_tokens=max_tokens,
        reference=reference,
        tokenizer=tokenizer,
        allow_tiktoken=allow_tiktoken,
        reference_store=reference_store,
    )
    compressed = gzip_compress(text)
    return {
        "retention": {
            "persisted": truncated.retained,
            "retention_status": truncated.retention_status,
            "raw_secrets_persisted": False,
            "note": "pass a secret-screened ReferenceStore to retain the original; no persistence by default",
        },
        "original": {
            "tokens": original_measure.tokens,
            "method": original_measure.method,
            "bytes": len(text.encode("utf-8")),
            "sha256": text_digest(text),
        },
        "on_demand_summary": {
            "text": summary.text,
            "tokens": summary.tokens,
            "truncated": summary.truncated,
            "omitted_chars": summary.omitted_chars,
            "method": summary.method,
        },
        "truncate_with_pointer": {
            "text": truncated.text,
            "tokens": truncated.returned_tokens,
            "truncated": truncated.truncated,
            "reference": truncated.reference,
            "method": truncated.method,
        },
        "optional_gzip": {
            "original_bytes": compressed.original_bytes,
            "compressed_bytes": compressed.compressed_bytes,
            "ratio": compressed.ratio,
            "deterministic_sha256": compressed.sha256,
            "lossless_roundtrip": gzip_decompress(compressed) == text,
            "inline_tokens": original_measure.tokens,
            "method": original_measure.method,
        },
    }


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * fraction)))
    return round(ordered[index], 3)


def _measure_summary_run(
    text: str,
    *,
    iterations: int,
    max_tokens: int,
    cache_enabled: bool,
    tokenizer: Any = None,
    allow_tiktoken: bool = True,
) -> dict[str, Any]:
    key = make_cache_key(
        project_scope="local-fixture",
        trust_scope="local-fixture",
        model="none",
        config={"max_tokens": max_tokens},
        content=text,
    )
    cache = ScopedCache(max_entries=8)
    timings: list[float] = []
    cpu_total = 0.0
    peak_memory = 0
    total_tokens = 0
    successes = 0
    for _ in range(iterations):
        tracemalloc.start()
        wall_start = time.perf_counter()
        cpu_start = time.process_time()
        cached = cache.get(key) if cache_enabled else None
        if cached is not None:
            summary = cached
        else:
            summary = summarize_on_demand(
                text,
                max_tokens=max_tokens,
                tokenizer=tokenizer,
                allow_tiktoken=allow_tiktoken,
            )
            if cache_enabled:
                cache.put(key, summary)
        wall_ms = (time.perf_counter() - wall_start) * 1000.0
        cpu_total += (time.process_time() - cpu_start) * 1000.0
        _current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        peak_memory = max(peak_memory, int(peak))
        timings.append(wall_ms)
        total_tokens += summary.tokens
        if summary.tokens <= max_tokens and (summary.text != "" or max_tokens == 0 or text == ""):
            successes += 1
    stats = cache.stats()
    return {
        "iterations": iterations,
        "cache_hits": stats.hits if cache_enabled else 0,
        "cache_misses": stats.misses if cache_enabled else 0,
        "p50_ms": _percentile(timings, 0.5),
        "p95_ms": _percentile(timings, 0.95),
        "cpu_ms_total": round(cpu_total, 3),
        "peak_memory_bytes": peak_memory,
        "successful_tasks": successes,
        "tokens_per_success": round(total_tokens / successes, 2) if successes else None,
        "cost_tokens_per_success": round(total_tokens / successes, 2) if successes else None,
        "cost_note": "token-cost proxy only; provider billing not measured",
        "memory_note": "tracemalloc Python allocations only; not RSS",
    }


def measure_cache_effect(
    text: str,
    *,
    iterations: int = 10,
    max_tokens: int = 200,
    tokenizer: Any = None,
    allow_tiktoken: bool = True,
) -> dict[str, Any]:
    """Measure cache-disabled vs cache-enabled summary work with an A/A control.

    Timings and memory are environment-dependent diagnostics, not stable
    qualification gates; token/success counts are deterministic fixtures.
    """
    if iterations < 1:
        raise ValueError("iterations must be positive")
    if max_tokens < 0:
        raise ValueError("max_tokens must be non-negative")
    cold = _measure_summary_run(
        text,
        iterations=iterations,
        max_tokens=max_tokens,
        cache_enabled=False,
        tokenizer=tokenizer,
        allow_tiktoken=allow_tiktoken,
    )
    warm = _measure_summary_run(
        text,
        iterations=iterations,
        max_tokens=max_tokens,
        cache_enabled=True,
        tokenizer=tokenizer,
        allow_tiktoken=allow_tiktoken,
    )
    aa_first = _measure_summary_run(
        text,
        iterations=iterations,
        max_tokens=max_tokens,
        cache_enabled=False,
        tokenizer=tokenizer,
        allow_tiktoken=allow_tiktoken,
    )
    noise_ratio = round(
        max(aa_first["p95_ms"], cold["p95_ms"])
        / max(0.001, min(aa_first["p95_ms"], cold["p95_ms"])),
        3,
    )
    return {
        "schema_version": 1,
        "iterations": iterations,
        "max_tokens": max_tokens,
        "cold_cache_disabled": cold,
        "warm_cache_enabled": warm,
        "aa_noise_control": {
            "first": aa_first,
            "second": cold,
            "p95_ratio": noise_ratio,
            "note": "A/A runs use identical configuration; timing noise is environment-dependent",
        },
        "notes": [
            "Cold/warm here compare cache-disabled vs cache-enabled summary work.",
            "Process-level cold/warm startup is measured separately by scripts/bench.py.",
            "No provider call, filesystem persistence or billing measurement is performed.",
        ],
    }
