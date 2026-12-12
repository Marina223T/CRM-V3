"""CLI helper to clear the in-memory OCR cache or call the admin clear endpoint."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.ocr_engine import OCREngine  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="Clear OCR cache")
    ap.add_argument("--api-url", default=None, help="Optional API base URL (e.g. http://127.0.0.1:8000/api/v1)")
    ap.add_argument("--token", default=None, help="Bearer token for admin /ocr/cache/clear")
    args = ap.parse_args()

    local_cleared = OCREngine.clear_cache()
    print(f"Local process OCR_CACHE cleared: {local_cleared} entries.")
    if args.api_url:
        import httpx
        headers = {"Authorization": f"Bearer {args.token}"} if args.token else {}
        r = httpx.post(f"{args.api_url.rstrip('/')}/ocr/cache/clear", headers=headers, timeout=10.0)
        r.raise_for_status()
        print("Remote API cache clear:", r.json())


if __name__ == "__main__":
    main()
