"""Create streaming_subscription and seed one row

Revision ID: 002_streaming_subscription
Revises: 001_streaming_available
Create Date: 2026-05-07
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "002_streaming_subscription"
down_revision = "001_streaming_available"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TYPE subscription_status AS ENUM ('active', 'paused', 'cancelled', 'past_due')"
    )

    op.create_table(
        "streaming_subscription",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "customer_id",
            sa.Integer(),
            sa.ForeignKey("customer.customer_id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("plan_name", sa.Text(), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(
                "active", "paused", "cancelled", "past_due",
                name="subscription_status",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("auto_renew", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "ix_streaming_subscription_status",
        "streaming_subscription",
        ["status"],
    )

    op.execute(
        """
        INSERT INTO streaming_subscription
            (customer_id, plan_name, status, start_date, end_date, auto_renew)
        VALUES
            (1, 'Standard',  'active',    DATE '2026-01-15', NULL,                TRUE),
            (2, 'Premium',   'active',    DATE '2025-11-02', NULL,                TRUE),
            (3, 'Standard',  'past_due',  DATE '2025-09-10', NULL,                TRUE),
            (4, 'Basic',     'cancelled', DATE '2025-06-01', DATE '2026-02-01',   FALSE)
        ON CONFLICT (customer_id) DO NOTHING
        """
    )


def downgrade() -> None:
    op.drop_index("ix_streaming_subscription_status", table_name="streaming_subscription")
    op.drop_table("streaming_subscription")
    op.execute("DROP TYPE IF EXISTS subscription_status")
