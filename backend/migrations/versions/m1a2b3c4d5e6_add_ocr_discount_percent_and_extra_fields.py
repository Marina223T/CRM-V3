"""Add discount_percent and extra_fields to OCR tables

Revision ID: m1a2b3c4d5e6
Revises: k9e0f1g2h3i4
Create Date: 2026-12-09 14:57:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "m1a2b3c4d5e6"
down_revision = "k9e0f1g2h3i4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "invoice_documents",
        sa.Column(
            "extra_fields",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "invoice_document_lines",
        sa.Column("discount_percent", sa.Numeric(5, 2), nullable=True),
    )
    op.add_column(
        "invoice_document_lines",
        sa.Column(
            "extra_fields",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.alter_column("invoice_document_lines", "discount", nullable=True)


def downgrade() -> None:
    op.alter_column("invoice_document_lines", "discount", nullable=False)
    op.drop_column("invoice_document_lines", "extra_fields")
    op.drop_column("invoice_document_lines", "discount_percent")
    op.drop_column("invoice_documents", "extra_fields")
