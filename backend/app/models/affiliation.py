import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class HcpHcoAffiliation(Base):
    __tablename__ = "hcp_hco_affiliations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    hcp_id = Column(
        UUID(as_uuid=True),
        ForeignKey("hcps.id", ondelete="RESTRICT"),
        nullable=False,
    )
    hco_id = Column(
        UUID(as_uuid=True),
        ForeignKey("hcos.id", ondelete="RESTRICT"),
        nullable=False,
    )
    position = Column(Text, nullable=True)  # e.g. "Head of Cardiology", "Consultant", "Attending Physician"
    department = Column(Text, nullable=True)
    is_primary = Column(Boolean, nullable=False, default=False)
    is_active = Column(Boolean, nullable=False, default=True)

    start_date = Column(DateTime(timezone=True), nullable=True)
    end_date = Column(DateTime(timezone=True), nullable=True)
    notes = Column(Text, nullable=True)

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
    hcp = relationship("HCP", back_populates="affiliations")
    hco = relationship("HCO", back_populates="affiliations")

    __table_args__ = (
        Index("idx_affiliation_hcp", "hcp_id"),
        Index("idx_affiliation_hco", "hco_id"),
        Index(
            "uq_active_hcp_hco_affiliation",
            "hcp_id",
            "hco_id",
            unique=True,
            postgresql_where=(is_active.is_(True)),
        ),
    )
