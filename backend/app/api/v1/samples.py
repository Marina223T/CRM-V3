"""
Phase 2D — Samples & Quota API router.
All endpoints under /api/v1/samples.
"""
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.visit import (
    QuotaPolicyCreate,
    QuotaPolicyListResponse,
    QuotaPolicyResponse,
    QuotaPolicyUpdate,
    QuotaStatusResponse,
    SampleDistributeRequest,
    SampleListResponse,
    SampleReverseRequest,
    SampleTransactionResponse,
)
from app.services.visit_service import QuotaService, SampleService

router = APIRouter(prefix="/samples", tags=["Doctor Samples"])


# ─── Sample Transactions ──────────────────────────────────────────────────────

@router.get("", response_model=SampleListResponse)
def list_samples(
    hcp_id: Optional[uuid.UUID] = Query(None),
    product_id: Optional[uuid.UUID] = Query(None),
    warehouse_id: Optional[uuid.UUID] = Query(None),
    rep_id: Optional[uuid.UUID] = Query(None),
    visit_id: Optional[uuid.UUID] = Query(None),
    include_reversed: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = SampleService.list_transactions(
        db, current_user,
        hcp_id=hcp_id, product_id=product_id, warehouse_id=warehouse_id,
        rep_id=rep_id, visit_id=visit_id,
        include_reversed=include_reversed,
        page=page, page_size=page_size,
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("", response_model=SampleTransactionResponse, status_code=status.HTTP_201_CREATED)
def distribute_sample(
    payload: SampleDistributeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = SampleService.distribute(db, payload, current_user)
    db.commit()
    return result


@router.get("/{txn_id}", response_model=SampleTransactionResponse)
def get_sample_transaction(
    txn_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SampleService._enrich_txn(SampleService._load_txn(db, txn_id))


@router.post("/{txn_id}/reverse", response_model=SampleTransactionResponse)
def reverse_sample_transaction(
    txn_id: uuid.UUID,
    payload: SampleReverseRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = SampleService.reverse_transaction(db, txn_id, payload.reason, current_user)
    db.commit()
    return result


# ─── Quota Policies ───────────────────────────────────────────────────────────

@router.get("/quotas/status", response_model=QuotaStatusResponse)
def get_quota_status(
    hcp_id: uuid.UUID = Query(...),
    product_id: uuid.UUID = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return QuotaService.get_quota_status(db, hcp_id, product_id)


@router.get("/quotas/policies", response_model=QuotaPolicyListResponse)
def list_quota_policies(
    hcp_id: Optional[uuid.UUID] = Query(None),
    product_id: Optional[uuid.UUID] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.models.visit import SampleQuotaPolicy
    from sqlalchemy.orm import selectinload

    q = db.query(SampleQuotaPolicy).options(
        selectinload(SampleQuotaPolicy.hcp),
        selectinload(SampleQuotaPolicy.product),
    )
    if hcp_id:
        q = q.filter(SampleQuotaPolicy.hcp_id == hcp_id)
    if product_id:
        q = q.filter(SampleQuotaPolicy.product_id == product_id)
    policies = q.order_by(SampleQuotaPolicy.created_at.desc()).all()
    now = __import__('datetime').datetime.now(__import__('datetime').timezone.utc)
    items = []
    for p in policies:
        consumed = QuotaService.consumed_quantity(db, p, now)
        allowed = float(p.allowed_quantity)
        remaining = max(0.0, allowed - float(consumed))
        pct = int(min(100, (float(consumed) / allowed * 100))) if allowed > 0 else 0
        items.append({
            "id": str(p.id),
            "hcp_id": str(p.hcp_id),
            "hcp_name": p.hcp.full_name if p.hcp else None,
            "product_id": str(p.product_id),
            "product_name": p.product.name if p.product else None,
            "allowed_quantity": p.allowed_quantity,
            "base_unit": p.base_unit,
            "period_type": p.period_type,
            "period_start": p.period_start,
            "period_end": p.period_end,
            "status": p.status,
            "version": int(p.version),
            "notes": p.notes,
            "created_at": p.created_at,
            "updated_at": p.updated_at,
            "consumed_quantity": consumed,
            "remaining_quantity": remaining,
            "consumed_pct": pct,
        })
    return {"items": items, "total": len(items)}


@router.post("/quotas/policies", response_model=QuotaPolicyResponse, status_code=status.HTTP_201_CREATED)
def create_quota_policy(
    payload: QuotaPolicyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    policy = QuotaService.create_policy(db, payload, current_user)
    db.commit()
    db.refresh(policy)
    return {
        "id": str(policy.id),
        "hcp_id": str(policy.hcp_id),
        "hcp_name": None,
        "product_id": str(policy.product_id),
        "product_name": None,
        "allowed_quantity": policy.allowed_quantity,
        "base_unit": policy.base_unit,
        "period_type": policy.period_type,
        "period_start": policy.period_start,
        "period_end": policy.period_end,
        "status": policy.status,
        "version": int(policy.version),
        "notes": policy.notes,
        "created_at": policy.created_at,
        "updated_at": policy.updated_at,
        "consumed_quantity": 0,
        "remaining_quantity": float(policy.allowed_quantity),
        "consumed_pct": 0,
    }


@router.patch("/quotas/policies/{policy_id}", response_model=QuotaPolicyResponse)
def update_quota_policy(
    policy_id: uuid.UUID,
    payload: QuotaPolicyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    policy = QuotaService.update_policy(db, policy_id, payload, current_user)
    db.commit()
    db.refresh(policy)
    consumed = QuotaService.consumed_quantity(db, policy)
    allowed = float(policy.allowed_quantity)
    return {
        "id": str(policy.id),
        "hcp_id": str(policy.hcp_id),
        "hcp_name": None,
        "product_id": str(policy.product_id),
        "product_name": None,
        "allowed_quantity": policy.allowed_quantity,
        "base_unit": policy.base_unit,
        "period_type": policy.period_type,
        "period_start": policy.period_start,
        "period_end": policy.period_end,
        "status": policy.status,
        "version": int(policy.version),
        "notes": policy.notes,
        "created_at": policy.created_at,
        "updated_at": policy.updated_at,
        "consumed_quantity": consumed,
        "remaining_quantity": max(0.0, allowed - float(consumed)),
        "consumed_pct": int(min(100, float(consumed) / allowed * 100)) if allowed > 0 else 0,
    }
