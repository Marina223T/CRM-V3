"""
Tests for the integrated invoice_ocr pipeline, normalization, schema validation,
privacy gate, Arabic product matching, failed/retry flow, startup guard, and Part B API E2E.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
import pytest

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app, lifespan
from app.models.invoice import Invoice
from app.models.inventory import StockMovement
from app.models.ocr_document import InvoiceDocument, OCRProcessingJob
from app.models.user import User
from app.services.document_intake_service import DocumentIntakeService
from app.services.invoice_ocr.arabic import normalize_arabic
from app.services.invoice_ocr.extractor import RawInvoice, RawItem
from app.services.invoice_ocr.normalize import (
    split_batch_expiry,
    split_quantity,
    to_number,
)


def _get_or_create_test_admin(db) -> User:
    user = db.query(User).filter(User.role == "admin", User.is_active == True).first()
    if user:
        return user
    uid = uuid.uuid4().hex[:8]
    user = User(
        email=f"ocr_pipe_{uid}@navigen.com",
        password_hash=hash_password("TestPass123!"),
        full_name="OCR Pipeline Admin",
        role="admin",
        status="active",
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


class TestInvoiceOCRPipeline:
    def test_01_arabic_digits_and_currency(self):
        assert to_number("ج.م. 10,800.00") == Decimal("10800.00")
        assert to_number("١٠٨٠٠") == Decimal("10800")

    def test_02_quantity_and_bonus_splitting(self):
        qty, bonus = split_quantity("1+15")
        assert qty == 1
        assert bonus == 15

    def test_03_batch_and_expiry_splitting(self):
        batch, expiry = split_batch_expiry("01/09/2028 2602")
        assert str(expiry) == "2028-09-01"
        assert batch == "2602"

    def test_04_arabic_normalization_for_matching(self):
        a = normalize_arabic("بيفاتو مكمل غذائي ٣٠ قرص")
        b = normalize_arabic("بيفاتو مكمل غذائى 30 قرص")
        assert "بيفاتو" in a
        assert "بيفاتو" in b

    def test_05_privacy_gate_blocks_external_when_disabled(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_EXTERNAL_ENABLED", False)
        from app.services.invoice_ocr.extractor import extract
        with pytest.raises(RuntimeError, match="OCR_EXTERNAL_ENABLED=false"):
            extract(b"fake", "image/jpeg")

    def test_06_failed_extraction_marks_failed_and_allows_retry(self, monkeypatch):
        monkeypatch.setattr(settings, "OCR_ENGINE", "tesseract")
        db = SessionLocal()
        try:
            user = _get_or_create_test_admin(db)
            with patch("app.services.ocr_engine.OCREngine.extract_document", side_effect=RuntimeError("Simulated OCR failure")):
                doc = DocumentIntakeService.save_uploaded_document(
                    db=db,
                    file_bytes=b"%PDF-1.4\n%test_" + uuid.uuid4().hex.encode() + b"\n",
                    filename="fail_test.pdf",
                    mime_type="application/pdf",
                    user_id=user.id,
                    source="website",
                    auto_process=True,
                )
            assert doc.status == "failed"
            job = db.query(OCRProcessingJob).filter(OCRProcessingJob.document_id == doc.id).first()
            assert job is not None
            assert job.job_status == "failed"
            assert "Simulated OCR failure" in (job.error_message or "")

            DocumentIntakeService.process_ocr_job(db, doc.id)
            db.refresh(doc)
            assert doc.status != "processing"
        finally:
            db.close()

    def test_07_telegram_upload_passes_background_tasks(self):
        db = SessionLocal()
        try:
            user = _get_or_create_test_admin(db)
            bg = MagicMock()
            doc = DocumentIntakeService.save_uploaded_document(
                db=db,
                file_bytes=b"%PDF-1.4\n%tg_" + uuid.uuid4().hex.encode() + b"\n",
                filename="tg_test.pdf",
                mime_type="application/pdf",
                user_id=user.id,
                source="telegram",
                telegram_chat_id=123456,
                telegram_message_id=789,
                auto_process=True,
                background_tasks=bg,
            )
            assert doc.status == "queued"
            bg.add_task.assert_called_once()
        finally:
            db.close()

    def test_08_recover_interrupted_jobs_respects_threshold(self):
        db = SessionLocal()
        try:
            user = _get_or_create_test_admin(db)
            uid_tag = uuid.uuid4().hex.encode()
            old_doc = DocumentIntakeService.save_uploaded_document(
                db=db, file_bytes=b"%PDF-1.4\n%old_" + uid_tag + b"\n", filename="old.pdf",
                mime_type="application/pdf", user_id=user.id, source="website", auto_process=False,
            )
            fresh_doc = DocumentIntakeService.save_uploaded_document(
                db=db, file_bytes=b"%PDF-1.4\n%fresh_" + uid_tag + b"\n", filename="fresh.pdf",
                mime_type="application/pdf", user_id=user.id, source="website", auto_process=False,
            )
            old_doc.status = "processing"
            fresh_doc.status = "processing"
            old_job = OCRProcessingJob(
                document_id=old_doc.id, job_status="running", ocr_engine="groq:test",
                created_at=datetime.now(timezone.utc) - timedelta(seconds=2 * settings.OCR_TIMEOUT_SECONDS + 30),
            )
            fresh_job = OCRProcessingJob(
                document_id=fresh_doc.id, job_status="running", ocr_engine="groq:test",
                created_at=datetime.now(timezone.utc),
            )
            db.add_all([old_job, fresh_job])
            db.commit()

            DocumentIntakeService.recover_interrupted_jobs(db)
            db.refresh(old_job)
            db.refresh(fresh_job)
            db.refresh(old_doc)
            db.refresh(fresh_doc)

            assert old_job.job_status == "interrupted"
            assert old_doc.status == "failed"
            assert fresh_job.job_status == "running"
            assert fresh_doc.status == "processing"
        finally:
            db.close()

    def test_09_startup_recovery_guard_logs_warning_and_does_not_crash(self, caplog):
        import asyncio
        with patch("app.services.document_intake_service.DocumentIntakeService.recover_interrupted_jobs", side_effect=RuntimeError("schema behind")):
            async def _run():
                async with lifespan(app):
                    pass
            asyncio.run(_run())
        assert "run alembic upgrade head" in caplog.text

    def test_10_part_b_api_e2e_and_6_error_cases(self, monkeypatch):
        from app.api.deps import get_current_user
        db = SessionLocal()
        try:
            user = _get_or_create_test_admin(db)
            inv_count_before = db.query(Invoice).count()
            mov_count_before = db.query(StockMovement).count()

            app.dependency_overrides[get_current_user] = lambda: user
            client = TestClient(app)

            fake_raw = RawInvoice(
                order_number="28731",
                supplier_name="TestCo",
                supply_date="08/12/2026",
                employee_name="Dr. Sherin",
                printed_items_count="1",
                order_total="10,800.00",
                tax="0.00",
                previous_balance="٣٥٩٧٣.٧٥",
                current_balance="46,773.75",
                barcode_number="28731",
                items=[
                    RawItem(
                        product_name="بيفاتو مكمل غذائي ٣٠ قرص",
                        location="D-34-3",
                        quantity="40",
                        batch_expiry="01/09/2028 2602",
                        unit_price="360",
                        discount="25",
                        line_total="10800",
                    )
                ],
            )
            monkeypatch.setattr(settings, "OCR_ENGINE", "invoice_ocr")
            monkeypatch.setattr(settings, "OCR_EXTERNAL_ENABLED", True)
            valid_jpg = b"\xff\xd8\xff\xe0" + b"0" * 100 + uuid.uuid4().bytes

            with patch("app.services.invoice_ocr.extractor.extract", return_value=fake_raw):
                r = client.post("/api/v1/ocr/upload?auto_process=true", files={"file": ("inv.jpg", valid_jpg, "image/jpeg")})
                assert r.status_code == 201
                doc_id = r.json()["id"]

            r_get = client.get(f"/api/v1/ocr/documents/{doc_id}")
            assert r_get.status_code == 200
            data = r_get.json()
            assert data["status"] == "needs_review"
            assert data["order_number"] == "28731"
            assert data["purchase_order_ref"] is None
            assert data["supplier_name"] == "Navigen Pharm"
            assert data["seller_name"] == "Navigen Pharm"
            assert data["extra_fields"]["detected_seller_name"] == "TestCo"
            assert Decimal(str(data["previous_account_balance"])) == Decimal("35973.75")
            assert Decimal(str(data["current_account_balance"])) == Decimal("46773.75")
            assert Decimal(str(data["total_amount"])) == Decimal("10800.00")
            assert data["extra_fields"]["previous_balance"] == "35973.75"
            assert data["extra_fields"]["current_balance"] == "46773.75"
            assert len(data["lines"]) == 1
            line = data["lines"][0]
            assert Decimal(str(line["discount_percent"])) == Decimal("25.00")
            assert Decimal(str(line["discount"])) == Decimal("3600.00")
            assert line["batch_number"] == "2602"
            assert line["expiry_date"] == "2028-09-01"
            assert line["extra_fields"]["location"] == "D-34-3"

            # Error case 1: non-image/disallowed file
            r_bad_ext = client.post("/api/v1/ocr/upload", files={"file": ("bad.exe", b"MZ\x90\x00", "application/octet-stream")})
            assert r_bad_ext.status_code in (400, 415)

            # Error case 2: >5MB file
            r_big = client.post("/api/v1/ocr/upload", files={"file": ("big.jpg", b"\xff\xd8\xff" + b"0" * (5 * 1024 * 1024 + 100), "image/jpeg")})
            assert r_big.status_code == 413

            # Error case 3: OCR_EXTERNAL_ENABLED=false
            monkeypatch.setattr(settings, "OCR_EXTERNAL_ENABLED", False)
            r_dis = client.post("/api/v1/ocr/upload?auto_process=true", files={"file": ("dis.jpg", valid_jpg + b"dis", "image/jpeg")})
            assert r_dis.status_code == 201
            dis_doc = client.get(f"/api/v1/ocr/documents/{r_dis.json()['id']}").json()
            assert dis_doc["status"] == "failed"
            assert "OCR_EXTERNAL_ENABLED=false" in (dis_doc["jobs"][0]["error_message"] or "")

            # Error case 4 & 5: extractor raising / timeout -> failed, then retry succeeds
            monkeypatch.setattr(settings, "OCR_EXTERNAL_ENABLED", True)
            with patch("app.services.invoice_ocr.extractor.extract", side_effect=TimeoutError("Upstream timeout")):
                r_to = client.post("/api/v1/ocr/upload?auto_process=true", files={"file": ("to.jpg", valid_jpg + b"to", "image/jpeg")})
                to_id = r_to.json()["id"]
            to_doc = client.get(f"/api/v1/ocr/documents/{to_id}").json()
            assert to_doc["status"] == "failed"
            assert "Upstream timeout" in (to_doc["jobs"][0]["error_message"] or "")

            # Retry on failed doc
            with patch("app.services.invoice_ocr.extractor.extract", return_value=fake_raw):
                r_ret = client.post(f"/api/v1/ocr/documents/{to_id}/review", json={"action": "retry"})
                assert r_ret.status_code == 200
                assert r_ret.json()["status"] == "needs_review"

            assert db.query(Invoice).count() == inv_count_before
            assert db.query(StockMovement).count() == mov_count_before
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            db.close()
