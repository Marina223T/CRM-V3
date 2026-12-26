import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, model_validator


# ─── Distributor Schemas ──────────────────────────────────────────────────────

class DistributorBase(BaseModel):
    code: str = Field(..., min_length=1, max_length=50)
    name: str = Field(..., min_length=1, max_length=255)
    name_ar: Optional[str] = None
    contact_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    address_ar: Optional[str] = None
    governorate: Optional[str] = None
    governorate_ar: Optional[str] = None
    territory_id: Optional[uuid.UUID] = None
    grace_period_days: int = Field(default=30, ge=0)
    is_active: bool = True


class DistributorCreate(DistributorBase):
    pass


class DistributorUpdate(BaseModel):
    name: Optional[str] = None
    name_ar: Optional[str] = None
    contact_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    address_ar: Optional[str] = None
    governorate: Optional[str] = None
    governorate_ar: Optional[str] = None
    territory_id: Optional[uuid.UUID] = None
    grace_period_days: Optional[int] = Field(default=None, ge=0)
    is_active: Optional[bool] = None


class DistributorResponse(DistributorBase):
    id: uuid.UUID
    warehouses_count: int = 0
    created_at: datetime
    updated_at: datetime
    updated_by_id: Optional[uuid.UUID] = None

    class Config:
        from_attributes = True


# ─── Distributor Warehouse Schemas ────────────────────────────────────────────

class DistributorWarehouseBase(BaseModel):
    code: str = Field(..., min_length=1, max_length=50)
    name: str = Field(..., min_length=1, max_length=255)
    name_ar: Optional[str] = None
    address: Optional[str] = None
    address_ar: Optional[str] = None
    governorate: Optional[str] = None
    governorate_ar: Optional[str] = None
    territory_id: Optional[uuid.UUID] = None
    grace_period_days: int = Field(default=30, ge=0)
    is_active: bool = True


class DistributorWarehouseCreate(DistributorWarehouseBase):
    pass


class DistributorWarehouseUpdate(BaseModel):
    name: Optional[str] = None
    name_ar: Optional[str] = None
    address: Optional[str] = None
    address_ar: Optional[str] = None
    governorate: Optional[str] = None
    governorate_ar: Optional[str] = None
    territory_id: Optional[uuid.UUID] = None
    grace_period_days: Optional[int] = Field(default=None, ge=0)
    is_active: Optional[bool] = None


class DistributorWarehouseResponse(DistributorWarehouseBase):
    id: uuid.UUID
    distributor_id: uuid.UUID
    distributor_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ─── Line Item Schemas ────────────────────────────────────────────────────────

class SellOutLineInput(BaseModel):
    product_id: uuid.UUID
    packaging_id: Optional[uuid.UUID] = None
    package_quantity: Decimal = Field(..., gt=0)
    unit_price: Optional[Decimal] = Field(None, ge=0)
    total_value_egp: Optional[Decimal] = Field(None, ge=0)


class SellOutLineReturnInput(BaseModel):
    original_line_id: uuid.UUID
    package_quantity: Decimal = Field(..., gt=0)
    total_value_egp: Optional[Decimal] = Field(None, ge=0)


class SellOutLineResponse(BaseModel):
    id: uuid.UUID
    transaction_id: uuid.UUID
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_name_ar: Optional[str] = None
    packaging_id: Optional[uuid.UUID] = None
    package_type: Optional[str] = None
    package_quantity: Decimal
    quantity: Decimal
    base_unit: str
    unit_price: Optional[Decimal] = None
    total_value_egp: Optional[Decimal] = None
    original_line_id: Optional[uuid.UUID] = None
    returned_quantity: Decimal = Decimal("0")
    remaining_returnable_quantity: Decimal = Decimal("0")
    created_at: datetime

    class Config:
        from_attributes = True


# ─── Transaction Schemas ──────────────────────────────────────────────────────

class SellOutTransactionCreate(BaseModel):
    distributor_id: uuid.UUID
    distributor_warehouse_id: uuid.UUID
    rep_id: Optional[uuid.UUID] = None  # Rep defaults to self; Admin can assign
    territory_id: Optional[uuid.UUID] = None
    hco_id: Optional[uuid.UUID] = None
    outlet_name: Optional[str] = None
    sale_date: date
    reference_number: Optional[str] = None
    notes: Optional[str] = None
    idempotency_key: Optional[str] = None
    lines: List[SellOutLineInput] = Field(..., min_length=1)

    @model_validator(mode="after")
    def validate_lines(self) -> "SellOutTransactionCreate":
        # Check for duplicate products in lines
        products = [line.product_id for line in self.lines]
        if len(products) != len(set(products)):
            raise ValueError("Duplicate product in line items is not allowed in a single transaction.")
        return self


class SellOutReturnCreate(BaseModel):
    reference_number: Optional[str] = None
    notes: Optional[str] = None
    idempotency_key: Optional[str] = None
    lines: List[SellOutLineReturnInput] = Field(..., min_length=1)


class SellOutTransactionResponse(BaseModel):
    id: uuid.UUID
    transaction_code: str
    distributor_id: uuid.UUID
    distributor_name: Optional[str] = None
    distributor_code: Optional[str] = None
    distributor_warehouse_id: uuid.UUID
    warehouse_name: Optional[str] = None
    warehouse_code: Optional[str] = None
    warehouse_governorate: Optional[str] = None
    rep_id: uuid.UUID
    rep_name: Optional[str] = None
    territory_id: Optional[uuid.UUID] = None
    territory_name: Optional[str] = None
    hco_id: Optional[uuid.UUID] = None
    hco_name: Optional[str] = None
    outlet_name: Optional[str] = None
    sale_date: date
    reporting_date: datetime
    reporting_month: str
    transaction_type: str
    reference_number: Optional[str] = None
    notes: Optional[str] = None
    source_type: str
    lines: List[SellOutLineResponse] = []
    total_quantity: Decimal = Decimal("0")
    total_value_egp: Optional[Decimal] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class SellOutTransactionListResponse(BaseModel):
    items: List[SellOutTransactionResponse]
    total: int
    page: int
    page_size: int


# ─── Analytics & Aggregation Schemas ──────────────────────────────────────────

class SellOutSummaryKPIs(BaseModel):
    total_gross_quantity: Decimal
    total_returned_quantity: Decimal
    total_net_quantity: Decimal
    total_recorded_value_egp: Optional[Decimal] = None  # None if zero records with known EGP
    has_unknown_values: bool
    reporting_distributors_count: int
    reporting_warehouses_count: int
    reporting_reps_count: int
    products_sold_count: int
    transactions_count: int


class SellOutProductBreakdownItem(BaseModel):
    product_id: str
    product_name: str
    product_name_ar: Optional[str] = None
    gross_quantity: Decimal
    returned_quantity: Decimal
    net_quantity: Decimal
    base_unit: str
    total_value_egp: Optional[Decimal] = None


class SellOutDistributorBreakdownItem(BaseModel):
    distributor_id: str
    distributor_name: str
    distributor_code: str
    governorate: Optional[str] = None
    gross_quantity: Decimal
    net_quantity: Decimal
    total_value_egp: Optional[Decimal] = None
    transactions_count: int


class SellOutWarehouseBreakdownItem(BaseModel):
    warehouse_id: str
    warehouse_name: str
    warehouse_code: str
    distributor_name: str
    governorate: Optional[str] = None
    gross_quantity: Decimal
    net_quantity: Decimal
    total_value_egp: Optional[Decimal] = None
    transactions_count: int


class SellOutTerritoryBreakdownItem(BaseModel):
    territory_id: Optional[str] = None
    territory_name: str
    gross_quantity: Decimal
    net_quantity: Decimal
    total_value_egp: Optional[Decimal] = None
    transactions_count: int


class SellOutRepBreakdownItem(BaseModel):
    rep_id: str
    rep_name: str
    gross_quantity: Decimal
    net_quantity: Decimal
    total_value_egp: Optional[Decimal] = None
    transactions_count: int


class SellOutTrendItem(BaseModel):
    period: str  # "YYYY-MM" or "YYYY-MM-DD"
    gross_quantity: Decimal
    net_quantity: Decimal
    total_value_egp: Optional[Decimal] = None
    transactions_count: int
