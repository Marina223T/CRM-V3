import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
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


# ─── Sell-In Sales Order ──────────────────────────────────────────────────────

class SellInOrder(Base):
    """
    Primary Sales Order: Navigen selling products to external commercial distributors.
    Lifecycle: draft -> pending -> approved / rejected -> partially_dispatched / dispatched -> delivered / fulfilled / cancelled.
    """
    __tablename__ = "sell_in_orders"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_code = Column(String(50), unique=True, nullable=False, index=True)

    distributor_id = Column(
        UUID(as_uuid=True),
        ForeignKey("distributors.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    distributor_warehouse_id = Column(
        UUID(as_uuid=True),
        ForeignKey("distributor_warehouses.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    hco_id = Column(
        UUID(as_uuid=True),
        ForeignKey("hcos.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    source_warehouse_id = Column(
        UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    created_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    rep_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    territory_id = Column(
        UUID(as_uuid=True),
        ForeignKey("territories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    order_date = Column(Date, nullable=False, default=lambda: datetime.now(timezone.utc).date())
    requested_delivery_date = Column(Date, nullable=True)

    # Status: draft, pending, approved, rejected, partially_dispatched, dispatched, partially_delivered, fulfilled, cancelled
    status = Column(String(30), nullable=False, default="pending", server_default="pending", index=True)

    currency = Column(String(10), nullable=False, default="EGP", server_default="EGP")
    subtotal = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    discount_type = Column(String(20), nullable=False, default="none", server_default="none")  # none, percentage, fixed
    discount_value = Column(Numeric(10, 2), nullable=True)
    discount_amount = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    total_amount = Column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))

    notes = Column(Text, nullable=True)
    rejection_reason = Column(Text, nullable=True)
    cancellation_reason = Column(Text, nullable=True)

    approved_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at = Column(DateTime(timezone=True), nullable=True)

    idempotency_key = Column(String(128), unique=True, nullable=True, index=True)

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

    # Relationships (use selectin to avoid OUTER JOIN in FOR UPDATE locks)
    distributor = relationship("Distributor", foreign_keys=[distributor_id], lazy="selectin")
    distributor_warehouse = relationship("DistributorWarehouse", foreign_keys=[distributor_warehouse_id], lazy="selectin")
    hco = relationship("HCO", foreign_keys=[hco_id], lazy="selectin")
    source_warehouse = relationship("Warehouse", foreign_keys=[source_warehouse_id], lazy="selectin")
    creator = relationship("User", foreign_keys=[created_by_id], lazy="selectin")
    rep = relationship("User", foreign_keys=[rep_id], lazy="selectin")
    territory = relationship("Territory", foreign_keys=[territory_id], lazy="selectin")
    approver = relationship("User", foreign_keys=[approved_by_id], lazy="selectin")
    lines = relationship("SellInOrderLine", back_populates="order", cascade="all, delete-orphan", lazy="selectin")
    dispatches = relationship("SellInDispatch", back_populates="order", lazy="selectin")

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'pending', 'approved', 'rejected', 'partially_dispatched', 'dispatched', 'partially_delivered', 'fulfilled', 'cancelled')",
            name="chk_sell_in_order_status",
        ),
        CheckConstraint("subtotal >= 0", name="chk_sell_in_order_subtotal_nonneg"),
        CheckConstraint("discount_amount >= 0", name="chk_sell_in_order_discount_nonneg"),
        CheckConstraint("total_amount >= 0", name="chk_sell_in_order_total_nonneg"),
        Index("ix_sell_in_orders_dist_status", "distributor_id", "status"),
        Index("ix_sell_in_orders_date", "order_date"),
    )


# ─── Sell-In Order Lines ──────────────────────────────────────────────────────

class SellInOrderLine(Base):
    """
    Line items within a Sell-In order.
    Tracks requested package quantity, normalized base-unit quantity, agreed price,
    and cumulative fulfilled/dispatched quantities.
    """
    __tablename__ = "sell_in_order_lines"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sell_in_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    packaging_id = Column(
        UUID(as_uuid=True),
        ForeignKey("product_packagings.id", ondelete="RESTRICT"),
        nullable=True,
    )

    ordered_package_quantity = Column(Numeric(12, 4), nullable=False)
    ordered_quantity = Column(Numeric(12, 4), nullable=False)  # Base unit quantity
    base_unit = Column(String(50), nullable=False, default="unit")

    unit_price = Column(Numeric(12, 4), nullable=False)  # Agreed selling price per packaging unit
    line_total = Column(Numeric(14, 2), nullable=False)

    dispatched_quantity = Column(Numeric(12, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    delivered_quantity = Column(Numeric(12, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    cancelled_quantity = Column(Numeric(12, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    # Relationships (selectin for safe row-locking)
    order = relationship("SellInOrder", back_populates="lines")
    product = relationship("Product", foreign_keys=[product_id], lazy="selectin")
    packaging = relationship("ProductPackaging", foreign_keys=[packaging_id], lazy="selectin")
    dispatch_lines = relationship("SellInDispatchLine", back_populates="order_line", lazy="selectin")

    __table_args__ = (
        CheckConstraint("ordered_package_quantity > 0", name="chk_sell_in_line_pkg_qty_pos"),
        CheckConstraint("ordered_quantity > 0", name="chk_sell_in_line_qty_pos"),
        CheckConstraint("unit_price >= 0", name="chk_sell_in_line_unit_price_nonneg"),
        CheckConstraint("line_total >= 0", name="chk_sell_in_line_total_nonneg"),
        CheckConstraint("dispatched_quantity >= 0", name="chk_sell_in_line_dispatched_nonneg"),
        CheckConstraint("delivered_quantity >= 0", name="chk_sell_in_line_delivered_nonneg"),
        CheckConstraint("dispatched_quantity <= ordered_quantity", name="chk_sell_in_line_dispatch_lte_ordered"),
        CheckConstraint("delivered_quantity <= dispatched_quantity", name="chk_sell_in_line_delivered_lte_dispatched"),
        Index("ix_sell_in_lines_prod", "product_id"),
    )


# ─── Sell-In Dispatch Records ─────────────────────────────────────────────────

class SellInDispatch(Base):
    """
    Physical dispatch of stock from a Navigen company warehouse to an external distributor warehouse.
    Directly backed by immutable StockMovement records in InventoryService.
    """
    __tablename__ = "sell_in_dispatches"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dispatch_code = Column(String(50), unique=True, nullable=False, index=True)

    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sell_in_orders.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    source_warehouse_id = Column(
        UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    destination_distributor_warehouse_id = Column(
        UUID(as_uuid=True),
        ForeignKey("distributor_warehouses.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    dispatched_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    dispatch_date = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    # Status: dispatched, partially_delivered, delivered, cancelled
    status = Column(String(30), nullable=False, default="dispatched", server_default="dispatched", index=True)
    notes = Column(Text, nullable=True)

    # Delivery confirmation metadata
    confirmed_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    delivery_notes = Column(Text, nullable=True)

    idempotency_key = Column(String(128), unique=True, nullable=True, index=True)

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

    # Relationships (selectin for safe row-locking)
    order = relationship("SellInOrder", back_populates="dispatches")
    source_warehouse = relationship("Warehouse", foreign_keys=[source_warehouse_id], lazy="selectin")
    destination_distributor_warehouse = relationship(
        "DistributorWarehouse", foreign_keys=[destination_distributor_warehouse_id], lazy="selectin"
    )
    dispatcher = relationship("User", foreign_keys=[dispatched_by_id], lazy="selectin")
    confirmer = relationship("User", foreign_keys=[confirmed_by_id], lazy="selectin")
    lines = relationship("SellInDispatchLine", back_populates="dispatch", cascade="all, delete-orphan", lazy="selectin")

    __table_args__ = (
        CheckConstraint(
            "status IN ('dispatched', 'partially_delivered', 'delivered', 'cancelled')",
            name="chk_sell_in_dispatch_status",
        ),
        Index("ix_sell_in_dispatches_wh", "source_warehouse_id", "status"),
    )


# ─── Sell-In Dispatch Lines ───────────────────────────────────────────────────

class SellInDispatchLine(Base):
    """
    Line items for a physical stock dispatch.
    Every row is tied to:
    - Order line
    - Specific batch
    - Company stock movement (InventoryService)
    - Dispatched quantity vs confirmed delivered quantity
    """
    __tablename__ = "sell_in_dispatch_lines"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dispatch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sell_in_dispatches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    order_line_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sell_in_order_lines.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    batch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    packaging_id = Column(
        UUID(as_uuid=True),
        ForeignKey("product_packagings.id", ondelete="RESTRICT"),
        nullable=True,
    )

    package_quantity = Column(Numeric(12, 4), nullable=False)
    quantity = Column(Numeric(12, 4), nullable=False)  # Dispatched base unit quantity
    base_unit = Column(String(50), nullable=False, default="unit")

    # Delivery outcome
    delivered_quantity = Column(Numeric(12, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    shortage_quantity = Column(Numeric(12, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    damaged_quantity = Column(Numeric(12, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")

    # FK to immutable StockMovement in inventory ledger
    stock_movement_id = Column(
        UUID(as_uuid=True),
        ForeignKey("stock_movements.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    # Relationships (selectin for safe row-locking without OUTER JOIN)
    dispatch = relationship("SellInDispatch", back_populates="lines")
    order_line = relationship("SellInOrderLine", back_populates="dispatch_lines")
    product = relationship("Product", foreign_keys=[product_id], lazy="selectin")
    batch = relationship("Batch", foreign_keys=[batch_id], lazy="selectin")
    packaging = relationship("ProductPackaging", foreign_keys=[packaging_id], lazy="selectin")
    stock_movement = relationship("StockMovement", foreign_keys=[stock_movement_id], lazy="selectin")

    __table_args__ = (
        CheckConstraint("package_quantity > 0", name="chk_sell_in_disp_line_pkg_qty_pos"),
        CheckConstraint("quantity > 0", name="chk_sell_in_disp_line_qty_pos"),
        CheckConstraint("delivered_quantity >= 0", name="chk_sell_in_disp_line_deliv_nonneg"),
        CheckConstraint("shortage_quantity >= 0", name="chk_sell_in_disp_line_short_nonneg"),
        CheckConstraint("damaged_quantity >= 0", name="chk_sell_in_disp_line_dam_nonneg"),
        CheckConstraint("delivered_quantity + shortage_quantity + damaged_quantity <= quantity", name="chk_sell_in_disp_line_deliv_lte_qty"),
    )
