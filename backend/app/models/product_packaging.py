import uuid
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class ProductPackaging(Base):
    __tablename__ = "product_packagings"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    product_id = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    package_type = Column(String(100), nullable=False)  # Box, Bottle, Strip, Sachet Pack
    base_unit = Column(String(50), nullable=False)  # tablet, capsule, ml, sachet, ampoule
    units_per_pack = Column(Integer, nullable=False, default=1)
    conversion_factor = Column(Numeric(10, 4), nullable=False, default=Decimal("1.0000"), server_default="1.0000")
    barcode = Column(String(100), nullable=True)
    is_default = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    product = relationship("Product", back_populates="packagings")

    __table_args__ = (
        CheckConstraint("units_per_pack > 0", name="chk_packaging_units_per_pack_positive"),
        CheckConstraint("conversion_factor > 0", name="chk_packaging_conversion_factor_positive"),
    )
