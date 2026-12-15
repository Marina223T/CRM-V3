import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.audit_log import AuditLog
from app.models.cash_in import CashReceipt, CashReceiptAllocation
from app.models.invoice import (
    CreditNote,
    CreditNoteLine,
    Invoice,
    InvoiceDeliveryAllocation,
    InvoiceLine,
)
from app.models.ocr_document import InvoiceDocument
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.sell_in import (
    SellInDispatch,
    SellInDispatchLine,
    SellInOrder,
    SellInOrderLine,
)
from app.models.sell_out import Distributor
from app.models.user import User
from app.schemas.invoice import (
    CreditNoteCreate,
    InvoiceDraftCreate,
    InvoiceDraftUpdate,
    InvoiceVoidRequest,
    UninvoicedDeliveryItem,
)
from app.services.audit_service import log_action
from app.services.financial_reconciliation_service import (
    FinancialIntegrityError,
    FinancialReconciliationService,
)
from app.services.inventory_service import InventoryService

logger = logging.getLogger("navigen.invoices")


# ─── Sequence Generators ──────────────────────────────────────────────────────

def _next_invoice_number(db: Session) -> str:
    total = db.query(func.count(Invoice.id)).scalar() or 0
    candidate = f"INV-{total + 1:04d}"
    idx = 1
    while db.query(Invoice.id).filter(Invoice.invoice_number == candidate).first():
        candidate = f"INV-{total + 1 + idx:04d}"
        idx += 1
    return candidate


def _next_credit_note_number(db: Session) -> str:
    total = db.query(func.count(CreditNote.id)).scalar() or 0
    candidate = f"CN-{total + 1:04d}"
    idx = 1
    while db.query(CreditNote.id).filter(CreditNote.credit_note_number == candidate).first():
        candidate = f"CN-{total + 1 + idx:04d}"
        idx += 1
    return candidate


# ─── Scoping & Authorization Helpers ──────────────────────────────────────────

def _accessible_rep_ids(db: Session, current_user: User) -> Optional[List[uuid.UUID]]:
    """
    Returns the list of Rep UUIDs whose orders/invoices the current user may see.
    Returns None for Admin (unrestricted global access).
    """
    if current_user.role == "admin":
        return None

    if current_user.role == "rep":
        return [current_user.id]

    from sqlalchemy import or_
    reps_q = db.query(User.id).filter(User.role == "rep", User.is_active.is_(True))
    if current_user.role == "business_unit_manager":
        if current_user.business_unit:
            reps_q = reps_q.filter(or_(User.business_unit == current_user.business_unit, User.manager_id == current_user.id))
        else:
            reps_q = reps_q.filter(User.manager_id == current_user.id)
    elif current_user.role == "first_line_manager":
        reps_q = reps_q.filter(User.manager_id == current_user.id)
    elif current_user.region:
        reps_q = reps_q.filter(User.region == current_user.region)

    rep_ids = [row[0] for row in reps_q.all()]
    if current_user.id not in rep_ids:
        rep_ids.append(current_user.id)
    return rep_ids


# ─── Invoice Service ──────────────────────────────────────────────────────────

class InvoiceService:

    @staticmethod
    def _enrich_invoice(inv: Invoice) -> Dict[str, Any]:
        lines_data = []
        for line in (inv.lines or []):
            rem_q = line.invoiced_quantity - line.credited_quantity
            if rem_q < Decimal("0.0000"):
                raise FinancialIntegrityError(f"Line {line.id} credited quantity exceeds invoiced quantity.")
            rem_a = line.line_total - line.credited_amount
            if rem_a < Decimal("0.00"):
                raise FinancialIntegrityError(f"Line {line.id} credited amount exceeds line total.")
            lines_data.append({
                "id": line.id,
                "order_line_id": line.order_line_id,
                "product_id": line.product_id,
                "product_name": line.product.name if line.product else line.product_name,
                "product_code": line.product.code if line.product else None,
                "packaging_id": line.packaging_id,
                "package_type": line.packaging.package_type if line.packaging else None,
                "invoiced_package_quantity": line.invoiced_package_quantity,
                "invoiced_quantity": line.invoiced_quantity,
                "base_unit": line.base_unit,
                "unit_price": line.unit_price,
                "line_subtotal": line.line_subtotal,
                "line_discount": line.line_discount,
                "discount_value": line.discount_value if line.discount_value is not None else line.line_discount,
                "discount_type": line.discount_type,
                "tax_amount": line.tax_amount,
                "line_total": line.line_total,
                "batch_number": line.batch_number,
                "expiry_date": line.expiry_date,
                "location": line.location,
                "credited_quantity": line.credited_quantity,
                "credited_amount": line.credited_amount,
                "remaining_creditable_quantity": rem_q,
                "remaining_creditable_amount": rem_a,
                "created_at": line.created_at,
            })

        return {
            "id": inv.id,
            "invoice_number": inv.invoice_number,
            "order_number": inv.order_number or inv.invoice_number,
            "supplier_id": inv.supplier_id or "NAVIGEN_PHARM",
            "supplier_name": inv.supplier_name or "Navigen Pharm",
            "supply_date": inv.supply_date or inv.issue_date,
            "employee_id": inv.employee_id,
            "employee_name": (
                inv.employee_name
                or (inv.employee.full_name if inv.employee else None)
                or (inv.order.rep.full_name if inv.order and inv.order.rep else None)
            ),
            "whatsapp": inv.whatsapp,
            "distributor_id": inv.distributor_id,
            "distributor_name": inv.distributor.name if inv.distributor else None,
            "distributor_name_ar": inv.distributor.name_ar if inv.distributor else None,
            "hco_id": inv.hco_id,
            "hco_name": inv.hco.name if inv.hco else None,
            "distributor_warehouse_id": inv.distributor_warehouse_id,
            "warehouse_name": inv.distributor_warehouse.name if inv.distributor_warehouse else None,
            "customer_name": inv.customer_name or (inv.distributor.name if inv.distributor else (inv.hco.name if inv.hco else None)),
            "previous_account_balance": inv.previous_account_balance,
            "current_account_balance": inv.current_account_balance,
            "source_ocr_document_id": inv.source_ocr_document_id,
            "order_id": inv.order_id,
            "order_code": inv.order.order_code if inv.order else None,
            "issue_date": inv.issue_date,
            "due_date": inv.due_date,
            "currency": inv.currency,
            "status": inv.status,
            "subtotal": inv.subtotal,
            "discount_amount": inv.discount_amount,
            "taxable_amount": inv.taxable_amount,
            "tax_amount": inv.tax_amount,
            "total_amount": inv.total_amount,
            "credited_amount": inv.credited_amount,
            "remaining_receivable": inv.remaining_receivable,
            "created_by_id": inv.created_by_id,
            "created_by_name": inv.creator.full_name if inv.creator else None,
            "issued_by_id": inv.issued_by_id,
            "issued_by_name": inv.issuer.full_name if inv.issuer else None,
            "issued_at": inv.issued_at,
            "voided_by_id": inv.voided_by_id,
            "voided_by_name": inv.voider.full_name if inv.voider else None,
            "voided_at": inv.voided_at,
            "void_reason": inv.void_reason,
            "notes": inv.notes,
            "idempotency_key": inv.idempotency_key,
            "created_at": inv.created_at,
            "updated_at": inv.updated_at,
            "lines": lines_data,
        }

    @staticmethod
    def _enrich_credit_note(cn: CreditNote) -> Dict[str, Any]:
        lines_data = []
        for line in (cn.lines or []):
            lines_data.append({
                "id": line.id,
                "invoice_line_id": line.invoice_line_id,
                "product_id": line.product_id,
                "product_name": line.product.name if line.product else None,
                "product_code": line.product.code if line.product else None,
                "credited_package_quantity": line.credited_package_quantity,
                "credited_quantity": line.credited_quantity,
                "base_unit": line.base_unit,
                "unit_price": line.unit_price,
                "line_subtotal": line.line_subtotal,
                "tax_amount": line.tax_amount,
                "line_total": line.line_total,
                "reason": line.reason,
                "created_at": line.created_at,
            })

        return {
            "id": cn.id,
            "credit_note_number": cn.credit_note_number,
            "invoice_id": cn.invoice_id,
            "invoice_number": cn.invoice.invoice_number if cn.invoice else None,
            "distributor_id": cn.distributor_id,
            "distributor_name": cn.distributor.name if cn.distributor else None,
            "issue_date": cn.issue_date,
            "currency": cn.currency,
            "status": cn.status,
            "subtotal": cn.subtotal,
            "tax_amount": cn.tax_amount,
            "total_amount": cn.total_amount,
            "reason": cn.reason,
            "notes": cn.notes,
            "created_by_id": cn.created_by_id,
            "created_by_name": cn.creator.full_name if cn.creator else None,
            "approved_by_id": cn.approved_by_id,
            "approved_by_name": cn.approver.full_name if cn.approver else None,
            "approved_at": cn.approved_at,
            "idempotency_key": cn.idempotency_key,
            "created_at": cn.created_at,
            "updated_at": cn.updated_at,
            "lines": lines_data,
        }

    # ── 1. List Uninvoiced Deliveries ─────────────────────────────────────────

    @staticmethod
    def list_uninvoiced_deliveries(
        db: Session,
        current_user: User,
        order_id: Optional[uuid.UUID] = None,
        distributor_id: Optional[uuid.UUID] = None,
    ) -> List[Dict[str, Any]]:
        """
        Returns confirmed delivered quantities that have not yet been invoiced.
        Delivered quantities are derived from confirmed SellInDispatchLine records.
        """
        # Exclude voided invoices when summing already invoiced quantities
        q = (
            db.query(
                SellInDispatchLine,
                SellInDispatch,
                SellInOrder,
                SellInOrderLine,
                Product,
            )
            .join(SellInDispatch, SellInDispatchLine.dispatch_id == SellInDispatch.id)
            .join(SellInOrder, SellInDispatch.order_id == SellInOrder.id)
            .join(SellInOrderLine, SellInDispatchLine.order_line_id == SellInOrderLine.id)
            .join(Product, SellInDispatchLine.product_id == Product.id)
            .filter(
                SellInDispatch.status.in_(("partially_delivered", "delivered")),
                SellInDispatchLine.delivered_quantity > Decimal("0.0000"),
            )
        )

        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None:
            q = q.filter(SellInOrder.rep_id.in_(accessible_reps))

        if order_id:
            q = q.filter(SellInOrder.id == order_id)
        if distributor_id:
            q = q.filter(SellInOrder.distributor_id == distributor_id)

        rows = q.order_by(SellInDispatch.dispatch_date.asc()).all()
        results = []

        for disp_line, disp, order, order_line, prod in rows:
            # Query sum of allocations to non-voided invoices
            allocated_qty = (
                db.query(func.coalesce(func.sum(InvoiceDeliveryAllocation.allocated_quantity), 0))
                .join(InvoiceLine, InvoiceDeliveryAllocation.invoice_line_id == InvoiceLine.id)
                .join(Invoice, InvoiceLine.invoice_id == Invoice.id)
                .filter(
                    InvoiceDeliveryAllocation.dispatch_line_id == disp_line.id,
                    Invoice.status != "voided",
                )
                .scalar()
            )
            allocated_qty = Decimal(str(allocated_qty))
            rem_invoicable = disp_line.delivered_quantity - allocated_qty

            if rem_invoicable > Decimal("0.0000"):
                results.append({
                    "dispatch_line_id": disp_line.id,
                    "dispatch_code": disp.dispatch_code,
                    "dispatch_date": disp.dispatch_date,
                    "order_id": order.id,
                    "order_code": order.order_code,
                    "order_line_id": order_line.id,
                    "distributor_id": order.distributor_id,
                    "distributor_name": order.distributor.name if order.distributor else "Distributor",
                    "product_id": prod.id,
                    "product_name": prod.name,
                    "product_code": prod.code,
                    "packaging_id": order_line.packaging_id,
                    "package_type": order_line.packaging.package_type if order_line.packaging else None,
                    "delivered_quantity": disp_line.delivered_quantity,
                    "already_invoiced_quantity": allocated_qty,
                    "remaining_invoicable_quantity": rem_invoicable,
                    "base_unit": disp_line.base_unit,
                    "agreed_unit_price": order_line.unit_price,
                })

        return results

    # ── 2. Create Draft Invoice ───────────────────────────────────────────────

    @staticmethod
    def create_draft(
        db: Session,
        payload: InvoiceDraftCreate,
        current_user: User,
    ) -> Dict[str, Any]:
        """
        Create a new draft commercial invoice:
        - Validates order exists and has confirmed delivered quantities.
        - Concurrency locks delivery allocations with SELECT ... FOR UPDATE.
        - Prevents invoicing quantities that have not been delivered.
        - Prevents invoicing the same delivered quantity twice.
        - Snapshots agreed selling prices from the original order line.
        - Performs exact decimal arithmetic for subtotal, discount, tax, and total.
        """
        if payload.idempotency_key:
            dup = db.query(Invoice).filter(Invoice.idempotency_key == payload.idempotency_key).first()
            if dup:
                return InvoiceService._enrich_invoice(dup)

        order = db.query(SellInOrder).filter(SellInOrder.id == payload.order_id).with_for_update().first()
        if not order:
            raise HTTPException(status_code=404, detail="Sell-in order not found.")

        # Check scoping
        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None and order.rep_id not in accessible_reps:
            raise HTTPException(status_code=403, detail="You do not have permission to invoice this order.")

        # Prepare invoice lines and delivery allocations
        lines_to_add = []
        tot_subtotal = Decimal("0.00")
        tot_discount = Decimal("0.00")
        tot_tax = Decimal("0.00")

        now = datetime.now(timezone.utc)
        issue_date = payload.issue_date or now.date()
        due_date = payload.due_date or (issue_date + timedelta(days=30))

        inv_num = _next_invoice_number(db)
        invoice = Invoice(
            invoice_number=inv_num,
            order_number=inv_num,
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            supply_date=issue_date,
            employee_id=order.rep_id,
            employee_name=order.rep.full_name if order.rep else None,
            customer_name=order.distributor.name if order.distributor else None,
            distributor_id=order.distributor_id,
            order_id=order.id,
            issue_date=issue_date,
            due_date=due_date,
            currency="EGP",
            status="draft",
            created_by_id=current_user.id,
            notes=payload.notes,
            idempotency_key=payload.idempotency_key,
            created_at=now,
            updated_at=now,
        )
        db.add(invoice)
        db.flush()

        for line_in in payload.lines:
            order_line = (
                db.query(SellInOrderLine)
                .filter(
                    SellInOrderLine.id == line_in.order_line_id,
                    SellInOrderLine.order_id == order.id,
                )
                .first()
            )
            if not order_line:
                raise HTTPException(
                    status_code=404,
                    detail=f"Order line {line_in.order_line_id} not found in order {order.order_code}.",
                )

            if line_in.invoiced_package_quantity <= 0:
                raise HTTPException(status_code=400, detail="Invoiced package quantity must be greater than zero.")

            # Convert requested package quantity to base units
            req_base_qty, base_unit = InventoryService.convert_to_base_units(
                db, order_line.product_id, order_line.packaging_id, line_in.invoiced_package_quantity
            )

            # Find and lock eligible delivered dispatch lines for this order line
            dispatch_lines = (
                db.query(SellInDispatchLine)
                .join(SellInDispatch, SellInDispatchLine.dispatch_id == SellInDispatch.id)
                .filter(
                    SellInDispatchLine.order_line_id == order_line.id,
                    SellInDispatch.status.in_(("partially_delivered", "delivered")),
                    SellInDispatchLine.delivered_quantity > Decimal("0.0000"),
                )
                .with_for_update()
                .all()
            )

            if not dispatch_lines:
                raise HTTPException(
                    status_code=400,
                    detail=f"No confirmed deliveries found for product '{order_line.product.name}' in order {order.order_code}.",
                )

            # Check total remaining invoicable delivered quantity across all dispatches
            tot_available_to_invoice = Decimal("0.0000")
            disp_avail_map = []
            for d_line in dispatch_lines:
                already_allocated = (
                    db.query(func.coalesce(func.sum(InvoiceDeliveryAllocation.allocated_quantity), 0))
                    .join(InvoiceLine, InvoiceDeliveryAllocation.invoice_line_id == InvoiceLine.id)
                    .join(Invoice, InvoiceLine.invoice_id == Invoice.id)
                    .filter(
                        InvoiceDeliveryAllocation.dispatch_line_id == d_line.id,
                        Invoice.status != "voided",
                    )
                    .scalar()
                )
                already_allocated = Decimal(str(already_allocated))
                rem = d_line.delivered_quantity - already_allocated
                if rem > Decimal("0.0000"):
                    tot_available_to_invoice += rem
                    disp_avail_map.append((d_line, rem))

            if req_base_qty > tot_available_to_invoice:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Cannot invoice {req_base_qty} {base_unit} of '{order_line.product.name}'. "
                        f"Only {tot_available_to_invoice} {base_unit} have been confirmed delivered and not yet invoiced."
                    ),
                )

            # Financial calculations
            unit_price = order_line.unit_price  # Snapshot of agreed selling price
            line_sub = Decimal(str(round(line_in.invoiced_package_quantity * unit_price, 2)))
            line_disc = line_in.line_discount or Decimal("0.00")
            if line_disc < 0:
                raise HTTPException(status_code=400, detail="Line discount cannot be negative.")
            if line_disc > line_sub:
                raise HTTPException(status_code=400, detail="Line discount cannot exceed line subtotal.")

            taxable = line_sub - line_disc
            tax_rate = line_in.tax_rate or Decimal("0.00")
            if tax_rate < 0 or tax_rate > 100:
                raise HTTPException(status_code=400, detail="Tax rate must be between 0% and 100%.")
            line_tax = Decimal(str(round(taxable * (tax_rate / Decimal("100")), 2)))
            line_tot = taxable + line_tax

            tot_subtotal += line_sub
            tot_discount += line_disc
            tot_tax += line_tax

            inv_line = InvoiceLine(
                invoice_id=invoice.id,
                order_line_id=order_line.id,
                product_id=order_line.product_id,
                product_name=order_line.product.name if order_line.product else None,
                packaging_id=order_line.packaging_id,
                invoiced_package_quantity=line_in.invoiced_package_quantity,
                invoiced_quantity=req_base_qty,
                base_unit=base_unit,
                unit_price=unit_price,
                line_subtotal=line_sub,
                line_discount=line_disc,
                discount_value=line_disc,
                discount_type="fixed" if line_disc > Decimal("0.00") else "none",
                tax_amount=line_tax,
                line_total=line_tot,
                credited_quantity=Decimal("0.0000"),
                credited_amount=Decimal("0.00"),
                created_at=now,
            )
            db.add(inv_line)
            db.flush()

            # Allocate across eligible dispatch delivery lines
            qty_needed = req_base_qty
            for d_line, avail in disp_avail_map:
                if qty_needed <= Decimal("0.0000"):
                    break
                alloc_amt = min(qty_needed, avail)
                alloc = InvoiceDeliveryAllocation(
                    invoice_line_id=inv_line.id,
                    dispatch_line_id=d_line.id,
                    allocated_quantity=alloc_amt,
                    created_at=now,
                )
                db.add(alloc)
                qty_needed -= alloc_amt

        tot_taxable = tot_subtotal - tot_discount
        tot_amount = tot_taxable + tot_tax

        invoice.subtotal = tot_subtotal
        invoice.discount_amount = tot_discount
        invoice.taxable_amount = tot_taxable
        invoice.tax_amount = tot_tax
        invoice.total_amount = tot_amount
        invoice.remaining_receivable = tot_amount
        invoice.credited_amount = Decimal("0.00")

        log_action(
            db=db,
            action="INVOICE_DRAFT_CREATED",
            actor_id=current_user.id,
            target_type="Invoice",
            target_id=str(invoice.id),
            new_value={
                "invoice_number": invoice.invoice_number,
                "order_code": order.order_code,
                "distributor_id": str(order.distributor_id),
                "total_amount": str(tot_amount),
            },
        )
        db.commit()
        db.refresh(invoice)
        return InvoiceService._enrich_invoice(invoice)

    @staticmethod
    def update_draft(
        db: Session,
        invoice_id: uuid.UUID,
        payload: InvoiceDraftUpdate,
        current_user: User,
    ) -> Dict[str, Any]:
        """Updates mutable canonical metadata on a draft invoice prior to issuing."""
        if current_user.role == "rep":
            raise HTTPException(status_code=403, detail="Medical Representatives cannot edit commercial invoices.")

        inv = db.query(Invoice).filter(Invoice.id == invoice_id).with_for_update().first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invoice not found.")
        if inv.status != "draft":
            raise HTTPException(
                status_code=400,
                detail=f"Only draft invoices can be edited (current status: '{inv.status}').",
            )

        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None:
            in_scope = (
                (inv.order is not None and inv.order.rep_id in accessible_reps)
                or (inv.employee_id is not None and inv.employee_id in accessible_reps)
                or (inv.created_by_id in accessible_reps)
                or (inv.created_by_id == current_user.id)
            )
            if not in_scope:
                raise HTTPException(status_code=403, detail="Access denied to edit this draft invoice.")

        # Enforce fixed supplier identity
        inv.supplier_id = "NAVIGEN_PHARM"
        inv.supplier_name = "Navigen Pharm"

        for field_name in (
            "issue_date",
            "supply_date",
            "order_number",
            "employee_id",
            "employee_name",
            "whatsapp",
            "customer_name",
            "previous_account_balance",
            "current_account_balance",
            "due_date",
            "notes",
        ):
            val = getattr(payload, field_name, None)
            if val is not None:
                setattr(inv, field_name, val)

        if payload.supply_date is not None and payload.issue_date is None:
            inv.issue_date = payload.supply_date

        inv.updated_at = datetime.now(timezone.utc)
        log_action(
            db=db,
            action="INVOICE_DRAFT_UPDATED",
            actor_id=current_user.id,
            target_type="Invoice",
            target_id=str(inv.id),
            new_value={"order_number": inv.order_number, "supply_date": str(inv.supply_date)},
        )
        if commit:
            db.commit()
            db.refresh(inv)
        else:
            db.flush()
        return InvoiceService._enrich_invoice(inv)

    # ── 3. Issue Invoice ──────────────────────────────────────────────────────

    @staticmethod
    def issue_invoice(
        db: Session,
        invoice_id: uuid.UUID,
        current_user: User,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """
        Transition invoice from 'draft' to 'issued'.
        Becomes legally immutable and establishes accounts receivable.
        Reps cannot issue invoices.
        """
        if current_user.role == "rep":
            raise HTTPException(status_code=403, detail="Medical Representatives cannot issue commercial invoices.")

        inv = db.query(Invoice).filter(Invoice.id == invoice_id).with_for_update().first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invoice not found.")

        if inv.status != "draft":
            raise HTTPException(
                status_code=400,
                detail=f"Only draft invoices can be issued (current status: '{inv.status}').",
            )

        now = datetime.now(timezone.utc)
        inv.status = "issued"
        inv.issued_by_id = current_user.id
        inv.issued_at = now
        inv.updated_at = now

        log_action(
            db=db,
            action="INVOICE_ISSUED",
            actor_id=current_user.id,
            target_type="Invoice",
            target_id=str(inv.id),
            new_value={"invoice_number": inv.invoice_number, "total_amount": str(inv.total_amount)},
        )
        if commit:
            db.commit()
            db.refresh(inv)
        else:
            db.flush()
        return InvoiceService._enrich_invoice(inv)

    # ── 4B. Safe Draft Invoice Deletion ───────────────────────────────────────

    @staticmethod
    def delete_invoice(
        db: Session,
        invoice_id: uuid.UUID,
        current_user: User,
        reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Safely deletes an eligible draft commercial invoice that has no financial dependencies.
        Rejects issued, credited, paid, voided, or financially referenced invoices.
        Preserves immutable AuditLog history.
        """
        if current_user.role not in ("admin", "business_unit_manager", "first_line_manager"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to delete commercial invoices.",
            )

        inv = db.query(Invoice).filter(Invoice.id == invoice_id).with_for_update().first()
        if not inv:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found.")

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
                    detail="Access denied: You do not have permission to delete this organization's invoice.",
                )
        if (
            current_user.role != "admin"
            and current_user.business_unit
            and inv.creator
            and inv.creator.business_unit
            and inv.creator.business_unit != current_user.business_unit
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Invoice belongs to a different business unit.",
            )

        if inv.status != "draft":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot delete invoice in '{inv.status}' status. Only unissued draft invoices without financial dependencies may be deleted.",
            )

        # Protect financially referenced invoices
        if db.query(CashReceiptAllocation).filter(CashReceiptAllocation.invoice_id == inv.id).first():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot delete invoice referenced by cash receipt allocations.",
            )
        if db.query(CreditNote).filter(CreditNote.invoice_id == inv.id).first():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot delete invoice referenced by credit notes.",
            )

        inv_number = inv.invoice_number
        inv_id_str = str(inv.id)

        # Detach any linked OCR source document without deleting the OCR document
        linked_docs = db.query(InvoiceDocument).filter(InvoiceDocument.created_draft_invoice_id == inv.id).all()
        for doc in linked_docs:
            doc.created_draft_invoice_id = None

        log_action(
            db=db,
            action="INVOICE_DELETED",
            actor_id=current_user.id,
            target_type="Invoice",
            target_id=inv_id_str,
            old_value={
                "invoice_number": inv_number,
                "status": inv.status,
                "distributor_id": str(inv.distributor_id) if inv.distributor_id else None,
                "hco_id": str(inv.hco_id) if inv.hco_id else None,
                "total_amount": str(inv.total_amount),
            },
            new_value={"reason": (reason or "").strip() or "Deleted by authorized user"},
        )

        db.delete(inv)
        db.commit()
        return {
            "status": "deleted",
            "id": inv_id_str,
            "invoice_number": inv_number,
            "message": f"Draft invoice '{inv_number}' deleted.",
        }

    # ── 4. Void Invoice ───────────────────────────────────────────────────────

    @staticmethod
    def void_invoice(
        db: Session,
        invoice_id: uuid.UUID,
        payload: InvoiceVoidRequest,
        current_user: User,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """
        Void an invoice under strict authorization (Admin or authorized manager).
        Releases delivery allocations so goods can be re-invoiced if legitimate.
        Preserves complete historical audit trail.
        """
        if current_user.role == "rep":
            raise HTTPException(status_code=403, detail="Medical Representatives cannot void invoices.")

        inv = db.query(Invoice).filter(Invoice.id == invoice_id).with_for_update().first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invoice not found.")

        if inv.status in ("voided", "fully_credited"):
            raise HTTPException(
                status_code=400,
                detail=f"Invoice cannot be voided in status '{inv.status}'.",
            )

        # Check if any credit notes exist against this invoice
        existing_cn = (
            db.query(CreditNote)
            .filter(CreditNote.invoice_id == inv.id, CreditNote.status == "approved")
            .first()
        )
        if existing_cn:
            raise HTTPException(
                status_code=400,
                detail="Cannot void an invoice that already has active credit notes. Use credit notes instead.",
            )

        # Check if any confirmed payment allocations exist against this invoice
        existing_payment = (
            db.query(CashReceiptAllocation)
            .join(CashReceipt, CashReceiptAllocation.receipt_id == CashReceipt.id)
            .filter(
                CashReceiptAllocation.invoice_id == inv.id,
                CashReceipt.status == "confirmed",
            )
            .first()
        )
        if existing_payment:
            raise HTTPException(
                status_code=400,
                detail="Cannot void an invoice with confirmed payment allocations. Void the cash receipt first.",
            )

        now = datetime.now(timezone.utc)
        inv.status = "voided"
        inv.voided_by_id = current_user.id
        inv.voided_at = now
        inv.void_reason = payload.reason
        inv.remaining_receivable = Decimal("0.00")
        inv.updated_at = now

        log_action(
            db=db,
            action="INVOICE_VOIDED",
            actor_id=current_user.id,
            target_type="Invoice",
            target_id=str(inv.id),
            new_value={"invoice_number": inv.invoice_number, "reason": payload.reason},
        )
        if commit:
            db.commit()
            db.refresh(inv)
        else:
            db.flush()
        return InvoiceService._enrich_invoice(inv)

    # ── 5. Create Credit Note ─────────────────────────────────────────────────

    @staticmethod
    def create_credit_note(
        db: Session,
        payload: CreditNoteCreate,
        current_user: User,
    ) -> Dict[str, Any]:
        """
        Issue a commercial credit note against an issued invoice:
        - Locks invoice and invoice lines FOR UPDATE.
        - Validates credited quantity does not exceed remaining creditable quantity.
        - Validates credited amount does not exceed remaining creditable amount.
        - Reduces invoice remaining_receivable.
        - Updates invoice status to partially_credited or fully_credited.
        - DOES NOT alter company warehouse inventory.
        """
        if current_user.role == "rep":
            raise HTTPException(status_code=403, detail="Medical Representatives cannot issue credit notes.")

        if payload.idempotency_key:
            dup = db.query(CreditNote).filter(CreditNote.idempotency_key == payload.idempotency_key).first()
            if dup:
                return InvoiceService._enrich_credit_note(dup)

        inv = db.query(Invoice).filter(Invoice.id == payload.invoice_id).with_for_update().first()
        if not inv:
            raise HTTPException(status_code=404, detail="Target invoice not found.")

        if inv.status not in ("issued", "partially_credited", "partially_paid"):
            raise HTTPException(
                status_code=400,
                detail=f"Credit notes can only be issued against 'issued', 'partially_credited', or 'partially_paid' invoices (current: '{inv.status}').",
            )

        now = datetime.now(timezone.utc)
        issue_date = payload.issue_date or now.date()
        cn_id = uuid.uuid4()

        cn_subtotal = Decimal("0.00")
        cn_tax = Decimal("0.00")
        cn_lines = []

        for line_in in payload.lines:
            inv_line = (
                db.query(InvoiceLine)
                .filter(
                    InvoiceLine.id == line_in.invoice_line_id,
                    InvoiceLine.invoice_id == inv.id,
                )
                .with_for_update()
                .first()
            )
            if not inv_line:
                raise HTTPException(
                    status_code=404,
                    detail=f"Invoice line {line_in.invoice_line_id} not found in invoice {inv.invoice_number}.",
                )

            if line_in.credited_package_quantity <= 0:
                raise HTTPException(status_code=400, detail="Credited package quantity must be greater than zero.")

            if not inv_line.product_id:
                raise HTTPException(
                    status_code=400,
                    detail=f"Cannot issue a product-level credit note on unmatched invoice line '{inv_line.product_name or inv_line.id}'.",
                )

            cred_base_qty, base_unit = InventoryService.convert_to_base_units(
                db, inv_line.product_id, inv_line.packaging_id, line_in.credited_package_quantity
            )

            line_label = inv_line.product.name if inv_line.product else (inv_line.product_name or "Item")
            rem_q = inv_line.invoiced_quantity - inv_line.credited_quantity
            if cred_base_qty > rem_q:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Credited quantity ({cred_base_qty} {base_unit}) exceeds remaining creditable quantity "
                        f"({rem_q} {base_unit}) for product '{line_label}'."
                    ),
                )

            # Calculate credited financial value based on original line unit price, discount, and tax snapshot
            ratio = line_in.credited_package_quantity / inv_line.invoiced_package_quantity
            line_sub = Decimal(str(round(line_in.credited_package_quantity * inv_line.unit_price, 2)))
            line_disc = Decimal(str(round(inv_line.line_discount * ratio, 2)))
            line_tax = Decimal(str(round(inv_line.tax_amount * ratio, 2)))
            line_tot = (line_sub - line_disc) + line_tax
            rem_a = inv_line.line_total - inv_line.credited_amount
            if line_tot > rem_a:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Credited amount ({line_tot} EGP) exceeds remaining creditable amount "
                        f"({rem_a} EGP) on invoice line for product '{line_label}'."
                    ),
                )

            inv_line.credited_quantity += cred_base_qty
            inv_line.credited_amount += line_tot

            cn_subtotal += (line_sub - line_disc)
            cn_tax += line_tax

            cn_line = CreditNoteLine(
                id=uuid.uuid4(),
                credit_note_id=cn_id,
                invoice_line_id=inv_line.id,
                product_id=inv_line.product_id,
                credited_package_quantity=line_in.credited_package_quantity,
                credited_quantity=cred_base_qty,
                base_unit=base_unit,
                unit_price=inv_line.unit_price,
                line_subtotal=line_sub,
                tax_amount=line_tax,
                line_total=line_tot,
                reason=line_in.reason or payload.reason,
                created_at=now,
            )
            cn_lines.append(cn_line)

        cn_total = cn_subtotal + cn_tax
        if cn_total <= Decimal("0.00"):
            raise HTTPException(status_code=400, detail="Credit note total must be greater than zero.")

        # Authoritatively validate creditable amount against remaining receivable
        FinancialReconciliationService.validate_creditable_amount(db, inv, cn_total)

        cn = CreditNote(
            id=cn_id,
            credit_note_number=_next_credit_note_number(db),
            invoice_id=inv.id,
            distributor_id=inv.distributor_id,
            issue_date=issue_date,
            currency="EGP",
            status="approved",
            subtotal=cn_subtotal,
            tax_amount=cn_tax,
            total_amount=cn_total,
            reason=payload.reason,
            notes=payload.notes,
            created_by_id=current_user.id,
            approved_by_id=current_user.id,
            approved_at=now,
            idempotency_key=payload.idempotency_key,
            created_at=now,
            updated_at=now,
        )
        db.add(cn)
        for cl in cn_lines:
            db.add(cl)

        # Flush to register the credit note before authoritative reconciliation
        db.flush()

        # Update parent invoice financial balance authoritatively
        FinancialReconciliationService.reconcile_invoice(db, inv.id, for_update=True)

        log_action(
            db=db,
            action="CREDIT_NOTE_CREATED",
            actor_id=current_user.id,
            target_type="CreditNote",
            target_id=str(cn.id),
            new_value={
                "credit_note_number": cn.credit_note_number,
                "invoice_number": inv.invoice_number,
                "credit_total": str(cn_total),
            },
        )
        db.commit()
        db.refresh(cn)
        return InvoiceService._enrich_credit_note(cn)

    # ── 6. List Invoices ──────────────────────────────────────────────────────

    @staticmethod
    def list_invoices(
        db: Session,
        current_user: User,
        distributor_id: Optional[uuid.UUID] = None,
        order_id: Optional[uuid.UUID] = None,
        status: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> Tuple[List[Dict[str, Any]], int]:
        query = db.query(Invoice).options(
            selectinload(Invoice.lines).selectinload(InvoiceLine.product),
            selectinload(Invoice.lines).selectinload(InvoiceLine.packaging),
            selectinload(Invoice.distributor),
            selectinload(Invoice.order),
            selectinload(Invoice.employee),
            selectinload(Invoice.hco),
            selectinload(Invoice.distributor_warehouse),
            selectinload(Invoice.creator),
            selectinload(Invoice.issuer),
            selectinload(Invoice.voider),
        )

        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None:
            query = query.outerjoin(SellInOrder, Invoice.order_id == SellInOrder.id).filter(
                or_(
                    SellInOrder.rep_id.in_(accessible_reps),
                    Invoice.employee_id.in_(accessible_reps),
                    Invoice.created_by_id.in_(accessible_reps),
                    Invoice.created_by_id == current_user.id,
                )
            )

        if distributor_id:
            query = query.filter(Invoice.distributor_id == distributor_id)
        if order_id:
            query = query.filter(Invoice.order_id == order_id)
        if status:
            query = query.filter(Invoice.status == status)
        if start_date:
            query = query.filter(Invoice.issue_date >= start_date)
        if end_date:
            query = query.filter(Invoice.issue_date <= end_date)

        if search and search.strip():
            s = f"%{search.strip().lower()}%"
            query = query.join(Invoice.distributor).filter(
                or_(
                    func.lower(Invoice.invoice_number).like(s),
                    func.lower(func.coalesce(Invoice.order_number, "")).like(s),
                    func.lower(func.coalesce(Invoice.customer_name, "")).like(s),
                    func.lower(Distributor.name).like(s),
                )
            )

        total = query.count()
        invoices = (
            query.order_by(Invoice.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return [InvoiceService._enrich_invoice(inv) for inv in invoices], total

    @staticmethod
    def get_invoice(db: Session, invoice_id: uuid.UUID, current_user: User) -> Dict[str, Any]:
        inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invoice not found.")

        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None:
            in_scope = (
                (inv.order is not None and inv.order.rep_id in accessible_reps)
                or (inv.employee_id is not None and inv.employee_id in accessible_reps)
                or (inv.created_by_id in accessible_reps)
                or (inv.created_by_id == current_user.id)
            )
            if not in_scope:
                raise HTTPException(status_code=403, detail="You do not have permission to view this invoice.")

        return InvoiceService._enrich_invoice(inv)

    # ── 7. Accounts Receivable & Aging Calculations ───────────────────────────

    @staticmethod
    def get_receivables_summary(
        db: Session,
        current_user: User,
    ) -> Dict[str, Any]:
        """
        Database-aggregated Accounts Receivable and aging analysis derived strictly
        from issued non-voided invoices and approved credit notes.
        Buckets:
        - Current: 0 to 30 days
        - 31-60 days
        - 61-90 days
        - Over 90 days
        """
        today = date.today()
        q = db.query(Invoice).filter(Invoice.status.in_(("issued", "partially_credited", "partially_paid")))

        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None:
            q = q.outerjoin(SellInOrder, Invoice.order_id == SellInOrder.id).filter(
                or_(
                    SellInOrder.rep_id.in_(accessible_reps),
                    Invoice.employee_id.in_(accessible_reps),
                    Invoice.created_by_id.in_(accessible_reps),
                    Invoice.created_by_id == current_user.id,
                )
            )

        invoices = q.all()

        tot_receivable = Decimal("0.00")
        tot_outstanding_count = 0
        tot_overdue_count = 0
        aging_current = Decimal("0.00")
        aging_31_60 = Decimal("0.00")
        aging_61_90 = Decimal("0.00")
        aging_over_90 = Decimal("0.00")

        # Group by distributor
        dist_map: Dict[uuid.UUID, Dict[str, Any]] = {}

        for inv in invoices:
            rem = inv.remaining_receivable
            if rem <= Decimal("0.00"):
                continue

            tot_receivable += rem
            tot_outstanding_count += 1

            # Check aging from due_date (fallback to issue_date if due_date is NULL)
            days_old = max(0, (today - inv.due_date).days) if inv.due_date else max(0, (today - inv.issue_date).days)
            is_overdue = inv.due_date and inv.due_date < today
            if is_overdue:
                tot_overdue_count += 1

            # Aging buckets
            if days_old <= 30:
                aging_current += rem
            elif days_old <= 60:
                aging_31_60 += rem
            elif days_old <= 90:
                aging_61_90 += rem
            else:
                aging_over_90 += rem

            d_id = inv.distributor_id
            if d_id is None:
                continue
            if d_id not in dist_map:
                dist_map[d_id] = {
                    "distributor_id": d_id,
                    "distributor_name": inv.distributor.name if inv.distributor else "Distributor",
                    "distributor_code": inv.distributor.code if inv.distributor else "",
                    "total_invoiced_egp": Decimal("0.00"),
                    "total_credited_egp": Decimal("0.00"),
                    "net_receivable_egp": Decimal("0.00"),
                    "total_invoices_count": 0,
                    "outstanding_invoices_count": 0,
                    "overdue_invoices_count": 0,
                    "current_bucket_egp": Decimal("0.00"),
                    "bucket_31_60_egp": Decimal("0.00"),
                    "bucket_61_90_egp": Decimal("0.00"),
                    "bucket_over_90_egp": Decimal("0.00"),
                }

            entry = dist_map[d_id]
            entry["total_invoiced_egp"] += inv.total_amount
            entry["total_credited_egp"] += inv.credited_amount
            entry["net_receivable_egp"] += rem
            entry["total_invoices_count"] += 1
            entry["outstanding_invoices_count"] += 1
            if is_overdue:
                entry["overdue_invoices_count"] += 1

            if days_old <= 30:
                entry["current_bucket_egp"] += rem
            elif days_old <= 60:
                entry["bucket_31_60_egp"] += rem
            elif days_old <= 90:
                entry["bucket_61_90_egp"] += rem
            else:
                entry["bucket_over_90_egp"] += rem

        return {
            "total_receivable_egp": tot_receivable,
            "total_outstanding_invoices": tot_outstanding_count,
            "total_overdue_invoices": tot_overdue_count,
            "aging_current_egp": aging_current,
            "aging_31_60_egp": aging_31_60,
            "aging_61_90_egp": aging_61_90,
            "aging_over_90_egp": aging_over_90,
            "distributors": list(dist_map.values()),
        }

    # ── 8. Summary KPIs ───────────────────────────────────────────────────────

    @staticmethod
    def get_summary_kpis(
        db: Session,
        current_user: User,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Database-aggregated KPIs for the Invoice Management workspace.
        """
        today = date.today()
        q = db.query(Invoice)

        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None:
            q = q.outerjoin(SellInOrder, Invoice.order_id == SellInOrder.id).filter(
                or_(
                    SellInOrder.rep_id.in_(accessible_reps),
                    Invoice.employee_id.in_(accessible_reps),
                    Invoice.created_by_id.in_(accessible_reps),
                    Invoice.created_by_id == current_user.id,
                )
            )

        if start_date:
            q = q.filter(Invoice.issue_date >= start_date)
        if end_date:
            q = q.filter(Invoice.issue_date <= end_date)

        all_invs = q.all()

        tot_count = len(all_invs)
        draft_count = sum(1 for i in all_invs if i.status == "draft")
        issued_count = sum(1 for i in all_invs if i.status == "issued")
        part_cred = sum(1 for i in all_invs if i.status == "partially_credited")
        full_cred = sum(1 for i in all_invs if i.status == "fully_credited")
        void_count = sum(1 for i in all_invs if i.status == "voided")

        # Exclude voided and draft invoices from issued accounts receivable value
        active_issued = [i for i in all_invs if i.status in ("issued", "partially_credited", "fully_credited", "partially_paid", "fully_paid")]
        tot_invoiced = sum((i.total_amount for i in active_issued), Decimal("0.00"))
        tot_credited = sum((i.credited_amount for i in active_issued), Decimal("0.00"))
        net_rec = sum((i.remaining_receivable for i in active_issued), Decimal("0.00"))

        overdue_rec = sum(
            (i.remaining_receivable for i in active_issued if i.due_date and i.due_date < today),
            Decimal("0.00"),
        )

        return {
            "total_invoices_count": tot_count,
            "draft_invoices_count": draft_count,
            "issued_invoices_count": issued_count,
            "partially_credited_count": part_cred,
            "fully_credited_count": full_cred,
            "voided_invoices_count": void_count,
            "total_invoiced_value_egp": tot_invoiced,
            "total_credited_value_egp": tot_credited,
            "net_receivable_egp": net_rec,
            "overdue_receivable_egp": overdue_rec,
        }
