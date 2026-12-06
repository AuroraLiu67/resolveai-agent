"""Commerce and evaluation data models."""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("customers", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("display_name", sa.String(100), nullable=False))
    op.create_table("products", sa.Column("sku", sa.String(40), primary_key=True),
                    sa.Column("name", sa.String(150), nullable=False),
                    sa.Column("category", sa.String(50), nullable=False),
                    sa.Column("price", sa.Numeric(12, 2), nullable=False))
    op.create_table("orders", sa.Column("id", sa.String(40), primary_key=True),
                    sa.Column("user_id", sa.String(36), sa.ForeignKey("customers.id"), nullable=False),
                    sa.Column("status", sa.String(30), nullable=False),
                    sa.Column("ordered_at", sa.Date(), nullable=False),
                    sa.Column("delivered_at", sa.Date()),
                    sa.Column("shipping_fee", sa.Numeric(12, 2), nullable=False))
    op.create_table("order_items", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("order_id", sa.String(40), sa.ForeignKey("orders.id"), nullable=False),
                    sa.Column("sku", sa.String(40), sa.ForeignKey("products.sku"), nullable=False),
                    sa.Column("quantity", sa.Integer(), nullable=False),
                    sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
                    sa.Column("discount", sa.Numeric(12, 2), nullable=False),
                    sa.Column("tax", sa.Numeric(12, 2), nullable=False))
    op.create_table("shipments", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("order_id", sa.String(40), sa.ForeignKey("orders.id"), unique=True),
                    sa.Column("tracking_number", sa.String(80), unique=True, nullable=False),
                    sa.Column("status", sa.String(30), nullable=False),
                    sa.Column("estimated_delivery", sa.Date(), nullable=False))
    op.create_table("return_policies", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("version", sa.String(30), nullable=False),
                    sa.Column("category", sa.String(50), nullable=False),
                    sa.Column("return_days", sa.Integer(), nullable=False),
                    sa.Column("returnable", sa.Boolean(), nullable=False),
                    sa.Column("effective_from", sa.Date(), nullable=False),
                    sa.Column("text", sa.String(1000), nullable=False))
    op.create_table("evaluation_results", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("suite_version", sa.String(40), nullable=False),
                    sa.Column("metrics", sa.JSON(), nullable=False),
                    sa.Column("created_at", sa.DateTime(), nullable=False))


def downgrade():
    for table in ("evaluation_results", "return_policies", "shipments", "order_items",
                  "orders", "products", "customers"):
        op.drop_table(table)
