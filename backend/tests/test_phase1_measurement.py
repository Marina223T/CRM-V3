import logging
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.config import Settings, settings
from app.main import app
from app.services.ocr_engine import OCREngine
from app.services.ocr_patches import OCR_CACHE, cache_key


def _make_settings(**overrides):
    base = {
        "OCR_ENGINE": "paddle",
        "OCR_LANGUAGES": "ar,en",
        "OCR_MAX_SIDE": 2400,
        "OCR_TABLE_PARSER": "legacy",
        "OCR_PDF_DPI": 220,
        "OCR_PDF_MAX_PAGES": 20,
        "OCR_REVIEW_CONFIDENCE_THRESHOLD": 70.0,
        "OCR_CRITICAL_FIELD_CONF_THRESHOLD": 80.0,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def test_cache_key_varies_with_all_dimensions():
    b = b"sample-invoice-bytes"
    k_base = cache_key(b, "paddle", settings_obj=_make_settings(), code_version="v1")
    k_eng = cache_key(b, "local", settings_obj=_make_settings(OCR_ENGINE="local"), code_version="v1")
    k_side = cache_key(b, "paddle", settings_obj=_make_settings(OCR_MAX_SIDE=1600), code_version="v1")
    k_parser = cache_key(b, "paddle", settings_obj=_make_settings(OCR_TABLE_PARSER="new"), code_version="v1")
    k_code = cache_key(b, "paddle", settings_obj=_make_settings(), code_version="v2")
    k_dpi = cache_key(b, "paddle", settings_obj=_make_settings(OCR_PDF_DPI=300), code_version="v1")
    assert len({k_base, k_eng, k_side, k_parser, k_code, k_dpi}) == 6


def test_cache_clear_cli_and_admin_endpoint():
    OCR_CACHE.put("k1", "v1")
    assert OCREngine.clear_cache() >= 1
    assert len(OCR_CACHE) == 0

    OCR_CACHE.put("k2", "v2")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="1", role="rep")
    try:
        client = TestClient(app)
        r_forbid = client.post("/api/v1/ocr/cache/clear")
        assert r_forbid.status_code == 403

        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="1", role="admin")
        r_ok = client.post("/api/v1/ocr/cache/clear")
        assert r_ok.status_code == 200
        assert r_ok.json()["entries_cleared"] >= 1
        assert len(OCR_CACHE) == 0
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_invoice_ocr_rejected_when_external_disabled():
    with pytest.raises(ValueError, match="OCR_EXTERNAL_ENABLED=true"):
        Settings(
            DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/navigen_test_db",
            OCR_ENGINE="invoice_ocr",
            OCR_EXTERNAL_ENABLED=False,
        )


def test_startup_selftest_real_engine_and_health_red_on_drop(monkeypatch, caplog):
    monkeypatch.setattr(settings, "OCR_ENGINE", "local")
    res = OCREngine.run_startup_selftest()
    assert res["ok"] is True
    assert res["status"] == "healthy"
    assert res["engine_used"] == "easyocr"
    assert res["latency_ms"] > 0

    # Simulate accuracy drop -> health turns red and logs WARNING
    bad_parsed = SimpleNamespace(
        order_number="WRONG",
        invoice_number="WRONG",
        total_amount=None,
        lines=[],
        engine_used="easyocr",
        extra_fields={},
    )
    with caplog.at_level(logging.WARNING, logger="navigen.ocr_engine"):
        with patch.object(OCREngine, "extract_document", return_value=bad_parsed):
            bad_res = OCREngine.run_startup_selftest()
    assert bad_res["ok"] is False
    assert bad_res["status"] == "unhealthy"
    assert any("OCR_SELFTEST_FAILED" in r.getMessage() for r in caplog.records)

    client = TestClient(app)
    hr = client.get("/api/v1/health")
    assert hr.status_code == 200
    assert hr.json()["status"] == "unhealthy"
    assert hr.json()["ocr"] == "unhealthy"

    # Restore healthy state for subsequent tests using a passing extraction
    good_parsed = SimpleNamespace(
        order_number="99101",
        invoice_number="99101",
        total_amount="250.00",
        lines=[SimpleNamespace(quantity="10", unit_price="25.00", line_total="250.00")],
        engine_used="easyocr",
        extra_fields={},
    )
    with patch.object(OCREngine, "extract_document", return_value=good_parsed):
        res2 = OCREngine.run_startup_selftest()
    assert res2["ok"] is True
