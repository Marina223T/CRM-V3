import uuid
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class Product(Base):
    __tablename__ = "products"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = Column(String(50), nullable=False)  # SKU / Catalog Code
    name = Column(String(200), nullable=False)
    name_ar = Column(String(200), nullable=True)
    category_id = Column(UUID(as_uuid=True), ForeignKey("product_categories.id", ondelete="RESTRICT"), nullable=True, index=True)
    generic_name = Column(String(200), nullable=True)
    dosage_form = Column(String(100), nullable=True)  # tablet, capsule, syrup, injection, cream, drops, sachet
    strength = Column(String(100), nullable=True)  # e.g. "50,000 IU", "20mg"
    route_of_administration = Column(String(100), nullable=True)  # Oral, Topical, etc.
    manufacturer = Column(String(200), nullable=True)
    description = Column(Text, nullable=True)
    barcode = Column(String(100), nullable=True)
    current_price = Column(Numeric(12, 2), nullable=False, default=Decimal("0.00"), server_default="0.00")
    currency = Column(String(10), nullable=False, default="EGP", server_default="EGP")
    standard_pack = Column(String(100), nullable=True)  # e.g. "30 tablets / box"
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    updated_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    # Relationships
    category = relationship("ProductCategory", back_populates="products")
    packagings = relationship("ProductPackaging", back_populates="product", cascade="all, delete-orphan")
    price_history = relationship("ProductPrice", back_populates="product", cascade="none", order_by="desc(ProductPrice.created_at)")

    __table_args__ = (
        CheckConstraint("current_price >= 0", name="chk_products_current_price_non_negative"),
        Index("uq_products_lower_code", func.lower(code), unique=True),
        Index("uq_products_active_lower_name", func.lower(name), unique=True, postgresql_where=(is_active.is_(True))),
        Index("ix_products_active", "is_active"),
        Index("ix_products_generic_name", "generic_name"),
    )
