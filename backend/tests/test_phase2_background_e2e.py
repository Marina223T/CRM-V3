import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.ocr_document import InvoiceDocument, OCRProcessingJob
from app.models.user import User
from app.services.document_intake_service import DocumentIntakeService
from app.services.ocr_engine import ExtractedInvoiceData, ExtractedLineItem, OCREngine
from app.services.telegram_service import TelegramService


def _get_or_create_admin(db):
    u = db.query(User).filter(User.role == "admin", User.is_active == True).first()  # noqa: E712
    if u:
        return u
    u = User(
        email=f"p2bg_{uuid.uuid4().hex[:8]}@navigen.com",
        password_hash=hash_password("TestPass123!"),
        full_name="Phase2 BG Admin",
        role="admin",
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _stub_extracted():
    return ExtractedInvoiceData(
        raw_text="Invoice 51204",
        order_number="51204",
        invoice_number="51204",
        total_amount=Decimal("100.00"),
        lines=[
            ExtractedLineItem(
                line_number=1,
                description="Test Item",
                quantity=Decimal("10"),
                unit_price=Decimal("10.00"),
                line_total=Decimal("100.00"),
                confidence=Decimal("90.00"),
            )
        ],
        overall_confidence=Decimal("90.00"),
        engine_used="easyocr",
        extra_fields={"needs_review": False},
    )


def test_api_background_queued_to_needs_review_and_failure_and_recovery(monkeypatch):
    db = SessionLocal()
    created_ids = []
    try:
        admin = _get_or_create_admin(db)
        app.dependency_overrides[get_current_user] = lambda: admin
        client = TestClient(app)

        # 1. queued -> processing -> needs_review (via FastAPI BackgroundTasks)
        img_bytes = b"\xff\xd8\xff\xe0" + uuid.uuid4().bytes + b"\x00" * 64
        observed_statuses = []

        def fake_extract(*args, **kwargs):
            # Inside background job, DB row must currently be "processing"
            chk_db = SessionLocal()
            try:
                d = chk_db.query(InvoiceDocument).filter(InvoiceDocument.id == created_ids[-1]).first()
                if d:
                    observed_statuses.append(d.status)
            finally:
                chk_db.close()
            return _stub_extracted()

        orig_bg = DocumentIntakeService.process_ocr_job_background

        def spy_bg(doc_id):
            created_ids.append(doc_id)
            return orig_bg(doc_id)

        with patch.object(DocumentIntakeService, "process_ocr_job_background", side_effect=spy_bg), patch.object(
            OCREngine, "extract_document", side_effect=fake_extract
        ):
            r = client.post(
                "/api/v1/ocr/upload?auto_process=true",
                files={"file": ("bg_test.jfif", img_bytes, "application/octet-stream")},
            )
        assert r.status_code == 201, r.text
        body = r.json()
        doc_id = body["id"]
        assert body["status"] == "queued"

        r_after = client.get(f"/api/v1/ocr/documents/{doc_id}")
        assert r_after.status_code == 200
        d_after = r_after.json()
        assert d_after["status"] == "needs_review"
        assert d_after["jobs"][0]["job_status"] == "completed"
        assert "processing" in observed_statuses

        # 2. Failure state
        fail_bytes = b"\xff\xd8\xff\xe0" + uuid.uuid4().bytes + b"\x00" * 64
        with patch.object(OCREngine, "extract_document", side_effect=RuntimeError("Simulated OCR crash")):
            rf = client.post(
                "/api/v1/ocr/upload?auto_process=true",
                files={"file": ("bg_fail.jpg", fail_bytes, "image/jpeg")},
            )
        assert rf.status_code == 201
        fail_id = rf.json()["id"]
        df = client.get(f"/api/v1/ocr/documents/{fail_id}").json()
        assert df["status"] == "failed"
        assert df["jobs"][0]["job_status"] == "failed"
        assert "Simulated OCR crash" in (df["jobs"][0]["error_message"] or "")

        # 3. Recovery after restart
        stuck_doc = InvoiceDocument(
            id=uuid.uuid4(),
            document_number=f"DOC-STUCK-{uuid.uuid4().hex[:6]}",
            file_path="/tmp/nonexistent.jpg",
            original_filename="stuck.jpg",
            file_size_bytes=123,
            file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            mime_type="image/jpeg",
            source="website",
            status="processing",
            submitted_by_id=admin.id,
        )
        db.add(stuck_doc)
        db.flush()
        old_ts = datetime.now(timezone.utc) - timedelta(seconds=settings.OCR_TIMEOUT_SECONDS * 3)
        stuck_job = OCRProcessingJob(
            document_id=stuck_doc.id,
            job_status="running",
            ocr_engine="local",
            attempt_number=1,
            started_at=old_ts,
        )
        db.add(stuck_job)
        db.commit()

        recovered = DocumentIntakeService.recover_interrupted_jobs(db)
        assert recovered >= 1
        db.refresh(stuck_doc)
        db.refresh(stuck_job)
        assert stuck_job.job_status == "interrupted"
        assert stuck_doc.status == "failed"
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        db.close()


def test_telegram_background_ingestion_with_test_doubles():
    db = SessionLocal()
    try:
        admin = _get_or_create_admin(db)
        tg_id = int(uuid.uuid4().int % 900_000_000 + 100_000_000)
        admin.telegram_user_id = tg_id
        db.commit()

        sent_msgs = []

        async def fake_send(chat_id, text):
            sent_msgs.append((chat_id, text))

        img_bytes = b"\xff\xd8\xff\xe0" + uuid.uuid4().bytes + b"\x00" * 64
        update = {
            "message": {
                "message_id": 101,
                "chat": {"id": 555001},
                "from": {"id": tg_id},
                "photo": [{"file_id": "tg_file_12345678", "width": 1280, "height": 720}],
            }
        }

        with patch.object(
            TelegramService, "get_authenticated_user_by_telegram_id", return_value=admin
        ), patch.object(TelegramService, "_send_message", side_effect=fake_send), patch.object(
            TelegramService, "_download_telegram_file", new=AsyncMock(return_value=img_bytes)
        ), patch.object(OCREngine, "extract_document", return_value=_stub_extracted()):
            res = asyncio.run(TelegramService.process_telegram_update(db, update))

        assert res["status"] == "success"
        assert len(sent_msgs) == 2
        assert "Needs Review" in sent_msgs[1][1]
        assert "File / Document" in sent_msgs[1][1]
    finally:
        db.close()
