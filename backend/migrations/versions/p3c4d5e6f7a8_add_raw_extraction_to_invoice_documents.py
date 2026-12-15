"""Add raw_extraction JSONB column to invoice_documents

Revision ID: p3c4d5e6f7a8
Revises: n2b3c4d5e6f7
Create Date: 2026-12-14 22:35:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "p3c4d5e6f7a8"
down_revision = "n2b3c4d5e6f7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "invoice_documents",
        sa.Column(
            "raw_extraction",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("invoice_documents", "raw_extraction")
