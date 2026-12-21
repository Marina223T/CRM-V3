import json
from urllib.parse import urlparse
from fastapi import Request, Response, status
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from app.core.config import settings
from app.core.security import verify_csrf_token

EXEMPT_CSRF_PATHS = {
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/auth/verify-email",
    "/api/v1/auth/resend-verification",
    "/api/v1/auth/forgot-password",
    "/api/v1/auth/reset-password",
    "/api/v1/auth/validate-invitation",
    "/api/v1/auth/accept-invitation",
}

SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Adds hardening security headers to every HTTP response."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)

        # Standard OWASP security headers
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none';"

        if settings.HSTS_ENABLED:
            response.headers["Strict-Transport-Security"] = (
                f"max-age={settings.HSTS_MAX_AGE_SECONDS}; includeSubDomains"
            )

        return response


class RequestBodyLimitMiddleware(BaseHTTPMiddleware):
    """Enforces maximum request payload size to prevent DoS."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                length = int(content_length)
                if length > settings.MAX_REQUEST_BODY_BYTES:
                    return Response(
                        content=json.dumps({"detail": "Payload too large. Maximum allowed request size is 5MB."}),
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        media_type="application/json",
                    )
            except ValueError:
                pass
        return await call_next(request)


class CSRFProtectionMiddleware(BaseHTTPMiddleware):
    """
    Hardened CSRF Protection.
    - Validates Origin/Referer for state-changing requests.
    - Enforces double-submit CSRF cookie/header token for session-authenticated state-changing requests.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not settings.CSRF_ENABLED or request.method in SAFE_METHODS:
            return await call_next(request)

        # 1. Validate Origin / Referer if present
        origin = request.headers.get("origin")
        referer = request.headers.get("referer")

        if origin:
            clean_origin = origin.rstrip("/")
            allowed = [o.rstrip("/") for o in settings.CORS_ORIGINS]
            if clean_origin not in allowed:
                return Response(
                    content=json.dumps({"detail": "Cross-origin request forbidden. Invalid Origin."}),
                    status_code=status.HTTP_403_FORBIDDEN,
                    media_type="application/json",
                )
        elif referer:
            try:
                parsed_ref = urlparse(referer)
                ref_origin = f"{parsed_ref.scheme}://{parsed_ref.netloc}".rstrip("/")
                allowed = [o.rstrip("/") for o in settings.CORS_ORIGINS]
                if ref_origin not in allowed:
                    return Response(
                        content=json.dumps({"detail": "Cross-origin request forbidden. Invalid Referer."}),
                        status_code=status.HTTP_403_FORBIDDEN,
                        media_type="application/json",
                    )
            except Exception:
                return Response(
                    content=json.dumps({"detail": "Cross-origin request forbidden. Malformed Referer."}),
                    status_code=status.HTTP_403_FORBIDDEN,
                    media_type="application/json",
                )

        path = request.url.path.rstrip("/")

        # 2. Check if route is an unauthenticated exempt path
        if path in EXEMPT_CSRF_PATHS:
            return await call_next(request)

        # 3. If authenticated via cookie in a browser request (has Origin/Referer), require valid CSRF token.
        # CSRF is an attack vector on ambient browser credentials (cookies).
        # Explicit Bearer token auth is not susceptible to CSRF.
        # Non-browser clients (tests, API clients) without Origin/Referer are not subject to browser CSRF.
        has_session_cookie = settings.COOKIE_NAME in request.cookies
        auth_header = request.headers.get("authorization")
        is_bearer = bool(auth_header and auth_header.startswith("Bearer "))

        if (origin or referer) and has_session_cookie and not is_bearer:
            csrf_cookie = request.cookies.get(settings.CSRF_COOKIE_NAME)
            csrf_header = request.headers.get(settings.CSRF_HEADER_NAME) or request.headers.get("x-csrf-token")

            if not csrf_cookie or not csrf_header or not verify_csrf_token(csrf_cookie, csrf_header):
                return Response(
                    content=json.dumps({"detail": "CSRF verification failed: missing or invalid CSRF token."}),
                    status_code=status.HTTP_403_FORBIDDEN,
                    media_type="application/json",
                )

        return await call_next(request)
