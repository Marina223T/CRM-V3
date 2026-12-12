import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import INET, UUID
from sqlalchemy.orm import relationship, synonym

from app.db.base import Base


class SessionModel(Base):
    __tablename__ = "sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    session_token_hash = Column(Text, nullable=False)
    token_hash = synonym("session_token_hash")

    ip_address = Column(INET, nullable=True)
    user_agent = Column(Text, nullable=True)
    is_revoked = Column(Boolean, nullable=False, default=False)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    last_activity_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    absolute_expires_at = Column(DateTime(timezone=True), nullable=False)
    idle_timeout_seconds = Column(Integer, nullable=False, default=86400)

    user = relationship("User", back_populates="sessions")

    __table_args__ = (
        UniqueConstraint("session_token_hash", name="uq_sessions_token_hash"),
        Index("idx_sessions_user_id", "user_id"),
        Index(
            "idx_sessions_active",
            "user_id",
            postgresql_where=text("is_revoked = FALSE"),
        ),
    )


# Alias Session to SessionModel for clean imports
Session = SessionModel
