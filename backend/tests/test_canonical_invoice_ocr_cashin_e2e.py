"""
Unified Canonical Invoice Schema, OCR Alignment & Cash-In Integration E2E Tests
Runs exclusively against isolated `navigen_test_db` (never touches `navigen_db`).
"""

import glob
import io
import os
import unittest
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import text

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.rate_limiter import limiter
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.cash_in import CashReceipt, CashReceiptAllocation
from app.models.invoice import Invoice, InvoiceLine
from app.models.inventory import Batch, StockBalance
from app.models.product import Product
from app.models.warehouse import Warehouse, WarehouseUserAssignment
from app.models.ocr_document import InvoiceDocument, InvoiceDocumentLine, InvoiceDocumentReviewLog
from app.models.sell_in import SellInOrder
from app.models.sell_out import Distributor, DistributorWarehouse
from app.models.user import User
from app.services.cash_in_service import CashInService
from app.services.document_intake_service import DocumentIntakeService
from app.services.document_validation_service import DocumentValidationService
from app.services.invoice_service import InvoiceService
from app.services.ocr_engine import OCREngine
from app.services.report_service import get_financial_report
from app.schemas.report import ReportFilterParams


def _render_english_canonical_png(order_num: str, customer: str, amt: str) -> bytes:
    img = Image.new("RGB", (1100, 620), "white")
    draw = ImageDraw.Draw(img)
    lines = [
        "Navigen Pharm Official Tax Invoice",
        f"Invoice No: {order_num}",
        "Supply Date: 2026-11-18",
        "Employee: Karina Salah",
        "WhatsApp: 01099887766",
        f"Customer: {customer}",
        "Item Description          Qty    Price     Discount    Total",
        f"Bevato 30 Tablets         10     {amt}    0.00        {amt}",
        f"Previous Balance: 1000.00",
        f"Current Balance: 6000.00",
        f"Grand Total: {amt}",
    ]
    y = 24
    for ln in lines:
        draw.text((30, y), ln, fill="black")
        y += 42
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TestCanonicalInvoiceOcrCashInE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_rate_limit = settings.RATE_LIMIT_ENABLED
        settings.RATE_LIMIT_ENABLED = False
        limiter.reset()
        cls.db = SessionLocal()
        db_name = cls.db.execute(text("SELECT current_database()")).scalar()
        assert db_name == "navigen_test_db", f"Refusing write test outside navigen_test_db (got {db_name})"

        cls.uid = uuid.uuid4().hex[:6]

        cls.admin = cls._ensure_user(f"canon_admin_{cls.uid}@navigen.com", "admin", f"Canon Admin {cls.uid}", "BU-Canon")
        cls.bum = cls._ensure_user(f"canon_bum_{cls.uid}@navigen.com", "business_unit_manager", f"Canon BUM {cls.uid}", "BU-Canon")
        cls.rep = cls._ensure_user(f"canon_rep_{cls.uid}@navigen.com", "rep", f"Karina Salah {cls.uid}", "BU-Canon", manager_id=cls.bum.id)

        cls.dist = Distributor(
            code=f"DIST-CANON-{cls.uid}",
            name=f"Al Andalus Medical {cls.uid}",
            name_ar=f"شركة الأندلس للأدوية {cls.uid}",
            is_active=True,
        )
        cls.db.add(cls.dist)
        cls.db.flush()

        cls.warehouse = DistributorWarehouse(
            distributor_id=cls.dist.id,
            code=f"WH-CANON-{cls.uid}",
            name=f"Al Andalus Warehouse {cls.uid}",
            name_ar=f"مخزن الأندلس {cls.uid}",
            is_active=True,
        )
        cls.db.add(cls.warehouse)

        cls.dist_other = Distributor(
            code=f"DIST-OTH-{cls.uid}",
            name=f"Other Pharma Co {cls.uid}",
            name_ar=f"شركة أخرى {cls.uid}",
            is_active=True,
        )
        cls.db.add(cls.dist_other)
        cls.src_wh = Warehouse(
            code=f"SRC-WH-{cls.uid}",
            name=f"Canon Source Warehouse {cls.uid}",
            warehouse_type="main",
            is_active=True,
        )
        cls.db.add(cls.src_wh)
        cls.db.flush()
        cls.db.add(WarehouseUserAssignment(
            warehouse_id=cls.src_wh.id,
            user_id=cls.bum.id,
            role_in_warehouse="operator",
        ))
        cls.db.add(WarehouseUserAssignment(
            warehouse_id=cls.src_wh.id,
            user_id=cls.admin.id,
            role_in_warehouse="manager",
        ))
        cls.product = Product(
            name=f"Bevato 30 Tablets {cls.uid}",
            code=f"BEV-{cls.uid}",
            current_price=Decimal("500.00"),
            is_active=True,
        )
        cls.db.add(cls.product)
        cls.db.flush()
        cls.batch = Batch(
            product_id=cls.product.id,
            batch_number="2602",
            expiry_date=date(2028, 9, 1),
            status="healthy",
        )
        cls.db.add(cls.batch)
        cls.db.flush()
        cls.db.add(StockBalance(
            warehouse_id=cls.src_wh.id,
            product_id=cls.product.id,
            batch_id=cls.batch.id,
            quantity=Decimal("100.0000"),
            reserved_quantity=Decimal("0.0000"),
        ))
        cls.db.commit()
        cls.db.refresh(cls.dist)
        cls.db.refresh(cls.warehouse)
        cls.db.refresh(cls.dist_other)

        cls.client = TestClient(app, raise_server_exceptions=False)

    @classmethod
    def _ensure_user(cls, email: str, role: str, full_name: str, bu: str, manager_id=None) -> User:
        existing = cls.db.query(User).filter(User.email == email).first()
        if existing:
            return existing
        u = User(
            email=email,
            full_name=full_name,
            role=role,
            region="Cairo",
            manager_id=manager_id,
            password_hash=hash_password("Pass123!"),
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
            registration_source="admin_invitation",
            invitation_accepted_at=datetime.now(timezone.utc),
        )
        cls.db.add(u)
        cls.db.commit()
        cls.db.refresh(u)
        return u

    @classmethod
    def tearDownClass(cls):
        settings.RATE_LIMIT_ENABLED = getattr(cls, "_orig_rate_limit", True)
        cls.db.close()

    def test_01_alembic_head_and_historical_sellin_invoice_compatibility(self):
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        rev = self.db.execute(text("SELECT version_num FROM alembic_version")).scalar()
        head_rev = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
        self.assertEqual(rev, head_rev)

        # Verify historical SellInOrder-backed invoices remain readable & backfilled cleanly
        hist = self.db.query(Invoice).filter(Invoice.order_id.isnot(None)).first()
        if hist:
            self.assertIsNotNone(hist.order_number)
            self.assertEqual(hist.supplier_name, "Navigen Pharm")
            enriched = InvoiceService._enrich_invoice(hist)
            self.assertEqual(enriched["order_number"], hist.order_number)
            self.assertEqual(enriched["supplier_name"], "Navigen Pharm")

    def test_02_supplied_real_arabic_invoices_local_ocr_regression(self):
        files = sorted(glob.glob(os.path.join("uploads", "invoices", "**", "*10.20*.jpeg"), recursive=True))
        if not files:
            files = sorted(glob.glob(os.path.join("backend", "uploads", "invoices", "**", "*10.20*.jpeg"), recursive=True))
        self.assertTrue(len(files) >= 2, f"Expected supplied 10.20 images, found: {files}")

        inv_file = next((p for p in files if "10.20.06" in os.path.basename(p)), None)
        if inv_file is None:
            self.fail(
                "Local fixture required: no image matching '10.20.06' found under backend/uploads/invoices "
                f"(found: {[os.path.basename(p) for p in files]})."
            )
        po_file = next(p for p in files if "10.20.05" in os.path.basename(p))

        # 1. Commercial invoice image (28731)
        with open(inv_file, "rb") as f:
            res_inv = OCREngine.extract_document(f.read(), "image/jpeg", os.path.basename(inv_file))

        self.assertEqual(res_inv.supplier_name, "Navigen Pharm")
        self.assertEqual(res_inv.order_number, "28731")
        self.assertNotEqual(res_inv.order_number, "7782")
        self.assertEqual(res_inv.extra_fields.get("supplier_code"), "7782")
        self.assertEqual(res_inv.supply_date, date(2026, 11, 8))
        self.assertIsNotNone(res_inv.employee_name)
        self.assertNotIn("04:24", res_inv.employee_name or "")
        self.assertIsNotNone(res_inv.customer_name)
        self.assertEqual(res_inv.total_amount, Decimal("10800.00"))
        self.assertEqual(res_inv.previous_account_balance, Decimal("25972.75"))
        self.assertEqual(res_inv.current_account_balance, Decimal("46773.75"))
        self.assertEqual(len(res_inv.lines), 1)
        ln = res_inv.lines[0]
        self.assertEqual(ln.quantity, Decimal("40"))
        self.assertEqual(ln.unit_price, Decimal("360.00"))
        self.assertEqual(ln.discount_value, Decimal("25.00"))
        self.assertEqual(ln.discount_type, "percentage")
        self.assertEqual(ln.line_total, Decimal("10800.00"))
        self.assertEqual(ln.expiry_date, date(2028, 9, 1))
        self.assertIsNotNone(ln.location)
        self.assertNotEqual(ln.batch_number, ln.location)

        # 2. Purchase order image (14294) — produces distinct extracted result
        with open(po_file, "rb") as f:
            res_po = OCREngine.extract_document(f.read(), "image/jpeg", os.path.basename(po_file))

        self.assertEqual(res_po.supplier_name, "Navigen Pharm")
        self.assertEqual(res_po.order_number, "14294")
        self.assertEqual(res_po.supply_date, date(2026, 11, 8))
        self.assertEqual(res_po.whatsapp, "01221895965")
        self.assertIn("الاندلس", res_po.customer_name or "")
        self.assertEqual(res_po.total_amount, Decimal("8100.00"))
        self.assertEqual(len(res_po.lines), 1)
        self.assertEqual(res_po.lines[0].quantity, Decimal("30"))
        self.assertEqual(res_po.lines[0].unit_price, Decimal("360.000"))
        self.assertEqual(res_po.lines[0].discount_type, "percentage")
        self.assertEqual(res_po.lines[0].discount_value, Decimal("25.00"))
        self.assertEqual(res_po.lines[0].line_total, Decimal("8100.000"))

    def test_03_unresolved_customer_blocks_approval_and_warehouse_matches_parent_dist(self):
        # Matching against DistributorWarehouse sets both warehouse_id and distributor_id
        doc_wh = InvoiceDocument(
            document_number=f"DOC-WH-{uuid.uuid4().hex[:6]}",
            file_path="/tmp/wh.jpg",
            original_filename="wh.jpg",
            file_size_bytes=120,
            file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            mime_type="image/jpeg",
            source="website",
            status="needs_review",
            order_number=f"ORD-{self.uid}-1",
            customer_name=f"مخزن الأندلس {self.uid}",
            buyer_name=f"مخزن الأندلس {self.uid}",
            total_amount=Decimal("2000.00"),
            submitted_by_id=self.rep.id,
        )
        DocumentValidationService._match_customer_account(self.db, doc_wh)
        self.assertEqual(doc_wh.distributor_warehouse_id, self.warehouse.id)
        self.assertEqual(doc_wh.distributor_id, self.dist.id)

        # Unresolved customer cannot be approved
        doc_unres = InvoiceDocument(
            document_number=f"DOC-UNRES-{uuid.uuid4().hex[:6]}",
            file_path="/tmp/unres.jpg",
            original_filename="unres.jpg",
            file_size_bytes=120,
            file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            mime_type="image/jpeg",
            source="website",
            status="needs_review",
            direction="sale",
            order_number=f"ORD-{self.uid}-2",
            supplier_id="NAVIGEN_PHARM",
            supplier_name="Navigen Pharm",
            supply_date=date(2026, 11, 10),
            customer_name="Nonexistent Buyer Co XYZ",
            distributor_id=None,
            total_amount=Decimal("500.00"),
            submitted_by_id=self.rep.id,
        )
        self.db.add(doc_unres)
        self.db.commit()

        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as cm:
            DocumentIntakeService.review_document(self.db, doc_unres.id, "approve", self.admin)
        self.assertEqual(cm.exception.status_code, 400)
        self.assertIn("customer", cm.exception.detail.lower())

    def test_04_full_e2e_ocr_review_draft_issue_and_cash_in_lifecycle(self):
        app.dependency_overrides[get_current_user] = lambda: self.bum
        try:
            order_num = f"28731-{self.uid}"
            png_bytes = _render_english_canonical_png(order_num, f"Al Andalus Medical {self.uid}", "500.00")

            invs_before = self.db.query(Invoice).count()
            crs_before = self.db.query(CashReceipt).count()

            # 1. Upload & local OCR (No Due Date, fixed Navigen Pharm, no CashReceipts or Invoices yet)
            r_up = self.client.post(
                "/api/v1/ocr/upload?auto_process=true",
                files={"file": (f"e2e_{self.uid}.png", png_bytes, "image/png")},
            )
            self.assertEqual(r_up.status_code, 201, r_up.text)
            doc_id = r_up.json()["id"]
            self.assertEqual(r_up.json()["supplier_name"], "Navigen Pharm")
            self.assertIsNone(r_up.json()["extracted_due_date"])
            self.assertEqual(self.db.query(Invoice).count(), invs_before)
            self.assertEqual(self.db.query(CashReceipt).count(), crs_before)

            # Verify lookup endpoints work for BUM (non-admin)
            r_emps = self.client.get("/api/v1/ocr/employees")
            self.assertEqual(r_emps.status_code, 200)
            self.assertTrue(any(e["id"] == str(self.rep.id) for e in r_emps.json()))

            r_custs = self.client.get("/api/v1/ocr/customers")
            self.assertEqual(r_custs.status_code, 200)
            self.assertTrue(any(d["id"] == str(self.dist.id) for d in r_custs.json()["distributors"]))

            # Poll / fetch completed document after background OCR completes
            r_doc = self.client.get(f"/api/v1/ocr/documents/{doc_id}")
            self.assertEqual(r_doc.status_code, 200, r_doc.text)
            doc_lines = r_doc.json()["lines"]
            line_id = doc_lines[0]["id"] if doc_lines else None
            extra_deletes = [{"id": ln["id"], "_delete": True} for ln in doc_lines[1:]]

            # 2. Save reviewed corrections (Canonical Main fields, 7-col Line Items, Account Balances)
            r_corr = self.client.post(
                f"/api/v1/ocr/documents/{doc_id}/review",
                json={
                    "action": "correct",
                    "updates": {
                        "order_number": order_num,
                        "supply_date": "2026-11-18",
                        "employee_id": str(self.rep.id),
                        "whatsapp": "01099887766",
                        "distributor_id": str(self.dist.id),
                        "previous_account_balance": "1000.00",
                        "current_account_balance": "6000.00",
                        "subtotal": "5000.00",
                        "discount_total": "0.00",
                        "direction": "sale",
                        "source_warehouse_id": str(self.src_wh.id),
                        "tax_amount": "0.00",
                        "total_amount": "5000.00",
                        "lines": [
                            {
                                **({"id": line_id} if line_id else {}),
                                "matched_product_id": str(self.product.id),
                                "product_name": "Bevato 30 Tablets",
                                "quantity": 10,
                                "unit_price": 500,
                                "discount_value": 0,
                                "discount_type": "none",
                                "line_total": 5000,
                                "batch_number": "2602",
                                "expiry_date": "2028-09-01",
                                "location": "D-34-3",
                            },
                            *extra_deletes,
                        ],
                    },
                },
            )
            self.assertEqual(r_corr.status_code, 200, r_corr.text)
            self.assertEqual(r_corr.json()["order_number"], order_num)
            self.assertEqual(Decimal(str(r_corr.json()["previous_account_balance"])), Decimal("1000.00"))
            self.assertEqual(Decimal(str(r_corr.json()["current_account_balance"])), Decimal("6000.00"))

            # 3. Approve explicitly as Admin -> sale document posts & issues Invoice immediately (still 0 cash receipts!)
            app.dependency_overrides[get_current_user] = lambda: self.admin
            r_app = self.client.post(f"/api/v1/ocr/documents/{doc_id}/review", json={"action": "approve"})
            self.assertEqual(r_app.status_code, 200, r_app.text)
            self.assertEqual(r_app.json()["status"], "approved")
            self.assertEqual(self.db.query(Invoice).count(), invs_before + 1)
            self.assertEqual(self.db.query(CashReceipt).count(), crs_before)

            # Duplicate approve rejected cleanly
            r_dup_app = self.client.post(f"/api/v1/ocr/documents/{doc_id}/review", json={"action": "approve"})
            self.assertEqual(r_dup_app.status_code, 409)
            app.dependency_overrides[get_current_user] = lambda: self.bum

            # 4. Duplicate draft conversion rejected since approval already posted the invoice
            draft_inv_id = r_app.json().get("posted_invoice_id")
            if not draft_inv_id:
                inv_row = self.db.query(Invoice).order_by(Invoice.created_at.desc()).first()
                draft_inv_id = str(inv_row.id)
            r_dup_conv = self.client.post(
                f"/api/v1/ocr/documents/{doc_id}/create-draft-invoice",
                json={"distributor_id": str(self.dist.id), "order_id": None},
            )
            self.assertEqual(r_dup_conv.status_code, 400)

            # 5. Verify posted invoice is issued -> now owes 5000.00 EGP in Cash-In!
            r_iss = self.client.get(f"/api/v1/invoices/{draft_inv_id}")
            self.assertEqual(r_iss.status_code, 200, r_iss.text)
            self.assertEqual(r_iss.json()["status"], "issued")
            self.assertEqual(r_iss.json()["order_number"], order_num)
            self.assertIsNone(r_iss.json()["due_date"])
            self.assertEqual(r_iss.json()["supplier_name"], "Navigen Pharm")
            self.assertEqual(r_iss.json()["lines"][0]["batch_number"], "2602")
            self.assertEqual(r_iss.json()["lines"][0]["location"], "D-34-3")

            ar_unpaid = CashInService.get_distributor_ar_summary(self.db, self.bum)
            dist_ar_unpaid = next(x for x in ar_unpaid["items"] if str(x["distributor_id"]) == str(self.dist.id))
            self.assertEqual(dist_ar_unpaid["outstanding"], Decimal("5000.00"))

            # Verify Financial Report does NOT crash on due_date=None OCR invoices
            rep_res = get_financial_report(self.db, self.bum, ReportFilterParams())
            self.assertTrue(any(str(it.id) == draft_inv_id for it in rep_res.invoices))

            # 6. Partial Cash-In Payment (2000.00) -> partially_paid, remaining 3000.00
            r_pay1 = self.client.post(
                "/api/v1/cash-in",
                json={
                    "distributor_id": str(self.dist.id),
                    "receipt_date": "2026-11-20",
                    "amount": "2000.00",
                    "allocations": [{"invoice_id": draft_inv_id, "allocated_amount": "2000.00"}],
                    "notes": "Partial collection",
                },
            )
            self.assertEqual(r_pay1.status_code, 201, r_pay1.text)
            r_get1 = self.client.get(f"/api/v1/invoices/{draft_inv_id}").json()
            self.assertEqual(r_get1["status"], "partially_paid")
            self.assertEqual(Decimal(str(r_get1["remaining_receivable"])), Decimal("3000.00"))

            # Account balance fields remain independent of CashReceipt payment!
            self.assertEqual(Decimal(str(r_get1["previous_account_balance"])), Decimal("1000.00"))
            self.assertEqual(Decimal(str(r_get1["current_account_balance"])), Decimal("6000.00"))

            # 7. Customer mismatch blocked in Cash-In (BUM scope -> 403; Admin cross-distributor -> 400)
            r_mismatch_scope = self.client.post(
                "/api/v1/cash-in",
                json={
                    "distributor_id": str(self.dist_other.id),
                    "receipt_date": "2026-11-20",
                    "amount": "100.00",
                    "allocations": [{"invoice_id": draft_inv_id, "allocated_amount": "100.00"}],
                },
            )
            self.assertEqual(r_mismatch_scope.status_code, 403)

            app.dependency_overrides[get_current_user] = lambda: self.admin
            r_mismatch = self.client.post(
                "/api/v1/cash-in",
                json={
                    "distributor_id": str(self.dist_other.id),
                    "receipt_date": "2026-11-20",
                    "amount": "100.00",
                    "allocations": [{"invoice_id": draft_inv_id, "allocated_amount": "100.00"}],
                },
            )
            self.assertEqual(r_mismatch.status_code, 400, r_mismatch.text)
            self.assertIn("different distributor", r_mismatch.text.lower())
            app.dependency_overrides[get_current_user] = lambda: self.bum

            # 8. Second invoice + Multi-Invoice Cash-In Settlement
            inv2_num = f"28732-{self.uid}"
            inv2 = Invoice(
                invoice_number=inv2_num,
                order_number=inv2_num,
                supplier_id="NAVIGEN_PHARM",
                supplier_name="Navigen Pharm",
                supply_date=date(2026, 11, 21),
                issue_date=date(2026, 11, 21),
                distributor_id=self.dist.id,
                employee_id=self.rep.id,
                customer_name=self.dist.name,
                currency="EGP",
                status="issued",
                subtotal=Decimal("4000.00"),
                discount_amount=Decimal("0.00"),
                taxable_amount=Decimal("4000.00"),
                tax_amount=Decimal("0.00"),
                total_amount=Decimal("4000.00"),
                credited_amount=Decimal("0.00"),
                remaining_receivable=Decimal("4000.00"),
                created_by_id=self.bum.id,
                issued_by_id=self.bum.id,
                issued_at=datetime.now(timezone.utc),
            )
            self.db.add(inv2)
            self.db.commit()
            self.db.refresh(inv2)

            r_pay2 = self.client.post(
                "/api/v1/cash-in",
                json={
                    "distributor_id": str(self.dist.id),
                    "receipt_date": "2026-11-22",
                    "amount": "7000.00",
                    "allocations": [
                        {"invoice_id": draft_inv_id, "allocated_amount": "3000.00"},
                        {"invoice_id": str(inv2.id), "allocated_amount": "4000.00"},
                    ],
                    "notes": "Multi-invoice full settlement",
                },
            )
            self.assertEqual(r_pay2.status_code, 201, r_pay2.text)

            r_get_final1 = self.client.get(f"/api/v1/invoices/{draft_inv_id}").json()
            r_get_final2 = self.client.get(f"/api/v1/invoices/{inv2.id}").json()
            self.assertEqual(r_get_final1["status"], "fully_paid")
            self.assertEqual(Decimal(str(r_get_final1["remaining_receivable"])), Decimal("0.00"))
            self.assertEqual(r_get_final2["status"], "fully_paid")
            self.assertEqual(Decimal(str(r_get_final2["remaining_receivable"])), Decimal("0.00"))

            ar_after = CashInService.get_distributor_ar_summary(self.db, self.bum)
            dist_ar_after = next(x for x in ar_after["items"] if str(x["distributor_id"]) == str(self.dist.id))
            self.assertEqual(dist_ar_after["outstanding"], Decimal("0.00"))
        finally:
            app.dependency_overrides.pop(get_current_user, None)
