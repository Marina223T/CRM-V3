import unittest
from decimal import Decimal

from app.services.ocr_engine import OCREngine, OCRToken


class TestArabicColumnSemantics(unittest.TestCase):
    def test_header_aliases_map_to_canonical_roles(self):
        for price_hdr in ("سعر الجمهور", "سعر الوحدة", "السعر", "سعر البيع", "سعر الصنف", "ثمن الوحدة"):
            tokens = [
                OCRToken("الإجمالي", 50, 140, 100, 120, 110, 95.0, 1),
                OCRToken(price_hdr, 200, 320, 100, 120, 110, 95.0, 1),
                OCRToken("الكمية المطلوبة", 340, 440, 100, 120, 110, 95.0, 1),
                OCRToken("اسم المنتج", 460, 600, 100, 120, 110, 95.0, 1),
                OCRToken("2700", 60, 130, 140, 160, 150, 95.0, 1),
                OCRToken("360", 220, 300, 140, 160, 150, 95.0, 1),
                OCRToken("10", 360, 420, 140, 160, 150, 95.0, 1),
                OCRToken("بيذتر أقراص", 470, 590, 140, 160, 150, 95.0, 1),
            ]
            lines = OCREngine._parse_table_from_tokens(tokens)
            self.assertEqual(len(lines), 1, f"Failed for header {price_hdr}")
            self.assertEqual(lines[0].unit_price, Decimal("360"), f"Failed unit_price for {price_hdr}")

    def test_rtl_table_with_public_price_and_percent_discount(self):
        # Simulated RTL tokens: الإجمالي | الخصم | سعر الجمهور | الكمية | الصنف
        tokens = [
            OCRToken("الإجمالي", 50, 140, 100, 120, 110, 95.0, 1),
            OCRToken("الخصم", 160, 230, 100, 120, 110, 95.0, 1),
            OCRToken("سعر الجمهور", 250, 360, 100, 120, 110, 95.0, 1),
            OCRToken("الكمية", 380, 450, 100, 120, 110, 95.0, 1),
            OCRToken("الصنف", 470, 620, 100, 120, 110, 95.0, 1),
            # Row 1: 10 x 360 x 75% = 2700
            OCRToken("2700", 60, 130, 140, 160, 150, 95.0, 1),
            OCRToken("25%", 170, 220, 140, 160, 150, 95.0, 1),
            OCRToken("360", 270, 340, 140, 160, 150, 95.0, 1),
            OCRToken("10", 390, 440, 140, 160, 150, 95.0, 1),
            OCRToken("بيذتر أقراص", 480, 610, 140, 160, 150, 95.0, 1),
            # Row 2: 10 x 165 x 70% = 1155
            OCRToken("1155", 60, 130, 180, 200, 190, 95.0, 1),
            OCRToken("30%", 170, 220, 180, 200, 190, 95.0, 1),
            OCRToken("165", 270, 340, 180, 200, 190, 95.0, 1),
            OCRToken("10", 390, 440, 180, 200, 190, 95.0, 1),
            OCRToken("ترسبزبم أقراص", 480, 610, 180, 200, 190, 95.0, 1),
        ]
        lines = OCREngine._parse_table_from_tokens(tokens)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0].product_name, "بيذتر أقراص")
        self.assertEqual(lines[0].quantity, Decimal("10"))
        self.assertEqual(lines[0].unit_price, Decimal("360"))
        self.assertEqual(lines[0].discount_value, Decimal("25"))
        self.assertEqual(lines[0].discount_type, "percentage")
        self.assertEqual(lines[0].line_total, Decimal("2700"))

        self.assertEqual(lines[1].product_name, "ترسبزبم أقراص")
        self.assertEqual(lines[1].quantity, Decimal("10"))
        self.assertEqual(lines[1].unit_price, Decimal("165"))
        self.assertEqual(lines[1].discount_value, Decimal("30"))
        self.assertEqual(lines[1].discount_type, "percentage")
        self.assertEqual(lines[1].line_total, Decimal("1155"))
