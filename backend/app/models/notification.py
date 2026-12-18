"""Persistent Notifications and User Notification Preferences models."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category = Column(String(50), nullable=False, default="system")
    priority = Column(String(20), nullable=False, default="medium")
    title = Column(String(255), nullable=False)
    title_ar = Column(String(255), nullable=True)
    message = Column(Text, nullable=False)
    message_ar = Column(Text, nullable=True)
    entity_type = Column(String(50), nullable=True)
    entity_id = Column(String(100), nullable=True)
    action_page = Column(String(100), nullable=True)
    event_key = Column(String(180), nullable=True)
    is_read = Column(Boolean, nullable=False, default=False, server_default="false", index=True)
    read_at = Column(DateTime(timezone=True), nullable=True)
    is_dismissed = Column(Boolean, nullable=False, default=False, server_default="false", index=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )

    user = relationship("User", foreign_keys=[user_id])

    __table_args__ = (
        UniqueConstraint("user_id", "event_key", name="uq_notifications_user_event_key"),
        Index("ix_notifications_user_unread", "user_id", "is_dismissed", "is_read"),
    )


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    notify_invoices = Column(Boolean, nullable=False, default=True, server_default="true")
    notify_collections = Column(Boolean, nullable=False, default=True, server_default="true")
    notify_warehouses = Column(Boolean, nullable=False, default=True, server_default="true")
    notify_sell_out = Column(Boolean, nullable=False, default=True, server_default="true")
    notify_system = Column(Boolean, nullable=False, default=True, server_default="true")
    toast_notifications = Column(Boolean, nullable=False, default=True, server_default="true")
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    user = relationship("User", foreign_keys=[user_id])
