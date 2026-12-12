# DEV table — phase2_2000
cache OFF (bypass_cache=True); cold = first call of the engine in the process; warm = real recompute
| image | engine | engine_used | worker_pid | parser | price_basis | lines | qty | price | disc | batch | expiry | loc | total | header | inv | barcode | shifted | needs_review | WBU | cell_wf/wnf/cff | ocr_time_s | total_time_s | kind |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_L0_clean_2000px | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 4/12 | OK | OK | 0 | True | 0 | 1/0/0 | 36.42 | 47.43 | cold |
| A_L1_1600px_q85 | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 5/12 | OK | OK | 0 | True | 0 | 1/0/0 | 32.84 | 36.46 | warm |
| A_L2_1280px_q75 | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 6/12 | OK | OK | 0 | True | 0 | 1/0/0 | 32.64 | 34.74 | warm |
| A_phone_photo_rotated | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 0/2 | 0/2 | 0/2 | 0/2 | 1/2 | 0/2 | 4/12 | X | X | 2 | True | 0 | 11/0/0 | 34.59 | 39.66 | warm |
| A_similar_layout | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 4/12 | OK | X | 0 | True | 0 | 1/0/0 | 35.01 | 38.83 | warm |
| B_new_layout_vat_amount_discount | local | easyocr | - | legacy | unit_price | 3/3 | 3/3 | 3/3 | 3/3 | n/a | n/a | n/a | 3/3 | 2/7 | X | n/a | 0 | True | 0 | 0/0/0 | 31.96 | 33.65 | warm |
| C_english_ltr_layout | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 0/2 | 0/2 | n/a | 0/2 | 3/7 | OK | n/a | 0 | True | 0 | 6/0/0 | 27.73 | 31.71 | warm |
| real_28731 | local | easyocr | - | legacy | unit_price | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 1/1 | 0/1 | 1/1 | 9/12 | OK | OK | 0 | True | 0 | 2/0/0 | 29.79 | 33.3 | warm |
| real_14294 | local | easyocr | - | legacy | unit_price | 2/1 | 1/1 | 1/1 | 1/1 | n/a | n/a | n/a | 1/1 | 4/7 | OK | n/a | 0 | True | 0 | 0/0/0 | 36.98 | 40.46 | warm |
| real_25529 | local | easyocr | - | legacy | none | 3/2 | 0/2 | 0/2 | 2/2 | n/a | n/a | n/a | 2/2 | 1/8 | X | n/a | 0 | True | 0 | 4/0/0 | 28.78 | 34.27 | warm |

GATES: wrong-but-unflagged total = 0; shifted cells total = 2; cell_wrong_flagged = 27, cell_wrong_not_flagged = 0, cell_correct_falsely_flagged = 0
