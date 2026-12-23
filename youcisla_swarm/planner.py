"""Planner: rank skills by prompt relevance + cost penalty + graph relationships."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from .catalog import derive_triggers
from .config import PlannerConfig
from .lexical import examples, model_for
from .models import (
    CallRecord,
    PlanRequest,
    PlanResponse,
    PlanResult,
    SkillIndex,
    SkillManifest,
    TokenEstimate,
)
from .skill_facts import left_out

# Lexical scores are scaled to sit beside the configured pattern, name and
# semantic weights. A prompt gets no skill unless one of them explains enough of
# it: a wrong skill costs tokens and misdirects the answer. The floors trade
# a few missed skills for fewer wrong ones; see "Offline routing evaluation" in
# docs/testing.md.
_LEXICAL_WEIGHT = 0.1
_ABSTAIN_BELOW = 0.12
_MIN_COVERAGE = 0.25
#: Words plus similarity a skill needs when the semantic model is on.
_SEMANTIC_SUPPORT = 0.45


#: How much a file name counts next to the same words in the prompt.
_FILE_SHARE = 0.5
#: Words that a kind of file stands for. First match wins.
_FILE_WORDS = (
    (r"(^|/)(test_|tests?/|e2e/|cypress/|playwright)|[._](test|spec)\.", "end-to-end test browser"),
    (r"\.sql$|(^|/)migrations?/", "sql migration database schema"),
    (r"openapi|swagger|\.proto$|\.graphql$|(^|/)(routes|api)/", "api endpoint design"),
    (r"\.schema\.json$", "structured output json schema"),
    (r"cron|\.timer$", "cron job schedule"),
    (r"\.(css|scss|less|tsx|jsx|vue|svelte)$", "design interface colors typography"),
    (r"(^|/)(SKILL|AGENTS|CLAUDE)\.md$", "agent instructions prompt"),
)


def file_words(files: Sequence[str]) -> str:
    """What the names of the files say about the task. The files are not opened."""
    found = []
    for name in files:
        path = name.replace("\\", "/")
        found += [words for pattern, words in _FILE_WORDS if re.search(pattern, path)][:1]
    return " ".join(dict.fromkeys(found))


def _cost_penalty(total_cost: int, divisor: float) -> float:
    return 1.0 / (1.0 + total_cost / divisor)


def _match_patterns(prompt: str, patterns: Iterable[str]) -> list[str]:
    matched: list[str] = []
    p_lower = prompt.lower()
    for pat in patterns or []:
        if not pat:
            continue
        try:
            if re.search(pat, prompt, re.IGNORECASE | re.DOTALL):
                matched.append(pat)
            continue
        except re.error:
            pass
        raw = pat.replace(r"\b", "").replace("\\\\", "")
        if raw and raw.lower() in p_lower:
            matched.append(pat)
    return matched


def _useful_patterns(skill: SkillManifest) -> list[str]:
    """The skill's patterns, minus single words cut from its description.

    One word such as "cron" or "auth" outweighed everything else in the prompt.
    The word model already counts it. Patterns an author wrote are kept.
    """
    derived = set(derive_triggers(skill.description))
    return [p for p in skill.trigger_patterns if p not in derived or r"\ " in p or r"\s" in p]


def _name_in_prompt(prompt: str, skill: SkillManifest) -> bool:
    p_lower = prompt.lower()
    name_lower = (skill.name or "").lower()
    if name_lower and name_lower in p_lower:
        return True
    desc_lower = (skill.description or "").lower()
    return bool(desc_lower and desc_lower[:60] in p_lower)


_GRAPH_CACHE: dict[str, tuple[float, dict[str, list[str]]]] = {}
_SEM_CACHE: dict = {"key": None, "model": None, "ids": [], "vectors": []}


def _graph_adjacency(graph_path: Path) -> dict[str, list[str]]:
    """Parse the graph once per mtime and return an undirected adjacency map."""
    try:
        mtime = graph_path.stat().st_mtime
    except OSError:
        return {}
    cached = _GRAPH_CACHE.get(str(graph_path))
    if cached and cached[0] == mtime:
        return cached[1]

    try:
        data = json.loads(graph_path.read_text())
        edges = data.get("links", data.get("edges", []))
        adj: dict[str, list[str]] = {}
        for e in edges:
            src = e.get("source", "")
            tgt = e.get("target", "")
            if not src or not tgt:
                continue
            adj.setdefault(src, []).append(tgt)
            adj.setdefault(tgt, []).append(src)
    except Exception:
        return {}
    _GRAPH_CACHE[str(graph_path)] = (mtime, adj)
    return adj


def _graph_related(skill_id: str, graph_path: Path | None, depth: int = 1) -> list[str]:
    """Return skill IDs connected in the knowledge graph (max 3 per depth)."""
    if not graph_path or not graph_path.exists():
        return []
    adj = _graph_adjacency(graph_path)
    related: list[str] = []
    frontier = [skill_id]
    seen = {skill_id}
    for _ in range(max(1, depth)):
        nxt: list[str] = []
        for node in frontier:
            for neigh in adj.get(node, []):
                if neigh not in seen:
                    seen.add(neigh)
                    nxt.append(neigh)
        related.extend(nxt[:3])
        frontier = nxt
    return related


def _semantic_scores(prompt: str, skills: list[SkillManifest], model_name: str) -> dict[str, float]:
    """Similarity of the prompt to each skill's closest example. Empty if unavailable.

    A skill without examples is compared by its description.
    """
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore
    except Exception:
        return {}

    texts = [(s.id, text) for s in skills for text in examples().get(s.id, (s.description,))]
    signature = hashlib.sha1(
        (model_name + "|" + "|".join(f"{sid}:{text}" for sid, text in texts)).encode()
    ).hexdigest()
    if _SEM_CACHE["key"] != signature:
        try:
            model = _SEM_CACHE["model"]
            if model is None or _SEM_CACHE.get("model_name") != model_name:
                model = SentenceTransformer(model_name)
            vectors = model.encode([text for _, text in texts], normalize_embeddings=True)
            _SEM_CACHE.update(
                {
                    "key": signature,
                    "model": model,
                    "model_name": model_name,
                    "ids": [sid for sid, _ in texts],
                    "vectors": [list(map(float, v)) for v in vectors],
                }
            )
        except Exception:
            return {}

    try:
        q = _SEM_CACHE["model"].encode([prompt], normalize_embeddings=True)[0]
        q = list(map(float, q))
    except Exception:
        return {}

    out: dict[str, float] = {}
    for sid, vec in zip(_SEM_CACHE["ids"], _SEM_CACHE["vectors"], strict=False):
        similarity = sum(a * b for a, b in zip(q, vec, strict=False))  # vectors are normalized
        out[sid] = max(similarity, out.get(sid, -1.0))
    return out


def _llm_rerank(
    prompt: str,
    results: list[tuple[float, PlanResult]],
    model: str,
    top_k: int,
    calls: list[CallRecord] | None = None,
) -> list[tuple[float, PlanResult]]:
    """Optional LLM ordering of the top candidates. Returns input on any failure.

    The call is paid even when its answer is unusable, so it is recorded in
    `calls` before the answer is parsed.
    """
    try:
        from .providers import load_litellm, provider_model

        litellm = load_litellm()

        candidates = [
            {"id": r.skill_id, "description": (r.description or "")[:160]}
            for _, r in results[:top_k]
        ]
        messages = [
            {
                "role": "system",
                "content": 'Reorder the candidate skills for the prompt. Return only JSON: {"order": ["id", ...]}.',
            },
            {
                "role": "user",
                "content": json.dumps({"prompt": prompt, "candidates": candidates}),
            },
        ]
        resp = litellm.completion(
            model=provider_model(model),
            messages=messages,
            timeout=30,
            response_format={"type": "json_object"},
        )
        if calls is not None:
            calls.append(_rerank_record(model, resp))
        data = json.loads(resp.choices[0].message.content or "{}")
        order = data.get("order") or []
        rank = {sid: i for i, sid in enumerate(order)}
        head = sorted(results[:top_k], key=lambda pair: rank.get(pair[1].skill_id, 999))
        return head + results[top_k:]
    except Exception:
        return results


def _rerank_record(model: str, resp: Any) -> CallRecord:
    from .providers import response_cost

    usage = getattr(resp, "usage", None)
    cost, priced = response_cost(resp, model)
    return CallRecord(
        role="rerank",
        requested_model=model,
        model=str(getattr(resp, "model", "") or model),
        prompt_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
        completion_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
        cost_usd=cost,
        cost_status="reported" if usage and priced else "estimated" if cost > 0 else "unknown",
    )


MAX_RESULTS_LIMIT = 1000


def _bounded_limit(value: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= MAX_RESULTS_LIMIT:
        raise ValueError(
            f"max_results must be an integer in [1, {MAX_RESULTS_LIMIT}], got {value!r}"
        )
    return value


def rank_skills(
    prompt: str,
    idx: SkillIndex,
    cfg: PlannerConfig,
    graph_path: Path | None = None,
    weights: dict[str, float] | None = None,
    rerank_model: str | None = None,
    limit: int | None = None,
    calls: list[CallRecord] | None = None,
    files: Sequence[str] = (),
    why: dict[str, list[str]] | None = None,
) -> list[PlanResult]:
    """Return skills ranked by score (desc). Graph-aware: boosts skills related to the top match.

    `limit` is the request-specific top-N; it is applied exactly once, after
    ranking. None falls back to the configured default. `files` are names of
    files the task is about: they reorder skills that the prompt already
    supports and never add one. `why` is filled with the reasons for each score.
    """
    wording = prompt
    if cfg.other_languages:
        from .languages import as_english

        wording = as_english(prompt)
    results: list[tuple[float, PlanResult]] = []

    semantic: dict[str, float] = {}
    if cfg.semantic_enabled:
        semantic = _semantic_scores(
            prompt, [s for s in idx.skills if not s.is_fallback], cfg.semantic_model
        )

    model = model_for([s for s in idx.skills if not s.is_fallback])
    lexical = model.scores(wording)
    from_files = model.scores(file_words(files)) if files else {}
    supported = False
    ruled_out = left_out(prompt, idx.skills)

    for skill in idx.skills:
        if skill.is_fallback or skill.id in ruled_out:
            continue

        matched = _match_patterns(prompt, _useful_patterns(skill))
        score = len(matched) * cfg.pattern_match_weight

        if _name_in_prompt(prompt, skill):
            score += cfg.name_in_prompt_boost
        named = score > 0

        words = lexical.get(skill.id, 0.0) * _LEXICAL_WEIGHT
        similarity = max(0.0, semantic.get(skill.id, 0.0))
        score += words + similarity * cfg.semantic_weight

        if score <= 0:
            continue
        hint = from_files.get(skill.id, 0.0) * _LEXICAL_WEIGHT * _FILE_SHARE
        score += hint
        supported = supported or named
        if semantic:
            supported = supported or words + similarity >= _SEMANTIC_SUPPORT
        elif not supported and words >= _ABSTAIN_BELOW:
            supported = model.coverage(wording, skill.id) >= _MIN_COVERAGE

        total_cost = skill.total_cost()
        score *= _cost_penalty(total_cost, cfg.cost_penalty_divisor)
        if weights:
            score *= max(0.1, float(weights.get(skill.id, 1.0)))
        if why is not None:
            shared = model.shared_words(wording, skill.id)
            learned = float((weights or {}).get(skill.id, 1.0))
            why[skill.id] = [
                reason
                for present, reason in (
                    (matched, f"matches {len(matched)} of its trigger phrases"),
                    (_name_in_prompt(prompt, skill), "is named in the prompt"),
                    (shared, f"shares the words {', '.join(shared[:6])}"),
                    (similarity >= 0.3, f"is close in meaning ({similarity:.2f})"),
                    (hint, "fits the given files"),
                    (learned > 1.05, "did well in earlier runs"),
                    (learned < 0.95, "did badly in earlier runs"),
                )
                if present
            ]

        cost = TokenEstimate(
            input=int(skill.estimated_token_cost.get("input", 0)),
            output=int(skill.estimated_token_cost.get("output", 0)),
        )
        results.append(
            (
                score,
                PlanResult(
                    skill_id=skill.id,
                    name=skill.name,
                    description=skill.description,
                    score=round(score, 4),
                    matched_patterns=matched,
                    estimated_cost=cost,
                    location=skill.location,
                ),
            )
        )

    if not supported:
        return []

    results.sort(key=lambda x: x[0], reverse=True)

    # Graph-aware boost: top match boosts its 2-hop neighborhood.
    if graph_path and results:
        top_id = results[0][1].skill_id
        related = _graph_related(top_id, graph_path, depth=2)
        if related:
            boost = {sid: (1.15 if i < 3 else 1.08) for i, sid in enumerate(related)}
            for i, (s, r) in enumerate(results):
                factor = boost.get(r.skill_id)
                if factor:
                    results[i] = (s * factor, r)
                    if why is not None:
                        why[r.skill_id].append(f"is linked to {top_id}")

    results.sort(key=lambda x: x[0], reverse=True)
    if cfg.rerank_enabled and rerank_model and len(results) > 1:
        results = _llm_rerank(prompt, results, rerank_model, cfg.rerank_top_k, calls)
    max_results = cfg.max_results if limit is None else limit
    return [r for _, r in results[:max_results]]


def _safe_graph_path(raw: str | None) -> Path | None:
    """Only allow graph JSON inside the repo root or current working directory."""
    if not raw:
        return None
    try:
        path = Path(raw).expanduser().resolve()
    except OSError:
        return None
    if path.suffix.lower() != ".json" or not path.is_file():
        return None
    roots = [Path.cwd().resolve(), Path(__file__).resolve().parent.parent]
    if not any(path.is_relative_to(root) for root in roots):
        return None
    return path


def plan(
    request: PlanRequest,
    idx: SkillIndex,
    cfg: PlannerConfig,
    weights: dict[str, float] | None = None,
    rerank_model: str | None = None,
) -> PlanResponse:
    graph_path = _safe_graph_path(request.graph_path)
    limit = _bounded_limit(request.max_results)
    ranked = rank_skills(
        request.prompt,
        idx,
        cfg,
        graph_path=graph_path,
        weights=weights,
        rerank_model=rerank_model,
        limit=limit,
        files=request.files or (),
    )
    return PlanResponse(
        prompt=request.prompt,
        results=ranked,
        total_available=len(idx.skills),
    )
