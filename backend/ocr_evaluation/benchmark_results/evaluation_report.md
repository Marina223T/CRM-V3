# OCR Benchmark Results — SYNTHETIC HELD-OUT (rendered pharma-style invoices)

- Manifest: `D:\CRM-V3\backend\ocr_evaluation\manifests\synthetic_manifest.json` (held-out: 22 of 32 invoices)
- Engine: `local` (EasyOCR, CPU), `OCR_MAX_SIDE=2400`
- Note: Warmup excluded from all timings; cache bypassed on NEW run.

| Metric | BASELINE | NEW |
|---|---:|---:|
| Header `order_number` exact match | 40.9% | 45.5% |
| Header `supply_date` exact match | 86.4% | 90.9% |
| Header `customer_name` exact match | 54.5% | 68.2% |
| Header `total_amount` exact match | 59.1% | 77.3% |
| Grand total correct (%) | 59.1% | 77.3% |
| Lines fully correct (fuzzy desc + exact nums) | 2.3% | 4.5% |
| Numeric CER (lower is better) | 68.52% | 59.35% |
| Wall-clock median / p95 (all) | 34.92s / 65.6s | 49.34s / 63.98s |
| Fast-pass resolved (%) | — | 0.0% |
| Fast-pass median / p95 | — | 0.0s / 0.0s |
| Heavy-pass median / p95 | — | 49.34s / 63.98s |
| **Wrong-total invoices NOT flagged** | 4 / 9 | **0 / 5** |
| Correct invoices flagged (review burden) | 0.0% (0 ok) | 0.0% (0 ok) |
