"""
Additive models for:
- Per-employee leave (vacations)
- Monthly field days per employee + change history log
- Company default & per-user daily visit rate settings
- Per-customer-class doctor visit cap policies
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class EmployeeLeave(Base):
    __tablename__ = "employee_leaves"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    start_date = Column(Date, nullable=False, index=True)
    end_date = Column(Date, nullable=False, index=True)
    reason = Column(Text, nullable=True)
    status = Column(
        String(24),
        nullable=False,
        default="approved",
        server_default="approved",
        index=True,
    )  # active (legacy) | approved | pending | rejected | cancelled
    created_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    decided_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decided_at = Column(DateTime(timezone=True), nullable=True)
    decision_comment = Column(Text, nullable=True)
    cancelled_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    cancelled_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", foreign_keys=[user_id])
    created_by = relationship("User", foreign_keys=[created_by_id])
    decided_by = relationship("User", foreign_keys=[decided_by_id])
    cancelled_by = relationship("User", foreign_keys=[cancelled_by_id])

    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="chk_employee_leave_dates"),
        CheckConstraint(
            "status IN ('active', 'approved', 'pending', 'rejected', 'cancelled')",
            name="chk_employee_leave_status",
        ),
        Index("ix_employee_leaves_user_dates", "user_id", "start_date", "end_date"),
    )


class EmployeeMonthlyFieldDays(Base):
    __tablename__ = "employee_monthly_field_days"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    year = Column(Integer, nullable=False)
    month = Column(Integer, nullable=False)
    field_days = Column(Integer, nullable=False)
    set_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    set_at = Column(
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

    user = relationship("User", foreign_keys=[user_id])
    set_by = relationship("User", foreign_keys=[set_by_id])

    __table_args__ = (
        UniqueConstraint("user_id", "year", "month", name="uq_emp_monthly_field_days_user_ym"),
        CheckConstraint("month >= 1 AND month <= 12", name="chk_emp_monthly_field_days_month"),
        CheckConstraint("field_days >= 0", name="chk_emp_monthly_field_days_non_neg"),
    )


class EmployeeMonthlyFieldDaysLog(Base):
    __tablename__ = "employee_monthly_field_days_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    record_id = Column(
        UUID(as_uuid=True),
        ForeignKey("employee_monthly_field_days.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    year = Column(Integer, nullable=False)
    month = Column(Integer, nullable=False)
    previous_field_days = Column(Integer, nullable=True)
    new_field_days = Column(Integer, nullable=False)
    changed_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    changed_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    changed_by = relationship("User", foreign_keys=[changed_by_id])


class VisitRateConfig(Base):
    """
    Daily visit rate setting:
    - user_id IS NULL => company default
    - user_id IS NOT NULL => per-user override
    """

    __tablename__ = "visit_rate_configs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        unique=True,
    )
    daily_rate = Column(Integer, nullable=False)
    updated_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    user = relationship("User", foreign_keys=[user_id])
    updated_by = relationship("User", foreign_keys=[updated_by_id])

    __table_args__ = (
        CheckConstraint("daily_rate >= 0", name="chk_visit_rate_non_neg"),
    )


class DoctorVisitCapPolicy(Base):
    """
    Persisted per-customer-class visit cap policy:
    target_visits allowed per period_months calendar months.
    """

    __tablename__ = "doctor_visit_cap_policies"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    customer_class = Column(String(32), nullable=False, unique=True)
    target_visits = Column(Integer, nullable=False)
    period_months = Column(Integer, nullable=False)
    updated_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    updated_by = relationship("User", foreign_keys=[updated_by_id])

    __table_args__ = (
        CheckConstraint("target_visits > 0", name="chk_doc_visit_cap_target_pos"),
        CheckConstraint("period_months > 0", name="chk_doc_visit_cap_period_pos"),
    )
