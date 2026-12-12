"""Upload quality-ladder synthetic images through the real API with OCR_TABLE_PARSER=new."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.security import generate_session_token
from app.models.session import Session as SessionModel
from app.models.user import User


def main() -> None:
    test_url = settings.DATABASE_URL.replace("/navigen_db", "/navigen_test_db")
    engine = create_engine(test_url)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    try:
        user = db.execute(
            select(User).where(User.email == "del_admin_e1703f@navigen.com")
        ).scalar_one()
        raw_token, token_hash = generate_session_token()
        now = datetime.now(timezone.utc)
        s = SessionModel(
            user_id=user.id,
            session_token_hash=token_hash,
            ip_address="127.0.0.1",
            user_agent="navigen-eval",
            is_revoked=False,
            created_at=now,
            last_activity_at=now,
            absolute_expires_at=now + timedelta(hours=2),
            idle_timeout_seconds=7200,
        )
        db.add(s)
        db.commit()
    finally:
        db.close()

    headers = {"Authorization": f"Bearer {raw_token}"}
    base = "http://127.0.0.1:8001/api/v1"

    for _ in range(30):
        try:
            r = httpx.get("http://127.0.0.1:8001/health", timeout=2.0)
            if r.status_code < 500:
                break
        except Exception:
            pass
        time.sleep(1)

    out = []
    for name in (
        "A_L0_clean_2000px.jpg",
        "A_L1_1600px_q85.jpg",
        "A_L2_1280px_q75.jpg",
        "A_similar_layout.jpg",
    ):
        p = Path("tests/fixtures/synthetic") / name
        with p.open("rb") as f:
            r = httpx.post(
                f"{base}/ocr/upload?auto_process=true",
                headers=headers,
                files={"file": (name, f, "image/jpeg")},
                timeout=120.0,
            )
        r.raise_for_status()
        doc_id = r.json()["id"]
        d = {}
        for _ in range(60):
            d = httpx.get(
                f"{base}/ocr/documents/{doc_id}",
                headers=headers,
                timeout=15.0,
            ).json()
            if d.get("status") not in ("uploaded", "queued", "processing"):
                break
            time.sleep(2)

        print(
            f"=== {name} -> {doc_id} (status={d.get('status')}, "
            f"engine={d.get('ocr_engine')}, customer={d.get('customer_name')}) ==="
        )
        for ln in d.get("lines", []):
            ef = ln.get("extra_fields") or {}
            print(
                " ",
                ln.get("line_number"),
                ln.get("product_name"),
                "q=", ln.get("quantity"),
                "p=", ln.get("unit_price"),
                "d=", ln.get("discount_value"), ln.get("discount_type"),
                "tot=", ln.get("line_total"),
                "b=", ln.get("batch_number"),
                "e=", ln.get("expiry_date"),
                "loc=", ln.get("location"),
                "parser=", ef.get("table_parser"),
                "miss=", ef.get("missing_cells"),
                "warn=", ef.get("cell_warnings"),
            )
        out.append(
            {
                "name": name,
                "doc_id": doc_id,
                "status": d.get("status"),
                "ocr_engine": d.get("ocr_engine"),
                "customer_name": d.get("customer_name"),
                "lines": d.get("lines", []),
            }
        )

    Path("ocr_evaluation/real_flow_results.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
