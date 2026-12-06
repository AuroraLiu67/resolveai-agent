"""Standalone MCP transport for ResolveAI's trusted business tools.

Run on Python 3.11+ with: `python -m src.resolveai.mcp_server`.
The authenticated user is injected by the server environment for this local demo; it is never a
model-controlled tool argument. Production should derive it from verified transport credentials.
"""
from __future__ import annotations

import os

from mcp.server.fastmcp import FastMCP

from .domain import Store
from .tools import ToolRegistry

store = Store.demo()
registry = ToolRegistry(store)
mcp = FastMCP("ResolveAI Tools")


def trusted_user_id() -> str:
    return os.getenv("RESOLVEAI_USER_ID", "demo-user")


@mcp.tool()
def get_customer() -> dict:
    """Return the authenticated customer's minimum profile; never accepts a user ID."""
    return registry.call("get_customer", {}, trusted_user_id())


@mcp.tool()
def search_orders() -> dict:
    """List only orders owned by the authenticated customer."""
    return registry.call("search_orders", {}, trusted_user_id())


@mcp.tool()
def get_order_details(order_id: str) -> dict:
    """Read an owned order's status and items."""
    return registry.call("get_order_details", {"order_id": order_id}, trusted_user_id())


@mcp.tool()
def track_shipment(order_id: str) -> dict:
    """Return shipment status and whether delivery is late."""
    return registry.call("track_shipment", {"order_id": order_id}, trusted_user_id())


@mcp.tool()
def search_policy(order_id: str) -> dict:
    """Return the versioned return policy applicable to an owned order."""
    return registry.call("search_policy", {"order_id": order_id}, trusted_user_id())


@mcp.tool()
def check_return_eligibility(order_id: str, sku: str, quantity: int = 1) -> dict:
    """Evaluate return eligibility using deterministic rules."""
    return registry.call("check_return_eligibility",
                         {"order_id": order_id, "sku": sku, "quantity": quantity},
                         trusted_user_id())


@mcp.tool()
def calculate_refund(order_id: str, sku: str, quantity: int = 1) -> dict:
    """Calculate a proposed amount; this never creates or executes a refund."""
    return registry.call("calculate_refund",
                         {"order_id": order_id, "sku": sku, "quantity": quantity},
                         trusted_user_id())


@mcp.tool()
def prepare_refund(order_id: str, sku: str, quantity: int = 1) -> dict:
    """Create an idempotent refund proposal only; never moves money."""
    return registry.call("prepare_refund",
                         {"order_id": order_id, "sku": sku, "quantity": quantity},
                         trusted_user_id())


@mcp.tool()
def create_support_ticket(order_id: str, reason: str, idempotency_key: str) -> dict:
    """Create an idempotent human-support ticket for an owned order."""
    return registry.call("create_support_ticket",
                         {"order_id": order_id, "reason": reason,
                          "idempotency_key": idempotency_key}, trusted_user_id())


@mcp.tool()
def request_human_approval(order_id: str, reason: str,
                           idempotency_key: str, amount: str | None = None) -> dict:
    """Create a pending approval request; this tool cannot approve it."""
    return registry.call("request_human_approval",
                         {"order_id": order_id, "reason": reason, "amount": amount,
                          "idempotency_key": idempotency_key}, trusted_user_id())


if __name__ == "__main__":
    mcp.run()
