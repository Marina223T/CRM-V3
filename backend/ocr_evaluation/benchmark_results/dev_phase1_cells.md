# DEV table — phase1_cells
cache OFF (bypass_cache=True); cold = first call of the engine in the process; warm = real recompute
| image | engine | engine_used | worker_pid | parser | price_basis | lines | qty | price | disc | batch | expiry | loc | total | header | inv | barcode | shifted | needs_review | WBU | cell_wf/wnf/cff | ocr_time_s | total_time_s | kind |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_L0_clean_2000px | paddle | paddleocr-2.9.1 | 22604 | legacy | none | 2/2 | 1/2 | 0/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 5/12 | OK | OK | 0 | True | 0 | 3/0/0 | 23.54 | 45.91 | cold |
| A_L1_1600px_q85 | paddle | paddleocr-2.9.1 | 22604 | legacy | unit_price | 2/2 | 1/2 | 2/2 | 1/2 | 0/2 | 0/2 | 2/2 | 2/2 | 6/12 | OK | OK | 0 | True | 0 | 2/4/0 | 3.77 | 7.88 | warm |
| A_L2_1280px_q75 | paddle | paddleocr-2.9.1 | 22604 | legacy | unit_price | 2/2 | 1/2 | 1/2 | 0/2 | 0/2 | 0/2 | 1/2 | 1/2 | 5/12 | OK | OK | 0 | True | 0 | 6/4/0 | 3.85 | 6.37 | warm |
| A_phone_photo_rotated | paddle | paddleocr-2.9.1 | 22604 | legacy | unit_price | 2/2 | 0/2 | 1/2 | 0/2 | 0/2 | 0/2 | 0/2 | 1/2 | 6/12 | X | X | 0 | True | 0 | 6/6/0 | 4.51 | 8.63 | warm |
| A_similar_layout | paddle | paddleocr-2.9.1 | 22604 | legacy | unit_price | 2/2 | 1/2 | 1/2 | 1/2 | 0/2 | 0/2 | 0/2 | 1/2 | 4/12 | X | X | 0 | True | 0 | 6/4/0 | 3.71 | 8.28 | warm |
| B_new_layout_vat_amount_discount | paddle | paddleocr-2.9.1 | 22604 | legacy | none | 3/3 | 0/3 | 0/3 | 3/3 | n/a | n/a | n/a | 2/3 | 0/7 | X | n/a | 2 | True | 0 | 7/0/0 | 3.96 | 5.37 | warm |
| C_english_ltr_layout | paddle | paddleocr-2.9.1 | 22604 | legacy | unit_price | 2/2 | 2/2 | 2/2 | 1/2 | 0/2 | 0/2 | n/a | 2/2 | 0/7 | X | n/a | 0 | True | 0 | 1/4/0 | 4.43 | 5.83 | warm |
| real_28731 | paddle | paddleocr-2.9.1 | 22604 | legacy | unit_price | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 1/1 | 1/1 | 1/1 | 8/12 | OK | OK | 0 | True | 0 | 1/1/0 | 3.04 | 6.74 | warm |
| real_14294 | paddle | paddleocr-2.9.1 | 22604 | legacy | unit_price | 1/1 | 0/1 | 0/1 | 0/1 | n/a | n/a | n/a | 0/1 | 3/7 | X | n/a | 1 | True | 0 | 4/0/0 | 5.44 | 9.61 | warm |
| real_25529 | paddle | paddleocr-2.9.1 | 22604 | legacy | none | 2/2 | 0/2 | 0/2 | 0/2 | n/a | n/a | n/a | 0/2 | 2/8 | X | n/a | 0 | True | 0 | 8/0/0 | 3.75 | 7.22 | warm |
| A_L0_clean_2000px | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 7/12 | OK | OK | 0 | True | 0 | 1/0/0 | 49.0 | 54.41 | cold |
| A_L1_1600px_q85 | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 6/12 | OK | OK | 0 | True | 0 | 1/0/0 | 50.0 | 53.87 | warm |
| A_L2_1280px_q75 | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 7/12 | OK | OK | 0 | True | 0 | 1/0/0 | 51.09 | 54.31 | warm |
| A_phone_photo_rotated | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 0/2 | 0/2 | 2/2 | 2/2 | 1/2 | 0/2 | 3/12 | X | X | 2 | True | 0 | 7/0/0 | 51.68 | 59.53 | warm |
| A_similar_layout | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 5/12 | X | X | 0 | True | 0 | 1/0/0 | 46.09 | 52.59 | warm |
| B_new_layout_vat_amount_discount | local | easyocr | - | legacy | unit_price | 3/3 | 3/3 | 3/3 | 3/3 | n/a | n/a | n/a | 3/3 | 2/7 | X | n/a | 0 | True | 0 | 0/0/0 | 47.49 | 53.56 | warm |
| C_english_ltr_layout | local | easyocr | - | legacy | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 0/2 | n/a | 0/2 | 3/7 | OK | n/a | 0 | True | 0 | 2/3/0 | 39.94 | 44.16 | warm |
| real_28731 | local | easyocr | - | legacy | unit_price | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 1/1 | 9/12 | OK | OK | 0 | True | 0 | 1/0/0 | 44.21 | 48.2 | warm |
| real_14294 | local | easyocr | - | legacy | none | 2/1 | 1/1 | 0/1 | 1/1 | n/a | n/a | n/a | 1/1 | 5/7 | OK | n/a | 0 | True | 0 | 1/0/0 | 59.91 | 72.05 | warm |
| real_25529 | local | easyocr | - | legacy | none | 4/2 | 0/2 | 0/2 | 0/2 | n/a | n/a | n/a | 2/2 | 2/8 | OK | n/a | 2 | True | 0 | 6/0/0 | 41.64 | 49.23 | warm |

GATES: wrong-but-unflagged total = 0; shifted cells total = 7; cell_wrong_flagged = 65, cell_wrong_not_flagged = 26, cell_correct_falsely_flagged = 0
