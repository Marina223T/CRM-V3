import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.returns import (
    EligibleReturnCustomerListResponse,
    EligibleReturnProductListResponse,
    ExpiredReturnCountResponse,
    ReturnApproveCreditRequest,
    ReturnInspectRequest,
    ReturnReceiveCreate,
    ReturnRejectRequest,
    ReturnRequestCreate,
    ReturnRequestListResponse,
    ReturnRequestResponse,
    ReturnSummaryResponse,
)
from app.services.return_service import ReturnService

router = APIRouter(prefix="/returns", tags=["Physical Returns & Inspection"])


@router.get("", response_model=ReturnRequestListResponse)
def list_returns(
    status_filter: Optional[str] = Query(None, alias="status"),
    invoice_id: Optional[uuid.UUID] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = ReturnService.list_returns(
        db=db,
        current_user=current_user,
        status_filter=status_filter,
        invoice_id=invoice_id,
        search=search,
        page=page,
        page_size=page_size,
    )
    total_pages = max(1, (total + page_size - 1) // page_size)
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.post("", response_model=ReturnRequestResponse, status_code=status.HTTP_201_CREATED)
def create_return_request(
    payload: ReturnRequestCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return ReturnService.create_return_request(db=db, payload=payload, current_user=current_user, ip=ip)


@router.get("/expired-count", response_model=ExpiredReturnCountResponse)
def get_expired_returns_count(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return ReturnService.get_expired_returns_count(db=db, current_user=current_user)


@router.get("/summary", response_model=ReturnSummaryResponse)
def get_returns_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return ReturnService.get_returns_summary(db=db, current_user=current_user)


@router.get("/eligible-customers", response_model=EligibleReturnCustomerListResponse)
def get_eligible_return_customers(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return {"items": ReturnService.get_eligible_customers(db=db, current_user=current_user)}


@router.get("/eligible-products", response_model=EligibleReturnProductListResponse)
def get_eligible_return_products(
    customer_type: str = Query(..., pattern="^(distributor|hco)$"),
    customer_id: uuid.UUID = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return {
        "items": ReturnService.get_eligible_products(
            db=db,
            current_user=current_user,
            customer_type=customer_type,
            customer_id=customer_id,
        )
    }


@router.get("/{return_id}", response_model=ReturnRequestResponse)
def get_return_request(
    return_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return ReturnService.get_return(db=db, return_id=return_id, current_user=current_user)


@router.post("/{return_id}/receive", response_model=ReturnRequestResponse)
def receive_return_goods(
    return_id: uuid.UUID,
    payload: ReturnReceiveCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return ReturnService.receive_goods(db=db, return_id=return_id, payload=payload, actor=current_user, ip=ip)


@router.post("/{return_id}/inspect", response_model=ReturnRequestResponse)
def inspect_return_goods(
    return_id: uuid.UUID,
    payload: ReturnInspectRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return ReturnService.inspect_receipt_lines(db=db, return_id=return_id, payload=payload, actor=current_user, ip=ip)


@router.post("/{return_id}/approve-credit", response_model=ReturnRequestResponse)
def approve_return_credit(
    return_id: uuid.UUID,
    payload: ReturnApproveCreditRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return ReturnService.approve_financial_credit(db=db, return_id=return_id, payload=payload, actor=current_user, ip=ip)


@router.post("/{return_id}/reject", response_model=ReturnRequestResponse)
def reject_return_request(
    return_id: uuid.UUID,
    payload: ReturnRejectRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip = request.client.host if request.client else None
    return ReturnService.reject_return(db=db, return_id=return_id, payload=payload, actor=current_user, ip=ip)
