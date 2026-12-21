import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class BusinessPlanConfig(Base):
    """
    Company-wide Business Plan working-day & daily report deadline configuration.
    `working_days` uses Python weekday integers (0=Monday .. 6=Sunday).
    Default Egypt pharma working week: Sunday (6), Monday (0), Tuesday (1), Wednesday (2), Thursday (3).
    """

    __tablename__ = "business_plan_configs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    working_days = Column(ARRAY(Integer), nullable=False, default=lambda: [6, 0, 1, 2, 3])
    daily_report_deadline_time = Column(String(5), nullable=False, default="18:00")
    timezone_name = Column(String(64), nullable=False, default="Africa/Cairo")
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


class BusinessPlanHoliday(Base):
    __tablename__ = "business_plan_holidays"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    holiday_date = Column(Date, nullable=False, index=True)
    name = Column(Text, nullable=False)
    name_ar = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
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

    __table_args__ = (
        UniqueConstraint("holiday_date", name="uq_business_plan_holidays_date"),
    )


class DailyReport(Base):
    __tablename__ = "daily_reports"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rep_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    report_date = Column(Date, nullable=False, index=True)
    status = Column(
        String(32),
        nullable=False,
        default="submitted",
        server_default="submitted",
        index=True,
    )  # draft | submitted | approved | rejected
    version = Column(Integer, nullable=False, default=1, server_default="1")
    is_late = Column(Boolean, nullable=False, default=False, server_default="false")
    submitted_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    resubmitted_at = Column(DateTime(timezone=True), nullable=True)
    summary_notes = Column(Text, nullable=True)

    planned_visits_count = Column(Integer, nullable=False, default=0, server_default="0")
    unplanned_visits_count = Column(Integer, nullable=False, default=0, server_default="0")
    total_visits_count = Column(Integer, nullable=False, default=0, server_default="0")

    reviewed_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    rejection_reason = Column(Text, nullable=True)

    admin_corrected_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    admin_corrected_at = Column(DateTime(timezone=True), nullable=True)
    admin_correction_reason = Column(Text, nullable=True)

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

    rep = relationship("User", foreign_keys=[rep_id])
    reviewer = relationship("User", foreign_keys=[reviewed_by_id])
    admin_corrector = relationship("User", foreign_keys=[admin_corrected_by_id])
    history = relationship(
        "DailyReportHistory",
        back_populates="report",
        cascade="all, delete-orphan",
        order_by="DailyReportHistory.created_at.desc()",
    )

    __table_args__ = (
        UniqueConstraint("rep_id", "report_date", name="uq_daily_report_rep_date"),
        CheckConstraint(
            "status IN ('draft', 'submitted', 'approved', 'rejected')",
            name="chk_daily_report_status",
        ),
    )


class DailyReportHistory(Base):
    __tablename__ = "daily_report_history"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    report_id = Column(
        UUID(as_uuid=True),
        ForeignKey("daily_reports.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version = Column(Integer, nullable=False, default=1)
    event_type = Column(String(32), nullable=False)
    status_at_event = Column(String(32), nullable=False)
    actor_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    summary_notes = Column(Text, nullable=True)
    planned_visits_count = Column(Integer, nullable=False, default=0)
    unplanned_visits_count = Column(Integer, nullable=False, default=0)
    total_visits_count = Column(Integer, nullable=False, default=0)
    rejection_reason = Column(Text, nullable=True)
    correction_reason = Column(Text, nullable=True)
    previous_status = Column(String(32), nullable=True)
    previous_reviewed_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    previous_reviewed_at = Column(DateTime(timezone=True), nullable=True)
    details = Column(JSONB, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )

    report = relationship("DailyReport", back_populates="history")
    actor = relationship("User", foreign_keys=[actor_id])
    previous_reviewer = relationship("User", foreign_keys=[previous_reviewed_by_id])
