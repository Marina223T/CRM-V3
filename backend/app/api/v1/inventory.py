import uuid
from datetime import date
from decimal import Decimal
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import and_, exists, func, or_
from sqlalchemy.orm import Session, aliased

from app.api.deps import get_current_user, get_db, require_admin
from app.models.inventory import (
    Batch,
    BumStockBalance,
    RepStockAllocation,
    RepStockBalance,
    StockBalance,
    StockMovement,
    StockRelease,
    WarehouseTransfer,
)
from app.models.product import Product
from app.models.user import User
from app.models.warehouse import Warehouse
from app.schemas.inventory import (
    BumStockBalanceListResponse,
    BumStockReleaseCreate,
    BumToRepReleaseCreate,
    InventoryListResponse,
    ProductStockSummary,
    ProductWarehouseStockItem,
    ReconciliationReport,
    RepStockAllocationBatchResponse,
    RepStockAllocationCreate,
    RepStockAllocationListResponse,
    RepStockBalanceListResponse,
    StockBalanceItem,
    StockMovementAdjustmentCreate,
    StockMovementIssueCreate,
    StockMovementItem,
    StockMovementListResponse,
    StockMovementReceiptCreate,
    StockReleaseItem,
    StockReleaseListResponse,
    WarehouseTransferCreate,
    WarehouseTransferItem,
    WarehouseTransferListResponse,
)
from app.services.inventory_service import InventoryService, RepAllocationService, StockReleaseService, WarehouseService

router = APIRouter(prefix="/inventory", tags=["Inventory & Stock"])


@router.get("/balances", response_model=InventoryListResponse)
def list_balances(
    product_id: Optional[uuid.UUID] = Query(None),
    warehouse_id: Optional[uuid.UUID] = Query(None),
    search: Optional[str] = Query(None),
    stock_status: Optional[str] = Query(None),
    include_zero: bool = Query(False, description="Include zero-quantity stock balances"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    accessible_ids = WarehouseService.get_accessible_warehouse_ids(db, current_user)

    query = db.query(StockBalance).join(Warehouse).join(Product).outerjoin(Batch)

    if accessible_ids is not None:
        query = query.filter(StockBalance.warehouse_id.in_(accessible_ids))

    if warehouse_id:
        if accessible_ids is not None and warehouse_id not in accessible_ids:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access to this warehouse is not permitted.")
        query = query.filter(StockBalance.warehouse_id == warehouse_id)

    if product_id:
        query = query.filter(StockBalance.product_id == product_id)

    if search and search.strip():
        s = f"%{search.strip().lower()}%"
        query = query.filter(
            or_(
                func.lower(Product.name).like(s),
                func.lower(Product.code).like(s),
                func.lower(Warehouse.name).like(s),
                func.lower(Warehouse.code).like(s),
                func.lower(Batch.batch_number).like(s),
            )
        )

    # Filter out zero-stock entries (unless include_zero=True) and redundant batchless aggregate rows when batch rows exist
    sb_batch = aliased(StockBalance)
    has_batch_row = exists().where(
        and_(
            sb_batch.warehouse_id == StockBalance.warehouse_id,
            sb_batch.product_id == StockBalance.product_id,
            sb_batch.batch_id.is_not(None),
        )
    )
    filters_list = [or_(StockBalance.batch_id.is_not(None), ~has_batch_row)]
    if not include_zero:
        filters_list.append(StockBalance.quantity > 0)
    query = query.filter(*filters_list)

    total = query.count()
    balances = (
        query.order_by(Product.name.asc(), Warehouse.name.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    items = []
    today = date.today()
    for b in balances:
        available = b.quantity - b.reserved_quantity
        
        # Calculate status
        st = "healthy"
        if b.batch and b.batch.expiry_date:
            days_to_expiry = (b.batch.expiry_date - today).days
            if days_to_expiry <= 0:
                st = "expired"
            elif days_to_expiry <= 90:
                st = "expiring_soon"
        elif available <= b.min_threshold and b.min_threshold > 0:
            st = "low_stock"

        if stock_status and stock_status != "All expiry statuses":
            if stock_status == "Healthy" and st != "healthy":
                continue
            if stock_status == "Low stock" and st != "low_stock":
                continue
            if "Expiring" in stock_status and st not in ("expiring_soon", "expired"):
                continue

        items.append({
            "id": b.id,
            "warehouse_id": b.warehouse_id,
            "warehouse_name": b.warehouse.name if b.warehouse else None,
            "warehouse_code": b.warehouse.code if b.warehouse else None,
            "product_id": b.product_id,
            "product_name": b.product.name if b.product else None,
            "product_code": b.product.code if b.product else None,
            "product_category": b.product.category.name if (b.product and b.product.category) else None,
            "batch_id": b.batch_id,
            "batch_number": b.batch.batch_number if b.batch else None,
            "expiry_date": b.batch.expiry_date if b.batch else None,
            "quantity": b.quantity,
            "reserved_quantity": b.reserved_quantity,
            "quarantine_quantity": b.quarantine_quantity,
            "damaged_quantity": b.damaged_quantity,
            "available_quantity": available,
            "base_unit": b.base_unit,
            "min_threshold": b.min_threshold,
            "stock_status": st,
            "updated_at": b.updated_at,
        })

    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.get("/products/{product_id}/summary", response_model=ProductStockSummary)
def get_product_stock_summary(
    product_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    accessible_ids = WarehouseService.get_accessible_warehouse_ids(db, current_user)
    
    sb_batch = aliased(StockBalance)
    has_batch_row = exists().where(
        and_(
            sb_batch.warehouse_id == StockBalance.warehouse_id,
            sb_batch.product_id == StockBalance.product_id,
            sb_batch.batch_id.is_not(None),
        )
    )
    query = db.query(StockBalance).filter(
        StockBalance.product_id == product_id,
        or_(StockBalance.batch_id.is_not(None), ~has_batch_row),
    )
    if accessible_ids is not None:
        query = query.filter(StockBalance.warehouse_id.in_(accessible_ids))

    balances = query.all()
    # Group by warehouse
    wh_map = {}
    total_stock = Decimal("0")
    base_unit = "unit"

    for b in balances:
        total_stock += b.quantity
        base_unit = b.base_unit
        if b.warehouse_id not in wh_map:
            wh_map[b.warehouse_id] = {
                "warehouse_id": b.warehouse_id,
                "warehouse_name": b.warehouse.name if b.warehouse else "",
                "warehouse_code": b.warehouse.code if b.warehouse else "",
                "quantity": Decimal("0"),
                "reserved_quantity": Decimal("0"),
                "quarantine_quantity": Decimal("0"),
                "damaged_quantity": Decimal("0"),
                "available_quantity": Decimal("0"),
                "base_unit": b.base_unit,
            }
        wh_map[b.warehouse_id]["quantity"] += b.quantity
        wh_map[b.warehouse_id]["reserved_quantity"] += b.reserved_quantity
        wh_map[b.warehouse_id]["quarantine_quantity"] += b.quarantine_quantity
        wh_map[b.warehouse_id]["damaged_quantity"] += b.damaged_quantity
        wh_map[b.warehouse_id]["available_quantity"] += (b.quantity - b.reserved_quantity)

    return {
        "product_id": product.id,
        "product_code": product.code,
        "product_name": product.name,
        "product_name_ar": product.name_ar,
        "category_name": product.category.name if product.category else None,
        "total_stock": total_stock,
        "base_unit": base_unit,
        "warehouses_breakdown": list(wh_map.values()),
    }


# ─── Movements Endpoints ──────────────────────────────────────────────────────

@router.get("/movements", response_model=StockMovementListResponse)
def list_movements(
    product_id: Optional[uuid.UUID] = Query(None),
    warehouse_id: Optional[uuid.UUID] = Query(None),
    movement_type: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    accessible_ids = WarehouseService.get_accessible_warehouse_ids(db, current_user)

    query = db.query(StockMovement).join(Product)
    if accessible_ids is not None:
        query = query.filter(
            or_(
                StockMovement.source_warehouse_id.in_(accessible_ids),
                StockMovement.destination_warehouse_id.in_(accessible_ids),
            )
        )

    if warehouse_id:
        query = query.filter(
            or_(
                StockMovement.source_warehouse_id == warehouse_id,
                StockMovement.destination_warehouse_id == warehouse_id,
            )
        )

    if product_id:
        query = query.filter(StockMovement.product_id == product_id)

    if movement_type and movement_type != "all":
        query = query.filter(StockMovement.movement_type == movement_type)

    total = query.count()
    movements = (
        query.order_by(StockMovement.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    items = []
    for m in movements:
        items.append({
            "id": m.id,
            "movement_type": m.movement_type,
            "product_id": m.product_id,
            "product_name": m.product.name if m.product else None,
            "product_code": m.product.code if m.product else None,
            "batch_id": m.batch_id,
            "batch_number": m.batch.batch_number if m.batch else None,
            "source_warehouse_id": m.source_warehouse_id,
            "source_warehouse_name": m.source_warehouse.name if m.source_warehouse else None,
            "destination_warehouse_id": m.destination_warehouse_id,
            "destination_warehouse_name": m.destination_warehouse.name if m.destination_warehouse else None,
            "package_quantity": m.package_quantity,
            "quantity": m.quantity,
            "base_unit": m.base_unit,
            "is_reversed": m.is_reversed,
            "reversal_movement_id": m.reversal_movement_id,
            "reversed_movement_id": m.reversed_movement_id,
            "reference_number": m.reference_number,
            "reason": m.reason,
            "notes": m.notes,
            "actor_id": m.actor_id,
            "actor_name": m.actor.full_name if m.actor else None,
            "created_at": m.created_at,
        })

    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.post("/movements/receipt", response_model=StockMovementItem, status_code=status.HTTP_201_CREATED)
def record_receipt(
    data: StockMovementReceiptCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role not in ("admin", "business_unit_manager", "first_line_manager"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied to receive stock.")
    ip = request.client.host if request.client else None
    movement = InventoryService.record_receipt(db=db, data=data, actor=current_user, ip=ip)
    return {
        "id": movement.id,
        "movement_type": movement.movement_type,
        "product_id": movement.product_id,
        "product_name": movement.product.name if movement.product else None,
        "product_code": movement.product.code if movement.product else None,
        "batch_id": movement.batch_id,
        "batch_number": movement.batch.batch_number if movement.batch else None,
        "source_warehouse_id": movement.source_warehouse_id,
        "source_warehouse_name": None,
        "destination_warehouse_id": movement.destination_warehouse_id,
        "destination_warehouse_name": movement.destination_warehouse.name if movement.destination_warehouse else None,
        "package_quantity": movement.package_quantity,
        "quantity": movement.quantity,
        "base_unit": movement.base_unit,
        "is_reversed": movement.is_reversed,
        "reference_number": movement.reference_number,
        "reason": movement.reason,
        "notes": movement.notes,
        "actor_id": movement.actor_id,
        "actor_name": movement.actor.full_name if movement.actor else None,
        "created_at": movement.created_at,
    }


@router.post("/movements/issue", response_model=StockMovementItem, status_code=status.HTTP_201_CREATED)
def record_issue(
    data: StockMovementIssueCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role not in ("admin", "business_unit_manager", "first_line_manager"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied to issue stock.")
    ip = request.client.host if request.client else None
    movement = InventoryService.record_issue(db=db, data=data, actor=current_user, ip=ip)
    return {
        "id": movement.id,
        "movement_type": movement.movement_type,
        "product_id": movement.product_id,
        "product_name": movement.product.name if movement.product else None,
        "product_code": movement.product.code if movement.product else None,
        "batch_id": movement.batch_id,
        "batch_number": movement.batch.batch_number if movement.batch else None,
        "source_warehouse_id": movement.source_warehouse_id,
        "source_warehouse_name": movement.source_warehouse.name if movement.source_warehouse else None,
        "destination_warehouse_id": movement.destination_warehouse_id,
        "destination_warehouse_name": None,
        "package_quantity": movement.package_quantity,
        "quantity": movement.quantity,
        "base_unit": movement.base_unit,
        "is_reversed": movement.is_reversed,
        "reference_number": movement.reference_number,
        "reason": movement.reason,
        "notes": movement.notes,
        "actor_id": movement.actor_id,
        "actor_name": movement.actor.full_name if movement.actor else None,
        "created_at": movement.created_at,
    }


@router.post("/movements/adjustment", response_model=StockMovementItem, status_code=status.HTTP_201_CREATED)
def record_adjustment(
    data: StockMovementAdjustmentCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    ip = request.client.host if request.client else None
    movement = InventoryService.adjust_stock(db=db, data=data, actor=current_user, ip=ip)
    return {
        "id": movement.id,
        "movement_type": movement.movement_type,
        "product_id": movement.product_id,
        "product_name": movement.product.name if movement.product else None,
        "product_code": movement.product.code if movement.product else None,
        "batch_id": movement.batch_id,
        "batch_number": movement.batch.batch_number if movement.batch else None,
        "source_warehouse_id": movement.source_warehouse_id,
        "source_warehouse_name": movement.source_warehouse.name if movement.source_warehouse else None,
        "destination_warehouse_id": movement.destination_warehouse_id,
        "destination_warehouse_name": movement.destination_warehouse.name if movement.destination_warehouse else None,
        "package_quantity": movement.package_quantity,
        "quantity": movement.quantity,
        "base_unit": movement.base_unit,
        "is_reversed": movement.is_reversed,
        "reference_number": movement.reference_number,
        "reason": movement.reason,
        "notes": movement.notes,
        "actor_id": movement.actor_id,
        "actor_name": movement.actor.full_name if movement.actor else None,
        "created_at": movement.created_at,
    }


@router.post("/movements/{movement_id}/reverse", response_model=StockMovementItem)
def reverse_movement(
    movement_id: uuid.UUID,
    reason: str = Query(..., min_length=2),
    request: Request = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    ip = request.client.host if request and request.client else None
    reversal = InventoryService.reverse_movement(db=db, movement_id=movement_id, reason=reason, actor=current_user, ip=ip)
    return {
        "id": reversal.id,
        "movement_type": reversal.movement_type,
        "product_id": reversal.product_id,
        "product_name": reversal.product.name if reversal.product else None,
        "product_code": reversal.product.code if reversal.product else None,
        "batch_id": reversal.batch_id,
        "batch_number": reversal.batch.batch_number if reversal.batch else None,
        "source_warehouse_id": reversal.source_warehouse_id,
        "source_warehouse_name": reversal.source_warehouse.name if reversal.source_warehouse else None,
        "destination_warehouse_id": reversal.destination_warehouse_id,
        "destination_warehouse_name": reversal.destination_warehouse.name if reversal.destination_warehouse else None,
        "package_quantity": reversal.package_quantity,
        "quantity": reversal.quantity,
        "base_unit": reversal.base_unit,
        "is_reversed": reversal.is_reversed,
        "reversed_movement_id": reversal.reversed_movement_id,
        "reference_number": reversal.reference_number,
        "reason": reversal.reason,
        "notes": reversal.notes,
        "actor_id": reversal.actor_id,
        "actor_name": reversal.actor.full_name if reversal.actor else None,
        "created_at": reversal.created_at,
    }


# ─── Transfers Endpoints ──────────────────────────────────────────────────────

@router.get("/transfers", response_model=WarehouseTransferListResponse)
def list_transfers(
    warehouse_id: Optional[uuid.UUID] = Query(None),
    status: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    accessible_ids = WarehouseService.get_accessible_warehouse_ids(db, current_user)
    query = db.query(WarehouseTransfer).join(Product)

    if accessible_ids is not None:
        query = query.filter(
            or_(
                WarehouseTransfer.source_warehouse_id.in_(accessible_ids),
                WarehouseTransfer.destination_warehouse_id.in_(accessible_ids),
            )
        )

    if warehouse_id:
        query = query.filter(
            or_(
                WarehouseTransfer.source_warehouse_id == warehouse_id,
                WarehouseTransfer.destination_warehouse_id == warehouse_id,
            )
        )

    if status and status != "All":
        query = query.filter(WarehouseTransfer.status == status)

    total = query.count()
    transfers = (
        query.order_by(WarehouseTransfer.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    items = []
    for trf in transfers:
        items.append({
            "id": trf.id,
            "transfer_number": trf.transfer_number,
            "source_warehouse_id": trf.source_warehouse_id,
            "source_warehouse_name": trf.source_warehouse.name if trf.source_warehouse else None,
            "destination_warehouse_id": trf.destination_warehouse_id,
            "destination_warehouse_name": trf.destination_warehouse.name if trf.destination_warehouse else None,
            "product_id": trf.product_id,
            "product_name": trf.product.name if trf.product else None,
            "product_code": trf.product.code if trf.product else None,
            "batch_id": trf.batch_id,
            "batch_number": trf.batch.batch_number if trf.batch else None,
            "package_quantity": trf.package_quantity,
            "quantity": trf.quantity,
            "base_unit": trf.base_unit,
            "status": trf.status,
            "reason": trf.reason,
            "notes": trf.notes,
            "created_by_id": trf.created_by_id,
            "created_by_name": trf.created_by.full_name if trf.created_by else None,
            "approved_by_id": trf.approved_by_id,
            "cancelled_by_id": trf.cancelled_by_id,
            "created_at": trf.created_at,
            "posted_at": trf.posted_at,
            "cancelled_at": trf.cancelled_at,
        })

    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.post("/transfers", response_model=WarehouseTransferItem, status_code=status.HTTP_201_CREATED)
def create_transfer(
    data: WarehouseTransferCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role not in ("admin", "business_unit_manager", "first_line_manager"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied to initiate stock transfers.")

    ip = request.client.host if request.client else None
    trf = InventoryService.transfer_stock(db=db, data=data, actor=current_user, ip=ip)
    return {
        "id": trf.id,
        "transfer_number": trf.transfer_number,
        "source_warehouse_id": trf.source_warehouse_id,
        "source_warehouse_name": trf.source_warehouse.name if trf.source_warehouse else None,
        "destination_warehouse_id": trf.destination_warehouse_id,
        "destination_warehouse_name": trf.destination_warehouse.name if trf.destination_warehouse else None,
        "product_id": trf.product_id,
        "product_name": trf.product.name if trf.product else None,
        "product_code": trf.product.code if trf.product else None,
        "batch_id": trf.batch_id,
        "batch_number": trf.batch.batch_number if trf.batch else None,
        "package_quantity": trf.package_quantity,
        "quantity": trf.quantity,
        "base_unit": trf.base_unit,
        "status": trf.status,
        "reason": trf.reason,
        "notes": trf.notes,
        "created_by_id": trf.created_by_id,
        "created_by_name": trf.created_by.full_name if trf.created_by else None,
        "approved_by_id": trf.approved_by_id,
        "cancelled_by_id": trf.cancelled_by_id,
        "created_at": trf.created_at,
        "posted_at": trf.posted_at,
        "cancelled_at": trf.cancelled_at,
    }


# ─── Reconciliation Endpoints ────────────────────────────────────────────────

@router.get("/reconciliation", response_model=ReconciliationReport)
def get_reconciliation_report(
    warehouse_id: Optional[uuid.UUID] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return InventoryService.reconcile_ledger(db=db, warehouse_id=warehouse_id)


# ─── Rep Stock Allocation Endpoints ──────────────────────────────────────────

def _serialize_rep_allocation(a: RepStockAllocation) -> dict:
    return {
        "id": a.id,
        "allocation_number": a.allocation_number,
        "rep_id": a.rep_id,
        "rep_name": a.rep.full_name if a.rep else None,
        "allocated_by_id": a.allocated_by_id,
        "allocated_by_name": a.allocated_by.full_name if a.allocated_by else None,
        "source_warehouse_id": a.source_warehouse_id,
        "source_warehouse_name": a.source_warehouse.name if a.source_warehouse else None,
        "product_id": a.product_id,
        "product_name": a.product.name if a.product else None,
        "product_code": a.product.code if a.product else None,
        "batch_id": a.batch_id,
        "batch_number": a.batch.batch_number if a.batch else None,
        "expiry_date": a.batch.expiry_date if a.batch else None,
        "stock_movement_id": a.stock_movement_id,
        "quantity": a.quantity,
        "base_unit": a.base_unit,
        "reason": a.reason,
        "notes": a.notes,
        "created_at": a.created_at,
    }


@router.get("/rep-balances", response_model=RepStockBalanceListResponse)
def list_rep_balances(
    rep_id: Optional[uuid.UUID] = Query(None),
    product_id: Optional[uuid.UUID] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    visible_reps = RepAllocationService.visible_rep_ids(db, current_user)
    if rep_id is not None and visible_reps is not None and rep_id not in visible_reps:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: representative stock balance is outside your scope.",
        )

    q = (
        db.query(RepStockBalance)
        .join(User, RepStockBalance.rep_id == User.id)
        .join(Product, RepStockBalance.product_id == Product.id)
        .join(Batch, RepStockBalance.batch_id == Batch.id)
    )
    if visible_reps is not None:
        if not visible_reps:
            return {"items": [], "total": 0, "page": page, "page_size": page_size, "total_pages": 0}
        q = q.filter(RepStockBalance.rep_id.in_(visible_reps))
    if rep_id is not None:
        q = q.filter(RepStockBalance.rep_id == rep_id)
    if product_id is not None:
        q = q.filter(RepStockBalance.product_id == product_id)
    if search:
        pat = f"%{search.strip()}%"
        q = q.filter(
            or_(
                User.full_name.ilike(pat),
                Product.name.ilike(pat),
                Product.code.ilike(pat),
                Batch.batch_number.ilike(pat),
            )
        )

    total = q.count()
    rows = q.order_by(Batch.expiry_date.asc(), Product.name.asc()).offset((page - 1) * page_size).limit(page_size).all()
    items = [
        {
            "id": r.id,
            "rep_id": r.rep_id,
            "rep_name": r.rep.full_name if r.rep else None,
            "rep_email": r.rep.email if r.rep else None,
            "product_id": r.product_id,
            "product_name": r.product.name if r.product else None,
            "product_code": r.product.code if r.product else None,
            "batch_id": r.batch_id,
            "batch_number": r.batch.batch_number if r.batch else None,
            "expiry_date": r.batch.expiry_date if r.batch else None,
            "quantity": r.quantity,
            "reserved_quantity": r.reserved_quantity,
            "available_quantity": r.quantity - r.reserved_quantity,
            "base_unit": r.base_unit,
            "updated_at": r.updated_at,
        }
        for r in rows
    ]
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    return {"items": items, "total": total, "page": page, "page_size": page_size, "total_pages": total_pages}


@router.get("/rep-allocations", response_model=RepStockAllocationListResponse)
def list_rep_allocations(
    rep_id: Optional[uuid.UUID] = Query(None),
    product_id: Optional[uuid.UUID] = Query(None),
    warehouse_id: Optional[uuid.UUID] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    visible_reps = RepAllocationService.visible_rep_ids(db, current_user)
    if rep_id is not None and visible_reps is not None and rep_id not in visible_reps:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: representative allocation history is outside your scope.",
        )

    q = db.query(RepStockAllocation)
    if visible_reps is not None:
        if not visible_reps:
            return {"items": [], "total": 0, "page": page, "page_size": page_size, "total_pages": 0}
        q = q.filter(RepStockAllocation.rep_id.in_(visible_reps))
    if rep_id is not None:
        q = q.filter(RepStockAllocation.rep_id == rep_id)
    if product_id is not None:
        q = q.filter(RepStockAllocation.product_id == product_id)
    if warehouse_id is not None:
        q = q.filter(RepStockAllocation.source_warehouse_id == warehouse_id)

    total = q.count()
    rows = q.order_by(RepStockAllocation.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    return {
        "items": [_serialize_rep_allocation(a) for a in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.post("/rep-allocations", response_model=RepStockAllocationBatchResponse, status_code=status.HTTP_201_CREATED)
def create_rep_allocation(
    data: RepStockAllocationCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    allocs = RepAllocationService.allocate_stock(db=db, data=data, actor=current_user, ip=ip)
    total_qty = sum((a.quantity for a in allocs), Decimal("0"))
    return {
        "items": [_serialize_rep_allocation(a) for a in allocs],
        "total_quantity": total_qty,
    }


# ── Three-Level Stock Releases (Warehouse -> BUM -> Rep) ──────────────────────

def _serialize_stock_release(r: StockRelease) -> dict:
    from_id = r.from_warehouse_id if r.from_party_type == "warehouse" else r.from_user_id
    from_name = (
        r.from_warehouse.name if r.from_party_type == "warehouse" and r.from_warehouse
        else (r.from_user.full_name if r.from_user else None)
    )
    return {
        "id": r.id,
        "release_number": r.release_number,
        "direction": r.direction,
        "actor_id": r.actor_id,
        "actor_name": r.actor.full_name if r.actor else None,
        "from_party_type": r.from_party_type,
        "from_party_id": from_id,
        "from_party_name": from_name,
        "to_party_type": r.to_party_type,
        "to_party_id": r.to_user_id,
        "to_party_name": r.to_user.full_name if r.to_user else None,
        "product_id": r.product_id,
        "product_name": r.product.name if r.product else None,
        "product_code": r.product.code if r.product else None,
        "batch_id": r.batch_id,
        "batch_number": r.batch.batch_number if r.batch else None,
        "expiry_date": r.batch.expiry_date if r.batch else None,
        "packaging_id": r.packaging_id,
        "entered_quantity": r.entered_quantity,
        "entered_unit": r.entered_unit,
        "quantity": r.quantity,
        "base_unit": r.base_unit,
        "month": r.month,
        "reference": r.reference,
        "reason": r.reason,
        "notes": r.notes,
        "stock_movement_id": r.stock_movement_id,
        "created_at": r.created_at,
    }


@router.get("/bum-balances", response_model=BumStockBalanceListResponse)
def list_bum_balances(
    bum_id: Optional[uuid.UUID] = Query(None),
    product_id: Optional[uuid.UUID] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role not in ("admin", "business_unit_manager"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: only Administrators and Business Unit Managers can view BUM stock balances.",
        )
    visible_bums = StockReleaseService.visible_bum_ids(db, current_user)
    if bum_id is not None and visible_bums is not None and bum_id not in visible_bums:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: cannot view another Business Unit Manager's stock balance.",
        )

    q = (
        db.query(BumStockBalance)
        .join(User, BumStockBalance.bum_id == User.id)
        .join(Product, BumStockBalance.product_id == Product.id)
        .join(Batch, BumStockBalance.batch_id == Batch.id)
    )
    if visible_bums is not None:
        if not visible_bums:
            return {"items": [], "total": 0, "page": page, "page_size": page_size, "total_pages": 0}
        q = q.filter(BumStockBalance.bum_id.in_(visible_bums))
    if bum_id is not None:
        q = q.filter(BumStockBalance.bum_id == bum_id)
    if product_id is not None:
        q = q.filter(BumStockBalance.product_id == product_id)

    total = q.count()
    rows = q.order_by(Batch.expiry_date.asc(), Product.name.asc()).offset((page - 1) * page_size).limit(page_size).all()
    items = [
        {
            "id": r.id,
            "bum_id": r.bum_id,
            "bum_name": r.bum.full_name if r.bum else None,
            "bum_email": r.bum.email if r.bum else None,
            "product_id": r.product_id,
            "product_name": r.product.name if r.product else None,
            "product_code": r.product.code if r.product else None,
            "batch_id": r.batch_id,
            "batch_number": r.batch.batch_number if r.batch else None,
            "expiry_date": r.batch.expiry_date if r.batch else None,
            "quantity": r.quantity,
            "reserved_quantity": r.reserved_quantity,
            "available_quantity": r.quantity - r.reserved_quantity,
            "base_unit": r.base_unit,
            "updated_at": r.updated_at,
        }
        for r in rows
    ]
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    return {"items": items, "total": total, "page": page, "page_size": page_size, "total_pages": total_pages}


@router.get("/stock-releases", response_model=StockReleaseListResponse)
def list_stock_releases(
    direction: Optional[str] = Query(None),
    month: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role not in ("admin", "business_unit_manager"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: only Administrators and Business Unit Managers can view stock releases.",
        )
    q = db.query(StockRelease)
    if current_user.role == "business_unit_manager":
        q = q.filter(or_(StockRelease.to_user_id == current_user.id, StockRelease.from_user_id == current_user.id))
    if direction:
        q = q.filter(StockRelease.direction == direction)
    if month:
        q = q.filter(StockRelease.month == month)

    total = q.count()
    rows = q.order_by(StockRelease.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    return {
        "items": [_serialize_stock_release(r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.post("/bum-releases", response_model=StockReleaseItem, status_code=status.HTTP_201_CREATED)
def release_stock_to_bum(
    data: BumStockReleaseCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    rel = StockReleaseService.release_to_bum(db=db, data=data, actor=current_user, ip=ip)
    return _serialize_stock_release(rel)


@router.post("/bum-rep-releases", response_model=StockReleaseItem, status_code=status.HTTP_201_CREATED)
def release_bum_stock_to_rep(
    data: BumToRepReleaseCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    rel = StockReleaseService.release_bum_to_rep(db=db, data=data, actor=current_user, ip=ip)
    return _serialize_stock_release(rel)
