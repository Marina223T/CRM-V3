"""
Standalone Physical Returns Workflow Tests (navigen_test_db only).
Tests customer+product eligibility, automatic FIFO invoice-line allocation,
batch traceability, concurrency locking, permissions, and Credit Note separation.
"""

from __future__ import annotations

import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.api.deps import get_current_user
from app.db.session import SessionLocal
from app.main import app
from app.models.hco import HCO
from app.models.inventory import Batch, StockBalance, StockMovement
from app.models.invoice import CreditNote, Invoice, InvoiceLine
from app.models.product import Product
from app.models.sell_out import Distributor
from app.models.user import User
from app.models.warehouse import Warehouse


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
        region=u.region,
    )


def _mk_user(db, role: str, bu: str | None = None, manager_id=None) -> User:
    u = User(
        email=f"spr_{role}_{uuid.uuid4().hex[:6]}@test.local",
        full_name=f"SPR {role}",
        password_hash="x",
        role=role,
        business_unit=bu,
        manager_id=manager_id,
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _mk_inv(db, creator: User, *, distributor_id=None, hco_id=None, status="issued", issue_date=None):
    now = datetime.now(timezone.utc)
    inv = Invoice(
        id=uuid.uuid4(),
        invoice_number=f"INV-SPR-{uuid.uuid4().hex[:8].upper()}",
        distributor_id=distributor_id,
        hco_id=hco_id,
        customer_name="SPR Customer",
        issue_date=issue_date or date.today(),
        currency="EGP",
        status=status,
        subtotal=Decimal("100000.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("100000.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("100000.00"),
        credited_amount=Decimal("0.00"),
        remaining_receivable=Decimal("100000.00"),
        created_by_id=creator.id,
        issued_by_id=creator.id,
        issued_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(inv)
    db.flush()
    return inv


def _mk_inv_line(db, inv: Invoice, prod: Product, qty: str, batch_number: str | None = None):
    now = datetime.now(timezone.utc)
    q = Decimal(qty)
    line = InvoiceLine(
        id=uuid.uuid4(),
        invoice_id=inv.id,
        product_id=prod.id,
        invoiced_package_quantity=q,
        invoiced_quantity=q,
        base_unit="box",
        unit_price=Decimal("100.00"),
        line_subtotal=q * Decimal("100.00"),
        line_discount=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        line_total=q * Decimal("100.00"),
        batch_number=batch_number,
        expiry_date=date.today() + timedelta(days=180) if batch_number else None,
        credited_quantity=Decimal("0.0000"),
        credited_amount=Decimal("0.00"),
        created_at=now,
    )
    db.add(line)
    db.flush()
    return line


def test_standalone_eligibility_multi_invoice_allocation_batch_and_permissions():
    db = SessionLocal()
    try:
        bu = f"BU-{uuid.uuid4().hex[:4]}"
        admin = _mk_user(db, "admin")
        bum = _mk_user(db, "business_unit_manager", bu=bu)
        flm = _mk_user(db, "first_line_manager", bu=bu)
        rep = _mk_user(db, "rep", bu=bu, manager_id=flm.id)
        other_rep = _mk_user(db, "rep", bu=f"OTHER-{uuid.uuid4().hex[:4]}")
        mkt = _mk_user(db, "marketing_manager")

        dist1 = Distributor(name=f"SPR Dist1 {uuid.uuid4().hex[:6]}", code=f"SD1-{uuid.uuid4().hex[:6]}", is_active=True)
        dist2 = Distributor(name=f"SPR Dist2 {uuid.uuid4().hex[:6]}", code=f"SD2-{uuid.uuid4().hex[:6]}", is_active=True)
        hco1 = HCO(name=f"SPR HCO1 {uuid.uuid4().hex[:6]}", hco_type="pharmacy", assigned_rep_id=rep.id, is_active=True)
        p_sold = Product(name=f"SoldProd {uuid.uuid4().hex[:6]}", code=f"SP1-{uuid.uuid4().hex[:6]}", is_active=True)
        p_draft = Product(name=f"DraftProd {uuid.uuid4().hex[:6]}", code=f"SP2-{uuid.uuid4().hex[:6]}", is_active=True)
        p_void = Product(name=f"VoidProd {uuid.uuid4().hex[:6]}", code=f"SP3-{uuid.uuid4().hex[:6]}", is_active=True)
        p_other = Product(name=f"OtherCustProd {uuid.uuid4().hex[:6]}", code=f"SP4-{uuid.uuid4().hex[:6]}", is_active=True)
        p_nobatch = Product(name=f"NoBatchProd {uuid.uuid4().hex[:6]}", code=f"SP5-{uuid.uuid4().hex[:6]}", is_active=True)
        wh = Warehouse(code=f"WHS-{uuid.uuid4().hex[:6].upper()}", name=f"SPR WH {uuid.uuid4().hex[:6]}", warehouse_type="main", status="active", capacity_units=5000, is_active=True)
        db.add_all([dist1, dist2, hco1, p_sold, p_draft, p_void, p_other, p_nobatch, wh])
        db.flush()

        b1 = Batch(batch_number=f"B1-{uuid.uuid4().hex[:5].upper()}", product_id=p_sold.id, expiry_date=date.today() + timedelta(days=200), status="healthy")
        b2 = Batch(batch_number=f"B2-{uuid.uuid4().hex[:5].upper()}", product_id=p_sold.id, expiry_date=date.today() + timedelta(days=300), status="healthy")
        b_unrelated = Batch(batch_number=f"BU-{uuid.uuid4().hex[:5].upper()}", product_id=p_sold.id, expiry_date=date.today() + timedelta(days=400), status="healthy")
        db.add_all([b1, b2, b_unrelated])
        db.flush()

        # Two issued invoices for dist1 (60 + 40 = 100 boxes of p_sold, plus 10 boxes of p_nobatch)
        inv1 = _mk_inv(db, rep, distributor_id=dist1.id, status="issued", issue_date=date.today() - timedelta(days=5))
        _mk_inv_line(db, inv1, p_sold, "60", b1.batch_number)
        _mk_inv_line(db, inv1, p_nobatch, "10", None)

        inv2 = _mk_inv(db, rep, distributor_id=dist1.id, status="issued", issue_date=date.today() - timedelta(days=1))
        _mk_inv_line(db, inv2, p_sold, "40", b2.batch_number)

        # Draft & voided invoices for dist1
        inv_draft = _mk_inv(db, rep, distributor_id=dist1.id, status="draft")
        _mk_inv_line(db, inv_draft, p_draft, "20", None)
        inv_void = _mk_inv(db, rep, distributor_id=dist1.id, status="voided")
        _mk_inv_line(db, inv_void, p_void, "20", None)

        # Issued invoice for dist2 (another customer) & hco1
        inv_d2 = _mk_inv(db, rep, distributor_id=dist2.id, status="issued")
        _mk_inv_line(db, inv_d2, p_other, "30", None)
        inv_hco = _mk_inv(db, rep, hco_id=hco1.id, status="issued")
        _mk_inv_line(db, inv_hco, p_sold, "15", b1.batch_number)
        db.commit()

        client = TestClient(app)

        # Marketing manager cannot list eligible customers or create returns
        app.dependency_overrides[get_current_user] = lambda: _auth(mkt)
        assert client.get("/api/v1/returns/eligible-customers").json()["items"] == []
        mkt_create = client.post(
            "/api/v1/returns",
            json={
                "customer_type": "distributor",
                "customer_id": str(dist1.id),
                "reason": "Expired",
                "lines": [{"product_id": str(p_sold.id), "requested_package_quantity": "1"}],
            },
        )
        assert mkt_create.status_code == 403

        # Other rep cannot see dist1's products
        app.dependency_overrides[get_current_user] = lambda: _auth(other_rep)
        assert client.get(f"/api/v1/returns/eligible-products?customer_type=distributor&customer_id={dist1.id}").json()["items"] == []

        # Rep sees eligible products for dist1 (only p_sold=100, p_nobatch=10; NOT p_draft, p_void, p_other)
        app.dependency_overrides[get_current_user] = lambda: _auth(rep)
        prods_res = client.get(f"/api/v1/returns/eligible-products?customer_type=distributor&customer_id={dist1.id}")
        assert prods_res.status_code == 200
        prod_ids = {p["product_id"]: Decimal(str(p["remaining_package_quantity"])) for p in prods_res.json()["items"]}
        assert prod_ids[str(p_sold.id)] == Decimal("100.0000")
        assert prod_ids[str(p_nobatch.id)] == Decimal("10.0000")
        assert str(p_draft.id) not in prod_ids
        assert str(p_void.id) not in prod_ids
        assert str(p_other.id) not in prod_ids

        # Reject product not sold / draft / voided / other customer / unrelated batch / over-quantity
        for bad_prod in (p_draft, p_void, p_other):
            bad_res = client.post(
                "/api/v1/returns",
                json={
                    "customer_type": "distributor",
                    "customer_id": str(dist1.id),
                    "reason": "Invalid product check",
                    "lines": [{"product_id": str(bad_prod.id), "requested_package_quantity": "1"}],
                },
            )
            assert bad_res.status_code == 400

        bad_batch = client.post(
            "/api/v1/returns",
            json={
                "customer_type": "distributor",
                "customer_id": str(dist1.id),
                "reason": "Unrelated batch",
                "lines": [{"product_id": str(p_sold.id), "batch_id": str(b_unrelated.id), "requested_package_quantity": "1"}],
            },
        )
        assert bad_batch.status_code == 400

        over_qty = client.post(
            "/api/v1/returns",
            json={
                "customer_type": "distributor",
                "customer_id": str(dist1.id),
                "reason": "Over qty",
                "lines": [{"product_id": str(p_sold.id), "requested_package_quantity": "101"}],
            },
        )
        assert over_qty.status_code == 400

        # Submit standalone request for 80 boxes of p_sold (spans inv1=60 + inv2=20) + 5 boxes of p_nobatch
        stock_before = db.query(StockBalance).count()
        mv_before = db.query(StockMovement).count()
        cn_before = db.query(CreditNote).count()

        # Missing/empty reason is rejected (422)
        no_reason = client.post(
            "/api/v1/returns",
            json={
                "customer_type": "distributor",
                "customer_id": str(dist1.id),
                "reason": "",
                "lines": [{"product_id": str(p_sold.id), "requested_package_quantity": "1"}],
            },
        )
        assert no_reason.status_code == 422

        ok_res = client.post(
            "/api/v1/returns",
            json={
                "customer_type": "distributor",
                "customer_id": str(dist1.id),
                "reason": "Damaged",
                "notes": "Outer carton crushed on arrival",
                "lines": [
                    {"product_id": str(p_sold.id), "requested_package_quantity": "80"},
                    {"product_id": str(p_nobatch.id), "requested_package_quantity": "5"},
                ],
            },
        )
        assert ok_res.status_code == 201, ok_res.text
        ret = ok_res.json()
        assert ret["notes"] == "Outer carton crushed on arrival"
        assert ret["status"] == "pending"
        assert ret["request_status"] == "submitted"
        assert ret["invoice_id"] is None  # spans inv1 + inv2
        assert len(ret["lines"]) == 3  # 60 from inv1, 20 from inv2, 5 from inv1(p_nobatch)
        nobatch_lines = [l for l in ret["lines"] if l["product_id"] == str(p_nobatch.id)]
        assert nobatch_lines[0]["batch_id"] is None
        assert nobatch_lines[0]["original_batch_number"] is None

        # Creation did NOT change stock, movements, or credit notes
        assert db.query(StockBalance).count() == stock_before
        assert db.query(StockMovement).count() == mv_before
        assert db.query(CreditNote).count() == cn_before

        # Remaining returnable for p_sold is now 20
        prods_after = client.get(f"/api/v1/returns/eligible-products?customer_type=distributor&customer_id={dist1.id}").json()["items"]
        rem_sold = next(p for p in prods_after if p["product_id"] == str(p_sold.id))
        assert Decimal(str(rem_sold["remaining_package_quantity"])) == Decimal("20.0000")

        # FLM & BUM can see the return in list
        for mgr in (flm, bum):
            db.refresh(mgr)
            auth_mgr = _auth(mgr)
            app.dependency_overrides[get_current_user] = lambda a=auth_mgr: a
            assert any(r["id"] == ret["id"] for r in client.get("/api/v1/returns").json()["items"])

        # Receive & approve credit on multi-invoice standalone return (creates 2 CreditNotes atomically)
        db.refresh(admin)
        auth_admin = _auth(admin)
        app.dependency_overrides[get_current_user] = lambda a=auth_admin: a
        recv_res = client.post(
            f"/api/v1/returns/{ret['id']}/receive",
            json={
                "warehouse_id": str(wh.id),
                "lines": [
                    {
                        "return_request_line_id": l["id"],
                        "received_package_quantity": str(l["requested_package_quantity"]),
                        **({"batch_id": l["batch_id"]} if l["batch_id"] else {}),
                    }
                    for l in ret["lines"]
                ],
            },
        )
        assert recv_res.status_code == 200, recv_res.text
        cred_res = client.post(f"/api/v1/returns/{ret['id']}/approve-credit", json={})
        assert cred_res.status_code == 200, cred_res.text
        assert cred_res.json()["credit_note_id"] is not None

        # HCO standalone return + rejection releases reserved quantity
        app.dependency_overrides[get_current_user] = lambda: _auth(rep)
        hco_ret = client.post(
            "/api/v1/returns",
            json={
                "customer_type": "hco",
                "customer_id": str(hco1.id),
                "reason": "Wrong Product",
                "lines": [{"product_id": str(p_sold.id), "batch_id": str(b1.id), "requested_package_quantity": "10"}],
            },
        )
        assert hco_ret.status_code == 201, hco_ret.text
        hco_ret_id = hco_ret.json()["id"]

        # Rejecting releases the 10 boxes back to 15
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        rej = client.post(f"/api/v1/returns/{hco_ret_id}/reject", json={"rejection_reason": "Not approved"})
        assert rej.status_code == 200, rej.text
        hco_prods = client.get(f"/api/v1/returns/eligible-products?customer_type=hco&customer_id={hco1.id}").json()["items"]
        assert Decimal(str(hco_prods[0]["remaining_package_quantity"])) == Decimal("15.0000")
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_standalone_concurrent_requests_prevent_double_reservation():
    from app.schemas.returns import ReturnRequestCreate, ReturnRequestLineCreate
    from app.services.return_service import ReturnService

    db = SessionLocal()
    try:
        rep = _mk_user(db, "rep")
        dist = Distributor(name=f"Conc Dist {uuid.uuid4().hex[:6]}", code=f"CD-{uuid.uuid4().hex[:6]}", is_active=True)
        prod = Product(name=f"Conc Prod {uuid.uuid4().hex[:6]}", code=f"CP-{uuid.uuid4().hex[:6]}", is_active=True)
        db.add_all([dist, prod])
        db.flush()
        inv = _mk_inv(db, rep, distributor_id=dist.id, status="issued")
        _mk_inv_line(db, inv, prod, "10", None)
        db.commit()

        rep_auth = _auth(rep)

        def _submit_worker(_idx: int):
            s = SessionLocal()
            try:
                u = s.query(User).filter(User.id == rep_auth.id).first()
                payload = ReturnRequestCreate(
                    customer_type="distributor",
                    customer_id=dist.id,
                    reason="Concurrent test",
                    lines=[ReturnRequestLineCreate(product_id=prod.id, requested_package_quantity=Decimal("8"))],
                )
                ReturnService.create_return_request(s, payload, u)
                return "ok"
            except Exception as exc:
                return f"err:{getattr(exc, 'status_code', type(exc).__name__)}"
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(_submit_worker, [1, 2]))

        assert sorted(results) == ["err:400", "ok"], f"Expected 1 ok and 1 400, got {results}"
    finally:
        db.close()


def test_approved_return_does_not_double_subtract_and_pending_cn_reserves_qty():
    from app.models.warehouse import Warehouse

    db = SessionLocal()
    try:
        admin = _mk_user(db, "admin")
        bum = _mk_user(db, "business_unit_manager", bu="BU-NODBL")
        rep = _mk_user(db, "rep", bu="BU-NODBL")
        dist = Distributor(name=f"NoDbl Dist {uuid.uuid4().hex[:6]}", code=f"ND-{uuid.uuid4().hex[:6]}", is_active=True)
        prod = Product(name=f"NoDbl Prod {uuid.uuid4().hex[:6]}", code=f"NP-{uuid.uuid4().hex[:6]}", is_active=True)
        wh = Warehouse(name=f"NoDbl WH {uuid.uuid4().hex[:6]}", code=f"NW-{uuid.uuid4().hex[:6]}", is_active=True)
        db.add_all([dist, prod, wh])
        db.flush()

        inv = _mk_inv(db, rep, distributor_id=dist.id, status="issued")
        inv_line = _mk_inv_line(db, inv, prod, "10", None)
        db.commit()

        client = TestClient(app)

        # 1. Rep creates physical return for 4 -> remaining returnable is 6
        app.dependency_overrides[get_current_user] = lambda: _auth(rep)
        r1 = client.post(
            "/api/v1/returns",
            json={
                "customer_type": "distributor",
                "customer_id": str(dist.id),
                "reason": "Damaged",
                "lines": [{"product_id": str(prod.id), "requested_package_quantity": "4"}],
            },
        )
        assert r1.status_code == 201, r1.text
        ret_id = r1.json()["id"]

        prods = client.get(f"/api/v1/returns/eligible-products?customer_type=distributor&customer_id={dist.id}").json()["items"]
        assert Decimal(str(prods[0]["remaining_package_quantity"])) == Decimal("6.0000")

        # 2. Admin receives & approves credit for 4 -> remaining must STILL be 6 (not 2!)
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        recv = client.post(
            f"/api/v1/returns/{ret_id}/receive",
            json={
                "warehouse_id": str(wh.id),
                "lines": [{"return_request_line_id": r1.json()["lines"][0]["id"], "received_package_quantity": "4"}],
            },
        )
        assert recv.status_code == 200, recv.text
        cred = client.post(f"/api/v1/returns/{ret_id}/approve-credit", json={})
        assert cred.status_code == 200, cred.text
        assert cred.json()["status"] == "approved"

        prods_after_approve = client.get(
            f"/api/v1/returns/eligible-products?customer_type=distributor&customer_id={dist.id}"
        ).json()["items"]
        assert Decimal(str(prods_after_approve[0]["remaining_package_quantity"])) == Decimal("6.0000")

        # 3. BUM creates pending standalone Credit Note for 2 -> remaining becomes 4
        app.dependency_overrides[get_current_user] = lambda: _auth(bum)
        cn_res = client.post(
            "/api/v1/invoices/credit-notes",
            json={
                "invoice_id": str(inv.id),
                "reason": "Commercial adjustment",
                "lines": [{"invoice_line_id": str(inv_line.id), "credited_package_quantity": "2"}],
            },
        )
        assert cn_res.status_code == 201, cn_res.text
        cn_id = cn_res.json()["id"]

        prods_with_pending_cn = client.get(
            f"/api/v1/returns/eligible-products?customer_type=distributor&customer_id={dist.id}"
        ).json()["items"]
        assert Decimal(str(prods_with_pending_cn[0]["remaining_package_quantity"])) == Decimal("4.0000")

        # 4. Admin rejects pending CN -> remaining returns to 6
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        rej_cn = client.post(
            f"/api/v1/invoices/credit-notes/{cn_id}/reject",
            json={"rejection_reason": "Duplicate"},
        )
        assert rej_cn.status_code == 200, rej_cn.text
        prods_after_rej = client.get(
            f"/api/v1/returns/eligible-products?customer_type=distributor&customer_id={dist.id}"
        ).json()["items"]
        assert Decimal(str(prods_after_rej[0]["remaining_package_quantity"])) == Decimal("6.0000")
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_multi_invoice_return_scoping_and_all_roles_rbac():
    db = SessionLocal()
    try:
        admin = _mk_user(db, "admin")
        bum = _mk_user(db, "business_unit_manager", bu="BU-RBAC")
        flm = _mk_user(db, "first_line_manager")
        rep = _mk_user(db, "rep", manager_id=flm.id, bu="BU-RBAC")
        mkt = _mk_user(db, "marketing_manager")  # region=None

        dist = Distributor(name=f"RBAC Dist {uuid.uuid4().hex[:6]}", code=f"RD-{uuid.uuid4().hex[:6]}", is_active=True)
        hco = HCO(name=f"RBAC Clinic {uuid.uuid4().hex[:6]}", assigned_rep_id=rep.id, is_active=True)
        prod = Product(name=f"RBAC Prod {uuid.uuid4().hex[:6]}", code=f"RP-{uuid.uuid4().hex[:6]}", is_active=True)
        db.add_all([dist, hco, prod])
        db.flush()

        inv1 = _mk_inv(db, rep, distributor_id=dist.id, status="issued", issue_date=date.today() - timedelta(days=2))
        _mk_inv_line(db, inv1, prod, "5", None)
        inv2 = _mk_inv(db, rep, distributor_id=dist.id, status="issued", issue_date=date.today() - timedelta(days=1))
        _mk_inv_line(db, inv2, prod, "5", None)
        inv_hco = _mk_inv(db, rep, hco_id=hco.id, status="issued")
        _mk_inv_line(db, inv_hco, prod, "5", None)
        db.commit()

        client = TestClient(app)

        # Admin creates multi-invoice standalone return (invoice_id=None) on rep's distributor
        app.dependency_overrides[get_current_user] = lambda: _auth(admin)
        ret_res = client.post(
            "/api/v1/returns",
            json={
                "customer_type": "distributor",
                "customer_id": str(dist.id),
                "reason": "Multi-invoice audit",
                "lines": [{"product_id": str(prod.id), "requested_package_quantity": "8"}],
            },
        )
        assert ret_res.status_code == 201, ret_res.text
        ret_id = ret_res.json()["id"]
        assert ret_res.json()["invoice_id"] is None

        # Rep, FLM, BUM can all see the multi-invoice return in list, detail, summary, and search by invoice2
        for role_user in (rep, flm, bum):
            auth_u = _auth(role_user)
            app.dependency_overrides[get_current_user] = lambda a=auth_u: a
            list_res = client.get(f"/api/v1/returns?search={inv2.invoice_number}")
            assert list_res.status_code == 200
            assert any(r["id"] == ret_id for r in list_res.json()["items"])
            assert client.get(f"/api/v1/returns/{ret_id}").status_code == 200
            assert client.get("/api/v1/returns/summary").status_code == 200
            # Non-admin blocked from admin-only endpoints
            assert client.post(f"/api/v1/returns/{ret_id}/approve-credit", json={}).status_code == 403
            assert client.post(f"/api/v1/returns/{ret_id}/reject", json={"rejection_reason": "No"}).status_code == 403

        # Marketing manager explicitly blocked (403) across Returns & Credit Notes endpoints
        app.dependency_overrides[get_current_user] = lambda: _auth(mkt)
        assert client.get("/api/v1/returns").status_code == 403
        assert client.get(f"/api/v1/returns/{ret_id}").status_code == 403
        assert client.get("/api/v1/returns/summary").status_code == 403
        assert client.get("/api/v1/returns/expired-count").status_code == 403
        assert client.get("/api/v1/invoices/credit-notes").status_code == 403
        assert client.get("/api/v1/invoices/credit-notes/summary").status_code == 403
        assert client.post(
            "/api/v1/invoices/credit-notes",
            json={
                "invoice_id": str(inv1.id),
                "reason": "Blocked",
                "lines": [{"invoice_line_id": str(inv1.lines[0].id), "credited_package_quantity": "1"}],
            },
        ).status_code == 403
    finally:
        app.dependency_overrides.clear()
        db.close()
