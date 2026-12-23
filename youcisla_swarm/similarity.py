"""Which skills say nearly the same thing, and what to do about it.

The comparison counts words. It cannot tell whether two procedures lead to the
same result, so the advice is a reason to read both skills, not a verdict.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping
from typing import Any

from .lexical import terms
from .models import SkillManifest

#: Shared weight, from 0 to 1, from which a pair is reported.
CLOSE_DESCRIPTION = 0.3
CLOSE_BODY = 0.3
#: Words of a body, common ones left out, from which a split is worth a look.
LONG_BODY_WORDS = 600


def _vectors(counts: dict[str, Mapping[str, int]]) -> dict[str, dict[str, float]]:
    total = len(counts)
    frequency = Counter(term for found in counts.values() for term in found)
    vectors = {}
    for sid, found in counts.items():
        weights = {
            term: (1 + math.log(count)) * math.log((1 + total) / frequency[term])
            for term, count in found.items()
        }
        length = math.sqrt(sum(value * value for value in weights.values())) or 1.0
        vectors[sid] = {term: value / length for term, value in weights.items()}
    return vectors


def _shared(left: dict[str, float], right: dict[str, float]) -> dict[str, float]:
    return {term: left[term] * right[term] for term in left.keys() & right.keys()}


def _advice(description: float, body: float) -> str:
    if description >= CLOSE_DESCRIPTION and body >= CLOSE_BODY:
        return "merge them, or give each a job that the other does not have"
    if description >= CLOSE_DESCRIPTION:
        return "keep both, and make the descriptions say when to use which"
    return "keep both, and move the shared part into one of them"


def similar(
    skills: list[SkillManifest],
    *,
    description_floor: float = CLOSE_DESCRIPTION,
    body_floor: float = CLOSE_BODY,
) -> list[dict[str, Any]]:
    """Close pairs, closest first."""
    real = sorted((s for s in skills if not s.is_fallback), key=lambda s: s.id)
    descriptions = _vectors(
        {s.id: Counter(terms(f"{s.id.replace('-', ' ')} {s.description}")) for s in real}
    )
    bodies = _vectors({s.id: s.body_terms for s in real})
    pairs = []
    for position, first in enumerate(real):
        for second in real[position + 1 :]:
            if second.id in first.conflicts or first.id in second.conflicts:
                continue  # the author already keeps them apart
            words = _shared(descriptions[first.id], descriptions[second.id])
            body_words = _shared(bodies[first.id], bodies[second.id])
            description, body = sum(words.values()), sum(body_words.values())
            if description < description_floor and body < body_floor:
                continue
            strongest = words if description >= description_floor else body_words
            pairs.append(
                {
                    "skills": [first.id, second.id],
                    "description": round(description, 3),
                    "body": round(body, 3),
                    "shared": sorted(strongest, key=lambda t: (-strongest[t], t))[:5],
                    "advice": _advice(description, body),
                }
            )
    return sorted(pairs, key=lambda p: (-(p["description"] + p["body"]), p["skills"]))


def oversized(skills: list[SkillManifest]) -> list[dict[str, Any]]:
    """Skills whose body is long enough to ask whether it does two jobs."""
    found = []
    for skill in skills:
        words = sum(skill.body_terms.values())
        if words >= LONG_BODY_WORDS:
            found.append(
                {
                    "skill": skill.id,
                    "words": words,
                    "advice": "split it if it has two triggers, else move detail to references/",
                }
            )
    return sorted(found, key=lambda row: (-row["words"], row["skill"]))
