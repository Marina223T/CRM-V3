import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


# ─── Product Category Schemas ───────────────────────────────────────────────

class ProductCategoryBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    name_ar: Optional[str] = Field(None, max_length=100)
    code: Optional[str] = Field(None, max_length=50)
    description: Optional[str] = None


class ProductCategoryCreate(ProductCategoryBase):
    pass


class ProductCategoryUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    name_ar: Optional[str] = Field(None, max_length=100)
    code: Optional[str] = Field(None, max_length=50)
    description: Optional[str] = None
    is_active: Optional[bool] = None


class ProductCategoryResponse(ProductCategoryBase):
    id: uuid.UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime
    updated_by_id: Optional[uuid.UUID] = None

    class Config:
        from_attributes = True


class ProductCategoryListResponse(BaseModel):
    items: List[ProductCategoryResponse]
    total: int


# ─── Product Packaging Schemas ──────────────────────────────────────────────

class ProductPackagingBase(BaseModel):
    package_type: str = Field(..., min_length=1, max_length=100)  # Box, Bottle, Strip, Sachet
    base_unit: str = Field(..., min_length=1, max_length=50)  # tablet, capsule, ml, sachet
    units_per_pack: int = Field(..., gt=0)
    conversion_factor: Decimal = Field(default=Decimal("1.0000"), gt=Decimal("0"))
    barcode: Optional[str] = Field(None, max_length=100)
    is_default: bool = True


class ProductPackagingCreate(ProductPackagingBase):
    pass


class ProductPackagingUpdate(BaseModel):
    package_type: Optional[str] = Field(None, min_length=1, max_length=100)
    base_unit: Optional[str] = Field(None, min_length=1, max_length=50)
    units_per_pack: Optional[int] = Field(None, gt=0)
    conversion_factor: Optional[Decimal] = Field(None, gt=Decimal("0"))
    barcode: Optional[str] = Field(None, max_length=100)
    is_default: Optional[bool] = None


class ProductPackagingResponse(ProductPackagingBase):
    id: uuid.UUID
    product_id: uuid.UUID
    created_at: datetime

    class Config:
        from_attributes = True


# ─── Product Price Schemas ──────────────────────────────────────────────────

class ProductPriceBase(BaseModel):
    price: Decimal = Field(..., ge=Decimal("0.00"))
    currency: str = Field(default="EGP", max_length=10)
    notes: Optional[str] = None


class ProductPriceCreate(ProductPriceBase):
    pass


class ProductPriceResponse(ProductPriceBase):
    id: uuid.UUID
    product_id: uuid.UUID
    effective_from: datetime
    effective_to: Optional[datetime] = None
    is_active: bool
    created_by_id: Optional[uuid.UUID] = None
    created_at: datetime

    class Config:
        from_attributes = True


class ProductPriceHistoryResponse(BaseModel):
    items: List[ProductPriceResponse]
    total: int


# ─── Product Catalog Schemas ────────────────────────────────────────────────

class ProductBase(BaseModel):
    code: str = Field(..., min_length=1, max_length=50)
    name: str = Field(..., min_length=1, max_length=200)
    name_ar: Optional[str] = Field(None, max_length=200)
    category_id: Optional[uuid.UUID] = None
    generic_name: Optional[str] = Field(None, max_length=200)
    dosage_form: Optional[str] = Field(None, max_length=100)
    strength: Optional[str] = Field(None, max_length=100)
    route_of_administration: Optional[str] = Field(None, max_length=100)
    manufacturer: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = None
    barcode: Optional[str] = Field(None, max_length=100)
    standard_pack: Optional[str] = Field(None, max_length=100)
    currency: str = Field(default="EGP", max_length=10)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        return v.strip()


class ProductCreate(ProductBase):
    price: Optional[Decimal] = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    # Optional packaging initialization
    package_type: Optional[str] = None
    base_unit: Optional[str] = None
    units_per_pack: Optional[int] = Field(default=None, gt=0)


class ProductUpdate(BaseModel):
    code: Optional[str] = Field(None, min_length=1, max_length=50)
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    name_ar: Optional[str] = Field(None, max_length=200)
    category_id: Optional[uuid.UUID] = None
    generic_name: Optional[str] = Field(None, max_length=200)
    dosage_form: Optional[str] = Field(None, max_length=100)
    strength: Optional[str] = Field(None, max_length=100)
    route_of_administration: Optional[str] = Field(None, max_length=100)
    manufacturer: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = None
    barcode: Optional[str] = Field(None, max_length=100)
    standard_pack: Optional[str] = Field(None, max_length=100)
    is_active: Optional[bool] = None

    @field_validator("code")
    @classmethod
    def normalize_code(cls, v: Optional[str]) -> Optional[str]:
        return v.strip().upper() if v else None


class ProductResponse(ProductBase):
    id: uuid.UUID
    category_name: Optional[str] = None
    current_price: Decimal
    is_active: bool
    created_at: datetime
    updated_at: datetime
    updated_by_id: Optional[uuid.UUID] = None

    class Config:
        from_attributes = True


class ProductDetailResponse(ProductResponse):
    packagings: List[ProductPackagingResponse] = []
    recent_prices: List[ProductPriceResponse] = []


class ProductListResponse(BaseModel):
    items: List[ProductResponse]
    total: int
    page: int
    page_size: int
