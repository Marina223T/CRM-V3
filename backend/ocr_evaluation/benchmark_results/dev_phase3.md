# DEV table — phase3
cache OFF (bypass_cache=True); cold = first call of the engine in the process; warm = real recompute
| image | engine | engine_used | worker_pid | parser | price_basis | lines | qty | price | disc | batch | expiry | loc | total | header | inv | barcode | shifted | needs_review | WBU | cell_wf/wnf/cff | ocr_time_s | total_time_s | kind |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_L0_clean_2000px | paddle | paddleocr-2.9.1 | 10392 | new | unit_price | 2/2 | 1/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 5/12 | OK | OK | 0 | True | 0 | 1/0/3 | 22.98 | 33.45 | cold |
| A_L1_1600px_q85 | paddle | paddleocr-2.9.1 | 10392 | new | unit_price | 2/2 | 1/2 | 2/2 | 1/2 | 2/2 | 0/2 | 2/2 | 2/2 | 6/12 | OK | OK | 0 | True | 0 | 4/0/10 | 2.63 | 5.55 | warm |
| A_L2_1280px_q75 | paddle | paddleocr-2.9.1 | 10392 | new | unit_price | 2/2 | 1/2 | 1/2 | 0/2 | 1/2 | 0/2 | 1/2 | 1/2 | 5/12 | OK | OK | 0 | True | 0 | 9/0/5 | 2.69 | 5.67 | warm |
| A_phone_photo_rotated | paddle | paddleocr-2.9.1 | 10392 | new | unit_price | 2/2 | 0/2 | 1/2 | 0/2 | 0/2 | 0/2 | 0/2 | 1/2 | 6/12 | X | X | 0 | True | 0 | 12/0/2 | 3.15 | 6.71 | warm |
| A_similar_layout | paddle | paddleocr-2.9.1 | 10392 | new | unit_price | 2/2 | 1/2 | 1/2 | 1/2 | 1/2 | 0/2 | 0/2 | 1/2 | 4/12 | X | X | 0 | True | 0 | 9/0/5 | 2.63 | 6.62 | warm |
| B_new_layout_vat_amount_discount | paddle | paddleocr-2.9.1 | 10392 | new | unit_price | 3/3 | 2/3 | 2/3 | 3/3 | n/a | n/a | n/a | 2/3 | 0/7 | X | n/a | 0 | True | 0 | 3/0/9 | 3.2 | 4.72 | warm |
| C_english_ltr_layout | paddle | paddleocr-2.9.1 | 10392 | new | unit_price | 2/2 | 2/2 | 2/2 | 0/2 | 0/2 | 0/2 | n/a | 2/2 | 0/7 | X | n/a | 0 | True | 0 | 4/2/6 | 3.09 | 3.98 | warm |
| real_28731 | paddle | paddleocr-2.9.1 | 10392 | new | unit_price | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 1/1 | 1/1 | 1/1 | 8/12 | OK | OK | 0 | True | 0 | 1/1/3 | 2.32 | 5.19 | warm |
| real_14294 | paddle | paddleocr-2.9.1 | 10392 | new | unit_price | 2/1 | 0/1 | 1/1 | 1/1 | n/a | n/a | n/a | 0/1 | 4/7 | X | n/a | 0 | True | 0 | 2/0/2 | 3.91 | 7.54 | warm |
| real_25529 | paddle | paddleocr-2.9.1 | 10392 | new | public_price | 2/2 | 1/2 | 1/2 | 1/2 | n/a | n/a | n/a | 1/2 | 2/8 | X | n/a | 0 | True | 0 | 4/0/4 | 2.67 | 5.72 | warm |
| real_3015 | paddle | paddleocr-2.9.1 | 10392 | new | public_price | 1/1 | 0/1 | 1/1 | 0/1 | n/a | n/a | n/a | 0/1 | 0/7 | X | n/a | 0 | True | 0 | 3/0/1 | 4.3 | 6.12 | warm |
| A_L0_clean_2000px | local | easyocr | - | new | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 8/12 | OK | OK | 0 | True | 0 | 1/0/6 | 42.45 | 46.0 | cold |
| A_L1_1600px_q85 | local | easyocr | - | new | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 6/12 | OK | OK | 0 | True | 0 | 1/0/6 | 40.89 | 44.36 | warm |
| A_L2_1280px_q75 | local | easyocr | - | new | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 7/12 | OK | OK | 0 | True | 0 | 1/0/6 | 38.41 | 44.14 | warm |
| A_phone_photo_rotated | local | easyocr | - | new | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 4/12 | X | X | 0 | True | 0 | 1/0/6 | 53.37 | 58.1 | warm |
| A_similar_layout | local | easyocr | - | new | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 5/12 | X | X | 0 | True | 0 | 1/0/6 | 44.92 | 50.11 | warm |
| B_new_layout_vat_amount_discount | local | easyocr | - | new | unit_price | 3/3 | 3/3 | 3/3 | 3/3 | n/a | n/a | n/a | 3/3 | 2/7 | X | n/a | 0 | True | 0 | 0/0/12 | 40.96 | 45.64 | warm |
| C_english_ltr_layout | local | easyocr | - | new | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | n/a | 2/2 | 3/7 | OK | n/a | 0 | True | 0 | 1/0/5 | 38.6 | 42.03 | warm |
| real_28731 | local | easyocr | - | new | unit_price | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 1/1 | 9/12 | OK | OK | 0 | True | 0 | 1/0/6 | 39.87 | 44.37 | warm |
| real_14294 | local | easyocr | - | new | unit_price | 1/1 | 1/1 | 1/1 | 1/1 | n/a | n/a | n/a | 1/1 | 5/7 | OK | n/a | 0 | True | 0 | 0/0/4 | 51.67 | 56.13 | warm |
| real_25529 | local | easyocr | - | new | unit_price | 2/2 | 2/2 | 2/2 | 2/2 | n/a | n/a | n/a | 2/2 | 2/8 | OK | n/a | 0 | True | 0 | 0/0/4 | 33.8 | 36.95 | warm |
| real_3015 | local | easyocr | - | new | public_price | 1/1 | 1/1 | 0/1 | 1/1 | n/a | n/a | n/a | 0/1 | 3/7 | OK | n/a | 0 | True | 0 | 2/0/2 | 46.03 | 51.17 | warm |

GATES: wrong-but-unflagged total = 0; shifted cells total = 0; cell_wrong_flagged = 61, cell_wrong_not_flagged = 3, cell_correct_falsely_flagged = 113
