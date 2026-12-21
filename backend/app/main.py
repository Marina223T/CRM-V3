import logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.admin import router as admin_router
from app.api.v1.auth import router as auth_router
from app.api.v1.crm import router as crm_router
from app.api.v1.health import router as health_router
from app.api.v1.products import router as products_router
from app.api.v1.warehouses import router as warehouses_router
from app.api.v1.inventory import router as inventory_router
from app.api.v1.visits import router as visits_router
from app.api.v1.visit_plans import router as visit_plans_router
from app.api.v1.daily_reports import router as daily_reports_router
from app.api.v1.field_planning import router as field_planning_router
from app.api.v1.budgets import router as budgets_router
from app.api.v1.samples import router as samples_router
from app.api.v1.sell_out import router as sell_out_router
from app.api.v1.sell_in import router as sell_in_router
from app.api.v1.invoices import router as invoices_router
from app.api.v1.returns import router as returns_router
from app.api.v1.cash_in import router as cash_in_router
from app.api.v1.targets import router as targets_router
from app.api.v1.reports import router as reports_router
from app.api.v1.ocr_documents import router as ocr_router
from app.api.v1.notifications import router as notifications_router
from app.core.config import settings
from app.core.middleware import (
    CSRFProtectionMiddleware,
    RequestBodyLimitMiddleware,
    SecurityHeadersMiddleware,
)

logger = logging.getLogger("navigen")

from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(_app: FastAPI):
    import logging
    from app.db.session import SessionLocal
    from app.services.document_intake_service import DocumentIntakeService
    db = SessionLocal()
    try:
        DocumentIntakeService.recover_interrupted_jobs(db, include_recent=True)
    except Exception as exc:
        logging.getLogger("navigen.startup").warning(
            "Startup OCR job recovery skipped (run alembic upgrade head if schema is behind): %s", exc
        )
    finally:
        db.close()

    if settings.OCR_ENABLED and settings.APP_ENV != "test" and settings.OCR_ENGINE in ("local", "easyocr", "paddle"):
        import threading
        from app.services.ocr_engine import OCREngine
        threading.Thread(target=OCREngine.warmup, name="ocr-warmup", daemon=True).start()

    yield


app = FastAPI(
    lifespan=lifespan,
    title=settings.APP_NAME,
    description="Production-grade API for Navigen Distribution Suite",
    version="1.0.0",
    # Disable Swagger UI in production
    docs_url="/docs" if settings.APP_ENV != "production" else None,
    redoc_url="/redoc" if settings.APP_ENV != "production" else None,
    openapi_url="/openapi.json" if settings.APP_ENV != "production" else None,
)

# ─── Middleware Order (add_middleware wraps inner → outer; LAST added is OUTERMOST) ──
# 1. Request body size enforcement (innermost among custom middlewares)
app.add_middleware(RequestBodyLimitMiddleware)

# 2. Security headers on all responses
app.add_middleware(SecurityHeadersMiddleware)

# 3. CSRF protection — applies to cookie-authenticated state-changing requests
app.add_middleware(CSRFProtectionMiddleware)

# 4. CORS (outermost) — handles preflight OPTIONS and attaches ACAO headers to all responses, including 403/413/500
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Content-Type",
        "Authorization",
        settings.CSRF_HEADER_NAME,
        "X-CSRF-Token",
        "X-Idempotency-Key",
    ],
    expose_headers=[settings.CSRF_HEADER_NAME],
)


# ─── Global error handler (avoid leaking stack traces) ──────────────────────
@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled exception on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected internal server error occurred. Please contact support."},
    )


# ─── Routers ────────────────────────────────────────────────────────────────
app.include_router(health_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(admin_router, prefix="/api/v1")
app.include_router(crm_router, prefix="/api/v1")
app.include_router(products_router, prefix="/api/v1")
app.include_router(warehouses_router, prefix="/api/v1")
app.include_router(inventory_router, prefix="/api/v1")
app.include_router(visits_router, prefix="/api/v1")
app.include_router(visit_plans_router, prefix="/api/v1")
app.include_router(daily_reports_router, prefix="/api/v1")
app.include_router(field_planning_router, prefix="/api/v1")
app.include_router(budgets_router, prefix="/api/v1")
app.include_router(samples_router, prefix="/api/v1")
app.include_router(sell_out_router, prefix="/api/v1")
app.include_router(sell_in_router, prefix="/api/v1")
app.include_router(invoices_router, prefix="/api/v1")
app.include_router(returns_router, prefix="/api/v1")
app.include_router(cash_in_router, prefix="/api/v1")
app.include_router(targets_router, prefix="/api/v1")
app.include_router(reports_router, prefix="/api/v1")
app.include_router(ocr_router, prefix="/api/v1")
app.include_router(notifications_router, prefix="/api/v1")


@app.get("/health")
def liveness_health():
    return {"status": "ok"}


@app.get("/")
def root():
    return {
        "message": f"Welcome to {settings.APP_NAME}",
        "docs": "/docs" if settings.APP_ENV != "production" else None,
        "health": "/api/v1/health",
    }
