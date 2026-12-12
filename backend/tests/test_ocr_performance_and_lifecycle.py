"""
Phase 2K — OCR Performance, Reader Reuse, Async Upload & Job Lifecycle Tests
"""

from __future__ import annotations

import time
import uuid
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.ocr_document import InvoiceDocument, OCRProcessingJob
from app.models.user import User
from app.services.document_intake_service import DocumentIntakeService
from app.services.ocr_engine import OCREngine


def _get_admin(db) -> User:
    user = db.query(User).filter(User.role == "admin", User.is_active == True).first()
    if user:
        return user
    uid = uuid.uuid4().hex[:8]
    user = User(
        email=f"ocr_perf_{uid}@navigen.com",
        password_hash=hash_password("TestPass123!"),
        full_name="OCR Perf Admin",
        role="admin",
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _make_blank_png() -> bytes:
    import io
    from PIL import Image, PngImagePlugin

    img = Image.new("RGB", (200, 200), (255, 255, 255))
    info = PngImagePlugin.PngInfo()
    info.add_text("run_id", uuid.uuid4().hex)
    buf = io.BytesIO()
    img.save(buf, format="PNG", pnginfo=info)
    return buf.getvalue()


class TestOCRPerformanceAndLifecycle:
    def test_01_easyocr_reader_singleton_reused(self):
        r1 = OCREngine._get_easyocr_reader()
        r2 = OCREngine._get_easyocr_reader()
        assert r1 is r2

    def test_02_upload_returns_queued_promptly_without_blocking_on_ocr(self):
        db = SessionLocal()
        try:
            user = _get_admin(db)
            app.dependency_overrides[get_current_user] = lambda: user
            client = TestClient(app)

            png = _make_blank_png()
            # Patch background runner to confirm upload itself does not wait on OCR execution
            with patch.object(DocumentIntakeService, "process_ocr_job_background") as mock_bg:
                t0 = time.perf_counter()
                r = client.post(
                    "/api/v1/ocr/upload?auto_process=true",
                    files={"file": ("async_check.png", png, "image/png")},
                )
                elapsed = time.perf_counter() - t0
                assert r.status_code == 201, r.text
                body = r.json()
                assert body["status"] == "queued"
                assert body["id"]
                assert body["document_number"].startswith("DOC-")
                assert elapsed < 2.0
                mock_bg.assert_called_once()
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            db.close()

    def test_03_duplicate_running_job_and_retry_while_processing_prevented(self):
        db = SessionLocal()
        try:
            user = _get_admin(db)
            png = _make_blank_png()
            doc = DocumentIntakeService.save_uploaded_document(
                db=db,
                file_bytes=png,
                filename="dup_job_guard.png",
                mime_type="image/png",
                user_id=user.id,
                auto_process=False,
            )
            doc.status = "processing"
            running_job = OCRProcessingJob(
                document_id=doc.id,
                job_status="running",
                ocr_engine="easyocr",
            )
            db.add(running_job)
            db.commit()

            # Calling process_ocr_job while already running must NOT create a duplicate job
            DocumentIntakeService.process_ocr_job(db, doc.id)
            jobs = db.query(OCRProcessingJob).filter(OCRProcessingJob.document_id == doc.id).all()
            assert len(jobs) == 1

            # Calling retry via API while processing must return 409 Conflict
            app.dependency_overrides[get_current_user] = lambda: user
            client = TestClient(app)
            r = client.post(f"/api/v1/ocr/documents/{doc.id}/review", json={"action": "retry"})
            assert r.status_code == 409
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            db.close()

    def test_04_blank_image_fails_with_actionable_error(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_ENGINE", "local")
        db = SessionLocal()
        try:
            user = _get_admin(db)
            png = _make_blank_png()
            doc = DocumentIntakeService.save_uploaded_document(
                db=db,
                file_bytes=png,
                filename="blank_fail.png",
                mime_type="image/png",
                user_id=user.id,
                auto_process=True,
            )
            assert doc.status == "failed"
            job = db.query(OCRProcessingJob).filter(OCRProcessingJob.document_id == doc.id).first()
            assert job is not None
            assert job.job_status == "failed"
            assert "extracted no readable text" in (job.error_message or "")
        finally:
            db.close()
