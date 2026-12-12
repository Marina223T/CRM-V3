import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.product import (
    ProductCategoryCreate,
    ProductCategoryListResponse,
    ProductCategoryResponse,
    ProductCategoryUpdate,
    ProductCreate,
    ProductDetailResponse,
    ProductListResponse,
    ProductPackagingCreate,
    ProductPackagingResponse,
    ProductPriceCreate,
    ProductPriceHistoryResponse,
    ProductPriceResponse,
    ProductResponse,
    ProductUpdate,
)
from app.services.product_service import ProductService

router = APIRouter(prefix="/products", tags=["Product Catalog"])


def _client_info(request: Request):
    ip = request.client.host if request.client else None
    agent = request.headers.get("user-agent")
    return ip, agent


# ─── Category Endpoints ─────────────────────────────────────────────────────

@router.get(
    "/categories",
    response_model=ProductCategoryListResponse,
    summary="List product categories",
)
def list_categories(
    active_only: bool = Query(default=True),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = ProductService.list_categories(db, active_only=active_only, search=search)
    return ProductCategoryListResponse(
        items=[ProductCategoryResponse.model_validate(c) for c in items],
        total=len(items),
    )


@router.post(
    "/categories",
    response_model=ProductCategoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create product category (Admin only)",
)
def create_category(
    data: ProductCategoryCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip, agent = _client_info(request)
    category = ProductService.create_category(
        db=db,
        data=data,
        actor=current_user,
        ip_address=ip,
        user_agent=agent,
    )
    return ProductCategoryResponse.model_validate(category)


@router.get(
    "/categories/{category_id}",
    response_model=ProductCategoryResponse,
    summary="Get product category details",
)
def get_category(
    category_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    category = ProductService.get_category(db, category_id)
    return ProductCategoryResponse.model_validate(category)


@router.put(
    "/categories/{category_id}",
    response_model=ProductCategoryResponse,
    summary="Update product category (Admin only)",
)
def update_category(
    category_id: uuid.UUID,
    data: ProductCategoryUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip, agent = _client_info(request)
    category = ProductService.update_category(
        db=db,
        category_id=category_id,
        data=data,
        actor=current_user,
        ip_address=ip,
        user_agent=agent,
    )
    return ProductCategoryResponse.model_validate(category)


@router.post(
    "/categories/{category_id}/archive",
    response_model=ProductCategoryResponse,
    summary="Archive product category (Admin only)",
)
def archive_category(
    category_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip, agent = _client_info(request)
    category = ProductService.archive_category(
        db=db,
        category_id=category_id,
        actor=current_user,
        ip_address=ip,
        user_agent=agent,
    )
    return ProductCategoryResponse.model_validate(category)


# ─── Product Catalog Endpoints ──────────────────────────────────────────────

@router.get(
    "",
    response_model=ProductListResponse,
    summary="List products in catalog",
)
def list_products(
    search: Optional[str] = Query(default=None),
    category_id: Optional[uuid.UUID] = Query(default=None),
    active_only: bool = Query(default=True),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = ProductService.list_products(
        db=db,
        search=search,
        category_id=category_id,
        active_only=active_only,
        page=page,
        page_size=page_size,
    )
    resp_items = []
    for p in items:
        resp = ProductResponse.model_validate(p)
        resp.category_name = p.category.name if p.category else None
        resp_items.append(resp)

    return ProductListResponse(
        items=resp_items,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post(
    "",
    response_model=ProductResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create product in catalog (Admin only)",
)
def create_product(
    data: ProductCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip, agent = _client_info(request)
    product = ProductService.create_product(
        db=db,
        data=data,
        actor=current_user,
        ip_address=ip,
        user_agent=agent,
    )
    resp = ProductResponse.model_validate(product)
    resp.category_name = product.category.name if product.category else None
    return resp


@router.get(
    "/{product_id}",
    response_model=ProductDetailResponse,
    summary="Get product detail with packaging and pricing history",
)
def get_product(
    product_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    product = ProductService.get_product(db, product_id)
    resp = ProductDetailResponse.model_validate(product)
    resp.category_name = product.category.name if product.category else None
    resp.packagings = [ProductPackagingResponse.model_validate(pk) for pk in product.packagings]
    resp.recent_prices = [ProductPriceResponse.model_validate(pr) for pr in product.price_history[:10]]
    return resp


@router.put(
    "/{product_id}",
    response_model=ProductResponse,
    summary="Update product record (Admin only)",
)
def update_product(
    product_id: uuid.UUID,
    data: ProductUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip, agent = _client_info(request)
    product = ProductService.update_product(
        db=db,
        product_id=product_id,
        data=data,
        actor=current_user,
        ip_address=ip,
        user_agent=agent,
    )
    resp = ProductResponse.model_validate(product)
    resp.category_name = product.category.name if product.category else None
    return resp


@router.post(
    "/{product_id}/archive",
    response_model=ProductResponse,
    summary="Archive product (Admin only)",
)
def archive_product(
    product_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip, agent = _client_info(request)
    product = ProductService.archive_product(
        db=db,
        product_id=product_id,
        actor=current_user,
        ip_address=ip,
        user_agent=agent,
    )
    resp = ProductResponse.model_validate(product)
    resp.category_name = product.category.name if product.category else None
    return resp


# ─── Product Price Endpoints ────────────────────────────────────────────────

@router.post(
    "/{product_id}/price",
    response_model=ProductPriceResponse,
    summary="Update product price (Admin or user with can_edit_prices permission)",
)
def update_product_price(
    product_id: uuid.UUID,
    data: ProductPriceCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip, agent = _client_info(request)
    price_entry = ProductService.update_product_price(
        db=db,
        product_id=product_id,
        data=data,
        actor=current_user,
        ip_address=ip,
        user_agent=agent,
    )
    return ProductPriceResponse.model_validate(price_entry)


@router.get(
    "/{product_id}/prices",
    response_model=ProductPriceHistoryResponse,
    summary="Get product price history",
)
def get_product_prices(
    product_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prices = ProductService.get_product_prices(db, product_id)
    return ProductPriceHistoryResponse(
        items=[ProductPriceResponse.model_validate(p) for p in prices],
        total=len(prices),
    )


# ─── Product Packaging Endpoints ────────────────────────────────────────────

@router.get(
    "/{product_id}/packagings",
    response_model=List[ProductPackagingResponse],
    summary="Get packaging configurations for product",
)
def get_product_packagings(
    product_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = ProductService.get_product_packagings(db, product_id)
    return [ProductPackagingResponse.model_validate(p) for p in items]


@router.post(
    "/{product_id}/packagings",
    response_model=ProductPackagingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add packaging configuration for product (Admin only)",
)
def add_product_packaging(
    product_id: uuid.UUID,
    data: ProductPackagingCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ip, agent = _client_info(request)
    packaging = ProductService.add_product_packaging(
        db=db,
        product_id=product_id,
        data=data,
        actor=current_user,
        ip_address=ip,
        user_agent=agent,
    )
    return ProductPackagingResponse.model_validate(packaging)
