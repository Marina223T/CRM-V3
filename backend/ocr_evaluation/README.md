# Navigen OCR Ground-Truth Evaluation Dataset

## Structure
- `images/` — Sanitized/anonymized invoice images (never commit real customer PII).
- `annotations/` — Manually verified ground-truth JSON files per sample.
- `manifests/` — Evaluation manifests (`sanitized_manifest.json`).
- `reports/` — Reproducible benchmark outputs.

## Annotation Schema
Each sample entry in a manifest has:
- `id`: unique sample identifier
- `image_path`: path to image/PDF relative to `backend/`
- `mime_type`: `image/png` | `image/jpeg` | `application/pdf`
- `header`: `{order_number, supply_date, customer_name, employee_name, total_amount}`
- `lines`: `[{product_name, quantity, unit_price, discount_value, discount_type, line_total, batch_number, expiry_date, location}]`
- `verified_by`: `"human"` | `"synthetic_fixture"`
