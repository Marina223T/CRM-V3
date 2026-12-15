import json
import unittest
from decimal import Decimal
from pathlib import Path

from app.core.config import settings
from app.services.invoice_ocr.table_understanding import extract_table_rows, parse_compound_quantity
from app.services.invoice_validator import check_line
from app.services.ocr_engine import ExtractedLineItem, OCREngine, OCRToken

REAL_TOKENS_DIR = Path(__file__).parent / "fixtures" / "real_tokens"


class TestTableUnderstanding(unittest.TestCase):
    def test_multi_column_rtl_with_wrapped_product_and_footer_exclusion(self):
        tokens = [
            OCRToken("الإجمالي", 50, 140, 100, 120, 110, 95.0, 1),
            OCRToken("الخصم", 160, 230, 100, 120, 110, 95.0, 1),
            OCRToken("سعر الجمهور", 250, 360, 100, 120, 110, 95.0, 1),
            OCRToken("الكمية", 380, 450, 100, 120, 110, 95.0, 1),
            OCRToken("الصنف", 470, 620, 100, 120, 110, 95.0, 1),
            OCRToken("4050", 60, 130, 140, 160, 150, 95.0, 1),
            OCRToken("25%", 170, 220, 140, 160, 150, 95.0, 1),
            OCRToken("360", 270, 340, 140, 160, 150, 95.0, 1),
            OCRToken("1+15", 390, 440, 140, 160, 150, 95.0, 1),
            OCRToken("بيتافلو 30", 480, 610, 140, 160, 150, 95.0, 1),
            OCRToken("قرص", 520, 600, 165, 185, 175, 95.0, 1),
            OCRToken("ضبة الشاحنة جافة", 480, 610, 250, 270, 260, 95.0, 1),
        ]
        res = extract_table_rows(tokens)
        self.assertEqual(len(res.rows), 1)
        self.assertEqual(res.rows[0].joined_text("item"), "بيتافلو 30 قرص")
        self.assertEqual(res.rows[0].joined_text("qty"), "1+15")
        self.assertEqual(res.rows[0].joined_text("public_price"), "360")
        self.assertIsNone(res.rows[0].joined_text("unit_price"))
        self.assertTrue(any("public_price present without unit_price" in w for w in res.warnings))

    def test_both_public_and_unit_price_present(self):
        tokens = [
            OCRToken("الإجمالي", 40, 110, 100, 120, 110, 95.0, 1),
            OCRToken("سعر الوحدة", 130, 220, 100, 120, 110, 95.0, 1),
            OCRToken("سعر الجمهور", 240, 340, 100, 120, 110, 95.0, 1),
            OCRToken("الكمية", 360, 430, 100, 120, 110, 95.0, 1),
            OCRToken("الصنف", 450, 600, 100, 120, 110, 95.0, 1),
            OCRToken("2700", 50, 100, 140, 160, 150, 95.0, 1),
            OCRToken("270", 140, 210, 140, 160, 150, 95.0, 1),
            OCRToken("360", 250, 330, 140, 160, 150, 95.0, 1),
            OCRToken("10", 370, 420, 140, 160, 150, 95.0, 1),
            OCRToken("بيفاتو 30 قرص", 460, 590, 140, 160, 150, 95.0, 1),
        ]
        orig = settings.OCR_TABLE_PARSER
        settings.OCR_TABLE_PARSER = "new"
        try:
            items = OCREngine._parse_table_from_tokens(tokens)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0].unit_price, Decimal("270"))
            self.assertEqual(items[0].extra_fields["public_price"], "360.00")
        finally:
            settings.OCR_TABLE_PARSER = orig

    def test_compound_quantity_and_validator_both_readings(self):
        paid, bonus = parse_compound_quantity("10 + 2")
        self.assertEqual(paid, Decimal("10"))
        self.assertEqual(bonus, Decimal("2"))

        ln_paid_only = ExtractedLineItem(
            line_number=1,
            description="Test",
            quantity=Decimal("10"),
            unit_price=Decimal("100"),
            line_total=Decimal("1000"),
            extra_fields={"bonus_quantity": "2"},
        )
        self.assertEqual(check_line(ln_paid_only), [])
        self.assertEqual(ln_paid_only.extra_fields["quantity_interpreted_as"], "paid_only")

        ln_plus_bonus = ExtractedLineItem(
            line_number=2,
            description="Test",
            quantity=Decimal("10"),
            unit_price=Decimal("100"),
            line_total=Decimal("1200"),
            extra_fields={"bonus_quantity": "2"},
        )
        self.assertEqual(check_line(ln_plus_bonus), [])
        self.assertEqual(ln_plus_bonus.extra_fields["quantity_interpreted_as"], "paid_plus_bonus")

    def test_real_product_row_not_dropped_by_stop_keywords_and_unfamiliar_layout_flagged(self):
        tokens = [
            OCRToken("الإجمالي", 50, 140, 100, 120, 110, 95.0, 1),
            OCRToken("الكمية", 200, 280, 100, 120, 110, 95.0, 1),
            OCRToken("الصنف", 340, 500, 100, 120, 110, 95.0, 1),
            # Product name containing "توريد" (similar to stop keyword "شروط التوريد") with numeric values
            OCRToken("500", 60, 130, 140, 160, 150, 95.0, 1),
            OCRToken("ABC", 210, 270, 140, 160, 150, 95.0, 1),  # non-numeric in qty -> unfamiliar layout!
            OCRToken("أقراص توريد خاص", 350, 490, 140, 160, 150, 95.0, 1),
        ]
        res = extract_table_rows(tokens)
        self.assertEqual(len(res.rows), 1)
        self.assertIn("qty", res.low_confidence_columns)
        self.assertTrue(any("unfamiliar layout" in w for w in res.warnings))

    def test_missing_price_and_discount_never_shift_neighbors(self):
        tokens = [
            OCRToken("الإجمالي", 40, 110, 100, 120, 110, 95.0, 1),
            OCRToken("الخصم", 130, 190, 100, 120, 110, 95.0, 1),
            OCRToken("سعر الوحدة", 210, 300, 100, 120, 110, 95.0, 1),
            OCRToken("الكمية", 320, 390, 100, 120, 110, 95.0, 1),
            OCRToken("الصنف", 410, 580, 100, 120, 110, 95.0, 1),
            # Row has total=4500 and qty=10, but unit_price and discount are unread/missing
            OCRToken("4500", 50, 105, 140, 160, 150, 95.0, 1),
            OCRToken("10", 330, 380, 140, 160, 150, 95.0, 1),
            OCRToken("دواء تجريبي", 420, 570, 140, 160, 150, 95.0, 1),
        ]
        orig = settings.OCR_TABLE_PARSER
        settings.OCR_TABLE_PARSER = "new"
        try:
            items = OCREngine._parse_table_from_tokens(tokens)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0].quantity, Decimal("10"))
            self.assertEqual(items[0].line_total, Decimal("4500"))
            self.assertIsNone(items[0].unit_price)
            self.assertIsNone(items[0].discount)
            self.assertIn("unit_price", items[0].extra_fields["missing_cells"])
            self.assertIn("discount", items[0].extra_fields["missing_cells"])
        finally:
            settings.OCR_TABLE_PARSER = orig

    def test_spanning_token_split_and_combined_batch_expiry(self):
        tokens = [
            OCRToken("الإجمالي", 40, 100, 100, 120, 110, 95.0, 1),
            OCRToken("سعر الوحدة", 120, 200, 100, 120, 110, 95.0, 1),
            OCRToken("الكمية", 220, 280, 100, 120, 110, 95.0, 1),
            OCRToken("التشغيلة والصلاحية", 300, 420, 100, 120, 110, 95.0, 1),
            OCRToken("الصنف", 440, 580, 100, 120, 110, 95.0, 1),
            # Token spanning qty and unit_price intervals ("10 360.00")
            OCRToken("3600", 45, 95, 140, 160, 150, 95.0, 1),
            OCRToken("10 360.00", 130, 270, 140, 160, 150, 95.0, 1),
            OCRToken("2611 01/05/2028", 310, 415, 140, 160, 150, 95.0, 1),
            OCRToken("صنف مدمج", 450, 570, 140, 160, 150, 95.0, 1),
        ]
        orig = settings.OCR_TABLE_PARSER
        settings.OCR_TABLE_PARSER = "new"
        try:
            items = OCREngine._parse_table_from_tokens(tokens)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0].quantity, Decimal("10"))
            self.assertEqual(items[0].unit_price, Decimal("360.00"))
            self.assertEqual(items[0].line_total, Decimal("3600"))
            self.assertEqual(items[0].batch_number, "2611")
            self.assertEqual(items[0].expiry_date.isoformat(), "2028-05-01")
        finally:
            settings.OCR_TABLE_PARSER = orig

    def test_english_ltr_barcode_exclusion_and_extra_unknown_column(self):
        tokens = [
            OCRToken("Item", 40, 180, 100, 120, 110, 95.0, 1),
            OCRToken("Notes", 200, 270, 100, 120, 110, 95.0, 1),  # unknown/extra column
            OCRToken("Qty", 290, 340, 100, 120, 110, 95.0, 1),
            OCRToken("Unit Price", 360, 450, 100, 120, 110, 95.0, 1),
            OCRToken("Total", 470, 540, 100, 120, 110, 95.0, 1),
            OCRToken("Amoxicillin 500mg", 45, 175, 140, 160, 150, 95.0, 1),
            OCRToken("999", 210, 260, 140, 160, 150, 95.0, 1),  # should stay in unknown column, not shift Qty
            OCRToken("5", 300, 330, 140, 160, 150, 95.0, 1),
            OCRToken("20", 380, 430, 140, 160, 150, 95.0, 1),
            OCRToken("100", 480, 530, 140, 160, 150, 95.0, 1),
            # Barcode caption below table (no numeric price/qty columns)
            OCRToken("6223001234567", 45, 175, 220, 240, 230, 95.0, 1),
        ]
        res = extract_table_rows(tokens)
        self.assertEqual(len(res.rows), 1)
        self.assertEqual(res.rows[0].joined_text("item"), "Amoxicillin 500mg")
        self.assertEqual(res.rows[0].joined_text("qty"), "5")
        self.assertEqual(res.rows[0].joined_text("unit_price"), "20")
        self.assertEqual(res.rows[0].joined_text("total"), "100")

    def test_real_saved_tokens_regression(self):
        for inv_id in ("28731", "14294", "25529"):
            for eng in ("paddle", "local"):
                tok_file = REAL_TOKENS_DIR / f"{inv_id}_{eng}_tokens.json"
                if not tok_file.exists():
                    continue
                raw = json.loads(tok_file.read_text(encoding="utf-8"))
                tokens = [
                    OCRToken(
                        text=t["text"],
                        x_min=float(t["x_min"]),
                        x_max=float(t["x_max"]),
                        y_min=float(t["y_min"]),
                        y_max=float(t["y_max"]),
                        y_mid=float(t["y_mid"]),
                        conf=float(t["conf"]),
                        page=int(t["page"]),
                    )
                    for t in raw
                ]
                orig = settings.OCR_TABLE_PARSER
                settings.OCR_TABLE_PARSER = "new"
                try:
                    items = OCREngine._parse_table_from_tokens(tokens)
                    self.assertGreater(len(items), 0, f"Expected rows for {inv_id}/{eng}")
                    if eng == "paddle" or inv_id == "28731":
                        for it in items:
                            self.assertEqual(it.extra_fields.get("table_parser"), "new", f"{inv_id}/{eng}")
                            self.assertIn("cell_assignments", it.extra_fields, f"{inv_id}/{eng}")
                finally:
                    settings.OCR_TABLE_PARSER = orig

    def test_nearby_rows_separated_by_vertical_overlap_and_totals_excluded(self):
        tokens = [
            OCRToken("الإجمالي", 40, 110, 100, 120, 110, 95.0, 1),
            OCRToken("الكمية", 150, 210, 100, 120, 110, 95.0, 1),
            OCRToken("الصنف", 260, 420, 100, 120, 110, 95.0, 1),
            # Row 1: y=140..165
            OCRToken("2700", 50, 100, 140, 165, 152.5, 95.0, 1),
            OCRToken("10", 160, 200, 140, 165, 152.5, 95.0, 1),
            OCRToken("بيفاتو اقراص", 270, 410, 140, 165, 152.5, 95.0, 1),
            # Row 2 only 4px below Row 1: y=169..194 (must NOT merge into Row 1!)
            OCRToken("1155", 50, 100, 169, 194, 181.5, 95.0, 1),
            OCRToken("10", 160, 200, 169, 194, 181.5, 95.0, 1),
            OCRToken("تريبسزيم اقراص", 270, 410, 169, 194, 181.5, 95.0, 1),
            # Totals row in RTL token order: must end table block
            OCRToken("3855", 50, 100, 205, 230, 217.5, 95.0, 1),
            OCRToken("الفاتورة", 270, 340, 205, 230, 217.5, 95.0, 1),
            OCRToken("اجمالى", 345, 410, 205, 230, 217.5, 95.0, 1),
        ]
        res = extract_table_rows(tokens)
        self.assertEqual(len(res.rows), 2)
        self.assertEqual(res.rows[0].joined_text("item"), "بيفاتو اقراص")
        self.assertEqual(res.rows[1].joined_text("item"), "تريبسزيم اقراص")

    def test_combined_batch_expiry_both_orders_and_truncated_expiry(self):
        # Date-left / batch-right AND batch-left / date-right with truncated year "01/05/202"
        for cell_txt in ("01/05/202 611", "611 01/05/202"):
            tokens = [
                OCRToken("الإجمالي", 40, 100, 100, 120, 110, 95.0, 1),
                OCRToken("التشغيلة والصلاحية", 120, 260, 100, 120, 110, 95.0, 1),
                OCRToken("الكمية", 280, 340, 100, 120, 110, 95.0, 1),
                OCRToken("الصنف", 360, 500, 100, 120, 110, 95.0, 1),
                OCRToken("3600", 50, 95, 140, 160, 150, 95.0, 1),
                OCRToken(cell_txt, 130, 250, 140, 160, 150, 95.0, 1),
                OCRToken("10", 290, 330, 140, 160, 150, 95.0, 1),
                OCRToken("دواء اختبار", 370, 490, 140, 160, 150, 95.0, 1),
            ]
            orig = settings.OCR_TABLE_PARSER
            settings.OCR_TABLE_PARSER = "new"
            try:
                items = OCREngine._parse_table_from_tokens(tokens)
                self.assertEqual(len(items), 1)
                self.assertEqual(items[0].batch_number, "611")
                self.assertIsNone(items[0].expiry_date)
                self.assertEqual(items[0].extra_fields.get("raw_expiry_text"), "01/05/202")
                self.assertEqual(items[0].extra_fields.get("cell_warnings", {}).get("batch_expiry"), "expiry unreadable")
            finally:
                settings.OCR_TABLE_PARSER = orig

    def test_split_decimal_reconciled_and_missing_discount_validator(self):
        tokens = [
            OCRToken("الإجمالي", 40, 120, 100, 120, 110, 95.0, 1),
            OCRToken("الخصم", 140, 200, 100, 120, 110, 95.0, 1),
            OCRToken("سعر الوحدة", 220, 300, 100, 120, 110, 95.0, 1),
            OCRToken("الكمية", 320, 380, 100, 120, 110, 95.0, 1),
            OCRToken("الصنف", 400, 540, 100, 120, 110, 95.0, 1),
            # Row 1: split decimal total "1031" "40" -> 10 * 103.14 = 1031.40 (discount unread -> None)
            OCRToken("1031", 45, 80, 140, 160, 150, 95.0, 1),
            OCRToken("40", 84, 115, 140, 160, 150, 95.0, 1),
            OCRToken("103.14", 230, 290, 140, 160, 150, 95.0, 1),
            OCRToken("10", 330, 370, 140, 160, 150, 95.0, 1),
            OCRToken("صنف عشري", 410, 530, 140, 160, 150, 95.0, 1),
        ]
        orig = settings.OCR_TABLE_PARSER
        settings.OCR_TABLE_PARSER = "new"
        try:
            items = OCREngine._parse_table_from_tokens(tokens)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0].line_total, Decimal("1031.40"))
            self.assertIsNone(items[0].discount)
            self.assertIn("discount", items[0].extra_fields["missing_cells"])
            # Validator reports "discount unread" when arithmetic fails & discount is missing
            items[0].line_total = Decimal("900.00")
            probs = check_line(items[0])
            self.assertTrue(any("discount unread" in p for p in probs))
        finally:
            settings.OCR_TABLE_PARSER = orig

    def test_header_party_name_spans_1_to_6_words(self):
        raw_text = (
            "العميل: مخزن الرحمة ميت غمر لتجارة الأدوية س.ت 12345\n"
            "الموظف: د/ شيرين على محمد حسن\n"
        )
        parsed = OCREngine._parse_invoice_text(raw_text, [90.0])
        self.assertEqual(parsed.customer_name, "مخزن الرحمة ميت غمر لتجارة الأدوية")
        self.assertEqual(parsed.employee_name, "د/ شيرين على محمد حسن")

    def test_adjacent_item_token_merged_across_right_boundary(self):
        # Exact bounding boxes & text from DOC-20261214-ECDBCC01 line 1:
        # item column [524.5, 622.5], unit_price column [622.5, 703.0]
        tokens = [
            OCRToken("الكمية", 428.0, 478.0, 700.0, 725.0, 712.5, 95.0, 1),
            OCRToken("الصنف", 540.0, 607.0, 700.0, 725.0, 712.5, 95.0, 1),
            OCRToken("السعر", 638.0, 688.0, 700.0, 725.0, 712.5, 95.0, 1),
            OCRToken("115", 428.0, 478.0, 758.0, 781.0, 769.5, 95.0, 1),
            OCRToken("قرص30 ", 540.0, 616.0, 760.0, 783.0, 771.5, 82.92, 1),
            OCRToken("بيفاتو", 616.0, 651.0, 762.0, 779.0, 770.5, 95.36, 1),
        ]
        res = extract_table_rows(tokens)
        self.assertEqual(len(res.rows), 1)
        row = res.rows[0]
        self.assertEqual(row.joined_text("item"), "بيفاتو قرص30")
        self.assertNotIn("unit_price", row.cells)
