"""Add film.streaming_available

Revision ID: 001_streaming_available
Revises:
Create Date: 2026-05-07
"""
from alembic import op
import sqlalchemy as sa


revision = "001_streaming_available"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "film",
        sa.Column(
            "streaming_available",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    # Mark a deterministic ~25% slice as streamable so demo queries return results.
    op.execute("UPDATE film SET streaming_available = TRUE WHERE film_id % 4 = 0")


def downgrade() -> None:
    op.drop_column("film", "streaming_available")
