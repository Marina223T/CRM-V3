import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.audit_log import AuditLog
from app.models.hco import HCO
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.sell_out import (
    Distributor,
    DistributorWarehouse,
    SellOutLine,
    SellOutTransaction,
)
from app.models.territory import Territory, UserTerritoryAssignment
from app.models.user import User
from app.schemas.sell_out import (
    DistributorCreate,
    DistributorUpdate,
    DistributorWarehouseCreate,
    DistributorWarehouseUpdate,
    SellOutLineInput,
    SellOutLineResponse,
    SellOutReturnCreate,
    SellOutTransactionCreate,
    SellOutTransactionResponse,
)
from app.services.audit_service import log_action
from app.services.inventory_service import InventoryService


# ─── Sequence Generators ──────────────────────────────────────────────────────

def _next_sell_out_code(db: Session) -> str:
    total = db.query(func.count(SellOutTransaction.id)).filter(
        SellOutTransaction.transaction_type == "sale"
    ).scalar() or 0
    candidate = f"SO-{total + 1:04d}"
    if db.query(SellOutTransaction.id).filter(SellOutTransaction.transaction_code == candidate).first():
        return f"SO-{total + 1:04d}-{uuid.uuid4().hex[:6].upper()}"
    return candidate


def _next_return_code(db: Session) -> str:
    # Use UUID suffix to guarantee absolute uniqueness under concurrent multi-threaded requests
    total = db.query(func.count(SellOutTransaction.id)).filter(
        SellOutTransaction.transaction_type == "return"
    ).scalar() or 0
    candidate = f"RET-{total + 1:04d}"
    if db.query(SellOutTransaction.id).filter(SellOutTransaction.transaction_code == candidate).first():
        return f"RET-{total + 1:04d}-{uuid.uuid4().hex[:6].upper()}"
    return candidate


# ─── Scoping & Authorization Helpers ──────────────────────────────────────────

def _accessible_rep_ids(db: Session, current_user: User) -> Optional[List[uuid.UUID]]:
    """
    Returns the list of Rep UUIDs the current user is authorized to view/submit for.
    Returns None for Admin (unrestricted global access).
    """
    if current_user.role == "admin":
        return None

    if current_user.role == "rep":
        return [current_user.id]

    if current_user.role == "business_unit_manager":
        from app.services.org_scope import get_scoped_rep_ids

        scoped = get_scoped_rep_ids(db, current_user, include_inactive=True) or set()
        return list(scoped | {current_user.id})

    q = db.query(User.id).filter(
        User.role == "rep",
        User.is_active.is_(True),
    )
    if current_user.region:
        q = q.filter(User.region == current_user.region)

    ids = [row[0] for row in q.all()]
    ids.append(current_user.id)
    return ids


def _accessible_territory_ids(db: Session, current_user: User) -> Optional[List[uuid.UUID]]:
    """
    Returns the list of Territory UUIDs the user has access to.
    None means unrestricted (admin).
    """
    if current_user.role == "admin":
        return None

    if current_user.role == "rep":
        assigned_q = db.query(UserTerritoryAssignment.territory_id).filter(
            UserTerritoryAssignment.user_id == current_user.id,
            UserTerritoryAssignment.is_active.is_(True),
        )
        return [row[0] for row in assigned_q.all()]

    if current_user.region:
        reg_q = db.query(Territory.id).filter(
            Territory.region == current_user.region,
            Territory.is_active.is_(True),
        )
        return [row[0] for row in reg_q.all()]

    return None


# ─── Distributor Service ──────────────────────────────────────────────────────

class DistributorService:

    @staticmethod
    def list_distributors(
        db: Session,
        search: Optional[str] = None,
        governorate: Optional[str] = None,
        territory_id: Optional[uuid.UUID] = None,
        is_active: Optional[bool] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> Tuple[List[Dict[str, Any]], int]:
        q = db.query(Distributor)

        if is_active is not None:
            q = q.filter(Distributor.is_active == is_active)
        if governorate:
            q = q.filter(Distributor.governorate.ilike(f"%{governorate}%"))
        if territory_id:
            q = q.filter(Distributor.territory_id == territory_id)
        if search:
            s = f"%{search.strip()}%"
            q = q.filter(
                or_(
                    Distributor.name.ilike(s),
                    Distributor.name_ar.ilike(s),
                    Distributor.code.ilike(s),
                    Distributor.contact_name.ilike(s),
                )
            )

        total = q.count()
        distributors = (
            q.order_by(Distributor.name.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        results = []
        for d in distributors:
            wh_count = db.query(func.count(DistributorWarehouse.id)).filter(
                DistributorWarehouse.distributor_id == d.id
            ).scalar() or 0
            results.append({
                "id": d.id,
                "code": d.code,
                "name": d.name,
                "name_ar": d.name_ar,
                "contact_name": d.contact_name,
                "phone": d.phone,
                "email": d.email,
                "address": d.address,
                "address_ar": d.address_ar,
                "governorate": d.governorate,
                "governorate_ar": d.governorate_ar,
                "territory_id": d.territory_id,
                "grace_period_days": d.grace_period_days,
                "is_active": d.is_active,
                "warehouses_count": wh_count,
                "created_at": d.created_at,
                "updated_at": d.updated_at,
                "updated_by_id": d.updated_by_id,
            })
        return results, total

    @staticmethod
    def get_distributor(db: Session, distributor_id: uuid.UUID) -> Dict[str, Any]:
        d = db.query(Distributor).filter(Distributor.id == distributor_id).first()
        if not d:
            raise HTTPException(status_code=404, detail="Distributor not found")
        wh_count = db.query(func.count(DistributorWarehouse.id)).filter(
            DistributorWarehouse.distributor_id == d.id
        ).scalar() or 0
        return {
            "id": d.id,
            "code": d.code,
            "name": d.name,
            "name_ar": d.name_ar,
            "contact_name": d.contact_name,
            "phone": d.phone,
            "email": d.email,
            "address": d.address,
            "address_ar": d.address_ar,
            "governorate": d.governorate,
            "governorate_ar": d.governorate_ar,
            "territory_id": d.territory_id,
            "grace_period_days": d.grace_period_days,
            "is_active": d.is_active,
            "warehouses_count": wh_count,
            "created_at": d.created_at,
            "updated_at": d.updated_at,
            "updated_by_id": d.updated_by_id,
        }

    @staticmethod
    def create_distributor(
        db: Session, payload: DistributorCreate, current_user: User
    ) -> Dict[str, Any]:
        if current_user.role != "admin":
            raise HTTPException(status_code=403, detail="Only administrators can create distributors.")

        dup = db.query(Distributor).filter(Distributor.code == payload.code.strip()).first()
        if dup:
            raise HTTPException(status_code=409, detail=f"Distributor with code '{payload.code}' already exists.")

        d = Distributor(
            code=payload.code.strip(),
            name=payload.name.strip(),
            name_ar=payload.name_ar.strip() if payload.name_ar else None,
            contact_name=payload.contact_name,
            phone=payload.phone,
            email=payload.email,
            address=payload.address,
            address_ar=payload.address_ar,
            governorate=payload.governorate,
            governorate_ar=payload.governorate_ar,
            territory_id=payload.territory_id,
            grace_period_days=payload.grace_period_days,
            is_active=payload.is_active,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
            updated_by_id=current_user.id,
        )
        db.add(d)
        db.flush()

        log_action(
            db=db,
            action="DISTRIBUTOR_CREATED",
            actor_id=current_user.id,
            target_type="Distributor",
            target_id=str(d.id),
            new_value={"code": d.code, "name": d.name},
        )
        db.commit()
        db.refresh(d)
        return DistributorService.get_distributor(db, d.id)

    @staticmethod
    def update_distributor(
        db: Session, distributor_id: uuid.UUID, payload: DistributorUpdate, current_user: User
    ) -> Dict[str, Any]:
        if current_user.role != "admin":
            raise HTTPException(status_code=403, detail="Only administrators can update distributors.")

        d = db.query(Distributor).filter(Distributor.id == distributor_id).first()
        if not d:
            raise HTTPException(status_code=404, detail="Distributor not found")

        old_val = {"name": d.name, "is_active": d.is_active}
        if payload.name is not None:
            d.name = payload.name.strip()
        if payload.name_ar is not None:
            d.name_ar = payload.name_ar.strip() if payload.name_ar else None
        if payload.contact_name is not None:
            d.contact_name = payload.contact_name
        if payload.phone is not None:
            d.phone = payload.phone
        if payload.email is not None:
            d.email = payload.email
        if payload.address is not None:
            d.address = payload.address
        if payload.address_ar is not None:
            d.address_ar = payload.address_ar
        if payload.governorate is not None:
            d.governorate = payload.governorate
        if payload.governorate_ar is not None:
            d.governorate_ar = payload.governorate_ar
        if payload.territory_id is not None:
            d.territory_id = payload.territory_id
        if payload.grace_period_days is not None:
            d.grace_period_days = payload.grace_period_days
        if payload.is_active is not None:
            d.is_active = payload.is_active

        d.updated_at = datetime.now(timezone.utc)
        d.updated_by_id = current_user.id
        db.flush()

        log_action(
            db=db,
            action="DISTRIBUTOR_UPDATED",
            actor_id=current_user.id,
            target_type="Distributor",
            target_id=str(d.id),
            old_value=old_val,
            new_value={"name": d.name, "is_active": d.is_active},
        )
        db.commit()
        db.refresh(d)
        return DistributorService.get_distributor(db, d.id)

    @staticmethod
    def list_distributor_warehouses(
        db: Session,
        distributor_id: Optional[uuid.UUID] = None,
        territory_id: Optional[uuid.UUID] = None,
        search: Optional[str] = None,
        is_active: Optional[bool] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> Tuple[List[Dict[str, Any]], int]:
        q = db.query(DistributorWarehouse).options(selectinload(DistributorWarehouse.distributor))

        if distributor_id:
            q = q.filter(DistributorWarehouse.distributor_id == distributor_id)
        if territory_id:
            q = q.filter(DistributorWarehouse.territory_id == territory_id)
        if is_active is not None:
            q = q.filter(DistributorWarehouse.is_active == is_active)
        if search:
            s = f"%{search.strip()}%"
            q = q.filter(
                or_(
                    DistributorWarehouse.name.ilike(s),
                    DistributorWarehouse.name_ar.ilike(s),
                    DistributorWarehouse.code.ilike(s),
                    DistributorWarehouse.governorate.ilike(s),
                )
            )

        total = q.count()
        warehouses = (
            q.order_by(DistributorWarehouse.name.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        results = []
        for w in warehouses:
            results.append({
                "id": w.id,
                "distributor_id": w.distributor_id,
                "distributor_name": w.distributor.name if w.distributor else None,
                "code": w.code,
                "name": w.name,
                "name_ar": w.name_ar,
                "address": w.address,
                "address_ar": w.address_ar,
                "governorate": w.governorate,
                "governorate_ar": w.governorate_ar,
                "territory_id": w.territory_id,
                "is_active": w.is_active,
                "created_at": w.created_at,
                "updated_at": w.updated_at,
            })

        # Include active External Distributor Hubs from company Warehouse registry when listing all hubs
        if distributor_id is None and (is_active is None or is_active is True):
            from app.models.warehouse import Warehouse as CompanyWarehouse
            ext_q = db.query(CompanyWarehouse).filter(
                CompanyWarehouse.warehouse_type == "external_distributor_hub",
                CompanyWarehouse.is_active == True,  # noqa: E712
                CompanyWarehouse.status == "active",
            )
            if search:
                s = f"%{search.strip()}%"
                ext_q = ext_q.filter(
                    or_(
                        CompanyWarehouse.name.ilike(s),
                        CompanyWarehouse.name_ar.ilike(s),
                        CompanyWarehouse.code.ilike(s),
                        CompanyWarehouse.governorate.ilike(s),
                    )
                )
            existing_ids = {r["id"] for r in results}
            default_dist = db.query(Distributor).filter(Distributor.is_active == True).order_by(Distributor.created_at.asc()).first()  # noqa: E712
            for cw in ext_q.order_by(CompanyWarehouse.name.asc()).all():
                if cw.id in existing_ids:
                    continue
                results.append({
                    "id": cw.id,
                    "distributor_id": default_dist.id if default_dist else uuid.UUID(int=0),
                    "distributor_name": default_dist.name if default_dist else "External Hub",
                    "code": cw.code,
                    "name": cw.name,
                    "name_ar": cw.name_ar,
                    "address": cw.address,
                    "address_ar": cw.address_ar,
                    "governorate": cw.governorate,
                    "governorate_ar": cw.governorate_ar,
                    "territory_id": None,
                    "is_active": cw.is_active,
                    "created_at": cw.created_at,
                    "updated_at": cw.updated_at,
                })
                total += 1

        return results, total

    @staticmethod
    def create_distributor_warehouse(
        db: Session,
        distributor_id: uuid.UUID,
        payload: DistributorWarehouseCreate,
        current_user: User,
    ) -> Dict[str, Any]:
        if current_user.role != "admin":
            raise HTTPException(status_code=403, detail="Only administrators can create distributor warehouses.")

        dist = db.query(Distributor).filter(Distributor.id == distributor_id).first()
        if not dist:
            raise HTTPException(status_code=404, detail="Parent distributor not found.")

        dup = db.query(DistributorWarehouse).filter(
            DistributorWarehouse.distributor_id == distributor_id,
            DistributorWarehouse.code == payload.code.strip(),
        ).first()
        if dup:
            raise HTTPException(
                status_code=409,
                detail=f"Warehouse code '{payload.code}' already exists for distributor '{dist.name}'.",
            )

        wh = DistributorWarehouse(
            distributor_id=distributor_id,
            code=payload.code.strip(),
            name=payload.name.strip(),
            name_ar=payload.name_ar.strip() if payload.name_ar else None,
            address=payload.address,
            address_ar=payload.address_ar,
            governorate=payload.governorate,
            governorate_ar=payload.governorate_ar,
            territory_id=payload.territory_id or dist.territory_id,
            is_active=payload.is_active,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        db.add(wh)
        db.flush()

        log_action(
            db=db,
            action="DISTRIBUTOR_WAREHOUSE_CREATED",
            actor_id=current_user.id,
            target_type="DistributorWarehouse",
            target_id=str(wh.id),
            new_value={"code": wh.code, "name": wh.name, "distributor_id": str(distributor_id)},
        )
        db.commit()
        db.refresh(wh)
        return {
            "id": wh.id,
            "distributor_id": wh.distributor_id,
            "distributor_name": dist.name,
            "code": wh.code,
            "name": wh.name,
            "name_ar": wh.name_ar,
            "address": wh.address,
            "address_ar": wh.address_ar,
            "governorate": wh.governorate,
            "governorate_ar": wh.governorate_ar,
            "territory_id": wh.territory_id,
            "is_active": wh.is_active,
            "created_at": wh.created_at,
            "updated_at": wh.updated_at,
        }


# ─── Sell-Out Service ─────────────────────────────────────────────────────────

class SellOutService:

    @staticmethod
    def _enrich(txn: SellOutTransaction) -> Dict[str, Any]:
        """Serialize a SellOutTransaction and its lines to a structured dictionary."""
        lines_data = []
        tot_qty = Decimal("0")
        tot_val = Decimal("0")
        has_any_val = False

        for line in (txn.lines or []):
            tot_qty += line.quantity
            if line.total_value_egp is not None:
                tot_val += line.total_value_egp
                has_any_val = True

            rem_returnable = max(Decimal("0"), line.quantity - line.returned_quantity)
            lines_data.append({
                "id": line.id,
                "transaction_id": line.transaction_id,
                "product_id": line.product_id,
                "product_name": line.product.name if line.product else None,
                "product_name_ar": line.product.name_ar if line.product else None,
                "packaging_id": line.packaging_id,
                "package_type": line.packaging.package_type if line.packaging else None,
                "package_quantity": line.package_quantity,
                "quantity": line.quantity,
                "base_unit": line.base_unit,
                "unit_price": line.unit_price,
                "total_value_egp": line.total_value_egp,
                "original_line_id": line.original_line_id,
                "returned_quantity": line.returned_quantity,
                "remaining_returnable_quantity": rem_returnable,
                "created_at": line.created_at,
            })

        return {
            "id": txn.id,
            "transaction_code": txn.transaction_code,
            "distributor_id": txn.distributor_id,
            "distributor_name": txn.distributor.name if txn.distributor else None,
            "distributor_code": txn.distributor.code if txn.distributor else None,
            "distributor_warehouse_id": txn.distributor_warehouse_id,
            "warehouse_name": txn.distributor_warehouse.name if txn.distributor_warehouse else None,
            "warehouse_code": txn.distributor_warehouse.code if txn.distributor_warehouse else None,
            "warehouse_governorate": txn.distributor_warehouse.governorate if txn.distributor_warehouse else None,
            "rep_id": txn.rep_id,
            "rep_name": txn.rep.full_name if txn.rep else None,
            "territory_id": txn.territory_id,
            "territory_name": txn.territory.name if txn.territory else None,
            "hco_id": txn.hco_id,
            "hco_name": txn.hco.name if txn.hco else None,
            "outlet_name": txn.outlet_name,
            "sale_date": txn.sale_date,
            "reporting_date": txn.reporting_date,
            "reporting_month": txn.reporting_month,
            "transaction_type": txn.transaction_type,
            "reference_number": txn.reference_number,
            "notes": txn.notes,
            "source_type": txn.source_type,
            "lines": lines_data,
            "total_quantity": tot_qty,
            "total_value_egp": tot_val if has_any_val else None,
            "created_at": txn.created_at,
            "updated_at": txn.updated_at,
        }

    @staticmethod
    def _load_txn(db: Session, txn_id: uuid.UUID) -> SellOutTransaction:
        txn = (
            db.query(SellOutTransaction)
            .options(
                selectinload(SellOutTransaction.distributor),
                selectinload(SellOutTransaction.distributor_warehouse),
                selectinload(SellOutTransaction.rep),
                selectinload(SellOutTransaction.territory),
                selectinload(SellOutTransaction.hco),
                selectinload(SellOutTransaction.lines).selectinload(SellOutLine.product),
                selectinload(SellOutTransaction.lines).selectinload(SellOutLine.packaging),
            )
            .filter(SellOutTransaction.id == txn_id)
            .first()
        )
        if not txn:
            raise HTTPException(status_code=404, detail="Sell-out transaction not found")
        return txn

    @staticmethod
    def create_transaction(
        db: Session,
        payload: SellOutTransactionCreate,
        current_user: User,
    ) -> Dict[str, Any]:
        """
        Record a real secondary sell-out transaction:
        1. Idempotency check.
        2. Validate distributor & external warehouse relationship and active status.
        3. Validate scoping: Rep cannot record for another rep.
        4. Validate product line items & convert package quantities to normalized base units.
        5. Persist header & lines in PostgreSQL.
        6. Log audit action.
        DOES NOT touch company inventory balances or stock movements.
        """
        # 1. Idempotency guard
        if payload.idempotency_key:
            existing = (
                db.query(SellOutTransaction)
                .filter(SellOutTransaction.idempotency_key == payload.idempotency_key)
                .first()
            )
            if existing:
                return SellOutService._enrich(SellOutService._load_txn(db, existing.id))

        # 2. Validate Distributor
        dist = db.query(Distributor).filter(Distributor.id == payload.distributor_id).first()
        if not dist:
            raise HTTPException(status_code=404, detail="Distributor not found.")
        if not dist.is_active:
            raise HTTPException(status_code=400, detail=f"Distributor '{dist.name}' is inactive.")

        # Validate External Warehouse (either DistributorWarehouse or active Warehouse with warehouse_type='external_distributor_hub')
        wh = db.query(DistributorWarehouse).filter(
            DistributorWarehouse.id == payload.distributor_warehouse_id
        ).first()
        if not wh:
            from app.models.warehouse import Warehouse as CompanyWarehouse
            cw = db.query(CompanyWarehouse).filter(
                CompanyWarehouse.id == payload.distributor_warehouse_id,
                CompanyWarehouse.warehouse_type == "external_distributor_hub",
            ).first()
            if cw:
                if not cw.is_active or cw.status != "active":
                    raise HTTPException(status_code=400, detail=f"Distributor warehouse '{cw.name}' is inactive.")
                wh = DistributorWarehouse(
                    id=cw.id,
                    distributor_id=dist.id,
                    code=cw.code,
                    name=cw.name,
                    name_ar=cw.name_ar,
                    address=cw.address,
                    address_ar=cw.address_ar,
                    governorate=cw.governorate,
                    governorate_ar=cw.governorate_ar,
                    is_active=True,
                )
                db.add(wh)
                db.flush()
            else:
                raise HTTPException(status_code=404, detail="Distributor warehouse not found.")
        if not wh.is_active:
            raise HTTPException(status_code=400, detail=f"Distributor warehouse '{wh.name}' is inactive.")
        if wh.distributor_id != dist.id:
            raise HTTPException(
                status_code=400,
                detail=f"Warehouse '{wh.name}' belongs to another distributor, not '{dist.name}'.",
            )

        # 3. Scoping & Rep validation
        assigned_rep_id = current_user.id
        if current_user.role == "admin" and payload.rep_id:
            target_rep = db.query(User).filter(User.id == payload.rep_id).first()
            if not target_rep:
                raise HTTPException(status_code=404, detail="Assigned representative not found.")
            assigned_rep_id = target_rep.id
        elif current_user.role == "rep":
            if payload.rep_id and payload.rep_id != current_user.id:
                raise HTTPException(status_code=403, detail="Representatives can only submit Sell-out for themselves.")
            assigned_rep_id = current_user.id
        else:
            # Manager role (FLM/BUM)
            if payload.rep_id:
                accessible = _accessible_rep_ids(db, current_user)
                if accessible is not None and payload.rep_id not in accessible:
                    raise HTTPException(status_code=403, detail="Representative is outside your authorized scope.")
                assigned_rep_id = payload.rep_id

        # Territory assignment resolution
        territory_id = payload.territory_id or wh.territory_id or dist.territory_id

        # HCO link validation if provided
        if payload.hco_id:
            hco = db.query(HCO).filter(HCO.id == payload.hco_id).first()
            if not hco:
                raise HTTPException(status_code=404, detail="Specified downstream HCO not found.")

        # 4. Validate lines & compute normalized quantities
        lines_to_add = []
        for line_in in payload.lines:
            product = db.query(Product).filter(Product.id == line_in.product_id).first()
            if not product:
                raise HTTPException(status_code=404, detail=f"Product {line_in.product_id} not found.")
            if not product.is_active:
                raise HTTPException(status_code=400, detail=f"Product '{product.name}' is inactive.")

            if line_in.package_quantity <= 0:
                raise HTTPException(status_code=400, detail="Package quantity must be greater than zero.")

            # Validate packaging if provided
            if line_in.packaging_id:
                pkg = db.query(ProductPackaging).filter(
                    ProductPackaging.id == line_in.packaging_id,
                    ProductPackaging.product_id == product.id,
                ).first()
                if not pkg:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Packaging is invalid for product '{product.name}'.",
                    )

            # Convert to base units using real product packaging definitions
            base_qty, base_unit = InventoryService.convert_to_base_units(
                db, product.id, line_in.packaging_id, line_in.package_quantity
            )

            # Calculate or store total_value_egp (unit_price is per package/box)
            val_egp = line_in.total_value_egp
            if val_egp is not None and val_egp < 0:
                raise HTTPException(status_code=400, detail="Sales value in EGP cannot be negative.")
            if val_egp is None and line_in.unit_price is not None:
                val_egp = (line_in.package_quantity * line_in.unit_price).quantize(Decimal("0.01"))

            lines_to_add.append({
                "product_id": product.id,
                "packaging_id": line_in.packaging_id,
                "package_quantity": line_in.package_quantity,
                "quantity": base_qty,
                "base_unit": base_unit,
                "unit_price": line_in.unit_price,
                "total_value_egp": val_egp,
            })

        # 5. Persist Transaction
        now = datetime.now(timezone.utc)
        rep_month = payload.sale_date.strftime("%Y-%m")
        txn = SellOutTransaction(
            transaction_code=_next_sell_out_code(db),
            distributor_id=dist.id,
            distributor_warehouse_id=wh.id,
            rep_id=assigned_rep_id,
            territory_id=territory_id,
            hco_id=payload.hco_id,
            outlet_name=payload.outlet_name,
            sale_date=payload.sale_date,
            reporting_date=now,
            reporting_month=rep_month,
            transaction_type="sale",
            reference_number=payload.reference_number,
            notes=payload.notes,
            source_type="manual",
            idempotency_key=payload.idempotency_key,
            created_by_id=current_user.id,
            created_at=now,
            updated_at=now,
        )
        db.add(txn)
        db.flush()

        for line_data in lines_to_add:
            line_obj = SellOutLine(
                transaction_id=txn.id,
                product_id=line_data["product_id"],
                packaging_id=line_data["packaging_id"],
                package_quantity=line_data["package_quantity"],
                quantity=line_data["quantity"],
                base_unit=line_data["base_unit"],
                unit_price=line_data["unit_price"],
                total_value_egp=line_data["total_value_egp"],
                original_line_id=None,
                returned_quantity=Decimal("0"),
                created_at=now,
            )
            db.add(line_obj)

        log_action(
            db=db,
            action="SELL_OUT_RECORDED",
            actor_id=current_user.id,
            target_type="SellOutTransaction",
            target_id=str(txn.id),
            new_value={
                "code": txn.transaction_code,
                "distributor": dist.name,
                "warehouse": wh.name,
                "month": rep_month,
                "lines_count": len(lines_to_add),
            },
        )
        db.commit()
        return SellOutService._enrich(SellOutService._load_txn(db, txn.id))

    @staticmethod
    def create_return(
        db: Session,
        original_transaction_id: uuid.UUID,
        payload: SellOutReturnCreate,
        current_user: User,
    ) -> Dict[str, Any]:
        """
        Record a safe, traceable return transaction:
        - Locks original sale line items FOR UPDATE to prevent race conditions.
        - Validates that returned quantity does not exceed remaining returnable quantity.
        - Increments returned_quantity on original line items.
        - Records a new compensating transaction of type 'return'.
        - DOES NOT alter Navigen company warehouse inventory.
        """
        orig_txn = db.query(SellOutTransaction).filter(
            SellOutTransaction.id == original_transaction_id
        ).first()
        if not orig_txn:
            raise HTTPException(status_code=404, detail="Original sell-out transaction not found.")
        if orig_txn.transaction_type != "sale":
            raise HTTPException(status_code=400, detail="Cannot issue a return against a return transaction.")

        # Check scoping
        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None and orig_txn.rep_id not in accessible_reps:
            raise HTTPException(status_code=403, detail="You do not have permission to return this transaction.")

        # Idempotency guard
        if payload.idempotency_key:
            dup = db.query(SellOutTransaction).filter(
                SellOutTransaction.idempotency_key == payload.idempotency_key
            ).first()
            if dup:
                return SellOutService._enrich(SellOutService._load_txn(db, dup.id))

        # Acquire lock on original transaction lines FIRST, before inserting the return header,
        # so concurrent return attempts serialize immediately before allocating return transaction codes
        ret_lines_prepared = []
        for ret_line_in in payload.lines:
            # Pessimistic locking FOR UPDATE on original line
            orig_line = (
                db.query(SellOutLine)
                .filter(
                    SellOutLine.id == ret_line_in.original_line_id,
                    SellOutLine.transaction_id == orig_txn.id,
                )
                .with_for_update()
                .first()
            )
            if not orig_line:
                raise HTTPException(
                    status_code=404,
                    detail=f"Original line item {ret_line_in.original_line_id} not found in transaction {orig_txn.transaction_code}.",
                )

            # Convert return package quantity to base units using same packaging as original line
            ret_base_qty, ret_base_unit = InventoryService.convert_to_base_units(
                db, orig_line.product_id, orig_line.packaging_id, ret_line_in.package_quantity
            )

            remaining_returnable = orig_line.quantity - orig_line.returned_quantity
            if ret_base_qty > remaining_returnable:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Return quantity ({ret_base_qty} {ret_base_unit}) exceeds remaining returnable quantity "
                        f"({remaining_returnable} {ret_base_unit}) for product {orig_line.product.name}."
                    ),
                )

            # Increment returned quantity on original sale line
            orig_line.returned_quantity += ret_base_qty
            ret_lines_prepared.append((orig_line, ret_line_in, ret_base_qty, ret_base_unit))

        now = datetime.now(timezone.utc)
        return_txn = SellOutTransaction(
            transaction_code=_next_return_code(db),
            distributor_id=orig_txn.distributor_id,
            distributor_warehouse_id=orig_txn.distributor_warehouse_id,
            rep_id=orig_txn.rep_id,
            territory_id=orig_txn.territory_id,
            hco_id=orig_txn.hco_id,
            outlet_name=orig_txn.outlet_name,
            sale_date=orig_txn.sale_date,
            reporting_date=now,
            reporting_month=orig_txn.reporting_month,
            transaction_type="return",
            reference_number=payload.reference_number or f"RET-{orig_txn.transaction_code}",
            notes=payload.notes,
            source_type="manual",
            idempotency_key=payload.idempotency_key,
            created_by_id=current_user.id,
            created_at=now,
            updated_at=now,
        )
        db.add(return_txn)
        db.flush()

        for orig_line, ret_line_in, ret_base_qty, ret_base_unit in ret_lines_prepared:
            ret_line_obj = SellOutLine(
                transaction_id=return_txn.id,
                product_id=orig_line.product_id,
                packaging_id=orig_line.packaging_id,
                package_quantity=ret_line_in.package_quantity,
                quantity=ret_base_qty,
                base_unit=ret_base_unit,
                unit_price=orig_line.unit_price,
                total_value_egp=ret_line_in.total_value_egp,
                original_line_id=orig_line.id,
                returned_quantity=Decimal("0"),
                created_at=now,
            )
            db.add(ret_line_obj)

        log_action(
            db=db,
            action="SELL_OUT_RETURNED",
            actor_id=current_user.id,
            target_type="SellOutTransaction",
            target_id=str(return_txn.id),
            new_value={
                "code": return_txn.transaction_code,
                "original_code": orig_txn.transaction_code,
                "lines_count": len(payload.lines),
            },
        )
        db.commit()
        return SellOutService._enrich(SellOutService._load_txn(db, return_txn.id))

    @staticmethod
    def get_transaction(
        db: Session, transaction_id: uuid.UUID, current_user: User
    ) -> Dict[str, Any]:
        txn = SellOutService._load_txn(db, transaction_id)
        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None and txn.rep_id not in accessible_reps:
            raise HTTPException(status_code=403, detail="Access denied to this transaction.")
        return SellOutService._enrich(txn)

    @staticmethod
    def list_transactions(
        db: Session,
        current_user: User,
        distributor_id: Optional[uuid.UUID] = None,
        warehouse_id: Optional[uuid.UUID] = None,
        product_id: Optional[uuid.UUID] = None,
        rep_id: Optional[uuid.UUID] = None,
        territory_id: Optional[uuid.UUID] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        reporting_month: Optional[str] = None,
        transaction_type: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> Tuple[List[Dict[str, Any]], int]:
        q = (
            db.query(SellOutTransaction)
            .options(
                selectinload(SellOutTransaction.distributor),
                selectinload(SellOutTransaction.distributor_warehouse),
                selectinload(SellOutTransaction.rep),
                selectinload(SellOutTransaction.territory),
                selectinload(SellOutTransaction.hco),
                selectinload(SellOutTransaction.lines).selectinload(SellOutLine.product),
                selectinload(SellOutTransaction.lines).selectinload(SellOutLine.packaging),
            )
        )

        # Scoping
        accessible_reps = _accessible_rep_ids(db, current_user)
        if accessible_reps is not None:
            q = q.filter(SellOutTransaction.rep_id.in_(accessible_reps))

        # Filters
        if distributor_id:
            q = q.filter(SellOutTransaction.distributor_id == distributor_id)
        if warehouse_id:
            q = q.filter(SellOutTransaction.distributor_warehouse_id == warehouse_id)
        if rep_id:
            q = q.filter(SellOutTransaction.rep_id == rep_id)
        if territory_id:
            q = q.filter(SellOutTransaction.territory_id == territory_id)
        if reporting_month:
            q = q.filter(SellOutTransaction.reporting_month == reporting_month)
        if start_date:
            q = q.filter(SellOutTransaction.sale_date >= start_date)
        if end_date:
            q = q.filter(SellOutTransaction.sale_date <= end_date)
        if transaction_type:
            q = q.filter(SellOutTransaction.transaction_type == transaction_type)

        if product_id:
            q = q.filter(
                SellOutTransaction.lines.any(SellOutLine.product_id == product_id)
            )

        if search:
            s = f"%{search.strip()}%"
            q = q.join(Distributor).join(DistributorWarehouse).filter(
                or_(
                    SellOutTransaction.transaction_code.ilike(s),
                    SellOutTransaction.reference_number.ilike(s),
                    SellOutTransaction.outlet_name.ilike(s),
                    Distributor.name.ilike(s),
                    DistributorWarehouse.name.ilike(s),
                )
            )

        total = q.count()
        txns = (
            q.order_by(SellOutTransaction.sale_date.desc(), SellOutTransaction.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return [SellOutService._enrich(t) for t in txns], total


# ─── Analytics & Aggregation Service ──────────────────────────────────────────

class SellOutAnalyticsService:

    @staticmethod
    def _apply_scope_and_filters(
        q,
        current_user: User,
        distributor_id: Optional[uuid.UUID] = None,
        warehouse_id: Optional[uuid.UUID] = None,
        product_id: Optional[uuid.UUID] = None,
        rep_id: Optional[uuid.UUID] = None,
        territory_id: Optional[uuid.UUID] = None,
        reporting_month: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ):
        accessible_reps = _accessible_rep_ids(q.session, current_user)
        if accessible_reps is not None:
            q = q.filter(SellOutTransaction.rep_id.in_(accessible_reps))

        if distributor_id:
            q = q.filter(SellOutTransaction.distributor_id == distributor_id)
        if warehouse_id:
            q = q.filter(SellOutTransaction.distributor_warehouse_id == warehouse_id)
        if rep_id:
            q = q.filter(SellOutTransaction.rep_id == rep_id)
        if territory_id:
            q = q.filter(SellOutTransaction.territory_id == territory_id)
        if reporting_month:
            q = q.filter(SellOutTransaction.reporting_month == reporting_month)
        if start_date:
            q = q.filter(SellOutTransaction.sale_date >= start_date)
        if end_date:
            q = q.filter(SellOutTransaction.sale_date <= end_date)
        if product_id:
            q = q.filter(SellOutLine.product_id == product_id)

        return q

    @staticmethod
    def get_summary_kpis(
        db: Session,
        current_user: User,
        distributor_id: Optional[uuid.UUID] = None,
        warehouse_id: Optional[uuid.UUID] = None,
        product_id: Optional[uuid.UUID] = None,
        rep_id: Optional[uuid.UUID] = None,
        territory_id: Optional[uuid.UUID] = None,
        reporting_month: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Aggregate total gross, returned, and net quantities and recorded EGP values.
        Never combines unknown monetary values or fabricates amounts.
        """
        base_q = db.query(
            SellOutTransaction.transaction_type,
            func.coalesce(func.sum(SellOutLine.quantity), Decimal("0")).label("sum_qty"),
            func.sum(SellOutLine.total_value_egp).label("sum_egp"),
            func.count(SellOutLine.id).filter(SellOutLine.total_value_egp.is_(None)).label("null_egp_count"),
            func.count(SellOutLine.id).filter(SellOutLine.total_value_egp.is_not(None)).label("valid_egp_count"),
        ).join(SellOutLine, SellOutLine.transaction_id == SellOutTransaction.id)

        q = SellOutAnalyticsService._apply_scope_and_filters(
            base_q, current_user, distributor_id, warehouse_id, product_id, rep_id, territory_id, reporting_month, start_date, end_date
        ).group_by(SellOutTransaction.transaction_type)

        rows = q.all()

        gross_qty = Decimal("0")
        ret_qty = Decimal("0")
        gross_egp = Decimal("0")
        ret_egp = Decimal("0")
        has_valid_egp = False
        has_unknown_egp = False

        for row in rows:
            t_type, sum_qty, sum_egp, null_cnt, valid_cnt = row
            qty_val = Decimal(str(sum_qty or 0))
            if valid_cnt and valid_cnt > 0:
                has_valid_egp = True
            if null_cnt and null_cnt > 0:
                has_unknown_egp = True

            if t_type == "sale":
                gross_qty += qty_val
                if sum_egp is not None:
                    gross_egp += Decimal(str(sum_egp))
            elif t_type == "return":
                ret_qty += qty_val
                if sum_egp is not None:
                    ret_egp += Decimal(str(sum_egp))

        net_qty = gross_qty - ret_qty
        net_egp = (gross_egp - ret_egp) if has_valid_egp else None

        # Distinct counts
        counts_q = db.query(
            func.count(func.distinct(SellOutTransaction.distributor_id)),
            func.count(func.distinct(SellOutTransaction.distributor_warehouse_id)),
            func.count(func.distinct(SellOutTransaction.rep_id)),
            func.count(func.distinct(SellOutLine.product_id)),
            func.count(func.distinct(SellOutTransaction.id)),
        ).join(SellOutLine, SellOutLine.transaction_id == SellOutTransaction.id)

        cq = SellOutAnalyticsService._apply_scope_and_filters(
            counts_q, current_user, distributor_id, warehouse_id, product_id, rep_id, territory_id, reporting_month, start_date, end_date
        ).first()

        dist_cnt, wh_cnt, rep_cnt, prod_cnt, txn_cnt = cq or (0, 0, 0, 0, 0)

        return {
            "total_gross_quantity": gross_qty,
            "total_returned_quantity": ret_qty,
            "total_net_quantity": net_qty,
            "total_recorded_value_egp": net_egp,
            "has_unknown_values": has_unknown_egp,
            "reporting_distributors_count": dist_cnt or 0,
            "reporting_warehouses_count": wh_cnt or 0,
            "reporting_reps_count": rep_cnt or 0,
            "products_sold_count": prod_cnt or 0,
            "transactions_count": txn_cnt or 0,
        }

    @staticmethod
    def breakdown_by_product(
        db: Session,
        current_user: User,
        distributor_id: Optional[uuid.UUID] = None,
        warehouse_id: Optional[uuid.UUID] = None,
        reporting_month: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> List[Dict[str, Any]]:
        q = (
            db.query(
                Product.id,
                Product.name,
                Product.name_ar,
                SellOutLine.base_unit,
                SellOutTransaction.transaction_type,
                func.sum(SellOutLine.quantity).label("sum_qty"),
                func.sum(SellOutLine.total_value_egp).label("sum_egp"),
            )
            .join(SellOutLine, SellOutLine.product_id == Product.id)
            .join(SellOutTransaction, SellOutTransaction.id == SellOutLine.transaction_id)
        )
        q = SellOutAnalyticsService._apply_scope_and_filters(
            q, current_user, distributor_id=distributor_id, warehouse_id=warehouse_id,
            reporting_month=reporting_month, start_date=start_date, end_date=end_date
        ).group_by(Product.id, Product.name, Product.name_ar, SellOutLine.base_unit, SellOutTransaction.transaction_type)

        product_map: Dict[uuid.UUID, Dict[str, Any]] = {}
        for row in q.all():
            p_id, p_name, p_name_ar, b_unit, t_type, s_qty, s_egp = row
            if p_id not in product_map:
                product_map[p_id] = {
                    "product_id": str(p_id),
                    "product_name": p_name,
                    "product_name_ar": p_name_ar,
                    "base_unit": b_unit,
                    "gross_quantity": Decimal("0"),
                    "returned_quantity": Decimal("0"),
                    "net_quantity": Decimal("0"),
                    "total_value_egp": None,
                    "_has_val": False,
                    "_egp_val": Decimal("0"),
                }
            item = product_map[p_id]
            qty = Decimal(str(s_qty or 0))
            if t_type == "sale":
                item["gross_quantity"] += qty
                if s_egp is not None:
                    item["_has_val"] = True
                    item["_egp_val"] += Decimal(str(s_egp))
            elif t_type == "return":
                item["returned_quantity"] += qty
                if s_egp is not None:
                    item["_has_val"] = True
                    item["_egp_val"] -= Decimal(str(s_egp))

        results = []
        for item in product_map.values():
            item["net_quantity"] = item["gross_quantity"] - item["returned_quantity"]
            if item["_has_val"]:
                item["total_value_egp"] = item["_egp_val"]
            del item["_has_val"]
            del item["_egp_val"]
            results.append(item)

        results.sort(key=lambda x: x["net_quantity"], reverse=True)
        return results

    @staticmethod
    def breakdown_by_distributor(
        db: Session,
        current_user: User,
        reporting_month: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> List[Dict[str, Any]]:
        q = (
            db.query(
                Distributor.id,
                Distributor.name,
                Distributor.code,
                Distributor.governorate,
                SellOutTransaction.transaction_type,
                func.sum(SellOutLine.quantity).label("sum_qty"),
                func.sum(SellOutLine.total_value_egp).label("sum_egp"),
                func.count(func.distinct(SellOutTransaction.id)).label("tx_cnt"),
            )
            .join(SellOutTransaction, SellOutTransaction.distributor_id == Distributor.id)
            .join(SellOutLine, SellOutLine.transaction_id == SellOutTransaction.id)
        )
        q = SellOutAnalyticsService._apply_scope_and_filters(
            q, current_user, reporting_month=reporting_month, start_date=start_date, end_date=end_date
        ).group_by(Distributor.id, Distributor.name, Distributor.code, Distributor.governorate, SellOutTransaction.transaction_type)

        d_map: Dict[uuid.UUID, Dict[str, Any]] = {}
        for row in q.all():
            d_id, d_name, d_code, gov, t_type, s_qty, s_egp, tx_cnt = row
            if d_id not in d_map:
                d_map[d_id] = {
                    "distributor_id": str(d_id),
                    "distributor_name": d_name,
                    "distributor_code": d_code,
                    "governorate": gov,
                    "gross_quantity": Decimal("0"),
                    "returned_quantity": Decimal("0"),
                    "net_quantity": Decimal("0"),
                    "total_value_egp": None,
                    "transactions_count": 0,
                    "_has_val": False,
                    "_egp_val": Decimal("0"),
                }
            item = d_map[d_id]
            qty = Decimal(str(s_qty or 0))
            item["transactions_count"] += (tx_cnt or 0)
            if t_type == "sale":
                item["gross_quantity"] += qty
                if s_egp is not None:
                    item["_has_val"] = True
                    item["_egp_val"] += Decimal(str(s_egp))
            elif t_type == "return":
                item["returned_quantity"] += qty
                if s_egp is not None:
                    item["_has_val"] = True
                    item["_egp_val"] -= Decimal(str(s_egp))

        results = []
        for item in d_map.values():
            item["net_quantity"] = item["gross_quantity"] - item["returned_quantity"]
            if item["_has_val"]:
                item["total_value_egp"] = item["_egp_val"]
            del item["_has_val"]
            del item["_egp_val"]
            results.append(item)

        results.sort(key=lambda x: x["net_quantity"], reverse=True)
        return results

    @staticmethod
    def breakdown_by_warehouse(
        db: Session,
        current_user: User,
        distributor_id: Optional[uuid.UUID] = None,
        reporting_month: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> List[Dict[str, Any]]:
        q = (
            db.query(
                DistributorWarehouse.id,
                DistributorWarehouse.name,
                DistributorWarehouse.code,
                Distributor.name.label("dist_name"),
                DistributorWarehouse.governorate,
                SellOutTransaction.transaction_type,
                func.sum(SellOutLine.quantity).label("sum_qty"),
                func.sum(SellOutLine.total_value_egp).label("sum_egp"),
                func.count(func.distinct(SellOutTransaction.id)).label("tx_cnt"),
            )
            .join(DistributorWarehouse, DistributorWarehouse.id == SellOutTransaction.distributor_warehouse_id)
            .join(Distributor, Distributor.id == DistributorWarehouse.distributor_id)
            .join(SellOutLine, SellOutLine.transaction_id == SellOutTransaction.id)
        )
        q = SellOutAnalyticsService._apply_scope_and_filters(
            q, current_user, distributor_id=distributor_id, reporting_month=reporting_month, start_date=start_date, end_date=end_date
        ).group_by(DistributorWarehouse.id, DistributorWarehouse.name, DistributorWarehouse.code, Distributor.name, DistributorWarehouse.governorate, SellOutTransaction.transaction_type)

        w_map: Dict[uuid.UUID, Dict[str, Any]] = {}
        for row in q.all():
            w_id, w_name, w_code, d_name, gov, t_type, s_qty, s_egp, tx_cnt = row
            if w_id not in w_map:
                w_map[w_id] = {
                    "warehouse_id": str(w_id),
                    "warehouse_name": w_name,
                    "warehouse_code": w_code,
                    "distributor_name": d_name,
                    "governorate": gov,
                    "gross_quantity": Decimal("0"),
                    "returned_quantity": Decimal("0"),
                    "net_quantity": Decimal("0"),
                    "total_value_egp": None,
                    "transactions_count": 0,
                    "_has_val": False,
                    "_egp_val": Decimal("0"),
                }
            item = w_map[w_id]
            qty = Decimal(str(s_qty or 0))
            item["transactions_count"] += (tx_cnt or 0)
            if t_type == "sale":
                item["gross_quantity"] += qty
                if s_egp is not None:
                    item["_has_val"] = True
                    item["_egp_val"] += Decimal(str(s_egp))
            elif t_type == "return":
                item["returned_quantity"] += qty
                if s_egp is not None:
                    item["_has_val"] = True
                    item["_egp_val"] -= Decimal(str(s_egp))

        results = []
        for item in w_map.values():
            item["net_quantity"] = item["gross_quantity"] - item["returned_quantity"]
            if item["_has_val"]:
                item["total_value_egp"] = item["_egp_val"]
            del item["_has_val"]
            del item["_egp_val"]
            results.append(item)

        results.sort(key=lambda x: x["net_quantity"], reverse=True)
        return results

    @staticmethod
    def breakdown_by_rep(
        db: Session,
        current_user: User,
        reporting_month: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> List[Dict[str, Any]]:
        q = (
            db.query(
                User.id,
                User.full_name,
                SellOutTransaction.transaction_type,
                func.sum(SellOutLine.quantity).label("sum_qty"),
                func.sum(SellOutLine.total_value_egp).label("sum_egp"),
                func.count(func.distinct(SellOutTransaction.id)).label("tx_cnt"),
            )
            .join(SellOutTransaction, SellOutTransaction.rep_id == User.id)
            .join(SellOutLine, SellOutLine.transaction_id == SellOutTransaction.id)
        )
        q = SellOutAnalyticsService._apply_scope_and_filters(
            q, current_user, reporting_month=reporting_month, start_date=start_date, end_date=end_date
        ).group_by(User.id, User.full_name, SellOutTransaction.transaction_type)

        r_map: Dict[uuid.UUID, Dict[str, Any]] = {}
        for row in q.all():
            u_id, u_name, t_type, s_qty, s_egp, tx_cnt = row
            if u_id not in r_map:
                r_map[u_id] = {
                    "rep_id": str(u_id),
                    "rep_name": u_name,
                    "gross_quantity": Decimal("0"),
                    "returned_quantity": Decimal("0"),
                    "net_quantity": Decimal("0"),
                    "total_value_egp": None,
                    "transactions_count": 0,
                    "_has_val": False,
                    "_egp_val": Decimal("0"),
                }
            item = r_map[u_id]
            qty = Decimal(str(s_qty or 0))
            item["transactions_count"] += (tx_cnt or 0)
            if t_type == "sale":
                item["gross_quantity"] += qty
                if s_egp is not None:
                    item["_has_val"] = True
                    item["_egp_val"] += Decimal(str(s_egp))
            elif t_type == "return":
                item["returned_quantity"] += qty
                if s_egp is not None:
                    item["_has_val"] = True
                    item["_egp_val"] -= Decimal(str(s_egp))

        results = []
        for item in r_map.values():
            item["net_quantity"] = item["gross_quantity"] - item["returned_quantity"]
            if item["_has_val"]:
                item["total_value_egp"] = item["_egp_val"]
            del item["_has_val"]
            del item["_egp_val"]
            results.append(item)

        results.sort(key=lambda x: x["net_quantity"], reverse=True)
        return results

    @staticmethod
    def breakdown_by_territory(
        db: Session,
        current_user: User,
        reporting_month: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> List[Dict[str, Any]]:
        q = (
            db.query(
                Territory.id,
                Territory.name,
                SellOutTransaction.transaction_type,
                func.sum(SellOutLine.quantity).label("sum_qty"),
                func.sum(SellOutLine.total_value_egp).label("sum_egp"),
                func.count(func.distinct(SellOutTransaction.id)).label("tx_cnt"),
            )
            .outerjoin(Territory, Territory.id == SellOutTransaction.territory_id)
            .join(SellOutLine, SellOutLine.transaction_id == SellOutTransaction.id)
        )
        q = SellOutAnalyticsService._apply_scope_and_filters(
            q, current_user, reporting_month=reporting_month, start_date=start_date, end_date=end_date
        ).group_by(Territory.id, Territory.name, SellOutTransaction.transaction_type)

        t_map: Dict[Optional[uuid.UUID], Dict[str, Any]] = {}
        for row in q.all():
            t_id, t_name, t_type, s_qty, s_egp, tx_cnt = row
            key = t_id
            if key not in t_map:
                t_map[key] = {
                    "territory_id": str(t_id) if t_id else None,
                    "territory_name": t_name or "Unassigned Territory",
                    "gross_quantity": Decimal("0"),
                    "returned_quantity": Decimal("0"),
                    "net_quantity": Decimal("0"),
                    "total_value_egp": None,
                    "transactions_count": 0,
                    "_has_val": False,
                    "_egp_val": Decimal("0"),
                }
            item = t_map[key]
            qty = Decimal(str(s_qty or 0))
            item["transactions_count"] += (tx_cnt or 0)
            if t_type == "sale":
                item["gross_quantity"] += qty
                if s_egp is not None:
                    item["_has_val"] = True
                    item["_egp_val"] += Decimal(str(s_egp))
            elif t_type == "return":
                item["returned_quantity"] += qty
                if s_egp is not None:
                    item["_has_val"] = True
                    item["_egp_val"] -= Decimal(str(s_egp))

        results = []
        for item in t_map.values():
            item["net_quantity"] = item["gross_quantity"] - item["returned_quantity"]
            if item["_has_val"]:
                item["total_value_egp"] = item["_egp_val"]
            del item["_has_val"]
            del item["_egp_val"]
            results.append(item)

        results.sort(key=lambda x: x["net_quantity"], reverse=True)
        return results
