import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class Territory(Base):
    __tablename__ = "territories"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(Text, nullable=False)
    name_ar = Column(Text, nullable=True)
    level = Column(Text, nullable=False, default="city")  # country | governorate | city | district | area
    parent_id = Column(UUID(as_uuid=True), ForeignKey("territories.id", ondelete="RESTRICT"), nullable=True)
    primary_manager_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    region = Column(Text, nullable=True)  # Legacy parent region text e.g. "gharbia", "Delta"
    target = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    target_currency = Column(String(10), nullable=False, default="EGP")
    is_active = Column(Boolean, nullable=False, default=True)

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

    # Relationships
    parent = relationship("Territory", remote_side=[id], back_populates="children")
    children = relationship("Territory", back_populates="parent")
    primary_manager = relationship("User", foreign_keys=[primary_manager_id])
    employee_assignments = relationship(
        "UserTerritoryAssignment",
        back_populates="territory",
        cascade="all, delete-orphan",
    )
    hcos = relationship("HCO", back_populates="territory")
    hcps = relationship("HCP", back_populates="territory")

    __table_args__ = (
        CheckConstraint(
            "level IN ('country', 'governorate', 'city', 'district', 'area')",
            name="chk_territory_level",
        ),
        Index("idx_territories_name_lower", "name"),
        Index("idx_territories_is_active", "is_active"),
        Index("idx_territories_region", "region"),
        Index("idx_territories_parent_id", "parent_id"),
        Index("idx_territories_primary_manager_id", "primary_manager_id"),
    )


class UserTerritoryAssignment(Base):
    __tablename__ = "user_territory_assignments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    territory_id = Column(
        UUID(as_uuid=True),
        ForeignKey("territories.id", ondelete="CASCADE"),
        nullable=False,
    )
    role_in_territory = Column(Text, nullable=False, default="assigned_rep")  # lead_rep, assigned_rep, manager
    is_active = Column(Boolean, nullable=False, default=True)

    assigned_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    assigned_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Relationships
    user = relationship("User", foreign_keys=[user_id])
    territory = relationship("Territory", back_populates="employee_assignments")
    assigned_by = relationship("User", foreign_keys=[assigned_by_id])

    __table_args__ = (
        Index("idx_user_territory_user", "user_id"),
        Index("idx_user_territory_territory", "territory_id"),
        Index(
            "uq_active_user_territory",
            "user_id",
            "territory_id",
            unique=True,
            postgresql_where=(is_active.is_(True)),
        ),
    )
