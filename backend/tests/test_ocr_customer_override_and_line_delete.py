"""
Tests for OCR Invoice Review:
1. Customer / Account manual override (valid matched/mismatched active account, missing account, invalid ID, audit preservation, persistence)
2. Line item deletion & Decimal recalculation (single/multiple/all delete, approval block on 0 lines, persistence, audit log & raw_extraction preservation)

Safety: Creates only a temporary InvoiceDocument + lines + UserSession and deletes all created records & temp file in `finally:`. Never creates/approves real CRM invoices.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import generate_csrf_token, generate_session_token
from app.db.session import SessionLocal
from app.main import app
from app.models.hco import HCO
from app.models.hcp import HCP
from app.models.sell_out import Distributor
from app.models.ocr_document import (
    InvoiceDocument,
    InvoiceDocumentLine,
    InvoiceDocumentReviewLog,
)
from app.models.session import Session as UserSession
from app.models.user import User

FIXTURE_IMG = Path(__file__).parent / "fixtures" / "real_invoice_139916.jpeg"


def _setup_admin_client(db):
    user = (
        db.query(User)
        .filter(User.role == "admin", User.is_active == True)  # noqa: E712
        .first()
    )
    assert user is not None, "Expected an active admin user in navigen_db"
    session_token, session_token_hash = generate_session_token()
    csrf_token = generate_csrf_token()
    now = datetime.now(timezone.utc)
    sess = UserSession(
        user_id=user.id,
        token_hash=session_token_hash,
        ip_address="127.0.0.1",
        user_agent="pytest-ocr-review",
        absolute_expires_at=now + timedelta(hours=1),
        last_activity_at=now,
        is_revoked=False,
    )
    db.add(sess)
    db.commit()

    client = TestClient(app)
    client.cookies.set(settings.COOKIE_NAME, session_token)
    client.cookies.set(settings.CSRF_COOKIE_NAME, csrf_token)
    headers = {settings.CSRF_HEADER_NAME: csrf_token}
    return client, headers, sess


def _cleanup_doc_and_session(db, doc_id: str | None, file_path: str | None, sess: UserSession | None):
    if doc_id:
        uid = uuid.UUID(doc_id)
        db.query(InvoiceDocumentReviewLog).filter(
            InvoiceDocumentReviewLog.document_id == uid
        ).delete(synchronize_session=False)
        db.query(InvoiceDocumentLine).filter(
            InvoiceDocumentLine.document_id == uid
        ).delete(synchronize_session=False)
        db.query(InvoiceDocument).filter(
            InvoiceDocument.id == uid
        ).delete(synchronize_session=False)
    if sess is not None:
        db.query(UserSession).filter(UserSession.id == sess.id).delete(
            synchronize_session=False
        )
    db.commit()
    if file_path and os.path.exists(file_path):
        os.remove(file_path)


def test_customer_manual_override_and_validation():
    db = SessionLocal()
    doc_id = None
    file_path = None
    sess = None
    try:
        active_dist = (
            db.query(Distributor)
            .filter(Distributor.is_active == True)  # noqa: E712
            .first()
        )
        assert active_dist is not None, "Expected at least one active Distributor in navigen_db"

        client, headers, sess = _setup_admin_client(db)
        raw_bytes = FIXTURE_IMG.read_bytes() + b"\x00" + uuid.uuid4().bytes
        up_res = client.post(
            "/api/v1/ocr/upload?auto_process=false",
            files={"file": ("cust_override_test.jpeg", raw_bytes, "image/jpeg")},
            headers=headers,
        )
        assert up_res.status_code == 201, up_res.text
        doc_id = up_res.json()["id"]

        doc_row = db.query(InvoiceDocument).filter(InvoiceDocument.id == uuid.UUID(doc_id)).first()
        assert doc_row is not None
        file_path = doc_row.file_path
        doc_row.status = "needs_review"
        doc_row.direction = "sale"
        doc_row.buyer_name = "Unrelated OCR Name Co."
        doc_row.extracted_invoice_number = f"TEST-{uuid.uuid4().hex[:6]}"
        doc_row.total_amount = Decimal("100.00")
        doc_row.subtotal = Decimal("100.00")
        doc_row.tax_amount = Decimal("0.00")
        doc_row.discount_total = Decimal("0.00")
        db.add(
            InvoiceDocumentLine(
                document_id=doc_row.id,
                line_number=1,
                product_name="Test Product",
                quantity=Decimal("1"),
                unit_price=Decimal("100.00"),
                discount=Decimal("0.00"),
                line_subtotal=Decimal("100.00"),
                line_total=Decimal("100.00"),
            )
        )
        db.commit()

        # 1. Invalid/non-existent account IDs must be rejected (422)
        bad_id = str(uuid.uuid4())
        for field in ("distributor_id", "distributor_warehouse_id", "hco_id"):
            bad_res = client.post(
                f"/api/v1/ocr/documents/{doc_id}/review",
                json={"action": "correct", "updates": {field: bad_id}},
                headers=headers,
            )
            assert bad_res.status_code == 422, f"Expected 422 for invalid {field}, got {bad_res.status_code}: {bad_res.text}"

        # 2. Clearing customer and attempting approve must fail validation (400) without creating invoice
        no_cust_res = client.post(
            f"/api/v1/ocr/documents/{doc_id}/review",
            json={"action": "approve"},
            headers=headers,
        )
        assert no_cust_res.status_code == 400, no_cust_res.text

        # 3. Selecting a valid active CRM distributor whose name differs from OCR text must succeed
        override_res = client.post(
            f"/api/v1/ocr/documents/{doc_id}/review",
            json={
                "action": "correct",
                "updates": {
                    "distributor_id": str(active_dist.id),
                    "distributor_warehouse_id": None,
                    "hco_id": None,
                },
            },
            headers=headers,
        )
        assert override_res.status_code == 200, override_res.text
        body = override_res.json()
        assert body["distributor_id"] == str(active_dist.id)
        assert body["buyer_name"] == "Unrelated OCR Name Co."
        assert body["extra_fields"].get("raw_ocr_customer_name") == "Unrelated OCR Name Co."

        # 4. Persistence check across fresh GET
        get_res = client.get(f"/api/v1/ocr/documents/{doc_id}")
        assert get_res.status_code == 200
        fetched = get_res.json()
        assert fetched["distributor_id"] == str(active_dist.id)
        assert fetched["extra_fields"].get("raw_ocr_customer_name") == "Unrelated OCR Name Co."
    finally:
        _cleanup_doc_and_session(db, doc_id, file_path, sess)
        db.close()


def test_line_deletion_recalculates_totals_and_preserves_audit():
    db = SessionLocal()
    doc_id = None
    file_path = None
    sess = None
    try:
        client, headers, sess = _setup_admin_client(db)
        raw_bytes = FIXTURE_IMG.read_bytes() + b"\x00" + uuid.uuid4().bytes
        up_res = client.post(
            "/api/v1/ocr/upload?auto_process=false",
            files={"file": ("line_delete_test.jpeg", raw_bytes, "image/jpeg")},
            headers=headers,
        )
        assert up_res.status_code == 201, up_res.text
        doc_id = up_res.json()["id"]

        doc_row = db.query(InvoiceDocument).filter(InvoiceDocument.id == uuid.UUID(doc_id)).first()
        assert doc_row is not None
        file_path = doc_row.file_path
        doc_row.status = "needs_review"
        doc_row.direction = "sale"
        doc_row.raw_extraction = {"lines": [{"line_number": 1}, {"line_number": 2}, {"line_number": 3}]}
        l1 = InvoiceDocumentLine(
            document_id=doc_row.id,
            line_number=1,
            product_name="Item A",
            quantity=Decimal("10"),
            unit_price=Decimal("100.00"),
            discount=Decimal("10"),
            line_subtotal=Decimal("1000.00"),
            line_total=Decimal("900.00"),
        )
        l2 = InvoiceDocumentLine(
            document_id=doc_row.id,
            line_number=2,
            product_name="Item B",
            quantity=Decimal("5"),
            unit_price=Decimal("50.55"),
            discount=Decimal("0"),
            line_subtotal=Decimal("252.75"),
            line_total=Decimal("252.75"),
        )
        l3 = InvoiceDocumentLine(
            document_id=doc_row.id,
            line_number=3,
            product_name="Item C",
            quantity=Decimal("2"),
            unit_price=Decimal("12.34"),
            discount=Decimal("0"),
            line_subtotal=Decimal("24.68"),
            line_total=Decimal("24.68"),
        )
        db.add_all([l1, l2, l3])
        db.commit()
        db.refresh(l1)
        db.refresh(l2)
        db.refresh(l3)

        # 1. Delete 1 row -> Decimal recalculation: 252.75 + 24.68 = 277.43
        del1 = client.post(
            f"/api/v1/ocr/documents/{doc_id}/review",
            json={"action": "correct", "updates": {"lines": [{"id": str(l1.id), "_delete": True}]}},
            headers=headers,
        )
        assert del1.status_code == 200, del1.text
        d1 = del1.json()
        assert len(d1["lines"]) == 2
        assert Decimal(str(d1["subtotal"])) == Decimal("277.43")
        assert Decimal(str(d1["total_amount"])) == Decimal("277.43")

        # 2. Delete another row -> remaining total 24.68
        del2 = client.post(
            f"/api/v1/ocr/documents/{doc_id}/review",
            json={"action": "correct", "updates": {"lines": [{"id": str(l2.id), "_delete": True}]}},
            headers=headers,
        )
        assert del2.status_code == 200, del2.text
        d2 = del2.json()
        assert len(d2["lines"]) == 1
        assert Decimal(str(d2["total_amount"])) == Decimal("24.68")

        # 3. Delete final row -> 0 lines, total_amount is None, approve blocked (400)
        del3 = client.post(
            f"/api/v1/ocr/documents/{doc_id}/review",
            json={"action": "correct", "updates": {"lines": [{"id": str(l3.id), "_delete": True}]}},
            headers=headers,
        )
        assert del3.status_code == 200, del3.text
        d3 = del3.json()
        assert len(d3["lines"]) == 0
        assert d3["total_amount"] is None

        approve_empty = client.post(
            f"/api/v1/ocr/documents/{doc_id}/review",
            json={"action": "approve"},
            headers=headers,
        )
        assert approve_empty.status_code == 400, approve_empty.text

        # 4. Deleted rows do not reappear on fresh GET, and audit trail + raw_extraction remain intact
        fetched = client.get(f"/api/v1/ocr/documents/{doc_id}").json()
        assert len(fetched["lines"]) == 0
        assert fetched["raw_extraction"] == {"lines": [{"line_number": 1}, {"line_number": 2}, {"line_number": 3}]}
        deleted_logs = [
            lg for lg in fetched["review_logs"] if lg.get("new_value") == "[DELETED]"
        ]
        assert len(deleted_logs) >= 3
    finally:
        _cleanup_doc_and_session(db, doc_id, file_path, sess)
        db.close()


def test_hco_pharmacy_selection_persists_and_hcp_is_rejected():
    db = SessionLocal()
    doc_id = None
    file_path = None
    sess = None
    created_hco_id = None
    try:
        pharmacy_hco = (
            db.query(HCO)
            .filter(HCO.hco_type == "pharmacy", HCO.is_active == True)  # noqa: E712
            .first()
        )
        if pharmacy_hco is None:
            pharmacy_hco = HCO(
                name=f"Seed Pharmacy {uuid.uuid4().hex[:6]}",
                hco_type="pharmacy",
                is_active=True,
            )
            db.add(pharmacy_hco)
            db.commit()
            db.refresh(pharmacy_hco)
            created_hco_id = pharmacy_hco.id
        any_hcp = db.query(HCP).first()

        client, headers, sess = _setup_admin_client(db)
        raw_bytes = FIXTURE_IMG.read_bytes() + b"\x00" + uuid.uuid4().bytes
        up_res = client.post(
            "/api/v1/ocr/upload?auto_process=false",
            files={"file": ("hco_override_test.jpeg", raw_bytes, "image/jpeg")},
            headers=headers,
        )
        assert up_res.status_code == 201, up_res.text
        doc_id = up_res.json()["id"]

        doc_row = db.query(InvoiceDocument).filter(InvoiceDocument.id == uuid.UUID(doc_id)).first()
        assert doc_row is not None
        file_path = doc_row.file_path
        doc_row.status = "needs_review"
        doc_row.direction = "sale"
        doc_row.customer_name = "dr\\ahmed"
        doc_row.buyer_name = "dr\\ahmed"
        doc_row.extracted_invoice_number = f"TEST-HCO-{uuid.uuid4().hex[:6]}"
        doc_row.total_amount = Decimal("100.00")
        doc_row.subtotal = Decimal("100.00")
        doc_row.tax_amount = Decimal("0.00")
        doc_row.discount_total = Decimal("0.00")
        db.commit()

        # 1. HCP doctor ID must be rejected as hco_id (422)
        if any_hcp is not None:
            hcp_res = client.post(
                f"/api/v1/ocr/documents/{doc_id}/review",
                json={"action": "correct", "updates": {"hco_id": str(any_hcp.id)}},
                headers=headers,
            )
            assert hcp_res.status_code == 422, hcp_res.text

        # 2. Selecting valid active pharmacy HCO persists hco_id and keeps OCR reference unchanged
        hco_res = client.post(
            f"/api/v1/ocr/documents/{doc_id}/review",
            json={
                "action": "correct",
                "updates": {
                    "distributor_id": None,
                    "distributor_warehouse_id": None,
                    "hco_id": str(pharmacy_hco.id),
                    "customer_name": "dr\\ahmed",
                },
            },
            headers=headers,
        )
        assert hco_res.status_code == 200, hco_res.text
        body = hco_res.json()
        assert body["hco_id"] == str(pharmacy_hco.id)
        assert body["hco_name"] == pharmacy_hco.name
        assert body["distributor_id"] is None
        assert body["customer_name"] == "dr\\ahmed"
        assert body["extra_fields"].get("raw_ocr_customer_name") == "dr\\ahmed"

        # 3. Fresh GET confirms persistence and zero customer validation blockers
        fetched = client.get(f"/api/v1/ocr/documents/{doc_id}").json()
        assert fetched["hco_id"] == str(pharmacy_hco.id)
        assert fetched["hco_name"] == pharmacy_hco.name
        assert fetched["extra_fields"].get("raw_ocr_customer_name") == "dr\\ahmed"
        blockers = (fetched.get("approval_validation") or {}).get("blockers", [])
        cust_blockers = [
            b for b in blockers if b.get("code") in ("unresolved_customer", "invalid_hco_type")
        ]
        assert len(cust_blockers) == 0, f"Unexpected customer blockers: {cust_blockers}"
    finally:
        _cleanup_doc_and_session(db, doc_id, file_path, sess)
        if created_hco_id is not None:
            db.query(HCO).filter(HCO.id == created_hco_id).delete(synchronize_session=False)
            db.commit()
        db.close()
