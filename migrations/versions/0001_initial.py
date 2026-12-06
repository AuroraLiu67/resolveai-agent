"""Initial durable agent state tables."""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("conversations", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("user_id", sa.String(80), nullable=False),
                    sa.Column("run_ids", sa.JSON(), nullable=False),
                    sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_conversations_user_id", "conversations", ["user_id"])
    op.create_table("agent_runs", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("conversation_id", sa.String(36), nullable=False),
                    sa.Column("user_id", sa.String(80), nullable=False),
                    sa.Column("status", sa.String(40), nullable=False),
                    sa.Column("state", sa.JSON(), nullable=False),
                    sa.Column("updated_at", sa.DateTime(), nullable=False))
    op.create_index("ix_agent_runs_conversation_id", "agent_runs", ["conversation_id"])
    op.create_index("ix_agent_runs_user_id", "agent_runs", ["user_id"])
    op.create_index("ix_agent_runs_status", "agent_runs", ["status"])
    op.create_table("idempotent_writes", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("kind", sa.String(30), nullable=False),
                    sa.Column("idempotency_key", sa.String(160), nullable=False),
                    sa.Column("payload", sa.JSON(), nullable=False),
                    sa.Column("created_at", sa.DateTime(), nullable=False),
                    sa.UniqueConstraint("kind", "idempotency_key"))
    op.create_index("ix_idempotent_writes_kind", "idempotent_writes", ["kind"])
    op.create_table("agent_steps", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("run_id", sa.String(36), nullable=False),
                    sa.Column("node", sa.String(100), nullable=False),
                    sa.Column("data", sa.JSON(), nullable=False),
                    sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_agent_steps_run_id", "agent_steps", ["run_id"])


def downgrade():
    op.drop_table("agent_steps")
    op.drop_table("idempotent_writes")
    op.drop_table("agent_runs")
    op.drop_table("conversations")
