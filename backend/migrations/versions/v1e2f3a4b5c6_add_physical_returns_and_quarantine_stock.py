"""add physical returns tables and quarantine/damaged stock balances

Revision ID: v1e2f3a4b5c6
Revises: u0d1e2f3a4b5
Create Date: 2026-12-16 23:55:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "v1e2f3a4b5c6"
down_revision = "u0d1e2f3a4b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "stock_balances",
        sa.Column("quarantine_quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
    )
    op.add_column(
        "stock_balances",
        sa.Column("damaged_quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
    )
    op.create_check_constraint(
        "chk_stock_balances_quarantine_non_negative",
        "stock_balances",
        "quarantine_quantity >= 0",
    )
    op.create_check_constraint(
        "chk_stock_balances_damaged_non_negative",
        "stock_balances",
        "damaged_quantity >= 0",
    )

    op.create_table(
        "return_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("return_number", sa.String(50), nullable=False, unique=True),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("invoices.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("distributor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("distributors.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("receiving_warehouse_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("credit_note_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("credit_notes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("requested_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("approved_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=True, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('pending', 'partially_received', 'received', 'inspected', 'approved', 'rejected', 'cancelled')",
            name="chk_return_request_status",
        ),
    )
    op.create_index("ix_return_requests_return_number", "return_requests", ["return_number"])
    op.create_index("ix_return_requests_invoice_id", "return_requests", ["invoice_id"])
    op.create_index("ix_return_requests_status", "return_requests", ["status"])

    op.create_table(
        "return_request_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("return_request_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("return_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("invoice_line_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("invoice_lines.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("batches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("original_batch_number", sa.String(100), nullable=True),
        sa.Column("requested_package_quantity", sa.Numeric(14, 4), nullable=False),
        sa.Column("requested_quantity", sa.Numeric(14, 4), nullable=False),
        sa.Column("base_unit", sa.String(50), nullable=False, server_default="unit"),
        sa.Column("unit_price", sa.Numeric(12, 4), nullable=False, server_default="0.0000"),
        sa.Column("received_quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
        sa.Column("saleable_quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
        sa.Column("quarantine_quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
        sa.Column("damaged_quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
        sa.Column("credited_quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
        sa.Column("reason", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("requested_package_quantity > 0", name="chk_return_req_line_pkg_pos"),
        sa.CheckConstraint("requested_quantity > 0", name="chk_return_req_line_qty_pos"),
        sa.CheckConstraint("received_quantity >= 0", name="chk_return_req_line_recv_nonneg"),
        sa.CheckConstraint("received_quantity <= requested_quantity", name="chk_return_req_line_recv_le_req"),
        sa.CheckConstraint("saleable_quantity >= 0", name="chk_return_req_line_sale_nonneg"),
        sa.CheckConstraint("quarantine_quantity >= 0", name="chk_return_req_line_quar_nonneg"),
        sa.CheckConstraint("damaged_quantity >= 0", name="chk_return_req_line_dmg_nonneg"),
    )
    op.create_index("ix_return_request_lines_req_id", "return_request_lines", ["return_request_id"])

    op.create_table(
        "return_receipts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("receipt_number", sa.String(50), nullable=False, unique=True),
        sa.Column("return_request_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("return_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("warehouse_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("received_date", sa.Date(), nullable=False),
        sa.Column("received_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=True, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_return_receipts_req_id", "return_receipts", ["return_request_id"])

    op.create_table(
        "return_receipt_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("receipt_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("return_receipts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("return_request_line_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("return_request_lines.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("batches.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("received_package_quantity", sa.Numeric(14, 4), nullable=False),
        sa.Column("received_quantity", sa.Numeric(14, 4), nullable=False),
        sa.Column("base_unit", sa.String(50), nullable=False, server_default="unit"),
        sa.Column("inspection_status", sa.String(30), nullable=False, server_default="quarantine"),
        sa.Column("saleable_quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
        sa.Column("quarantine_quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
        sa.Column("damaged_quantity", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
        sa.Column("inspected_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("inspected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("inspection_notes", sa.Text(), nullable=True),
        sa.Column("receipt_movement_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("stock_movements.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("disposition_movement_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("stock_movements.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("received_package_quantity > 0", name="chk_ret_rcpt_line_pkg_pos"),
        sa.CheckConstraint("received_quantity > 0", name="chk_ret_rcpt_line_qty_pos"),
        sa.CheckConstraint(
            "inspection_status IN ('pending_inspection', 'quarantine', 'saleable', 'damaged', 'partial')",
            name="chk_ret_rcpt_line_insp_status",
        ),
        sa.CheckConstraint("saleable_quantity >= 0", name="chk_ret_rcpt_line_sale_nonneg"),
        sa.CheckConstraint("quarantine_quantity >= 0", name="chk_ret_rcpt_line_quar_nonneg"),
        sa.CheckConstraint("damaged_quantity >= 0", name="chk_ret_rcpt_line_dmg_nonneg"),
    )
    op.create_index("ix_return_receipt_lines_rcpt_id", "return_receipt_lines", ["receipt_id"])


def downgrade() -> None:
    op.drop_table("return_receipt_lines")
    op.drop_table("return_receipts")
    op.drop_table("return_request_lines")
    op.drop_table("return_requests")
    op.drop_constraint("chk_stock_balances_damaged_non_negative", "stock_balances", type_="check")
    op.drop_constraint("chk_stock_balances_quarantine_non_negative", "stock_balances", type_="check")
    op.drop_column("stock_balances", "damaged_quantity")
    op.drop_column("stock_balances", "quarantine_quantity")
