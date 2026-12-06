from __future__ import annotations

import os
from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    create_engine,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


class ConversationRow(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(80), index=True)
    run_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AgentRunRow(Base):
    __tablename__ = "agent_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(36), index=True)
    user_id: Mapped[str] = mapped_column(String(80), index=True)
    status: Mapped[str] = mapped_column(String(40), index=True)
    state: Mapped[dict[str, Any]] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow,
                                                  onupdate=datetime.utcnow)


class IdempotentWriteRow(Base):
    __tablename__ = "idempotent_writes"
    __table_args__ = (UniqueConstraint("kind", "idempotency_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(160))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class TraceRow(Base):
    __tablename__ = "agent_steps"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    run_id: Mapped[str] = mapped_column(String(36), index=True)
    node: Mapped[str] = mapped_column(String(100))
    data: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class CustomerRow(Base):
    __tablename__ = "customers"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(100))


class ProductRow(Base):
    __tablename__ = "products"
    sku: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    category: Mapped[str] = mapped_column(String(50), index=True)
    price: Mapped[Any] = mapped_column(Numeric(12, 2))


class OrderRow(Base):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), index=True)
    ordered_at: Mapped[Any] = mapped_column(Date)
    delivered_at: Mapped[Any] = mapped_column(Date, nullable=True)
    shipping_fee: Mapped[Any] = mapped_column(Numeric(12, 2))


class OrderItemRow(Base):
    __tablename__ = "order_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    sku: Mapped[str] = mapped_column(ForeignKey("products.sku"), index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Any] = mapped_column(Numeric(12, 2))
    discount: Mapped[Any] = mapped_column(Numeric(12, 2))
    tax: Mapped[Any] = mapped_column(Numeric(12, 2))


class ShipmentRow(Base):
    __tablename__ = "shipments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), unique=True, index=True)
    tracking_number: Mapped[str] = mapped_column(String(80), unique=True)
    status: Mapped[str] = mapped_column(String(30), index=True)
    estimated_delivery: Mapped[Any] = mapped_column(Date)


class ReturnPolicyRow(Base):
    __tablename__ = "return_policies"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    version: Mapped[str] = mapped_column(String(30))
    category: Mapped[str] = mapped_column(String(50), index=True)
    return_days: Mapped[int] = mapped_column(Integer)
    returnable: Mapped[bool] = mapped_column(Boolean)
    effective_from: Mapped[Any] = mapped_column(Date)
    text: Mapped[str] = mapped_column(String(1000))


class EvaluationResultRow(Base):
    __tablename__ = "evaluation_results"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    suite_version: Mapped[str] = mapped_column(String(40), index=True)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Persistence:
    """SQLAlchemy persistence; DATABASE_URL can point to PostgreSQL in deployment."""

    def __init__(self, database_url: str | None = None):
        url = database_url or os.getenv("DATABASE_URL", "sqlite:///./resolveai.db")
        options: dict[str, Any] = {"future": True}
        if url == "sqlite://":
            options.update(connect_args={"check_same_thread": False}, poolclass=StaticPool)
        elif url.startswith("sqlite"):
            options.update(connect_args={"check_same_thread": False})
        self.engine = create_engine(url, **options)

    def create_schema(self) -> None:
        Base.metadata.create_all(self.engine)

    def create_conversation(self, conversation_id: str, user_id: str) -> dict[str, Any]:
        with Session(self.engine) as session, session.begin():
            row = ConversationRow(id=conversation_id, user_id=user_id, run_ids=[])
            session.add(row)
        return {"id": conversation_id, "user_id": user_id, "run_ids": []}

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        with Session(self.engine) as session:
            row = session.get(ConversationRow, conversation_id)
            return None if row is None else {"id": row.id, "user_id": row.user_id,
                                              "run_ids": list(row.run_ids)}

    def append_run(self, conversation_id: str, run_id: str) -> None:
        with Session(self.engine) as session, session.begin():
            row = session.get(ConversationRow, conversation_id)
            if row:
                row.run_ids = [*row.run_ids, run_id]

    def save_run(self, state: dict[str, Any]) -> None:
        with Session(self.engine) as session, session.begin():
            row = session.get(AgentRunRow, state["run_id"])
            if row is None:
                row = AgentRunRow(id=state["run_id"], conversation_id=state["conversation_id"],
                                  user_id=state["user_id"], status=state["status"], state=state)
                session.add(row)
            else:
                row.status, row.state = state["status"], state

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with Session(self.engine) as session:
            row = session.get(AgentRunRow, run_id)
            return None if row is None else dict(row.state)

    def create_once(self, kind: str, key: str,
                    payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        with Session(self.engine) as session, session.begin():
            existing = session.scalar(select(IdempotentWriteRow).where(
                IdempotentWriteRow.kind == kind,
                IdempotentWriteRow.idempotency_key == key,
            ))
            if existing:
                return {"id": existing.id, **existing.payload}, False
            record_id = str(uuid4())
            session.add(IdempotentWriteRow(id=record_id, kind=kind,
                                           idempotency_key=key, payload=payload))
            return {"id": record_id, **payload}, True

    def get_write(self, kind: str, record_id: str) -> dict[str, Any] | None:
        with Session(self.engine) as session:
            row = session.get(IdempotentWriteRow, record_id)
            if row is None or row.kind != kind:
                return None
            return {"id": row.id, **row.payload}

    def save_trace(self, trace: dict[str, Any]) -> None:
        with Session(self.engine) as session, session.begin():
            session.add(TraceRow(run_id=trace["run_id"], node=trace["node"], data=trace))
