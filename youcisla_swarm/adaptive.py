"""Turn the first look at a task into settings for its run.

`assessment.assess` only gives advice. With `[adaptive] enabled = true`, `run`
follows it: a small task skips the skill text and uses the fast model, a hard or
risky one plans first, uses the deep model and is checked. A checked answer that
fails is written again once. Nothing here has been shown to save money or to
improve answers, so it is off by default.

The decision is stored with the run, never with the prompt. Ratings move a kind
of task to a stronger model when the smaller one keeps failing, never the other
way.
"""

from __future__ import annotations

import json
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .assessment import Assessment, assess, clarifying_questions, understood

if TYPE_CHECKING:  # pragma: no cover - typing only
    from collections.abc import Callable

    from .config import Config
    from .invocation import InvocationPolicy
    from .models import LoopRequest, LoopResponse

PLAN_FIRST = "Write a short numbered plan first. Then carry it out step by step."
#: Runs looked at when ratings are counted, newest first.
RECENT_RUNS = 1000
#: A longer prompt is not a small task, whatever its words are.
SMALL_TASK_WORDS = 25
#: A skill may fill at most this share of the context window of a small model.
SKILL_WINDOW_SHARE = 0.25


@dataclass(frozen=True)
class Decision:
    strategy: str  # clarify | direct | skill | plan_execute
    complexity: str
    risk: str
    model: str
    effort: str = ""  # "" leaves the provider's default
    use_skill: bool = True
    plan_first: bool = False
    check: bool = False
    questions: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    #: Set when the run would cost more than allowed, or its price is unknown.
    over_budget: str = ""
    expected_cost_usd: float | None = None
    #: 1 for the second answer after a failed check.
    repeat: int = 0
    feedback: str = ""

    def to_dict(self) -> dict[str, Any]:
        """What is stored and shown. Feedback quotes the answer, so it is left out."""
        found = asdict(self)
        found.pop("feedback")
        return {**found, "questions": list(self.questions), "reasons": list(self.reasons)}

    def apply(self, policy: InvocationPolicy) -> InvocationPolicy:
        """The chosen model first. The configured ones stay behind it as fallbacks."""
        chain = tuple(dict.fromkeys((self.model, *policy.model_chain)))
        return replace(policy, model_chain=chain, effort=self.effort)

    def prompt(self, prompt: str) -> str:
        parts = [PLAN_FIRST] if self.plan_first else []
        parts.append(prompt)
        if self.feedback:
            parts.append(f"An earlier answer did not pass a check:\n{self.feedback}\nAvoid this.")
        return "\n\n".join(parts)


# ----- results of earlier runs -----


def _rating(verdict: str | None, feedback: int | None) -> bool | None:
    """Whether an answer was good. A person's rating beats the judge."""
    if feedback:
        return feedback > 0
    return None if not verdict else verdict == "pass"


def results(db_path: Path | None) -> list[dict[str, Any]]:
    """Rated adaptive runs per complexity and model."""
    if db_path is None or not Path(db_path).exists():
        return []
    from .logging_db import init_db
    from .logging_db.connections import connect

    init_db(Path(db_path))
    with closing(connect(Path(db_path))) as conn:
        rows = conn.execute(
            """SELECT run_config_json, model, judge_verdict, feedback, cost_usd, cost_status
               FROM executions WHERE run_config_json LIKE '%"adaptive"%'
               ORDER BY id DESC LIMIT ?""",
            (RECENT_RUNS,),
        ).fetchall()
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for raw, model, verdict, feedback, cost, cost_status in rows:
        try:
            decision = json.loads(raw).get("adaptive") or {}
        except ValueError:
            continue
        key = (str(decision.get("complexity") or "unknown"), str(model or "unknown"))
        group = groups.setdefault(
            key, {"runs": 0, "rated": 0, "good": 0, "cost_usd": 0.0, "unknown_cost": 0}
        )
        group["runs"] += 1
        group["cost_usd"] = round(group["cost_usd"] + float(cost or 0.0), 6)
        group["unknown_cost"] += cost_status == "unknown"
        rating = _rating(verdict, feedback)
        group["rated"] += rating is not None
        group["good"] += bool(rating)
    return [
        {"complexity": complexity, "model": model, **group}
        for (complexity, model), group in sorted(groups.items())
    ]


def _keeps_failing(
    rated: list[dict[str, Any]], complexity: str, model: str, cfg: Config
) -> str | None:
    for row in rated:
        if (row["complexity"], row["model"]) != (complexity, model):
            continue
        if row["rated"] < cfg.adaptive.min_ratings:
            return None
        share = row["good"] / row["rated"]
        if share < cfg.adaptive.min_good_share:
            return f"{model} passed only {row['good']} of {row['rated']} rated {complexity} tasks"
    return None


# ----- the decision -----


def _expected_cost(model: str, tokens: tuple[int, int]) -> float | None:
    from .providers import token_cost

    try:
        return token_cost(model, *tokens)
    except ValueError:
        return None


def context_window(model: str) -> int:
    """Input limit of a model, or 0 when it is not known."""
    from .model_catalog import get_model_spec
    from .providers import load_litellm

    known = int(get_model_spec(model).get("context_window") or 0)
    if known:
        return known
    entry = load_litellm().model_cost.get(model) or {}
    limit = entry.get("max_input_tokens") or 0
    return int(limit) if isinstance(limit, (int, float)) else 0


def decide(
    prompt: str,
    cfg: Config,
    *,
    model: str | None = None,
    db_path: Path | None = None,
    tokens: tuple[int, int] | None = None,
) -> Decision:
    """Choose settings for one task. Calls no model.

    A model that the caller names is never replaced. `tokens` is the expected
    input and output, for the cost limit.
    """
    from .model_catalog import resolve_model

    settings = cfg.adaptive
    found: Assessment = assess(prompt, other_languages=cfg.planner.other_languages)
    reasons = list(found.reasons)
    simple = (
        found.strategy == "direct"
        and found.risk == "low"
        and len(prompt.split()) <= SMALL_TASK_WORDS
        and understood(prompt, other_languages=cfg.planner.other_languages)
    )
    hard = found.strategy == "plan_execute"

    default = resolve_model(cfg.core.default_llm)
    fast = resolve_model(settings.fast_model or default)
    deep = resolve_model(settings.deep_model or default)
    if model:
        chosen = resolve_model(model)
        reasons.append("the model was given")
    else:
        chosen = fast if simple else deep if hard else default
        # Ratings only ever move a task to the next stronger model.
        ladder = list(dict.fromkeys([fast, default, deep]))
        rated = results(db_path)
        while chosen != ladder[-1] and (
            why := _keeps_failing(rated, found.complexity, chosen, cfg)
        ):
            reasons.append(why)
            chosen = ladder[ladder.index(chosen) + 1]

    over, cost = "", None
    if settings.max_cost_usd:
        expected = tokens or (len(prompt) // 4 + 2000, 1500)
        options = [chosen] if model else list(dict.fromkeys([chosen, default, fast]))
        for option in options:
            cost = _expected_cost(option, expected)
            if cost is not None and cost <= settings.max_cost_usd:
                if option != chosen:
                    reasons.append(f"{chosen} would cost more than max_cost_usd")
                chosen = option
                break
        else:
            cost = _expected_cost(chosen, expected)
            over = (
                f"no price is known for {chosen}, so max_cost_usd cannot be kept"
                if cost is None
                else f"about ${cost:.4f}, more than max_cost_usd={settings.max_cost_usd}"
            )
    return Decision(
        strategy=found.strategy,
        complexity=found.complexity,
        risk=found.risk,
        model=chosen,
        effort=settings.simple_effort if simple else settings.complex_effort if hard else "",
        use_skill=not simple,
        plan_first=hard,
        check=found.review and settings.check_risky,
        questions=clarifying_questions(prompt, found) if found.strategy == "clarify" else (),
        reasons=tuple(reasons),
        over_budget=over,
        expected_cost_usd=cost,
    )


# ----- running -----


def _tokens(req: LoopRequest) -> tuple[int, int]:
    """Prompt and context, a typical skill, and a typical answer."""
    return (len(req.prompt) + len(req.context or "")) // 4 + 2000, 1500


def _second_try(
    cfg: Config, req: LoopRequest, first: Decision, response: LoopResponse, given: str | None
) -> Decision | None:
    """Settings for one more answer, or None when the first one stands."""
    scores = response.judge_score or {}
    if not response.success or scores.get("verdict") not in ("revise", "reject"):
        return None
    from .model_catalog import resolve_model

    deep = cfg.adaptive.deep_model
    model = first.model if given or not deep else resolve_model(deep)
    if cap := cfg.adaptive.max_cost_usd:
        # The repeat is one more answer and one more check.
        tokens = _tokens(req)
        again = _expected_cost(model, tokens)
        checking = _expected_cost(given or cfg.core.default_llm, tokens)
        if again is None or checking is None or response.cost_status == "unknown":
            return None
        if response.cost_usd + again + checking > cap:
            return None
    note = str(scores.get("rationale") or "") or (
        f"correctness {scores.get('correctness')}, scope {scores.get('scope')}, "
        f"filler {scores.get('slop')} (0 to 10)"
    )
    return replace(
        first,
        model=model,
        effort=cfg.adaptive.complex_effort,
        use_skill=True,
        check=True,
        repeat=1,
        feedback=note,
        reasons=(*first.reasons, f"the first answer was rated {scores['verdict']!r}"),
    )


def run(
    req: LoopRequest,
    call: Callable[[LoopRequest, Decision], LoopResponse],
    *,
    cfg: Config,
    db_path: Path | None,
    model: str | None = None,
) -> LoopResponse:
    """Decide, run, and answer again once when a check says the answer is bad."""
    from .models import LoopResponse, TokenEstimate

    request_id = req.request_id
    tokens = _tokens(req)
    decision = decide(req.prompt, cfg, model=model, db_path=db_path, tokens=tokens)
    if not req.force and (decision.questions or decision.over_budget):
        asking = bool(decision.questions)
        return LoopResponse(
            requires_confirmation=True,
            questions=list(decision.questions),
            estimated_cost=TokenEstimate(input=tokens[0], output=tokens[1]),
            error=None if asking else decision.over_budget,
            decision=decision.to_dict(),
            failure_kind="unclear" if asking else "budget",
        )

    first = call(req, decision)
    first.decision = first.decision or decision.to_dict()
    second = _second_try(cfg, req, decision, first, model)
    if second is None:
        return first
    # A second identity, so that repeating the whole request replays both answers.
    again = req.model_copy(update={"request_id": f"{request_id}:again" if request_id else None})
    response = call(again, second)
    better = (
        bool(response.output)
        and response.success
        and (response.judge_score or {}).get("quality", 0)
        >= (first.judge_score or {}).get("quality", 0)
    )
    kept = response if better else first
    kept.decision = {
        **(kept.decision or second.to_dict()),
        "answers": 2,
        "kept": 2 if better else 1,
    }
    statuses = (first.cost_status, response.cost_status)
    kept.cost_status = max(statuses, key=("reported", "estimated", "unknown").index)
    kept.cost_usd = first.cost_usd + response.cost_usd
    kept.tokens_used = first.tokens_used + response.tokens_used
    kept.duration_seconds = first.duration_seconds + response.duration_seconds
    return kept
