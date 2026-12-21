import uuid
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException, status
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import generate_secure_token
from app.models.invitation import Invitation
from app.models.session import SessionModel
from app.models.user import User
from app.models.user_permission import (
    ALL_PAGES,
    DEFAULT_ROLE_PERMISSIONS,
    ROLE_ALLOWED_PAGES,
    ROLE_PERMISSION_CEILINGS,
    UserPermission,
)
from app.services.audit_service import log_action
from app.services.email_service import EmailDeliveryError, EmailService

HIERARCHY_ADVISORY_LOCK_ID = 42424243


def _get_utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _acquire_hierarchy_lock(db: Session) -> None:
    """Acquire transaction-level PostgreSQL advisory lock for hierarchy and reporting mutation safety."""
    db.execute(text(f"SELECT pg_advisory_xact_lock({HIERARCHY_ADVISORY_LOCK_ID})"))


def _validate_manager_hierarchy(
    db: Session,
    employee_role: str,
    manager_id: uuid.UUID | None,
    employee_id: uuid.UUID | None = None,
) -> None:
    if manager_id is None:
        if employee_role in ("admin", "marketing_manager"):
            return
        # Nullable manager is allowed for pending/unassigned positions
        return

    if employee_id and manager_id == employee_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An employee cannot be their own manager.",
        )

    manager = db.get(User, manager_id)
    if not manager:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Assigned manager not found.",
        )

    if not manager.is_active or manager.deactivated_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot assign an inactive manager.",
        )

    # Valid reporting lines according to Navigen hierarchy rules:
    # admin: no manager (NULL)
    # business_unit_manager: reports to admin
    # first_line_manager: reports to BUM or admin (explicit exception)
    # marketing_manager: reports directly to admin
    # rep: reports to FLM or admin (explicit exception)
    if employee_role == "admin":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An Administrator cannot have a reporting manager.",
        )
    elif employee_role == "business_unit_manager":
        if manager.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A Business Unit Manager must report directly to an Administrator.",
            )
    elif employee_role == "marketing_manager":
        if manager.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A Marketing Manager must report directly to an Administrator.",
            )
    elif employee_role == "first_line_manager":
        if manager.role not in ("business_unit_manager", "admin"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A First Line Manager must report to a Business Unit Manager or an Administrator.",
            )
    elif employee_role == "rep":
        if manager.role not in ("first_line_manager", "business_unit_manager", "admin"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A Medical Representative must report to a First Line Manager, Business Unit Manager, or Administrator.",
            )

    # Circular hierarchy detection if employee exists
    if employee_id:
        curr_id = manager.manager_id
        visited = {employee_id, manager_id}
        while curr_id:
            if curr_id in visited:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Circular reporting relationship detected.",
                )
            visited.add(curr_id)
            ancestor = db.get(User, curr_id)
            if not ancestor:
                break
            curr_id = ancestor.manager_id


def create_employee_invitation(
    db: Session,
    admin_user: User,
    email: str,
    full_name: str,
    role: str,
    manager_id: str | None = None,
    region: str | None = None,
    permissions_dict: dict | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[Invitation, str]:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can invite new employees.",
        )

    clean_email = email.strip().lower()
    mgr_uuid = uuid.UUID(manager_id) if manager_id else None

    _acquire_hierarchy_lock(db)
    _validate_manager_hierarchy(db, role, mgr_uuid)

    effective_perms = UserPermission.get_defaults_for_role(role)
    if permissions_dict:
        effective_perms.update({k: v for k, v in permissions_dict.items() if v is not None})

    user = db.execute(
        select(User).where(User.email == clean_email).with_for_update()
    ).scalar_one_or_none()

    if user:
        if user.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email address is already active in the system.",
            )
        user.full_name = full_name.strip()
        user.role = role
        user.manager_id = mgr_uuid
        user.region = region.strip() if region else None
        user.approval_status = "approved"

        db.execute(
            update(Invitation)
            .where(
                Invitation.user_id == user.id,
                Invitation.accepted_at.is_(None),
                Invitation.revoked_at.is_(None),
            )
            .values(
                revoked_at=_get_utc_now(),
                revoked_by_id=admin_user.id,
            )
        )
    else:
        user = User(
            email=clean_email,
            full_name=full_name.strip(),
            role=role,
            manager_id=mgr_uuid,
            region=region.strip() if region else None,
            is_active=False,
            is_email_verified=False,
            approval_status="approved",
            registration_source="admin_invitation",
            password_hash=None,
        )
        db.add(user)
        db.flush()

    raw_token, token_hash = generate_secure_token()
    expires_at = _get_utc_now() + timedelta(hours=settings.INVITATION_EXPIRY_HOURS)

    invitation = Invitation(
        user_id=user.id,
        token_hash=token_hash,
        invited_by_id=admin_user.id,
        role=role,
        manager_id=mgr_uuid,
        region=user.region,
        expires_at=expires_at,
        created_at=_get_utc_now(),
    )
    db.add(invitation)

    perm_record = db.execute(
        select(UserPermission).where(UserPermission.user_id == user.id)
    ).scalar_one_or_none()

    if perm_record:
        perm_record.pages = effective_perms.get("pages", [])
        perm_record.can_edit_prices = effective_perms.get("can_edit_prices", False)
        perm_record.can_approve_invoices = effective_perms.get("can_approve_invoices", False)
        perm_record.can_export = effective_perms.get("can_export", False)
        perm_record.can_delete_data = effective_perms.get("can_delete_data", False)
    else:
        perm_record = UserPermission(
            user_id=user.id,
            pages=effective_perms.get("pages", []),
            can_edit_prices=effective_perms.get("can_edit_prices", False),
            can_approve_invoices=effective_perms.get("can_approve_invoices", False),
            can_export=effective_perms.get("can_export", False),
            can_delete_data=effective_perms.get("can_delete_data", False),
        )
        db.add(perm_record)

    db.flush()

    log_action(
        db=db,
        action="invitation_created",
        actor_id=admin_user.id,
        target_type="Invitation",
        target_id=str(invitation.id),
        new_value={
            "recipient_email": clean_email,
            "role": role,
            "manager_id": str(mgr_uuid) if mgr_uuid else None,
            "region": user.region,
            "expires_at": expires_at.isoformat(),
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )

    _attempt_send_invitation(
        db=db,
        invitation=invitation,
        admin_user=admin_user,
        to_email=clean_email,
        full_name=full_name,
        raw_token=raw_token,
        role_display=role,
        ip_address=ip_address,
        user_agent=user_agent,
    )

    return invitation, raw_token


def compute_invitation_status(inv: Invitation) -> str:
    if inv.accepted_at is not None:
        return "Accepted"
    exp = inv.expires_at
    if exp is not None:
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= _get_utc_now():
            return "Expired"
    ds = (getattr(inv, "delivery_status", None) or "pending").lower()
    if ds == "sent":
        return "Sent"
    if ds == "delivery_failed":
        return "Delivery Failed"
    return "Pending"


def _sanitize_delivery_error(raw: str) -> str:
    msg = str(raw or "Email delivery failed.")
    if settings.SMTP_PASSWORD:
        msg = msg.replace(settings.SMTP_PASSWORD, "***")
    return msg[:300]


def _attempt_send_invitation(
    db: Session,
    invitation: Invitation,
    admin_user: User,
    to_email: str,
    full_name: str,
    raw_token: str,
    role_display: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> None:
    invitation.last_delivery_attempt_at = _get_utc_now()
    try:
        EmailService.send_invitation(
            to_email=to_email,
            full_name=full_name,
            raw_token=raw_token,
            role_display=role_display,
        )
        invitation.delivery_status = "sent"
        invitation.delivery_error = None
        db.flush()
        log_action(
            db=db,
            action="invitation_email_sent",
            actor_id=admin_user.id,
            target_type="Invitation",
            target_id=str(invitation.id),
            new_value={"delivery_status": "sent"},
            ip_address=ip_address,
            user_agent=user_agent,
        )
    except EmailDeliveryError as exc:
        safe_err = _sanitize_delivery_error(str(exc))
        invitation.delivery_status = "delivery_failed"
        invitation.delivery_error = safe_err
        db.flush()
        log_action(
            db=db,
            action="invitation_email_failed",
            actor_id=admin_user.id,
            target_type="Invitation",
            target_id=str(invitation.id),
            new_value={"delivery_status": "delivery_failed", "delivery_error": safe_err},
            ip_address=ip_address,
            user_agent=user_agent,
        )


def resend_employee_invitation(
    db: Session,
    admin_user: User,
    invitation_id: uuid.UUID,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[Invitation, str]:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can manage invitations.",
        )

    old_inv = db.execute(
        select(Invitation).where(Invitation.id == invitation_id).with_for_update()
    ).scalar_one_or_none()

    if not old_inv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation record not found.",
        )

    if old_inv.accepted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot resend an invitation that has already been accepted.",
        )

    old_inv.revoked_at = _get_utc_now()
    old_inv.revoked_by_id = admin_user.id
    db.flush()

    user = old_inv.user
    raw_token, token_hash = generate_secure_token()
    expires_at = _get_utc_now() + timedelta(hours=settings.INVITATION_EXPIRY_HOURS)

    new_inv = Invitation(
        user_id=old_inv.user_id,
        token_hash=token_hash,
        invited_by_id=admin_user.id,
        role=user.role if user else old_inv.role,
        manager_id=user.manager_id if user else old_inv.manager_id,
        region=user.region if user else old_inv.region,
        expires_at=expires_at,
        created_at=_get_utc_now(),
    )
    db.add(new_inv)
    db.flush()

    log_action(
        db=db,
        action="invitation_resent",
        actor_id=admin_user.id,
        target_type="Invitation",
        target_id=str(new_inv.id),
        old_value={"revoked_invitation_id": str(old_inv.id)},
        new_value={"new_invitation_id": str(new_inv.id), "expires_at": expires_at.isoformat()},
        ip_address=ip_address,
        user_agent=user_agent,
    )

    recipient_email = user.email if user else ""
    recipient_name = user.full_name if user else "Employee"
    _attempt_send_invitation(
        db=db,
        invitation=new_inv,
        admin_user=admin_user,
        to_email=recipient_email,
        full_name=recipient_name,
        raw_token=raw_token,
        role_display=new_inv.role,
        ip_address=ip_address,
        user_agent=user_agent,
    )

    return new_inv, raw_token


def resend_user_invitation(
    db: Session,
    admin_user: User,
    user_id: uuid.UUID,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[Invitation, str]:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can manage invitations.",
        )

    user = db.execute(select(User).where(User.id == user_id).with_for_update()).scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee not found.",
        )

    if user.is_active and user.is_email_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Employee account is already active and email-verified.",
        )

    # Revoke any previously active (non-accepted, non-revoked) invitations for this user
    prev_invs = (
        db.execute(
            select(Invitation)
            .where(
                Invitation.user_id == user.id,
                Invitation.accepted_at.is_(None),
                Invitation.revoked_at.is_(None),
            )
            .with_for_update()
        )
        .scalars()
        .all()
    )
    now = _get_utc_now()
    revoked_ids = []
    for old_inv in prev_invs:
        old_inv.revoked_at = now
        old_inv.revoked_by_id = admin_user.id
        revoked_ids.append(str(old_inv.id))
    db.flush()

    raw_token, token_hash = generate_secure_token()
    expires_at = now + timedelta(hours=settings.INVITATION_EXPIRY_HOURS)

    new_inv = Invitation(
        user_id=user.id,
        token_hash=token_hash,
        invited_by_id=admin_user.id,
        role=user.role,
        manager_id=user.manager_id,
        region=user.region,
        expires_at=expires_at,
        created_at=now,
        delivery_status="pending",
    )
    db.add(new_inv)
    db.flush()

    log_action(
        db=db,
        action="invitation_resent",
        actor_id=admin_user.id,
        target_type="Invitation",
        target_id=str(new_inv.id),
        old_value={"revoked_invitation_ids": revoked_ids},
        new_value={"new_invitation_id": str(new_inv.id), "user_id": str(user.id), "expires_at": expires_at.isoformat()},
        ip_address=ip_address,
        user_agent=user_agent,
    )

    _attempt_send_invitation(
        db=db,
        invitation=new_inv,
        admin_user=admin_user,
        to_email=user.email,
        full_name=user.full_name,
        raw_token=raw_token,
        role_display=user.role,
        ip_address=ip_address,
        user_agent=user_agent,
    )

    return new_inv, raw_token


def revoke_employee_invitation(
    db: Session,
    admin_user: User,
    invitation_id: uuid.UUID,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> None:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can revoke invitations.",
        )

    inv = db.execute(
        select(Invitation).where(Invitation.id == invitation_id).with_for_update()
    ).scalar_one_or_none()

    if not inv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation record not found.",
        )

    if inv.accepted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot revoke an already accepted invitation.",
        )

    if inv.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation has already been revoked.",
        )

    inv.revoked_at = _get_utc_now()
    inv.revoked_by_id = admin_user.id
    db.flush()

    log_action(
        db=db,
        action="invitation_revoked",
        actor_id=admin_user.id,
        target_type="Invitation",
        target_id=str(inv.id),
        ip_address=ip_address,
        user_agent=user_agent,
    )


def list_pending_registrations(db: Session, admin_user: User) -> list[User]:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can list pending applicant registrations.",
        )
    return db.execute(
        select(User)
        .where(User.approval_status == "pending")
        .order_by(User.created_at.desc())
    ).scalars().all()


def approve_user_registration(
    db: Session,
    admin_user: User,
    user_id: uuid.UUID,
    manager_id: str | None = None,
    region: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can approve account registrations.",
        )

    user = db.execute(
        select(User).where(User.id == user_id).with_for_update()
    ).scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Registration request not found.",
        )

    if not user.is_email_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot approve user: Email verification must be completed first.",
        )

    if user.approval_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"User is not in pending status (current status: {user.approval_status}).",
        )

    mgr_uuid = uuid.UUID(manager_id) if manager_id else None
    if mgr_uuid:
        _acquire_hierarchy_lock(db)
        _validate_manager_hierarchy(db, user.role, mgr_uuid, user.id)
        user.manager_id = mgr_uuid

    if region:
        user.region = region.strip()

    user.approval_status = "approved"
    user.is_active = True
    user.approved_by_id = admin_user.id
    user.updated_by_id = admin_user.id
    db.flush()

    log_action(
        db=db,
        action="user_registration_approved",
        actor_id=admin_user.id,
        target_type="User",
        target_id=str(user.id),
        new_value={"approval_status": "approved", "is_active": True},
        ip_address=ip_address,
        user_agent=user_agent,
    )

    return user


def reject_user_registration(
    db: Session,
    admin_user: User,
    user_id: uuid.UUID,
    reason: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can reject account registrations.",
        )

    if not reason or not reason.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A rejection reason must be provided.",
        )

    user = db.execute(
        select(User).where(User.id == user_id).with_for_update()
    ).scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Registration request not found.",
        )

    if user.approval_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"User is not in pending status (current status: {user.approval_status}).",
        )

    user.approval_status = "rejected"
    user.is_active = False
    user.rejected_by_id = admin_user.id
    user.updated_by_id = admin_user.id
    user.rejection_reason = reason.strip()
    db.flush()

    log_action(
        db=db,
        action="user_registration_rejected",
        actor_id=admin_user.id,
        target_type="User",
        target_id=str(user.id),
        new_value={"approval_status": "rejected", "rejection_reason": user.rejection_reason},
        ip_address=ip_address,
        user_agent=user_agent,
    )

    return user


# ─────────────────────────────────────────────────────────────────────────────
# Phase 1C: User Management, Permissions, and Hierarchy Services
# ─────────────────────────────────────────────────────────────────────────────

def list_users(
    db: Session,
    admin_user: User,
    search: str | None = None,
    role: str | None = None,
    is_active: bool | None = None,
    approval_status: str | None = None,
    manager_id: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[User], int]:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can list users.",
        )

    query = select(User)

    if search:
        s = f"%{search.strip().lower()}%"
        query = query.where(
            or_(
                func.lower(User.full_name).like(s),
                func.lower(User.email).like(s),
                func.lower(User.phone).like(s),
            )
        )

    if role:
        query = query.where(User.role == role)

    if is_active is not None:
        query = query.where(User.is_active.is_(is_active))

    if approval_status:
        query = query.where(User.approval_status == approval_status)

    if manager_id:
        try:
            mgr_u = uuid.UUID(manager_id)
            query = query.where(User.manager_id == mgr_u)
        except ValueError:
            pass

    count_query = select(func.count()).select_from(query.subquery())
    total = db.scalar(count_query) or 0

    offset = (max(1, page) - 1) * page_size
    users = db.execute(
        query.order_by(User.created_at.desc()).offset(offset).limit(page_size)
    ).scalars().all()

    return users, total


def get_user_details(db: Session, admin_user: User, user_id: uuid.UUID) -> User:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can view employee details.",
        )

    user = db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee not found.",
        )
    return user


def update_employee(
    db: Session,
    admin_user: User,
    user_id: uuid.UUID,
    full_name: str | None = None,
    phone: str | None = None,
    role: str | None = None,
    manager_id: str | None = None,
    region: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can update employee profiles.",
        )

    # Self-modification check: prevent changing own administrative role or manager
    if admin_user.id == user_id:
        if role is not None and role != admin_user.role:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Administrators cannot modify their own role.",
            )

    user = db.execute(select(User).where(User.id == user_id).with_for_update()).scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee not found.",
        )

    old_values = {
        "full_name": user.full_name,
        "phone": user.phone,
        "role": user.role,
        "manager_id": str(user.manager_id) if user.manager_id else None,
        "region": user.region,
    }

    _acquire_hierarchy_lock(db)

    target_role = role if role is not None else user.role
    mgr_uuid = None
    if manager_id is not None:
        mgr_uuid = uuid.UUID(manager_id) if manager_id.strip() else None
    else:
        mgr_uuid = user.manager_id

    # If role changed or manager changed, validate hierarchy
    if role is not None or manager_id is not None:
        _validate_manager_hierarchy(db, target_role, mgr_uuid, user.id)

    # If role is changing, ensure permissions are updated to respect new role ceiling
    if role is not None and role != user.role:
        user.role = role
        # Re-sanitize existing permissions against new role ceilings
        perm = db.execute(select(UserPermission).where(UserPermission.user_id == user.id)).scalar_one_or_none()
        if perm:
            ceilings = ROLE_PERMISSION_CEILINGS.get(role, {})
            allowed_pages = set(ROLE_ALLOWED_PAGES.get(role, []))
            perm.pages = [p for p in (perm.pages or []) if p in allowed_pages]
            if not perm.pages:
                perm.pages = DEFAULT_ROLE_PERMISSIONS.get(role, {}).get("pages", [])
            for key, ceiling in ceilings.items():
                if hasattr(perm, key):
                    current_val = getattr(perm, key)
                    if current_val and not ceiling:
                        setattr(perm, key, False)

    if full_name is not None:
        user.full_name = full_name.strip()
    if phone is not None:
        user.phone = phone.strip() if phone else None
    if manager_id is not None:
        user.manager_id = mgr_uuid
    if region is not None:
        user.region = region.strip() if region else None

    user.updated_by_id = admin_user.id
    db.flush()

    new_values = {
        "full_name": user.full_name,
        "phone": user.phone,
        "role": user.role,
        "manager_id": str(user.manager_id) if user.manager_id else None,
        "region": user.region,
    }

    log_action(
        db=db,
        action="employee_updated",
        actor_id=admin_user.id,
        target_type="User",
        target_id=str(user.id),
        old_value=old_values,
        new_value=new_values,
        ip_address=ip_address,
        user_agent=user_agent,
    )

    return user


def activate_employee(
    db: Session,
    admin_user: User,
    user_id: uuid.UUID,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can activate employees.",
        )

    user = db.execute(select(User).where(User.id == user_id).with_for_update()).scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee not found.",
        )

    if user.is_active:
        return user

    # Validate approval and email verification status per rules
    if not user.is_email_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot activate an employee whose email is not verified.",
        )

    if user.approval_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot activate an employee whose registration is not approved.",
        )

    user.is_active = True
    user.deactivated_at = None
    user.deactivated_by_id = None
    user.updated_by_id = admin_user.id
    db.flush()

    log_action(
        db=db,
        action="employee_activated",
        actor_id=admin_user.id,
        target_type="User",
        target_id=str(user.id),
        new_value={"is_active": True},
        ip_address=ip_address,
        user_agent=user_agent,
    )

    return user


def deactivate_employee(
    db: Session,
    admin_user: User,
    user_id: uuid.UUID,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can deactivate employees.",
        )

    user = db.execute(select(User).where(User.id == user_id).with_for_update()).scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee not found.",
        )

    if not user.is_active:
        return user

    _acquire_hierarchy_lock(db)

    # 1. Prevent deactivation of the last active Admin
    if user.role == "admin":
        active_admins_count = db.scalar(
            select(func.count(User.id)).where(
                User.role == "admin",
                User.is_active.is_(True),
                User.approval_status == "approved",
            )
        )
        if active_admins_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot deactivate the last active Administrator account.",
            )

    # 2. Prevent deactivation of a manager while active subordinates depend on them
    active_subordinates_count = db.scalar(
        select(func.count(User.id)).where(
            User.manager_id == user.id,
            User.is_active.is_(True),
        )
    )
    if active_subordinates_count > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot deactivate manager: {active_subordinates_count} active subordinate(s) report to this employee. Please reassign subordinates first.",
        )

    # 3. Deactivate user and record who did it
    user.is_active = False
    user.deactivated_at = _get_utc_now()
    user.deactivated_by_id = admin_user.id
    user.updated_by_id = admin_user.id

    # 4. Revoke all active sessions for this user
    db.execute(
        update(SessionModel)
        .where(
            SessionModel.user_id == user.id,
            SessionModel.is_revoked.is_(False),
        )
        .values(is_revoked=True)
    )
    db.flush()

    log_action(
        db=db,
        action="employee_deactivated",
        actor_id=admin_user.id,
        target_type="User",
        target_id=str(user.id),
        new_value={"is_active": False, "deactivated_at": user.deactivated_at.isoformat()},
        ip_address=ip_address,
        user_agent=user_agent,
    )

    return user


def reassign_manager(
    db: Session,
    admin_user: User,
    user_id: uuid.UUID,
    manager_id: str | None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can reassign reporting relationships.",
        )

    user = db.execute(select(User).where(User.id == user_id).with_for_update()).scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee not found.",
        )

    mgr_uuid = uuid.UUID(manager_id) if manager_id and manager_id.strip() else None

    _acquire_hierarchy_lock(db)
    _validate_manager_hierarchy(db, user.role, mgr_uuid, user.id)

    old_mgr = str(user.manager_id) if user.manager_id else None
    user.manager_id = mgr_uuid
    user.updated_by_id = admin_user.id
    db.flush()

    log_action(
        db=db,
        action="manager_reassigned",
        actor_id=admin_user.id,
        target_type="User",
        target_id=str(user.id),
        old_value={"manager_id": old_mgr},
        new_value={"manager_id": str(mgr_uuid) if mgr_uuid else None},
        ip_address=ip_address,
        user_agent=user_agent,
    )

    return user


def update_user_permissions(
    db: Session,
    admin_user: User,
    user_id: uuid.UUID,
    permissions_dict: dict,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> UserPermission:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can update employee permissions.",
        )

    # Self-modification check: prevent Admin from altering their own permissions
    if admin_user.id == user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot modify their own permissions.",
        )

    user = db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Employee not found.",
        )

    # Admin has full authority over per-user operational permissions regardless of role.
    if user.role != "admin" and "pages" in permissions_dict and permissions_dict["pages"] is not None:
        from app.models.user_permission import ALL_ADMIN_ONLY_PAGES

        admin_only = set(ALL_ADMIN_ONLY_PAGES)
        permissions_dict = {
            **permissions_dict,
            "pages": [p for p in permissions_dict["pages"] if p not in admin_only],
        }

    perm = db.execute(
        select(UserPermission).where(UserPermission.user_id == user.id).with_for_update()
    ).scalar_one_or_none()

    if not perm:
        defaults = UserPermission.get_defaults_for_role(user.role)
        perm = UserPermission(
            user_id=user.id,
            pages=defaults.get("pages", []),
            can_edit_prices=defaults.get("can_edit_prices", False),
            can_approve_invoices=defaults.get("can_approve_invoices", False),
            can_export=defaults.get("can_export", False),
            can_delete_data=defaults.get("can_delete_data", False),
            can_transfer_doctor=defaults.get("can_transfer_doctor", False),
        )
        db.add(perm)
        db.flush()

    old_perms = {
        "pages": perm.pages or [],
        "can_edit_prices": perm.can_edit_prices,
        "can_approve_invoices": perm.can_approve_invoices,
        "can_export": perm.can_export,
        "can_delete_data": perm.can_delete_data,
        "can_transfer_doctor": getattr(perm, "can_transfer_doctor", False),
    }

    if "pages" in permissions_dict and permissions_dict["pages"] is not None:
        perm.pages = permissions_dict["pages"]
    if "can_edit_prices" in permissions_dict and permissions_dict["can_edit_prices"] is not None:
        perm.can_edit_prices = permissions_dict["can_edit_prices"]
    if "can_approve_invoices" in permissions_dict and permissions_dict["can_approve_invoices"] is not None:
        perm.can_approve_invoices = permissions_dict["can_approve_invoices"]
    if "can_export" in permissions_dict and permissions_dict["can_export"] is not None:
        perm.can_export = permissions_dict["can_export"]
    if "can_delete_data" in permissions_dict and permissions_dict["can_delete_data"] is not None:
        perm.can_delete_data = permissions_dict["can_delete_data"]
    if "can_transfer_doctor" in permissions_dict and permissions_dict["can_transfer_doctor"] is not None:
        perm.can_transfer_doctor = permissions_dict["can_transfer_doctor"]

    # Invalidate existing active sessions so modified permissions take immediate effect upon re-login
    db.execute(
        update(SessionModel)
        .where(SessionModel.user_id == user.id, SessionModel.is_revoked.is_(False))
        .values(is_revoked=True)
    )

    db.flush()

    new_perms = {
        "pages": perm.pages or [],
        "can_edit_prices": perm.can_edit_prices,
        "can_approve_invoices": perm.can_approve_invoices,
        "can_export": perm.can_export,
        "can_delete_data": perm.can_delete_data,
        "can_transfer_doctor": getattr(perm, "can_transfer_doctor", False),
    }

    log_action(
        db=db,
        action="permissions_updated",
        actor_id=admin_user.id,
        target_type="UserPermission",
        target_id=str(perm.id),
        old_value=old_perms,
        new_value=new_perms,
        ip_address=ip_address,
        user_agent=user_agent,
    )

    return perm


def get_reporting_hierarchy(db: Session, admin_user: User) -> list[dict]:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can view reporting hierarchy.",
        )

    users = db.execute(select(User).order_by(User.full_name.asc())).scalars().all()
    user_map = {
        u.id: {
            "id": str(u.id),
            "full_name": u.full_name,
            "email": u.email,
            "role": u.role,
            "region": u.region,
            "is_active": u.is_active,
            "manager_id": str(u.manager_id) if u.manager_id else None,
            "subordinates": [],
        }
        for u in users
    }

    roots = []
    for u in users:
        node = user_map[u.id]
        if u.manager_id and u.manager_id in user_map:
            user_map[u.manager_id]["subordinates"].append(node)
        else:
            roots.append(node)

    return roots


def get_permission_definitions(admin_user: User) -> dict:
    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can view permission definitions.",
        )

    roles_data = []
    for role_name, defaults in DEFAULT_ROLE_PERMISSIONS.items():
        ceilings = ROLE_PERMISSION_CEILINGS.get(role_name, {})
        allowed_pages = ROLE_ALLOWED_PAGES.get(role_name, [])
        roles_data.append({
            "role": role_name,
            "defaults": defaults,
            "ceilings": ceilings,
            "allowed_pages": allowed_pages,
        })

    return {
        "all_pages": ALL_PAGES,
        "roles": roles_data,
    }


ROLE_CONFIG_METADATA = [
    ("manager_shared", "FLM & BUM (Shared Manager Permissions)", "first_line_manager"),
    ("rep", "Medical Representative (Rep)", "rep"),
    ("marketing_manager", "Marketing Manager", "marketing_manager"),
]


def get_role_permission_configs(db: Session, admin_user: User) -> dict:
    from app.models.role_permission import RolePermissionConfig

    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can view centralized role permissions.",
        )

    existing = {
        cfg.role_key: cfg
        for cfg in db.execute(select(RolePermissionConfig)).scalars().all()
    }

    configs = []
    for role_key, label, base_role in ROLE_CONFIG_METADATA:
        defaults = UserPermission.get_defaults_for_role(base_role)
        ceilings = ROLE_PERMISSION_CEILINGS.get(base_role, {})
        allowed_pages = ROLE_ALLOWED_PAGES.get(base_role, [])
        cfg = existing.get(role_key)
        configs.append({
            "role_key": role_key,
            "label": label,
            "pages": list(cfg.pages) if cfg and cfg.pages is not None else list(defaults.get("pages", [])),
            "can_edit_prices": cfg.can_edit_prices if cfg else bool(defaults.get("can_edit_prices", False)),
            "can_approve_invoices": cfg.can_approve_invoices if cfg else bool(defaults.get("can_approve_invoices", False)),
            "can_export": cfg.can_export if cfg else bool(defaults.get("can_export", False)),
            "can_delete_data": cfg.can_delete_data if cfg else bool(defaults.get("can_delete_data", False)),
            "can_transfer_doctor": cfg.can_transfer_doctor if cfg else bool(defaults.get("can_transfer_doctor", False)),
            "allowed_pages": allowed_pages,
            "ceilings": ceilings,
        })

    return {"all_pages": ALL_PAGES, "configs": configs}


def update_role_permission_config(
    db: Session,
    admin_user: User,
    role_key: str,
    payload_dict: dict,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict:
    from app.models.role_permission import RolePermissionConfig

    if admin_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can update centralized role permissions.",
        )

    meta = next((m for m in ROLE_CONFIG_METADATA if m[0] == role_key), None)
    if meta is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported role_key '{role_key}'.",
        )

    _, label, base_role = meta
    if not UserPermission.validate_permission_ceilings(base_role, payload_dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Requested permissions exceed the role ceiling.",
        )

    cfg = db.execute(
        select(RolePermissionConfig).where(RolePermissionConfig.role_key == role_key).with_for_update()
    ).scalar_one_or_none()
    defaults = UserPermission.get_defaults_for_role(base_role)

    if cfg is None:
        cfg = RolePermissionConfig(
            role_key=role_key,
            pages=list(defaults.get("pages", [])),
            can_edit_prices=bool(defaults.get("can_edit_prices", False)),
            can_approve_invoices=bool(defaults.get("can_approve_invoices", False)),
            can_export=bool(defaults.get("can_export", False)),
            can_delete_data=bool(defaults.get("can_delete_data", False)),
            can_transfer_doctor=bool(defaults.get("can_transfer_doctor", False)),
            updated_by_id=admin_user.id,
        )
        db.add(cfg)
        db.flush()

    old_val = {
        "pages": list(cfg.pages or []),
        "can_edit_prices": cfg.can_edit_prices,
        "can_approve_invoices": cfg.can_approve_invoices,
        "can_export": cfg.can_export,
        "can_delete_data": cfg.can_delete_data,
        "can_transfer_doctor": cfg.can_transfer_doctor,
    }

    for field in ("pages", "can_edit_prices", "can_approve_invoices", "can_export", "can_delete_data", "can_transfer_doctor"):
        if field in payload_dict and payload_dict[field] is not None:
            setattr(cfg, field, payload_dict[field])
    cfg.updated_by_id = admin_user.id
    db.flush()

    # Sync shared manager permission changes to existing FLM and BUM UserPermission records
    target_roles = ["business_unit_manager", "first_line_manager"] if role_key == "manager_shared" else [base_role]
    target_user_ids = list(db.execute(select(User.id).where(User.role.in_(target_roles))).scalars().all())
    if target_user_ids:
        perms = db.execute(select(UserPermission).where(UserPermission.user_id.in_(target_user_ids))).scalars().all()
        for p in perms:
            for field in ("pages", "can_edit_prices", "can_approve_invoices", "can_export", "can_delete_data", "can_transfer_doctor"):
                if field in payload_dict and payload_dict[field] is not None:
                    setattr(p, field, payload_dict[field])
        # Invalidate active sessions for affected users so centralized permission changes take effect reliably
        db.execute(
            update(SessionModel)
            .where(SessionModel.user_id.in_(target_user_ids), SessionModel.is_revoked.is_(False))
            .values(is_revoked=True)
        )
        db.flush()

    new_val = {
        "pages": list(cfg.pages or []),
        "can_edit_prices": cfg.can_edit_prices,
        "can_approve_invoices": cfg.can_approve_invoices,
        "can_export": cfg.can_export,
        "can_delete_data": cfg.can_delete_data,
        "can_transfer_doctor": cfg.can_transfer_doctor,
    }

    log_action(
        db=db,
        action="role_permissions_updated",
        actor_id=admin_user.id,
        target_type="RolePermissionConfig",
        target_id=role_key,
        old_value=old_val,
        new_value=new_val,
        ip_address=ip_address,
        user_agent=user_agent,
    )

    return {
        "role_key": role_key,
        "label": label,
        "pages": new_val["pages"],
        "can_edit_prices": new_val["can_edit_prices"],
        "can_approve_invoices": new_val["can_approve_invoices"],
        "can_export": new_val["can_export"],
        "can_delete_data": new_val["can_delete_data"],
        "can_transfer_doctor": new_val["can_transfer_doctor"],
        "allowed_pages": ROLE_ALLOWED_PAGES.get(base_role, []),
        "ceilings": ROLE_PERMISSION_CEILINGS.get(base_role, {}),
    }
