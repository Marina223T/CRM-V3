import logging
from collections.abc import Generator
from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.user import User
from app.services.auth_service import validate_session

logger = logging.getLogger("navigen")


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    """
    Authenticate the current request via HttpOnly session cookie.

    Bearer token fallback is intentionally RETAINED to support:
    - Automated test clients (FastAPI TestClient does not propagate cookies
      identically to browsers and sets Authorization headers directly).
    - Potential future server-to-server integrations.

    Browser-facing clients use the HttpOnly cookie exclusively.
    The Bearer token is NOT exposed to browser JavaScript through the
    login flow — the raw token is only placed in the HttpOnly cookie.
    """
    # 1. Explicit Bearer header (non-browser API clients, automated test clients)
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        raw_token = auth_header[7:].strip()
    else:
        # 2. HttpOnly session cookie (browser clients)
        raw_token = request.cookies.get(settings.COOKIE_NAME)

    if not raw_token:
        logger.warning(
            "Unauthenticated request to %s %s from %s",
            request.method,
            request.url.path,
            request.client.host if request.client else "unknown",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )

    result = validate_session(db, raw_token)
    if not result:
        logger.warning(
            "Invalid or expired session on %s %s from %s",
            request.method,
            request.url.path,
            request.client.host if request.client else "unknown",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired or is invalid. Please sign in again.",
        )

    user, _ = result
    if user.role not in ("admin", "business_unit_manager", "rep"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account role is no longer supported.",
        )
    return user


# Alias kept for backward compatibility with Phase 1C endpoints
get_current_active_admin = None  # will be set below


def require_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    if current_user.role != "admin":
        logger.warning(
            "Unauthorized admin access attempt by user %s (role=%s)",
            current_user.id,
            current_user.role,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required.",
        )
    return current_user


# Phase 1C used get_current_active_admin
get_current_active_admin = require_admin
