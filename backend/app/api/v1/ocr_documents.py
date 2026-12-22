"""
Phase 2K — OCR Invoice Automation API Router
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.ocr_document import (
    InvoiceDocument,
    InvoiceDocumentLine,
    InvoiceDocumentReviewLog,
    OCRProcessingJob,
)
from app.models.user import User
from app.schemas.ocr_document import (
    ConfirmOcrInvoiceRequest,
    ConfirmOcrInvoiceResponse,
    CreateDraftInvoiceRequest,
    InvoiceDocumentDetailResponse,
    InvoiceDocumentLineResponse,
    InvoiceDocumentLineUpdate,
    InvoiceDocumentResponse,
    InvoiceDocumentReviewRequest,
)
from app.services.document_intake_service import DocumentIntakeService

router = APIRouter(prefix="/ocr", tags=["ocr_invoices"])


def _check_ocr_access(current_user: User) -> None:
    """Enforces role-based document access boundaries."""
    if current_user.role == "marketing_manager":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Marketing Managers do not have access to invoice documents.",
        )


def _check_document_scoping(document: InvoiceDocument, current_user: User, db: Session) -> None:
    """Enforces organizational hierarchy scoping on individual documents."""
    if current_user.role == "admin":
        return

    if current_user.role == "rep":
        if document.submitted_by_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Representatives can only view their own submitted documents.",
            )
        return

    if current_user.role in ["business_unit_manager", "first_line_manager"]:
        from app.services.org_scope import get_scoped_flm_ids, get_scoped_rep_ids

        allowed_submitters = {current_user.id}
        allowed_submitters |= get_scoped_rep_ids(db, current_user, include_inactive=True) or set()
        allowed_submitters |= get_scoped_flm_ids(db, current_user, include_inactive=True) or set()
        if document.submitted_by_id not in allowed_submitters:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Document submitter is outside your organizational scope.",
            )
        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Access denied: unrecognized or unauthorized role.",
    )


def _ensure_ocr_enabled() -> None:
    from app.core.config import settings
    if not settings.OCR_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OCR is disabled in this environment",
        )


@router.post("/cache/clear")
def clear_ocr_cache(current_user: User = Depends(get_current_user)):
    """Clears the in-memory OCR result cache (admin only)."""
    _ensure_ocr_enabled()
    if current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required.")
    from app.services.ocr_engine import OCREngine
    cleared = OCREngine.clear_cache()
    return {"status": "cleared", "entries_cleared": cleared}


# ── 1. Document Upload ────────────────────────────────────────────────────────

@router.post("/upload", response_model=InvoiceDocumentDetailResponse, status_code=status.HTTP_201_CREATED)
async def upload_invoice_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    auto_process: bool = Query(True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _ensure_ocr_enabled()
    _check_ocr_access(current_user)

    file_bytes = await file.read()
    doc = DocumentIntakeService.save_uploaded_document(
        db=db,
        file_bytes=file_bytes,
        filename=file.filename or "invoice_upload",
        mime_type=file.content_type or "application/octet-stream",
        user_id=current_user.id,
        source="website",
        auto_process=auto_process,
        background_tasks=background_tasks,
    )
    return doc


# ── 2. List Documents ─────────────────────────────────────────────────────────

@router.get("/documents", response_model=List[InvoiceDocumentResponse])
def list_invoice_documents(
    status_filter: Optional[str] = Query(None, alias="status"),
    source_filter: Optional[str] = Query(None, alias="source"),
    search: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_ocr_access(current_user)

    q = db.query(InvoiceDocument)

    # Scoping
    if current_user.role == "rep":
        q = q.filter(InvoiceDocument.submitted_by_id == current_user.id)
    elif current_user.role in ["business_unit_manager", "first_line_manager"]:
        from app.services.org_scope import get_scoped_flm_ids, get_scoped_rep_ids

        allowed_submitters = {current_user.id}
        allowed_submitters |= get_scoped_rep_ids(db, current_user, include_inactive=True) or set()
        allowed_submitters |= get_scoped_flm_ids(db, current_user, include_inactive=True) or set()
        q = q.filter(InvoiceDocument.submitted_by_id.in_(allowed_submitters))

    if status_filter:
        q = q.filter(InvoiceDocument.status == status_filter)
    if source_filter:
        q = q.filter(InvoiceDocument.source == source_filter)
    if search:
        search_pat = f"%{search.strip()}%"
        q = q.filter(
            (InvoiceDocument.document_number.ilike(search_pat))
            | (InvoiceDocument.order_number.ilike(search_pat))
            | (InvoiceDocument.extracted_invoice_number.ilike(search_pat))
            | (InvoiceDocument.customer_name.ilike(search_pat))
            | (InvoiceDocument.seller_name.ilike(search_pat))
            | (InvoiceDocument.buyer_name.ilike(search_pat))
        )

    docs = q.order_by(InvoiceDocument.created_at.desc()).offset(offset).limit(limit).all()
    return docs


# ── 3. Document Details ───────────────────────────────────────────────────────

@router.get("/documents/{document_id}", response_model=InvoiceDocumentDetailResponse)
def get_invoice_document_details(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_ocr_access(current_user)
    doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Invoice document not found.")

    _check_document_scoping(doc, current_user, db)
    resp = InvoiceDocumentDetailResponse.model_validate(doc)
    resp.approval_validation = DocumentIntakeService.get_approval_validation(db, doc)
    return resp


@router.get("/documents/{document_id}/validation")
def get_document_approval_validation(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Returns structured approval blockers (mandatory) and warnings (optional)."""
    _check_ocr_access(current_user)
    doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Invoice document not found.")
    _check_document_scoping(doc, current_user, db)
    return DocumentIntakeService.get_approval_validation(db, doc)


@router.get("/documents/{document_id}/customer-candidates")
def get_document_customer_candidates(
    document_id: uuid.UUID,
    query: Optional[str] = Query(None),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Returns ranked active customer/account candidates (HCO, Distributor, Warehouse) with match explanations."""
    _check_ocr_access(current_user)
    doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Invoice document not found.")
    _check_document_scoping(doc, current_user, db)
    from app.services.document_validation_service import DocumentValidationService
    q_text = query if query is not None else (doc.customer_name or doc.buyer_name or "")
    return {
        "raw_ocr_customer": (doc.extra_fields or {}).get("raw_ocr_customer_name") or doc.customer_name or doc.buyer_name,
        "candidates": DocumentValidationService.rank_customer_candidates(db, q_text, limit=limit),
    }


@router.get("/documents/{document_id}/lines/{line_id}/product-candidates")
def get_line_product_candidates(
    document_id: uuid.UUID,
    line_id: uuid.UUID,
    query: Optional[str] = Query(None),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Returns ranked active catalog product candidates with strength/package-size/dosage-form conflict flags."""
    _check_ocr_access(current_user)
    doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Invoice document not found.")
    _check_document_scoping(doc, current_user, db)
    line = db.query(InvoiceDocumentLine).filter(InvoiceDocumentLine.id == line_id, InvoiceDocumentLine.document_id == document_id).first()
    if not line:
        raise HTTPException(status_code=404, detail="Invoice document line not found.")
    from app.services.document_validation_service import DocumentValidationService
    q_text = query if query is not None else (line.product_name or line.description or "")
    return {
        "raw_ocr_description": (line.extra_fields or {}).get("raw_ocr_product_name") or line.product_name or line.description,
        "candidates": DocumentValidationService.rank_product_candidates(db, q_text, product_code=line.product_code, limit=limit),
    }


# ── 4. Secure File Download / Preview ─────────────────────────────────────────

@router.get("/documents/{document_id}/file")
def get_document_file(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_ocr_access(current_user)
    doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Invoice document not found.")

    _check_document_scoping(doc, current_user, db)

    if not os.path.exists(doc.file_path):
        raise HTTPException(status_code=404, detail="Underlying document file not found on disk.")

    return FileResponse(
        path=doc.file_path,
        media_type=doc.mime_type,
        filename=doc.original_filename,
    )


# ── 5. Human Review & Correction ──────────────────────────────────────────────

@router.post("/documents/{document_id}/review", response_model=InvoiceDocumentDetailResponse)
def review_invoice_document(
    document_id: uuid.UUID,
    payload: InvoiceDocumentReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_ocr_access(current_user)
    doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Invoice document not found.")

    _check_document_scoping(doc, current_user, db)

    updated_doc = DocumentIntakeService.review_document(
        db=db,
        document_id=doc.id,
        action=payload.action,
        reviewer=current_user,
        updates=payload.updates,
        rejection_reason=payload.rejection_reason,
    )
    resp = InvoiceDocumentDetailResponse.model_validate(updated_doc)
    resp.approval_validation = DocumentIntakeService.get_approval_validation(db, updated_doc)
    return resp


@router.post("/documents/{document_id}/revalidate", response_model=InvoiceDocumentDetailResponse)
def revalidate_invoice_document(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Safely recalculates and persists validation_errors and validation_warnings using the current validator
    without approving, issuing, or altering original OCR extraction or human corrections.
    """
    _check_ocr_access(current_user)
    doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Invoice document not found.")
    _check_document_scoping(doc, current_user, db)
    updated_doc = DocumentIntakeService.revalidate_document(
        db=db,
        document_id=doc.id,
        actor=current_user,
    )
    resp = InvoiceDocumentDetailResponse.model_validate(updated_doc)
    resp.approval_validation = DocumentIntakeService.get_approval_validation(db, updated_doc)
    return resp


@router.patch("/documents/{document_id}/lines/{line_id}", response_model=InvoiceDocumentLineResponse)
def patch_invoice_document_line(
    document_id: uuid.UUID,
    line_id: uuid.UUID,
    payload: InvoiceDocumentLineUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_ocr_access(current_user)
    doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Invoice document not found.")
    _check_document_scoping(doc, current_user, db)
    return DocumentIntakeService.patch_document_line(
        db=db,
        document_id=document_id,
        line_id=line_id,
        updates=payload.model_dump(exclude_unset=True),
        reviewer=current_user,
    )


@router.post("/documents/{document_id}/reprocess-hybrid", response_model=InvoiceDocumentDetailResponse)
def reprocess_hybrid_ocr(
    document_id: uuid.UUID,
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Explicitly runs secondary Gemini Vision extraction on the selected document only,
    reconciles with existing EasyOCR results, and stores metadata in extra_fields['reconciliation'].
    Never auto-approves or creates invoices/Cash-In.
    """
    _ensure_ocr_enabled()
    _check_ocr_access(current_user)
    if current_user.role not in ("admin", "business_unit_manager"):
        raise HTTPException(status_code=403, detail="Insufficient role for external hybrid OCR.")
    if not payload or payload.get("confirm_external_ai") is not True:
        raise HTTPException(status_code=400, detail="Explicit confirm_external_ai=true is required.")

    from app.core.config import settings
    if not settings.OCR_EXTERNAL_ENABLED or not settings.GEMINI_ENABLED:
        raise HTTPException(status_code=403, detail="External Gemini Vision processing is disabled.")
    if not settings.GEMINI_API_KEY:
        raise HTTPException(status_code=503, detail="GEMINI_API_KEY is not configured.")

    doc = DocumentIntakeService.get_document(db=db, document_id=document_id, current_user=current_user)
    from pathlib import Path
    file_path = Path(doc.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Source document file not found.")

    from app.services.invoice_ocr.gemini_vision import GeminiVisionService
    from app.services.invoice_ocr.reconciler import reconcile_invoice

    gem_res = GeminiVisionService.extract_invoice(
        file_path.read_bytes(),
        doc.mime_type,
        explicit_opt_in=True,  # guarded above by confirm_external_ai=True
        document_ref=doc.document_number,
    )
    easy_hdr = {
        "order_number": doc.order_number,
        "supply_date": str(doc.supply_date) if doc.supply_date else None,
        "customer_name": doc.customer_name,
        "employee_name": doc.employee_name,
        "whatsapp": doc.whatsapp,
        "currency": doc.currency,
        "total_amount": str(doc.total_amount) if doc.total_amount is not None else None,
        "previous_account_balance": str(doc.previous_account_balance) if doc.previous_account_balance is not None else None,
        "current_account_balance": str(doc.current_account_balance) if doc.current_account_balance is not None else None,
    }
    easy_lines = [
        {
            "product_name": ln.product_name or ln.description,
            "quantity": str(ln.quantity) if ln.quantity is not None else None,
            "unit_price": str(ln.unit_price) if ln.unit_price is not None else None,
            "discount_value": str(ln.discount_value) if ln.discount_value is not None else None,
            "discount_type": ln.discount_type,
            "line_total": str(ln.line_total) if ln.line_total is not None else None,
            "batch_number": ln.batch_number,
            "expiry_date": str(ln.expiry_date) if ln.expiry_date else None,
            "registration_number": (ln.extra_fields or {}).get("registration_number"),
            "location": ln.location,
        }
        for ln in (doc.lines or [])
    ]
    rec = reconcile_invoice(easy_hdr, gem_res, easyocr_lines=easy_lines)
    existing_extra = dict(doc.extra_fields or {})
    existing_extra["reconciliation"] = rec
    existing_extra["external_used"] = True
    existing_extra["external_provider"] = "gemini"
    doc.extra_fields = existing_extra
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(doc, "extra_fields")
    db.commit()
    db.refresh(doc)
    return doc


@router.post("/documents/{document_id}/reprocess-paddle-test", response_model=InvoiceDocumentDetailResponse)
def reprocess_paddle_test(
    document_id: uuid.UUID,
    lang: str = Query("ar", pattern="^(ar|en)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Test-only isolated PaddleOCR 2.9.1 endpoint (disabled by default)."""
    _ensure_ocr_enabled()
    _check_ocr_access(current_user)
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin role required for PaddleOCR test path.")
    from app.core.config import settings
    if not settings.PADDLE_TEST_ENABLED:
        raise HTTPException(status_code=403, detail="PaddleOCR test path is disabled.")

    doc = DocumentIntakeService.get_document(db=db, document_id=document_id, current_user=current_user)
    from pathlib import Path
    file_path = Path(doc.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Source document file not found.")

    from app.services.invoice_ocr.paddle_worker_adapter import PaddleWorkerAdapter
    from sqlalchemy.orm.attributes import flag_modified

    suffix = file_path.suffix or ".png"
    res = PaddleWorkerAdapter.run_ocr(file_path.read_bytes(), suffix=suffix, lang=lang)
    existing_extra = dict(doc.extra_fields or {})
    existing_extra["paddle_test"] = res
    doc.extra_fields = existing_extra
    flag_modified(doc, "extra_fields")
    db.commit()
    db.refresh(doc)
    return doc


@router.delete("/documents/{document_id}")
def delete_invoice_document(
    document_id: uuid.UUID,
    reason: Optional[str] = Query(None, description="Optional deletion reason recorded in audit log"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_ocr_access(current_user)
    return DocumentIntakeService.delete_document(
        db=db,
        document_id=document_id,
        actor=current_user,
        reason=reason,
    )


@router.get("/employees")
def list_ocr_employees(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Returns active approved employees for matching `الموظف` during OCR review."""
    _check_ocr_access(current_user)
    users_q = db.query(User).filter(User.is_active.is_(True), User.approval_status == "approved")
    if current_user.role in ("business_unit_manager", "first_line_manager"):
        from app.services.org_scope import get_scoped_flm_ids, get_scoped_rep_ids

        allowed_ids = {current_user.id}
        allowed_ids |= get_scoped_rep_ids(db, current_user, include_inactive=False) or set()
        allowed_ids |= get_scoped_flm_ids(db, current_user, include_inactive=False) or set()
        users_q = users_q.filter(User.id.in_(allowed_ids))
    users = users_q.order_by(User.full_name.asc()).all()
    return [
        {
            "id": str(u.id),
            "full_name": u.full_name,
            "role": u.role,
            "phone": u.phone,
        }
        for u in users
    ]


@router.get("/customers")
def list_ocr_customers(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Returns active Distributors, Distributor Warehouses, and HCOs for customer account matching."""
    _check_ocr_access(current_user)
    from app.models.hco import HCO
    from app.models.sell_out import Distributor, DistributorWarehouse

    dists = db.query(Distributor).filter(Distributor.is_active.is_(True)).order_by(Distributor.name.asc()).all()
    whs = (
        db.query(DistributorWarehouse)
        .filter(DistributorWarehouse.is_active.is_(True))
        .order_by(DistributorWarehouse.name.asc())
        .all()
    )
    hcos = db.query(HCO).filter(HCO.is_active.is_(True)).order_by(HCO.name.asc()).all()
    return {
        "distributors": [
            {"id": str(d.id), "name": d.name, "name_ar": d.name_ar, "code": d.code}
            for d in dists
        ],
        "warehouses": [
            {
                "id": str(w.id),
                "distributor_id": str(w.distributor_id),
                "warehouse_name": w.name,
                "warehouse_code": w.code,
            }
            for w in whs
        ],
        "hcos": [
            {"id": str(h.id), "name": h.name, "name_ar": h.name_ar}
            for h in hcos
        ],
    }


# ── 6. Explicit Draft Invoice Conversion ──────────────────────────────────────

@router.post("/documents/{document_id}/create-draft-invoice", status_code=status.HTTP_201_CREATED)
def convert_document_to_draft_invoice(
    document_id: uuid.UUID,
    payload: CreateDraftInvoiceRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _check_ocr_access(current_user)
    if current_user.role not in ["admin", "business_unit_manager", "first_line_manager"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to create draft invoices.",
        )

    draft_inv = DocumentIntakeService.create_draft_invoice_from_document(
        db=db,
        document_id=document_id,
        distributor_id=payload.distributor_id,
        order_id=payload.order_id,
        creator=current_user,
        hco_id=payload.hco_id,
        distributor_warehouse_id=payload.distributor_warehouse_id,
    )
    return {
        "status": "success",
        "draft_invoice_id": str(draft_inv.id),
        "invoice_number": draft_inv.invoice_number,
        "message": f"Draft invoice '{draft_inv.invoice_number}' created successfully.",
    }


@router.post("/documents/{document_id}/confirm-invoice", response_model=ConfirmOcrInvoiceResponse, status_code=status.HTTP_201_CREATED)
def confirm_ocr_document_to_invoice(
    document_id: uuid.UUID,
    payload: Optional[ConfirmOcrInvoiceRequest] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Confirms OCR review and creates a real commercial Invoice in 'draft' (Pending Approval) status.
    Idempotent on repeated clicks; never silently approves/issues the invoice.
    """
    _check_ocr_access(current_user)
    doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Invoice document not found.")
    _check_document_scoping(doc, current_user, db)
    return DocumentIntakeService.confirm_document_to_invoice(
        db=db,
        document_id=document_id,
        actor=current_user,
        updates=payload.updates if payload else None,
    )
