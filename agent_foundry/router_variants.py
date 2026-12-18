"""Deterministic first-pass routing mode comparisons (S3-02).

No always-on LLM router is used. Modes are deterministic lexical/rule/N-gram
scorers with explicit abstention and clarification thresholds; optional
body-aware reranking is a deterministic overlap bonus and is disabled by
default. Benchmark rows mirror the AF-003 definitions so diagnostics remain
separate from the frozen regression gate and qualification targets.
"""

from __future__ import annotations

import math
import re
import time
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

MODES = ("rule", "lexical", "ngram", "negative_aware")
DEFAULT_MIN_SCORE = {
    "rule": 0.10,
    "lexical": 0.12,
    "ngram": 0.12,
    "negative_aware": 0.10,
}
DEFAULT_AMBIGUITY_MARGIN = 0.03
STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "that",
        "this",
        "with",
        "from",
        "how",
        "what",
        "when",
        "why",
        "where",
        "which",
        "your",
        "have",
        "will",
        "can",
        "are",
        "not",
        "but",
        "all",
        "was",
        "out",
        "use",
        "into",
        "any",
        "its",
        "our",
        "you",
        "need",
        "using",
        "before",
        "after",
    }
)
_WORD_RE = re.compile(r"[a-z0-9][a-z0-9-]{2,}")
NEGATIVE_CUES = re.compile(
    r"\b(do not|don't|never|avoid|not for|should not|must not)\b", re.IGNORECASE
)


@dataclass(frozen=True)
class VariantSkill:
    id: str
    name: str
    description: str
    trigger_patterns: tuple[str, ...]
    estimated_token_cost: Mapping[str, int]
    negative_triggers: tuple[str, ...] = ()
    body_tokens: int = 0

    def total_cost(self) -> int:
        c = self.estimated_token_cost or {}
        return int(c.get("input", 0) or 0) + int(c.get("output", 0) or 0)


@dataclass(frozen=True)
class VariantResult:
    skill_id: str
    score: float
    matched_triggers: tuple[str, ...] = ()


def coerce_skill(item: VariantSkill | Mapping[str, Any]) -> VariantSkill:
    if isinstance(item, VariantSkill):
        return item
    args = item.get("args") if isinstance(item.get("args"), Mapping) else {}
    negative = item.get("negative_triggers")
    if not isinstance(negative, (list, tuple)):
        negative = args.get("negative_triggers") if isinstance(args, Mapping) else None
    if not isinstance(negative, (list, tuple)):
        negative = []
    return VariantSkill(
        id=str(item.get("id") or item.get("skill_id") or ""),
        name=str(item.get("name") or item.get("id") or ""),
        description=str(item.get("description") or ""),
        trigger_patterns=tuple(str(p) for p in (item.get("trigger_patterns") or [])),
        estimated_token_cost=dict(item.get("estimated_token_cost") or {}),
        negative_triggers=tuple(str(p) for p in negative),
        body_tokens=int(item.get("body_tokens") or 0),
    )


def _tokens(text: str) -> list[str]:
    return [word for word in _WORD_RE.findall((text or "").lower()) if word not in STOPWORDS]


def _char_ngrams(text: str, n: int = 3) -> Counter[str]:
    compact = re.sub(r"\s+", " ", (text or "").lower()).strip()
    if len(compact) < n:
        return Counter([compact]) if compact else Counter()
    return Counter(compact[i : i + n] for i in range(len(compact) - n + 1))


def _word_bigrams(text: str) -> Counter[str]:
    words = _tokens(text)
    return Counter(f"{words[i]} {words[i + 1]}" for i in range(len(words) - 1))


def _cosine(left: Counter[str], right: Counter[str]) -> float:
    if not left or not right:
        return 0.0
    dot = sum(count * right.get(key, 0) for key, count in left.items())
    norm_left = math.sqrt(sum(count * count for count in left.values()))
    norm_right = math.sqrt(sum(count * count for count in right.values()))
    if not norm_left or not norm_right:
        return 0.0
    return dot / (norm_left * norm_right)


def _match_patterns(prompt: str, patterns: Iterable[str]) -> tuple[str, ...]:
    matched: list[str] = []
    lowered = prompt.lower()
    for pattern in patterns:
        if not pattern:
            continue
        try:
            if re.search(pattern, prompt, re.IGNORECASE | re.DOTALL):
                matched.append(pattern)
                continue
        except re.error:
            pass
        raw = pattern.replace(r"\b", "")
        if raw and raw.lower() in lowered:
            matched.append(pattern)
    return tuple(matched)


def _name_boost(prompt: str, skill: VariantSkill) -> float:
    lowered = prompt.lower()
    if skill.name and skill.name.lower() in lowered:
        return 0.2
    return 0.0


def _cost_penalty(skill: VariantSkill) -> float:
    return 1.0 / (1.0 + skill.total_cost() / 5000.0)


def _negative_penalty(prompt: str, skill: VariantSkill) -> tuple[float, tuple[str, ...]]:
    matched = _match_patterns(prompt, skill.negative_triggers)
    penalty = 0.6 * len(matched)
    if NEGATIVE_CUES.search(prompt) and matched:
        penalty += 0.1
    return penalty, matched


def _body_bonus(prompt: str, body: str) -> float:
    prompt_tokens = set(_tokens(prompt))
    body_tokens = set(_tokens(body))
    if not prompt_tokens or not body_tokens:
        return 0.0
    return min(0.08, 0.01 * len(prompt_tokens & body_tokens))


def _score_skill(
    prompt: str,
    skill: VariantSkill,
    mode: str,
    *,
    allow_body_rerank: bool,
    body: str | None,
) -> VariantResult:
    if mode not in MODES:
        raise ValueError(f"unknown routing mode {mode!r}; expected one of {MODES}")
    matched = _match_patterns(prompt, skill.trigger_patterns)
    prompt_tokens = Counter(_tokens(prompt))
    desc_tokens = Counter(_tokens(skill.description))
    lexical = _cosine(prompt_tokens, desc_tokens)
    char_cos = _cosine(_char_ngrams(prompt), _char_ngrams(skill.description))
    bigram_cos = _cosine(_word_bigrams(prompt), _word_bigrams(skill.description))
    name = _name_boost(prompt, skill)
    if mode == "rule":
        score = len(matched) * 0.30 + name
    elif mode == "lexical":
        score = lexical * 0.80 + name
    elif mode == "ngram":
        score = (0.5 * char_cos + 0.5 * bigram_cos) * 0.80 + name
    else:
        penalty, negative = _negative_penalty(prompt, skill)
        score = (len(matched) * 0.30 + lexical * 0.30 + name) - penalty
        matched = tuple([*matched, *(f"negative:{p}" for p in negative)])
    score *= _cost_penalty(skill)
    if allow_body_rerank and body:
        score += _body_bonus(prompt, body)
    return VariantResult(
        skill_id=skill.id,
        score=round(max(0.0, score), 6),
        matched_triggers=matched,
    )


def rank_variant(
    prompt: str,
    skills: Sequence[VariantSkill | Mapping[str, Any]],
    mode: str = "rule",
    *,
    limit: int = 5,
    min_score: float | None = None,
    allow_body_rerank: bool = False,
    bodies: Mapping[str, str] | None = None,
) -> list[VariantResult]:
    """Rank skills deterministically; below ``min_score`` the router abstains."""
    if mode not in MODES:
        raise ValueError(f"unknown routing mode {mode!r}; expected one of {MODES}")
    threshold = DEFAULT_MIN_SCORE[mode] if min_score is None else min_score
    results: list[VariantResult] = []
    for raw in skills:
        skill = coerce_skill(raw)
        if not skill.id:
            continue
        body = bodies.get(skill.id) if bodies and allow_body_rerank else None
        result = _score_skill(prompt, skill, mode, allow_body_rerank=allow_body_rerank, body=body)
        if result.score > 0:
            results.append(result)
    results.sort(key=lambda item: (-item.score, item.skill_id))
    if not results or results[0].score < threshold:
        return []
    return results[: max(0, limit)]


def needs_clarification(
    prompt: str,
    skills: Sequence[VariantSkill | Mapping[str, Any]],
    mode: str = "rule",
    *,
    min_score: float | None = None,
    margin: float = DEFAULT_AMBIGUITY_MARGIN,
) -> bool:
    """True when the top two eligible candidates are within ``margin``."""
    ranked = rank_variant(
        prompt, skills, mode, limit=2, min_score=min_score, allow_body_rerank=False
    )
    return len(ranked) >= 2 and (ranked[0].score - ranked[1].score) < margin


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 6) if denominator else 0.0


def _percentile(values: Sequence[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = min(len(ordered) - 1, max(0, math.ceil(percentile * len(ordered)) - 1))
    return round(ordered[rank], 4)


def evaluate_mode_cases(
    cases: Sequence[Mapping[str, Any]],
    skills: Sequence[VariantSkill | Mapping[str, Any]],
    *,
    mode: str,
    min_score: float | None = None,
    allow_body_rerank: bool = False,
    bodies: Mapping[str, str] | None = None,
    body_tokens: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Evaluate one deterministic mode on benchmark-shaped cases."""
    coerced = [coerce_skill(item) for item in skills]
    predictions: list[dict[str, Any]] = []
    latencies: list[float] = []
    for case in cases:
        started = time.perf_counter_ns()
        ranked = rank_variant(
            str(case["prompt"]),
            coerced,
            mode,
            limit=max(len(coerced), 1),
            min_score=min_score,
            allow_body_rerank=allow_body_rerank,
            bodies=bodies,
        )
        latencies.append((time.perf_counter_ns() - started) / 1e6)
        ids = [item.skill_id for item in ranked]
        predicted = ids[0] if ids else None
        kind = str(case.get("kind") or "positive")
        expected = case.get("expected_skill")
        acceptable = [str(item) for item in (case.get("acceptable_top3") or [])]
        if expected and expected not in acceptable:
            acceptable = [str(expected), *acceptable]
        top3 = ids[:3]
        clarified = (
            len(ranked) >= 2 and (ranked[0].score - ranked[1].score) < DEFAULT_AMBIGUITY_MARGIN
        )
        expected_rank = ids.index(str(expected)) + 1 if expected and str(expected) in ids else None
        if kind == "negative":
            top1_ok: bool | None = None
            top3_ok: bool | None = None
            missed: bool | None = None
            false_activation: bool | None = predicted is not None
            correct_abstention: bool | None = predicted is None
        else:
            if kind == "ambiguous":
                top1_ok = predicted is None or predicted in acceptable
                top3_ok = predicted is None or any(item in top3 for item in acceptable)
            else:
                top1_ok = predicted == expected
                top3_ok = any(item in top3 for item in acceptable)
            missed = not top1_ok
            false_activation = None
            correct_abstention = None
        protected = bool(case.get("protected"))
        protected_failure = (
            (predicted is not None if kind == "negative" else not bool(top1_ok))
            if protected
            else False
        )
        predictions.append(
            {
                "id": str(case.get("id")),
                "kind": kind,
                "protected": protected,
                "expected_skill": expected,
                "predicted": predicted,
                "ranked_top3": top3,
                "expected_rank": expected_rank,
                "clarification_recommended": clarified,
                "top1_correct": top1_ok,
                "top3_correct": top3_ok,
                "missed_activation": missed,
                "false_activation": false_activation,
                "correct_abstention": correct_abstention,
                "protected_failure": protected_failure,
            }
        )
    skill_bearing = [row for row in predictions if row["kind"] != "negative"]
    negatives = [row for row in predictions if row["kind"] == "negative"]
    ambiguous = [row for row in predictions if row["kind"] == "ambiguous"]
    protected_rows = [row for row in predictions if row["protected"]]
    top1_count = sum(1 for row in skill_bearing if row["top1_correct"])
    top3_count = sum(1 for row in skill_bearing if row["top3_correct"])
    missed_count = sum(1 for row in skill_bearing if row["missed_activation"])
    false_act = sum(1 for row in negatives if row["false_activation"])
    abstain = sum(1 for row in negatives if row["correct_abstention"])
    predicted_skill_bearing = sum(1 for row in skill_bearing if row["predicted"] is not None)
    correct_predicted = sum(
        1 for row in skill_bearing if row["predicted"] is not None and row["top1_correct"]
    )
    false_load = 0
    false_load_events = 0
    if body_tokens:
        for row in negatives:
            if row["predicted"]:
                false_load += int(body_tokens.get(row["predicted"], 0))
                false_load_events += 1
        for row in skill_bearing:
            if row["predicted"] and not row["top1_correct"]:
                false_load += int(body_tokens.get(row["predicted"], 0))
                false_load_events += 1
    expected_in_ranking = sum(1 for row in skill_bearing if row["expected_rank"] is not None)
    ambiguous_clarified = sum(1 for row in ambiguous if row["clarification_recommended"])
    ambiguous_abstained = sum(1 for row in ambiguous if row["predicted"] is None)
    metrics = {
        "cases": len(predictions),
        "skill_bearing_cases": len(skill_bearing),
        "negative_cases": len(negatives),
        "top1_correct": top1_count,
        "top1_rate": _rate(top1_count, len(skill_bearing)),
        "top3_correct": top3_count,
        "top3_rate": _rate(top3_count, len(skill_bearing)),
        "precision": _rate(correct_predicted, predicted_skill_bearing),
        "recall": _rate(correct_predicted, len(skill_bearing)),
        "multi_label_coverage": _rate(top3_count, len(skill_bearing)),
        "metadata_recall_rate": _rate(expected_in_ranking, len(skill_bearing)),
        "ambiguous_cases": len(ambiguous),
        "ambiguous_clarified": ambiguous_clarified,
        "ambiguous_clarification_rate": _rate(ambiguous_clarified, len(ambiguous)),
        "ambiguous_abstentions": ambiguous_abstained,
        "ambiguous_abstention_rate": _rate(ambiguous_abstained, len(ambiguous)),
        "missed_activations": missed_count,
        "missed_activation_rate": _rate(missed_count, len(skill_bearing)),
        "false_activations": false_act,
        "false_activation_rate": _rate(false_act, len(negatives)),
        "correct_abstentions": abstain,
        "correct_abstention_rate": _rate(abstain, len(negatives)),
        "protected_cases": len(protected_rows),
        "protected_failures": sum(1 for row in protected_rows if row["protected_failure"]),
        "protected_failure_ids": sorted(
            row["id"] for row in protected_rows if row["protected_failure"]
        ),
        "false_load_tokens_approx": false_load,
        "false_load_events": false_load_events,
    }
    return {
        "mode": mode,
        "metrics": metrics,
        "predictions": predictions,
        "latency_ms": {
            "p50": _percentile(latencies, 0.50),
            "p95": _percentile(latencies, 0.95),
            "cases": len(latencies),
        },
    }


def evaluate_benchmark_modes(
    benchmark: Mapping[str, Any],
    skills: Sequence[VariantSkill | Mapping[str, Any]],
    *,
    modes: Sequence[str] = MODES,
    body_tokens: Mapping[str, int] | None = None,
    allow_body_rerank: bool = False,
    bodies: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Compare deterministic modes on a benchmark document."""
    cases = list(benchmark.get("cases") or [])
    comparisons: dict[str, Any] = {}
    for mode in modes:
        if mode not in MODES:
            raise ValueError(f"unknown routing mode {mode!r}")
        splits = {
            "all": cases,
            "dev": [case for case in cases if case.get("split") == "dev"],
            "holdout": [case for case in cases if case.get("split") == "holdout"],
        }
        result: dict[str, Any] = {}
        for split, split_cases in splits.items():
            evaluated = evaluate_mode_cases(
                split_cases,
                skills,
                mode=mode,
                allow_body_rerank=allow_body_rerank,
                bodies=bodies,
                body_tokens=body_tokens,
            )
            result[split] = {
                "metrics": evaluated["metrics"],
                "latency_ms": evaluated["latency_ms"],
            }
            if split == "all":
                result["predictions"] = evaluated["predictions"]
        comparisons[mode] = result
    return {
        "schema_version": 1,
        "modes": comparisons,
        "diagnostics": {
            "llm_router": False,
            "body_aware_rerank_default": False,
            "false_load_token_method": "bytes/4 (APPROXIMATE)",
            "regression_gate": "Unchanged AF-003 regression gate applies to the default planner router; mode comparison is diagnostic only.",
            "qualification": "NOT_QUALIFIED_DIAGNOSTIC_ONLY",
        },
    }
