"""separate return statuses and pending credit note approval

Revision ID: w2f3a4b5c6d7
Revises: v1e2f3a4b5c6
Create Date: 2026-12-17 00:15:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = "w2f3a4b5c6d7"
down_revision = "v1e2f3a4b5c6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. CreditNote: support pending and rejected statuses + rejection_reason
    op.add_column("credit_notes", sa.Column("rejection_reason", sa.Text(), nullable=True))
    op.drop_constraint("chk_credit_note_status", "credit_notes", type_="check")
    op.create_check_constraint(
        "chk_credit_note_status",
        "credit_notes",
        "status IN ('pending', 'approved', 'rejected', 'voided')",
    )

    # 2. ReturnRequest: separate request_status, receiving_status, inspection_status, financial_status
    op.add_column(
        "return_requests",
        sa.Column("request_status", sa.String(30), nullable=False, server_default="submitted"),
    )
    op.add_column(
        "return_requests",
        sa.Column("receiving_status", sa.String(30), nullable=False, server_default="not_received"),
    )
    op.add_column(
        "return_requests",
        sa.Column("inspection_status", sa.String(30), nullable=False, server_default="not_started"),
    )
    op.add_column(
        "return_requests",
        sa.Column("financial_status", sa.String(30), nullable=False, server_default="pending"),
    )
    op.create_check_constraint(
        "chk_return_request_req_status",
        "return_requests",
        "request_status IN ('submitted', 'closed', 'cancelled')",
    )
    op.create_check_constraint(
        "chk_return_request_recv_status",
        "return_requests",
        "receiving_status IN ('not_received', 'partially_received', 'received')",
    )
    op.create_check_constraint(
        "chk_return_request_insp_status",
        "return_requests",
        "inspection_status IN ('not_started', 'pending_inspection', 'in_quarantine', 'completed')",
    )
    op.create_check_constraint(
        "chk_return_request_fin_status",
        "return_requests",
        "financial_status IN ('pending', 'approved', 'rejected')",
    )


def downgrade() -> None:
    op.drop_constraint("chk_return_request_fin_status", "return_requests", type_="check")
    op.drop_constraint("chk_return_request_insp_status", "return_requests", type_="check")
    op.drop_constraint("chk_return_request_recv_status", "return_requests", type_="check")
    op.drop_constraint("chk_return_request_req_status", "return_requests", type_="check")
    op.drop_column("return_requests", "financial_status")
    op.drop_column("return_requests", "inspection_status")
    op.drop_column("return_requests", "receiving_status")
    op.drop_column("return_requests", "request_status")

    op.drop_constraint("chk_credit_note_status", "credit_notes", type_="check")
    op.create_check_constraint(
        "chk_credit_note_status",
        "credit_notes",
        "status IN ('approved', 'voided')",
    )
    op.drop_column("credit_notes", "rejection_reason")
