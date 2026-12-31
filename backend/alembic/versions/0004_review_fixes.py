"""accepted issues, comparison snapshots and revocable sessions"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "documents", sa.Column("restarts", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "invoices",
        sa.Column(
            "accepted_issues",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
    )
    op.add_column(
        "reconciliation_items",
        sa.Column("left_values", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "reconciliation_items",
        sa.Column("right_values", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "reconciliation_items",
        sa.Column(
            "not_compared",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
    )
    op.create_index(
        op.f("ix_reconciliation_items_left_invoice_id"),
        "reconciliation_items",
        ["left_invoice_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_reconciliation_items_right_invoice_id"),
        "reconciliation_items",
        ["right_invoice_id"],
        unique=False,
    )
    op.drop_constraint(
        op.f("reconciliation_items_left_invoice_id_fkey"),
        "reconciliation_items",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("reconciliation_items_right_invoice_id_fkey"),
        "reconciliation_items",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "reconciliation_items_right_invoice_id_fkey",
        "reconciliation_items",
        "invoices",
        ["right_invoice_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "reconciliation_items_left_invoice_id_fkey",
        "reconciliation_items",
        "invoices",
        ["left_invoice_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column(
        "users", sa.Column("session_version", sa.Integer(), server_default="1", nullable=False)
    )
    op.add_column(
        "validation_issues",
        sa.Column("key", sa.String(length=16), server_default="", nullable=False),
    )
    op.add_column(
        "validation_issues",
        sa.Column("accepted", sa.Boolean(), server_default="false", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("validation_issues", "accepted")
    op.drop_column("validation_issues", "key")
    op.drop_column("users", "session_version")
    op.drop_constraint(
        "reconciliation_items_left_invoice_id_fkey", "reconciliation_items", type_="foreignkey"
    )
    op.drop_constraint(
        "reconciliation_items_right_invoice_id_fkey", "reconciliation_items", type_="foreignkey"
    )
    op.create_foreign_key(
        op.f("reconciliation_items_right_invoice_id_fkey"),
        "reconciliation_items",
        "invoices",
        ["right_invoice_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        op.f("reconciliation_items_left_invoice_id_fkey"),
        "reconciliation_items",
        "invoices",
        ["left_invoice_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_index(
        op.f("ix_reconciliation_items_right_invoice_id"), table_name="reconciliation_items"
    )
    op.drop_index(
        op.f("ix_reconciliation_items_left_invoice_id"), table_name="reconciliation_items"
    )
    op.drop_column("reconciliation_items", "not_compared")
    op.drop_column("reconciliation_items", "right_values")
    op.drop_column("reconciliation_items", "left_values")
    op.drop_column("invoices", "accepted_issues")
    op.drop_column("documents", "restarts")
