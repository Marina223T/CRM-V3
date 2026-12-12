"""
Phase 2J — Reports & Analytics Models
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class ReportExportLog(Base):
    """
    Audit log of all report data exports generated in the system.
    Tracks user, report type, format, row count, and applied filters.
    """

    __tablename__ = "report_export_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # sales_distribution | visits_medical | inventory | financial | targets_performance
    report_type = Column(String(100), nullable=False)

    # csv | excel
    export_format = Column(String(20), nullable=False)

    # Parameters and filters used for the query at export time
    filters_applied = Column(JSONB, nullable=False, default=dict)

    # Number of data rows contained in the exported report
    row_count = Column(Integer, nullable=False, default=0)

    # Actor who requested the export
    exported_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    exported_by = relationship("User", foreign_keys=[exported_by_id], lazy="selectin")

    __table_args__ = (
        Index("ix_report_export_logs_report_type", "report_type"),
        Index("ix_report_export_logs_exported_by", "exported_by_id"),
        Index("ix_report_export_logs_created_at", "created_at"),
    )
