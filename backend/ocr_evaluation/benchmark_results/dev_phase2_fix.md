# DEV table — phase2_fix
cache OFF (bypass_cache=True); cold = first call of the engine in the process; warm = real recompute
| image | engine | engine_used | worker_pid | parser | price_basis | lines | qty | price | disc | batch | expiry | loc | total | header | inv | barcode | shifted | needs_review | WBU | cell_wf/wnf/cff | ocr_time_s | total_time_s | kind |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_L0_clean_2000px | paddle | paddleocr-2.9.1 | 1716 | legacy | none | 2/2 | 1/2 | 0/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 5/12 | OK | OK | 0 | True | 0 | 3/0/0 | 12.62 | 23.26 | cold |
| A_L1_1600px_q85 | paddle | paddleocr-2.9.1 | 1716 | legacy | unit_price | 2/2 | 1/2 | 2/2 | 1/2 | 0/2 | 0/2 | 2/2 | 2/2 | 6/12 | OK | OK | 0 | True | 0 | 6/0/0 | 3.02 | 6.28 | warm |
| A_L2_1280px_q75 | paddle | paddleocr-2.9.1 | 1716 | legacy | unit_price | 2/2 | 1/2 | 1/2 | 0/2 | 0/2 | 0/2 | 1/2 | 1/2 | 5/12 | OK | OK | 0 | True | 0 | 10/0/0 | 3.0 | 5.91 | warm |
| A_phone_photo_rotated | paddle | paddleocr-2.9.1 | 1716 | legacy | unit_price | 2/2 | 0/2 | 1/2 | 0/2 | 0/2 | 0/2 | 0/2 | 1/2 | 6/12 | X | X | 0 | True | 0 | 12/0/0 | 3.72 | 7.12 | warm |
| A_similar_layout | paddle | paddleocr-2.9.1 | 1716 | legacy | unit_price | 2/2 | 1/2 | 1/2 | 1/2 | 0/2 | 0/2 | 0/2 | 1/2 | 4/12 | X | X | 0 | True | 0 | 10/0/0 | 2.97 | 6.95 | warm |
| B_new_layout_vat_amount_discount | paddle | paddleocr-2.9.1 | 1716 | legacy | none | 3/3 | 0/3 | 0/3 | 3/3 | n/a | n/a | n/a | 2/3 | 0/7 | X | n/a | 2 | True | 0 | 7/0/0 | 2.78 | 3.74 | warm |
| C_english_ltr_layout | paddle | paddleocr-2.9.1 | 1716 | legacy | unit_price | 2/2 | 2/2 | 2/2 | 1/2 | 0/2 | 0/2 | n/a | 2/2 | 0/7 | X | n/a | 0 | True | 0 | 3/2/0 | 4.01 | 4.76 | warm |
| real_28731 | paddle | paddleocr-2.9.1 | 1716 | legacy | unit_price | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 1/1 | 1/1 | 1/1 | 8/12 | OK | OK | 0 | True | 0 | 2/0/0 | 2.21 | 5.36 | warm |
| real_14294 | paddle | paddleocr-2.9.1 | 1716 | legacy | unit_price | 1/1 | 0/1 | 0/1 | 0/1 | n/a | n/a | n/a | 0/1 | 3/7 | X | n/a | 1 | True | 0 | 4/0/0 | 5.27 | 9.19 | warm |
| real_25529 | paddle | paddleocr-2.9.1 | 1716 | legacy | none | 2/2 | 0/2 | 0/2 | 0/2 | n/a | n/a | n/a | 0/2 | 2/8 | X | n/a | 0 | True | 0 | 8/0/0 | 3.0 | 5.92 | warm |
| A_L0_clean_2000px | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 7/12 | OK | OK | 0 | True | 0 | 1/0/0 | 47.82 | 55.11 | cold |
| A_L1_1600px_q85 | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 6/12 | OK | OK | 0 | True | 0 | 1/0/0 | 59.61 | 64.72 | warm |
| A_L2_1280px_q75 | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 7/12 | OK | OK | 0 | True | 0 | 1/0/0 | 53.26 | 56.74 | warm |
| A_phone_photo_rotated | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 0/2 | 0/2 | 2/2 | 2/2 | 1/2 | 0/2 | 3/12 | X | X | 2 | True | 0 | 7/0/0 | 50.28 | 58.83 | warm |
| A_similar_layout | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 5/12 | X | X | 0 | True | 0 | 1/0/0 | 42.62 | 49.72 | warm |
| B_new_layout_vat_amount_discount | local | easyocr | - | legacy | unit_price | 3/3 | 3/3 | 3/3 | 3/3 | n/a | n/a | n/a | 3/3 | 2/7 | X | n/a | 0 | True | 0 | 0/0/0 | 50.71 | 55.09 | warm |
| C_english_ltr_layout | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 0/2 | n/a | 0/2 | 3/7 | OK | n/a | 0 | True | 0 | 5/0/0 | 33.57 | 37.52 | warm |
| real_28731 | local | easyocr | - | legacy | unit_price | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 1/1 | 9/12 | OK | OK | 0 | True | 0 | 1/0/0 | 37.19 | 40.79 | warm |
| real_14294 | local | easyocr | - | legacy | none | 2/1 | 1/1 | 0/1 | 1/1 | n/a | n/a | n/a | 1/1 | 5/7 | OK | n/a | 0 | True | 0 | 1/0/0 | 48.04 | 53.62 | warm |
| real_25529 | local | easyocr | - | legacy | none | 4/2 | 0/2 | 0/2 | 0/2 | n/a | n/a | n/a | 2/2 | 2/8 | OK | n/a | 2 | True | 0 | 6/0/0 | 33.84 | 38.34 | warm |

GATES: wrong-but-unflagged total = 0; shifted cells total = 7; cell_wrong_flagged = 89, cell_wrong_not_flagged = 2, cell_correct_falsely_flagged = 0
