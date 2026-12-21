"""Migrate territory levels to governorate and brick only

Revision ID: p6q7r8s9t0u1
Revises: o5p6q7r8s9t0
Create Date: 2026-12-21 23:10:00.000000

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "p6q7r8s9t0u1"
down_revision = "o5p6q7r8s9t0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    op.drop_constraint("chk_territory_level", "territories", type_="check")

    rows = conn.execute(
        sa.text("SELECT id, name, level, parent_id FROM territories")
    ).fetchall()
    by_id = {r.id: {"id": r.id, "name": r.name, "level": r.level, "parent_id": r.parent_id} for r in rows}

    moved_to_gov = 0
    moved_to_brick = 0
    reparented: list[tuple] = []

    for r in rows:
        old_level = r.level
        if old_level == "country":
            new_level = "governorate"
            moved_to_gov += 1
        elif old_level in ("city", "district", "area"):
            new_level = "brick"
            moved_to_brick += 1
        else:
            new_level = old_level
        by_id[r.id]["new_level"] = new_level

    for tid, info in by_id.items():
        if info["new_level"] != old_level_lookup(rows, tid):
            conn.execute(
                sa.text("UPDATE territories SET level = :lvl WHERE id = :tid"),
                {"lvl": info["new_level"], "tid": tid},
            )

    # Ensure two-level tree: any brick whose parent is also a brick is re-parented to that parent's governorate
    for tid, info in by_id.items():
        if info["new_level"] == "brick" and info["parent_id"] is not None:
            parent_info = by_id.get(info["parent_id"])
            if parent_info and parent_info["new_level"] != "governorate":
                visited = {tid}
                cur = parent_info
                new_parent_id = None
                while cur is not None:
                    if cur["new_level"] == "governorate":
                        new_parent_id = cur["id"]
                        break
                    pid = cur["parent_id"]
                    if pid is None or pid in visited:
                        break
                    visited.add(pid)
                    cur = by_id.get(pid)
                conn.execute(
                    sa.text("UPDATE territories SET parent_id = :pid WHERE id = :tid"),
                    {"pid": new_parent_id, "tid": tid},
                )
                reparented.append((str(tid), info["name"], str(info["parent_id"]), str(new_parent_id) if new_parent_id else None))

    op.alter_column("territories", "level", server_default="brick")
    op.create_check_constraint(
        "chk_territory_level",
        "territories",
        "level IN ('governorate', 'brick')",
    )
    print(
        f"[territory_migration] moved_to_governorate={moved_to_gov}, "
        f"moved_to_brick={moved_to_brick}, reparented={len(reparented)}: {reparented}"
    )


def old_level_lookup(rows, tid):
    for r in rows:
        if r.id == tid:
            return r.level
    return None


def downgrade() -> None:
    op.drop_constraint("chk_territory_level", "territories", type_="check")
    op.execute("UPDATE territories SET level = 'city' WHERE level = 'brick'")
    op.alter_column("territories", "level", server_default="city")
    op.create_check_constraint(
        "chk_territory_level",
        "territories",
        "level IN ('country', 'governorate', 'city', 'district', 'area')",
    )
