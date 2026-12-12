import logging

import pytest

from app.core.config import settings
from app.services.external_guard import ExternalAIDisabled, authorize_external_call


def test_blocked_when_global_flag_off(monkeypatch):
    monkeypatch.setattr(settings, "OCR_EXTERNAL_ENABLED", False)
    with pytest.raises(ExternalAIDisabled, match="OCR_EXTERNAL_ENABLED=false"):
        authorize_external_call("x", "p", 10, explicit_opt_in=True)


def test_blocked_without_per_request_opt_in(monkeypatch):
    monkeypatch.setattr(settings, "OCR_EXTERNAL_ENABLED", True)
    with pytest.raises(ExternalAIDisabled, match="opt-in"):
        authorize_external_call("x", "p", 10, explicit_opt_in=False)


def test_gemini_flag_required_when_requested(monkeypatch):
    monkeypatch.setattr(settings, "OCR_EXTERNAL_ENABLED", True)
    monkeypatch.setattr(settings, "GEMINI_ENABLED", False)
    with pytest.raises(ExternalAIDisabled, match="Gemini"):
        authorize_external_call("gemini", "p", 10, explicit_opt_in=True, requires_gemini_flag=True)


def test_allowed_call_logs_warning_without_content_or_secret(monkeypatch, caplog):
    monkeypatch.setattr(settings, "OCR_EXTERNAL_ENABLED", True)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "super-secret-key-xyz")
    with caplog.at_level(logging.WARNING, logger="navigen.external_ai"):
        authorize_external_call("gemini", "purpose", 1234, explicit_opt_in=True, document_ref="DOC-1")
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "EXTERNAL_AI_CALL" in text and "payload_bytes=1234" in text
    assert "super-secret-key-xyz" not in text


def test_defaults_are_off():
    from app.core.config import Settings

    assert Settings.model_fields["OCR_EXTERNAL_ENABLED"].default is False
    assert Settings.model_fields["GEMINI_ENABLED"].default is False
