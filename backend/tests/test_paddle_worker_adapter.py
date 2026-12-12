import queue
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.core.config import settings
from app.services.invoice_ocr import paddle_worker_adapter as pwa
from app.services.invoice_ocr.paddle_worker_adapter import (
    PaddleWorkerAdapter,
    normalize_paddle_arabic_visual_order,
)

SAMPLE = Path(__file__).parent / "fixtures" / "synthetic" / "C_english_ltr_layout.jpg"


class TestPaddleWorkerAdapter(unittest.TestCase):
    def setUp(self):
        self._orig = (settings.PADDLE_TEST_ENABLED, settings.OCR_ENGINE)

    def tearDown(self):
        settings.PADDLE_TEST_ENABLED, settings.OCR_ENGINE = self._orig

    def test_disabled_when_engine_is_not_paddle_and_test_flag_off(self):
        settings.PADDLE_TEST_ENABLED = False
        settings.OCR_ENGINE = "local"
        with self.assertRaises(RuntimeError):
            PaddleWorkerAdapter.run_ocr(b"123")

    def test_arabic_visual_order_normalization_preserves_english_and_digits(self):
        self.assertEqual(normalize_paddle_arabic_visual_order("ءافشلا ةيلديص"), "صيدلية الشفاء")
        self.assertEqual(normalize_paddle_arabic_visual_order("FAT-RTL-5501"), "FAT-RTL-5501")
        self.assertEqual(normalize_paddle_arabic_visual_order("08-11-2026"), "08-11-2026")
        self.assertEqual(normalize_paddle_arabic_visual_order("500 ارتسكإ لودانب"), "500 بنادول إكسترا")

    def test_hung_worker_times_out_loudly(self):
        settings.OCR_ENGINE = "paddle"
        fake = MagicMock()
        with patch.object(pwa, "_get_or_start_worker", return_value=fake), patch.object(
            pwa, "_STDOUT_Q", queue.Queue()
        ):
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                PaddleWorkerAdapter.run_ocr(b"fake", timeout_s=0.2)

    def test_real_worker_reports_identity_and_reads_sample(self):
        settings.OCR_ENGINE = "paddle"
        res = PaddleWorkerAdapter.run_ocr(SAMPLE.read_bytes(), suffix=".jpg", lang="en", timeout_s=120)
        self.assertEqual(res["engine"], "paddleocr-2.9.1")
        info = res["worker_info"]
        self.assertTrue(info.get("pid"))
        self.assertEqual(info.get("paddleocr"), "2.9.1")
        joined = " ".join(t["normalized_text"] for t in res["tokens"])
        self.assertIn("77831", joined)

    def test_health_check_and_single_worker(self):
        settings.OCR_ENGINE = "paddle"
        h = pwa.health_check(timeout_s=120)
        self.assertTrue(h["ok"], h)
        # Machine-wide count: the live API's worker may also exist while tests run, so only require >= 1.
        self.assertGreaterEqual(h["worker_count"], 1)
