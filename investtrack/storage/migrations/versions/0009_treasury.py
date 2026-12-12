"""Tesouro Direto: the daily prices, the purchases and their sales.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import investtrack.storage.db

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

Money = investtrack.storage.db.SafeDecimal


def upgrade() -> None:
    op.create_table(
        "treasury_prices",
        sa.Column("kind", sa.String(length=15), nullable=False),
        sa.Column("maturity", sa.Date(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("rate_buy", Money(), nullable=True),
        sa.Column("rate_sell", Money(), nullable=True),
        sa.Column("pu_buy", Money(), nullable=True),
        sa.Column("pu_sell", Money(), nullable=True),
        sa.PrimaryKeyConstraint("kind", "maturity", "date"),
    )
    op.create_index("ix_treasury_prices_date", "treasury_prices", ["date"])
    op.create_table(
        "treasury",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("wallet_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=15), nullable=False),
        sa.Column("maturity", sa.Date(), nullable=False),
        sa.Column("start", sa.Date(), nullable=False),
        sa.Column("quantity", Money(), nullable=False),
        sa.Column("unit_price", Money(), nullable=False),
        sa.Column("rate", Money(), nullable=True),
        sa.Column("broker_cnpj", sa.String(length=14), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_treasury_user_id"),
        sa.ForeignKeyConstraint(["wallet_id"], ["wallets.id"], name="fk_treasury_wallet_id"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_treasury_user_id", "treasury", ["user_id"])
    op.create_index("ix_treasury_wallet_id", "treasury", ["wallet_id"])
    op.create_table(
        "treasury_sales",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("treasury_id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("quantity", Money(), nullable=False),
        sa.Column("unit_price", Money(), nullable=False),
        sa.ForeignKeyConstraint(
            ["treasury_id"],
            ["treasury.id"],
            name="fk_treasury_sales_treasury_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_treasury_sales_treasury_id", "treasury_sales", ["treasury_id"])


def downgrade() -> None:
    op.drop_index("ix_treasury_sales_treasury_id", table_name="treasury_sales")
    op.drop_table("treasury_sales")
    op.drop_index("ix_treasury_wallet_id", table_name="treasury")
    op.drop_index("ix_treasury_user_id", table_name="treasury")
    op.drop_table("treasury")
    op.drop_index("ix_treasury_prices_date", table_name="treasury_prices")
    op.drop_table("treasury_prices")
