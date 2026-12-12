"""
Primary real-supplier regression: invoice 28731 (Navigen -> Grand Hajar & Shorouk).

Runs the REAL image end to end through the same path the upload endpoint uses
(POST /api/v1/ocr/upload -> background OCR job -> GET /api/v1/ocr/documents/{id})
and asserts every field of tests/fixtures/real_invoice_28731.json.

Runs with the production OCR_ENGINE (the Settings default) and with the alternative engine.
Each run also writes a field diff table to ocr_evaluation/benchmark_results/.
"""

from __future__ import annotations

import copy
import json
import re
import unicodedata
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.user import User
from app.services.invoice_validator import apply_validation
from app.services.ocr_engine import OCREngine, normalize_text_numerals, parse_amount

FIXTURES = Path(__file__).parent / "fixtures"
GT = json.loads((FIXTURES / "real_invoice_28731.json").read_text(encoding="utf-8"))
IMAGE_BYTES = (FIXTURES / "real_invoice_28731.jpeg").read_bytes()
RESULTS_DIR = Path(__file__).resolve().parent.parent / "ocr_evaluation" / "benchmark_results"

PROD_ENGINE = settings.OCR_ENGINE
ALT_ENGINE = "local" if PROD_ENGINE == "paddle" else "paddle"
ENGINES = [pytest.param(PROD_ENGINE, id=f"prod-{PROD_ENGINE}"), pytest.param(ALT_ENGINE, id=f"alt-{ALT_ENGINE}")]


# ─── helpers ────────────────────────────────────────────────────────────────

def norm_ar(value: Any) -> str:
    """Arabic comparison form: NFKC, no diacritics/tatweel, alef/yaa/taa-marbuta unified, digits Western, 1 space."""
    s = unicodedata.normalize("NFKC", str(value or ""))
    s = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", s)
    s = s.translate({ord(c): "ا" for c in "أإآٱ"})
    s = s.replace("ى", "ي").replace("ة", "ه")
    s = normalize_text_numerals(s)
    return " ".join(s.split()).lower()


def _unique_image() -> bytes:
    # bytes after the JPEG EOI marker are ignored by decoders but give a fresh SHA-256 (duplicate-upload guard)
    return IMAGE_BYTES + b"\x00" + uuid.uuid4().bytes


def _admin(db) -> User:
    user = db.query(User).filter(User.role == "admin", User.is_active == True).first()  # noqa: E712
    if user:
        return user
    uid = uuid.uuid4().hex[:8]
    user = User(
        email=f"real28731_{uid}@navigen.com",
        password_hash=hash_password("TestPass123!"),
        full_name="Real Invoice Admin",
        role="admin",
        is_active=True,
        is_email_verified=True,
        approval_status="approved",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def upload_and_fetch(engine: str, extract_override=None) -> Dict[str, Any]:
    """Uploads the real image through the API and returns the InvoiceDocumentDetailResponse JSON."""
    db = SessionLocal()
    try:
        user = _admin(db)
        app.dependency_overrides[get_current_user] = lambda: user
        client = TestClient(app)
        old_engine = settings.OCR_ENGINE
        settings.OCR_ENGINE = engine
        try:
            ctx = patch.object(OCREngine, "extract_document", return_value=extract_override) if extract_override else None
            if ctx:
                ctx.start()
            try:
                r = client.post(
                    "/api/v1/ocr/upload?auto_process=true",
                    files={"file": ("real_invoice_28731.jpeg", _unique_image(), "image/jpeg")},
                )
            finally:
                if ctx:
                    ctx.stop()
            assert r.status_code == 201, r.text
            doc_id = r.json()["id"]
            r_get = client.get(f"/api/v1/ocr/documents/{doc_id}")
            assert r_get.status_code == 200, r_get.text
            return r_get.json()
        finally:
            settings.OCR_ENGINE = old_engine
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        db.close()


def _dec(v: Any):
    try:
        return Decimal(str(v))
    except Exception:
        return None


def _two_places(v: Any) -> bool:
    d = _dec(v)
    return d is not None and d == d.quantize(Decimal("0.01")) and d.as_tuple().exponent == -2


Row = Tuple[str, Any, Any, bool]


def build_rows(detail: Dict[str, Any]) -> List[Row]:
    h, ex = GT["header"], detail.get("extra_fields") or {}
    ln_gt = GT["lines"][0]
    lines = detail.get("lines") or []
    ln = lines[0] if lines else {}
    ln_ex = ln.get("extra_fields") or {}
    rows: List[Row] = []

    def exact(name: str, expected: Any, got: Any) -> None:
        rows.append((name, expected, got, str(got) == str(expected)))

    def arabic(name: str, expected: Any, got: Any) -> None:
        rows.append((name, expected, got, norm_ar(got) == norm_ar(expected)))

    def money(name: str, expected: Any, got: Any) -> None:
        ok = _dec(got) is not None and _dec(got) == _dec(expected) and _two_places(got)
        rows.append((name, expected, got, ok))

    def number(name: str, expected: Any, got: Any) -> None:
        rows.append((name, expected, got, _dec(got) is not None and _dec(got) == _dec(expected)))

    exact("invoice_number (order_number)", h["invoice_number"], detail.get("order_number"))
    arabic("supplier_name (extra.detected_seller_name)", h["supplier_name"], ex.get("detected_seller_name"))
    exact("supplier_id (system default)", "NAVIGEN_PHARM", detail.get("supplier_id"))
    exact("supplier_code (extra.supplier_code)", h["supplier_code"], ex.get("supplier_code"))
    arabic("employee_name", h["employee_name"], detail.get("employee_name"))
    exact("invoice_date (supply_date)", h["invoice_date"], detail.get("supply_date"))
    exact("print_date (extra.print_date)", h["print_date"], ex.get("print_date"))
    exact("print_time (extra.print_time)", h["print_time"], ex.get("print_time"))
    arabic("buyer_name (customer_name)", h["buyer_name"], detail.get("customer_name"))
    exact("currency", h["currency"], detail.get("currency"))
    money("total_amount", h["total_amount"], detail.get("total_amount"))
    money("tax_amount", h["tax_amount"], detail.get("tax_amount"))
    money("previous_account_balance", h["previous_account_balance"], detail.get("previous_account_balance"))
    arabic("previous_account_balance_side (extra)", h["previous_account_balance_side"], ex.get("previous_account_balance_side"))
    money("current_account_balance", h["current_account_balance"], detail.get("current_account_balance"))
    exact("line_count", 1, len(lines))
    arabic("line1.description", ln_gt["description"], ln.get("description"))
    arabic("line1.location", ln_gt["location"], ln.get("location"))
    number("line1.quantity", ln_gt["quantity"], ln.get("quantity"))
    exact("line1.batch_number", ln_gt["batch_number"], ln.get("batch_number"))
    exact("line1.expiry_date", ln_gt["expiry_date"], ln.get("expiry_date"))
    number("line1.unit_price", ln_gt["unit_price"], ln.get("unit_price"))
    number("line1.discount_percent", ln_gt["discount_percent"], ln.get("discount_percent"))
    exact("line1.discount_type", "percentage", ln.get("discount_type"))
    money("line1.line_total", ln_gt["line_total"] + ".00" if "." not in ln_gt["line_total"] else ln_gt["line_total"], ln.get("line_total"))
    exact("barcode == invoice_number (extra.barcode_value)", h["invoice_number"], ex.get("barcode_value"))
    exact("needs_review", False, ex.get("needs_review"))
    exact("totals_reconciled", True, ex.get("totals_reconciled"))
    exact("balance_reconciled", True, ex.get("balance_reconciled"))
    exact("validation_errors", [], detail.get("validation_errors"))
    return rows


def write_diff_md(engine: str, detail: Dict[str, Any], rows: List[Row]) -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ex = detail.get("extra_fields") or {}
    out = [
        f"# Real invoice 28731 - field diff (OCR_ENGINE={engine})",
        "",
        f"- status: `{detail.get('status')}`  overall_confidence: `{detail.get('overall_confidence')}`  pass: `{ex.get('ocr_pass')}`",
        f"- timings_ms: `{ex.get('timings_ms')}`",
        f"- validation_errors: `{detail.get('validation_errors')}`",
        f"- validation_warnings: `{detail.get('validation_warnings')}`",
        "",
        "| field | expected | got | result |",
        "|---|---|---|---|",
    ]
    for name, exp, got, ok in rows:
        out.append(f"| {name} | `{exp}` | `{got}` | {'PASS' if ok else '**FAIL**'} |")
    passed = sum(1 for r in rows if r[3])
    out.append("")
    out.append(f"**{passed}/{len(rows)} fields pass**")
    path = RESULTS_DIR / f"real_invoice_28731_{engine}.md"
    path.write_text("\n".join(out), encoding="utf-8")
    return path


# ─── amount parser (number_parsing_cases) ───────────────────────────────────

@pytest.mark.parametrize("raw,expected", GT["number_parsing_cases"])
def test_amount_parser_cases(raw: str, expected: str):
    assert parse_amount(raw) == Decimal(expected)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1,234", "1234"),
        ("12,50", "12.50"),
        ("1,234,567", "1234567"),
        ("1.234.567,89", "1234567.89"),
        ("٤٦,٧٧٣.٧٥", "46773.75"),
        ("46,773.75", "46773.75"),
        ("0,5", "0.5"),
    ],
)
def test_amount_parser_edge_cases(raw: str, expected: str):
    assert parse_amount(raw) == Decimal(expected)


# ─── end-to-end on the real image ───────────────────────────────────────────

@pytest.mark.parametrize("engine", ENGINES)
def test_real_invoice_28731_every_field(engine: str):
    detail = upload_and_fetch(engine)
    rows = build_rows(detail)
    write_diff_md(engine, detail, rows)
    failed = [f"{n}: expected {e!r} got {g!r}" for n, e, g, ok in rows if not ok]
    assert not failed, "Field mismatches (engine=%s):\n  " % engine + "\n  ".join(failed)


@pytest.mark.parametrize("engine", ENGINES)
def test_perturbed_total_goes_to_review(engine: str):
    """Real OCR result with the grand total perturbed to 10300 must be routed to manual review."""
    base = OCREngine.extract_document(_unique_image(), "image/jpeg", "real_invoice_28731.jpeg", bypass_cache=True) \
        if engine == settings.OCR_ENGINE else None
    old = settings.OCR_ENGINE
    settings.OCR_ENGINE = engine
    try:
        base = OCREngine.extract_document(_unique_image(), "image/jpeg", "real_invoice_28731.jpeg", bypass_cache=True)
    finally:
        settings.OCR_ENGINE = old
    perturbed = copy.deepcopy(base)
    perturbed.total_amount = Decimal("10300.00")
    apply_validation(perturbed, review_conf_threshold=settings.OCR_REVIEW_CONFIDENCE_THRESHOLD)
    assert perturbed.extra_fields["needs_review"] is True
    assert perturbed.validation_errors

    detail = upload_and_fetch(engine, extract_override=perturbed)
    assert detail["status"] == "needs_review"
    assert detail["extra_fields"]["needs_review"] is True
    assert detail["extra_fields"]["totals_reconciled"] is False
    assert detail["validation_errors"]
