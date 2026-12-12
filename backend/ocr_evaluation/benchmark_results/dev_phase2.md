# DEV table — phase2
cache OFF (bypass_cache=True); cold = first call of the engine in the process; warm = real recompute
| image | engine | engine_used | worker_pid | parser | price_basis | lines | qty | price | disc | batch | expiry | loc | total | header | inv | barcode | shifted | needs_review | WBU | cell_wf/wnf/cff | ocr_time_s | total_time_s | kind |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_L0_clean_2000px | paddle | paddleocr-2.9.1 | 2584 | legacy | none | 2/2 | 0/2 | 0/2 | 2/2 | 0/2 | 2/2 | 0/2 | 2/2 | 5/12 | OK | OK | 0 | True | 0 | 4/4/0 | 34.23 | 57.89 | cold |
| A_L1_1600px_q85 | paddle | paddleocr-2.9.1 | 2584 | legacy | none | 2/2 | 2/2 | 0/2 | 1/2 | 1/2 | 1/2 | 0/2 | 2/2 | 6/12 | OK | OK | 0 | True | 0 | 3/4/1 | 3.66 | 5.51 | warm |
| A_L2_1280px_q75 | paddle | paddleocr-2.9.1 | 2584 | legacy | unit_price | 2/2 | 1/2 | 2/2 | 1/2 | 0/2 | 0/2 | 0/2 | 2/2 | 5/12 | OK | OK | 0 | True | 0 | 2/6/0 | 3.6 | 6.29 | warm |
| A_phone_photo_rotated | paddle | paddleocr-2.9.1 | 2584 | legacy | none | 2/2 | 1/2 | 0/2 | 0/2 | 1/2 | 1/2 | 0/2 | 2/2 | 3/12 | X | X | 0 | True | 0 | 7/2/0 | 5.24 | 13.84 | warm |
| A_similar_layout | paddle | paddleocr-2.9.1 | 2584 | legacy | unit_price | 2/2 | 1/2 | 2/2 | 1/2 | 0/2 | 0/2 | 0/2 | 2/2 | 5/12 | X | X | 0 | True | 0 | 2/6/0 | 3.67 | 10.47 | warm |
| B_new_layout_vat_amount_discount | paddle | paddleocr-2.9.1 | 2584 | legacy | unit_price | 3/3 | 2/3 | 2/3 | 2/3 | n/a | n/a | n/a | 2/3 | 1/7 | X | n/a | 0 | True | 0 | 2/2/1 | 3.73 | 8.04 | warm |
| C_english_ltr_layout | paddle | paddleocr-2.9.1 | 2584 | legacy | unit_price | 2/2 | 0/2 | 0/2 | 1/2 | 0/2 | 0/2 | n/a | 0/2 | 1/7 | X | n/a | 2 | True | 0 | 7/4/0 | 4.3 | 8.8 | warm |
| real_28731 | paddle | paddleocr-2.9.1 | 2584 | legacy | none | 1/1 | 0/1 | 0/1 | 0/1 | 1/1 | 0/1 | 0/1 | 0/1 | 4/12 | OK | OK | 1 | True | 0 | 4/2/0 | 3.46 | 8.78 | warm |
| real_14294 | paddle | paddleocr-2.9.1 | 2584 | legacy | unit_price | 1/1 | 1/1 | 1/1 | 1/1 | n/a | n/a | n/a | 1/1 | 1/7 | X | n/a | 0 | True | 0 | 0/0/0 | 5.51 | 14.01 | warm |
| real_25529 | paddle | paddleocr-2.9.1 | 2584 | none | none | 0/2 | 0/2 | 0/2 | 0/2 | n/a | n/a | n/a | 0/2 | 2/8 | X | n/a | 0 | True | 0 | 0/8/0 | 3.6 | 9.38 | warm |
| A_L0_clean_2000px | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 7/12 | OK | OK | 0 | True | 0 | 1/0/0 | 45.87 | 51.74 | cold |
| A_L1_1600px_q85 | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 6/12 | OK | OK | 0 | True | 0 | 1/0/0 | 53.56 | 57.27 | warm |
| A_L2_1280px_q75 | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 7/12 | OK | OK | 0 | True | 0 | 1/0/0 | 44.34 | 47.66 | warm |
| A_phone_photo_rotated | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 0/2 | 0/2 | 2/2 | 2/2 | 1/2 | 0/2 | 3/12 | X | X | 2 | True | 0 | 7/0/0 | 55.66 | 63.71 | warm |
| A_similar_layout | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 5/12 | X | X | 0 | True | 0 | 1/0/0 | 47.12 | 54.33 | warm |
| B_new_layout_vat_amount_discount | local | easyocr | - | legacy | unit_price | 3/3 | 3/3 | 3/3 | 3/3 | n/a | n/a | n/a | 3/3 | 2/7 | X | n/a | 0 | True | 0 | 0/0/0 | 45.86 | 51.03 | warm |
| C_english_ltr_layout | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 0/2 | n/a | 0/2 | 3/7 | OK | n/a | 0 | True | 0 | 2/3/0 | 37.71 | 43.92 | warm |
| real_28731 | local | easyocr | - | legacy | unit_price | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 1/1 | 9/12 | OK | OK | 0 | True | 0 | 1/0/0 | 44.04 | 48.38 | warm |
| real_14294 | local | easyocr | - | legacy | none | 2/1 | 1/1 | 0/1 | 1/1 | n/a | n/a | n/a | 1/1 | 5/7 | OK | n/a | 0 | True | 0 | 1/0/0 | 59.18 | 69.95 | warm |
| real_25529 | local | easyocr | - | legacy | none | 4/2 | 0/2 | 0/2 | 0/2 | n/a | n/a | n/a | 2/2 | 2/8 | OK | n/a | 2 | True | 0 | 6/0/0 | 42.37 | 49.5 | warm |

GATES: wrong-but-unflagged total = 0; shifted cells total = 7; cell_wrong_flagged = 52, cell_wrong_not_flagged = 41, cell_correct_falsely_flagged = 2
