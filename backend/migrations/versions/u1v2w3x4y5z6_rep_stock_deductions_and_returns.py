"""Add rep_stock_deductions, rep_stock_balances quarantine/damaged, and rep return receipts.

Revision ID: u1v2w3x4y5z6
Revises: t0u1v2w3x4y5
Create Date: 2026-12-23 00:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "u1v2w3x4y5z6"
down_revision: Union[str, Sequence[str], None] = "t0u1v2w3x4y5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "rep_stock_balances",
        sa.Column("quarantine_quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
    )
    op.add_column(
        "rep_stock_balances",
        sa.Column("damaged_quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
    )
    op.create_check_constraint(
        "chk_rep_stock_balances_quar_non_negative",
        "rep_stock_balances",
        "quarantine_quantity >= 0",
    )
    op.create_check_constraint(
        "chk_rep_stock_balances_dmg_non_negative",
        "rep_stock_balances",
        "damaged_quantity >= 0",
    )
    op.create_check_constraint(
        "chk_rep_stock_balances_quar_integer",
        "rep_stock_balances",
        "quarantine_quantity = trunc(quarantine_quantity)",
    )
    op.create_check_constraint(
        "chk_rep_stock_balances_dmg_integer",
        "rep_stock_balances",
        "damaged_quantity = trunc(damaged_quantity)",
    )

    op.create_table(
        "rep_stock_deductions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("ocr_document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("invoice_documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rep_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("batches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 4), nullable=False),
        sa.Column("base_unit", sa.String(50), nullable=False, server_default="unit"),
        sa.Column("reference_number", sa.String(100), nullable=True),
        sa.Column("is_reversed", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reversed_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reversal_reference", sa.String(100), nullable=True),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("quantity > 0", name="chk_rep_stock_deductions_qty_positive"),
    )
    op.create_index("ix_rep_stock_deductions_invoice_id", "rep_stock_deductions", ["invoice_id"])
    op.create_index("ix_rep_stock_deductions_ocr_document_id", "rep_stock_deductions", ["ocr_document_id"])
    op.create_index("ix_rep_stock_deductions_rep_id", "rep_stock_deductions", ["rep_id"])
    op.create_index("ix_rep_stock_deductions_product_id", "rep_stock_deductions", ["product_id"])
    op.create_index("ix_rep_stock_deductions_batch_id", "rep_stock_deductions", ["batch_id"])
    op.create_index("ix_rep_stock_deductions_reference_number", "rep_stock_deductions", ["reference_number"])

    op.alter_column("return_receipts", "warehouse_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.add_column(
        "return_receipts",
        sa.Column("rep_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
    )
    op.create_index("ix_return_receipts_rep_id", "return_receipts", ["rep_id"])


def downgrade() -> None:
    op.drop_index("ix_return_receipts_rep_id", table_name="return_receipts")
    op.drop_column("return_receipts", "rep_id")
    op.alter_column("return_receipts", "warehouse_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)

    op.drop_index("ix_rep_stock_deductions_reference_number", table_name="rep_stock_deductions")
    op.drop_index("ix_rep_stock_deductions_batch_id", table_name="rep_stock_deductions")
    op.drop_index("ix_rep_stock_deductions_product_id", table_name="rep_stock_deductions")
    op.drop_index("ix_rep_stock_deductions_rep_id", table_name="rep_stock_deductions")
    op.drop_index("ix_rep_stock_deductions_ocr_document_id", table_name="rep_stock_deductions")
    op.drop_index("ix_rep_stock_deductions_invoice_id", table_name="rep_stock_deductions")
    op.drop_table("rep_stock_deductions")

    op.drop_constraint("chk_rep_stock_balances_dmg_integer", "rep_stock_balances", type_="check")
    op.drop_constraint("chk_rep_stock_balances_quar_integer", "rep_stock_balances", type_="check")
    op.drop_constraint("chk_rep_stock_balances_dmg_non_negative", "rep_stock_balances", type_="check")
    op.drop_constraint("chk_rep_stock_balances_quar_non_negative", "rep_stock_balances", type_="check")
    op.drop_column("rep_stock_balances", "damaged_quantity")
    op.drop_column("rep_stock_balances", "quarantine_quantity")
