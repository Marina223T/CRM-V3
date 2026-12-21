import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM as PGEnum, UUID
from sqlalchemy.orm import relationship

from app.db.base import Base

_USER_ROLE_ENUM = PGEnum(
    "admin",
    "business_unit_manager",
    "first_line_manager",
    "marketing_manager",
    "rep",
    name="user_role",
    create_type=False,
)


class Invitation(Base):
    __tablename__ = "invitations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    token_hash = Column(Text, nullable=False)
    invited_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    role = Column(_USER_ROLE_ENUM, nullable=False)
    manager_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    region = Column(Text, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    revoked_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    delivery_status = Column(Text, nullable=False, default="pending", server_default="pending")
    last_delivery_attempt_at = Column(DateTime(timezone=True), nullable=True)
    delivery_error = Column(Text, nullable=True)

    user = relationship(
        "User",
        foreign_keys=[user_id],
        back_populates="invitations_received",
    )
    invited_by = relationship(
        "User",
        foreign_keys=[invited_by_id],
        back_populates="invitations_sent",
    )
    manager = relationship("User", foreign_keys=[manager_id])
    revoked_by = relationship("User", foreign_keys=[revoked_by_id])

    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_invitations_token_hash"),
        CheckConstraint(
            "accepted_at IS NULL OR revoked_at IS NULL",
            name="chk_invitation_accepted_xor_revoked",
        ),
        Index(
            "uq_invitations_active_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
        Index("idx_invitations_user_id", "user_id"),
    )
