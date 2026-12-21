import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class Budget(Base):
    __tablename__ = "budgets"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(Text, nullable=False)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    scope_type = Column(Text, nullable=False)  # company|bum|territory|rep
    scope_id = Column(Text, nullable=True)
    parent_budget_id = Column(UUID(as_uuid=True), ForeignKey("budgets.id", ondelete="SET NULL"), nullable=True, index=True)
    category = Column(Text, nullable=False)
    amount_allocated = Column(Numeric(14, 2), nullable=False)
    currency = Column(Text, nullable=False, default="EGP")
    notes = Column(Text, nullable=True)
    status = Column(Text, nullable=False, default="active", index=True)  # draft|active|closed
    created_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    expenses = relationship("BudgetExpense", back_populates="budget", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("scope_type IN ('company', 'bum', 'territory', 'rep')", name="chk_budget_scope_type"),
        CheckConstraint("status IN ('draft', 'active', 'closed')", name="chk_budget_status"),
        CheckConstraint("amount_allocated >= 0", name="chk_budget_amount_positive"),
        CheckConstraint("period_end >= period_start", name="chk_budget_period"),
        Index("ix_budgets_scope_cat_status", "scope_type", "scope_id", "category", "status"),
    )


class BudgetExpense(Base):
    __tablename__ = "budget_expenses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    budget_id = Column(UUID(as_uuid=True), ForeignKey("budgets.id", ondelete="RESTRICT"), nullable=False, index=True)
    amount = Column(Numeric(14, 2), nullable=False)
    expense_date = Column(Date, nullable=False, index=True)
    category = Column(Text, nullable=False)
    description = Column(Text, nullable=False)
    reference_type = Column(Text, nullable=True)  # visit|sample|other
    reference_id = Column(Text, nullable=True)
    created_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    status = Column(Text, nullable=False, default="posted", index=True)  # posted|voided
    void_reason = Column(Text, nullable=True)
    voided_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    voided_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    budget = relationship("Budget", back_populates="expenses")
    created_by = relationship("User", foreign_keys=[created_by_id])

    __table_args__ = (
        CheckConstraint("amount > 0", name="chk_budget_expense_amount_positive"),
        CheckConstraint("status IN ('posted', 'voided')", name="chk_budget_expense_status"),
    )


class BudgetAllocation(Base):
    __tablename__ = "budget_allocations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    action_type = Column(Text, nullable=False)  # allocate|reallocate
    source_budget_id = Column(UUID(as_uuid=True), ForeignKey("budgets.id", ondelete="SET NULL"), nullable=True)
    target_budget_id = Column(UUID(as_uuid=True), ForeignKey("budgets.id", ondelete="SET NULL"), nullable=True)
    source_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    recipient_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    amount = Column(Numeric(14, 2), nullable=False)
    notes = Column(Text, nullable=True)
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    source_budget = relationship("Budget", foreign_keys=[source_budget_id])
    target_budget = relationship("Budget", foreign_keys=[target_budget_id])
    source_user = relationship("User", foreign_keys=[source_user_id])
    recipient_user = relationship("User", foreign_keys=[recipient_user_id])
    actor = relationship("User", foreign_keys=[actor_id])

    __table_args__ = (
        CheckConstraint("action_type IN ('allocate', 'reallocate')", name="chk_budget_alloc_action_type"),
        CheckConstraint("amount > 0", name="chk_budget_alloc_amount_positive"),
    )
