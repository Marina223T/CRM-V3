import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship, validates

from app.db.base import Base


class HCP(Base):
    __tablename__ = "hcps"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    full_name = Column(Text, nullable=False)
    full_name_ar = Column(Text, nullable=True)
    professional_title = Column(Text, nullable=False, default="Dr.")  # Dr., Professor, Consultant, Specialist, Pharmacist
    hcp_type = Column(Text, nullable=False, default="doctor")  # doctor, pharmacist, other

    specialty_id = Column(
        UUID(as_uuid=True),
        ForeignKey("specialties.id", ondelete="RESTRICT"),
        nullable=True,
    )
    sub_specialty = Column(Text, nullable=True)
    classification = Column(Text, nullable=False, default="Class A")  # Class A, Class B, Class C

    territory_id = Column(
        UUID(as_uuid=True),
        ForeignKey("territories.id", ondelete="SET NULL"),
        nullable=True,
    )
    region = Column(Text, nullable=True)
    city = Column(Text, nullable=True)
    governorate = Column(Text, nullable=True)
    address = Column(Text, nullable=True)
    latitude = Column(Numeric(10, 7), nullable=True)
    longitude = Column(Numeric(10, 7), nullable=True)
    phone = Column(Text, nullable=True)
    email = Column(Text, nullable=True)
    license_number = Column(Text, nullable=True)

    assigned_rep_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    relationship_status = Column(Text, nullable=False, default="Regular")  # Regular, Key Opinion Leader, Target, VIP
    notes = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)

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
    specialty = relationship("Specialty", back_populates="hcps")
    territory = relationship("Territory", back_populates="hcps")
    assigned_rep = relationship("User", foreign_keys=[assigned_rep_id])
    affiliations = relationship(
        "HcpHcoAffiliation",
        back_populates="hcp",
        cascade="all, delete-orphan",
    )

    @validates("full_name")
    def validate_name(self, key, value):
        if not value or not value.strip():
            raise ValueError("HCP full name cannot be empty")
        return value.strip()

    __table_args__ = (
        Index("idx_hcps_full_name", "full_name"),
        Index("idx_hcps_specialty", "specialty_id"),
        Index("idx_hcps_territory", "territory_id"),
        Index("idx_hcps_assigned_rep", "assigned_rep_id"),
        Index("idx_hcps_is_active", "is_active"),
        Index("idx_hcps_region", "region"),
        Index("idx_hcps_phone", "phone"),
    )
