"""Lexical relevance of a prompt to each skill (BM25 over name, description, examples, body).

Rare words count more than common ones, word endings are folded, and example
requests and body terms count a little, so a prompt can match a skill without
quoting its description.
Scores are normalised by the largest possible term weight, so the abstention
threshold means the same thing for three skills as for three hundred.

The other constants were tuned on the dev rows of `evals/routing/`. The example
weight was chosen after reading every row there, so no split is blind to it.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # the website build uses this module without third-party packages
    from .models import SkillManifest

NAME_WEIGHT = 2.0
DESCRIPTION_WEIGHT = 4.0
EXAMPLE_WEIGHT = 1.0
BODY_WEIGHT = 0.25
SATURATION = 1.2
LENGTH_NORMALISATION = 0.75

_STOPWORDS = frozenset(
    """
    a about after again against all also always am an and any are as at be because been before
    being between both but by can come comes could did do does doing dont done each even ever
    every few for from gave get gets give go goes going got had has have having he here how i if
    im in into is it its ive just keep know let lets like look made make makes many may me might
    more most much must my need needs never no not now of on one only or other our out over own
    please put said same say says see she should so some still such take tell than that the their
    them then there these they thing things think this those three through to too took two under
    until up us use very want wants was way we well went were what whats when where which while
    who whom whose why will with would yes you your
    """.split()  # noqa: SIM905 - a word list this long is easier to review as prose
)
_SUFFIXES = (
    *("ization", "ations", "ation", "ments", "ment", "ings", "ing", "ied", "ies"),
    *("ers", "er", "ed", "es", "s", "ly", "e"),
)


def _stem(word: str) -> str:
    """Fold common English endings. Crude on purpose: it only has to be consistent."""
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)] + ("y" if suffix in ("ied", "ies") else "")
            break
    if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "aeiouls":
        word = word[:-1]
    return word


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower().replace("'", "").replace("\u2019", ""))


def stems(text: str) -> list[str]:
    """Every word in order with its ending folded, common words included."""
    return [_stem(word) for word in _words(text)]


def terms(text: str) -> list[str]:
    words = _words(text)
    return [_stem(word) for word in words if len(word) > 1 and word not in _STOPWORDS]


def body_terms(body: str) -> dict[str, int]:
    """Term counts stored in the index, so ranking never reads skill files."""
    return dict(sorted(Counter(terms(body)).items()))


@lru_cache(maxsize=1)
def examples() -> dict[str, tuple[str, ...]]:
    """Example requests per skill id, in everyday words.

    Prompts used to measure routing must never be added here: a prompt that the
    router has seen says nothing about how it handles new ones.
    """
    found: dict[str, list[str]] = {}
    path = Path(__file__).with_name("routing_examples.jsonl")
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        found.setdefault(row["skill"], []).append(row["prompt"])
    return {skill: tuple(prompts) for skill, prompts in found.items()}


class LexicalModel:
    def __init__(self, skills: Iterable[SkillManifest]):
        self._documents: dict[str, dict[str, float]] = {}
        for skill in skills:
            weights: dict[str, float] = {}
            fields: tuple[tuple[Mapping[str, int], float], ...] = (
                (Counter(terms(skill.id.replace("-", " "))), NAME_WEIGHT),
                (Counter(terms(skill.description or "")), DESCRIPTION_WEIGHT),
                (Counter(terms(" ".join(examples().get(skill.id, ())))), EXAMPLE_WEIGHT),
                (skill.body_terms, BODY_WEIGHT),
            )
            for counts, weight in fields:
                for term, count in counts.items():
                    weights[term] = weights.get(term, 0.0) + count * weight
            self._documents[skill.id] = weights
        total = max(1, len(self._documents))
        frequency = Counter(term for doc in self._documents.values() for term in doc)

        def rarity(documents: int) -> float:
            return math.log(1 + (total - documents + 0.5) / (documents + 0.5))

        self._rarity = {term: rarity(n) / rarity(1) for term, n in frequency.items()}
        self._lengths = {sid: sum(doc.values()) for sid, doc in self._documents.items()}
        self._mean_length = (sum(self._lengths.values()) / total) or 1.0

    def impact(self, sid: str, term: str) -> float:
        """What one stemmed prompt word adds to the score of one skill."""
        doc = self._documents[sid]
        if term not in doc:
            return 0.0
        relative = self._lengths[sid] / self._mean_length
        damping = SATURATION * (1 - LENGTH_NORMALISATION + LENGTH_NORMALISATION * relative)
        return self._rarity[term] * doc[term] * (SATURATION + 1) / (doc[term] + damping)

    def vocabulary(self) -> list[str]:
        return sorted(self._rarity)

    def scores(self, prompt: str) -> dict[str, float]:
        wanted = sorted(set(terms(prompt)) & self._rarity.keys())
        result: dict[str, float] = {}
        for sid in self._documents:
            score = sum(self.impact(sid, term) for term in wanted)
            if score > 0:
                result[sid] = score
        return result

    def shared_words(self, prompt: str, skill_id: str) -> list[str]:
        """Words of the prompt that this skill uses too, rarest first."""
        found: dict[str, float] = {}
        for word in re.findall(r"[a-z0-9]+", prompt.lower()):
            for term in terms(word):
                if term in self._documents.get(skill_id, {}):
                    found.setdefault(word, self._rarity[term])
        return sorted(found, key=lambda word: (-found[word], word))

    def coverage(self, prompt: str, *skill_ids: str) -> float:
        """Share of the prompt's meaning found in these skills, from 0 to 1.

        A word that no skill uses counts as fully rare, so a prompt about
        something else scores low even when a few common words match.
        """
        wanted = set(terms(prompt))
        total = sum(self._rarity.get(term, 1.0) for term in wanted)
        known = wanted & {term for sid in skill_ids for term in self._documents[sid]}
        found = sum(self._rarity[term] for term in known)
        return found / total if total else 0.0


_CACHE: dict[int, LexicalModel] = {}


def model_for(skills: list[SkillManifest]) -> LexicalModel:
    """Reuse the model while the skill content is unchanged."""
    key = hash(tuple((s.id, s.sha256, s.description, len(s.body_terms)) for s in skills))
    model = _CACHE.get(key)
    if model is None:
        model = LexicalModel(skills)
        _CACHE.clear()
        _CACHE[key] = model
    return model
