"""Monthly income tax: opening losses, paid DARFs and type corrections.

Three new tables, so no existing row changes. Amounts use the same
SafeDecimal column type as the rest of the schema.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from investtrack.storage.db import SafeDecimal

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _user_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["user_id"], ["users.id"], name=f"fk_{table}_user_id", ondelete="CASCADE"
    )


def upgrade() -> None:
    op.create_table(
        "tax_settings",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("start_month", sa.Date(), nullable=False),
        sa.Column("comum_loss", SafeDecimal(), nullable=False),
        sa.Column("fii_loss", SafeDecimal(), nullable=False),
        _user_fk("tax_settings"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "darf_payments",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=False),
        sa.Column("amount", SafeDecimal(), nullable=False),
        _user_fk("darf_payments"),
        sa.PrimaryKeyConstraint("user_id", "month"),
    )
    op.create_index("ix_darf_payments_user_id", "darf_payments", ["user_id"])
    op.create_table(
        "asset_type_overrides",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("ticker", sa.String(length=12), nullable=False),
        sa.Column(
            "tax_class",
            sa.Enum(
                "STOCK",
                "ETF",
                "BDR",
                "FII",
                "FIXED_INCOME_ETF",
                name="taxclass",
                native_enum=False,
                length=20,
            ),
            nullable=False,
        ),
        _user_fk("asset_type_overrides"),
        sa.PrimaryKeyConstraint("user_id", "ticker"),
    )
    op.create_index("ix_asset_type_overrides_user_id", "asset_type_overrides", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_asset_type_overrides_user_id", table_name="asset_type_overrides")
    op.drop_table("asset_type_overrides")
    op.drop_index("ix_darf_payments_user_id", table_name="darf_payments")
    op.drop_table("darf_payments")
    op.drop_table("tax_settings")
