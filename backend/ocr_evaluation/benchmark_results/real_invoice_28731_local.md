# Real invoice 28731 - field diff (OCR_ENGINE=local)

- status: `needs_review`  overall_confidence: `66.64`  pass: `heavy`
- timings_ms: `{'ocr': 43233, 'total': 47594, 'parse_validate': 4329}`
- validation_errors: `[]`
- validation_warnings: `["format check: line 1 location '0-34-3' fails format ^[A-Z]-\\d{1,3}-\\d{1,3}$", 'low-confidence critical fields (<80%): order_number(74%), invoice_number(74%), supply_date(67%), invoice_date(67%), buyer_name(69%), total_amount(75%), previous_account_balance(72%), current_account_balance(72%)', 'Customer / account was not confidently matched to an active customer record — select the customer before approval.', "Optional employee/contact 'د/شيرين على' is not a Navigen CRM user (preserved for audit; does not block sale approval).", 'Low OCR confidence (66.64%): Human verification required.']`

| field | expected | got | result |
|---|---|---|---|
| invoice_number (order_number) | `28731` | `28731` | PASS |
| supplier_name (extra.detected_seller_name) | `شركة نافيجين` | `رفم الفانورة` | **FAIL** |
| supplier_id (system default) | `NAVIGEN_PHARM` | `NAVIGEN_PHARM` | PASS |
| supplier_code (extra.supplier_code) | `7782` | `7782` | PASS |
| employee_name | `د/شيرين على` | `د/شيرين على` | PASS |
| invoice_date (supply_date) | `2026-11-08` | `2026-11-08` | PASS |
| print_date (extra.print_date) | `2026-11-08` | `2026-11-08` | PASS |
| print_time (extra.print_time) | `16:24:59` | `16:24:59` | PASS |
| buyer_name (customer_name) | `مخزن جراند هاجر وشروق لتجارة وتوزيع الأدوية` | `مغزن براند مابر رحصة` | **FAIL** |
| currency | `EGP` | `EGP` | PASS |
| total_amount | `10800.00` | `10800.00` | PASS |
| tax_amount | `0.00` | `0.00` | PASS |
| previous_account_balance | `35973.75` | `25972.75` | **FAIL** |
| previous_account_balance_side (extra) | `دائن` | `دائن` | PASS |
| current_account_balance | `46773.75` | `None` | **FAIL** |
| line_count | `1` | `1` | PASS |
| line1.description | `بيفاتو مكمل غذائي ٣٠ قرص` | `بيفانر مكمل غذانى 2 فرص` | **FAIL** |
| line1.location | `D-34-3` | `0-34-3` | **FAIL** |
| line1.quantity | `40` | `40.0000` | PASS |
| line1.batch_number | `2602` | `2607` | **FAIL** |
| line1.expiry_date | `2028-09-01` | `2028-09-01` | PASS |
| line1.unit_price | `360` | `360.0000` | PASS |
| line1.discount_percent | `25` | `25.00` | PASS |
| line1.discount_type | `percentage` | `percentage` | PASS |
| line1.line_total | `10800.00` | `10800.00` | PASS |
| barcode == invoice_number (extra.barcode_value) | `28731` | `28731` | PASS |
| needs_review | `False` | `True` | **FAIL** |
| totals_reconciled | `True` | `True` | PASS |
| balance_reconciled | `True` | `None` | **FAIL** |
| validation_errors | `[]` | `[]` | PASS |

**21/30 fields pass**