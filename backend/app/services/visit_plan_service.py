from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import List, Optional, Set, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, joinedload

from app.models.hco import HCO
from app.models.hcp import HCP
from app.models.territory import UserTerritoryAssignment
from app.models.user import User
from app.models.visit_plan import VisitPlan, VisitPlanItem
from app.schemas.visit_plan import (
    VisitPlanCreate,
    VisitPlanItemCreate,
    VisitPlanItemResponse,
    VisitPlanItemUpdate,
    VisitPlanResponse,
    VisitPlanUpdate,
)
from app.services.audit_service import log_action


class VisitPlanService:
    @staticmethod
    def _visible_rep_ids(db: Session, user: User) -> Optional[Set[uuid.UUID]]:
        if user.role == "admin":
            return None
        if user.role == "business_unit_manager":
            if not user.business_unit:
                return {user.id}
            rows = db.query(User.id).filter(User.business_unit == user.business_unit).all()
            return {r[0] for r in rows} | {user.id}
        if user.role == "first_line_manager":
            rows = db.query(User.id).filter(User.manager_id == user.id).all()
            return {r[0] for r in rows} | {user.id}
        return {user.id}

    @staticmethod
    def _assert_plan_read_access(db: Session, plan: VisitPlan, user: User) -> None:
        visible = VisitPlanService._visible_rep_ids(db, user)
        if visible is not None and plan.rep_id not in visible:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied: visit plan outside your scope.")

    @staticmethod
    def _assert_can_approve(db: Session, plan: VisitPlan, user: User) -> None:
        if user.role == "admin":
            return
        if plan.rep_id == user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="A user cannot approve or reject their own visit plan.")
        if user.role == "business_unit_manager":
            rep = db.query(User).filter(User.id == plan.rep_id).first()
            if rep and user.business_unit and rep.business_unit == user.business_unit:
                return
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Visit plan outside your business unit.")
        if user.role == "first_line_manager":
            rep = db.query(User).filter(User.id == plan.rep_id).first()
            if rep and rep.manager_id == user.id:
                return
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Visit plan does not belong to your team.")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions to review visit plans.")

    @staticmethod
    def _check_period_overlap(
        db: Session,
        rep_id: uuid.UUID,
        period_start: date,
        period_end: date,
        exclude_plan_id: Optional[uuid.UUID] = None,
    ) -> None:
        q = db.query(VisitPlan).filter(
            VisitPlan.rep_id == rep_id,
            VisitPlan.status.notin_(["cancelled", "rejected"]),
            VisitPlan.period_start <= period_end,
            VisitPlan.period_end >= period_start,
        )
        if exclude_plan_id:
            q = q.filter(VisitPlan.id != exclude_plan_id)
        if q.first():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Rep already has an overlapping active/pending visit plan in this period.",
            )

    @staticmethod
    def _validate_item_territory_and_date(
        db: Session,
        plan: VisitPlan,
        hcp_id: uuid.UUID,
        hco_id: Optional[uuid.UUID],
        planned_date: date,
    ) -> Tuple[HCP, Optional[HCO]]:
        if planned_date < plan.period_start or planned_date > plan.period_end:
            raise HTTPException(status_code=422, detail="Item planned_date must fall within the plan period.")
        hcp = db.query(HCP).filter(HCP.id == hcp_id).first()
        if not hcp:
            raise HTTPException(status_code=404, detail="HCP not found.")
        hco = None
        if hco_id:
            hco = db.query(HCO).filter(HCO.id == hco_id).first()
            if not hco:
                raise HTTPException(status_code=404, detail="HCO not found.")

        # Territory scoping: check rep's assigned territories if any; otherwise assigned_rep_id
        rep_terr_ids = {
            r[0]
            for r in db.query(UserTerritoryAssignment.territory_id)
            .filter(UserTerritoryAssignment.user_id == plan.rep_id, UserTerritoryAssignment.is_active.is_(True))
            .all()
        }
        if rep_terr_ids:
            if hcp.territory_id not in rep_terr_ids and hcp.assigned_rep_id != plan.rep_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="HCP is outside the representative's assigned territory.",
                )
            if hco and hco.territory_id not in rep_terr_ids and hco.assigned_rep_id != plan.rep_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="HCO is outside the representative's assigned territory.",
                )
        else:
            if hcp.assigned_rep_id is not None and hcp.assigned_rep_id != plan.rep_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="HCP is assigned to another representative.",
                )
        return hcp, hco

    @staticmethod
    def _serialize(plan: VisitPlan) -> VisitPlanResponse:
        return VisitPlanResponse(
            id=plan.id,
            rep_id=plan.rep_id,
            rep_name=plan.rep.full_name if plan.rep else None,
            title=plan.title,
            period_start=plan.period_start,
            period_end=plan.period_end,
            status=plan.status,
            notes=plan.notes,
            submitted_at=plan.submitted_at,
            reviewed_by_id=plan.reviewed_by_id,
            reviewed_by_name=plan.reviewed_by.full_name if plan.reviewed_by else None,
            reviewed_at=plan.reviewed_at,
            rejection_reason=plan.rejection_reason,
            items=[
                VisitPlanItemResponse(
                    id=it.id,
                    plan_id=it.plan_id,
                    hcp_id=it.hcp_id,
                    hcp_name=it.hcp.full_name if it.hcp else None,
                    hco_id=it.hco_id,
                    hco_name=it.hco.name if it.hco else None,
                    planned_date=it.planned_date,
                    planned_time=it.planned_time,
                    objective=it.objective,
                    notes=it.notes,
                    status=it.status,
                    visit_id=it.visit_id,
                    created_at=it.created_at,
                    updated_at=it.updated_at,
                )
                for it in (plan.items or [])
            ],
            created_at=plan.created_at,
            updated_at=plan.updated_at,
        )

    @staticmethod
    def create_plan(db: Session, payload: VisitPlanCreate, actor: User, ip: Optional[str] = None) -> VisitPlanResponse:
        target_rep_id = payload.rep_id or actor.id
        if actor.role == "rep" and target_rep_id != actor.id:
            raise HTTPException(status_code=403, detail="Representatives can only create plans for themselves.")
        rep = db.query(User).filter(User.id == target_rep_id).first()
        if not rep:
            raise HTTPException(status_code=404, detail="Target representative not found.")

        VisitPlanService._check_period_overlap(db, target_rep_id, payload.period_start, payload.period_end)

        plan = VisitPlan(
            rep_id=target_rep_id,
            title=payload.title,
            period_start=payload.period_start,
            period_end=payload.period_end,
            status="draft",
            notes=payload.notes,
        )
        db.add(plan)
        db.flush()

        seen_hcp_date = set()
        for it in payload.items:
            key = (it.hcp_id, it.planned_date)
            if key in seen_hcp_date:
                raise HTTPException(status_code=409, detail="Duplicate HCP on the same planned_date in one plan.")
            seen_hcp_date.add(key)
            VisitPlanService._validate_item_territory_and_date(db, plan, it.hcp_id, it.hco_id, it.planned_date)
            db.add(VisitPlanItem(
                plan_id=plan.id,
                hcp_id=it.hcp_id,
                hco_id=it.hco_id,
                planned_date=it.planned_date,
                planned_time=it.planned_time,
                objective=it.objective,
                notes=it.notes,
                status="planned",
            ))

        log_action(
            db=db,
            action="visit_plan_created",
            actor_id=actor.id,
            target_type="visit_plan",
            target_id=str(plan.id),
            new_value={"rep_id": str(target_rep_id), "status": "draft", "period_start": str(payload.period_start), "period_end": str(payload.period_end)},
            ip_address=ip,
        )
        db.commit()
        return VisitPlanService.get_plan(db, plan.id, actor)

    @staticmethod
    def list_plans(
        db: Session,
        actor: User,
        status_filter: Optional[str] = None,
        rep_id: Optional[uuid.UUID] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> Tuple[List[VisitPlanResponse], int]:
        q = db.query(VisitPlan).options(
            joinedload(VisitPlan.rep),
            joinedload(VisitPlan.reviewed_by),
            joinedload(VisitPlan.items).joinedload(VisitPlanItem.hcp),
            joinedload(VisitPlan.items).joinedload(VisitPlanItem.hco),
        )
        visible = VisitPlanService._visible_rep_ids(db, actor)
        if visible is not None:
            q = q.filter(VisitPlan.rep_id.in_(visible))
        if rep_id:
            if visible is not None and rep_id not in visible:
                return [], 0
            q = q.filter(VisitPlan.rep_id == rep_id)
        if status_filter:
            q = q.filter(VisitPlan.status == status_filter)

        total = q.count()
        rows = q.order_by(VisitPlan.period_start.desc(), VisitPlan.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
        return [VisitPlanService._serialize(p) for p in rows], total

    @staticmethod
    def list_approval_queue(db: Session, actor: User, page: int = 1, page_size: int = 50) -> Tuple[List[VisitPlanResponse], int]:
        if actor.role == "rep":
            return [], 0
        q = db.query(VisitPlan).options(
            joinedload(VisitPlan.rep),
            joinedload(VisitPlan.reviewed_by),
            joinedload(VisitPlan.items).joinedload(VisitPlanItem.hcp),
            joinedload(VisitPlan.items).joinedload(VisitPlanItem.hco),
        ).filter(VisitPlan.status == "pending")
        if actor.role != "admin":
            q = q.filter(VisitPlan.rep_id != actor.id)

        if actor.role == "first_line_manager":
            sub_ids = [r[0] for r in db.query(User.id).filter(User.manager_id == actor.id).all()]
            if not sub_ids:
                return [], 0
            q = q.filter(VisitPlan.rep_id.in_(sub_ids))
        elif actor.role == "business_unit_manager":
            if not actor.business_unit:
                return [], 0
            bu_ids = [r[0] for r in db.query(User.id).filter(User.business_unit == actor.business_unit).all()]
            if not bu_ids:
                return [], 0
            q = q.filter(VisitPlan.rep_id.in_(bu_ids))
        elif actor.role != "admin":
            return [], 0

        total = q.count()
        rows = q.order_by(VisitPlan.submitted_at.asc().nullslast(), VisitPlan.created_at.asc()).offset((page - 1) * page_size).limit(page_size).all()
        return [VisitPlanService._serialize(p) for p in rows], total

    @staticmethod
    def get_plan(db: Session, plan_id: uuid.UUID, actor: User) -> VisitPlanResponse:
        plan = (
            db.query(VisitPlan)
            .options(
                joinedload(VisitPlan.rep),
                joinedload(VisitPlan.reviewed_by),
                joinedload(VisitPlan.items).joinedload(VisitPlanItem.hcp),
                joinedload(VisitPlan.items).joinedload(VisitPlanItem.hco),
            )
            .filter(VisitPlan.id == plan_id)
            .first()
        )
        if not plan:
            raise HTTPException(status_code=404, detail="Visit plan not found.")
        VisitPlanService._assert_plan_read_access(db, plan, actor)
        return VisitPlanService._serialize(plan)

    @staticmethod
    def _ensure_editable(plan: VisitPlan, actor: User) -> Optional[str]:
        if actor.role == "rep" and plan.rep_id != actor.id:
            raise HTTPException(status_code=403, detail="Cannot edit another representative's plan.")
        if plan.status == "cancelled":
            raise HTTPException(status_code=400, detail=f"Cannot edit a visit plan in status '{plan.status}'.")
        if plan.status == "approved":
            old_status = plan.status
            plan.status = "pending"
            plan.reviewed_by_id = None
            plan.reviewed_at = None
            plan.submitted_at = datetime.now(timezone.utc)
            return old_status
        return None

    @staticmethod
    def update_plan(db: Session, plan_id: uuid.UUID, payload: VisitPlanUpdate, actor: User, ip: Optional[str] = None) -> VisitPlanResponse:
        plan = db.query(VisitPlan).filter(VisitPlan.id == plan_id).first()
        if not plan:
            raise HTTPException(status_code=404, detail="Visit plan not found.")
        VisitPlanService._assert_plan_read_access(db, plan, actor)
        reverted_from = VisitPlanService._ensure_editable(plan, actor)

        new_start = payload.period_start or plan.period_start
        new_end = payload.period_end or plan.period_end
        if new_end < new_start:
            raise HTTPException(status_code=422, detail="period_end must be on or after period_start.")
        if payload.period_start or payload.period_end:
            VisitPlanService._check_period_overlap(db, plan.rep_id, new_start, new_end, exclude_plan_id=plan.id)
            plan.period_start = new_start
            plan.period_end = new_end
        if "title" in payload.model_fields_set and payload.title is not None:
            plan.title = payload.title
        if "notes" in payload.model_fields_set:
            plan.notes = (payload.notes or "").strip() or None

        if reverted_from:
            log_action(
                db=db,
                action="visit_plan_resubmitted_on_edit",
                actor_id=actor.id,
                target_type="visit_plan",
                target_id=str(plan.id),
                old_value={"status": reverted_from},
                new_value={"status": plan.status},
                ip_address=ip,
            )
            from app.services.notification_service import NotificationService
            rep_user = db.query(User).filter(User.id == plan.rep_id).first()
            plan_label = plan.title or f"{plan.period_start}..{plan.period_end}"
            recipients = ([rep_user.manager_id] if rep_user and rep_user.manager_id else []) + NotificationService.get_active_admin_ids(db)
            NotificationService.notify_users(
                db, recipients, "visit_plans",
                title=f"Visit Plan Re-Pending Approval: {plan_label}",
                title_ar=f"خطة زيارات بانتظار إعادة الاعتماد: {plan_label}",
                message=f"Approved visit plan '{plan_label}' was edited and returned to pending approval.",
                message_ar=f"تم تعديل خطة الزيارات المعتمدة '{plan_label}' وإعادتها لقيد المراجعة.",
                entity_type="visit_plan", entity_id=str(plan.id), action_page="Visit plan",
                event_key=f"vp-reopen-{plan.id}-{plan.updated_at.isoformat() if plan.updated_at else ''}",
            )
        db.commit()
        return VisitPlanService.get_plan(db, plan.id, actor)

    @staticmethod
    def add_item(db: Session, plan_id: uuid.UUID, payload: VisitPlanItemCreate, actor: User, ip: Optional[str] = None) -> VisitPlanResponse:
        plan = db.query(VisitPlan).filter(VisitPlan.id == plan_id).first()
        if not plan:
            raise HTTPException(status_code=404, detail="Visit plan not found.")
        VisitPlanService._assert_plan_read_access(db, plan, actor)
        VisitPlanService._ensure_editable(plan, actor)

        dup = db.query(VisitPlanItem).filter(
            VisitPlanItem.plan_id == plan.id,
            VisitPlanItem.hcp_id == payload.hcp_id,
            VisitPlanItem.planned_date == payload.planned_date,
        ).first()
        if dup:
            raise HTTPException(status_code=409, detail="Duplicate HCP on the same planned_date in this plan.")

        VisitPlanService._validate_item_territory_and_date(db, plan, payload.hcp_id, payload.hco_id, payload.planned_date)
        db.add(VisitPlanItem(
            plan_id=plan.id,
            hcp_id=payload.hcp_id,
            hco_id=payload.hco_id,
            planned_date=payload.planned_date,
            planned_time=payload.planned_time,
            objective=payload.objective,
            notes=payload.notes,
            status="planned",
        ))
        db.commit()
        return VisitPlanService.get_plan(db, plan.id, actor)

    @staticmethod
    def update_item(db: Session, plan_id: uuid.UUID, item_id: uuid.UUID, payload: VisitPlanItemUpdate, actor: User) -> VisitPlanResponse:
        plan = db.query(VisitPlan).filter(VisitPlan.id == plan_id).first()
        if not plan:
            raise HTTPException(status_code=404, detail="Visit plan not found.")
        VisitPlanService._assert_plan_read_access(db, plan, actor)
        VisitPlanService._ensure_editable(plan, actor)

        item = db.query(VisitPlanItem).filter(VisitPlanItem.id == item_id, VisitPlanItem.plan_id == plan.id).first()
        if not item:
            raise HTTPException(status_code=404, detail="Visit plan item not found.")

        new_hcp = payload.hcp_id or item.hcp_id
        new_hco = payload.hco_id if payload.hco_id is not None else item.hco_id
        new_date = payload.planned_date or item.planned_date
        dup = db.query(VisitPlanItem).filter(
            VisitPlanItem.plan_id == plan.id,
            VisitPlanItem.hcp_id == new_hcp,
            VisitPlanItem.planned_date == new_date,
            VisitPlanItem.id != item.id,
        ).first()
        if dup:
            raise HTTPException(status_code=409, detail="Duplicate HCP on the same planned_date in this plan.")

        VisitPlanService._validate_item_territory_and_date(db, plan, new_hcp, new_hco, new_date)
        item.hcp_id = new_hcp
        item.hco_id = new_hco
        item.planned_date = new_date
        if payload.planned_time is not None:
            item.planned_time = payload.planned_time
        if payload.objective is not None:
            item.objective = payload.objective
        if payload.notes is not None:
            item.notes = payload.notes
        db.commit()
        return VisitPlanService.get_plan(db, plan.id, actor)

    @staticmethod
    def remove_item(db: Session, plan_id: uuid.UUID, item_id: uuid.UUID, actor: User) -> VisitPlanResponse:
        plan = db.query(VisitPlan).filter(VisitPlan.id == plan_id).first()
        if not plan:
            raise HTTPException(status_code=404, detail="Visit plan not found.")
        VisitPlanService._assert_plan_read_access(db, plan, actor)
        VisitPlanService._ensure_editable(plan, actor)

        item = db.query(VisitPlanItem).filter(VisitPlanItem.id == item_id, VisitPlanItem.plan_id == plan.id).first()
        if not item:
            raise HTTPException(status_code=404, detail="Visit plan item not found.")
        db.delete(item)
        db.commit()
        return VisitPlanService.get_plan(db, plan.id, actor)

    @staticmethod
    def submit_plan(db: Session, plan_id: uuid.UUID, actor: User, ip: Optional[str] = None) -> VisitPlanResponse:
        plan = db.query(VisitPlan).filter(VisitPlan.id == plan_id).first()
        if not plan:
            raise HTTPException(status_code=404, detail="Visit plan not found.")
        VisitPlanService._assert_plan_read_access(db, plan, actor)
        if plan.status not in ("draft", "rejected"):
            raise HTTPException(status_code=400, detail=f"Only draft or rejected plans can be submitted (current: '{plan.status}').")
        item_cnt = db.query(VisitPlanItem).filter(VisitPlanItem.plan_id == plan.id).count()
        if item_cnt == 0:
            raise HTTPException(status_code=400, detail="Cannot submit an empty visit plan with no items.")

        old_status = plan.status
        plan.status = "pending"
        plan.submitted_at = datetime.now(timezone.utc)
        plan.rejection_reason = None
        log_action(
            db=db,
            action="visit_plan_submitted",
            actor_id=actor.id,
            target_type="visit_plan",
            target_id=str(plan.id),
            old_value={"status": old_status},
            new_value={"status": "pending"},
            ip_address=ip,
        )
        from app.services.notification_service import NotificationService
        rep_user = db.query(User).filter(User.id == plan.rep_id).first()
        plan_label = plan.title or f"{plan.period_start}..{plan.period_end}"
        recipients = ([rep_user.manager_id] if rep_user and rep_user.manager_id else []) + NotificationService.get_active_admin_ids(db)
        NotificationService.notify_users(
            db, recipients, "visit_plans",
            title=f"Visit Plan Submitted: {plan_label}",
            title_ar=f"تم تقديم خطة زيارات: {plan_label}",
            message=f"Visit plan '{plan_label}' was submitted for approval.",
            message_ar=f"تم تقديم خطة الزيارات '{plan_label}' للاعتماد.",
            entity_type="visit_plan", entity_id=str(plan.id), action_page="Visit plan",
            event_key=f"vp-submit-{plan.id}",
        )
        db.commit()
        return VisitPlanService.get_plan(db, plan.id, actor)

    @staticmethod
    def approve_plan(db: Session, plan_id: uuid.UUID, actor: User, ip: Optional[str] = None) -> VisitPlanResponse:
        plan = db.query(VisitPlan).filter(VisitPlan.id == plan_id).first()
        if not plan:
            raise HTTPException(status_code=404, detail="Visit plan not found.")
        VisitPlanService._assert_can_approve(db, plan, actor)
        if plan.status != "pending":
            raise HTTPException(status_code=400, detail=f"Only pending plans can be approved (current: '{plan.status}').")

        old_status = plan.status
        plan.status = "approved"
        plan.reviewed_by_id = actor.id
        plan.reviewed_at = datetime.now(timezone.utc)
        plan.rejection_reason = None
        log_action(
            db=db,
            action="visit_plan_approved",
            actor_id=actor.id,
            target_type="visit_plan",
            target_id=str(plan.id),
            old_value={"status": old_status},
            new_value={"status": "approved", "reviewed_by_id": str(actor.id)},
            ip_address=ip,
        )
        from app.services.notification_service import NotificationService
        plan_label = plan.title or f"{plan.period_start}..{plan.period_end}"
        NotificationService.notify_users(
            db, [plan.rep_id], "visit_plans",
            title=f"Visit Plan Approved: {plan_label}",
            title_ar=f"تم اعتماد خطة الزيارات: {plan_label}",
            message=f"Your visit plan '{plan_label}' has been approved.",
            message_ar=f"تم اعتماد خطة الزيارات الخاصة بك '{plan_label}'.",
            entity_type="visit_plan", entity_id=str(plan.id), action_page="Visit plan",
            event_key=f"vp-approve-{plan.id}",
        )
        db.commit()
        return VisitPlanService.get_plan(db, plan.id, actor)

    @staticmethod
    def reject_plan(db: Session, plan_id: uuid.UUID, reason: str, actor: User, ip: Optional[str] = None) -> VisitPlanResponse:
        plan = db.query(VisitPlan).filter(VisitPlan.id == plan_id).first()
        if not plan:
            raise HTTPException(status_code=404, detail="Visit plan not found.")
        VisitPlanService._assert_can_approve(db, plan, actor)
        if plan.status != "pending":
            raise HTTPException(status_code=400, detail=f"Only pending plans can be rejected (current: '{plan.status}').")
        if not reason or len(reason.strip()) < 3:
            raise HTTPException(status_code=422, detail="Rejection reason is required.")

        old_status = plan.status
        plan.status = "rejected"
        plan.reviewed_by_id = actor.id
        plan.reviewed_at = datetime.now(timezone.utc)
        plan.rejection_reason = reason.strip()
        log_action(
            db=db,
            action="visit_plan_rejected",
            actor_id=actor.id,
            target_type="visit_plan",
            target_id=str(plan.id),
            old_value={"status": old_status},
            new_value={"status": "rejected", "rejection_reason": plan.rejection_reason},
            ip_address=ip,
        )
        from app.services.notification_service import NotificationService
        plan_label = plan.title or f"{plan.period_start}..{plan.period_end}"
        NotificationService.notify_users(
            db, [plan.rep_id], "visit_plans",
            priority="high",
            title=f"Visit Plan Rejected: {plan_label}",
            title_ar=f"تم رفض خطة الزيارات: {plan_label}",
            message=f"Visit plan '{plan_label}' was rejected: {plan.rejection_reason}",
            message_ar=f"تم رفض خطة الزيارات '{plan_label}': {plan.rejection_reason}",
            entity_type="visit_plan", entity_id=str(plan.id), action_page="Visit plan",
            event_key=f"vp-reject-{plan.id}",
        )
        db.commit()
        return VisitPlanService.get_plan(db, plan.id, actor)

    @staticmethod
    def cancel_plan(db: Session, plan_id: uuid.UUID, actor: User, ip: Optional[str] = None) -> VisitPlanResponse:
        plan = db.query(VisitPlan).filter(VisitPlan.id == plan_id).first()
        if not plan:
            raise HTTPException(status_code=404, detail="Visit plan not found.")
        VisitPlanService._assert_plan_read_access(db, plan, actor)
        if plan.status == "cancelled":
            raise HTTPException(status_code=400, detail="Visit plan is already cancelled.")

        old_status = plan.status
        plan.status = "cancelled"
        log_action(
            db=db,
            action="visit_plan_cancelled",
            actor_id=actor.id,
            target_type="visit_plan",
            target_id=str(plan.id),
            old_value={"status": old_status},
            new_value={"status": "cancelled"},
            ip_address=ip,
        )
        db.commit()
        return VisitPlanService.get_plan(db, plan.id, actor)
