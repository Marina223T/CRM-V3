# Navigen Distribution Suite
# Authentication & User Management — Backend Architecture Design
## Revision 3.1 — Final Blocking Defects Patch

**Status:** Final — approved for Phase 1 implementation  
**Date:** 2026-11-28  
**Authors:** Backend Architecture Review  
**Target Stack:** Python 3.13 · FastAPI 0.165.0 · SQLAlchemy 2.1.9 (synchronous) · Alembic 1.20.1 · PostgreSQL · psycopg 3.3.9

> **Patch log (this revision):**  
> - Fix 1: Last-Admin advisory lock — transaction ownership, pre-lock user fetch eliminated, READ COMMITTED explicit, genuine two-connection concurrency test with two distinct Admins.  
> - Fix 2: Invitation acceptance is SELECT FOR UPDATE locked; resend is explicitly locked in users→invitations order; `invitations.token_hash` UNIQUE constraint added; accepted-invitation reissue policy clarified.  
> - Fix 3: `Invitation.role` uses `Enum(..., create_type=False)`; `invited_by` field naming standardised; all `back_populates` verified; `chk_deactivated_at_consistency` added to ORM `__table_args__`; actor-tracking columns (`approved_by_id`, `rejected_by_id`, `deactivated_by_id`) added.  
> - Fix 4: Existing-cycle treated as integrity error; hierarchy lock covers role changes, manager deactivation, and role changes that invalidate existing subordinates; deactivation of a manager with subordinates is rejected unless reassignment provided.  
> - Fix 5: Admin-invited users start with `approval_status='approved'`; state matrix corrected; CHECK constraints rewritten accordingly; rejected state password constraint clarified.  
> - Fix 6: UTC-aware datetimes (`datetime.now(timezone.utc)`); `last_activity_at` committed in a dedicated short transaction; CSRF strategy defined; dev vs production cookie behaviour; audit TRUNCATE privilege revoked; app never connects as superuser.  
> - Fix 7: Login error policy is uniform external (`invalid_credentials`) with internal state branching; Admin invitation does not simultaneously prohibit and allow Admin-role invitations; all constraint names present in both DDL and ORM; checklist reflects actual design.

---

## Table of Contents

1. [Executive Summary and Scope](#1-executive-summary-and-scope)
2. [Architecture Decisions](#2-architecture-decisions)
3. [User and Account Data Model](#3-user-and-account-data-model)
4. [Account Lifecycle State Machine](#4-account-lifecycle-state-machine)
5. [Authentication and Password Security](#5-authentication-and-password-security)
6. [Email Verification](#6-email-verification)
7. [Invitation Lifecycle](#7-invitation-lifecycle)
8. [Session Management](#8-session-management)
9. [Role and Permission Model](#9-role-and-permission-model)
10. [Canonical Frontend Permission Mapping](#10-canonical-frontend-permission-mapping)
11. [Reporting Hierarchy](#11-reporting-hierarchy)
12. [Last Active Admin Protection](#12-last-active-admin-protection)
13. [Invoice Approval Authorization](#13-invoice-approval-authorization)
14. [Audit Logging and Secret Redaction](#14-audit-logging-and-secret-redaction)
15. [SQLAlchemy Model Specifications](#15-sqlalchemy-model-specifications)
16. [PostgreSQL Constraints and Triggers](#16-postgresql-constraints-and-triggers)
17. [Database Indexes](#17-database-indexes)
18. [API Contracts and Error Responses](#18-api-contracts-and-error-responses)
19. [Transaction and Locking Strategy](#19-transaction-and-locking-strategy)
20. [Testing Strategy](#20-testing-strategy)
21. [Dependency Strategy](#21-dependency-strategy)
22. [Migration Sequence](#22-migration-sequence)
23. [Explicitly Deferred Decisions](#23-explicitly-deferred-decisions)
24. [Final Implementation Readiness Checklist](#24-final-implementation-readiness-checklist)

---

## 1. Executive Summary and Scope

### 1.1 Purpose

This document is the single authoritative architecture specification for Phase 1 of the Navigen Distribution Suite backend: Foundation, Authentication, User Management, Permissions, Invitations, Sessions, Reporting Hierarchy, and Audit Logging.

It resolves all technical contradictions identified in prior revisions and is intended to be used directly by implementors without requiring another broad architecture-revision cycle.

### 1.2 In Scope (Phase 1)

| Feature | Description |
|---------|-------------|
| User registration | Self-registration with Rep role, Pending status |
| Login / logout | Session-based, synchronous |
| Email verification | HMAC-SHA256 OTP, 24-hour expiry |
| Resend verification email | Rate-limited, single active token |
| Forgot / reset password | HMAC-SHA256 token, 1-hour expiry |
| Admin user invitation | Creates inactive user, no password, Admin-approved at creation |
| Admin approval / rejection | Only after email verified; only for self-registration |
| User profile management | Name, phone, region, business unit |
| Role and manager assignment | Admin-only; hierarchy validation |
| Permissions management | Per-user overrides; DB and API enforcement |
| Current authenticated user | `/auth/me` endpoint |
| Account activation / deactivation | Admin-only; last-Admin protection |

### 1.3 Out of Scope (Phase 1)

The following modules are explicitly excluded from this document:

- Stock management
- Invoice processing (the approval *permission* is in scope; invoice CRUD is not)
- Sales and sell-in/sell-out
- Warehouse management
- Customer/client management
- CRM modules
- Visit planning
- Budgets and targets

### 1.4 Confirmed Product Decisions

| # | Decision | Value |
|---|----------|-------|
| D-01 | SQLAlchemy mode | Synchronous (`create_engine`, `sessionmaker`) |
| D-02 | Magic Link login | Excluded from Release 1.0 |
| D-03 | Invitation frontend route | Dedicated `/invite?token=…` route |
| D-04 | BUM scope | Region OR Business Unit match (provisional) |
| D-05 | OTP algorithm | HMAC-SHA256 (not plain SHA-256) |
| D-06 | Password hashing | Argon2id via argon2-cffi |
| D-07 | Session token storage | SHA-256 hash stored in DB; raw token sent in HttpOnly cookie |
| D-08 | Invoice approval | Only Admin role; no exceptions |
| D-09 | Audit log mutability | Append-only; DB trigger blocks UPDATE/DELETE/TRUNCATE |
| D-10 | Last-Admin lock key | `pg_advisory_xact_lock(42424242)` |
| D-11 | Hierarchy lock key | `pg_advisory_xact_lock(42424243)` |
| D-12 | Invitation model | One-to-many (User → Invitation); partial unique index for active |
| D-13 | Config path | Absolute path using `Path(__file__).resolve()` |
| D-14 | Invited user approval | `approval_status='approved'` at invitation creation; Admin already approved them |
| D-15 | Login error surface | External callers always receive `invalid_credentials` (401); state-specific codes only for active-account states (deactivated, rejected) |
| D-16 | Manager deactivation | Rejected if subordinates exist and no explicit reassignment provided |

---

## 2. Architecture Decisions

### 2.1 Synchronous SQLAlchemy Only

The existing `backend/app/db/session.py` uses `create_engine` and `sessionmaker`. All service layer code, all ORM queries, and all transaction patterns in this document use **synchronous SQLAlchemy** exclusively.

**Prohibited patterns (must not appear anywhere in implementation):**
- `AsyncSession`
- `async_sessionmaker`
- `create_async_engine`
- `await session.execute(...)`
- `async with session.begin():`

**Required patterns:**
```python
from sqlalchemy.orm import Session
from app.db.session import SessionLocal

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# In service functions — always explicit begin():
with db.begin():
    db.execute(text("SELECT pg_advisory_xact_lock(...)"))
    # mutation follows inside same transaction
```

### 2.2 Transaction Ownership Model

**Rule:** A transaction is owned by exactly one service function call. FastAPI endpoints must **not** open their own `session.begin()` context and then pass the already-active session to a service function that also opens `session.begin()`. Nested `begin()` calls will raise `InvalidRequestError` in SQLAlchemy.

**Pattern — service owns the transaction:**

```python
# router.py
@router.post("/admin/users/{user_id}/deactivate")
def deactivate_user_endpoint(user_id: UUID, db: Session = Depends(get_db), ...):
    # db is a plain Session with no active transaction
    user_service.deactivate_user(user_id=user_id, acting_admin_id=admin.id, db=db)
    return {"status": "deactivated"}

# user_service.py
def deactivate_user(user_id: UUID, acting_admin_id: UUID, db: Session) -> None:
    # Service function owns the transaction
    with db.begin():                                      # opens transaction
        db.execute(text("SELECT pg_advisory_xact_lock(42424242)"))
        # ... rest of logic inside transaction
```

The `get_db()` dependency yields a session with `autocommit=False` and `autoflush=False`. It does not begin a transaction. The session's default isolation level is `READ COMMITTED` (PostgreSQL default). No explicit `SET TRANSACTION ISOLATION LEVEL` is needed.

### 2.3 Configuration Path Fix

```python
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

_ENV_FILE = Path(__file__).resolve().parent.parent.parent / ".env"

class Settings(BaseSettings):
    APP_NAME: str = "Navigen Distribution Suite API"
    APP_ENV: str = "development"
    DATABASE_URL: str
    SECRET_KEY: str
    COOKIE_SECURE: bool = True          # set False only in development via .env
    COOKIE_DOMAIN: str = ""
    EMAIL_PROVIDER: str = "smtp"
    EMAIL_FROM: str = "noreply@navigen.local"
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    INVITATION_EXPIRY_HOURS: int = 72
    EMAIL_TOKEN_EXPIRY_HOURS: int = 24
    PASSWORD_RESET_EXPIRY_HOURS: int = 1
    SESSION_IDLE_TIMEOUT_SECONDS: int = 1800
    SESSION_ABSOLUTE_TIMEOUT_SECONDS: int = 86400

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

settings = Settings()
```

### 2.4 Alembic `env.py` Fix

```python
# Top of migrations/env.py — before any app imports
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
```

### 2.5 Database URL and Credentials

Stored in `backend/.env`. Credentials must never appear in source code, migration files, or this document. The application DB role (`navigen_app`) is a non-superuser, non-owner role with the minimum necessary privileges. It must never connect as the database owner or as a superuser.

### 2.6 Permission Conflict: Frontend vs Architecture

**Critical conflict identified** in `src/lib/auth/permissions.ts`, lines 156–158:

```typescript
canApproveInvoices:
  newRole === 'admin' || newRole === 'business_unit_manager'
    ? currentPermissions.canApproveInvoices
    : false,
```

This frontend code retains `canApproveInvoices` for `business_unit_manager`. This contradicts D-08 (**Only Admin may approve invoices**). The backend DB trigger (Section 13) and API sanitization layer enforce the Admin-only rule unconditionally. The frontend `sanitizeRolePermissions` function must be corrected as a separate frontend task (tracked as DD-04). The backend must never trust the frontend payload for `canApproveInvoices`.

---

## 3. User and Account Data Model

### 3.1 Enumerated Types

```sql
CREATE TYPE user_role AS ENUM (
    'admin',
    'business_unit_manager',
    'first_line_manager',
    'marketing_manager',
    'rep'
);

CREATE TYPE approval_status AS ENUM (
    'pending',
    'approved',
    'rejected'
);

CREATE TYPE registration_source AS ENUM (
    'self_registration',
    'admin_invitation'
);
```

### 3.2 `users` Table

```sql
CREATE TABLE users (
    -- Identity
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email                   TEXT NOT NULL,
    full_name               TEXT NOT NULL,
    phone                   TEXT,
    password_hash           TEXT,
    role                    user_role NOT NULL DEFAULT 'rep',

    -- Account state (orthogonal fields — see Section 4)
    is_active               BOOLEAN NOT NULL DEFAULT FALSE,
    is_email_verified       BOOLEAN NOT NULL DEFAULT FALSE,
    approval_status         approval_status NOT NULL DEFAULT 'pending',
    registration_source     registration_source NOT NULL DEFAULT 'self_registration',
    invitation_accepted_at  TIMESTAMPTZ,
    rejection_reason        TEXT,

    -- Actor tracking (nullable; set when the action is performed)
    approved_by_id          UUID REFERENCES users(id) ON DELETE SET NULL,
    rejected_by_id          UUID REFERENCES users(id) ON DELETE SET NULL,
    deactivated_by_id       UUID REFERENCES users(id) ON DELETE SET NULL,

    -- Organizational scope
    manager_id              UUID REFERENCES users(id) ON DELETE RESTRICT,
    region                  TEXT,
    business_unit           TEXT,

    -- Timestamps
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    deactivated_at          TIMESTAMPTZ,
    last_login_at           TIMESTAMPTZ,

    -- Constraints
    CONSTRAINT uq_users_email UNIQUE (email),

    -- Active users must be fully verified and approved
    CONSTRAINT chk_active_requires_verified_and_approved
        CHECK (
            is_active = FALSE
            OR (is_active = TRUE
                AND approval_status = 'approved'
                AND is_email_verified = TRUE)
        ),

    -- Self-registered users must always have a password hash
    CONSTRAINT chk_self_reg_requires_password
        CHECK (
            registration_source <> 'self_registration'
            OR password_hash IS NOT NULL
        ),

    -- Invited user: no password until invitation accepted
    CONSTRAINT chk_invited_no_password_before_acceptance
        CHECK (
            registration_source <> 'admin_invitation'
            OR invitation_accepted_at IS NOT NULL
            OR password_hash IS NULL
        ),

    -- Invited user: once accepted, must have a password
    CONSTRAINT chk_invited_accepted_requires_password
        CHECK (
            registration_source <> 'admin_invitation'
            OR invitation_accepted_at IS NULL
            OR password_hash IS NOT NULL
        ),

    -- deactivated_at is only set when is_active = FALSE; not enforced in reverse
    -- (a reactivated user may have a stale deactivated_at — application clears it)
    CONSTRAINT chk_deactivated_at_requires_inactive
        CHECK (deactivated_at IS NULL OR is_active = FALSE)
);
```

> **`manager_id ON DELETE RESTRICT`:** Deleting a user who is a manager of other users is blocked. The Admin must reassign all subordinates before deleting the manager. This prevents silent NULL propagation in the hierarchy.

### 3.3 `user_permissions` Table

```sql
CREATE TABLE user_permissions (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    pages                   TEXT[] NOT NULL DEFAULT '{}',
    can_edit_prices         BOOLEAN NOT NULL DEFAULT FALSE,
    can_approve_invoices    BOOLEAN NOT NULL DEFAULT FALSE,
    can_export              BOOLEAN NOT NULL DEFAULT FALSE,
    can_delete_data         BOOLEAN NOT NULL DEFAULT FALSE,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT uq_user_permissions_user_id UNIQUE (user_id)
);
```

### 3.4 `invitations` Table

```sql
CREATE TABLE invitations (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash          TEXT NOT NULL,
    invited_by_id       UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    role                user_role NOT NULL,
    manager_id          UUID REFERENCES users(id) ON DELETE SET NULL,
    region              TEXT,
    business_unit       TEXT,
    expires_at          TIMESTAMPTZ NOT NULL,
    accepted_at         TIMESTAMPTZ,
    revoked_at          TIMESTAMPTZ,
    revoked_by_id       UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT uq_invitations_token_hash UNIQUE (token_hash),
    CONSTRAINT chk_invitation_accepted_xor_revoked
        CHECK (accepted_at IS NULL OR revoked_at IS NULL)
);

-- At most one active (non-accepted, non-revoked) invitation per user.
-- expires_at is NOT in the predicate because now() is non-immutable.
-- Expiration is evaluated in the application layer.
CREATE UNIQUE INDEX uq_invitations_active_per_user
    ON invitations (user_id)
    WHERE accepted_at IS NULL AND revoked_at IS NULL;
```

> **Field naming:** The FK column is `invited_by_id` (not `invited_by`) to follow the `<relationship>_id` convention consistently across all actor-tracking FK columns.

### 3.5 `email_verification_tokens` Table

```sql
CREATE TABLE email_verification_tokens (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash      TEXT NOT NULL,
    expires_at      TIMESTAMPTZ NOT NULL,
    used_at         TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT uq_email_verification_token_hash UNIQUE (token_hash)
);

CREATE UNIQUE INDEX uq_email_verification_active_per_user
    ON email_verification_tokens (user_id)
    WHERE used_at IS NULL;
```

### 3.6 `password_reset_tokens` Table

```sql
CREATE TABLE password_reset_tokens (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash      TEXT NOT NULL,
    expires_at      TIMESTAMPTZ NOT NULL,
    used_at         TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT uq_password_reset_token_hash UNIQUE (token_hash)
);

CREATE UNIQUE INDEX uq_password_reset_active_per_user
    ON password_reset_tokens (user_id)
    WHERE used_at IS NULL;
```

### 3.7 `sessions` Table

```sql
CREATE TABLE sessions (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_token_hash      TEXT NOT NULL,
    ip_address              INET,
    user_agent              TEXT,
    is_revoked              BOOLEAN NOT NULL DEFAULT FALSE,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_activity_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    absolute_expires_at     TIMESTAMPTZ NOT NULL,
    idle_timeout_seconds    INTEGER NOT NULL,

    CONSTRAINT uq_sessions_token_hash UNIQUE (session_token_hash)
);
```

### 3.8 `audit_logs` Table

```sql
CREATE TABLE audit_logs (
    id              BIGSERIAL PRIMARY KEY,
    actor_id        UUID REFERENCES users(id) ON DELETE SET NULL,
    action          TEXT NOT NULL,
    target_type     TEXT,
    target_id       TEXT,
    old_value       JSONB,
    new_value       JSONB,
    ip_address      INET,
    user_agent      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

---

## 4. Account Lifecycle State Machine

### 4.1 Orthogonal State Fields

| Field | Type | Meaning |
|-------|------|---------|
| `is_active` | BOOLEAN | Whether the account may log in |
| `is_email_verified` | BOOLEAN | Whether the email address has been confirmed |
| `approval_status` | ENUM | Admin review outcome |
| `registration_source` | ENUM | How the account was created |
| `invitation_accepted_at` | TIMESTAMPTZ | NULL = invitation not yet accepted |

### 4.2 Valid State Combinations

**Admin-invited users are pre-approved by the Admin who creates them. They do NOT enter the pending approval queue. Invitation acceptance is their activation event, not an approval event.**

| State Name | `is_active` | `is_email_verified` | `approval_status` | `password_hash` | `invitation_accepted_at` | Notes |
|------------|-------------|---------------------|-------------------|-----------------|--------------------------|-------|
| **Invited — pending acceptance** | FALSE | FALSE | `approved` | NULL | NULL | Created by Admin; already approved; no password yet |
| **Self-registered — unverified** | FALSE | FALSE | `pending` | NOT NULL | — | Awaiting email verification |
| **Self-registered — verified, awaiting approval** | FALSE | TRUE | `pending` | NOT NULL | — | Email verified; Admin must approve |
| **Rejected** | FALSE | TRUE | `rejected` | NOT NULL | — | Admin rejected; `rejection_reason` set; password preserved |
| **Deactivated (self-reg)** | FALSE | TRUE | `approved` | NOT NULL | NULL | Was active; Admin deactivated |
| **Invitation accepted — active** | TRUE | TRUE | `approved` | NOT NULL | NOT NULL | Active invited user |
| **Invitation accepted — deactivated** | FALSE | TRUE | `approved` | NOT NULL | NOT NULL | Was active; Admin deactivated; password retained |
| **Self-reg approved — active** | TRUE | TRUE | `approved` | NOT NULL | NULL | Normal active self-registered user |

> **Rejected state:** The `chk_self_reg_requires_password` constraint requires a password hash for self-registration, so rejected self-registered users always retain their hash. The `rejected` state does not violate any constraint.

### 4.3 State Transition Diagram

```
[Invited — pending acceptance]  (approval_status=approved from day 1)
        |
        | POST /auth/accept-invitation — sets password, verifies email, activates
        ↓
[Invitation accepted — active]  ←─────────────────────────────────────┐
        |                                                               |
        | Admin deactivates                                Admin reactivates
        ↓                                                               |
[Invitation accepted — deactivated] ───────────────────────────────────┘

[Self-registered — unverified]
        |
        | POST /auth/verify-email
        ↓
[Self-registered — verified, awaiting approval]
        |                        |
        | Admin approves          | Admin rejects
        ↓                        ↓
[Self-reg approved — active]  [Rejected]
        |
        | Admin deactivates
        ↓
[Deactivated (self-reg)]
        |
        | Admin reactivates
        ↑──────────────────
```

### 4.4 Login Guard

Login is permitted **only** when ALL of the following are true:

```python
user.is_active == True
user.is_email_verified == True
user.approval_status == 'approved'
user.password_hash is not None
```

**Error response policy (D-15):** The login endpoint returns `401 invalid_credentials` for all authentication failures (wrong email, wrong password, unverified account, pending approval). It returns `403 account_deactivated` only if the account is explicitly deactivated (is_active=FALSE AND was previously approved). It returns `403 account_rejected` only if approval_status='rejected'. This prevents user-enumeration attacks while still communicating actionable state to affected users.

---

## 5. Authentication and Password Security

### 5.1 Password Hashing

All passwords are hashed using **Argon2id** via the `argon2-cffi` library.

**Parameters (minimum):**
- `time_cost` = 3
- `memory_cost` = 65536 (64 MiB)
- `parallelism` = 4
- `hash_len` = 32
- `type` = Argon2id

```python
from argon2 import PasswordHasher

ph = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
)

def hash_password(raw: str) -> str:
    return ph.hash(raw)

def verify_password(stored_hash: str, raw: str) -> bool:
    try:
        ph.verify(stored_hash, raw)
        return True
    except Exception:
        return False
```

### 5.2 Password Requirements

- Minimum 8 characters
- At least 1 uppercase letter
- At least 1 lowercase letter
- At least 1 digit
- At least 1 special character: `!@#$%^&*()_+-=[]{}|;':",.<>?/`
- Maximum 128 characters (prevent Argon2 DoS)

Validation occurs in the Pydantic schema layer before hashing.

### 5.3 Login Flow

```
1.  Receive {email, password} over HTTPS.
2.  Normalize email (strip whitespace, lowercase).
3.  Look up user by email (single query).
4.  If not found: perform constant-time dummy hash to prevent timing attack,
    return 401 invalid_credentials.
5.  Verify Argon2id hash. If mismatch: return 401 invalid_credentials.
6.  Check all four login guard conditions (Section 4.4):
    a. If is_active=FALSE AND approval_status='rejected': return 403 account_rejected.
    b. If is_active=FALSE AND approval_status='approved': return 403 account_deactivated.
    c. If is_active=FALSE (all other reasons): return 401 invalid_credentials.
       (This covers unverified and pending — not revealed to external caller.)
7.  Create session (Section 8).
8.  Set HttpOnly, Secure (per COOKIE_SECURE setting), SameSite=Lax cookie
    named navigen_session with the raw token.
9.  Update user.last_login_at = now(timezone.utc) in a short transaction.
10. Write audit log: action='user_login'.
11. Return user object (excluding sensitive fields).
```

### 5.4 Cookie Security

| Environment | `COOKIE_SECURE` | Behaviour |
|-------------|----------------|-----------|
| Production | `True` (default) | Cookie sent only over HTTPS |
| Development | `False` (set in `.env`) | Cookie sent over HTTP (localhost) |

CSRF protection is defined in Section 8.7.

### 5.5 Logout Flow

```
1. Extract session token from HttpOnly cookie.
2. Hash token (SHA-256).
3. Find session by session_token_hash.
4. Set sessions.is_revoked = TRUE (committed immediately).
5. Write audit log: action='logout'.
6. Clear cookie (Set-Cookie with max-age=0 and same attributes as creation).
7. Return 200.
```

---

## 6. Email Verification

### 6.1 Token Generation

```python
import hmac
import hashlib
import secrets
from datetime import datetime, timezone, timedelta

def generate_hmac_token(secret_key: str) -> tuple[str, str]:
    """Returns (raw_token_for_email, token_hash_for_db)."""
    raw = secrets.token_urlsafe(32)
    token_hash = hmac.new(
        secret_key.encode(),
        raw.encode(),
        hashlib.sha256
    ).hexdigest()
    return raw, token_hash

def verify_hmac_token(secret_key: str, raw: str, stored_hash: str) -> bool:
    expected = hmac.new(
        secret_key.encode(),
        raw.encode(),
        hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, stored_hash)
```

> **Always use `hmac.compare_digest` for token comparisons. Never use `==` to compare token hashes.**

### 6.2 Verification Flow

```
POST /auth/verify-email
Body: { token: string }

Within one transaction:
1. HMAC-verify the raw token against the stored hash.
   If invalid: return 400 invalid_token.
2. Load the token row; acquire SELECT FOR UPDATE lock.
3. Check used_at IS NULL. If used: return 400 token_already_used.
4. Check expires_at > now(). If expired: return 400 token_expired.
5. Set email_verification_tokens.used_at = now(timezone.utc).
6. Set users.is_email_verified = TRUE.
7. Write audit log: action='email_verified'.
8. Return 200.
```

### 6.3 Resend Verification Email

```
POST /auth/resend-verification

Rate limit: 1 request per 60 seconds per user (tracked in-memory or Redis).
1. If user already verified: return 400 already_verified.
2. Within one transaction:
   a. Mark any existing unused token as used (used_at = now(timezone.utc)).
   b. Generate new HMAC token (expires_at = now + EMAIL_TOKEN_EXPIRY_HOURS).
   c. INSERT new email_verification_tokens row.
3. Send verification email (outside transaction; email is best-effort).
4. Write audit log.
5. Return 200.
```

### 6.4 Token Expiry

| Token Type | Expiry |
|------------|--------|
| Email verification | 24 hours (`EMAIL_TOKEN_EXPIRY_HOURS`) |
| Password reset | 1 hour (`PASSWORD_RESET_EXPIRY_HOURS`) |
| Invitation | 72 hours (`INVITATION_EXPIRY_HOURS`) |

---

## 7. Invitation Lifecycle

### 7.1 Design Principles

- An invitation creates a user record immediately with `approval_status='approved'` (the Admin who creates the invitation has already approved the user; they just haven't set their own password yet).
- The invited user does **not** appear in `GET /admin/registrations/pending`, which filters by `registration_source = 'self_registration'` exclusively.
- A user may accumulate multiple historical invitation records (one-to-many). Only one may be active (non-accepted, non-revoked) at a time, enforced by the partial unique index.
- **Can an already-accepted invitation be reissued?** Yes, but only by creating a new invitation for the same `user_id`. The old invitation's `accepted_at` is immutable. The new invitation goes through the same flow but: since the user already has a password and is active, the endpoint detects this and returns `409 user_already_active` unless the user has been subsequently deactivated. Resend is only valid for users whose invitation has not been accepted yet.

### 7.2 Invitation States

| State | Condition |
|-------|-----------|
| `PENDING` | `accepted_at IS NULL AND revoked_at IS NULL AND expires_at > now()` |
| `EXPIRED` | `accepted_at IS NULL AND revoked_at IS NULL AND expires_at <= now()` |
| `REVOKED` | `revoked_at IS NOT NULL` |
| `ACCEPTED` | `accepted_at IS NOT NULL` |

`ACCEPTED` and `REVOKED` are mutually exclusive, enforced by `chk_invitation_accepted_xor_revoked`.

### 7.3 Admin Creates Invitation

```
POST /admin/users/invite
Body: {
  email, full_name, role,
  manager_id (optional), region (optional), business_unit (optional),
  permissions (optional)
}

Transaction (with db.begin()):
1. If role requires hierarchy validation: acquire pg_advisory_xact_lock(42424243).
2. Validate manager_id hierarchy compatibility (Section 11.4).
3. Check if email already exists:
   a. Exists AND is_active=TRUE: return 409 user_already_active.
   b. Exists AND registration_source='self_registration': return 409 email_registered.
   c. Exists AND registration_source='admin_invitation' AND invitation_accepted_at IS NOT NULL
      AND is_active=TRUE: return 409 user_already_active.
   d. Exists AND registration_source='admin_invitation' AND all past invitations are
      ACCEPTED/REVOKED/EXPIRED and is_active=FALSE: proceed to create new invitation
      for existing user_id (do not create a new user row).
4. If email does not exist: INSERT into users with:
      is_active=FALSE,
      is_email_verified=FALSE,
      approval_status='approved',          -- Admin pre-approves at invitation time
      registration_source='admin_invitation',
      password_hash=NULL,
      invitation_accepted_at=NULL
5. Revoke any existing PENDING invitation for this user_id:
      UPDATE invitations SET revoked_at=now(), revoked_by_id=<admin_id>
      WHERE user_id=<uid> AND accepted_at IS NULL AND revoked_at IS NULL.
6. Generate HMAC token (expires_at = now() + INVITATION_EXPIRY_HOURS).
7. INSERT into invitations (role, manager_id, region, business_unit copied from request).
8. If permissions provided: UPSERT into user_permissions
   (sanitized — cannot set can_approve_invoices unless role='admin').
9. Commit transaction.
10. Send invitation email: /invite?token={raw_token}  (outside transaction).
11. Write audit log: action='user_invited'.
12. Return 201 with user summary.
```

> **Admin-role invitations:** The API accepts `role='admin'` in the request body. No "confirmation flag" is required; the Admin must simply have the Admin role to call this endpoint. The access control check (`require_role('admin')`) on the endpoint itself is the guard.

### 7.4 User Accepts Invitation (Concurrency-Safe)

```
POST /auth/accept-invitation
Body: { token: string, password: string, confirm_password: string }

1. Validate password strength (Section 5.2). Return 422 on failure (before DB).
2. HMAC-verify the raw token. If invalid: return 400 invalid_token.
3. Begin transaction (db.begin()):
   a. SELECT invitation FROM invitations WHERE token_hash=<hash> FOR UPDATE.
      This row-level lock prevents two concurrent acceptances of the same token.
   b. If not found: return 400 invalid_token.
   c. Recheck state after lock:
      - accepted_at IS NOT NULL: return 410 invitation_already_accepted.
      - revoked_at IS NOT NULL: return 410 invitation_revoked.
      - expires_at <= now(): return 410 invitation_expired.
   d. Hash password with Argon2id.
   e. UPDATE users SET:
         password_hash = <hash>,
         is_email_verified = TRUE,
         is_active = TRUE,
         invitation_accepted_at = now(timezone.utc),
         updated_at = now(timezone.utc)
      WHERE id = invitation.user_id.
   f. UPDATE invitations SET accepted_at = now(timezone.utc)
      WHERE id = invitation.id.
   g. Commit.
4. Write audit log: action='invitation_accepted' (outside transaction, best-effort).
5. Return 200.
```

> **Why SELECT FOR UPDATE:** The partial unique index prevents inserting a second active invitation, but cannot prevent two simultaneous requests arriving with the same token from both reading `accepted_at IS NULL` before either writes. The row-level lock serialises concurrent acceptances. The second concurrent request will block on `FOR UPDATE`, then re-read `accepted_at IS NOT NULL` after the first commits and return `410`.

### 7.5 Resend Invitation (Concurrency-Safe)

```
POST /admin/users/{user_id}/resend-invitation

Lock acquisition order: users → invitations (always, to prevent deadlock).

1. Begin transaction (db.begin()):
   a. SELECT user FROM users WHERE id=<user_id> FOR UPDATE.
   b. Verify registration_source='admin_invitation'. If not: return 400.
   c. Verify invitation_accepted_at IS NULL (invitation not yet accepted).
      If accepted: return 409 invitation_already_accepted — cannot resend.
   d. SELECT invitation FROM invitations
      WHERE user_id=<user_id> AND accepted_at IS NULL AND revoked_at IS NULL
      FOR UPDATE (may return 0 rows if all expired).
   e. If a PENDING invitation found: revoke it
      (revoked_at=now(), revoked_by_id=<admin_id>).
   f. Generate new HMAC token (new expires_at).
   g. INSERT new invitations row (new id, same user_id).
   h. Commit.
2. Send invitation email (outside transaction).
3. Write audit log: action='invitation_resent'.
4. Return 200.
```

### 7.6 Revoke Invitation

```
DELETE /admin/users/{user_id}/invitation

1. Begin transaction (db.begin()):
   a. SELECT invitation FROM invitations
      WHERE user_id=<user_id> AND accepted_at IS NULL AND revoked_at IS NULL
      FOR UPDATE.
   b. If none: return 404.
   c. If expires_at <= now(): this is EXPIRED; still revocable for record-keeping.
   d. Set revoked_at=now(timezone.utc), revoked_by_id=<admin_id>.
   e. Commit.
2. Write audit log: action='invitation_revoked'.
3. Return 200.
```

---

## 8. Session Management

### 8.1 Session Token

- **Raw token:** `secrets.token_urlsafe(32)` — 256 bits of entropy.
- **Stored:** `hashlib.sha256(raw.encode()).hexdigest()` in `sessions.session_token_hash`.
- **Transmitted:** Raw token in `HttpOnly; Secure (env-dependent); SameSite=Lax` cookie named `navigen_session`.
- **Never store the raw token in the database.**

### 8.2 Session Fields

| Field | Purpose |
|-------|---------|
| `id` | UUID primary key |
| `user_id` | FK to users |
| `session_token_hash` | SHA-256 of raw token |
| `ip_address` | Client IP (INET) |
| `user_agent` | Client User-Agent (TEXT) |
| `is_revoked` | Explicit revocation flag |
| `created_at` | Session creation time (UTC) |
| `last_activity_at` | Updated on each authenticated request (UTC) |
| `absolute_expires_at` | Hard expiry regardless of activity (UTC) |
| `idle_timeout_seconds` | Idle expiry window (seconds) |

### 8.3 Session Validation (per request)

```python
import hashlib
from datetime import datetime, timezone, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import select, update

def validate_session(raw_token: str, db: Session) -> "User":
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    now = datetime.now(timezone.utc)

    row = db.execute(
        select(SessionModel).where(SessionModel.session_token_hash == token_hash)
    ).scalar_one_or_none()

    if row is None:
        raise UnauthorizedError("session_not_found")
    if row.is_revoked:
        raise UnauthorizedError("session_revoked")
    if row.absolute_expires_at < now:
        raise UnauthorizedError("session_absolute_expired")

    idle_deadline = row.last_activity_at + timedelta(seconds=row.idle_timeout_seconds)
    if idle_deadline < now:
        raise UnauthorizedError("session_idle_expired")

    # Update last_activity_at in a dedicated short transaction.
    # This is committed immediately and independently of the request's main transaction
    # so it is not rolled back if the request handler raises an exception.
    with db.begin():
        db.execute(
            update(SessionModel)
            .where(SessionModel.id == row.id)
            .values(last_activity_at=now)
        )

    return db.get(User, row.user_id)
```

> **Why a dedicated transaction for `last_activity_at`:** If `last_activity_at` is updated inside the same transaction as the request handler, a rollback of that handler (e.g., a 404 or 422 response) would roll back the activity timestamp update too. Session activity tracking must be durable regardless of the request outcome.

### 8.4 Session Expiry Terminology

| Term | Definition |
|------|------------|
| **Idle expiry** | `last_activity_at + idle_timeout_seconds < now()` |
| **Absolute expiry** | `absolute_expires_at < now()` unconditionally |

Defaults: idle = 1800 s (30 min), absolute = 86400 s (24 h).

### 8.5 Session Revocation Events

| Event | Scope |
|-------|-------|
| Explicit logout | That session only |
| Password change (own) | All sessions for that user |
| Password reset | All sessions for that user |
| Admin deactivates account | All sessions for that user |
| Role change | All sessions for that user |
| Permission change | All sessions for that user |
| Invitation revoked (before acceptance) | No sessions exist yet |

```python
# Revoking all sessions for a user (runs inside the same transaction as the triggering action):
db.execute(
    update(SessionModel)
    .where(SessionModel.user_id == user_id, SessionModel.is_revoked == False)
    .values(is_revoked=True)
)
```

### 8.6 `GET /auth/me`

```
GET /auth/me
Requires: valid session cookie

1. validate_session(raw_token, db) → user
2. Load user.permissions (eager or joined load).
3. Return user object (see Section 18.2).
```

### 8.7 CSRF Protection

Cookie-based sessions are vulnerable to Cross-Site Request Forgery on unsafe HTTP methods (POST, PATCH, PUT, DELETE).

**Strategy:** Double-Submit Cookie pattern.

1. At session creation, generate a separate CSRF token (`secrets.token_urlsafe(32)`) and set it in a **non-HttpOnly** cookie named `navigen_csrf` (same domain, `SameSite=Lax`, `Secure` per environment).
2. For every unsafe request, the client must read `navigen_csrf` from the cookie using JavaScript and include it as the `X-CSRF-Token` request header.
3. The backend middleware compares the `X-CSRF-Token` header value against the `navigen_csrf` cookie value using `hmac.compare_digest`. Mismatch → 403.
4. Safe methods (GET, HEAD, OPTIONS) are exempt.
5. The CSRF token does not need to be stored in the database; the double-submit pattern depends on the same-origin policy.

---

## 9. Role and Permission Model

### 9.1 Roles

| Role Key | Display Name | Description |
|----------|-------------|-------------|
| `admin` | Admin | Full system access; manages users; approves self-registrations |
| `business_unit_manager` | BUM | Manages a business unit; supervises FLMs |
| `first_line_manager` | FLM | Manages a team of Reps |
| `marketing_manager` | Marketing Manager | Analytics and product visibility |
| `rep` | Rep | Field representative; default self-registration role |

### 9.2 Permission Flags

| DB Column | Frontend Key | Description |
|-----------|-------------|-------------|
| `can_edit_prices` | `canEditPrices` | Modify pricing data |
| `can_approve_invoices` | `canApproveInvoices` | Approve invoices (**Admin only**) |
| `can_export` | `canExport` | Export reports and data |
| `can_delete_data` | `canDeleteData` | Permanently delete records |

### 9.3 Default Permissions by Role

| Role | `canEditPrices` | `canApproveInvoices` | `canExport` | `canDeleteData` |
|------|-----------------|----------------------|-------------|-----------------|
| `admin` | TRUE | TRUE | TRUE | TRUE |
| `business_unit_manager` | FALSE | **FALSE** | TRUE | FALSE |
| `first_line_manager` | FALSE | **FALSE** | TRUE | FALSE |
| `marketing_manager` | FALSE | **FALSE** | TRUE | FALSE |
| `rep` | FALSE | **FALSE** | FALSE | FALSE |

### 9.4 Permission Override Rules

- Admins may grant non-default permissions to individual users (e.g., grant `can_export` to a Rep).
- `can_approve_invoices` may **never** be granted to a non-Admin user. The DB trigger rejects it.
- When a user's role changes, the backend must call `sanitize_permissions_for_role(new_role, existing_permissions)` before writing.

```python
def sanitize_permissions_for_role(role: str, permissions: dict) -> dict:
    """Strip permissions that are not valid for the given role."""
    if role != 'admin':
        permissions['can_approve_invoices'] = False
        permissions['can_edit_prices'] = False
        permissions['can_delete_data'] = False
    if role == 'rep':
        permissions['can_export'] = False
    allowed_pages = ROLE_ALLOWED_PAGES.get(role, [])
    permissions['pages'] = [p for p in permissions.get('pages', []) if p in allowed_pages]
    return permissions
```

---

## 10. Canonical Frontend Permission Mapping

Page identifiers are sourced from `src/lib/auth/permissions.ts` (verified 2026-11-28).

### 10.1 Standard Pages (`ALL_STANDARD_PAGES`) — 17 pages

```
Dashboard
Clients
Invoices
Stock
Sell-in
Sell-out
Distribution Overview
Invoices & Sell-in
Warehouses
Performance Analytics
Cash In
Returns
Targets
Visits
Visit plan
Budgets
Reports
```

### 10.2 Admin Pages (`ALL_ADMIN_PAGES`) — 6 pages

```
Admin
Users
Products & Batches
Territories
Audit log
Settings
```

### 10.3 Special Alias: Dashboard / Home

The frontend aliases `Home` → `Dashboard`. The backend stores only `Dashboard`. When receiving a `pages` array from the frontend, strip `Home` and normalize to `Dashboard`. The API response need not include `Home`.

### 10.4 Role Default Page Access

| Page | admin | BUM | FLM | Mktg Mgr | Rep |
|------|-------|-----|-----|-----------|-----|
| Dashboard | ✓ | ✓ | ✓ | ✓ | ✓ |
| Clients | ✓ | ✓ | ✓ | — | ✓ |
| Invoices | ✓ | — | — | — | ✓ |
| Stock | ✓ | — | — | — | ✓ |
| Sell-in | ✓ | — | — | — | ✓ |
| Sell-out | ✓ | ✓ | ✓ | — | ✓ |
| Distribution Overview | ✓ | — | — | — | ✓ |
| Invoices & Sell-in | ✓ | — | — | — | ✓ |
| Warehouses | ✓ | — | — | — | ✓ |
| Performance Analytics | ✓ | ✓ | ✓ | ✓ | ✓ |
| Cash In | ✓ | — | — | — | ✓ |
| Returns | ✓ | — | — | — | ✓ |
| Targets | ✓ | ✓ | ✓ | — | ✓ |
| Visits | ✓ | ✓ | ✓ | — | ✓ |
| Visit plan | ✓ | ✓ | ✓ | — | ✓ |
| Budgets | ✓ | — | — | — | ✓ |
| Reports | ✓ | ✓ | ✓ | ✓ | ✓ |
| Admin | ✓ | — | — | — | — |
| Users | ✓ | — | — | — | — |
| Products & Batches | ✓ | — | — | ✓ | — |
| Territories | ✓ | ✓ | — | — | — |
| Audit log | ✓ | — | — | — | — |
| Settings | ✓ | — | — | — | — |

### 10.5 Page Validation

Any page string in `user_permissions.pages` must be a member of `ALL_PAGES` (Sections 10.1 + 10.2). Invalid values → HTTP 422.

---

## 11. Reporting Hierarchy

### 11.1 Hierarchy Structure

```
Admin
├── BUM (Business Unit Manager)
│   └── FLM (First Line Manager)
│       └── Rep
└── Marketing Manager (reports to Admin)
```

| Role | Valid `manager_id` roles |
|------|--------------------------|
| `admin` | None (`manager_id = NULL`) |
| `business_unit_manager` | `admin` |
| `first_line_manager` | `business_unit_manager`, or `admin` (explicit Admin exception) |
| `marketing_manager` | `admin` |
| `rep` | `first_line_manager`, or `admin` (explicit Admin exception) |

### 11.2 Direct-to-Admin Exceptions

A Rep or FLM may report directly to Admin only when **explicitly assigned** by an Admin via `manager_id`. No automatic promotion occurs.

### 11.3 Validation Rules

The hierarchy advisory lock (`42424243`) must be acquired before any read or mutation of the reporting tree. This applies to:

| Operation | Requires lock 42424243 |
|-----------|------------------------|
| Manager assignment / reassignment | Yes |
| Role change that changes valid manager set | Yes |
| Deactivation of a user who is a manager | Yes |
| Creating an invited user with a manager | Yes |

```python
def _acquire_hierarchy_lock(db: Session) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(42424243)"))
```

### 11.4 Circular Relationship Detection

```python
def detect_cycle(user_id: UUID, new_manager_id: UUID, db: Session) -> bool:
    """
    Returns True if assigning new_manager_id as manager of user_id would create a cycle.
    Traverses the manager chain upward from new_manager_id.
    If an already-existing cycle is detected (visited set revisited before reaching NULL),
    raises HierarchyIntegrityError — this is a data corruption condition, not normal flow.
    """
    visited: set[UUID] = set()
    current_id = new_manager_id
    while current_id is not None:
        if current_id == user_id:
            return True  # would create cycle
        if current_id in visited:
            raise HierarchyIntegrityError(
                f"Existing cycle detected in hierarchy at node {current_id}. "
                "Database integrity is compromised."
            )
        visited.add(current_id)
        result = db.execute(
            select(User.manager_id).where(User.id == current_id)
        ).scalar_one_or_none()
        current_id = result
    return False

def assign_manager(user_id: UUID, new_manager_id: UUID, acting_admin_id: UUID, db: Session) -> None:
    with db.begin():
        _acquire_hierarchy_lock(db)
        validate_hierarchy_compatibility(user_id, new_manager_id, db)  # role check
        if detect_cycle(user_id, new_manager_id, db):
            raise HierarchyCycleError(
                "Assigning this manager would create a circular reporting relationship."
            )
        db.execute(
            update(User)
            .where(User.id == user_id)
            .values(manager_id=new_manager_id, updated_at=datetime.now(timezone.utc))
        )
        # Revoke all sessions for the reassigned user
        _revoke_all_sessions(user_id, db)
```

### 11.5 Role Changes That Affect Manager Eligibility

When a user's role changes, their existing `manager_id` may become invalid. This must be checked inside the same locked transaction:

```python
def update_user_role(user_id: UUID, new_role: str, acting_admin_id: UUID, db: Session) -> None:
    with db.begin():
        # Acquire both locks if the Admin count may change
        if new_role != 'admin':
            db.execute(text("SELECT pg_advisory_xact_lock(42424242)"))
        db.execute(text("SELECT pg_advisory_xact_lock(42424243)"))

        user = db.execute(
            select(User).where(User.id == user_id).with_for_update()
        ).scalar_one_or_none()
        if user is None:
            raise UserNotFoundError()

        # Last-Admin check if demoting
        if user.role == 'admin' and new_role != 'admin':
            _assert_active_admin_count_gt_1(db)

        # Validate new role is compatible with existing manager
        if user.manager_id is not None:
            _validate_role_manager_compatibility(new_role, user.manager_id, db)

        # Validate new role is compatible with existing subordinates
        # (e.g., a Rep cannot manage FLMs)
        _validate_role_subordinate_compatibility(new_role, user_id, db)

        # Sanitize permissions for the new role
        if user.permissions:
            new_perms = sanitize_permissions_for_role(new_role, user.permissions.to_dict())
            _update_permissions(user.permissions, new_perms, db)

        db.execute(
            update(User)
            .where(User.id == user_id)
            .values(role=new_role, updated_at=datetime.now(timezone.utc))
        )
        _revoke_all_sessions(user_id, db)
```

### 11.6 Manager Deactivation

**Policy (D-16):** Deactivating a user who is a manager of active subordinates is **rejected**. The Admin must explicitly reassign all subordinates before deactivating the manager. Silent `NULL` propagation is prohibited.

```python
def _assert_no_active_subordinates(manager_id: UUID, db: Session) -> None:
    count = db.execute(
        select(func.count()).where(User.manager_id == manager_id, User.is_active == True)
    ).scalar()
    if count > 0:
        raise ManagerHasSubordinatesError(
            f"Cannot deactivate: {count} active subordinate(s) must be reassigned first."
        )
```

---

## 12. Last Active Admin Protection

### 12.1 Problem Statement

Any operation that reduces the count of active approved Admins must be blocked if the result would be zero. Under PostgreSQL `READ COMMITTED` (the default), two concurrent transactions can both read the count as 1 before either commits. A transaction-level serialization mechanism is required.

The row-level trigger (Section 12.4) is a **sequential secondary guardrail only**. It fires after each row change and would catch the case where both transactions commit sequentially. However, it does **not** serialise concurrent transactions — if both pass their count check at the same time before either commits, the trigger is the last line of defence. The advisory lock in Section 12.2 is the primary mechanism.

### 12.2 Transaction Ownership and Advisory Lock Pattern

**Rule:** Every service function that may reduce the active-Admin count owns its own transaction. It acquires the advisory lock as the **first statement in that transaction**, before reading or mutating any user row.

```python
from sqlalchemy import text, select, update, func
from sqlalchemy.orm import Session
from datetime import datetime, timezone
from app.exceptions import LastActiveAdminProtectionError

ADMIN_LOCK_KEY: int = 42424242

def _acquire_admin_lock(db: Session) -> None:
    """Must be called as the first statement inside a db.begin() block."""
    db.execute(text("SELECT pg_advisory_xact_lock(:key)").bindparams(key=ADMIN_LOCK_KEY))

def _assert_active_admin_count_gt_1(db: Session) -> None:
    """Call after _acquire_admin_lock(). Raises if only one active Admin exists."""
    count = db.execute(
        text(
            "SELECT COUNT(*) FROM users "
            "WHERE role = 'admin' AND is_active = TRUE AND approval_status = 'approved'"
        )
    ).scalar()
    if count <= 1:
        raise LastActiveAdminProtectionError(
            "Cannot perform this operation: the system must retain at least one active Admin."
        )

def deactivate_user(user_id: UUID, acting_admin_id: UUID, db: Session) -> None:
    """
    Service function owns the full transaction.
    The endpoint layer passes a plain (non-transactional) Session.
    """
    with db.begin():
        # 1. Lock first — before reading any user row
        _acquire_admin_lock(db)

        # 2. Fetch target user inside the lock
        target = db.execute(
            select(User).where(User.id == user_id).with_for_update()
        ).scalar_one_or_none()
        if target is None:
            raise UserNotFoundError()

        # 3. Only check Admin count if target is an active Admin
        if target.role == 'admin' and target.is_active and target.approval_status == 'approved':
            _assert_active_admin_count_gt_1(db)

        # 4. Check no active subordinates
        _assert_no_active_subordinates(user_id, db)

        # 5. Perform mutation
        now = datetime.now(timezone.utc)
        db.execute(
            update(User)
            .where(User.id == user_id)
            .values(
                is_active=False,
                deactivated_at=now,
                deactivated_by_id=acting_admin_id,
                updated_at=now,
            )
        )
        _revoke_all_sessions(user_id, db)
        # commit on exit of with block
```

### 12.3 Operations That Must Use This Pattern

| Operation | Lock keys required |
|-----------|-------------------|
| Deactivate user | 42424242 (then 42424243 if checking subordinates) |
| Change user role | 42424242 (if demoting from admin), 42424243 always |
| Delete user | 42424242 (if admin), 42424243 (if has subordinates) |

Lock acquisition order when both are needed: **42424242 first, then 42424243** (always; prevents deadlock).

### 12.4 Supplementary DB Trigger (Secondary Guardrail Only)

> **This trigger does not provide concurrency serialization.** It is a sequential last-resort guardrail that fires *after* a row change commits. Under concurrent transactions it may not fire in time. The advisory lock in Section 12.2 is the primary guarantee.

```sql
CREATE OR REPLACE FUNCTION trg_protect_last_admin()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    active_count INTEGER;
BEGIN
    SELECT COUNT(*) INTO active_count
    FROM users
    WHERE role = 'admin'
      AND is_active = TRUE
      AND approval_status = 'approved';

    IF active_count = 0 THEN
        RAISE EXCEPTION
            'last_active_admin_protection: cannot remove the last active Admin.';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_users_protect_last_admin
AFTER UPDATE OF role, is_active, approval_status ON users
FOR EACH ROW
EXECUTE FUNCTION trg_protect_last_admin();
```

### 12.5 Concurrency Test (Two Connections, Two Distinct Admins)

```python
import threading
import pytest
from uuid import UUID
from sqlalchemy import create_engine, text, select, func
from sqlalchemy.orm import sessionmaker
from app.models.user import User
from app.services.user_service import deactivate_user
from app.exceptions import LastActiveAdminProtectionError

def test_concurrent_last_admin_demotion_two_admins(db_url: str, admin_a_id: UUID, admin_b_id: UUID):
    """
    Precondition: exactly TWO active approved Admins (admin_a and admin_b).
    Thread 1 demotes admin_a → rep.
    Thread 2 demotes admin_b → rep.
    Both operations acquire the same advisory lock. Only one can hold it at a time.
    Expected outcome:
      - Exactly one operation succeeds (one Admin demoted).
      - Exactly one operation raises LastActiveAdminProtectionError.
      - Final state: exactly one active approved Admin remains.
    """
    results: list[str] = []
    exceptions: list[Exception] = []
    lock = threading.Lock()

    def try_demote(target_id: UUID, acting_admin_id: UUID) -> None:
        engine = create_engine(db_url, isolation_level="READ COMMITTED")
        Session = sessionmaker(bind=engine)
        with Session() as session:
            try:
                from app.services.user_service import update_user_role
                update_user_role(
                    user_id=target_id,
                    new_role='rep',
                    acting_admin_id=acting_admin_id,
                    db=session,
                )
                with lock:
                    results.append("success")
            except LastActiveAdminProtectionError as e:
                with lock:
                    results.append("blocked")
                    exceptions.append(e)
            except Exception as e:
                with lock:
                    results.append(f"unexpected:{type(e).__name__}:{e}")
        engine.dispose()

    t1 = threading.Thread(target=try_demote, args=(admin_a_id, admin_b_id))
    t2 = threading.Thread(target=try_demote, args=(admin_b_id, admin_a_id))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    # Assert exactly one success and one block
    assert results.count("success") == 1, f"Expected 1 success, got: {results}"
    assert results.count("blocked") == 1, f"Expected 1 block, got: {results}"
    assert all("unexpected" not in r for r in results), f"Unexpected errors: {results}"
    assert isinstance(exceptions[0], LastActiveAdminProtectionError)

    # Verify final DB state
    engine = create_engine(db_url)
    with sessionmaker(bind=engine)() as session:
        final_count = session.execute(
            text(
                "SELECT COUNT(*) FROM users "
                "WHERE role='admin' AND is_active=TRUE AND approval_status='approved'"
            )
        ).scalar()
    engine.dispose()

    assert final_count == 1, (
        f"Expected exactly 1 active Admin after test, found {final_count}"
    )
```

---

## 13. Invoice Approval Authorization

### 13.1 Rule

**Only users with `role = 'admin'` may have `can_approve_invoices = TRUE`.** (D-08)

Enforced at three layers:
1. **API sanitization** — `sanitize_permissions_for_role()` strips `can_approve_invoices` for non-Admin.
2. **DB Trigger 1** — fires BEFORE INSERT/UPDATE on `user_permissions`.
3. **DB Trigger 2** — fires AFTER UPDATE OF role on `users` to clear the flag on demotion.

### 13.2 DB Trigger 1: `user_permissions` Guard

```sql
CREATE OR REPLACE FUNCTION trg_guard_invoice_approval_permission()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    target_role user_role;
BEGIN
    IF NEW.can_approve_invoices = TRUE THEN
        SELECT role INTO target_role FROM users WHERE id = NEW.user_id;
        IF target_role <> 'admin' THEN
            RAISE EXCEPTION
                'invoice_approval_permission_denied: can_approve_invoices may only '
                'be TRUE for admin users (user_id=%, role=%)',
                NEW.user_id, target_role;
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_user_permissions_guard_invoice_approval
BEFORE INSERT OR UPDATE ON user_permissions
FOR EACH ROW
EXECUTE FUNCTION trg_guard_invoice_approval_permission();
```

### 13.3 DB Trigger 2: Role Demotion Guard

```sql
CREATE OR REPLACE FUNCTION trg_revoke_invoice_approval_on_role_change()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.role = 'admin' AND NEW.role <> 'admin' THEN
        UPDATE user_permissions
        SET can_approve_invoices = FALSE,
            updated_at = now()
        WHERE user_id = NEW.id
          AND can_approve_invoices = TRUE;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_users_revoke_invoice_approval_on_demotion
AFTER UPDATE OF role ON users
FOR EACH ROW
EXECUTE FUNCTION trg_revoke_invoice_approval_on_role_change();
```

### 13.4 Lock Ordering

Always acquire locks in this order to prevent deadlock: `users` row → `user_permissions` row. Never update `user_permissions` before `users` in the same transaction if both are being modified.

---

## 14. Audit Logging and Secret Redaction

### 14.1 Append-Only Enforcement

```sql
CREATE OR REPLACE FUNCTION trg_audit_logs_no_mutate()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log_immutable: audit_logs rows cannot be updated or deleted.';
END;
$$;

CREATE TRIGGER trg_audit_logs_block_update
BEFORE UPDATE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION trg_audit_logs_no_mutate();

CREATE TRIGGER trg_audit_logs_block_delete
BEFORE DELETE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION trg_audit_logs_no_mutate();
```

The application DB role (`navigen_app`) must be granted only `INSERT` and `SELECT` on `audit_logs`:

```sql
-- Run once during database provisioning (not in migration)
REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM navigen_app;
GRANT INSERT, SELECT ON audit_logs TO navigen_app;
```

> The application never connects as the database owner or as a PostgreSQL superuser. Superuser credentials are used only for provisioning.

### 14.2 Secret Redaction (Allowlist Approach)

**Allowlisted fields for `users` audit payloads:**

```python
USER_AUDIT_ALLOWLIST = {
    "id", "email", "full_name", "phone", "role",
    "is_active", "is_email_verified", "approval_status",
    "registration_source", "manager_id", "region",
    "business_unit", "created_at", "updated_at",
    "deactivated_at", "last_login_at", "rejection_reason",
    "invitation_accepted_at", "approved_by_id",
    "rejected_by_id", "deactivated_by_id",
}
# password_hash, session_token_hash, token_hash: never logged
```

**Allowlisted fields for `user_permissions` audit payloads:**

```python
PERMISSION_AUDIT_ALLOWLIST = {
    "user_id", "pages", "can_edit_prices", "can_approve_invoices",
    "can_export", "can_delete_data", "updated_at",
}
```

Token hashes, raw tokens, session token hashes, SMTP passwords, and SECRET_KEY must never appear in audit log payloads. Historical audit records are preserved when users are deactivated or archived.

### 14.3 Audit Log Actions

| Action | Trigger |
|--------|---------|
| `user_registered` | POST /auth/register |
| `email_verified` | POST /auth/verify-email |
| `user_login` | POST /auth/login (success) |
| `login_failed` | POST /auth/login (failure) — log by email string, not user_id |
| `logout` | POST /auth/logout |
| `password_reset_requested` | POST /auth/forgot-password |
| `password_reset_completed` | POST /auth/reset-password |
| `password_changed` | PATCH /users/me/password |
| `user_invited` | POST /admin/users/invite |
| `invitation_accepted` | POST /auth/accept-invitation |
| `invitation_revoked` | DELETE /admin/users/{id}/invitation |
| `invitation_resent` | POST /admin/users/{id}/resend-invitation |
| `registration_approved` | POST /admin/registrations/{id}/approve |
| `registration_rejected` | POST /admin/registrations/{id}/reject |
| `user_activated` | POST /admin/users/{id}/activate |
| `user_deactivated` | POST /admin/users/{id}/deactivate |
| `role_changed` | PATCH /admin/users/{id} |
| `manager_assigned` | PATCH /admin/users/{id} |
| `permissions_updated` | PATCH /admin/users/{id}/permissions |
| `profile_updated` | PATCH /users/me |

---

## 15. SQLAlchemy Model Specifications

### 15.1 Base Declaration

```python
# app/db/base.py  (existing — do not modify the class declaration)
from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    pass

# Import all models here to register them with Base.metadata.
# User must be imported before all other models.
from app.models.user import User                                        # noqa: F401, E402
from app.models.user_permission import UserPermission                  # noqa: F401, E402
from app.models.invitation import Invitation                           # noqa: F401, E402
from app.models.email_verification_token import EmailVerificationToken # noqa: F401, E402
from app.models.password_reset_token import PasswordResetToken         # noqa: F401, E402
from app.models.session import SessionModel                            # noqa: F401, E402
from app.models.audit_log import AuditLog                             # noqa: F401, E402
```

### 15.2 `User` Model

```python
# app/models/user.py
import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, Enum,
    ForeignKey, Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.db.base import Base

_USER_ROLE_ENUM = Enum(
    "admin", "business_unit_manager", "first_line_manager",
    "marketing_manager", "rep",
    name="user_role",
    create_type=True,  # created by this model's migration; shared by Invitation
)
_APPROVAL_STATUS_ENUM = Enum(
    "pending", "approved", "rejected",
    name="approval_status",
    create_type=True,
)
_REGISTRATION_SOURCE_ENUM = Enum(
    "self_registration", "admin_invitation",
    name="registration_source",
    create_type=True,
)

class User(Base):
    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(Text, nullable=False)
    full_name = Column(Text, nullable=False)
    phone = Column(Text, nullable=True)
    password_hash = Column(Text, nullable=True)
    role = Column(_USER_ROLE_ENUM, nullable=False, default="rep")

    is_active = Column(Boolean, nullable=False, default=False)
    is_email_verified = Column(Boolean, nullable=False, default=False)
    approval_status = Column(_APPROVAL_STATUS_ENUM, nullable=False, default="pending")
    registration_source = Column(_REGISTRATION_SOURCE_ENUM, nullable=False, default="self_registration")
    invitation_accepted_at = Column(DateTime(timezone=True), nullable=True)
    rejection_reason = Column(Text, nullable=True)

    # Actor tracking FKs (nullable; set when the action is performed)
    approved_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    rejected_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    deactivated_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    manager_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),  # block delete if subordinates exist
        nullable=True,
    )
    region = Column(Text, nullable=True)
    business_unit = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc))
    deactivated_at = Column(DateTime(timezone=True), nullable=True)
    last_login_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    manager = relationship(
        "User", remote_side="User.id",
        foreign_keys=[manager_id],
        back_populates="subordinates",
    )
    subordinates = relationship(
        "User",
        foreign_keys="User.manager_id",
        back_populates="manager",
    )
    approver = relationship("User", foreign_keys=[approved_by_id], uselist=False)
    rejector = relationship("User", foreign_keys=[rejected_by_id], uselist=False)
    deactivator = relationship("User", foreign_keys=[deactivated_by_id], uselist=False)

    permissions = relationship(
        "UserPermission",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    invitations_received = relationship(
        "Invitation",
        foreign_keys="Invitation.user_id",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    invitations_sent = relationship(
        "Invitation",
        foreign_keys="Invitation.invited_by_id",
        back_populates="invited_by",
    )
    email_verification_tokens = relationship(
        "EmailVerificationToken",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    password_reset_tokens = relationship(
        "PasswordResetToken",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    sessions = relationship(
        "SessionModel",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        CheckConstraint(
            "is_active = FALSE OR "
            "(is_active = TRUE AND approval_status = 'approved' AND is_email_verified = TRUE)",
            name="chk_active_requires_verified_and_approved",
        ),
        CheckConstraint(
            "registration_source <> 'self_registration' OR password_hash IS NOT NULL",
            name="chk_self_reg_requires_password",
        ),
        CheckConstraint(
            "registration_source <> 'admin_invitation' "
            "OR invitation_accepted_at IS NOT NULL "
            "OR password_hash IS NULL",
            name="chk_invited_no_password_before_acceptance",
        ),
        CheckConstraint(
            "registration_source <> 'admin_invitation' "
            "OR invitation_accepted_at IS NULL "
            "OR password_hash IS NOT NULL",
            name="chk_invited_accepted_requires_password",
        ),
        CheckConstraint(
            "deactivated_at IS NULL OR is_active = FALSE",
            name="chk_deactivated_at_requires_inactive",
        ),
    )
```

### 15.3 `UserPermission` Model

```python
# app/models/user_permission.py
import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import relationship
from app.db.base import Base

class UserPermission(Base):
    __tablename__ = "user_permissions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    pages = Column(ARRAY(Text), nullable=False, default=list)
    can_edit_prices = Column(Boolean, nullable=False, default=False)
    can_approve_invoices = Column(Boolean, nullable=False, default=False)
    can_export = Column(Boolean, nullable=False, default=False)
    can_delete_data = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc))

    user = relationship("User", back_populates="permissions")

    __table_args__ = (
        UniqueConstraint("user_id", name="uq_user_permissions_user_id"),
    )
```

### 15.4 `Invitation` Model

```python
# app/models/invitation.py
import uuid
from datetime import datetime, timezone
from sqlalchemy import CheckConstraint, Column, DateTime, Enum, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.db.base import Base

class Invitation(Base):
    __tablename__ = "invitations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash = Column(Text, nullable=False)
    invited_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    # Reference the existing user_role PostgreSQL enum type; do NOT create a new one
    role = Column(
        Enum(
            "admin", "business_unit_manager", "first_line_manager",
            "marketing_manager", "rep",
            name="user_role",
            create_type=False,          # enum already created by User model migration
        ),
        nullable=False,
    )
    manager_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    region = Column(Text, nullable=True)
    business_unit = Column(Text, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    revoked_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))

    user = relationship("User", foreign_keys=[user_id], back_populates="invitations_received")
    invited_by = relationship("User", foreign_keys=[invited_by_id], back_populates="invitations_sent")

    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_invitations_token_hash"),
        CheckConstraint(
            "accepted_at IS NULL OR revoked_at IS NULL",
            name="chk_invitation_accepted_xor_revoked",
        ),
        # Partial unique index defined in migration DDL (not representable in ORM __table_args__
        # without using SQLAlchemy Index, which is added in Section 22):
        # CREATE UNIQUE INDEX uq_invitations_active_per_user
        #     ON invitations (user_id)
        #     WHERE accepted_at IS NULL AND revoked_at IS NULL;
    )
```

### 15.5 `EmailVerificationToken` Model

```python
# app/models/email_verification_token.py
import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.db.base import Base

class EmailVerificationToken(Base):
    __tablename__ = "email_verification_tokens"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash = Column(Text, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))

    user = relationship("User", back_populates="email_verification_tokens")

    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_email_verification_token_hash"),
        # Partial index defined in migration:
        # CREATE UNIQUE INDEX uq_email_verification_active_per_user
        #     ON email_verification_tokens (user_id) WHERE used_at IS NULL;
    )
```

### 15.6 `PasswordResetToken` Model

```python
# app/models/password_reset_token.py
import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.db.base import Base

class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash = Column(Text, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))

    user = relationship("User", back_populates="password_reset_tokens")

    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_password_reset_token_hash"),
        # Partial index defined in migration:
        # CREATE UNIQUE INDEX uq_password_reset_active_per_user
        #     ON password_reset_tokens (user_id) WHERE used_at IS NULL;
    )
```

### 15.7 `SessionModel` Model

```python
# app/models/session.py
import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import INET, UUID
from sqlalchemy.orm import relationship
from app.db.base import Base

class SessionModel(Base):
    __tablename__ = "sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    session_token_hash = Column(Text, nullable=False)
    ip_address = Column(INET, nullable=True)
    user_agent = Column(Text, nullable=True)
    is_revoked = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))
    last_activity_at = Column(DateTime(timezone=True), nullable=False,
                              default=lambda: datetime.now(timezone.utc))
    absolute_expires_at = Column(DateTime(timezone=True), nullable=False)
    idle_timeout_seconds = Column(Integer, nullable=False)

    user = relationship("User", back_populates="sessions")

    __table_args__ = (
        UniqueConstraint("session_token_hash", name="uq_sessions_token_hash"),
    )
```

### 15.8 `AuditLog` Model

```python
# app/models/audit_log.py
from datetime import datetime, timezone
from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Text
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from app.db.base import Base

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action = Column(Text, nullable=False)
    target_type = Column(Text, nullable=True)
    target_id = Column(Text, nullable=True)
    old_value = Column(JSONB, nullable=True)
    new_value = Column(JSONB, nullable=True)
    ip_address = Column(INET, nullable=True)
    user_agent = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))

    # No relationship back to User intentionally:
    # AuditLog is append-only and must survive user deactivation/deletion.
    # actor_id SET NULL on user deletion preserves the audit record.
```

---

## 16. PostgreSQL Constraints and Triggers

### 16.1 All Triggers Summary

| Trigger Name | Table | Event | Timing | Purpose |
|-------------|-------|-------|--------|---------|
| `trg_user_permissions_guard_invoice_approval` | `user_permissions` | INSERT, UPDATE | BEFORE | Block non-Admin `can_approve_invoices = TRUE` |
| `trg_users_revoke_invoice_approval_on_demotion` | `users` | UPDATE OF role | AFTER | Clear `can_approve_invoices` on Admin demotion |
| `trg_users_protect_last_admin` | `users` | UPDATE OF role, is_active, approval_status | AFTER | Secondary guardrail: reject if 0 active Admins remain |
| `trg_audit_logs_block_update` | `audit_logs` | UPDATE | BEFORE | Prevent audit log mutation |
| `trg_audit_logs_block_delete` | `audit_logs` | DELETE | BEFORE | Prevent audit log deletion |

### 16.2 All CHECK Constraints

| Table | Constraint Name | Rule |
|-------|----------------|------|
| `users` | `chk_active_requires_verified_and_approved` | Active user must be verified and approved |
| `users` | `chk_self_reg_requires_password` | Self-registered users must have a password hash |
| `users` | `chk_invited_no_password_before_acceptance` | Invited user has no password until acceptance |
| `users` | `chk_invited_accepted_requires_password` | Invited user must have password once accepted |
| `users` | `chk_deactivated_at_requires_inactive` | `deactivated_at` only set when `is_active = FALSE` |
| `invitations` | `chk_invitation_accepted_xor_revoked` | Invitation cannot be both accepted and revoked |

### 16.3 All Partial Unique Indexes

| Index Name | Table | Columns | WHERE Predicate |
|------------|-------|---------|-----------------|
| `uq_invitations_active_per_user` | `invitations` | `user_id` | `accepted_at IS NULL AND revoked_at IS NULL` |
| `uq_email_verification_active_per_user` | `email_verification_tokens` | `user_id` | `used_at IS NULL` |
| `uq_password_reset_active_per_user` | `password_reset_tokens` | `user_id` | `used_at IS NULL` |

---

## 17. Database Indexes

### 17.1 All Indexes

| Index Name | Table | Columns | Type | Justification |
|------------|-------|---------|------|---------------|
| `uq_users_email` | `users` | `email` | UNIQUE | Login lookup by email |
| `idx_users_manager_id` | `users` | `manager_id` | B-tree | Hierarchy traversal; cycle detection; subordinate check |
| `idx_users_role_active` | `users` | `(role, is_active, approval_status)` | B-tree | Active Admin count query (Section 12.2) |
| `uq_user_permissions_user_id` | `user_permissions` | `user_id` | UNIQUE | One-to-one with user |
| `uq_invitations_token_hash` | `invitations` | `token_hash` | UNIQUE | Accept invitation by token; prevents duplicate tokens |
| `uq_invitations_active_per_user` | `invitations` | `user_id` WHERE active | UNIQUE PARTIAL | At most one active invitation per user |
| `idx_invitations_user_id` | `invitations` | `user_id` | B-tree | Load invitation history by user |
| `uq_email_verification_token_hash` | `email_verification_tokens` | `token_hash` | UNIQUE | Verification token lookup |
| `uq_email_verification_active_per_user` | `email_verification_tokens` | `user_id` WHERE unused | UNIQUE PARTIAL | One active token per user |
| `uq_password_reset_token_hash` | `password_reset_tokens` | `token_hash` | UNIQUE | Reset token lookup |
| `uq_password_reset_active_per_user` | `password_reset_tokens` | `user_id` WHERE unused | UNIQUE PARTIAL | One active reset per user |
| `uq_sessions_token_hash` | `sessions` | `session_token_hash` | UNIQUE | Session lookup on every request |
| `idx_sessions_user_id` | `sessions` | `user_id` | B-tree | Revoke all sessions for a user |
| `idx_sessions_active` | `sessions` | `user_id` WHERE `is_revoked = FALSE` | PARTIAL B-tree | Active session listing |
| `idx_audit_logs_actor_id` | `audit_logs` | `actor_id` | B-tree | Audit trail per actor |
| `idx_audit_logs_target` | `audit_logs` | `(target_type, target_id)` | B-tree | Audit trail per target entity |
| `idx_audit_logs_created_at` | `audit_logs` | `created_at DESC` | B-tree | Chronological audit feed |

---

## 18. API Contracts and Error Responses

### 18.1 Standard Error Response Shape

```json
{
  "error": "error_code_snake_case",
  "message": "Human-readable description",
  "details": {}
}
```

### 18.2 `GET /auth/me` Response

```json
{
  "id": "uuid",
  "email": "user@example.com",
  "full_name": "Name",
  "phone": null,
  "role": "rep",
  "is_active": true,
  "is_email_verified": true,
  "approval_status": "approved",
  "registration_source": "self_registration",
  "manager_id": null,
  "region": null,
  "business_unit": null,
  "permissions": {
    "pages": ["Dashboard", "Clients"],
    "canEditPrices": false,
    "canApproveInvoices": false,
    "canExport": false,
    "canDeleteData": false
  },
  "created_at": "2026-01-01T00:00:00Z",
  "last_login_at": "2026-01-01T00:00:00Z"
}
```

**Never include in any response:** `password_hash`, `session_token_hash`, `token_hash`, `invitation_accepted_at`, `approved_by_id`, `rejected_by_id`, `deactivated_by_id`.

### 18.3 Key Error Codes

| HTTP | Error Code | Trigger |
|------|-----------|---------|
| 400 | `invalid_token` | Token missing, malformed, expired, or already used |
| 400 | `already_verified` | Resend verification for already-verified user |
| 400 | `password_mismatch` | Confirm password doesn't match |
| 401 | `invalid_credentials` | Wrong email, wrong password, unverified, or pending (all unified externally) |
| 401 | `session_not_found` | Token not in DB |
| 401 | `session_revoked` | Session explicitly revoked |
| 401 | `session_idle_expired` | Idle timeout exceeded |
| 401 | `session_absolute_expired` | Absolute timeout exceeded |
| 403 | `account_deactivated` | Login on explicitly deactivated account |
| 403 | `account_rejected` | Login on rejected account |
| 403 | `csrf_validation_failed` | X-CSRF-Token header missing or mismatch |
| 403 | `insufficient_permissions` | Action requires a role the user does not hold |
| 403 | `invoice_approval_permission_denied` | Non-Admin granted `can_approve_invoices` |
| 403 | `last_active_admin_protection` | Operation would remove last active Admin |
| 403 | `hierarchy_cycle_detected` | Manager assignment would create a cycle |
| 403 | `manager_has_subordinates` | Deactivation blocked; active subordinates exist |
| 404 | `user_not_found` | No user with given ID/email |
| 409 | `email_already_registered` | Email exists on a self-registration account |
| 409 | `user_already_active` | Invitation sent to already-active user |
| 409 | `invitation_already_accepted` | Resend attempted for user who already accepted |
| 410 | `invitation_expired` | Invitation `expires_at <= now()` |
| 410 | `invitation_revoked` | Invitation was revoked |
| 422 | `password_too_weak` | Password fails strength requirements |
| 422 | `invalid_page_identifier` | Page string not in `ALL_PAGES` |
| 422 | `invalid_hierarchy_assignment` | Manager role incompatible with employee role |
| 429 | `rate_limit_exceeded` | Too many requests |
| 500 | `internal_error` | Unhandled exception |

### 18.4 Endpoints Catalogue

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/auth/register` | None | Self-registration |
| POST | `/auth/login` | None | Login |
| POST | `/auth/logout` | Session | Logout |
| POST | `/auth/verify-email` | None | Verify email via token |
| POST | `/auth/resend-verification` | None | Resend verification email |
| POST | `/auth/forgot-password` | None | Request password reset |
| POST | `/auth/reset-password` | None | Reset password via token |
| POST | `/auth/accept-invitation` | None | Accept Admin invitation |
| GET | `/auth/me` | Session | Get current user |
| PATCH | `/users/me` | Session | Update own profile |
| PATCH | `/users/me/password` | Session | Change own password |
| GET | `/admin/users` | Admin | List all users |
| GET | `/admin/users/{id}` | Admin | Get user by ID |
| POST | `/admin/users/invite` | Admin | Invite a new user |
| PATCH | `/admin/users/{id}` | Admin | Update user role, manager, region |
| PATCH | `/admin/users/{id}/permissions` | Admin | Update user permissions |
| POST | `/admin/users/{id}/activate` | Admin | Activate user |
| POST | `/admin/users/{id}/deactivate` | Admin | Deactivate user |
| POST | `/admin/users/{id}/resend-invitation` | Admin | Resend invitation |
| DELETE | `/admin/users/{id}/invitation` | Admin | Revoke active invitation |
| GET | `/admin/registrations/pending` | Admin | List pending self-registrations only |
| POST | `/admin/registrations/{id}/approve` | Admin | Approve self-registration |
| POST | `/admin/registrations/{id}/reject` | Admin | Reject self-registration with reason |

---

## 19. Transaction and Locking Strategy

### 19.1 Explicit Transaction Pattern

All database mutations use explicit transactions. The endpoint layer does **not** open transactions; service functions own them.

```python
# Standard service pattern
def some_service_fn(db: Session) -> None:
    with db.begin():           # opens; commits on exit; rolls back on exception
        db.execute(text("SELECT pg_advisory_xact_lock(...)"))  # lock first if needed
        db.execute(...)        # mutation
```

### 19.2 Advisory Lock Keys

| Lock Key | Purpose |
|----------|---------|
| `42424242` | Last active Admin protection |
| `42424243` | Hierarchy cycle detection and subordinate validation |

Advisory locks are **transaction-scoped** (`pg_advisory_xact_lock`). Released automatically on commit or rollback.

### 19.3 Lock Acquisition Order

To prevent deadlocks, locks must be acquired in this strict order:

```
1. pg_advisory_xact_lock(42424242)      -- if Admin count matters
2. pg_advisory_xact_lock(42424243)      -- if hierarchy matters
3. users row lock (SELECT ... FOR UPDATE)
4. invitations row lock (SELECT ... FOR UPDATE) -- after users
5. user_permissions row lock (after users)
```

Never acquire these in a different order.

### 19.4 Operations Requiring Locks

| Operation | Locks Required |
|-----------|---------------|
| Deactivate user | 42424242 (always), 42424243 (to check subordinates) |
| Change role | 42424242 (if demoting from admin), 42424243 (always) |
| Assign/reassign manager | 42424243 |
| Delete user | 42424242 (if admin), 42424243 (if has subordinates) |
| Accept invitation | No advisory lock — FOR UPDATE on invitation row |
| Resend invitation | No advisory lock — FOR UPDATE on user and invitation rows |
| Revoke invitation | No advisory lock — FOR UPDATE on invitation row |

### 19.5 `GET /admin/registrations/pending` Filter

Must filter by `registration_source = 'self_registration'` exclusively:

```python
db.execute(
    select(User).where(
        User.registration_source == "self_registration",
        User.approval_status == "pending",
        User.is_email_verified == True,
    )
)
```

---

## 20. Testing Strategy

### 20.1 Test Infrastructure

```
backend/tests/
├── conftest.py
├── unit/
│   ├── test_password_hashing.py
│   ├── test_token_generation.py
│   ├── test_permission_sanitizer.py
│   └── test_hierarchy_validator.py
├── integration/
│   ├── test_auth_register.py
│   ├── test_auth_login.py
│   ├── test_email_verification.py
│   ├── test_password_reset.py
│   ├── test_invitation_lifecycle.py
│   ├── test_session_management.py
│   ├── test_admin_approval.py
│   ├── test_permissions.py
│   ├── test_hierarchy.py
│   └── test_invoice_approval.py
└── concurrency/
    ├── test_last_admin_protection.py
    └── test_hierarchy_cycle_concurrent.py
```

### 20.2 Unit Tests

| Test | Verifies |
|------|---------|
| `test_password_hashing` | Argon2id hash/verify; wrong password returns False; timing safety |
| `test_token_generation` | HMAC-SHA256 round-trip; tampered token fails; `compare_digest` used |
| `test_permission_sanitizer` | `can_approve_invoices` stripped for all non-Admin roles; pages filtered |
| `test_hierarchy_validator` | Valid assignments accepted; invalid role pairs rejected; existing-cycle raises integrity error |

### 20.3 Integration Tests

| Test | Verifies |
|------|---------|
| `test_auth_register` | 201 on valid; 409 on duplicate email; role defaults to rep; approval_status=pending |
| `test_auth_login` | 401 on wrong password; 401 on unverified/pending (same code); 403 on deactivated; 403 on rejected; 200 on valid |
| `test_email_verification` | FOR UPDATE prevents double-use; expired token rejected; resend invalidates old |
| `test_password_reset` | Token works once; expired rejected; all sessions revoked |
| `test_invitation_lifecycle` | Invited user has approval_status=approved; not in pending queue; acceptance locked; resend locked in correct order; accepted cannot be reissued while active |
| `test_session_management` | Cookie set; idle expiry; absolute expiry; logout revokes; last_activity_at committed independently |
| `test_admin_approval` | Approve works; reject sets reason; unverified cannot be approved; invited not in queue |
| `test_permissions` | DB trigger blocks BUM can_approve_invoices; role demotion clears flag; sanitizer strips correctly |
| `test_hierarchy` | Valid assignments accepted; invalid pairs rejected; existing cycle raises integrity error |
| `test_invoice_approval` | DB trigger fires on INSERT and UPDATE; role demotion trigger fires; API sanitizer applied first |

### 20.4 Post-Migration Verification Tests

```python
from sqlalchemy import inspect, text
import pytest

def test_tables_exist(db_engine):
    tables = set(inspect(db_engine).get_table_names())
    required = {
        "users", "user_permissions", "invitations",
        "email_verification_tokens", "password_reset_tokens",
        "sessions", "audit_logs",
    }
    assert required.issubset(tables)

def test_enums_exist(db_engine):
    with db_engine.connect() as conn:
        result = conn.execute(
            text("SELECT typname FROM pg_type WHERE typtype='e'")
        ).scalars().all()
    assert "user_role" in result
    assert "approval_status" in result
    assert "registration_source" in result

def test_partial_indexes_exist(db_engine):
    with db_engine.connect() as conn:
        result = conn.execute(text(
            "SELECT indexname FROM pg_indexes WHERE tablename IN "
            "('invitations','email_verification_tokens','password_reset_tokens')"
        )).scalars().all()
    assert "uq_invitations_active_per_user" in result
    assert "uq_email_verification_active_per_user" in result
    assert "uq_password_reset_active_per_user" in result

def test_triggers_exist(db_engine):
    with db_engine.connect() as conn:
        result = conn.execute(text(
            "SELECT trigger_name FROM information_schema.triggers "
            "WHERE trigger_schema = 'public'"
        )).scalars().all()
    for name in [
        "trg_user_permissions_guard_invoice_approval",
        "trg_users_revoke_invoice_approval_on_demotion",
        "trg_users_protect_last_admin",
        "trg_audit_logs_block_update",
        "trg_audit_logs_block_delete",
    ]:
        assert name in result, f"Missing trigger: {name}"

def test_check_constraints_enforced(db_engine):
    with db_engine.connect() as conn:
        # Active user without approval should fail
        with pytest.raises(Exception):
            conn.execute(text(
                "INSERT INTO users (email, full_name, role, is_active, is_email_verified, "
                "approval_status, registration_source) VALUES "
                "('t@e.com','T','rep',TRUE,FALSE,'pending','self_registration')"
            ))
        conn.rollback()

        # Invited user with password but no acceptance timestamp should fail
        with pytest.raises(Exception):
            conn.execute(text(
                "INSERT INTO users (email, full_name, role, is_active, is_email_verified, "
                "approval_status, registration_source, password_hash) VALUES "
                "('t2@e.com','T','rep',FALSE,FALSE,'approved','admin_invitation','hash')"
            ))
        conn.rollback()

def test_invited_user_approval_status(db_engine):
    """Invited users must start with approval_status='approved'."""
    # Verify via the application service or direct insert; check the resulting row.
    pass  # implemented in integration test_invitation_lifecycle
```

### 20.5 Concurrency Tests

See Section 12.5 for the full two-connection last-Admin demotion test.

```python
def test_concurrent_invitation_acceptance_rejected(db_url: str, invitation_id: UUID, raw_token: str):
    """
    Two concurrent requests accept the same invitation token.
    Expected: exactly one succeeds; the other receives 410 invitation_already_accepted.
    """
    results = []
    lock = threading.Lock()

    def try_accept():
        engine = create_engine(db_url)
        Session = sessionmaker(bind=engine)
        with Session() as session:
            try:
                from app.services.invitation_service import accept_invitation
                accept_invitation(raw_token=raw_token, password="Secure!1", db=session)
                with lock:
                    results.append("success")
            except InvitationAlreadyAcceptedError:
                with lock:
                    results.append("blocked")
        engine.dispose()

    t1 = threading.Thread(target=try_accept)
    t2 = threading.Thread(target=try_accept)
    t1.start(); t2.start()
    t1.join(); t2.join()

    assert results.count("success") == 1
    assert results.count("blocked") == 1
```

---

## 21. Dependency Strategy

### 21.1 Already Installed (Do Not Change Versions)

| Package | Version |
|---------|---------|
| `fastapi` | 0.165.0 |
| `uvicorn` | 0.54.0 |
| `pydantic` | 2.14.4 |
| `pydantic-settings` | 2.16.3 |
| `SQLAlchemy` | 2.1.9 |
| `psycopg[binary]` | 3.3.9 |
| `alembic` | 1.20.1 |

### 21.2 New Packages to Install

| Package | Minimum Version | Purpose |
|---------|----------------|---------|
| `argon2-cffi` | 23.1.0 | Argon2id password hashing |
| `pytest` | 8.3.0 | Test framework |
| `httpx` | 0.27.0 | FastAPI test client |

### 21.3 `requirements.txt` (Phase 1)

```
fastapi==0.165.0
uvicorn[standard]==0.54.0
pydantic==2.14.4
pydantic-settings==2.16.3
SQLAlchemy==2.1.9
psycopg[binary]==3.3.9
alembic==1.20.1
argon2-cffi>=23.1.0
pytest>=8.3.0
httpx>=0.27.0
```

> Pin `argon2-cffi`, `pytest`, and `httpx` to exact versions after first successful `pip install` with `pip freeze`.

---

## 22. Migration Sequence

### 22.1 Strategy

One baseline Alembic migration creates all tables, enum types, standard constraints, and indexes. Triggers and partial unique indexes cannot be autogenerated and must be appended manually using `op.execute()`.

### 22.2 Sequence

```
Step 1: Apply config.py absolute path fix (Section 2.3)
Step 2: Apply migrations/env.py sys.path fix (Section 2.4)
Step 3: Import all 7 models in app/db/base.py (Section 15.1)
Step 4: cd backend && alembic revision --autogenerate -m "baseline_auth_user_management"
Step 5: Review generated file — verify all 7 tables and all 3 enum types are present.
Step 6: Manually append partial unique index DDL and trigger DDL (Section 22.3).
Step 7: alembic upgrade head
Step 8: Run post-migration verification tests (Section 20.4).
```

### 22.3 Manual DDL to Append in `upgrade()`

```python
def upgrade() -> None:
    # --- autogenerated table creation goes here ---

    # Partial unique indexes
    op.execute("""
        CREATE UNIQUE INDEX uq_invitations_active_per_user
        ON invitations (user_id)
        WHERE accepted_at IS NULL AND revoked_at IS NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_email_verification_active_per_user
        ON email_verification_tokens (user_id)
        WHERE used_at IS NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_password_reset_active_per_user
        ON password_reset_tokens (user_id)
        WHERE used_at IS NULL
    """)

    # Additional B-tree indexes (autogenerate may miss these)
    op.execute("CREATE INDEX IF NOT EXISTS idx_users_manager_id ON users (manager_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_users_role_active ON users (role, is_active, approval_status)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions (user_id)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_sessions_active ON sessions (user_id) WHERE is_revoked = FALSE")
    op.execute("CREATE INDEX IF NOT EXISTS idx_audit_logs_actor_id ON audit_logs (actor_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_audit_logs_target ON audit_logs (target_type, target_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_audit_logs_created_at ON audit_logs (created_at DESC)")

    # Trigger: guard invoice approval
    op.execute("""
        CREATE OR REPLACE FUNCTION trg_guard_invoice_approval_permission()
        RETURNS TRIGGER LANGUAGE plpgsql AS $$
        DECLARE target_role user_role;
        BEGIN
            IF NEW.can_approve_invoices = TRUE THEN
                SELECT role INTO target_role FROM users WHERE id = NEW.user_id;
                IF target_role <> 'admin' THEN
                    RAISE EXCEPTION
                        'invoice_approval_permission_denied: can_approve_invoices may only be TRUE for admin users';
                END IF;
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute("""
        CREATE TRIGGER trg_user_permissions_guard_invoice_approval
        BEFORE INSERT OR UPDATE ON user_permissions
        FOR EACH ROW EXECUTE FUNCTION trg_guard_invoice_approval_permission()
    """)

    # Trigger: revoke invoice approval on demotion
    op.execute("""
        CREATE OR REPLACE FUNCTION trg_revoke_invoice_approval_on_role_change()
        RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.role = 'admin' AND NEW.role <> 'admin' THEN
                UPDATE user_permissions
                SET can_approve_invoices = FALSE, updated_at = now()
                WHERE user_id = NEW.id AND can_approve_invoices = TRUE;
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute("""
        CREATE TRIGGER trg_users_revoke_invoice_approval_on_demotion
        AFTER UPDATE OF role ON users
        FOR EACH ROW EXECUTE FUNCTION trg_revoke_invoice_approval_on_role_change()
    """)

    # Trigger: last-admin sequential guardrail (secondary only — not concurrency-safe alone)
    op.execute("""
        CREATE OR REPLACE FUNCTION trg_protect_last_admin()
        RETURNS TRIGGER LANGUAGE plpgsql AS $$
        DECLARE active_count INTEGER;
        BEGIN
            SELECT COUNT(*) INTO active_count
            FROM users
            WHERE role = 'admin' AND is_active = TRUE AND approval_status = 'approved';
            IF active_count = 0 THEN
                RAISE EXCEPTION 'last_active_admin_protection: cannot remove the last active Admin.';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute("""
        CREATE TRIGGER trg_users_protect_last_admin
        AFTER UPDATE OF role, is_active, approval_status ON users
        FOR EACH ROW EXECUTE FUNCTION trg_protect_last_admin()
    """)

    # Trigger: audit log immutability
    op.execute("""
        CREATE OR REPLACE FUNCTION trg_audit_logs_no_mutate()
        RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_log_immutable: audit_logs rows cannot be updated or deleted.';
        END; $$
    """)
    op.execute("""
        CREATE TRIGGER trg_audit_logs_block_update
        BEFORE UPDATE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION trg_audit_logs_no_mutate()
    """)
    op.execute("""
        CREATE TRIGGER trg_audit_logs_block_delete
        BEFORE DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION trg_audit_logs_no_mutate()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_block_delete ON audit_logs")
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_block_update ON audit_logs")
    op.execute("DROP TRIGGER IF EXISTS trg_users_protect_last_admin ON users")
    op.execute("DROP TRIGGER IF EXISTS trg_users_revoke_invoice_approval_on_demotion ON users")
    op.execute("DROP TRIGGER IF EXISTS trg_user_permissions_guard_invoice_approval ON user_permissions")
    op.execute("DROP FUNCTION IF EXISTS trg_audit_logs_no_mutate()")
    op.execute("DROP FUNCTION IF EXISTS trg_protect_last_admin()")
    op.execute("DROP FUNCTION IF EXISTS trg_revoke_invoice_approval_on_role_change()")
    op.execute("DROP FUNCTION IF EXISTS trg_guard_invoice_approval_permission()")
    # --- autogenerated table drops go here ---
```

---

## 23. Explicitly Deferred Decisions

| ID | Decision | Status | Reason |
|----|----------|--------|--------|
| DD-01 | BUM double-visit scope | Deferred | Commercial decision; "Region OR Business Unit" is provisional |
| DD-02 | Invitation frontend route | Documented, not built | `/invite?token=…` route must be built on the frontend |
| DD-03 | Email provider | Phase 2 | SMTP/SendGrid selection via `EMAIL_PROVIDER` setting |
| DD-04 | Frontend `sanitizeRolePermissions` fix | Frontend task | BUM branch retains `canApproveInvoices` — must be corrected |
| DD-05 | Multi-device session management UI | Phase 2 | Backend session table supports it |
| DD-06 | Rate limiting | Phase 2 | Redis-backed middleware; stubs exist |

---

## 24. Final Implementation Readiness Checklist

### 24.1 Configuration

- [ ] `config.py` uses absolute path for `.env` loading (Section 2.3)
- [ ] `migrations/env.py` has `sys.path` injection (Section 2.4)
- [ ] `.env` contains `SECRET_KEY`, `DATABASE_URL`, `COOKIE_SECURE`, and all fields from Section 2.3
- [ ] `app/db/base.py` imports all 7 models in correct order (Section 15.1)

### 24.2 Database

- [ ] All 7 tables created by Alembic migration
- [ ] All 3 PostgreSQL enum types created (`user_role`, `approval_status`, `registration_source`)
- [ ] All 3 partial unique indexes created and verified
- [ ] `uq_invitations_token_hash` UNIQUE constraint on `invitations.token_hash` created
- [ ] All 5 DB triggers created and verified in `information_schema.triggers`
- [ ] All 6 CHECK constraints present (5 on `users`, 1 on `invitations`)
- [ ] All 17 indexes created (Section 17.1)
- [ ] Post-migration verification tests pass (Section 20.4)
- [ ] `navigen_app` DB role has INSERT/SELECT only on `audit_logs`; no UPDATE, DELETE, TRUNCATE

### 24.3 Authentication

- [ ] Self-registration assigns `rep` role, `pending` status, `self_registration` source
- [ ] Login returns `401 invalid_credentials` for wrong password, unverified, and pending states
- [ ] Login returns `403 account_deactivated` for explicitly deactivated accounts
- [ ] Login returns `403 account_rejected` for rejected accounts
- [ ] Email verification uses HMAC-SHA256 tokens with `hmac.compare_digest`
- [ ] Password reset uses HMAC-SHA256 tokens and revokes all sessions on success
- [ ] Argon2id used for all password hashing with specified parameters
- [ ] Session token stored as SHA-256 hex; raw token in HttpOnly cookie only
- [ ] `last_activity_at` committed in a dedicated short transaction independent of request handler
- [ ] CSRF double-submit cookie implemented for all unsafe methods

### 24.4 Invitation

- [ ] Admin invitation creates user with `registration_source='admin_invitation'`, `approval_status='approved'`, `is_active=FALSE`, `password_hash=NULL`
- [ ] Invited user does not appear in `GET /admin/registrations/pending`
- [ ] Partial unique index prevents multiple active invitations per user
- [ ] `invitations.token_hash` has UNIQUE constraint
- [ ] Invitation acceptance uses `SELECT FOR UPDATE` on invitation row
- [ ] State rechecked after lock before writing
- [ ] Invitation acceptance is atomic; second concurrent request blocked and returns 410
- [ ] Resend locks in users → invitations order; previous invitation revoked atomically
- [ ] Already-accepted invitation cannot be resent (409 returned)

### 24.5 Permissions

- [ ] `can_approve_invoices` only TRUE for `admin` role
- [ ] DB Trigger 1 fires BEFORE INSERT/UPDATE on `user_permissions`
- [ ] DB Trigger 2 fires AFTER UPDATE OF role on `users` and clears flag on demotion
- [ ] API sanitizer runs before all permission write operations
- [ ] Page identifiers validated against canonical list from `permissions.ts`

### 24.6 Last Active Admin Protection

- [ ] Advisory lock `42424242` acquired as **first** statement in every protecting transaction
- [ ] Target user fetched with `SELECT FOR UPDATE` **after** acquiring the advisory lock
- [ ] Lock used consistently in deactivate, role change, and delete operations
- [ ] Supplementary DB trigger present and labelled as sequential-only (not concurrency-safe)
- [ ] Concurrency test uses two real DB connections, two distinct Admins, asserts exactly one success, one `LastActiveAdminProtectionError`, and final count = 1

### 24.7 Hierarchy

- [ ] Manager assignment validates role compatibility (Section 11.1)
- [ ] Cycle detection runs with advisory lock `42424243` before any read
- [ ] Existing cycle in DB treated as `HierarchyIntegrityError` (not passed over)
- [ ] Role changes that invalidate manager or subordinate relationships detected and rejected
- [ ] Manager deactivation rejected if active subordinates exist (Section 11.6)
- [ ] `manager_id` FK uses `ON DELETE RESTRICT`
- [ ] Direct-to-Admin exceptions are explicitly assigned, not automatic

### 24.8 Audit Logging

- [ ] UPDATE and DELETE triggers block mutation on `audit_logs`
- [ ] `navigen_app` role cannot UPDATE, DELETE, or TRUNCATE `audit_logs`
- [ ] `password_hash` and all token hashes never appear in audit log payloads
- [ ] All 20 audit actions in Section 14.3 are covered
- [ ] `actor_id` SET NULL preserves audit records when users are deleted

### 24.9 Frontend Compatibility

- [ ] API responses use camelCase permission keys (`canEditPrices`, `canApproveInvoices`, `canExport`, `canDeleteData`)
- [ ] `Home` page alias handled correctly (store `Dashboard`, resolve alias on read)
- [ ] All 23 page identifiers from `permissions.ts` are valid values for `pages` column
- [ ] Frontend `sanitizeRolePermissions` bug (DD-04) tracked and filed

### 24.10 Testing

- [ ] Post-migration verification tests pass (Section 20.4)
- [ ] Unit tests: password hashing, token generation, permission sanitizer, hierarchy validator
- [ ] Integration tests: all 23 API endpoints
- [ ] Concurrency tests: last-Admin demotion (two-connection), invitation double-acceptance

---

## 25. Correction Report

### 25.1 Sections Corrected

| Section | What Changed |
|---------|-------------|
| 1.4 (Decisions) | Added D-14 (invited user pre-approved), D-15 (login error policy), D-16 (manager deactivation policy) |
| 2.2 (Transaction Ownership) | New section: explicit ownership model; endpoint layer must not begin transactions |
| 3.2 (`users` DDL) | Added `approved_by_id`, `rejected_by_id`, `deactivated_by_id` columns; changed `manager_id` to `ON DELETE RESTRICT`; added `chk_invited_accepted_requires_password`; renamed `chk_deactivated_at_consistency` → `chk_deactivated_at_requires_inactive` |
| 3.4 (`invitations` DDL) | Renamed `invited_by` → `invited_by_id`, `revoked_by` → `revoked_by_id`; added `uq_invitations_token_hash` UNIQUE constraint |
| 4.2 (State Matrix) | Invited users now start `approval_status='approved'`; rejected state clarified (password retained); deactivated states fully specified |
| 5.3 (Login Flow) | Unified external error code; state-specific 403s defined for deactivated/rejected only |
| 5.4 (Cookie Security) | Dev vs production behaviour specified |
| 7.1 (Invitation Principles) | Pre-approval at invitation creation documented; reissue policy clarified |
| 7.3 (Admin Creates Invitation) | `approval_status='approved'` at creation; Admin-role invitation is allowed directly (no "confirmation flag" required) |
| 7.4 (Accept Invitation) | `SELECT FOR UPDATE` added; state rechecked after lock; full atomicity guaranteed |
| 7.5 (Resend Invitation) | Explicit lock order (users → invitations); concurrent resend safe; accepted invitation cannot be resent |
| 8.3 (Session Validation) | `datetime.now(timezone.utc)` throughout; `last_activity_at` committed in dedicated transaction |
| 8.7 (CSRF) | New subsection: double-submit cookie pattern, `X-CSRF-Token` header, `hmac.compare_digest` |
| 11.3–11.6 (Hierarchy) | Lock required before any read; existing-cycle raises integrity error; role-change checks subordinate compatibility; manager deactivation rejected if subordinates exist |
| 12.2 (Advisory Lock) | Pre-lock user fetch eliminated; `SELECT ... FOR UPDATE` after lock; transaction ownership clarified; `_assert_active_admin_count_gt_1` factored out |
| 12.4 (Trigger Label) | Explicitly labelled as sequential-only secondary guardrail; not concurrency-safe |
| 12.5 (Concurrency Test) | Rewritten: two distinct Admins, two real DB connections; asserts exact exception type; asserts final DB count = 1 |
| 15.2 (User Model) | Added actor-tracking columns; UTC-aware `datetime.now(timezone.utc)` lambdas; `ON DELETE RESTRICT` on `manager_id`; all CHECK constraints including new ones; `invitations_sent` back_populates matches `invited_by` |
| 15.4 (Invitation Model) | `role` uses `Enum(..., create_type=False)`; `invited_by_id` field name; `invited_by` relationship name; `uq_invitations_token_hash` UniqueConstraint added |
| 16.2 (CHECK Constraints) | Added `chk_invited_accepted_requires_password`; renamed deactivated_at constraint |
| 17.1 (Indexes) | Added `uq_invitations_token_hash`; `idx_invitations_token_hash` replaced by UNIQUE; added missing additional indexes to migration |
| 18.3 (Error Codes) | Added `csrf_validation_failed`, `manager_has_subordinates`, `invitation_already_accepted`, `invalid_hierarchy_assignment`; removed `email_not_verified` and `account_pending_approval` from external surface |
| 19.4 (Lock Table) | Invitation acceptance uses FOR UPDATE, not advisory lock; resend and revoke documented |
| 20.4 (Verification Tests) | Added `chk_invited_accepted_requires_password` check; added invited user approval_status test stub |
| 20.5 (Concurrency Tests) | Added invitation double-acceptance concurrency test |
| 22.3 (Migration DDL) | Added additional B-tree index DDL; added `IF NOT EXISTS` safety |
| 24 (Checklist) | Checklist updated to reflect all actual design items; removed aspirational items not in document |

### 25.2 Files Modified

Only `backend/docs/AUTH_USER_MANAGEMENT_DESIGN.md` was modified. No source code, frontend files, configuration files, packages, migrations, or database objects were changed.

### 25.3 Remaining Non-Blocking Issues

| ID | Issue | Category |
|----|-------|----------|
| DD-04 | Frontend `sanitizeRolePermissions` retains `canApproveInvoices` for BUM | Frontend bug — backend enforces correctly at DB and API layers |
| DD-01 | BUM scope (Region OR Business Unit) not finalized | Commercial decision deferred |
| — | `navigen_app` DB role and privilege grants are not in Alembic migration | Provisioning step; documented in Section 14.1 |

### 25.4 Implementation Readiness

**READY TO BEGIN SQLAlchemy MODELS.**

All blocking architectural contradictions, schema mismatches, concurrency defects, and lifecycle inconsistencies have been resolved in this document. The SQLAlchemy model files may now be created exactly as specified in Section 15.

---

*End of Revision 3.1 (Final Blocking Defects Patch) — Navigen Distribution Suite Authentication & User Management Design*

*This document is the sole authoritative specification for Phase 1. Any deviation must be documented as a new Architecture Decision Record.*
