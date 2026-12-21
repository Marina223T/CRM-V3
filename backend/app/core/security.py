import hashlib
import hmac
import re
import secrets
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import settings

# Argon2id password hasher
_ph = PasswordHasher(
    time_cost=2,
    memory_cost=19456,
    parallelism=1,
    hash_len=32,
)


def hash_password(password: str) -> str:
    """Hash password using Argon2id."""
    return _ph.hash(password)


def verify_password(plain_password: str, hashed_password: str | None) -> bool:
    """Verify plain password against stored Argon2id hash."""
    if not hashed_password:
        return False
    try:
        return _ph.verify(hashed_password, plain_password)
    except (VerifyMismatchError, Exception):
        return False


def validate_password_strength(password: str) -> tuple[bool, str]:
    """Validate password strength (min 8 chars, at least 1 letter and 1 number)."""
    if len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not re.search(r"[a-zA-Z]", password):
        return False, "Password must contain at least one letter."
    if not re.search(r"[0-9]", password):
        return False, "Password must contain at least one number."
    return True, ""


def generate_otp() -> str:
    """Generate a cryptographically secure 6-digit numeric OTP."""
    code = secrets.randbelow(900000) + 100000
    return str(code)


def hash_otp(otp: str, secret_key: str | None = None) -> str:
    """Hash numeric OTP using HMAC-SHA256."""
    secret = (secret_key or settings.SECRET_KEY).encode("utf-8")
    return hmac.new(secret, otp.strip().encode("utf-8"), hashlib.sha256).hexdigest()


def verify_otp_hash(otp: str, stored_hash: str, secret_key: str | None = None) -> bool:
    """Verify OTP against stored HMAC-SHA256 hash using constant-time comparison."""
    expected_hash = hash_otp(otp, secret_key)
    return hmac.compare_digest(expected_hash, stored_hash)


def hash_secure_token(raw_token: str) -> str:
    """Hash a raw invitation or password reset token using HMAC-SHA256."""
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        raw_token.strip().encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def generate_secure_token() -> tuple[str, str]:
    """
    Generate a 256-bit cryptographically secure raw token and its HMAC-SHA256 hash.
    Used for invitations and password reset tokens.
    Returns (raw_token_for_user, token_hash_for_db).
    """
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_secure_token(raw_token)
    return raw_token, token_hash


def verify_secure_token(raw_token: str, stored_hash: str) -> bool:
    """Verify raw token against stored HMAC-SHA256 hash."""
    expected_hash = hash_secure_token(raw_token)
    return hmac.compare_digest(expected_hash, stored_hash)


def generate_session_token() -> tuple[str, str]:
    """
    Generate an opaque random session token and its SHA-256 hash.
    Returns (raw_session_token_for_cookie, session_token_hash_for_db).
    """
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    return raw_token, token_hash


def hash_session_token(raw_token: str) -> str:
    """Hash raw session token using SHA-256 for lookup."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    """Generate a cryptographically secure CSRF token."""
    return secrets.token_urlsafe(32)


def verify_csrf_token(cookie_token: str | None, header_token: str | None) -> bool:
    """Constant-time verification of double-submit CSRF tokens."""
    if not cookie_token or not header_token:
        return False
    return secrets.compare_digest(cookie_token.strip(), header_token.strip())
