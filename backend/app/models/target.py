"""
Phase 2I — Targets & Performance Management Models
"""
from __future__ import annotations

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


class Target(Base):
    """
    A performance target assigned to a scope (rep, territory, BU, etc.)
    for a specific dimension (sales value, quantity, visits, …) and period.
    """

    __tablename__ = "targets"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Human-readable labels (bilingual)
    name = Column(Text, nullable=False)
    name_ar = Column(Text, nullable=True)

    # What is being measured
    # sales_value | sales_quantity | sellout_quantity | visit_count | sample_quantity | collection_value
    target_type = Column(String(50), nullable=False)

    # Organisational scope level
    # company | business_unit | territory | flm_team | rep | distributor
    scope_type = Column(String(50), nullable=False)

    # UUID of the scoped entity (NULL = company-wide)
    # For business_unit scope this stores a text BU name cast to text, stored here as text
    scope_id = Column(Text, nullable=True)

    # Optional product filter (NULL = all products)
    product_id = Column(
        UUID(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Period type: monthly | quarterly | yearly | custom
    period_type = Column(String(20), nullable=False)
    period_start = Column(DateTime(timezone=True), nullable=False)
    period_end = Column(DateTime(timezone=True), nullable=False)

    # The numeric target value (units depend on target_type)
    target_value = Column(Numeric(18, 4), nullable=False)
    unit_price = Column(Numeric(14, 4), nullable=True)
    target_monetary_value = Column(Numeric(18, 2), nullable=True)
    parent_target_id = Column(
        UUID(as_uuid=True),
        ForeignKey("targets.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # active | inactive | archived
    status = Column(String(20), nullable=False, default="active", server_default="active")

    notes = Column(Text, nullable=True)

    # Audit
    created_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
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
    product = relationship("Product", foreign_keys=[product_id], lazy="selectin")
    created_by = relationship("User", foreign_keys=[created_by_id], lazy="selectin")
    updated_by = relationship("User", foreign_keys=[updated_by_id], lazy="selectin")
    audit_logs = relationship(
        "TargetAuditLog",
        back_populates="target",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )

    __table_args__ = (
        CheckConstraint("target_value > 0", name="chk_target_value_positive"),
        CheckConstraint("period_end > period_start", name="chk_target_period_valid"),
        CheckConstraint(
            "target_type IN ('sales_value','sales_quantity','sellout_quantity','visit_count','sample_quantity','collection_value')",
            name="chk_target_type_valid",
        ),
        CheckConstraint(
            "scope_type IN ('company','bum','territory','flm_team','rep','distributor')",
            name="chk_target_scope_type_valid",
        ),
        CheckConstraint(
            "period_type IN ('monthly','quarterly','yearly','custom')",
            name="chk_target_period_type_valid",
        ),
        CheckConstraint(
            "status IN ('active','inactive','archived')",
            name="chk_target_status_valid",
        ),
        Index("ix_targets_target_type", "target_type"),
        Index("ix_targets_scope_type", "scope_type"),
        Index("ix_targets_scope_id", "scope_id"),
        Index("ix_targets_period_start", "period_start"),
        Index("ix_targets_period_end", "period_end"),
        Index("ix_targets_status", "status"),
        Index("ix_targets_product_id", "product_id"),
        Index("ix_targets_created_by_id", "created_by_id"),
    )


class TargetAuditLog(Base):
    """Immutable audit trail for every change made to a Target record."""

    __tablename__ = "target_audit_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    target_id = Column(
        UUID(as_uuid=True),
        ForeignKey("targets.id", ondelete="CASCADE"),
        nullable=False,
    )
    # created | updated | activated | deactivated | archived | reassigned
    action = Column(String(50), nullable=False)
    actor_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    old_value = Column(JSONB, nullable=True)
    new_value = Column(JSONB, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    target = relationship("Target", back_populates="audit_logs")
    actor = relationship("User", foreign_keys=[actor_id], lazy="selectin")

    __table_args__ = (
        Index("ix_target_audit_logs_target_id", "target_id"),
        Index("ix_target_audit_logs_actor_id", "actor_id"),
        Index("ix_target_audit_logs_created_at", "created_at"),
    )


class TargetManualAchievement(Base):
    """Manual target achievement submissions requiring manager/Admin approval."""

    __tablename__ = "target_manual_achievements"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    target_id = Column(
        UUID(as_uuid=True),
        ForeignKey("targets.id", ondelete="CASCADE"),
        nullable=False,
    )
    submitted_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    amount = Column(Numeric(14, 2), nullable=False)
    achievement_date = Column(Date, nullable=False)
    description = Column(Text, nullable=False)
    invoice_reference = Column(String(100), nullable=True)
    evidence_filename = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="pending")
    approved_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision_comment = Column(Text, nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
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

    target = relationship("Target", foreign_keys=[target_id])
    submitter = relationship("User", foreign_keys=[submitted_by_id], lazy="selectin")
    approver = relationship("User", foreign_keys=[approved_by_id], lazy="selectin")

    __table_args__ = (
        CheckConstraint("amount > 0", name="chk_tma_amount_positive"),
        CheckConstraint("status IN ('pending', 'approved', 'rejected', 'reversed')", name="chk_tma_status_valid"),
        Index("ix_tma_target_id", "target_id"),
        Index("ix_tma_submitted_by_id", "submitted_by_id"),
        Index("ix_tma_status", "status"),
        Index("ix_tma_achievement_date", "achievement_date"),
    )
