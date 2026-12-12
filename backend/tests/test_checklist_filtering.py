import unittest
from decimal import Decimal

from app.services.ocr_engine import OCREngine, OCRToken


class TestChecklistFiltering(unittest.TestCase):
    def test_inspection_checklist_and_signature_labels_never_become_line_items(self):
        tokens = [
            OCRToken("الإجمالي", 50, 140, 100, 120, 110, 95.0, 1),
            OCRToken("السعر", 200, 300, 100, 120, 110, 95.0, 1),
            OCRToken("الكمية", 340, 420, 100, 120, 110, 95.0, 1),
            OCRToken("الصنف", 460, 620, 100, 120, 110, 95.0, 1),
            # Real product row
            OCRToken("3600", 60, 130, 140, 160, 150, 95.0, 1),
            OCRToken("360", 220, 280, 140, 160, 150, 95.0, 1),
            OCRToken("10", 360, 400, 140, 160, 150, 95.0, 1),
            OCRToken("بيفاتو 30 قرص", 470, 610, 140, 160, 150, 95.0, 1),
            # Checklist / signature / date footer rows that must be stopped/ignored
            OCRToken("ضبة الشاحنة جافة", 470, 610, 180, 200, 190, 95.0, 1),
            OCRToken("البالتات سليمة", 470, 610, 220, 240, 230, 95.0, 1),
            OCRToken("مسئول المشتريات", 470, 610, 260, 280, 270, 95.0, 1),
            OCRToken("تاريخ الإصدار", 470, 610, 300, 320, 310, 95.0, 1),
        ]
        lines = OCREngine._parse_table_from_tokens(tokens)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0].product_name, "بيفاتو 30 قرص")
        self.assertEqual(lines[0].quantity, Decimal("10"))
        self.assertEqual(lines[0].unit_price, Decimal("360"))
        self.assertEqual(lines[0].line_total, Decimal("3600"))
