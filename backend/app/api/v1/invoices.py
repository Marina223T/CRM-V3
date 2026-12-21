import uuid
from datetime import date, datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status, Body
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.invoice import (
    CreditNoteCreate,
    CreditNoteListResponse,
    CreditNoteRejectRequest,
    CreditNoteResponse,
    CreditNoteSummaryResponse,
    InvoiceAgingSummary,
    InvoiceDraftCreate,
    InvoiceDraftUpdate,
    InvoiceIssueRequest,
    InvoiceListResponse,
    InvoiceResponse,
    InvoiceSummaryKPIs,
    InvoiceVoidRequest,
    UninvoicedDeliveryItem,
)
from app.services.invoice_service import InvoiceService

router = APIRouter(prefix="/invoices", tags=["Invoices & Accounts Receivable"])


# ─── Deliveries Eligible for Invoicing ────────────────────────────────────────

@router.get(
    "/uninvoiced-deliveries",
    response_model=List[UninvoicedDeliveryItem],
    summary="List delivered items that have not yet been invoiced",
)
def list_uninvoiced_deliveries(
    order_id: Optional[uuid.UUID] = Query(None, description="Filter by Sell-in order"),
    distributor_id: Optional[uuid.UUID] = Query(None, description="Filter by distributor"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Returns delivered order items from confirmed dispatches eligible for commercial invoicing.
    """
    return InvoiceService.list_uninvoiced_deliveries(
        db=db,
        current_user=current_user,
        order_id=order_id,
        distributor_id=distributor_id,
    )


# ─── Export Confirmed Invoices ────────────────────────────────────────────────

@router.get(
    "/export",
    summary="Export confirmed invoices to Excel (.xlsx)",
)
def export_confirmed_invoices(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Exports all confirmed invoices within the user's organizational scope.
    Authorization (can_export) is enforced BEFORE any invoice data query.
    """
    from app.services.org_scope import has_effective_permission
    from app.services import report_service

    if not has_effective_permission(db, current_user, "can_export"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You don't have permission to export data.",
        )

    items, _ = InvoiceService.list_invoices(
        db=db,
        current_user=current_user,
        page=1,
        page_size=5000,
    )
    excluded_statuses = {"draft", "voided", "void", "pending", "rejected"}
    confirmed = [
        inv for inv in items
        if (str(getattr(inv, "status", "") or "").lower() not in excluded_statuses)
    ]

    if not confirmed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No confirmed invoices available to export.",
        )

    headers = [
        "Invoice #",
        "Order #",
        "Customer",
        "Supply Date",
        "Status",
        "Subtotal (EGP)",
        "Tax (EGP)",
        "Total (EGP)",
        "Paid (EGP)",
        "Remaining (EGP)",
    ]
    rows = []
    for inv in confirmed:
        rows.append([
            str(getattr(inv, "invoice_number", "") or inv.id),
            str(getattr(inv, "order_number", "") or ""),
            str(getattr(inv, "distributor_name", "") or ""),
            str(getattr(inv, "issue_date", "") or ""),
            str(getattr(inv, "status", "") or ""),
            str(getattr(inv, "subtotal", "0")),
            str(getattr(inv, "tax_amount", "0")),
            str(getattr(inv, "total_amount", "0")),
            str(getattr(inv, "paid_amount", "0")),
            str(getattr(inv, "remaining_balance", "0")),
        ])

    file_bytes = report_service.generate_xlsx_bytes("Confirmed Invoices", headers, rows)
    filename = f"Navigen_Confirmed_Invoices_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.xlsx"
    return Response(
        content=file_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Exported-Count": str(len(confirmed)),
        },
    )


# ─── Invoice Operations ───────────────────────────────────────────────────────

@router.post(
    "",
    response_model=InvoiceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a draft invoice from delivered order quantities",
)
def create_draft_invoice(
    payload: InvoiceDraftCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Create a new draft commercial invoice from confirmed delivered Sell-in quantities.
    """
    return InvoiceService.create_draft(db=db, payload=payload, current_user=current_user)


@router.get(
    "",
    response_model=InvoiceListResponse,
    summary="List commercial invoices with filtering and pagination",
)
def list_invoices(
    distributor_id: Optional[uuid.UUID] = Query(None, description="Filter by distributor"),
    hco_id: Optional[uuid.UUID] = Query(None, description="Filter by HCO"),
    order_id: Optional[uuid.UUID] = Query(None, description="Filter by order"),
    status: Optional[str] = Query(None, description="Filter by invoice status"),
    start_date: Optional[date] = Query(None, description="Filter by issue date from"),
    end_date: Optional[date] = Query(None, description="Filter by issue date to"),
    search: Optional[str] = Query(None, description="Search by invoice number or distributor name"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = InvoiceService.list_invoices(
        db=db,
        current_user=current_user,
        distributor_id=distributor_id,
        hco_id=hco_id,
        order_id=order_id,
        status=status,
        start_date=start_date,
        end_date=end_date,
        search=search,
        page=page,
        page_size=page_size,
    )
    total_pages = max(1, (total + page_size - 1) // page_size)
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.get(
    "/credit-notes",
    response_model=CreditNoteListResponse,
    summary="List credit notes / returns with filtering and pagination",
)
def list_credit_notes(
    invoice_id: Optional[uuid.UUID] = Query(None, description="Filter by original invoice"),
    distributor_id: Optional[uuid.UUID] = Query(None, description="Filter by distributor"),
    status: Optional[str] = Query(None, description="Filter by credit note status (approved, voided)"),
    start_date: Optional[date] = Query(None, description="Filter by issue date from"),
    end_date: Optional[date] = Query(None, description="Filter by issue date to"),
    search: Optional[str] = Query(None, description="Search by credit note number, invoice number, customer, or reason"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = InvoiceService.list_credit_notes(
        db=db,
        current_user=current_user,
        invoice_id=invoice_id,
        distributor_id=distributor_id,
        status=status,
        start_date=start_date,
        end_date=end_date,
        search=search,
        page=page,
        page_size=page_size,
    )
    total_pages = max(1, (total + page_size - 1) // page_size)
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.get(
    "/credit-notes/summary",
    response_model=CreditNoteSummaryResponse,
    summary="Get credit notes summary counts and total credited value",
)
def get_credit_notes_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return InvoiceService.get_credit_notes_summary(db=db, current_user=current_user)


@router.get(
    "/credit-notes/{credit_note_id}",
    response_model=CreditNoteResponse,
    summary="Get credit note / return details",
)
def get_credit_note(
    credit_note_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return InvoiceService.get_credit_note(
        db=db, credit_note_id=credit_note_id, current_user=current_user
    )


@router.post(
    "/credit-notes/{credit_note_id}/approve",
    response_model=CreditNoteResponse,
    summary="Approve a pending credit note (Admin only)",
)
def approve_credit_note(
    credit_note_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return InvoiceService.approve_credit_note(
        db=db, credit_note_id=credit_note_id, current_user=current_user
    )


@router.post(
    "/credit-notes/{credit_note_id}/reject",
    response_model=CreditNoteResponse,
    summary="Reject a pending credit note (Admin only)",
)
def reject_credit_note(
    credit_note_id: uuid.UUID,
    payload: CreditNoteRejectRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return InvoiceService.reject_credit_note(
        db=db,
        credit_note_id=credit_note_id,
        rejection_reason=payload.rejection_reason,
        current_user=current_user,
    )


@router.get(
    "/{invoice_id}",
    response_model=InvoiceResponse,
    summary="Get invoice details",
)
def get_invoice(
    invoice_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return InvoiceService.get_invoice(db=db, invoice_id=invoice_id, current_user=current_user)


@router.patch(
    "/{invoice_id}",
    response_model=InvoiceResponse,
    summary="Update canonical fields on an unissued draft invoice",
)
def update_draft_invoice(
    invoice_id: uuid.UUID,
    payload: InvoiceDraftUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return InvoiceService.update_draft(
        db=db, invoice_id=invoice_id, payload=payload, current_user=current_user
    )


@router.post(
    "/{invoice_id}/issue",
    response_model=InvoiceResponse,
    summary="Issue a commercial invoice (finalize & establish receivable)",
)
def issue_invoice(
    invoice_id: uuid.UUID,
    payload: Optional[InvoiceIssueRequest] = Body(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return InvoiceService.issue_invoice(
        db=db,
        invoice_id=invoice_id,
        current_user=current_user,
        source_warehouse_id=payload.source_warehouse_id if payload else None,
    )


@router.post(
    "/{invoice_id}/void",
    response_model=InvoiceResponse,
    summary="Void an invoice under authorized rules",
)
def void_invoice(
    invoice_id: uuid.UUID,
    payload: InvoiceVoidRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return InvoiceService.void_invoice(
        db=db, invoice_id=invoice_id, payload=payload, current_user=current_user
    )


@router.delete(
    "/{invoice_id}",
    summary="Safely delete an unissued draft invoice without financial dependencies",
)
def delete_invoice(
    invoice_id: uuid.UUID,
    reason: Optional[str] = Query(None, description="Optional deletion reason recorded in audit log"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return InvoiceService.delete_invoice(
        db=db, invoice_id=invoice_id, current_user=current_user, reason=reason
    )


# ─── Credit Notes ─────────────────────────────────────────────────────────────

@router.post(
    "/credit-notes",
    response_model=CreditNoteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a credit note against an issued invoice",
)
def create_credit_note(
    payload: CreditNoteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return InvoiceService.create_credit_note(db=db, payload=payload, current_user=current_user)


# ─── Accounts Receivable & Aging ──────────────────────────────────────────────

@router.get(
    "/analytics/receivables",
    response_model=InvoiceAgingSummary,
    summary="Get Accounts Receivable breakdown and aging by distributor",
)
def get_receivables_aging(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return InvoiceService.get_receivables_summary(db=db, current_user=current_user)


@router.get(
    "/analytics/summary",
    response_model=InvoiceSummaryKPIs,
    summary="Get high-level invoice KPIs",
)
def get_invoice_kpis(
    start_date: Optional[date] = Query(None, description="Filter by start date"),
    end_date: Optional[date] = Query(None, description="Filter by end date"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return InvoiceService.get_summary_kpis(
        db=db, current_user=current_user, start_date=start_date, end_date=end_date
    )
