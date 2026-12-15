import logging
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.api.deps import get_db
from app.core.config import settings

router = APIRouter()
logger = logging.getLogger("navigen")


@router.get("/health")
def health_check(db: Session = Depends(get_db)):
    """
    Health check endpoint. Returns application health status, database connectivity,
    email configuration status, and OCR self-test status.
    Does NOT expose internal configuration, secrets, or database credentials.
    """
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:
        logger.error("Health check: database connectivity failure: %s", exc)

    from app.services.email_service import EmailService

    email_up = EmailService.is_configured()
    if settings.OCR_ENABLED:
        from app.services.ocr_engine import OCREngine
        ocr_st = OCREngine.get_selftest_status()
        ocr_ok = bool(ocr_st.get("ok", True))
    else:
        ocr_st = {"ok": True, "status": "disabled"}
        ocr_ok = True

    if not db_ok or (settings.EMAIL_REQUIRED and not email_up):
        overall = "degraded"
    elif not ocr_ok:
        overall = "unhealthy"
    else:
        overall = "healthy"

    return {
        "status": overall,
        "database": "ok" if db_ok else "unavailable",
        "email": "up" if email_up else "down",
        "ocr": ocr_st.get("status", "pending"),
        "ocr_selftest": ocr_st,
        "application": "Navigen Distribution Suite API",
        "version": "1.0.0",
    }


@router.get("/health/email")
def email_health_check():
    """Reports email configuration/readiness status (up or down) without exposing secrets."""
    from app.services.email_service import EmailService

    configured = EmailService.is_configured()
    return {
        "status": "up" if configured else "down",
        "provider": settings.EMAIL_PROVIDER,
        "configured": configured,
        "email_required": settings.EMAIL_REQUIRED,
    }


@router.get("/health/worker")
def worker_health_check():
    """Independent health check for the OCR worker subprocess."""
    if not settings.OCR_ENABLED:
        return {"status": "disabled", "engine": settings.OCR_ENGINE, "worker_count": 0}

    from app.services.invoice_ocr import paddle_worker_adapter

    paddle_enabled = settings.PADDLE_TEST_ENABLED or settings.OCR_ENGINE == "paddle"
    if not paddle_enabled:
        return {
            "status": "disabled",
            "engine": settings.OCR_ENGINE,
            "worker_count": 0,
        }

    hc = paddle_worker_adapter.health_check()
    alive = bool(hc.get("ok"))
    payload = {
        "status": "up" if alive else "down",
        "engine": settings.OCR_ENGINE,
        "worker_count": hc.get("worker_count", paddle_worker_adapter.worker_count()),
        "latency_ms": hc.get("latency_ms"),
    }
    if not alive and hc.get("error"):
        payload["error"] = hc["error"]
    return JSONResponse(status_code=200 if alive else 503, content=payload)
