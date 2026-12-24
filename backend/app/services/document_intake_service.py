"""
Phase 2K — Invoice Document Intake, Storage & Review Service

Handles:
- Safe file validation (mime types, magic bytes, file traversal protection, size limits)
- Secure local storage outside web directories
- Background/synchronous OCR execution and processing jobs
- Human review, correction, approval, and rejection workflows
- Audit logging of all decisions and corrections
- Optional explicit conversion of approved documents into Draft Invoices
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import time
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.cash_in import CashReceiptAllocation
from app.models.hco import HCO
from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.invoice import Invoice, InvoiceLine
from app.models.ocr_document import (
    InvoiceDocument,
    InvoiceDocumentLine,
    InvoiceDocumentReviewLog,
    OCRProcessingJob,
)
from app.models.sell_in import SellInOrder
from app.models.sell_out import Distributor, DistributorWarehouse
from app.models.user import User
from app.models.warehouse import Warehouse
from app.schemas.inventory import StockMovementIssueCreate
from app.schemas.invoice import InvoiceVoidRequest
from app.services.audit_service import log_action
from app.services.document_validation_service import DocumentValidationService
from app.services.inventory_service import InventoryService
from app.services.invoice_service import InvoiceService, generate_draft_invoice_ref
from app.services.ocr_engine import ExtractedInvoiceData, OCREngine

logger = logging.getLogger("navigen.document_intake")

# Private storage directory outside public web root
from app.core.config import settings

DEFAULT_UPLOAD_ROOT_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "uploads", "invoices")
)
UPLOAD_ROOT_DIR = os.path.abspath(settings.UPLOAD_ROOT_DIR) if settings.UPLOAD_ROOT_DIR else DEFAULT_UPLOAD_ROOT_DIR

ALLOWED_MIME_TYPES = {
    "application/pdf": [b"%PDF"],
    "image/jpeg": [b"\xff\xd8\xff"],
    "image/jpg": [b"\xff\xd8\xff"],
    "image/png": [b"\x89PNG\r\n\x1a\n"],
    "text/csv": [],
    "application/csv": [],
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [b"PK\x03\x04"],
}

MAX_FILE_SIZE_BYTES = 20 * 1024 * 1024  # 20 MB


class DocumentIntakeService:
    """Authoritative document intake, security validation, and review manager."""

    # ── 1. File Validation & Secure Ingestion ──────────────────────────────────

    @classmethod
    def validate_file(cls, file_bytes: bytes, filename: str, mime_type: str) -> Tuple[str, str]:
        """Validates file format by magic bytes/content, size, and filename security."""
        if not file_bytes:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")

        if len(file_bytes) > MAX_FILE_SIZE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File exceeds maximum allowed size of {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB.",
            )

        # Sanitize extension (accept .jfif/.jpe as JPEG)
        _, ext = os.path.splitext(filename)
        ext = ext.lower().strip()
        allowed_exts = {".pdf", ".jpg", ".jpeg", ".jfif", ".jpe", ".png", ".csv", ".xlsx"}

        # Detect authoritative type from magic bytes first (never trust client MIME/extension blindly)
        detected_mime: Optional[str] = None
        if file_bytes.startswith(b"%PDF"):
            detected_mime = "application/pdf"
        elif file_bytes.startswith(b"\xff\xd8\xff"):
            detected_mime = "image/jpeg"
        elif file_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            detected_mime = "image/png"
        elif file_bytes.startswith(b"PK\x03\x04") and ext == ".xlsx":
            detected_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

        normalized_mime = mime_type.lower().split(";")[0].strip()
        if normalized_mime == "image/jpg":
            normalized_mime = "image/jpeg"

        if detected_mime is not None:
            # Signature matched a known safe binary format; allow generic/alias extensions & MIME
            if ext and ext not in allowed_exts:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unsupported file extension '{ext}'. Allowed extensions: .pdf, .jpg, .jpeg, .jfif, .jpe, .png, .csv, .xlsx",
                )
            normalized_mime = detected_mime
        else:
            if ext not in allowed_exts:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unsupported file extension '{ext}'. Allowed extensions: .pdf, .jpg, .jpeg, .jfif, .jpe, .png, .csv, .xlsx",
                )
            if normalized_mime == "application/csv" or (
                ext == ".csv" and normalized_mime in ("text/plain", "application/octet-stream", "application/vnd.ms-excel")
            ):
                normalized_mime = "text/csv"
            if normalized_mime not in ALLOWED_MIME_TYPES:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unsupported MIME type '{mime_type}'.",
                )
            if normalized_mime != "text/csv" or b"\x00" in file_bytes[:4096]:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="File content does not match the expected file signature/magic bytes.",
                )

        # Clean filename to prevent path traversal
        safe_filename = re.sub(r"[^A-Za-z0-9_.\-]", "_", os.path.basename(filename))
        return normalized_mime, safe_filename

    @classmethod
    def save_uploaded_document(
        cls,
        db: Session,
        file_bytes: bytes,
        filename: str,
        mime_type: str,
        user_id: uuid.UUID,
        source: str = "website",
        auto_process: bool = True,
        background_tasks: Optional[Any] = None,
    ) -> InvoiceDocument:
        """Stores the original document securely and initializes the extraction workflow."""
        validated_mime, safe_name = cls.validate_file(file_bytes, filename, mime_type)

        # Calculate SHA-256 hash for duplicate check
        file_hash = hashlib.sha256(file_bytes).hexdigest()

        existing_dup = (
            db.query(InvoiceDocument)
            .filter(InvoiceDocument.file_hash == file_hash)
            .order_by(InvoiceDocument.created_at.desc())
            .first()
        )
        if existing_dup:
            uploader = db.query(User).filter(User.id == user_id).first()
            dup_owner = db.query(User).filter(User.id == existing_dup.submitted_by_id).first()
            can_inspect_dup = True
            if uploader and uploader.role == "rep" and existing_dup.submitted_by_id != user_id:
                can_inspect_dup = False
            elif uploader and uploader.role == "business_unit_manager":
                from app.services.org_scope import get_scoped_rep_ids

                allowed_ids = {uploader.id}
                allowed_ids |= get_scoped_rep_ids(db, uploader, include_inactive=True) or set()
                if existing_dup.submitted_by_id not in allowed_ids:
                    can_inspect_dup = False

            if can_inspect_dup:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "DUPLICATE_DOCUMENT",
                        "message": (
                            f"Duplicate document detected: Identical file already uploaded as "
                            f"{existing_dup.document_number} (status: {existing_dup.status}). "
                            f"No new document or processing job was created."
                        ),
                        "existing_document_id": str(existing_dup.id),
                        "existing_document_number": existing_dup.document_number,
                        "existing_status": existing_dup.status,
                    },
                )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "DUPLICATE_DOCUMENT",
                    "message": "Duplicate document detected in another workspace. No new document was created.",
                },
            )

        # Date-based subdirectory storage
        date_folder = datetime.now(timezone.utc).strftime("%Y%m%d")
        target_dir = os.path.join(UPLOAD_ROOT_DIR, date_folder)
        os.makedirs(target_dir, exist_ok=True)

        doc_uuid = uuid.uuid4()
        storage_filename = f"{doc_uuid}_{safe_name}"
        full_path = os.path.join(target_dir, storage_filename)

        with open(full_path, "wb") as f:
            f.write(file_bytes)

        # Generate unique document tracking number
        doc_number = f"DOC-{date_folder}-{str(doc_uuid)[:8].upper()}"

        doc = InvoiceDocument(
            id=doc_uuid,
            document_number=doc_number,
            file_path=full_path,
            original_filename=safe_name,
            file_size_bytes=len(file_bytes),
            file_hash=file_hash,
            mime_type=validated_mime,
            source=source,
            status="queued" if auto_process else "uploaded",
            submitted_by_id=user_id,
        )
        db.add(doc)
        db.flush()

        # Initial audit log
        cls._log_review_action(
            db=db,
            document_id=doc.id,
            action="uploaded",
            actor_id=user_id,
            notes=f"Document uploaded via {source}. File size: {len(file_bytes)} bytes.",
        )
        db.commit()

        if auto_process:
            if background_tasks is not None:
                background_tasks.add_task(cls.process_ocr_job_background, doc.id)
            else:
                cls.process_ocr_job(db, doc.id)
                db.refresh(doc)

        return doc

    @classmethod
    def process_ocr_job_background(cls, document_id: uuid.UUID) -> None:
        """Runs OCR extraction in a background task with its own isolated DB session."""
        from app.db.session import SessionLocal
        bg_db = SessionLocal()
        try:
            cls.process_ocr_job(bg_db, document_id)
        finally:
            bg_db.close()

    @classmethod
    def recover_interrupted_jobs(cls, db: Session, include_recent: bool = False) -> int:
        """Mark jobs left in pending/running as interrupted and move their docs to failed so a human can retry."""
        from datetime import timedelta
        from app.core.config import settings

        cutoff = datetime.now(timezone.utc) - timedelta(seconds=2 * settings.OCR_TIMEOUT_SECONDS)
        stuck_jobs = db.query(OCRProcessingJob).filter(
            OCRProcessingJob.job_status.in_(["pending", "running"])
        ).all()
        count = 0
        for job in stuck_jobs:
            ref_time = job.started_at or job.created_at
            if ref_time and ref_time.tzinfo is None:
                ref_time = ref_time.replace(tzinfo=timezone.utc)
            if not include_recent and ref_time and ref_time > cutoff:
                continue
            job.job_status = "interrupted"
            job.error_message = "Job interrupted by server restart."
            job.completed_at = datetime.now(timezone.utc)
            doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == job.document_id).first()
            if doc and doc.status in ("queued", "processing"):
                doc.status = "failed"
            count += 1
        if count:
            db.commit()
        return count

    # ── 2. Background / Synchronous OCR Processing ────────────────────────────

    @classmethod
    def process_ocr_job(
        cls,
        db: Session,
        document_id: uuid.UUID,
        bypass_cache: bool = False,
    ) -> InvoiceDocument:
        """Runs the OCR pipeline and validation on an intake document."""
        doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == document_id).first()
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found.")

        # Prevent duplicate concurrent OCR jobs for the same document
        existing_running = (
            db.query(OCRProcessingJob)
            .filter(
                OCRProcessingJob.document_id == doc.id,
                OCRProcessingJob.job_status == "running",
            )
            .first()
        )
        if existing_running is not None:
            logger.info("Skipping duplicate OCR job for document %s (already running).", document_id)
            return doc

        from app.core.config import settings
        next_attempt = (
            db.query(func.max(OCRProcessingJob.attempt_number))
            .filter(OCRProcessingJob.document_id == doc.id)
            .scalar()
            or 0
        ) + 1
        doc.status = "processing"
        job = OCRProcessingJob(
            document_id=doc.id,
            job_status="running",
            ocr_engine=settings.OCR_ENGINE,
            attempt_number=next_attempt,
            started_at=datetime.now(timezone.utc),
        )
        db.add(job)
        db.commit()

        prev_notified_at = (doc.extra_fields or {}).get("manager_review_notified_at")
        start_time = time.time()
        try:
            with open(doc.file_path, "rb") as f:
                file_bytes = f.read()

            from app.core.config import settings
            if settings.OCR_ENGINE == "invoice_ocr":
                if not settings.OCR_EXTERNAL_ENABLED:
                    raise RuntimeError(
                        "OCR_ENGINE='invoice_ocr' is disabled by OCR_EXTERNAL_ENABLED=false."
                    )
                from app.services.invoice_ocr.extractor import extract, DEFAULT_MODELS
                from app.services.invoice_ocr.normalize import normalize
                from app.services.invoice_ocr.invoice_schema import validate as validate_invoice
                from app.services.invoice_ocr.arabic import normalize_arabic
                from app.models.product import Product
                from rapidfuzz import fuzz

                model_name = settings.OCR_MODEL or DEFAULT_MODELS.get(settings.OCR_BACKEND, "")
                job.ocr_engine = f"{settings.OCR_BACKEND}:{model_name}"[:50]
                raw_inv = extract(
                    file_bytes,
                    doc.mime_type,
                    backend=settings.OCR_BACKEND,
                    model=settings.OCR_MODEL or None,
                    # Operator explicitly selected OCR_ENGINE=invoice_ocr (external) for this deployment.
                    explicit_opt_in=True,
                    document_ref=doc.document_number,
                )
                inv, norm_warnings = normalize(raw_inv)
                val_errors = validate_invoice(inv)
                val_warnings = []

                doc.order_number = inv.order_number
                doc.extracted_invoice_number = inv.order_number
                doc.purchase_order_ref = None
                doc.supplier_id = "NAVIGEN_PHARM"
                doc.supplier_name = "Navigen Pharm"
                doc.seller_name = "Navigen Pharm"
                doc.supply_date = inv.supply_date
                doc.extracted_invoice_date = inv.supply_date
                doc.extracted_due_date = None
                doc.employee_name = inv.employee_name
                doc.total_amount = inv.order_total
                doc.tax_amount = inv.tax
                doc.previous_account_balance = inv.previous_balance
                doc.current_account_balance = inv.current_balance
                doc.overall_confidence = None
                doc.raw_text = raw_inv.model_dump_json().replace("\x00", "")
                doc.raw_extraction = {
                    "engine_name": job.ocr_engine,
                    "engine_version": model_name,
                    "preprocessing": {
                        "mime_type": doc.mime_type,
                        "external": True,
                        "backend": settings.OCR_BACKEND,
                    },
                    "page_count": doc.page_count,
                    "raw_text": doc.raw_text,
                    "blocks": [
                        {
                            "text": getattr(it, "product_name", "") or "",
                            "label": "line_item",
                            "bbox": None,
                        }
                        for it in (raw_inv.items or [])
                    ],
                }
                doc.extra_fields = {
                    "external_used": True,
                    "external_provider": settings.OCR_BACKEND,
                    "engine_used": job.ocr_engine,
                    "barcode_number": inv.barcode_number,
                    "employee_name": inv.employee_name,
                    "previous_balance": str(inv.previous_balance) if inv.previous_balance is not None else None,
                    "current_balance": str(inv.current_balance) if inv.current_balance is not None else None,
                    "detected_seller_name": inv.supplier_name,
                }

                db.query(InvoiceDocumentLine).filter(InvoiceDocumentLine.document_id == doc.id).delete()
                products = db.query(Product).all()
                lines_to_add: List[InvoiceDocumentLine] = []
                for idx, item in enumerate(inv.items, start=1):
                    disc_pct = item.discount_value if item.discount_kind == "percent" else None
                    disc_type = (
                        "percentage" if item.discount_kind == "percent"
                        else ("fixed" if item.discount_kind == "amount" else None)
                    )
                    disc_val = item.discount_value
                    disc_amt: Optional[Decimal] = None
                    if item.quantity is not None and item.unit_price is not None and item.line_total is not None:
                        gross = Decimal(str(item.quantity)) * Decimal(str(item.unit_price))
                        if item.bonus_quantity:
                            if gross - item.line_total >= Decimal("0"):
                                disc_amt = (gross - item.line_total).quantize(Decimal("0.01"))
                        else:
                            disc_amt = (gross - item.line_total).quantize(Decimal("0.01"))
                    elif item.discount_kind == "amount":
                        disc_amt = item.discount_value

                    matched_id = None
                    matched_score = None
                    if item.product_name and products:
                        q_norm = normalize_arabic(item.product_name)
                        best_score = 0.0
                        best_prod = None
                        for p in products:
                            score = fuzz.token_sort_ratio(q_norm, normalize_arabic(p.name or ""))
                            if score > best_score:
                                best_score = score
                                best_prod = p
                        if best_prod and best_score >= settings.OCR_PRODUCT_MATCH_THRESHOLD:
                            matched_id = best_prod.id
                            matched_score = Decimal(str(round(best_score, 2)))

                    lines_to_add.append(
                        InvoiceDocumentLine(
                            document_id=doc.id,
                            line_number=idx,
                            description=item.product_name,
                            product_name=item.product_name,
                            matched_product_id=matched_id,
                            match_confidence=matched_score,
                            batch_number=item.batch_no,
                            expiry_date=item.expiry_date,
                            location=item.location,
                            quantity=item.quantity,
                            unit_price=item.unit_price,
                            discount=disc_amt,
                            discount_percent=disc_pct,
                            discount_value=disc_val,
                            discount_type=disc_type,
                            line_total=item.line_total,
                            line_confidence=None,
                            extra_fields={
                                "location": item.location,
                                "bonus_quantity": str(item.bonus_quantity) if item.bonus_quantity is not None else None,
                            },
                        )
                    )

                errors_v, warnings_v = DocumentValidationService.validate_and_match(db, doc, lines_to_add)
                doc.validation_errors = list(dict.fromkeys(val_errors + errors_v))
                doc.validation_warnings = list(dict.fromkeys(norm_warnings + val_warnings + warnings_v))
                has_incomplete_lines = any(
                    ln.quantity is None or ln.unit_price is None or ln.line_total is None
                    for ln in lines_to_add
                )
                if has_incomplete_lines or doc.validation_errors:
                    doc.extra_fields = {**(doc.extra_fields or {}), "needs_review": True}
                db.add_all(lines_to_add)
                doc.status = "needs_review"
                elapsed_ms = int((time.time() - start_time) * 1000)
                job.job_status = "completed"
                job.execution_time_ms = elapsed_ms
                job.completed_at = datetime.now(timezone.utc)
                cls._log_review_action(
                    db=db,
                    document_id=doc.id,
                    action="extracted",
                    actor_id=doc.submitted_by_id,
                    notes=f"invoice_ocr extracted {len(lines_to_add)} line items in {elapsed_ms}ms.",
                )
                if prev_notified_at:
                    doc.extra_fields = {**(doc.extra_fields or {}), "manager_review_notified_at": prev_notified_at}
                db.commit()
                cls._notify_managers_for_review(db, doc)
                return doc

            extracted: ExtractedInvoiceData = OCREngine.extract_document(
                file_bytes=file_bytes,
                mime_type=doc.mime_type,
                filename=doc.original_filename,
                bypass_cache=bypass_cache,
            )

            # Update document header using canonical schema (Navigen Pharm fixed supplier)
            order_num = getattr(extracted, "order_number", None) or extracted.invoice_number
            supply_dt = getattr(extracted, "supply_date", None) or extracted.invoice_date
            cust_name = getattr(extracted, "customer_name", None) or extracted.buyer_name

            doc.order_number = order_num
            doc.extracted_invoice_number = order_num
            doc.supplier_id = "NAVIGEN_PHARM"
            doc.supplier_name = "Navigen Pharm"
            doc.seller_name = "Navigen Pharm"
            doc.supply_date = supply_dt
            doc.extracted_invoice_date = supply_dt
            doc.extracted_due_date = None
            doc.employee_name = getattr(extracted, "employee_name", None)
            doc.whatsapp = getattr(extracted, "whatsapp", None)
            doc.customer_name = cust_name
            doc.buyer_name = cust_name
            doc.previous_account_balance = getattr(extracted, "previous_account_balance", None)
            doc.current_account_balance = getattr(extracted, "current_account_balance", None)

            doc.seller_tax_id = extracted.seller_tax_id
            doc.buyer_tax_id = extracted.buyer_tax_id
            doc.currency = extracted.currency or "EGP"
            doc.payment_terms = extracted.payment_terms
            doc.purchase_order_ref = extracted.purchase_order_ref
            doc.subtotal = extracted.subtotal
            doc.discount_total = extracted.discount_total
            doc.taxable_amount = extracted.taxable_amount
            doc.tax_amount = extracted.tax_amount
            doc.additional_charges = extracted.additional_charges
            doc.total_amount = extracted.total_amount
            doc.amount_paid = extracted.amount_paid
            doc.remaining_balance = extracted.remaining_balance
            doc.overall_confidence = extracted.overall_confidence
            doc.field_confidences = extracted.field_confidences
            extra_map = dict(extracted.extra_fields or {})
            if extracted.seller_name:
                extra_map["detected_seller_name"] = extracted.seller_name
            doc.extra_fields = extra_map
            doc.raw_text = (extracted.raw_text or "").replace("\x00", "")
            doc.raw_extraction = getattr(extracted, "raw_extraction", None) or {
                "engine_name": extracted.engine_used,
                "engine_version": (extracted.extra_fields or {}).get("engine_version"),
                "preprocessing": {},
                "page_count": extracted.page_count,
                "raw_text": doc.raw_text,
                "blocks": [],
            }
            doc.page_count = extracted.page_count
            job.ocr_engine = (extracted.engine_used or settings.OCR_ENGINE)[:50]
            extra_map["engine_used"] = job.ocr_engine
            doc.extra_fields = extra_map
            logger.info("OCR_DOCUMENT_PROCESSED doc_id=%s engine_used=%s", doc.id, job.ocr_engine)

            # Clear existing lines if any
            db.query(InvoiceDocumentLine).filter(InvoiceDocumentLine.document_id == doc.id).delete()

            lines_to_add: List[InvoiceDocumentLine] = []
            for item in extracted.lines:
                prod_label = getattr(item, "product_name", None) or item.description
                line_obj = InvoiceDocumentLine(
                    document_id=doc.id,
                    line_number=item.line_number,
                    description=prod_label,
                    product_name=prod_label,
                    product_code=item.product_code,
                    batch_number=item.batch_number,
                    expiry_date=item.expiry_date,
                    location=getattr(item, "location", None),
                    quantity=item.quantity,
                    unit_of_measure=item.unit_of_measure,
                    unit_price=item.unit_price,
                    discount=item.discount,
                    discount_percent=item.discount_percent,
                    discount_value=getattr(item, "discount_value", None),
                    discount_type=getattr(item, "discount_type", None),
                    tax_rate=item.tax_rate,
                    tax_amount=item.tax_amount,
                    line_subtotal=item.line_subtotal,
                    line_total=item.line_total,
                    line_confidence=item.confidence,
                    extra_fields=dict(item.extra_fields or {}),
                )
                lines_to_add.append(line_obj)

            # Run Authoritative Validation & Catalog Matching (preserving invoice_validator errors/warnings)
            errors, warnings = DocumentValidationService.validate_and_match(db, doc, lines_to_add)
            ext_errors = list(getattr(extracted, "validation_errors", None) or [])
            ext_warnings = list(getattr(extracted, "validation_warnings", None) or [])
            doc.validation_errors = list(dict.fromkeys(ext_errors + errors))
            doc.validation_warnings = list(dict.fromkeys(ext_warnings + warnings))

            db.add_all(lines_to_add)

            # Status routing: never auto-approve; flag needs_review if errors, incomplete lines, low confidence, or validator flagged it
            has_incomplete_lines = any(
                ln.quantity is None or ln.unit_price is None or ln.line_total is None
                for ln in lines_to_add
            )
            needs_review = (
                bool((doc.extra_fields or {}).get("needs_review"))
                or bool(doc.validation_errors)
                or has_incomplete_lines
                or doc.overall_confidence is None
                or float(doc.overall_confidence) < settings.OCR_REVIEW_CONFIDENCE_THRESHOLD
            )
            doc.extra_fields = {**(doc.extra_fields or {}), "needs_review": needs_review}
            if prev_notified_at:
                doc.extra_fields = {**doc.extra_fields, "manager_review_notified_at": prev_notified_at}
            doc.status = "needs_review"

            # Finalize Job
            elapsed_ms = int((time.time() - start_time) * 1000)
            job.job_status = "completed"
            job.execution_time_ms = elapsed_ms
            job.completed_at = datetime.now(timezone.utc)

            cls._log_review_action(
                db=db,
                document_id=doc.id,
                action="extracted",
                actor_id=doc.submitted_by_id,
                notes=f"OCR extracted {len(lines_to_add)} line items with {doc.overall_confidence}% confidence in {elapsed_ms}ms.",
            )
            db.commit()
            cls._notify_managers_for_review(db, doc)

        except Exception as e:
            db.rollback()
            logger.error(f"OCR Job failed for document {document_id}: {e}", exc_info=True)
            elapsed_ms = int((time.time() - start_time) * 1000)
            doc.status = "failed"
            job.job_status = "failed"
            job.error_message = str(e)
            job.execution_time_ms = elapsed_ms
            job.completed_at = datetime.now(timezone.utc)
            db.commit()

        return doc

    # ── 3. Human Review & Corrections Workflow ────────────────────────────────

    @classmethod
    def review_document(
        cls,
        db: Session,
        document_id: uuid.UUID,
        action: str,
        reviewer: User,
        updates: Optional[Dict[str, Any]] = None,
        rejection_reason: Optional[str] = None,
    ) -> InvoiceDocument:
        """
        Human reviewer action: approve, reject, or correct.
        Audit logs every change and strictly preserves financial isolation.
        """
        doc = (
            db.query(InvoiceDocument)
            .filter(InvoiceDocument.id == document_id)
            .with_for_update()
            .first()
        )
        if not doc:
            raise HTTPException(status_code=404, detail="Invoice document not found.")

        from app.services.org_scope import has_effective_page, has_effective_permission

        # Permissions check: Admin, manager, or user explicitly granted invoice review/approval access
        if (
            reviewer.role not in ["admin", "business_unit_manager"]
            and not has_effective_permission(db, reviewer, "can_approve_invoices")
            and not has_effective_page(db, reviewer, "Invoices")
            and not has_effective_page(db, reviewer, "Invoices & Sell-in")
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to review invoice documents.",
            )

        if action == "approve":
            if not has_effective_permission(db, reviewer, "can_approve_invoices"):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You do not have permission to approve invoice documents.",
                )
            if doc.posted_at is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Document has already been posted.",
                )
            if doc.status not in ["needs_review", "extracted"] and not cls._is_confirmed_draft_eligible(db, doc):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot approve document in '{doc.status}' status.",
                )
            # Single authoritative validation gate (blocks ambiguous discounts, tax/line/total mismatches,
            # inactive customers/products, missing warehouse/batch, and insufficient stock)
            approval_val = cls.get_approval_validation(db, doc)
            if not approval_val["can_approve"]:
                first_blocker = approval_val["blockers"][0]
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot approve document: {first_blocker['reason']}",
                )
            if doc.direction not in ("sale", "purchase"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Document direction ('sale' or 'purchase') is required before approval.",
                )
            if doc.total_amount is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot approve document while Grand Total amount is unresolved.",
                )
            if doc.validation_errors:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot approve document with unresolved validation errors: {doc.validation_errors[0]}",
                )
            cls._validate_counterparty_for_approval(db, doc)
            lines = list(doc.lines or [])
            if not lines:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot approve document without line items.",
                )
            incomplete_lines = [
                ln.line_number
                for ln in lines
                if ln.quantity is None or ln.unit_price is None or ln.line_total is None
            ]
            if incomplete_lines:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot approve document while line item(s) {incomplete_lines} have incomplete quantity, price, or total.",
                )
            sum_gross, sum_line_discounts, sum_line_tax, sum_lines = cls._aggregate_line_financials(lines)
            discount = (
                Decimal(str(doc.discount_total)).quantize(Decimal("0.01"))
                if doc.discount_total is not None
                else Decimal("0.00")
            )
            total_discount = (
                discount
                if (doc.discount_total is not None and discount > Decimal("0.00"))
                else sum_line_discounts
            )
            tax = (
                Decimal(str(doc.tax_amount)).quantize(Decimal("0.01"))
                if doc.tax_amount is not None
                else Decimal("0.00")
            )
            vat_inclusive = bool((doc.extra_fields or {}).get("vat_inclusive_lines"))
            effective_tax = Decimal("0.00") if (vat_inclusive and sum_line_tax == Decimal("0.00")) else (
                tax if tax > Decimal("0.00") else sum_line_tax
            )
            if doc.subtotal is not None:
                printed_subtotal = Decimal(str(doc.subtotal)).quantize(Decimal("0.01"))
                gross_diff = abs(sum_gross - printed_subtotal)
                if gross_diff >= Decimal("0.01"):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Cannot approve document: subtotal equation failed "
                            f"(sum of qty*price {sum_gross} != printed subtotal {printed_subtotal}, "
                            f"off by {gross_diff})."
                        ),
                    )
                has_line_discounts = abs(sum_gross - sum_lines) >= Decimal("0.01")
                if sum_line_discounts > Decimal("0.00"):
                    expected_net_lines = (printed_subtotal - sum_line_discounts + sum_line_tax).quantize(Decimal("0.01"))
                elif has_line_discounts:
                    expected_net_lines = (printed_subtotal - total_discount).quantize(Decimal("0.01"))
                else:
                    expected_net_lines = None
                if expected_net_lines is not None:
                    net_diff = abs(sum_lines - expected_net_lines)
                    if net_diff >= Decimal("0.01"):
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=(
                                f"Cannot approve document: net lines equation failed "
                                f"(sum of line totals {sum_lines} != expected net lines {expected_net_lines}, "
                                f"off by {net_diff})."
                            ),
                        )
                expected_grand = (printed_subtotal - total_discount + effective_tax).quantize(Decimal("0.01"))
                grand_formula_desc = f"subtotal {printed_subtotal} - discount {total_discount} + tax {effective_tax}"
            else:
                has_line_discounts = abs(sum_gross - sum_lines) >= Decimal("0.01")
                if sum_line_discounts > Decimal("0.00") or has_line_discounts:
                    invoice_level_disc = max(Decimal("0.00"), total_discount - sum_line_discounts)
                    expected_grand = (sum_lines - invoice_level_disc + (tax if sum_line_tax == Decimal("0.00") and not vat_inclusive else Decimal("0.00"))).quantize(Decimal("0.01"))
                    grand_formula_desc = f"sum of lines {sum_lines} - invoice discount {invoice_level_disc} + tax {effective_tax}"
                else:
                    expected_grand = (sum_lines - total_discount + effective_tax).quantize(Decimal("0.01"))
                    grand_formula_desc = f"sum of lines {sum_lines} - discount {total_discount} + tax {effective_tax}"
            invoice_total = Decimal(str(doc.total_amount)).quantize(Decimal("0.01"))
            grand_diff = abs(expected_grand - invoice_total)
            if grand_diff >= Decimal("0.01"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Cannot approve document: grand total equation failed "
                        f"({grand_formula_desc} = {expected_grand} "
                        f"!= grand total {invoice_total}, off by {grand_diff})."
                    ),
                )
            from app.core.config import settings
            if doc.direction == "sale" and settings.SALE_STOCK_SOURCE != "rep" and not doc.source_warehouse_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Source warehouse (source_warehouse_id) is required before approving a sale invoice.",
                )
            if doc.direction == "sale":
                cls._post_sale_document(db, doc, lines, reviewer)
            doc.status = "approved"
            doc.reviewed_by_id = reviewer.id
            doc.reviewed_at = datetime.now(timezone.utc)
            cls._log_review_action(
                db=db,
                document_id=doc.id,
                action="approved",
                actor_id=reviewer.id,
                notes="Document extraction approved by reviewer.",
            )

        elif action == "reopen":
            cls._reopen_document(db, doc, reviewer, reason=rejection_reason)

        elif action == "reject":
            if not rejection_reason or not rejection_reason.strip():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Rejection reason is mandatory when rejecting a document.",
                )
            doc.status = "rejected"
            doc.rejection_reason = rejection_reason.strip()
            doc.reviewed_by_id = reviewer.id
            doc.reviewed_at = datetime.now(timezone.utc)
            cls._log_review_action(
                db=db,
                document_id=doc.id,
                action="rejected",
                actor_id=reviewer.id,
                notes=f"Document rejected: {doc.rejection_reason}",
            )

        elif action == "correct":
            if doc.status == "approved" or doc.posted_at is not None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Approved or posted documents cannot be edited.",
                )
            if updates:
                cls._apply_corrections(db, doc, updates, reviewer)

        elif action == "revalidate":
            cls._revalidate_doc_in_tx(db, doc, reviewer)

        elif action == "retry":
            if doc.status in ("queued", "processing"):
                from datetime import timedelta
                from app.core.config import settings
                cutoff = datetime.now(timezone.utc) - timedelta(seconds=2 * settings.OCR_TIMEOUT_SECONDS)
                running_job = (
                    db.query(OCRProcessingJob)
                    .filter(
                        OCRProcessingJob.document_id == doc.id,
                        OCRProcessingJob.job_status.in_(["pending", "running"]),
                    )
                    .first()
                )
                ref_time = (running_job.started_at or running_job.created_at) if running_job else None
                if ref_time and ref_time.tzinfo is None:
                    ref_time = ref_time.replace(tzinfo=timezone.utc)
                if running_job and ref_time and ref_time > cutoff:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"OCR processing is already '{doc.status}' for this document.",
                    )
                if running_job:
                    running_job.job_status = "interrupted"
                    running_job.error_message = "Stale job interrupted by user retry."
                    running_job.completed_at = datetime.now(timezone.utc)
            doc.status = "queued"
            cls._log_review_action(
                db=db,
                document_id=doc.id,
                action="retried",
                actor_id=reviewer.id,
                notes="OCR processing restarted by user.",
            )
            db.commit()
            return cls.process_ocr_job(db, doc.id, bypass_cache=True)

        else:
            raise HTTPException(status_code=400, detail=f"Unsupported review action '{action}'.")

        db.commit()
        db.refresh(doc)
        return doc

    @classmethod
    def _validate_counterparty_for_approval(cls, db: Session, doc: InvoiceDocument) -> None:
        """
        Enforces counterparty rules:
        - For direction == 'sale', counterparty must be a warehouse (distributor / distributor_warehouse)
          or a pharmacy (HCO with hco_type == 'pharmacy'). Doctor (HCP) or supplier records are rejected.
        """
        ef = doc.extra_fields or {}
        counterparty_type = str(ef.get("counterparty_type") or "").lower().strip()
        if doc.direction == "sale":
            if counterparty_type in ("supplier", "doctor") or ef.get("hcp_id"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Doctor or supplier records cannot be a sales invoice counterparty.",
                )
            if doc.hco_id and not doc.distributor_id and not doc.distributor_warehouse_id:
                hco = db.query(HCO).filter(HCO.id == doc.hco_id).first()
                if not hco or hco.hco_type != "pharmacy":
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Counterparty HCO type '{hco.hco_type if hco else 'unknown'}' is not valid for a sales invoice; must be 'pharmacy' or a warehouse.",
                    )
            if doc.hco_id and doc.distributor_id:
                hco = db.query(HCO).filter(HCO.id == doc.hco_id).first()
                if hco and hco.hco_type != "pharmacy" and not doc.distributor_warehouse_id:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Counterparty HCO type '{hco.hco_type}' is not valid for a sales invoice; must be 'pharmacy' or a warehouse.",
                    )
            if not doc.distributor_id and not doc.distributor_warehouse_id and not doc.hco_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot approve document: Customer / Distributor account must be matched or selected for financial invoicing and Cash-In.",
                )

    @classmethod
    def get_approval_validation(cls, db: Session, doc: InvoiceDocument) -> Dict[str, Any]:
        """
        Returns structured approval validation blockers (blocking=True) and warnings (blocking=False)
        with stable error codes, categories, severity, affected field/line, clear explanation,
        suggested action, and canonical backend financial_summary.
        """
        blockers: List[Dict[str, Any]] = []
        warnings: List[Dict[str, Any]] = []

        def add_issue(
            *,
            code: str,
            category: str,
            severity: str,
            field: str,
            line_number: Optional[int],
            requirement: str,
            reason: str,
            resolution: str,
            blocking: bool,
            extra: Optional[Dict[str, Any]] = None,
        ) -> None:
            item: Dict[str, Any] = {
                "code": code,
                "category": category,
                "severity": severity,
                "field": field,
                "line_number": line_number,
                "requirement": requirement,
                "reason": reason,
                "resolution": resolution,
                "blocking": blocking,
                "mandatory": blocking,
            }
            if extra:
                item.update(extra)
            if blocking:
                blockers.append(item)
            else:
                warnings.append(item)

        if doc.posted_at is not None:
            add_issue(
                code="already_posted",
                category="document_extraction",
                severity="error",
                field="status",
                line_number=None,
                requirement="Document posting status",
                reason="Document has already been posted.",
                resolution="Reopen the document if a correction is needed.",
                blocking=True,
            )
        elif doc.status not in ("needs_review", "extracted") and not cls._is_confirmed_draft_eligible(db, doc):
            add_issue(
                code="invalid_status",
                category="document_extraction",
                severity="error",
                field="status",
                line_number=None,
                requirement="Reviewable status",
                reason=f"Cannot approve document in '{doc.status}' status.",
                resolution="Document must be in 'needs_review', 'extracted', or 'confirmed' (with pending draft invoice) status.",
                blocking=True,
            )

        if doc.direction not in ("sale", "purchase"):
            add_issue(
                code="missing_direction",
                category="document_extraction",
                severity="error",
                field="direction",
                line_number=None,
                requirement="Invoice direction",
                reason="Invoice direction ('sale' or 'purchase') is not set.",
                resolution="Select 'Sale' (Navigen sold products to a customer) or 'Purchase' in Invoice Direction.",
                blocking=True,
            )

        if doc.direction == "sale" and not doc.source_warehouse_id:
            add_issue(
                code="missing_warehouse",
                category="inventory_availability",
                severity="error",
                field="source_warehouse_id",
                line_number=None,
                requirement="Source warehouse",
                reason="An explicit Navigen source warehouse is required for stock deduction on a sale invoice.",
                resolution="Select an active Navigen warehouse from the Source Warehouse dropdown.",
                blocking=True,
            )

        if doc.total_amount is None:
            add_issue(
                code="missing_total_amount",
                category="financial_reconciliation",
                severity="error",
                field="total_amount",
                line_number=None,
                requirement="Grand total amount",
                reason="Grand total amount is missing.",
                resolution="Enter the invoice grand total amount.",
                blocking=True,
            )

        # Counterparty check (Customer / Account vs External Receiving Warehouse)
        ef = doc.extra_fields or {}
        counterparty_type = str(ef.get("counterparty_type") or "").lower().strip()
        if doc.direction == "sale":
            if counterparty_type in ("supplier", "doctor") or ef.get("hcp_id"):
                add_issue(
                    code="invalid_counterparty",
                    category="customer_account",
                    severity="error",
                    field="customer",
                    line_number=None,
                    requirement="Customer / account",
                    reason="Doctor (HCP) or supplier records cannot be a sales invoice counterparty.",
                    resolution="Select a valid active Distributor, Distributor Warehouse, or Pharmacy HCO.",
                    blocking=True,
                )
            elif not doc.distributor_id and not doc.distributor_warehouse_id and not doc.hco_id:
                add_issue(
                    code="unresolved_customer",
                    category="customer_account",
                    severity="error",
                    field="customer",
                    line_number=None,
                    requirement="Customer / account",
                    reason="Customer / account is not linked to an active CRM record.",
                    resolution="Select the matching active Distributor, External Receiving Warehouse, or Pharmacy HCO.",
                    blocking=True,
                )
            elif doc.hco_id and not doc.distributor_id and not doc.distributor_warehouse_id:
                hco = db.query(HCO).filter(HCO.id == doc.hco_id).first()
                if not hco or not getattr(hco, "is_active", True) or hco.hco_type != "pharmacy":
                    add_issue(
                        code="invalid_hco_type" if (hco and getattr(hco, "is_active", True)) else "inactive_customer",
                        category="customer_account",
                        severity="error",
                        field="customer",
                        line_number=None,
                        requirement="Customer / account",
                        reason=(
                            "Selected Pharmacy HCO account is inactive or missing."
                            if (not hco or not getattr(hco, "is_active", True))
                            else f"HCO type '{hco.hco_type}' is not valid for a sales invoice; must be 'pharmacy' or a distributor/warehouse."
                        ),
                        resolution="Select an active Pharmacy HCO, Distributor, or External Receiving Warehouse.",
                        blocking=True,
                    )
            else:
                if doc.distributor_id:
                    dist = db.query(Distributor).filter(Distributor.id == doc.distributor_id).first()
                    if not dist or not getattr(dist, "is_active", True):
                        add_issue(
                            code="inactive_customer",
                            category="customer_account",
                            severity="error",
                            field="customer",
                            line_number=None,
                            requirement="Customer / account",
                            reason="Selected distributor account is inactive or missing.",
                            resolution="Select an active Distributor, External Receiving Warehouse, or Pharmacy HCO.",
                            blocking=True,
                        )
                if doc.distributor_warehouse_id:
                    dwh = db.query(DistributorWarehouse).filter(DistributorWarehouse.id == doc.distributor_warehouse_id).first()
                    if not dwh or not getattr(dwh, "is_active", True):
                        add_issue(
                            code="inactive_customer",
                            category="customer_account",
                            severity="error",
                            field="customer",
                            line_number=None,
                            requirement="External receiving warehouse",
                            reason="Selected external receiving warehouse is inactive or missing.",
                            resolution="Select an active External Receiving Warehouse.",
                            blocking=True,
                        )
        elif not doc.distributor_id and not doc.distributor_warehouse_id and not doc.hco_id:
            add_issue(
                code="unresolved_customer",
                category="customer_account",
                severity="error",
                field="customer",
                line_number=None,
                requirement="Customer / account",
                reason="Counterparty / supplier account is not linked to an active CRM record.",
                resolution="Select the matching active Distributor, Distributor Warehouse, or HCO.",
                blocking=True,
            )

        lines = list(doc.lines or [])
        financial_summary: Optional[Dict[str, Any]] = None
        lines_with_structured_math_issue: set[int] = set()

        if not lines:
            add_issue(
                code="missing_lines",
                category="document_extraction",
                severity="error",
                field="lines",
                line_number=None,
                requirement="Line items",
                reason="Invoice has no line items.",
                resolution="Add at least one line item before approval.",
                blocking=True,
            )
        else:
            from app.services.document_validation_service import DocumentValidationService
            fin = DocumentValidationService.compute_document_financials(doc, lines)
            line_calc_by_num = {lc["line_number"]: lc for lc in fin["line_calculations"]}

            def _f(v: Optional[Decimal]) -> Optional[float]:
                return float(v) if v is not None else None

            financial_summary = {
                "sum_gross": _f(fin["sum_gross"]),
                "sum_line_discounts": _f(fin["sum_line_discounts"]),
                "sum_expected_net": _f(fin["sum_expected_net"]),
                "sum_line_tax": _f(fin["sum_line_tax"]),
                "sum_extracted_lines": _f(fin["sum_extracted_lines"]),
                "header_discount": _f(fin["header_discount"]),
                "total_discount": _f(fin["total_discount"]),
                "header_tax": _f(fin["header_tax"]),
                "effective_tax": _f(fin["effective_tax"]),
                "vat_inclusive_lines": fin["vat_inclusive_lines"],
                "extracted_subtotal": _f(fin["extracted_subtotal"]),
                "extracted_total": _f(fin["extracted_total"]),
                "expected_grand_from_lines": _f(fin["expected_grand_from_lines"]),
                "line_calculations": [
                    {
                        "line_number": lc["line_number"],
                        "gross": _f(lc["gross"]),
                        "discount_type": lc["discount_type"],
                        "discount_value": _f(lc["discount_value"]),
                        "discount_amount": _f(lc["discount_amount"]),
                        "discount_ambiguous": lc["discount_ambiguous"],
                        "expected_net": _f(lc["expected_net"]),
                        "tax_amount": _f(lc["tax_amount"]),
                        "expected_total": _f(lc["expected_total"]),
                        "extracted_total": _f(lc["extracted_total"]),
                        "difference": _f(lc["difference"]),
                    }
                    for lc in fin["line_calculations"]
                ],
            }

            for ln in lines:
                lc = line_calc_by_num.get(ln.line_number, {})
                prod_label = ln.product_name or ln.description or f"Line #{ln.line_number}"
                if ln.quantity is None or ln.unit_price is None or ln.line_total is None:
                    lines_with_structured_math_issue.add(ln.line_number)
                    add_issue(
                        code="incomplete_line",
                        category="document_extraction",
                        severity="error",
                        field=f"line_{ln.line_number}.amounts",
                        line_number=ln.line_number,
                        requirement=f"Line #{ln.line_number} numeric fields",
                        reason=f"Line #{ln.line_number} ('{prod_label}') is missing quantity, unit price, or line total.",
                        resolution=f"Edit line #{ln.line_number} to fill quantity, unit price, and line total.",
                        blocking=True,
                    )
                else:
                    if lc.get("discount_ambiguous"):
                        lines_with_structured_math_issue.add(ln.line_number)
                        add_issue(
                            code="ambiguous_discount_type",
                            category="financial_reconciliation",
                            severity="error",
                            field=f"line_{ln.line_number}.discount",
                            line_number=ln.line_number,
                            requirement=f"Line #{ln.line_number} discount type",
                            reason=f"Line #{ln.line_number} ('{prod_label}') has discount value {lc.get('discount_value')} without a confirmed type (Percentage vs Fixed EGP).",
                            resolution=f"Confirm whether line #{ln.line_number} discount is Percentage (%) or Fixed EGP.",
                            blocking=True,
                        )
                    elif lc.get("discount_invalid_reason"):
                        lines_with_structured_math_issue.add(ln.line_number)
                        add_issue(
                            code="invalid_discount",
                            category="financial_reconciliation",
                            severity="error",
                            field=f"line_{ln.line_number}.discount",
                            line_number=ln.line_number,
                            requirement=f"Line #{ln.line_number} discount",
                            reason=f"Line #{ln.line_number} ('{prod_label}'): {lc['discount_invalid_reason']}",
                            resolution=f"Correct the discount value or type on line #{ln.line_number}.",
                            blocking=True,
                        )
                    elif lc.get("difference") is not None and abs(lc["difference"]) > Decimal("0.05"):
                        lines_with_structured_math_issue.add(ln.line_number)
                        add_issue(
                            code="line_total_mismatch",
                            category="financial_reconciliation",
                            severity="error",
                            field=f"line_{ln.line_number}.amounts",
                            line_number=ln.line_number,
                            requirement=f"Line #{ln.line_number} total reconciliation",
                            reason=(
                                f"Line #{ln.line_number} ('{prod_label}'): Extracted total ({lc['extracted_total']}) "
                                f"differs from calculated total ({lc['expected_total']}) by {lc['difference']} EGP."
                            ),
                            resolution=f"Verify quantity, unit price, discount, tax, and line total on line #{ln.line_number}.",
                            blocking=True,
                        )

                if ln.matched_product_id is None:
                    add_issue(
                        code="unresolved_product",
                        category="inventory_availability",
                        severity="error",
                        field=f"line_{ln.line_number}.matched_product_id",
                        line_number=ln.line_number,
                        requirement=f"Line #{ln.line_number} product identity",
                        reason=f"Line #{ln.line_number} ('{prod_label}') is not matched to a catalog product.",
                        resolution=f"Select the exact catalog product for line #{ln.line_number}.",
                        blocking=True,
                    )
                else:
                    from app.models.product import Product
                    matched_prod = db.query(Product).filter(Product.id == ln.matched_product_id).first()
                    if not matched_prod or not getattr(matched_prod, "is_active", True):
                        add_issue(
                            code="inactive_product",
                            category="inventory_availability",
                            severity="error",
                            field=f"line_{ln.line_number}.matched_product_id",
                            line_number=ln.line_number,
                            requirement=f"Line #{ln.line_number} product identity",
                            reason=f"Line #{ln.line_number} ('{prod_label}') references an inactive or missing catalog product.",
                            resolution=f"Select an active catalog product for line #{ln.line_number}.",
                            blocking=True,
                        )

                if doc.direction == "sale":
                    ln_ex = ln.extra_fields if isinstance(ln.extra_fields, dict) else {}
                    b_state = ln_ex.get("batch_validation_state")
                    avail_batches = ln_ex.get("available_batches")
                    avail_qty_total = ln_ex.get("available_qty_total")
                    req_qty = float(ln.quantity) if ln.quantity is not None else 0.0
                    batch_warn = (ln_ex.get("cell_warnings") or {}).get("batch_expiry")
                    has_batch = bool(ln.batch_number and str(ln.batch_number).strip())
                    inv_extra = {
                        "product_name": prod_label,
                        "required_qty": req_qty,
                        "available_qty": avail_qty_total if avail_qty_total is not None else (
                            sum(float(ab.get("available_qty") or 0) for ab in avail_batches)
                            if isinstance(avail_batches, list)
                            else None
                        ),
                        "eligible_batches_count": len(avail_batches) if isinstance(avail_batches, list) else 0,
                    }
                    if b_state == "no_available_stock" or (
                        doc.source_warehouse_id is not None
                        and ln.matched_product_id is not None
                        and isinstance(avail_batches, list)
                        and len(avail_batches) == 0
                        and not has_batch
                    ):
                        add_issue(
                            code="no_available_stock",
                            category="inventory_availability",
                            severity="error",
                            field=f"line_{ln.line_number}.batch_number",
                            line_number=ln.line_number,
                            requirement=f"Line #{ln.line_number} warehouse stock",
                            reason=f"Line #{ln.line_number} ('{prod_label}'): Required {req_qty:g}, available 0 in selected source warehouse.",
                            resolution="Receive stock into the selected source warehouse or choose a warehouse with available batches.",
                            blocking=True,
                            extra=inv_extra,
                        )
                    elif b_state == "batch_not_found":
                        add_issue(
                            code="invalid_batch",
                            category="inventory_availability",
                            severity="error",
                            field=f"line_{ln.line_number}.batch_number",
                            line_number=ln.line_number,
                            requirement=f"Line #{ln.line_number} batch availability",
                            reason=batch_warn or f"Batch '{ln.batch_number}' for line #{ln.line_number} is not available in the selected source warehouse.",
                            resolution=f"Select a valid available batch for line #{ln.line_number}.",
                            blocking=True,
                            extra=inv_extra,
                        )
                    elif b_state == "insufficient_stock":
                        add_issue(
                            code="insufficient_batch_stock",
                            category="inventory_availability",
                            severity="error",
                            field=f"line_{ln.line_number}.batch_number",
                            line_number=ln.line_number,
                            requirement=f"Line #{ln.line_number} batch stock",
                            reason=batch_warn or f"Insufficient stock in batch '{ln.batch_number}' for line #{ln.line_number}.",
                            resolution=f"Select a batch with sufficient available quantity for line #{ln.line_number}.",
                            blocking=True,
                            extra=inv_extra,
                        )
                    elif not has_batch:
                        has_choices = isinstance(avail_batches, list) and len(avail_batches) > 0
                        add_issue(
                            code="missing_batch",
                            category="inventory_availability",
                            severity="error",
                            field=f"line_{ln.line_number}.batch_number",
                            line_number=ln.line_number,
                            requirement=f"Line #{ln.line_number} batch number",
                            reason=(
                                f"Line #{ln.line_number} ('{prod_label}'): Select a valid batch ({len(avail_batches)} eligible batch(es) available)."
                                if has_choices
                                else f"Line #{ln.line_number} ('{prod_label}') is missing a batch number required for stock deduction."
                            ),
                            resolution=(
                                f"Select a valid batch for line #{ln.line_number}."
                                if has_choices
                                else f"Enter a valid batch number for line #{ln.line_number}."
                            ),
                            blocking=True,
                            extra=inv_extra,
                        )

            if doc.total_amount is not None and not any(b["code"] == "incomplete_line" for b in blockers):
                sum_gross = fin["sum_gross"]
                sum_line_discounts = fin["sum_line_discounts"]
                sum_line_tax = fin["sum_line_tax"]
                sum_lines = fin["sum_extracted_lines"]
                total_discount = fin["total_discount"]
                tax = fin["header_tax"]
                vat_inclusive = fin["vat_inclusive_lines"]
                effective_tax = fin["effective_tax"]
                invoice_total = fin["extracted_total"]

                if doc.subtotal is not None:
                    printed_sub = fin["extracted_subtotal"]
                    if abs(sum_gross - printed_sub) >= Decimal("0.01"):
                        add_issue(
                            code="subtotal_mismatch",
                            category="financial_reconciliation",
                            severity="error",
                            field="subtotal",
                            line_number=None,
                            requirement="Subtotal reconciliation",
                            reason=(
                                f"Sum of line gross amounts ({sum_gross} EGP) != extracted subtotal ({printed_sub} EGP); "
                                f"expected net subtotal after line discounts is {fin['sum_expected_net']} EGP."
                            ),
                            resolution="Verify line quantities, unit prices, discounts, and invoice subtotal.",
                            blocking=True,
                        )
                if sum_line_tax > Decimal("0.00") and tax > Decimal("0.00") and abs(sum_line_tax - tax) >= Decimal("0.01"):
                    add_issue(
                        code="tax_mismatch",
                        category="financial_reconciliation",
                        severity="error",
                        field="tax_amount",
                        line_number=None,
                        requirement="Tax reconciliation",
                        reason=f"Sum of line taxes ({sum_line_tax} EGP) != header tax ({tax} EGP).",
                        resolution="Verify per-line VAT amounts and header tax amount.",
                        blocking=True,
                    )
                expected_grand = fin["expected_grand_from_lines"]

                if abs(expected_grand - invoice_total) >= Decimal("0.01"):
                    add_issue(
                        code="grand_total_mismatch",
                        category="financial_reconciliation",
                        severity="error",
                        field="total_amount",
                        line_number=None,
                        requirement="Grand total reconciliation",
                        reason=f"Expected grand total ({expected_grand} EGP) != extracted grand total ({invoice_total} EGP).",
                        resolution="Reconcile line totals, discounts, tax, and grand total.",
                        blocking=True,
                    )

        for err_msg in (doc.validation_errors or []):
            msg_str = str(err_msg)
            # Deduplicate line-level arithmetic errors already represented by structured line blockers
            m_line = re.match(r"^line\s+(\d+)\s*:", msg_str.strip(), re.IGNORECASE)
            if m_line and int(m_line.group(1)) in lines_with_structured_math_issue:
                continue
            add_issue(
                code="validation_error",
                category="document_extraction",
                severity="error",
                field="document",
                line_number=int(m_line.group(1)) if m_line else None,
                requirement="Document validation",
                reason=msg_str,
                resolution="Resolve the validation error before approval.",
                blocking=True,
            )

        # Optional employee / contact distinction (always non-blocking)
        if doc.employee_name and not doc.employee_id:
            add_issue(
                code="optional_employee_unmatched",
                category="customer_account",
                severity="warning",
                field="employee",
                line_number=None,
                requirement="Employee / contact (Optional)",
                reason=f"Optional employee/contact '{doc.employee_name}' is not an active Navigen CRM user (preserved for audit; does not block sale approval).",
                resolution="Optionally select a Navigen employee if applicable, or leave blank.",
                blocking=False,
            )

        if doc.overall_confidence is not None and doc.overall_confidence < Decimal("70.00"):
            add_issue(
                code="low_ocr_confidence",
                category="document_extraction",
                severity="warning",
                field="document",
                line_number=None,
                requirement="OCR extraction certainty",
                reason="Low extraction certainty: Human verification recommended for extracted fields.",
                resolution="Verify extracted header and line values against the original document.",
                blocking=False,
            )

        return {
            "can_approve": len(blockers) == 0,
            "blockers": blockers,
            "warnings": warnings,
            "financial_summary": financial_summary,
        }

    @classmethod
    def _post_sale_document(
        cls,
        db: Session,
        doc: InvoiceDocument,
        lines: List[InvoiceDocumentLine],
        reviewer: User,
        source_warehouse_id: Optional[uuid.UUID] = None,
    ) -> None:
        """
        Atomically posts a sales invoice on approval inside the caller's transaction:
        1. Validates product match & batch availability for every line (422 naming failing lines on error).
        2. Calls InventoryService.issue_stock(..., commit=False) for each line.
        3. Creates/issues the commercial Invoice receivable with remaining_receivable = total_amount.
        4. Sets posted_at, posted_by_id, and unique posting_key.
        """
        now = datetime.now(timezone.utc)
        posting_key = f"OCR-POST-{doc.id}-{uuid.uuid4().hex[:8]}"

        from app.core.config import settings
        use_rep_stock = settings.SALE_STOCK_SOURCE == "rep"
        rep_deductions = []

        if use_rep_stock:
            from app.services.inventory_service import RepAllocationService

            source_wh_id = source_warehouse_id or doc.source_warehouse_id
            if source_warehouse_id is not None:
                doc.source_warehouse_id = source_warehouse_id

            failing_lines: List[str] = []
            rep_items: List[Tuple[int, Optional[uuid.UUID], str, Decimal]] = []
            for ln in lines:
                if ln.matched_product_id is None:
                    failing_lines.append(
                        f"line {ln.line_number} ({ln.product_name or ln.description or 'unnamed'}): unmatched product"
                    )
                    continue
                if ln.quantity is None or Decimal(str(ln.quantity)) <= Decimal("0"):
                    failing_lines.append(f"line {ln.line_number}: invalid quantity")
                    continue
                rep_items.append(
                    (
                        ln.line_number,
                        ln.matched_product_id,
                        ln.product_name or ln.description or "Product",
                        Decimal(str(ln.quantity)),
                    )
                )

            if failing_lines:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Cannot post sales invoice; failing line(s): {'; '.join(failing_lines)}",
                )

            try:
                rep_deductions = RepAllocationService.deduct_rep_stock_for_sale(
                    db=db,
                    rep_id=doc.employee_id,
                    items=rep_items,
                    reference_label=posting_key,
                    actor=reviewer,
                    ocr_document_id=doc.id,
                )
            except HTTPException:
                db.rollback()
                raise
        else:
            source_wh_id = source_warehouse_id or doc.source_warehouse_id
            try:
                active_wh = InvoiceService._validate_and_resolve_source_warehouse(db, source_wh_id, reviewer)
            except HTTPException:
                db.rollback()
                raise
            source_wh_id = active_wh.id
            doc.source_warehouse_id = source_wh_id

            failing_lines: List[str] = []
            resolved_issues: List[Tuple[InvoiceDocumentLine, Optional[uuid.UUID]]] = []
            today = date.today()

            for ln in lines:
                if ln.matched_product_id is None:
                    failing_lines.append(f"line {ln.line_number} ({ln.product_name or ln.description or 'unnamed'}): unmatched product")
                    continue

                batch_id: Optional[uuid.UUID] = None
                if ln.batch_number and str(ln.batch_number).strip():
                    batch = (
                        db.query(Batch)
                        .filter(Batch.product_id == ln.matched_product_id, Batch.batch_number == str(ln.batch_number).strip())
                        .first()
                    )
                    if not batch:
                        failing_lines.append(f"line {ln.line_number}: batch '{ln.batch_number}' not found")
                        continue
                    if batch.expiry_date <= today:
                        failing_lines.append(f"line {ln.line_number}: batch '{ln.batch_number}' is expired")
                        continue
                    batch_id = batch.id
                else:
                    failing_lines.append(f"line {ln.line_number}: missing batch_number")
                    continue
                resolved_issues.append((ln, batch_id))

            if failing_lines:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Cannot post sales invoice; failing line(s): {'; '.join(failing_lines)}",
                )

            for ln, batch_id in resolved_issues:
                try:
                    InventoryService.record_issue(
                        db=db,
                        data=StockMovementIssueCreate(
                            product_id=ln.matched_product_id,
                            source_warehouse_id=source_wh_id,
                            batch_id=batch_id,
                            quantity=ln.quantity,
                            reference_number=posting_key,
                            idempotency_key=f"{posting_key}:L{ln.line_number}",
                            reason=f"Sales invoice {doc.order_number or doc.document_number} approved",
                            notes=f"Document {doc.document_number} line {ln.line_number}",
                        ),
                        actor=reviewer,
                        commit=False,
                    )
                except HTTPException as exc:
                    db.rollback()
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=f"Cannot post sales invoice; line {ln.line_number} stock deduction failed: {exc.detail}",
                    )

        # Create or issue commercial Invoice receivable via InvoiceService.issue_invoice
        effective_dist_id = doc.distributor_id
        if not effective_dist_id and doc.distributor_warehouse_id:
            wh = db.query(DistributorWarehouse).filter(DistributorWarehouse.id == doc.distributor_warehouse_id).first()
            if wh:
                effective_dist_id = wh.distributor_id

        inv_dist_id = effective_dist_id
        inv_hco_id = None if effective_dist_id else doc.hco_id

        inv: Optional[Invoice] = None
        if doc.created_draft_invoice_id:
            inv = db.query(Invoice).filter(Invoice.id == doc.created_draft_invoice_id).with_for_update().first()
            if not inv:
                raise HTTPException(status_code=404, detail="Linked draft invoice not found.")
        else:
            inv = (
                db.query(Invoice)
                .filter(Invoice.source_ocr_document_id == doc.id)
                .with_for_update()
                .first()
            )
            if inv:
                doc.created_draft_invoice_id = inv.id

        if inv is None:
            from app.services.invoice_service import generate_draft_invoice_ref
            order_num = doc.order_number or doc.extracted_invoice_number
            supply_dt = doc.supply_date or doc.extracted_invoice_date
            inv_number = generate_draft_invoice_ref()
            total_amt = Decimal(str(doc.total_amount)).quantize(Decimal("0.01"))
            subtotal_amt = Decimal(str(doc.subtotal)).quantize(Decimal("0.01")) if doc.subtotal is not None else total_amt
            discount_amt = Decimal(str(doc.discount_total)).quantize(Decimal("0.01")) if doc.discount_total is not None else Decimal("0.00")
            tax_amt = Decimal(str(doc.tax_amount)).quantize(Decimal("0.01")) if doc.tax_amount is not None else Decimal("0.00")
            taxable_amt = Decimal(str(doc.taxable_amount)).quantize(Decimal("0.01")) if doc.taxable_amount is not None else max(Decimal("0.00"), total_amt - tax_amt)

            inv = Invoice(
                invoice_number=inv_number,
                supplier_invoice_number=doc.extracted_invoice_number,
                order_number=order_num,
                supplier_id="NAVIGEN_PHARM",
                supplier_name="Navigen Pharm",
                supply_date=supply_dt,
                employee_id=doc.employee_id,
                employee_name=doc.employee_name,
                whatsapp=doc.whatsapp,
                distributor_id=inv_dist_id,
                hco_id=inv_hco_id,
                distributor_warehouse_id=doc.distributor_warehouse_id,
                source_warehouse_id=source_wh_id,
                customer_name=doc.customer_name,
                previous_account_balance=doc.previous_account_balance,
                current_account_balance=doc.current_account_balance,
                source_ocr_document_id=doc.id,
                issue_date=supply_dt or now.date(),
                due_date=None,
                currency=doc.currency or "EGP",
                status="draft",
                subtotal=subtotal_amt,
                discount_amount=discount_amt,
                taxable_amount=taxable_amt,
                tax_amount=tax_amt,
                total_amount=total_amt,
                credited_amount=Decimal("0.00"),
                remaining_receivable=total_amt,
                created_by_id=reviewer.id,
            )
            db.add(inv)
            db.flush()
            for ln in lines:
                qty = Decimal(str(ln.quantity))
                unit_p = Decimal(str(ln.unit_price))
                line_sub = ln.line_subtotal if ln.line_subtotal is not None else (qty * unit_p).quantize(Decimal("0.01"))
                line_disc = ln.discount if ln.discount is not None else Decimal("0.00")
                line_tax = ln.tax_amount if ln.tax_amount is not None else Decimal("0.00")
                line_tot = Decimal(str(ln.line_total)).quantize(Decimal("0.01"))
                db.add(
                    InvoiceLine(
                        invoice_id=inv.id,
                        product_id=ln.matched_product_id,
                        product_name=ln.product_name or ln.description or "Item",
                        invoiced_package_quantity=qty,
                        invoiced_quantity=qty,
                        base_unit=ln.unit_of_measure or "unit",
                        unit_price=unit_p,
                        line_subtotal=line_sub,
                        line_discount=line_disc,
                        discount_value=ln.discount_value,
                        discount_type=ln.discount_type,
                        tax_amount=line_tax,
                        line_total=line_tot,
                        batch_number=ln.batch_number,
                        expiry_date=ln.expiry_date,
                        location=ln.location,
                        credited_quantity=Decimal("0.0000"),
                        credited_amount=Decimal("0.00"),
                    )
                )
            db.flush()
            doc.created_draft_invoice_id = inv.id

        for ded in rep_deductions:
            ded.invoice_id = inv.id

        if inv.status == "draft":
            inv = cls._sync_linked_draft_invoice(db, doc, lock=True) or inv
            InvoiceService.issue_invoice(
                db=db,
                invoice_id=inv.id,
                current_user=reviewer,
                commit=False,
            )

        doc.source_warehouse_id = source_wh_id
        doc.posted_at = now
        doc.posted_by_id = reviewer.id
        doc.posting_key = posting_key

    @classmethod
    def _reopen_document(
        cls,
        db: Session,
        doc: InvoiceDocument,
        reviewer: User,
        reason: Optional[str] = None,
    ) -> None:
        """
        Reopens an approved document back to 'needs_review':
        - Refuses with 409 if any cash receipt allocation exists against the linked invoice.
        - Removes the linked receivable invoice if no cash allocation exists.
        - Reverses stock movements matched by doc.posting_key.
        - Clears posted_at, posted_by_id, posting_key, reviewed_by_id, reviewed_at.
        """
        if doc.status != "approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Only approved documents can be reopened (current status: '{doc.status}').",
            )

        if doc.created_draft_invoice_id:
            inv = db.query(Invoice).filter(Invoice.id == doc.created_draft_invoice_id).with_for_update().first()
            if inv:
                if inv.status == "voided":
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Cannot reopen document: linked invoice is already voided.",
                    )
                if inv.status == "draft":
                    doc.created_draft_invoice_id = None
                    db.flush()
                    db.delete(inv)
                    db.flush()
                elif inv.status in ("issued", "partially_paid", "fully_paid"):
                    alloc = (
                        db.query(CashReceiptAllocation)
                        .filter(CashReceiptAllocation.invoice_id == inv.id)
                        .first()
                    )
                    if alloc:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=f"Cannot reopen document: cash receipt allocation exists for invoice {inv.invoice_number} (status: '{inv.status}').",
                        )
                    InvoiceService.void_invoice(
                        db=db,
                        invoice_id=inv.id,
                        payload=InvoiceVoidRequest(reason=f"Document {doc.document_number} reopened"),
                        current_user=reviewer,
                        commit=False,
                    )
                    doc.created_draft_invoice_id = None
                    db.flush()
                else:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Cannot reopen document: linked invoice is in '{inv.status}' status.",
                    )
            else:
                doc.created_draft_invoice_id = None
                db.flush()

        if doc.posting_key:
            mvs = (
                db.query(StockMovement)
                .filter(
                    StockMovement.reference_number == doc.posting_key,
                    StockMovement.is_reversed.is_(False),
                )
                .all()
            )
            for mv in mvs:
                InventoryService.reverse_movement(
                    db=db,
                    movement_id=mv.id,
                    reason=f"Reopened document {doc.document_number}",
                    actor=reviewer,
                    commit=False,
                )

        from app.core.config import settings
        if settings.SALE_STOCK_SOURCE == "rep":
            from app.services.inventory_service import RepAllocationService

            RepAllocationService.reverse_rep_stock_deductions(
                db=db,
                actor=reviewer,
                reversal_reference=f"REOPEN-DOC:{doc.id}",
                ocr_document_id=doc.id,
                reference_number=doc.posting_key,
            )

        doc.status = "needs_review"
        doc.posted_at = None
        doc.posted_by_id = None
        doc.posting_key = None
        doc.reviewed_by_id = None
        doc.reviewed_at = None
        note_suffix = f" Reason: {reason.strip()}" if reason and reason.strip() else ""
        cls._log_review_action(
            db=db,
            document_id=doc.id,
            action="reopened",
            actor_id=reviewer.id,
            notes=f"Approved document reopened to needs_review; posting reversed.{note_suffix}",
        )

    @classmethod
    def patch_document_line(
        cls,
        db: Session,
        document_id: uuid.UUID,
        line_id: uuid.UUID,
        updates: Dict[str, Any],
        reviewer: User,
    ) -> InvoiceDocumentLine:
        """
        Updates a single OCR document line, including manual product_id selection.
        Marks manually matched lines so DocumentValidationService._match_products never overwrites them.
        """
        if reviewer.role not in ["admin", "business_unit_manager"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to edit invoice document lines.",
            )
        doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == document_id).first()
        if not doc:
            raise HTTPException(status_code=404, detail="Invoice document not found.")
        if doc.status not in ["needs_review", "extracted"] and not cls._is_confirmed_draft_eligible(db, doc):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot edit lines of document in '{doc.status}' status.",
            )
        line = (
            db.query(InvoiceDocumentLine)
            .filter(InvoiceDocumentLine.id == line_id, InvoiceDocumentLine.document_id == document_id)
            .first()
        )
        if not line:
            raise HTTPException(status_code=404, detail="Invoice document line not found.")

        prod_id = updates.get("product_id") or updates.get("matched_product_id")
        if prod_id is not None:
            from app.models.product import Product
            prod_uuid = cls._coerce_uuid(prod_id)
            prod = db.query(Product).filter(Product.id == prod_uuid).first()
            if not prod or not getattr(prod, "is_active", True):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Selected product does not exist or is inactive.",
                )
            prev_val = str(line.matched_product_id) if line.matched_product_id else None
            if prev_val != str(prod.id):
                # Reset stale batch/expiry when product identity changes so stock/batch revalidates cleanly
                line.batch_number = None
                line.expiry_date = None
            line.matched_product_id = prod.id
            line.match_confidence = Decimal("100.00")
            line.is_manually_corrected = True
            ln_ex = dict(line.extra_fields or {})
            ln_ex["manually_matched"] = True
            ln_ex.pop("suggested_product_match", None)
            ln_ex.pop("suggested_product_matches", None)
            if isinstance(ln_ex.get("cell_warnings"), dict):
                ln_ex["cell_warnings"].pop("product_name", None)
            line.extra_fields = ln_ex
            cls._log_review_action(
                db=db,
                document_id=doc.id,
                action="corrected",
                field_name=f"line[{line.line_number}].matched_product_id",
                previous_value=prev_val,
                new_value=str(prod.id),
                actor_id=reviewer.id,
                notes="Manual product_id override by reviewer.",
            )

        for field_name in ("description", "product_name", "product_code", "batch_number", "location", "unit_of_measure", "discount_type"):
            if field_name in updates:
                setattr(line, field_name, updates[field_name])
        for dec_field in ("quantity", "unit_price", "discount", "discount_value", "tax_amount", "line_total"):
            if dec_field in updates:
                setattr(line, dec_field, cls._coerce_decimal(updates[dec_field]))
        if "expiry_date" in updates:
            line.expiry_date = cls._coerce_date(updates["expiry_date"])

        if line.discount_type == "percentage" and line.discount_value is not None:
            line.discount_percent = line.discount_value
            if line.quantity is not None and line.unit_price is not None:
                sub_dec = (line.quantity * line.unit_price).quantize(Decimal("0.01"))
                line.discount = (sub_dec * (line.discount_value / Decimal("100"))).quantize(Decimal("0.01"))
        elif line.discount_type == "fixed" and line.discount_value is not None:
            line.discount_percent = None
            line.discount = line.discount_value
        elif line.discount_type == "none":
            line.discount_percent = None
            line.discount = Decimal("0.00")

        db.flush()
        curr_lines = list(doc.lines or [])
        cls._revalidate_after_corrections(db, doc, curr_lines)
        cls._sync_linked_draft_invoice(db, doc)
        db.commit()
        db.refresh(line)
        return line

    @classmethod
    def _coerce_date(cls, val: Any) -> Optional[date]:
        if val is None or val == "":
            return None
        if isinstance(val, datetime):
            return val.date()
        if isinstance(val, date):
            return val
        s = str(val).strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(s, fmt).date()
            except ValueError:
                continue
        return None

    @classmethod
    def _coerce_uuid(cls, val: Any) -> Optional[uuid.UUID]:
        if val is None or val == "":
            return None
        if isinstance(val, uuid.UUID):
            return val
        return uuid.UUID(str(val))

    @classmethod
    def _coerce_decimal(cls, val: Any) -> Optional[Decimal]:
        if val is None or val == "":
            return None
        if isinstance(val, Decimal):
            return val
        return Decimal(str(val))

    @classmethod
    def _apply_corrections(
        cls,
        db: Session,
        doc: InvoiceDocument,
        updates: Dict[str, Any],
        reviewer: User,
    ) -> None:
        """Applies manual human corrections to header and line items with full audit logging."""
        # Always enforce fixed supplier identity
        doc.supplier_id = "NAVIGEN_PHARM"
        doc.supplier_name = "Navigen Pharm"
        doc.seller_name = "Navigen Pharm"

        uuid_fields = {"employee_id", "distributor_id", "hco_id", "distributor_warehouse_id", "source_warehouse_id"}
        date_fields = {"supply_date", "extracted_invoice_date"}
        dec_fields = {
            "subtotal",
            "tax_amount",
            "discount_total",
            "total_amount",
            "previous_account_balance",
            "current_account_balance",
        }
        header_fields = [
            "order_number",
            "extracted_invoice_number",
            "direction",
            "source_warehouse_id",
            "supply_date",
            "extracted_invoice_date",
            "employee_id",
            "employee_name",
            "whatsapp",
            "customer_name",
            "buyer_name",
            "distributor_id",
            "hco_id",
            "distributor_warehouse_id",
            "previous_account_balance",
            "current_account_balance",
            "currency",
            "payment_terms",
            "subtotal",
            "tax_amount",
            "discount_total",
            "total_amount",
        ]

        # Preserve raw OCR customer name before any manual account override
        if any(k in updates for k in ("distributor_id", "hco_id", "distributor_warehouse_id", "customer_name", "buyer_name")):
            orig_cust = doc.customer_name or doc.buyer_name
            if orig_cust:
                ef_cust = dict(doc.extra_fields or {})
                ef_cust.setdefault("raw_ocr_customer_name", str(orig_cust))
                doc.extra_fields = ef_cust

        # Validate manually selected Customer / Distributor / Warehouse / HCO accounts
        if updates.get("distributor_warehouse_id"):
            wh_uuid = cls._coerce_uuid(updates["distributor_warehouse_id"])
            wh_obj = db.query(DistributorWarehouse).filter(DistributorWarehouse.id == wh_uuid).first()
            if not wh_obj or not getattr(wh_obj, "is_active", True):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Selected distributor warehouse does not exist or is inactive.",
                )
            if updates.get("distributor_id"):
                d_uuid = cls._coerce_uuid(updates["distributor_id"])
                if wh_obj.distributor_id != d_uuid:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Selected distributor warehouse does not belong to the selected distributor.",
                    )
            else:
                updates["distributor_id"] = str(wh_obj.distributor_id)
                updates.setdefault("hco_id", None)
        if updates.get("distributor_id"):
            dist_uuid = cls._coerce_uuid(updates["distributor_id"])
            dist_obj = db.query(Distributor).filter(Distributor.id == dist_uuid).first()
            if not dist_obj or not getattr(dist_obj, "is_active", True):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Selected distributor account does not exist or is inactive.",
                )
        if updates.get("hco_id"):
            from app.models.hco import HCO
            hco_uuid = cls._coerce_uuid(updates["hco_id"])
            hco_obj = db.query(HCO).filter(HCO.id == hco_uuid).first()
            if not hco_obj or not getattr(hco_obj, "is_active", True):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Selected HCO account does not exist or is inactive.",
                )
        if updates.get("source_warehouse_id"):
            from app.services.invoice_service import InvoiceService
            src_wh_uuid = cls._coerce_uuid(updates["source_warehouse_id"])
            InvoiceService._validate_and_resolve_source_warehouse(db, src_wh_uuid, reviewer)

        for field_name in header_fields:
            if field_name in updates:
                old_val = getattr(doc, field_name)
                raw_val = updates[field_name]
                if field_name in uuid_fields:
                    new_val = cls._coerce_uuid(raw_val)
                elif field_name in date_fields:
                    new_val = cls._coerce_date(raw_val)
                elif field_name in dec_fields:
                    new_val = cls._coerce_decimal(raw_val)
                else:
                    new_val = raw_val
                if field_name in ("total_amount", "previous_account_balance", "current_account_balance"):
                    ef = dict(doc.extra_fields or {})
                    prov = dict(ef.get("field_provenance") or {})
                    entry = dict(prov.get(field_name) or {})
                    if "raw_ocr_value" not in entry:
                        is_derived = bool(
                            field_name == "previous_account_balance" and ef.get("previous_account_balance_derived")
                        )
                        entry["raw_ocr_value"] = None if is_derived else (str(old_val) if old_val is not None else None)
                        if is_derived and old_val is not None:
                            entry["derived_value"] = str(old_val)
                    entry["human_corrected_value"] = str(new_val) if new_val is not None else None
                    entry["source"] = "human_corrected"
                    prov[field_name] = entry
                    ef["field_provenance"] = prov
                    if field_name == "previous_account_balance":
                        ef["previous_account_balance_derived"] = False
                    doc.extra_fields = ef
                if str(old_val) != str(new_val):
                    if field_name in ("customer_name", "buyer_name") and old_val:
                        ef = dict(doc.extra_fields or {})
                        ef.setdefault("raw_ocr_customer_name", str(old_val))
                        doc.extra_fields = ef
                    elif field_name == "employee_name" and old_val:
                        ef = dict(doc.extra_fields or {})
                        ef.setdefault("raw_ocr_employee_name", str(old_val))
                        doc.extra_fields = ef

                    setattr(doc, field_name, new_val)
                    cls._log_review_action(
                        db=db,
                        document_id=doc.id,
                        action="corrected",
                        field_name=field_name,
                        previous_value=str(old_val) if old_val is not None else None,
                        new_value=str(new_val) if new_val is not None else None,
                        actor_id=reviewer.id,
                    )

        # Keep canonical & legacy header aliases synchronized
        if "order_number" in updates:
            doc.extracted_invoice_number = doc.order_number
        elif "extracted_invoice_number" in updates:
            doc.order_number = doc.extracted_invoice_number
        if "supply_date" in updates:
            doc.extracted_invoice_date = doc.supply_date
        elif "extracted_invoice_date" in updates:
            doc.supply_date = doc.extracted_invoice_date
        if "customer_name" in updates and "buyer_name" not in updates:
            doc.buyer_name = doc.customer_name
        elif "buyer_name" in updates and "customer_name" not in updates:
            doc.customer_name = doc.buyer_name

        # Auto-populate parent distributor from selected warehouse & employee_name from employee_id
        if updates.get("distributor_warehouse_id") and not updates.get("distributor_id"):
            wh = db.query(DistributorWarehouse).filter(DistributorWarehouse.id == doc.distributor_warehouse_id).first()
            if wh:
                doc.distributor_id = wh.distributor_id
                if not doc.customer_name:
                    doc.customer_name = wh.name
        if updates.get("distributor_id") and doc.distributor_id and not doc.customer_name:
            dist = db.query(Distributor).filter(Distributor.id == doc.distributor_id).first()
            if dist:
                doc.customer_name = dist.name
        if updates.get("employee_id") and doc.employee_id and not updates.get("employee_name"):
            emp = db.query(User).filter(User.id == doc.employee_id).first()
            if emp:
                doc.employee_name = emp.full_name

        # Line item updates (edit existing, add new, or delete)
        lines_modified = False
        lines_deleted = False
        if "lines" in updates and isinstance(updates["lines"], list):
            next_line_num = max((ln.line_number for ln in (doc.lines or [])), default=0) + 1
            for l_data in updates["lines"]:
                if not isinstance(l_data, dict):
                    continue
                lid = l_data.get("id")
                line_obj = None
                if lid:
                    try:
                        lid_uuid = cls._coerce_uuid(lid)
                        line_obj = (
                            db.query(InvoiceDocumentLine)
                            .filter(InvoiceDocumentLine.id == lid_uuid, InvoiceDocumentLine.document_id == doc.id)
                            .first()
                        )
                    except (ValueError, TypeError):
                        line_obj = None

                if line_obj and l_data.get("_delete"):
                    cls._log_review_action(
                        db=db,
                        document_id=doc.id,
                        action="corrected",
                        field_name=f"line_{line_obj.line_number}",
                        previous_value=line_obj.product_name or line_obj.description,
                        new_value="[DELETED]",
                        actor_id=reviewer.id,
                    )
                    db.delete(line_obj)
                    lines_modified = True
                    lines_deleted = True
                    continue

                if not line_obj and not l_data.get("_delete"):
                    prod_nm = l_data.get("product_name") or l_data.get("description")
                    line_obj = InvoiceDocumentLine(
                        document_id=doc.id,
                        line_number=next_line_num,
                        product_name=prod_nm,
                        description=prod_nm,
                        matched_product_id=cls._coerce_uuid(l_data.get("matched_product_id")),
                        quantity=cls._coerce_decimal(l_data.get("quantity")),
                        unit_price=cls._coerce_decimal(l_data.get("unit_price")),
                        discount=cls._coerce_decimal(l_data.get("discount")),
                        discount_value=cls._coerce_decimal(l_data.get("discount_value")),
                        discount_type=l_data.get("discount_type"),
                        tax_amount=cls._coerce_decimal(l_data.get("tax_amount")),
                        line_total=cls._coerce_decimal(l_data.get("line_total")),
                        batch_number=l_data.get("batch_number"),
                        expiry_date=cls._coerce_date(l_data.get("expiry_date")),
                        location=l_data.get("location"),
                        is_manually_corrected=True,
                    )
                    db.add(line_obj)
                    next_line_num += 1
                    lines_modified = True
                    cls._log_review_action(
                        db=db,
                        document_id=doc.id,
                        action="corrected",
                        field_name=f"line_{line_obj.line_number}",
                        previous_value=None,
                        new_value=prod_nm,
                        actor_id=reviewer.id,
                    )
                    continue

                if line_obj:
                    line_attrs = [
                        "product_name",
                        "description",
                        "matched_product_id",
                        "quantity",
                        "unit_price",
                        "discount",
                        "discount_value",
                        "discount_type",
                        "tax_amount",
                        "line_total",
                        "batch_number",
                        "expiry_date",
                        "location",
                    ]
                    for attr in line_attrs:
                        if attr in l_data:
                            old_v = getattr(line_obj, attr)
                            raw_v = l_data[attr]
                            if attr == "matched_product_id":
                                new_v = cls._coerce_uuid(raw_v)
                            elif attr == "expiry_date":
                                new_v = cls._coerce_date(raw_v)
                            elif attr in ("quantity", "unit_price", "discount", "discount_value", "tax_amount", "line_total"):
                                if attr in ("discount", "discount_value"):
                                    from app.schemas.ocr_document import InvoiceDocumentLineUpdate
                                    try:
                                        new_v = InvoiceDocumentLineUpdate._sanitize_discount_input(raw_v)
                                    except ValueError as ve:
                                        raise HTTPException(
                                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                            detail=str(ve),
                                        )
                                else:
                                    new_v = cls._coerce_decimal(raw_v)
                            else:
                                new_v = raw_v
                            if str(old_v) != str(new_v):
                                setattr(line_obj, attr, new_v)
                                line_obj.is_manually_corrected = True
                                cls._log_review_action(
                                    db=db,
                                    document_id=doc.id,
                                    action="corrected",
                                    field_name=f"line_{line_obj.line_number}.{attr}",
                                    previous_value=str(old_v) if old_v is not None else None,
                                    new_value=str(new_v) if new_v is not None else None,
                                    actor_id=reviewer.id,
                                )
                    if "product_name" in l_data and "description" not in l_data:
                        line_obj.description = line_obj.product_name
                    elif "description" in l_data and "product_name" not in l_data:
                        line_obj.product_name = line_obj.description
                    if line_obj.discount_type is not None and line_obj.discount_type not in ("percentage", "fixed", "none"):
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=f"Invalid discount_type '{line_obj.discount_type}'. Must be 'percentage', 'fixed', or 'none'.",
                        )
                    if line_obj.discount_type == "percentage" and line_obj.discount_value is not None:
                        if line_obj.discount_value > Decimal("100"):
                            raise HTTPException(
                                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail="Percentage discount cannot exceed 100%.",
                            )
                        line_obj.discount_percent = line_obj.discount_value
                        if line_obj.quantity is not None and line_obj.unit_price is not None:
                            sub_dec = (line_obj.quantity * line_obj.unit_price).quantize(Decimal("0.01"))
                            line_obj.discount = (sub_dec * (line_obj.discount_value / Decimal("100"))).quantize(Decimal("0.01"))
                    elif line_obj.discount_type == "fixed" and line_obj.discount_value is not None:
                        line_obj.discount_percent = None
                        line_obj.discount = line_obj.discount_value
                    elif line_obj.discount_type == "none":
                        line_obj.discount_percent = None
                        line_obj.discount = Decimal("0.00")

                    # Clear stale OCR cell_warnings on corrected numeric fields while preserving raw_numeric_strings
                    ln_ex = dict(line_obj.extra_fields or {})
                    cw = dict(ln_ex.get("cell_warnings") or {})
                    cw_changed = False
                    if line_obj.discount_type in ("percentage", "fixed", "none") and "discount" in cw:
                        cw.pop("discount", None)
                        cw_changed = True
                    if line_obj.quantity is not None and line_obj.quantity > 0 and "qty" in cw:
                        cw.pop("qty", None)
                        cw_changed = True
                    if line_obj.unit_price is not None and line_obj.unit_price > 0 and "unit_price" in cw:
                        cw.pop("unit_price", None)
                        cw_changed = True
                    if line_obj.line_total is not None and line_obj.line_total >= 0 and "total" in cw:
                        cw.pop("total", None)
                        cw_changed = True
                    if cw_changed:
                        if cw:
                            ln_ex["cell_warnings"] = cw
                        else:
                            ln_ex.pop("cell_warnings", None)
                        line_obj.extra_fields = ln_ex

        # Re-validate after corrections (recompute line totals, invoice reconciliation, and confidence)
        db.flush()
        curr_lines = db.query(InvoiceDocumentLine).filter(InvoiceDocumentLine.document_id == doc.id).order_by(InvoiceDocumentLine.line_number).all()
        cls._revalidate_after_corrections(
            db,
            doc,
            curr_lines,
            recalculate_totals=lines_deleted or (lines_modified and "total_amount" not in updates),
        )
        cls._sync_linked_draft_invoice(db, doc)

    @classmethod
    def _revalidate_after_corrections(
        cls,
        db: Session,
        doc: InvoiceDocument,
        curr_lines: List[InvoiceDocumentLine],
        recalculate_totals: bool = False,
    ) -> None:
        from app.core.config import settings
        from app.services.invoice_validator import apply_validation

        line_adapters = []
        for ln in curr_lines:
            if ln.quantity is not None and ln.unit_price is not None:
                ln.line_subtotal = (ln.quantity * ln.unit_price).quantize(Decimal("0.01"))
                if ln.line_total is None:
                    ln.line_total = ln.line_subtotal - (ln.discount or Decimal("0.00")) + (ln.tax_amount or Decimal("0.00"))
            if ln.is_manually_corrected:
                ln_extra = dict(ln.extra_fields or {})
                if ln.quantity is not None and ln.unit_price is not None and ln.line_total is not None:
                    ln_extra.pop("missing_fields", None)
                ln.extra_fields = ln_extra
                if ln.line_confidence is None or ln.line_confidence < Decimal("95.00"):
                    ln.line_confidence = Decimal("95.00")

        if recalculate_totals:
            if not curr_lines:
                doc.subtotal = Decimal("0.00")
                doc.discount_total = Decimal("0.00")
                doc.total_amount = None
            else:
                sum_sub = sum(
                    (Decimal(str(ln.line_subtotal)) for ln in curr_lines if ln.line_subtotal is not None),
                    Decimal("0.00"),
                ).quantize(Decimal("0.01"))
                sum_disc = sum(
                    (Decimal(str(ln.discount)) for ln in curr_lines if ln.discount is not None),
                    Decimal("0.00"),
                ).quantize(Decimal("0.01"))
                sum_line_tax = sum(
                    (Decimal(str(ln.tax_amount)) for ln in curr_lines if ln.tax_amount is not None),
                    Decimal("0.00"),
                ).quantize(Decimal("0.01"))
                sum_line_tot = sum(
                    (Decimal(str(ln.line_total)) for ln in curr_lines if ln.line_total is not None),
                    Decimal("0.00"),
                ).quantize(Decimal("0.01"))
                doc.subtotal = sum_sub
                if sum_disc > Decimal("0.00") or doc.discount_total is not None:
                    doc.discount_total = sum_disc
                if sum_line_tax > Decimal("0.00"):
                    doc.tax_amount = sum_line_tax
                extra_tax = (
                    Decimal(str(doc.tax_amount)).quantize(Decimal("0.01"))
                    if (doc.tax_amount is not None and sum_line_tax == Decimal("0.00") and not (doc.extra_fields or {}).get("vat_inclusive_lines"))
                    else Decimal("0.00")
                )
                doc.total_amount = (sum_line_tot + extra_tax).quantize(Decimal("0.01"))

        for ln in curr_lines:

            line_adapters.append(
                SimpleNamespace(
                    line_number=ln.line_number,
                    quantity=ln.quantity,
                    unit_price=ln.unit_price,
                    line_total=ln.line_total,
                    discount=ln.discount,
                    discount_value=ln.discount_value,
                    discount_type=ln.discount_type,
                    discount_percent=ln.discount_percent,
                    tax_amount=ln.tax_amount,
                    line_subtotal=ln.line_subtotal,
                    confidence=ln.line_confidence if ln.line_confidence is not None else Decimal("80.00"),
                    extra_fields=dict(ln.extra_fields or {}),
                    expiry_date=ln.expiry_date,
                )
            )

        fc = dict(doc.field_confidences or {})
        if doc.total_amount is not None and "total_amount" not in fc:
            fc["total_amount"] = 95.0
        if (doc.order_number or doc.extracted_invoice_number) and "order_number" not in fc:
            fc["order_number"] = 95.0
        if (doc.distributor_id is not None or doc.hco_id is not None) and "buyer_name" not in fc:
            fc["buyer_name"] = 95.0

        cleaned_extra = dict(doc.extra_fields or {})
        low_crit = list(cleaned_extra.get("low_confidence_critical_fields") or [])
        if doc.total_amount is not None:
            low_crit = [f for f in low_crit if not str(f).startswith("total_amount")]
            if isinstance(cleaned_extra.get("money_disagreement_flags"), dict):
                mflags = dict(cleaned_extra["money_disagreement_flags"])
                mflags.pop("total_amount", None)
                if mflags:
                    cleaned_extra["money_disagreement_flags"] = mflags
                else:
                    cleaned_extra.pop("money_disagreement_flags", None)
        if doc.order_number or doc.extracted_invoice_number:
            low_crit = [f for f in low_crit if not (str(f).startswith("order_number") or str(f).startswith("invoice_number"))]
            cleaned_extra.pop("order_number_review_flag", None)
        if doc.distributor_id is not None or doc.hco_id is not None:
            low_crit = [f for f in low_crit if not (str(f).startswith("buyer_name") or str(f).startswith("customer_name"))]
            cleaned_extra.pop("suggested_customer_match", None)
        cleaned_extra["low_confidence_critical_fields"] = low_crit

        doc_adapter = SimpleNamespace(
            lines=line_adapters,
            order_number=doc.order_number,
            invoice_number=doc.extracted_invoice_number,
            customer_name=doc.customer_name,
            buyer_name=doc.buyer_name,
            supply_date=doc.supply_date,
            invoice_date=doc.extracted_invoice_date,
            total_amount=doc.total_amount,
            subtotal=doc.subtotal,
            discount_total=doc.discount_total,
            tax_amount=doc.tax_amount,
            additional_charges=doc.additional_charges,
            field_confidences=fc,
            overall_confidence=doc.overall_confidence if doc.overall_confidence is not None else Decimal("85.00"),
            extra_fields=cleaned_extra,
            validation_errors=[],
            validation_warnings=[],
        )
        apply_validation(doc_adapter, review_conf_threshold=settings.OCR_REVIEW_CONFIDENCE_THRESHOLD)

        errors, warnings = DocumentValidationService.validate_and_match(db, doc, curr_lines)
        doc.validation_errors = list(dict.fromkeys((doc_adapter.validation_errors or []) + errors))
        doc.validation_warnings = list(dict.fromkeys((doc_adapter.validation_warnings or []) + warnings))
        doc.overall_confidence = doc_adapter.overall_confidence
        merged_extra = dict(doc_adapter.extra_fields or {})
        has_incomplete_lines = any(
            ln.quantity is None or ln.unit_price is None or ln.line_total is None
            for ln in curr_lines
        )
        merged_extra["needs_review"] = (
            bool(merged_extra.get("needs_review"))
            or bool(doc.validation_errors)
            or has_incomplete_lines
            or float(doc.overall_confidence or 0) < settings.OCR_REVIEW_CONFIDENCE_THRESHOLD
        )
        doc.extra_fields = merged_extra

    @classmethod
    def _is_confirmed_draft_eligible(cls, db: Session, doc: InvoiceDocument) -> bool:
        if doc.status != "confirmed" or doc.posted_at is not None or not doc.created_draft_invoice_id:
            return False
        inv = db.query(Invoice).filter(Invoice.id == doc.created_draft_invoice_id).first()
        return inv is not None and inv.status == "draft"

    @classmethod
    def _revalidate_doc_in_tx(cls, db: Session, doc: InvoiceDocument, actor: User) -> None:
        if doc.status == "approved" or doc.posted_at is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot revalidate an already approved or posted document.",
            )
        cls._revalidate_after_corrections(db, doc, list(doc.lines or []))
        cls._log_review_action(
            db=db,
            document_id=doc.id,
            action="revalidated",
            actor_id=actor.id,
            notes="Document validation recalculated using current validator rules.",
        )

    @classmethod
    def revalidate_document(cls, db: Session, document_id: uuid.UUID, actor: User) -> InvoiceDocument:
        if actor.role not in ["admin", "business_unit_manager"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to revalidate invoice documents.",
            )
        doc = (
            db.query(InvoiceDocument)
            .filter(InvoiceDocument.id == document_id)
            .with_for_update()
            .first()
        )
        if not doc:
            raise HTTPException(status_code=404, detail="Invoice document not found.")
        cls._revalidate_doc_in_tx(db, doc, actor)
        db.commit()
        db.refresh(doc)
        return doc

    # ── 4. Explicit Conversion to Navigen Draft Invoice ───────────────────────

    @classmethod
    def create_draft_invoice_from_document(
        cls,
        db: Session,
        document_id: uuid.UUID,
        distributor_id: Optional[uuid.UUID] = None,
        order_id: Optional[uuid.UUID] = None,
        creator: User = None,
        hco_id: Optional[uuid.UUID] = None,
        distributor_warehouse_id: Optional[uuid.UUID] = None,
    ) -> Invoice:
        """
        Explicit, authorized business action: converts an approved OCR document into a standard Draft Invoice.
        Supports optional sell-in order linking OR standalone OCR canonical invoice creation.
        Never bypasses existing Invoice rules, creates CashReceipts, alters inventory, or issues automatically.
        """
        doc = (
            db.query(InvoiceDocument)
            .filter(InvoiceDocument.id == document_id)
            .with_for_update()
            .first()
        )
        if not doc:
            raise HTTPException(status_code=404, detail="Invoice document not found.")

        if doc.status != "approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Only approved OCR documents can be converted to draft invoices (current status: '{doc.status}').",
            )

        if doc.created_draft_invoice_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A draft invoice has already been created from this document.",
            )

        doc_extra = doc.extra_fields or {}
        doc_lines = doc.lines or []
        all_lines_corrected = bool(doc_lines) and all(ln.is_manually_corrected for ln in doc_lines)
        if (doc_extra.get("totals_reconciled") is False or doc.validation_errors) and not all_lines_corrected:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot create draft invoice: invoice totals failed arithmetic reconciliation.",
            )

        for ln in doc_lines:
            if (ln.quantity is None or ln.quantity <= 0 or ln.unit_price is None or ln.unit_price < 0) and not ln.is_manually_corrected:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot create draft invoice: line {ln.line_number} lacks valid quantity or unit price.",
                )
            if ln.matched_product_id is None and not ln.is_manually_corrected:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot create draft invoice: line {ln.line_number} has no matched product.",
                )

        effective_wh_id = distributor_warehouse_id or doc.distributor_warehouse_id
        effective_dist_id = distributor_id or doc.distributor_id
        effective_hco_id = hco_id or doc.hco_id
        if effective_wh_id and not effective_dist_id:
            wh = db.query(DistributorWarehouse).filter(DistributorWarehouse.id == effective_wh_id).first()
            if wh:
                effective_dist_id = wh.distributor_id

        if not effective_dist_id and not effective_hco_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot create invoice without a resolved Customer / Distributor / Pharmacy HCO account.",
            )

        dist = None
        if effective_dist_id:
            dist = db.query(Distributor).filter(Distributor.id == effective_dist_id).first()
            if not dist:
                raise HTTPException(status_code=404, detail="Customer / Distributor account not found.")
        hco_obj = None
        if not effective_dist_id and effective_hco_id:
            hco_obj = db.query(HCO).filter(HCO.id == effective_hco_id).first()
            if not hco_obj:
                raise HTTPException(status_code=404, detail="Customer HCO account not found.")

        if order_id is not None:
            order = db.query(SellInOrder).filter(SellInOrder.id == order_id).first()
            if not order:
                raise HTTPException(status_code=404, detail="Sell-in order not found.")

        order_num = doc.order_number or doc.extracted_invoice_number
        if order_num:
            dup_inv = (
                db.query(Invoice)
                .filter(
                    Invoice.distributor_id == effective_dist_id,
                    or_(Invoice.order_number == order_num, Invoice.invoice_number == order_num),
                    Invoice.status != "voided",
                )
                .first()
            )
            if dup_inv:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"An active invoice ({dup_inv.invoice_number}) already exists for order number '{order_num}'.",
                )

        if doc.source_warehouse_id is not None:
            from app.services.invoice_service import InvoiceService
            InvoiceService._validate_and_resolve_source_warehouse(db, doc.source_warehouse_id, reviewer)

        # Assign a unique temporary draft reference; official sequential INV-YYYY-NNNNNN is generated on issuance
        inv_number = generate_draft_invoice_ref()

        supply_dt = doc.supply_date or doc.extracted_invoice_date
        total_amt = doc.total_amount or Decimal("0.00")
        subtotal_amt = doc.subtotal if doc.subtotal is not None else total_amt
        discount_amt = doc.discount_total or Decimal("0.00")
        tax_amt = doc.tax_amount or Decimal("0.00")
        taxable_amt = doc.taxable_amount if doc.taxable_amount is not None else max(Decimal("0.00"), total_amt - tax_amt)

        draft_invoice = Invoice(
            invoice_number=inv_number,
            order_number=order_num,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            supply_date=supply_dt,
            employee_id=doc.employee_id,
            employee_name=doc.employee_name,
            whatsapp=doc.whatsapp,
            distributor_id=effective_dist_id,
            hco_id=None if effective_dist_id else effective_hco_id,
            distributor_warehouse_id=effective_wh_id,
            source_warehouse_id=doc.source_warehouse_id,
            customer_name=doc.customer_name or (dist.name if dist else (hco_obj.name if hco_obj else None)),
            previous_account_balance=doc.previous_account_balance,
            current_account_balance=doc.current_account_balance,
            source_ocr_document_id=doc.id,
            order_id=order_id,
            issue_date=supply_dt or datetime.now(timezone.utc).date(),
            due_date=None,
            currency=doc.currency or "EGP",
            status="draft",  # Always starts as draft; posting/issuing is an explicit separate step
            subtotal=subtotal_amt,
            discount_amount=discount_amt,
            taxable_amount=taxable_amt,
            tax_amount=tax_amt,
            total_amount=total_amt,
            credited_amount=Decimal("0.00"),
            remaining_receivable=total_amt,
            created_by_id=creator.id,
        )
        db.add(draft_invoice)
        db.flush()

        # Copy canonical line items into InvoiceLine rows
        for ln in (doc.lines or []):
            qty = ln.quantity if ln.quantity and ln.quantity > Decimal("0") else Decimal("1.0000")
            unit_p = ln.unit_price if ln.unit_price is not None and ln.unit_price >= Decimal("0") else Decimal("0.0000")
            line_sub = ln.line_subtotal if ln.line_subtotal is not None else (qty * unit_p).quantize(Decimal("0.01"))
            line_disc = ln.discount if ln.discount is not None and ln.discount >= Decimal("0") else Decimal("0.00")
            line_tax = ln.tax_amount if ln.tax_amount is not None and ln.tax_amount >= Decimal("0") else Decimal("0.00")
            line_tot = ln.line_total if ln.line_total is not None and ln.line_total >= Decimal("0") else max(Decimal("0.00"), line_sub - line_disc + line_tax)
            db.add(
                InvoiceLine(
                    invoice_id=draft_invoice.id,
                    order_line_id=None,
                    product_id=ln.matched_product_id,
                    product_name=ln.product_name or ln.description or "Item",
                    invoiced_package_quantity=qty,
                    invoiced_quantity=qty,
                    base_unit=ln.unit_of_measure or "unit",
                    unit_price=unit_p,
                    line_subtotal=line_sub,
                    line_discount=line_disc,
                    discount_value=ln.discount_value,
                    discount_type=ln.discount_type,
                    tax_amount=line_tax,
                    line_total=line_tot,
                    batch_number=ln.batch_number,
                    expiry_date=ln.expiry_date,
                    location=ln.location,
                    credited_quantity=Decimal("0.0000"),
                    credited_amount=Decimal("0.00"),
                )
            )

        doc.created_draft_invoice_id = draft_invoice.id
        cls._log_review_action(
            db=db,
            document_id=doc.id,
            action="draft_invoice_created",
            actor_id=creator.id,
            notes=f"Draft invoice {draft_invoice.invoice_number} created from document.",
        )
        db.commit()
        db.refresh(draft_invoice)
        return draft_invoice

    @classmethod
    def _sync_linked_draft_invoice(
        cls,
        db: Session,
        doc: InvoiceDocument,
        lock: bool = False,
    ) -> Optional[Invoice]:
        """Synchronize a linked draft Invoice and its InvoiceLine rows from the current InvoiceDocument state."""
        inv_q = db.query(Invoice)
        if doc.created_draft_invoice_id:
            inv_q = inv_q.filter(Invoice.id == doc.created_draft_invoice_id)
        else:
            inv_q = inv_q.filter(Invoice.source_ocr_document_id == doc.id)
        if lock:
            inv_q = inv_q.with_for_update()
        inv = inv_q.first()
        if not inv or inv.status != "draft":
            return inv

        effective_dist_id = doc.distributor_id
        if not effective_dist_id and doc.distributor_warehouse_id:
            wh = db.query(DistributorWarehouse).filter(DistributorWarehouse.id == doc.distributor_warehouse_id).first()
            if wh:
                effective_dist_id = wh.distributor_id

        inv_dist_id = effective_dist_id
        inv_hco_id = None if effective_dist_id else doc.hco_id

        supply_dt = doc.supply_date or doc.extracted_invoice_date
        curr_lines = (
            db.query(InvoiceDocumentLine)
            .filter(InvoiceDocumentLine.document_id == doc.id)
            .order_by(InvoiceDocumentLine.line_number)
            .all()
        )
        if doc.total_amount is not None:
            total_amt = Decimal(str(doc.total_amount)).quantize(Decimal("0.01"))
        else:
            total_amt = sum(
                (Decimal(str(ln.line_total)) for ln in curr_lines if ln.line_total is not None),
                Decimal("0.00"),
            ).quantize(Decimal("0.01"))
        subtotal_amt = Decimal(str(doc.subtotal)).quantize(Decimal("0.01")) if doc.subtotal is not None else total_amt
        discount_amt = Decimal(str(doc.discount_total)).quantize(Decimal("0.01")) if doc.discount_total is not None else Decimal("0.00")
        tax_amt = Decimal(str(doc.tax_amount)).quantize(Decimal("0.01")) if doc.tax_amount is not None else Decimal("0.00")
        taxable_amt = Decimal(str(doc.taxable_amount)).quantize(Decimal("0.01")) if doc.taxable_amount is not None else max(Decimal("0.00"), total_amt - tax_amt)

        inv.order_number = doc.order_number or doc.extracted_invoice_number or inv.order_number
        inv.supply_date = supply_dt
        if supply_dt:
            inv.issue_date = supply_dt
        inv.distributor_id = inv_dist_id
        inv.hco_id = inv_hco_id
        inv.distributor_warehouse_id = doc.distributor_warehouse_id
        inv.source_warehouse_id = doc.source_warehouse_id
        inv.customer_name = doc.customer_name
        inv.previous_account_balance = doc.previous_account_balance
        inv.current_account_balance = doc.current_account_balance
        inv.currency = doc.currency or inv.currency or "EGP"
        inv.subtotal = subtotal_amt
        inv.discount_amount = discount_amt
        inv.taxable_amount = taxable_amt
        inv.tax_amount = tax_amt
        inv.total_amount = total_amt
        inv.remaining_receivable = max(Decimal("0.00"), total_amt - (inv.credited_amount or Decimal("0.00")))
        inv.updated_at = datetime.now(timezone.utc)

        db.query(InvoiceLine).filter(InvoiceLine.invoice_id == inv.id).delete(synchronize_session="fetch")
        for ln in curr_lines:
            qty = ln.quantity if ln.quantity and ln.quantity > Decimal("0") else Decimal("1.0000")
            unit_p = ln.unit_price if ln.unit_price is not None and ln.unit_price >= Decimal("0") else Decimal("0.0000")
            line_sub = ln.line_subtotal if ln.line_subtotal is not None else (qty * unit_p).quantize(Decimal("0.01"))
            line_disc = ln.discount if ln.discount is not None and ln.discount >= Decimal("0") else Decimal("0.00")
            line_tax = ln.tax_amount if ln.tax_amount is not None and ln.tax_amount >= Decimal("0") else Decimal("0.00")
            line_tot = ln.line_total if ln.line_total is not None and ln.line_total >= Decimal("0") else max(Decimal("0.00"), line_sub - line_disc + line_tax)
            db.add(
                InvoiceLine(
                    invoice_id=inv.id,
                    order_line_id=None,
                    product_id=ln.matched_product_id,
                    product_name=ln.product_name or ln.description or "Item",
                    invoiced_package_quantity=qty,
                    invoiced_quantity=qty,
                    base_unit=ln.unit_of_measure or "unit",
                    unit_price=unit_p,
                    line_subtotal=line_sub,
                    line_discount=line_disc,
                    discount_value=ln.discount_value,
                    discount_type=ln.discount_type,
                    tax_amount=line_tax,
                    line_total=line_tot,
                    batch_number=ln.batch_number,
                    expiry_date=ln.expiry_date,
                    location=ln.location,
                    credited_quantity=Decimal("0.0000"),
                    credited_amount=Decimal("0.00"),
                )
            )
        db.flush()
        db.refresh(inv)
        return inv

    @staticmethod
    def _aggregate_line_financials(lines: List[InvoiceDocumentLine]) -> Tuple[Decimal, Decimal, Decimal, Decimal]:
        """Return (sum_gross_before_discount, sum_line_discounts, sum_line_tax, sum_line_totals_after_discount) using canonical DocumentValidationService."""
        from app.services.document_validation_service import DocumentValidationService
        sum_gross = Decimal("0.00")
        sum_line_discounts = Decimal("0.00")
        sum_line_tax = Decimal("0.00")
        sum_lines = Decimal("0.00")
        for ln in lines:
            lc = DocumentValidationService.compute_line_financials(ln)
            if lc["gross"] is not None:
                sum_gross += lc["gross"]
            if lc["discount_amount"] is not None:
                sum_line_discounts += lc["discount_amount"]
            if lc["tax_amount"] is not None:
                sum_line_tax += lc["tax_amount"]
            if lc["extracted_total"] is not None:
                sum_lines += lc["extracted_total"]
        return (
            sum_gross.quantize(Decimal("0.01")),
            sum_line_discounts.quantize(Decimal("0.01")),
            sum_line_tax.quantize(Decimal("0.01")),
            sum_lines.quantize(Decimal("0.01")),
        )

    @classmethod
    def confirm_document_to_invoice(
        cls,
        db: Session,
        document_id: uuid.UUID,
        actor: User,
        updates: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Confirms OCR review and creates a real commercial Invoice in 'draft' (Pending Approval) status.
        - Idempotent: repeated calls for the same OCR document return the already-created Invoice without duplicates.
        - Never silently approves/issues the invoice or deducts stock.
        - Preserves original OCR extraction and audit trail linked via source_ocr_document_id / created_draft_invoice_id.
        """
        doc = (
            db.query(InvoiceDocument)
            .filter(InvoiceDocument.id == document_id)
            .with_for_update()
            .first()
        )
        if not doc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice document not found.")

        if doc.created_draft_invoice_id:
            existing_inv = (
                db.query(Invoice)
                .filter(Invoice.id == doc.created_draft_invoice_id, Invoice.status != "voided")
                .first()
            )
            if existing_inv:
                return {
                    "status": "success",
                    "already_created": True,
                    "invoice_id": existing_inv.id,
                    "invoice_number": existing_inv.invoice_number,
                    "invoice_status": existing_inv.status,
                    "document_id": doc.id,
                    "document_status": doc.status,
                    "message": f"Invoice '{existing_inv.invoice_number}' already created from this OCR document.",
                }

        if doc.status in ("rejected", "failed"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot confirm document in '{doc.status}' status.",
            )

        if not doc.direction:
            doc.direction = "sale"

        if updates:
            cls._apply_corrections(db, doc, updates, actor)
            db.flush()
            db.refresh(doc)

        order_num = (doc.order_number or doc.extracted_invoice_number or "").strip() or None

        cls._validate_counterparty_for_approval(db, doc)

        lines = list(doc.lines or [])
        if not lines:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot confirm invoice without at least one valid line item.",
            )

        for ln in lines:
            if ln.quantity is None or ln.quantity <= Decimal("0"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Line #{ln.line_number}: quantity must be greater than zero.",
                )
            if ln.unit_price is None or ln.unit_price <= Decimal("0"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Line #{ln.line_number}: unit price must be greater than zero.",
                )
            if ln.line_total is None or ln.line_total < Decimal("0"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Line #{ln.line_number}: line total is missing or negative.",
                )
            qty_ln = Decimal(str(ln.quantity))
            price_ln = Decimal(str(ln.unit_price))
            gross_ln = qty_ln * price_ln
            disc_val = ln.discount_value if ln.discount_value is not None else ln.discount
            if ln.discount_type == "percentage" and disc_val is not None:
                disc_ln = gross_ln * (Decimal(str(disc_val)) / Decimal("100"))
            elif ln.discount_type == "fixed" and disc_val is not None:
                disc_ln = Decimal(str(disc_val))
            elif ln.discount is not None:
                disc_ln = Decimal(str(ln.discount))
            else:
                disc_ln = Decimal("0.00")
            tax_ln = Decimal(str(ln.tax_amount)) if ln.tax_amount is not None else Decimal("0.00")
            expected_ln = gross_ln - disc_ln + tax_ln
            actual_ln = Decimal(str(ln.line_total))
            if abs(expected_ln - actual_ln) > Decimal("0.01"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Line #{ln.line_number}: line total ({actual_ln}) does not reconcile with "
                        f"quantity x unit price - discount + tax ({expected_ln})."
                    ),
                )

        if doc.total_amount is None or Decimal(str(doc.total_amount)) <= Decimal("0"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invoice grand total must be greater than zero.",
            )

        sum_gross, sum_line_discounts, sum_line_tax, sum_lines = cls._aggregate_line_financials(lines)
        discount_hdr = Decimal(str(doc.discount_total)).quantize(Decimal("0.01")) if doc.discount_total is not None else Decimal("0.00")
        total_discount = (
            discount_hdr
            if (doc.discount_total is not None and discount_hdr > Decimal("0.00"))
            else sum_line_discounts
        )
        tax_hdr = Decimal(str(doc.tax_amount)).quantize(Decimal("0.01")) if doc.tax_amount is not None else Decimal("0.00")
        vat_inclusive = bool((doc.extra_fields or {}).get("vat_inclusive_lines"))
        effective_tax = Decimal("0.00") if (vat_inclusive and sum_line_tax == Decimal("0.00")) else (
            tax_hdr if tax_hdr > Decimal("0.00") else sum_line_tax
        )
        invoice_total = Decimal(str(doc.total_amount)).quantize(Decimal("0.01"))

        if doc.subtotal is not None:
            subtotal_hdr = Decimal(str(doc.subtotal)).quantize(Decimal("0.01"))
            if abs(sum_gross - subtotal_hdr) > Decimal("0.01"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Subtotal reconciliation failed: sum of pre-discount line amounts ({sum_gross}) "
                        f"does not equal invoice subtotal ({subtotal_hdr})."
                    ),
                )
            effective_subtotal = subtotal_hdr
        else:
            effective_subtotal = sum_gross

        expected_net_lines = (effective_subtotal - sum_line_discounts + sum_line_tax).quantize(Decimal("0.01"))
        if abs(sum_lines - expected_net_lines) > Decimal("0.01"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Net lines reconciliation failed: sum of line totals ({sum_lines}) "
                    f"does not equal subtotal minus line discounts plus line tax ({expected_net_lines})."
                ),
            )

        expected_grand = (effective_subtotal - total_discount + effective_tax).quantize(Decimal("0.01"))
        if abs(expected_grand - invoice_total) > Decimal("0.01"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Grand total reconciliation failed: subtotal - discount + tax ({expected_grand}) "
                    f"does not equal invoice grand total ({invoice_total})."
                ),
            )

        val_errors, val_warnings = DocumentValidationService.validate_and_match(db, doc, lines)
        if val_errors:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Document validation failed: {'; '.join(val_errors)}",
            )
        doc.validation_errors = val_errors
        doc.validation_warnings = val_warnings

        effective_wh_id = doc.distributor_warehouse_id
        effective_dist_id = doc.distributor_id
        effective_hco_id = doc.hco_id
        if effective_wh_id and not effective_dist_id:
            wh = db.query(DistributorWarehouse).filter(DistributorWarehouse.id == effective_wh_id).first()
            if wh:
                effective_dist_id = wh.distributor_id

        acct_filter = (
            Invoice.distributor_id == effective_dist_id
            if effective_dist_id
            else Invoice.hco_id == effective_hco_id
        )
        if order_num:
            dup_inv = (
                db.query(Invoice)
                .filter(
                    acct_filter,
                    or_(Invoice.order_number == order_num, Invoice.invoice_number == order_num),
                    Invoice.status != "voided",
                )
                .first()
            )
            if dup_inv:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"An active invoice ({dup_inv.invoice_number}) already exists for order number '{order_num}'.",
                )

        dist = db.query(Distributor).filter(Distributor.id == effective_dist_id).first() if effective_dist_id else None
        hco_obj = db.query(HCO).filter(HCO.id == effective_hco_id).first() if effective_hco_id else None
        resolved_cust_name = (
            (dist.name if dist else None)
            or (hco_obj.name if hco_obj else None)
            or doc.customer_name
            or doc.buyer_name
        )

        from app.services.invoice_service import InvoiceService, generate_draft_invoice_ref
        if doc.direction == "sale" and doc.source_warehouse_id is not None:
            InvoiceService._validate_and_resolve_source_warehouse(db, doc.source_warehouse_id, actor)
        supply_dt = doc.supply_date or doc.extracted_invoice_date
        inv_number = generate_draft_invoice_ref()

        subtotal_amt = doc.subtotal if doc.subtotal is not None else sum_gross
        taxable_amt = doc.taxable_amount if doc.taxable_amount is not None else max(Decimal("0.00"), invoice_total - tax_hdr)

        draft_invoice = Invoice(
            invoice_number=inv_number,
            supplier_invoice_number=doc.extracted_invoice_number,
            order_number=order_num,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            supply_date=supply_dt,
            employee_id=doc.employee_id,
            employee_name=doc.employee_name,
            whatsapp=doc.whatsapp,
            distributor_id=effective_dist_id,
            hco_id=None if effective_dist_id else effective_hco_id,
            distributor_warehouse_id=effective_wh_id,
            source_warehouse_id=doc.source_warehouse_id,
            customer_name=resolved_cust_name,
            previous_account_balance=doc.previous_account_balance,
            current_account_balance=doc.current_account_balance,
            source_ocr_document_id=doc.id,
            order_id=None,
            issue_date=supply_dt or datetime.now(timezone.utc).date(),
            due_date=None,
            currency=doc.currency or "EGP",
            status="draft",  # Canonical Pending-Approval status; Admin approval (issue) is a separate action
            subtotal=subtotal_amt,
            discount_amount=discount_hdr,
            taxable_amount=taxable_amt,
            tax_amount=tax_hdr,
            total_amount=invoice_total,
            credited_amount=Decimal("0.00"),
            remaining_receivable=invoice_total,
            created_by_id=actor.id,
        )
        db.add(draft_invoice)
        db.flush()

        for ln in lines:
            qty = Decimal(str(ln.quantity))
            unit_p = Decimal(str(ln.unit_price))
            line_sub = ln.line_subtotal if ln.line_subtotal is not None else (qty * unit_p).quantize(Decimal("0.01"))
            line_disc = Decimal(str(ln.discount)).quantize(Decimal("0.01")) if ln.discount is not None else Decimal("0.00")
            line_tax = Decimal(str(ln.tax_amount)).quantize(Decimal("0.01")) if ln.tax_amount is not None else Decimal("0.00")
            line_tot = Decimal(str(ln.line_total)).quantize(Decimal("0.01"))
            db.add(
                InvoiceLine(
                    invoice_id=draft_invoice.id,
                    order_line_id=None,
                    product_id=ln.matched_product_id,
                    product_name=ln.product_name or ln.description or "Item",
                    invoiced_package_quantity=qty,
                    invoiced_quantity=qty,
                    base_unit=ln.unit_of_measure or "unit",
                    unit_price=unit_p,
                    line_subtotal=line_sub,
                    line_discount=line_disc,
                    discount_value=ln.discount_value,
                    discount_type=ln.discount_type,
                    tax_amount=line_tax,
                    line_total=line_tot,
                    batch_number=ln.batch_number,
                    expiry_date=ln.expiry_date,
                    location=ln.location,
                    credited_quantity=Decimal("0.0000"),
                    credited_amount=Decimal("0.00"),
                )
            )

        doc.created_draft_invoice_id = draft_invoice.id
        doc.status = "confirmed"
        doc.reviewed_by_id = actor.id
        doc.reviewed_at = datetime.now(timezone.utc)
        cls._log_review_action(
            db=db,
            document_id=doc.id,
            action="confirmed_to_invoice",
            actor_id=actor.id,
            notes=f"OCR review confirmed; pending invoice '{draft_invoice.invoice_number}' created.",
        )
        log_action(
            db=db,
            action="INVOICE_CREATED_FROM_OCR",
            actor_id=actor.id,
            target_type="Invoice",
            target_id=str(draft_invoice.id),
            new_value={
                "invoice_number": draft_invoice.invoice_number,
                "source_ocr_document_id": str(doc.id),
                "status": draft_invoice.status,
                "total_amount": str(draft_invoice.total_amount),
            },
        )
        db.commit()
        db.refresh(draft_invoice)
        return {
            "status": "success",
            "already_created": False,
            "invoice_id": draft_invoice.id,
            "invoice_number": draft_invoice.invoice_number,
            "invoice_status": draft_invoice.status,
            "document_id": doc.id,
            "document_status": doc.status,
            "message": f"Pending invoice '{draft_invoice.invoice_number}' created successfully.",
        }

    @classmethod
    def delete_document(
        cls,
        db: Session,
        document_id: uuid.UUID,
        actor: User,
        reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Safely deletes an eligible OCR intake document (failed, rejected, uploaded, or non-approved)
        without deleting linked commercial invoices or corrupting financial records.
        Records an immutable AuditLog entry before deletion and cleans up private storage
        only after transaction commit and when no other document references that file.
        """
        doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == document_id).first()
        if not doc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice document not found.")

        if actor.role == "rep" and doc.submitted_by_id != actor.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Representatives can only delete their own unapproved intake documents.",
            )
        if actor.role == "business_unit_manager":
            from app.services.org_scope import get_scoped_rep_ids

            allowed_ids = {actor.id}
            allowed_ids |= get_scoped_rep_ids(db, actor, include_inactive=True) or set()
            if doc.submitted_by_id not in allowed_ids:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied: Document is outside your organizational scope.",
                )

        if doc.status == "approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Approved OCR documents cannot be deleted.",
            )

        running_job = (
            db.query(OCRProcessingJob)
            .filter(OCRProcessingJob.document_id == doc.id, OCRProcessingJob.job_status == "running")
            .first()
        )
        if running_job:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot delete document while an OCR job is actively running.",
            )

        if doc.created_draft_invoice_id:
            linked_inv = db.query(Invoice).filter(Invoice.id == doc.created_draft_invoice_id).first()
            if linked_inv and linked_inv.status != "draft":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot delete OCR document referenced by an issued or active commercial invoice.",
                )

        doc_id_str = str(doc.id)
        doc_number = doc.document_number
        file_path_to_clean = doc.file_path
        other_refs = (
            db.query(InvoiceDocument)
            .filter(InvoiceDocument.file_path == file_path_to_clean, InvoiceDocument.id != doc.id)
            .count()
            if file_path_to_clean
            else 0
        )

        # Preserve immutable audit trail independently of cascade-deleted review logs
        log_action(
            db=db,
            action="OCR_DOCUMENT_DELETED",
            actor_id=actor.id,
            target_type="InvoiceDocument",
            target_id=doc_id_str,
            old_value={
                "document_number": doc_number,
                "status": doc.status,
                "file_hash": doc.file_hash,
                "original_filename": doc.original_filename,
                "submitted_by_id": str(doc.submitted_by_id),
            },
            new_value={"reason": (reason or "").strip() or "Deleted by authorized user"},
        )

        # Detach draft reference if any without deleting commercial Invoice rows
        doc.created_draft_invoice_id = None
        db.delete(doc)
        db.commit()

        file_removed = False
        if file_path_to_clean and other_refs == 0:
            try:
                abs_target = os.path.abspath(file_path_to_clean)
                abs_root = os.path.abspath(UPLOAD_ROOT_DIR)
                if os.path.commonpath([abs_target, abs_root]) == abs_root and os.path.isfile(abs_target):
                    os.remove(abs_target)
                    file_removed = True
            except OSError as exc:
                logger.warning(f"Post-delete file cleanup skipped for {doc_number}: {exc}")

        return {
            "status": "deleted",
            "id": doc_id_str,
            "document_number": doc_number,
            "file_removed": file_removed,
            "message": f"Document '{doc_number}' deleted.",
        }

    # ── Audit Log Helper ──────────────────────────────────────────────────────

    @staticmethod
    def _log_review_action(
        db: Session,
        document_id: uuid.UUID,
        action: str,
        actor_id: uuid.UUID,
        field_name: Optional[str] = None,
        previous_value: Optional[str] = None,
        new_value: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> None:
        log = InvoiceDocumentReviewLog(
            document_id=document_id,
            action=action,
            field_name=field_name,
            previous_value=previous_value,
            new_value=new_value,
            notes=notes,
            actor_id=actor_id,
        )
        db.add(log)

    @classmethod
    def _notify_managers_for_review(cls, db: Session, doc: InvoiceDocument) -> List[str]:
        """
        Notify the submitting rep's first-line manager (via users.manager_id)
        and business-unit manager (via users.business_unit) when a document
        enters 'needs_review'. Never crashes on missing managers or SMTP errors,
        and logs every skipped or failed delivery.
        """
        from app.core.config import settings
        from app.services.email_service import EmailDeliveryError, EmailService

        if (doc.extra_fields or {}).get("manager_review_notified_at"):
            logger.info(
                "Skipping duplicate manager review notification for document %s (already notified at %s).",
                doc.id,
                doc.extra_fields.get("manager_review_notified_at"),
            )
            return []

        submitter = db.query(User).filter(User.id == doc.submitted_by_id).first()
        if not submitter or submitter.role != "rep":
            logger.info(
                "Skipping manager review notification for document %s: submitter %s has role '%s' (not 'rep').",
                doc.id,
                doc.submitted_by_id,
                submitter.role if submitter else None,
            )
            return []

        recipients_by_id: Dict[uuid.UUID, User] = {}

        if submitter.manager_id:
            mgr = (
                db.query(User)
                .filter(User.id == submitter.manager_id, User.is_active.is_(True))
                .first()
            )
            if mgr and mgr.email:
                recipients_by_id[mgr.id] = mgr
            else:
                logger.warning(
                    "Rep %s (%s) manager_id=%s did not resolve to an active user with email for document %s.",
                    submitter.id,
                    submitter.full_name,
                    submitter.manager_id,
                    doc.id,
                )
        else:
            logger.warning(
                "Rep %s (%s) has no manager_id configured for document %s.",
                submitter.id,
                submitter.full_name,
                doc.id,
            )

        # Walk up the manager_id chain so a BUM above an FLM is also notified
        if submitter.manager_id:
            direct_mgr = db.query(User).filter(User.id == submitter.manager_id).first()
            if direct_mgr and direct_mgr.manager_id:
                upper_mgr = (
                    db.query(User)
                    .filter(User.id == direct_mgr.manager_id, User.is_active.is_(True))
                    .first()
                )
                if upper_mgr and upper_mgr.email:
                    recipients_by_id[upper_mgr.id] = upper_mgr

        if not recipients_by_id:
            logger.warning(
                "No manager recipients resolved for rep %s (document %s); review notification not sent.",
                submitter.id,
                doc.id,
            )
            return []

        document_ref = (
            doc.order_number
            or doc.extracted_invoice_number
            or doc.document_number
            or str(doc.id)
        )
        amount_display = (
            f"{doc.total_amount} {doc.currency or 'EGP'}"
            if doc.total_amount is not None
            else "Unresolved"
        )
        review_url = f"{settings.FRONTEND_URL}/ocr-invoices/{doc.id}"

        sent_emails: List[str] = []
        failed_errors: List[str] = []
        for manager in recipients_by_id.values():
            try:
                EmailService.send_invoice_review_notification(
                    to_email=manager.email,
                    manager_name=manager.full_name or "Manager",
                    rep_name=submitter.full_name or submitter.email,
                    document_ref=document_ref,
                    document_id=str(doc.id),
                    amount_display=amount_display,
                    review_url=review_url,
                )
                sent_emails.append(manager.email)
            except EmailDeliveryError as exc:
                logger.warning(
                    "Failed to send manager review email for document %s to %s: %s",
                    doc.id,
                    EmailService._mask_email(manager.email),
                    exc,
                )
                failed_errors.append(str(exc))

        if sent_emails:
            doc.extra_fields = {
                **(doc.extra_fields or {}),
                "manager_review_notified_at": datetime.now(timezone.utc).isoformat(),
            }
            db.commit()
        elif failed_errors:
            warnings = list(doc.validation_warnings or [])
            msg = "Manager email notification could not be delivered (SMTP unconfigured or failed)."
            if msg not in warnings:
                warnings.append(msg)
            doc.validation_warnings = warnings
            doc.extra_fields = {
                **(doc.extra_fields or {}),
                "manager_notification_error": failed_errors[0],
            }
            db.commit()

        return sent_emails
