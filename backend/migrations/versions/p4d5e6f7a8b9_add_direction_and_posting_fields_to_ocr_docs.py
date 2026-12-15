"""Add direction, source_warehouse_id, posted_at, posted_by_id, posting_key to invoice_documents

Revision ID: p4d5e6f7a8b9
Revises: p3c4d5e6f7a8
Create Date: 2026-12-14 23:20:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "p4d5e6f7a8b9"
down_revision = "p3c4d5e6f7a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("invoice_documents", sa.Column("direction", sa.String(20), nullable=True))
    op.create_check_constraint(
        "chk_invoice_documents_direction",
        "invoice_documents",
        "direction IS NULL OR direction IN ('sale', 'purchase')",
    )
    op.create_index("ix_invoice_documents_direction", "invoice_documents", ["direction"])

    op.add_column(
        "invoice_documents",
        sa.Column(
            "source_warehouse_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("warehouses.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_invoice_documents_source_warehouse_id", "invoice_documents", ["source_warehouse_id"])

    op.add_column("invoice_documents", sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "invoice_documents",
        sa.Column(
            "posted_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_invoice_documents_posted_by_id", "invoice_documents", ["posted_by_id"])

    op.add_column("invoice_documents", sa.Column("posting_key", sa.String(128), nullable=True))
    op.create_unique_constraint("uq_invoice_documents_posting_key", "invoice_documents", ["posting_key"])


def downgrade() -> None:
    op.drop_constraint("uq_invoice_documents_posting_key", "invoice_documents", type_="unique")
    op.drop_column("invoice_documents", "posting_key")
    op.drop_index("ix_invoice_documents_posted_by_id", table_name="invoice_documents")
    op.drop_column("invoice_documents", "posted_by_id")
    op.drop_column("invoice_documents", "posted_at")
    op.drop_index("ix_invoice_documents_source_warehouse_id", table_name="invoice_documents")
    op.drop_column("invoice_documents", "source_warehouse_id")
    op.drop_index("ix_invoice_documents_direction", table_name="invoice_documents")
    op.drop_constraint("chk_invoice_documents_direction", "invoice_documents", type_="check")
    op.drop_column("invoice_documents", "direction")