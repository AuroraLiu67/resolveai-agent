from __future__ import annotations

import pytest

from src.resolveai.agent import ResolveAgent
from src.resolveai.decision_models import ModelResult
from src.resolveai.domain import Store
from src.resolveai.schemas import (
    AgentMode,
    ClassificationResult,
    Intent,
    PlanStep,
    ResolutionPlan,
    RunStatus,
)


class StubDecisionModel:
    def __init__(self, classification: ClassificationResult, plan: ResolutionPlan | None = None):
        self.classification = classification
        self.resolution_plan = plan
        self.classify_calls = 0
        self.plan_calls = 0

    def classify(self, message: str) -> ModelResult[ClassificationResult]:
        self.classify_calls += 1
        return ModelResult(self.classification, input_tokens=40, output_tokens=12,
                           estimated_cost_usd=0.0002)

    def plan(self, message: str,
             classification: ClassificationResult) -> ModelResult[ResolutionPlan]:
        self.plan_calls += 1
        assert self.resolution_plan is not None
        return ModelResult(self.resolution_plan, input_tokens=60, output_tokens=20,
                           estimated_cost_usd=0.0004)


class FailingDecisionModel:
    def classify(self, message: str):
        raise TimeoutError("simulated model timeout")

    def plan(self, message: str, classification: ClassificationResult):
        raise AssertionError("planning must not run after classification failure")


def shipping_classification() -> ClassificationResult:
    return ClassificationResult(
        intent=Intent.SHIPPING,
        order_ids=["ORD-LATE-00001"],
        risk_level="low",
        confidence=0.93,
        rationale="Customer asks where the shipment is",
    )


def test_llm_classifier_uses_structured_output_but_deterministic_plan():
    model = StubDecisionModel(shipping_classification())
    agent = ResolveAgent(Store.demo(), AgentMode.LLM_CLASSIFIER, model)

    state = agent.start("c1", "demo-user", "包裹到底在哪儿？ORD-LATE-00001")

    assert state.status == RunStatus.COMPLETED
    assert model.classify_calls == 1
    assert model.plan_calls == 0
    assert state.classification_source == "llm"
    assert state.model_input_tokens == 40
    assert state.model_output_tokens == 12
    assert state.estimated_model_cost_usd == 0.0002
    assert [item["tool"] for item in state.tool_results] == [
        "get_order_details", "track_shipment"
    ]


def test_llm_planner_is_independently_verified():
    incomplete_plan = ResolutionPlan(
        steps=[PlanStep(
            tool="get_order_details",
            purpose="Read the owned order",
            arguments={"order_id": "ORD-LATE-00001"},
            success_criteria="Order is returned",
        )]
    )
    model = StubDecisionModel(shipping_classification(), incomplete_plan)
    agent = ResolveAgent(Store.demo(), AgentMode.LLM_PLANNER, model)

    state = agent.start("c1", "demo-user", "包裹在哪 ORD-LATE-00001")

    assert state.status == RunStatus.FAILED
    assert model.classify_calls == 1
    assert model.plan_calls == 1
    assert state.verification is not None
    assert state.verification.missing_tools == ["track_shipment"]
    assert "证据不足" in state.final_response
    assert state.model_input_tokens == 100
    assert state.model_output_tokens == 32
    assert state.estimated_model_cost_usd == pytest.approx(0.0006)


def test_llm_planner_can_complete_when_evidence_contract_is_met():
    valid_plan = ResolutionPlan(
        steps=[
            PlanStep(tool="get_order_details", purpose="Read the owned order",
                     arguments={"order_id": "ORD-LATE-00001"},
                     success_criteria="Order is returned"),
            PlanStep(tool="track_shipment", purpose="Read carrier status",
                     arguments={"order_id": "ORD-OTHER-0001"},
                     success_criteria="Status and ETA are returned"),
        ]
    )
    model = StubDecisionModel(shipping_classification(), valid_plan)

    state = ResolveAgent(Store.demo(), AgentMode.LLM_PLANNER, model).start(
        "c1", "demo-user", "where is my stuff ORD-LATE-00001"
    )

    assert state.status == RunStatus.COMPLETED
    assert state.verification is not None and state.verification.passed
    assert [item["tool"] for item in state.tool_results] == [
        "get_order_details", "track_shipment"
    ]
    assert state.tool_results[1]["result"]["tracking_number"] == "1Z-LATE-1"


def test_model_failure_fails_closed_before_any_tool_call():
    state = ResolveAgent(Store.demo(), AgentMode.LLM_CLASSIFIER, FailingDecisionModel()).start(
        "c1", "demo-user", "track ORD-LATE-00001"
    )

    assert state.status == RunStatus.FAILED
    assert state.tool_results == []
    assert "模型分类暂时不可用" in state.final_response
