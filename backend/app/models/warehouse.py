import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class Warehouse(Base):
    __tablename__ = "warehouses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = Column(String(50), nullable=False)
    name = Column(String(200), nullable=False)
    name_ar = Column(String(200), nullable=True)
    warehouse_type = Column(String(50), nullable=False, default="internal", server_default="internal")  # internal, external_distributor_hub
    status = Column(String(50), nullable=False, default="active", server_default="active")  # active, inactive, maintenance, near_capacity
    
    # Location
    area = Column(String(100), nullable=True)
    area_ar = Column(String(100), nullable=True)
    governorate = Column(String(100), nullable=True)
    governorate_ar = Column(String(100), nullable=True)
    address = Column(Text, nullable=True)
    address_ar = Column(Text, nullable=True)
    
    # Operational specs
    capacity_units = Column(Integer, nullable=False, default=0, server_default="0")
    temperature_type = Column(String(100), nullable=True, default="Ambient (15-25°C)", server_default="Ambient (15-25°C)")
    phone = Column(String(50), nullable=True)
    email = Column(String(100), nullable=True)
    notes = Column(Text, nullable=True)
    
    # Manager assignment
    manager_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    manager = relationship("User", foreign_keys=[manager_id])
    user_assignments = relationship("WarehouseUserAssignment", back_populates="warehouse", cascade="all, delete-orphan")
    stock_balances = relationship("StockBalance", back_populates="warehouse")
    movements_from = relationship("StockMovement", foreign_keys="StockMovement.source_warehouse_id", back_populates="source_warehouse")
    movements_to = relationship("StockMovement", foreign_keys="StockMovement.destination_warehouse_id", back_populates="destination_warehouse")
    transfers_from = relationship("WarehouseTransfer", foreign_keys="WarehouseTransfer.source_warehouse_id", back_populates="source_warehouse")
    transfers_to = relationship("WarehouseTransfer", foreign_keys="WarehouseTransfer.destination_warehouse_id", back_populates="destination_warehouse")

    __table_args__ = (
        CheckConstraint("capacity_units >= 0", name="chk_warehouses_capacity_non_negative"),
        Index("uq_warehouses_lower_code", func.lower(code), unique=True),
        Index("uq_warehouses_active_lower_name", func.lower(name), unique=True, postgresql_where=(is_active.is_(True))),
        Index("ix_warehouses_status", "status"),
        Index("ix_warehouses_is_active", "is_active"),
    )


class WarehouseUserAssignment(Base):
    __tablename__ = "warehouse_user_assignments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    warehouse_id = Column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role_in_warehouse = Column(String(50), nullable=False, default="operator", server_default="operator")  # manager, supervisor, operator, viewer
    assigned_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    assigned_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    warehouse = relationship("Warehouse", back_populates="user_assignments")
    user = relationship("User", foreign_keys=[user_id])
    assigned_by = relationship("User", foreign_keys=[assigned_by_id])

    __table_args__ = (
        Index("uq_warehouse_user_assignment", "warehouse_id", "user_id", unique=True),
    )
