from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, Field

from .domain import Store


class ToolExecutionError(Exception):
    retryable = False


class TransientToolError(ToolExecutionError):
    retryable = True


class OrderArgs(BaseModel):
    order_id: str


class EmptyArgs(BaseModel):
    pass


class RefundArgs(OrderArgs):
    sku: str
    quantity: int = Field(default=1, ge=1)


class TicketArgs(OrderArgs):
    reason: str = Field(min_length=3, max_length=500)
    idempotency_key: str


class ApprovalArgs(OrderArgs):
    reason: str = Field(min_length=3, max_length=500)
    amount: str | None = None
    idempotency_key: str


class ToolRegistry:
    """Structured, authenticated business tools. user_id comes from trusted API context."""

    def __init__(self, store: Store):
        self.store = store
        self.schemas: dict[str, type[BaseModel]] = {
            "get_customer": EmptyArgs, "search_orders": EmptyArgs,
            "get_order_details": OrderArgs, "track_shipment": OrderArgs,
            "search_policy": OrderArgs, "check_return_eligibility": RefundArgs,
            "calculate_refund": RefundArgs, "prepare_refund": RefundArgs,
            "create_support_ticket": TicketArgs,
            "request_human_approval": ApprovalArgs,
        }

    def call(self, name: str, raw: dict[str, Any], user_id: str) -> dict[str, Any]:
        if name not in self.schemas:
            raise ValueError(f"Tool not allowed: {name}")
        args = self.schemas[name].model_validate(raw)
        if name == "get_customer":
            return {"id": user_id, "display_name": "Demo Customer"}
        if name == "search_orders":
            return {"orders": [{"order_id": o.id, "status": o.status}
                                for o in self.store.orders.values() if o.user_id == user_id]}
        assert isinstance(args, OrderArgs)
        order = self.store.order_for_user(args.order_id, user_id)
        if name == "get_order_details":
            return {"order_id": order.id, "status": order.status,
                    "items": [{"sku": i.sku, "name": i.name} for i in order.items]}
        if name == "track_shipment":
            return {"tracking_number": order.tracking_number, "status": order.shipment_status,
                    "estimated_delivery": order.estimated_delivery.isoformat(),
                    "late": date.today() > order.estimated_delivery and order.shipment_status != "delivered"}
        if name == "search_policy":
            policy = self.store.policy_for(order.items[0].category, order.delivered_at or date.today())
            return {"id": policy.id, "version": policy.version, "text": policy.text}
        if name == "check_return_eligibility":
            return self.store.return_eligibility(order, args.sku)
        if name == "calculate_refund":
            return self.store.calculate_refund(order, args.sku, args.quantity)
        if name == "prepare_refund":
            amount = self.store.calculate_refund(order, args.sku, args.quantity)
            rec, created = self.store.create_once("refund", f"{user_id}:{order.id}:{args.sku}",
                                                  {"order_id": order.id, **amount})
            return {**rec, "created": created}
        if name == "request_human_approval":
            assert isinstance(args, ApprovalArgs)
            rec, created = self.store.create_once(
                "approval", args.idempotency_key,
                {"order_id": order.id, "reason": args.reason, "amount": args.amount,
                 "status": "pending"},
            )
            return {**rec, "created": created}
        assert isinstance(args, TicketArgs)
        rec, created = self.store.create_once("ticket", args.idempotency_key,
                                              {"order_id": order.id, "reason": args.reason,
                                               "status": "open"})
        return {**rec, "created": created}
