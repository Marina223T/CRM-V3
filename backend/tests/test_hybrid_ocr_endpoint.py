import uuid
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.config import settings
from app.main import app


def _mock_user(role: str = "admin"):
    u = MagicMock()
    u.id = uuid.uuid4()
    u.role = role
    u.business_unit = "BU-1"
    u.is_active = True
    return u


def test_reprocess_hybrid_requires_confirmation_and_rbac_and_flags():
    client = TestClient(app, raise_server_exceptions=False)
    doc_id = uuid.uuid4()

    # 1. Unauthorized role (rep) -> 403
    app.dependency_overrides[get_current_user] = lambda: _mock_user("rep")
    try:
        r = client.post(f"/api/v1/ocr/documents/{doc_id}/reprocess-hybrid", json={"confirm_external_ai": True})
        assert r.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    # 2. Missing confirm_external_ai -> 400
    app.dependency_overrides[get_current_user] = lambda: _mock_user("admin")
    try:
        r = client.post(f"/api/v1/ocr/documents/{doc_id}/reprocess-hybrid", json={"confirm_external_ai": False})
        assert r.status_code == 400
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    # 3. Disabled by default -> 403
    orig_ext, orig_gem = settings.OCR_EXTERNAL_ENABLED, settings.GEMINI_ENABLED
    settings.OCR_EXTERNAL_ENABLED = False
    settings.GEMINI_ENABLED = False
    app.dependency_overrides[get_current_user] = lambda: _mock_user("admin")
    try:
        r = client.post(f"/api/v1/ocr/documents/{doc_id}/reprocess-hybrid", json={"confirm_external_ai": True})
        assert r.status_code == 403
    finally:
        settings.OCR_EXTERNAL_ENABLED = orig_ext
        settings.GEMINI_ENABLED = orig_gem
        app.dependency_overrides.pop(get_current_user, None)
