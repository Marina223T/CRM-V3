"""
Phase 2D — Visit & Doctor Samples models.
"""
import uuid
from datetime import datetime, timezone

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
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class Visit(Base):
    """
    Represents a field-force visit to an HCP or HCO.
    Status flow:  scheduled → completed | cancelled
    """
    __tablename__ = "visits"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Visit reference code, e.g. V-0001
    visit_code = Column(String(50), nullable=False)

    # HCP being visited (required)
    hcp_id = Column(
        UUID(as_uuid=True),
        ForeignKey("hcps.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # Optional HCO context
    hco_id = Column(
        UUID(as_uuid=True),
        ForeignKey("hcos.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Representative who conducted the visit
    rep_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # Planned timing
    planned_date = Column(DateTime(timezone=True), nullable=False)
    visit_date = Column(Date, nullable=True, index=True)
    plan_item_id = Column(UUID(as_uuid=True), ForeignKey("visit_plan_items.id", ondelete="SET NULL"), nullable=True, index=True)
    is_unplanned = Column(Boolean, nullable=False, default=True, server_default="true")
    # Actual completion time
    actual_date = Column(DateTime(timezone=True), nullable=True)
    next_visit_date = Column(DateTime(timezone=True), nullable=True)

    # Status:  scheduled / completed / cancelled
    status = Column(String(50), nullable=False, default="scheduled", server_default="scheduled")

    # Purpose / detail text
    purpose = Column(Text, nullable=True)

    # Physician reaction after the visit
    reaction = Column(String(50), nullable=True)   # interested / neutral / not_interested
    reaction_notes = Column(Text, nullable=True)

    # Notes and outcome
    notes = Column(Text, nullable=True)
    outcome = Column(Text, nullable=True)

    # GPS verification
    gps_verified = Column(Boolean, nullable=False, default=False, server_default="false")
    captured_latitude = Column(Numeric(10, 7), nullable=True)
    captured_longitude = Column(Numeric(10, 7), nullable=True)
    captured_accuracy = Column(Numeric(8, 2), nullable=True)
    gps_captured_at = Column(DateTime(timezone=True), nullable=True)
    server_received_at = Column(DateTime(timezone=True), nullable=True)
    gps_is_mock = Column(Boolean, nullable=True)
    gps_distance_m = Column(Numeric(10, 2), nullable=True)
    gps_verdict = Column(String(20), nullable=False, default="unverifiable", server_default="unverifiable")
    gps_flags = Column(JSONB, nullable=False, default=list, server_default="[]")
    location_status = Column(String(100), nullable=True)

    # Double / joint visit support
    is_double_visit = Column(Boolean, nullable=False, default=False, server_default="false")
    joint_rep_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    joint_visit_status = Column(String(50), nullable=True)   # Pending / Accepted / Rejected

    # Presentation image stored externally; we keep a reference key
    presentation_image_key = Column(String(255), nullable=True)

    # Total samples given in this visit (denormalized for quick display)
    samples_quantity = Column(Numeric(14, 4), nullable=False, default=0, server_default="0")

    # Cancellation
    cancellation_reason = Column(Text, nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    cancelled_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Not Visited tracking (planned visits only)
    not_visited_reason = Column(Text, nullable=True)
    not_visited_at = Column(DateTime(timezone=True), nullable=True)
    not_visited_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Reschedule tracking
    original_planned_date = Column(DateTime(timezone=True), nullable=True)
    rescheduled_to_date = Column(DateTime(timezone=True), nullable=True)
    rescheduled_at = Column(DateTime(timezone=True), nullable=True)
    rescheduled_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reschedule_reason = Column(Text, nullable=True)
    reschedule_history = Column(JSONB, nullable=False, default=list, server_default="[]")

    # Admin doctor visit cap override metadata
    cap_override_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    cap_override_at = Column(DateTime(timezone=True), nullable=True)
    cap_override_reason = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    hcp = relationship("HCP")
    hco = relationship("HCO")
    rep = relationship("User", foreign_keys=[rep_id])
    cap_override_by = relationship("User", foreign_keys=[cap_override_by_id])
    joint_rep = relationship("User", foreign_keys=[joint_rep_id])
    cancelled_by = relationship("User", foreign_keys=[cancelled_by_id])
    products = relationship("VisitProduct", back_populates="visit", cascade="all, delete-orphan")
    sample_transactions = relationship("SampleTransaction", back_populates="visit")

    __table_args__ = (
        CheckConstraint(
            "status IN ('scheduled', 'completed', 'cancelled', 'not_visited', 'rescheduled')",
            name="chk_visits_status_valid",
        ),
        CheckConstraint("samples_quantity >= 0", name="chk_visits_samples_non_negative"),
        Index("uq_visits_visit_code", "visit_code", unique=True),
        Index("ix_visits_hcp_id", "hcp_id"),
        Index("ix_visits_rep_id", "rep_id"),
        Index("ix_visits_planned_date", "planned_date"),
        Index("ix_visits_status", "status"),
        Index("ix_visits_created_at", "created_at"),
    )


class VisitProduct(Base):
    """Products presented during a visit (many-to-many via association)."""
    __tablename__ = "visit_products"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    visit_id = Column(
        UUID(as_uuid=True),
        ForeignKey("visits.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    # Representative's reaction to this specific product during the visit
    reaction = Column(String(50), nullable=True)   # interested / neutral / not_interested

    visit = relationship("Visit", back_populates="products")
    product = relationship("Product")

    __table_args__ = (
        Index("uq_visit_products_visit_product", "visit_id", "product_id", unique=True),
    )


class SampleTransaction(Base):
    """
    Immutable record of a sample distribution event.
    Every transaction corresponds to exactly one stock issue movement
    via InventoryService.  The two records are created in the same DB
    transaction so they cannot diverge.
    """
    __tablename__ = "sample_transactions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Reference code, e.g. SMP-0001
    transaction_code = Column(String(50), nullable=False)

    # Recipient HCP
    hcp_id = Column(
        UUID(as_uuid=True),
        ForeignKey("hcps.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # Product distributed
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # Batch traceability (required when product has batch tracking)
    batch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    # Optional source warehouse reference (samples are deducted from RepStockBalance)
    warehouse_id = Column(
        UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    # Issuing rep / employee
    issued_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # Optional visit link
    visit_id = Column(
        UUID(as_uuid=True),
        ForeignKey("visits.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Packaging unit used for entry
    packaging_id = Column(
        UUID(as_uuid=True),
        ForeignKey("product_packagings.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Quantity in packaging units as entered by user
    package_quantity = Column(Numeric(14, 4), nullable=False)
    # Normalized base-unit quantity (what actually hits inventory)
    quantity = Column(Numeric(14, 4), nullable=False)
    base_unit = Column(String(50), nullable=False, default="unit")

    # Linked stock movement (the issue movement created by InventoryService)
    stock_movement_id = Column(
        UUID(as_uuid=True),
        ForeignKey("stock_movements.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    # Reversal tracking
    is_reversed = Column(Boolean, nullable=False, default=False, server_default="false")
    reversal_transaction_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sample_transactions.id", ondelete="SET NULL"),
        nullable=True,
    )
    reversed_transaction_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sample_transactions.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Quota policy snapshot
    quota_policy_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sample_quota_policies.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    notes = Column(Text, nullable=True)
    # Idempotency key to prevent duplicate submissions
    idempotency_key = Column(String(100), nullable=True)

    transaction_date = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    # Relationships
    hcp = relationship("HCP")
    product = relationship("Product")
    batch = relationship("Batch")
    warehouse = relationship("Warehouse")
    issued_by = relationship("User", foreign_keys=[issued_by_id])
    visit = relationship("Visit", back_populates="sample_transactions")
    packaging = relationship("ProductPackaging")
    stock_movement = relationship("StockMovement")
    quota_policy = relationship("SampleQuotaPolicy", back_populates="transactions")

    __table_args__ = (
        CheckConstraint("package_quantity > 0", name="chk_sample_txn_pkg_qty_positive"),
        CheckConstraint("quantity > 0", name="chk_sample_txn_qty_positive"),
        Index("uq_sample_transactions_code", "transaction_code", unique=True),
        Index(
            "uq_sample_transactions_idempotency",
            "idempotency_key",
            unique=True,
            postgresql_where=(Column("idempotency_key").is_not(None)),
        ),
        Index("ix_sample_transactions_hcp_id", "hcp_id"),
        Index("ix_sample_transactions_product_id", "product_id"),
        Index("ix_sample_transactions_date", "transaction_date"),
        Index("ix_sample_transactions_is_reversed", "is_reversed"),
    )


class SampleQuotaPolicy(Base):
    """
    Configurable quota policy: how many units of a product an HCP can receive
    within a defined period.  Derived consumption is calculated from actual
    SampleTransaction records — never stored as a mutable remaining counter.
    """
    __tablename__ = "sample_quota_policies"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Scope
    hcp_id = Column(
        UUID(as_uuid=True),
        ForeignKey("hcps.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # Quantity limit per period
    allowed_quantity = Column(Numeric(14, 4), nullable=False)
    base_unit = Column(String(50), nullable=False, default="unit")

    # Period definition
    # period_type: monthly | quarterly | semiannual | annual | custom
    period_type = Column(String(50), nullable=False, default="monthly")
    # For custom period_type or as a fixed window
    period_start = Column(DateTime(timezone=True), nullable=False)
    period_end = Column(DateTime(timezone=True), nullable=True)   # NULL = open-ended

    status = Column(String(50), nullable=False, default="active", server_default="active")  # active / inactive / draft
    version = Column(Numeric(6, 0), nullable=False, default=1, server_default="1")

    notes = Column(Text, nullable=True)

    created_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    hcp = relationship("HCP")
    product = relationship("Product")
    created_by = relationship("User", foreign_keys=[created_by_id])
    transactions = relationship("SampleTransaction", back_populates="quota_policy")

    __table_args__ = (
        CheckConstraint("allowed_quantity > 0", name="chk_quota_policy_qty_positive"),
        CheckConstraint(
            "status IN ('active', 'inactive', 'draft')",
            name="chk_quota_policy_status_valid",
        ),
        CheckConstraint(
            "period_type IN ('monthly', 'quarterly', 'semiannual', 'annual', 'custom')",
            name="chk_quota_policy_period_type_valid",
        ),
        Index("ix_quota_policies_hcp_product", "hcp_id", "product_id"),
        Index("ix_quota_policies_status", "status"),
        Index("ix_quota_policies_period_start", "period_start"),
    )


class SampleQuotaOverride(Base):
    """
    Admin-approved exception allowing a sample distribution to exceed
    the standard quota policy.
    """
    __tablename__ = "sample_quota_overrides"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Linked quota policy
    quota_policy_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sample_quota_policies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    # Linked sample transaction (the one that required the override)
    sample_transaction_id = Column(
        UUID(as_uuid=True),
        ForeignKey("sample_transactions.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    # Excess amount approved
    approved_excess_quantity = Column(Numeric(14, 4), nullable=False)

    # Status: pending / approved / rejected / consumed / expired / cancelled
    status = Column(String(50), nullable=False, default="pending", server_default="pending")

    reason = Column(Text, nullable=False)
    admin_notes = Column(Text, nullable=True)

    requested_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reviewed_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    quota_policy = relationship("SampleQuotaPolicy")
    requested_by = relationship("User", foreign_keys=[requested_by_id])
    reviewed_by = relationship("User", foreign_keys=[reviewed_by_id])

    __table_args__ = (
        CheckConstraint("approved_excess_quantity > 0", name="chk_quota_override_qty_positive"),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'consumed', 'expired', 'cancelled')",
            name="chk_quota_override_status_valid",
        ),
        Index("ix_quota_overrides_status", "status"),
        Index("ix_quota_overrides_created_at", "created_at"),
    )
