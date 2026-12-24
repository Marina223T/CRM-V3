import logging
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased, selectinload

from app.models.audit_log import AuditLog
from app.models.inventory import (
    Batch,
    BumStockBalance,
    RepStockAllocation,
    RepStockBalance,
    RepStockDeduction,
    StockBalance,
    StockMovement,
    StockRelease,
    WarehouseTransfer,
)
from app.models.product import Product
from app.models.product_packaging import ProductPackaging
from app.models.user import User
from app.models.warehouse import Warehouse, WarehouseUserAssignment
from app.schemas.inventory import (
    BatchCreate,
    BumStockReleaseCreate,
    BumToRepReleaseCreate,
    RepStockAllocationCreate,
    StockMovementAdjustmentCreate,
    StockMovementIssueCreate,
    StockMovementReceiptCreate,
    WarehouseAssignUserRequest,
    WarehouseCreate,
    WarehouseTransferCreate,
    WarehouseUpdate,
)
from app.services.audit_service import log_action

logger = logging.getLogger("navigen.inventory")


class WarehouseService:
    @staticmethod
    def get_accessible_warehouse_ids(db: Session, current_user: User) -> Optional[List[uuid.UUID]]:
        """
        Determine which warehouse IDs the user has access to based on their role:
        - Admin: None (unrestricted, access all warehouses).
        - Business Unit Manager: Warehouses assigned to them or in their assigned regions.
        - First Line Manager: Warehouses where they are manager or assigned.
        - Rep: Warehouses they are assigned to (e.g. rep depot/buffer).
        """
        if current_user.role == "admin":
            return None  # Unrestricted

        # Find directly assigned warehouses
        assigned_q = db.query(WarehouseUserAssignment.warehouse_id).filter(
            WarehouseUserAssignment.user_id == current_user.id
        )
        assigned_ids = {row[0] for row in assigned_q.all()}

        # Warehouses where user is manager
        managed_q = db.query(Warehouse.id).filter(Warehouse.manager_id == current_user.id)
        for row in managed_q.all():
            assigned_ids.add(row[0])

        # If BUM / FLM has territory region matching warehouse governorate/area
        if current_user.region:
            reg_q = db.query(Warehouse.id).filter(
                or_(
                    Warehouse.area == current_user.region,
                    Warehouse.governorate == current_user.region,
                )
            )
            for row in reg_q.all():
                assigned_ids.add(row[0])

        return list(assigned_ids)

    @staticmethod
    def list_warehouses(
        db: Session,
        current_user: User,
        search: Optional[str] = None,
        area: Optional[str] = None,
        warehouse_status: Optional[str] = None,
        active_only: bool = False,
        page: int = 1,
        page_size: int = 50,
    ) -> Tuple[List[Dict[str, Any]], int]:
        accessible_ids = WarehouseService.get_accessible_warehouse_ids(db, current_user)
        
        query = db.query(Warehouse)
        if accessible_ids is not None:
            query = query.filter(Warehouse.id.in_(accessible_ids))

        if active_only:
            query = query.filter(Warehouse.is_active.is_(True))

        if area and area != "All areas":
            query = query.filter(
                or_(
                    Warehouse.area.ilike(f"%{area}%"),
                    Warehouse.area_ar.ilike(f"%{area}%"),
                    Warehouse.governorate.ilike(f"%{area}%"),
                    Warehouse.governorate_ar.ilike(f"%{area}%"),
                )
            )

        if warehouse_status and warehouse_status != "All statuses":
            query = query.filter(Warehouse.status.ilike(warehouse_status))

        if search and search.strip():
            s = f"%{search.strip().lower()}%"
            query = query.filter(
                or_(
                    func.lower(Warehouse.name).like(s),
                    func.lower(Warehouse.name_ar).like(s),
                    func.lower(Warehouse.code).like(s),
                    func.lower(Warehouse.area).like(s),
                    func.lower(Warehouse.governorate).like(s),
                )
            )

        total = query.count()
        warehouses = (
            query.order_by(Warehouse.name.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        results = []
        for wh in warehouses:
            # Aggregate stats (authoritative: exclude batchless aggregate rows when batch rows exist)
            sb_batch = aliased(StockBalance)
            has_batch_row = exists().where(
                and_(
                    sb_batch.warehouse_id == StockBalance.warehouse_id,
                    sb_batch.product_id == StockBalance.product_id,
                    sb_batch.batch_id.is_not(None),
                )
            )
            stock_stats = db.query(
                func.count(func.distinct(StockBalance.product_id)),
                func.coalesce(func.sum(StockBalance.quantity), 0),
            ).filter(
                StockBalance.warehouse_id == wh.id,
                or_(StockBalance.batch_id.is_not(None), ~has_batch_row),
            ).first()

            item = {
                "id": wh.id,
                "code": wh.code,
                "name": wh.name,
                "name_ar": wh.name_ar,
                "warehouse_type": wh.warehouse_type,
                "status": wh.status,
                "area": wh.area,
                "area_ar": wh.area_ar,
                "governorate": wh.governorate,
                "governorate_ar": wh.governorate_ar,
                "address": wh.address,
                "address_ar": wh.address_ar,
                "capacity_units": wh.capacity_units,
                "temperature_type": wh.temperature_type,
                "phone": wh.phone,
                "email": wh.email,
                "notes": wh.notes,
                "manager_id": wh.manager_id,
                "manager_name": wh.manager.full_name if wh.manager else None,
                "is_active": wh.is_active,
                "created_at": wh.created_at,
                "updated_at": wh.updated_at,
                "total_products_count": stock_stats[0] if stock_stats else 0,
                "total_units_stored": Decimal(str(stock_stats[1])) if stock_stats else Decimal("0"),
            }
            results.append(item)

        return results, total

    @staticmethod
    def get_warehouse_detail(db: Session, warehouse_id: uuid.UUID, current_user: User) -> Dict[str, Any]:
        accessible_ids = WarehouseService.get_accessible_warehouse_ids(db, current_user)
        if accessible_ids is not None and warehouse_id not in accessible_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to view this warehouse.",
            )

        wh = db.query(Warehouse).filter(Warehouse.id == warehouse_id).first()
        if not wh:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found.")

        # Aggregate stats (authoritative: exclude batchless aggregate rows when batch rows exist)
        sb_batch = aliased(StockBalance)
        has_batch_row = exists().where(
            and_(
                sb_batch.warehouse_id == StockBalance.warehouse_id,
                sb_batch.product_id == StockBalance.product_id,
                sb_batch.batch_id.is_not(None),
            )
        )
        stock_stats = db.query(
            func.count(func.distinct(StockBalance.product_id)),
            func.coalesce(func.sum(StockBalance.quantity), 0),
        ).filter(
            StockBalance.warehouse_id == wh.id,
            or_(StockBalance.batch_id.is_not(None), ~has_batch_row),
        ).first()

        assignments = (
            db.query(WarehouseUserAssignment)
            .filter(WarehouseUserAssignment.warehouse_id == wh.id)
            .all()
        )
        user_assignments = [
            {
                "id": a.id,
                "warehouse_id": a.warehouse_id,
                "user_id": a.user_id,
                "user_name": a.user.full_name if a.user else None,
                "user_email": a.user.email if a.user else None,
                "user_role": a.user.role if a.user else None,
                "role_in_warehouse": a.role_in_warehouse,
                "assigned_at": a.assigned_at,
            }
            for a in assignments
        ]

        return {
            "id": wh.id,
            "code": wh.code,
            "name": wh.name,
            "name_ar": wh.name_ar,
            "warehouse_type": wh.warehouse_type,
            "status": wh.status,
            "area": wh.area,
            "area_ar": wh.area_ar,
            "governorate": wh.governorate,
            "governorate_ar": wh.governorate_ar,
            "address": wh.address,
            "address_ar": wh.address_ar,
            "capacity_units": wh.capacity_units,
            "temperature_type": wh.temperature_type,
            "phone": wh.phone,
            "email": wh.email,
            "notes": wh.notes,
            "manager_id": wh.manager_id,
            "manager_name": wh.manager.full_name if wh.manager else None,
            "is_active": wh.is_active,
            "created_at": wh.created_at,
            "updated_at": wh.updated_at,
            "total_products_count": stock_stats[0] if stock_stats else 0,
            "total_units_stored": Decimal(str(stock_stats[1])) if stock_stats else Decimal("0"),
            "user_assignments": user_assignments,
        }

    @staticmethod
    def create_warehouse(db: Session, data: WarehouseCreate, actor: User, ip: Optional[str] = None) -> Warehouse:
        if actor.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator role required.")

        # Check duplicate code
        exists = db.query(Warehouse).filter(func.lower(Warehouse.code) == data.code.strip().lower()).first()
        if exists:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Warehouse code '{data.code}' is already registered.",
            )

        # Check duplicate active name
        exists_name = db.query(Warehouse).filter(
            func.lower(Warehouse.name) == data.name.strip().lower(),
            Warehouse.is_active.is_(True),
        ).first()
        if exists_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"An active warehouse with name '{data.name}' already exists.",
            )

        wh = Warehouse(
            code=data.code.strip().upper(),
            name=data.name.strip(),
            name_ar=data.name_ar.strip() if data.name_ar else None,
            warehouse_type=data.warehouse_type,
            status=data.status,
            area=data.area,
            area_ar=data.area_ar,
            governorate=data.governorate,
            governorate_ar=data.governorate_ar,
            address=data.address,
            address_ar=data.address_ar,
            capacity_units=data.capacity_units,
            temperature_type=data.temperature_type,
            phone=data.phone,
            email=data.email,
            notes=data.notes,
            manager_id=data.manager_id,
        )
        db.add(wh)
        db.flush()

        log_action(
            db=db,
            action="WAREHOUSE_CREATE",
            actor_id=actor.id,
            target_type="warehouse",
            target_id=str(wh.id),
            new_value={"code": wh.code, "name": wh.name, "status": wh.status},
            ip_address=ip,
        )
        db.commit()
        db.refresh(wh)
        return wh

    @staticmethod
    def update_warehouse(
        db: Session,
        warehouse_id: uuid.UUID,
        data: WarehouseUpdate,
        actor: User,
        ip: Optional[str] = None,
    ) -> Warehouse:
        if actor.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator role required.")

        wh = db.query(Warehouse).filter(Warehouse.id == warehouse_id).first()
        if not wh:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found.")

        old_val = {"code": wh.code, "name": wh.name, "status": wh.status, "is_active": wh.is_active}

        if data.code is not None and data.code.strip().lower() != wh.code.lower():
            dup = db.query(Warehouse).filter(
                func.lower(Warehouse.code) == data.code.strip().lower(),
                Warehouse.id != wh.id,
            ).first()
            if dup:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Warehouse code '{data.code}' is already used.",
                )
            wh.code = data.code.strip().upper()

        if data.name is not None and data.name.strip().lower() != wh.name.lower():
            dup_n = db.query(Warehouse).filter(
                func.lower(Warehouse.name) == data.name.strip().lower(),
                Warehouse.id != wh.id,
                Warehouse.is_active.is_(True),
            ).first()
            if dup_n:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Warehouse name '{data.name}' is already used.",
                )
            wh.name = data.name.strip()

        if data.name_ar is not None:
            wh.name_ar = data.name_ar.strip() if data.name_ar else None
        if data.warehouse_type is not None:
            wh.warehouse_type = data.warehouse_type
        if data.status is not None:
            wh.status = data.status
        if data.area is not None:
            wh.area = data.area
        if data.area_ar is not None:
            wh.area_ar = data.area_ar
        if data.governorate is not None:
            wh.governorate = data.governorate
        if data.governorate_ar is not None:
            wh.governorate_ar = data.governorate_ar
        if data.address is not None:
            wh.address = data.address
        if data.address_ar is not None:
            wh.address_ar = data.address_ar
        if data.capacity_units is not None:
            wh.capacity_units = data.capacity_units
        if data.temperature_type is not None:
            wh.temperature_type = data.temperature_type
        if data.phone is not None:
            wh.phone = data.phone
        if data.email is not None:
            wh.email = data.email
        if data.notes is not None:
            wh.notes = data.notes
        if data.manager_id is not None:
            wh.manager_id = data.manager_id
        if data.is_active is not None:
            wh.is_active = data.is_active

        wh.updated_at = datetime.now(timezone.utc)
        db.flush()

        log_action(
            db=db,
            action="WAREHOUSE_UPDATE",
            actor_id=actor.id,
            target_type="warehouse",
            target_id=str(wh.id),
            old_value=old_val,
            new_value={"code": wh.code, "name": wh.name, "status": wh.status, "is_active": wh.is_active},
            ip_address=ip,
        )
        db.commit()
        db.refresh(wh)
        return wh

    @staticmethod
    def assign_user(
        db: Session,
        warehouse_id: uuid.UUID,
        data: WarehouseAssignUserRequest,
        actor: User,
        ip: Optional[str] = None,
    ) -> WarehouseUserAssignment:
        if actor.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator role required.")

        wh = db.query(Warehouse).filter(Warehouse.id == warehouse_id).first()
        if not wh:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found.")

        target_user = db.query(User).filter(User.id == data.user_id).first()
        if not target_user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

        existing = db.query(WarehouseUserAssignment).filter(
            WarehouseUserAssignment.warehouse_id == warehouse_id,
            WarehouseUserAssignment.user_id == data.user_id,
        ).first()

        if existing:
            existing.role_in_warehouse = data.role_in_warehouse
            db.flush()
            assignment = existing
        else:
            assignment = WarehouseUserAssignment(
                warehouse_id=warehouse_id,
                user_id=data.user_id,
                role_in_warehouse=data.role_in_warehouse,
                assigned_by_id=actor.id,
            )
            db.add(assignment)
            db.flush()

        log_action(
            db=db,
            action="WAREHOUSE_ASSIGN_USER",
            actor_id=actor.id,
            target_type="warehouse_assignment",
            target_id=str(assignment.id),
            new_value={"warehouse_id": str(warehouse_id), "user_id": str(data.user_id), "role": data.role_in_warehouse},
            ip_address=ip,
        )
        db.commit()
        db.refresh(assignment)
        return assignment

    @staticmethod
    def unassign_user(
        db: Session,
        warehouse_id: uuid.UUID,
        user_id: uuid.UUID,
        actor: User,
        ip: Optional[str] = None,
    ):
        if actor.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator role required.")

        assignment = db.query(WarehouseUserAssignment).filter(
            WarehouseUserAssignment.warehouse_id == warehouse_id,
            WarehouseUserAssignment.user_id == user_id,
        ).first()
        if not assignment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found.")

        db.delete(assignment)
        db.flush()

        log_action(
            db=db,
            action="WAREHOUSE_UNASSIGN_USER",
            actor_id=actor.id,
            target_type="warehouse_assignment",
            target_id=str(assignment.id),
            old_value={"warehouse_id": str(warehouse_id), "user_id": str(user_id)},
            ip_address=ip,
        )
        db.commit()


# ─── Inventory & Ledger Concurrency Service ──────────────────────────────────

class InventoryService:
    @staticmethod
    def get_or_create_batch(
        db: Session,
        product_id: uuid.UUID,
        batch_number: str,
        expiry_date: date,
        actor: User,
    ) -> Batch:
        clean_num = batch_number.strip().upper()
        batch = db.query(Batch).filter(
            Batch.product_id == product_id,
            Batch.batch_number == clean_num,
        ).first()

        if not batch:
            batch = Batch(
                product_id=product_id,
                batch_number=clean_num,
                expiry_date=expiry_date,
                status="healthy",
            )
            db.add(batch)
            db.flush()
        return batch

    @staticmethod
    def convert_to_base_units(
        db: Session,
        product_id: uuid.UUID,
        packaging_id: Optional[uuid.UUID],
        package_quantity: Decimal,
    ) -> Tuple[Decimal, str]:
        """
        Converts package quantity to normalized base unit quantity using ProductPackaging.
        Never uses float; uses exact Decimal calculations.
        """
        if packaging_id:
            pkg = db.query(ProductPackaging).filter(
                ProductPackaging.id == packaging_id,
                ProductPackaging.product_id == product_id,
            ).first()
            if not pkg:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid packaging selected for this product.",
                )
            base_qty = package_quantity * Decimal(str(pkg.conversion_factor))
            return base_qty, pkg.base_unit

        # Fallback to default packaging of product or 1:1 "unit"
        default_pkg = db.query(ProductPackaging).filter(
            ProductPackaging.product_id == product_id,
            ProductPackaging.is_default.is_(True),
        ).first()
        if default_pkg:
            base_qty = package_quantity * Decimal(str(default_pkg.conversion_factor))
            return base_qty, default_pkg.base_unit

        return package_quantity, "unit"

    @staticmethod
    def lock_and_get_balance(
        db: Session,
        warehouse_id: uuid.UUID,
        product_id: uuid.UUID,
        batch_id: Optional[uuid.UUID] = None,
        create_if_missing: bool = True,
    ) -> StockBalance:
        """
        Critical Concurrency Protection:
        Uses SELECT ... FOR UPDATE to lock the specific stock balance row in PostgreSQL.
        Prevents race conditions between concurrent issues/transfers.
        """
        stmt = (
            select(StockBalance)
            .where(
                StockBalance.warehouse_id == warehouse_id,
                StockBalance.product_id == product_id,
                StockBalance.batch_id == batch_id if batch_id is not None else StockBalance.batch_id.is_(None),
            )
            .with_for_update()
        )
        balance = db.execute(stmt).scalars().first()

        if not balance and create_if_missing:
            # Create a zero-balance row
            balance = StockBalance(
                warehouse_id=warehouse_id,
                product_id=product_id,
                batch_id=batch_id,
                quantity=Decimal("0.0000"),
                reserved_quantity=Decimal("0.0000"),
                base_unit="unit",
                min_threshold=Decimal("0.0000"),
            )
            db.add(balance)
            db.flush()
            # Lock the newly created balance
            balance = db.execute(stmt).scalars().first()

        return balance

    @staticmethod
    def record_receipt(
        db: Session,
        data: StockMovementReceiptCreate,
        actor: User,
        ip: Optional[str] = None,
        commit: bool = True,
    ) -> StockMovement:
        """
        Record real stock receipt:
        - Validates warehouse & product.
        - Captures batch & expiry if provided.
        - Converts package quantity to base unit.
        - Locks destination stock balance row FOR UPDATE.
        - Transactionally adds immutable StockMovement and increments balance.
        """
        if data.idempotency_key:
            dup = db.query(StockMovement).filter(StockMovement.idempotency_key == data.idempotency_key).first()
            if dup:
                return dup

        wh = db.query(Warehouse).filter(Warehouse.id == data.destination_warehouse_id).first()
        if not wh or not wh.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Destination warehouse is invalid or inactive.")

        product = db.query(Product).filter(Product.id == data.product_id).first()
        if not product or not product.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Product is invalid or inactive.")

        batch_id = None
        if data.batch_number and data.batch_number.strip():
            if not data.expiry_date:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Expiry date is required when batch number is specified.")
            batch = InventoryService.get_or_create_batch(
                db=db,
                product_id=product.id,
                batch_number=data.batch_number,
                expiry_date=data.expiry_date,
                actor=actor,
            )
            batch_id = batch.id

        base_qty, base_unit = InventoryService.convert_to_base_units(
            db, product.id, data.packaging_id, data.quantity
        )

        # Concurrency Lock on destination balance
        balance = InventoryService.lock_and_get_balance(
            db, wh.id, product.id, batch_id=batch_id, create_if_missing=True
        )
        balance.quantity += base_qty
        balance.base_unit = base_unit
        balance.updated_at = datetime.now(timezone.utc)

        # Also maintain a tổng batch-less balance row for rapid lookups if batch was specified
        if batch_id is not None:
            tot_balance = InventoryService.lock_and_get_balance(
                db, wh.id, product.id, batch_id=None, create_if_missing=True
            )
            tot_balance.quantity += base_qty
            tot_balance.base_unit = base_unit
            tot_balance.updated_at = datetime.now(timezone.utc)

        movement = StockMovement(
            movement_type="receipt",
            product_id=product.id,
            batch_id=batch_id,
            packaging_id=data.packaging_id,
            source_warehouse_id=None,
            destination_warehouse_id=wh.id,
            package_quantity=data.quantity,
            quantity=base_qty,
            base_unit=base_unit,
            reference_number=data.reference_number,
            idempotency_key=data.idempotency_key,
            reason=data.reason or "Stock Receipt",
            notes=data.notes,
            actor_id=actor.id,
        )
        db.add(movement)
        db.flush()

        log_action(
            db=db,
            action="STOCK_RECEIPT",
            actor_id=actor.id,
            target_type="stock_movement",
            target_id=str(movement.id),
            new_value={
                "product_id": str(product.id),
                "destination_warehouse_id": str(wh.id),
                "quantity": str(base_qty),
                "batch_id": str(batch_id) if batch_id else None,
            },
            ip_address=ip,
        )

        if commit:
            db.commit()
            db.refresh(movement)
        else:
            db.flush()
        return movement

    @staticmethod
    def record_issue(
        db: Session,
        data: StockMovementIssueCreate,
        actor: User,
        ip: Optional[str] = None,
        commit: bool = True,
    ) -> StockMovement:
        """
        Record real stock issue:
        - Validates source warehouse, product, and batch.
        - Prevents negative stock via FOR UPDATE row locking and available balance checks.
        - Prevents issuing expired batches.
        - Deducts stock and records immutable StockMovement.
        """
        if data.idempotency_key:
            dup = db.query(StockMovement).filter(StockMovement.idempotency_key == data.idempotency_key).first()
            if dup:
                return dup

        wh = db.query(Warehouse).filter(Warehouse.id == data.source_warehouse_id).first()
        if not wh or not wh.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Source warehouse is invalid or inactive.")

        product = db.query(Product).filter(Product.id == data.product_id).first()
        if not product or not product.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Product is invalid or inactive.")

        if data.batch_id:
            batch = db.query(Batch).filter(Batch.id == data.batch_id, Batch.product_id == product.id).first()
            if not batch:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Selected batch is invalid.")
            if batch.expiry_date <= date.today():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot issue expired batch (expired on {batch.expiry_date}).",
                )
            if batch.status in ("quarantined", "damaged", "expired"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot issue batch '{batch.batch_number}' with status '{batch.status}'.",
                )

        base_qty, base_unit = InventoryService.convert_to_base_units(
            db, product.id, data.packaging_id, data.quantity
        )

        # Concurrency Lock on source balance
        balance = InventoryService.lock_and_get_balance(
            db, wh.id, product.id, batch_id=data.batch_id, create_if_missing=False
        )
        if not balance:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No stock found for this item in source warehouse.")

        available = balance.quantity - balance.reserved_quantity
        if available < base_qty:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Insufficient available stock ({available} {balance.base_unit} available, requested {base_qty}).",
            )

        balance.quantity -= base_qty
        balance.updated_at = datetime.now(timezone.utc)

        # If batch balance was deducted, also deduct aggregate row
        if data.batch_id is not None:
            tot_balance = InventoryService.lock_and_get_balance(
                db, wh.id, product.id, batch_id=None, create_if_missing=False
            )
            if tot_balance:
                tot_balance.quantity = max(Decimal("0.0000"), tot_balance.quantity - base_qty)
                tot_balance.updated_at = datetime.now(timezone.utc)

        movement = StockMovement(
            movement_type="issue",
            product_id=product.id,
            batch_id=data.batch_id,
            packaging_id=data.packaging_id,
            source_warehouse_id=wh.id,
            destination_warehouse_id=None,
            package_quantity=data.quantity,
            quantity=-base_qty,  # Negative for issue ledger
            base_unit=base_unit,
            reference_number=data.reference_number,
            idempotency_key=data.idempotency_key,
            reason=data.reason,
            notes=data.notes,
            actor_id=actor.id,
        )
        db.add(movement)
        db.flush()

        log_action(
            db=db,
            action="STOCK_ISSUE",
            actor_id=actor.id,
            target_type="stock_movement",
            target_id=str(movement.id),
            new_value={
                "product_id": str(product.id),
                "source_warehouse_id": str(wh.id),
                "quantity": str(base_qty),
                "batch_id": str(data.batch_id) if data.batch_id else None,
                "reason": data.reason,
            },
            ip_address=ip,
        )

        if commit:
            db.commit()
            db.refresh(movement)
        else:
            db.flush()
        return movement

    @staticmethod
    def transfer_stock(
        db: Session,
        data: WarehouseTransferCreate,
        actor: User,
        ip: Optional[str] = None,
    ) -> WarehouseTransfer:
        """
        Real warehouse-to-warehouse transfer with Deadlock-free Concurrency Protection:
        1. Source != Destination.
        2. Sorted UUID locking order to eliminate deadlock risks on concurrent opposite transfers.
        3. Row-level FOR UPDATE locking.
        4. Atomic source deduction and destination addition.
        5. Linked StockMovement entries with transfer_id.
        """
        if data.source_warehouse_id == data.destination_warehouse_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Source and destination warehouses cannot be the same.",
            )

        src_wh = db.query(Warehouse).filter(Warehouse.id == data.source_warehouse_id).first()
        dst_wh = db.query(Warehouse).filter(Warehouse.id == data.destination_warehouse_id).first()
        if not src_wh or not src_wh.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Source warehouse is invalid or inactive.")
        if not dst_wh or not dst_wh.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Destination warehouse is invalid or inactive.")

        product = db.query(Product).filter(Product.id == data.product_id).first()
        if not product or not product.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Product is invalid or inactive.")

        if data.batch_id:
            batch = db.query(Batch).filter(Batch.id == data.batch_id, Batch.product_id == product.id).first()
            if not batch:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Batch is invalid.")
            if batch.expiry_date <= date.today():
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot transfer expired batch.")
            if batch.status in ("quarantined", "damaged", "expired"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot transfer batch '{batch.batch_number}' with status '{batch.status}'.",
                )

        base_qty, base_unit = InventoryService.convert_to_base_units(
            db, product.id, data.packaging_id, data.quantity
        )

        # Consistent lock ordering by Warehouse UUID to prevent deadlocks:
        first_wh_id, second_wh_id = sorted([src_wh.id, dst_wh.id])
        
        # Lock first
        first_bal = InventoryService.lock_and_get_balance(
            db, first_wh_id, product.id, batch_id=data.batch_id, create_if_missing=True
        )
        # Lock second
        second_bal = InventoryService.lock_and_get_balance(
            db, second_wh_id, product.id, batch_id=data.batch_id, create_if_missing=True
        )

        src_bal = first_bal if src_wh.id == first_wh_id else second_bal
        dst_bal = second_bal if src_wh.id == first_wh_id else first_bal

        available = src_bal.quantity - src_bal.reserved_quantity
        if available < base_qty:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Insufficient stock in source warehouse ({available} {src_bal.base_unit} available, requested {base_qty}).",
            )

        # Deduct from source, add to destination
        src_bal.quantity -= base_qty
        src_bal.updated_at = datetime.now(timezone.utc)

        dst_bal.quantity += base_qty
        dst_bal.base_unit = base_unit
        dst_bal.updated_at = datetime.now(timezone.utc)

        # Aggregate row sync if batch transfer
        if data.batch_id is not None:
            src_tot = InventoryService.lock_and_get_balance(db, src_wh.id, product.id, batch_id=None, create_if_missing=False)
            if src_tot:
                src_tot.quantity = max(Decimal("0.0000"), src_tot.quantity - base_qty)
                src_tot.updated_at = datetime.now(timezone.utc)

            dst_tot = InventoryService.lock_and_get_balance(db, dst_wh.id, product.id, batch_id=None, create_if_missing=True)
            dst_tot.quantity += base_qty
            dst_tot.base_unit = base_unit
            dst_tot.updated_at = datetime.now(timezone.utc)

        transfer_number = f"TRF-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
        transfer = WarehouseTransfer(
            transfer_number=transfer_number,
            source_warehouse_id=src_wh.id,
            destination_warehouse_id=dst_wh.id,
            product_id=product.id,
            batch_id=data.batch_id,
            packaging_id=data.packaging_id,
            package_quantity=data.quantity,
            quantity=base_qty,
            base_unit=base_unit,
            status="completed",
            reason=data.reason or "Inter-warehouse stock transfer",
            notes=data.notes,
            created_by_id=actor.id,
            approved_by_id=actor.id,
            posted_at=datetime.now(timezone.utc),
        )
        db.add(transfer)
        db.flush()

        # Record atomic movement out and movement in
        out_movement = StockMovement(
            movement_type="transfer",
            product_id=product.id,
            batch_id=data.batch_id,
            packaging_id=data.packaging_id,
            source_warehouse_id=src_wh.id,
            destination_warehouse_id=dst_wh.id,
            package_quantity=data.quantity,
            quantity=-base_qty,
            base_unit=base_unit,
            transfer_id=transfer.id,
            reference_number=transfer_number,
            reason=data.reason or "Transfer Out",
            notes=data.notes,
            actor_id=actor.id,
        )
        in_movement = StockMovement(
            movement_type="transfer",
            product_id=product.id,
            batch_id=data.batch_id,
            packaging_id=data.packaging_id,
            source_warehouse_id=src_wh.id,
            destination_warehouse_id=dst_wh.id,
            package_quantity=data.quantity,
            quantity=base_qty,
            base_unit=base_unit,
            transfer_id=transfer.id,
            reference_number=transfer_number,
            reason=data.reason or "Transfer In",
            notes=data.notes,
            actor_id=actor.id,
        )
        db.add(out_movement)
        db.add(in_movement)
        db.flush()

        log_action(
            db=db,
            action="WAREHOUSE_TRANSFER",
            actor_id=actor.id,
            target_type="warehouse_transfer",
            target_id=str(transfer.id),
            new_value={
                "transfer_number": transfer_number,
                "source_warehouse_id": str(src_wh.id),
                "destination_warehouse_id": str(dst_wh.id),
                "quantity": str(base_qty),
                "product_id": str(product.id),
            },
            ip_address=ip,
        )

        db.commit()
        db.refresh(transfer)
        return transfer

    @staticmethod
    def adjust_stock(
        db: Session,
        data: StockMovementAdjustmentCreate,
        actor: User,
        ip: Optional[str] = None,
        commit: bool = True,
    ) -> StockMovement:
        """
        Controlled inventory adjustment:
        - Admin or authorized supervisor only.
        - Compares previous balance with new target quantity.
        - Calculates exact difference.
        - Prevents silent replacement: creates an adjustment StockMovement record.
        - Updates materialized balance.
        """
        if actor.role not in ("admin", "business_unit_manager"):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied to perform stock adjustments.")

        if not data.reason or len(data.reason.strip()) < 2:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Adjustment reason is mandatory.")

        wh = db.query(Warehouse).filter(Warehouse.id == data.warehouse_id).first()
        if not wh or not wh.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Warehouse is invalid or inactive.")

        product = db.query(Product).filter(Product.id == data.product_id).first()
        if not product or not product.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Product is invalid or inactive.")

        # Concurrency Lock on target balance
        balance = InventoryService.lock_and_get_balance(
            db, wh.id, product.id, batch_id=data.batch_id, create_if_missing=True
        )

        previous_quantity = balance.quantity
        diff = data.new_quantity - previous_quantity

        if diff == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Target quantity ({data.new_quantity}) equals current stock balance.",
            )

        balance.quantity = data.new_quantity
        balance.updated_at = datetime.now(timezone.utc)

        # Sync batchless total if batch balance adjusted
        if data.batch_id is not None:
            tot = InventoryService.lock_and_get_balance(db, wh.id, product.id, batch_id=None, create_if_missing=True)
            tot.quantity = max(Decimal("0.0000"), tot.quantity + diff)
            tot.updated_at = datetime.now(timezone.utc)

        movement = StockMovement(
            movement_type="adjustment",
            product_id=product.id,
            batch_id=data.batch_id,
            source_warehouse_id=wh.id if diff < 0 else None,
            destination_warehouse_id=wh.id if diff > 0 else None,
            package_quantity=diff,
            quantity=diff,
            base_unit=balance.base_unit,
            reference_number=f"ADJ-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
            reason=data.reason.strip(),
            notes=data.notes,
            actor_id=actor.id,
        )
        db.add(movement)
        db.flush()

        log_action(
            db=db,
            action="STOCK_ADJUSTMENT",
            actor_id=actor.id,
            target_type="stock_movement",
            target_id=str(movement.id),
            old_value={"previous_quantity": str(previous_quantity)},
            new_value={"new_quantity": str(data.new_quantity), "difference": str(diff), "reason": data.reason},
            ip_address=ip,
        )

        if commit:
            db.commit()
            db.refresh(movement)
        else:
            db.flush()
        return movement

    @staticmethod
    def reverse_movement(
        db: Session,
        movement_id: uuid.UUID,
        reason: str,
        actor: User,
        ip: Optional[str] = None,
        commit: bool = True,
    ) -> StockMovement:
        """
        Reverses an already-posted movement:
        - Never silently overwrites or deletes the original movement.
        - Marks original as is_reversed = True.
        - Generates inverse reversal movement and links them.
        - Adjusts stock balances transactionally under FOR UPDATE locks.
        """
        if actor.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only administrators can reverse stock movements.")

        orig = db.query(StockMovement).filter(StockMovement.id == movement_id).first()
        if not orig:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Movement not found.")
        if orig.is_reversed:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Movement is already reversed.")
        if orig.movement_type == "reversal":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot reverse a reversal movement.")

        inverse_qty = -orig.quantity
        target_field = (
            "quarantine_quantity"
            if orig.movement_type == "return_quarantine_receipt"
            else "damaged_quantity"
            if orig.movement_type == "return_damaged"
            else "quantity"
        )

        # Adjust balances under lock
        if orig.destination_warehouse_id:
            dst_bal = InventoryService.lock_and_get_balance(
                db, orig.destination_warehouse_id, orig.product_id, batch_id=orig.batch_id, create_if_missing=False
            )
            if dst_bal:
                cur_val = getattr(dst_bal, target_field)
                if cur_val < orig.quantity and orig.quantity > 0:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Cannot reverse: insufficient {target_field} in destination warehouse.",
                    )
                setattr(dst_bal, target_field, cur_val - orig.quantity)
                # Return disposition reversals restore quarantine_quantity on the same warehouse balance
                if orig.movement_type in ("return_release_saleable", "return_damaged"):
                    dst_bal.quarantine_quantity += orig.quantity
                dst_bal.updated_at = datetime.now(timezone.utc)
                if orig.batch_id is not None:
                    dst_tot = InventoryService.lock_and_get_balance(
                        db, orig.destination_warehouse_id, orig.product_id, batch_id=None, create_if_missing=False
                    )
                    if dst_tot:
                        tot_val = getattr(dst_tot, target_field)
                        setattr(dst_tot, target_field, max(Decimal("0.0000"), tot_val - orig.quantity))
                        if orig.movement_type in ("return_release_saleable", "return_damaged"):
                            dst_tot.quarantine_quantity += orig.quantity
                        dst_tot.updated_at = datetime.now(timezone.utc)

        if orig.source_warehouse_id:
            src_bal = InventoryService.lock_and_get_balance(
                db, orig.source_warehouse_id, orig.product_id, batch_id=orig.batch_id, create_if_missing=True
            )
            # Inverse of negative issue quantity is positive restore
            setattr(src_bal, target_field, getattr(src_bal, target_field) + abs(orig.quantity))
            src_bal.updated_at = datetime.now(timezone.utc)
            if orig.batch_id is not None:
                src_tot = InventoryService.lock_and_get_balance(
                    db, orig.source_warehouse_id, orig.product_id, batch_id=None, create_if_missing=True
                )
                setattr(src_tot, target_field, getattr(src_tot, target_field) + abs(orig.quantity))
                src_tot.updated_at = datetime.now(timezone.utc)

        if orig.movement_type == "rep_allocation":
            alloc = db.query(RepStockAllocation).filter(RepStockAllocation.stock_movement_id == orig.id).first()
            if alloc:
                rep_bal = RepAllocationService._lock_or_create_rep_balance(
                    db, alloc.rep_id, alloc.product_id, alloc.batch_id, alloc.base_unit
                )
                rep_avail = rep_bal.quantity - rep_bal.reserved_quantity
                if rep_avail < abs(orig.quantity):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Reversal blocked: representative only has {rep_avail} {rep_bal.base_unit} available.",
                    )
                rep_bal.quantity -= abs(orig.quantity)
                rep_bal.updated_at = datetime.now(timezone.utc)

        reversal = StockMovement(
            movement_type="reversal",
            product_id=orig.product_id,
            batch_id=orig.batch_id,
            packaging_id=orig.packaging_id,
            source_warehouse_id=orig.destination_warehouse_id,
            destination_warehouse_id=orig.source_warehouse_id,
            package_quantity=-orig.package_quantity,
            quantity=inverse_qty,
            base_unit=orig.base_unit,
            reference_number=f"REV-{orig.reference_number or orig.id.hex[:8]}",
            reason=f"Reversal of {orig.id}: {reason}",
            notes=orig.notes,
            reversed_movement_id=orig.id,
            actor_id=actor.id,
        )
        db.add(reversal)
        db.flush()

        orig.is_reversed = True
        orig.reversal_movement_id = reversal.id
        db.flush()

        log_action(
            db=db,
            action="STOCK_MOVEMENT_REVERSED",
            actor_id=actor.id,
            target_type="stock_movement",
            target_id=str(orig.id),
            new_value={"reversal_movement_id": str(reversal.id), "reason": reason},
            ip_address=ip,
        )

        if commit:
            db.commit()
            db.refresh(reversal)
        else:
            db.flush()
        return reversal

    @staticmethod
    def select_fefo_batches(
        db: Session,
        warehouse_id: uuid.UUID,
        product_id: uuid.UUID,
        required_base_qty: Decimal,
    ) -> List[Tuple[StockBalance, Decimal]]:
        """
        FEFO (First-Expired, First-Out) backend allocation across healthy,
        non-expired batch balances with available > 0, locked FOR UPDATE.
        Excludes quarantined, damaged, and expired batches and ignores
        quarantine_quantity / damaged_quantity.
        """
        today = date.today()
        rows = (
            db.query(StockBalance)
            .join(Batch, StockBalance.batch_id == Batch.id)
            .filter(
                StockBalance.warehouse_id == warehouse_id,
                StockBalance.product_id == product_id,
                StockBalance.batch_id.is_not(None),
                Batch.expiry_date > today,
                Batch.status == "healthy",
                (StockBalance.quantity - StockBalance.reserved_quantity) > Decimal("0.0000"),
            )
            .order_by(Batch.expiry_date.asc(), StockBalance.id.asc())
            .with_for_update()
            .all()
        )
        allocations: List[Tuple[StockBalance, Decimal]] = []
        remaining = required_base_qty
        for bal in rows:
            if remaining <= Decimal("0.0000"):
                break
            avail = bal.quantity - bal.reserved_quantity
            take = min(avail, remaining)
            if take > Decimal("0.0000"):
                allocations.append((bal, take))
                remaining -= take

        if remaining > Decimal("0.0001"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Insufficient FEFO saleable stock (short by {remaining}).",
            )
        return allocations

    @staticmethod
    def reconcile_ledger(db: Session, warehouse_id: Optional[uuid.UUID] = None) -> Dict[str, Any]:
        """
        Independently reconciles saleable, quarantine, and damaged stock balances
        against immutable StockMovement ledger rows (including reversals).
        """
        mv_q = db.query(StockMovement)
        if warehouse_id:
            mv_q = mv_q.filter(
                or_(
                    StockMovement.destination_warehouse_id == warehouse_id,
                    StockMovement.source_warehouse_id == warehouse_id,
                )
            )
        movements = mv_q.all()
        mv_by_id = {m.id: m for m in movements}

        saleable_map: Dict[Tuple[uuid.UUID, uuid.UUID, Optional[uuid.UUID]], Decimal] = {}
        quarantine_map: Dict[Tuple[uuid.UUID, uuid.UUID, Optional[uuid.UUID]], Decimal] = {}
        damaged_map: Dict[Tuple[uuid.UUID, uuid.UUID, Optional[uuid.UUID]], Decimal] = {}

        def _add(m: Dict[Tuple[uuid.UUID, uuid.UUID, Optional[uuid.UUID]], Decimal], wh: uuid.UUID, prod: uuid.UUID, batch: Optional[uuid.UUID], val: Decimal):
            k = (wh, prod, batch)
            m[k] = m.get(k, Decimal("0")) + val

        for m in movements:
            qty = Decimal(str(m.quantity))
            mtype = m.movement_type
            orig_type = mv_by_id[m.reversed_movement_id].movement_type if m.reversed_movement_id and m.reversed_movement_id in mv_by_id else None

            if mtype == "return_quarantine_receipt":
                if m.destination_warehouse_id and (not warehouse_id or m.destination_warehouse_id == warehouse_id):
                    _add(quarantine_map, m.destination_warehouse_id, m.product_id, m.batch_id, qty)
            elif mtype == "return_release_saleable":
                wh = m.destination_warehouse_id or m.source_warehouse_id
                if wh and (not warehouse_id or wh == warehouse_id):
                    _add(saleable_map, wh, m.product_id, m.batch_id, qty)
                    _add(quarantine_map, wh, m.product_id, m.batch_id, -qty)
            elif mtype == "return_damaged":
                wh = m.destination_warehouse_id or m.source_warehouse_id
                if wh and (not warehouse_id or wh == warehouse_id):
                    _add(damaged_map, wh, m.product_id, m.batch_id, qty)
                    _add(quarantine_map, wh, m.product_id, m.batch_id, -qty)
            elif mtype == "reversal" and orig_type in ("return_quarantine_receipt", "return_release_saleable", "return_damaged"):
                wh = m.source_warehouse_id or m.destination_warehouse_id
                if wh and (not warehouse_id or wh == warehouse_id):
                    if orig_type == "return_quarantine_receipt":
                        _add(quarantine_map, wh, m.product_id, m.batch_id, qty)
                    elif orig_type == "return_release_saleable":
                        _add(saleable_map, wh, m.product_id, m.batch_id, qty)
                        _add(quarantine_map, wh, m.product_id, m.batch_id, -qty)
                    elif orig_type == "return_damaged":
                        _add(damaged_map, wh, m.product_id, m.batch_id, qty)
                        _add(quarantine_map, wh, m.product_id, m.batch_id, -qty)
            else:
                # Standard saleable movements (receipt, issue, transfer, adjustment, opening_balance, reversal)
                if m.destination_warehouse_id and qty > 0 and (not warehouse_id or m.destination_warehouse_id == warehouse_id):
                    _add(saleable_map, m.destination_warehouse_id, m.product_id, m.batch_id, abs(qty))
                if m.source_warehouse_id and qty < 0 and (not warehouse_id or m.source_warehouse_id == warehouse_id):
                    _add(saleable_map, m.source_warehouse_id, m.product_id, m.batch_id, -abs(qty))
                if m.destination_warehouse_id and qty < 0 and not m.source_warehouse_id and (not warehouse_id or m.destination_warehouse_id == warehouse_id):
                    _add(saleable_map, m.destination_warehouse_id, m.product_id, m.batch_id, qty)

        # Check against authoritative materialized balances (exclude redundant batch_id=None aggregate rows)
        sb_batch = aliased(StockBalance)
        has_batch_row = exists().where(
            and_(
                sb_batch.warehouse_id == StockBalance.warehouse_id,
                sb_batch.product_id == StockBalance.product_id,
                sb_batch.batch_id.is_not(None),
            )
        )
        bal_q = db.query(StockBalance).filter(
            or_(StockBalance.batch_id.is_not(None), ~has_batch_row)
        )
        if warehouse_id:
            bal_q = bal_q.filter(StockBalance.warehouse_id == warehouse_id)

        items = []
        discrepancies_count = 0

        for b in bal_q.all():
            key = (b.warehouse_id, b.product_id, b.batch_id)
            sale_ledger = saleable_map.get(key, Decimal("0"))
            sale_diff = b.quantity - sale_ledger

            quar_ledger = quarantine_map.get(key, Decimal("0"))
            quar_diff = b.quarantine_quantity - quar_ledger

            dmg_ledger = damaged_map.get(key, Decimal("0"))
            dmg_diff = b.damaged_quantity - dmg_ledger

            is_balanced = (
                abs(sale_diff) < Decimal("0.0001")
                and abs(quar_diff) < Decimal("0.0001")
                and abs(dmg_diff) < Decimal("0.0001")
            )
            if not is_balanced:
                discrepancies_count += 1

            items.append({
                "warehouse_id": b.warehouse_id,
                "warehouse_name": b.warehouse.name if b.warehouse else "",
                "product_id": b.product_id,
                "product_name": b.product.name if b.product else "",
                "batch_id": b.batch_id,
                "batch_number": b.batch.batch_number if b.batch else None,
                "materialized_balance": b.quantity,
                "ledger_derived_balance": sale_ledger,
                "discrepancy": sale_diff,
                "quarantine_materialized": b.quarantine_quantity,
                "quarantine_ledger": quar_ledger,
                "quarantine_discrepancy": quar_diff,
                "damaged_materialized": b.damaged_quantity,
                "damaged_ledger": dmg_ledger,
                "damaged_discrepancy": dmg_diff,
                "is_balanced": is_balanced,
            })

        return {
            "total_checked": len(items),
            "discrepancies_count": discrepancies_count,
            "items": items,
        }


class RepAllocationService:
    """Service for Rep Stock Allocations, hierarchy scoping, and Rep balances."""

    @staticmethod
    def visible_rep_ids(db: Session, actor: User) -> Optional[set[uuid.UUID]]:
        """
        Returns None for Admin (company-wide visibility), or exact allowed Rep UUIDs:
        - BUM: active Reps in same business_unit
        - FLM: active Reps directly managed by actor (manager_id == actor.id)
        - Rep: {actor.id}
        - Other roles: empty set
        """
        if actor.role == "admin":
            return None
        if actor.role == "business_unit_manager":
            from app.services.org_scope import get_scoped_rep_ids

            return get_scoped_rep_ids(db, actor, include_inactive=False) or set()
        if actor.role == "rep":
            return {actor.id}
        return set()

    @staticmethod
    def _assert_can_allocate(db: Session, actor: User, rep: User, warehouse_id: uuid.UUID) -> None:
        if actor.role not in ("admin", "business_unit_manager"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Admin, Business Unit Managers, or First-Line Managers can allocate stock to reps.",
            )
        if rep.role != "rep" or not rep.is_active or rep.approval_status != "approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Recipient must be an active, approved Medical Representative.",
            )

        # Verify warehouse access for non-Admin managers
        accessible_wh = WarehouseService.get_accessible_warehouse_ids(db, actor)
        if accessible_wh is not None and warehouse_id not in accessible_wh:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: source warehouse is outside your authorized scope.",
            )

        if actor.role == "admin":
            return

        if actor.role == "business_unit_manager":
            from app.services.org_scope import is_rep_in_scope

            if not is_rep_in_scope(db, actor, rep.id, include_inactive=False):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied: recipient representative is outside your organizational scope.",
                )
            return

    @staticmethod
    def _lock_or_create_rep_balance(
        db: Session,
        rep_id: uuid.UUID,
        product_id: uuid.UUID,
        batch_id: uuid.UUID,
        base_unit: str,
    ) -> RepStockBalance:
        bal = (
            db.query(RepStockBalance)
            .filter(
                RepStockBalance.rep_id == rep_id,
                RepStockBalance.product_id == product_id,
                RepStockBalance.batch_id == batch_id,
            )
            .with_for_update()
            .first()
        )
        if not bal:
            bal = RepStockBalance(
                rep_id=rep_id,
                product_id=product_id,
                batch_id=batch_id,
                quantity=Decimal("0.0000"),
                reserved_quantity=Decimal("0.0000"),
                base_unit=base_unit or "unit",
            )
            db.add(bal)
            db.flush()
        return bal

    @staticmethod
    def allocate_stock(
        db: Session,
        data: RepStockAllocationCreate,
        actor: User,
        ip: Optional[str] = None,
    ) -> List[RepStockAllocation]:
        if data.idempotency_key:
            existing = (
                db.query(RepStockAllocation)
                .options(
                    selectinload(RepStockAllocation.rep),
                    selectinload(RepStockAllocation.allocated_by),
                    selectinload(RepStockAllocation.source_warehouse),
                    selectinload(RepStockAllocation.product),
                    selectinload(RepStockAllocation.batch),
                )
                .filter(
                    or_(
                        RepStockAllocation.idempotency_key == data.idempotency_key,
                        RepStockAllocation.idempotency_key.like(f"{data.idempotency_key}:%"),
                    )
                )
                .order_by(RepStockAllocation.created_at.asc())
                .all()
            )
            if existing:
                return existing

        rep = db.query(User).filter(User.id == data.rep_id).first()
        if not rep:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipient representative not found.")

        RepAllocationService._assert_can_allocate(db, actor, rep, data.source_warehouse_id)

        wh = db.query(Warehouse).filter(Warehouse.id == data.source_warehouse_id).first()
        if not wh or not wh.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Source warehouse is invalid or inactive.")

        product = db.query(Product).filter(Product.id == data.product_id).first()
        if not product or not product.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Product is invalid or inactive.")

        req_qty = Decimal(str(data.quantity))
        if req_qty <= 0 or req_qty != req_qty.to_integral_value():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Allocation quantity must be a positive whole integer.",
            )
        slices: List[Tuple[StockBalance, Decimal]] = []

        if data.batch_id is not None:
            batch = db.query(Batch).filter(Batch.id == data.batch_id, Batch.product_id == product.id).first()
            if not batch:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Selected batch is invalid for this product.")
            if batch.expiry_date <= date.today():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot allocate expired batch (expired on {batch.expiry_date}).",
                )
            if batch.status in ("quarantined", "damaged", "expired"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot allocate batch '{batch.batch_number}' with status '{batch.status}'.",
                )
            src_bal = InventoryService.lock_and_get_balance(
                db, wh.id, product.id, batch_id=batch.id, create_if_missing=False
            )
            if not src_bal:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="No stock balance found for selected batch in source warehouse.",
                )
            avail = src_bal.quantity - src_bal.reserved_quantity
            if avail < req_qty:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Insufficient available stock ({avail} {src_bal.base_unit} available, requested {req_qty}).",
                )
            slices.append((src_bal, req_qty))
        else:
            slices = InventoryService.select_fefo_batches(db, wh.id, product.id, req_qty)

        tot_balance = InventoryService.lock_and_get_balance(
            db, wh.id, product.id, batch_id=None, create_if_missing=False
        )

        created_allocs: List[RepStockAllocation] = []
        try:
            for idx, (src_bal, take_qty) in enumerate(slices):
                if take_qty != take_qty.to_integral_value():
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Cannot allocate fractional batch quantity; inventory quantities must be whole integers.",
                    )
                src_bal.quantity -= take_qty
                src_bal.updated_at = datetime.now(timezone.utc)
                if tot_balance is not None:
                    tot_balance.quantity = max(Decimal("0.0000"), tot_balance.quantity - take_qty)
                    tot_balance.updated_at = datetime.now(timezone.utc)

                alloc_num = f"RSA-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
                mv_idem = f"{data.idempotency_key}:{idx}" if data.idempotency_key else None

                mv = StockMovement(
                    movement_type="rep_allocation",
                    product_id=product.id,
                    batch_id=src_bal.batch_id,
                    packaging_id=None,
                    source_warehouse_id=wh.id,
                    destination_warehouse_id=None,
                    package_quantity=-take_qty,
                    quantity=-take_qty,
                    base_unit=src_bal.base_unit or "unit",
                    reference_number=alloc_num,
                    idempotency_key=f"mv:{mv_idem}" if mv_idem else None,
                    reason=data.reason.strip(),
                    notes=data.notes,
                    actor_id=actor.id,
                )
                db.add(mv)
                db.flush()

                rep_bal = RepAllocationService._lock_or_create_rep_balance(
                    db, rep.id, product.id, src_bal.batch_id, src_bal.base_unit or "unit"
                )
                rep_bal.quantity += take_qty
                rep_bal.updated_at = datetime.now(timezone.utc)

                alloc = RepStockAllocation(
                    allocation_number=alloc_num,
                    rep_id=rep.id,
                    allocated_by_id=actor.id,
                    source_warehouse_id=wh.id,
                    product_id=product.id,
                    batch_id=src_bal.batch_id,
                    stock_movement_id=mv.id,
                    quantity=take_qty,
                    base_unit=src_bal.base_unit or "unit",
                    reason=data.reason.strip(),
                    notes=data.notes,
                    idempotency_key=mv_idem,
                )
                db.add(alloc)
                db.flush()
                created_allocs.append(alloc)

                log_action(
                    db=db,
                    action="REP_STOCK_ALLOCATION",
                    actor_id=actor.id,
                    target_type="rep_stock_allocation",
                    target_id=str(alloc.id),
                    new_value={
                        "allocation_number": alloc_num,
                        "rep_id": str(rep.id),
                        "source_warehouse_id": str(wh.id),
                        "product_id": str(product.id),
                        "batch_id": str(src_bal.batch_id),
                        "quantity": str(take_qty),
                        "reason": data.reason.strip(),
                    },
                    ip_address=ip,
                )

            db.commit()
        except IntegrityError:
            db.rollback()
            if data.idempotency_key:
                existing = (
                    db.query(RepStockAllocation)
                    .options(
                        selectinload(RepStockAllocation.rep),
                        selectinload(RepStockAllocation.allocated_by),
                        selectinload(RepStockAllocation.source_warehouse),
                        selectinload(RepStockAllocation.product),
                        selectinload(RepStockAllocation.batch),
                    )
                    .filter(
                        or_(
                            RepStockAllocation.idempotency_key == data.idempotency_key,
                            RepStockAllocation.idempotency_key.like(f"{data.idempotency_key}:%"),
                        )
                    )
                    .order_by(RepStockAllocation.created_at.asc())
                    .all()
                )
                if existing:
                    return existing
            raise

        for a in created_allocs:
            db.refresh(a)

        try:
            from app.services.notification_service import NotificationService
            for a in created_allocs:
                NotificationService.notify_users(
                    db, [rep.id], "samples",
                    title=f"Sample Stock Allocated: {product.name}",
                    title_ar=f"تم تخصيص رصيد عينات: {product.name}",
                    message=f"{a.allocated_qty} {a.base_unit} of {product.name} allocated from {wh.name} ({a.allocation_number}).",
                    message_ar=f"تم تخصيص {a.allocated_qty} من {product.name} من مخزن {wh.name} ({a.allocation_number}).",
                    entity_type="rep_stock_allocation", entity_id=str(a.id), action_page="Stock",
                    event_key=f"rep-alloc-{a.id}",
                )
            db.commit()
        except Exception:
            db.rollback()

        return created_allocs

    @staticmethod
    def lock_and_get_rep_balance(
        db: Session,
        rep_id: uuid.UUID,
        product_id: uuid.UUID,
        batch_id: Optional[uuid.UUID],
        base_unit: str = "unit",
        create_if_missing: bool = True,
    ) -> Optional[RepStockBalance]:
        batch_filter = (
            RepStockBalance.batch_id == batch_id
            if batch_id is not None
            else RepStockBalance.batch_id.is_(None)
        )
        bal = (
            db.query(RepStockBalance)
            .filter(
                RepStockBalance.rep_id == rep_id,
                RepStockBalance.product_id == product_id,
                batch_filter,
            )
            .with_for_update()
            .first()
        )
        if bal is None and create_if_missing:
            bal = RepStockBalance(
                rep_id=rep_id,
                product_id=product_id,
                batch_id=batch_id,
                quantity=Decimal("0.0000"),
                reserved_quantity=Decimal("0.0000"),
                quarantine_quantity=Decimal("0.0000"),
                damaged_quantity=Decimal("0.0000"),
                base_unit=base_unit or "unit",
            )
            db.add(bal)
            db.flush()
        return bal

    @staticmethod
    def deduct_rep_stock_for_sale(
        db: Session,
        rep_id: Optional[uuid.UUID],
        items: list[tuple[int, Optional[uuid.UUID], str, Decimal]],
        reference_label: str,
        actor: User,
        invoice_id: Optional[uuid.UUID] = None,
        ocr_document_id: Optional[uuid.UUID] = None,
    ) -> list[RepStockDeduction]:
        """
        Deduct sold quantities from a representative's RepStockBalance using FEFO
        across healthy, unexpired batches inside the caller's transaction.

        Locks all candidate RepStockBalance rows with FOR UPDATE, validates total
        available quantity for every product before mutating any row (no partial
        deductions), and raises HTTP 400 naming the rep and quantities on shortfall.
        """
        if not rep_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot deduct rep stock: selling representative (employee_id) is required.",
            )

        rep = db.query(User).filter(User.id == rep_id).first()
        if not rep:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot deduct rep stock: selling representative not found.",
            )

        if not items:
            return []

        def _fmt_qty(val: Decimal) -> str:
            s = f"{Decimal(val):f}"
            return s.rstrip("0").rstrip(".") if "." in s else s

        req_by_product: dict[uuid.UUID, Decimal] = {}
        first_line_by_product: dict[uuid.UUID, tuple[int, str]] = {}
        for line_num, product_id, product_name, qty in items:
            if product_id is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Cannot deduct rep stock for representative {rep.full_name}: line {line_num} ('{product_name}') has no matched product.",
                )
            dec_qty = Decimal(str(qty))
            if dec_qty <= Decimal("0"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot deduct rep stock for representative {rep.full_name}: line {line_num} ('{product_name}') has invalid quantity {_fmt_qty(dec_qty)}.",
                )
            req_by_product[product_id] = req_by_product.get(product_id, Decimal("0")) + dec_qty
            if product_id not in first_line_by_product:
                first_line_by_product[product_id] = (line_num, product_name or "Product")

        today = date.today()
        product_ids = list(req_by_product.keys())
        balances = (
            db.query(RepStockBalance)
            .outerjoin(Batch, RepStockBalance.batch_id == Batch.id)
            .filter(
                RepStockBalance.rep_id == rep.id,
                RepStockBalance.product_id.in_(product_ids),
                RepStockBalance.quantity > Decimal("0"),
                or_(
                    RepStockBalance.batch_id.is_(None),
                    and_(Batch.status == "healthy", Batch.expiry_date > today),
                ),
            )
            .order_by(Batch.expiry_date.asc().nulls_last(), RepStockBalance.id.asc())
            .with_for_update(of=RepStockBalance)
            .all()
        )

        rows_by_product: dict[uuid.UUID, list[RepStockBalance]] = {pid: [] for pid in product_ids}
        avail_by_product: dict[uuid.UUID, Decimal] = {pid: Decimal("0") for pid in product_ids}
        for bal in balances:
            rows_by_product[bal.product_id].append(bal)
            avail_by_product[bal.product_id] += Decimal(str(bal.quantity))

        for pid, needed in req_by_product.items():
            available = avail_by_product.get(pid, Decimal("0"))
            if available < needed:
                line_num, prod_name = first_line_by_product[pid]
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Insufficient rep stock for {rep.full_name}: "
                        f"line {line_num} ({prod_name}) requires {_fmt_qty(needed)}, "
                        f"but only {_fmt_qty(available)} available."
                    ),
                )

        now = datetime.now(timezone.utc)
        deductions: list[RepStockDeduction] = []
        for pid, needed in req_by_product.items():
            remaining = needed
            for bal in rows_by_product[pid]:
                if remaining <= Decimal("0"):
                    break
                bal_qty = Decimal(str(bal.quantity))
                if bal_qty <= Decimal("0"):
                    continue
                take = min(bal_qty, remaining)
                bal.quantity = bal_qty - take
                bal.updated_at = now
                remaining -= take
                ded = RepStockDeduction(
                    invoice_id=invoice_id,
                    ocr_document_id=ocr_document_id,
                    rep_id=rep.id,
                    product_id=pid,
                    batch_id=bal.batch_id,
                    quantity=take,
                    base_unit=bal.base_unit or "unit",
                    reference_number=reference_label,
                    is_reversed=False,
                    actor_id=actor.id,
                    created_at=now,
                )
                db.add(ded)
                deductions.append(ded)

        db.flush()
        return deductions

    @staticmethod
    def reverse_rep_stock_deductions(
        db: Session,
        actor: User,
        reversal_reference: str,
        invoice_id: Optional[uuid.UUID] = None,
        ocr_document_id: Optional[uuid.UUID] = None,
        reference_number: Optional[str] = None,
    ) -> int:
        """
        Restore exact deducted batch quantities to the rep's RepStockBalance.
        Uses FOR UPDATE and is_reversed flag so each deduction is restored at most once.
        """
        filters = []
        if invoice_id is not None:
            filters.append(RepStockDeduction.invoice_id == invoice_id)
        if ocr_document_id is not None:
            filters.append(RepStockDeduction.ocr_document_id == ocr_document_id)
        if reference_number:
            filters.append(RepStockDeduction.reference_number == reference_number)
        if not filters:
            return 0

        deductions = (
            db.query(RepStockDeduction)
            .filter(or_(*filters), RepStockDeduction.is_reversed.is_(False))
            .order_by(RepStockDeduction.id.asc())
            .with_for_update()
            .all()
        )
        if not deductions:
            return 0

        now = datetime.now(timezone.utc)
        reversed_count = 0
        for ded in deductions:
            bal = RepAllocationService.lock_and_get_rep_balance(
                db=db,
                rep_id=ded.rep_id,
                product_id=ded.product_id,
                batch_id=ded.batch_id,
                base_unit=ded.base_unit,
                create_if_missing=True,
            )
            bal.quantity = Decimal(str(bal.quantity)) + Decimal(str(ded.quantity))
            bal.updated_at = now
            ded.is_reversed = True
            ded.reversed_at = now
            ded.reversed_by_id = actor.id
            ded.reversal_reference = reversal_reference
            reversed_count += 1

        db.flush()
        return reversed_count


class StockReleaseService:
    """Three-level stock release service: Admin -> BUM and BUM -> Rep."""

    @staticmethod
    def visible_bum_ids(db: Session, actor: User) -> Optional[set[uuid.UUID]]:
        if actor.role == "admin":
            return None
        if actor.role == "business_unit_manager":
            return {actor.id}
        return set()

    @staticmethod
    def _lock_or_create_bum_balance(
        db: Session,
        bum_id: uuid.UUID,
        product_id: uuid.UUID,
        batch_id: Optional[uuid.UUID],
        base_unit: str,
    ) -> BumStockBalance:
        batch_filter = (
            BumStockBalance.batch_id == batch_id
            if batch_id is not None
            else BumStockBalance.batch_id.is_(None)
        )
        bal = (
            db.query(BumStockBalance)
            .filter(
                BumStockBalance.bum_id == bum_id,
                BumStockBalance.product_id == product_id,
                batch_filter,
            )
            .with_for_update()
            .first()
        )
        if not bal:
            bal = BumStockBalance(
                bum_id=bum_id,
                product_id=product_id,
                batch_id=batch_id,
                quantity=Decimal("0.0000"),
                reserved_quantity=Decimal("0.0000"),
                base_unit=base_unit or "unit",
            )
            db.add(bal)
            db.flush()
            bal = (
                db.query(BumStockBalance)
                .filter(BumStockBalance.id == bal.id)
                .with_for_update()
                .first()
            )
        return bal

    @staticmethod
    def _validate_healthy_batch(db: Session, product_id: uuid.UUID, batch_id: Optional[uuid.UUID]) -> Optional[Batch]:
        if batch_id is None:
            return None
        batch = db.query(Batch).filter(Batch.id == batch_id, Batch.product_id == product_id).first()
        if not batch:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Selected batch is invalid for this product.")
        if batch.expiry_date <= date.today():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot release expired batch (expired on {batch.expiry_date}).",
            )
        if batch.status != "healthy":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot release batch '{batch.batch_number}' with status '{batch.status}'.",
            )
        return batch

    @staticmethod
    def _convert_once(
        db: Session,
        product_id: uuid.UUID,
        packaging_id: Optional[uuid.UUID],
        entered_qty: Decimal,
    ) -> Tuple[Decimal, str, str, Decimal]:
        """Convert entered quantity to base units exactly once, returning (base_qty, base_unit, entered_unit, factor)."""
        base_qty, base_unit = InventoryService.convert_to_base_units(
            db, product_id, packaging_id, entered_qty
        )
        if base_qty <= 0 or base_qty != base_qty.to_integral_value():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Converted release quantity must be a positive whole integer in base units.",
            )
        entered_unit = base_unit or "unit"
        if packaging_id is not None:
            pkg = db.query(ProductPackaging).filter(ProductPackaging.id == packaging_id).first()
            if pkg and pkg.package_type:
                entered_unit = pkg.package_type
        else:
            default_pkg = db.query(ProductPackaging).filter(
                ProductPackaging.product_id == product_id,
                ProductPackaging.is_default.is_(True),
            ).first()
            if default_pkg and default_pkg.package_type:
                entered_unit = default_pkg.package_type
        factor = base_qty / entered_qty
        return base_qty, base_unit or "unit", entered_unit, factor

    @staticmethod
    def _format_entered_qty(qty: Decimal) -> str:
        norm = qty.normalize()
        txt = format(norm, "f")
        return txt.rstrip("0").rstrip(".") if "." in txt else txt

    @staticmethod
    def release_to_bum(
        db: Session,
        data: BumStockReleaseCreate,
        actor: User,
        ip: Optional[str] = None,
    ) -> StockRelease:
        if actor.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Administrators can release stock from warehouses to Business Unit Managers.",
            )
        if data.idempotency_key:
            existing = db.query(StockRelease).filter(StockRelease.idempotency_key == data.idempotency_key).first()
            if existing:
                return existing

        bum = db.query(User).filter(User.id == data.bum_id).first()
        if not bum:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target Business Unit Manager not found.")
        if bum.role != "business_unit_manager" or not bum.is_active or bum.approval_status != "approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Target must be an active, approved Business Unit Manager.",
            )

        wh = db.query(Warehouse).filter(Warehouse.id == data.source_warehouse_id).first()
        if not wh or not wh.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Source warehouse is invalid or inactive.")

        product = db.query(Product).filter(Product.id == data.product_id).first()
        if not product or not product.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Product is invalid or inactive.")

        batch = StockReleaseService._validate_healthy_batch(db, product.id, data.batch_id)
        batch_id = batch.id if batch else None
        entered_qty = Decimal(str(data.quantity))
        base_qty, base_unit, entered_unit, factor = StockReleaseService._convert_once(
            db, product.id, data.packaging_id, entered_qty
        )

        # Fixed lock order: StockBalance (batch then aggregate) -> BumStockBalance
        src_bal = InventoryService.lock_and_get_balance(
            db, wh.id, product.id, batch_id=batch_id, create_if_missing=False
        )
        if not src_bal:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Insufficient available stock in source warehouse (0 {entered_unit} available, requested {StockReleaseService._format_entered_qty(entered_qty)} {entered_unit}).",
            )
        tot_balance = (
            InventoryService.lock_and_get_balance(
                db, wh.id, product.id, batch_id=None, create_if_missing=False
            )
            if batch_id is not None
            else None
        )
        bum_bal = StockReleaseService._lock_or_create_bum_balance(
            db, bum.id, product.id, batch_id, base_unit
        )

        avail = src_bal.quantity - src_bal.reserved_quantity
        if batch_id is None:
            batched_sum = (
                db.query(func.coalesce(func.sum(StockBalance.quantity), 0))
                .filter(
                    StockBalance.warehouse_id == wh.id,
                    StockBalance.product_id == product.id,
                    StockBalance.batch_id.is_not(None),
                )
                .scalar()
                or Decimal("0")
            )
            avail = max(Decimal("0.0000"), avail - Decimal(str(batched_sum)))
        if avail < base_qty:
            avail_entered = avail / factor
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Insufficient available stock in source warehouse "
                    f"({StockReleaseService._format_entered_qty(avail_entered)} {entered_unit} available, "
                    f"requested {StockReleaseService._format_entered_qty(entered_qty)} {entered_unit})."
                ),
            )

        now = datetime.now(timezone.utc)
        src_bal.quantity -= base_qty
        src_bal.updated_at = now
        if tot_balance is not None:
            tot_balance.quantity = max(Decimal("0.0000"), tot_balance.quantity - base_qty)
            tot_balance.updated_at = now

        bum_bal.quantity += base_qty
        bum_bal.base_unit = base_unit
        bum_bal.updated_at = now

        rel_num = f"BREL-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        mv = StockMovement(
            movement_type="bum_release",
            product_id=product.id,
            batch_id=batch_id,
            packaging_id=data.packaging_id,
            source_warehouse_id=wh.id,
            destination_warehouse_id=None,
            package_quantity=-entered_qty,
            quantity=-base_qty,
            base_unit=base_unit,
            reference_number=rel_num,
            idempotency_key=f"mv:{data.idempotency_key}" if data.idempotency_key else None,
            reason=data.reason.strip(),
            notes=data.notes,
            actor_id=actor.id,
        )
        db.add(mv)
        db.flush()

        rel = StockRelease(
            release_number=rel_num,
            direction="warehouse_to_bum",
            actor_id=actor.id,
            from_party_type="warehouse",
            from_warehouse_id=wh.id,
            from_user_id=None,
            to_party_type="bum",
            to_user_id=bum.id,
            product_id=product.id,
            batch_id=batch_id,
            packaging_id=data.packaging_id,
            entered_quantity=entered_qty,
            entered_unit=entered_unit,
            quantity=base_qty,
            base_unit=base_unit,
            month=data.month,
            reference=rel_num,
            reason=data.reason.strip(),
            notes=data.notes,
            stock_movement_id=mv.id,
            idempotency_key=data.idempotency_key,
        )
        db.add(rel)
        db.flush()

        log_action(
            db=db,
            action="BUM_STOCK_RELEASE",
            actor_id=actor.id,
            target_type="stock_release",
            target_id=str(rel.id),
            new_value={
                "release_number": rel_num,
                "direction": "warehouse_to_bum",
                "from_warehouse_id": str(wh.id),
                "to_bum_id": str(bum.id),
                "product_id": str(product.id),
                "batch_id": str(batch_id) if batch_id else None,
                "entered_quantity": str(entered_qty),
                "entered_unit": entered_unit,
                "quantity": str(base_qty),
                "base_unit": base_unit,
                "month": data.month,
                "reason": data.reason.strip(),
            },
            ip_address=ip,
        )

        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            if data.idempotency_key:
                existing = db.query(StockRelease).filter(StockRelease.idempotency_key == data.idempotency_key).first()
                if existing:
                    return existing
            raise
        db.refresh(rel)
        return rel

    @staticmethod
    def release_bum_to_rep(
        db: Session,
        data: BumToRepReleaseCreate,
        actor: User,
        ip: Optional[str] = None,
    ) -> StockRelease:
        if actor.role != "business_unit_manager":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Business Unit Managers can release stock from their own balance to representatives.",
            )
        if data.idempotency_key:
            existing = db.query(StockRelease).filter(StockRelease.idempotency_key == data.idempotency_key).first()
            if existing:
                return existing

        rep = db.query(User).filter(User.id == data.rep_id).first()
        if not rep:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipient representative not found.")
        if rep.role != "rep" or not rep.is_active or rep.approval_status != "approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Recipient must be an active, approved Medical Representative.",
            )

        from app.services.org_scope import is_rep_in_scope
        if not is_rep_in_scope(db, actor, rep.id, include_inactive=False):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: recipient representative is outside your organizational scope.",
            )

        product = db.query(Product).filter(Product.id == data.product_id).first()
        if not product or not product.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Product is invalid or inactive.")

        batch = StockReleaseService._validate_healthy_batch(db, product.id, data.batch_id)
        batch_id = batch.id if batch else None
        entered_qty = Decimal(str(data.quantity))
        base_qty, base_unit, entered_unit, factor = StockReleaseService._convert_once(
            db, product.id, data.packaging_id, entered_qty
        )

        # Fixed lock order: BumStockBalance (caller) -> RepStockBalance (target rep)
        bum_batch_filter = (
            BumStockBalance.batch_id == batch_id
            if batch_id is not None
            else BumStockBalance.batch_id.is_(None)
        )
        bum_bal = (
            db.query(BumStockBalance)
            .filter(
                BumStockBalance.bum_id == actor.id,
                BumStockBalance.product_id == product.id,
                bum_batch_filter,
            )
            .with_for_update()
            .first()
        )
        if not bum_bal:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Insufficient available BUM stock balance (0 {entered_unit} available, requested {StockReleaseService._format_entered_qty(entered_qty)} {entered_unit}).",
            )
        rep_bal = RepAllocationService.lock_and_get_rep_balance(
            db, rep.id, product.id, batch_id, base_unit
        )

        avail = bum_bal.quantity - bum_bal.reserved_quantity
        if avail < base_qty:
            avail_entered = avail / factor
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Insufficient available BUM stock balance "
                    f"({StockReleaseService._format_entered_qty(avail_entered)} {entered_unit} available, "
                    f"requested {StockReleaseService._format_entered_qty(entered_qty)} {entered_unit})."
                ),
            )

        now = datetime.now(timezone.utc)
        bum_bal.quantity -= base_qty
        bum_bal.updated_at = now

        rep_bal.quantity += base_qty
        rep_bal.base_unit = base_unit
        rep_bal.updated_at = now

        rel_num = f"RREL-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        rel = StockRelease(
            release_number=rel_num,
            direction="bum_to_rep",
            actor_id=actor.id,
            from_party_type="bum",
            from_warehouse_id=None,
            from_user_id=actor.id,
            to_party_type="rep",
            to_user_id=rep.id,
            product_id=product.id,
            batch_id=batch_id,
            packaging_id=data.packaging_id,
            entered_quantity=entered_qty,
            entered_unit=entered_unit,
            quantity=base_qty,
            base_unit=base_unit,
            month=data.month,
            reference=rel_num,
            reason=data.reason.strip(),
            notes=data.notes,
            stock_movement_id=None,
            idempotency_key=data.idempotency_key,
        )
        db.add(rel)
        db.flush()

        log_action(
            db=db,
            action="BUM_TO_REP_STOCK_RELEASE",
            actor_id=actor.id,
            target_type="stock_release",
            target_id=str(rel.id),
            new_value={
                "release_number": rel_num,
                "direction": "bum_to_rep",
                "from_bum_id": str(actor.id),
                "to_rep_id": str(rep.id),
                "product_id": str(product.id),
                "batch_id": str(batch_id) if batch_id else None,
                "entered_quantity": str(entered_qty),
                "entered_unit": entered_unit,
                "quantity": str(base_qty),
                "base_unit": base_unit,
                "month": data.month,
                "reason": data.reason.strip(),
            },
            ip_address=ip,
        )

        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            if data.idempotency_key:
                existing = db.query(StockRelease).filter(StockRelease.idempotency_key == data.idempotency_key).first()
                if existing:
                    return existing
            raise
        db.refresh(rel)
        return rel
