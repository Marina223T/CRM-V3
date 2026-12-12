"""Unified canonical invoice schema refactor (additive + backfill)

Revision ID: n2b3c4d5e6f7
Revises: m1a2b3c4d5e6
Create Date: 2026-12-09 23:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "n2b3c4d5e6f7"
down_revision = "m1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1. Commercial Invoices (`invoices`) ───────────────────────────────────
    op.alter_column("invoices", "order_id", nullable=True)

    op.add_column("invoices", sa.Column("order_number", sa.String(100), nullable=True))
    op.add_column(
        "invoices",
        sa.Column("supplier_id", sa.String(64), nullable=False, server_default="NAVIGEN_PHARM"),
    )
    op.add_column(
        "invoices",
        sa.Column("supplier_name", sa.String(255), nullable=False, server_default="Navigen Pharm"),
    )
    op.add_column("invoices", sa.Column("supply_date", sa.Date(), nullable=True))
    op.add_column(
        "invoices",
        sa.Column(
            "employee_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column("invoices", sa.Column("employee_name", sa.String(255), nullable=True))
    op.add_column("invoices", sa.Column("whatsapp", sa.String(50), nullable=True))
    op.add_column(
        "invoices",
        sa.Column(
            "hco_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("hcos.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "invoices",
        sa.Column(
            "distributor_warehouse_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("distributor_warehouses.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column("invoices", sa.Column("customer_name", sa.String(255), nullable=True))
    op.add_column("invoices", sa.Column("previous_account_balance", sa.Numeric(14, 2), nullable=True))
    op.add_column("invoices", sa.Column("current_account_balance", sa.Numeric(14, 2), nullable=True))
    op.add_column(
        "invoices",
        sa.Column(
            "source_ocr_document_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invoice_documents.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )

    op.create_index("ix_invoices_order_number", "invoices", ["order_number"])
    op.create_index("ix_invoices_supply_date", "invoices", ["supply_date"])
    op.create_index("ix_invoices_employee_id", "invoices", ["employee_id"])
    op.create_index("ix_invoices_hco_id", "invoices", ["hco_id"])
    op.create_index("ix_invoices_dist_wh_id", "invoices", ["distributor_warehouse_id"])
    op.create_index("ix_invoices_source_ocr_doc", "invoices", ["source_ocr_document_id"])

    # Safe explicit data backfill on `invoices`
    op.execute(sa.text("UPDATE invoices SET order_number = invoice_number WHERE order_number IS NULL"))
    op.execute(sa.text("UPDATE invoices SET supply_date = issue_date WHERE supply_date IS NULL"))
    op.execute(
        sa.text(
            "UPDATE invoices i SET employee_id = o.rep_id, employee_name = u.full_name "
            "FROM sell_in_orders o LEFT JOIN users u ON o.rep_id = u.id "
            "WHERE i.order_id = o.id AND i.employee_id IS NULL"
        )
    )
    op.execute(
        sa.text(
            "UPDATE invoices i SET customer_name = d.name "
            "FROM distributors d WHERE i.distributor_id = d.id AND i.customer_name IS NULL"
        )
    )

    # ── 2. Commercial Invoice Lines (`invoice_lines`) ─────────────────────────
    op.alter_column("invoice_lines", "order_line_id", nullable=True)
    op.alter_column("invoice_lines", "product_id", nullable=True)

    op.add_column("invoice_lines", sa.Column("product_name", sa.String(500), nullable=True))
    op.add_column("invoice_lines", sa.Column("discount_value", sa.Numeric(14, 2), nullable=True))
    op.add_column("invoice_lines", sa.Column("discount_type", sa.String(20), nullable=True))
    op.add_column("invoice_lines", sa.Column("batch_number", sa.String(100), nullable=True))
    op.add_column("invoice_lines", sa.Column("expiry_date", sa.Date(), nullable=True))
    op.add_column("invoice_lines", sa.Column("location", sa.String(100), nullable=True))
    op.create_check_constraint(
        "chk_inv_line_discount_type",
        "invoice_lines",
        "discount_type IS NULL OR discount_type IN ('percentage', 'fixed', 'none')",
    )

    op.execute(
        sa.text(
            "UPDATE invoice_lines il SET product_name = p.name "
            "FROM products p WHERE il.product_id = p.id AND il.product_name IS NULL"
        )
    )
    op.execute(
        sa.text(
            "UPDATE invoice_lines SET "
            "discount_value = line_discount, "
            "discount_type = CASE WHEN line_discount > 0 THEN 'fixed' ELSE 'none' END "
            "WHERE discount_value IS NULL"
        )
    )

    # ── 3. OCR Intake Documents (`invoice_documents`) ─────────────────────────
    op.add_column("invoice_documents", sa.Column("order_number", sa.String(100), nullable=True))
    op.add_column(
        "invoice_documents",
        sa.Column("supplier_id", sa.String(64), nullable=False, server_default="NAVIGEN_PHARM"),
    )
    op.add_column(
        "invoice_documents",
        sa.Column("supplier_name", sa.String(255), nullable=False, server_default="Navigen Pharm"),
    )
    op.add_column("invoice_documents", sa.Column("supply_date", sa.Date(), nullable=True))
    op.add_column(
        "invoice_documents",
        sa.Column(
            "employee_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column("invoice_documents", sa.Column("employee_name", sa.String(255), nullable=True))
    op.add_column("invoice_documents", sa.Column("whatsapp", sa.String(50), nullable=True))
    op.add_column(
        "invoice_documents",
        sa.Column(
            "hco_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("hcos.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "invoice_documents",
        sa.Column(
            "distributor_warehouse_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("distributor_warehouses.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column("invoice_documents", sa.Column("customer_name", sa.String(255), nullable=True))
    op.add_column("invoice_documents", sa.Column("previous_account_balance", sa.Numeric(14, 2), nullable=True))
    op.add_column("invoice_documents", sa.Column("current_account_balance", sa.Numeric(14, 2), nullable=True))

    op.create_index("ix_invoice_documents_order_number", "invoice_documents", ["order_number"])
    op.create_index("ix_invoice_documents_supply_date", "invoice_documents", ["supply_date"])
    op.create_index("ix_invoice_documents_employee_id", "invoice_documents", ["employee_id"])
    op.create_index("ix_invoice_documents_hco_id", "invoice_documents", ["hco_id"])
    op.create_index("ix_invoice_documents_dist_wh_id", "invoice_documents", ["distributor_warehouse_id"])

    op.execute(
        sa.text(
            "UPDATE invoice_documents SET order_number = COALESCE(extracted_invoice_number, purchase_order_ref) "
            "WHERE order_number IS NULL"
        )
    )
    op.execute(
        sa.text(
            "UPDATE invoice_documents SET supply_date = extracted_invoice_date WHERE supply_date IS NULL"
        )
    )
    op.execute(
        sa.text(
            "UPDATE invoice_documents SET customer_name = buyer_name "
            "WHERE customer_name IS NULL AND buyer_name IS NOT NULL"
        )
    )
    op.execute(
        sa.text(
            "UPDATE invoice_documents SET employee_name = LEFT(extra_fields->>'employee_name', 255) "
            "WHERE employee_name IS NULL AND extra_fields ? 'employee_name' AND extra_fields->>'employee_name' IS NOT NULL"
        )
    )
    op.execute(
        sa.text(
            "UPDATE invoice_documents SET whatsapp = LEFT(extra_fields->>'whatsapp', 50) "
            "WHERE whatsapp IS NULL AND extra_fields ? 'whatsapp' AND extra_fields->>'whatsapp' IS NOT NULL"
        )
    )
    op.execute(
        sa.text(
            "UPDATE invoice_documents SET previous_account_balance = (extra_fields->>'previous_balance')::numeric(14,2) "
            "WHERE previous_account_balance IS NULL AND (extra_fields->>'previous_balance') ~ '^-?\\d+(\\.\\d+)?$'"
        )
    )
    op.execute(
        sa.text(
            "UPDATE invoice_documents SET current_account_balance = (extra_fields->>'current_balance')::numeric(14,2) "
            "WHERE current_account_balance IS NULL AND (extra_fields->>'current_balance') ~ '^-?\\d+(\\.\\d+)?$'"
        )
    )

    # ── 4. OCR Intake Lines (`invoice_document_lines`) ────────────────────────
    op.alter_column(
        "invoice_document_lines",
        "unit_price",
        type_=sa.Numeric(14, 4),
        existing_type=sa.Numeric(14, 2),
        postgresql_using="unit_price::numeric(14,4)",
    )
    op.add_column("invoice_document_lines", sa.Column("product_name", sa.String(500), nullable=True))
    op.add_column("invoice_document_lines", sa.Column("discount_value", sa.Numeric(14, 2), nullable=True))
    op.add_column("invoice_document_lines", sa.Column("discount_type", sa.String(20), nullable=True))
    op.add_column("invoice_document_lines", sa.Column("location", sa.String(100), nullable=True))
    op.create_check_constraint(
        "chk_ocr_line_discount_type",
        "invoice_document_lines",
        "discount_type IS NULL OR discount_type IN ('percentage', 'fixed', 'none')",
    )

    op.execute(
        sa.text(
            "UPDATE invoice_document_lines SET product_name = description "
            "WHERE product_name IS NULL AND description IS NOT NULL"
        )
    )
    op.execute(
        sa.text(
            "UPDATE invoice_document_lines SET location = LEFT(extra_fields->>'location', 100) "
            "WHERE location IS NULL AND extra_fields ? 'location' AND extra_fields->>'location' IS NOT NULL"
        )
    )
    op.execute(
        sa.text(
            "UPDATE invoice_document_lines SET "
            "discount_type = 'percentage', discount_value = discount_percent "
            "WHERE discount_type IS NULL AND discount_percent IS NOT NULL"
        )
    )
    # Keep printed discount value without guessing percentage vs fixed on ambiguous legacy rows
    op.execute(
        sa.text(
            "UPDATE invoice_document_lines SET discount_value = discount "
            "WHERE discount_value IS NULL AND discount IS NOT NULL AND discount > 0"
        )
    )


def downgrade() -> None:
    # Reverse OCR lines
    op.drop_constraint("chk_ocr_line_discount_type", "invoice_document_lines", type_="check")
    op.drop_column("invoice_document_lines", "location")
    op.drop_column("invoice_document_lines", "discount_type")
    op.drop_column("invoice_document_lines", "discount_value")
    op.drop_column("invoice_document_lines", "product_name")
    op.alter_column(
        "invoice_document_lines",
        "unit_price",
        type_=sa.Numeric(14, 2),
        existing_type=sa.Numeric(14, 4),
        postgresql_using="unit_price::numeric(14,2)",
    )

    # Reverse OCR documents
    op.drop_index("ix_invoice_documents_dist_wh_id", table_name="invoice_documents")
    op.drop_index("ix_invoice_documents_hco_id", table_name="invoice_documents")
    op.drop_index("ix_invoice_documents_employee_id", table_name="invoice_documents")
    op.drop_index("ix_invoice_documents_supply_date", table_name="invoice_documents")
    op.drop_index("ix_invoice_documents_order_number", table_name="invoice_documents")
    for col in (
        "current_account_balance",
        "previous_account_balance",
        "customer_name",
        "distributor_warehouse_id",
        "hco_id",
        "whatsapp",
        "employee_name",
        "employee_id",
        "supply_date",
        "supplier_name",
        "supplier_id",
        "order_number",
    ):
        op.drop_column("invoice_documents", col)

    # Reverse Commercial invoice lines
    op.drop_constraint("chk_inv_line_discount_type", "invoice_lines", type_="check")
    for col in ("location", "expiry_date", "batch_number", "discount_type", "discount_value", "product_name"):
        op.drop_column("invoice_lines", col)
    op.execute(sa.text("DELETE FROM invoice_lines WHERE order_line_id IS NULL OR product_id IS NULL"))
    op.alter_column("invoice_lines", "product_id", nullable=False)
    op.alter_column("invoice_lines", "order_line_id", nullable=False)

    # Reverse Commercial invoices
    op.drop_index("ix_invoices_source_ocr_doc", table_name="invoices")
    op.drop_index("ix_invoices_dist_wh_id", table_name="invoices")
    op.drop_index("ix_invoices_hco_id", table_name="invoices")
    op.drop_index("ix_invoices_employee_id", table_name="invoices")
    op.drop_index("ix_invoices_supply_date", table_name="invoices")
    op.drop_index("ix_invoices_order_number", table_name="invoices")
    for col in (
        "source_ocr_document_id",
        "current_account_balance",
        "previous_account_balance",
        "customer_name",
        "distributor_warehouse_id",
        "hco_id",
        "whatsapp",
        "employee_name",
        "employee_id",
        "supply_date",
        "supplier_name",
        "supplier_id",
        "order_number",
    ):
        op.drop_column("invoices", col)
    op.execute(
        sa.text(
            "UPDATE invoice_documents SET created_draft_invoice_id = NULL "
            "WHERE created_draft_invoice_id IN (SELECT id FROM invoices WHERE order_id IS NULL)"
        )
    )
    op.execute(sa.text("DELETE FROM invoices WHERE order_id IS NULL"))
    op.alter_column("invoices", "order_id", nullable=False)
