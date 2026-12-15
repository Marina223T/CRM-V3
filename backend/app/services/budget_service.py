from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.models.budget import Budget, BudgetExpense
from app.models.territory import UserTerritoryAssignment
from app.models.user import User
from app.schemas.budget import (
    BudgetCreate,
    BudgetExpenseCreate,
    BudgetExpenseResponse,
    BudgetOverviewResponse,
    BudgetResponse,
    BudgetSummaryResponse,
    BudgetUpdate,
)
from app.services.audit_service import log_action


class BudgetService:
    @staticmethod
    def _assert_manage_permission(actor: User, scope_type: str, scope_id: Optional[str]) -> None:
        if actor.role == "admin":
            return
        if actor.role == "business_unit_manager":
            if scope_type == "business_unit" and actor.business_unit and scope_id == actor.business_unit:
                return
            if scope_type in ("territory", "rep"):
                return
            raise HTTPException(status_code=403, detail="Business Unit Managers cannot manage company-wide or other BU budgets.")
        raise HTTPException(status_code=403, detail="Only Admins and Business Unit Managers can create or edit budgets.")

    @staticmethod
    def _is_budget_visible(db: Session, b: Budget, actor: User) -> bool:
        if actor.role == "admin":
            return True
        if b.scope_type == "company":
            return True
        if b.scope_type == "business_unit":
            return bool(actor.business_unit and b.scope_id == actor.business_unit)
        if b.scope_type == "rep":
            if b.scope_id == str(actor.id):
                return True
            if actor.role == "first_line_manager":
                sub_ids = {str(r[0]) for r in db.query(User.id).filter(User.manager_id == actor.id).all()}
                return b.scope_id in sub_ids
            if actor.role == "business_unit_manager" and actor.business_unit:
                bu_ids = {str(r[0]) for r in db.query(User.id).filter(User.business_unit == actor.business_unit).all()}
                return b.scope_id in bu_ids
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
    def _to_response(b: Budget, spent: Decimal) -> BudgetResponse:
        alloc = Decimal(str(b.amount_allocated)).quantize(Decimal("0.01"))
        rem = (alloc - spent).quantize(Decimal("0.01"))
        pct = ((spent / alloc) * Decimal("100")).quantize(Decimal("0.01")) if alloc > 0 else Decimal("0.00")
        return BudgetResponse(
            id=b.id,
            name=b.name,
            period_start=b.period_start,
            period_end=b.period_end,
            scope_type=b.scope_type,
            scope_id=b.scope_id,
            category=b.category,
            amount_allocated=alloc,
            spent_amount=spent,
            remaining_amount=rem,
            pct_used=pct,
            currency=b.currency,
            status=b.status,
            created_at=b.created_at,
            updated_at=b.updated_at,
        )

    @staticmethod
    def create_budget(db: Session, payload: BudgetCreate, actor: User, ip: Optional[str] = None) -> BudgetResponse:
        BudgetService._assert_manage_permission(actor, payload.scope_type, payload.scope_id)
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
            amount_allocated=Decimal(str(payload.amount_allocated)).quantize(Decimal("0.01")),
            currency=payload.currency.strip().upper(),
            status=payload.status,
            created_by_id=actor.id,
            updated_by_id=actor.id,
        )
        db.add(b)
        db.flush()
        log_action(
            db=db,
            action="budget_created",
            actor_id=actor.id,
            target_type="budget",
            target_id=str(b.id),
            new_value={"name": b.name, "scope_type": b.scope_type, "category": b.category, "amount_allocated": str(b.amount_allocated)},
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
        BudgetService._assert_manage_permission(actor, b.scope_type, b.scope_id)

        new_start = payload.period_start or b.period_start
        new_end = payload.period_end or b.period_end
        if new_end < new_start:
            raise HTTPException(status_code=422, detail="period_end must be on or after period_start.")
        new_cat = payload.category.strip() if payload.category else b.category
        new_status = payload.status or b.status
        if new_status == "active":
            BudgetService._check_overlap(db, b.scope_type, b.scope_id, new_cat, new_start, new_end, exclude_id=b.id)

        old_snap = {"amount_allocated": str(b.amount_allocated), "status": b.status}
        if payload.name is not None:
            b.name = payload.name.strip()
        b.period_start = new_start
        b.period_end = new_end
        b.category = new_cat
        if payload.amount_allocated is not None:
            b.amount_allocated = Decimal(str(payload.amount_allocated)).quantize(Decimal("0.01"))
        b.status = new_status
        b.updated_by_id = actor.id

        log_action(
            db=db,
            action="budget_updated",
            actor_id=actor.id,
            target_type="budget",
            target_id=str(b.id),
            old_value=old_snap,
            new_value={"amount_allocated": str(b.amount_allocated), "status": b.status},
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
        tot_alloc = sum((b.amount_allocated for b in budgets), Decimal("0.00"))
        tot_spent = sum((b.spent_amount for b in budgets), Decimal("0.00"))
        tot_rem = (tot_alloc - tot_spent).quantize(Decimal("0.01"))
        pct = ((tot_spent / tot_alloc) * Decimal("100")).quantize(Decimal("0.01")) if tot_alloc > 0 else Decimal("0.00")
        b_ids = [b.id for b in budgets]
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
        return BudgetOverviewResponse(
            total_allocated=tot_alloc,
            total_spent=tot_spent,
            total_remaining=tot_rem,
            pct_used=pct,
            active_budgets_count=sum(1 for b in budgets if b.status == "active"),
            budgets=budgets,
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
        if b.status == "closed":
            raise HTTPException(status_code=400, detail="Cannot record expense against a closed budget.")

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
