"""
Single choke point for every call that sends document content to an external service.

Rules (Phase 0.2):
  * Disabled unless BOTH the global flag(s) are on AND the caller passes an explicit
    per-request opt-in.
  * Every allowed call emits one WARNING log line that contains NO document content,
    NO filenames and NO secrets: only provider, purpose and payload size.
"""

from __future__ import annotations

import logging
from typing import Optional

from app.core.config import settings

logger = logging.getLogger("navigen.external_ai")


class ExternalAIDisabled(RuntimeError):
    """Raised when an external call is attempted without the required flags / opt-in."""


def authorize_external_call(
    provider: str,
    purpose: str,
    payload_bytes: int,
    *,
    explicit_opt_in: bool,
    requires_gemini_flag: bool = False,
    document_ref: Optional[str] = None,
) -> None:
    """Raises ExternalAIDisabled unless allowed; logs a content-free WARNING when allowed."""
    if not settings.OCR_EXTERNAL_ENABLED:
        raise ExternalAIDisabled("External OCR extraction is disabled by OCR_EXTERNAL_ENABLED=false.")
    if requires_gemini_flag and not settings.GEMINI_ENABLED:
        raise ExternalAIDisabled("External Gemini Vision processing is disabled.")
    if not explicit_opt_in:
        raise ExternalAIDisabled("External AI call requires explicit per-request opt-in.")
    logger.warning(
        "EXTERNAL_AI_CALL provider=%s purpose=%s payload_bytes=%d document_ref=%s",
        provider,
        purpose,
        int(payload_bytes),
        document_ref or "-",
    )
