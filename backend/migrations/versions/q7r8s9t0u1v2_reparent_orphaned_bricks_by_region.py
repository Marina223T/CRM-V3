"""Re-parent orphaned brick territories to matching governorate by legacy region

Revision ID: q7r8s9t0u1v2
Revises: p6q7r8s9t0u1
Create Date: 2026-12-22 16:15:00.000000

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "q7r8s9t0u1v2"
down_revision = "p6q7r8s9t0u1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    gov_rows = conn.execute(
        sa.text("SELECT id, name FROM territories WHERE level = 'governorate'")
    ).fetchall()
    gov_by_norm_name: dict[str, object] = {}
    for g in gov_rows:
        norm = (g.name or "").strip().lower()
        if norm and norm not in gov_by_norm_name:
            gov_by_norm_name[norm] = g.id

    orphan_bricks = conn.execute(
        sa.text("SELECT id, name, region FROM territories WHERE level = 'brick' AND parent_id IS NULL")
    ).fetchall()

    reparented: list[tuple[str, str, str]] = []
    unmatched: list[tuple[str, str, str | None]] = []

    for b in orphan_bricks:
        norm_region = (b.region or "").strip().lower()
        gov_id = gov_by_norm_name.get(norm_region) if norm_region else None
        if gov_id is not None:
            conn.execute(
                sa.text("UPDATE territories SET parent_id = :pid WHERE id = :tid"),
                {"pid": gov_id, "tid": b.id},
            )
            reparented.append((str(b.id), b.name, str(gov_id)))
        else:
            unmatched.append((str(b.id), b.name, b.region))

    print(
        f"[territory_orphan_migration] reparented={len(reparented)}: {reparented}; "
        f"unmatched={len(unmatched)}: {unmatched}"
    )


def downgrade() -> None:
    # Data-repair migration: do not un-parent bricks on downgrade so valid 2-level links remain intact.
    pass
