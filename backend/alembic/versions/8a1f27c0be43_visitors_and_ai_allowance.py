"""Visitors and AI allowance

Revision ID: 8a1f27c0be43
Revises: 4c4f9fd5caf5
Create Date: 2026-12-22 12:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "8a1f27c0be43"
down_revision: str | Sequence[str] | None = "4c4f9fd5caf5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_usage",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("neurons", sa.Double(), nullable=False),
        sa.PrimaryKeyConstraint("day"),
    )
    # Orders from before visitors existed get an id nobody has.
    op.add_column(
        "orders",
        sa.Column(
            "visitor", sa.Uuid(), nullable=False, server_default=sa.text("gen_random_uuid()")
        ),
    )
    op.alter_column("orders", "visitor", server_default=None)
    op.create_index(op.f("ix_orders_visitor"), "orders", ["visitor"])
    op.create_index(op.f("ix_orders_received_at"), "orders", ["received_at"])
    op.drop_index(op.f("ix_extraction_runs_created_at"), table_name="extraction_runs")
    op.drop_column("extraction_runs", "cost_usd")
    op.add_column(
        "extraction_runs",
        sa.Column("neurons", sa.Double(), nullable=False, server_default="0"),
    )
    op.alter_column("extraction_runs", "neurons", server_default=None)


def downgrade() -> None:
    op.drop_column("extraction_runs", "neurons")
    op.add_column(
        "extraction_runs",
        sa.Column("cost_usd", sa.Double(), nullable=False, server_default="0"),
    )
    op.alter_column("extraction_runs", "cost_usd", server_default=None)
    op.create_index(op.f("ix_extraction_runs_created_at"), "extraction_runs", ["created_at"])
    op.drop_index(op.f("ix_orders_received_at"), table_name="orders")
    op.drop_index(op.f("ix_orders_visitor"), table_name="orders")
    op.drop_column("orders", "visitor")
    op.drop_table("ai_usage")
