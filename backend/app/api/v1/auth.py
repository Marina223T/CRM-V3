import logging
from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.config import settings
from app.core.rate_limiter import check_rate_limit
from app.core.security import generate_csrf_token
from app.models.user import User
from app.schemas.auth import (
    AcceptInvitationRequest,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    RegisterResponse,
    ResetPasswordRequest,
    ResendVerificationRequest,
    StandardResponse,
    UpdateProfileRequest,
    UserPermissionsSchema,
    UserResponse,
    ValidateInvitationRequest,
    ValidateInvitationResponse,
    VerifyEmailRequest,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])
logger = logging.getLogger("navigen")


def _serialize_user(user: User) -> UserResponse:
    from sqlalchemy.orm import object_session
    from app.services.org_scope import get_effective_permissions

    perms = user.permissions
    db = object_session(user)
    if db is not None:
        eff = get_effective_permissions(db, user, perms)
        perm_schema = UserPermissionsSchema(
            pages=eff.get("pages", []),
            can_edit_prices=eff.get("can_edit_prices", False),
            can_approve_invoices=eff.get("can_approve_invoices", False),
            can_export=eff.get("can_export", False),
            can_delete_data=eff.get("can_delete_data", False),
            can_transfer_doctor=eff.get("can_transfer_doctor", False),
        )
    elif perms:
        perm_schema = UserPermissionsSchema(
            pages=perms.pages or [],
            can_edit_prices=perms.can_edit_prices,
            can_approve_invoices=perms.can_approve_invoices,
            can_export=perms.can_export,
            can_delete_data=perms.can_delete_data,
            can_transfer_doctor=getattr(perms, "can_transfer_doctor", False),
        )
    else:
        perm_schema = None
    return UserResponse(
        id=str(user.id),
        email=user.email,
        full_name=user.full_name,
        phone=user.phone,
        role=user.role,
        is_active=user.is_active,
        is_email_verified=user.is_email_verified,
        approval_status=user.approval_status,
        registration_source=user.registration_source,
        region=user.region,
        manager_id=str(user.manager_id) if user.manager_id else None,
        created_at=user.created_at,
        updated_by_id=str(user.updated_by_id) if user.updated_by_id else None,
        permissions=perm_schema,
    )


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    # Rate limit: max 5 registrations per hour per IP
    check_rate_limit(
        key=f"register:{ip_addr}",
        limit=settings.RATE_LIMIT_REGISTRATION_MAX,
        window_seconds=settings.RATE_LIMIT_REGISTRATION_WINDOW_SECONDS,
        error_message="Too many registration attempts from this IP. Please try again later.",
    )

    user = auth_service.register_user(
        db=db,
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
        phone=payload.phone,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return RegisterResponse(
        message="Registration successful. A 6-digit verification code has been sent to your email.",
        email=user.email,
    )


@router.post("/verify-email", response_model=StandardResponse)
def verify_email(
    payload: VerifyEmailRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    # Rate limit: max 5 OTP verification attempts per 5 minutes per IP
    check_rate_limit(
        key=f"verify_otp:{ip_addr}",
        limit=settings.RATE_LIMIT_OTP_MAX,
        window_seconds=settings.RATE_LIMIT_OTP_WINDOW_SECONDS,
        error_message="Too many OTP verification attempts. Please try again in a few minutes.",
    )

    try:
        auth_service.verify_email(
            db=db,
            email=payload.email,
            code=payload.code,
            ip_address=ip_addr,
            user_agent=user_agent,
        )
        db.commit()
    except Exception:
        db.commit()
        raise

    return StandardResponse(
        message="Email verified successfully. Your account is now awaiting administrator approval.",
    )


@router.post("/resend-verification", response_model=StandardResponse)
def resend_verification(
    payload: ResendVerificationRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    # Rate limit: max 5 OTP resend requests per 5 minutes per IP
    check_rate_limit(
        key=f"resend_otp:{ip_addr}",
        limit=settings.RATE_LIMIT_OTP_MAX,
        window_seconds=settings.RATE_LIMIT_OTP_WINDOW_SECONDS,
        error_message="Too many OTP resend attempts. Please try again in a few minutes.",
    )

    auth_service.resend_verification(
        db=db,
        email=payload.email,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return StandardResponse(
        message="A new 6-digit verification code has been sent to your email.",
    )


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    # Rate limit: max 5 login attempts per 5 minutes per IP
    check_rate_limit(
        key=f"login:{ip_addr}",
        limit=settings.RATE_LIMIT_LOGIN_MAX,
        window_seconds=settings.RATE_LIMIT_LOGIN_WINDOW_SECONDS,
        error_message="Too many sign-in attempts. Please wait before trying again.",
    )

    raw_session_token, user = auth_service.login_user(
        db=db,
        email=payload.email,
        password=payload.password,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    # 1. HttpOnly session cookie — not readable by JavaScript
    response.set_cookie(
        key=settings.COOKIE_NAME,
        value=raw_session_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        domain=settings.COOKIE_DOMAIN,
        path="/",
        max_age=settings.SESSION_ABSOLUTE_TIMEOUT_SECONDS,
    )

    # 2. CSRF token cookie — readable by JavaScript (not HttpOnly) for double-submit pattern
    csrf_token = generate_csrf_token()
    response.set_cookie(
        key=settings.CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,  # Intentionally readable by JS for double-submit
        secure=settings.CSRF_COOKIE_SECURE,
        samesite=settings.CSRF_COOKIE_SAMESITE,
        domain=settings.COOKIE_DOMAIN,
        path="/",
        max_age=settings.SESSION_ABSOLUTE_TIMEOUT_SECONDS,
    )

    return LoginResponse(
        message="Sign in successful.",
        user=_serialize_user(user),
    )


@router.post("/logout", response_model=StandardResponse)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        raw_token = auth_header[7:].strip()
    else:
        raw_token = request.cookies.get(settings.COOKIE_NAME)

    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    if raw_token:
        auth_service.logout_user(
            db=db,
            raw_token=raw_token,
            ip_address=ip_addr,
            user_agent=user_agent,
        )
        db.commit()

    response.delete_cookie(key=settings.COOKIE_NAME, domain=settings.COOKIE_DOMAIN, path="/")
    response.delete_cookie(key=settings.CSRF_COOKIE_NAME, domain=settings.COOKIE_DOMAIN, path="/")

    return StandardResponse(message="Signed out successfully.")


@router.get("/me", response_model=UserResponse)
def get_me(
    current_user: User = Depends(get_current_user),
):
    return _serialize_user(current_user)


@router.patch("/me", response_model=UserResponse)
def update_me(
    payload: UpdateProfileRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    updated_user = auth_service.update_own_profile(
        db=db,
        user=current_user,
        full_name=payload.full_name,
        phone=payload.phone,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()
    db.refresh(updated_user)
    return _serialize_user(updated_user)


@router.post("/forgot-password", response_model=StandardResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    # Rate limit: max 5 password reset requests per 15 minutes per IP
    check_rate_limit(
        key=f"forgot_pw:{ip_addr}",
        limit=settings.RATE_LIMIT_PW_RESET_MAX,
        window_seconds=settings.RATE_LIMIT_PW_RESET_WINDOW_SECONDS,
        error_message="Too many password reset requests. Please wait before trying again.",
    )

    auth_service.request_password_reset(
        db=db,
        email=payload.email,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    # Generic constant message to avoid email enumeration
    return StandardResponse(
        message="If an account exists with this email address, a password reset link has been sent.",
    )


@router.post("/reset-password", response_model=StandardResponse)
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    # Rate limit: max 5 reset completions per 15 minutes per IP
    check_rate_limit(
        key=f"reset_pw:{ip_addr}",
        limit=settings.RATE_LIMIT_PW_RESET_MAX,
        window_seconds=settings.RATE_LIMIT_PW_RESET_WINDOW_SECONDS,
        error_message="Too many password reset attempts. Please wait before trying again.",
    )

    auth_service.reset_password(
        db=db,
        raw_token=payload.token,
        new_password=payload.new_password,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return StandardResponse(
        message="Password has been reset successfully. Please sign in with your new password.",
    )


@router.post("/change-password", response_model=StandardResponse)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    auth_header = request.headers.get("Authorization")
    raw_token = (
        auth_header[7:].strip()
        if auth_header and auth_header.startswith("Bearer ")
        else request.cookies.get(settings.COOKIE_NAME)
    )

    auth_service.change_password(
        db=db,
        user=current_user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        current_session_token=raw_token,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return StandardResponse(
        message="Password changed successfully.",
    )


@router.post("/validate-invitation", response_model=ValidateInvitationResponse)
def validate_invitation(
    payload: ValidateInvitationRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    check_rate_limit(
        key=f"validate_invite:{ip_addr}",
        limit=20,
        window_seconds=settings.RATE_LIMIT_INVITATION_ACCEPT_WINDOW_SECONDS,
        error_message="Too many invitation validation attempts. Please wait before trying again.",
    )
    result = auth_service.validate_invitation(db=db, raw_token=payload.token)
    return ValidateInvitationResponse(**result)


@router.post("/accept-invitation", response_model=StandardResponse)
def accept_invitation(
    payload: AcceptInvitationRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip_addr = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    # Rate limit: max 5 invitation accepts per 15 minutes per IP
    check_rate_limit(
        key=f"accept_invite:{ip_addr}",
        limit=settings.RATE_LIMIT_INVITATION_ACCEPT_MAX,
        window_seconds=settings.RATE_LIMIT_INVITATION_ACCEPT_WINDOW_SECONDS,
        error_message="Too many invitation acceptance attempts. Please wait before trying again.",
    )

    auth_service.accept_invitation(
        db=db,
        raw_token=payload.token,
        password=payload.password,
        full_name=payload.full_name,
        ip_address=ip_addr,
        user_agent=user_agent,
    )
    db.commit()

    return StandardResponse(
        message="Invitation accepted and account activated successfully. You can now sign in.",
    )
