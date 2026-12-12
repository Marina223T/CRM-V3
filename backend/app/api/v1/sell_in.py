import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.sell_in import (
    SellInDeliveryConfirmRequest,
    SellInDispatchCreate,
    SellInDispatchResponse,
    SellInOrderApproveRequest,
    SellInOrderCancelRequest,
    SellInOrderCreate,
    SellInOrderListResponse,
    SellInOrderRejectRequest,
    SellInOrderResponse,
    SellInSummaryKPIs,
)
from app.services.sell_in_service import SellInService

router = APIRouter(prefix="/sell-in", tags=["Sell-In & Primary Sales"])


# ─── Orders Endpoints ─────────────────────────────────────────────────────────

@router.post(
    "/orders",
    response_model=SellInOrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new primary sales order",
)
def create_sales_order(
    payload: SellInOrderCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Create a new distributor sales order.
    Does not deduct company inventory.
    """
    return SellInService.create_order(db=db, payload=payload, current_user=current_user)


@router.get(
    "/orders",
    response_model=SellInOrderListResponse,
    summary="List sales orders with filtering and pagination",
)
def list_sales_orders(
    distributor_id: Optional[uuid.UUID] = Query(None, description="Filter by distributor"),
    distributor_warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by distributor warehouse"),
    rep_id: Optional[uuid.UUID] = Query(None, description="Filter by representative"),
    territory_id: Optional[uuid.UUID] = Query(None, description="Filter by territory"),
    status: Optional[str] = Query(None, description="Filter by status"),
    start_date: Optional[date] = Query(None, description="Filter by order date from"),
    end_date: Optional[date] = Query(None, description="Filter by order date to"),
    search: Optional[str] = Query(None, description="Search by order code or distributor name"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = SellInService.list_orders(
        db=db,
        current_user=current_user,
        distributor_id=distributor_id,
        distributor_warehouse_id=distributor_warehouse_id,
        rep_id=rep_id,
        territory_id=territory_id,
        status=status,
        start_date=start_date,
        end_date=end_date,
        search=search,
        page=page,
        page_size=page_size,
    )
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.get(
    "/orders/{order_id}",
    response_model=SellInOrderResponse,
    summary="Get sales order details",
)
def get_sales_order(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SellInService.get_order(db=db, order_id=order_id, current_user=current_user)


@router.post(
    "/orders/{order_id}/approve",
    response_model=SellInOrderResponse,
    summary="Approve a sales order",
)
def approve_sales_order(
    order_id: uuid.UUID,
    payload: SellInOrderApproveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SellInService.approve_order(
        db=db, order_id=order_id, payload=payload, current_user=current_user
    )


@router.post(
    "/orders/{order_id}/reject",
    response_model=SellInOrderResponse,
    summary="Reject a sales order",
)
def reject_sales_order(
    order_id: uuid.UUID,
    payload: SellInOrderRejectRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SellInService.reject_order(
        db=db, order_id=order_id, payload=payload, current_user=current_user
    )


@router.post(
    "/orders/{order_id}/cancel",
    response_model=SellInOrderResponse,
    summary="Cancel a sales order",
)
def cancel_sales_order(
    order_id: uuid.UUID,
    payload: SellInOrderCancelRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SellInService.cancel_order(
        db=db, order_id=order_id, payload=payload, current_user=current_user
    )


# ─── Stock Dispatch Endpoints ─────────────────────────────────────────────────

@router.post(
    "/orders/{order_id}/dispatch",
    response_model=SellInDispatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Dispatch physical stock from company warehouse",
)
def dispatch_order_stock(
    order_id: uuid.UUID,
    payload: SellInDispatchCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Physical stock dispatch from a Navigen company warehouse:
    - Atomically deducts stock from StockBalance via InventoryService.
    - Creates immutable StockMovement records.
    - Updates order line dispatched_quantity.
    """
    return SellInService.dispatch_stock(
        db=db, order_id=order_id, payload=payload, current_user=current_user
    )


@router.get(
    "/dispatches",
    summary="List dispatch records",
)
def list_dispatches(
    order_id: Optional[uuid.UUID] = Query(None, description="Filter by order"),
    source_warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by company warehouse"),
    status: Optional[str] = Query(None, description="Filter by dispatch status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = SellInService.list_dispatches(
        db=db,
        current_user=current_user,
        order_id=order_id,
        source_warehouse_id=source_warehouse_id,
        status=status,
        page=page,
        page_size=page_size,
    )
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


# ─── Delivery Confirmation ────────────────────────────────────────────────────

@router.post(
    "/dispatches/{dispatch_id}/confirm-delivery",
    response_model=SellInDispatchResponse,
    summary="Confirm delivery of dispatched stock",
)
def confirm_dispatch_delivery(
    dispatch_id: uuid.UUID,
    payload: SellInDeliveryConfirmRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Record delivery confirmation.
    Does NOT deduct company stock a second time.
    """
    return SellInService.confirm_delivery(
        db=db, dispatch_id=dispatch_id, payload=payload, current_user=current_user
    )


# ─── Analytics / KPIs ─────────────────────────────────────────────────────────

@router.get(
    "/analytics/summary",
    response_model=SellInSummaryKPIs,
    summary="Get aggregated Sell-In KPIs",
)
def get_sell_in_summary(
    start_date: Optional[date] = Query(None, description="Filter by start date"),
    end_date: Optional[date] = Query(None, description="Filter by end date"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SellInService.get_summary_kpis(
        db=db, current_user=current_user, start_date=start_date, end_date=end_date
    )
