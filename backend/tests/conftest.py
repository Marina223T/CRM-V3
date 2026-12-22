import os
from pathlib import Path
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def _resolve_test_database_url() -> str:
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return explicit

    env_path = Path(__file__).resolve().parent.parent / ".env"
    base_url = os.environ.get("DATABASE_URL")
    if not base_url and env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("DATABASE_URL="):
                base_url = line.split("=", 1)[1].strip()
                break

    if not base_url:
        raise RuntimeError("TEST_DATABASE_URL or DATABASE_URL must be configured for pytest.")

    url = make_url(base_url).set(database="navigen_test_db")
    return url.render_as_string(hide_password=False)


_TEST_DB_URL = _resolve_test_database_url()
os.environ["DATABASE_URL"] = _TEST_DB_URL
os.environ["APP_ENV"] = "test"

# Verify isolation before any test module imports app.db.session
_verify_engine = create_engine(_TEST_DB_URL, pool_pre_ping=True)
try:
    with _verify_engine.connect() as conn:
        active_db = conn.execute(text("SELECT current_database()")).scalar()
        if active_db != "navigen_test_db":
            raise RuntimeError(f"Refusing to run pytest against '{active_db}'; expected 'navigen_test_db'.")
finally:
    _verify_engine.dispose()


def pytest_sessionstart(session):
    """Clean leftover transactional financial rows at session start so audit-invariants is deterministic."""
    eng = create_engine(_TEST_DB_URL, pool_pre_ping=True)
    try:
        with eng.begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE TABLE cash_receipt_allocations, cash_receipts, "
                    "credit_note_lines, credit_notes, return_request_lines, return_requests, "
                    "invoice_lines, invoices RESTART IDENTITY CASCADE"
                )
            )
    finally:
        eng.dispose()
