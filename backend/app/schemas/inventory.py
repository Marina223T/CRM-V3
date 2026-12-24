import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


# ─── Warehouse Schemas ────────────────────────────────────────────────────────

class WarehouseBase(BaseModel):
    code: str = Field(..., min_length=1, max_length=50)
    name: str = Field(..., min_length=1, max_length=200)
    name_ar: Optional[str] = Field(None, max_length=200)
    warehouse_type: str = Field("internal", max_length=50)
    status: str = Field("active", max_length=50)
    area: Optional[str] = Field(None, max_length=100)
    area_ar: Optional[str] = Field(None, max_length=100)
    governorate: Optional[str] = Field(None, max_length=100)
    governorate_ar: Optional[str] = Field(None, max_length=100)
    address: Optional[str] = None
    address_ar: Optional[str] = None
    capacity_units: int = Field(0, ge=0)
    temperature_type: Optional[str] = "Ambient (15-25°C)"
    phone: Optional[str] = Field(None, max_length=50)
    email: Optional[str] = Field(None, max_length=100)
    notes: Optional[str] = None
    manager_id: Optional[uuid.UUID] = None


class WarehouseCreate(WarehouseBase):
    pass


class WarehouseUpdate(BaseModel):
    code: Optional[str] = Field(None, min_length=1, max_length=50)
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    name_ar: Optional[str] = Field(None, max_length=200)
    warehouse_type: Optional[str] = Field(None, max_length=50)
    status: Optional[str] = Field(None, max_length=50)
    area: Optional[str] = Field(None, max_length=100)
    area_ar: Optional[str] = Field(None, max_length=100)
    governorate: Optional[str] = Field(None, max_length=100)
    governorate_ar: Optional[str] = Field(None, max_length=100)
    address: Optional[str] = None
    address_ar: Optional[str] = None
    capacity_units: Optional[int] = Field(None, ge=0)
    temperature_type: Optional[str] = None
    phone: Optional[str] = Field(None, max_length=50)
    email: Optional[str] = Field(None, max_length=100)
    notes: Optional[str] = None
    manager_id: Optional[uuid.UUID] = None
    is_active: Optional[bool] = None


class WarehouseUserAssignmentItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    warehouse_id: uuid.UUID
    user_id: uuid.UUID
    user_name: Optional[str] = None
    user_email: Optional[str] = None
    user_role: Optional[str] = None
    role_in_warehouse: str
    assigned_at: datetime


class WarehouseAssignUserRequest(BaseModel):
    user_id: uuid.UUID
    role_in_warehouse: str = Field("operator", max_length=50)


class WarehouseItem(WarehouseBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    is_active: bool
    manager_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    total_products_count: Optional[int] = 0
    total_units_stored: Optional[Decimal] = Decimal("0")


class WarehouseDetail(WarehouseItem):
    user_assignments: List[WarehouseUserAssignmentItem] = []


class WarehouseListResponse(BaseModel):
    items: List[WarehouseItem]
    total: int
    page: int
    page_size: int
    total_pages: int


# ─── Batch Schemas ────────────────────────────────────────────────────────────

class BatchBase(BaseModel):
    batch_number: str = Field(..., min_length=1, max_length=100)
    product_id: uuid.UUID
    expiry_date: date
    status: str = Field("healthy", max_length=50)
    notes: Optional[str] = None


class BatchCreate(BatchBase):
    pass


class BatchItem(BatchBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    created_at: datetime
    updated_at: datetime


# ─── Stock Balance & Inventory Schemas ────────────────────────────────────────

class StockBalanceItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    warehouse_id: uuid.UUID
    warehouse_name: Optional[str] = None
    warehouse_code: Optional[str] = None
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    product_category: Optional[str] = None
    batch_id: Optional[uuid.UUID] = None
    batch_number: Optional[str] = None
    expiry_date: Optional[date] = None
    quantity: Decimal
    reserved_quantity: Decimal
    quarantine_quantity: Decimal = Decimal("0.0000")
    damaged_quantity: Decimal = Decimal("0.0000")
    available_quantity: Decimal
    base_unit: str
    min_threshold: Decimal
    stock_status: str  # healthy, low_stock, expiring_soon, expired, critical
    updated_at: datetime


class ProductWarehouseStockItem(BaseModel):
    warehouse_id: uuid.UUID
    warehouse_name: str
    warehouse_code: str
    quantity: Decimal
    reserved_quantity: Decimal
    quarantine_quantity: Decimal = Decimal("0.0000")
    damaged_quantity: Decimal = Decimal("0.0000")
    available_quantity: Decimal
    base_unit: str


class ProductStockSummary(BaseModel):
    product_id: uuid.UUID
    product_code: str
    product_name: str
    product_name_ar: Optional[str] = None
    category_name: Optional[str] = None
    total_stock: Decimal
    base_unit: str
    warehouses_breakdown: List[ProductWarehouseStockItem] = []


class InventoryListResponse(BaseModel):
    items: List[StockBalanceItem]
    total: int
    page: int
    page_size: int
    total_pages: int


# ─── Stock Movement Schemas ───────────────────────────────────────────────────

class StockMovementReceiptCreate(BaseModel):
    product_id: uuid.UUID
    destination_warehouse_id: uuid.UUID
    packaging_id: Optional[uuid.UUID] = None
    quantity: Decimal = Field(..., gt=0)
    batch_number: Optional[str] = Field(None, max_length=100)
    expiry_date: Optional[date] = None
    reference_number: Optional[str] = Field(None, max_length=100)
    idempotency_key: Optional[str] = Field(None, max_length=100)
    reason: Optional[str] = None
    notes: Optional[str] = None


class StockMovementIssueCreate(BaseModel):
    product_id: uuid.UUID
    source_warehouse_id: uuid.UUID
    batch_id: Optional[uuid.UUID] = None
    packaging_id: Optional[uuid.UUID] = None
    quantity: Decimal = Field(..., gt=0)
    reference_number: Optional[str] = Field(None, max_length=100)
    idempotency_key: Optional[str] = Field(None, max_length=100)
    reason: str = Field(..., min_length=1)
    notes: Optional[str] = None


class StockMovementAdjustmentCreate(BaseModel):
    product_id: uuid.UUID
    warehouse_id: uuid.UUID
    batch_id: Optional[uuid.UUID] = None
    # For adjustment: target quantity or delta. We use target quantity to adjust to new verified level
    new_quantity: Decimal = Field(..., ge=0)
    reason: str = Field(..., min_length=2)
    idempotency_key: Optional[str] = Field(None, max_length=100)
    notes: Optional[str] = None


class StockMovementItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    movement_type: str
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    batch_id: Optional[uuid.UUID] = None
    batch_number: Optional[str] = None
    source_warehouse_id: Optional[uuid.UUID] = None
    source_warehouse_name: Optional[str] = None
    destination_warehouse_id: Optional[uuid.UUID] = None
    destination_warehouse_name: Optional[str] = None
    package_quantity: Decimal
    quantity: Decimal
    base_unit: str
    is_reversed: bool
    reversal_movement_id: Optional[uuid.UUID] = None
    reversed_movement_id: Optional[uuid.UUID] = None
    reference_number: Optional[str] = None
    reason: Optional[str] = None
    notes: Optional[str] = None
    actor_id: uuid.UUID
    actor_name: Optional[str] = None
    created_at: datetime


class StockMovementListResponse(BaseModel):
    items: List[StockMovementItem]
    total: int
    page: int
    page_size: int
    total_pages: int


# ─── Warehouse Transfer Schemas ───────────────────────────────────────────────

class WarehouseTransferCreate(BaseModel):
    source_warehouse_id: uuid.UUID
    destination_warehouse_id: uuid.UUID
    product_id: uuid.UUID
    batch_id: Optional[uuid.UUID] = None
    packaging_id: Optional[uuid.UUID] = None
    quantity: Decimal = Field(..., gt=0)
    reason: Optional[str] = None
    notes: Optional[str] = None


class WarehouseTransferItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    transfer_number: str
    source_warehouse_id: uuid.UUID
    source_warehouse_name: Optional[str] = None
    destination_warehouse_id: uuid.UUID
    destination_warehouse_name: Optional[str] = None
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    batch_id: Optional[uuid.UUID] = None
    batch_number: Optional[str] = None
    package_quantity: Decimal
    quantity: Decimal
    base_unit: str
    status: str
    reason: Optional[str] = None
    notes: Optional[str] = None
    created_by_id: uuid.UUID
    created_by_name: Optional[str] = None
    approved_by_id: Optional[uuid.UUID] = None
    cancelled_by_id: Optional[uuid.UUID] = None
    created_at: datetime
    posted_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None


class WarehouseTransferListResponse(BaseModel):
    items: List[WarehouseTransferItem]
    total: int
    page: int
    page_size: int
    total_pages: int


# ─── Reconciliation Report ───────────────────────────────────────────────────

class ReconciliationItem(BaseModel):
    warehouse_id: uuid.UUID
    warehouse_name: str
    product_id: uuid.UUID
    product_name: str
    batch_id: Optional[uuid.UUID] = None
    batch_number: Optional[str] = None
    materialized_balance: Decimal
    ledger_derived_balance: Decimal
    discrepancy: Decimal
    quarantine_materialized: Decimal = Decimal("0.0000")
    quarantine_ledger: Decimal = Decimal("0.0000")
    quarantine_discrepancy: Decimal = Decimal("0.0000")
    damaged_materialized: Decimal = Decimal("0.0000")
    damaged_ledger: Decimal = Decimal("0.0000")
    damaged_discrepancy: Decimal = Decimal("0.0000")
    is_balanced: bool


class ReconciliationReport(BaseModel):
    total_checked: int
    discrepancies_count: int
    items: List[ReconciliationItem]


# ─── Rep Stock Allocation Schemas ─────────────────────────────────────────────

class RepStockAllocationCreate(BaseModel):
    rep_id: uuid.UUID
    source_warehouse_id: uuid.UUID
    product_id: uuid.UUID
    batch_id: Optional[uuid.UUID] = None
    quantity: Decimal = Field(..., gt=0)
    reason: str = Field(..., min_length=2, max_length=500)
    notes: Optional[str] = None
    idempotency_key: Optional[str] = Field(None, max_length=100)

    @field_validator("quantity")
    @classmethod
    def validate_positive_integer_quantity(cls, v: Decimal) -> Decimal:
        if v <= 0 or v != v.to_integral_value():
            raise ValueError("Allocation quantity must be a positive whole integer.")
        return v


class RepStockBalanceItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rep_id: uuid.UUID
    rep_name: Optional[str] = None
    rep_email: Optional[str] = None
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    batch_id: Optional[uuid.UUID] = None
    batch_number: Optional[str] = None
    expiry_date: Optional[date] = None
    quantity: Decimal
    reserved_quantity: Decimal
    available_quantity: Decimal
    base_unit: str
    updated_at: datetime


class RepStockBalanceListResponse(BaseModel):
    items: List[RepStockBalanceItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class RepStockAllocationItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    allocation_number: str
    rep_id: uuid.UUID
    rep_name: Optional[str] = None
    allocated_by_id: uuid.UUID
    allocated_by_name: Optional[str] = None
    source_warehouse_id: uuid.UUID
    source_warehouse_name: Optional[str] = None
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    batch_id: Optional[uuid.UUID] = None
    batch_number: Optional[str] = None
    expiry_date: Optional[date] = None
    stock_movement_id: uuid.UUID
    quantity: Decimal
    base_unit: str
    reason: str
    notes: Optional[str] = None
    created_at: datetime


class RepStockAllocationBatchResponse(BaseModel):
    items: List[RepStockAllocationItem]
    total_quantity: Decimal


class RepStockAllocationListResponse(BaseModel):
    items: List[RepStockAllocationItem]
    total: int
    page: int
    page_size: int
    total_pages: int


# ── Three-Level Stock Release (Warehouse -> BUM -> Rep) ──────────────────────

class BumStockReleaseCreate(BaseModel):
    bum_id: uuid.UUID
    source_warehouse_id: uuid.UUID
    product_id: uuid.UUID
    batch_id: Optional[uuid.UUID] = None
    packaging_id: Optional[uuid.UUID] = None
    quantity: Decimal = Field(..., gt=0)
    month: str = Field(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    reason: str = Field(..., min_length=2, max_length=500)
    notes: Optional[str] = Field(None, max_length=1000)
    idempotency_key: Optional[str] = Field(None, max_length=100)


class BumToRepReleaseCreate(BaseModel):
    rep_id: uuid.UUID
    product_id: uuid.UUID
    batch_id: Optional[uuid.UUID] = None
    packaging_id: Optional[uuid.UUID] = None
    quantity: Decimal = Field(..., gt=0)
    month: str = Field(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    reason: str = Field(..., min_length=2, max_length=500)
    notes: Optional[str] = Field(None, max_length=1000)
    idempotency_key: Optional[str] = Field(None, max_length=100)


class BumStockBalanceItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    bum_id: uuid.UUID
    bum_name: Optional[str] = None
    bum_email: Optional[str] = None
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    batch_id: Optional[uuid.UUID] = None
    batch_number: Optional[str] = None
    expiry_date: Optional[date] = None
    quantity: Decimal
    reserved_quantity: Decimal
    available_quantity: Decimal
    base_unit: str
    updated_at: datetime


class BumStockBalanceListResponse(BaseModel):
    items: List[BumStockBalanceItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class StockReleaseItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    release_number: str
    direction: str
    actor_id: uuid.UUID
    actor_name: Optional[str] = None
    from_party_type: str
    from_party_id: Optional[uuid.UUID] = None
    from_party_name: Optional[str] = None
    to_party_type: str
    to_party_id: uuid.UUID
    to_party_name: Optional[str] = None
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    batch_id: Optional[uuid.UUID] = None
    batch_number: Optional[str] = None
    expiry_date: Optional[date] = None
    packaging_id: Optional[uuid.UUID] = None
    entered_quantity: Decimal
    entered_unit: str
    quantity: Decimal
    base_unit: str
    month: str
    reference: str
    reason: str
    notes: Optional[str] = None
    stock_movement_id: Optional[uuid.UUID] = None
    created_at: datetime


class StockReleaseListResponse(BaseModel):
    items: List[StockReleaseItem]
    total: int
    page: int
    page_size: int
    total_pages: int
