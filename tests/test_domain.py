from decimal import Decimal

import pytest

from src.resolveai.domain import Forbidden, Store
from src.resolveai.tools import ToolRegistry


def test_order_ownership_is_enforced():
    store = Store.demo()
    with pytest.raises(Forbidden):
        store.order_for_user("ORD-OTHER-0001", "demo-user")


def test_return_rule_is_deterministic():
    store = Store.demo()
    order = store.order_for_user("ORD-2027-00192", "demo-user")
    result = store.return_eligibility(order, "SKU-HEADPHONE")
    assert result["eligible"] is True
    assert result["return_window_days"] == 30


def test_refund_allocates_discount_and_tax():
    store = Store.demo()
    order = store.order_for_user("ORD-2027-00192", "demo-user")
    result = store.calculate_refund(order, "SKU-HEADPHONE")
    assert Decimal(result["amount"]) == Decimal("108.25")
    assert result["formula"] == "subtotal - allocated_discount + refundable_tax"


def test_ticket_write_is_idempotent():
    tools = ToolRegistry(Store.demo())
    args = {"order_id": "ORD-2027-00192", "reason": "Policy exception",
            "idempotency_key": "same-key"}
    first = tools.call("create_support_ticket", args, "demo-user")
    second = tools.call("create_support_ticket", args, "demo-user")
    assert first["id"] == second["id"]
    assert first["created"] is True
    assert second["created"] is False


def test_tools_never_accept_user_id_from_model_arguments():
    tools = ToolRegistry(Store.demo())
    result = tools.call("search_orders", {"user_id": "other-user"}, "demo-user")
    assert result["orders"]
    assert all(row["order_id"] != "ORD-OTHER-0001" for row in result["orders"])
