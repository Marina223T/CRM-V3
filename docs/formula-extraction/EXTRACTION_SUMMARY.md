# Formula Extraction Summary — Navigen Distribution Suite

## 1. Counts Overview

- **Total Unique Formulas Extracted**: **45** (reconciled from initial 36 count)
  - Inventory & Stock Movements: 10 (`F-INV-01` .. `F-INV-10`)
  - Sell-In & Dispatch: 8 (`F-SI-01` .. `F-SI-08`)
  - Sell-Out & Returns: 3 (`F-SO-01` .. `F-SO-03`)
  - Invoices & Credit Notes: 5 (`F-FIN-01` .. `F-FIN-05`)
  - Cash-In & Collections: 5 (`F-CASH-01` .. `F-CASH-05`)
  - Targets & Achievement: 3 (`F-TGT-01` .. `F-TGT-03`)
  - Visits, Doctors & Samples: 4 (`F-VIS-01` .. `F-VIS-03`, `F-SMP-01`)
  - Admin Dashboard & OCR: 4 (`F-ADM-01` .. `F-ADM-02`, `F-OCR-01` .. `F-OCR-02`)
  - Frontend-Only / Mock: 3 (`F-FE-01` .. `F-FE-03`)
  *(Note: 36 unique business formulas; some appear in multiple layers.)*

## 2. Classification Breakdown

- **Verified Correct**: 29
- **Conflicting Implementations**: 4 (`F-SO-03`, `F-FIN-05`, `F-SMP-01`, `F-FE-01`/`F-FE-02`)
- **Potentially Incorrect**: 1 (`F-FIN-04` — `cn_subtotal` ignores `line_disc`)
- **Business Definition Required**: 1 (`F-ADM-02` — `1.15` / `500000.0` fallback)
- **Missing Implementation (Hardcoded/Mock)**: 1 (`F-FE-03`)

## 3. Major Findings Requiring Future Decisions

1. Exclude `draft` invoices from `FinancialReconciliationService.compute_invoice_financial_state` and `audit_financial_invariants.py` (and `voided` from `audit_financial_invariants.py`).
2. Decide how to handle the 3 test/seed invoices (`INV-DASH-98512b`, `INV-REP-9a8e9c`, `INV-REP-fccf5b`) with `credited_amount` and no `credit_notes` rows.
3. Align `ReportService.get_visits_medical_report` quota consumption with `QuotaService.consumed_quantity` period filtering.
4. Wire `BUMDashboard`, `FLMDashboard`, `MarketingDashboard`, `RepDashboard`, `PerformanceAnalyticsPage`, `SellOutMetrics`, `TargetProgressCard`, and `QuotaBreakdown` to backend APIs instead of mock stores.
