"""Add updated_by_id to products, distributors, hcps, and users.

Revision ID: q6f7a8b9c0d1
Revises: p5e6f7a8b9c0
Create Date: 2026-12-15
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "q6f7a8b9c0d1"
down_revision = "p5e6f7a8b9c0"
branch_labels = None
depends_on = None

_TABLES = ("products", "distributors", "hcps", "users")


def upgrade() -> None:
    for tbl in _TABLES:
        op.add_column(
            tbl,
            sa.Column(
                "updated_by_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
        )


def downgrade() -> None:
    for tbl in reversed(_TABLES):
        op.drop_column(tbl, "updated_by_id")
