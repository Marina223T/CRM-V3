import uuid
from datetime import date
from decimal import Decimal
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import and_, exists, func, or_
from sqlalchemy.orm import Session, aliased

from app.api.deps import get_current_user, get_db, require_admin
from app.models.inventory import Batch, StockBalance, StockMovement, WarehouseTransfer
from app.models.product import Product
from app.models.user import User
from app.models.warehouse import Warehouse
from app.schemas.inventory import (
    InventoryListResponse,
    ProductStockSummary,
    ProductWarehouseStockItem,
    ReconciliationReport,
    StockBalanceItem,
    StockMovementAdjustmentCreate,
    StockMovementIssueCreate,
    StockMovementItem,
    StockMovementListResponse,
    StockMovementReceiptCreate,
    WarehouseTransferCreate,
    WarehouseTransferItem,
    WarehouseTransferListResponse,
)
from app.services.inventory_service import InventoryService, WarehouseService

router = APIRouter(prefix="/inventory", tags=["Inventory & Stock"])


@router.get("/balances", response_model=InventoryListResponse)
def list_balances(
    product_id: Optional[uuid.UUID] = Query(None),
    warehouse_id: Optional[uuid.UUID] = Query(None),
    search: Optional[str] = Query(None),
    stock_status: Optional[str] = Query(None),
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

    # Filter out zero-stock entries and redundant batchless aggregate rows when batch rows exist
    sb_batch = aliased(StockBalance)
    has_batch_row = exists().where(
        and_(
            sb_batch.warehouse_id == StockBalance.warehouse_id,
            sb_batch.product_id == StockBalance.product_id,
            sb_batch.batch_id.is_not(None),
        )
    )
    query = query.filter(
        StockBalance.quantity > 0,
        or_(StockBalance.batch_id.is_not(None), ~has_batch_row),
    )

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
                "available_quantity": Decimal("0"),
                "base_unit": b.base_unit,
            }
        wh_map[b.warehouse_id]["quantity"] += b.quantity
        wh_map[b.warehouse_id]["reserved_quantity"] += b.reserved_quantity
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
