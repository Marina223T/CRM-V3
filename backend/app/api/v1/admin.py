import math
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin
from app.api.v1.auth import _serialize_user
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
    UpdateEmployeeRequest,
    UpdatePermissionsRequest,
    UserListResponse,
)
from app.schemas.auth import StandardResponse, UserPermissionsSchema, UserResponse
from app.services import admin_dashboard_service, admin_service

router = APIRouter(prefix="/admin", tags=["Admin Management"])


def _serialize_invitation(inv: Invitation) -> InvitationResponse:
    user = inv.user
    return InvitationResponse(
        id=str(inv.id),
        user_id=str(inv.user_id),
        email=user.email if user else "",
        role=inv.role,
        manager_id=str(inv.manager_id) if inv.manager_id else None,
        region=inv.region,
        business_unit=inv.business_unit,
        expires_at=inv.expires_at,
        accepted_at=inv.accepted_at,
        revoked_at=inv.revoked_at,
        created_at=inv.created_at,
    )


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
        business_unit=payload.business_unit,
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
        business_unit=payload.business_unit,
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
        items=[_serialize_user(u) for u in users],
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
    return _serialize_user(user)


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
        business_unit=payload.business_unit,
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
                ),
                "ceilings": r["ceilings"],
                "allowed_pages": r["allowed_pages"],
            }
            for r in definitions["roles"]
        ],
    )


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

