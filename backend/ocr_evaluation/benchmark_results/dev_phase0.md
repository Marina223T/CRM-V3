# DEV table — phase0
cache OFF (bypass_cache=True); cold = first call of the engine in the process; warm = real recompute
| image | engine | engine_used | parser | lines | qty | price | disc | batch | expiry | loc | total | header | inv | barcode | shifted | needs_review | WBU | latency (s) | kind |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_L0_clean_2000px | paddle | paddleocr-2.9.1 | legacy | 2/2 | 1/2 | 0/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 5/12 | OK | OK | 0 | True | 0 | 24.63 | cold |
| A_L1_1600px_q85 | paddle | paddleocr-2.9.1 | legacy | 2/2 | 1/2 | 2/2 | 1/2 | 0/2 | 0/2 | 2/2 | 2/2 | 6/12 | OK | OK | 0 | True | 0 | 7.65 | warm |
| A_L2_1280px_q75 | paddle | paddleocr-2.9.1 | legacy | 2/2 | 1/2 | 1/2 | 0/2 | 0/2 | 0/2 | 1/2 | 1/2 | 5/12 | OK | OK | 0 | True | 0 | 6.65 | warm |
| A_phone_photo_rotated | paddle | paddleocr-2.9.1 | legacy | 2/2 | 0/2 | 1/2 | 0/2 | 0/2 | 0/2 | 0/2 | 1/2 | 6/12 | X | X | 0 | True | 0 | 6.66 | warm |
| A_similar_layout | paddle | paddleocr-2.9.1 | legacy | 2/2 | 1/2 | 1/2 | 1/2 | 0/2 | 0/2 | 0/2 | 1/2 | 4/12 | X | X | 0 | True | 0 | 5.84 | warm |
| B_new_layout_vat_amount_discount | paddle | paddleocr-2.9.1 | legacy | 3/3 | 0/3 | 0/3 | 3/3 | n/a | n/a | n/a | 2/3 | 0/7 | X | X | 2 | True | 0 | 3.61 | warm |
| C_english_ltr_layout | paddle | paddleocr-2.9.1 | legacy | 2/2 | 2/2 | 2/2 | 1/2 | 0/2 | 0/2 | n/a | 2/2 | 0/7 | X | X | 0 | True | 0 | 4.01 | warm |
| real_28731 | paddle | paddleocr-2.9.1 | legacy | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 1/1 | 1/1 | 1/1 | 8/12 | OK | OK | 0 | True | 0 | 5.5 | warm |
| real_14294 | paddle | paddleocr-2.9.1 | legacy | 1/1 | 0/1 | 0/1 | 0/1 | n/a | n/a | n/a | 0/1 | 3/7 | X | X | 1 | True | 0 | 6.75 | warm |
| real_25529 | paddle | paddleocr-2.9.1 | legacy | 2/2 | 0/2 | 0/2 | 0/2 | n/a | n/a | n/a | 0/2 | 2/8 | X | X | 0 | True | 0 | 4.86 | warm |
| A_L0_clean_2000px | local | easyocr | legacy | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 7/12 | OK | OK | 0 | True | 0 | 45.15 | cold |
| A_L1_1600px_q85 | local | easyocr | legacy | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 6/12 | OK | OK | 0 | True | 0 | 45.12 | warm |
| A_L2_1280px_q75 | local | easyocr | legacy | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 7/12 | OK | OK | 0 | True | 0 | 41.89 | warm |
| A_phone_photo_rotated | local | easyocr | legacy | 2/2 | 2/2 | 0/2 | 0/2 | 2/2 | 2/2 | 1/2 | 0/2 | 3/12 | X | X | 2 | True | 0 | 52.67 | warm |
| A_similar_layout | local | easyocr | legacy | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 2/2 | 5/12 | X | X | 0 | True | 0 | 45.89 | warm |
| B_new_layout_vat_amount_discount | local | easyocr | legacy | 3/3 | 3/3 | 3/3 | 3/3 | n/a | n/a | n/a | 3/3 | 2/7 | X | X | 0 | True | 0 | 44.33 | warm |
| C_english_ltr_layout | local | easyocr | legacy | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 | 0/2 | n/a | 0/2 | 3/7 | OK | X | 0 | True | 0 | 39.76 | warm |
| real_28731 | local | easyocr | legacy | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | 1/1 | 9/12 | OK | OK | 0 | True | 0 | 39.19 | warm |
| real_14294 | local | easyocr | legacy | 2/1 | 1/1 | 0/1 | 1/1 | n/a | n/a | n/a | 1/1 | 5/7 | OK | X | 0 | True | 0 | 55.07 | warm |
| real_25529 | local | easyocr | legacy | 4/2 | 0/2 | 0/2 | 0/2 | n/a | n/a | n/a | 2/2 | 2/8 | OK | X | 2 | True | 0 | 38.41 | warm |

GATES: wrong-but-unflagged total = 0; shifted cells total = 7
