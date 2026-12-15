"""Make distributor_id nullable on invoices and cash_receipts with HCO XOR constraint

Revision ID: p5e6f7a8b9c0
Revises: p4d5e6f7a8b9
Create Date: 2026-12-14 23:35:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "p5e6f7a8b9c0"
down_revision = "p4d5e6f7a8b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Normalize any legacy invoice rows that carried both distributor_id and hco_id
    op.execute(
        "UPDATE invoices SET hco_id = NULL WHERE distributor_id IS NOT NULL AND hco_id IS NOT NULL"
    )
    op.alter_column("invoices", "distributor_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.create_check_constraint(
        "chk_invoices_exactly_one_counterparty",
        "invoices",
        "(distributor_id IS NOT NULL AND hco_id IS NULL) OR (distributor_id IS NULL AND hco_id IS NOT NULL)",
    )

    op.alter_column("cash_receipts", "distributor_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.add_column(
        "cash_receipts",
        sa.Column(
            "hco_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("hcos.id", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.create_index("ix_cash_receipts_hco_id", "cash_receipts", ["hco_id"])
    op.create_check_constraint(
        "chk_cash_receipts_exactly_one_counterparty",
        "cash_receipts",
        "(distributor_id IS NOT NULL AND hco_id IS NULL) OR (distributor_id IS NULL AND hco_id IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("chk_cash_receipts_exactly_one_counterparty", "cash_receipts", type_="check")
    op.drop_index("ix_cash_receipts_hco_id", table_name="cash_receipts")
    op.drop_column("cash_receipts", "hco_id")
    op.alter_column("cash_receipts", "distributor_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)

    op.drop_constraint("chk_invoices_exactly_one_counterparty", "invoices", type_="check")
    op.alter_column("invoices", "distributor_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)