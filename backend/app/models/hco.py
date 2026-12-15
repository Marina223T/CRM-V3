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


class HCO(Base):
    __tablename__ = "hcos"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(Text, nullable=False)
    name_ar = Column(Text, nullable=True)
    hco_type = Column(Text, nullable=False, default="clinic")  # hospital, clinic, pharmacy, medical_center, laboratory, other
    classification = Column(Text, nullable=False, default="Class A")  # Class A, Class B, Class C

    territory_id = Column(
        UUID(as_uuid=True),
        ForeignKey("territories.id", ondelete="SET NULL"),
        nullable=True,
    )
    region = Column(Text, nullable=True)  # Denormalized geographical region matching UI
    city = Column(Text, nullable=True)
    governorate = Column(Text, nullable=True)
    address = Column(Text, nullable=True)
    latitude = Column(Numeric(10, 7), nullable=True)
    longitude = Column(Numeric(10, 7), nullable=True)
    phone = Column(Text, nullable=True)
    email = Column(Text, nullable=True)

    assigned_rep_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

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

    # Relationships
    territory = relationship("Territory", back_populates="hcos")
    assigned_rep = relationship("User", foreign_keys=[assigned_rep_id])
    affiliations = relationship(
        "HcpHcoAffiliation",
        back_populates="hco",
        cascade="all, delete-orphan",
    )

    @validates("name")
    def validate_name(self, key, value):
        if not value or not value.strip():
            raise ValueError("HCO name cannot be empty")
        return value.strip()

    __table_args__ = (
        Index("idx_hcos_name", "name"),
        Index("idx_hcos_type", "hco_type"),
        Index("idx_hcos_territory", "territory_id"),
        Index("idx_hcos_assigned_rep", "assigned_rep_id"),
        Index("idx_hcos_is_active", "is_active"),
        Index("idx_hcos_region", "region"),
    )
