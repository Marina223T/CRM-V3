"""
Phase 4 — OCR Safety, Validation Routing, Review Loop, Draft Guard, Cache Bypass & Regex Tests.
"""

from __future__ import annotations

import asyncio
import uuid
from decimal import Decimal
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.ocr_document import (
    InvoiceDocument,
    InvoiceDocumentLine,
    InvoiceDocumentReviewLog,
    OCRProcessingJob,
    TelegramAccountLink,
)
from app.models.product import Product
from app.models.sell_out import Distributor
from app.models.user import User
from app.services.document_intake_service import DocumentIntakeService
from app.services.invoice_validator import apply_validation
from app.services.ocr_engine import (
    ExtractedInvoiceData,
    ExtractedLineItem,
    OCREngine,
    _arabic_label_normalize,
)
from app.services.ocr_patches import EGP_EVIDENCE, OCR_CACHE, cache_key
from app.services.telegram_service import TelegramService

PNG_BYTES_BASE = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100


def _unique_png() -> bytes:
    return PNG_BYTES_BASE + uuid.uuid4().bytes


def _get_or_create_admin(db) -> User:
    user = db.query(User).filter(User.role == "admin", User.is_active == True).first()
    if user:
        return user
    uid = uuid.uuid4().hex[:8]
    user = User(
        email=f"ocr_p4_{uid}@navigen.com",
        password_hash=hash_password("TestPass123!"),
        full_name="OCR Phase4 Admin",
        role="admin",
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _get_or_create_distributor(db) -> Distributor:
    dist = db.query(Distributor).filter(Distributor.is_active == True).first()
    if dist:
        return dist
    dist = Distributor(
        name=f"Test Dist {uuid.uuid4().hex[:6]}",
        code=f"TD-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db.add(dist)
    db.commit()
    db.refresh(dist)
    return dist


def _get_or_create_product(db) -> Product:
    prod = db.query(Product).filter(Product.is_active == True).first()
    if prod:
        return prod
    prod = Product(
        name="Panadol Extra 500mg",
        code=f"PRD-{uuid.uuid4().hex[:6]}",
        unit_price=Decimal("50.00"),
        is_active=True,
    )
    db.add(prod)
    db.commit()
    db.refresh(prod)
    return prod


def _stub_reconciled_extracted(order_num: str) -> ExtractedInvoiceData:
    data = ExtractedInvoiceData(
        raw_text=f"Invoice {order_num}",
        order_number=order_num,
        invoice_number=order_num,
        total_amount=Decimal("100.00"),
        field_confidences={"total_amount": 92.0, "order_number": 90.0},
        overall_confidence=Decimal("90.00"),
        engine_used="easyocr",
        lines=[
            ExtractedLineItem(
                line_number=1,
                description=f"Clean Item {order_num}",
                product_name=f"Clean Item {order_num}",
                quantity=Decimal("2"),
                unit_price=Decimal("50.00"),
                line_subtotal=Decimal("100.00"),
                line_total=Decimal("100.00"),
                confidence=Decimal("90.00"),
            )
        ],
    )
    return apply_validation(data)


def _stub_wrong_line_extracted(order_num: str) -> ExtractedInvoiceData:
    data = ExtractedInvoiceData(
        raw_text=f"Invoice {order_num}",
        order_number=order_num,
        invoice_number=order_num,
        total_amount=Decimal("100.00"),
        field_confidences={"total_amount": 92.0},
        overall_confidence=Decimal("88.00"),
        engine_used="easyocr",
        lines=[
            ExtractedLineItem(
                line_number=1,
                description=f"Clean Item {order_num}",
                product_name=f"Clean Item {order_num}",
                quantity=Decimal("2"),
                unit_price=Decimal("50.00"),
                line_subtotal=Decimal("100.00"),
                line_total=Decimal("160.00"),  # Wrong!
                confidence=Decimal("88.00"),
            )
        ],
    )
    return apply_validation(data)


class TestOCRSafetyAndRouting:
    def test_a_reconciled_invoice_persists_validation_fields_in_api_response(self):
        db = SessionLocal()
        try:
            user = _get_or_create_admin(db)
            app.dependency_overrides[get_current_user] = lambda: user
            client = TestClient(app)

            order_num = f"REC-{uuid.uuid4().hex[:6]}"
            stub = _stub_reconciled_extracted(order_num)
            png = _unique_png()

            with patch.object(OCREngine, "extract_document", return_value=stub):
                r = client.post(
                    "/api/v1/ocr/upload?auto_process=true",
                    files={"file": ("reconciled.png", png, "image/png")},
                )
            assert r.status_code == 201, r.text
            doc_id = r.json()["id"]

            r_get = client.get(f"/api/v1/ocr/documents/{doc_id}")
            assert r_get.status_code == 200
            data = r_get.json()
            assert data["status"] == "needs_review"
            assert data["validation_errors"] == []
            assert float(data["overall_confidence"]) >= 85.0
            assert data["extra_fields"]["totals_reconciled"] is True
            assert data["extra_fields"]["needs_review"] is False
            assert data["extra_fields"]["totals_recipe"] == "sum_lines"
            assert len(data["lines"]) == 1
            assert float(data["lines"][0]["line_confidence"]) == 90.0
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            db.close()

    def test_b_wrong_line_total_routes_to_manual_review_with_errors_saved(self):
        db = SessionLocal()
        try:
            user = _get_or_create_admin(db)
            app.dependency_overrides[get_current_user] = lambda: user
            client = TestClient(app)

            order_num = f"ERR-{uuid.uuid4().hex[:6]}"
            stub = _stub_wrong_line_extracted(order_num)
            png = _unique_png()

            with patch.object(OCREngine, "extract_document", return_value=stub):
                r = client.post(
                    "/api/v1/ocr/upload?auto_process=true",
                    files={"file": ("bad_line.png", png, "image/png")},
                )
            assert r.status_code == 201, r.text
            doc_id = r.json()["id"]

            r_get = client.get(f"/api/v1/ocr/documents/{doc_id}")
            assert r_get.status_code == 200
            data = r_get.json()
            assert data["status"] == "needs_review"
            assert data["extra_fields"]["needs_review"] is True
            assert data["extra_fields"]["totals_reconciled"] is False
            assert any("line 1" in e for e in data["validation_errors"])
            assert float(data["overall_confidence"]) <= 69.0
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            db.close()

    def test_c_correct_action_revalidates_updates_confidence_and_logs(self):
        db = SessionLocal()
        try:
            user = _get_or_create_admin(db)
            app.dependency_overrides[get_current_user] = lambda: user
            client = TestClient(app)

            order_num = f"COR-{uuid.uuid4().hex[:6]}"
            stub = _stub_wrong_line_extracted(order_num)
            png = _unique_png()

            with patch.object(OCREngine, "extract_document", return_value=stub):
                r = client.post(
                    "/api/v1/ocr/upload?auto_process=true",
                    files={"file": ("to_correct.png", png, "image/png")},
                )
            doc_id = r.json()["id"]
            r_get = client.get(f"/api/v1/ocr/documents/{doc_id}")
            line_id = r_get.json()["lines"][0]["id"]
            assert r_get.json()["extra_fields"]["totals_reconciled"] is False

            # Fix line_total from 160.00 -> 100.00
            r_cor = client.post(
                f"/api/v1/ocr/documents/{doc_id}/review",
                json={
                    "action": "correct",
                    "updates": {
                        "lines": [{"id": line_id, "line_total": "100.00"}],
                    },
                },
            )
            assert r_cor.status_code == 200, r_cor.text
            cor_data = r_cor.json()
            assert cor_data["validation_errors"] == []
            assert cor_data["extra_fields"]["totals_reconciled"] is True
            assert cor_data["extra_fields"]["needs_review"] is False
            assert float(cor_data["overall_confidence"]) >= 85.0
            assert cor_data["lines"][0]["is_manually_corrected"] is True
            assert any(log["action"] == "corrected" for log in cor_data["review_logs"])
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            db.close()

    def test_d_draft_creation_blocked_when_reconciliation_failed(self):
        db = SessionLocal()
        try:
            user = _get_or_create_admin(db)
            dist = _get_or_create_distributor(db)
            prod = _get_or_create_product(db)
            app.dependency_overrides[get_current_user] = lambda: user
            client = TestClient(app)

            doc = InvoiceDocument(
                document_number=f"DOC-BLK-{uuid.uuid4().hex[:6]}",
                file_path="/tmp/nonexistent_blk.png",
                original_filename="blk.png",
                file_size_bytes=100,
                file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
                mime_type="image/png",
                source="website",
                status="approved",
                order_number=f"BLK-{uuid.uuid4().hex[:6]}",
                distributor_id=dist.id,
                total_amount=Decimal("100.00"),
                validation_errors=[],
                extra_fields={"totals_reconciled": False, "needs_review": True},
                submitted_by_id=user.id,
            )
            db.add(doc)
            db.flush()
            db.add(
                InvoiceDocumentLine(
                    document_id=doc.id,
                    line_number=1,
                    description="Panadol Extra 500mg",
                    product_name="Panadol Extra 500mg",
                    matched_product_id=prod.id,
                    quantity=Decimal("2"),
                    unit_price=Decimal("50.00"),
                    line_total=Decimal("160.00"),
                    is_manually_corrected=False,
                )
            )
            db.commit()

            r = client.post(
                f"/api/v1/ocr/documents/{doc.id}/create-draft-invoice",
                json={"distributor_id": str(dist.id)},
            )
            assert r.status_code == 400
            assert "reconciliation" in r.json()["detail"].lower()
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            db.close()

    def test_e_retry_bypasses_cache_and_increments_attempt_number(self):
        db = SessionLocal()
        try:
            user = _get_or_create_admin(db)
            app.dependency_overrides[get_current_user] = lambda: user
            client = TestClient(app)

            order_num = f"RET-{uuid.uuid4().hex[:6]}"
            stub = _stub_reconciled_extracted(order_num)
            png = _unique_png()

            with patch.object(OCREngine, "extract_document", return_value=stub) as mock_ext:
                r = client.post(
                    "/api/v1/ocr/upload?auto_process=true",
                    files={"file": ("retry_doc.png", png, "image/png")},
                )
                assert r.status_code == 201
                doc_id = r.json()["id"]
                assert mock_ext.call_args.kwargs.get("bypass_cache") is False

                r_ret = client.post(
                    f"/api/v1/ocr/documents/{doc_id}/review",
                    json={"action": "retry"},
                )
                assert r_ret.status_code == 200, r_ret.text
                assert mock_ext.call_args.kwargs.get("bypass_cache") is True
                jobs = sorted(r_ret.json()["jobs"], key=lambda j: j["attempt_number"])
                assert [j["attempt_number"] for j in jobs] == [1, 2]
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            db.close()

    def test_f_telegram_document_follows_same_validation_and_routing(self):
        db = SessionLocal()
        try:
            user = _get_or_create_admin(db)
            tg_uid = int(uuid.uuid4().int % 1_000_000_000)
            link = db.query(TelegramAccountLink).filter(TelegramAccountLink.user_id == user.id).first()
            if not link:
                link = TelegramAccountLink(user_id=user.id, telegram_user_id=tg_uid, is_verified=True)
                db.add(link)
            else:
                link.telegram_user_id = tg_uid
                link.is_verified = True
            db.commit()

            order_num = f"TG-{uuid.uuid4().hex[:6]}"
            stub = _stub_wrong_line_extracted(order_num)
            png = _unique_png()
            sent_messages = []

            async def _fake_send(chat_id, text):
                sent_messages.append(text)

            async def _fake_dl(file_id):
                return png

            update = {
                "update_id": int(uuid.uuid4().int % 1_000_000_000),
                "message": {
                    "message_id": 42,
                    "chat": {"id": 999999},
                    "from": {"id": tg_uid, "username": "test_rep"},
                    "document": {"file_id": "file123", "file_name": "tg_inv.png", "mime_type": "image/png"},
                },
            }

            with (
                patch.object(OCREngine, "extract_document", return_value=stub),
                patch.object(TelegramService, "_send_message", side_effect=_fake_send),
                patch.object(TelegramService, "_download_telegram_file", side_effect=_fake_dl),
            ):
                res = asyncio.run(TelegramService.process_telegram_update(db, update))

            assert res["status"] == "success"
            doc = db.query(InvoiceDocument).filter(InvoiceDocument.id == uuid.UUID(res["document_id"])).first()
            assert doc is not None
            assert doc.source == "telegram"
            assert doc.status == "needs_review"
            assert doc.extra_fields["needs_review"] is True
            assert any("line 1" in e for e in doc.validation_errors)
            assert any("Needs Review" in m or "مراجعة يدوية" in m for m in sent_messages)
        finally:
            db.close()

    def test_g_arabic_label_replacer_and_egp_regex(self):
        # No partial-word replacement: "السر" -> "السعر" must NOT corrupt "السرطان" or "المسرور"
        assert _arabic_label_normalize("السر") == "السعر"
        assert "السعر" not in _arabic_label_normalize("السرطان")
        assert "السعر" not in _arabic_label_normalize("المسرور")

        # EGP regex: "جمعية" and "المجموع" must NOT count as EGP evidence
        assert not EGP_EVIDENCE.search("جمعية خيرية")
        assert not EGP_EVIDENCE.search("المجموع الكلي")
        assert EGP_EVIDENCE.search("100 ج.م")
        assert EGP_EVIDENCE.search("100 جنيه مصري")
        assert EGP_EVIDENCE.search("Total 100 EGP")
