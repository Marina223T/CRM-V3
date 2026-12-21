import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Ensure backend root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, configure_mappers

from app.core.config import settings
from app.db.base import Base
from app.models import (
    ALL_ADMIN_PAGES,
    ALL_PAGES,
    ALL_STANDARD_PAGES,
    DEFAULT_ROLE_PERMISSIONS,
    ROLE_PERMISSION_CEILINGS,
    AuditLog,
    EmailVerificationToken,
    Invitation,
    PasswordResetToken,
    Session as SessionModelAlias,
    SessionModel,
    User,
    UserPermission,
)


class TestModelArchitecture(unittest.TestCase):
    """Architecture and metadata unit tests."""

    def test_01_mapper_configuration(self):
        """Verify all mappers and relationships configure cleanly."""
        configure_mappers()
        self.assertTrue(True)

    def test_02_metadata_table_registration(self):
        """Verify all required tables are registered in Base.metadata."""
        expected_tables = {
            "users",
            "user_permissions",
            "invitations",
            "email_verification_tokens",
            "password_reset_tokens",
            "sessions",
            "audit_logs",
        }
        registered_tables = set(Base.metadata.tables.keys())
        self.assertTrue(
            expected_tables.issubset(registered_tables),
            f"Missing tables: {expected_tables - registered_tables}",
        )

    def test_03_relationships_on_user(self):
        """Verify relationships and back_populates on User."""
        user_mapper = inspect(User)
        rel_names = {rel.key for rel in user_mapper.relationships}

        expected_rels = {
            "manager",
            "subordinates",
            "approver",
            "rejector",
            "deactivator",
            "permissions",
            "invitations_received",
            "invitations_sent",
            "email_verification_tokens",
            "password_reset_tokens",
            "sessions",
        }
        self.assertTrue(
            expected_rels.issubset(rel_names),
            f"Missing relationships on User: {expected_rels - rel_names}",
        )

        # Verify invitations do NOT cascade delete
        inv_rel = user_mapper.relationships["invitations_received"]
        self.assertNotIn("delete", inv_rel.cascade)
        self.assertNotIn("delete-orphan", inv_rel.cascade)

    def test_04_user_permission_ceilings_and_defaults(self):
        """Verify role defaults remain intact while Admin has full override authority."""
        self.assertFalse(DEFAULT_ROLE_PERMISSIONS["business_unit_manager"]["can_approve_invoices"])
        self.assertFalse(DEFAULT_ROLE_PERMISSIONS["first_line_manager"]["can_approve_invoices"])
        self.assertFalse(DEFAULT_ROLE_PERMISSIONS["marketing_manager"]["can_approve_invoices"])
        self.assertFalse(DEFAULT_ROLE_PERMISSIONS["rep"]["can_approve_invoices"])
        self.assertTrue(DEFAULT_ROLE_PERMISSIONS["admin"]["can_approve_invoices"])

        # Role ceilings no longer block Admin from granting operational permissions
        self.assertFalse(DEFAULT_ROLE_PERMISSIONS["rep"]["can_export"])
        self.assertTrue(ROLE_PERMISSION_CEILINGS["rep"]["can_export"])
        self.assertTrue(UserPermission.validate_permission_ceilings("rep", {"can_export": True}))
        self.assertTrue(UserPermission.validate_permission_ceilings("rep", {"can_approve_invoices": True}))
        self.assertTrue(UserPermission.validate_permission_ceilings("business_unit_manager", {"can_approve_invoices": True}))

    def test_05_session_aliases(self):
        """Verify Session alias points to SessionModel."""
        self.assertIs(SessionModelAlias, SessionModel)

    def test_06_email_normalization(self):
        """Verify model-level email normalization."""
        u = User(email="  TEST.User@Navigen.Local  ", full_name="Test User")
        self.assertEqual(u.email, "test.user@navigen.local")


class TestPostgreSQLDatabaseConstraints(unittest.TestCase):
    """Database-level constraint and index tests against real PostgreSQL."""

    @classmethod
    def setUpClass(cls):
        # Create an engine connected to PostgreSQL
        cls.engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
        Base.metadata.create_all(cls.engine)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def setUp(self):
        self.session = Session(self.engine)

    def tearDown(self):
        self.session.rollback()
        self.session.close()

    def test_07_unique_normalized_email(self):
        """Verify unique email constraint in PostgreSQL."""
        u1 = User(
            email="employee1@navigen.local",
            full_name="Employee One",
            password_hash="argon2id_hash_1",
            registration_source="self_registration",
        )
        self.session.add(u1)
        self.session.commit()

        u2 = User(
            email="employee1@navigen.local",
            full_name="Employee Two",
            password_hash="argon2id_hash_2",
            registration_source="self_registration",
        )
        self.session.add(u2)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

    def test_08_chk_active_requires_verified_and_approved(self):
        """Verify that an active user must be verified and approved."""
        # Case A: is_active=True but is_email_verified=False
        u1 = User(
            email="unverified_active@navigen.local",
            full_name="Unverified Active",
            password_hash="hash",
            is_active=True,
            is_email_verified=False,
            approval_status="approved",
            registration_source="self_registration",
        )
        self.session.add(u1)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

        # Case B: is_active=True but approval_status='pending'
        u2 = User(
            email="pending_active@navigen.local",
            full_name="Pending Active",
            password_hash="hash",
            is_active=True,
            is_email_verified=True,
            approval_status="pending",
            registration_source="self_registration",
        )
        self.session.add(u2)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

        # Case C: is_active=True with both verified and approved succeeds
        u3 = User(
            email="valid_active@navigen.local",
            full_name="Valid Active",
            password_hash="hash",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
            registration_source="self_registration",
        )
        self.session.add(u3)
        self.session.commit()
        self.assertTrue(u3.is_active)

    def test_09_chk_self_reg_requires_password(self):
        """Verify self_registration requires password_hash."""
        u = User(
            email="no_password_self_reg@navigen.local",
            full_name="No Password",
            password_hash=None,
            registration_source="self_registration",
        )
        self.session.add(u)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

    def test_10_chk_invited_password_constraints(self):
        """Verify invited user password constraints before and after acceptance."""
        # Unaccepted invitation cannot have password_hash
        u1 = User(
            email="invited_with_password@navigen.local",
            full_name="Invited Premature Password",
            password_hash="forbidden_early_hash",
            registration_source="admin_invitation",
            invitation_accepted_at=None,
            approval_status="approved",
        )
        self.session.add(u1)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

        # Accepted invitation MUST have password_hash
        u2 = User(
            email="accepted_no_password@navigen.local",
            full_name="Accepted Missing Password",
            password_hash=None,
            registration_source="admin_invitation",
            invitation_accepted_at=datetime.now(timezone.utc),
            approval_status="approved",
        )
        self.session.add(u2)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

        # Valid invited user before acceptance (password_hash is None)
        u3 = User(
            email="valid_invited@navigen.local",
            full_name="Valid Invited",
            password_hash=None,
            registration_source="admin_invitation",
            invitation_accepted_at=None,
            approval_status="approved",
        )
        self.session.add(u3)
        self.session.commit()
        self.assertIsNone(u3.password_hash)

    def test_11_chk_deactivated_at_requires_inactive(self):
        """Verify deactivated_at requires is_active=False."""
        u = User(
            email="active_with_deactivated_at@navigen.local",
            full_name="Active Deactivated",
            password_hash="hash",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
            deactivated_at=datetime.now(timezone.utc),
            registration_source="self_registration",
        )
        self.session.add(u)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

    def test_12_chk_no_self_manager(self):
        """Verify a user cannot be their own manager."""
        user_id = uuid.uuid4()
        u = User(
            id=user_id,
            email="self_manager@navigen.local",
            full_name="Self Manager",
            password_hash="hash",
            manager_id=user_id,
            registration_source="self_registration",
        )
        self.session.add(u)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

    def test_13_invitation_partial_unique_index(self):
        """Verify at most ONE active invitation per user, allowing multiple historical."""
        admin = User(
            email="inviter_admin@navigen.local",
            full_name="Inviter Admin",
            password_hash="admin_hash",
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
            registration_source="self_registration",
        )
        invited_user = User(
            email="target_employee@navigen.local",
            full_name="Target Employee",
            registration_source="admin_invitation",
            approval_status="approved",
        )
        self.session.add_all([admin, invited_user])
        self.session.commit()

        # First active invitation
        inv1 = Invitation(
            user_id=invited_user.id,
            invited_by_id=admin.id,
            token_hash="hash_token_1",
            role="rep",
            expires_at=datetime.now(timezone.utc) + timedelta(days=3),
        )
        self.session.add(inv1)
        self.session.commit()

        # Second active invitation for the same user MUST fail via partial unique index
        inv2 = Invitation(
            user_id=invited_user.id,
            invited_by_id=admin.id,
            token_hash="hash_token_2",
            role="rep",
            expires_at=datetime.now(timezone.utc) + timedelta(days=3),
        )
        self.session.add(inv2)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

        # Revoking inv1 permits adding a new active invitation (historical tracking)
        inv1_db = self.session.get(Invitation, inv1.id)
        inv1_db.revoked_at = datetime.now(timezone.utc)
        inv1_db.revoked_by_id = admin.id
        self.session.commit()

        inv3 = Invitation(
            user_id=invited_user.id,
            invited_by_id=admin.id,
            token_hash="hash_token_3",
            role="rep",
            expires_at=datetime.now(timezone.utc) + timedelta(days=3),
        )
        self.session.add(inv3)
        self.session.commit()
        self.assertIsNotNone(inv3.id)

    def test_14_invitation_accepted_xor_revoked(self):
        """Verify invitation cannot be both accepted and revoked."""
        admin = User(
            email="admin_xor@navigen.local",
            full_name="Admin XOR",
            password_hash="admin_hash",
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
            registration_source="self_registration",
        )
        u = User(
            email="user_xor@navigen.local",
            full_name="User XOR",
            registration_source="admin_invitation",
            approval_status="approved",
        )
        self.session.add_all([admin, u])
        self.session.commit()

        inv = Invitation(
            user_id=u.id,
            invited_by_id=admin.id,
            token_hash="hash_xor",
            role="rep",
            expires_at=datetime.now(timezone.utc) + timedelta(days=3),
            accepted_at=datetime.now(timezone.utc),
            revoked_at=datetime.now(timezone.utc),
        )
        self.session.add(inv)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

    def test_15_otp_policy_fields_and_constraints(self):
        """Verify OTP attempts constraints and single-active-token index."""
        u = User(
            email="otp_user@navigen.local",
            full_name="OTP User",
            password_hash="hash",
            registration_source="self_registration",
        )
        self.session.add(u)
        self.session.commit()

        # Attempts count cannot exceed max_attempts
        token_invalid_attempts = EmailVerificationToken(
            user_id=u.id,
            token_hash="otp_hash_invalid",
            attempts_count=6,
            max_attempts=5,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        )
        self.session.add(token_invalid_attempts)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

        # First active unused token
        token1 = EmailVerificationToken(
            user_id=u.id,
            token_hash="otp_hash_1",
            attempts_count=0,
            max_attempts=5,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        )
        self.session.add(token1)
        self.session.commit()

        # Second active unused token MUST fail (partial unique index)
        token2 = EmailVerificationToken(
            user_id=u.id,
            token_hash="otp_hash_2",
            attempts_count=0,
            max_attempts=5,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        )
        self.session.add(token2)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

        # Marking token1 as used allows issuing a new one
        token1_db = self.session.get(EmailVerificationToken, token1.id)
        token1_db.used_at = datetime.now(timezone.utc)
        self.session.commit()

        token3 = EmailVerificationToken(
            user_id=u.id,
            token_hash="otp_hash_3",
            attempts_count=0,
            max_attempts=5,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        )
        self.session.add(token3)
        self.session.commit()
        self.assertIsNotNone(token3.id)

    def test_16_multiple_active_sessions_per_user(self):
        """Verify multiple active sessions are allowed for the same user (multi-device support)."""
        u = User(
            email="multi_session_user@navigen.local",
            full_name="Multi Device User",
            password_hash="hash",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
            registration_source="self_registration",
        )
        self.session.add(u)
        self.session.commit()

        s1 = SessionModel(
            user_id=u.id,
            session_token_hash="device_token_hash_laptop",
            ip_address="192.168.1.100",
            user_agent="Mozilla Chrome Windows",
            is_revoked=False,
            absolute_expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            idle_timeout_seconds=86400,
        )
        s2 = SessionModel(
            user_id=u.id,
            session_token_hash="device_token_hash_phone",
            ip_address="192.168.1.101",
            user_agent="Mobile Safari iOS",
            is_revoked=False,
            absolute_expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            idle_timeout_seconds=86400,
        )
        s3 = SessionModel(
            user_id=u.id,
            session_token_hash="device_token_hash_tablet",
            ip_address="192.168.1.102",
            user_agent="iPad Safari",
            is_revoked=False,
            absolute_expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            idle_timeout_seconds=86400,
        )
        self.session.add_all([s1, s2, s3])
        self.session.commit()

        active_sessions = self.session.query(SessionModel).filter_by(user_id=u.id, is_revoked=False).all()
        self.assertEqual(len(active_sessions), 3)

    def test_17_audit_log_preservation(self):
        """Verify audit log records persist and retain actor_id SET NULL if user deleted."""
        actor = User(
            email="audit_actor@navigen.local",
            full_name="Audit Actor",
            password_hash="hash",
            registration_source="self_registration",
        )
        self.session.add(actor)
        self.session.commit()

        log = AuditLog(
            actor_id=actor.id,
            action="user_created",
            target_type="User",
            target_id=str(uuid.uuid4()),
            new_value={"role": "rep", "email": "newbie@navigen.local"},
            ip_address="127.0.0.1",
        )
        self.session.add(log)
        self.session.commit()

        log_id = log.id

        # Deleting actor sets actor_id = NULL on AuditLog without deleting the audit log row
        self.session.delete(actor)
        self.session.commit()

        persisted_log = self.session.get(AuditLog, log_id)
        self.assertIsNotNone(persisted_log)
        self.assertIsNone(persisted_log.actor_id)
        self.assertEqual(persisted_log.action, "user_created")

    def test_18_invitation_restrict_foreign_key_on_user_delete(self):
        """Verify ondelete='RESTRICT' blocks user deletion when historical invitations exist."""
        admin = User(
            email="admin_restrict@navigen.local",
            full_name="Admin Restrict",
            password_hash="admin_hash",
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
            registration_source="self_registration",
        )
        target = User(
            email="target_restrict@navigen.local",
            full_name="Target Restrict",
            registration_source="admin_invitation",
            approval_status="approved",
        )
        self.session.add_all([admin, target])
        self.session.commit()

        inv = Invitation(
            user_id=target.id,
            invited_by_id=admin.id,
            token_hash="token_hash_restrict_test",
            role="rep",
            expires_at=datetime.now(timezone.utc) + timedelta(days=3),
        )
        self.session.add(inv)
        self.session.commit()

        # Hard delete of target user MUST be rejected by RESTRICT foreign key
        self.session.delete(target)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

        # Verify historical invitation record is preserved
        persisted_inv = self.session.get(Invitation, inv.id)
        self.assertIsNotNone(persisted_inv)
        self.assertEqual(persisted_inv.user_id, target.id)

    def test_19_otp_reissuance_with_expired_unused_token(self):
        """Verify OTP reissuance lifecycle: invalidating expired token permits new token issuance."""
        u = User(
            email="otp_reissue_user@navigen.local",
            full_name="OTP Reissue User",
            password_hash="hash",
            registration_source="self_registration",
        )
        self.session.add(u)
        self.session.commit()

        # Token was issued in the past and has expired without being used (used_at is NULL)
        expired_token = EmailVerificationToken(
            user_id=u.id,
            token_hash="expired_otp_hash",
            attempts_count=0,
            max_attempts=5,
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
            used_at=None,
        )
        self.session.add(expired_token)
        self.session.commit()

        # Direct insert without invalidating prior unused token fails due to partial index
        direct_token = EmailVerificationToken(
            user_id=u.id,
            token_hash="direct_new_otp_hash",
            attempts_count=0,
            max_attempts=5,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
            used_at=None,
        )
        self.session.add(direct_token)
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()

        # Reissuance Contract: Service atomically invalidates prior token then inserts new token
        prior_token = self.session.query(EmailVerificationToken).filter_by(
            user_id=u.id,
            used_at=None,
        ).one()
        prior_token.used_at = datetime.now(timezone.utc)  # Mark invalidated

        new_reissued_token = EmailVerificationToken(
            user_id=u.id,
            token_hash="new_reissued_otp_hash",
            attempts_count=0,
            max_attempts=5,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
            used_at=None,
        )
        self.session.add(new_reissued_token)
        self.session.commit()

        # Both tokens exist in database: one marked consumed/invalidated, one active
        tokens = self.session.query(EmailVerificationToken).filter_by(user_id=u.id).all()
        self.assertEqual(len(tokens), 2)
        active_tokens = [t for t in tokens if t.used_at is None]
        self.assertEqual(len(active_tokens), 1)
        self.assertEqual(active_tokens[0].token_hash, "new_reissued_otp_hash")


if __name__ == "__main__":
    unittest.main()
