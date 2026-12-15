import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ENUM as PGEnum, UUID
from sqlalchemy.orm import relationship, validates

from app.db.base import Base

_USER_ROLE_ENUM = PGEnum(
    "admin",
    "business_unit_manager",
    "first_line_manager",
    "marketing_manager",
    "rep",
    name="user_role",
    create_type=True,
)

_APPROVAL_STATUS_ENUM = PGEnum(
    "pending",
    "approved",
    "rejected",
    name="approval_status",
    create_type=True,
)

_REGISTRATION_SOURCE_ENUM = PGEnum(
    "self_registration",
    "admin_invitation",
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

    approval_status = Column(
        _APPROVAL_STATUS_ENUM,
        nullable=False,
        default="pending",
    )

    registration_source = Column(
        _REGISTRATION_SOURCE_ENUM,
        nullable=False,
        default="self_registration",
    )

    invitation_accepted_at = Column(DateTime(timezone=True), nullable=True)
    rejection_reason = Column(Text, nullable=True)

    # Actor tracking foreign keys
    approved_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    rejected_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    deactivated_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Reporting hierarchy
    manager_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )

    region = Column(Text, nullable=True)
    business_unit = Column(Text, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    deactivated_at = Column(DateTime(timezone=True), nullable=True)
    last_login_at = Column(DateTime(timezone=True), nullable=True)

    # Email normalization validator
    @validates("email")
    def validate_and_normalize_email(self, key, value):
        if value:
            return value.strip().lower()
        return value

    # Reporting hierarchy relationships
    manager = relationship(
        "User",
        remote_side="User.id",
        foreign_keys=[manager_id],
        back_populates="subordinates",
    )

    subordinates = relationship(
        "User",
        foreign_keys="User.manager_id",
        back_populates="manager",
    )

    # Account action tracking relationships
    approver = relationship(
        "User",
        foreign_keys=[approved_by_id],
        uselist=False,
    )

    rejector = relationship(
        "User",
        foreign_keys=[rejected_by_id],
        uselist=False,
    )

    deactivator = relationship(
        "User",
        foreign_keys=[deactivated_by_id],
        uselist=False,
    )

    # Related records (invitations are preserved without automatic deletion)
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
            "(is_active = TRUE AND approval_status = 'approved' "
            "AND is_email_verified = TRUE)",
            name="chk_active_requires_verified_and_approved",
        ),

        CheckConstraint(
            "registration_source <> 'self_registration' "
            "OR password_hash IS NOT NULL",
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

        CheckConstraint(
            "manager_id IS NULL OR id <> manager_id",
            name="chk_no_self_manager",
        ),

        Index("idx_users_manager_id", "manager_id"),
        Index("idx_users_role_active", "role", "is_active", "approval_status"),
    )
