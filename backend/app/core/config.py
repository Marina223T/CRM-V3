import os
from pathlib import Path
from typing import Literal
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ENV_FILE = Path(__file__).resolve().parent.parent.parent / ".env"

DEFAULT_DEV_SECRET = "navigen-secret-key-change-in-production-2026-phase1b-secure"
DEFAULT_DEV_BOOTSTRAP = "navigen-first-admin-bootstrap-secret-2026"
DEFAULT_DEV_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
]


class Settings(BaseSettings):
    APP_NAME: str = "Navigen Distribution Suite API"
    APP_ENV: Literal["development", "test", "staging", "production"] = "development"
    DATABASE_URL: str
    ALEMBIC_DATABASE_URL: str = ""
    SECRET_KEY: str = DEFAULT_DEV_SECRET
    BOOTSTRAP_SECRET: str = DEFAULT_DEV_BOOTSTRAP
    FRONTEND_URL: str = "http://localhost:3000"
    CORS_ORIGINS: list[str] = list(DEFAULT_DEV_CORS_ORIGINS)

    # Session Cookies
    COOKIE_NAME: str = "navigen_session"
    COOKIE_SECURE: bool = False
    COOKIE_DOMAIN: str | None = None
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"

    # CSRF Protection
    CSRF_ENABLED: bool = True
    CSRF_COOKIE_NAME: str = "navigen_csrf"
    CSRF_HEADER_NAME: str = "X-CSRF-Token"
    CSRF_COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
    CSRF_COOKIE_SECURE: bool = False

    # Rate Limiting
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_STORAGE: Literal["memory", "redis"] = "memory"
    REDIS_URL: str | None = None
    RATE_LIMIT_LOGIN_MAX: int = 5
    RATE_LIMIT_LOGIN_WINDOW_SECONDS: int = 300  # 5 minutes
    RATE_LIMIT_OTP_MAX: int = 10
    RATE_LIMIT_OTP_WINDOW_SECONDS: int = 300  # 5 minutes
    RATE_LIMIT_PW_RESET_MAX: int = 5
    RATE_LIMIT_PW_RESET_WINDOW_SECONDS: int = 900  # 15 minutes
    RATE_LIMIT_REGISTRATION_MAX: int = 5
    RATE_LIMIT_REGISTRATION_WINDOW_SECONDS: int = 3600  # 1 hour
    RATE_LIMIT_INVITATION_ACCEPT_MAX: int = 5
    RATE_LIMIT_INVITATION_ACCEPT_WINDOW_SECONDS: int = 900  # 15 minutes

    # Security Headers & Request Limits
    MAX_REQUEST_BODY_BYTES: int = 5 * 1024 * 1024  # 5 MB
    HSTS_ENABLED: bool = False
    HSTS_MAX_AGE_SECONDS: int = 31536000

    # Email / SMTP
    EMAIL_REQUIRED: bool = False
    EMAIL_PROVIDER: str = "smtp"
    EMAIL_FROM: str = "noreply@navigenpharma.net"
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_TLS: bool = True

    # Tokens & Lifecycles
    OTP_EXPIRY_MINUTES: int = 15
    OTP_MAX_ATTEMPTS: int = 5
    PASSWORD_RESET_EXPIRY_HOURS: int = 1
    INVITATION_EXPIRY_HOURS: int = 72
    SESSION_IDLE_TIMEOUT_SECONDS: int = 86400  # 24 hours
    SESSION_ABSOLUTE_TIMEOUT_SECONDS: int = 604800  # 7 days

    # Admin Bootstrap (optional first-admin creation on empty DB)
    ADMIN_BOOTSTRAP_PASSWORD: str = ""

    # Stock Source for Sales Invoices
    SALE_STOCK_SOURCE: Literal["warehouse", "rep"] = "warehouse"

    # OCR Pipeline
    UPLOAD_ROOT_DIR: str = ""
    OCR_ENABLED: bool = True
    OCR_ENGINE: Literal["local", "easyocr", "tesseract", "invoice_ocr", "hybrid", "paddle"] = "local"
    OCR_TABLE_PARSER: Literal["legacy", "new"] = "new"
    OCR_REREAD_FLAGGED: bool = True
    OCR_BOX_PAD_RATIO: float = 0.12
    OCR_PADDLE_UNCLIP_RATIO: float = 1.5
    OCR_PADDLE_BOX_THRESH: float = 0.6
    OCR_PADDLE_TWO_PASS: bool = False
    OCR_BACKEND: Literal["groq", "gemini", "claude"] = "groq"
    OCR_MODEL: str = ""
    OCR_EXTERNAL_ENABLED: bool = False
    GEMINI_ENABLED: bool = False
    GEMINI_MODEL: str = "gemini-2.5-flash"
    PADDLE_TEST_ENABLED: bool = False
    PADDLE_PYTHON: str = ""
    PADDLE_WORKER: str = ""
    OCR_LANGUAGES: str = "ar,en"
    OCR_PDF_MAX_PAGES: int = 20
    OCR_PDF_DPI: int = 220
    OCR_MAX_SIDE: int = 2000
    OCR_MAX_CONCURRENCY: int = 2
    OCR_REVIEW_CONFIDENCE_THRESHOLD: float = 70.0
    OCR_CRITICAL_FIELD_CONF_THRESHOLD: float = 80.0
    OCR_MATCH_AUTO_THRESHOLD: float = 92.0
    OCR_MATCH_SUGGEST_THRESHOLD: float = 75.0
    OCR_MATCH_MARGIN: float = 5.0
    OCR_TIMEOUT_SECONDS: int = 45
    OCR_PRODUCT_MATCH_THRESHOLD: float = 75.0
    GROQ_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE) if _ENV_FILE.exists() else ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("DATABASE_URL", "ALEMBIC_DATABASE_URL", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        """Convert postgres:// or postgresql:// URLs (e.g. Neon) to SQLAlchemy's psycopg v3 driver."""
        if not isinstance(value, str):
            return value
        url = value.strip()
        if not url:
            return url
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://"):]
        return url

    @model_validator(mode="after")
    def validate_ocr_configuration(self) -> "Settings":
        """Normalize SMTP credentials and validate OCR, email, and production URL configuration at startup."""
        self.SMTP_HOST = (self.SMTP_HOST or "").strip().strip('"').strip("'")
        self.SMTP_USER = (self.SMTP_USER or "").strip().strip('"').strip("'")
        self.EMAIL_FROM = (self.EMAIL_FROM or "").strip().strip('"').strip("'")
        if self.SMTP_PASSWORD:
            pw = self.SMTP_PASSWORD.strip()
            if (pw.startswith('"') and pw.endswith('"')) or (pw.startswith("'") and pw.endswith("'")):
                pw = pw[1:-1].strip()
            # Gmail App Passwords are often copied as 4 groups of 4 chars separated by spaces
            self.SMTP_PASSWORD = pw.replace(" ", "")

        if self.OCR_ENGINE == "invoice_ocr" and not self.OCR_EXTERNAL_ENABLED:
            raise ValueError(
                "OCR_ENGINE='invoice_ocr' cannot be selected unless OCR_EXTERNAL_ENABLED=true."
            )
        if self.EMAIL_REQUIRED and not (self.SMTP_HOST and self.SMTP_USER and self.SMTP_PASSWORD):
            raise ValueError(
                "EMAIL_REQUIRED=true requires SMTP_HOST, SMTP_USER, and SMTP_PASSWORD to be configured."
            )
        if self.APP_ENV == "production" and (
            "localhost" in self.FRONTEND_URL.lower() or "127.0.0.1" in self.FRONTEND_URL
        ):
            raise ValueError(
                "FRONTEND_URL cannot point to localhost or 127.0.0.1 when APP_ENV='production'."
            )
        return self

    @model_validator(mode="after")
    def validate_production_configuration(self) -> "Settings":
        """Fail startup in production when required secrets are missing, weak, or default."""
        if self.APP_ENV == "production":
            # 1. Validate SECRET_KEY
            if not self.SECRET_KEY or len(self.SECRET_KEY) < 32:
                raise ValueError("In production, SECRET_KEY must be at least 32 characters long.")
            if self.SECRET_KEY == DEFAULT_DEV_SECRET or "change-in-production" in self.SECRET_KEY:
                raise ValueError("In production, SECRET_KEY cannot use default development values.")

            # 2. Validate BOOTSTRAP_SECRET
            if not self.BOOTSTRAP_SECRET or len(self.BOOTSTRAP_SECRET) < 32:
                raise ValueError("In production, BOOTSTRAP_SECRET must be at least 32 characters long.")
            if self.BOOTSTRAP_SECRET == DEFAULT_DEV_BOOTSTRAP:
                raise ValueError("In production, BOOTSTRAP_SECRET cannot use default development values.")

            # 3. Enforce secure cookies in production
            self.COOKIE_SECURE = True
            self.CSRF_COOKIE_SECURE = True
            self.HSTS_ENABLED = True

            # 4. Never silently retain localhost CORS defaults in production
            if self.CORS_ORIGINS == DEFAULT_DEV_CORS_ORIGINS:
                self.CORS_ORIGINS = [self.FRONTEND_URL.rstrip("/")]
            for origin in self.CORS_ORIGINS:
                low = origin.lower()
                if "localhost" in low or "127.0.0.1" in low:
                    raise ValueError(
                        "In production, CORS_ORIGINS cannot include localhost or 127.0.0.1."
                    )

        return self


settings = Settings()
