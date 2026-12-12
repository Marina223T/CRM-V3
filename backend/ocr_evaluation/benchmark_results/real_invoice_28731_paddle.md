# Real invoice 28731 - field diff (OCR_ENGINE=paddle)

- status: `needs_review`  overall_confidence: `64.86`  pass: `heavy`
- timings_ms: `{'ocr': 27640, 'total': 57370, 'parse_validate': 15463}`
- validation_errors: `[]`
- validation_warnings: `['account balances inconsistent: previous 35973175.00 and total 10800.00 do not give current 46773.75 (possible misread amount or decimal separator)', 'Customer / account was not confidently matched to an active customer record — select the customer before approval and Cash-In.', "Employee 'د/شيرين على' could not be matched automatically to an active user.", "Order / Invoice number '28731' previously submitted in document DOC-20261211-7C70D745.", 'Account balance check: Previous balance (35973175.00) +/- invoice total (10800.00) differs from printed current balance (46773.75).', 'Low OCR confidence (64.86%): Human verification required.']`

| field | expected | got | result |
|---|---|---|---|
| invoice_number (order_number) | `28731` | `28731` | PASS |
| supplier_name (extra.detected_seller_name) | `شركة نافيجين` | `شركة نافيجين` | PASS |
| supplier_id (system default) | `NAVIGEN_PHARM` | `NAVIGEN_PHARM` | PASS |
| supplier_code (extra.supplier_code) | `7782` | `.988` | **FAIL** |
| employee_name | `د/شيرين على` | `د/شيرين على` | PASS |
| invoice_date (supply_date) | `2026-11-08` | `2026-11-08` | PASS |
| print_date (extra.print_date) | `2026-11-08` | `2026-11-08` | PASS |
| print_time (extra.print_time) | `16:24:59` | `04:24:59` | **FAIL** |
| buyer_name (customer_name) | `مخزن جراند هاجر وشروق لتجارة وتوزيع الأدوية` | `مخزن جراند هاجر وشروق لتجارة وتوزيع الأدوية` | PASS |
| currency | `EGP` | `EGP` | PASS |
| total_amount | `10800.00` | `10800.00` | PASS |
| tax_amount | `0.00` | `0.00` | PASS |
| previous_account_balance | `35973.75` | `35973175.00` | **FAIL** |
| previous_account_balance_side (extra) | `دائن` | `دائن` | PASS |
| current_account_balance | `46773.75` | `46773.75` | PASS |
| line_count | `1` | `1` | PASS |
| line1.description | `بيفاتو مكمل غذائي ٣٠ قرص` | `بيفاتو مكمل غذائي قرص` | **FAIL** |
| line1.location | `D-34-3` | `D-34-3` | PASS |
| line1.quantity | `40` | `40.0000` | PASS |
| line1.batch_number | `2602` | `602` | **FAIL** |
| line1.expiry_date | `2028-09-01` | `2028-09-01` | PASS |
| line1.unit_price | `360` | `360.0000` | PASS |
| line1.discount_percent | `25` | `25.00` | PASS |
| line1.discount_type | `percentage` | `percentage` | PASS |
| line1.line_total | `10800.00` | `10800.00` | PASS |
| barcode == invoice_number (extra.barcode_value) | `28731` | `28731` | PASS |
| needs_review | `False` | `True` | **FAIL** |
| totals_reconciled | `True` | `True` | PASS |
| balance_reconciled | `True` | `False` | **FAIL** |
| validation_errors | `[]` | `[]` | PASS |

**23/30 fields pass**