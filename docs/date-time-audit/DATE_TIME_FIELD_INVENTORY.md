# Date & Time Field Inventory

## 1. Timezone Policy
- **Storage**: All `DateTime(timezone=True)` columns in PostgreSQL store UTC timestamps (`datetime.now(timezone.utc)`).
- **Business Date-Only Fields**: `issue_date`, `due_date`, `expiry_date`, `manufacturing_date`, `sale_date`, `receipt_date`, `planned_date`, `start_date`, `end_date` are stored as PostgreSQL `DATE` (`YYYY-MM-DD`) with zero timezone shift.
- **Business Timezone**: `Africa/Cairo` (IANA timezone-aware, supporting DST).

## 2. Field Categories
- **Audit & Lifecycle Timestamps (`DateTime(timezone=True)`)**: `created_at`, `updated_at`, `approved_at`, `submitted_at`, `paid_at`, `expires_at` (OTP/session/invitation/email verification), `gps_captured_at`.
- **Date-Only Business Columns (`DATE`)**: `invoices.issue_date`, `invoices.due_date`, `credit_notes.issue_date`, `cash_receipts.receipt_date`, `batches.expiry_date`, `batches.manufacturing_date`, `sell_out_transactions.sale_date`, `visits.planned_date`.
