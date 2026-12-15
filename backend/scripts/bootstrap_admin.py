"""Idempotent bootstrap script to create the initial admin user on an empty database."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import User

ADMIN_EMAIL = "marinatarek560@gmail.com"
ADMIN_NAME = "marina"


def main() -> int:
    password = os.getenv("ADMIN_BOOTSTRAP_PASSWORD", "").strip()
    if not password:
        print("ADMIN_BOOTSTRAP_PASSWORD not set; skipping admin bootstrap.")
        return 0

    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == ADMIN_EMAIL).first()
        if existing:
            print(f"Admin user {ADMIN_EMAIL} already exists; skipping.")
            return 0

        admin = User(
            email=ADMIN_EMAIL,
            full_name=ADMIN_NAME,
            password_hash=hash_password(password),
            role="admin",
            is_active=True,
            is_email_verified=True,
            approval_status="approved",
        )
        db.add(admin)
        db.commit()
        print(f"Bootstrapped admin user: {ADMIN_EMAIL}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
