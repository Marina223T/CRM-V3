from __future__ import annotations

import smtplib
import uuid
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.db.session import SessionLocal
from app.main import app
from app.models.audit_log import AuditLog
from app.models.user import User
from app.services.email_service import EmailDeliveryError, EmailService


def test_unread_count_requires_authentication():
    client = TestClient(app)
    res = client.get("/api/v1/notifications/unread-count")
    assert res.status_code == 401


def test_smtp_auth_error_not_masked_by_quit_disconnect(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_TLS", True)
    monkeypatch.setattr(settings, "SMTP_USER", "sender@example.test")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "super-secret-pw")

    class FakeSMTP:
        def __init__(self, host, port, timeout=15):
            self.esmtp_features = {"auth": "LOGIN PLAIN"}
            self.closed = False

        def ehlo(self):
            return 250, b"ok"

        def starttls(self, context=None):
            return 220, b"ready"

        def auth_plain(self):
            return b"plain"

        def auth(self, mech, authobject):
            raise smtplib.SMTPAuthenticationError(535, b"5.7.8 BadCredentials super-secret-pw")

        def quit(self):
            # Simulate server closing socket after 535, which previously masked auth errors
            raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")

        def close(self):
            self.closed = True

    with patch("smtplib.SMTP", FakeSMTP):
        with pytest.raises(EmailDeliveryError) as exc_info:
            EmailService._send_smtp("user@example.test", "Subj", "text", "<p>html</p>")

    msg = str(exc_info.value)
    assert "SMTP authentication failed (535)" in msg
    assert "super-secret-pw" not in msg


def test_smtp_success_and_register_flow(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_TLS", True)
    monkeypatch.setattr(settings, "SMTP_USER", "sender@example.test")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "test-app-pw")

    events: list[str] = []

    class FakeSuccessSMTP:
        def __init__(self, host, port, timeout=15):
            self.esmtp_features = {"auth": "LOGIN PLAIN"}
            events.append("init")

        def ehlo(self):
            events.append("ehlo")
            return 250, b"ok"

        def starttls(self, context=None):
            events.append("starttls")
            return 220, b"ready"

        def auth_plain(self):
            return b"plain"

        def auth(self, mech, authobject):
            events.append(f"auth:{mech}")
            return 235, b"2.7.0 Accepted"

        def send_message(self, msg):
            events.append(f"send:{msg['To']}")
            return {}

        def quit(self):
            events.append("quit")
            return 221, b"bye"

        def close(self):
            events.append("close")

    db = SessionLocal()
    email = f"smtp.test.{uuid.uuid4().hex[:8]}@example.com"
    try:
        client = TestClient(app)
        with patch("smtplib.SMTP", FakeSuccessSMTP):
            res = client.post(
                "/api/v1/auth/register",
                json={
                    "full_name": "SMTP Test User",
                    "email": email,
                    "password": "StrongPassword123!",
                    "phone": "+201000000001",
                },
            )
        assert res.status_code == 201, res.text
        assert res.json()["email"] == email
        assert events == ["init", "ehlo", "starttls", "ehlo", "auth:PLAIN", f"send:{email}", "quit"]
    finally:
        u = db.query(User).filter(User.email == email).first()
        if u:
            db.delete(u)
            db.commit()
        db.close()
