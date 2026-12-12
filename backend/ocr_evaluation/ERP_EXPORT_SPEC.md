# Supplier ERP Structured Export Specification

To avoid image-OCR errors entirely (especially on low-resolution WhatsApp/Telegram screenshots), suppliers can export invoices directly as:
1. **Selectable-Text PDF** (`.pdf` with an embedded text layer — processed via `PyMuPDF` without running EasyOCR/PaddleOCR).
2. **CSV** (`.csv`, UTF-8 or Windows-1256).
3. **Excel** (`.xlsx`, first worksheet).

## Required & Recommended Columns (One Row Per Line Item)

Header fields are read from the first row; line fields are read from every row. Both English and Arabic headers are accepted.

| Canonical Column | Arabic Alias(es) | Format / Example | Required |
|---|---|---|---|
| `invoice_number` | `رقم الفاتورة`, `رقم الطلب` | `28731` | Yes |
| `supplier_name` | `المورد`, `اسم المورد` | `شركة نافيجين` | Recommended |
| `supplier_code` | `كود المورد`, `رقم المورد` | `7782` | Recommended |
| `buyer_name` | `العميل`, `المشتري` | `مخزن جراند هاجر وشروق لتجارة وتوزيع الأدوية` | Yes |
| `employee_name` | `الموظف`, `المندوب` | `د/شيرين على` | Optional |
| `invoice_date` | `تاريخ الفاتورة`, `تاريخ التوريد` | `2026-11-08` or `08/11/2026` | Yes |
| `currency` | `العملة` | `EGP` | Optional (default `EGP`) |
| `total_amount` | `الاجمالي`, `الإجمالي` | `10800.00` | Yes |
| `tax_amount` | `ضريبة`, `ض.م` | `0.00` | Optional |
| `previous_account_balance` | `الحساب السابق` | `35973.75` | Optional |
| `current_account_balance` | `الحساب الحالي` | `46773.75` | Optional |
| `description` | `الصنف`, `اسم الصنف` | `بيفاتو مكمل غذائي 30 قرص` | Yes |
| `product_code` | `كود الصنف`, `sku` | `BIF-30` | Optional |
| `quantity` | `الكمية`, `qty` | `40` | Yes |
| `unit_price` | `السعر`, `price` | `360.00` | Yes |
| `discount_percent` | `نسبة الخصم`, `الخصم %` | `25` | Optional |
| `discount` | `قيمة الخصم`, `الخصم` | `3600.00` | Optional |
| `line_total` | `صافي الصنف`, `اجمالي الصنف` | `10800.00` | Yes |
| `batch_number` | `التشغيلة`, `batch` | `2602` | Recommended |
| `expiry_date` | `الصلاحية`, `expiry` | `2028-09-01` or `01/09/2028` | Recommended |
| `location` | `الموقع` | `D-34-3` | Optional |
