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
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


# ─── Distributor / Stockist ───────────────────────────────────────────────────

class Distributor(Base):
    """
    Commercial distributor or stockist entity through which products are distributed
    to downstream pharmacies, hospitals, and clinics.
    Independent of Navigen company warehouses.
    """
    __tablename__ = "distributors"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = Column(String(50), nullable=False)
    name = Column(String(255), nullable=False)
    name_ar = Column(String(255), nullable=True)

    contact_name = Column(String(255), nullable=True)
    phone = Column(String(50), nullable=True)
    email = Column(String(255), nullable=True)

    address = Column(Text, nullable=True)
    address_ar = Column(Text, nullable=True)
    governorate = Column(String(100), nullable=True)
    governorate_ar = Column(String(100), nullable=True)

    territory_id = Column(
        UUID(as_uuid=True),
        ForeignKey("territories.id", ondelete="SET NULL"),
        nullable=True,
    )
    grace_period_days = Column(Integer, nullable=False, default=30, server_default="30")
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")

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
    updated_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    # Relationships
    territory = relationship("Territory")
    warehouses = relationship("DistributorWarehouse", back_populates="distributor", cascade="all, delete-orphan")
    transactions = relationship("SellOutTransaction", back_populates="distributor")

    __table_args__ = (
        CheckConstraint("grace_period_days >= 0", name="chk_distributors_grace_period_nonneg"),
        Index("uq_distributors_code", "code", unique=True),
        Index("ix_distributors_is_active", "is_active"),
        Index("ix_distributors_governorate", "governorate"),
        Index("ix_distributors_territory_id", "territory_id"),
    )


# ─── External Distributor Warehouse / Branch ──────────────────────────────────

class DistributorWarehouse(Base):
    """
    External warehouse, branch, or depot operated by a distributor.
    Physically distinct from Navigen's internal company warehouses.
    """
    __tablename__ = "distributor_warehouses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    distributor_id = Column(
        UUID(as_uuid=True),
        ForeignKey("distributors.id", ondelete="CASCADE"),
        nullable=False,
    )
    code = Column(String(50), nullable=False)
    name = Column(String(255), nullable=False)
    name_ar = Column(String(255), nullable=True)

    address = Column(Text, nullable=True)
    address_ar = Column(Text, nullable=True)
    governorate = Column(String(100), nullable=True)
    governorate_ar = Column(String(100), nullable=True)

    territory_id = Column(
        UUID(as_uuid=True),
        ForeignKey("territories.id", ondelete="SET NULL"),
        nullable=True,
    )
    grace_period_days = Column(Integer, nullable=False, default=30, server_default="30")
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")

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
    distributor = relationship("Distributor", back_populates="warehouses")
    territory = relationship("Territory")
    transactions = relationship("SellOutTransaction", back_populates="distributor_warehouse")

    __table_args__ = (
        Index("uq_distributor_warehouses_dist_code", "distributor_id", "code", unique=True),
        Index("ix_distributor_warehouses_is_active", "is_active"),
        Index("ix_distributor_warehouses_territory_id", "territory_id"),
    )


# ─── Sell-out Transactions ────────────────────────────────────────────────────

class SellOutTransaction(Base):
    """
    Header record of a secondary sale (or return) event from a distributor's warehouse
    to downstream healthcare facilities or commercial customers.
    """
    __tablename__ = "sell_out_transactions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    transaction_code = Column(String(50), nullable=False)

    distributor_id = Column(
        UUID(as_uuid=True),
        ForeignKey("distributors.id", ondelete="RESTRICT"),
        nullable=False,
    )
    distributor_warehouse_id = Column(
        UUID(as_uuid=True),
        ForeignKey("distributor_warehouses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    rep_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    territory_id = Column(
        UUID(as_uuid=True),
        ForeignKey("territories.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Optional downstream customer link (HCO or free-text outlet name)
    hco_id = Column(
        UUID(as_uuid=True),
        ForeignKey("hcos.id", ondelete="SET NULL"),
        nullable=True,
    )
    outlet_name = Column(String(255), nullable=True)

    sale_date = Column(Date, nullable=False)
    reporting_date = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    reporting_month = Column(String(7), nullable=False)  # "YYYY-MM"

    transaction_type = Column(String(20), nullable=False, default="sale", server_default="sale")  # "sale" | "return"
    reference_number = Column(String(100), nullable=True)  # Distributor invoice/delivery note #
    notes = Column(Text, nullable=True)
    source_type = Column(String(50), nullable=False, default="manual", server_default="manual")

    idempotency_key = Column(String(100), nullable=True)

    created_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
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

    # Relationships
    distributor = relationship("Distributor", back_populates="transactions")
    distributor_warehouse = relationship("DistributorWarehouse", back_populates="transactions")
    rep = relationship("User", foreign_keys=[rep_id])
    territory = relationship("Territory")
    hco = relationship("HCO")
    created_by = relationship("User", foreign_keys=[created_by_id])
    updated_by = relationship("User", foreign_keys=[updated_by_id])
    lines = relationship("SellOutLine", back_populates="transaction", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint(
            "transaction_type IN ('sale', 'return')",
            name="chk_sell_out_txn_type_valid",
        ),
        Index("uq_sell_out_transactions_code", "transaction_code", unique=True),
        Index("ix_sell_out_transactions_distributor_id", "distributor_id"),
        Index("ix_sell_out_transactions_warehouse_id", "distributor_warehouse_id"),
        Index("ix_sell_out_transactions_rep_id", "rep_id"),
        Index("ix_sell_out_transactions_sale_date", "sale_date"),
        Index("ix_sell_out_transactions_reporting_month", "reporting_month"),
        Index("ix_sell_out_transactions_type", "transaction_type"),
        Index(
            "uq_sell_out_transactions_idempotency",
            "idempotency_key",
            unique=True,
            postgresql_where=(Column("idempotency_key").is_not(None)),
        ),
    )


# ─── Sell-out Line Items ──────────────────────────────────────────────────────

class SellOutLine(Base):
    """
    Individual product line item of a sell-out or return transaction.
    Stores entered package quantities alongside normalized base units.
    Monetary value is recorded in EGP when known (nullable).
    """
    __tablename__ = "sell_out_lines"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    transaction_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sell_out_transactions.id", ondelete="CASCADE"),
        nullable=False,
    )
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    packaging_id = Column(
        UUID(as_uuid=True),
        ForeignKey("product_packagings.id", ondelete="SET NULL"),
        nullable=True,
    )

    package_quantity = Column(Numeric(14, 4), nullable=False)
    quantity = Column(Numeric(14, 4), nullable=False)  # Normalized base units
    base_unit = Column(String(50), nullable=False, default="unit")

    unit_price = Column(Numeric(14, 4), nullable=True)  # Actual selling price per unit in EGP, if known
    total_value_egp = Column(Numeric(14, 4), nullable=True)  # Actual total sales value in EGP (NULLABLE)

    # Link for return lines pointing to original sale line
    original_line_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sell_out_lines.id", ondelete="SET NULL"),
        nullable=True,
    )
    # Cumulative returned quantity tracked against this sale line to prevent excessive returns
    returned_quantity = Column(Numeric(14, 4), nullable=False, default=Decimal("0.0000"), server_default="0")

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    transaction = relationship("SellOutTransaction", back_populates="lines")
    product = relationship("Product")
    packaging = relationship("ProductPackaging")
    original_line = relationship("SellOutLine", remote_side=[id], foreign_keys=[original_line_id])

    __table_args__ = (
        CheckConstraint("package_quantity > 0", name="chk_sell_out_lines_pkg_qty_positive"),
        CheckConstraint("quantity > 0", name="chk_sell_out_lines_qty_positive"),
        CheckConstraint(
            "total_value_egp IS NULL OR total_value_egp >= 0",
            name="chk_sell_out_lines_val_non_negative",
        ),
        CheckConstraint("returned_quantity >= 0", name="chk_sell_out_lines_returned_qty_non_negative"),
        Index("ix_sell_out_lines_transaction_id", "transaction_id"),
        Index("ix_sell_out_lines_product_id", "product_id"),
        Index("ix_sell_out_lines_original_line_id", "original_line_id"),
    )
