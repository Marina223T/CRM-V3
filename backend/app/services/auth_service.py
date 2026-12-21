import uuid
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    generate_otp,
    generate_session_token,
    hash_otp,
    hash_password,
    hash_secure_token,
    hash_session_token,
    validate_password_strength,
    verify_otp_hash,
    verify_password,
    verify_secure_token,
)
from app.models.email_verification_token import EmailVerificationToken
from app.models.invitation import Invitation
from app.models.password_reset_token import PasswordResetToken
from app.models.session import SessionModel
from app.models.user import User
from app.models.user_permission import UserPermission
from app.services.audit_service import log_action, sanitize_ip
from app.services.email_service import EmailDeliveryError, EmailService


def _get_utc_now() -> datetime:
    return datetime.now(timezone.utc)


def register_user(
    db: Session,
    email: str,
    full_name: str,
    password: str,
    phone: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    clean_email = email.strip().lower()
    is_valid_pw, pw_err = validate_password_strength(password)
    if not is_valid_pw:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=pw_err,
        )

    # Check for existing email
    existing_user = db.execute(
        select(User).where(User.email == clean_email)
    ).scalar_one_or_none()

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    # Public registration is strictly for ordinary employee accounts with 'rep' role.
    # Leave updated_by_id as None: the record does not exist yet and there is no
    # pre-existing authenticated actor during self-registration.
    user = User(
        email=clean_email,
        full_name=full_name.strip(),
        phone=phone.strip() if phone else None,
        password_hash=hash_password(password),
        role="rep",
        approval_status="pending",
        is_email_verified=False,
        is_active=False,
        registration_source="self_registration",
    )
    db.add(user)
    db.flush()

    # Assign default permissions for 'rep'
    permissions = UserPermission(
        user_id=user.id,
        **UserPermission.get_defaults_for_role("rep"),
    )
    db.add(permissions)

    # Generate 6-digit OTP
    otp = generate_otp()
    token_hash = hash_otp(otp)
    token = EmailVerificationToken(
        user_id=user.id,
        token_hash=token_hash,
        attempts_count=0,
        max_attempts=settings.OTP_MAX_ATTEMPTS,
        expires_at=_get_utc_now() + timedelta(minutes=settings.OTP_EXPIRY_MINUTES),
        used_at=None,
    )
    db.add(token)
    db.flush()

    log_action(
        db=db,
        action="user_registered",
        actor_id=user.id,
        target_type="User",
        target_id=str(user.id),
        new_value={"email": clean_email, "role": "rep", "source": "self_registration"},
        ip_address=ip_address,
        user_agent=user_agent,
    )

    # Send verification email (only skip in test env when SMTP is unconfigured and EMAIL_REQUIRED=false)
    try:
        EmailService.send_verification_otp(clean_email, user.full_name, otp)
    except EmailDeliveryError as exc:
        if settings.APP_ENV == "test" and not settings.EMAIL_REQUIRED and not settings.SMTP_HOST:
            pass
        else:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Unable to send verification email. Please contact support or try again later.",
            ) from exc

    return user


def verify_email(
    db: Session,
    email: str,
    code: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> bool:
    clean_email = email.strip().lower()
    clean_code = code.strip()

    if len(clean_code) != 6 or not clean_code.isdigit():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid code format. Verification code must be 6 digits.",
        )

    user = db.execute(
        select(User).where(User.email == clean_email)
    ).scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid email or verification code.",
        )

    if user.is_email_verified:
        return True

    # Lock active verification token for update
    token = db.execute(
        select(EmailVerificationToken)
        .where(
            EmailVerificationToken.user_id == user.id,
            EmailVerificationToken.used_at.is_(None),
        )
        .order_by(EmailVerificationToken.created_at.desc())
        .with_for_update()
    ).scalars().first()

    if not token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active verification code found. Please request a new one.",
        )

    now = _get_utc_now()
    if token.expires_at < now:
        token.used_at = now
        db.flush()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification code has expired. Please request a new code.",
        )

    if token.attempts_count >= token.max_attempts:
        token.used_at = now
        db.flush()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maximum verification attempts exceeded. Please request a new code.",
        )

    is_valid = verify_otp_hash(clean_code, token.token_hash)
    if not is_valid:
        token.attempts_count += 1
        remaining = token.max_attempts - token.attempts_count
        if remaining <= 0:
            token.used_at = now
            db.flush()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid verification code. Maximum attempts reached. Please request a new code.",
            )
        db.flush()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid verification code. {remaining} attempt(s) remaining.",
        )

    # Valid OTP
    token.used_at = now
    user.is_email_verified = True
    user.updated_by_id = user.id
    db.flush()

    log_action(
        db=db,
        action="email_verified",
        actor_id=user.id,
        target_type="User",
        target_id=str(user.id),
        ip_address=ip_address,
        user_agent=user_agent,
    )

    return True


def resend_verification(
    db: Session,
    email: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> bool:
    clean_email = email.strip().lower()
    user = db.execute(
        select(User).where(User.email == clean_email)
    ).scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Account not found.",
        )

    if user.is_email_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email is already verified.",
        )

    # Check rate limit (1 request per 30 seconds)
    latest_token = db.execute(
        select(EmailVerificationToken)
        .where(EmailVerificationToken.user_id == user.id)
        .order_by(EmailVerificationToken.created_at.desc())
    ).scalars().first()

    now = _get_utc_now()
    if latest_token and (now - latest_token.created_at) < timedelta(seconds=30):
        wait_seconds = 30 - int((now - latest_token.created_at).total_seconds())
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait {wait_seconds} seconds before requesting a new code.",
        )

    # Atomically invalidate all prior active/unused tokens for this user
    db.execute(
        update(EmailVerificationToken)
        .where(
            EmailVerificationToken.user_id == user.id,
            EmailVerificationToken.used_at.is_(None),
        )
        .values(used_at=now)
    )

    # Issue new 15-minute OTP
    otp = generate_otp()
    token = EmailVerificationToken(
        user_id=user.id,
        token_hash=hash_otp(otp),
        attempts_count=0,
        max_attempts=settings.OTP_MAX_ATTEMPTS,
        expires_at=now + timedelta(minutes=settings.OTP_EXPIRY_MINUTES),
        used_at=None,
    )
    db.add(token)
    db.flush()

    log_action(
        db=db,
        action="otp_resent",
        actor_id=user.id,
        target_type="User",
        target_id=str(user.id),
        ip_address=ip_address,
        user_agent=user_agent,
    )

    try:
        EmailService.send_verification_otp(clean_email, user.full_name, otp)
    except EmailDeliveryError as exc:
        if settings.APP_ENV == "test" and not settings.EMAIL_REQUIRED and not settings.SMTP_HOST:
            pass
        else:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Unable to send verification email. Please contact support or try again later.",
            ) from exc

    return True


def login_user(
    db: Session,
    email: str,
    password: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, User]:
    clean_email = email.strip().lower()
    user = db.execute(
        select(User).where(User.email == clean_email)
    ).scalar_one_or_none()

    # Timing-safe comparison if user does not exist
    if not user:
        verify_password("dummy_password", "$argon2id$v=19$m=19456,t=2,p=1$dummyhash$dummyhash")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not verify_password(password, user.password_hash):
        log_action(
            db=db,
            action="login_failed_password",
            actor_id=user.id,
            target_type="User",
            target_id=str(user.id),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        # Commit audit log before raising — HTTPException prevents the route's
        # db.commit() from running, so we commit here to preserve the security record.
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    # Account lifecycle validation
    if user.approval_status == "rejected":
        reason = f" Reason: {user.rejection_reason}" if user.rejection_reason else ""
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"REJECTED: Your registration request was rejected by an administrator.{reason}",
        )

    if not user.is_email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="VERIFY_EMAIL: Email address has not been verified.",
        )

    if user.approval_status == "pending":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="PENDING_APPROVAL: Your account is pending administrator approval.",
        )

    if not user.is_active or user.deactivated_at:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="DISABLED: Account is deactivated. Please contact your administrator.",
        )

    # Create active session
    raw_token, token_hash = generate_session_token()
    now = _get_utc_now()
    session_model = SessionModel(
        user_id=user.id,
        session_token_hash=token_hash,
        ip_address=sanitize_ip(ip_address),
        user_agent=user_agent[:500] if user_agent else None,
        is_revoked=False,
        created_at=now,
        last_activity_at=now,
        absolute_expires_at=now + timedelta(seconds=settings.SESSION_ABSOLUTE_TIMEOUT_SECONDS),
        idle_timeout_seconds=settings.SESSION_IDLE_TIMEOUT_SECONDS,
    )
    db.add(session_model)

    user.last_login_at = now
    db.flush()

    log_action(
        db=db,
        action="user_login",
        actor_id=user.id,
        target_type="Session",
        target_id=str(session_model.id),
        ip_address=ip_address,
        user_agent=user_agent,
    )

    return raw_token, user


def validate_session(db: Session, raw_token: str) -> tuple[User, SessionModel] | None:
    if not raw_token:
        return None

    token_hash = hash_session_token(raw_token)
    session_obj = db.execute(
        select(SessionModel).where(
            SessionModel.session_token_hash == token_hash,
            SessionModel.is_revoked.is_(False),
        )
    ).scalar_one_or_none()

    if not session_obj:
        return None

    now = _get_utc_now()

    # Absolute expiration check (7 days)
    if now > session_obj.absolute_expires_at:
        session_obj.is_revoked = True
        db.commit()
        return None

    # Idle timeout check (24 hours)
    if (now - session_obj.last_activity_at) > timedelta(seconds=session_obj.idle_timeout_seconds):
        session_obj.is_revoked = True
        db.commit()
        return None

    # User active check
    user = session_obj.user
    if not user.is_active or user.deactivated_at:
        session_obj.is_revoked = True
        db.commit()
        return None

    # Update last activity timestamp
    session_obj.last_activity_at = now
    db.commit()

    return user, session_obj


def logout_user(db: Session, raw_token: str, ip_address: str | None = None, user_agent: str | None = None) -> None:
    if not raw_token:
        return

    token_hash = hash_session_token(raw_token)
    session_obj = db.execute(
        select(SessionModel).where(SessionModel.session_token_hash == token_hash)
    ).scalar_one_or_none()

    if session_obj and not session_obj.is_revoked:
        session_obj.is_revoked = True
        db.flush()
        log_action(
            db=db,
            action="user_logout",
            actor_id=session_obj.user_id,
            target_type="Session",
            target_id=str(session_obj.id),
            ip_address=ip_address,
            user_agent=user_agent,
        )


def request_password_reset(db: Session, email: str, ip_address: str | None = None, user_agent: str | None = None) -> None:
    clean_email = email.strip().lower()
    user = db.execute(
        select(User).where(User.email == clean_email)
    ).scalar_one_or_none()

    # Never reveal whether an email exists
    if user and user.is_active and not user.deactivated_at:
        now = _get_utc_now()
        # Invalidate prior unused tokens
        db.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=now)
        )

        from app.core.security import generate_secure_token
        raw_token, token_hash = generate_secure_token()
        reset_token = PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=now + timedelta(hours=settings.PASSWORD_RESET_EXPIRY_HOURS),
            used_at=None,
        )
        db.add(reset_token)
        db.flush()

        log_action(
            db=db,
            action="password_reset_requested",
            actor_id=user.id,
            target_type="User",
            target_id=str(user.id),
            ip_address=ip_address,
            user_agent=user_agent,
        )

        try:
            EmailService.send_password_reset(clean_email, user.full_name, raw_token)
        except EmailDeliveryError as exc:
            if settings.APP_ENV == "test" and not settings.EMAIL_REQUIRED and not settings.SMTP_HOST:
                pass
            else:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Unable to send password reset email. Please try again later.",
                ) from exc


def reset_password(db: Session, raw_token: str, new_password: str, ip_address: str | None = None, user_agent: str | None = None) -> None:
    is_valid_pw, pw_err = validate_password_strength(new_password)
    if not is_valid_pw:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=pw_err,
        )

    import hmac
    import hashlib
    token_hash = hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        raw_token.strip().encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    token_obj = db.execute(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == token_hash,
            PasswordResetToken.used_at.is_(None),
        ).with_for_update()
    ).scalar_one_or_none()

    now = _get_utc_now()
    if not token_obj or token_obj.expires_at < now:
        if token_obj:
            token_obj.used_at = now
            db.flush()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password reset token is invalid or has expired.",
        )

    user = token_obj.user
    token_obj.used_at = now
    user.password_hash = hash_password(new_password)
    user.updated_by_id = user.id

    # Security: Revoke all existing active sessions for this user after password reset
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
        action="password_reset_completed",
        actor_id=user.id,
        target_type="User",
        target_id=str(user.id),
        ip_address=ip_address,
        user_agent=user_agent,
    )


def change_password(
    db: Session,
    user: User,
    current_password: str,
    new_password: str,
    current_session_token: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> None:
    db_user = db.query(User).filter(User.id == user.id).one()

    if not verify_password(current_password, db_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )

    if new_password == current_password or verify_password(new_password, db_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from your current password.",
        )

    is_valid_pw, pw_err = validate_password_strength(new_password)
    if not is_valid_pw:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=pw_err,
        )

    db_user.password_hash = hash_password(new_password)
    db_user.updated_by_id = db_user.id

    revoke_stmt = (
        update(SessionModel)
        .where(
            SessionModel.user_id == db_user.id,
            SessionModel.is_revoked.is_(False),
        )
        .values(is_revoked=True)
    )
    if current_session_token:
        current_hash = hash_session_token(current_session_token)
        revoke_stmt = revoke_stmt.where(SessionModel.session_token_hash != current_hash)
    db.execute(revoke_stmt)
    db.flush()

    log_action(
        db=db,
        action="password_changed",
        actor_id=db_user.id,
        target_type="User",
        target_id=str(db_user.id),
        ip_address=ip_address,
        user_agent=user_agent,
    )


def _mask_email(email: str) -> str:
    if "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    masked_local = local[0] + "***" + (local[-1] if len(local) > 1 else "")
    return f"{masked_local}@{domain}"


def validate_invitation(db: Session, raw_token: str) -> dict:
    """Validate an invitation token without consuming it."""
    token_hash = hash_secure_token(raw_token)
    invitation = db.execute(
        select(Invitation).where(Invitation.token_hash == token_hash)
    ).scalar_one_or_none()

    if not invitation:
        return {
            "valid": False,
            "status": "invalid",
            "message": "Invitation is invalid or not found.",
        }

    if invitation.revoked_at is not None:
        return {
            "valid": False,
            "status": "revoked",
            "message": "Invitation has been revoked. Please ask your administrator to resend it.",
        }

    if invitation.accepted_at is not None:
        return {
            "valid": False,
            "status": "accepted",
            "message": "Invitation has already been accepted. You can sign in with your credentials.",
        }

    if invitation.expires_at < _get_utc_now():
        return {
            "valid": False,
            "status": "expired",
            "message": "Invitation has expired. Please ask your administrator to resend it.",
        }

    user = db.execute(
        select(User).where(User.id == invitation.user_id)
    ).scalar_one_or_none()
    if not user:
        return {
            "valid": False,
            "status": "invalid",
            "message": "Invitation is invalid or not found.",
        }

    return {
        "valid": True,
        "status": "valid",
        "message": "Invitation is valid.",
        "full_name": user.full_name,
        "email_masked": _mask_email(user.email),
        "role": invitation.role,
        "expires_at": invitation.expires_at,
    }


def accept_invitation(
    db: Session,
    raw_token: str,
    password: str,
    full_name: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    is_valid_pw, pw_err = validate_password_strength(password)
    if not is_valid_pw:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=pw_err,
        )

    token_hash = hash_secure_token(raw_token)

    invitation = db.execute(
        select(Invitation)
        .where(Invitation.token_hash == token_hash)
        .with_for_update()
    ).scalar_one_or_none()

    if not invitation or invitation.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation is invalid or has been revoked.",
        )

    if invitation.accepted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invitation has already been accepted.",
        )

    now = _get_utc_now()
    if invitation.expires_at < now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation has expired. Please ask your administrator to resend it.",
        )

    user = db.execute(
        select(User).where(User.id == invitation.user_id).with_for_update()
    ).scalar_one()

    # Mark invitation accepted
    invitation.accepted_at = now

    # Update user state: set password, activate account, verify email.
    # Leave updated_by_id as None: invitation acceptance has no authenticated session
    # yet (the account is being activated for the first time; audit_logs records actor_id=user.id).
    user.password_hash = hash_password(password)
    user.is_email_verified = True
    user.approval_status = "approved"
    user.is_active = True
    user.invitation_accepted_at = now
    if full_name and full_name.strip():
        user.full_name = full_name.strip()

    # DO NOT overwrite user.role, manager_id, region, business_unit if Admin configured them
    db.flush()

    log_action(
        db=db,
        action="invitation_accepted",
        actor_id=user.id,
        target_type="Invitation",
        target_id=str(invitation.id),
        new_value={"role": user.role, "email": user.email},
        ip_address=ip_address,
        user_agent=user_agent,
    )

    return user


def update_own_profile(
    db: Session,
    user: User,
    full_name: str | None = None,
    phone: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    """Update only safe, self-editable profile fields (full_name, phone) for the current user."""
    db_user = db.execute(
        select(User).where(User.id == user.id).with_for_update()
    ).scalar_one()

    old_val = {"full_name": db_user.full_name, "phone": db_user.phone}
    if full_name is not None:
        cleaned_name = full_name.strip()
        if len(cleaned_name) < 2:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Full name must be at least 2 characters.",
            )
        db_user.full_name = cleaned_name
    if phone is not None:
        cleaned_phone = phone.strip()
        db_user.phone = cleaned_phone if cleaned_phone else None

    db_user.updated_by_id = db_user.id
    db.flush()

    log_action(
        db=db,
        action="profile_updated",
        actor_id=db_user.id,
        target_type="User",
        target_id=str(db_user.id),
        old_value=old_val,
        new_value={"full_name": db_user.full_name, "phone": db_user.phone},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return db_user
