"""
PART A #6: Persistence test for OCR document preview across app restart.
Uploads a real JPEG via POST /api/v1/ocr/upload, simulates an app restart
(fresh TestClient + fresh DB session), verifies unauthenticated GET /file -> 401,
and verifies authenticated GET /documents/{id} + GET /documents/{id}/file -> 200
with matching content-type and byte count.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import generate_csrf_token, generate_session_token, hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentReviewLog
from app.models.session import Session as UserSession
from app.models.user import User
from app.services.document_intake_service import DocumentIntakeService

FIXTURE_IMG = Path(__file__).parent / "fixtures" / "real_invoice_139916.jpeg"


def test_uploaded_document_preview_survives_app_restart():
    raw_bytes = FIXTURE_IMG.read_bytes() + b"\x00" + uuid.uuid4().bytes
    db = SessionLocal()
    doc_id = None
    file_path = None
    created_user = False
    session_token = None
    user = db.query(User).filter(User.role == "admin", User.is_active == True).first()  # noqa: E712
    if not user:
        created_user = True
        user = User(
            email=f"preview_test_{uuid.uuid4().hex[:8]}@navigen.com",
            password_hash=hash_password("TestPass123!"),
            full_name="Preview Test Admin",
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    try:
        session_token, session_token_hash = generate_session_token()
        csrf_token = generate_csrf_token()
        now = datetime.now(timezone.utc)
        sess = UserSession(
            user_id=user.id,
            token_hash=session_token_hash,
            ip_address="127.0.0.1",
            user_agent="pytest-preview",
            absolute_expires_at=now + timedelta(hours=1),
            last_activity_at=now,
            is_revoked=False,
        )
        db.add(sess)
        db.commit()

        # 1. Upload document using authenticated session cookie + CSRF header
        client1 = TestClient(app)
        client1.cookies.set(settings.COOKIE_NAME, session_token)
        client1.cookies.set(settings.CSRF_COOKIE_NAME, csrf_token)
        up_res = client1.post(
            "/api/v1/ocr/upload?auto_process=false",
            files={"file": ("restart_preview_test.jpeg", raw_bytes, "image/jpeg")},
            headers={settings.CSRF_HEADER_NAME: csrf_token},
        )
        assert up_res.status_code == 201, up_res.text
        doc_id = up_res.json()["id"]

        db.expire_all()
        doc_row = db.query(InvoiceDocument).filter(InvoiceDocument.id == uuid.UUID(doc_id)).first()
        assert doc_row is not None
        file_path = doc_row.file_path
        assert os.path.exists(file_path)
        assert os.path.getsize(file_path) == len(raw_bytes)

        # 2. Simulate app restart: fresh TestClient + fresh DB session + startup recovery
        db.close()
        db = SessionLocal()
        DocumentIntakeService.recover_interrupted_jobs(db, include_recent=True)

        # Unauthenticated request must be rejected (401)
        unauth_client = TestClient(app)
        unauth_file = unauth_client.get(f"/api/v1/ocr/documents/{doc_id}/file")
        assert unauth_file.status_code == 401

        # Authenticated review drawer open: GET JSON + GET /file with session cookie
        client2 = TestClient(app)
        client2.cookies.set(settings.COOKIE_NAME, session_token)
        meta_res = client2.get(f"/api/v1/ocr/documents/{doc_id}")
        assert meta_res.status_code == 200
        assert meta_res.json()["id"] == doc_id

        file_res = client2.get(f"/api/v1/ocr/documents/{doc_id}/file")
        assert file_res.status_code == 200
        assert file_res.headers.get("content-type", "").startswith("image/jpeg")
        assert len(file_res.content) == len(raw_bytes)
        assert file_res.content == raw_bytes
    finally:
        # Clean up test artifacts from DB and disk
        if doc_id:
            db.query(InvoiceDocumentReviewLog).filter(InvoiceDocumentReviewLog.document_id == uuid.UUID(doc_id)).delete()
            db.query(InvoiceDocument).filter(InvoiceDocument.id == uuid.UUID(doc_id)).delete()
        if session_token:
            db.query(UserSession).filter(UserSession.user_id == user.id, UserSession.user_agent == "pytest-preview").delete()
        if created_user:
            db.delete(user)
        db.commit()
        db.close()
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
