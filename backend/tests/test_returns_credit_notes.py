"""
Returns & Credit Notes End-to-End Backend Tests (navigen_test_db only).
Verifies:
1. POST /api/v1/invoices/credit-notes creation, invoice receivable & status reconciliation.
2. Idempotency key prevents duplicate credit notes or double receivable reduction.
3. GET /api/v1/invoices/credit-notes list, search, status filter, and pagination.
4. GET /api/v1/invoices/credit-notes/{id} detail retrieval and 404 for unknown IDs.
5. Role authorization: rep receives 403; non-rep (admin/bum) can create within scope.
6. Validation rejections (excess quantity, draft invoice) do not mutate invoice, stock, or cash-in.
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user
from app.db.session import SessionLocal
from app.main import app
from app.models.cash_in import CashReceipt
from app.models.inventory import StockMovement
from app.models.invoice import CreditNote, CreditNoteLine, Invoice, InvoiceLine
from app.models.product import Product
from app.models.sell_out import Distributor
from app.models.user import User


def _auth(u: User):
    return SimpleNamespace(
        id=u.id,
        email=u.email,
        full_name=u.full_name,
        role=u.role,
        is_active=u.is_active,
        is_email_verified=u.is_email_verified,
        approval_status=u.approval_status,
        business_unit=u.business_unit,
    )


def _get_or_create_user(db, role: str) -> User:
    u = (
        db.query(User)
        .filter(User.role == role, User.is_active.is_(True), User.approval_status == "approved")
        .first()
    )
    if u:
        return u
    u = User(
        email=f"cn_test_{role}_{uuid.uuid4().hex[:6]}@test.local",
        full_name=f"CN Test {role}",
        password_hash="x",
        role=role,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _seed_issued_invoice(db, creator: User, status: str = "issued") -> tuple[Invoice, InvoiceLine, Product, Distributor]:
    dist = Distributor(
        name=f"CN Test Distributor {uuid.uuid4().hex[:6]}",
        code=f"CND-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db.add(dist)
    db.flush()

    prod = Product(
        name=f"CN Test Product {uuid.uuid4().hex[:6]}",
        code=f"CNP-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db.add(prod)
    db.flush()

    now = datetime.now(timezone.utc)
    inv = Invoice(
        id=uuid.uuid4(),
        invoice_number=f"INV-CN-{uuid.uuid4().hex[:8].upper()}",
        distributor_id=dist.id,
        customer_name=dist.name,
        issue_date=date.today(),
        currency="EGP",
        status=status,
        subtotal=Decimal("500.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("500.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("500.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("500.00") if status != "draft" else Decimal("0.00"),
        created_by_id=creator.id,
        issued_by_id=creator.id if status != "draft" else None,
        issued_at=now if status != "draft" else None,
        created_at=now,
        updated_at=now,
    )
    db.add(inv)
    db.flush()

    line = InvoiceLine(
        id=uuid.uuid4(),
        invoice_id=inv.id,
        product_id=prod.id,
        invoiced_package_quantity=Decimal("5.0000"),
        invoiced_quantity=Decimal("5.0000"),
        base_unit="box",
        unit_price=Decimal("100.00"),
        line_subtotal=Decimal("500.00"),
        line_discount=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        line_total=Decimal("500.00"),
        credited_quantity=Decimal("0.0000"),
        credited_amount=Decimal("0.00"),
        created_at=now,
    )
    db.add(line)
    db.commit()
    db.refresh(inv)
    db.refresh(line)
    return inv, line, prod, dist


def test_list_get_create_credit_note_and_idempotency():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        inv, line, prod, dist = _seed_issued_invoice(db, admin, status="issued")
        movements_before = db.query(StockMovement).count()
        receipts_before = db.query(CashReceipt).count()

        app.dependency_overrides[get_current_user] = lambda: admin
        client = TestClient(app)

        idem_key = f"cn-idem-{uuid.uuid4().hex[:8]}"
        payload = {
            "invoice_id": str(inv.id),
            "reason": "Near expiry return",
            "notes": "Verified by QA",
            "idempotency_key": idem_key,
            "lines": [
                {
                    "invoice_line_id": str(line.id),
                    "credited_package_quantity": "2.0000",
                    "reason": "Box damaged",
                }
            ],
        }

        res1 = client.post("/api/v1/invoices/credit-notes", json=payload)
        assert res1.status_code == 201, res1.text
        cn1 = res1.json()
        assert cn1["credit_note_number"].startswith("CN-")
        assert cn1["status"] == "pending"
        assert Decimal(str(cn1["total_amount"])) == Decimal("200.00")
        assert cn1["invoice_number"] == inv.invoice_number
        assert cn1["distributor_name"] == dist.name
        assert len(cn1["lines"]) == 1
        assert cn1["lines"][0]["product_name"] == prod.name

        # Idempotent retry should return the exact same credit note without double-crediting
        res2 = client.post("/api/v1/invoices/credit-notes", json=payload)
        assert res2.status_code == 201, res2.text
        cn2 = res2.json()
        assert cn2["id"] == cn1["id"]

        # While pending, invoice receivable has NOT changed yet
        db.expire_all()
        inv_pending = db.query(Invoice).filter(Invoice.id == inv.id).first()
        assert inv_pending is not None
        assert inv_pending.status == "issued"
        assert Decimal(str(inv_pending.remaining_receivable)) == Decimal("500.00")

        # Admin approves credit note -> invoice reconciles
        app_res = client.post(f"/api/v1/invoices/credit-notes/{cn1['id']}/approve")
        assert app_res.status_code == 200, app_res.text
        assert app_res.json()["status"] == "approved"

        db.expire_all()
        inv_after = db.query(Invoice).filter(Invoice.id == inv.id).first()
        assert inv_after is not None
        assert inv_after.status == "partially_credited"
        assert Decimal(str(inv_after.credited_amount)) == Decimal("200.00")
        assert Decimal(str(inv_after.remaining_receivable)) == Decimal("300.00")

        # List endpoint with search and status filter
        list_res = client.get(
            "/api/v1/invoices/credit-notes",
            params={"search": cn1["credit_note_number"], "status": "approved"},
        )
        assert list_res.status_code == 200, list_res.text
        list_data = list_res.json()
        assert list_data["total"] >= 1
        assert any(item["id"] == cn1["id"] for item in list_data["items"])

        # Detail endpoint
        detail_res = client.get(f"/api/v1/invoices/credit-notes/{cn1['id']}")
        assert detail_res.status_code == 200, detail_res.text
        detail_data = detail_res.json()
        assert detail_data["id"] == cn1["id"]
        assert detail_data["reason"] == "Near expiry return"

        # Unknown ID -> 404
        not_found = client.get(f"/api/v1/invoices/credit-notes/{uuid.uuid4()}")
        assert not_found.status_code == 404

        # No unintended stock movements or cash receipts
        assert db.query(StockMovement).count() == movements_before
        assert db.query(CashReceipt).count() == receipts_before
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_credit_note_rbac_and_validation_safety():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        rep = _get_or_create_user(db, "rep")
        bum = _get_or_create_user(db, "business_unit_manager")
        flm = _get_or_create_user(db, "first_line_manager")
        mm = _get_or_create_user(db, "marketing_manager")

        inv_issued, line_issued, _, _ = _seed_issued_invoice(db, bum, status="issued")
        inv_draft, line_draft, _, _ = _seed_issued_invoice(db, admin, status="draft")
        cn_count_before = db.query(CreditNote).count()

        # 1. Rep cannot create a credit note (403)
        app.dependency_overrides[get_current_user] = lambda: rep
        client = TestClient(app)
        rep_res = client.post(
            "/api/v1/invoices/credit-notes",
            json={
                "invoice_id": str(inv_issued.id),
                "reason": "Rep attempt",
                "lines": [{"invoice_line_id": str(line_issued.id), "credited_package_quantity": "1"}],
            },
        )
        assert rep_res.status_code == 403
        assert db.query(CreditNote).count() == cn_count_before

        # 2. BUM can create a pending credit note on an accessible invoice, but CANNOT approve it (403)
        app.dependency_overrides[get_current_user] = lambda: bum
        bum_res = client.post(
            "/api/v1/invoices/credit-notes",
            json={
                "invoice_id": str(inv_issued.id),
                "reason": "BUM submitted return",
                "lines": [{"invoice_line_id": str(line_issued.id), "credited_package_quantity": "1"}],
            },
        )
        assert bum_res.status_code == 201, bum_res.text
        assert bum_res.json()["status"] == "pending"
        bum_cn_id = bum_res.json()["id"]

        for non_admin in (bum, flm, mm, rep):
            auth_u = _auth(non_admin)
            app.dependency_overrides[get_current_user] = lambda u=auth_u: u
            non_admin_app = client.post(f"/api/v1/invoices/credit-notes/{bum_cn_id}/approve")
            assert non_admin_app.status_code == 403, f"Expected 403 for {non_admin.role}, got {non_admin_app.status_code}"

        db.expire_all()
        inv_still_issued = db.query(Invoice).filter(Invoice.id == inv_issued.id).first()
        assert inv_still_issued is not None
        assert inv_still_issued.status == "issued"
        assert Decimal(str(inv_still_issued.remaining_receivable)) == Decimal("500.00")

        # Admin approves the BUM's pending credit note
        app.dependency_overrides[get_current_user] = lambda: admin
        admin_app_res = client.post(f"/api/v1/invoices/credit-notes/{bum_cn_id}/approve")
        assert admin_app_res.status_code == 200, admin_app_res.text

        # 3. Excess quantity rejected (400) and leaves remaining_receivable at 400.00
        app.dependency_overrides[get_current_user] = lambda: admin
        excess_res = client.post(
            "/api/v1/invoices/credit-notes",
            json={
                "invoice_id": str(inv_issued.id),
                "reason": "Too much",
                "lines": [{"invoice_line_id": str(line_issued.id), "credited_package_quantity": "10"}],
            },
        )
        assert excess_res.status_code == 400
        db.expire_all()
        inv_after = db.query(Invoice).filter(Invoice.id == inv_issued.id).first()
        assert inv_after is not None
        assert Decimal(str(inv_after.remaining_receivable)) == Decimal("400.00")

        # 4. Draft invoice rejected (400)
        draft_res = client.post(
            "/api/v1/invoices/credit-notes",
            json={
                "invoice_id": str(inv_draft.id),
                "reason": "Draft return",
                "lines": [{"invoice_line_id": str(line_draft.id), "credited_package_quantity": "1"}],
            },
        )
        assert draft_res.status_code == 400

        # 5. Rejecting a pending credit note releases its reserved quantity
        pend_res = client.post(
            "/api/v1/invoices/credit-notes",
            json={
                "invoice_id": str(inv_issued.id),
                "reason": "Pending to be rejected",
                "lines": [{"invoice_line_id": str(line_issued.id), "credited_package_quantity": "4"}],
            },
        )
        assert pend_res.status_code == 201, pend_res.text
        pend_id = pend_res.json()["id"]

        # While pending, requesting 1 more exceeds remaining (5 - 1 approved - 4 pending = 0)
        blocked_res = client.post(
            "/api/v1/invoices/credit-notes",
            json={
                "invoice_id": str(inv_issued.id),
                "reason": "Blocked while pending",
                "lines": [{"invoice_line_id": str(line_issued.id), "credited_package_quantity": "1"}],
            },
        )
        assert blocked_res.status_code == 400

        # Admin rejects -> releases reservation -> 1 more succeeds
        rej_res = client.post(
            f"/api/v1/invoices/credit-notes/{pend_id}/reject",
            json={"rejection_reason": "Incorrect discount calculation"},
        )
        assert rej_res.status_code == 200, rej_res.text
        assert rej_res.json()["status"] == "rejected"

        after_rej_res = client.post(
            "/api/v1/invoices/credit-notes",
            json={
                "invoice_id": str(inv_issued.id),
                "reason": "Re-submitted after rejection",
                "lines": [{"invoice_line_id": str(line_issued.id), "credited_package_quantity": "2"}],
            },
        )
        assert after_rej_res.status_code == 201, after_rej_res.text
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_credit_note_territory_scope_enforcement():
    db = SessionLocal()
    try:
        admin = _get_or_create_user(db, "admin")
        # Create a dedicated isolated first_line_manager with no managed reps
        flm = User(
            email=f"cn_flm_scope_{uuid.uuid4().hex[:6]}@test.local",
            full_name="CN Scope FLM",
            password_hash="x",
            role="first_line_manager",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(flm)
        db.commit()
        db.refresh(flm)

        # Invoice owned/created by admin (out of scope for flm)
        inv_out, line_out, _, _ = _seed_issued_invoice(db, admin, status="issued")
        # Invoice owned/created by flm (in scope for flm)
        inv_in, line_in, _, _ = _seed_issued_invoice(db, flm, status="issued")

        cn_count_before = db.query(CreditNote).count()
        cn_line_count_before = db.query(CreditNoteLine).count()

        app.dependency_overrides[get_current_user] = lambda: flm
        client = TestClient(app)

        # Out-of-scope invoice must be rejected with 403 and leave DB untouched
        out_res = client.post(
            "/api/v1/invoices/credit-notes",
            json={
                "invoice_id": str(inv_out.id),
                "reason": "Out of scope attempt",
                "lines": [{"invoice_line_id": str(line_out.id), "credited_package_quantity": "1"}],
            },
        )
        assert out_res.status_code == 403, out_res.text
        assert db.query(CreditNote).count() == cn_count_before
        assert db.query(CreditNoteLine).count() == cn_line_count_before

        db.expire_all()
        inv_out_after = db.query(Invoice).filter(Invoice.id == inv_out.id).first()
        assert inv_out_after is not None
        assert inv_out_after.status == "issued"
        assert Decimal(str(inv_out_after.credited_amount)) == Decimal("0.00")
        assert Decimal(str(inv_out_after.remaining_receivable)) == Decimal("500.00")

        # In-scope invoice succeeds for the same authorized non-Rep role
        in_res = client.post(
            "/api/v1/invoices/credit-notes",
            json={
                "invoice_id": str(inv_in.id),
                "reason": "In scope return",
                "lines": [{"invoice_line_id": str(line_in.id), "credited_package_quantity": "1"}],
            },
        )
        assert in_res.status_code == 201, in_res.text
        assert db.query(CreditNote).count() == cn_count_before + 1
        assert db.query(CreditNoteLine).count() == cn_line_count_before + 1
    finally:
        app.dependency_overrides.clear()
        db.close()
