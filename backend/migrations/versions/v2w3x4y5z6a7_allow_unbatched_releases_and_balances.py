"""Allow unbatched (batch_id IS NULL) stock releases, BUM/rep balances, and deductions.

Revision ID: v2w3x4y5z6a7
Revises: u1v2w3x4y5z6
Create Date: 2026-12-23 02:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "v2w3x4y5z6a7"
down_revision: Union[str, Sequence[str], None] = "u1v2w3x4y5z6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("bum_stock_balances", "batch_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.alter_column("rep_stock_balances", "batch_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.alter_column("stock_releases", "batch_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.alter_column("rep_stock_deductions", "batch_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)

    op.drop_index("uq_bum_stock_balance_bum_prod_batch", table_name="bum_stock_balances")
    op.create_index(
        "uq_bum_stock_balance_bum_prod_batch",
        "bum_stock_balances",
        ["bum_id", "product_id", "batch_id"],
        unique=True,
        postgresql_where=sa.text("batch_id IS NOT NULL"),
    )
    op.create_index(
        "uq_bum_stock_balance_bum_prod_unbatched",
        "bum_stock_balances",
        ["bum_id", "product_id"],
        unique=True,
        postgresql_where=sa.text("batch_id IS NULL"),
    )

    op.drop_index("uq_rep_stock_balance_rep_prod_batch", table_name="rep_stock_balances")
    op.create_index(
        "uq_rep_stock_balance_rep_prod_batch",
        "rep_stock_balances",
        ["rep_id", "product_id", "batch_id"],
        unique=True,
        postgresql_where=sa.text("batch_id IS NOT NULL"),
    )
    op.create_index(
        "uq_rep_stock_balance_rep_prod_unbatched",
        "rep_stock_balances",
        ["rep_id", "product_id"],
        unique=True,
        postgresql_where=sa.text("batch_id IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_rep_stock_balance_rep_prod_unbatched", table_name="rep_stock_balances")
    op.drop_index("uq_rep_stock_balance_rep_prod_batch", table_name="rep_stock_balances")
    op.create_index(
        "uq_rep_stock_balance_rep_prod_batch",
        "rep_stock_balances",
        ["rep_id", "product_id", "batch_id"],
        unique=True,
    )

    op.drop_index("uq_bum_stock_balance_bum_prod_unbatched", table_name="bum_stock_balances")
    op.drop_index("uq_bum_stock_balance_bum_prod_batch", table_name="bum_stock_balances")
    op.create_index(
        "uq_bum_stock_balance_bum_prod_batch",
        "bum_stock_balances",
        ["bum_id", "product_id", "batch_id"],
        unique=True,
    )

    op.alter_column("rep_stock_deductions", "batch_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)
    op.alter_column("stock_releases", "batch_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)
    op.alter_column("rep_stock_balances", "batch_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)
    op.alter_column("bum_stock_balances", "batch_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)
