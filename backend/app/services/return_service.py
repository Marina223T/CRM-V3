import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, selectinload

from app.models.hco import HCO
from app.models.inventory import Batch, StockMovement
from app.models.invoice import CreditNote, CreditNoteLine, Invoice, InvoiceLine
from app.models.product import Product
from app.models.returns import (
    ReturnReceipt,
    ReturnReceiptLine,
    ReturnRequest,
    ReturnRequestLine,
)
from app.models.sell_in import SellInOrder
from app.models.sell_out import Distributor
from app.models.user import User
from app.models.warehouse import Warehouse
from app.schemas.invoice import CreditNoteCreate, CreditNoteLineCreate
from app.schemas.returns import (
    ReturnApproveCreditRequest,
    ReturnInspectRequest,
    ReturnReceiveCreate,
    ReturnRejectRequest,
    ReturnRequestCreate,
)
from app.services.audit_service import log_action
from app.services.inventory_service import InventoryService, WarehouseService
from app.services.invoice_service import InvoiceService, _accessible_rep_ids


def _next_return_number(db: Session) -> str:
    year = datetime.now(timezone.utc).year
    prefix = f"RET-{year}-"
    count = db.query(ReturnRequest).filter(ReturnRequest.return_number.like(f"{prefix}%")).count()
    return f"{prefix}{count + 1:04d}-{uuid.uuid4().hex[:4].upper()}"


def _next_receipt_number(db: Session) -> str:
    year = datetime.now(timezone.utc).year
    prefix = f"RRCP-{year}-"
    count = db.query(ReturnReceipt).filter(ReturnReceipt.receipt_number.like(f"{prefix}%")).count()
    return f"{prefix}{count + 1:04d}-{uuid.uuid4().hex[:4].upper()}"


class ReturnService:
    @staticmethod
    def _enrich_return(ret: ReturnRequest) -> Dict[str, Any]:
        cust_type = "hco" if ret.hco_id else ("distributor" if ret.distributor_id else None)
        cust_id = ret.hco_id or ret.distributor_id
        cust_name = (
            ret.hco.name
            if ret.hco
            else (
                ret.distributor.name
                if ret.distributor
                else (ret.invoice.customer_name if ret.invoice else None)
            )
        )
        return {
            "id": ret.id,
            "return_number": ret.return_number,
            "invoice_id": ret.invoice_id,
            "invoice_number": ret.invoice.invoice_number if ret.invoice else None,
            "distributor_id": ret.distributor_id,
            "distributor_name": cust_name,
            "hco_id": ret.hco_id,
            "hco_name": ret.hco.name if ret.hco else None,
            "customer_type": cust_type,
            "customer_id": cust_id,
            "customer_name": cust_name,
            "receiving_warehouse_id": ret.receiving_warehouse_id,
            "receiving_warehouse_name": ret.receiving_warehouse.name if ret.receiving_warehouse else None,
            "credit_note_id": ret.credit_note_id,
            "credit_note_number": ret.credit_note.credit_note_number if ret.credit_note else None,
            "status": ret.status,
            "request_status": ret.request_status,
            "receiving_status": ret.receiving_status,
            "inspection_status": ret.inspection_status,
            "financial_status": ret.financial_status,
            "reason": ret.reason,
            "notes": ret.notes,
            "rejection_reason": ret.rejection_reason,
            "requested_by_id": ret.requested_by_id,
            "requested_by_name": ret.requester.full_name if ret.requester else None,
            "approved_by_id": ret.approved_by_id,
            "approved_by_name": ret.approver.full_name if ret.approver else None,
            "approved_at": ret.approved_at,
            "created_at": ret.created_at,
            "updated_at": ret.updated_at,
            "lines": [
                {
                    "id": l.id,
                    "invoice_line_id": l.invoice_line_id,
                    "product_id": l.product_id,
                    "product_name": l.product.name if l.product else None,
                    "product_code": l.product.code if l.product else None,
                    "batch_id": l.batch_id,
                    "original_batch_number": l.original_batch_number,
                    "requested_package_quantity": l.requested_package_quantity,
                    "requested_quantity": l.requested_quantity,
                    "base_unit": l.base_unit,
                    "unit_price": l.unit_price,
                    "received_quantity": l.received_quantity,
                    "saleable_quantity": l.saleable_quantity,
                    "quarantine_quantity": l.quarantine_quantity,
                    "damaged_quantity": l.damaged_quantity,
                    "credited_quantity": l.credited_quantity,
                    "reason": l.reason,
                }
                for l in (ret.lines or [])
            ],
            "receipts": [
                {
                    "id": r.id,
                    "receipt_number": r.receipt_number,
                    "return_request_id": r.return_request_id,
                    "warehouse_id": r.warehouse_id,
                    "warehouse_name": r.warehouse.name if r.warehouse else None,
                    "received_date": r.received_date,
                    "received_by_id": r.received_by_id,
                    "received_by_name": r.receiver.full_name if r.receiver else None,
                    "notes": r.notes,
                    "created_at": r.created_at,
                    "lines": [
                        {
                            "id": rl.id,
                            "return_request_line_id": rl.return_request_line_id,
                            "product_id": rl.product_id,
                            "product_name": rl.product.name if rl.product else None,
                            "product_code": rl.product.code if rl.product else None,
                            "batch_id": rl.batch_id,
                            "batch_number": rl.batch.batch_number if rl.batch else None,
                            "expiry_date": rl.batch.expiry_date if rl.batch else None,
                            "received_package_quantity": rl.received_package_quantity,
                            "received_quantity": rl.received_quantity,
                            "base_unit": rl.base_unit,
                            "inspection_status": rl.inspection_status,
                            "saleable_quantity": rl.saleable_quantity,
                            "quarantine_quantity": rl.quarantine_quantity,
                            "damaged_quantity": rl.damaged_quantity,
                            "inspected_by_id": rl.inspected_by_id,
                            "inspected_by_name": rl.inspector.full_name if rl.inspector else None,
                            "inspected_at": rl.inspected_at,
                            "inspection_notes": rl.inspection_notes,
                            "receipt_movement_id": rl.receipt_movement_id,
                            "disposition_movement_id": rl.disposition_movement_id,
                            "created_at": rl.created_at,
                        }
                        for rl in (r.lines or [])
                    ],
                }
                for r in (ret.receipts or [])
            ],
        }

    @staticmethod
    def _check_invoice_scope(db: Session, inv: Invoice, current_user: User) -> None:
        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None:
            in_scope = (
                (inv.order is not None and inv.order.rep_id in accessible_reps)
                or (inv.employee_id is not None and inv.employee_id in accessible_reps)
                or (inv.created_by_id in accessible_reps)
                or (inv.created_by_id == current_user.id)
            )
            if not in_scope:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You do not have permission to access returns for this invoice.",
                )

    @staticmethod
    def _scope_filter(db: Session, current_user: User):
        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is None:
            return None
        inv_scope_filter = or_(
            Invoice.order.has(SellInOrder.rep_id.in_(accessible_reps)),
            Invoice.employee_id.in_(accessible_reps),
            Invoice.created_by_id.in_(accessible_reps),
            Invoice.created_by_id == current_user.id,
        )
        return or_(
            ReturnRequest.requested_by_id == current_user.id,
            ReturnRequest.requested_by_id.in_(accessible_reps),
            ReturnRequest.invoice.has(inv_scope_filter),
            ReturnRequest.lines.any(
                ReturnRequestLine.invoice_line.has(
                    InvoiceLine.invoice.has(inv_scope_filter)
                )
            ),
        )

    @staticmethod
    def list_returns(
        db: Session,
        current_user: User,
        status_filter: Optional[str] = None,
        invoice_id: Optional[uuid.UUID] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> Tuple[List[Dict[str, Any]], int]:
        if current_user.role == "marketing_manager":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Marketing Managers cannot access customer return requests.",
            )

        query = db.query(ReturnRequest).options(
            selectinload(ReturnRequest.lines).selectinload(ReturnRequestLine.product),
            selectinload(ReturnRequest.lines).selectinload(ReturnRequestLine.invoice_line).selectinload(InvoiceLine.invoice),
            selectinload(ReturnRequest.receipts).selectinload(ReturnReceipt.lines),
            selectinload(ReturnRequest.invoice),
            selectinload(ReturnRequest.distributor),
            selectinload(ReturnRequest.hco),
            selectinload(ReturnRequest.receiving_warehouse),
            selectinload(ReturnRequest.credit_note),
            selectinload(ReturnRequest.requester),
            selectinload(ReturnRequest.approver),
        )

        scope_filter = ReturnService._scope_filter(db, current_user)
        if scope_filter is not None:
            query = query.filter(scope_filter)

        if status_filter and status_filter != "all":
            query = query.filter(ReturnRequest.status == status_filter)
        if invoice_id:
            query = query.filter(
                or_(
                    ReturnRequest.invoice_id == invoice_id,
                    ReturnRequest.lines.any(
                        ReturnRequestLine.invoice_line.has(InvoiceLine.invoice_id == invoice_id)
                    ),
                )
            )
        if search and search.strip():
            s = f"%{search.strip().lower()}%"
            query = query.filter(
                or_(
                    func.lower(ReturnRequest.return_number).like(s),
                    func.lower(ReturnRequest.reason).like(s),
                    ReturnRequest.invoice.has(func.lower(Invoice.invoice_number).like(s)),
                    ReturnRequest.lines.any(
                        ReturnRequestLine.invoice_line.has(
                            InvoiceLine.invoice.has(func.lower(Invoice.invoice_number).like(s))
                        )
                    ),
                    ReturnRequest.distributor.has(func.lower(Distributor.name).like(s)),
                    ReturnRequest.hco.has(func.lower(HCO.name).like(s)),
                )
            )

        total = query.count()
        items = (
            query.order_by(ReturnRequest.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return [ReturnService._enrich_return(r) for r in items], total

    @staticmethod
    def get_return(db: Session, return_id: uuid.UUID, current_user: User) -> Dict[str, Any]:
        if current_user.role == "marketing_manager":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Marketing Managers cannot access customer return requests.",
            )
        ret = db.query(ReturnRequest).filter(ReturnRequest.id == return_id).first()
        if not ret:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return request not found.")
        if ret.requested_by_id != current_user.id:
            if ret.invoice is not None:
                ReturnService._check_invoice_scope(db, ret.invoice, current_user)
            else:
                accessible_reps = _accessible_rep_ids(db, current_user)
                if accessible_reps is not None and ret.requested_by_id not in accessible_reps:
                    line_invoices = [l.invoice_line.invoice for l in (ret.lines or []) if l.invoice_line and l.invoice_line.invoice]
                    if not line_invoices:
                        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
                    any_in_scope = False
                    for inv in line_invoices:
                        try:
                            ReturnService._check_invoice_scope(db, inv, current_user)
                            any_in_scope = True
                            break
                        except HTTPException:
                            continue
                    if not any_in_scope:
                        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
        return ReturnService._enrich_return(ret)

    @staticmethod
    def _validate_customer_access(
        db: Session,
        customer_type: str,
        customer_id: uuid.UUID,
        current_user: User,
    ) -> Any:
        if current_user.role == "marketing_manager":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Marketing Managers cannot create or access customer return requests.",
            )
        if customer_type == "distributor":
            dist = db.query(Distributor).filter(Distributor.id == customer_id, Distributor.is_active.is_(True)).first()
            if not dist:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Distributor customer not found or inactive.")
            return dist
        if customer_type == "hco":
            hco = db.query(HCO).filter(HCO.id == customer_id, HCO.is_active.is_(True)).first()
            if not hco:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Healthcare organization customer not found or inactive.")
            from app.services.crm_service import get_authorized_rep_ids
            auth_reps = get_authorized_rep_ids(db, current_user)
            if auth_reps is not None and hco.assigned_rep_id is not None and hco.assigned_rep_id not in auth_reps:
                # Also allow if user has an in-scope invoice for this HCO
                has_inv = ReturnService._eligible_invoice_lines_query(
                    db, current_user, "hco", customer_id
                ).first()
                if not has_inv:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="You do not have permission to create returns for this customer.",
                    )
            return hco
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid customer_type.")

    @staticmethod
    def _eligible_invoice_lines_query(
        db: Session,
        current_user: User,
        customer_type: str,
        customer_id: uuid.UUID,
        product_id: Optional[uuid.UUID] = None,
        for_update: bool = False,
    ):
        from sqlalchemy import select
        q = (
            db.query(InvoiceLine)
            .join(Invoice, InvoiceLine.invoice_id == Invoice.id)
            .filter(
                Invoice.status.in_(("issued", "partially_credited", "partially_paid")),
                InvoiceLine.product_id.isnot(None),
            )
        )
        if customer_type == "distributor":
            q = q.filter(Invoice.distributor_id == customer_id)
        else:
            q = q.filter(Invoice.hco_id == customer_id)

        if product_id is not None:
            q = q.filter(InvoiceLine.product_id == product_id)

        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None:
            order_subq = select(SellInOrder.id).where(SellInOrder.rep_id.in_(accessible_reps))
            q = q.filter(
                or_(
                    Invoice.order_id.in_(order_subq),
                    Invoice.employee_id.in_(accessible_reps),
                    Invoice.created_by_id.in_(accessible_reps),
                    Invoice.created_by_id == current_user.id,
                )
            )

        q = q.order_by(Invoice.issue_date.asc(), InvoiceLine.created_at.asc(), InvoiceLine.id.asc())
        if for_update:
            q = q.with_for_update(of=InvoiceLine)
        return q

    @staticmethod
    def _line_reserved_quantity(db: Session, invoice_line_id: uuid.UUID) -> Decimal:
        # Only active (uncredited) return requests reserve quantity; approved returns are
        # already reflected in InvoiceLine.credited_quantity, and rejected/cancelled are released.
        active_return_reserved = (
            db.query(func.coalesce(func.sum(ReturnRequestLine.requested_quantity), Decimal("0.0000")))
            .join(ReturnRequest, ReturnRequestLine.return_request_id == ReturnRequest.id)
            .filter(
                ReturnRequestLine.invoice_line_id == invoice_line_id,
                ReturnRequest.status.in_(["pending", "partially_received", "received", "inspected"]),
            )
            .scalar()
        ) or Decimal("0.0000")
        pending_cn_reserved = (
            db.query(func.coalesce(func.sum(CreditNoteLine.credited_quantity), Decimal("0.0000")))
            .join(CreditNote, CreditNoteLine.credit_note_id == CreditNote.id)
            .filter(
                CreditNoteLine.invoice_line_id == invoice_line_id,
                CreditNote.status == "pending",
            )
            .scalar()
        ) or Decimal("0.0000")
        return Decimal(str(active_return_reserved)) + Decimal(str(pending_cn_reserved))

    @staticmethod
    def get_eligible_customers(db: Session, current_user: User) -> List[Dict[str, Any]]:
        if current_user.role == "marketing_manager":
            return []

        from app.services.crm_service import get_authorized_rep_ids
        accessible_reps = _accessible_rep_ids(db, current_user)
        auth_crm_reps = get_authorized_rep_ids(db, current_user)

        # Find which customers have >= 1 eligible invoice line with remaining returnable qty > 0
        inv_lines_q = (
            db.query(InvoiceLine, Invoice)
            .join(Invoice, InvoiceLine.invoice_id == Invoice.id)
            .join(Product, InvoiceLine.product_id == Product.id)
            .filter(
                Invoice.status.in_(("issued", "partially_credited", "partially_paid")),
                Product.is_active.is_(True),
            )
        )
        if accessible_reps is not None:
            from sqlalchemy import select
            order_subq = select(SellInOrder.id).where(SellInOrder.rep_id.in_(accessible_reps))
            inv_lines_q = inv_lines_q.filter(
                or_(
                    Invoice.order_id.in_(order_subq),
                    Invoice.employee_id.in_(accessible_reps),
                    Invoice.created_by_id.in_(accessible_reps),
                    Invoice.created_by_id == current_user.id,
                )
            )

        eligible_dist_ids = set()
        eligible_hco_ids = set()
        for inv_line, inv in inv_lines_q.all():
            rem = inv_line.invoiced_quantity - inv_line.credited_quantity - ReturnService._line_reserved_quantity(db, inv_line.id)
            if rem > Decimal("0.0001"):
                if inv.distributor_id:
                    eligible_dist_ids.add(inv.distributor_id)
                if inv.hco_id:
                    eligible_hco_ids.add(inv.hco_id)

        items: List[Dict[str, Any]] = []
        if eligible_dist_ids:
            dist_q = (
                db.query(Distributor)
                .filter(Distributor.is_active.is_(True), Distributor.id.in_(eligible_dist_ids))
                .order_by(Distributor.name.asc())
            )
            for d in dist_q.all():
                items.append({
                    "customer_type": "distributor",
                    "customer_id": d.id,
                    "customer_name": d.name,
                    "has_eligible_sales": True,
                })

        if eligible_hco_ids:
            hco_q = (
                db.query(HCO)
                .filter(HCO.is_active.is_(True), HCO.id.in_(eligible_hco_ids))
                .order_by(HCO.name.asc())
            )
            if auth_crm_reps is not None:
                hco_q = hco_q.filter(or_(HCO.assigned_rep_id.in_(auth_crm_reps), HCO.id.in_(eligible_hco_ids)))
            for h in hco_q.all():
                items.append({
                    "customer_type": "hco",
                    "customer_id": h.id,
                    "customer_name": h.name,
                    "has_eligible_sales": True,
                })

        items.sort(key=lambda x: x["customer_name"].lower())
        return items

    @staticmethod
    def get_eligible_products(
        db: Session,
        current_user: User,
        customer_type: str,
        customer_id: uuid.UUID,
    ) -> List[Dict[str, Any]]:
        ReturnService._validate_customer_access(db, customer_type, customer_id, current_user)
        lines = (
            ReturnService._eligible_invoice_lines_query(db, current_user, customer_type, customer_id)
            .join(Product, InvoiceLine.product_id == Product.id)
            .filter(Product.is_active.is_(True))
            .all()
        )

        by_prod: Dict[uuid.UUID, Dict[str, Any]] = {}
        for inv_line in lines:
            rem_base = inv_line.invoiced_quantity - inv_line.credited_quantity - ReturnService._line_reserved_quantity(db, inv_line.id)
            if rem_base <= Decimal("0.0001"):
                continue
            factor = (
                inv_line.invoiced_quantity / inv_line.invoiced_package_quantity
                if inv_line.invoiced_package_quantity > 0
                else Decimal("1")
            )
            rem_pkg = (rem_base / factor).quantize(Decimal("0.0001"))
            pid = inv_line.product_id
            prod = inv_line.product
            if pid not in by_prod:
                by_prod[pid] = {
                    "product_id": pid,
                    "product_name": prod.name if prod else (inv_line.product_name or "Product"),
                    "product_code": prod.code if prod else None,
                    "base_unit": inv_line.base_unit,
                    "remaining_package_quantity": Decimal("0.0000"),
                    "remaining_quantity": Decimal("0.0000"),
                    "unit_price": inv_line.unit_price,
                    "_batches": {},
                }
            by_prod[pid]["remaining_package_quantity"] += rem_pkg
            by_prod[pid]["remaining_quantity"] += rem_base

            if inv_line.batch_number:
                bkey = inv_line.batch_number.strip().lower()
                if bkey not in by_prod[pid]["_batches"]:
                    matched_batch = (
                        db.query(Batch)
                        .filter(Batch.product_id == pid, func.lower(Batch.batch_number) == bkey)
                        .first()
                    )
                    by_prod[pid]["_batches"][bkey] = {
                        "batch_id": matched_batch.id if matched_batch else None,
                        "batch_number": inv_line.batch_number.strip(),
                        "expiry_date": matched_batch.expiry_date if matched_batch else inv_line.expiry_date,
                        "remaining_package_quantity": Decimal("0.0000"),
                        "remaining_quantity": Decimal("0.0000"),
                    }
                by_prod[pid]["_batches"][bkey]["remaining_package_quantity"] += rem_pkg
                by_prod[pid]["_batches"][bkey]["remaining_quantity"] += rem_base

        result = []
        for p in sorted(by_prod.values(), key=lambda x: x["product_name"].lower()):
            batches = list(p.pop("_batches").values())
            p["batches"] = batches
            result.append(p)
        return result

    @staticmethod
    def create_return_request(
        db: Session,
        payload: ReturnRequestCreate,
        current_user: User,
        ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        if current_user.role == "marketing_manager":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Marketing Managers cannot create return requests.",
            )

        if payload.idempotency_key:
            dup = db.query(ReturnRequest).filter(ReturnRequest.idempotency_key == payload.idempotency_key).first()
            if dup:
                return ReturnService._enrich_return(dup)

        if payload.receiving_warehouse_id:
            if current_user.role != "admin":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only Administrators can select or change the receiving warehouse.",
                )
            wh = db.query(Warehouse).filter(Warehouse.id == payload.receiving_warehouse_id, Warehouse.is_active.is_(True)).first()
            if not wh:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Receiving warehouse is invalid or inactive.")

        now = datetime.now(timezone.utc)
        ret_id = uuid.uuid4()
        req_lines: List[ReturnRequestLine] = []

        # ── Mode A: Standalone customer + product request (automatic invoice-line allocation) ──
        if payload.invoice_id is None:
            if not payload.customer_type or not payload.customer_id:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="customer_type and customer_id are required when creating a standalone return request.",
                )
            ReturnService._validate_customer_access(db, payload.customer_type, payload.customer_id, current_user)
            allocated_invoice_ids: set[uuid.UUID] = set()
            # Track in-transaction allocations across lines in the same request
            in_tx_allocated: Dict[uuid.UUID, Decimal] = {}

            for line_in in payload.lines:
                if not line_in.product_id:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="product_id is required on each return line.",
                    )
                prod = db.query(Product).filter(Product.id == line_in.product_id, Product.is_active.is_(True)).first()
                if not prod:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Product not found or inactive.",
                    )

                target_batch_num: Optional[str] = None
                explicit_batch: Optional[Batch] = None
                if line_in.batch_id:
                    explicit_batch = db.query(Batch).filter(Batch.id == line_in.batch_id).first()
                    if not explicit_batch or explicit_batch.product_id != prod.id:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Selected batch does not exist or does not belong to this product.",
                        )
                    target_batch_num = explicit_batch.batch_number.strip().lower()
                elif line_in.batch_number and line_in.batch_number.strip():
                    target_batch_num = line_in.batch_number.strip().lower()

                candidate_lines = ReturnService._eligible_invoice_lines_query(
                    db,
                    current_user,
                    payload.customer_type,
                    payload.customer_id,
                    product_id=prod.id,
                    for_update=True,
                ).all()

                if not candidate_lines:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"{prod.name} cannot be returned because no eligible issued sale of this product was found for this customer.",
                    )

                eligible_entries: List[Tuple[InvoiceLine, Decimal, Decimal]] = []
                total_rem_pkg = Decimal("0.0000")
                for inv_line in candidate_lines:
                    if target_batch_num is not None:
                        line_bnum = (inv_line.batch_number or "").strip().lower()
                        if line_bnum != target_batch_num:
                            continue
                    factor = (
                        inv_line.invoiced_quantity / inv_line.invoiced_package_quantity
                        if inv_line.invoiced_package_quantity > 0
                        else Decimal("1")
                    )
                    already_reserved = ReturnService._line_reserved_quantity(db, inv_line.id) + in_tx_allocated.get(inv_line.id, Decimal("0.0000"))
                    rem_base = inv_line.invoiced_quantity - inv_line.credited_quantity - already_reserved
                    if rem_base > Decimal("0.0001"):
                        rem_pkg = (rem_base / factor).quantize(Decimal("0.0001"))
                        eligible_entries.append((inv_line, factor, rem_base))
                        total_rem_pkg += rem_pkg

                if not eligible_entries:
                    if target_batch_num is not None:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Batch '{explicit_batch.batch_number if explicit_batch else line_in.batch_number}' for '{prod.name}' was not sold to this customer or has no remaining returnable quantity.",
                        )
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"{prod.name} cannot be returned because no eligible issued sale of this product was found for this customer.",
                    )

                req_pkg_remaining = line_in.requested_package_quantity
                if req_pkg_remaining > total_rem_pkg + Decimal("0.0001"):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Requested quantity ({req_pkg_remaining}) for '{prod.name}' exceeds remaining returnable quantity ({total_rem_pkg}).",
                    )

                for inv_line, factor, rem_base in eligible_entries:
                    if req_pkg_remaining <= Decimal("0.0000"):
                        break
                    rem_pkg_line = (rem_base / factor).quantize(Decimal("0.0001"))
                    alloc_pkg = min(req_pkg_remaining, rem_pkg_line)
                    alloc_base = min(rem_base, (alloc_pkg * factor).quantize(Decimal("0.0001")))
                    if alloc_pkg <= Decimal("0.0000") or alloc_base <= Decimal("0.0000"):
                        continue

                    matched_batch = explicit_batch
                    if not matched_batch and inv_line.batch_number:
                        matched_batch = (
                            db.query(Batch)
                            .filter(
                                Batch.product_id == prod.id,
                                func.lower(Batch.batch_number) == inv_line.batch_number.strip().lower(),
                            )
                            .first()
                        )

                    req_lines.append(
                        ReturnRequestLine(
                            id=uuid.uuid4(),
                            return_request_id=ret_id,
                            invoice_line_id=inv_line.id,
                            product_id=prod.id,
                            batch_id=matched_batch.id if matched_batch else None,
                            original_batch_number=inv_line.batch_number or (matched_batch.batch_number if matched_batch else None),
                            requested_package_quantity=alloc_pkg,
                            requested_quantity=alloc_base,
                            base_unit=inv_line.base_unit,
                            unit_price=inv_line.unit_price,
                            reason=line_in.reason or payload.reason,
                            created_at=now,
                        )
                    )
                    in_tx_allocated[inv_line.id] = in_tx_allocated.get(inv_line.id, Decimal("0.0000")) + alloc_base
                    allocated_invoice_ids.add(inv_line.invoice_id)
                    req_pkg_remaining -= alloc_pkg

            ret = ReturnRequest(
                id=ret_id,
                return_number=_next_return_number(db),
                invoice_id=next(iter(allocated_invoice_ids)) if len(allocated_invoice_ids) == 1 else None,
                distributor_id=payload.customer_id if payload.customer_type == "distributor" else None,
                hco_id=payload.customer_id if payload.customer_type == "hco" else None,
                receiving_warehouse_id=payload.receiving_warehouse_id,
                status="pending",
                request_status="submitted",
                receiving_status="not_received",
                inspection_status="not_started",
                financial_status="pending",
                reason=payload.reason.strip(),
                notes=payload.notes.strip() if payload.notes else None,
                requested_by_id=current_user.id,
                idempotency_key=payload.idempotency_key,
                created_at=now,
                updated_at=now,
            )
            db.add(ret)
            for rl in req_lines:
                db.add(rl)
            db.flush()

            log_action(
                db=db,
                action="RETURN_REQUEST_CREATED",
                actor_id=current_user.id,
                target_type="return_request",
                target_id=str(ret.id),
                new_value={
                    "return_number": ret.return_number,
                    "customer_type": payload.customer_type,
                    "customer_id": str(payload.customer_id),
                    "allocated_invoice_ids": [str(iid) for iid in sorted(allocated_invoice_ids, key=str)],
                    "lines_count": len(req_lines),
                },
                ip_address=ip,
            )
            db.commit()
            db.refresh(ret)
            return ReturnService._enrich_return(ret)

        # ── Mode B: Legacy invoice-linked request (backward-compatible) ──
        inv = db.query(Invoice).filter(Invoice.id == payload.invoice_id).with_for_update().first()
        if not inv:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target invoice not found.")

        ReturnService._check_invoice_scope(db, inv, current_user)

        if inv.status not in ("issued", "partially_credited", "partially_paid"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Returns can only be requested against issued invoices (current: '{inv.status}').",
            )

        for line_in in payload.lines:
            if not line_in.invoice_line_id:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="invoice_line_id is required when invoice_id is specified.",
                )
            inv_line = (
                db.query(InvoiceLine)
                .filter(InvoiceLine.id == line_in.invoice_line_id, InvoiceLine.invoice_id == inv.id)
                .with_for_update()
                .first()
            )
            if not inv_line:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Invoice line {line_in.invoice_line_id} not found on this invoice.",
                )
            if not inv_line.product_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invoice line must be linked to a catalog product before creating a return.",
                )

            factor = (
                inv_line.invoiced_quantity / inv_line.invoiced_package_quantity
                if inv_line.invoiced_package_quantity > 0
                else Decimal("1")
            )
            req_base_qty = (line_in.requested_package_quantity * factor).quantize(Decimal("0.0001"))
            already_requested = ReturnService._line_reserved_quantity(db, inv_line.id)

            remaining_returnable = inv_line.invoiced_quantity - inv_line.credited_quantity - already_requested
            if req_base_qty > remaining_returnable + Decimal("0.0001"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Requested quantity ({req_base_qty}) exceeds remaining returnable quantity ({remaining_returnable}).",
                )

            matched_batch = None
            if inv_line.batch_number:
                matched_batch = (
                    db.query(Batch)
                    .filter(
                        Batch.product_id == inv_line.product_id,
                        func.lower(Batch.batch_number) == inv_line.batch_number.strip().lower(),
                    )
                    .first()
                )

            req_lines.append(
                ReturnRequestLine(
                    id=uuid.uuid4(),
                    return_request_id=ret_id,
                    invoice_line_id=inv_line.id,
                    product_id=inv_line.product_id,
                    batch_id=matched_batch.id if matched_batch else None,
                    original_batch_number=inv_line.batch_number,
                    requested_package_quantity=line_in.requested_package_quantity,
                    requested_quantity=req_base_qty,
                    base_unit=inv_line.base_unit,
                    unit_price=inv_line.unit_price,
                    reason=line_in.reason or payload.reason,
                    created_at=now,
                )
            )

        ret = ReturnRequest(
            id=ret_id,
            return_number=_next_return_number(db),
            invoice_id=inv.id,
            distributor_id=inv.distributor_id,
            hco_id=inv.hco_id,
            receiving_warehouse_id=payload.receiving_warehouse_id,
            status="pending",
            request_status="submitted",
            receiving_status="not_received",
            inspection_status="not_started",
            financial_status="pending",
            reason=payload.reason.strip(),
            notes=payload.notes.strip() if payload.notes else None,
            requested_by_id=current_user.id,
            idempotency_key=payload.idempotency_key,
            created_at=now,
            updated_at=now,
        )
        db.add(ret)
        for rl in req_lines:
            db.add(rl)
        db.flush()

        log_action(
            db=db,
            action="RETURN_REQUEST_CREATED",
            actor_id=current_user.id,
            target_type="return_request",
            target_id=str(ret.id),
            new_value={
                "return_number": ret.return_number,
                "invoice_id": str(inv.id),
                "lines_count": len(req_lines),
            },
            ip_address=ip,
        )
        db.commit()
        db.refresh(ret)
        return ReturnService._enrich_return(ret)

    @staticmethod
    def _ensure_warehouse_receive_access(db: Session, warehouse_id: uuid.UUID, actor: User) -> Warehouse:
        wh = db.query(Warehouse).filter(Warehouse.id == warehouse_id).first()
        if not wh or not wh.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Receiving warehouse is invalid or inactive.")
        if actor.role != "admin":
            accessible_wh = WarehouseService.get_accessible_warehouse_ids(db, actor)
            if accessible_wh is not None and warehouse_id not in accessible_wh:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You are not assigned to receive goods into this warehouse.",
                )
        return wh

    @staticmethod
    def receive_goods(
        db: Session,
        return_id: uuid.UUID,
        payload: ReturnReceiveCreate,
        actor: User,
        ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Physically receive returned goods into a warehouse's QUARANTINE stock.
        Does NOT add to saleable StockBalance.quantity until inspected & released.
        """
        from app.services.org_scope import has_effective_permission

        if not has_effective_permission(db, actor, "can_approve_invoices"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to receive returned goods into a warehouse.",
            )

        if payload.idempotency_key:
            dup_rcpt = db.query(ReturnReceipt).filter(ReturnReceipt.idempotency_key == payload.idempotency_key).first()
            if dup_rcpt:
                ret_existing = db.query(ReturnRequest).filter(ReturnRequest.id == dup_rcpt.return_request_id).first()
                return ReturnService._enrich_return(ret_existing)

        ret = db.query(ReturnRequest).filter(ReturnRequest.id == return_id).with_for_update().first()
        if not ret:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return request not found.")
        if ret.status in ("rejected", "cancelled"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot receive goods for a '{ret.status}' return request.",
            )

        from app.core.config import settings
        from app.models.inventory import RepStockDeduction
        from app.services.inventory_service import RepAllocationService

        invoice_ids: set[uuid.UUID] = set()
        if ret.invoice_id:
            invoice_ids.add(ret.invoice_id)
        for rl in ret.lines or []:
            if rl.invoice_line and rl.invoice_line.invoice_id:
                invoice_ids.add(rl.invoice_line.invoice_id)

        rep_deductions: list[RepStockDeduction] = []
        if settings.SALE_STOCK_SOURCE == "rep" and invoice_ids:
            rep_deductions = (
                db.query(RepStockDeduction)
                .filter(
                    RepStockDeduction.invoice_id.in_(list(invoice_ids)),
                    RepStockDeduction.is_reversed.is_(False),
                )
                .order_by(RepStockDeduction.created_at.asc(), RepStockDeduction.id.asc())
                .all()
            )

        if settings.SALE_STOCK_SOURCE == "rep" and not rep_deductions:
            # Old data check: if the invoice/return is clearly warehouse-sourced and a warehouse was supplied, keep warehouse path
            is_old_warehouse = False
            if payload.warehouse_id is not None:
                if ret.receiving_warehouse_id is not None:
                    is_old_warehouse = True
                elif invoice_ids:
                    invs = db.query(Invoice).filter(Invoice.id.in_(list(invoice_ids))).all()
                    if any(i.source_warehouse_id is not None or i.order_id is not None for i in invs):
                        is_old_warehouse = True

            if not is_old_warehouse:
                now_mr = datetime.now(timezone.utc)
                ret.inspection_status = "pending_inspection"
                mr_note = "Manual review required: original rep owner or deducted batch could not be determined; no stock balance created."
                ret.notes = f"{ret.notes}\n{mr_note}".strip() if ret.notes else mr_note
                ret.updated_at = now_mr
                log_action(
                    db=db,
                    action="RETURN_MANUAL_REVIEW",
                    actor_id=actor.id,
                    target_type="ReturnRequest",
                    target_id=str(ret.id),
                    new_value={"return_number": ret.return_number, "reason": mr_note},
                    ip_address=ip,
                )
                db.commit()
                db.refresh(ret)
                return ReturnService._enrich_return(ret)

        if settings.SALE_STOCK_SOURCE == "rep" and rep_deductions:
            owner_rep_id = rep_deductions[0].rep_id
            now = datetime.now(timezone.utc)
            rcpt = ReturnReceipt(
                id=uuid.uuid4(),
                receipt_number=_next_receipt_number(db),
                return_request_id=ret.id,
                warehouse_id=None,
                rep_id=owner_rep_id,
                received_date=payload.received_date or now.date(),
                received_by_id=actor.id,
                notes=payload.notes.strip() if payload.notes else None,
                idempotency_key=payload.idempotency_key,
                created_at=now,
            )
            db.add(rcpt)
            db.flush()

            # Track already received per (invoice_id, product_id, batch_id) across prior receipts
            prior_received_by_batch: dict[tuple[uuid.UUID, uuid.UUID, uuid.UUID], Decimal] = {}
            for existing_rcpt in ret.receipts or []:
                for existing_rl in existing_rcpt.lines or []:
                    if existing_rl.batch_id is None:
                        continue
                    req_l = next((x for x in (ret.lines or []) if x.id == existing_rl.return_request_line_id), None)
                    inv_id = req_l.invoice_line.invoice_id if (req_l and req_l.invoice_line) else ret.invoice_id
                    if inv_id:
                        k = (inv_id, existing_rl.product_id, existing_rl.batch_id)
                        prior_received_by_batch[k] = prior_received_by_batch.get(k, Decimal("0")) + Decimal(str(existing_rl.received_quantity))

            for line_in in payload.lines:
                req_line = (
                    db.query(ReturnRequestLine)
                    .filter(
                        ReturnRequestLine.id == line_in.return_request_line_id,
                        ReturnRequestLine.return_request_id == ret.id,
                    )
                    .with_for_update()
                    .first()
                )
                if not req_line:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Return line {line_in.return_request_line_id} not found on this return request.",
                    )

                factor = (
                    req_line.requested_quantity / req_line.requested_package_quantity
                    if req_line.requested_package_quantity > 0
                    else Decimal("1")
                )
                recv_base_qty = (line_in.received_package_quantity * factor).quantize(Decimal("0.0001"))
                remaining_to_receive = req_line.requested_quantity - req_line.received_quantity
                if recv_base_qty > remaining_to_receive + Decimal("0.0001"):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Received quantity ({recv_base_qty}) exceeds remaining unreceived quantity ({remaining_to_receive}).",
                    )

                line_inv_id = req_line.invoice_line.invoice_id if req_line.invoice_line else ret.invoice_id
                matching_deds = [
                    d for d in rep_deductions
                    if d.product_id == req_line.product_id and (line_inv_id is None or d.invoice_id == line_inv_id)
                ]
                if not matching_deds:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Cannot receive rep return: no deducted batches found on the original invoice for this product.",
                    )

                requested_batch_id: Optional[uuid.UUID] = line_in.batch_id or req_line.batch_id
                if not requested_batch_id and line_in.batch_number and line_in.batch_number.strip():
                    b_match = (
                        db.query(Batch)
                        .filter(
                            Batch.product_id == req_line.product_id,
                            func.lower(Batch.batch_number) == line_in.batch_number.strip().lower(),
                        )
                        .first()
                    )
                    if not b_match:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Batch '{line_in.batch_number}' not found for this product.",
                        )
                    requested_batch_id = b_match.id

                resolved_batch_id: Optional[uuid.UUID] = None
                if requested_batch_id is not None:
                    ded_for_batch = [d for d in matching_deds if d.batch_id == requested_batch_id]
                    if not ded_for_batch:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Selected batch was not deducted on the original rep sale invoice.",
                        )
                    sold_batch_qty = sum(Decimal(str(d.quantity)) for d in ded_for_batch)
                    already_batch_qty = prior_received_by_batch.get((line_inv_id, req_line.product_id, requested_batch_id), Decimal("0"))
                    if recv_base_qty > (sold_batch_qty - already_batch_qty) + Decimal("0.0001"):
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Received quantity ({recv_base_qty}) exceeds quantity sold from this batch on the original invoice.",
                        )
                    resolved_batch_id = requested_batch_id
                else:
                    for d in matching_deds:
                        b_sold = sum(Decimal(str(x.quantity)) for x in matching_deds if x.batch_id == d.batch_id)
                        b_used = prior_received_by_batch.get((line_inv_id, req_line.product_id, d.batch_id), Decimal("0"))
                        if (b_sold - b_used) + Decimal("0.0001") >= recv_base_qty:
                            resolved_batch_id = d.batch_id
                            break
                    if resolved_batch_id is None:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Received quantity spans multiple deducted batches; specify batch_id per line.",
                        )

                prior_received_by_batch[(line_inv_id, req_line.product_id, resolved_batch_id)] = (
                    prior_received_by_batch.get((line_inv_id, req_line.product_id, resolved_batch_id), Decimal("0")) + recv_base_qty
                )

                rep_bal = RepAllocationService.lock_and_get_rep_balance(
                    db=db,
                    rep_id=owner_rep_id,
                    product_id=req_line.product_id,
                    batch_id=resolved_batch_id,
                    base_unit=req_line.base_unit,
                    create_if_missing=True,
                )
                rep_bal.quarantine_quantity = Decimal(str(rep_bal.quarantine_quantity)) + recv_base_qty
                rep_bal.updated_at = now

                rcpt_line = ReturnReceiptLine(
                    id=uuid.uuid4(),
                    receipt_id=rcpt.id,
                    return_request_line_id=req_line.id,
                    product_id=req_line.product_id,
                    batch_id=resolved_batch_id,
                    received_package_quantity=line_in.received_package_quantity,
                    received_quantity=recv_base_qty,
                    base_unit=req_line.base_unit,
                    inspection_status="quarantine",
                    quarantine_quantity=recv_base_qty,
                    receipt_movement_id=None,
                    created_at=now,
                )
                db.add(rcpt_line)

                req_line.received_quantity += recv_base_qty
                req_line.quarantine_quantity += recv_base_qty

            all_received = all(l.received_quantity >= l.requested_quantity - Decimal("0.0001") for l in ret.lines)
            ret.receiving_status = "received" if all_received else "partially_received"
            if ret.inspection_status in ("not_started", "pending_inspection"):
                ret.inspection_status = "in_quarantine"
            if ret.status not in ("approved",):
                ret.status = "received" if all_received else "partially_received"
            ret.updated_at = now

            log_action(
                db=db,
                action="RETURN_GOODS_RECEIVED_REP_QUARANTINE",
                actor_id=actor.id,
                target_type="ReturnRequest",
                target_id=str(ret.id),
                new_value={"receipt_number": rcpt.receipt_number, "rep_id": str(owner_rep_id)},
                ip_address=ip,
            )
            db.commit()
            db.refresh(ret)
            return ReturnService._enrich_return(ret)

        if payload.warehouse_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Warehouse (warehouse_id) is required to receive warehouse-sourced returned goods.",
            )

        wh = ReturnService._ensure_warehouse_receive_access(db, payload.warehouse_id, actor)
        now = datetime.now(timezone.utc)
        rcpt_id = uuid.uuid4()
        rcpt = ReturnReceipt(
            id=rcpt_id,
            receipt_number=_next_receipt_number(db),
            return_request_id=ret.id,
            warehouse_id=wh.id,
            received_date=payload.received_date or now.date(),
            received_by_id=actor.id,
            notes=payload.notes.strip() if payload.notes else None,
            idempotency_key=payload.idempotency_key,
            created_at=now,
        )
        db.add(rcpt)
        db.flush()

        for line_in in payload.lines:
            req_line = (
                db.query(ReturnRequestLine)
                .filter(
                    ReturnRequestLine.id == line_in.return_request_line_id,
                    ReturnRequestLine.return_request_id == ret.id,
                )
                .with_for_update()
                .first()
            )
            if not req_line:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Return line {line_in.return_request_line_id} not found on this return request.",
                )

            factor = (
                req_line.requested_quantity / req_line.requested_package_quantity
                if req_line.requested_package_quantity > 0
                else Decimal("1")
            )
            recv_base_qty = (line_in.received_package_quantity * factor).quantize(Decimal("0.0001"))
            remaining_to_receive = req_line.requested_quantity - req_line.received_quantity
            if recv_base_qty > remaining_to_receive + Decimal("0.0001"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Received quantity ({recv_base_qty}) exceeds remaining unreceived quantity ({remaining_to_receive}).",
                )

            # Resolve and validate batch strictly against product_id
            resolved_batch_id: Optional[uuid.UUID] = None
            if line_in.batch_id:
                batch = db.query(Batch).filter(Batch.id == line_in.batch_id).first()
                if not batch or batch.product_id != req_line.product_id:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Selected batch does not exist or does not belong to this product.",
                    )
                resolved_batch_id = batch.id
            elif line_in.batch_number and line_in.batch_number.strip():
                existing_batch = (
                    db.query(Batch)
                    .filter(
                        Batch.product_id == req_line.product_id,
                        func.lower(Batch.batch_number) == line_in.batch_number.strip().lower(),
                    )
                    .first()
                )
                if existing_batch:
                    resolved_batch_id = existing_batch.id
                else:
                    if not line_in.expiry_date:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Expiry date is required when creating a new batch during return receiving.",
                        )
                    new_batch = InventoryService.get_or_create_batch(
                        db=db,
                        product_id=req_line.product_id,
                        batch_number=line_in.batch_number.strip(),
                        expiry_date=line_in.expiry_date,
                        actor=actor,
                    )
                    resolved_batch_id = new_batch.id
            elif req_line.batch_id:
                resolved_batch_id = req_line.batch_id

            # Place received goods into QUARANTINE stock (never directly into saleable quantity)
            balance = InventoryService.lock_and_get_balance(
                db, wh.id, req_line.product_id, batch_id=resolved_batch_id, create_if_missing=True
            )
            balance.quarantine_quantity += recv_base_qty
            balance.base_unit = req_line.base_unit
            balance.updated_at = now

            if resolved_batch_id is not None:
                tot_balance = InventoryService.lock_and_get_balance(
                    db, wh.id, req_line.product_id, batch_id=None, create_if_missing=True
                )
                tot_balance.quarantine_quantity += recv_base_qty
                tot_balance.base_unit = req_line.base_unit
                tot_balance.updated_at = now

            movement = StockMovement(
                movement_type="return_quarantine_receipt",
                product_id=req_line.product_id,
                batch_id=resolved_batch_id,
                source_warehouse_id=None,
                destination_warehouse_id=wh.id,
                package_quantity=line_in.received_package_quantity,
                quantity=recv_base_qty,
                base_unit=req_line.base_unit,
                reference_number=rcpt.receipt_number,
                reason=f"Physical Return Receipt (Quarantine) for {ret.return_number}",
                notes=line_in.notes or payload.notes,
                actor_id=actor.id,
            )
            db.add(movement)
            db.flush()

            rcpt_line = ReturnReceiptLine(
                id=uuid.uuid4(),
                receipt_id=rcpt.id,
                return_request_line_id=req_line.id,
                product_id=req_line.product_id,
                batch_id=resolved_batch_id,
                received_package_quantity=line_in.received_package_quantity,
                received_quantity=recv_base_qty,
                base_unit=req_line.base_unit,
                inspection_status="quarantine",
                quarantine_quantity=recv_base_qty,
                receipt_movement_id=movement.id,
                created_at=now,
            )
            db.add(rcpt_line)

            req_line.received_quantity += recv_base_qty
            req_line.quarantine_quantity += recv_base_qty

        ret.receiving_warehouse_id = wh.id
        all_received = all(l.received_quantity >= l.requested_quantity - Decimal("0.0001") for l in ret.lines)
        ret.receiving_status = "received" if all_received else "partially_received"
        if ret.inspection_status == "not_started":
            ret.inspection_status = "pending_inspection"
        if ret.status not in ("approved",):
            ret.status = "received" if all_received else "partially_received"
        ret.updated_at = now

        log_action(
            db=db,
            action="RETURN_GOODS_RECEIVED",
            actor_id=actor.id,
            target_type="return_request",
            target_id=str(ret.id),
            new_value={
                "receipt_number": rcpt.receipt_number,
                "warehouse_id": str(wh.id),
                "status": ret.status,
            "request_status": ret.request_status,
            "receiving_status": ret.receiving_status,
            "inspection_status": ret.inspection_status,
            "financial_status": ret.financial_status,
            },
            ip_address=ip,
        )
        db.commit()
        db.refresh(ret)
        return ReturnService._enrich_return(ret)

    @staticmethod
    def inspect_receipt_lines(
        db: Session,
        return_id: uuid.UUID,
        payload: ReturnInspectRequest,
        actor: User,
        ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Inspects quarantined return receipt lines and classifies them into:
        - saleable (released to StockBalance.quantity)
        - quarantine (kept in StockBalance.quarantine_quantity)
        - damaged (moved to StockBalance.damaged_quantity)
        """
        if actor.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Administrators can inspect and classify returned goods.",
            )

        ret = db.query(ReturnRequest).filter(ReturnRequest.id == return_id).with_for_update().first()
        if not ret:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return request not found.")

        now = datetime.now(timezone.utc)

        for item in payload.lines:
            rcpt_line = (
                db.query(ReturnReceiptLine)
                .join(ReturnReceipt, ReturnReceiptLine.receipt_id == ReturnReceipt.id)
                .filter(
                    ReturnReceiptLine.id == item.receipt_line_id,
                    ReturnReceipt.return_request_id == ret.id,
                )
                .with_for_update()
                .first()
            )
            if not rcpt_line:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Receipt line {item.receipt_line_id} not found on this return request.",
                )

            if rcpt_line.receipt.rep_id is None:
                ReturnService._ensure_warehouse_receive_access(db, rcpt_line.receipt.warehouse_id, actor)

            total_split = item.saleable_quantity + item.quarantine_quantity + item.damaged_quantity
            if abs(total_split - rcpt_line.received_quantity) > Decimal("0.0001"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Disposition total ({total_split}) must equal received quantity "
                        f"({rcpt_line.received_quantity})."
                    ),
                )

            req_line = (
                db.query(ReturnRequestLine)
                .filter(ReturnRequestLine.id == rcpt_line.return_request_line_id)
                .with_for_update()
                .first()
            )

            # Compute deltas from previous disposition on this receipt line
            delta_saleable = item.saleable_quantity - rcpt_line.saleable_quantity
            delta_quarantine = item.quarantine_quantity - rcpt_line.quarantine_quantity
            delta_damaged = item.damaged_quantity - rcpt_line.damaged_quantity

            if rcpt_line.receipt.rep_id is not None:
                from app.services.inventory_service import RepAllocationService

                rep_bal = RepAllocationService.lock_and_get_rep_balance(
                    db=db,
                    rep_id=rcpt_line.receipt.rep_id,
                    product_id=rcpt_line.product_id,
                    batch_id=rcpt_line.batch_id,
                    base_unit=rcpt_line.base_unit,
                    create_if_missing=True,
                )
                rep_bal.quantity = Decimal(str(rep_bal.quantity)) + delta_saleable
                rep_bal.quarantine_quantity = Decimal(str(rep_bal.quarantine_quantity)) + delta_quarantine
                rep_bal.damaged_quantity = Decimal(str(rep_bal.damaged_quantity)) + delta_damaged
                rep_bal.updated_at = now
            else:
                wh_id = rcpt_line.receipt.warehouse_id
                balance = InventoryService.lock_and_get_balance(
                    db, wh_id, rcpt_line.product_id, batch_id=rcpt_line.batch_id, create_if_missing=True
                )
                balance.quantity += delta_saleable
                balance.quarantine_quantity += delta_quarantine
                balance.damaged_quantity += delta_damaged
                balance.updated_at = now

                if rcpt_line.batch_id is not None:
                    tot_balance = InventoryService.lock_and_get_balance(
                        db, wh_id, rcpt_line.product_id, batch_id=None, create_if_missing=True
                    )
                    tot_balance.quantity += delta_saleable
                    tot_balance.quarantine_quantity += delta_quarantine
                    tot_balance.damaged_quantity += delta_damaged
                    tot_balance.updated_at = now

                if delta_saleable != Decimal("0.0000"):
                    mv = StockMovement(
                        movement_type="return_release_saleable",
                        product_id=rcpt_line.product_id,
                        batch_id=rcpt_line.batch_id,
                        source_warehouse_id=wh_id if delta_saleable < 0 else None,
                        destination_warehouse_id=wh_id if delta_saleable > 0 else None,
                        package_quantity=delta_saleable,
                        quantity=delta_saleable,
                        base_unit=rcpt_line.base_unit,
                        reference_number=rcpt_line.receipt.receipt_number,
                        reason=(
                            f"Return Inspection Release ({ret.return_number}): "
                            f"saleable={item.saleable_quantity}, quarantine={item.quarantine_quantity}, damaged={item.damaged_quantity}"
                        ),
                        notes=item.inspection_notes,
                        actor_id=actor.id,
                    )
                    db.add(mv)
                    db.flush()
                    rcpt_line.disposition_movement_id = mv.id

                if delta_damaged != Decimal("0.0000"):
                    dmg_mv = StockMovement(
                        movement_type="return_damaged",
                        product_id=rcpt_line.product_id,
                        batch_id=rcpt_line.batch_id,
                        source_warehouse_id=None,
                        destination_warehouse_id=wh_id,
                        package_quantity=delta_damaged,
                        quantity=delta_damaged,
                        base_unit=rcpt_line.base_unit,
                        reference_number=rcpt_line.receipt.receipt_number,
                        reason=(
                            f"Return Inspection Damaged ({ret.return_number}): "
                            f"damaged={item.damaged_quantity}"
                        ),
                        notes=item.inspection_notes,
                        actor_id=actor.id,
                    )
                    db.add(dmg_mv)
                    db.flush()
                    if not rcpt_line.disposition_movement_id:
                        rcpt_line.disposition_movement_id = dmg_mv.id

            if req_line:
                req_line.saleable_quantity += delta_saleable
                req_line.quarantine_quantity += delta_quarantine
                req_line.damaged_quantity += delta_damaged

            rcpt_line.saleable_quantity = item.saleable_quantity
            rcpt_line.quarantine_quantity = item.quarantine_quantity
            rcpt_line.damaged_quantity = item.damaged_quantity
            rcpt_line.inspected_by_id = actor.id
            rcpt_line.inspected_at = now
            rcpt_line.inspection_notes = item.inspection_notes

            if abs(item.saleable_quantity - rcpt_line.received_quantity) <= Decimal("0.0001"):
                rcpt_line.inspection_status = "saleable"
            elif abs(item.damaged_quantity - rcpt_line.received_quantity) <= Decimal("0.0001"):
                rcpt_line.inspection_status = "damaged"
            elif abs(item.quarantine_quantity - rcpt_line.received_quantity) <= Decimal("0.0001"):
                rcpt_line.inspection_status = "quarantine"
            else:
                rcpt_line.inspection_status = "partial"

        any_quarantine = any(l.quarantine_quantity > Decimal("0.0001") for l in ret.lines)
        all_received_inspected = all(
            l.quarantine_quantity <= Decimal("0.0001") and l.received_quantity > Decimal("0.0000")
            for l in ret.lines
        )
        if all_received_inspected:
            ret.inspection_status = "completed"
        elif any_quarantine:
            ret.inspection_status = "in_quarantine"

        if ret.status not in ("approved", "rejected"):
            if all_received_inspected:
                ret.status = "inspected"
            elif ret.status == "inspected" and any_quarantine:
                ret.status = "received" if ret.receiving_status == "received" else "partially_received"
        ret.updated_at = now

        log_action(
            db=db,
            action="RETURN_INSPECTED",
            actor_id=actor.id,
            target_type="return_request",
            target_id=str(ret.id),
            new_value={"status": ret.status, "inspection_status": ret.inspection_status},
            ip_address=ip,
        )
        db.commit()
        db.refresh(ret)
        return ReturnService._enrich_return(ret)

    @staticmethod
    def approve_financial_credit(
        db: Session,
        return_id: uuid.UUID,
        payload: ReturnApproveCreditRequest,
        actor: User,
        ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Admin-only financial Credit Note approval linked to this ReturnRequest.
        Does NOT alter stock classification (saleable/quarantine/damaged).
        """
        if actor.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Administrators can approve financial credit notes for returns.",
            )

        ret = db.query(ReturnRequest).filter(ReturnRequest.id == return_id).with_for_update().first()
        if not ret:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return request not found.")
        if ret.credit_note_id is not None or ret.status == "approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Financial credit note has already been approved for this return request.",
            )
        if ret.status in ("rejected", "cancelled"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot approve a '{ret.status}' return request.",
            )

        override_map = {item.return_request_line_id: item for item in (payload.lines or [])}
        cn_lines_by_inv: Dict[uuid.UUID, List[CreditNoteLineCreate]] = {}
        for rl in ret.lines:
            if rl.received_quantity <= Decimal("0.0000"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="All return lines must have physically received quantities before financial credit approval.",
                )
            factor = (
                rl.requested_quantity / rl.requested_package_quantity
                if rl.requested_package_quantity > 0
                else Decimal("1")
            )
            max_recv_pkg = (rl.received_quantity / factor).quantize(Decimal("0.0001"))
            override = override_map.get(rl.id)
            pkg_qty = override.credited_package_quantity if override else max_recv_pkg
            if pkg_qty > max_recv_pkg + Decimal("0.0001"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Approved credit quantity ({pkg_qty}) cannot exceed physically received quantity ({max_recv_pkg}).",
                )
            base_credited = (pkg_qty * factor).quantize(Decimal("0.0001"))
            target_inv_id = rl.invoice_line.invoice_id if rl.invoice_line else ret.invoice_id
            cn_lines_by_inv.setdefault(target_inv_id, []).append(
                CreditNoteLineCreate(
                    invoice_line_id=rl.invoice_line_id,
                    credited_package_quantity=pkg_qty,
                    reason=(override.reason if override and override.reason else None) or rl.reason or ret.reason,
                )
            )
            rl.credited_quantity = base_credited

        try:
            created_cns: List[Dict[str, Any]] = []
            multi_inv = len(cn_lines_by_inv) > 1
            for inv_id, inv_cn_lines in cn_lines_by_inv.items():
                idem = (
                    f"{payload.idempotency_key}-{inv_id}" if (multi_inv and payload.idempotency_key)
                    else f"ret-cn-{ret.id}-{inv_id}" if multi_inv
                    else (payload.idempotency_key or f"ret-cn-{ret.id}")
                )
                cn_payload = CreditNoteCreate(
                    invoice_id=inv_id,
                    issue_date=payload.issue_date,
                    reason=ret.reason,
                    notes=payload.notes or ret.notes,
                    idempotency_key=idem,
                    lines=inv_cn_lines,
                )
                cn_dict = InvoiceService.create_credit_note(
                    db=db, payload=cn_payload, current_user=actor, commit=False
                )
                if cn_dict.get("status") == "pending":
                    cn_dict = InvoiceService.approve_credit_note(
                        db=db, credit_note_id=cn_dict["id"], current_user=actor, commit=False
                    )
                created_cns.append(cn_dict)

            primary_cn = created_cns[0]
            now = datetime.now(timezone.utc)
            ret.credit_note_id = primary_cn["id"]
            ret.status = "approved"
            ret.financial_status = "approved"
            ret.request_status = "closed"
            ret.approved_by_id = actor.id
            ret.approved_at = now
            ret.updated_at = now

            log_action(
                db=db,
                action="RETURN_CREDIT_APPROVED",
                actor_id=actor.id,
                target_type="return_request",
                target_id=str(ret.id),
                new_value={
                    "credit_note_id": str(primary_cn["id"]),
                    "credit_note_number": primary_cn["credit_note_number"],
                    "credit_note_ids": [str(c["id"]) for c in created_cns],
                },
                ip_address=ip,
            )
            from app.services.notification_service import NotificationService
            NotificationService.notify_users(
                db, [ret.requested_by_id], "returns",
                title=f"Physical Return Credited: {ret.return_number}",
                title_ar=f"تم اعتماد المرتجع المادي: {ret.return_number}",
                message=f"Return {ret.return_number} approved with credit note {primary_cn['credit_note_number']}.",
                message_ar=f"تم اعتماد المرتجع {ret.return_number} بإشعار خصم {primary_cn['credit_note_number']}.",
                entity_type="return_request", entity_id=str(ret.id), action_page="Returns",
                event_key=f"ret-approved-{ret.id}",
            )
            db.commit()
        except Exception:
            db.rollback()
            raise
        db.refresh(ret)
        return ReturnService._enrich_return(ret)

    @staticmethod
    def reject_return(
        db: Session,
        return_id: uuid.UUID,
        payload: ReturnRejectRequest,
        actor: User,
        ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        if actor.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Administrators can reject return requests.",
            )

        ret = db.query(ReturnRequest).filter(ReturnRequest.id == return_id).with_for_update().first()
        if not ret:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return request not found.")
        if ret.credit_note_id is not None or ret.status == "approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot reject a return request that already has an approved credit note.",
            )

        now = datetime.now(timezone.utc)
        ret.status = "rejected"
        ret.financial_status = "rejected"
        ret.request_status = "closed"
        ret.rejection_reason = payload.rejection_reason.strip()
        ret.approved_by_id = actor.id
        ret.approved_at = now
        ret.updated_at = now

        log_action(
            db=db,
            action="RETURN_REQUEST_REJECTED",
            actor_id=actor.id,
            target_type="return_request",
            target_id=str(ret.id),
            new_value={"rejection_reason": ret.rejection_reason},
            ip_address=ip,
        )
        db.commit()
        db.refresh(ret)
        return ReturnService._enrich_return(ret)

    @staticmethod
    def get_expired_returns_count(db: Session, current_user: User) -> Dict[str, int]:
        """
        Count distinct return requests in the user's scope that have at least one
        recorded receipt line whose batch expiry_date was on or before its recorded receipt date.
        """
        if current_user.role == "marketing_manager":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Marketing Managers cannot access customer return requests.",
            )
        q = (
            db.query(func.count(func.distinct(ReturnRequest.id)))
            .join(ReturnReceipt, ReturnReceipt.return_request_id == ReturnRequest.id)
            .join(ReturnReceiptLine, ReturnReceiptLine.receipt_id == ReturnReceipt.id)
            .join(Batch, ReturnReceiptLine.batch_id == Batch.id)
            .filter(
                ReturnReceiptLine.batch_id.isnot(None),
                Batch.expiry_date.isnot(None),
                Batch.expiry_date <= ReturnReceipt.received_date,
            )
        )
        scope_filter = ReturnService._scope_filter(db, current_user)
        if scope_filter is not None:
            q = q.filter(scope_filter)
        count = q.scalar() or 0
        return {"expired_returns_count": int(count)}

    @staticmethod
    def get_returns_summary(db: Session, current_user: User) -> Dict[str, int]:
        if current_user.role == "marketing_manager":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Marketing Managers cannot access customer return requests.",
            )
        q = db.query(ReturnRequest)
        scope_filter = ReturnService._scope_filter(db, current_user)
        if scope_filter is not None:
            q = q.filter(scope_filter)
        total_count = q.count()
        open_count = q.filter(
            ReturnRequest.status.in_(["pending", "partially_received", "received", "inspected"])
        ).count()
        expired_count = ReturnService.get_expired_returns_count(db, current_user)["expired_returns_count"]
        return {
            "total_count": int(total_count),
            "open_count": int(open_count),
            "expired_returns_count": int(expired_count),
        }
