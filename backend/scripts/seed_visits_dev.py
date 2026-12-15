"""
Dev seed & schema sync script for Section 6 (Visits GPS Integrity) + Part B.3.
1. Ensures r7a8b9c0d1e2 columns exist on both navigen_db and navigen_test_db.
2. Ensures a dev admin account (dev_admin@navigen.local / DevPass123!) exists.
3. Seeds 6 realistic visits in navigen_db if the visits table is empty:
   - 2 completed visits inside pharmacy radius with good accuracy (verified)
   - 1 completed visit ~5km away (flagged: out_of_radius)
   - 1 completed visit with 500m accuracy (flagged: poor_accuracy)
   - 1 completed visit with no coordinates at all (unverifiable)
   - 1 scheduled visit in the future
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

from sqlalchemy import create_engine, text

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.hco import HCO
from app.models.hcp import HCP
from app.models.user import User
from app.models.visit import Visit
from app.services.visit_service import VisitService
from tests.conftest import _resolve_test_database_url


DDL_STATEMENTS = [
    "ALTER TABLE hcps ADD COLUMN IF NOT EXISTS latitude NUMERIC(10,7)",
    "ALTER TABLE hcps ADD COLUMN IF NOT EXISTS longitude NUMERIC(10,7)",
    "ALTER TABLE hcos ADD COLUMN IF NOT EXISTS latitude NUMERIC(10,7)",
    "ALTER TABLE hcos ADD COLUMN IF NOT EXISTS longitude NUMERIC(10,7)",
    "ALTER TABLE visits ADD COLUMN IF NOT EXISTS server_received_at TIMESTAMPTZ",
    "ALTER TABLE visits ADD COLUMN IF NOT EXISTS gps_is_mock BOOLEAN",
    "ALTER TABLE visits ADD COLUMN IF NOT EXISTS gps_distance_m NUMERIC(10,2)",
    "ALTER TABLE visits ADD COLUMN IF NOT EXISTS gps_verdict VARCHAR(20) NOT NULL DEFAULT 'unverifiable'",
    "ALTER TABLE visits ADD COLUMN IF NOT EXISTS gps_flags JSONB NOT NULL DEFAULT '[]'::jsonb",
]


def ensure_test_schema() -> None:
    from app.db.session import engine as dev_engine

    for label, eng in [("navigen_db", dev_engine), ("navigen_test_db", create_engine(_resolve_test_database_url()))]:
        with eng.begin() as conn:
            for stmt in DDL_STATEMENTS:
                conn.execute(text(stmt))
        print(f"Synced r7a8b9c0d1e2 columns on {label}.")


def seed_dev_visits() -> None:
    db = SessionLocal()
    try:
        dev_email = "dev_admin@navigen.com"
        admin = db.query(User).filter(User.email == dev_email).first()
        if not admin:
            admin = User(
                email=dev_email,
                password_hash=hash_password("DevPass123!"),
                full_name="Dev Admin",
                role="admin",
                is_active=True,
                is_email_verified=True,
                approval_status="approved",
            )
            db.add(admin)
            db.flush()
            print(f"Created dev admin: {dev_email}")
        else:
            admin.password_hash = hash_password("DevPass123!")
            admin.is_active = True
            admin.is_email_verified = True
            admin.approval_status = "approved"
            print(f"Updated dev admin: {dev_email}")

        rep = db.query(User).filter(User.role == "rep", User.is_active.is_(True)).first()
        if not rep:
            rep = User(
                email="dev_rep@navigen.com",
                password_hash=hash_password("DevPass123!"),
                full_name="Karim El-Masry",
                role="rep",
                is_active=True,
                is_email_verified=True,
                approval_status="approved",
            )
            db.add(rep)
            db.flush()

        hcp = db.query(HCP).first()
        if not hcp:
            hcp = HCP(full_name="Dr. Ahmed Hassan", full_name_ar="د. أحمد حسن", assigned_rep_id=rep.id)
            db.add(hcp)
            db.flush()

        hco = db.query(HCO).filter(HCO.hco_type == "pharmacy").first()
        if not hco:
            hco = HCO(
                name="Al-Nour Pharmacy",
                name_ar="صيدلية النور",
                hco_type="pharmacy",
                latitude=Decimal("30.0444000"),
                longitude=Decimal("31.2357000"),
                assigned_rep_id=rep.id,
            )
            db.add(hco)
            db.flush()
        else:
            hco.latitude = Decimal("30.0444000")
            hco.longitude = Decimal("31.2357000")

        existing = db.query(Visit).count()
        if existing > 0:
            db.commit()
            print(f"Dev DB already has {existing} visits; skipping visit seed.")
            return

        now = datetime.now(timezone.utc)
        specs = [
            # 1. Completed inside radius, good accuracy (verified)
            dict(
                code="V-DEV-001",
                status="completed",
                planned=now - timedelta(hours=6),
                actual=now - timedelta(hours=6),
                lat=Decimal("30.0445000"),
                lon=Decimal("31.2357000"),
                acc=Decimal("12.00"),
                ts=now,
                outcome="Product detailing & stock check",
            ),
            # 2. Completed inside radius, good accuracy (verified)
            dict(
                code="V-DEV-002",
                status="completed",
                planned=now - timedelta(hours=4),
                actual=now - timedelta(hours=4),
                lat=Decimal("30.0447000"),
                lon=Decimal("31.2358000"),
                acc=Decimal("18.00"),
                ts=now,
                outcome="Order follow-up completed",
            ),
            # 3. Completed ~5km away (flagged: out_of_radius)
            dict(
                code="V-DEV-003",
                status="completed",
                planned=now - timedelta(hours=3),
                actual=now - timedelta(hours=3),
                lat=Decimal("30.0894000"),
                lon=Decimal("31.2357000"),
                acc=Decimal("15.00"),
                ts=now,
                outcome="Sample drop-off",
            ),
            # 4. Completed with 500m accuracy (flagged: poor_accuracy)
            dict(
                code="V-DEV-004",
                status="completed",
                planned=now - timedelta(hours=2),
                actual=now - timedelta(hours=2),
                lat=Decimal("30.0446000"),
                lon=Decimal("31.2359000"),
                acc=Decimal("500.00"),
                ts=now,
                outcome="Clinical follow-up",
            ),
            # 5. Completed with no coordinates (unverifiable)
            dict(
                code="V-DEV-005",
                status="completed",
                planned=now - timedelta(hours=1),
                actual=now - timedelta(hours=1),
                lat=None,
                lon=None,
                acc=None,
                ts=None,
                outcome="Phone-assisted visit",
            ),
            # 6. Scheduled in the future
            dict(
                code="V-DEV-006",
                status="scheduled",
                planned=now + timedelta(days=2),
                actual=None,
                lat=None,
                lon=None,
                acc=None,
                ts=None,
                outcome=None,
            ),
        ]

        for s in specs:
            v = Visit(
                id=uuid.uuid4(),
                visit_code=s["code"],
                hcp_id=hcp.id,
                hco_id=hco.id,
                rep_id=rep.id,
                planned_date=s["planned"],
                actual_date=s["actual"],
                status=s["status"],
                purpose=s["outcome"] or "Scheduled pharmacy call",
                outcome=s["outcome"],
                captured_latitude=s["lat"],
                captured_longitude=s["lon"],
                captured_accuracy=s["acc"],
                gps_captured_at=s["ts"],
            )
            db.add(v)
            db.flush()
            if s["status"] == "completed":
                VisitService._evaluate_gps_integrity(
                    db=db,
                    visit=v,
                    captured_latitude=s["lat"],
                    captured_longitude=s["lon"],
                    captured_accuracy=s["acc"],
                    gps_captured_at=s["ts"],
                    is_mock=False,
                    actual_date=s["actual"],
                )

        db.commit()
        print("Seeded 6 realistic visits in navigen_db.")
    finally:
        db.close()


if __name__ == "__main__":
    ensure_test_schema()
    seed_dev_visits()
