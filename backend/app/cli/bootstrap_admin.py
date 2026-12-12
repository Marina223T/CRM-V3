import argparse
import sys
from sqlalchemy import text
from app.core.config import settings
from app.core.security import hash_password, validate_password_strength
from app.db.session import SessionLocal
from app.models.user import User
from app.models.user_permission import UserPermission
from app.services.audit_service import log_action


def bootstrap_first_admin(email: str, full_name: str, password: str, secret: str) -> None:
    # 1. Verify authorization secret
    expected_secret = settings.BOOTSTRAP_SECRET
    if not secret or secret != expected_secret:
        print("ERROR: Unauthorized bootstrap attempt. Invalid or missing secret.", file=sys.stderr)
        sys.exit(1)

    # 2. Validate password strength
    is_valid_pw, pw_err = validate_password_strength(password)
    if not is_valid_pw:
        print(f"ERROR: Invalid password. {pw_err}", file=sys.stderr)
        sys.exit(1)

    clean_email = email.strip().lower()

    # 3. Database transaction with concurrency lock
    db = SessionLocal()
    try:
        with db.begin():
            # Acquire exclusive transaction advisory lock (Last-Admin / Bootstrap lock key: 42424242)
            db.execute(text("SELECT pg_advisory_xact_lock(42424242)"))

            # Check if any active Admin already exists
            active_admin_count = db.execute(
                text(
                    "SELECT count(*) FROM users "
                    "WHERE role = 'admin' AND is_active = TRUE AND approval_status = 'approved'"
                )
            ).scalar()

            if active_admin_count and active_admin_count > 0:
                print("ERROR: An active Administrator account already exists in the system. Bootstrap refused.", file=sys.stderr)
                sys.exit(2)

            # Check if user with this email exists
            existing_user = db.query(User).filter_by(email=clean_email).first()
            if existing_user:
                print(f"ERROR: A user with email '{clean_email}' already exists.", file=sys.stderr)
                sys.exit(3)

            # Create fully approved, email-verified, active Admin
            admin_user = User(
                email=clean_email,
                full_name=full_name.strip(),
                password_hash=hash_password(password),
                role="admin",
                is_active=True,
                is_email_verified=True,
                approval_status="approved",
                registration_source="self_registration",
            )
            db.add(admin_user)
            db.flush()

            # Assign complete Admin permissions
            admin_permissions = UserPermission(
                user_id=admin_user.id,
                **UserPermission.get_defaults_for_role("admin"),
            )
            db.add(admin_permissions)
            db.flush()

            log_action(
                db=db,
                action="system_bootstrap_first_admin",
                actor_id=admin_user.id,
                target_type="User",
                target_id=str(admin_user.id),
                new_value={"email": clean_email, "role": "admin"},
            )

        print(f"SUCCESS: First Administrator account '{clean_email}' created successfully.")
    except Exception as exc:
        print(f"ERROR during bootstrap: {exc}", file=sys.stderr)
        sys.exit(4)
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description="Navigen Suite First Administrator Bootstrap CLI")
    parser.add_argument("--email", required=True, help="Administrator email address")
    parser.add_argument("--name", required=True, help="Administrator full name")
    parser.add_argument("--password", required=True, help="Administrator secure password")
    parser.add_argument("--secret", default=None, help="Bootstrap authorization secret (or set via BOOTSTRAP_SECRET env)")

    args = parser.parse_args()
    secret = args.secret or settings.BOOTSTRAP_SECRET
    bootstrap_first_admin(args.email, args.name, args.password, secret)


if __name__ == "__main__":
    main()
