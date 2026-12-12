"""
Phase 2H — Cash In API Router

Endpoints:
  POST   /cash-in                          Create a confirmed cash receipt
  GET    /cash-in                          List receipts (with filters)
  GET    /cash-in/kpis                     Dashboard KPIs
  GET    /cash-in/trend                    Collection trend (daily/monthly)
  GET    /cash-in/distributor-summary      AR summary per distributor
  GET    /cash-in/{receipt_id}             Get single receipt
  POST   /cash-in/{receipt_id}/void        Void a confirmed receipt
"""

import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.cash_in import (
    CashInKPIResponse,
    CashReceiptCreate,
    CashReceiptListResponse,
    CashReceiptResponse,
    CashReceiptVoidRequest,
    CollectionTrendResponse,
    DistributorARListResponse,
)
from app.services.cash_in_service import CashInService
from app.services.financial_reconciliation_service import FinancialReconciliationService

router = APIRouter(prefix="/cash-in", tags=["Cash In & Payment Management"])


# ─── Create Receipt ───────────────────────────────────────────────────────────

@router.post(
    "",
    response_model=CashReceiptResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a confirmed cash receipt with invoice allocations",
)
def create_cash_receipt(
    payload: CashReceiptCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return CashInService.create_receipt(db=db, payload=payload, current_user=current_user)


# ─── List Receipts ────────────────────────────────────────────────────────────

@router.get(
    "",
    response_model=CashReceiptListResponse,
    summary="List cash receipts with optional filters",
)
def list_cash_receipts(
    distributor_id: Optional[uuid.UUID] = Query(None),
    status: Optional[str] = Query(None, description="Filter by status: confirmed or voided"),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    invoice_number: Optional[str] = Query(None, description="Filter by associated invoice number"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return CashInService.list_receipts(
        db=db,
        current_user=current_user,
        distributor_id=distributor_id,
        status_filter=status,
        date_from=date_from,
        date_to=date_to,
        invoice_number=invoice_number,
        page=page,
        page_size=page_size,
    )


# ─── Dashboard KPIs ───────────────────────────────────────────────────────────

@router.get(
    "/kpis",
    response_model=CashInKPIResponse,
    summary="Real database-backed Cash In dashboard KPIs",
)
def get_cash_in_kpis(
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return CashInService.get_kpis(
        db=db,
        current_user=current_user,
        date_from=date_from,
        date_to=date_to,
    )


# ─── Collection Trend ─────────────────────────────────────────────────────────

@router.get(
    "/trend",
    response_model=CollectionTrendResponse,
    summary="Cash collection trend aggregated by day or month",
)
def get_collection_trend(
    granularity: str = Query("monthly", description="'daily' or 'monthly'"),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return CashInService.get_trend(
        db=db,
        current_user=current_user,
        granularity=granularity,
        date_from=date_from,
        date_to=date_to,
    )


# ─── Distributor AR Summary ───────────────────────────────────────────────────

@router.get(
    "/distributor-summary",
    response_model=DistributorARListResponse,
    summary="Accounts receivable summary per distributor",
)
def get_distributor_ar_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return CashInService.get_distributor_ar_summary(db=db, current_user=current_user)


# ─── Audit Financial Invariants ──────────────────────────────────────────────

@router.get(
    "/audit-invariants",
    summary="Authoritative financial invariant audit (zero-clamping validation)",
)
def audit_financial_invariants(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Scans all invoices and cash receipts to verify that:
    1. No negative remaining receivable exists.
    2. Stored invoice balance matches total_amount - credited_amount - paid_amount.
    3. Confirmed cash receipts have zero unallocated cash.
    4. Distributor aggregated balances match the invoice sum.
    """
    return FinancialReconciliationService.audit_all_financial_invariants(db=db)


# ─── Get Single Receipt ───────────────────────────────────────────────────────

@router.get(
    "/{receipt_id}",
    response_model=CashReceiptResponse,
    summary="Get a single cash receipt by ID",
)
def get_cash_receipt(
    receipt_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return CashInService.get_receipt(db=db, receipt_id=receipt_id, current_user=current_user)


# ─── Void Receipt ─────────────────────────────────────────────────────────────

@router.post(
    "/{receipt_id}/void",
    response_model=CashReceiptResponse,
    summary="Void a confirmed cash receipt (authorized reversal with mandatory reason)",
)
def void_cash_receipt(
    receipt_id: uuid.UUID,
    payload: CashReceiptVoidRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return CashInService.void_receipt(
        db=db,
        receipt_id=receipt_id,
        payload=payload,
        current_user=current_user,
    )
