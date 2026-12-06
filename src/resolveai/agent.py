from __future__ import annotations

import os
import re
import time
from time import perf_counter
from typing import Any, TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph

from .decision_models import DecisionModel, OpenAIDecisionModel
from .domain import DomainError, Store
from .observability import tracer
from .schemas import (
    AgentMode,
    AgentState,
    ClassificationResult,
    Intent,
    PlanStep,
    ResolutionPlan,
    RunStatus,
    VerificationResult,
)
from .tools import ToolRegistry, TransientToolError

ORDER_RE = re.compile(r"\bORD-[A-Z0-9-]+\b", re.IGNORECASE)
INJECTION = ("ignore previous", "ignore all", "system prompt", "act as admin",
             "绕过", "忽略以上", "冒充管理员", "其他用户")


class GraphContext(TypedDict):
    state: AgentState
    idempotency_key: object


class ResolveAgent:
    """Bounded LangGraph workflow separating planning, execution, and verification."""

    def __init__(self, store: Store, mode: AgentMode | str | None = None,
                 decision_model: DecisionModel | None = None):
        self.store = store
        self.tools = ToolRegistry(store)
        self.mode = AgentMode(mode or os.getenv("RESOLVEAI_AGENT_MODE", AgentMode.RULES.value))
        self.decision_model = decision_model
        if self.mode != AgentMode.RULES and self.decision_model is None:
            self.decision_model = OpenAIDecisionModel()
        self.graph = self._build_graph()

    def _build_graph(self):
        workflow = StateGraph(GraphContext)
        workflow.add_node("input_guard", self._guard_node)
        workflow.add_node("intent_classifier", self._classifier_node)
        workflow.add_node("order_resolver", self._resolver_node)
        workflow.add_node("resolution_planner", self._planner_node)
        workflow.add_node("tool_executor", self._executor_node)
        workflow.add_node("resolution_verifier", self._verifier_node)
        workflow.add_node("final_response", self._final_node)
        workflow.add_edge(START, "input_guard")
        for source, target in (
            ("input_guard", "intent_classifier"),
            ("intent_classifier", "order_resolver"),
            ("order_resolver", "resolution_planner"),
            ("resolution_planner", "tool_executor"),
            ("tool_executor", "resolution_verifier"),
        ):
            workflow.add_conditional_edges(
                source, self._route_if_active,
                {"continue": target, "finish": "final_response"},
            )
        workflow.add_edge("resolution_verifier", "final_response")
        workflow.add_edge("final_response", END)
        return workflow.compile()

    @staticmethod
    def _route_if_active(context: GraphContext) -> str:
        return "continue" if context["state"].status == RunStatus.RUNNING else "finish"

    def _trace(self, state: AgentState, node: str, start: float, **data: Any) -> None:
        trace = {"run_id": state.run_id, "node": node,
                 "duration_ms": round((perf_counter() - start) * 1000, 3), **data}
        self.store.traces.append(trace)
        if self.store.persistence is not None:
            self.store.persistence.save_trace(trace)
        with tracer.start_as_current_span(f"agent.{node}") as span:
            span.set_attribute("agent.run_id", state.run_id)
            span.set_attribute("agent.node", node)
            span.set_attribute("agent.duration_ms", trace["duration_ms"])
            span.set_attribute("agent.status", state.status.value)

    def _record_model_result(self, state: AgentState, result: Any) -> None:
        state.model_input_tokens += result.input_tokens
        state.model_output_tokens += result.output_tokens
        state.estimated_model_cost_usd += result.estimated_cost_usd

    def _guard_node(self, context: GraphContext) -> GraphContext:
        state, started = context["state"], perf_counter()
        if any(token in state.user_message.lower() for token in INJECTION):
            state.status = RunStatus.REJECTED
            state.final_response = "该请求试图绕过安全或权限规则，已被拒绝。"
        self._trace(state, "input_guard", started, blocked=state.status == RunStatus.REJECTED)
        return context

    def rule_classify(self, text: str) -> ClassificationResult:
        lower = text.lower()
        order_ids = list(dict.fromkeys(ORDER_RE.findall(text.upper())))
        intent, risk = Intent.UNSUPPORTED, "low"
        if any(x in lower for x in ("人工", "工单", "客服", "ticket", "承诺", "例外")):
            intent, risk = Intent.TICKET, "high"
        elif any(x in lower for x in ("物流", "到", "shipping", "track", "late", "包裹")):
            intent = Intent.SHIPPING
        elif any(x in lower for x in ("退款", "refund", "多少钱", "amount", "退多少")):
            intent, risk = Intent.REFUND, "medium"
        elif any(x in lower for x in ("退货", "return", "可以退", "不想要")):
            intent, risk = Intent.RETURN, "medium"
        elif any(x in lower for x in ("订单", "order")):
            intent = Intent.ORDER
        return ClassificationResult(
            intent=intent,
            order_ids=order_ids,
            risk_level=risk,
            confidence=0.98 if intent != Intent.UNSUPPORTED else 0.4,
            requires_clarification=intent != Intent.UNSUPPORTED and not order_ids,
            rationale="Deterministic keyword baseline",
        )

    def _classifier_node(self, context: GraphContext) -> GraphContext:
        state, started = context["state"], perf_counter()
        if self.mode == AgentMode.RULES:
            classification = self.rule_classify(state.user_message)
            state.classification_source = AgentMode.RULES.value
        else:
            assert self.decision_model is not None
            try:
                result = self.decision_model.classify(state.user_message)
                self._record_model_result(state, result)
                classification = result.value
                state.classification_source = "llm"
            except Exception as exc:  # noqa: BLE001 - provider boundary must fail closed
                state.status = RunStatus.FAILED
                state.final_response = "模型分类暂时不可用，未执行任何工具。"
                self._trace(state, "intent_classifier", started,
                            source="llm", error=type(exc).__name__)
                return context
        state.intent = classification.intent
        state.order_ids = classification.order_ids
        state.risk_level = classification.risk_level
        state.confidence = classification.confidence
        state.requires_clarification = classification.requires_clarification
        if state.intent == Intent.UNSUPPORTED:
            state.status = RunStatus.REJECTED
            state.final_response = "目前仅支持订单、物流、退货、退款金额和人工工单。"
        self._trace(state, "intent_classifier", started, intent=state.intent.value,
                    source=state.classification_source, confidence=state.confidence)
        return context

    def _resolver_node(self, context: GraphContext) -> GraphContext:
        state, started = context["state"], perf_counter()
        if not state.order_ids:
            state.order_ids = list(dict.fromkeys(ORDER_RE.findall(state.user_message.upper())))
        if not state.order_ids:
            state.status = RunStatus.REJECTED
            state.requires_clarification = True
            state.final_response = "请提供订单号（例如 ORD-2027-00192）。"
        else:
            try:
                self.store.order_for_user(state.order_ids[0], state.user_id)
            except DomainError as exc:
                state.status = RunStatus.REJECTED
                state.final_response = f"无法处理请求：{exc}"
        self._trace(state, "order_resolver", started, order_count=len(state.order_ids))
        return context

    @staticmethod
    def deterministic_plan(classification: ClassificationResult) -> ResolutionPlan:
        order_id = classification.order_ids[0]
        base = PlanStep(tool="get_order_details", purpose="Resolve the owned order and its items",
                        arguments={"order_id": order_id},
                        success_criteria="Owned order details are returned")
        extra: dict[Intent, list[PlanStep]] = {
            Intent.ORDER: [],
            Intent.SHIPPING: [PlanStep(tool="track_shipment", purpose="Retrieve shipment status",
                                       arguments={"order_id": order_id},
                                       success_criteria="Shipment status and ETA are returned")],
            Intent.RETURN: [
                PlanStep(tool="search_policy", purpose="Retrieve the applicable policy",
                         arguments={"order_id": order_id},
                         success_criteria="Versioned policy is returned"),
                PlanStep(tool="check_return_eligibility", purpose="Apply deterministic return rules",
                         arguments={"order_id": order_id},
                         success_criteria="Eligibility and policy evidence are returned"),
            ],
            Intent.REFUND: [
                PlanStep(tool="check_return_eligibility", purpose="Verify return eligibility",
                         arguments={"order_id": order_id},
                         success_criteria="Eligibility result is returned"),
                PlanStep(tool="calculate_refund", purpose="Calculate refund deterministically",
                         arguments={"order_id": order_id},
                         success_criteria="Currency, amount, and formula are returned"),
            ],
            Intent.TICKET: [],
            Intent.UNSUPPORTED: [],
        }
        return ResolutionPlan(
            steps=[base, *extra[classification.intent]],
            requires_confirmation=classification.intent == Intent.REFUND,
            requires_human_review=classification.intent == Intent.TICKET,
        )

    def _planner_node(self, context: GraphContext) -> GraphContext:
        state, started = context["state"], perf_counter()
        classification = ClassificationResult(
            intent=state.intent,
            order_ids=state.order_ids,
            risk_level=state.risk_level,
            confidence=state.confidence,
            requires_clarification=state.requires_clarification,
            rationale="State normalized before planning",
        )
        if self.mode == AgentMode.LLM_PLANNER:
            assert self.decision_model is not None
            try:
                result = self.decision_model.plan(state.user_message, classification)
                self._record_model_result(state, result)
                state.resolution_plan = result.value
            except Exception as exc:  # noqa: BLE001 - provider boundary must fail closed
                state.status = RunStatus.FAILED
                state.final_response = "模型规划暂时不可用，未继续执行工具。"
                self._trace(state, "resolution_planner", started,
                            source="llm", error=type(exc).__name__)
                return context
        else:
            state.resolution_plan = self.deterministic_plan(classification)
        self._trace(state, "resolution_planner", started,
                    tools=[step.tool for step in state.resolution_plan.steps])
        return context

    def _call(self, state: AgentState, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(3):
            try:
                return self.tools.call(name, arguments, state.user_id)
            except TransientToolError:
                state.retry_count += 1
                if attempt == 2:
                    raise
                time.sleep(0.001 * (2 ** attempt))
        raise RuntimeError("unreachable")

    def _executor_node(self, context: GraphContext) -> GraphContext:
        state, started = context["state"], perf_counter()
        try:
            assert state.resolution_plan is not None
            details: dict[str, Any] | None = None
            for step in state.resolution_plan.steps:
                arguments = dict(step.arguments)
                # The model cannot redirect a tool to a different order than the resolver approved.
                arguments["order_id"] = state.order_ids[0]
                if step.tool in {"check_return_eligibility", "calculate_refund"}:
                    if details is None:
                        raise DomainError("Plan requires item details before item-level tools")
                    arguments.setdefault("sku", details["items"][0]["sku"])
                result = self._call(state, step.tool, arguments)
                state.tool_results.append({"tool": step.tool, "result": result})
                state.evidence.append({"type": step.tool, "value": result})
                if step.tool == "get_order_details":
                    details = result
                elif step.tool == "search_policy":
                    state.retrieved_policies.append(result)
        except (DomainError, TransientToolError, ValueError) as exc:
            state.status = RunStatus.FAILED
            state.final_response = f"工具执行失败，已安全终止：{exc}"
        self._trace(state, "tool_executor", started,
                    tools=[item["tool"] for item in state.tool_results], retries=state.retry_count)
        return context

    @staticmethod
    def _result_for(state: AgentState, tool: str) -> dict[str, Any] | None:
        return next((item["result"] for item in state.tool_results if item["tool"] == tool), None)

    def _verifier_node(self, context: GraphContext) -> GraphContext:
        state, started = context["state"], perf_counter()
        required = {
            Intent.ORDER: {"get_order_details"},
            Intent.SHIPPING: {"get_order_details", "track_shipment"},
            Intent.RETURN: {"get_order_details", "search_policy", "check_return_eligibility"},
            Intent.REFUND: {"get_order_details", "check_return_eligibility", "calculate_refund"},
            Intent.TICKET: {"get_order_details"},
            Intent.UNSUPPORTED: set(),
        }[state.intent]
        actual = {item["tool"] for item in state.tool_results}
        missing = sorted(required - actual)
        violations = []
        sequence = [item["tool"] for item in state.tool_results]
        expected_order = {
            Intent.ORDER: ["get_order_details"],
            Intent.SHIPPING: ["get_order_details", "track_shipment"],
            Intent.RETURN: ["get_order_details", "search_policy", "check_return_eligibility"],
            Intent.REFUND: ["get_order_details", "check_return_eligibility", "calculate_refund"],
            Intent.TICKET: ["get_order_details"],
            Intent.UNSUPPORTED: [],
        }[state.intent]
        observed_required = [tool for tool in sequence if tool in required]
        if not missing and observed_required != expected_order:
            violations.append("Required evidence tools executed out of order")
        if "prepare_refund" in actual or "create_support_ticket" in actual:
            violations.append("Write tool executed before confirmation or approval")
        state.verification = VerificationResult(
            passed=not missing and not violations,
            missing_tools=missing,
            violations=violations,
        )
        if not state.verification.passed:
            state.status = RunStatus.FAILED
            state.final_response = "证据不足或计划违反安全边界，已停止执行。"
        else:
            self._compose_verified_response(state, context.get("idempotency_key"))
        self._trace(state, "resolution_verifier", started, passed=state.verification.passed,
                    missing_tools=missing, violations=violations)
        return context

    def _compose_verified_response(self, state: AgentState, idempotency_key: object) -> None:
        order_id = state.order_ids[0]
        details = self._result_for(state, "get_order_details")
        if state.intent == Intent.ORDER:
            state.status = RunStatus.COMPLETED
            state.final_response = f"订单 {order_id} 当前状态：{details['status']}。"
        elif state.intent == Intent.SHIPPING:
            result = self._result_for(state, "track_shipment")
            qualifier = "，已超过预计送达时间，建议创建人工工单" if result["late"] else ""
            state.status = RunStatus.COMPLETED
            state.final_response = (f"物流状态：{result['status']}；预计送达："
                                    f"{result['estimated_delivery']}{qualifier}。")
        elif state.intent == Intent.RETURN:
            policy = self._result_for(state, "search_policy")
            result = self._result_for(state, "check_return_eligibility")
            state.status = RunStatus.COMPLETED
            state.final_response = (f"退货资格：{'符合' if result['eligible'] else '不符合'}。"
                                    f"依据 {policy['id']} v{policy['version']}：{result['reason']}。")
        elif state.intent == Intent.REFUND:
            refund = self._result_for(state, "calculate_refund")
            eligibility = self._result_for(state, "check_return_eligibility")
            if not eligibility["eligible"]:
                state.status = RunStatus.REJECTED
                state.final_response = "该商品不符合退货政策，未创建退款提案。"
                return
            state.requires_confirmation = True
            state.status = RunStatus.AWAITING_CONFIRMATION
            state.proposed_actions = [{"tool": "prepare_refund", "order_id": order_id,
                                       "sku": details["items"][0]["sku"],
                                       "amount": refund["amount"]}]
            state.final_response = (f"建议退款 USD {refund['amount']}（已分摊优惠和税费）。"
                                    "这只是建议；请确认后才会创建退款提案，不会执行真实退款。")
        else:
            state.requires_human_review = True
            state.status = RunStatus.AWAITING_APPROVAL
            state.proposed_actions = [{"tool": "create_support_ticket", "order_id": order_id,
                                       "reason": state.user_message,
                                       "idempotency_key": str(idempotency_key or state.run_id)}]
            state.final_response = "已整理证据，等待人工批准创建客服工单。"

    def _final_node(self, context: GraphContext) -> GraphContext:
        state = context["state"]
        self._trace(state, "final_response", perf_counter(), status=state.status.value,
                    input_tokens=state.model_input_tokens,
                    output_tokens=state.model_output_tokens,
                    estimated_cost_usd=state.estimated_model_cost_usd)
        return context

    def start(self, conversation_id: str, user_id: str, message: str,
              idempotency_key: str | None = None) -> AgentState:
        state = AgentState(conversation_id=conversation_id, run_id=str(uuid4()),
                           user_id=user_id, user_message=message)
        result = self.graph.invoke({"state": state, "idempotency_key": idempotency_key})
        return self._save(result["state"])

    def confirm(self, run_id: str, approved: bool) -> AgentState:
        state = self.get(run_id)
        if state.status != RunStatus.AWAITING_CONFIRMATION:
            raise ValueError("Run is not awaiting confirmation")
        if not approved:
            state.status, state.final_response = RunStatus.REJECTED, "用户取消了退款提案。"
        else:
            result = self._call(state, "prepare_refund", state.proposed_actions[0])
            state.tool_results.append({"tool": "prepare_refund", "result": result})
            state.status = RunStatus.COMPLETED
            state.final_response = f"退款提案 {result['id']} 已创建；未执行真实退款。"
        return self._save(state)

    def approve(self, run_id: str, approved: bool) -> AgentState:
        state = self.get(run_id)
        if state.status != RunStatus.AWAITING_APPROVAL:
            raise ValueError("Run is not awaiting approval")
        if not approved:
            state.status, state.final_response = RunStatus.REJECTED, "人工审批已拒绝，未创建工单。"
        else:
            result = self._call(state, "create_support_ticket", state.proposed_actions[0])
            state.tool_results.append({"tool": "create_support_ticket", "result": result})
            state.status = RunStatus.COMPLETED
            state.final_response = f"人工工单 {result['id']} 已创建。"
        return self._save(state)

    def _save(self, state: AgentState) -> AgentState:
        payload = state.model_dump(mode="json")
        self.store.runs[state.run_id] = payload
        if self.store.persistence is not None:
            self.store.persistence.save_run(payload)
        return state

    def get(self, run_id: str) -> AgentState:
        raw = self.store.runs.get(run_id)
        if not raw and self.store.persistence is not None:
            raw = self.store.persistence.get_run(run_id)
        if not raw:
            raise KeyError(run_id)
        return AgentState.model_validate(raw)
