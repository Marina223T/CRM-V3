"""Centralized organizational scope and role-permission resolution helpers."""

from __future__ import annotations

import uuid
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.role_permission import RolePermissionConfig
from app.models.user import User
from app.models.user_permission import (
    ALL_ADMIN_ONLY_PAGES,
    ALL_OPERATIONAL_PAGES,
    DEFAULT_ROLE_PERMISSIONS,
    ROLE_ALLOWED_PAGES,
    ROLE_PERMISSION_CEILINGS,
    UserPermission,
)

MANAGER_SHARED_ROLE_KEY = "manager_shared"
MANAGER_ROLES = ("business_unit_manager", "first_line_manager")


def get_scoped_user_ids(
    db: Session,
    user: User,
    *,
    include_inactive: bool = True,
) -> set[uuid.UUID] | None:
    """Return user IDs visible to `user` in the org hierarchy, or None for global (admin) access."""
    if user.role == "admin":
        return None
    if user.role == "rep":
        return {user.id}
    if user.role == "marketing_manager":
        return {user.id}

    if user.role == "first_line_manager":
        stmt = select(User.id).where(User.manager_id == user.id)
        if not include_inactive:
            stmt = stmt.where(User.is_active.is_(True), User.deactivated_at.is_(None))
        sub_ids = set(db.execute(stmt).scalars().all())
        return {user.id} | sub_ids

    if user.role == "business_unit_manager":
        # Direct subordinates (FLMs and direct Reps)
        direct_stmt = select(User.id, User.role).where(User.manager_id == user.id)
        if not include_inactive:
            direct_stmt = direct_stmt.where(User.is_active.is_(True), User.deactivated_at.is_(None))
        direct_rows = db.execute(direct_stmt).all()
        direct_ids = {r.id for r in direct_rows}
        flm_ids = [r.id for r in direct_rows if r.role == "first_line_manager"]

        indirect_ids: set[uuid.UUID] = set()
        if flm_ids:
            rep_stmt = select(User.id).where(User.manager_id.in_(flm_ids))
            if not include_inactive:
                rep_stmt = rep_stmt.where(User.is_active.is_(True), User.deactivated_at.is_(None))
            indirect_ids = set(db.execute(rep_stmt).scalars().all())

        return {user.id} | direct_ids | indirect_ids

    return {user.id}


def get_scoped_rep_ids(
    db: Session,
    user: User,
    *,
    include_inactive: bool = True,
) -> set[uuid.UUID] | None:
    """Return Rep user IDs within `user`'s organizational scope, or None for global (admin) access."""
    if user.role == "admin":
        return None
    if user.role == "rep":
        return {user.id}
    if user.role == "marketing_manager":
        return set()

    if user.role == "first_line_manager":
        stmt = select(User.id).where(User.manager_id == user.id, User.role == "rep")
        if not include_inactive:
            stmt = stmt.where(User.is_active.is_(True), User.deactivated_at.is_(None))
        return set(db.execute(stmt).scalars().all())

    if user.role == "business_unit_manager":
        # Direct reps under BUM + reps under BUM's FLMs
        direct_stmt = select(User.id, User.role).where(User.manager_id == user.id)
        if not include_inactive:
            direct_stmt = direct_stmt.where(User.is_active.is_(True), User.deactivated_at.is_(None))
        direct_rows = db.execute(direct_stmt).all()
        direct_rep_ids = {r.id for r in direct_rows if r.role == "rep"}
        flm_ids = [r.id for r in direct_rows if r.role == "first_line_manager"]

        indirect_rep_ids: set[uuid.UUID] = set()
        if flm_ids:
            rep_stmt = select(User.id).where(User.manager_id.in_(flm_ids), User.role == "rep")
            if not include_inactive:
                rep_stmt = rep_stmt.where(User.is_active.is_(True), User.deactivated_at.is_(None))
            indirect_rep_ids = set(db.execute(rep_stmt).scalars().all())

        return direct_rep_ids | indirect_rep_ids

    return set()


def is_rep_in_scope(db: Session, actor: User, rep_id: uuid.UUID, *, include_inactive: bool = True) -> bool:
    """Return True if `rep_id` is within `actor`'s organizational scope."""
    scoped = get_scoped_rep_ids(db, actor, include_inactive=include_inactive)
    if scoped is None:
        return True
    return rep_id in scoped


def get_scoped_flm_ids(
    db: Session,
    user: User,
    *,
    include_inactive: bool = True,
) -> set[uuid.UUID] | None:
    """Return FLM user IDs within `user`'s organizational scope, or None for global (admin) access."""
    if user.role == "admin":
        return None
    if user.role == "first_line_manager":
        return {user.id}
    if user.role == "business_unit_manager":
        stmt = select(User.id).where(
            User.manager_id == user.id,
            User.role == "first_line_manager",
        )
        if not include_inactive:
            stmt = stmt.where(User.is_active.is_(True), User.deactivated_at.is_(None))
        return set(db.execute(stmt).scalars().all())
    return set()


def get_role_permission_config(db: Session, role: str) -> RolePermissionConfig | None:
    """Fetch centralized RolePermissionConfig; FLM & BUM share `manager_shared` when configured."""
    if role in MANAGER_ROLES:
        shared = db.execute(
            select(RolePermissionConfig).where(RolePermissionConfig.role_key == MANAGER_SHARED_ROLE_KEY)
        ).scalar_one_or_none()
        if shared is not None:
            return shared
    return db.execute(
        select(RolePermissionConfig).where(RolePermissionConfig.role_key == role)
    ).scalar_one_or_none()


def get_effective_permissions(
    db: Session,
    user: User,
    user_perm: UserPermission | None = None,
) -> dict:
    """Resolve effective permissions combining centralized RolePermissionConfig and UserPermission."""
    if user.role == "admin":
        defaults = UserPermission.get_defaults_for_role("admin")
        return {
            "pages": list(defaults.get("pages", [])),
            "can_edit_prices": True,
            "can_approve_invoices": True,
            "can_export": True,
            "can_delete_data": True,
            "can_transfer_doctor": True,
        }

    defaults = UserPermission.get_defaults_for_role(user.role)
    role_cfg = get_role_permission_config(db, user.role)
    admin_only_pages = set(ALL_ADMIN_ONLY_PAGES)
    grantable_pages = set(ALL_OPERATIONAL_PAGES)

    if role_cfg is not None:
        base_pages = [p for p in (role_cfg.pages or []) if p not in admin_only_pages]
        base_edit = bool(role_cfg.can_edit_prices)
        base_approve = bool(role_cfg.can_approve_invoices)
        base_export = bool(role_cfg.can_export)
        base_delete = bool(role_cfg.can_delete_data)
        base_transfer = bool(role_cfg.can_transfer_doctor)
    else:
        base_pages = [p for p in defaults.get("pages", []) if p not in admin_only_pages]
        base_edit = bool(defaults.get("can_edit_prices", False))
        base_approve = bool(defaults.get("can_approve_invoices", False))
        base_export = bool(defaults.get("can_export", False))
        base_delete = bool(defaults.get("can_delete_data", False))
        base_transfer = bool(defaults.get("can_transfer_doctor", False))

    if user_perm is not None:
        # Per-user Admin-configured permissions are authoritative; explicit True/False values
        # and explicit empty lists are preserved without role-ceiling masking.
        raw_pages = user_perm.pages if user_perm.pages is not None else base_pages
        pages = [p for p in raw_pages if p in grantable_pages and p not in admin_only_pages]
        can_edit = bool(user_perm.can_edit_prices)
        can_approve = bool(user_perm.can_approve_invoices)
        can_export = bool(user_perm.can_export)
        can_delete = bool(user_perm.can_delete_data)
        can_transfer = bool(getattr(user_perm, "can_transfer_doctor", base_transfer))
    else:
        pages = base_pages
        can_edit = base_edit
        can_approve = base_approve
        can_export = base_export
        can_delete = base_delete
        can_transfer = base_transfer

    return {
        "pages": pages,
        "can_edit_prices": can_edit,
        "can_approve_invoices": can_approve,
        "can_export": can_export,
        "can_delete_data": can_delete,
        "can_transfer_doctor": can_transfer,
    }


def has_effective_permission(db: Session, user: User, flag: str) -> bool:
    """Return True if `user` is Admin or has the given effective action permission."""
    if user.role == "admin":
        return True
    perm = db.execute(select(UserPermission).where(UserPermission.user_id == user.id)).scalar_one_or_none()
    effective = get_effective_permissions(db, user, perm)
    return bool(effective.get(flag, False))


def has_effective_page(db: Session, user: User, page: str) -> bool:
    """Return True if `user` is Admin or has access to the given workspace page."""
    if user.role == "admin":
        return True
    perm = db.execute(select(UserPermission).where(UserPermission.user_id == user.id)).scalar_one_or_none()
    effective = get_effective_permissions(db, user, perm)
    return page in (effective.get("pages") or [])


def can_user_transfer_doctor(db: Session, user: User) -> bool:
    """Return True if `user` is permitted to transfer doctors (Admin or explicit effective permission)."""
    return has_effective_permission(db, user, "can_transfer_doctor")
