import uuid
from datetime import datetime, timezone
from decimal import Decimal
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


class Batch(Base):
    __tablename__ = "batches"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_number = Column(String(100), nullable=False)
    product_id = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    expiry_date = Column(Date, nullable=False)
    status = Column(String(50), nullable=False, default="healthy", server_default="healthy")  # healthy, quarantined, damaged, expired
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    product = relationship("Product")
    stock_balances = relationship("StockBalance", back_populates="batch")
    movements = relationship("StockMovement", back_populates="batch")

    __table_args__ = (
        Index("uq_batches_product_number", "product_id", "batch_number", unique=True),
        Index("ix_batches_expiry_date", "expiry_date"),
        Index("ix_batches_status", "status"),
    )


class StockBalance(Base):
    __tablename__ = "stock_balances"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    warehouse_id = Column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False, index=True)
    product_id = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    batch_id = Column(UUID(as_uuid=True), ForeignKey("batches.id", ondelete="RESTRICT"), nullable=True, index=True)
    
    # Quantities normalized in base units (Decimal-safe)
    quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    reserved_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    quarantine_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    damaged_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    
    base_unit = Column(String(50), nullable=False, default="unit", server_default="unit")
    min_threshold = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    warehouse = relationship("Warehouse", back_populates="stock_balances")
    product = relationship("Product")
    batch = relationship("Batch", back_populates="stock_balances")

    __table_args__ = (
        CheckConstraint("quantity >= 0", name="chk_stock_balances_quantity_non_negative"),
        CheckConstraint("reserved_quantity >= 0", name="chk_stock_balances_reserved_non_negative"),
        CheckConstraint("quarantine_quantity >= 0", name="chk_stock_balances_quarantine_non_negative"),
        CheckConstraint("damaged_quantity >= 0", name="chk_stock_balances_damaged_non_negative"),
        CheckConstraint("quantity >= reserved_quantity", name="chk_stock_balances_available_non_negative"),
        # Unique balance per warehouse, product, and batch (or NULL batch)
        # In PostgreSQL: we create a partial unique index for batch_id IS NULL and batch_id IS NOT NULL
        Index("uq_stock_balance_warehouse_prod_batch", "warehouse_id", "product_id", "batch_id", unique=True, postgresql_where=(batch_id.is_not(None))),
        Index("uq_stock_balance_warehouse_prod_nobatch", "warehouse_id", "product_id", unique=True, postgresql_where=(batch_id.is_(None))),
    )


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    movement_type = Column(String(50), nullable=False)  # receipt, issue, transfer, adjustment, reversal, opening_balance
    
    product_id = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    batch_id = Column(UUID(as_uuid=True), ForeignKey("batches.id", ondelete="RESTRICT"), nullable=True, index=True)
    packaging_id = Column(UUID(as_uuid=True), ForeignKey("product_packagings.id", ondelete="SET NULL"), nullable=True)

    source_warehouse_id = Column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=True, index=True)
    destination_warehouse_id = Column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=True, index=True)

    # Input quantity entered by user (in packaging unit)
    package_quantity = Column(Numeric(14, 4), nullable=False)
    # Normalized quantity in base unit
    quantity = Column(Numeric(14, 4), nullable=False)
    base_unit = Column(String(50), nullable=False)

    # Reversal tracking
    is_reversed = Column(Boolean, nullable=False, default=False, server_default="false")
    reversal_movement_id = Column(UUID(as_uuid=True), ForeignKey("stock_movements.id", ondelete="SET NULL"), nullable=True)
    reversed_movement_id = Column(UUID(as_uuid=True), ForeignKey("stock_movements.id", ondelete="SET NULL"), nullable=True)

    # Associated business references (Transfer, Adjustment, Manual receipt/issue)
    transfer_id = Column(UUID(as_uuid=True), ForeignKey("warehouse_transfers.id", ondelete="SET NULL"), nullable=True, index=True)
    reference_number = Column(String(100), nullable=True)
    idempotency_key = Column(String(100), nullable=True)
    reason = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)

    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    product = relationship("Product")
    batch = relationship("Batch", back_populates="movements")
    packaging = relationship("ProductPackaging")
    source_warehouse = relationship("Warehouse", foreign_keys=[source_warehouse_id], back_populates="movements_from")
    destination_warehouse = relationship("Warehouse", foreign_keys=[destination_warehouse_id], back_populates="movements_to")
    actor = relationship("User", foreign_keys=[actor_id])
    transfer = relationship("WarehouseTransfer", back_populates="movements")

    __table_args__ = (
        CheckConstraint("package_quantity != 0", name="chk_stock_movements_qty_non_zero"),
        CheckConstraint("quantity != 0", name="chk_stock_movements_base_qty_non_zero"),
        Index("uq_stock_movements_idempotency", "idempotency_key", unique=True, postgresql_where=(idempotency_key.is_not(None))),
        Index("ix_stock_movements_type", "movement_type"),
        Index("ix_stock_movements_created_at", "created_at"),
    )


class WarehouseTransfer(Base):
    __tablename__ = "warehouse_transfers"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    transfer_number = Column(String(50), nullable=False)
    
    source_warehouse_id = Column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False, index=True)
    destination_warehouse_id = Column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False, index=True)
    
    product_id = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    batch_id = Column(UUID(as_uuid=True), ForeignKey("batches.id", ondelete="RESTRICT"), nullable=True, index=True)
    packaging_id = Column(UUID(as_uuid=True), ForeignKey("product_packagings.id", ondelete="SET NULL"), nullable=True)

    package_quantity = Column(Numeric(14, 4), nullable=False)
    quantity = Column(Numeric(14, 4), nullable=False)
    base_unit = Column(String(50), nullable=False)

    status = Column(String(50), nullable=False, default="completed", server_default="completed")  # pending, completed, cancelled, rejected
    reason = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)

    created_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    cancelled_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    posted_at = Column(DateTime(timezone=True), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)

    source_warehouse = relationship("Warehouse", foreign_keys=[source_warehouse_id], back_populates="transfers_from")
    destination_warehouse = relationship("Warehouse", foreign_keys=[destination_warehouse_id], back_populates="transfers_to")
    product = relationship("Product")
    batch = relationship("Batch")
    packaging = relationship("ProductPackaging")
    created_by = relationship("User", foreign_keys=[created_by_id])
    approved_by = relationship("User", foreign_keys=[approved_by_id])
    cancelled_by = relationship("User", foreign_keys=[cancelled_by_id])
    movements = relationship("StockMovement", back_populates="transfer")

    __table_args__ = (
        CheckConstraint("source_warehouse_id != destination_warehouse_id", name="chk_transfers_distinct_warehouses"),
        CheckConstraint("package_quantity > 0", name="chk_transfers_qty_positive"),
        CheckConstraint("quantity > 0", name="chk_transfers_base_qty_positive"),
        Index("uq_warehouse_transfers_number", "transfer_number", unique=True),
        Index("ix_warehouse_transfers_status", "status"),
        Index("ix_warehouse_transfers_created_at", "created_at"),
    )


class RepStockBalance(Base):
    __tablename__ = "rep_stock_balances"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rep_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    product_id = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    batch_id = Column(UUID(as_uuid=True), ForeignKey("batches.id", ondelete="RESTRICT"), nullable=True, index=True)

    quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    reserved_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    quarantine_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    damaged_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    base_unit = Column(String(50), nullable=False, default="unit", server_default="unit")
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    rep = relationship("User", foreign_keys=[rep_id])
    product = relationship("Product")
    batch = relationship("Batch")

    __table_args__ = (
        CheckConstraint("quantity >= 0", name="chk_rep_stock_balances_qty_non_negative"),
        CheckConstraint("reserved_quantity >= 0", name="chk_rep_stock_balances_res_non_negative"),
        CheckConstraint("quarantine_quantity >= 0", name="chk_rep_stock_balances_quar_non_negative"),
        CheckConstraint("damaged_quantity >= 0", name="chk_rep_stock_balances_dmg_non_negative"),
        CheckConstraint("quantity >= reserved_quantity", name="chk_rep_stock_balances_avail_non_negative"),
        CheckConstraint("quantity = trunc(quantity)", name="chk_rep_stock_balances_qty_integer"),
        CheckConstraint("reserved_quantity = trunc(reserved_quantity)", name="chk_rep_stock_balances_res_integer"),
        CheckConstraint("quarantine_quantity = trunc(quarantine_quantity)", name="chk_rep_stock_balances_quar_integer"),
        CheckConstraint("damaged_quantity = trunc(damaged_quantity)", name="chk_rep_stock_balances_dmg_integer"),
        Index("uq_rep_stock_balance_rep_prod_batch", "rep_id", "product_id", "batch_id", unique=True, postgresql_where=(batch_id.is_not(None))),
        Index("uq_rep_stock_balance_rep_prod_unbatched", "rep_id", "product_id", unique=True, postgresql_where=(batch_id.is_(None))),
    )


class RepStockDeduction(Base):
    """Immutable record of exact rep/product/batch quantities consumed by a rep-sourced sale invoice."""

    __tablename__ = "rep_stock_deductions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    invoice_id = Column(UUID(as_uuid=True), ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True, index=True)
    ocr_document_id = Column(UUID(as_uuid=True), ForeignKey("invoice_documents.id", ondelete="SET NULL"), nullable=True, index=True)
    rep_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    product_id = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    batch_id = Column(UUID(as_uuid=True), ForeignKey("batches.id", ondelete="RESTRICT"), nullable=True, index=True)

    quantity = Column(Numeric(14, 4), nullable=False)
    base_unit = Column(String(50), nullable=False, default="unit", server_default="unit")
    reference_number = Column(String(100), nullable=True, index=True)

    is_reversed = Column(Boolean, nullable=False, default=False, server_default="false")
    reversed_at = Column(DateTime(timezone=True), nullable=True)
    reversed_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reversal_reference = Column(String(100), nullable=True)

    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    rep = relationship("User", foreign_keys=[rep_id])
    product = relationship("Product")
    batch = relationship("Batch")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="chk_rep_stock_deductions_qty_positive"),
    )


class BumStockBalance(Base):
    """Stock balance held directly by a Business Unit Manager (data model only; mirrors RepStockBalance)."""

    __tablename__ = "bum_stock_balances"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    bum_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    product_id = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    batch_id = Column(UUID(as_uuid=True), ForeignKey("batches.id", ondelete="RESTRICT"), nullable=True, index=True)

    quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    reserved_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0.0000")
    base_unit = Column(String(50), nullable=False, default="unit", server_default="unit")
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    bum = relationship("User", foreign_keys=[bum_id])
    product = relationship("Product")
    batch = relationship("Batch")

    __table_args__ = (
        CheckConstraint("quantity >= 0", name="chk_bum_stock_balances_qty_non_negative"),
        CheckConstraint("reserved_quantity >= 0", name="chk_bum_stock_balances_res_non_negative"),
        CheckConstraint("quantity >= reserved_quantity", name="chk_bum_stock_balances_avail_non_negative"),
        CheckConstraint("quantity = trunc(quantity)", name="chk_bum_stock_balances_qty_integer"),
        CheckConstraint("reserved_quantity = trunc(reserved_quantity)", name="chk_bum_stock_balances_res_integer"),
        Index("uq_bum_stock_balance_bum_prod_batch", "bum_id", "product_id", "batch_id", unique=True, postgresql_where=(batch_id.is_not(None))),
        Index("uq_bum_stock_balance_bum_prod_unbatched", "bum_id", "product_id", unique=True, postgresql_where=(batch_id.is_(None))),
    )


class RepStockAllocation(Base):
    __tablename__ = "rep_stock_allocations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    allocation_number = Column(String(50), nullable=False)

    rep_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    allocated_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    source_warehouse_id = Column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False, index=True)
    product_id = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    batch_id = Column(UUID(as_uuid=True), ForeignKey("batches.id", ondelete="RESTRICT"), nullable=False, index=True)
    stock_movement_id = Column(UUID(as_uuid=True), ForeignKey("stock_movements.id", ondelete="RESTRICT"), nullable=False, index=True)

    quantity = Column(Numeric(14, 4), nullable=False)
    base_unit = Column(String(50), nullable=False, default="unit", server_default="unit")
    reason = Column(Text, nullable=False)
    notes = Column(Text, nullable=True)
    idempotency_key = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    rep = relationship("User", foreign_keys=[rep_id])
    allocated_by = relationship("User", foreign_keys=[allocated_by_id])
    source_warehouse = relationship("Warehouse", foreign_keys=[source_warehouse_id])
    product = relationship("Product")
    batch = relationship("Batch")
    stock_movement = relationship("StockMovement", foreign_keys=[stock_movement_id])

    __table_args__ = (
        CheckConstraint("quantity > 0", name="chk_rep_stock_alloc_qty_positive"),
        CheckConstraint("quantity = trunc(quantity)", name="chk_rep_stock_alloc_qty_integer"),
        Index("uq_rep_stock_alloc_number", "allocation_number", unique=True),
        Index("uq_rep_stock_alloc_idempotency", "idempotency_key", unique=True, postgresql_where=(idempotency_key.is_not(None))),
        Index("ix_rep_stock_alloc_created_at", "created_at"),
    )


class StockRelease(Base):
    """Immutable ledger of stock releases (warehouse -> BUM and BUM -> rep)."""

    __tablename__ = "stock_releases"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    release_number = Column(String(50), nullable=False)
    direction = Column(String(30), nullable=False)  # warehouse_to_bum, bum_to_rep

    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    from_party_type = Column(String(20), nullable=False)  # warehouse, bum
    from_warehouse_id = Column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=True, index=True)
    from_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True)
    to_party_type = Column(String(20), nullable=False)  # bum, rep
    to_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)

    product_id = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    batch_id = Column(UUID(as_uuid=True), ForeignKey("batches.id", ondelete="RESTRICT"), nullable=True, index=True)
    packaging_id = Column(UUID(as_uuid=True), ForeignKey("product_packagings.id", ondelete="SET NULL"), nullable=True)

    entered_quantity = Column(Numeric(14, 4), nullable=False)
    entered_unit = Column(String(50), nullable=False)
    quantity = Column(Numeric(14, 4), nullable=False)
    base_unit = Column(String(50), nullable=False, default="unit", server_default="unit")

    month = Column(String(7), nullable=False, index=True)  # YYYY-MM
    reference = Column(String(100), nullable=False)
    reason = Column(Text, nullable=False)
    notes = Column(Text, nullable=True)
    stock_movement_id = Column(UUID(as_uuid=True), ForeignKey("stock_movements.id", ondelete="RESTRICT"), nullable=True, index=True)
    idempotency_key = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    actor = relationship("User", foreign_keys=[actor_id])
    from_warehouse = relationship("Warehouse", foreign_keys=[from_warehouse_id])
    from_user = relationship("User", foreign_keys=[from_user_id])
    to_user = relationship("User", foreign_keys=[to_user_id])
    product = relationship("Product")
    batch = relationship("Batch")
    packaging = relationship("ProductPackaging")
    stock_movement = relationship("StockMovement", foreign_keys=[stock_movement_id])

    __table_args__ = (
        CheckConstraint("entered_quantity > 0", name="chk_stock_releases_entered_qty_positive"),
        CheckConstraint("quantity > 0", name="chk_stock_releases_qty_positive"),
        CheckConstraint("quantity = trunc(quantity)", name="chk_stock_releases_qty_integer"),
        CheckConstraint("direction IN ('warehouse_to_bum', 'bum_to_rep')", name="chk_stock_releases_direction"),
        Index("uq_stock_releases_number", "release_number", unique=True),
        Index("uq_stock_releases_idempotency", "idempotency_key", unique=True, postgresql_where=(idempotency_key.is_not(None))),
        Index("ix_stock_releases_created_at", "created_at"),
    )
