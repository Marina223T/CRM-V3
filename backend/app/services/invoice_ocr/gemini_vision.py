"""
Secondary Gemini Vision extraction service (Phase 3).
Strictly gated by OCR_EXTERNAL_ENABLED, GEMINI_ENABLED, and explicit user confirmation.
Uses httpx directly (zero new dependencies) with strict JSON Schema output.
"""

from __future__ import annotations

import base64
import json
from typing import Any, Dict, List, Optional

import httpx
from pydantic import BaseModel, Field

from app.core.config import settings


class GeminiLineItem(BaseModel):
    product_name: Optional[str] = None
    quantity: Optional[str] = None
    unit_price: Optional[str] = None
    discount_value: Optional[str] = None
    discount_type: Optional[str] = None  # percentage | fixed | none
    line_total: Optional[str] = None
    batch_number: Optional[str] = None
    expiry_date: Optional[str] = None
    registration_number: Optional[str] = None
    location: Optional[str] = None


class GeminiInvoiceExtraction(BaseModel):
    order_number: Optional[str] = None
    supply_date: Optional[str] = None
    customer_name: Optional[str] = None
    employee_name: Optional[str] = None
    whatsapp: Optional[str] = None
    currency: Optional[str] = None
    total_amount: Optional[str] = None
    previous_account_balance: Optional[str] = None
    current_account_balance: Optional[str] = None
    lines: List[GeminiLineItem] = Field(default_factory=list)


_PROMPT = (
    "Extract the invoice fields from this Arabic/English pharmaceutical invoice image. "
    "Return null for any unreadable or uncertain field. Never invent or calculate missing values. "
    "Preserve compound quantities like '1+15' as strings. Distinguish batch_number from registration_number."
)


class GeminiVisionService:
    @staticmethod
    def ensure_enabled() -> None:
        if not settings.OCR_EXTERNAL_ENABLED or not settings.GEMINI_ENABLED:
            raise RuntimeError("External Gemini Vision processing is disabled.")
        if not settings.GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is not configured.")

    @classmethod
    def extract_invoice(
        cls,
        file_bytes: bytes,
        mime_type: str,
        *,
        explicit_opt_in: bool = False,
        document_ref: Optional[str] = None,
    ) -> GeminiInvoiceExtraction:
        from app.services.external_guard import authorize_external_call

        cls.ensure_enabled()
        authorize_external_call(
            "gemini",
            "hybrid_vision_extraction",
            len(file_bytes),
            explicit_opt_in=explicit_opt_in,
            requires_gemini_flag=True,
            document_ref=document_ref,
        )
        model = settings.GEMINI_MODEL or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        timeout = min(float(settings.OCR_TIMEOUT_SECONDS), 30.0)

        payload: Dict[str, Any] = {
            "contents": [
                {
                    "parts": [
                        {"text": _PROMPT},
                        {
                            "inline_data": {
                                "mime_type": mime_type,
                                "data": base64.b64encode(file_bytes).decode("ascii"),
                            }
                        },
                    ]
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": GeminiInvoiceExtraction.model_json_schema(),
                "temperature": 0.0,
            },
        }

        last_exc: Optional[Exception] = None
        for attempt in range(2):
            try:
                with httpx.Client(timeout=timeout) as client:
                    resp = client.post(
                        url,
                        headers={"x-goog-api-key": settings.GEMINI_API_KEY},
                        json=payload,
                    )
                if resp.status_code in (429, 503) and attempt == 0:
                    continue
                if resp.status_code >= 400:
                    raise RuntimeError(f"Gemini API returned HTTP {resp.status_code}")
                data = resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return GeminiInvoiceExtraction.model_validate_json(text)
            except (httpx.TimeoutException, KeyError, IndexError, ValueError, json.JSONDecodeError) as exc:
                last_exc = exc
                if attempt == 0 and isinstance(exc, httpx.TimeoutException):
                    continue
                break

        raise RuntimeError(f"Gemini Vision extraction failed: {type(last_exc).__name__}")
