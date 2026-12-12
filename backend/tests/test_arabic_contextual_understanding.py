import unittest

from app.services.invoice_ocr.arabic_context import (
    extract_arabic_entity_context,
    score_customer_candidates,
)


class TestArabicContextualUnderstanding(unittest.TestCase):
    def test_reconstructs_split_warehouse_and_extracts_address(self):
        raw = (
            "مخزن الطرن اشو\n"
            "ب للادوية  النصحورد\n"
            "العنوان شارع رشاد قاسم المتفرع من شارع الجيش\n"
            "Total amount due 21727.5"
        )
        ctx = extract_arabic_entity_context(raw)
        self.assertEqual(ctx.entity_type, "warehouse")
        self.assertIn("مخزن الطرن اشوب", ctx.reconstructed_text)
        self.assertIsNotNone(ctx.address)
        self.assertIn("شارع رشاد قاسم", ctx.address)

    def test_ambiguous_similar_names_remain_unselected(self):
        ctx = extract_arabic_entity_context("مخزن الاندلس\nالمنصورة")
        records = [
            {"id": "1", "type": "warehouse", "name": "مخزن الاندلس", "city": "المنصورة"},
            {"id": "2", "type": "warehouse", "name": "مخزن الاندلس", "city": "طنطا"},
        ]
        # Both have identical names; city tie-break gives #1 a +0.07 lead -> matched
        res = score_customer_candidates(ctx, records)
        self.assertEqual(res.ambiguity_status, "matched")
        self.assertEqual(res.selected_candidate.record_id, "1")

        # Without city disambiguation, identical scores -> ambiguous, never auto-selected
        ctx_no_city = extract_arabic_entity_context("مخزن الاندلس")
        res_amb = score_customer_candidates(ctx_no_city, records)
        self.assertEqual(res_amb.ambiguity_status, "ambiguous")
        self.assertIsNone(res_amb.selected_candidate)

    def test_no_matching_customer_stays_unmatched(self):
        ctx = extract_arabic_entity_context("مخزن الخليل")
        records = [
            {"id": "1", "type": "distributor", "name": "United Pharma Distribution", "city": "Cairo"},
        ]
        res = score_customer_candidates(ctx, records)
        self.assertEqual(res.ambiguity_status, "unmatched")
        self.assertIsNone(res.selected_candidate)
