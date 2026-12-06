"""Generate the full synthetic development dataset required by the project spec."""
from __future__ import annotations

import argparse
import random
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.resolveai.persistence import (
    CustomerRow,
    OrderItemRow,
    OrderRow,
    Persistence,
    ProductRow,
    ReturnPolicyRow,
    ShipmentRow,
)

CATEGORIES = ("electronics", "apparel", "home", "beauty", "final_sale")


def seed(database_url: str, customers: int = 5_000, products: int = 2_000,
         orders: int = 20_000, items: int = 30_000) -> dict[str, int]:
    rng = random.Random(20271117)
    db = Persistence(database_url)
    db.create_schema()
    today = date.today()
    with Session(db.engine) as session, session.begin():
        if session.scalar(select(func.count()).select_from(CustomerRow)):
            raise RuntimeError("Database already contains synthetic customers")
        session.add_all(CustomerRow(id=f"CUS-{i:05d}", display_name=f"Synthetic Customer {i}")
                        for i in range(customers))
        session.add_all(ProductRow(sku=f"SKU-{i:05d}", name=f"Synthetic Product {i}",
                                   category=CATEGORIES[i % len(CATEGORIES)],
                                   price=Decimal(f"{5 + (i % 495)}.99"))
                        for i in range(products))
        session.add_all(ReturnPolicyRow(id=f"POL-{i:03d}", version=f"2027.{i // 5 + 1}",
                                        category=CATEGORIES[i % 5],
                                        return_days=0 if i % 5 == 4 else (14, 30, 45)[i % 3],
                                        returnable=i % 5 != 4,
                                        effective_from=today - timedelta(days=365 - i * 10),
                                        text=f"Synthetic versioned policy {i}") for i in range(25))
        session.flush()
        order_rows, shipment_rows = [], []
        for i in range(orders):
            ordered = today - timedelta(days=rng.randrange(1, 180))
            delivered = ordered + timedelta(days=rng.randrange(2, 9)) if i % 5 != 0 else None
            oid = f"ORD-SYN-{i:06d}"
            order_rows.append(OrderRow(id=oid, user_id=f"CUS-{i % customers:05d}",
                                       status="delivered" if delivered else "shipped",
                                       ordered_at=ordered, delivered_at=delivered,
                                       shipping_fee=Decimal("5.99")))
            shipment_rows.append(ShipmentRow(id=str(uuid4()), order_id=oid,
                                             tracking_number=f"SYNTRACK{i:08d}",
                                             status="delivered" if delivered else "in_transit",
                                             estimated_delivery=ordered + timedelta(days=7)))
        session.add_all(order_rows)
        session.add_all(shipment_rows)
        session.flush()
        session.add_all(OrderItemRow(id=str(uuid4()), order_id=f"ORD-SYN-{i % orders:06d}",
                                     sku=f"SKU-{i % products:05d}", quantity=1,
                                     unit_price=Decimal(f"{5 + (i % 495)}.99"),
                                     discount=Decimal(f"{i % 10}.00"),
                                     tax=Decimal(f"{i % 7}.25")) for i in range(items))
    return {"customers": customers, "products": products, "orders": orders,
            "order_items": items, "policies": 25, "shipments": orders}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--database-url", default="sqlite:///./resolveai-synthetic.db")
    args = parser.parse_args()
    print(seed(args.database_url))
