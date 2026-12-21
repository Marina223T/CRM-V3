"""Add source_warehouse_id to invoices table with safe OCR backfill.

Revision ID: k1l2m3n4o5p6
Revises: j0k1l2m3n4o5
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "k1l2m3n4o5p6"
down_revision = "j0k1l2m3n4o5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "invoices",
        sa.Column(
            "source_warehouse_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("warehouses.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_invoices_source_warehouse_id", "invoices", ["source_warehouse_id"])

    # Non-destructive backfill for OCR-linked invoices that already have source_warehouse_id on the OCR document
    op.execute(
        """
        UPDATE invoices AS inv
        SET source_warehouse_id = doc.source_warehouse_id
        FROM invoice_documents AS doc
        WHERE inv.source_ocr_document_id = doc.id
          AND inv.source_warehouse_id IS NULL
          AND doc.source_warehouse_id IS NOT NULL
        """
    )


def downgrade() -> None:
    op.drop_index("ix_invoices_source_warehouse_id", table_name="invoices")
    op.drop_column("invoices", "source_warehouse_id")
