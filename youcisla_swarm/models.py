"""Pydantic data models for Youcisla Swarm."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

CostStatus = Literal["reported", "estimated", "unknown"]
SchemaStatus = Literal["pass", "fail", "not_requested"]
VerifierVerdict = Literal["pass", "fail", "unknown"]
VerifierStatus = Literal["pass", "fail", "unknown", "not_requested"]
FailureKind = Literal[
    "provider",
    "schema",
    "policy",
    "attest",
    "budget",
    "internal",
    "unknown_skill",
    "request_conflict",
    "request_incomplete",
]


@dataclass
class CallRecord:
    """One provider attempt. Content-free: models, counts, timing and cost only.

    `cost_status` is provenance, not a billing guarantee: "reported" means the
    provider/library returned usage, "estimated" means a cost without usage,
    and "unknown" means usage was absent (never treat it as free).
    """

    role: str = "primary"  # primary | fallback | repair | judge | rerank
    requested_model: str = ""
    model: str = ""  # actual model, when the provider reports it
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    duration_seconds: float = 0.0
    status: str = "ok"  # ok | error | judge status
    attempt_index: int = 1  # chain/retry ordinal
    repair_index: int = 0
    cost_usd: float = 0.0
    cost_status: CostStatus = "unknown"


class TokenEstimate(BaseModel):
    """Cost estimate in tokens. Total is auto-computed if not provided."""

    input: int = Field(ge=0, description="Input tokens (skill body + prompt)")
    output: int = Field(ge=0, description="Estimated output tokens")
    total: int = Field(default=0, ge=0, description="input + output (computed)")

    @model_validator(mode="before")
    @classmethod
    def _compute_total(cls, values):
        if isinstance(values, dict):
            inp = values.get("input", 0) or 0
            out = values.get("output", 0) or 0
            values = dict(values)
            values.setdefault("total", inp + out)
        return values


class SkillManifest(BaseModel):
    """One skill, as stored in skills/index.json."""

    id: str = Field(pattern=r"^[a-z0-9-]+$")
    name: str
    description: str = Field(max_length=500)
    trigger_patterns: list[str] = Field(default_factory=list)
    estimated_token_cost: dict = Field(default_factory=lambda: {"input": 200, "output": 300})
    estimated_time_seconds: int = 3
    version: str = "0.1.0"
    license: str = "MIT"
    category: Literal["core", "optional"] = "core"
    location: str
    tags: list[str] = Field(default_factory=list)
    is_fallback: bool = False
    sha256: str = ""
    source: Literal["local", "bundled", "external"] = "local"
    status: Literal["active", "inactive", "deprecated"] = "active"
    contract_status: Literal["verified", "reconstructed", "inactive"] | None = None
    extracted_at: str | None = None
    #: Stemmed body term counts for routing; empty in version 1 indexes.
    body_terms: dict[str, int] = Field(default_factory=dict)
    requires: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    #: What following the skill can make an agent do; see `skill_facts.EFFECTS`.
    effects: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)
    #: Phrases that rule the skill out, and phrases of which one must be present.
    avoid_when: list[str] = Field(default_factory=list)
    only_with: list[str] = Field(default_factory=list)
    replaced_by: str = ""
    layer: str = "installed"

    def total_cost(self) -> int:
        c = self.estimated_token_cost or {}
        return (c.get("input", 0) or 0) + (c.get("output", 0) or 0)


#: Raise when the index gains data the router needs; older files are upgraded on load.
INDEX_VERSION = "4"


class SkillIndex(BaseModel):
    """The full skill index."""

    version: str = INDEX_VERSION
    generated_at: datetime
    skills: list[SkillManifest]
    skill_paths: dict[str, str] = Field(default_factory=dict)
    skill_stats: dict[str, list[int]] = Field(default_factory=dict)  # path -> [size, mtime, ctime]
    root: str = ""
    root_mtime_ns: int = 0
    warnings: list[str] = Field(default_factory=list)


# ===== Planner =====


class PlanRequest(BaseModel):
    prompt: str
    max_results: int = 5
    graph_path: str | None = None
    project_root: str | None = None  # where project skills are looked up
    files: list[str] | None = None  # names of files the task is about; never opened


class PlanResult(BaseModel):
    """One ranked skill in a plan."""

    skill_id: str
    name: str
    description: str
    score: float
    matched_patterns: list[str] = Field(default_factory=list)
    estimated_cost: TokenEstimate
    location: str | None = None


class PlanResponse(BaseModel):
    """Plan endpoint reply: ranked list of skills."""

    prompt: str
    results: list[PlanResult]
    total_available: int


# ===== Executor =====


class ExecuteRequest(BaseModel):
    skill_id: str
    prompt: str
    force: bool = False
    model: str | None = None
    fallback_models: list[str] | None = None
    request_id: str | None = None  # caller idempotency key
    project_id: str | None = None  # explicit project identity, not cwd-derived
    output_schema: dict | None = None
    verifier: dict | None = None
    seed: int | None = None
    temperature: float | None = None
    context: str | None = None  # reference material, sent as data and never logged
    project_root: str | None = None


class ExecuteResponse(BaseModel):
    """Execute endpoint reply."""

    skill_id: str
    output: str = ""
    tokens_used: int = 0
    duration_seconds: float = 0.0
    success: bool = True
    error: str | None = None
    requires_confirmation: bool = False
    estimated_cost: TokenEstimate | None = None
    was_fallback: bool = False
    cost_usd: float = 0.0
    model: str = ""
    served_model: str = ""  # name the provider reported; may differ from `model`
    structured_output: Any | None = None
    schema_valid: bool | None = None
    schema_status: SchemaStatus = "not_requested"
    verifier_verdict: VerifierVerdict | None = None
    verifier_status: VerifierStatus = "not_requested"
    verifier_error: str | None = None
    trace_digest: str = ""
    phases: dict[str, float] | None = None
    attempts: int = 1
    repairs: int = 0
    output_ref: str | None = None
    cost_status: CostStatus = "unknown"
    full_output_available: bool = True
    failure_kind: FailureKind | None = None


# ===== Loop =====


class LoopRequest(BaseModel):
    prompt: str
    force: bool = False
    model: str | None = None
    budget: int | None = None
    request_id: str | None = None
    project_id: str | None = None
    judge: bool = False  # if true, score output via af-critic
    seed: int | None = None
    temperature: float | None = None
    context: str | None = None  # reference material, sent as data and never logged
    project_root: str | None = None
    files: list[str] | None = None  # names of files the task is about; never opened


class LoopResponse(BaseModel):
    """Loop endpoint reply."""

    plan: list[PlanResult] = Field(default_factory=list)
    skill_id: str | None = None
    output: str = ""
    tokens_used: int = 0
    duration_seconds: float = 0.0
    success: bool = True
    error: str | None = None
    requires_confirmation: bool = False
    estimated_cost: TokenEstimate | None = None
    was_fallback: bool = False
    judge_score: dict | None = None  # correctness/slop/scope/verdict if --judge
    judged: bool = False
    judge_status: str | None = None
    cost_usd: float = 0.0
    model: str = ""
    session_id: int | None = None
    trace_digest: str = ""
    phases: dict[str, float] | None = None
    attempts: int = 1
    repairs: int = 0
    output_ref: str | None = None
    cost_status: CostStatus = "unknown"
    full_output_available: bool = True
    compacted_turns: int = 0
    questions: list[str] = Field(default_factory=list)  # to answer before the run starts
    decision: dict | None = None  # settings chosen by [adaptive], when it is on
    failure_kind: (
        Literal[
            "provider",
            "schema",
            "policy",
            "attest",
            "budget",
            "unclear",
            "internal",
            "unknown_skill",
            "session_conflict",
            "request_conflict",
            "request_incomplete",
        ]
        | None
    ) = None


class LoopResumeRequest(BaseModel):
    session_id: int
    prompt: str
    model: str | None = None
    request_id: str | None = None
    project_id: str | None = None
    seed: int | None = None
    temperature: float | None = None
    expected_revision: int | None = None  # optimistic concurrency; None = current
    project_root: str | None = None


# ===== Index =====


class StatsResponse(BaseModel):
    total_executions: int = 0
    successful: int = 0
    failed: int = 0
    fallback_count: int = 0
    avg_tokens: int = 0
    avg_duration: float = 0.0
    thumbs_up: int = 0
    thumbs_down: int = 0
    instincts_count: int = 0


class FeedbackRequest(BaseModel):
    execution_id: int
    feedback: int = Field(..., description="1 = thumbs_up, -1 = thumbs_down")


class LearnResponse(BaseModel):
    new_instincts: int = 0
    updated_instincts: int = 0
    patterns_found: list[dict] = Field(default_factory=list)


class IndexResponse(BaseModel):
    total_skills: int
    took_ms: float
    regenerated: bool = True
