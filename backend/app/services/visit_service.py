"""
Phase 2D — Visit & Doctor Samples service layer.

Design rules:
- All stock mutations go through InventoryService — never direct balance updates.
- SampleTransaction and StockMovement are created in the same DB transaction.
- Quota consumption is derived from actual SampleTransaction records (no mutable
  remaining counter).
- SELECT FOR UPDATE protects quota validation under concurrent requests.
"""
from __future__ import annotations

import logging
import math
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.audit_log import AuditLog
from app.models.hcp import HCP
from app.models.hco import HCO
from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.user import User
from app.models.visit import (
    SampleQuotaOverride,
    SampleQuotaPolicy,
    SampleTransaction,
    Visit,
    VisitProduct,
)
from app.models.warehouse import Warehouse
from app.schemas.visit import (
    QuotaPolicyCreate,
    QuotaPolicyUpdate,
    SampleDistributeRequest,
    VisitCancelRequest,
    VisitCompleteRequest,
    VisitCreate,
    VisitNotVisitedRequest,
    VisitRescheduleRequest,
    VisitUpdate,
)
from app.services.audit_service import log_action

logger = logging.getLogger("navigen.visits")

# ─── Sequence counters (simple DB-backed approach) ────────────────────────────

def _next_visit_code(db: Session) -> str:
    total = db.query(func.count(Visit.id)).scalar() or 0
    return f"V-{total + 1:04d}"


def _resolve_double_visit_recipients(
    db: Session,
    visit: Visit,
    hcp: Optional[HCP] = None,
) -> List[uuid.UUID]:
    """
    Resolve authorized recipients for a Double Visit event without global broadcast:
    1. Visit owner/creator rep (visit.rep_id).
    2. Participating joint rep (visit.joint_rep_id).
    3. Effective territory manager(s) (FLM or BUM via territory primary_manager_id / parent inheritance)
       for the visit's relevant territory (HCP territory, HCO territory, or rep's active territory if unset),
       plus direct reporting manager of visit.rep_id if active. Does not assume FLM reports to BUM.
    4. Other active users assigned to the exact same relevant territory whose permissions allow Visits.
    """
    from app.models.territory import Territory, UserTerritoryAssignment
    from app.models.user_permission import UserPermission
    from app.services.admin_service import DEFAULT_ROLE_PERMISSIONS
    from app.services.crm_service import resolve_effective_territory_manager

    candidate_ids: set[uuid.UUID] = set()
    if visit.rep_id:
        candidate_ids.add(visit.rep_id)
    if visit.joint_rep_id:
        candidate_ids.add(visit.joint_rep_id)

    relevant_terr_ids: set[uuid.UUID] = set()
    if hcp is None and visit.hcp_id:
        hcp = db.get(HCP, visit.hcp_id)
    if hcp is not None and getattr(hcp, "territory_id", None):
        relevant_terr_ids.add(hcp.territory_id)
    if visit.hco_id:
        hco = db.get(HCO, visit.hco_id)
        if hco is not None and getattr(hco, "territory_id", None):
            relevant_terr_ids.add(hco.territory_id)

    if not relevant_terr_ids and visit.rep_id:
        rep_terrs = db.scalars(
            select(UserTerritoryAssignment.territory_id).where(
                UserTerritoryAssignment.user_id == visit.rep_id,
                UserTerritoryAssignment.is_active.is_(True),
            )
        ).all()
        relevant_terr_ids.update(rep_terrs)

    if relevant_terr_ids:
        all_terrs = db.scalars(select(Territory)).all()
        by_id = {t.id: t for t in all_terrs}
        for tid in relevant_terr_ids:
            eff_mgr_id, _ = resolve_effective_territory_manager(db, tid, by_id)
            if eff_mgr_id:
                candidate_ids.add(eff_mgr_id)

        assigned_uids = db.scalars(
            select(UserTerritoryAssignment.user_id).where(
                UserTerritoryAssignment.territory_id.in_(relevant_terr_ids),
                UserTerritoryAssignment.is_active.is_(True),
            )
        ).all()
        candidate_ids.update(assigned_uids)

    if visit.rep_id:
        rep_user = db.get(User, visit.rep_id)
        if rep_user and rep_user.manager_id:
            candidate_ids.add(rep_user.manager_id)

    if not candidate_ids:
        return []

    active_users = db.scalars(
        select(User).where(User.id.in_(candidate_ids), User.is_active.is_(True))
    ).all()
    perms_by_user = {
        p.user_id: p
        for p in db.scalars(select(UserPermission).where(UserPermission.user_id.in_(candidate_ids))).all()
    }

    authorized: List[uuid.UUID] = []
    for u in active_users:
        if u.id in (visit.rep_id, visit.joint_rep_id):
            authorized.append(u.id)
            continue
        perm = perms_by_user.get(u.id)
        pages = (
            perm.pages
            if perm and perm.pages is not None
            else DEFAULT_ROLE_PERMISSIONS.get(u.role, {}).get("pages", [])
        )
        if u.role == "admin" or "Visits" in (pages or []):
            authorized.append(u.id)
    return authorized


def _next_sample_code(db: Session) -> str:
    total = db.query(func.count(SampleTransaction.id)).scalar() or 0
    return f"SMP-{total + 1:04d}"


# ─── Authorisation helpers ────────────────────────────────────────────────────

def _accessible_rep_ids(db: Session, current_user: User) -> Optional[List[uuid.UUID]]:
    """
    Returns the list of rep UUIDs whose visits the current_user may see.
    None means unrestricted (admin).
    """
    from app.services.org_scope import get_scoped_rep_ids

    scoped = get_scoped_rep_ids(db, current_user, include_inactive=True)
    if scoped is None:
        return None
    if current_user.role == "business_unit_manager":
        return list(scoped | {current_user.id})
    return list(scoped)


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS84 points in meters."""
    r = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


# ─── Visit Service ────────────────────────────────────────────────────────────

class VisitService:

    @staticmethod
    def _enrich(visit: Visit) -> Dict[str, Any]:
        """Serialize a Visit ORM row to a plain dict suitable for the response schema."""
        products = [
            {
                "product_id": str(vp.product_id),
                "product_name": vp.product.name if vp.product else None,
                "product_name_ar": vp.product.name_ar if vp.product else None,
                "reaction": vp.reaction,
            }
            for vp in (visit.products or [])
        ]
        return {
            "id": str(visit.id),
            "visit_code": visit.visit_code,
            "hcp_id": str(visit.hcp_id),
            "hcp_name": visit.hcp.full_name if visit.hcp else None,
            "hcp_name_ar": visit.hcp.full_name_ar if visit.hcp else None,
            "hco_id": str(visit.hco_id) if visit.hco_id else None,
            "hco_name": visit.hco.name if visit.hco else None,
            "rep_id": str(visit.rep_id),
            "rep_name": visit.rep.full_name if visit.rep else None,
            "planned_date": visit.planned_date,
            "plan_item_id": str(visit.plan_item_id) if getattr(visit, "plan_item_id", None) else None,
            "is_unplanned": bool(getattr(visit, "is_unplanned", True)),
            "actual_date": visit.actual_date,
            "next_visit_date": visit.next_visit_date,
            "status": visit.status,
            "purpose": visit.purpose,
            "reaction": visit.reaction,
            "reaction_notes": visit.reaction_notes,
            "notes": visit.notes,
            "outcome": visit.outcome,
            "gps_verified": visit.gps_verified,
            "captured_latitude": visit.captured_latitude,
            "captured_longitude": visit.captured_longitude,
            "captured_accuracy": visit.captured_accuracy,
            "gps_captured_at": visit.gps_captured_at,
            "server_received_at": visit.server_received_at,
            "gps_is_mock": visit.gps_is_mock,
            "gps_distance_m": visit.gps_distance_m,
            "gps_verdict": visit.gps_verdict or "unverifiable",
            "gps_flags": list(visit.gps_flags or []),
            "location_status": visit.location_status,
            "is_double_visit": visit.is_double_visit,
            "joint_rep_id": str(visit.joint_rep_id) if visit.joint_rep_id else None,
            "joint_rep_name": visit.joint_rep.full_name if visit.joint_rep else None,
            "joint_visit_status": visit.joint_visit_status,
            "presentation_image_key": visit.presentation_image_key,
            "samples_quantity": visit.samples_quantity,
            "cancellation_reason": visit.cancellation_reason,
            "cancelled_at": visit.cancelled_at,
            "not_visited_reason": visit.not_visited_reason,
            "not_visited_at": visit.not_visited_at,
            "original_planned_date": visit.original_planned_date,
            "rescheduled_to_date": visit.rescheduled_to_date,
            "rescheduled_at": visit.rescheduled_at,
            "reschedule_reason": visit.reschedule_reason,
            "reschedule_history": list(visit.reschedule_history or []),
            "cap_override_by_id": str(visit.cap_override_by_id) if visit.cap_override_by_id else None,
            "cap_override_by_name": visit.cap_override_by.full_name if visit.cap_override_by else None,
            "cap_override_at": visit.cap_override_at,
            "cap_override_reason": visit.cap_override_reason,
            "created_at": visit.created_at,
            "updated_at": visit.updated_at,
            "products": products,
        }

    @staticmethod
    def get_visit_stats(db: Session, current_user: User) -> Dict[str, int]:
        """Compute Visit KPI counts directly in SQL over the user's scoped visits."""
        accessible = _accessible_rep_ids(db, current_user)
        now = datetime.now(timezone.utc)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if month_start.month == 12:
            next_month_start = month_start.replace(year=month_start.year + 1, month=1)
        else:
            next_month_start = month_start.replace(month=month_start.month + 1)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        effective_dt = func.coalesce(Visit.actual_date, Visit.planned_date)

        q = db.query(
            func.count(Visit.id).label("total_visits"),
            func.coalesce(func.sum(case((Visit.status == "completed", 1), else_=0)), 0).label("completed_count"),
            func.coalesce(func.sum(case((Visit.status == "scheduled", 1), else_=0)), 0).label("scheduled_count"),
            func.coalesce(func.sum(case((Visit.status == "cancelled", 1), else_=0)), 0).label("cancelled_count"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (Visit.status == "completed")
                            & (effective_dt >= month_start)
                            & (effective_dt < next_month_start),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("completed_this_month"),
            func.coalesce(
                func.sum(
                    case(
                        ((Visit.status == "scheduled") & (Visit.planned_date >= today_start), 1),
                        else_=0,
                    )
                ),
                0,
            ).label("scheduled_ahead"),
            func.coalesce(
                func.sum(
                    case(
                        ((Visit.gps_verified.is_(False)) | (Visit.actual_date.is_(None)), 1),
                        else_=0,
                    )
                ),
                0,
            ).label("missing_gps_or_checkin"),
            func.coalesce(func.sum(case((Visit.gps_verified.is_(True), 1), else_=0)), 0).label("gps_verified_count"),
        )
        if accessible is not None:
            q = q.filter(
                or_(
                    Visit.rep_id.in_(accessible),
                    and_(
                        Visit.is_double_visit.is_(True),
                        Visit.joint_rep_id == current_user.id,
                        Visit.joint_visit_status == "Accepted",
                    ),
                )
            )

        row = q.one()
        return {
            "total_visits": int(row.total_visits or 0),
            "completed_count": int(row.completed_count or 0),
            "scheduled_count": int(row.scheduled_count or 0),
            "cancelled_count": int(row.cancelled_count or 0),
            "completed_this_month": int(row.completed_this_month or 0),
            "scheduled_ahead": int(row.scheduled_ahead or 0),
            "missing_gps_or_checkin": int(row.missing_gps_or_checkin or 0),
            "gps_verified_count": int(row.gps_verified_count or 0),
        }

    @staticmethod
    def _evaluate_gps_integrity(
        db: Session,
        visit: Visit,
        captured_latitude: Optional[Decimal],
        captured_longitude: Optional[Decimal],
        captured_accuracy: Optional[Decimal],
        gps_captured_at: Optional[datetime],
        is_mock: Optional[bool],
        actual_date: Optional[datetime],
    ) -> None:
        """
        Server-side GPS integrity evaluation. Never trusts client gps_verified.
        Stores server_received_at, gps_distance_m, gps_flags, gps_verdict, and gps_verified.
        """
        server_now = datetime.now(timezone.utc)
        visit.server_received_at = server_now
        visit.gps_is_mock = is_mock

        if captured_latitude is None or captured_longitude is None:
            visit.gps_distance_m = None
            visit.gps_flags = [
                {"code": "missing_coordinates", "reason": "No GPS coordinates captured"}
            ]
            visit.gps_verdict = "unverifiable"
            visit.gps_verified = False
            visit.location_status = "Unverifiable (no coordinates)"
            return

        lat = float(captured_latitude)
        lon = float(captured_longitude)
        flags: List[Dict[str, str]] = []
        hard_flagged = False
        low_confidence = False

        # 1. Accuracy check (> 200m or missing)
        if captured_accuracy is None:
            flags.append({"code": "low_confidence", "reason": "GPS accuracy (m) missing"})
            low_confidence = True
        elif float(captured_accuracy) > 200.0:
            flags.append({
                "code": "low_confidence",
                "reason": f"Low-confidence GPS fix (±{float(captured_accuracy):.0f}m accuracy exceeds 200m)",
            })
            low_confidence = True

        # 2. Timestamp check (future > 60s, or > 10 minutes off server clock)
        if gps_captured_at is not None:
            client_ts = (
                gps_captured_at.replace(tzinfo=timezone.utc)
                if gps_captured_at.tzinfo is None
                else gps_captured_at.astimezone(timezone.utc)
            )
            delta_sec = (server_now - client_ts).total_seconds()
            if delta_sec < -60:
                flags.append({
                    "code": "future_timestamp",
                    "reason": f"Client GPS timestamp is {int(abs(delta_sec))}s in the future",
                })
                hard_flagged = True
            elif abs(delta_sec) > 600:
                flags.append({
                    "code": "stale_timestamp",
                    "reason": f"Client GPS timestamp differs from server clock by {int(abs(delta_sec) // 60)}m (> 10m)",
                })
                hard_flagged = True

        # 3. Distance check (Haversine vs HCO/pharmacy coordinates, or HCP coordinates; 200m radius)
        # Only assert out_of_radius and expose distance when accuracy is good enough (<= 200m and <= distance).
        hco = db.query(HCO).filter(HCO.id == visit.hco_id).first() if visit.hco_id else None
        hcp = db.query(HCP).filter(HCP.id == visit.hcp_id).first() if visit.hcp_id else None
        target_lat = None
        target_lon = None
        if hco is not None and hco.latitude is not None and hco.longitude is not None:
            target_lat = float(hco.latitude)
            target_lon = float(hco.longitude)
        elif hcp is not None and hcp.latitude is not None and hcp.longitude is not None:
            target_lat = float(hcp.latitude)
            target_lon = float(hcp.longitude)

        if target_lat is None or target_lon is None:
            visit.gps_distance_m = None
            flags.append({
                "code": "target_coords_missing",
                "reason": "Target HCP/pharmacy coordinates not stored; distance unverifiable",
            })
        else:
            dist_m = _haversine_meters(lat, lon, target_lat, target_lon)
            if low_confidence or (captured_accuracy is not None and float(captured_accuracy) > dist_m and dist_m > 200.0):
                # Do not present computed distance as meaningful when accuracy is worse than 100m or worse than the distance
                visit.gps_distance_m = None
                if not low_confidence:
                    flags.append({
                        "code": "low_confidence",
                        "reason": f"Low-confidence GPS fix (±{float(captured_accuracy):.0f}m accuracy)",
                    })
                    low_confidence = True
            else:
                visit.gps_distance_m = Decimal(str(round(dist_m, 2)))
                if dist_m > 200.0:
                    flags.append({
                        "code": "out_of_radius",
                        "reason": f"{dist_m:.0f}m from target (> 200m)",
                    })
                    hard_flagged = True

        # 4. Advisory mock flag + server-side impossible travel & coordinate reuse checks
        if is_mock is True:
            flags.append({
                "code": "mock_location_reported",
                "reason": "Client reported mock location (advisory)",
            })
            hard_flagged = True

        current_ts = gps_captured_at or actual_date or server_now
        if current_ts.tzinfo is None:
            current_ts = current_ts.replace(tzinfo=timezone.utc)

        rep_other_visits = (
            db.query(Visit)
            .filter(
                Visit.id != visit.id,
                Visit.rep_id == visit.rep_id,
                Visit.captured_latitude.isnot(None),
                Visit.captured_longitude.isnot(None),
            )
            .all()
        )
        for other in rep_other_visits:
            o_lat = float(other.captured_latitude)
            o_lon = float(other.captured_longitude)
            if other.captured_latitude == captured_latitude and other.captured_longitude == captured_longitude:
                flags.append({
                    "code": "repeated_identical_coords",
                    "reason": "Identical coordinates repeated from another visit",
                })
                hard_flagged = True
                break

            o_ts = other.gps_captured_at or other.actual_date or other.server_received_at
            if o_ts is not None:
                if o_ts.tzinfo is None:
                    o_ts = o_ts.replace(tzinfo=timezone.utc)
                dt_hours = abs((current_ts - o_ts).total_seconds()) / 3600.0
                dist_km = _haversine_meters(lat, lon, o_lat, o_lon) / 1000.0
                if dist_km > 1.0 and (dt_hours == 0 or (dist_km / dt_hours) > 150.0):
                    speed = dist_km / dt_hours if dt_hours > 0 else float("inf")
                    flags.append({
                        "code": "impossible_travel_speed",
                        "reason": f"Impossible travel speed ({dist_km:.1f}km in {dt_hours * 60:.1f}m, {speed:.0f}km/h)",
                    })
                    hard_flagged = True
                    break

        if visit.hco_id is not None:
            cross_pharmacy = (
                db.query(Visit.id)
                .filter(
                    Visit.id != visit.id,
                    Visit.hco_id.isnot(None),
                    Visit.hco_id != visit.hco_id,
                    Visit.captured_latitude == captured_latitude,
                    Visit.captured_longitude == captured_longitude,
                )
                .first()
            )
            if cross_pharmacy is not None:
                flags.append({
                    "code": "coords_reused_across_pharmacies",
                    "reason": "Same coordinates reused at a different pharmacy",
                })
                hard_flagged = True

        visit.gps_flags = flags
        if hard_flagged:
            visit.gps_verdict = "flagged"
            visit.gps_verified = False
            visit.location_status = f"Flagged: {flags[0]['reason']}"[:100]
        elif low_confidence:
            visit.gps_verdict = "low_confidence"
            visit.gps_verified = False
            visit.location_status = f"Low confidence: {flags[0]['reason']}"[:100]
        elif any(f["code"] in ("target_coords_missing", "pharmacy_coords_missing") for f in flags):
            visit.gps_verdict = "unverifiable"
            visit.gps_verified = False
            visit.location_status = "Unverifiable (target coords missing)"
        else:
            visit.gps_verdict = "verified"
            visit.gps_verified = True
            visit.location_status = "Verified"

    @staticmethod
    def list_visits(
        db: Session,
        current_user: User,
        hcp_id: Optional[uuid.UUID] = None,
        rep_id: Optional[uuid.UUID] = None,
        visit_status: Optional[str] = None,
        search: Optional[str] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> Tuple[List[Dict[str, Any]], int]:
        accessible = _accessible_rep_ids(db, current_user)
        q = (
            db.query(Visit)
            .options(
                selectinload(Visit.hcp),
                selectinload(Visit.hco),
                selectinload(Visit.rep),
                selectinload(Visit.joint_rep),
                selectinload(Visit.products).selectinload(VisitProduct.product),
            )
        )
        if accessible is not None:
            q = q.filter(
                or_(
                    Visit.rep_id.in_(accessible),
                    and_(
                        Visit.is_double_visit.is_(True),
                        Visit.joint_rep_id == current_user.id,
                        Visit.joint_visit_status == "Accepted",
                    ),
                )
            )
        if hcp_id:
            q = q.filter(Visit.hcp_id == hcp_id)
        if rep_id:
            if accessible is not None and rep_id not in accessible:
                raise HTTPException(status_code=403, detail="Access denied to that rep's visits")
            q = q.filter(Visit.rep_id == rep_id)
        if visit_status:
            q = q.filter(Visit.status == visit_status)
        if date_from:
            q = q.filter(Visit.planned_date >= date_from)
        if date_to:
            q = q.filter(Visit.planned_date <= date_to)
        if search and search.strip():
            s = f"%{search.strip()}%"
            q = q.join(Visit.hcp).filter(
                or_(
                    HCP.full_name.ilike(s),
                    HCP.full_name_ar.ilike(s),
                    Visit.visit_code.ilike(s),
                    Visit.purpose.ilike(s),
                    Visit.notes.ilike(s),
                )
            )
        total = q.count()
        rows = q.order_by(Visit.planned_date.desc()).offset((page - 1) * page_size).limit(page_size).all()
        return [VisitService._enrich(v) for v in rows], total

    @staticmethod
    def list_eligible_participants(db: Session, current_user: User) -> List[Dict[str, Any]]:
        """
        Return active, approved users eligible as a Double Visit participant,
        scoped strictly to the caller's reporting-manager group:
        - Rep: direct manager (if non-admin) + other Reps reporting to that same manager.
        - FLM: subordinate Reps (+ direct non-admin manager and sibling FLMs under same manager).
        - BUM: subordinate FLMs and Reps in their org scope.
        - Admin: all active, approved users excluding self.
        """
        from app.services.org_scope import get_scoped_rep_ids, get_scoped_user_ids

        base_q = db.query(User).filter(
            User.is_active.is_(True),
            User.approval_status == "approved",
            User.id != current_user.id,
        )

        if current_user.role == "admin":
            users = base_q.order_by(User.full_name.asc()).all()
        elif current_user.role == "rep":
            if not current_user.manager_id:
                return []
            eligible_ids: set[uuid.UUID] = set()
            mgr = db.get(User, current_user.manager_id)
            if mgr and mgr.is_active and mgr.approval_status == "approved" and mgr.role != "admin":
                eligible_ids.add(mgr.id)
            sibling_reps = db.scalars(
                select(User.id).where(
                    User.manager_id == current_user.manager_id,
                    User.role == "rep",
                    User.is_active.is_(True),
                    User.approval_status == "approved",
                    User.id != current_user.id,
                )
            ).all()
            eligible_ids.update(sibling_reps)
            if not eligible_ids:
                return []
            users = base_q.filter(User.id.in_(eligible_ids), User.role != "admin").order_by(User.full_name.asc()).all()
        elif current_user.role == "business_unit_manager":
            eligible_ids = set(get_scoped_user_ids(db, current_user, include_inactive=False) or set())
            eligible_ids.discard(current_user.id)
            if not eligible_ids:
                return []
            users = base_q.filter(User.id.in_(eligible_ids), User.role != "admin").order_by(User.full_name.asc()).all()
        else:
            return []

        return [
            {
                "id": str(u.id),
                "full_name": u.full_name,
                "role": u.role,
            }
            for u in users
        ]

    @staticmethod
    def get_visit(db: Session, visit_id: uuid.UUID, current_user: User) -> Dict[str, Any]:
        visit = (
            db.query(Visit)
            .options(
                selectinload(Visit.hcp),
                selectinload(Visit.hco),
                selectinload(Visit.rep),
                selectinload(Visit.joint_rep),
                selectinload(Visit.products).selectinload(VisitProduct.product),
            )
            .filter(Visit.id == visit_id)
            .first()
        )
        if not visit:
            raise HTTPException(status_code=404, detail="Visit not found")
        accessible = _accessible_rep_ids(db, current_user)
        if accessible is not None and visit.rep_id not in accessible and visit.joint_rep_id != current_user.id:
            raise HTTPException(status_code=403, detail="Access denied")
        return VisitService._enrich(visit)

    @staticmethod
    def list_pending_joint_invites(db: Session, current_user: User) -> List[Dict[str, Any]]:
        rows = (
            db.query(Visit)
            .options(
                selectinload(Visit.hcp),
                selectinload(Visit.hco),
                selectinload(Visit.rep),
                selectinload(Visit.joint_rep),
                selectinload(Visit.products).selectinload(VisitProduct.product),
            )
            .filter(
                Visit.is_double_visit.is_(True),
                Visit.joint_rep_id == current_user.id,
                Visit.status != "cancelled",
                or_(Visit.joint_visit_status.is_(None), Visit.joint_visit_status == "Pending"),
            )
            .order_by(Visit.created_at.desc())
            .all()
        )
        return [VisitService._enrich(v) for v in rows]

    @staticmethod
    def list_eligible_participants(db: Session, current_user: User) -> List[Dict[str, Any]]:
        """
        Return active, approved users eligible as a Double Visit participant,
        scoped strictly to the caller's reporting-manager group:
        - Rep: direct manager (if non-admin) + other Reps reporting to that same manager.
        - FLM: subordinate Reps (+ direct non-admin manager and sibling FLMs under same manager).
        - BUM: subordinate FLMs and Reps in their org scope.
        - Admin: all active, approved users excluding self.
        """
        from app.services.org_scope import get_scoped_rep_ids, get_scoped_user_ids

        base_q = db.query(User).filter(
            User.is_active.is_(True),
            User.approval_status == "approved",
            User.id != current_user.id,
        )

        if current_user.role == "admin":
            users = base_q.order_by(User.full_name.asc()).all()
        elif current_user.role == "rep":
            if not current_user.manager_id:
                return []
            eligible_ids: set[uuid.UUID] = set()
            mgr = db.get(User, current_user.manager_id)
            if mgr and mgr.is_active and mgr.approval_status == "approved" and mgr.role != "admin":
                eligible_ids.add(mgr.id)
            sibling_reps = db.scalars(
                select(User.id).where(
                    User.manager_id == current_user.manager_id,
                    User.role == "rep",
                    User.is_active.is_(True),
                    User.approval_status == "approved",
                    User.id != current_user.id,
                )
            ).all()
            eligible_ids.update(sibling_reps)
            if not eligible_ids:
                return []
            users = base_q.filter(User.id.in_(eligible_ids), User.role != "admin").order_by(User.full_name.asc()).all()
        elif current_user.role == "business_unit_manager":
            eligible_ids = set(get_scoped_user_ids(db, current_user, include_inactive=False) or set())
            eligible_ids.discard(current_user.id)
            if not eligible_ids:
                return []
            users = base_q.filter(User.id.in_(eligible_ids), User.role != "admin").order_by(User.full_name.asc()).all()
        else:
            return []

        return [
            {
                "id": str(u.id),
                "full_name": u.full_name,
                "role": u.role,
            }
            for u in users
        ]

    @staticmethod
    def respond_joint_visit(
        db: Session, visit_id: uuid.UUID, payload: Any, current_user: User
    ) -> Dict[str, Any]:
        visit = (
            db.query(Visit)
            .options(
                selectinload(Visit.hcp),
                selectinload(Visit.hco),
                selectinload(Visit.rep),
                selectinload(Visit.joint_rep),
            )
            .filter(Visit.id == visit_id)
            .with_for_update()
            .first()
        )
        if not visit:
            raise HTTPException(status_code=404, detail="Visit not found")
        if not visit.is_double_visit:
            raise HTTPException(status_code=400, detail="Visit is not a double visit")
        if visit.rep_id == current_user.id:
            raise HTTPException(
                status_code=403,
                detail="The invitation sender cannot approve or reject their own invitation.",
            )
        if visit.joint_rep_id != current_user.id:
            raise HTTPException(
                status_code=403,
                detail="Only the invited recipient can approve or reject this visit invitation.",
            )
        if visit.status == "cancelled":
            raise HTTPException(status_code=409, detail="Cannot respond to a cancelled visit")

        responded_at = datetime.now(timezone.utc)
        visit.joint_visit_status = payload.decision
        visit.updated_at = responded_at
        db.flush()

        from app.services.notification_service import NotificationService
        hcp_name = visit.hcp.full_name if visit.hcp else "Doctor"
        recipients = [uid for uid in _resolve_double_visit_recipients(db, visit, hcp=visit.hcp) if uid != current_user.id]
        if recipients:
            decision_ar = "قبول" if payload.decision == "Accepted" else "رفض"
            NotificationService.notify_users(
                db,
                recipients,
                "visits",
                title=f"Double Visit {payload.decision}: {hcp_name}",
                title_ar=f"تم {decision_ar} الزيارة المزدوجة: {hcp_name}",
                message=f"{current_user.full_name} {payload.decision.lower()} the double visit with {hcp_name}.",
                message_ar=f"قام {current_user.full_name} بـ{decision_ar} الزيارة المزدوجة مع {hcp_name}.",
                entity_type="visit",
                entity_id=str(visit.id),
                action_page="Visits",
                event_key=f"double-visit-respond-{visit.id}-{payload.decision}",
            )

        log_action(
            db=db,
            action="double_visit_responded",
            actor_id=current_user.id,
            target_type="Visit",
            target_id=str(visit.id),
            new_value={
                "joint_visit_status": payload.decision,
                "responded_by_id": str(current_user.id),
                "responded_at": responded_at.isoformat(),
                "reason": payload.note.strip() if getattr(payload, "note", None) else None,
            },
        )
        db.flush()
        return VisitService.get_visit(db, visit.id, current_user)

    @staticmethod
    def create_visit(db: Session, payload: VisitCreate, current_user: User) -> Dict[str, Any]:
        # Validate HCP exists
        hcp = db.query(HCP).filter(HCP.id == payload.hcp_id, HCP.is_active.is_(True)).first()
        if not hcp:
            raise HTTPException(status_code=404, detail="HCP not found or inactive")

        # Reps can only create visits for themselves
        accessible = _accessible_rep_ids(db, current_user)
        if accessible is not None and payload.rep_id not in accessible:
            raise HTTPException(status_code=403, detail="Cannot create visit for that rep")

        rep = db.query(User).filter(User.id == payload.rep_id, User.is_active.is_(True)).first()
        if not rep:
            raise HTTPException(status_code=404, detail="Rep not found or inactive")

        from zoneinfo import ZoneInfo
        from sqlalchemy.exc import IntegrityError
        from app.services import daily_report_service

        now_local, bp_cfg = daily_report_service.get_local_now(db)
        try:
            tz = ZoneInfo(bp_cfg.timezone_name or "Africa/Cairo")
        except Exception:
            tz = ZoneInfo("Africa/Cairo")
        p_dt = payload.planned_date if payload.planned_date.tzinfo else payload.planned_date.replace(tzinfo=timezone.utc)
        v_date = p_dt.astimezone(tz).date()

        holiday = daily_report_service.is_holiday(db, v_date)
        if holiday is not None:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot record a visit on configured holiday '{holiday.name}' ({v_date}).",
            )
        if v_date < now_local.date():
            raise HTTPException(
                status_code=400,
                detail="Backdated visits are prohibited. Only current-day visits can be recorded.",
            )

        from app.services import field_planning_service
        field_planning_service.assert_not_on_leave(db, payload.rep_id, v_date)
        cap_overridden = field_planning_service.check_and_enforce_doctor_visit_cap(
            db,
            hcp=hcp,
            ref_date=v_date,
            actor=current_user,
            override_reason=getattr(payload, "cap_override_reason", None),
        )

        dup_visit = (
            db.query(Visit)
            .filter(
                Visit.rep_id == payload.rep_id,
                Visit.hcp_id == payload.hcp_id,
                Visit.visit_date == v_date,
                Visit.status.notin_(["cancelled", "rescheduled"]),
            )
            .first()
        )
        if dup_visit is not None:
            raise HTTPException(
                status_code=409,
                detail="A visit for this doctor on this date has already been recorded.",
            )

        is_unplanned = True
        p_item = None
        if getattr(payload, "plan_item_id", None):
            from app.models.visit_plan import VisitPlan, VisitPlanItem
            p_item = (
                db.query(VisitPlanItem)
                .join(VisitPlan, VisitPlan.id == VisitPlanItem.plan_id)
                .filter(VisitPlanItem.id == payload.plan_item_id)
                .with_for_update()
                .first()
            )
            if not p_item:
                raise HTTPException(status_code=404, detail="Visit plan item not found")
            if p_item.plan.status != "approved":
                raise HTTPException(
                    status_code=400,
                    detail=f"Cannot log planned visit: visit plan status is '{p_item.plan.status}' (must be 'approved').",
                )
            if p_item.plan.rep_id != payload.rep_id:
                raise HTTPException(status_code=403, detail="Visit plan item belongs to a different representative.")
            if p_item.status == "cancelled":
                raise HTTPException(status_code=409, detail="Visit plan item is cancelled.")
            if p_item.visit_id is not None:
                raise HTTPException(status_code=409, detail="A visit is already linked to this visit plan item.")
            is_unplanned = False

        visit = Visit(
            visit_code=_next_visit_code(db),
            hcp_id=payload.hcp_id,
            hco_id=payload.hco_id,
            rep_id=payload.rep_id,
            planned_date=payload.planned_date,
            visit_date=v_date,
            plan_item_id=getattr(payload, "plan_item_id", None),
            is_unplanned=is_unplanned,
            purpose=payload.purpose,
            notes=payload.notes,
            status="scheduled",
            next_visit_date=payload.next_visit_date,
            is_double_visit=payload.is_double_visit,
            joint_rep_id=payload.joint_rep_id,
            joint_visit_status="Pending" if payload.is_double_visit and payload.joint_rep_id else None,
            cap_override_by_id=current_user.id if cap_overridden else None,
            cap_override_at=datetime.now(timezone.utc) if cap_overridden else None,
            cap_override_reason=payload.cap_override_reason.strip() if cap_overridden and payload.cap_override_reason else None,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        db.add(visit)
        try:
            db.flush()  # get visit.id
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="A visit for this doctor on this date has already been recorded.",
            ) from exc

        if visit.is_double_visit and visit.joint_rep_id:
            from app.services.notification_service import NotificationService
            recipients = _resolve_double_visit_recipients(db, visit, hcp=hcp)
            NotificationService.notify_users(
                db,
                recipients,
                "visits",
                title=f"Double Visit Request: {hcp.full_name}",
                title_ar=f"طلب زيارة مزدوجة: {hcp.full_name}",
                message=f"{rep.full_name} scheduled a joint visit with {hcp.full_name}.",
                message_ar=f"قام {rep.full_name} بجدولة زيارة مزدوجة مع {hcp.full_name}.",
                entity_type="visit",
                entity_id=str(visit.id),
                action_page="Visits",
                event_key=f"double-visit-created-{visit.id}-{visit.joint_rep_id}",
            )

        if p_item is not None:
            p_item.visit_id = visit.id

        # Add products
        for item in payload.products:
            prod = db.query(Product).filter(Product.id == item.product_id, Product.is_active.is_(True)).first()
            if not prod:
                raise HTTPException(status_code=404, detail=f"Product {item.product_id} not found")
            vp = VisitProduct(visit_id=visit.id, product_id=item.product_id, reaction=item.reaction)
            db.add(vp)

        log_action(
            db=db,
            action="visit_created",
            actor_id=current_user.id,
            target_type="Visit",
            target_id=str(visit.id),
            new_value={"visit_code": visit.visit_code, "hcp_id": str(payload.hcp_id)},
        )
        db.flush()

        return VisitService.get_visit(db, visit.id, current_user)

    @staticmethod
    def update_visit(
        db: Session, visit_id: uuid.UUID, payload: VisitUpdate, current_user: User
    ) -> Dict[str, Any]:
        visit = db.query(Visit).filter(Visit.id == visit_id).first()
        if not visit:
            raise HTTPException(status_code=404, detail="Visit not found")
        accessible = _accessible_rep_ids(db, current_user)
        if accessible is not None and visit.rep_id not in accessible:
            raise HTTPException(status_code=403, detail="Access denied")
        if visit.status in ("cancelled", "rescheduled"):
            raise HTTPException(status_code=409, detail=f"Cannot update a {visit.status} visit")

        if payload.planned_date is not None:
            if not visit.is_unplanned:
                raise HTTPException(
                    status_code=400,
                    detail="Use the explicit reschedule endpoint to change a planned visit's date.",
                )
            visit.planned_date = payload.planned_date
        if payload.purpose is not None:
            visit.purpose = payload.purpose
        if payload.notes is not None:
            visit.notes = payload.notes
        if payload.next_visit_date is not None:
            visit.next_visit_date = payload.next_visit_date
        if payload.hco_id is not None:
            visit.hco_id = payload.hco_id
        if payload.is_double_visit is not None:
            visit.is_double_visit = payload.is_double_visit
        if payload.joint_rep_id is not None:
            prev_joint = visit.joint_rep_id
            visit.joint_rep_id = payload.joint_rep_id
            if visit.is_double_visit:
                visit.joint_visit_status = visit.joint_visit_status or "Pending"
                if prev_joint != payload.joint_rep_id:
                    from app.services.notification_service import NotificationService
                    hcp_name = visit.hcp.full_name if visit.hcp else "Doctor"
                    rep_name = visit.rep.full_name if visit.rep else current_user.full_name
                    recipients = _resolve_double_visit_recipients(db, visit, hcp=visit.hcp)
                    NotificationService.notify_users(
                        db,
                        recipients,
                        "visits",
                        title=f"Double Visit Request: {hcp_name}",
                        title_ar=f"طلب زيارة مزدوجة: {hcp_name}",
                        message=f"{rep_name} scheduled a joint visit with {hcp_name}.",
                        message_ar=f"قام {rep_name} بجدولة زيارة مزدوجة مع {hcp_name}.",
                        entity_type="visit",
                        entity_id=str(visit.id),
                        action_page="Visits",
                        event_key=f"double-visit-assigned-{visit.id}-{payload.joint_rep_id}",
                    )

        # Replace products if supplied
        if payload.products is not None:
            db.query(VisitProduct).filter(VisitProduct.visit_id == visit_id).delete()
            for item in payload.products:
                db.add(VisitProduct(visit_id=visit_id, product_id=item.product_id, reaction=item.reaction))

        visit.updated_at = datetime.now(timezone.utc)
        log_action(
            db=db,
            action="visit_updated",
            actor_id=current_user.id,
            target_type="Visit",
            target_id=str(visit_id),
        )
        db.flush()
        return VisitService.get_visit(db, visit_id, current_user)

    @staticmethod
    def complete_visit(
        db: Session, visit_id: uuid.UUID, payload: VisitCompleteRequest, current_user: User
    ) -> Dict[str, Any]:
        visit = db.query(Visit).filter(Visit.id == visit_id).with_for_update().first()
        if not visit:
            raise HTTPException(status_code=404, detail="Visit not found")
        accessible = _accessible_rep_ids(db, current_user)
        if accessible is not None and visit.rep_id not in accessible:
            raise HTTPException(status_code=403, detail="Access denied")
        if visit.status == "completed":
            raise HTTPException(status_code=409, detail="Visit is already completed")
        if visit.status in ("cancelled", "rescheduled", "not_visited"):
            raise HTTPException(status_code=409, detail=f"Cannot complete a {visit.status} visit")

        from app.services import field_planning_service
        if visit.hcp is not None:
            ref_d = visit.visit_date or payload.actual_date.date()
            cap_overridden_complete = field_planning_service.check_and_enforce_doctor_visit_cap(
                db,
                hcp=visit.hcp,
                ref_date=ref_d,
                actor=current_user,
                override_reason=getattr(payload, "cap_override_reason", None),
                exclude_visit_id=visit.id,
            )
            if cap_overridden_complete:
                visit.cap_override_by_id = current_user.id
                visit.cap_override_at = datetime.now(timezone.utc)
                visit.cap_override_reason = payload.cap_override_reason.strip() if payload.cap_override_reason else None

        visit.status = "completed"
        visit.actual_date = payload.actual_date
        visit.reaction = payload.reaction
        visit.reaction_notes = payload.reaction_notes
        visit.notes = payload.notes or visit.notes
        visit.outcome = payload.outcome
        visit.next_visit_date = payload.next_visit_date or visit.next_visit_date
        visit.captured_latitude = payload.captured_latitude
        visit.captured_longitude = payload.captured_longitude
        visit.captured_accuracy = payload.captured_accuracy
        visit.gps_captured_at = payload.gps_captured_at
        visit.presentation_image_key = payload.presentation_image_key
        VisitService._evaluate_gps_integrity(
            db=db,
            visit=visit,
            captured_latitude=payload.captured_latitude,
            captured_longitude=payload.captured_longitude,
            captured_accuracy=payload.captured_accuracy,
            gps_captured_at=payload.gps_captured_at,
            is_mock=payload.is_mock,
            actual_date=payload.actual_date,
        )
        if payload.joint_visit_status:
            visit.joint_visit_status = payload.joint_visit_status
        if visit.is_double_visit:
            from app.services.notification_service import NotificationService
            hcp_name = visit.hcp.full_name if visit.hcp else "Doctor"
            status_label = visit.joint_visit_status or "Completed"
            recipients = _resolve_double_visit_recipients(db, visit, hcp=visit.hcp)
            if recipients:
                NotificationService.notify_users(
                    db,
                    recipients,
                    "visits",
                    title=f"Double Visit Completed: {hcp_name}",
                    title_ar=f"اكتمال زيارة مزدوجة: {hcp_name}",
                    message=f"{current_user.full_name} completed/updated the joint visit with {hcp_name} ({status_label}).",
                    message_ar=f"قام {current_user.full_name} بإتمام/تحديث الزيارة المزدوجة مع {hcp_name} ({status_label}).",
                    entity_type="visit",
                    entity_id=str(visit.id),
                    action_page="Visits",
                    event_key=f"double-visit-complete-{visit.id}-{status_label}",
                )
        if getattr(visit, "plan_item_id", None):
            from app.models.visit_plan import VisitPlanItem
            p_item = db.query(VisitPlanItem).filter(VisitPlanItem.id == visit.plan_item_id).first()
            if p_item:
                p_item.status = "completed"
                p_item.visit_id = visit.id
        visit.updated_at = datetime.now(timezone.utc)

        log_action(
            db=db,
            action="visit_completed",
            actor_id=current_user.id,
            target_type="Visit",
            target_id=str(visit_id),
            new_value={"actual_date": str(payload.actual_date)},
        )
        db.flush()
        return VisitService.get_visit(db, visit_id, current_user)

    @staticmethod
    def cancel_visit(
        db: Session, visit_id: uuid.UUID, payload: VisitCancelRequest, current_user: User
    ) -> Dict[str, Any]:
        visit = db.query(Visit).filter(Visit.id == visit_id).with_for_update().first()
        if not visit:
            raise HTTPException(status_code=404, detail="Visit not found")
        accessible = _accessible_rep_ids(db, current_user)
        if accessible is not None and visit.rep_id not in accessible:
            raise HTTPException(status_code=403, detail="Access denied")
        if visit.status == "cancelled":
            raise HTTPException(status_code=409, detail="Visit is already cancelled")
        if visit.status == "completed":
            raise HTTPException(status_code=409, detail="Cannot cancel a completed visit")

        visit.status = "cancelled"
        visit.cancellation_reason = payload.cancellation_reason
        visit.cancelled_at = datetime.now(timezone.utc)
        visit.cancelled_by_id = current_user.id
        visit.updated_at = datetime.now(timezone.utc)

        if getattr(visit, "plan_item_id", None):
            from app.models.visit_plan import VisitPlanItem
            p_item = (
                db.query(VisitPlanItem)
                .filter(VisitPlanItem.id == visit.plan_item_id)
                .with_for_update()
                .first()
            )
            if p_item:
                p_item.status = "cancelled"
                p_item.visit_id = visit.id

        log_action(
            db=db,
            action="visit_cancelled",
            actor_id=current_user.id,
            target_type="Visit",
            target_id=str(visit_id),
            new_value={"reason": payload.cancellation_reason},
        )
        if visit.is_double_visit:
            from app.services.notification_service import NotificationService
            hcp_name = visit.hcp.full_name if visit.hcp else "Doctor"
            recipients = _resolve_double_visit_recipients(db, visit, hcp=visit.hcp)
            if recipients:
                NotificationService.notify_users(
                    db,
                    recipients,
                    "visits",
                    title=f"Double Visit Cancelled: {hcp_name}",
                    title_ar=f"إلغاء زيارة مزدوجة: {hcp_name}",
                    message=f"{current_user.full_name} cancelled the joint visit with {hcp_name}.",
                    message_ar=f"قام {current_user.full_name} بإلغاء الزيارة المزدوجة مع {hcp_name}.",
                    entity_type="visit",
                    entity_id=str(visit.id),
                    action_page="Visits",
                    event_key=f"double-visit-cancel-{visit.id}",
                )
        db.flush()
        return VisitService.get_visit(db, visit_id, current_user)

    @staticmethod
    def mark_not_visited(
        db: Session, visit_id: uuid.UUID, payload: VisitNotVisitedRequest, current_user: User
    ) -> Dict[str, Any]:
        clean_reason = (payload.reason or "").strip()
        if not clean_reason:
            raise HTTPException(status_code=400, detail="A reason is required to mark a visit as Not Visited.")

        visit = db.query(Visit).filter(Visit.id == visit_id).with_for_update().first()
        if not visit:
            raise HTTPException(status_code=404, detail="Visit not found")
        accessible = _accessible_rep_ids(db, current_user)
        if accessible is not None and visit.rep_id not in accessible:
            raise HTTPException(status_code=403, detail="Access denied")
        if visit.is_unplanned:
            raise HTTPException(status_code=400, detail="Only planned visits can be marked as Not Visited.")
        if visit.status != "scheduled":
            raise HTTPException(
                status_code=409,
                detail=f"Cannot mark visit as Not Visited when status is '{visit.status}'.",
            )

        now_utc = datetime.now(timezone.utc)
        visit.status = "not_visited"
        visit.not_visited_reason = clean_reason
        visit.not_visited_at = now_utc
        visit.not_visited_by_id = current_user.id
        visit.updated_at = now_utc

        if getattr(visit, "plan_item_id", None):
            from app.models.visit_plan import VisitPlanItem
            p_item = (
                db.query(VisitPlanItem)
                .filter(VisitPlanItem.id == visit.plan_item_id)
                .with_for_update()
                .first()
            )
            if p_item:
                p_item.status = "not_visited"
                p_item.visit_id = visit.id

        log_action(
            db=db,
            action="visit_not_visited",
            actor_id=current_user.id,
            target_type="Visit",
            target_id=str(visit_id),
            new_value={"reason": clean_reason},
        )
        db.flush()
        return VisitService.get_visit(db, visit_id, current_user)

    @staticmethod
    def reschedule_visit(
        db: Session, visit_id: uuid.UUID, payload: VisitRescheduleRequest, current_user: User
    ) -> Dict[str, Any]:
        clean_reason = (payload.reason or "").strip()
        if not clean_reason:
            raise HTTPException(status_code=400, detail="A reason is required to reschedule a visit.")

        visit = db.query(Visit).filter(Visit.id == visit_id).with_for_update().first()
        if not visit:
            raise HTTPException(status_code=404, detail="Visit not found")
        accessible = _accessible_rep_ids(db, current_user)
        if accessible is not None and visit.rep_id not in accessible:
            raise HTTPException(status_code=403, detail="Access denied")
        if visit.status not in ("scheduled", "not_visited"):
            raise HTTPException(
                status_code=409,
                detail=f"Cannot reschedule a visit with status '{visit.status}'.",
            )

        from app.services import daily_report_service
        from zoneinfo import ZoneInfo

        now_local, cfg = daily_report_service.get_local_now(db)
        try:
            tz = ZoneInfo(cfg.timezone_name or "Africa/Cairo")
        except Exception:
            tz = ZoneInfo("Africa/Cairo")

        p_dt = payload.new_planned_date
        if p_dt.tzinfo is None:
            p_dt = p_dt.replace(tzinfo=timezone.utc)
        new_v_date = p_dt.astimezone(tz).date()

        old_v_date = visit.visit_date
        if old_v_date is None and visit.planned_date is not None:
            o_dt = visit.planned_date if visit.planned_date.tzinfo else visit.planned_date.replace(tzinfo=timezone.utc)
            old_v_date = o_dt.astimezone(tz).date()

        if new_v_date < now_local.date():
            raise HTTPException(status_code=400, detail="Cannot reschedule a visit to a past date.")
        holiday = daily_report_service.is_holiday(db, new_v_date)
        if holiday is not None:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot reschedule a visit onto configured holiday '{holiday.name}' ({new_v_date}).",
            )
        if old_v_date == new_v_date:
            raise HTTPException(status_code=400, detail="New planned date must differ from the current planned date.")

        from app.services import field_planning_service
        field_planning_service.assert_not_on_leave(db, visit.rep_id, new_v_date)

        # Prevent duplicate active planned/scheduled visits on the target date
        dup_visit = (
            db.query(Visit)
            .filter(
                Visit.id != visit.id,
                Visit.rep_id == visit.rep_id,
                Visit.hcp_id == visit.hcp_id,
                Visit.visit_date == new_v_date,
                Visit.status.notin_(["cancelled", "rescheduled"]),
            )
            .first()
        )
        if dup_visit is not None:
            raise HTTPException(
                status_code=409,
                detail="An active visit for this doctor on the target date already exists.",
            )

        if getattr(visit, "plan_item_id", None):
            from app.models.visit_plan import VisitPlanItem
            p_item = (
                db.query(VisitPlanItem)
                .filter(VisitPlanItem.id == visit.plan_item_id)
                .with_for_update()
                .first()
            )
            if p_item:
                dup_item = (
                    db.query(VisitPlanItem)
                    .filter(
                        VisitPlanItem.id != p_item.id,
                        VisitPlanItem.plan_id == p_item.plan_id,
                        VisitPlanItem.hcp_id == visit.hcp_id,
                        VisitPlanItem.planned_date == new_v_date,
                        VisitPlanItem.status.notin_(["cancelled", "rescheduled"]),
                    )
                    .first()
                )
                if dup_item is not None:
                    raise HTTPException(
                        status_code=409,
                        detail="A planned visit item for this doctor on the target date already exists in the visit plan.",
                    )
                p_item.planned_date = new_v_date
                p_item.status = "planned"
                p_item.visit_id = visit.id

        now_utc = datetime.now(timezone.utc)
        if visit.original_planned_date is None:
            visit.original_planned_date = visit.planned_date

        history = list(visit.reschedule_history or [])
        history.append({
            "from_date": str(old_v_date) if old_v_date else None,
            "to_date": str(new_v_date),
            "reason": clean_reason,
            "actor_id": str(current_user.id),
            "rescheduled_at": now_utc.isoformat(),
        })

        visit.reschedule_history = history
        visit.planned_date = payload.new_planned_date
        visit.visit_date = new_v_date
        visit.rescheduled_to_date = payload.new_planned_date
        visit.rescheduled_at = now_utc
        visit.rescheduled_by_id = current_user.id
        visit.reschedule_reason = clean_reason
        visit.not_visited_reason = None
        visit.not_visited_at = None
        visit.not_visited_by_id = None
        visit.status = "scheduled"
        visit.updated_at = now_utc

        log_action(
            db=db,
            action="visit_rescheduled",
            actor_id=current_user.id,
            target_type="Visit",
            target_id=str(visit_id),
            old_value={"planned_date": str(old_v_date)},
            new_value={"planned_date": str(new_v_date), "reason": clean_reason},
        )
        db.flush()
        return VisitService.get_visit(db, visit_id, current_user)


# ─── Quota Service ────────────────────────────────────────────────────────────

class QuotaService:

    @staticmethod
    def _effective_period(policy: SampleQuotaPolicy, ref: datetime) -> Tuple[datetime, Optional[datetime]]:
        """Return (period_start, period_end) for the current rolling period."""
        # For fixed/custom policies with an explicit start/end, use those directly.
        if policy.period_type == "custom" or policy.period_end is not None:
            return policy.period_start, policy.period_end

        # For rolling periods, compute current window from ref date.
        import calendar
        y, m = ref.year, ref.month

        if policy.period_type == "monthly":
            start = datetime(y, m, 1, tzinfo=timezone.utc)
            last_day = calendar.monthrange(y, m)[1]
            end = datetime(y, m, last_day, 23, 59, 59, tzinfo=timezone.utc)
        elif policy.period_type == "quarterly":
            q_start_month = ((m - 1) // 3) * 3 + 1
            start = datetime(y, q_start_month, 1, tzinfo=timezone.utc)
            end_month = q_start_month + 2
            last_day = calendar.monthrange(y, end_month)[1]
            end = datetime(y, end_month, last_day, 23, 59, 59, tzinfo=timezone.utc)
        elif policy.period_type == "semiannual":
            s_start_month = 1 if m <= 6 else 7
            start = datetime(y, s_start_month, 1, tzinfo=timezone.utc)
            end_month = 6 if m <= 6 else 12
            last_day = calendar.monthrange(y, end_month)[1]
            end = datetime(y, end_month, last_day, 23, 59, 59, tzinfo=timezone.utc)
        elif policy.period_type == "annual":
            start = datetime(y, 1, 1, tzinfo=timezone.utc)
            end = datetime(y, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
        else:
            start = policy.period_start
            end = policy.period_end

        return start, end

    @staticmethod
    def consumed_quantity(
        db: Session,
        policy: SampleQuotaPolicy,
        ref: Optional[datetime] = None,
    ) -> Decimal:
        """Sum base-unit quantity of non-reversed transactions against this policy in the current period."""
        ref = ref or datetime.now(timezone.utc)
        period_start, period_end = QuotaService._effective_period(policy, ref)

        q = (
            db.query(func.coalesce(func.sum(SampleTransaction.quantity), Decimal("0")))
            .filter(
                SampleTransaction.hcp_id == policy.hcp_id,
                SampleTransaction.product_id == policy.product_id,
                SampleTransaction.is_reversed.is_(False),
                SampleTransaction.reversed_transaction_id.is_(None),
                SampleTransaction.transaction_date >= period_start,
            )
        )
        if period_end:
            q = q.filter(SampleTransaction.transaction_date <= period_end)

        result = q.scalar()
        return Decimal(str(result)) if result else Decimal("0")

    @staticmethod
    def get_quota_status(
        db: Session,
        hcp_id: uuid.UUID,
        product_id: uuid.UUID,
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        policy = (
            db.query(SampleQuotaPolicy)
            .filter(
                SampleQuotaPolicy.hcp_id == hcp_id,
                SampleQuotaPolicy.product_id == product_id,
                SampleQuotaPolicy.status == "active",
                SampleQuotaPolicy.period_start <= now,
            )
            .order_by(SampleQuotaPolicy.period_start.desc())
            .first()
        )
        if not policy:
            return {
                "hcp_id": str(hcp_id),
                "product_id": str(product_id),
                "has_policy": False,
                "allowed_quantity": Decimal("0"),
                "consumed_quantity": Decimal("0"),
                "remaining_quantity": Decimal("0"),
                "consumed_pct": 0,
                "period_start": None,
                "period_end": None,
                "period_type": None,
            }

        consumed = QuotaService.consumed_quantity(db, policy, now)
        allowed = Decimal(str(policy.allowed_quantity))
        remaining = max(Decimal("0"), allowed - consumed)
        pct = int(min(100, (consumed / allowed * 100).to_integral_value())) if allowed > 0 else 0
        period_start, period_end = QuotaService._effective_period(policy, now)

        return {
            "hcp_id": str(hcp_id),
            "product_id": str(product_id),
            "has_policy": True,
            "allowed_quantity": allowed,
            "consumed_quantity": consumed,
            "remaining_quantity": remaining,
            "consumed_pct": pct,
            "period_start": period_start,
            "period_end": period_end,
            "period_type": policy.period_type,
        }

    @staticmethod
    def create_policy(
        db: Session, payload: QuotaPolicyCreate, current_user: User
    ) -> SampleQuotaPolicy:
        if current_user.role != "admin":
            raise HTTPException(status_code=403, detail="Only admins can manage quota policies")

        # Check for overlapping active policy
        overlap = (
            db.query(SampleQuotaPolicy)
            .filter(
                SampleQuotaPolicy.hcp_id == payload.hcp_id,
                SampleQuotaPolicy.product_id == payload.product_id,
                SampleQuotaPolicy.status == "active",
                SampleQuotaPolicy.period_start <= (payload.period_end or datetime(2099, 12, 31, tzinfo=timezone.utc)),
            )
            .first()
        )
        if overlap:
            raise HTTPException(status_code=409, detail="An active quota policy already exists for this HCP+Product in the specified period")

        policy = SampleQuotaPolicy(
            hcp_id=payload.hcp_id,
            product_id=payload.product_id,
            allowed_quantity=payload.allowed_quantity,
            base_unit=payload.base_unit,
            period_type=payload.period_type,
            period_start=payload.period_start,
            period_end=payload.period_end,
            status="active",
            version=1,
            notes=payload.notes,
            created_by_id=current_user.id,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        db.add(policy)
        db.flush()
        log_action(
            db=db,
            action="quota_policy_created",
            actor_id=current_user.id,
            target_type="SampleQuotaPolicy",
            target_id=str(policy.id),
            new_value={"hcp_id": str(payload.hcp_id), "product_id": str(payload.product_id)},
        )
        db.flush()
        return policy

    @staticmethod
    def update_policy(
        db: Session, policy_id: uuid.UUID, payload: QuotaPolicyUpdate, current_user: User
    ) -> SampleQuotaPolicy:
        if current_user.role != "admin":
            raise HTTPException(status_code=403, detail="Only admins can manage quota policies")
        policy = db.query(SampleQuotaPolicy).filter(SampleQuotaPolicy.id == policy_id).first()
        if not policy:
            raise HTTPException(status_code=404, detail="Quota policy not found")

        if payload.allowed_quantity is not None:
            policy.allowed_quantity = payload.allowed_quantity
        if payload.period_type is not None:
            policy.period_type = payload.period_type
        if payload.period_start is not None:
            policy.period_start = payload.period_start
        if payload.period_end is not None:
            policy.period_end = payload.period_end
        if payload.status is not None:
            policy.status = payload.status
        if payload.notes is not None:
            policy.notes = payload.notes
        policy.version = int(policy.version) + 1
        policy.updated_at = datetime.now(timezone.utc)
        db.flush()
        return policy


# ─── Sample Service ───────────────────────────────────────────────────────────

class SampleService:

    @staticmethod
    def _enrich_txn(txn: SampleTransaction) -> Dict[str, Any]:
        return {
            "id": str(txn.id),
            "transaction_code": txn.transaction_code,
            "hcp_id": str(txn.hcp_id),
            "hcp_name": txn.hcp.full_name if txn.hcp else None,
            "product_id": str(txn.product_id),
            "product_name": txn.product.name if txn.product else None,
            "product_name_ar": txn.product.name_ar if txn.product else None,
            "batch_id": str(txn.batch_id) if txn.batch_id else None,
            "batch_number": txn.batch.batch_number if txn.batch else None,
            "batch_expiry": str(txn.batch.expiry_date) if txn.batch and txn.batch.expiry_date else None,
            "warehouse_id": str(txn.warehouse_id) if txn.warehouse_id else None,
            "warehouse_name": txn.warehouse.name if txn.warehouse else None,
            "issued_by_id": str(txn.issued_by_id),
            "issued_by_name": txn.issued_by.full_name if txn.issued_by else None,
            "visit_id": str(txn.visit_id) if txn.visit_id else None,
            "packaging_id": str(txn.packaging_id) if txn.packaging_id else None,
            "package_quantity": txn.package_quantity,
            "quantity": txn.quantity,
            "base_unit": txn.base_unit,
            "stock_movement_id": str(txn.stock_movement_id) if txn.stock_movement_id else None,
            "is_reversed": txn.is_reversed,
            "reversal_transaction_id": str(txn.reversal_transaction_id) if txn.reversal_transaction_id else None,
            "reversed_transaction_id": str(txn.reversed_transaction_id) if txn.reversed_transaction_id else None,
            "quota_policy_id": str(txn.quota_policy_id) if txn.quota_policy_id else None,
            "notes": txn.notes,
            "transaction_date": txn.transaction_date,
            "created_at": txn.created_at,
        }

    @staticmethod
    def _load_txn(db: Session, txn_id: uuid.UUID) -> SampleTransaction:
        txn = (
            db.query(SampleTransaction)
            .options(
                selectinload(SampleTransaction.hcp),
                selectinload(SampleTransaction.product),
                selectinload(SampleTransaction.batch),
                selectinload(SampleTransaction.warehouse),
                selectinload(SampleTransaction.issued_by),
            )
            .filter(SampleTransaction.id == txn_id)
            .first()
        )
        if not txn:
            raise HTTPException(status_code=404, detail="Sample transaction not found")
        return txn

    @staticmethod
    def distribute(
        db: Session,
        payload: SampleDistributeRequest,
        current_user: User,
    ) -> Dict[str, Any]:
        """
        Record a sample distribution:
        1. Validate HCP, product, warehouse, batch (if supplied).
        2. Check quota (SELECT FOR UPDATE on balance row).
        3. Idempotency guard.
        4. Issue stock via InventoryService (creates StockMovement + updates StockBalance).
        5. Create SampleTransaction linked to that StockMovement.
        6. Update visit.samples_quantity if visit_id supplied.
        All in one DB transaction — caller must commit.
        """
        from app.models.inventory import RepStockBalance
        from app.services.inventory_service import InventoryService

        # ── Idempotency ──────────────────────────────────────────────────────
        if payload.idempotency_key:
            existing = (
                db.query(SampleTransaction)
                .filter(SampleTransaction.idempotency_key == payload.idempotency_key)
                .first()
            )
            if existing:
                return SampleService._enrich_txn(SampleService._load_txn(db, existing.id))

        # ── Resolve responsible sample owner (never deduct Admin's personal balance for another rep's visit) ──
        target_rep_id = current_user.id
        visit_obj: Optional[Visit] = None
        if payload.visit_id:
            visit_obj = db.query(Visit).filter(Visit.id == payload.visit_id).first()
            if not visit_obj:
                raise HTTPException(status_code=404, detail="Visit not found")
            target_rep_id = visit_obj.rep_id
        elif payload.rep_id:
            target_rep_id = payload.rep_id

        accessible = _accessible_rep_ids(db, current_user)
        if accessible is not None and target_rep_id not in accessible:
            raise HTTPException(
                status_code=403,
                detail="You do not have permission to distribute samples for this representative.",
            )
        if current_user.role == "rep" and target_rep_id != current_user.id:
            raise HTTPException(
                status_code=403,
                detail="Representatives can only distribute samples from their own allocated balance.",
            )

        # ── Validate entities ────────────────────────────────────────────────
        hcp = db.query(HCP).filter(HCP.id == payload.hcp_id, HCP.is_active.is_(True)).first()
        if not hcp:
            raise HTTPException(status_code=404, detail="HCP not found or inactive")

        product = db.query(Product).filter(Product.id == payload.product_id, Product.is_active.is_(True)).first()
        if not product:
            raise HTTPException(status_code=404, detail="Product not found or inactive")

        if payload.warehouse_id is not None:
            warehouse = db.query(Warehouse).filter(Warehouse.id == payload.warehouse_id).first()
            if not warehouse:
                raise HTTPException(status_code=404, detail="Warehouse not found")

        # ── Batch validation ─────────────────────────────────────────────────
        batch: Optional[Batch] = None
        if payload.batch_id:
            batch = (
                db.query(Batch)
                .filter(Batch.id == payload.batch_id, Batch.product_id == payload.product_id)
                .with_for_update()
                .first()
            )
            if not batch:
                raise HTTPException(status_code=404, detail="Batch not found for this product")
            from datetime import date as date_type
            if batch.expiry_date < date_type.today():
                raise HTTPException(status_code=400, detail=f"Batch {batch.batch_number} is expired (expiry: {batch.expiry_date})")
            if batch.status != "healthy":
                raise HTTPException(status_code=400, detail=f"Batch {batch.batch_number} is not in healthy status ({batch.status})")

        # ── Packaging / base units resolution ────────────────────────────────
        base_qty, base_unit = InventoryService.convert_to_base_units(
            db, payload.product_id, payload.packaging_id, Decimal(str(payload.package_quantity))
        )

        # ── Quota check (FOR UPDATE to prevent race condition) ───────────────
        now = datetime.now(timezone.utc)
        active_policy = (
            db.query(SampleQuotaPolicy)
            .filter(
                SampleQuotaPolicy.hcp_id == payload.hcp_id,
                SampleQuotaPolicy.product_id == payload.product_id,
                SampleQuotaPolicy.status == "active",
                SampleQuotaPolicy.period_start <= now,
            )
            .order_by(SampleQuotaPolicy.period_start.desc())
            .with_for_update()
            .first()
        )

        quota_policy_id: Optional[uuid.UUID] = None
        if active_policy:
            consumed = QuotaService.consumed_quantity(db, active_policy, now)
            allowed = Decimal(str(active_policy.allowed_quantity))
            remaining = allowed - consumed
            if base_qty > remaining:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Quota exceeded for {product.name} → {hcp.full_name}. "
                        f"Allowed: {allowed}, Consumed: {consumed}, Remaining: {remaining}, Requested: {base_qty}"
                    ),
                )
            quota_policy_id = active_policy.id

        # ── Deduct from responsible user's allocated RepStockBalance (FEFO, FOR UPDATE) ──
        from datetime import date as date_type
        today_dt = date_type.today()
        rep_bal_q = (
            db.query(RepStockBalance)
            .join(Batch, Batch.id == RepStockBalance.batch_id)
            .filter(
                RepStockBalance.rep_id == target_rep_id,
                RepStockBalance.product_id == payload.product_id,
                Batch.expiry_date >= today_dt,
                Batch.status == "healthy",
            )
        )
        if payload.batch_id:
            rep_bal_q = rep_bal_q.filter(RepStockBalance.batch_id == payload.batch_id)

        rep_balances = (
            rep_bal_q.order_by(Batch.expiry_date.asc(), RepStockBalance.id.asc())
            .with_for_update()
            .all()
        )
        total_available = sum(
            max(Decimal("0"), rb.quantity - rb.reserved_quantity) for rb in rep_balances
        )
        if total_available < base_qty:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Insufficient allocated sample balance: {total_available} {base_unit} available, "
                    f"{base_qty} requested."
                ),
            )

        remaining_to_deduct = base_qty
        deducted_batch_id = payload.batch_id
        for rb in rep_balances:
            if remaining_to_deduct <= Decimal("0"):
                break
            avail = max(Decimal("0"), rb.quantity - rb.reserved_quantity)
            if avail <= Decimal("0"):
                continue
            take = min(avail, remaining_to_deduct)
            rb.quantity -= take
            rb.updated_at = now
            remaining_to_deduct -= take
            if deducted_batch_id is None:
                deducted_batch_id = rb.batch_id

        # ── Create SampleTransaction ─────────────────────────────────────────
        txn = SampleTransaction(
            transaction_code=_next_sample_code(db),
            hcp_id=payload.hcp_id,
            product_id=payload.product_id,
            batch_id=deducted_batch_id,
            warehouse_id=payload.warehouse_id,
            issued_by_id=target_rep_id,
            visit_id=payload.visit_id,
            packaging_id=payload.packaging_id,
            package_quantity=Decimal(str(payload.package_quantity)),
            quantity=base_qty,
            base_unit=base_unit,
            stock_movement_id=None,
            is_reversed=False,
            quota_policy_id=quota_policy_id,
            notes=payload.notes,
            idempotency_key=payload.idempotency_key,
            transaction_date=now,
            created_at=now,
        )
        db.add(txn)
        db.flush()

        # ── Update visit samples_quantity ────────────────────────────────────
        if payload.visit_id:
            visit = db.query(Visit).filter(Visit.id == payload.visit_id).first()
            if visit:
                visit.samples_quantity = (visit.samples_quantity or Decimal("0")) + base_qty
                visit.updated_at = now

        log_action(
            db=db,
            action="sample_distributed",
            actor_id=current_user.id,
            target_type="SampleTransaction",
            target_id=str(txn.id),
            new_value={
                "hcp_id": str(payload.hcp_id),
                "product_id": str(payload.product_id),
                "quantity": str(base_qty),
                "warehouse_id": str(payload.warehouse_id),
            },
        )
        db.flush()
        return SampleService._enrich_txn(SampleService._load_txn(db, txn.id))

    @staticmethod
    def reverse_transaction(
        db: Session,
        txn_id: uuid.UUID,
        reason: str,
        current_user: User,
    ) -> Dict[str, Any]:
        """
        Reverse a sample transaction by creating a compensating stock receipt movement
        and marking the original transaction as reversed.  The original is never edited.
        """
        from app.services.inventory_service import InventoryService
        from app.schemas.inventory import StockMovementReceiptCreate

        txn = (
            db.query(SampleTransaction)
            .filter(SampleTransaction.id == txn_id)
            .with_for_update()
            .first()
        )
        if not txn:
            raise HTTPException(status_code=404, detail="Sample transaction not found")
        if txn.is_reversed:
            raise HTTPException(status_code=409, detail="Transaction is already reversed")

        # Permission: only admin or the issuing rep can reverse
        if current_user.role != "admin" and txn.issued_by_id != current_user.id:
            raise HTTPException(status_code=403, detail="Access denied")

        now = datetime.now(timezone.utc)

        # Restore RepStockBalance if deducted from rep allocation (stock_movement_id is None), else warehouse StockBalance
        from app.models.inventory import RepStockBalance
        rev_base_qty, rev_base_unit = InventoryService.convert_to_base_units(
            db, txn.product_id, txn.packaging_id, txn.package_quantity
        )
        reversal_movement_id = None
        if txn.stock_movement_id is None and txn.batch_id is not None:
            rep_bal = (
                db.query(RepStockBalance)
                .filter(
                    RepStockBalance.rep_id == txn.issued_by_id,
                    RepStockBalance.product_id == txn.product_id,
                    RepStockBalance.batch_id == txn.batch_id,
                )
                .with_for_update()
                .first()
            )
            if rep_bal:
                rep_bal.quantity += rev_base_qty
                rep_bal.updated_at = now
        elif txn.warehouse_id is not None:
            rev_balance = InventoryService.lock_and_get_balance(
                db, txn.warehouse_id, txn.product_id,
                batch_id=txn.batch_id, create_if_missing=True
            )
            rev_balance.quantity += rev_base_qty
            rev_balance.base_unit = rev_base_unit
            rev_balance.updated_at = now
            if txn.batch_id is not None:
                agg_rev = InventoryService.lock_and_get_balance(
                    db, txn.warehouse_id, txn.product_id,
                    batch_id=None, create_if_missing=True
                )
                agg_rev.quantity += rev_base_qty
                agg_rev.base_unit = rev_base_unit
                agg_rev.updated_at = now

            reversal_movement = StockMovement(
                movement_type="receipt",
                product_id=txn.product_id,
                batch_id=txn.batch_id,
                packaging_id=txn.packaging_id,
                source_warehouse_id=None,
                destination_warehouse_id=txn.warehouse_id,
                package_quantity=txn.package_quantity,
                quantity=rev_base_qty,
                base_unit=rev_base_unit,
                reason=f"Reversal of sample transaction {txn.transaction_code}: {reason}",
                notes=reason,
                reference_number=txn.transaction_code,
                actor_id=current_user.id,
            )
            db.add(reversal_movement)
            db.flush()
            reversal_movement_id = reversal_movement.id

        # Create reversal SampleTransaction
        reversal_txn = SampleTransaction(
            transaction_code=_next_sample_code(db),
            hcp_id=txn.hcp_id,
            product_id=txn.product_id,
            batch_id=txn.batch_id,
            warehouse_id=txn.warehouse_id,
            issued_by_id=txn.issued_by_id,
            visit_id=txn.visit_id,
            packaging_id=txn.packaging_id,
            package_quantity=txn.package_quantity,
            quantity=txn.quantity,
            base_unit=txn.base_unit,
            stock_movement_id=reversal_movement_id,
            is_reversed=False,
            reversed_transaction_id=txn.id,
            quota_policy_id=txn.quota_policy_id,
            notes=f"Reversal: {reason}",
            transaction_date=now,
            created_at=now,
        )
        db.add(reversal_txn)
        db.flush()

        # Mark original as reversed
        txn.is_reversed = True
        txn.reversal_transaction_id = reversal_txn.id

        # Adjust visit samples_quantity if applicable
        if txn.visit_id:
            visit = db.query(Visit).filter(Visit.id == txn.visit_id).first()
            if visit:
                visit.samples_quantity = max(
                    Decimal("0"),
                    (visit.samples_quantity or Decimal("0")) - txn.quantity,
                )
                visit.updated_at = now

        log_action(
            db=db,
            action="sample_reversed",
            actor_id=current_user.id,
            target_type="SampleTransaction",
            target_id=str(txn_id),
            new_value={"reversal_code": reversal_txn.transaction_code, "reason": reason},
        )
        db.flush()
        return SampleService._enrich_txn(SampleService._load_txn(db, reversal_txn.id))

    @staticmethod
    def list_transactions(
        db: Session,
        current_user: User,
        hcp_id: Optional[uuid.UUID] = None,
        product_id: Optional[uuid.UUID] = None,
        warehouse_id: Optional[uuid.UUID] = None,
        rep_id: Optional[uuid.UUID] = None,
        visit_id: Optional[uuid.UUID] = None,
        include_reversed: bool = False,
        page: int = 1,
        page_size: int = 50,
    ) -> Tuple[List[Dict[str, Any]], int]:
        accessible = _accessible_rep_ids(db, current_user)
        q = (
            db.query(SampleTransaction)
            .options(
                selectinload(SampleTransaction.hcp),
                selectinload(SampleTransaction.product),
                selectinload(SampleTransaction.batch),
                selectinload(SampleTransaction.warehouse),
                selectinload(SampleTransaction.issued_by),
            )
        )
        if accessible is not None:
            q = q.filter(SampleTransaction.issued_by_id.in_(accessible))
        if not include_reversed:
            q = q.filter(SampleTransaction.is_reversed.is_(False))
        if hcp_id:
            q = q.filter(SampleTransaction.hcp_id == hcp_id)
        if product_id:
            q = q.filter(SampleTransaction.product_id == product_id)
        if warehouse_id:
            q = q.filter(SampleTransaction.warehouse_id == warehouse_id)
        if rep_id:
            q = q.filter(SampleTransaction.issued_by_id == rep_id)
        if visit_id:
            q = q.filter(SampleTransaction.visit_id == visit_id)

        total = q.count()
        rows = q.order_by(SampleTransaction.transaction_date.desc()).offset((page - 1) * page_size).limit(page_size).all()
        return [SampleService._enrich_txn(t) for t in rows], total
