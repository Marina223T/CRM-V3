"""
Phase 1D — Security, Sessions & Audit Logs Test Suite
Tests session lifecycle, CSRF/CORS, rate limiting, audit integrity, and configuration hardening.
"""
import sys
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.cli.bootstrap_admin import bootstrap_first_admin
from app.core.config import settings
from app.core.rate_limiter import InMemorySlidingWindowRateLimiter, limiter
from app.core.security import (
    generate_csrf_token,
    generate_session_token,
    hash_session_token,
    verify_csrf_token,
)
from app.db.base import Base
from app.db.session import SessionLocal
from app.main import app
from app.models.audit_log import AuditLog
from app.models.session import SessionModel
from app.models.user import User
from app.models.user_permission import UserPermission
from app.services.audit_service import log_action


# ─── Shared Fixtures ──────────────────────────────────────────────────────────

def _get_utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _make_active_user(db: Session, email: str, password_hash: str) -> User:
    """Create a fully active user suitable for session tests."""
    from app.core.security import hash_password
    user = User(
        email=email,
        full_name="Test User",
        password_hash=hash_password("TestPass123!"),
        role="rep",
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
        registration_source="self_registration",
    )
    db.add(user)
    db.flush()
    perms = UserPermission(user_id=user.id, **UserPermission.get_defaults_for_role("rep"))
    db.add(perms)
    db.flush()
    return user


def _create_session(
    db: Session,
    user: User,
    idle_timeout: int = 86400,
    absolute_expiry_offset: int = 604800,
    revoked: bool = False,
) -> tuple[str, SessionModel]:
    raw, token_hash = generate_session_token()
    now = _get_utc_now()
    session_obj = SessionModel(
        user_id=user.id,
        session_token_hash=token_hash,
        is_revoked=revoked,
        created_at=now,
        last_activity_at=now,
        absolute_expires_at=now + timedelta(seconds=absolute_expiry_offset),
        idle_timeout_seconds=idle_timeout,
    )
    db.add(session_obj)
    db.commit()
    return raw, session_obj


# ─────────────────────────────────────────────────────────────────────────────
# 1. Session Lifecycle Tests
# ─────────────────────────────────────────────────────────────────────────────
class TestSessionLifecycle(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
        Base.metadata.create_all(cls.engine)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        with cls.engine.begin() as conn:
            conn.execute(text(
                "TRUNCATE TABLE audit_logs, sessions, email_verification_tokens, "
                "password_reset_tokens, invitations, user_permissions, users CASCADE;"
            ))
        cls.engine.dispose()

    def setUp(self):
        self.db: Session = SessionLocal()
        with self.db.begin():
            self.db.execute(text(
                "TRUNCATE TABLE audit_logs, sessions, email_verification_tokens, "
                "password_reset_tokens, invitations, user_permissions, users CASCADE;"
            ))
        # Reset rate limiter between tests to avoid cross-contamination
        limiter.reset()

    def tearDown(self):
        self.db.close()

    def _login(self, email: str, password: str = "TestPass123!") -> TestClient:
        res = self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        self.assertEqual(res.status_code, 200)
        return res

    # ── 1A. Valid session resolves /auth/me ──────────────────────────────────
    def test_01_valid_session_allows_access(self):
        bootstrap_first_admin("sess_valid@navigen.com", "Sess Valid", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self._login("sess_valid@navigen.com", "Admin123!")
        res = self.client.get("/api/v1/auth/me")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["email"], "sess_valid@navigen.com")

    # ── 1B. Revoked session is rejected ─────────────────────────────────────
    def test_02_revoked_session_rejected(self):
        bootstrap_first_admin("sess_rev@navigen.com", "Sess Revoked", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        user = self.db.query(User).filter_by(email="sess_rev@navigen.com").one()
        raw_token, session_obj = _create_session(self.db, user, revoked=True)

        res = self.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {raw_token}"})
        self.assertEqual(res.status_code, 401)

    # ── 1C. Idle timeout expires session ─────────────────────────────────────
    def test_03_idle_timeout_expires_session(self):
        bootstrap_first_admin("sess_idle@navigen.com", "Sess Idle", "Admin123!", secret=settings.BOOTSTRAP_SECRET)

        # Login via endpoint → creates real session
        login_res = self.client.post(
            "/api/v1/auth/login",
            json={"email": "sess_idle@navigen.com", "password": "Admin123!"},
        )
        self.assertEqual(login_res.status_code, 200)
        raw_token = login_res.cookies.get(settings.COOKIE_NAME)
        self.assertIsNotNone(raw_token)

        # Find the session in DB and push last_activity_at into the past
        user = self.db.query(User).filter_by(email="sess_idle@navigen.com").one()
        session_obj = self.db.query(SessionModel).filter_by(user_id=user.id, is_revoked=False).first()
        self.assertIsNotNone(session_obj)
        session_obj.last_activity_at = _get_utc_now() - timedelta(seconds=86401)
        self.db.commit()

        # Access with Bearer token (bypasses cookie jar; confirms token-level validation)
        res = self.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {raw_token}"})
        self.assertEqual(res.status_code, 401)

        # Confirm session is now marked revoked in DB
        self.db.refresh(session_obj)
        self.assertTrue(session_obj.is_revoked)

    # ── 1D. Absolute timeout expires session ─────────────────────────────────
    def test_04_absolute_timeout_expires_session(self):
        bootstrap_first_admin("sess_abs@navigen.com", "Sess Abs", "Admin123!", secret=settings.BOOTSTRAP_SECRET)

        # Login via endpoint → creates real session
        login_res = self.client.post(
            "/api/v1/auth/login",
            json={"email": "sess_abs@navigen.com", "password": "Admin123!"},
        )
        self.assertEqual(login_res.status_code, 200)
        raw_token = login_res.cookies.get(settings.COOKIE_NAME)
        self.assertIsNotNone(raw_token)

        # Push absolute_expires_at into the past
        user = self.db.query(User).filter_by(email="sess_abs@navigen.com").one()
        session_obj = self.db.query(SessionModel).filter_by(user_id=user.id, is_revoked=False).first()
        self.assertIsNotNone(session_obj)
        session_obj.absolute_expires_at = _get_utc_now() - timedelta(seconds=1)
        self.db.commit()

        # Access → 401
        res = self.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {raw_token}"})
        self.assertEqual(res.status_code, 401)

        self.db.refresh(session_obj)
        self.assertTrue(session_obj.is_revoked)

    # ── 1E. Multiple sessions (multi-device) ──────────────────────────────────
    def test_05_multiple_sessions_per_user(self):
        bootstrap_first_admin("sess_multi@navigen.com", "Sess Multi", "Admin123!", secret=settings.BOOTSTRAP_SECRET)

        # Login from two separate "devices" using two independent TestClient instances
        client1 = TestClient(app)
        client2 = TestClient(app)

        login1 = client1.post(
            "/api/v1/auth/login",
            json={"email": "sess_multi@navigen.com", "password": "Admin123!"},
        )
        self.assertEqual(login1.status_code, 200)

        login2 = client2.post(
            "/api/v1/auth/login",
            json={"email": "sess_multi@navigen.com", "password": "Admin123!"},
        )
        self.assertEqual(login2.status_code, 200)

        # Both sessions independently valid
        res1 = client1.get("/api/v1/auth/me")
        res2 = client2.get("/api/v1/auth/me")
        self.assertEqual(res1.status_code, 200)
        self.assertEqual(res2.status_code, 200)

        # Confirm two active sessions in DB
        user = self.db.query(User).filter_by(email="sess_multi@navigen.com").one()
        active_sessions = self.db.query(SessionModel).filter_by(user_id=user.id, is_revoked=False).count()
        self.assertEqual(active_sessions, 2)

    # ── 1F. Logout revokes only current session, not others ──────────────────
    def test_06_logout_does_not_revoke_other_sessions(self):
        bootstrap_first_admin("sess_logout@navigen.com", "Sess Logout", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        user = self.db.query(User).filter_by(email="sess_logout@navigen.com").one()

        # Login from two separate clients
        client1 = TestClient(app)
        client2 = TestClient(app)

        client1.post("/api/v1/auth/login", json={"email": "sess_logout@navigen.com", "password": "Admin123!"})
        client2.post("/api/v1/auth/login", json={"email": "sess_logout@navigen.com", "password": "Admin123!"})

        # Confirm two active sessions
        sessions = self.db.query(SessionModel).filter_by(user_id=user.id, is_revoked=False).all()
        self.assertEqual(len(sessions), 2)

        # Logout via client1
        logout_res = client1.post("/api/v1/auth/logout")
        self.assertEqual(logout_res.status_code, 200)

        # Refresh DB state
        self.db.expire_all()
        sessions_after = self.db.query(SessionModel).filter_by(user_id=user.id).all()
        revoked = [s for s in sessions_after if s.is_revoked]
        active = [s for s in sessions_after if not s.is_revoked]
        self.assertEqual(len(revoked), 1)   # Exactly one revoked
        self.assertEqual(len(active), 1)    # Exactly one still active

        # client2 session still works
        res2 = client2.get("/api/v1/auth/me")
        self.assertEqual(res2.status_code, 200)

    # ── 1G. Deactivated user session rejected ───────────────────────────────
    def test_07_deactivated_user_session_rejected(self):
        bootstrap_first_admin("admin_deact@navigen.com", "Admin Deact", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        from app.core.security import hash_password
        from datetime import datetime, timezone
        # Create a rep user
        rep = User(
            email="rep_deact@navigen.com",
            full_name="Rep Deact",
            password_hash=hash_password("RepPass123!"),
            role="rep",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
            registration_source="self_registration",
        )
        self.db.add(rep)
        self.db.flush()
        perms = UserPermission(user_id=rep.id, **UserPermission.get_defaults_for_role("rep"))
        self.db.add(perms)
        self.db.commit()

        raw_token, session_obj = _create_session(self.db, rep)

        # Deactivate the rep
        rep = self.db.query(User).filter_by(email="rep_deact@navigen.com").one()
        rep.is_active = False
        rep.deactivated_at = _get_utc_now()
        self.db.commit()

        # Session should be rejected
        res = self.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {raw_token}"})
        self.assertEqual(res.status_code, 401)

    # ── 1H. Password reset revokes all sessions ──────────────────────────────
    def test_08_password_reset_revokes_all_sessions(self):
        from app.models.password_reset_token import PasswordResetToken
        from app.core.security import generate_secure_token

        bootstrap_first_admin("admin_pwreset@navigen.com", "Admin PW", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        from app.core.security import hash_password
        user = User(
            email="pw_reset_target@navigen.com",
            full_name="PW Reset Target",
            password_hash=hash_password("OldPass123!"),
            role="rep",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
            registration_source="self_registration",
        )
        self.db.add(user)
        self.db.flush()
        self.db.add(UserPermission(user_id=user.id, **UserPermission.get_defaults_for_role("rep")))
        self.db.flush()

        raw1, s1 = _create_session(self.db, user)
        raw2, s2 = _create_session(self.db, user)

        # Directly create a password reset token
        import hmac, hashlib
        raw_reset, _ = generate_secure_token()
        token_hash = hmac.new(
            settings.SECRET_KEY.encode(), raw_reset.encode(), hashlib.sha256
        ).hexdigest()
        reset_tok = PasswordResetToken(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=_get_utc_now() + timedelta(hours=1),
        )
        self.db.add(reset_tok)
        self.db.commit()

        res = self.client.post(
            "/api/v1/auth/reset-password",
            json={"token": raw_reset, "new_password": "NewPass456!"},
        )
        self.assertEqual(res.status_code, 200)

        self.db.refresh(s1)
        self.db.refresh(s2)
        self.assertTrue(s1.is_revoked)
        self.assertTrue(s2.is_revoked)


# ─────────────────────────────────────────────────────────────────────────────
# 2. Rate Limiting Tests
# ─────────────────────────────────────────────────────────────────────────────
class TestRateLimiting(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
        Base.metadata.create_all(cls.engine)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        with cls.engine.begin() as conn:
            conn.execute(text(
                "TRUNCATE TABLE audit_logs, sessions, email_verification_tokens, "
                "password_reset_tokens, invitations, user_permissions, users CASCADE;"
            ))
        cls.engine.dispose()

    def setUp(self):
        self.db: Session = SessionLocal()
        with self.db.begin():
            self.db.execute(text(
                "TRUNCATE TABLE audit_logs, sessions, email_verification_tokens, "
                "password_reset_tokens, invitations, user_permissions, users CASCADE;"
            ))
        limiter.reset()

    def tearDown(self):
        self.db.close()

    # ── 2A. Login rate limit ──────────────────────────────────────────────────
    def test_01_login_rate_limit_triggers(self):
        # Hit the login endpoint more times than the configured limit
        limit = settings.RATE_LIMIT_LOGIN_MAX
        for _ in range(limit):
            self.client.post("/api/v1/auth/login", json={"email": "x@x.com", "password": "bad"})

        res = self.client.post("/api/v1/auth/login", json={"email": "x@x.com", "password": "bad"})
        self.assertEqual(res.status_code, 429)
        self.assertIn("Retry-After", res.headers)

    # ── 2B. Rate limit recovered after reset ─────────────────────────────────
    def test_02_rate_limit_resets_after_window(self):
        """Verify that after limiter reset, requests succeed."""
        for _ in range(settings.RATE_LIMIT_LOGIN_MAX + 1):
            self.client.post("/api/v1/auth/login", json={"email": "y@y.com", "password": "bad"})

        # After limiter reset (simulates window expiry), should proceed
        limiter.reset()
        res = self.client.post("/api/v1/auth/login", json={"email": "y@y.com", "password": "bad"})
        # Should get 401 (wrong credentials), not 429 (rate limit)
        self.assertNotEqual(res.status_code, 429)

    # ── 2C. OTP verification rate limit ──────────────────────────────────────
    def test_03_otp_verification_rate_limit(self):
        limit = settings.RATE_LIMIT_OTP_MAX
        for _ in range(limit):
            self.client.post("/api/v1/auth/verify-email", json={"email": "otp@test.com", "code": "000000"})

        res = self.client.post("/api/v1/auth/verify-email", json={"email": "otp@test.com", "code": "000000"})
        self.assertEqual(res.status_code, 429)

    # ── 2D. Forgot password rate limit ───────────────────────────────────────
    def test_04_forgot_password_rate_limit(self):
        limit = settings.RATE_LIMIT_PW_RESET_MAX
        for _ in range(limit):
            self.client.post("/api/v1/auth/forgot-password", json={"email": "pw@test.com"})

        res = self.client.post("/api/v1/auth/forgot-password", json={"email": "pw@test.com"})
        self.assertEqual(res.status_code, 429)

    # ── 2E. Registration rate limit ───────────────────────────────────────────
    def test_05_registration_rate_limit(self):
        limit = settings.RATE_LIMIT_REGISTRATION_MAX
        for i in range(limit):
            self.client.post("/api/v1/auth/register", json={
                "email": f"reg{i}@test.com", "full_name": "Test", "password": "Pass123!"
            })

        res = self.client.post("/api/v1/auth/register", json={
            "email": "reg_over@test.com", "full_name": "Test", "password": "Pass123!"
        })
        self.assertEqual(res.status_code, 429)

    # ── 2F. InMemory sliding window unit tests ───────────────────────────────
    def test_06_sliding_window_rate_limiter_unit(self):
        rl = InMemorySlidingWindowRateLimiter()
        key = "unit_test_key"

        # Should allow up to limit=3 within window
        self.assertFalse(rl.is_rate_limited(key, limit=3, window_seconds=60)[0])
        self.assertFalse(rl.is_rate_limited(key, limit=3, window_seconds=60)[0])
        self.assertFalse(rl.is_rate_limited(key, limit=3, window_seconds=60)[0])
        is_limited, retry_after = rl.is_rate_limited(key, limit=3, window_seconds=60)
        self.assertTrue(is_limited)
        self.assertGreater(retry_after, 0)

        # After reset, should work again
        rl.reset(key)
        self.assertFalse(rl.is_rate_limited(key, limit=3, window_seconds=60)[0])

    # ── 2G. Thread-safety of rate limiter ────────────────────────────────────
    def test_07_rate_limiter_thread_safety(self):
        rl = InMemorySlidingWindowRateLimiter()
        key = "thread_test"
        results = []

        def worker():
            is_limited, _ = rl.is_rate_limited(key, limit=10, window_seconds=60)
            results.append(is_limited)

        threads = [threading.Thread(target=worker) for _ in range(15)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # Exactly 10 should be allowed (False), 5 should be blocked (True)
        self.assertEqual(results.count(False), 10)
        self.assertEqual(results.count(True), 5)


# ─────────────────────────────────────────────────────────────────────────────
# 3. CSRF Protection Tests
# ─────────────────────────────────────────────────────────────────────────────
class TestCSRFProtection(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
        Base.metadata.create_all(cls.engine)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        with cls.engine.begin() as conn:
            conn.execute(text(
                "TRUNCATE TABLE audit_logs, sessions, email_verification_tokens, "
                "password_reset_tokens, invitations, user_permissions, users CASCADE;"
            ))
        cls.engine.dispose()

    def setUp(self):
        self.db: Session = SessionLocal()
        with self.db.begin():
            self.db.execute(text(
                "TRUNCATE TABLE audit_logs, sessions, email_verification_tokens, "
                "password_reset_tokens, invitations, user_permissions, users CASCADE;"
            ))
        limiter.reset()

    def tearDown(self):
        self.db.close()

    # ── 3A. CSRF token generation and verification ───────────────────────────
    def test_01_csrf_token_verification(self):
        token = generate_csrf_token()
        self.assertTrue(verify_csrf_token(token, token))
        self.assertFalse(verify_csrf_token(token, "wrong_token"))
        self.assertFalse(verify_csrf_token(None, token))
        self.assertFalse(verify_csrf_token(token, None))
        self.assertFalse(verify_csrf_token(None, None))

    # ── 3B. Login sets both session and CSRF cookies ─────────────────────────
    def test_02_login_sets_csrf_cookie(self):
        bootstrap_first_admin("csrf_admin@navigen.com", "CSRF Admin", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        res = self.client.post(
            "/api/v1/auth/login",
            json={"email": "csrf_admin@navigen.com", "password": "Admin123!"},
        )
        self.assertEqual(res.status_code, 200)
        # Session cookie set (HttpOnly, not in response.cookies accessible to JS)
        self.assertIn(settings.COOKIE_NAME, res.cookies)
        # CSRF cookie also set (non-HttpOnly, readable by JS)
        self.assertIn(settings.CSRF_COOKIE_NAME, res.cookies)

    # ── 3C. Cross-origin request is rejected ────────────────────────────────
    def test_03_cross_origin_post_rejected(self):
        res = self.client.post(
            "/api/v1/auth/logout",
            headers={"Origin": "https://evil.example.com"},
        )
        self.assertEqual(res.status_code, 403)
        self.assertIn("Cross-origin request forbidden", res.json()["detail"])

    # ── 3D. Invalid CSRF token for cookie-authenticated request ─────────────
    def test_04_missing_csrf_token_rejected_for_cookie_auth(self):
        bootstrap_first_admin("csrf2_admin@navigen.com", "CSRF2", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        # Login to get session cookie
        login_res = self.client.post(
            "/api/v1/auth/login",
            json={"email": "csrf2_admin@navigen.com", "password": "Admin123!"},
        )
        self.assertEqual(login_res.status_code, 200)
        session_cookie = login_res.cookies.get(settings.COOKIE_NAME)
        self.assertIsNotNone(session_cookie)

        # Now try a state-changing request with the session cookie but NO CSRF token
        res = self.client.post(
            "/api/v1/auth/logout",
            cookies={settings.COOKIE_NAME: session_cookie},
            headers={"Origin": "http://localhost:3000"},
        )
        self.assertEqual(res.status_code, 403)
        self.assertIn("CSRF", res.json()["detail"])

    # ── 3E. Valid CSRF double-submit accepted ────────────────────────────────
    def test_05_valid_csrf_double_submit_accepted(self):
        bootstrap_first_admin("csrf3_admin@navigen.com", "CSRF3", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        login_res = self.client.post(
            "/api/v1/auth/login",
            json={"email": "csrf3_admin@navigen.com", "password": "Admin123!"},
        )
        session_cookie = login_res.cookies.get(settings.COOKIE_NAME)
        csrf_cookie = login_res.cookies.get(settings.CSRF_COOKIE_NAME)
        self.assertIsNotNone(csrf_cookie)

        # Logout with both cookies + CSRF header matching the cookie
        res = self.client.post(
            "/api/v1/auth/logout",
            cookies={
                settings.COOKIE_NAME: session_cookie,
                settings.CSRF_COOKIE_NAME: csrf_cookie,
            },
            headers={
                "Origin": "http://localhost:3000",
                "X-CSRF-Token": csrf_cookie,
            },
        )
        self.assertEqual(res.status_code, 200)

    # ── 3F. CSRF exempt paths work without token ─────────────────────────────
    def test_06_csrf_exempt_paths_work_without_token(self):
        # Login endpoint is CSRF-exempt (no session cookie yet)
        res = self.client.post(
            "/api/v1/auth/login",
            json={"email": "nonexistent@navigen.com", "password": "bad"},
            headers={"Origin": "http://localhost:3000"},
        )
        # Should get 401 (wrong credentials), not 403 (CSRF)
        self.assertNotEqual(res.status_code, 403)


# ─────────────────────────────────────────────────────────────────────────────
# 4. Audit Log Integrity Tests
# ─────────────────────────────────────────────────────────────────────────────
class TestAuditLogIntegrity(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
        Base.metadata.create_all(cls.engine)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        with cls.engine.begin() as conn:
            conn.execute(text(
                "TRUNCATE TABLE audit_logs, sessions, email_verification_tokens, "
                "password_reset_tokens, invitations, user_permissions, users CASCADE;"
            ))
        cls.engine.dispose()

    def setUp(self):
        self.db: Session = SessionLocal()
        with self.db.begin():
            self.db.execute(text(
                "TRUNCATE TABLE audit_logs, sessions, email_verification_tokens, "
                "password_reset_tokens, invitations, user_permissions, users CASCADE;"
            ))
        limiter.reset()

    def tearDown(self):
        self.db.close()

    # ── 4A. Audit records are created for security events ────────────────────
    def test_01_login_creates_audit_record(self):
        bootstrap_first_admin("audit_login@navigen.com", "Audit Login", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self.client.post("/api/v1/auth/login", json={"email": "audit_login@navigen.com", "password": "Admin123!"})
        entry = self.db.query(AuditLog).filter_by(action="user_login").first()
        self.assertIsNotNone(entry)
        self.assertIsNotNone(entry.actor_id)

    # ── 4B. Failed login creates audit record ────────────────────────────────
    def test_02_failed_login_creates_audit_record(self):
        bootstrap_first_admin("audit_fail@navigen.com", "Audit Fail", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        self.client.post("/api/v1/auth/login", json={"email": "audit_fail@navigen.com", "password": "WrongPass!"})
        entry = self.db.query(AuditLog).filter_by(action="login_failed_password").first()
        self.assertIsNotNone(entry)

    # ── 4C. Audit log UPDATE is blocked by trigger ───────────────────────────
    def test_03_audit_log_update_blocked(self):
        bootstrap_first_admin("audit_upd@navigen.com", "Audit Upd", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        user = self.db.query(User).filter_by(email="audit_upd@navigen.com").one()
        log_action(self.db, action="test_event", actor_id=user.id)
        self.db.commit()

        entry = self.db.query(AuditLog).filter_by(action="test_event").first()
        self.assertIsNotNone(entry)

        with self.assertRaises(Exception) as ctx:
            self.db.execute(
                text("UPDATE audit_logs SET action = 'tampered' WHERE id = :id"),
                {"id": entry.id},
            )
            self.db.commit()
        self.db.rollback()
        self.assertIn("immutable", str(ctx.exception).lower())

    # ── 4D. Audit log DELETE is blocked by trigger ───────────────────────────
    def test_04_audit_log_delete_blocked(self):
        bootstrap_first_admin("audit_del@navigen.com", "Audit Del", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        user = self.db.query(User).filter_by(email="audit_del@navigen.com").one()
        log_action(self.db, action="test_delete_event", actor_id=user.id)
        self.db.commit()

        entry = self.db.query(AuditLog).filter_by(action="test_delete_event").first()
        self.assertIsNotNone(entry)

        with self.assertRaises(Exception) as ctx:
            self.db.execute(
                text("DELETE FROM audit_logs WHERE id = :id"),
                {"id": entry.id},
            )
            self.db.commit()
        self.db.rollback()
        self.assertIn("immutable", str(ctx.exception).lower())

    # ── 4E. Audit records persist when actor is deleted ──────────────────────
    def test_05_audit_persists_on_actor_deletion(self):
        from app.core.security import hash_password
        user = User(
            email="deletable@navigen.com",
            full_name="To Delete",
            password_hash=hash_password("Pass123!"),
            role="rep",
            is_active=False,
            is_email_verified=False,
            approval_status="pending",
            registration_source="self_registration",
        )
        self.db.add(user)
        self.db.flush()
        log_action(self.db, action="user_registered", actor_id=user.id, target_type="User", target_id=str(user.id))
        self.db.commit()

        # Confirm audit exists
        entry = self.db.query(AuditLog).filter_by(actor_id=user.id).first()
        self.assertIsNotNone(entry)

        # Delete user (requires removing permissions first if any)
        # User has no invitations so RESTRICT won't trigger
        self.db.delete(user)
        self.db.commit()

        # Audit log preserved, actor_id SET NULL
        entry = self.db.query(AuditLog).filter_by(id=entry.id).first()
        self.assertIsNotNone(entry)
        self.assertIsNone(entry.actor_id)

    # ── 4F. Secrets must not appear in audit logs ────────────────────────────
    def test_06_no_secrets_in_audit_logs(self):
        bootstrap_first_admin("audit_sec@navigen.com", "Audit Sec", "Admin123!", secret=settings.BOOTSTRAP_SECRET)
        # Perform registration with password
        self.client.post("/api/v1/auth/register", json={
            "email": "audit_check@navigen.com",
            "full_name": "Audit Check",
            "password": "Secret123!",
        })
        logs = self.db.query(AuditLog).all()
        for log in logs:
            for field in [log.action, str(log.old_value or ""), str(log.new_value or "")]:
                self.assertNotIn("Secret123!", field)
                self.assertNotIn("password", field.lower().replace("password_hash", ""))


# ─────────────────────────────────────────────────────────────────────────────
# 5. Configuration Security Tests
# ─────────────────────────────────────────────────────────────────────────────
class TestConfigurationSecurity(unittest.TestCase):

    def test_01_production_rejects_weak_secret(self):
        """Verify production startup fails with weak or default SECRET_KEY."""
        from pydantic import ValidationError

        with self.assertRaises((ValidationError, ValueError)):
            from app.core.config import Settings
            Settings(
                APP_ENV="production",
                DATABASE_URL="postgresql+psycopg://localhost/test",
                SECRET_KEY="short",
                BOOTSTRAP_SECRET="a" * 40,
            )

    def test_02_production_rejects_default_secret(self):
        """Verify production startup fails with the default dev SECRET_KEY."""
        from pydantic import ValidationError
        from app.core.config import DEFAULT_DEV_SECRET

        with self.assertRaises((ValidationError, ValueError)):
            from app.core.config import Settings
            Settings(
                APP_ENV="production",
                DATABASE_URL="postgresql+psycopg://localhost/test",
                SECRET_KEY=DEFAULT_DEV_SECRET,
                BOOTSTRAP_SECRET="a" * 40,
            )

    def test_03_development_allows_default_secret(self):
        """Verify development startup works with the default secret."""
        from app.core.config import Settings, DEFAULT_DEV_SECRET
        s = Settings(
            APP_ENV="development",
            DATABASE_URL="postgresql+psycopg://localhost/test",
            SECRET_KEY=DEFAULT_DEV_SECRET,
            BOOTSTRAP_SECRET="any-bootstrap-secret",
        )
        self.assertEqual(s.SECRET_KEY, DEFAULT_DEV_SECRET)

    def test_04_production_requires_min_32_char_secret(self):
        """Verify SECRET_KEY < 32 characters is rejected in production."""
        from pydantic import ValidationError

        with self.assertRaises((ValidationError, ValueError)):
            from app.core.config import Settings
            Settings(
                APP_ENV="production",
                DATABASE_URL="postgresql+psycopg://localhost/test",
                SECRET_KEY="a" * 31,  # 31 chars — below minimum
                BOOTSTRAP_SECRET="b" * 40,
            )

    def test_05_production_forces_secure_cookies(self):
        """Verify production automatically enforces COOKIE_SECURE=True."""
        from app.core.config import Settings
        s = Settings(
            APP_ENV="production",
            FRONTEND_URL="https://app.navigenpharma.net",
            DATABASE_URL="postgresql+psycopg://localhost/test",
            SECRET_KEY="a_very_long_production_secret_key_that_exceeds_32chars",
            BOOTSTRAP_SECRET="a_very_long_production_bootstrap_secret_that_is_safe",
        )
        self.assertTrue(s.COOKIE_SECURE)
        self.assertTrue(s.CSRF_COOKIE_SECURE)
        self.assertTrue(s.HSTS_ENABLED)


# ─────────────────────────────────────────────────────────────────────────────
# 6. Health Check Tests
# ─────────────────────────────────────────────────────────────────────────────
class TestHealthCheck(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_01_health_check_returns_200(self):
        res = self.client.get("/api/v1/health")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn("status", data)
        self.assertIn("database", data)
        self.assertIn("version", data)

    def test_02_health_check_does_not_expose_secrets(self):
        res = self.client.get("/api/v1/health")
        body = res.text
        self.assertNotIn("SECRET_KEY", body)
        self.assertNotIn("DATABASE_URL", body)
        self.assertNotIn("password", body.lower())
        self.assertNotIn("postgres://", body)

    def test_03_health_check_db_ok(self):
        res = self.client.get("/api/v1/health")
        data = res.json()
        self.assertEqual(data["database"], "ok")
        self.assertEqual(data["status"], "healthy")


if __name__ == "__main__":
    unittest.main()
