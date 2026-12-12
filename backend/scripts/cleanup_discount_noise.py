"""
Idempotent cleanup script for legacy OCR line discount noise ('-', '—', '–', '?', '؟', '|').
Dry-run by default; pass --apply to persist changes.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.session import SessionLocal
from app.models.ocr_document import InvoiceDocumentLine
from app.services.ocr_engine import clean_discount_cell


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean legacy discount noise in InvoiceDocumentLine.extra_fields.")
    parser.add_argument("--apply", action="store_true", help="Commit changes (default is dry-run).")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        lines = db.query(InvoiceDocumentLine).all()
        changed = 0
        for ln in lines:
            extra = dict(ln.extra_fields or {})
            raw_cell = extra.get("raw_discount_cell")
            if isinstance(raw_cell, str) and any(ch in raw_cell for ch in ("-", "—", "–", "?", "؟", "|")):
                cleaned, _ = clean_discount_cell(raw_cell)
                print(f"line {ln.id}: raw_discount_cell={raw_cell!r} -> {cleaned!r}")
                extra["raw_discount_cell"] = cleaned
                ln.extra_fields = extra
                changed += 1
        if args.apply and changed:
            db.commit()
            print(f"Applied {changed} updates.")
        else:
            print(f"Dry-run complete. {changed} line(s) would be updated.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
