import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, selectinload

from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.invoice import Invoice, InvoiceLine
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
        return {
            "id": ret.id,
            "return_number": ret.return_number,
            "invoice_id": ret.invoice_id,
            "invoice_number": ret.invoice.invoice_number if ret.invoice else None,
            "distributor_id": ret.distributor_id,
            "distributor_name": ret.distributor.name if ret.distributor else (ret.invoice.customer_name if ret.invoice else None),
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
    def list_returns(
        db: Session,
        current_user: User,
        status_filter: Optional[str] = None,
        invoice_id: Optional[uuid.UUID] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> Tuple[List[Dict[str, Any]], int]:
        query = db.query(ReturnRequest).options(
            selectinload(ReturnRequest.lines).selectinload(ReturnRequestLine.product),
            selectinload(ReturnRequest.receipts).selectinload(ReturnReceipt.lines),
            selectinload(ReturnRequest.invoice),
            selectinload(ReturnRequest.distributor),
            selectinload(ReturnRequest.receiving_warehouse),
            selectinload(ReturnRequest.credit_note),
            selectinload(ReturnRequest.requester),
            selectinload(ReturnRequest.approver),
        )

        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None:
            query = (
                query.outerjoin(Invoice, ReturnRequest.invoice_id == Invoice.id)
                .outerjoin(SellInOrder, Invoice.order_id == SellInOrder.id)
                .filter(
                    or_(
                        ReturnRequest.requested_by_id == current_user.id,
                        ReturnRequest.requested_by_id.in_(accessible_reps),
                        SellInOrder.rep_id.in_(accessible_reps),
                        Invoice.employee_id.in_(accessible_reps),
                        Invoice.created_by_id.in_(accessible_reps),
                    )
                )
            )

        if status_filter and status_filter != "all":
            query = query.filter(ReturnRequest.status == status_filter)
        if invoice_id:
            query = query.filter(ReturnRequest.invoice_id == invoice_id)
        if search and search.strip():
            s = f"%{search.strip().lower()}%"
            query = query.filter(
                or_(
                    func.lower(ReturnRequest.return_number).like(s),
                    func.lower(ReturnRequest.reason).like(s),
                    ReturnRequest.invoice.has(func.lower(Invoice.invoice_number).like(s)),
                    ReturnRequest.distributor.has(func.lower(Distributor.name).like(s)),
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
        ret = db.query(ReturnRequest).filter(ReturnRequest.id == return_id).first()
        if not ret:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Return request not found.")
        if ret.requested_by_id != current_user.id and ret.invoice is not None:
            ReturnService._check_invoice_scope(db, ret.invoice, current_user)
        return ReturnService._enrich_return(ret)

    @staticmethod
    def create_return_request(
        db: Session,
        payload: ReturnRequestCreate,
        current_user: User,
        ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        if payload.idempotency_key:
            dup = db.query(ReturnRequest).filter(ReturnRequest.idempotency_key == payload.idempotency_key).first()
            if dup:
                return ReturnService._enrich_return(dup)

        inv = db.query(Invoice).filter(Invoice.id == payload.invoice_id).with_for_update().first()
        if not inv:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target invoice not found.")

        ReturnService._check_invoice_scope(db, inv, current_user)

        if inv.status not in ("issued", "partially_credited", "partially_paid"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Returns can only be requested against issued invoices (current: '{inv.status}').",
            )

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

        for line_in in payload.lines:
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

            # Sum existing open/approved return requests for this invoice line
            already_requested = (
                db.query(func.coalesce(func.sum(ReturnRequestLine.requested_quantity), Decimal("0.0000")))
                .join(ReturnRequest, ReturnRequestLine.return_request_id == ReturnRequest.id)
                .filter(
                    ReturnRequestLine.invoice_line_id == inv_line.id,
                    ReturnRequest.status.notin_(["rejected", "cancelled"]),
                )
                .scalar()
            ) or Decimal("0.0000")

            remaining_returnable = inv_line.invoiced_quantity - inv_line.credited_quantity - Decimal(str(already_requested))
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
        if actor.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Administrators can receive returned goods into a warehouse.",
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

            if item.saleable_quantity == rcpt_line.received_quantity:
                rcpt_line.inspection_status = "saleable"
            elif item.damaged_quantity == rcpt_line.received_quantity:
                rcpt_line.inspection_status = "damaged"
            elif item.quarantine_quantity == rcpt_line.received_quantity:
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

        if ret.status not in ("approved", "rejected") and all_received_inspected:
            ret.status = "inspected"
        ret.updated_at = now

        log_action(
            db=db,
            action="RETURN_INSPECTED",
            actor_id=actor.id,
            target_type="return_request",
            target_id=str(ret.id),
            new_value={"status": ret.status},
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
        cn_lines: List[CreditNoteLineCreate] = []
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
            cn_lines.append(
                CreditNoteLineCreate(
                    invoice_line_id=rl.invoice_line_id,
                    credited_package_quantity=pkg_qty,
                    reason=(override.reason if override and override.reason else None) or rl.reason or ret.reason,
                )
            )
            rl.credited_quantity = base_credited

        cn_payload = CreditNoteCreate(
            invoice_id=ret.invoice_id,
            issue_date=payload.issue_date,
            reason=ret.reason,
            notes=payload.notes or ret.notes,
            idempotency_key=payload.idempotency_key or f"ret-cn-{ret.id}",
            lines=cn_lines,
        )
        try:
            cn_dict = InvoiceService.create_credit_note(
                db=db, payload=cn_payload, current_user=actor, commit=False
            )
            if cn_dict.get("status") == "pending":
                cn_dict = InvoiceService.approve_credit_note(
                    db=db, credit_note_id=cn_dict["id"], current_user=actor, commit=False
                )

            now = datetime.now(timezone.utc)
            ret.credit_note_id = cn_dict["id"]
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
                new_value={"credit_note_id": str(cn_dict["id"]), "credit_note_number": cn_dict["credit_note_number"]},
                ip_address=ip,
            )
            from app.services.notification_service import NotificationService
            NotificationService.notify_users(
                db, [ret.requested_by_id], "returns",
                title=f"Physical Return Credited: {ret.return_number}",
                title_ar=f"تم اعتماد المرتجع المادي: {ret.return_number}",
                message=f"Return {ret.return_number} approved with credit note {cn_dict['credit_note_number']}.",
                message_ar=f"تم اعتماد المرتجع {ret.return_number} بإشعار خصم {cn_dict['credit_note_number']}.",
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
