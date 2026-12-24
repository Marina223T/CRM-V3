import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, model_validator


# ─── Order Lines ──────────────────────────────────────────────────────────────

class SellInOrderLineCreate(BaseModel):
    product_id: uuid.UUID
    packaging_id: Optional[uuid.UUID] = None
    ordered_package_quantity: Decimal = Field(..., gt=0, description="Package quantity ordered")
    unit_price: Optional[Decimal] = Field(None, ge=0, description="Agreed selling price per pack. If None, derived from catalog price.")


class SellInOrderLineResponse(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    packaging_id: Optional[uuid.UUID] = None
    package_type: Optional[str] = None
    ordered_package_quantity: Decimal
    ordered_quantity: Decimal
    base_unit: str
    unit_price: Decimal
    line_total: Decimal
    dispatched_quantity: Decimal
    delivered_quantity: Decimal
    cancelled_quantity: Decimal
    remaining_dispatch_quantity: Decimal
    created_at: datetime


# ─── Orders ───────────────────────────────────────────────────────────────────

class SellInOrderCreate(BaseModel):
    distributor_id: Optional[uuid.UUID] = None
    distributor_warehouse_id: Optional[uuid.UUID] = None
    hco_id: Optional[uuid.UUID] = None
    source_warehouse_id: Optional[uuid.UUID] = None
    rep_id: Optional[uuid.UUID] = None
    territory_id: Optional[uuid.UUID] = None
    order_date: Optional[date] = None
    requested_delivery_date: Optional[date] = None
    discount_type: Literal["none", "percentage", "fixed"] = "none"
    discount_value: Optional[Decimal] = Field(None, ge=0)
    notes: Optional[str] = None
    idempotency_key: Optional[str] = None
    lines: List[SellInOrderLineCreate] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _validate_customer_present(self) -> "SellInOrderCreate":
        if not self.distributor_id and not self.hco_id:
            raise ValueError("Either distributor_id or hco_id (customer account) is required.")
        return self


class SellInOrderApproveRequest(BaseModel):
    notes: Optional[str] = None


class SellInOrderRejectRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=1000)


class SellInOrderCancelRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=1000)


class SellInOrderResponse(BaseModel):
    id: uuid.UUID
    order_code: str
    distributor_id: Optional[uuid.UUID] = None
    distributor_name: Optional[str] = None
    distributor_name_ar: Optional[str] = None
    distributor_warehouse_id: Optional[uuid.UUID] = None
    distributor_warehouse_name: Optional[str] = None
    hco_id: Optional[uuid.UUID] = None
    hco_name: Optional[str] = None
    hco_name_ar: Optional[str] = None
    customer_name: Optional[str] = None
    source_warehouse_id: Optional[uuid.UUID] = None
    source_warehouse_name: Optional[str] = None
    created_by_id: uuid.UUID
    created_by_name: Optional[str] = None
    rep_id: Optional[uuid.UUID] = None
    rep_name: Optional[str] = None
    territory_id: Optional[uuid.UUID] = None
    territory_name: Optional[str] = None
    order_date: date
    requested_delivery_date: Optional[date] = None
    status: str
    currency: str
    subtotal: Decimal
    discount_type: str
    discount_value: Optional[Decimal] = None
    discount_amount: Decimal
    total_amount: Decimal
    notes: Optional[str] = None
    rejection_reason: Optional[str] = None
    cancellation_reason: Optional[str] = None
    approved_by_id: Optional[uuid.UUID] = None
    approved_by_name: Optional[str] = None
    approved_at: Optional[datetime] = None
    idempotency_key: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    lines: List[SellInOrderLineResponse] = []


class SellInOrderListResponse(BaseModel):
    items: List[SellInOrderResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# ─── Dispatches ───────────────────────────────────────────────────────────────

class SellInDispatchLineCreate(BaseModel):
    order_line_id: uuid.UUID
    batch_id: uuid.UUID
    package_quantity: Decimal = Field(..., gt=0, description="Quantity in packaging units to dispatch from this batch")


class SellInDispatchCreate(BaseModel):
    source_warehouse_id: uuid.UUID
    notes: Optional[str] = None
    idempotency_key: Optional[str] = None
    lines: List[SellInDispatchLineCreate] = Field(..., min_length=1)


class SellInDispatchLineResponse(BaseModel):
    id: uuid.UUID
    order_line_id: uuid.UUID
    product_id: uuid.UUID
    product_name: Optional[str] = None
    batch_id: uuid.UUID
    batch_number: Optional[str] = None
    expiry_date: Optional[date] = None
    packaging_id: Optional[uuid.UUID] = None
    package_type: Optional[str] = None
    package_quantity: Decimal
    quantity: Decimal
    base_unit: str
    delivered_quantity: Decimal
    shortage_quantity: Decimal
    damaged_quantity: Decimal
    stock_movement_id: Optional[uuid.UUID] = None
    created_at: datetime


class SellInDispatchResponse(BaseModel):
    id: uuid.UUID
    dispatch_code: str
    order_id: uuid.UUID
    order_code: Optional[str] = None
    source_warehouse_id: uuid.UUID
    source_warehouse_name: Optional[str] = None
    destination_distributor_warehouse_id: Optional[uuid.UUID] = None
    destination_distributor_warehouse_name: Optional[str] = None
    distributor_name: Optional[str] = None
    dispatched_by_id: uuid.UUID
    dispatched_by_name: Optional[str] = None
    dispatch_date: datetime
    status: str
    notes: Optional[str] = None
    confirmed_by_id: Optional[uuid.UUID] = None
    confirmed_by_name: Optional[str] = None
    confirmed_at: Optional[datetime] = None
    delivery_notes: Optional[str] = None
    idempotency_key: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    lines: List[SellInDispatchLineResponse] = []


# ─── Delivery Confirmation ────────────────────────────────────────────────────

class SellInDeliveryLineConfirm(BaseModel):
    dispatch_line_id: uuid.UUID
    delivered_quantity: Decimal = Field(..., ge=0, description="Base units actually received intact")
    shortage_quantity: Decimal = Field(Decimal("0.0000"), ge=0, description="Base units missing/short")
    damaged_quantity: Decimal = Field(Decimal("0.0000"), ge=0, description="Base units received damaged")


class SellInDeliveryConfirmRequest(BaseModel):
    notes: Optional[str] = None
    lines: List[SellInDeliveryLineConfirm] = Field(..., min_length=1)


# ─── Analytics / KPIs ─────────────────────────────────────────────────────────

class SellInSummaryKPIs(BaseModel):
    total_orders_count: int
    pending_approvals_count: int
    approved_awaiting_dispatch_count: int
    partially_dispatched_count: int
    dispatched_count: int
    partially_delivered_count: int
    fulfilled_count: int
    cancelled_count: int
    total_revenue_egp: Decimal
    issued_invoices_count: int = 0
    issued_invoices_value_egp: Decimal = Decimal("0.00")
    outstanding_receivables_egp: Decimal = Decimal("0.00")
    cash_collected_egp: Decimal = Decimal("0.00")
    total_units_ordered: Decimal
    total_units_dispatched: Decimal
    total_units_delivered: Decimal
