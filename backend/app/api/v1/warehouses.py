import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, require_admin
from app.models.user import User
from app.schemas.inventory import (
    WarehouseAssignUserRequest,
    WarehouseCreate,
    WarehouseDetail,
    WarehouseItem,
    WarehouseListResponse,
    WarehouseUpdate,
    WarehouseUserAssignmentItem,
)
from app.services.inventory_service import WarehouseService

router = APIRouter(prefix="/warehouses", tags=["Warehouses"])


@router.get("", response_model=WarehouseListResponse)
def list_warehouses(
    search: Optional[str] = Query(None),
    area: Optional[str] = Query(None),
    warehouse_status: Optional[str] = Query(None, alias="status"),
    active_only: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = WarehouseService.list_warehouses(
        db=db,
        current_user=current_user,
        search=search,
        area=area,
        warehouse_status=warehouse_status,
        active_only=active_only,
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


@router.post("", response_model=WarehouseItem, status_code=status.HTTP_201_CREATED)
def create_warehouse(
    data: WarehouseCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    ip = request.client.host if request.client else None
    wh = WarehouseService.create_warehouse(db=db, data=data, actor=current_user, ip=ip)
    return WarehouseService.get_warehouse_detail(db, wh.id, current_user)


@router.get("/{warehouse_id}", response_model=WarehouseDetail)
def get_warehouse(
    warehouse_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return WarehouseService.get_warehouse_detail(db, warehouse_id, current_user)


@router.patch("/{warehouse_id}", response_model=WarehouseDetail)
def update_warehouse(
    warehouse_id: uuid.UUID,
    data: WarehouseUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    ip = request.client.host if request.client else None
    WarehouseService.update_warehouse(db=db, warehouse_id=warehouse_id, data=data, actor=current_user, ip=ip)
    return WarehouseService.get_warehouse_detail(db, warehouse_id, current_user)


@router.post("/{warehouse_id}/assignments", response_model=WarehouseUserAssignmentItem)
def assign_user(
    warehouse_id: uuid.UUID,
    data: WarehouseAssignUserRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    ip = request.client.host if request.client else None
    assignment = WarehouseService.assign_user(db=db, warehouse_id=warehouse_id, data=data, actor=current_user, ip=ip)
    return {
        "id": assignment.id,
        "warehouse_id": assignment.warehouse_id,
        "user_id": assignment.user_id,
        "user_name": assignment.user.full_name if assignment.user else None,
        "user_email": assignment.user.email if assignment.user else None,
        "user_role": assignment.user.role if assignment.user else None,
        "role_in_warehouse": assignment.role_in_warehouse,
        "assigned_at": assignment.assigned_at,
    }


@router.delete("/{warehouse_id}/assignments/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def unassign_user(
    warehouse_id: uuid.UUID,
    user_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    ip = request.client.host if request.client else None
    WarehouseService.unassign_user(db=db, warehouse_id=warehouse_id, user_id=user_id, actor=current_user, ip=ip)
