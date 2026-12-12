import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core.config import settings
from app.services.invoice_ocr.paddle_worker_adapter import (
    PaddleWorkerAdapter,
    normalize_paddle_arabic_visual_order,
)


class TestPaddleWorkerAdapter(unittest.TestCase):
    def setUp(self):
        self._orig = settings.PADDLE_TEST_ENABLED

    def tearDown(self):
        settings.PADDLE_TEST_ENABLED = self._orig

    def test_disabled_by_default(self):
        settings.PADDLE_TEST_ENABLED = False
        with self.assertRaises(RuntimeError):
            PaddleWorkerAdapter.run_ocr(b"123")

    def test_arabic_visual_order_normalization_preserves_english_and_digits(self):
        self.assertEqual(normalize_paddle_arabic_visual_order("ءافشلا ةيلديص"), "صيدلية الشفاء")
        self.assertEqual(normalize_paddle_arabic_visual_order("FAT-RTL-5501"), "FAT-RTL-5501")
        self.assertEqual(normalize_paddle_arabic_visual_order("08-11-2026"), "08-11-2026")
        self.assertEqual(normalize_paddle_arabic_visual_order("500 ارتسكإ لودانب"), "500 بنادول إكسترا")

    def test_timeout_raises_cleanly(self):
        settings.PADDLE_TEST_ENABLED = True
        with patch("app.services.invoice_ocr.paddle_worker_adapter.subprocess.run") as m_run:
            m_run.side_effect = subprocess.TimeoutExpired(cmd="paddle", timeout=1)
            with self.assertRaises(subprocess.TimeoutExpired):
                PaddleWorkerAdapter.run_ocr(b"fake", timeout_s=1)

    def test_real_paddle_subprocess_on_sanitized_english(self):
        settings.PADDLE_TEST_ENABLED = True
        img = Path("uploads/invoices/20261209/1fb0a220-751c-4467-bd6f-c58a5478356a_sanitized_english.png")
        res = PaddleWorkerAdapter.run_ocr(img.read_bytes(), suffix=".png", lang="en", timeout_s=60)
        self.assertEqual(res["engine"], "paddleocr-2.9.1")
        joined = " ".join(t["normalized_text"] for t in res["tokens"])
        self.assertIn("INV-ENG-9920", joined)
        self.assertIn("Amoxicillin 500mg", joined)
