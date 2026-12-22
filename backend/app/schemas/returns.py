import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ReturnRequestLineCreate(BaseModel):
    invoice_line_id: Optional[uuid.UUID] = None
    product_id: Optional[uuid.UUID] = None
    batch_id: Optional[uuid.UUID] = None
    batch_number: Optional[str] = Field(None, max_length=100)
    requested_package_quantity: Decimal = Field(..., gt=0)
    reason: Optional[str] = Field(None, max_length=255)


class ReturnRequestCreate(BaseModel):
    invoice_id: Optional[uuid.UUID] = None
    customer_type: Optional[Literal["distributor", "hco"]] = None
    customer_id: Optional[uuid.UUID] = None
    receiving_warehouse_id: Optional[uuid.UUID] = None
    reason: str = Field(..., min_length=2, max_length=1000)
    notes: Optional[str] = None
    idempotency_key: Optional[str] = Field(None, max_length=128)
    lines: List[ReturnRequestLineCreate] = Field(..., min_length=1)


class ReturnReceiveLineInput(BaseModel):
    return_request_line_id: uuid.UUID
    received_package_quantity: Decimal = Field(..., gt=0)
    batch_id: Optional[uuid.UUID] = None
    batch_number: Optional[str] = Field(None, max_length=100)
    expiry_date: Optional[date] = None
    notes: Optional[str] = None


class ReturnReceiveCreate(BaseModel):
    warehouse_id: Optional[uuid.UUID] = None
    received_date: Optional[date] = None
    notes: Optional[str] = None
    idempotency_key: Optional[str] = Field(None, max_length=128)
    lines: List[ReturnReceiveLineInput] = Field(..., min_length=1)


class ReturnInspectLineInput(BaseModel):
    receipt_line_id: uuid.UUID
    saleable_quantity: Decimal = Field(Decimal("0.0000"), ge=0)
    quarantine_quantity: Decimal = Field(Decimal("0.0000"), ge=0)
    damaged_quantity: Decimal = Field(Decimal("0.0000"), ge=0)
    inspection_notes: Optional[str] = None


class ReturnInspectRequest(BaseModel):
    lines: List[ReturnInspectLineInput] = Field(..., min_length=1)


class ReturnApproveCreditLineInput(BaseModel):
    return_request_line_id: uuid.UUID
    credited_package_quantity: Decimal = Field(..., gt=0)
    reason: Optional[str] = Field(None, max_length=255)


class ReturnApproveCreditRequest(BaseModel):
    issue_date: Optional[date] = None
    notes: Optional[str] = None
    idempotency_key: Optional[str] = Field(None, max_length=128)
    lines: Optional[List[ReturnApproveCreditLineInput]] = None


class ReturnRejectRequest(BaseModel):
    rejection_reason: str = Field(..., min_length=2, max_length=1000)


class ReturnReceiptLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    return_request_line_id: uuid.UUID
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    batch_id: Optional[uuid.UUID] = None
    batch_number: Optional[str] = None
    expiry_date: Optional[date] = None
    received_package_quantity: Decimal
    received_quantity: Decimal
    base_unit: str
    inspection_status: str
    saleable_quantity: Decimal
    quarantine_quantity: Decimal
    damaged_quantity: Decimal
    inspected_by_id: Optional[uuid.UUID] = None
    inspected_by_name: Optional[str] = None
    inspected_at: Optional[datetime] = None
    inspection_notes: Optional[str] = None
    receipt_movement_id: Optional[uuid.UUID] = None
    disposition_movement_id: Optional[uuid.UUID] = None
    created_at: datetime


class ReturnReceiptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    receipt_number: str
    return_request_id: uuid.UUID
    warehouse_id: uuid.UUID
    warehouse_name: Optional[str] = None
    received_date: date
    received_by_id: uuid.UUID
    received_by_name: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime
    lines: List[ReturnReceiptLineResponse] = []


class ReturnRequestLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_line_id: uuid.UUID
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_code: Optional[str] = None
    batch_id: Optional[uuid.UUID] = None
    original_batch_number: Optional[str] = None
    requested_package_quantity: Decimal
    requested_quantity: Decimal
    base_unit: str
    unit_price: Decimal
    received_quantity: Decimal
    saleable_quantity: Decimal
    quarantine_quantity: Decimal
    damaged_quantity: Decimal
    credited_quantity: Decimal
    reason: Optional[str] = None


class ReturnRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    return_number: str
    invoice_id: Optional[uuid.UUID] = None
    invoice_number: Optional[str] = None
    distributor_id: Optional[uuid.UUID] = None
    distributor_name: Optional[str] = None
    hco_id: Optional[uuid.UUID] = None
    hco_name: Optional[str] = None
    customer_type: Optional[str] = None
    customer_id: Optional[uuid.UUID] = None
    customer_name: Optional[str] = None
    receiving_warehouse_id: Optional[uuid.UUID] = None
    receiving_warehouse_name: Optional[str] = None
    credit_note_id: Optional[uuid.UUID] = None
    credit_note_number: Optional[str] = None
    status: str
    request_status: str = "submitted"
    receiving_status: str = "not_received"
    inspection_status: str = "not_started"
    financial_status: str = "pending"
    reason: str
    notes: Optional[str] = None
    rejection_reason: Optional[str] = None
    requested_by_id: uuid.UUID
    requested_by_name: Optional[str] = None
    approved_by_id: Optional[uuid.UUID] = None
    approved_by_name: Optional[str] = None
    approved_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    lines: List[ReturnRequestLineResponse] = []
    receipts: List[ReturnReceiptResponse] = []


class ReturnRequestListResponse(BaseModel):
    items: List[ReturnRequestResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ExpiredReturnCountResponse(BaseModel):
    expired_returns_count: int = 0


class ReturnSummaryResponse(BaseModel):
    total_count: int = 0
    open_count: int = 0
    expired_returns_count: int = 0


class EligibleReturnCustomerItem(BaseModel):
    customer_type: Literal["distributor", "hco"]
    customer_id: uuid.UUID
    customer_name: str
    has_eligible_sales: bool = False


class EligibleReturnCustomerListResponse(BaseModel):
    items: List[EligibleReturnCustomerItem] = []


class EligibleReturnBatchItem(BaseModel):
    batch_id: Optional[uuid.UUID] = None
    batch_number: str
    expiry_date: Optional[date] = None
    remaining_package_quantity: Decimal
    remaining_quantity: Decimal


class EligibleReturnProductItem(BaseModel):
    product_id: uuid.UUID
    product_name: str
    product_code: Optional[str] = None
    base_unit: str
    remaining_package_quantity: Decimal
    remaining_quantity: Decimal
    unit_price: Decimal
    batches: List[EligibleReturnBatchItem] = []


class EligibleReturnProductListResponse(BaseModel):
    items: List[EligibleReturnProductItem] = []
