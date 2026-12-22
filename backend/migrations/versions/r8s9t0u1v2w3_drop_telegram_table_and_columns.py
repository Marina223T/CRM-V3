"""Drop removed Telegram table and columns

Revision ID: r8s9t0u1v2w3
Revises: q7r8s9t0u1v2
Create Date: 2026-12-22 17:40:00.000000

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "r8s9t0u1v2w3"
down_revision = "q7r8s9t0u1v2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)

    if "telegram_account_links" in inspector.get_table_names():
        op.drop_table("telegram_account_links")

    doc_cols = {c["name"] for c in inspector.get_columns("invoice_documents")}
    if "telegram_chat_id" in doc_cols:
        op.drop_column("invoice_documents", "telegram_chat_id")
    if "telegram_message_id" in doc_cols:
        op.drop_column("invoice_documents", "telegram_message_id")


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)

    doc_cols = {c["name"] for c in inspector.get_columns("invoice_documents")}
    if "telegram_chat_id" not in doc_cols:
        op.add_column("invoice_documents", sa.Column("telegram_chat_id", sa.BigInteger(), nullable=True))
    if "telegram_message_id" not in doc_cols:
        op.add_column("invoice_documents", sa.Column("telegram_message_id", sa.Integer(), nullable=True))

    if "telegram_account_links" not in inspector.get_table_names():
        op.create_table(
            "telegram_account_links",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("telegram_user_id", sa.BigInteger(), unique=True, nullable=True),
            sa.Column("telegram_username", sa.String(100), nullable=True),
            sa.Column("linking_token", sa.String(64), nullable=True),
            sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
            sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_telegram_account_links_user_id", "telegram_account_links", ["user_id"])
        op.create_index("ix_telegram_account_links_tg_uid", "telegram_account_links", ["telegram_user_id"])
        op.create_index("ix_telegram_account_links_token", "telegram_account_links", ["linking_token"])
