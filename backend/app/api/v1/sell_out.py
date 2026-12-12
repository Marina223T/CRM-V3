"""
Phase 2E — Sell-Out & Secondary Sales API Router.
All endpoints under /api/v1/sell-out.
"""
import uuid
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.sell_out import (
    DistributorCreate,
    DistributorResponse,
    DistributorUpdate,
    DistributorWarehouseCreate,
    DistributorWarehouseResponse,
    DistributorWarehouseUpdate,
    SellOutDistributorBreakdownItem,
    SellOutProductBreakdownItem,
    SellOutRepBreakdownItem,
    SellOutReturnCreate,
    SellOutSummaryKPIs,
    SellOutTerritoryBreakdownItem,
    SellOutTransactionCreate,
    SellOutTransactionListResponse,
    SellOutTransactionResponse,
    SellOutWarehouseBreakdownItem,
)
from app.services.sell_out_service import (
    DistributorService,
    SellOutAnalyticsService,
    SellOutService,
)

router = APIRouter(prefix="/sell-out", tags=["Sell-Out"])


# ─── Distributors Endpoints ───────────────────────────────────────────────────

@router.get("/distributors", response_model=List[DistributorResponse])
def list_distributors(
    search: Optional[str] = Query(None),
    governorate: Optional[str] = Query(None),
    territory_id: Optional[uuid.UUID] = Query(None),
    is_active: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, _ = DistributorService.list_distributors(
        db, search=search, governorate=governorate, territory_id=territory_id,
        is_active=is_active, page=page, page_size=page_size,
    )
    return items


@router.post("/distributors", response_model=DistributorResponse, status_code=status.HTTP_201_CREATED)
def create_distributor(
    payload: DistributorCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return DistributorService.create_distributor(db, payload, current_user)


@router.get("/distributors/{distributor_id}", response_model=DistributorResponse)
def get_distributor(
    distributor_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return DistributorService.get_distributor(db, distributor_id)


@router.put("/distributors/{distributor_id}", response_model=DistributorResponse)
def update_distributor(
    distributor_id: uuid.UUID,
    payload: DistributorUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return DistributorService.update_distributor(db, distributor_id, payload, current_user)


@router.get("/distributors/{distributor_id}/warehouses", response_model=List[DistributorWarehouseResponse])
def list_distributor_warehouses(
    distributor_id: uuid.UUID,
    territory_id: Optional[uuid.UUID] = Query(None),
    search: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, _ = DistributorService.list_distributor_warehouses(
        db, distributor_id=distributor_id, territory_id=territory_id,
        search=search, is_active=is_active, page=page, page_size=page_size,
    )
    return items


@router.post(
    "/distributors/{distributor_id}/warehouses",
    response_model=DistributorWarehouseResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_distributor_warehouse(
    distributor_id: uuid.UUID,
    payload: DistributorWarehouseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return DistributorService.create_distributor_warehouse(db, distributor_id, payload, current_user)


@router.get("/warehouses", response_model=List[DistributorWarehouseResponse])
def list_all_distributor_warehouses(
    distributor_id: Optional[uuid.UUID] = Query(None),
    territory_id: Optional[uuid.UUID] = Query(None),
    search: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, _ = DistributorService.list_distributor_warehouses(
        db, distributor_id=distributor_id, territory_id=territory_id,
        search=search, is_active=is_active, page=page, page_size=page_size,
    )
    return items


# ─── Transactions Endpoints ───────────────────────────────────────────────────

@router.get("/transactions", response_model=SellOutTransactionListResponse)
def list_transactions(
    distributor_id: Optional[uuid.UUID] = Query(None),
    warehouse_id: Optional[uuid.UUID] = Query(None),
    product_id: Optional[uuid.UUID] = Query(None),
    rep_id: Optional[uuid.UUID] = Query(None),
    territory_id: Optional[uuid.UUID] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    reporting_month: Optional[str] = Query(None),
    transaction_type: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = SellOutService.list_transactions(
        db, current_user,
        distributor_id=distributor_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        rep_id=rep_id,
        territory_id=territory_id,
        start_date=start_date,
        end_date=end_date,
        reporting_month=reporting_month,
        transaction_type=transaction_type,
        search=search,
        page=page,
        page_size=page_size,
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/transactions", response_model=SellOutTransactionResponse, status_code=status.HTTP_201_CREATED)
def create_transaction(
    payload: SellOutTransactionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SellOutService.create_transaction(db, payload, current_user)


@router.get("/transactions/{transaction_id}", response_model=SellOutTransactionResponse)
def get_transaction(
    transaction_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SellOutService.get_transaction(db, transaction_id, current_user)


@router.post(
    "/transactions/{transaction_id}/return",
    response_model=SellOutTransactionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_return(
    transaction_id: uuid.UUID,
    payload: SellOutReturnCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SellOutService.create_return(db, transaction_id, payload, current_user)


# ─── Analytics & Aggregation Endpoints ────────────────────────────────────────

@router.get("/analytics/summary", response_model=SellOutSummaryKPIs)
def get_summary_kpis(
    distributor_id: Optional[uuid.UUID] = Query(None),
    warehouse_id: Optional[uuid.UUID] = Query(None),
    product_id: Optional[uuid.UUID] = Query(None),
    rep_id: Optional[uuid.UUID] = Query(None),
    territory_id: Optional[uuid.UUID] = Query(None),
    reporting_month: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SellOutAnalyticsService.get_summary_kpis(
        db, current_user,
        distributor_id=distributor_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        rep_id=rep_id,
        territory_id=territory_id,
        reporting_month=reporting_month,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/analytics/by-product", response_model=List[SellOutProductBreakdownItem])
def get_breakdown_by_product(
    distributor_id: Optional[uuid.UUID] = Query(None),
    warehouse_id: Optional[uuid.UUID] = Query(None),
    reporting_month: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SellOutAnalyticsService.breakdown_by_product(
        db, current_user,
        distributor_id=distributor_id,
        warehouse_id=warehouse_id,
        reporting_month=reporting_month,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/analytics/by-distributor", response_model=List[SellOutDistributorBreakdownItem])
def get_breakdown_by_distributor(
    reporting_month: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SellOutAnalyticsService.breakdown_by_distributor(
        db, current_user,
        reporting_month=reporting_month,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/analytics/by-warehouse", response_model=List[SellOutWarehouseBreakdownItem])
def get_breakdown_by_warehouse(
    distributor_id: Optional[uuid.UUID] = Query(None),
    reporting_month: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SellOutAnalyticsService.breakdown_by_warehouse(
        db, current_user,
        distributor_id=distributor_id,
        reporting_month=reporting_month,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/analytics/by-rep", response_model=List[SellOutRepBreakdownItem])
def get_breakdown_by_rep(
    reporting_month: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SellOutAnalyticsService.breakdown_by_rep(
        db, current_user,
        reporting_month=reporting_month,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/analytics/by-territory", response_model=List[SellOutTerritoryBreakdownItem])
def get_breakdown_by_territory(
    reporting_month: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SellOutAnalyticsService.breakdown_by_territory(
        db, current_user,
        reporting_month=reporting_month,
        start_date=start_date,
        end_date=end_date,
    )
