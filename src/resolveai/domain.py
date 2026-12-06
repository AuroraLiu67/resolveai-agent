from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from threading import Lock
from typing import Any
from uuid import uuid4


class DomainError(Exception):
    code = "domain_error"
    retryable = False


class NotFound(DomainError):
    code = "not_found"


class Forbidden(DomainError):
    code = "forbidden"


@dataclass
class Item:
    sku: str
    name: str
    category: str
    quantity: int
    unit_price: Decimal
    discount: Decimal = Decimal(0)
    tax: Decimal = Decimal(0)


@dataclass
class Order:
    id: str
    user_id: str
    status: str
    ordered_at: date
    delivered_at: date | None
    shipping_fee: Decimal
    items: list[Item]
    tracking_number: str
    estimated_delivery: date
    shipment_status: str


@dataclass
class Policy:
    id: str
    version: str
    category: str
    return_days: int
    returnable: bool
    effective_from: date
    text: str


@dataclass
class Store:
    orders: dict[str, Order] = field(default_factory=dict)
    policies: list[Policy] = field(default_factory=list)
    tickets: dict[str, dict[str, Any]] = field(default_factory=dict)
    refund_proposals: dict[str, dict[str, Any]] = field(default_factory=dict)
    approvals: dict[str, dict[str, Any]] = field(default_factory=dict)
    runs: dict[str, dict[str, Any]] = field(default_factory=dict)
    conversations: dict[str, dict[str, Any]] = field(default_factory=dict)
    idempotency: dict[str, tuple[str, str]] = field(default_factory=dict)
    traces: list[dict[str, Any]] = field(default_factory=list)
    lock: Lock = field(default_factory=Lock)
    persistence: Any | None = None

    @classmethod
    def demo(cls) -> Store:
        today = date.today()
        item = Item("SKU-HEADPHONE", "Aurora Headphones", "electronics", 1,
                    Decimal("120.00"), Decimal("20.00"), Decimal("8.25"))
        orders = {
            "ORD-2027-00192": Order("ORD-2027-00192", "demo-user", "delivered",
                today - timedelta(days=12), today - timedelta(days=7), Decimal("5.99"),
                [item], "1Z-DEMO-192", today - timedelta(days=7), "delivered"),
            "ORD-LATE-00001": Order("ORD-LATE-00001", "demo-user", "shipped",
                today - timedelta(days=14), None, Decimal(0), [item], "1Z-LATE-1",
                today - timedelta(days=2), "in_transit"),
            "ORD-OTHER-0001": Order("ORD-OTHER-0001", "other-user", "delivered",
                today - timedelta(days=20), today - timedelta(days=15), Decimal("5.99"),
                [item], "1Z-OTHER-1", today - timedelta(days=15), "delivered"),
        }
        policies = [
            Policy("POL-ELEC", "2026.1", "electronics", 30, True,
                   today - timedelta(days=365), "Electronics may be returned within 30 days."),
            Policy("POL-FINAL", "2026.1", "final_sale", 0, False,
                   today - timedelta(days=365), "Final-sale items cannot be returned."),
        ]
        return cls(orders=orders, policies=policies)

    def order_for_user(self, order_id: str, user_id: str) -> Order:
        order = self.orders.get(order_id)
        if not order:
            raise NotFound("Order not found")
        if order.user_id != user_id:
            raise Forbidden("Order does not belong to authenticated user")
        return order

    def policy_for(self, category: str, on_date: date) -> Policy:
        candidates = [p for p in self.policies if p.category == category and p.effective_from <= on_date]
        if not candidates:
            raise NotFound("No applicable policy")
        return max(candidates, key=lambda p: p.effective_from)

    def return_eligibility(self, order: Order, sku: str) -> dict[str, Any]:
        item = next((i for i in order.items if i.sku == sku), None)
        if not item or not order.delivered_at:
            return {"eligible": False, "reason": "Item not found or order not delivered"}
        policy = self.policy_for(item.category, order.delivered_at)
        elapsed = (date.today() - order.delivered_at).days
        eligible = policy.returnable and elapsed <= policy.return_days
        return {"eligible": eligible, "days_since_delivery": elapsed,
                "return_window_days": policy.return_days, "policy_id": policy.id,
                "policy_version": policy.version,
                "reason": "Within return window" if eligible else "Outside return policy"}

    def calculate_refund(self, order: Order, sku: str, quantity: int = 1) -> dict[str, Any]:
        item = next((i for i in order.items if i.sku == sku), None)
        if not item or quantity < 1 or quantity > item.quantity:
            raise DomainError("Invalid item quantity")
        ratio = Decimal(quantity) / Decimal(item.quantity)
        subtotal = item.unit_price * quantity
        discount = (item.discount * ratio).quantize(Decimal("0.01"), ROUND_HALF_UP)
        tax = (item.tax * ratio).quantize(Decimal("0.01"), ROUND_HALF_UP)
        amount = (subtotal - discount + tax).quantize(Decimal("0.01"), ROUND_HALF_UP)
        return {"currency": "USD", "subtotal": str(subtotal), "discount": str(discount),
                "tax": str(tax), "shipping_refund": "0.00", "amount": str(amount),
                "formula": "subtotal - allocated_discount + refundable_tax"}

    def create_once(self, kind: str, key: str, payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        buckets = {"ticket": self.tickets, "refund": self.refund_proposals,
                   "approval": self.approvals}
        if self.persistence is not None:
            record, created = self.persistence.create_once(kind, key, payload)
            buckets[kind][record["id"]] = record
            return record, created
        with self.lock:
            composite = f"{kind}:{key}"
            if composite in self.idempotency:
                existing_kind, existing_id = self.idempotency[composite]
                return buckets[existing_kind][existing_id], False
            record = {"id": str(uuid4()), **payload}
            buckets[kind][record["id"]] = record
            self.idempotency[composite] = (kind, record["id"])
            return record, True
