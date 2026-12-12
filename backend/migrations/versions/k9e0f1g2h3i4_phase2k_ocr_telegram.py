"""phase2k_ocr_telegram

Revision ID: k9e0f1g2h3i4
Revises: j8d9e0f1g2h3
Create Date: 2026-11-30 00:20:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "k9e0f1g2h3i4"
down_revision = "j8d9e0f1g2h3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. invoice_documents
    op.create_table(
        "invoice_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("document_number", sa.String(50), unique=True, nullable=False),
        sa.Column("file_path", sa.String(500), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("file_hash", sa.String(64), nullable=False),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("source", sa.String(20), nullable=False, server_default="website"),
        sa.Column("telegram_chat_id", sa.BigInteger(), nullable=True),
        sa.Column("telegram_message_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(30), nullable=False, server_default="uploaded"),
        sa.Column("extracted_invoice_number", sa.String(100), nullable=True),
        sa.Column("extracted_invoice_date", sa.Date(), nullable=True),
        sa.Column("extracted_due_date", sa.Date(), nullable=True),
        sa.Column("seller_name", sa.String(255), nullable=True),
        sa.Column("seller_tax_id", sa.String(50), nullable=True),
        sa.Column("buyer_name", sa.String(255), nullable=True),
        sa.Column("buyer_tax_id", sa.String(50), nullable=True),
        sa.Column("currency", sa.String(10), nullable=False, server_default="EGP"),
        sa.Column("payment_terms", sa.String(100), nullable=True),
        sa.Column("purchase_order_ref", sa.String(100), nullable=True),
        sa.Column("subtotal", sa.Numeric(14, 2), nullable=True),
        sa.Column("discount_total", sa.Numeric(14, 2), nullable=True),
        sa.Column("taxable_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("tax_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("additional_charges", sa.Numeric(14, 2), nullable=True),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("amount_paid", sa.Numeric(14, 2), nullable=True),
        sa.Column("remaining_balance", sa.Numeric(14, 2), nullable=True),
        sa.Column("distributor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("distributors.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_draft_invoice_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("overall_confidence", sa.Numeric(5, 2), nullable=True),
        sa.Column("validation_errors", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("validation_warnings", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("field_confidences", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("raw_text", sa.Text(), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("submitted_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reviewed_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_invoice_documents_doc_num", "invoice_documents", ["document_number"])
    op.create_index("ix_invoice_documents_file_hash", "invoice_documents", ["file_hash"])
    op.create_index("ix_invoice_documents_source", "invoice_documents", ["source"])
    op.create_index("ix_invoice_documents_status", "invoice_documents", ["status"])
    op.create_index("ix_invoice_documents_inv_num", "invoice_documents", ["extracted_invoice_number"])
    op.create_index("ix_invoice_documents_distributor", "invoice_documents", ["distributor_id"])
    op.create_index("ix_invoice_documents_submitted_by", "invoice_documents", ["submitted_by_id"])
    op.create_index("ix_invoice_documents_created_at", "invoice_documents", ["created_at"])

    # 2. invoice_document_lines
    op.create_table(
        "invoice_document_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("invoice_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("product_code", sa.String(100), nullable=True),
        sa.Column("matched_product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("match_confidence", sa.Numeric(5, 2), nullable=True),
        sa.Column("batch_number", sa.String(100), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("quantity", sa.Numeric(14, 4), nullable=True),
        sa.Column("unit_of_measure", sa.String(50), nullable=True),
        sa.Column("unit_price", sa.Numeric(14, 2), nullable=True),
        sa.Column("discount", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("tax_rate", sa.Numeric(5, 2), nullable=True),
        sa.Column("tax_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("line_subtotal", sa.Numeric(14, 2), nullable=True),
        sa.Column("line_total", sa.Numeric(14, 2), nullable=True),
        sa.Column("line_confidence", sa.Numeric(5, 2), nullable=True),
        sa.Column("is_manually_corrected", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.create_index("ix_invoice_document_lines_doc_id", "invoice_document_lines", ["document_id"])
    op.create_index("ix_invoice_document_lines_matched_product", "invoice_document_lines", ["matched_product_id"])

    # 3. ocr_processing_jobs
    op.create_table(
        "ocr_processing_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("invoice_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("ocr_engine", sa.String(50), nullable=False, server_default="tesseract+pypdf"),
        sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("execution_time_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_ocr_processing_jobs_doc_id", "ocr_processing_jobs", ["document_id"])
    op.create_index("ix_ocr_processing_jobs_status", "ocr_processing_jobs", ["job_status"])

    # 4. invoice_document_review_logs
    op.create_table(
        "invoice_document_review_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("invoice_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("field_name", sa.String(100), nullable=True),
        sa.Column("previous_value", sa.Text(), nullable=True),
        sa.Column("new_value", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_invoice_document_review_logs_doc_id", "invoice_document_review_logs", ["document_id"])
    op.create_index("ix_invoice_document_review_logs_actor", "invoice_document_review_logs", ["actor_id"])
    op.create_index("ix_invoice_document_review_logs_created_at", "invoice_document_review_logs", ["created_at"])

    # 5. telegram_account_links
    op.create_table(
        "telegram_account_links",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("telegram_user_id", sa.BigInteger(), unique=True, nullable=True),
        sa.Column("telegram_username", sa.String(100), nullable=True),
        sa.Column("linking_token", sa.String(64), unique=True, nullable=True),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_telegram_account_links_user_id", "telegram_account_links", ["user_id"])
    op.create_index("ix_telegram_account_links_tg_uid", "telegram_account_links", ["telegram_user_id"])
    op.create_index("ix_telegram_account_links_token", "telegram_account_links", ["linking_token"])


def downgrade() -> None:
    op.drop_table("telegram_account_links")
    op.drop_table("invoice_document_review_logs")
    op.drop_table("ocr_processing_jobs")
    op.drop_table("invoice_document_lines")
    op.drop_table("invoice_documents")
