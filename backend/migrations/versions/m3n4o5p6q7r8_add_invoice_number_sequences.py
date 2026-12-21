"""Add atomic invoice_number_sequences table for issued invoice numbering

Revision ID: m3n4o5p6q7r8
Revises: l2m3n4o5p6q7
Create Date: 2026-12-21 21:40:00.000000

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "m3n4o5p6q7r8"
down_revision = "l2m3n4o5p6q7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "invoice_number_sequences",
        sa.Column("year", sa.Integer(), primary_key=True),
        sa.Column("last_value", sa.Integer(), nullable=False, server_default="0"),
    )
    # Seed sequence per year from any existing INV-YYYY-NNNNNN rows without modifying invoices
    op.execute(
        """
        INSERT INTO invoice_number_sequences (year, last_value)
        SELECT
            CAST(substring(invoice_number FROM '^INV-([0-9]{4})-[0-9]+$') AS INTEGER) AS yr,
            MAX(CAST(substring(invoice_number FROM '^INV-[0-9]{4}-([0-9]+)$') AS INTEGER)) AS max_seq
        FROM invoices
        WHERE invoice_number ~ '^INV-[0-9]{4}-[0-9]+$'
        GROUP BY yr
        ON CONFLICT (year) DO UPDATE
        SET last_value = GREATEST(invoice_number_sequences.last_value, EXCLUDED.last_value)
        """
    )


def downgrade() -> None:
    op.drop_table("invoice_number_sequences")
