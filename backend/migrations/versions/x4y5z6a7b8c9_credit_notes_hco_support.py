"""Add hco_id and counterparty constraint on credit_notes

Revision ID: x4y5z6a7b8c9
Revises: w3x4y5z6a7b8
Create Date: 2026-12-24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "x4y5z6a7b8c9"
down_revision: Union[str, None] = "w3x4y5z6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    cn_cols = {c["name"]: c for c in insp.get_columns("credit_notes")}
    if "distributor_id" in cn_cols and not cn_cols["distributor_id"].get("nullable", True):
        op.alter_column(
            "credit_notes",
            "distributor_id",
            existing_type=postgresql.UUID(as_uuid=True),
            nullable=True,
        )
    if "hco_id" not in cn_cols:
        op.add_column(
            "credit_notes",
            sa.Column(
                "hco_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("hcos.id", ondelete="RESTRICT"),
                nullable=True,
            ),
        )
        op.create_index("ix_credit_notes_hco", "credit_notes", ["hco_id"])

    op.execute(
        """
        UPDATE credit_notes cn
        SET hco_id = inv.hco_id
        FROM invoices inv
        WHERE cn.invoice_id = inv.id
          AND cn.distributor_id IS NULL
          AND cn.hco_id IS NULL
          AND inv.hco_id IS NOT NULL
        """
    )

    cn_checks = {c["name"] for c in insp.get_check_constraints("credit_notes")}
    if "chk_credit_note_counterparty" not in cn_checks:
        op.create_check_constraint(
            "chk_credit_note_counterparty",
            "credit_notes",
            "(distributor_id IS NOT NULL AND hco_id IS NULL) OR (distributor_id IS NULL AND hco_id IS NOT NULL)",
        )


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    cn_checks = {c["name"] for c in insp.get_check_constraints("credit_notes")}
    if "chk_credit_note_counterparty" in cn_checks:
        op.drop_constraint("chk_credit_note_counterparty", "credit_notes", type_="check")

    cn_cols = {c["name"]: c for c in insp.get_columns("credit_notes")}
    if "hco_id" in cn_cols:
        op.drop_index("ix_credit_notes_hco", table_name="credit_notes")
        op.drop_column("credit_notes", "hco_id")
    if "distributor_id" in cn_cols and cn_cols["distributor_id"].get("nullable", True):
        op.alter_column(
            "credit_notes",
            "distributor_id",
            existing_type=postgresql.UUID(as_uuid=True),
            nullable=False,
        )
