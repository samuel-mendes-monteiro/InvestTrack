"""Goal wallets: the wallets table and a wallet_id on the user's rows.

No backfill: wallet_id NULL means Geral, where every existing row already is.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import investtrack.storage.db

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

IN_A_WALLET = ("operations", "incomes", "fixed_income")


def upgrade() -> None:
    op.create_table(
        "wallets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("goal_amount", investtrack.storage.db.SafeDecimal(), nullable=True),
        sa.Column("goal_date", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_wallets_user_id", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_wallets_user_id", "wallets", ["user_id"])

    # Plain ALTER TABLE, no batch rebuild: fixed_income is referenced by
    # partial_redemptions, and with foreign keys on SQLite's DROP TABLE of
    # the old copy would delete its withdrawals (ON DELETE CASCADE).
    # inline_references writes the foreign key into the ADD COLUMN itself,
    # which both SQLite and PostgreSQL accept; a separate ADD CONSTRAINT
    # would be skipped on SQLite.
    for table in IN_A_WALLET:
        op.add_column(
            table,
            sa.Column("wallet_id", sa.Integer(), sa.ForeignKey("wallets.id"), nullable=True),
            inline_references=True,
        )
        op.create_index(f"ix_{table}_wallet_id", table, ["wallet_id"])


def downgrade() -> None:
    # Plain DROP COLUMN too, for the same reason: SQLite drops a column
    # whose only constraint is its own REFERENCES, and PostgreSQL drops the
    # foreign key with the column.
    for table in IN_A_WALLET:
        op.drop_index(f"ix_{table}_wallet_id", table_name=table)
        op.drop_column(table, "wallet_id")
    op.drop_index("ix_wallets_user_id", table_name="wallets")
    op.drop_table("wallets")
