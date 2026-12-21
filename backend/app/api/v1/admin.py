import csv
import io
import json
import math
import uuid
from datetime import date, datetime, time, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin
from app.api.v1.auth import _serialize_user
from app.models.audit_log import AuditLog
from app.models.invitation import Invitation
from app.models.user import User
from app.models.user_permission import UserPermission
from app.schemas.admin import (
    AdminDashboardResponse,
    ApproveRegistrationRequest,
    CreateInvitationRequest,
    HierarchyNode,
    HierarchyResponse,
    InvitationResponse,
    PendingRegistrationItem,
    PermissionDefinitionsResponse,
    ReassignManagerRequest,
    RejectRegistrationRequest,
    RolePermissionConfigItem,
    RolePermissionConfigListResponse,
    UpdateEmployeeRequest,
    UpdatePermissionsRequest,
    UpdateRolePermissionConfigRequest,
    UserListResponse,
)
from app.schemas.auth import LatestInvitationSummary, StandardResponse, UserPermissionsSchema, UserResponse
from app.services import admin_dashboard_service, admin_service

router = APIRouter(prefix="/admin", tags=["Admin Management"])


@router.post("/email/test")
def send_test_email(
    payload: dict,
    current_user: User = Depends(require_admin),
):
    """Admin-only endpoint to send a real test email and return the provider response."""
    from pydantic import EmailStr, TypeAdapter
    from app.services.email_service import EmailDeliveryError, EmailService

    raw_to = (payload or {}).get("to_email")
    if not raw_to:
        raise HTTPException(status_code=400, detail="to_email is required.")
    to_email = TypeAdapter(EmailStr).validate_python(raw_to)
    try:
        return EmailService.send_test_email(str(to_email))
    except EmailDeliveryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _serialize_invitation(inv: Invitation) -> InvitationResponse:
    user = inv.user
    return InvitationResponse(
        id=str(inv.id),
        user_id=str(inv.user_id),
        email=user.email if user else "",
        role=inv.role,
        manager_id=str(inv.manager_id) if inv.manager_id else None,
        region=inv.region,
        expires_at=inv.expires_at,
        accepted_at=inv.accepted_at,
        revoked_at=inv.revoked_at,
        created_at=inv.created_at,
        invitation_status=admin_service.compute_invitation_status(inv),
        delivery_status=getattr(inv, "delivery_status", "pending") or "pending",
        last_delivery_attempt_at=getattr(inv, "last_delivery_attempt_at", None),
        delivery_error=getattr(inv, "delivery_error", None),
    )


def _serialize_users_with_invitations(db: Session, users: list[User]) -> list[UserResponse]:
    serialized = [_serialize_user(u) for u in users]
    if not users:
        return serialized

    user_ids = [u.id for u in users]
    invs = (
        db.execute(
            select(Invitation)
            .where(Invitation.user_id.in_(user_ids))
            .order_by(Invitation.created_at.desc())
        )
        .scalars()
        .all()
    )
    latest_by_user: dict[str, Invitation] = {}
    for inv in invs:
        uid = str(inv.user_id)
        if uid not in latest_by_user:
            latest_by_user[uid] = inv

    for item in serialized:
        inv = latest_by_user.get(item.id)
        if inv is not None:
            item.latest_invitation = LatestInvitationSummary(
                id=str(inv.id),
                status=admin_service.compute_invitation_status(inv),
                delivery_status=getattr(inv, "delivery_status", "pending") or "pending",
                delivery_error=getattr(inv, "delivery_error", None),
                last_delivery_attempt_at=getattr(inv, "last_delivery_attempt_at", None),
                expires_at=inv.expires_at,
                accepted_at=inv.accepted_at,
                created_at=inv.created_at,
            )
    return serialized


# ─────────────────────────────────────────────────────────────────────────────
# Invitations & Registrations (Phase 1B Integration)
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/invitations", response_model=InvitationResponse, status_code=status.HTTP_201_CREATED)
def create_invitation(
    payload: CreateInvitationRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    perms_dict = {}
    if payload.pages is not None:
        perms_dict["pages"] = payload.pages
    if payload.can_edit_prices is not None:
        perms_dict["can_edit_prices"] = payload.can_edit_prices
    if payload.can_approve_invoices is not None:
        perms_dict["can_approve_invoices"] = payload.can_approve_invoices
    if payload.can_export is not None:
        perms_dict["can_export"] = payload.can_export
    if payload.can_delete_data is not None:
        perms_dict["can_delete_data"] = payload.can_delete_data

    invitation, _ = admin_service.create_employee_invitation(
        db=db,
        admin_user=admin_user,
        email=payload.email,
        full_name=payload.full_name,
        role=payload.role,
        manager_id=payload.manager_id,
        region=payload.region,
        permissions_dict=perms_dict if perms_dict else None,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return _serialize_invitation(invitation)


@router.post("/invitations/{invitation_id}/resend", response_model=InvitationResponse)
def resend_invitation(
    invitation_id: uuid.UUID,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    new_inv, _ = admin_service.resend_employee_invitation(
        db=db,
        admin_user=admin_user,
        invitation_id=invitation_id,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return _serialize_invitation(new_inv)


@router.post("/users/{user_id}/resend-invitation", response_model=InvitationResponse)
def resend_user_invitation(
    user_id: uuid.UUID,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    new_inv, _ = admin_service.resend_user_invitation(
        db=db,
        admin_user=admin_user,
        user_id=user_id,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return _serialize_invitation(new_inv)


@router.post("/invitations/{invitation_id}/revoke", response_model=StandardResponse)
def revoke_invitation(
    invitation_id: uuid.UUID,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    admin_service.revoke_employee_invitation(
        db=db,
        admin_user=admin_user,
        invitation_id=invitation_id,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return StandardResponse(message="Invitation revoked successfully.")


@router.get("/registrations/pending", response_model=list[PendingRegistrationItem])
def get_pending_registrations(
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    users = admin_service.list_pending_registrations(db=db, admin_user=admin_user)
    return [
        PendingRegistrationItem(
            id=str(u.id),
            email=u.email,
            full_name=u.full_name,
            phone=u.phone,
            created_at=u.created_at,
            is_email_verified=u.is_email_verified,
            approval_status=u.approval_status,
        )
        for u in users
    ]


@router.post("/registrations/{user_id}/approve", response_model=UserResponse)
def approve_registration(
    user_id: uuid.UUID,
    payload: ApproveRegistrationRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    user = admin_service.approve_user_registration(
        db=db,
        admin_user=admin_user,
        user_id=user_id,
        manager_id=payload.manager_id,
        region=payload.region,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return _serialize_user(user)


@router.post("/registrations/{user_id}/reject", response_model=UserResponse)
def reject_registration(
    user_id: uuid.UUID,
    payload: RejectRegistrationRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    user = admin_service.reject_user_registration(
        db=db,
        admin_user=admin_user,
        user_id=user_id,
        reason=payload.reason,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return _serialize_user(user)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 1C: Employee & Permission Management Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/users", response_model=UserListResponse)
def get_users_list(
    search: str | None = Query(default=None),
    role: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    approval_status: str | None = Query(default=None),
    manager_id: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    users, total = admin_service.list_users(
        db=db,
        admin_user=admin_user,
        search=search,
        role=role,
        is_active=is_active,
        approval_status=approval_status,
        manager_id=manager_id,
        page=page,
        page_size=page_size,
    )
    total_pages = math.ceil(total / page_size) if total > 0 else 1
    return UserListResponse(
        items=_serialize_users_with_invitations(db, users),
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/users/{user_id}", response_model=UserResponse)
def get_user(
    user_id: uuid.UUID,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = admin_service.get_user_details(db=db, admin_user=admin_user, user_id=user_id)
    return _serialize_users_with_invitations(db, [user])[0]


@router.put("/users/{user_id}", response_model=UserResponse)
def update_user(
    user_id: uuid.UUID,
    payload: UpdateEmployeeRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    user = admin_service.update_employee(
        db=db,
        admin_user=admin_user,
        user_id=user_id,
        full_name=payload.full_name,
        phone=payload.phone,
        role=payload.role,
        manager_id=payload.manager_id,
        region=payload.region,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return _serialize_user(user)


@router.post("/users/{user_id}/activate", response_model=UserResponse)
def activate_user(
    user_id: uuid.UUID,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    user = admin_service.activate_employee(
        db=db,
        admin_user=admin_user,
        user_id=user_id,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return _serialize_user(user)


@router.post("/users/{user_id}/deactivate", response_model=UserResponse)
def deactivate_user(
    user_id: uuid.UUID,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    user = admin_service.deactivate_employee(
        db=db,
        admin_user=admin_user,
        user_id=user_id,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return _serialize_user(user)


@router.post("/users/{user_id}/manager", response_model=UserResponse)
def reassign_user_manager(
    user_id: uuid.UUID,
    payload: ReassignManagerRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    user = admin_service.reassign_manager(
        db=db,
        admin_user=admin_user,
        user_id=user_id,
        manager_id=payload.manager_id,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return _serialize_user(user)


@router.put("/users/{user_id}/permissions", response_model=UserPermissionsSchema)
def update_permissions(
    user_id: uuid.UUID,
    payload: UpdatePermissionsRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    perms_dict = payload.model_dump(exclude_unset=True)

    perm = admin_service.update_user_permissions(
        db=db,
        admin_user=admin_user,
        user_id=user_id,
        permissions_dict=perms_dict,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return UserPermissionsSchema(
        pages=perm.pages or [],
        can_edit_prices=perm.can_edit_prices,
        can_approve_invoices=perm.can_approve_invoices,
        can_export=perm.can_export,
        can_delete_data=perm.can_delete_data,
        can_transfer_doctor=getattr(perm, "can_transfer_doctor", False),
    )


@router.get("/hierarchy", response_model=HierarchyResponse)
def get_hierarchy(
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    roots = admin_service.get_reporting_hierarchy(db=db, admin_user=admin_user)
    return HierarchyResponse(nodes=roots)


@router.get("/permissions", response_model=PermissionDefinitionsResponse)
def get_permission_definitions(
    admin_user: User = Depends(require_admin),
):
    definitions = admin_service.get_permission_definitions(admin_user=admin_user)
    return PermissionDefinitionsResponse(
        all_pages=definitions["all_pages"],
        roles=[
            {
                "role": r["role"],
                "defaults": UserPermissionsSchema(
                    pages=r["defaults"].get("pages", []),
                    can_edit_prices=r["defaults"].get("can_edit_prices", False),
                    can_approve_invoices=r["defaults"].get("can_approve_invoices", False),
                    can_export=r["defaults"].get("can_export", False),
                    can_delete_data=r["defaults"].get("can_delete_data", False),
                    can_transfer_doctor=r["defaults"].get("can_transfer_doctor", False),
                ),
                "ceilings": r["ceilings"],
                "allowed_pages": r["allowed_pages"],
            }
            for r in definitions["roles"]
        ],
    )


@router.get("/role-permissions", response_model=RolePermissionConfigListResponse)
def get_role_permissions(
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    data = admin_service.get_role_permission_configs(db=db, admin_user=admin_user)
    return RolePermissionConfigListResponse(
        all_pages=data["all_pages"],
        configs=[RolePermissionConfigItem(**c) for c in data["configs"]],
    )


@router.put("/role-permissions/{role_key}", response_model=RolePermissionConfigItem)
def update_role_permission(
    role_key: str,
    payload: UpdateRolePermissionConfigRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    updated = admin_service.update_role_permission_config(
        db=db,
        admin_user=admin_user,
        role_key=role_key,
        payload_dict=payload.model_dump(exclude_unset=True),
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()
    return RolePermissionConfigItem(**updated)


@router.get("/dashboard", response_model=AdminDashboardResponse)
def get_admin_dashboard(
    date_range: str = Query("month", description="Date range: month, quarter, year, or custom"),
    start_date: str | None = Query(None, description="Start date (YYYY-MM-DD) for custom range"),
    end_date: str | None = Query(None, description="End date (YYYY-MM-DD) for custom range"),
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """
    Authoritative Admin Dashboard metrics:
    - Invoice-based Net Revenue (Eligible Invoices minus Approved Returns/Credits)
    - Sell-out KPI (distributor secondary sales net of returns)
    - Doctor Visit Frequency (completed visits, distinct HCPs, average frequency, buckets)
    - Product Commercial Performance Matrix (by Product/Drug under Business Units)
    - Collections, Overdue, Action Center, Pacing, Leaderboard, Activities
    """
    return admin_dashboard_service.get_admin_dashboard_metrics(
        db=db,
        date_range=date_range,
        start_date_str=start_date,
        end_date_str=end_date,
    )


def _build_audit_logs_query(
    db: Session,
    actor_id: Optional[uuid.UUID] = None,
    action: Optional[str] = None,
    entity_type: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    search: Optional[str] = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
):
    cairo = ZoneInfo("Africa/Cairo")
    q = db.query(AuditLog, User).outerjoin(User, User.id == AuditLog.actor_id)
    if actor_id:
        q = q.filter(AuditLog.actor_id == actor_id)
    if action and action.strip():
        q = q.filter(func.lower(AuditLog.action).like(f"%{action.strip().lower()}%"))
    if entity_type and entity_type.strip():
        q = q.filter(func.lower(AuditLog.target_type) == entity_type.strip().lower())
    if start_date:
        start_dt = datetime.combine(start_date, time.min, tzinfo=cairo).astimezone(timezone.utc)
        q = q.filter(AuditLog.created_at >= start_dt)
    if end_date:
        end_dt = datetime.combine(end_date, time.max, tzinfo=cairo).astimezone(timezone.utc)
        q = q.filter(AuditLog.created_at <= end_dt)
    if search and search.strip():
        term = f"%{search.strip().lower()}%"
        q = q.filter(
            or_(
                func.lower(AuditLog.action).like(term),
                func.lower(func.coalesce(AuditLog.target_type, "")).like(term),
                func.lower(func.coalesce(AuditLog.target_id, "")).like(term),
                func.lower(func.coalesce(User.full_name, "")).like(term),
                func.lower(func.coalesce(User.email, "")).like(term),
                func.lower(cast(AuditLog.new_value, String)).like(term),
            )
        )

    sort_col = AuditLog.action if sort_by == "action" else (AuditLog.target_type if sort_by == "entity_type" else AuditLog.created_at)
    q = q.order_by(sort_col.asc() if sort_dir.lower() == "asc" else sort_col.desc(), AuditLog.id.desc())
    return q


def _serialize_audit_row(log: AuditLog, actor: Optional[User]) -> dict:
    return {
        "id": log.id,
        "actor_id": str(log.actor_id) if log.actor_id else None,
        "actor_name": actor.full_name if actor else "System",
        "actor_email": actor.email if actor else None,
        "actor_role": actor.role if actor else None,
        "action": log.action,
        "entity_type": log.target_type,
        "entity_id": log.target_id,
        "before": log.old_value,
        "after": log.new_value,
        "ip_address": str(log.ip_address) if log.ip_address else None,
        "created_at": log.created_at.isoformat() if log.created_at else None,
    }


@router.get("/audit-logs")
def list_audit_logs(
    actor_id: Optional[uuid.UUID] = Query(None),
    action: Optional[str] = Query(None),
    entity_type: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("created_at", pattern="^(created_at|action|entity_type)$"),
    sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    q = _build_audit_logs_query(db, actor_id, action, entity_type, start_date, end_date, search, sort_by, sort_dir)
    total = q.count()
    rows = q.offset((page - 1) * page_size).limit(page_size).all()
    return {
        "items": [_serialize_audit_row(log, actor) for log, actor in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": math.ceil(total / page_size) if total > 0 else 1,
    }


@router.get("/audit-logs/export")
def export_audit_logs_csv(
    actor_id: Optional[uuid.UUID] = Query(None),
    action: Optional[str] = Query(None),
    entity_type: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("created_at", pattern="^(created_at|action|entity_type)$"),
    sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    from app.services.org_scope import has_effective_permission

    if not has_effective_permission(db, current_user, "can_export"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You don't have permission to export data.",
        )
    q = _build_audit_logs_query(db, actor_id, action, entity_type, start_date, end_date, search, sort_by, sort_dir)
    rows = q.limit(5000).all()

    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(["ID", "When (UTC)", "Actor Name", "Actor Email", "Actor Role", "Action", "Entity Type", "Entity ID", "Before", "After", "IP Address"])
    for log, actor in rows:
        writer.writerow([
            log.id,
            log.created_at.isoformat() if log.created_at else "",
            actor.full_name if actor else "System",
            actor.email if actor else "",
            actor.role if actor else "",
            log.action,
            log.target_type or "",
            log.target_id or "",
            json.dumps(log.old_value, ensure_ascii=False) if log.old_value is not None else "",
            json.dumps(log.new_value, ensure_ascii=False) if log.new_value is not None else "",
            str(log.ip_address) if log.ip_address else "",
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="audit_logs.csv"'},
    )

