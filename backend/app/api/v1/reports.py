"""
Phase 2J — Reports & Analytics API Router

Endpoints:
  GET   /reports/sales-distribution      Sell-in, deliveries, shortages, Sell-out net of returns
  GET   /reports/visits-medical          Visits coverage, rep activity, sample distribution & quotas
  GET   /reports/inventory               Stock balances, batch FEFO expiry buckets, movements
  GET   /reports/financial               Invoices, credit notes, payments, aging buckets, AR reconciliation
  GET   /reports/targets-performance     Target vs actual, achievement % by dimension & rep
  GET   /reports/export                  Direct file export to CSV or XLSX with audit logging
  GET   /reports/export-logs             Audit history of all exports
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.report import ReportExportLog
from app.models.user import User
from app.schemas.report import (
    FinancialReportResponse,
    InventoryReportResponse,
    ReportExportLogResponse,
    ReportFilterParams,
    SalesDistributionReportResponse,
    TargetsPerformanceReportResponse,
    VisitsMedicalReportResponse,
)
from app.services import report_service

router = APIRouter(prefix="/reports", tags=["reports"])


def _parse_filter_date(val: Optional[str], *, is_end: bool = False) -> Optional[datetime]:
    if not val:
        return None
    val_clean = val.strip().replace(" ", "+")
    if len(val_clean) == 10:
        try:
            d = date.fromisoformat(val_clean)
            return datetime.combine(d, time.max if is_end else time.min, tzinfo=timezone.utc)
        except Exception:
            return None
    try:
        return datetime.fromisoformat(val_clean)
    except Exception:
        pass
    try:
        d = date.fromisoformat(val_clean[:10])
        return datetime.combine(d, time.max if is_end else time.min, tzinfo=timezone.utc)
    except Exception:
        return None


def _extract_filter_params(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    territory_id: Optional[uuid.UUID] = Query(None),
    flm_id: Optional[uuid.UUID] = Query(None),
    rep_id: Optional[uuid.UUID] = Query(None),
    distributor_id: Optional[uuid.UUID] = Query(None),
    hcp_id: Optional[uuid.UUID] = Query(None),
    hco_id: Optional[uuid.UUID] = Query(None),
    product_id: Optional[uuid.UUID] = Query(None),
    warehouse_id: Optional[uuid.UUID] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
) -> ReportFilterParams:
    return ReportFilterParams(
        start_date=_parse_filter_date(start_date, is_end=False),
        end_date=_parse_filter_date(end_date, is_end=True),
        territory_id=territory_id,
        flm_id=flm_id,
        rep_id=rep_id,
        distributor_id=distributor_id,
        hcp_id=hcp_id,
        hco_id=hco_id,
        product_id=product_id,
        warehouse_id=warehouse_id,
        status=status_filter,
    )


# ---------------------------------------------------------------------------
# Report Data Endpoints
# ---------------------------------------------------------------------------

@router.get("/sales-distribution", response_model=SalesDistributionReportResponse)
def get_sales_distribution(
    params: ReportFilterParams = Depends(_extract_filter_params),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return report_service.get_sales_distribution_report(db, current_user, params)


@router.get("/visits-medical", response_model=VisitsMedicalReportResponse)
def get_visits_medical(
    params: ReportFilterParams = Depends(_extract_filter_params),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return report_service.get_visits_medical_report(db, current_user, params)


@router.get("/inventory", response_model=InventoryReportResponse)
def get_inventory(
    params: ReportFilterParams = Depends(_extract_filter_params),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return report_service.get_inventory_report(db, current_user, params)


@router.get("/financial", response_model=FinancialReportResponse)
def get_financial(
    params: ReportFilterParams = Depends(_extract_filter_params),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return report_service.get_financial_report(db, current_user, params)


@router.get("/targets-performance", response_model=TargetsPerformanceReportResponse)
def get_targets_performance(
    params: ReportFilterParams = Depends(_extract_filter_params),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return report_service.get_targets_performance_report(db, current_user, params)


# ---------------------------------------------------------------------------
# Export Endpoint (CSV and Excel XLSX)
# ---------------------------------------------------------------------------

@router.get("/export")
def export_report(
    report_type: str = Query(..., description="sales_distribution | visits_medical | inventory | financial | targets_performance"),
    export_format: str = Query("csv", description="csv | excel"),
    params: ReportFilterParams = Depends(_extract_filter_params),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.services.org_scope import has_effective_permission

    if not has_effective_permission(db, current_user, "can_export"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You don't have permission to export data.",
        )

    export_format = export_format.lower()
    if export_format not in ("csv", "excel"):
        export_format = "csv"

    headers: List[str] = []
    rows: List[List[str]] = []
    sheet_title = "Report"

    if report_type == "sales_distribution":
        sheet_title = "Sales & Distribution"
        data = report_service.get_sales_distribution_report(db, current_user, params)
        headers = [
            "Order Code",
            "Dispatch Code",
            "Distributor",
            "Representative",
            "Territory",
            "Product",
            "Ordered Qty",
            "Delivered Qty",
            "Shortage Qty",
            "Damaged Qty",
            "Unit Price (EGP)",
            "Delivered Value (EGP)",
            "Status",
            "Dispatch Date",
        ]
        for it in data.items:
            rows.append([
                it.order_code,
                it.dispatch_code or "",
                it.distributor_name,
                it.rep_name or "",
                it.territory_name or "",
                it.product_name,
                str(it.ordered_qty),
                str(it.delivered_qty),
                str(it.shortage_qty),
                str(it.damaged_qty),
                str(it.unit_price),
                str(it.delivered_value_egp),
                it.status,
                str(it.dispatch_date) if it.dispatch_date else "",
            ])

    elif report_type == "visits_medical":
        sheet_title = "Visits & Medical"
        data = report_service.get_visits_medical_report(db, current_user, params)
        headers = [
            "Visit Code",
            "Representative",
            "HCP Doctor",
            "HCO Facility",
            "Planned Date",
            "Actual Date",
            "Status",
            "Samples Given",
        ]
        for it in data.items:
            rows.append([
                it.visit_code,
                it.rep_name,
                it.hcp_name,
                it.hco_name or "",
                str(it.planned_date),
                str(it.actual_date or ""),
                it.status,
                str(it.samples_quantity),
            ])

    elif report_type == "inventory":
        sheet_title = "Inventory & Stock"
        data = report_service.get_inventory_report(db, current_user, params)
        headers = [
            "Level",
            "Owner / Warehouse",
            "Product",
            "Batch Number",
            "Expiry Date",
            "Quantity",
            "Base Unit",
            "Expiry Status",
        ]
        for it in data.stock_balances:
            rows.append([
                it.level,
                it.owner_name or it.warehouse_name,
                it.product_name,
                it.batch_number or "",
                str(it.expiry_date or ""),
                str(it.quantity),
                it.base_unit,
                it.expiry_status,
            ])

    elif report_type == "financial":
        sheet_title = "Financial & AR"
        data = report_service.get_financial_report(db, current_user, params)
        headers = [
            "Invoice Number",
            "Distributor",
            "Issue Date",
            "Due Date",
            "Total Amount (EGP)",
            "Credited Amount (EGP)",
            "Paid Amount (EGP)",
            "Remaining Receivable (EGP)",
            "Status",
            "Days Overdue",
        ]
        for it in data.invoices:
            rows.append([
                it.invoice_number,
                it.distributor_name,
                str(it.issue_date),
                str(it.due_date) if it.due_date else "",
                str(it.total_amount),
                str(it.credited_amount),
                str(it.paid_amount),
                str(it.remaining_receivable),
                it.status,
                str(it.days_overdue),
            ])

    elif report_type == "targets_performance":
        sheet_title = "Targets & Performance"
        data = report_service.get_targets_performance_report(db, current_user, params)
        headers = [
            "Target Name",
            "Dimension Type",
            "Scope",
            "Period",
            "Target Value",
            "Achieved Value",
            "Attainment (%)",
            "Status",
        ]
        for it in data.items:
            rows.append([
                it.name,
                it.target_type,
                f"{it.scope_type}: {it.scope_name or ''}",
                it.period_type,
                str(it.target_value),
                str(it.achieved_value),
                f"{it.achievement_pct:.1f}%",
                it.status,
            ])
    else:
        raise HTTPException(status_code=400, detail=f"Invalid report_type: '{report_type}'")

    # Record audit log
    report_service.log_export(
        db=db,
        current_user=current_user,
        report_type=report_type,
        export_format=export_format,
        filters_applied=params.model_dump(exclude_none=True),
        row_count=len(rows),
    )

    filename_base = f"{report_type}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"

    if export_format == "excel":
        file_bytes = report_service.generate_xlsx_bytes(sheet_title, headers, rows)
        return Response(
            content=file_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.xlsx"'},
        )
    else:
        file_bytes = report_service.generate_csv_bytes(headers, rows)
        return Response(
            content=file_bytes,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.csv"'},
        )


@router.get("/export-logs", response_model=List[ReportExportLogResponse])
def get_export_logs(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.services.org_scope import get_scoped_user_ids

    q = select(ReportExportLog)
    scoped_ids = get_scoped_user_ids(db, current_user, include_inactive=True)
    if scoped_ids is not None:
        q = q.where(ReportExportLog.exported_by_id.in_(scoped_ids))
    q = q.order_by(ReportExportLog.created_at.desc()).limit(limit)
    logs = db.execute(q).scalars().all()

    result = []
    for lg in logs:
        actor_name = None
        if lg.exported_by:
            actor_name = lg.exported_by.full_name
        result.append(
            ReportExportLogResponse(
                id=lg.id,
                report_type=lg.report_type,
                export_format=lg.export_format,
                row_count=lg.row_count,
                filters_applied=lg.filters_applied,
                exported_by_id=lg.exported_by_id,
                exported_by_name=actor_name,
                created_at=lg.created_at,
            )
        )
    return result
