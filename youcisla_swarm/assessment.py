"""A cheap first look at a task: what kind, how big, how unclear, how risky.

Word rules only, no model call. English, plus common French, Spanish and German
words when `other_languages` is on. The result is advice shown by
`plan --explain`; `run` follows it only with `[adaptive] enabled = true`. The
levels are labels, not probabilities.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

_INTENTS = {
    "review": r"review|audit|inspect|critique|check|verify",
    "research": r"compare|summari[sz]e|research|investigate|evaluate|explore",
    "ops": r"deploy|delete|drop|remove|restart|release|publish|roll ?back|provision|rotate|revoke",
    "implementation": (
        r"fix|add|implement|build|refactor|update|improve|write|create|migrate|change|rewrite"
        r"|rename|move|port|optimi[sz]e"
    ),
}
_FIRST_VERB = re.compile(
    "|".join(rf"(?P<{name}>\b(?:{verbs})\b)" for name, verbs in _INTENTS.items()), re.IGNORECASE
)
_QUESTION = re.compile(
    r"^\s*(?:what|why|how|when|where|which|who|is|are|does|do|can|list|show|explain)\b", re.I
)
_SETTINGS = re.compile(
    r"\b(?:config\w*|settings?|permissions?|dns|firewall|infrastructure)\b", re.I
)
_SEVERAL = re.compile(r"\b(?:across|multiple|several|every|all)\b", re.IGNORECASE)
_LINKED = re.compile(r",|;|\band\b|\bwith\b|\bthen\b", re.IGNORECASE)
_INVOLVED = re.compile(
    r"\b(?:deploy|migrat\w+|review|compare|refactor|design|implement|architect\w*)\b", re.I
)
_VAGUE = re.compile(
    r"\b(?:it|this|that|thing|things|stuff|something|somehow|maybe|whatever|etc)\b", re.IGNORECASE
)
_HIGH_RISK = re.compile(
    r"\b(?:production|prod|delete|drop|truncate|wipe|auth\w*|password|credentials?|secrets?"
    r"|payments?|billing|migrat\w+|schema|force[- ]push|rm -rf|irreversible)\b",
    re.IGNORECASE,
)
_SOME_RISK = re.compile(
    r"\b(?:security|api|permissions?|config\w*|deploy|release|publish|database|network|user data)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Assessment:
    intent: str  # question | implementation | review | research | ops
    complexity: str  # simple | moderate | complex
    uncertainty: str  # low | medium | high
    risk: str  # low | medium | high
    strategy: str  # clarify | direct | skill | plan_execute
    review: bool  # worth a second, separate check
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "reasons": list(self.reasons)}


STRATEGIES = {
    "clarify": "Ask what is meant before starting.",
    "direct": "Small task. Do it directly; a matching skill is optional.",
    "skill": "Use the best matching skill.",
    "plan_execute": "Write a short plan first, then do it step by step.",
}


def _intent(prompt: str) -> str:
    verb = _FIRST_VERB.search(prompt)
    if _QUESTION.match(prompt) or verb is None:
        return "question"
    name = str(verb.lastgroup)
    return "ops" if name == "implementation" and _SETTINGS.search(prompt) else name


def understood(prompt: str, *, other_languages: bool = False) -> bool:
    """Whether the prompt is a question or has a known verb. Without either, the
    size is a guess, and nothing should be skipped because of it."""
    if other_languages:
        from .languages import as_english

        prompt = as_english(prompt)
    return bool(_QUESTION.match(prompt) or _FIRST_VERB.search(prompt))


def clarifying_questions(prompt: str, found: Assessment) -> tuple[str, ...]:
    """What to ask before starting, from the words that are missing. At most three."""
    asked = []
    if vague := _VAGUE.search(prompt):
        asked.append(f"What does {vague.group(0).lower()!r} refer to: which file, page or feature?")
    else:
        asked.append("Which file, page or feature is this about?")
    if found.risk == "high":
        asked.append("Which environment is affected, and is there a backup or a way back?")
    asked.append("How will you know that it worked?")
    return tuple(asked)


def assess(prompt: str, *, other_languages: bool = False) -> Assessment:
    if other_languages:
        from .languages import as_english

        # Length still counts the original words.
        return _assess(as_english(prompt), length=len(re.findall(r"[\w'-]+", prompt)))
    return _assess(prompt)


def _assess(prompt: str, length: int | None = None) -> Assessment:
    words = re.findall(r"[\w'-]+", prompt)
    intent = _intent(prompt)
    reasons = []

    size = 0
    for found, points, reason in (
        ((length or len(words)) > 8, 1, "more than eight words"),
        (_LINKED.search(prompt), 1, "several linked parts"),
        (
            _INVOLVED.search(prompt) or (intent == "ops" and _SETTINGS.search(prompt)),
            1,
            "an involved kind of work",
        ),
        (_SEVERAL.search(prompt), 2, "touches several places"),
    ):
        if found and intent != "question":
            size += points
            reasons.append(reason)
    complexity = "simple" if size == 0 else "moderate" if size < 3 else "complex"

    concrete = [w for w in words if len(w) > 3 and not _VAGUE.fullmatch(w)]
    if intent != "question" and (
        len(concrete) < 1
        or len(_VAGUE.findall(prompt)) >= 2
        or (_VAGUE.search(prompt) and len(words) <= 3)
    ):
        uncertainty = "high"
        reasons.append("unclear what it refers to")
    elif complexity == "complex" or (
        complexity == "moderate" and intent in ("review", "ops", "research")
    ):
        uncertainty = "medium"
    else:
        uncertainty = "low"

    if intent != "question" and (high := _HIGH_RISK.search(prompt)):
        risk = "high"
        reasons.append(f"mentions {high.group(0).lower()!r}")
    elif uncertainty == "high" or (intent != "question" and _SOME_RISK.search(prompt)):
        risk = "medium"
    else:
        risk = "low"

    if uncertainty == "high":
        strategy = "clarify"
    elif risk == "high" or complexity == "complex":
        strategy = "plan_execute"
    else:
        strategy = "direct" if complexity == "simple" else "skill"
    return Assessment(
        intent, complexity, uncertainty, risk, strategy, risk == "high", tuple(reasons)
    )
