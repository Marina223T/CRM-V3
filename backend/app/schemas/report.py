"""
Phase 2J — Reports & Analytics Schemas
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Filter Query Parameters
# ---------------------------------------------------------------------------

class ReportFilterParams(BaseModel):
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    territory_id: Optional[uuid.UUID] = None
    flm_id: Optional[uuid.UUID] = None
    rep_id: Optional[uuid.UUID] = None
    distributor_id: Optional[uuid.UUID] = None
    hcp_id: Optional[uuid.UUID] = None
    hco_id: Optional[uuid.UUID] = None
    product_id: Optional[uuid.UUID] = None
    warehouse_id: Optional[uuid.UUID] = None
    status: Optional[str] = None


# ---------------------------------------------------------------------------
# 1. Sales & Distribution Report Schemas
# ---------------------------------------------------------------------------

class SalesDistributionKPIs(BaseModel):
    total_ordered_amount_egp: Decimal
    total_delivered_amount_egp: Decimal
    total_ordered_qty: Decimal
    total_delivered_qty: Decimal
    total_shortage_qty: Decimal
    total_damaged_qty: Decimal
    fulfillment_rate_pct: Optional[Decimal]
    sell_out_gross_qty: Decimal
    sell_out_returned_qty: Decimal
    sell_out_net_qty: Decimal


class SalesDistributionLineItem(BaseModel):
    order_code: str
    dispatch_code: Optional[str]
    distributor_name: str
    rep_name: Optional[str]
    territory_name: Optional[str]
    product_name: str
    ordered_qty: Decimal
    delivered_qty: Decimal
    shortage_qty: Decimal
    damaged_qty: Decimal
    unit_price: Decimal
    delivered_value_egp: Decimal
    status: str
    dispatch_date: Optional[datetime]


class ProductSalesAgg(BaseModel):
    product_id: uuid.UUID
    product_name: str
    delivered_qty: Decimal
    delivered_value_egp: Decimal
    sell_out_net_qty: Decimal


class DistributorSalesAgg(BaseModel):
    distributor_id: uuid.UUID
    distributor_name: str
    delivered_qty: Decimal
    delivered_value_egp: Decimal


class InvoicedSalesItem(BaseModel):
    invoice_id: uuid.UUID
    invoice_number: str
    issue_date: date
    counterparty_name: str
    counterparty_type: str
    product_name: Optional[str] = None
    quantity: Decimal
    net_amount_egp: Decimal
    status: str
    is_order_linked: bool


class SalesDistributionReportResponse(BaseModel):
    kpis: SalesDistributionKPIs
    items: List[SalesDistributionLineItem]
    by_product: List[ProductSalesAgg]
    by_distributor: List[DistributorSalesAgg]
    invoiced_total_egp: Decimal = Decimal("0.00")
    invoiced_qty: Decimal = Decimal("0.00")
    invoiced_count: int = 0
    standalone_invoiced_egp: Decimal = Decimal("0.00")
    invoiced_items: List[InvoicedSalesItem] = []
    generated_at: datetime
    filters_applied: Dict[str, Any]


# ---------------------------------------------------------------------------
# 2. Visits & Medical Activities Report Schemas
# ---------------------------------------------------------------------------

class VisitsMedicalKPIs(BaseModel):
    total_visits: int
    completed_visits: int
    scheduled_visits: int
    cancelled_visits: int
    completion_rate_pct: Optional[Decimal]
    hcp_coverage_count: int
    hco_coverage_count: int
    total_samples_distributed: Decimal
    planned_visits_count: int = 0
    completed_planned_visits_count: int = 0
    unplanned_visits_count: int = 0
    plan_adherence_pct: Optional[Decimal] = None


class VisitReportItem(BaseModel):
    visit_code: str
    rep_name: str
    hcp_name: str
    hco_name: Optional[str]
    planned_date: datetime
    actual_date: Optional[datetime]
    status: str
    samples_quantity: Decimal


class RepVisitAgg(BaseModel):
    rep_id: uuid.UUID
    rep_name: str
    total_visits: int
    completed_visits: int
    cancelled_visits: int
    samples_count: Decimal


class ProductSampleAgg(BaseModel):
    product_id: uuid.UUID
    product_name: str
    total_samples_distributed: Decimal


class QuotaConsumptionItem(BaseModel):
    hcp_id: uuid.UUID
    hcp_name: str
    product_name: str
    allowed_quantity: Decimal
    consumed_quantity: Decimal
    remaining_quantity: Decimal


class VisitsMedicalReportResponse(BaseModel):
    kpis: VisitsMedicalKPIs
    items: List[VisitReportItem]
    by_rep: List[RepVisitAgg]
    samples_by_product: List[ProductSampleAgg]
    quota_consumption: List[QuotaConsumptionItem]
    generated_at: datetime
    filters_applied: Dict[str, Any]


# ---------------------------------------------------------------------------
# 3. Inventory Report Schemas
# ---------------------------------------------------------------------------

class InventoryKPIs(BaseModel):
    total_stock_base_units: Decimal
    healthy_stock_base_units: Decimal
    near_expiry_stock_base_units: Decimal
    expired_stock_base_units: Decimal
    total_batches_count: int
    active_warehouses_count: int


class StockBalanceItem(BaseModel):
    level: str = "warehouse"  # warehouse | bum | rep
    owner_name: Optional[str] = None
    warehouse_name: str
    product_name: str
    batch_number: Optional[str]
    expiry_date: Optional[date]
    quantity: Decimal
    base_unit: str
    expiry_status: str  # healthy | near_expiry | expired


class StockMovementItem(BaseModel):
    movement_code: str
    movement_type: str
    warehouse_name: str
    product_name: str
    batch_number: Optional[str]
    quantity: Decimal
    direction: str  # in | out
    created_at: datetime
    reason: Optional[str]


class InventoryReportResponse(BaseModel):
    kpis: InventoryKPIs
    stock_balances: List[StockBalanceItem]
    recent_movements: List[StockMovementItem]
    generated_at: datetime
    filters_applied: Dict[str, Any]


# ---------------------------------------------------------------------------
# 4. Financial & AR Report Schemas
# ---------------------------------------------------------------------------

class AgingBuckets(BaseModel):
    current_0_30: Decimal
    bucket_31_60: Decimal
    bucket_61_90: Decimal
    bucket_90_plus: Decimal


class FinancialKPIs(BaseModel):
    total_invoiced_egp: Decimal
    total_credited_egp: Decimal
    total_collected_egp: Decimal
    total_remaining_receivable_egp: Decimal
    overall_collection_rate_pct: Optional[Decimal]


class InvoiceReportItem(BaseModel):
    id: uuid.UUID
    invoice_number: str
    order_number: Optional[str] = None
    distributor_name: str
    counterparty_id: Optional[uuid.UUID] = None
    counterparty_type: Optional[str] = None
    counterparty_name: Optional[str] = None
    issue_date: date
    supply_date: Optional[date] = None
    due_date: Optional[date] = None
    total_amount: Decimal
    credited_amount: Decimal
    paid_amount: Decimal
    remaining_receivable: Decimal
    status: str
    days_overdue: int


class DistributorARAgg(BaseModel):
    distributor_id: Optional[uuid.UUID] = None
    distributor_name: str
    counterparty_id: Optional[uuid.UUID] = None
    counterparty_type: str = "distributor"
    total_invoiced: Decimal
    total_credited: Decimal
    total_paid: Decimal
    remaining_receivable: Decimal
    overdue_balance: Decimal


class FinancialReportResponse(BaseModel):
    kpis: FinancialKPIs
    aging: AgingBuckets
    invoices: List[InvoiceReportItem]
    distributor_ar: List[DistributorARAgg]
    generated_at: datetime
    filters_applied: Dict[str, Any]


# ---------------------------------------------------------------------------
# 5. Targets & Performance Report Schemas
# ---------------------------------------------------------------------------

class TargetsPerformanceKPIs(BaseModel):
    total_targets_count: int
    active_targets_count: int
    achieved_targets_count: int
    overall_attainment_pct: Optional[Decimal]


class TargetPerformanceItem(BaseModel):
    id: uuid.UUID
    name: str
    target_type: str
    scope_type: str
    scope_name: Optional[str]
    period_type: str
    period_start: datetime
    period_end: datetime
    target_value: Decimal
    achieved_value: Decimal
    achievement_pct: Decimal
    status: str


class DimensionPerformanceAgg(BaseModel):
    target_type: str
    target_count: int
    total_target_value: Decimal
    total_achieved_value: Decimal
    attainment_pct: Optional[Decimal]


class TargetsPerformanceReportResponse(BaseModel):
    kpis: TargetsPerformanceKPIs
    items: List[TargetPerformanceItem]
    by_dimension: List[DimensionPerformanceAgg]
    generated_at: datetime
    filters_applied: Dict[str, Any]


# ---------------------------------------------------------------------------
# 6. Export Log Schema
# ---------------------------------------------------------------------------

class ReportExportLogResponse(BaseModel):
    id: uuid.UUID
    report_type: str
    export_format: str
    row_count: int
    filters_applied: Dict[str, Any]
    exported_by_id: Optional[uuid.UUID]
    exported_by_name: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True
