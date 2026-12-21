import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class VisitPlan(Base):
    __tablename__ = "visit_plans"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rep_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    title = Column(Text, nullable=True)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    status = Column(Text, nullable=False, default="draft", index=True)  # draft|pending|approved|rejected|cancelled
    notes = Column(Text, nullable=True)
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    reviewed_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    rejection_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    rep = relationship("User", foreign_keys=[rep_id])
    reviewed_by = relationship("User", foreign_keys=[reviewed_by_id])
    items = relationship("VisitPlanItem", back_populates="plan", cascade="all, delete-orphan", order_by="VisitPlanItem.planned_date")

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'pending', 'approved', 'rejected', 'cancelled')",
            name="chk_visit_plan_status",
        ),
        CheckConstraint("period_end >= period_start", name="chk_visit_plan_period"),
        Index("ix_visit_plans_rep_period", "rep_id", "period_start", "period_end"),
    )


class VisitPlanItem(Base):
    __tablename__ = "visit_plan_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    plan_id = Column(UUID(as_uuid=True), ForeignKey("visit_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    hcp_id = Column(UUID(as_uuid=True), ForeignKey("hcps.id", ondelete="RESTRICT"), nullable=False, index=True)
    hco_id = Column(UUID(as_uuid=True), ForeignKey("hcos.id", ondelete="SET NULL"), nullable=True, index=True)
    planned_date = Column(Date, nullable=False, index=True)
    planned_time = Column(Time, nullable=True)
    objective = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    status = Column(Text, nullable=False, default="planned", index=True)  # planned|completed|cancelled|not_visited|rescheduled
    visit_id = Column(UUID(as_uuid=True), ForeignKey("visits.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    plan = relationship("VisitPlan", back_populates="items")
    hcp = relationship("HCP", foreign_keys=[hcp_id])
    hco = relationship("HCO", foreign_keys=[hco_id])

    __table_args__ = (
        CheckConstraint(
            "status IN ('planned', 'completed', 'cancelled', 'not_visited', 'rescheduled')",
            name="chk_visit_plan_item_status",
        ),
        UniqueConstraint("plan_id", "hcp_id", "planned_date", name="uq_visit_plan_item_hcp_date"),
    )
