"""track llm usage and summary chunks"""

import sqlalchemy as sa

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chunks", sa.Column("is_summary", sa.Boolean(), server_default="false", nullable=False)
    )
    op.add_column(
        "documents", sa.Column("llm_tokens", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "documents",
        sa.Column(
            "llm_cost_usd", sa.Numeric(precision=12, scale=6), server_default="0", nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_column("documents", "llm_cost_usd")
    op.drop_column("documents", "llm_tokens")
    op.drop_column("chunks", "is_summary")
