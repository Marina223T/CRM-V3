import json
import unittest
from unittest.mock import MagicMock, patch

import httpx

from app.core.config import settings
from app.services.invoice_ocr.gemini_vision import GeminiInvoiceExtraction, GeminiVisionService
from app.services.invoice_ocr.reconciler import reconcile_field, reconcile_invoice


class TestHybridOcrReconciliation(unittest.TestCase):
    def setUp(self):
        self._orig_ext = settings.OCR_EXTERNAL_ENABLED
        self._orig_gem = settings.GEMINI_ENABLED
        self._orig_key = settings.GEMINI_API_KEY

    def tearDown(self):
        settings.OCR_EXTERNAL_ENABLED = self._orig_ext
        settings.GEMINI_ENABLED = self._orig_gem
        settings.GEMINI_API_KEY = self._orig_key

    def test_disabled_by_default_blocks_external_calls(self):
        settings.OCR_EXTERNAL_ENABLED = False
        settings.GEMINI_ENABLED = False
        settings.GEMINI_API_KEY = ""
        with self.assertRaises(RuntimeError):
            GeminiVisionService.extract_invoice(b"img", "image/jpeg", explicit_opt_in=True)

    def test_mocked_gemini_valid_json_and_reconciliation_agreement(self):
        settings.OCR_EXTERNAL_ENABLED = True
        settings.GEMINI_ENABLED = True
        settings.GEMINI_API_KEY = "test-secret-key"

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "order_number": "28731",
                                        "total_amount": "10800.00",
                                        "currency": "EGP",
                                        "lines": [],
                                    }
                                )
                            }
                        ]
                    }
                }
            ]
        }

        with patch("app.services.invoice_ocr.gemini_vision.httpx.Client") as mock_client:
            mock_client.return_value.__enter__.return_value.post.return_value = mock_resp
            res = GeminiVisionService.extract_invoice(b"img", "image/jpeg", explicit_opt_in=True)

        self.assertEqual(res.order_number, "28731")
        rec = reconcile_invoice({"order_number": "28731", "total_amount": "10800.00"}, res)
        self.assertEqual(rec["header"]["order_number"]["conflict_status"], "consistent")
        self.assertFalse(rec["header"]["order_number"]["requires_review"])

    def test_disagreement_preserves_both_candidates_and_flags_review(self):
        r = reconcile_field("25972.75", "35973.75", raw_evidence="٢٥٩٧٢،٧٥")
        self.assertEqual(r["conflict_status"], "disagreement")
        self.assertTrue(r["requires_review"])
        self.assertIsNone(r["final_value"])
        self.assertEqual(r["easyocr_candidate"], "25972.75")
        self.assertEqual(r["gemini_candidate"], "35973.75")

    def test_timeout_and_quota_429_and_malformed_json_do_not_leak_key(self):
        settings.OCR_EXTERNAL_ENABLED = True
        settings.GEMINI_ENABLED = True
        settings.GEMINI_API_KEY = "super-secret-api-key-123"

        with patch("app.services.invoice_ocr.gemini_vision.httpx.Client") as mock_client:
            mock_client.return_value.__enter__.return_value.post.side_effect = httpx.ReadTimeout("timeout")
            with self.assertRaises(RuntimeError) as cm:
                GeminiVisionService.extract_invoice(b"img", "image/jpeg", explicit_opt_in=True)
            self.assertNotIn("super-secret-api-key-123", str(cm.exception))

        mock_429 = MagicMock(status_code=429)
        with patch("app.services.invoice_ocr.gemini_vision.httpx.Client") as mock_client:
            mock_client.return_value.__enter__.return_value.post.return_value = mock_429
            with self.assertRaises(RuntimeError) as cm:
                GeminiVisionService.extract_invoice(b"img", "image/jpeg", explicit_opt_in=True)
            self.assertIn("429", str(cm.exception))
            self.assertNotIn("super-secret-api-key-123", str(cm.exception))

        mock_bad = MagicMock(status_code=200)
        mock_bad.json.return_value = {"candidates": [{"content": {"parts": [{"text": "{bad json"}]}}]}
        with patch("app.services.invoice_ocr.gemini_vision.httpx.Client") as mock_client:
            mock_client.return_value.__enter__.return_value.post.return_value = mock_bad
            with self.assertRaises(RuntimeError):
                GeminiVisionService.extract_invoice(b"img", "image/jpeg", explicit_opt_in=True)
