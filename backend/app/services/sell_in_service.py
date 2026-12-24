import logging
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.audit_log import AuditLog
from app.models.cash_in import CashReceipt, CashReceiptAllocation
from app.models.hco import HCO
from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.invoice import Invoice
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.product_price import ProductPrice
from app.models.sell_in import (
    SellInDispatch,
    SellInDispatchLine,
    SellInOrder,
    SellInOrderLine,
)
from app.models.sell_out import Distributor, DistributorWarehouse
from app.models.territory import Territory, UserTerritoryAssignment
from app.models.user import User
from app.models.warehouse import Warehouse, WarehouseUserAssignment
from app.schemas.sell_in import (
    SellInDeliveryConfirmRequest,
    SellInDispatchCreate,
    SellInOrderApproveRequest,
    SellInOrderCancelRequest,
    SellInOrderCreate,
    SellInOrderRejectRequest,
)
from app.services.audit_service import log_action
from app.services.inventory_service import InventoryService, WarehouseService

logger = logging.getLogger("navigen.sell_in")


# ─── Sequence Generators ──────────────────────────────────────────────────────

def _next_order_code(db: Session) -> str:
    total = db.query(func.count(SellInOrder.id)).scalar() or 0
    candidate = f"SO-{total + 1:04d}"
    if db.query(SellInOrder.id).filter(SellInOrder.order_code == candidate).first():
        return f"SO-{total + 1:04d}-{uuid.uuid4().hex[:6].upper()}"
    return candidate


def _next_dispatch_code(db: Session) -> str:
    total = db.query(func.count(SellInDispatch.id)).scalar() or 0
    candidate = f"DSP-{total + 1:04d}"
    if db.query(SellInDispatch.id).filter(SellInDispatch.dispatch_code == candidate).first():
        return f"DSP-{total + 1:04d}-{uuid.uuid4().hex[:6].upper()}"
    return candidate


# ─── Scoping & Authorization Helpers ──────────────────────────────────────────

def _accessible_rep_ids(db: Session, current_user: User) -> Optional[List[uuid.UUID]]:
    """
    Returns the list of Rep UUIDs the current user is authorized to view/submit for.
    Returns None for Admin (unrestricted global access).
    """
    if current_user.role == "admin":
        return None

    if current_user.role == "rep":
        return [current_user.id]

    reps_q = db.query(User.id).filter(User.role == "rep", User.is_active.is_(True))
    if current_user.region:
        reps_q = reps_q.filter(User.region == current_user.region)

    rep_ids = [row[0] for row in reps_q.all()]
    if current_user.id not in rep_ids:
        rep_ids.append(current_user.id)
    return rep_ids


# ─── Sell-In Service ──────────────────────────────────────────────────────────

class SellInService:

    @staticmethod
    def _enrich_order(order: SellInOrder) -> Dict[str, Any]:
        lines_data = []
        for line in (order.lines or []):
            rem_disp = max(Decimal("0.0000"), line.ordered_quantity - line.dispatched_quantity)
            lines_data.append({
                "id": line.id,
                "product_id": line.product_id,
                "product_name": line.product.name if line.product else None,
                "product_code": line.product.code if line.product else None,
                "packaging_id": line.packaging_id,
                "package_type": line.packaging.package_type if line.packaging else None,
                "ordered_package_quantity": line.ordered_package_quantity,
                "ordered_quantity": line.ordered_quantity,
                "base_unit": line.base_unit,
                "unit_price": line.unit_price,
                "line_total": line.line_total,
                "dispatched_quantity": line.dispatched_quantity,
                "delivered_quantity": line.delivered_quantity,
                "cancelled_quantity": line.cancelled_quantity,
                "remaining_dispatch_quantity": rem_disp,
                "created_at": line.created_at,
            })

        cust_name = (
            (order.distributor.name if order.distributor else None)
            or (order.hco.name if order.hco else None)
        )
        return {
            "id": order.id,
            "order_code": order.order_code,
            "distributor_id": order.distributor_id,
            "distributor_name": order.distributor.name if order.distributor else None,
            "distributor_name_ar": order.distributor.name_ar if order.distributor else None,
            "distributor_warehouse_id": order.distributor_warehouse_id,
            "distributor_warehouse_name": order.distributor_warehouse.name if order.distributor_warehouse else None,
            "hco_id": order.hco_id,
            "hco_name": order.hco.name if order.hco else None,
            "hco_name_ar": order.hco.name_ar if order.hco else None,
            "customer_name": cust_name,
            "source_warehouse_id": order.source_warehouse_id,
            "source_warehouse_name": order.source_warehouse.name if order.source_warehouse else None,
            "created_by_id": order.created_by_id,
            "created_by_name": order.creator.full_name if order.creator else None,
            "rep_id": order.rep_id,
            "rep_name": order.rep.full_name if order.rep else None,
            "territory_id": order.territory_id,
            "territory_name": order.territory.name if order.territory else None,
            "order_date": order.order_date,
            "requested_delivery_date": order.requested_delivery_date,
            "status": order.status,
            "currency": order.currency,
            "subtotal": order.subtotal,
            "discount_type": order.discount_type,
            "discount_value": order.discount_value,
            "discount_amount": order.discount_amount,
            "total_amount": order.total_amount,
            "notes": order.notes,
            "rejection_reason": order.rejection_reason,
            "cancellation_reason": order.cancellation_reason,
            "approved_by_id": order.approved_by_id,
            "approved_by_name": order.approver.full_name if order.approver else None,
            "approved_at": order.approved_at,
            "idempotency_key": order.idempotency_key,
            "created_at": order.created_at,
            "updated_at": order.updated_at,
            "lines": lines_data,
        }

    @staticmethod
    def _enrich_dispatch(disp: SellInDispatch) -> Dict[str, Any]:
        lines_data = []
        for line in (disp.lines or []):
            lines_data.append({
                "id": line.id,
                "order_line_id": line.order_line_id,
                "product_id": line.product_id,
                "product_name": line.product.name if line.product else None,
                "batch_id": line.batch_id,
                "batch_number": line.batch.batch_number if line.batch else None,
                "expiry_date": line.batch.expiry_date if line.batch else None,
                "packaging_id": line.packaging_id,
                "package_type": line.packaging.package_type if line.packaging else None,
                "package_quantity": line.package_quantity,
                "quantity": line.quantity,
                "base_unit": line.base_unit,
                "delivered_quantity": line.delivered_quantity,
                "shortage_quantity": line.shortage_quantity,
                "damaged_quantity": line.damaged_quantity,
                "stock_movement_id": line.stock_movement_id,
                "created_at": line.created_at,
            })

        return {
            "id": disp.id,
            "dispatch_code": disp.dispatch_code,
            "order_id": disp.order_id,
            "order_code": disp.order.order_code if disp.order else None,
            "source_warehouse_id": disp.source_warehouse_id,
            "source_warehouse_name": disp.source_warehouse.name if disp.source_warehouse else None,
            "destination_distributor_warehouse_id": disp.destination_distributor_warehouse_id,
            "destination_distributor_warehouse_name": (
                disp.destination_distributor_warehouse.name if disp.destination_distributor_warehouse else None
            ),
            "distributor_name": (
                disp.destination_distributor_warehouse.distributor.name
                if disp.destination_distributor_warehouse and disp.destination_distributor_warehouse.distributor
                else None
            ),
            "dispatched_by_id": disp.dispatched_by_id,
            "dispatched_by_name": disp.dispatcher.full_name if disp.dispatcher else None,
            "dispatch_date": disp.dispatch_date,
            "status": disp.status,
            "notes": disp.notes,
            "confirmed_by_id": disp.confirmed_by_id,
            "confirmed_by_name": disp.confirmer.full_name if disp.confirmer else None,
            "confirmed_at": disp.confirmed_at,
            "delivery_notes": disp.delivery_notes,
            "idempotency_key": disp.idempotency_key,
            "created_at": disp.created_at,
            "updated_at": disp.updated_at,
            "lines": lines_data,
        }

    # ── 1. Create Sales Order ─────────────────────────────────────────────────

    @staticmethod
    def create_order(
        db: Session,
        payload: SellInOrderCreate,
        current_user: User,
    ) -> Dict[str, Any]:
        """
        Create a primary sales order.
        DOES NOT deduct company inventory.
        Validates:
        - Distributor and external warehouse ownership & active status
        - Rep scoping (Reps can only create for themselves)
        - Product active status and packaging ownership
        - Backend calculation of line totals, discount, subtotal, total
        """
        if payload.idempotency_key:
            dup = db.query(SellInOrder).filter(SellInOrder.idempotency_key == payload.idempotency_key).first()
            if dup:
                return SellInService._enrich_order(dup)

        dist: Optional[Distributor] = None
        wh: Optional[DistributorWarehouse] = None
        hco: Optional[HCO] = None

        if payload.distributor_id:
            dist = db.query(Distributor).filter(Distributor.id == payload.distributor_id).first()
            if not dist:
                raise HTTPException(status_code=404, detail="Distributor not found.")
            if not dist.is_active:
                raise HTTPException(status_code=400, detail=f"Distributor '{dist.name}' is inactive.")
            if payload.distributor_warehouse_id:
                wh = db.query(DistributorWarehouse).filter(
                    DistributorWarehouse.id == payload.distributor_warehouse_id
                ).first()
                if not wh:
                    raise HTTPException(status_code=404, detail="Distributor warehouse not found.")
                if not wh.is_active:
                    raise HTTPException(status_code=400, detail=f"Distributor warehouse '{wh.name}' is inactive.")
                if wh.distributor_id != dist.id:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Warehouse '{wh.name}' belongs to another distributor, not '{dist.name}'.",
                    )
        elif payload.hco_id:
            hco = db.query(HCO).filter(HCO.id == payload.hco_id).first()
            if not hco:
                raise HTTPException(status_code=404, detail="Customer (HCO) not found.")
            if not hco.is_active:
                raise HTTPException(status_code=400, detail=f"Customer '{hco.name}' is inactive.")
        else:
            raise HTTPException(status_code=400, detail="Either distributor_id or hco_id is required.")

        source_wh: Optional[Warehouse] = None
        if payload.source_warehouse_id:
            source_wh = db.query(Warehouse).filter(Warehouse.id == payload.source_warehouse_id).first()
            if not source_wh:
                raise HTTPException(status_code=404, detail="Navigen source warehouse not found.")
            if not source_wh.is_active or source_wh.status != "active":
                raise HTTPException(status_code=400, detail=f"Source warehouse '{source_wh.name}' is inactive.")
            if source_wh.warehouse_type == "external_distributor_hub":
                raise HTTPException(
                    status_code=400,
                    detail="An external distributor hub cannot be used as Navigen's source inventory warehouse.",
                )
            accessible_wh_ids = WarehouseService.get_accessible_warehouse_ids(db, current_user)
            if accessible_wh_ids is not None and source_wh.id not in accessible_wh_ids:
                raise HTTPException(status_code=403, detail="You do not have permission to sell from this warehouse.")

        # Rep scoping
        assigned_rep_id = current_user.id
        if current_user.role == "admin" and payload.rep_id:
            target_rep = db.query(User).filter(User.id == payload.rep_id).first()
            if not target_rep:
                raise HTTPException(status_code=404, detail="Assigned representative not found.")
            assigned_rep_id = target_rep.id
        elif current_user.role == "rep":
            if payload.rep_id and payload.rep_id != current_user.id:
                raise HTTPException(status_code=403, detail="Representatives can only submit orders for themselves.")
            assigned_rep_id = current_user.id
        else:
            if payload.rep_id:
                accessible = _accessible_rep_ids(db, current_user)
                if accessible is not None and payload.rep_id not in accessible:
                    raise HTTPException(status_code=403, detail="Representative is outside your authorized scope.")
                assigned_rep_id = payload.rep_id

        territory_id = (
            payload.territory_id
            or (wh.territory_id if wh else None)
            or (dist.territory_id if dist else None)
            or (hco.territory_id if hco else None)
        )

        # Validate line items
        subtotal = Decimal("0.00")
        lines_to_create = []

        for line_in in payload.lines:
            product = db.query(Product).filter(Product.id == line_in.product_id).first()
            if not product:
                raise HTTPException(status_code=404, detail=f"Product {line_in.product_id} not found.")
            if not product.is_active:
                raise HTTPException(status_code=400, detail=f"Product '{product.name}' is inactive.")

            if line_in.ordered_package_quantity <= 0:
                raise HTTPException(status_code=400, detail="Ordered quantity must be greater than zero.")

            if line_in.packaging_id:
                pkg = db.query(ProductPackaging).filter(
                    ProductPackaging.id == line_in.packaging_id,
                    ProductPackaging.product_id == product.id,
                ).first()
                if not pkg:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Packaging is invalid for product '{product.name}'.",
                    )
            else:
                pkg = db.query(ProductPackaging).filter(
                    ProductPackaging.product_id == product.id,
                    ProductPackaging.is_default.is_(True),
                ).first()

            base_qty, base_unit = InventoryService.convert_to_base_units(
                db, product.id, line_in.packaging_id, line_in.ordered_package_quantity
            )

            if source_wh is not None:
                tot_avail = db.query(
                    func.coalesce(func.sum(StockBalance.quantity - StockBalance.reserved_quantity), 0)
                ).filter(
                    StockBalance.warehouse_id == source_wh.id,
                    StockBalance.product_id == product.id,
                    StockBalance.batch_id.isnot(None),
                ).scalar() or Decimal("0")
                if Decimal(str(tot_avail)) < base_qty:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Insufficient stock for '{product.name}' in source warehouse '{source_wh.name}' "
                            f"(available: {Decimal(str(tot_avail)):g} {base_unit}, requested: {base_qty:g} {base_unit})."
                        ),
                    )

            # Resolve unit price
            if line_in.unit_price is not None:
                if line_in.unit_price < 0:
                    raise HTTPException(status_code=400, detail="Selling price cannot be negative.")
                unit_price = line_in.unit_price
            else:
                # Derive from catalog price
                active_price = (
                    db.query(ProductPrice)
                    .filter(
                        ProductPrice.product_id == product.id,
                        ProductPrice.is_active.is_(True),
                    )
                    .order_by(ProductPrice.created_at.desc())
                    .first()
                )
                unit_price = Decimal(str(active_price.price)) if active_price else Decimal("0.00")

            line_tot = Decimal(str(round(line_in.ordered_package_quantity * unit_price, 2)))
            subtotal += line_tot

            lines_to_create.append({
                "product_id": product.id,
                "packaging_id": line_in.packaging_id,
                "ordered_package_quantity": line_in.ordered_package_quantity,
                "ordered_quantity": base_qty,
                "base_unit": base_unit,
                "unit_price": unit_price,
                "line_total": line_tot,
            })

        # Calculate discount
        discount_amount = Decimal("0.00")
        if payload.discount_type == "percentage":
            pct = payload.discount_value or Decimal("0.00")
            if pct < 0 or pct > 100:
                raise HTTPException(status_code=400, detail="Percentage discount must be between 0 and 100.")
            discount_amount = Decimal(str(round(subtotal * (pct / Decimal("100")), 2)))
        elif payload.discount_type == "fixed":
            f_amt = payload.discount_value or Decimal("0.00")
            if f_amt < 0:
                raise HTTPException(status_code=400, detail="Discount amount cannot be negative.")
            if f_amt > subtotal:
                raise HTTPException(status_code=400, detail="Discount cannot exceed order subtotal.")
            discount_amount = f_amt

        total_amount = max(Decimal("0.00"), subtotal - discount_amount)
        now = datetime.now(timezone.utc)
        order_date = payload.order_date or now.date()

        order = SellInOrder(
            order_code=_next_order_code(db),
            distributor_id=dist.id if dist else None,
            distributor_warehouse_id=wh.id if wh else None,
            hco_id=hco.id if hco else None,
            source_warehouse_id=source_wh.id if source_wh else None,
            created_by_id=current_user.id,
            rep_id=assigned_rep_id,
            territory_id=territory_id,
            order_date=order_date,
            requested_delivery_date=payload.requested_delivery_date,
            status="pending",
            currency="EGP",
            subtotal=subtotal,
            discount_type=payload.discount_type,
            discount_value=payload.discount_value,
            discount_amount=discount_amount,
            total_amount=total_amount,
            notes=payload.notes,
            idempotency_key=payload.idempotency_key,
            created_at=now,
            updated_at=now,
        )
        db.add(order)
        db.flush()

        for l_data in lines_to_create:
            line = SellInOrderLine(
                order_id=order.id,
                product_id=l_data["product_id"],
                packaging_id=l_data["packaging_id"],
                ordered_package_quantity=l_data["ordered_package_quantity"],
                ordered_quantity=l_data["ordered_quantity"],
                base_unit=l_data["base_unit"],
                unit_price=l_data["unit_price"],
                line_total=l_data["line_total"],
                dispatched_quantity=Decimal("0.0000"),
                delivered_quantity=Decimal("0.0000"),
                cancelled_quantity=Decimal("0.0000"),
                created_at=now,
            )
            db.add(line)

        log_action(
            db=db,
            action="SELL_IN_ORDER_CREATED",
            actor_id=current_user.id,
            target_type="SellInOrder",
            target_id=str(order.id),
            new_value={
                "order_code": order.order_code,
                "distributor_id": str(dist.id) if dist else None,
                "hco_id": str(hco.id) if hco else None,
                "source_warehouse_id": str(source_wh.id) if source_wh else None,
                "total_amount": str(total_amount),
            },
        )
        db.commit()
        db.refresh(order)
        return SellInService._enrich_order(order)

    # ── 2. List Orders ────────────────────────────────────────────────────────

    @staticmethod
    def list_orders(
        db: Session,
        current_user: User,
        distributor_id: Optional[uuid.UUID] = None,
        distributor_warehouse_id: Optional[uuid.UUID] = None,
        rep_id: Optional[uuid.UUID] = None,
        territory_id: Optional[uuid.UUID] = None,
        status: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> Tuple[List[Dict[str, Any]], int]:
        query = db.query(SellInOrder).options(
            selectinload(SellInOrder.lines).selectinload(SellInOrderLine.product),
            selectinload(SellInOrder.lines).selectinload(SellInOrderLine.packaging),
            selectinload(SellInOrder.distributor),
            selectinload(SellInOrder.distributor_warehouse),
            selectinload(SellInOrder.hco),
            selectinload(SellInOrder.source_warehouse),
            selectinload(SellInOrder.creator),
            selectinload(SellInOrder.rep),
            selectinload(SellInOrder.territory),
            selectinload(SellInOrder.approver),
        )

        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None:
            query = query.filter(SellInOrder.rep_id.in_(accessible_reps))

        if distributor_id:
            query = query.filter(SellInOrder.distributor_id == distributor_id)
        if distributor_warehouse_id:
            query = query.filter(SellInOrder.distributor_warehouse_id == distributor_warehouse_id)
        if rep_id:
            query = query.filter(SellInOrder.rep_id == rep_id)
        if territory_id:
            query = query.filter(SellInOrder.territory_id == territory_id)
        if status:
            query = query.filter(SellInOrder.status == status)
        if start_date:
            query = query.filter(SellInOrder.order_date >= start_date)
        if end_date:
            query = query.filter(SellInOrder.order_date <= end_date)

        if search and search.strip():
            s = f"%{search.strip().lower()}%"
            query = query.outerjoin(SellInOrder.distributor).outerjoin(SellInOrder.hco).filter(
                or_(
                    func.lower(SellInOrder.order_code).like(s),
                    func.lower(Distributor.name).like(s),
                    func.lower(HCO.name).like(s),
                )
            )

        total = query.count()
        orders = (
            query.order_by(SellInOrder.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return [SellInService._enrich_order(o) for o in orders], total

    @staticmethod
    def get_order(db: Session, order_id: uuid.UUID, current_user: User) -> Dict[str, Any]:
        order = db.query(SellInOrder).filter(SellInOrder.id == order_id).first()
        if not order:
            raise HTTPException(status_code=404, detail="Sales order not found.")

        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None and order.rep_id not in accessible_reps:
            raise HTTPException(status_code=403, detail="You do not have permission to view this order.")

        return SellInService._enrich_order(order)

    # ── 3. Approve Order ──────────────────────────────────────────────────────

    @staticmethod
    def approve_order(
        db: Session,
        order_id: uuid.UUID,
        payload: SellInOrderApproveRequest,
        current_user: User,
    ) -> Dict[str, Any]:
        """
        Approve a sales order.
        Reps cannot approve orders.
        Does NOT alter company inventory.
        """
        if current_user.role == "rep":
            raise HTTPException(status_code=403, detail="Representatives cannot approve sales orders.")

        order = db.query(SellInOrder).filter(SellInOrder.id == order_id).with_for_update().first()
        if not order:
            raise HTTPException(status_code=404, detail="Sales order not found.")

        if order.status != "pending":
            raise HTTPException(
                status_code=400,
                detail=f"Only pending orders can be approved (current status: {order.status}).",
            )

        now = datetime.now(timezone.utc)
        order.status = "approved"
        order.approved_by_id = current_user.id
        order.approved_at = now
        order.updated_at = now
        if payload.notes:
            order.notes = f"{order.notes}\n[Approval Note]: {payload.notes}" if order.notes else payload.notes

        log_action(
            db=db,
            action="SELL_IN_ORDER_APPROVED",
            actor_id=current_user.id,
            target_type="SellInOrder",
            target_id=str(order.id),
            new_value={"status": "approved", "order_code": order.order_code},
        )
        db.commit()
        db.refresh(order)
        return SellInService._enrich_order(order)

    # ── 4. Reject Order ───────────────────────────────────────────────────────

    @staticmethod
    def reject_order(
        db: Session,
        order_id: uuid.UUID,
        payload: SellInOrderRejectRequest,
        current_user: User,
    ) -> Dict[str, Any]:
        if current_user.role == "rep":
            raise HTTPException(status_code=403, detail="Representatives cannot reject sales orders.")

        order = db.query(SellInOrder).filter(SellInOrder.id == order_id).with_for_update().first()
        if not order:
            raise HTTPException(status_code=404, detail="Sales order not found.")

        if order.status != "pending":
            raise HTTPException(
                status_code=400,
                detail=f"Only pending orders can be rejected (current status: {order.status}).",
            )

        now = datetime.now(timezone.utc)
        order.status = "rejected"
        order.rejection_reason = payload.reason
        order.updated_at = now

        log_action(
            db=db,
            action="SELL_IN_ORDER_REJECTED",
            actor_id=current_user.id,
            target_type="SellInOrder",
            target_id=str(order.id),
            new_value={"status": "rejected", "order_code": order.order_code, "reason": payload.reason},
        )
        db.commit()
        db.refresh(order)
        return SellInService._enrich_order(order)

    # ── 5. Cancel Order ───────────────────────────────────────────────────────

    @staticmethod
    def cancel_order(
        db: Session,
        order_id: uuid.UUID,
        payload: SellInOrderCancelRequest,
        current_user: User,
    ) -> Dict[str, Any]:
        order = db.query(SellInOrder).filter(SellInOrder.id == order_id).with_for_update().first()
        if not order:
            raise HTTPException(status_code=404, detail="Sales order not found.")

        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None and order.rep_id not in accessible_reps:
            raise HTTPException(status_code=403, detail="You do not have permission to cancel this order.")

        if order.status in ("dispatched", "partially_delivered", "fulfilled"):
            raise HTTPException(
                status_code=400,
                detail="Dispatched or delivered orders cannot be cancelled directly without physical returns.",
            )
        if order.status == "cancelled":
            raise HTTPException(status_code=400, detail="Order is already cancelled.")

        now = datetime.now(timezone.utc)
        order.status = "cancelled"
        order.cancellation_reason = payload.reason
        order.updated_at = now

        log_action(
            db=db,
            action="SELL_IN_ORDER_CANCELLED",
            actor_id=current_user.id,
            target_type="SellInOrder",
            target_id=str(order.id),
            new_value={"status": "cancelled", "order_code": order.order_code, "reason": payload.reason},
        )
        db.commit()
        db.refresh(order)
        return SellInService._enrich_order(order)

    # ── 6. Dispatch Physical Stock ────────────────────────────────────────────

    @staticmethod
    def dispatch_stock(
        db: Session,
        order_id: uuid.UUID,
        payload: SellInDispatchCreate,
        current_user: User,
    ) -> Dict[str, Any]:
        """
        Physical Stock Dispatch from Navigen Company Warehouse.
        - Idempotency guard.
        - Validates order is approved and dispatchable.
        - Validates source warehouse is active and authorized.
        - Concurrency locks on order lines with SELECT ... FOR UPDATE.
        - Validates each batch: not expired, belongs to product.
        - Locks company stock balances FOR UPDATE via InventoryService.
        - Deducts company stock and creates immutable StockMovement records.
        - Updates order line dispatched_quantity.
        - Updates order status: partially_dispatched or dispatched.
        - Atomic: on any error, rolls back everything.
        """
        if payload.idempotency_key:
            dup = db.query(SellInDispatch).filter(SellInDispatch.idempotency_key == payload.idempotency_key).first()
            if dup:
                return SellInService._enrich_dispatch(dup)

        order = db.query(SellInOrder).filter(SellInOrder.id == order_id).with_for_update().first()
        if not order:
            raise HTTPException(status_code=404, detail="Sales order not found.")

        if order.status not in ("approved", "partially_dispatched"):
            raise HTTPException(
                status_code=400,
                detail=f"Order status '{order.status}' is not eligible for dispatch (must be approved or partially_dispatched).",
            )

        source_wh = db.query(Warehouse).filter(Warehouse.id == payload.source_warehouse_id).first()
        if not source_wh:
            raise HTTPException(status_code=404, detail="Source company warehouse not found.")
        if not source_wh.is_active or source_wh.status != "active":
            raise HTTPException(status_code=400, detail=f"Source warehouse '{source_wh.name}' is inactive.")

        # Permission check: Warehouse scoping
        accessible_wh_ids = WarehouseService.get_accessible_warehouse_ids(db, current_user)
        if accessible_wh_ids is not None and source_wh.id not in accessible_wh_ids:
            raise HTTPException(status_code=403, detail="You do not have permission to dispatch from this warehouse.")

        # Prepare dispatch lines
        now = datetime.now(timezone.utc)
        dispatch = SellInDispatch(
            dispatch_code=_next_dispatch_code(db),
            order_id=order.id,
            source_warehouse_id=source_wh.id,
            destination_distributor_warehouse_id=order.distributor_warehouse_id,
            dispatched_by_id=current_user.id,
            dispatch_date=now,
            status="dispatched",
            notes=payload.notes,
            idempotency_key=payload.idempotency_key,
            created_at=now,
            updated_at=now,
        )
        db.add(dispatch)
        db.flush()

        dispatch_lines_created = []

        for item in payload.lines:
            # Lock order line FOR UPDATE
            line = (
                db.query(SellInOrderLine)
                .filter(
                    SellInOrderLine.id == item.order_line_id,
                    SellInOrderLine.order_id == order.id,
                )
                .with_for_update()
                .first()
            )
            if not line:
                raise HTTPException(status_code=404, detail=f"Order line {item.order_line_id} not found in this order.")

            if item.package_quantity <= 0:
                raise HTTPException(status_code=400, detail="Dispatch quantity must be greater than zero.")

            # Convert requested package quantity to base units
            disp_base_qty, disp_base_unit = InventoryService.convert_to_base_units(
                db, line.product_id, line.packaging_id, item.package_quantity
            )

            # Check remaining order line quantity
            remaining_order_qty = line.ordered_quantity - line.dispatched_quantity
            if disp_base_qty > remaining_order_qty:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Dispatch quantity ({disp_base_qty} {disp_base_unit}) exceeds remaining ordered quantity "
                        f"({remaining_order_qty} {disp_base_unit}) for product {line.product.name}."
                    ),
                )

            # Validate batch
            batch = db.query(Batch).filter(
                Batch.id == item.batch_id,
                Batch.product_id == line.product_id,
            ).first()
            if not batch:
                raise HTTPException(status_code=400, detail="Selected batch is invalid for this product.")
            if batch.expiry_date <= date.today():
                raise HTTPException(
                    status_code=400,
                    detail=f"Cannot dispatch expired batch '{batch.batch_number}' (expired on {batch.expiry_date}).",
                )
            if hasattr(batch, "status") and batch.status and batch.status not in ("healthy", "active"):
                raise HTTPException(
                    status_code=400,
                    detail=f"Selected batch '{batch.batch_number}' is blocked or inactive ({batch.status}).",
                )

            # Lock stock balance FOR UPDATE in source company warehouse
            balance = InventoryService.lock_and_get_balance(
                db, source_wh.id, line.product_id, batch_id=batch.id, create_if_missing=False
            )
            if not balance:
                raise HTTPException(
                    status_code=400,
                    detail=f"No stock found for product '{line.product.name}' in warehouse '{source_wh.name}'.",
                )

            available = balance.quantity - balance.reserved_quantity
            if available < disp_base_qty:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Insufficient stock in warehouse '{source_wh.name}' for batch '{batch.batch_number}' "
                        f"(available: {available} {balance.base_unit}, requested: {disp_base_qty})."
                    ),
                )

            # Deduct batch balance
            balance.quantity -= disp_base_qty
            balance.updated_at = now

            # Deduct aggregated batch-less balance row
            tot_bal = InventoryService.lock_and_get_balance(
                db, source_wh.id, line.product_id, batch_id=None, create_if_missing=False
            )
            if tot_bal:
                tot_bal.quantity = max(Decimal("0.0000"), tot_bal.quantity - disp_base_qty)
                tot_bal.updated_at = now

            # Record immutable StockMovement issue
            movement = StockMovement(
                movement_type="issue",
                product_id=line.product_id,
                batch_id=batch.id,
                packaging_id=line.packaging_id,
                source_warehouse_id=source_wh.id,
                destination_warehouse_id=None,
                package_quantity=item.package_quantity,
                quantity=-disp_base_qty,  # Negative for issue ledger
                base_unit=disp_base_unit,
                reference_number=f"DSP-{dispatch.dispatch_code}",
                reason=f"Sell-In Dispatch to {order.distributor.name if order.distributor else (order.hco.name if order.hco else 'Customer')}",
                notes=f"Order: {order.order_code}",
                actor_id=current_user.id,
            )
            db.add(movement)
            db.flush()

            # Increment dispatched quantity on order line
            line.dispatched_quantity += disp_base_qty

            disp_line = SellInDispatchLine(
                dispatch_id=dispatch.id,
                order_line_id=line.id,
                product_id=line.product_id,
                batch_id=batch.id,
                packaging_id=line.packaging_id,
                package_quantity=item.package_quantity,
                quantity=disp_base_qty,
                base_unit=disp_base_unit,
                delivered_quantity=Decimal("0.0000"),
                shortage_quantity=Decimal("0.0000"),
                damaged_quantity=Decimal("0.0000"),
                stock_movement_id=movement.id,
                created_at=now,
            )
            db.add(disp_line)
            dispatch_lines_created.append(disp_line)

        # Update order status: check if all order lines are fully dispatched
        all_lines = db.query(SellInOrderLine).filter(SellInOrderLine.order_id == order.id).all()
        all_dispatched = all(l.dispatched_quantity >= l.ordered_quantity for l in all_lines)
        order.status = "dispatched" if all_dispatched else "partially_dispatched"
        order.updated_at = now

        log_action(
            db=db,
            action="SELL_IN_STOCK_DISPATCHED",
            actor_id=current_user.id,
            target_type="SellInDispatch",
            target_id=str(dispatch.id),
            new_value={
                "dispatch_code": dispatch.dispatch_code,
                "order_code": order.order_code,
                "warehouse_id": str(source_wh.id),
                "lines_count": len(dispatch_lines_created),
            },
        )
        db.commit()
        db.refresh(dispatch)
        return SellInService._enrich_dispatch(dispatch)

    # ── 7. Confirm Delivery ───────────────────────────────────────────────────

    @staticmethod
    def confirm_delivery(
        db: Session,
        dispatch_id: uuid.UUID,
        payload: SellInDeliveryConfirmRequest,
        current_user: User,
    ) -> Dict[str, Any]:
        """
        Record delivery confirmation against a dispatch.
        DOES NOT deduct company inventory a second time.
        Updates delivered_quantity, shortage_quantity, and damaged_quantity.
        Updates order line delivered_quantity.
        When all ordered items are delivered or accounted for, marks order fulfilled.
        """
        disp = db.query(SellInDispatch).filter(SellInDispatch.id == dispatch_id).with_for_update().first()
        if not disp:
            raise HTTPException(status_code=404, detail="Dispatch record not found.")

        if disp.status in ("delivered", "cancelled"):
            raise HTTPException(
                status_code=400,
                detail=f"Dispatch is already in terminal state '{disp.status}'.",
            )

        order = db.query(SellInOrder).filter(SellInOrder.id == disp.order_id).with_for_update().first()
        if not order:
            raise HTTPException(status_code=404, detail="Associated sales order not found.")

        now = datetime.now(timezone.utc)
        any_shortage_or_damage = False

        for conf in payload.lines:
            d_line = (
                db.query(SellInDispatchLine)
                .filter(
                    SellInDispatchLine.id == conf.dispatch_line_id,
                    SellInDispatchLine.dispatch_id == disp.id,
                )
                .with_for_update()
                .first()
            )
            if not d_line:
                raise HTTPException(status_code=404, detail=f"Dispatch line {conf.dispatch_line_id} not found.")

            tot_delivered = conf.delivered_quantity + conf.shortage_quantity + conf.damaged_quantity
            if tot_delivered > d_line.quantity:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Total delivered + shortage + damaged ({tot_delivered}) exceeds "
                        f"dispatched quantity ({d_line.quantity}) for product {d_line.product.name}."
                    ),
                )

            d_line.delivered_quantity = conf.delivered_quantity
            d_line.shortage_quantity = conf.shortage_quantity
            d_line.damaged_quantity = conf.damaged_quantity

            if conf.shortage_quantity > 0 or conf.damaged_quantity > 0:
                any_shortage_or_damage = True

            # Update order line delivered quantity
            o_line = (
                db.query(SellInOrderLine)
                .filter(SellInOrderLine.id == d_line.order_line_id)
                .with_for_update()
                .first()
            )
            if o_line:
                # Flush the updated dispatch line delivered_quantity first so aggregation query sees it
                db.flush()
                # Recalculate total delivered for this order line from all dispatches
                all_deliv_for_line = (
                    db.query(func.coalesce(func.sum(SellInDispatchLine.delivered_quantity), 0))
                    .filter(SellInDispatchLine.order_line_id == o_line.id)
                    .scalar()
                )
                o_line.delivered_quantity = Decimal(str(all_deliv_for_line))

        db.flush()
        disp.status = "partially_delivered" if any_shortage_or_damage else "delivered"
        disp.confirmed_by_id = current_user.id
        disp.confirmed_at = now
        disp.delivery_notes = payload.notes
        disp.updated_at = now

        # Check if entire order is fulfilled
        order_lines = db.query(SellInOrderLine).filter(SellInOrderLine.order_id == order.id).all()
        all_fulfilled = all(
            (l.delivered_quantity + l.cancelled_quantity) >= l.ordered_quantity
            for l in order_lines
        )
        if all_fulfilled:
            order.status = "fulfilled"
        elif any(l.delivered_quantity > 0 for l in order_lines):
            order.status = "partially_delivered"
        order.updated_at = now

        log_action(
            db=db,
            action="SELL_IN_DELIVERY_CONFIRMED",
            actor_id=current_user.id,
            target_type="SellInDispatch",
            target_id=str(disp.id),
            new_value={
                "dispatch_code": disp.dispatch_code,
                "order_code": order.order_code,
                "dispatch_status": disp.status,
                "order_status": order.status,
            },
        )
        db.commit()
        db.refresh(disp)
        return SellInService._enrich_dispatch(disp)

    # ── 8. List Dispatches ────────────────────────────────────────────────────

    @staticmethod
    def list_dispatches(
        db: Session,
        current_user: User,
        order_id: Optional[uuid.UUID] = None,
        source_warehouse_id: Optional[uuid.UUID] = None,
        status: Optional[str] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> Tuple[List[Dict[str, Any]], int]:
        query = db.query(SellInDispatch).options(
            selectinload(SellInDispatch.lines).selectinload(SellInDispatchLine.product),
            selectinload(SellInDispatch.lines).selectinload(SellInDispatchLine.batch),
            selectinload(SellInDispatch.lines).selectinload(SellInDispatchLine.packaging),
            selectinload(SellInDispatch.order),
            selectinload(SellInDispatch.source_warehouse),
            selectinload(SellInDispatch.destination_distributor_warehouse),
            selectinload(SellInDispatch.dispatcher),
            selectinload(SellInDispatch.confirmer),
        )

        if order_id:
            query = query.filter(SellInDispatch.order_id == order_id)
        if source_warehouse_id:
            query = query.filter(SellInDispatch.source_warehouse_id == source_warehouse_id)
        if status:
            query = query.filter(SellInDispatch.status == status)

        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None:
            query = query.join(SellInDispatch.order).filter(SellInOrder.rep_id.in_(accessible_reps))

        total = query.count()
        dispatches = (
            query.order_by(SellInDispatch.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return [SellInService._enrich_dispatch(d) for d in dispatches], total

    # ── 9. Summary KPIs ───────────────────────────────────────────────────────

    @staticmethod
    def get_summary_kpis(
        db: Session,
        current_user: User,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Database-aggregated KPIs for the Sell-in workspace.
        Calculates counts by status, real sum of total_amount, and total units.
        """
        q = db.query(SellInOrder)
        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None:
            q = q.filter(SellInOrder.rep_id.in_(accessible_reps))

        if start_date:
            q = q.filter(SellInOrder.order_date >= start_date)
        if end_date:
            q = q.filter(SellInOrder.order_date <= end_date)

        all_orders = q.all()
        tot_orders = len(all_orders)
        pending = sum(1 for o in all_orders if o.status == "pending")
        app_awaiting_disp = sum(1 for o in all_orders if o.status == "approved")
        part_disp = sum(1 for o in all_orders if o.status == "partially_dispatched")
        dispatched = sum(1 for o in all_orders if o.status == "dispatched")
        part_deliv = sum(1 for o in all_orders if o.status == "partially_delivered")
        fulfilled = sum(1 for o in all_orders if o.status == "fulfilled")
        cancelled = sum(1 for o in all_orders if o.status == "cancelled")

        # Operational order status counts & fulfilled unit quantities from sell_in_orders
        eligible_order_statuses = ("partially_dispatched", "dispatched", "partially_delivered", "fulfilled")
        valid_orders = [o for o in all_orders if o.status in eligible_order_statuses]

        # Line quantities
        order_ids = [o.id for o in valid_orders]
        if order_ids:
            line_stats = db.query(
                func.coalesce(func.sum(SellInOrderLine.ordered_quantity), 0),
                func.coalesce(func.sum(SellInOrderLine.dispatched_quantity), 0),
                func.coalesce(func.sum(SellInOrderLine.delivered_quantity), 0),
            ).filter(SellInOrderLine.order_id.in_(order_ids)).first()
            tot_ordered = Decimal(str(line_stats[0]))
            tot_dispatched = Decimal(str(line_stats[1]))
            tot_delivered = Decimal(str(line_stats[2]))
        else:
            tot_ordered = Decimal("0.0000")
            tot_dispatched = Decimal("0.0000")
            tot_delivered = Decimal("0.0000")

        # Unified Sell-in Revenue & Invoice/Receivable KPIs:
        # Count ONLY officially issued invoices (linked to Sell-in orders OR direct/OCR invoices),
        # net of approved credit notes (total_amount - credited_amount), counted exactly once.
        # Excludes draft invoices, voided invoices, rejected/cancelled orders, and unissued orders.
        eligible_invoice_statuses = (
            "issued",
            "partially_credited",
            "fully_credited",
            "partially_paid",
            "fully_paid",
        )
        inv_q = db.query(Invoice).filter(Invoice.status.in_(eligible_invoice_statuses))
        if accessible_reps is not None:
            inv_q = inv_q.outerjoin(SellInOrder, Invoice.order_id == SellInOrder.id).filter(
                or_(
                    SellInOrder.rep_id.in_(accessible_reps),
                    Invoice.employee_id.in_(accessible_reps),
                    Invoice.created_by_id.in_(accessible_reps),
                    Invoice.created_by_id == current_user.id,
                )
            )
        if start_date:
            inv_q = inv_q.filter(Invoice.issue_date >= start_date)
        if end_date:
            inv_q = inv_q.filter(Invoice.issue_date <= end_date)

        eligible_invoices = inv_q.all()
        issued_invoices_count = len(eligible_invoices)
        issued_invoices_value_egp = sum(
            ((inv.total_amount or Decimal("0.00")) - (inv.credited_amount or Decimal("0.00")) for inv in eligible_invoices),
            Decimal("0.00"),
        )
        outstanding_receivables_egp = sum(
            ((inv.remaining_receivable or Decimal("0.00")) for inv in eligible_invoices),
            Decimal("0.00"),
        )
        tot_rev = issued_invoices_value_egp

        # Cash Collected: actual confirmed cash receipts only (never invoice value or voided receipts)
        rcpt_q = db.query(CashReceipt).filter(CashReceipt.status == "confirmed")
        if start_date:
            rcpt_q = rcpt_q.filter(CashReceipt.receipt_date >= start_date)
        if end_date:
            rcpt_q = rcpt_q.filter(CashReceipt.receipt_date <= end_date)
        if accessible_reps is not None:
            accessible_inv_ids = [inv.id for inv in eligible_invoices]
            if accessible_inv_ids:
                allocated_rcpt_ids = (
                    db.query(CashReceiptAllocation.receipt_id)
                    .filter(CashReceiptAllocation.invoice_id.in_(accessible_inv_ids))
                    .distinct()
                )
                rcpt_q = rcpt_q.filter(
                    or_(
                        CashReceipt.id.in_(allocated_rcpt_ids),
                        CashReceipt.created_by_id.in_(accessible_reps),
                        CashReceipt.created_by_id == current_user.id,
                    )
                )
            else:
                rcpt_q = rcpt_q.filter(
                    or_(
                        CashReceipt.created_by_id.in_(accessible_reps),
                        CashReceipt.created_by_id == current_user.id,
                    )
                )
        confirmed_receipts = rcpt_q.all()
        cash_collected_egp = sum(
            ((r.amount or Decimal("0.00")) for r in confirmed_receipts),
            Decimal("0.00"),
        )

        return {
            "total_orders_count": tot_orders,
            "pending_approvals_count": pending,
            "approved_awaiting_dispatch_count": app_awaiting_disp,
            "partially_dispatched_count": part_disp,
            "dispatched_count": dispatched,
            "partially_delivered_count": part_deliv,
            "fulfilled_count": fulfilled,
            "cancelled_count": cancelled,
            "total_revenue_egp": tot_rev,
            "issued_invoices_count": issued_invoices_count,
            "issued_invoices_value_egp": issued_invoices_value_egp,
            "outstanding_receivables_egp": outstanding_receivables_egp,
            "cash_collected_egp": cash_collected_egp,
            "total_units_ordered": tot_ordered,
            "total_units_dispatched": tot_dispatched,
            "total_units_delivered": tot_delivered,
        }
