# Navigen OCR Ground-Truth Annotation Guide

1. **Source of Truth**: Every field must be verified visually against the original image. Never copy OCR output as ground truth.
2. **Missing vs. Unreadable**: Use `null` for absent fields; mark unreadable/ambiguous values in `ambiguity_notes`.
3. **Preservation**: Keep `1+15` as `"1+15"` (never convert to `16`), keep `invoice_date` distinct from `supply_date`, and keep `batch_number` distinct from `location`.
4. **Splits**: Group samples by invoice template/distributor so near-identical templates never leak across tuning and evaluation sets.
