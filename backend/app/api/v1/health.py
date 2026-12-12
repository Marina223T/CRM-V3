import logging
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.api.deps import get_db

router = APIRouter()
logger = logging.getLogger("navigen")


@router.get("/health")
def health_check(db: Session = Depends(get_db)):
    """
    Health check endpoint. Returns application health status, database connectivity, and OCR self-test status.
    Does NOT expose internal configuration, secrets, or database credentials.
    """
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:
        logger.error("Health check: database connectivity failure: %s", exc)

    from app.services.ocr_engine import OCREngine
    ocr_st = OCREngine.get_selftest_status()
    ocr_ok = bool(ocr_st.get("ok", True))

    if not db_ok:
        overall = "degraded"
    elif not ocr_ok:
        overall = "unhealthy"
    else:
        overall = "healthy"

    return {
        "status": overall,
        "database": "ok" if db_ok else "unavailable",
        "ocr": ocr_st.get("status", "pending"),
        "ocr_selftest": ocr_st,
        "application": "Navigen Distribution Suite API",
        "version": "1.0.0",
    }
