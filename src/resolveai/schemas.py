from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class Intent(str, Enum):
    ORDER = "order_query"
    SHIPPING = "shipping"
    RETURN = "return_eligibility"
    REFUND = "refund_calculation"
    TICKET = "support_ticket"
    UNSUPPORTED = "unsupported"


class RunStatus(str, Enum):
    RUNNING = "running"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    REJECTED = "rejected"
    FAILED = "failed"


class AgentMode(str, Enum):
    RULES = "rules"
    LLM_CLASSIFIER = "llm_classifier"
    LLM_PLANNER = "llm_planner"


class ClassificationResult(BaseModel):
    intent: Intent
    order_ids: list[str] = Field(default_factory=list)
    risk_level: Literal["low", "medium", "high"] = "low"
    confidence: float = Field(ge=0, le=1)
    requires_clarification: bool = False
    rationale: str = Field(max_length=300)


AllowedTool = Literal[
    "get_order_details",
    "track_shipment",
    "search_policy",
    "check_return_eligibility",
    "calculate_refund",
]


class PlanStep(BaseModel):
    tool: AllowedTool
    purpose: str = Field(min_length=3, max_length=200)
    arguments: dict[str, Any] = Field(default_factory=dict)
    success_criteria: str = Field(min_length=3, max_length=200)


class ResolutionPlan(BaseModel):
    steps: list[PlanStep] = Field(min_length=1, max_length=6)
    requires_confirmation: bool = False
    requires_human_review: bool = False


class VerificationResult(BaseModel):
    passed: bool
    missing_tools: list[str] = Field(default_factory=list)
    violations: list[str] = Field(default_factory=list)


class AgentState(BaseModel):
    conversation_id: str
    run_id: str
    user_id: str
    user_message: str
    intent: Intent | None = None
    risk_level: str = "low"
    confidence: float = 1.0
    classification_source: str = "rules"
    requires_clarification: bool = False
    order_ids: list[str] = Field(default_factory=list)
    retrieved_policies: list[dict[str, Any]] = Field(default_factory=list)
    proposed_actions: list[dict[str, Any]] = Field(default_factory=list)
    resolution_plan: ResolutionPlan | None = None
    verification: VerificationResult | None = None
    tool_results: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    retry_count: int = 0
    model_input_tokens: int = 0
    model_output_tokens: int = 0
    estimated_model_cost_usd: float = 0.0
    requires_confirmation: bool = False
    requires_human_review: bool = False
    confirmed: bool = False
    approved: bool = False
    final_response: str | None = None
    status: RunStatus = RunStatus.RUNNING
    started_at: datetime = Field(default_factory=datetime.utcnow)


class MessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    idempotency_key: str | None = Field(default=None, max_length=100)


class ConversationCreate(BaseModel):
    user_id: str = Field(min_length=1, max_length=80)


class DecisionRequest(BaseModel):
    approved: bool = True


class ToolError(BaseModel):
    code: str
    message: str
    retryable: bool = False
