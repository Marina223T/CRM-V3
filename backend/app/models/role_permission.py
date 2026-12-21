import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, UUID

from app.db.base import Base


class RolePermissionConfig(Base):
    """
    Centralized role-level permission configuration controlled by Admin.
    `role_key` may be:
      - "manager_shared": shared settings applied to both first_line_manager and business_unit_manager
      - "admin", "business_unit_manager", "first_line_manager", "marketing_manager", "rep"
    """

    __tablename__ = "role_permission_configs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    role_key = Column(Text, nullable=False)
    pages = Column(ARRAY(Text), nullable=False, default=list)
    can_edit_prices = Column(Boolean, nullable=False, default=False)
    can_approve_invoices = Column(Boolean, nullable=False, default=False)
    can_export = Column(Boolean, nullable=False, default=False)
    can_delete_data = Column(Boolean, nullable=False, default=False)
    can_transfer_doctor = Column(Boolean, nullable=False, default=False)
    updated_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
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

    __table_args__ = (
        UniqueConstraint("role_key", name="uq_role_permission_configs_role_key"),
    )
