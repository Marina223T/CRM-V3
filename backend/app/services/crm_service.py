import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, joinedload

from app.models.affiliation import HcpHcoAffiliation
from app.models.hco import HCO
from app.models.hcp import HCP
from app.models.region import Region
from app.models.specialty import Specialty
from app.models.territory import Territory, UserTerritoryAssignment
from app.models.user import User
from app.schemas.crm import (
    AffiliationCreate,
    HCOCreate,
    HCOUpdate,
    HCPCreate,
    HCPUpdate,
    SpecialtyCreate,
    SpecialtyUpdate,
    TerritoryCreate,
    TerritoryUpdate,
)
from app.services.audit_service import log_action

# Standard specialty seeds
STANDARD_SPECIALTIES = [
    {"name": "Cardiology", "name_ar": "أمراض القلب", "description": "Heart and cardiovascular system"},
    {"name": "Pediatrics", "name_ar": "طب الأطفال", "description": "Medical care of infants, children, and adolescents"},
    {"name": "General Medicine", "name_ar": "طب عام", "description": "Primary healthcare and general adult medicine"},
    {"name": "Pharmacy", "name_ar": "صيدلية", "description": "Pharmaceutical care and dispensing"},
    {"name": "Orthopedics", "name_ar": "طب وجراحة العظام", "description": "Musculoskeletal system care"},
    {"name": "Dermatology", "name_ar": "الأمراض الجلدية", "description": "Skin, hair, and nail health"},
    {"name": "Internal Medicine", "name_ar": "الباطنة العامة", "description": "Prevention and treatment of internal diseases"},
    {"name": "Neurology", "name_ar": "المخ والأعصاب", "description": "Nervous system disorders"},
    {"name": "ENT", "name_ar": "الأنف والأذن والحنجرة", "description": "Ear, nose, and throat medicine"},
    {"name": "Oncology", "name_ar": "علاج الأورام", "description": "Cancer treatment and therapies"},
    {"name": "Pulmonology", "name_ar": "الأمراض الصدرية", "description": "Respiratory and lung care"},
    {"name": "Gynecology & Obstetrics", "name_ar": "النساء والتوليد", "description": "Women's reproductive health and childbirth"},
    {"name": "Ophthalmology", "name_ar": "طب وجراحة العيون", "description": "Eye care and vision treatment"},
]


def _get_utc_now() -> datetime:
    return datetime.now(timezone.utc)


# ─── Data Scoping Helpers ────────────────────────────────────────────────────

def get_authorized_rep_ids(db: Session, user: User) -> Optional[set[uuid.UUID]]:
    """
    Returns the set of User UUIDs whose assigned records the caller is authorized to view/mutate:
    - Admin: None (unrestricted, company-wide access)
    - Business Unit Manager: Direct reps + FLM subordinate reps + self
    - First Line Manager: Direct subordinate reps + self
    - Medical Representative: Self only
    - Marketing Manager: Empty set for commercial mutations
    """
    from app.services.org_scope import get_scoped_rep_ids

    scoped_reps = get_scoped_rep_ids(db, user, include_inactive=True)
    if scoped_reps is None:
        return None
    if user.role in ("first_line_manager", "business_unit_manager"):
        return scoped_reps | {user.id}
    return scoped_reps


def check_commercial_write_access(user: User):
    """Marketing managers and inactive users cannot perform commercial customer mutations."""
    if user.role == "marketing_manager":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Marketing Managers are restricted from modifying commercial customer data.",
        )


def enforce_record_ownership(db: Session, user: User, assigned_rep_id: Optional[uuid.UUID], operation: str = "modify"):
    """Validates that a non-admin user is allowed to access/mutate a record assigned to assigned_rep_id."""
    check_commercial_write_access(user)
    allowed_ids = get_authorized_rep_ids(db, user)
    if allowed_ids is None:
        return  # Admin unrestricted

    if assigned_rep_id is not None and assigned_rep_id not in allowed_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You do not have permission to {operation} records outside your authorized territory/organizational scope.",
        )


# ─── Territory Service ───────────────────────────────────────────────────────

def seed_default_specialties_if_empty(db: Session):
    count = db.scalar(select(func.count(Specialty.id)))
    if count == 0:
        for item in STANDARD_SPECIALTIES:
            spec = Specialty(
                name=item["name"],
                name_ar=item["name_ar"],
                description=item["description"],
                is_active=True,
            )
            db.add(spec)
        db.commit()


_VALID_PARENT_LEVELS: dict[str, set[Optional[str]]] = {
    "governorate": {None},
    "brick": {"governorate"},
}


def _validate_territory_parent_and_level(
    db: Session,
    *,
    territory_id: Optional[uuid.UUID],
    level: str,
    parent_id: Optional[uuid.UUID],
    allow_legacy_root_brick: bool = False,
) -> Optional[Territory]:
    if level not in _VALID_PARENT_LEVELS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid territory level '{level}'. Only 'governorate' and 'brick' are allowed.",
        )

    parent: Optional[Territory] = None
    if parent_id is not None:
        if territory_id is not None and parent_id == territory_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A territory cannot be its own parent.")
        parent = db.get(Territory, parent_id)
        if not parent:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent geographic location not found.")

        # Circular relationship check
        if territory_id is not None:
            cursor = parent
            visited: set[uuid.UUID] = set()
            while cursor is not None:
                if cursor.id == territory_id:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Circular parent-child geographic relationship is not allowed.",
                    )
                if cursor.id in visited or cursor.parent_id is None:
                    break
                visited.add(cursor.id)
                cursor = db.get(Territory, cursor.parent_id)

        allowed_parents = _VALID_PARENT_LEVELS[level]
        if parent.level not in allowed_parents:
            if level == "brick" and parent.level == "brick":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="A Brick cannot be placed under another Brick. Please select a Governorate as the parent.",
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"A '{level}' location cannot be placed under a '{parent.level}' parent.",
            )
    else:
        if level == "brick" and allow_legacy_root_brick:
            return None
        if None not in _VALID_PARENT_LEVELS[level]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A Brick must belong to a Governorate parent.",
            )
    return parent


def _validate_primary_manager(db: Session, manager_id: Optional[uuid.UUID]) -> Optional[User]:
    if manager_id is None:
        return None
    mgr = db.get(User, manager_id)
    if not mgr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selected manager was not found.")
    if not mgr.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Primary territory manager must be active.")
    if mgr.role not in ("business_unit_manager", "first_line_manager"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Primary territory manager must have role Business Unit Manager (BUM) or First Line Manager (FLM).",
        )
    return mgr


def _check_duplicate_under_parent(
    db: Session,
    clean_name: str,
    parent_id: Optional[uuid.UUID],
    exclude_id: Optional[uuid.UUID] = None,
) -> None:
    q = select(Territory).where(func.lower(Territory.name) == clean_name.lower())
    if parent_id is None:
        q = q.where(Territory.parent_id.is_(None))
    else:
        q = q.where(Territory.parent_id == parent_id)
    if exclude_id is not None:
        q = q.where(Territory.id != exclude_id)
    if db.execute(q).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Geographic location '{clean_name}' already exists under the same parent.",
        )


def resolve_effective_territory_manager(
    db: Session,
    territory_id: uuid.UUID,
    territories_by_id: Optional[dict[uuid.UUID, Territory]] = None,
) -> tuple[Optional[uuid.UUID], Optional[uuid.UUID]]:
    """
    Walks from territory_id up through parent_id.
    Returns (effective_manager_id, source_territory_id).
    A child location with its own primary_manager_id overrides inherited parent ownership for its branch.
    """
    visited: set[uuid.UUID] = set()
    cur_id: Optional[uuid.UUID] = territory_id
    while cur_id is not None and cur_id not in visited:
        visited.add(cur_id)
        t = territories_by_id.get(cur_id) if territories_by_id is not None else db.get(Territory, cur_id)
        if t is None:
            break
        if t.primary_manager_id is not None:
            return t.primary_manager_id, t.id
        cur_id = t.parent_id
    return None, None


def get_authorized_territory_ids(db: Session, user: User) -> Optional[set[uuid.UUID]]:
    """
    Shared helper resolving authorized Territory UUIDs:
    - Admin: None (unrestricted)
    - BUM / FLM (same management level): territories where they are effective_manager_id,
      plus territories assigned to their authorized subordinate Reps.
    - Rep: territories directly assigned to them (plus descendant locations).
    """
    if user.role == "admin":
        return None

    all_terrs = db.scalars(select(Territory)).all()
    by_id = {t.id: t for t in all_terrs}
    children_map: dict[uuid.UUID, list[uuid.UUID]] = {}
    for t in all_terrs:
        if t.parent_id is not None:
            children_map.setdefault(t.parent_id, []).append(t.id)

    def _collect_descendants(root_ids: set[uuid.UUID]) -> set[uuid.UUID]:
        res = set(root_ids)
        stack = list(root_ids)
        while stack:
            cid = stack.pop()
            for ch in children_map.get(cid, []):
                if ch not in res:
                    res.add(ch)
                    stack.append(ch)
        return res

    if user.role == "rep":
        direct_ids = set(
            db.scalars(
                select(UserTerritoryAssignment.territory_id).where(
                    UserTerritoryAssignment.user_id == user.id,
                    UserTerritoryAssignment.is_active.is_(True),
                )
            ).all()
        )
        return _collect_descendants(direct_ids)

    if user.role in ("business_unit_manager", "first_line_manager"):
        authorized: set[uuid.UUID] = set()
        for t in all_terrs:
            eff_mgr_id, _ = resolve_effective_territory_manager(db, t.id, by_id)
            if eff_mgr_id == user.id:
                authorized.add(t.id)

        rep_ids = get_authorized_rep_ids(db, user)
        if rep_ids:
            rep_terr_ids = set(
                db.scalars(
                    select(UserTerritoryAssignment.territory_id).where(
                        UserTerritoryAssignment.user_id.in_(rep_ids),
                        UserTerritoryAssignment.is_active.is_(True),
                    )
                ).all()
            )
            authorized |= rep_terr_ids
        return authorized

    return set()


def create_territory(db: Session, payload: TerritoryCreate, user: User) -> Territory:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required to create territories.",
        )

    clean_name = payload.name.strip()
    _validate_territory_parent_and_level(
        db,
        territory_id=None,
        level=payload.level,
        parent_id=payload.parent_id,
        allow_legacy_root_brick=False,
    )
    _validate_primary_manager(db, payload.primary_manager_id)
    _check_duplicate_under_parent(db, clean_name, payload.parent_id)

    terr = Territory(
        name=clean_name,
        name_ar=payload.name_ar.strip() if payload.name_ar else None,
        level=payload.level,
        parent_id=payload.parent_id,
        primary_manager_id=payload.primary_manager_id,
        region=payload.region.strip() if payload.region else None,
        target=payload.target,
        target_currency=payload.target_currency.strip().upper(),
        is_active=True,
    )
    db.add(terr)
    db.flush()

    log_action(
        db=db,
        action="territory_created",
        actor_id=user.id,
        target_type="Territory",
        target_id=str(terr.id),
        new_value={
            "name": terr.name,
            "level": terr.level,
            "parent_id": str(terr.parent_id) if terr.parent_id else None,
            "primary_manager_id": str(terr.primary_manager_id) if terr.primary_manager_id else None,
            "target": str(terr.target),
            "region": terr.region,
        },
    )
    return terr


def update_territory(db: Session, territory_id: uuid.UUID, payload: TerritoryUpdate, user: User) -> Territory:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required to update territories.",
        )

    terr = db.get(Territory, territory_id)
    if not terr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Territory not found.")

    old_vals = {
        "name": terr.name,
        "level": terr.level,
        "parent_id": str(terr.parent_id) if terr.parent_id else None,
        "primary_manager_id": str(terr.primary_manager_id) if terr.primary_manager_id else None,
        "target": str(terr.target),
        "is_active": terr.is_active,
    }

    eff_level = payload.level if payload.level is not None else terr.level
    if payload.clear_parent:
        eff_parent_id = None
    elif payload.parent_id is not None:
        eff_parent_id = payload.parent_id
    else:
        eff_parent_id = terr.parent_id

    if payload.level is not None or payload.parent_id is not None or payload.clear_parent:
        _validate_territory_parent_and_level(
            db,
            territory_id=terr.id,
            level=eff_level,
            parent_id=eff_parent_id,
            allow_legacy_root_brick=(terr.parent_id is None and eff_parent_id is None and eff_level == "brick"),
        )
        terr.level = eff_level
        terr.parent_id = eff_parent_id

    if payload.clear_primary_manager:
        terr.primary_manager_id = None
    elif payload.primary_manager_id is not None:
        _validate_primary_manager(db, payload.primary_manager_id)
        terr.primary_manager_id = payload.primary_manager_id

    clean_name = payload.name.strip() if payload.name is not None else terr.name
    if payload.name is not None or payload.parent_id is not None or payload.clear_parent:
        _check_duplicate_under_parent(db, clean_name, terr.parent_id, exclude_id=terr.id)
    if payload.name is not None:
        terr.name = clean_name

    if payload.name_ar is not None:
        terr.name_ar = payload.name_ar.strip() if payload.name_ar else None
    if payload.region is not None:
        terr.region = payload.region.strip() if payload.region else None
    if payload.target is not None:
        terr.target = payload.target
    if payload.target_currency is not None:
        terr.target_currency = payload.target_currency.strip().upper()
    if payload.is_active is not None:
        terr.is_active = payload.is_active

    terr.updated_at = _get_utc_now()
    db.flush()

    log_action(
        db=db,
        action="territory_updated",
        actor_id=user.id,
        target_type="Territory",
        target_id=str(terr.id),
        old_value=old_vals,
        new_value={
            "name": terr.name,
            "level": terr.level,
            "parent_id": str(terr.parent_id) if terr.parent_id else None,
            "primary_manager_id": str(terr.primary_manager_id) if terr.primary_manager_id else None,
            "target": str(terr.target),
            "is_active": terr.is_active,
        },
    )
    return terr


def archive_territory(db: Session, territory_id: uuid.UUID, user: User) -> Territory:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required to archive territories.",
        )

    terr = db.get(Territory, territory_id)
    if not terr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Territory not found.")

    terr.is_active = False
    terr.updated_at = _get_utc_now()
    db.flush()

    log_action(
        db=db,
        action="territory_archived",
        actor_id=user.id,
        target_type="Territory",
        target_id=str(terr.id),
        old_value={"is_active": True},
        new_value={"is_active": False},
    )
    return terr


def list_territories(
    db: Session,
    active_only: bool = False,
    current_user: Optional[User] = None,
    governorate_id: Optional[uuid.UUID] = None,
    city_id: Optional[uuid.UUID] = None,
    manager_id: Optional[uuid.UUID] = None,
    unassigned_only: bool = False,
    level: Optional[str] = None,
) -> list[dict]:
    all_terrs = db.scalars(select(Territory).order_by(Territory.name.asc())).all()
    by_id = {t.id: t for t in all_terrs}

    # Preload manager users
    mgr_ids = {t.primary_manager_id for t in all_terrs if t.primary_manager_id is not None}
    mgr_map: dict[uuid.UUID, User] = {}
    if mgr_ids:
        for u in db.scalars(select(User).where(User.id.in_(mgr_ids))).all():
            mgr_map[u.id] = u

    authorized_ids = get_authorized_territory_ids(db, current_user) if current_user is not None else None
    authorized_rep_ids = get_authorized_rep_ids(db, current_user) if current_user is not None else None

    def _has_ancestor(t_id: uuid.UUID, anc_id: uuid.UUID) -> bool:
        cur: Optional[uuid.UUID] = t_id
        seen: set[uuid.UUID] = set()
        while cur is not None and cur not in seen:
            if cur == anc_id:
                return True
            seen.add(cur)
            node = by_id.get(cur)
            cur = node.parent_id if node else None
        return False

    results = []
    for t in all_terrs:
        if active_only and not t.is_active:
            continue
        if authorized_ids is not None and t.id not in authorized_ids:
            continue
        if level and t.level != level:
            continue
        if governorate_id is not None and not _has_ancestor(t.id, governorate_id):
            continue
        if city_id is not None and not _has_ancestor(t.id, city_id):
            continue

        eff_mgr_id, source_id = resolve_effective_territory_manager(db, t.id, by_id)
        if manager_id is not None and eff_mgr_id != manager_id:
            continue
        if unassigned_only and eff_mgr_id is not None:
            continue

        primary_mgr = mgr_map.get(t.primary_manager_id) if t.primary_manager_id else None
        eff_mgr = mgr_map.get(eff_mgr_id) if eff_mgr_id else None
        is_inherited = bool(eff_mgr_id is not None and source_id != t.id)
        source_terr = by_id.get(source_id) if source_id else None
        parent_terr = by_id.get(t.parent_id) if t.parent_id else None

        assignments = db.scalars(
            select(UserTerritoryAssignment)
            .options(joinedload(UserTerritoryAssignment.user))
            .where(UserTerritoryAssignment.territory_id == t.id, UserTerritoryAssignment.is_active.is_(True))
        ).all()
        if authorized_rep_ids is not None:
            assignments = [a for a in assignments if a.user_id in authorized_rep_ids]

        lead = next((a.user.full_name for a in assignments if a.role_in_territory == "lead_rep"), None)
        if not lead and assignments:
            lead = assignments[0].user.full_name

        hco_cnt = db.scalar(select(func.count(HCO.id)).where(HCO.territory_id == t.id, HCO.is_active.is_(True))) or 0
        hcp_cnt = db.scalar(select(func.count(HCP.id)).where(HCP.territory_id == t.id, HCP.is_active.is_(True))) or 0

        results.append({
            "id": str(t.id),
            "name": t.name,
            "name_ar": t.name_ar,
            "level": t.level,
            "parent_id": str(t.parent_id) if t.parent_id else None,
            "parent_name": parent_terr.name if parent_terr else None,
            "primary_manager_id": str(t.primary_manager_id) if t.primary_manager_id else None,
            "primary_manager_name": primary_mgr.full_name if primary_mgr else None,
            "primary_manager_role": primary_mgr.role if primary_mgr else None,
            "effective_manager_id": str(eff_mgr_id) if eff_mgr_id else None,
            "effective_manager_name": eff_mgr.full_name if eff_mgr else None,
            "effective_manager_role": eff_mgr.role if eff_mgr else None,
            "is_inherited_manager": is_inherited,
            "inherited_from_id": str(source_terr.id) if is_inherited and source_terr else None,
            "inherited_from_name": source_terr.name if is_inherited and source_terr else None,
            "region": t.region,
            "target": t.target,
            "target_currency": t.target_currency,
            "is_active": t.is_active,
            "lead_rep": lead,
            "assigned_reps_count": len(assignments),
            "assigned_users": [
                {
                    "id": str(a.user.id),
                    "full_name": a.user.full_name,
                    "email": a.user.email,
                    "role": a.user.role,
                    "role_in_territory": a.role_in_territory,
                    "manager_id": str(a.user.manager_id) if a.user.manager_id else None,
                }
                for a in assignments
                if a.user is not None
            ],
            "accounts_count": hco_cnt + hcp_cnt,
            "created_at": t.created_at,
            "updated_at": t.updated_at,
        })

    return results


def get_territory_by_id(db: Session, territory_id: uuid.UUID, current_user: User) -> dict:
    terr = db.get(Territory, territory_id)
    if not terr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Territory not found.")
    authorized_ids = get_authorized_territory_ids(db, current_user)
    if authorized_ids is not None and territory_id not in authorized_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: territory is outside your authorized geographic scope.",
        )
    items = list_territories(db, active_only=False, current_user=current_user)
    match = next((item for item in items if item["id"] == str(territory_id)), None)
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Territory not found.")
    return match


def assign_user_to_territory(
    db: Session,
    territory_id: uuid.UUID,
    user_id: uuid.UUID,
    role_in_territory: str,
    admin_user: User,
    confirm_hierarchy_conflict: bool = False,
) -> UserTerritoryAssignment:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required to assign users to territories.",
        )

    terr = db.get(Territory, territory_id)
    if not terr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Territory not found.")
    if not terr.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot assign employees to an inactive territory.")

    target_user = db.get(User, user_id)
    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if not target_user.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot assign inactive users to territories.")

    # Check reporting-manager vs territory-manager consistency without silently mutating manager_id
    eff_mgr_id, _ = resolve_effective_territory_manager(db, terr.id)
    if target_user.role == "rep" and eff_mgr_id is not None and target_user.manager_id is not None:
        direct_mgr = db.get(User, target_user.manager_id)
        is_same_or_under = (
            target_user.manager_id == eff_mgr_id
            or (direct_mgr is not None and direct_mgr.manager_id == eff_mgr_id)
        )
        if not is_same_or_under and not confirm_hierarchy_conflict:
            terr_mgr = db.get(User, eff_mgr_id)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Hierarchy conflict: {target_user.full_name} reports to "
                    f"{direct_mgr.full_name if direct_mgr else target_user.manager_id}, "
                    f"whereas '{terr.name}' is managed by "
                    f"{terr_mgr.full_name if terr_mgr else eff_mgr_id}. "
                    "Confirm explicitly to assign without changing reporting hierarchy."
                ),
            )

    # Deactivate any previous active assignment for this user in this territory
    db.execute(
        update(UserTerritoryAssignment)
        .where(
            UserTerritoryAssignment.user_id == user_id,
            UserTerritoryAssignment.territory_id == territory_id,
            UserTerritoryAssignment.is_active.is_(True),
        )
        .values(is_active=False)
    )

    assignment = UserTerritoryAssignment(
        user_id=user_id,
        territory_id=territory_id,
        role_in_territory=role_in_territory,
        is_active=True,
        assigned_at=_get_utc_now(),
        assigned_by_id=admin_user.id,
    )
    db.add(assignment)
    db.flush()

    log_action(
        db=db,
        action="territory_user_assigned",
        actor_id=admin_user.id,
        target_type="Territory",
        target_id=str(territory_id),
        new_value={
            "user_id": str(user_id),
            "role": role_in_territory,
            "territory_name": terr.name,
            "confirm_hierarchy_conflict": confirm_hierarchy_conflict,
        },
    )
    return assignment


def unassign_user_from_territory(
    db: Session,
    territory_id: uuid.UUID,
    user_id: uuid.UUID,
    admin_user: User,
) -> None:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required to remove territory assignments.",
        )

    terr = db.get(Territory, territory_id)
    if not terr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Territory not found.")

    res = db.execute(
        update(UserTerritoryAssignment)
        .where(
            UserTerritoryAssignment.user_id == user_id,
            UserTerritoryAssignment.territory_id == territory_id,
            UserTerritoryAssignment.is_active.is_(True),
        )
        .values(is_active=False)
    )
    if res.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active territory assignment not found.")

    log_action(
        db=db,
        action="territory_user_unassigned",
        actor_id=admin_user.id,
        target_type="Territory",
        target_id=str(territory_id),
        old_value={"user_id": str(user_id), "territory_name": terr.name},
    )


# ─── Specialty Service ───────────────────────────────────────────────────────

def normalize_specialty_name(name: str) -> str:
    return " ".join(name.strip().split()).casefold()


def clean_specialty_name(name: str) -> str:
    return " ".join(name.strip().split())


def create_specialty(db: Session, payload: SpecialtyCreate, user: User) -> Specialty:
    check_commercial_write_access(user)

    clean_name = clean_specialty_name(payload.name)
    if not clean_name:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Specialty name cannot be empty.")
    norm = normalize_specialty_name(clean_name)
    existing = db.execute(
        select(Specialty).where(
            or_(Specialty.normalized_name == norm, func.lower(Specialty.name) == clean_name.lower())
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Specialty '{existing.name}' already exists.")

    spec = Specialty(
        name=clean_name,
        normalized_name=norm,
        name_ar=payload.name_ar.strip() if payload.name_ar else None,
        description=payload.description.strip() if payload.description else None,
        is_active=True,
    )
    db.add(spec)
    db.flush()

    log_action(
        db=db,
        action="specialty_created",
        actor_id=user.id,
        target_type="Specialty",
        target_id=str(spec.id),
        new_value={"name": spec.name},
    )
    return spec


def update_specialty(db: Session, specialty_id: uuid.UUID, payload: SpecialtyUpdate, user: User) -> Specialty:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required to manage specialties.",
        )

    spec = db.get(Specialty, specialty_id)
    if not spec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Specialty not found.")

    if payload.name is not None:
        clean_name = payload.name.strip()
        existing = db.execute(
            select(Specialty).where(func.lower(Specialty.name) == clean_name.lower(), Specialty.id != specialty_id)
        ).scalar_one_or_none()
        if existing:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Another specialty has name '{clean_name}'.")
        spec.name = clean_name

    if payload.name_ar is not None:
        spec.name_ar = payload.name_ar.strip() if payload.name_ar else None
    if payload.description is not None:
        spec.description = payload.description.strip() if payload.description else None
    if payload.is_active is not None:
        spec.is_active = payload.is_active

    spec.updated_at = _get_utc_now()
    db.flush()

    log_action(
        db=db,
        action="specialty_updated",
        actor_id=user.id,
        target_type="Specialty",
        target_id=str(spec.id),
        new_value={"name": spec.name, "is_active": spec.is_active},
    )
    return spec


def archive_specialty(db: Session, specialty_id: uuid.UUID, user: User) -> Specialty:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required to manage specialties.",
        )

    spec = db.get(Specialty, specialty_id)
    if not spec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Specialty not found.")

    spec.is_active = False
    spec.updated_at = _get_utc_now()
    db.flush()

    log_action(
        db=db,
        action="specialty_archived",
        actor_id=user.id,
        target_type="Specialty",
        target_id=str(spec.id),
        new_value={"is_active": False},
    )
    return spec


def list_specialties(db: Session, active_only: bool = True) -> list[dict]:
    seed_default_specialties_if_empty(db)
    query = select(Specialty).order_by(Specialty.name.asc())
    if active_only:
        query = query.where(Specialty.is_active.is_(True))

    specs = db.scalars(query).all()
    results = []
    for s in specs:
        cnt = db.scalar(select(func.count(HCP.id)).where(HCP.specialty_id == s.id, HCP.is_active.is_(True))) or 0
        results.append({
            "id": str(s.id),
            "name": s.name,
            "name_ar": s.name_ar,
            "description": s.description,
            "is_active": s.is_active,
            "hcp_count": cnt,
            "created_at": s.created_at,
            "updated_at": s.updated_at,
        })
    return results


# ─── HCO Service ─────────────────────────────────────────────────────────────

def create_hco(db: Session, payload: HCOCreate, user: User) -> HCO:
    check_commercial_write_access(user)

    assigned_id = payload.assigned_rep_id
    if user.role == "rep":
        # Reps can only assign records to themselves
        assigned_id = user.id
    elif assigned_id is None:
        assigned_id = user.id

    enforce_record_ownership(db, user, assigned_id, "create")

    # Prevent duplicates with same name and city/territory
    clean_name = payload.name.strip()
    dup_check = select(HCO).where(
        func.lower(HCO.name) == clean_name.lower(),
        HCO.is_active.is_(True),
    )
    if payload.territory_id:
        dup_check = dup_check.where(HCO.territory_id == payload.territory_id)
    if payload.city:
        dup_check = dup_check.where(func.lower(HCO.city) == payload.city.strip().lower())

    if db.execute(dup_check).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"An active Healthcare Organization with name '{clean_name}' already exists in this location.",
        )

    hco = HCO(
        name=clean_name,
        name_ar=payload.name_ar.strip() if payload.name_ar else None,
        hco_type=payload.hco_type,
        territory_id=payload.territory_id,
        region=payload.region.strip() if payload.region else None,
        city=payload.city.strip() if payload.city else None,
        governorate=payload.governorate.strip() if payload.governorate else None,
        address=payload.address.strip() if payload.address else None,
        latitude=payload.latitude,
        longitude=payload.longitude,
        phone=payload.phone.strip() if payload.phone else None,
        email=payload.email.strip().lower() if payload.email else None,
        assigned_rep_id=assigned_id,
        notes=payload.notes.strip() if payload.notes else None,
        is_active=True,
    )
    db.add(hco)
    db.flush()

    log_action(
        db=db,
        action="hco_created",
        actor_id=user.id,
        target_type="HCO",
        target_id=str(hco.id),
        new_value={"name": hco.name, "hco_type": hco.hco_type, "assigned_rep_id": str(assigned_id) if assigned_id else None},
    )
    return hco


def update_hco(db: Session, hco_id: uuid.UUID, payload: HCOUpdate, user: User) -> HCO:
    check_commercial_write_access(user)

    hco = db.get(HCO, hco_id)
    if not hco:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Healthcare Organization not found.")

    enforce_record_ownership(db, user, hco.assigned_rep_id, "modify")

    old_vals = {"name": hco.name, "hco_type": hco.hco_type, "is_active": hco.is_active}

    if payload.name is not None:
        hco.name = payload.name.strip()
    if payload.name_ar is not None:
        hco.name_ar = payload.name_ar.strip() if payload.name_ar else None
    if payload.hco_type is not None:
        hco.hco_type = payload.hco_type
    if payload.territory_id is not None:
        hco.territory_id = payload.territory_id
    if payload.region is not None:
        hco.region = payload.region.strip() if payload.region else None
    if payload.city is not None:
        hco.city = payload.city.strip() if payload.city else None
    if payload.governorate is not None:
        hco.governorate = payload.governorate.strip() if payload.governorate else None
    if payload.address is not None:
        hco.address = payload.address.strip() if payload.address else None
    if payload.phone is not None:
        hco.phone = payload.phone.strip() if payload.phone else None
    if payload.email is not None:
        hco.email = payload.email.strip().lower() if payload.email else None
    if payload.assigned_rep_id is not None and user.role in ["admin", "first_line_manager", "business_unit_manager"]:
        hco.assigned_rep_id = payload.assigned_rep_id
    if payload.notes is not None:
        hco.notes = payload.notes.strip() if payload.notes else None
    if payload.is_active is not None:
        hco.is_active = payload.is_active

    hco.updated_at = _get_utc_now()
    db.flush()

    log_action(
        db=db,
        action="hco_updated",
        actor_id=user.id,
        target_type="HCO",
        target_id=str(hco.id),
        old_value=old_vals,
        new_value={"name": hco.name, "hco_type": hco.hco_type, "is_active": hco.is_active},
    )
    return hco


def archive_hco(db: Session, hco_id: uuid.UUID, user: User) -> HCO:
    check_commercial_write_access(user)

    hco = db.get(HCO, hco_id)
    if not hco:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Healthcare Organization not found.")

    enforce_record_ownership(db, user, hco.assigned_rep_id, "archive")

    hco.is_active = False
    hco.updated_at = _get_utc_now()
    db.flush()

    log_action(
        db=db,
        action="hco_archived",
        actor_id=user.id,
        target_type="HCO",
        target_id=str(hco.id),
        old_value={"is_active": True},
        new_value={"is_active": False},
    )
    return hco


# ─── HCP Service ─────────────────────────────────────────────────────────────

def create_hcp(db: Session, payload: HCPCreate, user: User) -> HCP:
    check_commercial_write_access(user)

    assigned_id = payload.assigned_rep_id
    if user.role == "rep":
        assigned_id = user.id
    elif assigned_id is None:
        assigned_id = user.id

    enforce_record_ownership(db, user, assigned_id, "create")

    if assigned_id is not None and db.get(User, assigned_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Assigned user '{assigned_id}' not found.",
        )
    if payload.specialty_id is not None and db.get(Specialty, payload.specialty_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Specialty '{payload.specialty_id}' not found.",
        )
    if payload.territory_id is not None and db.get(Territory, payload.territory_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Territory '{payload.territory_id}' not found.",
        )

    clean_name = payload.full_name.strip()

    # If license number is provided, ensure unique active license
    if payload.license_number and payload.license_number.strip():
        lic = payload.license_number.strip()
        dup_lic = db.execute(
            select(HCP).where(func.lower(HCP.license_number) == lic.lower(), HCP.is_active.is_(True))
        ).scalar_one_or_none()
        if dup_lic:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"An active Healthcare Professional with license number '{lic}' already exists.",
            )

    hcp = HCP(
        full_name=clean_name,
        full_name_ar=payload.full_name_ar.strip() if payload.full_name_ar else None,
        professional_title=payload.professional_title.strip() if payload.professional_title else "Dr.",
        hcp_type=payload.hcp_type,
        specialty_id=payload.specialty_id,
        sub_specialty=payload.sub_specialty.strip() if payload.sub_specialty else None,
        classification=payload.classification,
        territory_id=payload.territory_id,
        region=payload.region.strip() if payload.region else None,
        city=payload.city.strip() if payload.city else None,
        governorate=payload.governorate.strip() if payload.governorate else None,
        address=payload.address.strip() if payload.address else None,
        latitude=payload.latitude,
        longitude=payload.longitude,
        phone=payload.phone.strip() if payload.phone else None,
        email=payload.email.strip().lower() if payload.email else None,
        license_number=payload.license_number.strip() if payload.license_number else None,
        assigned_rep_id=assigned_id,
        created_by_id=user.id,
        relationship_status=payload.relationship_status,
        notes=payload.notes.strip() if payload.notes else None,
        is_active=True,
        updated_by_id=user.id,
    )
    db.add(hcp)
    db.flush()

    log_action(
        db=db,
        action="hcp_created",
        actor_id=user.id,
        target_type="HCP",
        target_id=str(hcp.id),
        new_value={"full_name": hcp.full_name, "specialty_id": str(hcp.specialty_id) if hcp.specialty_id else None},
    )
    return hcp


def update_hcp(db: Session, hcp_id: uuid.UUID, payload: HCPUpdate, user: User) -> HCP:
    check_commercial_write_access(user)

    hcp = db.get(HCP, hcp_id)
    if not hcp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Healthcare Professional not found.")

    enforce_record_ownership(db, user, hcp.assigned_rep_id, "modify")

    old_vals = {"full_name": hcp.full_name, "is_active": hcp.is_active}

    if payload.full_name is not None:
        hcp.full_name = payload.full_name.strip()
    if payload.full_name_ar is not None:
        hcp.full_name_ar = payload.full_name_ar.strip() if payload.full_name_ar else None
    if payload.professional_title is not None:
        hcp.professional_title = payload.professional_title.strip()
    if payload.hcp_type is not None:
        hcp.hcp_type = payload.hcp_type
    if payload.specialty_id is not None:
        hcp.specialty_id = payload.specialty_id
    if payload.sub_specialty is not None:
        hcp.sub_specialty = payload.sub_specialty.strip() if payload.sub_specialty else None
    if payload.classification is not None:
        hcp.classification = payload.classification
    if payload.territory_id is not None:
        hcp.territory_id = payload.territory_id
    if payload.region is not None:
        hcp.region = payload.region.strip() if payload.region else None
    if payload.city is not None:
        hcp.city = payload.city.strip() if payload.city else None
    if payload.governorate is not None:
        hcp.governorate = payload.governorate.strip() if payload.governorate else None
    if payload.address is not None:
        hcp.address = payload.address.strip() if payload.address else None
    if payload.latitude is not None:
        hcp.latitude = payload.latitude
    if payload.longitude is not None:
        hcp.longitude = payload.longitude
    if payload.phone is not None:
        hcp.phone = payload.phone.strip() if payload.phone else None
    if payload.email is not None:
        hcp.email = payload.email.strip().lower() if payload.email else None
    if payload.license_number is not None:
        hcp.license_number = payload.license_number.strip() if payload.license_number else None
    if payload.assigned_rep_id is not None and payload.assigned_rep_id != hcp.assigned_rep_id:
        transfer_hcp(db, hcp.id, payload.assigned_rep_id, user, reason=None)
    if payload.relationship_status is not None:
        hcp.relationship_status = payload.relationship_status
    if payload.notes is not None:
        hcp.notes = payload.notes.strip() if payload.notes else None
    if payload.is_active is not None:
        hcp.is_active = payload.is_active

    hcp.updated_at = _get_utc_now()
    hcp.updated_by_id = user.id
    db.flush()

    log_action(
        db=db,
        action="hcp_updated",
        actor_id=user.id,
        target_type="HCP",
        target_id=str(hcp.id),
        old_value=old_vals,
        new_value={"full_name": hcp.full_name, "is_active": hcp.is_active},
    )
    return hcp


def transfer_hcp(
    db: Session,
    hcp_id: uuid.UUID,
    new_rep_id: uuid.UUID,
    user: User,
    reason: Optional[str] = None,
) -> HCP:
    from app.services.org_scope import can_user_transfer_doctor, is_rep_in_scope

    check_commercial_write_access(user)
    if not can_user_transfer_doctor(db, user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to transfer doctors.",
        )

    hcp = db.execute(select(HCP).where(HCP.id == hcp_id).with_for_update()).scalar_one_or_none()
    if not hcp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Healthcare Professional not found.")

    enforce_record_ownership(db, user, hcp.assigned_rep_id, "transfer")

    target_rep = db.get(User, new_rep_id)
    if not target_rep or not target_rep.is_active or target_rep.deactivated_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Target Medical Representative not found or inactive.",
        )
    if target_rep.role != "rep":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Doctors can only be transferred to an active Medical Representative.",
        )

    if not is_rep_in_scope(db, user, new_rep_id, include_inactive=False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot transfer doctor to a representative outside your organizational scope.",
        )

    previous_rep_id = str(hcp.assigned_rep_id) if hcp.assigned_rep_id else None
    clean_reason = reason.strip() if reason and reason.strip() else None
    hcp.assigned_rep_id = new_rep_id
    hcp.updated_at = _get_utc_now()
    hcp.updated_by_id = user.id
    db.flush()

    log_action(
        db=db,
        action="DOCTOR_TRANSFERRED",
        actor_id=user.id,
        target_type="HCP",
        target_id=str(hcp.id),
        old_value={"assigned_rep_id": previous_rep_id},
        new_value={
            "assigned_rep_id": str(new_rep_id),
            "manager_id": str(user.id),
            "transferred_at": _get_utc_now().isoformat(),
            "reason": clean_reason,
        },
    )
    return hcp


def archive_hcp(db: Session, hcp_id: uuid.UUID, user: User) -> HCP:
    check_commercial_write_access(user)

    hcp = db.get(HCP, hcp_id)
    if not hcp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Healthcare Professional not found.")

    enforce_record_ownership(db, user, hcp.assigned_rep_id, "archive")

    hcp.is_active = False
    hcp.updated_at = _get_utc_now()
    hcp.updated_by_id = user.id
    db.flush()

    log_action(
        db=db,
        action="hcp_archived",
        actor_id=user.id,
        target_type="HCP",
        target_id=str(hcp.id),
        old_value={"is_active": True},
        new_value={"is_active": False},
    )
    return hcp


# ─── Affiliation Service ─────────────────────────────────────────────────────

def create_affiliation(db: Session, payload: AffiliationCreate, user: User) -> HcpHcoAffiliation:
    check_commercial_write_access(user)

    hcp = db.get(HCP, payload.hcp_id)
    if not hcp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Healthcare Professional not found.")

    hco = db.get(HCO, payload.hco_id)
    if not hco:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Healthcare Organization not found.")

    # Check if active affiliation already exists
    existing = db.execute(
        select(HcpHcoAffiliation).where(
            HcpHcoAffiliation.hcp_id == payload.hcp_id,
            HcpHcoAffiliation.hco_id == payload.hco_id,
            HcpHcoAffiliation.is_active.is_(True),
        )
    ).scalar_one_or_none()

    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active affiliation between this Healthcare Professional and Healthcare Organization already exists.",
        )

    # If this is marked primary, unmark other primary affiliations for this HCP
    if payload.is_primary:
        db.execute(
            update(HcpHcoAffiliation)
            .where(HcpHcoAffiliation.hcp_id == payload.hcp_id, HcpHcoAffiliation.is_primary.is_(True))
            .values(is_primary=False)
        )

    aff = HcpHcoAffiliation(
        hcp_id=payload.hcp_id,
        hco_id=payload.hco_id,
        position=payload.position.strip() if payload.position else None,
        department=payload.department.strip() if payload.department else None,
        is_primary=payload.is_primary,
        is_active=True,
        start_date=payload.start_date or _get_utc_now(),
        end_date=payload.end_date,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(aff)
    db.flush()

    log_action(
        db=db,
        action="hcp_hco_affiliation_created",
        actor_id=user.id,
        target_type="Affiliation",
        target_id=str(aff.id),
        new_value={"hcp_name": hcp.full_name, "hco_name": hco.name, "position": aff.position},
    )
    return aff


def terminate_affiliation(db: Session, affiliation_id: uuid.UUID, user: User) -> HcpHcoAffiliation:
    check_commercial_write_access(user)

    aff = db.get(HcpHcoAffiliation, affiliation_id)
    if not aff:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Affiliation not found.")

    aff.is_active = False
    aff.end_date = _get_utc_now()
    aff.updated_at = _get_utc_now()
    db.flush()

    log_action(
        db=db,
        action="hcp_hco_affiliation_terminated",
        actor_id=user.id,
        target_type="Affiliation",
        target_id=str(aff.id),
        new_value={"is_active": False, "end_date": aff.end_date.isoformat()},
    )
    return aff


def list_affiliations_for_hcp(db: Session, hcp_id: uuid.UUID) -> list[dict]:
    query = (
        select(HcpHcoAffiliation)
        .options(joinedload(HcpHcoAffiliation.hco), joinedload(HcpHcoAffiliation.hcp))
        .where(HcpHcoAffiliation.hcp_id == hcp_id)
        .order_by(HcpHcoAffiliation.is_active.desc(), HcpHcoAffiliation.is_primary.desc())
    )
    affs = db.scalars(query).all()
    return [
        {
            "id": str(a.id),
            "hcp_id": str(a.hcp_id),
            "hcp_name": a.hcp.full_name,
            "hco_id": str(a.hco_id),
            "hco_name": a.hco.name,
            "position": a.position,
            "department": a.department,
            "is_primary": a.is_primary,
            "is_active": a.is_active,
            "start_date": a.start_date,
            "end_date": a.end_date,
            "notes": a.notes,
            "created_at": a.created_at,
        }
        for a in affs
    ]


def list_affiliations_for_hco(db: Session, hco_id: uuid.UUID) -> list[dict]:
    query = (
        select(HcpHcoAffiliation)
        .options(joinedload(HcpHcoAffiliation.hco), joinedload(HcpHcoAffiliation.hcp))
        .where(HcpHcoAffiliation.hco_id == hco_id)
        .order_by(HcpHcoAffiliation.is_active.desc(), HcpHcoAffiliation.is_primary.desc())
    )
    affs = db.scalars(query).all()
    return [
        {
            "id": str(a.id),
            "hcp_id": str(a.hcp_id),
            "hcp_name": a.hcp.full_name,
            "hco_id": str(a.hco_id),
            "hco_name": a.hco.name,
            "position": a.position,
            "department": a.department,
            "is_primary": a.is_primary,
            "is_active": a.is_active,
            "start_date": a.start_date,
            "end_date": a.end_date,
            "notes": a.notes,
            "created_at": a.created_at,
        }
        for a in affs
    ]


# ─── Unified Client Listing (For Frontend Clients Page) ──────────────────────

def get_unified_clients(
    db: Session,
    user: User,
    category: Optional[str] = None,  # "all", "hcp", "hco"
    specialty: Optional[str] = None,
    classification: Optional[str] = None,
    region: Optional[str] = None,
    assigned_rep_id: Optional[uuid.UUID] = None,
    status_filter: Optional[str] = None,  # "all", "active", "inactive"
    search: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
) -> dict:
    """
    Returns unified list of HCPs and HCOs conforming to frontend ClientRecord schema:
    - Automatically filters by authorized rep scope
    - Supports search across names, phone, specialty, address
    - Supports filtering by category, classification, region, assigned rep, active status
    """
    allowed_rep_ids = get_authorized_rep_ids(db, user)
    results = []

    # 1. Fetch HCPs
    if category != "hco":
        hcp_q = select(HCP).options(
            joinedload(HCP.specialty),
            joinedload(HCP.assigned_rep),
            joinedload(HCP.territory),
        )

        if status_filter == "active":
            hcp_q = hcp_q.where(HCP.is_active.is_(True))
        elif status_filter == "inactive":
            hcp_q = hcp_q.where(HCP.is_active.is_(False))

        if allowed_rep_ids is not None:
            if not allowed_rep_ids:
                hcp_q = hcp_q.where(HCP.id.is_(None))  # empty set for unauthorized commercial view
            else:
                hcp_q = hcp_q.where(HCP.assigned_rep_id.in_(allowed_rep_ids))

        if assigned_rep_id:
            hcp_q = hcp_q.where(HCP.assigned_rep_id == assigned_rep_id)

        if classification and classification != "All classes":
            hcp_q = hcp_q.where(HCP.classification == classification)

        if region and region != "All regions":
            hcp_q = hcp_q.where(or_(HCP.region == region, HCP.city == region, HCP.governorate == region))

        if search:
            sq = f"%{search.strip().lower()}%"
            hcp_q = hcp_q.where(
                or_(
                    func.lower(HCP.full_name).like(sq),
                    func.lower(func.coalesce(HCP.phone, "")).like(sq),
                    func.lower(func.coalesce(HCP.address, "")).like(sq),
                )
            )

        hcps = db.scalars(hcp_q).all()

        for h in hcps:
            # Check specialty filter
            spec_name = h.specialty.name if h.specialty else "General Medicine"
            if specialty and specialty != "All specialties" and spec_name.lower() != specialty.lower():
                continue

            # Fetch active associated HCOs
            affs = db.scalars(
                select(HcpHcoAffiliation)
                .options(joinedload(HcpHcoAffiliation.hco))
                .where(HcpHcoAffiliation.hcp_id == h.id, HcpHcoAffiliation.is_active.is_(True))
            ).all()

            hco_ids = [str(a.hco_id) for a in affs]
            hco_names = [a.hco.name for a in affs]

            reg = h.region or (h.territory.name if h.territory else "North region")
            rep_name = h.assigned_rep.full_name if h.assigned_rep else "Unassigned"

            results.append({
                "id": str(h.id),
                "name": h.full_name,
                "name_ar": h.full_name_ar,
                "client_category": "hcp",
                "entity_type": h.hcp_type,
                "meta": f"{spec_name} · {reg} · {h.classification}",
                "status": "Active" if h.is_active else "Inactive",
                "active": h.is_active,
                "specialty": spec_name,
                "classification": h.classification,
                "region": reg,
                "rep_id": str(h.assigned_rep_id) if h.assigned_rep_id else None,
                "rep_name": rep_name,
                "created_by_id": str(h.created_by_id) if getattr(h, "created_by_id", None) else None,
                "phone": h.phone,
                "email": h.email,
                "address": h.address,
                "notes": h.notes,
                "relationship_status": h.relationship_status,
                "associated_hco_ids": hco_ids,
                "associated_hco_names": hco_names,
                "associated_hcp_ids": [],
                "associated_hcp_names": [],
                "created_at": h.created_at,
                "updated_at": h.updated_at,
            })

    # 2. Fetch HCOs
    if category != "hcp":
        hco_q = select(HCO).options(
            joinedload(HCO.assigned_rep),
            joinedload(HCO.territory),
        )

        if status_filter == "active":
            hco_q = hco_q.where(HCO.is_active.is_(True))
        elif status_filter == "inactive":
            hco_q = hco_q.where(HCO.is_active.is_(False))

        if allowed_rep_ids is not None:
            if not allowed_rep_ids:
                hco_q = hco_q.where(HCO.id.is_(None))
            else:
                hco_q = hco_q.where(HCO.assigned_rep_id.in_(allowed_rep_ids))

        if assigned_rep_id:
            hco_q = hco_q.where(HCO.assigned_rep_id == assigned_rep_id)

        if classification and classification != "All classes":
            # HCP Class A/B/C applies exclusively to HCPs, never HCOs
            hco_q = hco_q.where(HCO.id.is_(None))

        if region and region != "All regions":
            hco_q = hco_q.where(or_(HCO.region == region, HCO.city == region, HCO.governorate == region))

        if search:
            sq = f"%{search.strip().lower()}%"
            hco_q = hco_q.where(
                or_(
                    func.lower(HCO.name).like(sq),
                    func.lower(func.coalesce(HCO.phone, "")).like(sq),
                    func.lower(func.coalesce(HCO.address, "")).like(sq),
                )
            )

        hcos = db.scalars(hco_q).all()

        for o in hcos:
            hco_spec = "Pharmacy" if o.hco_type == "pharmacy" else (o.hco_type.replace("_", " ").title())
            if specialty and specialty != "All specialties" and specialty != "Pharmacy" and o.hco_type == "pharmacy":
                continue

            affs = db.scalars(
                select(HcpHcoAffiliation)
                .options(joinedload(HcpHcoAffiliation.hcp))
                .where(HcpHcoAffiliation.hco_id == o.id, HcpHcoAffiliation.is_active.is_(True))
            ).all()

            hcp_ids = [str(a.hcp_id) for a in affs]
            hcp_names = [a.hcp.full_name for a in affs]

            reg = o.region or (o.territory.name if o.territory else "North region")
            rep_name = o.assigned_rep.full_name if o.assigned_rep else "Unassigned"

            results.append({
                "id": str(o.id),
                "name": o.name,
                "name_ar": o.name_ar,
                "client_category": "hco",
                "entity_type": o.hco_type,
                "meta": f"{hco_spec} · {reg}",
                "status": "Active" if o.is_active else "Inactive",
                "active": o.is_active,
                "specialty": hco_spec,
                "classification": None,
                "region": reg,
                "rep_id": str(o.assigned_rep_id) if o.assigned_rep_id else None,
                "rep_name": rep_name,
                "phone": o.phone,
                "email": o.email,
                "address": o.address,
                "notes": o.notes,
                "relationship_status": "Regular",
                "associated_hco_ids": [],
                "associated_hco_names": [],
                "associated_hcp_ids": hcp_ids,
                "associated_hcp_names": hcp_names,
                "created_at": o.created_at,
                "updated_at": o.updated_at,
            })

    # Sort by created_at desc
    results.sort(key=lambda x: x["created_at"], reverse=True)
    total = len(results)
    paged = results[offset : offset + limit]

    return {"items": paged, "total": total}


# ─── Regions ─────────────────────────────────────────────────────────────────

def normalize_region_name(name: str) -> str:
    return " ".join(name.strip().split()).casefold()


def clean_region_name(name: str) -> str:
    return " ".join(name.strip().split())


def list_regions(db: Session, search: Optional[str] = None, active_only: bool = True) -> list[Region]:
    q = db.query(Region)
    if active_only:
        q = q.filter(Region.is_active == True)
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(or_(Region.name.ilike(term), Region.name_ar.ilike(term)))
    return q.order_by(Region.name.asc()).all()


def create_region(db: Session, payload, user: User) -> Region:
    check_commercial_write_access(user)
    cleaned = clean_region_name(payload.name)
    if not cleaned:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Region name cannot be empty.")
    norm = cleaned.casefold()
    existing = db.query(Region).filter(Region.normalized_name == norm).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Region '{existing.name}' already exists.",
        )
    name_ar = clean_region_name(payload.name_ar) if getattr(payload, "name_ar", None) else None
    reg = Region(
        name=cleaned,
        name_ar=name_ar or None,
        normalized_name=norm,
        is_active=True,
        created_by_id=user.id,
    )
    db.add(reg)
    db.flush()
    log_action(
        db=db,
        action="region_created",
        actor_id=user.id,
        target_type="Region",
        target_id=str(reg.id),
        new_value={"name": reg.name, "name_ar": reg.name_ar},
    )
    return reg
