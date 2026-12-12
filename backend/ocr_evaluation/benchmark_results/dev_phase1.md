# DEV table — phase1
cache OFF (bypass_cache=True); cold = first call of the engine in the process; warm = real recompute
| image | engine | engine_used | worker_pid | parser | price_basis | lines | qty | price | disc | batch | expiry | loc | total | header | inv | barcode | shifted | needs_review | WBU | ocr_time_s | total_time_s | kind |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_L0_clean_2000px | paddle | paddleocr-2.9.1 | 6076 | legacy | none | 2/2 | 1/2 | 0/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 5/12 | OK | OK | 0 | True | 0 | 11.55 | 23.22 | cold |
| A_L1_1600px_q85 | paddle | paddleocr-2.9.1 | 6076 | legacy | unit_price | 2/2 | 1/2 | 2/2 | 1/2 | 0/2 | 0/2 | 2/2 | 2/2 | 6/12 | OK | OK | 0 | True | 0 | 3.28 | 7.24 | warm |
| A_L2_1280px_q75 | paddle | paddleocr-2.9.1 | 6076 | legacy | unit_price | 2/2 | 1/2 | 1/2 | 0/2 | 0/2 | 0/2 | 1/2 | 1/2 | 5/12 | OK | OK | 0 | True | 0 | 3.21 | 5.01 | warm |
| A_phone_photo_rotated | paddle | paddleocr-2.9.1 | 6076 | legacy | unit_price | 2/2 | 0/2 | 1/2 | 0/2 | 0/2 | 0/2 | 0/2 | 1/2 | 6/12 | X | X | 0 | True | 0 | 3.49 | 6.6 | warm |
| A_similar_layout | paddle | paddleocr-2.9.1 | 6076 | legacy | unit_price | 2/2 | 1/2 | 1/2 | 1/2 | 0/2 | 0/2 | 0/2 | 1/2 | 4/12 | X | X | 0 | True | 0 | 3.3 | 6.72 | warm |
| B_new_layout_vat_amount_discount | paddle | paddleocr-2.9.1 | 6076 | legacy | none | 3/3 | 0/3 | 0/3 | 3/3 | n/a | n/a | n/a | 2/3 | 0/7 | X | n/a | 2 | True | 0 | 2.99 | 3.95 | warm |
| C_english_ltr_layout | paddle | paddleocr-2.9.1 | 6076 | legacy | unit_price | 2/2 | 2/2 | 2/2 | 1/2 | 0/2 | 0/2 | n/a | 2/2 | 0/7 | X | n/a | 0 | True | 0 | 3.34 | 4.08 | warm |
| real_28731 | paddle | paddleocr-2.9.1 | 6076 | legacy | unit_price | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 1/1 | 1/1 | 1/1 | 8/12 | OK | OK | 0 | True | 0 | 2.25 | 5.08 | warm |
| real_14294 | paddle | paddleocr-2.9.1 | 6076 | legacy | unit_price | 1/1 | 0/1 | 0/1 | 0/1 | n/a | n/a | n/a | 0/1 | 3/7 | X | n/a | 1 | True | 0 | 4.52 | 6.93 | warm |
| real_25529 | paddle | paddleocr-2.9.1 | 6076 | legacy | none | 2/2 | 0/2 | 0/2 | 0/2 | n/a | n/a | n/a | 0/2 | 2/8 | X | n/a | 0 | True | 0 | 2.81 | 5.63 | warm |
| A_L0_clean_2000px | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 7/12 | OK | OK | 0 | True | 0 | 43.23 | 47.48 | cold |
| A_L1_1600px_q85 | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 6/12 | OK | OK | 0 | True | 0 | 41.2 | 44.06 | warm |
| A_L2_1280px_q75 | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 7/12 | OK | OK | 0 | True | 0 | 38.41 | 40.63 | warm |
| A_phone_photo_rotated | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 0/2 | 0/2 | 2/2 | 2/2 | 1/2 | 0/2 | 3/12 | X | X | 2 | True | 0 | 40.68 | 46.23 | warm |
| A_similar_layout | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 5/12 | X | X | 0 | True | 0 | 39.25 | 43.47 | warm |
| B_new_layout_vat_amount_discount | local | easyocr | - | legacy | unit_price | 3/3 | 3/3 | 3/3 | 3/3 | n/a | n/a | n/a | 3/3 | 2/7 | X | n/a | 0 | True | 0 | 41.01 | 44.87 | warm |
| C_english_ltr_layout | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 0/2 | n/a | 0/2 | 3/7 | OK | n/a | 0 | True | 0 | 34.14 | 36.74 | warm |
| real_28731 | local | easyocr | - | legacy | unit_price | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 1/1 | 9/12 | OK | OK | 0 | True | 0 | 39.09 | 41.93 | warm |
| real_14294 | local | easyocr | - | legacy | none | 2/1 | 1/1 | 0/1 | 1/1 | n/a | n/a | n/a | 1/1 | 5/7 | OK | n/a | 0 | True | 0 | 49.62 | 55.31 | warm |
| real_25529 | local | easyocr | - | legacy | none | 4/2 | 0/2 | 0/2 | 0/2 | n/a | n/a | n/a | 2/2 | 2/8 | OK | n/a | 2 | True | 0 | 35.65 | 41.0 | warm |

GATES: wrong-but-unflagged total = 0; shifted cells total = 7
