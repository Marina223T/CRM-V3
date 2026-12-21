import logging
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.product import Product
from app.models.product_category import ProductCategory
from app.models.product_packaging import ProductPackaging
from app.models.product_price import ProductPrice
from app.models.user import User
from app.services.audit_service import log_action
from app.schemas.product import (
    ProductCategoryCreate,
    ProductCategoryUpdate,
    ProductCreate,
    ProductPackagingCreate,
    ProductPriceCreate,
    ProductUpdate,
)

logger = logging.getLogger("navigen.products")


class ProductService:
    @staticmethod
    def _audit(
        db: Session,
        actor: User,
        action: str,
        target_id: uuid.UUID,
        details: dict,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        log_action(
            db=db,
            action=action,
            actor_id=actor.id,
            target_type="product" if action.startswith("product") else "category",
            target_id=str(target_id),
            new_value=details,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    # ─────────────────────────────────────────────────────────────────────────
    # 1. Product Categories
    # ─────────────────────────────────────────────────────────────────────────
    @staticmethod
    def list_categories(
        db: Session,
        active_only: bool = True,
        search: Optional[str] = None,
    ) -> List[ProductCategory]:
        query = db.query(ProductCategory)
        if active_only:
            query = query.filter(ProductCategory.is_active == True)
        if search:
            term = f"%{search.strip().lower()}%"
            query = query.filter(
                or_(
                    func.lower(ProductCategory.name).like(term),
                    func.lower(ProductCategory.code).like(term),
                )
            )
        return query.order_by(ProductCategory.name.asc()).all()

    @staticmethod
    def get_category(db: Session, category_id: uuid.UUID) -> ProductCategory:
        cat = db.query(ProductCategory).filter(ProductCategory.id == category_id).first()
        if not cat:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Product category {category_id} not found",
            )
        return cat

    @staticmethod
    def create_category(
        db: Session,
        data: ProductCategoryCreate,
        actor: User,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> ProductCategory:
        if actor.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Administrators can create product categories",
            )

        # Name uniqueness (case-insensitive)
        clean_name = data.name.strip()
        existing = (
            db.query(ProductCategory)
            .filter(func.lower(ProductCategory.name) == clean_name.lower())
            .first()
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Category with name '{clean_name}' already exists",
            )

        # Code uniqueness if provided
        clean_code = data.code.strip().upper() if data.code else None
        if clean_code:
            existing_code = (
                db.query(ProductCategory)
                .filter(func.lower(ProductCategory.code) == clean_code.lower())
                .first()
            )
            if existing_code:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Category with code '{clean_code}' already exists",
                )

        category = ProductCategory(
            name=clean_name,
            name_ar=data.name_ar.strip() if data.name_ar else None,
            code=clean_code,
            description=data.description,
            is_active=True,
        )
        db.add(category)
        db.flush()

        ProductService._audit(
            db=db,
            actor=actor,
            action="category_created",
            target_id=category.id,
            details={"name": category.name, "code": category.code},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(category)
        return category

    @staticmethod
    def update_category(
        db: Session,
        category_id: uuid.UUID,
        data: ProductCategoryUpdate,
        actor: User,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> ProductCategory:
        if actor.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Administrators can update product categories",
            )

        cat = ProductService.get_category(db, category_id)
        changes = {}

        if data.name is not None and data.name.strip() != cat.name:
            clean_name = data.name.strip()
            dup = (
                db.query(ProductCategory)
                .filter(
                    func.lower(ProductCategory.name) == clean_name.lower(),
                    ProductCategory.id != cat.id,
                )
                .first()
            )
            if dup:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Category with name '{clean_name}' already exists",
                )
            changes["name"] = {"from": cat.name, "to": clean_name}
            cat.name = clean_name

        if data.name_ar is not None and data.name_ar != cat.name_ar:
            changes["name_ar"] = {"from": cat.name_ar, "to": data.name_ar}
            cat.name_ar = data.name_ar

        if data.code is not None:
            clean_code = data.code.strip().upper() if data.code else None
            if clean_code != cat.code:
                if clean_code:
                    dup = (
                        db.query(ProductCategory)
                        .filter(
                            func.lower(ProductCategory.code) == clean_code.lower(),
                            ProductCategory.id != cat.id,
                        )
                        .first()
                    )
                    if dup:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=f"Category with code '{clean_code}' already exists",
                        )
                changes["code"] = {"from": cat.code, "to": clean_code}
                cat.code = clean_code

        if data.description is not None and data.description != cat.description:
            changes["description"] = "updated"
            cat.description = data.description

        if data.is_active is not None and data.is_active != cat.is_active:
            changes["is_active"] = {"from": cat.is_active, "to": data.is_active}
            cat.is_active = data.is_active

        if changes:
            ProductService._audit(
                db=db,
                actor=actor,
                action="category_updated",
                target_id=cat.id,
                details=changes,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
            db.refresh(cat)

        return cat

    @staticmethod
    def archive_category(
        db: Session,
        category_id: uuid.UUID,
        actor: User,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> ProductCategory:
        if actor.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Administrators can archive product categories",
            )

        cat = ProductService.get_category(db, category_id)
        cat.is_active = False

        ProductService._audit(
            db=db,
            actor=actor,
            action="category_archived",
            target_id=cat.id,
            details={"name": cat.name, "is_active": False},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(cat)
        return cat

    # ─────────────────────────────────────────────────────────────────────────
    # 2. Product Catalog Management
    # ─────────────────────────────────────────────────────────────────────────
    @staticmethod
    def list_products(
        db: Session,
        search: Optional[str] = None,
        category_id: Optional[uuid.UUID] = None,
        active_only: bool = True,
        page: int = 1,
        page_size: int = 50,
    ) -> Tuple[List[Product], int]:
        query = db.query(Product)
        if active_only:
            query = query.filter(Product.is_active == True)
        if category_id:
            query = query.filter(Product.category_id == category_id)
        if search:
            term = f"%{search.strip().lower()}%"
            query = query.filter(
                or_(
                    func.lower(Product.code).like(term),
                    func.lower(Product.name).like(term),
                    func.lower(func.coalesce(Product.name_ar, "")).like(term),
                    func.lower(func.coalesce(Product.generic_name, "")).like(term),
                )
            )

        total = query.count()
        offset = (page - 1) * page_size
        items = query.order_by(Product.name.asc()).offset(offset).limit(page_size).all()
        return items, total

    @staticmethod
    def get_product(db: Session, product_id: uuid.UUID) -> Product:
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Product {product_id} not found",
            )
        return product

    @staticmethod
    def get_product_by_code(db: Session, code: str) -> Optional[Product]:
        return (
            db.query(Product)
            .filter(func.lower(Product.code) == code.strip().lower())
            .first()
        )

    @staticmethod
    def create_product(
        db: Session,
        data: ProductCreate,
        actor: User,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Product:
        if actor.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Administrators can create products in the catalog",
            )

        clean_code = data.code.strip().upper()
        clean_name = data.name.strip()
        clean_name_ar = data.name_ar.strip() if data.name_ar else ""
        if not clean_name_ar:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Product Arabic name (name_ar) is required.",
            )

        # SKU uniqueness (case-insensitive)
        if (
            db.query(Product)
            .filter(func.lower(Product.code) == clean_code.lower())
            .first()
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Product with code / SKU '{clean_code}' already exists",
            )

        # Active product name uniqueness
        if (
            db.query(Product)
            .filter(
                func.lower(Product.name) == clean_name.lower(),
                Product.is_active == True,
            )
            .first()
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Active product with name '{clean_name}' already exists",
            )

        # Validate category if provided
        if data.category_id:
            ProductService.get_category(db, data.category_id)

        initial_price = data.price if data.price is not None else Decimal("0.00")
        if initial_price < Decimal("0.00"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Price cannot be negative",
            )

        product = Product(
            code=clean_code,
            name=clean_name,
            name_ar=data.name_ar.strip() if data.name_ar else None,
            category_id=data.category_id,
            generic_name=data.generic_name.strip() if data.generic_name else None,
            dosage_form=data.dosage_form.strip() if data.dosage_form else None,
            strength=data.strength.strip() if data.strength else None,
            route_of_administration=data.route_of_administration.strip() if data.route_of_administration else None,
            manufacturer=data.manufacturer.strip() if data.manufacturer else None,
            description=data.description,
            barcode=data.barcode.strip() if data.barcode else None,
            current_price=initial_price,
            currency=data.currency or "EGP",
            standard_pack=data.standard_pack.strip() if data.standard_pack else None,
            is_active=True,
            updated_by_id=actor.id,
        )
        db.add(product)
        db.flush()

        # Initial price history record
        price_record = ProductPrice(
            product_id=product.id,
            price=initial_price,
            currency=product.currency,
            effective_from=datetime.now(timezone.utc),
            is_active=True,
            created_by_id=actor.id,
            notes="Initial product catalog creation",
        )
        db.add(price_record)

        # Optional packaging record if specified
        if data.package_type and data.base_unit and data.units_per_pack:
            packaging = ProductPackaging(
                product_id=product.id,
                package_type=data.package_type.strip(),
                base_unit=data.base_unit.strip(),
                units_per_pack=data.units_per_pack,
                conversion_factor=Decimal(str(data.units_per_pack)),
                is_default=True,
            )
            db.add(packaging)

        ProductService._audit(
            db=db,
            actor=actor,
            action="product_created",
            target_id=product.id,
            details={
                "code": product.code,
                "name": product.name,
                "price": str(initial_price),
                "currency": product.currency,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(product)
        return product

    @staticmethod
    def update_product(
        db: Session,
        product_id: uuid.UUID,
        data: ProductUpdate,
        actor: User,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Product:
        if actor.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Administrators can update product records",
            )

        product = ProductService.get_product(db, product_id)
        changes = {}

        if data.code is not None:
            clean_code = data.code.strip().upper()
            if clean_code != product.code:
                dup = (
                    db.query(Product)
                    .filter(
                        func.lower(Product.code) == clean_code.lower(),
                        Product.id != product.id,
                    )
                    .first()
                )
                if dup:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Product with code '{clean_code}' already exists",
                    )
                changes["code"] = {"from": product.code, "to": clean_code}
                product.code = clean_code

        if data.name is not None:
            clean_name = data.name.strip()
            if clean_name != product.name:
                dup = (
                    db.query(Product)
                    .filter(
                        func.lower(Product.name) == clean_name.lower(),
                        Product.is_active == True,
                        Product.id != product.id,
                    )
                    .first()
                )
                if dup:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Active product with name '{clean_name}' already exists",
                    )
                changes["name"] = {"from": product.name, "to": clean_name}
                product.name = clean_name

        if data.name_ar is not None:
            clean_name_ar = data.name_ar.strip()
            if not clean_name_ar:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Product Arabic name (name_ar) cannot be empty.",
                )
            if clean_name_ar != product.name_ar:
                changes["name_ar"] = {"from": product.name_ar, "to": clean_name_ar}
                product.name_ar = clean_name_ar
        elif not (product.name_ar and product.name_ar.strip()):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Product Arabic name (name_ar) is required when updating a product.",
            )

        if data.category_id is not None:
            if data.category_id != product.category_id:
                ProductService.get_category(db, data.category_id)
                changes["category_id"] = {"from": str(product.category_id), "to": str(data.category_id)}
                product.category_id = data.category_id

        if data.generic_name is not None and data.generic_name != product.generic_name:
            changes["generic_name"] = {"from": product.generic_name, "to": data.generic_name}
            product.generic_name = data.generic_name

        if data.dosage_form is not None and data.dosage_form != product.dosage_form:
            changes["dosage_form"] = {"from": product.dosage_form, "to": data.dosage_form}
            product.dosage_form = data.dosage_form

        if data.strength is not None and data.strength != product.strength:
            changes["strength"] = {"from": product.strength, "to": data.strength}
            product.strength = data.strength

        if data.route_of_administration is not None and data.route_of_administration != product.route_of_administration:
            changes["route_of_administration"] = {"from": product.route_of_administration, "to": data.route_of_administration}
            product.route_of_administration = data.route_of_administration

        if data.manufacturer is not None and data.manufacturer != product.manufacturer:
            changes["manufacturer"] = {"from": product.manufacturer, "to": data.manufacturer}
            product.manufacturer = data.manufacturer

        if data.description is not None and data.description != product.description:
            changes["description"] = "updated"
            product.description = data.description

        if data.barcode is not None and data.barcode != product.barcode:
            changes["barcode"] = {"from": product.barcode, "to": data.barcode}
            product.barcode = data.barcode

        if data.standard_pack is not None and data.standard_pack != product.standard_pack:
            changes["standard_pack"] = {"from": product.standard_pack, "to": data.standard_pack}
            product.standard_pack = data.standard_pack

        if data.is_active is not None and data.is_active != product.is_active:
            changes["is_active"] = {"from": product.is_active, "to": data.is_active}
            product.is_active = data.is_active

        if changes:
            product.updated_by_id = actor.id
            ProductService._audit(
                db=db,
                actor=actor,
                action="product_updated",
                target_id=product.id,
                details=changes,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            db.commit()
            db.refresh(product)

        return product

    @staticmethod
    def archive_product(
        db: Session,
        product_id: uuid.UUID,
        actor: User,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Product:
        if actor.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Administrators can archive products",
            )

        product = ProductService.get_product(db, product_id)
        product.is_active = False
        product.updated_by_id = actor.id

        ProductService._audit(
            db=db,
            actor=actor,
            action="product_archived",
            target_id=product.id,
            details={"code": product.code, "name": product.name, "is_active": False},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(product)
        return product

    # ─────────────────────────────────────────────────────────────────────────
    # 3. Product Pricing Management
    # ─────────────────────────────────────────────────────────────────────────
    @staticmethod
    def update_product_price(
        db: Session,
        product_id: uuid.UUID,
        data: ProductPriceCreate,
        actor: User,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> ProductPrice:
        from app.services.org_scope import has_effective_permission

        # Check permissions: Admin OR actor with effective can_edit_prices == True
        can_edit = has_effective_permission(db, actor, "can_edit_prices")

        if not can_edit:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: You do not have permission to edit product prices",
            )

        if data.price < Decimal("0.00"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Price must be non-negative",
            )

        product = ProductService.get_product(db, product_id)
        old_price = product.current_price
        now_dt = datetime.now(timezone.utc)

        # Deactivate current active price history records
        active_prices = (
            db.query(ProductPrice)
            .filter(ProductPrice.product_id == product.id, ProductPrice.is_active == True)
            .all()
        )
        for p in active_prices:
            p.is_active = False
            p.effective_to = now_dt

        # Insert new active price record
        new_price_entry = ProductPrice(
            product_id=product.id,
            price=data.price,
            currency=data.currency or product.currency or "EGP",
            effective_from=now_dt,
            is_active=True,
            created_by_id=actor.id,
            notes=data.notes,
        )
        db.add(new_price_entry)

        # Update denormalized current_price on product
        product.current_price = data.price
        product.currency = new_price_entry.currency
        product.updated_by_id = actor.id

        ProductService._audit(
            db=db,
            actor=actor,
            action="product_price_updated",
            target_id=product.id,
            details={
                "code": product.code,
                "name": product.name,
                "old_price": str(old_price),
                "new_price": str(data.price),
                "currency": product.currency,
                "notes": data.notes,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(new_price_entry)
        db.refresh(product)
        return new_price_entry

    @staticmethod
    def get_product_prices(
        db: Session,
        product_id: uuid.UUID,
    ) -> List[ProductPrice]:
        ProductService.get_product(db, product_id)
        return (
            db.query(ProductPrice)
            .filter(ProductPrice.product_id == product_id)
            .order_by(ProductPrice.created_at.desc())
            .all()
        )

    # ─────────────────────────────────────────────────────────────────────────
    # 4. Product Packaging Management
    # ─────────────────────────────────────────────────────────────────────────
    @staticmethod
    def get_product_packagings(
        db: Session,
        product_id: uuid.UUID,
    ) -> List[ProductPackaging]:
        ProductService.get_product(db, product_id)
        return (
            db.query(ProductPackaging)
            .filter(ProductPackaging.product_id == product_id)
            .order_by(ProductPackaging.is_default.desc(), ProductPackaging.created_at.asc())
            .all()
        )

    @staticmethod
    def add_product_packaging(
        db: Session,
        product_id: uuid.UUID,
        data: ProductPackagingCreate,
        actor: User,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> ProductPackaging:
        if actor.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Administrators can configure product packaging",
            )

        product = ProductService.get_product(db, product_id)

        if data.is_default:
            # Clear default on others
            db.query(ProductPackaging).filter(
                ProductPackaging.product_id == product_id,
                ProductPackaging.is_default == True,
            ).update({"is_default": False})

        packaging = ProductPackaging(
            product_id=product.id,
            package_type=data.package_type.strip(),
            base_unit=data.base_unit.strip(),
            units_per_pack=data.units_per_pack,
            conversion_factor=data.conversion_factor,
            barcode=data.barcode.strip() if data.barcode else None,
            is_default=data.is_default,
        )
        db.add(packaging)
        db.flush()

        ProductService._audit(
            db=db,
            actor=actor,
            action="product_packaging_created",
            target_id=product.id,
            details={
                "package_type": packaging.package_type,
                "base_unit": packaging.base_unit,
                "units_per_pack": packaging.units_per_pack,
                "conversion_factor": str(packaging.conversion_factor),
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.commit()
        db.refresh(packaging)
        return packaging
