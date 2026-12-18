# Real invoice 28731 - field diff (OCR_ENGINE=paddle)

- status: `needs_review`  overall_confidence: `82.00`  pass: `heavy`
- timings_ms: `{'ocr': 30905, 'total': 60773, 'parse_validate': 11933}`
- validation_errors: `[]`
- validation_warnings: `['Customer / account was not confidently matched to an active customer record — select the customer before approval.', "Optional employee/contact 'د/شيرين على' is not a Navigen CRM user (preserved for audit; does not block sale approval).", "Order / Invoice number '8731' previously submitted in document DOC-20261216-87336A2F."]`

| field | expected | got | result |
|---|---|---|---|
| invoice_number (order_number) | `28731` | `8731` | **FAIL** |
| supplier_name (extra.detected_seller_name) | `شركة نافيجين` | `إسسم السرورد شركة افيجين ت.س 15571` | **FAIL** |
| supplier_id (system default) | `NAVIGEN_PHARM` | `NAVIGEN_PHARM` | PASS |
| supplier_code (extra.supplier_code) | `7782` | `None` | **FAIL** |
| employee_name | `د/شيرين على` | `د/شيرين على` | PASS |
| invoice_date (supply_date) | `2026-11-08` | `2026-11-08` | PASS |
| print_date (extra.print_date) | `2026-11-08` | `None` | **FAIL** |
| print_time (extra.print_time) | `16:24:59` | `04:24:59` | **FAIL** |
| buyer_name (customer_name) | `مخزن جراند هاجر وشروق لتجارة وتوزيع الأدوية` | `مخزن جراند هاجر وشروق لتجارة يتوزتع الأدوية` | **FAIL** |
| currency | `EGP` | `EGP` | PASS |
| total_amount | `10800.00` | `10800.00` | PASS |
| tax_amount | `0.00` | `0.00` | PASS |
| previous_account_balance | `35973.75` | `35973.75` | PASS |
| previous_account_balance_side (extra) | `دائن` | `None` | **FAIL** |
| current_account_balance | `46773.75` | `46773.75` | PASS |
| line_count | `1` | `1` | PASS |
| line1.description | `بيفاتو مكمل غذائي ٣٠ قرص` | `بيفاتو مكمل غذائي 3 قرص D-34-3` | **FAIL** |
| line1.location | `D-34-3` | `None` | **FAIL** |
| line1.quantity | `40` | `40.0000` | PASS |
| line1.batch_number | `2602` | `2602` | PASS |
| line1.expiry_date | `2028-09-01` | `2028-09-01` | PASS |
| line1.unit_price | `360` | `360.0000` | PASS |
| line1.discount_percent | `25` | `25.00` | PASS |
| line1.discount_type | `percentage` | `percentage` | PASS |
| line1.line_total | `10800.00` | `10800.00` | PASS |
| barcode == invoice_number (extra.barcode_value) | `28731` | `None` | **FAIL** |
| needs_review | `False` | `True` | **FAIL** |
| totals_reconciled | `True` | `True` | PASS |
| balance_reconciled | `True` | `True` | PASS |
| validation_errors | `[]` | `[]` | PASS |

**19/30 fields pass**