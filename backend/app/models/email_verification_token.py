import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship, synonym

from app.db.base import Base


class EmailVerificationToken(Base):
    """
    EmailVerificationToken Model.

    OTP Policy & Reissuance Lifecycle Contract:
    - Algorithm: HMAC-SHA256 (6-digit OTP hashed via SECRET_KEY, stored in `token_hash` / `code_hmac`).
    - Expiration: 15-minute expiration window enforced at token issuance (`expires_at`).
    - Attempt limit: Maximum 5 attempts (`max_attempts = 5`, `attempts_count <= max_attempts`).
    - Single active token: Partial unique index `uq_email_verification_active_per_user`
      enforces at most one active token (`WHERE used_at IS NULL`) per user.
    - Lifecycle marker `used_at`: Represents either:
      1) CONSUMED: User submitted matching OTP code within the 15-minute window.
      2) INVALIDATED: Prior active token was superseded during reissuance (whether expired,
         failed max attempts, or user requested a new OTP).
    - Service Layer Reissuance Contract (Phase 1B):
      To issue a new OTP when an existing unused token exists (even if `expires_at < now()`),
      the service must atomically invalidate prior active tokens for that user
      (`UPDATE email_verification_tokens SET used_at = now(timezone.utc) WHERE user_id = :uid AND used_at IS NULL`)
      within the same transaction before inserting the new OTP token row.
    """
    __tablename__ = "email_verification_tokens"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash = Column(Text, nullable=False)
    code_hmac = synonym("token_hash")

    attempts_count = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=5)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    user = relationship("User", back_populates="email_verification_tokens")

    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_email_verification_token_hash"),
        CheckConstraint(
            "attempts_count >= 0 AND attempts_count <= max_attempts",
            name="chk_email_verification_attempts",
        ),
        Index(
            "uq_email_verification_active_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("used_at IS NULL"),
        ),
        Index("idx_email_verification_user_id", "user_id"),
    )
