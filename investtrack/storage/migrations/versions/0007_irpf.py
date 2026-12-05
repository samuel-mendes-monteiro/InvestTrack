"""Annual IRPF report: issuers' CNPJs and when each ticker's events began.

One new table and four new columns. The only one that is not nullable is
event_sync.first_synced_at: rows that already exist take their synced_at,
the only sync date we know for them.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Plain ALTER TABLE for the nullable columns: assets and fixed_income are
    # referenced by other tables, and a batch rebuild would drop and recreate
    # them (which SQLite refuses with foreign keys on).
    op.add_column("assets", sa.Column("cnpj", sa.String(length=14), nullable=True))
    op.add_column("assets", sa.Column("cnpj_checked_on", sa.Date(), nullable=True))
    op.add_column("fixed_income", sa.Column("issuer_cnpj", sa.String(length=14), nullable=True))

    op.add_column(
        "event_sync", sa.Column("first_synced_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute("UPDATE event_sync SET first_synced_at = synced_at")
    with op.batch_alter_table("event_sync") as batch_op:
        batch_op.alter_column(
            "first_synced_at", existing_type=sa.DateTime(timezone=True), nullable=False
        )

    op.create_table(
        "cnpj_overrides",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("ticker", sa.String(length=12), nullable=False),
        sa.Column("cnpj", sa.String(length=14), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_cnpj_overrides_user_id", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", "ticker"),
    )
    op.create_index("ix_cnpj_overrides_user_id", "cnpj_overrides", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_cnpj_overrides_user_id", table_name="cnpj_overrides")
    op.drop_table("cnpj_overrides")
    op.drop_column("event_sync", "first_synced_at")
    op.drop_column("fixed_income", "issuer_cnpj")
    op.drop_column("assets", "cnpj_checked_on")
    op.drop_column("assets", "cnpj")
