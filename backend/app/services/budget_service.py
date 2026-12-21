from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.models.budget import Budget, BudgetAllocation, BudgetExpense
from app.models.territory import UserTerritoryAssignment
from app.models.user import User
from app.schemas.budget import (
    BudgetAllocationLogResponse,
    BudgetCreate,
    BudgetExpenseCreate,
    BudgetExpenseResponse,
    BudgetOverviewResponse,
    BudgetReallocateRequest,
    BudgetResponse,
    BudgetSummaryResponse,
    BudgetUpdate,
)
from app.services.audit_service import log_action


class BudgetService:
    @staticmethod
    def _assert_manage_permission(
        db: Session,
        actor: User,
        scope_type: str,
        scope_id: Optional[str],
    ) -> None:
        from app.services.org_scope import get_scoped_flm_ids, is_rep_in_scope

        if actor.role == "admin":
            return
        if actor.role in ("business_unit_manager", "first_line_manager"):
            if scope_type == "rep" and scope_id:
                try:
                    target_uuid = uuid.UUID(scope_id)
                except ValueError:
                    raise HTTPException(status_code=422, detail="Invalid employee scope_id UUID.")
                in_rep_scope = is_rep_in_scope(db, actor, target_uuid, include_inactive=False)
                in_flm_scope = False
                if actor.role == "business_unit_manager":
                    flm_ids = get_scoped_flm_ids(db, actor, include_inactive=False) or set()
                    in_flm_scope = target_uuid in flm_ids
                if not (in_rep_scope or in_flm_scope):
                    raise HTTPException(
                        status_code=403,
                        detail="Cannot allocate budget to an employee outside your organizational scope.",
                    )
                return
            raise HTTPException(
                status_code=403,
                detail="Managers can only allocate budgets to employees within their scope and cannot modify higher-level budgets.",
            )
        raise HTTPException(status_code=403, detail="Only Admins and authorized Managers can create or edit budgets.")

    @staticmethod
    def _validate_and_resolve_parent_budget(
        db: Session,
        actor: User,
        scope_type: str,
        period_start: date,
        period_end: date,
        amount_allocated: Decimal,
        parent_budget_id: Optional[uuid.UUID] = None,
        exclude_budget_id: Optional[uuid.UUID] = None,
    ) -> Optional[uuid.UUID]:
        if actor.role not in ("business_unit_manager", "first_line_manager") or scope_type != "rep":
            return parent_budget_id

        parent: Optional[Budget] = None
        if actor.role == "business_unit_manager":
            if parent_budget_id is not None:
                parent = db.query(Budget).filter(Budget.id == parent_budget_id).with_for_update().first()
                if not parent:
                    raise HTTPException(status_code=404, detail="Parent BUM budget not found.")
            else:
                parent = (
                    db.query(Budget)
                    .filter(
                        Budget.scope_type == "bum",
                        Budget.scope_id == str(actor.id),
                        Budget.status == "active",
                        Budget.period_start <= period_start,
                        Budget.period_end >= period_end,
                    )
                    .order_by(Budget.amount_allocated.desc())
                    .with_for_update()
                    .first()
                )
                if not parent:
                    raise HTTPException(
                        status_code=400,
                        detail="No active BUM budget covers this period to distribute from.",
                    )

            if parent.scope_type != "bum" or parent.scope_id != str(actor.id):
                raise HTTPException(status_code=403, detail="Parent budget does not belong to your BUM scope.")
        else:
            # First Line Manager: may only allocate from a budget explicitly assigned to their management scope
            flm_terr_ids = {
                str(r[0])
                for r in db.query(UserTerritoryAssignment.territory_id)
                .filter(UserTerritoryAssignment.user_id == actor.id, UserTerritoryAssignment.is_active.is_(True))
                .all()
            }
            if parent_budget_id is not None:
                parent = db.query(Budget).filter(Budget.id == parent_budget_id).first()
                if not parent:
                    raise HTTPException(status_code=404, detail="Parent manager budget not found.")
                is_flm_owned = (parent.scope_type == "rep" and parent.scope_id == str(actor.id)) or (
                    parent.scope_type == "territory" and parent.scope_id in flm_terr_ids
                )
                if not is_flm_owned:
                    raise HTTPException(
                        status_code=403,
                        detail="Parent budget is not explicitly assigned to your management scope.",
                    )
            else:
                from sqlalchemy import or_

                scope_filters = [(Budget.scope_type == "rep") & (Budget.scope_id == str(actor.id))]
                if flm_terr_ids:
                    scope_filters.append((Budget.scope_type == "territory") & (Budget.scope_id.in_(flm_terr_ids)))
                parent = (
                    db.query(Budget)
                    .filter(
                        or_(*scope_filters),
                        Budget.status == "active",
                        Budget.period_start <= period_start,
                        Budget.period_end >= period_end,
                    )
                    .order_by(Budget.amount_allocated.desc())
                    .first()
                )
                if not parent:
                    raise HTTPException(
                        status_code=400,
                        detail="No active budget is explicitly assigned to your management scope to distribute from.",
                    )

        if parent.status != "active":
            raise HTTPException(status_code=400, detail="Parent budget must be active to distribute from.")

        existing_children_q = db.query(func.coalesce(func.sum(Budget.amount_allocated), 0)).filter(
            Budget.parent_budget_id == parent.id,
            Budget.status != "closed",
        )
        if exclude_budget_id is not None:
            existing_children_q = existing_children_q.filter(Budget.id != exclude_budget_id)
        already_allocated = Decimal(str(existing_children_q.scalar() or 0))
        parent_spent = BudgetService._spent_map(db, [parent.id]).get(parent.id, Decimal("0.00"))
        if already_allocated + parent_spent + amount_allocated > Decimal(str(parent.amount_allocated)):
            available = max(Decimal("0.00"), Decimal(str(parent.amount_allocated)) - already_allocated - parent_spent)
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Allocation ({amount_allocated}) exceeds available unallocated budget ({available}). "
                    f"Parent budget: {parent.amount_allocated}, already allocated: {already_allocated}, spent: {parent_spent}."
                ),
            )
        return parent.id

    @staticmethod
    def _is_budget_visible(db: Session, b: Budget, actor: User) -> bool:
        from app.services.org_scope import get_scoped_rep_ids

        if actor.role == "admin":
            return True
        if b.scope_type == "company":
            return True
        if b.scope_type == "bum":
            return actor.role == "business_unit_manager" and b.scope_id == str(actor.id)
        if b.scope_type == "rep":
            if b.scope_id == str(actor.id):
                return True
            if actor.role == "business_unit_manager":
                from app.services.org_scope import get_scoped_flm_ids
                flm_ids = {str(f) for f in (get_scoped_flm_ids(db, actor, include_inactive=True) or set())}
                if b.scope_id in flm_ids:
                    return True
            scoped = get_scoped_rep_ids(db, actor, include_inactive=True)
            if scoped is not None:
                return b.scope_id in {str(r) for r in scoped}
            return False
        if b.scope_type == "territory":
            if actor.role in ("business_unit_manager", "first_line_manager"):
                return True
            terr_ids = {
                str(r[0])
                for r in db.query(UserTerritoryAssignment.territory_id)
                .filter(UserTerritoryAssignment.user_id == actor.id, UserTerritoryAssignment.is_active.is_(True))
                .all()
            }
            return b.scope_id in terr_ids
        return False

    @staticmethod
    def _check_overlap(
        db: Session,
        scope_type: str,
        scope_id: Optional[str],
        category: str,
        period_start: date,
        period_end: date,
        exclude_id: Optional[uuid.UUID] = None,
    ) -> None:
        q = db.query(Budget).filter(
            Budget.status == "active",
            Budget.scope_type == scope_type,
            func.lower(Budget.category) == category.strip().lower(),
            Budget.period_start <= period_end,
            Budget.period_end >= period_start,
        )
        if scope_id is None:
            q = q.filter(Budget.scope_id.is_(None))
        else:
            q = q.filter(Budget.scope_id == scope_id)
        if exclude_id:
            q = q.filter(Budget.id != exclude_id)
        if q.first():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active overlapping budget already exists for this scope and category.",
            )

    @staticmethod
    def _spent_map(db: Session, budget_ids: List[uuid.UUID]) -> Dict[uuid.UUID, Decimal]:
        if not budget_ids:
            return {}
        rows = (
            db.query(BudgetExpense.budget_id, func.coalesce(func.sum(BudgetExpense.amount), Decimal("0.00")))
            .filter(BudgetExpense.budget_id.in_(budget_ids), BudgetExpense.status == "posted")
            .group_by(BudgetExpense.budget_id)
            .all()
        )
        return {bid: Decimal(str(tot)).quantize(Decimal("0.01")) for bid, tot in rows}

    @staticmethod
    def _to_response(
        b: Budget,
        spent: Decimal,
        child_allocated: Decimal = Decimal("0.00"),
        scope_name: Optional[str] = None,
    ) -> BudgetResponse:
        alloc = Decimal(str(b.amount_allocated)).quantize(Decimal("0.01"))
        child_alloc = Decimal(str(child_allocated)).quantize(Decimal("0.01"))
        unallocated = max(Decimal("0.00"), (alloc - child_alloc - spent).quantize(Decimal("0.01")))
        rem = (alloc - spent).quantize(Decimal("0.01"))
        pct = ((spent / alloc) * Decimal("100")).quantize(Decimal("0.01")) if alloc > 0 else Decimal("0.00")
        return BudgetResponse(
            id=b.id,
            name=b.name,
            period_start=b.period_start,
            period_end=b.period_end,
            scope_type=b.scope_type,
            scope_id=b.scope_id,
            scope_name=scope_name or b.scope_id,
            category=b.category,
            amount_allocated=alloc,
            allocated_to_children=child_alloc,
            unallocated_amount=unallocated,
            spent_amount=spent,
            remaining_amount=rem,
            pct_used=pct,
            currency=b.currency,
            status=b.status,
            notes=getattr(b, "notes", None),
            parent_budget_id=getattr(b, "parent_budget_id", None),
            created_at=b.created_at,
            updated_at=b.updated_at,
        )

    @staticmethod
    def create_budget(db: Session, payload: BudgetCreate, actor: User, ip: Optional[str] = None) -> BudgetResponse:
        BudgetService._assert_manage_permission(db, actor, payload.scope_type, payload.scope_id)
        if payload.scope_type == "bum":
            try:
                bum_uuid = uuid.UUID((payload.scope_id or "").strip())
            except ValueError:
                raise HTTPException(status_code=422, detail="scope_id must be a valid BUM user UUID.")
            bum_user = db.query(User).filter(User.id == bum_uuid, User.role == "business_unit_manager", User.is_active.is_(True)).first()
            if not bum_user:
                raise HTTPException(status_code=400, detail="Selected Business Unit Manager must be an active BUM.")
        alloc_amount = Decimal(str(payload.amount_allocated)).quantize(Decimal("0.01"))
        resolved_parent_id = BudgetService._validate_and_resolve_parent_budget(
            db=db,
            actor=actor,
            scope_type=payload.scope_type,
            period_start=payload.period_start,
            period_end=payload.period_end,
            amount_allocated=alloc_amount,
            parent_budget_id=getattr(payload, "parent_budget_id", None),
        )
        if payload.status == "active":
            BudgetService._check_overlap(
                db, payload.scope_type, payload.scope_id, payload.category, payload.period_start, payload.period_end
            )
        b = Budget(
            name=payload.name.strip(),
            period_start=payload.period_start,
            period_end=payload.period_end,
            scope_type=payload.scope_type,
            scope_id=payload.scope_id.strip() if payload.scope_id else None,
            category=payload.category.strip(),
            amount_allocated=alloc_amount,
            currency=payload.currency.strip().upper(),
            status=payload.status,
            notes=payload.notes.strip() if getattr(payload, "notes", None) else None,
            parent_budget_id=resolved_parent_id,
            created_by_id=actor.id,
            updated_by_id=actor.id,
        )
        db.add(b)
        db.flush()
        if resolved_parent_id is not None:
            rec_uid = None
            if b.scope_type == "rep" and b.scope_id:
                try:
                    rec_uid = uuid.UUID(b.scope_id)
                except ValueError:
                    rec_uid = None
            db.add(
                BudgetAllocation(
                    action_type="allocate",
                    source_budget_id=resolved_parent_id,
                    target_budget_id=b.id,
                    source_user_id=actor.id,
                    recipient_user_id=rec_uid,
                    amount=alloc_amount,
                    notes=b.notes,
                    actor_id=actor.id,
                )
            )
        log_action(
            db=db,
            action="budget_created",
            actor_id=actor.id,
            target_type="budget",
            target_id=str(b.id),
            new_value={
                "name": b.name,
                "scope_type": b.scope_type,
                "category": b.category,
                "amount_allocated": str(b.amount_allocated),
                "notes": b.notes,
                "parent_budget_id": str(b.parent_budget_id) if b.parent_budget_id else None,
            },
            ip_address=ip,
        )
        db.commit()
        db.refresh(b)
        return BudgetService._to_response(b, Decimal("0.00"))

    @staticmethod
    def update_budget(db: Session, budget_id: uuid.UUID, payload: BudgetUpdate, actor: User, ip: Optional[str] = None) -> BudgetResponse:
        b = db.query(Budget).filter(Budget.id == budget_id).first()
        if not b:
            raise HTTPException(status_code=404, detail="Budget not found.")
        BudgetService._assert_manage_permission(db, actor, b.scope_type, b.scope_id)

        new_start = payload.period_start or b.period_start
        new_end = payload.period_end or b.period_end
        if new_end < new_start:
            raise HTTPException(status_code=422, detail="period_end must be on or after period_start.")
        new_cat = payload.category.strip() if payload.category else b.category
        new_status = payload.status or b.status
        new_alloc = (
            Decimal(str(payload.amount_allocated)).quantize(Decimal("0.01"))
            if payload.amount_allocated is not None
            else Decimal(str(b.amount_allocated)).quantize(Decimal("0.01"))
        )
        if b.parent_budget_id or (actor.role in ("business_unit_manager", "first_line_manager") and b.scope_type == "rep"):
            BudgetService._validate_and_resolve_parent_budget(
                db=db,
                actor=actor,
                scope_type=b.scope_type,
                period_start=new_start,
                period_end=new_end,
                amount_allocated=new_alloc,
                parent_budget_id=b.parent_budget_id,
                exclude_budget_id=b.id,
            )
        if new_status == "active":
            BudgetService._check_overlap(db, b.scope_type, b.scope_id, new_cat, new_start, new_end, exclude_id=b.id)

        old_snap = {"amount_allocated": str(b.amount_allocated), "status": b.status, "notes": b.notes}
        if payload.name is not None:
            b.name = payload.name.strip()
        b.period_start = new_start
        b.period_end = new_end
        b.category = new_cat
        if payload.amount_allocated is not None:
            b.amount_allocated = new_alloc
        if getattr(payload, "notes", None) is not None:
            b.notes = payload.notes.strip() if payload.notes else None
        b.status = new_status
        b.updated_by_id = actor.id

        log_action(
            db=db,
            action="budget_updated",
            actor_id=actor.id,
            target_type="budget",
            target_id=str(b.id),
            old_value=old_snap,
            new_value={"amount_allocated": str(b.amount_allocated), "status": b.status, "notes": b.notes},
            ip_address=ip,
        )
        db.commit()
        db.refresh(b)
        spent = BudgetService._spent_map(db, [b.id]).get(b.id, Decimal("0.00"))
        return BudgetService._to_response(b, spent)

    @staticmethod
    def list_budgets(db: Session, actor: User, status_filter: Optional[str] = None, page: int = 1, page_size: int = 50) -> Tuple[List[BudgetResponse], int]:
        q = db.query(Budget)
        if status_filter:
            q = q.filter(Budget.status == status_filter)
        all_rows = q.order_by(Budget.period_start.desc(), Budget.created_at.desc()).all()
        visible = [b for b in all_rows if BudgetService._is_budget_visible(db, b, actor)]
        total = len(visible)
        page_rows = visible[(page - 1) * page_size : page * page_size]
        s_map = BudgetService._spent_map(db, [b.id for b in page_rows])
        return [BudgetService._to_response(b, s_map.get(b.id, Decimal("0.00"))) for b in page_rows], total

    @staticmethod
    def get_budget(db: Session, budget_id: uuid.UUID, actor: User) -> BudgetResponse:
        b = db.query(Budget).filter(Budget.id == budget_id).first()
        if not b:
            raise HTTPException(status_code=404, detail="Budget not found.")
        if not BudgetService._is_budget_visible(db, b, actor):
            raise HTTPException(status_code=403, detail="Access denied: budget outside your scope.")
        spent = BudgetService._spent_map(db, [b.id]).get(b.id, Decimal("0.00"))
        return BudgetService._to_response(b, spent)

    @staticmethod
    def get_summary(db: Session, budget_id: uuid.UUID, actor: User) -> BudgetSummaryResponse:
        b = BudgetService.get_budget(db, budget_id, actor)
        return BudgetSummaryResponse(
            budget_id=b.id,
            name=b.name,
            scope_type=b.scope_type,
            scope_id=b.scope_id,
            category=b.category,
            currency=b.currency,
            status=b.status,
            allocated=b.amount_allocated,
            spent=b.spent_amount,
            remaining=b.remaining_amount,
            pct_used=b.pct_used,
        )

    @staticmethod
    def get_overview(db: Session, actor: User) -> BudgetOverviewResponse:
        budgets, _ = BudgetService.list_budgets(db, actor, page=1, page_size=200)
        b_ids = [b.id for b in budgets]
        b_id_set = set(b_ids)

        # Compute child allocations per parent budget
        child_alloc_map: Dict[uuid.UUID, Decimal] = {}
        if b_ids:
            child_rows = (
                db.query(Budget.parent_budget_id, func.coalesce(func.sum(Budget.amount_allocated), Decimal("0.00")))
                .filter(Budget.parent_budget_id.in_(b_ids), Budget.status != "closed")
                .group_by(Budget.parent_budget_id)
                .all()
            )
            for pid, tot in child_rows:
                if pid:
                    child_alloc_map[pid] = Decimal(str(tot)).quantize(Decimal("0.01"))

        # Resolve user names for rep- and bum-scoped budgets
        rep_uids = []
        for b in budgets:
            if b.scope_type in ("rep", "bum") and b.scope_id:
                try:
                    rep_uids.append(uuid.UUID(b.scope_id))
                except ValueError:
                    pass
        user_name_map: Dict[str, str] = {}
        if rep_uids:
            for uid, fname in db.query(User.id, User.full_name).filter(User.id.in_(rep_uids)).all():
                user_name_map[str(uid)] = fname

        enriched_budgets: List[BudgetResponse] = []
        for b in budgets:
            c_alloc = child_alloc_map.get(b.id, Decimal("0.00"))
            unalloc = max(Decimal("0.00"), (b.amount_allocated - c_alloc - b.spent_amount).quantize(Decimal("0.01")))
            sname = user_name_map.get(b.scope_id or "", b.scope_id) if b.scope_type in ("rep", "bum") else b.scope_id
            b_copy = b.model_copy(
                update={
                    "allocated_to_children": c_alloc,
                    "unallocated_amount": unalloc,
                    "scope_name": sname,
                }
            )
            enriched_budgets.append(b_copy)

        # Avoid double-counting parent + child budgets in overview totals:
        root_budgets = [b for b in enriched_budgets if not b.parent_budget_id or b.parent_budget_id not in b_id_set]
        child_budgets = [b for b in enriched_budgets if b.parent_budget_id and b.parent_budget_id in b_id_set]

        tot_assigned = sum((b.amount_allocated for b in root_budgets), Decimal("0.00"))
        tot_team_alloc = sum((b.amount_allocated for b in child_budgets), Decimal("0.00"))
        tot_unalloc = sum((b.unallocated_amount for b in root_budgets), Decimal("0.00"))
        tot_spent = sum((b.spent_amount for b in enriched_budgets), Decimal("0.00"))
        tot_rem = max(Decimal("0.00"), (tot_assigned - tot_spent).quantize(Decimal("0.01")))
        pct = ((tot_spent / tot_assigned) * Decimal("100")).quantize(Decimal("0.01")) if tot_assigned > 0 else Decimal("0.00")

        exp_rows = (
            db.query(BudgetExpense)
            .options(joinedload(BudgetExpense.budget), joinedload(BudgetExpense.created_by))
            .filter(BudgetExpense.budget_id.in_(b_ids))
            .order_by(BudgetExpense.created_at.desc())
            .limit(100)
            .all()
            if b_ids
            else []
        )
        alloc_rows = (
            db.query(BudgetAllocation)
            .options(
                joinedload(BudgetAllocation.source_budget),
                joinedload(BudgetAllocation.target_budget),
                joinedload(BudgetAllocation.source_user),
                joinedload(BudgetAllocation.recipient_user),
                joinedload(BudgetAllocation.actor),
            )
            .filter(
                (BudgetAllocation.source_budget_id.in_(b_ids)) | (BudgetAllocation.target_budget_id.in_(b_ids))
            )
            .order_by(BudgetAllocation.created_at.desc())
            .limit(100)
            .all()
            if b_ids
            else []
        )
        return BudgetOverviewResponse(
            total_allocated=tot_assigned,
            total_assigned=tot_assigned,
            total_allocated_to_team=tot_team_alloc,
            unallocated_amount=tot_unalloc,
            total_spent=tot_spent,
            total_remaining=tot_rem,
            pct_used=pct,
            active_budgets_count=sum(1 for b in enriched_budgets if b.status == "active"),
            budgets=enriched_budgets,
            recent_expenses=[
                BudgetExpenseResponse(
                    id=e.id,
                    budget_id=e.budget_id,
                    budget_name=e.budget.name if e.budget else None,
                    amount=e.amount,
                    expense_date=e.expense_date,
                    category=e.category,
                    description=e.description,
                    reference_type=e.reference_type,
                    reference_id=e.reference_id,
                    created_by_id=e.created_by_id,
                    created_by_name=e.created_by.full_name if e.created_by else None,
                    status=e.status,
                    void_reason=e.void_reason,
                    voided_by_id=e.voided_by_id,
                    voided_at=e.voided_at,
                    created_at=e.created_at,
                )
                for e in exp_rows
            ],
            allocations_history=[
                BudgetAllocationLogResponse(
                    id=a.id,
                    action_type=a.action_type,
                    source_budget_id=a.source_budget_id,
                    source_budget_name=a.source_budget.name if a.source_budget else None,
                    target_budget_id=a.target_budget_id,
                    target_budget_name=a.target_budget.name if a.target_budget else None,
                    source_user_id=a.source_user_id,
                    source_user_name=a.source_user.full_name if a.source_user else None,
                    recipient_user_id=a.recipient_user_id,
                    recipient_user_name=a.recipient_user.full_name if a.recipient_user else None,
                    amount=a.amount,
                    notes=a.notes,
                    actor_id=a.actor_id,
                    actor_name=a.actor.full_name if a.actor else None,
                    created_at=a.created_at,
                )
                for a in alloc_rows
            ],
        )

    @staticmethod
    def reallocate_budget(
        db: Session,
        payload: BudgetReallocateRequest,
        actor: User,
        ip: Optional[str] = None,
    ) -> BudgetAllocationLogResponse:
        from app.services.org_scope import get_scoped_flm_ids, is_rep_in_scope

        if actor.role not in ("admin", "business_unit_manager", "first_line_manager"):
            raise HTTPException(status_code=403, detail="Only Admins and authorized Managers can reallocate budgets.")

        # Validate recipient is active and in actor's hierarchy
        recipient = db.query(User).filter(User.id == payload.recipient_user_id, User.is_active.is_(True)).first()
        if not recipient:
            raise HTTPException(status_code=404, detail="Recipient employee not found or inactive.")

        if actor.role != "admin":
            in_rep = is_rep_in_scope(db, actor, recipient.id, include_inactive=False)
            in_flm = False
            if actor.role == "business_unit_manager":
                flm_ids = get_scoped_flm_ids(db, actor, include_inactive=False) or set()
                in_flm = recipient.id in flm_ids
            if not (in_rep or in_flm):
                raise HTTPException(status_code=403, detail="Recipient employee is outside your authorized hierarchy.")

        # Lock source budget with FOR UPDATE
        source_b = db.query(Budget).filter(Budget.id == payload.source_budget_id).with_for_update().first()
        if not source_b:
            raise HTTPException(status_code=404, detail="Source budget not found.")
        if source_b.status != "active":
            raise HTTPException(status_code=400, detail="Source budget must be active to reallocate from.")
        if not BudgetService._is_budget_visible(db, source_b, actor):
            raise HTTPException(status_code=403, detail="Source budget is outside your authorized scope.")
        if actor.role != "admin" and source_b.scope_type != "rep":
            raise HTTPException(status_code=403, detail="Managers can only reallocate between employee budgets in their scope.")
        if source_b.scope_type == "rep" and source_b.scope_id == str(recipient.id):
            raise HTTPException(status_code=400, detail="Source and recipient employee must be different.")

        source_spent = BudgetService._spent_map(db, [source_b.id]).get(source_b.id, Decimal("0.00"))
        child_alloc = Decimal(
            str(
                db.query(func.coalesce(func.sum(Budget.amount_allocated), Decimal("0.00")))
                .filter(Budget.parent_budget_id == source_b.id, Budget.status != "closed")
                .scalar()
                or 0
            )
        ).quantize(Decimal("0.01"))
        source_available = max(
            Decimal("0.00"),
            (Decimal(str(source_b.amount_allocated)) - source_spent - child_alloc).quantize(Decimal("0.01")),
        )
        amt = Decimal(str(payload.amount)).quantize(Decimal("0.01"))

        if amt > source_available:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Cannot reallocate {amt}. Only {source_available} is unspent and available "
                    f"(allocated: {source_b.amount_allocated}, already spent: {source_spent})."
                ),
            )

        # Find or create recipient budget under the same parent_budget_id & category
        rec_q = db.query(Budget).filter(
            Budget.scope_type == "rep",
            Budget.scope_id == str(recipient.id),
            Budget.status == "active",
            func.lower(Budget.category) == source_b.category.lower(),
            Budget.period_start <= source_b.period_end,
            Budget.period_end >= source_b.period_start,
        )
        if source_b.parent_budget_id is not None:
            rec_q = rec_q.filter(Budget.parent_budget_id == source_b.parent_budget_id)
        target_b = rec_q.with_for_update().first()

        source_b.amount_allocated = (Decimal(str(source_b.amount_allocated)) - amt).quantize(Decimal("0.01"))
        source_b.updated_by_id = actor.id

        if target_b:
            target_b.amount_allocated = (Decimal(str(target_b.amount_allocated)) + amt).quantize(Decimal("0.01"))
            target_b.updated_by_id = actor.id
        else:
            target_b = Budget(
                name=f"{source_b.category} — {recipient.full_name}",
                period_start=source_b.period_start,
                period_end=source_b.period_end,
                scope_type="rep",
                scope_id=str(recipient.id),
                parent_budget_id=source_b.parent_budget_id,
                category=source_b.category,
                amount_allocated=amt,
                currency=source_b.currency,
                notes=payload.notes,
                status="active",
                created_by_id=actor.id,
                updated_by_id=actor.id,
            )
            db.add(target_b)
            db.flush()

        source_uid = None
        if source_b.scope_type == "rep" and source_b.scope_id:
            try:
                source_uid = uuid.UUID(source_b.scope_id)
            except ValueError:
                source_uid = None

        alloc_log = BudgetAllocation(
            action_type="reallocate",
            source_budget_id=source_b.id,
            target_budget_id=target_b.id,
            source_user_id=source_uid,
            recipient_user_id=recipient.id,
            amount=amt,
            notes=payload.notes,
            actor_id=actor.id,
        )
        db.add(alloc_log)
        db.flush()

        log_action(
            db=db,
            action="budget_reallocated",
            actor_id=actor.id,
            target_type="budget",
            target_id=str(target_b.id),
            old_value={"source_budget_id": str(source_b.id), "source_available_before": str(source_available)},
            new_value={
                "source_budget_id": str(source_b.id),
                "target_budget_id": str(target_b.id),
                "recipient_user_id": str(recipient.id),
                "amount": str(amt),
                "source_remaining_after": str(source_available - amt),
            },
            ip_address=ip,
        )
        db.commit()
        db.refresh(alloc_log)

        source_user = db.get(User, source_uid) if source_uid else None
        return BudgetAllocationLogResponse(
            id=alloc_log.id,
            action_type=alloc_log.action_type,
            source_budget_id=alloc_log.source_budget_id,
            source_budget_name=source_b.name,
            target_budget_id=alloc_log.target_budget_id,
            target_budget_name=target_b.name,
            source_user_id=alloc_log.source_user_id,
            source_user_name=source_user.full_name if source_user else None,
            recipient_user_id=alloc_log.recipient_user_id,
            recipient_user_name=recipient.full_name,
            amount=alloc_log.amount,
            notes=alloc_log.notes,
            actor_id=alloc_log.actor_id,
            actor_name=actor.full_name,
            created_at=alloc_log.created_at,
        )

    @staticmethod
    def record_expense(
        db: Session, budget_id: uuid.UUID, payload: BudgetExpenseCreate, actor: User, ip: Optional[str] = None
    ) -> BudgetExpenseResponse:
        # Row-level lock on Budget to prevent concurrent overspend race conditions
        b = db.query(Budget).filter(Budget.id == budget_id).with_for_update().first()
        if not b:
            raise HTTPException(status_code=404, detail="Budget not found.")
        if not BudgetService._is_budget_visible(db, b, actor):
            raise HTTPException(status_code=403, detail="Access denied: budget outside your scope.")
        if b.status != "active":
            raise HTTPException(status_code=400, detail="Expenses can only be recorded against an active budget.")
        if payload.expense_date < b.period_start or payload.expense_date > b.period_end:
            raise HTTPException(
                status_code=400,
                detail=f"Expense date ({payload.expense_date}) must be within the budget period ({b.period_start} to {b.period_end}).",
            )

        spent = BudgetService._spent_map(db, [b.id]).get(b.id, Decimal("0.00"))
        remaining = (Decimal(str(b.amount_allocated)) - spent).quantize(Decimal("0.01"))
        amt = Decimal(str(payload.amount)).quantize(Decimal("0.01"))

        is_override = False
        if amt > remaining:
            if not payload.admin_override:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Expense amount ({amt}) exceeds remaining budget balance ({remaining}).",
                )
            if actor.role != "admin":
                raise HTTPException(status_code=403, detail="Only Admin can override a budget limit.")
            if not payload.override_reason or len(payload.override_reason.strip()) < 3:
                raise HTTPException(status_code=422, detail="override_reason is required when admin_override is true.")
            is_override = True

        exp = BudgetExpense(
            budget_id=b.id,
            amount=amt,
            expense_date=payload.expense_date,
            category=payload.category.strip(),
            description=payload.description.strip(),
            reference_type=payload.reference_type,
            reference_id=payload.reference_id,
            created_by_id=actor.id,
            status="posted",
        )
        db.add(exp)
        db.flush()

        log_action(
            db=db,
            action="budget_expense_override" if is_override else "budget_expense_posted",
            actor_id=actor.id,
            target_type="budget_expense",
            target_id=str(exp.id),
            new_value={
                "budget_id": str(b.id),
                "amount": str(amt),
                "remaining_before": str(remaining),
                "override_reason": payload.override_reason.strip() if is_override else None,
            },
            ip_address=ip,
        )
        db.commit()
        db.refresh(exp)
        return BudgetExpenseResponse(
            id=exp.id,
            budget_id=exp.budget_id,
            budget_name=b.name,
            amount=exp.amount,
            expense_date=exp.expense_date,
            category=exp.category,
            description=exp.description,
            reference_type=exp.reference_type,
            reference_id=exp.reference_id,
            created_by_id=exp.created_by_id,
            created_by_name=actor.full_name,
            status=exp.status,
            void_reason=exp.void_reason,
            voided_by_id=exp.voided_by_id,
            voided_at=exp.voided_at,
            created_at=exp.created_at,
        )

    @staticmethod
    def void_expense(db: Session, expense_id: uuid.UUID, reason: str, actor: User, ip: Optional[str] = None) -> BudgetExpenseResponse:
        exp = db.query(BudgetExpense).options(joinedload(BudgetExpense.budget), joinedload(BudgetExpense.created_by)).filter(BudgetExpense.id == expense_id).first()
        if not exp:
            raise HTTPException(status_code=404, detail="Budget expense not found.")
        if not BudgetService._is_budget_visible(db, exp.budget, actor):
            raise HTTPException(status_code=403, detail="Access denied: expense outside your scope.")
        if actor.role == "rep" and exp.created_by_id != actor.id:
            raise HTTPException(status_code=403, detail="Representatives can only void their own expenses.")
        if exp.status == "voided":
            raise HTTPException(status_code=400, detail="Expense is already voided.")
        if not reason or len(reason.strip()) < 3:
            raise HTTPException(status_code=422, detail="Void reason is required.")

        exp.status = "voided"
        exp.void_reason = reason.strip()
        exp.voided_by_id = actor.id
        exp.voided_at = datetime.now(timezone.utc)
        log_action(
            db=db,
            action="budget_expense_voided",
            actor_id=actor.id,
            target_type="budget_expense",
            target_id=str(exp.id),
            old_value={"status": "posted", "amount": str(exp.amount)},
            new_value={"status": "voided", "void_reason": exp.void_reason},
            ip_address=ip,
        )
        db.commit()
        db.refresh(exp)
        return BudgetExpenseResponse(
            id=exp.id,
            budget_id=exp.budget_id,
            budget_name=exp.budget.name if exp.budget else None,
            amount=exp.amount,
            expense_date=exp.expense_date,
            category=exp.category,
            description=exp.description,
            reference_type=exp.reference_type,
            reference_id=exp.reference_id,
            created_by_id=exp.created_by_id,
            created_by_name=exp.created_by.full_name if exp.created_by else None,
            status=exp.status,
            void_reason=exp.void_reason,
            voided_by_id=exp.voided_by_id,
            voided_at=exp.voided_at,
            created_at=exp.created_at,
        )
