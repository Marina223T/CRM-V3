"""add crm_regions table with normalized unique names

Revision ID: u0d1e2f3a4b5
Revises: t9c0d1e2f3a4
Create Date: 2026-12-15 18:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
import uuid

revision = "u0d1e2f3a4b5"
down_revision = "t9c0d1e2f3a4"
branch_labels = None
depends_on = None

DEFAULT_REGIONS = [
    ("Greater Cairo", "القاهرة الكبرى"),
    ("Cairo", "القاهرة"),
    ("Giza", "الجيزة"),
    ("Alexandria", "الإسكندرية"),
    ("Delta", "الدلتا"),
    ("Upper Egypt", "صعيد مصر"),
    ("Canal & Sinai", "القناة وسيناء"),
    ("Maadi", "المعادي"),
    ("Nasr City", "مدينة نصر"),
    ("Zamalek", "الزمالك"),
    ("Heliopolis", "مصر الجديدة"),
    ("Mohandessin", "المهندسين"),
    ("Dokki", "الدقي"),
    ("6th of October", "6 أكتوبر"),
    ("New Cairo", "القاهرة الجديدة"),
]


def _norm(val: str) -> str:
    return " ".join(val.strip().split()).casefold()


def upgrade() -> None:
    op.create_table(
        "crm_regions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("name_ar", sa.Text(), nullable=True),
        sa.Column("normalized_name", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_crm_regions_normalized_name", "crm_regions", ["normalized_name"], unique=True)

    conn = op.get_bind()
    seen: set[str] = set()
    rows = []
    for name_en, name_ar in DEFAULT_REGIONS:
        n = _norm(name_en)
        if n and n not in seen:
            seen.add(n)
            rows.append({"id": uuid.uuid4(), "name": name_en, "name_ar": name_ar, "normalized_name": n})

    for tbl in ("hcps", "hcos"):
        res = conn.execute(sa.text(f"SELECT DISTINCT region FROM {tbl} WHERE region IS NOT NULL AND trim(region) != ''"))
        for (raw_r,) in res:
            cleaned = " ".join(str(raw_r).strip().split())
            n = cleaned.casefold()
            if cleaned and n not in seen:
                seen.add(n)
                rows.append({"id": uuid.uuid4(), "name": cleaned, "name_ar": None, "normalized_name": n})

    if rows:
        conn.execute(
            sa.text(
                "INSERT INTO crm_regions (id, name, name_ar, normalized_name, is_active) "
                "VALUES (:id, :name, :name_ar, :normalized_name, true)"
            ),
            rows,
        )


def downgrade() -> None:
    op.drop_index("ix_crm_regions_normalized_name", table_name="crm_regions")
    op.drop_table("crm_regions")
